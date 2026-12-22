from collections import defaultdict
from io import BytesIO
import os
from urllib.parse import quote

from werkzeug.exceptions import ServiceUnavailable

from . import project
from flask import request, jsonify, make_response
from .services import get_user_projects, get_project_by_id, create_project, update_project, \
    save_upload_file, get_project_characters, get_project_scenes, \
    get_project_dialogue_count, get_dialogue_by_sceneId, get_character_by_id, create_character, \
    delete_character_with_relations, update_character, add_character_avatar, delete_character_avatar, \
    update_character_avatar, get_scene_by_id, delete_scene_by_id, update_existing_scene, create_new_scene, \
    save_uploaded_file, save_dialogue, delete_dialogue, get_character_avatars, get_characters_by_project_id, \
    update_scene, reorder_dialogues, get_characterAvatar_by_id, export_project, get_public_projects, \
    TEMPLATE_TYPES, UI_THEMES, get_templates, build_project_bundle, render_project_script_text, \
    import_project_bundle, duplicate_scene, avatar_to_dict, add_character_avatar_layer, \
    update_character_avatar_layer, delete_character_avatar_layer, detect_dialogue_emotion, \
    soft_delete_project, restore_project as restore_project_service, \
    purge_project as purge_project_service, get_trashed_projects
from .. import db, STATIC_ROOT
from ..models import Project, CharacterAvatar, CharacterAvatarLayer, Scene, ScriptContent, Character, BranchPath, \
    ProjectMember
from ..security import current_user_id
from .edit_conflict import EditConflict, use_remote_line
from .line_review import mark_reviewed, review_status
from .services import _UNSET
from .published import playback_response, public_metadata, published_snapshot, progress_mode
from .save_views import _owned_project
from .permissions import ROLE_EDITOR, ROLE_OWNER, can_write, resolve_project_role
from .story_path import load_graph, walk_route
from .story_export import build_audio_script_docx, build_novel_docx, build_storyboard_docx
from .translation_views import _branch_translations_of, _scene_translations_of, _translations_of, \
    _character_name_translations_of


def _iso(dt):
    return dt.isoformat() if dt else None


# 语义上是只读、但沿用 POST 的接口：允许 viewer 调用（仍要求是项目成员）。
READONLY_POST_ENDPOINTS = frozenset({
    'project.validate_story',
    'project.story_compile_preview',
})

# 这些端点只更新当前玩家自己的进度。它们不编辑作品，也不应触发旧版作品冻结。
PLAYER_PROGRESS_ENDPOINTS = frozenset({
    'project.upsert_save', 'project.delete_save',
    'project.mark_reads', 'project.clear_reads',
    'project.unlock_ending', 'project.unlock_music',
})


def _require_owned_project(project_id):
    """校验当前登录用户具备项目写权限（作者或 editor 协作者）。

    统一返回 (项目, 错误响应) 形式；只读成员（viewer）在这里就会被拒绝，
    不再依赖蓝图 before_request 兜底。
    """
    try:
        pid = int(project_id)
    except (TypeError, ValueError):
        return None, (jsonify({'success': False, 'message': '无效的项目ID'}), 400)
    return _owned_project(pid, ROLE_EDITOR)


def _guard_write_scope():
    """视图内的第二层写权限校验。

    蓝图 before_request 已经做过一次全量兜底，但它在推导不出 project_id
    （如新建类接口）时会直接放行。这里对「能推导出项目」的写接口再做一次
    精确校验：必须作者或 editor 协作者，避免只靠默认 viewer 门槛。
    推导不出项目时返回 None（交由业务逻辑自行处理），返回错误响应则需直接返回。
    """
    pid, err = _project_id_from_request()
    if err:
        return err
    if pid is None:
        return None
    _, err = _require_owned_project(pid)
    return err


def project_to_dict(p, role=None):
    """项目对象的统一序列化。所有项目接口共用，避免返回体字段残缺（P0-5）。

    ``role`` 是当前用户在该项目里的角色（owner/editor/viewer），非成员为 None，
    前端据此决定显示「编辑 / 只读 / 公开预览」。
    """
    return {
        'project_id': p.project_id,
        'user_id': p.user_id,
        'title': p.title,
        'cover_url': p.cover_url,
        'genre': p.genre,
        'template_type': p.template_type or '线性叙事',
        'word_count': p.word_count or 0,
        'is_public': bool(p.is_public),
        'ui_theme': p.ui_theme or 'classic',
        'role': role,
        **({'playback_mode': progress_mode(p.project_id, current_user_id())}
           if request.endpoint == 'project.get_project' and 'play_project' in request.args else {}),
        'can_edit': can_write(role),
        'created_at': _iso(p.created_at),
        'updated_at': _iso(p.updated_at),
        'deleted_at': _iso(p.deleted_at),
    }

'''
    1.项目管理
'''


def _project_id_from_request():
    """
    从路径参数 / JSON / 表单里推导本次请求涉及的项目 ID。
    推导不出来时返回 (None, None)；推导出但资源不存在时返回 (None, error_response)。
    """
    va = request.view_args or {}

    if 'project_id' in va:
        return va['project_id'], None

    if 'scene_id' in va:
        scene = db.session.get(Scene, va['scene_id'])
        if not scene:
            return None, (jsonify({'success': False, 'message': '场景不存在'}), 404)
        return scene.project_id, None

    if 'content_id' in va:
        content = db.session.get(ScriptContent, va['content_id'])
        if not content:
            return None, (jsonify({'success': False, 'message': '对话不存在'}), 404)
        return content.project_id, None

    if 'character_id' in va:
        character = db.session.get(Character, va['character_id'])
        if not character:
            return None, (jsonify({'success': False, 'message': '角色不存在'}), 404)
        return character.project_id, None

    if 'avatar_id' in va:
        avatar = db.session.get(CharacterAvatar, va['avatar_id'])
        if not avatar:
            return None, (jsonify({'success': False, 'message': '立绘不存在'}), 404)
        character = db.session.get(Character, avatar.character_id)
        if not character:
            return None, (jsonify({'success': False, 'message': '角色不存在'}), 404)
        return character.project_id, None

    if 'layer_id' in va:
        layer = db.session.get(CharacterAvatarLayer, va['layer_id'])
        if not layer:
            return None, (jsonify({'success': False, 'message': '立绘差分层不存在'}), 404)
        avatar = db.session.get(CharacterAvatar, layer.avatar_id)
        if not avatar:
            return None, (jsonify({'success': False, 'message': '立绘不存在'}), 404)
        character = db.session.get(Character, avatar.character_id)
        if not character:
            return None, (jsonify({'success': False, 'message': '角色不存在'}), 404)
        return character.project_id, None

    if 'path_id' in va:
        branch = db.session.get(BranchPath, va['path_id'])
        if not branch:
            return None, (jsonify({'success': False, 'message': '分支不存在'}), 404)
        return branch.project_id, None

    # 无路径参数时看请求体（创建类接口）
    data = request.get_json(silent=True) or {}
    if isinstance(data, dict):
        if data.get('project_id') is not None:
            return data['project_id'], None
        if data.get('character_id') is not None:
            character = db.session.get(Character, data['character_id'])
            if character:
                return character.project_id, None
        if data.get('avatar_id') is not None:
            avatar = db.session.get(CharacterAvatar, data['avatar_id'])
            if avatar:
                character = db.session.get(Character, avatar.character_id)
                if character:
                    return character.project_id, None

    if request.form:
        if request.form.get('project_id'):
            return request.form.get('project_id', type=int), None
        if request.form.get('character_id'):
            character = db.session.get(Character, request.form.get('character_id', type=int))
            if character:
                return character.project_id, None

    return None, None


