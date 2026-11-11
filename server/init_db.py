# -*- coding: utf-8 -*-
"""
数据库初始化脚本

用法：
    python init_db.py                   # 建表 + 基础数据 + 历史数据迁移（幂等，可重复执行）
    python init_db.py --reset --yes     # 删库重建（会清空所有数据，必须带 --yes）
"""
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta

from app import create_app
from config import Config, BASE_DIR
from extensions import db
from models import (
    AccessRecord, Card, CardStatus, Device, DeviceStatus, Door, DoorPermission,
    EnvRecord, HazardLevel, LockStatus, OpType, PermType, Reagent,
    ReagentStatus, RecordResult, RecordSource, Role, User, UserStatus,
)

# 演示试剂台账（首次启动时创建，覆盖正常/低库存/临期/过期/管制等场景）
# 名称, CAS, 规格, 单位, 数量, 危险等级, 柜门号, 位置, 距今天数(有效期), 低库存阈值
DEMO_REAGENTS = [
    ('无水乙醇', '64-17-5', '500ml', '瓶', 48, HazardLevel.FLAMMABLE, 3, 'A 层 1 格', 300, 10),
    ('氯化钠', '7647-14-5', '500g', '瓶', 6, HazardLevel.NORMAL, 4, 'B 层 2 格', 500, 10),
    ('丙酮', '67-64-1', '500ml', '瓶', 2, HazardLevel.FLAMMABLE, 3, 'A 层 3 格', 200, 5),
    ('盐酸', '7647-01-0', '500ml', '瓶', 20, HazardLevel.CORROSIVE, 5, 'C 层 1 格', 5, 5),
    ('乙醚', '60-29-7', '500ml', '瓶', 4, HazardLevel.FLAMMABLE, 3, 'A 层 4 格', -10, 5),
    ('三氯甲烷', '67-66-3', '500ml', '瓶', 3, HazardLevel.CONTROLLED, 6, '管制专柜', 400, 2),
    ('氢氧化钠', '1310-73-2', '500g', '瓶', 25, HazardLevel.CORROSIVE, 5, 'C 层 2 格', 600, 10),
]

# 演示环境数据：(温度℃, 湿度%, 距今小时数)；最后一条温度超标，用于演示环境预警
DEMO_ENV = [
    (24.6, 56.0, 6),
    (25.3, 58.5, 2),
    (32.8, 63.0, 0),
]

# 初始账号（首次启动时创建，请登录后立即修改密码）
DEMO_ACCOUNTS = [
    # 用户名, 初始密码, 姓名, 角色, 学号/工号, 所属实验室
    ('admin',   'admin123',   '系统管理员', Role.ADMIN,   None,       '实验室管理中心'),
    ('teacher', 'teacher123', '王老师',     Role.TEACHER, 'T2024001', '化生学院有机合成实验室'),
    ('student', 'student123', '李同学',     Role.STUDENT, '1024000001', '化生学院有机合成实验室'),
]

# 给学生账号预绑一张卡，便于演示刷卡流程；教师卡用于演示“双人核验”
DEMO_CARD_UID = '3ADC1756'
DEMO_TEACHER_CARD_UID = 'A1B2C3D4'
DEMO_ADMIN_CARD_UID = '1A2B3C4D'
DEMO_LOST_CARD_UID = 'BAD0C0DE'     # 挂失卡，用于演示“卡片已挂失”

# 演示授权：柜门号 → 权限类型
#   学生：3 号门单人授权，5 号门双人核验（需教师卡配合）
DEMO_PERMISSIONS = [
    ('teacher', [(3, PermType.SINGLE), (4, PermType.SINGLE),
                 (5, PermType.SINGLE), (6, PermType.SINGLE)]),
    ('student', [(3, PermType.SINGLE), (5, PermType.DUAL)]),
    ('admin',   [(1, PermType.SINGLE)]),
]

