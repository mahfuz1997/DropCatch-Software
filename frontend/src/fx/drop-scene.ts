import * as THREE from "three";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";

/** One name in the scene. `free` names float on the water, the others hang above it, `lift` (0-1) says how high. */
export type Orb = { name: string; score: number; free: boolean; lift: number };
type Body = Orb & { x: number; z: number; y: number; vy: number; ty: number; wait: number; size: number; seed: number; tear: number; hot: number; temp?: boolean; wet: boolean; color: THREE.Color };
type Opts = { labels?: HTMLElement[]; tip?: HTMLElement; onPick?: (name: string) => void; shift?: number; still?: boolean; rain?: number; onSlow?: () => void };

const MAX = 720, RIPPLES = 14, GOLDEN = Math.PI * (3 - Math.sqrt(5));

const dropVert = /* glsl */ `
attribute vec4 aAt; attribute vec3 aTone; attribute vec3 aForm; // form: teardrop, hot, seed
uniform float uTime, uMirror;
varying vec2 vUv; varying vec3 vTone; varying vec3 vForm; varying float vFog;
void main() {
  vec3 c = aAt.xyz; float s = aAt.w;
  if (uMirror > 0.5) { c.y = -c.y; c.x += sin(c.y * 5.0 + uTime * 2.0 + aForm.z) * 0.05 * -c.y * 0.35; }
  vec4 mv = modelViewMatrix * vec4(c, 1.0);
  vUv = position.xy * 1.15;
  mv.xy += position.xy * 1.15 * s * vec2(1.0, 1.0 + aForm.x * 0.35);
  if (uMirror > 0.5) vUv.y = -vUv.y;
  vTone = aTone; vForm = aForm; vFog = smoothstep(16.0, 34.0, -mv.z);
  gl_Position = projectionMatrix * mv;
}`;
const dropFrag = /* glsl */ `
precision highp float;
uniform vec3 uBg; uniform float uMirror, uDark;
varying vec2 vUv; varying vec3 vTone; varying vec3 vForm; varying float vFog;
void main() {
  float y = clamp(vUv.y, -1.0, 1.0), t = acos(y);
  float w = mix(sqrt(max(0.0, 1.0 - y * y)), sin(t) * pow(sin(t * 0.5), 1.4) * 1.25, vForm.x);
  float edge = min(w - abs(vUv.x), 1.0 - abs(vUv.y)) / max(fwidth(vUv.x), 1e-4);
  if (edge < 0.0) discard;
  float nx = vUv.x / max(w, 1e-3), nz = sqrt(max(0.0, 1.0 - nx * nx) * max(0.05, 1.0 - y * y * 0.85));
  vec3 n = normalize(vec3(nx, y * 0.9, nz + 0.05));
  float rim = pow(1.0 - n.z, 2.2);
  float glow = smoothstep(0.9, -0.9, y) * smoothstep(1.0, 0.1, abs(nx));     // light gathered at the bottom of the drop
  float spec = smoothstep(0.955, 0.985, dot(n, normalize(vec3(-0.45, 0.62, 0.65))));
  vec3 col;
  if (uDark > 0.5) col = mix(uBg * 1.5, vTone, 0.20) + vTone * (rim * 1.05 + glow * 0.55 + vForm.y * 0.8) + spec * 0.95;
  else col = mix(mix(mix(uBg, vTone, 0.62 + 0.3 * vForm.y), vTone * 0.72, min(rim, 1.0) * 0.85), vec3(1.0), clamp(glow * 0.5 + spec, 0.0, 1.0)); // coloured glass in daylight
  col = mix(col, uBg, vFog);
  if (uMirror > 0.5) col = mix(uBg, col, 0.62);
  gl_FragColor = vec4(col, clamp(edge, 0.0, 1.0));
}`;
const waterVert = /* glsl */ `
varying vec3 vP; void main() { vP = position; gl_Position = projectionMatrix * viewMatrix * vec4(position, 1.0); }`;
const waterFrag = /* glsl */ `
precision highp float;
uniform float uTime, uDark; uniform vec3 uBg, uTone; uniform vec4 uRip[${RIPPLES}];
varying vec3 vP;
void main() {
  vec2 p = vP.xz, g = vec2(0.0); float crest = 0.0;
  for (int i = 0; i < 5; i++) {                        // the slow swell
    float f = float(i), a = f * 2.399 + 0.5, k = 0.55 + f * 0.62; vec2 d = vec2(cos(a), sin(a));
    g += d * cos(dot(p, d) * k + uTime * (0.35 + f * 0.16)) * 0.026 / (1.0 + f * 0.25);
  }
  for (int i = 0; i < ${RIPPLES}; i++) {                // rings spreading from each landing
    vec4 r = uRip[i]; if (r.w <= 0.0) continue;
    float t = uTime - r.z; vec2 d = p - r.xy; float l = length(d) + 1e-3, e = l - t * 1.9;
    float env = r.w * exp(-e * e * 1.4) * exp(-t * 0.75);
    float s = cos(e * 7.0) * env; g += d / l * s * 0.55; crest += abs(s) * 0.8;
  }
  vec3 n = normalize(vec3(-g.x, 1.0, -g.y)), v = normalize(cameraPosition - vP);
  float fr = pow(1.0 - max(dot(v, n), 0.0), 3.0), far = length(p);
  vec3 l = normalize(vec3(0.25, 0.5, -1.0));
  float sun = pow(max(dot(reflect(-l, n), v), 0.0), 90.0);
  float pool = exp(-dot(p, p) * 0.018);
  vec3 col = mix(uBg, uTone, uDark > 0.5 ? 0.05 + 0.20 * pool : 0.05 + 0.16 * pool);
  col += uTone * fr * (uDark > 0.5 ? 0.34 : -0.10) + (uDark > 0.5 ? uTone * 0.6 + 0.4 : vec3(1.0)) * sun * 0.55;
  col += (uDark > 0.5 ? uTone : -(1.0 - uTone) * 0.5) * min(crest, 1.1) * 0.5;
  float fog = smoothstep(9.0, 30.0, far);
  gl_FragColor = vec4(mix(col, uBg, fog), mix(mix(0.58, 0.9, fr), 1.0, fog));
}`;

