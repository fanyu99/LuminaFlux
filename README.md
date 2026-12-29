# LuminaFlux

轻量级 Windows 桌面灵动岛 / 媒体控制浮窗，基于 **Python + pywebview + 事件驱动 Windows SMTC + WebGL2**。

## 效果演示

### 桌面动态演示
![LuminaFlux 桌面动态演示](docs/demos/demo-desktop.webp)

### 胶囊态（灵动岛）
![LuminaFlux 胶囊态演示](docs/demos/demo-pill.webp)

### 展开卡片与同步滚动歌词
![LuminaFlux 卡片态与滚动歌词演示](docs/demos/demo-card-lyrics.webp)

## 核心特性
- **真透明无边框置顶浮窗与反重力动效**：基于 `Windows.UI.Composition` 实现抗锯齿圆角高斯模糊，支持「胶囊态 / 展开卡片态 / 贴边迷你球」三种形态，默认顶部居中停靠，悬停自动展开、图钉固定与反重力 3D 悬浮倾斜动效（可开关）。
- **低延迟事件驱动 SMTC**：常驻单一后台 SMTC 会话监听，毫秒级推送歌名、歌手、专辑、真实专辑封面、播放进度与状态，消除状态回退与高延迟。
- **多音源支持**：自动跟随正在播放的媒体（QQ音乐、Edge/Chrome 网页、Spotify 等），支持手动锁定音源及「一键打开 / 最小化当前媒体主窗口」。
- **实时同步滚动歌词**：自动匹配 QQ音乐歌词（附 LRCLIB / 网易云兜底）并本地缓存，在胶囊态（单行）和展开卡片态（单行 + 可展开滚动面板）展示。
- **Liquid Glass 液态玻璃动态背景**：提供「霓虹熔岩 / 自适应动态调整（跟随封面） / Windows 系统主题配色」三模式主题，支持调节液态玻璃不透明度、毛玻璃模糊度（≥ 1px）、流体流速、玻璃折射深度、棱镜色散强度、高光泽镜面反射与磨砂雾化质感。
- **自定义背景底图与 ROI 裁剪**：支持「无底图 / 自定义图片 / 跟随封面」三种模式，可为胶囊态与卡片态独立拖拽缩放显示区域（ROI）并单独调节底图不透明度。
- **系统托盘与便捷设置**：右键托盘可快速显示/隐藏、切换形态、打开外观设置、重启 LuminaFlux、开机自动启动与重置位置到顶部居中。

## 运行方式 (Windows 10 / 11)
### 方式一：直接运行发行版
前往本仓库的 [Releases](https://github.com/fanyu99/LuminaFlux/releases/latest) 页面下载最新的 `LuminaFlux.exe` 双击即可运行。

### 方式二：从源码运行
1. 确保已安装依赖（推荐使用 `.venv`）：
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. 双击 `start_windows.bat` 无黑框后台启动，或在终端运行：
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```

## 开源协议
本项目基于 [MIT License](LICENSE) 开源。
