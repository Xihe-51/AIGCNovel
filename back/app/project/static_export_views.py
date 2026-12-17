# -*- coding: utf-8 -*-
"""
静态网页发布包导出。

生成一个可独立部署的 zip：
  index.html / player.html   离线播放器（front/dist-player 构建产物）
  assets/...                 播放器 JS / CSS
  story.js                   项目只读数据快照 + 本地状态适配所需元信息
  static/...                 项目引用的图片 / 音频 / 立绘等素材

播放器不需要连接后端：所有只读接口由 story.js 快照提供，
存档、已读、结局、成就、BGM 解锁等玩家状态保存在浏览器 localStorage。
"""
import io
import json
import os
import zipfile
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urlsplit

from flask import current_app, jsonify, make_response, request

from .. import STATIC_ROOT
from ..models import Project
from ..security import current_user_id
from . import project

# back/app/project/static_export_views.py -> 仓库根目录
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
_PLAYER_DIST = os.path.join(_REPO_ROOT, 'front', 'dist-player')


def _asset_fields(endpoints):
    """仅处理播放器使用的素材字段，台词、译文、简介中的路径样例保留原文。"""
    for path, payload in endpoints.items():
        kind = path.split('/')[2]
        rows = payload['data']
        if kind == 'project':
            yield rows, 'cover_url', '作品封面'
        elif kind == 'music_gallery':
            for row in rows['items']:
                yield row, 'music_url', f'音乐鉴赏「{row["title"]}」'
        elif kind == 'scenes':
            for row in rows:
                yield row, 'background_url', f'场景「{row["title"]}」背景'
                yield row, 'music_url', f'场景「{row["title"]}」音乐'
        elif kind == 'dialogues':
            for row in rows:
                yield row, 'voice_url', f'台词 #{row["content_id"]} 配音'
        elif kind == 'branches':
            for row in rows:
                yield row, 'image_url', f'节点 #{row["source_content_id"]} 选项配图'
        elif kind == 'characters':
            for row in rows:
                yield row, 'avatar_url', f'角色「{row["name"]}」默认立绘'
        elif kind == 'avatars':
            for row in rows:
                yield row, 'image_url', f'立绘 #{row["avatar_id"]}'
                for layer in row.get('layers') or []:
                    yield layer, 'image_url', f'立绘 #{row["avatar_id"]} 差分层 #{layer["layer_id"]}'
        elif kind == 'cgs':
            for row in rows:
                yield row, 'image_url', f'CG「{row["title"]}」'
        elif kind == 'directives':
            for row in rows:
                for key in ('url', 'image_url'):
                    yield row['payload'], key, f'节点 #{row["content_id"]} 演出指令 #{row["directive_id"]}'


def _prepare_assets(endpoints):
    """用同一份清单改写 URL 和写入 ZIP。浏览器解码后的路径才是文件名。"""
    root = os.path.realpath(STATIC_ROOT)
    local_hosts = {urlsplit(request.host_url).hostname, 'localhost', '127.0.0.1', '::1'}
    assets = {}
    missing = {}
    for row, key, where in _asset_fields(endpoints):
        raw = row.get(key)
        if not raw:
            continue
        try:
            parsed = urlsplit(raw.strip().replace('\\', '/'))
            if parsed.scheme == 'data':
                continue  # 已经内嵌在作品中
            if parsed.scheme not in ('', 'http', 'https') or (parsed.scheme and not parsed.hostname):
                raise ValueError('无法部署的素材地址')
            if parsed.hostname and parsed.hostname not in local_hosts:
                continue  # 站外素材保持原链接，不抓取
            path = unquote(parsed.path, errors='strict').replace('\\', '/')
            name = path.removeprefix('./').lstrip('/')
            if not name.startswith('static/'):
                # 旧工程的 /uploads/... 或相对地址无法直接打包，不能把它当成外链忽略。
                missing[raw] = {'where': where, 'url': raw, 'reason': '本地地址不在 static 目录，请重新导入'}
                continue
            if any(part in ('', '.', '..') or '\x00' in part for part in name.split('/')):
                raise ValueError('素材地址无效')
            fs_path = os.path.realpath(os.path.join(root, name[len('static/'):]))
            if not fs_path.startswith(root + os.sep):
                raise ValueError('素材地址无效')
        except (AttributeError, OSError, ValueError):
            missing[str(raw)] = {'where': where, 'url': str(raw), 'reason': '地址无效'}
            continue

        row[key] = parsed._replace(scheme='', netloc='', path=quote(name)).geturl()
        if name in assets or name in missing:
            continue
        item = {'where': where, 'url': '/' + name}
        try:
            if not os.path.isfile(fs_path) or not os.path.getsize(fs_path):
                missing[name] = dict(item, reason='文件缺失或为空')
            else:
                assets[name] = (fs_path, item)
        except OSError:
            missing[name] = dict(item, reason='文件不可读')
    return assets, list(missing.values())


def _missing_response(items):
    return jsonify(
        success=False, code='STATIC_ASSETS_MISSING',
        message=f'有 {len(items)} 个本地素材不可用，请补齐或替换后再导出。',
        data={'missing_assets': items},
    ), 422


