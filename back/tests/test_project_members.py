# -*- coding: utf-8 -*-
"""项目协作者与角色语义。

钉死三件事：

1. 角色可见性：项目列表/详情对作者与协作者都返回 ``role`` 与 ``can_edit``；
2. 写权限门槛：owner / editor 可写，viewer 只读（写 → 403），非成员写 → 404；
3. 成员管理：只有 owner 能邀请 / 改角色 / 移出，owner 本人不可被邀请或移出。
"""
import pytest

from app import db
from app.models import ProjectMember, ProjectRelease, Scene
from app.project.permissions import ROLE_EDITOR, ROLE_OWNER, load_project


def _create_scene(client, headers, project_id, title='新场景'):
    return client.post('/project/scenes', headers=headers, json={
        'project_id': project_id,
        'title': title,
        'order_num': 1,
    })


def test_project_list_reports_owner_role(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id, title='我的作品')

    resp = client.get('/project/projects', headers=bearer(owner.user_id))
    assert resp.status_code == 200
    item = next(p for p in resp.get_json()['data'] if p['project_id'] == project.project_id)
    assert item['role'] == 'owner'
    assert item['can_edit'] is True


def test_invited_member_sees_project_in_list(client, make_user, make_project,
                                             make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    project = make_project(owner.user_id, title='协作作品')
    make_member(project.project_id, editor.user_id, role='editor')

    resp = client.get('/project/projects', headers=bearer(editor.user_id))
    assert resp.status_code == 200
    item = next(p for p in resp.get_json()['data'] if p['project_id'] == project.project_id)
    assert item['role'] == 'editor'
    assert item['can_edit'] is True


def test_viewer_role_is_read_only(client, make_user, make_project, make_member, bearer):
    owner = make_user('owner')
    viewer = make_user('viewer')
    project = make_project(owner.user_id, title='只读作品')
    make_member(project.project_id, viewer.user_id, role='viewer')

    listing = client.get('/project/projects', headers=bearer(viewer.user_id))
    item = next(p for p in listing.get_json()['data']
                if p['project_id'] == project.project_id)
    assert item['role'] == 'viewer'
    assert item['can_edit'] is False

    write = _create_scene(client, bearer(viewer.user_id), project.project_id)
    assert write.status_code == 403


def test_editor_can_write_content(client, make_user, make_project, make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')

    resp = _create_scene(client, bearer(editor.user_id), project.project_id)
    assert resp.status_code == 201


def test_non_member_write_is_not_found(client, make_user, make_project, bearer):
    owner = make_user('owner')
    intruder = make_user('intruder')
    project = make_project(owner.user_id, title='私密作品')

    resp = _create_scene(client, bearer(intruder.user_id), project.project_id)
    assert resp.status_code == 404


def test_owner_lists_members_with_self_first(client, make_user, make_project,
                                             make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')

    resp = client.get(f'/project/{project.project_id}/members',
                      headers=bearer(owner.user_id))
    assert resp.status_code == 200
    data = resp.get_json()['data']
    assert data[0]['user_id'] == owner.user_id
    assert data[0]['is_owner'] is True
    assert data[1]['user_id'] == editor.user_id
    assert data[1]['role'] == 'editor'


def test_viewer_can_list_members(client, make_user, make_project, make_member, bearer):
    owner = make_user('owner')
    viewer = make_user('viewer')
    project = make_project(owner.user_id)
    make_member(project.project_id, viewer.user_id, role='viewer')

    resp = client.get(f'/project/{project.project_id}/members',
                      headers=bearer(viewer.user_id))
    assert resp.status_code == 200


def test_owner_can_invite_member(client, make_user, make_project, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    project = make_project(owner.user_id)

    resp = client.post(f'/project/{project.project_id}/members',
                       headers=bearer(owner.user_id),
                       json={'user_id': editor.user_id, 'role': 'editor'})
    assert resp.status_code == 200
    assert resp.get_json()['data']['role'] == 'editor'
    assert ProjectMember.query.filter_by(
        project_id=project.project_id, user_id=editor.user_id).count() == 1


def test_invite_is_idempotent_and_updates_role(client, make_user, make_project,
                                               make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')

    resp = client.post(f'/project/{project.project_id}/members',
                       headers=bearer(owner.user_id),
                       json={'user_id': editor.user_id, 'role': 'viewer'})
    assert resp.status_code == 200
    rows = ProjectMember.query.filter_by(
        project_id=project.project_id, user_id=editor.user_id).all()
    assert len(rows) == 1
    assert rows[0].role == 'viewer'


def test_editor_cannot_manage_members(client, make_user, make_project,
                                      make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    newcomer = make_user('newcomer')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')

    resp = client.post(f'/project/{project.project_id}/members',
                       headers=bearer(editor.user_id),
                       json={'user_id': newcomer.user_id, 'role': 'viewer'})
    assert resp.status_code == 403


def test_cannot_invite_project_owner(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)

    resp = client.post(f'/project/{project.project_id}/members',
                       headers=bearer(owner.user_id),
                       json={'user_id': owner.user_id, 'role': 'editor'})
    assert resp.status_code == 400


def test_cannot_assign_owner_role(client, make_user, make_project, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    project = make_project(owner.user_id)

    resp = client.post(f'/project/{project.project_id}/members',
                       headers=bearer(owner.user_id),
                       json={'user_id': editor.user_id, 'role': 'owner'})
    assert resp.status_code == 400


def test_owner_can_update_member_role(client, make_user, make_project,
                                      make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')

    resp = client.put(f'/project/{project.project_id}/members/{editor.user_id}',
                      headers=bearer(owner.user_id), json={'role': 'viewer'})
    assert resp.status_code == 200
    assert resp.get_json()['data']['role'] == 'viewer'


def test_owner_can_remove_member(client, make_user, make_project,
                                 make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')

    resp = client.delete(f'/project/{project.project_id}/members/{editor.user_id}',
                         headers=bearer(owner.user_id))
    assert resp.status_code == 200
    assert ProjectMember.query.filter_by(
        project_id=project.project_id, user_id=editor.user_id).count() == 0


def test_cannot_remove_project_owner(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)

    resp = client.delete(f'/project/{project.project_id}/members/{owner.user_id}',
                         headers=bearer(owner.user_id))
    assert resp.status_code == 400


def test_personal_project_list_includes_collaboration(client, make_user, make_project,
                                                      make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    make_project(editor.user_id, title='自己的作品')
    shared = make_project(owner.user_id, title='协作的作品')
    make_member(shared.project_id, editor.user_id, role='editor')

    resp = client.get('/user/projects', headers=bearer(editor.user_id))
    assert resp.status_code == 200
    data = resp.get_json()['data']
    roles = {p['title']: p['role'] for p in data['projects']}
    assert roles['自己的作品'] == 'owner'
    assert roles['协作的作品'] == 'editor'
    assert data['total'] == 2


def test_personal_statistics_counts_collaboration(client, make_user, make_project,
                                                  make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    make_project(editor.user_id, title='自己的作品')
    shared = make_project(owner.user_id, title='协作的作品')
    make_member(shared.project_id, editor.user_id, role='editor')

    resp = client.get('/user/statistics', headers=bearer(editor.user_id))
    assert resp.status_code == 200
    assert resp.get_json()['data']['project_count'] == 2


def test_role_gate_is_enforced_below_before_request(make_user, make_project,
                                                    make_member):
    """接口级校验本身就要拦住低权限，不能只靠蓝图 before_request 兜底。

    ``_owned_project`` 全仓 60 余处调用默认只要求「是成员」，一旦某个视图
    被挂到别的蓝图或 before_request 被调整，只有 ``minimum`` 这一层能兜住。
    """
    owner = make_user('owner')
    editor = make_user('editor')
    viewer = make_user('viewer')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')
    make_member(project.project_id, viewer.user_id, role='viewer')

    _, _, viewer_write = load_project(project.project_id, viewer.user_id, ROLE_EDITOR)
    assert viewer_write[1] == 403

    _, _, viewer_release = load_project(project.project_id, viewer.user_id, ROLE_OWNER)
    assert viewer_release[1] == 403

    _, role, editor_release = load_project(project.project_id, editor.user_id, ROLE_OWNER)
    assert role == 'editor'
    assert editor_release[1] == 403

    _, role, owner_release = load_project(project.project_id, owner.user_id, ROLE_OWNER)
    assert role == 'owner'
    assert owner_release is None


def _owner_setup(client, bearer, make_user, make_project):
    """作者准备一份可写内容：场景 + 台词 + 一次发布记录。"""
    owner = make_user('owner')
    project = make_project(owner.user_id, title='越权靶子')
    headers = bearer(owner.user_id)

    scene = client.post('/project/scenes', headers=headers, json={
        'project_id': project.project_id, 'title': '原始场景', 'order_num': 1})
    assert scene.status_code == 201
    scene_id = scene.get_json()['data']['scene_id']

    dialogue = client.post('/project/dialogues', headers=headers, json={
        'project_id': project.project_id, 'scene_id': scene_id,
        'content_type': '描述', 'content_text': '原始台词', 'order_num': 1})
    assert dialogue.status_code == 201

    release = client.post(f'/project/releases/{project.project_id}',
                          headers=headers, json={'notes': '初始发布'})
    assert release.status_code == 201
    release_id = release.get_json()['data']['release_id']

    return owner, project, scene_id, release_id


WRITE_ACTIONS = ('create_scene', 'update_scene', 'delete_scene', 'create_dialogue',
                 'set_scene_lock', 'create_release', 'rollback_release')


def _write_call(action, project_id, scene_id, release_id):
    if action == 'create_scene':
        return 'post', '/project/scenes', {
            'project_id': project_id, 'title': '越权新建', 'order_num': 9}
    if action == 'update_scene':
        return 'put', f'/project/scenes/{scene_id}', {'title': '越权改名'}
    if action == 'delete_scene':
        return 'delete', f'/project/scenes/{scene_id}', None
    if action == 'create_dialogue':
        return 'post', '/project/dialogues', {
            'project_id': project_id, 'scene_id': scene_id,
            'content_type': '描述', 'content_text': '越权台词', 'order_num': 2}
    if action == 'set_scene_lock':
        return 'put', f'/project/scene_locks/{project_id}/{scene_id}', {
            'conditions': None}
    if action == 'create_release':
        return 'post', f'/project/releases/{project_id}', {'notes': '越权发布'}
    return 'post', f'/project/releases/{project_id}/{release_id}/rollback', {}


@pytest.mark.parametrize('action', WRITE_ACTIONS)
def test_viewer_cannot_write_any_project_content(action, client, make_user,
                                                 make_project, make_member, bearer):
    """viewer 对全部写接口都应 403，且请求不得产生任何落库改动。"""
    owner, project, scene_id, release_id = _owner_setup(
        client, bearer, make_user, make_project)
    viewer = make_user('viewer')
    make_member(project.project_id, viewer.user_id, role='viewer')

    method, url, payload = _write_call(
        action, project.project_id, scene_id, release_id)
    resp = getattr(client, method)(url, headers=bearer(viewer.user_id), json=payload)

    assert resp.status_code == 403
    assert resp.get_json()['message'] == '只读成员无权修改项目'

    scene = db.session.get(Scene, scene_id)
    assert scene is not None
    assert scene.title == '原始场景'
    assert ProjectRelease.query.filter_by(
        project_id=project.project_id).count() == 1
