# 交接文档 ①：在 Linux 上部署

> 目标：把 `D:\机器人制作` 这套程序完整迁移到一台 Linux 服务器（Ubuntu 22.04/24.04 或 Debian 12），
> 接上 QQ 协议端后正常收发图。本文按顺序执行即可。
>
> 本目录 `Linux版/` 已是适配好的部署包：字体已加 Linux 路径（第 3 步无需再改），`deploy/` 下附一键安装脚本 `install.sh` 与 systemd 服务文件。最省事的方式：把整个 `Linux版/` 目录传到服务器，执行 `sudo bash deploy/install.sh`。

## 0. 运行架构（先理解再动手）

```
QQ ── SnowLuma / NapCat / Lagrange（OneBot v11 协议端，默认 WS 端口 3001）
                        ▲
                        │ 正向 WebSocket（本程序主动连它）
                        │
              bot.py（纯 Python 单进程，无数据库）
                ├─ tmp_api.py      TruckersMP 官方 API
                ├─ online_api.py   在线状态 / 定位 / 服务器（EVM + Trucky 兜底）
                ├─ heatmap.py      位置图、热度图（Pillow 绘制）
                ├─ dashboard.py    资料卡、服务器趋势图、菜单图
                └─ data/           底图、城市坐标、缓存、运行时生成的图片
```

- 本程序是 **OneBot v11 的正向 WS 客户端**，不依赖 SnowLuma 私有接口；换成任何 OneBot v11 实现都能用，只要 `ws_url` / `access_token` 对上。
- 所有图片都是本地用 Pillow 画的，输出 `base64://` 走 OneBot 发送；**不需要浏览器、不需要 GPU**。
- 单实例运行；建议 1 核 CPU、512 MB～1 GB 内存、1 GB 磁盘（瓦片缓存几十 MB）。