@project.before_request
def _project_scope_guard():
    """
    项目内容仅限有编辑权限的成员修改。可阅读作品的登录用户可记录自己的进度。
    """
    if request.method == 'OPTIONS':
        return None
    if 'play_mode' in request.args:
        # 即使原页面仍开着，也不能把当前草稿的内容和新身份/新权限的进度混用。
        pid = request.args.get('play_project', type=int)
        if not pid:
            return jsonify(success=False, message='缺少播放项目'), 400
        progress_mode(pid, current_user_id())
    if request.endpoint in ('project.get_public_projects_view',
                            'project.record_play_event',
                            'project.check_achievements',
                            'project.public_releases',
                            'project.get_project_meta',
                            'project.save_project_meta',
                            'project.restore_project',
                            'project.purge_project'):
        return None

    uid = current_user_id()
    if request.endpoint == 'project.get_character_avatars_batch':
        # 混合作品请求须按作品分别校验，见 playback_avatars。
        return None
    if request.method in ('GET', 'HEAD'):
        published = playback_response(uid)
        if published is not None:
            return published
    if not uid:
        # 匿名访客（免登录试玩）：只放行公开项目的只读请求，写操作仍必须登录
        if request.method in ('GET', 'HEAD'):
            pid, _err = _project_id_from_request()
            if pid is not None:
                project_row = db.session.get(Project, int(pid))
                if project_row and project_row.deleted_at is None and bool(project_row.is_public):
                    return None
        return jsonify({'success': False, 'message': '未登录'}), 401

    pid, err = _project_id_from_request()
    if err:
        return err
    if pid is None:
        # /project/projects、/project/project（新建）等不涉及既有项目
        return None

    project_row = db.session.get(Project, int(pid))
    if not project_row or project_row.deleted_at is not None:
        return jsonify({'success': False, 'message': '项目不存在或无权访问'}), 404

    role = resolve_project_role(project_row, uid)
    if request.endpoint in PLAYER_PROGRESS_ENDPOINTS and (role or project_row.is_public):
        return None
    if role is None:
        # 公开项目的只读访问（他人可预览 /view/:projectId），写操作仍严格限制
        if request.method in ('GET', 'HEAD') and bool(project_row.is_public):
            return None
        return jsonify({'success': False, 'message': '项目不存在或无权访问'}), 404

    # 只读协作者只能看，不能改
    if (request.method not in ('GET', 'HEAD')
            and request.endpoint not in READONLY_POST_ENDPOINTS
            and not can_write(role)):
        return jsonify({'success': False, 'message': '只读成员无权修改项目'}), 403
    if (project_row.is_public and can_write(role) and request.method in ('PUT', 'POST', 'DELETE', 'PATCH')
            and request.endpoint not in READONLY_POST_ENDPOINTS
            and request.endpoint not in ('project.publish_project', 'project.public_project',
                                         'project.create_project_release')):
        # 老库只有公开标志时，先固定首次编辑前的公开内容。与编辑操作共同提交。
        from .release_service import freeze_legacy_public
        freeze_legacy_public(project_row)
    return None


@project.route('/projectAll', methods=['GET'])
def get_public_projects_view():
    """
    获取所有公开的项目
    """
    projects = get_public_projects()
    cards = []
    for p in projects:
        try:
            version, snap = published_snapshot(p.project_id)
        except ServiceUnavailable:
            # 单部作品的损坏快照不能影响其它作品，也不能退回草稿。
            continue
        cards.append(public_metadata(p, snap, version))
    return jsonify({
        'success': True,
        'data': cards
    })


@project.route('/templates', methods=['GET'])
def get_templates_view():
    """
    模板中心：返回三种叙事模板的元数据
    （名称 / 描述 / 特性 / 场景骨架 / 推荐变量），供前端渲染模板卡片。
    """
    return jsonify({'success': True, 'data': get_templates()})


@project.route('/projects', methods=['GET'])
def get_projects():
    """
    获取当前用户的所有项目
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    projects = get_user_projects(user_id)
    membership = {int(row.project_id): row.role
                  for row in ProjectMember.query.filter_by(user_id=user_id).all()}

    def _role_of(row):
        if int(row.user_id) == int(user_id):
            return ROLE_OWNER
        return membership.get(int(row.project_id))

    return jsonify({
        'success': True,
        'data': [project_to_dict(p, role=_role_of(p)) for p in projects]
    })


@project.route('/project/<int:project_id>', methods=['GET'])
def get_project(project_id):
    """
    获取单个项目详情（公开项目支持匿名只读预览）
    """
    user_id = current_user_id()
    if user_id:
        success, result = get_project_by_id(project_id, user_id)
        if success:
            project = result
            return jsonify({
                'success': True,
                'data': project_to_dict(project, role=resolve_project_role(project, user_id))
            })
        message = result
    else:
        message = '未提供用户ID'

    # 公开项目允许匿名/非成员只读查看详情（与场景/角色/剧情的公开预览保持一致）
    public_project = db.session.get(Project, project_id)
    if public_project and public_project.deleted_at is None and bool(public_project.is_public):
        role = resolve_project_role(public_project, user_id)
        return jsonify({'success': True, 'data': project_to_dict(public_project, role=role)})
    return jsonify({'success': False, 'message': message}), 404


@project.route('/project', methods=['POST'])
def add_project():
    """
    创建新项目
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    data = request.get_json()
    if not data:
        return jsonify({'success': False, 'message': '无效的请求数据'}), 400

    title = data.get('title')
    genre = data.get('genre')
    template_type = data.get('template_type') or '线性叙事'
    if template_type not in TEMPLATE_TYPES:
        return jsonify({'success': False, 'message': f'不支持的模板类型: {template_type}'}), 400

    success, result = create_project(user_id, title, genre,
                                     cover_url=data.get('cover_url'),
                                     template_type=template_type,
                                     is_public=bool(data.get('is_public')))
    if not success:
        return jsonify({'success': False, 'message': result}), 400

    project = result
    return jsonify({
        'success': True,
        'message': '项目创建成功',
        'data': project_to_dict(project)
    }), 201


