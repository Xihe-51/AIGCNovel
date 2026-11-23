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
from sqlalchemy import or_

from .. import db
from ..models import ProjectMember, User
from ..security import current_user_id
from . import project
from .permissions import (INVITABLE_ROLES, ROLE_OWNER, ROLE_VIEWER, load_project,
                          normalize_role)


def _member_to_dict(member, user):
    return {
        'user_id': member.user_id,
        'username': user.username if user else None,
        'email': user.email if user else None,
        'role': member.role,
        'is_owner': False,
        'created_at': member.created_at.isoformat() if member.created_at else None,
    }


def _owner_to_dict(owner):
    return {
        'user_id': owner.user_id,
        'username': owner.username,
        'email': owner.email,
        'role': ROLE_OWNER,
        'is_owner': True,
        'created_at': None,
    }


def _find_user(data):
    """按 user_id / email / username 定位要邀请的用户。"""
    raw_id = data.get('user_id')
    if raw_id is not None:
        try:
            return db.session.get(User, int(raw_id))
        except (TypeError, ValueError):
            return None
    email = str(data.get('email') or '').strip()
    username = str(data.get('username') or '').strip()
    if not email and not username:
        return None
    conditions = []
    if email:
        conditions.append(User.email == email)
    if username:
        conditions.append(User.username == username)
    return User.query.filter(or_(*conditions)).first()


@project.route('/<int:project_id>/members', methods=['GET'])
def list_project_members(project_id):
    """成员列表：作者置顶为 owner，其后按邀请时间排列。"""
    row, _role, err = load_project(project_id, current_user_id(), ROLE_VIEWER)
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
    return jsonify({'success': True, 'data': data})


@project.route('/<int:project_id>/members', methods=['POST'])
def add_project_member(project_id):
    """邀请协作者：已存在则更新角色（幂等）。"""
    project_row, _role, err = load_project(project_id, current_user_id(), ROLE_OWNER)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    target = _find_user(data)
    if not target:
        return jsonify({'success': False, 'message': '用户不存在'}), 404
    if int(target.user_id) == int(project_row.user_id):
        return jsonify({'success': False, 'message': '项目所有者无需加入协作者'}), 400

    raw_role = data.get('role')
    role = normalize_role(raw_role, default=None)
    if role not in INVITABLE_ROLES:
        return jsonify({'success': False, 'message': '角色必须是 editor 或 viewer'}), 400

    member = ProjectMember.query.filter_by(
        project_id=project_row.project_id, user_id=target.user_id).first()
    if member:
        member.role = role
    else:
        member = ProjectMember(project_id=project_row.project_id,
                               user_id=target.user_id, role=role)
        db.session.add(member)
    db.session.commit()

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

    member = ProjectMember.query.filter_by(
        project_id=project_row.project_id, user_id=user_id).first()
    if not member:
        return jsonify({'success': False, 'message': '该用户不是项目协作者'}), 404

    data = request.get_json(silent=True) or {}
    role = normalize_role(data.get('role'), default=None)
    if role not in INVITABLE_ROLES:
        return jsonify({'success': False, 'message': '角色必须是 editor 或 viewer'}), 400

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

    member = ProjectMember.query.filter_by(
        project_id=project_row.project_id, user_id=user_id).first()
    if not member:
        return jsonify({'success': False, 'message': '该用户不是项目协作者'}), 404

    db.session.delete(member)
    db.session.commit()
    return jsonify({'success': True, 'message': '已移出协作者'})
