# -*- coding: utf-8 -*-
"""主链路 API 冒烟：注册 → 登录 → 建项目 → 建场景 → 建对话 → 小说编译入库。

这是 179 个路由里最核心的一条用户路径。此前只有 compileall 语法门禁，
逻辑回归（比如鉴权守卫误伤、编译器写库字段错位）无法被 CI 拦住。
"""
PASSWORD = 'pass123456'

SOURCE = '''# 第一章 雨夜

## 诊所

李暮尘：王医生，我真的没病。

旁白：雨水敲打着窗户。
'''


def _register_and_login(client, username='writer', email='writer@example.com'):
    registered = client.post('/user/register', json={
        'email': email,
        'username': username,
        'password': PASSWORD,
    })
    assert registered.status_code == 200

    logged_in = client.post('/user/login', json={
        'username': username,
        'password': PASSWORD,
    })
    assert logged_in.status_code == 200
    token = logged_in.get_json()['access_token']
    return {'Authorization': f'Bearer {token}'}


def _create_project(client, headers):
    resp = client.post('/project/project', headers=headers,
                       json={'title': '雨夜诊所', 'genre': '悬疑'})
    assert resp.status_code == 201
    return resp.get_json()['data']['project_id']


def test_register_rejects_duplicate_email(client):
    first = client.post('/user/register', json={
        'email': 'dup@example.com', 'username': 'dup', 'password': PASSWORD})
    assert first.status_code == 200

    second = client.post('/user/register', json={
        'email': 'dup@example.com', 'username': 'dup2', 'password': PASSWORD})
    assert second.status_code == 400


def test_login_rejects_wrong_password(client):
    _register_and_login(client)
    resp = client.post('/user/login', json={
        'username': 'writer', 'password': 'wrong-password'})
    assert resp.status_code == 401


def test_project_scene_dialogue_chain(client):
    headers = _register_and_login(client)
    project_id = _create_project(client, headers)

    scene = client.post('/project/scenes', headers=headers, json={
        'project_id': project_id, 'title': '诊所', 'order_num': 99})
    assert scene.status_code == 201
    scene_id = scene.get_json()['data']['scene_id']

    dialogue = client.post('/project/dialogues', headers=headers, json={
        'project_id': project_id,
        'scene_id': scene_id,
        'content_type': '对话',
        'content_text': '王医生，我真的没病。',
        'order_num': 1,
    })
    assert dialogue.status_code == 201
    assert dialogue.get_json()['data']['content_text'] == '王医生，我真的没病。'

    listed = client.get(f'/project/dialogues/{scene_id}', headers=headers)
    assert listed.status_code == 200


def test_get_scenes_is_read_only(client, app):
    """GET 场景列表不得顺带修正 order_num 并写库。

    历史实现会在读接口里把不连续的 order_num 重排后 commit，读请求因此带副作用。
    顺序维护已移到写入侧，这里锁住「读不改数据」的约定。
    """
    from app import db
    from app.models import Scene

    headers = _register_and_login(client)
    project_id = _create_project(client, headers)
    created = client.post('/project/scenes', headers=headers, json={
        'project_id': project_id, 'title': '甲', 'order_num': 1})
    assert created.status_code == 201
    scene_id = created.get_json()['data']['scene_id']

    # 结束建场景请求的事务，避免外层测试上下文在 MySQL REPEATABLE READ 下保留旧快照。
    db.session.remove()
    with app.app_context():
        scene = db.session.get(Scene, scene_id)
        scene.order_num = 7
        db.session.commit()

    listed = client.get(f'/project/scenes/{project_id}', headers=headers)
    assert listed.status_code == 200
    rows = {row['scene_id']: row['order_num'] for row in listed.get_json()['data']}
    assert rows[scene_id] == 7

    with app.app_context():
        assert db.session.get(Scene, scene_id).order_num == 7


def test_delete_scene_keeps_order_contiguous(client):
    """删除场景后 order_num 仍应连续（顺序维护在写入侧完成）。"""
    headers = _register_and_login(client)
    project_id = _create_project(client, headers)

    listed = client.get(f'/project/scenes/{project_id}', headers=headers)
    scene_ids = [row['scene_id'] for row in listed.get_json()['data']]
    assert len(scene_ids) >= 2

    removed = client.delete(f'/project/scenes/{scene_ids[1]}', headers=headers)
    assert removed.status_code == 200

    listed = client.get(f'/project/scenes/{project_id}', headers=headers)
    orders = [row['order_num'] for row in listed.get_json()['data']]
    assert orders == list(range(1, len(orders) + 1))


def test_create_dialogue_reports_missing_fields(client):
    headers = _register_and_login(client)
    project_id = _create_project(client, headers)

    resp = client.post('/project/dialogues', headers=headers, json={
        'project_id': project_id, 'content_text': '缺字段'})
    assert resp.status_code == 400
    assert '缺少必要字段' in resp.get_json()['message']


def test_story_compile_preview_and_apply(client):
    headers = _register_and_login(client)
    project_id = _create_project(client, headers)

    preview = client.post(f'/project/story_compile/{project_id}/preview',
                          headers=headers, json={'text': SOURCE})
    assert preview.status_code == 200
    assert preview.get_json()['data']['stats']['node_count'] == 2

    applied = client.post(f'/project/story_compile/{project_id}/apply',
                          headers=headers, json={'text': SOURCE})
    assert applied.status_code == 201
    created = applied.get_json()['data']['created']
    assert created['chapters'] == 1
    assert created['scenes'] == 1
    assert created['nodes'] == 2
    assert [c['name'] for c in created['characters']] == ['李暮尘']
    source_id = applied.get_json()['data']['source_id']

    sources = client.get(f'/project/story_compile/{project_id}/sources',
                         headers=headers)
    assert sources.status_code == 200
    assert [row['source_id'] for row in sources.get_json()['data']] == [source_id]

    detail = client.get(f'/project/story_compile/source/{source_id}', headers=headers)
    assert detail.status_code == 200
    assert detail.get_json()['data']['content'] == SOURCE


def test_story_compile_requires_text(client):
    headers = _register_and_login(client)
    project_id = _create_project(client, headers)

    resp = client.post(f'/project/story_compile/{project_id}/apply',
                       headers=headers, json={'text': '   '})
    assert resp.status_code == 400


def test_story_compile_is_scoped_to_owner(client):
    owner_headers = _register_and_login(client)
    project_id = _create_project(client, owner_headers)

    other_headers = _register_and_login(
        client, username='other', email='other@example.com')
    resp = client.post(f'/project/story_compile/{project_id}/preview',
                       headers=other_headers, json={'text': SOURCE})
    assert resp.status_code == 404
