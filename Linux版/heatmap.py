# -*- coding: utf-8 -*-

"""路况热点图渲染：把在线玩家按游戏坐标画到 TruckersMP 官方地图底图上��?


底图（路�?+ 城市名）�?bake_map.py 预先生成�?
  data/map_bg_{ets|promods}.jpg

  data/map_meta_{ets|promods}.json   # 裁剪范围/缩放

  data/map_calib_{ets|promods}.json  # 城市对（游戏坐标 <-> 地图世界坐标�?


每个服务器渲染一张图：红�?玩家，红色光�?密度，热点城市带人数标签�?
"""

from __future__ import annotations



import io
import logging

import json

import math

from collections import Counter

from pathlib import Path



import httpx

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

log = logging.getLogger("heatmap")



DATA_DIR = Path(__file__).resolve().parent / "data"
ICON_DIR = DATA_DIR / "map_icons"
ICON_URL = "https://map.truckersmp.com/mapicons"
AVATAR_DIR = DATA_DIR / "avatars"

_AVATAR_WARNED: set[str] = set()



# 官方地图瓦片（level3 = 路网；与 bake_map.py 保持丢�致）

# 瓦片网格：gx �?{xMin + 9k}, gy �?{yMin + 9k}；瓦片世界坐标中�?= 1000*g + offset + 4000

TILE = {

    "ets": {"url": "https://map-cdn.krashnz.com/ets2map/ets2/v1.62",

            "offx": -22, "offy": -22, "gx0": -100, "gy0": -124},

    "promods": {"url": "https://map-cdn.krashnz.com/ets2map/promods/v2.80",

                "offx": -145, "offy": -18, "gx0": -144, "gy0": -166},

}

LEVEL = 3

UNIT = 9000.0

# 国家级边界线：level2 瓦片（每�?3000 地图单位，网格步�?3，起点同 gx0/gy0�?
BORDER_LEVEL = 2

BORDER_UNIT = 3000.0

BORDER_STEP = 3



ROAD_YELLOW = (255, 198, 56)

BORDER_WHITE = (238, 243, 250)

BG_COLOR = (8, 8, 10)



FONT_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",  # Linux: apt install fonts-noto-cjk
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",          # Linux: apt install fonts-wqy-microhei
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
)



HOT_RED = (255, 72, 72)

HOT_GLOW = (255, 55, 55, 66)

LABEL_GOLD = (255, 206, 94)

LABEL_BG = (0, 0, 0, 150)



MAP_TYPES = ("ets", "promods")



_cache: dict[str, object] = {}





def _font(size: int):

    key = f"font:{size}"

    if key not in _cache:

        for path in FONT_CANDIDATES:

            try:

                _cache[key] = ImageFont.truetype(path, size)

                break

            except OSError:

                continue

        else:

            _cache[key] = ImageFont.load_default()

    return _cache[key]





def load_meta(map_type: str) -> dict:

    key = f"meta:{map_type}"

    if key not in _cache:

        path = DATA_DIR / f"map_meta_{map_type}.json"

        if not path.exists():

            raise FileNotFoundError(f"缺少地图底图元数据 {path}，请先运行 python bake_map.py")

        _cache[key] = json.loads(path.read_text(encoding="utf-8"))

    return _cache[key]  # type: ignore[return-value]





def load_base(map_type: str) -> Image.Image:

    key = f"base:{map_type}"

    if key not in _cache:

        path = DATA_DIR / f"map_bg_{map_type}.jpg"

        if not path.exists():

            raise FileNotFoundError(f"缺少地图底图 {path}，请先运行 python bake_map.py")

        _cache[key] = Image.open(path).convert("RGBA")

    return _cache[key].copy()  # type: ignore[union-attr]





def _game_cities() -> list[tuple[float, float, str]]:

    """ETS2 城市游戏坐标（用于热点计数）。"""

    key = "game_cities"

    if key not in _cache:

        path = DATA_DIR / "cities_eu.json"

        if not path.exists():

            raise FileNotFoundError(f"缺少城市坐标数据 {path}")

        data = json.loads(path.read_text(encoding="utf-8"))

        points = []

        for c in data.get("citiesList") or []:

            try:

                points.append((float(c.get("x") or 0), float(c.get("z") or 0),

                               str(c.get("realName") or c.get("name") or "")))

            except (TypeError, ValueError):

                continue

        _cache[key] = points

    return _cache[key]  # type: ignore[return-value]





