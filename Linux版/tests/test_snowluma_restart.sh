#!/usr/bin/env bash
# -*- coding: utf-8 -*-
# shellcheck disable=SC2015,SC2016,SC2329   # A && pass || fail 惯用法、单引号里的 sed/grep 模式、trap 调用的 cleanup
# test_snowluma_restart.sh — 离线回归测试：用沙箱里的「假 SnowLuma」验证 deploy/snowluma_restart.sh。
#
# 不触碰真实 SnowLuma / 机器人 / systemd：只在 mktemp 沙箱里启动假进程；installer 只跑 --dry-run。
# 假 node 的做法：把本机 bash 复制成 <dir>/node，<dir>/index.mjs 是一个无限循环的 bash 脚本。
#   为什么不用 ln -s python3：那样 /proc/<pid>/exe 会指向系统 python，脚本的「exe == 安装目录/node」
#   规则会把沙箱里所有 python 进程都当成目标；复制 bash 则 exe 真正位于沙箱目录内。
#
# 用法：bash tests/test_snowluma_restart.sh
# 依赖：Linux、bash ≥ 4.4（关联数组/mapfile）、coreutils、util-linux（setsid）、/proc。
# 预计耗时 30–45 秒（两处要等 8 秒超时 + 2 秒宽限）。

set -u -o pipefail

SCRIPT_DIR="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
APP_DIR="$(cd -P -- "$SCRIPT_DIR/.." && pwd -P)"
RESTART="$APP_DIR/deploy/snowluma_restart.sh"
INSTALLER="$APP_DIR/deploy/install_snowluma_timer.sh"
UNINSTALLER="$APP_DIR/deploy/uninstall_snowluma_timer.sh"
BASH_BIN="$(command -v bash)"

PASS=0
FAIL=0
pass() { PASS=$((PASS + 1)); printf 'PASS  %s\n' "$1"; }
fail() { FAIL=$((FAIL + 1)); printf 'FAIL  %s\n' "$1"; }

assert_eq() { # 描述 实际 期望
  if [[ "$2" == "$3" ]]; then pass "$1"; else fail "$1（期望 [$3]，实际 [$2]）"; fi
}
assert_contains() { # 描述 文本 子串
  if [[ "$2" == *"$3"* ]]; then pass "$1"; else fail "$1（未找到 [$3]；文本末尾：$(printf '%s' "$2" | tail -c 400 | tr '\n' '|')）"; fi
}
assert_not_contains() { # 描述 文本 子串
  if [[ "$2" == *"$3"* ]]; then fail "$1（不应出现 [$3]）"; else pass "$1"; fi
}

for _f in "$RESTART" "$INSTALLER" "$UNINSTALLER" \
          "$APP_DIR/deploy/snowluma-restart.service" "$APP_DIR/deploy/snowluma-restart.timer"; do
  if [[ ! -f "$_f" ]]; then echo "缺少文件：$_f" >&2; exit 1; fi
done
for _cmd in setsid mktemp cp wc sed grep awk tail tr cut sleep date; do
  if ! command -v "$_cmd" >/dev/null 2>&1; then echo "缺少命令：$_cmd" >&2; exit 1; fi
done

# 静态语法
if bash -n "$RESTART"; then pass "bash -n deploy/snowluma_restart.sh"; else fail "bash -n deploy/snowluma_restart.sh"; fi
if bash -n "$INSTALLER"; then pass "bash -n deploy/install_snowluma_timer.sh"; else fail "bash -n deploy/install_snowluma_timer.sh"; fi
if bash -n "$UNINSTALLER"; then pass "bash -n deploy/uninstall_snowluma_timer.sh"; else fail "bash -n deploy/uninstall_snowluma_timer.sh"; fi

# ---------- 沙箱 ----------
SANDBOX="$(mktemp -d "${TMPDIR:-/tmp}/snowluma_restart_test.XXXXXX")" || { echo "mktemp 失败" >&2; exit 1; }
if [[ -z "$SANDBOX" || "$SANDBOX" != *snowluma_restart_test* ]]; then echo "沙箱目录异常：[$SANDBOX]" >&2; exit 1; fi

