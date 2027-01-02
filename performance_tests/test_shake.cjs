const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

const sourceRoot = path.join(__dirname, '..');

function makeClassList() {
  const set = new Set();
  return {
    add: (...names) => names.forEach((n) => set.add(n)),
    remove: (...names) => names.forEach((n) => set.delete(n)),
    has: (name) => set.has(name),
    toggle: (name, force) => {
      if (force === undefined) {
        if (set.has(name)) { set.delete(name); return false; }
        set.add(name); return true;
      }
      if (force) set.add(name); else set.delete(name);
      return Boolean(force);
    },
    get size() { return set.size; },
  };
}

function makeEl(tag = 'div', hooks = {}) {
  const attrs = new Map();
  const listeners = new Map();
  const children = [];
  const styleProps = new Map();
  const el = {
    tagName: tag.toUpperCase(),
    style: {
      display: '',
      transform: '',
      filter: '',
      setProperty(k, v) { styleProps.set(k, v); },
      getPropertyValue(k) { return styleProps.get(k) || ''; },
    },
    classList: makeClassList(),
    offsetWidth: 362,
    offsetHeight: 62,
    children,
    setAttribute(k, v) {
      attrs.set(k, String(v));
      if (hooks.onSetAttribute) hooks.onSetAttribute(tag, k, String(v));
    },
    getAttribute(k) { return attrs.get(k); },
    appendChild(child) { children.push(child); child.parentNode = el; return child; },
    remove() {
      if (el.parentNode) {
        const idx = el.parentNode.children.indexOf(el);
        if (idx >= 0) el.parentNode.children.splice(idx, 1);
        el.parentNode = null;
      }
    },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    dispatch(type, event) {
      const list = listeners.get(type) || [];
      for (const fn of list) fn(event);
    },
    setPointerCapture() {},
    releasePointerCapture() {},
    getBoundingClientRect() {
      return { left: 24, top: 24, width: 362, height: 62 };
    },
  };
  return el;
}

