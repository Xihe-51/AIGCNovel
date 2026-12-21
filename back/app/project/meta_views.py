"""玩家跨周目元数据：只读写标记为 persist 的变量。"""
from types import SimpleNamespace

from flask import jsonify, request

from .published import playback_snapshot, progress_mode

from .. import db
from ..models import Project, ProjectMeta, ProjectVariable
from ..security import current_user_id
from . import project
from .permissions import resolve_project_role


def _clamp(variable, value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = int(variable.initial_value or 0)
    if variable.min_value is not None:
        number = max(int(variable.min_value), number)
    if variable.max_value is not None:
        number = min(int(variable.max_value), number)
    return number


def _persist_variables(project_id):
    _, snapshot = playback_snapshot(db.session.get(Project, project_id), current_user_id())
    if snapshot is not None:
        return [SimpleNamespace(**v) for v in snapshot.get('variables', []) if v['persist']]
    return (ProjectVariable.query
            .filter_by(project_id=project_id, persist=True)
            .order_by(ProjectVariable.variable_id.asc())
            .all())


def _guard_project(project_id):
    """项目可见性：项目成员（作者或协作者）都可读写自己的玩家变量；公开项目任意登录用户可读。"""
    row = db.session.get(Project, project_id)
    if not row or row.deleted_at is not None:
        return None, (jsonify({'success': False, 'message': '项目不存在'}), 404)
    uid = current_user_id()
    if resolve_project_role(row, uid) is None and not bool(row.is_public):
        return None, (jsonify({'success': False, 'message': '项目未公开'}), 403)
    return row, None


@project.route('/meta/<int:project_id>', methods=['GET'])
def get_project_meta(project_id):
    _, err = _guard_project(project_id)
    if err:
        return err

    uid = current_user_id()
    mode = progress_mode(project_id, uid)
    row = ProjectMeta.query.filter_by(project_id=project_id, user_id=uid, play_mode=mode).first()
    saved = (row.state_json or {}).get('variables', {}) if row else {}
    variables = {}
    for v in _persist_variables(project_id):
        variables[v.name] = _clamp(v, saved.get(v.name, v.initial_value))
    return jsonify({
        'success': True,
        'data': {
            'variables': variables,
            'updated_at': row.updated_at.isoformat() if row and row.updated_at else None,
        },
    })


@project.route('/meta/<int:project_id>', methods=['PUT'])
def save_project_meta(project_id):
    _, err = _guard_project(project_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    incoming = data.get('variables')
    if not isinstance(incoming, dict):
        return jsonify({'success': False, 'message': 'variables 必须是对象'}), 400

    variables = {}
    for v in _persist_variables(project_id):
        variables[v.name] = _clamp(v, incoming.get(v.name, v.initial_value))

    uid = current_user_id()
    mode = progress_mode(project_id, uid)
    row = ProjectMeta.query.filter_by(project_id=project_id, user_id=uid, play_mode=mode).first()
    if not row:
        row = ProjectMeta(project_id=project_id, user_id=uid, play_mode=mode, state_json={'variables': variables})
        db.session.add(row)
    else:
        row.state_json = {'variables': variables}
    db.session.commit()
    return jsonify({'success': True, 'data': {'variables': variables}})
