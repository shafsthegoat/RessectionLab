'use strict';
// Hidden exercise of the real inspection and unpowered CUSA. The only inputs
// are the same controls a user has. Read the map that crossed the IPC boundary.
const {delay, dist, dot3, sub3, lateralOf} = require('./live-session-tools.cjs');

function expectedAt(map, direction, index) {
  const d = map.directions[direction], code = d.limits[0][index];
  if (code == null || !map.targets.retainedSamples[index]) throw Error('Missing vessel or target evidence at the requested place');
  const structure = code === 0 ? null : map.structures[Math.abs(code)-1];
  if (code !== 0 && (!structure?.name || !Number.isFinite(d.shortMm[index])))
    throw Error('Incomplete nominal obstruction at the requested place');
  return {index, ras: map.targets.ras[index], axis: d.axis, classification: d.classification[index],
    obstacle: structure?.name ?? null, label: structure?.label ?? null, part: !code ? null : code > 0 ? 'tip' : 'shaft',
    shortMm: d.shortMm[index], firstChange: d.firstFlip[index] ? map.variants[d.firstFlip[index]] : null};
}

function matchStop(prediction, facts, toleranceMm) {
  if (facts.inserted !== true || facts.instrument !== 'cusa' || facts.active !== false ||
      !Number.isFinite(facts.distMm) || facts.distMm < 0 || !Number.isFinite(facts.stiffForceN)) return false;
  if (prediction.obstacle === null)
    return facts.distMm <= toleranceMm && facts.stopTip === null && facts.stopShaft === null && facts.stiffForceN === 0;
  const named = Array.isArray(facts.touches) && facts.touches.some(t => t.what === prediction.obstacle && t.part === prediction.part);
  const stop = prediction.part === 'tip' ? facts.stopTip : facts.stopShaft;
  return !!stop && named && facts.contact === true && facts.stiffForceN > 0 &&
    (prediction.obstacle !== 'Vein' || stop === 'vein') &&
    facts.distMm > toleranceMm && Math.abs(facts.distMm-prediction.shortMm) <= 1.;
}

function firstMatches(prediction, steer, settled) {
  if (prediction.obstacle === null) return steer.end === 'arrived';
  const first = steer.trace.at(-1);
  const field = prediction.part === 'tip' ? 'stopTip' : 'stopShaft';
  const part = first?.[field];
  return steer.end === 'first stiff contact' && !!part && first.contact === true &&
    part === settled[field] && Number.isFinite(settled.stiffForceN) && settled.stiffForceN > 0 &&
    (prediction.obstacle !== 'Vein' || part === 'vein') &&
    Math.abs(first.dist - prediction.shortMm) <= 1.;
}

/** A geometrical touch can carry no force. Keep that reading. At most
 * one small additional press may test whether this same contact resists.
 * Never press again against a loaded tool or a force that is unknown. */
function confirmTouch(steer, hand) {
  const first = steer.trace.at(-1);
  return steer.end === 'first stiff contact' && hand.inserted === true && hand.active === false &&
    hand.contact === true && hand.stiffForceN === 0 && !!(first?.stopTip || first?.stopShaft) &&
    first.stopTip === hand.stopTip && first.stopShaft === hand.stopShaft;
}

