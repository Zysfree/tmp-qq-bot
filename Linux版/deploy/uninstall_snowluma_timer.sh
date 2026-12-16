#!/usr/bin/env bash
# -*- coding: utf-8 -*-
# uninstall_snowluma_timer.sh — 卸载 SnowLuma 每日定时重启（snowluma-restart.timer / .service）。
#
# 只做这些事：停用并删除 /etc/systemd/system/snowluma-restart.timer 与 snowluma-restart.service，
#             systemctl daemon-reload，reset-failed。
# 不会：结束任何 SnowLuma 进程、删除 SnowLuma、删除机器人、改 /opt/tmp-bot 里任何文件。
# 运行产物（deploy/snowluma_path.txt、snowluma_restart.log 等）保留，需要的话手动删。
#
# 用法：sudo bash deploy/uninstall_snowluma_timer.sh

set -euo pipefail

SCRIPT_DIR="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
UNIT_DIR="${SNOWLUMA_UNIT_DIR:-/etc/systemd/system}"
DRY_RUN=0

for _arg in "$@"; do
  case "$_arg" in
    --dry-run|--dryrun) DRY_RUN=1 ;;
    -h|--help)
      echo "用法：sudo bash deploy/uninstall_snowluma_timer.sh [--dry-run]"
      echo "停用并删除 snowluma-restart.timer / snowluma-restart.service，不删 SnowLuma、机器人或运行日志。"
      exit 0 ;;
    *) echo "错误：未知参数：$_arg" >&2; exit 2 ;;
  esac
done

if ((DRY_RUN == 1)); then
  echo "dry-run：将执行（不实际执行）："
  echo "  systemctl disable --now snowluma-restart.timer"
  echo "  systemctl stop snowluma-restart.service"
  echo "  rm -f $UNIT_DIR/snowluma-restart.timer $UNIT_DIR/snowluma-restart.service"
  echo "  systemctl daemon-reload && systemctl reset-failed snowluma-restart.service snowluma-restart.timer"
  exit 0
fi

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  echo "错误：需要 root 权限。请用：sudo bash $0" >&2
  exit 1
fi
if ! command -v systemctl >/dev/null 2>&1; then
  echo "错误：找不到 systemctl。若不是 systemd 系统，请确认没有用手动 crontab 添加过重启任务（本脚本不管理 cron）。" >&2
  exit 1
fi

# 先停 timer，避免卸载过程中恰好触发
systemctl disable --now snowluma-restart.timer 2>/dev/null || true
# 如果恰好有一次 oneshot 正在跑：它由 KillMode=process 约束，systemd 只会结束脚本主进程；
# 已拉起的 SnowLuma 不会被本脚本结束。
systemctl stop snowluma-restart.service 2>/dev/null || true

rm -f "$UNIT_DIR/snowluma-restart.timer" "$UNIT_DIR/snowluma-restart.service"
systemctl daemon-reload
systemctl reset-failed snowluma-restart.service snowluma-restart.timer 2>/dev/null || true

echo "已卸载 SnowLuma 每日定时重启："
echo "  $UNIT_DIR/snowluma-restart.timer（已停用并删除）"
echo "  $UNIT_DIR/snowluma-restart.service（已删除）"
echo "SnowLuma 进程、SnowLuma 本体和机器人均未改动；运行产物（$SCRIPT_DIR/snowluma_restart.log、$SCRIPT_DIR/snowluma_path.txt 等）保留。"
echo "如需恢复：重新运行 sudo bash deploy/install_snowluma_timer.sh ...（见 README.md 第 8 节）"
