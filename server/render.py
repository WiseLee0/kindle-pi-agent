#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把任务状态 + 天气 + 时间渲染成一张精致的墨水屏 PNG。

布局(横屏):
  ┌──────────────────┬─────────────────────────┐
  │ 像素大时钟        │  天气卡片: 当前 + 5天    │
  │ 日期 / 电量       │                         │
  ├──────────────────┴──────────┬──────────────┤
  │ </> Pi Agent任务状态         │ ( 气泡台词 )  │
  │ ┌─────────────────────────┐ │      ▽       │
  │ │ 任务名           x分钟前 │ │  宠物(生成图) │
  │ └─────────────────────────┘ │              │
  └─────────────────────────────┴──────────────┘

设备若是竖屏帧缓冲(w<h)，先按横屏排版再把画面逆时针旋转 90°:
把 Kindle 顺时针横过来(原竖屏左侧朝上=顶部、右侧朝下=底部)看，画面是正的。

宠物: 优先用 pets/ 目录里的图片(gen_pets.py 生成);缺图用内置矢量猫兜底。

CLI:  python3 render.py out.png [width] [height] [battery] [orient]
      orient: landscape(默认) / portrait
"""
import os
import sys
import time
import math

from PIL import Image, ImageDraw, ImageFont

import config

# 灰度色板
INK = 0          # 主文字/线条
INK2 = 70        # 次要文字
GRAY = 120       # 图标剪影/装饰
MUTE = 150       # 注释
LINE = 190       # 卡片边框/分隔线
FILL = 246       # 卡片背景
SHADOW = 225     # 阴影/地台
WHITE = 255

SS = 2  # supersample


class Canvas:
    _FAM = {}

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = Image.new("L", (w * SS, h * SS), WHITE)
        self.d = ImageDraw.Draw(self.img)

    def font(self, size, fam="zh"):
        key = (size, fam)
        if key not in Canvas._FAM:
            path = {"zh": config.FONT_ZH, "zhl": config.FONT_ZH_LIGHT,
                    "en": config.FONT_EN}.get(fam, config.FONT_ZH)
            try:
                Canvas._FAM[key] = ImageFont.truetype(path, size * SS)
            except Exception:
                Canvas._FAM[key] = ImageFont.load_default()
        return Canvas._FAM[key]

    def ink_left(self, s, size, fam="zh", anchor=None):
        """文字真实墨迹左边缘相对于绘制原点的偏移(SS 坐标系)。

        中文字体的 textbbox 往往返回排版框(左边为 0),拿不到字形内部的
        侧边距;这里直接量栅格化位图的 bbox,才能做到真正的光学对齐。
        """
        f = self.font(size, fam)
        try:
            mask, off = f.getmask2(s, mode="L", anchor=anchor)
            bb = mask.getbbox()
            return off[0] + (bb[0] if bb else 0)
        except Exception:
            return self.d.textbbox((0, 0), s, font=f, anchor=anchor)[0]

    def text(self, xy, s, size, fill=INK, fam="zh", anchor=None, cx=None,
             ink_x=False):
        """ink_x=True: 以「墨迹左边缘」而不是字形原点对齐 x。"""
        f = self.font(size, fam)
        x, y = xy[0] * SS, xy[1] * SS
        if cx is not None:
            b = self.d.textbbox((0, 0), s, font=f)
            x = cx * SS - (b[2] - b[0]) / 2 - b[0]
        elif ink_x:
            x -= self.ink_left(s, size, fam, anchor)
        self.d.text((x, y), s, font=f, fill=fill, anchor=anchor)

    def tw(self, s, size, fam="zh"):
        b = self.d.textbbox((0, 0), s, font=self.font(size, fam))
        return (b[2] - b[0]) / SS

    def line(self, pts, fill=INK, width=1, joint=None):
        self.d.line([(p[0] * SS, p[1] * SS) for p in pts], fill=fill,
                    width=width * SS, joint=joint)

    def rect(self, box, fill=None, outline=None, width=1):
        self.d.rectangle([v * SS for v in box], fill=fill, outline=outline,
                         width=width * SS)

    def card(self, box, radius, fill=FILL, outline=LINE, width=2):
        b = [v * SS for v in box]
        self.d.rounded_rectangle(b, radius=radius * SS, fill=fill,
                                 outline=outline, width=width * SS)

    def rrect(self, box, radius, outline=INK, width=2, fill=None):
        b = [v * SS for v in box]
        self.d.rounded_rectangle(b, radius=radius * SS, outline=outline,
                                 width=width * SS, fill=fill)

    def ellipse(self, box, outline=INK, width=2, fill=None):
        self.d.ellipse([v * SS for v in box], outline=outline,
                       width=width * SS, fill=fill)

    def arc(self, box, a0, a1, fill=INK, width=2):
        self.d.arc([v * SS for v in box], a0, a1, fill=fill, width=width * SS)

    def polygon(self, pts, outline=INK, width=2, fill=None):
        self.d.polygon([(x * SS, y * SS) for x, y in pts], outline=outline,
                       width=width * SS, fill=fill)

    def paste_center(self, img, cx, cy):
        """把已按 SS 缩放好的图(L/LA/RGBA)居中粘到 (cx,cy)。"""
        x = int(cx * SS - img.width / 2)
        y = int(cy * SS - img.height / 2)
        if img.mode in ("RGBA", "LA"):
            self.img.paste(img.convert("L"), (x, y), img.getchannel("A"))
        else:
            self.img.paste(img, (x, y))

    def result(self):
        return self.img.resize((self.w, self.h), Image.LANCZOS)


# ---------------------------------------------------------------------------
# 像素点阵数字 (5x7) —— 顶部大时钟
# ---------------------------------------------------------------------------
PIX = {
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11111", "00010", "00100", "00010", "00001", "10001", "01110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    ":": ["0", "0", "1", "0", "0", "1", "0"],
}


def _pix_lead_cols(txt):
    """首个字形左侧的空列数(用于把墨迹左边缘对齐到给定 x)。"""
    for ch in txt:
        rows = PIX.get(ch)
        if not rows:
            continue
        lead = min((row.index("1") for row in rows if "1" in row),
                   default=0)
        return lead
    return 0


def draw_pixel_text(c, x, y, s, txt, fill=INK, ink_x=True):
    """左上角 (x,y) 起,以块尺寸 s 画点阵字符,返回结束 x。

    ink_x=True 时按首字形的空列做补偿,使墨迹左边缘正好落在 x 上,
    这样时钟与下方日期/电量文字能真正左对齐(否则 "1" 之类会右偏)。
    """
    gap = 0.16  # 块间留缝,做出像素颗粒感
    bx = x - (_pix_lead_cols(txt) * s if ink_x else 0)
    for ch in txt:
        rows = PIX.get(ch)
        if not rows:
            bx += 3 * s
            continue
        ncol = len(rows[0])
        for ry, row in enumerate(rows):
            for ci, bit in enumerate(row):
                if bit == "1":
                    x0, y0 = bx + ci * s, y + ry * s
                    c.rect((x0, y0, x0 + s * (1 - gap), y0 + s * (1 - gap)),
                           fill=fill)
        bx += ncol * s + s * 1.15
    return bx - s * 1.15


def draw_battery(c, x, cy, bw, bh, pct):
    """电池图标: 左上角 x,垂直中心 cy。"""
    y = cy - bh / 2
    c.rrect((x, y, x + bw, y + bh), radius=bh * 0.22, outline=INK, width=3)
    c.rect((x + bw + 1, cy - bh * 0.22, x + bw + bh * 0.24, cy + bh * 0.22),
           fill=INK)
    inset = bh * 0.2
    fw = (bw - 2 * inset) * max(0.04, min(1.0, pct / 100.0))
    c.rect((x + inset, y + inset, x + inset + fw, y + bh - inset), fill=INK)


def draw_cal_icon(c, x, cy, s, lw=None):
    """小日历图标: 左边缘 x, 垂直中心 cy, 高度约 2s。返回结束 x。

    lw 不传时按图标尺寸自适应线宽, 使它与旁边细体文字的重量感相近。
    """
    lw = lw or max(2, int(round(s * 0.13)))
    y0, y1 = cy - s, cy + s
    x1 = x + s * 1.78
    c.rrect((x, y0 + s * 0.16, x1, y1), radius=s * 0.22, outline=INK, width=lw)
    c.line([(x, y0 + s * 0.62), (x1, y0 + s * 0.62)], fill=INK, width=lw)
    c.line([(x + s * 0.5, y0), (x + s * 0.5, y0 + s * 0.34)], fill=INK, width=lw)
    c.line([(x1 - s * 0.5, y0), (x1 - s * 0.5, y0 + s * 0.34)], fill=INK,
           width=lw)
    c.rect((x + s * 0.44, y0 + s * 0.98, x + s * 0.82, y0 + s * 1.34),
           fill=INK)
    return x1


def _cal_when(ev, now=None):
    """日程时间的短标签: 今天 14:00 / 明天 09:00 / 8/5 09:00 / 全天。"""
    now = now or time.time()
    t = time.localtime(ev["start"])
    today = time.localtime(now)
    d0 = time.strftime("%Y%m%d", today)
    d1 = time.strftime("%Y%m%d", time.localtime(now + 86400))
    ds = time.strftime("%Y%m%d", t)
    if ev.get("all_day"):
        if ds == d0:
            return "今天 全天"
        if ds == d1:
            return "明天 全天"
        return "%d/%d 全天" % (t.tm_mon, t.tm_mday)
    hm = time.strftime("%H:%M", t)
    if ds == d0:
        return hm if not ev.get("ongoing") else "进行中"
    if ds == d1:
        return "明天 " + hm
    return "%d/%d %s" % (t.tm_mon, t.tm_mday, hm)


def _today_events(events, now=None):
    """只保留"今天"的日程(按开始时间当天; 跨天进行中的也算)。"""
    if not events:
        return events
    now = now or time.time()
    d0 = time.strftime("%Y%m%d", time.localtime(now))
    out = []
    for e in events:
        if time.strftime("%Y%m%d", time.localtime(e["start"])) == d0 or \
                e.get("ongoing"):
            out.append(e)
    return out


def draw_agenda(c, x, cy, maxw, events, size, rows=2):
    """今日日程(最多 rows 行): [日历图标] 时间  会议名。

    图标只画在第一行, 后续行与第一行的时间列左对齐。
    events=None 表示日程服务未接通。
    """
    # 图标按首行文字的「墨迹」上下边界做居中 + 等高, 而不是按字体行高
    probe = "19:00会"
    f = c.font(size, "zhl")
    b = c.d.textbbox((0, 0), probe, font=f, anchor="lm")
    ink_top, ink_bot = b[1] / SS, b[3] / SS      # 相对 anchor 基准(cy=0)
    ink_h = ink_bot - ink_top
    icon_s = ink_h * 0.50                        # 图标总高 ≈ 文字墨迹高
    icon_cy = cy + (ink_top + ink_bot) / 2.0     # 与文字墨迹中心对齐
    ix = draw_cal_icon(c, x, icon_cy, icon_s)
    tx = ix + size * 0.60

    if events is None:
        c.text((tx, cy), "日程未连接", size, fam="zhl", fill=MUTE, anchor="lm")
        return
    evs = _today_events(events)[:rows]
    if not evs:
        c.text((tx, cy), "今天没有会议", size, fam="zhl", fill=MUTE, anchor="lm")
        return

    whens = [_cal_when(e) for e in evs]
    tcol = max(c.tw(t, size, fam="zhl") for t in whens)
    lh = size * 1.42
    for i, e in enumerate(evs):
        ly = cy + lh * i
        c.text((tx, ly), whens[i], size, fam="zhl",
               fill=INK if e.get("ongoing") else INK2, anchor="lm")
        nx = tx + tcol + size * 0.55
        avail = x + maxw - nx
        txt = e["title"]
        orig = len(txt)
        while c.tw(txt, size) > avail and len(txt) > 2:
            txt = txt[:-1]
        if len(txt) < orig:
            txt = txt.rstrip() + "…"
        c.text((nx, ly), txt, size, fill=INK2, anchor="lm", ink_x=True)


# ---------------------------------------------------------------------------
# 图片宠物加载
# ---------------------------------------------------------------------------
MOOD_FALLBACK = {"celebrate": "happy", "busy": "focused",
                 "night": "sleepy", "morning": "happy"}


def load_pet_image(mood, target_h):
    """返回按 SS 缩放、灰度+alpha 的宠物图;没有可用图片则 None。"""
    names = [mood + ".png"]
    if mood in MOOD_FALLBACK:
        names.append(MOOD_FALLBACK[mood] + ".png")
    names.append("pet.png")
    for name in names:
        p = os.path.join(config.PETS_DIR, name)
        if os.path.isfile(p):
            try:
                im = Image.open(p).convert("RGBA")
                th = int(target_h * SS)
                ratio = th / im.height
                im = im.resize((max(1, int(im.width * ratio)), th), Image.LANCZOS)
                alpha = im.getchannel("A")
                bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
                bg.paste(im, (0, 0), im)
                L = bg.convert("L")
                if config.PET_IMAGE_DITHER:
                    L = L.convert("1").convert("L")
                L.putalpha(alpha)
                return L
            except Exception as e:
                print("[pet] 图片加载失败:", e)
                return None
    return None


# ---------------------------------------------------------------------------
# 内置矢量猫咪(兜底,带尾巴)
# ---------------------------------------------------------------------------
def draw_pet(c, cx, cy, r, mood):
    mood = MOOD_FALLBACK.get(mood, mood)
    body_top = cy + r * 0.52
    tail = [(cx + r * 0.82, body_top + r * 1.02), (cx + r * 1.4, body_top + r * 0.92),
            (cx + r * 1.66, body_top + r * 0.45), (cx + r * 1.5, body_top),
            (cx + r * 1.18, body_top - r * 0.06)]
    c.line(tail, fill=INK, width=6, joint="curve")
    c.ellipse((cx + r * 1.08, body_top - r * 0.16, cx + r * 1.3, body_top + r * 0.06), fill=INK)
    c.rrect((cx - r * 0.95, body_top, cx + r * 0.95, body_top + r * 1.32),
            radius=r * 0.62, outline=INK, width=4, fill=WHITE)
    c.ellipse((cx - r * 0.52, body_top + r * 0.92, cx - r * 0.04, body_top + r * 1.3),
              outline=INK, width=3, fill=WHITE)
    c.ellipse((cx + r * 0.04, body_top + r * 0.92, cx + r * 0.52, body_top + r * 1.3),
              outline=INK, width=3, fill=WHITE)
    c.polygon([(cx - r * 0.74, cy - r * 0.5), (cx - r * 0.96, cy - r * 1.18),
               (cx - r * 0.18, cy - r * 0.72)], outline=INK, width=4, fill=WHITE)
    c.polygon([(cx + r * 0.74, cy - r * 0.5), (cx + r * 0.96, cy - r * 1.18),
               (cx + r * 0.18, cy - r * 0.72)], outline=INK, width=4, fill=WHITE)
    c.polygon([(cx - r * 0.62, cy - r * 0.58), (cx - r * 0.74, cy - r * 0.98),
               (cx - r * 0.38, cy - r * 0.7)], fill=GRAY)
    c.polygon([(cx + r * 0.62, cy - r * 0.58), (cx + r * 0.74, cy - r * 0.98),
               (cx + r * 0.38, cy - r * 0.7)], fill=GRAY)
    c.ellipse((cx - r, cy - r, cx + r, cy + r), outline=INK, width=4, fill=WHITE)
    c.ellipse((cx - r * 0.72, cy + r * 0.12, cx - r * 0.42, cy + r * 0.32), fill=200)
    c.ellipse((cx + r * 0.42, cy + r * 0.12, cx + r * 0.72, cy + r * 0.32), fill=200)

    eye_dx, eye_y, er = r * 0.42, cy - r * 0.04, r * 0.17
    if mood == "happy":
        c.arc((cx - eye_dx - er, eye_y - er, cx - eye_dx + er, eye_y + er), 200, 340, width=4)
        c.arc((cx + eye_dx - er, eye_y - er, cx + eye_dx + er, eye_y + er), 200, 340, width=4)
        my = cy + r * 0.42
        c.arc((cx - r * 0.22, my - r * 0.2, cx, my + r * 0.14), 0, 180, width=4)
        c.arc((cx, my - r * 0.2, cx + r * 0.22, my + r * 0.14), 0, 180, width=4)
    elif mood == "focused":
        for sx in (-eye_dx, eye_dx):
            c.ellipse((cx + sx - er, eye_y - er, cx + sx + er, eye_y + er), fill=INK)
            c.ellipse((cx + sx - er * 0.1, eye_y - er * 0.6,
                       cx + sx + er * 0.5, eye_y), fill=WHITE)
        c.ellipse((cx - r * 0.1, cy + r * 0.36, cx + r * 0.1, cy + r * 0.56), outline=INK, width=4)
    elif mood == "worried":
        c.line([(cx - eye_dx - er, eye_y - er * 0.6), (cx - eye_dx + er, eye_y),
                (cx - eye_dx - er, eye_y + er * 0.6)], width=4)
        c.line([(cx + eye_dx + er, eye_y - er * 0.6), (cx + eye_dx - er, eye_y),
                (cx + eye_dx + er, eye_y + er * 0.6)], width=4)
        my = cy + r * 0.46
        c.arc((cx - r * 0.2, my, cx, my + r * 0.2), 180, 360, width=4)
        c.arc((cx, my, cx + r * 0.2, my + r * 0.2), 180, 360, width=4)
        c.polygon([(cx + r * 0.98, cy - r * 0.32), (cx + r * 1.12, cy - r * 0.02),
                   (cx + r * 0.84, cy - r * 0.02)], fill=GRAY)
    else:  # sleepy
        c.line([(cx - eye_dx - er, eye_y), (cx - eye_dx + er, eye_y)], width=4)
        c.line([(cx + eye_dx - er, eye_y), (cx + eye_dx + er, eye_y)], width=4)
        c.ellipse((cx - r * 0.06, cy + r * 0.4, cx + r * 0.06, cy + r * 0.5), fill=INK)
        c.text((cx + r * 0.95, cy - r * 1.2), "Z", int(r * 0.5), fam="en")
        c.text((cx + r * 1.25, cy - r * 1.55), "z", int(r * 0.36), fam="en")

    if mood != "sleepy":
        c.polygon([(cx - r * 0.09, cy + r * 0.22), (cx + r * 0.09, cy + r * 0.22),
                   (cx, cy + r * 0.33)], fill=INK)
    for sy in (0.16, 0.28):
        c.line([(cx - r * 0.75, cy + r * (sy - 0.02)), (cx - r * 0.35, cy + r * sy)], width=2)
        c.line([(cx + r * 0.35, cy + r * sy), (cx + r * 0.75, cy + r * (sy - 0.02))], width=2)


# ---------------------------------------------------------------------------
# 天气图标 (剪影风)
# ---------------------------------------------------------------------------
def _cloud(c, cx, cy, s, col=GRAY):
    c.ellipse((cx - s * 0.42, cy - s * 0.02, cx + s * 0.12, cy + s * 0.34), fill=col)
    c.ellipse((cx - s * 0.2, cy - s * 0.22, cx + s * 0.24, cy + s * 0.24), fill=col)
    c.ellipse((cx - s * 0.02, cy - s * 0.06, cx + s * 0.44, cy + s * 0.34), fill=col)
    c.rect((cx - s * 0.36, cy + s * 0.12, cx + s * 0.38, cy + s * 0.34), fill=col)


def draw_weather_icon(c, cx, cy, s, icon):
    """在中心 (cx,cy) 画尺寸 s 的天气图标。"""
    if icon == "sun":
        for a in range(0, 360, 30):
            rad = math.radians(a)
            c.line([(cx + math.cos(rad) * s * 0.34, cy + math.sin(rad) * s * 0.34),
                    (cx + math.cos(rad) * s * 0.5, cy + math.sin(rad) * s * 0.5)],
                   fill=GRAY, width=3)
        c.ellipse((cx - s * 0.26, cy - s * 0.26, cx + s * 0.26, cy + s * 0.26),
                  outline=GRAY, width=4, fill=WHITE)
    elif icon == "cloud":
        _cloud(c, cx, cy - s * 0.04, s)
    elif icon == "rain":
        _cloud(c, cx, cy - s * 0.12, s)
        for dx in (-0.22, 0.0, 0.22):
            x = cx + s * dx
            c.line([(x + s * 0.05, cy + s * 0.26), (x - s * 0.02, cy + s * 0.46)],
                   fill=INK, width=3)
    elif icon == "storm":
        _cloud(c, cx, cy - s * 0.12, s)
        c.polygon([(cx + s * 0.06, cy + s * 0.2), (cx - s * 0.16, cy + s * 0.44),
                   (cx - s * 0.01, cy + s * 0.44), (cx - s * 0.12, cy + s * 0.6),
                   (cx + s * 0.2, cy + s * 0.3), (cx + s * 0.03, cy + s * 0.3)], fill=INK)
    elif icon == "snow":
        _cloud(c, cx, cy - s * 0.12, s)
        for dx in (-0.22, 0.0, 0.22):
            x, y = cx + s * dx, cy + s * 0.36
            for a in (0, 60, 120):
                rad = math.radians(a)
                c.line([(x - math.cos(rad) * s * 0.08, y - math.sin(rad) * s * 0.08),
                        (x + math.cos(rad) * s * 0.08, y + math.sin(rad) * s * 0.08)],
                       fill=INK, width=2)
    else:  # fog
        _cloud(c, cx, cy - s * 0.16, s)
        for dy in (0.28, 0.42):
            c.line([(cx - s * 0.32, cy + s * dy), (cx + s * 0.34, cy + s * dy)],
                   fill=GRAY, width=3)


# ---------------------------------------------------------------------------
# 小图标 / 装饰
# ---------------------------------------------------------------------------
def draw_code_icon(c, x, cy, s):
    """</> 标题图标,s 为半高,返回结束 x。"""
    c.line([(x + s * 0.8, cy - s), (x, cy), (x + s * 0.8, cy + s)], width=4)
    c.line([(x + s * 1.25, cy + s * 1.05), (x + s * 1.95, cy - s * 1.05)], width=4)
    c.line([(x + s * 2.4, cy - s), (x + s * 3.2, cy), (x + s * 2.4, cy + s)], width=4)
    return x + s * 3.2


def draw_status_icon(c, cx, cy, kind, r):
    """任务状态图标(现为列表里唯一的状态标识,放在任务名前)。

    running   空心圆 + 时钟指针   进行中
    done      实心圆 + 白勾       已完成
    cancelled 实心圆 + 白叉       已取消(含失败/中止)
    """
    lw = max(2, int(round(r * 0.19)))
    if kind == "done":
        c.ellipse((cx - r, cy - r, cx + r, cy + r), fill=INK)
        c.line([(cx - r * 0.46, cy + r * 0.04), (cx - r * 0.12, cy + r * 0.40),
                (cx + r * 0.50, cy - r * 0.32)], fill=WHITE, width=lw,
               joint="curve")
    elif kind in ("cancelled", "failed"):
        c.ellipse((cx - r, cy - r, cx + r, cy + r), fill=INK)
        k = r * 0.44
        c.line([(cx - k, cy - k), (cx + k, cy + k)], fill=WHITE, width=lw)
        c.line([(cx - k, cy + k), (cx + k, cy - k)], fill=WHITE, width=lw)
    else:  # running
        c.ellipse((cx - r, cy - r, cx + r, cy + r), outline=INK, width=lw)
        c.line([(cx, cy - r * 0.56), (cx, cy), (cx + r * 0.46, cy + r * 0.20)],
               fill=INK, width=lw, joint="curve")


def draw_paw(c, cx, cy, s, col=GRAY):
    for a in (-38, 0, 38):
        rad = math.radians(a)
        tx, ty = cx + math.sin(rad) * s * 0.8, cy - math.cos(rad) * s * 0.8
        c.ellipse((tx - s * 0.2, ty - s * 0.26, tx + s * 0.2, ty + s * 0.26), fill=col)
    c.ellipse((cx - s * 0.42, cy - s * 0.14, cx + s * 0.42, cy + s * 0.5), fill=col)


def draw_sparkle(c, cx, cy, s, col=GRAY):
    k = s * 0.24
    c.polygon([(cx, cy - s), (cx + k, cy - k), (cx + s, cy), (cx + k, cy + k),
               (cx, cy + s), (cx - k, cy + k), (cx - s, cy), (cx - k, cy - k)],
              fill=col)


def draw_flower(c, cx, cy, s, col=GRAY):
    for a in range(0, 360, 72):
        rad = math.radians(a)
        px, py = cx + math.cos(rad) * s * 0.58, cy + math.sin(rad) * s * 0.58
        c.ellipse((px - s * 0.36, py - s * 0.36, px + s * 0.36, py + s * 0.36),
                  outline=col, width=3, fill=WHITE)
    c.ellipse((cx - s * 0.2, cy - s * 0.2, cx + s * 0.2, cy + s * 0.2), fill=col)


def draw_grass(c, cx, cy, s, col=GRAY):
    c.line([(cx - s * 0.5, cy), (cx - s * 0.75, cy - s * 0.9)], fill=col, width=3)
    c.line([(cx, cy), (cx, cy - s * 1.25)], fill=col, width=3)
    c.line([(cx + s * 0.5, cy), (cx + s * 0.78, cy - s * 0.75)], fill=col, width=3)


def draw_heart(c, cx, cy, s, col=INK):
    c.ellipse((cx - s, cy - s * 0.85, cx + s * 0.02, cy + s * 0.15), fill=col)
    c.ellipse((cx - s * 0.02, cy - s * 0.85, cx + s, cy + s * 0.15), fill=col)
    c.polygon([(cx - s * 0.92, cy - s * 0.1), (cx + s * 0.92, cy - s * 0.1),
               (cx, cy + s)], fill=col)


def draw_excite(c, cx, cy, s, col=INK):
    """宠物旁的兴奋短线 (像示意图左上的 /// )。"""
    for a in (-58, -30, -2):
        rad = math.radians(a)
        x0 = cx + math.cos(rad) * s * 0.45
        y0 = cy + math.sin(rad) * s * 0.45
        c.line([(x0, y0), (cx + math.cos(rad) * s, cy + math.sin(rad) * s)],
               fill=col, width=4)


# ---------------------------------------------------------------------------
# 心情 / 台词
# ---------------------------------------------------------------------------
def decide_mood(status):
    c = status["counts"]
    hour = time.localtime().tm_hour
    if c["failed_today"] > 0:
        return "worried"
    if c["running"] >= 3:
        return "busy"
    if c["running"] > 0:
        return "focused"
    if c["done_today"] >= 3:
        return "celebrate"
    if c["done_today"] > 0:
        return "happy"
    if hour >= 23 or hour < 5:
        return "night"
    if hour < 9:
        return "morning"
    return "sleepy"


def pet_lines(status, mood):
    c = status["counts"]
    r, d, f = c["running"], c["done_today"], c["failed_today"]
    if mood == "worried":
        return ["呜哇，有 %d 个任务被取消了…" % f, "快去看看，我陪着你！"]
    if mood == "busy":
        return ["好忙呀！%d 个任务一起跑，" % r, "我是最能干的小猫！"]
    if mood == "focused":
        if d:
            return ["太棒啦！已完成 %d 个任务，" % d,
                    "还有 %d 个进行中，加油！" % r]
        return ["嘘…%d 个任务进行中，" % r, "我在认真盯着呢！"]
    if mood == "celebrate":
        return ["哇！今天完成了 %d 个任务！" % d, "我们是最强搭档！"]
    if mood == "happy":
        return ["耶！搞定 %d 个任务～" % d, "剩下的也交给我吧！"]
    if mood == "night":
        return ["夜深了，任务先放一放，", "主人也早点休息哦～"]
    if mood == "morning":
        return ["早上好！新的一天，", "一起元气满满写代码吧！"]
    return ["现在好闲呀…", "派个任务给我，或者摸摸我？"]


def _ago(sec):
    sec = max(0, int(sec))
    if sec < 60:
        return "%d 秒前" % sec
    if sec < 3600:
        return "%d 分钟前" % (sec // 60)
    if sec < 86400:
        return "%d 小时前" % (sec // 3600)
    if sec < 30 * 86400:
        return "%d 天前" % (sec // 86400)
    return "%d 个月前" % (sec // (30 * 86400))


# 任务三态: running 进行中 / done 已完成 / cancelled 已取消(失败、中止、超时)。
# 列表里不写状态文字,只在任务名前用 draw_status_icon 画图标。


def build_rows(status, limit=6):
    """合并任务为统一列表: 进行中在前,其余按时间倒序。"""
    rows = [(it, "running") for it in status["running"]]
    others = ([(it, "done") for it in status["done"]] +
              [(it, "cancelled") for it in status["failed"]])
    others.sort(key=lambda x: x[0].get("ts", 0), reverse=True)
    rows += others
    return rows[:limit]


def row_title(it):
    title = (it.get("title") or "").strip()
    proj = (it.get("project") or "").strip()
    if it.get("kind") == "subagent" and proj:
        return "%s · %s" % (title or "subagent", proj)
    return title or proj or "任务"


# ---------------------------------------------------------------------------
# 主渲染
# ---------------------------------------------------------------------------
def render_landscape(status, weather, w, h, battery=None, events=None):
    """横屏布局: 直接按 w×h 横屏排版(w>h), 不旋转。"""
    c = Canvas(w, h)
    pad = int(w * 0.034)
    now = time.localtime()

    # ============ 左上: 像素时钟 / 日期+电量 / 日程卡片 ============
    blk = h * 0.0135
    clock_y = int(h * 0.052)
    draw_pixel_text(c, pad, clock_y, blk, time.strftime("%H:%M", now))
    week = "一二三四五六日"[now.tm_wday]
    date_y = clock_y + blk * 7 + h * 0.032
    date_s = "%d月%d日  周%s" % (now.tm_mon, now.tm_mday, week)
    d_size = int(h * 0.036)
    c.text((pad, date_y), date_s, d_size, ink_x=True)
    # 电量: 移到日期右侧(原来的空白区)
    if battery is not None:
        bat_cy = date_y + d_size * 0.55
        bat_x = pad + c.tw(date_s, d_size) + w * 0.030
        s = "%d%%" % battery
        bw_, bh_ = w * 0.0255, h * 0.022
        draw_battery(c, bat_x, bat_cy, bw_, bh_, battery)
        c.text((bat_x + bw_ + w * 0.012, bat_cy), s, int(h * 0.0285),
               fill=INK2, anchor="lm", ink_x=True)

    # ============ 天气卡片(右上) ============
    wx0, wy0 = int(w * 0.40), int(h * 0.040)
    wx1, wy1 = w - pad, int(h * 0.322)
    cw = wx1 - wx0
    c.card((wx0, wy0, wx1, wy1), radius=int(h * 0.019), fill=WHITE)
    # ============ 飞书日程卡片(原电量位置) ============
    # ============ 飞书日程一行(原电量位置) ============
    draw_agenda(c, pad, date_y + h * 0.036 + h * 0.041, w * 0.36 - pad,
                events, int(h * 0.0285), rows=config.CAL_MAX_ROWS)
    if weather:
        days = weather.get("days", [])
        # 当前天气
        draw_weather_icon(c, wx0 + int(cw * 0.12), wy0 + int(h * 0.064),
                          int(h * 0.075), weather["icon"])
        tx = wx0 + int(cw * 0.24)
        ts = "%d" % weather["temp"]
        t_size, u_size = int(h * 0.063), int(h * 0.031)
        c.text((tx, wy0 + int(h * 0.021)), ts, t_size, fam="en")
        c.text((tx + c.tw(ts, t_size, fam="en") + w * 0.0045,
                wy0 + int(h * 0.048)), "℃", u_size)
        temp_r = tx + c.tw(ts, t_size, fam="en") + w * 0.0045 + c.tw("℃", u_size)

        # 右侧描述块: 先按理想位置放,放不下就整体左移/缩字号/截断,绝不越出卡片
        inner_r = wx1 - cw * 0.035          # 与分隔线同一内边距
        dx_min = temp_r + w * 0.0135        # 与温度之间的最小间距
        d_size, r_size = int(h * 0.037), int(h * 0.027)
        desc = (weather.get("desc") or "").strip()
        rng = ("%d℃ / %d℃" % (days[0]["tmin"], days[0]["tmax"])) if days else ""
        avail = inner_r - dx_min
        while d_size > int(h * 0.028) and c.tw(desc, d_size) > avail:
            d_size -= 1
        if c.tw(desc, d_size) > avail:
            while len(desc) > 1 and c.tw(desc + "…", d_size) > avail:
                desc = desc[:-1]
            desc += "…"
        blk_w = max(c.tw(desc, d_size), c.tw(rng, r_size, fam="zhl") if rng else 0)
        dx = min(wx0 + cw * 0.60, inner_r - blk_w)
        dx = max(dx, dx_min)
        c.text((dx, wy0 + int(h * 0.027)), desc, d_size, ink_x=True)
        if rng:
            c.text((dx, wy0 + int(h * 0.077)), rng, r_size, fam="zhl",
                   fill=INK2, ink_x=True)
        # 分隔线 + 未来 5 天
        sep_y = wy0 + int(h * 0.125)
        c.line([(wx0 + cw * 0.035, sep_y), (wx1 - cw * 0.035, sep_y)],
               fill=LINE, width=2)
        cols = days[1:6]
        if cols:
            f_top = sep_y + int(h * 0.013)
            colw = (cw - cw * 0.05) / len(cols)
            for i, day in enumerate(cols):
                x_left = wx0 + cw * 0.025 + colw * i
                dcx = x_left + colw / 2
                if i:
                    c.line([(x_left, f_top + h * 0.008), (x_left, wy1 - h * 0.019)],
                           fill=LINE, width=2)
                c.text((dcx, f_top), day["label"], int(h * 0.0247),
                       fam="zhl", cx=dcx)
                draw_weather_icon(c, dcx, f_top + int(h * 0.064),
                                  int(h * 0.044), day["icon"])
                c.text((dcx, f_top + int(h * 0.104)),
                       "%d°/%d°" % (day["tmin"], day["tmax"]),
                       int(h * 0.022), fam="en", cx=dcx)
    else:
        c.text(((wx0 + wx1) / 2, (wy0 + wy1) / 2), "天气获取中…",
               int(h * 0.035), fam="zhl", fill=MUTE, anchor="mm")

    # ============ 标题: </> Pi Agent任务状态 (左下半区) ============
    tx1 = int(w * 0.575)                 # 任务区右边界
    title_cy = int(h * 0.398)
    icon_end = draw_code_icon(c, pad + w * 0.003, title_cy, h * 0.0167)
    c.text((icon_end + w * 0.0165, title_cy), "Pi Agent 任务状态",
           int(h * 0.0393), anchor="lm")

    # ============ 任务列表卡片 ============
    tc0, tc1 = int(h * 0.442), int(h * 0.945)
    c.card((pad, tc0, tx1, tc1), radius=int(h * 0.019), fill=WHITE)
    rows = build_rows(status)
    nslot = 6
    rh = (tc1 - tc0) / float(nslot)
    if not rows:
        c.text(((pad + tx1) / 2, (tc0 + tc1) / 2), "暂无任务，宠物正在打盹～",
               int(h * 0.032), fam="zhl", fill=MUTE, anchor="mm")
    # 行内布局: [状态图标] 任务名 ............... 相对时间
    icon_r = h * 0.0167
    icon_cx = pad + int(w * 0.021) + icon_r
    name_x = icon_cx + icon_r + w * 0.0135
    time_x = tx1 - int(w * 0.0225)
    t_size = int(h * 0.0267)
    for i, (it, st) in enumerate(rows):
        cy = tc0 + rh * i + rh / 2
        if i:
            c.line([(pad + w * 0.0165, tc0 + rh * i), (tx1 - w * 0.0165, tc0 + rh * i)],
                   fill=LINE, width=2)
        # 右侧: 相对时间
        note = _ago(it.get("age_sec", 0))
        c.text((time_x, cy), note, t_size, fam="zhl", fill=MUTE, anchor="rm")
        # 左侧: 状态图标 + 任务名(超长截断)
        draw_status_icon(c, icon_cx, cy, st, icon_r)
        txt = row_title(it)
        maxw = time_x - c.tw(note, t_size, fam="zhl") - w * 0.0315 - name_x
        size = int(h * 0.0327)
        orig = len(txt)
        while c.tw(txt, size) > maxw and len(txt) > 2:
            txt = txt[:-1]
        if len(txt) < orig:
            txt = txt.rstrip() + "…"
        c.text((name_x, cy), txt, size, anchor="lm", ink_x=True)

    # ============ 宠物区 (右下半区): 气泡在上, 宠物在下 ============
    px0, px1 = int(w * 0.60), w - pad
    mood = decide_mood(status)
    pet_cx = (px0 + px1) // 2
    pet_h = int(h * 0.335)
    pet_cy = int(h * 0.778)
    ground_y = int(h * 0.945)
    c.ellipse((pet_cx - w * 0.124, ground_y - h * 0.015,
               pet_cx + w * 0.124, ground_y + h * 0.017), fill=SHADOW)
    img = load_pet_image(mood, pet_h)
    if img is not None:
        c.paste_center(img, pet_cx, pet_cy)
    else:
        draw_pet(c, pet_cx, int(h * 0.760), int(h * 0.080), mood)

    # 气泡台词: 悬在宠物头顶,尾巴朝下指向宠物
    lines = pet_lines(status, mood)
    size = int(h * 0.0305)
    avail = (px1 - px0) - w * 0.030
    while size > 14 and max(c.tw(t, size) for t in lines) > avail - w * 0.030:
        size -= 1
    lh = size * 1.58
    tw_max = max(c.tw(t, size) for t in lines)
    heart_s = h * 0.0113
    bw = tw_max + w * 0.041
    bh = len(lines) * lh + h * 0.030 + heart_s * 2.6
    bcx = (px0 + px1) / 2
    bx0, bx1_ = bcx - bw / 2, bcx + bw / 2
    by0 = int(h * 0.398)
    by1 = by0 + bh
    c.rrect((bx0, by0, bx1_, by1), radius=h * 0.043, outline=INK, width=3,
            fill=WHITE)
    # 指向下方宠物的尾巴
    tail_len = h * 0.042
    t_x = bcx - bw * 0.22
    c.polygon([(t_x - w * 0.0085, by1 - 3), (t_x + w * 0.011, by1 - 3),
               (t_x - w * 0.004, by1 + tail_len)], fill=WHITE, outline=INK,
              width=3)
    c.rect((t_x - w * 0.0065, by1 - 2, t_x + w * 0.009, by1 + 2), fill=WHITE)
    ty0 = by0 + h * 0.016
    for i, t in enumerate(lines):
        c.text((bcx, ty0 + i * lh), t, size, cx=bcx)
    draw_heart(c, bcx, by1 - heart_s * 1.9, heart_s)

    # 场景小装饰(围绕右下宠物区)
    draw_excite(c, pet_cx - w * 0.115, h * 0.615, w * 0.0225)
    draw_paw(c, px0 + w * 0.022, h * 0.795, w * 0.012)
    draw_paw(c, px0 + w * 0.050, h * 0.862, w * 0.008)
    draw_grass(c, px0 + w * 0.022, h * 0.940, w * 0.012)
    draw_sparkle(c, px1 - w * 0.030, h * 0.620, w * 0.0105)
    draw_sparkle(c, px1 - w * 0.058, h * 0.655, w * 0.006)
    draw_flower(c, px1 - w * 0.042, h * 0.912, w * 0.0105)
    draw_grass(c, px1 - w * 0.014, h * 0.943, w * 0.0105)

    # 底部更新时间(低调)
    c.text((pad, int(h * 0.982)), "更新于 " + time.strftime("%H:%M", now),
           int(h * 0.019), fam="zhl", fill=MUTE, anchor="lm")

    return c.result()


def render_portrait(status, weather, w, h, battery=None, events=None):
    """竖屏布局(原版): 直接按 w×h 竖屏排版, 不旋转。"""
    c = Canvas(w, h)
    pad = int(w * 0.045)
    now = time.localtime()

    # ============ 顶部左列: 像素时钟 / 日期+电量 / 日程 ============
    blk = h * 0.0100
    clock_y = int(h * 0.036)
    draw_pixel_text(c, pad, clock_y, blk, time.strftime("%H:%M", now))
    week = "一二三四五六日"[now.tm_wday]
    date_y = clock_y + blk * 7 + h * 0.024
    date_s = "%d月%d日  周%s" % (now.tm_mon, now.tm_mday, week)
    d_size = int(h * 0.027)
    c.text((pad, date_y), date_s, d_size, ink_x=True)
    if battery is not None:
        bat_cy = date_y + d_size * 0.55
        bat_x = pad + c.tw(date_s, d_size) + w * 0.028
        bw_, bh_ = w * 0.034, h * 0.0165
        draw_battery(c, bat_x, bat_cy, bw_, bh_, battery)
        c.text((bat_x + bw_ + w * 0.016, bat_cy), "%d%%" % battery,
               int(h * 0.0215), fill=INK2, anchor="lm", ink_x=True)

    # ============ 天气卡片(右) ============
    wx0, wy0 = int(w * 0.415), int(h * 0.030)
    wx1, wy1 = w - pad, int(h * 0.242)
    cw = wx1 - wx0
    c.card((wx0, wy0, wx1, wy1), radius=int(h * 0.014), fill=WHITE)
    # ============ 飞书日程卡片(原电量位置) ============
    # ============ 飞书日程一行(原电量位置) ============
    draw_agenda(c, pad, date_y + h * 0.027 + h * 0.031, w * 0.40 - pad,
                events, int(h * 0.0215), rows=config.CAL_MAX_ROWS)
    if weather:
        days = weather.get("days", [])
        # 当前天气
        draw_weather_icon(c, wx0 + int(cw * 0.13), wy0 + int(h * 0.048),
                          int(h * 0.056), weather["icon"])
        tx = wx0 + int(cw * 0.26)
        ts = "%d" % weather["temp"]
        t_size, u_size = int(h * 0.047), int(h * 0.023)
        c.text((tx, wy0 + int(h * 0.016)), ts, t_size, fam="en")
        c.text((tx + c.tw(ts, t_size, fam="en") + w * 0.006,
                wy0 + int(h * 0.036)), "℃", u_size)
        temp_r = tx + c.tw(ts, t_size, fam="en") + w * 0.006 + c.tw("℃", u_size)

        # 右侧描述块: 先按理想位置放,放不下就整体左移/缩字号/截断,绝不越出卡片
        inner_r = wx1 - cw * 0.035          # 与分隔线同一内边距
        dx_min = temp_r + w * 0.018         # 与温度之间的最小间距
        d_size, r_size = int(h * 0.028), int(h * 0.0205)
        desc = (weather.get("desc") or "").strip()
        rng = ("%d℃ / %d℃" % (days[0]["tmin"], days[0]["tmax"])) if days else ""
        avail = inner_r - dx_min
        while d_size > int(h * 0.021) and c.tw(desc, d_size) > avail:
            d_size -= 1
        if c.tw(desc, d_size) > avail:
            while len(desc) > 1 and c.tw(desc + "…", d_size) > avail:
                desc = desc[:-1]
            desc += "…"
        blk_w = max(c.tw(desc, d_size), c.tw(rng, r_size, fam="zhl") if rng else 0)
        dx = min(wx0 + cw * 0.60, inner_r - blk_w)
        dx = max(dx, dx_min)
        c.text((dx, wy0 + int(h * 0.020)), desc, d_size, ink_x=True)
        if rng:
            c.text((dx, wy0 + int(h * 0.058)), rng, r_size, fam="zhl",
                   fill=INK2, ink_x=True)
        # 分隔线 + 未来 5 天
        sep_y = wy0 + int(h * 0.094)
        c.line([(wx0 + cw * 0.035, sep_y), (wx1 - cw * 0.035, sep_y)],
               fill=LINE, width=2)
        cols = days[1:6]
        if cols:
            f_top = sep_y + int(h * 0.010)
            colw = (cw - cw * 0.05) / len(cols)
            for i, day in enumerate(cols):
                x_left = wx0 + cw * 0.025 + colw * i
                dcx = x_left + colw / 2
                if i:
                    c.line([(x_left, f_top + h * 0.006), (x_left, wy1 - h * 0.014)],
                           fill=LINE, width=2)
                c.text((dcx, f_top), day["label"], int(h * 0.0185),
                       fam="zhl", cx=dcx)
                draw_weather_icon(c, dcx, f_top + int(h * 0.048),
                                  int(h * 0.033), day["icon"])
                c.text((dcx, f_top + int(h * 0.078)),
                       "%d°/%d°" % (day["tmin"], day["tmax"]),
                       int(h * 0.0165), fam="en", cx=dcx)
    else:
        c.text(((wx0 + wx1) / 2, (wy0 + wy1) / 2), "天气获取中…",
               int(h * 0.026), fam="zhl", fill=MUTE, anchor="mm")

    # ============ 标题: </> Pi Agent任务状态 ============
    title_cy = int(h * 0.288)
    icon_end = draw_code_icon(c, pad + w * 0.004, title_cy, h * 0.0125)
    c.text((icon_end + w * 0.022, title_cy), "Pi Agent任务状态",
           int(h * 0.0295), anchor="lm")

    # ============ 任务列表卡片 ============
    tc0, tc1 = int(h * 0.322), int(h * 0.648)
    c.card((pad, tc0, w - pad, tc1), radius=int(h * 0.014), fill=WHITE)
    rows = build_rows(status)
    nslot = 6
    rh = (tc1 - tc0) / float(nslot)
    if not rows:
        c.text((w / 2, (tc0 + tc1) / 2), "暂无任务，宠物正在打盹～",
               int(h * 0.024), fam="zhl", fill=MUTE, anchor="mm")
    # 行内布局: [状态图标] 任务名 ............... 相对时间
    icon_r = h * 0.0125
    icon_cx = pad + int(w * 0.028) + icon_r
    name_x = icon_cx + icon_r + w * 0.018
    time_x = w - pad - int(w * 0.030)
    t_size = int(h * 0.020)
    for i, (it, st) in enumerate(rows):
        cy = tc0 + rh * i + rh / 2
        if i:
            c.line([(pad + w * 0.022, tc0 + rh * i), (w - pad - w * 0.022, tc0 + rh * i)],
                   fill=LINE, width=2)
        # 右侧: 相对时间
        note = _ago(it.get("age_sec", 0))
        c.text((time_x, cy), note, t_size, fam="zhl", fill=MUTE, anchor="rm")
        # 左侧: 状态图标 + 任务名(超长截断)
        draw_status_icon(c, icon_cx, cy, st, icon_r)
        txt = row_title(it)
        maxw = time_x - c.tw(note, t_size, fam="zhl") - w * 0.042 - name_x
        size = int(h * 0.0245)
        orig = len(txt)
        while c.tw(txt, size) > maxw and len(txt) > 2:
            txt = txt[:-1]
        if len(txt) < orig:
            txt = txt.rstrip() + "…"
        c.text((name_x, cy), txt, size, anchor="lm", ink_x=True)

    # ============ 宠物区 ============
    mood = decide_mood(status)
    pet_cx = int(w * 0.27)
    pet_h = int(h * 0.245)
    pet_cy = int(h * 0.836)
    ground_y = int(h * 0.955)
    c.ellipse((pet_cx - w * 0.165, ground_y - h * 0.011,
               pet_cx + w * 0.165, ground_y + h * 0.013), fill=SHADOW)
    img = load_pet_image(mood, pet_h)
    if img is not None:
        c.paste_center(img, pet_cx, pet_cy)
        # 取 alpha 的真实包围盒: 图片四周有透明留白,不能直接用图宽
        ab = img.getchannel("A").getbbox()
        pet_right = pet_cx - img.width / (2.0 * SS) + (
            ab[2] / float(SS) if ab else img.width / float(SS))
    else:
        vr = int(h * 0.060)
        draw_pet(c, pet_cx, int(h * 0.815), vr, mood)
        pet_right = pet_cx + vr * 1.7   # 矢量猫含尾巴的右缘

    # 气泡台词: 贴着宠物右侧放,间距固定,不随宠物图宽度/台词长度飘移
    lines = pet_lines(status, mood)
    tail_len = w * 0.035                      # 气泡尖角伸出长度
    bx0 = pet_right + w * 0.020 + tail_len    # 尖角距宠物 ≈ w*0.020
    bx1 = w - pad
    size = int(h * 0.0235)
    while size > 14 and max(c.tw(t, size) for t in lines) > (bx1 - bx0) - w * 0.06:
        size -= 1
    lh = size * 1.58
    tw_max = max(c.tw(t, size) for t in lines)
    heart_s = h * 0.0085
    bh = len(lines) * lh + h * 0.022 + heart_s * 2.6
    bx1_ = min(bx1, bx0 + tw_max + w * 0.055)
    bcx = (bx0 + bx1_) / 2
    bcy = int(h * 0.815)
    by0, by1 = bcy - bh / 2, bcy + bh / 2
    c.rrect((bx0, by0, bx1_, by1), radius=h * 0.032, outline=INK, width=3,
            fill=WHITE)
    # 指向宠物的尾巴
    t_y = bcy - h * 0.006
    c.polygon([(bx0 + 3, t_y - h * 0.014), (bx0 + 3, t_y + h * 0.016),
               (bx0 - tail_len, t_y + h * 0.028)], fill=WHITE, outline=INK,
              width=3)
    c.rect((bx0 + 2, t_y - h * 0.010, bx0 + 5, t_y + h * 0.012), fill=WHITE)
    ty0 = by0 + h * 0.012
    for i, t in enumerate(lines):
        c.text((bcx, ty0 + i * lh), t, size, cx=bcx)
    draw_heart(c, bcx, by1 - heart_s * 1.9, heart_s)

    # 场景小装饰
    draw_excite(c, pet_cx - w * 0.160, h * 0.712, w * 0.030)
    draw_paw(c, w * 0.075, h * 0.775, w * 0.016)
    draw_paw(c, w * 0.115, h * 0.845, w * 0.011)
    draw_grass(c, w * 0.065, h * 0.945, w * 0.016)
    draw_sparkle(c, w * 0.930, h * 0.700, w * 0.014)
    draw_sparkle(c, w * 0.880, h * 0.735, w * 0.008)
    draw_flower(c, w * 0.905, h * 0.925, w * 0.014)
    draw_grass(c, w * 0.955, h * 0.955, w * 0.014)

    # 底部更新时间(低调)
    c.text((pad, int(h * 0.986)), "更新于 " + time.strftime("%H:%M", now),
           int(h * 0.0145), fam="zhl", fill=MUTE, anchor="lm")

    return c.result()


def render(status, weather, w=None, h=None, battery=None,
           orient="landscape", events=None):
    """总入口: 按 orient 选横屏/竖屏布局, 输出始终是设备帧缓冲尺寸 w×h。

    orient="landscape": 按横屏排版; 若设备是竖屏帧缓冲(w<h)，把画面
      逆时针旋转 90° 塞回去——把 Kindle 顺时针横过来(原竖屏左侧朝上=顶部、
      右侧朝下=底部)看，画面正好是正的。
    orient="portrait": 按竖屏排版; 若设备是横屏帧缓冲则反向旋转适配。
    """
    dev_w = w or config.SCREEN_W
    dev_h = h or config.SCREEN_H
    if orient == "portrait":
        out = render_portrait(status, weather, min(dev_w, dev_h),
                              max(dev_w, dev_h), battery, events)
        if dev_w > dev_h:
            out = out.transpose(Image.ROTATE_270)
        return out
    out = render_landscape(status, weather, max(dev_w, dev_h),
                           min(dev_w, dev_h), battery, events)
    if dev_w < dev_h:
        out = out.transpose(Image.ROTATE_90)
    return out


def render_exit_dialog(w=None, h=None, orient="landscape"):
    """退出确认弹窗(暗点: 在 Kindle 上点击「时间」区域后显示)。

    全屏图: 中央一张确认卡片，四周用浅灰波点压暗。方向适配同 render()。
    """
    dev_w = w or config.SCREEN_W
    dev_h = h or config.SCREEN_H
    if orient == "portrait":
        lw, lh = min(dev_w, dev_h), max(dev_w, dev_h)
    else:
        lw, lh = max(dev_w, dev_h), min(dev_w, dev_h)
    c = Canvas(lw, lh)
    # 背景打暗: 稀疏网点(墨水屏友好的"半透明遮罩"感)
    step = max(6, int(lh * 0.008))
    for yy in range(0, lh, step):
        for xx in range((yy // step % 2) * step // 2, lw, step):
            c.rect((xx, yy, xx + 2, yy + 2), fill=LINE)
    # 中央卡片
    s = min(lw, lh)
    cw, ch = int(s * 0.78), int(s * 0.42)
    x0, y0 = (lw - cw) // 2, (lh - ch) // 2
    c.card((x0 - 6, y0 - 6, x0 + cw + 6, y0 + ch + 6), radius=int(s * 0.030),
           fill=SHADOW, outline=SHADOW, width=2)
    c.card((x0, y0, x0 + cw, y0 + ch), radius=int(s * 0.028), fill=WHITE,
           outline=INK, width=4)
    cx = lw / 2
    c.text((cx, y0 + ch * 0.10), "退出电子宠物？", int(s * 0.052), cx=cx)
    c.text((cx, y0 + ch * 0.40), "再点一次「时间」区域 → 退出插件",
           int(s * 0.030), fam="zhl", fill=INK2, cx=cx)
    c.text((cx, y0 + ch * 0.58), "点屏幕其他任意位置 → 返回宠物",
           int(s * 0.030), fam="zhl", fill=INK2, cx=cx)
    draw_heart(c, cx, y0 + ch * 0.86, s * 0.012)
    out = c.result()
    if orient == "portrait":
        if dev_w > dev_h:
            out = out.transpose(Image.ROTATE_270)
    elif dev_w < dev_h:
        out = out.transpose(Image.ROTATE_90)
    return out


def render_png_bytes(status, weather, w=None, h=None, battery=None,
                     orient="landscape", events=None):
    import io
    buf = io.BytesIO()
    render(status, weather, w, h, battery, orient, events).save(buf, format="PNG")
    return buf.getvalue()


if __name__ == "__main__":
    import pi_status
    import weather as weather_mod
    import lark_cal
    out = sys.argv[1] if len(sys.argv) > 1 else "pet_preview.png"
    W = int(sys.argv[2]) if len(sys.argv) > 2 else config.SCREEN_W
    H = int(sys.argv[3]) if len(sys.argv) > 3 else config.SCREEN_H
    B = int(sys.argv[4]) if len(sys.argv) > 4 else 78
    O = sys.argv[5] if len(sys.argv) > 5 else "landscape"
    render(pi_status.get_status(), weather_mod.fetch_weather(), W, H, B, O,
           lark_cal.fetch_events()).save(out)
    print("saved", out, "%dx%d %s" % (W, H, O))
