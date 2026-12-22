"""素材体检共用的本地文件判定和按需查重。只读取项目目录，不抓取外链。"""
from collections import defaultdict
import hashlib
import os
import stat

from .asset_files import local_path, media_folder

# 日常打开素材库只检查元数据，作者主动查重时才读取大小相同的候选文件。
SCAN_BYTES = 512 * 1024 * 1024
CHUNK = 1024 * 1024


def asset_key(url):
    name = local_path(url)
    return '/static/' + name if name else url


def local_file(root, url):
    """只接受真正位于静态目录中的普通路径，不沿符号链接读取文件。"""
    name = local_path(url)
    if not name:
        return None
    base = os.path.realpath(root)
    path = os.path.join(base, name)
    try:
        if os.path.realpath(path) != path or not path.startswith(base + os.sep):
            return None
    except (ValueError, OSError):
        return None
    return path


def inspect_asset(root, url):
    name = local_path(url)
    if not name:
        if str(url).strip().replace('\\', '/').removeprefix('./').lstrip('/').startswith('static/'):
            return {'status': 'missing', 'reason': '本地地址无效'}
        return {'status': 'external'}
    info = {'status': 'missing', 'asset_kind': media_folder(os.path.splitext(name)[1])}
    path = local_file(root, url)
    if not path:
        return dict(info, reason='本地地址无效')
    try:
        meta = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return dict(info, reason='文件不存在')
    except OSError:
        return dict(info, reason='文件不可读')
    if not stat.S_ISREG(meta.st_mode):
        return dict(info, reason='不是普通文件')
    if not meta.st_size:
        return dict(info, reason='文件为空')
    return dict(info, status='ok', size=meta.st_size)


def file_digest(path, size):
    """以块为单位读取，扫描过程中被更改的文件留待下次检查。"""
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        before = os.fstat(stream.fileno())
        if before.st_size != size or not stat.S_ISREG(before.st_mode):
            return None
        left = size
        while left:
            data = stream.read(min(CHUNK, left))
            if not data:
                return None
            h.update(data)
            left -= len(data)
        after = os.fstat(stream.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        return None
    return h.digest()


def duplicate_report(root, project_id, items):
    """同一个文件的多处引用只算一份。仅比对本项目素材库中可见的文件。"""
    prefix = f'project/{project_id}/'
    seen, candidates = set(), defaultdict(list)
    for item in items:
        url = item['url']
        name = local_path(url)
        if not name.startswith(prefix) or name in seen:
            continue
        seen.add(name)
        info = inspect_asset(root, url)
        kind = info.get('asset_kind')
        if info['status'] != 'ok' or kind not in ('image', 'audio'):
            continue
        candidates[kind, info['size']].append({
            'url': url, 'where': item['where'], 'usage_count': item['usage_count'],
            'key': asset_key(url), 'can_change': item['can_change'],
        })
    groups = []
    skipped = total = read = 0
    for (kind, size), files in sorted(candidates.items(), key=lambda pair: pair[0][1]):
        total += len(files)
        if len(files) < 2:
            continue
        by_content = defaultdict(list)
        for file in files:
            if read + size > SCAN_BYTES:
                skipped += 1
                continue
            read += size
            try:
                path = local_file(root, file['url'])
                digest = file_digest(path, size) if path else None
            except OSError:
                digest = None
            if not digest:
                skipped += 1
                continue
            by_content[digest].append(file)
        for matches in by_content.values():
            if len(matches) > 1:
                matches.sort(key=lambda f: (-f['usage_count'], f['url']))
                groups.append({'asset_kind': kind, 'size': size, 'files': matches})
    groups.sort(key=lambda g: -g['size'] * (len(g['files']) - 1))
    return {
        'total_files': total, 'skipped_files': skipped, 'groups': groups,
        'duplicate_count': sum(len(g['files']) - 1 for g in groups),
        'duplicate_bytes': sum(g['size'] * (len(g['files']) - 1) for g in groups),
    }
