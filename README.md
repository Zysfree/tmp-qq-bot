# 欧卡查询 QQ 机器人（TruckersMP）

在 QQ 群里查询 **TruckersMP** 玩家、服务器状态与玩家热度的机器人。
本仓库提供两个可直接使用的版本：

| 版本 | 目录 | 运行环境 | 协议端 | 说明 |
|---|---|---|---|---|
| **Windows 版** | [`Windows版/`](Windows版/) | Windows 10/11 + Python 3.10+ | SnowLuma | 字体使用系统自带的微软雅黑；手动启动 `python bot.py` |
| **Linux 版** | [`Linux版/`](Linux版/) | Debian / Ubuntu + Python 3.10+ | SnowLuma / NapCat / Lagrange | 字体走 Noto / 文泉驿；附 `deploy/install.sh` 一键装成 systemd 服务 |

两版功能相同，差异只有：Linux 版把共享地图常量（瓦片地址、坐标换算、`walk()`）抽到
`map_config.py`（Windows 版仍内联在 `heatmap.py` / `bake_map.py` 里）、字体候选里多了
Noto CJK / 文泉驿路径、附带了 `deploy/`（一键安装 + systemd 单元）和
`HANDOVER_LINUX.md`（服务器部署详解）。

## 功能

| 命令 | 作用 |
|---|---|
| `菜单` | 功能菜单图 |
| `定位 [TMP ID]` | 3 km 范围位置特写图（车辆标记 + 城市名 + 头像栏）；省略 ID 用自己绑定的 |
| `查询 [TMP ID]` | 玩家资料卡：在线状态、里程、VTC、封禁、成就（未公开字段自动跳过） |
| `绑定 [TMP ID]` / `解绑` | 把群成员和 TruckersMP 账号绑定 |
| `服务器` | 服务器状态 + 24 小时在线人数趋势图 |
| `路况 s1` / `s2` / `p` / `a` | 对应服务器玩家热度图（sim1 / sim2 / promods / arcade） |

命令只在 `group_whitelist` 白名单群里、以裸命令触发，无需 @ 或前缀。

## 仓库结构

```
tmp-qq-bot/
├── README.md
├── LICENSE
├── .gitignore / .gitattributes
├── .github/workflows/ci.yml   # Linux 版跑离线测试；Windows 版跑编译检查 + 离线测试
├── Windows版/                 # 可直接运行的 Windows 版（见其中的 README）
└── Linux版/                   # 可直接运行的 Linux 版（含 deploy/ 与 HANDOVER_LINUX.md）
```

`config.json`（含真实群号 / token）和运行时图片不入库，首次使用请从 `config.example.json` 复制；
`data/` 目录只带运行必需的数据文件，地图瓦片、POI 图标等缓存会在运行时自动下载。

## 快速开始

### Windows 版

```powershell
git clone https://github.com/Zysfree/tmp-qq-bot.git
cd tmp-qq-bot\Windows版
py -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy config.example.json config.json
# 编辑 config.json：填 group_whitelist（你的群号）、access_token（与 SnowLuma 一致）
python bot.py
```

协议端用 [SnowLuma](https://github.com/SnowLuma/SnowLuma)，开 OneBot v11 正向 WebSocket（默认 3001）。
详见 [`Windows版/README.md`](Windows版/README.md)。

### Linux 版

```bash
git clone https://github.com/Zysfree/tmp-qq-bot.git
sudo mv tmp-qq-bot/Linux版 /opt/tmp-bot && cd /opt/tmp-bot
sudo bash deploy/install.sh          # 依赖 + venv + config.json + systemd + 字体自检
sudo systemctl status tmp-bot
```

之后编辑 `/opt/tmp-bot/config.json` 填群号和 token。详见
[`Linux版/HANDOVER_LINUX.md`](Linux版/HANDOVER_LINUX.md)。

## 数据来源

- 玩家 / 服务器：TruckersMP 官方 API（`api.truckersmp.com/v2`）
- 实时玩家位置、玩家热度：EVM / EDA 地图数据（Trucky API 兜底）
- 地图瓦片、POI 图标、城市坐标：社区公开接口，版权归 TruckersMP 及各原作者

## 免责声明

本项目是个人学习作品，**非 TruckersMP 官方产品**，与 TruckersMP、SnowLuma 均无隶属关系。
查询数据来自 TruckersMP 官方 API 与社区公开接口，地图瓦片、城市坐标、POI 图标的版权归
TruckersMP 及各原作者所有，仅供学习交流，**请勿商用**。使用本项目产生的任何后果由使用者自行承担。

## 许可

[MIT](LICENSE)
