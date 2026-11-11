# -*- coding: utf-8 -*-
"""
数据模型单元测试（阶段 B）

运行：
    venv\\Scripts\\python.exe -m pytest tests/ -v
"""
from datetime import datetime, date, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app import create_app
from config import Config
from extensions import db
from models import (
    AccessRecord, Card, CardStatus, Device, DeviceStatus, Door,
    DoorPermission, EnvRecord, HazardLevel, LockStatus, OpLog, OpType,
    PermType, Reagent, ReagentStatus, RecordResult, RecordSource, Role, User,
    UserStatus,
)


# ==================== 测试夹具 ====================

@pytest.fixture
def app(tmp_path):
    """每个测试用独立的临时数据库"""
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
def sample_data(app):
    """构造一套完整的业务数据"""
    device = Device(device_no='DEV-TEST', name='测试柜', status=DeviceStatus.ONLINE)
    db.session.add(device)
    db.session.flush()

    door = Door(device_id=device.id, door_no=1, label='1 号柜门')
    db.session.add(door)

    user = User(username='zhangsan', real_name='张三', student_no='1024000001',
                role=Role.STUDENT, status=UserStatus.ACTIVE)
    user.set_password('pass123')
    db.session.add(user)
    db.session.flush()

    card = Card(uid='3ADC1756', user_id=user.id, status=CardStatus.NORMAL)
    reagent = Reagent(name='无水乙醇', cas_no='64-17-5', spec='500ml',
                      unit='瓶', quantity=5, hazard_level=HazardLevel.FLAMMABLE,
                      expiry_date=date.today() + timedelta(days=3), low_threshold=10)
    db.session.add_all([card, reagent])
    db.session.commit()

    return {'device': device, 'door': door, 'user': user,
            'card': card, 'reagent': reagent}


# ==================== 建表 ====================

def test_all_tables_created(app):
    """10 张表全部创建"""
    expected = {
        'users', 'cards', 'devices', 'doors', 'door_permissions',
        'reagents', 'access_records', 'alerts', 'env_records', 'op_logs',
    }
    assert set(db.metadata.tables.keys()) == expected


# ==================== ① 用户与权限 ====================

def test_password_hash_roundtrip(app, sample_data):
    """密码必须是哈希存储，且能正确校验"""
    user = sample_data['user']
    assert user.password_hash != 'pass123'
    assert user.check_password('pass123') is True
    assert user.check_password('wrong') is False


def test_user_is_active_follows_status(app, sample_data):
    """账号禁用后 Flask-Login 的 is_active 应为 False"""
    user = sample_data['user']
    assert user.is_active is True

    user.status = UserStatus.DISABLED
    db.session.commit()
    assert user.is_active is False


def test_card_binds_to_user(app, sample_data):
    """卡 UID 与用户双向绑定"""
    card = sample_data['card']
    user = sample_data['user']

    assert card.user.id == user.id
    assert card.uid in [c.uid for c in user.cards]
    assert card.status_label == '正常'


def test_door_no_unique_per_device(app, sample_data):
    """同一设备的柜门编号不可重复"""
    device = sample_data['device']
    db.session.add(Door(device_id=device.id, door_no=1, label='重复的门'))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_permission_validity_window(app, sample_data):
    """授权有效期判定：未来生效 / 已过期 / 被禁用 都应为无效"""
    user, door = sample_data['user'], sample_data['door']
    now = datetime.now()

    # 有效期内
    perm = DoorPermission(user_id=user.id, door_id=door.id, perm_type=PermType.SINGLE,
                          valid_from=now - timedelta(days=1),
                          valid_to=now + timedelta(days=1), enabled=True)
    assert perm.is_valid_now() is True

    # 尚未生效
    perm.valid_from = now + timedelta(days=1)
    assert perm.is_valid_now() is False

    # 已过期
    perm.valid_from = now - timedelta(days=2)
    perm.valid_to = now - timedelta(days=1)
    assert perm.is_valid_now() is False

    # 被禁用
    perm.valid_to = now + timedelta(days=1)
    perm.enabled = False
    assert perm.is_valid_now() is False


def test_permission_type_labels(app, sample_data):
    """三级权限类型中文映射"""
    assert PermType.LABELS[PermType.SINGLE] == '单人授权'
    assert PermType.LABELS[PermType.DUAL] == '双人核验'
    assert PermType.LABELS[PermType.TEMP] == '临时授权'


# ==================== ② 试剂管理 ====================

