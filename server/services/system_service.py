# -*- coding: utf-8 -*-
"""
系统管理业务逻辑（子系统⑤）

    设备在线判定  is_online() / refresh_device_status()
    设备心跳      heartbeat()
    数据仪表盘    dashboard()
    设备监控      device_stats() / device_rows() / device_detail()
    操作日志      log_actions() / export_logs()

设计要点：
    1. 设备“在线”以心跳时间判定，而不是只看数据库状态字段。
       心跳超过 DEVICE_OFFLINE_MINUTES 未刷新即视为离线，
       页面访问时顺带把过期状态刷回 offline，无需后台定时任务。
    2. 仪表盘所有统计都以“人—柜—试剂—时间”四方数据为来源，
       不额外维护汇总表，保证图表与存取记录永远一致。
"""
import io
from datetime import date, datetime, time, timedelta

from flask import current_app
from sqlalchemy import func

from extensions import db
from models import (AccessRecord, Alert, AlertStatus, Device, DeviceStatus,
                    Door, EnvRecord, HazardLevel, OpLog, Reagent, RecordResult,
                    User, UserStatus)
from services.user_service import ServiceError

# 日志导出列
LOG_EXPORT_HEADERS = ['时间', '操作人', '角色', '动作', '对象类型', '对象编号', '详情', 'IP']


# ==================== 设备在线判定 ====================

def is_online(device, now=None):
    """心跳未超时即在线（last_heartbeat 为空视为离线）"""
    if not device.last_heartbeat:
        return False
    now = now or datetime.now()
    timeout = timedelta(minutes=current_app.config['DEVICE_OFFLINE_MINUTES'])
    return now - device.last_heartbeat <= timeout


def refresh_device_status():
    """把心跳超时的设备状态刷为离线，返回变更数量"""
    changed = 0
    for device in Device.query.all():
        if device.status == DeviceStatus.ONLINE and not is_online(device):
            device.status = DeviceStatus.OFFLINE
            changed += 1
    if changed:
        db.session.commit()
    return changed


# ==================== 设备心跳 ====================

def _to_float(value, label):
    if value is None or value == '':
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ServiceError(f'{label}必须是数字')


def heartbeat(device_no, temperature=None, humidity=None):
    """
    处理一次设备心跳。

    返回 (device, env_record)；温度/湿度都可选，带了就同时落一条环境数据。
    """
    device_no = (device_no or '').strip()
    if not device_no:
        raise ServiceError('缺少设备编号')

    device = Device.query.filter_by(device_no=device_no).first()
    if device is None:
        raise ServiceError(f'设备 {device_no} 未注册')

    temperature = _to_float(temperature, '温度')
    humidity = _to_float(humidity, '湿度')
    if temperature is not None and not (-50 <= temperature <= 100):
        raise ServiceError('温度应在 -50 ~ 100℃ 之间')
    if humidity is not None and not (0 <= humidity <= 100):
        raise ServiceError('湿度应在 0 ~ 100% 之间')

    now = datetime.now()
    device.last_heartbeat = now
    device.status = DeviceStatus.ONLINE

    env = None
    if temperature is not None or humidity is not None:
        env = EnvRecord(device_id=device.id, temperature=temperature,
                        humidity=humidity, record_time=now)
        db.session.add(env)

    db.session.commit()
    return device, env


def _today_start():
    return datetime.combine(date.today(), time.min)


# ==================== 设备监控 ====================

def device_stats():
    """设备监控页顶部统计"""
    refresh_device_status()
    total = Device.query.count()
    online = Device.query.filter_by(status=DeviceStatus.ONLINE).count()
    return {
        'total': total,
        'online': online,
        'offline': total - online,
        'doors': Door.query.count(),
    }


