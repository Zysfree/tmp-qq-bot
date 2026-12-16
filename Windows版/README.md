# 欧卡查询 QQ 机器人（SnowLuma / OneBot v11）

在 QQ 群里查询 **TruckersMP** 玩家、服务器状态与玩家热度的机器人。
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
├── config.json         # 配置（已带默认值）
├── requirements.txt
├── tests/
│   ├── smoke_test.py       # 本地冒烟测试（假协议端）
│   ├── check_format.py     # 输出格式检查（离线）
│   ├── check_online_image.py # 「定位/查询」离线测试（定位只发位置图、查询只发资料卡、都不 @ 人）
│   ├── check_server_image.py # 「服务器」「菜单」离线测试（只发图）
│   ├── check_heat.py       # 热度图渲染测试（真实拉玩家数据出图）
│   └── check_traffic_bot.py # 「路况s*」命令离线测试（假协议端 + 假玩家）
├── data/
│   ├── bindings.json   # 运行时生成：QQ 与 TMP ID 的绑定
│   ├── cities_eu.json  # ETS2 城市坐标（定位反查最近城市 / 地图标点）
│   ├── cities_ats.json # ATS 城市坐标
│   ├── icons/truck.png # 旧版定位图钉（已改为代码绘制的车辆标记，可弃用）
│   ├── map_icons/      # 官方 POI 图标缓存（道路编号/货场/特殊地点，运行时下载）
│   ├── avatars/        # 玩家头像缓存（定位图底部信息栏用）
│   ├── map_bg_ets.jpg / map_bg_promods.jpg  # 路况底图（bake_map.py 生成）
│   ├── map_meta_*.json                     # 底图裁剪范围（bake_map.py 生成）
│   ├── heat_*.jpg      # 运行时生成：各服务器热度图
│   ├── server_dashboard.jpg # 运行时生成：服务器状态/趋势图
│   ├── loc_*.jpg       # 运行时生成：定位位置特写图
│   └── map_tiles/      # 地图瓦片缓存（可删，删了自动重新下载）
├── deploy/             # 可选：SnowLuma 每日 02:00 定时重启（见第 8 节）
│   ├── snowluma_restart.ps1       # 核心重启脚本（识别 → 结束 → 重启 → 新 PID 校验）
│   ├── install_snowluma_task.ps1  # 注册计划任务（管理员）
│   ├── uninstall_snowluma_task.ps1
│   ├── 立即重启SnowLuma.bat       # 双击立刻重启一次
│   ├── 安装每日重启任务.bat       # 右键以管理员运行
│   └── tests/         # 离线回归测试（临时目录 + 假 node）
└── README.md
```

## 1. SnowLuma 侧要确认的

1. 开启 **OneBot v11 的 WebSocket 服务**（正向 WS，程序主动连它），默认地址 `ws://127.0.0.1:3001`。
2. 如果设置了 `access_token`，把同样的值填进 `config.json` 的 `access_token`。
3. 消息格式保持默认（数组）。程序同时兼容 CQ 字符串格式，不用改。

> SnowLuma 的 HTTP 端口默认 3000、WS 默认 3001（与 NapCat 一致）。端口改过就同步改 `ws_url`。
> 如果 SnowLuma 不在本机，把 `ws_url` 改成 `ws://它的 IP:3001`，并确认 SnowLuma 允许远程连接。
> 本程序只支持「正向连接」。如果你的 SnowLuma 只开了反向 WS（由它连你），告诉我，我再加监听模式。

## 2. 本机运行

