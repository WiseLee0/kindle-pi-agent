#!/bin/sh
# 后台启动 PI 电子宠物。可选参数: portrait / landscape (不传用 petdash.conf 的 ORIENT)
echo "[start.sh] 启动 $(date '+%F %T') args=$*" >> /mnt/us/petdash.log 2>&1
DIR="$(dirname "$0")"
PIDFILE="/tmp/petdash.pid"

rm -f /tmp/petdash.stop

# ---- 启动前先探一下服务: 连不上就不启动(避免卡在插件页面) ----
CONF="$DIR/../petdash.conf"
SERVER="http://192.168.138.134:8080"
STARTUP_CHECK=1
[ -f "$CONF" ] && . "$CONF"
if [ "${STARTUP_CHECK:-1}" = "1" ]; then
	OK=0
	for P in /state /pet.png; do
		if command -v curl >/dev/null 2>&1; then
			curl -s -m 5 -o /dev/null "$SERVER$P" && { OK=1; break; }
		else
			wget -q -T 5 -O /dev/null "$SERVER$P" && { OK=1; break; }
		fi
	done
	if [ "$OK" != "1" ]; then
		echo "连不上服务 $SERVER，已取消启动" | tee -a /mnt/us/petdash.log
		exit 1
	fi
fi

# 已在运行则不重复启动
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE" 2>/dev/null)" 2>/dev/null; then
	echo "宠物已在运行 (pid $(cat "$PIDFILE"))"
	exit 0
fi

# 关键: 用 setsid 脱离 KUAL 的会话/进程组。
# 否则 KUAL 退出菜单时会杀掉整个进程组，宠物刚启动就被终止并恢复系统界面(表现为直接回到主页)。
if command -v setsid >/dev/null 2>&1; then
	setsid sh "$DIR/run.sh" "$@" >> /mnt/us/petdash.log 2>&1 < /dev/null &
	PID=$!
else
	# 没有 setsid 时用双重 fork 脱离父进程
	( nohup sh "$DIR/run.sh" "$@" >> /mnt/us/petdash.log 2>&1 < /dev/null & echo $! > "$PIDFILE" ) &
	wait
	PID="$(cat "$PIDFILE" 2>/dev/null)"
fi
[ -n "$PID" ] && echo "$PID" > "$PIDFILE"
echo "PI 电子宠物已启动 (pid ${PID:-?}) 日志: /mnt/us/petdash.log"