def _fit(pairs: list[list[float]]):

    n = len(pairs)

    sx = sum(p[0] for p in pairs); sy = sum(p[2] for p in pairs)

    sx2 = sum(p[0] * p[0] for p in pairs); sxy = sum(p[0] * p[2] for p in pairs)

    a = (n * sxy - sx * sy) / (n * sx2 - sx * sx) if (n * sx2 - sx * sx) else 1.0

    b = (sy - a * sx) / n

    sz = sum(p[1] for p in pairs); syy = sum(p[3] for p in pairs)

    sz2 = sum(p[1] * p[1] for p in pairs); szy = sum(p[1] * p[3] for p in pairs)

    c = (n * szy - sz * syy) / (n * sz2 - sz * sz) if (n * sz2 - sz * sz) else 1.0

    d = (syy - c * sz) / n

    return a, b, c, d





def _transform_factory(map_type: str):

    """游戏坐标 → TMP 地图坐标：直接一致；仅英国区域按官方 0.75 缩放平移。

    依据 map.truckersmp.com 的 app.js：isInUkRegion(gx, gy) 时
    map = (0.75*gx - 8337, 0.75*gy - 1000)，其余情况与游戏坐标相同。
    """

    key = f"tf:{map_type}"

    if key not in _cache:

        def tf(gx: float, gy: float) -> tuple[float, float]:

            if gy > -86000 and gx < -30100 and gy < -0.14 * gx - 10040:

                return 0.75 * gx - 8337.0, 0.75 * gy - 1000.0

            return float(gx), float(gy)

        _cache[key] = tf

    return _cache[key]


def _map_cities(map_type: str) -> list[tuple[str, float, float]]:

    """地图世界坐标下的城市（来自官�?locations 文件，与底图吻合）。"""

    key = f"map_cities:{map_type}"

    if key not in _cache:

        fname = "locations_ets2.json" if map_type == "ets" else f"locations_{map_type}.json"

        path = DATA_DIR / fname

        points: list[tuple[str, float, float]] = []

        try:

            data = json.loads(path.read_text(encoding="utf-8"))



            def walk(nodes):

                for n in nodes:

                    yield n

                    for sub in n.get("pois") or []:

                        yield from walk([sub])



            for n in walk(data):

                if n.get("type") == "city":

                    try:

                        points.append((str(n.get("name")), float(n["x"]), float(n["y"])))

                    except (KeyError, TypeError, ValueError):

                        continue

        except (OSError, ValueError):

            points = []

        _cache[key] = points

    return _cache[key]  # type: ignore[return-value]





def _tile_left(map_type: str, g: int, level: int = LEVEL) -> float:

    # 各层级瓦片世界的左上角都�?1000*g + offset - 500（level 只影响瓦片尺寸）

    return 1000.0 * g + TILE[map_type]["offx"] - 500.0





def tile_left(map_type: str, g: int) -> float:

    return _tile_left(map_type, g, LEVEL)





def tile_top(map_type: str, g: int) -> float:

    return 1000.0 * g + TILE[map_type]["offy"] + 4000 - UNIT / 2





def _tint_roads(tile: Image.Image) -> Image.Image:

    """把瓦片里�?白色路网"染成黄色，其余（POI 图标等彩色像素）保持原样。"""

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


def _fetch_tile(map_type: str, gx: int, gy: int) -> Image.Image | None:

    """取一�?level3 路网瓦片（磁盘缓存，没有则联网下载）。失败返�?None。"""

    folder = DATA_DIR / "map_tiles" / map_type / f"z{LEVEL}"

    path = folder / f"{gx}_{gy}.png"

    data = None

    if path.exists():

        try:

            data = path.read_bytes()

        except OSError:

            data = None

    if data is None:

        try:

            resp = httpx.get(

                f"{TILE[map_type]['url']}/{gx}_{gy}_{LEVEL}.png",

                timeout=20,

                headers={"User-Agent": "Mozilla/5.0"},

            )

        except Exception:

            return None

        if resp.status_code != 200 or len(resp.content) < 100:

            return None

        data = resp.content

        try:

            folder.mkdir(parents=True, exist_ok=True)

            path.write_bytes(data)

        except OSError:

            pass

    try:

        return Image.open(io.BytesIO(data)).convert("RGBA")

    except Exception:

        return None





