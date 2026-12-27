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
  const {js, q, key, holdKey, releaseAll, mouse, now, camera, pixelOf, surfaceAt, trayExchange, takeHand, bringAt,
    card, note, phase, sleep, out, shaft, press} = h;
  const report = out.opening = {spec, steps: [], stills: []};
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms)), capital = slot => slot[0].toUpperCase() + slot.slice(1);
  /** A hand's tool as the last frame drew it, and whether its card says it holds something. Never the engine's pose, whatever the session around this driver uses. */
  const pose = slot => js(`(()=>{const p=window.__episodeHarness.lastDrawnFrame?.slots?.[${q(slot)}],said=document.querySelector('[aria-label="${capital(slot)} hand holding"]')?.textContent??'';
    return p?{instrument:p.instrument,inserted:p.inserted,position:p.position,quaternion:p.quaternion,held:!!said&&!/nothing gripped/.test(said)}:null})()`);
  /** The same, once it has stood still in the picture for 0.4 s. */
  const freshPose = async (slot, maxMs = 8000) => {
    const began = Date.now(); let p = await pose(slot), since = began;
    while (Date.now() - since < 400 && Date.now() - began < maxMs) {
      await delay(60); const next = await pose(slot);
      if (!next || !p || norm3(sub3(next.position, p.position)) > .05 || next.quaternion.some((v, i) => Math.abs(v - p.quaternion[i]) > .002)) { p = next; since = Date.now(); }
    }
    return p;
  };
  /** Take a hand out of the picture with its own button. */
  const clearHand = async slot => {
    const p = await pose(slot);
    if (!p?.inserted) return {skipped: true};
    if (p.held) return {ok: false, reason: 'it holds something'};
    await press('Withdraw ' + slot + ' hand');
    for (const until = Date.now() + 15000; Date.now() < until; await delay(60)) if (!(await pose(slot))?.inserted) return {ok: true};
    return {ok: false, reason: await card(capital(slot), 'tool change stopped') ?? 'it is still in the picture after 15 s'};
  };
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
  /** The film's own caption, in the empty part of the title bar: what kind of start this is and which step runs. It covers nothing the app draws. */
  const caption = text => js(`(()=>{let e=document.getElementById('take-caption');if(!e){e=document.createElement('div');e.id='take-caption';
    e.style.cssText='position:fixed;left:480px;top:4px;width:450px;font:600 11px/13px system-ui;color:#ffd479;z-index:99999;pointer-events:none;white-space:pre-line';document.body.append(e)}
    e.textContent=${q('')}+${JSON.stringify(text)}})()`);
  const still = async name => { if (!h.shot) return null; const row = await h.shot(name); report.stills.push(row); return row; };
  const step = async (name, fn) => {
    const t0 = await now(), row = {name, start: t0, ok: false};
    report.steps.push(row);
    if (spec.caption) await caption(spec.caption + '\nStep: ' + name);
    try {
      await phase('opening-' + name, 'o', async () => { Object.assign(row, await fn(row) ?? {}); });
      if (spec.place) row.finished = true;   // the gestures of a route's step ended as meant; what they opened is read afterwards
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
      note('opening', name, row.ok ? 'ok' : row.finished ? 'gestures finished' : 'FAILED', row.error ?? '', JSON.stringify(row.evidence ?? {}).slice(0, 300));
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
    for (let i = 0; i < 5; i++) {
      if (exact) await shown();   // the last turn may not be drawn yet
      const p = await pose(slot), t = rollAngle(p, dir, exact);
      if (Math.abs(t) <= 6 * Math.PI / 180) return t;
      const code = (t > 0) === rollCal.eTurnsPositive ? 'KeyE' : 'KeyQ';
      await holdKey(code, Math.min(exact ? 6500 : 3000, Math.abs(t) / rollCal.rate * 1000));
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
  /** The keys for a wanted displacement of the tip: the arrows held together (their eight headings) with W or S, whatever is more than a third of the largest. */
  const heading = async (hold, cam, axis, aim) => {
    const t = solve3([cam.right, cam.up, axis], aim);
    if (!t) throw Error('camera axes and shaft do not span space');
    const most = Math.max(...t.map(Math.abs)), on = v => Math.abs(v) > .3 * most;
    await hold([on(t[0]) && (t[0] < 0 ? 'ArrowLeft' : 'ArrowRight'), on(t[1]) && (t[1] < 0 ? 'ArrowDown' : 'ArrowUp'), on(t[2]) && (t[2] < 0 ? 'KeyS' : 'KeyW')].filter(Boolean));
  };
  /** The load on the hand as its card words it: newtons, 10 at the contact limit, 0 when none is named. */
  const newtons = said => /limit/.test(said) ? 10 : Number(/(?:^|[^e]) (\d+(?:\.\d+)?) N/.exec(said.replace(/tissue [\d.]+ N/, ''))?.[1] ?? 0);
  const holding = () => {
    const held = new Set();
    return async want => {
      for (const code of [...held]) if (!want.includes(code)) { held.delete(code); await key(code, false); }
      for (const code of want) if (!held.has(code)) { held.add(code); await key(code, true); }
    };
  };
  /** Lean the tool (Shift and an arrow, 30 degrees/s; the handle goes the arrow's way) until its shaft points along `dir`: a drawn surface of 1 mm steps gives Bring
   * a different normal at every place, and a craniotome only goes down a hole it stands square to. */
  const square = async (slot, dir) => {
    let off = null;
    for (let i = 0; i < 6; i++) {
      const cam = await camera(), axis = shaft((await freshPose(slot, 3000)).quaternion), turn = sub3(axis, dir);   // how far the handle must go, as a share of its length
      off = Math.acos(Math.min(1, dot3(axis, dir))) * 180 / Math.PI;
      if (off <= 1.5) break;
      const across = dot3(turn, cam.right), along = dot3(turn, cam.up), code = Math.abs(across) > Math.abs(along) ? (across > 0 ? 'ArrowRight' : 'ArrowLeft') : (along > 0 ? 'ArrowUp' : 'ArrowDown');
      await key('ShiftLeft', true);
      try { await holdKey(code, Math.max(40, Math.max(Math.abs(across), Math.abs(along)) * 180 / Math.PI / 30 * 1000)); } finally { await key('ShiftLeft', false); }
    }
    return off;
  };
  /** Steer the tip to `target`: the long way by watching the drawn tool, not the clock (the picture can be seconds behind a held key), the last millimetre
   * and a half with the short presses of `steerTo`. */
  const reach = async (slot, target, {tolMm = .6, limitMs = 15000} = {}) => {
    const hold = holding(), t0 = Date.now(), cam = await camera();
    let fine = null;
    for (let again = 0; again < 3; again++) {
      try {
        for (;;) {
          const p = await pose(slot);
          if (!p?.inserted) return {ok: false, reason: 'the tool left the field'};
          const aim = sub3(target, p.position);
          if (norm3(aim) < 1.5 || Date.now() - t0 > limitMs) break;
          await heading(hold, cam, shaft(p.quaternion), aim);
          await sleep(50);
        }
      } finally { await hold([]); }
      fine = await steerTo(slot, target, {tries: 3, tolMm, chunk: 400});
      if (fine.ok || Date.now() - t0 > limitMs) break;
    }
    return {ok: fine.ok, errMm: fine.errMm, reason: fine.reason, ms: Date.now() - t0};
  };
  /** Draw the tip along `path`, watching the drawn tool. With `ride` the path lies below the bone: the tip is let up while the card names bone or something
   * stiff at `lightN` or more. A tool that stands still for 2.5 s is eased back with S and drawn on, three times, as a hand would;
   * with `sink` (the craniotome, whose foot has met the underside of the bone) it goes on that many mm deeper instead, or higher where the card names
   * a vessel or dura, eight times. */
  const follow = async (slot, path, {ride = false, sink = 0, lightN = 4, tolMm = .5, limitMs = 30000} = {}) => {
    const hold = holding(), t0 = Date.now(), trace = [], cam = await camera(), name = slot[0].toUpperCase() + slot.slice(1);
    const axis = shaft((await pose(slot)).quaternion), flat = v => sub3(v, mul3(axis, dot3(v, axis)));
    const legs = path.slice(1).map((b, i) => { const d = sub3(b, path[i]), f = flat(d); return {from: path[i], along: unit3(f), mm: norm3(f), rise: dot3(d, axis) / norm3(f)}; });
    const total = legs.reduce((sum, l) => sum + l.mm, 0);
    let i = 0, passed = 0, best = -Infinity, since = t0, eased = 0, lower = 0, done = 0, off = null, reason = null, bone = 0;
    try {
      for (;;) {
        await sleep(40);
        const p = await pose(slot), said = await card(name, 'depth') ?? '';
        if (!p?.inserted) { reason = 'the tool left the field'; break; }
        const gone = () => dot3(sub3(p.position, legs[i].from), legs[i].along);
        while (i < legs.length - 1 && gone() >= legs[i].mm) passed += legs[i++].mm;
        done = passed + gone();
        const from = sub3(p.position, legs[i].from);
        off = norm3(sub3(flat(from), mul3(legs[i].along, gone())));
        if (!trace.length || Date.now() - t0 - trace.at(-1)[0] > 700) trace.push([Date.now() - t0, Math.round(done * 100) / 100, Math.round(off * 100) / 100, said]);
        if (done >= total - tolMm) break;
        if (Date.now() - t0 > limitMs) { reason = 'time'; break; }
        if (done > best + .3) { best = done; since = Date.now(); }
        else if (Date.now() - since > 2500) {
          if (eased === (sink ? 8 : 3)) { reason = 'stands still'; break; }
          eased++; since = Date.now();
          if (sink) lower += /vein|artery|vessel|dura/i.test(said) ? -sink : sink; else { await hold(['KeyS']); await sleep(250); await hold([]); continue; }
        }
        const at = Math.min(legs[i].mm + 1.5, gone() + 1.5), aim = sub3(add3(mul3(legs[i].along, at), mul3(axis, at * legs[i].rise + lower)), from);
        if (ride && /stiff|Skull|bone/.test(said) && newtons(said) >= lightN) { bone++; const side = flat(aim); await heading(hold, cam, axis, sub3(side, mul3(axis, norm3(side)))); }
        else await heading(hold, cam, axis, aim);
      }
    } finally { await hold([]); }
    const r2 = v => v === null ? null : Math.round(v * 100) / 100;
    return {ok: !reason, reason, lengthMm: r2(total), doneMm: r2(done), offMm: r2(off), eased, lowerMm: lower, letUp: bone, ms: Date.now() - t0, trace};
  };
  /** `place`: where the opening goes, by the head as drawn. Seen from the front (Layout > Camera > Anterior) the outline of the head is walked row by row; its
   * outermost points on either side are the ears. The midline is halfway between them, the ear line joins them over the top; the centre lies `frontMm` in front
   * of that line and `rightMm` right of the midline, on the displayed scalp of the surgeon's view. No planned outline, marker, label or engine value is read. */
  const placed = async ({rightMm, frontMm}) => {
    await press('External scalp overview'); await delay(4000); await still('o-overview');
    await press('Layout'); await delay(500);
    await js(`(()=>{const e=document.querySelector('select[aria-label="Camera preset"]');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(e,'anterior');e.dispatchEvent(new Event('change',{bubbles:true}))})()`);
    await press('Layout');
    // The view turns only after the anatomy's own surfaces are prepared, tens of seconds on a busy machine: wait until the picture shows the front.
    const asked = Date.now();
    while ((await camera()).forward[1] > -.95) { if (Date.now() - asked > 60000) throw Error('the front view did not come up in 60 s'); await delay(500); }
    report.frontAfterMs = Date.now() - asked; await delay(1500); await still('o-front');
    const [left, top, right, bottom] = await js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();return [r.left,r.top,r.right,r.bottom]})()`);
    const mid = (left + right) / 2, ends = {left: [], right: []}, ears = {};
    for (let y = top + 20; y < bottom - 10; y += 8) {
      if (!await surfaceAt(mid, y)) continue;
      for (const [side, end] of [['left', left + 1], ['right', right - 1]]) {
        let inside = mid, outside = end;
        while (Math.abs(outside - inside) > 1.5) { const x = (inside + outside) / 2; if (await surfaceAt(x, y)) inside = x; else outside = x; }
        const p = await surfaceAt(inside, y);
        if (p) ends[side].push({p, out: Math.abs(p[0])});
      }
    }
    // The outermost point of the whole outline is one ear; the other is the outermost on the other side at the same height, where the temple is not in the way.
    const most = list => list.reduce((best, e) => !best || e.out > best.out ? e : best, null), first = most([...ends.left, ...ends.right]);
    for (const side of ['left', 'right']) ears[side] = most(ends[side].filter(e => Math.abs(e.p[2] - first.p[2]) < 12))?.p;
    report.outline = ends;
    if (!ears.left || !ears.right) throw Error('the outline of the head is not in the picture');
    if (Math.abs(ears.left[1] - ears.right[1]) > 25 || Math.abs(ears.left[2] - ears.right[2]) > 40) throw Error('the outermost points are not the two ears: ' + JSON.stringify(ears));
    await press('Surgeon / Microscope'); await delay(4000);
    const middle = mul3(add3(ears.left, ears.right), .5), want = [middle[0] + rightMm, middle[1] + frontMm], cam = await camera();
    // Slide the pointer over the scalp until it stands that far right and in front of the crossing.
    let p = [want[0], want[1], cam.position[2] + cam.forward[2] * 140];
    for (let i = 0; i < 6; i++) {
      const px = pixelOf(cam, p), s = await surfaceAt(Math.round(px.x), Math.round(px.y));
      if (!s) throw Error('the chosen place is not in the surgeon view');
      p = [want[0], want[1], s[2]];
      if (Math.hypot(s[0] - want[0], s[1] - want[1]) < .3) { p = s; break; }
    }
    return {rule: {rightMm, frontMm}, ears, midlineMm: middle[0], earLineMm: middle[1], centre: p};
  };
  /** A whole opening at the place the rule gives: a five-sided scalp cut open towards `hingeDeg` (0 is the picture's right, 90 its top), an eight-sided bone
   * cut with a burr hole at each corner. Every side runs along one of the arrows' headings. A step that fails is recorded and the next one is tried on what is there. */
  const route = async () => {
    if (spec.caption) await caption(spec.caption + '\nStep: choosing the place from the front view');
    const place = report.place = await placed(spec.place).catch(async e => {
      if (!spec.place.elseCentreRasMm) throw e;   // a development session only: the place the same rule gave on the desk, said in the record
      await press('Surgeon / Microscope'); await delay(4000);
      const px = pixelOf(await camera(), spec.place.elseCentreRasMm);
      return {notRead: String(e.message ?? e), centre: await surfaceAt(Math.round(px.x), Math.round(px.y))};
    });
    note('opening', 'place', JSON.stringify(place));
    const cam = report.camera = await camera(), outward = mul3(cam.forward, -1), centre = place.centre, corner = Math.cos(Math.PI / 8);
    /** A place is chosen from what the picture shows, and the page's pick answers through an instrument: the hand is withdrawn by its own button before any look at the bone. */
    const bare = async () => { for (const slot of ['right', 'left']) { const gone = await clearHand(slot); if (gone.ok === false) throw Error('the ' + slot + ' hand was not withdrawn before looking: ' + gone.reason); } };
    const at = (r, deg) => beside([r * Math.cos(deg * Math.PI / 180), r * Math.sin(deg * Math.PI / 180)]);
    /** The drawn surface `right` and `up` mm from the centre across the picture. */
    const beside = async ([right, up]) => {
      await bare();
      const px = pixelOf(await camera(), add3(centre, add3(mul3(cam.right, right), mul3(cam.up, up))));
      const p = await surfaceAt(Math.round(px.x), Math.round(px.y));
      if (!p) throw Error('the outline leaves the displayed surface');
      return p;
    };
    const wanted = name => !spec.only || spec.only.includes(name), last = name => spec.stopAfter === name;
    const scalp = [], bone = [];
    for (let k = 0; k < 6; k++) scalp.push(await at(spec.scalpInradiusMm / corner, spec.hingeDeg + 67.5 + 45 * k));
    // The burr holes: the places the rule names (`boneHolesMm`, right and up of the centre), or the eight corners.
    const holes = spec.boneHolesMm ?? Array.from({length: 8}, (_, k) => [Math.cos, Math.sin].map(f => spec.boneInradiusMm / corner * f((spec.hingeDeg + 22.5 + 45 * k) * Math.PI / 180)));
    for (const hole of holes) bone.push(await beside(hole));
    const middleOf = [0, 1].map(i => holes.reduce((sum, hole) => sum + hole[i], 0) / holes.length);   // where the flap is held: the middle of the holes
    Object.assign(report, {scalp, bone});
    await still('o-placed');
    if (wanted('incision')) await step('incision', async row => {
      await takeHand('right');
      row.bring = await bringTo('right', scalp[0]);
      if (!row.bring.ok) throw Error('Bring to the start of the cut stopped: ' + row.bring.stopped);
      const track = row.track = [];
      // Every side is drawn to and fro: once into the scalp, then down to the bone and along it. The points are read on the intact skin.
      const sides = [];
      for (let i = 0; i < scalp.length - 1; i++) {
        const [from, to] = [scalp[i], scalp[i + 1]], along = unit3(sub3(to, from)), ends = [sub3(from, mul3(along, 1)), add3(to, mul3(along, 1))], n = Math.ceil(norm3(sub3(to, from)) / 5), points = [];
        for (let j = 0; j <= n; j++) {
          const px = pixelOf(await camera(), add3(mul3(ends[0], 1 - j / n), mul3(ends[1], j / n))), p = await surfaceAt(Math.round(px.x), Math.round(px.y));
          if (!p) throw Error('a side of the cut leaves the displayed skin');
          points.push(p);
        }
        sides.push(points);
      }
      report.cut = sides;
      for (const [k, points] of sides.entries()) {
        for (const [pass, depth] of spec.scalpDepthsMm.entries()) {
          const line = pass % 2 ? [...points].reverse() : points, ride = depth === 'bone', side = {pass, side: k, start: await now()};
          track.push(side);
          const down = shaft((await pose('right')).quaternion);
          if (track.length > 1) {   // lift clear, then over the start of this draw
            side.lift = await reach('right', sub3((await pose('right')).position, mul3(down, 9)), {tolMm: 1});
            side.over = await reach('right', sub3(line[0], mul3(down, 3)));
          }
          if (!pass) side.rollDeg = await rollTo('right', sub3(line.at(-1), line[0])) * 180 / Math.PI;
          await key('Space', true);
          try {
            const past = async () => dot3(sub3((await pose('right')).position, line[0]), down), t0 = Date.now(), deep = ride ? 9 : depth;
            await key('KeyW', true);
            while (Date.now() - t0 < 4000 && await past() < deep - .3 && !(ride && /stopped on (something stiff|Skull)/.test(await card('Right', 'depth') ?? ''))) await sleep(40);
            await key('KeyW', false);
            side.downMm = await past();
            side.draw = await follow('right', line.map(p => add3(p, mul3(down, deep))), {ride, limitMs: 40000});
          } finally { await key('KeyW', false); await key('Space', false); }
          Object.assign(side, {depth: await card('Right', 'depth'), effect: await card('Right', 'last effect'), end: await now()});
          note('opening', 'incision side', k, 'pass', pass, JSON.stringify({over: side.over?.errMm, down: side.downMm, done: side.draw.doneMm, of: side.draw.lengthMm, off: side.draw.offMm, letUp: side.draw.letUp, why: side.draw.reason, ms: side.draw.ms, effect: side.effect}));
        }
        if (k === 0) await still('o-incision-first-side');
      }
      await holdKey('KeyS', 2500);
      row.traversed = track.every(t => t.draw.ok);
      row.through = 'NOT MEASURED';
    });
    if (last('incision')) return report;
    // The free edge lies opposite the hinge: grip just inside the cut, there and to either side of it, and draw towards the hinge and out of the head.
    const toHinge = add3(mul3(cam.right, Math.cos(spec.hingeDeg * Math.PI / 180)), mul3(cam.up, Math.sin(spec.hingeDeg * Math.PI / 180)));
    if (wanted('scalp-flap')) for (const [n, turn] of (spec.gripTurns ?? [180, 150, 210]).entries()) {
      const flap = await step('scalp-flap-' + (n + 1), async row => {
        const edge = row.edge = await at(spec.scalpInradiusMm - 2.5, spec.hingeDeg + turn);
        await lift(row, 'tumor_forceps', edge, sub3(edge, toHinge), true);
        row.drawnRise = dot3(sub3(await at(spec.scalpInradiusMm - 6, spec.hingeDeg + turn), edge), outward);
      });
      if (flap.held) break;
      await holdKey('KeyS', 2500);
    }
    if (last('scalp-flap')) return report;
    const through = report.through = [], middle = mul3(bone.reduce(add3), 1 / bone.length);
    // Every bone tool is held square to the plane through the holes' places as drawn, so the holes and the kerf are parallel and the flap comes straight out.
    const plane = unit3(bone.map((p, i) => cross3(sub3(p, middle), sub3(bone[(i + 1) % bone.length], middle))).reduce(add3)), down = report.down = dot3(plane, cam.forward) > 0 ? plane : mul3(plane, -1);
    const onLine = async p => { await bare(); const px = pixelOf(await camera(), p); return surfaceAt(Math.round(px.x), Math.round(px.y)); };
    /** How far a deep place lies under the drawn surface, along the tool and not along the view. */
    const under = async (deep, high = 8) => { for (let i = 0; i < 3; i++) high = dot3(sub3(deep, await onLine(sub3(deep, mul3(down, high)))), down); return high; };
    /** The tool from the tray, unless the hand has it already. */
    const take = async (instrument, point) => { const row = (await pose('right'))?.instrument === instrument ? null : await exchangeAt(instrument, point); await bare(); return row; };   // a tray change can bring the new tool in by itself, to no place this driver pointed at
    // ---- the bone, by whatever exposed it ----
    if (wanted('burr')) for (const k of spec.holesOnly ?? bone.keys()) await step('burr-' + (k + 1), async row => {
      const target = row.target = await beside(holes[k]);
      row.exchange = await take('cranial_drill', target);
      row.bring = await bringTo('right', target);
      if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
      row.offSquareDeg = await square('right', down);
      row.over = await reach('right', sub3(target, mul3(down, 4)), {tolMm: .3});
      row.drill = await drill(spec.drillLimitMm, spec.drillLimitMs);
      row.effect = await card('Right', 'last effect'); row.depth = await card('Right', 'depth');
      await bare();
      if (row.drill.why === 'ran through') through[k] = row.drill.tip;
      else throw Error('the drill did not run through: ' + row.drill.why + ' after ' + row.drill.travelMm.toFixed(1) + ' mm · ' + row.depth);
    });
    // Two shallow seats either side of the middle, while the bone still stands: the holder's cups take the ridge between them.
    const seatDir = unit3(add3(cam.right, cam.up));
    if (wanted('seats')) await step('seats', async row => {
      row.seats = [];
      for (const side of [-1, 1]) {
        const p = await beside(middleOf.map(v => v + side * 3 / Math.SQRT2));
        row.exchange ??= await take('cranial_drill', p);
        const bring = await bringTo('right', p);
        if (!bring.ok) throw Error('Bring stopped: ' + bring.stopped);
        await square('right', down); await reach('right', sub3(p, mul3(down, 4)), {tolMm: .3});
        row.seats.push({p, feed: await drill(12, 30000, {untilMm: 4 + (spec.seatDepthMm ?? 2)}), effect: await card('Right', 'last effect')});
        await bare();
      }
    });
    if (last('burr')) return report;
    const left = report.left = {};   // what the craniotome left standing on a side: the two places it reached
    if (wanted('kerf')) for (const k of spec.kerfsOnly ?? bone.keys()) {
      await step('kerf-' + (k + 1), async row => {
        const ends = [through[k], through[(k + 1) % bone.length]];
        if (!ends[0] || !ends[1]) throw Error('a burr hole is missing at one end');
        // The skull bulges between two holes. How much is read on the drawn bone before the cut: its height over the straight line, beside the middle, against the holes' own depths.
        const heights = []; for (const t of [.35, .5, .65]) heights.push(await under(add3(ends[0], mul3(sub3(ends[1], ends[0]), t))));
        const depths = [k, (k + 1) % bone.length].map(i => dot3(sub3(through[i], bone[i]), down));
        row.bulgeMm = Math.max(0, heights.sort((x, y) => x - y)[1] - (depths[0] + depths[1]) / 2);
        row.cuts = [];
        for (const [from, far] of [ends, [...ends].reverse()]) {
          const first = row.cuts[0]?.draw, to = first ? add3(from, mul3(sub3(far, from), Math.min(1, (first.lengthMm - first.doneMm + 1) / first.lengthMm))) : far;   // the second cut runs 1 mm past the place the first one reached
          const dir = unit3(sub3(to, from)), beside = await onLine(add3(from, mul3(dir, 6)));   // standing bone just past the hole
          await take('craniotome', beside);
          const bring = await bringTo('right', beside);
          if (!bring.ok) throw Error('Bring stopped: ' + bring.stopped);
          const cut = {offSquareDeg: await square('right', down), rollDeg: await rollTo('right', sub3(from, to), true) * 180 / Math.PI};   // the guard post trails the cut
          row.cuts.push(cut);
          const deep = p => add3(p, mul3(down, -(spec.kerfLiftMm ?? .3))), hole = add3(deep(from), mul3(dir, .6));
          // Into the hole, up to three times at slightly different places. A tool that stands on the edge is lifted out again before anything else is tried.
          for (const shift of [0, -.6, .5]) {
            const down12 = add3(hole, mul3(dir, shift));
            cut.over = await reach('right', add3(down12, mul3(down, -12)), {tolMm: .25});
            cut.enter = await reach('right', down12, {tolMm: .3});
            if (cut.enter.ok) break;
            (cut.missed ??= []).push({shift, errMm: cut.enter.errMm, card: await card('Right', 'depth')});
            await reach('right', add3(down12, mul3(down, -14)), {tolMm: 1});
          }
          if (!cut.enter.ok) throw Error('the craniotome did not enter the hole, ' + (cut.enter.errMm?.toFixed(1) ?? '?') + ' mm short: ' + cut.missed.at(-1).card);
          cut.draw = await router(deep(from), deep(to), {limitMs: spec.kerfLimitMs ?? 50000, bulge: at => { const t = Math.min(1, at * norm3(sub3(to, from)) / norm3(sub3(far, from))); return 4 * t * (1 - t) * row.bulgeMm; }});
          cut.effect = await card('Right', 'last effect'); cut.depth = await card('Right', 'depth');
          note('opening', 'kerf', k + 1, JSON.stringify({done: cut.draw.doneMm, of: cut.draw.lengthMm, why: cut.draw.reason, card: cut.depth, effect: cut.effect}));
          if (!cut.draw.ok) {   // out the way it came, along the cut: its foot is under standing bone
            for (let i = 0; i < 8; i++) {
              const off = sub3(hole, (await pose('right')).position), far = norm3(off);
              if (far < .6) break;
              await stroke('right', mul3(off, Math.min(1, 5 / far)));
            }
            cut.backMm = norm3(sub3(hole, (await pose('right')).position));
          }
          await bare();
          if (cut.draw.ok) break;
        }
        if (row.cuts.length === 2 && !row.cuts[1].draw.ok) {
          left[k] = row.cuts.map(c => c.draw.tip);
          throw Error('bone still stands over ' + norm3(sub3(left[k][0], left[k][1])).toFixed(1) + ' mm between the two cuts: ' + row.cuts.map(c => c.depth).join(' / '));
        }
      });
    }
    // Where the craniotome's foot finds no room (a vessel against the bone), the burr goes over what it left, hole beside hole.
    if (wanted('bridge')) for (const k of Object.keys(left)) {
      await step('bridge-' + (Number(k) + 1), async row => {
        const [a, b] = left[k], n = Math.max(1, Math.ceil(norm3(sub3(b, a)) / 2.6)); row.holes = [];
        for (let j = 0; j <= n; j++) {
          const deep = add3(a, mul3(sub3(b, a), j / n)), p = sub3(deep, mul3(down, await under(deep)));   // the place on the bone straight above it
          await take('cranial_drill', p);
          const bring = await bringTo('right', p);
          if (!bring.ok) { row.holes.push({stopped: bring.stopped}); continue; }
          await square('right', down); await reach('right', sub3(p, mul3(down, 4)), {tolMm: .3});
          const hole = await drill(spec.drillLimitMm, spec.drillLimitMs);
          row.holes.push({...hole, effect: await card('Right', 'last effect')});
          await bare();
        }
      });
    }
    if (last('kerf')) return report;
    if (wanted('pickup')) await step('pickup', async row => {
      const mid = await beside(middleOf);
      row.exchange = await take('bone_flap_holder', mid);
      // Tool settings, Jaw opening: wide enough to straddle the ridge between the two seats.
      row.jaws = await js(`(()=>{const e=document.querySelector('.sandbox-tool-settings input[aria-label^="Jaw opening"]');if(!e)return null;e.closest('details').open=true;e.focus();
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'${spec.cupOpeningMm ?? 6}');e.dispatchEvent(new Event('input',{bubbles:true}));e.blur();return e.value})()`);
      if (row.jaws === null) throw Error('the holder has no jaw setting');
      row.bring = await bringTo('right', mid);
      if (!row.bring.ok) throw Error('Bring stopped: ' + row.bring.stopped);
      row.offSquareDeg = await square('right', down);
      row.rollDeg = await rollTo('right', seatDir) * 180 / Math.PI;   // one cup over each seat
      row.over = await reach('right', sub3(mid, mul3(down, 4)), {tolMm: .25});
      const p0 = await freshPose('right', 3000), axis = shaft(p0.quaternion);
      row.tries = [];
      for (const depth of spec.cupDepthsMm ?? [4.8, 5.2, 5.6, 6]) {   // from the approach, 4 mm clear: lower into the seats, close, and a little deeper if the cups miss
        const at = await reach('right', add3(p0.position, mul3(axis, depth)), {tolMm: .25, limitMs: 6000});
        await holdKey('KeyG', 80); await delay(2500);
        const p = await pose('right');
        row.tries.push({depth, errMm: at.errMm, held: p?.held, card: await card('Right', 'last effect'), stands: await card('Right', 'depth')});
        note('opening', 'cups', JSON.stringify(row.tries.at(-1)));
        if (p?.held) break;
      }
      row.afterGrasp = await pose('right');
      if (!row.afterGrasp?.held) throw Error('the hand card reports no grip');
      row.before = await native();
      const up = mul3(axis, -1), grip = row.afterGrasp.position, aside = mul3(cam.right, Math.cos(spec.hingeDeg * Math.PI / 180) < 0 ? 1 : -1);
      row.lift = await reach('right', add3(grip, mul3(up, 30)), {tolMm: 1.5, limitMs: 20000}); await delay(800);
      row.lifted = await pose('right'); row.after = await native();
      await still('o-pickup-lifted');
      // Over to the side the flap was not to hinge on, and down until the hand feels the head.
      row.carry = await reach('right', add3(add3(grip, mul3(up, 30)), mul3(aside, 45)), {tolMm: 2, limitMs: 25000});
      await still('o-pickup-carried');
      const t0 = Date.now(); await key('KeyW', true);
      try { while (Date.now() - t0 < 12000 && !/Touching/.test(await card('Right', 'depth') ?? '')) await sleep(60); } finally { await key('KeyW', false); }
      row.down = {ms: Date.now() - t0, card: await card('Right', 'depth'), held: (await pose('right'))?.held};
      await holdKey('KeyG', 80); await delay(2500);
      row.letGo = {held: (await pose('right'))?.held, native: await native()};
      row.away = await reach('right', add3((await pose('right')).position, mul3(up, 20)), {tolMm: 1.5});
      await delay(2000); row.rest = await native();
    });
    if (last('pickup')) return report;
    if (wanted('dura')) {
      const line = [], [r, turns] = [spec.duraHalfMm, [180, 135, 45]];   // from the free edge's middle to its corner and along the side to the hinge
      const corners = [await at(r, spec.hingeDeg + turns[0]), await at(r / Math.SQRT1_2, spec.hingeDeg + turns[1]), await at(r / Math.SQRT1_2, spec.hingeDeg + turns[2])];
      for (let i = 1; i < corners.length; i++) {
        const n = Math.ceil(norm3(sub3(corners[i], corners[i - 1])) / 1.2);
        for (let j = i > 1 ? 1 : 0; j <= n; j++) line.push(add3(corners[i - 1], mul3(sub3(corners[i], corners[i - 1]), j / n)));
      }
      spec.steerGrip = true;   // after a tray change the forceps are already in the opening
      await openDura(line, await at(r - 1.8, spec.hingeDeg + 180));
    }
    return report;
  };
  /** Until the picture has drawn the hands 0.2 s after this moment. The hands stop when the keys go up, but the picture stands still, up to six seconds, while a cut
   * surface is made. Only the clock the picture was drawn at is read here. */
  const shown = async (maxMs = 10000, meanwhile = null) => {
    const clock = () => js(`({now:globalThis.__resectionlabEpisode?.poses.newest?.quantum??0,drawn:window.__episodeHarness.lastDrawnFrame?.poseRevision??-1})`), until = Date.now() + maxMs;
    await sleep(60);
    const due = (await clock()).now + 8;
    while ((await clock()).drawn < due && Date.now() < until) { await sleep(40); await meanwhile?.(); }
  };
  /** One stroke: the keys that carry the tool by `by` mm, held together and let go one by one (5 mm/s in all), then a wait until the picture shows it. Returns how far it went:
   * where the tool is loaded it falls behind the keys, and it stops where it is when they go up. */
  const stroke = async (slot, by, {power = false, eatMs = 0, yieldMs = Infinity} = {}) => {
    const name = slot[0].toUpperCase() + slot.slice(1), refusal = async () => power ? card(name, 'tool change stopped') : null;
    let refused = await refusal();   // the card's line that something was refused stays until it is answered: nothing is powered under it
    if (refused) return {p: await pose(slot), refused, effect: null, keys: '', movedMm: 0, ms: 0};
    const from = await pose(slot), cam = await camera(), t0 = Date.now(), c = solve3([cam.right, cam.up, shaft(from.quaternion)], by);
    if (!c) throw Error('camera axes and shaft do not span space');
    const codes = [['ArrowLeft', 'ArrowRight'], ['ArrowDown', 'ArrowUp'], ['KeyS', 'KeyW']], keys = c.map((v, i) => ({code: codes[i][v < 0 ? 0 : 1], left: Math.abs(v)})).filter(k => k.left > .15).sort((x, y) => x.left - y.left);
    if (power) await key('Space', true);
    // Keys let go one after the other bend the way there, so a long stroke is made of equal parts of at most 4 mm. The key with the furthest to go stays down throughout.
    const parts = Math.max(1, Math.ceil(norm3(by) / 4));
    let stood = null;
    /** Hold what is down for `ms`, reading the card: false once it tells of a refusal, or has said for `yieldMs` that the tool is stopped at the contact limit. */
    const going = async ms => {
      for (const until = Date.now() + ms; Date.now() < until;) {
        await sleep(Math.min(100, Math.max(1, until - Date.now())));
        if (!power) continue;
        if (refused = await refusal()) return false;
        const said = await card(name, 'depth') ?? '';
        if (!/stopped on/.test(said) || newtons(said) < 9.5) stood = null;
        else if (Date.now() - (stood ??= Date.now()) > yieldMs) return false;
      }
      return true;
    };
    try {
      moving: for (let part = 0; part < parts; part++) {
        for (const k of part ? keys.slice(0, -1) : keys) await key(k.code, true);
        let gone = 0;
        for (const [i, k] of keys.entries()) {
          if (!await going((k.left - gone) / parts * Math.sqrt(keys.length - i) / 5 * 1000)) break moving;
          gone = k.left;
          if (i < keys.length - 1 || part === parts - 1) await key(k.code, false);
        }
      }
      if (eatMs && !refused) await sleep(eatMs);
    } finally { for (const k of keys) await key(k.code, false); if (power) await key('Space', false); }
    let effect = null;   // the card's line on what was removed is taken away again after a few seconds, sometimes before the picture has caught up
    const read = async () => { const said = await card(slot[0].toUpperCase() + slot.slice(1), 'last effect'); if (/^(Removed|Nothing)/.test(said ?? '')) effect = said; };
    await read(); await shown(10000, read); await read();
    refused ??= await refusal();
    const p = await pose(slot);
    return {p, refused, effect, keys: keys.map(k => k.code).join('+'), movedMm: p?.inserted ? norm3(sub3(p.position, from.position)) : null, ms: Date.now() - t0};
  };
  /** What a card's "Removed about N mm3: 57 skull cortical bone, 0.8 dura (assumed)." names, by name. */
  const removedOn = said => Object.fromEntries([...(said ?? '').replace(/^[^:]*:/, '').matchAll(/(\d+(?:\.\d+)?) ([a-z][^,.]*)/gi)].map(m => [m[2].trim(), Number(m[1])]));
  /** The burr: down until the card says it touches, then one stroke of 4 mm (the loaded burr goes about half as far, well inside the skull), strokes of 1 mm after, and 0.5 mm once the card names anything but bone, each judged by what the card says it removed. Through when a stroke takes under 1 mm3 of bone and
   * the card names no bone at the tip. With `untilMm` it stops that far along instead (a seat). */
  const drill = async (limitMm, limitMs, {untilMm = null} = {}) => {
    const p0 = await freshPose('right', 3000), axis = shaft(p0.quaternion), t0 = Date.now(), strokes = [];
    let why = null, bitten = 0, mm = 0, beyond = false;
    await key('KeyW', true);
    try { while (!/Touching/.test(await card('Right', 'depth') ?? '') && Date.now() - t0 < 4000) await sleep(30); } finally { await key('KeyW', false); }
    mm = dot3(sub3((await pose('right')).position, p0.position), axis);
    let before = await card('Right', 'last effect');
    while (!why) {
      const s = await stroke('right', mul3(axis, untilMm !== null ? Math.max(.7, untilMm - mm) : beyond ? .5 : strokes.length ? 1 : 4), {power: true, eatMs: 400});
      if (s.refused) { why = 'refused: ' + s.refused; break; }
      let effect = s.effect ?? before;
      for (const until = Date.now() + 1500; untilMm === null && effect === before && Date.now() < until;) { await sleep(60); effect = await card('Right', 'last effect') ?? before; }
      const took = effect === before ? {} : removedOn(effect), bone = Object.entries(took).reduce((sum, [name, v]) => sum + (/bone|diploe/i.test(name) ? v : 0), 0), depth = await card('Right', 'depth') ?? '';
      mm = dot3(sub3(s.p.position, p0.position), axis); bitten += bone; beyond ||= Object.keys(took).some(name => !/bone|diploe/i.test(name));
      strokes.push({t: Date.now() - t0, mm: Math.round(mm * 100) / 100, effect: effect === before ? null : effect, depth});
      before = effect;
      if (untilMm !== null) { if (mm >= untilMm) why = 'deep enough'; }
      else if (bitten > 5 && bone < 1 && !/stopped on (Skull|something)/.test(depth)) why = 'ran through';
      if (!why && mm > limitMm) why = 'depth limit'; else if (!why && Date.now() - t0 > limitMs) why = 'time';
    }
    return {why, tip: (await freshPose('right', 2000)).position, travelMm: mm, ms: Date.now() - t0, strokes};
  };
  /** The craniotome from `from` towards `to` in strokes that ask for half as much again as is left (the loaded tool goes about half as far as the keys ask), its foot under the bone. Where it stands still it is drawn back 0.8 mm, taken 0.6 mm deeper (higher
   * when the card names a vessel or dura) and set going again, four times. */
  const router = async (from, to, {limitMs = 50000, bulge = () => 0} = {}) => {
    const axis = shaft((await pose('right')).quaternion), t0 = Date.now(), d = sub3(to, from), flat = sub3(d, mul3(axis, dot3(d, axis))), mm = norm3(flat), along = unit3(flat), rise = dot3(d, axis) / mm, strokes = [];
    let lower = 0, stalls = 0, reason = null, p = await freshPose('right', 3000);
    const gone = () => dot3(sub3(p.position, from), along), depthAt = at => at * rise + lower - bulge(at / mm);
    // Along by `by` mm, and to the depth wanted where the loaded tool will really be then: about six tenths of the way.
    const pull = by => { const had = gone(), side = sub3(add3(from, mul3(along, had)), p.position), off = sub3(side, mul3(axis, dot3(side, axis))), there = Math.min(mm, had + .6 * by), now = dot3(sub3(p.position, from), axis);
      return add3(off, add3(mul3(along, by), mul3(axis, (depthAt(there) - now) / .6))); };
    for (;;) {
      const had = gone();
      if (mm - had < 1.2) break;   // the cutter's edge is then inside the hole at the end
      if (Date.now() - t0 > limitMs) { reason = 'time'; break; }
      const s = await stroke('right', pull(Math.max(3, 1.5 * (mm - had))), {power: true, eatMs: 150, yieldMs: 2500}), said = await card('Right', 'depth') ?? '';
      if (!s.p?.inserted) { reason = 'the tool left the field'; break; }
      p = s.p;
      if (s.refused) { reason = 'refused: ' + s.refused; break; }
      strokes.push([Date.now() - t0, Math.round(had * 100) / 100, Math.round((gone() - had) * 100) / 100, s.keys, said]);
      if (gone() - had > .3) { stalls = 0; continue; }
      if (++stalls > 4) { reason = 'stands still'; break; }
      lower += /vein|artery|vessel|dura/i.test(said) ? -.6 : .6;
      const back = await stroke('right', add3(mul3(along, -.8), mul3(axis, depthAt(gone() - .8) - dot3(sub3(p.position, from), axis))), {power: true, eatMs: 100});   // back and to the new depth in one draw
      p = back.p;
      if (back.refused) { reason = 'refused: ' + back.refused; break; }
    }
    return {ok: !reason, reason, lengthMm: Math.round(mm * 100) / 100, doneMm: Math.round(gone() * 100) / 100, lowerMm: lower, tip: p.position, ms: Date.now() - t0, strokes};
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
  if (!spec.place && spec.tentMm !== undefined && (!(spec.tentMm > 0) || !Number.isFinite(spec.tentMm) ||
      !spec.duraGripPixel || !(spec.duraPixels?.length >= 2))) throw Error('choose a positive lift, a grip and at least two displayed points');
  if (!spec.tentMm && (duraOnly || spec.duraPixels) && spec.duraPixels?.length !== 2) throw Error('choose two displayed points for the dural draw');
  if (!duraOnly && spec.incisionPixels && spec.incisionPixels.length < 2) throw Error('choose at least two displayed points for the scalp draw');
  if (duraOnly) report.start = 'development window, scalp and bone already open';
  else if (spec.place) { /* the places are chosen in `route` */ }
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
  const openDura = async (line, lip) => {
    const points = line ?? (spec.duraPixels ? await Promise.all(spec.duraPixels.map(onScreen))
      : await Promise.all([90, 120].map(a => onSurface(spec.flapRadiusMm * .4, (spec.holes[0].deg + a) * deg))));
    if (points.some(p => !p)) throw Error('the dural stroke leaves the displayed surface');
    const [mid, next] = points;
    report.duraLine = points;
    const edge = lip ?? (spec.tentMm ? await onScreen(spec.duraGripPixel) : null);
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
  if (spec.place) return route();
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
