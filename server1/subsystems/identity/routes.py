# -*- coding: utf-8 -*-
"""
子系统① 用户与权限 —— 路由层

三个蓝图同属一个子系统：
    auth_bp    登录 / 登出 / 注册 / 修改密码
    user_bp    用户管理 + 卡绑定
    perm_bp    柜门授权（三级权限）
"""
from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, url_for)
from flask_login import current_user, login_required, login_user, logout_user

from core.errors import ServiceError
from core.extensions import db
from . import service
from .decorators import admin_required, can_manage_user, staff_required
from .models import (Card, Door, DoorPermission, PermState, PermType, Role,
                     User, UserStatus)

auth_bp = Blueprint('auth', __name__, template_folder='templates')
user_bp = Blueprint('users', __name__, url_prefix='/users', template_folder='templates')
perm_bp = Blueprint('perms', __name__, url_prefix='/permissions', template_folder='templates')

ROLE_CHOICES = list(Role.LABELS.items())
STATUS_CHOICES = list(UserStatus.LABELS.items())


# ==================== 认证 ====================

def _safe_next(target):
    """只允许跳转到本站相对路径，防止开放重定向"""
    if target and target.startswith('/') and not target.startswith('//'):
        return target
    return None


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """登录页"""
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user = User.query.filter_by(username=username).first()
        if user is None or not user.check_password(password):
            flash('用户名或密码错误', 'danger')
            return render_template('auth/login.html', username=username)
        if user.status == UserStatus.PENDING:
            flash('账号正在等待管理员审核，审核通过后即可登录', 'warning')
            return render_template('auth/login.html', username=username)
        if user.status != UserStatus.ACTIVE:
            flash('账号已被禁用，请联系实验室管理员', 'warning')
            return render_template('auth/login.html', username=username)

        if not login_user(user, remember=bool(request.form.get('remember'))):
            flash('登录失败：账号当前不可用', 'warning')
            return render_template('auth/login.html', username=username)

        flash(f'欢迎回来，{user.real_name}', 'success')
        return redirect(_safe_next(request.args.get('next')) or url_for('main.index'))

    return render_template('auth/login.html', username='')


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """自助注册（仅学生角色，注册后待管理员审核）"""
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))

    if request.method == 'POST':
        password = request.form.get('password', '')
        confirm = request.form.get('confirm', '')
        if password != confirm:
            flash('两次输入的密码不一致', 'danger')
            return render_template('auth/register.html', data=request.form)

        try:
            service.create_user(
                username=request.form.get('username'),
                real_name=request.form.get('real_name'),
                password=password,
                role=Role.STUDENT,
                student_no=request.form.get('student_no'),
                lab=request.form.get('lab'),
                phone=request.form.get('phone'),
                status=UserStatus.PENDING,
            )
        except ServiceError as exc:
            flash(str(exc), 'danger')
            return render_template('auth/register.html', data=request.form)

        flash('注册成功！请等待实验室管理员审核通过后再登录', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/register.html', data={})


@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    """退出登录"""
    real_name = current_user.real_name
    logout_user()
    flash(f'{real_name}，您已安全退出', 'info')
    return redirect(url_for('auth.login'))


@auth_bp.route('/password', methods=['GET', 'POST'])
@login_required
def change_password():
    """修改本人密码"""
    if request.method == 'POST':
        new_password = request.form.get('new_password', '')
        if new_password != request.form.get('confirm', ''):
            flash('两次输入的新密码不一致', 'danger')
            return render_template('auth/password.html')

        try:
            service.change_own_password(
                current_user,
                request.form.get('old_password', ''),
                new_password,
            )
        except ServiceError as exc:
            flash(str(exc), 'danger')
            return render_template('auth/password.html')

        flash('密码修改成功，下次登录请使用新密码', 'success')
        return redirect(url_for('main.index'))

    return render_template('auth/password.html')


# ==================== 用户管理 ====================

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


@user_bp.route('/<int:user_id>')
@login_required
def detail(user_id):
    """用户详情：卡与柜门授权（存取记录在子系统③查询）"""
    user = db.session.get(User, user_id) or abort(404)
    if not can_manage_user(user_id):
        abort(403)

    doors = Door.query.order_by(Door.door_no.asc()).all()
    verifiers = User.query.filter(User.status == UserStatus.ACTIVE,
                                  User.id != user.id).order_by(User.real_name).all()
    permissions = (DoorPermission.query.filter_by(user_id=user.id)
                   .join(Door, DoorPermission.door_id == Door.id)
                   .order_by(Door.door_no.asc()).all())

    return render_template('users/detail.html', user=user, doors=doors,
                           verifiers=verifiers, permissions=permissions,
                           perm_types=list(PermType.LABELS.items()))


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
            user = service.create_user(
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
        try:
            service.update_user(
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


@user_bp.route('/<int:user_id>/status', methods=['POST'])
@admin_required
def change_status(user_id):
    """启用 / 禁用 / 审核通过"""
    user = db.session.get(User, user_id) or abort(404)
    try:
        service.set_status(user, request.form.get('status', ''))
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=user.id))

    flash(f'账号状态已改为「{user.status_label}」', 'success')
    return redirect(url_for('users.detail', user_id=user.id))


@user_bp.route('/<int:user_id>/reset-password', methods=['POST'])
@admin_required
def reset_password(user_id):
    """管理员重置密码"""
    user = db.session.get(User, user_id) or abort(404)
    try:
        service.reset_password(user, request.form.get('new_password', ''))
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=user.id))

    flash(f'已重置「{user.real_name}」的登录密码', 'success')
    return redirect(url_for('users.detail', user_id=user.id))


