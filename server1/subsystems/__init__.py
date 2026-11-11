# -*- coding: utf-8 -*-
"""
三个业务子系统：

    identity  ① 用户与权限（基础层，不依赖其他业务子系统）
    reagent   ② 试剂管理（依赖 identity 的柜门主数据）
    access    ③ 存取记录（依赖 identity 与 reagent）

依赖方向单一：identity ← reagent ← access，不存在环。
"""
