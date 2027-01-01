// Draws Orbit on a canvas: what is saved, and nothing else. Each bright point is a memory, an article,
// a conversation or a tool. Each spark around it is one of its words, and each thread is a real link.
// Linked points pull each other together, which makes the shape irregular. The points in use light up,
// and the name of a point appears under the mouse. Until somebody calls Orbit it sleeps: small dark points, no links.

const FRAME = 1000 / 60; // Fast screens do not need more, and the computer stays free for the model.
const ASLEEP = 0.015; // How fast it turns while it sleeps.
const WAKING = 1.1; // Seconds to wake up, from the centre to the outside.
const SLEEPING = 1.8; // Seconds to fall asleep.
const SPEED = { idle: 0.1, thinking: 0.45, stopping: 0.2, confirming: 0.05, loading: 0.1 };
const TILT = 0.3;
const SLIDE = 0.7; // How fast Orbit goes to another place.
const STEP = 0.5; // Seconds that the light takes from one point to the next.
const STOPS = 12; // Points of one step in the path, so that a long list does not cover everything.
const ROUNDS = 260; // Steps to find a place for the new points.
const MAX_SPARKS = 2400; // With more words, each spark stands for a few of them.
const FULL = Math.PI * 2;

// Move a value towards another a little at a time, so that nothing changes suddenly.
const ease = (from, to, seconds) => from + (to - from) * (1 - Math.exp(-5 * seconds));

const clamp = (value) => Math.max(0, Math.min(1, value));

// The same random numbers each time, so that the picture does not change between visits.
function dice(seed) {
  return () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
}

export const keyOf = (kind, id) => `${kind}:${id}`;

