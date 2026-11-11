# -*- coding: utf-8 -*-
"""子系统① 用户与权限：用户管理 + 卡绑定"""
from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, url_for)
from flask_login import current_user, login_required

from extensions import db
from models import (AccessRecord, Card, Door, DoorPermission, PermType, Role,
                    User, UserStatus)
from services import log_service, user_service
from services.user_service import ServiceError
from utils.decorators import admin_required, can_manage_user, staff_required

user_bp = Blueprint('users', __name__, url_prefix='/users')

ROLE_CHOICES = list(Role.LABELS.items())
STATUS_CHOICES = list(UserStatus.LABELS.items())


# ==================== 列表 ====================

@user_bp.route('/')
@staff_required
def index():
    """用户列表：支持关键字搜索与角色/状态筛选"""
    q = request.args.get('q', '').strip()
    role = request.args.get('role', '').strip()
    status = request.args.get('status', '').strip()

    stmt = db.select(User)
    if q:
        like = f'%{q}%'
        stmt = stmt.where(db.or_(User.username.like(like),
                                 User.real_name.like(like),
                                 User.student_no.like(like)))
    if role in Role.LABELS:
        stmt = stmt.where(User.role == role)
    if status in UserStatus.LABELS:
        stmt = stmt.where(User.status == status)
    stmt = stmt.order_by(User.id.asc())

    page = db.paginate(stmt,
                       page=request.args.get('page', 1, type=int),
                       per_page=current_app.config['PAGE_SIZE'],
                       error_out=False)

    return render_template('users/list.html', page=page, q=q, role=role,
                           status=status, role_choices=ROLE_CHOICES,
                           status_choices=STATUS_CHOICES)


# ==================== 详情 ====================

@user_bp.route('/<int:user_id>')
@login_required
def detail(user_id):
    """用户详情：卡、柜门授权、最近存取记录"""
    user = db.session.get(User, user_id) or abort(404)
    if not can_manage_user(user_id):
        abort(403)

    doors = Door.query.order_by(Door.door_no.asc()).all()
    verifiers = User.query.filter(User.status == UserStatus.ACTIVE,
                                  User.id != user.id).order_by(User.real_name).all()
    records = (AccessRecord.query.filter_by(user_id=user.id)
               .order_by(AccessRecord.event_time.desc()).limit(10).all())
    permissions = (DoorPermission.query.filter_by(user_id=user.id)
                   .join(Door, DoorPermission.door_id == Door.id)
                   .order_by(Door.door_no.asc()).all())

    return render_template('users/detail.html', user=user, doors=doors,
                           verifiers=verifiers, records=records,
                           permissions=permissions,
                           perm_types=list(PermType.LABELS.items()))


# ==================== 新增 / 编辑 ====================

@user_bp.route('/new', methods=['GET', 'POST'])
@admin_required
def new():
    """新建用户（管理员）"""
    if request.method == 'POST':
        password = request.form.get('password', '')
        if password != request.form.get('confirm', ''):
            flash('两次输入的密码不一致', 'danger')
            return render_template('users/form.html', user=None, data=request.form,
                                   role_choices=ROLE_CHOICES, status_choices=STATUS_CHOICES)

        try:
            user = user_service.create_user(
                username=request.form.get('username'),
                real_name=request.form.get('real_name'),
                password=password,
                role=request.form.get('role', Role.STUDENT),
                student_no=request.form.get('student_no'),
                lab=request.form.get('lab'),
                phone=request.form.get('phone'),
                status=request.form.get('status', UserStatus.ACTIVE),
            )
        except ServiceError as exc:
            flash(str(exc), 'danger')
            return render_template('users/form.html', user=None, data=request.form,
                                   role_choices=ROLE_CHOICES, status_choices=STATUS_CHOICES)

        log_service.record('新建用户', 'user', user.id,
                           f'{user.real_name}（{user.username}）角色：{user.role_label}')
        db.session.commit()
        flash(f'用户「{user.real_name}」创建成功', 'success')
        return redirect(url_for('users.detail', user_id=user.id))

    return render_template('users/form.html', user=None, data={},
                           role_choices=ROLE_CHOICES, status_choices=STATUS_CHOICES)


