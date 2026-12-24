/* Kast3D: fristående WebGL2-motor för pilkast och repriser.
   Världen i mm: x höger, y UPP, z ut från tavlan mot kastaren, origo i bull.
   Utåt gäller tavlans mm (y nedåt). Allt är deterministiskt utifrån pilens id.
   Flygbanan bygger på James & Potts 2018, Sports Engineering (CC BY 4.0), 225 filmade kast. */
(() => {
"use strict";

const SECTORS = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5];
const RADII = [6.9, 17.1, 97.5, 108.5, 160.3, 171.7];
const COLOURS = { ringA: "#e8420f", ringB: "#2433d6", dark: "#1e1229", light: "#fff1dd", number: "#fff6ec", surround: "#140a1c" };
const REGION = [-226, -226, 452, 452];
const R_BOARD = 222, LEN = 159, COM = 48.5, G = 9810, RELEASE_Z = 2070, WAVE = 2160, ZETA = .11, MAXD = 24;
const LIGHT = norm([-0.3, 0.55, 0.78]), SH_HALF = 320, SH_DEPTH = 1200, SH_SIZE = 2048;
// "platt": ögat ovanför bull, och en skjuvning så att sittande pilar lutar synligt. Tavlans plan (z=0) påverkas inte.
const FLAT_EYE = [0, 370, 2600], SHEAR = [.1, .4];
const RAD = Math.PI / 180;

/* ---------- små hjälpare ---------- */
function norm(v) { const l = Math.hypot(...v) || 1; return v.map(x => x / l); }
const add = (a, b, k = 1) => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
const sub = (a, b) => add(a, b, -1);
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, t) => a + (b - a) * t;
const mix = (a, b, t) => a.map((v, i) => lerp(v, b[i], t));
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };
const out = t => 1 - Math.pow(1 - clamp(t), 4); // mjuk ankomst, ingen studs

function seeded(id) { // FNV + mulberry32
  let h = 2166136261;
  for (const c of String(id)) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => {
    h = h + 0x6D2B79F5 | 0;
    let t = Math.imul(h ^ h >>> 15, 1 | h);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}
let parser;
function rgb(css) { // valfri CSS-färg -> linjär rgb
  parser ||= document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  parser.clearRect(0, 0, 1, 1); parser.fillStyle = "#888"; parser.fillStyle = css; parser.fillRect(0, 0, 1, 1);
  return [...parser.getImageData(0, 0, 1, 1).data.slice(0, 3)].map(v => Math.pow(v / 255, 2.2));
}

/* ---------- pilens rörelse ---------- */
const axis = (pitch, yaw) => [Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)];

function spec(d) { // allt slumpat bestäms av id. pitch = lean: plus när fenan pekar uppåt
  const r = seeded(d.id), lean = d.lean ?? 8 + (r() - .5) * 6;
  const mm = d.mm || [0, 0];
  return {
    id: d.id, mm: [...mm], lean: d.lean, colour: d.colour || "#ffc531", p: [mm[0], -mm[1], 0],
    pitch: clamp(lean, -35, 55) * RAD, yaw: (r() - .5) * 8 * RAD, roll: r() * Math.PI / 2,
    depth: 6.5 + r() * 3, amp: (2 + 9 * r() ** 1.6) * RAD, phase: r() * 2 * Math.PI, side: .15 + r() * .75, freq: 21 + r() * 6, quiver: (3.2 + r() * 1.6) * RAD,
    spin: (.6 + r() * 3.2) * (r() < .5 ? -1 : 1), hand: -90 + r() * 260, height: 10 + r() * 150, speed: 4900 + r() * 2500,
  };
}
// vilande eller dallrande pil; tl = sekunder efter nedslaget
function stuck(s, tl = 9) {
  const q = s.quiver * Math.sin(2 * Math.PI * s.freq * tl) * Math.exp(-tl / .09) * (1 - smooth(.25, .35, tl));
  const u = axis(s.pitch - q, s.yaw + q * .35);
  return { tip: add(s.p, u, -s.depth * (1 - Math.exp(-tl / .005))), u, roll: s.roll };
}
/* Flygningen, tau 0..1 (linjär i tiden). Tyngdpunkten följer en ren kastparabel. Runt banan ligger en liten
   dämpad svängning som är olika för varje kast och har lagt sig före nedslaget, där lutningen blir lean. */
function solve(s) {
  if (s.path) return s.path;
  const end = add(s.p, axis(s.pitch, s.yaw), COM), start = [s.hand + s.p[0] * .12, s.height, RELEASE_Z];
  const T = (start[2] - end[2]) / s.speed, vy0 = (end[1] - start[1] + .5 * G * T * T) / T;
  const vx = (end[0] - start[0]) / T, vz = (end[2] - start[2]) / T, len = Math.hypot(s.speed * T, end[1] - start[1]);
  const endPath = Math.atan2(-(vy0 - G * T), Math.hypot(vx, vz)), endYaw = Math.atan2(-vx, -vz);
  return s.path = { start, end, T, vy0, vx, vz, len, need: s.pitch - endPath, endYaw };
}
function flying(s, tau) {
  const f = solve(s), t = tau * f.T, u_ = tau * f.len / WAVE;
  const w = 2 * Math.PI * u_ + s.phase, wave = s.amp * Math.exp(-2 * Math.PI * ZETA * u_) * (1 - smooth(.6, 1, tau));
  const turn = smooth(.1, 1, tau); // resten av vägen till slutvinkeln går mjukt, utan gungning
  const pitch = Math.atan2(-(f.vy0 - G * t), Math.hypot(f.vx, f.vz)) + f.need * turn + wave * Math.cos(w);
  const yaw = f.endYaw + (s.yaw - f.endYaw) * turn + wave * s.side * Math.sin(w); // lätt precession i sidled
  const u = axis(pitch, yaw);
  const com = [lerp(f.start[0], f.end[0], tau), f.start[1] + f.vy0 * t - .5 * G * t * t, lerp(f.start[2], f.end[2], tau)];
  return { tip: add(com, u, -COM), u, roll: s.roll - s.spin * (1 - tau), com };
}

