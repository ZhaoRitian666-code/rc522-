# -*- coding: utf-8 -*-
"""阶段 H 模拟终端：网页端演示刷卡、开锁、环境上报的完整流程"""
from flask import Blueprint, jsonify, render_template, request

from extensions import db
from models import Device, OpType, RecordSource
from services import log_service, record_service, system_service, terminal_service
from services.user_service import ServiceError
from utils.decorators import staff_required

terminal_bp = Blueprint('terminal', __name__, url_prefix='/terminal')


# ==================== 页面 ====================

@terminal_bp.route('/')
@staff_required
def index():
    """模拟终端演示页（仅管理人员）"""
    return render_template('terminal/index.html', **terminal_service.page_data())


# ==================== 辅助 ====================

def _json_body():
    return request.get_json(silent=True) or {}


def _int_param(value, label):
    """把 JSON 里的 id 字段转为整数，格式不对按参数错误处理"""
    if value in (None, ''):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ServiceError(f'{label}参数不正确')


# ==================== 刷卡预检 ====================

@terminal_bp.route('/api/scan', methods=['POST'])
@staff_required
def api_scan():
    """
    刷卡预检：只返回卡与授权信息，不写存取记录。

    业务拒绝（未绑定 / 挂失 / 待审核 / 停用）返回 HTTP 200 + ok=false，
    便于页面原样展示拒绝原因。
    """
    try:
        result = terminal_service.scan_card(_json_body().get('uid', ''))
    except ServiceError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    return jsonify(**result)


# ==================== 开锁操作 ====================

@terminal_bp.route('/api/operate', methods=['POST'])
@staff_required
def api_operate():
    """
    模拟一次开锁：与硬件上报共用 record_service.record_event 入口。

    无论允许还是拒绝都会生成存取记录，并额外写一条操作日志。
    """
    data = _json_body()

    try:
        record, ok = record_service.record_event(
            card_uid=data.get('uid', ''),
            door_id=_int_param(data.get('door_id'), '柜门'),
            reagent_id=_int_param(data.get('reagent_id'), '试剂'),
            op_type=data.get('op_type') or OpType.OUT,
            quantity=data.get('quantity'),
            source=RecordSource.SIM,
            verify_uid=data.get('verify_uid') or None,
        )
    except ServiceError as exc:
        return jsonify(ok=False, error=str(exc)), 400

    detail = f'{record.card_uid} → {record.result_label}'
    if record.deny_reason:
        detail += f'（{record.deny_reason}）'
    log_service.record('模拟终端操作', 'record', record.id, detail)
    db.session.commit()

    return jsonify(ok=ok,
                   reason=record.deny_reason or '',
                   user=record.user.real_name if record.user else '未知卡',
                   record=terminal_service.record_payload(record))


# ==================== 环境上报 ====================

@terminal_bp.route('/api/env', methods=['POST'])
@staff_required
def api_env():
    """模拟终端上报温湿度，走与设备心跳相同的处理逻辑"""
    device = Device.query.order_by(Device.id.asc()).first()
    if device is None:
        return jsonify(ok=False, error='尚未注册终端设备'), 404

    data = _json_body()
    try:
        device, env = system_service.heartbeat(
            device.device_no,
            data.get('temperature'),
            data.get('humidity'))
    except ServiceError as exc:
        return jsonify(ok=False, error=str(exc)), 400

    parts = []
    if env is not None:
        if env.temperature is not None:
            parts.append(f'{env.temperature:g}℃')
        if env.humidity is not None:
            parts.append(f'{env.humidity:g}%')
    detail = ' / '.join(parts) or '仅刷新心跳'
    log_service.record('模拟终端环境上报', 'device', device.id, detail)
    db.session.commit()

    return jsonify(ok=True,
                   device=device.to_dict(),
                   env=env.to_dict() if env else None,
                   detail=detail,
                   online=True)
