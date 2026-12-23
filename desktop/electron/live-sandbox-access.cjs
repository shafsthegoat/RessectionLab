'use strict';
// The --access-check stages: see it, cannot reach it, change the exposure, reach it.

const {shaft} = require('./live-scenario.cjs');
const {summarizeEpisode, installSessionRecorder} = require('./live-session-page.cjs');
const {delay, keyCodes, lateralOf, arrowSolve} = require('./live-session-tools.cjs');

// --sandbox --access-check STAGE: "see it, cannot reach it, change the exposure, reach it" through the production controls (unit X1). STAGE names what to run
// (census, steer, ...); every step records the hand cards' exact text, the status line, the episode's tick windows, load and swap, and a still.
async function sandboxAccess({js, q, press, wait, send, shot, log, size, stage, options = {}}) {
  const os = require('node:os'), {execSync} = require('node:child_process');
  const out = {stage, steps: [], stills: [], size, error: null};
  const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
    windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1], ...(down && keyCodes[code][0].length === 1 ? {text: keyCodes[code][0]} : {})});
  const holdKey = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
  const mouse = (type, x, y) => send('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' ? 'none' : 'left', buttons: 0, clickCount: 0});
  const now = () => js('performance.now()');
  const ui = () => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,text:s.querySelector('.sandbox-status')?.textContent??''}:null})()`);
  const episode = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;const n=r.poses.newest;return {id:r.id,paused:r.paused,newest:n?{right:n.slots.right,left:n.slots.left}:null}})()`);
  const pose = async slot => (await episode())?.newest?.[slot];
  const cap = slot => slot[0].toUpperCase() + slot.slice(1) + ' hand';
  const text = label => js(`(()=>{const e=document.querySelector('[aria-label=${q(label)}]');return e?e.textContent.trim():null})()`);
  const cardText = slot => js(`(()=>{const c=[...document.querySelectorAll('.sandbox-hand')].find(e=>e.querySelector('.sandbox-hand-pick strong')?.textContent.trim().toLowerCase().startsWith(${q(slot)}));
    return c?[...c.querySelectorAll('small')].map(e=>e.textContent.trim()).filter(Boolean):null})()`);
  const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button, .sandbox-hand-pick')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
  const selectHand = async slot => {
    const want = slot + ' hand';
    const cur = async () => (await js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`));
    if ((await cur()) === want) return;
    await keyTo('Tab', true); await keyTo('Tab', false);
    // Tab takes the other hand from the field or the page; a button the user just clicked keeps Tab for keyboard navigation (sandboxHotkey), so the user
    // clicks the hand's card instead: the same click a user makes.
    try { await wait(async () => (await cur()) === want, 'Tab selects the ' + slot + ' hand', 1500); return; } catch {}
    const r = await js(`(()=>{const b=[...document.querySelectorAll('.sandbox-hand-pick')].find(e=>e.querySelector('strong')?.textContent.trim().toLowerCase().startsWith(${q(slot)}));if(!b)return null;const r=b.getBoundingClientRect();return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)}})()`);
    if (r) for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) await send('dispatchMouseEvent', {type, x: r.x, y: r.y, button: type === 'mouseMoved' ? 'none' : 'left', buttons: type === 'mousePressed' ? 1 : 0, clickCount: type === 'mouseMoved' ? 0 : 1});
    await wait(async () => (await cur()) === want, 'the ' + slot + ' hand card selects the hand', 10000);
  };
  const surfaceAt = (x, y) => js(`(()=>{let out=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x:${x},y:${y},reply:p=>{out=p}}}));return out})()`);
  const field = () => js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();return {left:r.left,top:r.top,w:r.width,h:r.height}})()`);
  const camera = () => js(`(()=>{const el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect();
    const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
    const f=norm(sub(pr.target,pr.position)),u=norm(sub(pr.up,f.map(x=>x*dot(pr.up,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
    return {position:pr.position,target:pr.target,forward:f,up:u,right:r,fov:pr.verticalFovDeg,rect:[rect.left,rect.top,rect.right,rect.bottom]}})()`);
  const dist = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
  const still = async name => { const row = await shot(name); out.stills.push(row); return row; };
  const pixelOf = (cam, point) => {
    const rel = point.map((v, i) => v - cam.position[i]), dot = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0), depth = dot(rel, cam.forward);
    const scale = ((cam.rect[3] - cam.rect[1]) / 2) / Math.tan(cam.fov * Math.PI / 360) / depth;
    return {x: (cam.rect[0] + cam.rect[2]) / 2 + dot(rel, cam.right) * scale, y: (cam.rect[1] + cam.rect[3]) / 2 - dot(rel, cam.up) * scale};
  };
  /** The episode's rate windows since `from` (renderer ms): the tick percentiles the engine reported, the machine's load and swap. */
  const rates = async from => {
    const rows = await js(`(globalThis.__resectionlabEpisode?.log?.rates??[]).filter(r=>r.at>=${from}).map(r=>({at:Math.round(r.at),tps:r.ticksPerSecond,tick:r.tickMs,behind:r.behindTicks}))`).catch(() => []);
    const p = key => rows.map(r => r.tick?.[key]).filter(Number.isFinite).sort((a, b) => a - b);
    const median = a => a.length ? a[Math.floor(a.length / 2)] : null;
    // the worst 10 s window: the largest p95 among the reports whose times fall within some 10 s span (a report covers about 2 s)
    let worst = null;
    for (const r of rows) { const span = rows.filter(x => x.at >= r.at && x.at < r.at + 10000), v = Math.max(...span.map(x => x.tick?.p95 ?? 0)); if (!worst || v > worst.p95) worst = {from: r.at, p95: v, windows: span.length}; }
    let swap = null; try { swap = execSync('sysctl -n vm.swapusage').toString().trim(); } catch {}
    return {windows: rows.length, tickP50Ms: median(p('p50')), tickP95Ms: median(p('p95')), tickP95MaxMs: p('p95').at(-1) ?? null, worst10s: worst, tpsMedian: median(rows.map(r => r.tps).filter(Number.isFinite).sort((a, b) => a - b)),
      behindMax: Math.max(0, ...rows.map(r => r.behind ?? 0)), load: os.loadavg().map(v => +v.toFixed(2)), swap};
  };
  let stepFrom = 0;
  const begin = async () => { stepFrom = await now(); };
  /** Record a step: the two hand cards' exact text, the status line, tick windows since `begin`, then a still. */
  const step = async (name, extra = {}, stillName = null) => {
    const row = {name, ...extra, cards: {left: await cardText('left'), right: await cardText('right')}, status: (await ui())?.text ?? null, tick: await rates(stepFrom),
      hands: {left: await pose('left'), right: await pose('right')}};
    if (stillName) row.still = (await still(stillName))?.app ?? null;
    out.steps.push(row); log('access-check', name, JSON.stringify(row.cards).slice(0, 300), JSON.stringify(row.tick).slice(0, 200));
    if (options.logSteps) log('access-step-json', JSON.stringify(row));   // the whole row on the log: a run stopped by its time limit keeps its steps
    return row;
  };
  const probeGrid = (f, n) => js(`(()=>{const f=${q(f)},N=${n},pts=[];for(let j=0;j<N;j++)for(let i=0;i<N;i++){const x=Math.round(f.left+f.w*(i+.5)/N),y=Math.round(f.top+f.h*(j+.5)/N);let p=null;
    document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x,y,reply:v=>{p=v}}}));if(p)pts.push([x,y,p[0],p[1],p[2]]);}return pts})()`);
  const api = {js, q, press, wait, send, shot, log, size, out, keyTo, holdKey, mouse, now, ui, pose, cardText, selectHand, surfaceAt, field, camera, dist, still, pixelOf, rates, begin, step, probeGrid, options, text, cap,
    effect: slot => text(cap(slot) + ' last effect'), depth: slot => text(cap(slot) + ' depth')};
  try {
    await js(`(${installSessionRecorder.toString()})(false, ${summarizeEpisode})`);
    await js('void(window.__episodeHarness.rightPoses=new Map())');
    await wait(async () => (await ui())?.run === 'running' && !!(await episode())?.newest, 'Sandbox running with a pose', 300000);
    await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")&&window.__episodeHarness.frames>3'), 'viewer settled', 180000);
    await delay(1500);
    await begin();
    const stages = {census: accessCensus, layers: accessLayers, ghost: accessGhost, reach: accessReach, progress: accessProgress, retract: accessRetract, both: accessBoth, bone: accessBone, dura: accessDura, access: accessAccess, toolchange: accessToolChange,
      physical: accessPhysical, point: accessPoint, tilt: accessTilt, retain: accessRetain, bimanual: accessBimanual, holdprobe: accessHoldProbe, demo: accessDemo, angles: accessAngles};
    if (!stages[stage]) throw Error('Unknown access-check stage ' + stage);
    await stages[stage](api);
  } catch (error) {
    out.error = String(error.stack ?? error); log('access-check', 'FAILED', out.error);
    out.debug = await js(`({goals:window.__episodeHarness.goals.map(g=>({at:Math.round(g.at),slot:g.slot,goal:g.goal,status:g.status,reason:g.reason??null})).slice(-30),now:Math.round(performance.now())})`).catch(() => null);
  }
  out.passed = !out.error;
  return out;
}

/** Stage census: what the working view draws. A grid of the app's own picks over the field (the point of every place the pointer can take), the camera, and a still;
 * which of the places are tumour is read from the engine's scene afterwards (probe/classify.py), never assumed here. */
async function accessCensus(a) {
  const f = await a.field(), cam = await a.camera();
  const n = a.options.grid ?? 90;
  const grid = await a.probeGrid(f, n);
  await a.step('start: the working view as it opens', {pickCount: grid.length, gridN: n, camera: cam, field: f}, 'x1-start');
  a.out.census = {grid, field: f, camera: cam, n};
}


/** Stage layers: what the Layers control offers (names and states), tumour switched on if there is such a layer, then the picks again (census) and a still. */
async function accessLayers(a) {
  const {js, press, q} = a;
  await a.begin();
  await press('Layers');
  await delay(800);
  const listing = await js(`(()=>{const boxes=[...document.querySelectorAll('input[type=checkbox],[role=switch],[role=checkbox]')].map(e=>({label:(e.getAttribute('aria-label')||e.closest('label')?.textContent||e.parentElement?.textContent||'').trim().slice(0,80),checked:e.checked??e.getAttribute('aria-checked'),role:e.getAttribute('role')||e.type}));return boxes})()`);
  a.out.layers = listing;
  await a.step('Layers panel opened', {listing}, 'x1-layers-open');
  const tumour = listing.find(b => /tumo/i.test(b.label));
  if (tumour) {
    await js(`(()=>{const b=[...document.querySelectorAll('input[type=checkbox],[role=switch],[role=checkbox]')].find(e=>/tumo/i.test((e.getAttribute('aria-label')||e.closest('label')?.textContent||e.parentElement?.textContent||'')));if(b&&!b.checked)b.click();})()`);
    await delay(2500);
  }
  await press('Layers').catch(() => {});
  await delay(1200);
  const f = await a.field(), cam = await a.camera();
  const grid = await a.probeGrid(f, a.options.grid ?? 90);
  await a.step('after the tumour layer is switched on', {tumourLayer: tumour ?? null, pickCount: grid.length}, 'x1-layers-tumour');
  a.out.census = {grid, field: f, camera: cam, n: a.options.grid ?? 90};
}


/** Stage ghost: the Layers control's "Inspection-only transparency / hidden anatomy" switched on (the ordinary way to see the tumour under the bone), then the picks. */
async function accessGhost(a) {
  const {js, press} = a;
  await a.begin();
  await press('Layers'); await delay(600);
  await js(`(()=>{const b=[...document.querySelectorAll('input[type=checkbox]')].find(e=>/hidden anatomy/i.test(e.closest('label')?.textContent||e.parentElement?.textContent||''));if(b&&!b.checked)b.click();})()`);
  await delay(2500);
  await press('Layers').catch(() => {}); await delay(1500);
  const f = await a.field(), cam = await a.camera(), n = a.options.grid ?? 90;
  const grid = await a.probeGrid(f, n);
  await a.step('hidden anatomy shown (inspection transparency on)', {pickCount: grid.length}, 'x1-ghost');
  a.out.census = {grid, field: f, camera: cam, n};
}


const axisOfPose = p => { const [x, y, z, w] = p.quaternion; return [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)]; };
/** Steer a hand's tool by hand toward a RAS point with the steering keys only (arrows across the shaft, W along it), from the accepted poses: calibrate the arrows, line the
 * shaft up with the target, advance until the tool stops (contact flag, no progress) or arrives. Returns the trace and the end state. */
