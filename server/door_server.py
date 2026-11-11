#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RFID 门锁 · 本地数据服务（Stage 3 后半段）
====================================================
功能：
  1. 订阅 MQTT 主题 rfid_door/card（公共 broker: broker.emqx.io）
  2. 刷卡事件写入 SQLite 数据库（door_records.db）
  3. 启动本地网页服务，手机/电脑浏览器查看开锁记录

手机访问：
  1. 电脑运行：  python door_server.py
  2. 手机连同一个 WiFi
  3. 浏览器打开： http://<电脑IP>:8080   （启动时会打印 IP）

首次运行：
  pip install paho-mqtt
  （Windows 弹出防火墙提示时选“允许访问”，手机才能连进来）
"""

import json
import os
import socket
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import paho.mqtt.client as mqtt
except ImportError:
    sys.exit("缺少 paho-mqtt 库，请先运行:  pip install paho-mqtt")

# Windows 控制台显示中文 + 每行立即输出
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

# ============================ 配置区 ============================
MQTT_BROKER = "broker.emqx.io"     # 公共 broker
MQTT_PORT   = 1883
MQTT_TOPIC  = "rfid_door/card"     # 刷卡事件主题（与 ESP32 esp.ino 保持一致）
MQTT_USER   = "public"
MQTT_PASS   = "public"

DB_FILE    = "door_records.db"     # 数据库文件名（与脚本同目录）
HTTP_PORT  = 8080                  # 网页服务端口

# 卡号 → 名字 对照表（把“谁”显示成真实名字）
# 格式: "卡UID(8位十六进制)": "名字"
UID_NAMES = {
    "3ADC1756": "赵文博",
    "0A5FF255": "徐静怡",
    "92543307": "狗屎"    # 示例，改成你自己的卡和名字
    # "AABBCCDD": "李四",
}
# ================================================================


# ------------------------- 数据库 -------------------------
def init_db():
    conn = sqlite3.connect(DB_FILE)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS records (
               id         INTEGER PRIMARY KEY AUTOINCREMENT,
               uid        TEXT NOT NULL,
               status     TEXT NOT NULL,
               event_time TEXT NOT NULL
           )"""
    )
    conn.commit()
    conn.close()


def add_record(uid, status, event_time):
    conn = sqlite3.connect(DB_FILE)
    conn.execute(
        "INSERT INTO records (uid, status, event_time) VALUES (?,?,?)",
        (uid, status, event_time),
    )
    conn.commit()
    conn.close()


def fetch_records(limit=200):
    conn = sqlite3.connect(DB_FILE)
    rows = conn.execute(
        "SELECT uid, status, event_time FROM records "
        "ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return rows


# ------------------------- MQTT -------------------------
def on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
    except Exception as e:
        print("[解析失败] raw:", msg.payload, e)
        return

    uid = payload.get("uid", "?")
    result = payload.get("result", 0)
    event_time = payload.get("time", "?")
    status = "开门成功" if result else "开门失败"

    name = UID_NAMES.get(uid, uid)
    add_record(uid, status, event_time)
    print(f"[记录] {event_time}  {name} ({uid})  {status}")


def mqtt_start():
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"door_server_pc_{os.getpid()}",
    )
    client.username_pw_set(MQTT_USER, MQTT_PASS)
    client.on_message = on_message
    client.connect(MQTT_BROKER, MQTT_PORT, 60)
    client.subscribe(MQTT_TOPIC, qos=1)
    client.loop_start()   # 在后台线程里收发，不阻塞网页服务
    print(f"[MQTT] 已订阅 {MQTT_TOPIC} @ {MQTT_BROKER}")
    return client


# ------------------------- 网页 -------------------------
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="3">
<title>RFID 门锁 · 开锁记录</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: "Microsoft YaHei", system-ui, sans-serif;
         background: #0f172a; color: #e2e8f0; padding: 16px; }}
  h1 {{ font-size: 20px; margin-bottom: 4px; }}
  .sub {{ color: #94a3b8; font-size: 13px; margin-bottom: 16px; }}
  .stats {{ display: flex; gap: 12px; margin-bottom: 16px; }}
  .stat {{ background: #1e293b; border-radius: 10px; padding: 12px 16px; flex: 1; }}
  .stat b {{ display: block; font-size: 24px; color: #38bdf8; }}
  .stat span {{ font-size: 12px; color: #94a3b8; }}
  table {{ width: 100%; border-collapse: collapse; background: #1e293b;
          border-radius: 10px; overflow: hidden; }}
  th, td {{ padding: 10px 12px; text-align: left; font-size: 14px; }}
  th {{ background: #334155; color: #cbd5e1; font-weight: 600; }}
  td {{ border-top: 1px solid #334155; }}
  .ok {{ color: #4ade80; }}
  .fail {{ color: #f87171; }}
  .mono {{ font-family: Consolas, monospace; }}
</style>
</head>
<body>
  <h1>🔓 RFID 门锁 · 开锁记录</h1>
  <div class="sub">共 {count} 条记录 · 最新：{latest} · 页面每 3 秒自动刷新</div>

  <div class="stats">
    <div class="stat"><b>{count}</b><span>总记录</span></div>
    <div class="stat"><b>{people}</b><span>不同卡</span></div>
    <div class="stat"><b>{succ}</b><span>成功开门</span></div>
  </div>

  <table>
    <tr><th>时间</th><th>谁</th><th>UID</th><th>状态</th></tr>
    {rows}
  </table>
</body>
</html>
"""


def render_rows(rows):
    lines = []
    for uid, status, t in rows:
        name = UID_NAMES.get(uid, uid)
        cls = "ok" if status == "开门成功" else "fail"
        if uid in UID_NAMES:
            name_html = f"{name} <span class='mono' style='color:#64748b'>({uid})</span>"
        else:
            name_html = f"<span class='mono'>{uid}</span>"
        lines.append(
            f"<tr><td>{t}</td><td>{name_html}</td>"
            f"<td class='mono'>{uid}</td>"
            f"<td class='{cls}'>{status}</td></tr>"
        )
    return "\n".join(lines)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0] == "/api/records":
            rows = fetch_records()
            body = json.dumps(
                [{"uid": u, "status": s, "time": t} for u, s, t in rows],
                ensure_ascii=False,
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        rows = fetch_records()
        people = len({u for u, _, _ in rows})
        succ = sum(1 for _, s, _ in rows if s == "开门成功")
        latest = rows[0][2] if rows else "无"
        page = HTML_TEMPLATE.format(
            count=len(rows),
            latest=latest,
            people=people,
            succ=succ,
            rows=render_rows(rows),
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *args):
        pass   # 关掉默认的访问日志，保持终端干净


def get_lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    init_db()
    mqtt_start()

    server = ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), Handler)
    ip = get_lan_ip()
    print("=" * 46)
    print(f" 网页看板已启动")
    print(f" 本机访问  : http://localhost:{HTTP_PORT}")
    print(f" 手机访问  : http://{ip}:{HTTP_PORT}")
    print(f" 数据库文件: {os.path.abspath(DB_FILE)}")
    print("=" * 46)
    print("按 Ctrl+C 停止服务。等刷卡后，刷新网页即可看到记录。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")


if __name__ == "__main__":
    main()
