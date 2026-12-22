# -*- coding=utf-8 -*-
"""素材体检：把项目里所有「指向素材」的字段收拢起来，逐条核对磁盘上是否真的存在。

为什么要单独做：
- 上传的背景/音乐/立绘/配音都是**项目本地文件**（/static/project/<pid>/...），
  它们不落在 market_resources 上，所以不会进 resource_references 引用表；
- 市场素材（CG 或手动引用）才有 resource_references 记录，需要单独看引用数与文件状态。

因此这里做两件事：
1. 扫描项目内全部素材字段（场景背景/音乐、立绘、配音、CG、演出指令、封面），
   把 `/static/...` 映射到磁盘路径并判断存在性，列出缺失项；
2. 汇总该项目引用的市场素材（含引用计数），并给出文件状态。

路由：GET /project/assets/check/<project_id>（项目成员可读）
"""
import os
import shutil
from collections import Counter
from uuid import uuid4

from flask import jsonify, request
from sqlalchemy import func
from werkzeug.utils import secure_filename

from .. import db
from ..models import Character, CharacterAvatar, CharacterAvatarLayer, Scene, ScriptContent, BranchPath, \
    ProjectCG, ContentDirective, MarketResource, ResourceReference, AIGeneration
from ..security import current_user_id
from . import project
from .asset_files import directive_urls, local_path, media_folder, referenced_files
from .asset_inspection import asset_key, duplicate_report, inspect_asset, local_file
from .asset_repair import AssetError, prepare_target, relink, store_upload
from .permissions import ROLE_EDITOR, can_manage, can_write, resolve_project_role
from .save_views import _owned_project

# app/static 的绝对路径：不依赖进程工作目录
STATIC_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static')

# 素材类型的中文名，前端直接展示
KIND_LABELS = {
    'cover': '项目封面',
    'background': '场景背景',
    'music': '场景音乐',
    'avatar': '角色立绘',
    'voice': '节点配音',
    'cg': 'CG 图片',
    'directive': '演出素材',
    'choice': '选项配图',
    'unreferenced': '未引用文件',
}


def _disk_path(url):
    """把落库的 URL 映射为磁盘路径；外链（http/https）返回 None。"""
    return local_file(STATIC_ROOT, url)


def _status_of(url):
    """ok / missing / external。"""
    return inspect_asset(STATIC_ROOT, url)['status']


def _collect_items(project_row):
    """收拢项目内全部素材字段：[(kind, 位置说明, url, 定位信息)]。"""
    project_id = project_row.project_id
    items = []

    def add(kind, where, url, **extra):
        if not url:
            return
        row = {'kind': kind, 'kind_label': KIND_LABELS.get(kind, kind),
               'where': where, 'url': url}
        row.update(extra)
        items.append(row)

    add('cover', '项目封面', project_row.cover_url)

    for s in Scene.query.filter_by(project_id=project_id).order_by(Scene.order_num).all():
        add('background', f'场景「{s.title}」背景', s.background_url, scene_id=s.scene_id)
        add('music', f'场景「{s.title}」音乐', s.music_url, scene_id=s.scene_id)

    avatar_names = {}
    avatars = (db.session.query(CharacterAvatar, Character.name)
               .join(Character, CharacterAvatar.character_id == Character.character_id)
               .filter(Character.project_id == project_id)
               .order_by(CharacterAvatar.character_id, CharacterAvatar.avatar_id))
    for a, name in avatars:
        avatar_names[a.avatar_id] = name
        add('avatar', f'角色「{name}」立绘（{a.avatar_type}）', a.image_url,
            character_id=a.character_id, avatar_id=a.avatar_id)

    if avatar_names:
        for layer in CharacterAvatarLayer.query.filter(CharacterAvatarLayer.avatar_id.in_(avatar_names)):
            add('avatar', f'角色「{avatar_names[layer.avatar_id]}」差分层（{layer.layer_name or layer.layer_id}）',
                layer.image_url, avatar_id=layer.avatar_id, layer_id=layer.layer_id)

    lines = (db.session.query(ScriptContent.content_id, ScriptContent.scene_id, ScriptContent.voice_url)
             .filter(ScriptContent.project_id == project_id))
    node_scenes = {}
    for cid, sid, voice in lines:
        node_scenes[cid] = sid
        add('voice', f'节点 #{cid} 配音', voice, content_id=cid, scene_id=sid)

    for cg in ProjectCG.query.filter_by(project_id=project_id).all():
        add('cg', f'CG「{cg.title}」', cg.image_url, cg_id=cg.cg_id)

    for b in BranchPath.query.filter_by(project_id=project_id).all():
        add('choice', f'选项配图（节点 #{b.source_content_id}）', b.image_url,
            path_id=b.path_id, content_id=b.source_content_id, scene_id=node_scenes.get(b.source_content_id))

    for d in ContentDirective.query.filter_by(project_id=project_id).all():
        for url in directive_urls(d.payload):
            add('directive', f'演出指令 #{d.directive_id}（{d.directive_type}）',
                url, directive_id=d.directive_id, content_id=d.content_id, scene_id=node_scenes.get(d.content_id))

    return items


