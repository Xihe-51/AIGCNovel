"""异步任务轮询使用真实 HTTP 与项目权限；CI 不启动 Celery 进程。"""
import sys
from types import SimpleNamespace

import pytest

from app import db, extensions
from app.ai import memory, views


@pytest.fixture
def queue(app, monkeypatch):
    internal = 'queue-only-id'
    reads = []
    result = SimpleNamespace(state='PENDING', ready=lambda: False)

    def load(task_id):
        assert task_id == internal
        reads.append(task_id)
        return result

    fake = SimpleNamespace(delay=lambda **params: SimpleNamespace(id=internal))
    tasks = SimpleNamespace(TASK_MAP={'story': fake, 'text': fake, 'rag': fake})
    monkeypatch.setitem(app.config, 'ASYNC_ENABLED', True)
    monkeypatch.setattr(views, '_broker_reachable', lambda: True)
    monkeypatch.setitem(sys.modules, 'app.ai.tasks', tasks)
    monkeypatch.setitem(sys.modules, 'celery_app', SimpleNamespace(celery_app=SimpleNamespace(AsyncResult=load)))
    return SimpleNamespace(result=result, reads=reads, internal=internal)


def test_only_submitter_can_query_and_editor_permission_still_required(
        queue, client, make_user, make_project, make_member, bearer):
    uid = make_user().user_id
    pid = make_project(uid).project_id
    editor = make_user('editor').user_id
    member = make_member(pid, editor)
    submitted = client.post('/ai/continue_story', json={'project_id': pid, 'history': []}, headers=bearer(editor))
    assert submitted.status_code == 202
    ticket = submitted.get_json()['task_id']
    url = '/ai/task/' + ticket
    assert client.get(url).status_code == 401
    assert client.get(url, headers=bearer(uid)).status_code == 403
    assert client.get('/ai/task/' + queue.internal, headers=bearer(editor)).status_code == 403
    assert not queue.reads
    assert client.get(url, headers=bearer(editor)).get_json()['state'] == 'PENDING'
    queue.result.state = 'PROGRESS'
    queue.result.info = {'stage': '正在写作'}
    assert client.get(url, headers=bearer(editor)).get_json()['progress'] == queue.result.info
    queue.result.state = 'SUCCESS'
    queue.result.ready = lambda: True
    queue.result.result = {'generated_text': '只有提交者可以看'}
    data = client.get(url, headers=bearer(editor)).get_json()
    assert data['task_id'] == ticket and data['result'] == queue.result.result
    assert client.get(url, headers=bearer(uid)).status_code == 403
    member.role = 'viewer'
    db.session.commit()
    assert client.get(url, headers=bearer(editor)).status_code == 403
    assert len(queue.reads) == 3


def test_non_project_ticket_is_scoped_and_expires(queue, client, make_user, bearer, monkeypatch):
    from itsdangerous import TimestampSigner

    headers = bearer(make_user().user_id)
    other = bearer(make_user('other').user_id)
    submitted = client.post('/ai/generate/text', headers=headers, json={'prompt': '开场白'})
    assert submitted.status_code == 202
    url = '/ai/task/' + submitted.get_json()['task_id']
    assert client.get(url, headers=other).status_code == 403
    queue.result.state = 'FAILURE'
    queue.result.ready = lambda: True
    queue.result.info = RuntimeError('任务失败')
    assert client.get(url, headers=headers).get_json()['error'] == '任务失败'
    timestamp = TimestampSigner.get_timestamp
    monkeypatch.setattr(TimestampSigner, 'get_timestamp', lambda self: timestamp(self) + 3700)
    assert client.get(url, headers=headers).status_code == 410
    assert len(queue.reads) == 1


def test_memory_scope_covers_user_and_project(client, make_user, make_project, make_member, bearer, monkeypatch):
    uid = make_user().user_id
    pid = make_project(uid).project_id
    editor = make_user('coauthor').user_id
    member = make_member(pid, editor)
    sid = memory.make_session_id(pid, editor, '雨天')
    assert memory.make_session_id(pid, editor) == f'p{pid}_u{editor}'
    assert memory.make_session_id(pid, editor, sid) == sid
    assert memory.make_session_id(pid + 1, editor, '雨天') != sid
    url = '/ai/memory/' + sid
    key = memory.CHAT_KEY_PREFIX + sid
    monkeypatch.setattr(extensions, 'get_redis', lambda: None)
    monkeypatch.setattr(memory, '_MEM_STORE', {key: ['这段是协作者的草稿']})
    for method in (client.get, client.delete):
        assert method(url, headers=bearer(uid)).status_code == 403
        assert method('/ai/memory/雨天', headers=bearer(editor)).status_code == 403
    assert client.get(url, headers=bearer(editor)).get_json()['data']['message_count'] == 1
    member.role = 'viewer'
    db.session.commit()
    for method in (client.get, client.delete):
        assert method(url, headers=bearer(editor)).status_code == 403
    assert key in memory._MEM_STORE
    member.role = 'editor'
    db.session.commit()
    assert client.delete(url, headers=bearer(editor)).status_code == 200
    assert client.get(url, headers=bearer(editor)).get_json()['data']['message_count'] == 0


def test_stateful_api_rejects_mismatched_session_and_scopes_named_turns(
        client, make_user, make_project, bearer, monkeypatch):
    uid = make_user().user_id
    pid = make_project(uid).project_id
    calls = []

    def submit(kind, params, sync_fn):
        calls.append(params['session_id'])
        return {'session_id': params['session_id']}

    monkeypatch.setattr(views, '_submit_task', submit)

    def send(sid):
        return client.post('/ai/continue_story', json=dict(project_id=pid, stateful=True, session_id=sid),
                           headers=bearer(uid))

    for invalid in (f'p{pid + 1}_u{uid}', f'p{pid}_u{uid + 1}:同名', {}, '/', 'a' * 129):
        assert send(invalid).status_code == 400
    assert calls == []
    sid = send('场景 A').get_json()['session_id']
    assert sid == f'p{pid}_u{uid}:场景 A' and send(sid).get_json()['session_id'] == sid


def test_memory_status_and_clear_do_not_need_model_packages(
        client, make_user, make_project, bearer, monkeypatch):
    uid = make_user().user_id
    pid = make_project(uid).project_id
    sid = memory.make_session_id(pid, uid)
    url = '/ai/memory/' + sid
    deleted = []
    store = SimpleNamespace(llen=lambda key: 38, get=lambda key: '摘要', delete=lambda *keys: deleted.extend(keys))
    monkeypatch.setattr(extensions, 'get_redis', lambda: store)
    data = client.get(url, headers=bearer(uid)).get_json()['data']
    assert data['message_count'] == 38 and data['summary'] == '摘要'
    assert client.delete(url, headers=bearer(uid)).status_code == 200
    assert deleted == [memory.CHAT_KEY_PREFIX + sid, memory.SUMMARY_KEY_PREFIX + sid]

    def offline(*args):
        raise ConnectionError('unavailable')

    store.delete = offline
    assert client.delete(url, headers=bearer(uid)).status_code == 503
