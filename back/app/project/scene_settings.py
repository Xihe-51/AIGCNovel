"""编辑器按字段合并场景设置。场景内容和剧情锁同事务提交，不接收排序号。"""
from flask import current_app, jsonify, request
from sqlalchemy.exc import SQLAlchemyError

from .. import db
from ..models import Scene, SceneLock
from . import project
from .branch_service import _normalize_conditions
from .permissions import ROLE_EDITOR
from .save_views import _owned_project

TEXT_FIELDS = ('title', 'description', 'background_url', 'music_url')
FIELDS = (*TEXT_FIELDS, 'lock')


def lock_group(raw):
    """单条条件和只有一个成员的条件组在编辑器中使用同一表示。"""
    if not raw:
        return None
    if 'variable' in raw:
        return {'mode': 'and', 'items': [raw]}
    return {'mode': raw.get('mode', 'and'), 'items': raw['items']} if raw.get('items') else None


def scene_lock_for_update(scene_id):
    return SceneLock.query.filter_by(scene_id=scene_id).populate_existing().with_for_update().first()


def write_scene_lock(scene, row, conditions):
    if conditions is None:
        if row:
            db.session.delete(row)
    elif row:
        row.conditions = conditions
    else:
        db.session.add(SceneLock(scene_id=scene.scene_id, project_id=scene.project_id, conditions=conditions))


def _read_request(body):
    if not isinstance(body, dict):
        raise ValueError('场景设置请求格式错误')
    base, changes = body.get('base'), body.get('changes')
    if not isinstance(base, dict) or set(base) != set(FIELDS):
        raise ValueError('缺少场景设置基线，请重新载入场景')
    if not isinstance(changes, dict) or changes.keys() - set(FIELDS):
        raise ValueError('场景设置只能修改标题、说明、背景、音乐和剧情锁')
    for values in (base, changes):
        for key in TEXT_FIELDS:
            if key not in values:
                continue
            value = values[key]
            if value is None and key != 'title':
                values[key] = ''
            elif not isinstance(value, str):
                raise ValueError('场景设置必须是文本')
        if values.get('lock') is not None and not isinstance(values['lock'], dict):
            raise ValueError('剧情锁必须是条件对象或空值')
    if len(changes.get('title', '')) > 100:
        raise ValueError('场景标题最多 100 字')
    if any(len(changes.get(key, '')) > 255 for key in ('background_url', 'music_url')):
        raise ValueError('场景素材地址过长')
    if len(changes.get('description', '').encode()) > 65535:
        raise ValueError('场景说明过长')
    base['lock'] = lock_group(base['lock'])
    return base, changes


@project.route('/scenes/<int:scene_id>/settings', methods=['PUT'])
def save_editor_settings(scene_id):
    try:
        base, changes = _read_request(request.get_json(silent=True))
        # 蓝图可能已读过同一行。MySQL 下锁定后必须刷新 ORM 缓存，才能看到先提交的改动。
        scene = Scene.query.filter_by(scene_id=scene_id).populate_existing().with_for_update().first()
        if not scene:
            db.session.rollback()
            return jsonify(success=False, message='场景不存在'), 404
        _, err = _owned_project(scene.project_id, ROLE_EDITOR)
        if err:
            db.session.rollback()
            return err
        row = scene_lock_for_update(scene_id)
        current = {key: getattr(scene, key) or '' for key in TEXT_FIELDS}
        current['lock'] = lock_group(row.conditions if row else None)
        if changes.get('lock') is not None:
            lock, error = _normalize_conditions(scene.project_id, changes['lock'])
            if error or not lock:
                raise ValueError(error or '清空剧情锁请传空值')
            changes['lock'] = lock_group(lock)

        edits = {k: v for k, v in changes.items() if v != base[k]}
        conflicts = [k for k, v in edits.items() if current[k] != base[k] and current[k] != v]
        if conflicts:
            db.session.rollback()
            return jsonify(success=False, message='其他窗口也修改了这些设置，请选择保留的版本',
                           conflicts=conflicts, data=current), 409

        for key, value in edits.items():
            if current[key] == value:
                continue
            if key == 'lock':
                write_scene_lock(scene, row, value)
            else:
                setattr(scene, key, value)
        db.session.commit()
        return jsonify(success=True, data={**current, **edits})
    except (ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, message=str(exc)), 400
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception('场景设置保存失败 scene_id=%s', scene_id)
        return jsonify(success=False, message='场景设置保存失败，请稍后重试'), 500
