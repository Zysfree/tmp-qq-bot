# -*- coding: utf-8 -*-
"""TruckersMP 服务器状态 + 在线人数趋势图（深色卡片 + Sparkline）。"""
from __future__ import annotations

import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W = 900
MARGIN = 16
GAP = 14
CARD_H = 174
HEADER_H = 104

BG = (22, 17, 25, 255)
CARD = (30, 25, 32, 255)
CARD_LINE = (44, 38, 48, 255)
TEXT = (242, 238, 245, 255)
TEXT_DIM = (166, 156, 172, 255)
TEXT_FAINT = (128, 118, 136, 255)
ONLINE_DOT = (74, 222, 128, 255)
OFFLINE_DOT = (120, 112, 124, 255)
TREND_LINE = (246, 190, 190, 255)
TREND_FILL = (255, 140, 140, 46)
BADGE_BG = (44, 38, 48, 255)
BADGE_TEXT = (238, 232, 242, 255)

_PREFERRED = ("Simulation 1", "Simulation 2", "[US] Simulation",
              "[Asia] Simulation", "Arcade", "ProMods", "ProMods Arcade")

FONT_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",  # Linux: apt install fonts-noto-cjk
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",          # Linux: apt install fonts-wqy-microhei
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
)

FONT_BOLD_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",     # Linux: fonts-noto-cjk 自带
    r"C:\Windows\Fonts\msyhbd.ttc",
) + FONT_CANDIDATES

_cache: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def _font(size: int, bold: bool = False):
    key = (size, bold)
    if key not in _cache:
        candidates = FONT_BOLD_CANDIDATES if bold else FONT_CANDIDATES
        for path in candidates:
            try:
                _cache[key] = ImageFont.truetype(path, size)
                break
            except OSError:
                continue
        else:
            _cache[key] = ImageFont.load_default()
    return _cache[key]


def _order(servers: list[dict]) -> list[dict]:
    def rank(item: dict) -> tuple[int, int]:
        name = str(item.get("name") or "")
        for i, pref in enumerate(_PREFERRED):
            if name.lower() == pref.lower():
                return (i, 0)
        return (len(_PREFERRED), int(item.get("displayorder") or 0))

    return sorted(servers, key=rank)


def fmt_time_short(tag: str) -> str:
    try:
        return datetime.datetime.strptime(tag, "%Y-%m-%d %H:%M").strftime("%m-%d %H:%M")
    except ValueError:
        return tag