# 演示历史刷卡记录（最近 7 天仪表盘曲线用）
# 距今天数, 时, 分, 卡号, 柜门号, 试剂名, 操作, 数量, 结果, 拒绝原因
DEMO_HISTORY = [
    (6, 9, 12, DEMO_CARD_UID, 3, '无水乙醇', OpType.OUT, 1, RecordResult.ALLOWED, None),
    (6, 15, 40, DEMO_TEACHER_CARD_UID, 4, '氯化钠', OpType.OUT, 1, RecordResult.ALLOWED, None),
    (5, 10, 5, DEMO_CARD_UID, 3, '丙酮', OpType.OUT, 1, RecordResult.ALLOWED, None),
    (5, 16, 22, DEMO_CARD_UID, 3, '丙酮', OpType.IN, 1, RecordResult.ALLOWED, None),
    (4, 9, 48, DEMO_TEACHER_CARD_UID, 5, '盐酸', OpType.OUT, 1, RecordResult.ALLOWED, None),
    (4, 14, 10, DEMO_CARD_UID, 5, None, None, None, RecordResult.DENIED,
     '该柜门需双人核验，请再刷一张卡'),
    (3, 11, 30, DEMO_TEACHER_CARD_UID, 3, '无水乙醇', OpType.OUT, 2, RecordResult.ALLOWED, None),
    (3, 15, 2, DEMO_CARD_UID, 3, '无水乙醇', OpType.IN, 2, RecordResult.ALLOWED, None),
    (2, 9, 20, DEMO_CARD_UID, 3, '丙酮', OpType.OUT, 1, RecordResult.ALLOWED, None),
    (2, 10, 15, DEMO_TEACHER_CARD_UID, 6, '三氯甲烷', OpType.OUT, 1, RecordResult.ALLOWED, None),
    (1, 8, 55, DEMO_CARD_UID, 3, '无水乙醇', OpType.OUT, 1, RecordResult.ALLOWED, None),
    (1, 13, 25, DEMO_TEACHER_CARD_UID, 4, '氯化钠', OpType.IN, 1, RecordResult.ALLOWED, None),
]

OLD_DB_PATH = os.path.join(BASE_DIR, 'door_records.db')

# 输出被重定向（管道/文件）时强制 UTF-8；直接在控制台运行时保留系统编码，避免乱码
if hasattr(sys.stdout, 'reconfigure') and not sys.stdout.isatty():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')


# ==================== 建表 ====================

def create_tables():
    db.create_all()
    print(f'[1/7] 数据表就绪，共 {len(db.metadata.tables)} 张表：')
    for name in sorted(db.metadata.tables):
        print(f'      - {name}')


# ==================== 基础数据 ====================

def seed_base_data():
    """默认终端设备 + 16 扇柜门"""
    print('[2/7] 基础数据：')

    device = Device.query.filter_by(device_no='RGC-001').first()
    if device:
        print(f'       = 设备已存在：{device.device_no}')
    else:
        device = Device(
            device_no='RGC-001',
            name='一号智能试剂柜',
            location='化生学院有机合成实验室',
            status=DeviceStatus.OFFLINE,
        )
        db.session.add(device)
        db.session.flush()
        print(f'       + 创建设备：{device.device_no} {device.name}')

    created = 0
    for no in range(1, Config.DOOR_COUNT + 1):
        if not Door.query.filter_by(device_id=device.id, door_no=no).first():
            db.session.add(Door(device_id=device.id, door_no=no,
                                label=f'{no} 号柜门', lock_status=LockStatus.LOCKED))
            created += 1

    db.session.commit()
    print(f'       + 柜门：新建 {created} 扇，当前共 {Door.query.count()} 扇')

    # 初始心跳：便于首次打开仪表盘时设备显示在线（超过 5 分钟不刷新会自动转为离线）
    if device.last_heartbeat is None:
        device.last_heartbeat = datetime.now()
        device.status = DeviceStatus.ONLINE
        db.session.commit()
        print('       + 设备心跳：已写入初始心跳（5 分钟内显示在线）')

    # 演示环境数据（子系统④ 环境预警取最近一条判断）
    if EnvRecord.query.count() == 0:
        now = datetime.now()
        for temp, humi, hours in DEMO_ENV:
            db.session.add(EnvRecord(device_id=device.id, temperature=temp,
                                     humidity=humi,
                                     record_time=now - timedelta(hours=hours)))
        db.session.commit()
        print(f'       + 环境数据：{len(DEMO_ENV)} 条（最近一条温度超标，用于演示环境预警）')


# ==================== 初始账号 ====================

