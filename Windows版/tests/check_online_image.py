# -*- coding: utf-8 -*-
"""离线验证「定位」「查询」命令：定位只发位置图，查询只发资料卡；都不 @ 人、不带文字。"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot import Bot


def event(msg: str, mid: int) -> dict:
    return {
        "post_type": "message",
        "message_type": "group",
        "sub_type": "normal",
        "message_id": mid,
        "user_id": 10001,
        "group_id": 20002,
        "self_id": 999,
        "raw_message": msg,
        "message": [{"type": "text", "data": {"text": msg}}],
        "sender": {"user_id": 10001, "nickname": "测试员"},
    }


class FakeOB:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def call(self, action, **params):
        self.calls.append((action, params))
        return {"status": "ok", "retcode": 0, "data": {"message_id": 1}}


class StubTMP:
    async def get_player(self, key):
        return {
            "id": 159501,
            "name": "Test Driver",
            "avatar": "",
            "steam_id": "76561190000000000",
            "banned": False,
            "vtc": {"inVTC": True, "name": "TEST VTC", "tag": "T", "id": 777, "memberID": 8888},
        }


class StubTracker:
    async def player_extra(self, tmp_id):
        return {
            "mileage": 1234567,
            "mileageEts2": 1000000,
            "mileageAts": 234567,
            "todayMileage": 456,
            "todayMileageEts2": 456,
            "lastOnlineTime": "2026-12-09 12:00:00",
            "isSponsor": False,
            "banHide": False,
            "vtcName": "TEST VTC",
            "vtcId": 777,
            "vtcMemberId": 8888,
            "vtcRole": "Driver",
        }

    async def locate(self, tmp_id):
        return {
            "online": True,
            "source": "EDA",
            "server": "EU SIM 1",
            "short": "sim1",
            "server_id": 2,
            "x": -6112.34,
            "y": 2633.59,
            "heading": 90.0,
            "updated": "2026-12-09 20:00:00",
            "city": {"name": "Frankfurt am Main", "country": "Germany"},
        }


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
    bot.tmp = StubTMP()
    bot.tracker = StubTracker()
    bot.ob = FakeOB()
    bot.self_id = "999"

    ok = True

    def check(cond: bool, msg: str) -> None:
        nonlocal ok
        print(("  ✔ " if cond else "  ✘ ") + msg)
        ok = ok and cond

    await bot.on_event(event("定位 159501", 11))
    check(len(bot.ob.calls) == 1, "定位：只发一条消息")
    _action, params = bot.ob.calls[0]
    segs = params.get("message") or []
    types = [s.get("type") for s in segs]
    images = [s for s in segs if s.get("type") == "image"]
    text = "\n".join(s["data"].get("text", "") for s in segs if s.get("type") == "text")
    check("at" not in types, "定位：没有 @ 任何人")
    check(len(images) == 1, f"定位：只返回 1 张位置图（实际 {len(images)}）")
    check(images and images[0]["data"].get("file", "").startswith("base64://"), "定位图以 base64 内嵌")
    check(not text.strip(), "定位：没有文字输出")
    loc = ROOT / "data" / "loc_159501.jpg"
    check(loc.is_file() and loc.stat().st_size > 30_000, f"位置图已生成 {loc.name}")

    await bot.on_event(event("查询 159501", 12))
    check(len(bot.ob.calls) == 2, "查询：返回一条消息")
    _action, params = bot.ob.calls[1]
    segs = params.get("message") or []
    types = [s.get("type") for s in segs]
    images = [s for s in segs if s.get("type") == "image"]
    text = "\n".join(s["data"].get("text", "") for s in segs if s.get("type") == "text")
    check("at" not in types, "查询：没有 @ 任何人")
    check(len(images) == 1, f"查询：只返回 1 张资料卡（实际 {len(images)}）")
    check(not text.strip(), "查询：没有文字输出")
    card = ROOT / "data" / "player_159501.jpg"
    check(card.is_file() and card.stat().st_size > 20_000, f"资料卡已生成 {card.name}")

    # 资料卡内容检查（今日里程 / VTC 角色 / 无里程明细）
    from bot import player_rows

    rows = player_rows(
        {
            "id": 159501,
            "name": "Test Driver",
            "banned": False,
            "vtc": {"inVTC": True, "name": "TEST VTC", "tag": "T", "id": 777, "memberID": 8888},
        },
        {
            "mileage": 1234567,
            "mileageEts2": 1000000,
            "mileageAts": 234567,
            "todayMileage": 456,
            "todayMileageEts2": 456,
            "lastOnlineTime": "2026-12-09 12:00:00",
            "isSponsor": False,
            "banHide": False,
            "vtcName": "TEST VTC",
            "vtcId": 777,
            "vtcMemberId": 8888,
            "vtcRole": "Driver",
        },
        {
            "online": True,
            "server": "EU SIM 1",
            "server_id": 2,
            "city": {"name": "Frankfurt am Main", "country": "Germany"},
        },
    )
    labels = [row[0] for row in rows]
    values = {row[0]: row[1] for row in rows}
    check("里程明细" not in labels, "资料卡不含「里程明细」")
    check("今日里程" in values and "456" in values["今日里程"], "资料卡含今日里程")
    check(values.get("VTC 角色") == "Driver", "资料卡含 VTC 角色（单独一行）")
    check("今日明细" not in labels, "资料卡不含「今日明细」")

    await bot.on_event(event("菜单", 13))
    check(len(bot.ob.calls) == 3, "菜单：返回一条消息")
    _action, params = bot.ob.calls[2]
    segs = params.get("message") or []
    images = [s for s in segs if s.get("type") == "image"]
    text = "\n".join(s["data"].get("text", "") for s in segs if s.get("type") == "text")
    check("at" not in [s.get("type") for s in segs], "菜单：没有 @ 任何人")
    check(len(images) == 1, f"菜单：只返回 1 张菜单图（实际 {len(images)}）")
    check(not text.strip(), "菜单：没有文字输出")
    menu = ROOT / "data" / "menu.jpg"
    check(menu.is_file() and menu.stat().st_size > 10_000, f"菜单图已生成 {menu.name}")

    # 别名不再触发（静默）
    n = len(bot.ob.calls)
    await bot.on_event(event("位置 159501", 14))
    await bot.on_event(event("查 159501", 15))
    await bot.on_event(event("help", 16))
    check(len(bot.ob.calls) == n, "别名（位置/查/help）不再触发任何回复")
    print("全部通过" if ok else "存在失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
