# -*- coding: utf-8 -*-
"""全局配置"""
import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    """基础配置"""

    # ---------- 系统信息 ----------
    APP_NAME = '实验室智能试剂存取终端 · 云端管理平台'
    APP_STAGE = 'H'             # 当前开发阶段（用于 /health 与页面展示）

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

    # ---------- MQTT（真实硬件接入，阶段 H 启用）----------
    MQTT_ENABLED = False
    MQTT_BROKER = 'broker.emqx.io'
    MQTT_PORT = 1883
    MQTT_USER = 'public'
    MQTT_PASS = 'public'
    MQTT_TOPIC_CARD = 'rfid_door/card'
    MQTT_TOPIC_CMD = 'rfid_door/cmd'

    # ---------- 设备上报鉴权（/records/api/event 的 X-Device-Token）----------
    DEVICE_TOKEN = os.environ.get('DEVICE_TOKEN', 'dev-device-token')

    # ---------- 业务规则 ----------
    EXPIRY_WARN_DAYS = 7        # 试剂临期预警天数
    DOOR_COUNT = 16             # 柜门数量（与硬件设计一致）
    DEFAULT_LOW_THRESHOLD = 10  # 试剂默认低余量阈值

    # ---------- 预警规则 ----------
    ALERT_DEDUP_HOURS = 24          # 同一对象同一类型在此窗口内只生成一条
    ABNORMAL_WINDOW_MINUTES = 10    # 连续刷卡被拒的统计窗口
    ABNORMAL_THRESHOLD = 3          # 窗口内被拒次数达到该值即告警
    ENV_TEMP_MIN = 5.0              # 环境温度下限（℃）
    ENV_TEMP_MAX = 30.0             # 环境温度上限（℃）
    ENV_HUMIDITY_MIN = 20.0         # 环境湿度下限（%）
    ENV_HUMIDITY_MAX = 80.0         # 环境湿度上限（%）

    # ---------- 设备与仪表盘 ----------
    DEVICE_OFFLINE_MINUTES = 5      # 心跳超时判定（分钟）
    DASHBOARD_DAYS = 7              # 仪表盘统计天数

    # ---------- 分页 ----------
    PAGE_SIZE = 20
