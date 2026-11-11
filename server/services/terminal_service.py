# -*- coding: utf-8 -*-
"""
模拟终端业务逻辑（阶段 H）

    终端面板   board()
    刷卡预检   scan_card()
    演示卡片   demo_cards()
    演示场景   demo_scenarios()
    结果序列化 record_payload()

设计要点：
    1. 刷卡只做“预检”，不产生存取记录。真正的开锁动作由 /terminal/api/operate
       调用 record_service.record_event() 落库，与硬件上报共用同一个业务入口。
    2. 页面上的权限徽标只是提示，后端仍按 DoorPermission.state 实时校验；
       即使前端强行提交无权限柜门，也会留下一条拒绝记录。
    3. 演示场景按当前数据库实时生成，缺少演示数据时自动跳过，不会抛错。
"""
from flask import has_request_context, url_for

from models import (AccessRecord, Card, CardStatus, Device, Door,
                    DoorPermission, EnvRecord, OpType, PermType, Reagent,
                    RecordSource, Role, User, UserStatus)
from services import record_service, system_service
from services.user_service import normalize_uid

# 未登记卡号（仅用于演示“陌生卡被拒绝”）
UNKNOWN_UID = 'DEADBEEF'
UNKNOWN_LABEL = '陌生卡'


# ==================== 基础数据 ====================

def _device():
    return Device.query.order_by(Device.id.asc()).first()


def _reagents_on(door):
    """某扇柜门内的试剂（按名称排序）"""
    if door is None:
        return []
    return (Reagent.query.filter_by(location_door_id=door.id)
            .order_by(Reagent.name.asc()).all())


def _reagent_item(reagent):
    return {
        'id': reagent.id,
        'name': reagent.name,
        'spec': reagent.spec or '',
        'unit': reagent.unit or '瓶',
        'quantity': reagent.quantity,
        'hazard_label': reagent.hazard_label,
        'status_label': reagent.status_label,
        'position': reagent.position or '',
        'unavailable': reagent.is_unavailable,
        'low_stock': reagent.is_low_stock,
        'expiry_state': reagent.expiry_state(),
        'expiry_date': (reagent.expiry_date.strftime('%Y-%m-%d')
                        if reagent.expiry_date else ''),
    }


def board():
    """16 扇柜门 + 门内试剂 + 设备在线状态（页面首屏渲染用）"""
    device = _device()
    doors = []
    for door in Door.query.order_by(Door.door_no.asc()).all():
        doors.append({
            'id': door.id,
            'door_no': door.door_no,
            'label': door.display_name,
            'lock_status': door.lock_status,
            'lock_label': door.lock_status_label,
            'reagents': [_reagent_item(r) for r in _reagents_on(door)],
        })

    return {
        'device': device,
        'online': system_service.is_online(device) if device else False,
        'doors': doors,
    }


def latest_env():
    """最近一条环境数据"""
    device = _device()
    if device is None:
        return None
    return (EnvRecord.query.filter_by(device_id=device.id)
            .order_by(EnvRecord.record_time.desc()).first())


def recent_records(limit=6):
    """最近由模拟终端产生的存取记录"""
    return (AccessRecord.query.filter_by(source=RecordSource.SIM)
            .order_by(AccessRecord.event_time.desc(), AccessRecord.id.desc())
            .limit(limit).all())


# ==================== 刷卡预检 ====================

def _normal_card(user):
    """取用户名下状态正常的一张卡"""
    if user is None:
        return None
    return next((card for card in user.cards
                 if card.status == CardStatus.NORMAL), None)


def _verifier_candidates(door, exclude_user_id):
    """双人核验可选人员：在该柜门有有效授权、持正常卡的其他用户"""
    rows = (DoorPermission.query
            .join(User, DoorPermission.user_id == User.id)
            .filter(DoorPermission.door_id == door.id,
                    DoorPermission.user_id != exclude_user_id)
            .all())

    result = []
    for perm in rows:
        user = perm.user
        if user is None or not perm.is_valid_now():
            continue
        if user.status != UserStatus.ACTIVE:
            continue
        card = _normal_card(user)
        if card is None:
            continue
        result.append({
            'uid': card.uid,
            'real_name': user.real_name,
            'role_label': user.role_label,
        })
    return result


