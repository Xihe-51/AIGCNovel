"""检查器和播放器都用有效台词 ID 定位，避免版本插行后跳到其他分支。"""
from app import db, models as m
from tests.test_p0_workflow import data, story


def test_save_inspector_uses_stable_ids_and_supports_legacy_slots(client, story):
    t = story
    url = f'/project/saves/{t.pid}/'
    state = dict(scene_id=t.sid, content_id=t.b, sceneIndex=0, dialogueIndex=1)
    for slot, saved in enumerate([state, dict(state, scene_id=900, content_id=901),
                                  dict(sceneIndex=0, dialogueIndex=0), dict(state, content_id=901)]):
        response = client.put(url + str(slot), json={'state': saved}, headers=t.h)
        assert response.status_code == 200

    added = m.Scene(project_id=t.pid, title='新开头', order_num=0)
    db.session.add(added)
    db.session.flush()
    db.session.add(m.ScriptContent(project_id=t.pid, scene_id=added.scene_id, order_num=1,
                                   content_type='描述', content_text='新增场景'))
    db.session.add(m.ScriptContent(project_id=t.pid, scene_id=t.sid, order_num=0,
                                   content_type='描述', content_text='新增台词'))
    db.session.commit()
    path = f'save_inspector/{t.pid}'
    items = {r['slot']: r for r in data(client, path, t.h)['items']}
    assert items[0]['content_id'] == t.b and items[0]['content_text'] == '打开信。'
    assert items[0]['scene_order'] == 2
    assert items[1]['scene_id'] is None and items[1]['content_id'] is None
    assert items[2]['content_text'] == '新增场景'
    assert items[3]['scene_id'] == t.sid and items[3]['content_id'] == t.a
    detail = data(client, f'{path}/{t.uid}/0', t.h)
    assert detail['content_id'] == t.b and detail['state'] == state
