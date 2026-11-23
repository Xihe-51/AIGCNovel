# -*- coding: utf-8 -*-
"""分支条件与导出文案的纯逻辑测试。

`story_path.eval_condition` 是播放器、合成读者、多形态导出共用的判定内核；
`story_export.detect_emotion` / `_line_text` 决定导出的旁白标记与配音提示。
两处都无数据库依赖，这里直接用普通 dict 驱动。
"""
import unittest

from app.project.story_export import _file_name, _line_text, detect_emotion
from app.project.story_path import (_clamp, condition_text, ending_hit,
                                    eval_condition, impossible_condition)

VAR_DEFS = {
    '好感': {'initial': 0, 'min': 0, 'max': 10},
    '理智': {'initial': 5, 'min': 0, 'max': 10},
    '锁': {'initial': 1, 'min': 1, 'max': 1},
}


def _cond(variable, op, value):
    return {'variable': variable, 'op': op, 'value': value}


class EvalConditionTest(unittest.TestCase):

    def test_missing_condition_always_passes(self):
        self.assertTrue(eval_condition(None, {}, VAR_DEFS))
        self.assertTrue(eval_condition('', {}, VAR_DEFS))
        self.assertTrue(eval_condition({'items': []}, {}, VAR_DEFS))
        self.assertTrue(eval_condition({'items': [{'op': '>'}]}, {}, VAR_DEFS))
        # 完全空的 dict 没有 variable，按「条件不成立」处理
        self.assertFalse(eval_condition({}, {}, VAR_DEFS))

    def test_single_operator_matrix(self):
        values = {'好感': 5}
        self.assertTrue(eval_condition(_cond('好感', '>', 3), values, VAR_DEFS))
        self.assertFalse(eval_condition(_cond('好感', '>', 5), values, VAR_DEFS))
        self.assertTrue(eval_condition(_cond('好感', '>=', 5), values, VAR_DEFS))
        self.assertTrue(eval_condition(_cond('好感', '<', 6), values, VAR_DEFS))
        self.assertTrue(eval_condition(_cond('好感', '<=', 5), values, VAR_DEFS))
        self.assertTrue(eval_condition(_cond('好感', '==', 5), values, VAR_DEFS))
        self.assertTrue(eval_condition(_cond('好感', '!=', 4), values, VAR_DEFS))

    def test_missing_value_falls_back_to_initial(self):
        # 未出现的变量按 initial 参与判定，而不是当作 0
        self.assertTrue(eval_condition(_cond('理智', '==', 5), {}, VAR_DEFS))
        self.assertFalse(eval_condition(_cond('理智', '==', 0), {}, VAR_DEFS))

    def test_unknown_variable_or_operator_is_false(self):
        self.assertFalse(eval_condition(_cond('不存在', '>', 0), {}, VAR_DEFS))
        self.assertFalse(eval_condition(_cond('好感', '≈', 1), {}, VAR_DEFS))
        self.assertFalse(eval_condition(_cond('好感', '>', 'abc'), {}, VAR_DEFS))
        self.assertFalse(eval_condition({'variable': '好感'}, {}, VAR_DEFS))

    def test_items_default_to_and(self):
        cond = {'items': [_cond('好感', '>=', 3), _cond('理智', '<=', 6)]}
        self.assertTrue(eval_condition(cond, {'好感': 3, '理智': 6}, VAR_DEFS))
        self.assertFalse(eval_condition(cond, {'好感': 3, '理智': 7}, VAR_DEFS))

    def test_items_or_mode(self):
        cond = {'mode': 'or', 'items': [_cond('好感', '>=', 9), _cond('理智', '<=', 1)]}
        self.assertTrue(eval_condition(cond, {'好感': 0, '理智': 1}, VAR_DEFS))
        self.assertFalse(eval_condition(cond, {'好感': 0, '理智': 9}, VAR_DEFS))


class ConditionTextTest(unittest.TestCase):

    def test_single_condition(self):
        self.assertEqual(condition_text(_cond('好感', '>', 3)), '好感 > 3')

    def test_operator_labels_are_localized(self):
        self.assertEqual(condition_text(_cond('好感', '>=', 3)), '好感 ≥ 3')
        self.assertEqual(condition_text(_cond('好感', '<>', 3)), '好感 <> 3')

    def test_items_joined_by_mode(self):
        cond = {'items': [_cond('好感', '>', 1), _cond('理智', '<', 8)]}
        self.assertEqual(condition_text(cond), '好感 > 1 且 理智 < 8')
        cond['mode'] = 'or'
        self.assertEqual(condition_text(cond), '好感 > 1 或 理智 < 8')

    def test_invalid_input_renders_empty(self):
        self.assertEqual(condition_text(None), '')
        self.assertEqual(condition_text('不是条件'), '')
        self.assertEqual(condition_text({'items': [{'op': '>'}]}), '')


