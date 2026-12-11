# -*- coding: utf-8 -*-
"""在线状态 / 地图定位 / 备用数据源。

TruckersMP 官方 API 不提供「是否在线、在哪个服务器、地图坐标」，这里接入
社区数据源（与 koishi-plugin-aktmp 使用的是同一套接口）：

    主源   EDA 实时地图  https://evmapi.114512.xyz/map/playerList?x1=...&y1=...&x2=...&y2=...
    兜底   TruckyApp     https://api.truckyapp.com/v3/map/online?playerID=...
    备用   EVM 玩家信息  https://evmapi.114512.xyz/player/info?tmpId=...
    备用   EVM 服务器    https://evmapi.114512.xyz/server/list

城市反查使用 data/cities_eu.json、data/cities_ats.json 中的游戏内坐标，
按 (axisX, axisY) 与 (x, z) 的平方距离取最近城市。
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

import httpx

from tmp_api import NotFound, TMPError

log = logging.getLogger("ets2bot")

EDA_BASES = (
    "https://evmapi.114512.xyz",
    "https://da.vtcm.link",  # 备用域名（可能已失效，失败会自动跳过）
)
TRUCKY_BASE = "https://api.truckyapp.com"
EVM_BASE = "https://evmapi.114512.xyz"

# EDA 实时地图返回的 serverId -> (服务器全名, 简称)，仅 ETS2
SERVER_NAMES = {
    "2": ("Simulation 1", "EU SIM 1"),
    "7": ("Arcade", "Arcade"),
    "8": ("Simulation", "US SIM"),
    "10": ("Simulation", "US SIM"),
    "15": ("Simulation", "AS SIM"),
    "30": ("Simulation", "US SIM"),
    "41": ("Simulation 2", "EU SIM 2"),
    "45": ("Simulation", "AS SIM"),
    "50": ("ProMods", "EU ProMods"),
    "51": ("ProMods Arcade", "EU ProMods Arcade"),
}

# Trucky 路况接口：服务器别名 -> (全名, 简称)，仅 ETS2
TRAFFIC_SERVERS = (
    ("sim1", "Simulation 1", "EU SIM 1"),
    ("sim2", "Simulation 2", "EU SIM 2"),
    ("eupromods1", "ProMods", "ProMods"),
    ("arc1", "Arcade", "Arcade"),
)
TRUCKY_BASES = ("https://api.truckyapp.com", "https://api.114512.xyz/trucky")

MAP_CACHE_SECONDS = 8.0
_DEFAULT_HEADERS = {
    "User-Agent": "ets2-qq-bot/1.0 (SnowLuma OneBot v11)",
    "Accept": "application/json",
}


def server_label(server_id) -> tuple[str, str]:
    """EDA serverId -> (全名, 简称)。未知服务器返回原始 ID 字符串。"""
    info = SERVER_NAMES.get(str(server_id))
    if info:
        return info
    return (f"服务器 {server_id}", str(server_id))


class OnlineTracker:
    """在线状态与坐标查询（带缓存与多源兜底）。"""

    def __init__(self, timeout: float = 10.0, data_dir: Path | None = None) -> None:
        self._client = httpx.AsyncClient(timeout=timeout, headers=_DEFAULT_HEADERS)
        self._data_dir = data_dir
        self._map: list[dict] | None = None
        self._map_at = 0.0
        self._map_lock = asyncio.Lock()
        self._cities: dict[str, list[dict]] | None = None

    async def close(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------ HTTP

    async def _get_json(self, url: str) -> dict:
        try:
            resp = await self._client.get(url)
        except httpx.HTTPError as exc:
            raise TMPError(f"网络请求失败：{exc}") from exc
        if resp.status_code == 404:
            raise NotFound("未找到对应数据")
        try:
            payload = resp.json()
        except ValueError:
            raise TMPError(f"返回了非 JSON 数据（HTTP {resp.status_code}）") from None
        if resp.status_code != 200:
            raise TMPError(f"HTTP {resp.status_code}")
        return payload

    # ------------------------------------------------------------ 实时地图

    async def get_full_map(self) -> list[dict]:
        """全图玩家列表（约 8 秒缓存）。失败抛 TMPError。"""
        async with self._map_lock:
            now = time.monotonic()
            if self._map is not None and now - self._map_at < MAP_CACHE_SECONDS:
                return self._map
            last_error: Exception | None = None
            for base in EDA_BASES:
                url = (
                    f"{base}/map/playerList"
                    "?x1=-500000&y1=-500000&x2=500000&y2=500000"
                )
                try:
                    payload = await self._get_json(url)
                except TMPError as exc:
                    last_error = exc
                    continue
                if payload.get("code") != 200:
                    last_error = TMPError(str(payload.get("msg") or "地图接口返回异常"))
                    continue
                players = payload.get("data")
                if not isinstance(players, list):
                    last_error = TMPError("地图接口返回格式异常")
                    continue
                self._map = players
                self._map_at = now
                return players
            raise TMPError(f"实时地图不可用：{last_error}")

    # ------------------------------------------------------------ 路况热点

    async def player_positions(self, server: str = "sim1") -> list[dict]:
        """EDA 实时地图：某服务器在线玩家坐标（游戏坐标 axisX/axisY）。"""
        payload = await self._get_json(f"{EVM_BASE}/map/playerList?server={server}")
        if payload.get("code") != 200:
            raise TMPError(str(payload.get("msg") or "地图接口返回异常"))
        items = payload.get("data")
        if not isinstance(items, list):
            raise TMPError("地图接口返回格式异常")
        players = []
        for p in items:
            try:
                players.append(
                    {
                        "id": int(p["tmpId"]),
                        "name": str(p.get("tmpName") or ""),
                        "x": float(p["axisX"]),
                        "y": float(p["axisY"]),
                        "server": str(p.get("serverId")),
                    }
                )
            except (KeyError, TypeError, ValueError):
                continue
        return players

    async def traffic_top(self, server: str) -> list[dict]:
        """Trucky 路况热点（每服务器前 10 个热点区域）；失败抛 TMPError。"""
        path = f"/v2/traffic/top?game=ets2&server={server}"
        last_error: Exception | None = None
        for base in TRUCKY_BASES:
            try:
                payload = await self._get_json(base + path)
            except TMPError as exc:
                last_error = exc
                continue
            items = payload.get("response")
            if isinstance(items, list):
                return items
            last_error = TMPError("路况接口返回格式异常")
        raise TMPError(f"路况数据不可用：{last_error}")

    async def locate(self, tmp_id) -> dict[str, Any]:
        """查询玩家在线状态与位置。

        返回 {"online": bool, "source": str, ...}；服务不可用时抛 TMPError。
        """
        tmp_id_str = str(tmp_id)
        try:
            players = await self.get_full_map()
            for p in players:
                if str(p.get("tmpId")) == tmp_id_str:
                    return self._from_eda(p)
        except TMPError as exc:
            log.warning("EDA 实时地图查询失败，改用 TruckyApp：%s", exc)
            return await self._trucky_locate(tmp_id_str)

        # 实时地图里没有：再用 TruckyApp 确认一次（地图数据有延迟）
        try:
            return await self._trucky_locate(tmp_id_str)
        except TMPError as exc:
            log.warning("TruckyApp 在线查询失败，按离线处理：%s", exc)
            return {"online": False, "source": "EDA"}

    def _from_eda(self, p: dict) -> dict[str, Any]:
        name, short = server_label(p.get("serverId"))
        x = _to_float(p.get("axisX"))
        y = _to_float(p.get("axisY"))
        city = self.nearest_city(x, y)
        return {
            "online": True,
            "source": "EDA",
            "server": name,
            "short": short,
            "server_id": p.get("serverId"),
            "x": x,
            "y": y,
            "heading": _heading_deg(p.get("heading")),
            "updated": str(p.get("updateTime") or ""),
            "city": city,
        }

    async def _trucky_locate(self, tmp_id: str) -> dict[str, Any]:
        payload = await self._get_json(
            f"{TRUCKY_BASE}/v3/map/online?playerID={tmp_id}"
        )
        resp = payload.get("response") or payload.get("data") or payload
        if not isinstance(resp, dict) or not resp.get("online"):
            return {"online": False, "source": "Trucky"}
        details = resp.get("serverDetails") or {}
        location = resp.get("location") or {}
        poi = location.get("poi") or {}
        x = _to_float(resp.get("x"))
        y = _to_float(resp.get("y"))
        game = str(details.get("game") or "ETS2")
        city = None
        if poi.get("realName"):
            city = {
                "name": str(poi.get("realName")),
                "country": str(poi.get("country") or "").title(),
            }
        if not city:
            city = self.nearest_city(x, y, game)
        return {
            "online": True,
            "source": "Trucky",
            "server": str(details.get("name") or "未知服务器"),
            "short": str(details.get("shortname") or details.get("name") or ""),
            "server_id": details.get("id"),
            "x": x,
            "y": y,
            "heading": _heading_deg(resp.get("heading")),
            "updated": str(resp.get("time") or ""),
            "city": city,
        }

    # ------------------------------------------------------------ 城市反查

    def _load_cities(self) -> dict[str, list[dict]]:
        if self._cities is not None:
            return self._cities
        cities: dict[str, list[dict]] = {}
        if self._data_dir is None:
            self._cities = cities
            return cities
        for game, filename in (("ETS2", "cities_eu.json"), ("ATS", "cities_ats.json")):
            path = self._data_dir / filename
            try:
                data = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError) as exc:
                log.warning("城市坐标数据读取失败：%s（%s）", path, exc)
                continue
            items = data.get("citiesList") if isinstance(data, dict) else None
            if isinstance(items, list):
                cities[game] = items
        self._cities = cities
        return cities

    def city_points(self, game: str = "ETS2") -> list[dict[str, float | str]]:
        """城市坐标（已转成 float），供热点图与最近城市反查使用。"""
        if not hasattr(self, "_city_points") or self._city_points is None:
            points: dict[str, list[dict]] = {}
            for g, items in self._load_cities().items():
                parsed = []
                for c in items:
                    try:
                        parsed.append(
                            {
                                "x": float(c.get("x") or 0),
                                "z": float(c.get("z") or 0),
                                "name": str(c.get("realName") or ""),
                                "country": str(c.get("country") or "").title(),
                            }
                        )
                    except (TypeError, ValueError):
                        continue
                points[g] = parsed
            self._city_points = points
        return self._city_points.get(game, [])

    def city_counts(self) -> dict[str, int]:
        """已加载的城市数量（--check 用）。"""
        return {game: len(items) for game, items in self._load_cities().items()}

    def nearest_city(self, x: float | None, y: float | None, game: str = "ETS2") -> dict | None:
        """按游戏坐标取最近城市：x=东西向(axisX)，y=南北向(axisY)。"""
        if x is None or y is None:
            return None
        cities = self._load_cities().get(game) or []
        best = None
        best_dist = None
        for c in cities:
            try:
                cx = float(c.get("x") or 0)
                cy = float(c.get("z") or 0)
            except (TypeError, ValueError):
                continue
            dist = (x - cx) ** 2 + (y - cy) ** 2
            if best_dist is None or dist < best_dist:
                best, best_dist = c, dist
        if best is None:
            return None
        return {
            "name": str(best.get("realName") or ""),
            "country": str(best.get("country") or "").title(),
        }

    # ------------------------------------------------------------ 官方接口兜底

    async def player_info(self, key: str) -> dict:
        """官方 /v2/player 被 Cloudflare 拦截时，用 EVM 玩家信息兜底并转成官方字段。"""
        payload = await self._get_json(f"{EVM_BASE}/player/info?tmpId={key}")
        if payload.get("code") != 200 or not payload.get("data"):
            raise NotFound(str(payload.get("msg") or "未找到该玩家"))
        d: dict = payload["data"]
        return {
            "id": d.get("tmpId"),
            "name": d.get("name"),
            "avatar": d.get("avatarUrl"),
            "smallAvatar": d.get("smallAvatarUrl"),
            "joinDate": str(d.get("registerTime") or ""),
            "steamID64": d.get("steamId"),
            "groupName": d.get("groupName"),
            "banned": bool(d.get("isBan")),
            "bannedUntil": d.get("banUntil"),
            "bansCount": int(d.get("banCount") or 0),
            "vtc": {
                "inVTC": bool(d.get("isJoinVtc")),
                "id": d.get("vtcId"),
                "name": d.get("vtcName"),
                "tag": None,
                "memberID": d.get("vtcMemberId"),
            },
            "achievements": d.get("achievements") or [],
            "awards": [],
            "fallback": "EVM",
        }

    async def player_extra(self, tmp_id) -> dict:
        """EVM 玩家详情（里程、最后在线、VTC 加入时间/历史等官方没有的字段）。"""
        payload = await self._get_json(f"{EVM_BASE}/player/info?tmpId={tmp_id}")
        if payload.get("code") != 200 or not payload.get("data"):
            raise NotFound(str(payload.get("msg") or "未找到该玩家"))
        return payload["data"]

    async def server_list(self) -> list[dict]:
        """EVM 服务器列表（含 24 小时在线人数历史），转成官方字段。"""
        payload = await self._get_json(f"{EVM_BASE}/server/list")
        items = payload.get("data")
        if payload.get("code") != 200 or not isinstance(items, list):
            raise TMPError(str(payload.get("msg") or "服务器列表接口返回异常"))
        servers: list[dict] = []
        for item in items:
            history = []
            for h in item.get("playerHistory") or []:
                try:
                    history.append(
                        {
                            "players": int(h.get("playerCount") or 0),
                            "time": str(h.get("updateTime") or ""),
                        }
                    )
                except (TypeError, ValueError):
                    continue
            servers.append(
                {
                    "name": item.get("serverName"),
                    "shortname": item.get("shortName"),
                    "online": bool(item.get("isOnline")),
                    "players": item.get("playerCount") or 0,
                    "queue": item.get("queueCount") or 0,
                    "maxplayers": item.get("maxPlayer") or 0,
                    "game": item.get("game"),
                    "displayorder": item.get("serverId"),
                    "collisions": bool(item.get("collisionsEnable")),
                    "speedlimiter": bool(item.get("speedLimiterEnable")),
                    "promods": str(item.get("serverId")) in ("50", "51"),
                    "history": history,
                }
            )
        return servers


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _heading_deg(value) -> float | None:
    """统一朝向为角度（0=正北，顺时针）。

    EDA/Trucky 返回的是游戏内弧度值（-π~π），直接拿去画图会让箭头几乎都朝上，
    所以这里把 |v| ≤ 2π 的值按弧度转成角度。
    """
    v = _to_float(value)
    if v is None:
        return None
    if abs(v) <= 6.284:
        v = v * 57.29577951308232
    return v % 360.0


def fmt_online_section(loc: dict | None, source: str = "") -> str:
    """在线状态段落（不含标题），loc=None 表示查询失败。"""
    if loc is None:
        return "状态：暂时无法查询"
    if not loc.get("online"):
        return "状态：离线（当前不在服务器上）"
    lines = ["状态：在线"]
    short = loc.get("short") or ""
    server = loc.get("server") or "未知服务器"
    lines.append(f"服务器：{server}" + (f"（{short}）" if short and short != server else ""))
    city = loc.get("city") or {}
    if city.get("name"):
        country = city.get("country") or ""
        lines.append(f"位置：{city['name']}" + (f"，{country}" if country else ""))
    x, y = loc.get("x"), loc.get("y")
    if x is not None and y is not None:
        lines.append(f"坐标：X {x:.0f}，Y {y:.0f}")
    if loc.get("updated"):
        lines.append(f"数据时间：{loc['updated']}")
    if loc.get("source") == "Trucky":
        lines.append("（数据来源：TruckyApp）")
    return "\n".join(lines)


def fmt_location(loc: dict | None, tmp_id) -> str:
    """独立的「定位」输出（带标题与 TMP ID）。"""
    return f"【在线定位】\nTMP ID：{tmp_id}\n" + fmt_online_section(loc)
