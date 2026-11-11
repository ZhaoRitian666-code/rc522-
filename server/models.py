# -*- coding: utf-8 -*-
"""
数据模型 —— 10 张表

命名约定：
    数据库内部统一使用英文状态码，界面展示通过各 *Status.LABELS 映射为中文，
    避免中文字符串做业务判断导致的编码与比较问题。
"""
from datetime import datetime, date

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db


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


class HazardLevel:
    """试剂危险等级"""
    NORMAL = 'normal'
    FLAMMABLE = 'flammable'
    CORROSIVE = 'corrosive'
    TOXIC = 'toxic'
    EXPLOSIVE = 'explosive'
    CONTROLLED = 'controlled'    # 管制类（易制毒/易制爆）
    LABELS = {
        NORMAL: '普通',
        FLAMMABLE: '易燃',
        CORROSIVE: '腐蚀性',
        TOXIC: '有毒',
        EXPLOSIVE: '易爆',
        CONTROLLED: '管制类',
    }


class ReagentStatus:
    NORMAL = 'normal'
    LOCKED = 'locked'        # 过期锁定
    DISABLED = 'disabled'
    LABELS = {NORMAL: '正常', LOCKED: '过期锁定', DISABLED: '停用'}


class OpType:
    OUT = 'out'
    IN = 'in'
    LABELS = {OUT: '取用', IN: '归还'}


class RecordResult:
    ALLOWED = 'allowed'
    DENIED = 'denied'
    LABELS = {ALLOWED: '允许', DENIED: '拒绝'}


class RecordSource:
    MQTT = 'mqtt'
    SIM = 'sim'
    MANUAL = 'manual'
    LEGACY = 'legacy'
    LABELS = {MQTT: '硬件上报', SIM: '模拟终端', MANUAL: '手工录入', LEGACY: '历史迁移'}


class AlertType:
    LOW_STOCK = 'low_stock'
    EXPIRING = 'expiring'
    EXPIRED = 'expired'
    ABNORMAL_DOOR = 'abnormal_door'
    ENV = 'env'
    LABELS = {
        LOW_STOCK: '库存不足',
        EXPIRING: '试剂临期',
        EXPIRED: '试剂过期',
        ABNORMAL_DOOR: '异常开门',
        ENV: '环境异常',
    }


class AlertLevel:
    INFO = 'info'
    WARNING = 'warning'
    DANGER = 'danger'
    LABELS = {INFO: '提示', WARNING: '警告', DANGER: '严重'}


class AlertStatus:
    PENDING = 'pending'
    HANDLED = 'handled'
    IGNORED = 'ignored'
    LABELS = {PENDING: '待处理', HANDLED: '已处理', IGNORED: '已忽略'}


# ==================== 基类 ====================

class BaseModel(db.Model):
    """抽象基类：提供统一的序列化方法"""
    __abstract__ = True

    def to_dict(self, exclude=()):
        """转换为字典（datetime / date 自动转字符串，便于 JSON 序列化）"""
        result = {}
        for column in self.__table__.columns:
            if column.name in exclude:
                continue
            value = getattr(self, column.name)
            if isinstance(value, datetime):
                value = value.strftime('%Y-%m-%d %H:%M:%S')
            elif isinstance(value, date):
                value = value.strftime('%Y-%m-%d')
            result[column.name] = value
        return result


# ==================== ① 用户与权限 ====================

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
    access_records = db.relationship('AccessRecord', back_populates='user', lazy='select',
                                     foreign_keys='AccessRecord.user_id')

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
    """终端设备表"""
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
    access_records = db.relationship('AccessRecord', back_populates='door', lazy='select')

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


# ==================== ② 试剂管理 ====================

class Reagent(BaseModel):
    """试剂台账表"""
    __tablename__ = 'reagents'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False, index=True)
    cas_no = db.Column(db.String(32))
    spec = db.Column(db.String(64))
    unit = db.Column(db.String(16), default='瓶')
    quantity = db.Column(db.Float, nullable=False, default=0)
    hazard_level = db.Column(db.String(16), nullable=False, default=HazardLevel.NORMAL)
    location_door_id = db.Column(db.Integer, db.ForeignKey('doors.id'), index=True)
    position = db.Column(db.String(64))
    expiry_date = db.Column(db.Date, index=True)
    low_threshold = db.Column(db.Float, default=10)
    status = db.Column(db.String(16), nullable=False, default=ReagentStatus.NORMAL)
    created_at = db.Column(db.DateTime, default=datetime.now)

    location_door = db.relationship('Door', foreign_keys=[location_door_id])
    access_records = db.relationship('AccessRecord', back_populates='reagent', lazy='select')

    @property
    def hazard_label(self):
        return HazardLevel.LABELS.get(self.hazard_level, self.hazard_level)

    @property
    def status_label(self):
        return ReagentStatus.LABELS.get(self.status, self.status)

    @property
    def is_low_stock(self):
        """库存是否低于阈值"""
        return self.quantity is not None and self.low_threshold is not None \
            and self.quantity <= self.low_threshold

    @property
    def days_to_expiry(self):
        """距过期天数（无有效期返回 None，已过期为负数）"""
        if not self.expiry_date:
            return None
        return (self.expiry_date - date.today()).days

    def expiry_state(self, warn_days=7):
        """有效期状态：expired / expiring / normal / none"""
        days = self.days_to_expiry
        if days is None:
            return 'none'
        if days < 0:
            return 'expired'
        if days <= warn_days:
            return 'expiring'
        return 'normal'

    @property
    def is_unavailable(self):
        """是否不可出库：被停用、过期锁定或已过期"""
        return self.status != ReagentStatus.NORMAL or self.expiry_state() == 'expired'

    @property
    def location_label(self):
        """存放位置展示：柜门 + 具体位置"""
        if not self.location_door:
            return self.position or '—'
        label = self.location_door.display_name
        return f'{label} · {self.position}' if self.position else label

    def __repr__(self):
        return f'<Reagent {self.name} qty={self.quantity}{self.unit}>'