@project.route('/project/public/<int:project_id>', methods=['PUT'])
def public_project(project_id):
    """
    公开项目
    :param project_id:
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    success = export_project(
        project_id,
        user_id
    )
    if not success:
        return jsonify({'success': False}), 400

    return jsonify({
        'success': True,
        'message': '项目公开成功'
    })


@project.route('/project/<int:project_id>', methods=['PUT'])
def modify_project(project_id):
    """
    更新项目信息
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    data = request.get_json()
    if not data:
        return jsonify({'success': False, 'message': '无效的请求数据'}), 400

    # 只更新请求体里显式出现的字段，避免前端漏传时把已有值清空
    fields = {}
    for key in ('title', 'genre', 'cover_url'):
        if key in data and data[key] is not None:
            fields[key] = data[key]

    if 'ui_theme' in data and data['ui_theme'] is not None:
        if data['ui_theme'] not in UI_THEMES:
            return jsonify({'success': False, 'message': f"不支持的界面皮肤: {data['ui_theme']}"}), 400
        fields['ui_theme'] = data['ui_theme']

    if 'template_type' in data and data['template_type'] is not None:
        if data['template_type'] not in TEMPLATE_TYPES:
            return jsonify({'success': False, 'message': f"不支持的模板类型: {data['template_type']}"}), 400
        fields['template_type'] = data['template_type']

    # is_public 历史上被前端提交却从未落库（P0-4），这里补上；兼容 true/false 与 0/1
    if 'is_public' in data and data['is_public'] is not None:
        fields['is_public'] = bool(data['is_public'])

    if not fields:
        return jsonify({'success': False, 'message': '没有需要更新的字段'}), 400

    success, result = update_project(project_id, user_id, **fields)
    if not success:
        return jsonify({'success': False, 'message': result}), 400

    return jsonify({
        'success': True,
        'message': '项目更新成功',
        'data': project_to_dict(result)
    })


@project.route('/project/<int:project_id>', methods=['DELETE'])
def remove_project(project_id):
    """
    删除项目：仅移入回收站，可在回收站恢复或彻底删除
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    success, result = soft_delete_project(project_id, user_id)
    if not success:
        return jsonify({'success': False, 'message': result}), 400

    return jsonify({
        'success': True,
        'message': result
    })


@project.route('/trash', methods=['GET'])
def get_trash_projects():
    """
    回收站列表：当前用户已删除的项目（仅作者本人）
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    projects = get_trashed_projects(user_id)
    return jsonify({
        'success': True,
        'data': [project_to_dict(p, role=ROLE_OWNER) for p in projects]
    })


@project.route('/project/<int:project_id>/restore', methods=['POST'])
def restore_project(project_id):
    """
    从回收站恢复项目
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    success, result = restore_project_service(project_id, user_id)
    if not success:
        return jsonify({'success': False, 'message': result}), 400

    return jsonify({'success': True, 'message': result})


@project.route('/project/<int:project_id>/purge', methods=['DELETE'])
def purge_project(project_id):
    """
    彻底删除回收站中的项目（关联数据与文件一并清理）
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    success, result = purge_project_service(project_id, user_id)
    if not success:
        return jsonify({'success': False, 'message': result}), 400

    return jsonify({'success': True, 'message': result})


@project.route('/project/<int:project_id>/export', methods=['GET'])
def export_project_data(project_id):
    """
    导出项目：?format=json 返回完整项目 JSON 包；?format=txt 返回纯文本剧本。
    仅项目所有者可导出（公开项目的他人预览不包含导出权限）。
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    project_row = Project.query.filter_by(project_id=project_id, user_id=user_id)\
        .filter(Project.deleted_at.is_(None)).first()
    if not project_row:
        return jsonify({'success': False, 'message': '项目不存在或无权导出'}), 404

    fmt = (request.args.get('format') or 'json').lower()

    if fmt in ('novel_docx', 'audio_script', 'storyboard_docx'):
        try:
            from docx import Document  # noqa: F401
        except ImportError:
            return jsonify({'success': False, 'message': '服务器未安装 python-docx，无法导出 Word'}), 503

        ending_id = request.args.get('ending_id', type=int)
        if 'ending_id' in request.args and (not ending_id or ending_id < 0):
            return jsonify(success=False, message='请重新选择要导出的结局'), 400
        graph = load_graph(project_id)
        if ending_id and not any(int(e.ending_id) == int(ending_id) for e in graph['endings']):
            return jsonify({'success': False, 'message': '指定的结局不存在'}), 400
        route_result = walk_route(graph, include_directives=True,
                                  target_ending_id=ending_id)
        if route_result['stop_reason'] in ('search_capped', 'max_steps'):
            return jsonify(success=False, message='路线推演已达上限，无法确认完整路线。请在全分支试玩中检查循环与数值变化。'), 422
        if route_result['stop_reason'] == 'cycle':
            return jsonify(success=False, message='默认路线会重复同一段剧情，请指定结局，或检查循环中的选项。'), 422
        if ending_id and (route_result.get('ending') or {}).get('ending_id') != ending_id:
            return jsonify(success=False, message='从初始数值出发未能触发指定结局，请在全分支试玩中检查选项、剧情锁和结局条件。'), 422
        if not route_result.get('route'):
            return jsonify({'success': False, 'message': '项目还没有可导出的主线内容'}), 400

        if fmt == 'novel_docx':
            payload = build_novel_docx(project_row.title, route_result)
            suffix = '小说'
        elif fmt == 'storyboard_docx':
            payload = build_storyboard_docx(project_row.title, route_result)
            suffix = '分镜脚本'
        else:
            payload = build_audio_script_docx(project_row.title, route_result)
            suffix = '有声剧脚本'

        resp = make_response(payload)
        resp.headers['Content-Type'] = (
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        resp.headers['Content-Disposition'] = (
            f"attachment; filename=project_{project_id}_{fmt}.docx; "
            f"filename*=UTF-8''{quote(f'{project_row.title}-{suffix}.docx')}"
        )
        return resp

    if fmt == 'docx':
        text = render_project_script_text(project_id, user_id) or ''
        try:
            from docx import Document
        except ImportError:
            return jsonify({'success': False, 'message': '服务器未安装 python-docx，无法导出 Word'}), 503

        doc = Document()
        doc.add_heading(project_row.title, level=0)
        # 前两行是标题与类型信息，正文从场景标题开始
        for line in text.splitlines()[2:]:
            if line.startswith('# '):
                doc.add_heading(line[2:], level=1)
            elif line.startswith('【选择】'):
                p = doc.add_paragraph(line[4:])
                try:
                    p.style = 'Intense Quote'
                except KeyError:
                    pass
            elif line.strip():
                doc.add_paragraph(line)
        buf = BytesIO()
        doc.save(buf)
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = (
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        resp.headers['Content-Disposition'] = (
            f"attachment; filename=project_{project_id}.docx; "
            f"filename*=UTF-8''{quote(f'{project_row.title}.docx')}"
        )
        return resp

    if fmt == 'txt':
        text = render_project_script_text(project_id, user_id) or ''
        resp = make_response(text)
        resp.headers['Content-Type'] = 'text/plain; charset=utf-8'
        resp.headers['Content-Disposition'] = (
            f"attachment; filename=project_{project_id}.txt; "
            f"filename*=UTF-8''{quote(f'{project_row.title}.txt')}"
        )
        return resp

    bundle = build_project_bundle(project_id, user_id)
    if bundle is None:
        return jsonify({'success': False, 'message': '项目不存在或无权导出'}), 404

    resp = make_response(jsonify(bundle))
    resp.headers['Content-Disposition'] = (
        f"attachment; filename=project_{project_id}.json; "
        f"filename*=UTF-8''{quote(f'{project_row.title}.json')}"
    )
    return resp


@project.route('/project/import', methods=['POST'])
def import_project_data():
    """
    由 JSON 包新建项目（归属于当前用户），按原 ID 映射重建全部内容。
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({'success': False, 'message': '无效的请求数据'}), 400

    missing = []
    success, result = import_project_bundle(user_id, data, missing=missing)
    if not success:
        return jsonify({'success': False, 'message': result}), 400

    return jsonify({
        'success': True,
        'message': '项目导入成功',
        'data': dict(project_to_dict(result), missing_asset_count=len(missing))
    }), 201


