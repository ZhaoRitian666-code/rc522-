# -*- coding: utf-8 -*-
"""
子系统② 试剂管理 —— 接口测试（阶段 D）

覆盖：台账增改、筛选、库存出入库、过期锁定、Excel 导入导出、RBAC

运行：
    venv\\Scripts\\python.exe -m pytest tests/ -v
"""
import io
from datetime import date, timedelta

import pytest
from openpyxl import Workbook, load_workbook

from app import create_app
from config import Config
from core.extensions import db
from subsystems.access.models import AccessRecord, OpType, RecordResult
from subsystems.identity.models import (Card, Device, Door, Role, User,
                                        UserStatus)
from subsystems.reagent.models import HazardLevel, Reagent, ReagentStatus
from subsystems.reagent.service import HEADERS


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
             for i in (1, 2, 3)]
    db.session.add_all(doors)

    def make(username, real_name, role, password):
        user = User(username=username, real_name=real_name, role=role,
                    status=UserStatus.ACTIVE)
        user.set_password(password)
        db.session.add(user)
        return user

    admin = make('admin', '管理员', Role.ADMIN, 'admin123')
    teacher = make('teacher', '王老师', Role.TEACHER, 'teacher123')
    student = make('student', '李同学', Role.STUDENT, 'student123')
    db.session.commit()

    normal = Reagent(name='无水乙醇', cas_no='64-17-5', spec='500ml', unit='瓶',
                     quantity=50, hazard_level=HazardLevel.FLAMMABLE,
                     location_door_id=doors[0].id, position='A 层',
                     expiry_date=date.today() + timedelta(days=365),
                     low_threshold=10, status=ReagentStatus.NORMAL)
    low = Reagent(name='氯化钠', cas_no='7647-14-5', spec='500g', unit='瓶',
                  quantity=2, hazard_level=HazardLevel.NORMAL,
                  expiry_date=date.today() + timedelta(days=365),
                  low_threshold=10, status=ReagentStatus.NORMAL)
    expired = Reagent(name='乙醚', cas_no='60-29-7', spec='500ml', unit='瓶',
                      quantity=8, hazard_level=HazardLevel.FLAMMABLE,
                      expiry_date=date.today() - timedelta(days=5),
                      low_threshold=5, status=ReagentStatus.NORMAL)
    db.session.add_all([normal, low, expired])
    db.session.commit()

    return {'doors': doors, 'admin': admin, 'teacher': teacher,
            'student': student, 'normal': normal, 'low': low,
            'expired': expired}


def login(client, username, password):
    return client.post('/login', data={'username': username, 'password': password})


def make_workbook(rows, headers=None):
    wb = Workbook()
    ws = wb.active
    ws.append(headers or HEADERS)
    for row in rows:
        ws.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


# ==================== 台账维护 ====================

def test_create_reagent(client, app, seed):
    login(client, 'admin', 'admin123')
    resp = client.post('/reagents/new', data={
        'name': '丙酮', 'cas_no': '67-64-1', 'spec': '500ml', 'unit': '瓶',
        'quantity': '12', 'low_threshold': '3',
        'hazard_level': HazardLevel.FLAMMABLE,
        'location_door_id': seed['doors'][1].id,
        'position': 'B 层', 'expiry_date': '2027-12-31',
        'status': ReagentStatus.NORMAL,
    }, follow_redirects=False)

    assert resp.status_code == 302
    reagent = Reagent.query.filter_by(name='丙酮').one()
    assert reagent.quantity == 12
    assert reagent.hazard_level == HazardLevel.FLAMMABLE
    assert reagent.expiry_date == date(2027, 12, 31)


def test_create_reagent_requires_name(client, app, seed):
    login(client, 'admin', 'admin123')
    resp = client.post('/reagents/new', data={
        'name': '', 'quantity': '1', 'hazard_level': HazardLevel.NORMAL,
        'status': ReagentStatus.NORMAL, 'low_threshold': '10',
    })
    assert '试剂名称不能为空' in resp.get_data(as_text=True)
    assert Reagent.query.count() == 3


def test_create_reagent_rejects_bad_quantity(client, app, seed):
    login(client, 'admin', 'admin123')
    resp = client.post('/reagents/new', data={
        'name': '丙酮', 'quantity': 'abc', 'hazard_level': HazardLevel.NORMAL,
        'status': ReagentStatus.NORMAL, 'low_threshold': '10',
    })
    assert '数量必须是数字' in resp.get_data(as_text=True)


def test_edit_reagent(client, app, seed):
    login(client, 'teacher', 'teacher123')
    reagent = seed['normal']
    resp = client.post(f'/reagents/{reagent.id}/edit', data={
        'name': '无水乙醇（AR）', 'cas_no': '64-17-5', 'spec': '500ml',
        'unit': '瓶', 'quantity': '48', 'low_threshold': '10',
        'hazard_level': HazardLevel.FLAMMABLE,
        'location_door_id': seed['doors'][0].id, 'position': 'A 层',
        'expiry_date': '2027-06-30', 'status': ReagentStatus.NORMAL,
    }, follow_redirects=False)

    assert resp.status_code == 302
    updated = db.session.get(Reagent, reagent.id)
    assert updated.name == '无水乙醇（AR）'
    assert updated.quantity == 48


