#!/bin/sh
# 双击本文件即可启动 PI 电子宠物服务(Mac 端)，服务在后台运行，关闭窗口不影响
# 首次双击若被 macOS 拦截: 右键 → 打开，或在"系统设置-隐私与安全性"里允许
cd "$(dirname "$0")/server" || exit 1

PIDFILE="/tmp/petsrv.pid"
LOG="/tmp/petsrv.log"
PORT="${PET_PORT:-8080}"

# 注意: macOS 上 /usr/bin/python3 运行后进程名会变成 "Python"，
# 用 pgrep -f "python3 server.py" 是匹配不到的(会误判"未运行"从而重复启动)，
# 所以这里用 PID 文件 + 端口监听双重判断。
running_pid() {
	if [ -f "$PIDFILE" ]; then
		P="$(cat "$PIDFILE" 2>/dev/null)"
		if [ -n "$P" ] && kill -0 "$P" 2>/dev/null; then
			echo "$P"
			return 0
		fi
	fi
	lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -1
}

PID="$(running_pid)"
if [ -n "$PID" ]; then
	echo "PI 电子宠物服务已经在运行中 (PID $PID)，无需重复启动。"
	echo "改了代码/配置要生效: 先双击 stop_server.command 再启动。"
	echo "日志文件: $LOG"
	exit 0
fi

echo "正在启动 PI 电子宠物服务…（后台运行，可关闭本窗口）"
nohup /usr/bin/python3 server.py > "$LOG" 2>&1 &
echo $! > "$PIDFILE"

sleep 2
PID="$(running_pid)"
if [ -n "$PID" ]; then
	echo "✅ 服务已在后台启动成功！(PID $PID, 端口 $PORT)"
	grep -m1 "局域网" "$LOG" 2>/dev/null
	echo "日志文件: $LOG"
	echo "如需停止服务，请双击 stop_server.command"
else
	rm -f "$PIDFILE"
	echo "❌ 启动失败，请查看日志: $LOG"
	tail -20 "$LOG"
fi