## 1. 安装系统依赖

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git tzdata fonts-noto-cjk
python3 --version    # 建议 3.11+（3.10 也可以；不要用 3.8）
sudo timedatectl set-timezone Asia/Shanghai   # 图表时间用本机时区
```

> 中文字体：`fonts-noto-cjk` 会装到 `/usr/share/fonts/opentype/noto/`。
> 用 `fc-list :lang=zh | head` 确认能看到中文字体文件。

## 2. 拷贝代码与数据文件

把整个项目目录拷到服务器（建议 `/opt/tmp-bot`）。**运行必需的只有下面这些**：

| 路径 | 说明 | 必需 |
|---|---|---|
| `bot.py` `tmp_api.py` `online_api.py` `heatmap.py` `dashboard.py` `bake_map.py` | 源码 | ✅ |
| `requirements.txt` | 依赖 | ✅ |
| `data/cities_eu.json` | ETS2 城市坐标（定位反查最近城市、地图标点） | ✅ |
| `data/cities_ats.json` | ATS 城市坐标 | ✅ |
| `data/locations_ets2.json` | ETS2 地图城市/POI 坐标（定位图、底图校准） | ✅ |
| `data/locations_promods.json` | ProMods 地图坐标 | ✅ |
| `data/map_bg_ets.jpg` | ETS2 路况底图（2400px 宽） | ✅ |
| `data/map_bg_promods.jpg` | ProMods 路况底图 | ✅ |
| `data/map_meta_ets.json` / `map_meta_promods.json` | 底图裁剪范围 | ✅ |
| `data/map_calib_ets.json` / `map_calib_promods.json` | 城市对校准数据 | ✅ |
| `data/bindings.json` | QQ↔TMP ID 绑定 | ❌ 首次运行自动生成，**不要从旧机拷贝**（可按需迁移） |
| `data/map_tiles/`、`data/map_icons/`、`data/avatars/` | 地图瓦片 / POI 图标 / 头像缓存 | ❌ 自动下载 |
| `data/heat_*.jpg`、`loc_*.jpg`、`player_*.jpg`、`menu.jpg`、`server_dashboard.jpg` | 运行时生成的图片 | ❌ |
| `config.json` | 配置 | ⚠️ 新建或拷贝后改 |

> 如果只拷了源码、没有 `map_bg_*` / `map_meta_*` / `map_calib_*`，见第 4 步用 `bake_map.py` 生成（需要 `locations_*.json` 已存在，脚本不会自动下载这两个文件）。
>
> 直接拷本目录：`tar -czf tmp-bot-linux.tar.gz -C Linux版 .`，上传后 `sudo mkdir -p /opt/tmp-bot && sudo tar -xzf tmp-bot-linux.tar.gz -C /opt/tmp-bot` 即可（`config.json` 里的 `ws_url` / `access_token` 记得按新环境改）。

## 3. 字体适配（已内置，Linux 必查）

本部署包**已按「Linux 优先、Windows 兜底」改好**，装好 `fonts-noto-cjk` 即可，无需再改代码：

- `heatmap.py`：`FONT_CANDIDATES` 依次为 Noto Sans CJK Regular（`/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc`）、文泉驿微米黑（`/usr/share/fonts/truetype/wqy/wqy-microhei.ttc`），再退回 Windows 字体。
- `dashboard.py`：常规字体同上；粗体候选 `FONT_BOLD_CANDIDATES` 以 `NotoSansCJK-Bold.ttc` 优先，取不到时回退到常规候选。
- `bake_map.py`：城市标签同样按 Noto → 文泉驿 → Windows 字体依次尝试，全失败才 `load_default()`。

Linux 上若上述路径都不存在，会退化成 `ImageFont.load_default()`（ASCII 位图字体）→ **中文全部显示成方块/问号**，所以务必先装字体（`fc-list :lang=zh` 能看到字体文件即可）。

> 如需用指定字体文件，可把 `os.environ.get("BOT_FONT", "")` 插到 `FONT_CANDIDATES` 最前面，然后在服务器上 `export BOT_FONT=/path/to/font.ttc`（改法 B）。

### 当前实现（供核对）

`heatmap.py` 与 `dashboard.py` 各改一处：

```python
FONT_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
)
```

- `dashboard.py` 另有 `FONT_BOLD_CANDIDATES`，`_font(size, bold)` 按是否粗体选列表，取不到时回退到 `FONT_CANDIDATES`；`bake_map.py` 城市标签内联了同一套候选。
- `bake_map.py:179` 改成同一套逻辑：

```python
def _font(size: int):
    for path in (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
    ):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()

# 原来的 font = ImageFont.truetype(...) 改成：
font = _font(13)
```

### 改法 B（可选）：统一用环境变量指定字体

在三处字体选择前加：

```python
import os
FONT_PATH = os.environ.get("BOT_FONT", "")
```

然后 `FONT_CANDIDATES = ((FONT_PATH,) if FONT_PATH else ()) + (...)`。这样服务器上只需：

```bash
export BOT_FONT=/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc
```

### 验证字体

```bash
python - <<'PY'
import sys; sys.path.insert(0, ".")
from heatmap import _font
f = _font(28)
print(type(f).__name__, getattr(f, "path", "?"))
PY
```

`路径` 指向 Noto/WQY 即成功；再跑一次 `python tests/check_server_image.py`，打开 `data/server_dashboard.jpg` 看中文是否正常。

## 4. 安装 Python 依赖 + 初始化数据

```bash
cd /opt/tmp-bot
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -U pip
pip install -r requirements.txt      # websockets / httpx / Pillow
```

数据文件齐全的话直接跳到第 5 步；缺底图时：

```bash
python bake_map.py all
```

- 需要联网，从 `map-cdn.krashnz.com` 下载约 1600 张瓦片，**约 1～2 分钟**（首次），
  生成 `data/map_bg_ets.jpg`（约 700 KB）、`data/map_bg_promods.jpg`（约 480 KB）、`map_meta_*.json`、`map_calib_*.json`。
- 前提：`data/locations_ets2.json`、`data/locations_promods.json`、`data/cities_eu.json` 已存在（不会自动下载）。
- 换机器/清缓存后重跑即可；`data/map_tiles/` 是下载缓存，可随时删。

## 5. 配置 `config.json`

`bot.py` 默认从**同目录**读取 `config.json`，不存在会自动生成默认文件。示例：

```json
{
  "ws_url": "ws://127.0.0.1:3001",
  "access_token": "",
  "prefixes": ["欧卡", "/欧卡"],
  "group_whitelist": [123456789],
  "private_chat": false,
  "game": "ETS2",
  "send_avatar": false,
  "cooldown_seconds": 3,
  "cache_seconds": 60,
  "request_timeout": 15,
  "max_servers": 0
}
```

- `ws_url`：协议端（SnowLuma/NapCat）的 OneBot v11 正向 WS 地址；同机默认 `ws://127.0.0.1:3001`。
- `access_token`：与协议端里设置的 token 完全一致；没设就留空。
- `group_whitelist`：**必填**，否则所有群都不回复（`[]` = 不回复任何群）。
- 私聊默认关闭；需要开就 `private_chat: true`。
- 程序只有发送限速（串行 + 0.35s 间隔），没有后台定时任务。

