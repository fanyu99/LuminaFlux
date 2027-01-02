"use strict";

const $ = (id) => document.getElementById(id);
const root = document.documentElement;
const windowShell = $("windowShell");
const lightSystem = matchMedia("(prefers-color-scheme: light)");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const clamp = (v, min, max) => Math.min(max, Math.max(min, v));

const api = () => (window.pywebview && window.pywebview.api ? window.pywebview.api : null);

/* ---------- Palettes (Normalized 0..1 RGB for WebGL2 + CSS) ---------- */
const PLASMA_DARK = {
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
const SYSTEM_DARK = {
  base: [0.03, 0.05, 0.10],
  primary: [0.15, 0.58, 0.96],
  secondary: [0.42, 0.78, 0.99],
  accent: [0.35, 0.42, 0.92],
};
const SYSTEM_LIGHT = {
  base: [0.97, 0.96, 1.00],
  primary: [0.55, 0.74, 0.98],
  secondary: [0.68, 0.88, 0.98],
  accent: [0.78, 0.72, 0.98],
};

const rgb01ToCss = (c) => `rgb(${Math.round(c[0] * 255)}, ${Math.round(c[1] * 255)}, ${Math.round(c[2] * 255)})`;
const rgb01ToTriplet = (c) => `${Math.round(c[0] * 255)}, ${Math.round(c[1] * 255)}, ${Math.round(c[2] * 255)}`;

function hslToRgb01(h, s, l) {
  const a = s * Math.min(l, 1 - l);
  const f = (n) => {
    const k = (n + h * 12) % 12;
    return l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1));
  };
  return [f(0), f(8), f(4)];
}

/* ---------- Optical Sliders (aligned with backend/config.py) ---------- */
const OPTICS_META = [
  ["bgOpacity", "底图不透明度", 0, 100, 1, 45, "%"],
  ["liquidOpacity", "玻璃不透明度", 0, 100, 1, 78, "%"],
  ["blur", "背景模糊", 1, 20, 0.5, 3.0, " px"],
  ["liquidSpeed", "流体流速", 0.05, 1.8, 0.05, 0.55, ""],
  ["refract", "折射深度", 0.1, 1.5, 0.05, 0.65, ""],
  ["dispersion", "色散强度", 0, 2, 0.05, 0.8, ""],
  ["gloss", "高光反射", 0.2, 2, 0.05, 1.15, ""],
  ["frost", "磨砂质感", 0, 0.8, 0.02, 0.28, ""],
];

const PREVIEW_FALLBACK_MEDIA = {
  title: "极光漫游",
  artist: "LuminaFlux · 液态声景",
  source: "未检测到媒体源",
  positionSec: 102,
  durationSec: 236,
  lyrics: [
    "晚风掠过透明的窗沿",
    "霓虹在云层边缘轻轻晕开",
    "流光在指尖折射出星海的轮廓",
    "时间慢成一帧温柔的涟漪",
    "把这一刻收进悬浮的梦里",
  ],
};

const DEFAULT_GAME_MODE_EXCLUDE = ["chrome.exe", "msedge.exe", "PotPlayerMini64.exe"];
const DEFAULT_NOTIFICATION_APPS = ["QQ", "WeChat", "DingTalk", "Feishu", "Telegram"];

const DEFAULT_CONFIG = {
  appearanceMode: "system",
  themeMode: "plasma",
  glassAlpha: 0.78,
  liquidOpacity: 0.78,
  bgOpacity: 0.45,
  bgImageMode: "none",
  bgImagePath: "",
  bgRoiPill: { cx: 0.5, cy: 0.5, zoom: 1.0 },
  bgRoiCard: { cx: 0.5, cy: 0.5, zoom: 1.0 },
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
  notifications: { enabled: true, whitelist: DEFAULT_NOTIFICATION_APPS },
  gameMode: {
    autoDetectFullscreen: true,
    clickThrough: true,
    includeProcesses: [],
    excludeProcesses: [...DEFAULT_GAME_MODE_EXCLUDE],
  },
  posX: null,
  posY: 10,
  preferredAppId: null,
  quotas: [],
};

const state = {
  config: {
    ...DEFAULT_CONFIG,
    bgRoiPill: { ...DEFAULT_CONFIG.bgRoiPill },
    bgRoiCard: { ...DEFAULT_CONFIG.bgRoiCard },
    gameMode: {
      ...DEFAULT_CONFIG.gameMode,
      includeProcesses: [],
      excludeProcesses: [...DEFAULT_GAME_MODE_EXCLUDE],
    },
  },
  gameModeStatus: {
    active: false,
    manual: false,
    reason: "",
    processName: "",
  },
  notificationSettings: null,
  notificationSaving: false,
  notificationChecking: false,
  notificationRefreshPending: false,
  notificationCheckFailed: false,
  quotaResults: [],
  quotaPresets: [],
  cliPresets: [],
  editingQuotaId: null,
  quotaNameTouched: false,
  quotaFallbackName: "",
  customBgDataUrl: "",
  customBgObjectUrl: "",
  autoStart: false,
  systemTheme: null,
  media: null,
  coverColors: null,
  extractedCoverKey: "",
  initialHydrated: false,
  activeTab: "appearance",
  previewMode: "card",
  previewLyricsOpen: true,
  roiTarget: "card",
  pendingConfig: {},
  saveTimer: null,
  saveInFlight: false,
  toastTimer: null,
  bootstrapStarted: false,
};

function normalizeRoi(roi) {
  if (!roi || typeof roi !== "object") return { cx: 0.5, cy: 0.5, zoom: 1.0 };
  return {
    cx: clamp(Number(roi.cx) || 0.5, 0, 1),
    cy: clamp(Number(roi.cy) || 0.5, 0, 1),
    zoom: clamp(Number(roi.zoom) || 1.0, 1, 4),
  };
}

function getEffectiveIsDark() {
  const m = state.config.appearanceMode || "system";
  if (m === "light") return false;
  if (m === "dark") return true;
  return state.systemTheme ? Boolean(state.systemTheme.isDark) : !lightSystem.matches;
}

function resolveSystemPalette(isDark) {
  if (!isDark) return SYSTEM_LIGHT;
  const sys = state.systemTheme;
  if (!sys) return SYSTEM_DARK;
  return {
    base: Array.isArray(sys.bg) ? sys.bg : SYSTEM_DARK.base,
    primary: Array.isArray(sys.c1) ? sys.c1 : SYSTEM_DARK.primary,
    secondary: Array.isArray(sys.c2) ? sys.c2 : SYSTEM_DARK.secondary,
    accent: Array.isArray(sys.c3) ? sys.c3 : SYSTEM_DARK.accent,
  };
}

function getActiveCoverSrc() {
  return (state.media && state.media.connected && state.media.cover) ? state.media.cover : "";
}

/* ---------- Toast & Config Persistence ---------- */
function announce(msg) {
  $("toast").textContent = msg;
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => { $("toast").textContent = ""; }, 2200);
}

function updateJsonPreview() {
  $("configJsonPreview").textContent = JSON.stringify(state.config, null, 2);
}

function persistConfig(partial, immediate = false) {
  Object.assign(state.config, partial);
  if (typeof partial.liquidOpacity === "number") {
    state.config.glassAlpha = partial.liquidOpacity;
  }
  updateJsonPreview();

  const a = api();
  if (!a || !a.update_config) return;

  Object.assign(state.pendingConfig, partial);
  const flush = async () => {
    state.saveTimer = null;
    if (state.saveInFlight) return;
    state.saveInFlight = true;
    try {
      while (Object.keys(state.pendingConfig).length > 0) {
        const batch = state.pendingConfig;
        state.pendingConfig = {};
        try {
          await a.update_config(batch);
        } catch {}
      }
    } finally {
      state.saveInFlight = false;
      if (Object.keys(state.pendingConfig).length > 0 && state.saveTimer === null) {
        state.saveTimer = setTimeout(flush, 0);
      }
    }
  };

  clearTimeout(state.saveTimer);
  if (immediate) flush();
  else state.saveTimer = setTimeout(flush, 180);
}

/* ---------- Fine-Grained Window Dragging on Titlebar ---------- */
(() => {
  const titlebar = $("titlebar");
  const DRAG_THRESHOLD = 4;
  let dragging = false;
  let dragActive = false;
  let pointerId = null;
  let startX = 0;
  let startY = 0;
  let beginPromise = null;
  let moveInFlight = false;
  let moveRaf = 0;

  const isNoDragTarget = (target) =>
    Boolean(target && target.closest('button, a, input, select, textarea, label, [data-no-drag], .titlebar-actions'));

  function flushDragMove() {
    moveRaf = 0;
    if (!dragging || !dragActive || moveInFlight) return;
    const a = api();
    if (!a || !a.drag_settings_move) return;
    moveInFlight = true;
    const run = async () => {
      try {
        if (beginPromise) await beginPromise;
        if (dragging && dragActive) await a.drag_settings_move();
      } catch {} finally {
        moveInFlight = false;
      }
    };
    run();
  }

  function finishDrag() {
    if (!dragging) return;
    dragging = false;
    dragActive = false;
    pointerId = null;
    if (moveRaf) {
      cancelAnimationFrame(moveRaf);
      moveRaf = 0;
    }
    document.body.classList.remove("is-dragging");
    const a = api();
    if (a && a.end_settings_drag) {
      a.end_settings_drag().catch(() => {});
    }
  }

  titlebar.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || isNoDragTarget(e.target)) return;
    const a = api();
    if (!a || !a.begin_settings_drag) return;
    dragging = true;
    dragActive = false;
    pointerId = e.pointerId;
    startX = e.clientX;
    startY = e.clientY;
    try { titlebar.setPointerCapture(e.pointerId); } catch {}
    beginPromise = a.begin_settings_drag().catch(() => false);
  });

  titlebar.addEventListener("pointermove", (e) => {
    if (!dragging || e.pointerId !== pointerId) return;
    if (!dragActive) {
      if (Math.hypot(e.clientX - startX, e.clientY - startY) < DRAG_THRESHOLD) return;
      dragActive = true;
      document.body.classList.add("is-dragging");
    }
    if (!moveRaf) moveRaf = requestAnimationFrame(flushDragMove);
  });

  titlebar.addEventListener("pointerup", (e) => {
    if (e.pointerId === pointerId) finishDrag();
  });
  titlebar.addEventListener("pointercancel", (e) => {
    if (e.pointerId === pointerId) finishDrag();
  });
  titlebar.addEventListener("lostpointercapture", finishDrag);
})();

