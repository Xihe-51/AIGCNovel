"""公开播放的只读投影。所有资源来自同一发布快照，解锁进度仍按玩家实时读取。"""
import json
from collections import defaultdict
from functools import lru_cache
from types import SimpleNamespace

from flask import abort, jsonify, request

from .. import db
from ..models import (ProjectRelease, ProjectVersion, EndingUnlock, MusicUnlock,
                      Character, CharacterAvatar, Scene)
from .permissions import find_project, resolve_project_role
from .snapshot_data import validate_snapshot

READS = {
    'get_project', 'get_scenes', 'get_scene', 'get_dialogues', 'get_dialogue_count',
    'get_characters', 'character_detail', 'get_character_avatar_list', 'get_characterAvatars',
    'get_branches', 'story_graph', 'list_chapters', 'list_scene_locks', 'list_variables',
    'list_effects', 'get_content_effects', 'list_directives', 'list_directives_of_node',
    'list_endings', 'list_achievements', 'get_gallery', 'list_music_gallery',
}


@lru_cache(maxsize=4)
def _decode(pid, raw):
    # 只缓存不可变的原始作品数据，不存放用户状态。发布或回滚后 JSON 不同即切换。
    snapshot = json.loads(raw)
    validate_snapshot(pid, snapshot)
    return snapshot


def published_snapshot(pid, version_id=None):
    query = (db.session.query(ProjectRelease.version_id, ProjectVersion.snapshot)
             .outerjoin(ProjectVersion, db.and_(ProjectRelease.version_id == ProjectVersion.version_id,
                                               ProjectVersion.project_id == ProjectRelease.project_id))
             .filter(ProjectRelease.project_id == pid))
    if version_id:
        query = query.filter(ProjectRelease.version_id == version_id)
    row = query.order_by(ProjectRelease.release_no.desc(), ProjectRelease.release_id.desc()).first()
    if not row:
        if version_id:
            abort(404, '该发布版本不存在')
        return None, None  # 旧库中只有公开标志，从未生成发布记录
    try:
        return row.version_id, _decode(pid, row.snapshot)
    except (ValueError, TypeError, KeyError):
        abort(503, '发布快照不可用，请作者重新发布')


def progress_mode(project_id, uid):
    """仅成员在播放器内读草稿时使用独立的试玩进度。旧接口保留原存档。"""
    if 'play_project' not in request.args:
        return 'reader'
    if request.args.get('play_project', type=int) != project_id:
        abort(400, '播放项目不匹配')
    project = find_project(project_id)
    draft = (resolve_project_role(project, uid)
             and (not project.is_public or request.args.get('release') != '1'))
    mode = 'draft' if draft else 'reader'
    # 播放中失去成员身份或作者撤回发布，禁止把旧页面的自动保存切换到另一套存档。
    if request.args.get('play_mode', mode) != mode:
        abort(409, '播放权限已变化，请重新打开作品')
    return mode


def playback_snapshot(project, uid):
    """玩家状态仍实时写入，计算条件和可选资源必须和本次播放来自同一版本。"""
    if not project or not project.is_public:
        return None, None
    if resolve_project_role(project, uid) and request.args.get('release') != '1':
        return None, None
    return published_snapshot(project.project_id, request.args.get('play_version', type=int))


def public_metadata(project, snapshot, version_id):
    from .views import project_to_dict
    data = project_to_dict(project)
    if snapshot:
        data.update(snapshot.get('project', {}))
        data['word_count'] = sum(len(c['content_text']) for c in snapshot['contents'])
        data['published_version_id'] = version_id
    return data


def _translated(snapshot, key, field):
    by_id = defaultdict(dict)
    for row in snapshot.get(key + '_translations', []):
        if key == 'scene':
            value = {k: row[k] or '' for k in ('title', 'description')}
        else:
            value = row['name' if key == 'name' else 'text']
        by_id[row[field]][row['language']] = value
    return by_id


