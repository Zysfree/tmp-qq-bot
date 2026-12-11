# -*- coding: utf-8 -*-
"""欧卡（Euro Truck Simulator 2 / American Truck Simulator）查询 QQ 机器人。

协议端：SnowLuma（OneBot v11，默认 WS 端口 3001）。
本程序只做两件事：从 WebSocket 读消息事件，调用 TruckersMP API，
再把结果通过同一个 WebSocket 的 send_group_msg / send_private_msg 发回去。

用法：
    python bot.py            # 启动机器人
    python bot.py --check    # 检查配置并测试 TruckersMP API 连通性
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import os
import re
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import quote

try:  # websockets >= 13 的新 asyncio 实现
    from websockets.asyncio.client import connect as ws_connect
except ImportError:  # pragma: no cover - 兼容旧版本
    from websockets import connect as ws_connect

from online_api import OnlineTracker, fmt_online_section
from tmp_api import NotFound, TMPClient, TMPError

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
DATA_DIR = BASE_DIR / "data"
BINDINGS_PATH = DATA_DIR / "bindings.json"

# 路况热点图：EDA serverId -> (请求别名, 显示名, 使用的地图底图)
HEAT_SERVERS = (
    ("sim1", "EU SIM 1", 2, "ets"),
    ("sim2", "EU SIM 2", 41, "ets"),
    ("eupromods1", "ProMods", 50, "promods"),
    ("arc1", "Arcade", 7, "ets"),
)

log = logging.getLogger("ets2bot")

# 发送串行化 + 最小间隔：SnowLuma 用 SQLite 缓存消息，
# 短时间内多个写操作（含我们连续发图）抢锁会报 SQLITE_BUSY，
# 这里串行发送并留一点间隔，降低撞锁概率。
_SEND_LOCK = asyncio.Lock()
_SEND_MIN_GAP = 0.35
_last_send_at = 0.0


async def _pace_send() -> None:
    global _last_send_at
    wait = _SEND_MIN_GAP - (time.monotonic() - _last_send_at)
    if wait > 0:
        await asyncio.sleep(wait)
    _last_send_at = time.monotonic()

DEFAULTS = {
    "ws_url": "ws://127.0.0.1:3001",
    "access_token": "",
    "prefixes": ["欧卡", "/欧卡"],   # 触发词（群内已不强制，可省略）
    "group_whitelist": [],    # 群聊白名单：只有这些群会响应，为空则所有群都不回复
    "private_chat": False,    # 是否回复私聊消息（默认关闭）
    "game": "ETS2",          # ETS2 / ATS / both
    "send_avatar": False,    # 玩家查询时附带头像图片
    "cooldown_seconds": 3,   # 同一用户查询冷却
    "cache_seconds": 60,     # API 结果缓存时间
    "request_timeout": 15,   # TMP API 超时（秒）
    "max_servers": 0,        # 服务器列表最多显示几条，0 = 全部
}

CQ_RE = re.compile(r"\[CQ:([A-Za-z0-9_.\-]+)(?:,([^\]]*))?\]")


def _image_file(source: str) -> str:
    """本地路径转 base64://，网络 URL 原样返回。"""
    if source.startswith(("http://", "https://", "base64://", "file://")):
        return source
    path = Path(source)
    if path.is_file():
        return "base64://" + base64.b64encode(path.read_bytes()).decode("ascii")
    return source

# 只允许主命令词触发，不再提供别名（避免「位置/在哪/查/help」等误触发）
ALIASES = {
    "bind": {"绑定"},
    "online": {"定位"},
    "query": {"查询"},
    "menu": {"菜单"},
    "servers": {"服务器"},
    "unbind": {"解绑"},
    "traffic_s1": {"路况s1"},
    "traffic_s2": {"路况s2"},
    "traffic_p": {"路况p"},
    "traffic_a": {"路况a"},
}

TRAFFIC_ACTIONS = {
    "traffic_s1": ("sim1",),
    "traffic_s2": ("sim2",),
    "traffic_p": ("eupromods1",),
    "traffic_a": ("arc1",),
}

# 命令词 -> 内部动作名（预建，避免每条消息线性遍历 ALIASES）
ACTION_OF_WORD = {word: name for name, words in ALIASES.items() for word in words}


# ---------------------------------------------------------------- 工具函数

def load_config() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text("utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
        except (ValueError, OSError) as exc:
            raise SystemExit(f"配置文件读取失败：{CONFIG_PATH}（{exc}）")
    else:
        CONFIG_PATH.write_text(
            json.dumps(DEFAULTS, ensure_ascii=False, indent=2) + "\n", "utf-8"
        )
        log.info("已生成默认配置：%s，请检查后重启", CONFIG_PATH)
    if not isinstance(cfg.get("prefixes"), list) or not cfg["prefixes"]:
        cfg["prefixes"] = list(DEFAULTS["prefixes"])
    return cfg


def load_bindings() -> dict:
    try:
        data = json.loads(BINDINGS_PATH.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError, OSError):
        return {}


def save_bindings(bindings: dict) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    tmp = BINDINGS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(bindings, ensure_ascii=False, indent=2), "utf-8")
    os.replace(tmp, BINDINGS_PATH)


