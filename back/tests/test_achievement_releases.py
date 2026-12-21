"""草稿、发布快照和玩家解锁在删除、重新发布及回滚时使用稳定的成就 ID。"""
import pytest
from sqlalchemy import text

from app import db
from app.models import Achievement, AchievementUnlock
from app.project.version_service import build_snapshot, restore_snapshot


@pytest.fixture
def book(make_user, make_project, bearer):
    if db.engine.dialect.name == 'sqlite':
        db.session.execute(text('PRAGMA foreign_keys=ON'))
    owner = make_user()
    project = make_project(owner.user_id)
    reader = make_user('reader')
    try:
        yield project, bearer(owner.user_id), bearer(reader.user_id)
    finally:
        db.session.rollback()
        if db.engine.dialect.name == 'sqlite':
            db.session.execute(text('PRAGMA foreign_keys=OFF'))


def _post(client, path, headers, **body):
    response = client.post('/project/' + path, headers=headers, json=body)
    assert response.status_code in (200, 201), response.get_json()
    return response.get_json()['data']


def _list(client, pid, headers):
    response = client.get(f'/project/achievements/{pid}', headers=headers)
    assert response.status_code == 200
    return response.get_json()['data']


def _create(client, pid, author):
    return _post(client, f'achievements/{pid}', author, title='抵达终点',
                 condition={'type': 'finish'})['achievement_id']


def test_draft_delete_preserves_existing_and_new_unlocks(book, client, make_user, bearer):
    project, author, reader = book
    pid = project.project_id
    aid = _create(client, pid, author)
    first = _post(client, f'releases/{pid}', author)
    check = f'achievements/{pid}/check'
    assert _post(client, check, reader, finished=True)['unlocked_ids'] == [aid]

    path = f'/project/achievements/{pid}/{aid}'
    assert client.delete(path, headers=author).status_code == 200
    assert _list(client, pid, author) == []
    assert _post(client, check, author, finished=True)['unlocked_ids'] == []
    assert client.put(path, headers=author, json={'title': '改名'}).status_code == 404
    assert client.delete(path, headers=author).status_code == 404
    assert _list(client, pid, reader)[0]['unlocked']
    assert _post(client, check, reader, finished=True)['newly_unlocked'] == []

    another = bearer(make_user('new-reader').user_id)
    assert not _list(client, pid, another)[0]['unlocked']
    assert _post(client, check, another, finished=True)['newly_unlocked'][0]['achievement_id'] == aid
    assert _post(client, check, another, finished=True)['newly_unlocked'] == []
    assert AchievementUnlock.query.count() == 2

    second = _post(client, f'releases/{pid}', author)
    assert second['version_id'] != first['version_id']
    assert _list(client, pid, reader) == []
    assert _post(client, check, reader, finished=True)['unlocked_ids'] == []
    pinned = check + '?play_version=' + str(first['version_id'])
    assert _post(client, pinned, reader, finished=True)['unlocked_ids'] == [aid]
    _post(client, f'releases/{pid}/{first["release_id"]}/rollback', author)
    assert _list(client, pid, author)[0]['achievement_id'] == aid
    assert _list(client, pid, another)[0]['unlocked']
    assert _post(client, check, reader, finished=True)['newly_unlocked'] == []


def test_restore_omitting_achievement_keeps_published_progress(book, client):
    project, author, reader = book
    pid = project.project_id
    empty = build_snapshot(pid)
    aid = _create(client, pid, author)
    _post(client, f'releases/{pid}', author)
    visible = build_snapshot(pid)
    _post(client, f'achievements/{pid}/check', reader, finished=True)
    restore_snapshot(pid, project.user_id, empty)
    assert build_snapshot(pid) == empty
    assert _list(client, pid, reader)[0]['unlocked']
    restore_snapshot(pid, project.user_id, visible)
    assert build_snapshot(pid) == visible
    assert AchievementUnlock.query.one().achievement_id == aid


def test_legacy_missing_parent_is_repaired_only_when_earned(book, client):
    project, author, reader = book
    pid = project.project_id
    aid = _create(client, pid, author)
    _post(client, f'releases/{pid}', author)
    # 模拟升级前的物理删除，发布快照仍然有效。
    db.session.delete(db.session.get(Achievement, aid))
    db.session.commit()
    check = f'achievements/{pid}/check'
    assert _post(client, check, reader, finished=False)['newly_unlocked'] == []
    assert db.session.get(Achievement, aid) is None
    assert _post(client, check, reader, finished=True)['unlocked_ids'] == [aid]
    assert db.session.get(Achievement, aid).deleted_at is not None
    assert _list(client, pid, author) == []
    assert _list(client, pid, reader)[0]['unlocked']
    assert _post(client, check, reader, finished=True)['newly_unlocked'] == []
