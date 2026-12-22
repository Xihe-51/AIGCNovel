"""素材库与发布前自检使用相同的文件状态，修复只改本项目草稿。"""
import io
from pathlib import Path

from sqlalchemy import event

from app import db, models as m
from tests.test_asset_versions import art, _publish, _check_live
from tests.test_directive_assets import _check, _stage


def _url(a, name):
    return f'/static/project/{a.pid}/image/{name}'


def _post(client, a, name, data, headers=None):
    return client.post(f'/project/assets/{name}/{a.pid}', headers=headers or a.h, json=data)


def _upload(client, a, url, data=b'new', filename='new.png', **extra):
    return client.post(f'/project/assets/replace/{a.pid}', headers=a.h, data={
        'url': url, 'file': (io.BytesIO(data), filename), **extra})


def test_empty_files_block_publish_and_unreferenced_files_never_block(client, art):
    (art.folder / 'layer.png').write_bytes(b'')
    (art.folder / 'unused.png').write_bytes(b'')
    report = _check(client, art)
    assert report['missing_count'] == 1 and report['missing'][0]['url'] == art.layer
    assert '空' in report['missing'][0]['reason']
    check = client.get(f'/project/publish_check/{art.pid}', headers=art.h).get_json()['data']
    assert not check['ready'] and check['stats']['missing_assets'] == 1
    assert _upload(client, art, art.layer).status_code == 200
    assert _check(client, art)['healthy']


def test_asset_nodes_keep_source_scene_and_normalize_local_references(client, art):
    line = db.session.get(m.ScriptContent, art.line)
    line.voice_url = _url(art, 'missing.wav')
    db.session.add(m.BranchPath(project_id=art.pid, source_content_id=art.line,
                                target_content_id=art.line, choice_text='回头', image_url=art.image+'?v=1'))
    db.session.commit()
    _stage(client, art, art.image+'#sprite')
    items = _check(client, art)['items']
    by_kind = {it['kind']: it for it in items}
    for kind in ('voice', 'directive', 'choice'):
        assert by_kind[kind].get('scene_id') == art.sid and by_kind[kind]['content_id'] == art.line
    assert by_kind['choice']['usage_count'] == by_kind['directive']['usage_count'] == 3
    response = _upload(client, art, art.image)
    assert response.status_code == 200
    actual = response.get_json()['data']['url']
    assert db.session.get(m.CharacterAvatar, art.aid).image_url == actual
    assert m.BranchPath.query.one().image_url == actual
    assert m.ContentDirective.query.one().payload['image_url'] == actual


def test_replacement_rejects_empty_wrong_media_and_stale_input(client, art):
    before = set(art.folder.iterdir())
    assert _upload(client, art, art.image, b'').status_code == 400
    assert _upload(client, art, art.image, filename='oops.wav').status_code == 400
    assert set(art.folder.iterdir()) == before
    assert _upload(client, art, art.image).status_code == 200
    after = set(art.folder.iterdir())
    response = _upload(client, art, art.image)
    assert response.status_code == 409
    assert set(art.folder.iterdir()) == after
    assert client.get(art.image).data == b'portrait'


def _scan(client, a):
    result = client.get(f'/project/assets/duplicates/{a.pid}', headers=a.h)
    assert result.status_code == 200, result.get_json()
    return result.get_json()['data']


def _reuse(client, a, target, source, mode='missing', count=1, headers=None):
    return _post(client, a, 'relink', dict(mode=mode, source_url=source, target_url=target,
                                          usage_count=count), headers)


def test_duplicate_scan_reads_only_candidates_on_request(client, art, monkeypatch):
    from app.project import asset_inspection
    original = asset_inspection.file_digest
    hashed = []

    def monitored(path, size):
        hashed.append(Path(path).name)
        return original(path, size)

    monkeypatch.setattr(asset_inspection, 'file_digest', monitored)
    scene = db.session.get(m.Scene, art.sid)
    scene.background_url = art.image + '?v=7'
    scene.music_url = 'https://example.com/song.ogg'
    db.session.commit()
    (art.folder / 'other.png').write_bytes(b'12345678')
    (art.folder / 'copy.webp').write_bytes(b'portrait')
    (art.folder / 'empty.png').touch()
    (art.folder / 'demo.wav').write_bytes(b'portrait')
    (art.folder / 'link.png').symlink_to(art.folder / 'portrait.png')
    assert _check(client, art)['external_count'] == 1 and not hashed
    report = _scan(client, art)
    assert report['total_files'] == 5
    assert sorted(hashed) == ['copy.webp', 'other.png', 'portrait.png']
    assert report['duplicate_count'] == 1 and report['duplicate_bytes'] == len(b'portrait')
    assert len(report['groups']) == 1
    files = report['groups'][0]['files']
    assert [f['usage_count'] for f in files] == [2, 0]
    assert {f['key'] for f in files} == {art.image, _url(art, 'copy.webp')}
    monkeypatch.setattr(asset_inspection, 'SCAN_BYTES', 1)
    skipped = _scan(client, art)
    assert skipped['skipped_files'] == 3 and skipped['groups'] == []


