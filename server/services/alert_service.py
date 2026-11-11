# -*- coding: utf-8 -*-
"""
预警管理业务逻辑（子系统④）

    巡检生成  scan()   —— 库存不足 / 临期 / 过期 / 异常开门 / 环境异常
    处理流转  handle() —— 待处理 → 已处理 / 已忽略
    统计      stats()

设计要点：
    1. 不使用后台定时任务：进入预警页或点击「立即巡检」时执行一次扫描。
       扫描是幂等的，重复执行不会重复生成同一条预警。
    2. 去重：同一类型 + 同一对象在 ALERT_DEDUP_HOURS 内只生成一条，
       避免每次刷新页面都刷出新预警。
    3. 预警不会因为条件消失而自动关闭，必须由管理人员显式处理或忽略，
       处理人、处理时间与备注全部留痕，满足安全审计要求。
"""
from datetime import date, datetime, time, timedelta

from flask import current_app

from extensions import db
from models import (AccessRecord, Alert, AlertLevel, AlertStatus, AlertType,
                    Device, Door, EnvRecord, Reagent, RecordResult)
from services.user_service import ServiceError

# 单次扫描最多处理多少条记录，避免历史数据过大时拖慢页面
MAX_SCAN_RECORDS = 500


# ==================== 公共 ====================

def _dedup_hours():
    return current_app.config['ALERT_DEDUP_HOURS']


def _recent_exists(alert_type, target_type, target_id):
    """同类型同对象在去重窗口内是否已有预警（含已处理的）"""
    since = datetime.now() - timedelta(hours=_dedup_hours())
    return db.session.query(Alert.id).filter(
        Alert.alert_type == alert_type,
        Alert.target_type == target_type,
        Alert.target_id == target_id,
        Alert.created_at >= since,
    ).first() is not None


def _create(alert_type, level, target_type, target_id, message):
    alert = Alert(alert_type=alert_type, level=level,
                  target_type=target_type, target_id=target_id,
                  message=message[:256], status=AlertStatus.PENDING)
    db.session.add(alert)
    return alert


# ==================== 试剂：库存 / 临期 / 过期 ====================

def _scan_reagents(counts):
    warn_days = current_app.config['EXPIRY_WARN_DAYS']

    for reagent in Reagent.query.all():
        label = reagent.name + (f'（{reagent.spec}）' if reagent.spec else '')

        # ---- 库存不足 ----
        if reagent.is_low_stock and not _recent_exists(
                AlertType.LOW_STOCK, 'reagent', reagent.id):
            _create(
                AlertType.LOW_STOCK, AlertLevel.WARNING, 'reagent', reagent.id,
                f'{label} 库存 {reagent.quantity:g}{reagent.unit}，'
                f'已低于阈值 {reagent.low_threshold:g}{reagent.unit}',
            )
            counts['low_stock'] += 1

        # ---- 有效期 ----
        state = reagent.expiry_state(warn_days)
        if state == 'expired' and not _recent_exists(
                AlertType.EXPIRED, 'reagent', reagent.id):
            _create(
                AlertType.EXPIRED, AlertLevel.DANGER, 'reagent', reagent.id,
                f'{label} 已于 {reagent.expiry_date:%Y-%m-%d} 过期 '
                f'{-reagent.days_to_expiry} 天，禁止出库',
            )
            counts['expired'] += 1

        elif state == 'expiring' and not _recent_exists(
                AlertType.EXPIRING, 'reagent', reagent.id):
            _create(
                AlertType.EXPIRING, AlertLevel.WARNING, 'reagent', reagent.id,
                f'{label} 将于 {reagent.expiry_date:%Y-%m-%d} 过期，'
                f'仅剩 {reagent.days_to_expiry} 天',
            )
            counts['expiring'] += 1


# ==================== 异常开门 ====================

