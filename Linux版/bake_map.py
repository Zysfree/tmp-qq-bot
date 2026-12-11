# -*- coding: utf-8 -*-
"""烘焙地图底图：官�?TMP 瓦片(level3 路网) + 城市标签，输�?JPEG 底图�?
用法：python bake_map.py [ets|promods|all]
输出：data/map_bg_ets.jpg / data/map_bg_promods.jpg（宽 2400，黑�?+ 黄色路网 + 城名�?同时输出 data/map_meta_<type>.json（crop 范围，供运行时把游戏坐标映射到像素）�?"""
from __future__ import annotations

import io
import json
import math
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from PIL import Image, ImageChops, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "map_tiles"

TILE = {
    "ets": {"url": "https://map-cdn.krashnz.com/ets2map/ets2/v1.62", "offx": -22},
    "promods": {"url": "https://map-cdn.krashnz.com/ets2map/promods/v2.80", "offx": -145},
}
LEVEL = 3
UNIT = 9000
OUT_W = 2400
BG = (8, 8, 10)
ROAD_YELLOW = (255, 198, 56)


def _tint_roads(tile: Image.Image) -> Image.Image:
    """白色路网 �?黄色；POI 图标等彩色像素保持不变。"""
    r, g, b, a = tile.convert("RGBA").split()
    bright = ImageChops.multiply(
        r.point(lambda v: 255 if v > 175 else 0),
        ImageChops.multiply(g.point(lambda v: 255 if v > 175 else 0),
                            b.point(lambda v: 255 if v > 175 else 0)),
    )
    mask = ImageChops.multiply(bright, a)
    out = tile.convert("RGBA").copy()
    out.paste(ROAD_YELLOW + (255,), (0, 0), mask)
    return out


