# -*- coding: utf-8 -*-
"""
玩家存档（云端）：多存档位 + 自动存档。

- slot = 0：自动存档
- slot = 1..3：手动存档
- 每个 (user_id, project_id, slot) 唯一；保存时 upsert

state_json 由播放器决定，当前包含：
  { scene_id, content_id, sceneIndex, dialogueIndex, historyDialogues, variables, savedAt }
"""
import json
from collections import defaultdict

from flask import jsonify, request

from .. import db
from ..models import SaveSlot, Scene, ScriptContent, User
from ..security import current_user_id
from . import project
from .published import progress_mode
from .permissions import (  # noqa: F401  兼容既有 import：多个模块从这里取这两个 helper
    ROLE_EDITOR,
    _owned_project,
    _readable_project,
)

MAX_MANUAL_SLOT = 3
MAX_STATE_BYTES = 512 * 1024


def _slot_summary(row):
    state = row.state_json if isinstance(row.state_json, dict) else {}

    # 旧档可能写入了多语言对象或无效的缩略图值。跳过异常元数据，仍允许读取原档。
    def text(key, limit):
        value = state.get(key)
        return value[:limit] if isinstance(value, str) and value else None

    return {
        'slot': row.slot,
        'summary': row.summary or '',
        'updated_at': row.updated_at.isoformat() if row.updated_at else None,
        # 存档画面缩略图：当前场景背景地址（旧存档可能没有该字段）
        'thumbnail_url': text('thumbnail_url', 255),
        'scene_title': text('scene_title', 100),
        # 场景 ID 用于存档列表按当前阅读语言实时显示场景译名
        'scene_id': state.get('scene_id'),
    }


@project.route('/saves/<int:project_id>', methods=['GET'])
def list_saves(project_id):
    """列出当前用户在该项目的所有存档位（不含 state，减小响应体）。"""
    _, err = _readable_project(project_id)
    if err:
        return err

    uid = current_user_id()
    mode = progress_mode(project_id, uid)
    rows = (SaveSlot.query
            .filter_by(user_id=uid, project_id=project_id, play_mode=mode)
            .order_by(SaveSlot.slot.asc())
            .all())
    return jsonify({'success': True, 'data': [_slot_summary(r) for r in rows]})


@project.route('/saves/<int:project_id>/<int:slot>', methods=['GET'])
def load_save(project_id, slot):
    """读取指定存档位的完整快照。"""
    _, err = _readable_project(project_id)
    if err:
        return err

    uid = current_user_id()
    mode = progress_mode(project_id, uid)
    row = SaveSlot.query.filter_by(user_id=uid, project_id=project_id, play_mode=mode, slot=slot).first()
    if not row:
        return jsonify({'success': False, 'message': '存档不存在'}), 404

    return jsonify({
        'success': True,
        'data': {
            **_slot_summary(row),
            'state': row.state_json,
        },
    })


@project.route('/saves/<int:project_id>/<int:slot>', methods=['PUT'])
def upsert_save(project_id, slot):
    """写入/覆盖存档。slot=0 为自动存档，1-3 为手动存档。"""
    _, err = _readable_project(project_id)
    if err:
        return err

    if slot < 0 or slot > MAX_MANUAL_SLOT:
        return jsonify({'success': False, 'message': f'存档位必须在 0~{MAX_MANUAL_SLOT} 之间'}), 400

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'message': '请提交存档对象'}), 400
    state = data.get('state')
    if not isinstance(state, dict):
        return jsonify({'success': False, 'message': 'state 必须是对象'}), 400

    raw = json.dumps(state, ensure_ascii=False)
    if len(raw.encode('utf-8')) > MAX_STATE_BYTES:
        return jsonify({'success': False, 'message': '存档数据过大'}), 413

    summary = str(data.get('summary') or '')[:255]
    uid = current_user_id()
    mode = progress_mode(project_id, uid)

    row = SaveSlot.query.filter_by(user_id=uid, project_id=project_id, play_mode=mode, slot=slot).first()
    if row:
        row.state_json = state
        row.summary = summary
    else:
        row = SaveSlot(user_id=uid, project_id=project_id, play_mode=mode, slot=slot,
                       state_json=state, summary=summary)
        db.session.add(row)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'保存失败: {e}'}), 500

    return jsonify({'success': True, 'data': _slot_summary(row), 'message': '存档成功'})


@project.route('/saves/<int:project_id>/<int:slot>', methods=['DELETE'])
def delete_save(project_id, slot):
    """删除存档位。"""
    _, err = _readable_project(project_id)
    if err:
        return err

    uid = current_user_id()
    mode = progress_mode(project_id, uid)
    row = SaveSlot.query.filter_by(user_id=uid, project_id=project_id, play_mode=mode, slot=slot).first()
    if not row:
        return jsonify({'success': False, 'message': '存档不存在'}), 404

    db.session.delete(row)
    db.session.commit()
    return jsonify({'success': True, 'message': '存档已删除'})


# ==================== 存档检查器（作者侧） ====================
# 作者需要看到项目内所有玩家的存档，而不只是自己的。