@project.route('/project/<int:project_id>/cover', methods=['POST'])
def upload_project_cover(project_id):
    """
    上传项目封面图片
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    # 检查项目是否存在
    project = Project.query.filter_by(project_id=project_id, user_id=user_id)\
        .filter(Project.deleted_at.is_(None)).first()
    if not project:
        return jsonify({'success': False, 'message': '项目不存在或无权访问'}), 404

    # 检查是否有文件上传
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': '未上传文件'}), 400

    file = request.files['file']

    # 保存文件
    success, result = save_upload_file(file)
    if not success:
        return jsonify({'success': False, 'message': result}), 400

    # 更新项目封面URL
    project.cover_url = result
    try:
        db.session.commit()
        return jsonify({
            'success': True,
            'message': '封面图片上传成功',
            'data': {
                'cover_url': result
            }
        })
    except Exception as e:
        db.session.rollback()
        print(e)
        return jsonify({'success': False, 'message': '更新封面URL失败'}), 500


'''
    2.角色管理
'''


@project.route('/character_avatar/<int:avatar_id>', methods=['GET'])
def get_characterAvatars(avatar_id):
    """
    通过角色ID获取角色立绘
    """
    avatar = get_characterAvatar_by_id(avatar_id)

    # 返回JSON数据
    return jsonify({
        'success': True,
        'data': {
            'character_id': avatar.character_id,
            'avatar_id': avatar.avatar_id,
            'image_url': avatar.image_url,
            'avatar_type': avatar.avatar_type,
            'costume': avatar.costume,
            'is_default': avatar.is_default
        }
    })


@project.route('/characters/<int:project_id>', methods=['GET'])
def get_characters(project_id):
    """
    获取当前项目的所有角色，头像优先返回is_default=1的
    """
    try:
        # 关键修复：确保获取的是角色列表而不是Response对象
        # 注意：这里应调用返回角色列表的业务函数，而非返回响应的视图函数
        characters = get_characters_by_project_id(project_id)

        # 验证返回的是可迭代的角色列表
        if not isinstance(characters, list):
            return jsonify({
                'success': False,
                'message': '获取角色数据格式错误，预期列表类型'
            }), 500

        # 提取角色ID列表
        character_ids = [c.character_id for c in characters]

        # 批量查询所有角色的头像
        avatars = CharacterAvatar.query.filter(CharacterAvatar.character_id.in_(character_ids)).all()

        # 按character_id分组头像
        avatar_map = defaultdict(list)
        for avatar in avatars:
            avatar_map[avatar.character_id].append(avatar)

        # 构造character_id -> avatar_url映射，优先选择is_default=1的
        character_avatar_url = {}
        for cid, avatar_list in avatar_map.items():
            # 查找默认头像
            default_avatars = [a for a in avatar_list if a.is_default == 1]
            if default_avatars:
                character_avatar_url[cid] = default_avatars[0].image_url
            # 如果没有默认头像且有其他头像，取第一个
            elif avatar_list:
                character_avatar_url[cid] = avatar_list[0].image_url
            # 没有头像时不设置键，后续使用get方法会返回None

        # 构造响应数据，保持原有格式
        name_translations = _character_name_translations_of(character_ids)
        return jsonify({
            'success': True,
            'data': [{
                'project_id': c.project_id,
                'character_id': c.character_id,
                'name': c.name,
                'name_translations': name_translations.get(int(c.character_id), {}),
                'age': c.age,
                'description': c.description,
                'settings': c.settings,
                'voice_type': c.voice_type,
                'avatar_url': character_avatar_url.get(c.character_id),
                'is_main': c.is_main,
                'created_at': c.created_at.isoformat()
            } for c in characters]
        })

    except TypeError as e:
        return jsonify({
            'success': False,
            'message': f'处理角色数据时发生类型错误: {str(e)}'
        }), 500
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'获取角色失败: {str(e)}'
        }), 500


@project.route('/character/<int:character_id>', methods=['GET'])
def character_detail(character_id):
    """
    通过角色ID获取角色详情接口
    """
    character = get_character_by_id(character_id)

    # 返回JSON数据
    return jsonify({
        'success': True,
        'data': {
            'character_id': character.character_id,
            'project_id': character.project_id,
            'name': character.name,
            'name_translations': _character_name_translations_of(
                [character.character_id]).get(int(character.character_id), {}),
            'age': character.age,
            'description': character.description,
            'settings': character.settings,
            'is_main': character.is_main,
            'created_at': character.created_at.isoformat()
        }
    })


@project.route('/avatars/<int:character_id>', methods=['GET'])
def get_character_avatar_list(character_id):
    """
    根据角色ID获取该角色的所有立绘
    :param character_id: 角色ID
    :return: JSON响应，包含立绘列表
    """
    try:
        avatars = get_character_avatars(character_id)
        if not avatars:
            return jsonify({
                'success': True,
                'message': '该角色暂无头像',
                'data': []
            })

        return jsonify({
            'success': True,
            'data': [avatar_to_dict(a) for a in avatars]
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'获取头像失败: {str(e)}'
        }), 500


@project.route('/character/avatars/batch', methods=['GET'])
def get_character_avatars_batch():
    """
    批量获取角色立绘
    参数: character_ids - 逗号分隔的角色ID字符串
    返回: 立绘列表
    """
    from .published import playback_avatars
    return playback_avatars(current_user_id())


@project.route('/dialogue_count/<int:project_id>', methods=['GET'])
def get_dialogue_count(project_id):
    """
    获取当前用户的所有项目
    """
    length = get_project_dialogue_count(project_id)
    return jsonify({"length": length})


@project.route('/create_character', methods=['POST'])
def create_character_by_data():
    """
    创建角色
    """
    err = _guard_write_scope()
    if err:
        return err
    data = request.get_json()
    message = create_character(data)
    return jsonify({"message": message})


@project.route('/update_character', methods=['POST'])
def update_character_by_data():
    """
    更新角色
    """
    err = _guard_write_scope()
    if err:
        return err
    data = request.get_json()
    character_id = data['character_id']
    message = update_character(character_id, data)
    return jsonify({"message": message})


@project.route('/character/<int:character_id>', methods=['DELETE'])
def delete_character_endpoint(character_id):
    """
    删除角色及其关联数据的API端点

    参数:
        character_id: URL路径中的角色ID

    返回:
        JSON响应和HTTP状态码
    """
    err = _guard_write_scope()
    if err:
        return err
    # 调用业务函数
    success, message, status_code = delete_character_with_relations(character_id)

    response = {
        'success': success,
        'message': message,
        'character_id': character_id
    }

    return jsonify(response), status_code


@project.route('/upload_avatar', methods=['POST'])
def upload_character_avatar():
    """
    处理上传角色立绘的请求

    请求参数:
        - file: 上传的图片文件
        - project_id: 项目ID
        - character_id: 角色ID
        - avatar_type: 头像类型
        - costume: 服装描述
        - is_default: 是否为默认头像 (可选)

    返回:
        JSON 响应，包含成功或失败的信息
    """
    err = _guard_write_scope()
    if err:
        return err
    if 'file' not in request.files:
        return jsonify({'error': '没有文件部分'}), 400

    file = request.files['file']
    data = request.form
    project_id = data.get('project_id')
    character_id = data.get('character_id')
    avatar_type = data.get('avatar_type')
    costume = data.get('costume')
    is_default = data.get('is_default', 'false').lower() == 'true'  # 转换为布尔值

    # 调用业务函数
    avatar_id = add_character_avatar(file, project_id, character_id, avatar_type, costume, is_default)

    if avatar_id is None:
        return jsonify({'error': '头像上传失败'}), 500

    return jsonify({'message': '头像上传成功', 'avatar_id': avatar_id}), 200


@project.route('/delete_avatar/<int:avatar_id>', methods=['DELETE'])
def delete_avatar(avatar_id):
    """
    删除角色立绘的视图函数

    参数:
        - avatar_id: 要删除的立绘ID

    返回:
        - 成功: {"message": "立绘删除成功"}, 200
        - 失败: {"error": "错误信息"}, 400或404
    """
    err = _guard_write_scope()
    if err:
        return err
    try:
        success = delete_character_avatar(avatar_id)
        if success:
            return jsonify({"message": "立绘删除成功"}), 200
        else:
            return jsonify({"error": "立绘不存在或删除失败"}), 404
    except Exception as e:
        return jsonify({"error": f"服务器错误: {str(e)}"}), 500


@project.route('/update_avatar', methods=['POST'])
def update_avatar_by_id():
    """
    更新角色立绘
    """
    err = _guard_write_scope()
    if err:
        return err
    data = request.get_json()
    avatar_id = data['avatar_id']
    message = update_character_avatar(avatar_id)
    return jsonify({"message": message})


# 抠图模型会话：u2net 只加载一次，后续请求复用
_REMBG_SESSION = None


def _get_cutout_session():
    global _REMBG_SESSION
    if _REMBG_SESSION is None:
        from rembg import new_session
        _REMBG_SESSION = new_session('u2net')
    return _REMBG_SESSION


@project.route('/avatar/<int:avatar_id>/cutout', methods=['POST'])
def cutout_character_avatar(avatar_id):
    """角色立绘抠图：去掉人物背后的背景，保留透明底 PNG。"""
    avatar = db.session.get(CharacterAvatar, avatar_id)
    if not avatar:
        return jsonify({'success': False, 'code': 'AVATAR_NOT_FOUND', 'message': '立绘不存在'}), 404

    character = db.session.get(Character, avatar.character_id)
    project_row = db.session.get(Project, character.project_id) if character else None
    if (not project_row or project_row.deleted_at is not None
            or int(project_row.user_id) != int(current_user_id())):
        return jsonify({'success': False, 'code': 'FORBIDDEN', 'message': '立绘不存在或无权访问'}), 403

    from .asset_views import _disk_path
    source_path = _disk_path(avatar.image_url)
    if not source_path:
        return jsonify({
            'success': False,
            'code': 'EXTERNAL_IMAGE',
            'message': '只能处理项目内上传的图片，外链立绘无法抠图',
        }), 400

    project_root = os.path.abspath(os.path.join(STATIC_ROOT, 'project', str(project_row.project_id)))
    source_abs = os.path.abspath(source_path)
    if not source_abs.startswith(project_root + os.sep):
        return jsonify({'success': False, 'code': 'FORBIDDEN', 'message': '该立绘不属于当前项目'}), 403
    if not os.path.isfile(source_abs):
        return jsonify({
            'success': False,
            'code': 'FILE_MISSING',
            'message': '立绘文件已丢失，请重新上传后再抠图',
        }), 404

    # 模型/运行环境未就绪（首次使用需要 u2net 模型文件）
    try:
        from rembg import remove
        session = _get_cutout_session()
    except Exception as e:
        print(f'抠图环境不可用: {e}')
        return jsonify({
            'success': False,
            'code': 'MODEL_UNAVAILABLE',
            'message': '本地抠图模型未就绪，请确认 rembg/onnxruntime 已安装并已下载 u2net 模型',
        }), 503

    # 读取原图：损坏/不支持格式单独提示
    try:
        from PIL import Image
        image = Image.open(source_abs)
        image.load()
        rgba = image.convert('RGBA')
    except Exception as e:
        print(f'抠图读取图片失败: {e}')
        return jsonify({
            'success': False,
            'code': 'IMAGE_READ_FAILED',
            'message': '无法读取这张立绘，可能格式损坏或不受支持',
        }), 400

    if rgba.getchannel('A').getextrema()[0] < 10:
        return jsonify({
            'success': True,
            'data': {
                'avatar_id': avatar.avatar_id,
                'image_url': avatar.image_url,
                'already_transparent': True,
            },
            'message': '这张立绘已经是透明背景，无需再抠图',
        })

    # 识别与写盘
    try:
        result = remove(rgba, session=session, post_process_mask=True)
    except Exception as e:
        print(f'抠图识别失败: {e}')
        return jsonify({
            'success': False,
            'code': 'CUTOUT_FAILED',
            'message': '抠图处理失败，请重试；若反复失败可换一张图片',
        }), 500

    # 抠图属于草稿编辑，原始 PNG 和历史抠图结果都可能仍被发布版引用。
    from uuid import uuid4
    new_path = os.path.join(project_root, 'image', f'{uuid4().hex}_cutout.png')
    try:
        os.makedirs(os.path.dirname(new_path), exist_ok=True)
        result.save(new_path, 'PNG')
        new_url = '/static/' + os.path.relpath(new_path, STATIC_ROOT).replace(os.sep, '/')
        avatar.image_url = new_url
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        if os.path.isfile(new_path):
            os.remove(new_path)
        print(f'抠图保存失败: {e}')
        return jsonify({
            'success': False,
            'code': 'SAVE_FAILED',
            'message': '抠图完成但保存文件失败，请检查磁盘权限或空间',
        }), 500

    return jsonify({
        'success': True,
        'data': {
            'avatar_id': avatar.avatar_id,
            'image_url': new_url,
            'already_transparent': False,
        },
        'message': '抠图完成',
    })


'''
    立绘分层差分：基础立绘 + 表情/姿势/服装叠加层
'''


@project.route('/avatar/<int:avatar_id>/layers', methods=['POST'])
def upload_avatar_layer(avatar_id):
    """
    给某个基础立绘上传一张叠加层图片。

    表单参数:
        - file: 叠加图（透明底 PNG 效果最好）
        - layer_name: 层名称（可选，如「微笑」「侧身」）
        - layer_type: expression / pose / costume / other
        - order: 叠放顺序，越大越靠前（省略时排到最后）
    """
    err = _guard_write_scope()
    if err:
        return err
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': '没有文件部分'}), 400

    avatar = db.session.get(CharacterAvatar, avatar_id)
    if not avatar:
        return jsonify({'success': False, 'message': '立绘不存在'}), 404

    file = request.files['file']
    layer_name = request.form.get('layer_name')
    layer_type = request.form.get('layer_type') or 'expression'
    order = request.form.get('order', type=int)

    data = add_character_avatar_layer(file, avatar_id, layer_name, layer_type, order)
    if not data:
        return jsonify({'success': False, 'message': '差分层上传失败，请检查图片格式'}), 400

    return jsonify({'success': True, 'data': data, 'message': '差分层上传成功'}), 200


@project.route('/avatar_layers/<int:layer_id>', methods=['POST'])
def update_avatar_layer(layer_id):
    """更新差分层的名称 / 类型 / 叠放顺序 / 微调参数。"""
    err = _guard_write_scope()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    result = update_character_avatar_layer(layer_id, data)
    if not result:
        return jsonify({'success': False, 'message': '差分层更新失败'}), 404
    return jsonify({'success': True, 'data': result, 'message': '差分层已更新'})


@project.route('/avatar_layers/<int:layer_id>', methods=['DELETE'])
def delete_avatar_layer(layer_id):
    """删除差分层，并清理叠加图文件。"""
    err = _guard_write_scope()
    if err:
        return err
    if delete_character_avatar_layer(layer_id):
        return jsonify({'success': True, 'message': '差分层已删除'}), 200
    return jsonify({'success': False, 'message': '差分层不存在或删除失败'}), 404


'''
    3.场景管理
'''


@project.route('/scenes/<int:project_id>', methods=['GET'])
def get_scenes(project_id):
    """
    根据项目id获取当前项目的所有场景
    """
    try:
        scenes = get_project_scenes(project_id)
        translations = _scene_translations_of([s.scene_id for s in scenes])
        return jsonify({
            'success': True,
            'data': [{
                'project_id': s.project_id,
                'scene_id': s.scene_id,
                'title': s.title,
                'background_url': s.background_url,
                'music_url': s.music_url,
                'description': s.description,
                'translations': translations.get(int(s.scene_id), {}),
                'order_num': s.order_num,
                'created_at': s.created_at.isoformat()
            } for s in scenes]
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'获取场景失败: {str(e)}'
        }), 500


@project.route('/scene/<int:scene_id>', methods=['GET'])
def get_scene(scene_id):
    """
    根据场景ID获取场景详情
    :param scene_id: 场景ID
    :return: JSON响应
    """
    try:
        scene = get_scene_by_id(scene_id)
        # print(scene)
        if not scene:
            return jsonify({
                'success': False,
                'message': '场景不存在'
            }), 404

        return jsonify({
            'success': True,
            'data': {
                'scene_id': scene.scene_id,
                'project_id': scene.project_id,
                'title': scene.title,
                'description': scene.description,
                'translations': _scene_translations_of([scene.scene_id]).get(int(scene.scene_id), {}),
                'background_url': scene.background_url,
                'music_url': scene.music_url,
                'order_num': scene.order_num,
                'created_at': scene.created_at.isoformat()
            }
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'获取场景失败: {str(e)}'
        }), 500


@project.route('/scene/<int:scene_id>', methods=['PUT'])
def update_scene_settings(scene_id):
    """
    更新场景设置
    :param scene_id: 场景ID
    :return: JSON响应
    """
    try:
        data = request.get_json(silent=True) or {}
        existing_scene = db.session.get(Scene, scene_id)
        if not existing_scene:
            return jsonify({'success': False, 'message': f'场景不存在: {scene_id}'}), 404
        _, err = _require_owned_project(existing_scene.project_id)
        if err:
            return err
        # 只更新请求里出现的字段，避免旧接口把未传的标题/背景清空
        editable = ('title', 'description', 'background_url', 'music_url')
        updates = {key: data.get(key) for key in editable if key in data}
        if not updates:
            return jsonify({'success': False, 'message': '没有需要更新的字段'}), 400
        scene, error = update_scene(scene_id, **updates)

        if error:
            status_code = 404 if error == '场景不存在' else 500
            return jsonify({
                'success': False,
                'message': error
            }), status_code

        return jsonify({
            'success': True,
            'data': {
                'scene_id': scene.scene_id,
                'project_id': scene.project_id,
                'title': scene.title,
                'description': scene.description,
                'translations': _scene_translations_of([scene.scene_id]).get(int(scene.scene_id), {}),
                'background_url': scene.background_url,
                'music_url': scene.music_url,
                'order_num': scene.order_num
            }
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'更新场景失败: {str(e)}'
        }), 500


@project.route('/scenes', methods=['POST'])
def create_scene():
    """
    创建新场景
    """
    try:
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({'success': False, 'message': '无效的请求数据'}), 400

        # 验证必填字段
        required_fields = ['project_id', 'title', 'order_num']
        for field in required_fields:
            if field not in data:
                return jsonify({
                    'success': False,
                    'message': f'缺少必填字段: {field}'
                }), 400

        _, err = _require_owned_project(data.get('project_id'))
        if err:
            return err

        scene = create_new_scene(
            project_id=data['project_id'],
            title=data['title'],
            background_url=data.get('background_url', ''),
            music_url=data.get('music_url', ''),
            description=data.get('description', ''),
            order_num=data['order_num']
        )

        return jsonify({
            'success': True,
            'data': {
                'project_id': scene.project_id,
                'scene_id': scene.scene_id,
                'title': scene.title,
                'background_url': scene.background_url,
                'music_url': scene.music_url,
                'description': scene.description,
                'order_num': scene.order_num,
                'created_at': scene.created_at.isoformat()
            }
        }), 201
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'创建场景失败: {str(e)}'
        }), 500


@project.route('/scenes/<int:scene_id>', methods=['PUT'])
def update_scene_api(scene_id):
    """
    更新场景信息
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': '无效的请求数据'}), 400

        # 检查场景是否存在
        existing_scene = get_scene_by_id(scene_id)
        if not existing_scene:
            return jsonify({
                'success': False,
                'message': f'场景不存在: {scene_id}'
            }), 404

        _, err = _require_owned_project(existing_scene.project_id)
        if err:
            return err

        # 只要求「至少传一个可更新字段」，不再强制 title + order_num，
        # 这样前端拖拽排序时只发 {order_num} 也不会把背景图/音乐覆盖掉（P0-3）
        allowed = ('title', 'order_num', 'background_url', 'music_url', 'description')
        if not any(k in data for k in allowed):
            return jsonify({
                'success': False,
                'message': '没有需要更新的字段'
            }), 400

        scene = update_existing_scene(
            scene_id=scene_id,
            title=data.get('title'),
            background_url=data['background_url'] if 'background_url' in data else _UNSET,
            music_url=data['music_url'] if 'music_url' in data else _UNSET,
            description=data['description'] if 'description' in data else _UNSET,
            order_num=data.get('order_num')
        )

        return jsonify({
            'success': True,
            'data': {
                'project_id': scene.project_id,
                'scene_id': scene.scene_id,
                'title': scene.title,
                'background_url': scene.background_url,
                'music_url': scene.music_url,
                'description': scene.description,
                'order_num': scene.order_num,
                'created_at': scene.created_at.isoformat()
            }
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'更新场景失败: {str(e)}'
        }), 500


