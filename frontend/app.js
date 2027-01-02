/**
 * Windows Fluid Cloud Desktop App Frontend Controller.
 * Connects to Python backend via pywebview event pushes (SMTC + Lyrics + System Theme + Tray).
 */
(function () {
  const PAD = 24; // matches CSS --pad (room for anti-gravity float, 3D tilt & shadows)
  const MAX_TILT = 5; // -5deg ~ +5deg
  const MORPH_DURATION_MS = 650;
  const reducedMotion = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  const SIZES = {
    pill: { w: 362, h: 62, r: 31 },
    cardBase: { w: 356, h: 218, r: 26 },
    bubble: { w: 60, h: 60, r: 30 },
    notify: { w: 362, h: 62, r: 31 },
  };
  const DEFAULT_NOTIF_WHITELIST = ["QQ", "WeChat", "DingTalk", "Feishu", "Telegram"];
  const PLAY_SVG = '<polygon points="6,4 20,12 6,20"/>';
  const PAUSE_SVG = '<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>';
  const BUBBLE_CIRCUMFERENCE = 2 * Math.PI * 26;

  const els = {
    stage: document.getElementById("stage"),
    stage3d: document.getElementById("stage3d"),
    shell: document.getElementById("cloudShell"),
    bgImageLayer: document.getElementById("bgImageLayer"),
    bgImageEl: document.getElementById("bgImageEl"),
    canvas: document.getElementById("glCanvas"),
    pillView: document.getElementById("pillView"),
    pillDragHandle: document.getElementById("pillDragHandle"),
    cardView: document.getElementById("cardView"),
    bubbleView: document.getElementById("bubbleView"),

    pillCover: document.getElementById("pillCover"),
    pillCoverFallback: document.getElementById("pillCoverFallback"),
    pillTitle: document.getElementById("pillTitle"),
    pillSub: document.getElementById("pillSub"),
    pillWave: document.getElementById("pillWave"),
    pillPlayBtn: document.getElementById("pillPlayBtn"),
    pillPlayIcon: document.getElementById("pillPlayIcon"),
    pillBubbleBtn: document.getElementById("pillBubbleBtn"),

    cardTabBar: document.getElementById("cardTabBar"),
    cardTabPill: document.getElementById("cardTabPill"),
    cardQuotaLowDot: document.getElementById("cardQuotaLowDot"),
    cardMusicPane: document.getElementById("cardMusicPane"),
    cardQuotaPane: document.getElementById("cardQuotaPane"),
    quotaSummaryText: document.getElementById("quotaSummaryText"),
    quotaRefreshBtn: document.getElementById("quotaRefreshBtn"),
    cardQuotaGrid: document.getElementById("cardQuotaGrid"),
    cardQuotaEmpty: document.getElementById("cardQuotaEmpty"),
    quotaOpenSettingsBtn: document.getElementById("quotaOpenSettingsBtn"),
    quotaDetailCard: document.getElementById("quotaDetailCard"),

    sourceBtn: document.getElementById("sourceBtn"),
    sourceName: document.getElementById("sourceName"),
    sourcePopover: document.getElementById("sourcePopover"),
    sourceList: document.getElementById("sourceList"),

    pinBtn: document.getElementById("pinBtn"),
    settingsBtn: document.getElementById("settingsBtn"),
    collapseBtn: document.getElementById("collapseBtn"),
    bubbleBtn: document.getElementById("bubbleBtn"),

    cardCover: document.getElementById("cardCover"),
    cardCoverFallback: document.getElementById("cardCoverFallback"),
    cardTitle: document.getElementById("cardTitle"),
    cardArtist: document.getElementById("cardArtist"),
    cardInlineLyric: document.getElementById("cardInlineLyric"),

    lyricsPanel: document.getElementById("lyricsPanel"),
    lyricsContent: document.getElementById("lyricsContent"),
    lyricsToggleBtn: document.getElementById("lyricsToggleBtn"),

    progressWrap: document.getElementById("progressWrap"),
    progressBarTrack: document.getElementById("progressBarTrack"),
    progressTooltip: document.getElementById("progressTooltip"),
    progressSeek: document.getElementById("progressSeek"),
    timeCurrent: document.getElementById("timeCurrent"),
    timeDuration: document.getElementById("timeDuration"),

    prevBtn: document.getElementById("prevBtn"),
    mainPlayBtn: document.getElementById("mainPlayBtn"),
    mainPlayIcon: document.getElementById("mainPlayIcon"),
    nextBtn: document.getElementById("nextBtn"),
    openAppBtn: document.getElementById("openAppBtn"),

    bubbleCover: document.getElementById("bubbleCover"),
    bubbleCoverFallback: document.getElementById("bubbleCoverFallback"),
    bubbleDragHandle: document.getElementById("bubbleDragHandle"),
    bubbleProgressRing: document.getElementById("bubbleProgressRing"),
    bubblePulseRing: document.getElementById("bubblePulseRing"),
    bubbleNotifRing: document.getElementById("bubbleNotifRing"),
    bubbleBadge: document.getElementById("bubbleBadge"),
    bubbleWave: document.getElementById("bubbleWave"),

    shakeStageFxSvg: document.getElementById("shakeStageFxSvg"),
    shakeRippleGroup: document.getElementById("shakeRippleGroup"),
    shakePrismSweep: document.getElementById("shakePrismSweep"),
    shakeInternalWave1: document.getElementById("shakeInternalWave1"),
    shakeInternalWave2: document.getElementById("shakeInternalWave2"),
    shakeBlob1: document.getElementById("shakeBlob1"),
    shakeBlob2: document.getElementById("shakeBlob2"),
    shakeBlob3: document.getElementById("shakeBlob3"),
    warpTurbulence: document.getElementById("warpTurbulence"),
    warpDisplacement: document.getElementById("warpDisplacement"),
    cardTrackRow: document.querySelector("#cardMusicPane .track-row"),
    pillCoverWrap: document.querySelector("#pillView .pill-cover-wrap"),
    pillText: document.querySelector("#pillView .pill-text"),

    pillNotifDockWrap: document.getElementById("pillNotifDockWrap"),
    pillNotifDock: document.getElementById("pillNotifDock"),
    pillNotifDockIcon: document.getElementById("pillNotifDockIcon"),
    pillNotifDockCount: document.getElementById("pillNotifDockCount"),

    notifyView: document.getElementById("notifyView"),
    notifySheenSweep: document.getElementById("notifySheenSweep"),
    notifyRimPulse: document.getElementById("notifyRimPulse"),
    notifyCountdownFill: document.getElementById("notifyCountdownFill"),
    notifyIconPod: document.getElementById("notifyIconPod"),
    notifyAppIcon: document.getElementById("notifyAppIcon"),
    notifyCountBadge: document.getElementById("notifyCountBadge"),
    notifyAppName: document.getElementById("notifyAppName"),
    notifyStatusText: document.getElementById("notifyStatusText"),
    notifOpenBtn: document.getElementById("notifOpenBtn"),
    notifDismissBtn: document.getElementById("notifDismissBtn"),

    toast: document.getElementById("toast"),
  };

  const PLASMA_PALETTE = (window.LiquidGL && window.LiquidGL.PLASMA_PALETTE) || {
    base: [0.08, 0.02, 0.08],
    primary: [1.00, 0.22, 0.58],
    secondary: [1.00, 0.62, 0.12],
    accent: [0.48, 0.18, 1.00],
  };

  const PLASMA_LIGHT = {
    base: [1.00, 0.94, 0.96],
    primary: [1.00, 0.54, 0.71],
    secondary: [0.72, 0.82, 1.00],
    accent: [0.84, 0.71, 1.00],
  };

  const SYSTEM_LIGHT = {
    base: [0.97, 0.96, 1.00],
    primary: [0.55, 0.74, 0.98],
    secondary: [0.68, 0.88, 0.98],
    accent: [0.78, 0.72, 0.98],
  };

  const THEME_MODE_LABELS = {
    plasma: "霓虹熔岩",
    adaptive: "自适应动态调整",
    system: "系统主题配色",
  };

  const BG_MODE_LABELS = {
    none: "无底图",
    custom: "自定义图片",
    cover: "跟随封面",
  };

  const DEFAULT_ROI = { cx: 0.5, cy: 0.5, zoom: 1.0 };

  const state = {
    mode: "pill", // 'pill' | 'expanded' | 'bubble'
    edge: "top", // 'top' | 'bottom' | 'left' | 'right'
    activeTab: "music", // 'music' | 'quota'
    quotas: [],
    quotaRefreshing: false,
    selectedQuotaId: null,
    config: {
      appearanceMode: "system",
      themeMode: "plasma",
      glassAlpha: 0.78,
      liquidOpacity: 0.78,
      bgOpacity: 0.45,
      bgImageMode: "none",
      bgImagePath: "",
      bgRoiPill: { ...DEFAULT_ROI },
      bgRoiCard: { ...DEFAULT_ROI },
      blur: 3.0,
      liquidDynamic: true,
      liquidSpeed: 0.55,
      refract: 0.65,
      dispersion: 0.80,
      gloss: 1.15,
      frost: 0.28,
      pinned: false,
      showLyricsPanel: false,
      hoverExpand: true,
      floatEnabled: true,
      shakeToSkip: true,
      reducedMotion: false,
      gameMode: {
        autoDetectFullscreen: true,
        clickThrough: true,
        includeProcesses: [],
        excludeProcesses: ["chrome.exe", "msedge.exe", "PotPlayerMini64.exe"],
      },
      notifications: {
        enabled: true,
        expandDurationSec: 3,
        mergeWindowSec: 5,
        whitelist: [...DEFAULT_NOTIF_WHITELIST],
      },
    },
    notification: {
      enabled: true,
      expandDurationSec: 3,
      mergeWindowSec: 5,
      whitelist: [...DEFAULT_NOTIF_WHITELIST],
      expanded: false,
      returnMode: "pill",
      activeAppId: null,
      lastRevision: null,
      unreadMap: new Map(),
      totalUnreadOverride: null,
      countdownTotalMs: 3000,
      countdownRemainingMs: 0,
      countdownLastTick: 0,
      countdownPaused: false,
      countdownRafId: null,
      pulseFlashTimer: null,
      actionInFlight: false,
      hydrated: false,
      lastBubblePointerUpAt: 0,
    },
    gameMode: {
      active: false,
      manual: false,
      reason: "",
      processName: "",
      clickThrough: false,
    },
    customBgDataUrl: "",
    bgImgNatural: { w: 0, h: 0 },
    bgActiveSrc: "",
    lastBackdropVisible: null,
    autoStart: false,
    systemTheme: null,
    coverPalette: null,
    coverPaletteLight: null,
    extractedCoverKey: "",
    bootstrapStarted: false,
    standaloneInitDone: false,
    windowVisible: true,
    progressTimer: null,
    renderedPlaying: null,
    lyricNodes: [],
    highlightedLyricIdx: -1,
    media: {
      connected: false,
      appId: "",
      appName: "未检测到媒体源",
      lockedAppId: null,
      sessions: [],
      title: "",
      artist: "",
      album: "",
      cover: "",
      coverHash: "",
      isPlaying: false,
      position: 0,
      duration: 0,
      startTime: 0,
      minSeekTime: 0,
      maxSeekTime: 0,
      lastUpdatedMs: Date.now(),
      playbackRate: 1.0,
      controls: { play: false, pause: false, toggle: false, next: false, prev: false, seek: false },
    },
    lyrics: { key: "", source: "none", lines: [] },
    activeLyricIdx: -1,
    sourceOpen: false,

    // Optimistic lock to prevent stale SMTC snapshot from reverting Play/Pause clicks
    pendingPlayUntil: 0,
    expectedPlaying: null,
    lastPushAt: 0,
    configSaveTimer: null,
    pendingConfig: {},
    configSaveInFlight: false,
    windowBoundsInFlight: false,
    windowBoundsPromise: null,
    pendingWindowBounds: null,

    // Window rect & work area in screen pixels
    winRect: { x: 0, y: 8, w: SIZES.pill.w, h: SIZES.pill.h },
    workArea: { left: 0, top: 0, width: 1920, height: 1040 },

    // Quota detail card desired visibility (drives hover expand / collapse animation)
    quotaDetailDesired: false,
    quotaDetailItemId: "",

    // Timers
    hoverExpandTimer: null,
    idleCollapseTimer: null,
    isPointerInside: false,
    isDragging: false,
    isSeeking: false,
    canSeek: false,
    seekPreviewSec: 0,
    pendingSeekTarget: null,
    pendingSeekUntil: 0,

    // Morph state
    isMorphing: false,
    morphResizing: false,
    morphToken: 0,
    morphSettleTimer: null,
    crossfadeTimer: null,
    notifyExitTimer: null,
    morphTargetRect: null,
    morphTargetRadius: SIZES.pill.r,
  };

  const liquid = new window.LiquidGL(els.canvas, els.shell);
  liquid.onShellRect = (x, y, w, h, r) => {
    if (state.morphResizing) return;
    if (typeof shakeCtrl !== "undefined" && shakeCtrl && shakeCtrl.isActive()) return;
    const a = api();
    if (a && a.update_backdrop_clip) {
      const radius = typeof r === "number" && isFinite(r) ? r : currentRadius();
      a.update_backdrop_clip(x, y, w, h, radius).catch(() => {});
    }
  };

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function queueWindowBounds(rect, radius, pad = null, clip = null) {
    const a = api();
    if (!a || !a.set_window_bounds) return Promise.resolve();
    state.pendingWindowBounds = { x: rect.x, y: rect.y, w: rect.w, h: rect.h, radius, pad, clip };
    if (state.windowBoundsInFlight) return state.windowBoundsPromise || Promise.resolve();

    state.windowBoundsInFlight = true;
    const drain = async () => {
      try {
        while (state.pendingWindowBounds) {
          const bounds = state.pendingWindowBounds;
          state.pendingWindowBounds = null;
          try {
            await a.set_window_bounds(bounds.x, bounds.y, bounds.w, bounds.h, bounds.radius, bounds.pad, bounds.clip);
          } catch (_) {}
        }
      } finally {
        state.windowBoundsInFlight = false;
        state.windowBoundsPromise = null;
      }
    };
    state.windowBoundsPromise = drain();
    return state.windowBoundsPromise;
  }

  function formatTime(sec) {
    if (!isFinite(sec) || sec < 0) return "00:00";
    const s = Math.floor(sec);
    return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  }

  function showToast(msg) {
    if (!msg) return;
    els.toast.textContent = msg;
    els.toast.classList.remove("hidden");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => els.toast.classList.add("hidden"), 2000);
  }

  function setTextIfChanged(element, text) {
    if (element.textContent !== text) element.textContent = text;
  }

  function isReducedMotionActive() {
    return Boolean(state.config.reducedMotion) || Boolean(reducedMotion.matches);
  }

  function applyReducedMotionUI() {
    const active = isReducedMotionActive();
    document.documentElement.classList.toggle("reduced-motion", active);
    if (active) {
      if (els.stage3d) els.stage3d.style.transform = "";
      if (state.isMorphing) cancelActiveMorph(true);
    }
    liquid.setParams({ reducedMotion: active });
  }

  function syncProgressTimer() {
    const needed = state.windowVisible && !document.hidden && !state.gameMode.active && state.media.connected && state.media.isPlaying;
    if (needed && state.progressTimer === null) {
      state.progressTimer = setInterval(updateLiveProgressAndLyrics, 50);
    } else if (!needed && state.progressTimer !== null) {
      clearInterval(state.progressTimer);
      state.progressTimer = null;
    }
  }

  // =========================================================================
  // Theme Color Engine (Plasma / Adaptive Cover / Windows System)
  // =========================================================================
  function rgbToHsl(r, g, b) {
    r /= 255; g /= 255; b /= 255;
    const max = Math.max(r, g, b), min = Math.min(r, g, b);
    let h = 0, s = 0, l = (max + min) / 2;
    if (max !== min) {
      const d = max - min;
      s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
      switch (max) {
        case r: h = (g - b) / d + (g < b ? 6 : 0); break;
        case g: h = (b - r) / d + 2; break;
        case b: h = (r - g) / d + 4; break;
      }
      h /= 6;
    }
    return [h, s, l];
  }

  function hslToRgbNorm(h, s, l) {
    h = ((h % 1) + 1) % 1;
    const hue2rgb = (p, q, t) => {
      if (t < 0) t += 1;
      if (t > 1) t -= 1;
      if (t < 1 / 6) return p + (q - p) * 6 * t;
      if (t < 1 / 2) return q;
      if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
      return p;
    };
    let r, g, b;
    if (s === 0) {
      r = g = b = l;
    } else {
      const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
      const p = 2 * l - q;
      r = hue2rgb(p, q, h + 1 / 3);
      g = hue2rgb(p, q, h);
      b = hue2rgb(p, q, h - 1 / 3);
    }
    return [r, g, b];
  }

  function rgbNormToBytes(rgb) {
    return [
      Math.round(Math.min(1, Math.max(0, rgb[0])) * 255),
      Math.round(Math.min(1, Math.max(0, rgb[1])) * 255),
      Math.round(Math.min(1, Math.max(0, rgb[2])) * 255),
    ];
  }

  function rgbNormToHex(rgb) {
    const [r, g, b] = rgbNormToBytes(rgb);
    return `#${r.toString(16).padStart(2, "0")}${g.toString(16).padStart(2, "0")}${b.toString(16).padStart(2, "0")}`.toUpperCase();
  }

  function rgbNormToCss(rgb, alpha = 1) {
    const [r, g, b] = rgbNormToBytes(rgb);
    return alpha < 1 ? `rgba(${r}, ${g}, ${b}, ${alpha})` : `rgb(${r}, ${g}, ${b})`;
  }

  function extractLiquidGlassPalette(img) {
    const sampleSize = 48;
    const offCanvas = document.createElement("canvas");
    offCanvas.width = sampleSize;
    offCanvas.height = sampleSize;
    const ctx = offCanvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, sampleSize, sampleSize);

    const { data } = ctx.getImageData(0, 0, sampleSize, sampleSize);
    const bucketCount = 12;
    const buckets = Array.from({ length: bucketCount }, () => ({
      weight: 0, hSin: 0, hCos: 0, sSum: 0, lSum: 0,
    }));

    let avgR = 0, avgG = 0, avgB = 0, totalPx = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] < 128) continue;
      const r = data[i], g = data[i + 1], b = data[i + 2];
      avgR += r; avgG += g; avgB += b; totalPx++;

      const [h, s, l] = rgbToHsl(r, g, b);
      if (l < 0.08 || l > 0.94) continue;

      const vibrancy = (s * s * 2.4 + 0.12) * (1.0 - Math.abs(l - 0.52) * 1.3);
      const idx = Math.floor(h * bucketCount) % bucketCount;
      const bkt = buckets[idx];
      const angle = h * Math.PI * 2;
      bkt.weight += vibrancy;
      bkt.hSin += Math.sin(angle) * vibrancy;
      bkt.hCos += Math.cos(angle) * vibrancy;
      bkt.sSum += s * vibrancy;
      bkt.lSum += l * vibrancy;
    }

    const ranked = buckets
      .filter((b) => b.weight > 0.01)
      .map((b) => {
        let h = Math.atan2(b.hSin, b.hCos) / (Math.PI * 2);
        if (h < 0) h += 1;
        return { weight: b.weight, h, s: b.sSum / b.weight, l: b.lSum / b.weight };
      })
      .sort((a, b) => b.weight - a.weight);

    if (ranked.length === 0) {
      const [h] = totalPx > 0 ? rgbToHsl(avgR / totalPx, avgG / totalPx, avgB / totalPx) : [0.55];
      ranked.push({ h, s: 0.45, l: 0.55, weight: 1 });
    }

    const hueDist = (h1, h2) => {
      const d = Math.abs(h1 - h2);
      return Math.min(d, 1 - d);
    };

    const c1 = ranked[0];
    const primaryH = c1.h;
    const primaryS = Math.min(0.98, Math.max(0.68, c1.s * 1.25));
    const primaryL = Math.min(0.66, Math.max(0.50, c1.l * 1.05));

    const c2 = ranked.find((c) => hueDist(c.h, primaryH) > 0.14);
    const secondaryH = c2 ? c2.h : (primaryH + 0.18) % 1;
    const secondaryS = c2 ? Math.min(0.96, Math.max(0.65, c2.s * 1.2)) : 0.85;
    const secondaryL = c2 ? Math.min(0.64, Math.max(0.46, c2.l)) : 0.54;

    const c3 = ranked.find((c) => hueDist(c.h, primaryH) > 0.12 && hueDist(c.h, secondaryH) > 0.12);
    const accentH = c3 ? c3.h : (secondaryH + 0.12) % 1;
    const accentS = c3 ? Math.min(0.95, Math.max(0.62, c3.s * 1.15)) : 0.80;
    const accentL = 0.62;

    return {
      dark: {
        base: hslToRgbNorm(primaryH, Math.min(0.65, primaryS * 0.7), 0.065),
        primary: hslToRgbNorm(primaryH, primaryS, primaryL),
        secondary: hslToRgbNorm(secondaryH, secondaryS, secondaryL),
        accent: hslToRgbNorm(accentH, accentS, accentL),
      },
      light: {
        base: hslToRgbNorm(primaryH, 0.65, 0.96),
        primary: hslToRgbNorm(primaryH, 0.66, 0.78),
        secondary: hslToRgbNorm(secondaryH, 0.62, 0.82),
        accent: hslToRgbNorm(accentH, 0.65, 0.86),
      },
    };
  }

  function systemThemeToLiquidPalette(sysTheme, isDark = true) {
    if (!isDark) return SYSTEM_LIGHT;
    if (!sysTheme) {
      return {
        base: [0.02, 0.05, 0.11],
        primary: [0.15, 0.58, 0.96],
        secondary: [0.42, 0.78, 0.99],
        accent: [0.35, 0.42, 0.92],
      };
    }
    return {
      base: Array.isArray(sysTheme.bg) ? sysTheme.bg : [0.03, 0.05, 0.10],
      primary: Array.isArray(sysTheme.c1) ? sysTheme.c1 : [0.15, 0.58, 0.96],
      secondary: Array.isArray(sysTheme.c2) ? sysTheme.c2 : [0.42, 0.78, 0.99],
      accent: Array.isArray(sysTheme.c3) ? sysTheme.c3 : [0.35, 0.42, 0.92],
    };
  }

  function persistActiveVisualSnapshot(palette, isDark) {
    try {
      const payload = {
        isDark: Boolean(isDark),
        appearanceMode: state.config.appearanceMode || "system",
        themeMode: state.config.themeMode || "plasma",
        palette: {
          base: [...palette.base],
          primary: [...palette.primary],
          secondary: [...palette.secondary],
          accent: [...palette.accent],
        },
        coverKey: state.extractedCoverKey || "",
        coverColors: (state.coverPalette && state.coverPaletteLight)
          ? { dark: state.coverPalette, light: state.coverPaletteLight }
          : null,
        updatedAt: Date.now(),
      };
      localStorage.setItem("luminaflux.activeVisualState", JSON.stringify(payload));
    } catch (_) {}
  }

  function applyResolvedPalette(palette, _label, isDark = true) {
    const root = document.documentElement.style;
    const baseBytes = rgbNormToBytes(palette.base);
    const priBytes = rgbNormToBytes(palette.primary);
    const secBytes = rgbNormToBytes(palette.secondary);
    const accBytes = rgbNormToBytes(palette.accent);

    root.setProperty("--theme-base-rgb", baseBytes.join(", "));
    root.setProperty("--accent-1", rgbNormToHex(palette.primary));
    root.setProperty("--accent-2", rgbNormToHex(palette.secondary));
    root.setProperty("--accent-1-rgb", priBytes.join(", "));
    root.setProperty("--accent-2-rgb", secBytes.join(", "));
    root.setProperty("--accent-3-rgb", accBytes.join(", "));
    root.setProperty("--glow-color", rgbNormToCss(palette.primary, 0.38));
    root.setProperty("--fab-text", "#ffffff");
    document.body.classList.toggle("theme-light", !isDark);
    document.documentElement.dataset.theme = isDark ? "dark" : "light";

    persistActiveVisualSnapshot(palette, isDark);
    liquid.setPalette(palette);
  }

  function getEffectiveIsDark() {
    const appMode = state.config.appearanceMode || "system";
    if (appMode === "light") return false;
    if (appMode === "dark") return true;
    return state.systemTheme ? Boolean(state.systemTheme.isDark) : true;
  }

  function resolveAndApplyActiveTheme() {
    const mode = THEME_MODE_LABELS[state.config.themeMode] ? state.config.themeMode : "plasma";
    const isDark = getEffectiveIsDark();

    if (mode === "plasma") {
      applyResolvedPalette(isDark ? PLASMA_PALETTE : PLASMA_LIGHT, "霓虹熔岩", isDark);
    } else if (mode === "adaptive") {
      const hasCover = Boolean(state.media.connected && state.media.cover && state.coverPalette);
      if (hasCover) {
        applyResolvedPalette(isDark ? state.coverPalette : (state.coverPaletteLight || state.coverPalette), "封面自适应", isDark);
      } else {
        applyResolvedPalette(
          systemThemeToLiquidPalette(state.systemTheme, isDark),
          "自适应 · 系统主题",
          isDark
        );
      }
    } else {
      const sys = state.systemTheme;
      applyResolvedPalette(
        systemThemeToLiquidPalette(sys, isDark),
        (sys && sys.label) || "Windows 系统主题",
        isDark
      );
    }
    if (state.notification && state.notification.expanded && state.notification.activeAppId) {
      const activeRec = state.notification.unreadMap.get(state.notification.activeAppId);
      const helper = window.LuminaNotifications;
      if (activeRec && helper) {
        const resolved = helper.resolveNotificationVisual(activeRec);
        applyNotificationAccent(resolved, true);
      }
    }
  }

  function applyTheme(theme) {
    if (!theme) return;
    state.systemTheme = theme;
    resolveAndApplyActiveTheme();
  }

  function updateCoverPaletteAsync(coverSrc, coverHash) {
    if (!coverSrc) {
      if (state.coverPalette !== null || state.extractedCoverKey !== "") {
        state.coverPalette = null;
        state.coverPaletteLight = null;
        state.extractedCoverKey = "";
        if (state.config.themeMode === "adaptive") resolveAndApplyActiveTheme();
      }
      return;
    }
    const key = coverHash || coverSrc.slice(0, 96);
    if (key === state.extractedCoverKey) return;
    state.extractedCoverKey = key;

    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      try {
        const extracted = extractLiquidGlassPalette(img);
        if (state.extractedCoverKey === key) {
          state.coverPalette = extracted.dark;
          state.coverPaletteLight = extracted.light;
          if (state.config.themeMode === "adaptive") resolveAndApplyActiveTheme();
        }
      } catch (err) {
        // Ignore CORS-tainted covers and fall back to system theme
      }
    };
    img.src = coverSrc;
  }

  function applyFloatEnabled(enabled) {
    const on = Boolean(enabled);
    if (els.stage) els.stage.classList.toggle("is-paused", !on);
    if (els.shell) els.shell.classList.toggle("is-floating", on);
  }

  function normalizeRoi(roi) {
    if (!roi || typeof roi !== "object") return { ...DEFAULT_ROI };
    const cx = Number(roi.cx);
    const cy = Number(roi.cy);
    const zoom = Number(roi.zoom);
    return {
      cx: Math.max(0, Math.min(1, isFinite(cx) ? cx : 0.5)),
      cy: Math.max(0, Math.min(1, isFinite(cy) ? cy : 0.5)),
      zoom: Math.max(1, Math.min(4, isFinite(zoom) ? zoom : 1.0)),
    };
  }

  function clampRoiForAspect(roi, imgW, imgH, boxW, boxH) {
    const r = normalizeRoi(roi);
    if (imgW <= 0 || imgH <= 0 || boxW <= 0 || boxH <= 0) {
      return { ...r, drawW: 0, drawH: 0, visW: 1, visH: 1 };
    }
    const baseScale = Math.max(boxW / imgW, boxH / imgH);
    const drawW = imgW * baseScale * r.zoom;
    const drawH = imgH * baseScale * r.zoom;
    const visW = Math.min(1, boxW / drawW);
    const visH = Math.min(1, boxH / drawH);
    const cx = Math.max(visW / 2, Math.min(1 - visW / 2, r.cx));
    const cy = Math.max(visH / 2, Math.min(1 - visH / 2, r.cy));
    return { cx, cy, zoom: r.zoom, drawW, drawH, visW, visH };
  }

  function layoutBgImage() {
    const imgEl = els.bgImageEl;
    if (!imgEl || !state.bgActiveSrc) return;
    const cw = els.shell ? (els.shell.offsetWidth || 0) : 0;
    const ch = els.shell ? (els.shell.offsetHeight || 0) : 0;
    const W = state.bgImgNatural.w || imgEl.naturalWidth || 0;
    const H = state.bgImgNatural.h || imgEl.naturalHeight || 0;
    if (cw <= 0 || ch <= 0 || W <= 0 || H <= 0) return;

    let roi = DEFAULT_ROI;
    if (state.config.bgImageMode === "custom") {
      roi = state.mode === "pill" ? state.config.bgRoiPill : state.config.bgRoiCard;
    }
    const clamped = clampRoiForAspect(roi, W, H, cw, ch);
    imgEl.style.width = `${clamped.drawW.toFixed(2)}px`;
    imgEl.style.height = `${clamped.drawH.toFixed(2)}px`;
    imgEl.style.left = `${(cw / 2 - clamped.cx * clamped.drawW).toFixed(2)}px`;
    imgEl.style.top = `${(ch / 2 - clamped.cy * clamped.drawH).toFixed(2)}px`;
  }

  function syncBackgroundLayers() {
    const c = state.config;
    const mode = BG_MODE_LABELS[c.bgImageMode] ? c.bgImageMode : "none";
    let activeSrc = "";
    if (state.mode !== "bubble") {
      if (mode === "custom") activeSrc = state.customBgDataUrl || "";
      else if (mode === "cover") activeSrc = (state.media.connected && state.media.cover) ? state.media.cover : "";
    }

    const bgOpacity = Math.max(0, Math.min(1, Number(c.bgOpacity) || 0));
    const liquidOpacity = Math.max(0, Math.min(1, Number(c.liquidOpacity) || 0));
    const effectiveBgOpacity = activeSrc ? bgOpacity : 0;

    state.bgActiveSrc = activeSrc;
    if (els.bgImageLayer && els.bgImageEl) {
      if (activeSrc) {
        els.bgImageLayer.classList.remove("hidden");
        els.bgImageLayer.style.opacity = effectiveBgOpacity.toFixed(3);
        if (els.bgImageEl.getAttribute("src") !== activeSrc) {
          state.bgImgNatural = { w: 0, h: 0 };
          els.bgImageEl.src = activeSrc;
        } else {
          layoutBgImage();
        }
      } else {
        els.bgImageLayer.classList.add("hidden");
        els.bgImageLayer.style.opacity = "0";
      }
    }

    const liquidOff = liquidOpacity <= 0.001;
    const pureFloating = liquidOff && effectiveBgOpacity <= 0.001;
    if (els.shell) {
      els.shell.classList.toggle("liquid-off", liquidOff);
      els.shell.classList.toggle("pure-floating", pureFloating);
    }

    liquid.setParams({ liquidOpacity, glassAlpha: liquidOpacity });

    const backdropVisible = !pureFloating && !state.isMorphing;
    if (state.lastBackdropVisible !== backdropVisible) {
      state.lastBackdropVisible = backdropVisible;
      const a = api();
      if (a && a.set_backdrop_visible) {
        a.set_backdrop_visible(backdropVisible).catch(() => {});
      }
    }
  }

  function applyConfigToUI() {
    const c = state.config;
    c.appearanceMode = ["system", "dark", "light"].includes(c.appearanceMode) ? c.appearanceMode : "system";
    c.themeMode = THEME_MODE_LABELS[c.themeMode] ? c.themeMode : "plasma";
    c.blur = Math.max(1.0, Number(c.blur) || 3.0);
    c.liquidOpacity = typeof c.liquidOpacity === "number"
      ? Math.max(0, Math.min(1, c.liquidOpacity))
      : (typeof c.glassAlpha === "number" ? Math.max(0, Math.min(1, c.glassAlpha)) : 0.78);
    c.glassAlpha = c.liquidOpacity;
    c.bgOpacity = typeof c.bgOpacity === "number" ? Math.max(0, Math.min(1, c.bgOpacity)) : 0.45;
    c.bgImageMode = BG_MODE_LABELS[c.bgImageMode] ? c.bgImageMode : "none";
    c.bgRoiPill = normalizeRoi(c.bgRoiPill);
    c.bgRoiCard = normalizeRoi(c.bgRoiCard);
    c.liquidDynamic = c.liquidDynamic !== false;
    c.liquidSpeed = typeof c.liquidSpeed === "number" ? c.liquidSpeed : 0.55;
    c.refract = typeof c.refract === "number" ? c.refract : 0.65;
    c.dispersion = typeof c.dispersion === "number" ? c.dispersion : 0.80;
    c.gloss = typeof c.gloss === "number" ? c.gloss : 1.15;
    c.frost = typeof c.frost === "number" ? c.frost : 0.28;

    const root = document.documentElement.style;
    root.setProperty("--glass-bg-alpha", c.liquidOpacity.toFixed(3));
    root.setProperty("--glass-blur", `${c.blur.toFixed(1)}px`);

    applyFloatEnabled(c.floatEnabled !== false);
    c.shakeToSkip = c.shakeToSkip !== false;
    if (els.shell) {
      els.shell.classList.toggle("is-dynamic", Boolean(c.liquidDynamic));
      els.shell.classList.toggle("shake-enabled", Boolean(c.shakeToSkip) && !state.gameMode.active);
    }
    if (typeof shakeCtrl !== "undefined" && shakeCtrl) {
      shakeCtrl.setEnabled(c.shakeToSkip);
    }
    els.pinBtn.classList.toggle("active", Boolean(c.pinned));
    els.lyricsToggleBtn.classList.toggle("active", Boolean(c.showLyricsPanel));
    els.lyricsPanel.classList.toggle("hidden", !c.showLyricsPanel);

    liquid.setParams({
      liquidOpacity: c.liquidOpacity,
      glassAlpha: c.liquidOpacity,
      liquidSpeed: c.liquidSpeed,
      refract: c.refract,
      dispersion: c.dispersion,
      gloss: c.gloss,
      frost: c.frost,
      liquidDynamic: c.liquidDynamic,
      reducedMotion: isReducedMotionActive(),
    });
    applyReducedMotionUI();
    applyNotificationsConfig(c.notifications);
    syncBackgroundLayers();
    resolveAndApplyActiveTheme();
  }

  function persistConfig(partial, immediate = false) {
    Object.assign(state.config, partial);
    if (typeof state.config.blur === "number") {
      state.config.blur = Math.max(1.0, state.config.blur);
    }
    Object.assign(state.pendingConfig, partial);
    const flush = async () => {
      state.configSaveTimer = null;
      const a = api();
      if (!a || !a.update_config || state.configSaveInFlight) return;

      state.configSaveInFlight = true;
      try {
        while (Object.keys(state.pendingConfig).length > 0) {
          const batch = state.pendingConfig;
          state.pendingConfig = {};
          try {
            await a.update_config(batch);
          } catch (_) {}
        }
      } finally {
        state.configSaveInFlight = false;
        if (Object.keys(state.pendingConfig).length > 0 && state.configSaveTimer === null) {
          state.configSaveTimer = setTimeout(flush, 0);
        }
      }
    };
    if (immediate) {
      clearTimeout(state.configSaveTimer);
      flush();
    } else {
      clearTimeout(state.configSaveTimer);
      state.configSaveTimer = setTimeout(flush, 250);
    }
  }

  function normalizeMode(mode) {
    if (mode === "capsule" || mode === "pill") return "pill";
    if (mode === "card" || mode === "expanded") return "expanded";
    if (mode === "orb" || mode === "bubble") return "bubble";
    return null;
  }

  function normalizeEdge(edge) {
    if (edge === "top" || edge === "bottom" || edge === "left" || edge === "right") return edge;
    return null;
  }

  function applyEdgeState(edge) {
    const valid = normalizeEdge(edge);
    if (!valid) return;
    state.edge = valid;
    if (els.shell) els.shell.dataset.edge = valid;
  }

  function currentRadius() {
    if (state.notification && state.notification.expanded) return SIZES.notify.r;
    if (state.mode === "pill") return SIZES.pill.r;
    if (state.mode === "bubble") return SIZES.bubble.r;
    return SIZES.cardBase.r;
  }

  function computeTargetSize() {
    if (state.notification && state.notification.expanded) {
      return { w: SIZES.notify.w + PAD * 2, h: SIZES.notify.h + PAD * 2, r: SIZES.notify.r };
    }
    if (state.mode === "pill") return { w: SIZES.pill.w + PAD * 2, h: SIZES.pill.h + PAD * 2, r: SIZES.pill.r };
    if (state.mode === "bubble") return { w: SIZES.bubble.w + PAD * 2, h: SIZES.bubble.h + PAD * 2, r: SIZES.bubble.r };
    const measured = Math.ceil(
      els.cardView.offsetHeight ||
      els.shell.offsetHeight ||
      SIZES.cardBase.h
    );
    const maxH = Math.min(740, Math.max(420, (state.workArea.height || 900) - PAD * 2));
    return { w: SIZES.cardBase.w + PAD * 2, h: Math.max(180, Math.min(maxH, measured)) + PAD * 2, r: SIZES.cardBase.r };
  }

  function snapBubbleToEdge(edge, x, y, w, h, margin = 6) {
    const validEdge = normalizeEdge(edge);
    if (!validEdge) return snapBubbleToNearestEdge(x, y, w, h, margin);
    const wa = state.workArea;
    const effMargin = margin - PAD;
    let nx = x;
    let ny = y;
    if (validEdge === "left") {
      nx = wa.left + effMargin;
      ny = Math.max(wa.top + effMargin, Math.min(wa.top + wa.height - h - effMargin, y));
    } else if (validEdge === "right") {
      nx = wa.left + wa.width - w - effMargin;
      ny = Math.max(wa.top + effMargin, Math.min(wa.top + wa.height - h - effMargin, y));
    } else if (validEdge === "top") {
      ny = wa.top + effMargin;
      nx = Math.max(wa.left + effMargin, Math.min(wa.left + wa.width - w - effMargin, x));
    } else {
      ny = wa.top + wa.height - h - effMargin;
      nx = Math.max(wa.left + effMargin, Math.min(wa.left + wa.width - w - effMargin, x));
    }
    return { x: Math.round(nx), y: Math.round(ny), edge: validEdge };
  }

  function snapBubbleToNearestEdge(x, y, w, h, margin = 6) {
    const wa = state.workArea;
    const effMargin = margin - PAD;
    const cx = x + w / 2;
    const cy = y + h / 2;
    const dLeft = Math.abs(cx - wa.left);
    const dRight = Math.abs(wa.left + wa.width - cx);
    const dTop = Math.abs(cy - wa.top);
    const dBottom = Math.abs(wa.top + wa.height - cy);
    const minD = Math.min(dLeft, dRight, dTop, dBottom);

    let nx = x;
    let ny = y;
    let edge = "left";
    if (minD === dLeft) {
      edge = "left";
      nx = wa.left + effMargin;
      ny = Math.max(wa.top + effMargin, Math.min(wa.top + wa.height - h - effMargin, y));
    } else if (minD === dRight) {
      edge = "right";
      nx = wa.left + wa.width - w - effMargin;
      ny = Math.max(wa.top + effMargin, Math.min(wa.top + wa.height - h - effMargin, y));
    } else if (minD === dTop) {
      edge = "top";
      ny = wa.top + effMargin;
      nx = Math.max(wa.left + effMargin, Math.min(wa.left + wa.width - w - effMargin, x));
    } else {
      edge = "bottom";
      ny = wa.top + wa.height - h - effMargin;
      nx = Math.max(wa.left + effMargin, Math.min(wa.left + wa.width - w - effMargin, x));
    }
    return { x: Math.round(nx), y: Math.round(ny), edge };
  }

  function clampWindowBounds(x, y, w, h) {
    const wa = state.workArea;
    const minX = wa.left - PAD;
    const maxX = wa.left + wa.width - w + PAD;
    const minY = wa.top - PAD;
    const maxY = wa.top + wa.height - h + PAD;
    return {
      x: Math.round(Math.max(minX, Math.min(maxX, x))),
      y: Math.round(Math.max(minY, Math.min(maxY, y))),
      w: Math.round(w),
      h: Math.round(h),
    };
  }

  function clearMorphInlineStyles() {
    els.shell.style.width = "";
    els.shell.style.height = "";
    els.shell.style.borderRadius = "";
    els.shell.style.left = "";
    els.shell.style.top = "";
  }

  function syncVisibleViewToCurrentMode() {
    const showNotify = Boolean(state.notification && state.notification.expanded);
    els.pillView.classList.toggle("hidden", showNotify || state.mode !== "pill");
    els.cardView.classList.toggle("hidden", showNotify || state.mode !== "expanded");
    els.bubbleView.classList.toggle("hidden", showNotify || state.mode !== "bubble");
    if (els.notifyView) els.notifyView.classList.toggle("hidden", !showNotify);
  }

  function clearViewMorphClasses() {
    if (state.crossfadeTimer !== null) {
      clearTimeout(state.crossfadeTimer);
      state.crossfadeTimer = null;
    }
    els.pillView.classList.remove("view-morph-in", "view-morph-out", "view-morph-pending");
    els.cardView.classList.remove("view-morph-in", "view-morph-out", "view-morph-pending");
    els.bubbleView.classList.remove("view-morph-in", "view-morph-out", "view-morph-pending");
    if (els.notifyView) els.notifyView.classList.remove("view-morph-in", "view-morph-out", "view-morph-pending");
    if (els.cardMusicPane) els.cardMusicPane.classList.remove("tab-pane-in-left", "tab-pane-in-right");
    if (els.cardQuotaPane) els.cardQuotaPane.classList.remove("tab-pane-in-left", "tab-pane-in-right");
  }

  function triggerNotifyExitFade() {
    if (!els.shell) return;
    if (state.notifyExitTimer !== null) {
      clearTimeout(state.notifyExitTimer);
      state.notifyExitTimer = null;
    }
    els.shell.classList.add("notify-exiting");
    state.notifyExitTimer = setTimeout(() => {
      state.notifyExitTimer = null;
      if (els.shell) els.shell.classList.remove("notify-exiting");
    }, 360);
  }

  function isSameWindowAndShellRect(fromWinRect, toWinRect, fromW, toW, fromH, toH, fromR, toR) {
    if (state.isMorphing) return false;
    return (
      Math.abs(fromWinRect.x - toWinRect.x) < 1 &&
      Math.abs(fromWinRect.y - toWinRect.y) < 1 &&
      Math.abs(fromWinRect.w - toWinRect.w) < 1 &&
      Math.abs(fromWinRect.h - toWinRect.h) < 1 &&
      Math.abs(fromW - toW) < 1 &&
      Math.abs(fromH - toH) < 1 &&
      Math.abs(fromR - toR) < 1
    );
  }

  function cancelActiveMorph(applyTargetBounds = false) {
    state.morphToken += 1;
    if (state.morphSettleTimer !== null) {
      clearTimeout(state.morphSettleTimer);
      state.morphSettleTimer = null;
    }
    if (state.notifyExitTimer !== null) {
      clearTimeout(state.notifyExitTimer);
      state.notifyExitTimer = null;
    }
    state.isMorphing = false;
    state.morphResizing = false;
    els.shell.classList.remove("is-morphing", "is-morph-init", "notify-exiting");
    if (els.lyricsPanel) {
      els.lyricsPanel.classList.remove("is-lyrics-morphing", "is-lyrics-collapsed");
      els.lyricsPanel.classList.toggle("hidden", !state.config.showLyricsPanel);
    }
    if (els.quotaDetailCard) {
      els.quotaDetailCard.classList.remove("is-detail-morphing", "is-detail-collapsed");
      els.quotaDetailCard.style.removeProperty("--detail-h");
      els.quotaDetailCard.classList.toggle("hidden", !state.quotaDetailDesired);
      if (!state.quotaDetailDesired) els.quotaDetailCard.innerHTML = "";
    }
    clearMorphInlineStyles();
    clearViewMorphClasses();
    syncVisibleViewToCurrentMode();
    syncBackgroundLayers();
    if (applyTargetBounds && state.morphTargetRect) {
      state.winRect = { ...state.morphTargetRect };
      queueWindowBounds(state.winRect, state.morphTargetRadius);
    }
  }

  /**
   * Generic "expand / collapse a card panel" morph shared by the lyrics panel and the quota
   * detail card: the native window grows to an envelope, the shell animates its height while the
   * panel itself animates height / opacity / margin via its collapsed class.
   */
  async function animateCardPanelToggle(panel, show, cfg) {
    const morphCls = cfg.morphClass;
    const collapsedCls = cfg.collapsedClass;
    const panelAnim = cfg.panelAnim !== false;

    if (state.mode !== "expanded" || isReducedMotionActive()) {
      cancelActiveMorph(false);
      cfg.applyFinal(show);
      syncWindowSizeAnchoredCenter();
      if (cfg.onInstant) cfg.onInstant(show);
      return;
    }

    // 1. Capture current shell geometry BEFORE changing the panel
    const panelHBefore = panel.offsetHeight || 0;
    const fromShellW = Math.max(40, els.shell.offsetWidth || (state.winRect.w - PAD * 2));
    const fromShellH = Math.max(40, els.shell.offsetHeight || (state.winRect.h - PAD * 2));
    const fromRadius = parseFloat(getComputedStyle(els.shell).borderRadius) || currentRadius();
    const curLeft = parseFloat(getComputedStyle(els.shell).left) || 0;
    const curTop = parseFloat(getComputedStyle(els.shell).top) || 0;
    const fromCx = state.winRect.x + state.winRect.w / 2 + curLeft;
    const fromWinW = Math.round(fromShellW + PAD * 2);
    const fromWinH = Math.round(fromShellH + PAD * 2);
    const fromWinRect = {
      x: Math.round(fromCx - fromWinW / 2),
      y: Math.round(state.winRect.y + curTop),
      w: fromWinW,
      h: fromWinH,
    };

    // 2. Cancel previous morph timer
    const token = ++state.morphToken;
    if (state.morphSettleTimer !== null) {
      clearTimeout(state.morphSettleTimer);
      state.morphSettleTimer = null;
    }
    clearViewMorphClasses();

    // 3. Measure target card height with final panel visibility
    els.shell.classList.add("is-morph-init");
    els.shell.classList.remove("is-morphing");
    els.shell.style.height = "";
    els.shell.style.left = "";
    els.shell.style.top = "";
    els.shell.style.width = `${SIZES.cardBase.w}px`;
    panel.classList.remove(morphCls, collapsedCls);
    if (cfg.heightVar) panel.style.removeProperty(cfg.heightVar);
    cfg.applyFinal(show);
    const { toShellW, toShellH, toR, toWinRect } = computeTargetRectForMode("expanded", fromWinRect);
    if (cfg.heightVar) {
      const fullH = show ? (panel.offsetHeight || panelHBefore) : (panelHBefore || panel.offsetHeight || 0);
      panel.style.setProperty(cfg.heightVar, `${fullH}px`);
    }

    // 4. Compute union envelope & initial atomic clip rect
    const envLeft = Math.min(fromWinRect.x, toWinRect.x);
    const envTop = Math.min(fromWinRect.y, toWinRect.y);
    const envRight = Math.max(fromWinRect.x + fromWinRect.w, toWinRect.x + toWinRect.w);
    const envBottom = Math.max(fromWinRect.y + fromWinRect.h, toWinRect.y + toWinRect.h);
    const envWinRect = {
      x: Math.round(envLeft),
      y: Math.round(envTop),
      w: Math.round(envRight - envLeft),
      h: Math.round(envBottom - envTop),
    };
    const envCx = envWinRect.x + envWinRect.w / 2;
    const fromLeft = (fromWinRect.x + fromWinRect.w / 2) - envCx;
    const fromTop = fromWinRect.y - envWinRect.y;
    const toLeft = (toWinRect.x + toWinRect.w / 2) - envCx;
    const toTop = toWinRect.y - envWinRect.y;
    const clipX = (fromWinRect.x - envWinRect.x) + PAD;
    const clipY = (fromWinRect.y - envWinRect.y) + PAD;
    const initClip = [clipX, clipY, fromShellW, fromShellH];

    // 5. Keep the panel visible during both expand and collapse animations & apply `from` inline styles
    panel.classList.remove("hidden");
    if (panelAnim) panel.classList.toggle(collapsedCls, show);
    els.shell.style.width = `${fromShellW}px`;
    els.shell.style.height = `${fromShellH}px`;
    els.shell.style.borderRadius = `${fromRadius}px`;
    els.shell.style.left = `${fromLeft}px`;
    els.shell.style.top = `${fromTop}px`;
    void els.shell.offsetWidth;

    // 6. Synchronously resize native window to envelope with atomic clip before animating
    state.winRect = { ...envWinRect };
    state.morphTargetRect = { ...toWinRect };
    state.morphTargetRadius = toR;
    state.isMorphing = true;
    state.morphResizing = true;
    syncBackgroundLayers();
    await queueWindowBounds(envWinRect, fromRadius, PAD, initClip);
    if (token !== state.morphToken) return;
    state.morphResizing = false;
    liquid._lastClipRect = { x: -9999, y: -9999, w: 0, h: 0 };

    // 7. Enable morph transitions & drive WebGL2 / backdrop clip tracking
    void els.shell.offsetWidth;
    els.shell.classList.remove("is-morph-init");
    els.shell.classList.add("is-morphing");
    if (panelAnim) panel.classList.add(morphCls);
    liquid.invalidate(MORPH_DURATION_MS + 40);
    if (cfg.onMorphStart) cfg.onMorphStart(show);

    // 8. Animate to target geometry on next frame
    requestAnimationFrame(() => {
      if (token !== state.morphToken) return;
      els.shell.style.width = `${toShellW}px`;
      els.shell.style.height = `${toShellH}px`;
      els.shell.style.borderRadius = `${toR}px`;
      els.shell.style.left = `${toLeft}px`;
      els.shell.style.top = `${toTop}px`;
      if (panelAnim) panel.classList.toggle(collapsedCls, !show);
    });

    // 9. Settle native window back to tight target bounds
    state.morphSettleTimer = setTimeout(async () => {
      if (token !== state.morphToken) return;
      state.morphSettleTimer = null;
      state.morphResizing = true;
      if (toLeft !== 0 || toTop !== 0) {
        els.shell.classList.add("is-morph-init");
        els.shell.classList.remove("is-morphing");
        els.shell.style.left = "";
        els.shell.style.top = "";
      }
      state.winRect = { ...toWinRect };
      await queueWindowBounds(toWinRect, toR);
      if (token !== state.morphToken) return;
      state.morphResizing = false;
      state.isMorphing = false;
      els.shell.classList.add("is-morph-init");
      els.shell.classList.remove("is-morphing");
      panel.classList.remove(morphCls, collapsedCls);
      if (cfg.heightVar) panel.style.removeProperty(cfg.heightVar);
      cfg.applyFinal(show);
      if (cfg.onSettled) cfg.onSettled(show);
      clearMorphInlineStyles();
      liquid._lastClipRect = { x: -9999, y: -9999, w: 0, h: 0 };
      requestAnimationFrame(() => {
        if (token !== state.morphToken) return;
        els.shell.classList.remove("is-morph-init");
        liquid.resize();
        layoutBgImage();
        syncBackgroundLayers();
        if (cfg.onAfterLayout) cfg.onAfterLayout(show);
      });
    }, MORPH_DURATION_MS + 40);
  }

  function animateLyricsPanelToggle(show) {
    animateCardPanelToggle(els.lyricsPanel, show, {
      morphClass: "is-lyrics-morphing",
      collapsedClass: "is-lyrics-collapsed",
      applyFinal: (s) => els.lyricsPanel.classList.toggle("hidden", !s),
      onInstant: (s) => {
        if (!s) return;
        state.activeLyricIdx = -1;
        updateLiveProgressAndLyrics();
        requestAnimationFrame(() => scrollActiveLyricToCenter(true));
        requestAnimationFrame(() => requestAnimationFrame(() => scrollActiveLyricToCenter(true)));
      },
      onMorphStart: (s) => {
        if (!s) return;
        state.activeLyricIdx = -1;
        updateLiveProgressAndLyrics();
      },
      onAfterLayout: (s) => {
        if (s) scrollActiveLyricToCenter(true);
      },
    });
  }

  function computeTargetRectForMode(mode, anchorWinRect, edgeOverride = null) {
    const prevMode = state.mode;
    const saved = mode === "expanded"
      ? SIZES.cardBase
      : mode === "bubble"
        ? SIZES.bubble
        : mode === "notify"
          ? SIZES.notify
          : SIZES.pill;
    let toShellW = saved.w;
    let toShellH = saved.h;
    const toR = saved.r;
    if (mode === "expanded") {
      const measured = Math.ceil(
        els.cardView.offsetHeight ||
        els.shell.offsetHeight ||
        SIZES.cardBase.h
      );
      const maxH = Math.min(740, Math.max(420, (state.workArea.height || 900) - PAD * 2));
      toShellH = Math.max(180, Math.min(maxH, measured));
    }
    const targetWinW = toShellW + PAD * 2;
    const targetWinH = toShellH + PAD * 2;
    const oldCx = anchorWinRect.x + anchorWinRect.w / 2;
    let desiredX = oldCx - targetWinW / 2;
    let desiredY = anchorWinRect.y;
    if (mode === "bubble") {
      const snapped = snapBubbleToEdge(edgeOverride, desiredX, anchorWinRect.y, targetWinW, targetWinH, 6);
      desiredX = snapped.x;
      desiredY = snapped.y;
      if (!edgeOverride) applyEdgeState(snapped.edge);
    }
    void prevMode;
    const toWinRect = clampWindowBounds(desiredX, desiredY, targetWinW, targetWinH);
    return { toShellW, toShellH, toR, toWinRect };
  }

  function syncWindowSizeAnchoredCenter() {
    if (state.isMorphing) cancelActiveMorph(false);
    const oldCx = state.winRect.x + state.winRect.w / 2;
    const oldY = state.winRect.y;
    requestAnimationFrame(() => {
      const target = computeTargetSize();
      let desiredX = oldCx - target.w / 2;
      let desiredY = oldY;
      if (state.mode === "bubble" && !(state.notification && state.notification.expanded)) {
        // Auto-dock mini bubble to requested or nearest of the 4 screen edges
        const snapped = snapBubbleToEdge(state.edge, desiredX, oldY, target.w, target.h, 6);
        desiredX = snapped.x;
        desiredY = snapped.y;
      }
      const next = clampWindowBounds(desiredX, desiredY, target.w, target.h);
      state.winRect = next;
      queueWindowBounds(next, target.r);
      liquid.resize();
      layoutBgImage();
      requestAnimationFrame(() => {
        liquid.resize();
        layoutBgImage();
      });
    });
  }

  async function setMode(nextMode, impulse = true, edgeOverride = null) {
    const normalized = normalizeMode(nextMode);
    if (!normalized) return;
    if (typeof shakeCtrl !== "undefined" && shakeCtrl) shakeCtrl.reset();
    nextMode = normalized;
    const validEdge = normalizeEdge(edgeOverride);
    if (validEdge) applyEdgeState(validEdge);
    clearTimeout(state.hoverExpandTimer);
    clearTimeout(state.idleCollapseTimer);

    const wasNotifyExpanded = Boolean(state.notification && state.notification.expanded);
    if (wasNotifyExpanded) {
      stopNotificationCountdown();
      state.notification.expanded = false;
      state.notification.countdownPaused = false;
      if (els.shell) els.shell.classList.remove("hover-paused", "pulse-flash");
      resolveAndApplyActiveTheme();
    }

    const prevMode = wasNotifyExpanded ? "notify" : state.mode;
    const shouldMorph = Boolean(impulse) && prevMode !== nextMode && !isReducedMotionActive();
    if (wasNotifyExpanded && shouldMorph) {
      triggerNotifyExitFade();
    }
    const a = api();
    if (a && a.set_island_mode_state) {
      a.set_island_mode_state(nextMode).catch(() => {});
    }

    if (!shouldMorph) {
      cancelActiveMorph(false);
      state.mode = nextMode;
      els.shell.dataset.mode = nextMode;
      els.shell.classList.remove("mode-pill", "mode-expanded", "mode-bubble", "mode-notify", "pulse-flash", "hover-paused");
      els.shell.classList.add(`mode-${nextMode}`);

      els.pillView.classList.toggle("hidden", nextMode !== "pill");
      els.cardView.classList.toggle("hidden", nextMode !== "expanded");
      els.bubbleView.classList.toggle("hidden", nextMode !== "bubble");
      if (els.notifyView) els.notifyView.classList.add("hidden");
      liquid.setParams({ mode: nextMode });
      liquid.setPaused(nextMode === "bubble" || state.gameMode.active);

      if (nextMode !== "expanded") {
        state.sourceOpen = false;
        els.sourcePopover.classList.add("hidden");
      }

      syncWindowSizeAnchoredCenter();
      syncBackgroundLayers();
      renderNotificationIndicators();
      if (nextMode !== "bubble" && !state.gameMode.active) liquid.invalidate(350);
      state.activeLyricIdx = -1;
      updateLiveProgressAndLyrics();
      if (nextMode === "expanded") {
        requestAnimationFrame(() => moveCardTabPill(true));
        if (state.config.showLyricsPanel) {
          requestAnimationFrame(() => scrollActiveLyricToCenter(true));
          requestAnimationFrame(() => requestAnimationFrame(() => scrollActiveLyricToCenter(true)));
        }
      }
      return;
    }

    // 1. Capture current shell geometry BEFORE toggling views
    const fromShellW = Math.max(40, els.shell.offsetWidth || (state.winRect.w - PAD * 2));
    const fromShellH = Math.max(40, els.shell.offsetHeight || (state.winRect.h - PAD * 2));
    const fromRadius = parseFloat(getComputedStyle(els.shell).borderRadius) || currentRadius();
    const curLeft = parseFloat(getComputedStyle(els.shell).left) || 0;
    const curTop = parseFloat(getComputedStyle(els.shell).top) || 0;
    const fromCx = state.winRect.x + state.winRect.w / 2 + curLeft;
    const fromWinW = Math.round(fromShellW + PAD * 2);
    const fromWinH = Math.round(fromShellH + PAD * 2);
    const fromWinRect = {
      x: Math.round(fromCx - fromWinW / 2),
      y: Math.round(state.winRect.y + curTop),
      w: fromWinW,
      h: fromWinH,
    };

    // 1b. Zero-resize smooth cross-fade fast path for unified notify -> pill
    if (wasNotifyExpanded && nextMode === "pill") {
      const targetPill = computeTargetRectForMode("pill", fromWinRect, validEdge || state.edge);
      if (isSameWindowAndShellRect(
        fromWinRect,
        targetPill.toWinRect,
        fromShellW,
        targetPill.toShellW,
        fromShellH,
        targetPill.toShellH,
        fromRadius,
        targetPill.toR
      )) {
        const token = ++state.morphToken;
        if (state.morphSettleTimer !== null) {
          clearTimeout(state.morphSettleTimer);
          state.morphSettleTimer = null;
        }
        clearViewMorphClasses();
        state.mode = "pill";
        els.shell.dataset.mode = "pill";
        els.shell.classList.remove("mode-pill", "mode-expanded", "mode-bubble", "mode-notify", "pulse-flash", "hover-paused");
        els.shell.classList.add("mode-pill");
        els.cardView.classList.add("hidden");
        els.bubbleView.classList.add("hidden");
        if (els.notifyView) {
          els.notifyView.classList.remove("hidden");
          els.notifyView.classList.add("view-morph-out");
        }
        els.pillView.classList.remove("hidden");
        els.pillView.classList.add("view-morph-in");

        if (state.sourceOpen) {
          state.sourceOpen = false;
          els.sourcePopover.classList.add("hidden");
        }

        liquid.setParams({ mode: "pill" });
        liquid.setPaused(Boolean(state.gameMode.active));
        liquid.invalidate(MORPH_DURATION_MS);
        syncBackgroundLayers();
        renderNotificationIndicators();
        state.activeLyricIdx = -1;
        updateLiveProgressAndLyrics();

        state.crossfadeTimer = setTimeout(() => {
          state.crossfadeTimer = null;
          if (token !== state.morphToken) return;
          if (els.notifyView) {
            els.notifyView.classList.remove("view-morph-out");
            els.notifyView.classList.add("hidden");
          }
          els.pillView.classList.remove("view-morph-in");
        }, 380);
        return;
      }
    }

    // 2. Cancel previous morph timer
    const token = ++state.morphToken;
    if (state.morphSettleTimer !== null) {
      clearTimeout(state.morphSettleTimer);
      state.morphSettleTimer = null;
    }
    clearViewMorphClasses();

    // 3. Switch mode & views (clip immediately while queueWindowBounds IPC is in flight)
    const activeView = nextMode === "expanded" ? els.cardView : nextMode === "bubble" ? els.bubbleView : els.pillView;
    els.shell.classList.add("is-morph-init");
    els.shell.classList.remove("is-morphing");
    state.mode = nextMode;
    els.shell.dataset.mode = nextMode;
    els.shell.classList.remove("mode-pill", "mode-expanded", "mode-bubble", "mode-notify", "pulse-flash", "hover-paused");
    els.shell.classList.add(`mode-${nextMode}`);

    els.pillView.classList.toggle("hidden", nextMode !== "pill");
    els.cardView.classList.toggle("hidden", nextMode !== "expanded");
    els.bubbleView.classList.toggle("hidden", nextMode !== "bubble");
    if (els.notifyView) els.notifyView.classList.add("hidden");
    activeView.classList.add("view-morph-pending");
    liquid.setParams({ mode: nextMode });
    // Keep LiquidGL running while morphing into bubble so onShellRect tracks the shrinking clip;
    // pause it only after the morph settles.
    liquid.setPaused(Boolean(state.gameMode.active));

    if (nextMode !== "expanded") {
      state.sourceOpen = false;
      els.sourcePopover.classList.add("hidden");
    }

    // 4. Measure target shell size cleanly
    els.shell.style.height = "";
    els.shell.style.left = "";
    els.shell.style.top = "";
    els.shell.style.width = `${nextMode === "expanded" ? SIZES.cardBase.w : nextMode === "bubble" ? SIZES.bubble.w : SIZES.pill.w}px`;
    const { toShellW, toShellH, toR, toWinRect } = computeTargetRectForMode(nextMode, fromWinRect, validEdge || state.edge);

    // 5. Compute union envelope covering both fromWinRect and toWinRect
    const envLeft = Math.min(fromWinRect.x, toWinRect.x);
    const envTop = Math.min(fromWinRect.y, toWinRect.y);
    const envRight = Math.max(fromWinRect.x + fromWinRect.w, toWinRect.x + toWinRect.w);
    const envBottom = Math.max(fromWinRect.y + fromWinRect.h, toWinRect.y + toWinRect.h);
    const envWinRect = {
      x: Math.round(envLeft),
      y: Math.round(envTop),
      w: Math.round(envRight - envLeft),
      h: Math.round(envBottom - envTop),
    };

    // 6. Relative offsets inside envelope & initial atomic backdrop clip rect
    const envCx = envWinRect.x + envWinRect.w / 2;
    const fromLeft = (fromWinRect.x + fromWinRect.w / 2) - envCx;
    const fromTop = fromWinRect.y - envWinRect.y;
    const toLeft = (toWinRect.x + toWinRect.w / 2) - envCx;
    const toTop = toWinRect.y - envWinRect.y;
    const clipX = (fromWinRect.x - envWinRect.x) + PAD;
    const clipY = (fromWinRect.y - envWinRect.y) + PAD;
    const initClip = [clipX, clipY, fromShellW, fromShellH];

    // 7. Apply `from` inline styles while transition disabled, then synchronously resize native window to envelope
    els.shell.style.width = `${fromShellW}px`;
    els.shell.style.height = `${fromShellH}px`;
    els.shell.style.borderRadius = `${fromRadius}px`;
    els.shell.style.left = `${fromLeft}px`;
    els.shell.style.top = `${fromTop}px`;
    void els.shell.offsetWidth;

    state.winRect = { ...envWinRect };
    state.morphTargetRect = { ...toWinRect };
    state.morphTargetRadius = toR;
    state.isMorphing = true;
    state.morphResizing = true;
    syncBackgroundLayers();
    await queueWindowBounds(envWinRect, fromRadius, PAD, initClip);
    if (token !== state.morphToken) return;
    state.morphResizing = false;
    liquid._lastClipRect = { x: -9999, y: -9999, w: 0, h: 0 };

    // 8. Enable morphing
    void els.shell.offsetWidth;
    els.shell.classList.remove("is-morph-init");
    els.shell.classList.add("is-morphing");

    // 9. Entrance animation for incoming view (starts after envelope bounds settle)
    activeView.classList.remove("view-morph-pending");
    activeView.classList.add("view-morph-in");

    // 10. Drive WebGL2 & backdrop clip tracking at ~60Hz during morph
    liquid.invalidate(MORPH_DURATION_MS + 40);
    renderNotificationIndicators();

    state.activeLyricIdx = -1;
    updateLiveProgressAndLyrics();

    // 11. Animate to target geometry on next frame
    requestAnimationFrame(() => {
      if (token !== state.morphToken) return;
      els.shell.style.width = `${toShellW}px`;
      els.shell.style.height = `${toShellH}px`;
      els.shell.style.borderRadius = `${toR}px`;
      els.shell.style.left = `${toLeft}px`;
      els.shell.style.top = `${toTop}px`;
    });

    // 12. Settle native window back to tight target bounds
    state.morphSettleTimer = setTimeout(async () => {
      if (token !== state.morphToken) return;
      state.morphSettleTimer = null;
      state.morphResizing = true;
      if (toLeft !== 0 || toTop !== 0) {
        els.shell.classList.add("is-morph-init");
        els.shell.classList.remove("is-morphing");
        els.shell.style.left = "";
        els.shell.style.top = "";
      }
      state.winRect = { ...toWinRect };
      await queueWindowBounds(toWinRect, toR);
      if (token !== state.morphToken) return;
      state.morphResizing = false;
      state.isMorphing = false;
      els.shell.classList.add("is-morph-init");
      els.shell.classList.remove("is-morphing");
      clearViewMorphClasses();
      clearMorphInlineStyles();
      liquid._lastClipRect = { x: -9999, y: -9999, w: 0, h: 0 };
      if (state.mode === "bubble" || state.gameMode.active) {
        liquid.setPaused(true);
      }
      requestAnimationFrame(() => {
        if (token !== state.morphToken) return;
        els.shell.classList.remove("is-morph-init");
        liquid.resize();
        layoutBgImage();
        syncBackgroundLayers();
        if (state.mode === "expanded") {
          moveCardTabPill(true);
          if (state.config.showLyricsPanel) scrollActiveLyricToCenter(true);
        }
      });
    }, MORPH_DURATION_MS + 40);
  }

  function setCover(imgEl, fallbackEl, src) {
    if (src) {
      if (imgEl.getAttribute("src") !== src) imgEl.src = src;
      imgEl.classList.remove("hidden");
      fallbackEl.classList.add("hidden");
    } else {
      imgEl.removeAttribute("src");
      imgEl.classList.add("hidden");
      fallbackEl.classList.remove("hidden");
    }
  }

  function renderSourceList() {
    const sessions = state.media.sessions || [];
    const locked = state.media.lockedAppId;
    els.sourceList.innerHTML = "";

    const autoBtn = document.createElement("button");
    autoBtn.className = `source-item ${!locked ? "active" : ""}`;
    autoBtn.innerHTML = `<span>自动跟随正在播放</span><span class="source-item-sub">${!locked ? "当前" : ""}</span>`;
    autoBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      selectSource(null);
    });
    els.sourceList.appendChild(autoBtn);

    sessions.forEach((s) => {
      const btn = document.createElement("button");
      const active = locked && locked === s.appId;
      btn.className = `source-item ${active ? "active" : ""}`;
      btn.innerHTML = `
        <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(s.appName)}${s.title ? " · " + escapeHtml(s.title) : ""}</span>
        <span class="source-item-sub">${s.isPlaying ? "播放中" : "已暂停"}</span>
      `;
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        selectSource(s.appId);
      });
      els.sourceList.appendChild(btn);
    });
  }

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function selectSource(appId) {
    state.sourceOpen = false;
    els.sourcePopover.classList.add("hidden");
    syncWindowSizeAnchoredCenter();
    const a = api();
    if (a && a.select_source) {
      const snap = await a.select_source(appId);
      if (snap) applyMediaState(snap);
    }
    showToast(appId ? "已锁定该媒体源" : "已切回自动跟随");
  }

  function updatePlayUI(isPlaying) {
    syncProgressTimer();
    if (state.renderedPlaying === isPlaying) return;
    state.renderedPlaying = isPlaying;
    const svg = isPlaying ? PAUSE_SVG : PLAY_SVG;
    els.mainPlayIcon.innerHTML = svg;
    els.pillPlayIcon.innerHTML = svg;
    els.pillWave.classList.toggle("playing", isPlaying);
    els.bubbleCover.classList.toggle("paused-spin", !isPlaying);
    if (els.bubblePulseRing) els.bubblePulseRing.classList.toggle("playing", isPlaying);
    if (els.bubbleWave) els.bubbleWave.classList.toggle("playing", isPlaying);
    els.cardCover.style.transform = isPlaying ? "scale(1)" : "scale(0.94)";
    liquid.setParams({ isPlaying });
  }

  function lyricTrackKey({ title, artist, album }) {
    const parts = [(title || "").trim(), (artist || "").trim()];
    if (album && album.trim()) parts.push(album.trim());
    return parts.join("|");
  }

  function applyMediaState(snap) {
    if (!snap) return;
    state.lastPushAt = Date.now();

    // Anti-revert guard for play/pause clicks
    let effectivePlaying = Boolean(snap.isPlaying);
    if (state.expectedPlaying !== null && Date.now() < state.pendingPlayUntil) {
      if (effectivePlaying === state.expectedPlaying) {
        state.expectedPlaying = null;
        state.pendingPlayUntil = 0;
      } else {
        effectivePlaying = state.expectedPlaying;
      }
    } else if (state.expectedPlaying !== null) {
      state.expectedPlaying = null;
      state.pendingPlayUntil = 0;
    }

    const prevKey = lyricTrackKey(state.media);
    const canKeepCover = Boolean(
      snap.coverUnchanged &&
      (snap.coverHash === undefined || snap.coverHash === state.media.coverHash)
    );
    const preservedCover = canKeepCover ? state.media.cover : (snap.cover || "");
    const nextCoverHash = snap.coverHash !== undefined ? snap.coverHash : (canKeepCover ? state.media.coverHash : "");

    // Compute provisional track key before merging to clear pending seek on track change
    const provisionalKey = lyricTrackKey({
      title: snap.title !== undefined ? snap.title : state.media.title,
      artist: snap.artist !== undefined ? snap.artist : state.media.artist,
      album: snap.album !== undefined ? snap.album : state.media.album,
    });
    const isTrackChanging = prevKey !== provisionalKey;
    if (isTrackChanging) {
      resetSeekUiState();
    }

    // Optimistic anti-revert guard for SMTC seek (FluentFlyout-style timeline lock)
    let mergedPosition = snap.position !== undefined ? snap.position : state.media.position;
    let mergedLastUpdatedMs = snap.lastUpdatedMs !== undefined ? snap.lastUpdatedMs : state.media.lastUpdatedMs;
    if (!isTrackChanging && state.pendingSeekTarget !== null && Date.now() < state.pendingSeekUntil) {
      const rate = snap.playbackRate || state.media.playbackRate || 1.0;
      const elapsed = effectivePlaying ? Math.max(0, (Date.now() - state.media.lastUpdatedMs) / 1000) : 0;
      const expectedPos = state.pendingSeekTarget + elapsed * rate;
      if (Math.abs((Number(snap.position) || 0) - expectedPos) <= 1.5) {
        state.pendingSeekTarget = null;
        state.pendingSeekUntil = 0;
      } else {
        mergedPosition = state.media.position;
        mergedLastUpdatedMs = state.media.lastUpdatedMs;
      }
    } else if (state.pendingSeekTarget !== null) {
      state.pendingSeekTarget = null;
      state.pendingSeekUntil = 0;
    }

    const coverBackgroundChanged = preservedCover !== state.media.cover ||
      Boolean(snap.connected ?? state.media.connected) !== Boolean(state.media.connected);
    state.media = {
      ...state.media,
      ...snap,
      cover: preservedCover,
      coverHash: nextCoverHash,
      isPlaying: effectivePlaying,
      position: mergedPosition,
      lastUpdatedMs: mergedLastUpdatedMs,
    };
    const nextKey = lyricTrackKey(state.media);
    if (prevKey !== nextKey) {
      state.activeLyricIdx = -1;
      if (state.lyrics.key !== nextKey) {
        state.lyrics = { key: nextKey, source: "loading", lines: [] };
        renderLyricsPanel();
      }
    }

    const connected = Boolean(state.media.connected && state.media.title);
    setTextIfChanged(els.pillTitle, connected ? state.media.title : "未检测到媒体播放");
    setTextIfChanged(els.cardTitle, connected ? state.media.title : "未检测到媒体播放");
    const metaText = connected
      ? [state.media.artist, state.media.album].filter(Boolean).join(" · ") || state.media.appName
      : "打开 QQ音乐 / 浏览器播放即可连接";
    setTextIfChanged(els.cardArtist, metaText);
    setTextIfChanged(els.sourceName, state.media.appName || "未检测到媒体源");

    setCover(els.pillCover, els.pillCoverFallback, state.media.cover);
    setCover(els.cardCover, els.cardCoverFallback, state.media.cover);
    setCover(els.bubbleCover, els.bubbleCoverFallback, state.media.cover);
    updateCoverPaletteAsync(connected ? state.media.cover : "", state.media.coverHash);
    if (coverBackgroundChanged && state.config.bgImageMode === "cover") syncBackgroundLayers();

    updatePlayUI(effectivePlaying);

    // Pure native SMTC button availability
    const c = state.media.controls || {};
    const canPP = connected && (c.play || c.pause || c.toggle);
    els.mainPlayBtn.disabled = !canPP;
    els.pillPlayBtn.disabled = !canPP;
    els.prevBtn.disabled = !(connected && c.prev);
    els.nextBtn.disabled = !(connected && c.next);
    els.prevBtn.classList.toggle("disabled", !(connected && c.prev));
    els.nextBtn.classList.toggle("disabled", !(connected && c.next));

    // Only enable seek slider & clickable lyrics when the active media app natively supports SMTC seek
    const canSeek = Boolean(connected && c.seek && state.media.duration > 0);
    state.canSeek = canSeek;
    if (els.progressSeek) els.progressSeek.disabled = !canSeek;
    if (els.lyricsPanel) els.lyricsPanel.classList.toggle("can-seek", canSeek);
    els.progressBarTrack.title = canSeek
      ? "点击或拖动调整播放进度（点击歌词也可跳转）"
      : "当前音源未向 SMTC 开放进度拖动（仅实时同步）";
    if (!canSeek && els.progressTooltip) els.progressTooltip.classList.add("hidden");

    if (state.sourceOpen) renderSourceList();
    updateLiveProgressAndLyrics();
  }

  function applyLyricsUpdate(payload) {
    if (!payload) return;
    const curKey = lyricTrackKey(state.media);
    if (payload.key && curKey && payload.key !== curKey) return;
    state.lyrics = {
      key: payload.key || curKey,
      source: payload.source || "none",
      lines: Array.isArray(payload.lines) ? payload.lines : [],
    };
    state.activeLyricIdx = -1;
    renderLyricsPanel();
    updateLiveProgressAndLyrics();
    if (state.mode === "expanded" && state.config.showLyricsPanel) {
      requestAnimationFrame(() => scrollActiveLyricToCenter(true));
    }
  }

  function scrollActiveLyricToCenter(instant = false) {
    if (!state.config.showLyricsPanel || state.mode !== "expanded") return;
    const idx = state.activeLyricIdx;
    if (idx < 0) return;
    const activeEl = els.lyricsContent.querySelector(`.lyric-line[data-idx="${idx}"]`);
    if (!activeEl || els.lyricsPanel.clientHeight <= 0) return;
    const targetTop = activeEl.offsetTop - (els.lyricsPanel.clientHeight - activeEl.offsetHeight) / 2;
    els.lyricsPanel.scrollTo({
      top: Math.max(0, targetTop),
      behavior: (instant || isReducedMotionActive()) ? "auto" : "smooth",
    });
  }

  function renderLyricsPanel() {
    const lines = state.lyrics.lines || [];
    state.lyricNodes = [];
    state.highlightedLyricIdx = -1;
    els.lyricsContent.innerHTML = "";
    if (!lines.length) {
      const el = document.createElement("div");
      el.className = "lyric-line";
      el.textContent = state.media.connected
        ? (state.lyrics.source === "loading" ? "正在同步歌词..." : "暂无匹配歌词")
        : "等待播放音乐";
      els.lyricsContent.appendChild(el);
      return;
    }
    lines.forEach((line, idx) => {
      const div = document.createElement("div");
      div.className = "lyric-line";
      div.dataset.idx = String(idx);
      if (typeof line.t === "number" && isFinite(line.t)) {
        div.dataset.time = String(line.t);
      }
      div.textContent = line.text;
      els.lyricsContent.appendChild(div);
      state.lyricNodes.push(div);
    });
  }

  function getLivePosition() {
    if (!state.media.connected) return 0;
    const dur = Math.max(0, state.media.duration || 0);
    let pos = Math.max(0, state.media.position || 0);
    if (state.media.isPlaying) {
      const elapsed = Math.max(0, (Date.now() - (state.media.lastUpdatedMs || Date.now())) / 1000);
      pos += elapsed * (state.media.playbackRate || 1.0);
    }
    return dur > 0 ? Math.min(dur, pos) : pos;
  }

  function clampSeekSeconds(sec) {
    const dur = Math.max(0, Number(state.media.duration) || 0);
    const minSeek = Math.max(0, Number(state.media.minSeekTime) || 0);
    const rawMax = Number(state.media.maxSeekTime) || 0;
    const maxSeek = rawMax > minSeek ? rawMax : dur;
    const value = Number(sec) || 0;
    if (maxSeek > minSeek) {
      return Math.max(minSeek, Math.min(maxSeek, value));
    }
    return Math.max(0, value);
  }

  function resetSeekUiState() {
    state.isSeeking = false;
    state.pendingSeekTarget = null;
    state.pendingSeekUntil = 0;
    if (els.progressSeek) els.progressSeek.classList.remove("is-seeking");
    if (els.progressTooltip) els.progressTooltip.classList.add("hidden");
  }

  function updateProgressTooltip(ratio, seconds) {
    if (!els.progressTooltip || !els.progressBarTrack || !state.canSeek) return;
    const clampedRatio = Math.max(0, Math.min(1, ratio));
    els.progressTooltip.textContent = formatTime(seconds);
    els.progressTooltip.classList.remove("hidden");
    const trackRect = els.progressBarTrack.getBoundingClientRect();
    const tipHalf = (els.progressTooltip.offsetWidth || 38) / 2;
    const rawX = clampedRatio * trackRect.width;
    const clampedX = Math.max(tipHalf, Math.min(trackRect.width - tipHalf, rawX));
    els.progressTooltip.style.left = `${clampedX.toFixed(1)}px`;
  }

  function syncLyricsToPosition(pos, instant = false) {
    if (state.mode === "bubble") return;
    // Synced lyrics ONLY in pill (single line) & card (inline + rolling panel); NEVER in bubble!
    const lines = state.lyrics.lines || [];
    if (lines.length > 0 && state.media.connected) {
      let lo = 0;
      let hi = lines.length - 1;
      let idx = 0;
      while (lo <= hi) {
        const mid = (lo + hi) >> 1;
        if (pos >= lines[mid].t - 0.12) {
          idx = mid;
          lo = mid + 1;
        } else {
          hi = mid - 1;
        }
      }
      if (idx !== state.activeLyricIdx) {
        state.activeLyricIdx = idx;
        const text = lines[idx].text || "";
        if (state.mode === "pill") {
          setTextIfChanged(els.pillSub, text);
        } else {
          setTextIfChanged(els.cardInlineLyric, text);
          if (state.config.showLyricsPanel) {
            const previous = state.lyricNodes[state.highlightedLyricIdx];
            if (previous) previous.classList.remove("active");
            const current = state.lyricNodes[idx];
            if (current) current.classList.add("active");
            state.highlightedLyricIdx = idx;
            scrollActiveLyricToCenter(instant);
          }
        }
      }
    } else if (state.mode !== "bubble") {
      const fallback = state.media.connected
        ? (state.media.artist || state.media.appName)
        : "打开 QQ音乐 / 浏览器播放即可连接";
      if (state.mode === "pill") setTextIfChanged(els.pillSub, fallback);
      else setTextIfChanged(els.cardInlineLyric, "");
    }
  }

  function commitSeek(targetSec) {
    if (!state.media.connected) return;
    if (!state.canSeek) {
      showToast("当前音源未向 SMTC 开放进度调节");
      return;
    }
    const dur = Math.max(0, state.media.duration || 0);
    const clampedSec = clampSeekSeconds(targetSec);
    const pct = dur > 0 ? Math.max(0, Math.min(100, (clampedSec / dur) * 100)) : 0;

    // Optimistic update + anti-revert lock (FluentFlyout-style)
    state.media.position = clampedSec;
    state.media.lastUpdatedMs = Date.now();
    state.pendingSeekTarget = clampedSec;
    state.pendingSeekUntil = Date.now() + 1200;

    if (els.progressSeek) els.progressSeek.value = pct.toFixed(2);
    setTextIfChanged(els.timeCurrent, formatTime(clampedSec));
    syncLyricsToPosition(clampedSec, true);

    const a = api();
    if (!a || !a.seek_to) return;
    a.seek_to(clampedSec)
      .then((res) => {
        if (res && res.ok === false) {
          state.pendingSeekTarget = null;
          state.pendingSeekUntil = 0;
          if (res.reason === "unsupported") {
            showToast("当前音源未向 SMTC 开放进度调节");
          } else {
            showToast("进度跳转未生效");
          }
          updateLiveProgressAndLyrics();
        }
      })
      .catch(() => {
        state.pendingSeekTarget = null;
        state.pendingSeekUntil = 0;
        updateLiveProgressAndLyrics();
      });
  }

  function updateLiveProgressAndLyrics() {
    if (!state.windowVisible || document.hidden) return;
    const dur = Math.max(0, state.media.duration || 0);
    const pos = getLivePosition();
    const pct = dur > 0 ? Math.max(0, Math.min(100, (pos / dur) * 100)) : 0;

    if (state.mode === "expanded") {
      if (state.isSeeking) return;
      if (els.progressSeek && Math.abs((Number(els.progressSeek.value) || 0) - pct) > 0.05) {
        els.progressSeek.value = pct.toFixed(2);
      }
      setTextIfChanged(els.timeCurrent, formatTime(pos));
      setTextIfChanged(els.timeDuration, formatTime(dur));
    } else if (state.mode === "bubble") {
      const offset = (BUBBLE_CIRCUMFERENCE * (1 - pct / 100)).toFixed(2);
      if (els.bubbleProgressRing.style.strokeDashoffset !== offset) {
        els.bubbleProgressRing.style.strokeDashoffset = offset;
      }
    }

    syncLyricsToPosition(pos, false);
  }

  // Hover expand / idle collapse (Dynamic Island rhythm) + notification countdown pause/resume
  function scheduleCollapse() {
    clearTimeout(state.idleCollapseTimer);
    if (state.notification && state.notification.expanded) return;
    if (state.mode !== "expanded" || state.config.pinned || state.sourceOpen || state.isDragging || state.isSeeking) {
      return;
    }
    state.idleCollapseTimer = setTimeout(() => {
      if (!state.isPointerInside && !state.config.pinned && !state.sourceOpen && !state.isDragging && !state.isSeeking && !(state.notification && state.notification.expanded)) {
        setMode("pill");
      }
    }, 2500);
  }

  function pauseNotificationCountdownForHover() {
    if (!state.notification || !state.notification.expanded) return;
    state.notification.countdownPaused = true;
    if (els.shell) els.shell.classList.add("hover-paused");
  }

  function resumeNotificationCountdownForHover() {
    if (!state.notification || !state.notification.expanded) return;
    state.notification.countdownPaused = false;
    state.notification.countdownLastTick = performance.now();
    if (els.shell) els.shell.classList.remove("hover-paused");
  }

  els.shell.addEventListener("pointerenter", () => {
    state.isPointerInside = true;
    clearTimeout(state.idleCollapseTimer);
    if (state.notification && state.notification.expanded) {
      clearTimeout(state.hoverExpandTimer);
      pauseNotificationCountdownForHover();
      return;
    }
    if (state.mode === "pill" && state.config.hoverExpand && !state.isDragging) {
      clearTimeout(state.hoverExpandTimer);
      state.hoverExpandTimer = setTimeout(() => {
        if (state.isPointerInside && state.mode === "pill" && !state.isDragging && !(state.notification && state.notification.expanded)) {
          setMode("expanded");
        }
      }, 800);
    }
  });

  els.shell.addEventListener("pointerleave", () => {
    state.isPointerInside = false;
    liquid.resetPointer();
    clearTimeout(state.hoverExpandTimer);
    if (state.notification && state.notification.expanded) {
      resumeNotificationCountdownForHover();
      return;
    }
    scheduleCollapse();
  });

  els.shell.addEventListener("mouseenter", pauseNotificationCountdownForHover);
  els.shell.addEventListener("mouseleave", resumeNotificationCountdownForHover);

  // 3D mouse-follow tilt parallax on the stage
  if (els.stage && els.stage3d) {
    els.stage.addEventListener("pointermove", (e) => {
      if (state.isDragging || isReducedMotionActive() || state.mode === "bubble" || state.gameMode.active) {
        els.stage3d.style.transform = "rotateX(0deg) rotateY(0deg)";
        return;
      }
      const rect = els.stage.getBoundingClientRect();
      const nx = Math.max(-1, Math.min(1, (e.clientX - (rect.left + rect.width / 2)) / Math.max(1, rect.width / 2)));
      const ny = Math.max(-1, Math.min(1, (e.clientY - (rect.top + rect.height / 2)) / Math.max(1, rect.height / 2)));
      const rotateY = (nx * MAX_TILT).toFixed(2);
      const rotateX = (-ny * MAX_TILT).toFixed(2);
      els.stage3d.style.transform = `rotateX(${rotateX}deg) rotateY(${rotateY}deg)`;
    });

    els.stage.addEventListener("pointerleave", () => {
      els.stage3d.style.transform = "rotateX(0deg) rotateY(0deg)";
    });
  }

  // Native desktop dragging (explicit top handle for pill & card; no drag-induced grating/slosh effects)
  (function setupDragging() {
    let dragging = false;
    let moved = false;
    let dragThreshold = 8;
    let startScreenX = 0;
    let startScreenY = 0;
    let startWinX = 0;
    let startWinY = 0;
    let pendingMove = null;
    let rafId = 0;

    function flushMove() {
      rafId = 0;
      if (!pendingMove) return;
      const m = pendingMove;
      pendingMove = null;
      state.winRect.x = m.x;
      state.winRect.y = m.y;
      queueWindowBounds(state.winRect, currentRadius());
    }

    if (els.pillDragHandle) {
      els.pillDragHandle.addEventListener("pointerenter", () => {
        clearTimeout(state.hoverExpandTimer);
      });
    }

    els.shell.addEventListener("pointerdown", (e) => {
      if (state.notification && state.notification.expanded) return;
      if (e.target.closest("button, input, label, range-slider, .progress-wrap, .pill-notif-dock, .notify-actions, .header-actions, .source-pill, .lyrics-panel, .popover, .card-tabs, .quota-pane-bar, .mini-quota-tile")) return;
      // In pill mode, ONLY allow dragging from the explicit top drag handle
      if (state.mode === "pill" && !e.target.closest("#pillDragHandle")) return;
      // In expanded card mode, ONLY allow dragging from the top grip handle or header bar
      if (state.mode === "expanded" && !e.target.closest("#cardDragHandle, .card-header")) return;
      // In bubble mode with shake-to-skip enabled, ONLY allow dragging from the mini top handle
      if (state.mode === "bubble" && state.config.shakeToSkip !== false && !state.gameMode.active && !e.target.closest("#bubbleDragHandle")) return;

      if (state.isMorphing) cancelActiveMorph(true);
      dragging = true;
      state.isDragging = true;
      moved = false;
      dragThreshold = e.target.closest("#pillDragHandle, #cardDragHandle, #bubbleDragHandle") ? 3 : 8;
      clearTimeout(state.hoverExpandTimer);
      clearTimeout(state.idleCollapseTimer);

      startScreenX = e.screenX;
      startScreenY = e.screenY;
      startWinX = state.winRect.x;
      startWinY = state.winRect.y;
      els.shell.setPointerCapture(e.pointerId);
    });

    els.shell.addEventListener("pointermove", (e) => {
      if (!dragging) {
        if (!isReducedMotionActive() && state.mode !== "bubble" && !state.gameMode.active) {
          liquid.setPointer(e.clientX, e.clientY);
        }
        return;
      }
      const dx = e.screenX - startScreenX;
      const dy = e.screenY - startScreenY;

      if (Math.abs(dx) > dragThreshold || Math.abs(dy) > dragThreshold) moved = true;
      if (!moved) return;

      pendingMove = clampWindowBounds(startWinX + dx, startWinY + dy, state.winRect.w, state.winRect.h);
      if (!rafId) rafId = requestAnimationFrame(flushMove);
    });

    const endDrag = () => {
      if (!dragging) return;
      dragging = false;
      state.isDragging = false;
      if (pendingMove) flushMove();

      if (!moved && state.mode === "bubble") {
        state.notification.lastBubblePointerUpAt = Date.now();
        if (state.gameMode.active) return;
        if (state.notification.enabled && getTotalUnreadCount() > 0) {
          reopenLatestNotification();
        } else {
          setMode("expanded");
        }
        return;
      }

      // Snap mini bubble gently to nearest of the 4 screen edges
      if (state.mode === "bubble" && moved) {
        const snapped = snapBubbleToNearestEdge(state.winRect.x, state.winRect.y, state.winRect.w, state.winRect.h, 6);
        applyEdgeState(snapped.edge);
        state.winRect.x = snapped.x;
        state.winRect.y = snapped.y;
        queueWindowBounds(state.winRect, SIZES.bubble.r);
        const a = api();
        if (a && a.snap_to_edge) {
          a.snap_to_edge(snapped.edge, snapped.x, snapped.y).catch(() => {});
        }
      }

      if (moved) {
        persistConfig({ posX: state.winRect.x, posY: state.winRect.y }, true);
      }
      scheduleCollapse();
    };

    els.shell.addEventListener("pointerup", endDrag);
    els.shell.addEventListener("pointercancel", endDrag);
  })();

  const shakeCtrl = (window.LuminaShake && typeof window.LuminaShake.createShakeController === "function")
    ? window.LuminaShake.createShakeController({
        stageEl: els.stage,
        shellEl: els.shell,
        svgEl: els.shakeStageFxSvg,
        rippleGroupEl: els.shakeRippleGroup,
        prismSweepEl: els.shakePrismSweep,
        internalWave1El: els.shakeInternalWave1,
        internalWave2El: els.shakeInternalWave2,
        blobs: [els.shakeBlob1, els.shakeBlob2, els.shakeBlob3],
        warpTurbulenceEl: els.warpTurbulence,
        warpDisplacementEl: els.warpDisplacement,
        getMode: () => state.mode,
        getEdge: () => state.edge,
        canShake: () => (
          state.config.shakeToSkip !== false &&
          !state.gameMode.active &&
          !(state.notification && state.notification.expanded) &&
          !state.isDragging &&
          !state.isMorphing &&
          (state.mode !== "expanded" || state.activeTab === "music")
        ),
        isReducedMotion: isReducedMotionActive,
        onSkip: ({ step = 1 } = {}) => {
          if (state.media.connected) {
            const a = api();
            if (step < 0) {
              if (a && a.prev_track) a.prev_track().catch(() => {});
              if (isReducedMotionActive()) showToast("已切换上一首");
            } else {
              if (a && a.next_track) a.next_track().catch(() => {});
              if (isReducedMotionActive()) showToast("已切换下一首");
            }
          } else {
            showToast("未检测到可切换的媒体源");
          }
        },
        onBubbleTap: () => {
          state.notification.lastBubblePointerUpAt = Date.now();
          if (state.gameMode.active) return;
          if (state.notification.enabled && getTotalUnreadCount() > 0) {
            reopenLatestNotification();
          } else {
            setMode("expanded");
          }
        },
        onPointerInteractionStart: () => {
          clearTimeout(state.hoverExpandTimer);
          clearTimeout(state.idleCollapseTimer);
        },
        onPointerInteractionEnd: () => {
          scheduleCollapse();
        },
        onLiquidImpulse: (x, y) => {
          if (!isReducedMotionActive() && state.mode !== "bubble" && !state.gameMode.active) {
            liquid.setPointer(x, y);
          }
        },
        getTrackTargets: () => ({
          cardNodes: [els.cardTrackRow],
          pillNodes: [els.pillCoverWrap, els.pillText],
          bubbleNodes: [els.bubbleCover, els.bubbleCoverFallback],
        }),
      })
    : null;

  // Clean click-to-expand on pill body (outside drag handle and buttons)
  els.pillView.addEventListener("click", (e) => {
    if (state.mode !== "pill" || state.isDragging) return;
    if (shakeCtrl && shakeCtrl.shouldSuppressClick()) return;
    if (e.target.closest("button, input, label, #pillDragHandle")) return;
    setMode("expanded");
  });

  // =========================================================================
  // Tab Switcher & Fluorescent Liquid Glass Quota Ring UI
  // =========================================================================
  const RING_RADIUS = 21.5;
  const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;
  let ringUidCounter = 0;
  let quotaHoverTimer = 0;
  let quotaDetailHoverBound = false;

  function pickPrimaryLimit(item) {
    if (!item || !Array.isArray(item.groups) || item.groups.length === 0) return null;
    const firstGroup = item.groups[0];
    if (!firstGroup || !Array.isArray(firstGroup.limits) || firstGroup.limits.length === 0) return null;
    const limit5h =
      firstGroup.limits.find((l) => l && (String(l.window || "").toLowerCase() === "5h" || /\b5h\b/i.test(String(l.label || "")))) ||
      firstGroup.limits[0];
    return limit5h ? { groupName: String(firstGroup.name || ""), limit: limit5h } : null;
  }

  function getQuotaLowThreshold(id) {
    const list = Array.isArray(state.config.quotas) ? state.config.quotas : [];
    const found = list.find((p) => p && String(p.id) === String(id));
    if (found && typeof found.lowThresholdPercent === "number" && isFinite(found.lowThresholdPercent)) {
      return Math.max(0, Math.min(100, found.lowThresholdPercent));
    }
    return 10;
  }

  function isQuotaLow(item) {
    if (!item || item.isValid === false) return true;
    if (typeof item.percent === "number" && isFinite(item.percent)) {
      return item.percent <= getQuotaLowThreshold(item.id);
    }
    return false;
  }

  function formatAmountCompact(val, unit) {
    if (typeof val !== "number" || !isFinite(val)) return "";
    const u = String(unit || "").trim();
    const upper = u.toUpperCase();
    let numStr;
    if (Math.abs(val) >= 1000000) numStr = `${(val / 1000000).toFixed(1)}M`;
    else if (Math.abs(val) >= 1000) numStr = `${(val / 1000).toFixed(1)}k`;
    else if (Number.isInteger(val)) numStr = String(val);
    else numStr = val.toFixed(val < 10 ? 2 : 1);

    if (upper === "CNY" || upper === "RMB") return `¥${numStr}`;
    if (upper === "USD") return `$${numStr}`;
    return u ? `${numStr} ${u}` : numStr;
  }

  function formatQuotaValue(item) {
    if (!item || item.isValid === false) return "异常";
    const hasRem = typeof item.remaining === "number" && isFinite(item.remaining);
    const hasUsed = typeof item.used === "number" && isFinite(item.used);
    const hasTotal = typeof item.total === "number" && isFinite(item.total);
    if (hasRem && hasTotal && item.total > 0) {
      return `${formatAmountCompact(item.remaining, item.unit)}/${formatAmountCompact(item.total, "")}`;
    }
    if (hasRem) return formatAmountCompact(item.remaining, item.unit);
    if (hasUsed) return `已用 ${formatAmountCompact(item.used, item.unit)}`;
    if (typeof item.percent === "number" && isFinite(item.percent)) return `${Math.round(item.percent)}%`;
    return "—";
  }

  function formatQuotaTime(iso) {
    if (!iso) return "";
    try {
      const d = new Date(iso);
      if (isNaN(d.getTime())) return String(iso);
      const hh = String(d.getHours()).padStart(2, "0");
      const mm = String(d.getMinutes()).padStart(2, "0");
      const ss = String(d.getSeconds()).padStart(2, "0");
      return `${hh}:${mm}:${ss}`;
    } catch (_) {
      return String(iso);
    }
  }

  function buildRingSvgHtml(percent, gradId, isLow) {
    const pct = (typeof percent === "number" && isFinite(percent))
      ? Math.max(0, Math.min(100, percent))
      : 0;
    const offset = (RING_CIRCUMFERENCE * (1 - pct / 100)).toFixed(2);
    const uid = ++ringUidCounter;
    const gid = `${gradId}_${uid}`;
    const mid = `lgArcMask_${uid}`;
    const wgid = `lgWaveGrad_${uid}`;
    return `
      <svg class="ring-svg" viewBox="0 0 56 56" aria-hidden="true">
        <defs>
          <linearGradient id="${gid}" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="var(--fl-a)" />
            <stop offset="55%" stop-color="var(--fl-mid)" />
            <stop offset="100%" stop-color="var(--fl-b)" />
          </linearGradient>
          <linearGradient id="${wgid}" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="rgba(255, 255, 255, 0.85)" />
            <stop offset="48%" stop-color="rgba(255, 255, 255, 0.14)" />
            <stop offset="100%" stop-color="rgba(255, 255, 255, 0)" />
          </linearGradient>
          <mask id="${mid}">
            <circle class="ring-mask-arc" cx="28" cy="28" r="${RING_RADIUS}"
                    stroke-dasharray="${RING_CIRCUMFERENCE.toFixed(2)}"
                    stroke-dashoffset="${offset}" />
          </mask>
        </defs>
        <circle class="ring-track" cx="28" cy="28" r="${RING_RADIUS}" />
        <circle class="ring-track-rim" cx="28" cy="28" r="${(RING_RADIUS + 2.4).toFixed(1)}" />
        <circle class="ring-glow" cx="28" cy="28" r="${RING_RADIUS}"
                stroke="url(#${gid})"
                stroke-dasharray="${RING_CIRCUMFERENCE.toFixed(2)}"
                stroke-dashoffset="${offset}" />
        <circle class="ring-arc" cx="28" cy="28" r="${RING_RADIUS}"
                stroke="url(#${gid})"
                stroke-dasharray="${RING_CIRCUMFERENCE.toFixed(2)}"
                stroke-dashoffset="${offset}" />
        <g mask="url(#${mid})">
          <g class="ring-flow-layer">
            <rect width="56" height="56" fill="none" />
            <circle cx="28" cy="28" r="${RING_RADIUS}" fill="none" stroke="url(#${wgid})" stroke-width="5.2"
                    stroke-dasharray="30 38 18 49" stroke-linecap="round" opacity="0.72" />
          </g>
          <g class="ring-flow-counter">
            <rect width="56" height="56" fill="none" />
            <circle cx="28" cy="28" r="${RING_RADIUS}" fill="none" stroke="var(--fl-mid)" stroke-width="4.4"
                    stroke-dasharray="22 46 14 53" stroke-linecap="round" opacity="0.45" />
          </g>
        </g>
        <circle class="ring-sheen" cx="28" cy="28" r="${RING_RADIUS}"
                stroke-dasharray="${RING_CIRCUMFERENCE.toFixed(2)}"
                stroke-dashoffset="${offset}" />
      </svg>
    `;
  }

  function syncQuotaCardHeight() {
    if (state.mode === "expanded" && state.activeTab === "quota" && !state.isMorphing) {
      syncWindowSizeAnchoredCenter();
    }
  }

  function ensureQuotaDetailHoverBindings() {
    if (quotaDetailHoverBound || !els.quotaDetailCard) return;
    quotaDetailHoverBound = true;
    els.quotaDetailCard.addEventListener("pointerenter", () => {
      clearTimeout(quotaHoverTimer);
    });
    els.quotaDetailCard.addEventListener("pointerleave", () => {
      clearTimeout(quotaHoverTimer);
      quotaHoverTimer = setTimeout(() => {
        if (!state.selectedQuotaId) setQuotaDetailAnimated(null);
      }, 140);
    });
  }

  function setQuotaDetailAnimated(item) {
    const card = els.quotaDetailCard;
    if (!card) return;
    const show = Boolean(item);
    const nextId = item ? String(item.id || item.name || "__item__") : "";
    const wasVisible = !card.classList.contains("hidden");
    const wasDesired = state.quotaDetailDesired;
    if (!show && !wasVisible) {
      state.quotaDetailDesired = false;
      state.quotaDetailItemId = "";
      return;
    }
    if (show && wasDesired && state.quotaDetailItemId === nextId) {
      return;
    }
    state.quotaDetailDesired = show;
    state.quotaDetailItemId = nextId;
    if (state.mode !== "expanded" || state.activeTab !== "quota") {
      renderQuotaDetail(item);
      return;
    }
    animateCardPanelToggle(card, show, {
      morphClass: "is-detail-morphing",
      collapsedClass: "is-detail-collapsed",
      heightVar: "--detail-h",
      // Switching between two visible items only resizes the shell; show/hide animates the card.
      panelAnim: !(show && wasVisible && wasDesired),
      applyFinal: (s) => {
        if (s) renderQuotaDetail(item);
        else card.classList.add("hidden");
      },
      onSettled: (s) => {
        if (!s) card.innerHTML = "";
      },
    });
  }

  function renderQuotaDetail(item) {
    if (!els.quotaDetailCard) return;
    state.quotaDetailDesired = Boolean(item);
    state.quotaDetailItemId = item ? String(item.id || item.name || "__item__") : "";
    if (!item) {
      els.quotaDetailCard.classList.add("hidden");
      els.quotaDetailCard.innerHTML = "";
      return;
    }
    const name = escapeHtml(item.name || item.id || "Agent");
    const plan = String(item.planName || "").trim();
    const timeStr = formatQuotaTime(item.updatedAt);
    const threshold = getQuotaLowThreshold(item.id);

    let bodyHtml = "";
    if (item.isValid === false) {
      bodyHtml = `<div class="quota-detail-err">${escapeHtml(item.invalidMessage || "查询失败")}</div>`;
    } else if (Array.isArray(item.groups) && item.groups.length > 0) {
      bodyHtml = item.groups.map((group) => `
        <div class="detail-group">
          <h3 class="detail-group-title">${escapeHtml(group.name || plan || name)}</h3>
          <div class="detail-rows">
            ${(group.limits || []).map((lim) => {
              const p = (typeof lim.percent === "number" && isFinite(lim.percent))
                ? Math.max(0, Math.min(100, lim.percent))
                : 0;
              const rowLow = p <= threshold;
              return `
                <div class="detail-row${rowLow ? " is-low" : ""}">
                  <div class="detail-meta">
                    <span class="detail-label">${escapeHtml(lim.label || lim.window || "Limit")}</span>
                    ${lim.resetText ? `<span class="detail-reset">${escapeHtml(lim.resetText)}</span>` : ""}
                  </div>
                  <span class="detail-pct">剩余 ${Math.round(p)}%</span>
                </div>
              `;
            }).join("")}
          </div>
        </div>
      `).join("");
    } else {
      const rows = [];
      if (typeof item.remaining === "number" && isFinite(item.remaining)) {
        rows.push({
          label: "剩余额度",
          sub: "",
          val: formatAmountCompact(item.remaining, item.unit),
          low: isQuotaLow(item),
        });
      }
      if (typeof item.used === "number" && isFinite(item.used)) {
        rows.push({ label: "已用额度", sub: "", val: formatAmountCompact(item.used, item.unit), low: false });
      }
      if (typeof item.total === "number" && isFinite(item.total)) {
        rows.push({ label: "总额度", sub: "", val: formatAmountCompact(item.total, item.unit), low: false });
      }
      if (rows.length === 0 && typeof item.percent === "number" && isFinite(item.percent)) {
        rows.push({ label: "剩余比例", sub: "", val: `剩余 ${Math.round(item.percent)}%`, low: isQuotaLow(item) });
      }
      if (item.extra) {
        rows.push({ label: "备注", sub: item.extra, val: "", low: false });
      }
      bodyHtml = `
        <div class="detail-group">
          <h3 class="detail-group-title">${escapeHtml(plan || name)}</h3>
          <div class="detail-rows">
            ${rows.map((r) => `
              <div class="detail-row${r.low ? " is-low" : ""}">
                <div class="detail-meta">
                  <span class="detail-label">${escapeHtml(r.label)}</span>
                  ${r.sub ? `<span class="detail-reset">${escapeHtml(r.sub)}</span>` : ""}
                </div>
                ${r.val ? `<span class="detail-pct">${escapeHtml(r.val)}</span>` : ""}
              </div>
            `).join("")}
          </div>
        </div>
      `;
    }

    els.quotaDetailCard.innerHTML = `
      <div class="quota-detail-head">
        <span class="detail-kicker">用量 · ${name}</span>
        ${timeStr ? `<span class="quota-detail-time">更新于 ${escapeHtml(timeStr)}</span>` : ""}
      </div>
      ${bodyHtml}
    `;
    els.quotaDetailCard.classList.remove("hidden");
  }

  function renderQuotaViews() {
    ensureQuotaDetailHoverBindings();
    const items = Array.isArray(state.quotas) ? state.quotas : [];
    const hasLow = items.some((it) => isQuotaLow(it));

    if (els.cardQuotaLowDot) els.cardQuotaLowDot.classList.toggle("hidden", !hasLow);
    if (els.quotaSummaryText) {
      els.quotaSummaryText.textContent = items.length > 0
        ? `Agent 额度 · ${items.length} 项`
        : "Agent 额度";
    }

    // Card quota grid
    if (els.cardQuotaGrid && els.cardQuotaEmpty) {
      els.cardQuotaGrid.classList.toggle("count-1", items.length === 1);
      els.cardQuotaGrid.classList.toggle("count-2", items.length === 2);

      if (items.length === 0) {
        state.selectedQuotaId = null;
        els.cardQuotaGrid.innerHTML = "";
        els.cardQuotaGrid.classList.add("hidden");
        els.cardQuotaEmpty.classList.remove("hidden");
        renderQuotaDetail(null);
      } else {
        els.cardQuotaEmpty.classList.add("hidden");
        els.cardQuotaGrid.classList.remove("hidden");
        els.cardQuotaGrid.innerHTML = items.map((item, idx) => {
          const primary = pickPrimaryLimit(item);
          const displayPct = primary ? primary.limit.percent : item.percent;
          const pct = (typeof displayPct === "number" && isFinite(displayPct)) ? Math.round(displayPct) : null;
          const threshold = getQuotaLowThreshold(item.id);
          const low = item.isValid === false || (pct !== null ? pct <= threshold : isQuotaLow(item));
          const selected = state.selectedQuotaId && String(state.selectedQuotaId) === String(item.id);
          const coreText = item.isValid === false ? "!" : (pct !== null ? `${pct}%` : "—");
          const titleText = item.name || (primary && primary.groupName) || item.id || "Agent";
          let valText = formatQuotaValue(item);
          if (primary) {
            const shortReset = String(primary.limit.resetText || "").replace(/^Resets in\s*/i, "");
            valText = `${primary.limit.label || "5h limit"}${shortReset ? ` · ${shortReset}` : ""}`;
          }
          return `
            <div class="mini-quota-tile ${low ? "is-low" : ""} ${selected ? "is-selected" : ""}" data-quota-id="${escapeHtml(item.id || String(idx))}">
              <div class="ring-wrap sm ${low ? "is-low" : ""}">
                <span class="ring-glass-base" aria-hidden="true"></span>
                ${buildRingSvgHtml(pct, `card-ring-grad-${idx}`, low)}
                <span class="ring-glint" aria-hidden="true"></span>
                <div class="ring-core"><span>${escapeHtml(coreText)}</span></div>
              </div>
              <div class="mini-quota-name">${escapeHtml(titleText)}</div>
              <div class="mini-quota-val">${escapeHtml(valText)}</div>
            </div>
          `;
        }).join("");

        els.cardQuotaGrid.querySelectorAll(".mini-quota-tile").forEach((tile) => {
          const qid = tile.dataset.quotaId;
          const item = items.find((x, i) => String(x.id || i) === String(qid));
          if (!item) return;
          tile.addEventListener("pointerenter", () => {
            clearTimeout(quotaHoverTimer);
            setQuotaDetailAnimated(item);
          });
          tile.addEventListener("pointerleave", () => {
            clearTimeout(quotaHoverTimer);
            quotaHoverTimer = setTimeout(() => {
              if (!state.selectedQuotaId && !(els.quotaDetailCard && els.quotaDetailCard.matches(":hover"))) {
                setQuotaDetailAnimated(null);
              }
            }, 140);
          });
          tile.addEventListener("click", (e) => {
            e.stopPropagation();
            const isSame = state.selectedQuotaId && String(state.selectedQuotaId) === String(item.id);
            state.selectedQuotaId = isSame ? null : item.id;
            els.cardQuotaGrid.querySelectorAll(".mini-quota-tile").forEach((el) => {
              el.classList.toggle("is-selected", !isSame && el === tile);
            });
            setQuotaDetailAnimated(isSame ? null : item);
          });
        });

        const pinnedItem = state.selectedQuotaId
          ? items.find((x) => String(x.id) === String(state.selectedQuotaId))
          : null;
        if (pinnedItem) {
          renderQuotaDetail(pinnedItem);
        } else {
          state.selectedQuotaId = null;
          renderQuotaDetail(null);
        }
      }
    }

    syncQuotaCardHeight();
  }

  function moveCardTabPill(immediate = false) {
    const pill = els.cardTabPill;
    const bar = els.cardTabBar;
    if (!pill || !bar) return;
    const activeBtn = bar.querySelector(`.card-tab-btn[data-tab="${state.activeTab}"]`);
    if (!activeBtn || activeBtn.offsetWidth === 0) return;
    if (immediate) pill.classList.add("is-instant");
    pill.style.width = `${activeBtn.offsetWidth}px`;
    pill.style.height = `${activeBtn.offsetHeight}px`;
    pill.style.transform = `translate3d(${activeBtn.offsetLeft}px, ${activeBtn.offsetTop}px, 0)`;
    if (immediate) {
      void pill.offsetWidth;
      pill.classList.remove("is-instant");
    }
  }

  function applyQuotasUpdate(list) {
    state.quotas = Array.isArray(list) ? list : [];
    renderQuotaViews();
  }

  async function setActiveTab(tab) {
    const nextTab = tab === "quota" ? "quota" : "music";
    const prevTab = state.activeTab;
    if (prevTab === nextTab) {
      moveCardTabPill(false);
      return;
    }
    state.activeTab = nextTab;

    if (els.cardTabBar) {
      els.cardTabBar.querySelectorAll(".card-tab-btn").forEach((btn) => {
        const active = btn.dataset.tab === nextTab;
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-selected", active ? "true" : "false");
      });
    }
    moveCardTabPill(false);

    if (nextTab === "quota" && state.sourceOpen) {
      state.sourceOpen = false;
      els.sourcePopover.classList.add("hidden");
    }

    const incomingPane = nextTab === "quota" ? els.cardQuotaPane : els.cardMusicPane;
    const slideClass = nextTab === "quota" ? "tab-pane-in-left" : "tab-pane-in-right";

    if (state.mode !== "expanded" || reducedMotion.matches) {
      if (els.cardMusicPane) els.cardMusicPane.classList.toggle("hidden", nextTab !== "music");
      if (els.cardQuotaPane) els.cardQuotaPane.classList.toggle("hidden", nextTab !== "quota");
      if (nextTab === "quota") renderQuotaViews();
      if (state.mode === "expanded") syncWindowSizeAnchoredCenter();
      return;
    }

    // 1. Capture current shell geometry BEFORE toggling tab panes
    const fromShellW = Math.max(40, els.shell.offsetWidth || (state.winRect.w - PAD * 2));
    const fromShellH = Math.max(40, els.shell.offsetHeight || (state.winRect.h - PAD * 2));
    const fromRadius = parseFloat(getComputedStyle(els.shell).borderRadius) || currentRadius();
    const curLeft = parseFloat(getComputedStyle(els.shell).left) || 0;
    const curTop = parseFloat(getComputedStyle(els.shell).top) || 0;
    const fromCx = state.winRect.x + state.winRect.w / 2 + curLeft;
    const fromWinW = Math.round(fromShellW + PAD * 2);
    const fromWinH = Math.round(fromShellH + PAD * 2);
    const fromWinRect = {
      x: Math.round(fromCx - fromWinW / 2),
      y: Math.round(state.winRect.y + curTop),
      w: fromWinW,
      h: fromWinH,
    };

    const token = ++state.morphToken;
    if (state.morphSettleTimer !== null) {
      clearTimeout(state.morphSettleTimer);
      state.morphSettleTimer = null;
    }
    clearViewMorphClasses();

    // 2. Toggle pane visibility & measure target card height
    els.shell.classList.add("is-morph-init");
    els.shell.classList.remove("is-morphing");
    els.shell.style.height = "";
    els.shell.style.left = "";
    els.shell.style.top = "";
    els.shell.style.width = `${SIZES.cardBase.w}px`;
    if (els.cardMusicPane) els.cardMusicPane.classList.toggle("hidden", nextTab !== "music");
    if (els.cardQuotaPane) els.cardQuotaPane.classList.toggle("hidden", nextTab !== "quota");
    if (nextTab === "quota") renderQuotaViews();
    const { toShellW, toShellH, toR, toWinRect } = computeTargetRectForMode("expanded", fromWinRect);

    // 3. Union envelope + initial clip rect
    const envLeft = Math.min(fromWinRect.x, toWinRect.x);
    const envTop = Math.min(fromWinRect.y, toWinRect.y);
    const envRight = Math.max(fromWinRect.x + fromWinRect.w, toWinRect.x + toWinRect.w);
    const envBottom = Math.max(fromWinRect.y + fromWinRect.h, toWinRect.y + toWinRect.h);
    const envWinRect = {
      x: Math.round(envLeft),
      y: Math.round(envTop),
      w: Math.round(envRight - envLeft),
      h: Math.round(envBottom - envTop),
    };
    const envCx = envWinRect.x + envWinRect.w / 2;
    const fromLeft = (fromWinRect.x + fromWinRect.w / 2) - envCx;
    const fromTop = fromWinRect.y - envWinRect.y;
    const toLeft = (toWinRect.x + toWinRect.w / 2) - envCx;
    const toTop = toWinRect.y - envWinRect.y;
    const initClip = [(fromWinRect.x - envWinRect.x) + PAD, (fromWinRect.y - envWinRect.y) + PAD, fromShellW, fromShellH];

    els.shell.style.width = `${fromShellW}px`;
    els.shell.style.height = `${fromShellH}px`;
    els.shell.style.borderRadius = `${fromRadius}px`;
    els.shell.style.left = `${fromLeft}px`;
    els.shell.style.top = `${fromTop}px`;
    void els.shell.offsetWidth;

    state.winRect = { ...envWinRect };
    state.morphTargetRect = { ...toWinRect };
    state.morphTargetRadius = toR;
    state.isMorphing = true;
    state.morphResizing = true;
    syncBackgroundLayers();
    await queueWindowBounds(envWinRect, fromRadius, PAD, initClip);
    if (token !== state.morphToken) return;
    state.morphResizing = false;
    liquid._lastClipRect = { x: -9999, y: -9999, w: 0, h: 0 };

    // 4. Animate shell morph + incoming pane slide
    void els.shell.offsetWidth;
    els.shell.classList.remove("is-morph-init");
    els.shell.classList.add("is-morphing");
    if (incomingPane) incomingPane.classList.add(slideClass);

    liquid.invalidate(MORPH_DURATION_MS + 40);

    requestAnimationFrame(() => {
      if (token !== state.morphToken) return;
      els.shell.style.width = `${toShellW}px`;
      els.shell.style.height = `${toShellH}px`;
      els.shell.style.borderRadius = `${toR}px`;
      els.shell.style.left = `${toLeft}px`;
      els.shell.style.top = `${toTop}px`;
    });

    // 5. Settle native window back to tight bounds
    state.morphSettleTimer = setTimeout(async () => {
      if (token !== state.morphToken) return;
      state.morphSettleTimer = null;
      state.morphResizing = true;
      if (toLeft !== 0 || toTop !== 0) {
        els.shell.classList.add("is-morph-init");
        els.shell.classList.remove("is-morphing");
        els.shell.style.left = "";
        els.shell.style.top = "";
      }
      state.winRect = { ...toWinRect };
      await queueWindowBounds(toWinRect, toR);
      if (token !== state.morphToken) return;
      state.morphResizing = false;
      state.isMorphing = false;
      els.shell.classList.add("is-morph-init");
      els.shell.classList.remove("is-morphing");
      clearViewMorphClasses();
      clearMorphInlineStyles();
      liquid._lastClipRect = { x: -9999, y: -9999, w: 0, h: 0 };
      requestAnimationFrame(() => {
        if (token !== state.morphToken) return;
        els.shell.classList.remove("is-morph-init");
        liquid.resize();
        layoutBgImage();
        syncBackgroundLayers();
        moveCardTabPill(true);
      });
    }, MORPH_DURATION_MS + 40);
  }

  if (els.cardTabBar) {
    els.cardTabBar.querySelectorAll(".card-tab-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        setActiveTab(btn.dataset.tab);
      });
    });
  }
  if (els.quotaRefreshBtn) {
    els.quotaRefreshBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (state.quotaRefreshing) return;
      const a = api();
      if (!a || !a.refresh_quotas) {
        showToast("请在桌面客户端中刷新额度");
        return;
      }
      state.quotaRefreshing = true;
      els.quotaRefreshBtn.classList.add("is-spinning");
      try {
        const list = await a.refresh_quotas();
        if (Array.isArray(list)) applyQuotasUpdate(list);
        showToast("额度已刷新");
      } catch (_) {
        showToast("额度刷新失败");
      } finally {
        state.quotaRefreshing = false;
        els.quotaRefreshBtn.classList.remove("is-spinning");
      }
    });
  }
  if (els.quotaOpenSettingsBtn) {
    els.quotaOpenSettingsBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const a = api();
      if (a && a.open_settings_window) {
        a.open_settings_window().catch(() => {});
      } else {
        showToast("请在桌面客户端中打开独立设置窗口");
      }
    });
  }

  // Control actions
  async function handlePlayPause(e) {
    if (e) e.stopPropagation();
    const target = !state.media.isPlaying;
    state.expectedPlaying = target;
    state.pendingPlayUntil = Date.now() + 1200;
    state.media.isPlaying = target;
    updatePlayUI(target);

    const a = api();
    if (a && a.play_pause) {
      try {
        const res = await a.play_pause();
        if (res && typeof res.isPlaying === "boolean") {
          state.expectedPlaying = null;
          state.pendingPlayUntil = 0;
          state.media.isPlaying = res.isPlaying;
          updatePlayUI(res.isPlaying);
        }
      } catch (err) {}
    }
  }

  async function handleOpenActiveApp() {
    const a = api();
    if (!a || !a.open_active_app) return;
    const res = await a.open_active_app();
    if (res && res.ok) {
      if (res.action === "closed") {
        showToast(`已最小化 ${res.appName || "媒体窗口"}`);
      } else {
        showToast(`已打开 ${res.appName || "媒体窗口"}`);
      }
    } else {
      showToast("未找到可打开的媒体窗口");
    }
  }

  els.pillPlayBtn.addEventListener("click", handlePlayPause);
  if (els.pillBubbleBtn) {
    els.pillBubbleBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      setMode("bubble");
    });
  }
  els.mainPlayBtn.addEventListener("click", handlePlayPause);
  els.prevBtn.addEventListener("click", () => {
    const a = api();
    if (a && a.prev_track) a.prev_track().catch(() => {});
  });
  els.nextBtn.addEventListener("click", () => {
    const a = api();
    if (a && a.next_track) a.next_track().catch(() => {});
  });
  els.openAppBtn.addEventListener("click", handleOpenActiveApp);

  els.collapseBtn.addEventListener("click", () => setMode("pill"));
  els.bubbleBtn.addEventListener("click", () => setMode("bubble"));

  els.pinBtn.addEventListener("click", () => {
    const pinned = !state.config.pinned;
    persistConfig({ pinned });
    els.pinBtn.classList.toggle("active", pinned);
    showToast(pinned ? "已固定展开" : "已恢复自动收起");
    if (!pinned) scheduleCollapse();
  });

  els.lyricsToggleBtn.addEventListener("click", () => {
    const show = !state.config.showLyricsPanel;
    persistConfig({ showLyricsPanel: show });
    els.lyricsToggleBtn.classList.toggle("active", show);
    animateLyricsPanelToggle(show);
  });

  els.sourceBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    state.sourceOpen = !state.sourceOpen;
    if (state.sourceOpen) {
      renderSourceList();
    }
    els.sourcePopover.classList.toggle("hidden", !state.sourceOpen);
    syncWindowSizeAnchoredCenter();
  });

  els.settingsBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    if (state.sourceOpen) {
      state.sourceOpen = false;
      els.sourcePopover.classList.add("hidden");
      syncWindowSizeAnchoredCenter();
    }
    const a = api();
    if (a && a.open_settings_window) {
      a.open_settings_window().catch(() => {});
    } else {
      showToast("请在桌面客户端中打开独立设置窗口");
    }
  });

  // Seek slider (range-slider-element, active only when SMTC exposes seek)
  function finishSeeking(shouldCommit, rawPct = null) {
    if (!state.isSeeking) return;
    state.isSeeking = false;
    els.progressSeek.classList.remove("is-seeking");
    if (els.progressTooltip) els.progressTooltip.classList.add("hidden");
    if (shouldCommit) {
      const dur = Math.max(0, state.media.duration || 0);
      const targetSec = rawPct !== null ? (rawPct / 100) * dur : state.seekPreviewSec;
      commitSeek(targetSec);
    } else {
      updateLiveProgressAndLyrics();
    }
    if (!state.isPointerInside) scheduleCollapse();
  }

  els.progressBarTrack.addEventListener("pointermove", (e) => {
    if (!state.canSeek || state.isSeeking) return;
    const rect = els.progressSeek.getBoundingClientRect();
    if (!rect.width) return;
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const sec = clampSeekSeconds(ratio * (state.media.duration || 0));
    updateProgressTooltip(ratio, sec);
  });
  els.progressBarTrack.addEventListener("pointerleave", () => {
    if (!state.isSeeking && els.progressTooltip) {
      els.progressTooltip.classList.add("hidden");
    }
  });
  els.progressBarTrack.addEventListener("click", (e) => {
    e.stopPropagation();
    if (!state.canSeek && state.media.connected) {
      showToast("当前音源未向 SMTC 开放进度调节");
    }
  });

  els.progressSeek.addEventListener("pointerdown", () => {
    if (!state.canSeek) return;
    state.isSeeking = true;
    state.seekPreviewSec = getLivePosition();
    clearTimeout(state.idleCollapseTimer);
    els.progressSeek.classList.add("is-seeking");
  });
  els.progressSeek.addEventListener("input", (e) => {
    if (!state.canSeek) return;
    const pct = Math.max(0, Math.min(100, parseFloat(e.target.value) || 0));
    const dur = Math.max(0, state.media.duration || 0);
    const previewSec = clampSeekSeconds((pct / 100) * dur);
    state.seekPreviewSec = previewSec;
    setTextIfChanged(els.timeCurrent, formatTime(previewSec));
    updateProgressTooltip(pct / 100, previewSec);
    syncLyricsToPosition(previewSec, true);
  });
  els.progressSeek.addEventListener("change", (e) => {
    if (!state.canSeek) {
      finishSeeking(false);
      return;
    }
    const pct = Math.max(0, Math.min(100, parseFloat(e.target.value) || 0));
    if (state.isSeeking) {
      finishSeeking(true, pct);
    } else {
      // Keyboard stepUp/stepDown fires change without pointerdown
      const dur = Math.max(0, state.media.duration || 0);
      commitSeek((pct / 100) * dur);
    }
  });
  window.addEventListener("pointerup", () => {
    if (state.isSeeking) {
      finishSeeking(true, parseFloat(els.progressSeek.value) || 0);
    }
  });
  window.addEventListener("pointercancel", () => {
    if (state.isSeeking) finishSeeking(false);
  });

  // Click a lyric line to jump playback position
  els.lyricsContent.addEventListener("click", (e) => {
    const lineEl = e.target.closest(".lyric-line[data-time]");
    if (!lineEl || !state.media.connected) return;
    e.stopPropagation();
    if (!state.canSeek) {
      showToast("当前音源未向 SMTC 开放进度调节");
      return;
    }
    const t = parseFloat(lineEl.dataset.time);
    if (isFinite(t)) commitSeek(t);
  });

  // Background image resize observer
  if (els.bgImageEl) {
    els.bgImageEl.addEventListener("load", () => {
      state.bgImgNatural = {
        w: els.bgImageEl.naturalWidth || 0,
        h: els.bgImageEl.naturalHeight || 0,
      };
      layoutBgImage();
    });
  }

  if (typeof ResizeObserver !== "undefined" && els.shell) {
    const bgRo = new ResizeObserver(() => layoutBgImage());
    bgRo.observe(els.shell);
  }

  // Backend push hooks
  window.__onWindowVisibility = (event) => {
    state.windowVisible = Boolean(event.visible);
    if (event.payload) {
      const payload = event.payload;
      if (payload.theme) applyTheme(payload.theme);
      if (payload.media) applyMediaState(payload.media);
      if (payload.lyrics) applyLyricsUpdate(payload.lyrics);
    }
    syncVisibility();
  };

  window.__onConfigSync = (payload) => {
    if (!payload || typeof payload !== "object") return;
    if (payload.config && typeof payload.config === "object") {
      state.config = { ...state.config, ...payload.config };
    }
    if (typeof payload.customBgDataUrl === "string" && payload.customBgDataUrl !== state.customBgDataUrl) {
      state.customBgDataUrl = payload.customBgDataUrl;
      state.bgImgNatural = { w: 0, h: 0 };
    }
    if (typeof payload.autoStart === "boolean") {
      state.autoStart = payload.autoStart;
    }
    applyConfigToUI();
  };

  function syncVisibility() {
    const visible = state.windowVisible && !document.hidden;
    document.documentElement.classList.toggle("app-hidden", !visible);
    liquid.setVisible(visible);
    syncProgressTimer();
    if (visible) {
      state.activeLyricIdx = -1;
      updateLiveProgressAndLyrics();
    } else if (shakeCtrl) {
      shakeCtrl.reset();
    }
  }

  document.addEventListener("visibilitychange", syncVisibility);

  window.__onMediaState = (snap) => applyMediaState(snap);
  window.__onLyricsUpdate = (payload) => applyLyricsUpdate(payload);
  els.bubbleView.addEventListener("contextmenu", (e) => {
    if (state.gameMode.active) return;
    e.preventDefault();
    e.stopPropagation();
    const a = api();
    if (a && a.open_context_menu) {
      a.open_context_menu(e.screenX, e.screenY).catch(() => {});
    }
  });

  // =========================================================================
  // Anti-Risk Notification Capsule Engine (Zero-Body + 3s Pulse + 5s Merge)
  // =========================================================================
  function getNotificationHelper() {
    return window.LuminaNotifications || null;
  }

  function getTotalUnreadCount() {
    const n = state.notification;
    if (n.totalUnreadOverride !== null) return n.totalUnreadOverride;
    let sum = 0;
    n.unreadMap.forEach((item) => {
      if (item && typeof item.count === "number" && isFinite(item.count)) {
        sum += Math.max(0, Math.floor(item.count));
      }
    });
    return sum;
  }

  function getLatestUnreadItem() {
    let latest = null;
    state.notification.unreadMap.forEach((item) => {
      if (!item || item.count <= 0) return;
      if (
        !latest ||
        item.timestamp > latest.timestamp ||
        (item.timestamp === latest.timestamp && (item.receivedAt || 0) >= (latest.receivedAt || 0))
      ) {
        latest = item;
      }
    });
    return latest;
  }

  function applyNotificationAccent(resolved, updateLiquid = false) {
    if (!resolved) return;
    const rootStyle = document.documentElement.style;
    rootStyle.setProperty("--notif-rgb", resolved.rgb.join(", "));
    rootStyle.setProperty("--notif-sec-rgb", resolved.secRgb.join(", "));
    if (resolved.btnTop) rootStyle.setProperty("--notif-btn-top", resolved.btnTop);
    if (resolved.btnBottom) rootStyle.setProperty("--notif-btn-bottom", resolved.btnBottom);

    const helper = getNotificationHelper();
    if (updateLiquid && helper && !state.gameMode.active) {
      liquid.setPalette(helper.buildNotificationLiquidPalette(resolved, getEffectiveIsDark()));
    }
  }

  function renderNotificationContent(record) {
    const helper = getNotificationHelper();
    if (!helper || !record) return;
    const resolved = helper.resolveNotificationVisual(record);
    applyNotificationAccent(resolved, state.notification.expanded);
    helper.renderIconInto(els.notifyAppIcon, resolved, 20);
    if (els.notifyAppName) els.notifyAppName.textContent = record.appName || "通知";
    const count = Math.max(1, Math.floor(record.count || 1));
    if (els.notifyCountBadge) els.notifyCountBadge.textContent = helper.formatBadgeCount(count);
    if (els.notifyStatusText) {
      els.notifyStatusText.textContent = count > 1 ? `${count} 条新消息` : "新消息";
    }
  }

  function renderNotificationIndicators() {
    const helper = getNotificationHelper();
    const n = state.notification;
    const total = n.enabled ? getTotalUnreadCount() : 0;
    const latest = n.enabled ? getLatestUnreadItem() : null;
    const countText = helper ? helper.formatBadgeCount(total) : (total > 99 ? "99+" : String(total));

    if (els.shell) els.shell.classList.toggle("has-unread", total > 0);

    if (total > 0) {
      if (latest && helper && !n.expanded) {
        applyNotificationAccent(helper.resolveNotificationVisual(latest), false);
      }
      if (els.pillNotifDockWrap) els.pillNotifDockWrap.classList.remove("hidden");
      if (els.pillNotifDockIcon && helper) {
        const resolved = helper.resolveNotificationVisual(latest);
        helper.renderIconInto(els.pillNotifDockIcon, resolved, 15);
      }
      if (els.pillNotifDockCount) els.pillNotifDockCount.textContent = countText;
      if (els.bubbleBadge) els.bubbleBadge.textContent = countText;
    } else {
      if (els.pillNotifDockWrap) els.pillNotifDockWrap.classList.add("hidden");
      if (els.pillNotifDockIcon) els.pillNotifDockIcon.textContent = "";
      if (els.pillNotifDockCount) els.pillNotifDockCount.textContent = "0";
      if (els.bubbleBadge) els.bubbleBadge.textContent = "0";
    }
  }

  function triggerNotificationSheenSweep() {
    if (!els.notifySheenSweep || isReducedMotionActive()) return;
    els.notifySheenSweep.classList.remove("sweeping");
    void els.notifySheenSweep.offsetWidth;
    els.notifySheenSweep.classList.add("sweeping");
  }

  function triggerNotificationMicroPulse() {
    if (isReducedMotionActive()) return;
    if (els.shell) {
      els.shell.classList.add("pulse-flash");
      clearTimeout(state.notification.pulseFlashTimer);
      state.notification.pulseFlashTimer = setTimeout(() => {
        if (els.shell) els.shell.classList.remove("pulse-flash");
      }, 360);
    }
    if (els.notifyIconPod) {
      els.notifyIconPod.classList.remove("pop");
      void els.notifyIconPod.offsetWidth;
      els.notifyIconPod.classList.add("pop");
    }
    if (els.notifyCountBadge) {
      els.notifyCountBadge.classList.remove("bump");
      void els.notifyCountBadge.offsetWidth;
      els.notifyCountBadge.classList.add("bump");
    }
  }

  function stopNotificationCountdown() {
    const n = state.notification;
    if (n.countdownRafId !== null) {
      clearInterval(n.countdownRafId);
      n.countdownRafId = null;
    }
  }

  function startNotificationCountdown(durationMs) {
    stopNotificationCountdown();
    const n = state.notification;
    const totalMs = Math.max(500, Math.round(durationMs !== undefined ? durationMs : n.expandDurationSec * 1000));
    n.countdownTotalMs = totalMs;
    n.countdownRemainingMs = totalMs;
    n.countdownLastTick = performance.now();

    if (els.notifyCountdownFill) {
      els.notifyCountdownFill.style.transition = "none";
      els.notifyCountdownFill.style.transform = "scaleX(1)";
      void els.notifyCountdownFill.offsetWidth;
      els.notifyCountdownFill.style.transition = "";
    }

    const tick = () => {
      if (!n.expanded || state.gameMode.active) {
        stopNotificationCountdown();
        return;
      }
      const now = performance.now();
      if (n.countdownPaused) {
        n.countdownLastTick = now;
        return;
      }
      const elapsed = Math.max(0, now - n.countdownLastTick);
      n.countdownLastTick = now;
      n.countdownRemainingMs = Math.max(0, n.countdownRemainingMs - elapsed);
      const ratio = n.countdownTotalMs > 0 ? Math.max(0, Math.min(1, n.countdownRemainingMs / n.countdownTotalMs)) : 0;
      if (els.notifyCountdownFill) {
        els.notifyCountdownFill.style.transform = `scaleX(${ratio.toFixed(4)})`;
      }
      if (n.countdownRemainingMs <= 0) {
        retractNotificationCapsule(true);
      }
    };

    n.countdownRafId = setInterval(tick, 50);
  }

  function morphShellToNotifyView(onMorphStart = null) {
    clearTimeout(state.hoverExpandTimer);
    clearTimeout(state.idleCollapseTimer);
    if (state.sourceOpen) {
      state.sourceOpen = false;
      els.sourcePopover.classList.add("hidden");
    }

    const shouldMorph = !isReducedMotionActive();
    if (!shouldMorph) {
      cancelActiveMorph(false);
      els.shell.dataset.mode = "notify";
      els.shell.classList.remove("mode-pill", "mode-expanded", "mode-bubble", "notify-exiting");
      els.shell.classList.add("mode-notify");
      els.pillView.classList.add("hidden");
      els.cardView.classList.add("hidden");
      els.bubbleView.classList.add("hidden");
      if (els.notifyView) els.notifyView.classList.remove("hidden");
      liquid.setParams({ mode: "notify" });
      liquid.setPaused(Boolean(state.gameMode.active));
      syncWindowSizeAnchoredCenter();
      syncBackgroundLayers();
      if (typeof onMorphStart === "function") onMorphStart();
      return;
    }

    const fromShellW = Math.max(40, els.shell.offsetWidth || (state.winRect.w - PAD * 2));
    const fromShellH = Math.max(40, els.shell.offsetHeight || (state.winRect.h - PAD * 2));
    const fromRadius = parseFloat(getComputedStyle(els.shell).borderRadius) || currentRadius();
    const curLeft = parseFloat(getComputedStyle(els.shell).left) || 0;
    const curTop = parseFloat(getComputedStyle(els.shell).top) || 0;
    const fromCx = state.winRect.x + state.winRect.w / 2 + curLeft;
    const fromWinW = Math.round(fromShellW + PAD * 2);
    const fromWinH = Math.round(fromShellH + PAD * 2);
    const fromWinRect = {
      x: Math.round(fromCx - fromWinW / 2),
      y: Math.round(state.winRect.y + curTop),
      w: fromWinW,
      h: fromWinH,
    };

    const { toShellW, toShellH, toR, toWinRect } = computeTargetRectForMode("notify", fromWinRect);

    // Zero-resize smooth cross-fade fast path for unified pill -> notify
    if (
      state.mode === "pill" &&
      isSameWindowAndShellRect(fromWinRect, toWinRect, fromShellW, toShellW, fromShellH, toShellH, fromRadius, toR)
    ) {
      const token = ++state.morphToken;
      if (state.morphSettleTimer !== null) {
        clearTimeout(state.morphSettleTimer);
        state.morphSettleTimer = null;
      }
      if (state.notifyExitTimer !== null) {
        clearTimeout(state.notifyExitTimer);
        state.notifyExitTimer = null;
      }
      clearViewMorphClasses();
      els.shell.dataset.mode = "notify";
      els.shell.classList.remove("mode-pill", "mode-expanded", "mode-bubble", "notify-exiting");
      els.shell.classList.add("mode-notify");
      els.cardView.classList.add("hidden");
      els.bubbleView.classList.add("hidden");
      els.pillView.classList.remove("hidden");
      els.pillView.classList.add("view-morph-out");
      if (els.notifyView) {
        els.notifyView.classList.remove("hidden");
        els.notifyView.classList.add("view-morph-in");
      }
      liquid.setParams({ mode: "notify" });
      liquid.setPaused(Boolean(state.gameMode.active));
      liquid.invalidate(MORPH_DURATION_MS);
      syncBackgroundLayers();
      if (typeof onMorphStart === "function") onMorphStart();

      state.crossfadeTimer = setTimeout(() => {
        state.crossfadeTimer = null;
        if (token !== state.morphToken) return;
        els.pillView.classList.remove("view-morph-out");
        els.pillView.classList.add("hidden");
        if (els.notifyView) els.notifyView.classList.remove("view-morph-in");
      }, 380);
      return;
    }

    const token = ++state.morphToken;
    if (state.morphSettleTimer !== null) {
      clearTimeout(state.morphSettleTimer);
      state.morphSettleTimer = null;
    }
    if (state.notifyExitTimer !== null) {
      clearTimeout(state.notifyExitTimer);
      state.notifyExitTimer = null;
    }
    clearViewMorphClasses();

    // Clip immediately before swapping to notify view while envelope IPC is in flight
    els.shell.classList.add("is-morph-init");
    els.shell.classList.remove("is-morphing", "notify-exiting");
    els.shell.dataset.mode = "notify";
    els.shell.classList.remove("mode-pill", "mode-expanded", "mode-bubble");
    els.shell.classList.add("mode-notify");
    els.pillView.classList.add("hidden");
    els.cardView.classList.add("hidden");
    els.bubbleView.classList.add("hidden");
    if (els.notifyView) {
      els.notifyView.classList.remove("hidden");
      els.notifyView.classList.add("view-morph-pending");
    }

    els.shell.style.height = "";
    els.shell.style.left = "";
    els.shell.style.top = "";
    els.shell.style.width = `${SIZES.notify.w}px`;

    const envLeft = Math.min(fromWinRect.x, toWinRect.x);
    const envTop = Math.min(fromWinRect.y, toWinRect.y);
    const envRight = Math.max(fromWinRect.x + fromWinRect.w, toWinRect.x + toWinRect.w);
    const envBottom = Math.max(fromWinRect.y + fromWinRect.h, toWinRect.y + toWinRect.h);
    const envWinRect = {
      x: Math.round(envLeft),
      y: Math.round(envTop),
      w: Math.round(envRight - envLeft),
      h: Math.round(envBottom - envTop),
    };
    const envCx = envWinRect.x + envWinRect.w / 2;
    const fromLeft = (fromWinRect.x + fromWinRect.w / 2) - envCx;
    const fromTop = fromWinRect.y - envWinRect.y;
    const toLeft = (toWinRect.x + toWinRect.w / 2) - envCx;
    const toTop = toWinRect.y - envWinRect.y;
    const initClip = [(fromWinRect.x - envWinRect.x) + PAD, (fromWinRect.y - envWinRect.y) + PAD, fromShellW, fromShellH];

    els.shell.style.width = `${fromShellW}px`;
    els.shell.style.height = `${fromShellH}px`;
    els.shell.style.borderRadius = `${fromRadius}px`;
    els.shell.style.left = `${fromLeft}px`;
    els.shell.style.top = `${fromTop}px`;
    void els.shell.offsetWidth;

    state.winRect = { ...envWinRect };
    state.morphTargetRect = { ...toWinRect };
    state.morphTargetRadius = toR;
    state.isMorphing = true;
    state.morphResizing = true;
    syncBackgroundLayers();
    queueWindowBounds(envWinRect, fromRadius, PAD, initClip).then(() => {
      if (token !== state.morphToken) return;
      state.morphResizing = false;
      liquid._lastClipRect = { x: -9999, y: -9999, w: 0, h: 0 };

      void els.shell.offsetWidth;
      els.shell.classList.remove("is-morph-init");
      els.shell.classList.add("is-morphing");
      if (els.notifyView) {
        els.notifyView.classList.remove("view-morph-pending");
        els.notifyView.classList.add("view-morph-in");
      }
      liquid.setParams({ mode: "notify" });
      liquid.setPaused(Boolean(state.gameMode.active));
      liquid.invalidate(MORPH_DURATION_MS + 40);
      if (typeof onMorphStart === "function") onMorphStart();

      requestAnimationFrame(() => {
        if (token !== state.morphToken) return;
        els.shell.style.width = `${toShellW}px`;
        els.shell.style.height = `${toShellH}px`;
        els.shell.style.borderRadius = `${toR}px`;
        els.shell.style.left = `${toLeft}px`;
        els.shell.style.top = `${toTop}px`;
      });

      state.morphSettleTimer = setTimeout(async () => {
        if (token !== state.morphToken) return;
        state.morphSettleTimer = null;
        state.morphResizing = true;
        if (toLeft !== 0 || toTop !== 0) {
          els.shell.classList.add("is-morph-init");
          els.shell.classList.remove("is-morphing");
          els.shell.style.left = "";
          els.shell.style.top = "";
        }
        state.winRect = { ...toWinRect };
        await queueWindowBounds(toWinRect, toR);
        if (token !== state.morphToken) return;
        state.morphResizing = false;
        state.isMorphing = false;
        els.shell.classList.add("is-morph-init");
        els.shell.classList.remove("is-morphing");
        clearViewMorphClasses();
        clearMorphInlineStyles();
        liquid._lastClipRect = { x: -9999, y: -9999, w: 0, h: 0 };
        requestAnimationFrame(() => {
          if (token !== state.morphToken) return;
          els.shell.classList.remove("is-morph-init");
          liquid.resize();
          layoutBgImage();
          syncBackgroundLayers();
        });
      }, MORPH_DURATION_MS + 40);
    });
  }

  function expandNotificationCapsule(record, isMerge = false) {
    if (!record || state.gameMode.active || !state.notification.enabled) return;
    const n = state.notification;
    const wasExpanded = n.expanded;

    if (!wasExpanded) {
      n.returnMode = state.mode || "pill";
      n.expanded = true;
      n.countdownPaused = Boolean(state.isPointerInside);
      if (els.shell) els.shell.classList.toggle("hover-paused", n.countdownPaused);
    }

    renderNotificationContent(record);
    renderNotificationIndicators();

    if (isMerge && wasExpanded) {
      // Do NOT replay shell expand or sheen sweep inside merge window
      triggerNotificationMicroPulse();
      startNotificationCountdown(n.expandDurationSec * 1000);
      return;
    }

    if (!wasExpanded) {
      morphShellToNotifyView(() => {
        triggerNotificationSheenSweep();
        triggerNotificationMicroPulse();
      });
    } else {
      triggerNotificationSheenSweep();
      triggerNotificationMicroPulse();
    }
    startNotificationCountdown(n.expandDurationSec * 1000);
  }

  function retractNotificationCapsule(animated = true) {
    const n = state.notification;
    stopNotificationCountdown();
    n.countdownPaused = false;
    if (els.shell) els.shell.classList.remove("hover-paused", "pulse-flash");

    if (!n.expanded) {
      renderNotificationIndicators();
      return;
    }

    const targetMode = state.gameMode.active ? "bubble" : (normalizeMode(n.returnMode) || state.mode || "pill");
    setMode(targetMode, Boolean(animated) && !state.gameMode.active, state.edge);
    if (n.expanded) {
      n.expanded = false;
      resolveAndApplyActiveTheme();
    }
    renderNotificationIndicators();
  }

  function applyNotificationsConfig(notifCfg) {
    if (!notifCfg || typeof notifCfg !== "object") return;
    const n = state.notification;
    if (typeof notifCfg.enabled === "boolean") n.enabled = notifCfg.enabled;
    if (typeof notifCfg.expandDurationSec === "number" && isFinite(notifCfg.expandDurationSec)) {
      n.expandDurationSec = Math.max(1, Math.min(30, notifCfg.expandDurationSec));
    }
    if (typeof notifCfg.mergeWindowSec === "number" && isFinite(notifCfg.mergeWindowSec)) {
      n.mergeWindowSec = Math.max(0, Math.min(60, notifCfg.mergeWindowSec));
    }
    if (Array.isArray(notifCfg.whitelist)) {
      n.whitelist = notifCfg.whitelist.filter((v) => typeof v === "string" && v.trim()).map((v) => v.trim());
    }
    if (!n.enabled) {
      n.unreadMap.clear();
      n.totalUnreadOverride = null;
      n.activeAppId = null;
      retractNotificationCapsule(false);
    } else {
      renderNotificationIndicators();
    }
  }

  function clearNotification(appId) {
    const n = state.notification;
    if (appId == null) {
      n.unreadMap.clear();
      n.totalUnreadOverride = null;
      n.activeAppId = null;
      retractNotificationCapsule(false);
      return;
    }
    const id = String(appId).trim();
    if (!id) return;
    n.unreadMap.delete(id);
    n.totalUnreadOverride = null;
    if (n.activeAppId === id) {
      const next = getLatestUnreadItem();
      n.activeAppId = next ? next.appId : null;
      retractNotificationCapsule(true);
    }
    renderNotificationIndicators();
  }

  function pushNotification(rawPayload) {
    const helper = getNotificationHelper();
    const n = state.notification;
    if (!helper || !n.enabled) return false;

    const clean = helper.sanitizeNotificationPayload(rawPayload);
    if (!clean) return false;

    if (clean.revision !== null) {
      if (n.lastRevision !== null && clean.revision < n.lastRevision) {
        return false;
      }
      n.lastRevision = clean.revision;
    }

    const now = Date.now();
    const existing = n.unreadMap.get(clean.appId);
    const nextCount = clean.count !== null
      ? clean.count
      : (existing ? existing.count + 1 : 1);

    const withinMergeWindow = Boolean(
      existing &&
      n.mergeWindowSec > 0 &&
      (now - (existing.receivedAt || 0)) <= n.mergeWindowSec * 1000
    );
    const isMerge = clean.merged ?? (n.expanded && n.activeAppId === clean.appId && withinMergeWindow);

    const record = {
      appId: clean.appId,
      appName: clean.appName,
      key: clean.key || (existing ? existing.key : ""),
      presetKey: clean.presetKey || (existing ? existing.presetKey : ""),
      iconDataUrl: clean.iconDataUrl || (existing ? existing.iconDataUrl : ""),
      count: Math.max(0, nextCount),
      timestamp: clean.timestamp,
      receivedAt: now,
    };

    if (record.count > 0) {
      n.unreadMap.set(record.appId, record);
      n.activeAppId = record.appId;
    } else {
      n.unreadMap.delete(record.appId);
      if (n.activeAppId === record.appId) {
        const next = getLatestUnreadItem();
        n.activeAppId = next ? next.appId : null;
      }
    }

    n.totalUnreadOverride = clean.totalUnread !== null ? clean.totalUnread : null;

    if (state.gameMode.active) {
      // Game mode strictly suppresses notification expansion and updates static orb badge only
      renderNotificationIndicators();
      return true;
    }

    if (record.count <= 0) {
      retractNotificationCapsule(true);
      return true;
    }

    expandNotificationCapsule(record, isMerge);
    return true;
  }

  function updateNotificationState(rawState) {
    const helper = getNotificationHelper();
    const n = state.notification;
    if (!helper || !rawState || typeof rawState !== "object") return false;

    if (typeof rawState.revision === "number" && isFinite(rawState.revision)) {
      if (n.lastRevision !== null && rawState.revision < n.lastRevision) {
        return false;
      }
      n.lastRevision = rawState.revision;
    }

    const items = Array.isArray(rawState.items) ? rawState.items : null;
    const unread = Array.isArray(rawState.unread) ? rawState.unread : null;
    const snapshot = items ?? unread;
    const st = rawState.status && typeof rawState.status === "object" ? rawState.status : (unread ? rawState : null);
    if (st) {
      applyNotificationsConfig(st);
      if (typeof st.gameMode === "boolean") {
        applyGameModeState({ active: st.gameMode, targetMode: state.mode, edge: state.edge });
      }
    }

    if (!n.enabled) {
      n.unreadMap.clear();
      n.totalUnreadOverride = null;
      n.activeAppId = null;
      retractNotificationCapsule(false);
      return true;
    }

    if (snapshot) {
      const nextMap = new Map();
      const now = Date.now();
      snapshot.forEach((rawItem) => {
        const item = helper.sanitizeNotificationItem(rawItem);
        if (!item || item.count <= 0) return;
        item.receivedAt = now;
        nextMap.set(item.appId, item);
      });
      n.unreadMap = nextMap;
    }

    if (typeof rawState.totalUnread === "number" && isFinite(rawState.totalUnread)) {
      n.totalUnreadOverride = Math.max(0, Math.floor(rawState.totalUnread));
    } else if (snapshot) {
      n.totalUnreadOverride = null;
    }

    if (n.expanded) {
      const activeItem = n.activeAppId ? n.unreadMap.get(n.activeAppId) : null;
      if (activeItem && activeItem.count > 0) {
        renderNotificationContent(activeItem);
      } else {
        const latest = getLatestUnreadItem();
        n.activeAppId = latest ? latest.appId : null;
        retractNotificationCapsule(true);
      }
    } else {
      const latest = getLatestUnreadItem();
      n.activeAppId = latest ? latest.appId : null;
    }

    renderNotificationIndicators();
    return true;
  }

  function reopenLatestNotification() {
    if (state.gameMode.active || !state.notification.enabled) return;
    const latest = getLatestUnreadItem();
    if (!latest) {
      if (state.mode === "bubble") setMode("expanded");
      return;
    }
    state.notification.activeAppId = latest.appId;
    expandNotificationCapsule(latest, false);
  }

  async function handleNotificationAction(appId, action = "dismiss") {
    const n = state.notification;
    const validAction = action === "open" || action === "read" ? action : "dismiss";
    const targetAppId = appId || n.activeAppId;
    if (!targetAppId || n.actionInFlight) {
      if (!targetAppId) retractNotificationCapsule(true);
      return;
    }

    const record = n.unreadMap.get(targetAppId);
    const appName = record ? record.appName : targetAppId;
    const a = api();
    const bridgeFn = a
      ? (typeof a.handleNotificationAction === "function"
        ? a.handleNotificationAction
        : (typeof a.handle_notification_action === "function" ? a.handle_notification_action : null))
      : null;

    if (!bridgeFn) {
      clearNotification(targetAppId);
      if (validAction === "open") showToast(`已模拟打开「${appName}」主窗口`);
      else if (validAction === "read") showToast(`已将「${appName}」标为已读`);
      else showToast(`已忽略「${appName}」通知`);
      return;
    }

    n.actionInFlight = true;
    try {
      const res = await bridgeFn.call(a, targetAppId, validAction, n.lastRevision);
      const hasNestedState = res && typeof res === "object" && res.state && typeof res.state === "object";
      const hasFlatState = res && typeof res === "object" && Array.isArray(res.items);

      if (hasNestedState) {
        updateNotificationState(res.state);
      } else if (hasFlatState) {
        updateNotificationState(res);
      } else {
        clearNotification(targetAppId);
      }

      if (res && typeof res === "object" && (res.ok === false || (validAction === "open" && res.activated === false))) {
        const hint = {
          access_denied: "Windows 拒绝唤起，请从托盘打开，或以相同权限运行两个程序。",
          foreground_denied: "窗口已恢复，请从任务栏切换。",
          window_not_found: "请从托盘或开始菜单打开应用。",
          app_not_running: "请从开始菜单打开应用。",
          window_ambiguous: "无法确认主窗口，请从任务栏或托盘打开。",
          restore_failed: "窗口未恢复，请从托盘打开应用。",
        }[res.error];
        showToast(typeof hint === "string" ? `「${appName}」${hint}` : `未能激活「${appName}」主窗口`);
      } else if (validAction === "open") {
        showToast(`已打开「${appName}」主窗口`);
      } else if (validAction === "dismiss") {
        showToast(`已忽略「${appName}」通知`);
      }
    } catch (_) {
      await hydrateNotificationState();
      if (validAction === "open") {
        showToast(`未能激活「${appName}」主窗口`);
      }
    } finally {
      n.actionInFlight = false;
    }
  }

  async function hydrateNotificationState() {
    const a = api();
    if (!a) return;
    const getter = typeof a.get_notification_state === "function"
      ? a.get_notification_state
      : (typeof a.getNotificationState === "function" ? a.getNotificationState : null);
    if (!getter) return;
    try {
      const snapshot = await getter.call(a);
      state.notification.hydrated = true;
      if (snapshot && typeof snapshot === "object") {
        updateNotificationState(snapshot);
      }
    } catch (_) {}
  }

  if (els.notifOpenBtn) {
    els.notifOpenBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      handleNotificationAction(state.notification.activeAppId, "open");
    });
  }
  if (els.notifDismissBtn) {
    els.notifDismissBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      handleNotificationAction(state.notification.activeAppId, "dismiss");
    });
  }
  if (els.pillNotifDock) {
    els.pillNotifDock.addEventListener("click", (e) => {
      e.stopPropagation();
      reopenLatestNotification();
    });
  }
  if (els.bubbleView) {
    els.bubbleView.addEventListener("click", (e) => {
      if (Date.now() - state.notification.lastBubblePointerUpAt < 350) return;
      if (shakeCtrl && shakeCtrl.shouldSuppressClick()) return;
      if (state.gameMode.active) return;
      e.stopPropagation();
      if (state.notification.enabled && getTotalUnreadCount() > 0) {
        reopenLatestNotification();
      } else {
        setMode("expanded");
      }
    });
  }

  function applyGameModeState(payload) {
    if (!payload || typeof payload !== "object") return;
    const prevActive = Boolean(state.gameMode.active);
    const active = Boolean(payload.active);
    const nextEdge = normalizeEdge(payload.edge);
    if (nextEdge) applyEdgeState(nextEdge);
    state.gameMode = {
      ...state.gameMode,
      ...payload,
      active,
    };
    if (els.shell) {
      els.shell.classList.toggle("game-mode", active);
      els.shell.classList.toggle("shake-enabled", Boolean(state.config.shakeToSkip !== false) && !active);
    }
    syncProgressTimer();

    if (active) {
      if (shakeCtrl) shakeCtrl.reset();
      if (state.notification && state.notification.expanded) {
        stopNotificationCountdown();
        state.notification.expanded = false;
        state.notification.countdownPaused = false;
        if (els.shell) els.shell.classList.remove("hover-paused", "pulse-flash");
        resolveAndApplyActiveTheme();
      }
      if (!prevActive || state.mode !== "bubble" || nextEdge) {
        setMode("bubble", false, nextEdge || state.edge);
      }
      liquid.setPaused(true);
      renderNotificationIndicators();
    } else if (prevActive || payload.targetMode) {
      const target = normalizeMode(payload.targetMode) || "pill";
      setMode(target, false, nextEdge || state.edge);
      liquid.setPaused(target === "bubble");
      renderNotificationIndicators();
    }
  }

  window.__onGameMode = (payload) => applyGameModeState(payload);
  if (reducedMotion && reducedMotion.addEventListener) {
    reducedMotion.addEventListener("change", () => applyReducedMotionUI());
  }

  window.__onQuotasUpdate = (list) => applyQuotasUpdate(list);
  window.__onQuotaBusy = (ev) => {
    const busy = Boolean(ev && ev.busy);
    state.quotaRefreshing = busy;
    if (els.quotaRefreshBtn) els.quotaRefreshBtn.classList.toggle("is-spinning", busy);
  };
  window.__onSystemTheme = (theme) => applyTheme(theme);
  window.__onTrayCommand = (cmd) => {
    if (cmd === "mode_pill") setMode("pill");
    else if (cmd === "mode_expanded") setMode("expanded");
    else if (cmd === "mode_bubble") setMode("bubble");
    else if (cmd === "reset_position") {
      const a = api();
      if (a && a.reset_position) {
        a.reset_position().then((rect) => {
          if (rect) state.winRect = rect;
          showToast("已重置到屏幕顶部居中");
        }).catch(() => {});
      }
    }
  };

  // External bridge API aligned with reference FluidCloudAPI
  window.FluidCloudAPI = {
    triggerShakeNext: (opts) => (shakeCtrl ? shakeCtrl.triggerShakeNext(opts) : false),
    setBgOpacity: (val) => {
      const v = Math.max(0, Math.min(1, Number(val) || 0));
      state.config.bgOpacity = v;
      syncBackgroundLayers();
      persistConfig({ bgOpacity: v });
    },
    setLiquidOpacity: (val) => {
      const v = Math.max(0, Math.min(1, Number(val) || 0));
      state.config.liquidOpacity = v;
      state.config.glassAlpha = v;
      document.documentElement.style.setProperty("--glass-bg-alpha", v.toFixed(3));
      syncBackgroundLayers();
      persistConfig({ liquidOpacity: v, glassAlpha: v });
    },
    setBackgroundImage: (src) => {
      state.customBgDataUrl = src ? String(src) : "";
      state.bgImgNatural = { w: 0, h: 0 };
      state.config.bgImageMode = src ? "custom" : "none";
      syncBackgroundLayers();
    },
    setParams: (params = {}) => {
      if (!params || typeof params !== "object") return;
      if (typeof params.bgOpacity === "number") window.FluidCloudAPI.setBgOpacity(params.bgOpacity);
      if (typeof params.liquidOpacity === "number") window.FluidCloudAPI.setLiquidOpacity(params.liquidOpacity);
      liquid.setParams(params);
    },
    setIslandMode: (mode, edge, gameMode) => {
      const nextMode = normalizeMode(mode);
      const nextEdge = normalizeEdge(edge);
      if (nextEdge) applyEdgeState(nextEdge);
      if (typeof gameMode === "boolean") {
        applyGameModeState({ active: gameMode, targetMode: nextMode || state.mode, edge: state.edge });
      } else if (nextMode) {
        setMode(nextMode, false, state.edge);
      }
    },
    applyConfig: (cfg) => {
      if (!cfg || typeof cfg !== "object") return;
      const merged = { ...state.config, ...cfg };
      if (cfg.appearance && typeof cfg.appearance === "object") {
        if (typeof cfg.appearance.bgOpacity === "number") merged.bgOpacity = cfg.appearance.bgOpacity;
        if (typeof cfg.appearance.liquidOpacity === "number") {
          merged.liquidOpacity = cfg.appearance.liquidOpacity;
          merged.glassAlpha = cfg.appearance.liquidOpacity;
        }
        if (typeof cfg.appearance.followAlbumCover === "boolean") {
          merged.themeMode = cfg.appearance.followAlbumCover ? "adaptive" : merged.themeMode;
        }
        if (typeof cfg.appearance.orbDefaultEdge === "string") applyEdgeState(cfg.appearance.orbDefaultEdge);
      }
      if (cfg.notifications && typeof cfg.notifications === "object") {
        merged.notifications = {
          ...(state.config.notifications || {}),
          ...cfg.notifications,
        };
      }
      if (cfg.gameMode && typeof cfg.gameMode === "object") {
        merged.gameMode = {
          ...(state.config.gameMode || {}),
          ...cfg.gameMode,
        };
      }
      state.config = merged;
      applyConfigToUI();
    },
    pushNotification: (payload) => pushNotification(payload),
    updateNotificationState: (notifState) => updateNotificationState(notifState),
    clearNotification: (appId) => clearNotification(appId),
    simulateNotification: (presetOrPayload) => {
      const helper = getNotificationHelper();
      if (!helper) return false;
      if (typeof presetOrPayload === "string") {
        const preset = helper.APP_PRESETS[presetOrPayload] || helper.APP_PRESETS.WeChat;
        return pushNotification({
          appId: preset.appId,
          appName: preset.appName,
          key: preset.key,
          timestamp: Date.now(),
        });
      }
      if (presetOrPayload && typeof presetOrPayload === "object") {
        return pushNotification(presetOrPayload);
      }
      return pushNotification({
        appId: helper.APP_PRESETS.WeChat.appId,
        appName: helper.APP_PRESETS.WeChat.appName,
        key: "WeChat",
        timestamp: Date.now(),
      });
    },
    updateQuotas: (list) => applyQuotasUpdate(list),
    setActiveTab: (tab) => setActiveTab(tab),
    getState: () => {
      const items = [];
      state.notification.unreadMap.forEach((it) => {
        items.push({
          appId: it.appId,
          appName: it.appName,
          key: it.key || "",
          presetKey: it.presetKey || "",
          hasIconDataUrl: Boolean(it.iconDataUrl),
          count: it.count,
          timestamp: it.timestamp,
        });
      });
      return {
        mode: state.mode,
        edge: state.edge,
        activeTab: state.activeTab,
        glPaused: Boolean(liquid.paused),
        gameMode: { ...state.gameMode },
        reducedMotion: isReducedMotionActive(),
        bgImageMode: state.config.bgImageMode,
        bgOpacity: state.config.bgOpacity,
        liquidOpacity: state.config.liquidOpacity,
        bgRoiPill: { ...state.config.bgRoiPill },
        bgRoiCard: { ...state.config.bgRoiCard },
        notification: {
          enabled: state.notification.enabled,
          expanded: state.notification.expanded,
          activeAppId: state.notification.activeAppId,
          lastRevision: state.notification.lastRevision,
          totalUnread: getTotalUnreadCount(),
          expandDurationSec: state.notification.expandDurationSec,
          mergeWindowSec: state.notification.mergeWindowSec,
          items,
        },
      };
    },
  };

  function initStandaloneIfNeeded() {
    if (state.standaloneInitDone || api()) return;
    state.standaloneInitDone = true;
    applyConfigToUI();
    renderQuotaViews();
    renderNotificationIndicators();
    setMode("pill", false);
    syncVisibility();

    try {
      const params = new URLSearchParams(window.location.search || "");
      const demo = params.get("notifyDemo");
      if (demo === "1" || demo === "true") {
        document.documentElement.classList.add("demo-stage");
        setTimeout(() => {
          if (!state.notification.expanded && !state.gameMode.active) {
            window.FluidCloudAPI.simulateNotification("WeChat");
          }
        }, 550);
      }
    } catch (_) {}
  }

  async function bootstrap() {
    if (state.bootstrapStarted) return;
    state.bootstrapStarted = true;
    const a = api();
    if (a && a.get_initial_payload) {
      try {
        const p = await a.get_initial_payload();
        if (typeof p.visible === "boolean") state.windowVisible = p.visible;
        if (p.workArea) state.workArea = p.workArea;
        if (p.rect) state.winRect = p.rect;
        if (typeof p.customBgDataUrl === "string") state.customBgDataUrl = p.customBgDataUrl;
        if (p.config) state.config = { ...state.config, ...p.config };
        state.autoStart = Boolean(p.autoStart);
        applyConfigToUI();
        if (p.theme) applyTheme(p.theme);
        if (p.media) applyMediaState(p.media);
        if (p.lyrics) applyLyricsUpdate(p.lyrics);
        if (p.gameModeStatus) state.bootstrapGameMode = p.gameModeStatus;
        if (Array.isArray(p.quotas)) applyQuotasUpdate(p.quotas);
        if (
          (!Array.isArray(p.quotas) || p.quotas.length === 0) &&
          Array.isArray(state.config.quotas) &&
          state.config.quotas.some((q) => q && q.enabled !== false) &&
          a.refresh_quotas
        ) {
          a.refresh_quotas().then((list) => {
            if (Array.isArray(list)) applyQuotasUpdate(list);
          }).catch(() => {});
        }
      } catch (e) {}
    } else if (!state.standaloneInitDone) {
      applyConfigToUI();
      renderQuotaViews();
      renderNotificationIndicators();
    }
    if (state.bootstrapGameMode && state.bootstrapGameMode.active) {
      applyGameModeState({ ...state.bootstrapGameMode });
    } else if (!state.notification.expanded) {
      setMode("pill", false);
    }
    syncVisibility();
    await hydrateNotificationState();
    // Safety sync in case any SMTC push is missed
    setInterval(async () => {
      const curApi = api();
      if (state.windowVisible && !document.hidden && curApi && curApi.get_media_state && Date.now() - state.lastPushAt > 2200) {
        try {
          const snap = await curApi.get_media_state(state.media.coverHash || "");
          if (snap) applyMediaState(snap);
        } catch (e) {}
      }
    }, 2000);
  }

  window.addEventListener("pywebviewready", () => {
    if (!state.bootstrapStarted) bootstrap();
    else hydrateNotificationState();
  });
  if (api()) bootstrap();
  else {
    initStandaloneIfNeeded();
    updateLiveProgressAndLyrics();
  }
})();
