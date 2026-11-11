# -*- coding: utf-8 -*-
"""
访问控制装饰器（RBAC）

用法：
    @admin_required                      # 仅管理员
    @role_required(Role.ADMIN, Role.TEACHER)   # 管理员或教师
"""
from functools import wraps

from flask import abort
from flask_login import current_user, login_required

from models import Role


def role_required(*roles):
    """限定只有指定角色的登录用户才能访问，否则返回 403"""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


# 常用组合
admin_required = role_required(Role.ADMIN)
# 实验室管理人员：管理员与教师（教师可管理卡与柜门授权，但不能增删账号）
staff_required = role_required(Role.ADMIN, Role.TEACHER)


def can_manage_user(user_id):
    """当前用户是否可以查看/管理某个用户：管理人员，或本人"""
    if not current_user.is_authenticated:
        return False
    if current_user.role in (Role.ADMIN, Role.TEACHER):
        return True
    return current_user.id == user_id