/* ---------- Pointer Tracking for Preview 3D Tilt ---------- */

const previewStage = $("previewStage");
const stage3d = $("stage3d");
const miniIslandEl = $("miniIsland");
const miniGlCanvas = $("miniGlCanvas");
const miniLiquid = window.LiquidGL && miniGlCanvas && miniIslandEl
  ? new window.LiquidGL(miniGlCanvas, miniIslandEl, { startPaused: true })
  : null;
if (miniLiquid && miniLiquid.gl) {
  miniIslandEl.classList.add("has-gl");
}

previewStage.addEventListener("pointermove", (e) => {
  if (miniLiquid) miniLiquid.setPointer(e.clientX, e.clientY);
  if (!state.config.floatEnabled || reducedMotion.matches) return;
  const r = previewStage.getBoundingClientRect();
  const nx = ((e.clientX - r.left) / r.width) * 2 - 1;
  const ny = ((e.clientY - r.top) / r.height) * 2 - 1;
  const MAX_TILT = 5;
  stage3d.style.transform = `rotateX(${(-ny * MAX_TILT).toFixed(2)}deg) rotateY(${(nx * MAX_TILT).toFixed(2)}deg)`;
});
previewStage.addEventListener("pointerleave", () => {
  if (miniLiquid) miniLiquid.resetPointer();
  stage3d.style.transform = "rotateX(0deg) rotateY(0deg)";
});

document.addEventListener("visibilitychange", () => {
  root.classList.toggle("app-hidden", document.hidden);
  if (miniLiquid) miniLiquid.setVisible(!document.hidden);
});

/* ---------- Viscous Sliding Nav Pill & Collapsible Sidebar ---------- */
function moveNavPill() {
  const pill = $("navLiquidPill");
  const activeBtn = $("navList").querySelector(`.nav-btn[data-tab="${state.activeTab}"]`);
  if (!pill || !activeBtn) return;
  pill.style.width = activeBtn.offsetWidth + "px";
  pill.style.height = activeBtn.offsetHeight + "px";
  pill.style.transform = `translate3d(${activeBtn.offsetLeft}px, ${activeBtn.offsetTop}px, 0)`;
}

function switchTab(nextTab) {
  state.activeTab = nextTab;
  for (const btn of document.querySelectorAll(".nav-btn[data-tab]")) {
    btn.setAttribute("aria-selected", String(btn.dataset.tab === nextTab));
  }
  for (const sec of document.querySelectorAll(".tab-panel")) {
    sec.hidden = sec.id !== "panel-" + nextTab;
  }
  moveNavPill();
  if (nextTab === "appearance") drawRoi();
  if (nextTab === "notifications") refreshNotificationSettings();
  $("contentScroll").scrollTop = 0;
}

for (const btn of document.querySelectorAll(".nav-btn[data-tab]")) {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
}

let sidebarCollapsed = false;
try {
  sidebarCollapsed = localStorage.getItem("luminaflux.settings.sidebarCollapsed") === "1";
} catch {}

function applySidebarState(collapsed, silent = false) {
  sidebarCollapsed = collapsed;
  $("workspace").classList.toggle("sidebar-collapsed", collapsed);
  const btn = $("toggleSidebarBtn");
  btn.setAttribute("aria-expanded", String(!collapsed));
  const label = collapsed ? "显示侧边栏" : "隐藏侧边栏";
  btn.setAttribute("aria-label", label);
  btn.title = label;
  $("sidebarNav").setAttribute("aria-hidden", String(collapsed));
  try { localStorage.setItem("luminaflux.settings.sidebarCollapsed", collapsed ? "1" : "0"); } catch {}
  if (!collapsed) {
    requestAnimationFrame(moveNavPill);
    setTimeout(moveNavPill, 540);
  }
  if (state.activeTab === "appearance") {
    setTimeout(() => { drawRoi(); drawPreviewBg(); }, 540);
  }
  if (!silent) announce(collapsed ? "已隐藏侧边栏" : "已显示侧边栏");
}

$("toggleSidebarBtn").addEventListener("click", () => applySidebarState(!sidebarCollapsed));

$("quickThemeBtn").addEventListener("click", () => {
  const currentlyLight = root.dataset.theme === "light";
  const next = currentlyLight ? "dark" : "light";
  $("selAppearance").value = next;
  persistConfig({ appearanceMode: next }, true);
  applyAppearanceVisuals();
  announce(currentlyLight ? "已切换为深色流体" : "已切换为浅色空气");
});

function closeSettings() {
  const a = api();
  if (a && a.close_settings_window) {
    a.close_settings_window().catch(() => {});
  } else {
    announce("桌面模式下将关闭并销毁独立设置窗口，释放内存");
  }
}

$("closeWinBtn").addEventListener("click", closeSettings);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeSettings();
});

/* ---------- 48x48 Cover Color Extraction ---------- */
function toHsl(r, g, b) {
  const rgb = [r, g, b].map((v) => v / 255);
  const [red, green, blue] = rgb;
  const max = Math.max(...rgb);
  const min = Math.min(...rgb);
  const d = max - min;
  const l = (max + min) / 2;
  if (!d) return [0, 0, l];
  const h = max === red ? (green - blue) / d : max === green ? 2 + (blue - red) / d : 4 + (red - green) / d;
  return [((h / 6) + 1) % 1, d / (1 - Math.abs(2 * l - 1)), l];
}

function readVisualSnapshot() {
  try {
    const raw = localStorage.getItem("luminaflux.activeVisualState");
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeVisualSnapshot(palette, isDark) {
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
      coverColors: state.coverColors || null,
      updatedAt: Date.now(),
    };
    localStorage.setItem("luminaflux.activeVisualState", JSON.stringify(payload));
  } catch {}
}

