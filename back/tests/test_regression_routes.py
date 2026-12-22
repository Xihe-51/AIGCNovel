"""用同一份小剧本对照播放器跳转规则、回归报告、合成读者和指定结局导出。"""
from types import SimpleNamespace

import pytest

from app import db
from app.models import (BranchPath, ContentEffect, Ending, ProjectVariable, Scene,
                        SceneLock, ScriptContent)
from app.project.story_path import load_graph, walk_route


def _gate(value=1):
    return {'variable': 'trust', 'op': '>=', 'value': value}


@pytest.fixture
def story(client, make_user, make_project, bearer):
    owner = make_user('writer')
    auth = bearer(owner.user_id)
    pid = make_project(owner.user_id).project_id

    def add(row):
        db.session.add(row)
        db.session.flush()
        return row

    def scene(title, order, lock=None):
        sid = add(Scene(project_id=pid, title=title, order_num=order)).scene_id
        if lock:
            add(SceneLock(project_id=pid, scene_id=sid, conditions=lock))
        return sid

    var = add(ProjectVariable(project_id=pid, name='trust', label='信任', initial_value=0, max_value=3))
    first = scene('河边', 1)

    def node(text, order, sid=None, choice=False, gate=None, delta=0):
        cid = add(ScriptContent(project_id=pid, scene_id=sid or first, order_num=order,
                                content_type='选择' if choice else '描述', content_text=text,
                                branch_condition=gate)).content_id
        if delta:
            add(ContentEffect(content_id=cid, variable_id=var.variable_id, delta=delta))
        return cid

    def edge(source, target, text='', gate=None):
        return add(BranchPath(project_id=pid, source_content_id=source, target_content_id=target,
                              choice_text=text, conditions=gate)).path_id

    def end(at, title, gate=None):
        return add(Ending(project_id=pid, content_id=at, title=title,
                          conditions=[gate] if gate else [])).ending_id

    def fetch(route='story_regression'):
        db.session.commit()
        response = client.get(f'/project/{route}/{pid}', headers=auth)
        assert response.status_code == 200, response.get_json()
        return response.get_json()['data']

    return SimpleNamespace(pid=pid, first=first, auth=auth, scene=scene, node=node, edge=edge,
                           end=end, fetch=fetch, walk=lambda **kw: walk_route(load_graph(pid), **kw))


def test_locked_automatic_jump_falls_back_to_sequence(story):
    s = story
    start = s.node('开头', 1)
    fallback = s.node('沿河走', 2)
    closed = s.node('城中', 1, sid=s.scene('封锁', 2, _gate()))
    s.edge(start, closed)
    expected = s.end(fallback, '渡船')
    s.end(closed, '进城')
    report = s.fetch()
    route = s.walk()
    readers = s.fetch('synthetic_readers')['readers']
    outcomes = {
        'regression': [e['title'] for e in report['endings']['reached']],
        'export': (route['ending'] or {}).get('title'),
        'readers': [(r['ending'] or {}).get('title') for r in readers],
    }
    assert outcomes == {'regression': ['渡船'], 'export': '渡船', 'readers': ['渡船'] * 4}
    assert report['summary']['dead_end_count'] == 0
    assert report['summary']['locked_scene_count'] == 1
    assert route['ending']['ending_id'] == expected


def test_blocked_options_do_not_consume_a_choice_or_skip_to_the_next_line(story):
    s = story
    source = s.node('走哪条路？', 1, choice=True)
    hidden = s.node('有条件的台词', 2, gate=_gate())
    wrong = s.node('不能从被锁的台词顺延到这里', 3)
    available = s.node('去码头', 4)
    closed = s.node('秘密', 1, sid=s.scene('封锁', 2, _gate()))
    a = s.edge(source, closed, '进城')
    b = s.edge(source, hidden, '问路')
    c = s.edge(source, available, '坐船')
    s.end(wrong, '误入')
    expected = s.end(available, '渡船')
    s.end(closed, '进城')
    report = s.fetch()
    assert [e['ending_id'] for e in report['endings']['reached']] == [expected]
    assert {e['path_id'] for e in report['gated_choices']} == {a, b}
    assert report['summary']['dead_end_count'] == 0
    route = s.walk()
    assert route['ending']['ending_id'] == expected
    assert [o['path_id'] for o in route['choices'][0]['options']] == [c]
    assert route['choices'][0]['options'][0]['target_scene_id'] == s.first


