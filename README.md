# 耀感灯控 · Yaogan Lighting Studio

Windows 键盘灯效工作台。用图形面板调灯，也可以让 AI 通过本地 JSON 命令行控制。

**[下载 v2.0.0 · Windows x64](https://github.com/Yaolo86/yaogan-lighting-studio/releases/download/v2.0.0/Yaogan-Lighting-Studio-v2.0.0-Windows-x64.zip)** · [全部版本](https://github.com/Yaolo86/yaogan-lighting-studio/releases) · [AI 接口与示例](AI-API.md)

完整解压，双击 **Yaogan-Lighting.exe**。需要 Microsoft Edge WebView2 Runtime，无需安装 Python。请保留同目录的后台程序和 YaoganCtl.exe。包未签名。名称以 MADE90 开头的小包仅用于旧版自动升级。

![耀感灯控 2.0，MADE90 离线效果试播](https://raw.githubusercontent.com/Yaolo86/yaogan-lighting-studio/v2.0.0/docs/studio-v2.png)

## 选哪种连接方式

| 键盘或通道 | 连接方法 | 支持的功能与验证范围 |
|---|---|---|
| Logitech G610 | USB，原生面板 | 逐键白光、底光、G 标和媒体键。本机已读取实时灯光帧 |
| MelGeek MADE90 PW-2.4G | 配对接收器，原生面板 | RGB 渐变与顶部灯带。原版有实机记录，v2 本轮验证了离线面板 |
| Windows 动态照明 | Windows 11 启用动态照明，并允许应用控制兼容的 LampArray 键盘 | 常亮、呼吸、流光、音乐、键鼠。实测系统枚举，输出用模拟灯阵列验证 |
| OpenRGB | 在本机启动 SDK Server，端口 6742。键盘需支持逐灯控制 | 同上，流光按 LED 顺序。已用模拟 SDK 服务验证打包版的发帧、切换和停止 |
| QMK / VIA | 仅支持 VIA 协议 12 或 13，标准 RGB Matrix 或 RGBLight 通道，预先打开背光 | 临时整板常亮、亮度、颜色。模拟 HID 验证，未刷写固件。只支持 QMK 或仅有 Raw HID 不代表兼容 |

原生面板自动检测已知型号，可试播并选择专注、游戏、律动或夜间。每个型号单独保存，试播时修改参数也会保存。关闭面板后后台继续运行，选择对应型号可停止。

其他键盘点 **通用设备 → 重新检测**。选择一把键盘，再点「应用并启动」。通用设备一次启用一把，切换前先停止。键鼠模式响应系统键盘和鼠标，音乐模式分析默认播放设备，均控制整板亮度。输出取决于灯珠布局、驱动和系统权限。遇到重复设备优先使用原生面板。不要让多个程序同时写同一把键盘。VIA 候选需自行确认固件类型，关闭其他 VIA 客户端，启动时才会探测标准协议。正常停止时尝试恢复之前的模式与颜色，异常断开可能需重新选择原灯效。

## 安装与更新

便携版可直接运行。可选运行 Install-or-Update.cmd 安装到当前用户目录并创建开始菜单快捷方式。首次安装不会自动开启登录启动。原生面板左下角可按型号开关。旧版安装路径与配置保留，运行「Check for updates」通过 GitHub 摘要校验并升级。更新前建议先在面板停止灯效，退出旧窗口，避免继续使用旧后台。Stop.cmd 仅适用于 MADE90。

## AI 接入

~~~powershell
.\YaoganCtl.exe devices
.\YaoganCtl.exe schema
.\YaoganCtl.exe status g610
'{"action":"set","device":"g610","values":{"brightness":45}}' | .\YaoganCtl.exe -
~~~

AI 可用 devices、schema、get、set、start、status、stop。启动是异步操作，执行后再查状态。详见 [AI-API.md](AI-API.md)。旧版 made90ctl 仍随包提供。

## 本地构建

在 Windows x64 Python 3.12 虚拟环境下执行 build.cmd。已安装 requirements.txt 与 PyInstaller 6.22.3 时可直接运行 build-studio.cmd。脚本先运行测试，再在 dist 中生成便携包、SHA-256 和旧版升级桥接包。测试使用模拟设备和本地回环服务，不操作实际键盘。

- backend/lighting_studio.py 负责原生设备路由，backend/studio/ 提供共享界面。
- backend/lighting_devices.py 负责通用协议与候选识别，lighting_worker.py 负责后台生命周期，yaoganctl.py 提供命令行。
- [MADE90 旧版详细说明](https://github.com/Yaolo86/yaogan-lighting-studio/blob/v1.2.2/README.md) 和 [v1.2.2 下载](https://github.com/Yaolo86/yaogan-lighting-studio/releases/tag/v1.2.2)。

基于 Bobboom0921/MelGeek-Reactive-RGB 的 HID 灯控实现（提交 969211e），沿用 GNU GPL v3。参见 LICENSE 和 THIRD_PARTY_NOTICES.md。本项目与设备厂商无官方关联。
