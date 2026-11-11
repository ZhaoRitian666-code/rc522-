# -*- coding: utf-8 -*-
"""
阶段 H 模拟终端 —— 接口测试

覆盖：刷卡预检、演示卡片与场景、开锁登记、环境上报、RBAC、页面渲染

运行：
    venv\\Scripts\\python.exe -m pytest tests/test_terminal.py -v
"""
from datetime import date, datetime, timedelta

import pytest

from app import create_app
from config import Config
from extensions import db
from models import (AccessRecord, Card, CardStatus, Device, DeviceStatus, Door,
                    DoorPermission, EnvRecord, HazardLevel, OpLog, OpType,
                    PermType, Reagent, ReagentStatus, RecordResult,
                    RecordSource, Role, User, UserStatus)
from services import record_service, terminal_service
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
             for i in (1, 2, 3, 4)]
    db.session.add_all(doors)
    db.session.flush()

    def make_user(username, real_name, role, password):
        user = User(username=username, real_name=real_name, role=role,
                    status=UserStatus.ACTIVE)
        user.set_password(password)
        db.session.add(user)
        return user

    admin = make_user('admin', '管理员', Role.ADMIN, 'admin123')
    teacher = make_user('teacher', '王老师', Role.TEACHER, 'teacher123')
    student = make_user('student', '李同学', Role.STUDENT, 'student123')
    db.session.flush()

    cards = {
        'student': Card(uid='3ADC1756', user_id=student.id,
                        status=CardStatus.NORMAL),
        'teacher': Card(uid='A1B2C3D4', user_id=teacher.id,
                        status=CardStatus.NORMAL),
        'admin': Card(uid='1A2B3C4D', user_id=admin.id,
                      status=CardStatus.NORMAL),
        'lost': Card(uid='BAD0C0DE', user_id=student.id,
                     status=CardStatus.LOST),
    }
    db.session.add_all(cards.values())

    db.session.add_all([
        DoorPermission(user_id=student.id, door_id=doors[0].id,
                       perm_type=PermType.SINGLE, enabled=True),
        DoorPermission(user_id=student.id, door_id=doors[1].id,
                       perm_type=PermType.DUAL, enabled=True),
        DoorPermission(user_id=teacher.id, door_id=doors[0].id,
                       perm_type=PermType.SINGLE, enabled=True),
        DoorPermission(user_id=teacher.id, door_id=doors[1].id,
                       perm_type=PermType.SINGLE, enabled=True),
        DoorPermission(user_id=admin.id, door_id=doors[3].id,
                       perm_type=PermType.SINGLE, enabled=True),
    ])

    def make_reagent(name, door, quantity, days,
                     hazard=HazardLevel.NORMAL):
        reagent = Reagent(name=name, spec='500ml', unit='瓶',
                          quantity=quantity, hazard_level=hazard,
                          location_door_id=door.id,
                          expiry_date=date.today() + timedelta(days=days),
                          low_threshold=5, status=ReagentStatus.NORMAL)
        db.session.add(reagent)
        return reagent

    ethanol = make_reagent('无水乙醇', doors[0], 50, 365,
                           HazardLevel.FLAMMABLE)
    acetone = make_reagent('丙酮', doors[0], 2, 200,
                           HazardLevel.FLAMMABLE)
    ether = make_reagent('乙醚', doors[0], 4, -10, HazardLevel.FLAMMABLE)
    hydrochloric = make_reagent('盐酸', doors[1], 20, 100,
                                HazardLevel.CORROSIVE)

    now = datetime.now()
    db.session.add_all([
        AccessRecord(card_uid='3ADC1756', user_id=student.id,
                     door_id=doors[0].id, reagent_id=ethanol.id,
                     op_type=OpType.OUT, quantity=1,
                     result=RecordResult.ALLOWED,
                     event_time=now - timedelta(hours=1),
                     source=RecordSource.SIM),
        AccessRecord(card_uid='A1B2C3D4', user_id=teacher.id,
                     door_id=doors[0].id,
                     result=RecordResult.ALLOWED,
                     event_time=now - timedelta(hours=2),
                     source=RecordSource.MQTT),
        AccessRecord(card_uid='3ADC1756', user_id=student.id,
                     door_id=doors[2].id,
                     result=RecordResult.DENIED,
                     deny_reason='无该柜门授权',
                     event_time=now - timedelta(days=1),
                     source=RecordSource.SIM),
        EnvRecord(device_id=device.id, temperature=24.5, humidity=55.0,
                  record_time=now - timedelta(minutes=10)),
    ])
    db.session.commit()

    return {'device': device, 'doors': doors, 'admin': admin,
            'teacher': teacher, 'student': student, 'cards': cards,
            'ethanol': ethanol, 'acetone': acetone, 'ether': ether,
            'hydrochloric': hydrochloric}