def _avatars(snap, ids):
    layers = defaultdict(list)
    for layer in snap.get('layers', []):
        layers[layer['avatar_id']].append(layer)
    return [dict(a, layers=layers[a['avatar_id']]) for a in snap.get('avatars', [])
            if a['character_id'] in ids]


def _one(rows, field, wanted):
    for row in rows:
        if row[field] == wanted:
            return row
    abort(404, '该资源不在发布版本中')


def _project_data(name, project, snap, uid, args, version):
    pid = project.project_id
    sid, cid = args.get('scene_id'), args.get('character_id')
    if name == 'get_project':
        return public_metadata(project, snap, version)
    if name in ('get_scenes', 'get_scene'):
        trans = _translated(snap, 'scene', 'scene_id')
        rows = [dict(s, project_id=pid, translations=trans[s['scene_id']]) for s in snap['scenes']]
        return rows if sid is None else _one(rows, 'scene_id', sid)
    if name == 'get_dialogues':
        _one(snap['scenes'], 'scene_id', sid)
        trans = _translated(snap, 'content', 'content_id')
        return [dict(c, project_id=pid, translations=trans[c['content_id']])
                for c in snap['contents'] if c['scene_id'] == sid]
    if name == 'get_branches':
        trans = _translated(snap, 'branch', 'path_id')
        return [dict(b, project_id=pid, translations=trans[b['path_id']]) for b in snap['branches']]
    if name == 'story_graph':
        from .branch_service import assemble_graph
        return assemble_graph(pid, [SimpleNamespace(**s) for s in snap['scenes']],
                              [SimpleNamespace(**c) for c in snap['contents']],
                              [SimpleNamespace(**b) for b in snap['branches']],
                              request.args.get('validate', '1') not in ('0', 'false', 'False'))
    if name == 'list_chapters':
        return {'chapters': [dict(c, project_id=pid) for c in snap.get('chapters', [])],
                'scene_map': {r['scene_id']: r['chapter_id'] for r in snap.get('scene_chapters', [])}}
    if name == 'list_scene_locks':
        return {r['scene_id']: r['conditions'] for r in snap.get('scene_locks', [])}
    if name == 'list_variables':
        return [dict(v, project_id=pid) for v in snap.get('variables', [])]
    node = args.get('content_id')
    if name in ('list_directives', 'list_directives_of_node'):
        return [dict(d, project_id=pid, payload=d['payload'] or {}) for d in snap.get('directives', [])
                if node is None or d['content_id'] == node]
    if name in ('list_effects', 'get_content_effects'):
        variables = {v['variable_id']: v for v in snap.get('variables', [])}
        return [dict(e, name=variables[e['variable_id']]['name'], label=variables[e['variable_id']]['label'])
                for e in snap.get('effects', []) if node is None or e['content_id'] == node]
    if name == 'get_character_avatar_list':
        _one(snap.get('characters', []), 'character_id', cid)
        return _avatars(snap, {cid})
    if name == 'get_characterAvatars':
        return _one(snap.get('avatars', []), 'avatar_id', args['avatar_id'])
    if name in ('get_characters', 'character_detail'):
        trans = _translated(snap, 'name', 'character_id')
        urls = {}
        for a in snap.get('avatars', []):
            if a['is_default'] or a['character_id'] not in urls:
                urls[a['character_id']] = a['image_url']
        rows = [dict(c, project_id=pid, avatar_url=urls.get(c['character_id']),
                     name_translations=trans[c['character_id']]) for c in snap.get('characters', [])]
        return rows if cid is None else _one(rows, 'character_id', cid)
    if name == 'list_achievements':
        from .achievement_views import _achievement_json, _unlocked_ids
        unlocked = _unlocked_ids(uid, pid)
        return [_achievement_json(SimpleNamespace(**a), a['achievement_id'] in unlocked)
                for a in snap.get('achievements', [])]
    if name == 'list_music_gallery':
        unlocked = {m.music_url for m in MusicUnlock.query.filter_by(
            project_id=pid, user_id=uid, play_mode='reader')}
        tracks = {}
        for scene in snap['scenes']:
            url = (scene['music_url'] or '').strip()
            if url and url not in tracks:
                tracks[url] = dict(music_url=url, scene_id=scene['scene_id'], title=scene['title'],
                                   unlocked=url in unlocked)
        items = list(tracks.values())
        return dict(items=items, total=len(items), unlocked_count=sum(i['unlocked'] for i in items))
    if name in ('list_endings', 'get_gallery'):
        unlocked = {r.ending_id for r in EndingUnlock.query.filter_by(
            project_id=pid, user_id=uid, play_mode='reader')}
        if name == 'list_endings':
            return [dict(e, project_id=pid, conditions=e['conditions'] or [],
                         unlocked=e['ending_id'] in unlocked) for e in snap['endings']]
        from .cg_views import _cg_to_dict
        titles = {e['ending_id']: e['title'] for e in snap['endings']}
        items = [_cg_to_dict(SimpleNamespace(**c, project_id=pid), unlocked, titles)
                 for c in snap.get('cgs', [])]
        for item in items:
            if not item['unlocked']:
                item['image_url'] = None
        return dict(project_id=pid, title=snap.get('project', {}).get('title', project.title),
                    items=items, total=len(items), unlocked_count=sum(i['unlocked'] for i in items))
    abort(404)