cleanup() {
  local p pid i found
  local -a ca=()
  for i in 1 2 3 4 5; do
    found=0
    for p in /proc/[0-9]*; do
      pid="${p#/proc/}"
      [[ "$pid" == "$$" || "$pid" == "$PPID" ]] && continue
      [[ -r "$p/cmdline" ]] || continue
      ca=()
      mapfile -d '' -t ca < "$p/cmdline" 2>/dev/null || true
      if [[ "${ca[*]-}" == *"$SANDBOX"* ]]; then
        if kill -9 "$pid" 2>/dev/null; then found=1; fi
      fi
    done
    ((found == 0)) && break
    sleep 0.2
  done
  if [[ "${SANDBOX:-}" == *snowluma_restart_test.* ]]; then
    rm -rf -- "$SANDBOX"
  fi
}
trap cleanup EXIT INT TERM

is_alive() { # 进程存在且不是僵尸
  local pid="$1" st rest state
  [[ -r "/proc/$pid/stat" ]] || return 1
  st="$(cat -- "/proc/$pid/stat" 2>/dev/null)" || return 1
  [[ -n "$st" ]] || return 1
  rest="${st##*) }"
  state="${rest%% *}"
  [[ "$state" != "Z" && "$state" != "X" && "$state" != "x" ]]
}

line_count() { wc -l < "$1" | tr -d ' '; }

wait_for_lines() { # 文件 期望行数
  local f="$1" want="$2" i
  for ((i = 0; i < 150; i++)); do
    if [[ -f "$f" && "$(line_count "$f")" -ge "$want" ]]; then return 0; fi
    sleep 0.1
  done
  return 1
}

make_snowluma() { # 目录：建假 SnowLuma（复制 bash 为 node + index.mjs 假入口）
  local d="$1"
  mkdir -p "$d"
  cp -L -- "$BASH_BIN" "$d/node"
  chmod +x "$d/node"
  cat > "$d/index.mjs" <<'FAKE'
#!/bin/bash
# 假 SnowLuma 入口（测试专用）：
#   --with-child  父进程：再启动一个 --child 子进程（模拟 SnowLuma 的父子进程树）
#   FAKE_IGNORE_TERM=1  父进程忽略 SIGTERM（用于验证 8 秒后升级 SIGKILL）
: "${FAKE_MARKER:?FAKE_MARKER is not set}"
if [[ "${FAKE_IGNORE_TERM:-0}" == "1" && " $* " != *" --child "* ]]; then
  trap '' TERM
fi
printf 'pid=%s ppid=%s cwd=%s argv=%s\n' "$$" "$PPID" "$PWD" "$*" >>"$FAKE_MARKER"
if [[ " $* " == *" --with-child "* && " $* " != *" --child "* ]]; then
  d="$(cd -P -- "$(dirname -- "$0")" && pwd -P)"
  "$d/node" "$d/index.mjs" --child &
fi
while :; do sleep 1; done
FAKE
  chmod +x "$d/index.mjs"
}

DIRA="$SANDBOX/SnowLumaA"
DIRB="$SANDBOX/SnowLumaB_decoy"
DIRC="$SANDBOX/SnowLumaC_nolaunch"
DIRD="$SANDBOX/SnowLumaD_stuck"
DIRE="$SANDBOX/SnowLumaE_ignoreterm"
for _d in "$DIRA" "$DIRB" "$DIRD" "$DIRE"; do make_snowluma "$_d"; done
mkdir -p "$DIRC" "$SANDBOX/otherbin" "$SANDBOX/nodepath"
printf '#!/bin/bash\n# 占位 index.mjs：此目录故意没有 node / launcher / SnowLuma\n' > "$DIRC/index.mjs"

MARKER="$SANDBOX/marker.log"
export FAKE_MARKER="$MARKER"
: > "$MARKER"

# ---------- 启动假进程 ----------
# 目标 A：父 + 子，工作目录故意设为沙箱目录（不是 DIRA）——重启后新进程的 cwd 应为安装目录 DIRA
( cd "$SANDBOX" && exec "$DIRA/node" "$DIRA/index.mjs" --with-child ) &
OLD_PARENT=$!
if wait_for_lines "$MARKER" 2 && is_alive "$OLD_PARENT"; then
  pass "假 SnowLuma A 已启动（父 PID=$OLD_PARENT + 子进程）"
else
  fail "假 SnowLuma A 启动失败"
