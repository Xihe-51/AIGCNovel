# -*- coding: utf-8 -*-
"""剧本快照、差异对比和恢复。媒体文件仅记录引用地址。"""
import hashlib
import json

from .. import db
from ..models import Project, ProjectRelease, ProjectVersion
from .snapshot_data import build_snapshot, restore_rows, validate_snapshot

MAX_VERSIONS = 30
# 差异接口最多返回的明细条数，避免超大项目把响应撑爆
MAX_DIFF_ITEMS = 80


def _snapshot_hash(snapshot):
    raw = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.md5(raw.encode('utf-8')).hexdigest()


def is_legacy_version(version):
    # v1 和 v2 的序列化器都按插入顺序写入，v1 的第一个字段固定是 scenes。
    return bool(version and (version.snapshot or '').lstrip().startswith('{"scenes"'))


def version_to_dict(v):
    return {
        'version_id': int(v.version_id),
        'project_id': int(v.project_id),
        'label': v.label or '',
        'legacy': is_legacy_version(v),
        'scene_count': int(v.scene_count or 0),
        'content_count': int(v.content_count or 0),
        'branch_count': int(v.branch_count or 0),
        'created_at': v.created_at.isoformat() if v.created_at else None,
    }


def create_version(project_id, user_id, label='', dedupe=True, *, commit=True):
    """生成一个版本；与上一版内容完全一致时默认复用上一版。"""
    snapshot = build_snapshot(project_id)
    digest = _snapshot_hash(snapshot)
    latest = (ProjectVersion.query.filter_by(project_id=project_id)
              .order_by(ProjectVersion.version_id.desc()).first())
    if dedupe and latest and latest.content_hash == digest:
        return latest, False

    version = ProjectVersion(
        project_id=project_id,
        user_id=user_id,
        label=(label or '手动快照')[:100],
        snapshot=json.dumps(snapshot, ensure_ascii=False),
        content_hash=digest,
        scene_count=len(snapshot['scenes']),
        content_count=len(snapshot['contents']),
        branch_count=len(snapshot['branches']),
    )
    db.session.add(version)
    db.session.flush()

    # 只保留最近 MAX_VERSIONS 个版本；发布记录引用的快照必须保留
    stale = (ProjectVersion.query.filter_by(project_id=project_id)
             .order_by(ProjectVersion.version_id.desc())
             .offset(MAX_VERSIONS).all())
    if stale:
        protected = {int(r.version_id) for r in
                     ProjectRelease.query.filter_by(project_id=project_id).all()}
        for row in stale:
            if int(row.version_id) in protected:
                continue
            db.session.delete(row)
    if commit:
        db.session.commit()
    return version, True


def _text_snippet(text, limit=120):
    text = (text or '').replace('\n', ' ').strip()
    return text if len(text) <= limit else text[:limit] + '…'


