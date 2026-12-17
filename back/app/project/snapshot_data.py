"""剧本快照 v2。只记录播放所需的表和字段，不复制素材文件、成员或玩家进度。"""
from copy import deepcopy

from .. import db, models as m

# 父表在前，按相反顺序清理。首字段为稳定主键，外键与播放器存档都依赖它。
TABLES = {
    'characters': (m.Character, 'character_id name age description settings is_main voice_type'),
    'avatars': (m.CharacterAvatar, 'avatar_id character_id image_url avatar_type costume is_default'),
    'layers': (m.CharacterAvatarLayer, 'layer_id avatar_id image_url layer_name layer_type order config'),
    'chapters': (m.StoryChapter, 'chapter_id title order_num target_words'),
    'scenes': (m.Scene, 'scene_id title background_url music_url description order_num'),
    'scene_chapters': (m.SceneChapter, 'scene_id chapter_id'),
    'scene_locks': (m.SceneLock, 'scene_id conditions'),
    'contents': (m.ScriptContent, 'content_id scene_id content_type character_id avatar_id content_text voice_url emotion branch_condition order_num'),
    'branches': (m.BranchPath, 'path_id source_content_id target_content_id choice_text image_url conditions'),
    'endings': (m.Ending, 'ending_id title description content_id conditions'),
    'variables': (m.ProjectVariable, 'variable_id name label character_id initial_value min_value max_value persist description'),
    'effects': (m.ContentEffect, 'effect_id content_id variable_id delta'),
    'directives': (m.ContentDirective, 'directive_id content_id directive_type payload order_num'),
    'achievements': (m.Achievement, 'achievement_id title description condition'),
    'cgs': (m.ProjectCG, 'cg_id title description image_url resource_id unlock_ending_id order_num'),
    'scene_translations': (m.SceneTranslation, 'translation_id scene_id language title description'),
    'content_translations': (m.ContentTranslation, 'translation_id content_id language text'),
    'branch_translations': (m.BranchPathTranslation, 'translation_id path_id language text'),
    'name_translations': (m.CharacterNameTranslation, 'translation_id character_id language name'),
}
PROJECT_FIELDS = ('title', 'cover_url', 'genre', 'template_type', 'ui_theme')
LEGACY = ('scenes', 'contents', 'branches', 'endings')
# 没有 project_id 的从表，必须通过本项目父记录限定范围。
PARENTS = {
    'avatars': ('characters', 'character_id'), 'layers': ('avatars', 'avatar_id'),
    'effects': ('contents', 'content_id'), 'scene_translations': ('scenes', 'scene_id'),
    'content_translations': ('contents', 'content_id'), 'branch_translations': ('branches', 'path_id'),
    'name_translations': ('characters', 'character_id'),
}
ORDER = {'scenes': ('order_num',), 'contents': ('scene_id', 'order_num'),
         'chapters': ('order_num',), 'directives': ('content_id', 'order_num'),
         'cgs': ('order_num',), 'layers': ('order',)}


def project_rows(pid, *, include_deleted_achievements=False):
    tables = {}
    for key, (model, fields) in TABLES.items():
        pk = fields.split()[0]
        if key in PARENTS:
            parent, field = PARENTS[key]
            if not tables[parent]:
                tables[key] = {}
                continue
            query = model.query.filter(getattr(model, field).in_(tables[parent].keys()))
        else:
            query = model.query.filter_by(project_id=pid)
            if key == 'achievements' and not include_deleted_achievements:
                query = query.filter_by(deleted_at=None)
        order = [getattr(model, k) for k in (*ORDER.get(key, ()), pk)]
        tables[key] = {getattr(row, pk): row for row in query.order_by(*order)}
    return tables


def build_snapshot(project_id):
    project = db.session.get(m.Project, project_id)
    snapshot = {'schema': 2, 'project_id': project_id,
                'project': {k: getattr(project, k) for k in PROJECT_FIELDS}}
    for key, rows in project_rows(project_id).items():
        fields = TABLES[key][1].split()
        snapshot[key] = [{f: deepcopy(getattr(r, f)) for f in fields} for r in rows.values()]
        if key == 'contents':
            # 编辑器元数据单独存放，避免玩家获取原文摘要，也兼容未记录这些信息的 v2。
            sources = {str(cid): deepcopy(r.review_sources) for cid, r in rows.items() if r.review_sources}
            if sources:
                snapshot['review_sources'] = sources
    return snapshot


