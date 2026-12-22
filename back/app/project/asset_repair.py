"""素材替换和复用的边界。一律不改已存在文件的内容，也不修改其他项目或版本。"""
from dataclasses import dataclass
import os
import shutil
from uuid import uuid4

from .. import db
from .asset_files import local_path, media_folder, replace_draft_urls
from .asset_inspection import asset_key, file_digest, inspect_asset, local_file


class AssetError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


CHANGED = '素材引用已变化，请刷新素材库后重试'


@dataclass
class Target:
    project_id: int
    url: str
    aliases: set
    count: int
    kind: str
    owned: bool


def prepare_target(project, user_id, url, items, expected=None, *, missing_link=False):
    """只允许修改当前草稿正在使用的引用。旧副本只能重新指向自己的文件。"""
    name = local_path(url)
    kind = media_folder(os.path.splitext(name)[1])
    own = name.startswith(f'project/{project.project_id}/')
    if not kind or (not name.startswith('project/') and not missing_link):
        raise AssetError('请从项目素材库选择可替换的素材')
    key = asset_key(url)
    matches = [item for item in items if item['kind'] != 'unreferenced' and asset_key(item['url']) == key]
    if not matches and not own:
        raise AssetError('素材不属于当前项目')
    if not matches or (expected is not None and str(expected) != str(len(matches))):
        raise AssetError(CHANGED, 409)
    if project.user_id != user_id and any(it['kind'] == 'cover' for it in matches):
        raise AssetError('项目封面需要由作品所有者修改', 403)
    return Target(project.project_id, url, {it['url'] for it in matches}, len(matches), kind, own)


def _commit(target, new_url):
    if len(new_url) > 255:
        raise AssetError('素材地址过长，请缩短文件名')
    changed = replace_draft_urls(target.project_id, target.aliases, new_url)
    if changed != target.count:
        raise AssetError(CHANGED, 409)
    db.session.commit()


def store_upload(root, target, source, filename):
    ext = os.path.splitext(filename)[1].lower()
    if media_folder(ext) != target.kind:
        raise AssetError('上传的文件类型与原素材不一致，请选择同类文件')
    # 后缀不一致时按新文件的格式生成地址，避免将 JPEG 内容当成 PNG 提供给播放器。
    original = local_file(root, target.url) if target.owned else None
    if target.owned and not original:
        raise AssetError('素材路径无效')
    direct = bool(original and not os.path.lexists(original) and os.path.splitext(original)[1].lower() == ext)
    if direct:
        path = original
        url = target.url
    else:
        url = f'/static/project/{target.project_id}/{target.kind}/{uuid4().hex}{ext}'
        path = local_file(root, url)
    if not path:
        raise AssetError('素材目录无效')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        dest = open(path, 'xb')
    except FileExistsError:
        raise AssetError(CHANGED, 409)
    try:
        with dest:
            shutil.copyfileobj(source, dest)
            if not dest.tell():
                raise AssetError('不能使用空文件，请重新选择素材')
        if not direct:
            _commit(target, url)
        return url
    except Exception:
        db.session.rollback()
        os.remove(path)
        raise


def relink(root, target, source_url, items, mode):
    """补传前可复用库中素材；合并已存在的两份引用前须再次核实文件内容。"""
    source_key = asset_key(source_url)
    if source_key == asset_key(target.url):
        raise AssetError('请选择另一份素材')
    if not local_path(source_url).startswith(f'project/{target.project_id}/'):
        raise AssetError('只能复用当前项目素材库里的文件')
    source = next((it for it in items if it['url'] == source_url), None)
    if not source:
        raise AssetError('来源文件不在当前素材库，请刷新后重试', 409)
    src = inspect_asset(root, source_url)
    dst = inspect_asset(root, target.url)
    if src['status'] != 'ok':
        raise AssetError('来源文件已失效，请选择其他素材', 409)
    if src['asset_kind'] != target.kind:
        raise AssetError('请选择与原素材相同类型的文件')
    if mode == 'missing':
        if dst['status'] != 'missing':
            raise AssetError('原素材已可用，请刷新后确认', 409)
    elif mode == 'duplicate':
        if not target.owned or dst['status'] != 'ok' or src['size'] != dst['size']:
            raise AssetError('两份素材内容不同或已失效，请重新查重', 409)
        a = local_file(root, source_url)
        b = local_file(root, target.url)
        digest = file_digest(a, src['size']) if a and b else None
        if not digest or digest != file_digest(b, dst['size']):
            raise AssetError('素材内容已变化，请重新查重', 409)
    else:
        raise AssetError('请选择修复引用或合并重复素材')
    _commit(target, source_url)
    return source_url
