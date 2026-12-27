'use strict';
// The skull opening of the hidden Sandbox session (`--sandbox --session --steps o`, unit B1): on the intact head, with the
// ordinary controls only (F with the pointer on the field, W and S, the arrows, Q and E, Space, G, L and the tool tray), a
// scalpel arc through the scalp, the scalp flap pulled back with forceps, two burr holes with the cranial drill, a craniotome
// kerf between and around them leaving one bridge, the bridge cut, the flap lifted with the bone flap holder and let go, and
// the dura incised. Nothing is authored in the engine: the arc, the holes and the kerf are places this driver chooses on the
// displayed surface (the app's own pick) and steers the hands to through the keys. Each step records what the cards said,
// how long it took, the engine's effect rows in its window and a still; a step that fails is recorded and the next one runs.
// SPEC.only names the steps to run (all but `reset` without it); SPEC.look[step] is a microscope view set before that step's still.
// Each still's row has the engine's newest bodies (`native.bodies`) and the bodies the page drew, each with the engine's row
// it was drawn from (`native.drawn[].pose`): RAS mm, unrounded. Only the second pair is of one state.
const sub3 = (a, b) => a.map((v, i) => v - b[i]);
const add3 = (a, b) => a.map((v, i) => v + b[i]);
const mul3 = (a, s) => a.map(v => v * s);
const dot3 = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0);
const norm3 = a => Math.hypot(...a);
const unit3 = a => mul3(a, 1 / norm3(a));
const cross3 = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];

/** Key times (s) a, b, c with a*e1 + b*e2 + c*e3 = delta, or null when the three directions do not span space. */
function solve3([e1, e2, e3], delta) {
  const det = (a, b, c) => dot3(a, cross3(b, c));
  const d = det(e1, e2, e3), scale = norm3(e1) * norm3(e2) * norm3(e3);
  if (!(scale > 0) || Math.abs(d) < 1e-3 * scale) return null;
  return [det(delta, e2, e3) / d, det(e1, delta, e3) / d, det(e1, e2, delta) / d];
}

// Only the stop force. The separate tissue load is not a skull stop.
function stoppedLoad(text) {
  const stop = text?.match(/stopped on [^·]*(?:skull|bone|something stiff)[^·]*·\s*(\d+(?:\.\d+)?)\s*N\b/i);
  return stop ? Number(stop[1]) : null;
}

// Steering may read only the actual drawn instrument and its hand card.
function drawnHand(js, slot) {
  const label = slot === 'left' ? 'Left' : 'Right';
  return js(`(()=>{const frame=window.__episodeHarness.lastDrawnFrame,p=frame?.slots?.[${JSON.stringify(slot)}];
    if(!p || (p.inserted && !p.visible))return null;
    const said=document.querySelector('[aria-label="${label} hand holding"]')?.textContent??'';
    return {serial:frame.serial,instrument:p.instrument,inserted:p.inserted,visible:p.visible,
      ...(p.inserted?{position:p.position,quaternion:p.quaternion}:{}),held:!!said&&!/nothing gripped/i.test(said)}})()`);
}

/** Why a Reset is not the start again: another episode, on the start's state and drawn as it, with none of the bodies of the last one. */
const resetFaults = ({before, reset, after}) => [
  [!after?.episode || after.episode === before?.episode, 'no new episode'],
  [!reset?.replyStateId || reset.replyStateId !== reset.baselineStateId, 'not the start state'],
  [!reset?.visible?.baseline, 'the first complete frame does not show the start'],
  [!after || after.bodies.length + after.owned > 0, 'the engine still holds bodies'],
  [!after || after.drawn.length > 0, 'the page still draws bodies'],
].filter(([fault]) => fault).map(([, why]) => why);