async function steerByHand(a, slot, target, {maxAdvanceMs = 40000, tolMm = 1.2, alignMm = tolMm} = {}) {
  const {keyTo, holdKey, pose, dist} = a;
  await a.selectHand(slot);
  const sub = (u, v) => u.map((x, i) => x - v[i]), dot = (u, v) => u.reduce((s, x, i) => s + x * v[i], 0);
  const cal = {};
  for (const [name, plus, minus] of [['right', 'ArrowRight', 'ArrowLeft'], ['up', 'ArrowUp', 'ArrowDown']]) {
    const before = (await pose(slot)).position;
    await holdKey(plus, 300); await delay(150);
    const mid = (await pose(slot)).position;
    await holdKey(minus, 300); await delay(150);
    cal[name] = sub(mid, before).map(v => v / .3);
  }
  const trace = [];
  const lateralOf = (delta, axis) => { const d = dot(delta, axis); return delta.map((v, i) => v - d * axis[i]); };
  for (let i = 0; i < 14; i++) {
    const p = await pose(slot), axis = axisOfPose(p), delta = lateralOf(sub(target, p.position), axis);
    const err = Math.hypot(...delta);
    trace.push({phase: 'align', i, tip: p.position, lateralErrMm: err, dist: dist(p.position, target), contact: !!p.contact});
    if (err <= alignMm) break;
    const t = arrowSolve(cal.right, cal.up, delta);
    if (!t) break;
    for (const [code, seconds] of [[t.right >= 0 ? 'ArrowRight' : 'ArrowLeft', Math.abs(t.right)], [t.up >= 0 ? 'ArrowUp' : 'ArrowDown', Math.abs(t.up)]]) {
      let left = Math.min(seconds, 4) * 1000;
      while (left > 30) { const c = Math.min(left, 600); await holdKey(code, c); left -= c; await delay(100); }
    }
    await delay(200);
  }
  const began = Date.now();
  let last = null, still = 0, end = null;
  while (Date.now() - began < maxAdvanceMs) {
    const p = await pose(slot), d = dist(p.position, target), ahead = dot(sub(target, p.position), axisOfPose(p));
    trace.push({phase: 'advance', tip: p.position, dist: d, ahead, contact: !!p.contact, limited: !!p.contactLimited, effect: await a.effect(slot), depth: await a.depth(slot)});
    if (d <= tolMm || ahead <= 0) { end = 'arrived'; break; }
    if (last !== null && last - d < .15) { if (++still >= 3) { end = p.contact || p.contactLimited ? 'stopped in contact' : 'stopped (no progress)'; break; } } else still = 0;
    last = d;
    await holdKey('KeyW', 350); await delay(250);
  }
  const p = await pose(slot);
  return {end: end ?? 'time', tip: p.position, quaternion: p.quaternion, axis: axisOfPose(p), distToTargetMm: dist(p.position, target), contact: !!p.contact, contactLimited: !!p.contactLimited, trace, cal};
}

/** Stage reach (items 1 and 2): for target tumour surface points that the working view does not let the pointer take (under the bone rim), what the engine says about
 * the way to each (the bridge query the F key uses: the answer and the sentence the card shows), and what happens when the user steers the CUSA toward it by hand. */
async function accessReach(a) {
  const {js, q} = a;
  const targets = a.options.targets ?? [{name: 'T2 tumour under the bone rim', ras: [4.3, -4.7, 88.5]}, {name: 'T1 tumour behind the cortex', ras: [1.4, 12.1, 84.8]}];
  const hash = a.options.caseHash;   // the prepared start's own case hash (prepared-start.json), passed by the runner
  a.out.caseHash = hash;
  const ask = (point, slot) => js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(point)},slot:${q(slot)}})`);
  for (const target of targets) {
    for (const slot of ['right', 'left']) {
      await a.begin();
      const t0 = await a.now(), answer = await ask(target.ras, slot), ms = (await a.now()) - t0;
      await a.step(`ask: can the ${slot} hand reach ${target.name}`, {target, slot, answer, askMs: ms});
    }
  }
  const T = targets[0];
  await a.begin();
  await a.step('the CUSA before steering', {target: T});
  const result = await steerByHand(a, 'right', T.ras);
  await delay(2500);   // the stop is named by the engine's touching answer a moment after the stop
  const contactEvents = await js(`(window.__episodeHarness.bring??[]).filter(e=>e.event==='surgical-episode-contact').slice(-4)`);
  await a.step(`steered by hand toward ${T.name}: ${result.end}`, {target: T, steer: {...result, trace: result.trace.slice(-12)}, effect: await a.effect('right'), depth: await a.depth('right'), contactEvents}, 'x1-steered-stop');
}


/** The reach of a hand over a fixed sample of tumour surface points, by the engine's own bridge query (what the F key asks): per point clear / pressing / the refusal code. */
async function reachOver(a, ask, sample, slot) {
  const rows = [];
  for (const point of sample) {
    let answer = null;
    try { answer = await ask(point, slot); } catch (error) { answer = {status: 'error', reason: String(error.message ?? error)}; }
    rows.push(answer?.status === 'site' ? (answer.yielding?.length ? 'pressing' : 'clear') : (answer?.code ?? answer?.status ?? 'none'));
  }
  const tally = {}; for (const r of rows) tally[r] = (tally[r] ?? 0) + 1;
  return {rows, tally, offered: rows.filter(r => r === 'clear' || r === 'pressing').length, clear: rows.filter(r => r === 'clear').length};
}

/** Stage progress (item 5 and the working-space numbers of 3d): the CUSA removes tissue in three plunges along its own axis; before and after each, the hand's reach over the
 * fixed sample of tumour surface points, the deepest the tool has been, the picks of the working view (tumour area is classified offline) and the cards. */
async function accessProgress(a) {
  const {js, q} = a;
  const sample = a.options.sample, hash = a.options.caseHash;
  const ask = (point, slot) => js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(point)},slot:${q(slot)}})`);
  const f = await a.field(), n = a.options.grid ?? 60;
  const start = await a.pose('right'), axis = axisOfPose(start);
  const depthOf = p => -((p[0] - start.position[0]) * axis[0] + (p[1] - start.position[1]) * axis[1] + (p[2] - start.position[2]) * axis[2]) * -1;
  const snapshot = async (label) => {
    await a.begin();
    const t0 = await a.now(), reach = await reachOver(a, ask, sample, 'right'), ms = (await a.now()) - t0;
    const grid = await a.probeGrid(f, n);
    const tip = (await a.pose('right')).position;
    a.out.stages = a.out.stages ?? {}; a.out.stages[label] = {reach, grid, tip, deepestAlongAxisMm: depthOf(tip), countMs: ms};
    await a.step(label, {reach: {tally: reach.tally, offered: reach.offered, clear: reach.clear}, deepestAlongAxisMm: depthOf(tip), tip, countMs: ms, picks: grid.length}, 'x1-' + label.replace(/\W+/g, '-'));
  };
  await snapshot('stage 0 before any removal');
  await a.selectHand('right');
  for (let stage = 1; stage <= 3; stage++) {
    await a.begin();
    await a.keyTo('Space', true); await delay(250); await a.keyTo('KeyW', true); await delay(a.options.plungeMs ?? 2600); await a.keyTo('KeyW', false); await a.keyTo('Space', false);
    await delay(900);
    await snapshot(`stage ${stage} after CUSA plunge ${stage}`);
  }
}


/** Stage toolchange (W2): the CUSA cuts three plunges (a bore narrower than the suction), then the right hand's tray changes it to the Frazier suction: the new tool is asked for by
 * place with strict ways only and, with none, stays withdrawn with the refusal on the card. Cards, hand poses and the episode's tick windows at the change, +30 s and +60 s. */
async function accessToolChange(a) {
  const {js, press, wait} = a;
  await a.selectHand('right');
  for (let stage = 1; stage <= 3; stage++) {
    await a.keyTo('Space', true); await delay(250); await a.keyTo('KeyW', true); await delay(a.options.plungeMs ?? 2600); await a.keyTo('KeyW', false); await a.keyTo('Space', false);
    await delay(900);
  }
  await a.begin();
  await a.step('cusa in the bore', {}, 'w2-cusa-in-bore');
  await a.begin();
  const t0 = await a.now();
  await press('Frazier suction');
  await wait(async () => (await a.pose('right'))?.instrument === 'frazier_suction' || !!(await a.text(a.cap('right') + ' tool change stopped')), 'suction exchanged or stopped', 120000);
  await wait(() => js(`!document.querySelector('[aria-label="Right hand progress"]')`), 'right change finished', 120000);
  await delay(1000);
  await a.step('after the tool change', {changeMs: (await a.now()) - t0, stopped: await a.text(a.cap('right') + ' tool change stopped'), effect: await a.text(a.cap('right') + ' last effect')}, 'w2-toolchange-no-strict-way');
  for (const s of [30, 60]) { await delay(30000); await a.step('+' + s + ' s', {stopped: await a.text(a.cap('right') + ' tool change stopped')}, s === 60 ? 'w2-toolchange-plus60' : null); }
}

/** The soft tissue's displacement field as the app holds it (the FIELD stream's deformation rows: a displacement in mm for each moved cell), trimmed to the cells that moved. */
const deformationDump = js => js(`(()=>{const b=globalThis.__resectionlabEpisode?.consumer?.buffers?.get(4);if(!b||!b.keys)return null;const keys=[...b.keys],rows=b.rows,out={keys:[],rows:[]};
  for(let i=0;i<keys.length;i++){const d=Math.hypot(rows[3*i],rows[3*i+1],rows[3*i+2]);if(d>0.02){out.keys.push(keys[i]);out.rows.push(rows[3*i],rows[3*i+1],rows[3*i+2]);}}
  return {count:keys.length,moved:out.keys.length,keys:out.keys.slice(0,6000),rows:out.rows.slice(0,18000)}})()`);

/** Stage retract (3d): the left hand takes the brain retractor to the cortex beside the CUSA's column, advances to touching and holds; before and after, the reach over the fixed
 * sample, the picks of the view, and the soft tissue's displacement field. The hold stays loaded while the right hand works. */
