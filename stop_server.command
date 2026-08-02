#!/bin/sh
# 双击本文件即可停止 PI 电子宠物服务(Mac 端)

PIDFILE="/tmp/petsrv.pid"
PORT="${PET_PORT:-8080}"

# 先认 PID 文件，其次认"谁在监听 8080"。
# (不能用 pgrep -f "python3 server.py": macOS 上进程名会变成 Python，匹配不到)
PID=""
if [ -f "$PIDFILE" ]; then
	P="$(cat "$PIDFILE" 2>/dev/null)"
	[ -n "$P" ] && kill -0 "$P" 2>/dev/null && PID="$P"
fi
[ -z "$PID" ] && PID="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -1)"

if [ -z "$PID" ]; then
	rm -f "$PIDFILE"
	echo "服务当前没有在运行。"
	exit 0
fi

kill "$PID" 2>/dev/null
i=0
while kill -0 "$PID" 2>/dev/null && [ "$i" -lt 5 ]; do
	sleep 1
	i=$((i + 1))
done
if kill -0 "$PID" 2>/dev/null; then
	kill -9 "$PID" 2>/dev/null
	echo "⚠️  进程没有优雅退出，已强制结束 (PID $PID)。"
fi
rm -f "$PIDFILE"
echo "✅ PI 电子宠物服务已停止 (PID $PID)。"
