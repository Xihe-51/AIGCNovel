"""通过实际的静态导出接口核对 ZIP、播放器快照和素材引用。"""
import io
import json
import zipfile
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

import pytest

from app import db, models as m
from app.project import static_export_views as exporter


@pytest.fixture
def book(monkeypatch, tmp_path, make_user, make_project, bearer):
    root, dist = tmp_path / 'static', tmp_path / 'player'
    root.mkdir()
    (dist / 'assets').mkdir(parents=True)
    monkeypatch.setattr(exporter, 'STATIC_ROOT', str(root))
    monkeypatch.setattr(exporter, '_PLAYER_DIST', str(dist))
    (dist / 'player.html').write_text(
        '<script src="./assets/view.js"></script><link rel="stylesheet" href="./assets/ui.css">',
        encoding='utf-8')
    (dist / 'assets' / 'view.js').write_bytes(b'player')
    (dist / 'assets' / 'ui.css').write_bytes(b'body {}')
    files = ['cover.png', '雨 夜.jpg', 'theme.mp3', 'voice.wav', 'base.png', 'eyes.png',
             'choice.png', 'end.jpg', 'bell.ogg', 'stage.png']
    for name in files:
        (root / name).write_bytes(name.encode())

    owner = make_user()
    project = make_project(owner.user_id)
    pid = project.project_id
    project.cover_url = 'http://localhost/static/cover.png'
    scene = m.Scene(project_id=pid, title='长街', order_num=1,
                    background_url='/static/雨%20夜.jpg?v=2#bg', music_url='static/theme.mp3')
    character = m.Character(project_id=pid, name='雨')
    db.session.add_all([scene, character])
    db.session.flush()
    avatar = m.CharacterAvatar(character_id=character.character_id, image_url='/static/base.png',
                               avatar_type='正常', is_default=True)
    line = m.ScriptContent(project_id=pid, scene_id=scene.scene_id, order_num=1,
                           content_type='选择', content_text='/static/这句话不是素材')
    next_line = m.ScriptContent(project_id=pid, scene_id=scene.scene_id, order_num=2,
                                content_type='对话', character_id=character.character_id,
                                content_text='你好', voice_url='./static/voice.wav')
    db.session.add_all([avatar, line, next_line])
    db.session.flush()
    db.session.add_all([
        m.CharacterAvatarLayer(avatar_id=avatar.avatar_id, image_url='/static/eyes.png'),
        m.BranchPath(project_id=pid, source_content_id=line.content_id,
                     target_content_id=next_line.content_id, choice_text='打开', image_url='/static/choice.png'),
        m.ProjectCG(project_id=pid, title='结局', image_url='/static/end.jpg'),
        m.ContentDirective(project_id=pid, content_id=line.content_id, directive_type='avatar',
                           payload={'image_url': '/static/stage.png'}),
        m.ContentDirective(project_id=pid, content_id=line.content_id, directive_type='sound',
                           payload={'url': '/static/bell.ogg'}),
        m.ContentDirective(project_id=pid, content_id=line.content_id, directive_type='background',
                           payload={'url': 'https://cdn.example.org/static/external.png'}),
        m.ContentTranslation(content_id=line.content_id, language='en', text='static/example.txt'),
    ])
    db.session.commit()
    return SimpleNamespace(path=f'/project/project/{pid}/static_export', headers=bearer(owner.user_id),
                           root=root, dist=dist, pid=pid, files=files, sid=scene.scene_id)


def _urls(value):
    if isinstance(value, dict):
        for key, entry in value.items():
            if (key == 'url' or key.endswith('_url')) and entry:
                yield entry
            else:
                yield from _urls(entry)
    if isinstance(value, list):
        for entry in value:
            yield from _urls(entry)


def test_package_matches_player_references(client, book):
    response = client.get(book.path, headers=book.headers)
    assert response.status_code == 200, response.get_json()
    assert response.mimetype == 'application/zip'
    with zipfile.ZipFile(io.BytesIO(response.data)) as bundle:
        assert bundle.testzip() is None
        assert bundle.read('index.html') == bundle.read('player.html')
        assert bundle.read('assets/view.js') == b'player'
        assert len(bundle.namelist()) == len(set(bundle.namelist()))
        raw = bundle.read('story.js').decode().split('window.__AIGC_STATIC_STORY__ = ', 1)[1]
        endpoints = json.loads(raw.rstrip(';\n'))['endpoints']
        line = endpoints[f'/project/dialogues/{book.sid}']['data'][0]
        assert 'review' not in line
        assert line['content_text'] == '/static/这句话不是素材'
        assert line['translations']['en'] == 'static/example.txt'
        urls = set(_urls(endpoints))
        urls.remove('https://cdn.example.org/static/external.png')
        assert all(url.startswith('static/') for url in urls)
        assert any(url.endswith('?v=2#bg') for url in urls)
        assert {unquote(urlsplit(url).path) for url in urls} == {'static/' + name for name in book.files}
        for name in book.files:
            assert bundle.read('static/' + name) == name.encode()


def test_missing_files_are_reported_together_once_without_zip(client, book):
    for name in book.files:
        (book.root / name).unlink()
    response = client.get(book.path, headers=book.headers)
    assert response.status_code == 422
    assert response.is_json and 'Content-Disposition' not in response.headers
    result = response.get_json()
    assert result['code'] == 'STATIC_ASSETS_MISSING'
    items = result['data']['missing_assets']
    assert len(items) == len(book.files)
    assert {item['url'] for item in items} == {'/static/' + name for name in book.files}
    assert all(item['reason'] and item['where'] for item in items)
    assert any('差分层' in item['where'] for item in items)
    assert any('选项配图' in item['where'] for item in items)


def test_partial_player_build_and_failed_snapshot_never_export(client, book, monkeypatch, app):
    (book.dist / 'assets' / 'view.js').unlink()
    response = client.get(book.path, headers=book.headers)
    assert response.status_code == 503
    assert 'assets/view.js' in response.get_json()['message']
    (book.dist / 'assets' / 'view.js').write_bytes(b'player')
    monkeypatch.setitem(app.view_functions, 'project.list_directives',
                        lambda **_: ({'success': False}, 500))
    response = client.get(book.path, headers=book.headers)
    assert response.status_code == 502
    assert 'directives' in response.get_json()['message']


def test_file_disappearing_during_write_does_not_return_partial_zip(client, book, monkeypatch):
    write = zipfile.ZipFile.write

    def race(bundle, path, name, *args, **kwargs):
        if name == 'static/voice.wav':
            raise FileNotFoundError()
        return write(bundle, path, name, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, 'write', race)
    response = client.get(book.path, headers=book.headers)
    assert response.status_code == 422
    missing = response.get_json()['data']['missing_assets']
    assert [it['url'] for it in missing] == ['/static/voice.wav']


@pytest.mark.parametrize('url', [
    '/uploads/old/absent.jpg', 'img/old.jpg', 'blob:http://localhost/no-longer-valid',
    '/static/%2e%2e/old.jpg', 'file:///tmp/old.jpg',
])
def test_unportable_local_addresses_do_not_become_broken_references(client, book, url):
    db.session.get(m.Scene, book.sid).background_url = url
    db.session.commit()
    response = client.get(book.path, headers=book.headers)
    assert response.status_code == 422
    missing = response.get_json()['data']['missing_assets']
    assert [item['url'] for item in missing] == [url]
    assert '背景' in missing[0]['where']