function paletteFromPixels(pixels) {
  const bucketCount = 12;
  const buckets = Array.from({ length: bucketCount }, () => ({
    weight: 0, hSin: 0, hCos: 0, sSum: 0, lSum: 0,
  }));
  let avgR = 0, avgG = 0, avgB = 0, totalPx = 0;
  for (let i = 0; i < pixels.length; i += 4) {
    if (pixels[i + 3] < 128) continue;
    const r = pixels[i], g = pixels[i + 1], b = pixels[i + 2];
    avgR += r; avgG += g; avgB += b; totalPx++;
    const [h, s, l] = toHsl(r, g, b);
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
  if (!ranked.length) {
    const [h] = totalPx > 0 ? toHsl(avgR / totalPx, avgG / totalPx, avgB / totalPx) : [0.55];
    ranked.push({ h, s: 0.45, l: 0.55, weight: 1 });
  }
  const dist = (a, b) => Math.min(Math.abs(a - b), 1 - Math.abs(a - b));
  const c1 = ranked[0];
  const primaryH = c1.h;
  const primaryS = Math.min(0.98, Math.max(0.68, c1.s * 1.25));
  const primaryL = Math.min(0.66, Math.max(0.50, c1.l * 1.05));

  const c2 = ranked.find((c) => dist(c.h, primaryH) > 0.14);
  const secondaryH = c2 ? c2.h : (primaryH + 0.18) % 1;
  const secondaryS = c2 ? Math.min(0.96, Math.max(0.65, c2.s * 1.2)) : 0.85;
  const secondaryL = c2 ? Math.min(0.64, Math.max(0.46, c2.l)) : 0.54;

  const c3 = ranked.find((c) => dist(c.h, primaryH) > 0.12 && dist(c.h, secondaryH) > 0.12);
  const accentH = c3 ? c3.h : (secondaryH + 0.12) % 1;
  const accentS = c3 ? Math.min(0.95, Math.max(0.62, c3.s * 1.15)) : 0.80;
  const accentL = 0.62;

  return {
    dark: {
      base: hslToRgb01(primaryH, Math.min(0.65, primaryS * 0.7), 0.065),
      primary: hslToRgb01(primaryH, primaryS, primaryL),
      secondary: hslToRgb01(secondaryH, secondaryS, secondaryL),
      accent: hslToRgb01(accentH, accentS, accentL),
    },
    light: {
      base: hslToRgb01(primaryH, 0.65, 0.96),
      primary: hslToRgb01(primaryH, 0.66, 0.78),
      secondary: hslToRgb01(secondaryH, 0.62, 0.82),
      accent: hslToRgb01(accentH, 0.65, 0.86),
    },
  };
}

function formatTime(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

function renderMiniLyrics(lines, activeIdx = 2) {
  const box = $("miniLyricsContent");
  if (!box) return;
  box.replaceChildren();
  lines.forEach((text, i) => {
    const line = document.createElement("div");
    line.className = "mini-lyric-line" + (i === activeIdx ? " active" : "");
    line.textContent = text;
    box.append(line);
  });
}

function renderPreviewMediaMeta() {
  const src = getActiveCoverSrc();
  const isLive = Boolean(state.media && state.media.connected && state.media.title);

  for (const img of document.querySelectorAll("[data-preview-cover]")) {
    if (src) {
      if (img.getAttribute("src") !== src) img.src = src;
      img.hidden = false;
    } else {
      img.removeAttribute("src");
      img.hidden = true;
    }
  }
  for (const fb of document.querySelectorAll("[data-preview-cover-fallback]")) {
    fb.hidden = Boolean(src);
  }

  const title = isLive ? state.media.title : PREVIEW_FALLBACK_MEDIA.title;
  const sub = isLive
    ? ([state.media.artist, state.media.album].filter(Boolean).join(" · ") || state.media.appName || "LuminaFlux")
    : PREVIEW_FALLBACK_MEDIA.artist;
  const sourceName = isLive ? (state.media.appName || "系统媒体") : PREVIEW_FALLBACK_MEDIA.source;
  const posSec = isLive ? (Number(state.media.position) || 0) : PREVIEW_FALLBACK_MEDIA.positionSec;
  const durSec = isLive ? (Number(state.media.duration) || 0) : PREVIEW_FALLBACK_MEDIA.durationSec;
  const lyricLines = PREVIEW_FALLBACK_MEDIA.lyrics;
  const activeLine = lyricLines[2] || "";

  $("miniSongTitle").textContent = title;
  $("miniSongLine").textContent = sub;
  $("miniCardTitle").textContent = title;
  $("miniCardSub").textContent = sub;
  $("miniCardInlineLyric").textContent = activeLine;
  $("miniSourceName").textContent = sourceName;
  renderMiniLyrics(lyricLines, 2);

  if (durSec > 0) {
    const pct = clamp((posSec / durSec) * 100, 0, 100);
    $("miniProgressFill").style.width = pct.toFixed(1) + "%";
    $("miniTimeCurrent").textContent = formatTime(posSec);
    $("miniTimeDuration").textContent = formatTime(durSec);
  } else {
    $("miniProgressFill").style.width = "44%";
    $("miniTimeCurrent").textContent = "01:42";
    $("miniTimeDuration").textContent = "03:56";
  }
}

let coverExtractToken = 0;

async function extractCoverColors(src, coverKey) {
  if (!src) {
    coverExtractToken += 1;
    state.coverColors = null;
    state.extractedCoverKey = "";
    return;
  }
  if (coverKey === state.extractedCoverKey && state.coverColors) return;

  const snap = readVisualSnapshot();
  if (snap && snap.coverKey === coverKey && snap.coverColors && snap.coverColors.dark && snap.coverColors.light) {
    state.coverColors = snap.coverColors;
    state.extractedCoverKey = coverKey;
    return;
  }

  const token = ++coverExtractToken;
  const img = new Image();
  img.crossOrigin = "anonymous";
  img.src = src;
  let timer = null;
  try {
    await Promise.race([
      img.decode(),
      new Promise((_, reject) => { timer = setTimeout(() => reject(new Error("decode_timeout")), 400); }),
    ]);
    if (token !== coverExtractToken) return;
    const cv = document.createElement("canvas");
    cv.width = cv.height = 48;
    const ctx = cv.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, 48, 48);
    state.coverColors = paletteFromPixels(ctx.getImageData(0, 0, 48, 48).data);
    state.extractedCoverKey = coverKey;
  } catch {
    if (token !== coverExtractToken) return;
    state.coverColors = null;
    state.extractedCoverKey = "";
  } finally {
    if (timer !== null) clearTimeout(timer);
  }
}

async function syncCoverAndPreview({ immediatePalette = false, awaitCover = false } = {}) {
  renderPreviewMediaMeta();
  const src = getActiveCoverSrc();
  const coverKey = src ? ((state.media && state.media.coverHash) || src.slice(0, 96)) : "";
  if (!src) {
    coverExtractToken += 1;
    state.coverColors = null;
    state.extractedCoverKey = "";
    applyAppearanceVisuals({ immediatePalette });
    syncPreviewBackground();
    return;
  }
  if (state.config.themeMode === "adaptive" || awaitCover) {
    await extractCoverColors(src, coverKey);
    applyAppearanceVisuals({ immediatePalette });
    syncPreviewBackground();
    return;
  }
  applyAppearanceVisuals({ immediatePalette });
  syncPreviewBackground();
  extractCoverColors(src, coverKey).then(() => {
    if (state.config.themeMode === "adaptive") applyAppearanceVisuals();
  });
}

/* ---------- Appearance & Optics ---------- */
function isReducedMotionActive() {
  return Boolean(state.config.reducedMotion) || Boolean(reducedMotion.matches);
}

function normalizeGameModeConfig(gm) {
  const src = gm && typeof gm === "object" ? gm : {};
  return {
    autoDetectFullscreen: src.autoDetectFullscreen !== false,
    clickThrough: src.clickThrough !== false,
    includeProcesses: Array.isArray(src.includeProcesses) ? [...src.includeProcesses] : [],
    excludeProcesses: Array.isArray(src.excludeProcesses)
      ? [...src.excludeProcesses]
      : [...DEFAULT_GAME_MODE_EXCLUDE],
  };
}

function applyAppearanceVisuals({ immediatePalette = false } = {}) {
  const c = state.config;
  const isDark = getEffectiveIsDark();
  const rm = isReducedMotionActive();
  root.dataset.theme = isDark ? "dark" : "light";
  root.classList.toggle("reduced-motion", rm);

  const dot = $("paletteDot");
  dot.className = "palette-dot " + (c.themeMode === "adaptive" ? "dot-adaptive" : c.themeMode === "system" ? "dot-system" : "dot-plasma");

  const hasLiveCoverColors = Boolean(getActiveCoverSrc() && state.coverColors);
  const activePalette = c.themeMode === "adaptive"
    ? (hasLiveCoverColors ? state.coverColors[isDark ? "dark" : "light"] : resolveSystemPalette(isDark))
    : c.themeMode === "system"
      ? resolveSystemPalette(isDark)
      : (isDark ? PLASMA_DARK : PLASMA_LIGHT);

  root.style.setProperty("--base", rgb01ToCss(activePalette.base));
  root.style.setProperty("--primary", rgb01ToCss(activePalette.primary));
  root.style.setProperty("--secondary", rgb01ToCss(activePalette.secondary));
  root.style.setProperty("--accent", rgb01ToCss(activePalette.accent));
  root.style.setProperty("--theme-base-rgb", rgb01ToTriplet(activePalette.base));
  root.style.setProperty("--glass-tint-rgb", isDark ? rgb01ToTriplet(activePalette.base) : "255, 255, 255");
  root.style.setProperty("--accent-1-rgb", rgb01ToTriplet(activePalette.primary));
  root.style.setProperty("--accent-2-rgb", rgb01ToTriplet(activePalette.secondary));
  root.style.setProperty("--accent-3-rgb", rgb01ToTriplet(activePalette.accent));

  root.style.setProperty("--image-alpha", c.bgOpacity);
  root.style.setProperty("--liquid-alpha", c.liquidOpacity);
  // Keep settings shell visibly glassy even at low desktop acrylic blur values (e.g. 3px)
  root.style.setProperty("--blur", Math.max(12, c.blur) + "px");
  root.style.setProperty("--flow-duration", (6.6 / Math.max(0.05, c.liquidSpeed)).toFixed(2) + "s");
  root.style.setProperty("--field-size", (115 + c.refract * 69).toFixed(0) + "% 160%");
  root.style.setProperty("--dispersion", (c.dispersion * 2.5).toFixed(2) + "px");
  root.style.setProperty("--gloss-alpha", clamp(c.gloss * 0.24, 0, 0.56).toFixed(2));
  root.style.setProperty("--frost", c.frost);

  const dyn = Boolean(c.liquidDynamic) && !rm && c.liquidOpacity > 0;
  $("miniIsland").classList.toggle("is-dynamic", dyn && state.previewMode !== "bubble");
  $("miniIsland").classList.toggle("is-floating", Boolean(c.floatEnabled) && !rm);
  if (rm) stage3d.style.transform = "rotateX(0deg) rotateY(0deg)";

  if (state.initialHydrated || immediatePalette) {
    writeVisualSnapshot(activePalette, isDark);
  }

  if (miniLiquid) {
    const snapNow = Boolean(immediatePalette) || miniLiquid.paused;
    miniLiquid.setPalette(activePalette, snapNow);
    miniLiquid.setParams({
      liquidOpacity: c.liquidOpacity,
      glassAlpha: c.liquidOpacity,
      liquidSpeed: c.liquidSpeed,
      refract: c.refract,
      dispersion: c.dispersion,
      gloss: c.gloss,
      frost: c.frost,
      liquidDynamic: Boolean(c.liquidDynamic) && !rm,
      reducedMotion: rm,
      mode: state.previewMode,
    });
    if (snapNow) {
      miniLiquid.setPaused(false);
      miniLiquid.renderNow();
    }
  }
}

function buildOpticsControls() {
  const grid = $("opticsGrid");
  grid.replaceChildren();
  for (const [key, label, min, max, step, , unit] of OPTICS_META) {
    const row = document.createElement("label");
    row.className = "range-row";
    const nameSpan = document.createElement("span");
    nameSpan.className = "range-name";
    nameSpan.textContent = label;
    const out = document.createElement("output");
    const input = document.createElement("input");
    input.type = "range";
    input.id = "opt-" + key;
    Object.assign(input, { min, max, step });
    const val = (key === "bgOpacity" || key === "liquidOpacity")
      ? Math.round(state.config[key] * 100)
      : state.config[key];
    input.value = val;

    const fmt = (n) => (step < 1 ? Number(n).toFixed(key === "blur" ? 1 : 2) : Math.round(n)) + unit;
    out.textContent = fmt(val);

    input.addEventListener("input", () => {
      const n = Number(input.value);
      const partial = (key === "bgOpacity" || key === "liquidOpacity")
        ? { [key]: Number((n / 100).toFixed(3)) }
        : { [key]: n };
      if (key === "liquidOpacity") partial.glassAlpha = partial.liquidOpacity;
      Object.assign(state.config, partial);
      out.textContent = fmt(n);
      applyAppearanceVisuals();
      persistConfig(partial, false);
    });
    input.addEventListener("change", () => {
      const n = Number(input.value);
      const partial = (key === "bgOpacity" || key === "liquidOpacity")
        ? { [key]: Number((n / 100).toFixed(3)) }
        : { [key]: n };
      if (key === "liquidOpacity") partial.glassAlpha = partial.liquidOpacity;
      persistConfig(partial, true);
    });

    row.append(nameSpan, out, input);
    grid.append(row);
  }
}

$("miniLyricsToggleBtn").addEventListener("click", () => {
  state.previewLyricsOpen = !state.previewLyricsOpen;
  $("miniLyricsPanel").hidden = !state.previewLyricsOpen;
  const btn = $("miniLyricsToggleBtn");
  btn.classList.toggle("active", state.previewLyricsOpen);
  btn.setAttribute("aria-pressed", String(state.previewLyricsOpen));
  drawPreviewBg();
  if (miniLiquid) miniLiquid.invalidate(680);
});

for (const radio of document.querySelectorAll('input[name="previewMode"]')) {
  radio.addEventListener("change", () => {
    state.previewMode = radio.value;
    $("miniIsland").dataset.mode = state.previewMode;
    $("miniViewPill").hidden = state.previewMode !== "pill";
    $("miniViewCard").hidden = state.previewMode !== "card";
    $("miniViewOrb").hidden = state.previewMode !== "bubble";
    applyAppearanceVisuals();
    syncPreviewBackground();
    if (miniLiquid) miniLiquid.invalidate(680);
  });
}

$("selAppearance").addEventListener("change", () => {
  const val = $("selAppearance").value;
  persistConfig({ appearanceMode: val }, true);
  applyAppearanceVisuals();
});

$("selPalette").addEventListener("change", () => {
  const val = $("selPalette").value;
  persistConfig({ themeMode: val }, true);
  applyAppearanceVisuals();
});

$("chkDynamic").addEventListener("change", () => {
  const on = $("chkDynamic").checked;
  persistConfig({ liquidDynamic: on }, true);
  applyAppearanceVisuals();
  announce(on ? "已开启 WebGL2 动态液态背景" : "已暂停动态渲染，保留静态玻璃帧");
});

$("chkHoverExpand").addEventListener("change", () => {
  persistConfig({ hoverExpand: $("chkHoverExpand").checked }, true);
});

$("chkFloat").addEventListener("change", () => {
  const on = $("chkFloat").checked;
  if (!on) stage3d.style.transform = "rotateX(0deg) rotateY(0deg)";
  persistConfig({ floatEnabled: on }, true);
  applyAppearanceVisuals();
});

$("chkShakeToSkip").addEventListener("change", () => {
  persistConfig({ shakeToSkip: $("chkShakeToSkip").checked }, true);
});

$("resetOpticsBtn").addEventListener("click", () => {
  const optics = {
    bgOpacity: DEFAULT_CONFIG.bgOpacity,
    liquidOpacity: DEFAULT_CONFIG.liquidOpacity,
    glassAlpha: DEFAULT_CONFIG.glassAlpha,
    blur: DEFAULT_CONFIG.blur,
    liquidSpeed: DEFAULT_CONFIG.liquidSpeed,
    refract: DEFAULT_CONFIG.refract,
    dispersion: DEFAULT_CONFIG.dispersion,
    gloss: DEFAULT_CONFIG.gloss,
    frost: DEFAULT_CONFIG.frost,
  };
  Object.assign(state.config, optics);
  buildOpticsControls();
  applyAppearanceVisuals();
  persistConfig(optics, true);
  announce("已恢复默认光学参数");
});

/* ---------- Background & ROI Cropper ---------- */
function cropFor(roi, iw, ih, tw, th) {
  const zoom = clamp(roi.zoom, 1, 4);
  const scale = Math.max(tw / iw, th / ih) * zoom;
  const drawW = iw * scale;
  const drawH = ih * scale;
  const width = Math.min(1, tw / drawW);
  const height = Math.min(1, th / drawH);
  return {
    drawW, drawH, width, height, zoom,
    cx: clamp(roi.cx, width / 2, 1 - width / 2),
    cy: clamp(roi.cy, height / 2, 1 - height / 2),
  };
}

function setBox(el, left, top, width, height) {
  Object.assign(el.style, { left: left + "px", top: top + "px", width: width + "px", height: height + "px" });
}

function getRoiKey(target) {
  return target === "pill" ? "bgRoiPill" : "bgRoiCard";
}

function drawPreviewBg() {
  const img = $("miniBgImg");
  if ($("miniBgLayer").hidden || !img.naturalWidth || !img.naturalHeight) return;
  const island = $("miniIsland");
  const w = island.clientWidth;
  const h = island.clientHeight;
  if (!w || !h) return;
  const roi = state.config.bgImageMode === "custom"
    ? normalizeRoi(state.config[getRoiKey(state.previewMode === "card" ? "card" : "pill")])
    : { cx: 0.5, cy: 0.5, zoom: 1 };
  const c = cropFor(roi, img.naturalWidth, img.naturalHeight, w, h);
  setBox(img, w / 2 - c.cx * c.drawW, h / 2 - c.cy * c.drawH, c.drawW, c.drawH);
}

function syncPreviewBackground() {
  const mode = state.config.bgImageMode;
  const src = state.previewMode === "bubble"
    ? ""
    : mode === "cover"
      ? getActiveCoverSrc()
      : mode === "custom"
        ? state.customBgDataUrl
        : "";
  const layer = $("miniBgLayer");
  const img = $("miniBgImg");
  if (!src) {
    layer.hidden = true;
    img.removeAttribute("src");
  } else if (img.getAttribute("src") !== src) {
    layer.hidden = true;
    img.src = src;
  } else if (img.naturalWidth) {
    layer.hidden = false;
    drawPreviewBg();
  }
  $("customBgSection").hidden = mode !== "custom";
  $("clearBgBtn").hidden = !state.customBgDataUrl;
  $("roiEditor").hidden = mode !== "custom" || !state.customBgDataUrl;
  if (state.customBgDataUrl && $("roiPreviewImg").getAttribute("src") !== state.customBgDataUrl) {
    $("roiPreviewImg").src = state.customBgDataUrl;
  }
  drawRoi();
}

function drawRoi() {
  const box = $("roiPreview");
  const img = $("roiPreviewImg");
  const iw = img.naturalWidth;
  const ih = img.naturalHeight;
  if (!iw || !ih || !box.clientWidth || !box.clientHeight) return null;
  const scale = Math.min(box.clientWidth / iw, box.clientHeight / ih);
  const w = iw * scale;
  const h = ih * scale;
  const left = (box.clientWidth - w) / 2;
  const top = (box.clientHeight - h) / 2;
  const target = state.roiTarget === "pill" ? [362, 54] : [356, 218];
  const roi = normalizeRoi(state.config[getRoiKey(state.roiTarget)]);
  const c = cropFor(roi, iw, ih, ...target);
  setBox(img, left, top, w, h);
  setBox($("roiCropBox"), left + (c.cx - c.width / 2) * w, top + (c.cy - c.height / 2) * h, c.width * w, c.height * h);

  $("roiX").min = c.width / 2;
  $("roiX").max = 1 - c.width / 2;
  $("roiX").disabled = c.width >= 0.999;
  $("roiX").value = c.cx;
  $("roiXOut").textContent = c.cx.toFixed(2);

  $("roiY").min = c.height / 2;
  $("roiY").max = 1 - c.height / 2;
  $("roiY").disabled = c.height >= 0.999;
  $("roiY").value = c.cy;
  $("roiYOut").textContent = c.cy.toFixed(2);

  $("roiZoom").value = c.zoom;
  $("roiZoomOut").textContent = c.zoom.toFixed(2) + "×";
  return { w, h, cx: c.cx, cy: c.cy };
}

$("miniBgImg").addEventListener("load", () => { $("miniBgLayer").hidden = false; drawPreviewBg(); });
$("roiPreviewImg").addEventListener("load", drawRoi);

new ResizeObserver(() => {
  moveNavPill();
}).observe(windowShell);
new ResizeObserver(() => { drawPreviewBg(); drawRoi(); }).observe($("miniIsland"));
new ResizeObserver(drawRoi).observe($("roiPreview"));

for (const r of document.querySelectorAll('input[name="backgroundMode"]')) {
  r.addEventListener("change", () => {
    persistConfig({ bgImageMode: r.value }, true);
    syncPreviewBackground();
  });
}

for (const r of document.querySelectorAll('input[name="roiTarget"]')) {
  r.addEventListener("change", () => {
    state.roiTarget = r.value;
    drawRoi();
  });
}

for (const [id, key] of [["roiX", "cx"], ["roiY", "cy"], ["roiZoom", "zoom"]]) {
  $(id).addEventListener("input", () => {
    const rk = getRoiKey(state.roiTarget);
    const next = { ...normalizeRoi(state.config[rk]), [key]: Number($(id).value) };
    state.config[rk] = next;
    drawRoi();
    drawPreviewBg();
    persistConfig({ [rk]: next }, false);
  });
  $(id).addEventListener("change", () => {
    const rk = getRoiKey(state.roiTarget);
    persistConfig({ [rk]: normalizeRoi(state.config[rk]) }, true);
  });
}

$("resetRoiBtn").addEventListener("click", () => {
  const rk = getRoiKey(state.roiTarget);
  const reset = { cx: 0.5, cy: 0.5, zoom: 1.0 };
  state.config[rk] = reset;
  drawRoi();
  drawPreviewBg();
  persistConfig({ [rk]: reset }, true);
  announce("已重置当前裁剪区域");
});

let roiDrag = null;
$("roiPreview").addEventListener("pointerdown", (e) => {
  if (roiDrag || e.button !== 0) return;
  const g = drawRoi();
  if (!g) return;
  roiDrag = { ...g, x: e.clientX, y: e.clientY, id: e.pointerId };
  $("roiPreview").setPointerCapture(e.pointerId);
});
$("roiPreview").addEventListener("pointermove", (e) => {
  if (!roiDrag || roiDrag.id !== e.pointerId) return;
  const rk = getRoiKey(state.roiTarget);
  const next = {
    ...normalizeRoi(state.config[rk]),
    cx: clamp(roiDrag.cx + (e.clientX - roiDrag.x) / roiDrag.w, 0, 1),
    cy: clamp(roiDrag.cy + (e.clientY - roiDrag.y) / roiDrag.h, 0, 1),
  };
  state.config[rk] = next;
  drawRoi();
  drawPreviewBg();
});
$("roiPreview").addEventListener("lostpointercapture", () => {
  if (roiDrag) {
    roiDrag = null;
    const rk = getRoiKey(state.roiTarget);
    persistConfig({ [rk]: normalizeRoi(state.config[rk]) }, true);
  }
});

$("chooseBgBtn").addEventListener("click", async () => {
  const a = api();
  if (a && a.choose_bg_image) {
    try {
      const res = await a.choose_bg_image();
      if (res && res.ok) {
        if (res.config) state.config = { ...state.config, ...res.config };
        state.customBgDataUrl = res.dataUrl || "";
        $("bgStatusMsg").textContent = state.customBgDataUrl ? "已加载背景图片" : "";
        syncPreviewBackground();
        updateJsonPreview();
        announce("已更新自定义背景图片");
      } else if (res && res.error) {
        $("bgStatusMsg").textContent = "选择图片失败";
      }
    } catch {
      $("bgStatusMsg").textContent = "选择图片失败";
    }
    return;
  }
  $("bgFileInput").click();
});

$("bgFileInput").addEventListener("change", async (e) => {
  const file = e.currentTarget.files[0];
  e.currentTarget.value = "";
  if (!file) return;
  if (!/^image\/(png|jpeg|webp|gif|bmp)$/.test(file.type) || file.size > 12 * 1024 * 1024) {
    $("bgStatusMsg").textContent = "请选择不超过 12 MiB 的受支持图片格式";
    return;
  }
  const url = URL.createObjectURL(file);
  const testImg = new Image();
  testImg.src = url;
  try {
    await testImg.decode();
    if (state.customBgObjectUrl) URL.revokeObjectURL(state.customBgObjectUrl);
    state.customBgObjectUrl = url;
    state.customBgDataUrl = url;
    state.config.bgRoiPill = { cx: 0.5, cy: 0.5, zoom: 1.0 };
    state.config.bgRoiCard = { cx: 0.5, cy: 0.5, zoom: 1.0 };
    $("bgStatusMsg").textContent = "已加载背景图片";
    syncPreviewBackground();
    announce("已更新自定义背景图片");
  } catch {
    URL.revokeObjectURL(url);
    $("bgStatusMsg").textContent = "图片解码失败";
  }
});

$("clearBgBtn").addEventListener("click", async () => {
  const a = api();
  if (a && a.clear_bg_image) {
    try {
      const res = await a.clear_bg_image();
      if (res && res.ok && res.config) {
        state.config = { ...state.config, ...res.config };
      }
    } catch {}
  } else {
    state.config.bgImageMode = "none";
    state.config.bgImagePath = "";
  }
  if (state.customBgObjectUrl) {
    URL.revokeObjectURL(state.customBgObjectUrl);
    state.customBgObjectUrl = "";
  }
  state.customBgDataUrl = "";
  $("bgStatusMsg").textContent = "";
  for (const r of document.querySelectorAll('input[name="backgroundMode"]')) {
    r.checked = r.value === state.config.bgImageMode;
  }
  syncPreviewBackground();
  updateJsonPreview();
  announce("已清除背景图片");
});

/* ---------- Notifications ---------- */
function renderNotificationSettings() {
  const config = state.config.notifications || DEFAULT_CONFIG.notifications;
  const info = state.notificationSettings;
  const listener = config.enabled === false ? "disabled" : (info?.listenerState || "idle");
  const listening = listener === "listening";
  const statuses = {
    idle: ["正在启动", ""],
    disabled: ["未开启", ""],
    listening: ["运行中", ""],
    denied: ["缺少权限", "请允许通知访问后重新检查。"],
    unavailable: ["监听不可用", info?.listenerReason === "snapshot" ? "无法读取 Windows 通知，请重新检查。" : "无法订阅 Windows 通知，请重新检查。"],
  };
  const [title, hint] = state.notificationCheckFailed ? ["检查失败", "请重新检查通知监听状态。"] :
    (!api() ? ["未连接", "请在 LuminaFlux 桌面端管理通知。"] : (statuses[listener] || statuses.idle));
  const sourceHint =
    listening && (info?.listenerSource === "eventlog" || info?.listenerSource === "wpndb")
      ? "已通过 Windows 推送日志监听通知元数据。"
      : hint;
  $("notificationStatusBadge").textContent = title;
  $("notificationStatusBadge").classList.toggle("active", listening && !state.notificationCheckFailed);
  $("notificationStatusHint").textContent = state.gameModeStatus.active && listening ? "游戏模式下仅显示角标。" : sourceHint;
  $("notificationStatusHint").hidden = !$("notificationStatusHint").textContent;
  $("openNotificationAccessSettings").hidden = listener !== "denied";
  $("chkNotifications").checked = config.enabled !== false;

  const whitelist = Array.isArray(config.whitelist) ? config.whitelist : [];
  const diagnostics = new Map((info?.entries || []).map((entry) => [entry.value, entry]));
  const list = $("notificationAppList");
  list.replaceChildren();
  if (!whitelist.length) {
    const empty = document.createElement("span");
    empty.className = "proc-empty";
    empty.textContent = "暂无通知应用";
    list.append(empty);
  }
  for (const value of whitelist) {
    const entry = diagnostics.get(value);
    const name = entry?.label || value;
    const row = document.createElement("div");
    row.className = "form-row";
    const label = document.createElement("div");
    label.className = "form-label";
    const strong = document.createElement("strong");
    strong.textContent = name;
    strong.title = name;
    const note = document.createElement("span");
    note.className = "form-hint";
    if (entry?.windowsStatus === "disabled") {
      note.textContent = "Windows 通知已关闭";
    } else if (entry?.windowsStatus === "hidden") {
      note.textContent = "未在 Windows 通知中心显示";
    } else if (entry?.matchedAppId) {
      note.textContent = "已匹配系统通知";
    } else {
      note.textContent = "等待系统通知";
    }
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "btn sm";
    remove.textContent = "移除";
    remove.setAttribute("aria-label", `移除 ${value}`);
    remove.disabled = state.notificationSaving;
    remove.addEventListener("click", () => saveNotificationSettings({ whitelist: whitelist.filter((item) => item !== value) }, `已移除通知应用：${name}`));
    label.append(strong, note);
    row.append(label, remove);
    list.append(row);
  }

  const select = $("notificationAppPreset");
  const selected = select.value;
  const active = new Set(whitelist.map((value) => value.toLowerCase()));
  const apps = info?.apps || DEFAULT_NOTIFICATION_APPS.map((appId) => ({ appId, appName: appId }));
  const available = apps.filter((app) => !active.has(app.appId.toLowerCase()));
  select.replaceChildren(...available.map(({ appId, appName }) => new Option(appName === appId ? appName : `${appName} · ${appId}`, appId)));
  if (available.some((app) => app.appId === selected)) select.value = selected;
  if (!available.length) select.append(new Option("暂无可添加的应用", ""));
  select.title = select.selectedOptions[0]?.textContent || "";
  for (const id of ["chkNotifications", "notificationAppInput", "addNotificationApp"]) {
    $(id).disabled = state.notificationSaving || !api();
  }
  select.disabled = $("addNotificationPreset").disabled = state.notificationSaving || !available.length || !api();
}

async function refreshNotificationSettings(retry = false) {
  const a = api();
  if (!a?.get_notification_settings) return;
  if (state.notificationChecking) {
    state.notificationRefreshPending = true;
    return;
  }
  state.notificationChecking = true;
  if (retry) $("refreshNotificationStatus").disabled = true;
  try {
    const result = await a.get_notification_settings(retry);
    if (state.notificationCheckFailed || JSON.stringify(result) !== JSON.stringify(state.notificationSettings)) {
      state.notificationSettings = result;
      state.notificationCheckFailed = false;
      renderNotificationSettings();
    }
  } catch {
    state.notificationCheckFailed = true;
    renderNotificationSettings();
  } finally {
    state.notificationChecking = false;
    $("refreshNotificationStatus").disabled = false;
    if (state.notificationRefreshPending) {
      state.notificationRefreshPending = false;
      refreshNotificationSettings();
    }
  }
}

async function saveNotificationSettings(partial, message) {
  const a = api();
  if (!a?.update_config || state.notificationSaving) return false;
  state.notificationSaving = true;
  renderNotificationSettings();
  try {
    const saved = await a.update_config({ notifications: partial });
    if (!saved?.notifications) throw new Error("Missing notification settings");
    state.config.notifications = saved.notifications;
    updateJsonPreview();
    announce(message);
    return true;
  } catch {
    announce("保存通知设置失败，请重试");
    return false;
  } finally {
    state.notificationSaving = false;
    renderNotificationSettings();
    refreshNotificationSettings();
  }
}

async function addNotificationApp(value) {
  const appId = value.trim();
  if (!appId) return false;
  const list = state.config.notifications.whitelist;
  if (list.some((item) => item.toLowerCase() === appId.toLowerCase())) {
    announce("该应用已在白名单中");
    return false;
  }
  return saveNotificationSettings({ whitelist: [...list, appId] }, `已添加通知应用：${appId}`);
}

$("chkNotifications").addEventListener("change", (event) => {
  const enabled = event.target.checked;
  saveNotificationSettings({ enabled }, enabled ? "已开启通知胶囊" : "已关闭通知胶囊");
});
$("notificationAppPreset").addEventListener("change", (event) => {
  event.target.title = event.target.selectedOptions[0]?.textContent || "";
});
$("addNotificationPreset").addEventListener("click", () => addNotificationApp($("notificationAppPreset").value));
async function addCustomNotificationApp() {
  const input = $("notificationAppInput");
  if (await addNotificationApp(input.value)) input.value = "";
}
$("addNotificationApp").addEventListener("click", addCustomNotificationApp);
$("notificationAppInput").addEventListener("keydown", (event) => {
  if (event.key === "Enter") { event.preventDefault(); addCustomNotificationApp(); }
});
$("refreshNotificationStatus").addEventListener("click", () => refreshNotificationSettings(true));
for (const [button, page] of [["openNotificationWindowsSettings", "notifications"], ["openNotificationAccessSettings", "access"]]) {
  $(button).addEventListener("click", async () => {
    try {
      if (await api()?.open_notification_settings?.(page)) return;
    } catch {}
    announce("无法打开 Windows 设置");
  });
}
window.__onNotificationSettingsChanged = () => {
  if (state.activeTab === "notifications") refreshNotificationSettings();
};

/* ---------- TAB 2: Game Mode ---------- */
function renderGameModeStatus() {
  const badge = $("gameModeStatusBadge");
  const s = state.gameModeStatus || {};
  const active = Boolean(s.active);
  if (badge) {
    badge.classList.toggle("active", active);
    if (!active) {
      badge.textContent = "未开启";
    } else if (s.reason === "manual") {
      badge.textContent = "运行中 · 手动";
    } else if (s.reason === "include_process") {
      badge.textContent = `运行中 · ${s.processName || "指定进程"}`;
    } else {
      badge.textContent = `运行中 · 全屏检测${s.processName ? " (" + s.processName + ")" : ""}`;
    }
  }
  const chk = $("chkGameModeManual");
  if (chk) chk.checked = active;
}

function renderProcessList(listId, fieldKey) {
  const wrap = $(listId);
  if (!wrap) return;
  const gm = normalizeGameModeConfig(state.config.gameMode);
  const items = gm[fieldKey] || [];
  wrap.replaceChildren();
  if (!items.length) {
    const empty = document.createElement("span");
    empty.className = "proc-empty";
    empty.textContent = "暂无进程";
    wrap.append(empty);
    return;
  }
  items.forEach((proc) => {
    const chip = document.createElement("span");
    chip.className = "proc-chip";
    const text = document.createElement("span");
    text.textContent = proc;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.setAttribute("aria-label", `移除 ${proc}`);
    btn.textContent = "×";
    btn.addEventListener("click", () => {
      const curGm = normalizeGameModeConfig(state.config.gameMode);
      curGm[fieldKey] = curGm[fieldKey].filter((p) => p.toLowerCase() !== proc.toLowerCase());
      state.config.gameMode = curGm;
      renderProcessList(listId, fieldKey);
      persistConfig({ gameMode: curGm }, true);
    });
    chip.append(text, btn);
    wrap.append(chip);
  });
}

function addProcessEntry(inputId, listId, fieldKey) {
  const input = $(inputId);
  if (!input) return;
  const raw = input.value.trim();
  if (!raw) return;
  const curGm = normalizeGameModeConfig(state.config.gameMode);
  if (!curGm[fieldKey].some((p) => p.toLowerCase() === raw.toLowerCase())) {
    curGm[fieldKey].push(raw);
    state.config.gameMode = curGm;
    renderProcessList(listId, fieldKey);
    persistConfig({ gameMode: curGm }, true);
    announce(`已添加进程：${raw}`);
  }
  input.value = "";
}

$("chkGameModeManual").addEventListener("change", async () => {
  const on = $("chkGameModeManual").checked;
  const prevStatus = { ...state.gameModeStatus };
  const a = api();
  if (a && a.set_game_mode) {
    try {
      const res = await a.set_game_mode(on);
      if (res) state.gameModeStatus = res;
    } catch {
      state.gameModeStatus = prevStatus;
      renderGameModeStatus();
      announce("切换游戏模式失败，请重试");
      return;
    }
  } else {
    state.gameModeStatus = { active: on, manual: on, reason: on ? "manual" : "", processName: "" };
  }
  renderGameModeStatus();
  announce(on ? "已手动开启游戏模式" : "已退出游戏模式");
});

$("chkGameAutoDetect").addEventListener("change", () => {
  const gm = normalizeGameModeConfig(state.config.gameMode);
  gm.autoDetectFullscreen = $("chkGameAutoDetect").checked;
  state.config.gameMode = gm;
  persistConfig({ gameMode: gm }, true);
});

$("chkGameClickThrough").addEventListener("change", () => {
  const gm = normalizeGameModeConfig(state.config.gameMode);
  gm.clickThrough = $("chkGameClickThrough").checked;
  state.config.gameMode = gm;
  persistConfig({ gameMode: gm }, true);
});

$("addIncludeProcBtn").addEventListener("click", () => addProcessEntry("inputIncludeProc", "includeProcList", "includeProcesses"));
$("inputIncludeProc").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); addProcessEntry("inputIncludeProc", "includeProcList", "includeProcesses"); }
});
$("addExcludeProcBtn").addEventListener("click", () => addProcessEntry("inputExcludeProc", "excludeProcList", "excludeProcesses"));
$("inputExcludeProc").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); addProcessEntry("inputExcludeProc", "excludeProcList", "excludeProcesses"); }
});
$("resetExcludeProcBtn").addEventListener("click", () => {
  const gm = normalizeGameModeConfig(state.config.gameMode);
  gm.excludeProcesses = [...DEFAULT_GAME_MODE_EXCLUDE];
  state.config.gameMode = gm;
  renderProcessList("excludeProcList", "excludeProcesses");
  persistConfig({ gameMode: gm }, true);
  announce("已恢复默认排除进程名单");
});

