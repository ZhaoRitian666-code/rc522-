# -*- coding: utf-8 -*-
"""子系统④ 预警管理：巡检生成、分类查看、处理流转"""
from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, url_for)
from flask_login import current_user
from sqlalchemy import case

from extensions import db
from models import (AccessRecord, Alert, AlertLevel, AlertStatus, AlertType,
                    Device, Door, Reagent)
from services import alert_service, log_service
from services.user_service import ServiceError
from utils.decorators import staff_required

alert_bp = Blueprint('alerts', __name__, url_prefix='/alerts')

TYPE_CHOICES = list(AlertType.LABELS.items())
LEVEL_CHOICES = list(AlertLevel.LABELS.items())
STATUS_CHOICES = [
    (AlertStatus.PENDING, AlertStatus.LABELS[AlertStatus.PENDING]),
    (AlertStatus.HANDLED, AlertStatus.LABELS[AlertStatus.HANDLED]),
    (AlertStatus.IGNORED, AlertStatus.LABELS[AlertStatus.IGNORED]),
    ('all', '全部'),
]


# ==================== 查询 ====================

def _filter_conditions():
    q = request.args.get('q', '').strip()
    alert_type = request.args.get('type', '').strip()
    level = request.args.get('level', '').strip()
    status = request.args.get('status', AlertStatus.PENDING).strip() or 'all'

    conditions = []
    if q:
        conditions.append(Alert.message.like(f'%{q}%'))
    if alert_type in AlertType.LABELS:
        conditions.append(Alert.alert_type == alert_type)
    if level in AlertLevel.LABELS:
        conditions.append(Alert.level == level)
    if status in AlertStatus.LABELS:
        conditions.append(Alert.status == status)

    meta = {'q': q, 'type': alert_type, 'level': level, 'status': status}
    return conditions, meta


def _query_alerts(conditions):
    stmt = db.select(Alert)
    for cond in conditions:
        stmt = stmt.where(cond)
    # 待处理强制排在最前，其次按时间倒序
    pending_first = case((Alert.status == AlertStatus.PENDING, 0), else_=1)
    return stmt.order_by(pending_first, Alert.created_at.desc(), Alert.id.desc())


# ==================== 列表 ====================

@alert_bp.route('/')
@staff_required
def index():
    """预警列表：进入页面时自动巡检一次"""
    result = alert_service.scan()
    if result['total']:
        flash(f'巡检完成，新增 {result["total"]} 条预警', 'info')

    conditions, meta = _filter_conditions()
    page = db.paginate(_query_alerts(conditions),
                       page=request.args.get('page', 1, type=int),
                       per_page=current_app.config['PAGE_SIZE'],
                       error_out=False)

    return render_template('alerts/list.html', page=page,
                           stats=alert_service.stats(),
                           type_counts=alert_service.counts_by_type(),
                           type_choices=TYPE_CHOICES,
                           level_choices=LEVEL_CHOICES,
                           status_choices=STATUS_CHOICES,
                           **meta)


@alert_bp.route('/scan', methods=['POST'])
@staff_required
def scan_now():
    """手工触发一次巡检"""
    result = alert_service.scan()
    if result['total']:
        log_service.record('预警巡检', 'alert', None, f'新增 {result["total"]} 条')
        db.session.commit()
        flash(f'巡检完成，新增 {result["total"]} 条预警', 'success')
    else:
        flash('巡检完成，没有发现新的异常', 'info')
    return redirect(url_for('alerts.index'))


# ==================== 详情 ====================

def _resolve_target(alert):
    """把 target_type/target_id 解析成具体对象与跳转地址"""
    if alert.target_type == 'reagent':
        obj = db.session.get(Reagent, alert.target_id)
        return obj, (url_for('reagents.detail', reagent_id=obj.id) if obj else None)
    if alert.target_type == 'door':
        obj = db.session.get(Door, alert.target_id)
        return obj, (url_for('records.index', door_id=obj.id) if obj else None)
    if alert.target_type == 'record':
        obj = db.session.get(AccessRecord, alert.target_id)
        return obj, (url_for('records.detail', record_id=obj.id) if obj else None)
    if alert.target_type == 'device':
        return db.session.get(Device, alert.target_id), None
    return None, None


@alert_bp.route('/<int:alert_id>')
@staff_required
def detail(alert_id):
    alert = db.session.get(Alert, alert_id) or abort(404)
    target, target_url = _resolve_target(alert)

    return render_template('alerts/detail.html', alert=alert, target=target,
                           target_url=target_url,
                           handle_choices=[
                               (AlertStatus.HANDLED, AlertStatus.LABELS[AlertStatus.HANDLED]),
                               (AlertStatus.IGNORED, AlertStatus.LABELS[AlertStatus.IGNORED]),
                           ])


# ==================== 处理 ====================

@alert_bp.route('/<int:alert_id>/handle', methods=['POST'])
@staff_required
def handle(alert_id):
    alert = db.session.get(Alert, alert_id) or abort(404)

    try:
        alert_service.handle(alert, request.form.get('status', ''),
                             request.form.get('note', ''), current_user)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('alerts.detail', alert_id=alert.id))

    log_service.record('处理预警', 'alert', alert.id,
                       f'{alert.status_label}：{alert.message[:80]}')
    db.session.commit()
    flash(f'预警已标记为「{alert.status_label}」', 'success')
    return redirect(url_for('alerts.index'))