def validate_snapshot(pid, snap):
    if not isinstance(snap, dict) or snap.get('schema', 1) not in (1, 2):
        raise ValueError('未知版本格式')
    full = snap.get('schema') == 2
    if full and (snap.get('project_id') != pid or not isinstance(snap.get('project'), dict)
                 or not set(PROJECT_FIELDS).issubset(snap['project'])):
        raise ValueError('项目信息缺失或不匹配')
    ids = {}
    for key in TABLES if full else LEGACY:
        fields = TABLES[key][1].split()
        if not isinstance(snap.get(key), list):
            raise ValueError('快照缺少 ' + key)
        ids[key] = set()
        for row in snap[key]:
            if not isinstance(row, dict) or (full and not set(fields).issubset(row)):
                raise ValueError('快照不完整 ' + key)
            pk = row.get(fields[0])
            if type(pk) is not int or pk <= 0 or pk in ids[key]:
                raise ValueError('主键无效 ' + key)
            ids[key].add(pk)
    relations = {key: [pair] for key, pair in PARENTS.items()}
    relations.update({
        'scene_chapters': [('scenes', 'scene_id'), ('chapters', 'chapter_id')],
        'scene_locks': [('scenes', 'scene_id')],
        'contents': [('scenes', 'scene_id')],
        'branches': [('contents', 'source_content_id'), ('contents', 'target_content_id')],
        'endings': [('contents', 'content_id')], 'directives': [('contents', 'content_id')],
        'effects': [('contents', 'content_id'), ('variables', 'variable_id')],
    })
    for key in ids:
        for parent, field in relations.get(key, []):
            if any(row.get(field) not in ids[parent] for row in snap[key]):
                raise ValueError(f'{key} 引用了不存在的 {field}')
    return ids


def restore_rows(pid, snap):
    """校验后在调用者的事务内按主键同步。旧快照没有记录的内容只清理失去父节点的行。"""
    ids = validate_snapshot(pid, snap)
    current = project_rows(pid, include_deleted_achievements=True)
    obsolete = {key: set(current[key]) - ids[key] for key in ids}
    full = snap.get('schema') == 2
    if full:
        project = db.session.get(m.Project, pid)
        for field in PROJECT_FIELDS:
            setattr(project, field, snap['project'][field])
        # 历史版本仍可解锁已从草稿移除的成就。只切换草稿可见性，保留外键和玩家进度。
        for aid, row in current['achievements'].items():
            if aid in ids['achievements']:
                row.deleted_at = None
            elif row.deleted_at is None:
                row.deleted_at = db.func.now()
        obsolete['achievements'].clear()
        # 这些表有组合唯一键，先释放旧值，允许恢复同名变量、同语言译文等。
        for key in ('effects', 'variables', 'scene_translations', 'content_translations',
                    'branch_translations', 'name_translations'):
            for obj in current[key].values():
                db.session.delete(obj)
            db.session.flush()
            current[key] = {}
            obsolete[key] = set()
    else:
        for key, parent, field in (
            ('branch_translations', 'branches', 'path_id'),
            ('content_translations', 'contents', 'content_id'),
            ('directives', 'contents', 'content_id'), ('effects', 'contents', 'content_id'),
            ('scene_translations', 'scenes', 'scene_id'), ('scene_locks', 'scenes', 'scene_id'),
            ('scene_chapters', 'scenes', 'scene_id'),
        ):
            for obj in current[key].values():
                if getattr(obj, field) in obsolete[parent]:
                    db.session.delete(obj)
        for cg in current['cgs'].values():
            if cg.unlock_ending_id in obsolete['endings']:
                cg.unlock_ending_id = None
        db.session.flush()

    # 不修改项目外的同 ID 行。若原 ID 已被占用，INSERT 会触发主键冲突并回滚整个事务。
    for key in ids:
        model, names = TABLES[key]
        fields = names.split()
        for row in snap[key]:
            obj = current[key].get(row[fields[0]])
            if obj is None:
                obj = model()
                if key not in PARENTS:
                    obj.project_id = pid
                db.session.add(obj)
            if key == 'contents':
                obj.review_sources = deepcopy(snap.get('review_sources', {}).get(str(row['content_id'])))
            for field in fields:
                if field not in row:
                    continue
                value = row[field]
                if not full and key == 'contents':
                    if field == 'character_id' and value not in current['characters']:
                        value = None
                    if field == 'avatar_id' and value not in current['avatars']:
                        value = None
                setattr(obj, field, value)
        db.session.flush()

    # 还原草稿不删除个人进度，正在播放的版本及后续回滚仍需这些记录。
    for key in reversed(ids):
        for pk in obsolete[key]:
            db.session.delete(current[key][pk])
        db.session.flush()
    project = db.session.get(m.Project, pid)
    project.word_count = sum(len(c['content_text']) for c in snap['contents'])
    return {
        'scenes_updated': len(ids['scenes'] & current['scenes'].keys()),
        'scenes_created': len(ids['scenes'] - current['scenes'].keys()),
        'scenes_deleted': len(obsolete['scenes']),
        'contents_updated': len(ids['contents'] & current['contents'].keys()),
        'contents_created': len(ids['contents'] - current['contents'].keys()),
        'contents_deleted': len(obsolete['contents']),
        'branches_created': len(ids['branches']),
        'endings_restored': len(ids['endings']),
    }
