"""在隔离测试库上验证新旧玩家数据表的升降级与重复执行。"""
from pathlib import Path
from runpy import run_path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app import db


def test_progress_upgrade_preserves_existing_slots_and_guards_downgrade(make_user, make_project):
    uid = make_user().user_id
    pid = make_project(uid).project_id
    db.session.remove()
    path = Path(__file__).resolve().parents[1] / 'migrations' / 'versions'
    revision = run_path(str(path / '42d395eac6bf_separate_preview_progress.py'))
    with db.engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        revision['downgrade']()
        params = dict(uid=uid, pid=pid, state='{"position": 12}')
        conn.execute(sa.text(
            'INSERT INTO save_slots (user_id, project_id, slot, state_json, created_at, updated_at) '
            'VALUES (:uid, :pid, 0, :state, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)'), params)
        revision['upgrade']()
        revision['upgrade']()  # MySQL 在 DDL 后中断、尚未登记版本号时要能继续
        assert conn.scalar(sa.text('SELECT play_mode FROM save_slots')) == 'reader'
        conn.execute(sa.text(
            "INSERT INTO save_slots (user_id, project_id, slot, state_json, play_mode, created_at, updated_at) "
            "VALUES (:uid, :pid, 0, :state, 'draft', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"),
            dict(params, state='{"position": 99}'))
        with pytest.raises(RuntimeError, match='无法无损降级'):
            revision['downgrade']()
        assert conn.scalar(sa.text('SELECT count(*) FROM save_slots')) == 2
        for table, name, columns in revision['TABLES']:
            unique = sa.inspect(conn).get_unique_constraints(table)
            keys = {item['name']: item['column_names'] for item in unique}
            assert keys[name + '_mode'] == [*columns, 'play_mode']
            assert name not in keys
        conn.execute(sa.text("DELETE FROM save_slots WHERE play_mode='draft'"))
        revision['downgrade']()
        assert '12' in conn.scalar(sa.text('SELECT state_json FROM save_slots'))
        revision['upgrade']()
