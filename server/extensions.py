# -*- coding: utf-8 -*-
"""Flask 扩展实例（在此集中定义，避免循环导入）"""
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager

db = SQLAlchemy()
login_manager = LoginManager()
