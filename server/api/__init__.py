# -*- coding: utf-8 -*-
"""蓝图注册中心（各子系统蓝图在此统一注册）"""
from .main import main_bp
from .auth import auth_bp
from .users import user_bp
from .perms import perm_bp
from .reagents import reagent_bp
from .records import record_bp
from .alerts import alert_bp
from .system import system_bp
from .terminal import terminal_bp


def register_blueprints(app):
    """注册所有蓝图"""
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(perm_bp)
    app.register_blueprint(reagent_bp)
    app.register_blueprint(record_bp)
    app.register_blueprint(alert_bp)
    app.register_blueprint(system_bp)
    app.register_blueprint(terminal_bp)
