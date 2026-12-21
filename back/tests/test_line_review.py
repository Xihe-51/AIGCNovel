"""改稿、保留旧资源、人工校对、历史恢复与发布检查。"""
import json

import pytest

from app import db, models as m
from app.project.services import build_project_bundle, import_project_bundle
from app.project.version_service import build_snapshot, diff_snapshot, restore_snapshot
from tests.test_p0_workflow import data, publish, story

VOICE = '/static/letter.mp3'
ORIGINAL = '桥上有封信。'
REVISED = '桥上没有信。'
CLEAN = {'voice': False, 'languages': []}
PENDING = {'voice': True, 'languages': ['en', 'ja']}


@pytest.fixture
def draft(story):
    t = story
    db.session.get(m.ScriptContent, t.a).voice_url = VOICE
    db.session.add(m.ContentTranslation(content_id=t.a, language='ja', text='手紙です。'))
    db.session.commit()
    return t


def lines(client, t):
    return data(client, f'dialogues/{t.sid}', t.h)


def put(client, t, path, payload, status=200):
    response = client.put('/project/' + path, json=payload, headers=t.h)
    assert response.status_code == status, response.get_json()
    return response.get_json().get('data')


def revise(client, t, text=REVISED, **extra):
    row = lines(client, t)[0]
    del row['voice_url'], row['emotion']  # 旧客户端未发送这些字段时也不能丢配音和情绪
    row.update(content_text=text, review=CLEAN, review_sources=None, **extra)
    return put(client, t, f'dialogues/{t.a}', row)


def warnings(client, t):
    check = data(client, f'publish_check/{t.pid}', t.h)
    return {i['code']: i for i in check['issues'] if i['code'].startswith('STALE_')}


def test_edit_keeps_media_and_warns_author_only(draft, client):
    t = draft
    assert not warnings(client, t)
    saved = revise(client, t)
    assert saved['emotion'] == '平静'
    assert saved['voice_url'] == VOICE and saved['translations'] == {'en': 'A letter.', 'ja': '手紙です。'}
    assert saved['review'] == PENDING and lines(client, t)[0]['review'] == PENDING
    issues = warnings(client, t)
    assert set(issues) == {'STALE_VOICE', 'STALE_TRANSLATION'}
    for issue in issues.values():
        assert issue['level'] == 'warning'
        detail = issue['detail']
        assert detail['count'] == 1 and detail['content_id'] == t.a and detail['scene_id'] == t.sid
        assert detail['items'][0]['order_num'] == 1 and '秋日' in issue['message']
    assert issues['STALE_TRANSLATION']['detail']['languages'] == ['en', 'ja']
    publish(client, t)
    public = data(client, f'dialogues/{t.sid}')[0]
    assert public['voice_url'] == VOICE and public['content_text'] == REVISED
    assert 'review' not in public and 'review_sources' not in public


def test_confirm_only_matching_voice_and_language(draft, client, make_user, bearer):
    t = draft
    revise(client, t)
    voice = f'dialogues/{t.a}/confirm_voice'
    en = f'translations/{t.a}/en'
    body = dict(source_text=REVISED, voice_url=VOICE)
    put(client, t, voice, dict(body, source_text=ORIGINAL), 409)
    put(client, t, voice, dict(body, voice_url='/static/old.mp3'), 409)
    put(client, t, voice, {}, 400)
    other = make_user('reader')
    db.session.add(m.ProjectMember(project_id=t.pid, user_id=other.user_id, role='viewer'))
    db.session.commit()
    assert client.put('/project/' + voice, headers=bearer(other.user_id), json=body).status_code == 403
    put(client, t, en, dict(text='Incorrect', source_text=ORIGINAL), 409)
    put(client, t, en, dict(text='Incorrect', source_text=REVISED, previous_text='Outdated'), 409)
    row = lines(client, t)[0]
    assert row['review'] == PENDING and row['translations']['en'] == 'A letter.'
    assert put(client, t, voice, body)['review'] == dict(PENDING, voice=False)
    confirmed = put(client, t, en, dict(source_text=REVISED, text='A letter.', previous_text='A letter.'))
    assert confirmed['review'] == {'voice': False, 'languages': ['ja']}
    assert list(warnings(client, t)) == ['STALE_TRANSLATION']
    assert client.delete(f'/project/translations/{t.a}/ja', headers=t.h).status_code == 200
    assert lines(client, t)[0]['review'] == CLEAN and not warnings(client, t)


def test_repeated_edits_keep_independent_source_text(draft, client):
    t = draft
    revise(client, t)
    put(client, t, f'translations/{t.a}/ja', dict(text='手紙がありません。', source_text=REVISED))
    assert revise(client, t, '桥下有一封信。')['review'] == PENDING
    assert revise(client, t, ORIGINAL)['review'] == {'voice': False, 'languages': ['ja']}
    assert revise(client, t, REVISED, voice_url='/static/new.mp3')['review'] == {'voice': False, 'languages': ['en']}
    assert revise(client, t, ORIGINAL, voice_url=None)['review'] == {'voice': False, 'languages': ['ja']}
    assert lines(client, t)[0]['voice_url'] is None


