# -*- coding: utf-8 -*-
"""
子系统③ 存取记录 —— 接口测试（阶段 E）

覆盖：事件接入判定、三级权限、双人核验、多维查询、四方溯源、导出、RBAC

运行：
    venv\\Scripts\\python.exe -m pytest tests/ -v
"""
import io
from datetime import date, datetime, timedelta

import pytest
from openpyxl import load_workbook

from app import create_app
from config import Config
from core.errors import ServiceError
from core.extensions import db
from subsystems.access import service as record_service
from subsystems.access.models import (AccessRecord, OpType, RecordResult,
                                      RecordSource)
from subsystems.identity.models import (Card, CardStatus, Device, Door,
                                        DoorPermission, PermType, Role, User,
                                        UserStatus)
from subsystems.reagent.models import HazardLevel, Reagent, ReagentStatus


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
    device = Device(device_no='DEV-T', name='测试柜')
    db.session.add(device)
    db.session.flush()

    doors = [Door(device_id=device.id, door_no=i, label=f'{i} 号柜门')
             for i in (1, 2, 3, 4)]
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
    student2 = make('student2', '赵同学', Role.STUDENT, 'student456')
    db.session.flush()

    db.session.add_all([
        Card(uid='3ADC1756', user_id=student.id, status=CardStatus.NORMAL),
        Card(uid='11223344', user_id=student.id, status=CardStatus.NORMAL),
        Card(uid='A1B2C3D4', user_id=teacher.id, status=CardStatus.NORMAL),
        Card(uid='55667788', user_id=admin.id, status=CardStatus.NORMAL),
        Card(uid='99AABBCC', user_id=student2.id, status=CardStatus.NORMAL),
    ])

    now = datetime.now()
    db.session.add_all([
        # 1 号门：学生单人授权；教师也可
        DoorPermission(user_id=student.id, door_id=doors[0].id,
                       perm_type=PermType.SINGLE, enabled=True),
        DoorPermission(user_id=teacher.id, door_id=doors[0].id,
                       perm_type=PermType.SINGLE, enabled=True),
        # 2 号门：学生双人核验；教师单人
        DoorPermission(user_id=student.id, door_id=doors[1].id,
                       perm_type=PermType.DUAL, enabled=True),
        DoorPermission(user_id=teacher.id, door_id=doors[1].id,
                       perm_type=PermType.SINGLE, enabled=True),
        # 3 号门：学生授权已过期
        DoorPermission(user_id=student.id, door_id=doors[2].id,
                       perm_type=PermType.SINGLE, enabled=True,
                       valid_from=now - timedelta(days=30),
                       valid_to=now - timedelta(days=1)),
        # 4 号门：管理员授权尚未生效
        DoorPermission(user_id=admin.id, door_id=doors[3].id,
                       perm_type=PermType.SINGLE, enabled=True,
                       valid_from=now + timedelta(days=1)),
    ])

    normal = Reagent(name='无水乙醇', cas_no='64-17-5', spec='500ml', unit='瓶',
                     quantity=50, hazard_level=HazardLevel.FLAMMABLE,
                     location_door_id=doors[0].id, position='A 层',
                     expiry_date=date.today() + timedelta(days=365),
                     low_threshold=10, status=ReagentStatus.NORMAL)
    expired = Reagent(name='乙醚', cas_no='60-29-7', spec='500ml', unit='瓶',
                      quantity=4, hazard_level=HazardLevel.FLAMMABLE,
                      location_door_id=doors[0].id, position='A 层',
                      expiry_date=date.today() - timedelta(days=5),
                      low_threshold=5, status=ReagentStatus.NORMAL)
    scarce = Reagent(name='丙酮', cas_no='67-64-1', spec='500ml', unit='瓶',
                     quantity=2, hazard_level=HazardLevel.FLAMMABLE,
                     location_door_id=doors[0].id, position='B 层',
                     expiry_date=date.today() + timedelta(days=200),
                     low_threshold=5, status=ReagentStatus.NORMAL)
    db.session.add_all([normal, expired, scarce])
    db.session.commit()

    return {'doors': doors, 'admin': admin, 'teacher': teacher,
            'student': student, 'student2': student2,
            'normal': normal, 'expired': expired, 'scarce': scarce}


def login(client, username, password):
    return client.post('/login', data={'username': username, 'password': password})


# ==================== 事件接入：基础判定 ====================

