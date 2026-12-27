'use strict';
// --operation: debulking as an operator with the pedal held does it, from the surface inward with the cavity kept wider than the instrument. The tip is
// taken to the cut face in sight and swept from side to side with Space held, stepped across the face between passes and fed in between layers, all with
// the ordinary keys. Where the card says something touches the tool at its side, the next layer is wider and at the same depth. The driver goes by the
// drawn view and the hand card only. It lets the pedal go and draws back only where the card says the tool is stopped or will not cut, or a whole layer
// removed nothing. A sideways or across move is looked at on the picture before its key goes down and again as the tip goes, and the pedal is not pressed
// where neither side is clear. A pass's pedal time runs from the pedal key's press to its release.

const WIDER_MM = 4;   // how much wider than asked a layer may grow while the side still touches
const SIDE = /at the side|against the shaft/;
const OTHER = {ArrowLeft: 'ArrowRight', ArrowRight: 'ArrowLeft', ArrowUp: 'ArrowDown', ArrowDown: 'ArrowUp'};
const removedMm3 = text => Number(/Removed about ([\d.]+) mm/.exec(text ?? '')?.[1] ?? 0);
class Refused extends Error {}
const stopN = text => Number(/stopped on [^·]*· ([\d.]+) N/.exec(text ?? '')?.[1] ?? 0);
const minus = (a, b) => a.map((v, i) => v - b[i]), along = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0);

/**
 * A layer is `rows` passes, `stepMm` apart, `widthMm` wide. Sweeps for `ms` of pedal down (in at most twice that of clock), `p` being the session's trusted input and its card, view and drawn-tool reads: `view()` the camera's right and up, `axis(pose)`
 * the tool's shaft, `clear(point)` whether the picture shows no vessel, dura or bone there. A pass keeps within `widthMm` around where the press began.
 * Returns one row per press ({effect, seconds, passes, ended}) and the mm³ the card counted. `pressed(row)` answering false ends it.
 */
