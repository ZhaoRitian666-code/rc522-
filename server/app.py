# -*- coding: utf-8 -*-
"""
实验室智能试剂存取终端 · 云端管理平台
Flask 应用入口

分层结构：
    表现层 templates/static → 应用层 api/ → 业务层 services/ → 数据层 models.py
    设备接入层 device/ 通过统一事件接口与业务层对接
"""
from flask import Flask, render_template

from config import Config
from extensions import db, login_manager
from api import register_blueprints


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

    # ---------- 注册蓝图 ----------
    register_blueprints(app)

    # ---------- 模板常量 ----------
    @app.context_processor
    def inject_constants():
        """把状态码与中文映射注入所有模板，避免在页面里写死字符串"""
        from models import (AlertLevel, AlertStatus, AlertType, CardStatus,
                            DeviceStatus, HazardLevel, LockStatus, OpType,
                            PermState, PermType, ReagentStatus, RecordResult,
                            RecordSource, Role, UserStatus)
        return dict(Role=Role, UserStatus=UserStatus, PermType=PermType,
                    PermState=PermState, CardStatus=CardStatus,
                    ReagentStatus=ReagentStatus, HazardLevel=HazardLevel,
                    OpType=OpType, RecordResult=RecordResult,
                    RecordSource=RecordSource, AlertType=AlertType,
                    AlertLevel=AlertLevel, AlertStatus=AlertStatus,
                    LockStatus=LockStatus, DeviceStatus=DeviceStatus)

    @app.context_processor
    def inject_alert_badge():
        """导航栏「预警管理」上的待处理角标（仅管理人员）"""
        from flask_login import current_user
        from models import Alert, AlertStatus, Role

        if not (current_user.is_authenticated
                and current_user.role in (Role.ADMIN, Role.TEACHER)):
            return {'pending_alert_count': 0}
        return {'pending_alert_count': Alert.query.filter_by(
            status=AlertStatus.PENDING).count()}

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
    from models import User
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


app = create_app()


if __name__ == '__main__':
    # 开发模式启动（热重载）
    app.run(host='0.0.0.0', port=5000, debug=True)