async function inspect(a, {lastMap, tiltTo, axisOfPose}) {
  const slot = 'right';
  const cursor = () => a.js(String.raw`/RAS\s+(-?[\d.]+) \/ (-?[\d.]+) \/ (-?[\d.]+)/.exec(document.body.innerText)?.slice(1,4).map(Number)??null`);
  const read = async name => {
    await delay(700);
    const row = await a.js(`(()=>{const pane=document.querySelector('.reach-outline'),site=document.querySelector('.reach-site');
      return {index:Number(site?.dataset.reachSite),caption:site?.innerText,legend:pane?.querySelector('.reach-legend')?.innerText,
        heading:document.querySelector('.reach-headline')?.innerText,focus:document.activeElement?.outerHTML?.slice(0,125)};})()`);
    row.cursor = await cursor();
    row.still = (await a.still(name)).app;
    return row;
  };
  await a.selectHand(slot);
  const original = await a.pose(slot);
  if (original.instrument !== 'cusa' || !original.inserted || original.active) throw Error('Start with the inactive inserted CUSA');
  if (!await a.js("!!document.querySelector('.reach-launch')")) throw Error('Compare reach missing from assisted prepared Sandbox');
  await a.still('reach-before');
  await a.press('Compare reach');
  await a.press('Save direction');
  await a.wait(() => a.js("!!document.querySelector('.reach-saved')"), 'heading saved', 4000);
  await a.still('reach-saved');
  // With the end off tissue, change heading using the production steering keys.
  await a.holdKey('KeyS', a.options.backOutMs ?? 8000);
  await delay(500);
  const axis = a.options.lean, length = Math.hypot(...axis);
  const tilt = await tiltTo(a, slot, axis.map(v => v/length));
  const before = await cursor();
  const view = await a.camera();
  const turn = await a.pose(slot);
  if (dot3(axisOfPose(turn),axisOfPose(original)) > .995) throw Error('Both headings still coincide');
  await a.press('Pause & compare');
  await a.wait(() => a.js("!!document.querySelector('[data-reach-rendered],.reach-launch [role=alert]')"), 'map rendered', 65000);
  const observed = lastMap();
  if (observed?.status !== 'map') throw Error('Missing comparison: '+JSON.stringify(observed));
  const map = observed.map;
  const opening = await read('reach-open');
  const at = await a.js(`(()=>{const c=document.querySelector('.reach-outline canvas'),r=c.getBoundingClientRect();
    return [Math.round(r.x+r.width/2),Math.round(r.y+r.height/2)]})()`);
  async function click(x,y) {
    for (const type of ['mouseMoved','mousePressed','mouseReleased'])
      await a.send('dispatchMouseEvent', {type,x,y,button:type==='mouseMoved'?'none':'left',buttons:type==='mousePressed'?1:0,clickCount:type==='mouseMoved'?0:1});
  }
  await click(...at);
  await a.keyTo('ArrowRight', true); await a.keyTo('ArrowRight', false);
  await a.press('Zoom in on outline');
  const selected = await read('reach-picked');
  if (map.comparison.sensitive) await a.press('Next sensitive place');
  const sensitive = await read('reach-sensitive');
  await a.press('Directions and model details'); await delay(300);
  await a.still('reach-details');
  const table = await a.js(`(()=>{const t=document.querySelector('.reach-evidence table');
    t.scrollIntoView({block:'end'});return {rows:t.tBodies[0].rows.length, fits:t.clientWidth<=t.parentElement.clientWidth+1}})()`);
  await delay(200); await a.still('reach-variants');
  const slider = await a.js(`(()=>{const r=document.querySelector('.reach-orbit input').getBoundingClientRect();
    return [Math.round(r.x+.53*r.width),Math.round(r.y+r.height/2)]})()`);
  await click(...slider); await delay(300);
  const cut = await a.js("Number(document.querySelector('.reach-orbit input').value)");
  await a.still('reach-depth');
  await a.press('Opening view');
  const depthReset = await a.js("document.querySelector('.reach-orbit input').value==='0'");
  for (const type of ['keyDown','keyUp'])
    await a.send('dispatchKeyEvent', {type,key:'Escape',code:'Escape',windowsVirtualKeyCode:27,nativeVirtualKeyCode:27});
  await a.wait(() => a.js("!document.querySelector('.reach-outline')"), 'exit inspection', 4000);
  await delay(600);
  const after = await cursor(), restored = await a.camera();
  const paused = (await a.ui())?.run === 'paused';
  const buttonVisible = () => a.js(`(()=>{
    const b=document.activeElement;
    if(!b?.matches('.reach-launch button')||b.textContent.trim()!=='Compare'||b.disabled)return false;
    const r=b.getBoundingClientRect();
    return [r.top+2,r.bottom-2].every(y=>b.contains(document.elementFromPoint(r.left+r.width/2,y)));
  })()`);
  const afterEscape = await buttonVisible();
  await a.still('reach-return');
  // Reopen without advancing a tick. Check the cached answer including all
  // signs, changed labels and masks, then exit using the visible control.
  await a.press('Compare');
  await a.wait(() => a.js("!!document.querySelector('[data-reach-rendered],.reach-launch [role=alert]')"), 'repeat inspection', 65000);
  const repeated = lastMap();
  if (repeated === observed || repeated?.status !== 'map') throw Error('Missing repeat comparison');
  const cached = repeated.cachedStart && JSON.stringify(repeated.map) === JSON.stringify(map);
  await a.press('Back to paused field');
  await a.wait(() => a.js("!document.querySelector('.reach-outline')"), 'exit with Back', 4000);
  await delay(500);
  const returned = await cursor();
  const cursorMatches = row => row.cursor && map.targets.ras[row.index] && dist(map.targets.ras[row.index], row.cursor) < .1;
  const result = {
    matchedSaved: dist(map.directions[1].axis,axisOfPose(original)) < 1e-5,
    matchedCurrent: dist(map.directions[0].axis,axisOfPose(await a.pose(slot))) < 1e-5,
    linkedSlices: [opening, selected, sensitive].every(cursorMatches),
    picked: opening.index !== selected.index,
    sensitivePicked: !map.comparison.sensitive || map.directions.some(d => d.classification[sensitive.index] === 'S'),
    paused, cached, visibleReturn:afterEscape && await buttonVisible(),
    variants:table.fits && table.rows===map.variants.length, depth:cut>0 && depthReset,
    cursorReturned: !!(before && after && returned && dist(before,after)<.1 && dist(before,returned)<.1),
    cameraReturned: dist(view.position, restored.position)<1e-4 && dist(view.forward,restored.forward)<1e-5,
  };
  a.out.review = {opening, selected, sensitive, result, before, after, tilt, table, cut};
  await a.press('Resume');
  await a.wait(async () => (await a.ui())?.run === 'running', 'running on return', 30000);
  return map;
}

