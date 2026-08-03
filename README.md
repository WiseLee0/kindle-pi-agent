# 🐱 PI 电子宠物 · Kindle 版

把越狱 Kindle 变成一只桌面电子宠物：显示**时间、天气预报、今日飞书日程**，
并实时反映你的 **PI Agent 任务状态**——哪些任务在进行中、哪些已完成、哪些被
取消了。宠物会根据任务情况变换表情，支持**横屏 / 竖屏**两种布局。

<table>
  <tr>
    <td><img src="./preview_landscape.png" width="520" alt="横屏预览"></td>
    <td><img src="./preview_portrait.png" width="292" alt="竖屏预览"></td>
  </tr>
  <tr>
    <td align="center">横屏 landscape（推荐）</td>
    <td align="center">竖屏 portrait</td>
  </tr>
</table>

> 上图为两种布局的真实渲染效果（1648×1236 / 1236×1648，墨水屏灰度）。

宠物有 **8 种心情**，会根据 PI 任务状态和时间自动切换（形象由 AI 生成，见「自定义宠物」）：

<img src="./server/moods.png" width="760" alt="8 种心情">

---

## 工作原理

```
┌──────────── 你的 Mac ────────────┐          ┌──────── Kindle ────────────┐
│  pi_status.py  读取 PI 任务状态   │          │  run.sh 循环:               │
│    ├ async 运行目录 (进行中/完成) │   WiFi   │   1. 每 15s 轻量轮询 /state │
│    ├ run-history.jsonl (历史)     │ ───────► │      (状态指纹, 几十字节)   │
│    └ sessions/*.jsonl (活跃会话)  │  HTTP    │   2. 指纹变了 / 到兑底时间  │
│  weather.py    open-meteo 天气    │          │      → curl 拉 pet.png     │
│  lark_cal.py   飞书日历(lark-cli) │          │      → fbink 全屏显示      │
│  render.py     Pillow 画成 PNG    │          │   3. 触摸监听: 暗点退出     │
│  server.py     :8080 提供 /pet.png│          │   4. 夜间降级 / 失联自动退出│
└───────────────────────────────────┘          └────────────────────────────┘
```

**为什么这样设计？** Kindle 墨水屏画复杂图形能力弱，所以把渲染放在 Mac 上用
Pillow 完成，Kindle 只负责「拉图 + 显示」，简单可靠、宠物形象也更精致。

**刷新策略：** Kindle 每 15 秒只向服务器要一个几十字节的「状态指纹」（不刷屏、
几乎不耗电）；指纹一变（任务开始/完成/取消）立刻重拉画面，否则每 5 分钟才
兑底刷新一次时钟/天气/电量。既接近实时，又省电、少闪屏。深夜（默认 23:00–7:00）
自动降级：轮询 60 秒、兑底 30 分钟、不做全屏闪刷。

**PI 任务状态从哪来？**（全部本地读取，不联网、不上传）

| 数据源 | 路径 | 反映 |
| --- | --- | --- |
| Async 子代理运行 | `$TMPDIR/pi-subagents-*/async-subagent-runs/*/status.json` | 进行中 / 完成 / 取消(失败、中止、超时) |
| 运行历史 | `~/.pi/agent/run-history.jsonl` | 最近完成的子代理 |
| 会话文件 | `~/.pi/agent/sessions/*/*.jsonl` | 你当前正在进行的对话 |

此外还会显示**今日飞书日程**（通过本机 `lark-cli` 读取，见「飞书日历」一节；
未配置时该行显示「日程未连接」，不影响其它功能）。

**服务端 HTTP 路由**（调试用，浏览器直接打开即可）：

| 路由 | 说明 |
| --- | --- |
| `/pet.png?w=&h=&b=&o=` | 宠物画面（`b`=电量、`o=portrait` 竖屏） |
| `/exit_dialog.png` | 暗点退出的确认弹窗画面 |
| `/state` | 状态指纹（几十字节，Kindle 轮询它；服务停止时返回 `shutdown`） |
| `/status.json` | 结构化任务状态 |
| `/weather.json` | 天气原始数据 |
| `/calendar.json` | 日程原始数据 |
| `/` `/health` | 健康检查 + 状态摘要 |

---

## 目录结构

