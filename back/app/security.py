# -*- coding=utf-8 -*-
"""
统一身份校验层。

背景：此前所有接口只读取 `X-User-Id` 请求头，**从不校验 Authorization 里的 JWT**。
只要把请求头改成别人的 user_id，就能读写他人项目/角色/对话（实测可复现）。
登录接口签发的 token 形同摆设。

现在：
  - 除白名单（登录/注册/找回密码/健康检查/公开市场/公开项目列表）外，一律要求
    携带有效 Bearer token；
  - token 里的 identity 必须与 X-User-Id 一致，否则 403；
  - 视图统一通过 current_user_id() 取当前用户，不再直接信任请求头。
"""
import jwt
from flask import request, jsonify, g, current_app

# 不需要登录的端点（endpoint 名，Flask 内唯一）
PUBLIC_ENDPOINTS = {
    'user.login',
    'user.register',
    'user.forgot_password',
    'user.reset_password',
    'user.list_resources',
    'user.resource_detail',
    'user.search_resources',
    'ai.health',
    'project.get_public_projects_view',
    'project.public_releases',
}

# 免登录试玩：匿名访客（未携带 token）允许读取公开作品的只读数据。
# 这些端点仍会在 project 蓝图的 before_request 与视图内二次校验「项目是否公开」，
# 全局层只负责放行并把身份钉成匿名（见 _auth_guard），避免伪造 X-User-Id 冒充他人。
PUBLIC_PREVIEW_ENDPOINTS = {
    'project.get_project',
    'project.get_scenes',
    'project.get_dialogues',
    'project.get_characters',
    'project.get_character_avatar_list',
    'project.get_character_avatars_batch',
    'project.get_branches',
    'project.story_graph',
    'project.list_chapters',
    'project.list_variables',
    'project.list_effects',
    'project.list_endings',
    'project.list_achievements',
    'project.get_project_meta',
    'project.get_gallery',
    'project.list_music_gallery',
    'project.list_directives',
    'project.list_directives_of_node',
    'project.list_reads',
    'project.list_scene_locks',
}


def _bearer_token():
    auth = request.headers.get('Authorization', '') or ''
    if auth.lower().startswith('bearer '):
        return auth[7:].strip()
    return ''


def _decode(token, app):
    return jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])


def init_auth(app):
    """注册全局 before_request 守卫。"""

    @app.before_request
    def _auth_guard():
        # 预检请求 / 静态资源直接放行
        if request.method == 'OPTIONS':
            return None
        if request.path.startswith('/static/'):
            return None
        if request.endpoint in PUBLIC_ENDPOINTS:
            return None

        token = _bearer_token()
        if not token:
            # 免登录试玩：GET/HEAD 的公开预览端点放行，但身份固定为匿名。
            # 不能沿用 X-User-Id（那把请求头当身份的老漏洞），否则可冒充他人读私有项目。
            if request.method in ('GET', 'HEAD') and request.endpoint in PUBLIC_PREVIEW_ENDPOINTS:
                g.auth_user_id = None
                g._auth_request = request._get_current_object()
                return None
            return jsonify({
                'success': False, 'code': 401,
                'message': '未登录或登录已过期，请重新登录',
            }), 401

        try:
            payload = _decode(token, app)
        except jwt.ExpiredSignatureError:
            return jsonify({
                'success': False, 'code': 401,
                'message': '登录已过期，请重新登录',
            }), 401
        except Exception:
            return jsonify({
                'success': False, 'code': 401,
                'message': '无效的登录凭证',
            }), 401

        identity = payload.get('identity')
        if identity is None:
            return jsonify({
                'success': False, 'code': 401,
                'message': '登录凭证缺少用户标识',
            }), 401

        header_uid = request.headers.get('X-User-Id')
        if header_uid not in (None, '') and str(header_uid).strip() != str(identity):
            return jsonify({
                'success': False, 'code': 403,
                'message': '用户身份与登录凭证不一致',
            }), 403

        # 已校验通过，缓存到请求上下文：视图里 current_user_id() 直接复用，
        # 避免同一请求内反复解码 JWT（一个请求常有 2~3 处取当前用户）。
        g.auth_user_id = int(identity)
        g._auth_request = request._get_current_object()
        return None


def current_user_id():
    """
    取当前登录用户 ID：优先用已校验的 token identity，其次兼容仅有 X-User-Id 的
    内部调用（如 Celery 任务复用视图函数时）。无身份返回 None。

    同一请求内多次调用时命中缓存直接返回，不再重复解码 JWT。缓存绑定到当前请求
    对象而非裸 ``g``：``g`` 属于应用上下文，在测试/Celery 复用场景下可能被多个
    逻辑请求共用，按请求对象校验可避免身份串号。
    """
    current_request = request._get_current_object()
    if g.get('_auth_request') is current_request and 'auth_user_id' in g:
        return g.get('auth_user_id')

    token = _bearer_token()
    if token:
        try:
            payload = _decode(token, current_app)
            identity = payload.get('identity')
            if identity is not None:
                uid = int(identity)
                g._auth_request = current_request
                g.auth_user_id = uid
                return uid
        except Exception:
            pass

    header_uid = request.headers.get('X-User-Id', type=int)
    g._auth_request = current_request
    g.auth_user_id = header_uid
    return header_uid
