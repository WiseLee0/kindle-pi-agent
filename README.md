# 🐱 PI 电子宠物 · Kindle 版

把越狱 Kindle 变成一只桌面电子宠物：显示**时间、天气预报**，并实时反映你的
**PI Agent 任务状态**——哪些任务在进行中、哪些已完成、哪些被取消了。宠物还会
根据任务情况变换表情。

![预览](./server/pet_preview.png)

> 上图为真实渲染效果（1236×1648，墨水屏灰度）。宠物心情：😺开心 / 🙀专注 / 😿担心 / 😴犯困。

---

## 工作原理

```
┌──────────── 你的 Mac ────────────┐          ┌──────── Kindle ────────┐
│  pi_status.py  读取 PI 任务状态   │          │  run.sh 循环:           │
│    ├ async 运行目录 (进行中/完成) │   WiFi   │   1. curl 拉 pet.png     │
│    ├ run-history.jsonl (历史)     │ ───────► │   2. fbink 全屏显示      │
│    └ sessions/*.jsonl (活跃会话)  │  HTTP    │   3. sleep 后重复        │
│  weather.py    open-meteo 天气    │          │                         │
│  render.py     Pillow 画成 PNG    │          │  打包为 KUAL 菜单项      │
│  server.py     :8080 提供 /pet.png│          │                         │
└───────────────────────────────────┘          └─────────────────────────┘
```

**为什么这样设计？** Kindle 墨水屏画复杂图形能力弱，所以把渲染放在 Mac 上用
Pillow 完成，Kindle 只负责「拉图 + 显示」，简单可靠、宠物形象也更精致。

**PI 任务状态从哪来？**（全部本地读取，不联网、不上传）

| 数据源 | 路径 | 反映 |
| --- | --- | --- |
| Async 子代理运行 | `$TMPDIR/pi-subagents-*/async-subagent-runs/*/status.json` | 进行中 / 完成 / 取消(失败、中止、超时) |
| 运行历史 | `~/.pi/agent/run-history.jsonl` | 最近完成的子代理 |
| 会话文件 | `~/.pi/agent/sessions/*/*.jsonl` | 你当前正在进行的对话 |

---

## 目录结构

```
kindle-pet/
├── start_server.command       ← Mac：双击启动服务
├── deploy_to_kindle.sh        ← Mac：一键部署到已连接的 Kindle
├── server/                    ← Mac 端 (Python)
│   ├── config.py                配置（城市、屏幕、间隔…）
│   ├── pi_status.py             读取 PI 任务状态
│   ├── weather.py               天气获取
│   ├── render.py                渲染宠物 PNG
│   ├── server.py                HTTP 服务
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
记下这个地址。浏览器打开 `http://127.0.0.1:8080/pet.png` 可预览宠物画面。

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
2. 先点 **↻ 刷新一次** —— 能看到宠物画面说明连接成功
3. 再点 **▶ 启动宠物** —— 全屏常驻，之后每 **15 秒** 自动刷新一次
4. 想退出时，KUAL → **■ 停止 / 恢复系统界面**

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

### 改刷新间隔 / 显示模式
编辑 `kindle/extensions/petdash/petdash.conf`：
```sh
INTERVAL=15            # 刷新间隔(秒)，当前为 15s 快刷
FULL_REFRESH_EVERY=20  # 每 20 次全屏闪刷一次清残影(≈ 5 分钟)，0 = 从不全刷
MODE="exclusive"       # exclusive=独占全屏(推荐) / gentle=温和(不停系统UI)
```
- **15s 快刷的代价**：状态几乎实时，但更费电、屏幕重绘更频繁。想省电把
  `INTERVAL` 改大即可(如 180 / 300)；拉取超时会自动跟着间隔调整，不会堆叠。
- **exclusive（独占）**：暂停系统界面，宠物稳定常驻。停止时或**重启 Kindle** 即恢复。
- **gentle（温和）**：不动系统界面，零风险，但画面可能被系统偶尔重绘覆盖。

---

## 让 Mac 服务常驻后台

推荐双击项目根目录的 `start_server.command` / `stop_server.command`（用 PID 文件
加端口监听双重判断，不会重复启动，也不会停不掉）。手动做法：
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
| 宠物没有「进行中」任务 | 正常——当前确实没有活跃的 pi 会话/子代理时，宠物会显示「犯困」 |
| KUAL 里没有菜单 | 确认 `extensions/petdash/` 已复制到 Kindle，且 `config.xml`/`menu.json` 在其中；重进 KUAL |
| 屏幕闪得太频繁 / 耗电快 | 当前默认 15s 刷一次。把 `petdash.conf` 的 `INTERVAL` 改大(如 180)，或把 `FULL_REFRESH_EVERY` 改大/设为 0 减少全屏闪刷 |
| 改了代码/配置但画面没变 | Mac 服务还是旧进程。双击 `stop_server.command` 再双击 `start_server.command` |
| 停止后系统界面没回来 | 长按电源键**重启 Kindle** 即可完全恢复 |
| 画面偏移/尺寸不对 | Kindle 端会用 `fbink -e` 自动上报分辨率；若异常可在 `config.py` 手动设 `SCREEN_W/H` |

---

## 自定义宠物

- **表情逻辑**：`server/render.py` 的 `decide_mood()`（哪种状态→哪种表情）
- **宠物台词**：`render.py` 的 `pet_lines()`
- **任务状态图标**：`render.py` 的 `draw_status_icon()`（进行中=时钟 / 已完成=勾 / 已取消=叉）
- **宠物长相**：`render.py` 的 `draw_pet()`（纯 Pillow 矢量绘制，可改成别的动物）
- **布局**：`render.py` 的 `render()`，所有坐标按屏幕比例，改起来很直观
- 调试单张图：`python3 render.py out.png 1236 1648`
- 验证 4 种表情：`python3 test_moods.py` → 生成 `moods.png`

---

## 进阶：开机自启（可选）

新固件的自启方式因型号而异，建议先手动从 KUAL 启动跑稳后再研究。思路是把
`start.sh` 挂到 Kindle 的 upstart / cron。风险自负，出问题重启即可恢复。

> 另一种更「原生」的载体是写成 **KOReader 插件**（Lua），运行时天然独占屏幕、
> 无需停系统界面。本项目采用 FBInk 方案是为了开箱即用；如需 KOReader 插件版可再扩展。