```
kindle-pet/
├── start_server.command       ← Mac：双击启动服务
├── stop_server.command        ← Mac：双击停止服务(会通知 Kindle 自动退出)
├── deploy_to_kindle.sh        ← Mac：一键部署到已连接的 Kindle
├── server/                    ← Mac 端 (Python)
│   ├── config.py                配置（城市、屏幕、间隔…）
│   ├── pi_status.py             读取 PI 任务状态
│   ├── weather.py               天气获取
│   ├── lark_cal.py              飞书日历（调用 lark-cli，带缓存+后台刷新）
│   ├── render.py                渲染宠物 PNG（横/竖屏两套布局）
│   ├── server.py                HTTP 服务
│   ├── gen_pets.py              用 AI 生图批量生成宠物表情
│   ├── pets/                    宠物表情图（happy/busy/night… 8 张）
│   ├── test_moods.py            预览全部心情 → moods.png
│   ├── test_layout.py           极端数据布局回归检查
│   └── requirements.txt
└── kindle/extensions/petdash/ ← Kindle 端 (KUAL 扩展)
    ├── config.xml
    ├── menu.json
    ├── petdash.conf             ← 改这里填你的电脑地址
    └── bin/{run,start,stop}.sh
```

---

## 快速开始

### 第 1 步：Mac 端启动服务

```bash
cd kindle-pet/server
python3 server.py
```
或直接**双击 `start_server.command`**。启动后终端会打印：
```
局域网:    http://192.168.138.134:8080   <- Kindle 用这个
```
记下这个地址。浏览器打开 `http://127.0.0.1:8080/pet.png` 可预览宠物画面
（加 `?o=portrait` 预览竖屏布局）。

> 若提示缺少 Pillow：`python3 -m pip install --user Pillow`

### 第 2 步：填写电脑地址

编辑 `kindle/extensions/petdash/petdash.conf`，把 `SERVER` 改成上面那个局域网地址：
```sh
SERVER="http://192.168.138.134:8080"
```
（默认已填入检测到的地址，通常无需改动。）

### 第 3 步：部署到 Kindle

USB 连接 Kindle，然后在 Mac 上运行：
```bash
./deploy_to_kindle.sh
```
它会把扩展复制到 `Kindle/extensions/petdash/`。完成后在访达里**推出** Kindle 并拔线。

### 第 4 步：在 Kindle 上启动

1. 打开 **KUAL**，进入菜单 **PI 电子宠物**
2. 先点 **Refresh Once (test)** —— 能看到宠物画面说明连接成功
3. 再点 **Start Pet (landscape)** 横屏（把 Kindle 顺时针横过来看，推荐）
   或 **Start Pet (portrait)** 竖屏 —— 全屏常驻
4. 退出方式（任选其一）：
   - **暗点退出**：点击画面左上角的「时间」区域 → 弹出确认 → 再点一次时间即退出
     （点其他位置 = 取消）
   - KUAL → **Stop Pet / Restore UI**
   - 在 Mac 上双击 `stop_server.command`，Kindle 轮询到服务停止后**自动退出**

---

## 配置

### 改天气城市
编辑 `server/config.py`：
```python
WEATHER_LAT = 39.9042      # 纬度
WEATHER_LON = 116.4074     # 经度
WEATHER_CITY = "北京"       # 显示名
```
或用环境变量启动：`PET_CITY=上海 PET_LAT=31.23 PET_LON=121.47 python3 server.py`
（经纬度可在 https://www.latlong.net 查询。）

### 飞书日历（可选）
画面左上角会显示**今天最近的 1~2 条日程**。它通过本机 `lark-cli` 读取，不配置
也能正常用（只是显示「日程未连接」）。启用步骤：

```bash
lark-cli auth login --scope "calendar:calendar:readonly"   # 一次授权
cd server && python3 lark_cal.py                            # 自检: 打印近期日程
```

相关配置在 `server/config.py`（均可用环境变量覆盖）：

| 项 | 环境变量 | 默认 | 说明 |
| --- | --- | --- | --- |
| `LARK_CLI` | `PET_LARK_CLI` | `lark-cli` | CLI 路径 |
| `CAL_CACHE_SEC` | `PET_CAL_CACHE` | 300 | 日程缓存秒数（后台线程按此间隔刷新） |
| `CAL_TIMEOUT_SEC` | `PET_CAL_TIMEOUT` | 20 | 子进程超时，避免阻塞渲染 |
| `CAL_MAX_ROWS` | `PET_CAL_ROWS` | 2 | 画面上最多显示几条 |