def device_rows():
    """设备列表：在线状态、柜门数、今日刷卡次数、最近环境数据"""
    today_start = _today_start()
    rows = []

    for device in Device.query.order_by(Device.id).all():
        door_ids = [door.id for door in device.doors]
        records_today = 0
        if door_ids:
            records_today = AccessRecord.query.filter(
                AccessRecord.door_id.in_(door_ids),
                AccessRecord.event_time >= today_start).count()

        latest_env = (EnvRecord.query.filter_by(device_id=device.id)
                      .order_by(EnvRecord.record_time.desc()).first())

        rows.append({
            'device': device,
            'online': is_online(device),
            'door_count': len(door_ids),
            'records_today': records_today,
            'latest_env': latest_env,
        })
    return rows


def device_detail(device):
    """设备详情：柜门快照、最近环境曲线、最近刷卡记录"""
    today_start = _today_start()

    doors = []
    records_today = 0
    for door in sorted(device.doors, key=lambda d: d.door_no):
        latest = (AccessRecord.query.filter_by(door_id=door.id)
                  .order_by(AccessRecord.event_time.desc()).first())
        count = AccessRecord.query.filter(
            AccessRecord.door_id == door.id,
            AccessRecord.event_time >= today_start).count()
        records_today += count
        doors.append({
            'door': door,
            'latest_record': latest,
            'records_today': count,
        })

    latest_env = (EnvRecord.query.filter_by(device_id=device.id)
                  .order_by(EnvRecord.record_time.desc()).first())

    recent_records = (AccessRecord.query
                      .join(Door, AccessRecord.door_id == Door.id)
                      .filter(Door.device_id == device.id)
                      .order_by(AccessRecord.event_time.desc())
                      .limit(10).all())

    return {
        'online': is_online(device),
        'doors': doors,
        'records_today': records_today,
        'latest_env': latest_env,
        'env_series': env_series(device),
        'recent_records': recent_records,
    }


def env_series(device, hours=24, limit=96):
    """最近 24 小时环境曲线（最多 96 个点）"""
    since = datetime.now() - timedelta(hours=hours)
    rows = (EnvRecord.query
            .filter(EnvRecord.device_id == device.id,
                    EnvRecord.record_time >= since)
            .order_by(EnvRecord.record_time.asc())
            .limit(limit).all())

    return {
        'labels': [row.record_time.strftime('%m-%d %H:%M') for row in rows],
        'temperature': [row.temperature for row in rows],
        'humidity': [row.humidity for row in rows],
    }


# ==================== 数据仪表盘 ====================

def _trend(days):
    """最近 N 天存取趋势：允许 / 拒绝两条曲线"""
    start_day = date.today() - timedelta(days=days - 1)
    start = datetime.combine(start_day, time.min)

    rows = (db.session.query(func.date(AccessRecord.event_time).label('day'),
                             AccessRecord.result,
                             func.count(AccessRecord.id))
            .filter(AccessRecord.event_time >= start)
            .group_by('day', AccessRecord.result).all())

    buckets = {}
    for day, result, count in rows:
        buckets.setdefault(str(day), {})[result] = count

    labels, allowed, denied = [], [], []
    for offset in range(days):
        day = start_day + timedelta(days=offset)
        buckets_of_day = buckets.get(day.isoformat(), {})
        labels.append(day.strftime('%m-%d'))
        allowed.append(buckets_of_day.get(RecordResult.ALLOWED, 0))
        denied.append(buckets_of_day.get(RecordResult.DENIED, 0))

    return {'labels': labels, 'allowed': allowed, 'denied': denied}


def _result_pie(days):
    """最近 N 天允许 / 拒绝占比"""
    start = datetime.combine(date.today() - timedelta(days=days - 1), time.min)
    rows = (db.session.query(AccessRecord.result, func.count(AccessRecord.id))
            .filter(AccessRecord.event_time >= start)
            .group_by(AccessRecord.result).all())
    counts = dict(rows)

    return [
        {'name': RecordResult.LABELS[RecordResult.ALLOWED],
         'value': counts.get(RecordResult.ALLOWED, 0)},
        {'name': RecordResult.LABELS[RecordResult.DENIED],
         'value': counts.get(RecordResult.DENIED, 0)},
    ]


