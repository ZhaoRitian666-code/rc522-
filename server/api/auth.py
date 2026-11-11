# -*- coding: utf-8 -*-
"""认证：登录 / 登出 / 自助注册 / 修改本人密码"""
from flask import (Blueprint, flash, redirect, render_template, request,
                   url_for)
from flask_login import current_user, login_required, login_user, logout_user

from extensions import db
from models import Role, User, UserStatus
from services import log_service, user_service
from services.user_service import ServiceError

auth_bp = Blueprint('auth', __name__)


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

        log_service.record('登录系统', 'user', user.id, f'用户名 {user.username}')
        db.session.commit()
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
            user = user_service.create_user(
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

        log_service.record('自助注册', 'user', user.id,
                           f'{user.real_name}（{user.username}）注册，待审核',
                           operator_id=user.id)
        db.session.commit()
        flash('注册成功！请等待实验室管理员审核通过后再登录', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/register.html', data={})


@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    """退出登录"""
    real_name = current_user.real_name
    log_service.record('退出登录', 'user', current_user.id, f'用户名 {current_user.username}')
    db.session.commit()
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
            user_service.change_own_password(
                current_user,
                request.form.get('old_password', ''),
                new_password,
            )
        except ServiceError as exc:
            flash(str(exc), 'danger')
            return render_template('auth/password.html')

        log_service.record('修改密码', 'user', current_user.id, '本人修改登录密码')
        db.session.commit()
        flash('密码修改成功，下次登录请使用新密码', 'success')
        return redirect(url_for('main.index'))

    return render_template('auth/password.html')
