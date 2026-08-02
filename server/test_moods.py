#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""预览全部心情/情景的宠物形象(优先 pets/ 图片,缺图用矢量兜底)。生成 moods.png。"""
from render import Canvas, draw_pet, load_pet_image, MOOD_FALLBACK

MOODS = [
    ("happy", "开心 · 有任务完成"),
    ("celebrate", "庆祝 · 完成≥3个"),
    ("focused", "专注 · 任务进行中"),
    ("busy", "忙碌 · 进行中≥3个"),
    ("worried", "担心 · 有失败"),
    ("sleepy", "犯困 · 空闲"),
    ("night", "深夜 · 23点~5点"),
    ("morning", "早晨 · 5点~9点"),
]

COLS, CELL_W, CELL_H = 4, 380, 470
rows = (len(MOODS) + COLS - 1) // COLS
c = Canvas(COLS * CELL_W, rows * CELL_H + 30)
for i, (mood, label) in enumerate(MOODS):
    cx = (i % COLS) * CELL_W + CELL_W // 2
    cy = (i // COLS) * CELL_H + 210
    img = load_pet_image(mood, 330)
    if img is not None:
        c.paste_center(img, cx, cy)
    else:
        draw_pet(c, cx, cy - 40, 70, MOOD_FALLBACK.get(mood, mood))
    c.text((cx, cy + 195), label, 24, cx=cx)
c.result().save("moods.png")
print("saved moods.png")
