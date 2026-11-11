# -*- coding: utf-8 -*-
"""子系统⑤ 系统管理：数据仪表盘、设备监控、操作日志、设备心跳接口"""
import hmac
from datetime import datetime

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, send_file, url_for)

from extensions import db
from models import Device, OpLog, User
from services import log_service, system_service
from services.user_service import ServiceError
from utils.decorators import admin_required, staff_required

system_bp = Blueprint('system', __name__, url_prefix='/system')


# ==================== 数据仪表盘 ====================

@system_bp.route('/')
@staff_required
def dashboard():
    return render_template('system/dashboard.html',
                           **system_service.dashboard())


# ==================== 设备监控 ====================

@system_bp.route('/devices')
@staff_required
def devices():
    return render_template('system/devices.html',
                           stats=system_service.device_stats(),
                           rows=system_service.device_rows())


@system_bp.route('/devices/<int:device_id>')
@staff_required
def device_detail(device_id):
    device = db.session.get(Device, device_id) or abort(404)
    return render_template('system/device_detail.html', device=device,
                           **system_service.device_detail(device))


@system_bp.route('/devices/<int:device_id>/heartbeat', methods=['POST'])
@staff_required
def simulate_heartbeat(device_id):
    """网页端模拟一次设备心跳（演示用，走与硬件相同的处理逻辑）"""
    device = db.session.get(Device, device_id) or abort(404)

    try:
        device, env = system_service.heartbeat(
            device.device_no,
            request.form.get('temperature'),
            request.form.get('humidity'))
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('system.device_detail', device_id=device.id))

    detail = '心跳已刷新' + ('，并写入一条环境数据' if env else '')
    log_service.record('模拟心跳', 'device', device.id, detail)
    db.session.commit()

    flash(f'{device.name} {detail}', 'success')
    return redirect(url_for('system.device_detail', device_id=device.id))


# ==================== 操作日志 ====================

def _parse_day(raw, end=False):
    from datetime import time
    if not raw:
        return None
    try:
        day = datetime.strptime(raw.strip(), '%Y-%m-%d').date()
    except ValueError:
        return None
    return datetime.combine(day, time.max if end else time.min)


def _log_conditions():
    q = request.args.get('q', '').strip()
    action = request.args.get('action', '').strip()
    operator_id = request.args.get('operator_id', type=int)
    date_from = _parse_day(request.args.get('date_from'))
    date_to = _parse_day(request.args.get('date_to'), end=True)

    conditions = []
    if q:
        like = f'%{q}%'
        conditions.append(db.or_(
            OpLog.action.like(like),
            OpLog.detail.like(like),
            OpLog.ip.like(like),
            User.real_name.like(like),
            User.username.like(like),
        ))
    if action:
        conditions.append(OpLog.action == action)
    if operator_id:
        conditions.append(OpLog.operator_id == operator_id)
    if date_from:
        conditions.append(OpLog.created_at >= date_from)
    if date_to:
        conditions.append(OpLog.created_at <= date_to)

    meta = {'q': q, 'action': action, 'operator_id': operator_id,
            'date_from': request.args.get('date_from', ''),
            'date_to': request.args.get('date_to', '')}
    return conditions, meta


def _query_logs(conditions):
    stmt = (db.select(OpLog)
            .outerjoin(User, OpLog.operator_id == User.id))
    for cond in conditions:
        stmt = stmt.where(cond)
    return stmt.order_by(OpLog.created_at.desc(), OpLog.id.desc())


def _log_operators():
    """出现过操作日志的人员，用于筛选下拉"""
    return (User.query.join(OpLog, OpLog.operator_id == User.id)
            .distinct().order_by(User.real_name.asc()).all())


@system_bp.route('/logs')
@admin_required
def logs():
    conditions, meta = _log_conditions()
    page = db.paginate(_query_logs(conditions),
                       page=request.args.get('page', 1, type=int),
                       per_page=current_app.config['PAGE_SIZE'],
                       error_out=False)

    return render_template('system/logs.html', page=page,
                           action_choices=system_service.log_actions(),
                           operators=_log_operators(), **meta)


@system_bp.route('/logs/export')
@admin_required
def export_logs():
    conditions, _meta = _log_conditions()
    rows = db.session.execute(_query_logs(conditions)).scalars().all()

    buffer = system_service.export_logs(rows)
    log_service.record('导出操作日志', 'log', None, f'共 {len(rows)} 条')
    db.session.commit()

    filename = f'操作日志_{datetime.now().strftime("%Y%m%d_%H%M")}.xlsx'
    return send_file(
        buffer,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


# ==================== 设备心跳接口（硬件调用）====================

@system_bp.route('/api/heartbeat', methods=['POST'])
def api_heartbeat():
    """
    设备心跳上报，供 ESP32 / MQTT 网关调用。

    请求头：X-Device-Token
    请求体：{"device_no": "RGC-001", "temperature": 24.6, "humidity": 56.0}
    """
    token = request.headers.get('X-Device-Token', '')
    expected = str(current_app.config.get('DEVICE_TOKEN', ''))
    # 统一编码为字节比较，避免非 ASCII 请求头触发 TypeError
    if not expected or not hmac.compare_digest(token.encode('utf-8'),
                                               expected.encode('utf-8')):
        return jsonify(ok=False, error='设备令牌无效'), 401

    payload = request.get_json(silent=True) or request.form

    try:
        device, env = system_service.heartbeat(
            payload.get('device_no'),
            payload.get('temperature'),
            payload.get('humidity'))
    except ServiceError as exc:
        return jsonify(ok=False, error=str(exc)), 400

    return jsonify(ok=True,
                   server_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                   device=device.to_dict(),
                   env=env.to_dict() if env else None)