fi
OLD_CHILD_PID="$(grep -F -- '--child' "$MARKER" | sed -n 's/^pid=\([0-9][0-9]*\).*/\1/p' | tail -n 1)"
if [[ -n "$OLD_CHILD_PID" ]] && is_alive "$OLD_CHILD_PID"; then
  pass "假 SnowLuma A 子进程存活（PID=$OLD_CHILD_PID）"
else
  fail "假 SnowLuma A 子进程未找到/不存活"
fi

# 旁观者 B：另一个合法 SnowLuma 目录，重启 A 时绝不能被杀
( cd "$SANDBOX" && exec "$DIRB/node" "$DIRB/index.mjs" --with-child ) &
B_PARENT=$!

# 旁观者 1：普通 bash 进程，命令行带 DIRA/index.mjs 绝对路径（非 node-like，不应命中）
"$BASH_BIN" -c 'while :; do sleep 1; done' "$DIRA/index.mjs" >/dev/null 2>&1 &
PLAIN_DECOY_PID=$!
# 旁观者 2：其它路径下名字叫 node 的进程，但参数里没有 DIRA/index.mjs（不应命中）
cp -L -- "$BASH_BIN" "$SANDBOX/otherbin/node"
chmod +x "$SANDBOX/otherbin/node"
printf '#!/bin/bash\nwhile :; do sleep 1; done\n' > "$SANDBOX/noise.sh"
printf '#!/bin/bash\nwhile :; do sleep 1; done\n' > "$SANDBOX/noise_target.sh"
"$SANDBOX/otherbin/node" "$SANDBOX/noise_target.sh" >/dev/null 2>&1 &
NODELIKE_DECOY_PID=$!

sleep 0.4
is_alive "$B_PARENT" && pass "旁观 SnowLuma B 存活（PID=$B_PARENT）" || fail "旁观 SnowLuma B 未存活"
is_alive "$PLAIN_DECOY_PID" && pass "旁观普通 bash（参数含 DIRA/index.mjs）存活" || fail "旁观普通 bash 未存活"
is_alive "$NODELIKE_DECOY_PID" && pass "旁观其它目录 node（无绝对 index.mjs 参数）存活" || fail "旁观其它目录 node 未存活"

# ---------- 1) dry-run ----------
LOG_DRY="$SANDBOX/log_dry.log"
CFG_DRY="$SANDBOX/cfg_dry.txt"
lines_before="$(line_count "$MARKER")"
bash "$RESTART" --install-dir "$DIRA" --config-file "$CFG_DRY" --log-file "$LOG_DRY" \
  --dry-run --start-wait-seconds 1 >/dev/null 2>&1
rc=$?
assert_eq "dry-run 退出码为 0" "$rc" "0"
dry="$(cat "$LOG_DRY" 2>/dev/null || true)"
assert_contains "dry-run 日志含 dry-run" "$dry" "dry-run"
assert_contains "dry-run 列出将结束的进程" "$dry" "将结束进程："
assert_contains "dry-run 列出旧父 PID" "$dry" "$OLD_PARENT("
assert_contains "dry-run 列出旧子 PID" "$dry" "$OLD_CHILD_PID("
assert_contains "dry-run 打印原始启动参数 --with-child" "$dry" "--with-child"
assert_contains "dry-run 打印将按原命令启动" "$dry" "dry-run：将以"
if [[ ! -e "$CFG_DRY" ]]; then pass "dry-run 不写目录记录文件"; else fail "dry-run 不应写目录记录文件"; fi
is_alive "$OLD_PARENT" && pass "dry-run 后旧父进程仍存活" || fail "dry-run 后旧父进程被结束了"
is_alive "$OLD_CHILD_PID" && pass "dry-run 后旧子进程仍存活" || fail "dry-run 后旧子进程被结束了"
assert_eq "dry-run 未新起进程（marker 行数不变）" "$(line_count "$MARKER")" "$lines_before"

# ---------- 2) 真实重启 A：应结束旧父子、原命令启动、写配置、只认新 PID ----------
LOG_A="$SANDBOX/log_restart_a.log"
CFG_A="$SANDBOX/cfg_a.txt"
bash "$RESTART" --install-dir "$DIRA" --config-file "$CFG_A" --log-file "$LOG_A" \
  --start-wait-seconds 1 >/dev/null 2>&1
