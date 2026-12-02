# -*- coding: utf-8 -*-
"""三子系统版高层架构图（Pillow 绘制）"""
import math
from PIL import Image, ImageDraw, ImageFont

W, H = 1800, 1150
FONT_B = r'C:\Windows\Fonts\simhei.ttf'
FONT_R = r'C:\Windows\Fonts\simsun.ttc'
f_text = ImageFont.truetype(FONT_R, 26)
f_small = ImageFont.truetype(FONT_R, 22)
f_tiny = ImageFont.truetype(FONT_R, 21)
f_tag = ImageFont.truetype(FONT_B, 24)

img = Image.new('RGB', (W, H), 'white')
d = ImageDraw.Draw(img)

BLACK = '#1a1a1a'
FILL = '#f2f5fa'
FILL2 = '#eef2f8'
EDGE = '#333333'


def draw_center(x, y, w, h, lines, font):
    if isinstance(lines, str):
        lines = lines.split('\n')
    heights = [(d.textbbox((0, 0), ln, font=font)[3] - d.textbbox((0, 0), ln, font=font)[1]) for ln in lines]
    total = sum(heights) + 10 * (len(lines) - 1)
    cy = y + (h - total) / 2
    for ln, hh in zip(lines, heights):
        bb = d.textbbox((0, 0), ln, font=font)
        d.text((x + (w - (bb[2] - bb[0])) / 2, cy - bb[1]), ln, font=font, fill=BLACK)
        cy += hh + 10


def box(x, y, w, h, lines, fill=FILL, font=f_text):
    d.rounded_rectangle([x, y, x + w, y + h], radius=8, fill=fill, outline=EDGE, width=2)
    draw_center(x, y, w, h, lines, font)


def layer(x, y, w, h, label):
    d.rounded_rectangle([x, y, x + w, y + h], radius=10, fill='#fafbfd', outline='#888888', width=2)
    tw = d.textbbox((0, 0), label, font=f_tag)[2]
    d.rectangle([x + 16, y - 18, x + 32 + tw, y + 14], fill='white', outline='#888888', width=1)
    d.text((x + 24, y - 18), label, font=f_tag, fill=BLACK)


def arrow(x1, y1, x2, y2, width=3):
    d.line([x1, y1, x2, y2], fill=EDGE, width=width)
    ang = math.atan2(y2 - y1, x2 - x1)
    L = 15
    for s in (-0.5, 0.5):
        d.line([x2, y2, x2 - L * math.cos(ang + s), y2 - L * math.sin(ang + s)], fill=EDGE, width=width)


# 用户与设备
d.text((250, 28), '学生 / 教师 / 管理员', font=f_text, fill=BLACK)
box(180, 76, 440, 86, ['Web 浏览器', 'Jinja2 + Bootstrap 5（本地资源）'])
box(1290, 76, 400, 86, ['ESP32 + RC522', '16 门读卡终端'])

# 接口层
layer(110, 240, 1580, 170, '接口层')
box(230, 288, 400, 86, ['认证与权限', 'auth / users / perms'])
box(760, 288, 260, 86, ['试剂台账', 'reagents'])
box(1200, 288, 400, 86, ['存取记录 / 设备接口', 'records'])

# 业务层
layer(110, 470, 1580, 190, '业务层')
box(230, 520, 400, 100, ['identity.service', '卡 / 授权 / 双人核验判定'], font=f_small)
box(760, 520, 260, 100, ['reagent.service', '台账 / 过期 / Excel'], font=f_small)
box(1200, 520, 400, 100, ['access.service', '事件裁决 / 出入库 / 统计'], font=f_small)

# 支撑层
box(110, 715, 520, 74, ['core 共享内核', 'db / BaseModel / ServiceError'], fill=FILL2, font=f_tiny)

# 数据层
layer(110, 855, 1580, 175, '数据层')
box(500, 895, 800, 105,
    ['SQLite 数据库（7 张表）', 'users · cards · devices · doors',
     'door_permissions · reagents · access_records'], font=f_tiny)

# 连线
d.line([400, 162, 400, 205], fill=EDGE, width=3)
d.line([400, 205, 1300, 205], fill=EDGE, width=3)
for cx, ex in ((430, 430), (890, 890), (1300, 1300)):
    arrow(cx, 205, ex, 286)
arrow(1490, 162, 1400, 286)

arrow(360, 374, 400, 518)
arrow(890, 374, 890, 518)
arrow(1400, 374, 1400, 518)

arrow(600, 620, 820, 893)
arrow(890, 620, 890, 893)
arrow(1380, 620, 1000, 893)

img.save(r'E:\CUBEmx\project_package\rc522\.tmp_exp1\fig_arch_3sub.png', dpi=(200, 200))
print('saved')
