#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Kindle 电子宠物 - 全局配置

所有可调参数集中在这里。修改后重启 server 即可生效。
"""
import os
import glob
import tempfile

# ---------------------------------------------------------------------------
# PI Agent 数据源路径
# ---------------------------------------------------------------------------
PI_AGENT_DIR = os.environ.get("PI_CODING_AGENT_DIR", os.path.expanduser("~/.pi/agent"))
RUN_HISTORY = os.path.join(PI_AGENT_DIR, "run-history.jsonl")
SESSIONS_DIR = os.path.join(PI_AGENT_DIR, "sessions")


def find_async_runs_dirs():
    """在系统临时目录里定位 pi-subagents 的 async 运行目录。

    路径形如: $TMPDIR/pi-subagents-uid-<uid>/async-subagent-runs
    不同 pi 版本 / 多用户可能有多个，全部返回。
    """
    roots = set()
    candidates = [tempfile.gettempdir(), "/tmp", "/var/tmp"]
    tmp_env = os.environ.get("TMPDIR")
    if tmp_env:
        candidates.append(tmp_env)
    for base in candidates:
        if not base or not os.path.isdir(base):
            continue
        for d in glob.glob(os.path.join(base, "pi-subagents-*")):
            runs = os.path.join(d, "async-subagent-runs")
            if os.path.isdir(runs):
                roots.add(runs)
    return sorted(roots)


# ---------------------------------------------------------------------------
# 任务状态采集参数
# ---------------------------------------------------------------------------
# 活跃会话判定：session 文件在最近这么多秒内被修改，视为"进行中"
ACTIVE_SESSION_WINDOW_SEC = 5 * 60
# 一个 async run 声称 running 但超过这么久没更新，视为"卡住/残留"(stale)
STALE_RUNNING_SEC = 10 * 60
# "今日完成"统计窗口
DONE_WINDOW_SEC = 24 * 3600
# 各列表最多展示条数
MAX_RUNNING = 6
MAX_DONE = 6
# 是否把宠物项目自身的会话排除在"活跃会话"外(避免自己刷自己)
EXCLUDE_SELF_CWD = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# async run 的"终态"集合，其余视为进行中
TERMINAL_STATES = {
    "complete", "completed", "done", "finished",
    "failed", "error", "errored",
    "stopped", "aborted", "cancelled", "canceled", "timeout",
}
FAILED_STATES = {"failed", "error", "errored", "timeout", "aborted"}

# ---------------------------------------------------------------------------
# 天气 (open-meteo，免 API key)
# ---------------------------------------------------------------------------
# 默认北京；改成你的城市经纬度即可
WEATHER_LAT = float(os.environ.get("PET_LAT", "39.9042"))
WEATHER_LON = float(os.environ.get("PET_LON", "116.4074"))
WEATHER_CITY = os.environ.get("PET_CITY", "北京")
WEATHER_TZ = os.environ.get("PET_TZ", "Asia/Shanghai")
WEATHER_CACHE_SEC = 15 * 60  # 天气缓存 15 分钟

# ---------------------------------------------------------------------------
# 飞书日历 (通过 lark-cli, 需先 lark-cli auth login)
# ---------------------------------------------------------------------------
LARK_CLI = os.environ.get("PET_LARK_CLI", "lark-cli")
CAL_CACHE_SEC = int(os.environ.get("PET_CAL_CACHE", str(5 * 60)))  # 日程缓存
CAL_TIMEOUT_SEC = int(os.environ.get("PET_CAL_TIMEOUT", "20"))     # 子进程超时
CAL_MAX_ROWS = int(os.environ.get("PET_CAL_ROWS", "2"))            # 画面展示条数

# ---------------------------------------------------------------------------
# 渲染 / 屏幕
# ---------------------------------------------------------------------------
# 默认分辨率(可被请求参数 ?w=&h= 覆盖，Kindle 端会用 fbink 自动上报真实尺寸)
SCREEN_W = int(os.environ.get("PET_W", "1236"))
SCREEN_H = int(os.environ.get("PET_H", "1648"))

# 字体（macOS 自带）
FONT_ZH = "/System/Library/Fonts/STHeiti Medium.ttc"
FONT_ZH_LIGHT = "/System/Library/Fonts/STHeiti Light.ttc"
FONT_EN = "/System/Library/Fonts/SFNSRounded.ttf"  # 圆润无衬线，给时间/温度等大数字用

# ---------------------------------------------------------------------------
# 宠物形象
# ---------------------------------------------------------------------------
# 在 pets/ 目录放图片即可替换矢量宠物。命名规则(任选)：
#   happy.png / focused.png / worried.png / sleepy.png  按心情分别显示
#   或只放一张 pet.png                                   所有心情通用
# 支持透明 PNG；程序自动缩放并转为墨水屏灰度。目录为空则用内置矢量猫咪。
PETS_DIR = os.path.join(os.path.dirname(__file__), "pets")
# 照片类图片可设 True 开启抖动(仿报纸网点)；卡通/线稿类保持 False 更清晰
PET_IMAGE_DITHER = os.environ.get("PET_DITHER", "0") == "1"

# ---------------------------------------------------------------------------
# HTTP 服务
# ---------------------------------------------------------------------------
HOST = "0.0.0.0"
PORT = int(os.environ.get("PET_PORT", "8080"))
