#!/bin/sh
# ============================================================
#  PI 电子宠物 - Kindle 端主循环
#  用法:
#    run.sh          循环拉取并全屏显示(常驻)
#    run.sh once     只拉取显示一次(测试连接用，不动系统界面)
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
FBINK="/mnt/us/koreader/fbink"
[ -f "$CONF" ] && . "$CONF"

IMG="/tmp/petdash.png"
STOPFLAG="/tmp/petdash.stop"
# 日志放 U 盘分区，USB 连电脑就能直接看
LOG="/mnt/us/petdash.log"

ONCE=0
if [ "$1" = "once" ]; then
	ONCE=1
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
log "屏幕 ${W}x${H} | 服务 $SERVER | 模式 $MODE | 状态轮询 ${POLL_INTERVAL}s / 兑底刷新 ${INTERVAL}s"

# ---- 系统界面 停止/恢复 (兼容不同固件) ----
UI_STOPPED=0
stop_ui() { stop lab126_gui 2>/dev/null || stop framework 2>/dev/null || true; UI_STOPPED=1; }
start_ui() { start lab126_gui 2>/dev/null || start framework 2>/dev/null || true; }

restore() {
	log "退出，恢复系统…"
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
	URL="$SERVER/pet.png?w=$W&h=$H${BATT:+&b=$BATT}"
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

# 注意: fbink 自带字体不支持中文，提示用 ASCII
show_error() {
	[ -x "$FBINK" ] || return
	"$FBINK" -q -c 2>/dev/null
	"$FBINK" -q -mM "CANNOT REACH SERVER" 2>/dev/null
	"$FBINK" -q -m -y 2 "$SERVER" 2>/dev/null
	"$FBINK" -q -m -y 4 "Check: server running + same WiFi" 2>/dev/null
}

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

# ---- 主循环 ----
# 刷新策略:
#   每 POLL_INTERVAL 秒轻量轮询一次 /state 任务状态指纹;
#   指纹变了        -> 立即拉图刷屏(agent 任务状态变更);
#   指纹没变        -> 距上次刷屏满 INTERVAL 秒才兑底刷一次(更新时钟/天气/电量);
#   上次刷屏失败过 -> 一旦服务器可达(/state 有响应)立即重试。
N=0
LAST_STATE=""
LAST_DRAW=0
NEED_RETRY=0
while true; do
	NOW="$(date +%s)"
	STATE="$(fetch_state)"

	DRAW=0; WHY=""
	if [ -n "$STATE" ] && [ "$STATE" != "$LAST_STATE" ]; then
		DRAW=1; WHY="状态变更"
	elif [ "$NEED_RETRY" = "1" ] && [ -n "$STATE" ]; then
		DRAW=1; WHY="恢复重试"
	elif [ $((NOW - LAST_DRAW)) -ge "$INTERVAL" ]; then
		DRAW=1; WHY="定时"
	fi

	if [ "$DRAW" = "1" ]; then
		if fetch && [ -s "$IMG.tmp" ]; then
			mv "$IMG.tmp" "$IMG"
			# 平时用快刷；每 FULL_REFRESH_EVERY 次全屏闪刷一下清残影
			FLASH=""
			if [ "${FULL_REFRESH_EVERY:-0}" -gt 0 ] 2>/dev/null; then
				if [ $((N % FULL_REFRESH_EVERY)) = 0 ]; then FLASH="-f"; fi
			fi
			[ -x "$FBINK" ] && "$FBINK" -q $FLASH -g file="$IMG" 2>/dev/null
			N=$((N + 1))
			LAST_DRAW="$(date +%s)"
			NEED_RETRY=0
			[ -n "$STATE" ] && LAST_STATE="$STATE"
			log "已刷新[$WHY]${FLASH:+ (全刷)}"
		else
			log "拉取失败: $SERVER"
			show_error
			# 记录时间避免每轮狂闪 error 屏; 服务恢复后由 NEED_RETRY 立即重画
			LAST_DRAW="$(date +%s)"
			NEED_RETRY=1
		fi
	fi

	# 分段睡眠(1 秒步进)，便于被 stop.sh 及时打断
	i=0
	while [ "$i" -lt "$POLL_INTERVAL" ]; do
		sleep 1
		i=$((i + 1))
		[ -f "$STOPFLAG" ] && restore
	done
done
