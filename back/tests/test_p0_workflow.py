"""用同一部短篇覆盖编辑、发布、改稿及恢复。只使用测试库。"""
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app import db, models as m
from app.project.version_service import build_snapshot, create_version, restore_snapshot


@pytest.fixture
def story(make_user, make_project, bearer):
    if db.engine.dialect.name == 'sqlite':
        db.session.execute(text('PRAGMA foreign_keys=ON'))
    owner = make_user()
    p = make_project(owner.user_id, title='桥上的信')
    pid = p.project_id
    s = m.Scene(project_id=pid, title='秋日', order_num=1, music_url='/static/music.mp3')
    var = m.ProjectVariable(project_id=pid, name='trust', label='信任度')
    char = m.Character(project_id=pid, name='小雨')
    ch = m.StoryChapter(project_id=pid, title='序章')
    db.session.add_all([s, var, char, ch])
    db.session.flush()
    avatar = m.CharacterAvatar(character_id=char.character_id, image_url='/static/a.png', avatar_type='正常')
    db.session.add(avatar)
    db.session.flush()
    lines = [m.ScriptContent(project_id=pid, scene_id=s.scene_id, order_num=i+1,
                             content_type='选择' if i == 0 else '描述', content_text=t, emotion='平静')
             for i, t in enumerate(('桥上有封信。', '打开信。', '转身。'))]
    db.session.add_all(lines)
    db.session.flush()
    a, b, c = [r.content_id for r in lines]
    edge = m.BranchPath(project_id=pid, source_content_id=a, target_content_id=b,
                        choice_text='打开', image_url='/static/letter.jpg')
    ending = m.Ending(project_id=pid, title='相遇', content_id=b)
    db.session.add_all([edge, ending])
    db.session.flush()
    db.session.add_all([
        m.SceneChapter(project_id=pid, scene_id=s.scene_id, chapter_id=ch.chapter_id),
        m.SceneLock(project_id=pid, scene_id=s.scene_id, conditions={'variable': 'trust', 'op': '>=', 'value': 0}),
        m.ContentEffect(content_id=a, variable_id=var.variable_id, delta=1),
        m.ContentDirective(project_id=pid, content_id=a, directive_type='wait', payload={'ms': 500}),
        m.ContentTranslation(content_id=a, language='en', text='A letter.'),
        m.BranchPathTranslation(path_id=edge.path_id, language='en', text='Open'),
        m.SceneTranslation(scene_id=s.scene_id, language='en', title='Autumn'),
        m.CharacterNameTranslation(character_id=char.character_id, language='en', name='Rain'),
        m.CharacterAvatarLayer(avatar_id=avatar.avatar_id, image_url='/static/layer.png'),
        m.ProjectCG(project_id=pid, title='相遇', image_url='/static/cg.png', unlock_ending_id=ending.ending_id),
        m.Achievement(project_id=pid, title='通关', condition={'type': 'finish'}),
    ])
    db.session.commit()
    yield SimpleNamespace(pid=pid, sid=s.scene_id, h=bearer(owner.user_id), uid=owner.user_id,
                          a=a, b=b, c=c, path=edge.path_id, vid=var.variable_id, char=char.character_id)
    db.session.rollback()
    if db.engine.dialect.name == 'sqlite':
        db.session.execute(text('PRAGMA foreign_keys=OFF'))


def publish(client, t):
    r = client.post(f'/project/releases/{t.pid}', json={'notes': '新版本'}, headers=t.h)
    assert r.status_code == 201, r.get_json()
    return r.get_json()['data']


def data(client, path, headers=None):
    r = client.get('/project/' + path, headers=headers or {})
    assert r.status_code == 200, (path, r.get_json())
    return r.get_json()['data']