def playback_avatars(uid):
    """播放器会指定作品 ID。旧客户端的批量请求可能同时包含多个作品。"""
    try:
        ids = {int(i) for i in request.args.get('character_ids', '').split(',') if i.strip()}
    except ValueError:
        return jsonify(success=False, message='参数格式错误'), 400
    if not ids:
        return jsonify(success=False, message='缺少character_ids参数'), 400
    pid = request.args.get('play_project', type=int)
    groups = defaultdict(set)
    if pid:
        groups[pid] = ids
    else:
        for row in Character.query.filter(Character.character_id.in_(ids)):
            groups[row.project_id].add(row.character_id)
        if sum(map(len, groups.values())) != len(ids):
            abort(404)
    from .services import fetch_character_avatars_batch
    rows = []
    for pid, wanted in groups.items():
        project = find_project(pid)
        if not project or not (project.is_public or resolve_project_role(project, uid)):
            abort(404)
        _, snap = playback_snapshot(project, uid)
        if snap is None:
            if Character.query.filter_by(project_id=pid).filter(Character.character_id.in_(wanted)).count() != len(wanted):
                abort(404)
            rows.extend(fetch_character_avatars_batch(wanted))
        else:
            if not wanted.issubset({c['character_id'] for c in snap.get('characters', [])}):
                abort(404)
            rows.extend(_avatars(snap, wanted))
    return jsonify(success=True, data=rows)


def playback_response(uid):
    """成员平时读草稿。公开读者及作者的发布预览读快照，不依赖场景仍存在于草稿。"""
    name = request.endpoint.split('.')[-1]
    if name not in READS:
        return None
    args = request.view_args
    pid = args.get('project_id') or request.args.get('play_project', type=int)
    if pid is None:
        if 'scene_id' in args:
            obj = db.session.get(Scene, args['scene_id'])
        elif 'avatar_id' in args:
            avatar = db.session.get(CharacterAvatar, args['avatar_id'])
            obj = avatar and db.session.get(Character, avatar.character_id)
        else:
            obj = db.session.get(Character, args['character_id'])
        pid = obj and obj.project_id
    project = find_project(pid)
    version, snap = playback_snapshot(project, uid)
    if snap is None:
        return None
    if name == 'get_dialogue_count':
        return jsonify(length=len(snap['contents']))
    data = _project_data(name, project, snap, uid, args, version)
    return jsonify(success=True, data=data, **({'count': len(data)} if name == 'get_branches' else {}))