async function sweepCut(p, {ms, widthMm = 10, rows: passes = 6, stepMm = 1.5, feedMm = 1, approachMs = 8000, again = null, pressed = null}) {
  const {key, delay_, guard, card, pose, now} = p;
  const rows = [], down = new Set();
  const refusal = async () => { const text = await card('Right', 'tool change stopped'); return /^Cannot cut/.test(text ?? '') ? text : null; };
  /** A key goes down only after the card has been read for a refusal: after one, nothing more is sent under power. */
  const press = async code => {
    if (down.has(code)) return;
    const why = await refusal();
    if (why) throw new Refused(why);
    down.add(code); await key(code, true);
  };
  const lift = async code => { if (down.delete(code)) await key(code, false); };
  const effect = () => card('Right', 'last effect');
  const began = await now();
  let side = 'ArrowRight', across = 'ArrowUp', pedalMs = 0;
  const due = async (pressing = 0) => pedalMs + pressing < ms && await now() - began < 2 * ms;
  const ahead = (at, axis, way, d) => p.clear(at.map((v, i) => v + way * d * axis[i]));
  /** Holds what is down until the drawn tool has gone `mm` along `axis`, stands still for half a second, its card says it is stopped on something, or (with
   * `way`, the side it goes to) the picture no longer shows a clear millimetre ahead of it. */
  const travel = async (axis, mm, way = 0) => {
    const from = (await pose('right'))?.position;
    const start = await now();
    let best = 0, moved = start, side = false;
    for (;;) {
      // The refusal is read before anything else the card says and before the pass is called done.
      const why = await refusal();
      if (why) return {gone: best, side, stopped: why, refused: true};
      if (best >= mm) return {gone: best, side};
      guard();
      await delay_(60);
      const at = (await pose('right'))?.position, gone = at && from ? Math.abs(along(minus(at, from), axis)) : 0, t = await now();
      if (gone > best + .15) { best = gone; moved = t; }
      if (way && at && best < mm && !await ahead(at, axis, way, 1)) return {gone: best, side, stopped: 'the picture shows something hard ahead'};
      // A stop the card still shows from the move before is not this one's: it is given a quarter of a second to move off.
      const depth = await card('Right', 'depth');
      side ||= SIDE.test(depth ?? '');
      if (t - start > 250 && stopN(depth) >= .1) return {gone: best, side, stopped: depth};
      if (t - moved > 500) return {gone: best, side, stopped: 'standing still'};
    }
  };
  try {
    while (await due()) {
      guard();
      await p.advanceToTouching('right', approachMs);
      const told = await effect(), row = {effect: null, seconds: 0, passes: 0, ended: null};
      let said = null, counted = 0, stuck = 0, width = widthMm, count = passes, inLayer = 0, touched = false;
      const view = await p.view(), start = (await pose('right')).position;
      /** How far the tip may go to one side: to the edge of the sweep, and short of anything hard the picture shows on the way. */
      const room = async way => {
        const at = (await pose('right')).position, mm = width / 2 - way * along(minus(at, start), view.right);
        for (let d = 1; d <= mm; d++) if (!await ahead(at, view.right, way, d)) return d - 1;
        return mm;
      };
      const wayOf = code => code === 'ArrowRight' || code === 'ArrowUp' ? 1 : -1;
      /** The across key whose step the picture shows clear: the one due, else the other, else none. */
      const clearStep = async () => {
        const at = (await pose('right')).position;
        for (const code of [across, OTHER[across]]) {
          let open = true;
          for (let d = 1; open && d <= Math.ceil(stepMm); d++) open = await ahead(at, view.up, wayOf(code), d);
          if (open) return across = code;
        }
        return null;
      };
      // The way is looked at before the pedal. The side key goes down first: a bare Space asks the engine for one stroke instead of cutting as the tool is
      // steered. From here to the pedal's release a steering key stays down, and W goes down only beside one.
      let reach = await room(wayOf(side));
      if (reach < 1) { side = OTHER[side]; reach = await room(wayOf(side)); }
      let from = await now(), pedalled = false;
      try {
        if (reach < 1) row.ended = 'no clear way to either side';
        else { await press(side); from = await now(); await press('Space'); pedalled = true; }
        while (!row.ended && await due(await now() - from)) {
          guard();
          const pass = await travel(view.right, reach ?? await room(wayOf(side)), wayOf(side));
          reach = null;
          row.passes++;
          touched ||= pass.side;
          const text = await effect();
          if (text && text !== told) said = text;
          if (pass.refused) { row.ended = 'refused: ' + pass.stopped; break; }
          // Stopped at once both ways: this place gives no room to sweep.
          stuck = pass.stopped && pass.gone < 1 ? stuck + 1 : 0;
          if (stuck > 1) { row.ended = 'stopped both ways: ' + pass.stopped; break; }
          const turn = OTHER[side];
          if (++inLayer < count) {
            const stepKey = await clearStep();
            if (stepKey) {
              await press(stepKey); await lift(side);
              const step = await travel(view.up, stepMm, wayOf(stepKey));
              touched ||= step.side;
              if (step.refused) { row.ended = 'refused: ' + step.stopped; break; }
              if (step.stopped) across = OTHER[across];
              await press(turn); await lift(stepKey);   // the key that went down, not the one due next
            } else { await press(turn); await lift(side); }
          } else {
            // Deeper only when nothing touched at the side through the layer; otherwise a wider one here.
            if (touched) {
              row.widened = (row.widened ?? 0) + 1;
              if (width < widthMm + WIDER_MM) { width += 2; count++; }
              await press(turn); await lift(side);
            } else {
              await press('KeyW'); await lift(side);
              const feed = await travel(p.axis(await pose('right')), feedMm);
              if (feed.refused) { row.ended = 'refused: ' + feed.stopped; break; }   // read before the turn is pressed
              await press(turn); await lift('KeyW');
            }
            inLayer = 0; touched = false;
            across = OTHER[across];
            const total = removedMm3(said);
            if (total - counted < 1) row.ended = 'a layer removed nothing';
            counted = total;
          }
          side = turn;
        }
      } catch (error) {
        if (!(error instanceof Refused)) throw error;
        row.ended = 'refused: ' + error.message;
      }
      await lift('Space');
      const up = await now();
      for (const code of [...down]) await lift(code);
      const text = await effect();
      if (text && text !== told) said = text;
      const downMs = pedalled ? up - from : 0;
      pedalMs += downMs;
      Object.assign(row, {effect: said, seconds: downMs / 1000});
      rows.push(row);
      if (await pressed?.(row) === false) break;
      if (row.ended) {
        // Stroke and withdraw, where the card gave a reason: drawn back, then another place in sight.
        await p.holdKey('KeyS', 600);
        if (again && !await again()) break;
      }
    }
  } finally {
    await lift('Space').catch(() => {});
    for (const code of [...down]) await lift(code).catch(() => {});
  }
  return {rows, gain: rows.reduce((a, r) => a + removedMm3(r.effect), 0)};
}

module.exports = {sweepCut};