@project.route('/scenes/upload', methods=['POST'])
def upload_scene_file():
    """
    上传场景相关文件（背景图片或音乐）
    """
    err = _guard_write_scope()
    if err:
        return err
    # 检查是否有文件上传
    if 'file' not in request.files:
        return jsonify({
            'success': False,
            'error': '未找到上传的文件'
        }), 400

    file = request.files['file']
    project_id = request.form.get('project_id')
    file_type = request.form.get('file_type')

    # 验证参数
    if not project_id or not file_type or file_type not in ['image', 'audio', 'voice']:
        return jsonify({
            'success': False,
            'error': '无效的参数'
        }), 400

    try:
        # 保存文件
        file_path = save_uploaded_file(file, project_id)

        if not file_path:
            return jsonify({
                'success': False,
                'error': '文件上传失败，不支持的文件类型或保存错误'
            }), 400

        return jsonify({
            'success': True,
            'data': {
                'url': file_path,
                'filename': file.filename
            }
        })
    except Exception as e:
        print(f"文件上传失败: {e}")
        return jsonify({
            'success': False,
            'error': '文件上传失败'
        }), 500


@project.route('/scenes/<int:scene_id>', methods=['DELETE'])
def delete_scene(scene_id):
    """
    删除场景
    """
    try:
        # 检查场景是否存在
        existing_scene = get_scene_by_id(scene_id)
        if not existing_scene:
            return jsonify({
                'success': False,
                'message': f'场景不存在: {scene_id}'
            }), 404

        _, err = _require_owned_project(existing_scene.project_id)
        if err:
            return err

        delete_scene_by_id(scene_id)

        return jsonify({
            'success': True,
            'message': f'场景 {scene_id} 已成功删除'
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'删除场景失败: {str(e)}'
        }), 500


