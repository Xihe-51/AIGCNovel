"""工程包只携带地址。在本站导入时，复制有权读取的本地素材，同一文件只复制一次。"""
import logging
from pathlib import Path
import shutil
from uuid import uuid4

from ..models import Project
from .asset_files import local_path, media_folder


class BundleAssets:
    def __init__(self, root, user_id):
        self.root = Path(root).resolve()
        self.user_id = user_id
        self.urls = {}
        self.created = []
        self.missing = []
        # 先确认来源归属，再新建项目。包里的项目编号不能用来授权读文件。
        owned = Project.query.filter_by(user_id=user_id).with_entities(Project.project_id, Project.cover_url)
        self.projects = set()
        self.covers = set()
        for pid, cover in owned:
            self.projects.add(str(pid))
            if cover:
                self.covers.add(local_path(cover))

    def copy(self, project_id, url):
        if not url:
            return url
        if not isinstance(url, str) or len(url) > 255 or '\x00' in url:
            raise ValueError('素材地址格式不正确')
        rel = local_path(url)
        if not rel:
            if url.lstrip('/').startswith('static/'):
                raise ValueError('素材地址无效')
            return url  # 外部链接不发起请求
        if rel in self.urls:
            return self.urls[rel]
        parts = Path(rel).parts
        if len(parts) >= 3 and parts[0] == 'project':
            allowed = parts[1] in self.projects
        elif rel.startswith('uploads/covers/'):
            allowed = rel in self.covers
        elif len(parts) >= 3 and parts[0] in ('images', 'music', 'voice'):
            allowed = parts[1] == str(self.user_id)
        else:
            return url  # 站点公共资源或素材市场引用，不取得原项目的市场引用计数
        src = self.root / rel
        ext = src.suffix.lower()
        kind = media_folder(ext)
        if not kind:
            raise ValueError('工程包包含不支持的本地素材格式')
        dest = self.root / 'project' / str(project_id) / kind / (uuid4().hex + ext)
        new_url = '/static/' + dest.relative_to(self.root).as_posix()
        if dest.resolve() != dest:
            raise ValueError('导入目标目录异常')
        if allowed and src.resolve() == src and src.is_file() and src.stat().st_size:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with src.open('rb') as source, dest.open('xb') as out:
                self.created.append(dest)
                shutil.copyfileobj(source, out)
        else:
            # 不属于自己的文件和不存在的文件作同样处理，用户可在素材库补传。
            self.missing.append(new_url)
        self.urls[rel] = new_url
        return new_url

    def rollback(self):
        for path in self.created:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logging.getLogger(__name__).exception('清理未提交的导入素材失败')