def _fetch_border_tile(map_type: str, gx: int, gy: int) -> Image.Image | None:

    """取一�?level2 边界瓦片（白色国界线，磁盘缓存）。失败返�?None。"""

    folder = DATA_DIR / "map_tiles" / map_type / f"z{BORDER_LEVEL}"

    path = folder / f"{gx}_{gy}.png"

    data = None

    if path.exists():

        try:

            data = path.read_bytes()

        except OSError:

            data = None

    if data is None:

        try:

            resp = httpx.get(

                f"{TILE[map_type]['url']}/{gx}_{gy}_{BORDER_LEVEL}.png",

                timeout=20,

                headers={"User-Agent": "Mozilla/5.0"},

            )

        except Exception:

            return None

        if resp.status_code != 200 or len(resp.content) < 100:

            return None

        data = resp.content

        try:

            folder.mkdir(parents=True, exist_ok=True)

            path.write_bytes(data)

        except OSError:

            pass

    try:

        return Image.open(io.BytesIO(data)).convert("RGBA")

    except Exception:

        return None





def _road_dir(map_type: str, x: float, y: float) -> float | None:
    """估算玩家脚下道路的走向（地图坐标系，度，0=正北，返回 [0,180) 或双向 0..180）。

    只取玩家周围 ~12px 的黄色路面像素做 PCA，避开路口/弯道；失败返回 None。
    """
    import numpy as _np

    size = 320
    span = 600.0
    left = x - span / 2
    top = y - span / 2
    k = size / span
    gx0, gy0 = TILE[map_type]["gx0"], TILE[map_type]["gy0"]
    ox = _tile_left(map_type, gx0)
    oy = _tile_left(map_type, gy0)
    import math as _m

    k0 = int(_m.floor((left - ox) / UNIT))
    k1 = int(_m.ceil((left + span - ox) / UNIT))
    j0 = int(_m.floor((top - oy) / UNIT))
    j1 = int(_m.ceil((top + span - oy) / UNIT))
    img = Image.new("RGBA", (size, size), (0, 0, 0, 255))
    for a in range(k0, k1 + 1):
        for b in range(j0, j1 + 1):
            gx, gy = gx0 + 9 * a, gy0 + 9 * b
            tile = _fetch_tile(map_type, gx, gy)
            if tile is None:
                continue
            sx = int(round((_tile_left(map_type, gx) - left) * k))
            sy = int(round((_tile_left(map_type, gy) - top) * k))
            tw = max(1, int(round(UNIT * k)))
            tile = tile.resize((tw, tw), Image.LANCZOS)
            img.paste(tile, (sx, sy), tile)
    arr = _np.asarray(img.convert("RGB"), dtype=_np.float32)
    cy, cx = size // 2, size // 2
    ys, xs = _np.mgrid[0:size, 0:size]
    dist = _np.hypot(xs - cx, ys - cy)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    for radius in (9.0, 14.0):
        mask = (r > 170) & (g > 120) & (b < 140) & (dist <= radius)
        pts = _np.column_stack([xs[mask] - cx, ys[mask] - cy]).astype(_np.float64)
        if len(pts) >= 12:
            break
    else:
        return None
    pts = pts - pts.mean(axis=0)
    cov = pts.T @ pts
    if cov[0, 0] + cov[1, 1] <= 1e-6:
        return None
    vals, vecs = _np.linalg.eigh(cov)
    vx, vy = vecs[:, int(_np.argmax(vals))]
    return _m.degrees(_m.atan2(vx, -vy)) % 180.0


