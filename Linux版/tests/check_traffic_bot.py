# -*- coding: utf-8 -*-
"""离线验证「路况」命令：假协议端 + 假玩家数据，检查 4 张图 + 文案。"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot import Bot

TRAFFIC_EVENT = {
    "post_type": "message",
    "message_type": "group",
    "sub_type": "normal",
    "message_id": 9,
    "user_id": 10001,
    "group_id": 20002,
    "self_id": 999,
    "raw_message": "路况",
    "message": [{"type": "text", "data": {"text": "路况"}}],
    "sender": {"user_id": 10001, "nickname": "测试员"},
}


class FakeOB:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def call(self, action, **params):
        self.calls.append((action, params))
        return {"status": "ok", "retcode": 0, "data": {"message_id": 1}}


class StubTracker:
    def __init__(self, players: list[dict] | None, fail: bool = False) -> None:
        self.players = players or []
        self.fail = fail

    async def player_positions(self, server: str) -> list[dict]:
        if self.fail:
            raise RuntimeError("stub failure")
        return self.players


def make_players(sid: int, base: tuple[float, float], count: int) -> list[dict]:
    out = []
    for i in range(count):
        out.append(
            {
                "id": 1000 + i,
                "name": f"p{i}",
                "x": base[0] + (i % 11) * 60,
                "y": base[1] + (i // 11) * 60,
                "server": str(sid),
            }
        )
    return out


def make_cfg() -> dict:
    return {
        "ws_url": "ws://127.0.0.1:1",
        "access_token": "",
        "prefixes": ["欧卡"],
        "group_whitelist": ["20002"],
        "private_chat": False,
        "game": "ETS2",
        "send_avatar": False,
        "cooldown_seconds": 0,
        "cache_seconds": 0,
        "request_timeout": 30,
        "max_servers": 0,
    }


async def run_case(data: dict[str, list[dict]]) -> FakeOB:
    bot = Bot(make_cfg())
    bot.tmp = object()
    bot.tracker = StubTracker(data)
    bot.ob = FakeOB()
    bot.self_id = "999"
    await bot.on_event(TRAFFIC_EVENT)
    return bot.ob


async def run_case(players: list[dict], fail: bool = False, text: str = "路况") -> FakeOB:
    bot = Bot(make_cfg())
    bot.tmp = object()
    bot.tracker = StubTracker(players, fail=fail)
    bot.ob = FakeOB()
    bot.self_id = "999"
    event = dict(TRAFFIC_EVENT)
    event["raw_message"] = text
    event["message"] = [{"type": "text", "data": {"text": text}}]
    await bot.on_event(event)
    return bot.ob


def send_text(ob: FakeOB) -> str:
    return "\n".join(
        s.get("data", {}).get("text", "")
        for s in (ob.calls[0][1].get("message") or [])
        if s.get("type") == "text"
    )


def send_images(ob: FakeOB) -> list:
    return [s for s in (ob.calls[0][1].get("message") or []) if s.get("type") == "image"]


async def main() -> int:
    # 法兰克福游戏坐标附近造 30 个玩家
    frankfurt = (-6112.0, 2634.0)
    players = (
        make_players(2, frankfurt, 30)
        + make_players(41, (14299.0, 3979.0), 3)
        + make_players(50, (26960.0, -11390.0), 2)
        + make_players(7, (12043.0, -19702.0), 5)
    )
    ok = True

    def check(cond: bool, msg: str) -> None:
        nonlocal ok
        print(("  ✔ " if cond else "  ✘ ") + msg)
        ok = ok and cond

    # 总「路况」命令已删除：静默
    ob0 = await run_case(players, text="路况")
    check(len(ob0.calls) == 0, "单独「路况」命令已删除（静默）")

    # 单服务器命令
    for cmd, label, key in (
        ("路况s1", "EU SIM 1", "sim1"),
        ("路况s2", "EU SIM 2", "sim2"),
        ("路况p", "ProMods", "eupromods1"),
        ("路况a", "Arcade", "arc1"),
    ):
        ob2 = await run_case(players, text=cmd)
        imgs2 = send_images(ob2)
        t2 = send_text(ob2)
        types2 = [s.get("type") for s in (ob2.calls[0][1].get("message") or [])]
        check(len(imgs2) == 1, f"{cmd}：只发 1 张图（实际 {len(imgs2)} 张）")
        check(not t2.strip(), f"{cmd}：不输出文字")
        check("at" not in types2, f"{cmd}：不 @ 人")
        if imgs2:
            check(imgs2[0]["data"]["file"].startswith("base64://"), f"{cmd}：图片以 base64 内嵌")

    # 全部失败
    ob3 = await run_case([], fail=True, text="路况s1")
    text3 = send_text(ob3)
    check(not send_images(ob3), "取不到数据时不发图")
    check("暂时没有" in text3, "取不到数据时给出提示")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
