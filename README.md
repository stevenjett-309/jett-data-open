# JETT DATA

可离线使用的多运动比赛记录与数据生成桌面软件。支持篮球、足球、排球、羽毛球、乒乓球和网球，提供比赛预览、专项统计图表、报告和视频集锦。篮球保留个人记录、双队对抗和多队轮转。

**[下载 Windows 11 x64 预览版（含本地 AI）](https://github.com/stevenjett-309/jett-data-open/releases/download/v1.1.1/JETT-DATA-1.1.1-Windows-x64-Setup.exe) · [下载 macOS Apple 芯片版（含本地 AI）](https://github.com/stevenjett-309/jett-data-open/releases/download/v1.1.2/JETT-DATA-1.1.2-macOS-AppleSilicon.dmg)**

[录像追踪与战术复盘](docs/analytics-ball-tracking.md) · [六项运动的记录方式](docs/multisport.md)

## 安装

### Windows 11 x64 · 1.1.1

下载并运行 JETT-DATA-1.1.1-Windows-x64-Setup.exe。已有 1.1.0 的用户请先退出 JETT DATA，安装到原目录。无需卸载、迁移比赛或重新导入录像。

安装包内含 Python、Node.js、WebView2、图表和视频工具，以及 NanoDet、OpenCV 与 ONNX Runtime DirectML。安装和本地识别可离线完成。应用未签名，Windows 可能提示未知发布者。可在 PowerShell 中核对[发布页](https://github.com/stevenjett-309/jett-data-open/releases/tag/v1.1.1)的 SHA-256。

~~~powershell
Get-FileHash .\JETT-DATA-1.1.1-Windows-x64-Setup.exe -Algorithm SHA256
~~~

### macOS 14 及以上 · Apple 芯片 · 1.1.2

1. 从 [Mac 版发布页](https://github.com/stevenjett-309/jett-data-open/releases/tag/v1.1.2) 下载 DMG，预留 3 GB 空间。请先退出旧版。
2. 打开磁盘映像，将 JETT DATA 拖入 Applications。升级只需替换应用，比赛、录像、偏好和旧版运行环境留在原处。
3. 推出磁盘映像，从“应用程序”启动。首次启动自动校验和展开内置组件，无需联网、额外安装 Python 或运行终端命令。

本版包含 Python 3.12、Node.js、Playwright、Chromium 无头浏览器、FFmpeg、FFprobe、NanoDet、OpenCV 和 ONNX Runtime。组件位于应用支持目录的 `runtime-offline-1.1.2`，不写入比赛目录。

安装包使用本地签名，未经 Apple 公证。可运行 `shasum -a 256 JETT-DATA-1.1.2-macOS-AppleSilicon.dmg`，与发布页的校验值核对。[旧版下载](https://github.com/stevenjett-309/jett-data-open/releases/tag/v1.1.0)

## 录像分析

Mac 1.1.2 和 Windows 1.1.1 均内置本地识别，无需密钥。Mac 自动加速可使用 CoreML，Windows 可使用 DirectML。两端均支持 CPU。

在“AI 数据分析”中选择带录像的比赛，进入“数据采集”，截取固定机位片段，校准球场后开始识别。篮球勾选“追踪球”并使用高档，检测到连续的运球或传球时，可在“战术复盘”中按“录像动作”跳到对应时刻。推测动作只用于回看，不会写入比赛统计。

- [篮球操作与识别边界](docs/analytics-phase2.md) · [足球、排球识别](docs/analytics-sports-tracking.md)
- [云端解读](docs/analytics-phase3.md) 需自行配置服务商密钥。只在你预览材料、主动确认后发送，服务商可能收费。

## 项目目录

```text
JETT篮球数据系统.html     记录界面与桌面桥接
assets/                  界面脚本、品牌和图表资源
src/                     统计、时间映射、图表和视频生成
native/macos/            原生窗口、图标、配置与打包入口
templates/               图表与报告模板
tests/                   回归测试
examples/demo_report/    完整首发名单与虚构比赛事件
matches/demo_phase1/     测试样本
desktop_app.py           本地桌面服务
main.py                  数据生成入口
```

## 比赛文件

视频文件夹与比赛名称分别设置。录像保持原位置，比赛数据默认存入 `~/Documents/JETT比赛数据/`；兼容从旧比赛文件夹导入数据。

在比赛库、记录页或数据预览中打开“比赛文件”，可查看完整 CSV 和 JSON、核对条件、下载文件及打开实际保存文件夹。新比赛保留创建条件用于核对。

图表可独立生成、预览和下载，无需录像。视频集锦需要有效的视频关联。比赛时长明确时使用设置的时长；不确定时可选择按录像时长计算。

勾选图片后点“下载所选”，再选保存位置。单张 PNG 直接放入所选位置，多张 PNG 一起放入新建的 `JETT_图表_…` 文件夹。保存后可在下载栏点“打开文件夹”。选择 ZIP 时，压缩包内保留分类目录。

运行环境保存在 `~/Library/Application Support/JETT篮球桌面软件/`，不属于源码仓库。真实比赛、录像、缓存和构建结果不会进入 Git。

## 现场记录

1. 在比赛录入页点“现场记录”。使用本机摄像头或采集卡时，点“读取设备”并选定设备，按需选择音频输入。也可以在“网络直播”里粘贴设备或平台提供的 RTSP、RTMP 或 HTTP(S) 视频流直链，例如 HLS 的 `.m3u8` 地址。网页链接无法直接播放。
2. 点“开始录像”，等待画面出现。摄像头直连无需对外推流。录像启动和比赛计时是两个操作，篮球比赛还需在开球时开始计时，按提示确认本节起点。
3. 需要补记时，点“回退 10 秒”或拖动进度条。暂停、回看时录像继续写入，事件按播放器当前画面定位。点“回到现场”恢复正常速度并跳到最新画面。编码和网络传输会有几秒延迟。
4. 点“停止录像”，确认“录像已保存”后再离开比赛。MP4 保存在本场比赛的 `videos/现场_*.mp4`，可继续回放和制作集锦。长时间录制前请检查磁盘空间并保持电脑唤醒。

### 手机在球场，电脑在家

1. 电脑打开本场比赛，在录入页选择“现场记录 → 远程机位 → 生成配对链接”。将链接私发给现场拍摄者，或让对方扫码。链接 10 分钟内有效，仅限一部手机配对。等待期间可以取消。
2. 现场人员用 Safari 或 Chrome 打开完整链接，横放手机，选择摄像头和是否录音，点“开始拍摄”。保持网页在前台，避免锁屏，建议接电。电脑保持唤醒，等画面出现后开始比赛计时和录入。
3. 电脑显示“手机直连”时，视频通过 WebRTC 在两端传输。双方通过 Cloudflare STUN 协助建立连接，配对信息通过所选通道交换。无法直连时，视频会通过所选通道中转。仅使用信任的中转服务，持有链接的人可以抢先连接。手机页没有查看比赛库或下载录像的接口。
4. 断网时手机会短暂缓存并重传，缓冲最多 12 MiB。约 30 秒收不到数据时，电脑停止接收并保留已写入的录像。先在手机点“停止拍摄”，等传送完成，电脑会自动收尾。电脑直接停止时，只能保存已送达的片段。

**连接通道** 默认使用 [localhost.run](https://localhost.run/docs/free-tier)，调用系统 OpenSSH 的匿名模式，独立保存主机记录，不使用个人密钥。免费通道共享带宽，地址可能变化。[Cloudflare Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) 仅供试用，可能限流。首次选用该通道时，如系统没有 cloudflared，桌面端会下载并校验固定版本的官方工具。通道只在主动生成配对链接后启动，退出或停止后关闭。建议赛前在实际网络测试一段，重要比赛另留本地备份。

**专用通道** 已有独立 HTTPS 域名和反向代理时，可在 JETT DATA 支持目录（macOS 为 `~/Library/Application Support/JETT篮球桌面软件/`）新增 `remote-camera.json`。例如 `{"url":"https://camera.example.com","port":18766}`。将该独立域名反向代理至同一台电脑的 `http://127.0.0.1:18766`，保留 Origin、X-JETT-* 和 Content-Length 请求头，并允许 4 MiB 请求体。重新打开录入页选择“专用通道”。仅代理独立手机入口，禁止把桌面服务 8765 端口暴露到公网。

## 从源码运行

建议在独立环境中使用 Python 3.12、Node.js 22 和 npm。图表需要 Playwright 的 Chromium 浏览器。

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
npm install
npx playwright install chromium
python3 -m unittest discover -s tests
python3 desktop_app.py
```

用一节虚构的比赛生成 Excel 和图表。先把样本复制到源码目录外，报告会保存在副本中。

```sh
demo_dir="$(mktemp -d)"
cp -R examples/demo_report "$demo_dir/demo"
python3 main.py --match "$demo_dir/demo" --images
```

本地识别安装与校验见[环境说明](docs/analytics-phase2.md#启动与环境)。

## 构建安装包

在 macOS 14 或以上的 Apple 芯片 Mac 上安装 Xcode 命令行工具，在干净的源码目录运行以下命令。构建时需要联网下载依赖。安装包用户可离线完成安装和本地识别。

```sh
python3 native/macos/build_dmg.py
python3 native/macos/verify_dmg.py build/macOS/JETT-DATA-1.1.2-macOS-AppleSilicon.dmg
```

输出位于 `build/macOS/`，包括应用压缩包、磁盘映像和 SHA-256 校验文件。脚本不会安装应用或覆盖已有构建产物。

Windows 11 x64 安装包的构建和测试方法见 [Windows 说明](native/windows/README.md)。[Windows 1.1.1 对应源码](https://github.com/stevenjett-309/jett-data-open/tree/v1.1.1)包含此次发布使用的构建脚本。

## 开源许可

JETT DATA 按 [GNU GPL 第 3 版](LICENSE) 发布（GPL-3.0-only），不提供担保。项目内使用的第三方组件保留各自的许可证，详见 [NOTICE.md](NOTICE.md)。