@user_bp.route('/<int:user_id>/cards', methods=['POST'])
@staff_required
def bind_card(user_id):
    """绑定 RFID 卡"""
    user = db.session.get(User, user_id) or abort(404)
    try:
        card = service.bind_card(user, request.form.get('uid', ''))
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=user.id))

    flash(f'卡号 {card.uid} 已绑定到 {user.real_name}', 'success')
    return redirect(url_for('users.detail', user_id=user.id))


@user_bp.route('/cards/<int:card_id>/unbind', methods=['POST'])
@staff_required
def unbind_card(card_id):
    """解绑卡"""
    card = db.session.get(Card, card_id) or abort(404)
    user_id = card.user_id
    try:
        uid = service.unbind_card(card)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=user_id))

    flash(f'卡号 {uid} 已解绑', 'info')
    return redirect(url_for('users.detail', user_id=user_id))


@user_bp.route('/cards/<int:card_id>/status', methods=['POST'])
@staff_required
def card_status(card_id):
    """挂失 / 恢复正常"""
    card = db.session.get(Card, card_id) or abort(404)
    try:
        service.set_card_status(card, request.form.get('status', ''))
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=card.user_id))

    flash(f'卡号 {card.uid} 已标记为「{card.status_label}」', 'success')
    return redirect(url_for('users.detail', user_id=card.user_id))


# ==================== 柜门授权 ====================

@perm_bp.route('/')
@staff_required
def index():
    """全部柜门授权一览"""
    q = request.args.get('q', '').strip()
    state = request.args.get('state', '').strip()

    all_perms = DoorPermission.query.order_by(DoorPermission.id.desc()).all()
    counts = {key: sum(1 for p in all_perms if p.state == key)
              for key in PermState.LABELS}

    perms = all_perms
    if q:
        def hit(p):
            fields = (p.user.real_name, p.user.username,
                      p.door.display_name if p.door else '')
            return any(q in (f or '') for f in fields)
        perms = [p for p in perms if hit(p)]
    if state in PermState.LABELS:
        perms = [p for p in perms if p.state == state]

    return render_template('perms/list.html', perms=perms, q=q, state=state,
                           counts=counts, total=len(all_perms),
                           state_choices=list(PermState.LABELS.items()))


@perm_bp.route('/grant/<int:user_id>', methods=['POST'])
@staff_required
def grant(user_id):
    """授予 / 更新柜门权限"""
    user = db.session.get(User, user_id) or abort(404)

    door_id = request.form.get('door_id', type=int)
    door = db.session.get(Door, door_id) if door_id else None
    perm_type = request.form.get('perm_type', PermType.SINGLE)
    verifier_id = request.form.get('verifier_id', type=int)
    verifier = db.session.get(User, verifier_id) if verifier_id else None

    try:
        valid_from = service.parse_datetime(request.form.get('valid_from'), '生效时间')
        valid_to = service.parse_datetime(request.form.get('valid_to'), '失效时间')
        perm = service.grant(user, door, perm_type,
                             valid_from=valid_from, valid_to=valid_to,
                             verifier=verifier)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=user.id))

    flash(f'已为 {user.real_name} 授予「{perm.door.display_name}」{perm.perm_type_label}',
          'success')
    return redirect(url_for('users.detail', user_id=user.id))


@perm_bp.route('/<int:perm_id>/toggle', methods=['POST'])
@staff_required
def toggle(perm_id):
    """启用 / 停用授权"""
    perm = db.session.get(DoorPermission, perm_id) or abort(404)
    target = not perm.enabled
    service.set_enabled(perm, target)
    flash(f'授权已{"启用" if target else "停用"}', 'info')
    return redirect(request.referrer or url_for('perms.index'))