def _player_icon() -> Image.Image:

    """TMP 官网地图同款车辆标记：深色车�?+ 蓝色车头箭头，车头朝上（北）。"""

    key = "icon:player"

    if key not in _cache:

        s = 72

        icon = Image.new("RGBA", (s, s), (0, 0, 0, 0))

        d = ImageDraw.Draw(icon)

        # 车身（俯视卡车，深灰蓝 + 白描边，黑底上也清晰）
        d.rounded_rectangle([22, 26, 50, 56], radius=8, fill=(52, 56, 68, 255),
                            outline=(240, 244, 252, 255), width=3)
        # 车头：蓝色箭头（指向行驶方向）
        d.polygon([(36, 8), (22, 30), (50, 30)], fill=(36, 86, 255, 255))
        d.polygon([(36, 13), (27, 29), (45, 29)], fill=(130, 170, 255, 255))
        # 尾部小灯
        d.rectangle([29, 51, 43, 56], fill=(96, 104, 122, 255))

        _cache[key] = icon

    return _cache[key]  # type: ignore[return-value]





def _map_pois(map_type: str) -> list[tuple[str, float, float]]:

    """官方 locations 里的 POI（道路编号/货场/特殊地点），返回 (图标名, 地图x, 地图y)。"""

    key = f"pois:{map_type}"

    if key in _cache:

        return _cache[key]  # type: ignore[return-value]

    fname = "locations_ets2.json" if map_type == "ets" else f"locations_{map_type}.json"

    path = DATA_DIR / fname

    pois: list[tuple[str, float, float]] = []

    if path.exists():

        try:

            data = json.loads(path.read_text(encoding="utf-8"))

        except (OSError, ValueError):

            data = []

        stack = list(data) if isinstance(data, list) else []

        while stack:

            node = stack.pop()

            if not isinstance(node, dict):

                continue

            if isinstance(node.get("pois"), list):

                stack.extend(node["pois"])

            name = node.get("name")

            px, py = node.get("x"), node.get("y")

            if isinstance(name, str) and px is not None and py is not None:

                try:

                    pois.append((name, float(px), float(py)))

                except (TypeError, ValueError):

                    pass

    _cache[key] = pois

    return pois


def _fetch_poi_icon(map_type: str, name: str) -> Image.Image | None:

    """下载并缓存单个 POI 图标（官方 /mapicons/<map>/<name>.png）。"""

    key = f"poiicon:{map_type}:{name}"

    if key in _cache:

        return _cache[key]  # type: ignore[return-value]

    folder = ICON_DIR / map_type

    folder.mkdir(parents=True, exist_ok=True)

    path = folder / f"{name}.png"

    if not path.exists():

        mapname = "ets2" if map_type == "ets" else "promods"

        try:

            resp = httpx.get(f"{ICON_URL}/{mapname}/{name}.png", timeout=6,

                             headers={"User-Agent": "Mozilla/5.0"})

            if resp.status_code != 200 or not resp.content:

                path.write_bytes(b"")  # 记录 404，避免下次重复请求

                _cache[key] = None

                return None

            path.write_bytes(resp.content)

        except (OSError, httpx.HTTPError):

            _cache[key] = None

            return None

    if path.stat().st_size == 0:

        _cache[key] = None

        return None

    try:

        image = Image.open(path).convert("RGBA")

    except OSError:

        _cache[key] = None

        return None

    _cache[key] = image

    return image


def _square(image: Image.Image) -> Image.Image:

    """按短边中心裁成正方形。"""

    w, h = image.size

    side = min(w, h)

    left = (w - side) // 2

    top = (h - side) // 2

    return image.crop((left, top, left + side, top + side))


def _http_get_bytes(url: str, timeout: float = 8) -> tuple[bytes | None, str | None]:
    """用 urllib 下载（部分网络下 httpx 会被本机软件 RST，urllib 正常）。"""
    import urllib.error
    import urllib.request

    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 (TruckersMP bot)"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return resp.read(), None
            return None, f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}"