async function accessRetract(a) {
  const {js, q, press, wait} = a;
  const sample = a.options.sample, hash = a.options.caseHash;
  const ask = (point, slot) => js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(point)},slot:${q(slot)}})`);
  const f = await a.field(), n = a.options.grid ?? 60;
  const snap = async label => {
    await a.begin();
    const t0 = await a.now(), reach = await reachOver(a, ask, sample, 'right'), ms = (await a.now()) - t0;
    const grid = await a.probeGrid(f, n), deform = await deformationDump(js);
    a.out.stages = a.out.stages ?? {}; a.out.stages[label] = {reach, grid, deform, countMs: ms};
    await a.step(label, {reach: {tally: reach.tally, offered: reach.offered, clear: reach.clear}, moved: deform?.moved ?? null, countMs: ms, picks: grid.length}, 'x1-' + label.replace(/\W+/g, '-'));
  };
  await snap('before retraction');
  // the cortex beside the column: the working point of the CUSA (4 mm ahead of its tip), a pick 55 px to one side
  const tip = await a.pose('right'), axis = axisOfPose(tip);
  const work = tip.position.map((v, i) => v + 4 * axis[i]);
  const cam = await a.camera(), c0 = a.pixelOf(cam, work);
  let target = null;
  for (const dx of [-70, 70, -100, 100, -50, 50]) {
    const hit = await a.surfaceAt(Math.round(c0.x + dx), Math.round(c0.y));
    if (hit && a.dist(hit, work) > 4 && a.dist(hit, work) < 14) { target = {x: Math.round(c0.x + dx), y: Math.round(c0.y), ras: hit}; break; }
  }
  if (!target) throw Error('no cortex beside the column to retract');
  a.out.retractAt = target;
  // First as a user would try it: the CUSA stands at its working point in the opening and the left hand takes the retractor (the tray change brings it to the working point).
  await a.begin();
  await a.selectHand('left');
  await press('Brain retractor');
  await wait(async () => (await a.pose('left'))?.instrument === 'brain_retractor', 'retractor exchanged', 90000);
  await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000);
  await delay(1500);
  await a.step('the retractor taken with the CUSA in the opening: what the card says', {left: await a.pose('left')}, 'x1-retractor-blocked');
  // Then as a surgeon would: the CUSA is withdrawn, the retractor placed on the cortex beside the column and held, the CUSA brought back.
  await a.begin();
  await a.selectHand('right');
  await press('Withdraw right hand');
  await wait(async () => (await a.pose('right'))?.inserted === false, 'right withdrawn', 60000);
  await a.selectHand('left');
  await a.mouse('mouseMoved', target.x, target.y); await delay(250);
  await a.holdKey('KeyF', 60); await delay(700);
  await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Moving|Bringing/.test(t)), 'retractor brought', 90000);
  await a.step('the CUSA withdrawn; the retractor brought to the cortex beside the column', {target, left: await a.pose('left')}, 'x1-retractor-brought');
  const began = Date.now();
  await a.keyTo('KeyW', true);
  try {
    while (Date.now() - began < 30000) {
      const p = await a.pose('left'), d = await a.depth('left');
      if (p?.contact || /Touching|inside/.test(d ?? '')) break;
      await delay(120);
    }
  } finally { await a.keyTo('KeyW', false); }
  await a.holdKey('KeyG', 150);
  await wait(async () => { const p = await a.pose('left'); return !!(p?.held || p?.grip); }, 'the retractor holds', 20000).catch(() => {});
  await delay(2500);
  await a.step('the retractor holds the cortex', {left: await a.pose('left')}, 'x1-retractor-holding');
  // the CUSA comes back to the working point beside the retractor
  await a.begin();
  await a.selectHand('right');
  const cam2 = await a.camera(), c1 = a.pixelOf(cam2, work);
  await a.mouse('mouseMoved', Math.round(c1.x), Math.round(c1.y)); await delay(250);
  await a.holdKey('KeyF', 60); await delay(700);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Moving|Bringing|Moving out/.test(t)), 'CUSA brought back', 90000);
  await delay(1500);
  await a.step('the CUSA brought back to the working point beside the held retractor', {right: await a.pose('right')}, 'x1-retractor-cusa-back');
  await snap('after retraction (hold kept)');
}

/** Stage both (item 4): the suction (left) is brought to the CUSA's own working point with the CUSA at its stand-off: the engine's answer names the other instrument where it is in the way
 * and gives the shaft clearance of the way it chose; then the CUSA removes tissue with the suction in the cavity and the two hands' contacts are named. */
async function accessBoth(a) {
  const {js, q, wait} = a;
  const hash = a.options.caseHash;
  const tip = await a.pose('right'), axis = axisOfPose(tip), work = tip.position.map((v, i) => v + 4 * axis[i]);
  const cam = await a.camera(), px = a.pixelOf(cam, work);
  const hit = await a.surfaceAt(Math.round(px.x), Math.round(px.y));
  await a.begin();
  await a.step('the CUSA at its working point; the suction withdrawn', {work, pointer: px, hit}, 'x1-both-start');
  await a.selectHand('left');
  const from = await js('(window.__episodeHarness.bring??[]).length');
  await a.mouse('mouseMoved', Math.round(px.x), Math.round(px.y)); await delay(250);
  await a.begin();
  const t0 = await a.now();
  await a.holdKey('KeyF', 60); await delay(700);
  await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Moving|Bringing/.test(t)), 'suction brought', 90000);
  const events = await js(`(window.__episodeHarness.bring??[]).slice(${from}).map(e=>({...e,at:Math.round(e.at)}))`);
  await a.step('F for the suction at the CUSA\'s working point', {keyToEndS: ((await a.now()) - t0) / 1000, events}, 'x1-both-suction-brought');
  await delay(1500);
  const touch = await js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(work)},slot:'left',touching:true})`);
  const touchRight = await js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(work)},slot:'right',touching:true})`);
  await a.step('both instruments in the field: what each touches', {touchLeft: touch, touchRight}, 'x1-both-in-field');
  // the CUSA removes tissue with the suction in the cavity
  await a.begin();
  await a.selectHand('right');
  await a.keyTo('Space', true); await delay(250); await a.keyTo('KeyW', true); await delay(2400); await a.keyTo('KeyW', false); await a.keyTo('Space', false);
  await delay(1200);
  const touch2 = await js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(work)},slot:'left',touching:true})`);
  await a.step('the CUSA has removed tissue with the suction in the cavity', {touchLeft: touch2}, 'x1-both-working');
}


/** The material under a pixel by the app's own along-ray probe (region material of the first displayed surface: bone, membrane, soft_tissue, tumor, vessel). */
async function pickMaterial(a, px, cam) {
  const cx = (cam.rect[0] + cam.rect[2]) / 2, cy = (cam.rect[1] + cam.rect[3]) / 2, scale = Math.tan(cam.fov * Math.PI / 360) / ((cam.rect[3] - cam.rect[1]) / 2);
  const dir = cam.forward.map((v, i) => v + (px.x - cx) * scale * cam.right[i] - (px.y - cy) * scale * cam.up[i]), len = Math.hypot(...dir);
  return a.js(`(()=>{let out=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'along',origin:${a.q(cam.position)},direction:${a.q(dir.map(v => v / len))},reply:v=>{out=v}}}));return out})()`);
}
/** The displayed place of a given material nearest a RAS point: a grid of picks, each classified by the along-ray probe. */
async function nearestOfMaterial(a, material, near) {
  const f = await a.field(), cam = await a.camera(), n = 36;
  let best = null;
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const px = {x: Math.round(f.left + f.w * (i + .5) / n), y: Math.round(f.top + f.h * (j + .5) / n)};
    const hit = await a.surfaceAt(px.x, px.y);
    if (!hit) continue;
    const d = a.dist(hit, near);
    if (best && d >= best.d) continue;
    const m = await pickMaterial(a, px, cam);
    if (m?.material === material) best = {d, px, ras: hit, object: m.object};
  }
  return best;
}

/** Stage bone (3b): the CUSA's side of the window, the cranial drill taken and brought to the exposed bone nearest the hidden target, applied; what the cards say and whether the
 * engine's answer for the target changes. Records exactly where the ordinary controls fail. */
