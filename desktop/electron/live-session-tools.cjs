'use strict';
// Keys, instrument labels, vector helpers and the drawn camera, shared by the hidden Sandbox drivers.

const {shaft} = require('./live-scenario.cjs');

const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const keyCodes = {KeyW: ['w', 87], KeyS: ['s', 83], KeyG: ['g', 71], Space: [' ', 32], ArrowLeft: ['ArrowLeft', 37],
  ArrowRight: ['ArrowRight', 39], ArrowUp: ['ArrowUp', 38], ArrowDown: ['ArrowDown', 40], Tab: ['Tab', 9], KeyX: ['x', 88], ShiftLeft: ['Shift', 16], KeyF: ['f', 70], KeyK: ['k', 75],
  KeyL: ['l', 76], KeyQ: ['q', 81], KeyE: ['e', 69], KeyI: ['i', 73], KeyR: ['r', 82], Enter: ['Enter', 13], Escape: ['Escape', 27]};

const SESSION_TOOLS = {cusa: 'CUSA / ultrasonic aspirator', brain_retractor: 'Brain retractor', frazier_suction: 'Frazier suction',
  irrigation: 'Irrigation', micro_scissors: 'Micro scissors', bipolar_forceps: 'Bipolar forceps', tumor_forceps: 'Tumor forceps', membrane_forceps: 'Membrane forceps', cranial_drill: 'Cranial drill',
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


// ---- Sandbox usability check (--sandbox --usability) -------------------------------------------------------------------------
// The batch of December 13 (F, the two-hand sentences, the depth cue, the hold texts) on the production controls with trusted input
// only: (1) the left hand from the tray to the retractor, F, advance to "touching", G; (2) the right hand to the membrane forceps with the
// pointer over the dural flap, F, advance, G, X or G to release. Each step records what the cards and the cue said. Nothing is faked: a
// hold that did not form is reported as it is.
/** The operative camera as the field drew it (`data-steer-projection`) and its pane, read from the page. */
const fieldCamera = js => js(`(()=>{const el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect();
  const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
  const f=norm(sub(pr.target,pr.position)),u=norm(sub(pr.up,f.map(x=>x*dot(pr.up,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
  return {position:pr.position,forward:f,up:u,right:r,fov:pr.verticalFovDeg,width:rect.width,height:rect.height,rect:[rect.left,rect.top,rect.right,rect.bottom]}})()`);
/** An independent check of the approach rule (sandbox.ts `clearanceRule`: centre disc 0.2 of the pane height; shaft 35-80 mm half-width 2.5 mm,
 * handle to 190 mm half-width 9 mm): whether the instrument whose tip is at `tip` with shaft `axis` keeps the central region around `point` clear. */
function centreClearance(cam, point, tip, axis) {
  const px = p => { const rel = sub3(p, cam.position), depth = dot3(rel, cam.forward); if (!(depth > 1)) return null;
    const scale = (cam.height / 2) / Math.tan(cam.fov * Math.PI / 360) / depth; return {x: dot3(rel, cam.right) * scale, y: -dot3(rel, cam.up) * scale, scale}; };
  const at = px(point);
  if (!at) return {clear: true, marginPx: null, note: 'working point not in front of the camera'};
  const radius = .2 * cam.height, n = axis.map(v => v / norm3(axis));
  let margin = Infinity;
  for (let s = 35; s <= 190; s += 5) {
    const p = px(tip.map((v, i) => v - n[i] * s));
    if (!p) continue;
    margin = Math.min(margin, Math.hypot(p.x - at.x, p.y - at.y) - (s <= 80 ? 2.5 : 9) * p.scale - radius);
  }
  return {clear: margin >= 0, marginPx: Number.isFinite(margin) ? Math.round(margin) : null, radiusPx: Math.round(radius)};
}

module.exports = {delay, keyCodes, SESSION_TOOLS, arrowFor, sub3, dot3, norm3, lateralOf, fieldCamera, centreClearance, SessionOver, arrowSolve, solve3};
