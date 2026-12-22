"""以项目初始数值模拟分支，报告已走通的结局、路径、无出口循环和未覆盖内容。"""
from flask import jsonify

from . import project
from .route_search import analyze_routes, search_routes
from .save_views import _owned_project
from .story_path import load_graph
from .story_runtime import _snippet, condition_text

MAX_LIST = 60
MAX_ROUTE_CHOICES = 16


def regression_report(graph):
    result = search_routes(graph)
    observed = result.observed
    loops, paths, paths_limited = analyze_routes(result)
    reached = result.endings
    visited = set(result.contents)
    locked = sorted(observed.locked - observed.unlocked)
    scenes = {int(s.scene_id): s.title for s in graph['scenes']}
    nodes = graph['nodes']

    def location(cid):
        node = nodes[cid]
        sid = int(node.scene_id)
        return {'scene_id': sid, 'scene_title': scenes[sid], 'content_id': cid,
                'text': _snippet(node.content_text)}

    def branch(edge):
        source, target = int(edge.source_content_id), int(edge.target_content_id)
        return {'path_id': int(edge.path_id), 'from': source,
                'scene_id': int(nodes[source].scene_id),
                'choice_text': _snippet(edge.choice_text, 60),
                'target_content_id': target,
                'target_scene_id': int(nodes[target].scene_id) if target in nodes else None}

    def choices_to(state):
        length, steps = result.route(state)
        return {'step_count': length, 'choice_count': len(steps),
                'choices': [branch(edge) for edge in steps[:MAX_ROUTE_CHOICES]]}

    def ending_info(ending):
        eid, cid = int(ending.ending_id), int(ending.content_id)
        info = {'ending_id': eid, 'title': ending.title, 'content_id': cid,
                'scene_id': int(nodes[cid].scene_id) if cid in nodes else None}
        if eid in reached:
            info.update(choices_to(reached[eid]))
        elif isinstance(ending.conditions, list):
            info['conditions'] = condition_text({'items': ending.conditions})
        return info

    endings = graph['endings']
    missed = [e for e in endings if int(e.ending_id) not in reached]
    found = [e for e in endings if int(e.ending_id) in reached]
    unvisited = [int(c.content_id) for c in graph['contents'] if int(c.content_id) not in visited
                 and int(c.content_id) in nodes]
    gated = [item for pid, item in observed.blocked_choices.items() if pid not in observed.usable_choices]
    fallback = list(observed.fallback_jumps.values())
    total = len(nodes)
    # 先列出无出口循环，避免大量有出口的回路挤掉最需要处理的条目。
    loops.sort(key=lambda item: (not item.closed, item.start))
    return {
        'summary': {
            'state_count': len(result.contents),
            'path_count': paths,
            'path_count_limited': paths_limited,
            'node_total': total,
            'node_visited': len(visited),
            'node_pct': round(len(visited) * 100 / total) if total else 0,
            'ending_total': len(endings),
            'ending_reached': len(reached),
            'locked_scene_count': len(locked),
            'gated_choice_count': len(gated),
            'dead_end_count': len(result.dead),
            'skipped_node_count': len(observed.skipped - visited),
            'loop_count': len(loops),
            'closed_loop_count': sum(loop.closed for loop in loops),
            'fallback_jump_count': len(fallback),
            'capped': result.capped,
        },
        'endings': {
            'reached': [ending_info(e) for e in found[:MAX_LIST]],
            'missed': [ending_info(e) for e in missed[:MAX_LIST]],
        },
        'loops': [{**location(loop.cycle[0]), 'closed': loop.closed,
                   'cycle': loop.cycle[:MAX_ROUTE_CHOICES], 'length': len(loop.cycle),
                   **choices_to(loop.start)} for loop in loops[:MAX_LIST]],
        'unvisited_nodes': [location(cid) for cid in unvisited[:MAX_LIST]],
        'gated_choices': [{**branch(edge), 'conditions': reason} for edge, reason in gated[:MAX_LIST]],
        'fallback_jumps': [{**branch(edge), 'conditions': reason} for edge, reason in fallback[:MAX_LIST]],
        'locked_scenes': [{'scene_id': sid, 'title': scenes[sid],
                           'conditions': condition_text(graph['locks'][sid])}
                          for sid in locked[:MAX_LIST]],
        'dead_ends': [{**location(cid), 'reason': reason, **choices_to(state)}
                      for (cid, reason), state in list(result.dead.items())[:MAX_LIST]],
    }


@project.route('/story_regression/<int:project_id>', methods=['GET'])
def story_regression(project_id):
    _, err = _owned_project(project_id)
    if err:
        return err
    return jsonify(success=True, data=regression_report(load_graph(project_id, presentation=False)))
