# 欧卡查询 QQ 机器人（TruckersMP）

在 QQ 群里查询 **TruckersMP** 数据的机器人：玩家资料卡、在线位置、服务器状态、各服务器玩家热度图，全部以图片回复。

- 触手可及：白名单群内直接发命令，无需 @ 或前缀
- 纯 Python 单进程：连上 OneBot v11 协议端即可运行，无数据库
- 双版本：Windows 版开箱即用，Linux 版带一键部署脚本

## 功能一览

| 命令 | 回复 |
|---|---|
| `菜单` | 功能菜单图 |
| `绑定 <TMP ID>` / `解绑` | 把群成员和 TruckersMP 账号绑定 |
| `查询 [TMP ID]` | 玩家资料卡：在线状态、SteamID、注册日期、身份、赞助、总里程、今日里程、最后在线、VTC 与角色 / 加入时间 / 历史、封禁、成就（未公开字段自动跳过） |
| `定位 [TMP ID]` | 3 km 视野的位置特写图：黑底黄路网 + 车辆标记（按行驶方向）+ POI 图标 + 附近城市 + 底部头像 / 昵称 / TMP ID |
| `服务器` | 服务器状态图：各服在线人数 / 容量、碰撞 / 限速标记、24 小时在线人数趋势曲线 |
| `路况s1` / `路况s2` / `路况p` / `路况a` | 对应服务器（EU SIM 1 / EU SIM 2 / ProMods / Arcade）的玩家热度图：底图 + 每个红点代表一名在线玩家 |

`查询` / `定位` 省略 TMP ID 时，查询**自己绑定的账号**（需先 `绑定`）。TMP ID 是个人主页
`truckersmp.com/user/12345` 里的 `12345`，不是 QQ 号。

所有回复都是图片，**不 @ 任何人**、不附带长段文字；白名单群外、私聊（默认）、闲聊内容一律静默。

## 两个版本怎么选

| | **Windows 版** | **Linux 版** |
|---|---|---|
| 目录 | [`Windows版/`](Windows版/) | [`Linux版/`](Linux版/) |
| 适用 | Windows 10/11 电脑 | Debian / Ubuntu 云服务器 |
| 字体 | 系统自带微软雅黑 | 自动安装 Noto CJK / 文泉驿 |
| 部署 | 手动 `python bot.py` | `deploy/install.sh` 一键装成 systemd 服务 |
| 说明 | 见 [`Windows版/README.md`](Windows版/README.md) | 见 [`Linux版/README.md`](Linux版/README.md)，服务器部署细节见 [`HANDOVER_LINUX.md`](Linux版/HANDOVER_LINUX.md) |

两版功能完全相同。Linux 版把共享地图常量（瓦片地址、坐标换算、`walk()`）抽到
`map_config.py`，Windows 版仍内联在 `heatmap.py` / `bake_map.py` 里——这是唯一的代码结构差异。

## 运行需要什么