## 6. 启动协议端（QQ 侧）

三种常见做法，任选其一：

1. **SnowLuma（Windows 原方案）**
   - 从官方仓库 Releases 下载发布包，按官方 README 启动；
   - 在它的配置 / 管理界面里开启 **OneBot v11 WebSocket 服务**（默认端口 3001，HTTP 3000），设置 token；
   - 首次登录按提示扫码。
   - 若官方只提供 Windows 包：可以把 SnowLuma 留在 Windows 机器上，Linux 的 `ws_url` 填 `ws://<Windows IP>:3001`，并在 SnowLuma 允许远程连接、放行 3001 端口；或者改用下面两种 Linux 实现。
2. **NapCat**：官方支持 Linux/Docker，同样提供 OneBot v11 正向 WS，端口/token 对上即可。
3. **Lagrange.OneBot**：Linux 可跑（扫码登录），配置 SignServer 后开正向 WS。

> 本机器人只要求「OneBot v11 + 正向 WS + 数组消息格式」；协议端不限制具体实现。
> 端口改过就同步改 `config.json` 的 `ws_url`。
>
> SnowLuma 长时间运行后偶尔会出现 receive 路径过期 / 上报失效 / 内存上涨，可以每天凌晨自动重启一次协议端（机器人不用重启，会自动重连 WS）。Linux 版已内置脚本与 systemd timer，见下文 7.5 节与根目录 `README.md` 第 8 节。

## 7. 用 systemd 常驻

本包已附带 `deploy/tmp-bot.service`，`deploy/install.sh` 会自动把它装到 `/etc/systemd/system/` 并 enable；手动部署时按下面内容配置：

`/etc/systemd/system/tmp-bot.service`：

```ini
[Unit]
Description=TruckersMP QQ bot
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/tmp-bot
ExecStart=/opt/tmp-bot/.venv/bin/python bot.py
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
Environment=TZ=Asia/Shanghai

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now tmp-bot
sudo systemctl status tmp-bot
journalctl -u tmp-bot -f        # 看实时日志
```

## 7.5 SnowLuma 每日定时重启（可选）

如果 SnowLuma 需要每天重启一次（例如跑久了 receive 路径过期 / 上报失效），用 `deploy/` 里自带的脚本 + systemd timer 即可。
**它只重启 SnowLuma，不动 `tmp-bot.service`**；重启期间机器人 WS 会断线几秒，随后自动重连。不安装这个 timer 也不影响机器人运行。

| 文件（`deploy/`） | 作用 |
|---|---|
| `snowluma_restart.sh` | 核心脚本：确定 SnowLuma 安装目录 → 列出属于该目录的进程 → SIGTERM/等 8 秒/SIGKILL 确认退出 → 按顺序尝试原命令、launcher.sh、自带 node、SnowLuma 可执行文件、系统 node → 等 8 秒扫到新 PID 才算成功 |
| `snowluma-restart.service` / `snowluma-restart.timer` | 一次性服务 + 每天 `02:00` 触发的 timer 模板 |
| `install_snowluma_timer.sh` / `uninstall_snowluma_timer.sh` | 安装（写入 `/etc/systemd/system/`、enable、打印下次触发时间）/ 卸载 |
| `README.md` 第 8 节 | 完整说明（参数、退出码、托管器模式、cron 备用方案、测试、FAQ）；本功能不再单独放 README |
| `../tests/test_snowluma_restart.sh` | 离线回归测试（沙箱假进程，不碰真实 SnowLuma） |

