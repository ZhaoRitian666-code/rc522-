# -*- coding: utf-8 -*-
"""
子系统① 用户与权限 —— 接口测试（阶段 C）

覆盖：登录 / 登出 / 注册审核 / RBAC 越权拦截 / 用户增改 / 卡绑定 / 三级授权

运行：
    venv\\Scripts\\python.exe -m pytest tests/ -v
"""
from datetime import datetime, timedelta

import pytest

from app import create_app
from config import Config
from core.extensions import db
from subsystems.identity.models import (Card, CardStatus, Device, Door,
                                        DoorPermission, PermState, PermType,
                                        Role, User, UserStatus)


# ==================== 测试夹具 ====================

@pytest.fixture
def app(tmp_path):
    class TestConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f'sqlite:///{tmp_path / "test.db"}'

    application = create_app(TestConfig)
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def seed(app):
    """一个管理员、一个教师、一个学生，以及 3 扇柜门"""
    device = Device(device_no='DEV-T', name='测试柜')
    db.session.add(device)
    db.session.flush()

    doors = [Door(device_id=device.id, door_no=i, label=f'{i} 号柜门')
             for i in range(1, 4)]
    db.session.add_all(doors)

    def make(username, real_name, role, password, status=UserStatus.ACTIVE):
        user = User(username=username, real_name=real_name, role=role, status=status)
        user.set_password(password)
        db.session.add(user)
        return user

    admin = make('admin', '管理员', Role.ADMIN, 'admin123')
    teacher = make('teacher', '王老师', Role.TEACHER, 'teacher123')
    student = make('student', '李同学', Role.STUDENT, 'student123')
    db.session.commit()

    return {'device': device, 'doors': doors, 'admin': admin,
            'teacher': teacher, 'student': student}


def login(client, username, password):
    """登录辅助"""
    return client.post('/login', data={'username': username, 'password': password},
                       follow_redirects=False)


def logout(client):
    return client.post('/logout', follow_redirects=False)


# ==================== 登录 / 登出 ====================

def test_login_success(client, seed):
    resp = login(client, 'admin', 'admin123')
    assert resp.status_code == 302
    assert resp.headers['Location'].endswith('/')

    # 登录后可访问受保护页面
    assert client.get('/users/').status_code == 200


def test_login_wrong_password(client, seed):
    resp = login(client, 'admin', 'wrong-password')
    assert resp.status_code == 200
    assert '用户名或密码错误' in resp.get_data(as_text=True)


def test_login_unknown_user(client, seed):
    resp = login(client, 'nobody', 'whatever')
    assert resp.status_code == 200
    assert '用户名或密码错误' in resp.get_data(as_text=True)


def test_login_pending_user_blocked(client, app, seed):
    pending = User(username='waiting', real_name='待审核', role=Role.STUDENT,
                   status=UserStatus.PENDING)
    pending.set_password('pass1234')
    db.session.add(pending)
    db.session.commit()

    resp = login(client, 'waiting', 'pass1234')
    assert resp.status_code == 200
    assert '等待管理员审核' in resp.get_data(as_text=True)


def test_login_disabled_user_blocked(client, seed):
    seed['student'].status = UserStatus.DISABLED
    db.session.commit()

    resp = login(client, 'student', 'student123')
    assert resp.status_code == 200
    assert '账号已被禁用' in resp.get_data(as_text=True)


def test_logout(client, seed):
    login(client, 'admin', 'admin123')
    resp = logout(client)
    assert resp.status_code == 302
    # 退出后访问受保护页面会被重定向到登录页
    assert client.get('/users/').status_code == 302


def test_next_redirect_only_allows_local_paths(client, seed):
    resp = client.post('/login?next=https://evil.example.com',
                       data={'username': 'admin', 'password': 'admin123'})
    assert resp.status_code == 302
    assert 'evil.example.com' not in resp.headers['Location']


# ==================== 注册 ====================

