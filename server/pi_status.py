#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读取 PI Agent 的任务状态。

聚合三个数据源，产出结构化任务清单：
  1. async-subagent-runs/*/status.json  -> 进行中 / 已完成 / 失败的 subagent 任务
  2. run-history.jsonl                   -> 最近完成的 subagent 记录
  3. sessions/*/*.jsonl                  -> 当前活跃的对话会话

直接运行本文件会打印一份 JSON，便于调试。
"""
import os
import json
import glob
import time
import hashlib

import config


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _pretty_project(path):
    """从 cwd 提取一个简短好读的项目名。"""
    if not path:
        return "?"
    name = os.path.basename(path.rstrip("/")) or path
    return name


def _first_user_message(session_file, max_len=48):
    """从 session jsonl 里找到第一条用户消息，作为会话标题。只读文件头部。"""
    try:
        with open(session_file, "r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i > 40:
                    break
                line = line.strip()
                if not line or '"message"' not in line:
                    continue
                d = json.loads(line)
                if d.get("type") != "message":
                    continue
                msg = d.get("message", d)
                if msg.get("role") != "user":
                    continue
                content = msg.get("content")
                text = ""
                if isinstance(content, str):
                    text = content
                elif isinstance(content, list):
                    for part in content:
                        if isinstance(part, dict) and part.get("type") == "text":
                            text = part.get("text", "")
                            break
                        if isinstance(part, str):
                            text = part
                            break
                text = " ".join(text.split())
                # 跳过扩展注入的上下文消息，不是真正的用户输入
                if text.startswith("--- pi-extension-context"):
                    continue
                if text:
                    return text[:max_len]
    except Exception:
        pass
    return ""


def collect_async_runs():
    """扫描所有 async-subagent-runs，返回 (running, done, failed) 三个列表。"""
    running, done, failed = [], [], []
    now = time.time()
    for runs_dir in config.find_async_runs_dirs():
        for status_path in glob.glob(os.path.join(runs_dir, "*", "status.json")):
            d = _read_json(status_path)
            if not d:
                continue
            state = str(d.get("state", "")).lower()
            last = d.get("lastUpdate") or d.get("lastActivityAt") or 0
            last_sec = last / 1000.0 if last else os.path.getmtime(status_path)
            age = now - last_sec
            agent = d.get("agent") or d.get("mode") or "subagent"
            proj = _pretty_project(d.get("cwd"))
            item = {
                "title": agent,
                "project": proj,
                "kind": "subagent",
                "mode": d.get("mode", "single"),
                "state": state,
                "age_sec": int(age),
                "ts": last_sec,
            }
            if state in config.FAILED_STATES:
                failed.append(item)
            elif state in config.TERMINAL_STATES:
                done.append(item)
            else:
                # 非终态 = 进行中；但太久没更新则标记为 stale(可能残留)
                item["stale"] = age > config.STALE_RUNNING_SEC
                running.append(item)
    return running, done, failed


def collect_run_history(limit=30):
    """读取 run-history.jsonl 最近若干条完成记录。"""
    done, failed = [], []
    if not os.path.exists(config.RUN_HISTORY):
        return done, failed
    try:
        with open(config.RUN_HISTORY, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except Exception:
        return done, failed
    for line in lines[-limit:]:
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        status = str(d.get("status", "")).lower()
        item = {
            "title": d.get("agent", "subagent"),
            "project": "",
            "kind": "history",
            "state": status,
            "duration_sec": int(d.get("duration", 0) / 1000),
            "ts": d.get("ts", 0),
            "age_sec": int(time.time() - d.get("ts", time.time())),
        }
        if status in ("ok", "complete", "completed", "done"):
            done.append(item)
        else:
            failed.append(item)
    return done, failed


def collect_sessions():
    """扫描 sessions，返回 (active, recent)。

    active: 最近 ACTIVE_SESSION_WINDOW_SEC 内被修改，视为进行中。
    recent: 超出活跃窗口但仍在 DONE_WINDOW_SEC 内，视为最近结束的会话。
    """
    active, recent = [], []
    now = time.time()
    self_cwd = config.EXCLUDE_SELF_CWD
    for sf in glob.glob(os.path.join(config.SESSIONS_DIR, "*", "*.jsonl")):
        try:
            mtime = os.path.getmtime(sf)
        except Exception:
            continue
        age = now - mtime
        if age > config.DONE_WINDOW_SEC:
            continue
        # 会话目录名形如 --Users-minimax-Desktop-xxx--，反推项目名
        dirname = os.path.basename(os.path.dirname(sf))
        proj = dirname.strip("-").split("-")[-1] if dirname else "?"
        title = _first_user_message(sf) or "对话中"
        is_active = age <= config.ACTIVE_SESSION_WINDOW_SEC
        item = {
            "title": title,
            "project": proj,
            "kind": "session",
            "state": "active" if is_active else "complete",
            "age_sec": int(age),
            "ts": mtime,
            "is_self": self_cwd.endswith(proj) if proj else False,
        }
        (active if is_active else recent).append(item)
    active.sort(key=lambda x: x["ts"], reverse=True)
    recent.sort(key=lambda x: x["ts"], reverse=True)
    return active, recent


def get_status():
    """汇总所有数据源，返回给渲染器 / HTTP 的结构化状态。"""
    now = time.time()
    a_running, _a_done, a_failed = collect_async_runs()
    active_sessions, recent_sessions = collect_sessions()

    # 进行中 = 活跃会话 + 未完成的 async run，统一按时间倒序
    running = active_sessions + a_running
    running.sort(key=lambda x: x.get("ts", 0), reverse=True)

    # 已完成 = 最近结束的会话(session 历史)，按时间倒序，不分项目
    done_all = list(recent_sessions)
    done_all.sort(key=lambda x: x.get("ts", 0), reverse=True)

    # 失败 = 窗口内失败的 async run
    failed_all = [d for d in a_failed if now - d.get("ts", now) <= config.DONE_WINDOW_SEC]
    failed_all.sort(key=lambda x: x.get("ts", 0), reverse=True)

    return {
        "generated_at": now,
        "counts": {
            "running": len(running),
            "done_today": len(done_all),
            "failed_today": len(failed_all),
        },
        "running": running[: config.MAX_RUNNING],
        "done": done_all[: config.MAX_DONE],
        "failed": failed_all[:3],
    }


def status_fingerprint(status=None):
    """任务状态指纹: 只在任务增减 / 状态切换时变化。

    刻意排除 age_sec / ts / generated_at 等每次都变的字段，
    这样 Kindle 端轮询指纹即可判断"有没有必要立即重画"。
    """
    if status is None:
        status = get_status()
    parts = []
    c = status.get("counts", {})
    parts.append("c|%s|%s|%s" % (c.get("running"), c.get("done_today"), c.get("failed_today")))
    for group in ("running", "done", "failed"):
        for it in status.get(group, []):
            parts.append("%s|%s|%s|%s|%s|%s" % (
                group, it.get("kind"), it.get("title"),
                it.get("project"), it.get("state"), it.get("stale", "")))
    parts.sort()
    raw = "\n".join(parts)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]


if __name__ == "__main__":
    print(json.dumps(get_status(), ensure_ascii=False, indent=2))
    print("fingerprint:", status_fingerprint())
