# -*- coding: utf-8 -*-
"""
用户与卡管理业务逻辑

所有校验失败统一抛 ServiceError，由接口层转成页面提示；
校验逻辑集中在这里，页面与将来的 REST 接口共用同一套规则。
"""
import re

from extensions import db
from models import Card, CardStatus, Role, User, UserStatus

USERNAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{2,31}$')
UID_RE = re.compile(r'^[0-9A-F]{8,20}$')
MIN_PASSWORD_LEN = 6
MAX_CARDS_PER_USER = 3


class ServiceError(Exception):
    """业务校验失败（消息可直接展示给用户）"""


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
