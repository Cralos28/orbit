// Draws the network on a canvas. Bright points are items saved in the database and the tools that
// save nothing, and only those that Orbit is using light up. The name of a point appears under the
// mouse. The faint mesh behind them is just the shape of the sphere.

const MESH = 170;
const FRAME = 1000 / 60; // Fast screens do not need more, and the computer stays free for the model.
const SPEED = { idle: 0.1, thinking: 0.45, stopping: 0.2, confirming: 0.05, loading: 0.1 };
const TILT = 0.35;
const SLIDE = 0.7; // How fast the sphere goes to another place.
const STEP = 0.5; // Seconds that the light takes from one point to the next.
const STOPS = 12; // Points of one step in the path, so that a long list does not cover everything.

const mesh = Array.from({ length: MESH }, (_, i) => {
  const y = 1 - (2 * (i + 0.5)) / MESH;
  const radius = Math.sqrt(1 - y * y);
  const angle = i * 2.39996;
  return { x: Math.cos(angle) * radius, y, z: Math.sin(angle) * radius };
});
const distance = (p, q) => (p.x - q.x) ** 2 + (p.y - q.y) ** 2 + (p.z - q.z) ** 2;
const meshLinks = mesh.flatMap((p, i) =>
  mesh
    .map((q, j) => [distance(p, q), j])
    .sort((a, b) => a[0] - b[0])
    .slice(1, 5)
    .filter(([, j]) => j > i)
    .map(([, j]) => [i, j])
);

// Move a value towards another a little at a time, so that nothing changes suddenly.
const ease = (from, to, seconds) => from + (to - from) * (1 - Math.exp(-5 * seconds));

export const keyOf = (kind, id) => `${kind}:${id}`;

export default class Drawing {
  // `slot.current` is the element where the sphere should be. It may change.
  constructor(canvas, slot) {
    this.canvas = canvas;
    this.slot = slot;
    this.pen = canvas.getContext("2d");
    this.still = window.matchMedia("(prefers-reduced-motion: reduce)");
    this.places = new Map(); // Item to place on the sphere, kept so that items do not jump.
    this.points = [];
    this.links = [];
    this.trail = [];
    this.lit = new Set();
    this.status = "loading";
    this.turn = 0;
    this.angle = 0;
    this.speed = SPEED.idle;
    this.effort = 0; // From 0, at rest, to 1, working.
    this.focus = 0; // From 0, no path, to 1, the path stands out.
    this.reached = 0; // How many points the path has reached.
    this.signal = 0; // Where the light is on the path, also counted in points.
    this.light = 0; // How bright that light is.
    this.last = 0;
    this.pointer = null;
    this.readColours();
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(canvas);
    this.frame = requestAnimationFrame((now) => this.loop(now));
  }

  destroy() {
    cancelAnimationFrame(this.frame);
    this.observer.disconnect();
  }

  readColours() {
    const style = getComputedStyle(document.documentElement);
    const read = (name) => style.getPropertyValue(`--${name}`).trim();
    this.colours = { accent: read("accent"), text: read("text"), background: read("background") };
  }

  resize() {
    const scale = Math.min(window.devicePixelRatio || 1, 2);
    const { clientWidth: width, clientHeight: height } = this.canvas;
    if (!width || !height || (width === this.width && height === this.height)) return;
    [this.width, this.height] = [width, height];
    if (!this.radius) this.arrive();
    this.canvas.width = width * scale;
    this.canvas.height = height * scale;
    this.pen.setTransform(scale, 0, 0, scale, 0, 0);
    this.draw();
  }

  // Where the sphere should be now, in the canvas.
  place() {
    const box = this.slot.current?.getBoundingClientRect();
    if (box?.height) {
      const own = this.canvas.getBoundingClientRect();
      this.goal = {
        x: box.left - own.left + box.width / 2,
        y: box.top - own.top + box.height / 2,
        radius: Math.min(box.width * 0.35, box.height * 0.43),
      };
    }
    return this.goal ?? { x: this.width / 2, y: this.height / 2, radius: 1 };
  }

  arrive() {
    const { x, y, radius } = this.place();
    [this.across, this.middle, this.radius] = [x, y, radius];
  }

  setNetwork({ points, links }) {
    const current = new Set(points.map(({ kind, id }) => keyOf(kind, id)));
    // A task just completed or deleted stays until the next request, or the path would break.
    points = [...points, ...this.points.filter(({ key }) => this.lit.has(key) && !current.has(key))];
    const keys = points.map(({ kind, id }) => keyOf(kind, id));
    for (const key of this.places.keys()) if (!keys.includes(key)) this.places.delete(key);
    const taken = new Set(this.places.values());
    for (const key of keys) {
      if (this.places.has(key)) continue;
      let place = 0;
      for (const letter of key) place = (place * 31 + letter.charCodeAt(0)) % MESH;
      while (taken.has(place)) place = (place + 61) % MESH; // 61 and 170 share no factor.
      taken.add(place);
      this.places.set(key, place);
    }
    this.points = points.map((point, i) => ({ ...point, key: keys[i], place: this.places.get(keys[i]) }));
    this.links = links;
  }

