# -*- coding: utf-8 -*-
"""场景播放条件（剧情锁）。

剧情锁是播放器「顺序推进时自动跳过」的唯一依据，此前零测试。这里钉死：

1. 条件归一化：单条件 / and-or 条件组都要落成统一结构；
2. 清锁语义：``conditions`` 为空要**删除记录**，不是写空值；
3. 归属校验：场景必须属于 URL 里的项目，否则 404；
4. 权限：editor 可改，viewer 403；列表对公开项目开放只读。
"""
from app import db
from app.models import ProjectVariable, SceneLock


def _create_scene(client, headers, project_id, title='场景一', order_num=1):
    resp = client.post('/project/scenes', headers=headers, json={
        'project_id': project_id, 'title': title, 'order_num': order_num})
    assert resp.status_code == 201
    return resp.get_json()['data']['scene_id']


def _make_variable(project_id, name, label=None):
    row = ProjectVariable(project_id=project_id, name=name,
                          label=label or name, initial_value=0)
    db.session.add(row)
    db.session.commit()
    return row


def _put_lock(client, headers, project_id, scene_id, conditions):
    return client.put(f'/project/scene_locks/{project_id}/{scene_id}',
                      headers=headers, json={'conditions': conditions})


def test_set_lock_persists_normalized_condition(client, make_user, make_project,
                                                bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    scene_id = _create_scene(client, headers, project.project_id)
    _make_variable(project.project_id, 'affection_lin')

    resp = _put_lock(client, headers, project.project_id, scene_id, {
        'variable': 'affection_lin', 'op': '>=', 'value': '50'})
    assert resp.status_code == 200
    assert resp.get_json()['data']['conditions'] == {
        'variable': 'affection_lin', 'op': '>=', 'value': 50}

    row = db.session.get(SceneLock, scene_id)
    assert row is not None
    assert row.conditions == {'variable': 'affection_lin', 'op': '>=', 'value': 50}


def test_condition_group_is_normalized(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    scene_id = _create_scene(client, headers, project.project_id)
    _make_variable(project.project_id, 'affection_lin')
    _make_variable(project.project_id, 'trust')

    resp = _put_lock(client, headers, project.project_id, scene_id, {
        'mode': 'or',
        'items': [
            {'variable': 'affection_lin', 'op': '>=', 'value': 50},
            {'variable': 'trust', 'op': '==', 'value': 1},
        ],
    })
    assert resp.status_code == 200
    conditions = resp.get_json()['data']['conditions']
    assert conditions['mode'] == 'or'
    assert [item['variable'] for item in conditions['items']] == [
        'affection_lin', 'trust']


def test_clear_lock_deletes_row(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    scene_id = _create_scene(client, headers, project.project_id)
    _make_variable(project.project_id, 'affection_lin')

    assert _put_lock(client, headers, project.project_id, scene_id, {
        'variable': 'affection_lin', 'op': '>=', 'value': 10}).status_code == 200
    assert db.session.get(SceneLock, scene_id) is not None

    cleared = _put_lock(client, headers, project.project_id, scene_id, None)
    assert cleared.status_code == 200
    assert cleared.get_json()['data']['conditions'] is None
    assert db.session.get(SceneLock, scene_id) is None


def test_clear_lock_without_row_is_idempotent(client, make_user, make_project,
                                              bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    scene_id = _create_scene(client, headers, project.project_id)

    for _ in range(2):
        resp = _put_lock(client, headers, project.project_id, scene_id, None)
        assert resp.status_code == 200
        assert resp.get_json()['data']['conditions'] is None


def test_lock_rejects_unknown_variable(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    scene_id = _create_scene(client, headers, project.project_id)

    resp = _put_lock(client, headers, project.project_id, scene_id, {
        'variable': 'nobody_knows', 'op': '>=', 'value': 1})
    assert resp.status_code == 400
    assert '不属于项目' in resp.get_json()['message']
    assert db.session.get(SceneLock, scene_id) is None


def test_lock_rejects_bad_operator(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    scene_id = _create_scene(client, headers, project.project_id)
    _make_variable(project.project_id, 'affection_lin')

    resp = _put_lock(client, headers, project.project_id, scene_id, {
        'variable': 'affection_lin', 'op': '≈', 'value': 1})
    assert resp.status_code == 400
    assert '不支持的条件运算符' in resp.get_json()['message']


def test_lock_rejects_non_object_condition(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    scene_id = _create_scene(client, headers, project.project_id)

    resp = _put_lock(client, headers, project.project_id, scene_id, [1, 2, 3])
    assert resp.status_code == 400
    assert resp.get_json()['message'] == '条件必须是对象'


def test_lock_rejects_scene_of_other_project(client, make_user, make_project,
                                             bearer):
    owner = make_user('owner')
    first = make_project(owner.user_id, title='作品甲')
    second = make_project(owner.user_id, title='作品乙')
    headers = bearer(owner.user_id)
    _create_scene(client, headers, first.project_id)
    foreign_scene = _create_scene(client, headers, second.project_id, title='乙的场景')

    resp = _put_lock(client, headers, first.project_id, foreign_scene, None)
    assert resp.status_code == 404
    assert resp.get_json()['message'] == '场景不存在或不属于该项目'


def test_lock_rejects_missing_scene(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)

    resp = _put_lock(client, headers, project.project_id, 999999, None)
    assert resp.status_code == 404


def test_editor_can_set_lock_and_viewer_cannot(client, make_user, make_project,
                                               make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    viewer = make_user('viewer')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')
    make_member(project.project_id, viewer.user_id, role='viewer')
    headers = bearer(owner.user_id)
    scene_id = _create_scene(client, headers, project.project_id)
    _make_variable(project.project_id, 'affection_lin')
    payload = {'variable': 'affection_lin', 'op': '>=', 'value': 5}

    editor_resp = _put_lock(client, bearer(editor.user_id),
                            project.project_id, scene_id, payload)
    assert editor_resp.status_code == 200

    viewer_resp = _put_lock(client, bearer(viewer.user_id),
                            project.project_id, scene_id, None)
    assert viewer_resp.status_code == 403
    assert db.session.get(SceneLock, scene_id) is not None


def test_list_locks_returns_scene_map(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    scene_a = _create_scene(client, headers, project.project_id, title='甲', order_num=1)
    scene_b = _create_scene(client, headers, project.project_id, title='乙', order_num=2)
    _make_variable(project.project_id, 'affection_lin')

    _put_lock(client, headers, project.project_id, scene_a, {
        'variable': 'affection_lin', 'op': '>=', 'value': 10})
    _put_lock(client, headers, project.project_id, scene_b, {
        'variable': 'affection_lin', 'op': '<', 'value': 10})

    resp = client.get(f'/project/scene_locks/{project.project_id}', headers=headers)
    assert resp.status_code == 200
    data = resp.get_json()['data']
    assert data[str(scene_a)]['op'] == '>='
    assert data[str(scene_b)]['op'] == '<'


def test_list_locks_is_visible_for_public_project(client, make_user, make_project,
                                                  bearer):
    owner = make_user('owner')
    stranger = make_user('stranger')
    project = make_project(owner.user_id, is_public=True)

    resp = client.get(f'/project/scene_locks/{project.project_id}',
                      headers=bearer(stranger.user_id))
    assert resp.status_code == 200
    assert resp.get_json()['data'] == {}


def test_list_locks_hides_private_project(client, make_user, make_project, bearer):
    owner = make_user('owner')
    stranger = make_user('stranger')
    project = make_project(owner.user_id, is_public=False)

    resp = client.get(f'/project/scene_locks/{project.project_id}',
                      headers=bearer(stranger.user_id))
    assert resp.status_code == 404
