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
├── config.example.json # 配置模板（复制成 config.json 再填群号 / token）
├── config.json         # 本地配置：含真实群号 / token，**已被 .gitignore 忽略**
├── requirements.txt
├── README.md
├── HANDOVER_LINUX.md   # 交接文档：Linux 部署（字体 / systemd / 协议端）
├── HANDOVER_GITHUB.md  # 交接文档：整理并上传到 GitHub
├── tests/
│   ├── smoke_test.py       # 本地冒烟测试（假协议端）
│   ├── check_format.py     # 输出格式检查（离线）
│   ├── check_online_image.py # 「定位/查询」离线测试（定位只发位置图、查询只发资料卡、都不 @ 人）
│   ├── check_server_image.py # 「服务器」「菜单」离线测试（只发图）
│   ├── check_heat.py       # 热度图渲染测试（真实拉玩家数据出图）
│   └── check_traffic_bot.py # 「路况s*」命令离线测试（假协议端 + 假玩家）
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
- **头像不显示（显示首字母圆圈）**：有头像的玩家会优先下载原图（失败退小图、再退图片代理 wsrv.nl）；自定义头像失败会在日志里打「头像下载失败」，官方默认灰头像（defaultavatar.png）则按设计用首字母圆标。若经常失败，检查本机到 `static.truckersmp.com` 的网络（该 CDN 在部分网络下不稳定）。

## 7. 后台常驻（可选，Windows）

用计划任务或 [NSSM](https://nssm.cc/) 把 `python bot.py` 包成服务；
工作目录设为项目根目录即可。不想装服务就开个窗口跑着。

Linux（systemd）部署见 [HANDOVER_LINUX.md](HANDOVER_LINUX.md)。

## 8. 许可

代码以 [MIT License](LICENSE) 发布。地图瓦片、城市坐标、POI 图标等素材版权归 TruckersMP 及原作者，
仅供学习交流使用；本项目与 TruckersMP 官方无关。
