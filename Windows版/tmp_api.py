# -*- coding: utf-8 -*-
"""TruckersMP 官方 API 客户端（异步，无 key，有频率限制）。

文档：https://truckersmp.com/developers
接口：
    GET /v2/player/{TMP ID 或 SteamID64}
    GET /v2/vtc/{车队 ID}
    GET /v2/servers
"""
from __future__ import annotations

import httpx

API_BASE = "https://api.truckersmp.com/v2"


class TMPError(Exception):
    """TruckersMP API 返回错误（网络错误、限流、查询失败等）。"""


class NotFound(TMPError):
    """查询对象不存在（HTTP 404）。"""


def _is_error(flag) -> bool:
    """TruckersMP 的 error 字段有时是布尔值，有时是字符串 'false'。"""
    if isinstance(flag, bool):
        return flag
    if isinstance(flag, str):
        return flag.strip().lower() not in ("", "false", "0", "null", "none")
    return bool(flag)


class TMPClient:
    def __init__(self, timeout: float = 15.0) -> None:
        self._client = httpx.AsyncClient(
            base_url=API_BASE,
            timeout=timeout,
            headers={
                "User-Agent": "ets2-qq-bot/1.0 (SnowLuma OneBot v11)",
                "Accept": "application/json",
            },
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str):
        try:
            resp = await self._client.get(path)
        except httpx.HTTPError as exc:
            raise TMPError(f"网络请求失败：{exc}") from exc

        try:
            payload = resp.json()
        except ValueError:
            raise TMPError(f"API 返回了非 JSON 数据（HTTP {resp.status_code}）")

        if resp.status_code == 404:
            detail = payload.get("descriptor") or payload.get("response") or "未找到对应数据"
            raise NotFound(str(detail))
        if resp.status_code == 429:
            raise TMPError("请求过于频繁，已被 TruckersMP 限流，请稍后再试")
        if resp.status_code != 200 or _is_error(payload.get("error")):
            detail = payload.get("descriptor") or payload.get("response") or f"HTTP {resp.status_code}"
            if not isinstance(detail, str):
                detail = f"HTTP {resp.status_code}"
            raise TMPError(str(detail))

        return payload.get("response")

    async def get_player(self, key: str) -> dict:
        """按 TMP ID 或 SteamID64 查询玩家。"""
        return await self._get(f"/player/{key}")

    async def get_vtc(self, vtc_id: str) -> dict:
        """按车队 ID 查询 VTC。"""
        return await self._get(f"/vtc/{vtc_id}")

    async def get_servers(self) -> list:
        """查询全部服务器列表。"""
        data = await self._get("/servers")
        return data if isinstance(data, list) else []