def _collect_unreferenced(project_id, known_urls):
    """项目素材目录里存在、但没有被任何字段引用的文件（市场入库/手工上传后可见）。"""
    root = os.path.join(STATIC_ROOT, 'project', str(project_id))
    if not os.path.isdir(root) or os.path.realpath(root) != os.path.abspath(root):
        return []

    out = []
    for dirpath, _, filenames in os.walk(root):
        for fn in filenames:
            if fn.startswith('.'):
                continue
            asset_kind = media_folder(os.path.splitext(fn)[1])
            if asset_kind not in ('image', 'audio'):
                continue
            full = os.path.join(dirpath, fn)
            url = '/static/' + os.path.relpath(full, STATIC_ROOT).replace('\\', '/')
            if url in known_urls or _status_of(url) != 'ok':
                continue
            out.append({
                'kind': 'unreferenced',
                'kind_label': KIND_LABELS['unreferenced'],
                'asset_kind': asset_kind,
                'where': '未引用文件',
                'url': url,
                'status': 'ok',
            })
    if out:
        # 仍由历史版本或导入副本使用的原图不属于“未引用文件”。
        try:
            keep = referenced_files(f'project/{project_id}/')
        except (ValueError, AttributeError, TypeError):
            # 损坏的旧快照无法排除引用时，仍可检查草稿，但不宣称存在可清理文件。
            return []
        out = [it for it in out if local_path(it['url']) not in keep]
    out.sort(key=lambda x: x['url'])
    return out


def _collect_market_references(project_id):
    """该项目引用的市场素材 + 引用数 + 文件状态。"""
    rows = (db.session.query(ResourceReference, MarketResource)
            .join(MarketResource, MarketResource.resource_id == ResourceReference.resource_id)
            .filter(ResourceReference.project_id == project_id).all())
    ids = {res.resource_id for _, res in rows}
    counts = dict(db.session.query(ResourceReference.resource_id, func.count())
                  .filter(ResourceReference.resource_id.in_(ids))
                  .group_by(ResourceReference.resource_id).all()) if ids else {}
    out = []
    for ref, res in rows:
        out.append({
            'reference_id': ref.reference_id,
            'resource_id': res.resource_id,
            'title': res.title,
            'resource_type': res.resource_type,
            'file_url': res.file_url,
            'status': _status_of(res.file_url),
            'reference_count': counts.get(res.resource_id, 0),
        })
    return out


def _inventory(row):
    items = _collect_items(row)
    usage = Counter(asset_key(it['url']) for it in items)
    items.extend(_collect_unreferenced(row.project_id, usage))
    role = resolve_project_role(row, current_user_id())
    editable = can_write(role)
    # 封面可能和背景、立绘共用文件；合并操作会同时改动所有位置。
    protected = asset_key(row.cover_url) if row.cover_url and not can_manage(role) else None
    for item in items:
        key = asset_key(item['url'])
        item.update(key=key, usage_count=usage[key],
                    can_change=editable and key != protected and usage[key] > 0)
    return items


def _inspect_items(items):
    """同一地址可能用于数百条台词，每次检查只读取一遍文件状态。"""
    checked = {}
    for item in items:
        key = item.get('key') or asset_key(item['url'])
        if key not in checked:
            checked[key] = inspect_asset(STATIC_ROOT, item['url'])
        item.update(checked[key])
        yield item