def seed_accounts():
    """创建管理员 / 教师 / 学生演示账号，并预绑一张演示卡"""
    print('[3/7] 初始账号：')

    created = 0
    for username, password, real_name, role, student_no, lab in DEMO_ACCOUNTS:
        if User.query.filter_by(username=username).first():
            print(f'       = 账号已存在：{username}')
            continue
        user = User(username=username, real_name=real_name, role=role,
                    student_no=student_no, lab=lab, status=UserStatus.ACTIVE)
        user.set_password(password)
        db.session.add(user)
        created += 1
        print(f'       + 创建账号：{username} / {password}（{Role.LABELS[role]}）')

    db.session.commit()

    # 演示卡：绑定到学生账号，使历史刷卡记录能对应到人
    student = User.query.filter_by(username='student').first()
    if student and not Card.query.filter_by(uid=DEMO_CARD_UID).first():
        db.session.add(Card(uid=DEMO_CARD_UID, user_id=student.id,
                            status=CardStatus.NORMAL))
        db.session.commit()
        print(f'       + 演示卡 {DEMO_CARD_UID} → {student.real_name}')

    # 教师卡：用于演示“双人核验”
    teacher = User.query.filter_by(username='teacher').first()
    if teacher and not Card.query.filter_by(uid=DEMO_TEACHER_CARD_UID).first():
        db.session.add(Card(uid=DEMO_TEACHER_CARD_UID, user_id=teacher.id,
                            status=CardStatus.NORMAL))
        db.session.commit()
        print(f'       + 演示卡 {DEMO_TEACHER_CARD_UID} → {teacher.real_name}')

    # 管理员卡：用于演示管理员专属柜门
    admin = User.query.filter_by(username='admin').first()
    if admin and not Card.query.filter_by(uid=DEMO_ADMIN_CARD_UID).first():
        db.session.add(Card(uid=DEMO_ADMIN_CARD_UID, user_id=admin.id,
                            status=CardStatus.NORMAL))
        db.session.commit()
        print(f'       + 演示卡 {DEMO_ADMIN_CARD_UID} → {admin.real_name}')

    # 挂失卡：用于演示“卡片已挂失”拒绝场景
    if student and not Card.query.filter_by(uid=DEMO_LOST_CARD_UID).first():
        db.session.add(Card(uid=DEMO_LOST_CARD_UID, user_id=student.id,
                            status=CardStatus.LOST))
        db.session.commit()
        print(f'       + 挂失卡 {DEMO_LOST_CARD_UID} → {student.real_name}（挂失）')

    if created:
        print('       ! 首次登录请立即修改初始密码')


# ==================== 演示试剂台账 ====================

def seed_reagents():
    """灌入演示试剂，覆盖低库存 / 临期 / 过期 / 管制等场景"""
    print('[4/7] 演示试剂：')

    created = 0
    for (name, cas_no, spec, unit, quantity, hazard, door_no,
         position, days, threshold) in DEMO_REAGENTS:
        if Reagent.query.filter_by(name=name, spec=spec).first():
            continue
        door = Door.query.filter_by(door_no=door_no).first()
        db.session.add(Reagent(
            name=name,
            cas_no=cas_no,
            spec=spec,
            unit=unit,
            quantity=quantity,
            hazard_level=hazard,
            location_door_id=door.id if door else None,
            position=position,
            expiry_date=date.today() + timedelta(days=days),
            low_threshold=threshold,
            status=ReagentStatus.NORMAL,
        ))
        created += 1

    db.session.commit()
    print(f'       + 新建 {created} 种，当前共 {Reagent.query.count()} 种试剂')


# ==================== 柜门授权 ====================

def seed_permissions():
    """给学生 / 教师 / 管理员预置演示授权，覆盖单人、双人两种场景"""
    print('[5/7] 柜门授权：')

    created = 0
    for username, entries in DEMO_PERMISSIONS:
        user = User.query.filter_by(username=username).first()
        if not user:
            continue
        for door_no, perm_type in entries:
            door = Door.query.filter_by(door_no=door_no).first()
            if not door:
                continue
            exists = DoorPermission.query.filter_by(
                user_id=user.id, door_id=door.id).first()
            if exists:
                continue
            db.session.add(DoorPermission(user_id=user.id, door_id=door.id,
                                          perm_type=perm_type, enabled=True))
            created += 1

    db.session.commit()
    print(f'       + 新建 {created} 条授权，当前共 {DoorPermission.query.count()} 条')


# ==================== 演示历史记录 ====================