/* ---------- kameror: {t, az, el, H (halvhöjd vid målet), inv (1/avstånd), flat} ---------- */
const orbit = (t, az, el, d, H) => ({ t, az: az * RAD, el: el * RAD, H, inv: 1 / d, flat: 0 });
function fromEye(eye, t, H) {
  const v = sub(eye, t), d = Math.hypot(...v);
  return { t, az: Math.atan2(v[0], v[2]), el: Math.asin(v[1] / d), H, inv: 1 / d, flat: 0 };
}
const blend = (a, b, k) => ({
  t: mix(a.t, b.t, k), az: lerp(a.az, b.az, k), el: lerp(a.el, b.el, k), H: lerp(a.H, b.H, k),
  inv: lerp(a.inv, b.inv, k), flat: lerp(a.flat, b.flat, k),
});
// tau = flygningens andel, after = sekunder efter nedslaget
function shot(name, s, tau, after) {
  const p = s ? s.p : [0, 0, 0], push = out(tau * .55 + clamp(after / .5) * .45);
  if (name === "platt") return { ...orbit([0, 0, 0], 0, 0, FLAT_EYE[2], 226), flat: 1 };
  const air = s && tau < 1 ? flying(s, tau).com : null; // pilens tyngdpunkt medan den flyger
  const pan = (rest, k) => air ? mix(rest, air, k) : rest;
  if (name === "tv") { // lång lins från sidan som panorerar in mot tavlan
    const away = 1 - smooth(.2, .95, tau);
    return orbit(pan([p[0] * .4, p[1] * .4, 55], .8 * away), -50 + 6 * push, 7, 3400, lerp(285, 225, push) + 210 * away);
  }
  if (name === "nära") { // makro vid nedslaget; först en panorering som hämtar in pilen
    const away = 1 - smooth(.2, 1, tau);
    return orbit(pan([p[0], p[1] + 8, 68], .75 * away), -54 + 8 * push, 17, lerp(900, 3000, away), lerp(132, 106, push) + 200 * away);
  }
  if (name === "följ") {
    const rest = orbit([p[0], p[1] + 4, 48], -34 + 4 * out(after / .5), 15, 640, 155);
    if (!air) return rest;
    // jaga bakom pilen: avståndet till den glider över i slutvinkeln, så att den aldrig hamnar utanför bild
    const to = norm(sub(p, air)), k = smooth(.35, 1, tau);
    const off = [Math.sin(rest.az) * Math.cos(rest.el), Math.sin(rest.el), Math.cos(rest.az) * Math.cos(rest.el)].map((v, i) => v * 640 + rest.t[i] - p[i]);
    const eye = add(air, mix(add([-85, 70, 0], to, -470), off, k)), look = mix(mix(air, p, .3), rest.t, k);
    return fromEye(eye, look, Math.hypot(...sub(eye, look)) * 155 / 640);
  }
  // spelare: bakom kastlinjen, strax över och vid sidan; följer pilen och glider närmare
  const eye = add([-520, 470, 2900], [0, -40, -200], push);
  const target = pan([p[0] * .35, p[1] * .35, 0], .8 * (1 - smooth(0, .8, tau)));
  return fromEye(eye, target, lerp(350, 245, push));
}

/* ---------- geometri: [x,y,z, nx,ny,nz, material, u, v] ---------- */
function lathe(o, profile, seg) { // profil [z, r, mat] roterad kring z
  for (let i = 0; i + 1 < profile.length; i++) {
    const [z0, r0, mat] = profile[i], [z1, r1] = profile[i + 1];
    const len = Math.hypot(z1 - z0, r1 - r0) || 1, nr = (z1 - z0) / len, nz = -(r1 - r0) / len;
    for (let j = 0; j < seg; j++) {
      const a = j / seg * 2 * Math.PI, b = (j + 1) / seg * 2 * Math.PI;
      const V = (ang, z, r) => [r * Math.cos(ang), r * Math.sin(ang), z, nr * Math.cos(ang), nr * Math.sin(ang), nz, mat, ang, z];
      o.push(...V(a, z0, r0), ...V(b, z0, r0), ...V(b, z1, r1), ...V(a, z0, r0), ...V(b, z1, r1), ...V(a, z1, r1));
    }
  }
}
function dartMesh() { // 159 mm: nål 24,5, nos 6,1, volframkropp 51,3 x 7,1, skaft 27 x 4,9, fenor
  const o = [], p = [[0, 0, 0], [7, .95, 0], [24.5, 1.45, 0], [24.5, 1.9, 1], [30.6, 3.55, 1], [36, 3.55, 1]];
  for (let z = 38; z < 72; z += 2.5) p.push([z, 3.55, 1], [z + .3, 2.95, 1], [z + .95, 2.95, 1], [z + 1.25, 3.55, 1]);
  p.push([77, 3.55, 1], [81.9, 2.7, 3], [84.5, 2.7, 3], [84.5, 2.05, 2], [106, 2.45, 2], [112, 2.45, 2], [130, 1.2, 2], [157, .7, 2], [LEN, 0, 2]);
  lathe(o, p, 24);
  const shape = [[108.7, 1.3], [135, 21.45], [155, 21.45], [LEN, 18], [LEN, 1]], mid = [142, 9];
  for (let f = 0; f < 4; f++) {
    const a = f * Math.PI / 2, c = Math.cos(a), s = Math.sin(a);
    for (let i = 0; i < shape.length; i++) {
      const A = shape[i], B = shape[(i + 1) % shape.length];
      const e = [B[0] - A[0], B[1] - A[1]];
      const dist = Math.abs(e[0] * (mid[1] - A[1]) - e[1] * (mid[0] - A[0])) / Math.hypot(...e);
      // uv.x = avstånd till ytterkanten (för bläcklinjen), uv.y = höjden från skaftet
      for (const [q, u] of [[mid, dist], [A, 0], [B, 0]])
        o.push(q[1] * c, q[1] * s, q[0], -s, c, 0, 4, u, q[1]);
    }
  }
  return o;
}
function ringMesh(o, R, z, r, mat, seg = 180) { // torus i tavlans plan
  for (let i = 0; i < seg; i++) for (let j = 0; j < 8; j++) {
    const V = (ii, jj) => {
      const a = ii / seg * 2 * Math.PI, b = jj / 8 * 2 * Math.PI, c = Math.cos(a), s = Math.sin(a), k = R + r * Math.cos(b);
      return [k * c, k * s, z + r * Math.sin(b), Math.cos(b) * c, Math.cos(b) * s, Math.sin(b), mat, a, b];
    };
    o.push(...V(i, j), ...V(i + 1, j), ...V(i + 1, j + 1), ...V(i, j), ...V(i + 1, j + 1), ...V(i, j + 1));
  }
}
const OUTER_VERTS = 2 * 180 * 48; // de två yttersta ringarna, utelämnas i "platt"
function wireMesh(radii) {
  const o = [];
  radii.forEach((R, i) => ringMesh(o, R, .5, .62, 5, i < 2 ? 64 : 200));
  for (let k = 0; k < 20; k++) { // ekrar
    const a = (9 + 18 * k) * RAD, d = [Math.sin(a), Math.cos(a)], n = [d[1], -d[0]];
    const r0 = radii[1], r1 = radii[5];
    for (let j = 0; j < 8; j++) {
      const V = (jj, r) => {
        const b = jj / 8 * 2 * Math.PI, c = Math.cos(b), s = Math.sin(b);
        return [d[0] * r + n[0] * c * .55, d[1] * r + n[1] * c * .55, .55 + s * .55, n[0] * c, n[1] * c, s, 5, 0, r];
      };
      o.push(...V(j, r0), ...V(j, r1), ...V(j + 1, r1), ...V(j, r0), ...V(j + 1, r1), ...V(j + 1, r0));
    }
  }
  ringMesh(o, R_BOARD + 3, 0, 4.5, 6); // svart fångring
  ringMesh(o, 217, .4, .55, 5);        // sifferringens tråd
  return o;
}
function speckMesh() {
  const v = [[1, 0, 0], [-.5, .87, 0], [-.5, -.87, 0], [0, 0, 1.2]], o = [];
  for (const f of [[0, 1, 3], [1, 2, 3], [2, 0, 3], [0, 2, 1]]) for (const i of f) o.push(...v[i], ...norm(v[i]), 7, 0, 0);
  return o;
}

