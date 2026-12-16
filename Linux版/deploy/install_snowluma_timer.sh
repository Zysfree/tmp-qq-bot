#!/usr/bin/env bash
# -*- coding: utf-8 -*-
# install_snowluma_timer.sh — 安装/覆盖 snowluma-restart.service + snowluma-restart.timer
#                            让 Linux 每天 02:00（本地时区）重启一次 SnowLuma。
#
# 两种模式（二选一）：
#   1) 脚本模式（默认）：SnowLuma 不由 systemd 托管（手动启动 / 面板 / pm2 / 其他）。
#      service 执行 deploy/snowluma_restart.sh，由它结束旧进程并重新拉起。
#      需要 --install-dir 指向含 index.mjs 的 SnowLuma 目录。
#   2) 托管器模式：SnowLuma 本身就是 systemd 服务（先 `systemctl list-units | grep -i snow` 查名字）。
#      用 --service-unit snowluma.service：service 执行 systemctl restart <unit>，不碰进程树。
#
# 用法：
#   sudo bash deploy/install_snowluma_timer.sh --app-dir /opt/tmp-bot --install-dir /opt/SnowLuma
#   sudo bash deploy/install_snowluma_timer.sh --service-unit snowluma.service
#   sudo bash deploy/install_snowluma_timer.sh --app-dir /opt/tmp-bot --install-dir /opt/SnowLuma --at 03:30
#   bash deploy/install_snowluma_timer.sh ... --dry-run     # 只打印，不写文件、不改 systemd
#
# 不传 --app-dir 时，自动取本脚本所在目录的上一级（即 Linux版 / /opt/tmp-bot）。
# 不传 --install-dir 时，依次取 deploy/snowluma_path.txt 第一行、/opt/SnowLuma。

set -euo pipefail

SCRIPT_DIR="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
UNIT_DIR="${SNOWLUMA_UNIT_DIR:-/etc/systemd/system}"

APP_DIR=""
INSTALL_DIR=""
AT="02:00"
SERVICE_UNIT=""
DRY_RUN=0
ORIG_ARGS_STR="$*"   # 供「请改用 sudo」提示复用原始参数（后面的 while 会 shift）

usage() {
  cat <<'EOF'
用法: sudo bash deploy/install_snowluma_timer.sh [选项]

  --app-dir DIR            机器人程序目录（含 deploy/snowluma_restart.sh 的 Linux版 目录）。
                           默认：本脚本所在目录的上一级（通常已是 /opt/tmp-bot）
  --install-dir DIR        SnowLuma 安装目录（含 index.mjs），写入 service 的 --install-dir。
                           默认：deploy/snowluma_path.txt 第一行，否则 /opt/SnowLuma
  --at HH:MM               每天几点重启（00:00–23:59），默认 02:00（主机本地时区）
  --service-unit UNIT      托管器模式：SnowLuma 由 systemd 服务 UNIT（如 snowluma.service）托管时使用；
                           生成的 service 改为 systemctl restart UNIT。与 --install-dir 互斥（无需它）
  --dry-run, --dryrun      只打印将要写入的 unit 关键行和将执行的命令，不写文件、不调用 systemctl
  -h, --help               显示本帮助

示例：
  sudo bash /opt/tmp-bot/deploy/install_snowluma_timer.sh --install-dir /opt/SnowLuma
  sudo bash /opt/tmp-bot/deploy/install_snowluma_timer.sh --service-unit snowluma.service --at 02:00

说明：会在 /etc/systemd/system/ 写入/覆盖 snowluma-restart.service 与 snowluma-restart.timer，
     然后 daemon-reload、enable、restart（使新时间立即生效）。不会重启 SnowLuma 本体（下一次 02:00 才触发）；
     如需立即验证，安装后执行：sudo systemctl start snowluma-restart.service
EOF
}

die() { echo "错误：$*" >&2; exit 1; }