'''
    4.对话管理
'''


@project.route('/scenes/<int:scene_id>/duplicate', methods=['POST'])
def duplicate_scene_api(scene_id):
    """深拷贝场景：场景 + 对话 + 分支 + 数值变化 + 演出指令。"""
    scene = db.session.get(Scene, scene_id)
    if not scene:
        return jsonify({'success': False, 'message': '场景不存在'}), 404
    _, err = _owned_project(scene.project_id, ROLE_EDITOR)
    if err:
        return err
    try:
        new_scene = duplicate_scene(scene_id)
        return jsonify({
            'success': True,
            'data': {
                'scene_id': new_scene.scene_id,
                'project_id': new_scene.project_id,
                'title': new_scene.title,
                'background_url': new_scene.background_url,
                'music_url': new_scene.music_url,
                'description': new_scene.description,
                'order_num': new_scene.order_num,
            }
        }), 201
    except Exception as e:
        return jsonify({'success': False, 'message': f'复制场景失败: {str(e)}'}), 500


@project.route('/dialogues/<int:scene_id>', methods=['GET'])
def get_dialogues(scene_id):
    """
        根据场景id获取当前场景下所有对话
    """
    dialogues = get_dialogue_by_sceneId(scene_id)
    avatar_ids = {d.avatar_id for d in dialogues if d.avatar_id is not None}

    avatars = CharacterAvatar.query.filter(CharacterAvatar.avatar_id.in_(avatar_ids)).all()
    avatar_map = {a.avatar_id: a.avatar_type for a in avatars}
    translations = _translations_of([d.content_id for d in dialogues])

    return jsonify({
        'success': True,
        'data': [{
            'content_id': d.content_id,
            'project_id': d.project_id,
            'scene_id': d.scene_id,
            'content_type': d.content_type,
            'content_text': d.content_text,
            'translations': translations.get(int(d.content_id), {}),
            'review': review_status(d.review_sources),
            'emotion': d.emotion,
            'branch_condition': d.branch_condition,
            'voice_url': d.voice_url,
            'character_id': d.character_id,
            'avatar_id': d.avatar_id,
            'order_num': d.order_num,
        } for d in dialogues]
    })


