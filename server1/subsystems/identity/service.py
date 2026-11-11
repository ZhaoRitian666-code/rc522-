# -*- coding: utf-8 -*-
"""
子系统① 用户与权限 —— 业务逻辑

对外提供两类接口：
    1. 管理接口：用户增改、卡绑定、三级授权（路由层调用）
    2. 判定接口：check_card / check_permission / verify_second_user
       供存取记录子系统在刷卡事件中调用，规则只有这一份实现。
"""
import re
from datetime import datetime

from core.errors import ServiceError
from core.extensions import db
from .models import (Card, CardStatus, DoorPermission, PermState, PermType,
                     Role, User, UserStatus)

USERNAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{2,31}$')
UID_RE = re.compile(r'^[0-9A-F]{8,20}$')
MIN_PASSWORD_LEN = 6
MAX_CARDS_PER_USER = 3


# ==================== 用户 ====================

def create_user(username, real_name, password, role=Role.STUDENT,
                student_no=None, lab=None, phone=None, status=UserStatus.ACTIVE):
    """新建用户"""
    username = (username or '').strip()
    real_name = (real_name or '').strip()
    student_no = (student_no or '').strip() or None

    if not USERNAME_RE.match(username):
        raise ServiceError('用户名需以字母开头，3~32 位字母、数字或下划线')
    if not real_name:
        raise ServiceError('姓名不能为空')
    if len(password or '') < MIN_PASSWORD_LEN:
        raise ServiceError(f'密码长度不能少于 {MIN_PASSWORD_LEN} 位')
    if role not in Role.LABELS:
        raise ServiceError('角色不正确')
    if status not in UserStatus.LABELS:
        raise ServiceError('账号状态不正确')
    if User.query.filter_by(username=username).first():
        raise ServiceError(f'用户名 {username} 已存在')
    if student_no and User.query.filter_by(student_no=student_no).first():
        raise ServiceError(f'学号/工号 {student_no} 已被使用')

    user = User(username=username, real_name=real_name, role=role,
                student_no=student_no, lab=lab or None, phone=phone or None,
                status=status)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def update_user(user, real_name=None, student_no=None, lab=None, phone=None,
                role=None, status=None):
    """修改用户资料（用户名不可改，避免破坏登录凭据）"""
    if real_name is not None:
        real_name = real_name.strip()
        if not real_name:
            raise ServiceError('姓名不能为空')
        user.real_name = real_name

    if student_no is not None:
        student_no = student_no.strip() or None
        if student_no:
            other = User.query.filter_by(student_no=student_no).first()
            if other and other.id != user.id:
                raise ServiceError(f'学号/工号 {student_no} 已被使用')
        user.student_no = student_no

    if lab is not None:
        user.lab = lab.strip() or None
    if phone is not None:
        user.phone = phone.strip() or None

    if role is not None:
        if role not in Role.LABELS:
            raise ServiceError('角色不正确')
        user.role = role
    if status is not None:
        if status not in UserStatus.LABELS:
            raise ServiceError('账号状态不正确')
        user.status = status

    db.session.commit()
    return user


def reset_password(user, new_password):
    """管理员重置密码"""
    if len(new_password or '') < MIN_PASSWORD_LEN:
        raise ServiceError(f'密码长度不能少于 {MIN_PASSWORD_LEN} 位')
    user.set_password(new_password)
    db.session.commit()


def change_own_password(user, old_password, new_password):
    """用户自行修改密码"""
    if not user.check_password(old_password):
        raise ServiceError('原密码不正确')
    if len(new_password or '') < MIN_PASSWORD_LEN:
        raise ServiceError(f'新密码长度不能少于 {MIN_PASSWORD_LEN} 位')
    if old_password == new_password:
        raise ServiceError('新密码不能与原密码相同')
    user.set_password(new_password)
    db.session.commit()


