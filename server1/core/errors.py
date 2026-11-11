# -*- coding: utf-8 -*-
"""跨子系统统一的业务异常。

服务层只抛 ServiceError，路由层捕获后转成页面提示，
保证三个子系统的错误处理方式一致。
"""


class ServiceError(Exception):
    """业务校验失败（消息可直接展示给用户）"""