@project.route('/emotions/auto_tag', methods=['POST'])
def auto_tag_emotions():
    """
    配音导演：按台词文本规则推断情绪。

    入参：{ project_id, items: [{ index?, content_id?, text }] }
    返回：{ success, data: [{ index, content_id, emotion, reason, confidence }] }
    只给建议，不写库，由作者确认后再保存。
    """
    data = request.json if isinstance(request.json, dict) else {}
    _, err = _require_owned_project(data.get('project_id'))
    if err:
        return err
    items = data.get('items')
    if not isinstance(items, list) or not items:
        return jsonify({'success': False, 'message': '缺少待标注的台词'}), 400
    if len(items) > 500:
        return jsonify({'success': False, 'message': '单次最多标注 500 条台词'}), 400

    suggestions = []
    for i, item in enumerate(items):
        item = item if isinstance(item, dict) else {}
        emotion, reason, confidence = detect_dialogue_emotion(item.get('text'))
        suggestions.append({
            'index': item.get('index', i),
            'content_id': item.get('content_id'),
            'emotion': emotion,
            'reason': reason,
            'confidence': confidence,
        })
    return jsonify({'success': True, 'data': suggestions})


@project.route('/dialogues', methods=['POST'])
def create_dialogue():
    """
    创建新对话
    :return: JSON响应
    """
    try:
        data = request.json
        if not isinstance(data, dict):
            return jsonify({'success': False, 'message': '无效的请求数据'}), 400
        _, err = _require_owned_project(data.get('project_id'))
        if err:
            return err
        dialogue, error = save_dialogue(data)

        if error:
            status_code = 500 if error.startswith('保存对话失败') else 400
            return jsonify({
                'success': False,
                'message': error
            }), status_code

        # 获取头像类型
        avatar_type = None
        if dialogue.avatar_id:
            avatar = db.session.get(CharacterAvatar, dialogue.avatar_id)
            if avatar:
                avatar_type = avatar.avatar_type

        return jsonify({
            'success': True,
            'data': {
                'content_id': dialogue.content_id,
                'project_id': dialogue.project_id,
                'scene_id': dialogue.scene_id,
                'content_type': dialogue.content_type,
                'content_text': dialogue.content_text,
                'translations': _translations_of([dialogue.content_id]).get(int(dialogue.content_id), {}),
                'emotion': dialogue.emotion,
                'branch_condition': dialogue.branch_condition,
                'voice_url': dialogue.voice_url,
                'review': review_status(dialogue.review_sources),
                'character_id': dialogue.character_id,
                'avatar_id': dialogue.avatar_id,
                'avatar_type': avatar_type,
                'order_num': dialogue.order_num,
            }
        }), 201
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'创建对话失败: {str(e)}'
        }), 500


