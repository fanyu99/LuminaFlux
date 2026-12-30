# Liquid Glass 页面设计规范

适用于桌面媒体浮窗和网页媒体组件。组件包含胶囊、展开卡片、贴边迷你球三种形态，以及音源选择、同步歌词、外观设置、背景裁剪、状态提示和桌面托盘。参考实现使用原生 HTML、CSS 和 JavaScript，便于移植到 WebView、网页或组件框架。

## 1. 视觉与布局

### 材质

| 层级 | 职责 | 实现 |
| --- | --- | --- |
| L1 环境光 | 提供主体色彩和空间感 | 深色画布使用低明度 Base 搭配 Primary、Secondary 两片光场和 Accent 焦散高光。浅色画布使用粉、紫、蓝柔光。背景图片、CSS 光场和 WebGL 都位于内容之下。 |
| L2 玻璃壳 | 分隔浮窗、面板和环境 | 半透明色幕或乳白渐变加雾化。上沿较亮、下沿较暗。145° 斜向反射置于边缘，透明度低于主内容，且不接收指针事件。 |
| L3 触感控件 | 强调主按钮、开关拨片和滑块圆点 | 乳白到浅色渐变、顶部内高光和底部阴影形成凸面。普通按钮用较薄的表面，主操作才使用完整高光。 |

网页可通过 `backdrop-filter` 模糊同一页面里的背后内容。使用不透明回退色，以支持关闭透明效果或缺少滤镜的环境。桌面透明窗口由宿主完成窗口透明与桌面合成，界面层负责自己的色幕、玻璃边缘和前景。桌面背景明暗不可预测时，在标题和操作区后增加局部色幕，或提高面板自身遮蔽。 [2] [4]

### 色彩

| 色彩角色 | 深色流体 | 浅色空气 |
| --- | --- | --- |
| 背景画布 | `#05050a`，可扩展至 `#0b0d17` | `#fff0f5`，叠柔和粉紫蓝光 |
| 玻璃背景 | `rgba(12, 15, 26, .68)` 起，视实际合成结果加深 | 乳白渐变，局部采用 `rgba(255, 249, 253, .88)` 托住文字 |
| 主文字 | `#f8fafc` | `#61304f` |
| 次文字 | `#d4d9e5` | `#6b536a` |
| 高光描边 | 白色约 `14%–22%` | 白色约 `85%–96%` |
| 静态强调色 | 主色 `#0ad9fa`，副色 `#eb2ee0`，焦散 `#9b85ff` | 主色 `#ff8ab4`，副色 `#b8d0ff`，焦散 `#d6b5ff` |

- 配色方案与明暗主题是独立状态。配色提供「霓虹熔岩」「跟随封面」「系统主题」，明暗提供「跟随系统」「深色」「浅色」。网页的跟随系统可读取 `prefers-color-scheme`，带主题接口的桌面宿主可另行提供强调色。
- 动态配色分四路。Base 管环境底，Primary 管主要光场和进度强调，Secondary 管补色，Accent 管局部反射。文字使用稳定的主题变量。边界、选中态和错误态需要文字、形状或等效符号。
- 封面取色先缩至约 48 × 48 样本，剔除半透明像素和 HSL 明度低于 8%、高于 94% 的像素，按色相聚类并优先取较饱和的样本。主色饱和度可限定为 68%–98%，副色为 65%–96%，深色 Base 的 HSL 明度可设为 6.5%。单色、读图失败和封面缺失时使用内置配色。浅色用偏低饱和的光场和浅色 Base，并保留深色文字。
- HSL 明度用于取色和控制视觉风格。对比度用最终合成颜色的相对亮度验收。按 WCAG 2.2 AA 检查普通文字 4.5∶1、大文本 3∶1，以及识别控件或状态必需的视觉信息 3∶1。应覆盖最亮光场、最暗背景、不同封面、焦点和选中态。 [1]

### 尺寸与排版

| 元素 | 舒适规格 | 布局规则 |
| --- | --- | --- |
| 胶囊 | 440 × 76 px，圆角 38 px | 44 px 圆形封面。文字占剩余宽度、单行省略，两个操作目标优先保留。 |
| 展开卡片 | 460 px 宽，基础高度约 230 px，圆角 36 px | 高度由内容决定，歌词与设置各自滚动。64 px 封面，正文内边距 14–16 px。 |
| 贴边迷你球 | 60 × 60 px，圆角 30 px | 约 40 px 封面，外围保留进度环和边界，整球是一个按钮。 |
| 内部面板 | 圆角 16–24 px | 同心嵌套可采用「外圆角减内缩距离」，按相邻边界视觉检查。 |
| 控件 | 圆形、胶囊或 12 px 圆角 | 参考实现采用至少 40 px 的常用操作目标，粗指针采用至少 44 px。紧凑模式也需满足目标尺寸或间距相应标准。 [1] |

中文优先用系统 UI 字体，英文可用 Inter。歌名 14–16 px、字重 650–700，辅助内容 12–13 px。时间与参数读数使用 `font-variant-numeric: tabular-nums`，需要固定字符宽度时再用等宽字体。容器保留可选文本，长歌名在紧凑区省略，在展开区允许折行。

网页壳体宽度受视口限制，至少保留 12 px 边距。窄屏下把卡片头部分成音源和工具两行，分段表单可自动换行。视口高度不足时允许页面滚动。桌面外层窗口预留适量阴影区与动画净空，在 DPI、工作区或形态变化时重算窗口边界。

## 2. 界面与交互

### 胶囊

- 从左至右是封面或占位、歌名与单行副文本、播放活动指示、播放键和收束键。文字区也是显式展开入口，可用键盘或触屏激活。
- 有当前歌词就显示当前行。间奏、尚未同步或没有歌词时，副文本回退为歌手或音源。媒体断开时给出短提示，并禁用播放键。
- 悬停自动展开可作为可关闭选项。细指针停留约 800 ms 后展开，离开前取消计时。使用键盘和触屏可直接点展开入口。

### 展开卡片

- 顶部放音源选择、图钉、设置、收起及迷你球。桌面拖动只从把手或空白标题区开始，播放键、歌词、滑块与设置滚动区各自接管指针。网页的把手可以省略。
- 主体放封面、歌名、歌手或专辑和当前行。下方顺序为可展开歌词、进度、时间和控制栏。
- 进度有只读与可拖动两种状态。音源报告支持定位，且总时长有效时启用滑块。拖动预览本地位置，提交后以媒体源回传为准。未知时长使用占位时间，控件能力变化时取消未提交的拖动。来源支持可发现的宿主窗口时露出打开入口。
- 移出约 2.5 s 后可自动收回胶囊。图钉固定、设置或音源面板打开、键盘焦点留在卡片里、指针拖动或操作进行中时保留卡片。三种形态切换时把失效的焦点移到新形态的主要操作上。

### 音源选择

- 从工具区打开折叠面板。第一项「自动跟随」，后续每项展示应用名、标题和播放状态。单选表示是否锁定某个源。没有可选会话时保留空态与自动跟随入口。
- 提交成功后关闭并恢复触发键焦点。失败时维持原选项，保留重试入口。紧凑组件每次可以只展开一个辅助面板，避免在小窗口中遮住媒体控件。使用原生单选组，方向键可在组内选择。选项变化与实际提交可分别处理。

### 同步歌词

- 胶囊和卡片各显示一行，卡片可展开约 120–160 px 高的独立滚动区，迷你球只展示播放状态。歌词状态包括等待播放、正在同步、暂无歌词和已同步。
- 用当前曲目 ID 或稳定曲目键校验结果，丢弃已切走歌曲的异步返回。按时间排序，用播放位置查找最后一个开始时间小于等于当前位置的有效行。首句前及无数据时回退为媒体信息。
- 活动行加粗并标记 `aria-current`。自动跟随只改面板自身的滚动位置。用户手动滚动后暂停跟随，并提供「回到当前歌词」。歌词刷新和进度变化每帧都不进入播报区。

### 贴边迷你球

- 整球单击或回车恢复卡片。环状进度围绕封面，断开或未知时长只保留底环。播放时可轻微旋转、显示三段节奏提示，暂停时冻结。
- Windows 宿主拖动结束时，根据当前工作区选择距离最小的边，沿该边夹住另一坐标，保留约 6 px 可见边距。跨屏时使用目标显示器的工作区。网页默认放在组件区域右侧，页级悬浮实现可使用 `position: fixed` 加安全区间距。

### 外观设置

- 入口下方按「配色」「背景」「光学」「行为」排列。最上方四个色块预览当前光场。设置主体单独滚动，使用有标签的原生下拉、滑块、复选框和单选组。表单输入立即预览，稳定提交后写入设置。
- 背景来源为无底图、跟随封面、自定义图片。图片取消选择时保留已生效状态，加载失败时给出反馈，清除后保留独立的配色设置。文件选择由宿主或浏览器的文件输入完成。
- 底图和液态层分别控制不透明度，文字区底幕独立。关闭液态动态时保留静态材质。情感开关可用凹/凸弧度和腮红表示状态，实际选中状态由原生控件暴露。
- 反重力动效、悬停自动展开和图钉属于行为状态。设置键、方向键和焦点路径需独立于悬停。开机自启、重置桌面位置仅在有对应能力的宿主出现，按平台实际返回值更新。

| 项目 | 默认 | 范围或步长 |
| --- | --- | --- |
| 底图不透明度 | 45% | 0–100%，1% |
| 液态层不透明度 | 78% | 0–100%，1% |
| 模糊 | 18 px | 1–22 px，0.5 px。原生合成可用宿主适用的范围和换算。 |
| 流速 | 0.55 | 0.05–1.80，0.05 |
| 折射 | 0.65 | 0.10–1.50，0.05 |
| 色散 | 0.80 | 0–2.00，0.05 |
| 光泽 | 1.15 | 0.20–2.00，0.05 |
| 磨砂 | 0.28 | 0–0.80，0.02 |

### 背景裁剪

