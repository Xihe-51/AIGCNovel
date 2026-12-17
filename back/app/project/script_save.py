"""场景级原子保存。未提交的从表保持不动，显式空数组才清除该节点的记录。"""
from flask import current_app, jsonify, request

from .. import db
from ..models import (BranchPath, BranchPathTranslation, Character, CharacterAvatar,
                      ContentEffect, ProjectVariable, Scene, ScriptContent)
from . import project
from .branch_service import (_branch_to_dict, _content_ids_of_project,
                             _normalize_conditions, _validate_edge)
from .edit_conflict import EditConflict, check_choices, check_effects, use_remote_line
from .permissions import ROLE_EDITOR, _owned_project
from .line_review import review_status
from .services import delete_script_rows, save_dialogue
from .translation_views import _branch_translations_of, _translations_of, TRANSLATION_LANGUAGES
from .variable_views import MAX_DELTA
from .version_service import create_version


def replace_choices(pid, source, items, valid_ids, base=None):
    if not isinstance(items, list):
        raise ValueError('选项必须是数组')
    existing = {b.path_id: b for b in BranchPath.query.filter_by(
        project_id=pid, source_content_id=source).populate_existing().with_for_update()}
    check_choices(existing.values(), base)
    targets, kept, result = set(), set(), []
    for i, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError(f'第 {i} 个选项格式错误')
        target = item.get('target_content_id')
        text = str(item.get('choice_text') or '').strip()
        if not text or len(text) > 255 or type(target) is not int:
            raise ValueError(f'第 {i} 个选项需要 1 至 255 字文案和跳转目标')
        error = _validate_edge(pid, source, target, valid_ids)
        if error or target in targets:
            raise ValueError(error or '选项跳转目标重复')
        targets.add(target)
        conditions, error = _normalize_conditions(pid, item.get('conditions'))
        if error:
            raise ValueError(error)

        path_id = item.get('path_id')
        if path_id is not None:
            if type(path_id) is not int or path_id not in existing or path_id in kept:
                raise ValueError('选项已发生变化，请刷新后重试')
            edge = existing[path_id]
            kept.add(path_id)
        else:
            edge = BranchPath(project_id=pid, source_content_id=source)
            db.session.add(edge)
        edge.choice_text = text
        edge.target_content_id = target
        edge.conditions = conditions
        if 'image_url' in item:
            image = str(item['image_url'] or '').strip()
            if len(image) > 255:
                raise ValueError('配图路径过长')
            edge.image_url = image or None
        result.append(edge)
        # 已保存分支保持原主键，译文由译文对话框独立更新。新建分支可携带草稿译文。
        if path_id is None and item.get('translations'):
            if not isinstance(item['translations'], dict):
                raise ValueError('选项译文格式错误')
            db.session.flush()
            for lang, value in item['translations'].items():
                if lang in TRANSLATION_LANGUAGES and str(value or '').strip():
                    db.session.add(BranchPathTranslation(path_id=edge.path_id, language=lang,
                                                         text=str(value).strip()))

    removed = set(existing) - kept
    if removed:
        BranchPathTranslation.query.filter(BranchPathTranslation.path_id.in_(removed)).delete(
            synchronize_session='fetch')
        for path_id in removed:
            db.session.delete(existing[path_id])
    db.session.flush()
    translations = _branch_translations_of([edge.path_id for edge in result])
    return [_branch_to_dict(edge, translations.get(edge.path_id, {})) for edge in result]


def _replace_effects(content_id, effects, variables, base=None):
    if not isinstance(effects, list):
        raise ValueError('数值变化必须是数组')
    changes = {}
    for effect in effects:
        if not isinstance(effect, dict):
            raise ValueError('数值变化格式错误')
        vid, delta = effect['variable_id'], effect['delta']
        if type(vid) is not int or vid not in variables or type(delta) is not int or abs(delta) > MAX_DELTA:
            raise ValueError('无效的变量或数值变化')
        if vid in changes:
            raise ValueError('同一节点不能重复设置同一个变量')
        if delta:
            changes[vid] = delta
    existing = {r.variable_id: r for r in ContentEffect.query.filter_by(
        content_id=content_id).populate_existing().with_for_update()}
    check_effects(existing.values(), base)
    for vid, obj in existing.items():
        if vid not in changes:
            db.session.delete(obj)
    for vid, delta in changes.items():
        if vid in existing:
            existing[vid].delta = delta
        else:
            db.session.add(ContentEffect(content_id=content_id, variable_id=vid, delta=delta))
    return [{'variable_id': vid, 'delta': delta, 'label': variables[vid]} for vid, delta in changes.items()]


