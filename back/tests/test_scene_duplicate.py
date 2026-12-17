"""复制场景后，编辑器重新加载各模块的结果应该与原稿一致。"""
from sqlalchemy import event
from sqlalchemy.exc import SQLAlchemyError

from app import db, models as m
from app.project.version_service import build_snapshot
from tests.test_p0_workflow import data, story


def _copy(client, t):
    result = client.post(f'/project/scenes/{t.sid}/duplicate', headers=t.h)
    assert result.status_code == 201, result.get_json()
    sid = result.get_json()['data']['scene_id']
    assert sid != t.sid
    return sid


def test_scene_copy_keeps_voice_art_review_translations_and_stage(story, client):
    t = story
    src = db.session.get(m.Scene, t.sid)
    src.background_url = '/static/bridge.png'
    src.description = '桥上'
    m.SceneTranslation.query.one().description = 'On the bridge'
    avatar = m.CharacterAvatar.query.one()
    line = db.session.get(m.ScriptContent, t.b)
    line.content_type = '对话'
    line.character_id, line.avatar_id = t.char, avatar.avatar_id
    line.emotion = '低声'
    line.voice_url = '/static/open.mp3'
    line.branch_condition = {'variable': 'trust', 'op': '>=', 'value': 1}
    line.review_sources = {'voice': 'a' * 64, 'en': 'b' * 64}
    db.session.add(m.ContentTranslation(content_id=t.b, language='en', text='Open it.'))
    db.session.add(m.ContentDirective(project_id=t.pid, content_id=t.a, directive_type='avatar',
                                      payload={'action': 'show', 'avatar_id': avatar.avatar_id,
                                               'character_id': t.char, 'layer_id': 'main'}))
    db.session.commit()

    sid = _copy(client, t)
    get = lambda path: data(client, path, t.h)
    original, copy = get(f'scene/{t.sid}'), get(f'scene/{sid}')
    assert copy['title'] == '秋日 副本' and copy['order_num'] == 2
    for key in ('description', 'background_url', 'music_url', 'translations'):
        assert copy[key] == original[key]
    chapters = get(f'chapters/{t.pid}')['scene_map']
    locks = get(f'scene_locks/{t.pid}')
    assert chapters[str(sid)] == chapters[str(t.sid)]
    assert locks[str(sid)] == locks[str(t.sid)]

    before, after = get(f'dialogues/{t.sid}'), get(f'dialogues/{sid}')
    assert len(after) == len(before) == 3
    for original, copy in zip(before, after):
        assert original['content_id'] != copy['content_id'] and copy['scene_id'] == sid
        for field in ('order_num', 'content_type', 'content_text', 'character_id', 'avatar_id',
                      'emotion', 'voice_url', 'branch_condition', 'translations'):
            assert copy[field] == original[field], field
    assert after[1]['emotion'] == '低声'
    assert db.session.get(m.ScriptContent, after[1]['content_id']).review_sources == line.review_sources
    first = after[0]['content_id']
    assert get(f'effects/{t.pid}/{first}') == get(f'effects/{t.pid}/{t.a}')
    stage = get(f'directives/{t.pid}/{first}')
    assert [d['directive_type'] for d in stage] == ['wait', 'avatar']
    for old, new in zip(get(f'directives/{t.pid}/{t.a}'), stage):
        assert new['directive_id'] != old['directive_id']
        assert new['payload'] == old['payload'] and new['order_num'] == old['order_num']


def test_scene_copy_rewrites_only_internal_targets_and_preserves_choice_order(story, client):
    t = story
    outside = m.Scene(project_id=t.pid, title='另一个场景', order_num=2)
    db.session.add(outside)
    db.session.flush()
    target = m.ScriptContent(project_id=t.pid, scene_id=outside.scene_id, content_type='描述',
                             content_text='岸边。', order_num=1)
    db.session.add(target)
    db.session.flush()
    extra = m.BranchPath(project_id=t.pid, source_content_id=t.a, target_content_id=target.content_id,
                         choice_text='离开', image_url='/static/shore.jpg',
                         conditions={'variable': 'trust', 'op': '<', 'value': 1})
    db.session.add_all([
        extra,
        m.BranchPath(project_id=t.pid, source_content_id=target.content_id, target_content_id=t.a),
        m.BranchPath(project_id=t.pid, source_content_id=t.c, target_content_id=t.a),
    ])
    db.session.flush()
    db.session.add(m.BranchPathTranslation(path_id=extra.path_id, language='ja', text='立ち去る'))
    db.session.commit()

    before = data(client, f'branches/{t.pid}', t.h)
    sid = _copy(client, t)
    a, b, c = [row['content_id'] for row in data(client, f'dialogues/{sid}', t.h)]
    after = data(client, f'branches/{t.pid}', t.h)
    assert after[:len(before)] == before
    copies = after[len(before):]
    assert [(p['source_content_id'], p['target_content_id']) for p in copies] == [
        (a, b), (a, target.content_id), (c, a)]
    for old, new in zip((p for p in before if p['source_content_id'] != target.content_id), copies):
        assert old['path_id'] != new['path_id']
        for field in ('choice_text', 'image_url', 'conditions', 'translations'):
            assert new[field] == old[field], field
    assert copies[0]['image_url'] == '/static/letter.jpg'
    assert copies[1]['translations'] == {'ja': '立ち去る'}
    assert m.Ending.query.one().content_id == t.b


def test_failed_choice_translation_rolls_back_whole_scene(story, client):
    t = story
    before = build_snapshot(t.pid)

    def reject_insert(_mapper, _connection, _target):
        raise SQLAlchemyError('模拟选项译文写入失败')

    event.listen(m.BranchPathTranslation, 'before_insert', reject_insert)
    try:
        result = client.post(f'/project/scenes/{t.sid}/duplicate', headers=t.h)
    finally:
        event.remove(m.BranchPathTranslation, 'before_insert', reject_insert)
    assert result.status_code == 500
    assert build_snapshot(t.pid) == before
