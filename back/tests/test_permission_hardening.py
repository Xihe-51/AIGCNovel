# -*- coding: utf-8 -*-
"""视图级权限门槛（第二层防线）。

审计发现 ``project`` 蓝图内 50 个写路由没有视图内显式守卫，只靠
``before_request`` 一个全局兜底。这层兜底一旦被白名单改动、或视图被挂到别的
蓝图，越权就直接穿透。

本文件用「直接调用视图函数」的方式绕开 ``before_request``，逐个钉住最低角色；
再用少量 HTTP 用例确认端到端行为与玩家侧功能不回退。
"""
import itertools

import pytest
from flask import request as flask_request

from app import db
from app.models import (BranchPath, Character, CharacterAvatar,
                        CharacterAvatarLayer, Scene, ScriptContent)
from app.project import (branch_views, gallery_views, publish_views,
                         version_views, views)

OWNER_ONLY = '仅项目所有者可执行该操作'
EDITOR_ONLY = '只读成员无权修改项目'
NOT_FOUND = '项目不存在或无权访问'

_seq = itertools.count(1)


def _setup(client, make_user, make_project, make_member, bearer, role=None):
    """作者建好项目 + 一个场景；按需再拉一个指定角色的协作者。

    用自增序号生成唯一用户名 —— 同一用例多次调用也不会撞 ``email`` 唯一约束。
    """
    n = next(_seq)
    owner = make_user(f'owner{n}')
    project = make_project(owner.user_id, title='权限靶子')
    headers = bearer(owner.user_id)

    scene = client.post('/project/scenes', headers=headers, json={
        'project_id': project.project_id, 'title': '原始场景', 'order_num': 1})
    assert scene.status_code == 201

    actor = owner
    if role:
        actor = make_user(f'actor_{role}_{n}')
        make_member(project.project_id, actor.user_id, role=role)
    return owner, project, actor, scene.get_json()['data']['scene_id']


# ==================== 第一层：_require_owned_project 已是 editor 门槛 ====================

def test_require_owned_project_rejects_viewer(app, client, make_user,
                                             make_project, make_member, bearer):
    _, project, viewer, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='viewer')

    with app.test_request_context(headers=bearer(viewer.user_id)):
        row, err = views._require_owned_project(project.project_id)

    assert row is None
    assert err[1] == 403
    assert err[0].get_json()['message'] == EDITOR_ONLY


def test_require_owned_project_allows_editor(app, client, make_user,
                                            make_project, make_member, bearer):
    _, project, editor, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='editor')

    with app.test_request_context(headers=bearer(editor.user_id)):
        row, err = views._require_owned_project(project.project_id)

    assert err is None
    assert row.project_id == project.project_id


# ==================== 发布 / 版本恢复：owner 专属 ====================

def test_publish_project_requires_owner_at_view_layer(app, client, make_user,
                                                      make_project, make_member, bearer):
    _, project, editor, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='editor')

    with app.test_request_context(headers=bearer(editor.user_id), method='POST',
                                  json={'is_public': True, 'force': True}):
        resp = publish_views.publish_project(project.project_id)

    assert resp[1] == 403
    assert resp[0].get_json()['message'] == OWNER_ONLY


def test_restore_version_requires_owner_at_view_layer(app, client, make_user,
                                                      make_project, make_member, bearer):
    owner, project, editor, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='editor')

    created = client.post(f'/project/versions/{project.project_id}',
                          headers=bearer(owner.user_id), json={'label': '初始快照'})
    assert created.status_code == 201
    version_id = created.get_json()['data']['version_id']

    with app.test_request_context(headers=bearer(editor.user_id), method='POST'):
        resp = version_views.restore_project_version(project.project_id, version_id)

    assert resp[1] == 403
    assert resp[0].get_json()['message'] == OWNER_ONLY


def test_editor_can_create_version_but_not_publish(client, make_user, make_project,
                                                   make_member, bearer):
    _, project, editor, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='editor')
    headers = bearer(editor.user_id)

    created = client.post(f'/project/versions/{project.project_id}',
                          headers=headers, json={'label': '协作者快照'})
    assert created.status_code == 201

    publish = client.post(f'/project/publish/{project.project_id}',
                          headers=headers, json={'is_public': True, 'force': True})
    assert publish.status_code == 403
    assert publish.get_json()['message'] == OWNER_ONLY


def test_publish_outsider_is_not_found(client, make_user, make_project, bearer):
    owner = make_user('owner')
    intruder = make_user('intruder')
    project = make_project(owner.user_id)

    resp = client.post(f'/project/publish/{project.project_id}',
                       headers=bearer(intruder.user_id),
                       json={'is_public': True, 'force': True})
    assert resp.status_code == 404
    assert resp.get_json()['message'] == NOT_FOUND


# ==================== 剧情分支：写 editor / 校验 viewer ====================

