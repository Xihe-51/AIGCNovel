# -*- coding: utf-8 -*-
"""项目级权限：所有者 + 协作者角色。

历史实现只有「项目是不是你的」一个布尔判断（``_owned_project`` 里的
``int(row.user_id) != int(uid)``），因此多人协作无法进行。这里把判断收敛成一层：

    owner  —— 项目作者：可写、可发布、可管理成员、可删除项目
    editor —— 协作者：可编辑内容（场景/对话/分支/素材/AI 生成），不能发布或管理成员
    viewer —— 只读协作者：只能查看

项目作者隐式为 owner，不写入 project_members 表；成员表只登记被邀请的协作者，
这样作者变更时不会出现两条「所有者」记录。

数据层之外的角色校验有两处入口：
1. ``project`` 蓝图的 ``before_request``（views._project_scope_guard）：全量兜底，
   并拒绝 viewer 的写请求；
2. 各个视图里的 ``_owned_project`` / ``load_project``：按接口需要指定最低角色。
"""
from flask import jsonify, g, has_app_context, has_request_context, request

from .. import db
from ..models import Project, ProjectMember
from ..security import current_user_id

ROLE_OWNER = 'owner'
ROLE_EDITOR = 'editor'
ROLE_VIEWER = 'viewer'

ROLES = (ROLE_OWNER, ROLE_EDITOR, ROLE_VIEWER)
ROLE_RANK = {ROLE_VIEWER: 1, ROLE_EDITOR: 2, ROLE_OWNER: 3}
# 可被邀请的角色：owner 只能由作者本人隐式持有
INVITABLE_ROLES = (ROLE_EDITOR, ROLE_VIEWER)


def normalize_role(value, default=ROLE_VIEWER):
    """把外部传入的角色名规范化；非法值回落为 default。"""
    role = str(value or '').strip().lower()
    return role if role in ROLES else default


def member_role(project_id, user_id):
    """查成员表里登记的角色；没有登记返回 None（作者身份不在这里判断）。

    同一请求内同一 (project, user) 只查一次库：结果缓存到 ``flask.g``。
    角色只在「邀请/改角色/移出」三个 owner 操作里变化，而被操作对象不是当前
    操作者本人，缓存不会读到当前请求内刚改过的旧值。

    缓存按当前请求对象校验：``g`` 属于应用上下文，测试/Celery 复用场景下可能被
    多个逻辑请求共用，只按 ``g`` 判断会读到上一个请求的角色。
    """
    if not user_id:
        return None
    pid, uid = int(project_id), int(user_id)

    cache = None
    if has_app_context() and has_request_context():
        current_request = request._get_current_object()
        if g.get('_member_role_request') is not current_request:
            g._member_role_cache = {}
            g._member_role_request = current_request
        cache = g._member_role_cache
        key = (pid, uid)
        if key in cache:
            return cache[key]

    row = (ProjectMember.query
           .filter_by(project_id=pid, user_id=uid)
           .first())
    role = normalize_role(row.role) if row else None
    if cache is not None:
        cache[(pid, uid)] = role
    return role


def resolve_project_role(project, user_id):
    """返回当前用户在该项目里的有效角色；非成员（且非作者）返回 None。"""
    if project is None or not user_id:
        return None
    if int(project.user_id) == int(user_id):
        return ROLE_OWNER
    return member_role(project.project_id, user_id)


def role_allows(role, minimum=ROLE_VIEWER):
    """角色是否达到最低要求；role 为 None 一律不通过。"""
    if role not in ROLE_RANK:
        return False
    return ROLE_RANK[role] >= ROLE_RANK[minimum]


def can_write(role):
    """editor 及以上可编辑项目内容。"""
    return role_allows(role, ROLE_EDITOR)


def can_manage(role):
    """owner 才能发布、管理成员、删除项目。"""
    return role_allows(role, ROLE_OWNER)


def _denied_message(minimum):
    if minimum == ROLE_OWNER:
        return '仅项目所有者可执行该操作'
    if minimum == ROLE_EDITOR:
        return '只读成员无权修改项目'
    return '项目不存在或无权访问'


def find_project(project_id):
    """按 ID 取项目行，不存在或 ID 非法返回 None（纯读取，不做角色校验）。

    业务层只需要「项目是否存在」时用它，避免各处重复写
    ``Project.query.get(...)``；需要角色判断请用 ``load_project`` / ``_owned_project``。
    """
    try:
        pid = int(project_id)
    except (TypeError, ValueError):
        return None
    row = db.session.get(Project, pid)
    if row is None or row.deleted_at is not None:
        return None
    return row


def load_project(project_id, user_id, minimum=ROLE_VIEWER):
    """加载项目并校验角色。

    返回 ``(project, role, error)``：通过时 error 为 None；失败时 project 为 None，
    error 是可直接 return 的 ``(response, status_code)``，响应体沿用项目蓝图统一的
    ``{'success': False, 'message': ...}`` 结构。
    """
    if not user_id:
        return None, None, (jsonify({'success': False, 'message': '未登录'}), 401)
    try:
        pid = int(project_id)
    except (TypeError, ValueError):
        return None, None, (jsonify({'success': False, 'message': '无效的项目ID'}), 400)

    project = db.session.get(Project, pid)
    if not project or project.deleted_at is not None:
        return None, None, (jsonify({'success': False, 'message': '项目不存在或无权访问'}), 404)

    role = resolve_project_role(project, user_id)
    if role is None:
        return None, None, (jsonify({'success': False, 'message': '项目不存在或无权访问'}), 404)
    if not role_allows(role, minimum):
        return None, role, (jsonify({'success': False, 'message': _denied_message(minimum)}), 403)
    return project, role, None


def _owned_project(project_id, minimum=ROLE_VIEWER):
    """项目成员校验：作者 + 被邀请的协作者（editor/viewer）都算通过。

    默认只要求「是成员」；需要写权限的接口传 ``minimum=ROLE_EDITOR``，需要
    所有者权限的接口传 ``minimum=ROLE_OWNER``。``project`` 蓝图的
    ``before_request`` 还会兜底拒绝 viewer 的写请求。

    返回 ``(project, error)``：error 为 None 表示通过，否则是可直接 return 的
    ``(response, status_code)``。这是 ``load_project`` 的二元组薄包装，供视图层
    直接使用；历史上一度定义在 save_views，现已归位到权限层。
    """
    row, _role, err = load_project(project_id, current_user_id(), minimum)
    return row, err


def _readable_project(project_id):
    """只读场景：项目成员，或公开项目的任意访客（含未登录试玩）。

    写操作仍必须走 _owned_project。返回 ``(project, error)``，语义同上。
    匿名访客身份为 None，只有公开项目能通过；私有项目一律 404，不泄露存在性。
    """
    uid = current_user_id()
    try:
        pid = int(project_id)
    except (TypeError, ValueError):
        return None, (jsonify({'success': False, 'message': '无效的项目ID'}), 400)
    row = db.session.get(Project, pid)
    if not row or row.deleted_at is not None:
        return None, (jsonify({'success': False, 'message': '项目不存在'}), 404)
    if resolve_project_role(row, uid) is None and not bool(row.is_public):
        return None, (jsonify({'success': False, 'message': '项目不存在或无权访问'}), 404)
    return row, None
