"""两个窗口从同一份草稿开始，先后保存场景、选项和剧情图。"""
from copy import deepcopy

import pytest

from app.models import ProjectVersion
from app.project.version_service import build_snapshot
from tests.test_p0_workflow import data, story


def _open_script(client, t):
    rows = data(client, f'dialogues/{t.sid}', t.h)
    base = {str(row['content_id']): {'line': deepcopy(row)} for row in rows}
    base[str(t.a)]['choices'] = data(client, f'branches/{t.pid}', t.h)
    base[str(t.a)]['effects'] = data(client, f'effects/{t.pid}/{t.a}', t.h)
    return {'dialogues': rows, 'base': base}


def _save_script(client, t, payload):
    return client.put(f'/project/scenes/{t.sid}/script', headers=t.h, json=payload)


def _save_choices(client, t, choices, **kwargs):
    return client.put(f'/project/branches/{t.pid}/source/{t.a}', headers=t.h,
                      json={'choices': choices, **kwargs})


def _save_graph(client, t, edges, **kwargs):
    return client.post(f'/project/branches/{t.pid}/batch', headers=t.h,
                       json={'branches': edges, 'replace': True, **kwargs})


def _state(t):
    return build_snapshot(t.pid), ProjectVersion.query.filter_by(project_id=t.pid).count()


def _assert_conflict(response, t, before):
    assert response.status_code == 409, response.get_json()
    assert response.get_json()['success'] is False
    assert response.get_json()['message']
    assert _state(t) == before


def test_different_lines_merge_and_return_current_dialogues(story, client):
    t = story
    first = _open_script(client, t)
    second = _open_script(client, t)
    first['dialogues'][1]['content_text'] = '打开了信。'
    second['dialogues'][2]['content_text'] = '沿着桥走。'
    assert _save_script(client, t, first).status_code == 200
    saved = _save_script(client, t, second)
    assert saved.status_code == 200, saved.get_json()
    rows = saved.get_json()['data']
    assert rows[1]['_merged'] is True
    expected = ['桥上有封信。', '打开了信。', '沿着桥走。']
    assert [row['content_text'] for row in rows] == expected
    assert [row['content_text'] for row in data(client, f'dialogues/{t.sid}', t.h)] == expected


def test_conflicting_last_line_rolls_back_prior_text_choice_effect_and_version(story, client):
    t = story
    first = _open_script(client, t)
    second = _open_script(client, t)
    first['dialogues'][-1]['content_text'] = '往西走。'
    assert _save_script(client, t, first).status_code == 200
    before = _state(t)

    # 冲突出现在最后一行，前面已执行的选项删除、译文删除和变量写入都应回滚。
    second['dialogues'][0].update(content_text='会消失的改动', choices=[],
                                  effects=[{'variable_id': t.vid, 'delta': 8}])
    second['dialogues'][-1]['content_text'] = '往东走。'
    _assert_conflict(_save_script(client, t, second), t, before)


def test_stale_single_line_save_cannot_undo_scene_edit(story, client):
    t = story
    script = _open_script(client, t)
    original = script['base'][str(t.b)]['line']
    script['dialogues'][1]['content_text'] = '台词已改写'
    assert _save_script(client, t, script).status_code == 200
    before = _state(t)
    stale = dict(original, base=original, voice_url='/static/old.mp3')
    result = client.put(f'/project/dialogues/{t.b}', headers=t.h, json=stale)
    _assert_conflict(result, t, before)


def test_old_graph_cannot_restore_deleted_choices(story, client):
    t = story
    graph = data(client, f'story_graph/{t.pid}', t.h)
    choices = data(client, f'branches/{t.pid}', t.h)
    assert _save_choices(client, t, [], base=choices).status_code == 200
    before = _state(t)
    stale = _save_graph(client, t, graph['edges'], base_revision=graph['branch_revision'])
    _assert_conflict(stale, t, before)
    assert data(client, f'branches/{t.pid}', t.h) == []


@pytest.mark.parametrize('delete', [False, True])
def test_old_graph_cannot_overwrite_or_delete_new_choices(story, client, delete):
    t = story
    graph = data(client, f'story_graph/{t.pid}', t.h)
    choices = data(client, f'branches/{t.pid}', t.h)
    updated = [dict(choices[0], choice_text='读信'), dict(target_content_id=t.c, choice_text='离开')]
    assert _save_choices(client, t, updated, base=choices).status_code == 200
    before = _state(t)

    edges = [] if delete else [dict(graph['edges'][0], choice_text='旧图修改')]
    stale = _save_graph(client, t, edges, base_revision=graph['branch_revision'])
    _assert_conflict(stale, t, before)
    fresh = data(client, f'story_graph/{t.pid}', t.h)
    assert fresh['branch_revision'] != graph['branch_revision']
    assert [e['choice_text'] for e in fresh['edges']] == ['读信', '离开']


