"""从素材文件而非 URL 字符串验证草稿、版本和导入副本隔离。"""
import io
import sys
from types import SimpleNamespace

import pytest

from app import db, models as m
from app.project import asset_views, services, views
from app.project.version_service import create_version


@pytest.fixture
def art(app, monkeypatch, tmp_path, make_user, make_project, bearer):
    monkeypatch.setattr(app, 'static_folder', str(tmp_path))
    for module in (asset_views, services, views):
        monkeypatch.setattr(module, 'STATIC_ROOT', str(tmp_path))
    uid = make_user().user_id
    pid = make_project(uid).project_id
    folder = tmp_path / 'project' / str(pid) / 'image'
    folder.mkdir(parents=True)
    (folder / 'portrait.png').write_bytes(b'portrait')
    (folder / 'layer.png').write_bytes(b'layer')
    base = f'/static/project/{pid}/image/'
    person = m.Character(project_id=pid, name='雨')
    scene = m.Scene(project_id=pid, title='序幕', order_num=1)
    db.session.add_all([person, scene])
    db.session.flush()
    portrait = m.CharacterAvatar(character_id=person.character_id, image_url=base + 'portrait.png',
                                 avatar_type='正常', is_default=True)
    db.session.add(portrait)
    db.session.flush()
    layer = m.CharacterAvatarLayer(avatar_id=portrait.avatar_id, image_url=base + 'layer.png')
    line = m.ScriptContent(project_id=pid, scene_id=scene.scene_id, character_id=person.character_id,
                           avatar_id=portrait.avatar_id, order_num=1, content_type='对话', content_text='早安')
    db.session.add_all([layer, line])
    db.session.commit()
    return SimpleNamespace(pid=pid, uid=uid, h=bearer(uid), aid=portrait.avatar_id, cid=person.character_id,
                           lid=layer.layer_id, image=portrait.image_url, layer=layer.image_url, folder=folder,
                           sid=scene.scene_id, line=line.content_id)


def _publish(client, art):
    r = client.post(f'/project/releases/{art.pid}', headers=art.h, json={})
    assert r.status_code == 201, r.get_json()
    return r.get_json()['data']['release_id']


def _check_live(client, art):
    live = client.get(f'/project/avatars/{art.cid}').get_json()['data'][0]
    assert client.get(live['image_url']).data == b'portrait'
    assert client.get(live['layers'][0]['image_url']).data == b'layer'


@pytest.mark.parametrize('standalone_layer', [False, True])
def test_delete_draft_preserves_live_and_rollback(client, art, standalone_layer):
    first = _publish(client, art)
    if standalone_layer:
        r = client.delete(f'/project/avatar_layers/{art.lid}', headers=art.h)
        assert r.status_code == 200
        assert db.session.get(m.CharacterAvatarLayer, art.lid) is None
    assert client.delete(f'/project/delete_avatar/{art.aid}', headers=art.h).status_code == 200
    assert db.session.get(m.CharacterAvatar, art.aid) is None
    assert db.session.get(m.ScriptContent, art.line).avatar_id is None
    _check_live(client, art)
    _publish(client, art)
    r = client.post(f'/project/releases/{art.pid}/{first}/rollback', headers=art.h)
    assert r.status_code == 200, r.get_json()
    _check_live(client, art)


def test_shared_draft_file_kept_but_unused_file_removed(client, art):
    db.session.get(m.Scene, art.sid).background_url = art.image
    db.session.commit()
    assert client.delete(f'/project/delete_avatar/{art.aid}', headers=art.h).status_code == 200
    assert client.get(art.image).data == b'portrait'
    assert client.get(art.layer).status_code == 404