- 一个预览对应两个独立裁剪目标「胶囊」「卡片」。编辑区域用可见框、外部遮罩和中心线表示。保存归一化中心点 `cx/cy` 和缩放 `zoom`，默认 `{cx: .5, cy: .5, zoom: 1}`。按目标实际宽高重新求覆盖范围。
- 预览内拖动、水平/垂直位置滑块、缩放滑块和重置均可调整裁剪。缩放范围 1–4，步长 0.05。裁剪框不得露出空边，切换目标后保留各自的参数。迷你球独立使用封面。

### 提示、托盘和文件选择器

- 短提示放在操作区域附近，约 2–3 s 淡出，适用于锁定成功、切换配色、裁剪重置等。使用 `role="status"`，错误若需用户处理，在对应控件附近保留可读说明。
- Windows 托盘使用原生菜单和品牌图标，常用顺序为显示或隐藏、三种形态、外观设置、媒体主窗口、重置位置、自启、重启、退出。显示或隐藏从宿主实际状态取值。托盘指令与界面按钮复用同一形态切换入口。
- 文件选择使用平台对话框或网页 `input[type="file"]`，展示当前选择状态与清除入口。图片解码、大小限制和取消选择在数据层处理。

## 3. 动效、无障碍与性能

| 场景 | 推荐参数 |
| --- | --- |
| 按压 | 150–160 ms，按住时约 `scale(.95)`。开关拨片可用小幅横向拉伸配合纵向压缩。 |
| 悬停和面板 | 300 ms。按钮最多约 1.06 倍，滑块圆点约 1.18 倍。只对支持悬停的细指针启用。 |
| 形态和情感 | 壳体约 650 ms，拨片表情约 750 ms，缓动 `cubic-bezier(.22, 1, .36, 1)`。该缓动模拟流体惯性。 |
| 扫光 | 约 850 ms，作为主动聚焦或模式切换的一次性反馈。静态镜面反射可以一直保留。 |
| 调色和 WebGL | 用帧时间计算插值，如 `1 - Math.exp(-3 * dt)`，其中 `dt` 为秒。效果接近 60 Hz 下的约 .049 每帧。 |

- 键盘焦点使用 2 px 高对比轮廓和 4 px 偏移。通过原生按钮、表单和明确的可访问名称支持键盘与读屏。隐藏面板同时退出焦点路径。Esc 关闭最近打开的面板，触发入口恢复焦点。
- 尊重 `prefers-reduced-motion`。CSS 关闭浮动、旋转、扫光和形态过渡，JavaScript 停用自动悬停展开、惯性、平滑歌词滚动及连续光场。播放状态、进度更新和键盘操作仍然有效。 [3]
- WebGL2 可按圆角有符号距离场裁切，用域翘曲噪声形成高度场，用 RGB 通道位置偏移形成棱镜色散，用高光、雾化与 ACES 近似色调映射收尾。它是光学风格模拟。低性能、初始化失败或上下文丢失时可回退到 CSS 光场。隐藏窗口应暂停持续绘制，渲染画布可按 `min(devicePixelRatio, 2)` 限制像素量。
- 桌面端宿主管桌面合成、置顶、窗口拖拽与托盘。网页端使用当前页面自身的媒体对象或显式接入的服务。Media Session 可把页面的媒体操作接入系统界面，媒体数据仍由接入层提供。 [4] [5]

## 4. 可运行参考实现

按下列三个代码块分别保存为 `index.html`、`liquid.css`、`liquid.js`，放在同一目录并在浏览器打开 `index.html`。示例使用模拟媒体及程序绘制的封面，包含可操作的三个形态、媒体状态、歌词、配色、裁剪和反馈。桌面专有的能力接入见第 5 节。光学参数在样例中映射为 CSS 视觉近似，接入着色器时可沿用相同的配置键。

### 4.1 HTML

```html
<!doctype html>
<html lang="zh-CN" data-theme="dark">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Liquid Glass 媒体组件</title>
  <link rel="stylesheet" href="liquid.css">
  <script src="liquid.js" defer></script>
</head>
<body>
  <main class="stage" id="stage">
    <div id="shell" class="shell" data-mode="pill" aria-label="媒体控制">
      <div id="backgroundLayer" class="background-layer" aria-hidden="true" hidden>
        <img id="background" class="background" alt="">
      </div>
      <div class="lightfield" aria-hidden="true"></div>
      <div class="reflection" aria-hidden="true"></div>

      <section id="pill" class="view pill" aria-label="媒体胶囊">
        <img class="cover round" data-cover alt="" width="44" height="44">
        <button id="expand" class="pill-text text-bed" type="button" aria-controls="card">
          <strong id="pillTitle">媒体未连接</strong>
          <span id="pillLine">等待媒体接入</span>
        </button>
        <span class="activity" aria-hidden="true"><i></i><i></i><i></i></span>
        <button class="disc" type="button" data-command="play" aria-label="播放">▶</button>
        <button class="disc" type="button" data-mode="bubble" aria-label="收为迷你球">●</button>
      </section>

      <section id="card" class="view card" aria-label="媒体控制卡片" hidden>
        <header class="card-head">
          <button id="sourcesButton" class="chip" type="button"
                  aria-controls="sources" aria-expanded="false">音源</button>
          <div class="actions">
            <button id="pinButton" class="chip" type="button" aria-pressed="false">固定</button>
            <button id="settingsButton" class="chip" type="button"
                    aria-controls="settings" aria-expanded="false">设置</button>
            <button class="chip" type="button" data-mode="pill">收起</button>
            <button class="disc" type="button" data-mode="bubble" aria-label="收为迷你球">●</button>
          </div>
        </header>

        <form id="sources" class="panel" hidden>
          <fieldset>
            <legend>选择音源</legend>
            <div id="sourceList" class="source-list"></div>
          </fieldset>
          <button class="chip" type="submit">应用音源</button>
        </form>

        <div class="track text-bed">
          <img class="cover" data-cover alt="" width="64" height="64">
          <div>
            <h1 id="cardTitle">媒体未连接</h1>
            <p class="sub" id="cardMeta"></p>
            <p id="cardLine"></p>
          </div>
        </div>

        <section id="lyrics" class="panel" aria-label="同步歌词" hidden>
          <button id="follow" class="chip" type="button" aria-pressed="true">跟随当前歌词</button>
          <div id="lyricScroll" class="lyric-scroll" tabindex="0" aria-label="歌词列表">
            <ol id="lyricList"></ol>
          </div>
        </section>

        <div class="timeline text-bed">
          <progress id="progress" max="1" value="0" aria-label="播放进度"></progress>
          <input id="seek" type="range" min="0" max="1" step="0.1" value="0"
                 aria-label="定位播放进度" hidden>
          <div class="times"><span id="current">00:00</span><span id="duration">--:--</span></div>
        </div>

        <div class="actions media-actions">
          <button id="lyricsButton" class="chip" type="button"
                  aria-controls="lyrics" aria-expanded="false">歌词</button>
          <button class="disc" type="button" data-command="previous" aria-label="上一首">⏮</button>
          <button class="disc primary" type="button" data-command="play" aria-label="播放">▶</button>
          <button class="disc" type="button" data-command="next" aria-label="下一首">⏭</button>
          <button class="chip" type="button" data-command="open" hidden>打开音源</button>
        </div>

        <section id="settings" class="panel settings" aria-label="外观设置" hidden>
          <div class="settings-scroll" tabindex="0" aria-label="外观设置表单">
            <fieldset>
              <legend>配色</legend>
              <div class="swatches" aria-label="当前配色">
                <span>底色</span><span>主色</span><span>副色</span><span>高光</span>
              </div>
              <div class="form-row">
                <label for="appearance">明暗主题</label>
                <select id="appearance" data-setting="appearance">
                  <option value="system">跟随系统</option>
                  <option value="dark">深色</option>
                  <option value="light">浅色</option>
                </select>
              </div>
              <div class="form-row">
                <label for="palette">光场配色</label>
                <select id="palette" data-setting="palette">
                  <option value="plasma">霓虹熔岩</option>
                  <option value="cover">跟随封面</option>
                  <option value="system">系统主题</option>
                </select>
              </div>
            </fieldset>

            <fieldset>
              <legend>背景</legend>
              <div class="segments">
                <label><input type="radio" name="backgroundMode" value="none">无底图</label>
                <label><input type="radio" name="backgroundMode" value="cover">跟随封面</label>
                <label><input type="radio" name="backgroundMode" value="custom">自定义图片</label>
              </div>
              <div id="customActions" hidden>
                <label id="fileLabel" for="imageFile">选择背景图片</label>
                <input id="imageFile" type="file" accept="image/png,image/jpeg,image/webp,image/gif,image/bmp">
                <button id="nativeImage" class="chip" type="button" hidden>选择背景图片</button>
                <button id="clearImage" class="chip" type="button" hidden>清除</button>
                <p id="imageMessage" class="sub"></p>
              </div>

              <fieldset id="roi" hidden>
                <legend>背景裁剪</legend>
                <div class="segments">
                  <label><input type="radio" name="roiTarget" value="pill">胶囊</label>
                  <label><input type="radio" name="roiTarget" value="card" checked>卡片</label>
                </div>
                <div id="preview" class="preview" aria-hidden="true">
                  <img id="previewImage" alt="" draggable="false">
                  <span id="cropBox" class="crop-box"></span>
                </div>
                <label class="range-row">水平位置<input id="roiX" type="range" min="0" max="1" step="0.01"></label>
                <label class="range-row">垂直位置<input id="roiY" type="range" min="0" max="1" step="0.01"></label>
                <label class="range-row">缩放 <output id="roiZoomValue" for="roiZoom"></output>
                  <input id="roiZoom" type="range" min="1" max="4" step="0.05">
                </label>
                <button id="resetRoi" class="chip" type="button">重置裁剪</button>
              </fieldset>
            </fieldset>

            <fieldset><legend>光学</legend><div id="optics"></div></fieldset>

            <fieldset>
              <legend>行为</legend>
              <div class="form-row">
                <label for="dynamic">动态背景</label>
                <label class="mood">
                  <input id="dynamic" data-setting="dynamic" type="checkbox" role="switch">
                  <span class="mood-track" aria-hidden="true">
                    <span class="mood-thumb"><i></i></span>
                  </span>
                </label>
              </div>
              <label class="form-row">悬停自动展开 <input data-setting="hoverExpand" type="checkbox"></label>
              <label class="form-row">轻微悬浮 <input data-setting="float" type="checkbox"></label>
              <label id="autostartRow" class="form-row" hidden>开机自启 <input id="autostart" type="checkbox"></label>
              <button id="resetWindow" class="chip" type="button" hidden>重置窗口位置</button>
              <button id="toggleConnection" class="chip" type="button">模拟断开</button>
            </fieldset>
          </div>
        </section>
      </section>

      <button id="bubble" class="view bubble" type="button" aria-label="展开媒体卡片" hidden>
        <img class="cover round" data-cover alt="" width="40" height="40">
        <span class="activity" aria-hidden="true"><i></i><i></i><i></i></span>
      </button>
    </div>
    <div id="toast" class="toast" role="status" aria-atomic="true"></div>
  </main>
</body>
</html>
```