def _save_scene(scene, rows, replace_ids, user_id, base=None):
    if not isinstance(rows, list) or not rows or not all(isinstance(d, dict) for d in rows):
        raise ValueError('请提供场景内全部台词')
    pid, sid = scene.project_id, scene.scene_id
    current = {r.content_id: r for r in ScriptContent.query.filter_by(
        project_id=pid, scene_id=sid).populate_existing().with_for_update()}
    posted = [d['content_id'] for d in rows if d.get('content_id') is not None]
    # 只有明确选择「替换导入」才允许删除旧行。普通保存缺行视为并发修改。
    if not isinstance(replace_ids, list) or any(type(i) is not int for i in posted + replace_ids):
        raise ValueError('台词编号格式错误')
    if set(posted + replace_ids) != set(current) or len(posted + replace_ids) != len(current):
        raise ValueError('场景中的台词已增删，请刷新后重试')
    if base is not None:
        if not isinstance(base, dict) or any(not isinstance(base.get(str(i)), dict)
                                             or not isinstance(base[str(i)].get('line'), dict)
                                             for i in current):
            raise EditConflict('场景基线不完整，未覆盖服务器内容。请重新载入场景。')
        if replace_ids:
            edges, effects = {}, {}
            for edge in BranchPath.query.filter(BranchPath.source_content_id.in_(replace_ids)).with_for_update():
                edges.setdefault(edge.source_content_id, []).append(edge)
            for effect in ContentEffect.query.filter(ContentEffect.content_id.in_(replace_ids)).with_for_update():
                effects.setdefault(effect.content_id, []).append(effect)
            for cid in replace_ids:
                old = base[str(cid)]
                use_remote_line(current[cid], old['line'], None, '待替换台词')
                check_choices(edges.get(cid, []), old.get('choices'))
                check_effects(effects.get(cid, []), old.get('effects'))
    if replace_ids:
        create_version(pid, user_id, '替换导入前自动备份', dedupe=False, commit=False)
    chars = {c.character_id for c in Character.query.filter_by(project_id=pid)}
    avatars = {a.avatar_id: a.character_id for a in CharacterAvatar.query.filter(
        CharacterAvatar.character_id.in_(chars))}
    variables = {v.variable_id: v.label for v in ProjectVariable.query.filter_by(project_id=pid)}
    translations = _translations_of(posted, for_update=True)
    result = []
    valid_ids = _content_ids_of_project(pid) - set(replace_ids)
    for order, row in enumerate(rows, 1):
        if row.get('project_id', pid) != pid or row.get('scene_id', sid) != sid:
            raise ValueError('台词不属于当前场景')
        if row.get('content_type') not in ('描述', '对话', '选择') or not isinstance(row.get('content_text'), str):
            raise ValueError(f'第 {order} 条台词类型或文本无效')
        if row['content_type'] == '对话':
            char = int(row.get('character_id') or 0)
            avatar = int(row.get('avatar_id') or 0)
            if (char and char not in chars) or (avatar and avatars.get(avatar) != char):
                raise ValueError(f'第 {order} 条台词的角色或立绘不匹配')
        previous = current.get(row.get('content_id'))
        was_choice = previous is not None and previous.content_type == '选择'
        data = dict(row, project_id=pid, scene_id=sid, order_num=order)
        origin = base[str(previous.content_id)] if previous and base is not None else {}
        merged = previous is not None and use_remote_line(
            previous, origin.get('line'), data, f'第 {order} 条台词')
        if merged:
            if previous.order_num != order or previous.content_type != row['content_type']:
                raise EditConflict('台词顺序或类型已改变，请重新载入场景后核对。')
            obj = previous
        else:
            obj, error = save_dialogue(data, row.get('content_id'), commit=False,
                                       translations=translations.get(row.get('content_id'), {}))
            if error:
                raise ValueError(f'第 {order} 条台词：{error}')
        valid_ids.add(obj.content_id)
        saved = {k: getattr(obj, k) for k in (
            'content_id', 'project_id', 'scene_id', 'character_id', 'avatar_id', 'content_type',
            'content_text', 'emotion', 'branch_condition', 'voice_url', 'order_num')}
        if merged:
            saved['_merged'] = True
        saved['translations'] = translations.get(obj.content_id, {})
        saved['review'] = review_status(obj.review_sources)
        if obj.content_type == '选择' and 'choices' in row:
            saved['choices'] = replace_choices(pid, obj.content_id, row['choices'], valid_ids, origin.get('choices'))
        elif was_choice and obj.content_type != '选择':
            replace_choices(pid, obj.content_id, [], valid_ids, origin.get('choices'))
        if 'effects' in row:
            saved['effects'] = _replace_effects(obj.content_id, row['effects'], variables, origin.get('effects'))
        result.append(saved)
    delete_script_rows(replace_ids)
    return result


def _commit_edit(pid, label, edit):
    owner, err = _owned_project(pid, ROLE_EDITOR)
    if err:
        return err
    try:
        saved = edit(owner.user_id)
        db.session.flush()
        version, _ = create_version(pid, owner.user_id, label, commit=False)
        response = jsonify(success=True, data=saved, version_id=version.version_id)
        db.session.commit()
        return response
    except EditConflict as exc:
        db.session.rollback()
        return jsonify(success=False, message=str(exc)), 409
    except (ValueError, TypeError, KeyError) as exc:
        db.session.rollback()
        return jsonify(success=False, message=str(exc) or '保存数据格式错误'), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception('场景保存失败')
        return jsonify(success=False, message='保存失败，所有改动均已撤回，请重试'), 500


@project.route('/scenes/<int:scene_id>/script', methods=['PUT'])
def save_scene_script(scene_id):
    scene = Scene.query.filter_by(scene_id=scene_id).with_for_update().first_or_404()
    data = request.get_json(silent=True) or {}
    return _commit_edit(scene.project_id, '保存全部对话',
                        lambda uid: _save_scene(scene, data.get('dialogues'), data.get('replace_ids', []), uid, data.get('base')))


@project.route('/branches/<int:project_id>/source/<int:content_id>', methods=['PUT'])
def save_node_choices(project_id, content_id):
    def edit(_user_id):
        source = ScriptContent.query.filter_by(project_id=project_id, content_id=content_id).with_for_update().first()
        if not source or source.content_type != '选择':
            raise ValueError('请先保存选择节点')
        data = request.get_json(silent=True) or {}
        return replace_choices(project_id, content_id, data.get('choices'),
                               _content_ids_of_project(project_id), data.get('base'))

    return _commit_edit(project_id, '保存选项分支', edit)
