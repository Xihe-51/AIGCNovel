# -*- coding: utf-8 -*-
"""剧情图校验的纯函数测试。

`story_graph.py` 是「剧情链校验」的核心：把 script_contents 当状态节点、
branch_paths 当转移边，检查死循环、孤儿节点、死端、分支完整性。
它不依赖 Flask / SQLAlchemy，所以这里全部用普通 dict 驱动，毫秒级完成。
"""
import unittest

from app.project.story_graph import (TYPE_CHOICE, TYPE_DIALOGUE, build_graph,
                                     count_paths, validate_story_graph)


def _node(cid, order, scene_order=1, content_type=TYPE_DIALOGUE, title=None):
    return {
        'content_id': cid,
        'order_num': order,
        'scene_order': scene_order,
        'content_type': content_type,
        'title': title or f'节点{cid}',
    }


def _edge(source, target, path_id=None, choice_text='选项'):
    return {
        'path_id': path_id or f'{source}-{target}',
        'source_content_id': source,
        'target_content_id': target,
        'choice_text': choice_text,
        'conditions': None,
    }


def _codes(result, key='errors'):
    return [item['code'] for item in result[key]]


class LinearStoryTest(unittest.TestCase):
    """顺序边：branch_paths 只记玩家选择，线性播放靠 auto_sequence 补边。"""

    def test_linear_story_is_ok(self):
        nodes = [_node(1, 1), _node(2, 2), _node(3, 3)]
        result = validate_story_graph(nodes, [])

        self.assertTrue(result['ok'])
        self.assertEqual(result['graph']['synthetic_edges'], 2)
        self.assertEqual(result['graph']['explicit_edges'], 0)
        self.assertEqual(result['start_nodes'], [1])
        self.assertEqual(result['terminal_nodes'], [3])
        self.assertEqual(result['orphans'], [])
        self.assertEqual(result['cycles'], [])
        self.assertEqual(result['summary']['path_count'], 1)
        self.assertEqual(result['summary']['coverage'], 1.0)

    def test_linear_without_auto_sequence_reports_multi_start(self):
        nodes = [_node(1, 1), _node(2, 2), _node(3, 3)]
        result = validate_story_graph(nodes, [], auto_sequence=False)

        self.assertEqual(result['graph']['synthetic_edges'], 0)
        self.assertEqual(result['summary']['start'], 3)
        self.assertIn('MULTI_START', _codes(result, 'warnings'))
        # 没有边也就没有任何可达结局之外的收束，主入口仍是第一个节点
        self.assertEqual(result['primary_start'], 1)


class CycleTest(unittest.TestCase):

    def test_cycle_detected_and_path_count_disabled(self):
        nodes = [_node(1, 1), _node(2, 2)]
        edges = [_edge(1, 2), _edge(2, 1)]
        result = validate_story_graph(nodes, edges)

        self.assertFalse(result['ok'])
        self.assertIn('CYCLE', _codes(result))
        self.assertIn('NO_START', _codes(result))
        self.assertEqual(len(result['cycles']), 1)
        # 有环时路径数不可数，统一返回 -1
        self.assertEqual(result['summary']['path_count'], -1)

    def test_count_paths_returns_minus_one_on_cycle(self):
        nodes = [_node(1, 1), _node(2, 2)]
        _, adj, _, _, _ = build_graph(nodes, [_edge(1, 2), _edge(2, 1)])
        self.assertEqual(count_paths([1], adj, {1, 2}), -1)


