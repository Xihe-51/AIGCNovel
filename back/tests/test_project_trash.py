# -*- coding: utf-8 -*-
"""项目回收站：软删除 / 恢复 / 彻底删除。

钉死四件事：

1. 删除只入回收站：列表与详情立即不可见，记录本身仍在库里；
2. 软删同时取消公开：回收站里的项目不会出现在公开作品列表，也不会被匿名预览；
3. 恢复：重新回到项目列表，但保持未公开状态（不自动重新公开）；
4. 彻底删除：整行消失，且只有作者本人能操作回收站里的项目。
"""
from app import db
from app.models import Project


def _trash_list(client, headers):
    resp = client.get('/project/trash', headers=headers)
    assert resp.status_code == 200
    return resp.get_json()['data']


def _project_ids(client, headers):
    resp = client.get('/project/projects', headers=headers)
    assert resp.status_code == 200
    return [item['project_id'] for item in resp.get_json()['data']]


def test_delete_moves_project_to_trash(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id, title='待删作品')
    headers = bearer(owner.user_id)

    resp = client.delete(f'/project/project/{project.project_id}', headers=headers)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body['success'] is True
    assert body['message'] == '项目已移入回收站'

    assert project.project_id not in _project_ids(client, headers)
    trash = _trash_list(client, headers)
    assert [item['project_id'] for item in trash] == [project.project_id]
    assert trash[0]['deleted_at'] is not None

    row = db.session.get(Project, project.project_id)
    assert row is not None
    assert row.deleted_at is not None


def test_trashed_project_is_hidden_from_detail_and_public_list(
        client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id, title='公开作品', is_public=True)
    headers = bearer(owner.user_id)

    assert client.get(f'/project/project/{project.project_id}',
                      headers=headers).status_code == 200
    public_before = client.get('/project/projectAll').get_json()['data']
    assert project.project_id in [item['project_id'] for item in public_before]

    client.delete(f'/project/project/{project.project_id}', headers=headers)

    assert client.get(f'/project/project/{project.project_id}',
                      headers=headers).status_code == 404
    assert client.get(f'/project/project/{project.project_id}').status_code in (401, 404)
    public_after = client.get('/project/projectAll').get_json()['data']
    assert project.project_id not in [item['project_id'] for item in public_after]


def test_restore_brings_project_back_but_stays_private(
        client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id, title='公开作品', is_public=True)
    headers = bearer(owner.user_id)

    client.delete(f'/project/project/{project.project_id}', headers=headers)
    resp = client.post(f'/project/project/{project.project_id}/restore', headers=headers)
    assert resp.status_code == 200
    assert resp.get_json()['message'] == '项目已恢复'

    assert project.project_id in _project_ids(client, headers)
    assert _trash_list(client, headers) == []
    assert client.get(f'/project/project/{project.project_id}',
                      headers=headers).status_code == 200

    public = client.get('/project/projectAll').get_json()['data']
    assert project.project_id not in [item['project_id'] for item in public]
    row = db.session.get(Project, project.project_id)
    assert row.is_public is False


def test_purge_removes_project_permanently(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id, title='彻底删除')
    headers = bearer(owner.user_id)
    project_id = project.project_id

    client.delete(f'/project/project/{project_id}', headers=headers)
    resp = client.delete(f'/project/project/{project_id}/purge', headers=headers)
    assert resp.status_code == 200
    assert resp.get_json()['message'] == '项目已彻底删除'

    assert _trash_list(client, headers) == []
    assert db.session.get(Project, project_id) is None

    again = client.delete(f'/project/project/{project_id}/purge', headers=headers)
    assert again.status_code == 400


def test_only_owner_can_manage_trash(client, make_user, make_project,
                                     make_member, bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')
    editor_headers = bearer(editor.user_id)

    assert client.delete(f'/project/project/{project.project_id}',
                         headers=editor_headers).status_code == 400
    assert _trash_list(client, editor_headers) == []

    client.delete(f'/project/project/{project.project_id}', headers=bearer(owner.user_id))

    assert _trash_list(client, editor_headers) == []
    assert client.post(f'/project/project/{project.project_id}/restore',
                       headers=editor_headers).status_code == 400
    assert client.delete(f'/project/project/{project.project_id}/purge',
                         headers=editor_headers).status_code == 400
    assert db.session.get(Project, project.project_id) is not None