# ==================== 列表与筛选 ====================

def test_list_requires_login(client, seed):
    assert client.get('/reagents/').status_code == 302


def test_student_can_view_list(client, seed):
    login(client, 'student', 'student123')
    resp = client.get('/reagents/')
    assert resp.status_code == 200
    assert '试剂台账' in resp.get_data(as_text=True)


def test_student_cannot_create_or_adjust(client, seed):
    login(client, 'student', 'student123')
    assert client.get('/reagents/new').status_code == 403
    assert client.post(f'/records/stock/{seed["normal"].id}',
                       data={'op_type': OpType.OUT, 'quantity': '1'}).status_code == 403
    assert client.get('/reagents/export').status_code == 403


def test_filter_low_stock(client, seed):
    login(client, 'student', 'student123')
    html = client.get('/reagents/?stock=low').get_data(as_text=True)
    assert '氯化钠' in html
    assert '无水乙醇' not in html


def test_filter_expired(client, seed):
    login(client, 'student', 'student123')
    html = client.get('/reagents/?expiry=expired').get_data(as_text=True)
    assert '乙醚' in html
    assert '氯化钠' not in html


def test_search_by_name(client, seed):
    login(client, 'student', 'student123')
    html = client.get('/reagents/?q=乙醇').get_data(as_text=True)
    assert '无水乙醇' in html


# ==================== 库存调整 ====================

def test_stock_in_increases_quantity(client, app, seed):
    login(client, 'teacher', 'teacher123')
    reagent = seed['normal']

    client.post(f'/records/stock/{reagent.id}',
                data={'op_type': OpType.IN, 'quantity': '5'})

    assert db.session.get(Reagent, reagent.id).quantity == 55
    record = AccessRecord.query.filter_by(reagent_id=reagent.id).one()
    assert record.op_type == OpType.IN
    assert record.quantity == 5
    assert record.result == RecordResult.ALLOWED


def test_stock_out_decreases_quantity_and_binds_operator(client, app, seed):
    login(client, 'teacher', 'teacher123')
    reagent = seed['normal']

    client.post(f'/records/stock/{reagent.id}',
                data={'op_type': OpType.OUT, 'quantity': '3'})

    assert db.session.get(Reagent, reagent.id).quantity == 47
    record = AccessRecord.query.one()
    assert record.user_id == seed['teacher'].id
    assert record.reagent_id == reagent.id
    assert record.door_id == reagent.location_door_id
    assert record.event_time is not None


def test_stock_out_insufficient_keeps_denied_record(client, app, seed):
    login(client, 'teacher', 'teacher123')
    reagent = seed['low']      # 库存 2

    resp = client.post(f'/records/stock/{reagent.id}',
                       data={'op_type': OpType.OUT, 'quantity': '10'},
                       follow_redirects=True)

    assert '库存不足' in resp.get_data(as_text=True)
    assert db.session.get(Reagent, reagent.id).quantity == 2
    record = AccessRecord.query.one()
    assert record.result == RecordResult.DENIED
    assert '库存不足' in record.deny_reason


def test_stock_out_expired_rejected(client, app, seed):
    login(client, 'teacher', 'teacher123')
    reagent = seed['expired']

    resp = client.post(f'/records/stock/{reagent.id}',
                       data={'op_type': OpType.OUT, 'quantity': '1'},
                       follow_redirects=True)

    assert '过期锁定或已停用' in resp.get_data(as_text=True)
    assert db.session.get(Reagent, reagent.id).quantity == 8


def test_stock_in_allowed_for_expired(client, app, seed):
    """过期试剂不可出库，但允许入库"""
    login(client, 'teacher', 'teacher123')
    reagent = seed['expired']

    client.post(f'/records/stock/{reagent.id}',
                data={'op_type': OpType.IN, 'quantity': '2'})
    assert db.session.get(Reagent, reagent.id).quantity == 10


def test_stock_invalid_quantity(client, app, seed):
    login(client, 'teacher', 'teacher123')
    reagent = seed['normal']

    resp = client.post(f'/records/stock/{reagent.id}',
                       data={'op_type': OpType.OUT, 'quantity': '0'},
                       follow_redirects=True)
    assert '数量必须大于 0' in resp.get_data(as_text=True)
    assert AccessRecord.query.count() == 0


# ==================== 过期锁定 ====================

def test_sync_expired_locks_reagents(client, app, seed):
    login(client, 'admin', 'admin123')
    assert db.session.get(Reagent, seed['expired'].id).status == ReagentStatus.NORMAL

    client.post('/reagents/sync-expired')

    assert db.session.get(Reagent, seed['expired'].id).status == ReagentStatus.LOCKED
    # 未过期的试剂不受影响
    assert db.session.get(Reagent, seed['normal'].id).status == ReagentStatus.NORMAL


