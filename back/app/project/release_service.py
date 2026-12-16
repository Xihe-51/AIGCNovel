"""把公开状态、剧本快照和版本号放在同一笔事务中。"""
from .. import db
from ..models import Project, ProjectRelease
from .version_service import create_version


def freeze_legacy_public(project):
    pid = project.project_id
    releases = ProjectRelease.query.filter_by(project_id=pid)
    if not releases.with_entities(ProjectRelease.release_id).first():
        # 双重检查，避免并发编辑同时创建两条历史基线。
        Project.query.filter_by(project_id=pid).with_for_update().one()
        if not releases.with_for_update().first():
            stage_release(project, '保留升级前的公开版本')


def stage_release(project, notes='', *, version=None):
    """仅 flush，由调用者统一提交。回滚可直接重新指向已冻结的历史版本。"""
    pid = project.project_id
    Project.query.filter_by(project_id=pid).with_for_update().one()
    last = (ProjectRelease.query.filter_by(project_id=pid)
            .order_by(ProjectRelease.release_no.desc()).with_for_update().first())
    number = last.release_no + 1 if last else 1
    if version is None:
        version, _ = create_version(pid, project.user_id, f'发布 v{number}',
                                    dedupe=False, commit=False)
    release = ProjectRelease(project_id=pid, user_id=project.user_id,
                             version_id=version.version_id, release_no=number,
                             notes=str(notes or '').strip()[:500])
    db.session.add(release)
    project.is_public = True
    db.session.flush()
    return release, version
