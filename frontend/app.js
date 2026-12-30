/**
 * Windows Fluid Cloud Desktop App Frontend Controller.
 * Connects to Python backend via pywebview event pushes (SMTC + Lyrics + System Theme + Tray).
 */
(function () {
  const PAD = 20; // matches CSS --pad (room for anti-gravity float & 3D tilt)
  const MAX_TILT = 5; // -5deg ~ +5deg
  const SIZES = {
    pill: { w: 362, h: 54, r: 27 },
    cardBase: { w: 356, h: 218, r: 26 },
    bubble: { w: 60, h: 60, r: 30 },
  };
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

    progressBarTrack: document.getElementById("progressBarTrack"),
    progressFill: document.getElementById("progressFill"),
    progressSeek: document.getElementById("progressSeek"),
    timeCurrent: document.getElementById("timeCurrent"),
    timeDuration: document.getElementById("timeDuration"),

    prevBtn: document.getElementById("prevBtn"),
    mainPlayBtn: document.getElementById("mainPlayBtn"),
    mainPlayIcon: document.getElementById("mainPlayIcon"),
    nextBtn: document.getElementById("nextBtn"),
    openAppBtn: document.getElementById("openAppBtn"),

    settingsPopover: document.getElementById("settingsPopover"),
    settingsFlickable: document.getElementById("settingsFlickable"),
    swatchBase: document.getElementById("swatchBase"),
    swatchPrimary: document.getElementById("swatchPrimary"),
    swatchSecondary: document.getElementById("swatchSecondary"),
    swatchAccent: document.getElementById("swatchAccent"),
    themeLabel: document.getElementById("themeLabel"),
    themeCombo: document.getElementById("themeCombo"),
    themeComboTrigger: document.getElementById("themeComboTrigger"),
    themeComboDot: document.getElementById("themeComboDot"),
    themeComboLabel: document.getElementById("themeComboLabel"),
    themeComboMenu: document.getElementById("themeComboMenu"),
    valBgModeLabel: document.getElementById("valBgModeLabel"),
    bgModeSeg: document.getElementById("bgModeSeg"),
    bgCustomActions: document.getElementById("bgCustomActions"),
    chooseBgBtn: document.getElementById("chooseBgBtn"),
    clearBgBtn: document.getElementById("clearBgBtn"),
    roiEditor: document.getElementById("roiEditor"),
    resetRoiBtn: document.getElementById("resetRoiBtn"),
    roiPreviewStage: document.getElementById("roiPreviewStage"),
    roiPreviewImg: document.getElementById("roiPreviewImg"),
    roiCropBox: document.getElementById("roiCropBox"),
    sliderRoiZoom: document.getElementById("sliderRoiZoom"),
    valRoiZoom: document.getElementById("valRoiZoom"),
    sliderBgOpacity: document.getElementById("sliderBgOpacity"),
    valBgOpacity: document.getElementById("valBgOpacity"),
    sliderLiquidOpacity: document.getElementById("sliderLiquidOpacity"),
    valLiquidOpacity: document.getElementById("valLiquidOpacity"),
    sliderBlur: document.getElementById("sliderBlur"),
    sliderSpeed: document.getElementById("sliderSpeed"),
    sliderRefract: document.getElementById("sliderRefract"),
    sliderDispersion: document.getElementById("sliderDispersion"),
    sliderGloss: document.getElementById("sliderGloss"),
    sliderFrost: document.getElementById("sliderFrost"),
    valBlur: document.getElementById("valBlur"),
    valSpeed: document.getElementById("valSpeed"),
    valRefract: document.getElementById("valRefract"),
    valDispersion: document.getElementById("valDispersion"),
    valGloss: document.getElementById("valGloss"),
    valFrost: document.getElementById("valFrost"),
    toggleLiquidDynamic: document.getElementById("toggleLiquidDynamic"),
    toggleHoverExpand: document.getElementById("toggleHoverExpand"),
    toggleFloatMotion: document.getElementById("toggleFloatMotion"),
    toggleAutostart: document.getElementById("toggleAutostart"),
    resetPosBtn: document.getElementById("resetPosBtn"),

    bubbleCover: document.getElementById("bubbleCover"),
    bubbleCoverFallback: document.getElementById("bubbleCoverFallback"),
    bubbleProgressRing: document.getElementById("bubbleProgressRing"),
    bubblePulseRing: document.getElementById("bubblePulseRing"),
    bubbleWave: document.getElementById("bubbleWave"),

    toast: document.getElementById("toast"),
  };

  const PLASMA_PALETTE = (window.LiquidGL && window.LiquidGL.PLASMA_PALETTE) || {
    base: [0.08, 0.02, 0.08],
    primary: [1.00, 0.22, 0.58],
    secondary: [1.00, 0.62, 0.12],
    accent: [0.48, 0.18, 1.00],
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
    config: {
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
    },
    customBgDataUrl: "",
    bgImgNatural: { w: 0, h: 0 },
    bgActiveSrc: "",
    roiEditTarget: "card", // 'card' | 'pill'
    roiImgNatural: { w: 0, h: 0 },
    roiPreviewBox: { left: 0, top: 0, w: 0, h: 0 },
    lastBackdropVisible: null,
    autoStart: false,
    systemTheme: null,
    coverPalette: null,
    extractedCoverKey: "",
    comboOpen: false,
    bootstrapStarted: false,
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
      lastUpdatedMs: Date.now(),
      playbackRate: 1.0,
      controls: { play: false, pause: false, toggle: false, next: false, prev: false, seek: false },
    },
    lyrics: { key: "", source: "none", lines: [] },
    activeLyricIdx: -1,
    sourceOpen: false,
    settingsOpen: false,

    // Optimistic lock to prevent stale SMTC snapshot from reverting Play/Pause clicks
    pendingPlayUntil: 0,
    expectedPlaying: null,
    lastPushAt: 0,
    configSaveTimer: null,
    pendingConfig: {},
    configSaveInFlight: false,
    windowBoundsInFlight: false,
    pendingWindowBounds: null,

    // Window rect & work area in screen pixels
    winRect: { x: 0, y: 8, w: SIZES.pill.w, h: SIZES.pill.h },
    workArea: { left: 0, top: 0, width: 1920, height: 1040 },

    // Timers
    hoverExpandTimer: null,
    idleCollapseTimer: null,
    isPointerInside: false,
    isDragging: false,
    isSeeking: false,
  };

  const liquid = new window.LiquidGL(els.canvas, els.shell);
  liquid.onShellRect = (x, y, w, h) => {
    const a = api();
    if (a && a.update_backdrop_clip) {
      a.update_backdrop_clip(x, y, w, h, currentRadius()).catch(() => {});
    }
  };

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function queueWindowBounds(rect, radius, pad = null) {
    const a = api();
    if (!a || !a.set_window_bounds) return;
    state.pendingWindowBounds = { x: rect.x, y: rect.y, w: rect.w, h: rect.h, radius, pad };
    if (state.windowBoundsInFlight) return;

    state.windowBoundsInFlight = true;
    const drain = async () => {
      while (state.pendingWindowBounds) {
        const bounds = state.pendingWindowBounds;
        state.pendingWindowBounds = null;
        try {
          await a.set_window_bounds(bounds.x, bounds.y, bounds.w, bounds.h, bounds.radius, bounds.pad);
        } catch (_) {}
      }
      state.windowBoundsInFlight = false;
    };
    drain();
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

  function syncProgressTimer() {
    const needed = state.windowVisible && !document.hidden && state.media.connected && state.media.isPlaying;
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
      base: hslToRgbNorm(primaryH, Math.min(0.65, primaryS * 0.7), 0.065),
      primary: hslToRgbNorm(primaryH, primaryS, primaryL),
      secondary: hslToRgbNorm(secondaryH, secondaryS, secondaryL),
      accent: hslToRgbNorm(accentH, accentS, accentL),
    };
  }

  function systemThemeToLiquidPalette(sysTheme) {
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

  function syncThemeComboUI(mode) {
    const valid = THEME_MODE_LABELS[mode] ? mode : "plasma";
    if (els.themeComboLabel) els.themeComboLabel.textContent = THEME_MODE_LABELS[valid];
    if (els.themeComboDot) {
      els.themeComboDot.className = `combo-dot dot-${valid}`;
    }
    if (els.themeComboMenu) {
      els.themeComboMenu.querySelectorAll(".liquid-combo-option").forEach((opt) => {
        const active = opt.dataset.value === valid;
        opt.classList.toggle("active", active);
        opt.setAttribute("aria-selected", active ? "true" : "false");
      });
    }
  }

  function applyResolvedPalette(palette, label, isDark = true) {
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

    if (els.themeLabel) els.themeLabel.textContent = label;
    if (els.swatchBase) els.swatchBase.style.background = rgbNormToCss(palette.base);
    if (els.swatchPrimary) els.swatchPrimary.style.background = rgbNormToCss(palette.primary);
    if (els.swatchSecondary) els.swatchSecondary.style.background = rgbNormToCss(palette.secondary);
    if (els.swatchAccent) els.swatchAccent.style.background = rgbNormToCss(palette.accent);

    liquid.setPalette(palette);
  }

  function resolveAndApplyActiveTheme() {
    const mode = THEME_MODE_LABELS[state.config.themeMode] ? state.config.themeMode : "plasma";
    syncThemeComboUI(mode);

    if (mode === "plasma") {
      applyResolvedPalette(PLASMA_PALETTE, "霓虹熔岩", true);
    } else if (mode === "adaptive") {
      const hasCover = Boolean(state.media.connected && state.media.cover && state.coverPalette);
      if (hasCover) {
        applyResolvedPalette(state.coverPalette, "封面自适应", true);
      } else {
        const sys = state.systemTheme;
        applyResolvedPalette(
          systemThemeToLiquidPalette(sys),
          "自适应 · 系统主题",
          sys ? Boolean(sys.isDark) : true
        );
      }
    } else {
      const sys = state.systemTheme;
      applyResolvedPalette(
        systemThemeToLiquidPalette(sys),
        (sys && sys.label) || "Windows 系统主题",
        sys ? Boolean(sys.isDark) : true
      );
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
        const palette = extractLiquidGlassPalette(img);
        if (state.extractedCoverKey === key) {
          state.coverPalette = palette;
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
    if (els.toggleFloatMotion) els.toggleFloatMotion.checked = on;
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

  function getActiveRoiKey(target) {
    return target === "pill" ? "bgRoiPill" : "bgRoiCard";
  }

  function getRoiEditTargetBoxAspect() {
    return state.roiEditTarget === "pill"
      ? (SIZES.pill.w / SIZES.pill.h)
      : (SIZES.cardBase.w / SIZES.cardBase.h);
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

  function renderRoiEditor() {
    const editor = els.roiEditor;
    if (!editor || editor.classList.contains("hidden")) return;
    const stage = els.roiPreviewStage;
    const previewImg = els.roiPreviewImg;
    const cropBox = els.roiCropBox;
    if (!stage || !previewImg || !cropBox) return;

    const target = state.roiEditTarget === "pill" ? "pill" : "card";
    const key = getActiveRoiKey(target);
    const roi = normalizeRoi(state.config[key]);

    editor.querySelectorAll(".roi-tab").forEach((btn) => {
      const active = btn.dataset.target === target;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    if (els.sliderRoiZoom) els.sliderRoiZoom.value = roi.zoom.toFixed(2);
    if (els.valRoiZoom) els.valRoiZoom.textContent = `${roi.zoom.toFixed(2)}x`;

    const sw = stage.clientWidth || 0;
    const sh = stage.clientHeight || 0;
    const W = state.roiImgNatural.w || previewImg.naturalWidth || 0;
    const H = state.roiImgNatural.h || previewImg.naturalHeight || 0;
    if (sw <= 0 || sh <= 0 || W <= 0 || H <= 0) return;

    // Fit entire image inside preview stage (contain)
    const containScale = Math.min(sw / W, sh / H);
    const dispW = W * containScale;
    const dispH = H * containScale;
    const imgLeft = (sw - dispW) / 2;
    const imgTop = (sh - dispH) / 2;

    previewImg.style.width = `${dispW.toFixed(2)}px`;
    previewImg.style.height = `${dispH.toFixed(2)}px`;
    previewImg.style.left = `${imgLeft.toFixed(2)}px`;
    previewImg.style.top = `${imgTop.toFixed(2)}px`;
    state.roiPreviewBox = { left: imgLeft, top: imgTop, w: dispW, h: dispH };

    const targetAspect = getRoiEditTargetBoxAspect();
    const clamped = clampRoiForAspect(roi, W, H, targetAspect, 1);
    const cropW = clamped.visW * dispW;
    const cropH = clamped.visH * dispH;
    const cropLeft = imgLeft + (clamped.cx - clamped.visW / 2) * dispW;
    const cropTop = imgTop + (clamped.cy - clamped.visH / 2) * dispH;

    cropBox.style.width = `${cropW.toFixed(2)}px`;
    cropBox.style.height = `${cropH.toFixed(2)}px`;
    cropBox.style.left = `${cropLeft.toFixed(2)}px`;
    cropBox.style.top = `${cropTop.toFixed(2)}px`;
  }

  function syncBgSettingsUI() {
    const mode = BG_MODE_LABELS[state.config.bgImageMode] ? state.config.bgImageMode : "none";
    if (els.valBgModeLabel) els.valBgModeLabel.textContent = BG_MODE_LABELS[mode];
    if (els.bgModeSeg) {
      els.bgModeSeg.querySelectorAll(".seg-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.mode === mode);
      });
    }
    const isCustom = mode === "custom";
    const hasCustomImg = Boolean(state.customBgDataUrl);
    if (els.bgCustomActions) els.bgCustomActions.classList.toggle("hidden", !isCustom);
    if (els.clearBgBtn) els.clearBgBtn.classList.toggle("hidden", !(isCustom && hasCustomImg));
    const showRoi = isCustom && hasCustomImg;
    if (els.roiEditor) els.roiEditor.classList.toggle("hidden", !showRoi);
    if (showRoi && els.roiPreviewImg && els.roiPreviewImg.getAttribute("src") !== state.customBgDataUrl) {
      els.roiPreviewImg.src = state.customBgDataUrl;
    }
    if (showRoi) {
      requestAnimationFrame(() => renderRoiEditor());
    }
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

    const backdropVisible = !pureFloating;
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

    if (els.sliderBgOpacity) els.sliderBgOpacity.value = Math.round(c.bgOpacity * 100);
    if (els.valBgOpacity) els.valBgOpacity.textContent = `${Math.round(c.bgOpacity * 100)}%`;
    if (els.sliderLiquidOpacity) els.sliderLiquidOpacity.value = Math.round(c.liquidOpacity * 100);
    if (els.valLiquidOpacity) els.valLiquidOpacity.textContent = `${Math.round(c.liquidOpacity * 100)}%`;
    els.sliderBlur.value = c.blur;
    if (els.sliderSpeed) els.sliderSpeed.value = c.liquidSpeed;
    if (els.sliderRefract) els.sliderRefract.value = c.refract;
    if (els.sliderDispersion) els.sliderDispersion.value = c.dispersion;
    if (els.sliderGloss) els.sliderGloss.value = c.gloss;
    if (els.sliderFrost) els.sliderFrost.value = c.frost;

    els.valBlur.textContent = `${c.blur.toFixed(1)}px`;
    if (els.valSpeed) els.valSpeed.textContent = c.liquidSpeed.toFixed(2);
    if (els.valRefract) els.valRefract.textContent = c.refract.toFixed(2);
    if (els.valDispersion) els.valDispersion.textContent = c.dispersion.toFixed(2);
    if (els.valGloss) els.valGloss.textContent = c.gloss.toFixed(2);
    if (els.valFrost) els.valFrost.textContent = c.frost.toFixed(2);

    if (els.toggleLiquidDynamic) els.toggleLiquidDynamic.checked = c.liquidDynamic;
    els.toggleHoverExpand.checked = Boolean(c.hoverExpand);
    applyFloatEnabled(c.floatEnabled !== false);
    els.toggleAutostart.checked = Boolean(state.autoStart);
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
    });
    syncBgSettingsUI();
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

  function currentRadius() {
    if (state.mode === "pill") return SIZES.pill.r;
    if (state.mode === "bubble") return SIZES.bubble.r;
    return SIZES.cardBase.r;
  }

  function computeTargetSize() {
    if (state.mode === "pill") return { w: SIZES.pill.w + PAD * 2, h: SIZES.pill.h + PAD * 2, r: SIZES.pill.r };
    if (state.mode === "bubble") return { w: SIZES.bubble.w + PAD * 2, h: SIZES.bubble.h + PAD * 2, r: SIZES.bubble.r };
    const measured = Math.ceil(
      els.cardView.offsetHeight ||
      els.shell.offsetHeight ||
      SIZES.cardBase.h
    );
    const maxH = Math.min(740, Math.max(420, (state.workArea.height || 900) - 24));
    return { w: SIZES.cardBase.w + PAD * 2, h: Math.max(180, Math.min(maxH, measured)) + PAD * 2, r: SIZES.cardBase.r };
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

  function syncWindowSizeAnchoredCenter() {
    const oldCx = state.winRect.x + state.winRect.w / 2;
    const oldY = state.winRect.y;
    requestAnimationFrame(() => {
      const target = computeTargetSize();
      let desiredX = oldCx - target.w / 2;
      let desiredY = oldY;
      if (state.mode === "bubble") {
        // Auto-dock mini bubble to the nearest of the 4 screen edges
        const snapped = snapBubbleToNearestEdge(desiredX, oldY, target.w, target.h, 6);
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

  function setMode(nextMode, impulse = true) {
    if (nextMode !== "pill" && nextMode !== "expanded" && nextMode !== "bubble") return;
    clearTimeout(state.hoverExpandTimer);
    clearTimeout(state.idleCollapseTimer);

    const prevMode = state.mode;
    state.mode = nextMode;
    els.shell.dataset.mode = nextMode;
    els.shell.classList.remove("mode-pill", "mode-expanded", "mode-bubble");
    els.shell.classList.add(`mode-${nextMode}`);

    els.pillView.classList.toggle("hidden", nextMode !== "pill");
    els.cardView.classList.toggle("hidden", nextMode !== "expanded");
    els.bubbleView.classList.toggle("hidden", nextMode !== "bubble");
    liquid.setParams({ mode: nextMode });

    if (nextMode !== "expanded") {
      state.sourceOpen = false;
      state.settingsOpen = false;
      els.sourcePopover.classList.add("hidden");
      els.settingsPopover.classList.add("hidden");
      els.settingsBtn.classList.remove("active");
    }

    syncWindowSizeAnchoredCenter();
    syncBackgroundLayers();
    state.activeLyricIdx = -1;
    updateLiveProgressAndLyrics();
    if (nextMode === "expanded" && state.config.showLyricsPanel) {
      requestAnimationFrame(() => scrollActiveLyricToCenter(true));
      requestAnimationFrame(() => requestAnimationFrame(() => scrollActiveLyricToCenter(true)));
    }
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
    state.media = {
      ...state.media,
      ...snap,
      cover: preservedCover,
      coverHash: nextCoverHash,
      isPlaying: effectivePlaying,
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
    if (state.config.bgImageMode === "cover") syncBackgroundLayers();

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

    // Only enable seek slider when the active media app natively supports SMTC seek
    const canSeek = Boolean(connected && c.seek && state.media.duration > 0);
    els.progressSeek.classList.toggle("hidden", !canSeek);
    els.progressBarTrack.title = canSeek ? "拖动调整播放进度" : "当前音源未向 SMTC 开放进度拖动（仅实时同步）";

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
      behavior: instant ? "auto" : "smooth",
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

  function updateLiveProgressAndLyrics() {
    if (!state.windowVisible || document.hidden) return;
    const dur = Math.max(0, state.media.duration || 0);
    const pos = getLivePosition();
    const pct = dur > 0 ? Math.max(0, Math.min(100, (pos / dur) * 100)) : 0;

    if (state.mode === "expanded") {
      if (!state.isSeeking) {
        const width = pct.toFixed(2) + "%";
        if (els.progressFill.style.width !== width) els.progressFill.style.width = width;
        if (Number(els.progressSeek.value) !== pct) els.progressSeek.value = pct;
      }
      setTextIfChanged(els.timeCurrent, formatTime(pos));
      setTextIfChanged(els.timeDuration, formatTime(dur));
    } else if (state.mode === "bubble") {
      const offset = (BUBBLE_CIRCUMFERENCE * (1 - pct / 100)).toFixed(2);
      if (els.bubbleProgressRing.style.strokeDashoffset !== offset) {
        els.bubbleProgressRing.style.strokeDashoffset = offset;
      }
    }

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
            scrollActiveLyricToCenter(false);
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

  // Hover expand / idle collapse (Dynamic Island rhythm)
  function scheduleCollapse() {
    clearTimeout(state.idleCollapseTimer);
    if (state.mode !== "expanded" || state.config.pinned || state.settingsOpen || state.sourceOpen || state.isDragging) {
      return;
    }
    state.idleCollapseTimer = setTimeout(() => {
      if (!state.isPointerInside && !state.config.pinned && !state.settingsOpen && !state.sourceOpen && !state.isDragging) {
        setMode("pill");
      }
    }, 2500);
  }

  els.shell.addEventListener("pointerenter", () => {
    state.isPointerInside = true;
    clearTimeout(state.idleCollapseTimer);
    if (state.mode === "pill" && state.config.hoverExpand && !state.isDragging) {
      clearTimeout(state.hoverExpandTimer);
      state.hoverExpandTimer = setTimeout(() => {
        if (state.isPointerInside && state.mode === "pill" && !state.isDragging) {
          setMode("expanded");
        }
      }, 800);
    }
  });

  els.shell.addEventListener("pointerleave", () => {
    state.isPointerInside = false;
    liquid.resetPointer();
    clearTimeout(state.hoverExpandTimer);
    scheduleCollapse();
  });

  // 3D mouse-follow tilt parallax on the stage
  if (els.stage && els.stage3d) {
    els.stage.addEventListener("pointermove", (e) => {
      if (state.isDragging) {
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

  // Native desktop dragging (no drag-induced grating/slosh effects)
  (function setupDragging() {
    let dragging = false;
    let moved = false;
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

    els.shell.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button, input, label, .header-actions, .source-pill, .lyrics-panel, .popover")) return;
      // In expanded card mode, ONLY allow dragging from the top grip handle or header bar
      if (state.mode === "expanded" && !e.target.closest("#cardDragHandle, .card-header")) return;

      dragging = true;
      state.isDragging = true;
      moved = false;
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
        liquid.setPointer(e.clientX, e.clientY);
        return;
      }
      const dx = e.screenX - startScreenX;
      const dy = e.screenY - startScreenY;

      if (Math.abs(dx) > 8 || Math.abs(dy) > 8) moved = true;
      if (!moved) return;

      pendingMove = clampWindowBounds(startWinX + dx, startWinY + dy, state.winRect.w, state.winRect.h);
      if (!rafId) rafId = requestAnimationFrame(flushMove);
    });

    const endDrag = () => {
      if (!dragging) return;
      dragging = false;
      state.isDragging = false;
      if (pendingMove) flushMove();

      if (!moved && (state.mode === "pill" || state.mode === "bubble")) {
        setMode("expanded");
        return;
      }

      // Snap mini bubble gently to nearest of the 4 screen edges
      if (state.mode === "bubble" && moved) {
        const snapped = snapBubbleToNearestEdge(state.winRect.x, state.winRect.y, state.winRect.w, state.winRect.h, 6);
        state.winRect.x = snapped.x;
        state.winRect.y = snapped.y;
        queueWindowBounds(state.winRect, SIZES.bubble.r);
      }

      if (moved) {
        persistConfig({ posX: state.winRect.x, posY: state.winRect.y }, true);
      }
      scheduleCollapse();
    };

    els.shell.addEventListener("pointerup", endDrag);
    els.shell.addEventListener("pointercancel", endDrag);
  })();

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
    els.lyricsPanel.classList.toggle("hidden", !show);
    syncWindowSizeAnchoredCenter();
    if (show) {
      state.activeLyricIdx = -1;
      updateLiveProgressAndLyrics();
      requestAnimationFrame(() => scrollActiveLyricToCenter(true));
      requestAnimationFrame(() => requestAnimationFrame(() => scrollActiveLyricToCenter(true)));
    }
  });

  els.sourceBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    state.sourceOpen = !state.sourceOpen;
    if (state.sourceOpen) {
      state.settingsOpen = false;
      els.settingsPopover.classList.add("hidden");
      els.settingsBtn.classList.remove("active");
      renderSourceList();
    }
    els.sourcePopover.classList.toggle("hidden", !state.sourceOpen);
    syncWindowSizeAnchoredCenter();
  });

  els.settingsBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    state.settingsOpen = !state.settingsOpen;
    if (state.settingsOpen) {
      state.sourceOpen = false;
      els.sourcePopover.classList.add("hidden");
    }
    els.settingsBtn.classList.toggle("active", state.settingsOpen);
    els.settingsPopover.classList.toggle("hidden", !state.settingsOpen);
    if (state.settingsOpen) {
      syncBgSettingsUI();
      requestAnimationFrame(() => renderRoiEditor());
    }
    syncWindowSizeAnchoredCenter();
  });

  // Seek slider (active only if SMTC exposes seek)
  els.progressSeek.addEventListener("pointerdown", () => { state.isSeeking = true; });
  els.progressSeek.addEventListener("input", (e) => {
    const pct = parseFloat(e.target.value) || 0;
    els.progressFill.style.width = `${pct}%`;
    els.timeCurrent.textContent = formatTime((pct / 100) * (state.media.duration || 0));
  });
  els.progressSeek.addEventListener("change", (e) => {
    const pct = parseFloat(e.target.value) || 0;
    const sec = (pct / 100) * (state.media.duration || 0);
    state.isSeeking = false;
    const a = api();
    if (a && a.seek_to) a.seek_to(sec).catch(() => {});
  });

  // Flickable drag-momentum scrolling for compact settings card
  (function setupSettingsFlickable() {
    const el = els.settingsFlickable;
    if (!el) return;
    let flicking = false;
    let startY = 0;
    let lastY = 0;
    let lastTime = 0;
    let vel = 0;
    let inertiaId = 0;

    function stopInertia() {
      if (inertiaId) {
        cancelAnimationFrame(inertiaId);
        inertiaId = 0;
      }
    }

    function runInertia() {
      const now = performance.now();
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTime) / 1000));
      lastTime = now;
      if (Math.abs(vel) < 8) {
        inertiaId = 0;
        return;
      }
      const prev = el.scrollTop;
      el.scrollTop -= vel * dt;
      if (el.scrollTop === prev) {
        inertiaId = 0;
        return;
      }
      vel *= Math.pow(0.05, dt);
      inertiaId = requestAnimationFrame(runInertia);
    }

    el.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      if (e.target.closest("input, button, .mood-switch, .liquid-combo, .liquid-combo-menu, .roi-editor")) return;
      stopInertia();
      flicking = true;
      startY = lastY = e.clientY;
      lastTime = performance.now();
      vel = 0;
      el.classList.add("is-flicking");
      try { el.setPointerCapture(e.pointerId); } catch (_) {}
    });

    el.addEventListener("pointermove", (e) => {
      if (!flicking) return;
      const now = performance.now();
      const dy = e.clientY - lastY;
      const dt = Math.max(0.004, (now - lastTime) / 1000);
      el.scrollTop -= dy;
      vel = (dy / dt) * 0.7 + vel * 0.3;
      lastY = e.clientY;
      lastTime = now;
    });

    const endFlick = () => {
      if (!flicking) return;
      flicking = false;
      el.classList.remove("is-flicking");
      if (Math.abs(lastY - startY) > 4 && Math.abs(vel) > 40) {
        lastTime = performance.now();
        inertiaId = requestAnimationFrame(runInertia);
      }
    };

    el.addEventListener("pointerup", endFlick);
    el.addEventListener("pointercancel", endFlick);
    el.addEventListener("wheel", stopInertia, { passive: true });
  })();

  // Liquid Glass Theme Mode ComboBox
  (function setupThemeComboBox() {
    const combo = els.themeCombo;
    const trigger = els.themeComboTrigger;
    const menu = els.themeComboMenu;
    if (!combo || !trigger || !menu) return;

    function setComboOpen(open) {
      state.comboOpen = Boolean(open);
      combo.classList.toggle("open", state.comboOpen);
      trigger.setAttribute("aria-expanded", state.comboOpen ? "true" : "false");
    }

    function chooseMode(mode) {
      if (!THEME_MODE_LABELS[mode]) return;
      state.config.themeMode = mode;
      persistConfig({ themeMode: mode }, true);
      resolveAndApplyActiveTheme();
      setComboOpen(false);
      showToast(`已切换为「${THEME_MODE_LABELS[mode]}」`);
    }

    trigger.addEventListener("click", (e) => {
      e.stopPropagation();
      setComboOpen(!state.comboOpen);
    });

    trigger.addEventListener("keydown", (e) => {
      const order = ["plasma", "adaptive", "system"];
      const idx = Math.max(0, order.indexOf(state.config.themeMode));
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        setComboOpen(!state.comboOpen);
      } else if (e.key === "Escape") {
        setComboOpen(false);
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        if (!state.comboOpen) setComboOpen(true);
        else chooseMode(order[(idx + 1) % order.length]);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        if (!state.comboOpen) setComboOpen(true);
        else chooseMode(order[(idx - 1 + order.length) % order.length]);
      }
    });

    menu.querySelectorAll(".liquid-combo-option").forEach((opt) => {
      opt.addEventListener("click", (e) => {
        e.stopPropagation();
        chooseMode(opt.dataset.value);
      });
    });

    document.addEventListener("pointerdown", (e) => {
      if (state.comboOpen && !combo.contains(e.target)) {
        setComboOpen(false);
      }
    });
  })();

  // Background image layers & embedded ROI editor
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

  if (els.roiPreviewImg) {
    els.roiPreviewImg.addEventListener("load", () => {
      state.roiImgNatural = {
        w: els.roiPreviewImg.naturalWidth || 0,
        h: els.roiPreviewImg.naturalHeight || 0,
      };
      renderRoiEditor();
    });
  }

  if (els.bgModeSeg) {
    els.bgModeSeg.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const mode = btn.dataset.mode;
        if (!BG_MODE_LABELS[mode]) return;
        state.config.bgImageMode = mode;
        persistConfig({ bgImageMode: mode }, true);
        syncBgSettingsUI();
        syncBackgroundLayers();
        syncWindowSizeAnchoredCenter();
        showToast(`底图模式：${BG_MODE_LABELS[mode]}`);
      });
    });
  }

  if (els.chooseBgBtn) {
    els.chooseBgBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const a = api();
      if (!a || !a.choose_bg_image) return;
      try {
        const res = await a.choose_bg_image();
        if (res && res.ok) {
          state.customBgDataUrl = res.dataUrl || "";
          state.bgImgNatural = { w: 0, h: 0 };
          state.roiImgNatural = { w: 0, h: 0 };
          if (res.config) state.config = { ...state.config, ...res.config };
          state.config.bgImageMode = "custom";
          state.config.bgRoiPill = { ...DEFAULT_ROI };
          state.config.bgRoiCard = { ...DEFAULT_ROI };
          syncBgSettingsUI();
          syncBackgroundLayers();
          syncWindowSizeAnchoredCenter();
          showToast("已更换背景图片");
        } else if (res && res.error) {
          showToast("选择图片失败");
        }
      } catch (_) {
        showToast("选择图片失败");
      }
    });
  }

  if (els.clearBgBtn) {
    els.clearBgBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const a = api();
      if (!a || !a.clear_bg_image) return;
      try {
        const res = await a.clear_bg_image();
        if (res && res.ok) {
          state.customBgDataUrl = "";
          state.bgImgNatural = { w: 0, h: 0 };
          state.roiImgNatural = { w: 0, h: 0 };
          if (res.config) state.config = { ...state.config, ...res.config };
          syncBgSettingsUI();
          syncBackgroundLayers();
          syncWindowSizeAnchoredCenter();
          showToast("已清除自定义图片");
        }
      } catch (_) {}
    });
  }

  (function setupRoiEditor() {
    const editor = els.roiEditor;
    const stage = els.roiPreviewStage;
    if (!editor || !stage) return;

    function updateActiveRoi(partial, immediate = false) {
      const key = getActiveRoiKey(state.roiEditTarget);
      const cur = normalizeRoi(state.config[key]);
      const W = state.roiImgNatural.w || (els.roiPreviewImg && els.roiPreviewImg.naturalWidth) || 0;
      const H = state.roiImgNatural.h || (els.roiPreviewImg && els.roiPreviewImg.naturalHeight) || 0;
      const merged = normalizeRoi({ ...cur, ...partial });
      const clamped = clampRoiForAspect(merged, W, H, getRoiEditTargetBoxAspect(), 1);
      const next = {
        cx: Number(clamped.cx.toFixed(4)),
        cy: Number(clamped.cy.toFixed(4)),
        zoom: Number(clamped.zoom.toFixed(2)),
      };
      state.config[key] = next;
      renderRoiEditor();
      layoutBgImage();
      persistConfig({ [key]: next }, immediate);
    }

    editor.querySelectorAll(".roi-tab").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const target = btn.dataset.target === "pill" ? "pill" : "card";
        state.roiEditTarget = target;
        renderRoiEditor();
      });
    });

    if (els.resetRoiBtn) {
      els.resetRoiBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        updateActiveRoi({ ...DEFAULT_ROI }, true);
        showToast(state.roiEditTarget === "pill" ? "已重置胶囊显示区域" : "已重置卡片显示区域");
      });
    }

    if (els.sliderRoiZoom) {
      els.sliderRoiZoom.addEventListener("input", (e) => {
        const val = parseFloat(e.target.value);
        if (!isFinite(val)) return;
        updateActiveRoi({ zoom: val }, false);
      });
    }

    let dragging = false;
    let startX = 0;
    let startY = 0;
    let startCx = 0.5;
    let startCy = 0.5;

    stage.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.stopPropagation();
      const key = getActiveRoiKey(state.roiEditTarget);
      const roi = normalizeRoi(state.config[key]);
      dragging = true;
      startX = e.clientX;
      startY = e.clientY;
      startCx = roi.cx;
      startCy = roi.cy;
      stage.classList.add("is-dragging");
      try { stage.setPointerCapture(e.pointerId); } catch (_) {}
    });

    stage.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      e.stopPropagation();
      const pb = state.roiPreviewBox;
      if (pb.w <= 0 || pb.h <= 0) return;
      const dx = (e.clientX - startX) / pb.w;
      const dy = (e.clientY - startY) / pb.h;
      updateActiveRoi({ cx: startCx + dx, cy: startCy + dy }, false);
    });

    const endRoiDrag = (e) => {
      if (!dragging) return;
      if (e) e.stopPropagation();
      dragging = false;
      stage.classList.remove("is-dragging");
      const key = getActiveRoiKey(state.roiEditTarget);
      persistConfig({ [key]: state.config[key] }, true);
    };
    stage.addEventListener("pointerup", endRoiDrag);
    stage.addEventListener("pointercancel", endRoiDrag);

    stage.addEventListener("wheel", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const key = getActiveRoiKey(state.roiEditTarget);
      const cur = normalizeRoi(state.config[key]);
      const delta = e.deltaY < 0 ? 0.12 : -0.12;
      updateActiveRoi({ zoom: cur.zoom + delta }, false);
    }, { passive: false });
  })();

  // Settings sliders & Liquid Glass Sad-to-Happy toggles
  if (els.sliderBgOpacity) {
    els.sliderBgOpacity.addEventListener("input", (e) => {
      const val = Math.max(0, Math.min(1, parseInt(e.target.value, 10) / 100));
      state.config.bgOpacity = val;
      if (els.valBgOpacity) els.valBgOpacity.textContent = `${Math.round(val * 100)}%`;
      syncBackgroundLayers();
      persistConfig({ bgOpacity: val });
    });
  }
  if (els.sliderLiquidOpacity) {
    els.sliderLiquidOpacity.addEventListener("input", (e) => {
      const val = Math.max(0, Math.min(1, parseInt(e.target.value, 10) / 100));
      state.config.liquidOpacity = val;
      state.config.glassAlpha = val;
      if (els.valLiquidOpacity) els.valLiquidOpacity.textContent = `${Math.round(val * 100)}%`;
      document.documentElement.style.setProperty("--glass-bg-alpha", val.toFixed(3));
      syncBackgroundLayers();
      persistConfig({ liquidOpacity: val, glassAlpha: val });
    });
  }
  els.sliderBlur.addEventListener("input", (e) => {
    const val = Math.max(1.0, parseFloat(e.target.value) || 1.0);
    els.valBlur.textContent = `${val.toFixed(1)}px`;
    document.documentElement.style.setProperty("--glass-blur", `${val.toFixed(1)}px`);
    persistConfig({ blur: val });
  });
  function bindLiquidSlider(sliderEl, labelEl, configKey) {
    if (!sliderEl) return;
    sliderEl.addEventListener("input", (e) => {
      const val = parseFloat(e.target.value);
      if (!isFinite(val)) return;
      if (labelEl) labelEl.textContent = val.toFixed(2);
      liquid.setParams({ [configKey]: val });
      persistConfig({ [configKey]: val });
    });
  }
  bindLiquidSlider(els.sliderSpeed, els.valSpeed, "liquidSpeed");
  bindLiquidSlider(els.sliderRefract, els.valRefract, "refract");
  bindLiquidSlider(els.sliderDispersion, els.valDispersion, "dispersion");
  bindLiquidSlider(els.sliderGloss, els.valGloss, "gloss");
  bindLiquidSlider(els.sliderFrost, els.valFrost, "frost");

  if (els.toggleLiquidDynamic) {
    els.toggleLiquidDynamic.addEventListener("change", (e) => {
      const enabled = Boolean(e.target.checked);
      liquid.setParams({ liquidDynamic: enabled });
      persistConfig({ liquidDynamic: enabled });
      showToast(enabled ? "已开启液态动态背景" : "已暂停液态动态背景");
    });
  }
  els.toggleHoverExpand.addEventListener("change", (e) => {
    persistConfig({ hoverExpand: Boolean(e.target.checked) });
  });
  if (els.toggleFloatMotion) {
    els.toggleFloatMotion.addEventListener("change", (e) => {
      const enabled = Boolean(e.target.checked);
      applyFloatEnabled(enabled);
      persistConfig({ floatEnabled: enabled });
      showToast(enabled ? "已恢复反重力悬浮" : "已暂停反重力悬浮");
    });
  }
  els.toggleAutostart.addEventListener("change", async (e) => {
    const a = api();
    if (a && a.set_autostart) {
      state.autoStart = await a.set_autostart(Boolean(e.target.checked));
      e.target.checked = state.autoStart;
      showToast(state.autoStart ? "已开启开机自启" : "已关闭开机自启");
    }
  });
  els.resetPosBtn.addEventListener("click", async () => {
    const a = api();
    if (a && a.reset_position) {
      const rect = await a.reset_position();
      if (rect) state.winRect = rect;
      showToast("已重置到屏幕顶部居中");
    }
  });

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

  function syncVisibility() {
    const visible = state.windowVisible && !document.hidden;
    document.documentElement.classList.toggle("app-hidden", !visible);
    liquid.setVisible(visible);
    syncProgressTimer();
    if (visible) {
      state.activeLyricIdx = -1;
      updateLiveProgressAndLyrics();
    }
  }

  document.addEventListener("visibilitychange", syncVisibility);

  window.__onMediaState = (snap) => applyMediaState(snap);
  window.__onLyricsUpdate = (payload) => applyLyricsUpdate(payload);
  window.__onSystemTheme = (theme) => applyTheme(theme);
  window.__onTrayCommand = (cmd) => {
    if (cmd === "mode_pill") setMode("pill");
    else if (cmd === "mode_expanded") setMode("expanded");
    else if (cmd === "mode_bubble") setMode("bubble");
    else if (cmd === "open_settings") {
      setMode("expanded");
      state.settingsOpen = true;
      els.settingsPopover.classList.remove("hidden");
      els.settingsBtn.classList.add("active");
      syncWindowSizeAnchoredCenter();
    } else if (cmd === "reset_position") {
      els.resetPosBtn.click();
    }
  };

  // External bridge API aligned with reference FluidCloudAPI
  window.FluidCloudAPI = {
    setBgOpacity: (val) => {
      const v = Math.max(0, Math.min(1, Number(val) || 0));
      state.config.bgOpacity = v;
      if (els.sliderBgOpacity) els.sliderBgOpacity.value = Math.round(v * 100);
      if (els.valBgOpacity) els.valBgOpacity.textContent = `${Math.round(v * 100)}%`;
      syncBackgroundLayers();
      persistConfig({ bgOpacity: v });
    },
    setLiquidOpacity: (val) => {
      const v = Math.max(0, Math.min(1, Number(val) || 0));
      state.config.liquidOpacity = v;
      state.config.glassAlpha = v;
      if (els.sliderLiquidOpacity) els.sliderLiquidOpacity.value = Math.round(v * 100);
      if (els.valLiquidOpacity) els.valLiquidOpacity.textContent = `${Math.round(v * 100)}%`;
      document.documentElement.style.setProperty("--glass-bg-alpha", v.toFixed(3));
      syncBackgroundLayers();
      persistConfig({ liquidOpacity: v, glassAlpha: v });
    },
    setBackgroundImage: (src) => {
      state.customBgDataUrl = src ? String(src) : "";
      state.bgImgNatural = { w: 0, h: 0 };
      state.roiImgNatural = { w: 0, h: 0 };
      state.config.bgImageMode = src ? "custom" : "none";
      syncBgSettingsUI();
      syncBackgroundLayers();
    },
    setParams: (params = {}) => {
      if (!params || typeof params !== "object") return;
      if (typeof params.bgOpacity === "number") window.FluidCloudAPI.setBgOpacity(params.bgOpacity);
      if (typeof params.liquidOpacity === "number") window.FluidCloudAPI.setLiquidOpacity(params.liquidOpacity);
      liquid.setParams(params);
    },
    getState: () => ({
      mode: state.mode,
      bgImageMode: state.config.bgImageMode,
      bgOpacity: state.config.bgOpacity,
      liquidOpacity: state.config.liquidOpacity,
      bgRoiPill: { ...state.config.bgRoiPill },
      bgRoiCard: { ...state.config.bgRoiCard },
    }),
  };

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
      } catch (e) {}
    } else {
      applyConfigToUI();
    }
    setMode("pill", false);
    syncVisibility();
    // Safety sync in case any SMTC push is missed
    setInterval(async () => {
      const a = api();
      if (state.windowVisible && !document.hidden && a && a.get_media_state && Date.now() - state.lastPushAt > 2200) {
        try {
          const snap = await a.get_media_state(state.media.coverHash || "");
          if (snap) applyMediaState(snap);
        } catch (e) {}
      }
    }, 2000);
  }

  window.addEventListener("pywebviewready", bootstrap);
  if (api()) bootstrap();
  else updateLiveProgressAndLyrics();
})();
