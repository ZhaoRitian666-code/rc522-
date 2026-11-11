# -*- coding: utf-8 -*-
"""
子系统① 用户与权限 —— 数据模型

本子系统是三个子系统中唯一不依赖其他业务子系统的基础层，
提供：用户、RFID 卡、终端设备、柜门、柜门授权五张表。

对外接口（供存取记录子系统调用）在 service.py：
    check_card / check_permission / verify_second_user
"""
from datetime import datetime

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from core.base import BaseModel
from core.extensions import db


# ==================== 枚举常量 ====================

class Role:
    """用户角色（RBAC）"""
    STUDENT = 'student'
    TEACHER = 'teacher'
    ADMIN = 'admin'
    LABELS = {STUDENT: '学生', TEACHER: '教师', ADMIN: '管理员'}


class UserStatus:
    ACTIVE = 'active'
    DISABLED = 'disabled'
    PENDING = 'pending'      # 自助注册后待管理员审核
    LABELS = {ACTIVE: '正常', DISABLED: '禁用', PENDING: '待审核'}


class CardStatus:
    NORMAL = 'normal'
    LOST = 'lost'
    LABELS = {NORMAL: '正常', LOST: '挂失'}


class PermType:
    """三级权限机制"""
    SINGLE = 'single'      # 单人授权
    DUAL = 'dual'          # 双人核验
    TEMP = 'temp'          # 临时授权
    LABELS = {SINGLE: '单人授权', DUAL: '双人核验', TEMP: '临时授权'}


class PermState:
    """授权在某一时刻的状态（由有效期实时计算，不落库）"""
    ACTIVE = 'active'
    PENDING = 'pending'
    EXPIRED = 'expired'
    DISABLED = 'disabled'
    LABELS = {ACTIVE: '生效中', PENDING: '未生效', EXPIRED: '已过期', DISABLED: '已停用'}


class LockStatus:
    LOCKED = 'locked'
    UNLOCKED = 'unlocked'
    LABELS = {LOCKED: '锁定', UNLOCKED: '开启'}


class DeviceStatus:
    ONLINE = 'online'
    OFFLINE = 'offline'
    LABELS = {ONLINE: '在线', OFFLINE: '离线'}


# ==================== 数据表 ====================

class User(BaseModel, UserMixin):
    """用户表"""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    real_name = db.Column(db.String(64), nullable=False)
    student_no = db.Column(db.String(32), unique=True, index=True)
    role = db.Column(db.String(16), nullable=False, default=Role.STUDENT, index=True)
    lab = db.Column(db.String(128))
    phone = db.Column(db.String(32))
    status = db.Column(db.String(16), nullable=False, default=UserStatus.ACTIVE)
    created_at = db.Column(db.DateTime, default=datetime.now)

    cards = db.relationship('Card', back_populates='user', lazy='select',
                            foreign_keys='Card.user_id')
    permissions = db.relationship('DoorPermission', back_populates='user', lazy='select',
                                  foreign_keys='DoorPermission.user_id')

    # ---------- 密码 ----------
    def set_password(self, raw_password):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password):
        return check_password_hash(self.password_hash, raw_password)

    # ---------- Flask-Login 接口 ----------
    @property
    def is_active(self):
        """账号被禁用时禁止登录"""
        return self.status == UserStatus.ACTIVE

    def get_id(self):
        return str(self.id)

    # ---------- 展示辅助 ----------
    @property
    def role_label(self):
        return Role.LABELS.get(self.role, self.role)

    @property
    def status_label(self):
        return UserStatus.LABELS.get(self.status, self.status)

    def has_role(self, *roles):
        return self.role in roles

    def __repr__(self):
        return f'<User {self.username} ({self.role})>'


class Card(BaseModel):
    """RFID 卡表（卡 UID ↔ 用户）"""
    __tablename__ = 'cards'

    id = db.Column(db.Integer, primary_key=True)
    uid = db.Column(db.String(32), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    status = db.Column(db.String(16), nullable=False, default=CardStatus.NORMAL)
    bind_time = db.Column(db.DateTime, default=datetime.now)

    user = db.relationship('User', back_populates='cards', foreign_keys=[user_id])

    @property
    def status_label(self):
        return CardStatus.LABELS.get(self.status, self.status)

    def __repr__(self):
        return f'<Card {self.uid}>'


class Device(BaseModel):
    """终端设备表（柜门的物理归属）"""
    __tablename__ = 'devices'

    id = db.Column(db.Integer, primary_key=True)
    device_no = db.Column(db.String(32), unique=True, nullable=False, index=True)
    name = db.Column(db.String(64), nullable=False)
    location = db.Column(db.String(128))
    status = db.Column(db.String(16), nullable=False, default=DeviceStatus.OFFLINE)
    last_heartbeat = db.Column(db.DateTime)

    doors = db.relationship('Door', back_populates='device', lazy='select')

    @property
    def status_label(self):
        return DeviceStatus.LABELS.get(self.status, self.status)

    def __repr__(self):
        return f'<Device {self.device_no}>'


class Door(BaseModel):
    """柜门表（一台设备对应 16 扇门）"""
    __tablename__ = 'doors'

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('devices.id'), nullable=False, index=True)
    door_no = db.Column(db.Integer, nullable=False)
    label = db.Column(db.String(64))
    lock_status = db.Column(db.String(16), nullable=False, default=LockStatus.LOCKED)

    device = db.relationship('Device', back_populates='doors')

    __table_args__ = (
        db.UniqueConstraint('device_id', 'door_no', name='uq_door_device_no'),
    )

    @property
    def lock_status_label(self):
        return LockStatus.LABELS.get(self.lock_status, self.lock_status)

    @property
    def display_name(self):
        return self.label or f'{self.door_no} 号柜门'

    def __repr__(self):
        return f'<Door {self.door_no}>'


class DoorPermission(BaseModel):
    """柜门权限表（三级权限机制）"""
    __tablename__ = 'door_permissions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    door_id = db.Column(db.Integer, db.ForeignKey('doors.id'), nullable=False, index=True)
    perm_type = db.Column(db.String(16), nullable=False, default=PermType.SINGLE)
    valid_from = db.Column(db.DateTime)
    valid_to = db.Column(db.DateTime)
    verifier_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    __table_args__ = (
        # 一个用户对一扇柜门只维护一条授权，重复授权走更新
        db.UniqueConstraint('user_id', 'door_id', name='uq_perm_user_door'),
    )

    user = db.relationship('User', foreign_keys=[user_id], back_populates='permissions')
    verifier = db.relationship('User', foreign_keys=[verifier_id])
    door = db.relationship('Door')

    @property
    def perm_type_label(self):
        return PermType.LABELS.get(self.perm_type, self.perm_type)

    @property
    def state(self):
        """授权状态：active / pending / expired / disabled（超时自动失效）"""
        if not self.enabled:
            return PermState.DISABLED
        now = datetime.now()
        if self.valid_from and now < self.valid_from:
            return PermState.PENDING
        if self.valid_to and now > self.valid_to:
            return PermState.EXPIRED
        return PermState.ACTIVE

    @property
    def state_label(self):
        return PermState.LABELS.get(self.state, self.state)

    def is_valid_now(self):
        """当前时刻该授权是否有效（启用 + 在有效期内）"""
        return self.state == PermState.ACTIVE

    def __repr__(self):
        return f'<DoorPermission user={self.user_id} door={self.door_id} {self.perm_type}>'