def _scan_abnormal_doors(counts):
    now = datetime.now()
    lookback = now - timedelta(hours=24)
    window = now - timedelta(
        minutes=current_app.config['ABNORMAL_WINDOW_MINUTES'])
    threshold = current_app.config['ABNORMAL_THRESHOLD']

    # ---- 1) 未绑定卡 / 挂失卡：出现一次即为严重预警 ----
    suspicious = (AccessRecord.query
                  .filter(AccessRecord.result == RecordResult.DENIED,
                          AccessRecord.event_time >= lookback,
                          db.or_(AccessRecord.deny_reason.like('%卡未绑定用户%'),
                                 AccessRecord.deny_reason.like('%已挂失%')))
                  .order_by(AccessRecord.event_time.desc())
                  .limit(MAX_SCAN_RECORDS).all())

    for record in suspicious:
        if _recent_exists(AlertType.ABNORMAL_DOOR, 'record', record.id):
            continue
        door = db.session.get(Door, record.door_id) if record.door_id else None
        _create(
            AlertType.ABNORMAL_DOOR, AlertLevel.DANGER, 'record', record.id,
            f'检测到可疑卡 {record.card_uid or "—"} 尝试开启 '
            f'{door.display_name if door else "未知柜门"}：{record.deny_reason}',
        )
        counts['abnormal_door'] += 1

    # ---- 2) 同一人员对同一柜门短时间连续被拒：疑似试探 ----
    recent = (AccessRecord.query
              .filter(AccessRecord.result == RecordResult.DENIED,
                      AccessRecord.user_id.isnot(None),
                      AccessRecord.event_time >= window)
              .order_by(AccessRecord.event_time.desc())
              .limit(MAX_SCAN_RECORDS).all())

    groups = {}
    for record in recent:
        if not record.door_id:
            continue
        groups.setdefault((record.user_id, record.door_id), []).append(record)

    for (user_id, door_id), rows in groups.items():
        if len(rows) < threshold:
            continue
        if _recent_exists(AlertType.ABNORMAL_DOOR, 'door', door_id):
            continue

        latest = rows[0]
        user = latest.user
        door = db.session.get(Door, door_id)
        _create(
            AlertType.ABNORMAL_DOOR, AlertLevel.WARNING, 'door', door_id,
            f'{user.real_name if user else "用户"} 在 '
            f'{door.display_name if door else "柜门"} 连续 {len(rows)} 次刷卡被拒，'
            f'最近原因：{latest.deny_reason}',
        )
        counts['abnormal_door'] += 1


# ==================== 环境异常 ====================

def _scan_env(counts):
    temp_min = current_app.config['ENV_TEMP_MIN']
    temp_max = current_app.config['ENV_TEMP_MAX']
    humi_min = current_app.config['ENV_HUMIDITY_MIN']
    humi_max = current_app.config['ENV_HUMIDITY_MAX']

    for device in Device.query.all():
        latest = (EnvRecord.query.filter_by(device_id=device.id)
                  .order_by(EnvRecord.record_time.desc()).first())
        if latest is None:
            continue

        issues = []
        if latest.temperature is not None and latest.temperature > temp_max:
            issues.append(f'温度 {latest.temperature:g}℃ 高于上限 {temp_max:g}℃')
        elif latest.temperature is not None and latest.temperature < temp_min:
            issues.append(f'温度 {latest.temperature:g}℃ 低于下限 {temp_min:g}℃')
        if latest.humidity is not None and latest.humidity > humi_max:
            issues.append(f'湿度 {latest.humidity:g}% 高于上限 {humi_max:g}%')
        elif latest.humidity is not None and latest.humidity < humi_min:
            issues.append(f'湿度 {latest.humidity:g}% 低于下限 {humi_min:g}%')

        if not issues:
            continue
        if _recent_exists(AlertType.ENV, 'device', device.id):
            continue

        _create(
            AlertType.ENV, AlertLevel.DANGER, 'device', device.id,
            f'{device.name} 环境异常：' + '；'.join(issues),
        )
        counts['env'] += 1


# ==================== 扫描入口 ====================

def scan():
    """执行一次全量巡检，返回各类新增数量"""
    counts = {'low_stock': 0, 'expiring': 0, 'expired': 0,
              'abnormal_door': 0, 'env': 0}

    _scan_reagents(counts)
    _scan_abnormal_doors(counts)
    _scan_env(counts)

    counts['total'] = sum(counts.values())
    if counts['total']:
        db.session.commit()
    return counts


# ==================== 处理 ====================

def handle(alert, status, note, operator):
    """处理一条预警：已处理 / 已忽略"""
    if status not in (AlertStatus.HANDLED, AlertStatus.IGNORED):
        raise ServiceError('处理结果不正确')
    if alert.status != AlertStatus.PENDING:
        raise ServiceError('该预警已处理，请勿重复操作')

    alert.status = status
    alert.handled_by = operator.id
    alert.handled_at = datetime.now()
    alert.note = (note or '').strip()[:256] or None
    db.session.commit()
    return alert


# ==================== 统计 ====================

def stats():
    """预警统计：待处理 / 严重 / 今日新增 / 已处理"""
    today_start = datetime.combine(date.today(), time.min)

    return {
        'pending': Alert.query.filter_by(status=AlertStatus.PENDING).count(),
        'danger': Alert.query.filter_by(status=AlertStatus.PENDING,
                                        level=AlertLevel.DANGER).count(),
        'today': Alert.query.filter(Alert.created_at >= today_start).count(),
        'handled': Alert.query.filter_by(status=AlertStatus.HANDLED).count(),
    }


def counts_by_type():
    """按类型统计待处理数量，用于列表页的快捷筛选条"""
    rows = (db.session.query(Alert.alert_type, db.func.count(Alert.id))
            .filter(Alert.status == AlertStatus.PENDING)
            .group_by(Alert.alert_type).all())
    return {alert_type: count for alert_type, count in rows}