@user_bp.route('/<int:user_id>/edit', methods=['GET', 'POST'])
@admin_required
def edit(user_id):
    """编辑用户资料与角色（管理员）"""
    user = db.session.get(User, user_id) or abort(404)

    if request.method == 'POST':
        old_role = user.role
        try:
            user_service.update_user(
                user,
                real_name=request.form.get('real_name'),
                student_no=request.form.get('student_no'),
                lab=request.form.get('lab'),
                phone=request.form.get('phone'),
                role=request.form.get('role', user.role),
                status=request.form.get('status', user.status),
            )
        except ServiceError as exc:
            flash(str(exc), 'danger')
            return render_template('users/form.html', user=user, data=request.form,
                                   role_choices=ROLE_CHOICES, status_choices=STATUS_CHOICES)

        detail = f'角色 {Role.LABELS.get(old_role)} → {user.role_label}，状态 {user.status_label}'
        log_service.record('编辑用户', 'user', user.id, detail)
        db.session.commit()
        flash('用户信息已更新', 'success')
        return redirect(url_for('users.detail', user_id=user.id))

    data = {
        'username': user.username,
        'real_name': user.real_name,
        'student_no': user.student_no or '',
        'lab': user.lab or '',
        'phone': user.phone or '',
        'role': user.role,
        'status': user.status,
    }
    return render_template('users/form.html', user=user, data=data,
                           role_choices=ROLE_CHOICES, status_choices=STATUS_CHOICES)


# ==================== 状态 / 密码 ====================

@user_bp.route('/<int:user_id>/status', methods=['POST'])
@admin_required
def change_status(user_id):
    """启用 / 禁用 / 审核通过"""
    user = db.session.get(User, user_id) or abort(404)
    status = request.form.get('status', '')
    old_label = user.status_label
    try:
        user_service.set_status(user, status)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=user.id))

    log_service.record('修改账号状态', 'user', user.id,
                       f'{old_label} → {user.status_label}')
    db.session.commit()
    flash(f'账号状态已改为「{user.status_label}」', 'success')
    return redirect(url_for('users.detail', user_id=user.id))


@user_bp.route('/<int:user_id>/reset-password', methods=['POST'])
@admin_required
def reset_password(user_id):
    """管理员重置密码"""
    user = db.session.get(User, user_id) or abort(404)
    try:
        user_service.reset_password(user, request.form.get('new_password', ''))
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=user.id))

    log_service.record('重置密码', 'user', user.id, '管理员重置登录密码')
    db.session.commit()
    flash(f'已重置「{user.real_name}」的登录密码', 'success')
    return redirect(url_for('users.detail', user_id=user.id))


# ==================== 卡绑定 ====================

@user_bp.route('/<int:user_id>/cards', methods=['POST'])
@staff_required
def bind_card(user_id):
    """绑定 RFID 卡"""
    user = db.session.get(User, user_id) or abort(404)
    raw_uid = request.form.get('uid', '')
    try:
        card = user_service.bind_card(user, raw_uid)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=user.id))

    log_service.record('绑定卡', 'card', card.id,
                       f'{user.real_name} ← 卡号 {card.uid}')
    db.session.commit()
    flash(f'卡号 {card.uid} 已绑定到 {user.real_name}', 'success')
    return redirect(url_for('users.detail', user_id=user.id))


@user_bp.route('/cards/<int:card_id>/unbind', methods=['POST'])
@staff_required
def unbind_card(card_id):
    """解绑卡"""
    card = db.session.get(Card, card_id) or abort(404)
    user_id, uid, log_target_id = card.user_id, card.uid, card.id
    try:
        user_service.unbind_card(card)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=user_id))

    log_service.record('解绑卡', 'card', log_target_id, f'卡号 {uid} 已解绑',
                       operator_id=current_user.id)
    db.session.commit()
    flash(f'卡号 {uid} 已解绑', 'info')
    return redirect(url_for('users.detail', user_id=user_id))


@user_bp.route('/cards/<int:card_id>/status', methods=['POST'])
@staff_required
def card_status(card_id):
    """挂失 / 恢复正常"""
    card = db.session.get(Card, card_id) or abort(404)
    status = request.form.get('status', '')
    try:
        user_service.set_card_status(card, status)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=card.user_id))

    log_service.record('修改卡状态', 'card', card.id,
                       f'卡号 {card.uid} → {card.status_label}')
    db.session.commit()
    flash(f'卡号 {card.uid} 已标记为「{card.status_label}」', 'success')
    return redirect(url_for('users.detail', user_id=card.user_id))
