# -*- coding: utf-8 -*-
"""
试剂管理业务逻辑

    台账维护  create / update
    库存调整  adjust_stock（出库/入库，同时写入一条四方绑定的存取记录）
    过期锁定  sync_expired_status
    导入导出  Excel（openpyxl）
"""
import io
from datetime import date, datetime

from openpyxl import Workbook, load_workbook

from extensions import db
from models import (AccessRecord, Door, HazardLevel, OpType, RecordResult,
                    RecordSource, Reagent, ReagentStatus)
from services.user_service import ServiceError

# Excel 列顺序（导入导出与模板共用，改动需同步）
HEADERS = ['试剂名称', 'CAS号', '规格', '单位', '数量', '危险等级',
           '存放柜门', '存放位置', '有效期', '低库存阈值', '状态']

MAX_IMPORT_ERRORS = 10


# ==================== 通用解析 ====================

def _to_float(raw, field, default=None, minimum=0):
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if default is not None:
            return default
        raise ServiceError(f'{field}不能为空')
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ServiceError(f'{field}必须是数字')
    if minimum is not None and value < minimum:
        raise ServiceError(f'{field}不能小于 {minimum}')
    return value


def _to_date(raw, field='有效期'):
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw

    text = str(raw).strip()
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ServiceError(f'{field}格式不正确，应为 2026-12-31')


def parse_date_input(raw, field='有效期'):
    """解析页面 <input type="date"> 的值"""
    return _to_date(raw, field)


def _check_common(name, hazard_level, status):
    name = (name or '').strip()
    if not name:
        raise ServiceError('试剂名称不能为空')
    if hazard_level not in HazardLevel.LABELS:
        raise ServiceError('危险等级不正确')
    if status not in ReagentStatus.LABELS:
        raise ServiceError('试剂状态不正确')
    return name


# ==================== 台账维护 ====================

def create_reagent(name, quantity=0, cas_no=None, spec=None, unit='瓶',
                   hazard_level=HazardLevel.NORMAL, location_door_id=None,
                   position=None, expiry_date=None, low_threshold=10,
                   status=ReagentStatus.NORMAL):
    name = _check_common(name, hazard_level, status)
    qty = _to_float(quantity, '数量', default=0)
    threshold = _to_float(low_threshold, '低库存阈值', default=10)

    reagent = Reagent(
        name=name,
        cas_no=(cas_no or '').strip() or None,
        spec=(spec or '').strip() or None,
        unit=(unit or '').strip() or '瓶',
        quantity=qty,
        hazard_level=hazard_level,
        location_door_id=location_door_id or None,
        position=(position or '').strip() or None,
        expiry_date=expiry_date,
        low_threshold=threshold,
        status=status,
    )
    db.session.add(reagent)
    db.session.commit()
    return reagent


def update_reagent(reagent, name, quantity, cas_no=None, spec=None, unit='瓶',
                   hazard_level=HazardLevel.NORMAL, location_door_id=None,
                   position=None, expiry_date=None, low_threshold=10,
                   status=ReagentStatus.NORMAL):
    name = _check_common(name, hazard_level, status)

    reagent.name = name
    reagent.quantity = _to_float(quantity, '数量', default=0)
    reagent.cas_no = (cas_no or '').strip() or None
    reagent.spec = (spec or '').strip() or None
    reagent.unit = (unit or '').strip() or '瓶'
    reagent.hazard_level = hazard_level
    reagent.location_door_id = location_door_id or None
    reagent.position = (position or '').strip() or None
    reagent.expiry_date = expiry_date
    reagent.low_threshold = _to_float(low_threshold, '低库存阈值', default=10)
    reagent.status = status
    db.session.commit()
    return reagent


def set_status(reagent, status):
    if status not in ReagentStatus.LABELS:
        raise ServiceError('试剂状态不正确')
    reagent.status = status
    db.session.commit()


# ==================== 库存调整 ====================