```powershell
pip install -r requirements.txt
python bake_map.py      # 首次：生成路况底图（联网下载官方地图瓦片，约 1~2 分钟）
python bot.py --check   # 检查配置、备用数据源、城市坐标与路况底图，并测接口连通性
python bot.py           # 启动
```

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
- **SnowLuma 报 `SQLITE_BUSY: database is locked`**：这是 SnowLuma 自己的 SQLite（消息缓存/事件库）被并发写抢占，不是本机器人写坏数据。处理：①确认只有一个 `bot.py` 在跑（多开会让消息写入翻倍）；②重启一次 SnowLuma；③SnowLuma 数据目录不要放在同步盘/被杀毒软件实时扫描；④本机器人已把发送改为**串行 + 0.35 秒最小间隔 + SQLITE_BUSY 自动退避重试（4 次）**，大幅降低短时间连发图片时的撞锁概率；若仍频繁，可在 SnowLuma 配置里把 SQLite 的 `busy_timeout` 调大（如 5000ms）。
- **发完图后又冒出一句「查询出错」**：已修复。旧逻辑在发送超时/数据库繁忙后会再补发一条通用错误；现在发送失败**会抛出异常**（日志里能看到原因），但外层不再补发提示，不会刷屏。SQLITE_BUSY 会先自动退避重试。注：按用户要求**未做消息去重**，若仍偶发重复处理，先确认没有多开 `bot.py`。
- **头像不显示（显示首字母圆圈）**：有头像的玩家会优先下载原图（失败退小图、再退图片代理 wsrv.nl）；自定义头像失败会在日志里打「头像下载失败」，官方默认灰头像（defaultavatar.png）则按设计用首字母圆标。若经常失败，检查本机到 `static.truckersmp.com` 的网络（该 CDN 在部分网络下不稳定）。

## 7. 后台常驻（可选，Windows）

