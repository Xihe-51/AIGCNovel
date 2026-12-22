"""本地素材由草稿、导入副本和历史版本按 URL 共用，修改时仅切换本项目草稿。"""
import json
import os
from urllib.parse import unquote, urlsplit

from sqlalchemy import or_, select, union_all

from .. import db, models as m


# 草稿中允许素材库统一替换的地址。演出指令的 URL 在 JSON 内，单独处理。
_DRAFT_URLS = (
    m.Project.cover_url, m.Scene.background_url, m.Scene.music_url,
    m.CharacterAvatar.image_url, m.CharacterAvatarLayer.image_url,
    m.ScriptContent.voice_url, m.ProjectCG.image_url, m.BranchPath.image_url,
)
# 舞台拖入图片写入 image_url，背景、前景、音乐及音效使用 url。
_DIRECTIVE_KEYS = ('url', 'image_url')
_DIRECTIVE_URLS = tuple(m.ContentDirective.payload[key].as_string() for key in _DIRECTIVE_KEYS)


_MEDIA = {
    'image': {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif', '.bmp'},
    'audio': {'.mp3', '.wav', '.ogg', '.aac', '.flac', '.m4a', '.opus'},
    'video': {'.mp4', '.avi', '.webm', '.mov'},
}


def media_folder(extension):
    return next((k for k, exts in _MEDIA.items() if extension.lower() in exts), None)


def directive_urls(payload):
    """只采集素材字段，同一条指令引用相同文件只计一次。"""
    if not isinstance(payload, dict):
        return ()
    return tuple(dict.fromkeys(payload[k] for k in _DIRECTIVE_KEYS
                               if isinstance(payload.get(k), str) and payload[k]))


def local_path(url):
    """只返回 static 目录内的相对路径；去除前端刷新缓存时添加的查询参数。"""
    try:
        parsed = urlsplit(str(url or '').strip().replace('\\', '/'))
        path = unquote(parsed.path, errors='strict').replace('\\', '/').removeprefix('./').lstrip('/')
    except ValueError:
        return ''
    if parsed.scheme or parsed.netloc or not path.startswith('static/'):
        return ''
    if any(part in ('', '.', '..') or '\x00' in part for part in path.split('/')):
        return ''
    return path[len('static/'):]


def _snapshot_urls(snapshot):
    yield (snapshot.get('project') or {}).get('cover_url')
    for key in ('scenes', 'contents', 'avatars', 'layers', 'branches', 'cgs'):
        for row in snapshot.get(key, []):
            for name, value in row.items():
                if name.endswith('_url'):
                    yield value
    for row in snapshot.get('directives', []):
        yield from directive_urls(row.get('payload'))


def referenced_files(prefix):
    """一次查一组地址，包含其他项目、回收站、普通快照及发布快照。"""
    columns = (*_DRAFT_URLS, *_DIRECTIVE_URLS,
               m.MarketResource.file_url, m.MusicUnlock.music_url, m.User.avatar_url)
    query = union_all(*(select(c).where(c.contains(prefix, autoescape=True)) for c in columns))
    paths = {local_path(url) for url in db.session.scalars(query)}
    versions = db.session.query(m.ProjectVersion.snapshot).filter(
        m.ProjectVersion.snapshot.contains(prefix, autoescape=True))
    for raw, in versions.yield_per(4):
        paths.update(local_path(url) for url in _snapshot_urls(json.loads(raw)) if url)
    return paths


def release_files(root, project_id, urls=None, cover=None):
    """事务提交后才回收文件。整项目清空时也要保留被导入副本引用的文件。"""
    prefix = f'project/{int(project_id)}/'
    directory = os.path.join(root, prefix)
    try:
        if cover:
            name = local_path(cover)
            if name.startswith('uploads/covers/') and name not in referenced_files(name):
                _unlink(root, name)
        if not os.path.isdir(directory):
            return
        keep = referenced_files(prefix)
        if urls is not None:
            for name in {local_path(url) for url in urls} - keep:
                if name.startswith(prefix):
                    _unlink(root, name)
            return
        for base, _, files in os.walk(directory, topdown=False):
            for filename in files:
                name = os.path.relpath(os.path.join(base, filename), root).replace(os.sep, '/')
                if name not in keep:
                    _unlink(root, name)
            if not os.listdir(base):
                os.rmdir(base)
    except Exception as exc:
        # 文件回收是附加操作，无法确定引用关系时宁可保留文件，不撤销已经提交的业务操作。
        db.session.rollback()
        print(f'项目 {project_id} 素材回收已跳过: {exc}')


def _unlink(root, name):
    path = os.path.join(root, name)
    if os.path.realpath(path).startswith(os.path.realpath(root) + os.sep) and os.path.isfile(path):
        os.remove(path)


def replace_draft_urls(project_id, aliases, new):
    """只改当前草稿。按原地址精确比对，避免 MySQL 忽略文件名大小写造成误替换。"""
    aliases = set(aliases)
    if not aliases:
        return 0
    changed = 0
    chars = select(m.Character.character_id).where(m.Character.project_id == project_id)
    avatars = select(m.CharacterAvatar.avatar_id).where(m.CharacterAvatar.character_id.in_(chars))
    for column in _DRAFT_URLS:
        model = column.class_
        if model is m.CharacterAvatar:
            scope = model.character_id.in_(chars)
        elif model is m.CharacterAvatarLayer:
            scope = model.avatar_id.in_(avatars)
        else:
            scope = model.project_id == project_id
        rows = model.query.filter(scope, column.in_(aliases)).with_for_update().populate_existing()
        for row in rows:
            if getattr(row, column.key) in aliases:
                setattr(row, column.key, new)
                changed += 1
    matches = or_(*(column.in_(aliases) for column in _DIRECTIVE_URLS))
    rows = m.ContentDirective.query.filter_by(project_id=project_id).filter(matches)
    for directive in rows.with_for_update().populate_existing():
        payload = dict(directive.payload)
        changed += sum(url in aliases for url in directive_urls(payload))
        for key in _DIRECTIVE_KEYS:
            if isinstance(payload.get(key), str) and payload[key] in aliases:
                payload[key] = new
        directive.payload = payload
    return changed
