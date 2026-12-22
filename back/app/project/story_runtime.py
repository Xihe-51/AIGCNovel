"""以播放器的一次推进为单位，统一分支检查、自动跳转失败回退、数值结算与结局顺序。"""
from dataclasses import dataclass, field


OP_LABELS = {'>': '>', '>=': '≥', '<': '<', '<=': '≤', '==': '=', '!=': '≠'}


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _snippet(text, size=40):
    t = (text or '').replace('\n', ' ').strip()
    return t[:size] + ('…' if len(t) > size else '')


def _clamp(var_def, value):
    n = _int(value, var_def['initial'])
    if var_def['min'] is not None:
        n = max(int(var_def['min']), n)
    if var_def['max'] is not None:
        n = min(int(var_def['max']), n)
    return n


def eval_condition(cond, values, var_defs):
    if not isinstance(cond, dict):
        return True
    items = cond.get('items')
    if isinstance(items, list):
        items = [i for i in items if isinstance(i, dict) and i.get('variable')]
        if not items:
            return True
        if cond.get('mode') == 'or':
            return any(_eval_single(i, values, var_defs) for i in items)
        return all(_eval_single(i, values, var_defs) for i in items)
    return _eval_single(cond, values, var_defs)


def _eval_single(cond, values, var_defs):
    if not isinstance(cond, dict):
        return True
    name = cond.get('variable')
    if not name or name not in var_defs:
        return False
    current = _int(values.get(name, var_defs[name]['initial']), var_defs[name]['initial'])
    target = _int(cond.get('value'), None)
    if target is None:
        return False
    op = cond.get('op')
    return {
        '>': current > target,
        '>=': current >= target,
        '<': current < target,
        '<=': current <= target,
        '==': current == target,
        '!=': current != target,
    }.get(op, False)


def condition_text(cond):
    if not isinstance(cond, dict):
        return ''
    items = cond.get('items') if isinstance(cond.get('items'), list) else [cond]
    parts = []
    for item in items:
        if not isinstance(item, dict) or not item.get('variable'):
            continue
        parts.append(f"{item['variable']} {OP_LABELS.get(item.get('op'), item.get('op'))} {item.get('value')}")
    return (' 或 ' if cond.get('mode') == 'or' else ' 且 ').join(parts)


def ending_hit(ending, values, var_defs):
    conds = ending.conditions or []
    if not isinstance(conds, list):
        return True
    return all(eval_condition(c, values, var_defs) for c in conds if isinstance(c, dict))


@dataclass
class Observations:
    """跨路线累计观察到的限制。某次被挡住不代表所有路线都进不去。"""
    locked: set = field(default_factory=set)
    unlocked: set = field(default_factory=set)
    skipped: set = field(default_factory=set)
    blocked_choices: dict = field(default_factory=dict)
    usable_choices: set = field(default_factory=set)
    fallback_jumps: dict = field(default_factory=dict)


@dataclass
class Step:
    values: dict
    # (目标节点编号, 选项分支)。自动跳转和顺序推进没有玩家选择。
    exits: list = field(default_factory=list)
    ending: object = None
    reason: str = ''


def _scene_open(graph, sid, values, observations):
    ok = eval_condition(graph['locks'].get(sid), values, graph['var_defs'])
    if observations is not None:
        (observations.unlocked if ok else observations.locked).add(sid)
    return ok


def first_playable(graph, values, observations=None, after=None):
    """从开局或当前台词之后顺序播放。留在原场景时不重复检查入场锁。"""
    if after is None:
        si, start = 0, 0
    else:
        si, ni = graph['position'][after]
        start = ni + 1
    for index in range(si, len(graph['scenes'])):
        sid = int(graph['scenes'][index].scene_id)
        if (after is None or index != si) and not _scene_open(graph, sid, values, observations):
            continue
        rows = graph['by_scene'].get(sid, [])
        for i in range(start if index == si else 0, len(rows)):
            node = rows[i]
            if eval_condition(node.branch_condition, values, graph['var_defs']):
                return int(node.content_id)
            if observations is not None:
                observations.skipped.add(int(node.content_id))
    return None


def _target_block(graph, branch, values, observations):
    """点选和显式跳转只能落到目标本身，不能从锁住的节点顺延到下一句。"""
    target = graph['nodes'].get(int(branch.target_content_id))
    if target is None:
        return '跳转目标不存在'
    sid = int(target.scene_id)
    if not _scene_open(graph, sid, values, observations):
        return '目标场景要求 ' + condition_text(graph['locks'][sid])
    if not eval_condition(target.branch_condition, values, graph['var_defs']):
        if observations is not None:
            observations.skipped.add(int(target.content_id))
        return '目标台词要求 ' + condition_text(target.branch_condition)
    return ''


def play_step(graph, cid, before, observations=None, tracked=None):
    """返回当前节点结算后的可走边。未改变变量时与来路共用只读值。"""
    node = graph['nodes'][cid]
    definitions = graph['var_defs']
    values = before
    for name, delta in graph['effects'].get(cid, []):
        if tracked is not None and name not in tracked:
            continue
        if values is before:
            values = dict(before)
        definition = definitions[name]
        updated = _clamp(definition, values.get(name, definition['initial']) + delta)
        if tracked is not None and updated == definition['initial']:
            values.pop(name, None)
        else:
            values[name] = updated

    for ending in graph['endings_by_content'].get(cid, []):
        if ending_hit(ending, values, definitions):
            # 同一节点多个条件都满足时，和播放器一样只触发顺序最前的结局。
            return Step(values, ending=ending)

    outs = graph['branches_by_source'].get(cid, [])
    if node.content_type == '选择' and outs:
        usable = []
        for edge in outs:
            if not eval_condition(edge.conditions, values, definitions):
                reason = '选项要求 ' + condition_text(edge.conditions)
            else:
                reason = _target_block(graph, edge, values, observations)
            if not reason:
                usable.append((int(edge.target_content_id), edge))
            if observations is not None:
                if reason:
                    observations.blocked_choices.setdefault(int(edge.path_id), (edge, reason))
                else:
                    observations.usable_choices.add(int(edge.path_id))
        return Step(values, usable, reason='' if usable else '此处所有选项均不可选')

    for edge in outs:
        if (edge.choice_text or '').strip() or not eval_condition(edge.conditions, values, definitions):
            continue
        reason = _target_block(graph, edge, values, observations)
        if not reason:
            return Step(values, [(int(edge.target_content_id), None)])
        if observations is not None:
            observations.fallback_jumps.setdefault(int(edge.path_id), (edge, reason))
        # 播放器只尝试首条条件成立的自动边。跳转失败时从源节点继续顺序播放。
        break

    target = first_playable(graph, values, observations, after=cid)
    if target is None:
        return Step(values, reason='剧情结束但没有触发任何结局')
    return Step(values, [(target, None)])
