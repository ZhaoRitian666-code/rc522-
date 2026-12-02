# -*- coding: utf-8 -*-
"""在 server1 源程序模块文档字符串中插入 AI 辅助标记（一次性脚本）"""
import pathlib

ROOT = pathlib.Path(r'E:\CUBEmx\project_package\rc522\server1')

TAGS = {
    # 否：脚手架、配置、启动、共享内核、包声明、声明式模型、简单装饰器
    'app.py': '否',
    'config.py': '否',
    'main_routes.py': '否',
    'run.py': '否',
    'core/__init__.py': '否',
    'core/base.py': '否',
    'core/errors.py': '否',
    'core/extensions.py': '否',
    'subsystems/__init__.py': '否',
    'subsystems/identity/__init__.py': '否',
    'subsystems/identity/decorators.py': '否',
    'subsystems/identity/models.py': '否',
    'subsystems/reagent/__init__.py': '否',
    'subsystems/reagent/models.py': '否',
    'subsystems/access/__init__.py': '否',
    'subsystems/access/models.py': '否',
    # 是：业务逻辑层、路由层、演示数据脚本
    'init_db.py': '是',
    'subsystems/identity/service.py': '是',
    'subsystems/identity/routes.py': '是',
    'subsystems/reagent/service.py': '是',
    'subsystems/reagent/routes.py': '是',
    'subsystems/access/service.py': '是',
    'subsystems/access/routes.py': '是',
}

for rel, tag in TAGS.items():
    path = ROOT / rel
    with open(path, 'r', encoding='utf-8', newline='') as f:
        text = f.read()

    if 'AI 辅助：' in text:
        print('skip (already tagged):', rel)
        continue

    start = text.find('"""')
    end = text.find('"""', start + 3)
    if start == -1 or end == -1:
        raise SystemExit(f'no module docstring: {rel}')

    nl = '\r\n' if '\r\n' in text else '\n'
    before, after = text[:end], text[end:]
    if not before.endswith('\n'):
        before += nl
    before += f'AI 辅助：{tag}' + nl

    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(before + after)
    print('tagged:', rel, tag)
