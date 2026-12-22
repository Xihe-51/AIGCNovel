# -*- coding: utf-8 -*-
"""共享的剧情路线推演：合成读者与多形态导出都基于这里。

规则与 regression_views / 播放器保持一致：
- 场景锁不满足 → 跳过场景
- 台词条件不满足 → 跳过台词
- 节点先结算数值变化，再判定结局
- 选择节点枚举条件成立的选项
- 普通节点优先走条件成立的自动跳转边，否则顺序推进
"""
from ..models import (BranchPath, Character, CharacterAvatar, ContentDirective, ContentEffect,
                      Ending, ProjectVariable, Scene, SceneLock, ScriptContent)

from .story_runtime import (_clamp, _int, _snippet, condition_text, ending_hit, eval_condition,
                            first_playable, play_step)
from .route_search import control_variables, search_routes

MAX_STEPS = 800


def _single_impossible(item, var_def):
    if not var_def:
        return True
    target = _int(item.get('value'), None)
    if target is None:
        return True
    op = item.get('op')
    lo, hi = var_def['min'], var_def['max']
    if op == '>' and hi is not None and target >= int(hi):
        return True
    if op == '>=' and hi is not None and target > int(hi):
        return True
    if op == '<' and lo is not None and target <= int(lo):
        return True
    if op == '<=' and lo is not None and target < int(lo):
        return True
    if op == '==' and ((lo is not None and target < int(lo)) or (hi is not None and target > int(hi))):
        return True
    if op == '!=' and lo is not None and hi is not None and lo == hi and target == int(lo):
        return True
    return False


def impossible_condition(cond, var_defs):
    """静态检查明显永假的条件（超出变量 min/max 或 == 超出范围）。

    AND：任一条件永假 → 整体永假；OR：所有条件都永假才算整体永假。
    """
    items = []
    if isinstance(cond, dict):
        raw = cond.get('items') if isinstance(cond.get('items'), list) else [cond]
        items = [i for i in raw if isinstance(i, dict) and i.get('variable')]
    if not items:
        return False
    flags = [_single_impossible(i, var_defs.get(i.get('variable'))) for i in items]
    if cond.get('mode') == 'or':
        return all(flags)
    return any(flags)


def load_graph(project_id, *, presentation=True):
    scenes = (Scene.query.filter_by(project_id=project_id)
              .order_by(Scene.order_num.asc(), Scene.scene_id.asc()).all())
    contents = (ScriptContent.query.filter_by(project_id=project_id)
                .order_by(ScriptContent.order_num.asc(), ScriptContent.content_id.asc()).all())
    by_scene = {}
    for c in contents:
        by_scene.setdefault(int(c.scene_id), []).append(c)

    position = {}
    for si, scene in enumerate(scenes):
        for ni, node in enumerate(by_scene.get(int(scene.scene_id), [])):
            position[int(node.content_id)] = (si, ni)

    branches = (BranchPath.query.filter_by(project_id=project_id)
                .order_by(BranchPath.path_id.asc()).all())
    branches_by_source = {}
    for b in branches:
        branches_by_source.setdefault(int(b.source_content_id), []).append(b)

    locks = {int(l.scene_id): l.conditions for l in SceneLock.query.filter_by(project_id=project_id).all()}
    variables = ProjectVariable.query.filter_by(project_id=project_id).all()
    var_defs = {v.name: {'initial': _int(v.initial_value, 0), 'min': v.min_value, 'max': v.max_value}
                for v in variables}
    var_names = {int(v.variable_id): v.name for v in variables}

    effects = {}
    effect_rows = (ContentEffect.query
                   .join(ScriptContent, ScriptContent.content_id == ContentEffect.content_id)
                   .filter(ScriptContent.project_id == project_id).all())
    for e in effect_rows:
        name = var_names.get(int(e.variable_id))
        if name:
            effects.setdefault(int(e.content_id), []).append((name, _int(e.delta, 0)))

    endings = (Ending.query.filter_by(project_id=project_id)
               .order_by(Ending.ending_id.asc()).all())
    endings_by_content = {}
    for e in endings:
        endings_by_content.setdefault(int(e.content_id), []).append(e)

    graph = {
        'nodes': {int(c.content_id): c for c in contents if int(c.content_id) in position},
        'scenes': scenes,
        'contents': contents,
        'by_scene': by_scene,
        'position': position,
        'branches_by_source': branches_by_source,
        'locks': locks,
        'var_defs': var_defs,
        'effects': effects,
        'endings': endings,
        'endings_by_content': endings_by_content,
    }
    if not presentation:
        return graph

    characters = {int(c.character_id): (c.name or '') for c in
                  Character.query.filter_by(project_id=project_id).all()}

    avatars = {}
    if characters:
        for a in CharacterAvatar.query.filter(
                CharacterAvatar.character_id.in_(list(characters.keys()))).all():
            avatars[int(a.avatar_id)] = {
                'image_url': a.image_url or '',
                'avatar_type': a.avatar_type or '',
                'character_id': int(a.character_id),
            }

    directives = {}
    for d in (ContentDirective.query.filter_by(project_id=project_id)
              .order_by(ContentDirective.order_num.asc(), ContentDirective.directive_id.asc()).all()):
        directives.setdefault(int(d.content_id), []).append({
            'directive_id': int(d.directive_id),
            'directive_type': d.directive_type,
            'payload': d.payload or {},
        })

    graph.update(characters=characters, avatars=avatars, directives=directives)
    return graph