def test_record_allowed(app, seed):
    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)

    assert ok is True
    assert record.result == RecordResult.ALLOWED
    assert record.user_id == seed['student'].id
    assert record.door_id == seed['doors'][0].id
    assert record.card_uid == '3ADC1756'
    assert record.deny_reason is None
    assert AccessRecord.query.count() == 1


def test_record_normalizes_lowercase_uid(app, seed):
    record, ok = record_service.record_event('3adc1756', door_id=seed['doors'][0].id)
    assert ok is True
    assert record.card_uid == '3ADC1756'


def test_record_unknown_card(app, seed):
    record, ok = record_service.record_event('FFFFFFFF', door_id=seed['doors'][0].id)

    assert ok is False
    assert record.user_id is None
    assert record.deny_reason == '卡未绑定用户'
    assert AccessRecord.query.count() == 1      # 拒绝也要留痕


def test_record_lost_card(app, seed):
    card = Card.query.filter_by(uid='3ADC1756').one()
    card.status = CardStatus.LOST
    db.session.commit()

    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)
    assert ok is False
    assert record.deny_reason == '卡片已挂失'


def test_record_disabled_user(app, seed):
    seed['student'].status = UserStatus.DISABLED
    db.session.commit()

    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)
    assert ok is False
    assert record.deny_reason == '账号已停用'


def test_record_invalid_uid_format(app, seed):
    with pytest.raises(ServiceError):
        record_service.record_event('XYZ', door_id=seed['doors'][0].id)
    assert AccessRecord.query.count() == 0


def test_record_invalid_source(app, seed):
    with pytest.raises(ServiceError):
        record_service.record_event('3ADC1756', door_id=seed['doors'][0].id,
                                    source='unknown')
    assert AccessRecord.query.count() == 0


def test_record_bad_quantity(app, seed):
    with pytest.raises(ServiceError):
        record_service.record_event('3ADC1756', door_id=seed['doors'][0].id,
                                    quantity='abc')
    assert AccessRecord.query.count() == 0


# ==================== 授权状态 ====================

def test_record_no_permission(app, seed):
    # 学生没有 4 号门授权（4 号门只有管理员一条未生效授权）
    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][3].id)
    assert ok is False
    assert record.deny_reason == '无该柜门授权'


def test_record_expired_permission(app, seed):
    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][2].id)
    assert ok is False
    assert record.deny_reason == '授权已过期'


def test_record_pending_permission(app, seed):
    record, ok = record_service.record_event('55667788', door_id=seed['doors'][3].id)
    assert ok is False
    assert record.deny_reason == '授权尚未生效'


def test_record_disabled_permission(app, seed):
    perm = DoorPermission.query.filter_by(
        user_id=seed['student'].id, door_id=seed['doors'][0].id).one()
    perm.enabled = False
    db.session.commit()

    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)
    assert ok is False
    assert record.deny_reason == '授权已停用'


# ==================== 双人核验 ====================

def test_dual_requires_second_card(app, seed):
    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][1].id)
    assert ok is False
    assert '双人核验' in record.deny_reason


def test_dual_rejects_own_second_card(app, seed):
    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][1].id,
                                             verify_uid='11223344')
    assert ok is False
    assert '本人的另一张卡' in record.deny_reason


def test_dual_accepts_other_user_with_permission(app, seed):
    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][1].id,
                                             verify_uid='A1B2C3D4')
    assert ok is True
    assert record.verify_user_id == seed['teacher'].id


def test_dual_rejects_verifier_without_permission(app, seed):
    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][1].id,
                                             verify_uid='55667788')
    assert ok is False
    assert '核验人无该柜门授权' in record.deny_reason


def test_dual_rejects_unknown_verifier_card(app, seed):
    record, ok = record_service.record_event('3ADC1756', door_id=seed['doors'][1].id,
                                             verify_uid='FFFFFFFF')
    assert ok is False
    assert '核验人卡未绑定用户' in record.deny_reason


# ==================== 试剂绑定 ====================

def test_reagent_fills_door(app, seed):
    record, ok = record_service.record_event('3ADC1756',
                                             reagent_id=seed['normal'].id)
    assert ok is True
    assert record.door_id == seed['doors'][0].id      # 由试剂反查柜门
    assert record.reagent_id == seed['normal'].id


def test_expired_reagent_cannot_be_taken(app, seed):
    record, ok = record_service.record_event('3ADC1756',
                                             reagent_id=seed['expired'].id)
    assert ok is False
    assert '过期锁定或已停用' in record.deny_reason