/* ---------- TAB 3: General ---------- */
$("chkReducedMotion").addEventListener("change", () => {
  const on = $("chkReducedMotion").checked;
  persistConfig({ reducedMotion: on }, true);
  applyAppearanceVisuals();
  announce(on ? "已开启减少动画 / 动态效果" : "已恢复动态效果");
});

/* ---------- TAB 2: Agent Quotas ---------- */
const QUOTA_SOURCE_LABELS = {
  remote_template: "内置模板",
  remote_script: "JS 脚本",
  local_cli: "CLI 命令",
};

function makeQuotaId() {
  return "provider_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 6);
}

function getQuotaResultMap() {
  const map = new Map();
  for (const r of state.quotaResults || []) {
    if (r && r.id) map.set(String(r.id), r);
  }
  return map;
}

async function runButtonAction(btn, busyLabel, fn) {
  if (btn) {
    btn.classList.remove("is-action-ok", "is-action-err");
    btn.classList.add("is-busy");
  }
  let ok = true;
  try {
    const res = await fn();
    if (res === false) ok = false;
    return res;
  } catch (err) {
    ok = false;
    throw err;
  } finally {
    if (btn) {
      btn.classList.remove("is-busy");
      const cls = ok ? "is-action-ok" : "is-action-err";
      btn.classList.add(cls);
      setTimeout(() => btn.classList.remove(cls), 700);
    }
  }
}

