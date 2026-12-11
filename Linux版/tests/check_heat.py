# -*- coding: utf-8 -*-
"""离线验证：拉取 4 个服务器的在线玩家并各渲染一张热度图。"""
import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from heatmap import render_player_heatmap
from online_api import OnlineTracker

DATA = ROOT / "data"

CASES = (
    ("sim1", "EU SIM 1", 2, "ets"),
    ("sim2", "EU SIM 2", 41, "ets"),
    ("eupromods1", "ProMods", 50, "promods"),
    ("arc1", "Arcade", 7, "ets"),
)


async def main() -> None:
    tracker = OnlineTracker(timeout=20, data_dir=DATA)
    try:
        for key, label, sid, map_type in CASES:
            players = await tracker.player_positions(key)
            players = [p for p in players if p.get("server") == str(sid)]
            t0 = time.time()
            info = await asyncio.to_thread(
                render_player_heatmap,
                players,
                map_type,
                DATA / f"heat_{key}.jpg",
                f"{label} · 玩家热度",
                f"在线 {len(players)} 人 · 红点=玩家 · 数据 EvmAPI / TMP 官方地图",
            )
            print(f"{label}: {len(players)} players, {info['width']}x{info['height']}, "
                  f"{time.time() - t0:.2f}s, size {Path(info['path']).stat().st_size // 1024}KB, "
                  f"hot {info['hotspots']}")
    finally:
        await tracker.close()


if __name__ == "__main__":
    asyncio.run(main())