@pytest.mark.parametrize('delete', [False, True])
@pytest.mark.parametrize('editor', ['script', 'choices'])
def test_stale_choices_cannot_undo_graph_edit(story, client, delete, editor):
    t = story
    script = _open_script(client, t)
    base = script['base'][str(t.a)]['choices']
    graph = data(client, f'story_graph/{t.pid}', t.h)
    edges = [] if delete else [dict(graph['edges'][0], choice_text='剧情图改写')]
    result = _save_graph(client, t, edges, base_revision=graph['branch_revision'])
    assert result.status_code == 200, result.get_json()
    assert [e['choice_text'] for e in data(client, f'branches/{t.pid}', t.h)] == (
        [] if delete else ['剧情图改写'])
    before = _state(t)

    local = [dict(base[0], choice_text='旧选项改写')]
    if editor == 'script':
        script['dialogues'][0].update(content_text='不能单独落库', choices=local)
        response = _save_script(client, t, script)
    else:
        response = _save_choices(client, t, local, base=base)
    _assert_conflict(response, t, before)


@pytest.mark.parametrize('replace', [False, True])
def test_stale_effects_cannot_overwrite_new_value(story, client, replace):
    t = story
    first = _open_script(client, t)
    second = _open_script(client, t)
    first['dialogues'][0]['effects'] = [{'variable_id': t.vid, 'delta': 4}]
    assert _save_script(client, t, first).status_code == 200
    before = _state(t)
    if replace:
        second['replace_ids'] = [t.a, t.b, t.c]
        second['dialogues'] = [{'content_type': '描述', 'content_text': '整场替换'}]
    else:
        second['dialogues'][0]['effects'] = []
    _assert_conflict(_save_script(client, t, second), t, before)


def test_reorder_rejects_another_windows_stale_order(story, client):
    t = story
    rows = data(client, f'dialogues/{t.sid}', t.h)
    base = {str(row['content_id']): {'line': row} for row in rows}
    url = f'/project/dialogues/reorder/{t.sid}'
    first = {'ordered_content_ids': [t.a, t.c, t.b], 'base': base}
    result = client.post(url, headers=t.h, json=first)
    assert result.status_code == 200, result.get_json()
    before = _state(t)
    stale = {'ordered_content_ids': [t.b, t.a, t.c], 'base': base}
    _assert_conflict(client.post(url, headers=t.h, json=stale), t, before)
    current = data(client, f'dialogues/{t.sid}', t.h)
    assert [row['content_id'] for row in current] == first['ordered_content_ids']


def test_empty_effects_base_protects_concurrent_first_addition(story, client):
    t = story
    path = f'effects/{t.pid}/{t.b}'
    base = data(client, path, t.h)
    assert base == []
    url = f'/project/{path}'
    first = {'effects': [{'variable_id': t.vid, 'delta': 3}], 'base': base}
    result = client.put(url, headers=t.h, json=first)
    assert result.status_code == 200, result.get_json()
    before = _state(t)
    stale = {'effects': [{'variable_id': t.vid, 'delta': 9}], 'base': base}
    _assert_conflict(client.put(url, headers=t.h, json=stale), t, before)
    assert data(client, path, t.h)[0]['delta'] == 3


def test_legacy_clients_can_save_without_base_or_revision(story, client):
    t = story
    rows = data(client, f'dialogues/{t.sid}', t.h)
    rows[1]['content_text'] = '旧版编辑器'
    assert _save_script(client, t, {'dialogues': rows}).status_code == 200
    choice = data(client, f'branches/{t.pid}', t.h)[0]
    assert _save_choices(client, t, [dict(choice, choice_text='拿起信')]).status_code == 200
    assert _save_graph(client, t, [dict(choice, choice_text='读信')]).status_code == 200
    assert data(client, f'dialogues/{t.sid}', t.h)[1]['content_text'] == '旧版编辑器'
    assert data(client, f'branches/{t.pid}', t.h) == [dict(choice, choice_text='读信')]
    effects = {'effects': [{'variable_id': t.vid, 'delta': 2}]}
    assert client.put(f'/project/effects/{t.pid}/{t.a}', headers=t.h, json=effects).status_code == 200
    order = {'ordered_content_ids': [t.a, t.c, t.b]}
    assert client.post(f'/project/dialogues/reorder/{t.sid}', headers=t.h, json=order).status_code == 200


def test_reorder_requires_all_rows_exactly_once(story, client):
    t = story
    before = _state(t)
    url = f'/project/dialogues/reorder/{t.sid}'
    for ids in ([t.a, t.c], [t.a, t.b, t.a], [t.b, t.c, None]):
        assert client.post(url, headers=t.h, json={'ordered_content_ids': ids}).status_code == 400
    response = client.post(url, headers=t.h, json={
        'ordered_content_ids': [t.c, t.a, t.b], 'base': {str(t.a): {'line': None}}})
    _assert_conflict(response, t, before)
