# 欧卡查询 QQ 机器人（SnowLuma / OneBot v11）

在 QQ 群里查询 **TruckersMP** 玩家、服务器状态与玩家热度的机器人。

> **免责声明**
> 本项目是个人学习作品，**非 TruckersMP 官方产品**，与 TruckersMP、SnowLuma 均无隶属关系。
> 查询数据来自 TruckersMP 官方 API 与社区公开接口（EDA / Trucky），地图瓦片、城市坐标、POI 图标的版权归
> TruckersMP 及各原作者所有，仅供学习交流，**请勿商用**。
> 使用本项目产生的任何后果（账号风险、协议端封禁、数据准确性）由使用者自行承担。
协议端用 [SnowLuma](https://github.com/SnowLuma/SnowLuma)（OneBot v11，默认 WS 端口 3001），
本程序是纯 Python 单进程：连上协议端的 WebSocket → 收消息事件 → 调 TruckersMP 官方 API → 发回复。

数据来源：

- 玩家 / 车队 / 服务器：`https://api.truckersmp.com/v2`（官方，无需 key，有频率限制）；
- 里程 / 今日里程 / 最后在线 / VTC 加入时间与历史：`https://evmapi.114512.xyz/player/info`（EVM 详情，不公开的字段自动跳过）；
- 在线状态 / 所在服务器 / 地图位置：社区实时地图 `evmapi.114512.xyz`（主源）+ `api.truckyapp.com`（兜底）；
- 地图图片（定位特写图 / 路况热度图）：玩家实时坐标来自 `evmapi.114512.xyz/map/playerList`，
  地图来自 TruckersMP 官方瓦片 `map-cdn.krashnz.com`（定位图按需拉取；热度图底图由 `bake_map.py` 预生成）；
- 服务器状态 / 在线人数趋势：`evmapi.114512.xyz/server/list`（含 24 小时、5 分钟采样的人数历史）；
- 官方接口被 Cloudflare 拦截或临时故障时，自动改用 `evmapi.114512.xyz` 的玩家信息 / 服务器列表兜底。

## 目录结构

```
机器人制作/
├── bot.py              # 主程序：WS 收发、命令解析、回复
├── tmp_api.py          # TruckersMP 官方 API 客户端
├── online_api.py       # 在线状态、地图定位、玩家坐标、城市反查、备用数据源
├── heatmap.py          # 地图图片渲染：路况玩家热度图 + 定位位置特写图（Pillow）
├── dashboard.py        # 服务器状态 + 在线人数趋势图渲染（Pillow）
├── bake_map.py         # 生成路况底图（从官方地图瓦片烘焙，联网时手动跑一次即可）
├── map_config.py       # 地图公共常量（TILE / LEVEL / UNIT / ROAD_YELLOW / walk），heatmap 与 bake_map 共用
├── config.example.json # 配置模板（复制成 config.json 再填群号 / token）
├── config.json         # 本地配置：含真实群号 / token，**已被 .gitignore 忽略**
├── requirements.txt
├── README.md
├── HANDOVER_LINUX.md   # 交接文档：Linux 部署（字体 / systemd / 协议端）
├── deploy/
│   ├── install.sh              # Linux 一键安装（venv + 依赖 + systemd 服务）
│   ├── tmp-bot.service         # 机器人常驻 unit 模板
│   ├── snowluma_restart.sh     # SnowLuma 重启脚本（只结束目标目录的 SnowLuma，确认退出后再启动）
│   ├── snowluma-restart.service / snowluma-restart.timer  # 每日定时重启 unit 模板（默认 02:00）
│   └── install_snowluma_timer.sh / uninstall_snowluma_timer.sh  # 定时器安装 / 卸载；说明见第 8 节
├── tests/
│   ├── smoke_test.py       # 本地冒烟测试（假协议端）
│   ├── check_format.py     # 输出格式检查（离线）
│   ├── check_online_image.py # 「定位/查询」离线测试（定位只发位置图、查询只发资料卡、都不 @ 人）
│   ├── check_server_image.py # 「服务器」「菜单」离线测试（只发图）
│   ├── check_heat.py       # 热度图渲染测试（真实拉玩家数据出图）
│   ├── check_traffic_bot.py # 「路况s*」命令离线测试（假协议端 + 假玩家）
│   └── test_snowluma_restart.sh # SnowLuma 重启脚本离线回归测试（Linux，bash；沙箱假进程，不碰真实服务）
└── data/
    ├── cities_eu.json  # 进仓库：ETS2 城市坐标（定位反查最近城市 / 地图标点）
    ├── cities_ats.json # 进仓库：ATS 城市坐标
    ├── locations_ets2.json / locations_promods.json   # 进仓库：地图城市 / POI 坐标（底图校准、定位）
    ├── map_bg_ets.jpg / map_bg_promods.jpg            # 进仓库：路况底图（bake_map.py 生成后随仓库分发）
    ├── map_meta_*.json / map_calib_*.json             # 进仓库：底图裁剪范围与城市对校准
    ├── bindings.json   # 运行时生成：QQ 与 TMP ID 的绑定（不入库）
    ├── map_icons/      # 官方 POI 图标缓存（道路编号/货场/特殊地点，运行时下载，不入库）
    ├── avatars/        # 玩家头像缓存（定位图底部信息栏用，不入库）
    ├── map_tiles/      # 地图瓦片缓存（可删，删了自动重新下载，不入库）
    ├── heat_*.jpg      # 运行时生成：各服务器热度图（不入库）
    ├── server_dashboard.jpg # 运行时生成：服务器状态/趋势图（不入库）
    └── loc_*.jpg       # 运行时生成：定位位置特写图（不入库）
```

> 仓库只带 10 个必需数据文件（`data/` 其余内容都被 `.gitignore` 忽略），`config.json`、`data/bindings.json`、
> 日志与所有运行时图片都不入库。

## 1. SnowLuma 侧要确认的

1. 开启 **OneBot v11 的 WebSocket 服务**（正向 WS，程序主动连它），默认地址 `ws://127.0.0.1:3001`。
2. 如果设置了 `access_token`，把同样的值填进 `config.json` 的 `access_token`。
3. 消息格式保持默认（数组）。程序同时兼容 CQ 字符串格式，不用改。

> SnowLuma 的 HTTP 端口默认 3000、WS 默认 3001（与 NapCat 一致）。端口改过就同步改 `ws_url`。
> 如果 SnowLuma 不在本机，把 `ws_url` 改成 `ws://它的 IP:3001`，并确认 SnowLuma 允许远程连接。
> 本程序只支持「正向连接」。如果你的 SnowLuma 只开了反向 WS（由它连你），告诉我，我再加监听模式。

## 2. 本机运行

首次使用：先把配置模板复制成本地配置，再填你自己的值（`config.json` 含真实群号 / token，不会进仓库）。

```powershell
git clone https://github.com/<你的用户名>/<仓库名>.git
cd <仓库名>
Copy-Item config.example.json config.json     # Linux / macOS 用 cp config.example.json config.json
# 然后编辑 config.json：填 group_whitelist（你的群号）和 access_token（协议端令牌）
```

依赖装好、配置填好后启动：

```powershell
pip install -r requirements.txt
python bake_map.py      # 可选：底图已随仓库提供，只有想重新烘焙时才跑（联网下载官方地图瓦片，约 1~2 分钟）
python bot.py --check   # 检查配置、备用数据源、城市坐标与路况底图，并测接口连通性
python bot.py           # 启动
```

> `group_whitelist` 为空时**所有群都不回复**，这是故意的安全默认值；填错群号会「发了没反应」。

启动成功后日志类似：

```
INFO  | 欧卡查询机器人已启动（游戏=ETS2，私聊=关闭）
INFO  | 已连接协议端：ws://127.0.0.1:3001
INFO  | 当前登录 QQ：机器人昵称（123456）
```

没有 Python 包的话先装：`python -m pip install -r requirements.txt`
（依赖：`websockets`、`httpx`、`Pillow`）。

## 3. 群里的命令

白名单群里**直接发命令，不用触发词**。命令只保留下面这几个：

| 命令 | 说明 |
|---|---|
| `绑定 <TMP ID>` | 绑定你的 TMP ID（个人主页 `truckersmp.com/user/12345` 里的 12345） |
| `定位 [TMP ID]` | **只发一张 3 km 视野的位置特写图**（玩家在线时；黑底黄路、白框、深色车辆标记按朝向标出，底部头像/昵称/TMP ID）；离线时回一句提示；省略 ID 时查自己绑定的账号 |
| `查询 [TMP ID]` | **只发一张玩家资料卡**（深色卡片：在线状态/SteamID/注册日期/身份/赞助/总里程/今日里程/最后在线/VTC 与角色、加入时间、历史/封禁/成就；不含里程明细）；省略 ID 时查自己绑定的账号 |
| `服务器` | **只发一张状态/在线人数趋势图**（每服务器一张卡片：人数/容量、碰撞/限速标记、24 小时人数曲线）；EVM 不可用时才退回文字列表 |
| `路况s1` / `路况s2` / `路况p` / `路况a` | 分别查询 EU SIM 1 / EU SIM 2 / ProMods / Arcade 的玩家热度图（红点=玩家实时位置，只发图、不配文字） |
| `解绑` | 解除绑定 |
| `菜单` | **只发一张命令菜单图**（命令 + 说明） |

**只有上面的命令词能触发**（不再支持别名：`位置`/`在哪`/`查`/`help`/`路况1`/`bind` 等都不会响应，发出去机器人保持静默）。
已删除总「路况」命令。

> 所有回复**都不 @ 任何人**（图片直接发在群里），也不再附带长段文字。

输出示例（`定位 159501`）——只发 **1 张位置特写图**：

- 图和下方「位置特写图」说明一致：3 km 视野、黑底黄路白框、深色车辆标记（箭头吸附道路走向）、
  道路编号/货场等 POI、附近城市名、底部头像 + 昵称 + TMP ID。

输出示例（`查询 159501`）——**1 张玩家资料卡**（未公开字段自动省略）：

```
在线状态      离线
SteamID64     …
注册日期      …
身份          …
总里程        733,643,574 km
今日里程      1,436,761 km
最后在线      …
VTC           FIC - FR | Industries Corporation（ID …，成员号 …）
VTC 角色      FIC｜Chauffeur(s)
VTC 加入时间 2025-09-20 05:34
VTC 历史 1    Viva Trucking（加入 … ~ 离开 …）
封禁          历史 1 次，当前正常
成就 / 奖项   13 项 / 0 项
```

`路况s1/s2/p/a` 各返回 **1 张热度图** + 文案（在线人数、Top 热点城市）：

| 命令 | 说明 |
|---|---|
| `路况s1` | EU SIM 1（EU Simulation 1） |
| `路况s2` | EU SIM 2 |
| `路况p` | ProMods（EU ProMods，完整 ProMods 路网） |
| `路况a` | Arcade |

底图是 TruckersMP 官方地图（黑色背景 + 黄色路网 + 城市名），**每个红点 = 一名在线玩家的实时位置**，
红色光晕叠加成热点密度；文字部分给出服务器在线人数与 Top 热点城市。

`服务器` **只发一张状态趋势图**：深色卡片按服务器排列，显示在线/容量、碰撞/限速、排队数，
以及最近 24 小时（5 分钟采样）的在线人数曲线，一眼看出当天高峰（不再附带文字列表）。

`菜单` **只发一张菜单图**：深色卡片列出所有命令与说明，方便群成员查看。

`定位` 的位置特写图以玩家为中心取 **3 km × 3 km** 视野（1000×1000 像素），
地图为 **黑色背景 + 黄色路网 + 白色外框边界线**；玩家位置是 TMP 官网地图同款的深色车辆标记
（蓝色车头箭头指向行驶方向），附近城市自动标注、底部带比例尺。
同时会叠加官方地图的 **POI 图标**：道路编号（如 E451/A5）、货场与公司标识、停车/加油站/边界等特殊地点
（图标按需从官方 CDN（`mapicons/ets2|promods/*.png`）下载并缓存到 `data/map_icons/`）。
车辆标记的朝向会**自动吸附到道路走向**：数据源（EVM/EDA）给的 heading 只用于判断车头正反，
实际角度用渲染后地图里玩家周围的黄色路面 PCA 校正，避免箭头与道路垂直或斜穿（立交/匝道处可能取到匝道方向）。
图片底部的信息栏会显示 **玩家头像（圆形）+ 昵称 + TMP ID**，右侧是视野大小与「TruckersMP 官方地图」来源标注
（头像从官方 CDN 下载并缓存在 `data/avatars/`；没有自定义头像时用昵称首字母圆标）。

底图由 `bake_map.py` 预先生成（联网时跑一次即可，结果缓存在 `data/`；服务器换版本后可重跑更新）：

```powershell
python bake_map.py          # 重新生成 ETS2 + ProMods 底图
python bake_map.py ets      # 只生成 ETS2
python bake_map.py promods  # 只生成 ProMods
```

> 首次运行 `bake_map.py` 需要下载几百张官方地图瓦片（约 1~2 分钟，带缓存）；之后渲染一张图约 1~2 秒。
> `定位` 的位置特写图会按需从官方地图 CDN 拉取当前区域的瓦片（缓存在 `data/map_tiles/`，同一区域第二次更快）。

触发方式：

- **白名单群内直接发命令**（`欧卡 定位 1` 这种带前缀的写法也照样能识别）；
- @机器人 后跟命令；
- **私聊默认不回复**（`private_chat: true` 才开启）。

注意：

- **只有 `group_whitelist` 里的群会响应**，不在白名单的群完全不回复（@ 也不回）；
- 白名单群里发不认识的内容（闲聊、图片、表情）**静默不回复**，不会刷屏；
- 玩家字段里缺失 / 未公开的信息（如里程为 0、隐藏赞助、隐藏封禁、未加入 VTC）会自动跳过，不会显示空行。

## 4. 配置项（config.json）

| 字段 | 默认 | 说明 |
|---|---|---|
| `ws_url` | `ws://127.0.0.1:3001` | SnowLuma 的 OneBot v11 正向 WS 地址 |
| `access_token` | 空 | 与 SnowLuma 里配置的令牌一致 |
| `prefixes` | `["欧卡", "/欧卡"]` | 可选前缀（群内已不强制要求） |
| `group_whitelist` | `[]` | 群聊白名单，填群号（字符串或数字都行）。**为空时所有群都不回复** |
| `private_chat` | `false` | 是否回复私聊消息（默认关闭，完全不回） |
| `game` | `ETS2` | `ETS2` / `ATS` / `both` |
| `send_avatar` | `false` | 是否额外附玩家头像图片（现在定位图/资料卡自带头像，一般不需要） |
| `cooldown_seconds` | `3` | 同一用户查询冷却（秒），0 关闭 |
| `cache_seconds` | `60` | API 结果缓存（秒），防止频繁请求 |
| `request_timeout` | `15` | TruckersMP API 超时（秒） |
| `max_servers` | `0` | 服务器列表最多显示几条，0 = 全部 |

## 5. 测试

```powershell
python tests/check_format.py      # 离线：输出格式 / 未公开字段跳过
python tests/check_online_image.py # 离线：定位只发位置图、查询只发资料卡、都不 @ 人
python tests/check_server_image.py # 离线：「服务器」「菜单」只发一张图
python tests/check_traffic_bot.py # 离线：「路况s1/s2/p/a」各 1 张图 + 文案（假协议端、假玩家数据）
python tests/check_heat.py        # 联网：真实拉 4 个服务器玩家数据并出热度图
python tests/smoke_test.py        # 端到端：假协议端 + 真实 API
```

`smoke_test.py` 会起一个假协议端，模拟「白名单群内裸命令」「私聊命令」「查询命令」「服务器命令」「非白名单群」等情况，
验证白名单、私聊静默、在线定位、服务器列表、收发和格式化是否正常（需要能访问社区实时地图与 TruckersMP API）。

Linux 上还可以跑 SnowLuma 重启脚本的离线回归测试（不需要 python/node，约 30–45 秒）：

```bash
bash tests/test_snowluma_restart.sh
```

## 6. 常见问题

- **连不上 / 一直重连**：`ws_url` 端口不对，或 SnowLuma 的 WS 服务没开，或令牌不匹配（日志里会有 401）。
- **群里发了没反应**：检查 `config.json` 的 `group_whitelist` 里有没有这个群号（为空 = 所有群都不回）。
- **查不到玩家**：确认是 TMP ID（个人主页 `truckersmp.com/user/12345` 里的 12345），不是 QQ 号。
- **报「请求过于频繁」**：TruckersMP 限流，等几十秒；程序自带 60 秒缓存和 3 秒冷却。
- **私聊没反应**：这是正常的，私聊默认不回复；要开启把 `private_chat` 改成 `true`。
- **在线状态显示「离线」**：实时地图每 1 分钟左右更新一次；刚上线或换服务器可能有延迟，等一会儿再查。
- **在线状态显示「暂时无法查询」**：实时地图 / TruckyApp 都连不上，过一会儿再试。
- **定位没有城市名**：`data/cities_eu.json` 缺失，重新从项目目录拷回即可（只有坐标也能定位）。
- **定位没有位置图**：定位只在玩家在线时出图；离线会回一句提示（可发「查询」看资料卡）。在线时若官方地图 CDN 拉不到瓦片，同样会提示稍后再试。
- **位置图第一次较慢**：附近区域的道路编号/货场/特殊地点图标需要从官方 CDN 下载并缓存到 `data/map_icons/`，
  同一区域第二次就很快（图标缓存后不再联网）。
- **位置图里没有车辆标记**：标记是 `heatmap.py` 里代码绘制的（深色车身 + 蓝色车头），不依赖图标文件；
  若整张图没有，检查 `heatmap.py` 是否是最新版本。
- **服务器只发趋势图，曲线为空时怎么办**：趋势来自 `evmapi.114512.xyz/server/list`；该接口不可用时退回文字列表（画不了曲线），稍后再试。
- **路况图 / 位置图生成失败 / 提示安装 Pillow**：执行 `python -m pip install Pillow`；生成的图在 `data/heat_<服务器>.jpg`、`data/loc_<TMP ID>.jpg`、`data/server_dashboard.jpg`。
- **路况提示「底图缺失」**：先联网跑一次 `python bake_map.py`（或从别的机器拷 `data/map_bg_*.jpg` 和 `map_meta_*.json`）。
- **路况只有文字没有图**：实时地图接口临时不可用（被限流或维护），稍后再试。
- **SnowLuma 报 `SQLITE_BUSY: database is locked`**：这是 SnowLuma 自己的 SQLite（消息缓存/事件库）被并发写抢占，不是本机器人写坏数据。处理：①确认只有一个 `bot.py` 在跑（多开会让消息写入翻倍）；②重启一次 SnowLuma；③SnowLuma 数据目录不要放在同步盘/被杀毒软件实时扫描；④本机器人已把发送改为**串行 + 0.35 秒最小间隔 + SQLITE_BUSY 自动退避重试（0.4→0.8→1.6→3 秒，最多 4 次）**，大幅降低短时间连发图片时的撞锁概率；若仍频繁，可在 SnowLuma 配置里把 SQLite 的 `busy_timeout` 调大（如 5000ms）。
- **改动代码后必须重启**：修改 `bot.py` / `heatmap.py` 等文件后，一定要重启本机器人**和**协议端 SnowLuma（SnowQuiet）；否则 SnowLuma 里缓存的旧代码行号、SQLite 锁状态与新代码对不上，容易出现「日志行号错位」「SQLITE_BUSY 一直不恢复」等假故障。改完先 `python bot.py --check`，再重启服务验证。
- **SnowLuma 跑久了出现 receive 路径过期 / 上报失效 / 内存上涨**：可以每天凌晨自动重启一次 SnowLuma（机器人不用重启，WS 会自动重连）。Linux 版已带 `deploy/snowluma_restart.sh` + systemd timer：先 `sudo bash deploy/snowluma_restart.sh --install-dir /opt/SnowLuma --dry-run` 确认只认到目标进程，再 `sudo bash deploy/install_snowluma_timer.sh --install-dir /opt/SnowLuma --at 02:00` 安装每天 02:00 的定时重启。SnowLuma 本身由 systemd 管理时改用 `--service-unit snowluma.service`（让 systemd 去 restart）。详见下文第 8 节。
- **头像不显示（显示首字母圆圈）**：有头像的玩家会优先下载原图（失败退小图、再退图片代理 wsrv.nl）；自定义头像失败会在日志里打「头像下载失败」，官方默认灰头像（defaultavatar.png）则按设计用首字母圆标。若经常失败，检查本机到 `static.truckersmp.com` 的网络（该 CDN 在部分网络下不稳定）。

## 7. 后台常驻（可选）

Windows：用计划任务或 [NSSM](https://nssm.cc/) 把 `python bot.py` 包成服务；
工作目录设为项目根目录即可。不想装服务就开个窗口跑着。

Linux（systemd）部署见 [HANDOVER_LINUX.md](HANDOVER_LINUX.md)；下面的第 8 节是 Linux 上可选的 SnowLuma 每日定时重启。

## 8. SnowLuma 每日定时重启（可选，Linux）

SnowLuma 连续运行多天后，偶尔会出现 QQ 侧「receive 路径过期」、上报失效、内存上涨之类的问题。
最省事的处理就是**每天凌晨 2 点把它重启一次**；本机器人（`tmp-bot.service`）不用动，WS 断线后会自动重连。

`deploy/` 里的 `snowluma_restart.sh` 就是做这件事的（等价于 Windows 版的 `snowluma_restart.ps1`），
配合 systemd timer 每天自动执行。**不依赖 PowerShell / .bat / python**，只需要 bash 与 Linux 基础命令（coreutils、util-linux 的 `setsid`）。

> 与 Windows 版一致的边界：只结束「目标安装目录里的 SnowLuma 进程」，绝不按 `snowluma`、`node`、`index.mjs`
> 字样宽匹配（`pkill node` 那种），不会误杀其它 node 服务、机器人或编辑器。

---

### 8.1 `deploy/` 下新增的文件

| 文件 | 作用 |
|---|---|
| `snowluma_restart.sh` | 核心脚本（bash，需 root 才能结束别人的 SnowLuma 进程）。手动执行、timer 执行都是它 |
| `snowluma-restart.service` | systemd 一次性服务模板（`Type=oneshot`），调用上面的脚本 |
| `snowluma-restart.timer` | systemd 定时器模板：每天 `02:00`（主机本地时区）触发 |
| `install_snowluma_timer.sh` | 安装脚本：检查 → 填路径/时间 → 写两个 unit 到 `/etc/systemd/system/` → enable + 立即生效 |
| `uninstall_snowluma_timer.sh` | 卸载脚本：停掉并删除 timer/service，不删 SnowLuma 本体和日志 |
| `tests/test_snowluma_restart.sh` | 离线回归测试（不碰真实 SnowLuma，用沙箱假进程验证行为与安全边界） |

原有的 `tmp-bot.service`、`install.sh` 没有改动；不会自动给你装定时重启，需要时按 8.3 节执行一次安装命令。

运行产生的两个文件（都在 `deploy/` 下，首次成功后生成，**不要拷到别的机器**）：

- `snowluma_path.txt`：记录上次成功重启用的 SnowLuma 安装目录（第一行）。以后可以不传 `--install-dir`；
- `snowluma_restart.log`：每次运行的追加日志（成功 / dry-run / 失败都会写）。

---

### 8.2 它做了什么（行为说明）

一次真实运行 `snowluma_restart.sh` 的流程：

1. **确定 SnowLuma 安装目录**，依次尝试：
   - 命令行 `--install-dir DIR`；
   - `--config-file`（默认 `deploy/snowluma_path.txt`）第一行（自动去掉 Windows 回车 / 引号 / 两端空格）；
   - 从运行中的 node 进程推断（命令行里带绝对路径 `index.mjs` 的）；
   - 都不行 → 报错退出，**退出码 2**。
   - 目录必须存在且含 `index.mjs`（防止指到 SnowLuma 的上级目录）。
2. **扫描属于该目录的进程**（只匹配下列三种，子进程会一并列出）：
   - 可执行文件恰为 `<安装目录>/node` 的 node 进程（自带的 Node 运行时）；
   - 可执行文件恰为 `<安装目录>/SnowLuma`（或 `SnowLuma.exe`）；
   - 其它路径的 `node`，且命令行里出现「**绝对路径** = `<安装目录>/index.mjs`」。
   - 同时会尽量记下原始启动命令：有父进程是 node 时优先把父进程当作入口命令；命令行是 `sh ...`、`launcher.sh` 的走 launcher 方式。
3. **dry-run**（`--dry-run` / `--dryrun`）：只把「将结束哪些 PID、将以什么命令启动、工作目录」写进日志并打印，**不结束、不启动任何进程、不写配置**，退出码 0。
4. **结束旧进程**：先发 `SIGTERM`，最多等 **8 秒**；还活着就发 `SIGKILL` 强制结束；再确认确实没了。
   - 旧进程在 SIGKILL 后仍不退出 → 记「重启失败：旧进程在 8 秒内未退出（SIGKILL 后仍存在）：…；为避免出现两份 SnowLuma，未启动新进程」，**退出码 1**，绝不启动第二个。
5. **等 2 秒**再确认没有 SnowLuma 残留（并防托管器自动拉起：如果这时发现又有 SnowLuma 进程，说明是 systemd/pm2 之类在托管，脚本不会重复启动，直接失败退出 1，见 8.4 节的托管器模式）。
6. **按顺序尝试启动**，某个方式不可用或抛错就试下一个，直到一个成功：
   1. 重放原来的启动命令（最贴近原来的运行方式）；
   2. `<安装目录>/launcher.sh`（或 `./launcher`）；
   3. 自带的 `<安装目录>/node` 启动 `<安装目录>/index.mjs`；
   4. `<安装目录>/SnowLuma` 可执行文件；
   5. 系统 `node` 启动 `<安装目录>/index.mjs`。
   - 全部失败 → 记「找不到可用的启动方式」，**退出码 3**。
7. **等 `--start-wait-seconds` 秒（默认 8）后重新扫描**：只有出现**不属于旧 PID 集合**的新 SnowLuma 进程才算成功：
   - 成功：日志写「重启成功：当前进程 PID(comm), …」，**退出码 0**；
   - 没等到新进程：日志写「重启失败：等待 N 秒后未检测到新的 SnowLuma 进程，请检查启动方式/运行日志（…stdout）」，**退出码 1**。
   - 成功后若配置文件不存在，会把解析出的安装目录写进 `--config-file` 第一行。
8. 启动后的 stdout/stderr 写到 `snowluma_restart.log.stdout`（同目录），便于排查新进程为什么没起来。

退出码速查：

| 退出码 | 含义 |
|---|---|
| 0 | 重启成功（或 dry-run 正常结束） |
| 1 | 旧进程没退出 / 没检测到新进程 / 检测到托管器自动拉起 |
| 2 | 安装目录无效或参数错误（不会动任何进程） |
| 3 | 没有可用的启动方式（旧进程已结束但新进程起不来） |

**重要提示**：重启会让 SnowLuma 短暂离线（几秒到十几秒），期间机器人发消息可能失败、QQ 侧可能需要重新同步会话。
不要把它当成「消息丢了」——SnowLuma 重启后 WS 会自动重连。请在凌晨没人用的时候跑；白天手动验证一次即可。

---

### 8.3 使用（推荐流程）

以下假设程序装在 `/opt/tmp-bot`、SnowLuma 装在 `/opt/SnowLuma`，按实际路径替换。所有命令需 root（`sudo -i` 或每条加 `sudo`）。

#### 8.3.1 先 dry-run，确认只认到该认的进程

```bash
cd /opt/tmp-bot
sudo bash deploy/snowluma_restart.sh --install-dir /opt/SnowLuma --dry-run
# 或等价的便捷写法（成功后保存目录，下次不用再传）：
sudo bash deploy/snowluma_restart.sh --install-dir /opt/SnowLuma --dry-run
tail -n 5 deploy/snowluma_restart.log
```

看输出里「将结束进程」是否只列出了目标目录的 SnowLuma（自带 node 的主进程、index.mjs 子进程、launcher 等）。

#### 8.3.2 手动真实重启一次（先验证脚本能用）

```bash
sudo bash /opt/tmp-bot/deploy/snowluma_restart.sh --install-dir /opt/SnowLuma
echo "退出码：$?"        # 应为 0
tail -n 10 /opt/tmp-bot/deploy/snowluma_restart.log
```

看到「重启成功：当前进程 …」后，等几秒在群里发个 `菜单`，确认机器人已自动重连、QQ 侧正常。
首次成功后会生成 `/opt/tmp-bot/deploy/snowluma_path.txt`，内容就是 `/opt/SnowLuma`。

> 如果脚本报「重启失败：结束旧进程后检测到已有 SnowLuma 进程在运行…」或等了 8 秒也没等到新进程：
> 说明你的 SnowLuma 是被 systemd（或其它进程管理器）拉起来的，**不要再用默认脚本模式**，改用 8.4 节的 `--service-unit`。

#### 8.3.3 安装每天 02:00 的定时器

```bash
sudo bash /opt/tmp-bot/deploy/install_snowluma_timer.sh --install-dir /opt/SnowLuma
# 想换时间（24 小时制 HH:MM）：
sudo bash /opt/tmp-bot/deploy/install_snowluma_timer.sh --install-dir /opt/SnowLuma --at 04:30
```

安装脚本会：校验路径 → 先用 `--dry-run` 预检一遍 → 生成并安装 `snowluma-restart.service` / `snowluma-restart.timer` 到 `/etc/systemd/system/` →
`systemctl daemon-reload` → `enable` 并重启 timer（改时间立即生效）→ 打印 `systemctl list-timers` 里的下一次触发时间。
**它不会立刻重启 SnowLuma**；要立即验证请 `sudo systemctl start snowluma-restart.service`（或按 8.3.2 手动跑）。

想先看会生成什么而不写入：

```bash
sudo bash /opt/tmp-bot/deploy/install_snowluma_timer.sh --install-dir /opt/SnowLuma --at 02:00 --dry-run
```

#### 8.3.4 验收

```bash
systemctl list-timers --all --no-pager | grep -E 'NEXT|snowluma-restart.timer'   # 看到 NEXT 时间是明天 02:00
systemctl status snowluma-restart.timer --no-pager
sudo systemctl start snowluma-restart.service       # 立即触发一次
systemctl status snowluma-restart.service --no-pager -l
sudo journalctl -u snowluma-restart.service -n 30 --no-pager
tail -n 30 /opt/tmp-bot/deploy/snowluma_restart.log
```

- 想真正等到自动触发：次日 02:00 后看 `snowluma_restart.log` 末尾是否有当天的「重启成功」记录，以及 `systemctl list-timers` 的 `LAST`。
- 改时间：重新跑安装命令即可（`--at HH:MM` 会改写 unit 并重启 timer）。
- 注意：`OnCalendar=*-*-* 02:00:00` 与 `--at` 用的是**主机本地时区**。先 `timedatectl` 确认是 `Asia/Shanghai`；若不是：
  `sudo timedatectl set-timezone Asia/Shanghai && sudo systemctl restart snowluma-restart.timer`（或重跑安装命令）。

#### 8.3.5 卸载

```bash
sudo bash /opt/tmp-bot/deploy/uninstall_snowluma_timer.sh
# 预演（只打印要做什么）：
bash /opt/tmp-bot/deploy/uninstall_snowluma_timer.sh --dry-run
```

会 `disable --now` timer、停止 service、删除 `/etc/systemd/system/snowluma-restart.{service,timer}`、`daemon-reload`；
**不删** SnowLuma、机器人、`snowluma_restart.log`、`snowluma_path.txt`。想恢复就重跑 3.3。

---

### 8.4 托管器模式：SnowLuma 由 systemd 管理时

如果 SnowLuma 本身就是 systemd 服务（常见：`snowluma.service`，开机自启），不要用脚本模式——
脚本单独结束它的进程后，systemd 的 `Restart=` 会立刻再拉一份，脚本检测到「旧进程结束后已有新 SnowLuma」会报错退出（这是有意防双开），
而且 systemd 眼里的状态也会乱。正确做法是**让 systemd 自己 restart**：

```bash
# 1) 先查 SnowLuma 的服务名（大小写/名字因安装方式而异）
systemctl list-units --all --type=service | grep -i snow

# 2) 安装「用 systemd 重启」的版本（不需要 --install-dir；与它互斥）
sudo bash /opt/tmp-bot/deploy/install_snowluma_timer.sh --service-unit snowluma.service --at 02:00
# 预演：
sudo bash /opt/tmp-bot/deploy/install_snowluma_timer.sh --service-unit snowluma.service --at 02:00 --dry-run
```

生成的 `snowluma-restart.service` 是：

```ini
ExecStart=/usr/bin/systemctl restart snowluma.service
ExecStartPost=/usr/bin/systemctl is-active --quiet snowluma.service
```

即每天触发一次 `systemctl restart <你的 SnowLuma 服务>`，再由 `is-active` 检查重启后是否在运行。
（`/usr/bin/systemctl` 路径若不同请自行确认；`systemctl` 一般在 `/usr/bin` 或 `/bin`。）
此时 Timer 仍叫 `snowluma-restart.timer`，查看/卸载命令与 8.3 节相同。

判断走哪种模式：

- `systemctl status snowluma`（或你查到的服务名）显示 **active (running)**，且它是通过 systemd 启动的 → 用 `--service-unit`；
- 或者你是 `cd /opt/SnowLuma && ./node index.mjs` / `./SnowLuma` / `nohup … &` 手动或脚本拉起的 → 用默认脚本模式；
- 不确定时先按 8.3.1 dry-run 看会结束哪些 PID，再按 8.3.2 手动跑一次：如果它报「检测到已有 SnowLuma 进程在运行（可能由 systemd/pm2 等托管器自动拉起）」，就说明该用托管器模式。

> 其它进程管理器（pm2、supervisor、docker 里的 entrypoint 等）同理：**不要用脚本模式**，用它自己的重启/定时能力，或看它是否提供 systemd unit 后用 `--service-unit`。

#### 8.4.1 用「用户级」systemd（`systemctl --user`）？

如果 SnowLuma 是跑在你自己账号下的 user service（`systemctl --user status …`），把两处 systemctl 换成带 `--user` 的即可：

```bash
systemctl --user list-units --all --type=service | grep -i snow
# 生成 service 时把 ExecStart/ExecStartPost 里的 systemctl 改成 systemctl --user：直接改 /etc/systemd/system 下的文件不是好做法，
# 可让安装脚本生成后手工替换，或不用 --service-unit 而改用 user timer（需要 loginctl enable-linger $USER 才能在未登录时跑）：
sudo loginctl enable-linger "$USER"
systemctl --user daemon-reload
systemctl --user enable --now snowluma-restart.timer
systemctl --user list-timers --all
```

**简单起见**：如果 SnowLuma 是用户级服务，优先确认它是否也能改用系统级服务；否则用 cron 定时调 `sudo -u <用户> systemctl --user restart snowluma.service`（见 8.5.2 的 cron 写法）。

---

### 8.5 没有 systemd（或不想用 timer）时

#### 8.5.1 用 cron

```bash
# crontab -e（root 用户；若用 sudo crontab -e 也一样）
0 2 * * * /opt/tmp-bot/deploy/snowluma_restart.sh --install-dir /opt/SnowLuma >> /opt/tmp-bot/deploy/snowluma_restart.log 2>&1
```

- cron 有自己的 `PATH`（通常只有 `/usr/bin:/bin`）。脚本优先用 SnowLuma 自带的 `<目录>/node`，不依赖 PATH；只走「系统 node」时才需要 `node` 在 PATH 里——
  若你的 node 在 `/usr/local/bin` 等目录，在 crontab 顶部加一行 `PATH=/usr/local/bin:/usr/bin:/bin`，或先手工在 cron 同样的精简环境下跑一遍确认。
- 托管器模式下 cron 应直接 `systemctl restart snowluma.service`（或 `systemctl --user`），不要跑本脚本。
- cron 的时区跟随系统时区（`timedatectl` / `/etc/timezone`）。

#### 8.5.2 手工/开机自启

临时用：`nohup bash /opt/tmp-bot/deploy/snowluma_restart.sh --install-dir /opt/SnowLuma &`（不建议长期这样）。
开机自动启动 SnowLuma 仍然按原来的方式（SnowLuma 自己的 launcher / 你的启动脚本），本定时脚本只负责每日重启。

---

### 8.6 参数速查

`snowluma_restart.sh`：

| 参数 | 默认 | 说明 |
|---|---|---|
| `--install-dir DIR` | 见解析顺序 | SnowLuma 安装目录（含 `index.mjs`） |
| `--config-file FILE` | `deploy/snowluma_path.txt` | 记录安装目录的文件；成功重启后自动写入（若不存在） |
| `--log-file FILE` | `deploy/snowluma_restart.log` | 追加日志（stdout 也同步打印） |
| `--start-wait-seconds N` | `8` | 启动后等待 N 秒（0–300）再扫新进程 |
| `--dry-run` / `--dryrun` | 关 | 只记日志并打印计划，不结束/不启动 |
| `-h` / `--help` | | 帮助 |

环境变量（与选项等价，计时器或 cron 里可用）：`SNOWLUMA_INSTALL_DIR`、`SNOWLUMA_CONFIG_FILE`、`SNOWLUMA_LOG_FILE`、`SNOWLUMA_START_WAIT_SECONDS`、`SNOWLUMA_DRY_RUN=1`。

`install_snowluma_timer.sh`：

| 参数 | 默认 | 说明 |
|---|---|---|
| `--app-dir DIR` | 脚本上一级目录 | 机器人程序目录（含 `deploy/snowluma_restart.sh`） |
| `--install-dir DIR` | `snowluma_path.txt` 第一行，否则 `/opt/SnowLuma` | SnowLuma 目录（脚本模式） |
| `--at HH:MM` | `02:00` | 每天触发时间（00:00–23:59，本地时区） |
| `--service-unit UNIT` | 无 | 托管器模式：由 systemd 重启该服务（如 `snowluma.service`）；与 `--install-dir` 互斥 |
| `--dry-run` / `--dryrun` | 关 | 只打印将生成的 unit 关键行与将执行的命令 |
| `-h` / `--help` | | 帮助 |

`uninstall_snowluma_timer.sh`：`--dry-run`、`-h`。

unit 模板里的占位：`/opt/tmp-bot` = 机器人目录、`/opt/SnowLuma` = SnowLuma 目录、时间 = `02:00`；安装脚本用 `sed` 替换，
不需要你手改模板（当然也可以自己复制到 `/etc/systemd/system/` 后手工替换）。

---

### 8.7 离线回归测试（可选，推荐在服务器或任意 Linux 上跑一次）

```bash
bash /opt/tmp-bot/tests/test_snowluma_restart.sh
```

- 不需要 python3 / node；只需要 bash、coreutils、`setsid`（util-linux）、`/proc`；
- 在 `mktemp -d` 沙箱里用「复制的 bash 改名成 node」当假 SnowLuma，**不会触碰真实 SnowLuma / 机器人 / systemd**（installer 只跑 `--dry-run`）；
- 覆盖：目录解析与退出码 2/3、dry-run 不动进程、真实重启（旧父子退出、新 PID 出现且参数/工作目录正确）、
  旁观 SnowLuma 与别的 node 进程不被误杀、旧进程忽略 SIGTERM 时 8 秒后 SIGKILL、SIGKILL 后仍不退出的退出码 1 且不双开、
  installer / uninstaller 的 `--dry-run` 输出、`--service-unit` 切换 systemctl 模式；
- 预计 30–45 秒（两处要真等 8 秒超时），结尾打印 `PASS=… FAIL=…`，`FAIL=0` 即通过（退出码 0）。

---

### 8.8 常见问题

- **`snowluma_restart.log` 里写「找不到可用的启动方式」**：SnowLuma 目录不对（不含 `index.mjs`）或自带的 node 不可执行；
  确认 `ls -l /opt/SnowLuma`，以及 `file /opt/SnowLuma/node`（需要 x 权限，`chmod +x node`），并看同目录的 `snowluma_restart.log.stdout`。
- **重启后群里没反应**：SnowLuma 重启需要几秒到十几秒重新登录/重连；看 `journalctl -u tmp-bot -n 50 --no-pager`，机器人会自动重连 WS；
  若 SnowLuma 没起来，按 stdout 日志排查（常见是工作目录/依赖/权限）。
- **第二天发现触发失败「检测到已有 SnowLuma 进程在运行…可能由 systemd/pm2 等托管器自动拉起」**：你的 SnowLuma 是被托管的，改用 8.4 节 `--service-unit`。
- **`systemctl list-timers` 里看不到 snowluma-restart.timer**：安装时是否成功？重跑安装脚本看输出；或 `systemctl status snowluma-restart.timer` 看报错。
- **时间对不上**：检查 `timedatectl`（本地时区）与 `systemctl show snowluma-restart.timer -p NextElapseUSecRealtime`。
- **没装 timer，只想手动重启**：直接 8.3.2 的命令；也可以 `--dry-run` 先看。
- **想彻底关掉每天重启**：跑 `uninstall_snowluma_timer.sh`（或 `systemctl disable --now snowluma-restart.timer`）。
- **日志越来越大**：`snowluma_restart.log` 每次运行约十来行，一年也就几 MB；需要的话用 logrotate 或手动清空（清空前先 `systemctl stop snowluma-restart.timer` 或直接截断 `: > snowluma_restart.log`，不影响运行）。
- **定时器和 `bot.py` / 机器人重启的关系**：两者互不管理。重启 SnowLuma 期间机器人进程仍在，WS 断开后自动重连；**不需要**同时重启机器人。
  如果机器人自己也要每日重启，用另一个 timer 或按 HANDOVER 的 `systemctl restart tmp-bot` 自行安排（推荐错开几分钟）。

---

### 8.9 安全须知

- 脚本必须由 root 运行（要读 `/proc` 并给别的用户进程发信号、写 `/etc/systemd/system`）；不要给它设 setuid。
- 安装脚本会覆盖同名的 `snowluma-restart.service` / `snowluma-restart.timer`（只影响本功能自己的 unit，不会动 SnowLuma 自己的服务）。
- 不要把 `snowluma_path.txt` / `snowluma_restart.log` 提交到仓库或从别的机器复制过来（路径/日志因机器而异）。
- 本脚本不负责启动 SnowLuma 所需的 QQ 登录；它只重启已有 SnowLuma。若 SnowLuma 首次登录需要扫码，说明它当前并没有正常在跑，请先修好 SnowLuma 的启动。

## 9. 许可

代码以 [MIT License](LICENSE) 发布。地图瓦片、城市坐标、POI 图标等素材版权归 TruckersMP 及原作者，
仅供学习交流使用；本项目与 TruckersMP 官方无关。