def _permission_item(perm):
    door = perm.door
    item = {
        'door_id': perm.door_id,
        'door_no': door.door_no if door else None,
        'label': door.display_name if door else '—',
        'perm_type': perm.perm_type,
        'perm_type_label': perm.perm_type_label,
        'state': perm.state,
        'state_label': perm.state_label,
        'active': perm.is_valid_now(),
        'valid_to': (perm.valid_to.strftime('%Y-%m-%d %H:%M')
                     if perm.valid_to else ''),
        'verifiers': [],
    }
    if perm.perm_type == PermType.DUAL and door is not None:
        item['verifiers'] = _verifier_candidates(door, perm.user_id)
    return item


def scan_card(raw_uid):
    """
    刷卡预检：返回卡、持卡人、柜门授权清单，不写任何记录。

    业务拒绝（未绑定 / 挂失 / 待审核 / 停用）不抛异常，
    统一放在返回值的 ok / reason 中，方便前端原样展示。
    """
    uid = normalize_uid(raw_uid)
    card, reason = record_service.check_card(uid)

    payload = {
        'ok': reason is None,
        'uid': uid,
        'reason': reason or '',
        'card': None,
        'user': None,
        'permissions': [],
    }
    if card is None:
        return payload

    payload['card'] = {
        'uid': card.uid,
        'status': card.status,
        'status_label': card.status_label,
        'bind_time': (card.bind_time.strftime('%Y-%m-%d %H:%M')
                      if card.bind_time else ''),
    }

    user = card.user
    if user is None:
        return payload

    payload['user'] = {
        'id': user.id,
        'username': user.username,
        'real_name': user.real_name,
        'student_no': user.student_no or '',
        'lab': user.lab or '',
        'role': user.role,
        'role_label': user.role_label,
        'status': user.status,
        'status_label': user.status_label,
    }

    permissions = (DoorPermission.query.filter_by(user_id=user.id)
                   .join(Door, DoorPermission.door_id == Door.id)
                   .order_by(Door.door_no.asc()).all())
    payload['permissions'] = [_permission_item(perm) for perm in permissions]
    return payload


# ==================== 演示卡片 ====================

def demo_cards():
    """页面上的演示卡快捷按钮：数据库中的卡 + 一张未登记卡"""
    result = []
    for card in Card.query.order_by(Card.id.asc()).all():
        user = card.user
        result.append({
            'uid': card.uid,
            'name': user.real_name if user else '未绑定',
            'role_label': user.role_label if user else '—',
            'status': card.status,
            'status_label': card.status_label,
            'hint': ('挂失卡 · 演示拒绝' if card.status == CardStatus.LOST
                     else '正常卡'),
        })

    result.append({
        'uid': UNKNOWN_UID,
        'name': UNKNOWN_LABEL,
        'role_label': '—',
        'status': 'unknown',
        'status_label': '未绑定',
        'hint': '陌生卡 · 演示拒绝',
    })
    return result


# ==================== 演示场景 ====================

def _find_user(username, role):
    """优先按用户名取账号，取不到时退回该角色的第一个账号"""
    user = User.query.filter_by(username=username).first()
    if user is not None and user.role == role:
        return user
    return User.query.filter_by(role=role).order_by(User.id.asc()).first()


def _first_perm(user, perm_type, need_reagent=False, need_verifier=False):
    """找一条当前有效的指定类型授权"""
    for perm in user.permissions:
        if perm.perm_type != perm_type or not perm.is_valid_now():
            continue
        door = perm.door
        if door is None:
            continue
        if need_reagent and not _reagents_on(door):
            continue
        if need_verifier and not _verifier_candidates(door, user.id):
            continue
        return perm
    return None


