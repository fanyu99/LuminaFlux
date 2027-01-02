// Deterministic scheduler checks; real WebView2 measurements are in compare.py.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');
const sourceRoot = fs.existsSync(path.join(__dirname, 'optimized/main.py'))
  ? path.join(__dirname, 'optimized') : path.join(__dirname, '..');

function renderer() {
  let now = 0;
  let nextId = 1;
  let draws = 0;
  let rectReads = 0;
  let styleReads = 0;
  const uniforms = new Map();
  const frames = new Map();
  const events = {};
  const shell = {
    offsetWidth: 362, offsetHeight: 54,
    addEventListener(name, callback) { events[name] = callback; },
    getBoundingClientRect() { rectReads++; return { left: 20, top: 20, width: 362, height: 54 }; },
  };
  const gl = new Proxy({}, {
    get(target, key) {
      if (key === 'getShaderParameter' || key === 'getProgramParameter') return () => true;
      if (key === 'getUniformLocation') return (_program, name) => name;
      if (String(key).startsWith('uniform')) {
        return (name, ...values) => {
          const writes = uniforms.get(name) || [];
          writes.push(Array.isArray(values[0]) ? Array.from(values[0]) : values);
          uniforms.set(name, writes);
        };
      }
      if (key === 'drawArrays') return () => draws++;
      if (String(key).startsWith('create')) return () => ({});
      return () => 1;
    },
  });
  const canvas = {
    width: 0, height: 0,
    getContext: () => gl,
    addEventListener(name, callback) { events[name] = callback; },
  };
  const context = {
    console, Float32Array,
    performance: { now: () => now },
    window: { devicePixelRatio: 1, innerWidth: 402, innerHeight: 94, addEventListener() {} },
    getComputedStyle() { styleReads++; return { borderRadius: '27px' }; },
    requestAnimationFrame(callback) { const id = nextId++; frames.set(id, callback); return id; },
    cancelAnimationFrame(id) { frames.delete(id); },
  };
  vm.runInNewContext(fs.readFileSync(path.join(sourceRoot, 'frontend/liquid_gl.js'), 'utf8'), context);
  const liquid = new context.window.LiquidGL(canvas, shell);
  return {
    liquid, events, shell, uniforms,
    advance(milliseconds, hz = 120) {
      const end = now + milliseconds;
      while (now + 1000 / hz <= end + 0.001) {
        now += 1000 / hz;
        const pending = [...frames.values()];
        frames.clear();
        pending.forEach(callback => callback(now));
      }
    },
    metrics: () => ({ draws, rectReads, styleReads, pending: frames.size }),
  };
}

test('visible dynamics retain a draw on every 120 Hz frame while paused', () => {
  const r = renderer();
  r.liquid.setParams({ isPlaying: false });
  r.advance(1000);
  assert.equal(r.metrics().draws, 120);
  assert.ok(r.metrics().styleReads <= 3);
});

test('stationary WebGL uniforms upload once while time and drawing retain 120 Hz', () => {
  const r = renderer();
  r.advance(1000);
  assert.equal(r.metrics().draws, 120);
  assert.equal(r.uniforms.size, 14);
  for (const [name, writes] of r.uniforms) {
    assert.equal(writes.length, name === 'u_time' ? 120 : 1, name);
  }

  r.shell.offsetWidth = 400;
  r.liquid.invalidate();
  r.liquid.setPointer(80, 40);
  r.liquid.setParams({ gloss: 0.5 });
  r.liquid.setPalette({ base: [0.2, 0.3, 0.4] }, true);
  r.advance(1000 / 120);
  assert.deepEqual(r.uniforms.get('u_resolution').at(-1), [400, 54]);
  assert.equal(r.uniforms.get('u_mouse').length, 2);
  assert.deepEqual(r.uniforms.get('u_gloss').at(-1), [0.5]);
  assert.deepEqual(r.uniforms.get('u_colorBase').at(-1), [0.2, 0.3, 0.4]);
});

test('hidden renderer cancels pending work and resumes without catch-up', () => {
  const r = renderer();
  r.advance(100);
  r.liquid.setVisible(false);
  const before = r.metrics().draws;
  const time = r.liquid.simTime;
  r.advance(60000);
  assert.equal(r.metrics().draws, before);
  assert.equal(r.metrics().pending, 0);
  r.liquid.setVisible(true);
  r.advance(1000 / 120);
  assert.equal(r.metrics().draws, before + 1);
  assert.ok(r.liquid.simTime - time < 0.02);
});

test('stationary backdrop checks keep the existing 25 Hz ceiling', () => {
  const r = renderer();
  r.liquid.onShellRect = () => {};
  r.advance(1000);
  assert.ok(r.metrics().rectReads >= 19 && r.metrics().rectReads <= 25);
});

test('mode transitions continue reading radius until settled', () => {
  const r = renderer();
  r.advance(1000);
  const before = r.metrics().styleReads;
  r.liquid.setParams({ mode: 'expanded' });
  r.advance(400);
  assert.ok(r.metrics().styleReads - before > 30);
  const settled = r.metrics().styleReads;
  r.advance(1000);
  assert.equal(r.metrics().styleReads, settled);
});

test('WebGL context loss stops drawing until restoration', () => {
  const r = renderer();
  r.advance(100);
  r.events.webglcontextlost({ preventDefault() {} });
  const before = r.metrics().draws;
  r.advance(1000);
  assert.equal(r.metrics().draws, before);
  r.uniforms.clear();
  r.events.webglcontextrestored();
  r.advance(100);
  assert.ok(r.metrics().draws > before);
  assert.equal(r.uniforms.size, 14);
});

test('paused renderer cancels frames and clears canvas until resumed', () => {
  const r = renderer();
  r.advance(100);
  r.liquid.setPaused(true);
  const before = r.metrics().draws;
  r.advance(5000);
  assert.equal(r.metrics().draws, before);
  assert.equal(r.metrics().pending, 0);
  r.liquid.setPaused(false);
  r.advance(1000 / 120);
  assert.equal(r.metrics().draws, before + 1);
});

test('reducedMotion renders a single static frame and halts loop', () => {
  const r = renderer();
  r.liquid.setParams({ reducedMotion: true });
  const beforeTime = r.liquid.simTime;
  r.advance(1000 / 120);
  const afterOneFrame = r.metrics().draws;
  assert.equal(r.liquid.simTime, beforeTime);
  r.advance(5000);
  assert.equal(r.metrics().draws, afterOneFrame);
  assert.equal(r.metrics().pending, 0);
});