rc=$?
assert_eq "真实重启 A 退出码为 0" "$rc" "0"
la="$(cat "$LOG_A" 2>/dev/null || true)"
assert_contains "日志检测到运行中的原 PID" "$la" "检测到运行中：PID=$OLD_PARENT"
assert_contains "日志含「已启动：」（原命令回放）" "$la" "已启动："
assert_contains "日志含「重启成功：当前进程」" "$la" "重启成功：当前进程"
if is_alive "$OLD_PARENT"; then fail "重启后旧父进程仍存活（PID=$OLD_PARENT）"; else pass "重启后旧父进程已退出"; fi
if is_alive "$OLD_CHILD_PID"; then fail "重启后旧子进程仍存活（PID=$OLD_CHILD_PID）"; else pass "重启后旧子进程已退出"; fi
assert_eq "目录记录内容为 DIRA" "$(cat "$CFG_A" 2>/dev/null || true)" "$DIRA"

# 成功日志里的新 PID 必须存活，且不能是旧 PID
mapfile -t fresh_pairs < <(grep -F '重启成功：当前进程' "$LOG_A" 2>/dev/null | tail -n 1 | grep -oE '[0-9]+\([^)]*\)' || true)
fresh_alive=0
fresh_old=0
for _pair in "${fresh_pairs[@]}"; do
  _fp="${_pair%%(*}"
  if [[ "$_fp" == "$OLD_PARENT" || "$_fp" == "$OLD_CHILD_PID" ]]; then fresh_old=$((fresh_old + 1)); fi
  if is_alive "$_fp"; then fresh_alive=$((fresh_alive + 1)); fi
