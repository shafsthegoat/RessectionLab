'use strict';
// --operation: debulking as an operator with the pedal held does it. The tip is taken to the cut face in sight and swept from side to side with Space
// held, stepped across the face between passes and fed in between layers, all with the ordinary keys. The driver goes by the drawn view and the hand
// card only. It lets the pedal go and draws back only where the card says the tool is stopped or will not cut, or a whole layer removed nothing.

const PASSES = 4;   // passes in a layer, each followed by a step across
const OTHER = {ArrowLeft: 'ArrowRight', ArrowRight: 'ArrowLeft', ArrowUp: 'ArrowDown', ArrowDown: 'ArrowUp'};
const removedMm3 = text => Number(/Removed about ([\d.]+) mm/.exec(text ?? '')?.[1] ?? 0);
const stopN = text => Number(/stopped on [^·]*· ([\d.]+) N/.exec(text ?? '')?.[1] ?? 0);
const minus = (a, b) => a.map((v, i) => v - b[i]), along = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0);

/**
 * Sweeps for `ms` of pedal down (in at most twice that of clock), `p` being the session's trusted input and its card, view and drawn-tool reads: `view()` the camera's right and up, `axis(pose)`
 * the tool's shaft, `clear(point)` whether the picture shows no vessel, dura or bone there. A pass keeps within `widthMm` around where the press began.
 * Returns one row per press ({effect, seconds, passes, ended}) and the mm³ the card counted. `pressed(row)` answering false ends it.
 */
async function sweepCut(p, {ms, widthMm = 8, stepMm = 2, feedMm = 2, approachMs = 8000, again = null, pressed = null}) {
  const {key, delay_, guard, card, pose, now} = p;
  const rows = [], down = new Set();
  const press = async code => { if (!down.has(code)) { down.add(code); await key(code, true); } };
  const lift = async code => { if (down.delete(code)) await key(code, false); };
  const effect = () => card('Right', 'last effect');
  const began = await now();
  let side = 'ArrowRight', across = 'ArrowUp', pedalMs = 0;
  const due = async (pressing = 0) => pedalMs + pressing < ms && await now() - began < 2 * ms;
  /** Holds what is down until the drawn tool has gone `mm` along `axis`, stands still for half a second, or its card says it is stopped on something. */
  const travel = async (axis, mm) => {
    const from = (await pose('right'))?.position;
    const start = await now();
    let best = 0, moved = start;
    for (;;) {
      if (best >= mm) return {gone: best};
      guard();
      await delay_(60);
      const at = (await pose('right'))?.position, gone = at && from ? Math.abs(along(minus(at, from), axis)) : 0, t = await now();
      if (gone > best + .15) { best = gone; moved = t; }
      // A stop the card still shows from the move before is not this one's: it is given a quarter of a second to move off.
      const depth = await card('Right', 'depth');
      if (t - start > 250 && stopN(depth) >= .1) return {gone: best, stopped: depth};
      const refused = await card('Right', 'tool change stopped');
      if (/^Cannot cut/.test(refused ?? '')) return {gone: best, stopped: refused, refused: true};
      if (t - moved > 500) return {gone: best, stopped: 'standing still'};
    }
  };
  try {
    while (await due()) {
      guard();
      await p.advanceToTouching('right', approachMs);
      const told = await effect(), from = await now(), row = {effect: null, seconds: 0, passes: 0, ended: null};
      let said = null, counted = 0, stuck = 0;
      const view = await p.view(), start = (await pose('right')).position;
      /** How far the tip may go to one side: to the edge of the sweep, and short of anything hard the picture shows on the way. */
      const room = async way => {
        const at = (await pose('right')).position, mm = widthMm / 2 - way * along(minus(at, start), view.right);
        for (let d = 1; d <= mm; d++) if (!await p.clear(at.map((v, i) => v + way * d * view.right[i]))) return d - 1;
        return mm;
      };
      // The side key goes down first: a bare Space asks the engine for one stroke instead of cutting as the tool is steered. From here to the pedal's
      // release a steering key stays down, and W goes down only beside one.
      await press(side); await press('Space');
      while (!row.ended && await due(await now() - from)) {
        guard();
        const pass = await travel(view.right, await room(side === 'ArrowRight' ? 1 : -1));
        row.passes++;
        const text = await effect();
        if (text && text !== told) said = text;
        if (pass.refused) { row.ended = 'refused: ' + pass.stopped; break; }
        // Stopped at once both ways: this place gives no room to sweep.
        stuck = pass.stopped && pass.gone < 1 ? stuck + 1 : 0;
        if (stuck > 1) { row.ended = 'stopped both ways: ' + pass.stopped; break; }
        const turn = OTHER[side];
        if (row.passes % PASSES) {
          await press(across); await lift(side);
          const step = await travel(view.up, stepMm);
          if (step.stopped) across = OTHER[across];
          await press(turn); await lift(across);
        } else {
          await press('KeyW'); await lift(side);
          const feed = await travel(p.axis(await pose('right')), feedMm);
          await press(turn); await lift('KeyW');
          if (feed.refused) { row.ended = 'refused: ' + feed.stopped; side = turn; break; }
          across = OTHER[across];
          const total = removedMm3(said);
          if (total - counted < 1) row.ended = 'a layer removed nothing';
          counted = total;
        }
        side = turn;
      }
      await lift('Space');
      for (const code of [...down]) await lift(code);
      const text = await effect();
      if (text && text !== told) said = text;
      const downMs = await now() - from;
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