def _scene_content_index(project_id):
    """按播放器同一排序返回场景列表与每个场景的节点列表。"""
    scenes = (Scene.query.filter_by(project_id=project_id)
              .order_by(Scene.order_num.asc(), Scene.scene_id.asc()).all())
    contents = (ScriptContent.query.filter_by(project_id=project_id)
                .order_by(ScriptContent.scene_id.asc(),
                          ScriptContent.order_num.asc(),
                          ScriptContent.content_id.asc()).all())
    by_scene = defaultdict(list)
    for c in contents:
        by_scene[int(c.scene_id)].append(c)
    scene_positions = {s.scene_id: i for i, s in enumerate(scenes)}
    nodes_by_id = {c.content_id: c for c in contents}
    return scenes, by_scene, scene_positions, nodes_by_id


def _resolve_save_state(state, index):
    """与播放器一致，先找台词 ID，再找原场景。只有未记录 ID 的旧档依赖场景序号。"""
    scenes, by_scene, scene_positions, nodes_by_id = index
    state = state if isinstance(state, dict) else {}

    def number(key):
        try:
            return int(state.get(key) or 0)
        except (TypeError, ValueError, OverflowError):
            return 0

    cid, sid = number('content_id'), number('scene_id')
    node = nodes_by_id.get(cid)
    if node is not None:
        scene_index = scene_positions.get(node.scene_id, -1)
    elif sid or cid:
        scene_index = scene_positions.get(sid, -1)
    else:
        scene_index = number('sceneIndex')
    scene = scenes[scene_index] if 0 <= scene_index < len(scenes) else None
    if scene and node is None:
        nodes = by_scene.get(scene.scene_id, [])
        position = number('dialogueIndex')
        if sid and nodes:
            position = min(max(position, 0), len(nodes) - 1)
        if 0 <= position < len(nodes):
            node = nodes[position]

    return {
        'scene_id': int(scene.scene_id) if scene else None,
        'content_id': int(node.content_id) if node else None,
        'scene_order': scene_index + 1 if scene else None,
        'resolved_scene_title': scene.title if scene else None,
        'content_text': (node.content_text or '')[:120] if node else None,
    }


def _inspector_item(row, username, scene_ctx):
    state = row.state_json if isinstance(row.state_json, dict) else {}
    variables = state.get('variables') if isinstance(state.get('variables'), dict) else {}
    history = state.get('historyDialogues')
    # 播放器快照里用的是 triggeredEndings（驼峰），兼容旧字段 triggered_endings
    endings = state.get('triggered_endings')
    if not isinstance(endings, list):
        endings = state.get('triggeredEndings')
    return {
        **_slot_summary(row),
        'save_id': int(row.save_id),
        'user_id': int(row.user_id),
        'username': username or f'用户 {row.user_id}',
        'slot_label': '自动存档' if int(row.slot) == 0 else f'存档位 {row.slot}',
        **scene_ctx,
        'variables_count': len(variables),
        'history_count': len(history) if isinstance(history, list) else 0,
        'playthrough': state.get('playthrough') or 1,
        'triggered_endings': endings if isinstance(endings, list) else [],
    }


def _find_save(project_id, user_id, slot):
    return SaveSlot.query.filter_by(
        project_id=project_id, user_id=user_id, slot=slot, play_mode='reader'
    ).first()


@project.route('/save_inspector/<int:project_id>', methods=['GET'])
def list_project_saves(project_id):
    """作者查看项目内所有玩家存档（按最近更新倒序）。"""
    _, err = _owned_project(project_id, ROLE_EDITOR)
    if err:
        return err

    rows = (db.session.query(SaveSlot, User.username)
            .outerjoin(User, SaveSlot.user_id == User.user_id)
            .filter(SaveSlot.project_id == project_id, SaveSlot.play_mode == 'reader')
            .order_by(SaveSlot.updated_at.desc())
            .all())
    index = _scene_content_index(project_id)

    items = [
        _inspector_item(row, username, _resolve_save_state(row.state_json, index))
        for row, username in rows
    ]
    players = len({item['user_id'] for item in items})
    return jsonify({
        'success': True,
        'data': {
            'total': len(items),
            'players': players,
            'items': items,
        },
    })


@project.route('/save_inspector/<int:project_id>/<int:user_id>/<int:slot>', methods=['GET'])
def load_project_save(project_id, user_id, slot):
    """作者读取任意玩家存档的完整快照。"""
    _, err = _owned_project(project_id, ROLE_EDITOR)
    if err:
        return err

    row = _find_save(project_id, user_id, slot)
    if not row:
        return jsonify({'success': False, 'message': '存档不存在'}), 404

    index = _scene_content_index(project_id)
    username = db.session.get(User, user_id)
    item = _inspector_item(
        row,
        username.username if username else '',
        _resolve_save_state(row.state_json, index),
    )
    return jsonify({
        'success': True,
        'data': {**item, 'state': row.state_json},
    })


@project.route('/save_inspector/<int:project_id>/<int:user_id>/<int:slot>', methods=['DELETE'])
def delete_project_save(project_id, user_id, slot):
    """作者删除任意玩家的存档位。"""
    _, err = _owned_project(project_id, ROLE_EDITOR)
    if err:
        return err

    row = _find_save(project_id, user_id, slot)
    if not row:
        return jsonify({'success': False, 'message': '存档不存在'}), 404

    db.session.delete(row)
    db.session.commit()
    return jsonify({'success': True, 'message': '存档已删除'})