done
if ((${#fresh_pairs[@]} > 0)); then
  pass "成功日志列出了新进程 PID：${fresh_pairs[*]}"
else
  fail "成功日志未列出任何 PID 对"
fi
if ((fresh_alive >= 1)); then pass "日志列出的新进程存活（$fresh_alive 个）"; else fail "日志列出的新进程不存活"; fi
assert_eq "成功日志里的 PID 不包含旧 PID" "$fresh_old" "0"

sleep 0.3
new_in_dir="$(grep -F "cwd=$DIRA argv=" "$MARKER" 2>/dev/null || true)"
assert_contains "重启后的新进程 cwd=安装目录 DIRA" "$new_in_dir" "cwd=$DIRA argv="
assert_contains "重启后的新进程命令行含 --with-child" "$new_in_dir" "--with-child"
if [[ -n "$(printf '%s' "$new_in_dir" | grep -F -- '--child' || true)" ]]; then
  pass "重启后的新父进程也拉起了子进程（cwd=DIRA）"
else
  fail "重启后未看到新子进程（cwd=DIRA）"
fi
assert_contains "新进程 marker 的父行 argv 仅剩参数（--with-child）" "$new_in_dir" "argv=--with-child"

is_alive "$B_PARENT" && pass "重启 A 后旁观 SnowLuma B 仍存活" || fail "重启 A 误杀了旁观 SnowLuma B"
is_alive "$PLAIN_DECOY_PID" && pass "重启 A 后普通 bash 旁观者仍存活" || fail "重启 A 误杀了普通 bash 旁观者"
is_alive "$NODELIKE_DECOY_PID" && pass "重启 A 后其它目录 node 旁观者仍存活" || fail "重启 A 误杀了其它目录 node 旁观者"

# ---------- 3) 不带 --install-dir：从 --config-file 第一行取目录（dry-run） ----------
LOG_CFG="$SANDBOX/log_cfg.log"
bash "$RESTART" --config-file "$CFG_A" --log-file "$LOG_CFG" --dry-run --start-wait-seconds 1 >/dev/null 2>&1
rc=$?
assert_eq "配置推断 dry-run 退出码为 0" "$rc" "0"
lc="$(cat "$LOG_CFG" 2>/dev/null || true)"
assert_contains "配置推断得到 DIRA" "$lc" "SnowLuma 目录：$DIRA"
assert_contains "配置推断 dry-run 日志含 dry-run" "$lc" "dry-run"

# ---------- 4) 目录无效：退出 2，不写配置 ----------
LOG_BAD="$SANDBOX/log_missing.log"
CFG_BAD="$SANDBOX/cfg_missing.txt"
bash "$RESTART" --install-dir "$SANDBOX/no_such_dir" --config-file "$CFG_BAD" \
  --log-file "$LOG_BAD" --dry-run >/dev/null 2>&1
rc=$?
assert_eq "目录不存在时退出码为 2" "$rc" "2"
assert_contains "目录不存在的日志说明" "$(cat "$LOG_BAD" 2>/dev/null || true)" "未找到 SnowLuma 目录"
if [[ ! -e "$CFG_BAD" ]]; then pass "目录无效时不写配置"; else fail "目录无效时不应写配置"; fi

mkdir -p "$SANDBOX/empty_dir"
LOG_BAD2="$SANDBOX/log_missing2.log"
bash "$RESTART" --install-dir "$SANDBOX/empty_dir" --config-file "$CFG_BAD" \
  --log-file "$LOG_BAD2" --dry-run >/dev/null 2>&1
rc=$?
assert_eq "目录存在但没有 index.mjs 时退出码为 2" "$rc" "2"

# ---------- 5) 安装/卸载脚本 dry-run（不写 /etc，不调用 systemctl） ----------
out_inst="$(bash "$INSTALLER" --app-dir "$APP_DIR" --install-dir "$DIRA" --at 03:30 --dry-run 2>&1)"
rc=$?
assert_eq "installer --dry-run（脚本模式）退出码为 0" "$rc" "0"
assert_contains "installer 生成的 ExecStart 指向实际脚本与 SnowLuma 目录" "$out_inst" "ExecStart=\"$APP_DIR/deploy/snowluma_restart.sh\" --install-dir \"$DIRA\""
assert_contains "installer 生成的 ExecStart 含原命令回放参数占位" "$out_inst" "KillMode=process"
assert_contains "installer --at 03:30 写入 OnCalendar" "$out_inst" "OnCalendar=*-*-* 03:30:00"
out_inst2="$(bash "$INSTALLER" --service-unit snowluma.service --at 02:00 --dry-run 2>&1)"
rc=$?
assert_eq "installer --dry-run（托管器模式）退出码为 0" "$rc" "0"
assert_contains "托管器模式调用 systemctl restart" "$out_inst2" "ExecStart=/usr/bin/systemctl restart snowluma.service"
assert_contains "托管器模式附加 is-active 校验" "$out_inst2" "ExecStartPost=/usr/bin/systemctl is-active --quiet snowluma.service"
assert_not_contains "托管器模式不含 KillMode=process" "$out_inst2" "KillMode=process"
out_un="$(bash "$UNINSTALLER" --dry-run 2>&1)"
rc=$?
assert_eq "uninstaller --dry-run 退出码为 0" "$rc" "0"
assert_contains "uninstaller 会删除 timer" "$out_un" "rm -f /etc/systemd/system/snowluma-restart.timer /etc/systemd/system/snowluma-restart.service"

# ---------- 6) 没有任何可用启动方式：退出 3 ----------
NODEBIN="$SANDBOX/nodepath"
for _t in dirname readlink cat date mkdir sleep grep head; do
  ln -sf "$(command -v "$_t")" "$NODEBIN/$_t"
done
LOG_NL="$SANDBOX/log_nolaunch.log"
CFG_NL="$SANDBOX/cfg_nolaunch.txt"
( export PATH="$NODEBIN"; exec "$BASH_BIN" "$RESTART" --install-dir "$DIRC" --config-file "$CFG_NL" \
    --log-file "$LOG_NL" --start-wait-seconds 1 ) >/dev/null 2>&1
rc=$?
assert_eq "没有可用启动方式时退出码为 3" "$rc" "3"
assert_contains "无启动方式日志" "$(cat "$LOG_NL" 2>/dev/null || true)" "找不到可用的启动方式"
if [[ ! -e "$CFG_NL" ]]; then pass "启动失败时不写目录记录文件"; else fail "启动失败时不应写目录记录文件"; fi

# ---------- 7) 旧进程 SIGKILL 后仍不退出：退出 1，且不启动第二份 ----------
# 做法：把副本里 signal_proc 的那行 kill 换成 ":"（不真发信号），旧进程就会一直活着。
sed 's#kill -"$sig" "$pid" 2>/dev/null || true#:#' "$RESTART" > "$SANDBOX/restart_nokill.sh"
if grep -q 'kill -"\$sig" "\$pid"' "$SANDBOX/restart_nokill.sh"; then
  fail "无法生成「不杀进程」的脚本副本（signal_proc 行未替换）"
else
  pass "已生成「不杀进程」的脚本副本（用于验证退出码 1）"
fi
( cd "$SANDBOX" && exec "$DIRD/node" "$DIRD/index.mjs" --with-child ) &
D_PARENT=$!
_d_before="$(line_count "$MARKER")"
wait_for_lines "$MARKER" "$((_d_before + 2))"
D_CHILD_PID="$(grep -F -- '--child' "$MARKER" | sed -n 's/^pid=\([0-9][0-9]*\).*/\1/p' | tail -n 1)"
LOG_D="$SANDBOX/log_stuck.log"
CFG_D="$SANDBOX/cfg_stuck.txt"
bash "$SANDBOX/restart_nokill.sh" --install-dir "$DIRD" --config-file "$CFG_D" --log-file "$LOG_D" \
  --start-wait-seconds 1 >/dev/null 2>&1
rc=$?
assert_eq "旧进程杀不掉时退出码为 1" "$rc" "1"
ld="$(cat "$LOG_D" 2>/dev/null || true)"
assert_contains "日志说明旧进程 8 秒内未退出" "$ld" "旧进程 8 秒内未退出"
assert_contains "日志说明已发送 SIGKILL" "$ld" "SIGKILL"
assert_contains "日志说明为避免两份未启动新进程" "$ld" "未启动新进程"
is_alive "$D_PARENT" && pass "退出 1 后旧进程确实仍存活（没有假装成功）" || fail "旧进程意外消失"
is_alive "$D_CHILD_PID" && pass "退出 1 后旧子进程仍存活" || fail "旧子进程意外消失"
assert_not_contains "退出 1 的日志不含「重启成功」" "$ld" "重启成功"
assert_not_contains "退出 1 的日志不含「已启动：」" "$ld" "已启动："
_d_after="$(line_count "$MARKER")"
assert_eq "退出 1 时没有新进程写入 marker（未启动第二份）" "$_d_after" "$((_d_before + 2))"
if [[ ! -e "$CFG_D" ]]; then pass "退出 1 时不写目录记录文件"; else fail "退出 1 时不应写目录记录文件"; fi

# ---------- 8) SIGTERM 被忽略 → 8 秒后升级 SIGKILL 成功重启 ----------
( export FAKE_IGNORE_TERM=1; cd "$SANDBOX" && exec "$DIRE/node" "$DIRE/index.mjs" --with-child ) &
E_PARENT=$!
_e_before="$(line_count "$MARKER")"
wait_for_lines "$MARKER" "$((_e_before + 2))"
LOG_E="$SANDBOX/log_ignoreterm.log"
CFG_E="$SANDBOX/cfg_ignoreterm.txt"
bash "$RESTART" --install-dir "$DIRE" --config-file "$CFG_E" --log-file "$LOG_E" \
  --start-wait-seconds 1 >/dev/null 2>&1
rc=$?
assert_eq "忽略 SIGTERM 的旧进程被 SIGKILL 后重启成功（退出码 0）" "$rc" "0"
le="$(cat "$LOG_E" 2>/dev/null || true)"
assert_contains "日志说明旧进程 8 秒内未退出" "$le" "旧进程 8 秒内未退出"
assert_contains "日志说明发送了 SIGKILL" "$le" "发送 SIGKILL"
assert_contains "日志含「重启成功：当前进程」" "$le" "重启成功：当前进程"
if is_alive "$E_PARENT"; then fail "忽略 SIGTERM 的旧父进程仍存活"; else pass "忽略 SIGTERM 的旧父进程最终被结束"; fi
mapfile -t e_pairs < <(grep -F '重启成功：当前进程' "$LOG_E" 2>/dev/null | tail -n 1 | grep -oE '[0-9]+\([^)]*\)' || true)
e_alive=0
for _pair in "${e_pairs[@]}"; do
  if is_alive "${_pair%%(*}"; then e_alive=$((e_alive + 1)); fi
done
if ((e_alive >= 1)); then pass "SIGKILL 升级后新进程存活（$e_alive 个）"; else fail "SIGKILL 升级后新进程不存活"; fi

# ---------- 结果 ----------
echo
echo "=============================================="
echo "结果：PASS=$PASS  FAIL=$FAIL"
if ((FAIL > 0)); then exit 1; fi
exit 0
