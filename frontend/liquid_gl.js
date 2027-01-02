/**
 * Transparent WebGL2 SDF Liquid Glass Background Engine.
 *
 * Adapted from the reference Liquid Glass shader (domain-warped liquid height field,
 * RGB chromatic dispersion, dual Blinn-Phong specular highlights, Fresnel rim,
 * frosted micro-sheen, and ACES filmic tone mapping) with rounded-rect SDF alpha masking
 * for the frameless Windows floating window.
 */
(function () {
  const VS_SRC = `#version 300 es
    in vec2 a_position;
    out vec2 v_uv;
    void main() {
      v_uv = a_position * 0.5 + 0.5;
      gl_Position = vec4(a_position, 0.0, 1.0);
    }
  `;

  const FS_SRC = `#version 300 es
    precision highp float;

    in vec2 v_uv;
    out vec4 fragColor;

    uniform vec2 u_resolution;
    uniform float u_time;
    uniform vec2 u_mouse;
    uniform vec4 u_rect;        // center.xy, halfSize.xy in px
    uniform float u_radius;     // corner radius in px
    uniform float u_glassAlpha;
    uniform float u_refract;
    uniform float u_dispersion;
    uniform float u_gloss;
    uniform float u_frost;

    uniform vec3 u_colorBase;
    uniform vec3 u_colorPrimary;
    uniform vec3 u_colorSecondary;
    uniform vec3 u_colorAccent;

    float sdRoundedBox(vec2 p, vec2 b, float r) {
      vec2 q = abs(p) - b + r;
      return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
    }

    float hash21(vec2 p) {
      p = fract(p * vec2(234.34, 435.345));
      p += dot(p, p + 34.23);
      return fract(p.x * p.y);
    }

    float valueNoise(vec2 p) {
      vec2 i = floor(p);
      vec2 f = fract(p);
      vec2 u = f * f * (3.0 - 2.0 * f);
      float a = hash21(i);
      float b = hash21(i + vec2(1.0, 0.0));
      float c = hash21(i + vec2(0.0, 1.0));
      float d = hash21(i + vec2(1.0, 1.0));
      return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
    }

    mat2 rot2d(float a) {
      float s = sin(a), c = cos(a);
      return mat2(c, -s, s, c);
    }

    float liquidHeight(vec2 p, float t) {
      vec2 m = (u_mouse - 0.5) * 0.6;
      p += m * exp(-length(p - m) * 1.4) * 0.25;

      vec2 q = p * 1.35;
      q += 0.35 * vec2(
        sin(q.y * 1.8 + t * 0.75) + cos(q.x * 1.3 - t * 0.55),
        cos(q.x * 1.9 - t * 0.65) + sin(q.y * 1.4 + t * 0.80)
      );

      vec2 r = q * rot2d(0.55);
      r += 0.28 * vec2(
        sin(r.y * 2.4 - t * 0.9 + q.x),
        cos(r.x * 2.2 + t * 0.85 - q.y)
      );

      float wave1 = sin(q.x * 2.1 + q.y * 1.6 + t * 0.7) * 0.5 + 0.5;
      float wave2 = cos(r.x * 2.6 - r.y * 2.1 - t * 0.85) * 0.5 + 0.5;
      float n = valueNoise(r * 1.6 + t * 0.25);

      float h = wave1 * 0.45 + wave2 * 0.35 + n * 0.20;
      return smoothstep(0.05, 0.95, h);
    }

    vec3 sampleNeonField(vec2 p, float t) {
      vec2 warped = p;
      warped.x += 0.28 * sin(p.y * 2.3 + t * 0.65);
      warped.y += 0.28 * cos(p.x * 2.1 - t * 0.55);

      vec2 orb1 = vec2(sin(t * 0.52) * 0.55, cos(t * 0.41) * 0.42);
      vec2 orb2 = vec2(cos(t * 0.47 + 2.1) * 0.60, sin(t * 0.58 + 1.2) * 0.45);
      vec2 orb3 = vec2(sin(t * 0.35 + 4.0) * 0.45, cos(t * 0.62 + 3.0) * 0.35);

      float d1 = exp(-dot(warped - orb1, warped - orb1) * 2.4);
      float d2 = exp(-dot(warped - orb2, warped - orb2) * 2.2);
      float d3 = exp(-dot(warped - orb3, warped - orb3) * 3.0);

      float ribbon = sin(warped.x * 3.8 + warped.y * 2.6 + t * 0.9);
      ribbon = pow(1.0 - abs(ribbon), 5.0);

      vec3 col = u_colorBase;
      col += u_colorPrimary * (d1 * 1.35 + ribbon * 0.45);
      col += u_colorSecondary * (d2 * 1.30);
      col += u_colorAccent * (d3 * 1.10 + ribbon * 0.35);
      return col;
    }

    vec3 acesToneMap(vec3 x) {
      const float a = 2.51;
      const float b = 0.03;
      const float c = 2.43;
      const float d = 0.59;
      const float e = 0.14;
      return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
    }

    void main() {
      vec2 fragPx = vec2(v_uv.x * u_resolution.x, (1.0 - v_uv.y) * u_resolution.y);
      vec2 rel = fragPx - u_rect.xy;
      float d = sdRoundedBox(rel, u_rect.zw, u_radius);
      float edgeAA = smoothstep(0.9, -0.9, d);
      if (edgeAA <= 0.001) {
        fragColor = vec4(0.0, 0.0, 0.0, 0.0);
        return;
      }

      vec2 uv = v_uv;
      vec2 p = (gl_FragCoord.xy - 0.5 * u_resolution.xy) / max(1.0, min(u_resolution.x, u_resolution.y));
      float t = u_time;

      float eps = 0.008;
      float hC = liquidHeight(p, t);
      float hX = liquidHeight(p + vec2(eps, 0.0), t);
      float hY = liquidHeight(p + vec2(0.0, eps), t);

      vec3 normal = normalize(vec3((hC - hX) / eps * 0.55 * u_refract, (hC - hY) / eps * 0.55 * u_refract, 1.0));
      vec3 viewDir = vec3(0.0, 0.0, 1.0);

      float frostNoise = (hash21(gl_FragCoord.xy + fract(t) * 10.0) - 0.5) * 0.018 * u_frost;
      vec2 refractOffset = normal.xy * (0.38 * u_refract) + vec2(frostNoise);

      float disp = 0.048 * u_dispersion;
      vec3 colR = sampleNeonField(p + refractOffset * (1.0 + disp), t);
      vec3 colG = sampleNeonField(p + refractOffset, t);
      vec3 colB = sampleNeonField(p + refractOffset * (1.0 - disp), t);

      vec3 refractedColor = vec3(colR.r, colG.g, colB.b);

      vec3 frostedLayer = mix(refractedColor, (u_colorPrimary + u_colorSecondary) * 0.35 + vec3(0.18), u_frost * 0.42);
      vec3 color = mix(refractedColor, frostedLayer, u_frost * 0.65);

      vec2 mouseLight = (u_mouse - 0.5) * 1.4;
      vec3 lightDir1 = normalize(vec3(-0.65 + mouseLight.x * 0.4, 0.75 + mouseLight.y * 0.4, 1.1));
      vec3 lightDir2 = normalize(vec3(0.75 - mouseLight.x * 0.3, -0.55, 0.85));

      vec3 halfVec1 = normalize(lightDir1 + viewDir);
      vec3 halfVec2 = normalize(lightDir2 + viewDir);

      float specSharp1 = pow(max(dot(normal, halfVec1), 0.0), 110.0);
      float specSoft1  = pow(max(dot(normal, halfVec1), 0.0), 18.0);
      float specSharp2 = pow(max(dot(normal, halfVec2), 0.0), 75.0);

      float fresnel = pow(1.0 - max(dot(normal, viewDir), 0.0), 3.2);

      color += vec3(1.0, 0.99, 1.0) * specSharp1 * 1.25 * u_gloss;
      color += mix(u_colorPrimary, vec3(1.0), 0.55) * specSoft1 * 0.38 * u_gloss;
      color += mix(u_colorSecondary, u_colorAccent, 0.5) * specSharp2 * 0.85 * u_gloss;
      color += mix(u_colorPrimary, u_colorSecondary, hC) * fresnel * 0.95 * u_gloss;

      float depthShade = mix(0.72, 1.18, hC);
      color *= depthShade;

      vec2 edgeDist = abs(uv - 0.5) * 2.0;
      float rimGlow = pow(max(edgeDist.x, edgeDist.y), 6.0);
      color += mix(u_colorPrimary, vec3(1.0), 0.65) * rimGlow * 0.18;

      color = acesToneMap(color);
      color = pow(color, vec3(0.95));

      float baseAlpha = clamp(u_glassAlpha, 0.0, 1.0);
      float specBoost = (specSharp1 * 0.25 + fresnel * 0.18) * u_gloss * (1.0 - baseAlpha) * smoothstep(0.0, 0.15, baseAlpha);
      float alpha = clamp(baseAlpha + specBoost, 0.0, 1.0);
      fragColor = vec4(color * alpha * edgeAA, alpha * edgeAA);
    }
  `;

  const PLASMA_PALETTE = {
    base: [0.08, 0.02, 0.08],
    primary: [1.00, 0.22, 0.58],
    secondary: [1.00, 0.62, 0.12],
    accent: [0.48, 0.18, 1.00],
  };
  const COLOR_KEYS = Object.keys(PLASMA_PALETTE);
  const COLOR_LOCATIONS = {
    base: "u_colorBase",
    primary: "u_colorPrimary",
    secondary: "u_colorSecondary",
    accent: "u_colorAccent",
  };
  const SCALAR_LOCATIONS = {
    simTime: "u_time",
    _radius: "u_radius",
    glassAlpha: "u_glassAlpha",
    refract: "u_refract",
    dispersion: "u_dispersion",
    gloss: "u_gloss",
    frost: "u_frost",
  };
  const SCALAR_UNIFORMS = Object.keys(SCALAR_LOCATIONS);

  function compileShader(gl, type, src) {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      console.warn("Shader error:", gl.getShaderInfoLog(sh));
      gl.deleteShader(sh);
      return null;
    }
    return sh;
  }

  function cloneVec3(arr, fallback) {
    if (Array.isArray(arr) && arr.length >= 3) {
      return [Number(arr[0]) || 0, Number(arr[1]) || 0, Number(arr[2]) || 0];
    }
    return [...fallback];
  }

  function lerpVec3(cur, tgt, factor) {
    for (let i = 0; i < 3; i++) {
      cur[i] += (tgt[i] - cur[i]) * factor;
    }
  }

  class LiquidGL {
    constructor(canvas, shellEl, options = {}) {
      this.canvas = canvas;
      this.shellEl = shellEl;
      this.gl = null;
      this.prog = null;
      this.loc = {};

      // Liquid Glass shader parameters
      this.glassAlpha = 0.78;
      this.speed = 0.55;
      this.refract = 0.65;
      this.dispersion = 0.80;
      this.gloss = 1.15;
      this.frost = 0.28;
      this.liquidDynamic = true;
      this.mode = "pill";
      this.isPlaying = false;

      // Color interpolation (current -> target)
      this.currentColors = {
        base: [...PLASMA_PALETTE.base],
        primary: [...PLASMA_PALETTE.primary],
        secondary: [...PLASMA_PALETTE.secondary],
        accent: [...PLASMA_PALETTE.accent],
      };
      this.targetColors = {
        base: [...PLASMA_PALETTE.base],
        primary: [...PLASMA_PALETTE.primary],
        secondary: [...PLASMA_PALETTE.secondary],
        accent: [...PLASMA_PALETTE.accent],
      };

      this.mouseX = 0.5;
      this.mouseY = 0.5;
      this.targetMouseX = 0.5;
      this.targetMouseY = 0.5;
      this.simTime = 0;
      this.lastTime = performance.now();
      this._rafPending = false;
      this._frameId = null;
      this._visible = true;
      this.paused = Boolean(options && options.startPaused);
      this.reducedMotion = false;
      this._contextLost = false;
      this._geometryDirty = true;
      this._dpr = 1;
      this._radius = 26;
      this._transitionUntil = 0;

      this.onShellRect = null;
      this._lastClipSentAt = 0;
      this._lastClipRect = { x: -9999, y: -9999, w: 0, h: 0 };
      this._onFrame = (t) => {
        this._frameId = null;
        this._rafPending = false;
        if (this._visible && !this.paused && !this._contextLost) this._frame(t);
      };

      this._init();
      this._bindResize();
      this._bindContextEvents();
      if (!this.paused) this._requestFrame();
    }

    _init() {
      const gl = this.canvas.getContext("webgl2", {
        antialias: true,
        alpha: true,
        premultipliedAlpha: true,
        powerPreference: "high-performance",
      });
      if (!gl) return;
      const vs = compileShader(gl, gl.VERTEX_SHADER, VS_SRC);
      const fs = compileShader(gl, gl.FRAGMENT_SHADER, FS_SRC);
      if (!vs || !fs) {
        if (vs) gl.deleteShader(vs);
        if (fs) gl.deleteShader(fs);
        return;
      }

      const prog = gl.createProgram();
      gl.attachShader(prog, vs);
      gl.attachShader(prog, fs);
      gl.linkProgram(prog);
      gl.detachShader(prog, vs);
      gl.detachShader(prog, fs);
      gl.deleteShader(vs);
      gl.deleteShader(fs);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
        gl.deleteProgram(prog);
        return;
      }

      const buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
      const posLoc = gl.getAttribLocation(prog, "a_position");
      gl.enableVertexAttribArray(posLoc);
      gl.vertexAttribPointer(posLoc, 2, gl.FLOAT, false, 0, 0);
      gl.clearColor(0, 0, 0, 0);

      this.gl = gl;
      this.prog = prog;
      // Uniforms belong to this program and must be uploaded again after context restoration.
      this._uniformValues = { base: [], primary: [], secondary: [], accent: [] };
      gl.useProgram(prog);
      [
        "u_resolution", "u_time", "u_mouse", "u_rect", "u_radius",
        "u_glassAlpha", "u_refract", "u_dispersion", "u_gloss", "u_frost",
        "u_colorBase", "u_colorPrimary", "u_colorSecondary", "u_colorAccent",
      ].forEach((name) => {
        this.loc[name] = gl.getUniformLocation(prog, name);
      });
      this.resize();
    }

    _bindResize() {
      window.addEventListener("resize", () => this.invalidate());
      if (typeof ResizeObserver !== "undefined") {
        this._resizeObserver = new ResizeObserver(() => this.invalidate());
        this._resizeObserver.observe(this.shellEl);
      }
      this.shellEl.addEventListener("transitionend", (event) => {
        if (event.target === this.shellEl && event.propertyName === "border-radius") this.invalidate();
      });
    }

    _bindContextEvents() {
      if (!this.canvas) return;
      this.canvas.addEventListener("webglcontextlost", (e) => {
        e.preventDefault();
        this._contextLost = true;
        this.gl = null;
        this.prog = null;
        if (this._frameId !== null) cancelAnimationFrame(this._frameId);
        this._frameId = null;
        this._rafPending = false;
      });
      this.canvas.addEventListener("webglcontextrestored", () => {
        this.lastTime = performance.now();
        this._contextLost = false;
        this._init();
        this._requestFrame();
      });
    }

    _requestFrame() {
      if (this._rafPending || !this._visible || this.paused || this._contextLost) return;
      this._rafPending = true;
      this._frameId = requestAnimationFrame(this._onFrame);
    }

    setPaused(paused) {
      this.paused = Boolean(paused);
      if (this.paused) {
        if (this._frameId !== null) cancelAnimationFrame(this._frameId);
        this._frameId = null;
        this._rafPending = false;
        if (this.gl) this.gl.clear(this.gl.COLOR_BUFFER_BIT);
        return;
      }
      this.lastTime = performance.now();
      this.invalidate();
    }

    setVisible(visible) {
      this._visible = Boolean(visible);
      if (!this._visible) {
        if (this._frameId !== null) cancelAnimationFrame(this._frameId);
        this._frameId = null;
        this._rafPending = false;
        return;
      }
      this.lastTime = performance.now();
      this.invalidate();
    }

    invalidate(transitionMs = 0) {
      this._geometryDirty = true;
      this._transitionUntil = Math.max(this._transitionUntil, performance.now() + transitionMs);
      this._requestFrame();
    }

    resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(1, Math.floor((this.shellEl.offsetWidth || window.innerWidth) * dpr));
      const h = Math.max(1, Math.floor((this.shellEl.offsetHeight || window.innerHeight) * dpr));
      this._dpr = dpr;
      this._radius = Math.min(
        parseFloat(getComputedStyle(this.shellEl).borderRadius) || 26,
        Math.min(w / dpr, h / dpr) * 0.5
      ) * dpr;
      this._geometryDirty = false;
      if (this.canvas.width !== w || this.canvas.height !== h) {
        if (this.canvas.width !== w) this.canvas.width = w;
        if (this.canvas.height !== h) this.canvas.height = h;
        if (this.gl) this.gl.viewport(0, 0, w, h);
        this.invalidate();
      }
    }

    renderNow() {
      if (!this._visible || this.paused || this._contextLost) return;
      if (this._frameId !== null) {
        cancelAnimationFrame(this._frameId);
        this._frameId = null;
        this._rafPending = false;
      }
      this.lastTime = performance.now();
      this._frame(this.lastTime);
    }

    setPalette(palette, immediate = false) {
      if (!palette) return;
      const next = {
        base: cloneVec3(palette.base, PLASMA_PALETTE.base),
        primary: cloneVec3(palette.primary, PLASMA_PALETTE.primary),
        secondary: cloneVec3(palette.secondary, PLASMA_PALETTE.secondary),
        accent: cloneVec3(palette.accent, PLASMA_PALETTE.accent),
      };
      this.targetColors = next;
      if (immediate) {
        this.currentColors = {
          base: [...next.base],
          primary: [...next.primary],
          secondary: [...next.secondary],
          accent: [...next.accent],
        };
      }
      this.invalidate();
    }

    setParams(params) {
      if (!params) return;
      let changed = false;
      if (typeof params.liquidOpacity === "number" && this.glassAlpha !== params.liquidOpacity) {
        this.glassAlpha = Math.max(0, Math.min(1, params.liquidOpacity));
        changed = true;
      }
      if (typeof params.glassAlpha === "number" && this.glassAlpha !== params.glassAlpha) {
        this.glassAlpha = Math.max(0, Math.min(1, params.glassAlpha));
        changed = true;
      }
      if (typeof params.speed === "number" && this.speed !== params.speed) {
        this.speed = params.speed;
        changed = true;
      }
      if (typeof params.liquidSpeed === "number" && this.speed !== params.liquidSpeed) {
        this.speed = params.liquidSpeed;
        changed = true;
      }
      if (typeof params.refract === "number" && this.refract !== params.refract) {
        this.refract = params.refract;
        changed = true;
      }
      if (typeof params.dispersion === "number" && this.dispersion !== params.dispersion) {
        this.dispersion = params.dispersion;
        changed = true;
      }
      if (typeof params.gloss === "number" && this.gloss !== params.gloss) {
        this.gloss = params.gloss;
        changed = true;
      }
      if (typeof params.frost === "number" && this.frost !== params.frost) {
        this.frost = params.frost;
        changed = true;
      }
      if (typeof params.liquidDynamic === "boolean" && this.liquidDynamic !== params.liquidDynamic) {
        this.liquidDynamic = params.liquidDynamic;
        changed = true;
      }
      if (typeof params.paused === "boolean" && this.paused !== params.paused) {
        this.setPaused(params.paused);
      }
      if (typeof params.reducedMotion === "boolean" && this.reducedMotion !== params.reducedMotion) {
        this.reducedMotion = params.reducedMotion;
        if (this.reducedMotion) {
          this.mouseX = this.targetMouseX = 0.5;
          this.mouseY = this.targetMouseY = 0.5;
        }
        changed = true;
      }
      if (typeof params.mode === "string" && this.mode !== params.mode) {
        this.mode = params.mode;
        this._geometryDirty = true;
        this._transitionUntil = Math.max(this._transitionUntil, performance.now() + 350);
        changed = true;
      }
      if (typeof params.isPlaying === "boolean") this.isPlaying = params.isPlaying;
      if (changed) this._requestFrame();
    }

    setPointer(clientX, clientY) {
      const rect = this.shellEl.getBoundingClientRect();
      this.targetMouseX = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
      this.targetMouseY = Math.max(0, Math.min(1, (clientY - rect.top) / Math.max(1, rect.height)));
      if (Math.abs(this.targetMouseX - this.mouseX) > 0.0001 || Math.abs(this.targetMouseY - this.mouseY) > 0.0001) {
        this._requestFrame();
      }
    }

    resetPointer() {
      this.targetMouseX = 0.5;
      this.targetMouseY = 0.5;
      this._requestFrame();
    }

    _uploadUniforms(gl) {
      const values = this._uniformValues;
      const { width, height } = this.canvas;
      if (values.width !== width || values.height !== height) {
        gl.uniform2f(this.loc.u_resolution, width, height);
        gl.uniform4f(this.loc.u_rect, width * 0.5, height * 0.5, width * 0.5, height * 0.5);
        values.width = width;
        values.height = height;
      }
      if (values.mouseX !== this.mouseX || values.mouseY !== this.mouseY) {
        gl.uniform2f(this.loc.u_mouse, this.mouseX, 1.0 - this.mouseY);
        values.mouseX = this.mouseX;
        values.mouseY = this.mouseY;
      }
      for (const key of SCALAR_UNIFORMS) {
        const value = this[key];
        if (values[key] !== value) {
          gl.uniform1f(this.loc[SCALAR_LOCATIONS[key]], value);
          values[key] = value;
        }
      }
      for (const key of COLOR_KEYS) {
        const color = this.currentColors[key];
        const uploaded = values[key];
        if (uploaded[0] !== color[0] || uploaded[1] !== color[1] || uploaded[2] !== color[2]) {
          gl.uniform3fv(this.loc[COLOR_LOCATIONS[key]], color);
          uploaded[0] = color[0];
          uploaded[1] = color[1];
          uploaded[2] = color[2];
        }
      }
    }

    _frame(now) {
      if (this.paused) return;
      const dt = Math.min(0.05, Math.max(0.001, (now - this.lastTime) / 1000));
      this.lastTime = now;

      if (this.liquidDynamic && !this.reducedMotion) {
        this.simTime += dt * this.speed;
      }

      if (this.reducedMotion) {
        this.mouseX = 0.5;
        this.mouseY = 0.5;
        this.targetMouseX = 0.5;
        this.targetMouseY = 0.5;
      } else {
        const mLerp = 1.0 - Math.exp(-dt * 4.5);
        this.mouseX += (this.targetMouseX - this.mouseX) * mLerp;
        this.mouseY += (this.targetMouseY - this.mouseY) * mLerp;
      }

      const cLerp = this.reducedMotion ? 1.0 : (1.0 - Math.exp(-dt * 3.0));
      lerpVec3(this.currentColors.base, this.targetColors.base, cLerp);
      lerpVec3(this.currentColors.primary, this.targetColors.primary, cLerp);
      lerpVec3(this.currentColors.secondary, this.targetColors.secondary, cLerp);
      lerpVec3(this.currentColors.accent, this.targetColors.accent, cLerp);

      if (this.gl && this.prog) {
        if (this._geometryDirty || now < this._transitionUntil || this._dpr !== Math.min(window.devicePixelRatio || 1, 2)) {
          this.resize();
        }
      }

      // Notify backend Composition backdrop clip rect (~25Hz stationary, ~60Hz during morph)
      const clipInterval = now < this._transitionUntil ? 16 : 40;
      if (typeof this.onShellRect === "function" && now - this._lastClipSentAt >= clipInterval) {
        this._lastClipSentAt = now;
        const bRect = this.shellEl.getBoundingClientRect();
        const liveRadius = this._radius / Math.max(1, this._dpr);
        const moved =
          Math.abs(bRect.left - this._lastClipRect.x) >= 0.75 ||
          Math.abs(bRect.top - this._lastClipRect.y) >= 0.75 ||
          Math.abs(bRect.width - this._lastClipRect.w) >= 0.75 ||
          Math.abs(bRect.height - this._lastClipRect.h) >= 0.75 ||
          Math.abs(liveRadius - (this._lastClipRect.r || 0)) >= 0.5;
        if (moved && bRect.width > 4 && bRect.height > 4) {
          this._lastClipRect = { x: bRect.left, y: bRect.top, w: bRect.width, h: bRect.height, r: liveRadius };
          this.onShellRect(bRect.left, bRect.top, bRect.width, bRect.height, liveRadius);
        }
      }

      if (this.gl && this.prog) {
        const gl = this.gl;
        if (this.glassAlpha <= 0.001) {
          gl.clear(gl.COLOR_BUFFER_BIT);
        } else {
          gl.clear(gl.COLOR_BUFFER_BIT);
          this._uploadUniforms(gl);
          gl.drawArrays(gl.TRIANGLES, 0, 6);
        }
      }

      if (this.reducedMotion) return;
      const mouseMoving =
        Math.abs(this.targetMouseX - this.mouseX) > 0.0001 ||
        Math.abs(this.targetMouseY - this.mouseY) > 0.0001;
      const colorsMoving = COLOR_KEYS.some((key) =>
        this.currentColors[key].some((value, index) => Math.abs(value - this.targetColors[key][index]) > 0.0001)
      );
      if ((this.liquidDynamic && this.glassAlpha > 0.001) || mouseMoving || colorsMoving || now < this._transitionUntil) {
        this._requestFrame();
      }
    }
  }

  LiquidGL.PLASMA_PALETTE = PLASMA_PALETTE;
  window.LiquidGL = LiquidGL;
})();
