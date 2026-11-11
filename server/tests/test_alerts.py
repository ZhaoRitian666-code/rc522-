# -*- coding: utf-8 -*-
"""
子系统④ 预警管理 —— 接口测试（阶段 F）

覆盖：五类预警的生成规则、去重窗口、处理流转、统计、列表筛选、RBAC

运行：
    venv\\Scripts\\python.exe -m pytest tests/test_alerts.py -v
"""
from datetime import date, datetime, timedelta

import pytest

from app import create_app
from config import Config
from extensions import db
from models import (AccessRecord, Alert, AlertLevel, AlertStatus, AlertType,
                    Card, CardStatus, Device, Door, DoorPermission, EnvRecord,
                    HazardLevel, PermType, Reagent, ReagentStatus, Role, User,
                    UserStatus)
from services import alert_service, record_service
from services.user_service import ServiceError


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
    device = Device(device_no='DEV-T', name='测试柜',
                    location='测试实验室')
    db.session.add(device)
    db.session.flush()

    doors = [Door(device_id=device.id, door_no=i, label=f'{i} 号柜门')
             for i in (1, 2, 3)]
    db.session.add_all(doors)
    db.session.flush()

    def make(username, real_name, role, password):
        user = User(username=username, real_name=real_name, role=role,
                    status=UserStatus.ACTIVE)
        user.set_password(password)
        db.session.add(user)
        return user

    admin = make('admin', '管理员', Role.ADMIN, 'admin123')
    teacher = make('teacher', '王老师', Role.TEACHER, 'teacher123')
    student = make('student', '李同学', Role.STUDENT, 'student123')
    db.session.flush()

    db.session.add_all([
        Card(uid='3ADC1756', user_id=student.id, status=CardStatus.NORMAL),
        Card(uid='A1B2C3D4', user_id=teacher.id, status=CardStatus.NORMAL),
        Card(uid='55667788', user_id=admin.id, status=CardStatus.NORMAL),
        DoorPermission(user_id=student.id, door_id=doors[0].id,
                       perm_type=PermType.SINGLE, enabled=True),
    ])

    normal = Reagent(name='无水乙醇', spec='500ml', unit='瓶',
                     quantity=50, hazard_level=HazardLevel.FLAMMABLE,
                     location_door_id=doors[0].id, position='A 层',
                     expiry_date=date.today() + timedelta(days=365),
                     low_threshold=10, status=ReagentStatus.NORMAL)
    scarce = Reagent(name='丙酮', spec='500ml', unit='瓶',
                     quantity=0, hazard_level=HazardLevel.FLAMMABLE,
                     location_door_id=doors[0].id, position='B 层',
                     expiry_date=date.today() + timedelta(days=200),
                     low_threshold=5, status=ReagentStatus.NORMAL)
    expiring = Reagent(name='盐酸', spec='500ml', unit='瓶',
                       quantity=20, hazard_level=HazardLevel.CORROSIVE,
                       location_door_id=doors[1].id, position='C 层',
                       expiry_date=date.today() + timedelta(days=3),
                       low_threshold=5, status=ReagentStatus.NORMAL)
    expired = Reagent(name='乙醚', spec='500ml', unit='瓶',
                      quantity=20, hazard_level=HazardLevel.FLAMMABLE,
                      location_door_id=doors[1].id, position='A 层',
                      expiry_date=date.today() - timedelta(days=5),
                      low_threshold=5, status=ReagentStatus.NORMAL)
    db.session.add_all([normal, scarce, expiring, expired])

    now = datetime.now()
    db.session.add_all([
        EnvRecord(device_id=device.id, temperature=24.6, humidity=56.0,
                  record_time=now - timedelta(hours=6)),
        EnvRecord(device_id=device.id, temperature=32.8, humidity=63.0,
                  record_time=now),
    ])
    db.session.commit()

    return {'device': device, 'doors': doors, 'admin': admin,
            'teacher': teacher, 'student': student, 'normal': normal,
            'scarce': scarce, 'expiring': expiring, 'expired': expired}


def login(client, username, password):
    return client.post('/login', data={'username': username, 'password': password})


def _alert_of(alert_type, target_id=None):
    query = Alert.query.filter_by(alert_type=alert_type)
    if target_id is not None:
        query = query.filter_by(target_id=target_id)
    return query.order_by(Alert.id.desc()).first()


# ==================== 巡检生成：试剂 ====================

def test_scan_generates_all_expected_types(app, seed):
    counts = alert_service.scan()

    assert counts['low_stock'] == 1
    assert counts['expiring'] == 1
    assert counts['expired'] == 1
    assert counts['env'] == 1
    assert counts['abnormal_door'] == 0
    assert counts['total'] == 4
    assert Alert.query.count() == 4


def test_scan_normal_reagent_no_alert(app, seed):
    alert_service.scan()
    assert _alert_of(AlertType.LOW_STOCK, seed['normal'].id) is None
    assert _alert_of(AlertType.EXPIRING, seed['normal'].id) is None
    assert _alert_of(AlertType.EXPIRED, seed['normal'].id) is None


def test_scan_low_stock_message(app, seed):
    alert_service.scan()
    alert = _alert_of(AlertType.LOW_STOCK, seed['scarce'].id)

    assert alert is not None
    assert alert.level == AlertLevel.WARNING
    assert alert.target_type == 'reagent'
    assert '丙酮' in alert.message
    assert '库存 0瓶' in alert.message
    assert '阈值 5瓶' in alert.message


def test_scan_expiring_message(app, seed):
    alert_service.scan()
    alert = _alert_of(AlertType.EXPIRING, seed['expiring'].id)

    assert alert is not None
    assert alert.level == AlertLevel.WARNING
    assert '盐酸' in alert.message
    assert '仅剩 3 天' in alert.message


def test_scan_expired_message(app, seed):
    alert_service.scan()
    alert = _alert_of(AlertType.EXPIRED, seed['expired'].id)

    assert alert is not None
    assert alert.level == AlertLevel.DANGER
    assert '乙醚' in alert.message
    assert '禁止出库' in alert.message


def test_scan_dedup_within_window(app, seed):
    first = alert_service.scan()
    second = alert_service.scan()

    assert first['total'] == 4
    assert second['total'] == 0
    assert Alert.query.count() == 4


def test_scan_again_after_dedup_window(app, seed):
    alert_service.scan()
    old = Alert.query.filter_by(alert_type=AlertType.LOW_STOCK).first()
    old.created_at = datetime.now() - timedelta(hours=25)
    db.session.commit()

    counts = alert_service.scan()

    assert counts['low_stock'] == 1
    assert Alert.query.filter_by(alert_type=AlertType.LOW_STOCK).count() == 2


# ==================== 巡检生成：环境 ====================

def test_scan_env_uses_latest_record(app, seed):
    alert_service.scan()
    alert = _alert_of(AlertType.ENV, seed['device'].id)

    assert alert is not None
    assert alert.level == AlertLevel.DANGER
    assert '32.8℃' in alert.message
    assert '高于上限 30℃' in alert.message
    assert '湿度' not in alert.message


def test_scan_env_normal_no_alert(app, seed):
    EnvRecord.query.delete()
    db.session.add(EnvRecord(device_id=seed['device'].id, temperature=24.0,
                             humidity=55.0, record_time=datetime.now()))
    db.session.commit()

    counts = alert_service.scan()
    assert counts['env'] == 0
    assert Alert.query.filter_by(alert_type=AlertType.ENV).count() == 0


def test_scan_env_low_temperature(app, seed):
    EnvRecord.query.delete()
    db.session.add(EnvRecord(device_id=seed['device'].id, temperature=0.0,
                             humidity=55.0, record_time=datetime.now()))
    db.session.commit()

    alert_service.scan()
    alert = _alert_of(AlertType.ENV, seed['device'].id)
    assert '低于下限 5℃' in alert.message


def test_scan_env_humidity_issue(app, seed):
    EnvRecord.query.delete()
    db.session.add(EnvRecord(device_id=seed['device'].id, temperature=24.0,
                             humidity=95.0, record_time=datetime.now()))
    db.session.commit()

    alert_service.scan()
    alert = _alert_of(AlertType.ENV, seed['device'].id)
    assert '湿度 95% 高于上限 80%' in alert.message


def test_scan_env_without_data(app, seed):
    EnvRecord.query.delete()
    db.session.commit()

    counts = alert_service.scan()
    assert counts['env'] == 0


# ==================== 巡检生成：异常开门 ====================

def test_scan_unknown_card_creates_danger_alert(app, seed):
    record, ok = record_service.record_event('FFFFFFFF',
                                             door_id=seed['doors'][0].id)
    assert ok is False

    counts = alert_service.scan()

    assert counts['abnormal_door'] == 1
    alert = _alert_of(AlertType.ABNORMAL_DOOR, record.id)
    assert alert is not None
    assert alert.level == AlertLevel.DANGER
    assert alert.target_type == 'record'
    assert 'FFFFFFFF' in alert.message
    assert '卡未绑定用户' in alert.message


def test_scan_lost_card_creates_alert(app, seed):
    card = Card.query.filter_by(uid='3ADC1756').one()
    card.status = CardStatus.LOST
    db.session.commit()

    record, ok = record_service.record_event('3ADC1756',
                                             door_id=seed['doors'][0].id)
    alert_service.scan()

    alert = _alert_of(AlertType.ABNORMAL_DOOR, record.id)
    assert alert is not None
    assert '已挂失' in alert.message


def test_scan_unknown_cards_dedup_per_record(app, seed):
    r1, _ = record_service.record_event('FFFFFFF1', door_id=seed['doors'][0].id)
    r2, _ = record_service.record_event('FFFFFFF2', door_id=seed['doors'][0].id)

    counts = alert_service.scan()

    assert counts['abnormal_door'] == 2
    assert _alert_of(AlertType.ABNORMAL_DOOR, r1.id) is not None
    assert _alert_of(AlertType.ABNORMAL_DOOR, r2.id) is not None


def test_scan_repeated_denials_create_warning(app, seed):
    # 3 号门学生无授权，连续刷 3 次
    for _ in range(3):
        _, ok = record_service.record_event('3ADC1756',
                                            door_id=seed['doors'][2].id)
        assert ok is False

    counts = alert_service.scan()

    assert counts['abnormal_door'] == 1
    alert = _alert_of(AlertType.ABNORMAL_DOOR, seed['doors'][2].id)
    assert alert is not None
    assert alert.level == AlertLevel.WARNING
    assert alert.target_type == 'door'
    assert '连续 3 次刷卡被拒' in alert.message
    assert '李同学' in alert.message


def test_scan_denials_below_threshold(app, seed):
    for _ in range(2):
        record_service.record_event('3ADC1756', door_id=seed['doors'][2].id)

    counts = alert_service.scan()
    assert counts['abnormal_door'] == 0


def test_scan_old_denials_outside_window(app, seed):
    for _ in range(3):
        record_service.record_event('3ADC1756', door_id=seed['doors'][2].id)
    old = datetime.now() - timedelta(minutes=30)
    for record in AccessRecord.query.all():
        record.event_time = old
    db.session.commit()

    counts = alert_service.scan()
    assert counts['abnormal_door'] == 0


def test_scan_unknown_card_outside_24h(app, seed):
    record, _ = record_service.record_event('FFFFFFFF',
                                            door_id=seed['doors'][0].id)
    record.event_time = datetime.now() - timedelta(hours=25)
    db.session.commit()

    counts = alert_service.scan()
    assert counts['abnormal_door'] == 0


# ==================== 处理流转 ====================

def _make_alert(alert_type=AlertType.LOW_STOCK, level=AlertLevel.WARNING,
                message='测试预警'):
    alert = Alert(alert_type=alert_type, level=level, target_type='reagent',
                  target_id=1, message=message, status=AlertStatus.PENDING)
    db.session.add(alert)
    db.session.commit()
    return alert


def test_handle_mark_handled(app, seed):
    alert = _make_alert()
    alert_service.handle(alert, AlertStatus.HANDLED, '已补充库存', seed['teacher'])

    assert alert.status == AlertStatus.HANDLED
    assert alert.handled_by == seed['teacher'].id
    assert alert.handled_at is not None
    assert alert.note == '已补充库存'


def test_handle_mark_ignored(app, seed):
    alert = _make_alert()
    alert_service.handle(alert, AlertStatus.IGNORED, None, seed['admin'])

    assert alert.status == AlertStatus.IGNORED
    assert alert.note is None


def test_handle_invalid_status(app, seed):
    alert = _make_alert()
    with pytest.raises(ServiceError):
        alert_service.handle(alert, AlertStatus.PENDING, None, seed['admin'])
    assert alert.status == AlertStatus.PENDING


def test_handle_twice_rejected(app, seed):
    alert = _make_alert()
    alert_service.handle(alert, AlertStatus.HANDLED, None, seed['admin'])
    with pytest.raises(ServiceError):
        alert_service.handle(alert, AlertStatus.IGNORED, None, seed['teacher'])


# ==================== 统计 ====================

def test_stats(app, seed):
    alert_service.scan()                    # 4 条待处理，其中 2 条严重
    done = _make_alert(message='已处理预警')
    alert_service.handle(done, AlertStatus.HANDLED, None, seed['admin'])

    stats = alert_service.stats()

    assert stats['pending'] == 4
    assert stats['danger'] == 2             # 过期 + 环境
    assert stats['today'] == 5
    assert stats['handled'] == 1


def test_counts_by_type_only_pending(app, seed):
    alert_service.scan()
    done = _make_alert(message='已处理预警')
    alert_service.handle(done, AlertStatus.HANDLED, None, seed['admin'])

    counts = alert_service.counts_by_type()

    assert counts.get(AlertType.LOW_STOCK) == 1
    assert counts.get(AlertType.EXPIRING) == 1
    assert counts.get(AlertType.EXPIRED) == 1
    assert counts.get(AlertType.ENV) == 1


# ==================== 列表页 ====================

def test_index_requires_login(client):
    resp = client.get('/alerts/')
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_index_student_forbidden(client, seed):
    login(client, 'student', 'student123')
    assert client.get('/alerts/').status_code == 403


def test_index_teacher_sees_alerts(client, seed):
    login(client, 'teacher', 'teacher123')
    resp = client.get('/alerts/')
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert '预警管理' in html
    assert '丙酮' in html
    assert '库存 0瓶' in html
    assert '巡检完成，新增' in html
    assert Alert.query.count() == 4


def test_index_auto_scan_runs_once(client, seed):
    login(client, 'teacher', 'teacher123')
    client.get('/alerts/')                  # 首次：巡检生成 4 条
    resp = client.get('/alerts/')           # 再次：不应重复生成
    html = resp.get_data(as_text=True)

    assert Alert.query.count() == 4
    assert '巡检完成，新增' not in html


def test_index_filters_pending_by_default(client, seed):
    alert_service.scan()
    done = _make_alert(message='已处理预警内容')
    alert_service.handle(done, AlertStatus.HANDLED, None, seed['admin'])

    login(client, 'teacher', 'teacher123')
    html = client.get('/alerts/').get_data(as_text=True)

    assert '已处理预警内容' not in html


def test_index_status_all_shows_handled(client, seed):
    alert_service.scan()
    done = _make_alert(message='已处理预警内容')
    alert_service.handle(done, AlertStatus.HANDLED, None, seed['admin'])

    login(client, 'teacher', 'teacher123')
    html = client.get('/alerts/?status=all').get_data(as_text=True)

    assert '已处理预警内容' in html


def test_index_filter_by_type(client, seed):
    alert_service.scan()

    login(client, 'teacher', 'teacher123')
    html = client.get(f'/alerts/?type={AlertType.EXPIRED}').get_data(as_text=True)

    assert '乙醚' in html
    assert '丙酮' not in html


def test_index_filter_by_level(client, seed):
    alert_service.scan()

    login(client, 'teacher', 'teacher123')
    html = client.get(f'/alerts/?level={AlertLevel.DANGER}').get_data(as_text=True)

    assert '乙醚' in html                  # 严重
    assert '丙酮' not in html              # 警告


def test_index_filter_by_keyword(client, seed):
    alert_service.scan()

    login(client, 'teacher', 'teacher123')
    html = client.get('/alerts/?q=盐酸').get_data(as_text=True)

    assert '盐酸' in html
    assert '丙酮' not in html


def test_index_type_counts(app, seed):
    alert_service.scan()

    counts = alert_service.counts_by_type()

    assert counts[AlertType.LOW_STOCK] == 1
    assert counts[AlertType.ENV] == 1


# ==================== 详情页 ====================

def test_detail_reagent_alert(client, seed):
    alert_service.scan()
    alert = _alert_of(AlertType.EXPIRED, seed['expired'].id)

    login(client, 'teacher', 'teacher123')
    resp = client.get(f'/alerts/{alert.id}')
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert alert.message in html
    assert '乙醚' in html
    assert '已过期 5 天' in html
    assert f'/reagents/{seed["expired"].id}' in html
    assert '处理该预警' in html


def test_detail_record_alert(client, seed):
    record, _ = record_service.record_event('FFFFFFFF',
                                            door_id=seed['doors'][0].id)
    alert_service.scan()
    alert = _alert_of(AlertType.ABNORMAL_DOOR, record.id)

    login(client, 'teacher', 'teacher123')
    html = client.get(f'/alerts/{alert.id}').get_data(as_text=True)

    assert 'FFFFFFFF' in html
    assert '卡未绑定用户' in html
    assert f'/records/{record.id}' in html


def test_detail_env_alert(client, seed):
    alert_service.scan()
    alert = _alert_of(AlertType.ENV, seed['device'].id)

    login(client, 'teacher', 'teacher123')
    html = client.get(f'/alerts/{alert.id}').get_data(as_text=True)

    assert '测试柜' in html
    assert '32.8℃' in html


def test_detail_404(client, seed):
    login(client, 'teacher', 'teacher123')
    assert client.get('/alerts/999999').status_code == 404


def test_detail_student_forbidden(client, seed):
    alert_service.scan()
    alert = Alert.query.first()

    login(client, 'student', 'student123')
    assert client.get(f'/alerts/{alert.id}').status_code == 403


def test_detail_handled_alert_shows_result(client, seed):
    alert = _make_alert(message='待处理测试预警')
    alert_service.handle(alert, AlertStatus.HANDLED, '已处理完毕', seed['teacher'])

    login(client, 'admin', 'admin123')
    html = client.get(f'/alerts/{alert.id}').get_data(as_text=True)

    assert '已处理' in html
    assert '王老师' in html
    assert '已处理完毕' in html
    assert '处理该预警' not in html


# ==================== 处理接口 ====================

def test_handle_route(client, seed):
    alert = _make_alert(message='接口处理测试')
    login(client, 'teacher', 'teacher123')

    resp = client.post(f'/alerts/{alert.id}/handle',
                       data={'status': AlertStatus.HANDLED, 'note': '已通知责任人'})

    assert resp.status_code == 302
    assert alert.status == AlertStatus.HANDLED
    assert alert.handled_by == seed['teacher'].id
    assert alert.note == '已通知责任人'


def test_handle_route_student_forbidden(client, seed):
    alert = _make_alert()
    login(client, 'student', 'student123')

    resp = client.post(f'/alerts/{alert.id}/handle',
                       data={'status': AlertStatus.HANDLED})

    assert resp.status_code == 403
    assert alert.status == AlertStatus.PENDING


def test_handle_route_invalid_status(client, seed):
    alert = _make_alert()
    login(client, 'teacher', 'teacher123')

    resp = client.post(f'/alerts/{alert.id}/handle', data={'status': 'oops'})

    assert resp.status_code == 302
    assert alert.status == AlertStatus.PENDING


def test_handle_route_already_handled(client, seed):
    alert = _make_alert()
    alert_service.handle(alert, AlertStatus.HANDLED, None, seed['admin'])
    login(client, 'teacher', 'teacher123')

    client.post(f'/alerts/{alert.id}/handle', data={'status': AlertStatus.IGNORED})

    assert alert.status == AlertStatus.HANDLED


def test_scan_route(client, seed):
    login(client, 'teacher', 'teacher123')

    resp = client.post('/alerts/scan', follow_redirects=True)
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert Alert.query.count() == 4
    assert '巡检完成，新增 4 条预警' in html


def test_scan_route_student_forbidden(client, seed):
    login(client, 'student', 'student123')
    assert client.post('/alerts/scan').status_code == 403


# ==================== 导航角标 ====================

def test_nav_alert_badge_for_staff(client, seed):
    alert_service.scan()
    login(client, 'teacher', 'teacher123')

    html = client.get('/').get_data(as_text=True)

    assert '预警管理' in html
    assert 'rounded-pill bg-danger ms-1">4<' in html
