# -*- coding: utf-8 -*-
"""子系统③ 存取记录 —— 数据模型

AccessRecord 是系统的核心数据：一条记录同时绑定
人(user_id) — 柜(door_id) — 试剂(reagent_id) — 时间(event_time)，
即“四方数据自动绑定”。
"""
from datetime import datetime

from core.base import BaseModel
from core.extensions import db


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


class AccessRecord(BaseModel):
    """
    存取记录表 —— 子系统核心

    记录只追加、不修改；允许和拒绝都落库，拒绝记录保留 deny_reason，
    是审计与异常分析的唯一数据来源。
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

    # 以下引用均从本子系统指向基础数据（用户/柜门/试剂），依赖方向单一
    user = db.relationship('User', foreign_keys=[user_id])
    verifier = db.relationship('User', foreign_keys=[verify_user_id])
    door = db.relationship('Door')
    reagent = db.relationship('Reagent')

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