def test_target_ending_checks_values_instead_of_taking_the_shortest_structural_edge(story):
    s = story
    choice = s.node('出发', 1, choice=True)
    gain = s.node('先收集线索', 2, delta=1)
    destination = s.node('城门口', 3)
    other = s.node('回家', 4)
    s.edge(choice, destination, '抄近道')
    key = s.edge(choice, gain, '取钥匙')
    expected = s.end(destination, '入城', _gate())
    s.end(other, '未能进入')
    target = s.walk(target_ending_id=expected)
    assert target['ending']['ending_id'] == expected
    assert [n['content_id'] for n in target['route']] == [choice, gain, destination]
    assert target['choices'][0]['chosen_path_id'] == key
    assert s.walk()['ending']['title'] == '未能进入'


def test_readers_only_count_available_alternatives_and_keep_unabridged_totals(story):
    s = story
    chain = [s.node(f'一路向前{i}', i+1, choice=True) for i in range(32)]
    goal = s.node('到家', 33)
    shortcut = s.node('还没开启', 34)
    for i, src in enumerate(chain):
        s.edge(src, chain[i+1] if i+1 < len(chain) else goal, '继续')
    s.edge(chain[0], shortcut, '从未解锁', _gate(9))
    s.end(goal, '家')
    data = s.fetch('synthetic_readers')
    assert data['aggregate']['choice_total'] == 32*4
    assert data['aggregate']['ignored_options'] == []
    assert data['aggregate']['impossible_choice_count'] == 1
    assert all(len(r['choices']) == 30 for r in data['readers'])


def test_readers_stop_repeated_actions_without_losing_patience_or_later_options(story):
    s = story
    start = s.node('再来一遍？', 1, choice=True)
    back = s.node('回头', 2)
    goal = s.node('家', 3)
    s.edge(start, back, '陪我一会儿')
    s.edge(start, goal, '回家')
    s.edge(back, start)
    s.end(goal, '家')
    readers = {r['key']: r for r in s.fetch('synthetic_readers')['readers']}
    assert readers['romance']['stop_reason'] == 'cycle'
    assert readers['romance']['stats']['node_count'] == 2
    assert readers['completionist']['ending']['title'] == '家'
    # 速通读者已经选过一次回家。全收集读者先试未选项，次数持平时按顺序再选一次。
    assert readers['completionist']['stats']['choice_count'] == 3


def test_loop_with_a_choice_exit_is_distinct_from_an_infinite_automatic_loop(story):
    s = story
    start = s.node('再看看？', 1, choice=True)
    back = s.node('回到选项', 2)
    trapped_a = s.node('迷宫一', 3)
    trapped_b = s.node('迷宫二', 4)
    free = s.node('回家', 5)
    s.edge(start, free, '离开')
    s.edge(start, back, '再看看')
    s.edge(start, trapped_a, '进入迷宫')
    s.edge(back, start)
    s.edge(trapped_a, trapped_b)
    s.edge(trapped_b, trapped_a)
    s.end(free, '走出迷宫')
    report = s.fetch()
    summary = report['summary']
    assert summary['state_count'] == 5
    assert summary['loop_count'] == 2
    assert summary['closed_loop_count'] == 1
    assert summary['capped'] is False and summary['path_count'] == -1
    assert report['loops'][0]['cycle'] == [trapped_a, trapped_b, trapped_a]
    assert report['loops'][1]['cycle'] == [start, back, start]
    assert report['endings']['reached'][0]['choices'][0]['choice_text'] == '离开'


def test_loop_groups_keep_shortest_entry_and_split_when_exit_is_conditional(story):
    s = story
    start = s.node('进入迷宫？', 1, choice=True)
    gain = s.node('多一把钥匙', 2, delta=1)
    inside = s.node('迷宫', 3, choice=True)
    back = s.node('返回', 4)
    out = s.node('出口', 5)
    s.edge(start, gain, '拿一把钥匙', {'variable': 'trust', 'op': '<', 'value': 2})
    s.edge(gain, start)
    s.edge(start, inside, '走进迷宫')
    s.edge(inside, back, '走廊')
    s.edge(back, inside)
    s.edge(inside, out, '开门', _gate(2))
    s.end(out, '天亮')
    report = s.fetch()
    assert report['summary']['loop_count'] == 2
    assert report['summary']['closed_loop_count'] == 1
    closed, opened = report['loops']
    assert closed['cycle'] == opened['cycle'] == [inside, back, inside]
    assert [c['choice_text'] for c in closed['choices']] == ['走进迷宫']
    assert [c['choice_text'] for c in opened['choices']] == ['拿一把钥匙', '拿一把钥匙', '走进迷宫']


