"""草稿与发布快照共用一份剧情条件字段清单。"""
from sqlalchemy.orm import load_only

from .. import db, models as m


# 快照集合、模型、条件字段、定位字段、作者看到的名称
SOURCES = (
    ('achievements', m.Achievement, 'condition', 'achievement_id', '成就'),
    ('scene_locks', m.SceneLock, 'conditions', 'scene_id', '场景锁'),
    ('contents', m.ScriptContent, 'branch_condition', 'content_id', '台词'),
    ('branches', m.BranchPath, 'conditions', 'path_id', '分支'),
    ('endings', m.Ending, 'conditions', 'ending_id', '结局'),
)


class VariableReferenceError(ValueError):
    pass


def _conditions(value):
    """平铺结局条件列表与组合条件，不修改原始 JSON。"""
    if isinstance(value, list):
        for item in value:
            yield from _conditions(item)
    elif isinstance(value, dict):
        if isinstance(value.get('items'), list):
            yield from _conditions(value['items'])
        elif 'variable' in value:
            yield value


def _rewrite(value, old_name, new_name):
    if isinstance(value, list):
        return [item for raw in value if (item := _rewrite(raw, old_name, new_name)) is not None]
    if not isinstance(value, dict):
        return value
    if isinstance(value.get('items'), list):
        items = _rewrite(value['items'], old_name, new_name)
        return {**value, 'items': items} if items else None
    if value.get('variable') == old_name:
        return {**value, 'variable': new_name} if new_name else None
    return value


def _rows(pid, model, field, key, *, read_only=False):
    columns = [getattr(model, field), getattr(model, key)]
    if model is m.ScriptContent:
        columns.append(model.scene_id)
    if model in (m.Achievement, m.Ending):
        columns.append(model.title)
    query = model.query.filter_by(project_id=pid)
    if model is m.Achievement:
        query = query.filter_by(deleted_at=None)
    query = query.filter(getattr(model, field).isnot(None))
    if read_only:
        return (r._mapping for r in query.with_entities(*columns))
    return query.options(load_only(*columns))


def rewrite_variable(pid, old_name, new_name=None):
    """重命名或移除引用。成就不能静默改为无条件达成，先要求作者修改解锁规则。"""
    for _, model, field, key, _ in SOURCES:
        for row in _rows(pid, model, field, key):
            value = getattr(row, field)
            if not any(c['variable'] == old_name for c in _conditions(value)):
                continue
            if not new_name and model is m.Achievement:
                raise VariableReferenceError(f'成就「{row.title}」仍使用变量 {old_name}，请先修改或删除该成就')
            updated = _rewrite(value, old_name, new_name)
            if model is m.SceneLock and not updated:
                db.session.delete(row)
            else:
                setattr(row, field, updated)


def variable_issues(pid, snapshot=None):
    """体检只查条件列。发布时用即将冻结的快照再核对一次，覆盖全部发布入口。"""
    if snapshot is None:
        names = {v.name for v in m.ProjectVariable.query.filter_by(project_id=pid)
                 .with_entities(m.ProjectVariable.name)}
    else:
        names = {v['name'] for v in snapshot['variables']}
    issues = []
    for collection, model, field, key, label in SOURCES:
        rows = (snapshot.get(collection, []) if snapshot is not None
                else _rows(pid, model, field, key, read_only=True))
        for row in rows:
            missing = {str(item['variable']) for item in _conditions(row.get(field))} - names
            if not missing:
                continue
            detail = {key: row[key], 'variables': sorted(missing)}
            if model is m.ScriptContent:
                detail['scene_id'] = row['scene_id']
            where = f'{label}「{row["title"]}」' if row.get('title') else f'{label} #{row[key]}'
            issues.append({
                'level': 'error', 'code': 'UNKNOWN_VARIABLE', 'detail': detail,
                'message': f'{where} 引用了不存在的变量 {"、".join(sorted(missing))}，请修改条件或补回变量',
            })
    return issues