export default class Drawing {
  // `slot.current` is the element where Orbit should be. It may change.
  constructor(canvas, slot) {
    this.canvas = canvas;
    this.slot = slot;
    this.pen = canvas.getContext("2d");
    this.still = window.matchMedia("(prefers-reduced-motion: reduce)");
    this.bodies = new Map(); // Item to its place in space, kept so that items do not jump.
    this.points = [];
    this.links = [];
    this.sparks = [];
    this.trail = [];
    this.lit = new Set();
    this.status = "loading";
    this.turn = 0;
    this.time = 0;
    this.speed = ASLEEP;
    this.awake = false; // Somebody called Orbit.
    this.wake = 0; // From 0, asleep, to 1, awake. Each point wakes when this reaches it.
    this.effort = 0; // From 0, at rest, to 1, working.
    this.burst = 0; // From 0 to 1. It opens while Orbit speaks.
    this.focus = 0; // From 0, no path, to 1, the path stands out.
    this.reached = 0; // How many points the path has reached.
    this.signal = 0; // Where the light is on the path, also counted in points.
    this.light = 0; // How bright that light is.
    this.last = 0;
    this.pointer = null;
    this.haze = document.createElement("canvas");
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
    this.font = `13px ${read("font")}`;
    // A soft light, drawn once and then copied, because gradients are slow.
    this.haze.width = this.haze.height = 128;
    const pen = this.haze.getContext("2d");
    const glow = pen.createRadialGradient(64, 64, 0, 64, 64, 64);
    glow.addColorStop(0, this.colours.accent);
    glow.addColorStop(0.4, `${this.colours.accent}55`);
    glow.addColorStop(1, `${this.colours.accent}00`);
    pen.fillStyle = glow;
    pen.fillRect(0, 0, 128, 128);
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

  // Where Orbit should be now, in the canvas.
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
    // A memory just deleted stays until the next request, or the path would break.
    points = [...points, ...this.points.filter(({ key }) => this.lit.has(key) && !current.has(key))];
    const keys = points.map(({ kind, id }) => keyOf(kind, id));
    for (const key of this.bodies.keys()) if (!keys.includes(key)) this.bodies.delete(key);
    const first = this.bodies.size === 0;
    const talks = points.filter(({ kind }) => kind === "conversations").length;
    let talk = 0;
    const bodies = points.map(({ kind }, i) => {
      // How far from the middle: memories near it, conversations further out as they get older.
      const age = kind === "conversations" ? (talks - ++talk) / Math.max(talks, 12) : 0;
      const far = { memories: 0.56, news: 0.84, conversations: 0.74 + 0.16 * age }[kind] ?? 0.66;
      const friend = links.find((link) => link.includes(i));
      const near = !first && friend && this.bodies.get(keys[friend[0] === i ? friend[1] : friend[0]]);
      const body = this.bodies.get(keys[i]) ?? newBody(keys[i], far, near, first);
      this.bodies.set(keys[i], body);
      body.far = far;
      body.size = 1.5 + 0.22 * Math.min(links.filter((link) => link.includes(i)).length, 6);
      return body;
    });
    settle(bodies, links);
    this.points = points.map((point, i) => ({ ...point, key: keys[i], body: bodies[i] }));
    this.links = links;
    const words = points.reduce((sum, point) => sum + point.words, 0);
    this.sparks = this.points.flatMap((point, i) => scatter(point, i, Math.ceil(words / MAX_SPARKS)));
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

  // Orbit wrote a few more letters.
  speak(letters) {
    if (!this.still.matches) this.burst = Math.min(1, this.burst + 0.05 * Math.min(letters, 8));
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
      this.wake = Number(this.awake);
      for (const { body } of this.points) body.shown = 1;
      return;
    }
    const { x, y, radius } = this.place();
    this.across = ease(this.across, x, seconds * SLIDE);
    this.middle = ease(this.middle, y, seconds * SLIDE);
    this.radius = ease(this.radius, radius, seconds * SLIDE);
    this.wake = clamp(this.wake + (this.awake ? seconds / WAKING : -seconds / SLEEPING));
    this.speed = ease(this.speed, this.awake ? SPEED[this.status] : ASLEEP, seconds);
    this.effort = ease(this.effort, Number(this.working), seconds);
    this.burst = ease(this.burst, 0, seconds * 0.7);
    this.focus = ease(this.focus, Math.min(steps, 1), seconds);
    this.light = ease(this.light, 1, seconds);
    this.turn += seconds * this.speed;
    this.time += seconds;
    for (const { body } of this.points) body.shown = ease(body.shown, 1, seconds * 0.5);
    // Counted in points and not in pixels, because the lengths change as Orbit turns.
    const grown = this.reached >= steps;
    this.reached = Math.min(this.reached + seconds / STEP, steps);
    this.signal = grown ? this.signal + seconds / STEP : this.reached;
    if (grown && this.signal >= steps) this.signal = 0;
  }

  draw() {
    const { pen, width, height } = this;
    if (!width || !height) return;
    const centre = { x: this.across, y: this.middle };
    const { points, bends, sparks } = this.look(centre);
    pen.clearRect(0, 0, width, height);
    pen.lineCap = pen.lineJoin = "round";
    this.drawHaze(centre, points);
    this.drawLinks(points, bends);
    this.drawSparks(centre, points, sparks);
    // The centre wakes first, and never goes out completely.
    const heart = clamp(this.wake * 4);
    this.cloud(centre.x, centre.y, this.radius * 0.2, 0.15 + 0.25 * heart + 0.3 * this.effort + 0.3 * this.burst);
    this.dot(centre.x, centre.y, 1.5 + 0.5 * heart + 1.5 * this.effort, this.colours.text, 0.45 + 0.45 * heart);
    this.drawTrail(centre, points);
    this.drawPoints(points);
    pen.globalAlpha = 1;
  }

