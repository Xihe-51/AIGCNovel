"""登录玩家的进度应按用户独立，内容归属按播放版本校验。"""
from app import db, models as m
from app.project.version_service import build_snapshot, restore_snapshot
from tests.test_p0_workflow import story, publish, data


def test_public_slots_and_reads_belong_to_each_player(story, client, make_user, bearer):
    t = story
    publish(client, t)
    a = bearer(make_user('reader_a').user_id)
    b = bearer(make_user('reader_b').user_id)
    slots = f'saves/{t.pid}'
    reads = f'reads/{t.pid}'
    for i in range(4):
        state = {'content_id': t.a, 'scene_id': t.sid, 'variables': {'trust': i}}
        put = client.put(f'/project/{slots}/{i}', headers=a, json={'state': state})
        assert put.status_code == 200
        assert data(client, f'{slots}/{i}', a)['state'] == state
    assert [s['slot'] for s in data(client, slots, a)] == [0, 1, 2, 3]
    assert data(client, slots, b) == []
    assert client.delete(f'/project/{slots}/1', headers=b).status_code == 404
    assert client.put(f'/project/{slots}/0', headers=b, json={'state': {'content_id': t.b}}).status_code == 200
    assert data(client, f'{slots}/0', a)['state']['content_id'] == t.a
    assert client.delete(f'/project/{slots}/1', headers=a).status_code == 200
    assert client.put(f'/project/{slots}/4', headers=a, json={'state': {}}).status_code == 400
    for count in (2, 0):
        result = client.post('/project/' + reads, headers=a, json={'content_ids': [t.a, t.a, t.b]})
        assert result.get_json()['data']['added'] == count
    assert data(client, reads, a)['content_ids'] == [t.a, t.b]
    assert data(client, reads, b)['count'] == 0
    assert client.delete('/project/' + reads, headers=b).get_json()['data']['deleted'] == 0
    assert client.delete('/project/' + reads, headers=a).get_json()['data']['deleted'] == 2
    assert data(client, reads, a)['count'] == 0


def test_personal_progress_does_not_grant_editor_rights(story, client, make_user, make_member, bearer):
    t = story
    player = make_user('reader')
    headers = bearer(player.user_id)
    eid = m.Ending.query.one().ending_id
    writes = [
        ('put', f'saves/{t.pid}/0', {'state': {}}),
        ('post', f'reads/{t.pid}', {'content_ids': [t.a]}),
        ('post', f'endings/{t.pid}/{eid}/unlock', {}),
        ('post', f'music_gallery/{t.pid}/unlock', {'music_url': '/static/music.mp3'}),
        ('delete', f'saves/{t.pid}/0', {}),
        ('delete', f'reads/{t.pid}', {}),
    ]

    def check(who, status):
        for method, path, payload in writes:
            resp = getattr(client, method)('/project/' + path, headers=who, json=payload)
            assert resp.status_code == status, (path, resp.get_json())

    check(headers, 404)
    make_member(t.pid, player.user_id, role='viewer')
    check(headers, 200)
    edit_url = f'/project/endings/{t.pid}/{eid}'
    assert client.delete(edit_url, headers=headers).status_code == 403
    publish(client, t)
    check({}, 401)
    public = bearer(make_user('other').user_id)
    check(public, 200)
    assert client.delete(edit_url, headers=public).status_code == 404
    assert m.Ending.query.count() == 1
    assert m.ProjectRelease.query.count() == 1
    assert m.MusicUnlock.query.count() == 2
    assert m.EndingUnlock.query.count() == 2