def login(client, username, password):
    return client.post('/login', data={'username': username,
                                       'password': password})


# ==================== 页面与 RBAC ====================

def test_page_requires_login(client, seed):
    response = client.get('/terminal/')
    assert response.status_code == 302
    assert '/login' in response.headers['Location']


def test_page_forbidden_for_student(client, seed):
    login(client, 'student', 'student123')
    assert client.get('/terminal/').status_code == 403


def test_page_renders_for_teacher(client, seed):
    login(client, 'teacher', 'teacher123')
    response = client.get('/terminal/')
    assert response.status_code == 200

    html = response.get_data(as_text=True)
    assert '模拟终端' in html
    assert 'doorGrid' in html
    assert '一键演示场景' in html
    assert 'BAD0C0DE' in html
    assert 'DEADBEEF' in html
    assert 'SCENARIOS' in html


def test_page_renders_for_admin(client, seed):
    login(client, 'admin', 'admin123')
    response = client.get('/terminal/')
    assert response.status_code == 200
    assert '模拟终端' in response.get_data(as_text=True)


def test_nav_link_only_for_staff(client, seed):
    login(client, 'student', 'student123')
    html = client.get('/').get_data(as_text=True)
    assert 'href="/terminal/"' not in html

    client.post('/logout')
    login(client, 'teacher', 'teacher123')
    html = client.get('/').get_data(as_text=True)
    assert 'href="/terminal/"' in html


# ==================== 刷卡预检 ====================

def test_scan_card_ok(app, seed):
    result = terminal_service.scan_card('3adc1756')

    assert result['ok'] is True
    assert result['uid'] == '3ADC1756'
    assert result['reason'] == ''
    assert result['card']['status'] == CardStatus.NORMAL
    assert result['user']['real_name'] == '李同学'
    assert result['user']['role_label'] == '学生'

    permissions = {item['door_id']: item for item in result['permissions']}
    assert len(permissions) == 2

    single = permissions[seed['doors'][0].id]
    assert single['perm_type'] == PermType.SINGLE
    assert single['active'] is True
    assert single['state_label'] == '生效中'

    dual = permissions[seed['doors'][1].id]
    assert dual['perm_type'] == PermType.DUAL
    assert [v['uid'] for v in dual['verifiers']] == ['A1B2C3D4']


def test_scan_card_unknown(app, seed):
    result = terminal_service.scan_card('DEADBEEF')
    assert result['ok'] is False
    assert result['reason'] == '卡未绑定用户'
    assert result['card'] is None
    assert result['user'] is None
    assert result['permissions'] == []


def test_scan_card_lost(app, seed):
    result = terminal_service.scan_card('BAD0C0DE')
    assert result['ok'] is False
    assert result['reason'] == '卡片已挂失'
    assert result['user']['real_name'] == '李同学'


def test_scan_card_pending_and_disabled(app, seed):
    student = seed['student']

    student.status = UserStatus.PENDING
    db.session.commit()
    assert terminal_service.scan_card('3ADC1756')['reason'] == '账号待审核'

    student.status = UserStatus.DISABLED
    db.session.commit()
    assert terminal_service.scan_card('3ADC1756')['reason'] == '账号已停用'


def test_scan_card_expired_permission(app, seed):
    db.session.add(DoorPermission(
        user_id=seed['student'].id, door_id=seed['doors'][2].id,
        perm_type=PermType.TEMP, enabled=True,
        valid_to=datetime.now() - timedelta(days=1)))
    db.session.commit()

    result = terminal_service.scan_card('3ADC1756')
    item = next(p for p in result['permissions']
                if p['door_id'] == seed['doors'][2].id)
    assert item['active'] is False
    assert item['state'] == 'expired'
    assert item['state_label'] == '已过期'


