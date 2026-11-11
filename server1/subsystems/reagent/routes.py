# -*- coding: utf-8 -*-
"""
子系统② 试剂管理 —— 路由层

台账查询、建档、编辑、有效期锁定、Excel 导入导出。
库存出入库在子系统③（/records/stock/<id>），因为那会生成存取记录。
"""
from datetime import date, datetime, timedelta

from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, send_file, url_for)
from flask_login import login_required
from sqlalchemy import func

from core.errors import ServiceError
from core.extensions import db
from subsystems.identity.decorators import staff_required
from subsystems.identity.models import Door
from . import service
from .models import HazardLevel, Reagent, ReagentStatus

reagent_bp = Blueprint('reagents', __name__, url_prefix='/reagents',
                       template_folder='templates')

HAZARD_CHOICES = list(HazardLevel.LABELS.items())
STATUS_CHOICES = list(ReagentStatus.LABELS.items())


# ==================== 查询条件 ====================

def _filter_conditions():
    """根据 URL 参数生成过滤条件，列表与导出共用"""
    q = request.args.get('q', '').strip()
    hazard = request.args.get('hazard', '').strip()
    status = request.args.get('status', '').strip()
    stock = request.args.get('stock', '').strip()
    expiry = request.args.get('expiry', '').strip()

    warn_days = current_app.config['EXPIRY_WARN_DAYS']
    today = date.today()
    warn_line = today + timedelta(days=warn_days)

    conditions = []
    if q:
        like = f'%{q}%'
        conditions.append(db.or_(Reagent.name.like(like), Reagent.cas_no.like(like)))
    if hazard in HazardLevel.LABELS:
        conditions.append(Reagent.hazard_level == hazard)
    if status in ReagentStatus.LABELS:
        conditions.append(Reagent.status == status)

    if stock == 'low':
        conditions.append(db.and_(Reagent.low_threshold.isnot(None),
                                  Reagent.quantity <= Reagent.low_threshold))
    elif stock == 'ok':
        conditions.append(db.and_(Reagent.low_threshold.isnot(None),
                                  Reagent.quantity > Reagent.low_threshold))

    if expiry == 'expired':
        conditions.append(db.and_(Reagent.expiry_date.isnot(None),
                                  Reagent.expiry_date < today))
    elif expiry == 'expiring':
        conditions.append(db.and_(Reagent.expiry_date.isnot(None),
                                  Reagent.expiry_date >= today,
                                  Reagent.expiry_date <= warn_line))
    elif expiry == 'normal':
        conditions.append(db.or_(Reagent.expiry_date.is_(None),
                                 Reagent.expiry_date > warn_line))

    meta = {'q': q, 'hazard': hazard, 'status': status,
            'stock': stock, 'expiry': expiry}
    return conditions, meta


def _query_reagents(conditions):
    stmt = db.select(Reagent)
    for cond in conditions:
        stmt = stmt.where(cond)
    return stmt.order_by(Reagent.id.desc())


def _stats():
    """台账统计：种类 / 总量 / 低库存 / 临期 / 过期"""
    warn_days = current_app.config['EXPIRY_WARN_DAYS']
    today = date.today()
    warn_line = today + timedelta(days=warn_days)

    return {
        'total': Reagent.query.count(),
        'quantity': db.session.query(
            func.coalesce(func.sum(Reagent.quantity), 0)).scalar(),
        'low': Reagent.query.filter(Reagent.low_threshold.isnot(None),
                                    Reagent.quantity <= Reagent.low_threshold).count(),
        'expiring': Reagent.query.filter(Reagent.expiry_date.isnot(None),
                                         Reagent.expiry_date >= today,
                                         Reagent.expiry_date <= warn_line).count(),
        'expired': Reagent.query.filter(Reagent.expiry_date.isnot(None),
                                        Reagent.expiry_date < today).count(),
    }


# ==================== 列表 ====================

@reagent_bp.route('/')
@login_required
def index():
    """试剂台账（登录即可查看，维护操作限管理人员）"""
    conditions, meta = _filter_conditions()
    stmt = _query_reagents(conditions)

    page = db.paginate(stmt,
                       page=request.args.get('page', 1, type=int),
                       per_page=current_app.config['PAGE_SIZE'],
                       error_out=False)

    return render_template('reagents/list.html', page=page, stats=_stats(),
                           hazard_choices=HAZARD_CHOICES,
                           status_choices=STATUS_CHOICES, **meta)


# ==================== 详情 ====================

@reagent_bp.route('/<int:reagent_id>')
@login_required
def detail(reagent_id):
    reagent = db.session.get(Reagent, reagent_id) or abort(404)
    return render_template('reagents/detail.html', reagent=reagent)


# ==================== 新增 / 编辑 ====================