def test_progress_survives_draft_deletion_republish_and_rollback(story, client, make_user, bearer):
    t = story
    first = publish(client, t)
    pin = f'?play_project={t.pid}&play_version={first["version_id"]}'
    a = bearer(make_user('reader_a').user_id)
    b = bearer(make_user('reader_b').user_id)
    eid = m.Ending.query.one().ending_id
    ending = f'endings/{t.pid}/{eid}/unlock'
    music = f'music_gallery/{t.pid}/unlock'
    reads = f'reads/{t.pid}'

    def play(who, query=''):
        for path, body in ((reads, {'content_ids': [t.b]}), (ending, {}),
                           (music, {'music_url': '/static/music.mp3'})):
            resp = client.post('/project/' + path + query, headers=who, json=body)
            assert resp.status_code == 200, (path, resp.get_json())
        assert data(client, reads + query, who)['content_ids'] == [t.b]
        assert data(client, f'endings/{t.pid}' + query, who)[0]['unlocked']
        assert data(client, f'gallery/{t.pid}' + query, who)['items'][0]['unlocked']
        assert data(client, f'music_gallery/{t.pid}' + query, who)['items'][0]['unlocked']

    play(a)
    assert client.delete(f'/project/dialogues/{t.b}', headers=t.h).status_code == 200
    assert not m.Ending.query.count()
    assert not db.session.get(m.ScriptContent, t.b)
    m.Scene.query.one().music_url = '/static/new.mp3'
    draft = m.ScriptContent(project_id=t.pid, scene_id=t.sid, content_type='描述',
                            content_text='未发表', order_num=4)
    db.session.add(draft)
    db.session.flush()
    draft_ending = m.Ending(project_id=t.pid, title='未发表', content_id=draft.content_id)
    db.session.add(draft_ending)
    db.session.commit()
    assert draft_ending.ending_id != eid
    assert data(client, reads, a)['content_ids'] == [t.b]
    assert data(client, f'endings/{t.pid}', a)[0]['unlocked']
    assert not data(client, f'endings/{t.pid}', b)[0]['unlocked']
    assert client.post(f'/project/{reads}', headers=b,
                       json={'content_ids': [t.a, draft.content_id]}).status_code == 400
    assert client.post(f'/project/endings/{t.pid}/{draft_ending.ending_id}/unlock',
                       headers=b).status_code == 404
    assert client.post('/project/' + music, headers=b,
                       json={'music_url': '/static/new.mp3'}).status_code == 400
    play(b)
    publish(client, t)
    assert not data(client, f'endings/{t.pid}', a)[0]['unlocked']
    assert not data(client, reads, a)['content_ids']
    assert client.post('/project/' + ending, headers=a).status_code == 404
    play(bearer(make_user('reader_c').user_id), pin)
    play(a, pin)
    assert m.EndingUnlock.query.count() == m.MusicUnlock.query.count() == m.ReadRecord.query.count() == 3
    result = client.post(f'/project/releases/{t.pid}/{first["release_id"]}/rollback', headers=t.h)
    assert result.status_code == 200
    assert data(client, reads, a)['content_ids'] == [t.b]
    assert data(client, f'endings/{t.pid}', a)[0]['unlocked']


def test_restore_empty_draft_keeps_live_reads_and_ending(story, client, make_user, bearer):
    t = story
    release = publish(client, t)
    eid = m.Ending.query.one().ending_id
    player = bearer(make_user('reader').user_id)
    ending = f'/project/endings/{t.pid}/{eid}'
    assert client.post(ending + '/unlock', headers=player).status_code == 200
    assert client.post(f'/project/reads/{t.pid}', headers=player, json={'content_ids': [t.c]}).status_code == 200
    assert client.delete(ending, headers=t.h).status_code == 200
    assert data(client, f'endings/{t.pid}', player)[0]['unlocked']
    empty = {k: [] if isinstance(v, list) else v for k, v in build_snapshot(t.pid).items()}
    restore_snapshot(t.pid, t.uid, empty)
    assert data(client, f'reads/{t.pid}', player)['content_ids'] == [t.c]
    assert data(client, f'reads/{t.pid}', t.h)['content_ids'] == []
    assert client.post(ending + '/unlock', headers=t.h).status_code == 404
    scope = f'?release=1&play_version={release["version_id"]}'
    assert client.post(ending + '/unlock' + scope, headers=t.h).status_code == 200
    assert data(client, f'endings/{t.pid}' + scope, t.h)[0]['unlocked']


def test_playing_legacy_public_project_does_not_create_release(story, client, make_user, bearer):
    t = story
    db.session.get(m.Project, t.pid).is_public = True
    db.session.commit()
    for h in [t.h, bearer(make_user('reader').user_id)]:
        assert client.put(f'/project/saves/{t.pid}/0', headers=h, json={'state': {}}).status_code == 200
        assert client.post(f'/project/reads/{t.pid}', headers=h, json={'content_ids': [t.a]}).status_code == 200
        assert data(client, f'reads/{t.pid}', h)['content_ids'] == [t.a]
    assert not m.ProjectRelease.query.count()