def seed_demo_history():
    """给最近 7 天补演示刷卡记录，让仪表盘趋势图有数据（幂等）"""
    print('[6/7] 演示历史记录：')

    start = datetime.now() - timedelta(days=6)
    rows = (db.session.query(db.func.date(AccessRecord.event_time))
            .filter(AccessRecord.event_time >= start)
            .distinct().all())
    days = {str(row[0]) for row in rows}
    if len(days) >= 5:
        print(f'       = 最近 7 天已有 {len(days)} 天记录，跳过')
        return

    cards = {card.uid: card for card in Card.query.all()}
    doors = {door.door_no: door for door in Door.query.all()}
    reagents = {reagent.name: reagent for reagent in Reagent.query.all()}

    now = datetime.now()
    created = 0
    for (days_ago, hour, minute, uid, door_no, reagent_name,
         op_type, quantity, result, reason) in DEMO_HISTORY:
        card = cards.get(uid)
        door = doors.get(door_no)
        if card is None or door is None:
            continue
        reagent = reagents.get(reagent_name) if reagent_name else None
        event_time = (datetime.combine((now - timedelta(days=days_ago)).date(),
                                       datetime.min.time())
                      + timedelta(hours=hour, minutes=minute))

        db.session.add(AccessRecord(
            card_uid=uid,
            user_id=card.user_id,
            door_id=door.id,
            reagent_id=reagent.id if reagent else None,
            op_type=op_type,
            quantity=quantity,
            result=result,
            deny_reason=reason,
            event_time=event_time,
            source=RecordSource.SIM,
        ))
        created += 1

    db.session.commit()
    print(f'       + 新增 {created} 条演示记录（覆盖最近 7 天）')


# ==================== 历史数据迁移 ====================

def migrate_legacy():
    """把旧 door_records.db 的 records 表迁入 access_records"""
    print('[7/7] 历史数据迁移：')

    if not os.path.exists(OLD_DB_PATH):
        print('       - 未找到旧数据库 door_records.db，跳过')
        return

    conn = sqlite3.connect(OLD_DB_PATH)
    try:
        rows = conn.execute(
            'SELECT id, uid, status, event_time FROM records ORDER BY id'
        ).fetchall()
    except sqlite3.OperationalError:
        print('       - 旧库中不存在 records 表，跳过')
        return
    finally:
        conn.close()

    if not rows:
        print('       - 旧库无记录，跳过')
        return

    already = AccessRecord.query.filter_by(source=RecordSource.LEGACY).count()
    if already >= len(rows):
        print(f'       = 已迁移过（{already}/{len(rows)} 条），跳过')
        return

    card_map = {c.uid: c.user_id for c in Card.query.all()}
    default_door = Door.query.order_by(Door.door_no).first()

    migrated = 0
    for _id, uid, status_text, event_time in rows[already:]:
        try:
            event_dt = datetime.strptime(event_time, '%Y-%m-%d %H:%M:%S')
        except (ValueError, TypeError):
            event_dt = datetime.now()

        ok = '成功' in (status_text or '')
        db.session.add(AccessRecord(
            card_uid=uid,
            user_id=card_map.get(uid),
            door_id=default_door.id if default_door else None,
            reagent_id=None,
            op_type=None,
            quantity=None,
            result=RecordResult.ALLOWED if ok else RecordResult.DENIED,
            deny_reason=None if ok else status_text,
            event_time=event_dt,
            source=RecordSource.LEGACY,
        ))
        migrated += 1

    db.session.commit()
    print(f'       + 迁移 {migrated} 条历史记录')
    print(f'       = 当前存取记录总数：{AccessRecord.query.count()} 条')


# ==================== 主流程 ====================

def main():
    reset = '--reset' in sys.argv
    confirmed = '--yes' in sys.argv

    if reset and not confirmed:
        print('拒绝执行：--reset 会清空所有数据，请确认后加 --yes 参数')
        print('        python init_db.py --reset --yes')
        sys.exit(1)

    app = create_app()
    with app.app_context():
        uri = app.config['SQLALCHEMY_DATABASE_URI']
        print('=' * 56)
        print(f' 数据库：{uri}')
        print('=' * 56)

        if reset:
            db.drop_all()
            print(' ！已删除全部数据表')

        create_tables()
        seed_base_data()
        seed_accounts()
        seed_reagents()
        seed_permissions()
        seed_demo_history()
        migrate_legacy()

        print('=' * 56)
        print(' 初始化完成 OK')
        print('=' * 56)


if __name__ == '__main__':
    main()