### 4.2 CSS

```css
:root {
  color-scheme: dark;
  --canvas: #05050a;
  --base: #05050a;
  --ink: #f8fafc;
  --muted: #d4d9e5;
  --panel: #151827;
  --text-bed: rgba(12, 15, 26, .90);
  --tint: rgba(12, 15, 26, .68);
  --control: #262b40;
  --control-ink: #fff;
  --edge: rgba(255, 255, 255, .22);
  --track: #67738f;
  --focus: #98f5ff;
  --primary: #0ad9fa;
  --secondary: #eb2ee0;
  --accent: #9b85ff;
  --depth: 0 22px 54px -17px rgba(0, 0, 0, .76);
  --blur: 18px;
  --liquid-alpha: .78;
  --image-alpha: .45;
  --flow-duration: 12s;
  --field-size: 160% 160%;
  --dispersion: 2px;
  --gloss-alpha: .25;
  --frost: .28;
  --ease-liquid: cubic-bezier(.22, 1, .36, 1);
  --press: 160ms;
  --ui: 300ms;
  --morph: 650ms;
  --mood: 750ms;
  --sweep: 850ms;
  --tap: 40px;
  --font: Inter, "Segoe UI Variable", "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
}
:root[data-theme="light"] {
  color-scheme: light;
  --canvas: #fff0f5;
  --base: #fff0f5;
  --ink: #61304f;
  --muted: #6b536a;
  --panel: #fff6fb;
  --text-bed: rgba(255, 249, 253, .94);
  --tint: rgba(255, 246, 251, .72);
  --control: #f8e8f3;
  --control-ink: #47263d;
  --edge: rgba(255, 255, 255, .91);
  --track: #7d5b7d;
  --focus: #723463;
  --primary: #ff8ab4;
  --secondary: #b8d0ff;
  --accent: #d6b5ff;
  --depth: 0 18px 48px -14px rgba(107, 55, 96, .32);
}

* { box-sizing: border-box; }
[hidden] { display: none !important; }
body {
  margin: 0;
  color: var(--ink);
  font: 14px/1.45 var(--font);
  background: radial-gradient(ellipse at 24% 8%, #d58eca30, transparent 55%),
              radial-gradient(ellipse at 82% 22%, #92afff32, transparent 50%),
              var(--canvas);
}
:root[data-host="desktop"] body { background: transparent; }
button, input, select { font: inherit; }
button, select, input[type="range"] { cursor: pointer; }
button:disabled, input:disabled { opacity: .57; cursor: not-allowed; }
:where(button, input, select, [tabindex]):focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 4px;
}
.stage {
  min-height: 100vh;
  min-height: 100dvh;
  min-width: 0;
  padding: max(12px, env(safe-area-inset-top)) max(12px, env(safe-area-inset-right))
           max(12px, env(safe-area-inset-bottom)) max(12px, env(safe-area-inset-left));
  display: grid;
  justify-items: center;
  align-items: start;
  align-content: start;
  gap: 8px;
}
.shell {
  --width: 440px;
  position: relative;
  isolation: isolate;
  width: min(100%, var(--width));
  min-width: 0;
  --shell-radius: 38px;
  border-radius: var(--shell-radius);
  border: 1px solid var(--edge);
  background: var(--panel);
  box-shadow: var(--depth), inset 0 1px 1.5px #ffffffa6, inset 0 -1px 2px #00000028;
  transition: width var(--morph) var(--ease-liquid), border-radius var(--morph) var(--ease-liquid);
}
@supports (backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px)) {
  .shell {
    background: var(--tint);
    -webkit-backdrop-filter: blur(var(--blur)) saturate(150%);
    backdrop-filter: blur(var(--blur)) saturate(150%);
  }
  :root[data-theme="light"] .shell {
    background: linear-gradient(180deg, #dcd0e061, #ffffff9e);
    -webkit-backdrop-filter: blur(var(--blur)) saturate(140%);
    backdrop-filter: blur(var(--blur)) saturate(140%);
  }
}
.shell[data-mode="card"] { --width: 460px; --shell-radius: 36px; }
.shell[data-mode="bubble"] { --width: 60px; --shell-radius: 30px; justify-self: end; }
.shell[data-mode="bubble"], .shell.from-bubble { transition-property: border-radius; }
.background-layer, .lightfield, .reflection {
  position: absolute;
  pointer-events: none;
  border-radius: inherit;
  inset: 0;
}
.background-layer { overflow: hidden; opacity: var(--image-alpha); z-index: -3; }
.background { position: absolute; display: block; max-width: none; }
.lightfield {
  z-index: -2;
  opacity: var(--liquid-alpha);
  background:
    radial-gradient(ellipse at 23% 26%, var(--primary), transparent 37%),
    radial-gradient(ellipse at 73% 70%, var(--secondary), transparent 42%),
    radial-gradient(ellipse at 81% 16%, var(--accent), transparent 27%),
    var(--base);
  background-size: var(--field-size);
  background-position: 50% 50%;
  filter: blur(var(--dispersion));
  clip-path: inset(0 round var(--shell-radius, 38px));
}
.reflection {
  z-index: -1;
  background:
    linear-gradient(145deg, rgba(255, 255, 255, var(--gloss-alpha)), transparent 42%),
    linear-gradient(to bottom, transparent 62%, rgba(255, 255, 255, calc(var(--frost) * .2)));
}
.reflection::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  background: linear-gradient(118deg, transparent 40%, #ffffff36 50%, transparent 60%) 100% 0 / 250% 100%;
  opacity: 0;
}
.shell.sweep .reflection::after { animation: sweep var(--sweep) var(--ease-liquid); }
.shell.is-dynamic .lightfield { animation: drift var(--flow-duration) ease-in-out infinite alternate; }
.shell.is-floating:not(:focus-within):not(:hover) { animation: float 5s ease-in-out infinite; }
:root.is-paused body .shell, :root.is-paused body .shell *,
:root.is-paused body .shell *::after { animation-play-state: paused !important; }
@keyframes sweep { 40% { opacity: 1; } to { opacity: 0; background-position: 0 0; } }
@keyframes drift { from { background-position: 32% 42%; } to { background-position: 68% 58%; } }
@keyframes float { 50% { transform: translateY(3px); } }

.view { position: relative; }
.pill { min-height: 74px; padding: 8px 11px; display: flex; gap: 7px; align-items: center; }
.cover { flex: none; display: block; object-fit: cover; border: 1px solid var(--edge); border-radius: 15px; }
.cover.round { border-radius: 50%; }
.pill-text {
  flex: 1;
  min-width: 0;
  border: 1px solid transparent;
  color: var(--ink);
  padding: 4px 8px;
  text-align: start;
}
.pill-text > * { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pill-text > span, .sub { color: var(--muted); font-size: 12px; }
.text-bed { background: var(--text-bed); border-radius: 12px; }
.disc, .chip, select {
  min-height: var(--tap);
  border: 1px solid var(--edge);
  border-radius: 12px;
  padding: 0 10px;
  background: var(--control);
  color: var(--control-ink);
}
.chip { font-weight: 600; }
.disc { flex: none; width: var(--tap); border-radius: 50%; padding: 0; }
.primary {
  background: linear-gradient(#fff, #ded9fb);
  color: #261c42;
  border-color: #fff;
  box-shadow: inset 0 2px 4px #fff, 0 4px 9px #12112350;
}
.chip[aria-pressed="true"], .chip[aria-expanded="true"] { box-shadow: inset 0 0 0 2px var(--focus); }
.disc, .chip { transition: transform var(--press) var(--ease-liquid); }
.disc:active:not(:disabled), .chip:active:not(:disabled) { transform: scale(.95); }
@media (hover: hover) and (pointer: fine) {
  .disc:hover:not(:disabled):not(:active), .chip:hover:not(:disabled):not(:active) { transform: scale(1.06); }
}

.card { display: grid; gap: 10px; padding: 13px; }
.card-head { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: start; gap: 8px; }
#sourcesButton { text-overflow: ellipsis; overflow: hidden; white-space: nowrap; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.media-actions { justify-content: space-between; }
.track { padding: 8px; min-width: 0; display: grid; grid-template-columns: 64px minmax(0, 1fr); align-items: center; gap: 12px; }
.track h1 { margin: 0; font-size: 16px; line-height: 1.25; overflow-wrap: anywhere; }
.track p { margin: 3px 0 0; overflow-wrap: anywhere; }
.track p:empty { display: none; }
.panel { padding: 10px; min-width: 0; border: 1px solid var(--edge); border-radius: 18px; background: var(--panel); }
.lyric-scroll { height: 136px; margin-top: 6px; overflow-y: auto; border-radius: 8px; }
.lyric-scroll ol { margin: 0; padding: 53px 7px; display: grid; gap: 8px; list-style: none; text-align: center; }
.lyric-scroll li { color: var(--muted); overflow-wrap: anywhere; }
.lyric-scroll li[aria-current="true"] { color: var(--ink); font-weight: 750; }
.timeline { padding: 4px 10px; }
progress, .timeline input { display: block; margin: 0; width: 100%; accent-color: var(--focus); }
.timeline input { min-height: var(--tap); }
.times { display: flex; justify-content: space-between; color: var(--muted); font-size: 12px; }
.times, output { font-variant-numeric: tabular-nums; }

.bubble {
  display: grid;
  width: 100%;
  aspect-ratio: 1;
  place-items: center;
  border: 0;
  border-radius: inherit;
  color: var(--ink);
  background: var(--text-bed);
  padding: 0;
}
.bubble::before {
  content: "";
  position: absolute;
  inset: 3px;
  border-radius: 50%;
  background: conic-gradient(var(--focus) var(--pie, 0%), var(--track) 0);
  -webkit-mask: radial-gradient(farthest-side, transparent calc(100% - 2px), #000 0);
  mask: radial-gradient(farthest-side, transparent calc(100% - 2px), #000 0);
  pointer-events: none;
}
.activity { display: flex; gap: 2px; align-items: end; height: 12px; padding: 2px; }
.activity i { width: 2px; height: 4px; background: currentColor; border-radius: 2px; }
.bubble .activity { position: absolute; bottom: 6px; background: var(--panel); border-radius: 4px; }
.is-playing .activity i { animation: pulse 900ms ease-in-out infinite alternate; }
.is-playing .activity i:nth-child(2) { animation-delay: 140ms; }
.is-playing .activity i:nth-child(3) { animation-delay: 270ms; }
.bubble .cover { animation: spin 16s linear infinite paused; }
.is-playing .bubble .cover { animation-play-state: running; }
@keyframes pulse { to { height: 9px; } }
@keyframes spin { to { transform: rotate(1turn); } }

fieldset { margin: 0 0 8px; min-width: 0; border: 1px solid var(--track); border-radius: 12px; padding: 8px; }
legend { padding-inline: 4px; font-weight: 700; }
.source-list { display: grid; gap: 3px; max-height: 146px; overflow: auto; }
.source-list label, .segments label { min-height: var(--tap); display: flex; align-items: center; gap: 6px; padding: 4px 6px; }
.source-list span { min-width: 0; overflow-wrap: anywhere; }
.settings-scroll { max-height: min(300px, 45vh); overflow-y: auto; padding: 4px 5px 5px; }
.swatches { display: grid; gap: 4px; grid-template-columns: repeat(4, 1fr); }
.swatches span { font-size: 12px; text-align: center; }
.swatches span::before { content: ""; display: block; height: 12px; border-radius: 10px; border: 1px solid var(--track); }
.swatches span:nth-child(1)::before { background: var(--base); }
.swatches span:nth-child(2)::before { background: var(--primary); }
.swatches span:nth-child(3)::before { background: var(--secondary); }
.swatches span:nth-child(4)::before { background: var(--accent); }
.form-row { min-height: var(--tap); display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-block: 5px; }
select { max-width: 100%; }
.segments { display: flex; flex-wrap: wrap; align-items: center; }
#customActions { margin-block: 5px; }
#imageFile { max-width: 100%; }
.range-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; }
.range-row input { grid-column: 1 / -1; margin: 0; min-height: var(--tap); width: 100%; accent-color: var(--focus); }
.mood { display: grid; align-items: center; position: relative; cursor: pointer; padding: 2px; min-height: var(--tap); }
.mood input { position: absolute; inset: 0; opacity: 0; margin: 0; cursor: pointer; }
.mood input:focus-visible + .mood-track { outline: 2px solid var(--focus); outline-offset: 4px; }
.mood-track { display: block; width: 58px; height: 30px; border: 1px solid var(--track); border-radius: 99px; background: var(--control); pointer-events: none; }
.mood-thumb {
  position: relative;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  margin: 2px;
  border-radius: 50%;
  background: linear-gradient(#fff, #e0e0f5);
  box-shadow: inset 0 2px 4px #fff, 0 2px 3px #0005;
  transition: transform var(--mood) var(--ease-liquid), background var(--mood);
}
.mood-thumb::before { content: ""; width: 3px; height: 3px; border-radius: 50%; background: #593650; box-shadow: 7px 0 #593650; transform: translate(-3.5px, -2px); }
.mood-thumb i { position: absolute; top: 14px; width: 8px; height: 4px; border: 1.5px solid #593650; border-width: 1.5px 0 0; border-radius: 50%; transition: transform var(--mood); }
.mood input:checked + .mood-track .mood-thumb { transform: translateX(28px); background: linear-gradient(#fff, #ffd8e9); }
.mood input:checked + .mood-track .mood-thumb::before { box-shadow: 7px 0 #593650, -3px 5px #f194b1, 10px 5px #f194b1; }
.mood input:checked + .mood-track i { transform: rotate(.5turn); }

.preview { position: relative; overflow: hidden; height: 132px; border-radius: 12px; background: var(--control); touch-action: none; cursor: grab; }
.preview img, .crop-box { position: absolute; pointer-events: none; }
.crop-box { border: 2px solid white; outline: 1px solid #242338; box-shadow: 0 0 0 280px #10101a88; }
.crop-box::before, .crop-box::after { content: ""; position: absolute; top: 50%; left: 50%; background: white; transform: translate(-50%, -50%); }
.crop-box::before { width: 14px; height: 1px; }
.crop-box::after { width: 1px; height: 14px; }
.toast { min-height: 1em; color: var(--ink); font-size: 13px; }
.toast:not(:empty) { padding: 5px 12px; border: 1px solid var(--edge); background: var(--panel); border-radius: 999px; }

@media (max-width: 370px) {
  .card-head { grid-template-columns: 1fr; }
  .pill .activity { display: none; }
}
@media (pointer: coarse) { :root { --tap: 44px; } }
@media (prefers-reduced-motion: reduce) {
  .shell, .shell *, .shell *::before, .shell *::after { animation: none !important; transition: none !important; }
}
@media (forced-colors: active) {
  .lightfield, .reflection, .activity { display: none; }
  .mood input { opacity: 1; position: static; }
  .mood-track { display: none; }
  :where(button, input, select, [tabindex]):focus-visible { outline-color: Highlight; }
}
```