def test_purge_respects_imported_draft_and_saved_version(client, art, make_project):
    other = make_project(art.uid).project_id
    scene = m.Scene(project_id=other, title='导入的副本', order_num=1, background_url=art.layer)
    db.session.add(scene)
    db.session.commit()
    create_version(other, art.uid, '未发布快照')
    scene.background_url = art.image
    db.session.commit()
    (art.folder / 'unused.png').write_bytes(b'unused')
    client.delete(f'/project/project/{art.pid}', headers=art.h)
    r = client.delete(f'/project/project/{art.pid}/purge', headers=art.h)
    assert r.status_code == 200, r.get_json()
    assert client.get(art.image).data == b'portrait'
    assert client.get(art.layer).data == b'layer'
    assert not (art.folder / 'unused.png').exists()


@pytest.mark.parametrize('use_ai', [False, True])
def test_replace_changes_only_this_draft(client, art, make_project, tmp_path, use_ai):
    other = make_project(art.uid).project_id
    imported = m.Scene(project_id=other, title='副本', order_num=1, background_url=art.image)
    db.session.add(imported)
    db.session.add(m.ContentDirective(project_id=art.pid, content_id=art.line, directive_type='background',
                                      payload={'url': art.image, 'transition': 'fade'}))
    db.session.commit()
    _publish(client, art)
    if use_ai:
        folder = tmp_path / 'images' / str(art.uid)
        folder.mkdir(parents=True)
        (folder / 'new.png').write_bytes(b'new')
        r = client.post(f'/project/assets/ai_import/{art.pid}', headers=art.h,
                        json={'target_url': art.image, 'source_url': f'/static/images/{art.uid}/new.png'})
    else:
        r = client.post(f'/project/assets/replace/{art.pid}', headers=art.h,
                        data={'url': art.image, 'file': (io.BytesIO(b'new'), 'new.png')})
    assert r.status_code == 200, r.get_json()
    url = r.get_json()['data']['url']
    assert url != art.image and client.get(url).data == b'new'
    assert db.session.get(m.CharacterAvatar, art.aid).image_url == url
    assert m.ContentDirective.query.one().payload == {'url': url, 'transition': 'fade'}
    assert imported.background_url == art.image
    _check_live(client, art)
    items = client.get(f'/project/assets/check/{art.pid}', headers=art.h).get_json()['data']['items']
    assert all(it['kind'] != 'unreferenced' for it in items)
    assert any(it.get('layer_id') == art.lid for it in items)


def test_missing_file_can_be_repaired_in_place(client, art):
    _publish(client, art)
    (art.folder / 'portrait.png').unlink()
    r = client.post(f'/project/assets/replace/{art.pid}', headers=art.h,
                    data={'url': art.image, 'file': (io.BytesIO(b'portrait'), 'new.png')})
    assert r.get_json()['data']['url'] == art.image
    _check_live(client, art)


def test_cutout_is_a_new_image(client, art, monkeypatch):
    image = pytest.importorskip('PIL.Image')
    png = art.folder / 'portrait.png'
    image.new('RGB', (2, 2), 'white').save(png)
    original = png.read_bytes()
    _publish(client, art)
    monkeypatch.setattr(views, '_get_cutout_session', lambda: object())
    monkeypatch.setitem(sys.modules, 'rembg', SimpleNamespace(
        remove=lambda rgba, **kwargs: image.new('RGBA', rgba.size, (0, 0, 0, 0))))
    r = client.post(f'/project/avatar/{art.aid}/cutout', headers=art.h)
    assert r.status_code == 200, r.get_json()
    url = r.get_json()['data']['image_url']
    assert db.session.get(m.CharacterAvatar, art.aid).image_url == url
    assert url != art.image and client.get(url).data != original
    assert client.get(art.image).data == original


def test_unreadable_snapshot_never_triggers_cleanup(client, art):
    version, _ = create_version(art.pid, art.uid, '异常的旧快照')
    version.snapshot = version.snapshot[:-1]
    db.session.commit()
    assert client.delete(f'/project/delete_avatar/{art.aid}', headers=art.h).status_code == 200
    assert client.get(art.image).data == b'portrait'
    assert client.get(art.layer).data == b'layer'
    r = client.get(f'/project/assets/check/{art.pid}', headers=art.h)
    assert r.status_code == 200
    assert r.get_json()['data']['unreferenced_count'] == 0