def _pick_reagent(door, available_only=True):
    """挑一种试剂用于演示（默认优先可正常取用的）"""
    rows = _reagents_on(door)
    if available_only:
        for reagent in rows:
            if not reagent.is_unavailable:
                return reagent
    return rows[0] if rows else None


def _card_holder_for_door(door_id, prefer=None, require_single=False):
    """
    找一个对该柜门有有效授权、且持正常卡的账号。

    require_single=True 时跳过双人核验授权，避免拒绝原因被“需双人核验”抢先，
    用于演示“过期试剂”这类后续校验。
    """
    users = []
    if prefer is not None:
        users.append(prefer)
    users.extend(User.query.filter(
        User.id != (prefer.id if prefer else -1)).order_by(User.id.asc()).all())

    for user in users:
        if user is None or user.status != UserStatus.ACTIVE:
            continue
        perm = DoorPermission.query.filter_by(
            user_id=user.id, door_id=door_id).first()
        if perm is None or not perm.is_valid_now():
            continue
        if require_single and perm.perm_type == PermType.DUAL:
            continue
        card = _normal_card(user)
        if card is not None:
            return user, card
    return None, None


def _scenario(key, icon, title, desc, expect, expect_label, payload):
    return {
        'key': key,
        'icon': icon,
        'title': title,
        'desc': desc,
        'expect': expect,
        'expect_label': expect_label,
        'payload': payload,
    }


def demo_scenarios():
    """一键演示场景（按当前数据生成，缺少条件时自动跳过）"""
    student = _find_user('student', Role.STUDENT)
    student_card = _normal_card(student)
    scenarios = []

    first_door = Door.query.order_by(Door.door_no.asc()).first()

    # 1. 单人取用：学生用自己的单人授权柜门
    if student and student_card:
        perm = _first_perm(student, PermType.SINGLE, need_reagent=True)
        if perm is not None:
            reagent = _pick_reagent(perm.door)
            if reagent is not None:
                scenarios.append(_scenario(
                    'single', 'bi-person-check-fill', '单人取用',
                    f'{student.real_name} 在 {perm.door.display_name} '
                    f'取用 {reagent.name}',
                    'allowed', '预期允许',
                    {'uid': student_card.uid, 'door_id': perm.door_id,
                     'reagent_id': reagent.id, 'op_type': OpType.OUT,
                     'quantity': 1}))

    # 2. 双人核验：学生 + 教师两张卡
    if student and student_card:
        perm = _first_perm(student, PermType.DUAL, need_reagent=True,
                           need_verifier=True)
        if perm is not None:
            reagent = _pick_reagent(perm.door)
            verifiers = _verifier_candidates(perm.door, student.id)
            if reagent is not None and verifiers:
                verifier = verifiers[0]
                scenarios.append(_scenario(
                    'dual', 'bi-people-fill', '双人核验',
                    f'{student.real_name} 与 {verifier["real_name"]} '
                    f'共同开启 {perm.door.display_name}',
                    'allowed', '预期允许',
                    {'uid': student_card.uid, 'door_id': perm.door_id,
                     'reagent_id': reagent.id, 'op_type': OpType.OUT,
                     'quantity': 1, 'verify_uid': verifier['uid']}))

    # 3. 过期试剂：有效期已过的试剂不可出库
    expired = next((r for r in Reagent.query.order_by(Reagent.id.asc()).all()
                    if r.expiry_state() == 'expired' and r.location_door_id),
                   None)
    if expired is not None:
        _user, card = _card_holder_for_door(expired.location_door_id, student,
                                            require_single=True)
        if card is not None:
            scenarios.append(_scenario(
                'expired', 'bi-hourglass-split', '过期试剂',
                f'{expired.name} 已过期，开锁将被拒绝并留痕',
                'denied', '预期拒绝',
                {'uid': card.uid, 'door_id': expired.location_door_id,
                 'reagent_id': expired.id, 'op_type': OpType.OUT,
                 'quantity': 1}))

    # 4. 无柜门授权
    if student and student_card:
        licensed = {perm.door_id for perm in student.permissions
                    if perm.is_valid_now()}
        no_perm_door = next(
            (door for door in Door.query.order_by(Door.door_no.asc()).all()
             if door.id not in licensed), None)
        if no_perm_door is not None:
            scenarios.append(_scenario(
                'no_permission', 'bi-shield-x', '无柜门授权',
                f'{student.real_name} 未获 {no_perm_door.display_name} 授权',
                'denied', '预期拒绝',
                {'uid': student_card.uid, 'door_id': no_perm_door.id,
                 'op_type': OpType.OUT, 'quantity': 1}))

    # 5. 库存不足：申请数量大于当前库存
    if student and student_card:
        single_doors = [perm.door_id for perm in student.permissions
                        if perm.is_valid_now()
                        and perm.perm_type != PermType.DUAL]
        choices = [r for r in Reagent.query.filter(
            Reagent.location_door_id.in_(single_doors)).all()
            if not r.is_unavailable and (r.quantity or 0) > 0]
        if choices:
            reagent = min(choices, key=lambda r: r.quantity)
            quantity = round(reagent.quantity + 1, 2)
            scenarios.append(_scenario(
                'low_stock', 'bi-box-seam', '库存不足',
                f'{reagent.name} 仅剩 {reagent.quantity:g}{reagent.unit}，'
                f'申请 {quantity:g}{reagent.unit} 将被拒绝',
                'denied', '预期拒绝',
                {'uid': student_card.uid,
                 'door_id': reagent.location_door_id,
                 'reagent_id': reagent.id, 'op_type': OpType.OUT,
                 'quantity': quantity}))

    # 6. 挂失卡
    lost = Card.query.filter_by(status=CardStatus.LOST).first()
    if lost is not None and first_door is not None:
        scenarios.append(_scenario(
            'lost', 'bi-credit-card-2-front', '挂失卡',
            f'{lost.uid} 已挂失，刷卡将被拒绝',
            'denied', '预期拒绝',
            {'uid': lost.uid, 'door_id': first_door.id,
             'op_type': OpType.OUT, 'quantity': 1}))

    # 7. 陌生卡
    if first_door is not None:
        scenarios.append(_scenario(
            'unknown', 'bi-question-circle', '陌生卡',
            f'未登记的卡 {UNKNOWN_UID} 刷卡将被拒绝',
            'denied', '预期拒绝',
            {'uid': UNKNOWN_UID, 'door_id': first_door.id,
             'op_type': OpType.OUT, 'quantity': 1}))

    return scenarios


