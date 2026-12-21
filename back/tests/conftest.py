# -*- coding: utf-8 -*-
"""后端测试夹具：默认 SQLite 内存库，可用 TEST_DATABASE_URI 指定隔离的 MySQL 测试库。关闭缓存 / 异步 / 预热。

目标是不依赖 MySQL / Redis / Ollama / 本地模型权重，`python -m pytest tests -q`
在任意机器上直接可跑。为此需要抹平三处 SQLite 与 MySQL 的差异：

1. 主键类型：36 张表的主键都是 ``BigInteger``，而 SQLite 只把 ``INTEGER PRIMARY KEY``
   当 rowid 别名，``BIGINT PRIMARY KEY`` 不会自增（插入不带 id 直接 NOT NULL 失败）。
   这里在 create_all 之前统一给主键挂上 INTEGER 变体。
2. 连接池：``sqlite:///:memory:`` 由 Flask-SQLAlchemy 3.x 自动使用 StaticPool，
   建表与后续请求共享同一个连接，无需额外配置。
3. 函数：业务层用了 MySQL 的 ``char_length()``，SQLite 没有该内置函数，
   这里在连接建立时注册一个等价的 Python 实现。
"""
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import BigInteger, Integer, event
from sqlalchemy.engine import Engine
from werkzeug.security import generate_password_hash

from app import create_app, db
from app import models  # noqa: F401  导入即注册全部模型到 db.metadata
from app.models import Project, ProjectMember, User

DEFAULT_PASSWORD = 'pass123456'


def _patch_bigint_primary_keys():
    """把主键的 BigInteger 换成「SQLite 下用 INTEGER」的变体，恢复自增。"""
    for table in db.metadata.tables.values():
        for column in table.columns:
            if column.primary_key and isinstance(column.type, BigInteger):
                column.type = BigInteger().with_variant(Integer, 'sqlite')


@event.listens_for(Engine, 'connect')
def _register_sqlite_functions(dbapi_connection, connection_record):
    """补齐 SQLite 缺失的 MySQL 函数，避免业务查询在测试里报错。"""
    if type(dbapi_connection).__module__ == 'sqlite3':
        dbapi_connection.create_function(
            'char_length', 1, lambda value: len(value or ''))


_patch_bigint_primary_keys()


@pytest.fixture(scope='session')
def app():
    application = create_app('testing')
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture(autouse=True)
def _fresh_database(app):
    """每个用例一套干净的表结构，避免用例之间互相污染。"""
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def make_user(app):
    """创建用户并返回 ORM 对象；默认密码见 DEFAULT_PASSWORD。"""

    def _make(username='alice', email=None, password=DEFAULT_PASSWORD):
        row = User(
            email=email or f'{username}@example.com',
            username=username,
            password_hash=generate_password_hash(password),
            created_at=datetime.now(),
        )
        db.session.add(row)
        db.session.commit()
        return row

    return _make


@pytest.fixture()
def bearer(app):
    """按 user_id 现签一个 token，返回可直接用于请求的 headers。"""

    def _bearer(user_id):
        token = jwt.encode({
            'identity': int(user_id),
            'role': 'STUDENT',
            'exp': datetime.now(timezone.utc) + timedelta(hours=1),
        }, app.config['SECRET_KEY'], algorithm='HS256')
        return {'Authorization': f'Bearer {token}'}

    return _bearer


@pytest.fixture()
def make_project(app):
    """直接落库一个项目，跳过模板脚手架，便于精确控制初始状态。"""

    def _make(user_id, title='测试项目', genre='悬疑',
              template_type='线性叙事', is_public=False):
        row = Project(
            user_id=user_id,
            title=title,
            genre=genre,
            template_type=template_type,
            is_public=is_public,
        )
        db.session.add(row)
        db.session.commit()
        return row

    return _make


@pytest.fixture()
def make_member(app):
    """直接落库一条协作者记录（项目作者不入本表）。"""

    def _make(project_id, user_id, role='editor'):
        row = ProjectMember(project_id=project_id, user_id=user_id, role=role)
        db.session.add(row)
        db.session.commit()
        return row

    return _make