def _build_edges(graph):
    edges = {}
    for c in graph['contents']:
        cid = int(c.content_id)
        outs = [int(b.target_content_id) for b in graph['branches_by_source'].get(cid, [])]
        target = graph['position'].get(cid)
        if target and (c.content_type != '选择' or not outs):
            si, ni = target
            sid = int(graph['scenes'][si].scene_id)
            lst = graph['by_scene'].get(sid, [])
            if ni + 1 < len(lst):
                outs.append(int(lst[ni + 1].content_id))
            elif si + 1 < len(graph['scenes']):
                nxt = graph['by_scene'].get(int(graph['scenes'][si + 1].scene_id), [])
                if nxt:
                    outs.append(int(nxt[0].content_id))
        edges[cid] = outs
    return edges


def _reverse_distances(graph, starts):
    """从若干目标节点反向 BFS，得到每个节点到目标的近似最短步数。"""
    starts = {int(cid) for cid in starts if int(cid) in graph['position']}
    if not starts:
        return {}
    incoming = {}
    for src, targets in _build_edges(graph).items():
        for target in targets:
            incoming.setdefault(target, []).append(src)
    dist = {cid: 0 for cid in starts}
    queue = list(dist.keys())
    head = 0
    while head < len(queue):
        cur = queue[head]
        head += 1
        for src in incoming.get(cur, []):
            if src not in dist:
                dist[src] = dist[cur] + 1
                queue.append(src)
    return dist


def ending_distances(graph):
    """所有节点到最近结局的最短步数（忽略条件），用于速通读者选路。"""
    return _reverse_distances(graph, graph['endings_by_content'].keys())


