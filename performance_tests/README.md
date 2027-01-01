# LuminaFlux 性能对照测试

测试通过真实 WinForms、WebView2 和原生玻璃背景运行应用。媒体状态与歌词采用固定离线数据，每秒推送一次状态，歌词包含 301 行生成的测试文字。基线来自指定 Git 提交，优化版使用当前工作目录。

本次性能分支的独立工作副本放在 performance_tests/optimized。当该副本存在时，本目录脚本自动以它作为优化版，也可以通过 compare.py 的 --optimized-source 参数指定目标。正常检出性能分支后，脚本测试所在仓库。

## 执行检查

在项目根目录的 PowerShell 中执行以下命令。

    ./.venv/Scripts/python.exe -B -m unittest discover -s performance_tests -p "test_*.py" -v
    node --test performance_tests/test_renderer.cjs

## 运行对照

    ./.venv/Scripts/python.exe -B performance_tests/compare.py --seconds 10 --rounds 2 --baseline-ref main

两轮按基线、优化、优化、基线的顺序执行。每个场景先预热 2 秒，再采样指定时长。测试依次覆盖暂停胶囊、播放胶囊、展开歌词卡片、迷你球、托盘隐藏和恢复显示。程序为每个实例使用独立页面服务端口，并验证返回的绘制源码与目标版本一致。

首次运行会将当时的外观设置保存在 results/fixture-config.json，后续两版使用这份固定设置。测试期间临时开启固定展开、关闭鼠标悬停自动展开，保证场景稳定。用户的配置文件和正式运行实例继续由用户控制。

如需更换外观测试条件，可编辑 results/fixture-config.json 后重新执行整组对照。基线精确提交和优化源码校验值记录在 results/comparison.json。运行期间修改优化源码会让对照停止，需待修改完成后重新运行。

## 体验本次优化版

在当前项目根目录执行以下命令，可以启动独立工作副本中的应用。

    ./.venv/Scripts/python.exe performance_tests/optimized/main.py

启动前请通过托盘退出正在运行的 LuminaFlux。应用当前的页面服务使用固定端口，同时运行两个普通实例会使后启动的实例读取到先启动实例的前端文件。本目录的自动对照使用独立端口运行。

## 歌词缓存容量与内存

当前内存缓存上限为 32 首，使用最近访问优先保留的 LRU 策略。

    ./.venv/Scripts/python.exe -B performance_tests/measure_cache.py --source performance_tests/baseline --label baseline
    ./.venv/Scripts/python.exe -B performance_tests/measure_cache.py --label optimized

使用 400 首、每首 120 行的生成歌词，通过真实缓存加载流程测量 Python 分配内存。结果仅表示这组测试数据下的歌词缓存分配，整应用占用请查看窗口对照结果。

### QQ 音乐 50 首在线验收

测试从 QQ 音乐本地歌词缓存的文件名提取歌名、歌手、专辑和时长，缓存正文保持只读，不解密或改写。测试随后使用发布版 QQ 音乐查询流程逐首请求歌曲 ID 和同步歌词，检查 50 首全部返回带时间戳的歌词，时间戳递增且没有明显超过歌曲时长。该在线测试只在显式允许未确认授权适配器时运行。

```powershell
$env:RUN_LYRICS_50_ACCEPTANCE = "1"
$env:LUMINAFLUX_ALLOW_UNOFFICIAL_PROVIDERS = "1"
$env:LUMINAFLUX_LYRICS_PROVIDERS = "qqmusic,lrclib"
& .\.venv\Scripts\python.exe -B -m unittest -v performance_tests.test_lyrics_cache.LyricsSearchTests.test_qq_music_cache_has_50_queryable_synced_lyrics
```

可以通过 `QQ_MUSIC_LYRIC_CACHE_DIR` 指定另一份 QQ 音乐歌词缓存目录。该验收会遵守 QQ 音乐来源的单请求间隔，遇到限流时停止继续请求并由测试报告失败。

## 结果位置

- baseline/ 保存基线源码快照。
- runtime/ 保存测试实例的浏览器配置及临时数据。
- results/ 保存逐次采样、检查结果、静态界面截图、缓存内存数据和汇总。
- REPORT.md 记录本轮实测结果及验证边界。

上述生成目录已加入本测试目录的忽略规则。

## 指标含义与验证范围

CPU 按整机逻辑处理器数量归一化，包含测试主进程及全部存活子进程。物理内存优先查看 private_working_set_mean_mib，它通过 PROCESS_MEMORY_COUNTERS_EX2 的 PrivateWorkingSetSize 记录进程独占驻留页面，进程组相加可避免共享页面重复计数。working_set_mean_mib 表示各进程总工作集相加，包含共享页重复计算。private_commit_mean_mib 表示专用提交内存，其中部分页面可能已换出。

和任务管理器核对时，需要对齐同一时刻、列名、进程分组范围及运行状态。原始总工作集相加不能直接当作任务管理器显示的应用物理内存。CPU 采用进程累计时间差，采样期间退出的进程可能漏计，持续运行的渲染场景还应结合进程数量检查。

帧间隔来自实际液态绘制回调，可检查持续绘制节奏。它和屏幕最终呈现帧率分别记录理解。截图时单独固定液态时间并停止 CSS 动画，以便比较可见元素。截图覆盖网页内容，原生玻璃模糊、拖动手感和主观流畅度需要实际体验验收。

基线与优化版使用相同的观测代码。正式对照采用短时顺序运行，系统负载、浏览器缓存和内存分配器会产生波动。真实音乐软件的事件频率、联网歌词请求、GPU 引擎占用与长期运行仍需追加场景验证。