def test_same_content_with_changed_values_keeps_distinct_choice_visits(story):
    s = story
    start = s.node('准备好了吗', 1, choice=True)
    gain = s.node('积攒信任', 2, delta=1)
    final = s.node('渡船', 3)
    again = s.edge(start, gain, '再谈一次', {'variable': 'trust', 'op': '<', 'value': 2})
    s.edge(gain, start)
    leave = s.edge(start, final, '启程', _gate(2))
    ending = s.end(final, '同行')
    report = s.fetch()
    assert report['summary']['loop_count'] == 0
    assert report['summary']['path_count'] == 1
    assert report['summary']['gated_choice_count'] == 0
    found = report['endings']['reached'][0]
    assert found['choice_count'] == 3 and found['step_count'] == 6
    assert [c['path_id'] for c in found['choices']] == [again, again, leave]
    route = s.walk(target_ending_id=ending)
    assert [r['chosen_text'] for r in route['route'] if r.get('chosen_text')] == [
        '再谈一次', '再谈一次', '启程']


def test_an_entry_available_on_another_route_is_not_reported_as_permanently_locked(story):
    s = story
    source = s.node('取钥匙？', 1, choice=True)
    gain = s.node('取钥匙', 2, delta=1)
    next_node = s.node('门前', 3)
    temple = s.node('入庙', 1, sid=s.scene('寺庙', 2, _gate()))
    other = s.node('返程', 1, sid=s.scene('外城', 3))
    s.edge(source, gain, '好')
    s.edge(source, next_node, '不了')
    s.end(temple, '庙中')
    s.end(other, '城外')
    report = s.fetch()
    assert report['summary']['ending_reached'] == 2
    assert report['locked_scenes'] == []
    assert report['summary']['locked_scene_count'] == 0
    assert report['summary']['path_count'] == 2


def test_diamond_merges_do_not_exhaust_the_state_budget_or_erase_path_counts(story):
    s = story
    tail = None
    for i in range(15):
        branch = s.node(f'岔路{i}', 3*i + 1, choice=True)
        if tail is not None:
            s.edge(tail, branch)
        a = s.node('左边', 3*i + 2)
        b = s.node('右边', 3*i + 3)
        s.edge(branch, a, '向左')
        s.edge(branch, b, '向右')
        tail = a
    end = s.node('合流', 46)
    s.edge(tail, end)
    s.end(end, '到家')
    report = s.fetch()
    assert report['summary']['path_count'] == 2**15
    assert report['summary']['state_count'] == 46
    assert report['summary']['node_visited'] == 46
    assert report['summary']['capped'] is False
    assert report['summary']['path_count_limited'] is False
    patrol = s.fetch('story_patrol')
    assert patrol['summary']['capped'] is True
    assert patrol['summary']['path_count'] == patrol['summary']['complete_paths'] == 2000
    assert len(patrol['paths']) == 80


def test_patrol_analyzes_a_loop_at_entry_and_counts_its_exit(story):
    s = story
    start = s.node('继续？', 1, choice=True)
    back = s.node('回头', 2)
    out = s.node('终点', 3)
    s.edge(start, back, '再看看')
    s.edge(start, out, '离开')
    s.edge(back, start)
    s.end(out, '走出')
    patrol = s.fetch('story_patrol')
    assert patrol['summary']['start_count'] == 0
    assert patrol['summary']['loop_paths'] == patrol['summary']['complete_paths'] == 1
    loop = next(p for p in patrol['paths'] if p['end_type'] == 'loop')
    assert [n['content_id'] for n in loop['nodes']] == [start, back, start]
    assert len(loop['transitions']) == 2
    orphan = s.node('单独一段', 4)
    # 给终点一条显式边，避免结构图自动补出通往旁支的顺序边；巡检在结局处停止。
    s.edge(out, start)
    s.end(orphan, '旁支')
    patrol = s.fetch('story_patrol')
    assert patrol['summary']['first_line_added'] and patrol['summary']['start_count'] == 1
    assert patrol['summary']['loop_paths'] == 1 and patrol['summary']['complete_paths'] == 2


def test_every_choice_blocked_is_one_dead_end_not_a_route_or_a_scene_skip(story):
    s = story
    start = s.node('选个入口', 1, choice=True)
    hidden = s.node('不可见', 2, gate=_gate())
    other = s.node('其他', 3)
    s.edge(start, hidden, '看不见')
    s.edge(start, other, '不可选', _gate(2))
    target = s.end(other, '不应出现')
    report = s.fetch()
    assert report['summary']['dead_end_count'] == 1
    assert report['dead_ends'][0]['content_id'] == start
    assert report['summary']['gated_choice_count'] == 2
    assert report['summary']['ending_reached'] == 0
    assert s.walk()['stop_reason'] == 'dead_end'
    result = s.walk(target_ending_id=target)
    assert result['route'] == [] and result['stop_reason'] == 'unreachable'