def _hazard_pie():
    """试剂危险等级分布（当前台账）"""
    rows = (db.session.query(Reagent.hazard_level, func.count(Reagent.id))
            .group_by(Reagent.hazard_level).all())

    return [{'name': HazardLevel.LABELS.get(level, level), 'value': count}
            for level, count in rows]


def _top_doors(days, limit=5):
    """最近 N 天使用次数最多的柜门"""
    start = datetime.combine(date.today() - timedelta(days=days - 1), time.min)
    rows = (db.session.query(Door.label, Door.door_no,
                             func.count(AccessRecord.id).label('n'))
            .join(AccessRecord, AccessRecord.door_id == Door.id)
            .filter(AccessRecord.event_time >= start)
            .group_by(Door.id)
            .order_by(func.count(AccessRecord.id).desc())
            .limit(limit).all())

    return {
        'labels': [label or f'{door_no} 号柜门' for label, door_no, _n in rows],
        'counts': [n for _label, _door_no, n in rows],
    }


def dashboard(days=None):
    """仪表盘所需的全部数据"""
    days = days or current_app.config['DASHBOARD_DAYS']
    refresh_device_status()
    today_start = _today_start()
    today = date.today()

    stats = {
        'users_total': User.query.count(),
        'users_active': User.query.filter_by(status=UserStatus.ACTIVE).count(),
        'reagents_total': Reagent.query.count(),
        'reagents_low': Reagent.query.filter(
            Reagent.low_threshold.isnot(None),
            Reagent.quantity <= Reagent.low_threshold).count(),
        'reagents_expired': Reagent.query.filter(
            Reagent.expiry_date.isnot(None),
            Reagent.expiry_date < today).count(),
        'records_today': AccessRecord.query.filter(
            AccessRecord.event_time >= today_start).count(),
        'records_allowed_today': AccessRecord.query.filter(
            AccessRecord.event_time >= today_start,
            AccessRecord.result == RecordResult.ALLOWED).count(),
        'records_denied_today': AccessRecord.query.filter(
            AccessRecord.event_time >= today_start,
            AccessRecord.result == RecordResult.DENIED).count(),
        'alerts_pending': Alert.query.filter_by(
            status=AlertStatus.PENDING).count(),
        'devices_total': Device.query.count(),
        'devices_online': Device.query.filter_by(
            status=DeviceStatus.ONLINE).count(),
        'doors_total': Door.query.count(),
    }

    recent_alerts = (Alert.query
                     .order_by(Alert.created_at.desc(), Alert.id.desc())
                     .limit(5).all())
    recent_records = (AccessRecord.query
                      .order_by(AccessRecord.event_time.desc(),
                                AccessRecord.id.desc())
                      .limit(5).all())

    return {
        'stats': stats,
        'days': days,
        'trend': _trend(days),
        'result_pie': _result_pie(days),
        'hazard_pie': _hazard_pie(),
        'top_doors': _top_doors(days),
        'recent_alerts': recent_alerts,
        'recent_records': recent_records,
    }


# ==================== 操作日志 ====================

def log_actions():
    """系统出现过的全部动作类型（用于筛选下拉）"""
    rows = (db.session.query(OpLog.action).distinct()
            .order_by(OpLog.action.asc()).all())
    return [row[0] for row in rows]


def export_logs(logs):
    """导出操作日志为 xlsx（返回 BytesIO）"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = '操作日志'
    ws.append(LOG_EXPORT_HEADERS)

    for log in logs:
        ws.append([
            log.created_at.strftime('%Y-%m-%d %H:%M:%S') if log.created_at else '',
            log.operator.real_name if log.operator else '系统',
            log.operator.role_label if log.operator else '',
            log.action,
            log.target_type or '',
            log.target_id if log.target_id is not None else '',
            log.detail or '',
            log.ip or '',
        ])

    fill = PatternFill('solid', fgColor='E7F1FF')
    font = Font(bold=True)
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal='center', vertical='center')

    widths = [20, 12, 8, 16, 12, 10, 52, 16]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = width

    ws.freeze_panes = 'A2'

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer
