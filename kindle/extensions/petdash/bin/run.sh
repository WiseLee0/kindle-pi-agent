#!/bin/sh
# ============================================================
#  PI 电子宠物 - Kindle 端主循环
#  用法:
#    run.sh [portrait|landscape]        循环拉取并全屏显示(常驻)
#    run.sh once [portrait|landscape]   只拉取显示一次(测试连接用，不动系统界面)
#  不传方向时用 petdash.conf 里的 ORIENT(默认横屏)。
# ============================================================

# 无条件打点: 只要脚本被执行就会留下痕迹
echo "[run.sh] 启动 $(date '+%F %T') args=$* user=$(id -un 2>/dev/null) pwd=$(pwd)" >> /mnt/us/petdash.log 2>&1

DIR="$(dirname "$0")"
CONF="$DIR/../petdash.conf"

# 默认值(会被 petdash.conf 覆盖)
SERVER="http://192.168.138.134:8080"
INTERVAL=300
POLL_INTERVAL=15
FULL_REFRESH_EVERY=20
MODE="exclusive"
ORIENT="landscape"
# 启动前连通性自检: 连不上服务就直接退出插件, 不接管屏幕(1=开启 0=关闭)
STARTUP_CHECK=1
STARTUP_RETRY=3          # 自检重试次数
STARTUP_RETRY_WAIT=2     # 每次重试间隔(秒)
# 运行中连续拉取失败多少次就自动退出并恢复系统 (0=永不自动退出)
MAX_FAIL_EXIT=5
# 夜间降级: 深夜没人看, 拉长轮询/刷新间隔并停掉闪刷 (1=开启 0=关闭)
NIGHT_MODE=1
NIGHT_START=23           # 进入夜间的整点(含)
NIGHT_END=7              # 退出夜间的整点(不含); START>END 表示跨午夜
NIGHT_POLL_INTERVAL=60   # 夜间状态轮询间隔(秒)
NIGHT_INTERVAL=1800      # 夜间兑底刷新间隔(秒)
NIGHT_NO_FLASH=1         # 夜间不做全屏闪刷(半夜闪屏没人看, 纯耗电)
# 暗点退出: 点击「电量」区域弹出退出确认 (1=开启 0=关闭)
TOUCH_EXIT=1
TOUCH_DEV=""        # 触摸设备, 留空自动探测 (如 /dev/input/event1)
TOUCH_MAX_X=0       # 触摸原始坐标满量程, 0=与屏幕像素一致
TOUCH_MAX_Y=0
FBINK="/mnt/us/koreader/fbink"
[ -f "$CONF" ] && . "$CONF"

IMG="/tmp/petdash.png"
STOPFLAG="/tmp/petdash.stop"
# 日志放 U 盘分区，USB 连电脑就能直接看
LOG="/mnt/us/petdash.log"

# 解析参数: once / portrait / landscape (顺序不限)
ONCE=0
for a in "$@"; do
	case "$a" in
		once) ONCE=1 ;;
		portrait|landscape) ORIENT="$a" ;;
	esac
done
if [ "$ONCE" = "1" ]; then
	MODE="gentle"
	# once 模式由 KUAL 直接调用，把输出写进日志便于排查
	exec >> "/mnt/us/petdash.log" 2>&1
	echo "===== once $(date '+%Y-%m-%d %H:%M:%S') ====="
	# 网络自检
	echo "--- 网络诊断 ---"
	ifconfig wlan0 2>/dev/null | grep -E 'inet |Mask' || ip addr show wlan0 2>/dev/null | grep inet
	route -n 2>/dev/null | head -6 || ip route 2>/dev/null
	GW="$(route -n 2>/dev/null | awk '$1=="0.0.0.0"{print $2}' | head -1)"
	[ -n "$GW" ] && { ping -c1 -W2 "$GW" >/dev/null 2>&1 && echo "ping 网关 $GW: OK" || echo "ping 网关 $GW: FAIL"; }
	SRV_IP="$(echo "$SERVER" | sed 's|http://||;s|:.*||')"
	ping -c1 -W2 "$SRV_IP" >/dev/null 2>&1 && echo "ping 服务器 $SRV_IP: OK" || echo "ping 服务器 $SRV_IP: FAIL"
	echo "--- 诊断结束 ---"
fi

log() { echo "$(date '+%H:%M:%S') $*"; }

# ---- 夜间判定: 在 [NIGHT_START, NIGHT_END) 之间返回 0 ----
# START>END 视为跨午夜(如 23→7); START==END 视为全天不降级。
is_night() {
	[ "${NIGHT_MODE:-0}" = "1" ] || return 1
	HR=$(date +%H)
	HR=${HR#0}; HR=${HR:-0}
	S=${NIGHT_START:-23}; E=${NIGHT_END:-7}
	[ "$S" = "$E" ] && return 1
	if [ "$S" -gt "$E" ]; then
		[ "$HR" -ge "$S" ] || [ "$HR" -lt "$E" ]
	else
		[ "$HR" -ge "$S" ] && [ "$HR" -lt "$E" ]
	fi
}

# 后台延迟执行(脱离 KUAL 进程组)：等 KUAL 退出、主页重绘完后再画，
# 否则刚画完就被主页盖掉(看起来像"闪退")。
delayed() {
	if command -v setsid >/dev/null 2>&1; then
		setsid sh -c "$1" < /dev/null >> "$LOG" 2>&1 &
	else
		( sh -c "$1" < /dev/null >> "$LOG" 2>&1 & ) &
	fi
}

# ---- 屏幕尺寸(用 fbink 自检，失败则用默认) ----
viewWidth=""; viewHeight=""
if [ -x "$FBINK" ]; then
	FBEVAL="$("$FBINK" -e 2>&1)"
	case "$FBEVAL" in
		*viewWidth*) eval "$FBEVAL" ;;
		*) log "fbink -e 异常输出: $FBEVAL" ;;
	esac
else
	log "警告: fbink 不存在或不可执行: $FBINK"
fi
W="${viewWidth:-1236}"
H="${viewHeight:-1648}"
log "屏幕 ${W}x${H} | 方向 $ORIENT | 服务 $SERVER | 模式 $MODE | 状态轮询 ${POLL_INTERVAL}s / 兑底刷新 ${INTERVAL}s"

# ---- 系统界面 停止/恢复 (兼容不同固件) ----
UI_STOPPED=0
stop_ui() { stop lab126_gui 2>/dev/null || stop framework 2>/dev/null || true; UI_STOPPED=1; }
start_ui() { start lab126_gui 2>/dev/null || start framework 2>/dev/null || true; }

restore() {
	log "退出，恢复系统…"
	[ -n "$TOUCHPID" ] && kill "$TOUCHPID" 2>/dev/null
	# 清屏: 否则墨水屏会一直留着宠物画面, 看起来像"没退出/卡住"
	[ -x "$FBINK" ] && "$FBINK" -q -f -c 2>/dev/null
	[ "$UI_STOPPED" = "1" ] && start_ui
	lipc-set-prop com.lab126.powerd preventScreenSaver 0 2>/dev/null
	rm -f "$STOPFLAG"
	exit 0
}
trap restore INT TERM
trap '' HUP

# ---- 读取电量(多种固件兼容,失败返回空) ----
battery() {
	B="$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null)"
	[ -z "$B" ] && B="$(gasgauge-info -c 2>/dev/null | tr -dc '0-9')"
	[ -z "$B" ] && B="$(cat /sys/class/power_supply/*/capacity 2>/dev/null | head -1)"
	echo "$B" | tr -dc '0-9'
}

# ---- 拉取图片: 优先 curl，退回 wget ----
fetch() {
	BATT="$(battery)"
	URL="$SERVER/pet.png?w=$W&h=$H&o=$ORIENT${BATT:+&b=$BATT}"
	log "拉取: $URL"
	# 下载超时固定 20s: 慢网络下不至于卡死主循环
	TMO=20
	if command -v curl >/dev/null 2>&1; then
		curl -f -s -m "$TMO" "$URL" -o "$IMG.tmp"
		RC=$?
	else
		wget -q -T "$TMO" -O "$IMG.tmp" "$URL"
		RC=$?
	fi
	[ "$RC" != "0" ] && log "下载失败 rc=$RC"
	return $RC
}

# ---- 拉取任务状态指纹(几十字节): 指纹变化 = 需要立即刷新 ----
# 服务端无 /state 路由(旧版)或网络失败时输出空, 自动退化为纯定时刷新
fetch_state() {
	if command -v curl >/dev/null 2>&1; then
		curl -f -s -m 5 "$SERVER/state" 2>/dev/null
	else
		wget -q -T 5 -O - "$SERVER/state" 2>/dev/null
	fi
}

# ---- 服务连通性探测: 通=0, 不通=1 ----
# 用 /state (旧版服务无此路由也不要紧, 只要能建立 HTTP 连接就算通),
# 再退一步试 /pet.png。
ping_server() {
	for P in /state /pet.png; do
		if command -v curl >/dev/null 2>&1; then
			curl -s -m 5 -o /dev/null "$SERVER$P" && return 0
		else
			wget -q -T 5 -O /dev/null "$SERVER$P" && return 0
		fi
	done
	return 1
}

# 注意: fbink 自带字体不支持中文，提示用 ASCII
show_error() {
	[ -x "$FBINK" ] || return
	"$FBINK" -q -c 2>/dev/null
	"$FBINK" -q -mM "CANNOT REACH SERVER" 2>/dev/null
	"$FBINK" -q -m -y 2 "$SERVER" 2>/dev/null
	"$FBINK" -q -m -y 4 "Check: server running + same WiFi" 2>/dev/null
}

# ============================================================
# 暗点: 点击「时间」区域 → 弹出退出确认
#   再点一次时间区域 = 退出插件(置 STOPFLAG, 主循环 1 秒内恢复系统)
#   点屏幕其他位置   = 重绘宠物画面返回
# 靠逐事件读 evdev 解析触摸; 无触摸设备时自动禁用。
# ============================================================
DIALOG_IMG="/tmp/petdash_dialog.png"

detect_touch() {
	if [ -n "$TOUCH_DEV" ]; then echo "$TOUCH_DEV"; return; fi
	D="$(awk '/^N:/{n=tolower($0)}
		/^H:/{ if (n ~ /touch|cyttsp|zforce|atmel|pt_mt|elan|parade|goodix/) {
			for (i = 1; i <= NF; i++)
				if ($i ~ /^event[0-9]/) { print "/dev/input/" $i; exit } } }' \
		/proc/bus/input/devices 2>/dev/null)"
	[ -z "$D" ] && [ -e /dev/input/event1 ] && D="/dev/input/event1"
	echo "$D"
}

# 命中测试: 电量文字所在区域(按方向换算成竖屏帧缓冲坐标, 故意放宽一圈)
# 命中测试: 「时间」(左上角大时钟)所在区域, 按方向换算成竖屏帧缓冲坐标
# (实测触摸坐标与屏幕像素 1:1, 量程 1236x1648)
in_clock() {
	if [ "$ORIENT" = "portrait" ]; then
		# 竖屏: 不旋转, 时钟在左上角 x≈56~380 y≈59~175, 放宽一圈
		[ "$1" -lt $((W * 42 / 100)) ] && [ "$2" -lt $((H * 15 / 100)) ]
	else
		# 横屏(画面逆时针转 90° 塞进竖屏帧缓冲): 时钟落到帧缓冲左下角
		# x≈64~181 y≈1297~1591; 上限收在 23% 以避开右侧的「电量」
		[ "$1" -lt $((W * 23 / 100)) ] && [ "$2" -gt $((H * 72 / 100)) ]
	fi
}

show_exit_dialog() {
	if [ ! -s "$DIALOG_IMG" ]; then
		U="$SERVER/exit_dialog.png?w=$W&h=$H&o=$ORIENT"
		if command -v curl >/dev/null 2>&1; then
			curl -f -s -m 10 "$U" -o "$DIALOG_IMG" 2>/dev/null
		else
			wget -q -T 10 -O "$DIALOG_IMG" "$U" 2>/dev/null
		fi
	fi
	if [ -s "$DIALOG_IMG" ]; then
		"$FBINK" -q -g file="$DIALOG_IMG" 2>/dev/null
	else
		# 服务器不可达时的 ASCII 兜底(fbink 自带字体不支持中文)
		"$FBINK" -q -c 2>/dev/null
		"$FBINK" -q -mM "EXIT PET?" 2>/dev/null
		"$FBINK" -q -m -y 2 "Tap clock again = EXIT" 2>/dev/null
		"$FBINK" -q -m -y 3 "Tap elsewhere = back" 2>/dev/null
	fi
}

touch_monitor() {
	MAXX="$TOUCH_MAX_X"; [ "$MAXX" -gt 0 ] 2>/dev/null || MAXX="$W"
	MAXY="$TOUCH_MAX_Y"; [ "$MAXY" -gt 0 ] 2>/dev/null || MAXY="$H"
	STATE="idle"; TX=""; TY=""; REL=0
	# input_event(32 位 ARM, 16 字节): timeval(8) + type(2) + code(2) + value(4)
	# od 按 uint16 输出: $1~$4=时间戳 $5=type $6=code $7/$8=value 低/高 16 位
	#
	# 为什么逐事件 dd 读, 而不是 `od/hexdump 设备 | while read`:
	#   1) 两者输出到管道都是块缓冲(4KB), 触摸事件太少凑不满缓冲区,
	#      循环永远收不到数据(实测: fifo 写端不关时嗂 6 个事件 -> 输出 0 行);
	#   2) busybox hexdump 的 `8/1 ""`(跳过时间戳)有 bug, 字段整体错位,
	#      读到的是时间戳而非 type/code, case 分支永远匹配不上。
	# 以上两个 bug 叠加 = 旧版暗点退出完全失效(点哪儿都没反应)。
	# dd 每次只取 16 字节, od 随进程退出必定 flush, 两个坑都绕开了。
	exec 4< "$TDEV" || return
	while kill -0 "$MAINPID" 2>/dev/null; do
		ev="$(dd bs=16 count=1 <&4 2>/dev/null | od -An -tu2)"
		[ -n "$ev" ] || continue
		set -- $ev
		[ -n "$8" ] || continue
		T="$5"; C="$6"; V=$(( $7 + $8 * 65536 ))
		case "$T $C" in
			"3 53"|"3 0") TX="$V" ;;   # ABS_MT_POSITION_X / ABS_X
			"3 54"|"3 1") TY="$V" ;;   # ABS_MT_POSITION_Y / ABS_Y
			"1 330") [ "$V" = "0" ] && REL=1 ;;          # BTN_TOUCH 抬起
			"3 57") [ "$V" = "4294967295" ] && REL=1 ;;  # TRACKING_ID = -1 结束
		esac
		[ "$REL" = "1" ] || continue
		REL=0
		[ -n "$TX" ] && [ -n "$TY" ] || continue
		X=$((TX * W / MAXX)); Y=$((TY * H / MAXY))
		if [ "$STATE" = "idle" ]; then
			if in_clock "$X" "$Y"; then
				log "[暗点] 命中时间区域($X,$Y), 弹出退出确认"
				show_exit_dialog
				STATE="confirm"
			fi
		else
			STATE="idle"
			if in_clock "$X" "$Y"; then
				log "[暗点] 确认退出"
				touch "$STOPFLAG"
				exit 0
			fi
			log "[暗点] 取消, 重绘画面"
			[ -s "$IMG" ] && "$FBINK" -q -f -g file="$IMG" 2>/dev/null
		fi
	done
}

# ============================================================
# 启动自检: 连不上服务就直接退出插件
#   此时还没有 stop_ui / 没接管屏幕, 所以退出后仍是正常的 Kindle 主页,
#   只在主页上闪一条 ASCII 提示, 不会卡在插件页面。
# ============================================================
if [ "${STARTUP_CHECK:-1}" = "1" ] && [ "$ONCE" != "1" ]; then
	OK=0
	i=1
	while [ "$i" -le "${STARTUP_RETRY:-3}" ]; do
		if ping_server; then OK=1; break; fi
		log "启动自检: 第 $i 次连接失败 ($SERVER)"
		i=$((i + 1))
		[ "$i" -le "${STARTUP_RETRY:-3}" ] && sleep "${STARTUP_RETRY_WAIT:-2}"
	done
	if [ "$OK" != "1" ]; then
		log "启动自检失败: 连不上 $SERVER, 直接退出插件(未接管屏幕)"
		if [ -x "$FBINK" ]; then
			# 等 KUAL 退出、主页重绘完再提示, 免得被主页盖掉
			delayed "sleep 4; '$FBINK' -q -mM 'CANNOT REACH SERVER'; '$FBINK' -q -m -y 2 '$SERVER'; '$FBINK' -q -m -y 3 'PET NOT STARTED'; sleep 4; '$FBINK' -q -f -c"
		fi
		rm -f /tmp/petdash.pid
		exit 1
	fi
	log "启动自检通过: $SERVER 可达"
fi

# ---- 阻止休眠/屏保 ----
lipc-set-prop com.lab126.powerd preventScreenSaver 1 2>/dev/null

# ---- 独占模式: 暂停系统界面，接管屏幕 ----
if [ "$MODE" = "exclusive" ]; then
	stop_ui
	sleep 2
	[ -x "$FBINK" ] && "$FBINK" -q -c 2>/dev/null
fi

rm -f "$STOPFLAG"

# ---- once 模式: 取图后后台延迟 4 秒再画(盖在主页上)，然后退出 ----
if [ "$ONCE" = "1" ]; then
	if [ ! -x "$FBINK" ]; then
		log "错误: 找不到 fbink: $FBINK (请检查 petdash.conf 的 FBINK 路径)"
		exit 1
	fi
	if fetch && [ -s "$IMG.tmp" ]; then
		mv "$IMG.tmp" "$IMG"
		log "取图成功，4 秒后显示"
		delayed "sleep 4; '$FBINK' -g file='$IMG' || '$FBINK' -q -mM 'FBINK DRAW FAILED'"
	else
		log "拉取失败: $SERVER"
		delayed "sleep 4; '$FBINK' -q -mM 'CANNOT REACH SERVER'; '$FBINK' -q -m -y 2 '$SERVER'"
	fi
	exit 0
fi

# ---- 暗点触摸监听(点击电量 → 退出确认) ----
TOUCHPID=""
MAINPID=$$
if [ "${TOUCH_EXIT:-1}" = "1" ] && [ -x "$FBINK" ]; then
	TDEV="$(detect_touch)"
	if [ -n "$TDEV" ] && [ -e "$TDEV" ]; then
		rm -f "$DIALOG_IMG"
		touch_monitor &
		TOUCHPID=$!
		log "触摸监听已启动: $TDEV (暗点: 点击时间区域弹出退出确认)"
	else
		log "未找到触摸设备, 暗点退出功能不可用"
	fi
fi

# ---- 主循环 ----
# 刷新策略:
#   每 POLL_INTERVAL 秒轻量轮询一次 /state 任务状态指纹;
#   指纹变了        -> 立即拉图刷屏(agent 任务状态变更);
#   指纹没变        -> 距上次刷屏满 INTERVAL 秒才兑底刷一次(更新时钟/天气/电量);
#   上次刷屏失败过 -> 一旦服务器可达(/state 有响应)立即重试。
#   夜间(NIGHT_START~NIGHT_END) -> 轮询/兑底间隔换成 NIGHT_* 那组, 且不闪刷。
N=0
LAST_STATE=""
LAST_DRAW=0
NEED_RETRY=0
FAILS=0
WAS_NIGHT=-1
while true; do
	NOW="$(date +%s)"

	# 每轮重算生效间隔: 夜间降频, 白天恢复
	if is_night; then
		CUR_POLL="${NIGHT_POLL_INTERVAL:-60}"
		CUR_INTERVAL="${NIGHT_INTERVAL:-1800}"
		IS_NIGHT=1
	else
		CUR_POLL="$POLL_INTERVAL"
		CUR_INTERVAL="$INTERVAL"
		IS_NIGHT=0
	fi
	if [ "$IS_NIGHT" != "$WAS_NIGHT" ]; then
		[ "$IS_NIGHT" = "1" ] \
			&& log "进入夜间模式: 轮询 ${CUR_POLL}s / 兑底 ${CUR_INTERVAL}s$([ "${NIGHT_NO_FLASH:-1}" = 1 ] && echo ' / 不闪刷')" \
			|| log "退出夜间模式: 轮询 ${CUR_POLL}s / 兑底 ${CUR_INTERVAL}s"
		# 天亮那一刻立刻刷一次, 免得白天开头还挂着半小时前的画面
		[ "$WAS_NIGHT" != "-1" ] && [ "$IS_NIGHT" = "0" ] && LAST_DRAW=0
		WAS_NIGHT="$IS_NIGHT"
	fi

	STATE="$(fetch_state)"

	# 服务端正在停止(stop_server.command): 自动退出插件并恢复系统
	if [ "$STATE" = "shutdown" ]; then
		log "服务器已停止, 自动退出插件"
		restore
	fi

	DRAW=0; WHY=""
	if [ -n "$STATE" ] && [ "$STATE" != "$LAST_STATE" ]; then
		DRAW=1; WHY="状态变更"
	elif [ "$NEED_RETRY" = "1" ] && [ -n "$STATE" ]; then
		DRAW=1; WHY="恢复重试"
	elif [ $((NOW - LAST_DRAW)) -ge "$CUR_INTERVAL" ]; then
		DRAW=1; WHY="定时"
	fi

	if [ "$DRAW" = "1" ]; then
		if fetch && [ -s "$IMG.tmp" ]; then
			mv "$IMG.tmp" "$IMG"
			# 平时用快刷；每 FULL_REFRESH_EVERY 次全屏闪刷一下清残影
			# 夜间不闪刷: 半夜没人看, 全刷只是白闪一下 + 多耗一次电
			FLASH=""
			if [ "${FULL_REFRESH_EVERY:-0}" -gt 0 ] 2>/dev/null; then
				if [ $((N % FULL_REFRESH_EVERY)) = 0 ]; then FLASH="-f"; fi
			fi
			[ "$IS_NIGHT" = "1" ] && [ "${NIGHT_NO_FLASH:-1}" = "1" ] && FLASH=""
			[ -x "$FBINK" ] && DRAWERR="$("$FBINK" -q $FLASH -g file="$IMG" 2>&1)"
			N=$((N + 1))
			LAST_DRAW="$(date +%s)"
			NEED_RETRY=0
			FAILS=0
			[ -n "$STATE" ] && LAST_STATE="$STATE"
			# -q 下正常应无任何输出; 有输出就是画图失败(如 fbink 是不支持图片的
			# 精简版), 必须记进日志 —— 否则屏幕白着而日志还报"已刷新"
			if [ -n "$DRAWERR" ]; then
				log "画图失败! FBINK=$FBINK : $DRAWERR"
			else
				log "已刷新[$WHY]${FLASH:+ (全刷)}"
			fi
		else
			FAILS=$((FAILS + 1))
			log "拉取失败($FAILS): $SERVER"
			# 连续失败太多次 = 服务基本没了, 自动退出并恢复系统, 不卡在插件页面
			if [ "${MAX_FAIL_EXIT:-0}" -gt 0 ] 2>/dev/null && [ "$FAILS" -ge "$MAX_FAIL_EXIT" ]; then
				log "连续 $FAILS 次连不上服务, 自动退出插件"
				[ -x "$FBINK" ] && { "$FBINK" -q -c 2>/dev/null; "$FBINK" -q -mM "SERVER LOST - EXITING" 2>/dev/null; sleep 2; }
				restore
			fi
			show_error
			# 记录时间避免每轮狂闪 error 屏; 服务恢复后由 NEED_RETRY 立即重画
			LAST_DRAW="$(date +%s)"
			NEED_RETRY=1
		fi
	fi

	# 分段睡眠(1 秒步进)，便于被 stop.sh 及时打断
	i=0
	while [ "$i" -lt "$CUR_POLL" ]; do
		sleep 1
		i=$((i + 1))
		[ -f "$STOPFLAG" ] && restore
	done
done