def test_scan_card_disabled_permission(app, seed):
    perm = DoorPermission.query.filter_by(
        user_id=seed['student'].id, door_id=seed['doors'][0].id).first()
    perm.enabled = False
    db.session.commit()

    result = terminal_service.scan_card('3ADC1756')
    item = next(p for p in result['permissions']
                if p['door_id'] == seed['doors'][0].id)
    assert item['active'] is False
    assert item['state'] == 'disabled'
    assert item['state_label'] == '已停用'


def test_scan_card_bad_uid(app, seed):
    with pytest.raises(ServiceError):
        terminal_service.scan_card('XYZ')


def test_scan_does_not_create_record(app, seed):
    before = AccessRecord.query.count()
    terminal_service.scan_card('3ADC1756')
    assert AccessRecord.query.count() == before


def test_demo_cards_include_special_cards(app, seed):
    cards = terminal_service.demo_cards()
    uids = [card['uid'] for card in cards]

    assert '3ADC1756' in uids
    assert 'A1B2C3D4' in uids
    assert '1A2B3C4D' in uids
    assert 'BAD0C0DE' in uids
    assert 'DEADBEEF' in uids

    lost = next(card for card in cards if card['uid'] == 'BAD0C0DE')
    assert lost['status_label'] == '挂失'
    unknown = next(card for card in cards if card['uid'] == 'DEADBEEF')
    assert unknown['status_label'] == '未绑定'


# ==================== 柜门面板与最近记录 ====================

def test_board_marks_unavailable_and_low_stock(app, seed):
    data = terminal_service.board()

    assert data['device'].device_no == 'DEV-T'
    assert len(data['doors']) == 4

    door = next(item for item in data['doors']
                if item['id'] == seed['doors'][0].id)
    reagents = {item['name']: item for item in door['reagents']}

    assert reagents['乙醚']['unavailable'] is True
    assert reagents['乙醚']['expiry_state'] == 'expired'
    assert reagents['丙酮']['low_stock'] is True
    assert reagents['无水乙醇']['unavailable'] is False


def test_recent_records_only_sim(app, seed):
    rows = terminal_service.recent_records()
    assert rows
    assert all(row.source == RecordSource.SIM for row in rows)
    assert rows[0].event_time >= rows[-1].event_time


def test_record_payload_contains_url(app, seed):
    record = AccessRecord.query.filter_by(source=RecordSource.SIM).first()
    payload = terminal_service.record_payload(record)

    assert payload['url'] == f'/records/{record.id}'
    assert payload['user'] == '李同学'
    assert payload['source_label'] == '模拟终端'


def test_page_data_keys(app, seed):
    data = terminal_service.page_data()
    for key in ('device', 'online', 'doors', 'demo_cards', 'scenarios',
                'recent_records', 'latest_env'):
        assert key in data


# ==================== 演示场景 ====================

def test_demo_scenarios_cover_expected_cases(app, seed):
    scenarios = terminal_service.demo_scenarios()
    keys = {scenario['key'] for scenario in scenarios}

    assert {'single', 'dual', 'expired', 'no_permission', 'low_stock',
            'lost', 'unknown'} <= keys

    allowed = {scenario['key'] for scenario in scenarios
               if scenario['expect'] == 'allowed'}
    assert allowed == {'single', 'dual'}


def test_demo_scenarios_produce_expected_results(app, seed):
    """逐个执行场景，结果必须与页面标注的“预期允许 / 预期拒绝”一致"""
    scenarios = terminal_service.demo_scenarios()
    assert len(scenarios) >= 7

    for scenario in scenarios:
        payload = scenario['payload']
        _record, ok = record_service.record_event(
            card_uid=payload.get('uid'),
            door_id=payload.get('door_id'),
            reagent_id=payload.get('reagent_id'),
            op_type=payload.get('op_type', OpType.OUT),
            quantity=payload.get('quantity'),
            source=RecordSource.SIM,
            verify_uid=payload.get('verify_uid'))
        assert ok is (scenario['expect'] == 'allowed'), scenario['key']


# ==================== 刷卡接口 ====================

def test_api_scan_ok(client, seed):
    login(client, 'teacher', 'teacher123')
    response = client.post('/terminal/api/scan', json={'uid': '3ADC1756'})

    assert response.status_code == 200
    data = response.get_json()
    assert data['ok'] is True
    assert data['user']['real_name'] == '李同学'


