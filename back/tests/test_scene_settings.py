"""编辑器按字段比较基线，同时保存设置与剧情锁。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.models import ProjectVariable, Scene, SceneLock


def _lock(value):
    return {'mode': 'and', 'items': [{'variable': 'trust', 'op': '>=', 'value': value}]}


@pytest.fixture
def settings(client, make_user, make_project, bearer):
    owner = make_user()
    project = make_project(owner.user_id)
    pid = project.project_id
    scene = Scene(project_id=pid, title='第一幕', order_num=1)
    db.session.add_all([scene, ProjectVariable(project_id=pid, name='trust', label='信任')])
    db.session.commit()
    sid = scene.scene_id
    auth = bearer(owner.user_id)
    initial = dict(title='第一幕', description='', background_url='', music_url='', lock=None)

    def save(changes, base=None, headers=None):
        return client.put(f'/project/scenes/{sid}/settings', headers=headers or auth,
                          json={'base': initial if base is None else base, 'changes': changes})

    def read():
        return client.get(f'/project/scene/{sid}', headers=auth).get_json()['data']

    return SimpleNamespace(save=save, read=read, pid=pid, sid=sid, auth=auth, initial=initial)


def test_mysql_concurrent_settings_use_the_latest_committed_row(
        app, settings, make_user, make_member, bearer):
    """两个独立请求并发启动。SQLite 内存库共用一个连接，不能模拟行锁。"""
    if db.engine.dialect.name != 'mysql':
        pytest.skip('需要 MySQL 的独立连接及行锁')
    t = settings
    uid = make_user('coauthor').user_id
    make_member(t.pid, uid, role='editor')
    auth = bearer(uid)
    db.session.remove()

    def race(base, first, second):
        ready = Barrier(2, timeout=10)

        def submit(headers, changes):
            with app.test_client() as client:
                ready.wait()
                resp = client.put(f'/project/scenes/{t.sid}/settings', headers=headers,
                                  json={'base': base, 'changes': changes})
                return resp.status_code, resp.get_json()

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(submit, t.auth, first), pool.submit(submit, auth, second)]
            return sorted([job.result(timeout=20) for job in jobs], key=lambda item: item[0])

    merged = race(t.initial, {'title': '渡船'}, {'description': '晚霞'})
    assert [status for status, _ in merged] == [200, 200]
    base = dict(t.initial, title='渡船', description='晚霞')
    assert any(row['data'] == base for _, row in merged)
    for key, left, right in [('lock', _lock(3), _lock(7)), ('title', '一', '二')]:
        accepted, rejected = race(base, {key: left}, {key: right})
        assert (accepted[0], rejected[0]) == (200, 409)
        assert rejected[1]['conflicts'] == [key]
        assert rejected[1]['data'] == accepted[1]['data']
        base = accepted[1]['data']
    assert SceneLock.query.one().conditions == base['lock']
    assert db.session.get(Scene, t.sid).title == base['title']


def test_other_tab_keeps_title_order_and_lock_when_description_is_edited(settings, client):
    t = settings
    assert client.put(f'/project/scenes/{t.sid}', headers=t.auth,
                      json={'title': '其他作者的标题', 'order_num': 4}).status_code == 200
    assert client.put(f'/project/scene_locks/{t.pid}/{t.sid}', headers=t.auth,
                      json={'conditions': _lock(7)['items'][0]}).status_code == 200
    result = t.save({'description': '桥边的雨'})
    assert result.status_code == 200, result.get_json()
    assert result.get_json()['data'] == {
        **t.initial, 'title': '其他作者的标题', 'description': '桥边的雨', 'lock': _lock(7)}
    current = t.read()
    assert current['order_num'] == 4 and current['title'] == '其他作者的标题'
    assert current['description'] == '桥边的雨' and current['scene_lock'] == _lock(7)['items'][0]


def test_conflicts_are_atomic_and_can_be_resolved_against_latest_values(settings):
    t = settings
    remote = {'title': '版本甲', 'lock': _lock(5)}
    assert t.save(remote).status_code == 200
    retry = t.save(remote)
    assert retry.status_code == 200 and SceneLock.query.count() == 1
    rejected = t.save({'title': '版本乙', 'description': '未提交的内容', 'lock': _lock(7)})
    assert rejected.status_code == 409
    body = rejected.get_json()
    assert set(body['conflicts']) == {'title', 'lock'}
    assert body['data'] == {**t.initial, **remote}
    assert not t.read()['description'] and t.read()['scene_lock'] == _lock(5)
    # 采用远端标题，保留本地说明和条件，再次提交。没有强制覆盖通道。
    agreed = t.save({'description': '未提交的内容', 'lock': _lock(7)}, body['data'])
    assert agreed.status_code == 200
    baseline = agreed.get_json()['data']
    assert t.read()['title'] == '版本甲' and t.read()['scene_lock'] == _lock(7)
    assert t.save({'lock': None}, body['data']).status_code == 409
    assert t.save({'lock': None}, baseline).status_code == 200
    assert t.read()['scene_lock'] is None and SceneLock.query.count() == 0


def test_invalid_lock_and_overbroad_payload_cannot_partially_write(settings):
    t = settings
    invalid = {'mode': 'and', 'items': [{'variable': 'missing', 'op': '>=', 'value': 1}]}
    for extra in [{'lock': invalid}, {'lock': {}}, {'lock': 1}, {'music_url': 'x' * 256}, {'order_num': 9}]:
        assert t.save({'title': '不应保存', **extra}).status_code == 400
    assert t.save({'description': '不应保存'}, {}).status_code == 400
    assert t.read()['title'] == '第一幕' and t.read()['order_num'] == 1
    assert not t.read()['description'] and t.read()['scene_lock'] is None


def test_scene_and_lock_rollback_together_if_write_fails(settings, monkeypatch):
    t = settings

    def fail():
        db.session.flush()
        raise SQLAlchemyError('simulated failure')

    monkeypatch.setattr(db.session, 'commit', fail)
    assert t.save({'title': '未完成', 'lock': _lock(4)}).status_code == 500
    assert t.read()['title'] == '第一幕' and t.read()['scene_lock'] is None


def test_scene_settings_permissions(settings, make_member, make_user, bearer):
    t = settings
    uid = make_user('other').user_id
    auth = bearer(uid)
    assert t.save({'title': '新标题'}, headers=auth).status_code == 404
    member = make_member(t.pid, uid, role='viewer')
    assert t.save({'title': '新标题'}, headers=auth).status_code == 403
    assert t.read()['title'] == '第一幕'
    member.role = 'editor'
    db.session.commit()
    assert t.save({'title': '新标题', 'lock': _lock(5)}, headers=auth).status_code == 200
    assert t.read()['title'] == '新标题' and t.read()['scene_lock'] == _lock(5)