class EndingHitTest(unittest.TestCase):

    class _Ending(object):
        def __init__(self, conditions):
            self.conditions = conditions

    def test_no_conditions_means_always_hit(self):
        self.assertTrue(ending_hit(self._Ending(None), {}, VAR_DEFS))
        self.assertTrue(ending_hit(self._Ending([]), {}, VAR_DEFS))

    def test_all_conditions_must_hold(self):
        ending = self._Ending([_cond('好感', '>=', 5), _cond('理智', '<=', 5)])
        self.assertTrue(ending_hit(ending, {'好感': 5, '理智': 5}, VAR_DEFS))
        self.assertFalse(ending_hit(ending, {'好感': 5, '理智': 6}, VAR_DEFS))


class ImpossibleConditionTest(unittest.TestCase):

    def test_out_of_range_is_impossible(self):
        self.assertTrue(impossible_condition(_cond('好感', '>', 10), VAR_DEFS))
        self.assertTrue(impossible_condition(_cond('好感', '>=', 11), VAR_DEFS))
        self.assertTrue(impossible_condition(_cond('好感', '<', 0), VAR_DEFS))
        self.assertTrue(impossible_condition(_cond('好感', '<=', -1), VAR_DEFS))
        self.assertTrue(impossible_condition(_cond('好感', '==', 15), VAR_DEFS))

    def test_boundary_values_stay_possible(self):
        self.assertFalse(impossible_condition(_cond('好感', '>', 9), VAR_DEFS))
        self.assertFalse(impossible_condition(_cond('好感', '>=', 10), VAR_DEFS))
        self.assertFalse(impossible_condition(_cond('好感', '<', 1), VAR_DEFS))
        self.assertFalse(impossible_condition(_cond('好感', '<=', 0), VAR_DEFS))

    def test_never_true_not_equal_on_locked_variable(self):
        # min == max == 1，此时`!= 1`永假
        self.assertTrue(impossible_condition(_cond('锁', '!=', 1), VAR_DEFS))
        self.assertFalse(impossible_condition(_cond('锁', '==', 1), VAR_DEFS))

    def test_unknown_variable_counts_as_impossible(self):
        self.assertTrue(impossible_condition(_cond('不存在', '>', 0), VAR_DEFS))

    def test_mode_aggregation(self):
        bad = _cond('好感', '>', 99)
        good = _cond('好感', '>', 1)
        self.assertTrue(impossible_condition({'items': [bad, good]}, VAR_DEFS))
        self.assertFalse(impossible_condition({'mode': 'or', 'items': [bad, good]}, VAR_DEFS))
        self.assertTrue(impossible_condition({'mode': 'or', 'items': [bad]}, VAR_DEFS))

    def test_empty_condition_is_not_impossible(self):
        self.assertFalse(impossible_condition(None, VAR_DEFS))
        self.assertFalse(impossible_condition({'items': []}, VAR_DEFS))


class ClampTest(unittest.TestCase):

    def test_clamp_respects_bounds(self):
        self.assertEqual(_clamp(VAR_DEFS['好感'], 99), 10)
        self.assertEqual(_clamp(VAR_DEFS['好感'], -5), 0)
        self.assertEqual(_clamp(VAR_DEFS['好感'], 7), 7)

    def test_unbounded_and_invalid_input(self):
        var_def = {'initial': 3, 'min': None, 'max': None}
        self.assertEqual(_clamp(var_def, 999), 999)
        self.assertEqual(_clamp(var_def, '不是数字'), 3)


class ExportTextTest(unittest.TestCase):

    def test_emotion_detection_priority(self):
        self.assertEqual(detect_emotion('他哭了出来！'), '哭腔')
        self.assertEqual(detect_emotion('别过来！'), '激动')
        self.assertEqual(detect_emotion('我……不知道'), '犹豫')
        self.assertEqual(detect_emotion('真的吗？'), '犹豫')
        self.assertEqual(detect_emotion('他低声说'), '低沉')
        self.assertEqual(detect_emotion('她轻轻回应了一句'), '低沉')
        self.assertEqual(detect_emotion('他叹息着坐下'), '低沉')
        self.assertEqual(detect_emotion('今天下雨了。'), '平静')
        self.assertEqual(detect_emotion(None), '平静')

    def test_line_text_strips_repeated_speaker_prefix(self):
        self.assertEqual(_line_text('李暮尘', '李暮尘：你相信我吗？'), '你相信我吗？')
        self.assertEqual(_line_text('李暮尘', '李暮尘: 你相信我吗？'), '你相信我吗？')
        self.assertEqual(_line_text('李暮尘', '  你相信我吗？  '), '你相信我吗？')
        self.assertEqual(_line_text('', '旁白：雨夜。'), '旁白：雨夜。')
        self.assertEqual(_line_text('李暮尘', None), '')

    def test_file_name_falls_back(self):
        self.assertEqual(_file_name('a/b/c.png'), 'c.png')
        self.assertEqual(_file_name('a\\b\\c.png'), 'c.png')
        self.assertEqual(_file_name(''), '未命名')
        self.assertEqual(_file_name(None), '未命名')


if __name__ == '__main__':
    unittest.main()