def test_api_scan_business_rejection_returns_200(client, seed):
    login(client, 'teacher', 'teacher123')
    response = client.post('/terminal/api/scan', json={'uid': 'DEADBEEF'})

    assert response.status_code == 200
    data = response.get_json()
    assert data['ok'] is False
    assert data['reason'] == '卡未绑定用户'


def test_api_scan_bad_uid_returns_400(client, seed):
    login(client, 'teacher', 'teacher123')
    response = client.post('/terminal/api/scan', json={'uid': 'XYZ'})

    assert response.status_code == 400
    assert response.get_json()['ok'] is False
    assert '卡号格式' in response.get_json()['error']


def test_api_scan_student_forbidden(client, seed):
    login(client, 'student', 'student123')
    response = client.post('/terminal/api/scan', json={'uid': '3ADC1756'})
    assert response.status_code == 403


def test_api_scan_anonymous_redirects(client, seed):
    response = client.post('/terminal/api/scan', json={'uid': '3ADC1756'})
    assert response.status_code == 302


# ==================== 开锁接口 ====================

def test_operate_allowed_creates_record_and_log(client, seed):
    login(client, 'teacher', 'teacher123')
    before = AccessRecord.query.count()

    response = client.post('/terminal/api/operate', json={
        'uid': '3ADC1756', 'door_id': seed['doors'][0].id,
        'reagent_id': seed['ethanol'].id, 'op_type': 'out', 'quantity': 1})
    assert response.status_code == 200

    data = response.get_json()
    assert data['ok'] is True
    assert data['record']['result'] == RecordResult.ALLOWED
    assert data['record']['user'] == '李同学'
    assert data['record']['reagent'] == '无水乙醇'
    assert data['record']['url'].startswith('/records/')
    assert AccessRecord.query.count() == before + 1

    record = db.session.get(AccessRecord, data['record']['id'])
    assert record.source == RecordSource.SIM

    log = (OpLog.query.filter_by(action='模拟终端操作')
           .order_by(OpLog.id.desc()).first())
    assert log is not None
    assert log.target_id == record.id


def test_operate_without_permission_records_denial(client, seed):
    login(client, 'teacher', 'teacher123')

    response = client.post('/terminal/api/operate', json={
        'uid': '3ADC1756', 'door_id': seed['doors'][2].id, 'op_type': 'out'})
    assert response.status_code == 200

    data = response.get_json()
    assert data['ok'] is False
    assert data['reason'] == '无该柜门授权'

    record = db.session.get(AccessRecord, data['record']['id'])
    assert record.result == RecordResult.DENIED
    assert record.deny_reason == '无该柜门授权'


def test_operate_dual_requires_verifier(client, seed):
    login(client, 'teacher', 'teacher123')

    response = client.post('/terminal/api/operate', json={
        'uid': '3ADC1756', 'door_id': seed['doors'][1].id, 'op_type': 'out'})
    data = response.get_json()

    assert data['ok'] is False
    assert data['reason'] == '该柜门需双人核验，请再刷一张卡'


def test_operate_dual_with_verifier_succeeds(client, seed):
    login(client, 'teacher', 'teacher123')

    response = client.post('/terminal/api/operate', json={
        'uid': '3ADC1756', 'door_id': seed['doors'][1].id,
        'reagent_id': seed['hydrochloric'].id, 'op_type': 'out',
        'quantity': 1, 'verify_uid': 'A1B2C3D4'})
    data = response.get_json()

    assert data['ok'] is True
    record = db.session.get(AccessRecord, data['record']['id'])
    assert record.verify_user_id == seed['teacher'].id
    assert data['record']['verifier'] == '王老师'


def test_operate_dual_with_own_second_card_denied(client, seed):
    """挂失卡 BAD0C0DE 属于学生本人，应命中的是“不能用本人另一张卡”"""
    login(client, 'teacher', 'teacher123')

    response = client.post('/terminal/api/operate', json={
        'uid': '3ADC1756', 'door_id': seed['doors'][1].id,
        'op_type': 'out', 'verify_uid': 'BAD0C0DE'})
    data = response.get_json()

    assert data['ok'] is False
    assert data['reason'] == '双人核验不能使用本人的另一张卡'


