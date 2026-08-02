#!/bin/bash
# 一键把 Kindle 端扩展部署到已连接的 Kindle
set -e
SRC="$(cd "$(dirname "$0")" && pwd)/kindle/extensions/petdash"
KINDLE="/Volumes/Kindle"

if [ ! -d "$KINDLE/extensions" ]; then
	echo "✗ 未检测到 Kindle。"
	echo "  请用 USB 线连接 Kindle，确认在访达里能看到名为 'Kindle' 的磁盘。"
	exit 1
fi

echo "→ 部署 petdash 扩展到 $KINDLE/extensions/ …"
rm -rf "$KINDLE/extensions/petdash"
cp -R "$SRC" "$KINDLE/extensions/petdash"
chmod +x "$KINDLE/extensions/petdash/bin/"*.sh 2>/dev/null || true

echo "✓ 部署完成！"
echo
echo "下一步："
echo "  1. 在访达里点「推出」Kindle（安全弹出），再拔 USB"
echo "  2. Kindle 上打开 KUAL，能看到菜单项 'PI 电子宠物'"
echo "  3. 先点【↻ 刷新一次】测试能否连上电脑"
echo "  4. 没问题就点【▶ 启动宠物】常驻显示"
echo
echo "注意：请确保电脑端服务已启动(双击 start_server.command)，且 Kindle 与电脑同一 WiFi。"