def cq_unescape(text: str) -> str:
    return (
        text.replace("&#91;", "[")
        .replace("&#93;", "]")
        .replace("&#44;", ",")
        .replace("&amp;", "&")
    )


def extract_text(message, self_id: str) -> tuple[str, bool]:
    """从 OneBot 消息（数组或 CQ 字符串）中取出纯文本，并判断是否 @ 了机器人。"""
    self_id = str(self_id or "")
    mentioned = False

    if isinstance(message, str):
        for match in CQ_RE.finditer(message):
            if match.group(1) == "at":
                params = dict(
                    part.split("=", 1)
                    for part in (match.group(2) or "").split(",")
                    if "=" in part
                )
                if str(params.get("qq", "")) == self_id:
                    mentioned = True
        return cq_unescape(CQ_RE.sub("", message)).strip(), mentioned

    parts: list[str] = []
    for seg in message or []:
        if not isinstance(seg, dict):
            continue
        seg_type = seg.get("type")
        data = seg.get("data") or {}
        if seg_type == "text":
            parts.append(str(data.get("text", "")))
        elif seg_type == "at":
            qq = str(data.get("qq", ""))
            if qq == self_id:
                mentioned = True
            elif qq == "all":
                parts.append("@全体成员 ")
            else:
                parts.append(f"@{qq} ")
    return cq_unescape("".join(parts)).strip(), mentioned


def parse_command(
    text: str,
    mentioned: bool,
    is_private: bool,
    prefixes: list[str],
    bare_ok: bool = False,
) -> tuple[str, list[str]] | None:
    """解析命令，返回 (命令, 参数列表)；不需要响应的消息返回 None。

    bare_ok=True 时群消息不要求触发词：白名单群内直接发命令即可。
    """
    t = text.strip()
    body = None
    for prefix in prefixes:
        if t.startswith(prefix):
            body = t[len(prefix):].strip()
            break
    if body is None:
        if not (mentioned or is_private or bare_ok):
            return None
        body = t

    if not body:
        return ("help", [])

    body = body.replace("\u3000", " ")
    parts = body.split()
    return parts[0].lower(), parts[1:]


def _fmt_km(value) -> str | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v <= 0:  # 0 视为未公开（与 aktmp 一致，不显示）
        return None
    return f"{v:,.0f} km"


def _fmt_time(value) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) >= 16 and s[4] == "-" and s[7] == "-":
        return s[:16]
    return s[:19]


def player_facts(player: dict, extra: dict | None = None) -> dict:
    """把玩家信息整理成渲染无关的事实字典；未公开的字段为 None/空。"""
    extra = extra or {}
    facts: dict = {}
    facts["steam"] = player.get("steamID64") or extra.get("steamId")
    facts["join_date"] = str(player.get("joinDate") or "")[:10]
    facts["group"] = player.get("groupName") or extra.get("groupName")
    facts["sponsor"] = None
    if extra.get("isSponsor") and not extra.get("sponsorHide"):
        facts["sponsor"] = str(extra.get("sponsorCumulativeAmount") or "")
    facts["total"] = _fmt_km(extra.get("mileage"))
    ets = _fmt_km(extra.get("mileageEts2"))
    ats = _fmt_km(extra.get("mileageAts"))
    facts["mileage_parts"] = " / ".join(
        part
        for part in (f"ETS2 {ets}" if ets else "", f"ATS {ats}" if ats else "")
        if part
    )
    facts["today"] = _fmt_km(extra.get("todayMileage"))
    today_ets = _fmt_km(extra.get("todayMileageEts2"))
    today_ats = _fmt_km(extra.get("todayMileageAts"))
    facts["today_parts"] = " / ".join(
        part
        for part in (
            f"ETS2 {today_ets}" if today_ets else "",
            f"ATS {today_ats}" if today_ats else "",
        )
        if part
    )
    facts["last"] = _fmt_time(extra.get("lastOnlineTime"))

    vtc = player.get("vtc") or {}
    facts["vtc"] = None
    if vtc.get("inVTC"):
        facts["vtc"] = {
            "tag": vtc.get("tag") or "",
            "name": vtc.get("name") or extra.get("vtcName") or "",
            "id": vtc.get("id") or extra.get("vtcId"),
            "member": vtc.get("memberID") or extra.get("vtcMemberId"),
            "role": extra.get("vtcRole"),
            "join": _fmt_time(extra.get("vtcJoinTime")),
        }

    facts["history"] = []
    for item in extra.get("vtcHistory") or player.get("vtcHistory") or []:
        if not isinstance(item, dict):
            continue
        name = item.get("vtcName") or item.get("name")
        if not name:
            continue
        facts["history"].append(
            {
                "name": name,
                "joined": _fmt_time(item.get("joinTime") or item.get("vtcJoinTime")),
                "left": _fmt_time(item.get("leaveTime")),
            }
        )
        if len(facts["history"]) >= 5:
            break

    facts["ban"] = None
    if not extra.get("banHide"):
        if player.get("banned"):
            facts["ban"] = ("banned", _fmt_time(player.get("bannedUntil")))
        elif player.get("bansCount"):
            facts["ban"] = ("history", int(player["bansCount"]))
        elif "banned" in player or "bansCount" in player:
            facts["ban"] = ("none", None)

    facts["achievements"] = len(player.get("achievements") or extra.get("achievements") or [])
    facts["awards"] = len(player.get("awards") or [])
    return facts


