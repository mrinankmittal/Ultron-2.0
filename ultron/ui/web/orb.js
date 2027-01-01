/* ULTRON hologram — cyan wireframe head on the existing orb canvas.

   Lee Perry-Smith mesh © Infinite Realities, CC BY 3.0.
   API: new UltronOrb(canvas); setState; setLevel; setMicLevel; setGesture; setScale.
*/
import * as THREE from "three";
import { GLTFLoader } from "./lib/jsm/loaders/GLTFLoader.js";

const TINT = {
  idle:      0x3ec6ff,
  listening: 0x7af0ff,
  thinking:  0x6aa0ff,
  speaking:  0x4ad8ff,
  executing: 0xffb45a,
  error:     0xff5a6a,
  stopping:  0x8aa0c0,
};

const HEAD_URL = new URL("./assets/LeePerrySmith.glb", import.meta.url).href;

const LINE_VERT = /* glsl */ `
  attribute float aLip;
  attribute float aSeed;
  uniform float uTime;
  uniform float uJaw;
  uniform float uRound;
  uniform float uPulse;
  varying float vGlow;
  void main() {
    vec3 p = position;
    float center = 1.0 - smoothstep(0.02, 0.12, abs(p.x));
    p.y -= aLip * uJaw * 0.045 * center;
    float travel = fract(aSeed + uTime * (0.08 + uPulse * 0.12));
    vGlow = 0.55 + 0.45 * sin(uTime * (1.4 + uPulse) + aSeed * 6.28318);
    vGlow *= 0.82 + 0.35 * smoothstep(0.92, 1.0, travel);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
  }
`;

const LINE_FRAG = /* glsl */ `
  uniform vec3 uColor;
  uniform float uOpacity;
  varying float vGlow;
  void main() {
    gl_FragColor = vec4(uColor, clamp(uOpacity * vGlow, 0.0, 1.0));
  }
`;

const POINT_VERT = /* glsl */ `
  attribute float aLip;
  attribute float aSeed;
  uniform float uTime;
  uniform float uJaw;
  uniform float uRound;
  uniform float uPulse;
  uniform float uSize;
  varying float vGlow;
  void main() {
    vec3 p = position;
    float center = 1.0 - smoothstep(0.02, 0.12, abs(p.x));
    p.y -= aLip * uJaw * 0.045 * center;
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    gl_Position = projectionMatrix * mv;
    vGlow = 0.6 + 0.4 * sin(uTime * (1.6 + uPulse) + aSeed * 6.28318);
    gl_PointSize = clamp(uSize * vGlow * (18.0 / max(0.8, -mv.z)), 1.0, 4.5);
  }
`;

const POINT_FRAG = /* glsl */ `
  uniform vec3 uColor;
  varying float vGlow;
  void main() {
    vec2 d = gl_PointCoord - vec2(0.5);
    float r = length(d);
    if (r > 0.5) discard;
    float a = smoothstep(0.5, 0.12, r) * vGlow;
    gl_FragColor = vec4(uColor, a);
  }
`;

const SHELL_VERT = /* glsl */ `
  attribute float aLip;
  uniform float uJaw;
  uniform float uRound;
  varying vec3 vNormal;
  varying vec3 vView;
  void main() {
    vec3 p = position;
    float center = 1.0 - smoothstep(0.02, 0.12, abs(p.x));
    p.y -= aLip * uJaw * 0.045 * center;
    vec4 world = modelMatrix * vec4(p, 1.0);
    vNormal = normalize(mat3(modelMatrix) * normal);
    vView = cameraPosition - world.xyz;
    gl_Position = projectionMatrix * viewMatrix * world;
  }
`;

const SHELL_FRAG = /* glsl */ `
  uniform vec3 uColor;
  uniform float uOpacity;
  varying vec3 vNormal;
  varying vec3 vView;
  void main() {
    float fres = pow(1.0 - abs(dot(normalize(vNormal), normalize(vView))), 2.6);
    gl_FragColor = vec4(uColor, fres * uOpacity);
  }
`;

function reducedMotion() {
  try {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  } catch (_err) {
    return false;
  }
}

function clamp(v, a, b) {
  return v < a ? a : v > b ? b : v;
}

function speechMouth(t, voice) {
  const syllable = 0.9 + 0.1 * Math.sin(t * 1.5);
  return { jaw: voice * syllable, round: 0.18 };
}