function createHarness(opts = {}) {
  let now = 1000;
  let nextRafId = 1;
  let nextTimerId = 1;
  let filterScaleWrites = 0;
  const rafs = new Map();
  const timers = new Map();
  const skips = [];
  let bubbleTaps = 0;
  let mode = opts.mode || 'pill';
  let reducedMotion = Boolean(opts.reducedMotion);

  const stageEl = makeEl('div');
  stageEl.getBoundingClientRect = () => ({ left: 0, top: 0, width: 410, height: 110 });
  const shellEl = makeEl('div');
  const svgEl = makeEl('svg');
  const rippleGroupEl = makeEl('g');
  const prismSweepEl = makeEl('div');
  const internalWave1El = makeEl('div');
  const internalWave2El = makeEl('div');
  const blobs = [makeEl('div'), makeEl('div'), makeEl('div')];
  const warpTurbulenceEl = makeEl('feTurbulence');
  const warpDisplacementEl = makeEl('feDisplacementMap', {
    onSetAttribute(_tag, key) {
      if (key === 'scale') filterScaleWrites++;
    },
  });
  const cardTrackRow = makeEl('div');
  const pillCoverWrap = makeEl('div');
  const pillText = makeEl('div');
  const bubbleCover = makeEl('img');
  const bubbleCoverFallback = makeEl('div');

  const context = {
    console,
    Math,
    Date: { now: () => now },
    performance: { now: () => now },
    window: {},
    document: {
      documentElement: {},
      createElementNS: (_ns, tag) => makeEl(tag),
    },
    getComputedStyle: () => ({
      getPropertyValue(name) {
        if (name === '--accent-1') return '#38bdf8';
        if (name === '--accent-2') return '#818cf8';
        if (name === '--accent-3-rgb') return '244, 114, 182';
        return '';
      },
    }),
    requestAnimationFrame(cb) {
      const id = nextRafId++;
      rafs.set(id, cb);
      return id;
    },
    cancelAnimationFrame(id) {
      rafs.delete(id);
    },
    setTimeout(cb, delay) {
      const id = nextTimerId++;
      timers.set(id, { cb, at: now + (delay || 0) });
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
  };

  vm.runInNewContext(fs.readFileSync(path.join(sourceRoot, 'frontend/shake.js'), 'utf8'), context);

  const ctrl = context.window.LuminaShake.createShakeController({
    stageEl,
    shellEl,
    svgEl,
    rippleGroupEl,
    prismSweepEl,
    internalWave1El,
    internalWave2El,
    blobs,
    warpTurbulenceEl,
    warpDisplacementEl,
    getMode: () => mode,
    getEdge: () => 'right',
    canShake: () => true,
    isReducedMotion: () => reducedMotion,
    onSkip: (payload) => skips.push(payload),
    onBubbleTap: () => { bubbleTaps++; },
    getTrackTargets: () => ({
      cardNodes: [cardTrackRow],
      pillNodes: [pillCoverWrap, pillText],
      bubbleNodes: [bubbleCover, bubbleCoverFallback],
    }),
  });

  function flushTimers() {
    for (const [id, t] of [...timers.entries()]) {
      if (t.at <= now) {
        timers.delete(id);
        t.cb();
      }
    }
  }

  function advance(ms, stepMs = 16) {
    const end = now + ms;
    while (now < end) {
      now = Math.min(end, now + stepMs);
      flushTimers();
      const pending = [...rafs.values()];
      rafs.clear();
      pending.forEach((cb) => cb(now));
    }
  }

  function pointerEvent(x, y, selectorMatch = false) {
    return {
      button: 0,
      pointerId: 1,
      clientX: x,
      clientY: y,
      target: { closest: () => (selectorMatch ? {} : null) },
    };
  }

  function swipe(dx, dy) {
    const startX = 120;
    const startY = 40;
    shellEl.dispatch('pointerdown', pointerEvent(startX, startY));
    shellEl.dispatch('pointermove', pointerEvent(startX + dx * 0.5, startY + dy * 0.5));
    shellEl.dispatch('pointermove', pointerEvent(startX + dx, startY + dy));
    shellEl.dispatch('pointerup', pointerEvent(startX + dx, startY + dy));
  }

  return {
    ctrl,
    shellEl,
    rippleGroupEl,
    warpDisplacementEl,
    prismSweepEl,
    skips,
    getBubbleTaps: () => bubbleTaps,
    getPendingRafs: () => rafs.size,
    getFilterScaleWrites: () => filterScaleWrites,
    resetFilterScaleWrites: () => { filterScaleWrites = 0; },
    setMode: (m) => { mode = m; },
    setReducedMotion: (v) => { reducedMotion = v; },
    advance,
    pointerEvent,
    swipe,
  };
}

test('clicks on buttons or drag handles do not activate shake', () => {
  const h = createHarness();
  h.shellEl.dispatch('pointerdown', h.pointerEvent(100, 40, true));
  h.shellEl.dispatch('pointermove', h.pointerEvent(160, 40, true));
  h.shellEl.dispatch('pointerup', h.pointerEvent(160, 40, true));
  assert.equal(h.skips.length, 0);
  assert.equal(h.ctrl.isActive(), false);
  assert.equal(h.shellEl.classList.has('is-shaking'), false);
});

test('left, up-left, and down-left swipes switch to previous track', () => {
  const vectors = [
    [-40, 0],
    [-40, -35],
    [-40, 35],
  ];
  for (const [dx, dy] of vectors) {
    const h = createHarness();
    h.swipe(dx, dy);
    assert.equal(h.skips.length, 1, `expected skip for (${dx}, ${dy})`);
    assert.equal(h.skips[0].step, -1);
    assert.equal(h.skips[0].direction, -1);
  }
});

test('right, up-right, and down-right swipes switch to next track', () => {
  const vectors = [
    [40, 0],
    [40, -35],
    [40, 35],
  ];
  for (const [dx, dy] of vectors) {
    const h = createHarness();
    h.swipe(dx, dy);
    assert.equal(h.skips.length, 1, `expected skip for (${dx}, ${dy})`);
    assert.equal(h.skips[0].step, 1);
    assert.equal(h.skips[0].direction, 1);
  }
});

test('pure vertical drag and tiny jitter do not trigger onSkip', () => {
  const h = createHarness();
  h.swipe(0, 60);
  assert.equal(h.skips.length, 0);

  h.swipe(5, -3);
  assert.equal(h.skips.length, 0);
});

test('cooldown (650ms) and click suppression work properly', () => {
  const h = createHarness();
  h.swipe(45, 0);
  assert.equal(h.skips.length, 1);
  assert.equal(h.ctrl.shouldSuppressClick(), true);

  // Immediately swiping again is blocked by cooldown
  h.swipe(-45, 0);
  assert.equal(h.skips.length, 1);

  // After cooldown, trigger succeeds again
  h.advance(700);
  assert.equal(h.ctrl.triggerShakeNext({ direction: -1, power: 1.0, step: -1 }), true);
  assert.equal(h.skips.length, 2);
  assert.equal(h.skips[1].step, -1);
});

test('spring physics settles, hides pooled SVG ripples, and halts rAF loop', () => {
  const h = createHarness();
  assert.equal(h.ctrl.triggerShakeNext({ direction: 1, power: 1.0, force: true }), true);
  h.advance(16);
  assert.ok(h.shellEl.classList.has('is-shaking'));
  assert.ok(h.shellEl.style.filter.includes('liquid-glass-warp'));
  assert.ok(h.rippleGroupEl.children.length === 4);

  h.advance(3000);
  assert.equal(h.shellEl.style.transform, '');
  assert.equal(h.shellEl.style.filter, '');
  assert.equal(h.shellEl.classList.has('is-shaking'), false);
  assert.equal(h.warpDisplacementEl.getAttribute('scale'), '0');
  assert.equal(h.ctrl.getActiveRippleCount(), 0);
  for (const child of h.rippleGroupEl.children) {
    assert.equal(child.style.display, 'none');
  }
  assert.equal(h.getPendingRafs(), 0);
  assert.equal(h.ctrl.isActive(), false);
});

test('60fps pacing and 30fps filter throttle limit redundant work on 120Hz frames', () => {
  const h = createHarness();
  h.resetFilterScaleWrites();
  h.ctrl.triggerShakeNext({ direction: 1, power: 1.0, force: true });
  // Simulate 240ms at 120Hz (~30 frames at 8ms)
  h.advance(240, 8);
  const writes = h.getFilterScaleWrites();
  // At 30fps throttle, 240ms should write at most ~9 filter updates instead of ~30
  assert.ok(writes >= 4 && writes <= 10, `expected throttled filter writes, got ${writes}`);
});

test('reducedMotion skips track without warp filter or ripples', () => {
  const h = createHarness({ reducedMotion: true });
  assert.equal(h.ctrl.triggerShakeNext({ direction: -1, power: 1.0, step: -1, force: true }), true);
  assert.equal(h.skips.length, 1);
  assert.equal(h.skips[0].step, -1);
  h.advance(500);
  assert.equal(h.shellEl.style.filter, '');
  assert.equal(h.ctrl.getActiveRippleCount(), 0);
  assert.equal(h.getPendingRafs(), 0);
});

test('small tap in bubble mode fires onBubbleTap without skipping', () => {
  const h = createHarness({ mode: 'bubble' });
  h.shellEl.dispatch('pointerdown', h.pointerEvent(30, 30));
  h.shellEl.dispatch('pointerup', h.pointerEvent(31, 30));
  assert.equal(h.getBubbleTaps(), 1);
  assert.equal(h.skips.length, 0);
});
