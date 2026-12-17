"""编辑器比较读取时的内容。基线独立于撤销记录，不依赖时间戳精度。"""
import hashlib
import json


class EditConflict(Exception):
    """调用方须回滚整次保存并提示作者保留本地改动。"""


LINE_FIELDS = ('content_type', 'content_text', 'character_id', 'avatar_id',
               'voice_url', 'emotion', 'branch_condition', 'order_num')
EDGE_FIELDS = ('path_id', 'source_content_id', 'target_content_id',
               'choice_text', 'image_url', 'conditions')


def _values(item, fields):
    if isinstance(item, dict):
        return tuple(item.get(k) for k in fields)
    return tuple(getattr(item, k) for k in fields)


def branch_revision(edges):
    """按稳定的分支编号比较整张图，忽略展示顺序、标题与独立保存的译文。"""
    rows = sorted(_values(e, EDGE_FIELDS) for e in edges)
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def check_choices(saved, base):
    if base is None:  # 旧客户端未发送读取基线
        return
    if not isinstance(base, list) or not all(isinstance(b, dict) for b in base):
        raise ValueError('选项基线格式错误')
    fields = ('path_id', 'target_content_id', 'choice_text', 'image_url', 'conditions')

    def choices(items):
        return {row[0]: row[1:] for row in (_values(item, fields) for item in items)}

    if choices(saved) != choices(base):
        raise EditConflict('选项已在剧情图或其他窗口修改，本次未覆盖。请保留改动并重新载入场景。')


def check_effects(saved, base):
    if base is None:
        return
    if not isinstance(base, list) or not all(isinstance(e, dict) for e in base):
        raise ValueError('数值基线格式错误')
    if {e.variable_id: e.delta for e in saved} != {e.get('variable_id'): e.get('delta') for e in base}:
        raise EditConflict('数值已在其他窗口修改，本次未覆盖。请保留本地改动并重新载入场景。')


def use_remote_line(current, base, proposed, label):
    """其他窗口只改了本地未编辑的台词时保留远端内容。双方改同一行则中止。"""
    if base is None:
        return False
    if not isinstance(base, dict):
        raise ValueError('台词基线格式错误')
    old = _values(base, LINE_FIELDS)
    remote = _values(current, LINE_FIELDS)
    if remote == old:
        return False
    if proposed is not None and _values(proposed, LINE_FIELDS) in (old, remote):
        return True
    raise EditConflict(f'{label}已在其他窗口修改，未覆盖服务器内容。请复制本地改动，刷新后核对。')