def fmt_player(player: dict, extra: dict | None = None) -> str:
    """玩家详情（文本版；图片渲染失败时兜底用）。"""
    extra = extra or {}
    facts = player_facts(player, extra)
    lines = ["【玩家信息】"]
    lines.append(f"昵称：{player.get('name') or extra.get('name') or '未知'}")
    lines.append(f"TMP ID：{player.get('id')}")
    if facts["steam"]:
        lines.append(f"SteamID64：{facts['steam']}")
    if facts["join_date"]:
        lines.append(f"注册日期：{facts['join_date']}")
    if facts["group"]:
        lines.append(f"身份：{facts['group']}")
    if facts["sponsor"] is not None:
        lines.append("赞助者" + (f"（累计 {facts['sponsor']}）" if facts["sponsor"] else ""))
    if facts["total"]:
        lines.append(f"总里程：{facts['total']}")
    if facts["mileage_parts"]:
        lines.append("里程明细：" + facts["mileage_parts"])
    if facts["today"]:
        lines.append(f"今日里程：{facts['today']}")
    if facts["today_parts"]:
        lines.append("今日明细：" + facts["today_parts"])
    if facts["last"]:
        lines.append(f"最后在线：{facts['last']}")
    vtc = facts["vtc"]
    if vtc:
        details = []
        if vtc["id"]:
            details.append(f"ID {vtc['id']}")
        if vtc["member"]:
            details.append(f"成员号 {vtc['member']}")
        if vtc["join"]:
            details.append(f"加入时间 {vtc['join']}")
        if vtc["role"]:
            details.append(f"身份 {vtc['role']}")
        head = f"VTC：{vtc['tag']} " if vtc["tag"] else "VTC："
        lines.append(head + str(vtc["name"]) + (f"（{'，'.join(details)}）" if details else ""))
    else:
        lines.append("VTC：未加入车队")
    for item in facts["history"]:
        tail = ""
        if item["joined"] and item["left"]:
            tail = f"（加入 {item['joined']}，离开 {item['left']}）"
        elif item["joined"]:
            tail = f"（加入 {item['joined']}）"
        elif item["left"]:
            tail = f"（离开 {item['left']}）"
        lines.append(f"VTC历史：{item['name']}{tail}")
    ban = facts["ban"]
    if ban and ban[0] == "banned":
        lines.append("封禁：当前封禁中" + (f"（至 {ban[1]}）" if ban[1] else ""))
    elif ban and ban[0] == "history":
        lines.append(f"封禁：历史 {ban[1]} 次，当前正常")
    elif ban:
        lines.append("封禁：无")
    if facts["achievements"] or facts["awards"]:
        lines.append(f"成就 {facts['achievements']} 项 · 奖项 {facts['awards']} 项")
    return "\n".join(lines)


def player_rows(player: dict, extra: dict | None = None, loc: dict | None = None) -> list[tuple[str, str]]:
    """玩家卡片行：(标签, 值)，未公开的字段自动跳过。"""
    extra = extra or {}
    facts = player_facts(player, extra)
    rows: list[tuple[str, str]] = []
    if loc is None:
        status = "未知（在线接口异常）"
    elif loc.get("online"):
        city = (loc.get("city") or {}).get("name") or ""
        parts = [part for part in (loc.get("server"), city) if part]
        status = "在线" + (" · " + " · ".join(parts) if parts else "")
    else:
        status = "离线"
    rows.append(("在线状态", status))
    if facts["steam"]:
        rows.append(("SteamID64", str(facts["steam"])))
    if facts["join_date"]:
        rows.append(("注册日期", facts["join_date"]))
    if facts["group"]:
        rows.append(("身份", str(facts["group"])))
    if facts["sponsor"] is not None:
        rows.append(("赞助者", f"是（累计 {facts['sponsor']}）" if facts["sponsor"] else "是"))
    if facts["total"]:
        rows.append(("总里程", str(facts["total"])))
    if facts["today"]:
        rows.append(("今日里程", str(facts["today"])))
    if facts["last"]:
        rows.append(("最后在线", str(facts["last"])))
    vtc = facts["vtc"]
    if vtc:
        details = []
        if vtc["id"]:
            details.append(f"ID {vtc['id']}")
        if vtc["member"]:
            details.append(f"成员号 {vtc['member']}")
        value = (f"{vtc['tag']} " if vtc["tag"] else "") + str(vtc["name"])
        if details:
            value += f"（{'，'.join(details)}）"
        rows.append(("VTC", value))
        if vtc["role"]:
            rows.append(("VTC 角色", str(vtc["role"])))
        if vtc["join"]:
            rows.append(("VTC 加入时间", str(vtc["join"])))
    else:
        rows.append(("VTC", "未加入车队"))
    for index, item in enumerate(facts["history"], 1):
        tail = ""
        if item["joined"] and item["left"]:
            tail = f"（{item['joined']} ~ {item['left']}）"
        elif item["joined"]:
            tail = f"（加入 {item['joined']}）"
        elif item["left"]:
            tail = f"（离开 {item['left']}）"
        rows.append((f"VTC 历史 {index}", f"{item['name']}{tail}"))
    ban = facts["ban"]
    if ban and ban[0] == "banned":
        rows.append(("封禁", "当前封禁中" + (f"（至 {ban[1]}）" if ban[1] else "")))
    elif ban and ban[0] == "history":
        rows.append(("封禁", f"历史 {ban[1]} 次，当前正常"))
    elif ban:
        rows.append(("封禁", "无"))
    if facts["achievements"] or facts["awards"]:
        rows.append(("成就 / 奖项", f"{facts['achievements']} 项 / {facts['awards']} 项"))
    return rows