@project.route('/assets/duplicates/<int:project_id>', methods=['GET'])
def check_duplicates(project_id):
    row, err = _owned_project(project_id)
    if err:
        return err
    return jsonify(success=True, data=duplicate_report(STATIC_ROOT, project_id, _inventory(row)))


@project.route('/assets/check/<int:project_id>', methods=['GET'])
def check_project_assets(project_id):
    """素材体检：返回缺失素材清单与市场素材引用情况。"""
    row, err = _owned_project(project_id)
    if err:
        return err

    items = _inventory(row)
    missing = []
    ok_count = 0
    external_count = 0
    for it in _inspect_items(items):
        status = it['status']
        if status == 'ok':
            ok_count += 1
        elif status == 'external':
            external_count += 1
        else:
            missing.append(it)

    market = _collect_market_references(project_id)
    market_missing = [m for m in market if m['status'] == 'missing']

    return jsonify({
        'success': True,
        'data': {
            'project_id': project_id,
            'title': row.title,
            'total': len(items),
            'ok_count': ok_count,
            'external_count': external_count,
            'missing_count': len(missing),
            'healthy': not missing and not market_missing,
            'missing': missing,
            'items': items,
            'unreferenced_count': sum(it['kind'] == 'unreferenced' for it in items),
            'market_references': market,
            'market_missing': market_missing,
        },
    })


@project.errorhandler(AssetError)
def _asset_error(error):
    db.session.rollback()
    return jsonify(success=False, message=str(error)), error.status


@project.route('/assets/relink/<int:project_id>', methods=['POST'])
def relink_project_asset(project_id):
    """将失效或重复的草稿引用指向素材库里已有的文件。"""
    row, err = _owned_project(project_id, ROLE_EDITOR)
    if err:
        return err
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise AssetError('请选择要修复的素材')
    mode = data.get('mode')
    items = _inventory(row)
    target = prepare_target(row, current_user_id(), str(data.get('target_url') or '').strip(),
                            items, data.get('usage_count'), missing_link=mode == 'missing')
    source = str(data.get('source_url') or '').strip()
    try:
        url = relink(STATIC_ROOT, target, source, items, mode)
    except OSError:
        raise AssetError('无法读取文件，请刷新素材库后重试', 409)
    return jsonify(success=True, data={'url': url, 'updated_count': target.count})


@project.route('/assets/replace/<int:project_id>', methods=['POST'])
def replace_project_asset(project_id):
    """
    替换草稿内所有使用该素材的位置，保留其他项目和历史版本的文件。

    仅在本项目目录补传或新建文件，旧副本引用原项目时也不会覆盖原文件。
    """
    row, err = _owned_project(project_id, ROLE_EDITOR)
    if err:
        return err

    url = str(request.form.get('url') or '').strip()
    file = request.files.get('file')
    if not url:
        return jsonify({'success': False, 'message': '缺少素材地址'}), 400
    if not file or not file.filename:
        return jsonify({'success': False, 'message': '请选择要上传的文件'}), 400

    target = prepare_target(row, current_user_id(), url, _collect_items(row), request.form.get('usage_count'))
    try:
        url = store_upload(STATIC_ROOT, target, file.stream, file.filename)
    except OSError:
        raise AssetError('写入素材失败，请检查磁盘和目录权限', 500)
    return jsonify(success=True, data={'url': url, 'updated_count': target.count}, message='素材已替换')


AI_ASSET_TYPES = {'image': 'image', 'music': 'music', 'voice': 'voice'}


@project.route('/assets/ai_history/<int:project_id>', methods=['GET'])
def ai_asset_history(project_id):
    """当前用户的 AI 生成历史（图片/音乐/配音），供素材库导入。"""
    _, err = _owned_project(project_id)
    if err:
        return err

    kind = str(request.args.get('kind') or 'image').strip().lower()
    gen_type = AI_ASSET_TYPES.get(kind, 'image')
    uid = current_user_id()

    rows = (AIGeneration.query
            .filter_by(user_id=uid, type=gen_type)
            .order_by(AIGeneration.created_at.desc())
            .limit(60)
            .all())

    items = []
    for r in rows:
        url = str(r.generated_text or '').strip()
        if not url.startswith('/static/'):
            continue
        items.append({
            'generation_id': r.generation_id,
            'url': url,
            'prompt': r.prompt_text or '',
            'status': _status_of(url),
            'created_at': r.created_at.isoformat() if r.created_at else None,
        })

    return jsonify({'success': True, 'data': {'kind': kind, 'items': items}})