def diff_snapshot(project_id, snapshot):
    """对比版本快照与当前内容，返回从「版本」到「当前」的变化。"""
    current = build_snapshot(project_id)

    scene_title = {s['scene_id']: s['title'] for s in snapshot.get('scenes') or []}
    for s in current['scenes']:
        scene_title[s['scene_id']] = s['title']

    diff = {
        'scenes': {'added': [], 'removed': [], 'modified': []},
        'contents': {'added': [], 'removed': [], 'modified': [], 'total': 0},
        'branches': {'added': 0, 'removed': 0, 'modified': 0, 'total': 0},
        'endings': {'added': 0, 'removed': 0, 'modified': 0, 'total': 0},
        'summary': {'scene_changed': 0, 'content_changed': 0, 'branch_changed': 0},
    }

    labels = {
        'project': '作品设置', 'characters': '角色', 'avatars': '立绘', 'layers': '立绘差分',
        'chapters': '章节', 'scene_chapters': '场景归属', 'scene_locks': '场景条件',
        'variables': '变量', 'effects': '数值变化', 'directives': '演出指令',
        'achievements': '成就', 'cgs': 'CG 图鉴', 'scene_translations': '场景译文',
        'content_translations': '台词译文', 'branch_translations': '选项译文',
        'name_translations': '角色名译文',
    }
    diff['legacy'] = snapshot.get('schema', 1) == 1
    diff['additional'] = [label for key, label in labels.items()
                          if key in snapshot and snapshot[key] != current[key]]

    if snapshot.get('review_sources') != current.get('review_sources'):
        diff['additional'].append('配音与译文校对')

    old_scenes = {s['scene_id']: s for s in snapshot.get('scenes') or []}
    new_scenes = {s['scene_id']: s for s in current['scenes']}
    for sid, old in old_scenes.items():
        new = new_scenes.get(sid)
        if not new:
            diff['scenes']['removed'].append({'scene_id': sid, 'title': old['title']})
            continue
        changes = []
        for field, label in (('title', '标题'), ('description', '描述'),
                             ('background_url', '背景'), ('music_url', '音乐'),
                             ('order_num', '顺序')):
            if (old.get(field) or '') != (new.get(field) or ''):
                changes.append({'field': label, 'before': old.get(field), 'after': new.get(field)})
        if changes:
            diff['scenes']['modified'].append({
                'scene_id': sid, 'title': new['title'], 'changes': changes,
            })
    for sid, new in new_scenes.items():
        if sid not in old_scenes:
            diff['scenes']['added'].append({'scene_id': sid, 'title': new['title']})

    def content_item(row):
        return {
            'content_id': row['content_id'],
            'scene_id': row['scene_id'],
            'scene_title': scene_title.get(row['scene_id'], ''),
            'content_type': row['content_type'],
            'character_id': row.get('character_id'),
            'text': _text_snippet(row.get('content_text')),
        }

    old_contents = {c['content_id']: c for c in snapshot.get('contents') or []}
    new_contents = {c['content_id']: c for c in current['contents']}
    for cid, old in old_contents.items():
        new = new_contents.get(cid)
        if not new:
            diff['contents']['removed'].append(content_item(old))
            continue
        changes = []
        for field, label in (('content_text', '文本'), ('content_type', '类型'),
                             ('character_id', '角色'), ('avatar_id', '立绘'),
                             ('emotion', '情绪'), ('voice_url', '配音'), ('branch_condition', '条件'),
                             ('order_num', '顺序'), ('scene_id', '所属场景')):
            if field in old and old.get(field) != new.get(field):
                changes.append({'field': label, 'before': old.get(field), 'after': new.get(field)})
        if changes:
            item = content_item(new)
            item['changes'] = changes
            diff['contents']['modified'].append(item)
    for cid, new in new_contents.items():
        if cid not in old_contents:
            diff['contents']['added'].append(content_item(new))

    old_branches = {b['path_id']: b for b in snapshot.get('branches') or []}
    new_branches = {b['path_id']: b for b in current['branches']}
    for bid, old in old_branches.items():
        new = new_branches.get(bid)
        if not new:
            diff['branches']['removed'] += 1
        elif any(old.get(f) != new.get(f) for f in
                 ('source_content_id', 'target_content_id', 'choice_text', 'image_url', 'conditions')):
            diff['branches']['modified'] += 1
    diff['branches']['added'] = len([bid for bid in new_branches if bid not in old_branches])
    diff['branches']['total'] = (diff['branches']['added'] + diff['branches']['removed']
                                 + diff['branches']['modified'])

    old_endings = {e['ending_id']: e for e in snapshot.get('endings') or []}
    new_endings = {e['ending_id']: e for e in current['endings']}
    for eid, old in old_endings.items():
        new = new_endings.get(eid)
        if not new:
            diff['endings']['removed'] += 1
        elif any(old.get(f) != new.get(f) for f in ('title', 'description', 'content_id', 'conditions')):
            diff['endings']['modified'] += 1
    diff['endings']['added'] = len([eid for eid in new_endings if eid not in old_endings])
    diff['endings']['total'] = (diff['endings']['added'] + diff['endings']['removed']
                                + diff['endings']['modified'])

    # 只回传前 MAX_DIFF_ITEMS 条明细，但总数按完整变化量统计
    content_total = (len(diff['contents']['added']) + len(diff['contents']['removed'])
                     + len(diff['contents']['modified']))
    for key in ('added', 'removed', 'modified'):
        diff['contents'][key] = diff['contents'][key][:MAX_DIFF_ITEMS]
    diff['contents']['total'] = content_total
    diff['summary']['scene_changed'] = (
        len(diff['scenes']['added']) + len(diff['scenes']['removed'])
        + len(diff['scenes']['modified']))
    diff['summary']['content_changed'] = diff['contents']['total']
    diff['summary']['branch_changed'] = diff['branches']['total']
    return diff


def restore_snapshot(project_id, user_id, snapshot, *, commit=True):
    """备份、还原、字数和可选的重新发布共享事务。"""
    validate_snapshot(project_id, snapshot)
    try:
        Project.query.filter_by(project_id=project_id).with_for_update().one()
        backup, _ = create_version(project_id, user_id, '恢复前自动备份',
                                   dedupe=False, commit=False)
        result = restore_rows(project_id, snapshot)
        result['backup_version_id'] = int(backup.version_id)
        if commit:
            db.session.commit()
        return result
    except Exception:
        db.session.rollback()
        raise
