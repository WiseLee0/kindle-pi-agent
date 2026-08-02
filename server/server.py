#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HTTP 服务：把宠物画面暴露给 Kindle 拉取。

路由:
  GET /pet.png?w=&h=&b=   渲染当前状态并返回 PNG(w/h 分辨率, b 电量百分比)
  GET /state           任务状态指纹(几十字节, Kindle 轮询它判断是否需要立即刷新)
  GET /status.json     返回结构化任务状态(调试/二次开发用)
  GET /weather.json    返回天气原始数据
  GET / , /health      健康检查 + 状态摘要

运行:  python3 server.py     (默认 0.0.0.0:8080)
"""
import json
import time
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import config
import pi_status
import weather as weather_mod
import render

# 轻量渲染缓存：避免并发/连续请求重复渲染
_cache = {}
_lock = threading.Lock()
_CACHE_TTL = 5  # 秒; 且任务状态指纹一变缓存立即失效, 保证"状态变更->立即刷新"拿到新画面


def _get_png(w, h, battery=None):
    key = (w, h, battery)
    now = time.time()
    status = pi_status.get_status()
    fp = pi_status.status_fingerprint(status)
    with _lock:
        hit = _cache.get(key)
        # 缓存命中条件: 未过期 且 任务状态指纹一致(状态一变立即重新渲染)
        if hit and now - hit[0] < _CACHE_TTL and hit[1] == fp:
            return hit[2]
    wx = weather_mod.fetch_weather()
    png = render.render_png_bytes(status, wx, w, h, battery)
    with _lock:
        _cache[key] = (now, fp, png)
    return png


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("[%s] %s" % (time.strftime("%H:%M:%S"), fmt % args))

    def _send(self, code, ctype, body):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = u.path.rstrip("/") or "/"

        try:
            if path == "/pet.png":
                w = int(q.get("w", [config.SCREEN_W])[0])
                h = int(q.get("h", [config.SCREEN_H])[0])
                w = max(400, min(w, 3000))
                h = max(400, min(h, 3000))
                battery = None
                if "b" in q:
                    try:
                        battery = max(0, min(100, int(float(q["b"][0]))))
                    except (ValueError, TypeError):
                        battery = None
                png = _get_png(w, h, battery)
                self._send(200, "image/png", png)
            elif path == "/state":
                self._send(200, "text/plain; charset=utf-8",
                           pi_status.status_fingerprint())
            elif path == "/status.json":
                self._send(200, "application/json; charset=utf-8",
                           json.dumps(pi_status.get_status(), ensure_ascii=False, indent=2))
            elif path == "/weather.json":
                self._send(200, "application/json; charset=utf-8",
                           json.dumps(weather_mod.fetch_weather(), ensure_ascii=False, indent=2))
            elif path in ("/", "/health"):
                st = pi_status.get_status()
                c = st["counts"]
                body = ("PI 电子宠物服务运行中\n"
                        "进行中 %d · 今日完成 %d · 取消 %d\n\n"
                        "  /pet.png?w=1236&h=1648&b=78  宠物画面(b=电量)\n"
                        "  /state                  状态指纹(变化=需刷新)\n"
                        "  /status.json            任务状态\n"
                        "  /weather.json           天气\n"
                        % (c["running"], c["done_today"], c["failed_today"]))
                self._send(200, "text/plain; charset=utf-8", body)
            else:
                self._send(404, "text/plain; charset=utf-8", "not found")
        except Exception as e:
            import traceback
            traceback.print_exc()
            self._send(500, "text/plain; charset=utf-8", "error: %s" % e)


def main():
    srv = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    print("=" * 52)
    print(" PI 电子宠物服务已启动")
    print(" 本机地址:  http://127.0.0.1:%d" % config.PORT)
    import socket
    try:
        ip = socket.gethostbyname(socket.gethostname())
        print(" 局域网:    http://%s:%d   <- Kindle 用这个" % (ip, config.PORT))
    except Exception:
        pass
    print(" 预览画面:  http://127.0.0.1:%d/pet.png" % config.PORT)
    print(" 按 Ctrl+C 停止")
    print("=" * 52)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
        srv.shutdown()


if __name__ == "__main__":
    main()