def _avatar_image(tmp_id: str, url: str) -> Image.Image | None:

    """下载并缓存玩家头像（data/avatars/<tmp_id>.jpg）。

    依次尝试：小头像 -> 原图 -> 图片代理（wsrv.nl），全部失败则返回 None（改用首字母圆标）。
    """

    if not url or "defaultavatar" in url.lower():

        return None  # 官方默认头像 = 灰色小人，改用首字母圆标

    folder = AVATAR_DIR

    folder.mkdir(parents=True, exist_ok=True)

    path = folder / f"{tmp_id}.jpg"

    if not path.exists() or path.stat().st_size == 0:

        import urllib.parse as _up

        big_url = url.replace("/small/", "/")
        candidates = [big_url, url]  # 优先原图（更大更清晰），失败再用小图
        candidates.append("https://wsrv.nl/?url=" + _up.quote(url, safe=""))
        last_error = None

        for candidate in dict.fromkeys(candidates):

            for _attempt in range(2):

                data, err = _http_get_bytes(candidate, timeout=8)

                if data:

                    path.write_bytes(data)

                    last_error = None

                    break

                last_error = err

            if last_error is None:

                break

        if last_error is not None:

            if tmp_id not in _AVATAR_WARNED:

                _AVATAR_WARNED.add(tmp_id)

                log.warning("头像下载失败（%s）：%s，已改用首字母圆标", tmp_id, last_error)

            return None

    try:

        image = Image.open(path).convert("RGBA")

    except OSError:

        return None

    if image.width < 16 or image.height < 16:

        return None  # 图太小（异常文件），改用首字母圆标

    return image


def _road_angle_from_img(rgb, px: float, py: float, radius: float = 13.0) -> float | None:
    """从已渲染的地图图像里，用玩家周围黄色路面的 PCA 走向作为箭头方向。"""
    import numpy as _np

    h, w = rgb.shape[:2]
    ys, xs = _np.mgrid[0:h, 0:w]
    dist = _np.hypot(xs - px, ys - py)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mask = (r > 170) & (g > 120) & (b < 140) & (dist <= radius)
    pts = _np.column_stack([xs[mask] - px, ys[mask] - py]).astype(_np.float64)
    if len(pts) < 12:
        return None
    pts = pts - pts.mean(axis=0)
    cov = pts.T @ pts
    if float(cov[0, 0] + cov[1, 1]) <= 1e-6:
        return None
    vals, vecs = _np.linalg.eigh(cov)
    vx, vy = vecs[:, int(_np.argmax(vals))]
    import math as _m

    return _m.degrees(_m.atan2(vx, -vy)) % 180.0


def _draw_player_pin(img: Image.Image, draw: ImageDraw.ImageDraw,

                     px: float, py: float, heading: float | None) -> None:

    """�?(px, py) 画玩家车辆标记：中心对准坐标，按朝向旋转（车�?行驶方向）。"""

    icon = _player_icon()

    hd = float(heading or 0.0)

    size = 52

    car = icon.resize((size, size), Image.LANCZOS).rotate(-hd, resample=Image.BICUBIC,
                                                         expand=True)

    img.paste(car, (int(round(px - car.width / 2)), int(round(py - car.height / 2))), car)





