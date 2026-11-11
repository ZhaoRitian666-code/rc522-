# -*- coding: utf-8 -*-
"""全局配置（三个子系统共用，业务规则集中在此）"""
import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    """基础配置"""

    # ---------- 系统信息 ----------
    APP_NAME = '实验室智能试剂存取终端 · 云端管理平台'
    APP_STAGE = '三子系统版'

    # ---------- 安全 ----------
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-please-change')
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'     # 缓解跨站请求伪造
    REMEMBER_COOKIE_DURATION = timedelta(days=7)    # “记住我”有效期

    # ---------- 数据库 ----------
    # SQLite 单文件，经 SQLAlchemy ORM 隔离，将来换 MySQL 只改这一行
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///' + os.path.join(BASE_DIR, 'reagent.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True}

    # ---------- 设备上报鉴权（/records/api/event 的 X-Device-Token）----------
    DEVICE_TOKEN = os.environ.get('DEVICE_TOKEN', 'dev-device-token')

    # ---------- 业务规则 ----------
    EXPIRY_WARN_DAYS = 7        # 试剂临期预警天数
    DOOR_COUNT = 16             # 柜门数量（与硬件设计一致）
    DEFAULT_LOW_THRESHOLD = 10  # 试剂默认低余量阈值

    # ---------- 分页 ----------
    PAGE_SIZE = 20
