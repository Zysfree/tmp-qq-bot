# -*- coding: utf-8 -*-
"""本地冒烟测试：用一个假协议端（假 SnowLuma）验证收发链路和查询格式化。

运行：python tests/smoke_test.py
"""
from __future__ import annotations

import asyncio
import json
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bot import Bot, extract_text, parse_command


def unit_checks() -> None:
    """不联网的解析逻辑检查。"""
    text, mentioned = extract_text(
        [
            {"type": "at", "data": {"qq": 999}},
            {"type": "text", "data": {"text": " 欧卡 玩家 1"}},
        ],
        "999",
    )
    assert mentioned and text == "欧卡 玩家 1", (text, mentioned)

    text2, mentioned2 = extract_text("[CQ:at,qq=999] 欧卡 车队 2", "999")
    assert mentioned2 and text2 == "欧卡 车队 2", (text2, mentioned2)

    assert parse_command("欧卡 玩家 1", False, False, ["欧卡"]) == ("玩家", ["1"])
    assert parse_command("欧卡", False, False, ["欧卡"]) == ("help", [])
    assert parse_command("随便说", False, False, ["欧卡"]) is None
    assert parse_command("随便说", False, True, ["欧卡"]) == ("随便说", [])
    assert parse_command("玩家 2", True, False, ["欧卡"]) == ("玩家", ["2"])
    # 白名单群内不需要触发词：bare_ok=True 直接解析
    assert parse_command("服务器", False, False, ["欧卡"], True) == ("服务器", [])
    assert parse_command("玩家 2", False, False, ["欧卡"], True) == ("玩家", ["2"])
    assert parse_command("随便说", False, False, ["欧卡"], True) == ("随便说", [])
    print("解析逻辑单元检查通过")

try:
    from websockets.asyncio.server import serve
except ImportError:  # pragma: no cover
    from websockets import serve

SENT: list[dict] = []

GROUP_EVENT = {
    "post_type": "message",
    "message_type": "group",
    "sub_type": "normal",
    "message_id": 1,
    "user_id": 10001,
    "group_id": 20002,
    "self_id": 999,
    "raw_message": "查询 1",
    "message": [{"type": "text", "data": {"text": "查询 1"}}],
    "sender": {"user_id": 10001, "nickname": "测试员"},
}

NOT_WHITELISTED_EVENT = {
    "post_type": "message",
    "message_type": "group",
    "sub_type": "normal",
    "message_id": 3,
    "user_id": 10003,
    "group_id": 30003,
    "self_id": 999,
    "raw_message": "服务器",
    "message": [{"type": "text", "data": {"text": "服务器"}}],
    "sender": {"user_id": 10003, "nickname": "路人"},
}

GARBAGE_EVENT = {
    "post_type": "message",
    "message_type": "group",
    "sub_type": "normal",
    "message_id": 4,
    "user_id": 10001,
    "group_id": 20002,
    "self_id": 999,
    "raw_message": "今天天气不错",
    "message": [{"type": "text", "data": {"text": "今天天气不错"}}],
    "sender": {"user_id": 10001, "nickname": "测试员"},
}

ONLINE_EVENT = {
    "post_type": "message",
    "message_type": "group",
    "sub_type": "normal",
    "message_id": 5,
    "user_id": 10001,
    "group_id": 20002,
    "self_id": 999,
    "raw_message": "服务器",
    "message": [{"type": "text", "data": {"text": "服务器"}}],
    "sender": {"user_id": 10001, "nickname": "测试员"},
}

PRIVATE_EVENT = {
    "post_type": "message",
    "message_type": "private",
    "sub_type": "friend",
    "message_id": 2,
    "user_id": 10002,
    "self_id": 999,
    "raw_message": "欧卡 服务器",
    "message": [{"type": "text", "data": {"text": "欧卡 服务器"}}],
    "sender": {"user_id": 10002, "nickname": "测试员2"},
}


