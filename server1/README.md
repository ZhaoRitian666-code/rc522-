# 实验室智能试剂存取终端

## 一、子系统划分

| 编号 | 子系统 | 职责 | 依赖 |
|---|---|---|---|
| ① | 用户与权限 identity | 登录注册、RBAC 角色、RFID 卡绑定、三级柜门授权 | 仅依赖共享内核 |
| ② | 试剂管理 reagent | 试剂台账、有效期与状态、Excel 导入导出 | ① 的柜门主数据 |
| ③ | 存取记录 access | 刷卡裁决、四方绑定、库存变动、查询溯源、导出 | ① 与 ② |

依赖方向单一，不存在环：

```
        ┌──────────────────────┐
        │ ③ 存取记录 access     │
        └──────────┬───────────┘
                   │ 读试剂、读柜门、调身份判定接口
        ┌──────────▼───────────┐
        │ ② 试剂管理 reagent   │
        └──────────┬───────────┘
                   │ 读柜门主数据
        ┌──────────▼───────────┐
        │ ① 用户与权限 identity│
        └──────────┬───────────┘
                   │
        ┌──────────▼───────────┐
        │ core（db / 基类 / 异常）│
        └──────────────────────┘
```

## 二、目录结构

```
server1/
├─ app.py                应用工厂：注册首页与三个子系统的蓝图
├─ main_routes.py        首页与健康检查（不属于任何业务子系统）
├─ config.py             全局配置（业务规则集中在此）
├─ init_db.py            建库 + 演示数据
├─ run.py                waitress 启动脚本（端口 5001）
├─ core/                 共享内核：扩展实例、模型基类、业务异常
├─ subsystems/
│  ├─ identity/          ① 用户与权限
│  │  ├─ models.py       用户 / 卡 / 设备 / 柜门 / 授权
│  │  ├─ service.py      用户管理 + 三级授权 + 刷卡判定接口
│  │  ├─ routes.py       认证、用户、权限三个蓝图
│  │  ├─ decorators.py   RBAC 装饰器
│  │  └─ templates/      auth / users / perms
│  ├─ reagent/           ② 试剂管理
│  │  ├─ models.py       试剂台账 + 危险等级 / 状态枚举
│  │  ├─ service.py      台账维护、过期锁定、Excel
│  │  ├─ routes.py       台账路由
│  │  └─ templates/      reagents
│  └─ access/            ③ 存取记录
│     ├─ models.py       存取记录 + 操作 / 结果 / 来源枚举
│     ├─ service.py      事件裁决、手工出入库、统计、导出
│     ├─ routes.py       记录、模拟刷卡、设备事件接口
│     └─ templates/      records
├─ templates/            base.html / index.html / errors
├─ static/               Bootstrap 与图标（本地，断网可用）
├─ tests/                123 条 pytest 用例
└─ venv/                 已装好依赖的虚拟环境
```

每个子系统内部固定三层：**routes（路由）→ service（业务）→ models（数据）**。

## 三、运行

```bat
cd server1
venv\Scripts\python.exe init_db.py --reset --yes
venv\Scripts\python.exe run.py
```

浏览器打开 <http://127.0.0.1:5001>。

演示账号：

| 账号 | 密码 | 角色 |
|---|---|---|
| admin | admin123 | 管理员 |
| teacher | teacher123 | 教师 |
| student | student123 | 学生 |

## 四、测试

```bat
venv\Scripts\python.exe -m pytest tests -q
```

当前结果：**123 passed**。