**默认：脚本模式**（SnowLuma 是你手动 / `nohup` / launcher 启动的）：

```bash
cd /opt/tmp-bot
sudo bash deploy/snowluma_restart.sh --install-dir /opt/SnowLuma --dry-run   # 只写日志+打印：将结束哪些 PID、将用什么命令启动
sudo bash deploy/snowluma_restart.sh --install-dir /opt/SnowLuma            # 手动真实重启一次，退出码 0 且日志有「重启成功」即正常
sudo bash deploy/install_snowluma_timer.sh --install-dir /opt/SnowLuma      # 安装每天 02:00 的 timer（--at 04:30 可改时间）
```

**SnowLuma 本身是 systemd 服务时用托管器模式**（先 `systemctl list-units --all | grep -i snow` 查服务名）：
此时不要让脚本自己杀进程（systemd 的 `Restart=` 会立刻再拉起一份），而是让 systemd 来 restart：

```bash
sudo bash deploy/install_snowluma_timer.sh --service-unit snowluma.service --at 02:00
```

安装后验收：

```bash
systemctl list-timers --all --no-pager | grep -E 'NEXT|snowluma-restart.timer'   # NEXT 应为次日 02:00（本地时区）
sudo systemctl start snowluma-restart.service                                     # 立即触发一次（会重启 SnowLuma！）
systemctl status snowluma-restart.service --no-pager -l
sudo journalctl -u snowluma-restart.service -n 30 --no-pager
tail -n 30 /opt/tmp-bot/deploy/snowluma_restart.log
```

- 时间用**主机本地时区**：`timedatectl` 确认是 `Asia/Shanghai`；不是就先 `sudo timedatectl set-timezone Asia/Shanghai` 再重装/重启 timer。
- 脚本退出码：`0` 成功（或 dry-run）；`1` 旧进程没退出 / 没等到新进程 / 检测到托管器自动拉起；`2` 目录无效或参数错误；`3` 没有可用启动方式（旧进程已结束但新起不来）。
- 成功后会在 `deploy/` 生成 `snowluma_path.txt`（记安装目录，下次可不传 `--install-dir`）和 `snowluma_restart.log`；这两个是机器本地运行产物，不要提交或跨机拷贝。
- 没有 systemd 时可以用 cron：`0 2 * * * /opt/tmp-bot/deploy/snowluma_restart.sh --install-dir /opt/SnowLuma >> /opt/tmp-bot/deploy/snowluma_restart.log 2>&1`（细节见 `README.md` 第 8.5.1 节）。
- 卸载：`sudo bash deploy/uninstall_snowluma_timer.sh`（只删除 timer/service，不会删 SnowLuma、机器人或日志）。
- 详细参数、退出码表、常见问题（例如 systemd 托管导致「检测到已有 SnowLuma 进程在运行」）见根目录 `README.md` 第 8 节。

## 8. 验证清单

```bash
cd /opt/tmp-bot && . .venv/bin/activate
python bot.py --check          # 配置/接口/城市/底图 自检，应全部 OK
python tests/smoke_test.py     # 假协议端冒烟：收发、图片、白名单
python tests/check_format.py
python tests/check_online_image.py
python tests/check_server_image.py
python tests/check_traffic_bot.py
bash tests/test_snowluma_restart.sh   # SnowLuma 重启脚本离线回归（不需要 python/node，约 30–45 秒）
```

群里实际验证：发 `菜单`（出图）、`查询 1`（资料卡）、`服务器`（趋势图）、
`定位 <一个在线玩家 ID>`（位置图）；再检查 `data/` 下是否生成对应 jpg。