async function accessBone(a) {
  const {js, q, press, wait} = a;
  const hash = a.options.caseHash, T = a.options.target ?? [4.3, -4.7, 88.5];
  const ask = (point, slot) => js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(point)},slot:${q(slot)}})`);
  await a.begin();
  await a.step('target before', {target: T, answer: await ask(T, 'right')});
  const bone = await nearestOfMaterial(a, 'bone', T);
  a.out.boneTarget = bone;
  await a.step('exposed bone nearest the target', {bone}, 'x1-bone-target');
  if (!bone) throw Error('no exposed bone in the view');
  await a.selectHand('right');
  await a.begin();
  await press('Cranial drill');
  await wait(async () => (await a.pose('right'))?.instrument === 'cranial_drill', 'drill exchanged', 90000);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000);
  await a.step('the cranial drill taken', {right: await a.pose('right')}, 'x1-bone-drill-taken');
  await a.mouse('mouseMoved', bone.px.x, bone.px.y); await delay(250);
  await a.holdKey('KeyF', 60); await delay(700);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Moving|Bringing/.test(t)), 'drill brought', 90000);
  await a.step('the drill brought to the bone', {bone, right: await a.pose('right')}, 'x1-bone-drill-brought');
  await a.begin();
  await a.keyTo('Space', true); await delay(300); await a.keyTo('KeyW', true); await delay(a.options.drillMs ?? 6000); await a.keyTo('KeyW', false); await a.keyTo('Space', false);
  await delay(1200);
  await a.step('the drill applied to the bone for a few seconds', {effect: await a.effect('right'), right: await a.pose('right')}, 'x1-bone-drilled');
  await a.step('target after', {target: T, answer: await ask(T, 'right')});
}

/** Stage dura (3c): the dural scissors taken and brought to the dura edge nearest the target, closed several times along the edge. */
async function accessDura(a) {
  const {js, q, press, wait} = a;
  const hash = a.options.caseHash, T = a.options.target ?? [4.3, -4.7, 88.5];
  const ask = (point, slot) => js(`window.resectionApi.sandboxWorkingSite({caseHash:${q(hash)},pointRasMm:${q(point)},slot:${q(slot)}})`);
  await a.begin();
  await a.step('target before', {target: T, answer: await ask(T, 'right')});
  const dura = await nearestOfMaterial(a, 'membrane', T);
  a.out.duraTarget = dura;
  await a.step('exposed dura nearest the target', {dura}, 'x1-dura-target');
  if (!dura) throw Error('no exposed dura in the view');
  await a.selectHand('right');
  await a.begin();
  await press('Dural scissors');
  await wait(async () => (await a.pose('right'))?.instrument === 'dural_scissors', 'scissors exchanged', 90000);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000);
  await a.mouse('mouseMoved', dura.px.x, dura.px.y); await delay(250);
  await a.holdKey('KeyF', 60); await delay(700);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Moving|Bringing/.test(t)), 'scissors brought', 90000);
  await a.step('the dural scissors brought to the dura', {dura, right: await a.pose('right')}, 'x1-dura-scissors-brought');
  await a.begin();
  const began = Date.now();
  await a.keyTo('KeyW', true);
  try { while (Date.now() - began < 20000) { const p = await a.pose('right'), d = await a.depth('right'); if (p?.contact || /Touching|inside/.test(d ?? '')) break; await delay(120); } } finally { await a.keyTo('KeyW', false); }
  for (let i = 0; i < 4; i++) { await a.holdKey('Space', 700); await delay(500); await a.holdKey('KeyW', 400); await delay(300); }
  await delay(1200);
  await a.step('the scissors closed four times at the dura', {effect: await a.effect('right'), right: await a.pose('right')}, 'x1-dura-cut');
  await a.step('target after', {target: T, answer: await ask(T, 'right')});
}

/** Stage access: the regression of the demonstration, items 1, 2a, 2b and 3d in one run: the refusal of an unreachable tumour point with its obstacles named, the CUSA steered
 * toward the hidden point and the name of what stopped it, the retractor placed and held with the CUSA withdrawn, the CUSA brought back and the reach counted before and after.
 * Verdicts at the end; the duration is in out.durationS. */
async function accessAccess(a) {
  const t0 = Date.now(), {js, q} = a;
  await accessReach(a);
  const stopStep = a.out.steps.find(s => s.steer);
  await accessRetract(a);
  const refused = a.out.steps.find(s => s.answer && s.answer.status === 'refused');
  const steps = a.out.steps;
  const holdStep = steps.find(s => s.name === 'the retractor holds the cortex');
  const before = a.out.stages?.['before retraction']?.reach, after = a.out.stages?.['after retraction (hold kept)']?.reach;
  const named = (stopStep?.cards?.right ?? []).concat(stopStep?.contactEvents?.map(e => e.text) ?? []).some(t => /Stopped on /.test(t ?? ''));
  a.out.verdicts = {
    refusalNamesObstacles: !!refused && /in the way: .+ of \d+ ways/.test(refused.answer.reason ?? ''),
    steeredStopIsNamed: named,
    retractorHeld: !!(holdStep?.left?.held || holdStep?.left?.grip),
    reachCountedBeforeAfter: !!before && !!after, offeredBefore: before?.offered ?? null, offeredAfter: after?.offered ?? null,
  };
  a.out.durationS = (Date.now() - t0) / 1000;
}

// ---- unit X2: the physical facts of "see it, cannot reach it, change the exposure, reach it" -----------------------------------------------------------------
// Every fact below is read from the engine's state after ordinary inputs: the accepted POSE (the tool's tip and axis, its contact flags), the read-only touching
// query on a copy of the world (what the posed tool touches, by region), the engine's requested view (removed cells, holds, placed instruments and their load) and the
// FIELD stream's displacement rows. The Bring query's answer is recorded beside them and labelled as the query; it is never the verdict.

/** What the working view draws under a pixel: the app's own pick (the point) and the material of the first displayed surface along the camera ray through it. */
async function drawnAt(a, px) {
  const cam = await a.camera(), point = await a.surfaceAt(Math.round(px.x), Math.round(px.y));
  const along = await pickMaterial(a, px, cam);
  return {pixel: [Math.round(px.x), Math.round(px.y)], point, material: along?.material ?? null, object: along?.object ?? null};
}

/** The drawn places of a material in the working view: a grid of the app's own along-ray picks, thinned to places `spacingMm` apart. */
async function drawnPlaces(a, material, {n = 40, spacingMm = 2.5, max = 40} = {}) {
  const f = await a.field(), cam = await a.camera(), out = [];
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const px = {x: Math.round(f.left + f.w * (i + .5) / n), y: Math.round(f.top + f.h * (j + .5) / n)};
    const m = await pickMaterial(a, px, cam);
    if (m?.material !== material) continue;
    const point = await a.surfaceAt(px.x, px.y);
    if (point && out.every(o => a.dist(o.point, point) >= spacingMm)) out.push({pixel: [px.x, px.y], point, object: m.object});
  }
  return out.slice(0, max);
}

/** The engine's requested view (removed cells, holds, placed instruments with their load): engine state at a tick boundary. */
const engineView = (a, fields = ['removed', 'holds', 'nativeWorldV1']) => a.js(`window.__sandboxSession.view(${a.q(fields)}).then(v=>({ms:v.ms,error:v.error??null,stateId:v.stateId??null,
  removed:v.removed??null,removedSubSamples:v.removedSubSamples??null,holds:v.holds??null,placed:(v.native?.placed??[]).map(p=>({id:p.id,instrument:p.instrument,owner:p.owner,attached:p.attached,holdingForceN:p.holdingForceN,reactionN:p.reactionN})),digest:v.native?.digest??null,
  baselineDigest:v.native?.baselineDigest??null}))`);

/** What a hand's posed tool touches now (the touching query on a copy of the world): region, class, reach into it (mm). */
const touching = (a, slot, point) => a.js(`window.resectionApi.sandboxWorkingSite({caseHash:${a.q(a.options.caseHash)},pointRasMm:${a.q(point)},slot:${a.q(slot)},touching:true})`).catch(e => ({error: String(e)}));
/** The Bring query (what F asks) for a point: recorded as the QUERY, never as the physical verdict. */
const askQuery = (a, slot, point) => a.js(`window.resectionApi.sandboxWorkingSite({caseHash:${a.q(a.options.caseHash)},pointRasMm:${a.q(point)},slot:${a.q(slot)}})`).catch(e => ({error: String(e)}));

/** F with the pointer on `px` for the selected hand: waits for the card's progress line to go and the hand to settle; returns the engine's tip and what the app planned. */
async function bringAt(a, slot, px) {
  const {js} = a;
  await a.selectHand(slot);
  const from = await js('(window.__episodeHarness.bring??[]).length'), t0 = await a.now();
  await a.mouse('mouseMoved', Math.round(px.x), Math.round(px.y)); await delay(250);
  await a.holdKey('KeyF', 60); await delay(600);
  const progress = () => a.text(a.cap(slot) + ' progress');
  let saw = false;
  await a.wait(async () => { const p = await progress(); if (p) { saw = true; return false; }
    const ev = await js(`(window.__episodeHarness.bring??[]).slice(${from}).some(e=>e.event==='surgical-bring-result')`);
    return ev || (!saw && (await a.now()) - t0 > 3500); }, 'Bring settled', 90000);
  await delay(900);
  const events = await js(`(window.__episodeHarness.bring??[]).slice(${from}).map(e=>({event:e.event,ok:e.ok,message:e.message,reachedMm:e.reachedMm,point:e.point,standoff:e.standoff,source:e.source,surface:e.surface,
    answer:e.answer?{status:e.answer.status,code:e.answer.code,reason:e.answer.reason,surface:e.answer.surface,rule:e.answer.rule,yielding:e.answer.yielding,siteRasMm:e.answer.siteRasMm,approachRasUnit:e.answer.approachRasUnit,distanceFromPointMm:e.answer.distanceFromPointMm,source:e.answer.source}:undefined,
    text:e.text,contacts:e.contacts,at:Math.round(e.at)}))`);
  return {keyToEndS: ((await a.now()) - t0) / 1000, events, hand: await a.pose(slot)};
}

/** The hand's tool advanced along its own axis with W (no Space: nothing is cut) until its tip is within `tolMm` of `target`, passes it, or stops (no progress). */
async function advanceTo(a, slot, target, {tolMm = 2, maxMs = 15000, stepMs = 300} = {}) {
  const sub = (u, v) => u.map((x, i) => x - v[i]), dot = (u, v) => u.reduce((s, x, i) => s + x * v[i], 0);
  await a.selectHand(slot);
  const began = Date.now(), trace = [];
  let last = null, still = 0, end = 'time';
  while (Date.now() - began < maxMs) {
    const p = await a.pose(slot), d = a.dist(p.position, target), ahead = dot(sub(target, p.position), axisOfPose(p));
    trace.push({tip: p.position.map(v => +v.toFixed(2)), d: +d.toFixed(2), ahead: +ahead.toFixed(2), contact: !!p.contact, limited: !!p.contactLimited});
    if (d <= tolMm) { end = 'arrived'; break; }
    if (ahead <= -tolMm) { end = 'passed beside it'; break; }
    if (last !== null && last - d < .1) { if (++still >= 3) { end = p.contact || p.contactLimited ? 'stopped in contact' : 'stopped (no progress)'; break; } } else still = 0;
    last = d;
    await a.holdKey('KeyW', stepMs); await delay(200);
  }
  await delay(1500);   // the touching name is asked by the app a moment after a stop
  const p = await a.pose(slot);
  return {end, tip: p.position, axis: axisOfPose(p), distMm: a.dist(p.position, target), contact: !!p.contact, contactLimited: !!p.contactLimited, trace: trace.slice(-8)};
}

/** The physical facts of one hand at one target: tip distance, contact flags, what it touches (touching query), the card's text. */
async function handFacts(a, slot, target) {
  const p = await a.pose(slot);
  const touch = await touching(a, slot, target);
  return {tip: p?.position ?? null, quaternion: p?.quaternion ?? null, reactionN: p?.reactionN ?? null, axis: p ? axisOfPose(p) : null, distMm: p ? a.dist(p.position, target) : null, contact: !!p?.contact, contactLimited: !!p?.contactLimited,
    inserted: p?.inserted ?? null, instrument: p?.instrument ?? null, held: !!p?.held, grip: !!p?.grip, placed: !!p?.placed,
    touches: Array.isArray(touch?.contacts) ? touch.contacts : (touch?.contacts ?? touch), card: await a.cardText(slot), effect: await a.effect(slot), depth: await a.depth(slot),
    // Where the tool tray sits in the panel: card lines that come and go must not move it.
    trayTop: await a.js('document.querySelector(".sandbox-tray")?.offsetTop ?? null'),
    ...(a.options.deform ? {deform: await deformationDump(a.js)} : {})};
}

/** The camera orbited by the user's gesture: Shift + right-drag in the field by (dx, dy) pixels, in short moves. */
async function orbit(a, dx, dy) {
  const f = await a.field(), x0 = Math.round(f.left + f.w * .5), y0 = Math.round(f.top + f.h * .5), n = Math.max(4, Math.ceil(Math.hypot(dx, dy) / 12));
  const ev = (type, x, y, buttons) => a.send('dispatchMouseEvent', {type, x, y, button: 'right', buttons, modifiers: 8, clickCount: type === 'mouseMoved' ? 0 : 1});
  await a.keyTo('ShiftLeft', true);
  await ev('mousePressed', x0, y0, 2);
  for (let i = 1; i <= n; i++) { await ev('mouseMoved', Math.round(x0 + dx * i / n), Math.round(y0 + dy * i / n), 2); await delay(25); }
  await ev('mouseReleased', x0 + dx, y0 + dy, 0);
  await a.keyTo('ShiftLeft', false);
  await delay(1200);
  return a.camera();
}

/** The point's pixel in the present view, refined to the nearest pixel whose own pick is drawn on `material` and within `tolMm` of the point; null when none (not drawn). */
async function pixelDrawing(a, point, material = 'tumor', tolMm = 1.5) {
  const cam = await a.camera(), c = a.pixelOf(cam, point);
  let best = null;
  for (let r = 0; r <= 12; r += 3) for (let dy = -r; dy <= r; dy += 3) for (let dx = -r; dx <= r; dx += 3) {
    if (Math.max(Math.abs(dx), Math.abs(dy)) !== r) continue;
    const px = {x: Math.round(c.x + dx), y: Math.round(c.y + dy)}, d = await drawnAt(a, px);
    if (!d.point) continue;
    const e = a.dist(d.point, point);
    if (e <= tolMm && (material === null || d.material === material) && (!best || e < best.errMm)) best = {...d, errMm: e};
  }
  return best;
}

/** The deformation rows near points: the largest displacement (mm) of a moved cell within `radiusMm` of each point, and the maximum over all rows. Needs the scene's
 * cell -> RAS map, which the renderer does not hold: the rows are dumped and reduced offline (probe/displacement.py) against the same cells. */
const deformationRows = a => deformationDump(a.js);

/** The working view the run began in: when the camera has left it (Inspect cut flies the view when a tool leaves a cavity), I (the ordinary toggle) returns it. */
async function ensureView(a) {
  const same = c => a.out.view0 && a.dist(c.position, a.out.view0.position) < 1 && a.dist(c.target ?? c.position, a.out.view0.target ?? a.out.view0.position) < 1;
  if (!a.out.view0) { a.out.view0 = await a.camera(); return true; }
  for (let i = 0; i < 2; i++) {
    if (same(await a.camera())) return true;
    await a.holdKey('KeyI', 60); await delay(1800);
  }
  const ok = same(await a.camera());
  a.out.viewRestores = (a.out.viewRestores ?? 0) + 1;
  return ok;
}
/** Touches the target's own material (the touching query lists it within the skin): the physical test that the tool is AT the tumour, not on what covers it. */
const touchesTumour = facts => Array.isArray(facts.touches) && facts.touches.some(c => /Tumou?r/i.test(c.what ?? '') && (c.depthMm ?? -1) >= -0.6);

/** Stage physical (item 2 census): every drawn place of tumour in the present view (the app's own along-ray pick reads 'tumor'), the hand brought by F with the pointer
 * on it and then fed along its axis with W, the tip's distance to the drawn point read from the engine's pose: physically reached or stopped, and on what. */
async function accessPhysical(a) {
  const slot = a.options.slot ?? 'right';
  if (a.options.orbit) a.out.orbitCamera = await orbit(a, a.options.orbit[0], a.options.orbit[1]);
  await a.begin();
  await ensureView(a);
  const places = a.options.places ?? await drawnPlaces(a, 'tumor', {n: a.options.grid ?? 40, spacingMm: a.options.spacingMm ?? 3, max: a.options.max ?? 14});
  await a.step('drawn tumour places in the view', {places, camera: await a.camera()}, 'x2-physical-start');
  a.out.places = [];
  for (const [k, place] of places.entries()) {
    await a.begin();
    const viewOk = await ensureView(a);
    const drawn = await drawnAt(a, {x: place.pixel[0], y: place.pixel[1]}), T = drawn.point ?? place.point;
    const brought = await bringAt(a, slot, {x: place.pixel[0], y: place.pixel[1]});
    const afterBring = await handFacts(a, slot, T);
    const fed = await advanceTo(a, slot, T, {maxMs: a.options.feedMs ?? 9000});
    const facts = await handFacts(a, slot, T);
    const row = {k, pixel: place.pixel, drawn, target: T, brought: {keyToEndS: brought.keyToEndS, events: brought.events.slice(-6)}, afterBring: {distMm: afterBring.distMm, card: afterBring.card, touches: afterBring.touches},
      fed: {end: fed.end, distMm: fed.distMm, trace: fed.trace}, facts, viewOk, reached: facts.distMm <= (a.options.tolMm ?? 2) && touchesTumour(facts)};
    a.out.places.push(row);
    await a.step(`place ${k}: ${row.reached ? 'reached' : 'not reached'} (${facts.distMm.toFixed(1)} mm)`, {place: row}, k < (a.options.stills ?? 3) ? `x2-physical-${k}` : null);
  }
}

/** Stage point (item 2 for chosen places, and the start of items 3 to 5): the drawn check, F, the feed along the axis, the steering by hand, the names of what stops the
 * tool; for each hand in `slots`. Options: targets [{name, ras}] (the point; its pixel is found where the view draws it), orbit [dx, dy]. */
async function accessPoint(a) {
  if (a.options.orbit) a.out.orbitCamera = await orbit(a, a.options.orbit[0], a.options.orbit[1]);
  a.out.targets = [];
  for (const target of a.options.targets) {
    for (const slot of a.options.slots ?? ['right', 'left']) {
      await a.begin();
      const viewOk = await ensureView(a);
      const px = await pixelDrawing(a, target.ras, a.options.material ?? 'tumor');
      const row = {name: target.name, slot, drawn: px, viewOk};
      if (!px) { a.out.targets.push(row); await a.step(`${target.name}: not drawn in this view`, {row}); continue; }
      const T = px.point;
      row.query = await askQuery(a, slot, T);
      const brought = await bringAt(a, slot, {x: px.pixel[0], y: px.pixel[1]});
      row.brought = {keyToEndS: brought.keyToEndS, events: brought.events.slice(-6), facts: await handFacts(a, slot, T)};
      row.fed = await advanceTo(a, slot, T, {maxMs: 9000});
      row.fedFacts = await handFacts(a, slot, T);
      row.reachedAfterFeed = row.fedFacts.distMm <= (a.options.tolMm ?? 2) && touchesTumour(row.fedFacts);
      await a.step(`${target.name}, ${slot} hand: F then W`, {row: {...row, query: {status: row.query?.status, code: row.query?.code, reason: row.query?.reason, surface: row.query?.surface, yielding: row.query?.yielding}}}, `x2-point-${target.name}-${slot}-fed`.replace(/\W+/g, '-'));
      if (!row.reachedAfterFeed && a.options.steer !== false) {
        row.steer = await steerByHand(a, slot, T, {maxAdvanceMs: 20000, tolMm: a.options.tolMm ?? 2});
        row.steer.trace = row.steer.trace.slice(-6);
        await delay(2500);
        row.steerFacts = await handFacts(a, slot, T);
        row.reachedAfterSteer = row.steerFacts.distMm <= (a.options.tolMm ?? 2) && touchesTumour(row.steerFacts);
        await a.step(`${target.name}, ${slot} hand: steered by hand toward it`, {row: {steer: row.steer, steerFacts: row.steerFacts}}, `x2-point-${target.name}-${slot}-steered`.replace(/\W+/g, '-'));
      }
      a.out.targets.push(row);
      if (a.options.withdrawBetween !== false) { await a.selectHand(slot); await a.press('Withdraw ' + slot + ' hand').catch(() => {}); await delay(2500); }
    }
  }
}

/** Shift + an arrow held `ms`: the hand's tool tilts about its tip (the keys the hint names). Returns the axis change in degrees. */
async function tiltHand(a, slot, arrow, ms) {
  await a.selectHand(slot);
  const before = axisOfPose(await a.pose(slot));
  await a.keyTo('ShiftLeft', true); await a.holdKey(arrow, ms); await a.keyTo('ShiftLeft', false);
  await delay(500);
  const after = axisOfPose(await a.pose(slot));
  return Math.acos(Math.max(-1, Math.min(1, before.reduce((s, v, i) => s + v * after[i], 0)))) * 180 / Math.PI;
}

/** Stage tilt (item 3a): from the stop of item 2 at one target, the user tilts the hand (Shift + arrows: which and how long), lines the tip up again with the arrows,
 * feeds it with W; repeated over a fan of tilts. The physical working freedom is the count of the tried tilts whose tip reaches the point. */
async function accessTilt(a) {
  const slot = a.options.slot ?? 'right', target = a.options.target;
  if (a.options.orbit) a.out.orbitCamera = await orbit(a, a.options.orbit[0], a.options.orbit[1]);
  await ensureView(a);
  const px = await pixelDrawing(a, target.ras, 'tumor');
  if (!px) throw Error('the target is not drawn in this view');
  const T = px.point;
  a.out.target = {name: target.name, drawn: px};
  await a.begin();
  const brought = await bringAt(a, slot, {x: px.pixel[0], y: px.pixel[1]});
  const fed = await advanceTo(a, slot, T, {maxMs: 9000});
  const base = await handFacts(a, slot, T);
  await a.step('before: F then W', {T, brought: brought.events.slice(-4), fed, base}, 'x2-tilt-before');
  a.out.tries = [];
  const fan = a.options.fan ?? [['ArrowLeft', 900], ['ArrowRight', 900], ['ArrowUp', 900], ['ArrowDown', 900], ['ArrowLeft', 1800], ['ArrowRight', 1800], ['ArrowUp', 1800], ['ArrowDown', 1800]];
  for (const [arrow, ms] of fan) {
    await a.begin();
    // back out 6 mm (S), tilt, then the same steering a user does: arrows to line up, W to feed
    await a.selectHand(slot); await a.holdKey('KeyS', 1200); await delay(300);
    const deg = await tiltHand(a, slot, arrow, ms);
    const steer = await steerByHand(a, slot, T, {maxAdvanceMs: 16000, tolMm: a.options.tolMm ?? 2});
    await delay(2000);
    const facts = await handFacts(a, slot, T);
    const row = {keys: `Shift+${arrow} ${ms} ms`, tiltDeg: deg, end: steer.end, distMm: facts.distMm, reached: facts.distMm <= (a.options.tolMm ?? 2) && touchesTumour(facts), facts};
    a.out.tries.push(row);
    await a.step(`tilt Shift+${arrow} ${ms} ms (${deg.toFixed(0)} deg): ${row.reached ? 'reached' : 'stopped'} at ${facts.distMm.toFixed(1)} mm`, {row}, row.reached ? `x2-tilt-reached-${a.out.tries.length}` : null);
    if (row.reached && a.options.removeOnReach !== false && !a.out.removal) {
      a.out.removal = await cusaStroke(a, slot, T);
      await a.step('CUSA stroke at the reached point', {removal: a.out.removal}, 'x2-tilt-removed');
      if (a.options.stopOnReach !== false) break;
    }
    // back to the base pose for the next try: Bring again (F at the same pixel)
    await ensureView(a);
    await bringAt(a, slot, {x: px.pixel[0], y: px.pixel[1]});
  }
  a.out.freedom = {tried: a.out.tries.length, reached: a.out.tries.filter(t => t.reached).length};
}

/** A CUSA stroke at the tip: Space held with a short feed (W); the removed cells and sub-samples are read from the engine's view before and after. */
async function cusaStroke(a, slot, T, {feedMs = 900, holdMs = 2500} = {}) {
  const before = await engineView(a);
  await a.selectHand(slot);
  await a.keyTo('Space', true); await delay(300);
  await a.keyTo('KeyW', true); await delay(feedMs); await a.keyTo('KeyW', false);
  await delay(holdMs); await a.keyTo('Space', false);
  await delay(1500);
  const after = await engineView(a);
  const had = new Set(before.removed ?? []);
  const added = (after.removed ?? []).filter(c => !had.has(c));
  return {target: T, tip: (await a.pose(slot)).position, removedCellsAdded: added, removedCellsAddedCount: added.length,
    subSamplesBefore: before.removedSubSamples, subSamplesAfter: after.removedSubSamples, effect: await a.effect(slot), card: await a.cardText(slot), stateId: after.stateId};
}

/** Stage retract (items 3b and 4): the CUSA is withdrawn, the left hand's brain retractor is brought to the obstructing cortex (option `retractAt`: a RAS point; its
 * pixel is where the view draws it), fed to contact and its hold taken (G); the left hand takes the suction (the retractor stays, loaded); the CUSA is brought to the
 * target and fed; a stroke removes tumour; the hold is let go (the left hand takes the retractor back and releases); the tissue's recovery is sampled; the removal is
 * read again after a tool exchange and after leaving for another site and returning; the target is tried again without the retractor. */
async function accessRetain(a) {
  const {press, wait} = a, T0 = a.options.target.ras, slot = 'right';
  if (a.options.orbit) a.out.orbitCamera = await orbit(a, a.options.orbit[0], a.options.orbit[1]);
  const drawnT = await pixelDrawing(a, T0, 'tumor');
  if (!drawnT) throw Error('target not drawn');
  const T = drawnT.point;
  a.out.target = {drawn: drawnT};
  const rec = async (label, extra = {}, still = null) => {
    const view = await engineView(a), deform = await deformationRows(a);
    const row = {label, view: {removedCount: view.removed?.length ?? null, removedSubSamples: view.removedSubSamples, holds: view.holds, placed: view.placed, stateId: view.stateId},
      deform, right: await handFacts(a, 'right', T), left: await handFacts(a, 'left', T), at: Date.now(), ...extra};
    a.out.records = a.out.records ?? []; a.out.records.push({...row, removed: view.removed});
    await a.step(label, {record: {...row, deform: {count: deform?.count, moved: deform?.moved}}}, still);
    return row;
  };
  await a.begin();
  // before: the CUSA brought and fed to the target (the stop of item 2)
  await bringAt(a, slot, {x: drawnT.pixel[0], y: drawnT.pixel[1]});
  await advanceTo(a, slot, T, {maxMs: 9000});
  await rec('before: the CUSA brought and fed toward the target', {query: await askQuery(a, slot, T)}, 'x2-retain-before');
  // the CUSA is withdrawn; the retractor taken in the left hand and brought to the cortex to retract
  await a.selectHand('right'); await press('Withdraw right hand'); await wait(async () => (await a.pose('right'))?.inserted === false, 'right withdrawn', 60000);
  await a.selectHand('left');
  if ((await a.pose('left'))?.instrument !== 'brain_retractor') {
    await press('Brain retractor');
    await wait(async () => (await a.pose('left'))?.instrument === 'brain_retractor', 'retractor exchanged', 90000);
    await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000);
  }
  const R = await pixelDrawing(a, a.options.retractAt, null, 2.5);
  if (!R) throw Error('the cortex to retract is not drawn');
  a.out.retractAt = R;
  await bringAt(a, 'left', {x: R.pixel[0], y: R.pixel[1]});
  // tilt the blade toward the side it pushes (option `push`: [arrow, ms] with Shift), feed to contact, then press on (W) and hold (G)
  if (a.options.push) { await a.keyTo('ShiftLeft', true); await a.holdKey(a.options.push[0], a.options.push[1]); await a.keyTo('ShiftLeft', false); await delay(400); }
  const began = Date.now();
  await a.keyTo('KeyW', true);
  try { while (Date.now() - began < 20000) { const p = await a.pose('left'); if (p?.contact) break; await delay(100); } } finally { await a.keyTo('KeyW', false); }
  if (a.options.pressMs) await a.holdKey('KeyW', a.options.pressMs);
  if (a.options.sweep) for (const [arrow, ms] of a.options.sweep) await a.holdKey(arrow, ms);   // the blade swept across: arrows move it, the cortex comes with it
  await a.holdKey('KeyG', 150);
  await wait(async () => { const p = await a.pose('left'); return !!(p?.held || p?.grip); }, 'the retractor holds', 20000).catch(() => {});
  await delay(2500);
  await rec('the retractor holds the cortex', {}, 'x2-retain-holding');
  // the left hand takes another tool: the retractor stays in the field, loaded
  await press(a.options.otherLeft ?? 'Frazier suction');
  await wait(async () => (await a.pose('left'))?.instrument !== 'brain_retractor', 'left hand changed tool', 90000).catch(() => {});
  await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  await delay(2000);
  await ensureView(a);
  const T1 = (await pixelDrawing(a, T, 'tumor', 4)) ?? drawnT;   // the target may have moved under the retraction: where the view draws it now
  await rec('the left hand took another tool; the retractor stays', {targetNow: T1}, 'x2-retain-left-free');
  // the CUSA to the same point
  await a.selectHand('right');
  await bringAt(a, slot, {x: T1.pixel[0], y: T1.pixel[1]});
  const fed = await advanceTo(a, slot, T1.point, {maxMs: 12000});
  const reach = await rec('after retraction: the CUSA brought and fed to the target', {fed, query: await askQuery(a, slot, T1.point)}, 'x2-retain-reached');
  a.out.reached = reach.right.distMm <= (a.options.tolMm ?? 2);
  // removal there
  a.out.removal = await cusaStroke(a, slot, T1.point);
  await rec('after a CUSA stroke at the target', {removal: {count: a.out.removal.removedCellsAddedCount, subSamplesBefore: a.out.removal.subSamplesBefore, subSamplesAfter: a.out.removal.subSamplesAfter}}, 'x2-retain-removed');
  // release: the CUSA withdraws, the left hand takes the retractor back (the tray) and lets go (G)
  await a.selectHand('right'); await press('Withdraw right hand').catch(() => {}); await delay(2000);
  await a.selectHand('left');
  await press('Brain retractor');
  await wait(async () => (await a.pose('left'))?.instrument === 'brain_retractor' && !(await a.pose('left'))?.placed, 'the retractor taken back', 90000).catch(() => {});
  await wait(async () => !(await a.cardText('left'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  await rec('the left hand has the retractor back (still holding)');
  await a.holdKey('KeyG', 150); await delay(400);
  await a.selectHand('left'); await press('Withdraw left hand').catch(() => {});
  const released = Date.now();
  a.out.recovery = [];
  for (const t of [0, 1000, 2500, 5000, 9000, 15000]) {
    while (Date.now() - released < t) await delay(100);
    a.out.recovery.push({t, deform: await deformationRows(a)});
  }
  await rec('15 s after the hold was let go', {}, 'x2-retain-released');
  // persistence: a tool exchange, then leaving for another site and returning
  await a.selectHand('right');
  await press('Frazier suction'); await delay(4000);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  await press('CUSA'); await delay(4000);
  await wait(async () => !(await a.cardText('right'))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  await rec('after a tool exchange (CUSA, suction, CUSA)');
  if (a.options.siteB) {
    const B = await pixelDrawing(a, a.options.siteB, null, 3);
    if (B) await bringAt(a, slot, {x: B.pixel[0], y: B.pixel[1]});
    await rec('at another site B', {B}, 'x2-retain-at-B');
  }
  await ensureView(a);
  const T2 = (await pixelDrawing(a, T1.point, null, 4)) ?? T1;
  await bringAt(a, slot, {x: T2.pixel[0], y: T2.pixel[1]});
  const fed2 = await advanceTo(a, slot, T1.point, {maxMs: 12000});
  const back = await rec('back at the target without the retractor: F then W', {fed: fed2, drawnNow: T2, query: await askQuery(a, slot, T1.point)}, 'x2-retain-back');
  // the cells the stroke emptied, read again in every later record of the engine's view
  const added = a.out.removal.removedCellsAdded;
  const keptIn = label => { const r = a.out.records.find(x => x.label === label) ?? a.out.records.at(-1); const s = new Set(r.removed ?? []); return added.filter(c => s.has(c)).length; };
  a.out.persistence = {strokeEmptied: added.length, keptAfterRelease: keptIn('15 s after the hold was let go'), keptAfterExchange: keptIn('after a tool exchange (CUSA, suction, CUSA)'),
    keptAtReturn: keptIn(a.out.records.at(-1).label), reachableWithoutRetractor: back.right.distMm <= (a.options.tolMm ?? 2), distWithoutRetractorMm: back.right.distMm};
}

/** Stage bimanual (item 5): at a reached point (option target), the CUSA (right) fed there, then the suction (left) brought by F to the same pixel: what stops it (card,
 * touching query: the other instrument's shaft named), then the suction tilted away (Shift + arrow) and fed beside it; the CUSA removes with the suction in the cavity;
 * the minimum gap between the shafts is read from the touching query (an instrument within the skin is listed with its gap). */
async function accessBimanual(a) {
  const T0 = a.options.target.ras;
  if (a.options.orbit) a.out.orbitCamera = await orbit(a, a.options.orbit[0], a.options.orbit[1]);
  const d = await pixelDrawing(a, T0, 'tumor');
  if (!d) throw Error('target not drawn');
  const T = d.point;
  await a.begin();
  await bringAt(a, 'right', {x: d.pixel[0], y: d.pixel[1]});
  await advanceTo(a, 'right', T, {maxMs: 9000});
  await a.step('the CUSA at the point', {right: await handFacts(a, 'right', T)}, 'x2-both-cusa');
  const brought = await bringAt(a, 'left', {x: d.pixel[0], y: d.pixel[1]});
  const fed = await advanceTo(a, 'left', T, {maxMs: 9000});
  await delay(2000);
  await a.step('the suction brought to the same point', {brought: brought.events.slice(-4), fed, left: await handFacts(a, 'left', T), right: await handFacts(a, 'right', T)}, 'x2-both-interfere');
  a.out.resolve = [];
  for (const [arrow, ms] of a.options.fan ?? [['ArrowLeft', 1200], ['ArrowRight', 1200], ['ArrowUp', 1200], ['ArrowDown', 1200]]) {
    await a.selectHand('left'); await a.holdKey('KeyS', 1200);
    const deg = await tiltHand(a, 'left', arrow, ms);
    const steer = await steerByHand(a, 'left', T, {maxAdvanceMs: 12000, tolMm: 4});
    await delay(2000);
    const left = await handFacts(a, 'left', T);
    a.out.resolve.push({keys: `Shift+${arrow} ${ms} ms`, deg, end: steer.end, left});
    await a.step(`suction tilted Shift+${arrow} (${deg.toFixed(0)} deg): ${left.distMm.toFixed(1)} mm from the point`, {left}, null);
    if (left.distMm <= 4) break;
    await bringAt(a, 'left', {x: d.pixel[0], y: d.pixel[1]});
  }
  a.out.removal = await cusaStroke(a, 'right', T);
  await a.step('the CUSA removes with the suction beside it', {removal: {count: a.out.removal.removedCellsAddedCount}, left: await handFacts(a, 'left', T), right: await handFacts(a, 'right', T)}, 'x2-both-working');
}

/** The Reset button and its confirmation: the run restores its starting state. */
async function resetSandbox(a) {
  await a.press('Reset'); await delay(800); await a.press('Confirm reset').catch(() => {}); await delay(1500);
  await a.wait(async () => (await a.ui())?.run === 'running' && !!(await a.pose('left')), 'running after Reset', 240000); await delay(3000);
}

// ---- stage angles: one material landmark, two declared angles from one baseline, and what limits each --------------------------------------------------------
const STIFF_NAMES = /Vein|Artery|Vessel|bone|Diploe|Dura/i;
const dot3 = (u, v) => u[0] * v[0] + u[1] * v[1] + u[2] * v[2];
const unit3 = v => { const n = Math.hypot(...v); return v.map(x => x / n); };
const turned = (v, about, rad) => { const k = unit3(about), c = Math.cos(rad), s = Math.sin(rad), d = dot3(k, v) * (1 - c);
  const x = [k[1] * v[2] - k[2] * v[1], k[2] * v[0] - k[0] * v[2], k[0] * v[1] - k[1] * v[0]];
  return v.map((e, i) => e * c + x[i] * s + k[i] * d); };

/** Turn the selected tool's shaft about its tip to `axis` with Shift + arrows (Right turns about the view's up, Up about the view's right, at the steering's 30 degrees a
 * second), re-read and corrected until within 3 degrees; returns the keys pressed and the angle left. */
async function tiltTo(a, slot, axis) {
  const keys = [];
  let off = 180;
  for (let pass = 0; pass < 4; pass++) {
    const now = axisOfPose(await a.pose(slot)), cam = await a.camera();
    off = Math.acos(Math.max(-1, Math.min(1, dot3(now, axis)))) * 180 / Math.PI;
    if (off <= 3) break;
    let best = {miss: Infinity, yaw: 0, pitch: 0};
    for (let yaw = -100; yaw <= 100; yaw++) for (let pitch = -100; pitch <= 100; pitch++) {
      const miss = -dot3(turned(turned(now, cam.up, yaw * Math.PI / 180), cam.right, -pitch * Math.PI / 180), axis);
      if (miss < best.miss) best = {miss, yaw, pitch};
    }
    for (const [code, degrees] of [[best.yaw >= 0 ? 'ArrowRight' : 'ArrowLeft', Math.abs(best.yaw)], [best.pitch >= 0 ? 'ArrowUp' : 'ArrowDown', Math.abs(best.pitch)]]) {
      if (degrees < 2) continue;
      const ms = Math.round(degrees / 30 * 1000);
      await a.keyTo('ShiftLeft', true); await a.holdKey(code, ms); await a.keyTo('ShiftLeft', false); await delay(300);
      keys.push(`Shift+${code} ${ms} ms`);
    }
  }
  return {keys, offDeg: +off.toFixed(1)};
}

/** Look along the tool (Shift + right-drag, as a user orbits), so the arrows move it across its own shaft: without this a steeply leaned shaft lies in the view's
 * plane and no arrow can move it in depth. */
async function lookAlong(a, axis) {
  const sign = [1, 1], drags = [];
  let cam = await a.camera();
  for (let i = 0; i < 8 && dot3(cam.forward, axis) < .85; i++) {
    const want = axis.map((v, j) => v - dot3(axis, cam.forward) * cam.forward[j]), axisKey = Math.abs(dot3(want, cam.right)) >= Math.abs(dot3(want, cam.up)) ? 0 : 1;
    const drag = axisKey === 0 ? [sign[0] * 90 * Math.sign(dot3(want, cam.right)), 0] : [0, -sign[1] * 90 * Math.sign(dot3(want, cam.up))];
    const after = await orbit(a, drag[0], drag[1]);
    drags.push(drag);
    if (dot3(after.forward, axis) < dot3(cam.forward, axis)) sign[axisKey] = -sign[axisKey];
    cam = after;
  }
  return {drags, alongness: +dot3(cam.forward, axis).toFixed(2)};
}

/** Where the landmark's material is now: the drawn point of the baseline followed through the displacement row of its cell. */
const landmarkNow = (target, material, deform) => {
  const i = deform?.keys?.indexOf(target.key) ?? -1;
  return i < 0 ? material : material.map((v, k) => v + deform.rows[3 * i + k]);
};

/** The view has drawn the accepted state and the camera holds still: renderer ready, no "preparing" notice, the same projection 600 ms apart and no
 * cut inspection flying. Waits, and says how long, or what never settled. */
async function settled(a, maxMs = 20000) {
  const from = await a.now();
  const read = () => a.js(`(()=>({ready:document.querySelector('[data-renderer-ready]')?.dataset.rendererReady??null,notice:!!document.querySelector('.rl-viewer-preparing'),
    camera:document.querySelector('[data-accepted-tools][data-steer-projection]')?.dataset.steerProjection??null,inspecting:document.querySelector('.sandbox-inspect')?.getAttribute('aria-pressed')==='true'}))()`);
  let before = await read();
  for (;;) {
    await delay(600);
    const s = await read(), ms = Math.round((await a.now()) - from), still = s.camera === before.camera;
    if (s.ready === 'true' && !s.notice && still && !s.inspecting) return {cleared: true, ms};
    if (ms > maxMs) return {cleared: false, ms, ready: s.ready, notice: s.notice, cameraStill: still, inspecting: s.inspecting};
    before = s;
  }
}

/** The first drawn surface from the camera towards a RAS point: what hides it, or null when nothing stands more than 2 mm in front of it. */
async function hiddenBy(a, point) {
  const cam = await a.camera(), to = point.map((v, i) => v - cam.position[i]), len = Math.hypot(...to);
  const hit = await alongRay(a, cam.position, to.map(v => v / len));
  return hit && hit.distance < len - 2 ? {object: hit.object, material: hit.material, mmInFront: +(len - hit.distance).toFixed(1)} : null;
}
const alongRay = (a, origin, direction) => a.js(`(()=>{let out=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'along',origin:${a.q(origin)},direction:${a.q(direction)},reply:v=>{out=v}}}));return out})()`);

/** Click the checkbox or button whose label contains the words, opening the folds around it, as a user does. */
async function clickLabelled(a, words) {
  const at = await a.js(`(()=>{const e=[...document.querySelectorAll('.sandbox-panel label,.sandbox-panel button')].find(x=>x.textContent.includes(${a.q(words)}));if(!e)return null;
    for(let d=e.closest('details');d;d=d.parentElement.closest('details'))d.open=true;const t=e.querySelector('input')??e;t.scrollIntoView({block:'center'});const r=t.getBoundingClientRect();return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)}})()`);
  if (!at) return false;
  await delay(200);
  for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) await a.send('dispatchMouseEvent', {type, x: at.x, y: at.y, button: type === 'mouseMoved' ? 'none' : 'left', buttons: type === 'mousePressed' ? 1 : 0, clickCount: type === 'mouseMoved' ? 0 : 1});
  await delay(700);
  return true;
}

/** The volume of surgical freedom at a place about the accepted shaft (physics_clearance.surgical_freedom), asked of the engine's world as it is now. */
const freedomAt = (a, slot, point, axis) => a.js(`window.resectionApi.sandboxWorkingSite({caseHash:${a.q(a.options.caseHash)},pointRasMm:${a.q(point)},slot:${a.q(slot)},touching:{freedomAxis:${a.q(axis)}}})`)
  .then(r => r.freedom ? {hard: r.freedom, touchFree: r.freedomTouchFree ?? null} : r).catch(e => ({error: String(e)}));

/** After a trial's verdict: what the screen can show of it. The slices go to the tip with the app's own "Frame operative field", the view orbits
 * about the tip until tip and landmark are unhidden (or says what hides them), and the inspection-only transparency is shown once. Nothing
 * here moves a tool. */
async function evidenceStills(a, name, slot, landmark, probePixels) {
  const pose = await a.pose(slot), axis = axisOfPose(pose), row = {};
  row.drawnAtTip = await alongRay(a, pose.position.map((v, i) => v - axis[i] * 4), axis);   // the tool itself is not pickable: this is anatomy
  // Declared places (a vessel a card named): what the view draws first along the camera's ray to each, and how far in front of it.
  if (a.options.places) {
    const cam = await a.camera();
    row.places = [];
    for (const place of a.options.places) {
      const to = place.ras.map((v, i) => v - cam.position[i]), len = Math.hypot(...to), hit = await alongRay(a, cam.position, to.map(v => v / len));
      row.places.push({name: place.name, first: hit && {object: hit.object, material: hit.material, mmShortOfPlace: +(len - hit.distance).toFixed(1)}});
    }
  }
  if (probePixels) {
    const cam = await a.camera();
    row.probed = [];
    for (const [x, y] of probePixels) row.probed.push({x, y, hit: await pickMaterial(a, {x, y}, cam)});
  }
  const cam = await a.camera(), far = a.dist(cam.position, pose.position);
  // The handpiece as declared to contact and drawn: its capsule's radius.
  row.atStop = {cameraToTipMm: Math.round(far), fovDeg: cam.fov, paneHeightPx: Math.round(cam.rect[3] - cam.rect[1]), tipHiddenBy: await hiddenBy(a, pose.position)};
  row.framed = await clickLabelled(a, 'Frame operative field');
  await delay(1200);
  row.cursor = await a.js(String.raw`/RAS\s+(-?[\d.]+) \/ (-?[\d.]+) \/ (-?[\d.]+)/.exec(document.body.innerText)?.slice(1,4).map(Number)??null`);
  const views = [];
  for (const drag of [[0, 0], [150, 0], [150, 0], [0, 150], [-150, 0], [-150, 0], [-150, 0], [0, -150], [0, -150]]) {
    if (drag[0] || drag[1]) await orbit(a, drag[0], drag[1]);
    const view = await a.camera(), side = Math.abs(dot3(view.forward, axis));
    const hidden = {tip: await hiddenBy(a, pose.position), landmark: await hiddenBy(a, landmark)};
    views.push({drag, alongness: +side.toFixed(2), hidden});
    if (side < .6 && !hidden.tip && !hidden.landmark) break;
  }
  row.side = {orbits: views.length - 1, ...views.at(-1), settled: await settled(a)};
  if (!row.side.hidden.tip && !row.side.hidden.landmark) await a.still(name + '-side');
  else {
    // no orbit about the tip shows it: back to the view it was stopped in, then the inspection-only transparency
    for (const {drag} of views.slice(1).reverse()) await orbit(a, -drag[0], -drag[1]);
    row.through = await clickLabelled(a, 'Inspection-only transparency');
    if (row.through) {
      row.throughSettled = await settled(a);
      await a.still(name + '-through');
      await clickLabelled(a, 'Inspection-only transparency');
    }
  }
  // Once: whether the study's own anatomy view shows what the operative field does not (a declared vessel place).
  if (a.options.places && name === a.options.externalStill && await clickLabelled(a, 'External anatomy view')) {
    row.external = {settled: await settled(a), hidden: await hiddenBy(a, a.options.places[0].ras)};
    await a.still(name + '-external');
    await clickLabelled(a, 'Surgeon / Microscope');
  }
  return row;
}

/** The working view's own picks on an n×n grid of the field: per pixel the ray and the first drawn surface, to be compared offline with the engine's
 * cells along the same ray (every cell a tool can be stopped by in the open field has to be drawn). */
async function gridPicks(a, n) {
  const settle = await settled(a), f = await a.field(), cam = await a.camera();
  const cx = (cam.rect[0] + cam.rect[2]) / 2, cy = (cam.rect[1] + cam.rect[3]) / 2, scale = Math.tan(cam.fov * Math.PI / 360) / ((cam.rect[3] - cam.rect[1]) / 2);
  const rays = [];
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const x = Math.round(f.left + f.w * (i + .5) / n), y = Math.round(f.top + f.h * (j + .5) / n);
    const dir = cam.forward.map((v, k) => v + (x - cx) * scale * cam.right[k] - (y - cy) * scale * cam.up[k]), len = Math.hypot(...dir);
    rays.push({x, y, dir: dir.map(v => v / len)});
  }
  const hits = await a.js(`(${a.q(rays)}).map(r=>{let out=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'along',origin:${a.q(cam.position)},direction:r.dir,reply:v=>{out=v}}}));return out})`);
  return {settled: settle, origin: cam.position, rays: rays.map((r, k) => ({...r, hit: hits[k]}))};
}

/** Stage angles (access, items 3 and 5): for each declared target, from the same baseline (Reset between, the engine's state digest confirmed), the CUSA is drawn back,
 * leaned to each declared axis with Shift + arrows (inside the opening with backOutMs 0; at the landmark with atPlace), lined up with the arrows and fed with W toward the same material landmark. Every verdict is read from the engine
 * (accepted pose, what the posed tool touches at tip and shaft, the displacement rows), never from the query. Options: targets [{name, ras, key (the landmark's cell in
 * the scene grid), angles: [{name, axis, backOutMs?, atPlace?}]}], tolMm, backOutMs. The stage fails when an angle neither reaches nor shows what stops it, the baseline differs, no angle
 * reaches, no angle is blocked, none is limited by the shaft, or a stopped hand's card names nothing it touches. A lean that stops short records what stopped it. */
async function accessAngles(a) {
  const slot = a.options.slot ?? 'right', tolMm = a.options.tolMm ?? 2;
  a.options.deform = true;
  // The world's digest carries its clock, so the same start is read from the committed baseline's digest, the removal counts and the hand's pose.
  const view = () => engineView(a, ['removed', 'holds', 'cusaV4', 'nativeWorldV1']);   // the removal counts come with cusaV4
  const baseline = async () => ({view: await view(), pose: await a.pose(slot), deform: await deformationDump(a.js)});
  const removal = v => [v.removed?.length ?? null, v.removedSubSamples];
  const started = s => JSON.stringify([s.view.baselineDigest, ...removal(s.view)]);
  let first = null, used = false;
  a.out.targets = [];
  for (const target of a.options.targets) {
    const row = {name: target.name, ras: target.ras, angles: []};
    a.out.targets.push(row);
    for (const angle of target.angles) {
      if (used) await resetSandbox(a);
      used = true;
      await a.begin();
      const start = await baseline();
      first ??= start;
      if (a.options.gridProbe && !a.out.grid) { a.out.grid = await gridPicks(a, a.options.gridProbe); await a.step('working view before any tool moves', {}, 'access-angles-baseline'); }
      if (!row.material) {
        const u = landmarkNow(target, [0, 0, 0], start.deform);
        row.material = target.ras.map((v, i) => v - u[i]);
        row.query = await askQuery(a, slot, target.ras);
      }
      const trial = {name: angle.name, axis: angle.axis, baselineDigest: start.view.baselineDigest, removedBefore: removal(start.view), startTip: start.pose.position,
        sameBaseline: !!start.view.baselineDigest && started(start) === started(first) && a.dist(start.pose.position, first.pose.position) < .05};
      await a.selectHand(slot);
      // every injury line a card shows during this trial, however briefly
      await a.js(`(()=>{window.__accessInjury=[];window.__accessWatch?.disconnect();window.__accessWatch=new MutationObserver(()=>{for(const e of document.querySelectorAll('.sandbox-injury'))window.__accessInjury.push(e.textContent)});window.__accessWatch.observe(document.querySelector('.sandbox-panel'),{subtree:true,childList:true,characterData:true})})()`);
      // an angle declared with backOutMs 0 stays inside the opening
      await a.holdKey('KeyS', angle.backOutMs ?? a.options.backOutMs ?? 8000); await delay(400);
      // an angle declared atPlace goes down to the landmark first and is leaned there, about the tip: how far the working angle can change at the place
      if (angle.atPlace) {
        await lookAlong(a, axisOfPose(await a.pose(slot)));
        await steerByHand(a, slot, landmarkNow(target, row.material, await deformationDump(a.js)), {maxAdvanceMs: 40000, tolMm, alignMm: .4});
      }
      const beforeLean = await touching(a, slot, (await a.pose(slot)).position);
      trial.tilt = await tiltTo(a, slot, unit3(angle.axis));
      if (trial.tilt.offDeg > 5) {   // the lean stopped against something: what, at the moment it stopped
        await delay(1500);
        const f = await handFacts(a, slot, (await a.pose(slot)).position), met = Array.isArray(f.touches) ? f.touches : [];
        // a lean turns the shaft about the tip, so what already lay at the tip does not stop it: what limits is what is met now and was not before
        const had = new Set((beforeLean?.contacts ?? []).map(c => c.what + ' ' + c.part)), fresh = part => met.filter(c => c.part === part && !had.has(c.what + ' ' + part)).map(c => c.what);
        trial.turnStop = {tip: f.tip, quaternion: f.quaternion, reactionN: f.reactionN, touches: met, before: beforeLean?.contacts ?? null, card: f.card, atTip: fresh('tip'), atShaft: fresh('shaft')};
        await settled(a);
        await a.step(`${target.name}, ${angle.name}: the lean stopped ${trial.tilt.offDeg} degrees short`, {turnStop: trial.turnStop}, `access-angles-${target.name}-${row.angles.length + 1}-turn`);
      }
      trial.look = await lookAlong(a, axisOfPose(await a.pose(slot)));
      const steer = await steerByHand(a, slot, landmarkNow(target, row.material, await deformationDump(a.js)), {maxAdvanceMs: 40000, tolMm, alignMm: .4});
      trial.steer = {end: steer.end, trace: steer.trace.slice(-8)};
      await delay(2500);
      trial.injurySaid = await a.js('window.__accessInjury.length>0');
      const before = await deformationDump(a.js), at = landmarkNow(target, row.material, before);
      const facts = await handFacts(a, slot, at);
      const touches = Array.isArray(facts.touches) ? facts.touches : [];
      const here = part => touches.filter(c => c.part === part).map(c => c.what);
      Object.assign(trial, {facts, landmark: at, landmarkMovedMm: a.dist(at, target.ras), distMm: a.dist(facts.tip, at), atTip: here('tip'), atShaft: here('shaft')});
      trial.reached = trial.distMm <= tolMm;
      // A tool pushed into brain can break it (the blunt law) with nothing switched on: recorded beside the reach, in sub-samples of 1/64 mm^3.
      trial.removedAfter = removal(await view());
      // The shaft limits where stiff anatomy is against it and not at the tip: where the lean stopped, or where the tool stopped short of the place.
      const shaftOnly = s => !s.atTip.some(n => STIFF_NAMES.test(n)) && s.atShaft.some(n => STIFF_NAMES.test(n));
      trial.shaftLimited = !!(trial.turnStop && shaftOnly(trial.turnStop)) || (!trial.reached && shaftOnly(trial));
      const names = (s, list) => list.some(n => (s.card ?? []).join(' ').includes(n)), whats = list => list.map(c => c.what);
      // where the shaft limits the lean, the card must name the stiff structure the shaft met, not only something the tool touches
      const limiter = !trial.turnStop ? [] : shaftOnly(trial.turnStop) ? trial.turnStop.atShaft.filter(n => STIFF_NAMES.test(n)) : whats(trial.turnStop.touches);
      trial.cardNames = (trial.reached || names(facts, whats(touches))) && (!trial.turnStop || names(trial.turnStop, limiter));
      row.angles.push(trial);
      trial.settled = await settled(a);
      // The working space as the user gets it: the card's button for a tool at rest on the place, then the line it answers with (no query of the driver's).
      trial.spaceLine = null;
      const measure = `${slot === 'left' ? 'Left' : 'Right'} hand measure working space`;
      if (await a.js(`!!document.querySelector(${a.q(`[aria-label="${measure}"]`)})`)) {
        await a.press(measure);
        await a.wait(async () => !(await a.cardText(slot))?.some(t => t.startsWith('Measuring')), 'working space answered', 30000);
        trial.spaceLine = (await a.cardText(slot))?.find(t => /orking space/.test(t) && t !== 'Measure working space') ?? null;
      }
      const name = `access-angles-${target.name}-${row.angles.length}`;
      await a.step(`${target.name}, ${angle.name}: ${trial.reached ? 'reached' : 'not reached'} (${trial.distMm.toFixed(1)} mm)`,
        {tilt: trial.tilt, atTip: trial.atTip, atShaft: trial.atShaft, landmarkMovedMm: trial.landmarkMovedMm, spaceLine: trial.spaceLine, settled: trial.settled}, name);
      trial.evidence = await evidenceStills(a, name, slot, at, angle.probePixels?.[await a.js('String(innerWidth)')]);
      // Working space at the place, about the shaft that reached it, else about the declared approach (where the tip cannot stand the engine says what blocks it).
      trial.freedom = await freedomAt(a, slot, at, trial.reached ? axisOfPose(await a.pose(slot)) : unit3(angle.axis));
    }
  }
  const trials = a.out.targets.flatMap(t => t.angles);
  a.out.verdicts = {
    sameBaseline: trials.every(t => t.sameBaseline),
    everyStopHasACause: trials.every(t => (t.reached || t.atTip.length + t.atShaft.length > 0) && (!t.turnStop || t.turnStop.touches.length > 0)),
    oneReached: trials.some(t => t.reached), oneBlocked: trials.some(t => !t.reached), oneShaftLimited: trials.some(t => t.shaftLimited),
    cardNamesTheLimit: trials.every(t => t.cardNames), cardGivesTheWorkingSpace: trials.some(t => /at the tip \d/.test(t.spaceLine ?? '')),
  };
  const failed = Object.entries(a.out.verdicts).filter(([, ok]) => !ok).map(([name]) => name);
  if (failed.length) throw Error('access check failed: ' + failed.join(', '));
}

/** The placed instruments and their load from the engine's view (nativeWorldV1.placed: holdingForceN, reactionN), and the left pose's hold bits. */
async function holdState(a, label, extra = {}) {
  const v = await engineView(a), p = await a.pose('left'), d = await deformationDump(a.js);
  const mag = r => Array.isArray(r) ? Math.hypot(...r) : (typeof r === 'number' ? r : null);
  const row = {label, at: Date.now(), handReactionN: p?.reactionN ?? null, held: !!p?.held, grip: !!p?.grip, placed: !!p?.placed, contact: !!p?.contact, limited: !!p?.contactLimited, instrument: p?.instrument, tip: p?.position,
    placedTools: (v.placed ?? []).map(x => ({...x, reactionMagN: mag(x.reactionN)})), holds: v.holds, moved: d?.moved ?? null, maxDisplacementMm: d && d.rows.length ? Math.max(...Array.from({length: d.rows.length / 3}, (_, i) => Math.hypot(d.rows[3 * i], d.rows[3 * i + 1], d.rows[3 * i + 2]))) : 0,
    card: await a.cardText('left'), effect: await a.effect('left'), ...extra};
  (a.out.holdRows ??= []).push(row);
  await a.step('hold: ' + label, {hold: row});
  return row;
}

/** Stage holdprobe (the lead's request of December 21): ordinary-control sequences for a LOADED brain-retractor hold, read from the engine. options.runs is a list of
 * sequences; each is a list of steps: 'tray:NAME' (Tab to the left hand, the tray button), 'withdraw:SLOT' (the hand's Withdraw button), 'point:at' (F with the pointer
 * on where the view draws options.at), 'W:MS' / 'S:MS' / 'ArrowLeft:MS' ... (a key held), 'G' (the hold key), 'wait:S', 'state:LABEL' (the engine's view: placed
 * instruments with their reaction and holding force, the hold bits, the displacement rows, what the left tool touches, the card), 'reset' (the Reset button). */
async function accessHoldProbe(a) {
  const {press, wait} = a;
  await ensureView(a);
  const P = await pixelDrawing(a, a.options.at, null, 3);
  a.out.at = P;
  const settle = slot => wait(async () => !(await a.cardText(slot))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  a.out.runs = [];
  for (const [n, seq] of a.options.runs.entries()) {
    const run = {n, seq, rows: []}; a.out.runs.push(run);
    let touchAt = null;
    for (const stepSpec of seq) {
      const [op, arg] = stepSpec.split(':');
      if (op === 'tray') { await a.selectHand('left'); await press(arg); await settle('left'); await delay(1500); }
      else if (op === 'withdraw') { await a.selectHand(arg); await press('Withdraw ' + arg + ' hand').catch(() => {}); await delay(2500); }
      else if (op === 'point') { await ensureView(a); const b = await bringAt(a, 'left', {x: P.pixel[0], y: P.pixel[1]}); run.rows.push({step: stepSpec, bring: b.events.filter(e => e.event === 'surgical-bring-result').map(e => e.message ?? 'ok')}); }
      else if (op === 'G') { await a.selectHand('left'); await a.holdKey('KeyG', 120); await delay(2500); }
      else if (op === 'wait') { await delay(Number(arg) * 1000); }
      else if (op === 'reset') await resetSandbox(a);
      else if (op === 'state') {
        const p = await a.pose('left'), touch = p?.inserted ? await touching(a, 'left', p.position) : null;
        if (op === 'state' && arg === 'touch') touchAt = p?.position ?? null;
        const row = await holdState(a, `run ${n}: ${arg}`, {touches: touch?.contacts ?? touch, travelFromTouchMm: touchAt && p ? a.dist(p.position, touchAt) : null});
        run.rows.push({step: stepSpec, held: row.held, placed: row.placed, contact: row.contact, limited: row.limited, placedTools: row.placedTools, maxDisplacementMm: row.maxDisplacementMm, moved: row.moved, card: row.card, touches: row.touches, travelFromTouchMm: row.travelFromTouchMm});
        if (arg && arg.startsWith('still')) await a.still('x2-holdprobe-' + n + '-' + arg);
      }
      else { await a.selectHand('left'); await a.holdKey(op === 'W' ? 'KeyW' : op === 'S' ? 'KeyS' : op, Number(arg)); await delay(600); }
    }
  }
}

/** Stage demo (X2, the walk-through checked end to end): one drawn tumour place (options.target), ordinary controls only, every verdict read from the engine.
 * 1 the CUSA brought by F and fed by W: where it stops and on what; 2 the CUSA withdrawn, the left hand's brain retractor pointed onto the cortex beside it (options.at) and
 * pushed with W (held by the hand: its reaction from the POSE slot); 3 the CUSA brought again and fed: reached or not; 4 a CUSA stroke (Space with a short W feed):
 * the cells the engine emptied; 5 the left hand withdraws the retractor: the drawn surface at the target over 10 s, the emptied cells again; 6 a tool exchange of the right
 * hand and a visit to another place (options.siteB) and back: the emptied cells again and the reach without the retractor. */
async function accessDemo(a) {
  const {press, wait} = a, tol = a.options.tolMm ?? 2, t0 = Date.now();
  await ensureView(a);
  const settle = slot => wait(async () => !(await a.cardText(slot))?.some(t => /Switching|Withdrawing|Exchanging|Bringing|Moving/.test(t)), 'tool change finished', 90000).catch(() => {});
  const drawn = await pixelDrawing(a, a.options.target, 'tumor');
  if (!drawn) throw Error('the target is not drawn as tumour in the working view');
  const T = drawn.point, px = {x: drawn.pixel[0], y: drawn.pixel[1]};
  const facts = async (slot, label, extra = {}, still = null) => {
    const f = await handFacts(a, slot, T);
    const row = {label, slot, distMm: f.distMm, reachedTumour: f.distMm <= tol && touchesTumour(f), ...f, ...extra};
    (a.out.demo ??= []).push(row);
    await a.step('demo: ' + label, {demo: row}, still);
    return row;
  };
  a.out.target = {drawn, query: await askQuery(a, 'right', T)};
  // 1 the CUSA toward the drawn tumour
  await a.begin();
  const b1 = await bringAt(a, 'right', px);
  const f1 = await advanceTo(a, 'right', T, {tolMm: tol, maxMs: 8000});
  const before = await facts('right', '1 the CUSA brought (F) and fed (W) toward the drawn tumour', {bring: b1.events.filter(e => e.event === 'surgical-bring-result').map(e => e.message ?? 'ok'), feed: f1}, 'x2-demo-1-cusa-stopped');
  // 2 the retractor
  await a.begin();
  await a.selectHand('right'); await press('Withdraw right hand').catch(() => {}); await delay(2500);
  await a.selectHand('left'); await press('Brain retractor'); await settle('left'); await delay(1200);
  await ensureView(a);
  const R = await pixelDrawing(a, a.options.at, null, 3);
  if (!R) throw Error('the cortex to retract is not drawn');
  const surfaceBefore = await a.surfaceAt(px.x, px.y);
  const b2 = await bringAt(a, 'left', {x: R.pixel[0], y: R.pixel[1]});
  const touchTip = (await a.pose('left')).position;
  await a.holdKey('KeyW', a.options.pushMs ?? 1000); await delay(1500);
  const surfaceRetracted = await a.surfaceAt(px.x, px.y);
  const retract = await facts('left', '2 the retractor pointed onto the cortex (F) and pushed (W) by the left hand', {at: R, bring: b2.events.filter(e => e.event === 'surgical-bring-result').map(e => e.message ?? 'ok'),
    bladeTravelMm: a.dist((await a.pose('left')).position, touchTip), drawnSurfaceAtTargetMovedMm: surfaceBefore && surfaceRetracted ? a.dist(surfaceBefore, surfaceRetracted) : null,
    targetDrawnNow: await drawnAt(a, px)}, 'x2-demo-2-retracted');
  // 3 the CUSA again
  await a.begin();
  const T3 = (await pixelDrawing(a, T, 'tumor', 4)) ?? drawn;
  const b3 = await bringAt(a, 'right', {x: T3.pixel[0], y: T3.pixel[1]});
  const f3 = await advanceTo(a, 'right', T, {tolMm: tol, maxMs: 9000});
  const after = await facts('right', '3 with the retraction held: the CUSA brought (F) and fed (W) again', {bring: b3.events.filter(e => e.event === 'surgical-bring-result').map(e => e.message ?? 'ok'), feed: f3, drawnNow: T3,
    query: await askQuery(a, 'right', T)}, 'x2-demo-3-cusa-again');
  // 4 removal
  await a.begin();
  const removal = await cusaStroke(a, 'right', T, {feedMs: a.options.feedMs ?? 900, holdMs: a.options.strokeMs ?? 2500});
  const nearMm = removal.tip ? a.dist(removal.tip, T) : null;
  await facts('right', '4 a CUSA stroke (Space held, W 0.9 s)', {removed: {count: removal.removedCellsAddedCount, cells: removal.removedCellsAdded, subSamplesBefore: removal.subSamplesBefore, subSamplesAfter: removal.subSamplesAfter, tipToTargetMm: nearMm}}, 'x2-demo-4-removed');
  // 5 release
  await a.begin();
  await a.selectHand('left'); await press('Withdraw left hand').catch(() => {});
  const released = Date.now(), recovery = [];
  for (const t of [500, 2500, 5000, 10000]) { while (Date.now() - released < t) await delay(100); recovery.push({t, surface: await a.surfaceAt(px.x, px.y)}); }
  const kept = async () => { const v = await engineView(a); const s = new Set(v.removed ?? []); return removal.removedCellsAdded.filter(c => s.has(c)).length; };
  await facts('right', '5 10 s after the left hand withdrew the retractor', {recovery: recovery.map(r => ({t: r.t, movedFromRetractedMm: r.surface && surfaceRetracted ? a.dist(r.surface, surfaceRetracted) : null, fromBeforeMm: r.surface && surfaceBefore ? a.dist(r.surface, surfaceBefore) : null})),
    keptAfterRelease: await kept()}, 'x2-demo-5-released');
  // 6 tool exchange, another place and back
  await a.begin();
  await a.selectHand('right'); await press('Frazier suction'); await settle('right'); await delay(1500);
  await press('CUSA'); await settle('right'); await delay(1500);
  const keptAfterExchange = await kept();
  await ensureView(a);
  if (a.options.siteB) { const B = await pixelDrawing(a, a.options.siteB, null, 3); if (B) await bringAt(a, 'right', {x: B.pixel[0], y: B.pixel[1]}); }
  await ensureView(a);
  const T6 = (await pixelDrawing(a, T, null, 4)) ?? drawn;
  const b6 = await bringAt(a, 'right', {x: T6.pixel[0], y: T6.pixel[1]});
  const f6 = await advanceTo(a, 'right', T, {tolMm: tol, maxMs: 9000});
  const back = await facts('right', '6 after a tool exchange and a visit to B, back without the retractor: F and W', {bring: b6.events.filter(e => e.event === 'surgical-bring-result').map(e => e.message ?? 'ok'), feed: f6,
    keptAfterExchange, keptAtReturn: await kept(), drawnNow: T6, query: await askQuery(a, 'right', T)}, 'x2-demo-6-back');
  a.out.verdicts = {drawn: drawn.material === 'tumor', inaccessibleBefore: !before.reachedTumour, stopBeforeMm: before.distMm, retractorLoadedN: retract.reactionN, reachedAfter: after.reachedTumour, tipAfterMm: after.distMm,
    removedAtTarget: removal.removedCellsAddedCount, keptAfterRelease: (a.out.demo.find(r => r.label.startsWith('5')) ?? {}).keptAfterRelease, keptAfterExchange, keptAtReturn: back.keptAtReturn, reachedWithoutRetractor: back.reachedTumour};
  a.out.durationS = (Date.now() - t0) / 1000;
}

module.exports = {sandboxAccess, accessCensus, accessLayers, accessGhost, axisOfPose, steerByHand, accessReach, reachOver, accessProgress, accessToolChange, deformationDump, accessRetract, accessBoth, pickMaterial, nearestOfMaterial, accessBone, accessDura, accessAccess, drawnAt, drawnPlaces, engineView, touching, askQuery, bringAt, advanceTo, handFacts, orbit, pixelDrawing, deformationRows, ensureView, touchesTumour, accessPhysical, accessPoint, tiltHand, accessTilt, cusaStroke, accessRetain, accessBimanual, holdState, accessHoldProbe, accessDemo};