def test_add_branch_guard_levels_at_view_layer(app, client, make_user, make_project,
                                               make_member, bearer):
    _, project, _, _ = _setup(client, make_user, make_project, make_member, bearer)
    viewer = make_user('branch_viewer')
    editor = make_user('branch_editor')
    outsider = make_user('branch_outsider')
    make_member(project.project_id, viewer.user_id, role='viewer')
    make_member(project.project_id, editor.user_id, role='editor')

    with app.test_request_context(headers=bearer(viewer.user_id), method='POST', json={}):
        assert branch_views.add_branch(project.project_id)[1] == 403

    with app.test_request_context(headers=bearer(editor.user_id), method='POST', json={}):
        editor_resp = branch_views.add_branch(project.project_id)
    assert editor_resp[1] == 400
    assert 'source_content_id' in editor_resp[0].get_json()['message']

    with app.test_request_context(headers=bearer(outsider.user_id), method='POST', json={}):
        assert branch_views.add_branch(project.project_id)[1] == 404


def test_branch_detail_guard_resolves_project_from_path(app, client, make_user,
                                                        make_project, make_member, bearer):
    _, project, viewer, scene_id = _setup(
        client, make_user, make_project, make_member, bearer, role='viewer')

    lines = [ScriptContent(project_id=project.project_id, scene_id=scene_id, order_num=i,
                           content_type='描述', content_text=f'第{i}行') for i in (1, 2)]
    db.session.add_all(lines)
    db.session.flush()
    path = BranchPath(project_id=project.project_id, source_content_id=lines[0].content_id,
                      target_content_id=lines[1].content_id)
    db.session.add(path)
    db.session.commit()

    with app.test_request_context(headers=bearer(viewer.user_id), method='PUT', json={}):
        assert branch_views.modify_branch(path.path_id)[1] == 403

    with app.test_request_context(headers=bearer(viewer.user_id), method='DELETE', json={}):
        assert branch_views.remove_branch(path.path_id)[1] == 403

    db.session.expire_all()
    assert db.session.get(BranchPath, path.path_id) is not None


def test_batch_branches_editor_ok_viewer_denied(client, make_user, make_project,
                                                make_member, bearer):
    _, project, editor, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='editor')
    viewer = make_user('viewer_of_batch')
    make_member(project.project_id, viewer.user_id, role='viewer')

    url = f'/project/branches/{project.project_id}/batch'
    ok = client.post(url, headers=bearer(editor.user_id),
                     json={'branches': [], 'replace': False})
    assert ok.status_code == 200

    denied = client.post(url, headers=bearer(viewer.user_id),
                         json={'branches': [], 'replace': False})
    assert denied.status_code == 403
    assert denied.get_json()['message'] == EDITOR_ONLY


@pytest.mark.parametrize('role, expected', [
    ('viewer', 200),
    (None, 404),
])
def test_validate_story_is_read_only_for_members(role, expected, client, make_user,
                                                 make_project, make_member, bearer):
    if role:
        _, project, actor, _ = _setup(
            client, make_user, make_project, make_member, bearer, role=role)
    else:
        owner = make_user('owner')
        project = make_project(owner.user_id)
        actor = make_user('outsider')

    resp = client.post(f'/project/story_graph/{project.project_id}/validate',
                       headers=bearer(actor.user_id))
    assert resp.status_code == expected


# ==================== 玩家侧：成员不再被「公开或作者」挡住 ====================

def test_viewer_can_read_and_write_own_meta_in_private_project(
        client, make_user, make_project, make_member, bearer):
    _, project, viewer, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='viewer')

    resp = client.put(f'/project/meta/{project.project_id}',
                      headers=bearer(viewer.user_id), json={'variables': {}})
    assert resp.status_code == 200

    fetched = client.get(f'/project/meta/{project.project_id}',
                         headers=bearer(viewer.user_id))
    assert fetched.status_code == 200


def test_viewer_can_record_play_event_in_private_project(
        client, make_user, make_project, make_member, bearer):
    _, project, viewer, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='viewer')

    resp = client.post(f'/project/play_event/{project.project_id}',
                       headers=bearer(viewer.user_id),
                       json={'session_id': 's-1', 'event_type': 'start'})
    assert resp.status_code == 200


def test_outsider_still_blocked_from_private_play_event(
        client, make_user, make_project, bearer):
    owner = make_user('owner')
    intruder = make_user('intruder')
    project = make_project(owner.user_id)

    resp = client.post(f'/project/play_event/{project.project_id}',
                       headers=bearer(intruder.user_id),
                       json={'session_id': 's-2', 'event_type': 'start'})
    assert resp.status_code == 403
    assert resp.get_json()['message'] == '项目未公开'


# ==================== 音乐鉴赏解锁：需要项目可读性 ====================