function flashQuotaRow(id) {
  if (!id) return;
  requestAnimationFrame(() => {
    const el = document.querySelector(`.quota-item[data-quota-id="${CSS.escape(String(id))}"]`);
    if (el) {
      el.classList.remove("is-flash-updated");
      void el.offsetWidth;
      el.classList.add("is-flash-updated");
    }
  });
}

function formatQuotaBrief(res) {
  if (!res) return "尚未查询";
  if (res.isValid === false) return "失败: " + (res.invalidMessage || "未知错误");
  const pct = typeof res.percent === "number" ? `${Math.round(res.percent)}%` : "";
  const rem = typeof res.remaining === "number" ? `${res.remaining} ${res.unit || ""}`.trim() : "";
  const parts = [pct, rem, res.extra || ""].filter(Boolean);
  return parts.join(" · ") || "正常";
}

function renderQuotaProviderList() {
  const listEl = $("quotaProviderList");
  const emptyEl = $("quotaListEmpty");
  if (!listEl || !emptyEl) return;
  const items = Array.isArray(state.config.quotas) ? state.config.quotas : [];
  listEl.innerHTML = "";
  emptyEl.hidden = items.length > 0;
  const resMap = getQuotaResultMap();

  for (const p of items) {
    if (!p || !p.id) continue;
    const res = resMap.get(String(p.id));
    const row = document.createElement("div");
    row.className = "quota-item";
    row.dataset.quotaId = String(p.id);

    const main = document.createElement("div");
    main.className = "quota-item-main";
    const title = document.createElement("div");
    title.className = "quota-item-title";
    const nameSpan = document.createElement("span");
    nameSpan.textContent = p.name || p.id;
    const typeBadge = document.createElement("span");
    typeBadge.className = "quota-badge";
    typeBadge.textContent = QUOTA_SOURCE_LABELS[p.sourceType] || p.sourceType || "远端";
    const statusBadge = document.createElement("span");
    statusBadge.className = "quota-badge" + (res ? (res.isValid ? " ok" : " err") : "");
    statusBadge.textContent = !p.enabled ? "已禁用" : (res ? (res.isValid ? "正常" : "异常") : "待刷新");
    title.append(nameSpan, typeBadge, statusBadge);

    const meta = document.createElement("div");
    meta.className = "quota-item-meta";
    const intervalText = (Number(p.intervalMinutes) || 0) > 0 ? `每 ${p.intervalMinutes} 分钟` : "仅手动";
    meta.textContent = `${intervalText} · ${formatQuotaBrief(res)}`;
    main.append(title, meta);

    const actions = document.createElement("div");
    actions.className = "quota-item-actions";
    const toggleBtn = document.createElement("button");
    toggleBtn.type = "button";
    toggleBtn.className = "chip sm";
    toggleBtn.textContent = p.enabled ? "禁用" : "启用";
    toggleBtn.addEventListener("click", () => handleToggleQuota(p.id, !p.enabled, toggleBtn));

    const testBtn = document.createElement("button");
    testBtn.type = "button";
    testBtn.className = "chip sm";
    testBtn.textContent = "刷新";
    testBtn.addEventListener("click", async () => {
      const a = api();
      if (!a || !a.refresh_quotas) return announce("请在桌面客户端中刷新");
      try {
        await runButtonAction(testBtn, `正在刷新 ${p.name || p.id}…`, async () => {
          await a.refresh_quotas(p.id);
        });
        flashQuotaRow(p.id);
        announce(`已刷新 ${p.name || p.id}`);
      } catch {
        announce("刷新失败");
      }
    });

    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "btn sm";
    editBtn.textContent = "编辑";
    editBtn.addEventListener("click", () => openQuotaEditor(p));

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn sm danger";
    delBtn.textContent = "删除";
    delBtn.addEventListener("click", () => handleDeleteQuota(p.id, delBtn));

    actions.append(toggleBtn, testBtn, editBtn, delBtn);
    row.append(main, actions);
    listEl.append(row);
  }
}