  // Everything as seen on the screen. `near` goes from 0, at the back, to 1.
  look(centre) {
    const { time, turn, radius } = this;
    const [sin, cos, up, flat] = [Math.sin(turn), Math.cos(turn), Math.sin(TILT), Math.cos(TILT)];
    const see = (x, y, z) => {
      const [across, back] = [x * cos + z * sin, z * cos - x * sin];
      const depth = y * up + back * flat;
      const size = radius * (1 + depth * 0.16);
      return { x: centre.x + across * size, y: centre.y + (y * flat - back * up) * size, near: (depth + 1) / 2 };
    };
    // The points float a little.
    const placed = this.points.map(({ body: { x, y, z, seed } }) => {
      const float = (n) => 0.014 * Math.sin(time * (0.5 + (seed % 7) / 12) + seed + n);
      return { x: x + float(0), y: y + float(2), z: z + float(4) };
    });
    // Each link bends through a third place, a little inside.
    const bends = this.links.map(([a, b], n) => {
      const [p, q] = [placed[a], placed[b]];
      const bend = (n % 2 ? 1 : -1) * (0.1 + (n % 5) * 0.03);
      return see(
        ((p.x + q.x) / 2 + (q.z - p.z) * bend) * 0.95,
        ((p.y + q.y) / 2) * 0.95,
        ((p.z + q.z) / 2 - (q.x - p.x) * bend) * 0.95
      );
    });
    const open = 1 + 0.16 * this.effort + 0.75 * this.burst;
    // How awake each point is: the ones near the centre wake first.
    const woken = this.points.map(({ body: { x, y, z } }) => clamp(this.wake * 3.2 - Math.hypot(x, y, z) * 2.2));
    const sparks = this.sparks.map(({ owner, x, y, z, seed }) => {
      const p = placed[owner];
      const wide = (open + 0.09 * Math.sin(time * 1.3 + seed)) * woken[owner];
      return see(p.x + x * wide, p.y + y * wide, p.z + z * wide);
    });
    const points = this.points.map((point, i) => ({
      ...point,
      ...see(placed[i].x, placed[i].y, placed[i].z),
      woken: woken[i],
    }));
    return { points, bends, sparks };
  }

  dot(x, y, radius, colour, alpha) {
    this.pen.globalAlpha = alpha;
    this.pen.fillStyle = colour;
    this.pen.beginPath();
    this.pen.arc(x, y, radius, 0, FULL);
    this.pen.fill();
  }

  cloud(x, y, size, alpha) {
    this.pen.globalAlpha = alpha;
    this.pen.drawImage(this.haze, x - size, y - size, size * 2, size * 2);
  }

  drawHaze(centre, points) {
    const { radius, effort, burst } = this;
    this.cloud(centre.x, centre.y, radius * 1.35, 0.06 + 0.14 * this.wake + 0.1 * effort + 0.12 * burst);
    for (const { x, y, body, woken } of points) this.cloud(x, y, radius * 0.2, 0.09 * body.shown * woken);
  }

  drawLinks(points, bends) {
    const { pen, colours } = this;
    const quiet = 1 - 0.3 * this.focus; // The links fade, so that the path stands out.
    pen.strokeStyle = colours.text;
    this.links.forEach(([a, b], n) => {
      // Each link grows from the point that woke first.
      const [p, q] = points[a].woken < points[b].woken ? [points[b], points[a]] : [points[a], points[b]];
      const bend = bends[n];
      const grown = q.woken;
      if (!grown) return;
      const near = (p.near + q.near) / 2;
      pen.globalAlpha = (0.12 + 0.4 * near) * quiet * Math.min(p.body.shown, q.body.shown);
      pen.lineWidth = 0.5 + 0.5 * near;
      pen.beginPath();
      pen.moveTo(p.x, p.y);
      const [x, y] = [2 * bend.x - (p.x + q.x) / 2, 2 * bend.y - (p.y + q.y) / 2];
      const cut = (from, middle, to) =>
        from * (1 - grown) ** 2 + 2 * middle * grown * (1 - grown) + to * grown ** 2;
      const turn = [p.x + (x - p.x) * grown, p.y + (y - p.y) * grown];
      pen.quadraticCurveTo(...turn, cut(p.x, x, q.x), cut(p.y, y, q.y));
      pen.stroke();
    });
  }

