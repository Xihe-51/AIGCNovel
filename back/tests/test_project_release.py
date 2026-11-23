# -*- coding: utf-8 -*-
"""作品发布与回滚。

这条链路的风险等级最高：``rollback`` 会整段覆盖项目剧本，快照若被错误解读
就会造成用户内容丢失。这里钉死四件事：

1. 发布：``release_no`` 从 1 起单调自增，发布同时把项目置为公开；
2. 可见性：更新日志在未公开时 403，公开后匿名可读；
3. 越权：只有 owner 能发布/回滚，editor 403、非成员 404；
4. 回滚：能还原到快照、会先产出一份「恢复前自动备份」、拒绝跨项目与损坏快照。
"""

from app import db
from app.models import Project, ProjectRelease, ProjectVersion, Scene


def _create_scene(client, headers, project_id, title='场景一'):
    resp = client.post('/project/scenes', headers=headers, json={
        'project_id': project_id, 'title': title, 'order_num': 1})
    assert resp.status_code == 201
    return resp.get_json()['data']['scene_id']


def _publish(client, headers, project_id, notes=''):
    return client.post(f'/project/releases/{project_id}',
                       headers=headers, json={'notes': notes})


def test_publish_creates_first_release_and_makes_project_public(
        client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id, title='首发作品')
    headers = bearer(owner.user_id)
    _create_scene(client, headers, project.project_id)

    resp = _publish(client, headers, project.project_id, notes='首次发布')
    assert resp.status_code == 201

    data = resp.get_json()['data']
    assert data['release_no'] == 1
    assert data['notes'] == '首次发布'
    assert data['is_latest'] is True
    assert data['stats']['scene_count'] == 1

    db.session.expire_all()
    assert bool(db.session.get(Project, project.project_id).is_public) is True