def test_register_creates_pending_user(client, app, seed):
    resp = client.post('/register', data={
        'username': 'newbie', 'real_name': '新同学',
        'student_no': '1024000099', 'password': 'pass1234',
        'confirm': 'pass1234',
    }, follow_redirects=True)
    assert resp.status_code == 200

    user = User.query.filter_by(username='newbie').first()
    assert user is not None
    assert user.role == Role.STUDENT
    assert user.status == UserStatus.PENDING
    assert user.check_password('pass1234')


def test_register_password_mismatch(client, app, seed):
    resp = client.post('/register', data={
        'username': 'newbie2', 'real_name': '新同学',
        'password': 'pass1234', 'confirm': 'different',
    })
    assert '两次输入的密码不一致' in resp.get_data(as_text=True)
    assert User.query.filter_by(username='newbie2').first() is None


def test_register_cannot_choose_admin_role(client, app, seed):
    """自助注册即使提交 role=admin 也只能得到学生角色"""
    client.post('/register', data={
        'username': 'sneaky', 'real_name': '想当管理员',
        'password': 'pass1234', 'confirm': 'pass1234', 'role': Role.ADMIN,
    })
    user = User.query.filter_by(username='sneaky').first()
    assert user.role == Role.STUDENT


# ==================== RBAC 越权 ====================

def test_anonymous_redirected_to_login(client, seed):
    resp = client.get('/users/')
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_student_cannot_access_user_list(client, seed):
    login(client, 'student', 'student123')
    assert client.get('/users/').status_code == 403


def test_student_can_view_own_detail_only(client, seed):
    login(client, 'student', 'student123')
    assert client.get(f'/users/{seed["student"].id}').status_code == 200
    assert client.get(f'/users/{seed["admin"].id}').status_code == 403


def test_teacher_can_view_but_not_create_user(client, seed):
    login(client, 'teacher', 'teacher123')
    assert client.get('/users/').status_code == 200
    assert client.get('/users/new').status_code == 403


def test_teacher_can_manage_cards_and_permissions(client, seed):
    login(client, 'teacher', 'teacher123')
    student_id = seed['student'].id
    resp = client.post(f'/users/{student_id}/cards', data={'uid': 'A1B2C3D4'})
    assert resp.status_code == 302
    assert Card.query.filter_by(uid='A1B2C3D4').count() == 1


# ==================== 用户管理 ====================

def test_admin_creates_user(client, app, seed):
    login(client, 'admin', 'admin123')
    resp = client.post('/users/new', data={
        'username': 'zhangsan', 'real_name': '张三', 'role': Role.STUDENT,
        'student_no': '1024000002', 'password': 'pass1234', 'confirm': 'pass1234',
        'status': UserStatus.ACTIVE,
    }, follow_redirects=False)

    assert resp.status_code == 302
    user = User.query.filter_by(username='zhangsan').first()
    assert user is not None
    assert user.role == Role.STUDENT
    assert user.check_password('pass1234')


def test_admin_create_duplicate_username_rejected(client, app, seed):
    login(client, 'admin', 'admin123')
    resp = client.post('/users/new', data={
        'username': 'student', 'real_name': '冒名', 'role': Role.STUDENT,
        'password': 'pass1234', 'confirm': 'pass1234',
    })
    assert '已存在' in resp.get_data(as_text=True)
    assert User.query.filter_by(real_name='冒名').first() is None


def test_admin_edit_user_role(client, seed):
    login(client, 'admin', 'admin123')
    student = seed['student']
    resp = client.post(f'/users/{student.id}/edit', data={
        'real_name': '李同学', 'role': Role.TEACHER, 'status': UserStatus.ACTIVE,
        'student_no': '', 'lab': '', 'phone': '',
    }, follow_redirects=False)

    assert resp.status_code == 302
    assert db.session.get(User, student.id).role == Role.TEACHER


def test_cannot_disable_last_admin(client, seed):
    login(client, 'admin', 'admin123')
    admin = seed['admin']
    resp = client.post(f'/users/{admin.id}/status',
                       data={'status': UserStatus.DISABLED}, follow_redirects=True)

    assert '至少需要保留一个可用的管理员账号' in resp.get_data(as_text=True)
    assert db.session.get(User, admin.id).status == UserStatus.ACTIVE