### 4.3 JavaScript

```javascript
"use strict";

const $ = (id) => document.getElementById(id);
const root = document.documentElement;
const shell = $("shell");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const lightSystem = matchMedia("(prefers-color-scheme: light)");
const fineHover = matchMedia("(hover: hover) and (pointer: fine)");
const views = { pill: $("pill"), card: $("card"), bubble: $("bubble") };
const modeFocus = { pill: $("expand"), card: $("sourcesButton"), bubble: $("bubble") };
const panels = {
  sources: [$("sourcesButton"), $("sources")],
  settings: [$("settingsButton"), $("settings")],
  lyrics: [$("lyricsButton"), $("lyrics")]
};
const clamp = (v, min, max) => Math.min(max, Math.max(min, v));
const defaultRoi = () => ({ cx: .5, cy: .5, zoom: 1 });
const optics = [
  ["imageAlpha", "底图不透明度", 0, 100, 1, 45, "%"],
  ["liquidAlpha", "液态层不透明度", 0, 100, 1, 78, "%"],
  ["blur", "模糊", 1, 22, .5, 18, "px"],
  ["speed", "流速", .05, 1.8, .05, .55, ""],
  ["refraction", "折射", .1, 1.5, .05, .65, ""],
  ["dispersion", "色散", 0, 2, .05, .8, ""],
  ["gloss", "光泽", .2, 2, .05, 1.15, ""],
  ["frost", "磨砂", 0, .8, .02, .28, ""]
];

function savedAppearance() {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem("liquid-glass.v1")) || {}; } catch {}
  const result = {
    appearance: ["system", "light", "dark"].includes(saved.appearance) ? saved.appearance : "system",
    palette: ["plasma", "cover", "system"].includes(saved.palette) ? saved.palette : "plasma",
    backgroundMode: ["none", "cover", "custom"].includes(saved.backgroundMode) ? saved.backgroundMode : "none"
  };
  for (const key of ["hoverExpand", "dynamic", "float"]) result[key] = saved[key] !== false;
  for (const [key, , min, max, , initial] of optics) {
    result[key] = Number.isFinite(saved[key]) ? clamp(saved[key], min, max) : initial;
  }
  return result;
}

const config = savedAppearance();
const rois = { pill: defaultRoi(), card: defaultRoi() };
let mode = "pill";
let openPanel = "";
let pinned = false;
let following = true;
let hovering = false;
let hoverTimer, collapseTimer, toastTimer, progressTimer;
let media = {};
let busy = false;
let hostVisible = true;
let seeking = false;
let imageUrl = "";
let localObjectUrl = "";
let imageRequest = 0;
let roiTarget = "card";
let lines = [];
let lineNodes = [];
let lineIndex = -1;
let lastLyricsKey = "";
let paletteSource = "";
let coverColors = null;
const placeholder = mockCover("#283450", "#764a76");
const host = window.liquidMediaHost || makeDemoHost();
const caps = host.capabilities || {};

function saveAppearance() {
  try { localStorage.setItem("liquid-glass.v1", JSON.stringify(config)); } catch {}
}

function announce(message) {
  $("toast").textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").textContent = ""; }, 2600);
}

function panelState(name, show) {
  const [button, panel] = panels[name];
  panel.hidden = !show;
  button.setAttribute("aria-expanded", String(show));
}

function setPanel(name, returnFocus = true) {
  if (openPanel) {
    const previous = openPanel;
    panelState(previous, false);
    if (!name && returnFocus) panels[previous][0].focus();
  }
  openPanel = name;
  if (name) {
    if (name === "sources") renderSources();
    panelState(name, true);
    if (name === "lyrics") {
      following = true;
      syncFollowButton();
      centerLine("auto");
    }
    if (name === "settings") drawRoi();
  }
  scheduleCollapse();
}

function setMode(next, focus = false) {
  if (!Object.hasOwn(views, next) || next === mode) return;
  const moveFocus = focus || views[mode].contains(document.activeElement);
  clearTimeout(hoverTimer);
  clearTimeout(collapseTimer);
  setPanel("", false);
  shell.classList.toggle("from-bubble", mode === "bubble");
  views[mode].hidden = true;
  mode = next;
  shell.dataset.mode = mode;
  views[mode].hidden = false;
  syncBackground();
  if (moveFocus) modeFocus[mode].focus({ preventScroll: true });
  if (!reduced.matches) {
    shell.classList.remove("sweep");
    requestAnimationFrame(() => { if (mode === next) shell.classList.add("sweep"); });
  }
  host.modeChanged?.(mode);
  scheduleCollapse();
}

function canCollapse() {
  return mode === "card" && !hovering && !pinned && !openPanel && !busy && !seeking
    && !views.card.contains(document.activeElement);
}

function scheduleCollapse() {
  clearTimeout(collapseTimer);
  if (canCollapse()) collapseTimer = setTimeout(() => { if (canCollapse()) setMode("pill"); }, 2500);
}

$("expand").addEventListener("click", () => setMode("card", true));
$("bubble").addEventListener("click", () => setMode("card", true));
for (const button of document.querySelectorAll("button[data-mode]")) {
  button.addEventListener("click", () => setMode(button.dataset.mode, true));
}
for (const [name, [button]] of Object.entries(panels)) {
  button.addEventListener("click", () => setPanel(openPanel === name ? "" : name));
}
$("pinButton").addEventListener("click", () => {
  pinned = !pinned;
  $("pinButton").setAttribute("aria-pressed", String(pinned));
  announce(pinned ? "已固定展开" : "已恢复自动收起");
  scheduleCollapse();
});
shell.addEventListener("pointerenter", (event) => {
  if (event.pointerType === "touch") return;
  hovering = true;
  clearTimeout(collapseTimer);
  if (mode === "pill" && config.hoverExpand && fineHover.matches && !reduced.matches) {
    clearTimeout(hoverTimer);
    hoverTimer = setTimeout(() => { if (hovering && !reduced.matches) setMode("card"); }, 800);
  }
});
shell.addEventListener("pointerleave", () => {
  hovering = false;
  clearTimeout(hoverTimer);
  scheduleCollapse();
});
shell.addEventListener("focusin", () => clearTimeout(collapseTimer));
shell.addEventListener("focusout", () => queueMicrotask(scheduleCollapse));
shell.addEventListener("animationend", (event) => {
  if (event.animationName === "sweep") shell.classList.remove("sweep");
});
shell.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || event.defaultPrevented) return;
  if (openPanel) setPanel("");
  else if (mode === "card") setMode("pill", true);
});

function mediaPosition() {
  if (!media.connected) return 0;
  const elapsed = Math.max(0, Date.now() - (media.updatedAt || Date.now())) / 1000;
  const position = (media.position || 0) + (media.playing ? elapsed * (media.rate || 1) : 0);
  return clamp(position, 0, duration() || Infinity);
}

function duration() {
  return Number.isFinite(media.duration) && media.duration > 0 ? media.duration : 0;
}

function asTime(value) {
  const seconds = Math.max(0, Math.floor(value || 0));
  return String(Math.floor(seconds / 60)).padStart(2, "0") + ":" + String(seconds % 60).padStart(2, "0");
}

function activeLine(list, position) {
  let low = 0;
  let high = list.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if (list[middle].t <= position) low = middle + 1;
    else high = middle;
  }
  return low - 1;
}

function centerLine(behavior = "smooth") {
  const item = lineNodes[lineIndex];
  const scroll = $("lyricScroll");
  if (openPanel !== "lyrics" || !item || !following) return;
  const relativeTop = item.getBoundingClientRect().top - scroll.getBoundingClientRect().top;
  const top = scroll.scrollTop + relativeTop - (scroll.clientHeight - item.offsetHeight) / 2;
  scroll.scrollTo({ top, behavior: reduced.matches ? "auto" : behavior });
}

function updateTimeline() {
  const position = mediaPosition();
  const length = duration();
  $("progress").value = length ? position / length : 0;
  $("bubble").style.setProperty("--pie", (length ? position / length * 100 : 0) + "%");
  if (!seeking) {
    $("seek").max = length || 1;
    $("seek").value = Math.min(length, position);
    $("seek").setAttribute("aria-valuetext", asTime(position));
    $("current").textContent = asTime(position);
  }
  $("duration").textContent = length ? asTime(length) : "--:--";

  const next = activeLine(lines, position);
  if (next !== lineIndex) {
    lineNodes[lineIndex]?.removeAttribute("aria-current");
    lineIndex = next;
    lineNodes[next]?.setAttribute("aria-current", "true");
    centerLine();
  }
  const line = lines[next]?.text || "";
  const subtitle = line || (media.connected ? media.artist || media.sourceName || "媒体已连接" : "等待媒体接入");
  if ($("pillLine").textContent !== subtitle) $("pillLine").textContent = subtitle;
  if ($("cardLine").textContent !== line) $("cardLine").textContent = line;
}

function syncClock() {
  clearInterval(progressTimer);
  const visible = hostVisible && !document.hidden;
  root.classList.toggle("is-paused", !visible);
  if (!visible) return;
  updateTimeline();
  if (media.playing) progressTimer = setInterval(updateTimeline, 100);
}

function applySnapshot(snapshot) {
  if (!snapshot || (Number.isFinite(snapshot.revision) && Number.isFinite(media.revision) && snapshot.revision < media.revision)) return;
  const trackChanged = snapshot.trackId !== media.trackId;
  media = snapshot;
  let nextLines = [];
  if (media.connected && media.lyrics?.trackId === media.trackId) {
    nextLines = (media.lyrics.lines || [])
      .filter((line) => Number.isFinite(line.t) && typeof line.text === "string")
      .sort((a, b) => a.t - b.t);
  }
  const message = !media.connected ? "等待播放"
    : media.lyrics?.status === "loading" ? "正在同步" : "暂无歌词";
  const lyricsKey = JSON.stringify([media.trackId, message, nextLines]);
  if (lastLyricsKey !== lyricsKey) {
    lastLyricsKey = lyricsKey;
    $("lyricList").replaceChildren();
    lineIndex = -1;
    lines = nextLines;
    lineNodes = lines.map(({ text }) => makeText("li", text));
    $("lyricList").append(...(lineNodes.length ? lineNodes : [makeText("li", message)]));
  }
  if (trackChanged) {
    following = true;
    seeking = false;
    syncFollowButton();
  }
  const title = media.connected ? media.title || "未知曲目" : "未检测到媒体播放";
  $("pillTitle").textContent = $("cardTitle").textContent = title;
  $("cardMeta").textContent = media.connected ? [media.artist, media.album].filter(Boolean).join(" · ") : "等待媒体接入";
  $("sourcesButton").textContent = media.sourceName || "音源";
  for (const cover of document.querySelectorAll("[data-cover]")) {
    cover.onerror = () => { if (cover.getAttribute("src") !== placeholder) cover.src = placeholder; };
    const src = media.cover || placeholder;
    if (cover.getAttribute("src") !== src) cover.src = src;
  }
  shell.classList.toggle("is-playing", Boolean(media.playing && media.connected));
  const control = media.controls || {};
  for (const button of document.querySelectorAll("[data-command]")) {
    const key = button.dataset.command;
    button.disabled = !media.connected || !control[key];
    if (key === "open") button.hidden = !caps.openMedia;
    if (key === "play") {
      button.textContent = media.playing ? "Ⅱ" : "▶";
      button.setAttribute("aria-label", media.playing ? "暂停" : "播放");
    }
  }
  const canSeek = Boolean(media.connected && control.seek && duration());
  $("seek").hidden = !canSeek;
  $("seek").disabled = !canSeek;
  $("progress").hidden = canSeek;
  if (!canSeek) seeking = false;
  syncClock();
  syncBackground();
  sampleCoverColors(media.cover || "");
}

function makeText(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function renderSources() {
  const target = $("sourceList");
  target.replaceChildren();
  for (const source of [{ id: "", name: "自动跟随" }, ...(media.sessions || [])]) {
    const row = document.createElement("label");
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "source";
    radio.value = source.id;
    radio.checked = (media.locked || "") === source.id;
    const text = [source.name, source.title, source.id ? (source.playing ? "播放中" : "已暂停") : ""].filter(Boolean);
    row.append(radio, makeText("span", text.join(" · ")));
    target.append(row);
  }
  if (!media.sessions?.length) target.append(makeText("p", "暂无可用音源"));
}

async function command(action, value) {
  if (busy) return false;
  busy = true;
  shell.setAttribute("aria-busy", "true");
  try {
    const snapshot = await host.command(action, value);
    if (snapshot) applySnapshot(snapshot);
    return true;
  } catch {
    announce("操作失败，请重试");
    return false;
  } finally {
    busy = false;
    shell.removeAttribute("aria-busy");
    updateTimeline();
    scheduleCollapse();
  }
}

for (const button of document.querySelectorAll("[data-command]")) {
  button.addEventListener("click", () => command(button.dataset.command));
}
$("sources").addEventListener("submit", async (event) => {
  event.preventDefault();
  const value = new FormData(event.currentTarget).get("source") || "";
  if (await command("source", value)) {
    if (openPanel === "sources") setPanel("");
    announce(value ? "已锁定音源" : "已恢复自动跟随");
  } else if (openPanel === "sources") renderSources();
});
const seek = $("seek");
seek.addEventListener("input", () => {
  seeking = true;
  const position = Number(seek.value);
  seek.setAttribute("aria-valuetext", asTime(position));
  $("current").textContent = asTime(position);
});
seek.addEventListener("change", () => {
  const position = Number(seek.value);
  seeking = false;
  void command("seek", position);
});
seek.addEventListener("pointercancel", () => { seeking = false; updateTimeline(); });
seek.addEventListener("blur", () => { seeking = false; updateTimeline(); });

function syncFollowButton() {
  $("follow").setAttribute("aria-pressed", String(following));
  $("follow").textContent = following ? "跟随当前歌词" : "回到当前歌词";
}
function stopFollowing() { following = false; syncFollowButton(); }
$("lyricScroll").addEventListener("wheel", stopFollowing, { passive: true });
$("lyricScroll").addEventListener("pointerdown", stopFollowing);
$("lyricScroll").addEventListener("keydown", (event) => {
  if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "].includes(event.key)) stopFollowing();
});
$("follow").addEventListener("click", () => {
  following = !following;
  syncFollowButton();
  if (following) centerLine();
});
document.addEventListener("visibilitychange", syncClock);

for (const [key, label, min, max, step, , unit] of optics) {
  const row = document.createElement("label");
  row.className = "range-row";
  const caption = makeText("span", label);
  caption.id = "label-" + key;
  const input = document.createElement("input");
  input.id = "optics-" + key;
  input.type = "range";
  Object.assign(input, { min, max, step, value: config[key] });
  input.setAttribute("aria-labelledby", caption.id);
  const output = document.createElement("output");
  output.setAttribute("for", input.id);
  output.setAttribute("aria-live", "off");
  const update = () => {
    config[key] = Number(input.value);
    output.textContent = (step < 1 ? config[key].toFixed(key === "blur" ? 1 : 2) : config[key]) + unit;
    applyLook();
  };
  input.addEventListener("input", update);
  input.addEventListener("change", saveAppearance);
  row.append(caption, output, input);
  $("optics").append(row);
  update();
}

function applyLook() {
  const light = config.appearance === "light" || (config.appearance === "system" && lightSystem.matches);
  root.dataset.theme = light ? "light" : "dark";
  const systemColors = light ? ["#fff0f5", "#bb8ba9", "#a9b9e6", "#cfb4ed"]
    : ["#0b0d17", "#739be2", "#6c77de", "#a98bf3"];
  const colors = config.palette === "cover" && coverColors ? coverColors[light ? "light" : "dark"]
    : config.palette === "system" ? (host.palette?.(light) || systemColors) : [];
  for (const [i, key] of ["base", "primary", "secondary", "accent"].entries()) {
    if (colors[i]) root.style.setProperty("--" + key, colors[i]);
    else root.style.removeProperty("--" + key);
  }
  const properties = {
    "image-alpha": config.imageAlpha / 100,
    "liquid-alpha": config.liquidAlpha / 100,
    blur: config.blur + "px",
    "flow-duration": (6.6 / config.speed).toFixed(2) + "s",
    "field-size": (115 + config.refraction * 69).toFixed(0) + "% 160%",
    dispersion: config.dispersion * 2.5 + "px",
    "gloss-alpha": clamp(config.gloss * .22, 0, .55),
    frost: config.frost
  };
  for (const [key, value] of Object.entries(properties)) root.style.setProperty("--" + key, value);
  shell.classList.toggle("is-dynamic", config.dynamic && !reduced.matches && config.liquidAlpha > 0);
  shell.classList.toggle("is-floating", config.float && !reduced.matches);
}
for (const control of document.querySelectorAll("[data-setting]")) {
  const key = control.dataset.setting;
  if (control.type === "checkbox") control.checked = config[key];
  else control.value = config[key];
  control.addEventListener("change", () => {
    config[key] = control.type === "checkbox" ? control.checked : control.value;
    if (!config.hoverExpand) clearTimeout(hoverTimer);
    applyLook();
    saveAppearance();
  });
}
lightSystem.addEventListener("change", applyLook);
reduced.addEventListener("change", () => {
  clearTimeout(hoverTimer);
  applyLook();
});

function toHsl(r, g, b) {
  const rgb = [r, g, b].map((value) => value / 255);
  const [red, green, blue] = rgb;
  const max = Math.max(...rgb);
  const min = Math.min(...rgb);
  const delta = max - min;
  const lightness = (max + min) / 2;
  if (!delta) return [0, 0, lightness];
  const hue = max === red ? (green - blue) / delta
    : max === green ? 2 + (blue - red) / delta : 4 + (red - green) / delta;
  return [((hue / 6) + 1) % 1, delta / (1 - Math.abs(2 * lightness - 1)), lightness];
}

function paletteFromPixels(pixels) {
  const buckets = Array.from({ length: 12 }, () => ({ weight: 0, hue: 0, saturation: 0 }));
  for (let i = 0; i < pixels.length; i += 4) {
    if (pixels[i + 3] < 128) continue;
    const [h, s, l] = toHsl(pixels[i], pixels[i + 1], pixels[i + 2]);
    if (l < .08 || l > .94 || s < .12) continue;
    const weight = .1 + s * s;
    const bucket = buckets[Math.floor(h * buckets.length)];
    bucket.weight += weight;
    bucket.hue += h * weight;
    bucket.saturation += s * weight;
  }
  const ranked = buckets.filter((bucket) => bucket.weight > 0)
    .sort((a, b) => b.weight - a.weight)
    .map((bucket) => [bucket.hue / bucket.weight, bucket.saturation / bucket.weight]);
  if (!ranked.length) return null;
  const distance = (a, b) => Math.min(Math.abs(a - b), 1 - Math.abs(a - b));
  const [h, s] = ranked[0];
  const [h2, s2] = ranked.find(([candidate]) => distance(candidate, h) > .14) || [(h + .18) % 1, .85];
  const [h3] = ranked.find(([candidate]) => distance(candidate, h) > .12 && distance(candidate, h2) > .12)
    || [(h2 + .12) % 1];
  const hsl = (hue, sat, lit) => "hsl(" + hue * 360 + " " + sat + "% " + lit + "%)";
  return {
    dark: [hsl(h, 48, 6.5), hsl(h, clamp(s * 125, 68, 98), 58),
      hsl(h2, clamp(s2 * 120, 65, 96), 53), hsl(h3, 80, 62)],
    light: [hsl(h, 65, 96), hsl(h, 66, 79), hsl(h2, 62, 83), hsl(h3, 65, 87)]
  };
}

async function sampleCoverColors(src) {
  if (paletteSource === src) return;
  paletteSource = src;
  coverColors = null;
  applyLook();
  if (!src) return;
  const image = new Image();
  if (/^https?:/i.test(src)) image.crossOrigin = "anonymous";
  image.src = src;
  try {
    await image.decode();
    if (paletteSource !== src) return;
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 48;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return;
    ctx.drawImage(image, 0, 0, 48, 48);
    coverColors = paletteFromPixels(ctx.getImageData(0, 0, 48, 48).data);
    applyLook();
  } catch {
    // A cover with no readable pixels uses the built-in palette.
  }
}

function cropFor(roi, imageW, imageH, targetW, targetH) {
  const zoom = clamp(roi.zoom, 1, 4);
  const scale = Math.max(targetW / imageW, targetH / imageH) * zoom;
  const drawW = imageW * scale;
  const drawH = imageH * scale;
  const width = Math.min(1, targetW / drawW);
  const height = Math.min(1, targetH / drawH);
  return {
    drawW, drawH, width, height, zoom,
    cx: clamp(roi.cx, width / 2, 1 - width / 2),
    cy: clamp(roi.cy, height / 2, 1 - height / 2)
  };
}

function box(element, left, top, width, height) {
  Object.assign(element.style, { left: left + "px", top: top + "px", width: width + "px", height: height + "px" });
}

function drawBackground() {
  const image = $("background");
  if ($("backgroundLayer").hidden || !image.naturalWidth || !image.naturalHeight) return;
  const { clientWidth: w, clientHeight: h } = shell;
  if (!w || !h) return;
  const roi = config.backgroundMode === "custom" ? rois[mode] : defaultRoi();
  const crop = cropFor(roi, image.naturalWidth, image.naturalHeight, w, h);
  box(image, w / 2 - crop.cx * crop.drawW, h / 2 - crop.cy * crop.drawH, crop.drawW, crop.drawH);
}

function syncBackground() {
  const src = mode === "bubble" ? "" : config.backgroundMode === "cover" ? media.cover
    : config.backgroundMode === "custom" ? imageUrl : "";
  const layer = $("backgroundLayer");
  const image = $("background");
  if (!src) {
    layer.hidden = true;
    image.removeAttribute("src");
  } else if (image.getAttribute("src") !== src) {
    layer.hidden = true;
    image.src = src;
  } else if (image.naturalWidth) {
    layer.hidden = false;
    drawBackground();
  }

  $("customActions").hidden = config.backgroundMode !== "custom";
  $("clearImage").hidden = !imageUrl;
  $("roi").hidden = config.backgroundMode !== "custom" || !imageUrl;
  if (imageUrl && $("previewImage").getAttribute("src") !== imageUrl) $("previewImage").src = imageUrl;
  if (!imageUrl) $("previewImage").removeAttribute("src");
  drawRoi();
}

function drawRoi() {
  const preview = $("preview");
  const image = $("previewImage");
  const { naturalWidth: iw, naturalHeight: ih } = image;
  if (!iw || !ih || !preview.clientWidth || !preview.clientHeight) return null;
  const scale = Math.min(preview.clientWidth / iw, preview.clientHeight / ih);
  const w = iw * scale;
  const h = ih * scale;
  const left = (preview.clientWidth - w) / 2;
  const top = (preview.clientHeight - h) / 2;
  const target = roiTarget === "pill" ? [440, 76] : [460, 230];
  const crop = cropFor(rois[roiTarget], iw, ih, ...target);
  box(image, left, top, w, h);
  box($("cropBox"), left + (crop.cx - crop.width / 2) * w, top + (crop.cy - crop.height / 2) * h,
    crop.width * w, crop.height * h);
  for (const [id, center, size] of [["roiX", crop.cx, crop.width], ["roiY", crop.cy, crop.height]]) {
    const input = $(id);
    input.min = size / 2;
    input.max = 1 - size / 2;
    input.disabled = size >= .999;
    input.value = center;
  }
  $("roiZoom").value = crop.zoom;
  $("roiZoomValue").value = crop.zoom.toFixed(2) + "×";
  return { w, h, cx: crop.cx, cy: crop.cy };
}

$("background").addEventListener("load", () => { $("backgroundLayer").hidden = false; drawBackground(); });
$("background").addEventListener("error", () => { $("backgroundLayer").hidden = true; });
$("previewImage").addEventListener("load", drawRoi);
const resizeObserver = new ResizeObserver(() => {
  drawBackground();
  drawRoi();
  host.layoutChanged?.({ mode, width: shell.offsetWidth, height: shell.offsetHeight });
});
resizeObserver.observe(shell);
resizeObserver.observe($("preview"));

for (const field of document.querySelectorAll('input[name="backgroundMode"]')) {
  field.checked = field.value === config.backgroundMode;
  field.addEventListener("change", () => {
    config.backgroundMode = field.value;
    saveAppearance();
    syncBackground();
  });
}
for (const field of document.querySelectorAll('input[name="roiTarget"]')) {
  field.addEventListener("change", () => { roiTarget = field.value; drawRoi(); });
}
for (const [id, key] of [["roiX", "cx"], ["roiY", "cy"], ["roiZoom", "zoom"]]) {
  $(id).addEventListener("input", () => {
    rois[roiTarget][key] = Number($(id).value);
    drawRoi();
    drawBackground();
  });
}
$("resetRoi").addEventListener("click", () => {
  rois[roiTarget] = defaultRoi();
  drawRoi();
  drawBackground();
  announce("已重置裁剪");
});

const preview = $("preview");
let drag = null;
preview.addEventListener("pointerdown", (event) => {
  if (drag || event.button !== 0) return;
  const geometry = drawRoi();
  if (!geometry) return;
  drag = { ...geometry, x: event.clientX, y: event.clientY, id: event.pointerId };
  preview.setPointerCapture(event.pointerId);
});
preview.addEventListener("pointermove", (event) => {
  if (!drag || drag.id !== event.pointerId) return;
  rois[roiTarget].cx = clamp(drag.cx + (event.clientX - drag.x) / drag.w, 0, 1);
  rois[roiTarget].cy = clamp(drag.cy + (event.clientY - drag.y) / drag.h, 0, 1);
  drawRoi();
  drawBackground();
});
preview.addEventListener("lostpointercapture", () => { drag = null; });

function replaceImage(url, objectUrl = "") {
  if (localObjectUrl) URL.revokeObjectURL(localObjectUrl);
  localObjectUrl = objectUrl;
  imageUrl = url;
  rois.pill = defaultRoi();
  rois.card = defaultRoi();
  $("imageMessage").textContent = url ? "已选择背景图片" : "";
  syncBackground();
}

async function acceptImage(url, request, fromFile = false) {
  const image = new Image();
  image.src = url;
  try {
    await image.decode();
    if (image.width * image.height > 32_000_000) throw new Error("Image too large");
    if (request === imageRequest) {
      replaceImage(url, fromFile ? url : "");
      announce("已更新背景图片");
      return;
    }
  } catch {
    if (request === imageRequest) $("imageMessage").textContent = "图片无法读取或像素尺寸过大";
  }
  if (fromFile) URL.revokeObjectURL(url);
}

$("imageFile").addEventListener("change", (event) => {
  const file = event.currentTarget.files[0];
  event.currentTarget.value = "";
  if (!file) return;
  const request = ++imageRequest;
  if (!/^image\/(png|jpeg|webp|gif|bmp)$/.test(file.type) || file.size > 12 * 1024 * 1024) {
    $("imageMessage").textContent = "请选择不超过 12 MiB 的受支持图片";
    return;
  }
  void acceptImage(URL.createObjectURL(file), request, true);
});
$("nativeImage").addEventListener("click", async () => {
  const request = ++imageRequest;
  try {
    const src = await host.chooseBackground();
    if (src && request === imageRequest) await acceptImage(src, request);
  } catch {
    if (request === imageRequest) $("imageMessage").textContent = "无法打开图片";
  }
});
$("clearImage").addEventListener("click", async () => {
  const request = ++imageRequest;
  try {
    await host.clearBackground?.();
    if (request !== imageRequest) return;
    replaceImage("");
    ($("nativeImage").hidden ? $("imageFile") : $("nativeImage")).focus();
    announce("已清除背景图片");
  } catch { $("imageMessage").textContent = "无法清除图片"; }
});
$("nativeImage").hidden = !caps.nativeImages;
$("fileLabel").hidden = $("imageFile").hidden = Boolean(caps.nativeImages);
$("resetWindow").hidden = !caps.resetWindow;
$("resetWindow").addEventListener("click", async () => {
  try { await host.resetWindow(); announce("已重置窗口位置"); }
  catch { announce("窗口位置重置失败"); }
});
$("autostartRow").hidden = !caps.autostart;
$("autostart").addEventListener("change", async (event) => {
  const input = event.currentTarget;
  const requested = input.checked;
  input.disabled = true;
  try { input.checked = await host.setAutostart(requested); }
  catch { input.checked = !requested; announce("无法修改开机自启"); }
  finally { input.disabled = false; input.focus(); }
});
$("toggleConnection").hidden = !caps.demo;
$("toggleConnection").addEventListener("click", async () => {
  if (await command("connection")) $("toggleConnection").textContent = media.connected ? "模拟断开" : "模拟连接";
});

function mockCover(colorA, colorB) {
  const canvas = document.createElement("canvas");
  canvas.width = 240;
  canvas.height = 180;
  const ctx = canvas.getContext("2d");
  const gradient = ctx.createLinearGradient(0, 0, 240, 180);
  gradient.addColorStop(0, colorA);
  gradient.addColorStop(1, colorB);
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 240, 180);
  ctx.strokeStyle = "#ffffff9c";
  ctx.lineWidth = 2;
  for (const r of [26, 41, 57]) {
    ctx.beginPath();
    ctx.ellipse(120, 90, r * 1.4, r, -.5, 0, Math.PI * 2);
    ctx.stroke();
  }
  return canvas.toDataURL("image/png");
}

function makeDemoHost() {
  const tracks = [
    { id: "track-a", title: "极光示例", artist: "演示音源", cover: mockCover("#2964d3", "#d74f94") },
    { id: "track-b", title: "晨雾示例", artist: "演示音源", cover: mockCover("#285378", "#2fbc85") }
  ];
  let index = 0;
  let playing = false;
  let connected = true;
  let locked = "";
  let position = 0;
  let updatedAt = Date.now();
  const length = 86;

  function snapshot() {
    if (!connected) return { connected: false, controls: {}, sessions: [] };
    const track = tracks[index];
    const sourceId = locked || "demo-a";
    const sourceName = sourceId === "demo-a" ? "演示音源 A" : "演示音源 B";
    const trackId = sourceId + "/" + track.id;
    return {
      connected, locked, playing, position, updatedAt, duration: length, sourceName, trackId,
      title: track.title, artist: track.artist, cover: track.cover,
      controls: { play: true, previous: true, next: true, seek: sourceId === "demo-a" },
      sessions: ["demo-a", "demo-b"].map((id, i) => ({
        id, name: "演示音源 " + (i ? "B" : "A"), title: track.title, playing: playing && sourceId === id
      })),
      lyrics: { trackId, lines: [
        { t: 2, text: "同步测试 · 片段 1" }, { t: 10, text: "同步测试 · 片段 2" },
        { t: 19, text: "同步测试 · 片段 3" }, { t: 30, text: "同步测试 · 片段 4" },
        { t: 50, text: "同步测试 · 片段 5" }
      ] }
    };
  }

  return {
    capabilities: { demo: true },
    getSnapshot: snapshot,
    command(action, value) {
      const now = Date.now();
      if (playing) position = Math.min(length, position + (now - updatedAt) / 1000);
      if (action === "play") {
        if (position === length) position = 0;
        playing = !playing;
      }
      if (action === "next" || action === "previous") {
        const step = action === "next" ? 1 : -1;
        index = (index + step + tracks.length) % tracks.length;
        position = 0;
      }
      if (action === "seek") position = clamp(value, 0, length);
      if (action === "source") locked = value;
      if (action === "connection") { connected = !connected; playing = false; }
      updatedAt = now;
      return snapshot();
    }
  };
}

applyLook();
window.liquidGlassUI = {
  setMode,
  openSettings() { setMode("card"); setPanel("settings"); },
  setHostVisible(visible) { hostVisible = Boolean(visible); syncClock(); },
  applySnapshot
};
let pushed = false;
host.subscribe?.((snapshot) => { pushed = true; applySnapshot(snapshot); });
Promise.resolve().then(() => host.getSnapshot()).then((snapshot) => {
  if (!pushed) applySnapshot(snapshot);
}).catch(() => { if (!pushed) announce("媒体接入失败"); });
if (caps.autostart) {
  Promise.resolve().then(() => host.getAutostart()).then((value) => { $("autostart").checked = value; })
    .catch(() => { $("autostart").disabled = true; announce("无法读取开机自启状态"); });
}
```

