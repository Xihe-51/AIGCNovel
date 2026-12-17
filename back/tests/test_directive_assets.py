"""舞台拖放保存 image_url，背景、音乐和音效使用 url。两者都要参与版本保护。"""
import io

from app import db, models as m
from tests.test_asset_versions import art, _publish


def _stage(client, art, image, **extra):
    r = client.post(f'/project/directives/{art.pid}', headers=art.h, json={
        'content_id': art.line, 'directive_type': 'avatar',
        'payload': {'layer_id': 'rain', 'image_url': image, 'action': 'show', **extra},
    })
    assert r.status_code == 201, r.get_json()
    return r.get_json()['data']['directive_id']


def _check(client, art):
    r = client.get(f'/project/assets/check/{art.pid}', headers=art.h)
    assert r.status_code == 200
    return r.get_json()['data']


def test_stage_image_keeps_shared_file_and_reports_missing_art(client, art):
    layer = _stage(client, art, art.image)
    assert client.delete(f'/project/delete_avatar/{art.aid}', headers=art.h).status_code == 200
    assert client.get(art.image).data == b'portrait'
    report = _check(client, art)
    items = [it for it in report['items'] if it['url'] == art.image]
    assert len(items) == 1 and items[0]['kind'] == 'directive'
    assert items[0]['directive_id'] == layer and items[0]['usage_count'] == 1
    (art.folder / 'portrait.png').unlink()
    report = _check(client, art)
    assert not report['healthy'] and report['missing_count'] == 1
    assert report['missing'][0]['directive_id'] == layer


def test_published_stage_is_only_remaining_reference(client, art):
    image = f'/static/project/{art.pid}/image/stage.png'
    (art.folder / 'stage.png').write_bytes(b'stage')
    layer = _stage(client, art, image)
    _publish(client, art)
    # 原稿发布时只在演出指令使用该图。草稿移除指令后把图用作立绘，再删除立绘。
    assert client.delete(f'/project/directives/{art.pid}/{layer}', headers=art.h).status_code == 200
    db.session.get(m.CharacterAvatar, art.aid).image_url = image
    db.session.commit()
    assert client.delete(f'/project/delete_avatar/{art.aid}', headers=art.h).status_code == 200
    live = client.get(f'/project/directives/{art.pid}').get_json()['data']
    assert client.get(live[0]['payload']['image_url']).data == b'stage'
    assert all(it['url'] != image for it in _check(client, art)['items'])


def test_replace_stage_updates_only_matching_asset_fields(client, art):
    image = f'/static/project/{art.pid}/image/stage.png'
    (art.folder / 'stage.png').write_bytes(b'old')
    _stage(client, art, image, url=art.image, layer_name=image)
    _publish(client, art)
    result = client.post(f'/project/assets/replace/{art.pid}', headers=art.h,
                         data={'url': image, 'file': (io.BytesIO(b'new'), 'new.png')})
    assert result.status_code == 200, result.get_json()
    new = result.get_json()['data']['url']
    path = f'/project/directives/{art.pid}'
    draft = client.get(path, headers=art.h).get_json()['data'][0]['payload']
    live = client.get(path).get_json()['data'][0]['payload']
    assert draft == {**live, 'image_url': new}
    assert draft['url'] == art.image and draft['layer_name'] == image
    assert client.get(draft['image_url']).data == b'new'
    assert client.get(live['image_url']).data == b'old'
    assert _check(client, art)['unreferenced_count'] == 0


def test_replacing_shared_audio_does_not_confirm_review(client, art):
    audio = f'/static/project/{art.pid}/image/line.mp3'
    (art.folder / 'line.mp3').write_bytes(b'old')
    line = db.session.get(m.ScriptContent, art.line)
    line.voice_url = audio
    line.review_sources = {'voice': 'c' * 64}
    db.session.commit()
    result = client.post(f'/project/assets/replace/{art.pid}', headers=art.h,
                         data={'url': audio, 'file': (io.BytesIO(b'new'), 'line.mp3')})
    assert result.status_code == 200, result.get_json()
    assert line.voice_url != audio and client.get(line.voice_url).data == b'new'
    assert line.review_sources == {'voice': 'c' * 64}