# ==================== ③ 存取记录 ====================

class AccessRecord(BaseModel):
    """
    存取记录表 —— 系统核心

    一条记录同时绑定：人(user_id) — 柜(door_id) — 试剂(reagent_id) — 时间(event_time)，
    即“四方数据自动绑定”，是溯源查询的基础。
    """
    __tablename__ = 'access_records'

    id = db.Column(db.Integer, primary_key=True)
    card_uid = db.Column(db.String(32), index=True)     # 刷卡原始 UID（未绑定时也留痕）
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    door_id = db.Column(db.Integer, db.ForeignKey('doors.id'), index=True)
    reagent_id = db.Column(db.Integer, db.ForeignKey('reagents.id'), index=True)
    op_type = db.Column(db.String(16))                  # out=取用 / in=归还
    quantity = db.Column(db.Float)
    result = db.Column(db.String(16), nullable=False, default=RecordResult.ALLOWED, index=True)
    deny_reason = db.Column(db.String(128))
    verify_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    event_time = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)
    source = db.Column(db.String(16), nullable=False, default=RecordSource.SIM)

    user = db.relationship('User', foreign_keys=[user_id], back_populates='access_records')
    verifier = db.relationship('User', foreign_keys=[verify_user_id])
    door = db.relationship('Door', back_populates='access_records')
    reagent = db.relationship('Reagent', back_populates='access_records')

    @property
    def op_type_label(self):
        return OpType.LABELS.get(self.op_type, self.op_type or '—')

    @property
    def result_label(self):
        return RecordResult.LABELS.get(self.result, self.result)

    @property
    def source_label(self):
        return RecordSource.LABELS.get(self.source, self.source)

    def __repr__(self):
        return f'<AccessRecord user={self.user_id} reagent={self.reagent_id} {self.result}>'


# ==================== ④ 预警管理 ====================

class Alert(BaseModel):
    """预警表"""
    __tablename__ = 'alerts'

    id = db.Column(db.Integer, primary_key=True)
    alert_type = db.Column(db.String(32), nullable=False, index=True)
    level = db.Column(db.String(16), nullable=False, default=AlertLevel.WARNING)
    target_type = db.Column(db.String(32))      # reagent / door / device
    target_id = db.Column(db.Integer)
    message = db.Column(db.String(256), nullable=False)
    status = db.Column(db.String(16), nullable=False, default=AlertStatus.PENDING, index=True)
    created_at = db.Column(db.DateTime, default=datetime.now, index=True)
    handled_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    handled_at = db.Column(db.DateTime)
    note = db.Column(db.String(256))

    handler = db.relationship('User', foreign_keys=[handled_by])

    @property
    def type_label(self):
        return AlertType.LABELS.get(self.alert_type, self.alert_type)

    @property
    def level_label(self):
        return AlertLevel.LABELS.get(self.level, self.level)

    @property
    def status_label(self):
        return AlertStatus.LABELS.get(self.status, self.status)

    def __repr__(self):
        return f'<Alert {self.alert_type} {self.level} {self.status}>'


# ==================== ⑤ 系统管理 ====================

class EnvRecord(BaseModel):
    """环境数据表（温湿度）"""
    __tablename__ = 'env_records'

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('devices.id'), nullable=False, index=True)
    temperature = db.Column(db.Float)
    humidity = db.Column(db.Float)
    record_time = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    device = db.relationship('Device')

    def __repr__(self):
        return f'<EnvRecord {self.temperature}℃ {self.humidity}%>'


class OpLog(BaseModel):
    """操作日志表（可审计、可追溯）"""
    __tablename__ = 'op_logs'

    id = db.Column(db.Integer, primary_key=True)
    operator_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    action = db.Column(db.String(64), nullable=False)
    target_type = db.Column(db.String(32))
    target_id = db.Column(db.Integer)
    detail = db.Column(db.String(512))
    ip = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, default=datetime.now, index=True)

    operator = db.relationship('User', foreign_keys=[operator_id])

    def __repr__(self):
        return f'<OpLog {self.action}>'
