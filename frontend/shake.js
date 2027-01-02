/**
 * LuminaFlux Prism Water-Wave Shake-to-Change-Song Controller.
 *
 * Directional gesture mapping:
 * - Left / Up-Left / Down-Left -> previous track (step: -1, direction: -1)
 * - Right / Up-Right / Down-Right -> next track (step: 1, direction: 1)
 *
 * Performance optimizations (preserving visual design):
 * - On-demand 60fps-paced rAF loop with dt normalization (zero idle CPU)
 * - 30fps throttled SVG displacement filter with early cutoff at 0.6px
 * - Single batched reflow on trigger instead of per-element reflows
 * - Cached layout metrics once per trigger
 * - Pooled SVG ripple elements animated via transform/opacity/stroke-width
 * - Active-view-only track slip / whip animations
 * - Blob transforms updated only while slosh is non-zero
 */
(function () {
  const SVG_NS = "http://www.w3.org/2000/svg";
  const NO_SHAKE_SELECTOR = [
    "button",
    "input",
    "label",
    "range-slider",
    ".progress-wrap",
    ".pill-notif-dock",
    ".notify-actions",
    ".header-actions",
    ".source-pill",
    ".lyrics-panel",
    ".popover",
    ".card-tabs",
    ".quota-pane-bar",
    ".mini-quota-tile",
    ".drag-handle",
    "#cardDragHandle",
    "#pillDragHandle",
    "#bubbleDragHandle",
    ".card-header",
  ].join(", ");

  const SLIP_CLASSES = [
    "track-slip-out-left",
    "track-slip-out-right",
    "track-slip-in-right",
    "track-slip-in-left",
  ];

  const RING_COUNT = 4;
  const FRAME_MIN_INTERVAL_MS = 15.5;
  const FILTER_INTERVAL_MS = 32;
  const REFRACTION_CUTOFF = 0.6;

  function clamp(val, min, max) {
    return Math.max(min, Math.min(max, val));
  }

  function nowMs() {
    return typeof performance !== "undefined" && typeof performance.now === "function"
      ? performance.now()
      : Date.now();
  }

  function createShakeController(options = {}) {
    const {
      stageEl = null,
      shellEl = null,
      svgEl = null,
      rippleGroupEl = null,
      prismSweepEl = null,
      internalWave1El = null,
      internalWave2El = null,
      blobs = [],
      warpTurbulenceEl = null,
      warpDisplacementEl = null,
      getMode = () => "pill",
      getEdge = () => "right",
      canShake = () => true,
      isReducedMotion = () => false,
      onSkip = () => {},
      onBubbleTap = () => {},
      onPointerInteractionStart = () => {},
      onPointerInteractionEnd = () => {},
      onLiquidImpulse = () => {},
      getTrackTargets = () => ({ cardNodes: [], pillNodes: [], bubbleNodes: [] }),
    } = options;

    const config = {
      waveDelayMs: 115,
      maxRefraction: 16,
      springStiffness: 0.16,
      shakeCooldownMs: 650,
    };

    const physics = {
      x: 0,
      y: 0,
      vx: 0,
      vy: 0,
      rot: 0,
      vRot: 0,
      scaleX: 1,
      scaleY: 1,
      vScaleX: 0,
      vScaleY: 0,
      sloshX: 0,
      sloshY: 0,
      vSloshX: 0,
      vSloshY: 0,
      refraction: 0,
      turbulencePhase: 0,
      waveEchoes: [],
    };

    const tracker = {
      active: false,
      pointerId: null,
      startX: 0,
      startY: 0,
      lastX: 0,
      lastY: 0,
      didShake: false,
    };

    let enabled = true;
    let rafId = null;
    let lastFrameAt = 0;
    let lastFilterAt = 0;
    let filterApplied = false;
    let blobsCleared = true;
    let lastShakeAt = -Infinity;
    let suppressClickUntil = 0;

    const waterRipples = [];
    const pendingTimers = new Set();
    const ripplePool = { rect: [], circle: [] };

    function scheduleTimer(fn, delay) {
      const id = setTimeout(() => {
        pendingTimers.delete(id);
        fn();
      }, delay);
      pendingTimers.add(id);
      return id;
    }

    function clearPendingTimers() {
      pendingTimers.forEach((id) => clearTimeout(id));
      pendingTimers.clear();
    }

    function ensureRipplePool(kind) {
      const list = ripplePool[kind];
      if (list.length > 0 || !rippleGroupEl || typeof document === "undefined" || !document.createElementNS) {
        return list;
      }
      for (let i = 0; i < RING_COUNT; i++) {
        const shape = document.createElementNS(SVG_NS, kind);
        shape.setAttribute("fill", "none");
        shape.setAttribute("stroke-linecap", "round");
        shape.setAttribute("vector-effect", "non-scaling-stroke");
        shape.style.display = "none";
        rippleGroupEl.appendChild(shape);
        list.push(shape);
      }
      return list;
    }

    function getRipplePalette() {
      try {
        if (typeof getComputedStyle === "function" && typeof document !== "undefined" && document.documentElement) {
          const cs = getComputedStyle(document.documentElement);
          const a1 = (cs.getPropertyValue("--accent-1") || "").trim() || "#38bdf8";
          const a2 = (cs.getPropertyValue("--accent-2") || "").trim() || "#818cf8";
          const a3rgb = (cs.getPropertyValue("--accent-3-rgb") || "").trim() || "244, 114, 182";
          return ["#ffffff", a1, `rgb(${a3rgb})`, a2];
        }
      } catch (_) {}
      return ["#ffffff", "#38bdf8", "#f472b6", "#818cf8"];
    }

    function syncStageOverlay() {
      if (!svgEl || !stageEl || !stageEl.getBoundingClientRect) return null;
      const rect = stageEl.getBoundingClientRect();
      const w = Math.max(1, rect.width || 0);
      const h = Math.max(1, rect.height || 0);
      if (svgEl.setAttribute) {
        svgEl.setAttribute("viewBox", `0 0 ${w} ${h}`);
      }
      return rect;
    }

    function getShellMetrics() {
      if (!stageEl || !shellEl || !stageEl.getBoundingClientRect || !shellEl.getBoundingClientRect) {
        return { w: 60, h: 60, cx: 54, cy: 54 };
      }
      const stageRect = stageEl.getBoundingClientRect();
      const shellRect = shellEl.getBoundingClientRect();
      const w = shellRect.width || shellEl.offsetWidth || 60;
      const h = shellRect.height || shellEl.offsetHeight || 60;
      return {
        w,
        h,
        cx: shellRect.left - stageRect.left + w * 0.5,
        cy: shellRect.top - stageRect.top + h * 0.5,
      };
    }

    function resetPhysicsValues() {
      physics.x = 0;
      physics.y = 0;
      physics.vx = 0;
      physics.vy = 0;
      physics.rot = 0;
      physics.vRot = 0;
      physics.scaleX = 1;
      physics.scaleY = 1;
      physics.vScaleX = 0;
      physics.vScaleY = 0;
      physics.sloshX = 0;
      physics.sloshY = 0;
      physics.vSloshX = 0;
      physics.vSloshY = 0;
      physics.refraction = 0;
      physics.waveEchoes.length = 0;
    }

    function clearVisualStyles() {
      if (shellEl) {
        shellEl.style.transform = "";
        shellEl.style.filter = "";
        if (shellEl.classList) shellEl.classList.remove("is-shaking");
      }
      filterApplied = false;
      if (warpDisplacementEl && warpDisplacementEl.setAttribute) {
        warpDisplacementEl.setAttribute("scale", "0");
      }
      if (!blobsCleared) {
        for (let i = 0; i < blobs.length; i++) {
          if (blobs[i]) blobs[i].style.transform = "";
        }
        blobsCleared = true;
      }
      if (prismSweepEl && prismSweepEl.classList) {
        prismSweepEl.classList.remove("sweeping");
      }
      if (internalWave1El && internalWave1El.classList) {
        internalWave1El.classList.remove("ripple-go");
      }
      if (internalWave2El && internalWave2El.classList) {
        internalWave2El.classList.remove("ripple-go");
      }
    }

    function clearTrackAnimationClasses() {
      const targets = getTrackTargets() || {};
      const slipNodes = [...(targets.cardNodes || []), ...(targets.pillNodes || [])];
      for (let i = 0; i < slipNodes.length; i++) {
        const node = slipNodes[i];
        if (node && node.classList) {
          SLIP_CLASSES.forEach((cls) => node.classList.remove(cls));
        }
      }
      const bubbleNodes = targets.bubbleNodes || [];
      for (let i = 0; i < bubbleNodes.length; i++) {
        const node = bubbleNodes[i];
        if (node && node.classList) node.classList.remove("edge-ball-whip");
      }
    }

    function clearRipples() {
      for (let i = waterRipples.length - 1; i >= 0; i--) {
        const r = waterRipples[i];
        if (r && r.node && r.node.style) {
          r.node.style.display = "none";
        }
      }
      waterRipples.length = 0;
    }

    function getActiveTrackNodes(mode) {
      const targets = getTrackTargets() || {};
      if (mode === "bubble") return (targets.bubbleNodes || []).filter(Boolean);
      if (mode === "expanded") return (targets.cardNodes || []).filter(Boolean);
      return (targets.pillNodes || []).filter(Boolean);
    }

    function spawnDelayedWaterWaves(direction, power, isBubble) {
      if (!rippleGroupEl || typeof document === "undefined" || !document.createElementNS) return;
      const pool = ensureRipplePool(isBubble ? "circle" : "rect");
      if (pool.length === 0) return;

      // Cache layout metrics once per trigger instead of 12x across timers
      syncStageOverlay();
      const metrics = getShellMetrics();
      const colors = getRipplePalette();
      const mode = getMode();
      const delayStep = config.waveDelayMs;
      const cappedPower = Math.min(1.15, power);

      // Hide any stale rings from the same pool before scheduling new ones
      for (let i = waterRipples.length - 1; i >= 0; i--) {
        if (waterRipples[i].isCircle === isBubble) {
          if (waterRipples[i].node && waterRipples[i].node.style) {
            waterRipples[i].node.style.display = "none";
          }
          waterRipples.splice(i, 1);
        }
      }

      const baseRx = Math.max(8, metrics.w * 0.5);
      const baseRy = Math.max(8, metrics.h * 0.5);
      const cornerR = isBubble ? 30 : mode === "pill" ? 31 : 26;

      for (let i = 0; i < RING_COUNT; i++) {
        const ringIdx = i;
        const shape = pool[ringIdx];
        scheduleTimer(() => {
          if (isReducedMotion()) return;
          const strokeColor = ringIdx === 0 ? "url(#shakeWaterWaveGrad)" : colors[ringIdx % colors.length];
          shape.setAttribute("stroke", strokeColor);

          // Set base geometry once per spawn; animate via transform
          if (isBubble) {
            shape.setAttribute("cx", metrics.cx.toFixed(1));
            shape.setAttribute("cy", metrics.cy.toFixed(1));
            shape.setAttribute("r", baseRx.toFixed(1));
          } else {
            shape.setAttribute("x", (metrics.cx - baseRx).toFixed(1));
            shape.setAttribute("y", (metrics.cy - baseRy).toFixed(1));
            shape.setAttribute("width", (baseRx * 2).toFixed(1));
            shape.setAttribute("height", (baseRy * 2).toFixed(1));
            shape.setAttribute("rx", String(cornerR));
            shape.setAttribute("ry", String(cornerR));
          }

          shape.setAttribute("transform", "");
          shape.style.display = "";

          waterRipples.push({
            node: shape,
            isCircle: isBubble,
            cx: metrics.cx,
            cy: metrics.cy,
            baseRx,
            baseRy,
            driftX: direction * (2.2 + ringIdx * 1.1) * cappedPower,
            driftY: (ringIdx % 2 === 0 ? -1 : 1) * (0.8 + ringIdx * 0.45),
            // Kept strictly within the 24px transparent window PAD
            growX: (isBubble ? 7 : 6) + ringIdx * (isBubble ? 3.5 : 3.2) * cappedPower,
            growY: (isBubble ? 7 : 5) + ringIdx * (isBubble ? 3.5 : 2.8) * cappedPower,
            maxStroke: Math.max(1.0, 2.2 - ringIdx * 0.36),
            maxOpacity: Math.max(0.24, 0.74 - ringIdx * 0.14),
            age: 0,
            duration: 24 + ringIdx * 6,
            phaseOffset: ringIdx * 1.15,
          });
          ensureLoop();
        }, ringIdx * delayStep);
      }
    }

    function updateWaterRipples(dtScale) {
      for (let i = waterRipples.length - 1; i >= 0; i--) {
        const r = waterRipples[i];
        r.age += dtScale;
        const t = Math.min(1, r.age / r.duration);
        const easeOut = 1 - Math.pow(1 - t, 3);
        const wobble = Math.sin(t * Math.PI * 3 + r.phaseOffset) * (1 - t) * 1.4;

        const tx = r.driftX * easeOut;
        const ty = r.driftY * easeOut;
        const sx = (r.baseRx + r.growX * easeOut + wobble) / r.baseRx;
        const sy = (r.baseRy + r.growY * easeOut - wobble * 0.55) / r.baseRy;
        const opacity = r.maxOpacity * Math.pow(1 - t, 1.5);
        const strokeWidth = Math.max(0.45, r.maxStroke * (1 - t * 0.68));

        const transform =
          `translate(${(r.cx + tx).toFixed(2)} ${(r.cy + ty).toFixed(2)}) ` +
          `scale(${sx.toFixed(4)} ${sy.toFixed(4)}) ` +
          `translate(${(-r.cx).toFixed(2)} ${(-r.cy).toFixed(2)})`;

        r.node.setAttribute("transform", transform);
        r.node.setAttribute("stroke-width", strokeWidth.toFixed(2));
        r.node.setAttribute("opacity", opacity.toFixed(3));

        if (r.age >= r.duration) {
          if (r.node && r.node.style) r.node.style.display = "none";
          waterRipples.splice(i, 1);
        }
      }
    }

    function isSettled() {
      return (
        !tracker.active &&
        waterRipples.length === 0 &&
        physics.waveEchoes.length === 0 &&
        physics.refraction === 0 &&
        Math.abs(physics.x) < 0.05 &&
        Math.abs(physics.y) < 0.05 &&
        Math.abs(physics.vx) < 0.05 &&
        Math.abs(physics.vy) < 0.05 &&
        Math.abs(physics.rot) < 0.05 &&
        Math.abs(physics.vRot) < 0.05 &&
        Math.abs(physics.scaleX - 1) < 0.002 &&
        Math.abs(physics.scaleY - 1) < 0.002 &&
        Math.abs(physics.vScaleX) < 0.002 &&
        Math.abs(physics.vScaleY) < 0.002 &&
        Math.abs(physics.sloshX) < 0.05 &&
        Math.abs(physics.sloshY) < 0.05 &&
        Math.abs(physics.vSloshX) < 0.05 &&
        Math.abs(physics.vSloshY) < 0.05
      );
    }

    function stepFrame(ts) {
      rafId = null;
      const now = typeof ts === "number" ? ts : nowMs();

      // 60fps pacing cap so 120Hz/144Hz/240Hz monitors do not over-render
      if (lastFrameAt > 0 && now - lastFrameAt < FRAME_MIN_INTERVAL_MS) {
        rafId = requestAnimationFrame(stepFrame);
        return;
      }

      const dtScale = lastFrameAt > 0 ? clamp((now - lastFrameAt) / 16.6667, 0.5, 2.0) : 1.0;
      lastFrameAt = now;

      // 1. Delayed water wave echoes
      for (let i = physics.waveEchoes.length - 1; i >= 0; i--) {
        const echo = physics.waveEchoes[i];
        if (now >= echo.triggerAt) {
          physics.refraction = Math.max(physics.refraction, echo.refBoost);
          physics.vSloshX += echo.sloshBoost;
          physics.waveEchoes.splice(i, 1);
        }
      }

      // 2. Shell spring physics
      const k = config.springStiffness;
      const damping = 0.78;
      if (!tracker.active) {
        physics.vx = (physics.vx - physics.x * k) * damping;
        physics.vy = (physics.vy - physics.y * k) * damping;
        physics.x = clamp(physics.x + physics.vx, -15, 15);
        physics.y = clamp(physics.y + physics.vy, -10, 10);

        physics.vRot = (physics.vRot - physics.rot * (k * 1.08)) * 0.77;
        physics.rot += physics.vRot;
      }

      physics.vScaleX = (physics.vScaleX + (1 - physics.scaleX) * (k * 1.25)) * 0.76;
      physics.vScaleY = (physics.vScaleY + (1 - physics.scaleY) * (k * 1.25)) * 0.76;
      physics.scaleX += physics.vScaleX;
      physics.scaleY += physics.vScaleY;

      // 3. Internal liquid slosh
      const sloshK = 0.068;
      const sloshDamp = 0.86;
      physics.vSloshX = (physics.vSloshX - physics.sloshX * sloshK) * sloshDamp;
      physics.vSloshY = (physics.vSloshY - physics.sloshY * sloshK) * sloshDamp;
      physics.sloshX = clamp(physics.sloshX + physics.vSloshX, -44, 44);
      physics.sloshY = clamp(physics.sloshY + physics.vSloshY, -28, 28);

      // 4. Apply transforms (PAD-safe bounds)
      const isBubble = getMode() === "bubble";
      const minScale = isBubble ? 0.90 : 0.93;
      const maxScale = isBubble ? 1.08 : 1.055;
      const clampedX = clamp(physics.x, -15, 15);
      const clampedY = clamp(physics.y, -10, 10);
      const clampedSX = clamp(physics.scaleX, minScale, maxScale);
      const clampedSY = clamp(physics.scaleY, minScale, maxScale);

      if (shellEl) {
        shellEl.style.transform =
          `translate3d(${clampedX.toFixed(2)}px, ${clampedY.toFixed(2)}px, 0) ` +
          `rotate(${physics.rot.toFixed(2)}deg) ` +
          `scale(${clampedSX.toFixed(3)}, ${clampedSY.toFixed(3)})`;
      }

      if (Math.abs(physics.sloshX) >= 0.05 || Math.abs(physics.sloshY) >= 0.05) {
        blobsCleared = false;
        if (blobs[0]) {
          blobs[0].style.transform = `translate3d(${(physics.sloshX * 0.85).toFixed(1)}px, ${(physics.sloshY * 0.7).toFixed(1)}px, 0)`;
        }
        if (blobs[1]) {
          blobs[1].style.transform = `translate3d(${(-physics.sloshX * 0.72).toFixed(1)}px, ${(-physics.sloshY * 0.65).toFixed(1)}px, 0)`;
        }
        if (blobs[2]) {
          blobs[2].style.transform = `translate3d(${(physics.sloshX * 0.45).toFixed(1)}px, ${(physics.sloshY * 0.9).toFixed(1)}px, 0)`;
        }
      } else if (!blobsCleared) {
        for (let i = 0; i < blobs.length; i++) {
          if (blobs[i]) blobs[i].style.transform = "";
        }
        blobsCleared = true;
      }

      // 5. 30fps throttled SVG displacement warp filter with early cutoff at 0.6px
      if (physics.refraction > REFRACTION_CUTOFF) {
        physics.refraction *= Math.pow(0.89, dtScale);
        physics.turbulencePhase += 0.085 * dtScale;
        if (now - lastFilterAt >= FILTER_INTERVAL_MS) {
          lastFilterAt = now;
          const fx = 0.016 + Math.sin(physics.turbulencePhase) * 0.005;
          const fy = 0.038 + Math.cos(physics.turbulencePhase * 1.2) * 0.008;
          if (warpTurbulenceEl && warpTurbulenceEl.setAttribute) {
            warpTurbulenceEl.setAttribute("baseFrequency", `${fx.toFixed(4)} ${fy.toFixed(4)}`);
          }
          if (warpDisplacementEl && warpDisplacementEl.setAttribute) {
            warpDisplacementEl.setAttribute("scale", physics.refraction.toFixed(2));
          }
        }
        if (!filterApplied && shellEl) {
          shellEl.style.filter = "url(#liquid-glass-warp)";
          filterApplied = true;
        }
      } else if (physics.refraction > 0 || filterApplied) {
        physics.refraction = 0;
        if (warpDisplacementEl && warpDisplacementEl.setAttribute) {
          warpDisplacementEl.setAttribute("scale", "0");
        }
        if (filterApplied && shellEl) {
          shellEl.style.filter = "";
          filterApplied = false;
        }
      }

      // 6. Outer delayed water ripples (transform-based)
      updateWaterRipples(dtScale);

      if (isSettled()) {
        resetPhysicsValues();
        clearVisualStyles();
        lastFrameAt = 0;
        return;
      }

      rafId = requestAnimationFrame(stepFrame);
    }

    function ensureLoop() {
      if (rafId !== null || typeof requestAnimationFrame !== "function") return;
      rafId = requestAnimationFrame(stepFrame);
    }

    function triggerShakeNext(opts = {}) {
      const now = nowMs();
      const force = Boolean(opts.force);
      if (!force && now - lastShakeAt < config.shakeCooldownMs) return false;
      lastShakeAt = now;

      const direction = opts.direction < 0 ? -1 : 1;
      const step = typeof opts.step === "number" ? (opts.step < 0 ? -1 : 1) : direction;
      const power = clamp(opts.power || 1.0, 0.8, 1.35);
      const mode = getMode();
      const isBubble = mode === "bubble";
      const edge = getEdge();

      onSkip({ direction, power, step });

      if (isReducedMotion()) {
        return true;
      }

      if (shellEl && shellEl.classList) {
        shellEl.classList.add("is-shaking");
      }

      // Compact PAD-safe spring impulse + delayed counter-impulse
      if (isBubble) {
        const inwardDir = edge === "right" ? -1 : edge === "left" ? 1 : direction;
        physics.vx += inwardDir * 7.5 * power;
        physics.vy += (Math.random() > 0.5 ? 1 : -1) * 3.0 * power;
        physics.vRot += inwardDir * 4.2 * power;
        physics.vScaleX += 0.065 * power;
        physics.vScaleY -= 0.05 * power;
        physics.vSloshX -= inwardDir * 18 * power;

        scheduleTimer(() => {
          if (isReducedMotion()) return;
          physics.vx -= inwardDir * 6.0 * power;
          physics.vScaleX -= 0.055 * power;
          physics.vScaleY += 0.05 * power;
          physics.vSloshX += inwardDir * 12 * power;
          ensureLoop();
        }, 105);
      } else {
        physics.vx += direction * 7.2 * power;
        physics.vy += (Math.random() - 0.5) * 2.2 * power;
        physics.vRot += direction * 1.9 * power;
        physics.vScaleX += 0.045 * power;
        physics.vScaleY -= 0.036 * power;
        physics.vSloshX -= direction * 20 * power;

        scheduleTimer(() => {
          if (isReducedMotion()) return;
          physics.vx -= direction * 5.4 * power;
          physics.vRot -= direction * 1.5 * power;
          physics.vScaleX -= 0.035 * power;
          physics.vScaleY += 0.032 * power;
          physics.vSloshX += direction * 14 * power;
          ensureLoop();
        }, 100);
      }

      // Prism liquid-glass refraction + delayed echoes
      const peakRef = Math.min(22, config.maxRefraction * power * 1.15);
      physics.refraction = Math.max(physics.refraction, peakRef);
      lastFilterAt = 0;

      const delayStep = config.waveDelayMs;
      const waveDir = isBubble && (edge === "right" || edge === "left")
        ? (edge === "right" ? -1 : 1)
        : direction;

      physics.waveEchoes.push(
        { triggerAt: now + delayStep, refBoost: peakRef * 0.55, sloshBoost: -waveDir * 9 * power },
        { triggerAt: now + delayStep * 2.0, refBoost: peakRef * 0.28, sloshBoost: waveDir * 5 * power }
      );

      // Single batched reflow for prism sweep, internal waves, and active view slip/whip
      const activeNodes = getActiveTrackNodes(mode);
      if (prismSweepEl && prismSweepEl.classList) {
        prismSweepEl.classList.remove("sweeping");
      }
      if (internalWave1El && internalWave1El.classList) {
        internalWave1El.classList.remove("ripple-go");
        if (internalWave1El.style && internalWave1El.style.setProperty) {
          internalWave1El.style.setProperty("--wave-delay", "30ms");
          internalWave1El.style.setProperty("--wave-dur", "0.58s");
          internalWave1El.style.setProperty("--wave-shift", `${waveDir * 10}px`);
        }
      }
      if (internalWave2El && internalWave2El.classList) {
        internalWave2El.classList.remove("ripple-go");
        if (internalWave2El.style && internalWave2El.style.setProperty) {
          internalWave2El.style.setProperty("--wave-delay", `${30 + delayStep}ms`);
          internalWave2El.style.setProperty("--wave-dur", "0.70s");
          internalWave2El.style.setProperty("--wave-shift", `${-waveDir * 8}px`);
        }
      }
      for (let i = 0; i < activeNodes.length; i++) {
        const node = activeNodes[i];
        if (!node.classList) continue;
        if (isBubble) {
          node.classList.remove("edge-ball-whip");
        } else {
          SLIP_CLASSES.forEach((cls) => node.classList.remove(cls));
        }
      }

      // One forced reflow to restart all CSS animations together
      if (shellEl) {
        void shellEl.offsetWidth;
      }

      if (prismSweepEl && prismSweepEl.classList) prismSweepEl.classList.add("sweeping");
      if (internalWave1El && internalWave1El.classList) internalWave1El.classList.add("ripple-go");
      if (internalWave2El && internalWave2El.classList) internalWave2El.classList.add("ripple-go");

      if (isBubble) {
        for (let i = 0; i < activeNodes.length; i++) {
          if (activeNodes[i].classList) activeNodes[i].classList.add("edge-ball-whip");
        }
        scheduleTimer(() => {
          for (let i = 0; i < activeNodes.length; i++) {
            if (activeNodes[i].classList) activeNodes[i].classList.remove("edge-ball-whip");
          }
        }, 600);
      } else if (activeNodes.length > 0) {
        const outClass = direction < 0 ? "track-slip-out-left" : "track-slip-out-right";
        const inClass = direction < 0 ? "track-slip-in-right" : "track-slip-in-left";
        for (let i = 0; i < activeNodes.length; i++) {
          if (activeNodes[i].classList) activeNodes[i].classList.add(outClass);
        }
        scheduleTimer(() => {
          for (let i = 0; i < activeNodes.length; i++) {
            const node = activeNodes[i];
            if (!node.classList) continue;
            node.classList.remove(outClass);
            void node.offsetWidth;
            node.classList.add(inClass);
          }
        }, 180);
        scheduleTimer(() => {
          for (let i = 0; i < activeNodes.length; i++) {
            const node = activeNodes[i];
            if (!node.classList) continue;
            SLIP_CLASSES.forEach((cls) => node.classList.remove(cls));
          }
        }, 620);
      }

      // Outer contour-hugging delayed water ripples (pooled SVG elements)
      spawnDelayedWaterWaves(waveDir, power, isBubble);

      ensureLoop();
      return true;
    }

    function onPointerDown(e) {
      if (!enabled) return;
      if (typeof e.button === "number" && e.button !== 0) return;
      if (!canShake(e)) return;
      if (e.target && typeof e.target.closest === "function" && e.target.closest(NO_SHAKE_SELECTOR)) {
        return;
      }

      tracker.active = true;
      tracker.pointerId = e.pointerId;
      tracker.startX = e.clientX;
      tracker.startY = e.clientY;
      tracker.lastX = e.clientX;
      tracker.lastY = e.clientY;
      tracker.didShake = false;

      if (!isReducedMotion() && shellEl && shellEl.classList) {
        shellEl.classList.add("is-shaking");
      }
      onPointerInteractionStart();

      if (shellEl && typeof shellEl.setPointerCapture === "function") {
        try {
          shellEl.setPointerCapture(e.pointerId);
        } catch (_) {}
      }

      if (!isReducedMotion()) {
        ensureLoop();
      }
    }

    function onPointerMove(e) {
      if (!tracker.active || e.pointerId !== tracker.pointerId) return;
      if (!enabled) return;

      const totalDx = e.clientX - tracker.startX;
      const totalDy = e.clientY - tracker.startY;
      const dx = e.clientX - tracker.lastX;
      const dy = e.clientY - tracker.lastY;
      tracker.lastX = e.clientX;
      tracker.lastY = e.clientY;

      const isBubble = getMode() === "bubble";
      if (!isReducedMotion()) {
        const maxPullX = isBubble ? 12 : 14;
        const maxPullY = 9;
        physics.x = clamp(totalDx * 0.34, -maxPullX, maxPullX);
        physics.y = clamp(totalDy * 0.24, -maxPullY, maxPullY);
        physics.rot = physics.x * (isBubble ? 0.2 : 0.1);
        physics.vSloshX -= dx * 0.35;
        physics.vSloshY -= dy * 0.22;
        if (Math.abs(totalDx) > 12) {
          physics.refraction = Math.max(physics.refraction, Math.min(5.0, Math.abs(totalDx) * 0.14));
        }
        onLiquidImpulse(e.clientX, e.clientY);
        ensureLoop();
      }

      // Directional swipe: Left / Up-Left / Down-Left => Prev (-1); Right / Up-Right / Down-Right => Next (+1)
      if (!tracker.didShake) {
        const absX = Math.abs(totalDx);
        const absY = Math.abs(totalDy);
        const speed = Math.hypot(dx, dy);
        const hasHorizontalIntent = absX >= absY * 0.42;
        const distThreshold = isBubble ? 26 : 34;

        if (hasHorizontalIntent && (absX >= distThreshold || (absX >= 18 && speed >= 10))) {
          const dir = totalDx < 0 ? -1 : 1;
          const power = clamp(0.95 + speed * 0.012, 0.9, 1.25);
          tracker.didShake = true;
          triggerShakeNext({ direction: dir, power, step: dir });
        }
      }
    }

    function onPointerUp(e) {
      if (!tracker.active || e.pointerId !== tracker.pointerId) return;
      const totalMove = Math.hypot(e.clientX - tracker.startX, e.clientY - tracker.startY);
      const didShake = tracker.didShake;
      tracker.active = false;
      tracker.didShake = false;

      if (shellEl && typeof shellEl.releasePointerCapture === "function") {
        try {
          shellEl.releasePointerCapture(e.pointerId);
        } catch (_) {}
      }

      if (didShake || totalMove >= 6) {
        suppressClickUntil = nowMs() + 360;
      } else if (getMode() === "bubble") {
        onBubbleTap();
      }

      onPointerInteractionEnd();

      if (!isReducedMotion()) {
        ensureLoop();
      }
    }

    function reset() {
      tracker.active = false;
      tracker.didShake = false;
      clearPendingTimers();
      clearRipples();
      clearTrackAnimationClasses();
      resetPhysicsValues();
      clearVisualStyles();
      lastFrameAt = 0;
      if (rafId !== null && typeof cancelAnimationFrame === "function") {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
    }

    function setEnabled(next) {
      enabled = Boolean(next);
      if (!enabled) reset();
    }

    function shouldSuppressClick() {
      return nowMs() < suppressClickUntil;
    }

    function isActive() {
      return rafId !== null || tracker.active;
    }

    if (shellEl && typeof shellEl.addEventListener === "function") {
      shellEl.addEventListener("pointerdown", onPointerDown);
      shellEl.addEventListener("pointermove", onPointerMove);
      shellEl.addEventListener("pointerup", onPointerUp);
      shellEl.addEventListener("pointercancel", onPointerUp);
    }

    return {
      setEnabled,
      triggerShakeNext,
      shouldSuppressClick,
      reset,
      isActive,
      getActiveRippleCount: () => waterRipples.length,
    };
  }

  window.LuminaShake = { createShakeController };
})();
