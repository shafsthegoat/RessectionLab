'use strict';
// Keys, instrument labels, vector helpers and the drawn camera, shared by the hidden Sandbox drivers.

const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const keyCodes = {KeyW: ['w', 87], KeyS: ['s', 83], KeyG: ['g', 71], Space: [' ', 32], ArrowLeft: ['ArrowLeft', 37],
  ArrowRight: ['ArrowRight', 39], ArrowUp: ['ArrowUp', 38], ArrowDown: ['ArrowDown', 40], Tab: ['Tab', 9], KeyX: ['x', 88], ShiftLeft: ['Shift', 16], KeyF: ['f', 70], KeyK: ['k', 75],
  KeyL: ['l', 76], KeyQ: ['q', 81], KeyE: ['e', 69], KeyI: ['i', 73], KeyR: ['r', 82]};

const SESSION_TOOLS = {cusa: 'CUSA / ultrasonic aspirator', brain_retractor: 'Brain retractor', frazier_suction: 'Frazier suction',
  irrigation: 'Irrigation', micro_scissors: 'Micro scissors', bipolar_forceps: 'Bipolar forceps', tumor_forceps: 'Tumor forceps', cranial_drill: 'Cranial drill',
  craniotome: 'Craniotome', bone_flap_holder: 'Bone flap holder', dural_scissors: 'Dural scissors', periosteal_elevator: 'Periosteal elevator', scalpel: 'Scalpel'};
const arrowFor = deg => { const a = ((deg % 360) + 360) % 360; return a < 45 || a >= 315 ? 'ArrowRight' : a < 135 ? 'ArrowUp' : a < 225 ? 'ArrowLeft' : 'ArrowDown'; };
const sub3 = (a, b) => a.map((v, i) => v - b[i]);
const dot3 = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0);
const norm3 = a => Math.hypot(...a);
const lateralOf = (v, axis) => { const d = dot3(v, axis); return v.map((x, i) => x - d * axis[i]); };

/** The arrow-key velocities (mm per second) from two measured presses, and the key times that move the tip by `delta`. */
function arrowSolve(e1, e2, delta) {
  const a11 = dot3(e1, e1), a12 = dot3(e1, e2), a22 = dot3(e2, e2), b1 = dot3(e1, delta), b2 = dot3(e2, delta);
  const det = a11 * a22 - a12 * a12;
  if (!(Math.abs(det) > 1e-9)) return null;
  return {right: (b1 * a22 - b2 * a12) / det, up: (a11 * b2 - a12 * b1) / det};
}

/** Key times (s) a, b, c with a*e1 + b*e2 + c*e3 = delta, or null when the three directions do not span space. */
function solve3([e1, e2, e3], delta) {
  const det = (a, b, c) => a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]);
  const d = det(e1, e2, e3), scale = norm3(e1) * norm3(e2) * norm3(e3);
  if (!(scale > 0) || Math.abs(d) < 1e-3 * scale) return null;
  return [det(delta, e2, e3) / d, det(e1, delta, e3) / d, det(e1, e2, delta) / d];
}

class SessionOver extends Error {}

/** The usability, Bring and access checks send printable key text and read the engine's newest pose.
 * Timed sessions track held keys separately and can require the drawn pose instead. */