def test_operate_dual_with_lost_verifier_denied(client, seed):
    """核验人自己的卡已挂失：先通过本人卡检查，再命中挂失"""
    db.session.add(Card(uid='CAFEBABE', user_id=seed['teacher'].id,
                        status=CardStatus.LOST))
    db.session.commit()
    login(client, 'teacher', 'teacher123')

    response = client.post('/terminal/api/operate', json={
        'uid': '3ADC1756', 'door_id': seed['doors'][1].id,
        'op_type': 'out', 'verify_uid': 'CAFEBABE'})
    data = response.get_json()

    assert data['ok'] is False
    assert '挂失' in data['reason']


def test_operate_unknown_card_records_denial(client, seed):
    login(client, 'teacher', 'teacher123')

    response = client.post('/terminal/api/operate', json={
        'uid': 'DEADBEEF', 'door_id': seed['doors'][0].id, 'op_type': 'out'})
    data = response.get_json()

    assert data['ok'] is False
    assert data['reason'] == '卡未绑定用户'
    record = db.session.get(AccessRecord, data['record']['id'])
    assert record.user_id is None


def test_operate_invalid_params_return_400(client, seed):
    login(client, 'teacher', 'teacher123')
    door_id = seed['doors'][0].id
    before = AccessRecord.query.count()

    bad_payloads = [
        {'uid': 'XYZ', 'door_id': door_id},
        {'uid': '3ADC1756', 'door_id': 'abc'},
        {'uid': '3ADC1756', 'door_id': door_id, 'reagent_id': 'abc'},
        {'uid': '3ADC1756', 'door_id': door_id, 'quantity': 'abc'},
    ]
    for payload in bad_payloads:
        response = client.post('/terminal/api/operate', json=payload)
        assert response.status_code == 400, payload
        assert response.get_json()['ok'] is False

    assert AccessRecord.query.count() == before


def test_operate_student_forbidden(client, seed):
    login(client, 'student', 'student123')
    response = client.post('/terminal/api/operate', json={
        'uid': '3ADC1756', 'door_id': seed['doors'][0].id})
    assert response.status_code == 403


# ==================== 环境上报接口 ====================

def test_env_report_updates_heartbeat_and_env(client, seed):
    login(client, 'teacher', 'teacher123')
    before = EnvRecord.query.count()

    response = client.post('/terminal/api/env',
                           json={'temperature': 25.5, 'humidity': 60.0})
    assert response.status_code == 200

    data = response.get_json()
    assert data['ok'] is True
    assert data['env']['temperature'] == 25.5
    assert data['env']['humidity'] == 60.0
    assert '25.5℃' in data['detail']
    assert EnvRecord.query.count() == before + 1

    device = db.session.get(Device, seed['device'].id)
    assert device.status == DeviceStatus.ONLINE
    assert device.last_heartbeat is not None

    assert OpLog.query.filter_by(action='模拟终端环境上报').count() >= 1


def test_env_report_without_values_only_refreshes_heartbeat(client, seed):
    login(client, 'teacher', 'teacher123')
    before = EnvRecord.query.count()

    response = client.post('/terminal/api/env', json={})
    assert response.status_code == 200

    data = response.get_json()
    assert data['ok'] is True
    assert data['env'] is None
    assert '心跳' in data['detail']
    assert EnvRecord.query.count() == before


def test_env_report_invalid_temperature(client, seed):
    login(client, 'teacher', 'teacher123')
    before = EnvRecord.query.count()

    response = client.post('/terminal/api/env',
                           json={'temperature': 200, 'humidity': 50})
    assert response.status_code == 400
    assert response.get_json()['ok'] is False
    assert EnvRecord.query.count() == before


def test_env_report_student_forbidden(client, seed):
    login(client, 'student', 'student123')
    response = client.post('/terminal/api/env',
                           json={'temperature': 25, 'humidity': 50})
    assert response.status_code == 403


def test_env_report_without_device(client, app):
    """库里还没有终端设备时，环境上报返回 404；页面仍可打开"""
    user = User(username='nodevice', real_name='无设备教师',
                role=Role.TEACHER, status=UserStatus.ACTIVE)
    user.set_password('teacher123')
    db.session.add(user)
    db.session.commit()

    login(client, 'nodevice', 'teacher123')
    assert client.get('/terminal/').status_code == 200

    response = client.post('/terminal/api/env',
                           json={'temperature': 25, 'humidity': 50})
    assert response.status_code == 404
    assert response.get_json()['ok'] is False
