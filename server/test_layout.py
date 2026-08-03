#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""布局回归检查: 用极端数据(超长天气描述/超长任务名)渲染，输出顶部区域裁图。

用法: python3 test_layout.py [out_prefix]
"""
import sys
import time

import render
import config

LONG_DESCS = ["晴", "雷阵雨伴冰雹", "强雷暴", "晴间多云"]


def mock_weather(desc="雷阵雨伴冰雹", icon="storm"):
    week = ["周一", "周二", "周三", "周四", "周五", "周六"]
    days = [{"label": "今天" if i == 0 else week[i], "tmax": 38, "tmin": 26,
             "icon": "storm" if i % 2 else "cloud", "desc": desc}
            for i in range(6)]
    return {"city": "北京", "temp": 30, "feels": 33, "humidity": 60, "wind": 3,
            "desc": desc, "icon": icon, "days": days, "fetched_at": time.time()}


def mock_status():
    now = time.time()
    running = [{"title": "kindle点击启动电子宠物后回到主页，页面不刷新", "project": "kindle-pet",
                "kind": "session", "ts": now, "age_sec": 0},
               {"title": "这个是用户的日志 (/Users/minimax/Library/Logs/pi/agent.log)",
                "project": "pi", "kind": "session", "ts": now, "age_sec": 9},
               {"title": "审查这次commit: 3275666c24abcdef", "project": "pi",
                "kind": "session", "ts": now, "age_sec": 41}]
    done = [{"title": "single", "project": "hilo-agent-opencode-adapter",
             "kind": "subagent", "ts": now - 86400, "age_sec": 86400},
            {"title": "reviewer", "project": "", "kind": "subagent",
             "ts": now - 86400, "age_sec": 86400}]
    failed = [{"title": "parallel", "project": "hilo-agent-opencode-adapter",
               "kind": "subagent", "ts": now - 3600, "age_sec": 3600}]
    return {"running": running, "done": done, "failed": failed,
            "counts": {"running": 3, "done_today": 2, "failed_today": 1}}


if __name__ == "__main__":
    prefix = sys.argv[1] if len(sys.argv) > 1 else "layout"
    # 直接以横屏尺寸渲染(不旋转)，便于肉眼检查顶部天气区
    W = max(config.SCREEN_W, config.SCREEN_H)
    H = min(config.SCREEN_W, config.SCREEN_H)
    for i, desc in enumerate(LONG_DESCS):
        img = render.render(mock_status(), mock_weather(desc), W, H, 99)
        top = img.crop((0, 0, W, int(H * 0.36)))
        out = "%s_%d.png" % (prefix, i)
        top.save(out)
        print("saved", out, desc)