def test_release_isolation_and_switch(story, client, make_user, bearer):
    t = story
    release = publish(client, t)
    get = lambda path, h=None: data(client, path, h)
    key = f'dialogues/{t.sid}'
    paths = [key, f'scenes/{t.pid}', f'branches/{t.pid}', f'variables/{t.pid}',
             f'story_graph/{t.pid}', f'characters/{t.pid}', f'avatars/{t.char}',
             f'chapters/{t.pid}', f'scene_locks/{t.pid}', f'directives/{t.pid}',
             f'endings/{t.pid}', f'effects/{t.pid}', f'music_gallery/{t.pid}',
             f'gallery/{t.pid}', f'achievements/{t.pid}']
    published = {path: get(path) for path in paths}
    assert published[f'gallery/{t.pid}']['items'][0]['image_url'] is None
    assert published[f'avatars/{t.char}'][0]['layers'][0]['image_url'] == '/static/layer.png'
    m.Project.query.one().title = '未发布'
    m.ScriptContent.query.filter_by(content_id=t.a).one().content_text = '草稿'
    m.Scene.query.one().music_url = '/other.mp3'
    m.BranchPath.query.one().choice_text = '草稿选项'
    m.ContentDirective.query.one().payload = {'ms': 2500}
    m.ContentEffect.query.one().delta = 9
    m.Character.query.one().name = '新名字'
    m.ContentTranslation.query.one().text = 'Edited'
    m.Achievement.query.one().title = '成就草稿'
    db.session.commit()
    assert get('projectAll')[0]['title'] == '桥上的信'
    assert get(f'project/{t.pid}')['title'] == '桥上的信'
    assert get(key, t.h)[0]['content_text'] == '草稿'
    assert get(key + '?release=1', t.h) == published[key]
    visitor = bearer(make_user('reader').user_id)
    for path in paths:
        assert get(path) == published[path]
        assert get(path, visitor) == published[path]
    second = publish(client, t)
    assert get(key)[0]['content_text'] == '草稿'
    assert get(key + '?play_version=' + str(release['version_id'])) == published[key]
    response = client.post(f'/project/releases/{t.pid}/{release["release_id"]}/rollback', headers=t.h)
    assert response.status_code == 200
    assert response.get_json()['data']['release_no'] == second['release_no'] + 1
    assert get(key) == published[key]
    assert get(key, t.h)[0]['content_text'] == '桥上有封信。'
    assert get('projectAll')[0]['title'] == '桥上的信'


def test_deleted_scene_still_plays_and_draft_restore_does_not_publish(story, client):
    t = story
    empty_scene = m.Scene(project_id=t.pid, title='会被删除的场景', order_num=2)
    db.session.add(empty_scene)
    db.session.commit()
    sid = empty_scene.scene_id
    original, _ = create_version(t.pid, t.uid)
    m.ScriptContent.query.filter_by(content_id=t.a).one().content_text = '新版已发布'
    db.session.commit()
    publish(client, t)
    db.session.delete(empty_scene)
    db.session.commit()
    assert data(client, f'dialogues/{sid}?play_project={t.pid}') == []
    res = client.post(f'/project/versions/{t.pid}/{original.version_id}/restore', headers=t.h)
    assert res.status_code == 200
    assert data(client, f'dialogues/{t.sid}')[0]['content_text'] == '新版已发布'
    assert data(client, f'dialogues/{t.sid}', t.h)[0]['content_text'] == '桥上有封信。'


def test_complete_restore_and_inverse(story):
    t = story
    before = build_snapshot(t.pid)
    m.ScriptContent.query.filter_by(content_id=t.a).one().emotion = '生气'
    m.ContentTranslation.query.one().text = 'Changed'
    m.SceneTranslation.query.one().title = 'Spring'
    m.BranchPathTranslation.query.one().text = 'Wait'
    m.ContentDirective.query.one().payload = {'ms': 2500}
    m.ContentEffect.query.one().delta = 9
    m.ProjectVariable.query.one().name = 'new'
    m.CharacterNameTranslation.query.one().name = 'X'
    m.SceneLock.query.one().conditions = None
    m.ProjectCG.query.one().unlock_ending_id = None
    db.session.add(m.Ending(project_id=t.pid, title='新结局', content_id=t.b))
    db.session.add(m.Scene(project_id=t.pid, title='新场景', order_num=2))
    db.session.commit()
    changed = build_snapshot(t.pid)
    result = restore_snapshot(t.pid, t.uid, before)
    assert build_snapshot(t.pid) == before
    backup = db.session.get(m.ProjectVersion, result['backup_version_id'])
    restore_snapshot(t.pid, t.uid, json.loads(backup.snapshot))
    assert build_snapshot(t.pid) == changed


def test_restore_from_empty_and_legacy(story):
    t = story
    full = build_snapshot(t.pid)
    legacy = {k: full[k] for k in ('scenes', 'contents', 'branches', 'endings')}
    for line in legacy['contents']:
        line.pop('emotion', None)
    restore_snapshot(t.pid, t.uid, legacy)
    assert m.ContentTranslation.query.one().text == 'A letter.'
    assert m.ContentEffect.query.one().delta == 1
    assert m.BranchPathTranslation.query.one().text == 'Open'
    assert db.session.get(m.ScriptContent, t.a).emotion == '平静'
    full = build_snapshot(t.pid)
    empty = {k: [] if isinstance(v, list) else v for k, v in full.items()}
    restore_snapshot(t.pid, t.uid, empty)
    assert build_snapshot(t.pid) == empty
    restore_snapshot(t.pid, t.uid, full)
    assert build_snapshot(t.pid) == full