用计划任务或 [NSSM](https://nssm.cc/) 把 `python bot.py` 包成服务；
工作目录设为 `D:\机器人制作` 即可。不想装服务就开个窗口跑着。

## 8. 定时重启 SnowLuma（可选，deploy/）

给 Windows 上的 SnowLuma 加一个计划任务：**每天 02:00 关闭 SnowLuma 进程并重新启动**
（只动 SnowLuma，不重启 QQ，也不重启机器人）。

> 适用部署：登录桌面会话下运行 SnowLuma，例如 `D:\SnowLuma\node.exe index.mjs` 或双击/计划任务运行 `launcher.bat`。
> 它只负责“定时重启”这一个动作，**不修复 SnowLuma/QQ 的兼容或收包问题**；SnowLuma 日志里的 `receive path stale`
> 是其自带监控（约 105 秒没收到 QQ 侧包，含心跳），**不等于机器人丢消息**；是否长期启用请按实际业务决定。

### 文件说明

| 文件 | 作用 |
|---|---|
| `deploy/snowluma_restart.ps1` | 核心重启：找到 SnowLuma 进程 → 记下原启动命令 → 结束旧进程并确认退出 → 原样/备用方式重新启动 → 确认新进程存活；日志追加到 `deploy/snowluma_restart.log` |
| `deploy/install_snowluma_task.ps1` | 注册计划任务（每天 02:00，任务名 `SnowLuma每日重启`，同名会覆盖，需要管理员） |
| `deploy/uninstall_snowluma_task.ps1` | 卸载计划任务（不删 SnowLuma 和本目录文件） |
| `deploy/立即重启SnowLuma.bat` | 立刻手动重启一次（如 `立即重启SnowLuma.bat -DryRun`） |
| `deploy/安装每日重启任务.bat` | 安装/重装计划任务（右键 → 以管理员身份运行） |
| `deploy/snowluma_path.txt` | 首次成功启动/安装后自动生成的 SnowLuma 目录记录，之后可免传 `-InstallDir`（运行产物，勿提交） |
| `deploy/snowluma_restart.log` | 每次运行（含 `-DryRun`）追加的 UTF-8 日志（运行产物，勿提交） |
| `deploy/tests/` | 可选离线回归测试（假 node，不碰真实 SnowLuma） |

> `.ps1` 均为 **UTF-8 with BOM**（PowerShell 5.1 解析中文必需），自行修改请保留 BOM。
> 安装计划任务需要管理员；**运行任务/手动重启**必须用启动 QQ/SnowLuma 的**同一登录用户**（不要用 SYSTEM），且该用户已登录。

### 使用方法

```powershell
cd D:\机器人制作\Windows版\deploy

# 1. 先预览（不真的动进程）：识别进程、打印将结束哪些 PID / 将如何启动
powershell -NoProfile -ExecutionPolicy Bypass -File .\snowluma_restart.ps1 -DryRun -InstallDir "D:\SnowLuma"

# 2. 低峰手动真实重启一次（成功后同目录生成 snowluma_path.txt，以后可省略 -InstallDir）
powershell -NoProfile -ExecutionPolicy Bypass -File .\snowluma_restart.ps1 -InstallDir "D:\SnowLuma"

# 3. 管理员 PowerShell：安装每天 02:00 的计划任务（可用 -At "03:30" / -TaskName 自定义）
powershell -NoProfile -ExecutionPolicy Bypass -File .\install_snowluma_task.ps1 -InstallDir "D:\SnowLuma"

# 4. 验收：立刻触发一次 + 看上次结果/下次时间 + 看日志
Start-ScheduledTask -TaskName 'SnowLuma每日重启'
Get-ScheduledTaskInfo -TaskName 'SnowLuma每日重启' | Select-Object LastRunTime, LastTaskResult, NextRunTime
Get-Content .\snowluma_restart.log -Encoding UTF8 -Tail 15

# 5. 卸载（只移除任务）
powershell -ExecutionPolicy Bypass -File .\uninstall_snowluma_task.ps1

# 可选离线回归测试（改脚本后跑；需系统有 .NET 的 csc，不需真实 SnowLuma）
powershell -NoProfile -ExecutionPolicy Bypass -File .\tests\Test-SnowLumaRestart.ps1
```

成功日志示例：`===== SnowLuma 重启开始 (DryRun=False) =====` → `已启动：D:\SnowLuma\node.exe index.mjs` →
`重启成功：当前进程 yyyy(node)`。`LastTaskResult=0` 只代表重启脚本成功（检测到新 SnowLuma 进程），不代表业务收发已验证；
重启后自行确认 WebUI、OneBot WS（3001）/HTTP 端口、群里机器人是否正常。

### 脚本行为

1. **解析目录**：`-InstallDir` → `snowluma_path.txt` 第一行 → 从运行中的 node 进程推断；目录无效/无法确定 → 退出 **2**。
2. **只匹配目标目录的 SnowLuma 进程**（安全边界）：可执行文件恰为 `<安装目录>\node.exe`、`<安装目录>\SnowLuma.exe`，
   或系统 node 但命令行明确以绝对路径运行 `<安装目录>\index.mjs`；不会误杀编辑器、终端、QQ、机器人或其它 node 服务。
3. **记录原启动命令**（exe + 参数，工作目录=安装目录），用于原样回放。
4. **结束旧进程**最多等 8 秒确认退出；仍存活 → 日志“重启失败”、退出 **1**，**不会启动第二份**。
5. 等 2 秒后按顺序尝试启动：原命令回放 → `launcher.bat` → 自带 `node.exe index.mjs` → `SnowLuma.exe` → 系统 `node index.mjs`；
   全部不可用 → 退出 **3**。
6. 等 `-StartWaitSeconds`（默认 8 秒）后重新检查，**只有出现不在旧 PID 集合里的新进程才算成功**（退出 **0**），否则退出 **1**。
7. 每次运行（含 DryRun）写日志；成功启动后若 `snowluma_path.txt` 不存在则写入目录。

**退出码**：`0` 成功 / DryRun；`1` 旧进程未退出或新进程未出现；`2` 目录无效/找不到；`3` 无可用启动方式。

### 参数

| 脚本 | 参数 | 默认 | 说明 |
|---|---|---|---|
| `snowluma_restart.ps1` | `-InstallDir` | 空 | SnowLuma 目录；不传则读配置第一行，再否则从运行中 node 推断 |
| | `-ConfigFile` | 同目录 `snowluma_path.txt` | 保存目录的记录文件 |
| | `-LogFile` | 同目录 `snowluma_restart.log` | 追加日志 |
| | `-StartWaitSeconds` | `8` | 启动后等待秒数（0–300）再查新进程 |
| | `-DryRun` | 关 | 只打印计划动作并写日志，不结束/启动进程 |
| `install_snowluma_task.ps1` | `-TaskName` | `SnowLuma每日重启` | 任务名（同名覆盖） |
| | `-At` | `02:00` | 每天触发时间 |
| | `-InstallDir` | 空 | 传了会写入 `snowluma_path.txt` 并作为动作参数；不传则运行时自动识别/读配置 |
| | `-ScriptPath` | 同目录 `snowluma_restart.ps1` | 被调用的重启脚本 |
| | `-ConfigFile` | 同目录 `snowluma_path.txt` | 目录记录文件 |

计划任务设置：当前用户、Interactive 登录类型、最高权限、`StartWhenAvailable`（错过可补跑）、`MultipleInstancesPolicy=IgnoreNew`、
执行超时 10 分钟、电池限制不阻止启动/停止。迁移到另一台机器时不要照搬 `snowluma_path.txt`，用 `-InstallDir` 重新指定。

### 排错

| 症状 | 处理 |
|---|---|
| 退出码 2 / “未找到 SnowLuma 目录” | `-InstallDir "含 index.mjs 的目录"` 再试，或检查目录是否存在 |
| “未发现运行中的 SnowLuma 进程（直接尝试启动）”但进程其实在 | 不是同一个登录用户/会话，或 WMI 被限制；用运行 SnowLuma 的那个用户执行，先 `Get-CimInstance Win32_Process \| ? CommandLine -match 'index.mjs'` 确认能看到进程 |
| 退出码 1“旧进程 8 秒内未退出” | 旧进程卡死/权限不足；手动结束它再重试；不启动第二份是防重复保护 |
| 退出码 1“未检测到新的 SnowLuma 进程” | 启动失败：看日志“原启动命令执行失败/备用启动失败”、SnowLuma 自身日志和端口；确认目录有 `launcher.bat`/`node.exe`/`index.mjs` 且系统 node 在 PATH（若用系统 node） |
| 退出码 3 无启动方式 | 安装目录不对，或目录下没有 `launcher.bat` / `node.exe` / `SnowLuma.exe` / `index.mjs` |
| 计划任务没执行 / 结果非 0 | `Get-ScheduledTaskInfo` 看 `LastRunTime/LastTaskResult`；确认运行用户已登录（Interactive）；看任务计划程序历史；检查 `-At` |
| 重启后出现两份 SnowLuma | 旧进程未被识别（如不同会话/路径）；用 `Get-CimInstance Win32_Process` 查清全部 `index.mjs` 进程手动结束，确认 `-InstallDir` 与运行用户；脚本在旧进程未退出时不会启动第二份 |
| 重启后机器人没反应 | 重启会短暂断线，机器人会重连 OneBot WS；长时间未恢复检查 SnowLuma WebUI/日志、端口 3001 及机器人自身日志 |

### 注意

- **只重启 SnowLuma，不动 QQ。** 若群里实际仍能及时回复，不必因 stale 反复重启；它也不保证解决 stale（根因通常是 QQ NT 与 SnowLuma 钩子接收链路/版本兼容，必要时对齐/升级版本或同时重启 QQ）。
- 02:00 重启会断线几秒；脚本会结束目标安装目录下的**全部** SnowLuma 进程（含子进程），确认没有其它同类服务共用该目录。
- 若 SnowLuma 由 Windows 服务 / NSSM / PM2 / 面板托管，应改用对应管理器做定时重启，**不要**用本脚本强杀其后代进程。
- 用 `launcher.bat` 启动时脚本不结束外层 `cmd.exe`，原可见控制台可能停在 `pause`，可手动关闭；新实例由脚本隐藏启动。
- 脚本不会修改 SnowLuma 自身文件或配置。
