#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用本地 hilo hub 网关(localhost:8001)的生图能力,批量生成宠物表情图。

流程:
  1. 先生成一张基准形象 (base) —— 机器猫吉祥物
  2. 以 base 为参考图,生成其余表情/情景,保证角色一致
  3. 后处理: 裁掉水印 -> 白底转透明(只抠外围联通白区) -> 按内容裁边
  4. 存入 pets/<mood>.png,渲染器自动使用

用法:
  python3 gen_pets.py base            # 只生成基准形象(先确认长相)
  python3 gen_pets.py all             # 以 base 为参考生成全部表情
  python3 gen_pets.py happy busy ...  # 只重新生成指定表情
  python3 gen_pets.py post <in> <out> # 只跑后处理(调试)
"""
import os
import sys
import json
import time
import shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageFilter

GATEWAY = os.environ.get("HUB_GATEWAY", "http://localhost:8001")
OUTPUT_DIR = os.path.expanduser("~/.hub-dev/output_files")
HERE = os.path.dirname(os.path.abspath(__file__))
PETS_DIR = os.path.join(HERE, "pets")
RAW_DIR = os.path.join(PETS_DIR, "_raw")

MODEL = {"backend": "nano_banana", "model_id": "nano_banana_2"}

# 统一画风(所有表情共用)
STYLE = (
    "可爱的卡通机器猫吉祥物贴纸:圆滚滚的白色猫型机器人,头部像戴着白色头盔,"
    "有两只猫耳朵,脸部是黑色圆角屏幕,屏幕上用白色线条显示表情,"
    "头顶有一根短天线、顶端是小圆球,胸口有一颗像素风格的黑色爱心,"
    "粗黑色均匀描边,简约扁平卡通风格,只用黑白灰三种颜色,"
    "纯白色背景,不要阴影,不要文字,角色居中,四周留出大量空白。"
)

# 各表情 / 情景
MOODS = {
    "happy": "坐姿,一只手竖起大拇指,屏幕脸上是弯弯的开心眯眯眼和猫嘴微笑,尾巴愉快地翘起。",
    "celebrate": "站姿,双手高高举起欢呼,屏幕脸上是星星眼和大笑的嘴,头顶上方飘着几片黑白纸屑彩带。",
    "focused": "坐姿,面前放着一台打开的小笔记本电脑,双爪放在键盘上认真敲代码,屏幕脸上是专注的圆点眼睛,一侧有一颗小汗珠。",
    "busy": "坐姿,手忙脚乱地同时敲两台小键盘,周围飘着几张纸,屏幕脸上是着急的螺旋眼,头顶有三条表示忙碌的短线。",
    "worried": "坐姿,双爪捂着脸颊,屏幕脸上是担心的八字眉和含泪的眼睛,头旁边有一大颗汗珠。",
    "sleepy": "坐姿打瞌睡,双手环抱一个大枕头、下巴搁在枕头上,屏幕脸上是闭着的一字眼,"
              "头顶上方有三个从小到大的 Z 字。角色只有两只手臂、两条腿和一条尾巴,身体结构简单完整,不要多余的肢体。",
    "night": "坐姿,头上戴一顶条纹睡帽,双手捧着一杯冒热气的马克杯,屏幕脸上是放松的半闭眼,旁边有一弯月牙和两颗小星星。",
    "morning": "站姿,双手向上伸懒腰,屏幕脸上是元气的弯弯笑眼,旁边有一个简笔画太阳和两条表示清爽的短线。",
}

# 参考图一致性提示
REF_HINT = "严格保持参考图中同一个角色的造型、比例和画风,只改变动作、表情和小道具。"


def _post(path, body, timeout=320):
    req = urllib.request.Request(
        GATEWAY + path, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def generate(name, scene, ref=None):
    """调网关生成一张图,返回原始 PNG 的本地路径。

    ref: workspace 相对路径(网关只接受其 workspace 内的相对路径)。
    """
    prompt = STYLE + scene + (REF_HINT if ref else "")
    body = dict(MODEL)
    body.update({
        "prompt": prompt,
        "filename": "kpet_%s_%d" % (name, int(time.time())),
        "params": {"aspect_ratio": "1:1", "resolution": "2K"},
        "source_tool": "kindle-pet:gen_pets",
    })
    if ref:
        body["image_paths"] = [ref]
    print("[gen] %s 生成中…" % name)
    t0 = time.time()
    resp = _post("/api/generate/image", body)
    if not resp.get("ok") or not resp.get("path"):
        raise RuntimeError("生成失败 %s: %s" % (name, resp))
    src = os.path.join(OUTPUT_DIR, resp["path"])
    if not os.path.isfile(src):
        raise RuntimeError("产物不存在: %s" % src)
    print("[gen] %s 完成 (%.0fs) -> %s" % (name, time.time() - t0, resp["path"]))
    return src


# ---------------------------------------------------------------------------
# 后处理: 裁水印 -> 抠白底 -> 裁边 -> 存 pets/
# ---------------------------------------------------------------------------
WM_CROP = 0.085     # 裁掉底部水印区比例
WHITE_T = 32        # 泛白判定容差(255-thresh)
MARGIN = 0.03       # 裁边后保留的边距


def postprocess(src, dst):
    im = Image.open(src).convert("L")
    w, h = im.size
    im = im.crop((0, 0, w, int(h * (1 - WM_CROP))))
    w, h = im.size

    # 从四边种子点洪泛填充,把"外围联通的白色区域"标成 7(角色内部的白色保留)
    marker = 7
    flood = im.copy()
    step = max(8, w // 40)
    seeds = ([(x, 0) for x in range(0, w, step)] +
             [(x, h - 1) for x in range(0, w, step)] +
             [(0, y) for y in range(0, h, step)] +
             [(w - 1, y) for y in range(0, h, step)])
    for pt in seeds:
        if flood.getpixel(pt) >= 255 - WHITE_T:
            ImageDraw.floodfill(flood, pt, marker, thresh=WHITE_T)

    alpha = flood.point(lambda v: 0 if v == marker else 255)
    alpha = alpha.filter(ImageFilter.GaussianBlur(1.2))

    bbox = alpha.getbbox()
    if not bbox:
        raise RuntimeError("后处理失败(全透明): %s" % src)
    mx, my = int(w * MARGIN), int(h * MARGIN)
    bbox = (max(0, bbox[0] - mx), max(0, bbox[1] - my),
            min(w, bbox[2] + mx), min(h, bbox[3] + my))

    out = im.crop(bbox).convert("LA")
    out.putalpha(alpha.crop(bbox))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    out.save(dst)
    print("[post] %s (%dx%d)" % (os.path.relpath(dst, HERE), out.width, out.height))


def make(name, scene, ref=None):
    raw = generate(name, scene, ref)
    os.makedirs(RAW_DIR, exist_ok=True)
    keep = os.path.join(RAW_DIR, name + ".png")
    shutil.copy(raw, keep)
    postprocess(keep, os.path.join(PETS_DIR, name + ".png"))
    return keep


REF_NAME = "kpet_ref_base.png"


def ensure_ref():
    """把基准图放进网关 workspace,返回相对路径引用。"""
    base_raw = os.path.join(RAW_DIR, "base.png")
    if not os.path.isfile(base_raw):
        return None
    dst = os.path.join(OUTPUT_DIR, REF_NAME)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    shutil.copy(base_raw, dst)
    return REF_NAME


def main():
    args = sys.argv[1:] or ["all"]

    if args[0] == "post":
        postprocess(args[1], args[2])
        return

    base_raw = os.path.join(RAW_DIR, "base.png")

    if args[0] == "base":
        make("base", MOODS["happy"])
        print("基准形象已生成: %s (确认满意后再跑 gen_pets.py all)" % base_raw)
        return

    moods = list(MOODS) if args[0] == "all" else args
    bad = [m for m in moods if m not in MOODS]
    if bad:
        sys.exit("未知表情: %s (可选: %s)" % (bad, ", ".join(MOODS)))

    ref = ensure_ref()
    if not ref:
        print("[warn] 没有基准图,先生成 base…")
        make("base", MOODS["happy"])
        ref = ensure_ref()

    # happy 直接复用 base,其余并发生成
    base_raw = os.path.join(RAW_DIR, "base.png")
    todo = []
    for m in moods:
        if m == "happy":
            postprocess(base_raw, os.path.join(PETS_DIR, "happy.png"))
        else:
            todo.append(m)
    errs = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(make, m, MOODS[m], ref): m for m in todo}
        for f, m in futs.items():
            try:
                f.result()
            except Exception as e:
                errs.append((m, e))
                print("[err] %s: %s" % (m, e))
    if errs:
        sys.exit("有 %d 张失败,可单独重跑: python3 gen_pets.py %s"
                 % (len(errs), " ".join(m for m, _ in errs)))
    print("全部完成 -> %s" % PETS_DIR)


if __name__ == "__main__":
    main()
