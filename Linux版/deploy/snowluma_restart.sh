#!/usr/bin/env bash
# -*- coding: utf-8 -*-
# snowluma_restart.sh — 重启 SnowLuma 进程（先关闭旧进程，确认退出后再重新启动）。
#
# 用途：给 Linux 上的 SnowLuma 加「每天 02:00 定时重启」（配合 snowluma-restart.timer）。
# 行为与 Windows 版 deploy/snowluma_restart.ps1 对齐，但不依赖 PowerShell / .bat。
#
# 安全边界（只匹配目标安装目录的 SnowLuma，不按 snowluma / index.mjs 字样宽匹配）：
#   - 可执行文件恰为 <安装目录>/node 的 node 进程（含其子进程）；
#   - 可执行文件恰为 <安装目录>/SnowLuma（或 SnowLuma.exe）；
#   - 其它路径的 node，只有命令行里出现「绝对路径 = <安装目录>/index.mjs」才命中。
# 不会误杀编辑器、终端、机器人或其它目录的 node 服务。
#
# 用法：
#   sudo bash deploy/snowluma_restart.sh --install-dir /opt/SnowLuma --dry-run
#   sudo bash deploy/snowluma_restart.sh --install-dir /opt/SnowLuma
#   sudo bash deploy/snowluma_restart.sh            # 目录依次取 snowluma_path.txt 第一行 / 运行中 node 推断
#
# 退出码：0 成功或 dry-run；1 旧进程未退出 / 未检测到新进程；2 目录无效或参数错误；3 没有可用启动方式。

set -u -o pipefail

SCRIPT_DIR="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"

INSTALL_DIR="${SNOWLUMA_INSTALL_DIR:-}"
CONFIG_FILE="${SNOWLUMA_CONFIG_FILE:-$SCRIPT_DIR/snowluma_path.txt}"
LOG_FILE="${SNOWLUMA_LOG_FILE:-$SCRIPT_DIR/snowluma_restart.log}"
START_WAIT_SECONDS="${SNOWLUMA_START_WAIT_SECONDS:-8}"
DRY_RUN="${SNOWLUMA_DRY_RUN:-0}"
case "${DRY_RUN,,}" in
  1|true|yes|on) DRY_RUN=1 ;;
  *) DRY_RUN=0 ;;
esac

usage() {
  cat <<'EOF'
用法: snowluma_restart.sh [选项]

  --install-dir DIR          SnowLuma 安装目录（含 index.mjs）。不传则：配置文件第一行 →
                             从运行中的 node 进程推断；无效则退出 2
  --config-file FILE         保存安装目录的记录文件（默认：脚本同目录 snowluma_path.txt）
  --log-file FILE            追加日志文件（默认：脚本同目录 snowluma_restart.log）
  --start-wait-seconds N     启动后等待 N 秒（0–300，默认 8）再检查新进程
  --dry-run, --dryrun        只打印将结束哪些 PID、将如何启动并写日志，不结束/不启动任何进程
  -h, --help                 显示本帮助

环境变量（可选，等价于对应选项）：
  SNOWLUMA_INSTALL_DIR  SNOWLUMA_CONFIG_FILE  SNOWLUMA_LOG_FILE
  SNOWLUMA_START_WAIT_SECONDS  SNOWLUMA_DRY_RUN=1

退出码：0 成功（或 dry-run）；1 旧进程未退出或未检测到新进程；2 目录无效/参数错误；3 没有可用启动方式。
EOF
}

# 空白 / 引号 清理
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

strip_log() {
  # 不改动任何进程/文件；仅保证日志目录存在并追加一行（打印到 stdout 同时写日志）
  local line
  line="[$(date '+%Y-%m-%d %H:%M:%S')] $*"
  printf '%s\n' "$line"
  { printf '%s\n' "$line" >>"$LOG_FILE"; } 2>/dev/null || true
}
log() { strip_log "$@"; }