const FALLBACK_CLI_PRESETS = {
  claude: "npx -y ccusage@latest blocks --active --json",
  codex: "npx -y @ccusage/codex@latest daily --json",
  antigravity: "agy usage --json",
};

const FALLBACK_TEMPLATE_NAMES = {
  deepseek: "DeepSeek",
  new_api: "New API",
  sub2api: "Sub2API",
  openrouter: "OpenRouter",
  siliconflow: "硅基流动",
};

const FALLBACK_CLI_NAMES = {
  claude: "Claude Code",
  codex: "Codex",
  antigravity: "Antigravity",
};

const FALLBACK_QUOTA_PREFIXES = [
  "星云额度",
  "流光节点",
  "灵动配额",
  "极光服务",
  "云端算力",
  "幻影额度",
];

function generateFallbackQuotaName() {
  const prefix = FALLBACK_QUOTA_PREFIXES[Math.floor(Math.random() * FALLBACK_QUOTA_PREFIXES.length)];
  const num = 100 + Math.floor(Math.random() * 900);
  return `${prefix} #${num}`;
}

function getDefaultProviderName(sourceType, templateId, cliPresetId) {
  if (sourceType === "remote_template") {
    const preset = (state.quotaPresets || []).find((p) => p.id === templateId);
    return (preset && preset.name) || FALLBACK_TEMPLATE_NAMES[templateId] || "";
  }
  if (sourceType === "local_cli") {
    const preset = (state.cliPresets || []).find((p) => p.id === cliPresetId);
    return (preset && preset.name) || FALLBACK_CLI_NAMES[cliPresetId] || "";
  }
  return "";
}

