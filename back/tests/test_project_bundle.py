"""工程包导入重排引用，独立维护素材与草稿，保留 v1 兼容性。"""
import io

import pytest

from app import db, models as m
from app.project.snapshot_data import build_snapshot
from .test_asset_versions import art
from .test_p0_workflow import story, publish


def export(client, t):
    result = client.get(f'/project/project/{t.pid}/export?format=json', headers=t.h)
    assert result.status_code == 200
    return result.get_json()


def import_project(client, headers, bundle, status=201):
    result = client.post('/project/project/import', headers=headers, json=bundle)
    assert result.status_code == status, result.get_json()
    return result.get_json().get('data')


def test_full_project_keeps_story_directives_and_relationships(client, story):
    t = story
    project = db.session.get(m.Project, t.pid)
    project.ui_theme = 'midnight'
    v = db.session.get(m.ProjectVariable, t.vid)
    v.character_id, v.persist = t.char, True
    db.session.get(m.Character, t.char).voice_type = 'BV700_streaming'
    avatar = m.CharacterAvatar.query.one()
    end = m.Ending.query.one()
    db.session.add_all([
        m.ProjectTerm(project_id=t.pid, standard='南桥', variants='南乔', note='地名'),
        m.Achievement(project_id=t.pid, title='隐藏', condition={'type': 'ending', 'ending_id': end.ending_id}),
        m.Achievement(project_id=t.pid, title='归档', deleted_at=db.func.now(), condition={'type': 'finish'}),
        m.ContentDirective(project_id=t.pid, content_id=t.b, directive_type='avatar',
                           payload={'character_id': t.char, 'avatar_id': avatar.avatar_id,
                                    'layer_id': 'hero', 'order': 2, 'action': 'show'}),
    ])
    db.session.commit()
    publish(client, t)
    bundle = export(client, t)
    assert bundle['version'] == 2
    assert 'resource_id' not in bundle['cgs'][0]
    copied = import_project(client, t.h, bundle)
    pid = copied['project_id']
    assert pid != t.pid and not copied['is_public']
    assert copied['ui_theme'] == 'midnight'
    assert not m.ProjectRelease.query.filter_by(project_id=pid).count()
    assert m.ProjectTerm.query.filter_by(project_id=pid).one().variants == '南乔'
    original, clone = build_snapshot(t.pid), build_snapshot(pid)
    for key in original:
        if isinstance(original[key], list):
            assert len(clone[key]) == len(original[key]), key
    char, av = clone['characters'][0], clone['avatars'][0]
    assert char['voice_type'] == 'BV700_streaming' and char['character_id'] != t.char
    assert av['character_id'] == char['character_id']
    assert clone['variables'][0]['persist'] and clone['variables'][0]['character_id'] == char['character_id']
    assert clone['scene_locks'][0]['conditions'] == original['scene_locks'][0]['conditions']
    assert clone['scene_locks'][0]['scene_id'] == clone['scenes'][0]['scene_id'] != t.sid
    assert clone['scene_chapters'] == [{
        'scene_id': clone['scenes'][0]['scene_id'], 'chapter_id': clone['chapters'][0]['chapter_id']}]
    assert clone['directives'][1]['content_id'] == clone['contents'][1]['content_id'] != t.b
    assert clone['directives'][1]['payload'] == {
        'character_id': char['character_id'], 'avatar_id': av['avatar_id'],
        'layer_id': 'hero', 'order': 2, 'action': 'show'}
    assert clone['effects'][0]['variable_id'] == clone['variables'][0]['variable_id'] != t.vid
    assert clone['branch_translations'][0]['path_id'] == clone['branches'][0]['path_id'] != t.path
    assert clone['content_translations'][0]['content_id'] == clone['contents'][0]['content_id'] != t.a
    assert clone['name_translations'][0]['character_id'] == char['character_id']
    assert {a['title'] for a in clone['achievements']} == {'通关', '隐藏'}
    new_end = clone['endings'][0]['ending_id']
    assert clone['achievements'][1]['condition']['ending_id'] == new_end != end.ending_id
    assert clone['cgs'][0]['unlock_ending_id'] == new_end
    assert copied['word_count'] == sum(len(line['content_text']) for line in clone['contents'])


def test_legacy_bundle_without_new_fields(client, story):
    old = export(client, story)
    old['version'] = 1
    for key in ('terms', 'chapters', 'scene_chapters', 'scene_locks', 'directives', 'achievements'):
        del old[key]
    del old['characters'][0]['voice_type'], old['variables'][0]['character_id']
    del old['variables'][0]['persist'], old['project']['ui_theme']
    for key, field in [('effects', 'effect_id'), ('translations', 'translation_id'),
                       ('branch_translations', 'translation_id'), ('scene_translations', 'translation_id'),
                       ('cgs', 'cg_id')]:
        del old[key][0][field]
    pid = import_project(client, story.h, old)['project_id']
    snapshot = build_snapshot(pid)
    assert snapshot['project']['ui_theme'] == 'classic'
    assert not snapshot['variables'][0]['persist']
    assert snapshot['content_translations'][0]['text'] == 'A letter.'
    assert snapshot['layers'][0]['avatar_id'] == snapshot['avatars'][0]['avatar_id']