async def handler(ws) -> None:
    sent_events = False
    async for raw in ws:
        data = json.loads(raw)
        action = data.get("action")
        params = data.get("params") or {}
        echo = data.get("echo")

        if action in ("send_group_msg", "send_private_msg"):
            SENT.append({"action": action, "params": params})
        await ws.send(
            json.dumps(
                {"status": "ok", "retcode": 0, "data": {"message_id": 3}, "echo": echo}
            )
        )

        if action == "get_login_info" and not sent_events:
            sent_events = True
            await ws.send(json.dumps(GROUP_EVENT, ensure_ascii=False))
            await ws.send(json.dumps(PRIVATE_EVENT, ensure_ascii=False))
            await ws.send(json.dumps(NOT_WHITELISTED_EVENT, ensure_ascii=False))
            await ws.send(json.dumps(GARBAGE_EVENT, ensure_ascii=False))
            await ws.send(json.dumps(ONLINE_EVENT, ensure_ascii=False))


async def main() -> int:
    unit_checks()
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    probe.bind(("127.0.0.1", 0))
    probe.listen()
    port = probe.getsockname()[1]
    server = await serve(handler, sock=probe)

    cfg = {
        "ws_url": f"ws://127.0.0.1:{port}",
        "access_token": "test-token",
        "prefixes": ["欧卡", "/欧卡"],
        "group_whitelist": ["20002"],
        "private_chat": False,
        "game": "ETS2",
        "send_avatar": False,
        "cooldown_seconds": 0,
        "cache_seconds": 0,
        "request_timeout": 20,
        "max_servers": 0,
    }
    bot = Bot(cfg)
    task = asyncio.create_task(bot.run())

    try:
        for _ in range(900):
            if len(SENT) >= 2:
                break
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.5)  # 留时间给后面那些应该“不回复”的事件
    finally:
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
        server.close()
        await server.wait_closed()

    print(f"收到回复 {len(SENT)} 条")
    for item in SENT:
        print(f"  [{item['action']}] {json.dumps(item['params'], ensure_ascii=False)[:300]}")
    ok = True

    def check(cond: bool, msg: str) -> None:
        nonlocal ok
        print(("  ✔ " if cond else "  ✘ ") + msg)
        ok = ok and cond

    check(len(SENT) == 2, "两条群命令都有回复，且私聊没有回复")
    check(
        all(str(m["params"].get("group_id")) != "30003" for m in SENT),
        "白名单外的群不回复",
    )
    group_msgs = [m for m in SENT if m["action"] == "send_group_msg"]
    private_msgs = [m for m in SENT if m["action"] == "send_private_msg"]
    check(len(group_msgs) == 2, "群消息用 send_group_msg 发送")
    check(len(private_msgs) == 0, "私聊消息不回复")
    def segs_of(msg):
        return [s for s in msg["params"].get("message") or [] if isinstance(s, dict)]

    def images_of(msg):
        return [s for s in segs_of(msg) if s.get("type") == "image"]

    player_msg = group_msgs[0] if group_msgs else None
    server_msg = group_msgs[1] if len(group_msgs) > 1 else None
    check(player_msg is not None, "查询命令有回复")
    if player_msg is not None:
        pimgs = images_of(player_msg)
        check(len(pimgs) == 1, f"查询命令只返回 1 张资料卡（实际 {len(pimgs)} 张）")
        if pimgs:
            check(pimgs[0]["data"].get("file", "").startswith("base64://"), "资料卡以 base64 内嵌")
    check(server_msg is not None, "服务器命令有回复")
    if server_msg is not None:
        simgs = images_of(server_msg)
        text = "".join(
            s["data"].get("text", "") for s in segs_of(server_msg) if s.get("type") == "text"
        )
        check(len(simgs) == 1, f"服务器命令只返回 1 张趋势图（实际 {len(simgs)} 张）")
        check(not text.strip(), "服务器命令没有文字输出")
    check(
        all(
            not any(s.get("type") == "at" for s in segs_of(m))
            for m in SENT
        ),
        "所有回复都不 @ 人",
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
