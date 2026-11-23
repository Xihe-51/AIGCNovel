# _*_ Coding:utf-8 _*_
import os

from flask import Flask, jsonify
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
from config import config
from app.extensions import init_redis
from app.security import init_auth

db = SQLAlchemy()

# 静态文件根目录（back/app/static 的绝对路径）。
# 上传/删除素材一律用它拼路径，避免进程从不同工作目录启动时
# 把文件写到别处、或删除时找不到目标。
STATIC_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')


def _register_error_handlers(app):
    """统一错误出口：不管 404/405/413 还是未捕获异常，都返回 JSON。

    前端 request.ts 只认 {success, code, message} 结构；此前 404 由 manage.py
    返回 HTML，前端拿到的 body 无法解析，只能显示一个没有信息的失败提示。
    """

    @app.errorhandler(RequestEntityTooLarge)
    def _handle_too_large(error):
        limit = app.config.get('MAX_CONTENT_LENGTH') or 0
        limit_text = f'{limit // (1024 * 1024)}MB' if limit else '上限'
        return jsonify({
            'success': False,
            'code': 413,
            'message': f'上传内容超过大小上限（{limit_text}）',
        }), 413

    @app.errorhandler(HTTPException)
    def _handle_http_error(error):
        code = error.code or 500
        message = error.description if code >= 500 else (error.description or error.name)
        fallback = {
            400: '请求参数有误',
            401: '未登录或登录已过期，请重新登录',
            403: '没有操作权限',
            404: '接口不存在',
            405: '请求方法不被允许',
        }
        return jsonify({
            'success': False,
            'code': code,
            'message': fallback.get(code) or message,
        }), code

    # 测试（TESTING）与开发（DEBUG）下要让异常原样抛出，方便 pytest / 调试器定位问题；
    # 生产环境才兜住未捕获异常，避免把堆栈返回给前端。
    if not (app.testing or app.debug):
        @app.errorhandler(Exception)
        def _handle_unexpected(error):
            app.logger.exception('[error] 未处理异常: %s', error)
            try:
                db.session.rollback()
            except Exception:  # pragma: no cover - 回滚失败不掩盖原始错误
                pass
            return jsonify({
                'success': False,
                'code': 500,
                'message': '服务器内部错误，请稍后重试',
            }), 500


def create_app(config_name):
    app = Flask(__name__)
    # 配置所有的config变量
    app.config.from_object(config[config_name])
    config[config_name].init_app(app)
    db.init_app(app)

    # 跨域必须在应用工厂里开启：此前只挂在 manage.py，换 gunicorn/uwsgi
    # 用 create_app() 启动后前端会直接跨域失败。默认放开全部来源，
    # 生产可用 CORS_ORIGINS 收窄到具体域名（逗号分隔）。
    _cors_origins = app.config.get('CORS_ORIGINS') or '*'
    if isinstance(_cors_origins, str) and ',' in _cors_origins:
        _cors_origins = [origin.strip() for origin in _cors_origins.split(',') if origin.strip()]
    CORS(app, origins=_cors_origins)

    _register_error_handlers(app)

    # 安全提醒：默认 SECRET_KEY 只适合本地开发，生产环境必须换成随机值
    if str(app.config.get('SECRET_KEY') or '') in ('', 'ailab'):
        app.logger.warning(
            '[security] SECRET_KEY 仍是默认值，请在 back/.env 设置随机 SECRET_KEY；'
            '否则知道默认值即可伪造登录令牌'
        )

    # 初始化缓存层（不可用时自动降级，不阻塞启动）
    init_redis(app)

    # 确保新增表（save_slots 等）存在；create_all 只建缺失表，不改已有表结构。
    # 生产环境由 Alembic 迁移管理表结构，这里跳过，避免与 db upgrade 抢建表。
    if app.config.get('AUTO_CREATE_TABLES', True):
        try:
            from . import models  # noqa: F401  确保模型已注册
            with app.app_context():
                db.create_all()
        except Exception as e:  # pragma: no cover - 建表失败不阻塞启动
            app.logger.warning(f'[db] create_all 失败（可能无建表权限）: {e}')

    # 统一身份校验：除白名单外必须携带有效 JWT（此前只认 X-User-Id，可任意伪造）
    init_auth(app)

    # 预热重型 AI 后端模块（torch/diffusers/transformers），避免首次 /ai/health 阻塞 30s+
    # 测试与 CI 通过 HEALTH_WARMUP=false 关闭，避免无谓加载本地大模型依赖。
    if app.config.get('HEALTH_WARMUP', True):
        try:
            from app.ai.health_warmup import start_warmup
            start_warmup(app)
        except Exception as e:  # pragma: no cover - 预热失败不影响启动
            app.logger.warning(f'[health] 预热任务启动失败: {e}')

    from app.ai import ai as ai_blueprint
    app.register_blueprint(ai_blueprint, url_prefix="/ai")
    from app.user import user as user_blueprint
    app.register_blueprint(user_blueprint, url_prefix="/user")
    from app.project import project as project_blueprint
    app.register_blueprint(project_blueprint, url_prefix="/project")
    return app
