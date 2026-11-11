# -*- coding: utf-8 -*-
"""
操作日志服务（子系统⑤ 数据来源）

约定：record() 只把日志加入当前事务，由调用方统一 commit，
      保证“业务成功才留日志”，不会出现业务回滚、日志却已落库的情况。
"""
from flask import has_request_context, request
from flask_login import current_user

from extensions import db
from models import OpLog


def record(action, target_type=None, target_id=None, detail=None, operator_id=None):
    """记录一条操作日志（不提交事务）"""
    if operator_id is None and current_user and current_user.is_authenticated:
        operator_id = current_user.id

    ip = request.remote_addr if has_request_context() else None
    if has_request_context() and request.headers.get('X-Forwarded-For'):
        ip = request.headers['X-Forwarded-For'].split(',')[0].strip()

    db.session.add(OpLog(
        operator_id=operator_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        detail=detail,
        ip=ip,
    ))