def test_unlock_music_requires_readable_project(app, client, make_user, make_project,
                                               make_member, bearer):
    _, project, editor, scene_id = _setup(
        client, make_user, make_project, make_member, bearer, role='editor')
    outsider = make_user('music_outsider')

    scene = db.session.get(Scene, scene_id)
    scene.music_url = '/static/music/theme.wav'
    db.session.commit()

    with app.test_request_context(headers=bearer(outsider.user_id), method='POST',
                                  json={'music_url': '/static/music/theme.wav'}):
        denied = gallery_views.unlock_music(project.project_id)
    assert denied[1] == 404
    assert denied[0].get_json()['message'] == NOT_FOUND

    with app.test_request_context(headers=bearer(editor.user_id), method='POST',
                                  json={'music_url': '/static/music/theme.wav'}):
        allowed = gallery_views.unlock_music(project.project_id)
    assert allowed.status_code == 200


# ==================== 第二层：_guard_write_scope 覆盖遗留角色/立绘/场景文件接口 ====================

def _make_avatar(project_id, name='立绘角色'):
    character = Character(project_id=project_id, name=name, age=18,
                          description='测试', is_main=False)
    db.session.add(character)
    db.session.flush()
    avatar = CharacterAvatar(character_id=character.character_id,
                             image_url='/static/project/%s/image/a.png' % project_id,
                             avatar_type='正常')
    db.session.add(avatar)
    db.session.commit()
    return avatar


def test_guard_write_scope_rejects_viewer_from_json_body(app, client, make_user,
                                                         make_project, make_member, bearer):
    _, project, viewer, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='viewer')

    with app.test_request_context(headers=bearer(viewer.user_id), method='POST',
                                  json={'project_id': project.project_id}):
        err = views._guard_write_scope()

    assert err is not None
    assert err[1] == 403
    assert err[0].get_json()['message'] == EDITOR_ONLY


def test_guard_write_scope_allows_editor_from_json_body(app, client, make_user,
                                                        make_project, make_member, bearer):
    _, project, editor, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='editor')

    with app.test_request_context(headers=bearer(editor.user_id), method='POST',
                                  json={'project_id': project.project_id}):
        assert views._guard_write_scope() is None


def test_guard_write_scope_resolves_avatar_from_path(app, client, make_user,
                                                     make_project, make_member, bearer):
    _, project, viewer, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='viewer')
    avatar = _make_avatar(project.project_id)

    with app.test_request_context(headers=bearer(viewer.user_id), method='POST'):
        flask_request.view_args = {'avatar_id': avatar.avatar_id}
        err = views._guard_write_scope()

    assert err is not None
    assert err[1] == 403


def test_guard_write_scope_resolves_layer_from_path(app, client, make_user,
                                                    make_project, make_member, bearer):
    _, project, viewer, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='viewer')
    avatar = _make_avatar(project.project_id)
    layer = CharacterAvatarLayer(avatar_id=avatar.avatar_id,
                                 image_url='/static/project/%s/image/l.png' % project.project_id,
                                 layer_name='微笑', layer_type='expression')
    db.session.add(layer)
    db.session.commit()

    with app.test_request_context(headers=bearer(viewer.user_id), method='POST'):
        flask_request.view_args = {'layer_id': layer.layer_id}
        err = views._guard_write_scope()

    assert err is not None
    assert err[1] == 403


def test_guard_write_scope_resolves_project_from_multipart_form(app, client, make_user,
                                                                make_project, make_member, bearer):
    _, project, viewer, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='viewer')

    with app.test_request_context(
            '/', method='POST', headers=bearer(viewer.user_id),
            data={'project_id': str(project.project_id), 'file_type': 'image'},
            content_type='multipart/form-data'):
        err = views._guard_write_scope()

    assert err is not None
    assert err[1] == 403


def test_guard_write_scope_passes_when_project_unresolvable(app, client, make_user,
                                                            make_project, bearer):
    owner = make_user('owner')
    make_project(owner.user_id)

    with app.test_request_context(headers=bearer(owner.user_id), method='POST',
                                  json={'title': '新建类请求，无项目上下文'}):
        assert views._guard_write_scope() is None


def test_viewer_cannot_create_character_via_http(client, make_user, make_project,
                                                 make_member, bearer):
    _, project, viewer, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='viewer')
    payload = {'project_id': project.project_id, 'name': '闯入角色',
               'age': 20, 'description': '不该被创建', 'is_main': False}

    denied = client.post('/project/create_character',
                         headers=bearer(viewer.user_id), json=payload)
    assert denied.status_code == 403
    assert denied.get_json()['message'] == EDITOR_ONLY


def test_editor_can_create_character_via_http(client, make_user, make_project,
                                              make_member, bearer):
    _, project, editor, _ = _setup(
        client, make_user, make_project, make_member, bearer, role='editor')
    payload = {'project_id': project.project_id, 'name': '协作者角色',
               'age': 22, 'description': '允许创建', 'is_main': False}

    ok = client.post('/project/create_character',
                     headers=bearer(editor.user_id), json=payload)
    assert ok.status_code == 200