def render_location_zoom(

    name: str,

    x: float,

    y: float,

    map_type: str,

    out_path: Path,

    subtitle: str = "",

    span: float = 3000.0,

    size: int = 1000,

    heading: float | None = None,

    tmp_id: str = "",

    avatar_url: str = "",

) -> dict:

    """玩家位置特写：以玩家为中心裁丢�块官方地图（黑底黄路白边界），标出玩家。"""

    meta = load_meta(map_type)

    x0, y0, x1, y1 = (float(meta["x0"]), float(meta["y0"]),

                      float(meta["x1"]), float(meta["y1"]))

    tf = _transform_factory(map_type)

    mx, my = tf(float(x), float(y))



    span = min(float(span), x1 - x0, y1 - y0)

    left = min(max(mx - span / 2, x0), x1 - span)

    top = min(max(my - span / 2, y0), y1 - span)

    k = size / span  # 输出像素 / 地图单位



    img = Image.new("RGBA", (size, size), BG_COLOR + (255,))

    gx0 = int(TILE[map_type]["gx0"])

    gy0 = int(TILE[map_type]["gy0"])

    ox = tile_left(map_type, gx0)

    oy = tile_top(map_type, gy0)

    k0 = int(math.floor((left - ox) / UNIT))

    k1 = int(math.ceil((left + span - ox) / UNIT))

    j0 = int(math.floor((top - oy) / UNIT))

    j1 = int(math.ceil((top + span - oy) / UNIT))

    tile_px = max(1, int(round(UNIT * k)))

    for kg in range(k0, k1 + 1):

        for kj in range(j0, j1 + 1):

            gx, gy = gx0 + 9 * kg, gy0 + 9 * kj

            tile = _fetch_tile(map_type, gx, gy)

            if tile is None:

                continue

            sx = int(round((tile_left(map_type, gx) - left) * k))

            sy = int(round((tile_top(map_type, gy) - top) * k))

            tile = _tint_roads(tile)

            tile = _unpremultiply(tile.resize((tile_px, tile_px), Image.LANCZOS))

            img.paste(tile, (sx, sy), tile)



    # 国家级边界线（白色，盖在黄色路网之上�?
    # 说明：官�?level2 瓦片其实也是白色路网（更细一级），不能叠加，否则路网变白�?
    # 这里只画地图外框白线（视觉边界）�?
    draw0 = ImageDraw.Draw(img)

    draw0.rectangle([1, 1, size - 2, size - 2], outline=(235, 240, 250, 220), width=3)



    draw = ImageDraw.Draw(img)

    # 官方 POI 图标：道路编号、货场/公司、特殊地点（边界/轮渡等）
    half = span / 2 + 80
    try:
        pois = _map_pois(map_type)
    except Exception:
        pois = []
    candidates: list[tuple[str, int, int]] = []
    for poi_name, poi_x, poi_y in pois:
        if abs(poi_x - mx) > half or abs(poi_y - my) > half:
            continue
        candidates.append((
            poi_name,
            int(round((poi_x - left) * k)),
            int(round((poi_y - top) * k)),
        ))
    missing = sorted({name for name, _, _ in candidates
                      if f"poiicon:{map_type}:{name}" not in _cache})
    if missing:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(lambda n: _fetch_poi_icon(map_type, n), missing))
    poi_icons: list[tuple[float, float, Image.Image]] = []
    for poi_name, psx, psy in candidates:
        icon = _fetch_poi_icon(map_type, poi_name)
        if icon is None:
            continue
        poi_icons.append((float(psx), float(psy), icon))
    for psx, psy, icon in sorted(poi_icons, key=lambda item: -item[2].width):
        px = max(16, min(46, int(round(icon.width * k * 2.4))))
        drawn = icon.resize((px, px), Image.LANCZOS)
        img.paste(drawn, (int(round(psx - px / 2)), int(round(psy - px / 2))), drawn)

    # 近处城市名（避开玩家标记）
    city_font = _font(14)

    px_ = (mx - left) * k

    py_ = (my - top) * k

    placed: list[tuple[int, int, int, int]] = [

        (int(px_) - 26, int(py_) - 26, 52, 52)

    ]



    def overlaps(box) -> bool:

        x_, y_, w_, h_ = box

        for bx, by, bw, bh in placed:

            if not (x_ + w_ < bx or bx + bw < x_ or y_ + h_ < by or by + bh < y_):

                return True

        return False



    for cname, cx, cy in _map_cities(map_type):

        if not (left <= cx <= left + span and top <= cy <= top + span):

            continue

        cx_px = (cx - left) * k

        cy_px = (cy - top) * k

        box = draw.textbbox((0, 0), cname, font=city_font)

        tw, th = box[2] - box[0], box[3] - box[1]

        right_box = (int(cx_px) + 7, int(cy_px) - th, tw, th)

        left_box = (int(cx_px) - tw - 7, int(cy_px) - th, tw, th)

        if not overlaps(right_box):

            tx, ty = int(cx_px) + 7, int(cy_px) - th - 1

            label_box = right_box

        elif not overlaps(left_box):

            tx, ty = int(cx_px) - tw - 7, int(cy_px) - th - 1

            label_box = left_box

        else:

            continue

        draw.ellipse([cx_px - 2.5, cy_px - 2.5, cx_px + 2.5, cy_px + 2.5],

                     fill=(235, 240, 250))

        draw.text((tx, ty), cname, font=city_font, fill=(225, 232, 245))

        placed.append(label_box)



    # 玩家标记：官方地图同款图钉（尖端指向坐标，随朝向旋转）
    draw_hd = heading
    try:
        import numpy as _np

        road = _road_angle_from_img(_np.asarray(img.convert("RGB")), px_, py_)
    except Exception:
        road = None
    if road is not None:
        if draw_hd is None:
            draw_hd = road
        else:
            diff = (float(draw_hd) - road) % 360.0
            draw_hd = road if (diff <= 90.0 or diff >= 270.0) else road + 180.0
        draw_hd = float(draw_hd) % 360.0
    _draw_player_pin(img, draw, px_, py_, draw_hd)



    # 顶部标题�?+ 底部说明

    draw.rectangle([0, 0, size, 70], fill=(6, 9, 16, 218))

    draw.text((26, 14), f"{name} · 位置", font=_font(30), fill=(245, 248, 255))

    if subtitle:

        draw.text((28, 50), subtitle, font=_font(15), fill=(150, 165, 190))

    km = span / 1000.0

    band_top = size - 78

    draw.rectangle([0, band_top, size, size], fill=(6, 9, 16, 226))

    draw.line([0, band_top, size, band_top], fill=(38, 46, 62), width=2)

    # 最下方：玩家头像 + 名称 + TMP ID
    avatar = _avatar_image(tmp_id, avatar_url) if tmp_id else None

    av = 52

    ax, ay = 24, band_top + 13

    if avatar is not None:

        circle = Image.new("RGBA", (av, av), (0, 0, 0, 0))

        ImageDraw.Draw(circle).ellipse([0, 0, av - 1, av - 1], fill=(255, 255, 255, 255))

        mask = Image.new("L", (av, av), 0)

        ImageDraw.Draw(mask).ellipse([0, 0, av - 1, av - 1], fill=255)

        square = _square(avatar).resize((av, av), Image.LANCZOS)

        circle.paste(square, (0, 0), mask)

        img.paste(circle, (ax, ay), circle)

        draw.ellipse([ax, ay, ax + av - 1, ay + av - 1], outline=(235, 240, 250, 255), width=2)

    else:

        draw.ellipse([ax, ay, ax + av - 1, ay + av - 1], fill=(54, 60, 74, 255),

                     outline=(235, 240, 250, 255), width=2)

        initial = (name.strip()[:1] or "?").upper()

        ib = draw.textbbox((0, 0), initial, font=_font(26))

        draw.text((ax + av / 2 - (ib[2] - ib[0]) / 2,

                   ay + av / 2 - (ib[3] - ib[1]) / 2 - 4),

                  initial, font=_font(26), fill=(255, 255, 255))

    text_x = ax + av + 16

    text_w = size - 24 - 190 - text_x

    shown = name

    name_font = _font(22)

    while shown and draw.textlength(shown, font=name_font) > text_w:

        shown = shown[:-1]

    if shown != name:

        shown = shown[:-1] + "…"

    draw.text((text_x, band_top + 12), shown, font=name_font, fill=(245, 248, 255))

    if tmp_id:

        draw.text((text_x, band_top + 46), f"TMP ID: {tmp_id}", font=_font(15),

                  fill=(165, 178, 200))

    # 右下角：视野 + 数据来源
    right1 = f"视野约 {km:.0f} km"

    rb1 = draw.textbbox((0, 0), right1, font=_font(14))

    draw.text((size - 24 - (rb1[2] - rb1[0]), band_top + 12), right1,

              font=_font(14), fill=(205, 214, 232))

    right2 = "TruckersMP 官方地图"

    rb2 = draw.textbbox((0, 0), right2, font=_font(12))

    draw.text((size - 24 - (rb2[2] - rb2[0]), band_top + 40), right2,

              font=_font(12), fill=(120, 134, 158))



    out_path.parent.mkdir(parents=True, exist_ok=True)

    if out_path.suffix.lower() in (".jpg", ".jpeg"):

        img.convert("RGB").save(out_path, "JPEG", quality=90, optimize=True)

    else:

        img.convert("RGB").save(out_path)

    return {"path": str(out_path), "width": size, "height": size}