  // The steps of the last request: [{ capability, ids }]. A tool that saves nothing has no ids.
  setTrail(trail) {
    const before = this.trail.flat();
    this.light = 0; // It moves to the new step, so it fades in there.
    this.trail = trail.map(({ capability, ids }) => (ids.length ? ids : [0]).map((id) => keyOf(capability, id)));
    const after = this.trail.flat();
    this.lit = new Set(after);
    // A longer path grows from where it was. A different one starts again.
    if (!after.length || before.some((key, i) => key !== after[i])) this.reached = this.signal = 0;
  }

  loop(now) {
    // Screens are not exact: without some slack, frames would be skipped at random.
    if (now - this.last >= FRAME - 3) {
      this.move(Math.min((now - this.last) / 1000, 0.1));
      this.last = now;
      this.draw();
    }
    this.frame = requestAnimationFrame((next) => this.loop(next));
  }

  get working() {
    return this.status === "thinking" || this.status === "stopping";
  }

  // The points of the path, in the order of the steps.
  get path() {
    const shown = new Set(this.points.map(({ key }) => key));
    return this.trail.flatMap((keys) => keys.filter((key) => shown.has(key)).slice(0, STOPS));
  }

  move(seconds) {
    if (!this.width) return;
    const steps = this.path.length;
    if (this.still.matches) {
      this.arrive();
      [this.effort, this.focus, this.reached] = [Number(this.working), Math.min(steps, 1), steps];
      return;
    }
    const { x, y, radius } = this.place();
    this.across = ease(this.across, x, seconds * SLIDE);
    this.middle = ease(this.middle, y, seconds * SLIDE);
    this.radius = ease(this.radius, radius, seconds * SLIDE);
    this.speed = ease(this.speed, SPEED[this.status], seconds);
    this.effort = ease(this.effort, Number(this.working), seconds);
    this.focus = ease(this.focus, Math.min(steps, 1), seconds);
    this.light = ease(this.light, 1, seconds);
    this.turn += seconds * this.speed;
    this.angle += seconds * (0.6 + 1.8 * this.effort);
    // Counted in points and not in pixels, because the lengths change as the sphere turns.
    const grown = this.reached >= steps;
    this.reached = Math.min(this.reached + seconds / STEP, steps);
    this.signal = grown ? this.signal + seconds / STEP : this.reached;
    if (grown && this.signal >= steps) this.signal = 0;
  }

  dot(x, y, radius, colour, alpha) {
    this.pen.globalAlpha = alpha;
    this.pen.fillStyle = colour;
    this.pen.beginPath();
    this.pen.arc(x, y, radius, 0, 7);
    this.pen.fill();
  }

  line(from, to, alpha, width) {
    this.pen.globalAlpha = alpha;
    this.pen.lineWidth = width;
    this.pen.beginPath();
    this.pen.moveTo(from.x, from.y);
    this.pen.lineTo(to.x, to.y);
    this.pen.stroke();
  }

  draw() {
    const { pen, width, height, colours, radius } = this;
    if (!width || !height) return;
    const centre = { x: this.across, y: this.middle };
    pen.clearRect(0, 0, width, height);

    const glow = pen.createRadialGradient(centre.x, centre.y, 0, centre.x, centre.y, radius * 1.12);
    glow.addColorStop(0, colours.accent);
    glow.addColorStop(1, `${colours.accent}00`);
    pen.globalAlpha = 0.15 + 0.09 * this.effort;
    pen.fillStyle = glow;
    pen.fillRect(0, 0, width, height);

    const [sin, cos] = [Math.sin(this.turn), Math.cos(this.turn)];
    const seen = mesh.map((p) => {
      const [x, z] = [p.x * cos + p.z * sin, -p.x * sin + p.z * cos];
      const y = p.y * Math.cos(TILT) - z * Math.sin(TILT);
      const depth = p.y * Math.sin(TILT) + z * Math.cos(TILT);
      const size = radius * (1 + depth * 0.16);
      return { x: centre.x + x * size, y: centre.y + y * size, near: (depth + 1) / 2 };
    });

    pen.strokeStyle = colours.accent;
    for (const [a, b] of meshLinks) this.line(seen[a], seen[b], 0.05 + 0.1 * seen[a].near, 0.7);
    for (const p of seen) this.dot(p.x, p.y, 1.1, colours.accent, 0.12 + 0.2 * p.near);

    const shown = this.points.map((point) => ({ ...point, ...seen[point.place] }));
    const quiet = 1 - 0.55 * this.focus; // The other links fade, so that the path stands out.
    for (const [a, b] of this.links) {
      if (shown[a] && shown[b]) this.line(shown[a], shown[b], (0.2 + 0.25 * shown[a].near) * quiet, 1);
    }
    this.drawOrbit(centre);
    this.drawTrail(centre, shown);
    this.drawPoints(shown);
    pen.globalAlpha = 1;
  }