def test_locked_reagent_cannot_be_issued(client, app, seed):
    login(client, 'teacher', 'teacher123')
    reagent = seed['normal']
    reagent.status = ReagentStatus.LOCKED
    db.session.commit()

    resp = client.post(f'/records/stock/{reagent.id}',
                       data={'op_type': OpType.OUT, 'quantity': '1'},
                       follow_redirects=True)
    assert '禁止出库' in resp.get_data(as_text=True)


# ==================== Excel 导出 ====================

def test_export_returns_xlsx(client, seed):
    login(client, 'admin', 'admin123')
    resp = client.get('/reagents/export')

    assert resp.status_code == 200
    assert 'spreadsheetml' in resp.headers['Content-Type']

    wb = load_workbook(io.BytesIO(resp.data))
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    assert list(rows[0]) == HEADERS
    assert len(rows) == 4          # 表头 + 3 种试剂


def test_export_respects_filter(client, seed):
    login(client, 'admin', 'admin123')
    resp = client.get('/reagents/export?stock=low')

    wb = load_workbook(io.BytesIO(resp.data))
    rows = list(wb.active.iter_rows(values_only=True))
    assert len(rows) == 2          # 表头 + 仅低库存的氯化钠
    assert rows[1][0] == '氯化钠'


def test_template_download(client, seed):
    login(client, 'teacher', 'teacher123')
    resp = client.get('/reagents/template')

    assert resp.status_code == 200
    wb = load_workbook(io.BytesIO(resp.data))
    rows = list(wb.active.iter_rows(values_only=True))
    assert list(rows[0]) == HEADERS
    assert len(rows) == 2          # 表头 + 1 行示例


# ==================== Excel 导入 ====================

def test_import_creates_and_updates(client, app, seed):
    login(client, 'admin', 'admin123')

    workbook = make_workbook([
        # 已存在（名称 + 规格匹配）→ 更新
        ['无水乙醇', '64-17-5', '500ml', '瓶', 30, '易燃',
         '1 号柜门', 'A 层', '2027-06-30', 10, '正常'],
        # 不存在 → 新增
        ['氢氧化钠', '1310-73-2', '500g', '瓶', 15, '腐蚀性',
         '2 号柜门', 'C 层', '', 5, '正常'],
    ])
    resp = client.post('/reagents/import',
                       data={'file': (workbook, 'reagents.xlsx')},
                       content_type='multipart/form-data',
                       follow_redirects=True)

    assert '新增 1 条' in resp.get_data(as_text=True)
    assert '更新 1 条' in resp.get_data(as_text=True)

    assert db.session.get(Reagent, seed['normal'].id).quantity == 30
    naoh = Reagent.query.filter_by(name='氢氧化钠').one()
    assert naoh.quantity == 15
    assert naoh.hazard_level == HazardLevel.CORROSIVE
    assert naoh.location_door_id == seed['doors'][1].id


def test_import_rejects_wrong_header(client, app, seed):
    login(client, 'admin', 'admin123')
    workbook = make_workbook([['x']], headers=['错误的表头'])

    resp = client.post('/reagents/import',
                       data={'file': (workbook, 'bad.xlsx')},
                       content_type='multipart/form-data',
                       follow_redirects=True)

    assert '表头与模板不一致' in resp.get_data(as_text=True)
    assert Reagent.query.count() == 3


def test_import_rejects_unknown_door(client, app, seed):
    login(client, 'admin', 'admin123')
    workbook = make_workbook([
        ['新试剂', '', '', '瓶', 1, '普通', '99 号柜门', '', '', 10, '正常'],
    ])

    resp = client.post('/reagents/import',
                       data={'file': (workbook, 'bad.xlsx')},
                       content_type='multipart/form-data',
                       follow_redirects=True)

    assert '不存在' in resp.get_data(as_text=True)
    assert Reagent.query.filter_by(name='新试剂').first() is None


def test_import_rejects_non_xlsx(client, app, seed):
    login(client, 'admin', 'admin123')
    resp = client.post('/reagents/import',
                       data={'file': (io.BytesIO(b'hello'), 'data.csv')},
                       content_type='multipart/form-data',
                       follow_redirects=True)

    assert '仅支持 .xlsx' in resp.get_data(as_text=True)


def test_import_skips_empty_rows(client, app, seed):
    login(client, 'admin', 'admin123')
    workbook = make_workbook([
        [None, None, None, None, None, None, None, None, None, None, None],
        ['甲醇', '', '', '瓶', 5, '易燃', '', '', '', 2, '正常'],
    ])

    client.post('/reagents/import',
                data={'file': (workbook, 'ok.xlsx')},
                content_type='multipart/form-data')

    assert Reagent.query.filter_by(name='甲醇').one().quantity == 5


# ==================== 模型行为 ====================

def test_reagent_is_unavailable(app, seed):
    assert seed['normal'].is_unavailable is False
    assert seed['expired'].is_unavailable is True

    seed['normal'].status = ReagentStatus.DISABLED
    assert seed['normal'].is_unavailable is True
