# -*- coding: utf-8 -*-
"""
存取记录业务逻辑（子系统③）

    事件接入  record_event —— 硬件上报 / 模拟终端 / 手工补录共用同一入口
    统计      stats
    导出      export_workbook

设计要点：
    1. 每条记录四元绑定：人(user_id) — 柜(door_id) — 试剂(reagent_id) — 时间(event_time)，
       其中 person / door / time 由事件本身决定，reagent 由调用方指定（可为空）。
    2. 允许和拒绝都落库。拒绝记录保留 deny_reason，是安全审计与异常开门分析的数据来源。
    3. 本模块只“记录”，不改库存；库存增减由试剂管理的出入库操作负责，
       避免硬件刷卡（设备并不知道拿了几瓶）误改台账。
"""
import io
from datetime import date, datetime, time

from openpyxl import Workbook

from extensions import db
from models import (AccessRecord, Card, CardStatus, Door, DoorPermission,
                    OpType, PermState, PermType, Reagent, RecordResult,
                    RecordSource, UserStatus)
from services.user_service import ServiceError, normalize_uid

EXPORT_HEADERS = ['时间', '人员', '学号/工号', '卡号', '柜门', '试剂',
                  '操作', '数量', '结果', '拒绝原因', '核验人', '来源']


# ==================== 事件接入 ====================

def check_card(uid):
    """校验卡与持卡人，返回 (card, 拒绝原因)；模拟终端预检也复用此函数"""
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


def _check_permission(user, door):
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


def _check_verifier(raw_uid, primary_user, door):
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

    _perm, reason = _check_permission(card.user, door)
    if reason:
        return None, f'核验人{reason}'

    return card.user, None


def record_event(card_uid, door_id=None, reagent_id=None, op_type=None,
                 quantity=None, source=RecordSource.SIM, event_time=None,
                 verify_uid=None):
    """
    统一的刷卡事件入口。

    参数：
        card_uid    刷卡卡号（8~20 位十六进制）
        door_id     柜门 id；若只给了试剂，自动取该试剂的存放柜门
        reagent_id  试剂 id（可空；硬件刷卡通常由柜门反查外观）
        op_type     out=取用 / in=归还，默认取用
        quantity    数量（可空，由调用方给出）
        source      mqtt / sim / manual / legacy
        event_time  事件时间，默认当前时间
        verify_uid  双人核验时第二张卡的卡号

    返回 (record, ok)。无论允许还是拒绝都会落一条记录。
    卡号格式错误等参数级问题抛 ServiceError，不产生记录。
    """
    if source not in RecordSource.LABELS:
        raise ServiceError('记录来源不正确')

    op_type = op_type or OpType.OUT
    if op_type not in OpType.LABELS:
        raise ServiceError('操作类型不正确')

    uid = normalize_uid(card_uid)
    event_time = event_time or datetime.now()

    # ---------- 试剂与柜门 ----------
    reagent = None
    if reagent_id:
        reagent = db.session.get(Reagent, int(reagent_id))
        if reagent is None:
            raise ServiceError('试剂不存在')
        if not door_id and reagent.location_door_id:
            door_id = reagent.location_door_id

    door = db.session.get(Door, int(door_id)) if door_id else None

    try:
        quantity = float(quantity) if quantity not in (None, '') else None
    except (TypeError, ValueError):
        raise ServiceError('数量必须是数字')

    # ---------- 逐项校验，第一个不通过的原因即为拒绝原因 ----------
    reason = None
    card = None
    verifier = None

    card, reason = check_card(uid)

    if reason is None:
        if door is None:
            reason = '未指定柜门' if not door_id else '柜门不存在'
        else:
            _perm, reason = _check_permission(card.user, door)
            if reason is None and _perm.perm_type == PermType.DUAL:
                verifier, reason = _check_verifier(verify_uid, card.user, door)

    if reason is None and reagent is not None:
        if reagent.is_unavailable and op_type == OpType.OUT:
            reason = '试剂已过期锁定或已停用'
        elif (op_type == OpType.OUT and quantity is not None
              and reagent.quantity < quantity):
            reason = f'库存不足，当前仅 {reagent.quantity:g}{reagent.unit}'

    record = AccessRecord(
        card_uid=uid,
        user_id=card.user_id if card else None,
        door_id=door.id if door else None,
        reagent_id=reagent.id if reagent else None,
        op_type=op_type,
        quantity=quantity,
        result=RecordResult.DENIED if reason else RecordResult.ALLOWED,
        deny_reason=reason,
        verify_user_id=verifier.id if verifier else None,
        event_time=event_time,
        source=source,
    )
    db.session.add(record)
    db.session.commit()

    return record, reason is None


# ==================== 统计 ====================

def stats(user_id=None):
    """
    列表页统计：总量 / 今日 / 允许 / 拒绝 / 未知卡

    user_id 不为空时只统计该用户的记录（学生只看自己的数据，统计口径需一致）。
    """
    today_start = datetime.combine(date.today(), time.min)

    def scoped():
        query = AccessRecord.query
        if user_id is not None:
            query = query.filter(AccessRecord.user_id == user_id)
        return query

    total = scoped().count()
    today = scoped().filter(AccessRecord.event_time >= today_start).count()
    allowed = scoped().filter(AccessRecord.result == RecordResult.ALLOWED).count()
    denied = scoped().filter(AccessRecord.result == RecordResult.DENIED).count()
    unknown = scoped().filter(AccessRecord.user_id.is_(None)).count()

    return {'total': total, 'today': today, 'allowed': allowed,
            'denied': denied, 'unknown': unknown}


# ==================== 导出 ====================

def _style_header(ws):
    from openpyxl.styles import Alignment, Font, PatternFill

    fill = PatternFill('solid', fgColor='E7F1FF')
    font = Font(bold=True)
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal='center', vertical='center')

    widths = [20, 12, 14, 14, 12, 16, 8, 8, 8, 24, 12, 12]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = width


def _record_row(record):
    return [
        record.event_time.strftime('%Y-%m-%d %H:%M:%S') if record.event_time else '',
        record.user.real_name if record.user else '未知卡',
        record.user.student_no if record.user else '',
        record.card_uid or '',
        record.door.display_name if record.door else '',
        record.reagent.name if record.reagent else '',
        OpType.LABELS.get(record.op_type, ''),
        record.quantity if record.quantity is not None else '',
        record.result_label,
        record.deny_reason or '',
        record.verifier.real_name if record.verifier else '',
        record.source_label,
    ]


def export_workbook(records):
    """导出存取记录为 xlsx（返回 BytesIO）"""
    wb = Workbook()
    ws = wb.active
    ws.title = '存取记录'
    ws.append(EXPORT_HEADERS)

    for record in records:
        ws.append(_record_row(record))

    _style_header(ws)
    ws.freeze_panes = 'A2'

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer
