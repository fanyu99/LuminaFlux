# LuminaFlux

轻量级 Windows 桌面灵动岛 / 媒体控制浮窗，基于 **Python + pywebview + 事件驱动 Windows SMTC + WebGL2**。

## 效果演示

### 胶囊态（灵动岛）
![LuminaFlux 胶囊态演示](docs/demos/demo-pill.webp)

### 卡片态与桌面悬浮效果
| 展开卡片与同步滚动歌词 | 桌面悬浮效果 |
| :---: | :---: |
| ![LuminaFlux 卡片态与滚动歌词演示](docs/demos/demo-card-lyrics.webp) | ![LuminaFlux 桌面悬浮效果演示](docs/demos/demo-desktop-card.webp) |

## 核心特性
- **真透明无边框置顶浮窗**：默认以「灵动岛胶囊态」停靠在屏幕顶部居中，悬停约 0.35s 展开为卡片态，移出约 2.5s 自动收起，支持图钉固定与贴边迷你球。
- **低延迟事件驱动 SMTC**：常驻单一后台 SMTC 会话监听，毫秒级推送歌名、歌手、专辑、真实专辑封面、播放进度与状态，消除状态回退和高延迟。
- **多音源支持**：自动跟随正在播放的媒体（QQ音乐、Edge/Chrome 网页、Spotify 等），支持手动锁定音源与「一键打开当前媒体主窗口」。
- **实时同步滚动歌词**：自动匹配 QQ音乐歌词（附 LRCLIB / 网易云兜底）并本地缓存，仅在胶囊态（单行）和展开卡片态（单行 + 可展开滚动面板）展示。
- **瓶中水方向晃动与动态系统主题**：水体高度默认控制在底部 22%（不遮挡进度条），拖拽加速与松手急停时按惯性真实晃动；自动同步 Windows 深/浅色模式与主题强调色。
- **系统托盘与轻量外观设置**：右键托盘或点击卡片右上角齿轮，可调节透明度、毛玻璃模糊度（强制 ≥ 1px）、水面高度、水波弹性、开机自启与位置重置。

## 运行方式 (Windows 10 / 11)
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
