# -*- coding: utf-8 -*-
"""项目协作者管理：邀请、改角色、移出。

角色语义见 ``app.project.permissions``：

    owner  —— 项目作者（隐式，不出现在成员表；也不能被邀请或移除）
    editor —— 可编辑内容
    viewer —— 只读

权限约定：
- 任何成员（含 viewer）都能查看成员列表；
- 只有 owner 能邀请 / 改角色 / 移出。
"""
from flask import jsonify, request
from sqlalchemy.exc import IntegrityError

from .. import db
from ..models import Project, ProjectMember, User
from ..security import current_user_id
from . import project
from .permissions import (INVITABLE_ROLES, ROLE_OWNER, ROLE_VIEWER, load_project,
                          normalize_role)


def _member_to_dict(member, user):
    return {
        'member_id': member.member_id,
        'user_id': member.user_id,
        'username': user.username if user else None,
        'email': user.email if user else None,
        'role': member.role,
        'is_owner': False,
        'created_at': member.created_at.isoformat() if member.created_at else None,
    }


def _owner_to_dict(owner):
    return {
        'member_id': None,
        'user_id': owner.user_id,
        'username': owner.username,
        'email': owner.email,
        'role': ROLE_OWNER,
        'is_owner': True,
        'created_at': None,
    }


def _find_user(data):
    """用户名不是唯一键，多个定位条件必须指向同一账户。"""
    conditions = []
    raw_id = data.get('user_id')
    if raw_id is not None:
        if not str(raw_id).isascii() or not str(raw_id).isdigit() or len(str(raw_id)) > 19:
            raise ValueError('用户 ID 无效')
        if not 0 < int(raw_id) < 2**63:
            raise ValueError('用户 ID 无效')
        conditions.append(User.user_id == int(raw_id))
    if any(key in data and not isinstance(data[key], str) for key in ('email', 'username')):
        raise ValueError('请填写有效的邮箱或用户名')
    email = str(data.get('email') or '').strip()
    username = str(data.get('username') or '').strip()
    if email:
        conditions.append(User.email == email)
    if username:
        conditions.append(User.username == username)
    if not conditions:
        raise ValueError('请填写邮箱、用户名或用户 ID')
    rows = User.query.filter(*conditions).limit(2).all()
    if len(rows) > 1:
        raise ValueError('有多个同名用户，请使用注册邮箱或用户 ID')
    return rows[0] if rows else None


def _member_for_update(project_id, user_id):
    return (ProjectMember.query.filter_by(project_id=project_id, user_id=user_id)
            .populate_existing().with_for_update().first())


def _member_changed(member, data):
    """新客户端携带读取时的成员记录和角色，防止旧窗口误改或移出重新加入的成员。"""
    return (('expected_role' in data and data['expected_role'] != member.role)
            or ('expected_member_id' in data
                and str(data['expected_member_id']) != str(member.member_id)))


def _conflict(message='成员权限已更改，请检查最新列表后重试'):
    db.session.rollback()
    return jsonify(success=False, message=message), 409


@project.route('/<int:project_id>/members', methods=['GET'])
def list_project_members(project_id):
    """成员列表：作者置顶为 owner，其后按邀请时间排列。"""
    uid = current_user_id()
    row, role, err = load_project(project_id, uid, ROLE_VIEWER)
    if err:
        return err

    owner = db.session.get(User, row.user_id)
    members = (ProjectMember.query
               .filter_by(project_id=row.project_id)
               .order_by(ProjectMember.created_at.asc(), ProjectMember.member_id.asc())
               .all())
    member_ids = [m.user_id for m in members]
    users = {u.user_id: u for u in User.query.filter(User.user_id.in_(member_ids)).all()} \
        if member_ids else {}

    data = [_owner_to_dict(owner)] if owner else []
    data.extend(_member_to_dict(m, users.get(m.user_id)) for m in members)
    if role != ROLE_OWNER:
        for item in data:
            if item['user_id'] != int(uid):
                item['email'] = None
    return jsonify({'success': True, 'data': data})


@project.route('/<int:project_id>/members', methods=['POST'])
def add_project_member(project_id):
    """邀请协作者：已存在则更新角色（幂等）。"""
    project_row, _role, err = load_project(project_id, current_user_id(), ROLE_OWNER)
    if err:
        return err

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get('create_only', False), bool):
        return jsonify(success=False, message='添加协作者的请求格式有误'), 400
    try:
        target = _find_user(data)
    except ValueError as exc:
        return jsonify(success=False, message=str(exc)), 400
    if not target:
        return jsonify({'success': False, 'message': '用户不存在'}), 404
    if int(target.user_id) == int(project_row.user_id):
        return jsonify({'success': False, 'message': '项目所有者无需加入协作者'}), 400

    raw_role = data.get('role')
    role = normalize_role(raw_role, default=None)
    if role not in INVITABLE_ROLES:
        return jsonify({'success': False, 'message': '角色必须是 editor 或 viewer'}), 400

    # 新成员尚无记录可锁。同一项目的添加按项目行排队，避免并发插入时争用间隙锁。
    Project.query.filter_by(project_id=project_row.project_id).with_for_update().one()
    member = _member_for_update(project_row.project_id, target.user_id)
    if member:
        if data.get('create_only'):
            return _conflict('该用户已经是协作者，请在成员列表中调整权限')
        member.role = role
    else:
        member = ProjectMember(project_id=project_row.project_id,
                               user_id=target.user_id, role=role)
        db.session.add(member)
    try:
        db.session.commit()
    except IntegrityError:
        return _conflict('成员列表已变化，请检查后重试')

    return jsonify({
        'success': True,
        'message': '协作者已保存',
        'data': _member_to_dict(member, target),
    })


@project.route('/<int:project_id>/members/<int:user_id>', methods=['PUT'])
def update_project_member(project_id, user_id):
    """修改协作者角色。"""
    project_row, _role, err = load_project(project_id, current_user_id(), ROLE_OWNER)
    if err:
        return err
    if int(user_id) == int(project_row.user_id):
        return jsonify({'success': False, 'message': '不能修改项目所有者的角色'}), 400

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, message='成员权限的请求格式有误'), 400
    role = normalize_role(data.get('role'), default=None)
    if role not in INVITABLE_ROLES:
        return jsonify({'success': False, 'message': '角色必须是 editor 或 viewer'}), 400

    member = _member_for_update(project_row.project_id, user_id)
    if not member:
        db.session.rollback()
        return jsonify({'success': False, 'message': '该用户不是项目协作者'}), 404
    if _member_changed(member, data):
        return _conflict()
    member.role = role
    db.session.commit()
    return jsonify({
        'success': True,
        'message': '角色已更新',
        'data': _member_to_dict(member, db.session.get(User, user_id)),
    })


@project.route('/<int:project_id>/members/<int:user_id>', methods=['DELETE'])
def remove_project_member(project_id, user_id):
    """移出协作者（项目所有者不可被移出）。"""
    project_row, _role, err = load_project(project_id, current_user_id(), ROLE_OWNER)
    if err:
        return err
    if int(user_id) == int(project_row.user_id):
        return jsonify({'success': False, 'message': '不能移出项目所有者'}), 400

    member = _member_for_update(project_row.project_id, user_id)
    if not member:
        db.session.rollback()
        return jsonify({'success': False, 'message': '该用户不是项目协作者'}), 404
    if _member_changed(member, request.args):
        return _conflict()

    db.session.delete(member)
    db.session.commit()
    return jsonify({'success': True, 'message': '已移出协作者'})
