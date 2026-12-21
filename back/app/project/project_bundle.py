"""可编辑的工程包。保留 v1 的公开字段，用发布快照的字段清单覆盖完整剧情。"""
from collections import defaultdict
from datetime import datetime
import logging

from .. import db, models as m
from .bundle_assets import BundleAssets
from .condition_references import variable_issues
from .line_review import imported_sources, TRANSLATION_LANGUAGES
from .snapshot_data import TABLES, build_snapshot


FORMAT = 'aigc-novel-project'
VERSION = 2
# 旧包将译名和差分层嵌在父记录内。其余数组沿用旧键名。
KEYS = {'contents': 'script_contents', 'content_translations': 'translations'}
PARENTS = {
    'character_id': 'characters', 'avatar_id': 'avatars', 'scene_id': 'scenes',
    'chapter_id': 'chapters', 'variable_id': 'variables', 'content_id': 'contents',
    'source_content_id': 'contents', 'target_content_id': 'contents',
    'path_id': 'branches', 'ending_id': 'endings', 'unlock_ending_id': 'endings',
}


def export_bundle(pid, user_id):
    project = m.Project.query.filter_by(project_id=pid, user_id=user_id, deleted_at=None).first()
    if not project:
        return None
    snap = build_snapshot(pid)
    bundle = {
        'format': FORMAT, 'version': VERSION, 'exported_at': datetime.now().isoformat(timespec='seconds'),
        'project': {**snap['project'], 'word_count': project.word_count or 0},
        'terms': [dict(standard=t.standard, variants=t.variants, note=t.note)
                  for t in m.ProjectTerm.query.filter_by(project_id=pid).order_by(m.ProjectTerm.term_id)],
    }
    for key in TABLES:
        if key not in ('layers', 'name_translations'):
            bundle[KEYS.get(key, key)] = snap[key]
    names = defaultdict(dict)
    for item in snap['name_translations']:
        names[item['character_id']][item['language']] = item['name']
    for row in bundle['characters']:
        row['name_translations'] = names[row['character_id']]
    layers = defaultdict(list)
    for item in snap['layers']:
        layers[item['avatar_id']].append(item)
    for avatar in bundle['avatars']:
        avatar['layers'] = layers[avatar['avatar_id']]
    for line in bundle['script_contents']:
        line['review_sources'] = snap.get('review_sources', {}).get(str(line['content_id']))
    for cg in bundle['cgs']:
        cg.pop('resource_id', None)  # 市场引用属于原项目
    return bundle


def _rows(obj, key):
    rows = obj.get(key, [])
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise ValueError(f'工程包的 {key} 必须是对象数组')
    return rows


def _unpack(bundle):
    if not isinstance(bundle, dict) or bundle.get('format', FORMAT) != FORMAT:
        raise ValueError('请选择有效的视觉小说项目 JSON 包')
    version = bundle.get('version', 1)
    if type(version) is not int or version not in (1, VERSION):
        raise ValueError('不支持此工程包版本，请先升级平台')
    if not isinstance(bundle.get('project'), dict):
        raise ValueError('工程包缺少项目信息')
    result = {}
    for key in TABLES:
        if key in ('layers', 'name_translations'):
            continue
        external = KEYS.get(key, key)
        if version == VERSION and external not in bundle:
            raise ValueError(f'工程包不完整，缺少 {external}')
        result[key] = _rows(bundle, external)
    result['terms'] = _rows(bundle, 'terms')
    result['layers'] = [dict(layer, avatar_id=a.get('avatar_id')) for a in result['avatars']
                        for layer in _rows(a, 'layers')]
    result['name_translations'] = []
    for char in result['characters']:
        names = char.get('name_translations') or {}
        if not isinstance(names, dict):
            raise ValueError('角色名译文格式错误')
        for lang, name in names.items():
            if name:
                result['name_translations'].append(dict(
                    character_id=char.get('character_id'), language=lang, name=name))
    return result


def _ref(maps, field, old):
    if isinstance(old, str) and old.isdecimal():
        old = int(old)
    parent = PARENTS[field]
    if type(old) is not int or old not in maps[parent]:
        raise ValueError(f'工程包中的 {field} 引用了不存在的记录')
    return maps[parent][old]


def _normalize(key, values, old, translations):
    """兼容省略可选字段的 v1 工程，不读取归属、发布状态或玩家数据。"""
    from .services import EMOTION_OPTIONS
    if key == 'characters':
        values['name'] = values.get('name') or '未命名角色'
    if key == 'avatars' and values.get('avatar_type') not in ('正常', '高兴', '生气', '悲伤', '惊讶', '其他'):
        values['avatar_type'] = '其他'
    if key == 'contents':
        if values.get('content_type') not in ('描述', '对话', '选择'):
            raise ValueError('台词类型无效')
        if values.get('emotion') not in EMOTION_OPTIONS:
            values['emotion'] = None
        values.setdefault('order_num', 1)
        values.setdefault('content_text', '')
        values['review_sources'] = imported_sources(
            old.get('review_sources'), values.get('voice_url'), translations[old.get('content_id')])
    if key == 'variables':
        values['label'] = values.get('label') or values.get('name')
    if key.endswith('_translations') and values.get('language') not in TRANSLATION_LANGUAGES:
        raise ValueError('工程包中的译文语言不受支持')
    if key == 'cgs':
        values.pop('resource_id', None)