## 5. 平台接入参考

### 媒体适配器

渲染层消费当前快照和操作结果。所有时间位置单位为秒，`updatedAt` 使用 Unix 毫秒。连接改变、换曲、暂停与定位均发布新快照。异步请求与事件并存时，宿主为快照提供单调递增的 `revision`，歌曲立即更换 `trackId`。标签与歌词作为文本渲染。

| 字段 | 示例或含义 |
| --- | --- |
| `connected, playing` | 连接与播放状态 |
| `trackId, revision` | 稳定曲目标识、快照修订号 |
| `title, artist, album, cover` | 文本和可显示的图片 URL |
| `position, duration, updatedAt, rate` | 已知位置、总时长、记录时刻和播放倍率 |
| `sourceName, locked, sessions` | 当前源名、锁定 ID 和 `{id,name,title,playing}` 列表 |
| `controls` | `{play,previous,next,seek,open}` 能力开关 |
| `lyrics` | `{trackId,status,lines:[{t,text}]}`，曲目标识对应当前快照 |
| `command(action, value)` | `play` 切换播放，`previous` / `next` 切曲，`seek` 参数为秒，`source` 参数为空字符串或音源 ID，`open` 交给桌面宿主 |

媒体接入只需实现前端的 `window.liquidMediaHost`。浏览器内可用自身的 `HTMLMediaElement` 驱动同一套界面。下面的函数接收存在的媒体元素和元数据读取函数，能直接供参考实现使用。将代码放到 `liquid.js` 之前，调用 `window.liquidMediaHost = mediaElementHost(element, metadata)`。元数据函数返回当前 `trackId`、`title`、`artist`、`album`、`cover` 和可选 `lyrics`，并可用 `media-metadata-change` 事件主动通知异步结果。