trim() {
  local s="$1"
  s="${s#"${s%%[![:space:]]*}"}"
  s="${s%"${s##*[![:space:]]}"}"
  printf '%s' "$s"
}
strip_quotes() {
  local s="$1"
  if [[ "$s" == \"*\" && ${#s} -ge 2 ]]; then s="${s:1:${#s}-2}"; fi
  if [[ "$s" == \'*\' && ${#s} -ge 2 ]]; then s="${s:1:${#s}-2}"; fi
  printf '%s' "$s"
}

while (($# > 0)); do
  case "$1" in
    --app-dir)
      (($# >= 2)) || die "--app-dir 缺少目录参数"
      APP_DIR="$2"; shift 2 ;;
    --app-dir=*) APP_DIR="${1#*=}"; shift ;;
    --install-dir)
      (($# >= 2)) || die "--install-dir 缺少目录参数"
      INSTALL_DIR="$2"; shift 2 ;;
    --install-dir=*) INSTALL_DIR="${1#*=}"; shift ;;
    --at)
      (($# >= 2)) || die "--at 缺少 HH:MM"
      AT="$2"; shift 2 ;;
    --at=*) AT="${1#*=}"; shift ;;
    --service-unit)
      (($# >= 2)) || die "--service-unit 缺少 unit 名"
      SERVICE_UNIT="$2"; shift 2 ;;
    --service-unit=*) SERVICE_UNIT="${1#*=}"; shift ;;
    --dry-run|--dryrun) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "错误：未知参数：$1" >&2; usage >&2; exit 2 ;;
  esac
done

# ---------- 参数校验 ----------
if ! [[ "$AT" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]]; then
  die "--at 需要 24 小时制 HH:MM（00:00–23:59），当前：$AT"
fi

if [[ -n "$SERVICE_UNIT" ]]; then
  if ! [[ "$SERVICE_UNIT" =~ ^[A-Za-z0-9_.@-]+\.service$ ]]; then
    die "--service-unit 需要形如 snowluma.service 的服务名（只允许字母、数字、_ . @ -，且以 .service 结尾）"
  fi
  if [[ -n "$(trim "$INSTALL_DIR")" ]]; then
    echo "提示：使用 --service-unit 时由 systemd 重启 SnowLuma，--install-dir 会被忽略。" >&2
  fi
  INSTALL_DIR=""
fi

if [[ -z "$(trim "$APP_DIR")" ]]; then
  APP_DIR="$(cd -P -- "$SCRIPT_DIR/.." && pwd -P)"
else
  APP_DIR="$(trim "$APP_DIR")"; APP_DIR="$(strip_quotes "$APP_DIR")"; APP_DIR="$(trim "$APP_DIR")"
  [[ -d "$APP_DIR" ]] || die "--app-dir 不存在：$APP_DIR"
  APP_DIR="$(cd -P -- "$APP_DIR" && pwd -P)"
fi

APP_SCRIPT="$APP_DIR/deploy/snowluma_restart.sh"
[[ -f "$APP_SCRIPT" ]] || die "找不到 $APP_SCRIPT。请确认 --app-dir 指向含 deploy/snowluma_restart.sh 的 Linux版 目录（本次默认取脚本上一级：$APP_DIR）"
for _tpl in snowluma-restart.service snowluma-restart.timer; do
  [[ -f "$SCRIPT_DIR/$_tpl" ]] || die "缺少模板文件：$SCRIPT_DIR/$_tpl"
done

if [[ -z "$SERVICE_UNIT" ]]; then
  # 脚本模式：确定 SnowLuma 安装目录
  if [[ -z "$(trim "$INSTALL_DIR")" && -f "$SCRIPT_DIR/snowluma_path.txt" ]]; then
    IFS= read -r _first < "$SCRIPT_DIR/snowluma_path.txt" || _first=""
    _first="${_first%$'\r'}"
    if [[ -n "$(trim "$_first")" ]]; then
      INSTALL_DIR="$(trim "$_first")"
    fi
  fi
  INSTALL_DIR="$(trim "${INSTALL_DIR:-}")"
  INSTALL_DIR="$(strip_quotes "$INSTALL_DIR")"
  INSTALL_DIR="$(trim "$INSTALL_DIR")"
  [[ -n "$INSTALL_DIR" ]] || INSTALL_DIR="/opt/SnowLuma"
  if [[ "$INSTALL_DIR" != /* ]]; then INSTALL_DIR="$PWD/$INSTALL_DIR"; fi
  INSTALL_DIR="${INSTALL_DIR%/}"
  [[ -n "$INSTALL_DIR" ]] || INSTALL_DIR="/"
  [[ -d "$INSTALL_DIR" ]] || die "SnowLuma 目录不存在：$INSTALL_DIR。请用 --install-dir 指定含 index.mjs 的目录（如 /opt/SnowLuma）。"
  INSTALL_DIR="$(cd -P -- "$INSTALL_DIR" && pwd -P)"
  [[ -f "$INSTALL_DIR/index.mjs" ]] || die "SnowLuma 目录无效：$INSTALL_DIR 下没有 index.mjs（应指向 SnowLuma 解压目录，而不是它的上级）。"
fi

if ((DRY_RUN == 0)); then
  [[ "${EUID:-$(id -u)}" -eq 0 ]] || die "需要 root 权限写入 $UNIT_DIR 并操作 systemd。请改用：sudo bash $0 $ORIG_ARGS_STR"
  command -v systemctl >/dev/null 2>&1 || die "找不到 systemctl：这台机器没有可用的 systemd。可改为手动运行 snowluma_restart.sh，或用 cron（见 README.md 第 8 节）。"
  if [[ -z "$SERVICE_UNIT" ]]; then
    echo "== 预检：对 $INSTALL_DIR 运行 snowluma_restart.sh --dry-run =="
    if ! bash "$APP_SCRIPT" --install-dir "$INSTALL_DIR" --dry-run; then
      die "预检失败：snowluma_restart.sh 无法用 $INSTALL_DIR 正常 dry-run（见上方输出）。未安装/未改动 timer。"
    fi
  else
    if ! systemctl cat "$SERVICE_UNIT" >/dev/null 2>&1; then
      die "找不到 systemd 服务 $SERVICE_UNIT。先用 systemctl list-units --all | grep -i snow 确认 SnowLuma 的服务名；不存在则不要加 --service-unit（脚本模式）。"
    fi
  fi
fi

# ---------- 生成 unit 文件到临时目录 ----------
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
SVC_OUT="$TMP_DIR/snowluma-restart.service"
TIMER_OUT="$TMP_DIR/snowluma-restart.timer"

# sed 替换串转义：\ & | 三个特殊字符
sed_escape() { printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'; }

if [[ -n "$SERVICE_UNIT" ]]; then
  cat > "$SVC_OUT" <<EOF
# 由 install_snowluma_timer.sh --service-unit ${SERVICE_UNIT} 生成。
# 托管器模式：不直接结束 SnowLuma 进程树，而是让 systemd 重启它自己的服务。
[Unit]
Description=Restart ${SERVICE_UNIT} (SnowLuma) every day
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/systemctl restart ${SERVICE_UNIT}
ExecStartPost=/usr/bin/systemctl is-active --quiet ${SERVICE_UNIT}
TimeoutStartSec=60
EOF
else
  APP_ESC="$(sed_escape "$APP_DIR")"
  INST_ESC="$(sed_escape "$INSTALL_DIR")"
  sed -e "s|/opt/tmp-bot|${APP_ESC}|g" \
      -e "s|--install-dir \"/opt/SnowLuma\"|--install-dir \"${INST_ESC}\"|g" \
      "$SCRIPT_DIR/snowluma-restart.service" > "$SVC_OUT"
fi

sed -e "s|^OnCalendar=.*|OnCalendar=*-*-* ${AT}:00|" \
    "$SCRIPT_DIR/snowluma-restart.timer" > "$TIMER_OUT"

grep -q "^OnCalendar=\*-\*-\* ${AT}:00\$" "$TIMER_OUT" || die "生成 timer 失败：未找到 OnCalendar 行"
grep -q '^ExecStart=' "$SVC_OUT" || die "生成 service 失败：未找到 ExecStart 行"
if [[ -z "$SERVICE_UNIT" ]]; then
  grep -q "deploy/snowluma_restart.sh" "$SVC_OUT" || die "生成 service 失败：ExecStart 未指向 deploy/snowluma_restart.sh"
fi

if ((DRY_RUN == 1)); then
  echo "== dry-run：不写文件、不调用 systemctl =="
  echo "APP_DIR=$APP_DIR"
  echo "INSTALL_DIR=${INSTALL_DIR:-（托管器模式，不需要）}"
  echo "重启时间：每天 ${AT}（主机本地时区）"
  echo "---- 将写入 $UNIT_DIR/snowluma-restart.service（关键行）----"
  grep -E '^(Type|ExecStart|ExecStartPost|KillMode|TimeoutStartSec)=' "$SVC_OUT" || true
  echo "---- 将写入 $UNIT_DIR/snowluma-restart.timer（关键行）----"
  grep -E '^(OnCalendar|Persistent|Unit)=' "$TIMER_OUT" || true
  echo "---- 将执行 ----"
  echo "  chmod +x $APP_SCRIPT"
  echo "  install -m 0644 <生成的 service> $UNIT_DIR/snowluma-restart.service"
  echo "  install -m 0644 <生成的 timer>   $UNIT_DIR/snowluma-restart.timer"
  echo "  systemctl daemon-reload"
  echo "  systemctl enable snowluma-restart.timer && systemctl restart snowluma-restart.timer"
  exit 0
fi

# ---------- 安装 ----------
chmod +x "$APP_SCRIPT" 2>/dev/null || true
if [[ -f "$SCRIPT_DIR/install_snowluma_timer.sh" ]]; then chmod +x "$SCRIPT_DIR/install_snowluma_timer.sh" 2>/dev/null || true; fi
if [[ -f "$SCRIPT_DIR/uninstall_snowluma_timer.sh" ]]; then chmod +x "$SCRIPT_DIR/uninstall_snowluma_timer.sh" 2>/dev/null || true; fi

install -m 0644 "$SVC_OUT" "$UNIT_DIR/snowluma-restart.service"
install -m 0644 "$TIMER_OUT" "$UNIT_DIR/snowluma-restart.timer"

systemctl daemon-reload
systemctl enable snowluma-restart.timer
# restart：首次等于启动；以后重装（例如改了 --at）时让新排程立即生效
systemctl restart snowluma-restart.timer

echo
echo "已写入并启用："
echo "  $UNIT_DIR/snowluma-restart.service"
echo "  $UNIT_DIR/snowluma-restart.timer"
echo
echo "当前 timer 排程（应看到 snowluma-restart.timer 与下一次触发时间）："
systemctl list-timers --all --no-pager 2>/dev/null | grep -E 'snowluma-restart\.timer|NEXT' || true
echo
echo "尚未重启 SnowLuma 本体（下一次 ${AT} 才自动触发）。现在手动验证一次："
echo "  sudo systemctl start snowluma-restart.service"
echo "  systemctl status snowluma-restart.service --no-pager -l"
echo "  sudo journalctl -u snowluma-restart.service -n 30 --no-pager"
echo "查看脚本日志：tail -n 30 $SCRIPT_DIR/snowluma_restart.log"
echo
echo "注意：重启期间 SnowLuma 会断线几秒（正在对局的连接可能中断），机器人会自动重连。"
echo "卸载：sudo bash $SCRIPT_DIR/uninstall_snowluma_timer.sh（只移除 timer/unit，不删 SnowLuma 和机器人）"
