#!/bin/sh
# 后台启动 PI 电子宠物
echo "[start.sh] 启动 $(date '+%F %T')" >> /mnt/us/petdash.log 2>&1
DIR="$(dirname "$0")"
PIDFILE="/tmp/petdash.pid"

rm -f /tmp/petdash.stop

# 已在运行则不重复启动
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE" 2>/dev/null)" 2>/dev/null; then
	echo "宠物已在运行 (pid $(cat "$PIDFILE"))"
	exit 0
fi

# 关键: 用 setsid 脱离 KUAL 的会话/进程组。
# 否则 KUAL 退出菜单时会杀掉整个进程组，宠物刚启动就被终止并恢复系统界面(表现为直接回到主页)。
if command -v setsid >/dev/null 2>&1; then
	setsid sh "$DIR/run.sh" >> /mnt/us/petdash.log 2>&1 < /dev/null &
	PID=$!
else
	# 没有 setsid 时用双重 fork 脱离父进程
	( nohup sh "$DIR/run.sh" >> /mnt/us/petdash.log 2>&1 < /dev/null & echo $! > "$PIDFILE" ) &
	wait
	PID="$(cat "$PIDFILE" 2>/dev/null)"
fi
[ -n "$PID" ] && echo "$PID" > "$PIDFILE"
echo "PI 电子宠物已启动 (pid ${PID:-?}) 日志: /mnt/us/petdash.log"
