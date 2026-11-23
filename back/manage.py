# _*_ Coding:utf-8 _*_
from flask_migrate import Migrate
from app import create_app, db

# CORS、错误处理、鉴权都已收进 create_app，manage.py 只负责本地启动与迁移挂载
app = create_app('default')
migrate = Migrate(app, db)


if __name__ == '__main__':
    import os

    # use_reloader 默认跟随 debug=True，而 watchdog 会把整个 site-packages 也纳入监视：
    # 加载 torch/diffusers 时只要这些包内有文件变动，就会触发重载并 crash
    # （实测报 WinError 10038，表现为「后端莫名消失、日志无输出」）。
    # 需要热重载时显式设 FLASK_USE_RELOADER=1。
    use_reloader = os.environ.get('FLASK_USE_RELOADER', '0') == '1'
    app.run(debug=True, host='127.0.0.1', port=8088, use_reloader=use_reloader)