  // The orbit that gives it its name. The satellite is faster and bright while there is work.
  drawOrbit(centre) {
    const { pen, colours, radius, effort } = this;
    const [wide, tall, tilt] = [radius * 1.3, radius * 0.36, -0.32];
    pen.globalAlpha = 0.45;
    pen.lineWidth = 1.2;
    pen.beginPath();
    pen.ellipse(centre.x, centre.y, wide, tall, tilt, 0, 7);
    pen.stroke();
    const [x, y] = [Math.cos(this.angle) * wide, Math.sin(this.angle) * tall];
    const place = {
      x: centre.x + x * Math.cos(tilt) - y * Math.sin(tilt),
      y: centre.y + x * Math.sin(tilt) + y * Math.cos(tilt),
    };
    this.dot(place.x, place.y, 10, colours.accent, 0.25 * effort);
    this.dot(place.x, place.y, 4, colours.accent, 1);
    this.dot(place.x, place.y, 4, colours.text, effort);
  }

  // The path of the request: it grows from the centre, through the points used in each step.
  drawTrail(centre, shown) {
    const used = this.path.map((key) => shown.find((p) => p.key === key));
    if (!used.length) return;
    const { pen, colours } = this;
    const stops = [centre, ...used];
    const path = this.cutPath(stops, this.reached);
    pen.lineJoin = pen.lineCap = "round";
    for (const [colour, alpha, wide] of [
      [colours.accent, 0.16, 14],
      [colours.accent, 0.4, 7],
      [colours.text, 0.95, 2.2],
    ]) {
      pen.strokeStyle = colour;
      pen.globalAlpha = alpha;
      pen.lineWidth = wide;
      pen.beginPath();
      path.forEach((p, i) => (i ? pen.lineTo(p.x, p.y) : pen.moveTo(p.x, p.y)));
      pen.stroke();
    }
    pen.strokeStyle = colours.accent;
    this.dot(centre.x, centre.y, 4, colours.text, 1);
    // While there is work, a light keeps running along the path. It fades in and out at the ends.
    const { x, y } = this.cutPath(stops, this.signal).at(-1);
    const ends = this.reached < used.length ? 1 : Math.min(1, 4 * this.signal, 4 * (used.length - this.signal));
    const alpha = this.effort * this.light * Math.max(0, ends);
    this.dot(x, y, 12, colours.accent, 0.45 * alpha);
    this.dot(x, y, 4.5, colours.text, alpha);
  }

  // The part of the path up to a position: 1.5 is halfway between the first and the second point.
  cutPath(stops, position) {
    const whole = Math.min(Math.floor(position), stops.length - 1);
    const path = stops.slice(0, whole + 1);
    if (whole < stops.length - 1) {
      const [from, to, share] = [stops[whole], stops[whole + 1], position - whole];
      path.push({ x: from.x + (to.x - from.x) * share, y: from.y + (to.y - from.y) * share });
    }
    return path;
  }

  drawPoints(shown) {
    const { colours, pointer } = this;
    const waiting = this.path.slice(Math.floor(this.reached)); // They light up when the path arrives.
    let closest = null;
    for (const p of shown) {
      const lit = this.lit.has(p.key) && !waiting.includes(p.key);
      if (lit) this.dot(p.x, p.y, 13, colours.accent, 0.3);
      this.dot(p.x, p.y, lit ? 5 : 2.4 + 1.6 * p.near, lit ? colours.text : colours.accent, lit ? 1 : 0.55 + 0.45 * p.near);
      const away = pointer ? Math.hypot(p.x - pointer.x, p.y - pointer.y) : Infinity;
      if (away < 16 && (!closest || away < closest.away)) closest = { ...p, away };
    }
    if (closest) this.drawLabel(closest);
  }

  drawLabel({ x, y, label }) {
    const { pen, colours } = this;
    pen.font = '13px "Segoe UI", system-ui, sans-serif';
    const short = label.length > 34 ? `${label.slice(0, 33)}…` : label;
    const wide = pen.measureText(short).width + 16;
    const left = Math.max(4, Math.min(this.width - wide - 4, x - wide / 2));
    const top = y + 12 + 26 > this.height ? y - 38 : y + 12;
    pen.globalAlpha = 0.92;
    pen.fillStyle = colours.background;
    pen.strokeStyle = colours.accent;
    pen.lineWidth = 1;
    pen.beginPath();
    pen.roundRect(left, top, wide, 24, 4);
    pen.fill();
    pen.stroke();
    pen.globalAlpha = 1;
    pen.fillStyle = colours.text;
    pen.textBaseline = "middle";
    pen.fillText(short, left + 8, top + 12.5);
  }
}
