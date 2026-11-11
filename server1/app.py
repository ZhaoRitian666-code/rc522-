# -*- coding: utf-8 -*-
"""

子系统划分与依赖方向：

    用户与权限（identity）  ←  试剂管理（reagent）  ←  存取记录（access）

每个子系统内部固定三层：
    路由层 routes.py  →  业务层 service.py  →  数据层 models.py
"""
from flask import Flask, render_template

from config import Config
from core.extensions import db, login_manager
from main_routes import main_bp
from subsystems.identity import BLUEPRINTS as IDENTITY_BLUEPRINTS
from subsystems.identity.models import (CardStatus, DeviceStatus, LockStatus,
                                        PermState, PermType, Role, User,
                                        UserStatus)
from subsystems.reagent import BLUEPRINTS as REAGENT_BLUEPRINTS
from subsystems.reagent.models import HazardLevel, ReagentStatus
from subsystems.access import BLUEPRINTS as ACCESS_BLUEPRINTS
from subsystems.access.models import OpType, RecordResult, RecordSource


def create_app(config_class=Config):
    """应用工厂"""
    app = Flask(__name__)
    app.config.from_object(config_class)

    # ---------- 初始化扩展 ----------
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = '请先登录后再访问该页面'
    login_manager.login_message_category = 'warning'

    # ---------- 注册蓝图：首页 + 三个子系统 ----------
    app.register_blueprint(main_bp)
    for bp in IDENTITY_BLUEPRINTS + REAGENT_BLUEPRINTS + ACCESS_BLUEPRINTS:
        app.register_blueprint(bp)

    # ---------- 模板常量 ----------
    @app.context_processor
    def inject_constants():
        """把状态码与中文映射注入所有模板，避免页面里写死字符串"""
        return dict(Role=Role, UserStatus=UserStatus, PermType=PermType,
                    PermState=PermState, CardStatus=CardStatus,
                    LockStatus=LockStatus, DeviceStatus=DeviceStatus,
                    ReagentStatus=ReagentStatus, HazardLevel=HazardLevel,
                    OpType=OpType, RecordResult=RecordResult,
                    RecordSource=RecordSource)

    # ---------- 错误页 ----------
    @app.errorhandler(403)
    def forbidden(_error):
        return render_template('errors/403.html'), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template('errors/404.html'), 404

    return app


@login_manager.user_loader
def load_user(user_id):
    """Flask-Login 用户加载回调"""
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


app = create_app()


if __name__ == '__main__':
    # 开发模式启动（热重载）
    app.run(host='0.0.0.0', port=5001, debug=True)
