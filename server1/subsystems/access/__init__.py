# -*- coding: utf-8 -*-
"""子系统③ 存取记录：刷卡事件、库存变动、查询溯源、导出。"""
from .routes import record_bp

BLUEPRINTS = (record_bp,)
