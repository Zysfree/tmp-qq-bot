# -*- coding: utf-8 -*-
"""离线验证「服务器」「菜单」命令：只发一张图（假数据）。"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot import Bot

EVENT_MENU = {
    "post_type": "message",
    "message_type": "group",
    "sub_type": "normal",
    "message_id": 22,
    "user_id": 10001,
    "group_id": 20002,
    "self_id": 999,
    "raw_message": "菜单",
    "message": [{"type": "text", "data": {"text": "菜单"}}],
    "sender": {"user_id": 10001, "nickname": "测试员"},
}

EVENT = {
    "post_type": "message",
    "message_type": "group",
    "sub_type": "normal",
    "message_id": 21,
    "user_id": 10001,
    "group_id": 20002,
    "self_id": 999,
    "raw_message": "服务器",
    "message": [{"type": "text", "data": {"text": "服务器"}}],
    "sender": {"user_id": 10001, "nickname": "测试员"},
}


class FakeOB:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def call(self, action, **params):
        self.calls.append((action, params))
        return {"status": "ok", "retcode": 0, "data": {"message_id": 1}}


def _history(points: list[int]) -> list[dict]:
    out = []
    for i, v in enumerate(points):
        out.append({"players": v, "time": f"2026-12-09 {i:02d}:00"})
    return out


class StubTracker:
    async def server_list(self) -> list[dict]:
        return [
            {"name": "Simulation 1", "shortname": "EU SIM 1", "game": "ETS2",
             "online": True, "players": 426, "maxplayers": 4200, "queue": 0,
             "collisions": True, "speedlimiter": True, "displayorder": 2,
             "history": _history([100, 200, 350, 426])},
            {"name": "Simulation 2", "shortname": "EU SIM 2", "game": "ETS2",
             "online": True, "players": 32, "maxplayers": 3000, "queue": 0,
             "collisions": True, "speedlimiter": False, "displayorder": 41,
             "history": _history([10, 12, 20, 32])},
            {"name": "Arcade", "shortname": "Arcade", "game": "ETS2",
             "online": True, "players": 23, "maxplayers": 500, "queue": 0,
             "collisions": False, "speedlimiter": False, "displayorder": 7,
             "history": _history([5, 9, 15, 23])},
        ]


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


async def main() -> int:
    bot = Bot(make_cfg())
    bot.tmp = object()
    bot.tracker = StubTracker()
    bot.ob = FakeOB()
    bot.self_id = "999"
    await bot.on_event(EVENT)

    calls = bot.ob.calls
    print("回复条数", len(calls))
    ok = True

    def check(cond: bool, msg: str) -> None:
        nonlocal ok
        print(("  ✔ " if cond else "  ✘ ") + msg)
        ok = ok and cond

    check(len(calls) == 1, "服务器命令发 1 条消息")
    segs = calls[0][1].get("message") or [] if calls else []
    text = "\n".join(s.get("data", {}).get("text", "") for s in segs if s.get("type") == "text")
    imgs = [s for s in segs if s.get("type") == "image"]
    check(not text.strip(), "服务器命令没有文字输出")
    check(len(imgs) == 1, f"只带 1 张趋势图（实际 {len(imgs)}）")
    if imgs:
        check(imgs[0]["data"]["file"].startswith("base64://"), "趋势图以 base64 内嵌")
    check("at" not in [s.get("type") for s in segs], "服务器命令不 @ 人")
    img = ROOT / "data" / "server_dashboard.jpg"
    check(img.exists() and img.stat().st_size > 40 * 1024,
          "趋势图已生成 server_dashboard.jpg")

    await bot.on_event(EVENT_MENU)
    check(len(bot.ob.calls) == 2, "菜单命令发 1 条消息")
    segs = bot.ob.calls[1][1].get("message") or [] if len(bot.ob.calls) > 1 else []
    text = "\n".join(s.get("data", {}).get("text", "") for s in segs if s.get("type") == "text")
    imgs = [s for s in segs if s.get("type") == "image"]
    check(not text.strip(), "菜单命令没有文字输出")
    check(len(imgs) == 1, f"菜单只带 1 张图（实际 {len(imgs)}）")
    menu = ROOT / "data" / "menu.jpg"
    check(menu.exists() and menu.stat().st_size > 20_000, "菜单图已生成 menu.jpg")
    print("全部通过" if ok else "存在失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