## 9. Linux 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| 图上中文全是方块 | 字体没适配：见第 3 步；`fc-list :lang=zh` 确认字体文件存在 |
| `Address already in use` / 一直重连 | 3001 被别的程序占用，或协议端 WS 没开；`ss -ltnp \| grep 3001` |
| 日志 `SQLITE_BUSY: database is locked` | 这是 **SnowLuma 自己的 SQLite** 被并发写抢占：确认只有一个 `bot.py`，重启协议端；本程序已串行限速发送；可在协议端配置里调大 `busy_timeout` |
| 头像显示首字母圆圈 | 原图下载失败（日志有「头像下载失败」）；检查到 `static.truckersmp.com` 的网络，程序会依次试原图/小图/代理 |
| `bake_map.py` 卡住/超时 | 瓦片 CDN 慢或被限流；重跑即可，已下载的瓦片会复用 `data/map_tiles/` |
| `Permission denied` 写图失败 | 运行用户对 `data/` 无写权限：`chown -R bot:bot /opt/tmp-bot` |
| 时间显示偏差 8 小时 | 服务器时区不是 Asia/Shanghai：`timedatectl set-timezone Asia/Shanghai` 后重启 |
| 图片发送失败/过大 | `loc_*.jpg` 约 100 KB、`heat_*.jpg` 约 700 KB，base64 后 1 MB 左右；确认协议端消息上限足够 |
| 内存偏高 | 2400px 底图渲染时约 100–200 MB；1 GB 内存足够，`free -m` 观察 |
| SnowLuma 跑久了 receive 路径过期 / 上报失效 | 可选方案：每日 02:00 自动重启 SnowLuma，见 7.5 节；机器人不用重启（WS 自动重连） |
| `snowluma_restart.sh` 报「未找到 SnowLuma 目录」/ 退出码 2 | `--install-dir` 要指向含 `index.mjs` 的 SnowLuma 安装目录（不是它的上级）；可先看 `ls /opt/SnowLuma` |
| `snowluma_restart.sh` 报「找不到可用的启动方式」/ 退出码 3 | 旧进程已结束但新进程起不来；看 `deploy/snowluma_restart.log.stdout`（常见：自带 node 无执行权限、目录/依赖不对） |
| 定时重启后日志出现「检测到已有 SnowLuma 进程在运行…可能由 systemd/pm2 等托管器自动拉起」 | SnowLuma 是被托管器启动的：改用 `install_snowluma_timer.sh --service-unit snowluma.service`，不要用脚本模式 |
| `systemctl list-timers` 里没有 `snowluma-restart.timer` | 安装脚本是否成功执行？`systemctl status snowluma-restart.timer` 看错误；重跑 7.5 的安装命令 |

## 10. 迁移检查清单

- [ ] Python 3.10+ / venv / `pip install -r requirements.txt`
- [x] `fonts-noto-cjk` 已装（部署包字体已适配）
- [ ] `data/` 必需的 10 个文件已就位（或跑过 `bake_map.py all`）
- [ ] `config.json` 的 `ws_url`、`access_token`、`group_whitelist` 正确
- [ ] 协议端 OneBot v11 正向 WS 可连（`python bot.py --check` 通过）
- [ ] 时区 Asia/Shanghai
- [ ] systemd 服务已启用，重启机器后自动恢复
- [ ] 群里 5 个命令（菜单/查询/服务器/路况s1/定位）各验证一次
- [ ] （可选，需要每日重启 SnowLuma 时）`sudo bash deploy/snowluma_restart.sh --install-dir /opt/SnowLuma --dry-run` 只列出目标进程；手动真实重启退出码 0
- [ ] （可选）已安装每日定时重启：`systemctl list-timers --all | grep snowluma-restart.timer` 有 NEXT；`tail deploy/snowluma_restart.log` 有当天「重启成功」；若 SnowLuma 由 systemd 管理则用的是 `--service-unit` 模式
- [ ] 旧机 `data/bindings.json` 如需保留，单独拷到新机 `data/`