  // Drawn in a few groups, from the back to the front, because each stroke of the pen costs time.
  drawSparks(centre, points, seen) {
    const { pen, colours, burst } = this;
    const LIT = 4;
    const groups = Array.from({ length: LIT + 1 }, () => ({ threads: new Path2D(), sparks: new Path2D() }));
    this.sparks.forEach(({ owner, long, thread }, n) => {
      const [spark, point] = [seen[n], points[owner]];
      if (point.body.shown < 0.15 || point.woken < 0.05) return;
      // Sparks may go beyond the front and the back.
      const depth = Math.max(0, Math.min(LIT - 1, Math.floor(spark.near * LIT)));
      const group = groups[this.lit.has(point.key) ? LIT : depth];
      if (thread) {
        group.threads.moveTo(point.x, point.y);
        group.threads.lineTo(spark.x, spark.y);
      }
      const length = point.woken * (0.012 + 0.03 * long * (1 + 0.8 * burst)) * (0.6 + 0.6 * spark.near);
      group.sparks.moveTo(spark.x, spark.y);
      group.sparks.lineTo(spark.x + (spark.x - centre.x) * length, spark.y + (spark.y - centre.y) * length);
    });
    groups.forEach(({ threads, sparks }, n) => {
      const lit = n === LIT;
      pen.strokeStyle = lit ? colours.text : colours.accent;
      pen.globalAlpha = lit ? 0.4 : 0.1 + 0.07 * n;
      pen.lineWidth = 0.6;
      pen.stroke(threads);
      pen.strokeStyle = colours.text;
      pen.globalAlpha = lit ? 1 : 0.22 + 0.22 * n;
      pen.lineWidth = lit ? 2 : 1 + 0.25 * n;
      pen.stroke(sparks);
    });
  }

  // The path of the request: it grows from the centre, through the points used in each step.
  drawTrail(centre, points) {
    const used = this.path.map((key) => points.find((p) => p.key === key));
    if (!used.length || !this.wake) return;
    const { pen, colours } = this;
    const stops = [centre, ...used];
    const path = cutPath(stops, this.reached);
    for (const [colour, alpha, wide] of [
      [colours.accent, 0.16, 9],
      [colours.accent, 0.4, 4.5],
      [colours.text, 0.95, 1.6],
    ]) {
      pen.strokeStyle = colour;
      pen.globalAlpha = alpha * this.wake;
      pen.lineWidth = wide;
      pen.beginPath();
      path.forEach((p, i) => (i ? pen.lineTo(p.x, p.y) : pen.moveTo(p.x, p.y)));
      pen.stroke();
    }
    this.dot(centre.x, centre.y, 4, colours.text, this.wake);
    // While there is work, a light keeps running along the path. It fades in and out at the ends.
    const { x, y } = cutPath(stops, this.signal).at(-1);
    const ends = this.reached < used.length ? 1 : Math.min(1, 4 * this.signal, 4 * (used.length - this.signal));
    const alpha = this.effort * this.light * Math.max(0, ends);
    this.dot(x, y, 12, colours.accent, 0.45 * alpha);
    this.dot(x, y, 4.5, colours.text, alpha);
  }

  drawPoints(points) {
    const { colours, pointer } = this;
    const waiting = this.path.slice(Math.floor(this.reached)); // They light up when the path arrives.
    let closest = null;
    for (const p of points) {
      const lit = this.lit.has(p.key) && !waiting.includes(p.key);
      const size = p.body.size * (0.75 + 0.5 * p.near) * p.body.shown * (0.7 + 0.3 * p.woken);
      if (lit) this.cloud(p.x, p.y, 30, 0.9 * p.woken);
      const bright = lit ? 1 : 0.6 + 0.4 * p.near;
      this.dot(p.x, p.y, lit ? size + 1.5 * p.woken : size, colours.text, bright * (0.35 + 0.65 * p.woken));
      const away = pointer ? Math.hypot(p.x - pointer.x, p.y - pointer.y) : Infinity;
      if (away < 16 && (!closest || away < closest.away)) closest = { ...p, away };
    }
    if (closest) this.drawLabel(closest);
  }