```javascript
function mediaElementHost(element, metadata) {
  let revision = 0;
  function getSnapshot() {
    const detail = metadata();
    const connected = Boolean(element.currentSrc && !element.error);
    const duration = Number.isFinite(element.duration) ? element.duration : 0;
    return {
      ...detail, revision: ++revision, connected, duration, sourceName: "当前页面",
      position: element.currentTime, playing: connected && !element.paused && !element.ended,
      updatedAt: Date.now(), rate: element.playbackRate,
      controls: { play: connected, seek: connected && duration > 0 && element.seekable.length > 0 },
      sessions: [], locked: ""
    };
  }
  return {
    getSnapshot,
    subscribe(publish) {
      const update = () => publish(getSnapshot());
      const events = ["loadstart", "loadedmetadata", "durationchange", "playing", "pause",
        "seeked", "ratechange", "ended", "emptied", "error", "media-metadata-change"];
      for (const name of events) element.addEventListener(name, update);
      return () => { for (const name of events) element.removeEventListener(name, update); };
    },
    async command(name, value) {
      if (name === "play") {
        if (element.paused) await element.play();
        else element.pause();
      } else if (name === "seek" && Number.isFinite(value)) {
        const ranges = element.seekable;
        const allowed = Array.from({ length: ranges.length },
          (_, i) => value >= ranges.start(i) && value <= ranges.end(i)).some(Boolean);
        if (!allowed) throw new Error("Position is outside seekable ranges");
        element.currentTime = value;
      } else if (name !== "source" || value) {
        throw new Error("Unsupported media command");
      }
      return getSnapshot();
    }
  };
}
```

