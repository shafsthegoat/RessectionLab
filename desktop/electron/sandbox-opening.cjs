'use strict';
// The skull opening of the hidden Sandbox session (`--sandbox --session --steps o`, unit B1): on the intact head, with the
// ordinary controls only (F with the pointer on the field, W and S, the arrows, Q and E, Space, G, L and the tool tray), a
// scalpel arc through the scalp, the scalp flap pulled back with forceps, two burr holes with the cranial drill, a craniotome
// kerf between and around them leaving one bridge, the bridge cut, the flap lifted with the bone flap holder and let go, and
// the dura incised. Nothing is authored in the engine: the arc, the holes and the kerf are places this driver chooses on the
// displayed surface (the app's own pick) and steers the hands to through the keys. Each step records what the cards said,
// how long it took, the engine's effect rows in its window and a still; a step that fails is recorded and the next one runs.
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
    return {bodies:b?Array.from(b.keys).map((id,i)=>({id,at:Array.from(b.rows.slice(13*i,13*i+3)).map(x=>Math.round(x*100)/100)})):[],detachedCells:d?d.keys.length:0,
      hot:v.temperatureV1?v.temperatureV1.keys.length:0,maxC:v.temperatureV1?Math.max(0,...Array.from(v.temperatureV1.rows).filter((_,i)=>i%(v.temperatureV1.width??1)===0)):null}})()`);
  const cardsOf = async slot => { const s = slot[0].toUpperCase() + slot.slice(1); return {effect: await card(s, 'last effect'), stopped: await card(s, 'tool change stopped'),
    holding: await card(s, 'holding'), progress: await card(s, 'progress'), depth: await card(s, 'depth')}; };
  const still = async name => { if (!h.shot) return null; const row = await h.shot(name); report.stills.push(row); return row; };
  const step = async (name, fn) => {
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
      row.native = await native().catch(() => null);
      row.pose = {right: await pose('right'), left: await pose('left')};
      await delay(600);
      row.still = (await still('o-' + name).catch(() => null))?.field ?? null;
      note('opening', name, row.ok ? 'ok' : 'FAILED', row.error ?? '', JSON.stringify(row.evidence ?? {}).slice(0, 300));
    }
    return row;
  };
  /** Steer the selected hand's tip to `target` with the arrows (camera plane) and W/S (along its shaft), from the poses the engine accepted. Works with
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
  const steerAcross = async (slot, target, {tries = 3, tolMm = .8, chunk = 1500} = {}) => {
    let p = null;
    for (let i = 0; i < tries; i++) {
      p = await pose(slot);
      if (!p?.inserted) return {ok: false, reason: 'not in the field', p};
      const axis = shaft(p.quaternion), d = sub3(target, p.position), delta = sub3(d, mul3(axis, dot3(d, axis)));
      if (norm3(delta) <= tolMm) return {ok: true, errMm: norm3(delta), p};
      const cam = await camera(), across = v => sub3(v, mul3(axis, dot3(v, axis)));
      const t = solve3([across(cam.right), across(cam.up), axis], delta);
      if (!t) return {ok: false, reason: 'camera axes and shaft do not span space', p};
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
  const onScreen = async ([x, y]) => {
    if (!Number.isFinite(x) || !Number.isFinite(y)) throw Error('choose a finite pixel in the operative view');
    const [left, top, right, bottom] = (await camera()).rect;
    if (x < left || x >= right || y < top || y >= bottom) throw Error('point outside the operative view');
    return surfaceAt(Math.round(x), Math.round(y));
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
  if (spec.tentMm !== undefined && (!(spec.tentMm > 0) || !Number.isFinite(spec.tentMm) ||
      !spec.duraGripPixel || !(spec.duraPixels?.length >= 2))) throw Error('choose a positive lift, a grip and at least two displayed points');
  if (!spec.tentMm && (duraOnly || spec.duraPixels) && spec.duraPixels?.length !== 2) throw Error('choose two displayed points for the dural draw');
  if (!duraOnly && spec.incisionPixels && spec.incisionPixels.length < 2) throw Error('choose at least two displayed points for the scalp draw');
  if (duraOnly) report.start = 'development window, scalp and bone already open';
  else if (spec.incisionPixels) {
    for (const pixel of spec.incisionPixels) arc.push({pixel, p: await onScreen(pixel)});
  } else {
    if (!(spec.arcStepDeg > 0)) throw Error('choose a positive angular step');
    for (let a = spec.arcFromDeg; a <= spec.arcToDeg; a += spec.arcStepDeg) arc.push({deg: a, p: await onSurface(spec.incisionRadiusMm, a * deg)});
  }
  report.arc = arc;
  const bringTo = async (slot, point) => { const px = pixelOf(await camera(), point); return bringAt(slot, px, 60000); };
  /** A tray change brings the new tool to the surface under the pointer: point at the next place first, as a user would. */
  const exchangeAt = async (instrument, point, slot = 'right') => {
    if (point) { const px = pixelOf(await camera(), point); await mouse('mouseMoved', Math.round(px.x), Math.round(px.y)); await delay(200); }
    try { return await trayExchange(slot, instrument); }
    catch (error) {
      // A tray change can complete and its automatic, unpointed Bring stop. In that case the
      // explicit F under the pointer still has to find a clear way, just as it does by hand.
      const tool = await pose(slot);
      const stopped = await card(slot === 'right' ? 'Right' : 'Left', 'tool change stopped');
      // A withdrawn hand can still draw the *old* tool until F brings the new one in.
      // Honor an explicit retry on the card. Verify the drawn instrument before closing.
      if (point && tool && !tool.inserted && (tool.instrument === instrument ||
          stopped?.endsWith(` is in the ${slot} hand; press F to try again.`)))
        return {instrument, withdrawn: true, previous: tool.instrument, automaticBring: String(error.message ?? error)};
      throw error;
    }
  };

  const grip = async (row, tool, edge) => {
    if (!edge) throw Error('no visible edge at the requested point');
    row.exchange = await exchangeAt(tool, edge);
    const hand = await pose('right');
    if (spec.steerGrip && hand?.inserted) {
      // After a tray change the hand can already be in the opening. Use the arrows
      // and W/S from there, stopping four millimetres short for the closing stroke.
      row.approach = await steerTo('right', sub3(edge, mul3(shaft(hand.quaternion), 4)), {tolMm: .5});
      if (!row.approach.ok) throw Error(row.approach.reason ?? 'could not steer to the lip');
    } else {
      row.bring = await bringTo('right', edge);
      if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
    }
    if ((await pose('right'))?.instrument !== tool) throw Error('the chosen forceps is not drawn');
    row.advance = await feed('right', 4.5, 3000, false);
    await holdKey('KeyG', 80); await delay(1800);
    row.afterGrasp = await pose('right');
    if (!row.afterGrasp?.held) throw Error('the hand card reports no grip');
  };
  const lift = async (row, tool, edge, middlePoint, pixel) => {
    await grip(row, tool, edge);
    const across = pixel ? sub3(edge, middlePoint) : sub3(centre, edge);
    if (norm3(across) < .1) throw Error('choose a grip on the flap side of the line');
    const back = mul3(unit3(add3(outward, unit3(across))), 18);
    row.pull = await steerTo('right', add3(row.afterGrasp.position, back), {tries: 3, tolMm: 1.5});
    row.held = (await pose('right'))?.held ?? null;
    await delay(1500);
    row.reflected = 'NOT MEASURED';
  };

  // The second hand uses the same tray and keyboard as the first. A held card
  // tells us when to stop. Only inspection of the recording can tell what lifted.
  const tent = async (points, edge) => {
    const held = async () => {
      const p = await pose('right');
      if (!p?.held) throw Error('the membrane forceps lost their grip');
      return p;
    };
    const take = await step('dural-lift', async row => {
      await grip(row, 'membrane_forceps', edge);
      await holdKey('KeyS', spec.tentMm * 1000 / 5);
      await delay(500);
      row.tented = await held();
      row.lift = dot3(sub3(row.tented.position, row.afterGrasp.position), outward);
      if (row.lift <= 0) throw Error('the forceps did not rise');
      row.tissueHeight = 'NOT MEASURED';
    });
    if (take.error) return;
    const cut = await step('dural-scissors', async row => {
      await held();
      const px = pixelOf(await camera(), points[0]);
      await takeHand('left');
      row.exchange = await exchangeAt('dural_scissors', points[0], 'left');
      if (!(await pose('left'))?.inserted) {
        row.bring = await bringAt('left', px, 60000);
        if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
      }
      const left = await pose('left');
      if (!left?.inserted || left.instrument !== 'dural_scissors') throw Error('the scissors are not in the field');
      const cam = await camera(), dir = unit3(sub3(points[1], points[0]));
      const along = dot3(dir, cam.right), up = dot3(dir, cam.up);
      // Free tilt about the tip, then roll to put the two jaws above and below the nick.
      await key('ShiftLeft', true);
      try {
        if (Math.abs(along) > .1) await holdKey(along > 0 ? 'ArrowLeft' : 'ArrowRight', Math.round(1200 * Math.abs(along)));
        if (Math.abs(up) > .1) await holdKey(up > 0 ? 'ArrowDown' : 'ArrowUp', Math.round(1200 * Math.abs(up)));
      } finally { await key('ShiftLeft', false); }
      // The blunt toe is on local -X. Match the sense as well as the plane.
      row.rollDeg = await rollTo('left', outward, true) / deg;
      if (!Number.isFinite(row.rollDeg) || Math.abs(row.rollDeg) > 45) throw Error('the scissors could not turn into the cut');
      row.track = [];
      for (const point of points) {
        await held();
        // The pointer supplied every vertex. Keep the blade midpoint above the original surface.
        const at = await steerTo('left', add3(point, mul3(outward, .5 * take.lift)), {tolMm: .4});
        row.track.push(at);
        if (!at.ok) throw Error(at.reason ?? 'the scissors stopped short of the selected point');
        await held();
        await holdKey('Space', 450);
        await delay(250);
        at.effect = await card('Left', 'last effect');
      }
      row.through = 'NOT MEASURED';
      await holdKey('KeyS', 1500);
      await held();
    });
    if (cut.error) return;
    await step('dural-flap', async row => {
      await takeHand('right');
      const p = await held();
      const away = sub3(edge, points[0]);
      const back = mul3(unit3(add3(outward, unit3(away))), 18);
      row.pull = await steerTo('right', add3(p.position, back), {tries: 3, tolMm: 1.5});
      await delay(1500);
      row.after = await held();
      row.reflected = 'NOT MEASURED';
    });
  };
  const openDura = async () => {
    const points = spec.duraPixels ? await Promise.all(spec.duraPixels.map(onScreen))
      : await Promise.all([90, 120].map(a => onSurface(spec.flapRadiusMm * .4, (spec.holes[0].deg + a) * deg)));
    if (points.some(p => !p)) throw Error('the dural stroke leaves the displayed surface');
    const [mid, next] = points;
    report.duraLine = points;
    const edge = spec.tentMm ? await onScreen(spec.duraGripPixel) : null;
    if (spec.tentMm && (!edge || norm3(sub3(edge, mid)) < .1)) throw Error('choose a visible point beside the nick');
    const nick = await step('dura', async row => {
      await takeHand('right');
      row.exchange = await exchangeAt('scalpel', mid);
      row.bring = await bringTo('right', mid);
      if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
      row.rollDeg = (await rollTo('right', sub3(next, mid))) / deg;
      if (!Number.isFinite(row.rollDeg) || Math.abs(row.rollDeg) > 45) throw Error('the blade could not turn into the cut');
      await key('Space', true);
      try {
        row.advance = await feed('right', spec.duraDepthMm ?? 4.5, 4000, false);
        if (spec.tentMm) return;
        if (spec.duraDrawFeed) await key('KeyW', true);
        try { row.draw = await steerAcross('right', next, spec.duraDrawFeed ? {tries: 4, tolMm: .6} : {tries: 2, tolMm: 1}); }
        finally { if (spec.duraDrawFeed) await key('KeyW', false); }
      } finally { await key('Space', false); }
      row.through = 'NOT MEASURED';
    });
    if (spec.tentMm) {
      if (!nick.error) await tent(points, edge);
      return;
    }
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
      row.advance = await feed('right', spec.scissorsDepthMm ?? 3., 1800, false);
      await holdKey('Space', 450);
      row.through = 'NOT MEASURED';
    });
    if (spec.duraGripPixel) await step('dural-flap', async row => {
      const edge = await onScreen(spec.duraGripPixel);
      await lift(row, 'membrane_forceps', edge, mul3(add3(mid, next), .5), true);
    });
  };
  if (duraOnly) { await openDura(); return report; }
  // 1. Scalpel arc through the scalp to the bone (the right hand starts with the scalpel on the intact head).
  await step('incision', async row => {
    await takeHand('right');
    const first = arc.find(x => x.p);
    if (!first) throw Error('no displayed surface along the chosen arc');
    row.bring = await bringTo('right', first.p);
    if (!row.bring.ok) throw Error('Bring to the arc start stopped: ' + row.bring.stopped);
    if (arc.length < 2 || arc.some(x => !x.p)) throw Error('the stroke leaves the displayed surface');
    const track = row.track = [];
    for (let pass = 0; pass < spec.incisionPasses; pass++) {
      const order = pass % 2 ? [...arc].reverse() : arc;
      if (pass && spec.reenter) {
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
      for (let i = 1; i < order.length; i++) {
        const dir = sub3(order[i].p, order[i - 1].p);
        // Turn before loading. Release the axial key as soon as the draw ends, including on interruption.
        const roll = await rollTo('right', dir);
        if (!Number.isFinite(roll) || Math.abs(roll) > Math.PI / 4) throw Error('the blade could not turn into the cut');
        await key('Space', true);
        try {
          if (i === 1 && (!pass || spec.reenter)) {
            const plunge = await feed('right', spec.scalpDepthMm, 3000, false);
            if (pass) row.returns.at(-1).plunge = plunge;
            else row.plunge = plunge;
          }
          if (spec.drawFeed) await key('KeyW', true);
          else if (i % 3 === 1) await holdKey('KeyW', 250);
          const r = await steerAcross('right', order[i].p, {tries: 3, tolMm: .6, chunk: 1600});
          const p = r.p ?? await pose('right');
          track.push({pass, target: order[i], rollDeg: roll / deg, errMm: r.errMm, depthMm: dot3(sub3(order[i].p, p.position), outward),
            depth: await card('Right', 'depth'), effect: await card('Right', 'last effect')});
        } finally {
          if (spec.drawFeed) await key('KeyW', false);
          await key('Space', false);
        }
      }
      await still('o-draw-' + (pass + 1));
    }
    // Endpoints say where the tool travelled. A nick or a deep tip alone is not a through cut.
    row.traversed = track.length > 0 && track.every(t => t.errMm <= 1.2);
    row.through = 'NOT MEASURED';
  });
  if (spec.stopAfter === 'incision') return report;
  await holdKey('KeyS', 2500);
  // 2. The scalp flap: forceps at the flap's free edge inside the arc, G, pull back toward the open side.
  await step('scalp-flap', async row => {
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
  const kerf = [];
  await step('kerf', async row => {
    const h0 = spec.holes[0];
    const at = await onSurface(h0.r, h0.deg * deg);
    row.exchange = await exchangeAt('craniotome', at);
    row.bring = await bringTo('right', at);
    if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
    row.enter = await feed('right', spec.craniotomeDepthMm, 8000, false);
    const p0 = await pose('right'), axis = shaft(p0.quaternion), depth = dot3(sub3(p0.position, at), axis);
    await key('Space', true);
    const end = h0.deg + 360 - spec.bridgeDeg;
    for (let a = h0.deg + spec.kerfStepDeg; a <= end; a += spec.kerfStepDeg) {
      const s = await onSurface(spec.flapRadiusMm, a * deg);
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
    const p0 = await pose('right'), axis = shaft(p0.quaternion), h0 = spec.holes[0];
    const at = await onSurface(spec.flapRadiusMm, h0.deg * deg);
    const depth = at ? dot3(sub3(p0.position, at), axis) : 0;
    await key('Space', true);
    const track = [];
    for (let a = h0.deg + 360 - spec.bridgeDeg + spec.kerfStepDeg; a <= h0.deg + 360 + spec.kerfStepDeg; a += spec.kerfStepDeg) {
      const s = await onSurface(spec.flapRadiusMm, a * deg);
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
  return report;
}

module.exports = {opening, solve3};