def test_copy_replaces_local_assets_and_updates_links_only_in_its_draft(client, art):
    t = art
    db.session.get(m.Project, t.pid).cover_url = t.image
    db.session.get(m.Scene, t.sid).background_url = t.image + '?v=2'
    db.session.add(m.ContentDirective(project_id=t.pid, content_id=t.line, directive_type='avatar',
                                      payload={'image_url': t.image, 'layer_id': 'hero'}))
    db.session.commit()
    pid = import_project(client, t.h, export(client, t))['project_id']
    new = build_snapshot(pid)
    url = new['avatars'][0]['image_url']
    assert url.startswith(f'/static/project/{pid}/image/') and client.get(url).data == b'portrait'
    assert url == new['scenes'][0]['background_url'] == new['project']['cover_url']
    assert new['directives'][0]['payload']['image_url'] == url
    layer = new['layers'][0]['image_url']
    assert client.get(layer).data == b'layer' and layer != t.layer
    assert client.post(f'/project/releases/{pid}', headers=t.h).status_code == 201
    rep = client.post(f'/project/assets/replace/{pid}', headers=t.h, data={
        'url': url, 'file': (io.BytesIO(b'new'), 'new.png')})
    assert rep.status_code == 200, rep.get_json()
    replacement = rep.get_json()['data']['url']
    assert client.get(replacement).data == b'new'
    assert client.get(url).data == client.get(t.image).data == b'portrait'
    assert build_snapshot(pid)['avatars'][0]['image_url'] == replacement
    assert build_snapshot(t.pid)['avatars'][0]['image_url'] == t.image


def test_failed_import_leaves_no_new_project_or_files(client, art, tmp_path):
    bundle = export(client, art)
    bundle['cgs'] = [dict(image_url=art.image, title='隐藏', unlock_ending_id=999999)]
    before = {file for file in tmp_path.rglob('*') if file.is_file()}
    import_project(client, art.h, bundle, 400)
    assert m.Project.query.count() == 1
    assert {file for file in tmp_path.rglob('*') if file.is_file()} == before


def test_missing_or_foreign_files_become_repairable_without_reading_source(client, art, make_user, bearer):
    other = bearer(make_user('other').user_id)
    bundle = export(client, art)
    copied = import_project(client, other, bundle)
    assert copied['missing_asset_count'] == 2
    pid = copied['project_id']
    url = build_snapshot(pid)['avatars'][0]['image_url']
    assert url.startswith(f'/static/project/{pid}/') and client.get(url).status_code == 404
    rep = client.post(f'/project/assets/replace/{pid}', headers=other, data={
        'url': url, 'file': (io.BytesIO(b'own'), 'own.png')})
    assert rep.status_code == 200 and client.get(url).data == b'own'
    assert client.get(art.image).data == b'portrait'


@pytest.mark.parametrize('field', ['format', 'version', 'scene_chapters', 'avatars', 'scene_locks'])
def test_invalid_bundle_cannot_silently_drop_story_data(client, story, field):
    bundle = export(client, story)
    if field == 'scene_locks':
        del bundle[field]
    elif field == 'scene_chapters':
        bundle[field][0]['chapter_id'] = 100000
    elif field == 'avatars':
        bundle[field].append(bundle[field][0])
    else:
        bundle[field] = 'unknown'
    import_project(client, story.h, bundle, 400)
    assert m.Project.query.count() == 1


@pytest.mark.parametrize('ai', [False, True])
def test_legacy_shared_links_can_be_replaced_without_touching_source(client, art, make_project, ai, tmp_path):
    t = art
    pid = make_project(t.uid).project_id
    scene = m.Scene(project_id=pid, title='旧副本', order_num=1, background_url=t.image)
    db.session.add(scene)
    db.session.commit()
    if ai:
        directory = tmp_path / 'images' / str(t.uid)
        directory.mkdir(parents=True)
        (directory / 'new.png').write_bytes(b'new')

    def replace(url):
        if ai:
            return client.post(f'/project/assets/ai_import/{pid}', headers=t.h, json={
                'target_url': url, 'source_url': f'/static/images/{t.uid}/new.png'})
        return client.post(f'/project/assets/replace/{pid}', headers=t.h, data={
            'url': url, 'file': (io.BytesIO(b'new'), 'new.png')})

    assert replace(t.layer).status_code == 400  # 未引用的外部素材不能作为替换目标
    response = replace(t.image)
    assert response.status_code == 200, response.get_json()
    url = response.get_json()['data']['url']
    assert url.startswith(f'/static/project/{pid}/')
    assert scene.background_url == url
    assert client.get(url).data == b'new'
    assert client.get(t.image).data == b'portrait'
    assert db.session.get(m.CharacterAvatar, t.aid).image_url == t.image