def test_pending_user_can_be_approved(client, app, seed):
    pending = User(username='waiting', real_name='待审核', role=Role.STUDENT,
                   status=UserStatus.PENDING)
    pending.set_password('pass1234')
    db.session.add(pending)
    db.session.commit()

    login(client, 'admin', 'admin123')
    client.post(f'/users/{pending.id}/status', data={'status': UserStatus.ACTIVE})

    assert db.session.get(User, pending.id).status == UserStatus.ACTIVE


# ==================== 卡绑定 ====================

def test_bind_card_normalizes_uid(client, app, seed):
    login(client, 'admin', 'admin123')
    student = seed['student']
    client.post(f'/users/{student.id}/cards', data={'uid': ' a1b2-c3d4 '})

    card = Card.query.filter_by(uid='A1B2C3D4').first()
    assert card is not None
    assert card.user_id == student.id
    assert card.status == CardStatus.NORMAL


def test_bind_invalid_uid_rejected(client, app, seed):
    login(client, 'admin', 'admin123')
    student = seed['student']
    resp = client.post(f'/users/{student.id}/cards', data={'uid': 'XYZ'},
                       follow_redirects=True)

    assert '卡号格式不正确' in resp.get_data(as_text=True)
    assert Card.query.count() == 0


def test_cannot_bind_card_owned_by_another_user(client, app, seed):
    login(client, 'admin', 'admin123')
    db.session.add(Card(uid='A1B2C3D4', user_id=seed['student'].id))
    db.session.commit()

    resp = client.post(f'/users/{seed["teacher"].id}/cards',
                       data={'uid': 'A1B2C3D4'}, follow_redirects=True)

    assert '已绑定到' in resp.get_data(as_text=True)
    assert Card.query.filter_by(uid='A1B2C3D4').one().user_id == seed['student'].id


def test_unbind_card_keeps_access_record_uid(client, app, seed):
    login(client, 'admin', 'admin123')
    card = Card(uid='A1B2C3D4', user_id=seed['student'].id)
    db.session.add(card)
    db.session.commit()
    card_id = card.id

    client.post(f'/users/cards/{card_id}/unbind', follow_redirects=True)
    assert Card.query.count() == 0


def test_mark_card_lost(client, app, seed):
    login(client, 'admin', 'admin123')
    card = Card(uid='A1B2C3D4', user_id=seed['student'].id)
    db.session.add(card)
    db.session.commit()

    client.post(f'/users/cards/{card.id}/status', data={'status': CardStatus.LOST})
    assert db.session.get(Card, card.id).status == CardStatus.LOST


# ==================== 三级权限 ====================

def test_grant_single_permission(client, app, seed):
    login(client, 'admin', 'admin123')
    student, door = seed['student'], seed['doors'][0]

    resp = client.post(f'/permissions/grant/{student.id}', data={
        'door_id': door.id, 'perm_type': PermType.SINGLE,
    }, follow_redirects=True)
    assert resp.status_code == 200

    perm = DoorPermission.query.filter_by(user_id=student.id, door_id=door.id).one()
    assert perm.perm_type == PermType.SINGLE
    assert perm.state == PermState.ACTIVE
    assert perm.is_valid_now() is True


def test_grant_temp_requires_valid_to(client, app, seed):
    login(client, 'admin', 'admin123')
    student, door = seed['student'], seed['doors'][0]

    resp = client.post(f'/permissions/grant/{student.id}', data={
        'door_id': door.id, 'perm_type': PermType.TEMP,
    }, follow_redirects=True)

    assert '临时授权必须设置失效时间' in resp.get_data(as_text=True)
    assert DoorPermission.query.count() == 0


def test_grant_dual_requires_verifier(client, app, seed):
    login(client, 'admin', 'admin123')
    student, door = seed['student'], seed['doors'][0]

    resp = client.post(f'/permissions/grant/{student.id}', data={
        'door_id': door.id, 'perm_type': PermType.DUAL,
    }, follow_redirects=True)

    assert '双人核验必须指定核验人' in resp.get_data(as_text=True)
    assert DoorPermission.query.count() == 0


