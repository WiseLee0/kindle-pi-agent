#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""天气获取 - 使用 open-meteo (免 API key)。

带内存缓存与超时回退，联网失败时返回 None(渲染端自行降级)。
直接运行本文件会打印当前天气。
"""
import json
import time
import urllib.request
import urllib.parse

import config

# WMO weather code -> (中文描述, 简单图标名)
# 图标名由 render.py 负责绘制
WMO = {
    0: ("晴", "sun"),
    1: ("晴间多云", "sun"),
    2: ("多云", "cloud"),
    3: ("阴", "cloud"),
    45: ("雾", "fog"), 48: ("雾凇", "fog"),
    51: ("小毛雨", "rain"), 53: ("毛雨", "rain"), 55: ("大毛雨", "rain"),
    56: ("冻毛雨", "rain"), 57: ("冻毛雨", "rain"),
    61: ("小雨", "rain"), 63: ("中雨", "rain"), 65: ("大雨", "rain"),
    66: ("冻雨", "rain"), 67: ("冻雨", "rain"),
    71: ("小雪", "snow"), 73: ("中雪", "snow"), 75: ("大雪", "snow"),
    77: ("雪粒", "snow"),
    80: ("阵雨", "rain"), 81: ("阵雨", "rain"), 82: ("强阵雨", "rain"),
    85: ("阵雪", "snow"), 86: ("强阵雪", "snow"),
    95: ("雷阵雨", "storm"), 96: ("雷阵雨伴冰雹", "storm"), 99: ("强雷暴", "storm"),
}

_cache = {"ts": 0, "data": None}


def _describe(code):
    return WMO.get(int(code), ("未知", "cloud"))


def fetch_weather(force=False):
    now = time.time()
    if not force and _cache["data"] and now - _cache["ts"] < config.WEATHER_CACHE_SEC:
        return _cache["data"]

    params = {
        "latitude": config.WEATHER_LAT,
        "longitude": config.WEATHER_LON,
        "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,apparent_temperature",
        "daily": "temperature_2m_max,temperature_2m_min,weather_code",
        "timezone": config.WEATHER_TZ,
        "forecast_days": 6,
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=8) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print("[weather] 获取失败:", e)
        return _cache["data"]  # 回退到旧缓存(可能为 None)

    cur = raw.get("current", {})
    daily = raw.get("daily", {})
    desc, icon = _describe(cur.get("weather_code", 3))

    days = []
    dates = daily.get("time", [])
    tmax = daily.get("temperature_2m_max", [])
    tmin = daily.get("temperature_2m_min", [])
    dcode = daily.get("weather_code", [])
    week = ["一", "二", "三", "四", "五", "六", "日"]
    for i in range(min(len(dates), 6)):
        d_desc, d_icon = _describe(dcode[i] if i < len(dcode) else 3)
        try:
            wd = time.strptime(dates[i], "%Y-%m-%d").tm_wday
            label = "今天" if i == 0 else "周" + week[wd]
        except Exception:
            label = dates[i]
        days.append({
            "label": label,
            "tmax": round(tmax[i]) if i < len(tmax) else None,
            "tmin": round(tmin[i]) if i < len(tmin) else None,
            "icon": d_icon,
            "desc": d_desc,
        })

    data = {
        "city": config.WEATHER_CITY,
        "temp": round(cur.get("temperature_2m", 0)),
        "feels": round(cur.get("apparent_temperature", cur.get("temperature_2m", 0))),
        "humidity": cur.get("relative_humidity_2m"),
        "wind": cur.get("wind_speed_10m"),
        "desc": desc,
        "icon": icon,
        "days": days,
        "fetched_at": now,
    }
    _cache["data"] = data
    _cache["ts"] = now
    return data


if __name__ == "__main__":
    print(json.dumps(fetch_weather(force=True), ensure_ascii=False, indent=2))