def fmt_servers(servers: list, game: str, max_servers: int) -> str:
    if game == "both":
        selected = [s for s in servers if s.get("game") in ("ETS2", "ATS")]
        title = "【ETS2 / ATS 服务器状态】"
    else:
        selected = [s for s in servers if s.get("game") == game]
        title = f"【{game} 服务器状态】"

    if not selected:
        return f"{title}\n当前没有可用的服务器数据。"

    selected.sort(key=lambda s: (s.get("displayorder") or 999, s.get("name") or ""))
    if max_servers and len(selected) > max_servers:
        shown = selected[:max_servers]
    else:
        shown = selected

    lines = [title + time.strftime("%m-%d %H:%M")]
    total_players = total_capacity = 0
    for srv in shown:
        name = srv.get("name") or srv.get("shortname") or "未知服务器"
        short = srv.get("shortname")
        label = f"{short}（{name}）" if short and short != name else name
        if srv.get("online") is False:
            lines.append(f"{label}：离线")
            continue
        players = srv.get("players") or 0
        capacity = srv.get("maxplayers") or 0
        total_players += players
        total_capacity += capacity
        line = f"{label}：{players}/{capacity}"
        queue = srv.get("queue") or 0
        if queue:
            line += f" · 排队 {queue}"
        lines.append(line)

    if len(shown) < len(selected):
        lines.append(f"（还有 {len(selected) - len(shown)} 个服务器未显示）")
    if total_capacity:
        lines.append(f"合计在线：{total_players} / {total_capacity}")
    return "\n".join(lines)


# ---------------------------------------------------------------- OneBot 客户端

class OneBotClient:
    """极简 OneBot v11 正向 WebSocket 客户端。"""

    def __init__(self, url: str, token: str, on_event) -> None:
        self.url = url
        self.token = token
        self.on_event = on_event
        self.ws = None
        self.pending: dict[str, asyncio.Future] = {}
        self._hello_task: asyncio.Task | None = None

    def _uri(self) -> str:
        if not self.token:
            return self.url
        sep = "&" if "?" in self.url else "?"
        return f"{self.url}{sep}access_token={quote(self.token)}"

    async def run(self) -> None:
        backoff = 1.0
        while True:
            try:
                async with ws_connect(
                    self._uri(), max_size=8 * 1024 * 1024, open_timeout=10
                ) as ws:
                    self.ws = ws
                    backoff = 1.0
                    log.info("已连接协议端：%s", self.url)
                    self._hello_task = asyncio.create_task(self._hello())
                    async for raw in ws:
                        self._dispatch(raw)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # 连不上 / 断开 / 令牌错误
                reason = str(exc).strip().rstrip("。.")
                hint = "（令牌不匹配或 WS 服务未开启？）" if "401" in reason or "403" in reason else ""
                log.warning("连接协议端失败或断开：%s%s，%.0f 秒后重连", reason, hint, backoff)
            finally:
                self.ws = None
                if self._hello_task and not self._hello_task.done():
                    self._hello_task.cancel()
                for fut in list(self.pending.values()):
                    if not fut.done():
                        fut.set_exception(ConnectionError("协议端连接已断开"))
                self.pending.clear()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)

    async def _hello(self) -> None:
        try:
            resp = await self.call("get_login_info")
            data = resp.get("data") or {}
            log.info("当前登录 QQ：%s（%s）", data.get("nickname"), data.get("user_id"))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.debug("get_login_info 失败：%s", exc)

    def _dispatch(self, raw) -> None:
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return
        echo = data.get("echo")
        if echo is not None and echo in self.pending:
            fut = self.pending.pop(echo)
            if not fut.done():
                fut.set_result(data)
            return
        if data.get("post_type") == "message":
            asyncio.create_task(self.on_event(data))

    async def call(self, action: str, **params):
        ws = self.ws
        if ws is None:
            raise ConnectionError("当前未连接协议端")
        echo = uuid.uuid4().hex
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self.pending[echo] = fut
        try:
            await ws.send(
                json.dumps(
                    {"action": action, "params": params, "echo": echo},
                    ensure_ascii=False,
                )
            )
            resp = await asyncio.wait_for(fut, timeout=15)
            if resp.get("retcode", 0) != 0:
                log.warning(
                    "协议端返回错误：action=%s retcode=%s msg=%s",
                    action, resp.get("retcode"), resp.get("message") or resp.get("wording"),
                )
            return resp
        finally:
            self.pending.pop(echo, None)


