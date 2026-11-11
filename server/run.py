# -*- coding: utf-8 -*-
"""
生产/演示启动脚本（waitress WSGI 服务器）

用法：
    venv\\Scripts\\python.exe run.py
"""
import socket

from waitress import serve

from app import app


def get_lan_ip():
    """获取本机局域网 IP（手机同 WiFi 访问用）"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('8.8.8.8', 80))
        return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        s.close()


if __name__ == '__main__':
    ip = get_lan_ip()
    print('=' * 54)
    print(' 实验室智能试剂存取终端 · 云端管理平台')
    print(f' 本机访问 : http://localhost:5000')
    print(f' 手机访问 : http://{ip}:5000   （需同一 WiFi）')
    print(' 按 Ctrl+C 停止服务')
    print('=' * 54)
    serve(app, host='0.0.0.0', port=5000)