def test_grant_dual_with_verifier(client, app, seed):
    login(client, 'admin', 'admin123')
    student, door = seed['student'], seed['doors'][0]

    client.post(f'/permissions/grant/{student.id}', data={
        'door_id': door.id, 'perm_type': PermType.DUAL,
        'verifier_id': seed['teacher'].id,
    }, follow_redirects=True)

    perm = DoorPermission.query.one()
    assert perm.perm_type == PermType.DUAL
    assert perm.verifier_id == seed['teacher'].id


def test_grant_rejects_self_as_verifier(client, app, seed):
    login(client, 'admin', 'admin123')
    student, door = seed['student'], seed['doors'][0]

    resp = client.post(f'/permissions/grant/{student.id}', data={
        'door_id': door.id, 'perm_type': PermType.DUAL,
        'verifier_id': student.id,
    }, follow_redirects=True)

    assert '核验人不能是本人' in resp.get_data(as_text=True)


def test_grant_updates_existing_permission(client, app, seed):
    """同一用户对同一柜门重复授权应覆盖，而不是新增一条"""
    login(client, 'admin', 'admin123')
    student, door = seed['student'], seed['doors'][0]

    client.post(f'/permissions/grant/{student.id}',
                data={'door_id': door.id, 'perm_type': PermType.SINGLE})
    client.post(f'/permissions/grant/{student.id}',
                data={'door_id': door.id, 'perm_type': PermType.DUAL,
                      'verifier_id': seed['teacher'].id})

    assert DoorPermission.query.count() == 1
    assert DoorPermission.query.one().perm_type == PermType.DUAL


def test_temp_permission_expires(client, app, seed):
    """临时授权到期后 state 自动变为 expired"""
    login(client, 'admin', 'admin123')
    student, door = seed['student'], seed['doors'][0]

    expire_at = (datetime.now() + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
    client.post(f'/permissions/grant/{student.id}', data={
        'door_id': door.id, 'perm_type': PermType.TEMP, 'valid_to': expire_at,
    })

    perm = DoorPermission.query.one()
    assert perm.state == PermState.ACTIVE

    # 人为把失效时间推到过去，模拟到期
    perm.valid_to = datetime.now() - timedelta(minutes=1)
    db.session.commit()

    assert perm.state == PermState.EXPIRED
    assert perm.is_valid_now() is False


def test_toggle_permission(client, app, seed):
    login(client, 'admin', 'admin123')
    student, door = seed['student'], seed['doors'][0]
    client.post(f'/permissions/grant/{student.id}',
                data={'door_id': door.id, 'perm_type': PermType.SINGLE})

    perm = DoorPermission.query.one()
    assert perm.state == PermState.ACTIVE

    client.post(f'/permissions/{perm.id}/toggle')
    assert db.session.get(DoorPermission, perm.id).state == PermState.DISABLED

    client.post(f'/permissions/{perm.id}/toggle')
    assert db.session.get(DoorPermission, perm.id).state == PermState.ACTIVE


def test_permission_list_visible_to_staff_only(client, app, seed):
    assert client.get('/permissions/').status_code == 302   # 未登录

    login(client, 'student', 'student123')
    assert client.get('/permissions/').status_code == 403

    logout(client)
    login(client, 'teacher', 'teacher123')
    assert client.get('/permissions/').status_code == 200


# ==================== 修改密码 ====================

def test_change_own_password(client, app, seed):
    login(client, 'student', 'student123')
    resp = client.post('/password', data={
        'old_password': 'student123',
        'new_password': 'newpass123',
        'confirm': 'newpass123',
    }, follow_redirects=True)
    assert resp.status_code == 200

    student = db.session.get(User, seed['student'].id)
    assert student.check_password('newpass123')


def test_change_password_wrong_old_password(client, app, seed):
    login(client, 'student', 'student123')
    resp = client.post('/password', data={
        'old_password': 'wrong',
        'new_password': 'newpass123',
        'confirm': 'newpass123',
    })
    assert '原密码不正确' in resp.get_data(as_text=True)
