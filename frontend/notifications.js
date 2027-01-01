/**
 * LuminaFlux Anti-Risk Notification Capsule Helpers.
 *
 * Security invariants:
 * - Zero-body red line: sanitizers ONLY read allowlisted metadata fields and
 *   never access, copy, store, log, or render message body/text/title/sender.
 * - Zero-XSS rendering: untrusted strings are never interpolated into HTML;
 *   only trusted constant SVG presets are parsed via <template>, and custom
 *   Base64 icons are strictly validated and mounted via createElement("img").
 */
(function () {
  "use strict";

  const SAFE_DATA_URL_RE = /^data:image\/(png|jpeg|jpg|webp|gif|svg\+xml);base64,[A-Za-z0-9+/=\s]+$/i;
  const MAX_ICON_DATA_URL_LEN = 512 * 1024; // 512 KB guard

  const APP_PRESETS = {
    WeChat: {
      key: "WeChat",
      appId: "Tencent.WeChat",
      appName: "微信",
      rgb: [7, 193, 96],
      secRgb: [16, 185, 129],
      btnTop: "#058642",
      btnBottom: "#046D35",
      aliases: ["wechat", "tencent.wechat", "weixin", "微信", "wechatapp"],
      svg: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none">
          <path d="M9.4 4.5C5.5 4.5 2.5 7.1 2.5 10.3c0 1.8.96 3.4 2.48 4.46l-.62 2.18 2.28-1.14c.86.26 1.78.4 2.76.4 3.9 0 6.9-2.6 6.9-5.9S13.3 4.5 9.4 4.5Z" fill="rgba(255,255,255,0.92)"/>
          <path d="M15.8 9.8c-3.15 0-5.7 2.1-5.7 4.75 0 2.64 2.55 4.75 5.7 4.75.74 0 1.46-.12 2.12-.33l1.86.94-.5-1.76c1.22-.86 2.02-2.15 2.02-3.6 0-2.65-2.35-4.75-5.5-4.75Z" fill="#07C160" stroke="rgba(255,255,255,0.85)" stroke-width="1.2"/>
          <circle cx="13.8" cy="14.2" r="1.05" fill="#fff"/>
          <circle cx="17.6" cy="14.2" r="1.05" fill="#fff"/>
        </svg>`,
    },
    QQ: {
      key: "QQ",
      appId: "Tencent.QQ",
      appName: "QQ",
      rgb: [18, 183, 245],
      secRgb: [56, 132, 255],
      btnTop: "#006FC2",
      btnBottom: "#00579E",
      aliases: ["qq", "tencent.qq", "tim", "qqnt", "tencent.tim"],
      svg: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none">
          <path d="M12 3.2c-3.45 0-5.8 2.65-5.8 6.45 0 .72.07 1.38.18 1.98-.92 1.12-1.58 2.54-1.58 3.62 0 .76.42 1.05.94.82.45-.2.9-.7 1.25-1.26.48.92 1.22 1.66 2.14 2.12-.52.44-.82.92-.82 1.34 0 .64.92 1.08 2.28 1.08.62 0 1.04-.1 1.41-.25.37.15.79.25 1.41.25 1.36 0 2.28-.44 2.28-1.08 0-.42-.3-.9-.82-1.34.92-.46 1.66-1.2 2.14-2.12.35.56.8 1.06 1.25 1.26.52.23.94-.06.94-.82 0-1.08-.66-2.5-1.58-3.62.11-.6.18-1.26.18-1.98 0-3.8-2.35-6.45-5.8-6.45Z" fill="rgba(255,255,255,0.95)"/>
          <ellipse cx="12" cy="14.2" rx="3.4" ry="3.7" fill="rgba(18,183,245,0.28)"/>
          <path d="M8.8 10.6c1.1.75 5.3.75 6.4 0" stroke="#FF4D6D" stroke-width="1.8" stroke-linecap="round"/>
          <circle cx="10.2" cy="8.2" r="1.1" fill="#0B132B"/>
          <circle cx="13.8" cy="8.2" r="1.1" fill="#0B132B"/>
        </svg>`,
    },
    DingTalk: {
      key: "DingTalk",
      appId: "Alibaba.DingTalk",
      appName: "钉钉",
      rgb: [0, 137, 255],
      secRgb: [14, 165, 233],
      btnTop: "#0062CC",
      btnBottom: "#004C9E",
      aliases: ["dingtalk", "alibaba.dingtalk", "钉钉"],
      svg: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none">
          <path d="M19.8 6.4c-.35-.6-1.45-.5-3.4-.05-2.6.6-6.25 1.78-9.45 2.15-1.35.16-2.35.06-2.95.62-.55.52-.25 1.65.85 2.38 1.25.82 3.1 1.25 4.65 1.55l-1.55 2.65c-.3.52.2 1.12.78.92l3.15-1.1 1.4 3.45c.22.54.98.58 1.26.06l5.3-11.2c.28-.56.22-1.02-.04-1.43Z" fill="rgba(255,255,255,0.95)"/>
          <path d="M10.4 13.1l5.2-3.4-2.8 4.9" stroke="#0089FF" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>`,
    },
    Feishu: {
      key: "Feishu",
      appId: "ByteDance.Feishu",
      appName: "飞书",
      rgb: [0, 214, 185],
      secRgb: [51, 112, 255],
      btnTop: "#007A6B",
      btnBottom: "#006054",
      aliases: ["feishu", "bytedance.feishu", "lark", "飞书"],
      svg: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none">
          <path d="M5.2 6.2c4.4 1.1 8.5 3.6 11.4 7.1l2.4-2.2c-2.6-3.9-6.9-6.4-11.9-7.1-.95-.13-1.65.72-1.9 2.2Z" fill="#00D6B9"/>
          <path d="M5.4 10.6c3.8 1.1 7.2 3.3 9.7 6.3l3.9-3.6c-2.6-3.2-6.5-5.3-11.1-5.8-1.1-.12-2.1.68-2.5 3.1Z" fill="rgba(255,255,255,0.95)"/>
          <path d="M9.6 18.8c2.6.5 5.4-.3 7.5-2.1l-2.6-2.4c-1.5 1.1-3.3 1.5-5.1 1.3-.9-.1-1.3 2.9.2 3.2Z" fill="#3370FF"/>
        </svg>`,
    },
    Telegram: {
      key: "Telegram",
      appId: "Telegram.Desktop",
      appName: "Telegram",
      rgb: [42, 171, 238],
      secRgb: [99, 102, 241],
      btnTop: "#0070AD",
      btnBottom: "#00588A",
      aliases: ["telegram", "telegram.desktop", "telegrammessengerllp.telegramdesktop", "纸飞机"],
      svg: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none">
          <path d="M20.4 5.2 3.9 11.6c-.95.37-.94 1.72.02 2.06l4.15 1.46 1.6 4.88c.26.78 1.25.98 1.78.36l2.38-2.76 4.18 3.06c.68.5 1.65.12 1.82-.71L21.9 6.65c.17-.92-.68-1.76-1.5-1.45Z" fill="rgba(255,255,255,0.95)"/>
          <path d="M8.1 15.1 17.8 8.6l-6.6 7.8-.4 2.8" stroke="#2AABEE" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>`,
    },
  };

  const DEFAULT_PRESET = {
    key: null,
    appId: "",
    appName: "通知",
    rgb: [18, 183, 245],
    secRgb: [122, 46, 255],
    btnTop: "#006F9E",
    btnBottom: "#00567D",
    aliases: [],
    svg: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none">
        <path d="M12 3.5a5.5 5.5 0 0 0-5.5 5.5v3.2c0 .65-.24 1.28-.68 1.76L4.5 15.4a1 1 0 0 0 .74 1.68h13.52a1 1 0 0 0 .74-1.68l-1.32-1.44a2.6 2.6 0 0 1-.68-1.76V9A5.5 5.5 0 0 0 12 3.5Z" fill="rgba(255,255,255,0.94)"/>
        <path d="M9.75 18.2a2.4 2.4 0 0 0 4.5 0" stroke="rgba(255,255,255,0.9)" stroke-width="1.8" stroke-linecap="round"/>
      </svg>`,
  };

  const CUSTOM_ICON_ACCENT = {
    rgb: [122, 92, 255],
    secRgb: [255, 56, 148],
    btnTop: "#5438D6",
    btnBottom: "#4026B8",
  };

  const PRESET_LIST = Object.values(APP_PRESETS);
  const PRESET_BY_LOWER = {};
  PRESET_LIST.forEach((p) => {
    PRESET_BY_LOWER[p.key.toLowerCase()] = p;
  });

  function isSafeIconDataUrl(url) {
    if (typeof url !== "string") return false;
    const trimmed = url.trim();
    if (!trimmed || trimmed.length > MAX_ICON_DATA_URL_LEN) return false;
    return SAFE_DATA_URL_RE.test(trimmed);
  }

  function normalizeTimestamp(raw) {
    if (typeof raw === "number" && isFinite(raw) && raw > 0) {
      return raw < 1e12 ? Math.round(raw * 1000) : Math.round(raw);
    }
    if (typeof raw === "string" && raw.trim()) {
      const parsed = Date.parse(raw.trim());
      if (isFinite(parsed) && parsed > 0) return parsed;
    }
    return Date.now();
  }

  function normalizeOptionalCount(rawCount) {
    if (typeof rawCount === "number" && isFinite(rawCount)) {
      return Math.max(0, Math.floor(rawCount));
    }
    return null;
  }

  function normalizeOptionalRevision(rawRev) {
    if (typeof rawRev === "number" && isFinite(rawRev)) {
      return rawRev;
    }
    return null;
  }

  function normalizeOptionalTotalUnread(rawTotal) {
    if (typeof rawTotal === "number" && isFinite(rawTotal)) {
      return Math.max(0, Math.floor(rawTotal));
    }
    return null;
  }

  function safeString(val) {
    return typeof val === "string" ? val.trim() : "";
  }

  /**
   * Zero-body sanitizer for pushNotification(payload).
   * Explicitly picks ONLY allowlisted keys and discards all other properties.
   */
  function sanitizeNotificationPayload(raw) {
    if (!raw || typeof raw !== "object") return null;
    const appId = safeString(raw.appId);
    const key = safeString(raw.key);
    const presetKey = safeString(raw.presetKey);
    const appNameRaw = safeString(raw.appName);
    if (!appId && !appNameRaw && !key && !presetKey) return null;

    const iconCandidate = safeString(raw.iconDataUrl);
    const iconDataUrl = isSafeIconDataUrl(iconCandidate) ? iconCandidate : "";

    return {
      appId: appId || presetKey || key || appNameRaw,
      appName: appNameRaw || key || presetKey || appId,
      key,
      presetKey,
      iconDataUrl,
      count: normalizeOptionalCount(raw.count),
      totalUnread: normalizeOptionalTotalUnread(raw.totalUnread),
      merged: typeof raw.merged === "boolean" ? raw.merged : null,
      revision: normalizeOptionalRevision(raw.revision),
      timestamp: normalizeTimestamp(raw.timestamp),
    };
  }

  /**
   * Zero-body sanitizer for items inside updateNotificationState(state).
   */
  function sanitizeNotificationItem(raw) {
    const clean = sanitizeNotificationPayload(raw);
    if (!clean) return null;
    return {
      appId: clean.appId,
      appName: clean.appName,
      key: clean.key,
      presetKey: clean.presetKey,
      iconDataUrl: clean.iconDataUrl,
      count: clean.count !== null ? clean.count : 1,
      timestamp: clean.timestamp,
    };
  }

  function matchPresetByKey(candidate) {
    if (typeof candidate !== "string") return null;
    const trimmed = candidate.trim().toLowerCase();
    if (!trimmed) return null;
    return PRESET_BY_LOWER[trimmed] || null;
  }

  function normalizeIdentity(val) {
    if (typeof val !== "string") return "";
    return val.trim().toLowerCase().replace(/\.exe$/i, "");
  }

  function isMusicAppIdentity(norm) {
    return (
      norm.includes("qqmusic") ||
      norm.includes("qq音乐") ||
      norm.includes("qq 音乐") ||
      norm.includes("cloudmusic") ||
      norm.includes("netease")
    );
  }

  function matchPresetByIdentity(rawVal) {
    const norm = normalizeIdentity(rawVal);
    if (!norm || isMusicAppIdentity(norm)) return null;

    // 1. Exact alias match
    for (const preset of PRESET_LIST) {
      for (const alias of preset.aliases) {
        if (norm === alias) return preset;
      }
    }

    // 2. Token / word-boundary match (prevents "qq" matching unrelated strings)
    const tokens = norm.split(/[^a-z0-9\u4e00-\u9fff]+/i).filter(Boolean);
    for (const preset of PRESET_LIST) {
      for (const alias of preset.aliases) {
        if (alias.includes(".")) {
          if (norm.includes(alias)) return preset;
        } else if (alias.length <= 3 && /^[a-z0-9]+$/i.test(alias)) {
          if (tokens.includes(alias)) return preset;
        } else if (norm.includes(alias)) {
          return preset;
        }
      }
    }

    return null;
  }

  /**
   * Resolves visual preset / safe custom image following priority:
   * key -> presetKey -> normalized appId/appName -> valid iconDataUrl -> default SVG.
   */
  function resolveNotificationVisual(item) {
    const src = item && typeof item === "object" ? item : {};
    const matched =
      matchPresetByKey(src.key) ||
      matchPresetByKey(src.presetKey) ||
      matchPresetByIdentity(src.appId) ||
      matchPresetByIdentity(src.appName);

    if (matched) {
      return {
        isCustomImage: false,
        key: matched.key,
        iconDataUrl: "",
        rgb: matched.rgb,
        secRgb: matched.secRgb,
        btnTop: matched.btnTop,
        btnBottom: matched.btnBottom,
        svg: matched.svg,
      };
    }

    const candidateUrl = safeString(src.iconDataUrl);
    if (isSafeIconDataUrl(candidateUrl)) {
      return {
        isCustomImage: true,
        key: null,
        iconDataUrl: candidateUrl,
        rgb: CUSTOM_ICON_ACCENT.rgb,
        secRgb: CUSTOM_ICON_ACCENT.secRgb,
        btnTop: CUSTOM_ICON_ACCENT.btnTop,
        btnBottom: CUSTOM_ICON_ACCENT.btnBottom,
        svg: DEFAULT_PRESET.svg,
      };
    }

    return {
      isCustomImage: false,
      key: null,
      iconDataUrl: "",
      rgb: DEFAULT_PRESET.rgb,
      secRgb: DEFAULT_PRESET.secRgb,
      btnTop: DEFAULT_PRESET.btnTop,
      btnBottom: DEFAULT_PRESET.btnBottom,
      svg: DEFAULT_PRESET.svg,
    };
  }

  function appendTrustedSvg(containerEl, svgMarkup, sizePx) {
    const tpl = document.createElement("template");
    tpl.innerHTML = svgMarkup;
    const svgEl = tpl.content.querySelector("svg");
    if (!svgEl) return;
    const sizeStr = String(sizePx);
    svgEl.setAttribute("width", sizeStr);
    svgEl.setAttribute("height", sizeStr);
    svgEl.setAttribute("aria-hidden", "true");
    containerEl.appendChild(svgEl.cloneNode(true));
  }

  /**
   * Renders resolved notification icon into containerEl without innerHTML XSS.
   */
  function renderIconInto(containerEl, resolved, sizePx = 24) {
    if (!containerEl) return;
    containerEl.textContent = "";
    const visual = resolved || resolveNotificationVisual(null);

    if (visual.isCustomImage && isSafeIconDataUrl(visual.iconDataUrl)) {
      const img = document.createElement("img");
      img.className = "notify-custom-icon";
      img.alt = "";
      img.width = sizePx;
      img.height = sizePx;
      img.draggable = false;
      img.decoding = "async";
      img.style.width = `${sizePx}px`;
      img.style.height = `${sizePx}px`;
      img.addEventListener(
        "error",
        () => {
          containerEl.textContent = "";
          appendTrustedSvg(containerEl, DEFAULT_PRESET.svg, sizePx);
        },
        { once: true }
      );
      img.src = visual.iconDataUrl;
      containerEl.appendChild(img);
      return;
    }

    appendTrustedSvg(containerEl, visual.svg || DEFAULT_PRESET.svg, sizePx);
  }

  function buildNotificationLiquidPalette(resolved, isDark) {
    const rgb = (resolved && resolved.rgb) || DEFAULT_PRESET.rgb;
    const sec = (resolved && resolved.secRgb) || DEFAULT_PRESET.secRgb;
    const p = [rgb[0] / 255, rgb[1] / 255, rgb[2] / 255];
    const s = [sec[0] / 255, sec[1] / 255, sec[2] / 255];

    if (!isDark) {
      return {
        base: [0.97, 0.96, 0.99],
        primary: [0.58 + p[0] * 0.36, 0.58 + p[1] * 0.36, 0.58 + p[2] * 0.36],
        secondary: [0.62 + s[0] * 0.32, 0.62 + s[1] * 0.32, 0.62 + s[2] * 0.32],
        accent: [0.76 + p[0] * 0.18, 0.76 + s[1] * 0.18, 0.80 + p[2] * 0.16],
      };
    }

    return {
      base: [p[0] * 0.08 + 0.02, p[1] * 0.08 + 0.02, p[2] * 0.10 + 0.04],
      primary: [p[0] * 0.78, p[1] * 0.78, p[2] * 0.78],
      secondary: [s[0] * 0.68, s[1] * 0.68, s[2] * 0.68],
      accent: [Math.min(1, p[0] * 0.45 + 0.30), Math.min(1, s[1] * 0.45 + 0.30), Math.min(1, p[2] * 0.45 + 0.36)],
    };
  }

  function formatBadgeCount(n) {
    const val = typeof n === "number" && isFinite(n) ? Math.max(0, Math.floor(n)) : 0;
    return val > 99 ? "99+" : String(val);
  }

  window.LuminaNotifications = {
    APP_PRESETS,
    DEFAULT_PRESET,
    isSafeIconDataUrl,
    sanitizeNotificationPayload,
    sanitizeNotificationItem,
    resolveNotificationVisual,
    renderIconInto,
    buildNotificationLiquidPalette,
    formatBadgeCount,
  };
})();