def _unpremultiply(tile: Image.Image) -> Image.Image:

    """缩放后 RGB 与透明黑混合会变暗：按 alpha 还原亮度，让细路网保持饱和黄色。"""

    tile = tile.convert("RGBA")

    r, g, b, a = tile.split()

    factor = a.point(lambda v: 0 if v == 0 else min(255, (255 * 255) // v))

    r = ImageChops.multiply(r, factor)

    g = ImageChops.multiply(g, factor)

    b = ImageChops.multiply(b, factor)

    return Image.merge("RGBA", (r, g, b, a))



def load_locations(name: str) -> list[dict]:
    fname = "locations_ets2.json" if name == "ets" else f"locations_{name}.json"
    return json.loads((DATA / fname).read_text(encoding="utf-8"))


def walk(nodes):
    for n in nodes:
        yield n
        if isinstance(n.get("pois"), list):
            yield from walk(n["pois"])


def tile_top_left(map_type: str, g: int) -> float:
    return 1000.0 * g + TILE[map_type]["offx"] + 4000 - UNIT / 2


def fetch_tile(client: httpx.Client, map_type: str, gx: int, gy: int) -> Image.Image | None:
    folder = CACHE / map_type / f"z{LEVEL}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{gx}_{gy}.png"
    data = None
    if path.exists():
        data = path.read_bytes()
    if data is None:
        try:
            resp = client.get(f"{TILE[map_type]['url']}/{gx}_{gy}_{LEVEL}.png", timeout=30)
        except Exception:
            return None
        if resp.status_code != 200 or len(resp.content) < 100:
            return None
        data = resp.content
        path.write_bytes(data)
    try:
        return Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        return None


def cities_of(loc: list[dict]):
    out = []
    for n in walk(loc):
        if n.get("type") == "city":
            out.append((str(n.get("name")), float(n["x"]), float(n["y"])))
    return out


def write_calib(map_type: str) -> None:
    """城市对：地图世界坐标 <-> 游戏坐标（用于运行时校准玩家位置）。"""
    loc = load_locations(map_type)
    game = {}
    cities = json.loads((DATA / "cities_eu.json").read_text(encoding="utf-8"))["citiesList"]
    for c in cities:
        key = (c.get("realName") or "").strip().lower()
        if key and key not in game:
            game[key] = [float(c["x"]), float(c["z"])]
    pairs = []
    for name, mx, my in cities_of(loc):
        g = game.get(name.strip().lower())
        if g:
            pairs.append([g[0], g[1], mx, my])
    out = DATA / f"map_calib_{map_type}.json"
    out.write_text(json.dumps(pairs), encoding="utf-8")
    print(f"[{map_type}] calib pairs {len(pairs)} -> {out}")


def bake(map_type: str) -> None:
    t0 = time.time()
    write_calib(map_type)
    loc = load_locations(map_type)
    cities = cities_of(loc)
    xs = [c[1] for c in cities]
    ys = [c[2] for c in cities]
    x0, x1 = min(xs) - 2500, max(xs) + 2500
    y0, y1 = min(ys) - 2500, max(ys) + 2500
    scale = OUT_W / (x1 - x0)
    out_h = int(round((y1 - y0) * scale))
    meta = {"map_type": map_type, "width": OUT_W, "height": out_h, "x0": x0, "y0": y0,
            "x1": x1, "y1": y1, "scale": scale}
    (DATA / f"map_meta_{map_type}.json").write_text(json.dumps(meta), encoding="utf-8")
    print(f"[{map_type}] crop x {x0:.0f}..{x1:.0f} y {y0:.0f}..{y1:.0f} -> {OUT_W}x{out_h}")

    gx_min, gx_max, gy_min, gy_max = -100, 88, -124, 91
    if map_type == "promods":
        gx_min, gx_max, gy_min, gy_max = -144, 206, -166, 130
    gxs = [g for g in range(gx_min, gx_max + 1, 9)]
    gys = [g for g in range(gy_min, gy_max + 1, 9)]
    gxs = [g for g in gxs if tile_top_left(map_type, g) < x1 and tile_top_left(map_type, g) + UNIT > x0]
    gys = [g for g in gys if tile_top_left(map_type, g) < y1 and tile_top_left(map_type, g) + UNIT > y0]
    jobs = [(gx, gy) for gx in gxs for gy in gys]
    print(f"[{map_type}] tiles {len(jobs)}")

    img = Image.new("RGB", (OUT_W, out_h), BG)
    size = max(1, int(round(UNIT * scale)))
    with ThreadPoolExecutor(max_workers=16) as pool:
        for idx, (job, tile) in enumerate(zip(jobs, pool.map(lambda j: fetch_tile(_client, map_type, *j), jobs))):
            gx, gy = job
            if tile is None:
                continue
            tl_x = tile_top_left(map_type, gx)
            tl_y = tile_top_left(map_type, gy)
            sx = int(round((tl_x - x0) * scale))
            sy = int(round((tl_y - y0) * scale))
            tile = _tint_roads(tile)
            tile = _unpremultiply(tile.resize((size, size), Image.LANCZOS))
            img.paste(tile, (sx, sy), tile)
            if idx % 50 == 0:
                print(f"  [{map_type}] {idx}/{len(jobs)}")
    print(f"[{map_type}] tiles done {time.time() - t0:.0f}s")

    # 城市标签（自绘，碰撞避让；大城优先）
    draw = ImageDraw.Draw(img)
    font = None
    for _path in (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",   # Linux: fonts-noto-cjk
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",           # Linux: fonts-wqy-microhei
        r"C:\Windows\Fonts\msyh.ttc",                               # Windows: 微软雅黑
        r"C:\Windows\Fonts\simhei.ttf",                             # Windows: 黑体
    ):
        try:
            font = ImageFont.truetype(_path, 13)
            break
        except OSError:
            continue
    if font is None:
        font = ImageFont.load_default()
    order = sorted(cities, key=lambda c: -c[1])  # 无所谓顺序，后面按名称长度排
    # 先画大点城市（人口数据没有，用名称长度做微弱权重没意义，按 y 从上到下顺序即可）
    placed: list[tuple[float, float, float, float]] = []
    count = 0
    for name, cx, cy in order:
        sx = (cx - x0) * scale
        sy = (cy - y0) * scale
        if not (0 <= sx <= OUT_W and 0 <= sy <= out_h):
            continue
        r = 2
        box = draw.textbbox((0, 0), name, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        lx, ly = sx + r + 2, sy - th / 2
        rect = (lx - 1, ly - 1, lx + tw + 1, ly + th + 1)
        if any(not (rect[2] < b[0] or rect[0] > b[2] or rect[3] < b[1] or rect[1] > b[3]) for b in placed):
            continue
        placed.append(rect)
        draw.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(235, 240, 250))
        draw.text((lx, ly), name, font=font, fill=(210, 218, 232))
        count += 1
    print(f"[{map_type}] labels {count}")

    out = DATA / f"map_bg_{map_type}.jpg"
    img.save(out, quality=88, optimize=True)
    print(f"[{map_type}] saved {out} {out.stat().st_size/1024:.0f}KB in {time.time() - t0:.0f}s")


def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    types = ["ets", "promods"] if which == "all" else [which]
    global _client
    with httpx.Client(headers={"User-Agent": "Mozilla/5.0"}) as client:
        _client = client
        for t in types:
            bake(t)


_client: httpx.Client | None = None

if __name__ == "__main__":
    main()