### Windows 窗口、系统选择器和托盘

WebView 的原生 API 就绪后再发起调用。下面的接入脚本放在 `liquid.js` 之前。宿主实现表中快照协议，传给前端的背景数据为可解码图片 URL，取消时返回空字符串。宿主的各权限入口由应用持有，桥接只接受已定义的命令与数据类型。窗口移动和剪裁用宿主的窗口坐标，按监视器 DPI 换算 WebView 提供的 CSS 像素。

```javascript
document.documentElement.dataset.host = "desktop";

const desktopReady = window.pywebview?.api
  ? Promise.resolve(window.pywebview.api)
  : new Promise((resolve) => window.addEventListener("pywebviewready",
      () => resolve(window.pywebview.api), { once: true }));

const callDesktop = async (name, ...args) => {
  const api = await desktopReady;
  const operation = api[name];
  if (typeof operation !== "function") throw new Error("Unsupported desktop operation");
  return operation(...args);
};

window.liquidMediaHost = {
  capabilities: { nativeImages: true, resetWindow: true, autostart: true, openMedia: true },
  getSnapshot: () => callDesktop("get_ui_snapshot"),
  command: (action, value) => callDesktop("dispatch_media_action", action, value ?? null),
  chooseBackground: () => callDesktop("choose_background"),
  clearBackground: () => callDesktop("clear_background"),
  getAutostart: () => callDesktop("get_autostart"),
  setAutostart: (enabled) => callDesktop("set_autostart", enabled),
  resetWindow: () => callDesktop("reset_window_position"),
  subscribe(publish) {
    window.addEventListener("liquid-media-snapshot", (event) => publish(event.detail));
  },
  modeChanged(mode) {
    void callDesktop("set_widget_mode", mode).catch(console.error);
  },
  layoutChanged(bounds) {
    void callDesktop("set_content_size", bounds).catch(console.error);
  }
};

window.onLiquidTrayAction = (action) => {
  const ui = window.liquidGlassUI;
  if (!ui) return;
  if (action === "settings") ui.openSettings();
  else if (["pill", "card", "bubble"].includes(action)) ui.setMode(action);
};
window.onLiquidWindowVisibility = (visible) => window.liquidGlassUI?.setHostVisible(visible);
```

