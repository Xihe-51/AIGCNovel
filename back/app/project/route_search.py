"""按「节点 + 影响走向的变量值」广度优先推演，保留一条到达每个状态的最短来路。"""
from collections import deque
from dataclasses import dataclass, field

from .story_runtime import Observations, first_playable, play_step

MAX_STATES = 3000
MAX_TRANSITIONS = 24000
MAX_PATHS = 1_000_000_000


def control_variables(graph):
    """纯展示分数的持续增长不会改变任何走向，不应阻止相同状态合流。"""
    names = set()

    def collect(cond):
        if isinstance(cond, list):
            for part in cond:
                collect(part)
        elif isinstance(cond, dict):
            if isinstance(cond.get('items'), list):
                collect(cond['items'])
            elif isinstance(cond.get('variable'), str):
                names.add(cond['variable'])

    for node in graph['contents']:
        collect(node.branch_condition)
    for branches in graph['branches_by_source'].values():
        for edge in branches:
            collect(edge.conditions)
    for lock in graph['locks'].values():
        collect(lock)
    for ending in graph['endings']:
        collect(ending.conditions)
    return names


@dataclass
class Search:
    observed: Observations = field(default_factory=Observations)
    # 用整数下标指向状态，不复制从起点到这里的整条路径。
    contents: list = field(default_factory=list)
    parents: list = field(default_factory=list)
    outgoing: list = field(default_factory=list)
    endings: dict = field(default_factory=dict)
    dead: dict = field(default_factory=dict)
    capped: bool = False

    def route(self, state):
        """回溯实际走过的节点与选项。节点可重复出现，选项不能按节点编号去重。"""
        choices = []
        length = 0
        while state is not None:
            length += 1
            state, edge = self.parents[state]
            if edge is not None:
                choices.append(edge)
        choices.reverse()
        return length, choices


def search_routes(graph, target_ending_id=None, state_limit=None):
    result = Search()
    start = first_playable(graph, {}, result.observed)
    if start is None:
        return result

    # 线性长篇至少能走完整条主线。值只记录偏离初始值的条件变量。
    tracked = control_variables(graph)
    limit = state_limit or max(MAX_STATES, len(graph['contents']) + 100)
    transitions = max(MAX_TRANSITIONS, len(graph['contents']) * 4)
    seen = {}
    queue = deque()

    def visit(cid, values, parent, edge):
        key = cid, frozenset(values.items())
        if key in seen:
            return seen[key]
        if len(seen) >= limit:
            result.capped = True
            return None
        index = len(seen)
        seen[key] = index
        result.contents.append(cid)
        result.parents.append((parent, edge))
        result.outgoing.append([])
        queue.append((index, values))
        return index

    visit(start, {}, None, None)
    while queue:
        state, values = queue.popleft()
        cid = result.contents[state]
        step = play_step(graph, cid, values, result.observed, tracked)
        if step.ending:
            ending_id = int(step.ending.ending_id)
            result.endings.setdefault(ending_id, state)
            if target_ending_id == ending_id:
                break
        elif step.reason:
            result.dead.setdefault((cid, step.reason), state)
        for target, edge in step.exits:
            if transitions <= 0:
                result.capped = True
                return result
            transitions -= 1
            dest = visit(target, step.values, state, edge)
            if dest is not None:
                result.outgoing[state].append(dest)
    return result


def _finish_order(outgoing):
    """迭代后序遍历，千级节点不依赖 Python 递归栈。"""
    seen = set()
    order = []
    for root in range(len(outgoing)):
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(outgoing[root]))]
        while stack:
            state, edges = stack[-1]
            child = next(edges, None)
            if child is None:
                order.append(state)
                stack.pop()
            elif child not in seen:
                seen.add(child)
                stack.append((child, iter(outgoing[child])))
    return order


@dataclass
class Loop:
    closed: bool
    cycle: list
    start: int


def analyze_routes(result):
    """用强连通分量区分可退出的回路和无出口循环；无环时按拓扑顺序累计路径。"""
    if result.capped:
        # 边没有遍历完，不能把已知的局部回路认定为没有出口。
        return [], -1, False
    outgoing = result.outgoing
    order = _finish_order(outgoing)
    reverse = [[] for _ in outgoing]
    for source, targets in enumerate(outgoing):
        for target in targets:
            reverse[target].append(source)

    explored = set()
    loops = {}
    for root in reversed(order):
        if root in explored:
            continue
        group = {root}
        explored.add(root)
        stack = [root]
        while stack:
            for previous in reverse[stack.pop()]:
                if previous not in explored:
                    explored.add(previous)
                    group.add(previous)
                    stack.append(previous)
        if len(group) == 1 and root not in outgoing[root]:
            continue
        closed = all(v in group for u in group for v in outgoing[u])
        # 不同数值可能进入同一段迷宫。合并相同走向的重复报告，保留有无出口的区别。
        links = frozenset((result.contents[u], result.contents[v])
                          for u in group for v in outgoing[u] if v in group)
        key = closed, links
        # 给作者一段真实的闭合走法，并保留能复现这次入场的最短来路。
        cursor = min(group)
        positions, sample = {}, []
        while cursor not in positions:
            positions[cursor] = len(sample)
            sample.append(cursor)
            cursor = next(v for v in outgoing[cursor] if v in group)
        states = sample[positions[cursor]:]
        start = min(states)
        if key in loops and loops[key].start <= start:
            continue
        pivot = states.index(start)
        cycle = [result.contents[s] for s in states[pivot:] + states[:pivot] + [start]]
        loops[key] = Loop(closed, cycle, start)

    if loops or not order:
        return list(loops.values()), -1 if loops else 0, False
    paths = [0] * len(order)
    for state in order:
        # 合流只计算一次后缀，但每个入口都保留自己的路线数。
        paths[state] = min(MAX_PATHS + 1, sum(paths[n] for n in outgoing[state])) if outgoing[state] else 1
    return [], min(paths[0], MAX_PATHS), paths[0] > MAX_PATHS