@project.route('/assets/ai_import/<int:project_id>', methods=['POST'])
def import_ai_asset(project_id):
    """把 AI 历史文件复制到项目素材目录，替换当前草稿引用。"""
    row, err = _owned_project(project_id, ROLE_EDITOR)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    target_url = str(data.get('target_url') or '').strip()
    source_url = str(data.get('source_url') or '').strip()
    if not target_url or not source_url:
        return jsonify({'success': False, 'message': '缺少目标或来源地址'}), 400

    target = prepare_target(row, current_user_id(), target_url, _collect_items(row), data.get('usage_count'))
    source_path = _disk_path(source_url)
    if not source_path:
        return jsonify({'success': False, 'message': '来源必须是本机 AI 素材'}), 400

    uid = current_user_id()
    allowed_roots = [
        os.path.abspath(os.path.join(STATIC_ROOT, 'images', str(uid))),
        os.path.abspath(os.path.join(STATIC_ROOT, 'music', str(uid))),
        os.path.abspath(os.path.join(STATIC_ROOT, 'voice', str(uid))),
    ]
    source = os.path.abspath(source_path)
    if not any(source.startswith(root + os.sep) for root in allowed_roots):
        return jsonify({'success': False, 'message': '只能导入自己的 AI 生成素材'}), 403
    if not os.path.isfile(source):
        return jsonify({'success': False, 'message': 'AI 素材文件已丢失'}), 404

    try:
        with open(source, 'rb') as stream:
            target_url = store_upload(STATIC_ROOT, target, stream, source)
    except OSError as e:
        return jsonify({'success': False, 'message': f'复制失败：{e}'}), 500

    return jsonify({
        'success': True,
        'data': {'url': target_url, 'source_url': source_url, 'updated_count': target.count},
        'message': '已从 AI 历史导入',
    })


@project.route('/assets/market_import/<int:project_id>', methods=['POST'])
def import_market_asset(project_id):
    """素材工坊一键入库：把市场资源文件复制到当前项目素材目录。"""
    _, err = _owned_project(project_id, ROLE_EDITOR)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    try:
        resource_id = int(data.get('resource_id'))
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': '缺少有效的素材 ID'}), 400

    res = db.session.get(MarketResource, resource_id)
    if not res:
        return jsonify({'success': False, 'message': '素材不存在'}), 404

    source_path = _disk_path(res.file_url)
    if not source_path:
        return jsonify({'success': False, 'message': '仅支持导入本站素材'}), 400
    if _status_of(res.file_url) != 'ok':
        return jsonify({'success': False, 'message': '素材文件已丢失'}), 404

    ext = os.path.splitext(source_path)[1].lower().lstrip('.')
    sub_folder = media_folder('.' + ext)
    if sub_folder not in ('image', 'audio'):
        return jsonify({'success': False, 'message': '该素材格式不支持入库'}), 400

    base = secure_filename(os.path.splitext(os.path.basename(source_path))[0]) or 'asset'
    filename = f"{uuid4().hex}_{base}.{ext}"
    target_dir = os.path.join(STATIC_ROOT, 'project', str(project_id), sub_folder)
    target_path = os.path.join(target_dir, filename)

    try:
        os.makedirs(target_dir, exist_ok=True)
        shutil.copyfile(source_path, target_path)
    except OSError as e:
        return jsonify({'success': False, 'message': f'入库失败：{e}'}), 500

    url = '/static/project/{}/{}/{}'.format(project_id, sub_folder, filename)

    uid = current_user_id()
    existed = ResourceReference.query.filter_by(
        resource_id=resource_id, user_id=uid, project_id=project_id).first()
    if not existed:
        db.session.add(ResourceReference(
            resource_id=resource_id, user_id=uid, project_id=project_id))
    res.download_count = (res.download_count or 0) + 1
    db.session.commit()

    return jsonify({
        'success': True,
        'data': {'url': url, 'title': res.title, 'sub_folder': sub_folder},
        'message': '已入库到当前项目',
    })
