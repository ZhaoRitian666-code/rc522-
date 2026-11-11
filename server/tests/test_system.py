# -*- coding: utf-8 -*-
"""
子系统⑤ 系统管理 —— 接口测试（阶段 G）

覆盖：心跳与在线判定、设备监控、数据仪表盘、操作日志、日志导出、RBAC

运行：
    venv\\Scripts\\python.exe -m pytest tests/test_system.py -v
"""
import io
from datetime import date, datetime, time, timedelta

import pytest
from openpyxl import load_workbook

from app import create_app
from config import Config
from extensions import db
from models import (AccessRecord, Alert, AlertLevel, AlertStatus, AlertType,
                    Device, DeviceStatus, Door, EnvRecord, HazardLevel, OpLog,
                    OpType, Reagent, ReagentStatus, RecordResult, RecordSource,
                    Role, User, UserStatus)
from services import system_service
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
    device = Device(device_no='DEV-T', name='测试柜', location='测试实验室',
                    status=DeviceStatus.OFFLINE)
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

    reagent = Reagent(name='无水乙醇', spec='500ml', unit='瓶', quantity=50,
                      hazard_level=HazardLevel.FLAMMABLE,
                      location_door_id=doors[0].id, position='A 层',
                      expiry_date=date.today() + timedelta(days=365),
                      low_threshold=10, status=ReagentStatus.NORMAL)
    db.session.add(reagent)
    db.session.flush()

    def make_record(days_ago, hour, result, user=student, door=doors[0],
                    reason=None):
        record = AccessRecord(
            card_uid='3ADC1756', user_id=user.id, door_id=door.id,
            reagent_id=reagent.id if result == RecordResult.ALLOWED else None,
            op_type=OpType.OUT if result == RecordResult.ALLOWED else None,
            quantity=1 if result == RecordResult.ALLOWED else None,
            result=result, deny_reason=reason,
            event_time=datetime.combine(
                date.today() - timedelta(days=days_ago), time(hour, 0)),
            source=RecordSource.SIM,
        )
        db.session.add(record)
        return record

    make_record(0, 9, RecordResult.ALLOWED)
    make_record(0, 10, RecordResult.DENIED, reason='无该柜门授权')
    make_record(1, 11, RecordResult.ALLOWED, user=teacher, door=doors[1])
    make_record(3, 12, RecordResult.DENIED, reason='授权已过期')

    now = datetime.now()
    db.session.add_all([
        EnvRecord(device_id=device.id, temperature=24.5, humidity=55.0,
                  record_time=now - timedelta(hours=1)),
        EnvRecord(device_id=device.id, temperature=31.0, humidity=60.0,
                  record_time=now),
        Alert(alert_type=AlertType.ENV, level=AlertLevel.DANGER,
              target_type='device', target_id=device.id,
              message='测试柜 环境异常：温度 31℃ 高于上限 30℃',
              status=AlertStatus.PENDING, created_at=now),
        OpLog(operator_id=admin.id, action='登录系统', detail='管理员登录',
              ip='127.0.0.1', created_at=now - timedelta(hours=1)),
        OpLog(operator_id=teacher.id, action='模拟心跳', detail='心跳已刷新',
              ip='127.0.0.1', created_at=now - timedelta(hours=2)),
        OpLog(operator_id=admin.id, action='导出操作日志', detail='共 3 条',
              ip='10.0.0.1', created_at=now - timedelta(days=2)),
    ])
    db.session.commit()

    return {'device': device, 'doors': doors, 'admin': admin,
            'teacher': teacher, 'student': student, 'reagent': reagent}


def login(client, username, password):
    return client.post('/login', data={'username': username, 'password': password})


# ==================== 心跳与在线判定 ====================

def test_is_online_fresh_heartbeat(app, seed):
    device = seed['device']
    device.last_heartbeat = datetime.now() - timedelta(minutes=1)
    assert system_service.is_online(device) is True


def test_is_online_stale_heartbeat(app, seed):
    device = seed['device']
    device.last_heartbeat = datetime.now() - timedelta(minutes=10)
    assert system_service.is_online(device) is False


def test_is_online_without_heartbeat(app, seed):
    assert system_service.is_online(seed['device']) is False


def test_heartbeat_marks_device_online(app, seed):
    device, env = system_service.heartbeat('DEV-T', 24.6, 56.0)

    assert device.status == DeviceStatus.ONLINE
    assert device.last_heartbeat is not None
    assert system_service.is_online(device) is True
    assert env is not None
    assert env.temperature == 24.6
    assert env.humidity == 56.0
    assert EnvRecord.query.count() == 3


def test_heartbeat_without_env(app, seed):
    device, env = system_service.heartbeat('DEV-T')

    assert device.status == DeviceStatus.ONLINE
    assert env is None
    assert EnvRecord.query.count() == 2


def test_heartbeat_unknown_device(app, seed):
    with pytest.raises(ServiceError):
        system_service.heartbeat('NOPE', 20, 50)


def test_heartbeat_blank_device(app, seed):
    with pytest.raises(ServiceError):
        system_service.heartbeat('', 20, 50)


def test_heartbeat_bad_temperature(app, seed):
    with pytest.raises(ServiceError):
        system_service.heartbeat('DEV-T', 'abc', 50)
    assert seed['device'].last_heartbeat is None


def test_heartbeat_temperature_out_of_range(app, seed):
    with pytest.raises(ServiceError):
        system_service.heartbeat('DEV-T', 120, 50)


def test_heartbeat_humidity_out_of_range(app, seed):
    with pytest.raises(ServiceError):
        system_service.heartbeat('DEV-T', 25, -1)


def test_refresh_marks_stale_offline(app, seed):
    device = seed['device']
    device.status = DeviceStatus.ONLINE
    device.last_heartbeat = datetime.now() - timedelta(minutes=10)
    db.session.commit()

    assert system_service.refresh_device_status() == 1
    assert device.status == DeviceStatus.OFFLINE


def test_refresh_keeps_fresh_online(app, seed):
    device = seed['device']
    device.status = DeviceStatus.ONLINE
    device.last_heartbeat = datetime.now()
    db.session.commit()

    assert system_service.refresh_device_status() == 0
    assert device.status == DeviceStatus.ONLINE


# ==================== 设备监控 ====================

def test_device_stats(app, seed):
    stats = system_service.device_stats()

    assert stats == {'total': 1, 'online': 0, 'offline': 1, 'doors': 3}


def test_device_rows(app, seed):
    rows = system_service.device_rows()

    assert len(rows) == 1
    assert rows[0]['device'].device_no == 'DEV-T'
    assert rows[0]['online'] is False
    assert rows[0]['door_count'] == 3
    assert rows[0]['records_today'] == 2
    assert rows[0]['latest_env'].temperature == 31.0


def test_device_detail_snapshot(app, seed):
    detail = system_service.device_detail(seed['device'])

    assert detail['online'] is False
    assert len(detail['doors']) == 3
    assert detail['records_today'] == 2
    assert detail['doors'][0]['records_today'] == 2
    assert detail['doors'][1]['records_today'] == 0
    assert detail['latest_env'].temperature == 31.0
    assert len(detail['recent_records']) == 4


def test_env_series(app, seed):
    series = system_service.env_series(seed['device'])

    assert len(series['labels']) == 2
    assert series['temperature'] == [24.5, 31.0]
    assert series['humidity'] == [55.0, 60.0]


# ==================== 数据仪表盘 ====================

def test_dashboard_stats(app, seed):
    stats = system_service.dashboard()['stats']

    assert stats['users_total'] == 3
    assert stats['users_active'] == 3
    assert stats['reagents_total'] == 1
    assert stats['records_today'] == 2
    assert stats['records_allowed_today'] == 1
    assert stats['records_denied_today'] == 1
    assert stats['alerts_pending'] == 1
    assert stats['devices_total'] == 1
    assert stats['devices_online'] == 0
    assert stats['doors_total'] == 3


def test_dashboard_trend(app, seed):
    trend = system_service.dashboard(days=7)['trend']

    assert len(trend['labels']) == 7
    assert len(trend['allowed']) == 7
    assert len(trend['denied']) == 7
    assert trend['allowed'][-1] == 1        # 今天允许
    assert trend['denied'][-1] == 1         # 今天拒绝
    assert trend['allowed'][-2] == 1        # 昨天允许
    assert trend['denied'][-4] == 1         # 三天前拒绝
    assert sum(trend['allowed']) == 2
    assert sum(trend['denied']) == 2


def test_dashboard_result_pie(app, seed):
    pie = system_service.dashboard()['result_pie']

    assert {item['name']: item['value'] for item in pie} == {
        '允许': 2, '拒绝': 2}


def test_dashboard_hazard_pie(app, seed):
    pie = system_service.dashboard()['hazard_pie']

    assert pie == [{'name': '易燃', 'value': 1}]


def test_dashboard_top_doors(app, seed):
    top = system_service.dashboard()['top_doors']

    assert top['labels'] == ['1 号柜门', '2 号柜门']
    assert top['counts'] == [3, 1]


def test_dashboard_recent_lists(app, seed):
    data = system_service.dashboard()

    assert len(data['recent_alerts']) == 1
    assert data['recent_alerts'][0].level == AlertLevel.DANGER
    assert len(data['recent_records']) == 4


def test_dashboard_empty_database(app):
    data = system_service.dashboard()

    assert data['stats']['records_today'] == 0
    assert data['stats']['devices_total'] == 0
    assert len(data['trend']['labels']) == 7
    assert data['top_doors']['labels'] == []
    assert data['result_pie'][0]['value'] == 0


# ==================== 仪表盘页面 ====================

def test_dashboard_requires_login(client):
    resp = client.get('/system/')
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_dashboard_student_forbidden(client, seed):
    login(client, 'student', 'student123')
    assert client.get('/system/').status_code == 403


def test_dashboard_teacher_page(client, seed):
    login(client, 'teacher', 'teacher123')
    resp = client.get('/system/')
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert '数据仪表盘' in html
    assert 'trendChart' in html
    assert 'resultChart' in html
    assert 'doorChart' in html
    assert 'hazardChart' in html
    assert 'echarts.init' in html
    assert '测试柜' in html


def test_dashboard_empty_page(client, seed):
    AccessRecord.query.delete()
    db.session.commit()

    login(client, 'teacher', 'teacher123')
    resp = client.get('/system/')

    assert resp.status_code == 200
    assert '暂无数据' in resp.get_data(as_text=True)


# ==================== 设备页面 ====================

def test_devices_page(client, seed):
    login(client, 'teacher', 'teacher123')
    resp = client.get('/system/devices')
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert '设备监控' in html
    assert 'DEV-T' in html
    assert '测试柜' in html
    assert '离线' in html


def test_device_detail_page(client, seed):
    login(client, 'teacher', 'teacher123')
    resp = client.get(f"/system/devices/{seed['device'].id}")
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert '模拟设备心跳' in html
    assert '柜门状态' in html
    assert '1 号柜门' in html
    assert 'tempChart' in html
    assert '31℃' in html


def test_device_detail_404(client, seed):
    login(client, 'teacher', 'teacher123')
    assert client.get('/system/devices/999999').status_code == 404


def test_simulate_heartbeat_route(client, seed):
    login(client, 'teacher', 'teacher123')
    device = seed['device']

    resp = client.post(f'/system/devices/{device.id}/heartbeat',
                       data={'temperature': '25.5', 'humidity': '50'},
                       follow_redirects=True)
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert device.status == DeviceStatus.ONLINE
    assert device.last_heartbeat is not None
    assert EnvRecord.query.count() == 3
    assert '心跳已刷新' in html
    # 初始化数据里已有一条“模拟心跳”日志，路由处理后又新增一条
    assert OpLog.query.filter_by(action='模拟心跳').count() == 2


def test_simulate_heartbeat_invalid_value(client, seed):
    login(client, 'teacher', 'teacher123')
    device = seed['device']

    resp = client.post(f'/system/devices/{device.id}/heartbeat',
                       data={'temperature': 'abc'}, follow_redirects=True)

    assert resp.status_code == 200
    assert '温度必须是数字' in resp.get_data(as_text=True)
    assert EnvRecord.query.count() == 2
    assert device.last_heartbeat is None


def test_simulate_heartbeat_student_forbidden(client, seed):
    login(client, 'student', 'student123')
    resp = client.post(f"/system/devices/{seed['device'].id}/heartbeat",
                       data={'temperature': '25'})

    assert resp.status_code == 403
    assert seed['device'].last_heartbeat is None


# ==================== 操作日志 ====================

def test_logs_requires_login(client):
    assert client.get('/system/logs').status_code == 302


def test_logs_student_forbidden(client, seed):
    login(client, 'student', 'student123')
    assert client.get('/system/logs').status_code == 403


def test_logs_teacher_forbidden(client, seed):
    login(client, 'teacher', 'teacher123')
    assert client.get('/system/logs').status_code == 403


def test_logs_admin_page(client, seed):
    login(client, 'admin', 'admin123')
    resp = client.get('/system/logs')
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert '操作日志' in html
    assert '登录系统' in html
    assert '模拟心跳' in html
    assert '管理员' in html
    assert '王老师' in html


def test_logs_operator_dropdown_only_operators(client, seed):
    login(client, 'admin', 'admin123')
    html = client.get('/system/logs').get_data(as_text=True)

    assert '李同学' not in html       # 学生没有任何操作日志


def test_logs_filter_by_action(client, seed):
    login(client, 'admin', 'admin123')
    html = client.get('/system/logs?action=登录系统').get_data(as_text=True)

    assert '管理员登录' in html
    assert '心跳已刷新' not in html


def test_logs_filter_by_operator_name(client, seed):
    login(client, 'admin', 'admin123')
    html = client.get('/system/logs?q=王老师').get_data(as_text=True)

    assert '心跳已刷新' in html
    assert '管理员登录' not in html


def test_logs_filter_by_date(client, seed):
    login(client, 'admin', 'admin123')
    html = client.get(
        f'/system/logs?date_from={date.today().isoformat()}').get_data(as_text=True)

    assert '管理员登录' in html
    assert '共 3 条' not in html      # 两天前的日志被过滤


def test_logs_export(client, seed):
    login(client, 'admin', 'admin123')
    resp = client.get('/system/logs/export')

    assert resp.status_code == 200
    assert 'spreadsheetml' in resp.headers['Content-Type']

    wb = load_workbook(io.BytesIO(resp.data))
    ws = wb.active
    assert ws.title == '操作日志'
    # 表头 + 3 条演示日志 + 本次登录产生的 1 条登录日志
    assert ws.max_row == 5
    assert ws.cell(row=1, column=1).value == '时间'


def test_logs_export_teacher_forbidden(client, seed):
    login(client, 'teacher', 'teacher123')
    assert client.get('/system/logs/export').status_code == 403


# ==================== 设备心跳接口 ====================

def test_heartbeat_api_requires_token(client, seed):
    resp = client.post('/system/api/heartbeat', json={'device_no': 'DEV-T'})
    assert resp.status_code == 401
    assert resp.get_json()['ok'] is False


def test_heartbeat_api_rejects_bad_token(client, seed):
    resp = client.post('/system/api/heartbeat', json={'device_no': 'DEV-T'},
                       headers={'X-Device-Token': 'wrong'})
    assert resp.status_code == 401


def test_heartbeat_api_rejects_non_ascii_token(client, seed):
    # 非 ASCII 令牌应正常返回 401，而不是抛 TypeError 变成 500
    resp = client.post('/system/api/heartbeat', json={'device_no': 'DEV-T'},
                       headers={'X-Device-Token': '设备令牌'})
    assert resp.status_code == 401


def test_heartbeat_api_updates_device(client, seed):
    token = app_token(client)
    resp = client.post('/system/api/heartbeat',
                       json={'device_no': 'DEV-T', 'temperature': 23.4,
                             'humidity': 52.0},
                       headers={'X-Device-Token': token})
    body = resp.get_json()

    assert resp.status_code == 200
    assert body['ok'] is True
    assert body['device']['status'] == DeviceStatus.ONLINE
    assert body['env']['temperature'] == 23.4
    assert EnvRecord.query.count() == 3


def test_heartbeat_api_without_env(client, seed):
    resp = client.post('/system/api/heartbeat', json={'device_no': 'DEV-T'},
                       headers={'X-Device-Token': app_token(client)})

    assert resp.status_code == 200
    assert resp.get_json()['env'] is None


def test_heartbeat_api_unknown_device(client, seed):
    resp = client.post('/system/api/heartbeat', json={'device_no': 'NOPE'},
                       headers={'X-Device-Token': app_token(client)})

    assert resp.status_code == 400
    assert '未注册' in resp.get_json()['error']


def test_heartbeat_api_invalid_temperature(client, seed):
    resp = client.post('/system/api/heartbeat',
                       json={'device_no': 'DEV-T', 'temperature': 'hot'},
                       headers={'X-Device-Token': app_token(client)})

    assert resp.status_code == 400
    assert '温度必须是数字' in resp.get_json()['error']


def app_token(client):
    """从测试应用配置读取设备令牌"""
    return client.application.config['DEVICE_TOKEN']


# ==================== 导航 ====================

def test_nav_system_link_for_staff(client, seed):
    login(client, 'teacher', 'teacher123')
    html = client.get('/').get_data(as_text=True)

    assert '系统管理' in html
    assert 'href="/system/"' in html


def test_nav_system_hidden_for_student(client, seed):
    login(client, 'student', 'student123')
    html = client.get('/').get_data(as_text=True)

    assert 'href="/system/"' not in html