@project.route('/dialogues/<int:content_id>/confirm_voice', methods=['PUT'])
def confirm_voice(content_id):
    """只确认作者实际核对过的文本和音频，不能误确认另一窗口的新稿。"""
    row = (ScriptContent.query.filter_by(content_id=content_id)
           .populate_existing().with_for_update().first_or_404())
    _, err = _require_owned_project(row.project_id)
    if err:
        return err
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get('source_text'), str) or not data.get('voice_url'):
        return jsonify(success=False, message='请提供核对过的原文和配音地址'), 400
    if data['source_text'] != row.content_text or data['voice_url'] != row.voice_url:
        return jsonify(success=False, message='原文或配音已变化，请保存或重新载入后核对'), 409
    mark_reviewed(row, 'voice')
    status = review_status(row.review_sources)
    db.session.commit()
    return jsonify(success=True, data={'review': status})


@project.route('/dialogues/<int:content_id>', methods=['PUT'])
def update_dialogue(content_id):
    """
    更新对话
    :param content_id: 对话ID
    :return: JSON响应
    """
    try:
        data = request.json
        if not isinstance(data, dict):
            return jsonify({'success': False, 'message': '无效的请求数据'}), 400
        existing = (ScriptContent.query.filter_by(content_id=content_id)
                    .populate_existing().with_for_update().first())
        if not existing:
            return jsonify({'success': False, 'message': '对话不存在'}), 404
        _, err = _require_owned_project(existing.project_id)
        if err:
            return err
        try:
            payload_project = int(data.get('project_id') or existing.project_id)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': '无效的项目ID'}), 400
        if payload_project != int(existing.project_id):
            return jsonify({'success': False, 'message': '不能把台词移动到其他项目'}), 400
        try:
            payload_scene = int(data.get('scene_id'))
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': '无效的场景ID'}), 400
        scene_row = db.session.get(Scene, payload_scene)
        if not scene_row or int(scene_row.project_id) != int(existing.project_id):
            return jsonify({'success': False, 'message': '场景不属于当前项目'}), 400
        if data.get('base') is not None:
            try:
                use_remote_line(existing, data['base'], None, '该台词')
            except ValueError as exc:
                return jsonify(success=False, message=str(exc)), 400
            except EditConflict as exc:
                db.session.rollback()
                return jsonify(success=False, message=str(exc)), 409
        dialogue, error = save_dialogue(data, content_id)

        if error:
            status_code = 500 if error.startswith('保存对话失败') else 400
            if error == '对话不存在':
                status_code = 404
            return jsonify({
                'success': False,
                'message': error
            }), status_code

        # 获取头像类型
        avatar_type = None
        if dialogue.avatar_id:
            avatar = db.session.get(CharacterAvatar, dialogue.avatar_id)
            if avatar:
                avatar_type = avatar.avatar_type

        return jsonify({
            'success': True,
            'data': {
                'content_id': dialogue.content_id,
                'project_id': dialogue.project_id,
                'scene_id': dialogue.scene_id,
                'content_type': dialogue.content_type,
                'content_text': dialogue.content_text,
                'translations': _translations_of([dialogue.content_id]).get(int(dialogue.content_id), {}),
                'emotion': dialogue.emotion,
                'branch_condition': dialogue.branch_condition,
                'voice_url': dialogue.voice_url,
                'review': review_status(dialogue.review_sources),
                'character_id': dialogue.character_id,
                'avatar_id': dialogue.avatar_id,
                'avatar_type': avatar_type,
                'order_num': dialogue.order_num,
            }
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'更新对话失败: {str(e)}'
        }), 500


@project.route('/dialogues/<int:content_id>', methods=['DELETE'])
def delete_dialogue_api(content_id):
    """
    删除对话
    :param content_id: 对话ID
    :return: JSON响应
    """
    try:
        existing = db.session.get(ScriptContent, content_id)
        if not existing:
            return jsonify({'success': False, 'message': '对话不存在'}), 404
        _, err = _require_owned_project(existing.project_id)
        if err:
            return err
        success, error = delete_dialogue(content_id)
        if not success:
            status_code = 404 if error == '对话不存在' else 500
            return jsonify({
                'success': False,
                'message': error
            }), status_code

        return jsonify({
            'success': True,
            'message': '对话已成功删除'
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'删除对话失败: {str(e)}'
        }), 500


@project.route('/dialogues/reorder/<int:scene_id>', methods=['POST'])
def reorder_dialogues_api(scene_id):
    """
    重新排序指定场景下的对话

    请求体格式:
    {
        "ordered_content_ids": [1, 3, 2, 4]  # 按新顺序排列的对话ID列表
    }
    """
    try:
        data = request.json

        # 验证请求数据
        if not data or 'ordered_content_ids' not in data:
            return jsonify({
                'success': False,
                'message': '缺少必要参数: ordered_content_ids'
            }), 400

        if not isinstance(data['ordered_content_ids'], list):
            return jsonify({
                'success': False,
                'message': 'ordered_content_ids必须是数组'
            }), 400

        scene = get_scene_by_id(scene_id)
        if not scene:
            return jsonify({'success': False, 'message': f'场景不存在: {scene_id}'}), 404
        _, err = _require_owned_project(scene.project_id)
        if err:
            return err

        if 'base' in data:
            base = data['base']
            current = (ScriptContent.query.filter_by(scene_id=scene_id)
                       .populate_existing().with_for_update().all())
            if not isinstance(base, dict) or any(
                    not isinstance(base.get(str(row.content_id)), dict)
                    or not isinstance(base[str(row.content_id)].get('line'), dict)
                    or base[str(row.content_id)]['line'].get('order_num') != row.order_num
                    for row in current):
                return jsonify(success=False, message='其他窗口已修改台词顺序，请重新载入场景'), 409
        # 调用业务函数处理排序
        success, error = reorder_dialogues(scene_id, data['ordered_content_ids'])
        if not success:
            return jsonify({
                'success': False,
                'message': error
            }), 400

        # 排序成功后返回更新后的对话列表
        updated_dialogues = get_dialogue_by_sceneId(scene_id)
        avatar_ids = {d.avatar_id for d in updated_dialogues if d.avatar_id is not None}
        avatars = CharacterAvatar.query.filter(CharacterAvatar.avatar_id.in_(avatar_ids)).all()
        avatar_map = {a.avatar_id: a.avatar_type for a in avatars}

        return jsonify({
            'success': True,
            'message': '对话排序已更新',
            'data': [{
                'content_id': d.content_id,
                'project_id': d.project_id,
                'scene_id': d.scene_id,
                'content_type': d.content_type,
                'content_text': d.content_text,
                'emotion': d.emotion,
                'voice_url': d.voice_url,
                'character_id': d.character_id,
                'avatar_type': avatar_map.get(d.avatar_id),
                'order_num': d.order_num,
            } for d in updated_dialogues]
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'处理排序请求失败: {str(e)}'
        }), 500