async function opening(h, spec) {
  const {js, q, key, holdKey, releaseAll, mouse, now, pose, freshPose, camera, pixelOf, surfaceAt, trayExchange, takeHand, bringAt,
    card, note, phase, sleep, out, shaft} = h;
  const report = out.opening = {spec, steps: [], stills: []};
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  const evidence = (from, to) => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r)return null;const rows=(r.meter?.summary?.().commandEvidence??[]).filter(c=>c.inputAt>=${from}&&c.inputAt<=${to});
    const fx=rows.flatMap(c=>(c.engineEffects??[]).map(e=>({...e,slot:c.slot})));const sum=f=>fx.reduce((a,e)=>a+(e[f]??0),0);
    const laws={};for(const e of fx)if(e.removalLaw)laws[e.removalLaw]=(laws[e.removalLaw]??0)+(e.removedSubSamples??0);
    const reasons={};for(const e of fx){const k=e.noRemovalReason??e.noEffectReason??e.contactStop;if(k)reasons[k]=(reasons[k]??0)+1;}
    const removedByLabel={};for(const e of fx)for(const [label,n] of Object.entries(e.removedByLabel??{}))removedByLabel[label]=(removedByLabel[label]??0)+n;
    return {scope:'published effects only',inputs:rows.length,effects:fx.length,
      ...(fx.length?{removedByLabel,removedSubSamples:sum('removedSubSamples'),removedCells:sum('removedCells'),laws,reasons}:{})}})()`);
  const native = () => js(`(()=>{const v=window.__episodeHarness.lastView;if(!v)return null;const b=v.rigidBodies,d=v.detachedCells;
    return {episode:v.episodeDisplay?.episodeId??null,owned:v.bodyCellsV1?.keys.length??0,bodies:b?Array.from(b.keys).map((id,i)=>({id,at:Array.from(b.rows.slice(13*i,13*i+3)),turn:Array.from(b.rows.slice(13*i+3,13*i+7))})):[],detachedCells:d?d.keys.length:0,
      drawn:JSON.parse(document.querySelector('[data-source-surfaces]')?.dataset.sourceSurfaces??'null')?.freeBodies??[],
      hot:v.temperatureV1?v.temperatureV1.keys.length:0,maxC:v.temperatureV1?Math.max(0,...Array.from(v.temperatureV1.rows).filter((_,i)=>i%(v.temperatureV1.width??1)===0)):null}})()`);
  const cardsOf = async slot => { const s = slot[0].toUpperCase() + slot.slice(1); return {effect: await card(s, 'last effect'), stopped: await card(s, 'tool change stopped'),
    holding: await card(s, 'holding'), progress: await card(s, 'progress'), depth: await card(s, 'depth')}; };
  const still = async name => { if (!h.shot) return null; const row = await h.shot(name); report.stills.push(row); return row; };
  const step = async (name, fn) => {
    if (spec.only ? !spec.only.includes(name) : name === 'reset') return null;
    const t0 = await now(), row = {name, start: t0, ok: false};
    report.steps.push(row);
    try {
      await phase('opening-' + name, 'o', async () => { Object.assign(row, await fn(row) ?? {}); });
      // A completed gesture does not establish which layer opened.
    } catch (error) {
      row.error = String(error.message ?? error).split('\n')[0];
      if (error?.constructor?.name === 'SessionOver') throw error;
    } finally {
      await releaseAll();
      row.end = await now(); row.seconds = (row.end - t0) / 1000;
      row.evidence = await evidence(t0, row.end).catch(() => null);
      row.cards = {right: await cardsOf('right').catch(() => null), left: await cardsOf('left').catch(() => null)};
      row.pose = {right: await pose('right'), left: await pose('left')};
      if (spec.look?.[name]) await h.aim(spec.look[name]).catch(error => { row.look = String(error); });
      await delay(600);
      row.native = await native().catch(() => null);
      row.still = (await still('o-' + name).catch(() => null))?.field ?? null;
      note('opening', name, row.ok ? 'ok' : 'FAILED', row.error ?? '', JSON.stringify(row.evidence ?? {}).slice(0, 300));
    }
    return row;
  };
  /** Steer the selected hand's tip to `target` with the arrows (camera plane) and W/S (along its shaft), from the tools as drawn. Works with
   * Space held (an active tool). Speeds are the production control's 5 mm/s; each press is at most `chunk` ms and the loop reads the pose back. */
  const steerTo = async (slot, target, {tries = 4, tolMm = .8, chunk = 1600} = {}) => {
    let p = null;
    for (let i = 0; i < tries; i++) {
      p = await freshPose(slot, 3000);
      if (!p?.inserted) return {ok: false, reason: 'not in the field', p};
      const delta = sub3(target, p.position);
      if (norm3(delta) <= tolMm) return {ok: true, errMm: norm3(delta), p};
      const cam = await camera();
      const t = solve3([cam.right, cam.up, shaft(p.quaternion)], delta);
      if (!t) return {ok: false, reason: 'camera axes and shaft do not span space', p};
      const moves = [[t[0], 'ArrowLeft', 'ArrowRight'], [t[1], 'ArrowDown', 'ArrowUp']], axial = [t[2], 'KeyS', 'KeyW'];
      if (t[2] < 0) moves.unshift(axial); else moves.push(axial);
      for (const [mm, negative, positive] of moves) if (Math.abs(mm) >= .2) await holdKey(mm < 0 ? negative : positive, Math.min(chunk, Math.abs(mm) / 5 * 1000));
    }
    p = await freshPose(slot, 3000);
    return {ok: p?.inserted && norm3(sub3(target, p.position)) <= tolMm * 2, errMm: p?.position ? norm3(sub3(target, p.position)) : null, p};
  };
  /** Steer only across the shaft (the arrows) toward `target`, with whatever keys the caller holds (W, Space) kept down. */
  const steerAcross = async (slot, target, {tries = 3, tolMm = .8, chunk = 1500, diagonal = false} = {}) => {
    let p = null;
    for (let i = 0; i < tries; i++) {
      p = await pose(slot);
      if (!p?.inserted) return {ok: false, reason: 'not in the field', p};
      const axis = shaft(p.quaternion), d = sub3(target, p.position), delta = sub3(d, mul3(axis, dot3(d, axis)));
      if (norm3(delta) <= tolMm) return {ok: true, errMm: norm3(delta), p};
      const cam = await camera(), across = v => sub3(v, mul3(axis, dot3(v, axis)));
      const t = solve3([across(cam.right), across(cam.up), axis], delta);
      if (!t) return {ok: false, reason: 'camera axes and shaft do not span space', p};
      // Draw an oblique side with the two arrows together so that the
      // blade does not alternate between the flats of a staircase.
      const travel = Math.min(Math.abs(t[0]), Math.abs(t[1]));
      if (diagonal && travel >= .35) {
        const x = t[0] < 0 ? 'ArrowLeft' : 'ArrowRight';
        await key(x, true);
        try { await holdKey(t[1] < 0 ? 'ArrowDown' : 'ArrowUp', Math.min(chunk, Math.SQRT2 * travel / 5 * 1000)); }
        finally { await key(x, false); }
        continue;
      }
      for (const [mm, negative, positive] of [[t[0], 'ArrowLeft', 'ArrowRight'], [t[1], 'ArrowDown', 'ArrowUp']])
        if (Math.abs(mm) >= .2) await holdKey(mm < 0 ? negative : positive, Math.min(chunk, Math.abs(mm) / 5 * 1000));
    }
    p = await pose(slot);
    const axis = shaft(p.quaternion), d = sub3(target, p.position), delta = sub3(d, mul3(axis, dot3(d, axis)));
    return {ok: norm3(delta) <= tolMm * 2, errMm: norm3(delta), p};
  };
  /** The blade's in-plane direction across the shaft (local X: the sharp parts' plane is local X/Z). */
  const localX = ([x, y, z, w]) => [1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)];
  const rollCal = {};
  const rollAngle = (p, dir, exact = false) => {
    const axis = shaft(p.quaternion), across = v => { const u = sub3(v, mul3(axis, dot3(v, axis))); return mul3(u, 1 / (norm3(u) || 1)); };
    const a = across(localX(p.quaternion)), b = across(dir);
    let t = Math.atan2(dot3(cross3(a, b), axis), dot3(a, b));
    if (!exact) { if (t > Math.PI / 2) t -= Math.PI; else if (t < -Math.PI / 2) t += Math.PI; }   // a blade cuts on both in-plane sides
    return t;
  };
  /** Roll the selected hand's tool (Q, E) until its blade plane holds `dir` (within 6 degrees). E's sense and rate are measured once. */
  const rollTo = async (slot, dir, exact = false) => {
    if (!rollCal.rate) {
      const p0 = await freshPose(slot, 3000), ref = localX(p0.quaternion);
      await holdKey('KeyE', 400);
      const p1 = await freshPose(slot, 3000);
      const t = rollAngle(p1, ref);   // the angle from the new X back to the old one
      rollCal.rate = Math.abs(t) / .4 || 30 * Math.PI / 180;
      rollCal.eTurnsPositive = t < 0;   // E turned X by -t
    }
    for (let i = 0; i < 3; i++) {
      const p = await pose(slot), t = rollAngle(p, dir, exact);
      if (Math.abs(t) <= 6 * Math.PI / 180) return t;
      const code = (t > 0) === rollCal.eTurnsPositive ? 'KeyE' : 'KeyQ';
      await holdKey(code, Math.min(3000, Math.abs(t) / rollCal.rate * 1000));
    }
    return rollAngle(await pose(slot), dir, exact);
  };
  /** Hold W (with Space when `power`) until the tip has gone `depthMm` past where it started along its shaft, or `limitMs`. */
  const feed = async (slot, depthMm, limitMs, power) => {
    const p0 = await freshPose(slot, 3000), axis = shaft(p0.quaternion), t0 = Date.now(), trace = [];
    if (power) await key('Space', true);
    await key('KeyW', true);
    let travel = 0;
    try {
      while (Date.now() - t0 < limitMs) {
        await sleep(250);
        const p = await pose(slot);
        travel = dot3(sub3(p.position, p0.position), axis);
        trace.push([Date.now() - t0, Math.round(travel * 100) / 100, p.contact == null ? null : Number(p.contact)]);
        if (travel >= depthMm) break;
      }
    } finally { await key('KeyW', false); if (power) await key('Space', false); }
    return {travelMm: travel, ms: Date.now() - t0, reached: travel >= depthMm, trace: trace.filter((_, i) => i % 4 === 0)};
  };
  // ---- the places: chosen on the displayed surface about the centre this driver picked (off the planned line) ----
  report.camera = await camera();
  const outward = spec.outwardRas ? unit3(spec.outwardRas) : mul3(report.camera.forward, -1);
  const centre = spec.scalpCentreRasMm;
  // A surface ray may pass through an instrument. Choose points only with both hands out.
  report.picks = [];
  const onScreen = async ([x, y]) => {
    if (!Number.isFinite(x) || !Number.isFinite(y)) throw Error('choose a finite pixel in the operative view');
    const [left, top, right, bottom] = (await camera()).rect;
    if (x < left || x >= right || y < top || y >= bottom) throw Error('point outside the operative view');
    const rightHand = await pose('right');
    if (rightHand?.inserted && !rightHand.held) {
      const cleared = await h.clearHand('right');
      if (!cleared.ok) throw Error(cleared.reason ?? 'cannot withdraw before picking');
    }
    const hands = [await pose('left'), await pose('right')];
    if (hands.some(p => !p || p.inserted || p.visible !== false)) throw Error('need an unobstructed drawn field before picking');
    const pixel = [Math.round(x), Math.round(y)];
    report.picks.push({pixel, frames: hands.map(p => p.serial)});
    return surfaceAt(...pixel);
  };
  const e1 = unit3(cross3(outward, Math.abs(outward[2]) < 1 ? [0, 0, 1] : [0, 1, 0])), e2 = cross3(outward, e1);
  const onSurface = async (r, angle) => {
    const p = add3(centre, add3(mul3(e1, r * Math.cos(angle)), mul3(e2, r * Math.sin(angle))));
    const px = pixelOf(await camera(), p);
    return onScreen([px.x, px.y]);
  };
  const deg = Math.PI / 180;
  const arc = [];
  const duraOnly = spec.startAt === 'dura';
  if ((duraOnly || spec.duraPixels) && spec.duraPixels?.length !== 2) throw Error('choose two displayed points for the dural draw');
  if (!duraOnly && spec.incisionPixels && spec.incisionPixels.length < 2) throw Error('choose at least two displayed points for the scalp draw');
  if (duraOnly) report.start = 'development window, scalp and bone already open';
  else if (spec.incisionPixels) {
    for (const pixel of spec.incisionPixels) arc.push({pixel, p: await onScreen(pixel)});
  } else {
    if (!(spec.arcStepDeg > 0)) throw Error('choose a positive angular step');
    for (let a = spec.arcFromDeg; a <= spec.arcToDeg; a += spec.arcStepDeg) arc.push({deg: a, p: await onSurface(spec.incisionRadiusMm, a * deg)});
  }
  report.arc = arc;
  // Pick and record every target on the uncut, displayed surface. A later
  // pick on an open line can be on the floor of the incision.
  const sections = [];
  if (spec.scalpLoadN !== undefined && (!(spec.scalpLoadN > 0) || !Number.isFinite(spec.scalpLoadN) ||
      !spec.reenter || !(spec.scalpDepthMm > 4) || !spec.incisionPixels || spec.drawFeed ||
      !Number.isFinite(spec.firstDrawMm ?? 3.5) || !((spec.firstDrawMm ?? 3.5) > 0)))
    throw Error('choose a positive stop load, two displayed endpoints, a depth beyond approach, and re-entry without held feed');
  if (spec.scalpApproachPixel && spec.incisionSectionMm === undefined) throw Error('choose a section length for a separate approach');
  if (spec.incisionSectionMm !== undefined) {
    const span = spec.incisionSectionMm;
    if (!(Number.isFinite(span) && span > 0 && spec.incisionPixels && spec.reenter))
      throw Error('choose displayed corners, a positive section length and re-entry');
    if (arc.some(x => !x.p)) throw Error('the stroke leaves the displayed surface');
    for (let i = 1; i < arc.length; i++) {
      const a = arc[i - 1], b = arc[i], distance = norm3(sub3(b.p, a.p));
      const count = Math.ceil(distance / span);
      if (!count || count > norm3(sub3(b.pixel, a.pixel))) throw Error('choose distinct corners and resolvable sections');
      const steps = Math.max(1, Math.round(distance / count / 2));
      let previous = a;
      for (let j = 0; j < count; j++) {
        const path = [previous];
        for (let k = 1; k <= steps; k++) {
          const t = (j + k / steps) / count;
          const pixel = add3(a.pixel, mul3(sub3(b.pixel, a.pixel), t)).map(Math.round);
          const p = await onScreen(pixel);
          if (!p) throw Error('the stroke leaves the displayed surface');
          path.push({pixel, p});
        }
        sections.push({side: i, path});
        previous = path.at(-1);
      }
    }
    report.sections = sections;
  }
  const bringTo = async (slot, point) => {
    const px = pixelOf(await camera(), point);
    // A tray exchange can already have brought in the new tool.
    if (!await onScreen([px.x, px.y])) throw Error('no visible surface to point at for F');
    return bringAt(slot, px, 60000);
  };
  /** A tray change brings the new tool to the surface under the pointer: point at the next place first, as a user would. */
  const exchangeAt = async (instrument, point) => {
    if (point) { const px = pixelOf(await camera(), point); await mouse('mouseMoved', Math.round(px.x), Math.round(px.y)); await delay(200); }
    try { return await trayExchange('right', instrument); }
    catch (error) {
      // A tray change can complete and its automatic, unpointed Bring stop. In that case the
      // explicit F under the pointer still has to find a clear way, just as it does by hand.
      const tool = await pose('right');
      const stopped = await card('Right', 'tool change stopped');
      // A withdrawn hand can still draw the *old* tool until F brings the new one in.
      // Honor an explicit retry on the card. Verify the drawn instrument before closing.
      if (point && tool && !tool.inserted && (tool.instrument === instrument ||
          / is in the right hand; press F to try again\.$/.test(stopped ?? '')))
        return {instrument, withdrawn: true, previous: tool.instrument, automaticBring: String(error.message ?? error)};
      throw error;
    }
  };

  const lift = async (row, tool, edge, middlePoint, pixel) => {
    if (!edge) throw Error('no visible edge at the requested point');
    row.exchange = await exchangeAt(tool, edge);
    row.bring = await bringTo('right', edge);
    if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
    if ((await pose('right'))?.instrument !== tool) throw Error('the chosen forceps is not drawn');
    row.advance = await feed('right', 4.5, 3000, false);
    await holdKey('KeyG', 80); await delay(1800);
    row.afterGrasp = await pose('right');
    if (!row.afterGrasp?.held) throw Error('the hand card reports no grip');
    const across = pixel ? sub3(edge, middlePoint) : sub3(centre, edge);
    if (norm3(across) < .1) throw Error('choose a grip on the flap side of the line');
    const back = mul3(unit3(add3(outward, unit3(across))), 18);
    row.pull = await steerTo('right', add3(row.afterGrasp.position, back), {tries: 3, tolMm: 1.5});
    row.held = (await pose('right'))?.held ?? null;
    await delay(1500);
    row.reflected = 'NOT MEASURED';
  };

  const openDura = async () => {
    const at = i => spec.duraPixels ? onScreen(spec.duraPixels[i]) : onSurface(spec.flapRadiusMm * .4, (spec.holes[0].deg + 90 + 30 * i) * deg);
    const mid = await at(0), next = await at(1);
    if (!mid || !next) throw Error('the dural stroke leaves the displayed surface');
    report.duraLine = [mid, next];
    await step('dura', async row => {
      await takeHand('right');
      row.exchange = await exchangeAt('scalpel', mid);
      row.bring = await bringTo('right', mid);
      if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
      row.rollDeg = (await rollTo('right', sub3(next, mid))) / deg;
      if (!Number.isFinite(row.rollDeg) || Math.abs(row.rollDeg) > 45) throw Error('the blade could not turn into the cut');
      await key('Space', true);
      try {
        row.advance = await feed('right', spec.duraDepthMm ?? 4.5, 4000, false);
        row.draw = await steerAcross('right', next, {tries: 2, tolMm: 1});
      } finally { await key('Space', false); }
      row.through = 'NOT MEASURED';
    });
    if (spec.scissorsPixel) await step('dural-scissors', async row => {
      const at = await onScreen(spec.scissorsPixel);
      if (!at) throw Error('no visible surface at the requested scissors point');
      row.exchange = await exchangeAt('dural_scissors', at);
      row.bring = await bringTo('right', at);
      if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
      row.beforeTilt = await pose('right');
      await key('ShiftLeft', true);
      try { await holdKey('ArrowLeft', 1800); } finally { await key('ShiftLeft', false); }
      row.afterTilt = await freshPose('right');
      row.rollDeg = (await rollTo('right', outward)) / deg;
      row.advance = await feed('right', 3., 1800, false);
      await holdKey('Space', 450);
      row.through = 'NOT MEASURED';
    });
    if (spec.duraGripPixel) await step('dural-flap', async row => {
      const edge = await onScreen(spec.duraGripPixel);
      await lift(row, 'membrane_forceps', edge, mul3(add3(mid, next), .5), true);
    });
  };
  // A straight draw controlled by the same depth card as the user. Move
  // along the blade plane, backing off a stop without releasing the arrows.
  const drawByLoad = async (order, pass, track) => {
    const {forward, right, up} = await camera();
    const flat = d => sub3(d, mul3(forward, dot3(d, forward)));
    const start = order[0].p, end = order.at(-1).p;
    const length = norm3(flat(sub3(end, start)));
    if (length < .5) throw Error('choose a longer straight stroke');
    const dir = unit3(flat(sub3(end, start)));
    const station = p => dot3(sub3(p, start), dir);
    const stations = order.map(o => station(o.p));
    // Bring may have followed an oblique surface normal. Tilt the shaft
    // into the plane containing this stroke and the line of sight.
    const across = cross3(dir, forward);
    for (let i = 0; i < 3; i++) {
      const p = await pose('right');
      const angle = Math.asin(Math.max(-1, Math.min(1, dot3(shaft(p.quaternion), across))));
      if (Math.abs(angle) < 3 * deg) break;
      await key('ShiftLeft', true);
      try {
        for (const [basis, negative, positive] of [[right, 'ArrowLeft', 'ArrowRight'], [up, 'ArrowDown', 'ArrowUp']]) {
          const turn = dot3(across, basis) * angle / deg;
          if (Math.abs(turn) > 1) await holdKey(turn > 0 ? positive : negative, Math.abs(turn) * 1000 / 30);
        }
      } finally { await key('ShiftLeft', false); }
      await freshPose('right', 1500);
    }
    const roll = await rollTo('right', dir);
    if (!Number.isFinite(roll) || Math.abs(roll) > 15 * deg) throw Error('the edge could not turn along the stroke');
    const first = pass === 0 && spec.incisionPasses > 1;
    const targetDepth = first ? spec.firstDrawMm ?? 3.5 : spec.scalpDepthMm - 4;
    const record = {pass, rollDeg: roll / deg, targetDepth, start, end, readings: []};
    track.push(record);
    const pressed = new Set();
    const drive = async codes => {
      for (const code of pressed) if (!codes.includes(code)) { await key(code, false); pressed.delete(code); }
      for (const code of codes) if (!pressed.has(code)) { pressed.add(code); await key(code, true); }
    };
    let drawing = false, reachedBone = false, last = -1, changed = Date.now();
    const begin = changed;
    try {
      await drive(['Space', 'KeyW']);
      while (Date.now() - begin < 5500 + length * 1150) {
        await sleep(75);
        // At the mouth of a cut there may be no depth label. Keep the
        // original surface pick as the travel limit and the live tip as feedback.
        const p = await pose('right'), depth = await card('Right', 'depth') ?? '';
        if (!p?.inserted) throw Error('lost the drawn blade');
        const mm = station(p.position);
        let k = 1;
        while (k + 1 < stations.length && mm > stations[k]) k++;
        const s = Math.min(1, Math.max(0, (mm - stations[k - 1]) / (stations[k] - stations[k - 1])));
        const surface = add3(order[k - 1].p, mul3(sub3(order[k].p, order[k - 1].p), s));
        const below = dot3(sub3(p.position, surface), forward);
        const force = stoppedLoad(depth);
        // The card can still name the skull when the tissue carries
        // the entire push. Don't feed into a fully deflected tool.
        const held = /held at the contact limit · in contact with [^·]*(?:skull|bone)/i.test(depth);
        if (force !== null || held) reachedBone = true;
        const ease = (force !== null && force >= spec.scalpLoadN) || held;
        if (!drawing && (reachedBone || below >= targetDepth - .2) && !ease) {
          drawing = true;
          changed = Date.now();
        }
        const next = ['Space'];
        if (drawing) {
          const horizon = Math.min(length - mm, 1.5);
          const correction = flat(sub3(surface, p.position));
          const delta = add3(mul3(dir, horizon - dot3(correction, dir)), correction);
          const x = dot3(delta, right), y = dot3(delta, up);
          if (Math.abs(x) >= .41 * Math.abs(y)) next.push(x < 0 ? 'ArrowLeft' : 'ArrowRight');
          if (Math.abs(y) >= .41 * Math.abs(x)) next.push(y < 0 ? 'ArrowDown' : 'ArrowUp');
          if (mm > last + .25) { last = mm; changed = Date.now(); }
        }
        if (ease || below > targetDepth + .3) next.push('KeyS');
        else if (force === null && below < targetDepth - .15) next.push('KeyW');
        record.readings.push({ms: Date.now() - begin, mm, below, depth, keys: [...pressed]});
        record.errMm = norm3(flat(sub3(end, p.position)));
        if (drawing && (record.errMm < .4 || mm >= length)) break;
        if (Date.now() - changed > (drawing ? 3200 : 5400)) break;
        await drive(next);
      }
    } finally { await drive([]); }
    record.reachedBone = reachedBone;
    record.stopped = record.errMm > 1.2;
    record.effect = await card('Right', 'last effect');
  };
  if (duraOnly) { await openDura(); return report; }
  // 1. Scalpel arc through the scalp to the bone (the right hand starts with the scalpel on the intact head).
  await step('incision', async row => {
    await takeHand('right');
    const first = arc.find(x => x.p);
    if (!first) throw Error('no displayed surface along the chosen arc');
    const approachPoint = spec.scalpApproachPixel ? await onScreen(spec.scalpApproachPixel) : first.p;
    if (!approachPoint) throw Error('the approach leaves the displayed surface');
    await still('o-choice');
    row.bring = await bringTo('right', approachPoint);
    if (!row.bring.ok) throw Error('Bring to the arc start stopped: ' + row.bring.stopped);
    if (arc.length < 2 || arc.some(x => !x.p)) throw Error('the stroke leaves the displayed surface');
    const track = row.track = [];
    const draw = async (path, pass, section) => {
      const order = pass % 2 ? [...path].reverse() : path;
      const reposition = section ? !!(spec.scalpApproachPixel || section !== sections[0] || pass) : pass && spec.reenter;
      if (reposition) {
        // Lift clear, then use the arrows and W/S to approach this end of the chosen
        // stroke. Reversing while loaded can leave the distal end untouched.
        await holdKey('KeyS', 2500);
        const p = await freshPose('right', 3000);
        if (!p?.inserted) throw Error('the blade is out of the field');
        const aim = sub3(order[0].p, mul3(shaft(p.quaternion), 4));
        const approach = await steerTo('right', aim, {tries: 6, tolMm: .3});
        (row.returns ??= []).push(approach);
        if (!approach.ok) throw Error(approach.reason ?? 'could not reach the other end of the draw');
      }
      if (spec.scalpLoadN) return drawByLoad(order, pass, track);
      for (let i = 1; i < order.length; i++) {
        const dir = sub3(order[i].p, order[i - 1].p);
        // Turn before loading. Release the axial key as soon as the draw ends, including on interruption.
        const roll = await rollTo('right', dir);
        if (!Number.isFinite(roll) || Math.abs(roll) > Math.PI / 4) throw Error('the blade could not turn into the cut');
        await key('Space', true);
        try {
          if (i === 1 && (!pass || spec.reenter)) {
            const plunge = await feed('right', spec.scalpDepthMm, 3000, false);
            if (reposition) row.returns.at(-1).plunge = plunge;
            else row.plunge = plunge;
          }
          if (spec.drawFeed) await key('KeyW', true);
          else if (i % 3 === 1) await holdKey('KeyW', 250);
          const r = await steerAcross('right', order[i].p, {tries: 3, tolMm: .6, chunk: 1600, diagonal: !!section});
          const p = r.p ?? await pose('right');
          track.push({pass, target: order[i], rollDeg: roll / deg, errMm: r.errMm, depthMm: dot3(sub3(order[i].p, p.position), outward),
            depth: await card('Right', 'depth'), effect: await card('Right', 'last effect')});
        } finally {
          if (spec.drawFeed) await key('KeyW', false);
          await key('Space', false);
        }
      }
      if (!section) await still('o-draw-' + (pass + 1));
    };
    if (!sections.length) {
      for (let pass = 0; pass < spec.incisionPasses; pass++) await draw(arc, pass, null);
    } else {
      for (const section of sections) {
        section.start = await now();
        section.from = track.length;
        try {
          for (let pass = 0; pass < spec.incisionPasses; pass++) await draw(section.path, pass, section);
        } finally {
          section.end = await now();
          section.to = track.length;
        }
      }
    }
    // Endpoints say where the tool travelled. A nick or a deep tip alone is not a through cut.
    row.traversed = track.length > 0 && track.every(t => t.errMm <= 1.2);
    row.through = 'NOT MEASURED';
  });
  if (spec.stopAfter === 'incision') return report;
  // 2. The scalp flap: the scalpel withdrawn, forceps at the flap's free edge inside the arc, G, pull back toward the open side.
  await step('scalp-flap', async row => {
    await holdKey('KeyS', 2500);
    const edge = spec.gripPixel ? await onScreen(spec.gripPixel) : await onSurface(spec.incisionRadiusMm - 3, (spec.arcFromDeg + spec.arcToDeg) / 2 * deg);
    if (!arc[0]?.p || !arc.at(-1)?.p) throw Error('no visible incision endpoints');
    await lift(row, 'tumor_forceps', edge, mul3(add3(arc[0].p, arc.at(-1).p), .5), !!spec.gripPixel);
  });
  if (spec.stopAfter === 'scalp-flap' || !centre) return report;
  // 3. Two burr holes with the cranial drill, on the bone under the scalp flap.
  for (const [i, hole] of spec.holes.entries()) {
    await step('burr-' + (i + 1), async row => {
      const at = await onSurface(hole.r, hole.deg * deg);
      row.exchange = await exchangeAt('cranial_drill', at);
      row.target = at;
      row.bring = await bringTo('right', at);
      if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
      row.feed = await feed('right', spec.drillDepthMm, spec.drillLimitMs, true);
      await holdKey('KeyS', 2500);
      // Inspect cut (I): the near-axis view of the bore, for the margins of the opening; I again returns.
      await delay(1500); await holdKey('KeyI', 80); await delay(3000);
      row.inspect = (await still('o-burr-' + (i + 1) + '-inspect').catch(() => null))?.field ?? null;
      await holdKey('KeyI', 80); await delay(1500);
      row.ok = row.feed.reached;
    });
  }
  // 4. The craniotome: into the first hole, below the inner table, round the long way to the second hole and on, leaving a bridge before the first.
  const kerf = [], course = [], bridge = [];
  await step('kerf', async row => {
    const h0 = spec.holes[0];
    const at = await onSurface(h0.r, h0.deg * deg);
    // As for the scalp, choose the whole course before the approach, including the bridge.
    const end = h0.deg + 360 - spec.bridgeDeg;
    for (let a = h0.deg + spec.kerfStepDeg; a <= end; a += spec.kerfStepDeg)
      course.push([a, await onSurface(spec.flapRadiusMm, a * deg)]);
    for (let a = end + spec.kerfStepDeg; a <= h0.deg + 360 + spec.kerfStepDeg; a += spec.kerfStepDeg)
      bridge.push([a, await onSurface(spec.flapRadiusMm, a * deg)]);
    row.exchange = await exchangeAt('craniotome', at);
    row.bring = await bringTo('right', at);
    if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
    row.enter = await feed('right', spec.craniotomeDepthMm, 8000, false);
    await key('Space', true);
    for (const [a, s] of course) {
      if (!s) continue;
      const here = (await pose('right')).position;
      const roll = await rollTo('right', sub3(here, s), true);   // the guard post (local +X, 1.55 mm off the cutter) trails the cut
      const r = await steerAcross('right', s, {tries: 2, tolMm: 1, chunk: 1500});
      kerf.push({deg: a, rollDeg: Math.round(roll * 180 / Math.PI), errMm: r.errMm && Math.round(r.errMm * 100) / 100, contact: r.p?.contact ?? null});
      if (kerf.length > 4 && kerf.slice(-4).every(k => k.errMm > 3)) { row.stalled = a; break; }
    }
    await key('Space', false);
    row.kerf = kerf;
    row.ok = !row.stalled;
  });
  // 5. The bridge.
  await step('bridge', async row => {
    if (!kerf.length) throw Error('no kerf to extend');
    await key('Space', true);
    const track = [];
    for (const [a, s] of bridge) {
      if (!s) continue;
      const here = (await pose('right')).position;
      await rollTo('right', sub3(here, s), true);
      const r = await steerAcross('right', s, {tries: 2, tolMm: 1, chunk: 1500});
      track.push({deg: a, errMm: r.errMm && Math.round(r.errMm * 100) / 100});
    }
    await key('Space', false);
    await holdKey('KeyS', 3000);
    row.track = track;
    row.ok = ((await native())?.bodies ?? []).length > 0;
  });
  // 6. The flap holder: at the flap's centre, close, lift.
  await step('lift', async row => {
    const mid = await onSurface(spec.flapRadiusMm * .5, (spec.holes[0].deg + 180) * deg);
    row.exchange = await exchangeAt('bone_flap_holder', mid);
    row.bring = await bringTo('right', mid);
    row.advance = await feed('right', 4, 3000, false);
    await holdKey('KeyG', 80); await delay(1500);
    row.afterGrasp = await pose('right');
    const before = await native();
    await holdKey('KeyS', 2500); await delay(800);
    const after = await native();
    row.bodiesBefore = before?.bodies; row.bodiesAfter = after?.bodies;
    row.ok = !!(row.afterGrasp?.held || row.afterGrasp?.grip);
  });
  // 7. Let go (L) and the flap as a body.
  await step('let-go', async row => {
    await holdKey('ArrowLeft', 1500);
    await holdKey('KeyL', 80); await delay(2500);
    row.after = await native();
    row.ok = true;
  });
  // 8. The dural opening is a separate claim, scored from the actual material changes.
  await openDura();
  // 9. Reach: the CUSA brought to the middle of the opening: what the engine says about the way there (the card), and a still.
  await step('reach', async row => {
    const mid = await onSurface(0, 0);
    row.exchange = await exchangeAt('cusa', mid);
    row.bring = await bringTo('right', mid);
    row.ok = !!row.bring?.ok;
  });
  // 10. Reset: the start again, with none of the bodies this session freed.
  await step('reset', async row => {
    row.before = await native();
    row.reset = await h.reset('reset 1');
    row.after = await native();
    row.faults = resetFaults(row);
    row.ok = !row.faults.length;
  });
  return report;
}

module.exports = {opening, solve3, stoppedLoad, drawnHand};