def test_first_matching_ending_wins_and_a_shadowed_ending_is_not_exported(story):
    s = story
    line = s.node('第一句', 1, delta=1)
    first = s.end(line, '第一结局', _gate())
    shadowed = s.end(line, '备用结局')
    report = s.fetch()
    assert [e['ending_id'] for e in report['endings']['reached']] == [first]
    assert [e['ending_id'] for e in report['endings']['missed']] == [shadowed]
    assert not s.walk(target_ending_id=shadowed)['route']


def test_truncation_never_proves_a_loop_has_no_exit(story):
    from app.project.route_search import analyze_routes, search_routes
    s = story
    start = s.node('选择', 1, choice=True)
    loop = s.node('返回', 2)
    end = s.node('结局', 3)
    s.edge(start, loop, '返回')
    s.edge(loop, start)
    s.edge(start, end, '出口')
    s.end(end, '出口')
    search = search_routes(load_graph(s.pid), state_limit=2)
    assert search.capped is True
    loops, count, _ = analyze_routes(search)
    assert loops == [] and count == -1


def test_docx_exports_keep_each_visit_and_refuse_to_substitute_another_ending(story, client):
    from io import BytesIO
    from zipfile import ZipFile
    from xml.etree import ElementTree

    pytest.importorskip('docx')
    s = story
    source = s.node('要现在走吗？', 1, choice=True)
    gain = s.node('交谈', 2, delta=1)
    target = s.node('撑船', 3)
    s.edge(source, gain, '再谈一次')
    s.edge(gain, source)
    s.edge(source, target, '启程', _gate(2))
    good = s.end(target, '共同渡河')
    missed = s.end(target, '被前一个结局挡住')
    db.session.commit()

    url = f'/project/project/{s.pid}/export'
    for fmt in ('novel_docx', 'audio_script', 'storyboard_docx'):
        request = lambda eid: client.get(url, query_string={'format': fmt, 'ending_id': eid}, headers=s.auth)
        response = request(good)
        assert response.status_code == 200, response.get_json(silent=True)
        body = ElementTree.fromstring(ZipFile(BytesIO(response.data)).read('word/document.xml'))
        text = '\n'.join(body.itertext())
        assert '共同渡河' in text and '被前一个结局挡住' not in text
        marker = '▶ ' if fmt == 'storyboard_docx' else '→ '
        assert text.count(marker + '再谈一次') == 2
        assert text.count(marker + '启程') == 1
        assert text.index(marker + '再谈一次') < text.index(marker + '启程')
        response = request(missed)
        assert response.status_code == 422
        assert '指定结局' in response.get_json()['message']
    assert request('oops').status_code == 400
    assert request('0').status_code == 400
    assert request(99999).status_code == 400
    # 默认路线不断选择首项，到达最大值再进一次时已经进入真正的重复状态。
    response = client.get(url, query_string={'format': 'novel_docx'}, headers=s.auth)
    assert response.status_code == 422 and '循环' in response.get_json()['message']


def test_explicit_jump_to_locked_line_continues_from_source_and_does_not_try_second_jump(story):
    s = story
    start = s.node('起点', 1)
    fallback = s.node('正常后续', 2)
    locked = s.node('条件未满足', 3, gate=_gate(3))
    wrong = s.node('跳转后的下一句', 4)
    auto = s.edge(start, locked)
    s.edge(start, wrong)
    expected = s.end(fallback, '正常结局')
    s.end(wrong, '错误结局')
    report = s.fetch()
    assert report['summary']['fallback_jump_count'] == 1
    assert report['fallback_jumps'][0]['path_id'] == auto
    assert '目标台词' in report['fallback_jumps'][0]['conditions']
    assert report['endings']['reached'][0]['ending_id'] == expected
    assert s.walk()['ending']['ending_id'] == expected


def test_report_handles_empty_and_all_locked_openings(story):
    s = story
    empty = s.fetch()
    assert empty['summary']['node_total'] == empty['summary']['path_count'] == 0
    closed = s.scene('静默', 2, lock=_gate())
    s.node('被锁住的第一句', 1, sid=closed)
    report = s.fetch()
    assert report['summary']['node_visited'] == 0
    assert report['locked_scenes'][0]['scene_id'] == closed
    assert s.walk()['stop_reason'] == 'no_content'