宿主从桌面组件自己的窗口线程执行置顶、透明、显示或隐藏操作，并向渲染端同步可见性。形态变更时，宿主先按目标形态和工作区确定宽度，随后用该形态的内容测量值确定高度。设置面板可用 `ResizeObserver` 汇报内容尺寸，宿主丢弃旧形态的测量值，并对相同尺寸去重。拖曳期间以同一坐标单位计算，结束后按下面的方法吸附可见外壳，宿主最后加上窗口装饰或透明净空。

```javascript
function dockToEdge(rect, area, margin = 6) {
  const { x, y, width, height } = rect;
  const { left, top, right, bottom } = area;
  const cx = x + width / 2;
  const cy = y + height / 2;
  const candidates = [
    ["left", Math.abs(cx - left)], ["right", Math.abs(right - cx)],
    ["top", Math.abs(cy - top)], ["bottom", Math.abs(bottom - cy)]
  ];
  const [edge] = candidates.reduce((a, b) => a[1] <= b[1] ? a : b);
  const xMin = left + margin;
  const yMin = top + margin;
  const xMax = Math.max(xMin, right - width - margin);
  const yMax = Math.max(yMin, bottom - height - margin);
  return {
    edge,
    x: edge === "left" ? xMin : edge === "right" ? xMax : Math.min(xMax, Math.max(xMin, x)),
    y: edge === "top" ? yMin : edge === "bottom" ? yMax : Math.min(yMax, Math.max(yMin, y))
  };
}
```

下面是托盘菜单构建参考。传入的 `dispatch` 将动作投递到宿主事件线程。初次创建托盘图标时传入此菜单，状态通过 `is_visible`、`is_autostart` 和 `is_media_open` 读取。由宿主处理重启、退出和窗口归位。形态和设置指令交给前面的 `onLiquidTrayAction`。

```python
from pystray import Menu, MenuItem


def make_tray_menu(dispatch, is_visible, is_autostart, is_media_open):
    def send(command):
        def on_click(_icon, _item):
            dispatch(command)
        return on_click

    return Menu(
        MenuItem(lambda _: "隐藏浮窗" if is_visible() else "显示浮窗",
                 send("toggle_visible"), default=True),
        Menu.SEPARATOR,
        MenuItem("胶囊", send("pill")),
        MenuItem("展开卡片", send("card")),
        MenuItem("贴边迷你球", send("bubble")),
        Menu.SEPARATOR,
        MenuItem("外观设置", send("settings")),
        MenuItem(lambda _: "最小化媒体窗口" if is_media_open() else "打开媒体窗口",
                 send("open_media")),
        MenuItem("重置到顶部居中", send("reset_position")),
        MenuItem("开机自启", send("toggle_autostart"), checked=lambda _: is_autostart()),
        Menu.SEPARATOR,
        MenuItem("重启", send("restart")),
        MenuItem("退出", send("quit")),
    )
```

### 动态光场接入

在图像之上、反射层之下挂装饰性 WebGL 画布。以 CSS 光场作后备，成功绘制首帧后才显示画布。传入 WebGL 的四路颜色以线性或 sRGB 约定统一，入口完成一次明确转换。以下函数每帧接收当前时间与目标参数，输出色彩变化与动态时间。渲染循环在宿主不可见时停止，减弱动态状态只在取色或参数变更时绘制静帧。

```javascript
function stepGlassFrame(frame, targetColors, now, options) {
  const lastTime = Number.isFinite(frame.time) ? frame.time : now;
  const dt = Math.min(.05, Math.max(0, (now - lastTime) / 1000));
  const factor = options.reduced ? 1 : 1 - Math.exp(-3 * dt);
  const keys = ["base", "primary", "secondary", "accent"];
  const colors = Object.fromEntries(keys.map((key) => [
    key, targetColors[key].map((value, i) => {
      const start = frame.colors[key][i];
      return start + (value - start) * factor;
    })
  ]));
  return {
    colors, time: now,
    phase: frame.phase + (options.dynamic && !options.reduced ? dt * options.speed : 0)
  };
}
```

监听画布的 `webglcontextlost`，调用事件的 `preventDefault()` 允许恢复，并暂停绘制、重新显示 CSS 光场。监听 `webglcontextrestored` 后重建着色器、纹理、缓冲区和 uniform 引用，再重新展示画布。窗口在隐藏后回到前台时重置帧时钟。 [6]

## 6. 界面验收

| 检查项 | 操作与预期 |
| --- | --- |
| 形态与窗口 | 鼠标、键盘、触屏逐一从胶囊、卡片、迷你球互切。形态切换后焦点仍可见，按钮可继续操作。Windows 从托盘再次打开时恢复到可达位置。 |
| 媒体与进度 | 检查未连接、超长歌名、无封面、暂停、快速切曲、总时长未知、音源不可定位。拖动及键盘定位只在支持时生效。 |
| 音源与歌词 | 从自动跟随切到锁定，再切回自动。选项支持键盘。切曲期间返回的旧歌词不出现。手动滚动后保持浏览位置，点击返回后高亮当前行。 |
| 配色与裁剪 | 切换深浅色，分别用纯白、纯黑、低饱和度与高饱和度图片检查文字。横竖图都应覆盖目标。胶囊与卡片裁剪互相独立，重置只影响当前目标。 |
| 键盘与降级 | Tab 可到达显式展开入口、表单与主要操作。Esc 关闭面板。开启减弱动态、强制颜色，以及禁用 WebGL 或 CSS 模糊，确认文字、图标与控制仍可辨认。 |
| 响应式与性能 | 320 px 窄窗、短视口、不同 DPI 和屏幕缩放下确认无横向溢出。暂停、隐藏或最小化后检查持续绘制是否停下。 |
| 失败反馈 | 取消文件选择、加载损坏图片、操作被媒体源拒绝时，已生效状态可恢复且错误说明可读。 |

浏览器示例把外观参数写入本地存储，自定义图片和裁剪在当前会话使用。正式产品若需要跨会话保留图片与 ROI，可在桌面使用应用数据目录，在网页使用 IndexedDB，并为用户提供清除入口。

## 参考资料

1. W3C WCAG 2.2 的文字对比度、非文本对比度与目标尺寸标准。[1]
2. MDN 的 CSS 背景滤镜说明。[2]
3. MDN 的系统减弱动态偏好说明。[3]
4. Microsoft 的 WebView2 背景透明度接口。[4]
5. MDN 的 Media Session API。[5]
6. MDN 的 WebGL 上下文丢失事件。[6]

[1]: https://www.w3.org/TR/WCAG22/
[2]: https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/backdrop-filter
[3]: https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion
[4]: https://learn.microsoft.com/en-us/dotnet/api/microsoft.web.webview2.core.corewebview2controller.defaultbackgroundcolor
[5]: https://developer.mozilla.org/en-US/docs/Web/API/Media_Session_API
[6]: https://developer.mozilla.org/en-US/docs/Web/API/HTMLCanvasElement/webglcontextlost