- **Python 3.10+**
- **一个 QQ 协议端**：推荐 [SnowLuma](https://github.com/SnowLuma/SnowLuma)，也可用 NapCat / Lagrange（需支持 OneBot v11 正向 WebSocket）
- 一台能登录机器人 QQ 号、能访问外网的机器
- 首次烘焙底图需要访问 `map-cdn.krashnz.com`（或直接使用仓库自带的底图）

## 协议端下载（SnowLuma 2.4.2）

协议端（负责登录机器人的 QQ）不在本仓库代码里；本仓库的 [Releases](https://github.com/Zysfree/tmp-qq-bot/releases/tag/snowluma-2.4.2) 页备份了 SnowLuma 2.4.2 的完整版 / 精简版 / 源码包，国内可直接下载（比源站稳定）：

| 文件 | 说明 | 大小 | SHA256 |
|---|---|---|---|
| [SnowLuma-v2.4.2-win-x64.zip](https://github.com/Zysfree/tmp-qq-bot/releases/download/snowluma-2.4.2/SnowLuma-v2.4.2-win-x64.zip) | Windows x64 完整版（自带运行环境，解压即用） | 41 MB | `0912926c…5bad81a` |
| [SnowLuma-v2.4.2-linux-x64.tar.gz](https://github.com/Zysfree/tmp-qq-bot/releases/download/snowluma-2.4.2/SnowLuma-v2.4.2-linux-x64.tar.gz) | Linux x64 完整版 | 50 MB | `2ed2cbcf…03b1f6a3` |
| [SnowLuma-v2.4.2-linux-arm64.tar.gz](https://github.com/Zysfree/tmp-qq-bot/releases/download/snowluma-2.4.2/SnowLuma-v2.4.2-linux-arm64.tar.gz) | Linux arm64 完整版 | 50 MB | `c4bcff22…2de2200c` |
| [SnowLuma-v2.4.2-win-x64-lite.zip](https://github.com/Zysfree/tmp-qq-bot/releases/download/snowluma-2.4.2/SnowLuma-v2.4.2-win-x64-lite.zip) | Windows x64 精简版（**需自备 Node.js**） | 7.2 MB | `14c6f137…f96d0f31` |
| [SnowLuma-v2.4.2-linux-x64-lite.tar.gz](https://github.com/Zysfree/tmp-qq-bot/releases/download/snowluma-2.4.2/SnowLuma-v2.4.2-linux-x64-lite.tar.gz) | Linux x64 精简版（需自备 Node.js） | 8.1 MB | `ffb20943…f0a322d3` |
| [SnowLuma-v2.4.2-linux-arm64-lite.tar.gz](https://github.com/Zysfree/tmp-qq-bot/releases/download/snowluma-2.4.2/SnowLuma-v2.4.2-linux-arm64-lite.tar.gz) | Linux arm64 精简版（需自备 Node.js） | 8.1 MB | `f3bc5cdc…ba7b5753` |
| [SnowLuma-2.4.2.zip](https://github.com/Zysfree/tmp-qq-bot/releases/download/snowluma-2.4.2/SnowLuma-2.4.2.zip) | 上游源码包（zip） | 17.9 MB | `36acb045…3256a886` |
| [SnowLuma-2.4.2.tar.gz](https://github.com/Zysfree/tmp-qq-bot/releases/download/snowluma-2.4.2/SnowLuma-2.4.2.tar.gz) | 上游源码包（tar.gz） | 17.2 MB | `0fe24921…361c1b82` |

完整版与精简版的区别：完整版内置运行环境，解压后直接运行；精简版只含程序与原生模块，运行前需先装好 Node.js（版本要求见包内 `check-node-version.cjs`），适合已有 Node 环境或磁盘紧张的机器。源码包供审查或自行编译。

也可到 [SnowLuma 官方](https://github.com/SnowLuma/SnowLuma) 获取最新版。安装包版权归 SnowLuma 项目，这里仅作镜像分发。

## 快速开始（Windows 版）

1. **装 Python 3.10+**：官网下载安装，安装时勾选 *Add Python to PATH*。
2. **获取代码**（二选一）：
   ```powershell
   git clone https://github.com/Zysfree/tmp-qq-bot.git
   ```
   或点仓库右上角 **Code → Download ZIP** 后解压。
3. **准备协议端**：安装 [SnowLuma](https://github.com/SnowLuma/SnowLuma)，登录机器人 QQ，
   开启 **OneBot v11 正向 WebSocket**（默认地址 `ws://127.0.0.1:3001`，端口改过就记下来）。
4. **装依赖**：
   ```powershell
   cd tmp-qq-bot\Windows版
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
5. **生成配置并填写**：
   ```powershell
   copy config.example.json config.json
   ```
   编辑 `config.json`，至少填两项：
   - `group_whitelist`：你的群号，例如 `"123456789"`。**为空时所有群都不回复**。
   - `access_token`：与 SnowLuma 里配置的令牌一致（SnowLuma 没设就留空）。
6. **自检并启动**：
   ```powershell
   python bot.py --check   # 检查配置、接口连通性、城市坐标与底图（底图已随仓库带）
   python bot.py           # 启动，看到「已连接协议端」即正常
   ```
7. 把机器人拉进白名单群，发 `菜单` 试一下。

> 不想每次开窗口？见 [`Windows版/README.md`](Windows版/README.md) 第 7 节（计划任务 / NSSM）。

## 快速开始（Linux 版）

适合 Debian / Ubuntu 服务器，脚本会装好系统依赖、venv、系统字体、生成 `config.json` 并配置 systemd：

```bash
git clone https://github.com/Zysfree/tmp-qq-bot.git
sudo mv tmp-qq-bot/Linux版 /opt/tmp-bot
cd /opt/tmp-bot
sudo bash deploy/install.sh
```

安装完成后：

1. 编辑 `/opt/tmp-bot/config.json`，填 `group_whitelist`（群号）和 `access_token`；
2. 启动并查看状态：
   ```bash
   sudo systemctl start tmp-bot
   journalctl -u tmp-bot -f     # 看日志
   ```
   `install.sh` 已自动 `systemctl enable`，开机会自启。

> 中文字体由脚本自动安装（`fonts-noto-cjk`）。手动部署时务必装，否则图片里的中文会显示成方块。
> 更多细节（字体排查、端口、防火墙）见 [`HANDOVER_LINUX.md`](Linux版/HANDOVER_LINUX.md)。

## 配置项（config.json）

| 字段 | 默认 | 说明 |
|---|---|---|
| `ws_url` | `ws://127.0.0.1:3001` | SnowLuma 的 OneBot v11 正向 WS 地址 |
| `access_token` | 空 | 与 SnowLuma 里配置的令牌一致 |
| `prefixes` | `["欧卡", "/欧卡"]` | 可选前缀（群内已不强制要求） |
| `group_whitelist` | `[]` | 群聊白名单，填群号（字符串或数字都行）。**为空时所有群都不回复** |
| `private_chat` | `false` | 是否回复私聊消息（默认关闭，完全不回） |
| `game` | `ETS2` | `ETS2` / `ATS` / `both` |
| `send_avatar` | `false` | 是否额外附玩家头像图片（定位图 / 资料卡已自带头像，一般不需要） |
| `cooldown_seconds` | `3` | 同一用户查询冷却（秒），0 关闭 |
| `cache_seconds` | `60` | API 结果缓存（秒），防止频繁请求 |
| `request_timeout` | `15` | TruckersMP API 超时（秒） |
| `max_servers` | `0` | 服务器列表最多显示几条，0 = 全部 |

`config.json` 含真实群号 / token，已被 `.gitignore` 忽略，**不要提交到仓库**；
首次使用从 `config.example.json` 复制一份再改。

## 协议端（SnowLuma）设置要点

1. 开启 **OneBot v11 正向 WebSocket**（程序主动连协议端），默认 `ws://127.0.0.1:3001`。
2. 如果设置了 `access_token`，把同样的值填进 `config.json` 的 `access_token`。
3. 消息格式保持默认（数组）；程序同时兼容 CQ 字符串格式，不用改。
4. SnowLuma 不在本机时，`ws_url` 改成 `ws://对方IP:3001`，并确认 SnowLuma 允许远程连接。
5. 本程序只支持「正向连接」（主动连协议端）；反向 WS（由协议端连本程序）不适用。
6. NapCat / Lagrange 等 OneBot v11 实现同样可用，只要开正向 WS。

## 常见问题

- **群里发了没反应**：检查 `config.json` 的 `group_whitelist` 里有没有这个群号（为空 = 所有群都不回）。
- **连不上 / 一直重连**：`ws_url` 端口不对、SnowLuma 的 WS 服务没开，或令牌不匹配（日志里会有 401）。
- **查不到玩家**：确认是 TMP ID（`truckersmp.com/user/12345` 里的 12345），不是 QQ 号。
- **报「请求过于频繁」**：TruckersMP 限流，等几十秒；程序自带 60 秒缓存和 3 秒冷却。
- **私聊没反应**：正常，私聊默认不回复；要开启把 `private_chat` 改成 `true`。
- **定位没有位置图**：定位只在玩家在线时出图，离线会回一句提示（可改发 `查询` 看资料卡）。
- **定位没有城市名**：`data/cities_*.json` 缺失，从仓库重新拷回即可（只有坐标也能定位）。
- **路况提示「底图缺失」**：联网跑一次 `python bake_map.py`（或从别的机器拷 `data/map_bg_*.jpg` 与 `map_meta_*.json`）。
- **提示安装 Pillow / 图片生成失败**：`python -m pip install Pillow`，确认依赖装全。
- **报 `SQLITE_BUSY: database is locked`**：这是 SnowLuma 自己的 SQLite 被并发写抢占。确认只有一个 `bot.py` 在跑、重启一次 SnowLuma；本机器人发送已改为串行 + 0.35 秒间隔 + 自动退避重试。
- **改完代码没生效**：重启 `bot.py`，**同时重启协议端 SnowLuma**（否则缓存的旧代码行号 / 数据库锁状态对不上）；改完先 `python bot.py --check`。
- **图片里中文是方块（Linux）**：`sudo apt install fonts-noto-cjk` 后重启服务。
- **头像显示成首字母圆圈**：玩家没设置自定义头像（官方默认灰头像按设计用首字母圆标）；有头像但下载失败时检查本机到 `static.truckersmp.com` 的网络。

其余问题见各版本 README 的「常见问题」章节。

## 升级与维护

- **代码升级**：`git pull` → 重启 `bot.py`（并重启 SnowLuma）→ `python bot.py --check` 验证。
- **游戏 / ProMods 版本更新后地图对不上**：联网跑一次 `python bake_map.py`（下载官方瓦片重新烘焙底图，约 1~2 分钟），再重启。
- **首次运行慢一点是正常的**：底图烘焙要下载几百张瓦片；定位图首次会下载附近 POI 图标并缓存（`data/map_icons/`、`data/map_tiles/`），第二次就快了。
- `data/` 下 `heat_*.jpg`、`loc_*.jpg`、`server_dashboard.jpg`、`bindings.json` 都是运行时生成，删掉会自动重建。
- **SnowLuma 长时间运行后需要定期重启**：两版 `deploy/` 都提供可选的「每日定时重启」脚本（Linux 版用 systemd timer，Windows 版用计划任务），先看各版 README 第 8 节，按文档先 dry-run 再安装。

## 目录结构

```
tmp-qq-bot/
├── README.md                  # 本文件
├── LICENSE                    # GPL-3.0
├── .gitignore / .gitattributes
├── .github/workflows/ci.yml   # CI：两版编译检查 + 离线测试
├── Windows版/                 # Windows 版（见 dir 内 README）
└── Linux版/                   # Linux 版（含 deploy/ 与 HANDOVER_LINUX.md）
```

单个版本目录结构（两版基本一致）：

```
bot.py              # 主程序：WS 收发、命令解析、回复
tmp_api.py          # TruckersMP 官方 API 客户端
online_api.py       # 在线状态、地图定位、玩家坐标、城市反查、备用数据源
heatmap.py          # 地图渲染：路况热度图 + 定位位置特写图（Pillow）
dashboard.py        # 服务器状态 + 在线人数趋势图渲染（Pillow）
bake_map.py         # 预生成路况底图（联网时跑一次）
config.example.json # 配置模板（复制成 config.json 再填）
requirements.txt
tests/              # 离线 / 联网测试
data/               # 城市坐标、底图、底图裁剪范围（运行时数据自动生成）
deploy/             # Linux 版：install.sh + systemd 单元 + SnowLuma 定时重启脚本；Windows 版：SnowLuma 定时重启计划任务脚本
map_config.py       # 仅 Linux 版：共享地图常量
HANDOVER_LINUX.md   # 仅 Linux 版：部署细节
```

## 数据来源

- 玩家 / 车队 / 服务器：TruckersMP 官方 API（`api.truckersmp.com/v2`，无需 key）
- 里程 / VTC 历史 / 在线状态 / 实时位置：社区接口 `evmapi.114512.xyz`（Trucky API 兜底）
- 地图瓦片、POI 图标、城市坐标：TruckersMP 官方地图 CDN 与社区公开数据

## 免责声明

本项目是个人学习作品，**非 TruckersMP 官方产品**，与 TruckersMP、SnowLuma 均无隶属关系。
查询数据来自 TruckersMP 官方 API 与社区公开接口，地图瓦片、城市坐标、POI 图标的版权归
TruckersMP 及各原作者所有，仅供学习交流，**请勿商用**。使用本项目产生的任何后果
（账号风险、协议端封禁、数据准确性）由使用者自行承担。

## 许可

[GNU General Public License v3.0](LICENSE)（GPL-3.0）：可自由使用、修改、分发（含商业使用），
但**修改或分发衍生作品必须以 GPL-3.0 开源提供完整源代码**，并保留版权与协议声明；软件不附带任何担保。
版权所有 (c) 2026 Zysfree（子风）。