# ==================== 结果序列化 ====================

def record_payload(record):
    """把存取记录转为前端可直接渲染的字典"""
    # 请求上下文内用 url_for 生成，服务层单测时退回固定路径
    if has_request_context():
        record_url = url_for('records.detail', record_id=record.id)
    else:
        record_url = f'/records/{record.id}'

    return {
        'id': record.id,
        'url': record_url,
        'result': record.result,
        'result_label': record.result_label,
        'reason': record.deny_reason or '',
        'user': record.user.real_name if record.user else '未知卡',
        'card_uid': record.card_uid or '',
        'door': record.door.display_name if record.door else '—',
        'reagent': record.reagent.name if record.reagent else '',
        'op_type_label': record.op_type_label,
        'quantity': record.quantity,
        'quantity_text': (f'{record.quantity:g}'
                          if record.quantity is not None else ''),
        'verifier': record.verifier.real_name if record.verifier else '',
        'time': (record.event_time.strftime('%Y-%m-%d %H:%M:%S')
                 if record.event_time else ''),
        'source_label': record.source_label,
    }


# ==================== 页面数据 ====================

def page_data():
    """模拟终端页面首屏所需的全部数据"""
    data = board()
    data.update({
        'demo_cards': demo_cards(),
        'scenarios': demo_scenarios(),
        'recent_records': recent_records(),
        'latest_env': latest_env(),
    })
    return data
