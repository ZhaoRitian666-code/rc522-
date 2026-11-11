# -*- coding: utf-8 -*-
"""
子系统③ 存取记录 —— 路由层

    事件接入    模拟刷卡 / 设备上报接口
    库存变动    手工出入库（唯一修改库存的入口）
    查询溯源    多维筛选、四方溯源、导出
"""
import hmac
from datetime import datetime, time

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, send_file, url_for)
from flask_login import current_user, login_required

from core.errors import ServiceError
from core.extensions import db
from subsystems.identity.decorators import staff_required
from subsystems.identity.models import Door, DoorPermission, Role, User
from subsystems.reagent.models import Reagent
from . import service
from .models import (AccessRecord, OpType, RecordResult, RecordSource)

record_bp = Blueprint('records', __name__, url_prefix='/records',
                      template_folder='templates')

RESULT_CHOICES = list(RecordResult.LABELS.items())
SOURCE_CHOICES = list(RecordSource.LABELS.items())
OP_CHOICES = list(OpType.LABELS.items())


# ==================== 查询 ====================

def _parse_day(raw, end=False):
    """把 2026-11-08 解析为当天 00:00:00 或 23:59:59"""
    if not raw:
        return None
    try:
        day = datetime.strptime(raw.strip(), '%Y-%m-%d').date()
    except ValueError:
        return None
    return datetime.combine(day, time.max if end else time.min)


def _filter_conditions():
    """根据 URL 参数生成过滤条件，列表与导出共用"""
    q = request.args.get('q', '').strip()
    result = request.args.get('result', '').strip()
    source = request.args.get('source', '').strip()
    op_type = request.args.get('op_type', '').strip()
    door_id = request.args.get('door_id', type=int)
    user_id = request.args.get('user_id', type=int)
    reagent_id = request.args.get('reagent_id', type=int)
    date_from = _parse_day(request.args.get('date_from'))
    date_to = _parse_day(request.args.get('date_to'), end=True)

    conditions = []

    # 学生只能看到自己的记录（在条件层强制，不依赖页面参数）
    if current_user.role == Role.STUDENT:
        conditions.append(AccessRecord.user_id == current_user.id)

    if q:
        like = f'%{q}%'
        conditions.append(db.or_(
            User.real_name.like(like),
            User.username.like(like),
            User.student_no.like(like),
            AccessRecord.card_uid.like(like),
            Reagent.name.like(like),
        ))
    if result in RecordResult.LABELS:
        conditions.append(AccessRecord.result == result)
    if source in RecordSource.LABELS:
        conditions.append(AccessRecord.source == source)
    if op_type in OpType.LABELS:
        conditions.append(AccessRecord.op_type == op_type)
    if door_id:
        conditions.append(AccessRecord.door_id == door_id)
    if user_id:
        conditions.append(AccessRecord.user_id == user_id)
    if reagent_id:
        conditions.append(AccessRecord.reagent_id == reagent_id)
    if date_from:
        conditions.append(AccessRecord.event_time >= date_from)
    if date_to:
        conditions.append(AccessRecord.event_time <= date_to)

    meta = {'q': q, 'result': result, 'source': source, 'op_type': op_type,
            'door_id': door_id, 'user_id': user_id, 'reagent_id': reagent_id,
            'date_from': request.args.get('date_from', ''),
            'date_to': request.args.get('date_to', '')}
    return conditions, meta


def _query_records(conditions):
    stmt = (db.select(AccessRecord)
            .outerjoin(User, AccessRecord.user_id == User.id)
            .outerjoin(Door, AccessRecord.door_id == Door.id)
            .outerjoin(Reagent, AccessRecord.reagent_id == Reagent.id))
    for cond in conditions:
        stmt = stmt.where(cond)
    return stmt.order_by(AccessRecord.event_time.desc(), AccessRecord.id.desc())


def _door_choices():
    return Door.query.order_by(Door.door_no.asc()).all()


# ==================== 列表 ====================

@record_bp.route('/')
@login_required
def index():
    """存取记录列表（学生仅本人，管理人员可查全部）"""
    conditions, meta = _filter_conditions()
    page = db.paginate(_query_records(conditions),
                       page=request.args.get('page', 1, type=int),
                       per_page=current_app.config['PAGE_SIZE'],
                       error_out=False)

    stats = service.stats(
        current_user.id if current_user.role == Role.STUDENT else None)

    return render_template('records/list.html', page=page,
                           stats=stats,
                           doors=_door_choices(),
                           result_choices=RESULT_CHOICES,
                           source_choices=SOURCE_CHOICES,
                           op_choices=OP_CHOICES,
                           reagents=_reagent_choices(),
                           is_staff=current_user.role in (Role.ADMIN, Role.TEACHER),
                           **meta)


def _reagent_choices():
    """模拟刷卡弹窗用：试剂按柜门分组，前端 JS 按柜门过滤"""
    reagents = (Reagent.query.order_by(Reagent.name.asc()).all())
    return [{'id': r.id, 'name': r.name, 'spec': r.spec or '',
             'door_id': r.location_door_id, 'quantity': r.quantity,
             'unit': r.unit, 'unavailable': r.is_unavailable}
            for r in reagents]


# ==================== 详情（四方溯源）====================