### Kindle 端参数
编辑 `kindle/extensions/petdash/petdash.conf`：
```sh
INTERVAL=300           # 兑底刷新间隔(秒): 状态没变化时多久刷一次时钟/天气/电量
POLL_INTERVAL=15       # 状态轮询间隔(秒): 任务状态变更后最多这么久内刷新画面
FULL_REFRESH_EVERY=20  # 每 20 次刷新做一次全屏闪刷清残影，0 = 从不全刷
MODE="exclusive"       # exclusive=独占全屏(推荐) / gentle=温和(不停系统UI)
ORIENT="landscape"     # 默认方向(KUAL 菜单里的两个启动项会覆盖它)
TOUCH_EXIT=1           # 暗点退出: 点击左上角时间区域弹退出确认，0 = 关闭
FBINK="/mnt/us/libkh/bin/fbink"   # 完整版 fbink 路径(见下方注意)

# --- 夜间降级: 深夜没人看，拉长间隔、停掉闪刷 ---
NIGHT_MODE=1           # 1 = 开启
NIGHT_START=23         # 夜间时段 [START, END)，START>END 表示跨午夜
NIGHT_END=7
NIGHT_POLL_INTERVAL=60 # 夜间状态轮询间隔(秒)
NIGHT_INTERVAL=1800    # 夜间兑底刷新间隔(秒)
NIGHT_NO_FLASH=1       # 夜间不做全屏闪刷

# --- 连不上时的自我保护 ---
STARTUP_CHECK=1        # 启动前先探服务，连不上就不接管屏幕、直接退出
STARTUP_RETRY=3        # 自检重试次数
STARTUP_RETRY_WAIT=2   # 每次重试间隔(秒)
MAX_FAIL_EXIT=5        # 运行中连续拉取失败这么多次就自动退出并恢复系统，0 = 不退出
```
- 屏上时钟最多滞后 `INTERVAL` 秒；任务状态则最多 `POLL_INTERVAL` 秒内更新。
- **exclusive（独占）**：暂停系统界面，宠物稳定常驻。停止时或**重启 Kindle** 即恢复。
- **gentle（温和）**：不动系统界面，零风险，但画面可能被系统偶尔重绘覆盖。
- ⚠️ **fbink 必须用完整版**（如越狱组件 libkh 自带的 `/mnt/us/libkh/bin/fbink`）。
  KOReader 自带的 `/mnt/us/koreader/fbink` 是精简版，**不支持显示图片**。
- 暗点退出依赖触摸设备自动探测；若点击位置对不上，可在 conf 里手动设
  `TOUCH_DEV` / `TOUCH_MAX_X` / `TOUCH_MAX_Y`。
- **失联保护**：启动前自检不通就不接管屏幕（仍停在正常主页）；运行中连续失败
  `MAX_FAIL_EXIT` 次会自动退出并恢复系统界面，不会把你锁在一张死图上。
- **WiFi 有 AP 隔离时**（Kindle 与 Mac 互相 ping 不通、`No route to host`），可改用
  **USB 网络直连**：Kindle 进入 usbnet 模式，`SERVER` 填 Mac 侧的 usbnet 地址
  （如 `http://192.168.15.201:8080`）。换到没有隔离的网络（手机热点/家里路由）再改回 WiFi 地址。

---

## 让 Mac 服务常驻后台

推荐双击项目根目录的 `start_server.command` / `stop_server.command`（用 PID 文件
加端口监听双重判断，不会重复启动，也不会停不掉）。停止服务时会先通告 Kindle，
让插件自动退出并恢复系统界面，然后才真正退出。手动做法：
```bash
cd kindle-pet/server
nohup /usr/bin/python3 server.py > /tmp/petsrv.log 2>&1 &
```
停止：`lsof -nP -iTCP:8080 -sTCP:LISTEN -t | xargs kill`

> ⚠️ 改了 `server/` 里的代码或 `config.py`，**要先停再启才生效**。
> 另外在 macOS 上不要用 `pgrep/pkill -f "python3 server.py"` 判断进程：
> `/usr/bin/python3` 启动后进程名会变成 `Python`，根本匹配不到。

---

## 故障排查