def test_relink_rechecks_bytes_and_only_redirects_current_draft(client, art, make_project):
    copy = _url(art, 'copy.png')
    path = art.folder / 'copy.png'
    path.write_bytes(b'portrait')
    scene = db.session.get(m.Scene, art.sid)
    scene.background_url = copy
    imported = m.Scene(project_id=make_project(art.uid).project_id, order_num=1, title='副本', background_url=copy)
    db.session.add(imported)
    db.session.commit()
    _stage(client, art, copy + '?v=4')
    _publish(client, art)
    assert _scan(client, art)['duplicate_count'] == 1
    path.write_bytes(b'12345678')
    assert _reuse(client, art, copy, art.image, 'duplicate', 2).status_code == 409
    assert scene.background_url == copy
    path.write_bytes(b'portrait')
    assert _reuse(client, art, copy, art.image, 'duplicate', 1).status_code == 409
    result = _reuse(client, art, copy, art.image, 'duplicate', 2)
    assert result.status_code == 200, result.get_json()
    assert result.get_json()['data']['updated_count'] == 2
    assert scene.background_url == art.image
    assert m.ContentDirective.query.one().payload['image_url'] == art.image
    assert imported.background_url == copy
    assert copy in m.ProjectVersion.query.filter_by(project_id=art.pid).first().snapshot
    assert path.read_bytes() == b'portrait'
    assert _scan(client, art)['groups'] == []
    _check_live(client, art)


def test_reuse_missing_from_library_preserves_voice_review(client, art):
    old = _url(art, 'old.ogg')
    new = _url(art, 'take.wav')
    (art.folder / 'take.wav').write_bytes(b'take')
    line = db.session.get(m.ScriptContent, art.line)
    line.voice_url = old
    line.review_sources = {'voice': 'c' * 64}
    db.session.commit()
    assert _reuse(client, art, old, art.image).status_code == 400
    assert _reuse(client, art, old, 'https://example.org/file.wav').status_code == 400
    assert _reuse(client, art, old, new, 'duplicate').status_code == 409
    result = _reuse(client, art, old, new)
    assert result.status_code == 200
    assert line.voice_url == new
    assert line.review_sources == {'voice': 'c' * 64}
    assert _check(client, art)['healthy']
    assert _reuse(client, art, old, new).status_code == 409
    assert _reuse(client, art, art.image, art.layer).status_code == 409


def test_relink_rejects_other_project_and_viewer_write(client, art, bearer, make_user, make_project):
    uid = make_user('collaborator').user_id
    pid = make_project(uid).project_id
    db.session.add(m.ProjectMember(project_id=art.pid, user_id=uid, role='viewer'))
    db.session.commit()
    (art.folder / 'layer.png').unlink()
    foreign = f'/static/project/{pid}/image/foreign.png'
    assert _reuse(client, art, art.layer, foreign).status_code == 400
    assert _reuse(client, art, art.layer, art.image, headers=bearer(uid)).status_code == 403
    assert db.session.get(m.CharacterAvatarLayer, art.lid).image_url == art.layer
    m.ProjectMember.query.one().role = 'editor'
    db.session.commit()
    assert _reuse(client, art, art.layer, art.image, headers=bearer(uid)).status_code == 200
    assert db.session.get(m.CharacterAvatarLayer, art.lid).image_url == art.image


def test_alternate_extension_uses_new_address_and_keeps_case_distinct(client, art):
    (art.folder / 'Portrait.png').write_bytes(b'other')
    scene = db.session.get(m.Scene, art.sid)
    scene.background_url = _url(art, 'Portrait.png')
    db.session.commit()
    result = _upload(client, art, art.image, filename='drawing.webp')
    assert result.status_code == 200
    assert result.get_json()['data']['url'].endswith('.webp')
    assert scene.background_url == _url(art, 'Portrait.png')


def test_inventory_protects_shared_covers_across_all_aliases(client, art, bearer, make_user):
    viewer = make_user('reader').user_id
    editor = make_user('editor').user_id
    db.session.add_all([m.ProjectMember(project_id=art.pid, user_id=viewer, role='viewer'),
                        m.ProjectMember(project_id=art.pid, user_id=editor, role='editor')])
    db.session.get(m.Project, art.pid).cover_url = art.image + '?cover=1'
    db.session.get(m.Scene, art.sid).background_url = art.image
    db.session.commit()
    (art.folder / 'copy.png').write_bytes(b'portrait')

    def items(uid):
        res = client.get(f'/project/assets/check/{art.pid}', headers=bearer(uid))
        assert res.status_code == 200
        return res.get_json()['data']['items']

    assert not any(it['can_change'] for it in items(viewer))
    assert [it['url'] for it in items(editor) if it['can_change']] == [art.layer]
    assert sum(it['can_change'] for it in items(art.uid)) == 4
    duplicate = client.get(f'/project/assets/duplicates/{art.pid}', headers=bearer(editor)).get_json()
    assert not any(row['can_change'] for row in duplicate['data']['groups'][0]['files'])
    attempt = _reuse(client, art, art.image, _url(art, 'copy.png'), 'duplicate', 3, bearer(editor))
    assert attempt.status_code == 403
    assert db.session.get(m.Scene, art.sid).background_url == art.image


def test_large_cast_does_not_query_avatars_per_character(client, art):
    characters = [m.Character(project_id=art.pid, name=f'出场{i}') for i in range(50)]
    db.session.add_all(characters)
    db.session.flush()
    db.session.add_all([m.CharacterAvatar(character_id=c.character_id, image_url=art.image,
                                          avatar_type='正常') for c in characters])
    db.session.commit()
    statements = []

    def collect(conn, cursor, statement, params, context, executemany):
        statements.append(statement.lower())

    event.listen(db.engine, 'before_cursor_execute', collect)
    try:
        items = _check(client, art)['items']
    finally:
        event.remove(db.engine, 'before_cursor_execute', collect)
    assert sum('from character_avatars ' in q for q in statements) <= 2
    assert len([it for it in items if it['usage_count'] == 51]) == 51
