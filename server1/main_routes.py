# -*- coding: utf-8 -*-
"""应用入口路由：首页与健康检查（不属于任何业务子系统）"""
from flask import Blueprint, current_app, jsonify, render_template, url_for
from flask_login import current_user

from subsystems.identity.models import Role

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    """系统首页"""
    if current_user.is_authenticated:
        if current_user.role in (Role.ADMIN, Role.TEACHER):
            user_url = url_for('users.index')
        else:
            user_url = url_for('users.detail', user_id=current_user.id)
    else:
        user_url = url_for('auth.login')
    return render_template('index.html', user_url=user_url)


@main_bp.route('/health')
def health():
    """健康检查接口（部署与测试用）"""
    return jsonify({
        'status': 'ok',
        'system': current_app.config['APP_NAME'],
        'subsystems': ['用户与权限', '试剂管理', '存取记录'],
    })