  drawLabel({ x, y, label }) {
    const { pen, colours } = this;
    pen.font = this.font;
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

// Where a point starts: beside one it is linked to, or somewhere that depends only on its name.
function newBody(key, far, near, first) {
  let seed = 7;
  for (const letter of key) seed = (seed * 31 + letter.charCodeAt(0)) % 9973;
  const angle = (seed / 9973) * FULL;
  const y = ((seed * 13) % 199) / 99.5 - 1;
  const wide = Math.sqrt(1 - y * y) * far;
  const place = near
    ? { x: near.x + Math.cos(angle) * 0.2, y: near.y, z: near.z + Math.sin(angle) * 0.2 }
    : { x: Math.cos(angle) * wide, y: y * far, z: Math.sin(angle) * wide };
  // A new point appears little by little. When the page opens, all are already there.
  return { ...place, seed, shown: first ? 1 : 0, free: true };
}

// Links pull, and the rest pushes away. Points already in place do not move.
function settle(bodies, links) {
  if (!bodies.some(({ free }) => free)) return;
  for (let round = 0; round < ROUNDS; round++) {
    const push = bodies.map((p) => {
      if (!p.free) return null;
      const size = Math.hypot(p.x, p.y, p.z) || 0.01;
      const pull = ((p.far - size) * 5) / size;
      const sum = { x: p.x * pull, y: p.y * pull, z: p.z * pull };
      for (const q of bodies) {
        if (q === p) continue;
        const [x, y, z] = [p.x - q.x, p.y - q.y, p.z - q.z];
        const gap = Math.max(x * x + y * y + z * z, 0.0025);
        if (gap < 0.5) add(sum, x, y, z, 0.03 / gap);
      }
      return sum;
    });
    for (const [a, b] of links) {
      const [p, q] = [bodies[a], bodies[b]];
      const [x, y, z] = [q.x - p.x, q.y - p.y, q.z - p.z];
      const size = Math.hypot(x, y, z) || 0.01;
      const pull = ((size - 0.24) / size) * 0.9;
      if (push[a]) add(push[a], x, y, z, pull);
      if (push[b]) add(push[b], x, y, z, -pull);
    }
    const heat = 0.09 * (1 - round / ROUNDS); // Smaller and smaller moves, until it stops.
    bodies.forEach((p, i) => push[i] && add(p, push[i].x, push[i].y, push[i].z, heat));
  }
  for (const body of bodies) body.free = false;
}

function add(sum, x, y, z, share) {
  sum.x += x * share;
  sum.y += y * share;
  sum.z += z * share;
}

// Where each word goes: next to its point, and thrown outwards like a flame.
function scatter({ body, words }, owner, each) {
  const roll = dice(body.seed + 11);
  const bell = () => (roll() + roll() + roll() - 1.5) / 1.5;
  const size = Math.hypot(body.x, body.y, body.z) || 1;
  const spread = Math.sqrt(words);
  const wide = 0.09 + 0.016 * spread;
  return Array.from({ length: Math.ceil(words / each) }, () => {
    const out = (Math.abs(bell()) ** 1.6 * (0.1 + 0.035 * spread) - 0.03) / size;
    return {
      owner,
      x: bell() * wide + body.x * out,
      y: bell() * wide + body.y * out,
      z: bell() * wide + body.z * out,
      long: 0.35 + 1.5 * roll() ** 3,
      seed: roll() * FULL,
      thread: roll() < 0.55,
    };
  });
}

// The part of the path up to a position: 1.5 is halfway between the first and the second point.
// It bends, like the links.
function cutPath(stops, position) {
  const path = [stops[0]];
  for (let n = 0; n < stops.length - 1 && n < position; n++) {
    const [p, q, part] = [stops[n], stops[n + 1], Math.min(1, position - n)];
    const bend = n % 2 ? 0.16 : -0.16;
    const [x, y] = [(p.x + q.x) / 2 + (q.y - p.y) * bend, (p.y + q.y) / 2 - (q.x - p.x) * bend];
    for (let step = 1; step <= 14; step++) {
      const t = (part * step) / 14;
      const s = 1 - t;
      path.push({ x: s * s * p.x + 2 * s * t * x + t * t * q.x, y: s * s * p.y + 2 * s * t * y + t * t * q.y });
    }
  }
  return path;
}