def set_status(user, status):
    """启用 / 禁用 / 置为待审核"""
    if status not in UserStatus.LABELS:
        raise ServiceError('账号状态不正确')
    if user.role == Role.ADMIN and status != UserStatus.ACTIVE:
        # 防止把最后一个管理员锁死
        active_admins = User.query.filter_by(role=Role.ADMIN, status=UserStatus.ACTIVE).count()
        if active_admins <= 1:
            raise ServiceError('至少需要保留一个可用的管理员账号')
    user.status = status
    db.session.commit()


# ==================== 卡 ====================

def normalize_uid(raw_uid):
    """规范化卡 UID：去空格、转大写、校验十六进制长度"""
    uid = (raw_uid or '').strip().replace(' ', '').replace('-', '').upper()
    if not UID_RE.match(uid):
        raise ServiceError('卡号格式不正确，应为 8~20 位十六进制字符（如 3ADC1756）')
    return uid


def bind_card(user, raw_uid):
    """绑定一张卡到用户"""
    uid = normalize_uid(raw_uid)

    existing = Card.query.filter_by(uid=uid).first()
    if existing:
        if existing.user_id == user.id:
            raise ServiceError('该卡已绑定到当前用户')
        raise ServiceError(f'该卡已绑定到 {existing.user.real_name}，请先在其名下解绑')

    if len(user.cards) >= MAX_CARDS_PER_USER:
        raise ServiceError(f'单个用户最多绑定 {MAX_CARDS_PER_USER} 张卡')

    card = Card(uid=uid, user_id=user.id, status=CardStatus.NORMAL)
    db.session.add(card)
    db.session.commit()
    return card


def unbind_card(card):
    """解绑（删除绑定关系；历史刷卡记录中的 card_uid 仍然保留）"""
    uid = card.uid
    db.session.delete(card)
    db.session.commit()
    return uid


def set_card_status(card, status):
    """挂失 / 恢复正常"""
    if status not in CardStatus.LABELS:
        raise ServiceError('卡状态不正确')
    card.status = status
    db.session.commit()


# ==================== 柜门授权（三级权限）====================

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


# ==================== 刷卡判定接口（供子系统③调用）====================

def check_card(uid):
    """校验卡与持卡人，返回 (card, 拒绝原因)"""
    card = Card.query.filter_by(uid=uid).first()
    if card is None:
        return None, '卡未绑定用户'

    user = card.user
    if user is None:
        return card, '卡未绑定用户'
    if card.status == CardStatus.LOST:
        return card, '卡片已挂失'
    if user.status == UserStatus.PENDING:
        return card, '账号待审核'
    if user.status != UserStatus.ACTIVE:
        return card, '账号已停用'
    return card, None


def check_permission(user, door):
    """校验用户对柜门的授权，返回 (permission, 拒绝原因)"""
    perm = DoorPermission.query.filter_by(user_id=user.id, door_id=door.id).first()
    if perm is None:
        return None, '无该柜门授权'

    state = perm.state
    if state == PermState.DISABLED:
        return perm, '授权已停用'
    if state == PermState.PENDING:
        return perm, '授权尚未生效'
    if state == PermState.EXPIRED:
        return perm, '授权已过期'
    return perm, None


def verify_second_user(raw_uid, primary_user, door):
    """双人核验：第二张卡必须是另一名在该柜门上同样有有效授权的用户"""
    if not (raw_uid or '').strip():
        return None, '该柜门需双人核验，请再刷一张卡'

    try:
        uid = normalize_uid(raw_uid)
    except ServiceError as exc:
        return None, f'核验卡：{exc}'

    if primary_user:
        own_cards = {c.uid for c in primary_user.cards}
        if uid in own_cards:
            return None, '双人核验不能使用本人的另一张卡'

    card, reason = check_card(uid)
    if reason:
        return None, f'核验人{reason}'
    if primary_user and card.user_id == primary_user.id:
        return None, '双人核验需要另一名用户'

    _perm, reason = check_permission(card.user, door)
    if reason:
        return None, f'核验人{reason}'

    return card.user, None