def test_reagent_expiry_state(app, sample_data):
    """有效期状态：临期 / 过期 / 正常 / 无期限"""
    reagent = sample_data['reagent']

    # 3 天后过期 → 临期（阈值 7 天）
    assert reagent.expiry_state(warn_days=7) == 'expiring'

    reagent.expiry_date = date.today() - timedelta(days=1)
    assert reagent.expiry_state(warn_days=7) == 'expired'

    reagent.expiry_date = date.today() + timedelta(days=30)
    assert reagent.expiry_state(warn_days=7) == 'normal'

    reagent.expiry_date = None
    assert reagent.expiry_state(warn_days=7) == 'none'
    assert reagent.days_to_expiry is None


def test_reagent_low_stock(app, sample_data):
    """库存低于阈值判定"""
    reagent = sample_data['reagent']
    assert reagent.quantity == 5 and reagent.low_threshold == 10
    assert reagent.is_low_stock is True

    reagent.quantity = 50
    assert reagent.is_low_stock is False


# ==================== ③ 存取记录（四方绑定）====================

def test_access_record_four_way_binding(app, sample_data):
    """一条存取记录同时绑定 人—柜—试剂—时间"""
    user, door = sample_data['user'], sample_data['door']
    reagent = sample_data['reagent']
    event_time = datetime(2026, 11, 5, 14, 30, 0)

    record = AccessRecord(user_id=user.id, door_id=door.id, reagent_id=reagent.id,
                          op_type=OpType.OUT, quantity=2,
                          result=RecordResult.ALLOWED, event_time=event_time,
                          source=RecordSource.SIM)
    db.session.add(record)
    db.session.commit()

    saved = db.session.get(AccessRecord, record.id)
    assert saved.user.real_name == '张三'
    assert saved.door.door_no == 1
    assert saved.reagent.name == '无水乙醇'
    assert saved.event_time == event_time
    assert saved.op_type_label == '取用'
    assert saved.result_label == '允许'


def test_access_record_denied_with_reason(app, sample_data):
    """被拒绝的记录应保留拒绝原因"""
    user, door = sample_data['user'], sample_data['door']
    record = AccessRecord(user_id=user.id, door_id=door.id,
                          result=RecordResult.DENIED, deny_reason='无该柜门权限',
                          source=RecordSource.MQTT)
    db.session.add(record)
    db.session.commit()

    assert record.result_label == '拒绝'
    assert record.deny_reason == '无该柜门权限'
    assert record.source_label == '硬件上报'


def test_access_record_keeps_raw_uid_for_unbound_card(app, sample_data):
    """未绑定的卡刷卡时，原始 UID 仍须留痕（用于异常记录与后续追溯）"""
    record = AccessRecord(card_uid='AABBCCDD', user_id=None,
                          result=RecordResult.DENIED, deny_reason='未绑定的卡',
                          source=RecordSource.MQTT)
    db.session.add(record)
    db.session.commit()

    saved = db.session.get(AccessRecord, record.id)
    assert saved.card_uid == 'AABBCCDD'
    assert saved.user_id is None
    assert saved.result_label == '拒绝'


def test_user_access_records_relationship(app, sample_data):
    """用户与其存取记录的反向关系"""
    user, door = sample_data['user'], sample_data['door']
    for _ in range(3):
        db.session.add(AccessRecord(user_id=user.id, door_id=door.id,
                                    result=RecordResult.ALLOWED,
                                    source=RecordSource.SIM))
    db.session.commit()

    assert len(user.access_records) == 3


# ==================== ⑤ 系统管理 ====================

def test_env_record_and_oplog(app, sample_data):
    """环境记录与操作日志"""
    device, user = sample_data['device'], sample_data['user']

    env = EnvRecord(device_id=device.id, temperature=23.5, humidity=45.0)
    log = OpLog(operator_id=user.id, action='创建试剂', target_type='reagent',
                target_id=1, detail='新增无水乙醇', ip='192.168.1.10')
    db.session.add_all([env, log])
    db.session.commit()

    assert env.temperature == 23.5
    assert log.operator.real_name == '张三'
    assert log.action == '创建试剂'


# ==================== 序列化 ====================

def test_to_dict_serializes_datetime(app, sample_data):
    """to_dict 应把 datetime 转成字符串，可直接 JSON 序列化"""
    user = sample_data['user']
    data = user.to_dict()

    assert isinstance(data['created_at'], str)
    assert 'password_hash' not in data or isinstance(data['password_hash'], str)
    # 敏感字段可排除
    safe = user.to_dict(exclude=('password_hash',))
    assert 'password_hash' not in safe