def test_release_no_increments_on_each_publish(client, make_user, make_project,
                                               bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    _create_scene(client, headers, project.project_id)

    first = _publish(client, headers, project.project_id)
    second = _publish(client, headers, project.project_id)
    assert first.get_json()['data']['release_no'] == 1
    assert second.get_json()['data']['release_no'] == 2

    listing = client.get(f'/project/releases/{project.project_id}', headers=headers)
    assert listing.status_code == 200
    releases = listing.get_json()['data']['releases']
    assert [r['release_no'] for r in releases] == [2, 1]
    assert releases[0]['is_latest'] is True
    assert releases[1]['is_latest'] is False


def test_publish_requires_owner(client, make_user, make_project, make_member,
                                bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    viewer = make_user('viewer')
    intruder = make_user('intruder')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')
    make_member(project.project_id, viewer.user_id, role='viewer')

    editor_resp = _publish(client, bearer(editor.user_id), project.project_id)
    assert editor_resp.status_code == 403
    assert editor_resp.get_json()['message'] == '仅项目所有者可执行该操作'

    viewer_resp = _publish(client, bearer(viewer.user_id), project.project_id)
    assert viewer_resp.status_code == 403

    intruder_resp = _publish(client, bearer(intruder.user_id), project.project_id)
    assert intruder_resp.status_code == 404

    assert ProjectRelease.query.filter_by(
        project_id=project.project_id).count() == 0


def test_list_releases_is_readable_by_viewer(client, make_user, make_project,
                                             make_member, bearer):
    owner = make_user('owner')
    viewer = make_user('viewer')
    project = make_project(owner.user_id)
    make_member(project.project_id, viewer.user_id, role='viewer')
    _publish(client, bearer(owner.user_id), project.project_id)

    resp = client.get(f'/project/releases/{project.project_id}',
                      headers=bearer(viewer.user_id))
    assert resp.status_code == 200
    assert len(resp.get_json()['data']['releases']) == 1


def test_public_releases_hidden_until_published(client, make_user, make_project,
                                                bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id, title='未公开作品')
    headers = bearer(owner.user_id)

    hidden = client.get(f'/project/public_releases/{project.project_id}',
                        headers=headers)
    assert hidden.status_code == 403
    assert hidden.get_json()['message'] == '项目未公开'

    _publish(client, headers, project.project_id, notes='可以看了')

    shown = client.get(f'/project/public_releases/{project.project_id}',
                       headers=headers)
    assert shown.status_code == 200
    releases = shown.get_json()['data']['releases']
    assert [r['notes'] for r in releases] == ['可以看了']


def test_public_releases_is_anonymous(client, make_user, make_project, bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    _publish(client, bearer(owner.user_id), project.project_id)

    resp = client.get(f'/project/public_releases/{project.project_id}')
    assert resp.status_code == 200
    assert len(resp.get_json()['data']['releases']) == 1


def test_public_releases_reports_missing_project(client):
    resp = client.get('/project/public_releases/999999')
    assert resp.status_code == 404


def test_rollback_restores_previous_snapshot(client, make_user, make_project,
                                             bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    scene_id = _create_scene(client, headers, project.project_id, title='原始标题')

    release_id = _publish(client, headers, project.project_id).get_json()[
        'data']['release_id']

    scene = db.session.get(Scene, scene_id)
    scene.title = '改后的标题'
    db.session.commit()

    resp = client.post(
        f'/project/releases/{project.project_id}/{release_id}/rollback',
        headers=headers)
    assert resp.status_code == 200

    result = resp.get_json()['data']
    assert result['scenes_updated'] == 1
    assert result['backup_version_id'] > 0

    db.session.expire_all()
    assert db.session.get(Scene, scene_id).title == '原始标题'

    labels = [v.label for v in
              ProjectVersion.query.filter_by(project_id=project.project_id).all()]
    assert '恢复前自动备份' in labels


def test_rollback_rejects_release_from_other_project(client, make_user, make_project,
                                                     bearer):
    owner = make_user('owner')
    first = make_project(owner.user_id, title='作品甲')
    second = make_project(owner.user_id, title='作品乙')
    headers = bearer(owner.user_id)
    _create_scene(client, headers, first.project_id)

    release_id = _publish(client, headers, first.project_id).get_json()[
        'data']['release_id']

    resp = client.post(
        f'/project/releases/{second.project_id}/{release_id}/rollback',
        headers=headers)
    assert resp.status_code == 404
    assert resp.get_json()['message'] == '发布记录不存在'


def test_rollback_rejects_corrupted_snapshot(client, make_user, make_project,
                                             bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)
    _create_scene(client, headers, project.project_id)

    release = _publish(client, headers, project.project_id).get_json()['data']

    version = db.session.get(ProjectVersion, release['version_id'])
    version.snapshot = '{"scenes": ['
    db.session.commit()

    resp = client.post(
        f'/project/releases/{project.project_id}/{release["release_id"]}/rollback',
        headers=headers)
    assert resp.status_code == 500
    assert resp.get_json()['message'] == '版本数据已损坏，无法回滚'


def test_rollback_requires_owner(client, make_user, make_project, make_member,
                                 bearer):
    owner = make_user('owner')
    editor = make_user('editor')
    project = make_project(owner.user_id)
    make_member(project.project_id, editor.user_id, role='editor')
    release_id = _publish(client, bearer(owner.user_id), project.project_id
                          ).get_json()['data']['release_id']

    resp = client.post(
        f'/project/releases/{project.project_id}/{release_id}/rollback',
        headers=bearer(editor.user_id))
    assert resp.status_code == 403
    assert resp.get_json()['message'] == '仅项目所有者可执行该操作'


def test_rollback_missing_release_is_not_found(client, make_user, make_project,
                                               bearer):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    headers = bearer(owner.user_id)

    resp = client.post(
        f'/project/releases/{project.project_id}/424242/rollback',
        headers=headers)
    assert resp.status_code == 404
    assert resp.get_json()['message'] == '发布记录不存在'
