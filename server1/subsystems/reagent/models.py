# -*- coding: utf-8 -*-
"""子系统② 试剂管理 —— 数据模型

只维护试剂台账主数据；库存数量的增减由存取记录子系统负责（见子系统③）。
"""
from datetime import date, datetime

from core.base import BaseModel
from core.extensions import db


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

    # 存放柜门属于用户与权限子系统的柜门主数据，这里是只读引用
    location_door = db.relationship('Door', foreign_keys=[location_door_id])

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