function lipWeights(geometry) {
  geometry.computeBoundingBox();
  const box = geometry.boundingBox;
  const size = new THREE.Vector3();
  box.getSize(size);
  const pos = geometry.attributes.position;
  const lip = new Float32Array(pos.count);
  const lipTop = box.min.y + size.y * 0.575;
  const crease = box.min.y + size.y * 0.545;
  const lipBottom = box.min.y + size.y * 0.49;
  const chinBottom = box.min.y + size.y * 0.45;
  const zCut = box.min.z + size.z * 0.58;
  const xLimit = size.x * 0.14;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    if (z < zCut || Math.abs(x) > xLimit || y < chinBottom || y > lipTop) continue;
    const across = Math.cos(Math.min(1, Math.abs(x) / xLimit) * Math.PI * 0.5);
    if (y >= crease) {
      lip[i] = -across;
    } else if (y >= lipBottom) {
      lip[i] = across;
    }
  }
  return lip;
}

function frontEdges(geometry, lip) {
  const index = geometry.index;
  const pos = geometry.attributes.position;
  const src = index ? index.array : null;
  const triCount = src ? src.length / 3 : pos.count / 3;
  const at = (corner, k) => (src ? src[corner + k] : corner + k);
  const seen = new Set();
  const positions = [];
  const lips = [];
  const seeds = [];
  for (let t = 0; t < triCount; t++) {
    const base = t * 3;
    const ids = [at(base, 0), at(base, 1), at(base, 2)];
    const z = pos.getZ(ids[0]) + pos.getZ(ids[1]) + pos.getZ(ids[2]);
    if (z < -0.12) continue;
    for (let e = 0; e < 3; e++) {
      const a = ids[e];
      const b = ids[(e + 1) % 3];
      const key = a < b ? a * 100000 + b : b * 100000 + a;
      if (seen.has(key)) continue;
      seen.add(key);
      positions.push(pos.getX(a), pos.getY(a), pos.getZ(a), pos.getX(b), pos.getY(b), pos.getZ(b));
      lips.push(lip[a] || 0, lip[b] || 0);
      seeds.push((a % 97) / 97, (b % 97) / 97);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute("aLip", new THREE.Float32BufferAttribute(lips, 1));
  geo.setAttribute("aSeed", new THREE.Float32BufferAttribute(seeds, 1));
  return geo;
}

class Orb {
  constructor(canvas) {
    this.canvas = canvas;
    this.state = "idle";
    this.level = 0;
    this.micLevel = 0;
    this.smoothLevel = 0;
    this.smoothMic = 0;
    this.handName = "none";
    this.handX = 0.5;
    this.handY = 0.5;
    this.handSize = 0.55;
    this.handAngle = 0;
    this.handMix = 0;
    this.smoothScale = 0.55;
    this.open = 0;
    this.think = 0;
    this.fade = 0;
    this.burst = 0;
    this.voice = 0;
    this.jawSmooth = 0;
    this.roundSmooth = 0;
    this.zoom = 1;
    this.rotX = 0;
    this.rotY = 0;
    this.spinY = 0;
    this._haveAngle = false;
    this._lastAngle = 0;
    this._alive = true;
    this._raf = 0;
    this.last = performance.now();
    this.calm = reducedMotion();
    this.ready = false;
    this.color = new THREE.Color(TINT.idle);

    try {
      this.renderer = new THREE.WebGLRenderer({
        canvas,
        antialias: true,
        alpha: false,
        powerPreference: "high-performance",
      });
    } catch (_err) {
      this._fallback2d("WebGL is required for the ULTRON hologram.");
      return;
    }
    this.renderer.setClearColor(0x041018, 1);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    this.scene = new THREE.Scene();
    this.scene.fog = new THREE.FogExp2(0x041018, 0.12);
    this.camera = new THREE.PerspectiveCamera(26, 1, 0.05, 20);
    this.camera.position.set(0, 0.0, 3.15);
    this.camera.lookAt(0, -0.02, 0);
    this.root = new THREE.Group();
    this.scene.add(this.root);
    this.head = new THREE.Group();
    this.root.add(this.head);
    this.lineUniforms = {
      uTime: { value: 0 },
      uJaw: { value: 0 },
      uRound: { value: 0 },
      uPulse: { value: 0 },
      uColor: { value: this.color.clone() },
      uOpacity: { value: 0.28 },
    };
    this.pointUniforms = {
      uTime: { value: 0 },
      uJaw: { value: 0 },
      uRound: { value: 0 },
      uPulse: { value: 0 },
      uSize: { value: 1.6 },
      uColor: { value: new THREE.Color(0xd8fbff) },
    };
    this.shellUniforms = {
      uJaw: { value: 0 },
      uRound: { value: 0 },
      uColor: { value: this.color.clone() },
      uOpacity: { value: 0.08 },
    };
    this._addDust();
    this._loadHead();
    this._onResize = () => this.resize();
    window.addEventListener("resize", this._onResize);
    this.resize();
    this._play();
  }

  _fallback2d(message) {
    const ctx = this.canvas.getContext("2d");
    this.resize = () => {
      const rect = this.canvas.getBoundingClientRect();
      this.canvas.width = Math.max(1, Math.floor(rect.width));
      this.canvas.height = Math.max(1, Math.floor(rect.height));
      if (!ctx) return;
      ctx.fillStyle = "#041018";
      ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
      ctx.fillStyle = "#8ec8ff";
      ctx.font = "16px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(message, this.canvas.width / 2, this.canvas.height / 2);
    };
    this.setState = (state) => { this.state = TINT[state] ? state : "idle"; };
    this.setLevel = (level) => { this.level = clamp(Number(level) || 0, 0, 1); };
    this.setMicLevel = (level) => { this.micLevel = clamp(Number(level) || 0, 0, 1); };
    this.setGesture = () => {};
    this.setScale = () => {};
    this.resize();
  }

  _addDust() {
    const dust = new Float32Array(180 * 3);
    for (let i = 0; i < 180; i++) {
      dust[i * 3] = (Math.random() - 0.5) * 3.2;
      dust[i * 3 + 1] = (Math.random() - 0.5) * 2.4;
      dust[i * 3 + 2] = (Math.random() - 0.5) * 1.6;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(dust, 3));
    this.dust = new THREE.Points(geo, new THREE.PointsMaterial({
      color: 0x7ad7ff,
      size: 0.012,
      transparent: true,
      opacity: 0.45,
      depthWrite: false,
      sizeAttenuation: true,
    }));
    this.scene.add(this.dust);
  }

  async _loadHead() {
    try {
      const gltf = await new GLTFLoader().loadAsync(HEAD_URL);
      let geometry = null;
      gltf.scene.traverse((child) => {
        if (child.isMesh && !geometry) geometry = child.geometry.clone();
      });
      if (!geometry) throw new Error("head mesh missing");
      this._mount(geometry);
    } catch (_err) {
      this.ready = false;
    }
  }

  _mount(geometry) {
    const lip = lipWeights(geometry);
    geometry.computeBoundingBox();
    const box = geometry.boundingBox;
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);
    const scale = 1.28 / Math.max(size.y, 0.001);
    geometry.translate(-center.x, -center.y + size.y * 0.04, -center.z);
    geometry.scale(scale, scale, scale);
    geometry.computeVertexNormals();
    geometry.setAttribute("aLip", new THREE.BufferAttribute(lip, 1));
    const seeds = new Float32Array(lip.length);
    for (let i = 0; i < seeds.length; i++) seeds[i] = (i % 97) / 97;
    geometry.setAttribute("aSeed", new THREE.BufferAttribute(seeds, 1));

    const edges = frontEdges(geometry, lip);
    this.wire = new THREE.LineSegments(edges, new THREE.ShaderMaterial({
      uniforms: this.lineUniforms,
      vertexShader: LINE_VERT,
      fragmentShader: LINE_FRAG,
      transparent: true,
      depthWrite: false,
      blending: THREE.NormalBlending,
    }));
    this.head.add(this.wire);

    this.points = new THREE.Points(geometry, new THREE.ShaderMaterial({
      uniforms: this.pointUniforms,
      vertexShader: POINT_VERT,
      fragmentShader: POINT_FRAG,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    }));
    this.head.add(this.points);

    this.shell = new THREE.Mesh(geometry, new THREE.ShaderMaterial({
      uniforms: this.shellUniforms,
      vertexShader: SHELL_VERT,
      fragmentShader: SHELL_FRAG,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.FrontSide,
    }));
    this.head.add(this.shell);
    this.ready = true;
  }

  resize() {
    if (!this.renderer) return;
    const rect = this.canvas.getBoundingClientRect();
    const w = Math.max(1, Math.floor(rect.width));
    const h = Math.max(1, Math.floor(rect.height));
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / Math.max(1, h);
    this.camera.updateProjectionMatrix();
  }

  setState(state) { this.state = TINT[state] ? state : "idle"; }
  setLevel(level) { this.level = clamp(Number(level) || 0, 0, 1); }
  setMicLevel(level) { this.micLevel = clamp(Number(level) || 0, 0, 1); }
  setGesture(payload) {
    const p = payload || {};
    const name = String(p.name || "none");
    this.handName = name;
    if (name === "none") return;
    const x = Number(p.x);
    const y = Number(p.y);
    const size = Number(p.size);
    if (Number.isFinite(x)) this.handX = clamp(x, 0, 1);
    if (Number.isFinite(y)) this.handY = clamp(y, 0, 1);
    if (Number.isFinite(size)) this.handSize = clamp(size, 0, 1);
    const angle = Number(p.angle);
    if (Number.isFinite(angle)) this.handAngle = angle;
  }
  setScale(scale) {
    const value = Number(scale);
    if (Number.isFinite(value)) this.handSize = clamp(value, 0, 1);
  }

  _play() {
    if (this._raf || !this._alive) return;
    this.last = performance.now();
    this._raf = requestAnimationFrame((t) => this.frame(t));
  }

  frame(now) {
    if (!this._alive || !this.renderer) {
      this._raf = 0;
      return;
    }
    const dt = Math.min(0.05, (now - this.last) / 1000);
    this.last = now;
    this.update(dt, now / 1000);
    this.renderer.render(this.scene, this.camera);
    this._raf = requestAnimationFrame((t) => this.frame(t));
  }

  update(dt, t) {
    const s = this.state;
    const ease = (k) => Math.min(1, dt * k);
    const motion = this.calm ? 0 : 1;
    this.smoothLevel += (this.level - this.smoothLevel) * ease(this.level > this.smoothLevel ? 18 : 7);
    this.smoothMic += (this.micLevel - this.smoothMic) * ease(14);
    this.open += ((s === "speaking" ? 1 : 0) - this.open) * ease(6);
    this.think += ((s === "thinking" ? 1 : 0) - this.think) * ease(4);
    this.fade += ((s === "stopping" ? 1 : 0) - this.fade) * ease(3);
    const burstTarget = s === "listening" ? Math.max(0.2, Math.pow(this.smoothMic, 0.7)) : 0;
    this.burst += (burstTarget - this.burst) * ease(8);
    this.handMix += ((this.handName && this.handName !== "none" ? 1 : 0) - this.handMix) * ease(7);
    const scaleWant = this.handMix > 0.05 ? this.handSize : 0.55;
    this.smoothScale += (scaleWant - this.smoothScale) * ease(8);
    this.voice = Math.pow(this.smoothLevel, 0.65);

    if (this.handMix > 0.04) {
      if (this._haveAngle) {
        let delta = this.handAngle - this._lastAngle;
        if (delta > Math.PI) delta -= Math.PI * 2;
        if (delta < -Math.PI) delta += Math.PI * 2;
        if (Math.abs(delta) < 1.4) this.spinY += delta;
      }
      this._lastAngle = this.handAngle;
      this._haveAngle = true;
      this.rotY = this.spinY + (this.handX - 0.5) * 0.6;
      this.rotX += ((this.handY - 0.5) * 0.35 - this.rotX) * ease(8);
    } else {
      this._haveAngle = false;
      this.spinY += (0 - this.spinY) * ease(1.2);
      this.rotY = this.spinY + Math.sin(t * 0.2) * 0.04 * motion;
      this.rotX += (0 - this.rotX) * ease(2);
    }

    let zoomTarget = 1 + this.open * 0.04;
    const pinch = 0.72 + this.smoothScale * 0.7;
    zoomTarget *= 1 + this.handMix * (pinch - 1);
    zoomTarget *= 1 - this.fade * 0.35;
    this.zoom += (zoomTarget - this.zoom) * ease(6);
    this.root.rotation.set(this.rotX, this.rotY, 0);
    this.root.scale.setScalar(this.zoom);
    if (this.dust) this.dust.rotation.y = t * 0.02 * motion;

    const shape = speechMouth(t, this.voice);
    const jawTarget = this.open * shape.jaw;
    const roundTarget = this.open * shape.round;
    this.jawSmooth += (jawTarget - this.jawSmooth) * ease(4);
    this.roundSmooth += (roundTarget - this.roundSmooth) * ease(3);
    const jaw = this.jawSmooth;
    const pulse = (s === "listening" ? 0.7 + this.burst : 0) + (s === "thinking" ? 0.85 : 0) + (s === "executing" ? 0.45 : 0);
    this.color.lerp(new THREE.Color(TINT[s] || TINT.idle), ease(4));
    this.lineUniforms.uTime.value = t;
    this.lineUniforms.uJaw.value = jaw;
    this.lineUniforms.uRound.value = this.roundSmooth;
    this.lineUniforms.uPulse.value = pulse;
    this.lineUniforms.uColor.value.copy(this.color);
    this.lineUniforms.uOpacity.value = (0.34 + this.burst * 0.08) * (1 - this.fade * 0.7);
    this.pointUniforms.uTime.value = t;
    this.pointUniforms.uJaw.value = jaw;
    this.pointUniforms.uRound.value = this.roundSmooth;
    this.pointUniforms.uPulse.value = pulse;
    this.pointUniforms.uColor.value.copy(this.color).lerp(new THREE.Color(0xffffff), 0.45);
    this.shellUniforms.uJaw.value = jaw;
    this.shellUniforms.uRound.value = this.roundSmooth;
    this.shellUniforms.uColor.value.copy(this.color);
    this.shellUniforms.uOpacity.value = 0.08 * (1 - this.fade);
  }
}

window.UltronOrb = Orb;
export { Orb };