def render_player_heatmap(

    players: list[dict],

    map_type: str,

    out_path: Path,

    title: str,

    subtitle: str = "",

    hotspot_top: int = 5,

    hotspot_radius: float = 2600.0,

) -> dict:

    """players: [{"id": int, "name": str, "x": float, "y": float}]（游戏坐标）。"""

    meta = load_meta(map_type)

    x0, y0, scale = float(meta["x0"]), float(meta["y0"]), float(meta["scale"])

    w, h = int(meta["width"]), int(meta["height"])



    img = load_base(map_type)

    tf = _transform_factory(map_type)



    pts: list[tuple[float, float]] = []

    for p in players:

        mx, my = tf(float(p["x"]), float(p["y"]))

        sx = (mx - x0) * scale

        sy = (my - y0) * scale

        if -40 <= sx <= w + 40 and -40 <= sy <= h + 40:

            pts.append((sx, sy))



    # 热点：玩家附近城市计�?
    hot: list[tuple[str, int]] = []

    hot_xy: dict[str, tuple[float, float]] = {}

    if hotspot_top:

        counts: Counter = Counter()

        city_game: dict[str, tuple[float, float]] = {}

        for p in players:

            px, py = float(p["x"]), float(p["y"])

            best = None

            best_d = hotspot_radius ** 2

            for cx, cz, name in _game_cities():

                d2 = (cx - px) ** 2 + (cz - py) ** 2

                if d2 < best_d:

                    best, best_d = name, d2

            if best:

                counts[best] += 1

                if best not in city_game:

                    city_game[best] = (px, py)

        hot = counts.most_common(hotspot_top)

        for name, _ in hot:

            gx, gz = city_game[name]

            mx, my = tf(gx, gz)

            hot_xy[name] = ((mx - x0) * scale, (my - y0) * scale)



    # 光晕�?
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    gd = ImageDraw.Draw(glow)

    for sx, sy in pts:

        gd.ellipse([sx - 9, sy - 9, sx + 9, sy + 9], fill=HOT_GLOW)

    glow = glow.filter(ImageFilter.GaussianBlur(4))

    img = Image.alpha_composite(img, glow)

    draw = ImageDraw.Draw(img)



    for sx, sy in pts:

        draw.ellipse([sx - 2.6, sy - 2.6, sx + 2.6, sy + 2.6], fill=HOT_RED)



    title_font = _font(34)

    sub_font = _font(17)

    legend_font = _font(15)

    hot_font = _font(15)

    draw.text((30, 22), title, font=title_font, fill=(245, 248, 255))

    if subtitle:

        draw.text((32, 68), subtitle, font=sub_font, fill=(140, 155, 180))

    draw.text((32, h - 30), "红点 = 在线玩家 · 光晕 = 密度 · 底图 TruckersMP 官方地图",

              font=legend_font, fill=(110, 124, 148))



    for name, cnt in hot:

        pos = hot_xy.get(name)

        if not pos:

            continue

        sx, sy = pos

        if not (0 <= sx <= w and 0 <= sy <= h):

            continue

        txt = f"{name} {cnt}"

        box = draw.textbbox((0, 0), txt, font=hot_font)

        tw, th = box[2] - box[0], box[3] - box[1]

        draw.rectangle([sx + 6, sy - th - 8, sx + 6 + tw + 8, sy + 2], fill=LABEL_BG)

        draw.text((sx + 10, sy - th - 6), txt, font=hot_font, fill=LABEL_GOLD)



    out_path.parent.mkdir(parents=True, exist_ok=True)

    if out_path.suffix.lower() in (".jpg", ".jpeg"):

        img.convert("RGB").save(out_path, "JPEG", quality=87, optimize=True)

    else:

        img.convert("RGB").save(out_path)

    return {"path": str(out_path), "width": w, "height": h, "count": len(players), "hotspots": hot}