class ChoiceIntegrityTest(unittest.TestCase):

    def test_choice_without_branch_is_error_not_dead_end(self):
        """顺序边会给选择节点补出口，掩盖「死端」，必须按显式边单独判。"""
        nodes = [_node(1, 1), _node(2, 2, content_type=TYPE_CHOICE), _node(3, 3)]
        result = validate_story_graph(nodes, [])

        self.assertIn('CHOICE_WITHOUT_BRANCH', _codes(result))
        self.assertNotIn('DEAD_END_CHOICE', _codes(result))
        self.assertFalse(result['ok'])

    def test_choice_without_branch_and_auto_sequence_off_is_dead_end(self):
        nodes = [_node(1, 1), _node(2, 2, content_type=TYPE_CHOICE)]
        result = validate_story_graph(nodes, [], auto_sequence=False)

        self.assertIn('CHOICE_WITHOUT_BRANCH', _codes(result))
        self.assertIn('DEAD_END_CHOICE', _codes(result))
        self.assertEqual(result['dead_ends'], [2])

    def test_single_choice_is_warning_only(self):
        nodes = [_node(1, 1, content_type=TYPE_CHOICE), _node(2, 2)]
        result = validate_story_graph(nodes, [_edge(1, 2, choice_text='继续')])

        self.assertTrue(result['ok'])
        self.assertIn('SINGLE_CHOICE', _codes(result, 'warnings'))

    def test_implicit_branch_on_non_choice_node(self):
        nodes = [_node(1, 1), _node(2, 2), _node(3, 3)]
        result = validate_story_graph(nodes, [_edge(1, 2), _edge(1, 3)])

        self.assertIn('IMPLICIT_BRANCH', _codes(result, 'warnings'))
        self.assertEqual(result['summary']['path_count'], 2)


class DirtyEdgeTest(unittest.TestCase):

    def test_dangling_edge_reported_but_graph_ignores_it(self):
        nodes = [_node(1, 1), _node(2, 2)]
        result = validate_story_graph(nodes, [_edge(1, 99, path_id=7)])

        self.assertIn('DANGLING_EDGE', _codes(result))
        self.assertEqual(result['graph']['explicit_edges'], 1)
        # 注意：has_out 是拿**原始边**算的，所以即使边指向不存在的节点，
        # 源节点也不会被补上顺序边。这是当前实现的既有行为，改动前先确认影响面。
        self.assertEqual(result['graph']['synthetic_edges'], 0)

    def test_duplicate_edge_and_empty_choice_text(self):
        nodes = [_node(1, 1), _node(2, 2), _node(3, 3)]
        edges = [
            _edge(1, 2, path_id=1, choice_text=''),
            _edge(1, 2, path_id=2, choice_text='  '),
        ]
        result = validate_story_graph(nodes, edges)

        warnings = _codes(result, 'warnings')
        self.assertIn('DUPLICATE_EDGE', warnings)
        self.assertEqual(warnings.count('EMPTY_CHOICE_TEXT'), 2)


class ReachabilityTest(unittest.TestCase):

    def test_empty_graph(self):
        result = validate_story_graph([], [])

        self.assertFalse(result['ok'])
        self.assertEqual(_codes(result), ['EMPTY_GRAPH'])
        self.assertEqual(result['summary']['nodes'], 0)

    def test_orphan_node_reported(self):
        # 1 直接跳到 3，2 既没有入边也接不到 1 的顺序流 → 从主入口 1 不可达
        nodes = [_node(1, 1), _node(2, 2), _node(3, 3)]
        result = validate_story_graph(nodes, [_edge(1, 3)])

        self.assertEqual(result['orphans'], [2])
        self.assertIn('ORPHAN', _codes(result, 'warnings'))
        self.assertIn('MULTI_START', _codes(result, 'warnings'))
        self.assertEqual(result['start_nodes'], [1, 2])

    def test_diamond_graph_counts_two_paths(self):
        nodes = [_node(1, 1), _node(2, 2), _node(3, 3), _node(4, 4)]
        edges = [_edge(1, 2), _edge(1, 3), _edge(2, 4), _edge(3, 4)]
        result = validate_story_graph(nodes, edges)

        self.assertEqual(result['summary']['path_count'], 2)
        self.assertEqual(result['summary']['endings'], 1)
        self.assertEqual(result['graph']['synthetic_edges'], 0)
        self.assertEqual(result['orphans'], [])


if __name__ == '__main__':
    unittest.main()
