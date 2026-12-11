# -*- coding: utf-8 -*-
"""地图共享配置与工具：heatmap.py（运行时渲染）与 bake_map.py（离线烘焙）共用。

瓦片网格：gx = {xMin + 9k}, gy = {yMin + 9k}；瓦片世界坐标中心 = 1000*g + offset + 4000。
"""

from __future__ import annotations

# 官方地图瓦片（level3 = 路网）
TILE = {
    "ets": {"url": "https://map-cdn.krashnz.com/ets2map/ets2/v1.62",
            "offx": -22, "offy": -22, "gx0": -100, "gy0": -124},
    "promods": {"url": "https://map-cdn.krashnz.com/ets2map/promods/v2.80",
                "offx": -145, "offy": -18, "gx0": -144, "gy0": -166},
}

LEVEL = 3
UNIT = 9000.0
BG = (8, 8, 10)
ROAD_YELLOW = (255, 198, 56)


def walk(nodes):
    """深度遍历 locations 树：逐层产出节点（含 pois 子节点）。"""
    for node in nodes:
        yield node
        pois = node.get("pois")
        if isinstance(pois, list):
            yield from walk(pois)
