# -*- coding: utf-8 -*-
"""
子系统③ 存取记录 —— 业务逻辑

    事件接入  record_event —— 硬件上报 / 模拟终端 / 手工补录共用同一入口
    库存变动  adjust_stock —— 手工出入库，是唯一修改 reagent.quantity 的业务入口
    统计      stats
    导出      export_workbook

设计要点：
    1. 每条记录四元绑定：人(user_id) — 柜(door_id) — 试剂(reagent_id) — 时间(event_time)。
    2. 允许和拒绝都落库。拒绝记录保留 deny_reason，是审计与异常分析的唯一数据来源。
    3. 刷卡判定调用子系统①的公开接口，规则不在本子系统重复实现。
    4. 库存变动属于“流水”，因此归本子系统；试剂子系统只维护台账主数据。
"""
import io
from datetime import date, datetime, time

from openpyxl import Workbook

from core.errors import ServiceError
from core.extensions import db
from subsystems.identity import service as identity_service
from subsystems.identity.models import Door, PermType
from subsystems.reagent.models import Reagent
from .models import AccessRecord, OpType, RecordResult, RecordSource

EXPORT_HEADERS = ['时间', '人员', '学号/工号', '卡号', '柜门', '试剂',
                  '操作', '数量', '结果', '拒绝原因', '核验人', '来源']


# ==================== 事件接入 ====================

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

    uid = identity_service.normalize_uid(card_uid)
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

    card, reason = identity_service.check_card(uid)

    if reason is None:
        if door is None:
            reason = '未指定柜门' if not door_id else '柜门不存在'
        else:
            _perm, reason = identity_service.check_permission(card.user, door)
            if reason is None and _perm.perm_type == PermType.DUAL:
                verifier, reason = identity_service.verify_second_user(
                    verify_uid, card.user, door)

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


# ==================== 手工库存变动 ====================

def adjust_stock(reagent, op_type, raw_quantity, operator):
    """
    手工入库 / 出库（教师或管理员在试剂详情页操作）

    无论成功与否都写一条存取记录：
        成功 → result=allowed，并同步增减 reagent.quantity
        失败 → result=denied + deny_reason，库存不变（保留异常痕迹）
    """
    if op_type not in OpType.LABELS:
        raise ServiceError('操作类型不正确')

    try:
        quantity = float(raw_quantity)
    except (TypeError, ValueError):
        raise ServiceError('数量必须是数字')
    if quantity <= 0:
        raise ServiceError('数量必须大于 0')

    reason = None
    if op_type == OpType.OUT:
        if reagent.is_unavailable:
            reason = '试剂已过期锁定或已停用，禁止出库'
        elif reagent.quantity < quantity:
            reason = f'库存不足，当前仅 {reagent.quantity:g}{reagent.unit}'

    record = AccessRecord(
        user_id=operator.id,
        door_id=reagent.location_door_id,
        reagent_id=reagent.id,
        op_type=op_type,
        quantity=quantity,
        result=RecordResult.DENIED if reason else RecordResult.ALLOWED,
        deny_reason=reason,
        event_time=datetime.now(),
        source=RecordSource.MANUAL,
    )
    db.session.add(record)

    if reason:
        db.session.commit()
        raise ServiceError(reason)

    reagent.quantity += quantity if op_type == OpType.IN else -quantity
    if reagent.quantity < 0:
        reagent.quantity = 0
    db.session.commit()
    return record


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