function probeControls({js, q, send, wait}) {
  const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
    windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1], ...(down && keyCodes[code][0].length === 1 ? {text: keyCodes[code][0]} : {})});
  const holdKey = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
  const point = (x, y) => send('dispatchMouseEvent', {type: 'mouseMoved', x, y, button: 'none', buttons: 0, clickCount: 0});
  const now = () => js('performance.now()');
  const ui = () => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,text:s.querySelector('.sandbox-status')?.textContent??''}:null})()`);
  const episode = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;const n=r.poses.newest;return {id:r.id,paused:r.paused,newest:n?{right:n.slots.right,left:n.slots.left}:null}})()`);
  const pose = async slot => (await episode())?.newest?.[slot];
  const cap = slot => slot[0].toUpperCase() + slot.slice(1) + ' hand';
  const text = label => js(`(()=>{const e=document.querySelector('[aria-label=${q(label)}]');return e?e.textContent.trim():null})()`);
  const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
  const selectHand = async slot => {
    if ((await selectedHand()) === slot + ' hand') return;
    await keyTo('Tab', true); await keyTo('Tab', false);
    await wait(async () => (await selectedHand()) === slot + ' hand', 'Tab selects the ' + slot + ' hand', 10000);
  };
  const surfaceAt = (x, y) => js(`(()=>{let out=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x:${x},y:${y},reply:p=>{out=p}}}));return out})()`);
  const field = () => js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();return {left:r.left,top:r.top,w:r.width,h:r.height}})()`);
  return {keyTo, holdKey, point, now, ui, episode, pose, cap, text, selectedHand, selectHand, surfaceAt, field};
}

const dist = (a, b) => norm3(sub3(a, b));

/** The operative camera as the field drew it (`data-steer-projection`) and its pane, read from the page. */
const fieldCamera = (js, withTarget = false) => js(`(()=>{const el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect();
  const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
  const f=norm(sub(pr.target,pr.position)),u=norm(sub(pr.up,f.map(x=>x*dot(pr.up,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
  return {position:pr.position,${withTarget ? "target:pr.target," : ""}forward:f,up:u,right:r,fov:pr.verticalFovDeg,rect:[rect.left,rect.top,rect.right,rect.bottom]}})()`);

/** Unclamped screen coordinates. Session steering applies its own inset after projection. */
function pixelOf(cam, point) {
  const rel = sub3(point, cam.position), depth = dot3(rel, cam.forward);
  const scale = ((cam.rect[3] - cam.rect[1]) / 2) / Math.tan(cam.fov * Math.PI / 360) / depth;
  return {x: (cam.rect[0] + cam.rect[2]) / 2 + dot3(rel, cam.right) * scale, y: (cam.rect[1] + cam.rect[3]) / 2 - dot3(rel, cam.up) * scale};
}

/** Reuse a recorded screen ray at the original working depth, across
 * pane layouts. Both cameras and the depth anchor are in RAS mm. */
function workingPixel(from, to, anchor, pixel) {
  const depth = dot3(sub3(anchor, from.position), from.forward);
  const [l, t, r, b] = from.rect;
  const scale = 2 * Math.tan(from.fov * Math.PI / 360) * depth / (b - t);
  if (!(depth > 0 && scale > 0 && pixel.x >= l && pixel.x < r && pixel.y >= t && pixel.y < b))
    throw Error('The recorded working pixel is outside the original view.');
  const u = (pixel.x - (l + r) / 2) * scale, v = ((t + b) / 2 - pixel.y) * scale;
  const point = from.position.map((value, i) => value + depth * from.forward[i] + u * from.right[i] + v * from.up[i]);
  const projected = pixelOf(to, point), x = Math.round(projected.x), y = Math.round(projected.y);
  if (!(dot3(sub3(point, to.position), to.forward) > 0 &&
        x >= to.rect[0] && x < to.rect[2] && y >= to.rect[1] && y < to.rect[3]))
    throw Error('The original working site is outside the new view.');
  return {source: {x: pixel.x, y: pixel.y}, pointRasMm: point, chosen: {x, y}};
}

/** An independent check of the approach rule (sandbox.ts `clearanceRule`: centre disc 0.2 of the pane height; shaft 35-80 mm half-width 2.5 mm,
 * handle to 190 mm half-width 9 mm): whether the instrument whose tip is at `tip` with shaft `axis` keeps the central region around `point` clear. */
function centreClearance(cam, point, tip, axis) {
  const height = cam.rect[3] - cam.rect[1];
  const px = p => { const rel = sub3(p, cam.position), depth = dot3(rel, cam.forward); if (!(depth > 1)) return null;
    const scale = (height / 2) / Math.tan(cam.fov * Math.PI / 360) / depth; return {x: dot3(rel, cam.right) * scale, y: -dot3(rel, cam.up) * scale, scale}; };
  const at = px(point);
  if (!at) return {clear: true, marginPx: null, note: 'working point not in front of the camera'};
  const radius = .2 * height, n = axis.map(v => v / norm3(axis));
  let margin = Infinity;
  for (let s = 35; s <= 190; s += 5) {
    const p = px(tip.map((v, i) => v - n[i] * s));
    if (!p) continue;
    margin = Math.min(margin, Math.hypot(p.x - at.x, p.y - at.y) - (s <= 80 ? 2.5 : 9) * p.scale - radius);
  }
  return {clear: margin >= 0, marginPx: Number.isFinite(margin) ? Math.round(margin) : null, radiusPx: Math.round(radius)};
}

module.exports = {delay, keyCodes, SESSION_TOOLS, arrowFor, sub3, dot3, norm3, lateralOf, dist, probeControls, fieldCamera, pixelOf, workingPixel, centreClearance, SessionOver, arrowSolve, solve3};