/* ---------- shaders ---------- */
const HEAD = `#version 300 es
precision highp float; precision highp sampler2D;
`;
const COMMON = `
uniform vec3 uEye, uL;
vec3 tone(vec3 c) { vec3 s = .78 + .22 * (1. - exp(-(c - .78) / .22)); return pow(mix(c, s, step(.78, c)), vec3(1. / 2.2)); }
float hash(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
float noise(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y); }
// studiomiljö för metall: tak med mjukbox, mörkt golv, ringlampa runt tavlan, kantljus
vec3 env(vec3 r) {
  vec3 c = mix(vec3(.05, .035, .05), vec3(.42, .42, .46), smoothstep(-.5, .9, r.y));
  c += vec3(2.2, 2.1, 1.95) * pow(max(dot(r, uL), 0.), 24.);
  c += vec3(.9) * smoothstep(.09, .0, abs(r.z - .8));
  c += vec3(.5, .55, .9) * pow(max(dot(r, normalize(vec3(.95, .1, -.1))), 0.), 6.);
  return c;
}`;
const MESH_VS = HEAD + `
layout(location=0) in vec3 aPos; layout(location=1) in vec3 aNormal; layout(location=2) in vec3 aData;
uniform mat4 uVP, uModel; uniform vec2 uShear;
out vec3 vW, vN; out float vMat; out vec2 vUv;
void main() {
  vec4 w = uModel * vec4(aPos, 1.);
  vW = w.xyz; vN = mat3(uModel) * aNormal; vMat = aData.x; vUv = aData.yz;
  // lutningen i "platt" gäller bara nära tavlan, så att flygbanan inte förvrids
  gl_Position = uVP * (w + vec4(uShear * clamp(w.z, 0., 170.), 0., 0.));
}`;
const MESH_FS = HEAD + COMMON + `
in vec3 vW, vN; in float vMat; in vec2 vUv;
uniform vec3 uColor; uniform float uAlpha, uClip, uDepthOnly;
out vec4 o;
void main() {
  if (vW.z < uClip) discard;             // delen som sitter inne i tavlan
  if (uDepthOnly > .5) { o = vec4(1); return; }
  int m = int(vMat + .5);
  vec3 N = normalize(vN), V = normalize(uEye - vW);
  if (dot(N, V) < 0.) N = -N;
  vec3 R = reflect(-V, N), col; float a = 1.;
  float nl = max(dot(N, uL), 0.), rim = pow(1. - max(dot(N, V), 0.), 3.);
  if (m == 0) col = env(R) * vec3(.82, .84, .88) + .04;
  else if (m == 1) {                     // räfflad volfram
    float fw = fwidth(vUv.y) * 1.5 + 1e-4;
    float k = mix(.5 + .5 * sin(vUv.y * 9.) * sin(vUv.x * 28.), .5, clamp(fw, 0., 1.));
    col = env(R) * vec3(.52, .49, .45) * (.72 + .56 * k) + vec3(.035) * nl;
  }
  else if (m == 2) col = vec3(.012, .01, .016) + env(R) * (.1 + .2 * rim) + uColor * .02;
  else if (m == 3) col = uColor * (.3 + .7 * nl) + env(R) * .15;
  else if (m == 4) {                     // fena: matt, lite genomskinlig plast med bläckkant
    float ink = 1. - smoothstep(.8, .8 + max(fwidth(vUv.x), .25), vUv.x);
    float stripe = smoothstep(.3, .0, abs(vUv.y - 7.) - 1.);
    float lit = .52 + .55 * abs(dot(N, uL)) + .12 * N.y;
    col = mix(uColor, vec3(.93, .9, .85), stripe * .9) * lit + pow(max(dot(R, uL), 0.), 18.) * .35 + rim * .12;
    col += uColor * pow(max(dot(-V, uL), 0.), 2.) * .4;   // genomlysning
    col = mix(col, vec3(.007, .003, .012), ink);
    a = mix(.91, 1., ink);
  }
  else if (m == 5) col = env(R) * vec3(.62, .63, .66) + .05 * nl;
  else if (m == 6) col = vec3(.008, .005, .012) + env(R) * .05 * (.3 + rim);
  else col = vec3(.45, .34, .2) * (.6 + nl);
  a *= uAlpha;
  o = vec4(tone(col) * a, a);
}`;
const BOARD_VS = HEAD + `
uniform mat4 uVP; uniform float uNudge; uniform vec4 uQuad;
out vec2 vP;
void main() {
  vP = mix(uQuad.xy, uQuad.zw, vec2(gl_VertexID & 1, gl_VertexID >> 1));
  gl_Position = uVP * vec4(vP, uNudge, 1.);
}`;
const BOARD_FS = HEAD + COMMON + `
in vec2 vP;
uniform float uR[6], uNudge, uFlat, uBoard, uBlur;
uniform vec3 cA, cB, cDark, cLight, cNum, cSur, uFocus;
uniform sampler2D uNumbers, uShadow;
uniform vec4 uTips[${MAXD}], uBox; uniform int uTipCount;
uniform mat3 uLight;
out vec4 o;
const vec2 POIS[16] = vec2[](vec2(-.94,-.4), vec2(.95,-.77), vec2(-.09,-.93), vec2(.34,.29), vec2(-.92,.46), vec2(-.82,-.88),
  vec2(-.38,.28), vec2(.97,.76), vec2(.44,-.98), vec2(.54,.43), vec2(-.26,-.42), vec2(.79,.19), vec2(-.24,1.), vec2(-.81,.91), vec2(.2,.79), vec2(.14,-.14));
float shadow() {
  if (vP.x < uBox.x || vP.y < uBox.y || vP.x > uBox.z || vP.y > uBox.w) return 0.;
  vec3 l = vec3(dot(uLight[0], vec3(vP, 0)), dot(uLight[1], vec3(vP, 0)), dot(uLight[2], vec3(vP, 0)));
  vec2 uv = l.xy / ${2 * SH_HALF}. + .5;
  float zr = .5 - l.z / ${SH_DEPTH}.;
  float a = hash(gl_FragCoord.xy) * 6.283; mat2 rot = mat2(cos(a), sin(a), -sin(a), cos(a));
  float zb = 0., n = 0.;
  for (int i = 0; i < 16; i++) {
    float z = texture(uShadow, uv + rot * POIS[i] * (11. / ${2 * SH_HALF}.)).r;
    if (z < zr - .0006) { zb += z; n++; }
  }
  if (n < .5) return 0.;
  float gap = (zr - zb / n) * ${SH_DEPTH}.;     // mm mellan skuggkastare och tavla
  float rad = (.35 + gap * .03) / ${2 * SH_HALF}.;  // skarp vid spetsen, mjukare längre bort
  float s = 0.;
  for (int i = 0; i < 16; i++) s += step(texture(uShadow, uv + rot * POIS[i] * rad).r, zr - .0006);
  return s / 16. * mix(.82, .55, clamp(gap / 150., 0., 1.)) * (1. - smoothstep(220., 420., gap));
}
void main() {
  float r = length(vP), aa = max(fwidth(r), .001);
  float sh = shadow();
  float ao = 0., hole = 0.;
  for (int i = 0; i < uTipCount; i++) {
    float d = length(vP - uTips[i].xy);
    ao = max(ao, uTips[i].w * .5 * exp(-d * d / 22.));
    hole = max(hole, uTips[i].w * (1. - smoothstep(1.3, 1.3 + aa * 1.5, d)));
  }
  if (uBoard < .5) {                      // bara skugga och kontakt, genomskinligt
    // skuggan hör till tavlan, inget kladd utanför den
    o = vec4(0, 0, 0, max(max(sh * .6, ao * .75), hole * .8) * (1. - smoothstep(218., ${R_BOARD}., r))); return;
  }
  float blur = uBlur * smoothstep(25., 190., distance(vP, uFocus.xy)); // grunt skärpedjup
  float edge = aa + blur * 3.;
  float deg = degrees(atan(vP.x, vP.y)), at = mod(deg + 9., 360.) / 18.;
  float idx = floor(at), f = fract(at);
  float arc = min(f, 1. - f) * radians(18.) * r;            // mm till närmaste eker
  float other = mod(idx + (f < .5 ? -1. : 1.), 20.);
  float t = .5 + .5 * smoothstep(0., edge, arc);
  float darkness = mix(mod(other, 2.) < .5 ? 1. : 0., mod(idx, 2.) < .5 ? 1. : 0., t);
  #define IN(R) smoothstep(edge * .6, -edge * .6, r - (R))
  float ring = max(IN(uR[3]) - IN(uR[2]), IN(uR[5]) - IN(uR[4]));
  vec3 alb = mix(mix(cLight, cDark, darkness), mix(cB, cA, darkness), ring);
  alb = mix(alb, cB, IN(uR[1])); alb = mix(alb, cA, IN(uR[0]));
  alb = mix(alb, cSur, 1. - IN(uR[5]));
  float detail = (1. - blur) * clamp(1.6 - aa * 1.4, 0., 1.);
  // sisal: små fiberändar och långsammare flammighet
  float fib = noise(vP * 1.5) - .5, fine = noise(vP * 3.7 + 17.) - .5, big = noise(vP * .13) - .5;
  float face = IN(uR[5]);
  float grain = (fib * .3 + fine * .16) * detail + big * .09;
  alb *= 1. + grain * mix(.35, 1., face);
  alb += vec3(.004, .0032, .003) * max(fib + fine, 0.) * detail * face;
  // siffrorna
  float num = texture(uNumbers, vP / 452. * vec2(1, -1) + .5, blur * 3.).a;
  alb = mix(alb, cNum, num * step(r, 215.));
  // ljus: lite höjdskillnad ur sisalen, spot ovanifrån
  vec3 N = normalize(vec3((noise(vP * 1.5 + vec2(.35, 0)) - .5 - fib) * detail * .9 * face,
                          (noise(vP * 1.5 + vec2(0, .35)) - .5 - fib) * detail * .9 * face, 1.));
  float spot = mix(1.09 - .3 * smoothstep(40., 290., distance(vP, vec2(-20, 55))), 1., uFlat);
  float key = .78 * max(dot(N, uL), 0.) * (1. - sh);
  vec3 col = alb * (.43 * (1. - sh * .35) + key) * spot * (1. - ao);
  vec3 V = normalize(uEye - vec3(vP, uNudge));
  col += .012 * pow(max(dot(reflect(-V, N), uL), 0.), 8.) * face * (1. - sh);
  col = mix(col, vec3(.004), hole);
  float alpha = 1. - smoothstep(${R_BOARD}., ${R_BOARD}. + aa * 1.5, r);
  if (uFlat < .999) {                      // svart ytterfält tonar ut bakom ringen
    col *= mix(1., .62 + .38 * smoothstep(${R_BOARD + 6}., ${R_BOARD + 30}., r), step(${R_BOARD}., r) * (1. - uFlat));
    alpha = max(alpha, mix(1. - smoothstep(250., 286., r), 0., uFlat));
  }
  o = vec4(tone(col) * alpha, alpha);
}`;

