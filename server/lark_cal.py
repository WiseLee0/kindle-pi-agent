#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""飞书日历: 通过 lark-cli 拉取"最近的日程"。

依赖: 已安装 lark-cli 并完成用户授权
  lark-cli auth login --scope "calendar:calendar:readonly"

对外只暴露 fetch_events(): 返回 [{"start": ts, "end": ts, "title": str,
"all_day": bool, "ongoing": bool}, ...]，取不到时返回 None(渲染端降级)。
带内存缓存 + 子进程超时，绝不阻塞渲染太久。
"""
import json
import os
import subprocess
import time

import config

_cache = {"ts": 0, "data": None}


def _run(args, timeout):
    try:
        p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=timeout)
    except Exception as e:
        print("[lark_cal] 调用失败:", e)
        return None
    out = p.stdout.decode("utf-8", "ignore").strip()
    if not out:
        print("[lark_cal] 空输出:", p.stderr.decode("utf-8", "ignore")[:200])
        return None
    try:
        return json.loads(out)
    except Exception:
        # 有些版本会带前后缀日志，尝试截取第一个 JSON 对象
        i, j = out.find("{"), out.rfind("}")
        if i >= 0 and j > i:
            try:
                return json.loads(out[i:j + 1])
            except Exception:
                pass
        print("[lark_cal] 无法解析输出:", out[:200])
        return None


def _walk_events(node, acc):
    """在任意嵌套结构里找出"看起来像日程"的 dict。"""
    if isinstance(node, dict):
        if ("summary" in node or "title" in node) and (
                "start_time" in node or "start" in node):
            acc.append(node)
            return
        for v in node.values():
            _walk_events(v, acc)
    elif isinstance(node, list):
        for v in node:
            _walk_events(v, acc)


def _ts(v):
    """把飞书的时间字段解析成秒级时间戳; 失败返回 None。"""
    if v is None:
        return None
    if isinstance(v, dict):
        for k in ("timestamp", "datetime", "date", "time"):
            if v.get(k):
                return _ts(v[k])
        return None
    s = str(v).strip()
    if not s:
        return None
    if s.isdigit():
        n = int(s)
        return n // 1000 if n > 10 ** 11 else n
    # ISO8601(可带时区), 如 2026-08-03T19:00:00+08:00
    try:
        from datetime import datetime
        return int(datetime.fromisoformat(s).timestamp())
    except Exception:
        pass
    # 形如 2025-08-03 或 2025-08-03T14:00:00
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return int(time.mktime(time.strptime(s[:len(time.strftime(fmt))], fmt)))
        except Exception:
            continue
    return None


def _norm(ev):
    start_raw = ev.get("start_time", ev.get("start"))
    end_raw = ev.get("end_time", ev.get("end"))
    st = _ts(start_raw)
    if st is None:
        return None
    en = _ts(end_raw) or st + 3600
    all_day = bool(isinstance(start_raw, dict) and start_raw.get("date")
                   and not start_raw.get("timestamp")
                   and not start_raw.get("datetime"))
    title = (ev.get("summary") or ev.get("title") or "").strip() or "(无主题)"
    return {"start": st, "end": en, "title": title, "all_day": all_day}


def fetch_events(force=False, limit=3):
    """返回按开始时间排序的近期日程(进行中 + 未来)，失败返回 None。"""
    now = time.time()
    if not force and _cache["data"] is not None and \
            now - _cache["ts"] < config.CAL_CACHE_SEC:
        return _cache["data"]

    data = _run([config.LARK_CLI, "calendar", "+agenda", "--as", "user"],
                config.CAL_TIMEOUT_SEC)
    if not data or data.get("ok") is False:
        if data:
            print("[lark_cal] 接口错误:",
                  json.dumps(data.get("error", {}), ensure_ascii=False)[:200])
        return _cache["data"]

    raw = []
    _walk_events(data, raw)
    evs = [e for e in (_norm(x) for x in raw) if e]
    # 只要还没结束的
    evs = [e for e in evs if e["end"] >= now - 60]
    evs.sort(key=lambda e: e["start"])
    for e in evs:
        e["ongoing"] = e["start"] <= now <= e["end"]
    evs = evs[:limit]
    _cache["ts"] = now
    _cache["data"] = evs
    return evs


def get_cached():
    """只读缓存(不发起子进程), 供渲染热路径使用。"""
    return _cache["data"]


def start_refresher():
    """后台守护线程: 定期刷新日程缓存, 不阻塞 HTTP 请求。"""
    import threading

    def loop():
        while True:
            try:
                fetch_events(force=True)
            except Exception as e:
                print("[lark_cal] 刷新异常:", e)
            time.sleep(max(60, config.CAL_CACHE_SEC))

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return t


if __name__ == "__main__":
    evs = fetch_events(force=True)
    if evs is None:
        print("获取失败(未授权或 lark-cli 不可用)")
    else:
        for e in evs:
            print(time.strftime("%m-%d %H:%M", time.localtime(e["start"])),
                  "全天" if e["all_day"] else "", e["title"])