const probe = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
/** Any CSS colour of the theme as plain rgb. */
export function cssColor(name: string) {
  const el = document.createElement("i"); el.style.color = `var(${name})`; document.body.append(el);
  const c = getComputedStyle(el).color; el.remove();
  probe.canvas.width = probe.canvas.height = 1; probe.fillStyle = c; probe.fillRect(0, 0, 1, 1);
  const [r, g, b] = probe.getImageData(0, 0, 1, 1).data;
  return new THREE.Color().setRGB(r / 255, g / 255, b / 255, THREE.LinearSRGBColorSpace); // shaders write display values as they are
}

/** Names as drops over dark water. Best names in the middle, soonest to fall nearest the surface. */
export class DropScene {
  private gl: THREE.WebGLRenderer; private composer: EffectComposer; private bloom: UnrealBloomPass;
  private scene = new THREE.Scene(); private cam = new THREE.PerspectiveCamera(36, 1, 0.1, 80); private turn = new THREE.Group();
  private uni = { uTime: { value: 0 }, uBg: { value: new THREE.Color() }, uTone: { value: new THREE.Color() }, uDark: { value: 1 }, uRip: { value: Array.from({ length: RIPPLES }, () => new THREE.Vector4(0, 0, 0, 0)) } };
  private at = new THREE.InstancedBufferAttribute(new Float32Array(MAX * 4), 4); private tone = new THREE.InstancedBufferAttribute(new Float32Array(MAX * 3), 3); private form = new THREE.InstancedBufferAttribute(new Float32Array(MAX * 3), 3);
  private geo = new THREE.InstancedBufferGeometry(); private streak: THREE.LineSegments; private line: THREE.Line;
  private bodies: Body[] = []; private rip = 0; private raf = 0; private last = 0; private spin = 0; private vspin = 0.02; private seen = true;
  private mouse = { x: 0, y: 0, px: -1, py: -1, down: 0, moved: 0, lastX: 0 }; private hover: Body | null = null; private held: Body | null = null; private strikes = 0; private dive = 0; private diving = false;
  private ratio = Math.min(devicePixelRatio, 2); private slow: number[] = []; private dim = false; private dead = false; private picks = 0; private shown: (Body | null)[] = [];
  private tones = { free: new THREE.Color(), soon: new THREE.Color() }; private watch: ResizeObserver; private view: IntersectionObserver; private theme: MutationObserver;