def test_scene_save_rolls_back_and_restores_review_per_version(draft, client):
    t = draft
    legacy = build_snapshot(t.pid)
    assert 'review_sources' not in legacy
    rows = lines(client, t)
    rows[0]['content_text'] = REVISED
    rows[1]['content_text'] = '没有译文的旁白。'
    rows[2]['effects'] = [{'variable_id': 999999, 'delta': 1}]
    path = f'scenes/{t.sid}/script'
    put(client, t, path, dict(dialogues=rows), 400)
    assert lines(client, t)[0]['review'] == CLEAN and lines(client, t)[0]['content_text'] == ORIGINAL
    del rows[2]['effects']
    result = put(client, t, path, dict(dialogues=rows))
    assert [r['review'] for r in result] == [PENDING, CLEAN, CLEAN]
    saved = json.loads(m.ProjectVersion.query.one().snapshot)
    put(client, t, f'dialogues/{t.a}/confirm_voice', dict(voice_url=VOICE, source_text=REVISED))
    assert '配音与译文校对' in diff_snapshot(t.pid, saved)['additional']
    restore_snapshot(t.pid, t.uid, saved)
    assert lines(client, t)[0]['review'] == PENDING
    restore_snapshot(t.pid, t.uid, legacy)
    assert lines(client, t)[0]['review'] == CLEAN


def test_replace_dry_run_and_bundle_roundtrip(draft, client):
    t = draft
    url = f'/project/search/{t.pid}/replace'
    payload = dict(query='桥上有封信', replacement='桥上没有信')
    assert client.post(url, headers=t.h, json=dict(payload, dry_run=True)).status_code == 200
    assert lines(client, t)[0]['review'] == CLEAN
    assert client.post(url, headers=t.h, json=payload).status_code == 200
    assert lines(client, t)[0]['review'] == PENDING
    bundle = json.loads(json.dumps(build_project_bundle(t.pid, t.uid)))
    bundle['script_contents'][0]['review_sources'].update({'invalid': 'a'*64, 'zh-TW': 'b'*64})
    ok, copy = import_project_bundle(t.uid, bundle)
    assert ok, copy
    sid = m.Scene.query.filter_by(project_id=copy.project_id).one().scene_id
    copied = data(client, f'dialogues/{sid}', t.h)[0]
    assert copied['review'] == PENDING and copied['emotion'] == '平静' and copied['voice_url'] == VOICE
    assert m.BranchPath.query.filter_by(project_id=copy.project_id).one().image_url == '/static/letter.jpg'


@pytest.mark.parametrize('single', [True, False])
def test_copy_saves_own_translations_and_keeps_pending_review(draft, client, single):
    t = draft
    revise(client, t)
    rows = lines(client, t)
    original = rows[0]
    copy = dict(original, _copySourceId=t.a, voice_url='', order_num=len(rows) + 1)
    del copy['content_id'], copy['review']
    if single:
        response = client.post('/project/dialogues', json=copy, headers=t.h)
        assert response.status_code in (200, 201), response.get_json()
        new = response.get_json()['data']
    else:
        saved = put(client, t, f'scenes/{t.sid}/script', {'dialogues': [*rows, copy]})
        new = saved[-1]
    assert new['content_id'] != t.a
    assert new['translations'] == original['translations'] == {'en': 'A letter.', 'ja': '手紙です。'}
    assert new['review'] == {'voice': False, 'languages': ['en', 'ja']}
    reloaded = lines(client, t)
    assert reloaded[-1]['translations'] == new['translations']
    assert not reloaded[-1]['voice_url']
    put(client, t, f'translations/{new["content_id"]}/en', {'text': 'No letter.'})
    # 原来的全场编辑器仍持有旧译文，不允许用旧副本覆盖另一窗口刚完成的独立校对。
    put(client, t, f'scenes/{t.sid}/script', {'dialogues': reloaded})
    after = lines(client, t)
    assert after[-1]['translations']['en'] == 'No letter.'
    assert after[-1]['review']['languages'] == ['ja']
    assert after[0]['translations']['en'] == 'A letter.'
    assert after[0]['review'] == PENDING


@pytest.mark.parametrize('bad', [{'fr': 'Non.'}, {'en': 1}, [], {'ja': '文' * 22000}])
def test_copy_bad_translations_roll_back_whole_edit(draft, client, bad):
    t = draft
    rows = lines(client, t)
    rows[0]['content_text'] = REVISED
    new = dict(rows[0], content_id=None, translations=bad)
    put(client, t, f'scenes/{t.sid}/script', {'dialogues': [*rows, new]}, status=400)
    reloaded = lines(client, t)
    assert len(reloaded) == len(rows)
    assert reloaded[0]['content_text'] == ORIGINAL
    assert reloaded[0]['review'] == CLEAN