# ---------------------------------------------------------------- 机器人

class Bot:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.prefixes = [str(p) for p in cfg["prefixes"] if p]
        self.group_whitelist = {
            str(g).strip() for g in (cfg.get("group_whitelist") or []) if str(g).strip()
        }
        self.game = str(cfg.get("game") or "ETS2")
        self.private_chat = bool(cfg.get("private_chat", False))
        self.cooldown = float(cfg.get("cooldown_seconds") or 0)
        self.cache_seconds = float(cfg.get("cache_seconds") or 0)
        self.max_servers = int(cfg.get("max_servers") or 0)
        self.send_avatar = bool(cfg.get("send_avatar", False))
        self.bindings = load_bindings()
        self.cache: dict[tuple, tuple[float, object]] = {}
        self.cooldowns: dict[str, float] = {}
        self.self_id = ""
        self.tmp: TMPClient | None = None
        self.tracker: OnlineTracker | None = None
        self.ob: OneBotClient | None = None
        self._hello_task: asyncio.Task | None = None

    # -------------------------------------------------------- 生命周期

    async def run(self) -> None:
        self.tmp = TMPClient(timeout=float(self.cfg.get("request_timeout") or 15))
        self.tracker = OnlineTracker(
            timeout=float(self.cfg.get("request_timeout") or 15), data_dir=DATA_DIR
        )
        self.ob = OneBotClient(
            str(self.cfg.get("ws_url") or ""),
            str(self.cfg.get("access_token") or ""),
            self.on_event,
        )
        log.info("欧卡查询机器人已启动（游戏=%s，私聊=%s）",
                 self.game, "开启" if self.private_chat else "关闭")
        try:
            await self.ob.run()
        finally:
            await self.tmp.close()
            await self.tracker.close()

    # -------------------------------------------------------- 收发

    async def send(
        self,
        ev: dict,
        text: str,
        image: str | None = None,
        force_image: bool = False,
        images: list[str] | None = None,
    ) -> None:
        assert self.ob is not None
        segs: list[dict] = []
        if images:
            # images 与 image 二选一：调用方不要同时传，这里以 images 为准
            for item in images:
                segs.append({"type": "image", "data": {"file": _image_file(item)}})
        elif image and (force_image or self.send_avatar):
            segs.append({"type": "image", "data": {"file": _image_file(image)}})
        if text:
            segs.append({"type": "text", "data": {"text": text}})
        if not segs:
            return
        async with _SEND_LOCK:
            await _pace_send()
            if ev.get("message_type") == "group":
                await self.ob.call(
                    "send_group_msg", group_id=ev.get("group_id"), message=segs
                )
            else:
                await self.ob.call(
                    "send_private_msg", user_id=ev.get("user_id"), message=segs
                )

    # -------------------------------------------------------- 事件

    async def on_event(self, ev: dict) -> None:
        try:
            if ev.get("post_type") != "message":
                return
            message_type = ev.get("message_type")
            if message_type not in ("group", "private"):
                return
            if ev.get("self_id"):
                self.self_id = str(ev["self_id"])

            if message_type == "group" and not self._group_allowed(str(ev.get("group_id"))):
                return  # 不在白名单的群：不回复
            if message_type == "private" and not self.private_chat:
                return  # 私聊默认不回复

            text, mentioned = extract_text(ev.get("message"), self.self_id)
            if message_type == "group" and not text.strip() and not mentioned:
                return  # 图片/表情等无文字消息：不回复

            parsed = parse_command(
                text,
                mentioned,
                message_type == "private",
                self.prefixes,
                bare_ok=True,
            )
            if parsed is None:
                return

            cmd, args = parsed
            action = ACTION_OF_WORD.get(cmd)
            if action is None:
                return  # 不在命令列表里的闲聊：静默不回复

            user = str(ev.get("user_id"))
            now = time.monotonic()
            if (action in TRAFFIC_ACTIONS or action in ("servers", "online", "query")) and self.cooldown:
                last = self.cooldowns.get(user)
                if last is not None and now - last < self.cooldown:
                    if now - last > 1:
                        await self.send(
                            ev, f"查询太快啦，{self.cooldown:.0f} 秒后再试。"
                        )
                    return
                self.cooldowns[user] = now
                if len(self.cooldowns) > 1000:
                    self.cooldowns = {
                        uid: at
                        for uid, at in self.cooldowns.items()
                        if now - at < self.cooldown * 4
                    }

            await self._dispatch(ev, action, args)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("处理消息失败：%s", ev.get("message_id"))
            try:
                await self.send(ev, "查询出错了，请稍后再试。")
            except Exception:
                pass

    def _group_allowed(self, group_id: str) -> bool:
        """群聊白名单：空列表表示所有群都不回复。"""
        return group_id in self.group_whitelist

    async def _dispatch(self, ev: dict, action: str, args: list[str]) -> None:
        if action == "servers":
            await self._cmd_servers(ev)
        elif action == "online":
            await self._cmd_online(ev, args)
        elif action == "query":
            await self._cmd_query(ev, args)
        elif action == "menu":
            await self._cmd_menu(ev)
        elif action == "bind":
            await self._cmd_bind(ev, args)
        elif action == "unbind":
            await self._cmd_unbind(ev)
        elif action in TRAFFIC_ACTIONS:
            await self._cmd_traffic(ev, TRAFFIC_ACTIONS[action])

    # -------------------------------------------------------- 查询

    async def _cached(self, key: tuple, factory):
        now = time.monotonic()
        hit = self.cache.get(key)
        if hit and hit[0] > now:
            return hit[1]
        value = await factory()
        if self.cache_seconds > 0:
            self.cache[key] = (now + self.cache_seconds, value)
            if len(self.cache) > 512:
                live = {k: v for k, v in self.cache.items() if v[0] > now}
                if len(live) > 512:
                    keep = sorted(live.items(), key=lambda kv: kv[1][0])[-512:]
                    live = dict(keep)
                self.cache = live
        return value

    async def _get_player(self, key: str) -> dict:
        self._check_clients()
        try:
            return await self._cached(("player", key), lambda: self.tmp.get_player(key))
        except NotFound:
            raise
        except TMPError as exc:
            log.warning("TruckersMP 官方接口不可用（%s），尝试 EVM 备用源", exc)
            return await self.tracker.player_info(key)

    def _check_clients(self) -> None:
        assert self.tmp is not None
        assert self.tracker is not None

    async def _get_player_extra(self, tmp_id: str) -> dict | None:
        """EVM 玩家详情（里程、最后在线、VTC 加入时间/历史等）；失败时静默跳过。"""
        if self.tracker is None:
            return None
        try:
            return await self._cached(
                ("extra", tmp_id), lambda: self.tracker.player_extra(tmp_id)
            )
        except (TMPError, NotFound) as exc:
            log.debug("EVM 玩家详情不可用：%s", exc)
            return None

    async def _resolve_player(self, ev: dict, args: list[str]):
        """解析 定位/查询 的目标玩家：返回 (player, extra, loc)，出错时已回复并返回 None。"""
        self._check_clients()
        key = args[0] if args else None
        if key is not None:
            if not key.isdigit():
                await self.send(ev, "用法：定位/查询 [TMP ID]（纯数字；省略时查询自己绑定的账号）")
                return None
        else:
            bound = self.bindings.get(str(ev.get("user_id")))
            if not bound:
                await self.send(ev, "用法：定位/查询 [TMP ID]，或先「绑定 <TMP ID>」再直接发命令。")
                return None
            key = str(bound.get("player_id"))
        try:
            player = await self._get_player(key)
        except NotFound:
            await self.send(ev, f"没找到 ID 为 {key} 的玩家，请确认 TMP ID / SteamID64。")
            return None
        except TMPError as exc:
            await self.send(ev, f"查询失败：{exc}")
            return None
        tmp_id = str(player.get("id"))
        extra = await self._get_player_extra(tmp_id)
        try:
            loc = await self.tracker.locate(tmp_id)
        except TMPError as exc:
            log.warning("在线状态查询失败：%s", exc)
            loc = None
        return player, extra, loc

    async def _cmd_online(self, ev: dict, args: list[str]) -> None:
        resolved = await self._resolve_player(ev, args)
        if resolved is None:
            return
        player, _extra, loc = resolved
        tmp_id = str(player.get("id"))
        if not (loc and loc.get("online") and loc.get("x") is not None):
            await self.send(ev, "该玩家当前不在线，无法生成定位图；可发送「查询」查看资料卡。")
            return
        try:
            from heatmap import render_location_zoom
        except ImportError:
            await self.send(ev, "生成位置图失败（缺少渲染模块）。")
            return
        map_type = "promods" if str(loc.get("server_id")) == "50" else "ets"
        city_name = (loc.get("city") or {}).get("name") or ""
        subtitle = " · ".join(part for part in (loc.get("server"), city_name) if part)
        out = DATA_DIR / f"loc_{tmp_id}.jpg"
        url = str(player.get("smallAvatar") or player.get("avatar") or "")
        try:
            info = await asyncio.to_thread(
                render_location_zoom,
                str(player.get("name") or tmp_id),
                float(loc["x"]),
                float(loc["y"]),
                map_type,
                out,
                subtitle,
                heading=loc.get("heading"),
                tmp_id=tmp_id,
                avatar_url=url,
            )
        except Exception:
            log.exception("生成玩家位置图失败")
            await self.send(ev, "生成位置图失败，请稍后再试。")
            return
        await self.send(ev, "", images=[info["path"]], force_image=True)

    async def _cmd_query(self, ev: dict, args: list[str]) -> None:
        resolved = await self._resolve_player(ev, args)
        if resolved is None:
            return
        player, extra, loc = resolved
        tmp_id = str(player.get("id"))
        rows = player_rows(player, extra, loc)
        url = str(player.get("smallAvatar") or player.get("avatar") or "")
        avatar = None
        try:
            from heatmap import _avatar_image

            avatar = await asyncio.to_thread(_avatar_image, tmp_id, url)
        except Exception:
            avatar = None
        try:
            from dashboard import render_player_card

            info = await asyncio.to_thread(
                render_player_card,
                rows,
                DATA_DIR / f"player_{tmp_id}.jpg",
                str(player.get("name") or tmp_id),
                tmp_id,
                bool(loc.get("online")) if loc is not None else None,
                str((loc or {}).get("server") or ""),
                avatar,
            )
        except Exception:
            log.exception("生成玩家信息卡片失败")
            await self.send(
                ev, fmt_player(player, extra) + "\n\n【在线状态】\n" + fmt_online_section(loc)
            )
            return
        await self.send(ev, "", images=[info["path"]], force_image=True)

    async def _cmd_menu(self, ev: dict) -> None:
        rows = [
            ("定位 [TMP ID]", "只发 3 km 位置图（省略 ID 查自己绑定的账号）"),
            ("查询 [TMP ID]", "玩家资料卡：在线状态/里程/VTC/封禁等"),
            ("绑定 [TMP ID]", "绑定自己的 TMP ID，之后可省略 ID"),
            ("解绑", "解除绑定"),
            ("服务器", "服务器状态与 24 小时在线人数趋势图"),
            ("路况s1/s2/p/a", "各服务器玩家热度图（sim1/sim2/promods/arcade）"),
            ("菜单", "显示本菜单"),
        ]
        image: str | None = None
        try:
            from dashboard import render_menu

            info = await asyncio.to_thread(
                render_menu, rows, DATA_DIR / "menu.jpg"
            )
            image = info["path"]
        except Exception:
            log.exception("生成菜单图片失败")
        if image:
            await self.send(ev, "", image=image, force_image=True)
        else:
            lines = ["【菜单】"] + [f"{cmd} —— {desc}" for cmd, desc in rows]
            await self.send(ev, "\n".join(lines))

    async def _cmd_servers(self, ev: dict) -> None:
        self._check_clients()
        servers: list | None = None
        try:
            servers = await self._cached(("servers", "evm"), self.tracker.server_list)
        except TMPError as exc:
            log.warning("EVM 服务器列表不可用（%s），改用官方 API", exc)
        if not servers:
            try:
                servers = await self._cached(
                    ("servers", self.game), self.tmp.get_servers
                )
            except TMPError as exc:
                await self.send(ev, f"查询失败：{exc}")
                return
            await self.send(ev, fmt_servers(servers, self.game, self.max_servers))
            return

        image: str | None = None
        try:
            from dashboard import render_dashboard

            info = await asyncio.to_thread(
                render_dashboard, servers, DATA_DIR / "server_dashboard.jpg"
            )
            image = info["path"]
        except Exception:
            log.exception("生成服务器趋势图失败")
        if image:
            await self.send(ev, "", image=image, force_image=True)
        else:
            await self.send(ev, fmt_servers(servers, self.game, self.max_servers))

    async def _cmd_traffic(self, ev: dict, keys: tuple[str, ...] | None = None) -> None:
        self._check_clients()
        try:
            from heatmap import render_player_heatmap
        except ImportError:
            await self.send(ev, "生成热点图需要 Pillow，请先执行 pip install Pillow。")
            return

        try:
            groups = await self._cached(("heat", "players"), self._fetch_heat_players)
        except TMPError as exc:
            await self.send(ev, f"路况查询失败：{exc}")
            return
        if keys:
            groups = [g for g in groups if g[0] in keys]
        if not any(players for _key, _label, _map, players in groups):
            if keys:
                names = "、".join(
                    label for key, label, _sid, _map in HEAT_SERVERS if key in keys
                )
                await self.send(ev, f"{names} 暂时没有可展示的在线玩家数据，请稍后再试。")
            else:
                await self.send(ev, "暂时拿不到在线玩家数据，请稍后再试。")
            return

        async def render_one(key, label, map_type, players):
            if not players:
                return None
            out = DATA_DIR / f"heat_{key}.jpg"
            info = await asyncio.to_thread(
                render_player_heatmap,
                players,
                map_type,
                out,
                f"{label} · 玩家热度",
                f"在线 {len(players)} 人 · 红点 = 玩家 · 数据 EvmAPI / TMP 官方地图",
            )
            return label, len(players), info["hotspots"], str(out)

        try:
            results = await asyncio.gather(*(render_one(*g) for g in groups))
        except Exception:
            log.exception("路况热点图生成失败")
            await self.send(ev, "热点图生成失败，请稍后再试。")
            return
        rendered = [r for r in results if r]
        images = [r[3] for r in rendered]
        await self.send(ev, "", images=images, force_image=True)

    async def _fetch_heat_players(self) -> list[tuple[str, str, str, list[dict]]]:
        """拉一次全部在线玩家坐标，按服务器分组；接口失败时各组为空。"""
        try:
            players = await self.tracker.player_positions("sim1")
        except Exception as exc:
            log.warning("玩家位置数据不可用：%s", exc)
            return [(key, label, map_type, []) for key, label, _sid, map_type in HEAT_SERVERS]
        groups: list[tuple[str, str, str, list[dict]]] = []
        for key, label, sid, map_type in HEAT_SERVERS:
            subset = [p for p in players if p.get("server") == str(sid)]
            groups.append((key, label, map_type, subset))
        return groups

    async def _cmd_bind(self, ev: dict, args: list[str]) -> None:
        if not args or not args[0].isdigit():
            await self.send(ev, "用法：绑定 <TMP ID 或 SteamID64>")
            return
        try:
            player = await self._get_player(args[0])
        except NotFound:
            await self.send(ev, f"没找到 ID 为 {args[0]} 的玩家，绑定失败。")
            return
        except TMPError as exc:
            await self.send(ev, f"查询失败：{exc}")
            return
        user = str(ev.get("user_id"))
        self.bindings[user] = {
            "player_id": player.get("id"),
            "name": player.get("name"),
            "ts": int(time.time()),
        }
        try:
            save_bindings(self.bindings)
        except OSError as exc:
            log.warning("保存绑定失败：%s", exc)
        await self.send(
            ev,
            f"绑定成功：{player.get('name')}（TMP ID {player.get('id')}）。"
            "以后发「定位」即可查询自己和在线状态。",
        )

    async def _cmd_unbind(self, ev: dict) -> None:
        user = str(ev.get("user_id"))
        if self.bindings.pop(user, None) is None:
            await self.send(ev, "你还没有绑定。")
            return
        try:
            save_bindings(self.bindings)
        except OSError as exc:
            log.warning("保存绑定失败：%s", exc)
        await self.send(ev, "已解绑。")