  constructor(private canvas: HTMLCanvasElement, private o: Opts = {}) {
    const context = canvas.getContext("webgl2", { alpha: false, antialias: false, powerPreference: "high-performance" }); // opaque, or soft edges let the page shine through
    if (!context) throw new Error("no WebGL");
    this.gl = new THREE.WebGLRenderer({ canvas, context });
    this.gl.outputColorSpace = THREE.LinearSRGBColorSpace; // the shaders already speak in display colours
    this.composer = new EffectComposer(this.gl, new THREE.WebGLRenderTarget(4, 4, { samples: 4, type: THREE.HalfFloatType }));
    this.bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.55, 0.75, 0.42);
    this.composer.addPass(new RenderPass(this.scene, this.cam)); this.composer.addPass(this.bloom);
    this.geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 1, -1, 0, 1, 1, 0, -1, 1, 0]), 3)); this.geo.setIndex([0, 1, 2, 0, 2, 3]);
    this.geo.setAttribute("aAt", this.at); this.geo.setAttribute("aTone", this.tone); this.geo.setAttribute("aForm", this.form); this.geo.instanceCount = 0;
    const { uTime, uBg, uDark } = this.uni;
    for (const mirror of [1, 0]) {
      const m = new THREE.Mesh(this.geo, new THREE.ShaderMaterial({ vertexShader: dropVert, fragmentShader: dropFrag, side: THREE.DoubleSide, alphaToCoverage: true, uniforms: { uTime, uBg, uDark, uMirror: { value: mirror } } }));
      m.frustumCulled = false; m.renderOrder = mirror ? 0 : 2; this.turn.add(m);
    }
    const water = new THREE.Mesh(new THREE.PlaneGeometry(120, 120).rotateX(-Math.PI / 2), new THREE.ShaderMaterial({ vertexShader: waterVert, fragmentShader: waterFrag, uniforms: this.uni, transparent: true, depthWrite: false }));
    water.renderOrder = 1; this.scene.add(water, this.turn);
    const n = o.rain ?? 70, sp = new Float32Array(n * 6);
    for (let i = 0; i < n; i++) { const a = Math.random() * 6.3, r = 2 + Math.sqrt(Math.random()) * 14, y = Math.random() * 14, len = 0.25 + Math.random() * 0.5; sp.set([Math.cos(a) * r, y, Math.sin(a) * r, Math.cos(a) * r, y + len, Math.sin(a) * r], i * 6); }
    this.streak = new THREE.LineSegments(new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(sp, 3)), new THREE.LineBasicMaterial({ transparent: true, opacity: 0.2 }));
    this.line = new THREE.Line(new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3)), new THREE.LineBasicMaterial({ transparent: true, opacity: 0.6 }));
    this.streak.frustumCulled = this.line.frustumCulled = false; this.line.visible = false; this.scene.add(this.streak); this.turn.add(this.line);
    this.paint();
    this.watch = new ResizeObserver(() => { this.size(); if (o.still) this.frame(performance.now()); }); this.watch.observe(canvas.parentElement!);
    this.view = new IntersectionObserver(([e]) => { this.seen = e.isIntersecting; if (this.seen) this.go(); }); this.view.observe(canvas);
    this.theme = new MutationObserver(() => { this.paint(); if (o.still) this.frame(performance.now()); }); this.theme.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "style"] });
    const el = canvas.parentElement!;
    el.addEventListener("pointermove", this.move); el.addEventListener("pointerdown", this.press); el.addEventListener("pointerleave", this.leave); addEventListener("pointerup", this.lift);
    this.size(); this.go();
  }
  private paint() {
    const dark = document.documentElement.classList.contains("dark");
    this.uni.uDark.value = dark ? 1 : 0; this.uni.uBg.value.copy(cssColor("--bg")); this.uni.uTone.value.copy(cssColor("--accent"));
    this.tones.free.copy(cssColor("--ok")); this.tones.soon.copy(cssColor(dark ? "--accent-text" : "--accent"));
    this.gl.setClearColor(this.uni.uBg.value, 1); this.bloom.enabled = dark && !this.dim;
    (this.streak.material as THREE.LineBasicMaterial).color.copy(this.tones.soon); (this.line.material as THREE.LineBasicMaterial).color.copy(this.tones.soon);
    for (const b of this.bodies) b.color.copy(this.tones[b.free ? "free" : "soon"]);
  }
  private size() {
    const { clientWidth: w, clientHeight: h } = this.canvas.parentElement!; if (!w || !h) return;
    this.gl.setPixelRatio(this.ratio); this.gl.setSize(w, h, false); this.composer.setPixelRatio(this.ratio); this.composer.setSize(w, h);
    this.cam.aspect = w / h;
    if (w > 900 && this.o.shift) this.cam.setViewOffset(w, h, -w * this.o.shift, h * 0.1, w, h); else this.cam.clearViewOffset();
    this.cam.updateProjectionMatrix();
  }
  private go() { if (!this.raf && !this.dead) { this.last = performance.now(); this.raf = requestAnimationFrame(this.frame); } }

  /** Show these names. New ones pour in from above; one that has become free falls into the water. */
  setNames(list: Orb[]) {
    const old = new Map(this.bodies.filter((b) => !b.temp).map((b) => [b.name, b]));
    const place = (rows: Orb[], free: boolean) => rows.slice(0, 340).map((r, i) => {
      const a = i * GOLDEN + (free ? 1.3 : 0), rad = (free ? 0.75 : 0.62) * Math.sqrt(i + 0.7) + (free ? 0.35 : 0);
      const seed = (Math.sin(i * 12.9898 + (free ? 4 : 0)) * 43758.5453) % 1, was = old.get(r.name), ty = free ? 0 : 1.5 + r.lift * 5.6 + seed * 0.5;
      const size = 0.11 + (Math.max(20, r.score) / 100) ** 3 * 0.42, now = this.o.still;
      if (was) { was.wet = was.wet && free; return Object.assign(was, r, { x: Math.cos(a) * rad, z: Math.sin(a) * rad, ty, size, color: this.tones[free ? "free" : "soon"].clone() }); }
      return { ...r, x: Math.cos(a) * rad, z: Math.sin(a) * rad, y: now ? ty : 15 + Math.random() * 3, vy: 0, ty, wait: now ? 0 : 0.15 + i * 0.011 + Math.random() * 0.25, size, seed: seed * 6.3, tear: free ? 0 : 1, hot: 0, wet: !!now && free, color: this.tones[free ? "free" : "soon"].clone() } as Body;
    });
    this.bodies = [...place(list.filter((r) => r.free), true), ...place(list.filter((r) => !r.free), false), ...this.bodies.filter((b) => b.temp)].slice(0, MAX);
    this.picks = 0;
    if (this.o.still && !this.raf) this.raf = requestAnimationFrame(this.frame);
  }
  /** Let one anonymous drop fall. */
  drip(x = (Math.random() - 0.5) * 5, z = (Math.random() - 0.5) * 3, size = 0.2, from = 9) {
    if (this.o.still || this.bodies.length >= MAX) return;
    this.bodies.push({ name: "", score: 0, free: true, lift: 0, x, z, y: from, vy: -6, ty: 0, wait: 0, size, seed: 0, tear: 1, hot: 0.6, temp: true, wet: false, color: this.tones.soon.clone() });
  }
  splash(x: number, z: number, amp = 1) { this.uni.uRip.value[this.rip++ % RIPPLES].set(x, z, this.uni.uTime.value, amp); }
  /** Plunge through the surface. */
  plunge() { this.diving = true; this.splash(0, 3, 2.2); }

  private move = (e: PointerEvent) => {
    const r = this.canvas.getBoundingClientRect(), m = this.mouse;
    m.px = e.clientX - r.left; m.py = e.clientY - r.top; m.x = (m.px / r.width) * 2 - 1; m.y = (m.py / r.height) * 2 - 1;
    if (m.down) { const dx = e.clientX - m.lastX; m.moved += Math.abs(dx); this.spin += dx * 0.004; this.vspin = dx * 0.2; }
    m.lastX = e.clientX;
    if ((e.target as Element).closest("[data-solid]")) m.px = -1;
    if (this.o.still && !this.raf) this.raf = requestAnimationFrame(this.frame);
  };
  private press = (e: PointerEvent) => { if ((e.target as Element).closest("[data-solid]")) return; this.move(e); this.mouse.down = 1; this.mouse.moved = 0; this.findHover(); this.held = this.hover; };
  private lift = () => { const m = this.mouse; if (!m.down) return; m.down = 0; if (m.moved < 5 && this.held) { this.splash(...this.world(this.held), 0.9); this.o.onPick?.(this.held.name); } };
  private leave = () => { this.mouse.px = -1; };
  private world(b: Body): [number, number] { const c = Math.cos(this.spin), s = Math.sin(this.spin); return [b.x * c + b.z * s, -b.x * s + b.z * c]; }
  private v = new THREE.Vector3();
  private project(b: Body) { const [x, z] = this.world(b); this.v.set(x, b.y, z).project(this.cam); return [(this.v.x * 0.5 + 0.5) * this.canvas.clientWidth, (-this.v.y * 0.5 + 0.5) * this.canvas.clientHeight, this.v.z]; }
  private findHover() {
    let best = 26; const was = this.hover; this.hover = null;
    if (this.mouse.px >= 0 && this.o.onPick) for (const b of this.bodies) { if (b.temp || b.wait > 0) continue; const [x, y, z] = this.project(b), d = Math.hypot(x - this.mouse.px, y - this.mouse.py) + z * 3; if (d < best) { best = d; this.hover = b; } }
    if (this.hover !== was) this.canvas.parentElement!.style.cursor = this.hover ? "pointer" : "";
  }
  /** Names beside the best drops, wherever there is room for them. */
  private label(now: number) {
    const pool = this.o.labels; if (!pool) return;
    if (now > this.picks) {
      this.picks = now + 700;
      const w = this.canvas.clientWidth, h = this.canvas.clientHeight, taken: number[][] = [], keep: Body[] = [];
      const cand = this.bodies.filter((b) => !b.temp && b.wait <= 0 && b.vy > -3).sort((a, b) => Number(this.shown.includes(b)) * 6 + b.score - (Number(this.shown.includes(a)) * 6 + a.score));
      const inset = w > 900 ? w * 0.36 : 0, low = w > 900 ? 150 : 24, top = w > 900 ? 40 : h * 0.42;
      for (const b of cand.slice(0, 90)) {
        if (keep.length >= pool.length) break;
        const [x, y] = this.project(b), wide = b.name.length * 7.2 + 58;
        if (x < inset + 10 || x + wide > w - 12 || y < top || y > h - low) continue;
        if (taken.some(([tx, ty, tw]) => x < tx + tw + 14 && tx < x + wide + 14 && Math.abs(ty - y) < 34)) continue;
        taken.push([x, y, wide]); keep.push(b);
      }
      const stay = this.shown.map((b) => (b && keep.includes(b) ? b : null)), fresh = keep.filter((b) => !stay.includes(b));
      this.shown = pool.map((_, i) => stay[i] ?? fresh.shift() ?? null);
      pool.forEach((el, i) => { const b = this.shown[i]; el.style.opacity = b && b !== this.hover ? "1" : "0"; if (b) this.write(el, b); });
    }
    pool.forEach((el, i) => { const b = this.shown[i]; if (b) this.pin(el, b); });
  }
  private write(el: HTMLElement, b: Body) { if (el.dataset.n !== b.name) { el.dataset.n = b.name; el.children[0].textContent = b.name; el.children[1].textContent = String(b.score); (el.children[1] as HTMLElement).style.color = b.free ? "var(--ok)" : "var(--accent-text)"; } }
  private pin(el: HTMLElement, b: Body) { const [x, y] = this.project(b); el.style.transform = `translate3d(${(x + 14).toFixed(1)}px,${(y - 12).toFixed(1)}px,0)`; }

  private frame = (now: number) => {
    this.raf = 0; if (this.dead) return;
    const ms = now - this.last, dt = Math.min(0.05, Math.max(0.001, ms / 1000)); this.last = now;
    const t = (this.uni.uTime.value += dt), still = this.o.still;
    this.vspin += (0.022 - this.vspin) * Math.min(1, dt * 1.5); if (!this.mouse.down && !still) this.spin += this.vspin * dt; this.turn.rotation.y = this.spin;
    // drops
    for (const b of this.bodies) {
      if ((b.wait -= dt) > 0) continue;
      if (b.free && !b.wet) {
        b.vy -= 17 * dt; b.y += b.vy * dt;
        if (b.y <= 0.02) { this.splash(...this.world(b), b.temp ? 1.1 : Math.random() < 0.35 ? 0.9 : 0.4); b.wet = true; b.y = -b.size * 0.8; b.vy = 1.2; if (b.temp) b.score = -1; }
      } else if (!still) {
        const rest = b.free ? b.size * 0.32 + Math.sin(t * 1.1 + b.seed) * 0.04 : b.ty + Math.sin(t * 0.6 + b.seed) * 0.1;
        b.vy += (rest - b.y) * 14 * dt; b.vy *= Math.exp(-(b.free ? 3 : 4.2) * dt); b.y += b.vy * dt;
      }
      b.tear += ((b.free && b.wet ? 0 : 1) - b.tear) * Math.min(1, dt * 7); b.hot += ((b === this.hover ? 1 : 0) - b.hot) * Math.min(1, dt * 10);
    }
    this.bodies = this.bodies.filter((b) => b.score >= 0);
    let i = 0;
    for (const b of this.bodies) {
      if (b.wait > 0) continue;
      this.at.setXYZW(i, b.x, b.y, b.z, b.size * (1 + b.hot * 0.5)); this.tone.setXYZ(i, b.color.r, b.color.g, b.color.b); this.form.setXYZ(i, b.tear, b.hot, b.seed); i++;
    }
    this.geo.instanceCount = i; this.at.needsUpdate = this.tone.needsUpdate = this.form.needsUpdate = true;
    // rain: the rest of the day's list, passing by
    const p = this.streak.geometry.attributes.position as THREE.BufferAttribute, a = p.array as Float32Array;
    if (!still) for (let k = 0; k < a.length; k += 6) { const len = a[k + 4] - a[k + 1], d = (7 + len * 6) * dt; a[k + 1] -= d; a[k + 4] -= d; if (a[k + 1] < 0) { if (Math.random() < 0.05) this.splash(a[k], a[k + 2], 0.22); a[k + 1] = 12 + Math.random() * 4; a[k + 4] = a[k + 1] + len; } }
    p.needsUpdate = true;
    // camera
    if (this.diving) this.dive = Math.min(1, this.dive + dt / 0.85);
    const e = this.dive ** 2.2, m = this.mouse, ease = Math.min(1, dt * 3), tx = Math.sin(t * 0.11) * 0.5 + m.x * 1.1, ty = 4.7 - m.y * 0.7;
    this.cam.position.x += (tx - this.cam.position.x) * ease; this.cam.position.y += (ty * (1 - e) - 0.4 * e - this.cam.position.y) * (this.diving ? 1 : ease); this.cam.position.z = 18.5 - e * 14;
    if (this.cam.aspect < 1) this.cam.position.z += 5; this.cam.lookAt(0, 3.3 * (1 - e), 0); this.cam.updateMatrixWorld();
    // hover: the line a drop will fall along
    this.findHover(); const tip = this.o.tip, b = this.hover;
    this.line.visible = !!b && !b.free;
    if (b) { const l = this.line.geometry.attributes.position as THREE.BufferAttribute; l.setXYZ(0, b.x, b.y - b.size, b.z); l.setXYZ(1, b.x, 0, b.z); l.needsUpdate = true; if (Math.random() < dt * 1.4) this.splash(...this.world(b), 0.35); }
    if (tip) { tip.style.opacity = b ? "1" : "0"; if (b) { this.write(tip, b); this.pin(tip, b); } }
    this.label(now);
    this.composer.render(dt);
    if (still || !this.seen) return;
    this.pace(ms); this.raf = requestAnimationFrame(this.frame);
  };
  /** Slower graphics get fewer pixels, then no glow, so it keeps moving smoothly everywhere. */
  private pace(ms: number) {
    if (ms > 400) return; this.slow.push(ms); if (this.slow.length < 45) return;
    const mid = this.slow.sort((x, y) => x - y)[22]; this.slow = [];
    if (mid < 24) return;
    if (this.ratio > 0.8) { this.ratio = Math.max(0.75, this.ratio * 0.72); this.size(); } else if (!this.dim) { this.dim = true; this.bloom.enabled = false; } else if (mid > 60 && ++this.strikes > 3) this.o.onSlow?.();
  }
  dispose() {
    this.dead = true; cancelAnimationFrame(this.raf); this.watch.disconnect(); this.view.disconnect(); this.theme.disconnect(); removeEventListener("pointerup", this.lift);
    const el = this.canvas.parentElement; el?.removeEventListener("pointermove", this.move); el?.removeEventListener("pointerdown", this.press); el?.removeEventListener("pointerleave", this.leave);
    this.scene.traverse((o) => { const m = o as THREE.Mesh; m.geometry?.dispose(); (m.material as THREE.Material)?.dispose?.(); }); this.composer.dispose(); this.gl.dispose(); this.gl.forceContextLoss();
  }
}