# 处理参数
while (($# > 0)); do
  case "$1" in
    --install-dir)
      if (($# < 2)); then echo "错误：--install-dir 缺少目录参数" >&2; exit 2; fi
      INSTALL_DIR="$2"; shift 2 ;;
    --install-dir=*) INSTALL_DIR="${1#*=}"; shift ;;
    --config-file)
      if (($# < 2)); then echo "错误：--config-file 缺少文件参数" >&2; exit 2; fi
      CONFIG_FILE="$2"; shift 2 ;;
    --config-file=*) CONFIG_FILE="${1#*=}"; shift ;;
    --log-file)
      if (($# < 2)); then echo "错误：--log-file 缺少文件参数" >&2; exit 2; fi
      LOG_FILE="$2"; shift 2 ;;
    --log-file=*) LOG_FILE="${1#*=}"; shift ;;
    --start-wait-seconds)
      if (($# < 2)); then echo "错误：--start-wait-seconds 缺少数值" >&2; exit 2; fi
      START_WAIT_SECONDS="$2"; shift 2 ;;
    --start-wait-seconds=*) START_WAIT_SECONDS="${1#*=}"; shift ;;
    --dry-run|--dryrun) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *)
      echo "错误：未知参数：$1" >&2
      usage >&2
      exit 2 ;;
  esac
done

if ! [[ "$START_WAIT_SECONDS" =~ ^[0-9]+$ ]] || ((START_WAIT_SECONDS > 300)); then
  echo "错误：--start-wait-seconds 需要 0–300 的整数（当前：$START_WAIT_SECONDS）" >&2
  exit 2
