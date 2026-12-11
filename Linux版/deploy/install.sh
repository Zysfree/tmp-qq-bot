#!/usr/bin/env bash
# 一键安装脚本（Debian / Ubuntu）。用法（root 执行）：
#   cd /opt/tmp-bot && sudo bash deploy/install.sh
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"
echo "==> 安装目录: $APP_DIR"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "请用 root 运行：sudo bash deploy/install.sh" >&2
  exit 1
fi

echo "==> 安装系统依赖（python3 / venv / 中文字体）"
apt-get update
apt-get install -y python3 python3-venv python3-pip tzdata fontconfig fonts-noto-cjk

if ! fc-list :lang=zh 2>/dev/null | head -n1 | grep -q .; then
  echo "警告：未检测到中文字体，请安装 fonts-noto-cjk，否则中文会变方块" >&2
fi

echo "==> 创建虚拟环境并安装 Python 依赖"
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -U pip
pip install -r requirements.txt

if [[ ! -f config.json ]]; then
  cp config.example.json config.json
  echo "==> 已根据 config.example.json 生成 config.json，请填写 ws_url / access_token / group_whitelist"
fi
chmod 600 config.json
chmod -R u+rwX data

echo "==> 安装 systemd 服务（按实际目录改写 WorkingDirectory / ExecStart）"
sed "s|/opt/tmp-bot|$APP_DIR|g" deploy/tmp-bot.service > /etc/systemd/system/tmp-bot.service
systemctl daemon-reload
systemctl enable tmp-bot

echo "==> 字体自检"
if ! .venv/bin/python -c 'from heatmap import _font; f = _font(20); p = getattr(f, "path", None); print("字体:", p or "Pillow 默认位图字体（中文会变方块！）"); raise SystemExit(0 if p else 1)'; then
  echo "警告：字体自检失败，请确认已安装 fonts-noto-cjk" >&2
fi

echo "==> 安装完成。下一步："
echo "    1. 编辑 $APP_DIR/config.json 填 ws_url / access_token / group_whitelist"
echo "    2. 自检：cd $APP_DIR && .venv/bin/python bot.py --check"
echo "    3. 启动：systemctl start tmp-bot && journalctl -u tmp-bot -f"
