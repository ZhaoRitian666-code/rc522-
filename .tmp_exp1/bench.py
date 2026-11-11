# -*- coding: utf-8 -*-
"""One-off baseline benchmark for the Lab 2 report (not part of the test suite)."""
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta

SERVER = r"E:\CUBEmx\project_package\rc522\server"
sys.path.insert(0, SERVER)
os.chdir(SERVER)

from app import create_app
from config import Config
from extensions import db
from models import (AccessRecord, Card, CardStatus, Device, Door, DoorPermission,
                    HazardLevel, PermType, Reagent, RecordResult, RecordSource,
                    Role, User, UserStatus)
from services.record_service import record_event


def main():
    tmp = tempfile.mkdtemp(prefix="bench_")
    db_path = os.path.join(tmp, "bench.db")

    class BenchConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path}"

    app = create_app(BenchConfig)
    with app.app_context():
        db.create_all()
        device = Device(device_no="DEV-B", name="基准测试柜")
        db.session.add(device)
        db.session.flush()
        doors = [Door(device_id=device.id, door_no=i, label=f"{i} 号柜门") for i in range(1, 17)]
        db.session.add_all(doors)
        db.session.flush()

        def user(username, name, role):
            u = User(username=username, real_name=name, role=role, status=UserStatus.ACTIVE)
            u.set_password("bench123")
            db.session.add(u)
            return u

        admin = user("admin", "管理员", Role.ADMIN)
        teacher = user("teacher", "王老师", Role.TEACHER)
        student = user("student", "李同学", Role.STUDENT)
        db.session.flush()
        db.session.add_all([
            Card(uid="3ADC1756", user_id=student.id, status=CardStatus.NORMAL),
            Card(uid="A1B2C3D4", user_id=teacher.id, status=CardStatus.NORMAL),
            DoorPermission(user_id=student.id, door_id=doors[0].id,
                           perm_type=PermType.SINGLE, enabled=True),
            DoorPermission(user_id=teacher.id, door_id=doors[0].id,
                           perm_type=PermType.SINGLE, enabled=True),
        ])
        reagents = []
        for i in range(20):
            reagents.append(Reagent(
                name=f"试剂{i:02d}", spec="500ml", unit="瓶", quantity=50,
                hazard_level=HazardLevel.NORMAL, location_door_id=doors[0].id,
                expiry_date=date.today() + timedelta(days=365),
                low_threshold=10, status="normal"))
        db.session.add_all(reagents)
        db.session.flush()
        db.session.commit()

        # 10,000 historical records: mostly allowed, a few denied suspicious ones.
        rows = []
        now = datetime.now()
        for i in range(10000):
            denied = i >= 9950
            rows.append(AccessRecord(
                card_uid="3ADC1756" if not denied else "DEADBEEF",
                user_id=None if denied else student.id,
                door_id=doors[i % 16].id,
                reagent_id=reagents[i % 20].id,
                op_type="out", quantity=1,
                result=RecordResult.DENIED if denied else RecordResult.ALLOWED,
                deny_reason="卡未绑定用户" if denied else None,
                event_time=now - timedelta(minutes=(i % 10080) if i < 9950 else (i % 1440)),
                source=RecordSource.LEGACY))
        db.session.bulk_save_objects(rows)
        db.session.commit()
        print(f"seeded records={AccessRecord.query.count()}")

        def timed(label, fn, n):
            # warm-up
            fn()
            start = time.perf_counter()
            for _ in range(n):
                fn()
            elapsed = time.perf_counter() - start
            print(f"{label}: n={n} total={elapsed:.3f}s avg={elapsed/n*1000:.2f}ms")

        # Event recording (each call writes a record; 200 total)
        timed("record_event", lambda: record_event(
            "3ADC1756", door_id=doors[0].id, reagent_id=reagents[0].id, quantity=1), 200)

        # Alert scan: first scan creates alerts; second scan is deduped.
        from services import alert_service
        t0 = time.perf_counter()
        first = alert_service.scan()
        first_ms = (time.perf_counter() - t0) * 1000
        print(f"scan_first: {first_ms:.2f}ms counts={first}")
        timed("scan_dedup", alert_service.scan, 20)

        # List query: 20 newest records
        def list_query():
            AccessRecord.query.order_by(AccessRecord.event_time.desc()).limit(20).all()
        timed("list_20", list_query, 100)

        print(f"db={db_path} size={os.path.getsize(db_path)/1024/1024:.2f}MB")


if __name__ == "__main__":
    main()