function resolveQuotaDefaultName(sourceType, templateId, cliPresetId) {
  const named = getDefaultProviderName(sourceType, templateId, cliPresetId);
  if (named) return named;
  if (!state.quotaFallbackName) {
    state.quotaFallbackName = generateFallbackQuotaName();
  }
  return state.quotaFallbackName;
}

function syncAutoQuotaName() {
  if (state.quotaNameTouched) return;
  const st = $("qSourceType").value;
  const tpl = $("qTemplate").value;
  const cli = $("qCliPreset").value;
  $("qName").value = resolveQuotaDefaultName(st, tpl, cli);
}

function cliPresetCommand(id) {
  const p = (state.cliPresets || []).find((x) => x.id === id);
  return (p && p.command) || FALLBACK_CLI_PRESETS[id] || "";
}

async function handleImportCcSwitch() {
  const a = api();
  const btn = $("quotaImportCcsBtn");
  if (!a || !a.import_ccswitch_quotas) return announce("请在桌面客户端中导入");
  try {
    await runButtonAction(btn, "", async () => {
      const res = await a.import_ccswitch_quotas();
      if (!res || !res.ok) {
        announce((res && res.error) || "从 CC Switch 导入失败");
        return false;
      }
      announce(res.imported > 0 ? `已从 CC Switch 导入 ${res.imported} 个额度源` : "CC Switch 中没有可导入的用量查询配置");
      return true;
    });
  } catch {
    announce("从 CC Switch 导入失败");
  }
}

function syncQuotaEditorFields() {
  const st = $("qSourceType").value;
  $("qGroupTemplate").hidden = st !== "remote_template";
  $("qGroupBaseUrl").hidden = st !== "remote_template" && st !== "remote_script";
  $("qGroupCreds").hidden = st !== "remote_template" && st !== "remote_script";
  $("qGroupCommand").hidden = st !== "local_cli";
  $("qGroupScript").hidden = st !== "remote_script";
}