| 现象 | 排查 |
| --- | --- |
| Kindle 显示「连不上电脑」 | ① Mac 服务是否在运行 ② Kindle 与 Mac 是否**同一 WiFi** ③ `petdash.conf` 地址是否正确 ④ Mac 防火墙是否放行 8080 |
| 浏览器能看图，Kindle 不行 | Mac IP 变了（换网络会变）。重看服务启动时打印的「局域网」地址，更新 `petdash.conf` 重新部署 |
| 拉图报错 / 屏幕不显示图片 | `FBINK` 指向了精简版（如 KOReader 自带的）。改成完整版路径，如 `/mnt/us/libkh/bin/fbink` |
| 横屏画面方向不对 | 横屏是「把 Kindle 顺时针横过来」看（原竖屏左侧朝上）；不习惯就用 portrait 启动项 |
| 暗点退出没反应 | 看 `/mnt/us/petdash.log` 是否有「触摸监听已启动」；没有则手动在 conf 里设 `TOUCH_DEV`（如 `/dev/input/event1`） |
| 日程显示「日程未连接」 | 没装 `lark-cli` 或未授权。跑 `lark-cli auth login --scope "calendar:calendar:readonly"`，再用 `python3 server/lark_cal.py` 自检；服务端日志会打印 `[lark_cal]` 开头的原因 |
| 插件一启动就退回主页 | 多半是 `STARTUP_CHECK` 自检没通过（连不上服务）。看 `/mnt/us/petdash.log` 里「连不上服务」那行，先修网络/地址 |
| 跑着跑着自己退出了 | 连续拉取失败达到 `MAX_FAIL_EXIT` 次的保护退出；或 Mac 端停了服务（`/state` 返回 `shutdown` 会通知 Kindle 自动退出） |
| 半夜画面不刷新 | `NIGHT_MODE` 夜间降级生效（默认 23:00–7:00 轮询 60s、兑底 30 分钟、不闪刷）。不想要就设 `NIGHT_MODE=0` |
| 宠物没有「进行中」任务 | 正常——当前确实没有活跃的 pi 会话/子代理时，宠物会显示「犯困」（深夜/清晨还有专属表情） |
| KUAL 里没有菜单 | 确认 `extensions/petdash/` 已复制到 Kindle，且 `config.xml`/`menu.json` 在其中；重进 KUAL |
| 任务状态更新慢 / 想更省电 | 调 `petdash.conf` 的 `POLL_INTERVAL`（状态实时性）和 `INTERVAL`（时钟/天气兑底），两者独立 |
| 改了代码/配置但画面没变 | Mac 服务还是旧进程。双击 `stop_server.command` 再双击 `start_server.command` |
| 停止后系统界面没回来 | 长按电源键**重启 Kindle** 即可完全恢复 |
| 画面偏移/尺寸不对 | Kindle 端会用 `fbink -e` 自动上报分辨率；若异常可在 `config.py` 手动设 `SCREEN_W/H` |

---

## 自定义宠物

宠物形象优先使用 `server/pets/` 里的 PNG（按心情命名），缺图时用内置矢量猫兜底：

| 文件 | 心情 | 触发条件 |
| --- | --- | --- |
| `happy.png` | 开心 | 有任务完成 |
| `celebrate.png` | 庆祝 | 今日完成 ≥ 3 个 |
| `focused.png` | 专注 | 有任务进行中 |
| `busy.png` | 忙碌 | 进行中 ≥ 3 个 |
| `worried.png` | 担心 | 有任务失败 |
| `sleepy.png` | 犯困 | 空闲 |
| `night.png` | 深夜 | 空闲且 23点~5点 |
| `morning.png` | 早晨 | 空闲且 5点~9点 |

<img src="./server/moods.png" width="760" alt="8 种心情">

- **AI 生成全套表情**：本机起好 hilo hub 网关后
  `python3 gen_pets.py base`（先确认长相）→ `python3 gen_pets.py all`。
  会自动裁水印、抠白底、裁边，原图备份在 `pets/_raw/`。
- **手动放图**：PNG、建议透明背景、800px 以上见方即可，自动缩放/转灰度。
  改完**无需重启服务**，Kindle 下次刷新自动生效。详见 `pets/README.txt`。
- **表情逻辑**：`render.py` 的 `decide_mood()`；**台词**：`pet_lines()`；
  **布局**：`render_landscape()` / 竖屏 `render()`，坐标按屏幕比例，改起来直观。
- 调试单张图：`python3 render.py out.png 1236 1648 78 landscape`
  （最后一个参数 `landscape` / `portrait` 选布局）
- 预览 8 种表情：`python3 test_moods.py` → 生成 `moods.png`
- 布局回归（超长文本不越界）：`python3 test_layout.py`

---

## 进阶：开机自启（可选）

新固件的自启方式因型号而异，建议先手动从 KUAL 启动跑稳后再研究。思路是把
`start.sh` 挂到 Kindle 的 upstart / cron。风险自负，出问题重启即可恢复。

> 另一种更「原生」的载体是写成 **KOReader 插件**（Lua），运行时天然独占屏幕、
> 无需停系统界面。本项目采用 FBInk 方案是为了开箱即用；如需 KOReader 插件版可再扩展。