def test_expired_reagent_can_be_returned(app, seed):
    record, ok = record_service.record_event('3ADC1756', reagent_id=seed['expired'].id,
                                             op_type=OpType.IN)
    assert ok is True


def test_insufficient_stock_denied(app, seed):
    record, ok = record_service.record_event('3ADC1756', reagent_id=seed['scarce'].id,
                                             quantity=10)
    assert ok is False
    assert '库存不足' in record.deny_reason


def test_record_does_not_change_stock(app, seed):
    """记录事件本身不动库存，库存由试剂管理模块负责"""
    before = seed['normal'].quantity
    record_service.record_event('3ADC1756', reagent_id=seed['normal'].id, quantity=5)
    assert db.session.get(Reagent, seed['normal'].id).quantity == before


def test_missing_door(app, seed):
    record, ok = record_service.record_event('3ADC1756')
    assert ok is False
    assert record.deny_reason == '未指定柜门'


# ==================== 列表与查询 ====================

def test_index_requires_login(client, seed):
    assert client.get('/records/').status_code == 302


def test_student_sees_only_own_records(client, seed):
    record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)
    record_service.record_event('99AABBCC', door_id=seed['doors'][0].id)

    login(client, 'student', 'student123')
    html = client.get('/records/').get_data(as_text=True)

    assert '李同学' in html
    assert '赵同学' not in html


def test_staff_sees_all_records(client, seed):
    record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)
    record_service.record_event('99AABBCC', door_id=seed['doors'][0].id)

    login(client, 'teacher', 'teacher123')
    html = client.get('/records/').get_data(as_text=True)

    assert '李同学' in html
    assert '赵同学' in html


def test_search_by_name(client, seed):
    record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)
    record_service.record_event('99AABBCC', door_id=seed['doors'][0].id)

    login(client, 'admin', 'admin123')
    html = client.get('/records/?q=李同学').get_data(as_text=True)
    assert '李同学' in html
    assert '赵同学' not in html


def _row_count(html):
    """列表中每行都有一个“溯源”按钮，用于统计实际返回的记录条数"""
    return html.count('btn btn-sm btn-outline-info"')


def test_filter_by_result(client, seed):
    record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)   # 允许
    record_service.record_event('3ADC1756', door_id=seed['doors'][2].id)   # 拒绝

    login(client, 'admin', 'admin123')

    html = client.get('/records/').get_data(as_text=True)
    assert _row_count(html) == 2

    html = client.get('/records/?result=denied').get_data(as_text=True)
    assert _row_count(html) == 1
    assert '授权已过期' in html


def test_filter_by_date(client, seed):
    old = datetime.now() - timedelta(days=10)
    record_service.record_event('3ADC1756', door_id=seed['doors'][0].id,
                                event_time=old)
    record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)

    login(client, 'admin', 'admin123')
    today = date.today().strftime('%Y-%m-%d')
    html = client.get(f'/records/?date_from={today}&date_to={today}').get_data(as_text=True)

    assert _row_count(html) == 1


def test_filter_by_door(client, seed):
    record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)
    record_service.record_event('55667788', door_id=seed['doors'][3].id)

    login(client, 'admin', 'admin123')
    html = client.get(f'/records/?door_id={seed["doors"][0].id}').get_data(as_text=True)

    assert _row_count(html) == 1


# ==================== 详情与溯源 ====================

def test_detail_shows_four_way_binding(client, seed):
    record, _ok = record_service.record_event('3ADC1756',
                                              reagent_id=seed['normal'].id,
                                              quantity=2)

    login(client, 'teacher', 'teacher123')
    html = client.get(f'/records/{record.id}').get_data(as_text=True)

    assert '李同学' in html
    assert '1 号柜门' in html
    assert '无水乙醇' in html
    assert record.event_time.strftime('%Y-%m-%d') in html
    assert '3ADC1756' in html


def test_detail_forbidden_for_other_student(client, seed):
    record, _ok = record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)

    login(client, 'student2', 'student456')
    assert client.get(f'/records/{record.id}').status_code == 403


def test_detail_404(client, seed):
    login(client, 'admin', 'admin123')
    assert client.get('/records/99999').status_code == 404


def test_detail_related_records(client, seed):
    record_service.record_event('3ADC1756', reagent_id=seed['normal'].id)
    record, _ok = record_service.record_event('3ADC1756', reagent_id=seed['normal'].id)

    login(client, 'teacher', 'teacher123')
    html = client.get(f'/records/{record.id}').get_data(as_text=True)

    assert '该试剂的最近记录' in html
    assert '查看该人员全部记录' in html


