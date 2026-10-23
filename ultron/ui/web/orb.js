/* Energy core: a particle sphere on a 2D canvas.
 * Rotation is slow and continuous. The whole sphere swells and shrinks with the voice
 * level while speaking (scale clamped 0.78..1.38), breathes gently when idle, pulses when
 * listening, and spins a little faster while thinking. No external libraries.
 */
(function () {
  const COLORS = {
    idle: [56, 198, 255],
    listening: [61, 255, 154],
    thinking: [255, 182, 72],
    speaking: [179, 139, 255],
    error: [255, 92, 108],
    stopping: [108, 122, 153],
  };

  class Orb {
    constructor(canvas, count = 1500) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.points = Orb.fibonacciSphere(count);
      this.state = "idle";
      this.color = COLORS.idle.slice();
      this.targetColor = COLORS.idle.slice();
      this.level = 0;        // raw voice level 0..1 from Python
      this.smoothLevel = 0;  // attack/release smoothed
      this.micLevel = 0;     // microphone loudness while listening
      this.smoothMic = 0;
      this.open = 0;         // 0 idle .. 1 speaking
      this.scale = 1;
      this.rotY = 0;
      this.rotX = 0.35;
      this.last = performance.now();
      this.resize();
      window.addEventListener("resize", () => this.resize());
      requestAnimationFrame((t) => this.frame(t));
    }

    static fibonacciSphere(n) {
      const pts = new Float32Array(n * 3);
      const golden = Math.PI * (3 - Math.sqrt(5));
      for (let i = 0; i < n; i++) {
        const y = 1 - (i / (n - 1)) * 2;
        const r = Math.sqrt(1 - y * y);
        const theta = golden * i;
        pts[i * 3] = Math.cos(theta) * r;
        pts[i * 3 + 1] = y;
        pts[i * 3 + 2] = Math.sin(theta) * r;
      }
      return pts;
    }

    resize() {
      const dpr = window.devicePixelRatio || 1;
      const rect = this.canvas.getBoundingClientRect();
      this.canvas.width = Math.max(1, Math.floor(rect.width * dpr));
      this.canvas.height = Math.max(1, Math.floor(rect.height * dpr));
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.w = rect.width;
      this.h = rect.height;
    }

    setState(state) {
      this.state = COLORS[state] ? state : "idle";
      this.targetColor = COLORS[this.state].slice();
    }

    setLevel(level) {
      this.level = Math.max(0, Math.min(1, Number(level) || 0));
    }

    setMicLevel(level) {
      this.micLevel = Math.max(0, Math.min(1, Number(level) || 0));
    }

    frame(now) {
      const dt = Math.min(0.05, (now - this.last) / 1000);
      this.last = now;
      this.update(dt, now / 1000);
      this.draw();
      requestAnimationFrame((t) => this.frame(t));
    }

    update(dt, t) {
      const speaking = this.state === "speaking";
      const openTarget = speaking ? 1 : 0;
      this.open += (openTarget - this.open) * Math.min(1, dt * 9);

      const rate = this.level > this.smoothLevel ? 22 : 9;
      this.smoothLevel += (this.level - this.smoothLevel) * Math.min(1, dt * rate);
      const micRate = this.micLevel > this.smoothMic ? 18 : 6;
      this.smoothMic += (this.micLevel - this.smoothMic) * Math.min(1, dt * micRate);

      // Speaking: whole-orb swell with the voice (same constants that looked right before).
      const voice = Math.pow(this.smoothLevel, 0.65);
      const speakBody = 1 + this.open * (voice * 0.56 - 0.2);

      let ambient = 1;
      if (this.state === "idle") ambient = 1 + Math.sin(t * 0.9) * 0.025;
      else if (this.state === "listening") ambient = 1 + Math.sin(t * 2.6) * 0.03 + this.smoothMic * 0.12;
      else if (this.state === "error") ambient = 0.9;
      else if (this.state === "stopping") ambient = 0.8;

      const target = Math.max(0.78, Math.min(1.38, speakBody * ambient));
      this.scale += (target - this.scale) * Math.min(1, dt * 10);

      const spin = this.state === "thinking" ? 0.9 : 0.22;
      this.rotY += dt * spin;
      this.rotX = 0.35 + Math.sin(t * 0.3) * 0.08;

      for (let i = 0; i < 3; i++) {
        this.color[i] += (this.targetColor[i] - this.color[i]) * Math.min(1, dt * 4);
      }
    }

    draw() {
      const ctx = this.ctx;
      const w = this.w, h = this.h;
      ctx.clearRect(0, 0, w, h);

      const cx = w / 2, cy = h / 2;
      const base = Math.min(w, h) * 0.3;
      const radius = base * this.scale;
      const [r, g, b] = this.color.map(Math.round);

      // Glow
      const glow = ctx.createRadialGradient(cx, cy, radius * 0.2, cx, cy, radius * 1.9);
      glow.addColorStop(0, `rgba(${r},${g},${b},0.22)`);
      glow.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, w, h);

      const cosY = Math.cos(this.rotY), sinY = Math.sin(this.rotY);
      const cosX = Math.cos(this.rotX), sinX = Math.sin(this.rotX);
      const focal = 3.2;
      const pts = this.points;

      for (let i = 0; i < pts.length; i += 3) {
        let x = pts[i], y = pts[i + 1], z = pts[i + 2];
        // rotate around Y then X
        let x1 = x * cosY + z * sinY;
        let z1 = -x * sinY + z * cosY;
        let y1 = y * cosX - z1 * sinX;
        let z2 = y * sinX + z1 * cosX;

        const depth = focal / (focal + z2);          // z2 in -1..1 -> near points larger
        const px = cx + x1 * radius * depth;
        const py = cy + y1 * radius * depth;
        const size = (0.6 + (z2 + 1) * 0.9) * (radius / 180);
        const alpha = 0.18 + (z2 + 1) * 0.36;

        ctx.fillStyle = `rgba(${r},${g},${b},${alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(px, py, Math.max(0.6, size), 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }

  window.UltronOrb = Orb;
})();
