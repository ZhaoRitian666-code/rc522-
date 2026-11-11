# -*- coding: utf-8 -*-
"""数据模型基类：统一提供 to_dict 序列化。"""
from datetime import date, datetime

from core.extensions import db


class BaseModel(db.Model):
    """抽象基类：datetime / date 自动转字符串，便于 JSON 序列化"""
    __abstract__ = True

    def to_dict(self, exclude=()):
        result = {}
        for column in self.__table__.columns:
            if column.name in exclude:
                continue
            value = getattr(self, column.name)
            if isinstance(value, datetime):
                value = value.strftime('%Y-%m-%d %H:%M:%S')
            elif isinstance(value, date):
                value = value.strftime('%Y-%m-%d')
            result[column.name] = value
        return result