def _form_fields(form):
    return dict(
        name=form.get('name', ''),
        quantity=form.get('quantity', 0),
        cas_no=form.get('cas_no', ''),
        spec=form.get('spec', ''),
        unit=form.get('unit', '瓶'),
        hazard_level=form.get('hazard_level', HazardLevel.NORMAL),
        location_door_id=form.get('location_door_id', type=int),
        position=form.get('position', ''),
        expiry_date=service.parse_date_input(form.get('expiry_date')),
        low_threshold=form.get('low_threshold', 10),
        status=form.get('status', ReagentStatus.NORMAL),
    )


def _door_choices():
    return Door.query.order_by(Door.door_no.asc()).all()


@reagent_bp.route('/new', methods=['GET', 'POST'])
@staff_required
def new():
    if request.method == 'POST':
        try:
            fields = _form_fields(request.form)
            reagent = service.create_reagent(**fields)
        except ServiceError as exc:
            flash(str(exc), 'danger')
            return render_template('reagents/form.html', reagent=None,
                                   data=request.form, doors=_door_choices(),
                                   hazard_choices=HAZARD_CHOICES,
                                   status_choices=STATUS_CHOICES)

        flash(f'试剂「{reagent.name}」已建档', 'success')
        return redirect(url_for('reagents.detail', reagent_id=reagent.id))

    return render_template('reagents/form.html', reagent=None, data={},
                           doors=_door_choices(), hazard_choices=HAZARD_CHOICES,
                           status_choices=STATUS_CHOICES)


@reagent_bp.route('/<int:reagent_id>/edit', methods=['GET', 'POST'])
@staff_required
def edit(reagent_id):
    reagent = db.session.get(Reagent, reagent_id) or abort(404)

    if request.method == 'POST':
        try:
            fields = _form_fields(request.form)
            service.update_reagent(reagent, **fields)
        except ServiceError as exc:
            flash(str(exc), 'danger')
            return render_template('reagents/form.html', reagent=reagent,
                                   data=request.form, doors=_door_choices(),
                                   hazard_choices=HAZARD_CHOICES,
                                   status_choices=STATUS_CHOICES)

        flash('试剂信息已更新', 'success')
        return redirect(url_for('reagents.detail', reagent_id=reagent.id))

    data = {
        'name': reagent.name,
        'cas_no': reagent.cas_no or '',
        'spec': reagent.spec or '',
        'unit': reagent.unit or '',
        'quantity': reagent.quantity,
        'hazard_level': reagent.hazard_level,
        'location_door_id': reagent.location_door_id,
        'position': reagent.position or '',
        'expiry_date': reagent.expiry_date.strftime('%Y-%m-%d') if reagent.expiry_date else '',
        'low_threshold': reagent.low_threshold,
        'status': reagent.status,
    }
    return render_template('reagents/form.html', reagent=reagent, data=data,
                           doors=_door_choices(), hazard_choices=HAZARD_CHOICES,
                           status_choices=STATUS_CHOICES)


# ==================== 状态 ====================

@reagent_bp.route('/<int:reagent_id>/status', methods=['POST'])
@staff_required
def change_status(reagent_id):
    reagent = db.session.get(Reagent, reagent_id) or abort(404)
    try:
        service.set_status(reagent, request.form.get('status', ''))
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('reagents.detail', reagent_id=reagent.id))

    flash(f'试剂状态已改为「{reagent.status_label}」', 'success')
    return redirect(url_for('reagents.detail', reagent_id=reagent.id))


@reagent_bp.route('/sync-expired', methods=['POST'])
@staff_required
def sync_expired():
    """把已过期试剂批量置为过期锁定"""
    changed = service.sync_expired_status()
    if changed:
        flash(f'已将 {changed} 种过期试剂置为「过期锁定」', 'success')
    else:
        flash('没有需要锁定的过期试剂', 'info')
    return redirect(url_for('reagents.index'))


# ==================== Excel ====================

@reagent_bp.route('/export')
@staff_required
def export():
    conditions, _meta = _filter_conditions()
    reagents = db.session.execute(_query_reagents(conditions)).scalars().all()

    buffer = service.export_workbook(reagents)

    filename = f'试剂台账_{datetime.now().strftime("%Y%m%d_%H%M")}.xlsx'
    return send_file(
        buffer,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@reagent_bp.route('/template')
@staff_required
def template():
    buffer = service.build_template()
    return send_file(
        buffer,
        as_attachment=True,
        download_name='试剂台账导入模板.xlsx',
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@reagent_bp.route('/import', methods=['POST'])
@staff_required
def import_reagents():
    upload = request.files.get('file')
    if upload is None or not upload.filename:
        flash('请选择要导入的 Excel 文件', 'danger')
        return redirect(url_for('reagents.index'))
    if not upload.filename.lower().endswith('.xlsx'):
        flash('仅支持 .xlsx 格式，请先下载模板', 'danger')
        return redirect(url_for('reagents.index'))

    try:
        result = service.import_from_workbook(upload.stream)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('reagents.index'))

    flash(f'导入完成：新增 {result["created"]} 条，更新 {result["updated"]} 条',
          'success')
    for message in result['errors']:
        flash(message, 'warning')
    return redirect(url_for('reagents.index'))