def adjust_stock(reagent, op_type, raw_quantity, operator, note=None):
    """
    手工入库 / 出库

    无论成功与否都写一条存取记录：
        成功 → result=allowed，并同步扣减/增加 reagent.quantity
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


def sync_expired_status():
    """把已过期且仍为「正常」的试剂置为「过期锁定」，返回处理数量"""
    changed = 0
    for reagent in Reagent.query.filter_by(status=ReagentStatus.NORMAL).all():
        if reagent.expiry_state() == 'expired':
            reagent.status = ReagentStatus.LOCKED
            changed += 1
    if changed:
        db.session.commit()
    return changed


# ==================== Excel 导出 ====================

def _style_header(ws):
    from openpyxl.styles import Alignment, Font, PatternFill

    fill = PatternFill('solid', fgColor='E7F1FF')
    font = Font(bold=True)
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal='center', vertical='center')

    widths = [22, 14, 12, 8, 10, 12, 14, 14, 14, 12, 12]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = width


def _reagent_row(reagent):
    return [
        reagent.name,
        reagent.cas_no or '',
        reagent.spec or '',
        reagent.unit or '',
        reagent.quantity,
        HazardLevel.LABELS.get(reagent.hazard_level, reagent.hazard_level),
        reagent.location_door.display_name if reagent.location_door else '',
        reagent.position or '',
        reagent.expiry_date.strftime('%Y-%m-%d') if reagent.expiry_date else '',
        reagent.low_threshold,
        ReagentStatus.LABELS.get(reagent.status, reagent.status),
    ]


def export_workbook(reagents):
    """导出试剂台账为 xlsx（返回 BytesIO）"""
    wb = Workbook()
    ws = wb.active
    ws.title = '试剂台账'
    ws.append(HEADERS)
    for reagent in reagents:
        ws.append(_reagent_row(reagent))

    _style_header(ws)
    ws.freeze_panes = 'A2'

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


def build_template():
    """导入模板：表头 + 一行示例"""
    wb = Workbook()
    ws = wb.active
    ws.title = '试剂台账'
    ws.append(HEADERS)
    ws.append(['无水乙醇', '64-17-5', '500ml', '瓶', 20, '易燃',
               '3 号柜门', 'A 层 2 格', '2027-06-30', 10, '正常'])

    _style_header(ws)
    ws.freeze_panes = 'A2'

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


# ==================== Excel 导入 ====================

def _build_door_map():
    mapping = {}
    for door in Door.query.all():
        mapping[door.display_name] = door
        mapping[str(door.door_no)] = door
        if door.label:
            mapping[door.label] = door
    return mapping


def _parse_hazard(raw):
    text = str(raw or '').strip()
    if not text:
        return HazardLevel.NORMAL
    if text in HazardLevel.LABELS:
        return text
    for code, label in HazardLevel.LABELS.items():
        if text == label:
            return code
    raise ServiceError(f'危险等级「{text}」无法识别')


def _parse_status(raw):
    text = str(raw or '').strip()
    if not text:
        return ReagentStatus.NORMAL
    if text in ReagentStatus.LABELS:
        return text
    for code, label in ReagentStatus.LABELS.items():
        if text == label:
            return code
    raise ServiceError(f'状态「{text}」无法识别')


def import_from_workbook(stream):
    """
    从 xlsx 导入台账

    按「名称 + 规格」匹配：已存在则更新，不存在则新增。
    返回 {'created': n, 'updated': n, 'errors': [...]}
    """
    try:
        wb = load_workbook(stream, data_only=True)
    except Exception:
        raise ServiceError('Excel 文件无法解析，请使用 .xlsx 格式的模板文件')

    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise ServiceError('文件内容为空')

    header = [str(c).strip() if c is not None else '' for c in rows[0][:len(HEADERS)]]
    if header != HEADERS:
        raise ServiceError('表头与模板不一致，请先下载导入模板')

    door_map = _build_door_map()

    # 第一遍：只做校验，不碰数据库
    prepared, errors = [], []
    for line_no, row in enumerate(rows[1:], start=2):
        values = list(row) + [None] * (len(HEADERS) - len(row))
        if all(v is None or str(v).strip() == '' for v in values[:len(HEADERS)]):
            continue
        try:
            name = str(values[0] or '').strip()
            if not name:
                raise ServiceError('试剂名称不能为空')

            door_text = str(values[6] or '').strip()
            door = None
            if door_text:
                door = door_map.get(door_text)
                if door is None:
                    raise ServiceError(f'存放柜门「{door_text}」不存在')

            prepared.append({
                'line': line_no,
                'name': name,
                'cas_no': str(values[1] or '').strip() or None,
                'spec': str(values[2] or '').strip() or None,
                'unit': str(values[3] or '').strip() or '瓶',
                'quantity': _to_float(values[4], '数量', default=0),
                'hazard_level': _parse_hazard(values[5]),
                'location_door_id': door.id if door else None,
                'position': str(values[7] or '').strip() or None,
                'expiry_date': _to_date(values[8]),
                'low_threshold': _to_float(values[9], '低库存阈值', default=10),
                'status': _parse_status(values[10]),
            })
        except ServiceError as exc:
            if len(errors) < MAX_IMPORT_ERRORS:
                errors.append(f'第 {line_no} 行：{exc}')
            else:
                errors.append('…更多错误已省略')

    # 第二遍：写入
    created = updated = 0
    for item in prepared:
        reagent = Reagent.query.filter_by(name=item['name'],
                                          spec=item['spec']).first()
        if reagent is None:
            reagent = Reagent(name=item['name'], spec=item['spec'])
            db.session.add(reagent)
            created += 1
        else:
            updated += 1

        reagent.cas_no = item['cas_no']
        reagent.unit = item['unit']
        reagent.quantity = item['quantity']
        reagent.hazard_level = item['hazard_level']
        reagent.location_door_id = item['location_door_id']
        reagent.position = item['position']
        reagent.expiry_date = item['expiry_date']
        reagent.low_threshold = item['low_threshold']
        reagent.status = item['status']

    db.session.commit()
    return {'created': created, 'updated': updated, 'errors': errors}