/* ---------- motorn ---------- */
let supported;
class Kast3D {
  static get supported() {
    if (supported === undefined) {
      const gl = document.createElement("canvas").getContext("webgl2");
      supported = !!gl;
      gl?.getExtension("WEBGL_lose_context")?.loseContext();
    }
    return supported;
  }

  constructor(canvas, opts = {}) {
    this.canvas = canvas;
    this.board = opts.board !== false;
    this.background = opts.background || null;
    this.radii = [...(opts.radii || RADII)];
    this.colours = { ...COLOURS, ...opts.colours };
    this.region = [...(opts.region || REGION)];
    this.darts = []; this.flights = []; this.fading = []; this.tween = null; this.raf = 0; this.paused = null;
    this.cam = shot("spelare", null, 1, 9);
    this.reduced = matchMedia("(prefers-reduced-motion: reduce)");
    this.gl = canvas.getContext("webgl2", { antialias: true, alpha: true, premultipliedAlpha: true });
    if (!this.gl) throw new Error("WebGL2 saknas");
    this._lost = e => { e.preventDefault(); this.lost = true; cancelAnimationFrame(this.raf); this.raf = 0; this._finish(); };
    this._restored = () => { this.lost = false; this._init(); this._draw(); };
    this._hidden = () => {
      if (document.hidden) { cancelAnimationFrame(this.raf); this.raf = 0; this._finish(); } else this._draw();
    };
    canvas.addEventListener("webglcontextlost", this._lost);
    canvas.addEventListener("webglcontextrestored", this._restored);
    document.addEventListener("visibilitychange", this._hidden);
    this._init();
    this.resize();
    this._draw();
  }