def _draw_sparkline(img: Image.Image, draw: ImageDraw.ImageDraw, box, history: list[dict]) -> None:
    x0, y0, x1, y1 = box
    if len(history) < 2:
        draw.rounded_rectangle(box, radius=6, fill=(24, 20, 26, 255))
        draw.text((x0 + 12, (y0 + y1) // 2 - 9), "暂无趋势数据", font=_font(15),
                  fill=TEXT_FAINT)
        return
    values = [max(0, int(h.get("players") or 0)) for h in history]
    vmin, vmax = min(values), max(values)
    if vmax == vmin:
        vmax = vmin + 10
    pad = max(4.0, (vmax - vmin) * 0.12)
    lo = vmin - pad
    hi = vmax + pad
    n = len(values)
    step = (x1 - x0) / max(1, n - 1)

    def point(i: int, v: float) -> tuple[float, float]:
        return (x0 + i * step, y1 - (v - lo) / (hi - lo) * (y1 - y0))

    poly = [point(i, v) for i, v in enumerate(values)]
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.polygon(poly + [(x1, y1), (x0, y1)], fill=TREND_FILL)
    odraw.line(poly, fill=TREND_LINE, width=2, joint="curve")
    img.alpha_composite(overlay)
    draw.line([(x0, y1), (x1, y1)], fill=(58, 50, 60, 255), width=1)
    # 起止时间
    first, last = fmt_time_short(history[0].get("time", "")), fmt_time_short(history[-1].get("time", ""))
    draw.text((x0, y1 + 4), first, font=_font(12), fill=TEXT_FAINT)
    lw = draw.textbbox((0, 0), last, font=_font(12))[2]
    draw.text((x1 - lw, y1 + 4), last, font=_font(12), fill=TEXT_FAINT)


def render_dashboard(servers: list[dict], out_path: Path,
                     title: str = "TruckersMP 服务器",
                     subtitle: str = "服务器状态与在线人数趋势") -> dict:
    items = [s for s in servers if str(s.get("game") or "ETS2").upper() == "ETS2"]
    if not items:
        items = list(servers)
    items = _order(items)
    height = HEADER_H + len(items) * (CARD_H + GAP) + 34
    img = Image.new("RGBA", (W, height), BG)
    draw = ImageDraw.Draw(img)

    # 顶部标题
    draw.text((MARGIN + 12, 20), title, font=_font(38, True), fill=TEXT)
    draw.text((MARGIN + 13, 66), subtitle, font=_font(19), fill=TEXT_DIM)

    card_w = W - MARGIN * 2
    for idx, s in enumerate(items):
        y = HEADER_H + idx * (CARD_H + GAP)
        draw.rounded_rectangle([MARGIN, y, MARGIN + card_w, y + CARD_H], radius=14,
                               fill=CARD, outline=CARD_LINE, width=1)
        # 状态点 + 名称
        dot = ONLINE_DOT if s.get("online") else OFFLINE_DOT
        draw.ellipse([MARGIN + 22, y + 22, MARGIN + 34, y + 34], fill=dot)
        draw.text((MARGIN + 44, y + 12), str(s.get("name") or "?"),
                  font=_font(27, True), fill=TEXT)
        # 人数徽章
        players = int(s.get("players") or 0)
        cap = int(s.get("maxplayers") or 0)
        badge = f"{players} / {cap}" if cap else str(players)
        if int(s.get("queue") or 0) > 0:
            badge += f"  +{s['queue']} 排队"
        bfont = _font(19, True)
        bw = draw.textbbox((0, 0), badge, font=bfont)[2]
        bx1 = MARGIN + card_w - 18
        bx0 = bx1 - bw - 30
        draw.rounded_rectangle([bx0, y + 14, bx1, y + 48], radius=17, fill=BADGE_BG)
        draw.text((bx0 + 15, y + 18), badge, font=bfont, fill=BADGE_TEXT)
        # 标签
        tags = []
        if s.get("collisions"):
            tags.append("碰撞")
        if s.get("speedlimiter"):
            tags.append("限速")
        if tags:
            draw.text((MARGIN + 46, y + 50), "   ".join(tags), font=_font(16), fill=TEXT_DIM)
        # 趋势
        _draw_sparkline(img, draw, (MARGIN + 22, y + 82, MARGIN + card_w - 22, y + CARD_H - 26),
                        list(s.get("history") or []))

    draw.text((MARGIN + 12, height - 26), "数据 EvmAPI · 5 分钟采样 · 最近 24 小时",
              font=_font(14), fill=TEXT_FAINT)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.suffix.lower() in (".jpg", ".jpeg"):
        img.convert("RGB").save(out_path, "JPEG", quality=90, optimize=True)
    else:
        img.convert("RGB").save(out_path)
    return {"path": str(out_path), "width": W, "height": height}


# ---------------------------------------------------------------- 玩家信息卡片

def _truncate(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> str:
    s = text
    while s and draw.textlength(s, font=font) > max_w:
        s = s[:-1]
    if s != text:
        s = s[:-1] + "…"
    return s


def _circle_avatar(size: int, avatar: Image.Image | None, initial: str) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([0, 0, size - 1, size - 1], fill=(255, 255, 255, 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
    if avatar is not None:
        w, h = avatar.size
        side = min(w, h)
        sq = avatar.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
        img.paste(sq.resize((size, size), Image.LANCZOS), (0, 0), mask)
    else:
        d.ellipse([0, 0, size - 1, size - 1], fill=(58, 54, 66, 255))
        ib = d.textbbox((0, 0), initial, font=_font(34, bold=True))
        d.text(((size - (ib[2] - ib[0])) / 2, (size - (ib[3] - ib[1])) / 2 - 6),
               initial, font=_font(34, bold=True), fill=(250, 246, 252, 255))
    d.ellipse([0, 0, size - 1, size - 1], outline=(238, 232, 245, 255), width=2)
    return img


def render_player_card(
    rows: list[tuple[str, str]],
    out_path: Path,
    name: str,
    tmp_id: str,
    online: bool | None = None,
    status_text: str = "",
    avatar: Image.Image | None = None,
    footer: str = "数据来源 TruckersMP 官方 API · EvmAPI",
) -> dict:
    """玩家资料卡片（深色），rows 为 (标签, 值) 列表。"""
    margin = 18
    row_h = 38
    header_h = 116
    body_top = header_h + 10
    height = body_top + row_h * len(rows) + 64
    img = Image.new("RGBA", (W, height), (18, 15, 20, 255))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([margin, margin, W - margin, margin + header_h - 14],
                           radius=12, fill=(30, 26, 34, 255))
    draw.line([margin, margin + header_h - 14, W - margin, margin + header_h - 14],
              fill=(46, 40, 52, 255), width=1)
    avatar_img = _circle_avatar(64, avatar, (name.strip()[:1] or "?").upper())
    img.paste(avatar_img, (margin + 16, margin + 10), avatar_img)
    tx = margin + 16 + 64 + 16
    draw.text((tx, margin + 10), _truncate(draw, name, _font(30, bold=True), W - margin - 160 - tx),
              font=_font(30, bold=True), fill=TEXT)
    info = f"TMP ID: {tmp_id}"
    if status_text:
        info += f" · {status_text}"
    draw.text((tx, margin + 50), _truncate(draw, info, _font(15), W - margin - 130 - tx),
              font=_font(15), fill=TEXT_DIM)
    # 在线状态徽标
    if online is not None:
        label = "在线" if online else "离线"
        color = ONLINE_DOT if online else OFFLINE_DOT
        fb = draw.textbbox((0, 0), label, font=_font(14))
        pw = fb[2] - fb[0] + 34
        bx = W - margin - 18 - pw
        by = margin + 12
        draw.rounded_rectangle([bx, by, bx + pw, by + 26], radius=13, fill=(42, 36, 46, 255))
        draw.ellipse([bx + 10, by + 9, bx + 18, by + 17], fill=color)
        draw.text((bx + 22, by + 5), label, font=_font(14), fill=TEXT)

    y = body_top
    for label, value in rows:
        draw.text((margin + 14, y + 8), label, font=_font(16), fill=TEXT_DIM)
        draw.text((margin + 168, y + 6),
                  _truncate(draw, value or "-", _font(18), W - margin * 2 - 168),
                  font=_font(18), fill=TEXT)
        draw.line([margin + 14, y + row_h, W - margin - 14, y + row_h],
                  fill=(40, 35, 45, 255), width=1)
        y += row_h

    fb = draw.textbbox((0, 0), footer, font=_font(12))
    draw.text((W - margin - (fb[2] - fb[0]), height - 26), footer,
              font=_font(12), fill=TEXT_FAINT)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=90, optimize=True)
    return {"path": str(out_path), "width": W, "height": height}

def render_menu(rows: list[tuple[str, str]],
                out_path: Path,
                title: str = "欧卡查询机器人 · 菜单",
                subtitle: str = "白名单群直接发命令，无需触发词或 @",
                footer: str = "图例：定位=位置图 · 查询=资料卡 · 服务器/路况=实时数据") -> dict:
    """命令菜单图（深色），rows 为 (命令, 说明) 列表。"""
    margin = 18
    header_h = 104
    row_h = 40
    body_top = header_h + 12
    height = body_top + row_h * len(rows) + 64
    img = Image.new("RGBA", (W, height), (18, 15, 20, 255))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([margin, margin, W - margin, margin + header_h - 14],
                           radius=12, fill=(30, 26, 34, 255))
    draw.text((margin + 20, margin + 16), title, font=_font(32, bold=True), fill=TEXT)
    draw.text((margin + 22, margin + 62), subtitle, font=_font(15), fill=TEXT_DIM)

    y = body_top
    for cmd, desc in rows:
        draw.rounded_rectangle([margin + 4, y + 3, W - margin - 4, y + row_h - 6],
                               radius=7, fill=(26, 22, 30, 255))
        draw.text((margin + 16, y + 9), cmd, font=_font(18, bold=True), fill=(160, 200, 255, 255))
        draw.text((margin + 210, y + 11),
                  _truncate(draw, desc, _font(15), W - margin * 2 - 220),
                  font=_font(15), fill=TEXT)
        y += row_h

    fb = draw.textbbox((0, 0), footer, font=_font(12))
    draw.text((W - margin - (fb[2] - fb[0]), height - 26), footer,
              font=_font(12), fill=TEXT_FAINT)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=90, optimize=True)
    return {"path": str(out_path), "width": W, "height": height}

