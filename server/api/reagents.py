# -*- coding: utf-8 -*-
"""子系统② 试剂管理：台账、库存、有效期、Excel 导入导出"""
from datetime import date, datetime, timedelta

from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, send_file, url_for)
from flask_login import current_user, login_required
from sqlalchemy import func

from extensions import db
from models import (AccessRecord, Door, HazardLevel, OpType, Reagent,
                    ReagentStatus)
from services import log_service, reagent_service
from services.user_service import ServiceError
from utils.decorators import staff_required

reagent_bp = Blueprint('reagents', __name__, url_prefix='/reagents')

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
    records = (AccessRecord.query.filter_by(reagent_id=reagent.id)
               .order_by(AccessRecord.event_time.desc()).limit(10).all())
    return render_template('reagents/detail.html', reagent=reagent,
                           records=records, op_types=list(OpType.LABELS.items()))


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
        expiry_date=reagent_service.parse_date_input(form.get('expiry_date')),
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
            reagent = reagent_service.create_reagent(**fields)
        except ServiceError as exc:
            flash(str(exc), 'danger')
            return render_template('reagents/form.html', reagent=None,
                                   data=request.form, doors=_door_choices(),
                                   hazard_choices=HAZARD_CHOICES,
                                   status_choices=STATUS_CHOICES)

        log_service.record('新增试剂', 'reagent', reagent.id,
                           f'{reagent.name}（{reagent.spec or "无规格"}）')
        db.session.commit()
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
            reagent_service.update_reagent(reagent, **fields)
        except ServiceError as exc:
            flash(str(exc), 'danger')
            return render_template('reagents/form.html', reagent=reagent,
                                   data=request.form, doors=_door_choices(),
                                   hazard_choices=HAZARD_CHOICES,
                                   status_choices=STATUS_CHOICES)

        log_service.record('编辑试剂', 'reagent', reagent.id,
                           f'{reagent.name}，库存 {reagent.quantity:g}{reagent.unit}')
        db.session.commit()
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


# ==================== 库存与状态 ====================

@reagent_bp.route('/<int:reagent_id>/stock', methods=['POST'])
@staff_required
def adjust_stock(reagent_id):
    """手工入库 / 出库，同时生成一条存取记录"""
    reagent = db.session.get(Reagent, reagent_id) or abort(404)
    op_type = request.form.get('op_type', '')
    quantity = request.form.get('quantity', '')

    try:
        reagent_service.adjust_stock(reagent, op_type, quantity, current_user)
    except ServiceError as exc:
        log_service.record('库存操作被拒绝', 'reagent', reagent.id, str(exc))
        db.session.commit()
        flash(str(exc), 'danger')
        return redirect(url_for('reagents.detail', reagent_id=reagent.id))

    log_service.record('库存调整', 'reagent', reagent.id,
                       f'{OpType.LABELS[op_type]} {quantity}{reagent.unit}，'
                       f'结存 {reagent.quantity:g}{reagent.unit}')
    db.session.commit()
    flash(f'{OpType.LABELS[op_type]}成功，当前库存 {reagent.quantity:g}{reagent.unit}',
          'success')
    return redirect(url_for('reagents.detail', reagent_id=reagent.id))


@reagent_bp.route('/<int:reagent_id>/status', methods=['POST'])
@staff_required
def change_status(reagent_id):
    reagent = db.session.get(Reagent, reagent_id) or abort(404)
    try:
        reagent_service.set_status(reagent, request.form.get('status', ''))
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('reagents.detail', reagent_id=reagent.id))

    log_service.record('修改试剂状态', 'reagent', reagent.id, reagent.status_label)
    db.session.commit()
    flash(f'试剂状态已改为「{reagent.status_label}」', 'success')
    return redirect(url_for('reagents.detail', reagent_id=reagent.id))


@reagent_bp.route('/sync-expired', methods=['POST'])
@staff_required
def sync_expired():
    """把已过期试剂批量置为过期锁定"""
    changed = reagent_service.sync_expired_status()
    if changed:
        log_service.record('同步过期锁定', 'reagent', None, f'锁定 {changed} 种试剂')
        db.session.commit()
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

    buffer = reagent_service.export_workbook(reagents)
    log_service.record('导出试剂台账', 'reagent', None, f'共 {len(reagents)} 条')
    db.session.commit()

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
    buffer = reagent_service.build_template()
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
        result = reagent_service.import_from_workbook(upload.stream)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('reagents.index'))

    log_service.record('导入试剂台账', 'reagent', None,
                       f'新增 {result["created"]}，更新 {result["updated"]}，'
                       f'异常 {len(result["errors"])}')
    db.session.commit()

    flash(f'导入完成：新增 {result["created"]} 条，更新 {result["updated"]} 条',
          'success')
    for message in result['errors']:
        flash(message, 'warning')
    return redirect(url_for('reagents.index'))
