# -*- coding: utf-8 -*-
"""
柜门权限服务 —— 三级权限机制

    单人授权 SINGLE：本人刷卡即可开启，长期有效直至撤销
    双人核验 DUAL  ：必须指定另一名核验人，两人先后确认才可开启
    临时授权 TEMP  ：必须设置失效时间，到点自动失效（超时自动锁定）

授权是否“当下有效”由 DoorPermission.state 实时计算，不依赖后台定时任务。
"""
from datetime import datetime

from extensions import db
from models import DoorPermission, PermType
from services.user_service import ServiceError


def parse_datetime(raw, field_name='时间'):
    """解析 <input type="datetime-local"> 提交的值，空值返回 None"""
    raw = (raw or '').strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        raise ServiceError(f'{field_name}格式不正确')


def grant(user, door, perm_type, valid_from=None, valid_to=None, verifier=None):
    """授予（或更新）某用户对某扇柜门的权限"""
    if perm_type not in PermType.LABELS:
        raise ServiceError('权限类型不正确')
    if door is None:
        raise ServiceError('请选择柜门')

    now = datetime.now()

    if perm_type == PermType.TEMP:
        if valid_to is None:
            raise ServiceError('临时授权必须设置失效时间')
    if valid_to and valid_to <= now:
        raise ServiceError('失效时间必须晚于当前时间')
    if valid_from and valid_to and valid_from >= valid_to:
        raise ServiceError('生效时间必须早于失效时间')

    if perm_type == PermType.DUAL:
        if verifier is None:
            raise ServiceError('双人核验必须指定核验人')
        if verifier.id == user.id:
            raise ServiceError('核验人不能是本人')
        if verifier.status != 'active':
            raise ServiceError('核验人账号不可用')
    else:
        verifier = None

    perm = DoorPermission.query.filter_by(user_id=user.id, door_id=door.id).first()
    if perm is None:
        perm = DoorPermission(user_id=user.id, door_id=door.id)
        db.session.add(perm)

    perm.perm_type = perm_type
    perm.valid_from = valid_from
    perm.valid_to = valid_to
    perm.verifier_id = verifier.id if verifier else None
    perm.enabled = True
    db.session.commit()
    return perm


def set_enabled(perm, enabled):
    """启用 / 停用授权"""
    perm.enabled = bool(enabled)
    db.session.commit()
    return perm


def revoke(perm):
    """撤销授权（软撤销，保留历史以便审计）"""
    return set_enabled(perm, False)


def active_permissions(user):
    """某用户当前生效中的授权"""
    return [p for p in user.permissions if p.state == 'active']