# ==================== 导出 ====================

def test_export_staff_only(client, seed):
    login(client, 'student', 'student123')
    assert client.get('/records/export').status_code == 403


def test_export_returns_xlsx(client, seed):
    record_service.record_event('3ADC1756', reagent_id=seed['normal'].id, quantity=2)

    login(client, 'admin', 'admin123')
    resp = client.get('/records/export')

    assert resp.status_code == 200
    assert 'spreadsheetml' in resp.headers['Content-Type']

    wb = load_workbook(io.BytesIO(resp.data))
    rows = list(wb.active.iter_rows(values_only=True))
    assert rows[0][0] == '时间'
    assert len(rows) == 2
    assert rows[1][1] == '李同学'
    assert rows[1][5] == '无水乙醇'


# ==================== 模拟刷卡 ====================

def test_simulate_allowed(client, seed):
    login(client, 'teacher', 'teacher123')
    resp = client.post('/records/simulate', data={
        'card_uid': '3ADC1756',
        'door_id': seed['doors'][0].id,
        'op_type': OpType.OUT,
    }, follow_redirects=True)

    html = resp.get_data(as_text=True)
    assert '刷卡成功' in html
    record = AccessRecord.query.one()
    assert record.source == RecordSource.SIM
    assert record.result == RecordResult.ALLOWED


def test_simulate_denied_creates_record(client, seed):
    login(client, 'admin', 'admin123')
    resp = client.post('/records/simulate', data={
        'card_uid': '3ADC1756',
        'door_id': seed['doors'][2].id,
    }, follow_redirects=True)

    assert '刷卡被拒绝' in resp.get_data(as_text=True)
    assert AccessRecord.query.one().deny_reason == '授权已过期'


def test_simulate_student_forbidden(client, seed):
    login(client, 'student', 'student123')
    assert client.post('/records/simulate', data={}).status_code == 403


# ==================== 设备事件接口 ====================

def test_api_event_requires_token(client, seed):
    resp = client.post('/records/api/event', json={'card_uid': '3ADC1756',
                                                   'door_no': 1})
    assert resp.status_code == 401
    assert resp.get_json()['ok'] is False


def test_api_event_rejects_wrong_token(client, seed):
    resp = client.post('/records/api/event',
                       json={'card_uid': '3ADC1756', 'door_no': 1},
                       headers={'X-Device-Token': 'wrong'})
    assert resp.status_code == 401


def test_api_event_success(client, seed):
    resp = client.post('/records/api/event',
                       json={'card_uid': '3ADC1756', 'door_no': 1,
                             'op_type': 'out'},
                       headers={'X-Device-Token': Config.DEVICE_TOKEN})

    body = resp.get_json()
    assert resp.status_code == 200
    assert body['ok'] is True
    assert body['user'] == '李同学'
    assert body['record']['door_id'] == seed['doors'][0].id
    assert AccessRecord.query.one().source == RecordSource.MQTT


def test_api_event_returns_denial(client, seed):
    resp = client.post('/records/api/event',
                       json={'card_uid': '3ADC1756', 'door_no': 3},
                       headers={'X-Device-Token': Config.DEVICE_TOKEN})

    body = resp.get_json()
    assert resp.status_code == 200
    assert body['ok'] is False
    assert body['reason'] == '授权已过期'


def test_api_event_unknown_door(client, seed):
    resp = client.post('/records/api/event',
                       json={'card_uid': '3ADC1756', 'door_no': 99},
                       headers={'X-Device-Token': Config.DEVICE_TOKEN})
    assert resp.status_code == 404


# ==================== 统计 ====================

def test_stats(app, seed):
    record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)
    record_service.record_event('FFFFFFFF', door_id=seed['doors'][0].id)
    record_service.record_event('3ADC1756', door_id=seed['doors'][2].id)

    stats = record_service.stats()
    assert stats['total'] == 3
    assert stats['allowed'] == 1
    assert stats['denied'] == 2
    assert stats['unknown'] == 1
    assert stats['today'] == 3


def test_stats_scoped_to_user(app, seed):
    """学生页面的统计口径必须与列表一致：只算本人"""
    record_service.record_event('3ADC1756', door_id=seed['doors'][0].id)
    record_service.record_event('99AABBCC', door_id=seed['doors'][0].id)

    assert record_service.stats()['total'] == 2

    own = record_service.stats(seed['student'].id)
    assert own['total'] == 1
    assert own['allowed'] == 1