async function checkReach(a, helpers) {
  const {resetSandbox, engineView, axisOfPose, lookAlong, steerByHand, settled, handFacts} = helpers;
  const slot = 'right', toleranceMm = 2;
  // The engine publishes the removed sub-sample count only with cusaV4.
  const view = () => engineView(a, ['removed', 'holds', 'cusaV4', 'nativeWorldV1']);
  const baseline = await view();
  const map = await inspect(a, helpers);
  a.out.checks = [];
  // Make all predictions before moving. No fitted trajectory or deformation correction.
  const predictions = (a.options.places ?? []).map(i => expectedAt(map, 1, i));
  if (predictions.length && predictions.map(p=>p.classification).sort().join('') !== 'BRS')
    throw Error('Use exactly one all-reachable, one all-blocked and one sensitive place');
  for (const prediction of predictions) {
    await resetSandbox(a);
    await a.begin();
    const start = await view(), original = await a.pose(slot);
    if (!baseline.baselineDigest || start.baselineDigest !== baseline.baselineDigest ||
        dist(axisOfPose(original), prediction.axis) > 1e-5) throw Error('Start or axis changed on reset');
    await a.selectHand(slot);
    await a.holdKey('KeyS', a.options.backOutMs ?? 8000);
    await delay(500);
    await lookAlong(a, prediction.axis);
    const steer = await steerByHand(a, slot, prediction.ras,
      {tolMm: .75, alignMm: .28, firstStiff: true, maxAdvanceMs: 65000});
    await settled(a);
    let facts = await handFacts(a, slot, prediction.ras);
    if (confirmTouch(steer, facts)) {
      steer.unloaded = facts;
      await a.holdKey('KeyW', 75);
      await delay(175);
      await settled(a);
      facts = await handFacts(a, slot, prediction.ras);
    }
    const end = await view();
    const lateralMm = Math.hypot(...lateralOf(sub3(facts.tip,prediction.ras),prediction.axis));
    const unchanged = Number.isFinite(start.removedSubSamples) && start.removedSubSamples === end.removedSubSamples &&
      Array.isArray(start.removed) && JSON.stringify(start.removed) === JSON.stringify(end.removed);
    const passed = unchanged && lateralMm < 1 && firstMatches(prediction,steer,facts) && matchStop(prediction,facts,toleranceMm);
    const row = {prediction, facts, lateralMm, unchanged, steer, passed, baselineDigest:start.baselineDigest,
      before:[start.removed?.length,start.removedSubSamples],after:[end.removed?.length,end.removedSubSamples]};
    a.out.checks.push(row);
    await a.step('Place '+(prediction.index+1)+' '+prediction.classification+' '+(passed?'agrees':'differs')+
      ' at '+facts.distMm.toFixed(2)+' mm', {}, 'reach-'+prediction.classification);
  }
  const failed = Object.entries(a.out.review.result).filter(([,yes])=>!yes).map(([k])=>k);
  for (const c of a.out.checks) if (!c.passed) failed.push('place '+(c.prediction.index+1));
  if (failed.length) throw Error('Comparison check failed at '+failed.join(', '));
}

module.exports = {checkReach, expectedAt, firstMatches, matchStop, confirmTouch};