def _snapshot_endpoints(project_id):
    """抓取静态播放器实际读取的接口。快照不完整时不得用空数组替代剧情或素材。"""
    client = current_app.test_client()
    headers = {'Authorization': request.headers.get('Authorization', '')}
    endpoints = {}
    failed = []

    def fetch(kind, identifier):
        path = f'/project/{kind}/{identifier}'
        response = client.get(path, headers=headers)
        payload = response.get_json(silent=True)
        if kind == 'public_releases' and response.status_code == 403:
            # 未公开的作品没有更新日志。
            payload = {'success': True, 'data': {'releases': []}}
        elif (response.status_code != 200 or not isinstance(payload, dict)
              or payload.get('success') is False or payload.get('data') is None):
            failed.append(f'{path} ({response.status_code})')
            return []
        endpoints[path] = payload
        return payload['data']

    fetch('project', project_id)
    for scene in fetch('scenes', project_id):
        for line in fetch('dialogues', scene['scene_id']):
            line.pop('review', None)  # 校对提示只供编辑器使用
    for kind in ('branches', 'directives', 'chapters', 'variables', 'effects', 'scene_locks',
                 'endings', 'achievements', 'cgs', 'music_gallery', 'public_releases'):
        fetch(kind, project_id)
    for character in fetch('characters', project_id):
        fetch('avatars', character['character_id'])
    if failed:
        return None, '无法完整读取作品数据，请重试。读取失败的接口为 ' + '、'.join(failed)

    # 静态包从零开始：不继承导出者本人的解锁进度
    for ending in (endpoints.get(f'/project/endings/{project_id}') or {}).get('data') or []:
        ending['unlocked'] = False
    for achievement in (endpoints.get(f'/project/achievements/{project_id}') or {}).get('data') or []:
        achievement['unlocked'] = False
    music_payload = endpoints.get(f'/project/music_gallery/{project_id}') or {}
    for item in (music_payload.get('data') or {}).get('items') or []:
        item['unlocked'] = False
    if isinstance(music_payload.get('data'), dict):
        music_payload['data']['unlocked_count'] = 0

    return endpoints, None


def _iter_player_dist(dist_dir):
    for root, _, files in os.walk(dist_dir):
        for name in files:
            full_path = os.path.join(root, name)
            rel_path = os.path.relpath(full_path, dist_dir).replace(os.sep, '/')
            yield full_path, rel_path


class _PlayerAssets(HTMLParser):
    """构建被中断时 player.html 可能仍引用旧的 JS、CSS 文件。"""

    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'link', 'img'):
            url = urlsplit(dict(attrs).get('href' if tag == 'link' else 'src') or '')
            if url.path and not (url.netloc or url.scheme):
                self.paths.add(unquote(url.path).removeprefix('./'))


@project.route('/project/<int:project_id>/static_export', methods=['GET'])
def export_static_package(project_id):
    """
    导出可独立部署的静态网页包（zip）。
    """
    user_id = current_user_id()
    if not user_id:
        return jsonify({'success': False, 'message': '未提供用户ID'}), 401

    project_row = Project.query.filter_by(project_id=project_id, user_id=user_id)\
        .filter(Project.deleted_at.is_(None)).first()
    if not project_row:
        return jsonify({'success': False, 'message': '项目不存在或无权导出'}), 404

    player_html = os.path.join(_PLAYER_DIST, 'player.html')
    if not os.path.isfile(player_html):
        return jsonify({
            'success': False,
            'message': '静态播放器尚未构建，请先在 front 目录执行 npm run build:player',
        }), 503

    try:
        with open(player_html, 'rb') as handle:
            html_bytes = handle.read()
        player = _PlayerAssets()
        player.feed(html_bytes.decode('utf-8'))
        player.close()
        endpoints, error = _snapshot_endpoints(project_id)
        if error:
            return jsonify({'success': False, 'message': error}), 502

        assets, missing = _prepare_assets(endpoints)
        if missing:
            return _missing_response(missing)

        title = project_row.title or f'project_{project_id}'
        story = {
            'version': 1,
            'project_id': int(project_id),
            'title': title,
            'generated_at': datetime.now().isoformat(timespec='seconds'),
            'endpoints': endpoints,
        }
        story_json = json.dumps(story, ensure_ascii=False, separators=(',', ':'))
        # 避免 JSON 文本里出现 </script> 提前闭合内联脚本
        story_json = story_json.replace('</', '<\\/')
        story_js = (
            'window.__AIGC_STATIC__ = true;\n'
            'window.__AIGC_STATIC_STORY__ = ' + story_json + ';\n'
        )

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr('index.html', html_bytes)
            bundle.writestr('player.html', html_bytes)
            bundle.writestr('story.js', story_js)
            for full_path, rel_path in _iter_player_dist(_PLAYER_DIST):
                if rel_path not in assets and rel_path not in ('player.html', 'index.html', 'story.js'):
                    bundle.write(full_path, rel_path)
            unavailable = player.paths - {entry.filename for entry in bundle.infolist() if entry.file_size}
            if unavailable or not html_bytes.strip():
                files = '、'.join(sorted(unavailable)) or 'player.html'
                return jsonify(success=False, message=f'静态播放器缺少 {files}，请重新执行 npm run build:player'), 503
            for name, (fs_path, item) in assets.items():
                try:
                    bundle.write(fs_path, name)
                    if not bundle.getinfo(name).file_size:
                        missing.append(dict(item, reason='打包时文件为空'))
                except OSError:
                    # 预检与写入之间文件也可能被替换或删除，整包作废。
                    missing.append(dict(item, reason='打包时无法读取'))
        if missing:
            return _missing_response(missing)

        response = make_response(buffer.getvalue())
        response.headers['Content-Type'] = 'application/zip'
        response.headers['Content-Disposition'] = (
            f"attachment; filename=project_{project_id}_web.zip; "
            f"filename*=UTF-8''{quote(f'{title}-网页版.zip')}"
        )
        return response
    except Exception:  # pragma: no cover - 兜底日志
        current_app.logger.exception('导出静态网页包失败')
        return jsonify({'success': False, 'message': '打包失败，请重试或联系管理员查看日志'}), 500