@record_bp.route('/<int:record_id>')
@login_required
def detail(record_id):
    record = db.session.get(AccessRecord, record_id) or abort(404)

    if current_user.role == Role.STUDENT and record.user_id != current_user.id:
        abort(403)

    permission = None
    if record.user_id and record.door_id:
        permission = DoorPermission.query.filter_by(
            user_id=record.user_id, door_id=record.door_id).first()

    # 同一人员 / 同一试剂 / 同一柜门的最近记录，用于横向溯源
    related = {
        'user': (AccessRecord.query
                 .filter(AccessRecord.user_id == record.user_id,
                         AccessRecord.id != record.id)
                 .order_by(AccessRecord.event_time.desc()).limit(5).all()
                 if record.user_id else []),
        'reagent': (AccessRecord.query
                    .filter(AccessRecord.reagent_id == record.reagent_id,
                            AccessRecord.id != record.id)
                    .order_by(AccessRecord.event_time.desc()).limit(5).all()
                    if record.reagent_id else []),
        'door': (AccessRecord.query
                 .filter(AccessRecord.door_id == record.door_id,
                         AccessRecord.id != record.id)
                 .order_by(AccessRecord.event_time.desc()).limit(5).all()
                 if record.door_id else []),
    }

    return render_template('records/detail.html', record=record,
                           permission=permission, related=related)


# ==================== 手工库存变动 ====================

@record_bp.route('/stock/<int:reagent_id>', methods=['POST'])
@staff_required
def adjust_stock(reagent_id):
    """
    手工入库 / 出库。

    库存变动同时产生一条四方绑定的存取记录，因此归本子系统；
    试剂详情页的库存表单提交到这里。
    """
    reagent = db.session.get(Reagent, reagent_id) or abort(404)
    op_type = request.form.get('op_type', '')
    quantity = request.form.get('quantity', '')

    try:
        service.adjust_stock(reagent, op_type, quantity, current_user)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('reagents.detail', reagent_id=reagent.id))

    flash(f'{OpType.LABELS[op_type]}成功，当前库存 {reagent.quantity:g}{reagent.unit}',
          'success')
    return redirect(url_for('reagents.detail', reagent_id=reagent.id))


# ==================== 导出 ====================

@record_bp.route('/export')
@staff_required
def export():
    conditions, _meta = _filter_conditions()
    records = db.session.execute(_query_records(conditions)).scalars().all()

    buffer = service.export_workbook(records)

    filename = f'存取记录_{datetime.now().strftime("%Y%m%d_%H%M")}.xlsx'
    return send_file(
        buffer,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


# ==================== 模拟刷卡 ====================

@record_bp.route('/simulate', methods=['POST'])
@staff_required
def simulate():
    """网页端模拟一次刷卡，走与硬件完全相同的事件入口"""
    try:
        record, ok = service.record_event(
            card_uid=request.form.get('card_uid', ''),
            door_id=request.form.get('door_id', type=int),
            reagent_id=request.form.get('reagent_id', type=int),
            op_type=request.form.get('op_type', OpType.OUT),
            quantity=request.form.get('quantity') or None,
            source=RecordSource.SIM,
            verify_uid=request.form.get('verify_uid') or None,
        )
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('records.index'))

    if ok:
        flash(f'刷卡成功：{record.user.real_name} 开启 '
              f'{record.door.display_name if record.door else "—"}', 'success')
    else:
        flash(f'刷卡被拒绝：{record.deny_reason}', 'warning')

    return redirect(url_for('records.detail', record_id=record.id))


# ==================== 设备事件接口（硬件 / MQTT 网关调用）====================

@record_bp.route('/api/event', methods=['POST'])
def api_event():
    """
    设备上报接口，供 ESP32 / MQTT 网关调用。

    鉴权：请求头 X-Device-Token 必须与配置 DEVICE_TOKEN 一致。
    请求体示例：
        {"card_uid": "3ADC1756", "door_no": 3, "reagent_id": 1,
         "op_type": "out", "quantity": 1, "event_time": "2026-11-08 10:00:00"}
    """
    token = request.headers.get('X-Device-Token', '')
    expected = str(current_app.config.get('DEVICE_TOKEN', ''))
    # 统一编码为字节比较，避免非 ASCII 请求头触发 TypeError
    if not expected or not hmac.compare_digest(token.encode('utf-8'),
                                               expected.encode('utf-8')):
        return jsonify(ok=False, error='设备令牌无效'), 401

    payload = request.get_json(silent=True) or {}

    door_id = payload.get('door_id')
    if door_id is None and payload.get('door_no') is not None:
        try:
            door_no = int(payload['door_no'])
        except (TypeError, ValueError):
            return jsonify(ok=False, error='door_no 必须是整数'), 400
        door = Door.query.filter_by(door_no=door_no).first()
        if door is None:
            return jsonify(ok=False, error=f'{door_no} 号柜门不存在'), 404
        door_id = door.id

    event_time = None
    if payload.get('event_time'):
        try:
            event_time = datetime.strptime(payload['event_time'], '%Y-%m-%d %H:%M:%S')
        except ValueError:
            return jsonify(ok=False, error='event_time 格式应为 YYYY-MM-DD HH:MM:SS'), 400

    try:
        record, ok = service.record_event(
            card_uid=payload.get('card_uid', ''),
            door_id=door_id,
            reagent_id=payload.get('reagent_id'),
            op_type=payload.get('op_type', OpType.OUT),
            quantity=payload.get('quantity'),
            source=RecordSource.MQTT,
            event_time=event_time,
            verify_uid=payload.get('verify_uid'),
        )
    except ServiceError as exc:
        return jsonify(ok=False, error=str(exc)), 400

    return jsonify(ok=ok, record=record.to_dict(),
                   reason=record.deny_reason,
                   user=record.user.real_name if record.user else None)
