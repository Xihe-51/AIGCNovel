# -*- coding: utf-8 -*-
"""鉴权与项目归属护栏：security.init_auth + project._project_scope_guard。

这两层是「登录了能不能动别人项目」的唯一防线，改动权限体系前先把现状钉死。
"""


def test_private_endpoint_requires_token(client):
    resp = client.get('/project/projects')
    assert resp.status_code == 401
    assert resp.get_json()['success'] is False


def test_header_user_id_alone_is_not_enough(client):
    """旧实现只认 X-User-Id，可任意伪造；现在必须带 token。"""
    resp = client.get('/project/projects', headers={'X-User-Id': '1'})
    assert resp.status_code == 401


def test_invalid_token_rejected(client):
    resp = client.get('/project/projects',
                      headers={'Authorization': 'Bearer not-a-jwt'})
    assert resp.status_code == 401


def test_header_identity_must_match_token(client, make_user, bearer):
    owner = make_user('owner')
    other = make_user('other')
    headers = dict(bearer(owner.user_id), **{'X-User-Id': str(other.user_id)})
    resp = client.get('/project/projects', headers=headers)
    assert resp.status_code == 403


def test_public_project_list_is_open(client, make_user, make_project):
    owner = make_user('owner')
    make_project(owner.user_id, title='公开作品', is_public=True)
    make_project(owner.user_id, title='私密作品', is_public=False)

    resp = client.get('/project/projectAll')
    assert resp.status_code == 200
    titles = [item['title'] for item in resp.get_json()['data']]
    assert titles == ['公开作品']


def test_own_project_readable(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id, title='我的作品')

    resp = client.get(f'/project/project/{project.project_id}',
                      headers=bearer(owner.user_id))
    assert resp.status_code == 200
    assert resp.get_json()['data']['title'] == '我的作品'


def test_other_users_project_is_not_found(client, make_user, make_project, bearer):
    owner = make_user('owner')
    intruder = make_user('intruder')
    project = make_project(owner.user_id, title='私密作品')

    resp = client.get(f'/project/project/{project.project_id}',
                      headers=bearer(intruder.user_id))
    assert resp.status_code == 404


def test_public_project_is_readable_but_not_writable(client, make_user, make_project, bearer):
    owner = make_user('owner')
    visitor = make_user('visitor')
    project = make_project(owner.user_id, title='公开作品', is_public=True)
    headers = bearer(visitor.user_id)

    read = client.get(f'/project/project/{project.project_id}', headers=headers)
    assert read.status_code == 200
    assert read.get_json()['data']['title'] == '公开作品'

    write = client.put(f'/project/project/{project.project_id}',
                       json={'title': '被篡改'}, headers=headers)
    assert write.status_code == 404


def test_create_scene_validates_project_ownership(client, make_user, make_project, bearer):
    owner = make_user('owner')
    intruder = make_user('intruder')
    project = make_project(owner.user_id, title='私密作品')

    resp = client.post('/project/scenes', headers=bearer(intruder.user_id), json={
        'project_id': project.project_id,
        'title': '偷偷插入的场景',
        'order_num': 1,
    })
    assert resp.status_code == 404