def test_publish_wizard_one_transaction_and_unpublish(story, client, monkeypatch):
    t = story
    url = f'/project/publish/{t.pid}'
    with monkeypatch.context() as patch:
        def fail(*a, **kw):
            raise RuntimeError('simulated error')
        patch.setattr('app.project.release_service.create_version', fail)
        assert client.post(url, headers=t.h, json={'force': True}).status_code == 500
        assert not m.Project.query.one().is_public
        assert not m.ProjectRelease.query.count()
    ok = client.post(url, headers=t.h, json={'force': True, 'notes': '首发'})
    assert ok.get_json()['data']['check']['is_public'] is True
    release = m.ProjectRelease.query.one()
    assert release.notes == '首发'
    client.post(url, headers=t.h, json={'is_public': False})
    client.post(f'/project/releases/{t.pid}/{release.release_id}/rollback', headers=t.h)
    assert not m.Project.query.one().is_public
    assert client.get(f'/project/dialogues/{t.sid}?play_version={release.version_id}').status_code != 200


def test_corruption_never_serves_draft_or_erases_script(story, client):
    t = story
    r = publish(client, t)
    m.ProjectVersion.query.one().snapshot = '{}'
    db.session.commit()
    assert client.get(f'/project/dialogues/{t.sid}').status_code == 503
    assert client.post(f'/project/releases/{t.pid}/{r["release_id"]}/rollback', headers=t.h).status_code == 500
    assert m.ScriptContent.query.count() == 3


def test_scene_save_with_choices_and_effects(story, client):
    t = story
    rows = data(client, f'dialogues/{t.sid}', t.h)
    rows[0].update(content_text='怎么做？', effects=[dict(variable_id=t.vid, delta=4)], choices=[
        dict(path_id=t.path, target_content_id=t.c, choice_text='离开'),
        dict(target_content_id=t.b, choice_text='看信', image_url='/img/2.png', translations={'ja': '読む'}),
    ])
    rows.append(dict(content_type='描述', content_text='新行'))
    res = client.put(f'/project/scenes/{t.sid}/script', headers=t.h, json={'dialogues': rows})
    assert res.status_code == 200, res.get_json()
    saved = res.get_json()['data']
    assert saved[3]['content_id']
    assert saved[0]['choices'][0]['image_url'] == '/static/letter.jpg'
    assert saved[0]['choices'][0]['translations'] == {'en': 'Open'}
    assert saved[0]['choices'][1]['translations'] == {'ja': '読む'}
    assert m.ContentEffect.query.one().delta == 4
    assert json.loads(m.ProjectVersion.query.one().snapshot) == build_snapshot(t.pid)
    assert data(client, f'branches/{t.pid}', t.h) == saved[0]['choices']
    res = client.put(f'/project/branches/{t.pid}/source/{t.a}', headers=t.h, json={'choices': [
        dict(path_id=t.path, target_content_id=t.b, choice_text='改回', image_url='')]})
    assert res.status_code == 200
    assert m.BranchPath.query.one().image_url is None
    assert m.BranchPathTranslation.query.one().text == 'Open'


def test_reject_partial_save_and_rollback_script(story, client, monkeypatch):
    t = story
    rows = data(client, f'dialogues/{t.sid}', t.h)
    original = build_snapshot(t.pid)
    url = f'/project/scenes/{t.sid}/script'
    rows[0]['content_text'] = '不能落库'
    rows[0]['choices'] = []
    rows[2]['effects'] = [dict(variable_id=12345, delta=100)]
    assert client.put(url, headers=t.h, json={'dialogues': rows}).status_code == 400
    assert original == build_snapshot(t.pid)
    assert not m.ProjectVersion.query.count()
    rows[2]['effects'] = []
    rows[0]['choices'] = [dict(choice_text='a', target_content_id=t.b),
                          dict(choice_text='b', target_content_id=t.b)]
    assert client.put(url, headers=t.h, json={'dialogues': rows}).status_code == 400
    assert original == build_snapshot(t.pid)
    rows[0]['choices'] = []
    monkeypatch.setattr('app.project.script_save.create_version', lambda *a, **kw: 1/0)
    assert client.put(url, headers=t.h, json={'dialogues': rows}).status_code == 500
    assert original == build_snapshot(t.pid)