# ---------------------------------------------------------------- 入口

async def run_check(cfg: dict) -> int:
    client = TMPClient(timeout=float(cfg.get("request_timeout") or 15))
    tracker = OnlineTracker(
        timeout=float(cfg.get("request_timeout") or 15), data_dir=DATA_DIR
    )
    try:
        source = "官方 API"
        try:
            servers = await client.get_servers()
        except TMPError as exc:
            print(f"官方 API 不可用（{exc}），尝试备用源 …")
            servers = await tracker.server_list()
            source = "EVM 备用源"
        online = sum(1 for s in servers if s.get("online"))
        print(f"服务器数据正常（{source}）：{len(servers)} 个服务器，{online} 个在线")
        cities = tracker.city_counts()
        if cities:
            print("城市坐标数据：" + "，".join(f"{g} {n} 座" for g, n in cities.items()))
        else:
            print("城市坐标数据：缺失（data/cities_eu.json），定位将只显示坐标")
        print(f"协议端地址：{cfg.get('ws_url')}")
        print("访问令牌：" + ("已设置" if cfg.get("access_token") else "未设置"))
        whitelist = cfg.get("group_whitelist") or []
        print(
            f"群聊白名单：{len(whitelist)} 个群"
            + ("" if whitelist else "（为空：所有群聊都不会回复）")
        )
        print("私聊回复：" + ("开启" if cfg.get("private_chat") else "关闭"))
        try:
            from heatmap import MAP_TYPES, load_meta

            sizes = []
            for map_type in MAP_TYPES:
                meta = load_meta(map_type)
                sizes.append(f"{map_type.upper()} {meta['width']}x{meta['height']}")
            print("路况底图：" + "，".join(sizes) + "（OK）")
        except Exception as exc:
            print(f"路况底图：缺失或损坏（{exc}）；请运行 python bake_map.py 重新生成")
        return 0
    except TMPError as exc:
        print(f"数据接口不可用：{exc}")
        return 1
    finally:
        await client.close()
        await tracker.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="欧卡查询 QQ 机器人（SnowLuma / OneBot v11）")
    parser.add_argument("--check", action="store_true", help="检查配置与 API 连通性")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s | %(message)s",
        datefmt="%m-%d %H:%M:%S",
    )
    cfg = load_config()

    if not (cfg.get("group_whitelist") or []):
        log.warning(
            "group_whitelist 为空：所有群聊消息都不会回复，"
            "请在 config.json 的 group_whitelist 里填写要启用的群号"
        )

    if args.check:
        sys.exit(asyncio.run(run_check(cfg)))

    bot = Bot(cfg)
    try:
        asyncio.run(bot.run())
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
