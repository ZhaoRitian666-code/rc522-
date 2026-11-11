# -*- coding: utf-8 -*-
"""Generate the refined core class diagram as SVG (hand-laid-out, orthogonal)."""
import html

W, H = 2640, 1820
FONT = 46
LH = 58
HEAD = 58
PAD = 18
BOXW = 720
X1, X2, X3 = 80, 960, 1840
CY1 = 420
Y2 = 940
STROKE = "#333333"
HEADFILL = "#DCE6F1"

parts = []
parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
parts.append(f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>')
parts.append('<defs><marker id="arrow" markerWidth="16" markerHeight="16" refX="14" refY="8" orient="auto" markerUnits="userSpaceOnUse">'
             f'<path d="M0,0 L16,8 L0,16 z" fill="{STROKE}"/></marker></defs>')
parts.append('<style>'
             'text{font-family:"Microsoft YaHei","SimHei",sans-serif;fill:#111111}'
             '.title{font-weight:700;font-size:50px}'
             '.item{font-size:46px}'
             '.lbl{font-size:40px}'
             '.mult{font-size:42px;font-style:italic}'
             '.halo{paint-order:stroke;stroke:#FFFFFF;stroke-width:12px;stroke-linejoin:round}'
             '.note{font-size:38px;fill:#333333}'
             '</style>')

geo = {}

def box(name, x, y, w, title, attrs, methods):
    h = HEAD + PAD + len(attrs) * LH + (PAD + len(methods) * LH if methods else 0) + 22
    s = []
    s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="#FFFFFF" stroke="{STROKE}" stroke-width="2.5"/>')
    s.append(f'<path d="M{x+10},{y} H{x+w-10} Q{x+w},{y} {x+w},{y+10} V{y+HEAD} H{x} V{y+10} Q{x},{y} {x+10},{y} Z" fill="{HEADFILL}" stroke="{STROKE}" stroke-width="2.5"/>')
    s.append(f'<text x="{x+w/2}" y="{y+HEAD/2}" text-anchor="middle" dominant-baseline="middle" class="title">{html.escape(title)}</text>')
    cy = y + HEAD + PAD
    for a in attrs:
        cy += LH
        s.append(f'<text x="{x+22}" y="{cy-LH*0.28}" class="item">{html.escape(a)}</text>')
    if methods:
        sep_y = cy + 12
        s.append(f'<line x1="{x}" y1="{sep_y}" x2="{x+w}" y2="{sep_y}" stroke="{STROKE}" stroke-width="2"/>')
        cy = sep_y + PAD
        for m in methods:
            cy += LH
            s.append(f'<text x="{x+22}" y="{cy-LH*0.28}" class="item">{html.escape(m)}</text>')
    geo[name] = (x, y, w, h)
    return "\n".join(s)

parts.append(box("User", X1, CY1 - 732/2, BOXW, "User 用户",
    ["- id : Integer", "- username : String", "- password_hash : String",
     "- real_name : String", "- student_no : String", "- role : String",
     "- status : String", "- created_at : DateTime"],
    ["+ set_password(raw)", "+ check_password(raw)", "+ has_role(*roles) : Boolean"]))
parts.append(box("DoorPermission", X2, CY1 - 674/2, BOXW, "DoorPermission 柜门授权",
    ["- user_id : Integer", "- door_id : Integer", "- perm_type : String",
     "- valid_from : DateTime", "- valid_to : DateTime", "- verifier_id : Integer",
     "- enabled : Boolean"],
    ["+ state : String", "+ state_label : String", "+ is_valid_now() : Boolean"]))
parts.append(box("Door", X3, CY1 - 386/2, BOXW, "Door 柜门",
    ["- device_id : Integer", "- door_no : Integer", "- label : String",
     "- lock_status : String"],
    ["+ display_name : String"]))
parts.append(box("Card", X1, Y2, BOXW, "Card RFID 卡",
    ["- uid : String", "- user_id : Integer", "- status : String",
     "- bind_time : DateTime"],
    ["+ status_label : String"]))
parts.append(box("AccessRecord", X2, Y2, BOXW, "AccessRecord 存取记录",
    ["- card_uid : String", "- user_id : Integer", "- door_id : Integer",
     "- reagent_id : Integer", "- op_type : String", "- quantity : Float",
     "- result : String", "- deny_reason : String", "- verify_user_id : Integer",
     "- event_time : DateTime", "- source : String"], []))
parts.append(box("Reagent", X3, Y2, BOXW, "Reagent 试剂",
    ["- name : String", "- spec : String", "- quantity : Float",
     "- hazard_level : String", "- location_door_id : Integer",
     "- expiry_date : Date", "- low_threshold : Float", "- status : String"],
    ["+ is_low_stock : Boolean", "+ expiry_state(warn_days) : String",
     "+ is_unavailable : Boolean", "+ location_label : String"]))

def text(x, y, s, cls="lbl", anchor="middle"):
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" class="{cls} halo">{html.escape(s)}</text>'

def hline(x1, x2, y, label, m1, m2):
    d = 1 if x2 > x1 else -1
    s = [f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{STROKE}" stroke-width="2.5" marker-end="url(#arrow)"/>']
    s.append(text((x1+x2)/2, y-22, label))
    s.append(text(x1+20*d, y+48, m1, "mult", "start" if d > 0 else "end"))
    s.append(text(x2-20*d, y+48, m2, "mult", "end" if d > 0 else "start"))
    return "\n".join(s)

def vline(x, y1, y2, label, m1, m2):
    s = [f'<line x1="{x}" y1="{y1}" x2="{x}" y2="{y2}" stroke="{STROKE}" stroke-width="2.5" marker-end="url(#arrow)"/>']
    s.append(text(x+22, (y1+y2)/2+10, label, anchor="start"))
    s.append(text(x-18, y1+38, m1, "mult", "end"))
    s.append(text(x-18, y2-18, m2, "mult", "end"))
    return "\n".join(s)

def poly(points, label, m1, m2, bridge_x=None):
    s = []
    for i in range(len(points)-1):
        x1, y1 = points[i]
        x2, y2 = points[i+1]
        last = (i == len(points)-2)
        mark = ' marker-end="url(#arrow)"' if last else ''
        if bridge_x is not None and abs(y1-y2) < 0.1 and min(x1, x2) < bridge_x < max(x1, x2):
            if x1 < x2:
                s.append(f'<line x1="{x1}" y1="{y1}" x2="{bridge_x-26}" y2="{y2}" stroke="{STROKE}" stroke-width="2.5"/>')
                s.append(f'<line x1="{bridge_x+26}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{STROKE}" stroke-width="2.5"{mark}/>')
            else:
                s.append(f'<line x1="{x1}" y1="{y1}" x2="{bridge_x+26}" y2="{y2}" stroke="{STROKE}" stroke-width="2.5"/>')
                s.append(f'<line x1="{bridge_x-26}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{STROKE}" stroke-width="2.5"{mark}/>')
        else:
            s.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{STROKE}" stroke-width="2.5"{mark}/>')
    # label on the longest horizontal segment, else right of vertical
    segs = [(points[i], points[i+1]) for i in range(len(points)-1)]
    seg = max(segs, key=lambda p: abs(p[0][0]-p[1][0]) + abs(p[0][1]-p[1][1]))
    (ax, ay), (bx, by) = seg
    if abs(ay-by) < 0.1:
        s.append(text((ax+bx)/2, ay-22, label))
    else:
        s.append(text(ax+22, (ay+by)/2+10, label, anchor="start"))
    x0, y0 = points[0]
    x1, y1 = points[-1]
    if abs(y0-y1) < 0.1:
        s.append(text(x0+20, y0+48, m1, "mult", "start"))
        s.append(text(x1-20, y1+48, m2, "mult", "end"))
    else:
        s.append(text(x0-18, y0+38 if y0 < y1 else y0-18, m1, "mult", "end"))
        s.append(text(x1-18, y1-18 if y1 > y0 else y1+38, m2, "mult", "end"))
    return "\n".join(s)

# 1. User -> Card (vertical)
parts.append(vline(440, geo["User"][1] + geo["User"][3], Y2, "绑定", "1", "*"))
# 2. User -> DoorPermission (horizontal)
parts.append(hline(geo["User"][0] + BOXW, X2, CY1, "被授权", "1", "*"))
# 3. DoorPermission -> Door (horizontal)
parts.append(hline(X2 + BOXW, X3, CY1, "授权对象", "1", "*"))
# 4. Door -> Reagent (vertical)
parts.append(vline(2200, geo["Door"][1] + geo["Door"][3], Y2, "存放", "1", "*"))
# 5. Reagent -> AccessRecord (horizontal)
parts.append(hline(X3, X2 + BOXW, geo["Reagent"][1] + geo["Reagent"][3] / 2, "涉及试剂", "1", "*"))
# 6. User -> AccessRecord (orthogonal through the row gutter)
parts.append(poly([(600, geo["User"][1] + geo["User"][3]), (600, 880), (1060, 880), (1060, Y2)], "操作人", "1", "*"))
# 7. Door -> AccessRecord (orthogonal, bridge over Door->Reagent line)
parts.append(poly([(2300, geo["Door"][1] + geo["Door"][3]), (2300, 900), (1580, 900), (1580, Y2)], "发生柜门", "1", "*", bridge_x=2200))

parts.append(text(80, 1780, '注：Alert、Device、EnvRecord、OpLog 四个支撑类及其关联见表 4。', 'note', 'start'))
parts.append('</svg>')
open('.tmp_exp1/diagrams/fig3_class.svg', 'w', encoding='utf-8').write("\n".join(parts))
print('svg written', W, H)
