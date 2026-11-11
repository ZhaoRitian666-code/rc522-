# -*- coding: utf-8 -*-
"""子系统① 用户与权限：认证、用户、卡、柜门授权。"""
from .routes import auth_bp, perm_bp, user_bp

BLUEPRINTS = (auth_bp, user_bp, perm_bp)