def test_first_edit_of_unversioned_public_project(story, client):
    t = story
    m.Project.query.one().is_public = True
    db.session.commit()
    rows = data(client, f'dialogues/{t.sid}', t.h)
    rows[0]['content_text'] = '新的草稿'
    url = f'/project/scenes/{t.sid}/script'
    assert not m.ProjectRelease.query.count()
    assert client.put(url, headers=t.h, json={'dialogues': rows}).status_code == 200
    assert m.ProjectRelease.query.count() == 1
    assert data(client, f'dialogues/{t.sid}')[0]['content_text'] == '桥上有封信。'
    assert data(client, f'dialogues/{t.sid}', t.h)[0]['content_text'] == '新的草稿'


def test_player_runtime_checks_use_pinned_release(story, client, bearer, make_user):
    t = story
    viewer = bearer(make_user('visitor').user_id)
    var = m.ProjectVariable.query.one()
    var.persist, var.initial_value = True, 5
    db.session.commit()
    first = publish(client, t)
    m.Achievement.query.one().title = '新成就'
    m.CharacterAvatar.query.one().image_url = '/static/new.png'
    m.ProjectVariable.query.one().initial_value = 9
    db.session.commit()
    publish(client, t)
    suffix = f'play_project={t.pid}&play_version={first["version_id"]}'
    assert data(client, f'meta/{t.pid}?{suffix}', viewer)['variables']['trust'] == 5
    assert data(client, f'meta/{t.pid}', viewer)['variables']['trust'] == 9
    url = f'/project/achievements/{t.pid}/check?{suffix}'
    r = client.post(url, headers=viewer, json={'finished': True})
    assert r.get_json()['data']['newly_unlocked'][0]['title'] == '通关'
    path = f'character/avatars/batch?character_ids={t.char}'
    assert data(client, path + '&' + suffix)[0]['image_url'] == '/static/a.png'
    assert data(client, path, viewer)[0]['image_url'] == '/static/new.png'


def test_duplicate_and_replace_with_automatic_backup(story, client):
    t = story
    rows = data(client, f'dialogues/{t.sid}', t.h)
    rows.append(dict(content_type='选择', content_text='第二封信', choices=[
        dict(choice_text='打开', target_content_id=t.b, image_url='/static/letter.jpg',
             translations={'en': 'Open'})]))
    url = f'/project/scenes/{t.sid}/script'
    response = client.put(url, headers=t.h, json={'dialogues': rows})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()['data'][-1]['choices'][0]['path_id'] != t.path
    before = build_snapshot(t.pid)
    saved_ids = [c['content_id'] for c in before['contents']]
    new = [dict(content_type='描述', content_text='替换全部')]
    for missing in ([], saved_ids[:-1], saved_ids + [100000]):
        res = client.put(url, headers=t.h, json={'dialogues': new, 'replace_ids': missing})
        assert res.status_code == 400
        assert build_snapshot(t.pid) == before
    res = client.put(url, headers=t.h, json={'dialogues': new, 'replace_ids': saved_ids})
    assert res.status_code == 200, res.get_json()
    assert m.ScriptContent.query.one().content_text == '替换全部'
    assert m.BranchPathTranslation.query.count() == 0
    backup = m.ProjectVersion.query.filter_by(label='替换导入前自动备份').one()
    restore_snapshot(t.pid, t.uid, json.loads(backup.snapshot))
    assert build_snapshot(t.pid) == before


def test_diff_includes_non_text_changes(story, client):
    t = story
    v, _ = create_version(t.pid, t.uid)
    m.ContentDirective.query.one().payload = {'ms': 30}
    m.BranchPathTranslation.query.one().text = 'Read it'
    db.session.commit()
    diff = data(client, f'versions/{t.pid}/{v.version_id}/diff', t.h)['diff']
    assert diff['additional'] == ['演出指令', '选项译文']
    assert not diff['legacy']


def test_graph_save_does_not_invalidate_choice_in_script_editor(story, client):
    t = story
    saved = data(client, f'branches/{t.pid}', t.h)[0]
    url = f'/project/branches/{t.pid}/batch'
    edge = dict(source_content_id=t.a, target_content_id=t.b, choice_text='看一眼')
    assert client.post(url, headers=t.h, json={'branches': [edge]}).status_code == 200
    current = data(client, f'branches/{t.pid}', t.h)[0]
    assert current == dict(saved, choice_text='看一眼')
    rows = data(client, f'dialogues/{t.sid}', t.h)
    rows[0]['choices'] = [dict(saved, choice_text='把信打开')]
    res = client.put(f'/project/scenes/{t.sid}/script', headers=t.h, json={'dialogues': rows})
    assert res.status_code == 200
    assert data(client, f'branches/{t.pid}', t.h) == [dict(saved, choice_text='把信打开')]
    assert client.post(url, headers=t.h, json={'branches': []}).status_code == 200
    assert not m.BranchPathTranslation.query.count()
    assert not m.BranchPath.query.count()
