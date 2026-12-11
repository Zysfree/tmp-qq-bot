# -*- coding: utf-8 -*-
"""格式检查：里程为 0 时不显示里程行；正常玩家显示全部字段。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bot import fmt_player, _fmt_km


def main() -> int:
    assert _fmt_km(0) is None
    assert _fmt_km(None) is None
    assert _fmt_km(1234) == "1,234 km"

    zero = fmt_player(
        {"id": 1, "name": "RootKiller"},
        {"mileage": 0, "todayMileage": 0, "mileageEts2": 0, "mileageAts": 0},
    )
    assert "里程" not in zero, zero

    full = fmt_player(
        {"id": 159501, "name": "Player", "vtc": {"inVTC": True, "name": "VTC"}},
        {
            "mileage": 730412871,
            "mileageEts2": 699880751,
            "mileageAts": 30532120,
            "todayMileage": 2683978,
            "lastOnlineTime": "2026-12-08 18:34:00",
            "vtcJoinTime": "2025-09-20 05:34:00",
            "vtcHistory": [{"vtcName": "Viva Trucking", "joinTime": "2021-01-01"}],
        },
    )
    for kw in ("总里程", "今日里程", "最后在线", "加入时间", "VTC 历史 1"):
        assert kw in full, (kw, full)
    print("格式检查通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
