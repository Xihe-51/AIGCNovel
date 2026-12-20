"""从同一账号打开成员试玩和公开版，进度与解锁应完全独立。"""
from app import db, models as m
from .test_p0_workflow import story, publish, data


def test_draft_and_reader_have_independent_state(client, story, make_user, bearer):
    t = story
    db.session.get(m.ProjectVariable, t.vid).persist = True
    db.session.commit()
    publish(client, t)
    draft = f'?play_project={t.pid}'
    reader = draft + '&release=1'
    guest = bearer(make_user(username='reader', email='reader@example.com').user_id)
    assert data(client, f'project/{t.pid}{draft}', t.h)['playback_mode'] == 'draft'
    assert data(client, f'project/{t.pid}{reader}', t.h)['playback_mode'] == 'reader'
    assert data(client, f'project/{t.pid}{draft}', guest)['playback_mode'] == 'reader'
    assert data(client, f'project/{t.pid}{draft}')['playback_mode'] == 'reader'

    def read(resource, scope):
        return data(client, resource + scope, t.h)

    def write(method, resource, payload, scope=draft):
        res = client.open('/project/' + resource + scope, method=method, json=payload, headers=t.h)
        assert res.status_code == 200, res.get_json()

    saves = f'saves/{t.pid}'
    reads = f'reads/{t.pid}'
    meta = f'meta/{t.pid}'
    for slot in (0, 1):
        for scope, value in ((reader, 5), (draft, 13)):
            write('PUT', f'{saves}/{slot}', dict(state={'trust': value}), scope)
        assert read(f'{saves}/{slot}', reader)['state'] == {'trust': 5}
        assert read(f'{saves}/{slot}', '')['state'] == {'trust': 5}
        assert read(f'{saves}/{slot}', draft)['state'] == {'trust': 13}
    assert data(client, saves + draft, guest) == []
    write('DELETE', f'{saves}/0', {})
    assert len(read(saves, reader)) == 2
    assert len(read(saves, draft)) == 1

    for scope, val, ids in ((reader, 5, [t.a]), (draft, 13, [t.a, t.b])):
        write('POST', reads, {'content_ids': ids}, scope)
        write('PUT', meta, {'variables': {'trust': val}}, scope)
        assert read(reads, scope)['content_ids'] == ids
        assert read(meta, scope)['variables'] == {'trust': val}
    write('DELETE', reads, {})
    assert read(reads, reader)['content_ids'] == [t.a]
    assert read(meta, reader)['variables'] == {'trust': 5}

    end = f'endings/{t.pid}'
    music = f'music_gallery/{t.pid}'
    achievements = f'achievements/{t.pid}'
    ending = read(end, draft)[0]['ending_id']
    for scope in (draft, reader):
        assert not read(end, scope)[0]['unlocked']
        assert not read(achievements, scope)[0]['unlocked']
        assert read(music, scope)['unlocked_count'] == 0
        write('POST', f'{end}/{ending}/unlock', {}, scope)
        write('POST', f'{achievements}/check', {'finished': True}, scope)
        write('POST', f'{music}/unlock', {'music_url': '/static/music.mp3'}, scope)
        assert read(end, scope)[0]['unlocked']
        assert read(achievements, scope)[0]['unlocked']
        assert read(music, scope)['unlocked_count'] == 1

    # 预览期间权限变化时，旧标签不能把试玩内容写进正式存档。
    for params, status in ((draft + '&play_mode=reader', 409),
                           (reader + '&play_mode=draft', 409),
                           (f'?play_project={t.pid + 1}', 400)):
        res = client.put(f'/project/{saves}/0{params}', json={'state': {'trust': 999}}, headers=t.h)
        assert res.status_code == status
    assert read(f'{saves}/0', reader)['state'] == {'trust': 5}