  _init() {
    const gl = this.gl;
    const program = (vs, fs) => {
      const p = gl.createProgram();
      for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
        const s = gl.createShader(type);
        gl.shaderSource(s, src); gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) console.error("Kast3D", gl.getShaderInfoLog(s));
        gl.attachShader(p, s); gl.deleteShader(s);
      }
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) console.error("Kast3D", gl.getProgramInfoLog(p));
      const u = {};
      for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
        const name = gl.getActiveUniform(p, i).name.replace("[0]", "");
        u[name] = gl.getUniformLocation(p, name);
      }
      return { p, u };
    };
    this.mesh = program(MESH_VS, MESH_FS);
    this.face = program(BOARD_VS, BOARD_FS);
    this.empty = gl.createVertexArray();
    this.dartGeo = this._geo(dartMesh());
    this.speckGeo = this._geo(speckMesh());
    this.wireGeo = this._geo(wireMesh(this.radii));

    this.shadowTex = gl.createTexture();
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, this.shadowTex);
    gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT24, SH_SIZE, SH_SIZE);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST],
      [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    this.shadowFb = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.shadowFb);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, this.shadowTex, 0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    this._numbers();
  }

  _geo(data) {
    const gl = this.gl, vao = gl.createVertexArray(), buf = gl.createBuffer();
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW);
    for (let i = 0; i < 3; i++) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 36, i * 12); }
    gl.bindVertexArray(null);
    return { vao, buf, n: data.length / 9 };
  }

  _numbers() { // siffrorna ritas till en textur, samma läge och typsnitt som SVG-tavlan
    const gl = this.gl, c = document.createElement("canvas"), k = 1024 / 452;
    c.width = c.height = 1024;
    const g = c.getContext("2d");
    g.translate(512, 512);
    g.font = `italic 800 ${30 * k}px "Avenir Next Condensed", "Avenir Next", sans-serif`;
    g.textAlign = "center"; g.textBaseline = "middle"; g.fillStyle = "#fff";
    SECTORS.forEach((n, i) => g.fillText(n, 196 * k * Math.sin(i * 18 * RAD), (-196 * Math.cos(i * 18 * RAD) + 1) * k));
    this.numTex = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.numTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  }

  /* ---------- publikt ---------- */
  setBoard(radii, colours) {
    if (radii) this.radii = [...radii];
    if (colours) this.colours = { ...this.colours, ...colours };
    const gl = this.gl;
    gl.deleteBuffer(this.wireGeo.buf); gl.deleteVertexArray(this.wireGeo.vao);
    this.wireGeo = this._geo(wireMesh(this.radii));
    this._draw();
  }

  setRegion(region) { // mm-ytan [x, y, w, h] (y nedåt) som canvasen visar i "platt"
    this.region = [...(region || REGION)];
    this._draw();
  }

  setDarts(list) { // pilar som redan är i luften får flyga klart
    this.paused = null;
    const inAir = new Set(this.flights.map(f => f.s.id));
    this.darts = (list || []).filter(d => d.mm && !inAir.has(d.id)).map(spec);
    this._draw();
  }

  clear() {
    this.paused = null;
    this.flights.slice().forEach(f => this._cancel(f));
    this.darts = []; this.last = null;
    this._draw();
  }

  resize() { this._draw(); this._size(); }

  throwDart({ id, mm, lean, colour, duration = 620, camera = "spelare", slow = 1 }) {
    this.paused = null;
    const s = spec({ id, mm, lean, colour }), f = { s, camera, slow, start: performance.now() };
    const still = this.reduced.matches;
    f.F = still ? .25 : Math.max(.05, duration / 1000 * slow);
    f.hold = slow > 1 && !still ? .06 : 0;
    f.end = still ? .25 : f.F + f.hold + .45 * slow;
    f.still = still;
    f.from = still ? null : this.cam; // kameran glider från där den är, inget hopp
    const impact = new Promise(r => f.onImpact = r), done = new Promise(r => f.onDone = r);
    this.darts = this.darts.filter(d => d.id !== id);
    this.flights.filter(o => o.s.id === id).forEach(o => this._cancel(o));
    this.flights.push(f);
    this.last = f; this.camFlight = f; this.tween = null;
    if (document.hidden || this.lost || this.dead) this._finish(); else this._draw();
    return { impact, done, cancel: () => this._cancel(f) };
  }

  view(camera, ms = 0) {
    this.paused = null;
    this.camFlight = null;
    const focus = this.last?.s || this.darts[this.darts.length - 1] || null;
    const to = shot(camera, focus, 1, 9);
    if (ms > 0 && !this.reduced.matches && !document.hidden) this.tween = { from: this.cam, to, ms, start: performance.now() };
    else { this.tween = null; this.cam = to; }
    this._draw();
  }

  seek(t) { // för test: rita senaste kastet vid t sekunder utan klocka
    const f = this.last;
    if (!f) return;
    cancelAnimationFrame(this.raf); this.raf = 0; this.tween = null;
    this.paused = { f, t };
    if (t >= f.F) f.onImpact(true);
    if (t >= f.end) f.onDone(true);
    this._render(performance.now());
  }

  destroy() {
    if (this.dead) return;
    cancelAnimationFrame(this.raf); this.raf = 0;
    this.flights.splice(0).forEach(f => this._settle(f, false));
    this.fading = [];
    this.canvas.removeEventListener("webglcontextlost", this._lost);
    this.canvas.removeEventListener("webglcontextrestored", this._restored);
    document.removeEventListener("visibilitychange", this._hidden);
    this.dead = true;
    const gl = this.gl;
    for (const g of [this.dartGeo, this.speckGeo, this.wireGeo]) { gl.deleteBuffer(g.buf); gl.deleteVertexArray(g.vao); }
    gl.deleteVertexArray(this.empty);
    gl.deleteProgram(this.mesh.p); gl.deleteProgram(this.face.p);
    gl.deleteTexture(this.shadowTex); gl.deleteTexture(this.numTex); gl.deleteFramebuffer(this.shadowFb);
  }

  /* ---------- klocka ---------- */
  _settle(f, ok) { f.onImpact(ok); f.onDone(ok); }
  _keep(s) { this.darts = this.darts.filter(d => d.id !== s.id); this.darts.push(s); }
  _time(f, now) { return Math.max(0, (now - f.start) / 1000); }
  _pose(f, t) { return t < f.F ? flying(f.s, clamp(t / f.F)) : stuck(f.s, Math.max(0, (t - f.F - f.hold) / f.slow)); }
  _cancel(f) {
    if (!this.flights.includes(f)) return;
    this.flights = this.flights.filter(o => o !== f);
    // tona ut där pilen är i stället för att den försvinner tvärt
    if (!f.still) this.fading.push({ s: f.s, pose: this._pose(f, this._time(f, performance.now())), start: performance.now() });
    if (this.camFlight === f) this.camFlight = null;
    if (this.paused?.f === f) this.paused = null;
    this._settle(f, false);
    this._draw();
  }
  _finish() { // hoppa till slutläget (dold flik eller förlorad kontext)
    this.paused = null; this.fading = [];
    this.flights.splice(0).forEach(f => { this._keep(f.s); this.cam = shot(f.camera, f.s, 1, 9); this._settle(f, true); });
    this.camFlight = null;
    if (this.tween) { this.cam = this.tween.to; this.tween = null; }
  }
  _draw() { // begär en bildruta; inget arbete när allt står stilla
    if (this.raf || this.dead || this.lost || document.hidden) return;
    this.raf = requestAnimationFrame(now => {
      this.raf = 0;
      this._render(now);
      if (this.tween || this.flights.length || this.fading.length) this._draw();
    });
  }
  _size() {
    const c = this.canvas, dpr = Math.min(devicePixelRatio || 1, 2);
    const w = Math.round(c.clientWidth * dpr), h = Math.round(c.clientHeight * dpr);
    if (w && h && (Math.abs(c.width - w) > 1 || Math.abs(c.height - h) > 1)) { c.width = w; c.height = h; }
  }

  /* ---------- ritning ---------- */
  _camera(shakeAmp, phase) { // ger {vp, eye} för nuvarande kameraläge
    const gl = this.gl, c = this.cam, aspect = gl.drawingBufferWidth / gl.drawingBufferHeight;
    let persp, flat, eye;
    if (c.flat < 1) {
      const d = 1 / c.inv, dir = [Math.sin(c.az) * Math.cos(c.el), Math.sin(c.el), Math.cos(c.az) * Math.cos(c.el)];
      const right = norm(cross([0, 1, 0], dir)), up = cross(dir, right);
      const half = c.H * Math.max(1, 1.15 / aspect);
      let target = c.t;
      if (shakeAmp) {
        const a = half * shakeAmp;
        target = add(add(target, right, a * Math.sin(phase)), up, a * Math.cos(phase * 1.37));
      }
      eye = add(target, dir, d);
      const near = Math.max(20, d - 2700), far = d + 2600, fy = d / half;
      const A = (far + near) / (near - far), B = 2 * far * near / (near - far);
      const tx = -dot(right, eye), ty = -dot(up, eye), tz = -dot(dir, eye);
      persp = [ // projektion * vy, kolumnvis
        right[0] * fy / aspect, up[0] * fy, dir[0] * A, -dir[0],
        right[1] * fy / aspect, up[1] * fy, dir[1] * A, -dir[1],
        right[2] * fy / aspect, up[2] * fy, dir[2] * A, -dir[2],
        tx * fy / aspect, ty * fy, tz * A + B, -tz];
    }
    if (c.flat > 0) { // z=0 avbildas exakt på regionen, som SVG:ns viewBox (meet)
      const [rx, ry, rw, rh] = this.region, cx = rx + rw / 2, cy = -(ry + rh / 2);
      const hh = Math.max(rh / 2, rw / 2 / aspect), hw = hh * aspect;
      const [ex, ey, d] = FLAT_EYE, near = 120, far = d + 800;
      const A = (far + near) / (near - far), B = 2 * far * near / (near - far);
      flat = [d / hw, 0, 0, 0, 0, d / hh, 0, 0,
        (cx - ex) / hw, (cy - ey) / hh, A, -1,
        -cx * d / hw, -cy * d / hh, -A * d + B, d];
      eye = eye ? mix(eye, FLAT_EYE, c.flat) : FLAT_EYE;
    }
    const vp = new Float32Array(persp && flat ? mix(persp, flat, c.flat) : flat || persp);
    return { vp, eye };
  }

  _render(now) {
    if (this.lost || this.dead) return;
    const gl = this.gl;
    this._size();
    let nudge = 0, shake = 0, camState = null;
    const casters = [], solid = [], ghosts = [], tips = [], specks = [];
    const seek = this.paused;
    const flights = seek ? [seek.f] : [...this.flights];
    const skip = new Set(flights.map(f => f.s.id));
    for (const s of this.darts) if (!skip.has(s.id)) {
      const item = { s, pose: stuck(s) };
      solid.push(item); casters.push(item); tips.push([s, 1]);
    }
    this.fading = this.fading.filter(g => now - g.start < 160);
    for (const g of this.fading) ghosts.push({ s: g.s, pose: g.pose, alpha: 1 - (now - g.start) / 160 });

    for (const f of flights) {
      const { s } = f, t = seek ? Math.max(0, seek.t) : this._time(f, now);
      const tau = clamp(t / f.F), tl = Math.max(0, (t - f.F - f.hold) / f.slow), hit = t >= f.F;
      if (f === this.camFlight || seek) {
        camState = shot(f.camera, s, f.still ? 1 : tau, f.still ? 9 : tl);
        if (f.from && !seek && t < .28) camState = blend(f.from, camState, out(t / .28));
      }
      const flatness = (camState || this.cam).flat;
      if (f.still) { // reducerad rörelse: tona bara in
        const d = { s, pose: stuck(s), alpha: tau };
        (tau < 1 ? ghosts : solid).push(d); casters.push(d); tips.push([s, tau]);
      } else {
        const here = this._pose(f, t);
        casters.push({ s, pose: here });
        // i "platt" kommer pilen nära ögat: oskarp som i en lins, och tonar in de första bildrutorna
        const soft = here.com ? flatness * Math.max(0, here.com[2] - 500) * .0017 : 0;
        const fade = lerp(1, smooth(0, .12, tau), flatness);
        if (soft < .6 && fade > .99) solid.push({ s, pose: here });
        if (t < f.end - .1) { // rörelseoskärpa: spår över ungefär en bildruta
          // när kameran jagar pilen står pilen nästan still i bild, alltså ingen suddning då
          const chasing = f.camera === "följ" && f === this.camFlight ? 1 - smooth(.55, .9, tau) : 0;
          // nära ögat rör sig bilden fort: kortare slutartid och tätare prov, annars syns enskilda kopior
          const n = soft > .6 ? 24 : 20, shutter = (1 - chasing) / lerp(75, 130, flatness);
          for (let i = n; i >= (soft > .6 || fade <= .99 ? 0 : 1); i--) {
            const then = t - shutter * i / n;
            if (then < 0 || (f.hold && t >= f.F && t < f.F + f.hold)) continue;
            let pose = this._pose(f, then), alpha = .13 * (1 - i / (n + 1));
            if (soft > .6 || fade <= .99) {
              const a = i * 2.4, r = soft * Math.sqrt((i + .5) / (n + 1));
              pose = { ...pose, tip: add(pose.tip, [Math.cos(a), Math.sin(a), 0], r) };
              alpha = fade * clamp(.2 / (1 + soft * .2), .09, .2);
            } else if (Math.hypot(...sub(add(pose.tip, pose.u, LEN), add(here.tip, here.u, LEN))) < 1.5) continue;
            ghosts.push({ s, pose, alpha });
          }
        }
        if (hit) {
          tips.push([s, smooth(0, .02, tl)]);
          if (flatness < .5) {
            nudge += -1.3 * Math.exp(-tl / .05) * Math.sin(2 * Math.PI * 17 * tl);
            if (tl < .28) shake = Math.max(shake, .55 * (1 - tl / .28));
          }
          if (tl < .26) specks.push([s, tl]);
        }
      }
      if (!seek) {
        if (hit) f.onImpact(true);
        if (t >= f.end) {
          this.flights = this.flights.filter(o => o !== f);
          this._keep(s);
          if (this.camFlight === f) this.camFlight = null;
          f.onDone(true);
        }
      }
    }
    if (camState) this.cam = camState;
    else if (this.tween) {
      const k = (now - this.tween.start) / this.tween.ms;
      this.cam = blend(this.tween.from, this.tween.to, out(k));
      if (k >= 1) { this.cam = this.tween.to; this.tween = null; }
    }

    const c = this.cam, W = gl.drawingBufferWidth, H = gl.drawingBufferHeight;
    const { vp, eye } = this._camera(.028 * shake * shake, (now / 1000 + (seek ? seek.t : 0)) * 190);
    const lr = norm(cross([0, 1, 0], LIGHT)), lu = cross(LIGHT, lr);
    const lightVP = new Float32Array([
      lr[0] / SH_HALF, lu[0] / SH_HALF, -2 * LIGHT[0] / SH_DEPTH, 0,
      lr[1] / SH_HALF, lu[1] / SH_HALF, -2 * LIGHT[1] / SH_DEPTH, 0,
      lr[2] / SH_HALF, lu[2] / SH_HALF, -2 * LIGHT[2] / SH_DEPTH, 0, 0, 0, 0, 1]);

    const M = this.mesh, u = M.u;
    const dart = ({ s, pose }, alpha = 1) => {
      const x = norm(cross([0, 1, 0], pose.u)), y = cross(pose.u, x), cr = Math.cos(pose.roll), sr = Math.sin(pose.roll);
      const xr = add(x.map(v => v * cr), y, sr), yr = add(y.map(v => v * cr), x, -sr);
      gl.uniformMatrix4fv(u.uModel, false, [...xr, 0, ...yr, 0, ...pose.u, 0, pose.tip[0], pose.tip[1], pose.tip[2] + (pose.com ? 0 : nudge), 1]);
      s.rgb ||= rgb(s.colour);
      gl.uniform3fv(u.uColor, s.rgb);
      gl.uniform1f(u.uAlpha, alpha);
      gl.drawArrays(gl.TRIANGLES, 0, this.dartGeo.n);
    };

    // 1. skuggkarta, och ytan på tavlan där skuggor kan hamna
    const box = [1e4, 1e4, -1e4, -1e4];
    for (const { pose } of casters) for (const k of [0, 30, 80, 110, LEN]) {
      const q = add(pose.tip, pose.u, k), z = Math.max(q[2], 0) / LIGHT[2], pad = 26 + z * .1;
      if (q[2] > 500) continue;
      const x = q[0] - LIGHT[0] * z, y = q[1] - LIGHT[1] * z;
      box[0] = Math.min(box[0], x - pad); box[1] = Math.min(box[1], y - pad);
      box[2] = Math.max(box[2], x + pad); box[3] = Math.max(box[3], y + pad);
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.shadowFb);
    gl.viewport(0, 0, SH_SIZE, SH_SIZE);
    gl.disable(gl.BLEND); gl.disable(gl.CULL_FACE); gl.enable(gl.DEPTH_TEST); gl.depthMask(true);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, null);
    gl.clear(gl.DEPTH_BUFFER_BIT);
    gl.useProgram(M.p);
    gl.uniformMatrix4fv(u.uVP, false, lightVP);
    gl.uniform1f(u.uDepthOnly, 1); gl.uniform1f(u.uClip, nudge - .1); gl.uniform2f(u.uShear, 0, 0);
    gl.bindVertexArray(this.dartGeo.vao);
    for (const item of casters) dart(item);

    // 2. bilden
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, W, H);
    const bg = this.background;
    if (bg) {
      if (this.bgCache?.css !== bg) this.bgCache = { css: bg, v: rgb(bg).map(v => Math.pow(v, 1 / 2.2)) };
      gl.clearColor(...this.bgCache.v, 1);
    } else gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

    // tavlan, eller bara skuggytan (liten) när tavlan är dold
    const quad = this.board ? [-330, -330, 330, 330] : box;
    if (quad[0] < quad[2]) {
      const F = this.face, v = F.u;
      gl.useProgram(F.p);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, this.shadowTex);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.numTex);
      gl.uniform1i(v.uNumbers, 0); gl.uniform1i(v.uShadow, 1);
      gl.uniformMatrix4fv(v.uVP, false, vp);
      gl.uniform4fv(v.uQuad, quad);
      gl.uniform3fv(v.uEye, eye); gl.uniform3fv(v.uL, LIGHT);
      gl.uniform1fv(v.uR, this.radii);
      gl.uniform1f(v.uNudge, nudge); gl.uniform1f(v.uFlat, c.flat); gl.uniform1f(v.uBoard, this.board ? 1 : 0);
      gl.uniform1f(v.uBlur, clamp((150 - c.H) / 45) * (1 - c.flat));
      gl.uniform3fv(v.uFocus, c.t);
      const key = JSON.stringify(this.colours);
      if (this.colKey !== key) { this.colKey = key; this.lin = Object.fromEntries(Object.entries(this.colours).map(([k, x]) => [k, rgb(x)])); }
      gl.uniform3fv(v.cA, this.lin.ringA); gl.uniform3fv(v.cB, this.lin.ringB); gl.uniform3fv(v.cDark, this.lin.dark);
      gl.uniform3fv(v.cLight, this.lin.light); gl.uniform3fv(v.cNum, this.lin.number); gl.uniform3fv(v.cSur, this.lin.surround);
      const shown = tips.slice(-MAXD), tipData = new Float32Array(MAXD * 4);
      shown.forEach(([s, w], i) => tipData.set([s.p[0], s.p[1], 0, w], i * 4));
      gl.uniform4fv(v.uTips, tipData); gl.uniform1i(v.uTipCount, shown.length);
      gl.uniform4fv(v.uBox, box);
      gl.uniformMatrix3fv(v.uLight, false, [...lr, ...lu, ...LIGHT]);
      gl.bindVertexArray(this.empty);
      gl.depthMask(this.board);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.depthMask(true);
    }

    gl.useProgram(M.p);
    gl.uniformMatrix4fv(u.uVP, false, vp);
    gl.uniform3fv(u.uEye, eye); gl.uniform3fv(u.uL, LIGHT);
    gl.uniform1f(u.uDepthOnly, 0);
    gl.uniform2f(u.uShear, SHEAR[0] * c.flat, SHEAR[1] * c.flat);
    if (this.board) {
      gl.uniform1f(u.uClip, -1e4); gl.uniform1f(u.uAlpha, 1);
      gl.uniformMatrix4fv(u.uModel, false, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, nudge, 1]);
      gl.bindVertexArray(this.wireGeo.vao);
      gl.drawArrays(gl.TRIANGLES, 0, this.wireGeo.n - (c.flat > .5 ? OUTER_VERTS : 0));
    }
    gl.uniform1f(u.uClip, nudge - .1);
    gl.bindVertexArray(this.dartGeo.vao);
    for (const item of solid) dart(item);
    gl.depthMask(false);
    for (const item of ghosts) dart(item, item.alpha);
    gl.depthMask(true);
    if (specks.length) { // några få sisalfibrer
      gl.bindVertexArray(this.speckGeo.vao);
      gl.uniform1f(u.uClip, -1e4);
      for (const [s, tl] of specks) {
        const r = seeded(s.id + "s");
        for (let i = 0; i < 6; i++) {
          const a = r() * 6.283, sp = 40 + r() * 90, size = .45 + r() * .5;
          const x = s.p[0] + Math.cos(a) * sp * tl, y = s.p[1] + Math.sin(a) * sp * tl - .5 * G * .25 * tl * tl;
          const z = (60 + r() * 90) * tl * (1 - tl * 1.6);
          gl.uniformMatrix4fv(u.uModel, false, [size * Math.cos(a), size * Math.sin(a), 0, 0, -size * .3 * Math.sin(a), size * .3 * Math.cos(a), 0, 0, 0, 0, size * .3, 0, x, y, z + .8, 1]);
          gl.uniform1f(u.uAlpha, 1 - smooth(.1, .26, tl));
          gl.drawArrays(gl.TRIANGLES, 0, this.speckGeo.n);
        }
      }
    }
    gl.bindVertexArray(null);
  }
}

window.Kast3D = Kast3D;
})();