def walk_route(graph, choice_picker=None, patience=0, max_steps=None,
               include_directives=False, global_visit=None, global_pick=None,
               default_first_choice=True, target_ending_id=None, fixed_picker=False):
    """按运行时规则走一条代表性路线。

    choice_picker(options, context) → 选中的选项；不传则按顺序选第一个。
    fixed_picker：选法只取决于当前位置和可用选项，再次进入相同状态不会改选。
    patience>0 时，连续 N 个节点没有选择就判定流失。
    target_ending_id：只导出经过实际条件与数值推演、能触发指定结局的路线。
    """
    values = {name: d['initial'] for name, d in graph['var_defs'].items()}
    cid = first_playable(graph, values)
    requested_ending = None
    route, choices, ignored_options = [], [], []
    ending = dropoff = None
    stop_reason = 'no_content'
    planned = None
    plan_length = 0
    if target_ending_id:
        target_ending_id = int(target_ending_id)
        requested_ending = next(
            (e for e in graph['endings'] if int(e.ending_id) == target_ending_id), None)
        search = search_routes(graph, target_ending_id)
        if target_ending_id not in search.endings:
            stop_reason = 'search_capped' if search.capped else 'unreachable'
            cid = None
        else:
            plan_length, selected = search.route(search.endings[target_ending_id])
            planned = iter(selected)

    if max_steps is None:
        max_steps = max(MAX_STEPS, len(graph['contents']) + 50, plan_length)

    stagnant = 0
    # 默认主线的选法固定。全收集读者可能再次到访时改选，只能在两次选择之间检查重复。
    deterministic = choice_picker is None or fixed_picker
    tracked = sorted(control_variables(graph)) if planned is None else []
    seen = set()
    while cid is not None and len(route) < max_steps:
        if planned is None:
            signature = (cid, stagnant if patience else 0, tuple(values.get(name) for name in tracked))
            if signature in seen:
                stop_reason = 'cycle'
                break
            seen.add(signature)
        node = graph['nodes'][cid]
        scene = graph['scenes'][graph['position'][cid][0]]
        sid = int(scene.scene_id)
        if global_visit is not None:
            global_visit.add(cid)

        item = {
            'content_id': cid,
            'scene_id': sid,
            'scene_title': scene.title,
            'content_type': node.content_type,
            'text': node.content_text,
            'emotion': getattr(node, 'emotion', None),
            'character_id': int(node.character_id) if node.character_id else None,
            'character_name': graph['characters'].get(int(node.character_id), '') if node.character_id else '',
            'avatar_id': int(node.avatar_id) if node.avatar_id else None,
            'avatar_url': (graph.get('avatars', {}).get(int(node.avatar_id), {}) or {}).get('image_url', '') if node.avatar_id else '',
            'avatar_type': (graph.get('avatars', {}).get(int(node.avatar_id), {}) or {}).get('avatar_type', '') if node.avatar_id else '',
            'scene_music': scene.music_url or '',
            'scene_background': scene.background_url or '',
        }
        if include_directives:
            item['directives'] = graph['directives'].get(cid, [])
        route.append(item)

        step = play_step(graph, cid, values)
        values = step.values
        if step.ending:
            ending = {'ending_id': int(step.ending.ending_id), 'title': step.ending.title,
                      'content_id': cid}
            stop_reason = 'ending'
            break
        if not step.exits:
            stop_reason = 'dead_end'
            break

        if step.exits[0][1] is not None:
            options = [{
                'path_id': int(edge.path_id),
                'choice_text': edge.choice_text or '',
                'target_content_id': target,
                'target_scene_id': int(graph['nodes'][target].scene_id),
                'conditions': condition_text(edge.conditions),
            } for target, edge in step.exits]
            chosen = None
            if planned is not None:
                chosen = next(planned, None)
            elif choice_picker:
                chosen = choice_picker(options, {'values': dict(values), 'node': item, 'graph': graph})
            if chosen is None and default_first_choice and planned is None:
                chosen = options[0]
            if chosen is None:
                stop_reason = 'choice_none'
                break
            chosen_id = int(chosen['path_id'] if isinstance(chosen, dict) else chosen.path_id)
            destination = next((target for target, edge in step.exits if int(edge.path_id) == chosen_id), None)
            if destination is None:
                stop_reason = 'choice_none'
                break
            item['chosen_path_id'] = chosen_id
            item['chosen_text'] = next(o['choice_text'] for o in options if o['path_id'] == chosen_id)
            if global_pick is not None:
                for opt in options:
                    global_pick.setdefault(opt['path_id'], 0)
                global_pick[chosen_id] = global_pick.get(chosen_id, 0) + 1
            if not deterministic:
                seen.clear()
            for opt in options:
                if opt['path_id'] != chosen_id:
                    ignored_options.append(dict(opt, from_content_id=cid,
                                                    from_scene_title=item['scene_title']))
            choices.append({
                'content_id': cid,
                'scene_id': sid,
                'scene_title': item['scene_title'],
                'text': _snippet(node.content_text, 50),
                'options': options,
                'chosen_path_id': chosen_id,
            })
            cid = destination
            stagnant = 0
            continue

        cid = step.exits[0][0]
        stagnant += 1
        if patience and stagnant >= patience:
            dropoff = dict(item)
            stop_reason = 'dropoff'
            break

    if len(route) >= max_steps and stop_reason == 'no_content':
        stop_reason = 'max_steps'

    chars = sum(len(str(n.get('text') or '')) for n in route)
    return {
        'route': route,
        'choices': choices,
        'ignored_options': ignored_options,
        'ending': ending,
        'requested_ending': ({
            'ending_id': int(requested_ending.ending_id),
            'title': requested_ending.title,
        } if requested_ending else None),
        'stop_reason': stop_reason,
        'dropoff': dropoff,
        'characters': graph.get('characters', {}),
        'avatars': graph.get('avatars', {}),
        'stats': {
            'node_count': len(route),
            'dialogue_count': sum(1 for n in route if n['content_type'] == '对话'),
            'narration_count': sum(1 for n in route if n['content_type'] == '描述'),
            'choice_count': len(choices),
            'char_count': chars,
            'est_minutes': round(chars / 300, 1) if chars else 0,
        },
    }