def _rewrite_nested(key, values, maps, media, avatar_owner):
    if key == 'achievements':
        cond = values.get('condition')
        if not isinstance(cond, dict) or cond.get('type') not in ('variable', 'ending', 'finish'):
            raise ValueError('成就解锁条件无效')
        if cond['type'] == 'ending':
            values['condition'] = dict(cond, ending_id=_ref(maps, 'ending_id', cond.get('ending_id')))
    if key == 'directives':
        from .directive_views import DIRECTIVE_TYPES
        if values.get('directive_type') not in DIRECTIVE_TYPES or not isinstance(values.get('payload'), dict):
            raise ValueError('演出指令格式错误')
        payload = values['payload'].copy()
        # layer_id 是作品内自定义的舞台图层标识，不能当作立绘差分表的主键重写。
        for name in ('avatar_id', 'character_id'):
            if payload.get(name) not in (None, '', 0):
                payload[name] = _ref(maps, name, payload[name])
        for name in ('image_url', 'url'):
            if name in payload:
                payload[name] = media(payload[name])
        values['payload'] = payload
    if key in ('contents', 'directives'):
        pair = values['payload'] if key == 'directives' else values
        avatar, char = pair.get('avatar_id'), pair.get('character_id')
        if avatar and char and avatar_owner[avatar] != char:
            raise ValueError('台词或演出指令使用了不属于该角色的立绘')


def _insert_rows(pid, data, media):
    """按父表顺序批量写入，每张表 flush 一次。ID 只来自新项目和本次插入。"""
    maps, avatar_owner = {}, {}
    translations = defaultdict(set)
    for t in data['content_translations']:
        if t.get('text'):
            translations[t['content_id']].add(t.get('language'))
    for key, (model, fields) in TABLES.items():
        pk, *attrs = fields.split()
        if key in ('scene_chapters', 'scene_locks'):
            attrs.append(pk)  # 以场景外键作主键，仍需映射
        pending = {}
        for order, old in enumerate(data[key], 1):
            values = {name: old[name] for name in attrs if name in old}
            if hasattr(model, 'project_id'):
                values['project_id'] = pid
            _normalize(key, values, old, translations)
            if key == 'scenes':
                values.setdefault('order_num', order)
                values['title'] = values.get('title') or '未命名场景'
            for name, value in values.items():
                if name in PARENTS and value is not None:
                    values[name] = _ref(maps, name, value)
                elif name.endswith('_url'):
                    values[name] = media(value)
            _rewrite_nested(key, values, maps, media, avatar_owner)
            obj = model(**values)
            db.session.add(obj)
            if key in PARENTS.values() and old.get(pk) is not None:
                original = old[pk]
                if type(original) is not int or original < 1 or original in pending:
                    raise ValueError(f'工程包的 {pk} 重复或无效')
                pending[original] = obj
        db.session.flush()
        maps[key] = {source: getattr(obj, pk) for source, obj in pending.items()}
        if key == 'avatars':
            avatar_owner = {a.avatar_id: a.character_id for a in pending.values()}
    for term in data['terms']:
        db.session.add(m.ProjectTerm(project_id=pid, standard=term.get('standard'),
                                    variants=term.get('variants'), note=term.get('note')))


def import_bundle(user_id, bundle, root, missing=None):
    from .services import GENRES, TEMPLATE_TYPES, UI_THEMES
    assets = None
    try:
        data = _unpack(bundle)
        proj = bundle['project']
        title = proj.get('title')
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 100:
            raise ValueError('工程包缺少标题或标题超过 100 字')
        if proj.get('genre') not in GENRES:
            raise ValueError('工程包中的作品类型无效')
        assets = BundleAssets(root, user_id)
        project = m.Project(
            user_id=user_id, title=title.strip(), genre=proj['genre'], is_public=False,
            template_type=proj['template_type'] if proj.get('template_type') in TEMPLATE_TYPES else '线性叙事',
            ui_theme=proj['ui_theme'] if proj.get('ui_theme') in UI_THEMES else 'classic',
            word_count=sum(len(r.get('content_text', '')) for r in data['contents']),
        )
        db.session.add(project)
        db.session.flush()

        def media(url):
            return assets.copy(project.project_id, url)

        project.cover_url = media(proj.get('cover_url'))
        _insert_rows(project.project_id, data, media)
        issues = variable_issues(project.project_id)
        if issues:
            raise ValueError(issues[0]['message'])
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        if assets:
            assets.rollback()
        if isinstance(exc, ValueError):
            return False, str(exc)
        logging.getLogger(__name__).exception('工程包导入失败')
        return False, '导入失败，请检查工程包内容和素材文件'
    if missing is not None:
        missing.extend(assets.missing)
    return True, project
