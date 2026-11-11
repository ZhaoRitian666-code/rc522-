# -*- coding: utf-8 -*-
"""子系统① 用户与权限：柜门授权（三级权限机制）"""
from flask import (Blueprint, abort, flash, redirect, render_template,
                   request, url_for)
from flask_login import current_user

from extensions import db
from models import Door, DoorPermission, PermState, PermType, User
from services import log_service, perm_service
from services.user_service import ServiceError
from utils.decorators import staff_required

perm_bp = Blueprint('perms', __name__, url_prefix='/permissions')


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
        valid_from = perm_service.parse_datetime(request.form.get('valid_from'), '生效时间')
        valid_to = perm_service.parse_datetime(request.form.get('valid_to'), '失效时间')
        perm = perm_service.grant(user, door, perm_type,
                                  valid_from=valid_from, valid_to=valid_to,
                                  verifier=verifier)
    except ServiceError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('users.detail', user_id=user.id))

    log_service.record('授予柜门权限', 'door_permission', perm.id,
                       f'{user.real_name} → {perm.door.display_name}（{perm.perm_type_label}）')
    db.session.commit()
    flash(f'已为 {user.real_name} 授予「{perm.door.display_name}」{perm.perm_type_label}',
          'success')
    return redirect(url_for('users.detail', user_id=user.id))


@perm_bp.route('/<int:perm_id>/toggle', methods=['POST'])
@staff_required
def toggle(perm_id):
    """启用 / 停用授权"""
    perm = db.session.get(DoorPermission, perm_id) or abort(404)
    target = not perm.enabled
    perm_service.set_enabled(perm, target)

    log_service.record('启用授权' if target else '停用授权', 'door_permission', perm.id,
                       f'{perm.user.real_name} → {perm.door.display_name}',
                       operator_id=current_user.id)
    db.session.commit()
    flash(f'授权已{"启用" if target else "停用"}', 'info')
    return redirect(request.referrer or url_for('perms.index'))
