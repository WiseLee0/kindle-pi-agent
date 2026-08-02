#!/bin/sh
# 停止 PI 电子宠物并恢复系统界面
echo "[stop.sh] 启动 $(date '+%F %T')" >> /mnt/us/petdash.log 2>&1
PIDFILE="/tmp/petdash.pid"

# 先置停止标志，让 run.sh 自己优雅退出(会 start_ui + 恢复屏保)
touch /tmp/petdash.stop
sleep 3

# 兜底: 若进程还在则强制结束
if [ -f "$PIDFILE" ]; then
	PID="$(cat "$PIDFILE" 2>/dev/null)"
	kill "$PID" 2>/dev/null
	rm -f "$PIDFILE"
fi

# 兜底恢复系统界面 + 屏保
start lab126_gui 2>/dev/null || start framework 2>/dev/null || true
lipc-set-prop com.lab126.powerd preventScreenSaver 0 2>/dev/null

echo "PI 电子宠物已停止，系统界面已恢复"