async function openQuotaEditor(provider) {
  const card = $("quotaEditorCard");
  if (!card) return;
  const editing = provider && provider.id ? provider : null;
  state.editingQuotaId = editing ? String(editing.id) : null;
  state.quotaFallbackName = generateFallbackQuotaName();
  $("quotaEditorTitle").textContent = editing ? `编辑额度源 · ${editing.name || editing.id}` : "新增额度源";
  $("qSourceType").value = editing ? (editing.sourceType || "remote_template") : "remote_template";
  $("qEnabled").checked = editing ? editing.enabled !== false : true;
  $("qInterval").value = editing ? String(editing.intervalMinutes ?? 10) : "10";
  $("qLowThreshold").value = editing ? String(editing.lowThresholdPercent ?? 10) : "10";
  $("qTemplate").value = editing ? (editing.template || "deepseek") : "deepseek";
  $("qBaseUrl").value = editing ? (editing.baseUrl || "") : "https://api.deepseek.com";
  $("qCliPreset").value = editing ? (editing.cliPreset || "") : "claude";
  $("qCommand").value = editing
    ? (Array.isArray(editing.command) ? editing.command.join(" ") : (editing.command || ""))
    : (editing ? "" : cliPresetCommand("claude"));
  $("qScript").value = editing ? (editing.script || "") : "";
  if (editing) {
    const existingName = (editing.name || "").trim();
    $("qName").value = existingName;
    state.quotaNameTouched = Boolean(existingName);
  } else {
    state.quotaNameTouched = false;
    $("qName").value = resolveQuotaDefaultName("remote_template", "deepseek", "claude");
  }
  $("qName").placeholder = state.quotaFallbackName;
  $("qApiKey").value = "";
  $("qAccessToken").value = "";
  $("qUserId").value = "";
  $("qTestResultBox").hidden = true;

  const hint = $("qCredHint");
  if (hint) {
    if (editing && editing.credentialKey && api() && api().has_quota_credential) {
      try {
        const has = await api().has_quota_credential(editing.credentialKey);
        hint.textContent = has
          ? "已保存凭据；留空将保留原凭据，填写则覆盖"
          : "尚未保存凭据，请在下方录入";
      } catch {
        hint.textContent = "保存时写入 Windows 凭据管理器，留空则保留已有凭据";
      }
    } else {
      hint.textContent = "保存时写入 Windows 凭据管理器，不明文写入 config.json";
    }
  }
  syncQuotaEditorFields();
  card.hidden = false;
  card.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function collectQuotaDraft(includeInlineSecrets) {
  const id = state.editingQuotaId || makeQuotaId();
  const sourceType = $("qSourceType").value;
  const credentialKey = `luminaflux.quota.${id}`;
  const extraConfig = {};
  const draft = {
    id,
    name: ($("qName").value || "").trim() || resolveQuotaDefaultName(sourceType, $("qTemplate").value, $("qCliPreset").value),
    enabled: Boolean($("qEnabled").checked),
    sourceType,
    template: sourceType === "remote_template" ? $("qTemplate").value : "",
    baseUrl: (sourceType === "remote_template" || sourceType === "remote_script") ? ($("qBaseUrl").value || "").trim() : "",
    credentialKey: (sourceType === "remote_template" || sourceType === "remote_script") ? credentialKey : "",
    intervalMinutes: clamp(parseInt($("qInterval").value, 10) || 0, 0, 1440),
    lowThresholdPercent: clamp(parseFloat($("qLowThreshold").value) || 0, 0, 100),
    cliPreset: sourceType === "local_cli" ? $("qCliPreset").value : "",
    command: sourceType === "local_cli" ? ($("qCommand").value || "").trim() : "",
    script: sourceType === "remote_script" ? ($("qScript").value || "") : "",
    extraConfig,
  };
  const secrets = {};
  const apiKey = ($("qApiKey").value || "").trim();
  const accessToken = ($("qAccessToken").value || "").trim();
  const userId = ($("qUserId").value || "").trim();
  if (apiKey) secrets.apiKey = apiKey;
  if (accessToken) secrets.accessToken = accessToken;
  if (userId) secrets.userId = userId;
  if (includeInlineSecrets && Object.keys(secrets).length > 0) {
    draft.credentials = secrets;
  }
  return { draft, secrets };
}

async function handleTestQuota() {
  const a = api();
  const box = $("qTestResultBox");
  const statusEl = $("qTestStatus");
  const outEl = $("qTestOutput");
  const btn = $("qTestBtn");
  if (!a || !a.test_quota_provider) {
    announce("请在桌面客户端中测试脚本");
    return;
  }
  const { draft } = collectQuotaDraft(true);
  box.hidden = false;
  statusEl.className = "quota-test-status";
  statusEl.textContent = "正在执行测试…";
  outEl.textContent = "";
  try {
    await runButtonAction(btn, `正在测试 ${draft.name}…`, async () => {
      const res = await a.test_quota_provider(draft);
      const ok = Boolean(res && res.ok);
      statusEl.className = "quota-test-status " + (ok ? "ok" : "err");
      statusEl.textContent = ok
        ? `测试成功 (${res.durationMs ?? 0} ms)`
        : `测试失败 (${res?.durationMs ?? 0} ms): ${res?.error || "未知错误"}`;
      outEl.textContent = JSON.stringify(
        { result: res?.result, rawResponse: res?.rawResponse },
        null,
        2
      );
      return ok;
    });
  } catch (err) {
    statusEl.className = "quota-test-status err";
    statusEl.textContent = "测试调用异常";
    outEl.textContent = String(err || "");
  }
}

async function handleSaveQuota() {
  const a = api();
  const btn = $("qSaveBtn");
  const { draft, secrets } = collectQuotaDraft(false);
  await runButtonAction(btn, `正在保存 ${draft.name}…`, async () => {
    const current = Array.isArray(state.config.quotas) ? [...state.config.quotas] : [];
    const idx = current.findIndex((p) => p && String(p.id) === String(draft.id));
    if (idx >= 0) current[idx] = draft;
    else current.push(draft);
    state.config.quotas = current;
    if (a && a.update_config) {
      await a.update_config({ quotas: current });
    } else {
      queueSave({ quotas: current }, true);
    }
    if (draft.credentialKey && Object.keys(secrets).length > 0 && a && a.set_quota_credential) {
      await a.set_quota_credential(draft.credentialKey, secrets);
    }
    $("quotaEditorCard").hidden = true;
    state.editingQuotaId = null;
    renderQuotaProviderList();
    flashQuotaRow(draft.id);
    updateJsonPreview();
    announce(`已保存额度源 ${draft.name}，正在自动同步`);
    return true;
  });
}

async function handleToggleQuota(id, enabled, btn) {
  const a = api();
  const current = Array.isArray(state.config.quotas) ? [...state.config.quotas] : [];
  const target = current.find((p) => p && String(p.id) === String(id));
  if (!target) return;
  await runButtonAction(btn, `${enabled ? "正在启用" : "正在禁用"} ${target.name || id}…`, async () => {
    target.enabled = Boolean(enabled);
    state.config.quotas = current;
    if (a && a.update_config) {
      await a.update_config({ quotas: current });
    } else {
      queueSave({ quotas: current }, true);
    }
    renderQuotaProviderList();
    flashQuotaRow(id);
    updateJsonPreview();
    announce(enabled ? `已启用 ${target.name || id}` : `已禁用 ${target.name || id}`);
    return true;
  });
}

async function handleDeleteQuota(id, btn) {
  const a = api();
  const current = Array.isArray(state.config.quotas) ? [...state.config.quotas] : [];
  const target = current.find((p) => p && String(p.id) === String(id));
  const next = current.filter((p) => p && String(p.id) !== String(id));
  await runButtonAction(btn, `正在删除 ${target?.name || id}…`, async () => {
    state.config.quotas = next;
    state.quotaResults = (state.quotaResults || []).filter((r) => r && String(r.id) !== String(id));
    if (a && a.update_config) {
      await a.update_config({ quotas: next });
    } else {
      queueSave({ quotas: next }, true);
    }
    if (target && target.credentialKey && a && a.delete_quota_credential) {
      try { await a.delete_quota_credential(target.credentialKey); } catch {}
    }
    if (state.editingQuotaId === String(id)) {
      $("quotaEditorCard").hidden = true;
      state.editingQuotaId = null;
    }
    renderQuotaProviderList();
    updateJsonPreview();
    announce(`已删除额度源 ${target?.name || id}`);
    return true;
  });
}

async function handleRefreshAllQuotas() {
  const a = api();
  const btn = $("quotaRefreshAllBtn");
  if (!a || !a.refresh_quotas) return announce("请在桌面客户端中刷新");
  try {
    await runButtonAction(btn, "正在刷新全部额度源…", async () => {
      const list = await a.refresh_quotas();
      if (Array.isArray(list)) state.quotaResults = list;
      renderQuotaProviderList();
      return true;
    });
    announce("已刷新全部额度源");
  } catch {
    announce("刷新额度失败");
  }
}

if ($("qName")) {
  $("qName").addEventListener("input", () => {
    state.quotaNameTouched = $("qName").value.trim().length > 0;
  });
}
if ($("quotaImportCcsBtn")) $("quotaImportCcsBtn").addEventListener("click", handleImportCcSwitch);
if ($("qCliPreset")) {
  $("qCliPreset").addEventListener("change", () => {
    const id = $("qCliPreset").value;
    if (id) $("qCommand").value = cliPresetCommand(id);
    syncAutoQuotaName();
  });
}
if ($("quotaAddBtn")) $("quotaAddBtn").addEventListener("click", () => openQuotaEditor(null));
if ($("quotaRefreshAllBtn")) $("quotaRefreshAllBtn").addEventListener("click", handleRefreshAllQuotas);
if ($("qSourceType")) {
  $("qSourceType").addEventListener("change", () => {
    syncQuotaEditorFields();
    syncAutoQuotaName();
  });
}
if ($("qTemplate")) {
  $("qTemplate").addEventListener("change", () => {
    const preset = (state.quotaPresets || []).find((p) => p.id === $("qTemplate").value);
    if (preset && preset.defaultBaseUrl && !$("qBaseUrl").value.trim()) {
      $("qBaseUrl").value = preset.defaultBaseUrl;
    }
    syncAutoQuotaName();
  });
}
if ($("qTestBtn")) $("qTestBtn").addEventListener("click", handleTestQuota);
if ($("qSaveBtn")) $("qSaveBtn").addEventListener("click", handleSaveQuota);
if ($("qCancelBtn")) {
  $("qCancelBtn").addEventListener("click", () => {
    $("quotaEditorCard").hidden = true;
    state.editingQuotaId = null;
  });
}

/* ---------- TAB 3: General ---------- */
$("chkLaunchStartup").addEventListener("change", async () => {
  const next = $("chkLaunchStartup").checked;
  const a = api();
  if (a && a.set_autostart) {
    try {
      state.autoStart = await a.set_autostart(next);
      $("chkLaunchStartup").checked = state.autoStart;
    } catch {
      $("chkLaunchStartup").checked = state.autoStart;
    }
  } else {
    state.autoStart = next;
  }
  announce(state.autoStart ? "已开启开机自启动" : "已关闭开机自启动");
});

$("resetWindowPosBtn").addEventListener("click", async () => {
  const a = api();
  if (a && a.reset_position) {
    try { await a.reset_position(); } catch {}
  }
  announce("已通知主岛重置到屏幕顶部居中");
});

$("copyJsonBtn").addEventListener("click", async () => {
  const text = $("configJsonPreview").textContent;
  try {
    await navigator.clipboard.writeText(text);
    announce("已复制 config.json 到剪贴板");
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.append(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    announce("已复制 config.json 到剪贴板");
  }
});

$("resetAllBtn").addEventListener("click", async () => {
  const a = api();
  if (a && a.reset_all_config) {
    try {
      const res = await a.reset_all_config();
      if (res && res.config) {
        state.config = { ...DEFAULT_CONFIG, ...res.config };
        state.customBgDataUrl = res.customBgDataUrl || "";
        state.autoStart = Boolean(res.autoStart);
      }
    } catch {}
  } else {
    state.config = {
      ...DEFAULT_CONFIG,
      bgRoiPill: { ...DEFAULT_CONFIG.bgRoiPill },
      bgRoiCard: { ...DEFAULT_CONFIG.bgRoiCard },
    };
    state.customBgDataUrl = "";
  }
  hydrateAll();
  announce("已恢复出厂默认配置");
});

/* ---------- Backend Push Sync Hooks ---------- */
window.__onConfigSync = (payload) => {
  if (!payload || typeof payload !== "object") return;
  if (payload.config && typeof payload.config === "object") {
    state.config = { ...state.config, ...payload.config };
  }
  if (typeof payload.customBgDataUrl === "string") {
    state.customBgDataUrl = payload.customBgDataUrl;
  }
  if (typeof payload.autoStart === "boolean") {
    state.autoStart = payload.autoStart;
  }
  hydrateAll();
};

window.__onMediaState = (snap) => {
  if (!snap) return;
  const keepCover = Boolean(snap.coverUnchanged && state.media && state.media.cover);
  state.media = { ...snap, cover: keepCover ? state.media.cover : (snap.cover || "") };
  syncCoverAndPreview();
};

window.__onSystemTheme = (theme) => {
  if (!theme) return;
  state.systemTheme = theme;
  applyAppearanceVisuals();
};

window.__onGameMode = (payload) => {
  if (!payload || typeof payload !== "object") return;
  state.gameModeStatus = {
    active: Boolean(payload.active),
    manual: Boolean(payload.manual),
    reason: payload.reason || "",
    processName: payload.processName || "",
  };
  renderGameModeStatus();
  if (state.activeTab === "notifications") renderNotificationSettings();
};

window.__onQuotasUpdate = (list) => {
  state.quotaResults = Array.isArray(list) ? list : [];
  renderQuotaProviderList();
};

/* ---------- Hydrate & Bootstrap ---------- */
async function hydrateAll({ immediatePalette = false } = {}) {
  const c = state.config;
  c.notifications = { ...DEFAULT_CONFIG.notifications, ...c.notifications };
  c.gameMode = normalizeGameModeConfig(c.gameMode);
  $("selAppearance").value = ["system", "dark", "light"].includes(c.appearanceMode) ? c.appearanceMode : "system";
  $("selPalette").value = ["plasma", "adaptive", "system"].includes(c.themeMode) ? c.themeMode : "plasma";
  $("chkDynamic").checked = Boolean(c.liquidDynamic);
  $("chkHoverExpand").checked = Boolean(c.hoverExpand);
  $("chkFloat").checked = c.floatEnabled !== false;
  $("chkShakeToSkip").checked = c.shakeToSkip !== false;
  $("chkReducedMotion").checked = Boolean(c.reducedMotion);
  $("chkLaunchStartup").checked = Boolean(state.autoStart);
  $("chkGameAutoDetect").checked = Boolean(c.gameMode.autoDetectFullscreen);
  $("chkGameClickThrough").checked = Boolean(c.gameMode.clickThrough);
  renderGameModeStatus();
  renderNotificationSettings();
  renderProcessList("includeProcList", "includeProcesses");
  renderProcessList("excludeProcList", "excludeProcesses");
  for (const r of document.querySelectorAll('input[name="backgroundMode"]')) {
    r.checked = r.value === c.bgImageMode;
  }
  buildOpticsControls();
  renderQuotaProviderList();
  applySidebarState(sidebarCollapsed, true);
  updateJsonPreview();
  await syncCoverAndPreview({
    immediatePalette,
    awaitCover: immediatePalette && c.themeMode === "adaptive",
  });
  moveNavPill();
}

function finishInitialHydration() {
  state.initialHydrated = true;
  root.classList.remove("is-hydrating");
  void root.offsetWidth;
  moveNavPill();
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      root.classList.remove("no-transitions");
    });
  });
}

let standaloneFallbackTimer = null;

async function hydrateStandalone() {
  await hydrateAll({ immediatePalette: true });
  finishInitialHydration();
}

async function bootstrap() {
  if (state.bootstrapStarted) return;
  state.bootstrapStarted = true;
  if (standaloneFallbackTimer !== null) {
    clearTimeout(standaloneFallbackTimer);
    standaloneFallbackTimer = null;
  }
  if (state.initialHydrated) {
    root.classList.add("no-transitions");
  }
  const a = api();
  if (a && a.get_settings_payload) {
    root.dataset.host = "desktop";
    try {
      const p = await a.get_settings_payload();
      if (p.config) state.config = { ...state.config, ...p.config };
      if (typeof p.customBgDataUrl === "string") state.customBgDataUrl = p.customBgDataUrl;
      if (p.brandIconDataUrl && $("brandIconImg")) $("brandIconImg").src = p.brandIconDataUrl;
      state.autoStart = Boolean(p.autoStart);
      if (p.theme) state.systemTheme = p.theme;
      if (p.media) state.media = p.media;
      if (p.gameModeStatus) state.gameModeStatus = p.gameModeStatus;
      if (Array.isArray(p.quotas)) state.quotaResults = p.quotas;
      if (Array.isArray(p.quotaPresets)) state.quotaPresets = p.quotaPresets;
      if (Array.isArray(p.cliPresets)) state.cliPresets = p.cliPresets;
    } catch {}
  }
  await hydrateAll({ immediatePalette: true });
  finishInitialHydration();
}

lightSystem.addEventListener("change", applyAppearanceVisuals);
reducedMotion.addEventListener("change", applyAppearanceVisuals);

const isDesktopHost =
  root.dataset.host === "desktop" ||
  Boolean(api()) ||
  Boolean(window.chrome && window.chrome.webview);

window.addEventListener("pywebviewready", bootstrap);
if (api()) {
  bootstrap();
} else if (isDesktopHost) {
  standaloneFallbackTimer = setTimeout(() => {
    standaloneFallbackTimer = null;
    if (!state.bootstrapStarted) hydrateStandalone();
  }, 1500);
} else {
  hydrateStandalone();
}
