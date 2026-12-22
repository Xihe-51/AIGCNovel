# -*- coding: utf-8 -*-
"""自动剧情巡检：枚举所有简单路径，报告结局覆盖、死路与环。"""
from collections import Counter

from flask import jsonify

from ..models import Ending
from . import project
from .branch_service import get_story_graph
from .save_views import _owned_project
from .story_graph import (_sort_key, build_effective_edges, build_graph, find_start_nodes,
                         reachable_from)

MAX_PATROL_PATHS = 2000
MAX_PATHS_IN_RESPONSE = 80
MAX_NODES_IN_PATH = 40


def _snippet(text, size=40):
    t = (text or '').replace('\n', ' ').strip()
    return t[:size] + ('…' if len(t) > size else '')


def _paths(starts, adj, endings):
    """迭代 DFS。单条路径共用栈与集合，仅取展示用的前缀，避免长篇逐步复制整条来路。"""
    for start in starts:
        nodes, edges, active = [start], [], {start}
        stack = [iter(reversed(adj.get(start, [])))]
        while stack:
            node = nodes[-1]
            if node in endings:
                yield nodes, edges, 'ending', endings[node][0]
            elif not adj.get(node):
                yield nodes, edges, 'dead', '没有配置结局或后续剧情'
            else:
                edge = next(stack[-1], None)
                if edge is not None:
                    target = edge['target_content_id']
                    nodes.append(target)
                    edges.append(edge)
                    if target in active:
                        # 回跳与正常出口可能并存，两种走法都应记录。
                        yield nodes, edges, 'loop', '回到已走过的节点'
                        nodes.pop()
                        edges.pop()
                    else:
                        active.add(target)
                        stack.append(iter(reversed(adj.get(target, []))))
                    continue
            active.remove(nodes.pop())
            stack.pop()
            if edges:
                edges.pop()


@project.route('/story_patrol/<int:project_id>', methods=['GET'])
def story_patrol(project_id):
    _, err = _owned_project(project_id)
    if err:
        return err

    ok, graph = get_story_graph(project_id, with_validation=True)
    if not ok:
        return jsonify({'success': False, 'message': graph if isinstance(graph, str) else '读取剧情图失败'}), 500

    nodes = graph.get('nodes') or []
    edges = graph.get('edges') or []
    validation = graph.get('validation') or {}
    if not nodes:
        return jsonify({
            'success': True,
            'data': {
                'summary': {
                    'node_count': 0, 'edge_count': 0, 'start_count': 0,
                    'path_count': 0, 'complete_paths': 0, 'dead_end_paths': 0,
                    'loop_paths': 0, 'unreachable_nodes': 0, 'cycle_count': 0,
                    'capped': False,
                },
                'paths': [], 'dead_ends': [], 'cycles': [],
            },
        })

    effective, _synthetic = build_effective_edges(nodes, edges, auto_sequence=True)
    node_map, adj, radj, valid_edges, dangling = build_graph(nodes, effective)
    starts = find_start_nodes(node_map, radj)

    ending_titles = {}
    for ending in Ending.query.filter_by(project_id=project_id).all():
        ending_titles.setdefault(int(ending.content_id), []).append(ending.title)

    # 有回跳指向开头时，零入度节点可能只剩一段孤立剧情。保留结构诊断，也巡检真实开头。
    first = min(node_map, key=lambda cid: _sort_key(node_map[cid]))
    entries = starts if first in starts else [first, *starts]
    reached_nodes = reachable_from(entries, adj)
    unreachable = [cid for cid in node_map if cid not in reached_nodes]

    paths_out = []
    dead_end_counter = Counter()
    complete = 0
    dead = 0
    loops = 0
    capped = False

    def build_path(node_path, trans, end_type, end_label):
        rows = []
        for cid in node_path[:MAX_NODES_IN_PATH]:
            n = node_map.get(cid) or {}
            rows.append({
                'content_id': int(cid),
                'scene_id': int(n.get('scene_id') or 0),
                'scene_title': n.get('scene_title') or '',
                'content_type': n.get('content_type') or '',
                'text': _snippet(n.get('content_text')),
            })
        transitions = []
        for e in trans[:MAX_NODES_IN_PATH]:
            transitions.append({
                'from': int(e.get('source_content_id') or 0),
                'to': int(e.get('target_content_id') or 0),
                'choice_text': e.get('choice_text') or ('顺序播放' if e.get('synthetic') else '自动跳转'),
            })
        return {
            'length': len(node_path),
            'end_type': end_type,
            'end_label': end_label,
            'nodes': rows,
            'transitions': transitions,
            'truncated': len(node_path) > MAX_NODES_IN_PATH,
        }

    for i, (path, trans, kind, label) in enumerate(_paths(entries, adj, ending_titles)):
        if i >= MAX_PATROL_PATHS:
            capped = True
            break
        if kind == 'ending':
            complete += 1
        elif kind == 'dead':
            dead += 1
            dead_end_counter[path[-1]] += 1
        else:
            loops += 1
        if i < MAX_PATHS_IN_RESPONSE:
            paths_out.append(build_path(path, trans, kind, label))

    dead_ends = []
    for cid, count in dead_end_counter.most_common(20):
        n = node_map.get(cid) or {}
        dead_ends.append({
            'content_id': int(cid),
            'scene_id': int(n.get('scene_id') or 0),
            'scene_title': n.get('scene_title') or '',
            'content_type': n.get('content_type') or '',
            'text': _snippet(n.get('content_text')),
            'path_count': count,
        })

    cycles = []
    for cyc in (validation.get('cycles') or [])[:10]:
        cycles.append({
            'nodes': [
                {
                    'content_id': int(cid),
                    'scene_title': (node_map.get(cid) or {}).get('scene_title') or '',
                    'text': _snippet((node_map.get(cid) or {}).get('content_text')),
                } for cid in cyc
            ],
        })

    return jsonify({
        'success': True,
        'data': {
            'summary': {
                'node_count': len(nodes),
                'edge_count': len(valid_edges),
                'dangling_edges': len(dangling),
                'start_count': len(starts),
                'first_line_added': first not in starts,
                'path_count': complete + dead + loops,
                'complete_paths': complete,
                'dead_end_paths': dead,
                'loop_paths': loops,
                'unreachable_nodes': len(unreachable),
                'cycle_count': len(validation.get('cycles') or []),
                'capped': capped,
            },
            'paths': paths_out,
            'dead_ends': dead_ends,
            'cycles': cycles,
        },
    })