fi
START_WAIT_SECONDS=$((10#$START_WAIT_SECONDS))

mkdir -p -- "$(dirname -- "$LOG_FILE")" 2>/dev/null || true

# 把用户给的目录/文件路径规范化为物理目录；失败时返回空（交给调用方判断）
normalize_dir_input() {
  local raw="$1" d
  d="$(trim "$raw")"
  d="$(strip_quotes "$d")"
  d="$(trim "$d")"
  [[ -n "$d" ]] || return 1
  case "$d" in
    */index.mjs|*/launcher.sh|*/launcher|*/SnowLuma|*/SnowLuma.exe) d="$(dirname -- "$d")" ;;
  esac
  d="${d%/}"
  [[ -n "$d" ]] || d="/"
  if [[ "$d" != /* ]]; then d="$PWD/$d"; fi
  if [[ -d "$d" ]]; then
    ( cd -P -- "$d" 2>/dev/null && pwd -P ) || printf '%s' "$d"
  else
    printf '%s' "$d"
  fi
}

# 目录合法性：目录存在且含 index.mjs
is_valid_dir() {
  [[ -n "${1:-}" && -d "$1" && -f "$1/index.mjs" ]]
}

# ---------- 进程扫描（只匹配目标目录） ----------
declare -a SCAN_PIDS=()
declare -A SCAN_EXE=()
declare -A SCAN_COMM=()
declare -A SCAN_PPID=()
declare -A SCAN_NODE=()

scan_target_processes() {
  local dir="$1"
  local p pid exe comm stat rest state ppid hit is_node a rp i
  local node_real app_real appw_real idx_real
  SCAN_PIDS=()
  SCAN_EXE=()
  SCAN_COMM=()
  SCAN_PPID=()
  SCAN_NODE=()
  node_real="$(readlink -f -- "$dir/node" 2>/dev/null || true)"
  app_real="$(readlink -f -- "$dir/SnowLuma" 2>/dev/null || true)"
  appw_real="$(readlink -f -- "$dir/SnowLuma.exe" 2>/dev/null || true)"
  idx_real="$(readlink -f -- "$dir/index.mjs" 2>/dev/null || true)"

  for p in /proc/[0-9]*; do
    [[ -d "$p" ]] || continue
    pid="${p#/proc/}"
    [[ "$pid" == "$$" || "$pid" == "$BASHPID" ]] && continue
    exe="$(readlink -- "$p/exe" 2>/dev/null)" || continue
    exe="${exe% (deleted)}"
    hit=0
    is_node=0
    comm=""
    if [[ "$exe" == "$dir/node" || ( -n "$node_real" && "$exe" == "$node_real" ) ]]; then
      # 自带 node（父进程与它派生的 node 子进程都命中）
      hit=1
      is_node=1
    elif [[ "$exe" == "$dir/SnowLuma" || "$exe" == "$dir/SnowLuma.exe" || \
            ( -n "$app_real" && "$exe" == "$app_real" ) || \
            ( -n "$appw_real" && "$exe" == "$appw_real" ) ]]; then
      hit=1
    else
      # 其它路径的 node：仅当命令行参数里有绝对路径的 <安装目录>/index.mjs 才命中
      comm="$(cat -- "$p/comm" 2>/dev/null || true)"
      local -a args=()
      mapfile -d '' -t args < "$p/cmdline" 2>/dev/null || true
      local eb="${exe##*/}" ab="" argv0="" node_like=0
      if ((${#args[@]} > 0)); then argv0="${args[0]}"; ab="${argv0##*/}"; fi
      if [[ "$eb" == "node" || "$eb" == "nodejs" || "$ab" == "node" || "$ab" == "nodejs" || \
            "$comm" == "node" || "$comm" == "nodejs" ]]; then
        node_like=1
      fi
      if ((node_like)); then
        for ((i = 1; i < ${#args[@]}; i++)); do
          a="${args[$i]}"
          [[ "$a" == /* ]] || continue
          rp="$(readlink -f -- "$a" 2>/dev/null || true)"
          if [[ -n "$idx_real" && -n "$rp" && "$rp" == "$idx_real" ]]; then
            hit=1
            is_node=1
            break
          fi
        done
      fi
    fi
    ((hit)) || continue

    if [[ -z "$comm" ]]; then comm="$(cat -- "$p/comm" 2>/dev/null || true)"; fi
    if [[ -z "$comm" ]]; then comm="${exe##*/}"; fi
    stat="$(cat -- "$p/stat" 2>/dev/null || true)"
    [[ -n "$stat" ]] || continue
    rest="${stat##*) }"
    state="${rest%% *}"
    # 僵尸进程不算存活
    [[ "$state" == "Z" || "$state" == "X" || "$state" == "x" ]] && continue
    read -r _state ppid _ <<<"$rest"

    SCAN_PIDS+=("$pid")
    SCAN_EXE["$pid"]="$exe"
    SCAN_COMM["$pid"]="$comm"
    SCAN_PPID["$pid"]="${ppid:-0}"
    SCAN_NODE["$pid"]="$is_node"
  done
}

describe_pids() {
  local out="" pid
  for pid in "$@"; do
    out+="${out:+, }${pid}(${SCAN_COMM[$pid]:-?})"
  done
  printf '%s' "$out"
}

# 在命中进程里找真正跑 index.mjs 的 node 进程（优先父进程的原始启动命令）
LAUNCH_PID=""
find_launch_process() {
  local pid pp
  local -a cands=()
  local -A is_cand=()
  for pid in "${SCAN_PIDS[@]}"; do
    [[ "${SCAN_NODE[$pid]:-0}" == "1" ]] || continue
    local -a args=()
    mapfile -d '' -t args < "/proc/$pid/cmdline" 2>/dev/null || true
    local joined="${args[*]-}"
    if [[ "$joined" == *index.mjs* ]]; then
      cands+=("$pid")
      is_cand["$pid"]=1
    fi
  done
  ((${#cands[@]} == 0)) && return 0
  for pid in "${cands[@]}"; do
    pp="${SCAN_PPID[$pid]:-0}"
    if [[ -z "${is_cand[$pp]:-}" ]]; then LAUNCH_PID="$pid"; return 0; fi
  done
  LAUNCH_PID="${cands[0]}"
}

pid_alive() {
  local pid="$1" stat rest state
  [[ -r "/proc/$pid/stat" ]] || return 1
  stat="$(cat -- "/proc/$pid/stat" 2>/dev/null || true)"
  [[ -n "$stat" ]] || return 1
  rest="${stat##*) }"
  state="${rest%% *}"
  [[ "$state" == "Z" || "$state" == "X" || "$state" == "x" ]] && return 1
  return 0
}

# 发送信号（单独成函数方便隔离测试；正常运行只结束扫描命中的目标 PID）
signal_proc() {
  local sig="$1" pid="$2"
  kill -"$sig" "$pid" 2>/dev/null || true
}

# ---------- 启动 ----------
OUT_LOG="${LOG_FILE}.stdout"
START_BG_PID=""

start_bg() {
  local out="$OUT_LOG"
  ( cd -- "$DIR" || exit 1; exec setsid "$@" >>"$out" 2>&1 </dev/null ) &
  START_BG_PID=$!
}

# 启动后 0.8 秒内：进程存活，或已出现目标目录的 SnowLuma 进程 → 视为已发起
wait_start_ok() {
  local i
  for ((i = 0; i < 8; i++)); do
    sleep 0.1
    pid_alive "$START_BG_PID" || break
  done
  if pid_alive "$START_BG_PID"; then return 0; fi
  scan_target_processes "$DIR"
  ((${#SCAN_PIDS[@]} > 0))
}

launch_done=0

try_launch_cmd() {  # $1=成功日志文本, $2=尝试描述, 其余=命令
  local okmsg="$1" trying="$2"
  shift 2
  log "尝试启动：$trying"
  start_bg "$@"
  if wait_start_ok; then
    log "$okmsg"
    launch_done=1
    return 0
  fi
  log "启动命令执行失败或进程立即退出：$trying；尝试备用启动方式。"
  return 1
}

# ---------- 从运行中的 node 进程推断安装目录 ----------
infer_dir_from_processes() {
  local p pid exe base comm
  local -a args=()
  for p in /proc/[0-9]*; do
    pid="${p#/proc/}"
    [[ "$pid" == "$$" || "$pid" == "$BASHPID" ]] && continue
    exe="$(readlink -- "$p/exe" 2>/dev/null)" || continue
    exe="${exe% (deleted)}"
    base="${exe##*/}"
    comm="$(cat -- "$p/comm" 2>/dev/null || true)"
    if [[ "$base" != "node" && "$base" != "nodejs" && "$comm" != "node" && "$comm" != "nodejs" ]]; then
      if ! grep -qa 'index\.mjs' "$p/cmdline" 2>/dev/null; then continue; fi
    fi
    # 1) 可执行文件同目录有 index.mjs（如 /opt/SnowLuma/node）
    local cand="${exe%/*}"
    if [[ -n "$cand" && -f "$cand/index.mjs" ]]; then printf '%s' "$cand"; return 0; fi
    # 2) 命令行里的绝对 index.mjs 路径
    args=()
    mapfile -d '' -t args < "$p/cmdline" 2>/dev/null || true
    local a
    for a in "${args[@]}"; do
      if [[ "$a" == /* && "$a" == *index.mjs && -f "$a" ]]; then
        ( cd -P -- "$(dirname -- "$a")" 2>/dev/null && pwd -P ) || dirname -- "$a"
        printf '\n'
        return 0
      fi
    done
  done
  return 0
}

# ============================================================
# 主流程
# ============================================================
if [[ "$DRY_RUN" == "1" ]]; then
  log "===== SnowLuma 重启开始（dry-run）====="
else
  log "===== SnowLuma 重启开始 ====="
fi

DIR=""
if [[ -n "$(trim "$INSTALL_DIR")" ]]; then
  DIR="$(normalize_dir_input "$INSTALL_DIR" || true)"
elif [[ -f "$CONFIG_FILE" ]]; then
  IFS= read -r _first < "$CONFIG_FILE" || _first=""
  _first="${_first%$'\r'}"
  _first="$(trim "$_first")"
  if [[ -n "$_first" ]]; then
    DIR="$(normalize_dir_input "$_first" || true)"
  fi
fi
if [[ -z "$DIR" ]]; then
  DIR="$(infer_dir_from_processes)"
  # 推断结果去掉可能的换行
  DIR="$(printf '%s' "$DIR" | head -n 1)"
fi

if ! is_valid_dir "$DIR"; then
  log "错误：未找到 SnowLuma 目录（参数/配置/运行中进程均无法确定，或目录下没有 index.mjs）。请用 --install-dir 指定含 index.mjs 的目录。"
  exit 2
fi
log "SnowLuma 目录：$DIR"

scan_target_processes "$DIR"
find_launch_process

LAUNCH_EXE=""
LAUNCH_ARGS=()
if [[ -n "$LAUNCH_PID" ]]; then
  LAUNCH_EXE="${SCAN_EXE[$LAUNCH_PID]}"
  mapfile -d '' -t LAUNCH_ARGS < "/proc/$LAUNCH_PID/cmdline" 2>/dev/null || LAUNCH_ARGS=()
  if ((${#LAUNCH_ARGS[@]} > 0)); then LAUNCH_ARGS=("${LAUNCH_ARGS[@]:1}"); fi
  log "检测到运行中：PID=$LAUNCH_PID 可执行=$LAUNCH_EXE 参数=${LAUNCH_ARGS[*]-}"
fi

OLD_IDS=("${SCAN_PIDS[@]}")
declare -A OLD_COMM=()
for _pid in "${OLD_IDS[@]}"; do OLD_COMM["$_pid"]="${SCAN_COMM[$_pid]:-?}"; done

desc_for() {
  # 用 OLD_COMM 输出 pid(comm) 列表（剩余进程可能已不在 SCAN_* 里）
  local out="" pid
  for pid in "$@"; do out+="${out:+, }${pid}(${OLD_COMM[$pid]:-?})"; done
  printf '%s' "$out"
}

if ((${#OLD_IDS[@]} > 0)); then
  if [[ "$DRY_RUN" == "1" ]]; then
    log "dry-run：将结束进程：$(desc_for "${OLD_IDS[@]}")"
  else
    log "将结束进程：$(desc_for "${OLD_IDS[@]}")"
    for _pid in "${OLD_IDS[@]}"; do signal_proc TERM "$_pid"; done

    remaining=("${OLD_IDS[@]}")
    for ((_i = 0; _i < 32; _i++)); do
      still=()
      for _pid in "${remaining[@]}"; do pid_alive "$_pid" && still+=("$_pid"); done
      remaining=("${still[@]}")
      ((${#remaining[@]} == 0)) && break
      sleep 0.25
    done

    if ((${#remaining[@]} > 0)); then
      log "旧进程 8 秒内未退出（$(desc_for "${remaining[@]}")），发送 SIGKILL 强制结束。"
      for _pid in "${remaining[@]}"; do signal_proc KILL "$_pid"; done
      for ((_i = 0; _i < 8; _i++)); do
        still=()
        for _pid in "${remaining[@]}"; do pid_alive "$_pid" && still+=("$_pid"); done
        remaining=("${still[@]}")
        ((${#remaining[@]} == 0)) && break
        sleep 0.25
      done
      if ((${#remaining[@]} > 0)); then
        log "重启失败：旧进程在 8 秒内未退出（SIGKILL 后仍存在）：$(desc_for "${remaining[@]}")；为避免出现两份 SnowLuma，未启动新进程。"
        exit 1
      fi
    fi
  fi
else
  log "未发现运行中的 SnowLuma 进程（直接尝试启动）"
fi

if [[ "$DRY_RUN" == "1" ]]; then
  if [[ -n "$LAUNCH_EXE" ]]; then
    log "dry-run：将以 $LAUNCH_EXE ${LAUNCH_ARGS[*]-} 启动（工作目录=$DIR）"
  elif [[ -x "$DIR/launcher.sh" ]]; then
    log "dry-run：将运行 launcher.sh 启动"
  elif [[ -x "$DIR/launcher" ]]; then
    log "dry-run：将运行 launcher 启动"
  elif [[ -x "$DIR/node" && -f "$DIR/index.mjs" ]]; then
    log "dry-run：将用自带 node 启动 index.mjs"
  elif [[ -x "$DIR/SnowLuma" || -x "$DIR/SnowLuma.exe" ]]; then
    log "dry-run：将运行 SnowLuma 可执行文件启动"
  elif [[ -f "$DIR/index.mjs" ]] && command -v node >/dev/null 2>&1; then
    log "dry-run：将用系统 node 启动 index.mjs"
  else
    log "dry-run：未找到可用启动方式，实际运行时将退出码 3"
  fi
  exit 0
fi

# 等待约 2 秒后按顺序尝试启动
sleep 2

# 安全兜底：若此时又出现 SnowLuma 进程（如被托管器自动拉起），绝不再启动第二份
scan_target_processes "$DIR"
if ((${#SCAN_PIDS[@]} > 0)); then
  log "重启失败：结束旧进程后检测到已有 SnowLuma 进程在运行（$(describe_pids "${SCAN_PIDS[@]}")，可能由 systemd/pm2 等托管器自动拉起）；为避免出现两份，未再启动。若 SnowLuma 由托管器管理，请改用托管器重启（见 README）。"
  exit 1
fi

# 1) 原命令回放：原可执行文件 + 原参数，工作目录=安装目录
if ((launch_done == 0)) && [[ -n "$LAUNCH_EXE" && -x "$LAUNCH_EXE" ]]; then
  log "尝试按原命令启动：$LAUNCH_EXE ${LAUNCH_ARGS[*]-}"
  start_bg "$LAUNCH_EXE" ${LAUNCH_ARGS[@]+"${LAUNCH_ARGS[@]}"}
  if wait_start_ok; then
    log "已启动：$LAUNCH_EXE ${LAUNCH_ARGS[*]-}"
    launch_done=1
  else
    log "原启动命令执行失败或进程立即退出：$LAUNCH_EXE；尝试备用启动方式。"
  fi
fi

# 2) launcher.sh / launcher
if ((launch_done == 0)); then
  if [[ -x "$DIR/launcher.sh" ]]; then
    try_launch_cmd "已通过 launcher.sh 启动" "launcher.sh" "$DIR/launcher.sh" || true
  elif [[ -x "$DIR/launcher" ]]; then
    try_launch_cmd "已通过 launcher 启动" "launcher" "$DIR/launcher" || true
  fi
fi

# 3) 自带 node index.mjs（用绝对路径，确保下次扫描按规则命中）
if ((launch_done == 0)) && [[ -x "$DIR/node" && -f "$DIR/index.mjs" ]]; then
  try_launch_cmd "已通过自带 node 启动 index.mjs" "自带 node index.mjs" "$DIR/node" "$DIR/index.mjs" || true
fi

# 4) SnowLuma 可执行文件
if ((launch_done == 0)); then
  if [[ -x "$DIR/SnowLuma" ]]; then
    try_launch_cmd "已通过 SnowLuma 可执行文件启动" "SnowLuma 可执行文件" "$DIR/SnowLuma" || true
  elif [[ -x "$DIR/SnowLuma.exe" ]]; then
    try_launch_cmd "已通过 SnowLuma 可执行文件启动" "SnowLuma.exe" "$DIR/SnowLuma.exe" || true
  fi
fi

# 5) 系统 node index.mjs
if ((launch_done == 0)) && [[ -f "$DIR/index.mjs" ]]; then
  NODE_BIN="$(command -v node 2>/dev/null || true)"
  if [[ -n "$NODE_BIN" ]]; then
    try_launch_cmd "已通过系统 node 启动 index.mjs" "系统 node index.mjs" "$NODE_BIN" "$DIR/index.mjs" || true
  fi
fi

if ((launch_done == 0)); then
  log "错误：找不到可用的启动方式（原命令/launcher.sh/自带 node/SnowLuma/系统 node 均不可用）"
  exit 3
fi

# 成功启动后若配置文件不存在则写入安装目录
if [[ ! -f "$CONFIG_FILE" ]]; then
  if printf '%s\n' "$DIR" >"$CONFIG_FILE" 2>/dev/null; then
    log "已记录 SnowLuma 目录到 $CONFIG_FILE"
  else
    log "提示：无法写入目录记录 $CONFIG_FILE"
  fi
fi

sleep "$START_WAIT_SECONDS"

scan_target_processes "$DIR"
declare -A OLD_MAP=()
for _pid in "${OLD_IDS[@]}"; do OLD_MAP["$_pid"]=1; done
fresh=()
for _pid in "${SCAN_PIDS[@]}"; do
  if [[ -z "${OLD_MAP[$_pid]:-}" ]]; then fresh+=("$_pid"); fi
done

if ((${#fresh[@]} > 0)); then
  log "重启成功：当前进程 $(describe_pids "${fresh[@]}")"
  exit 0
else
  log "重启失败：等待 ${START_WAIT_SECONDS} 秒后未检测到新的 SnowLuma 进程，请检查启动方式/运行日志（${OUT_LOG}）。"
  exit 1
fi
