// Check the operator's actual printed card in a closed hidden Sandbox take.
// No native traces, model labels, scene coordinates or synthetic DOM readings.
import assert from 'node:assert/strict';
import {readFileSync,statSync} from 'node:fs';
import {join} from 'node:path';
import test from 'node:test';

const dir = process.env.RESECTIONLAB_BURR_TOUCH_SPOOL;
test('a hidden, unpowered bone approach and recontact after tilt change the visible angle', {
  skip: dir ? false : 'set RESECTIONLAB_BURR_TOUCH_SPOOL to a closed hidden operator spool'
}, () => {
  assert.ok(JSON.parse(readFileSync(join(dir,'ended.json'),'utf8')).ended, 'finish the take before scoring');
  const rows = readFileSync(join(dir,'operator-log.jsonl'),'utf8').trim().split('\n').map(line=>JSON.parse(line));
  const samples = [];
  const first = new Map(), tilted = new Set();
  for (const {events=[], observationText:o, result} of rows) {
    if (!o || o.screen?.display !== 'unassisted' || result?.status === 'STALE') continue;
    const slot = o.screen.selected, hand = o.screen.hands?.[slot];
    if (events.some(e=>['enter','space'].includes(e.down))) break;
    if (hand?.tool !== 'Cranial drill' || !hand.state.includes('inactive')) {
      first.delete(slot);
      tilted.delete(slot);
      continue;
    }
    const depth = hand.lines.find(line=>line.kind==='depth')?.text ?? '';
    const shift = events.findIndex(e=>e.down==='shift');
    if (shift>=0 && events.slice(shift+1).some(e=>['up','down','left','right'].includes(e.down)) && first.has(slot))
      tilted.add(slot);
    if (!events.some(e=>e.down==='w') || !/(?:touching|stopped on) (?:estimated )?bone at the tip/.test(depth)) continue;
    assert.ok(statSync(join(dir,'obs',o.id+'-app.png')).size > 0);
    const angle = /about (\d+)° from local perpendicular/.exec(depth);
    samples.push([o.id,depth]);
    if (!angle) continue;  // A patch with too few intact hits need not give a reading.
    const degrees = Number(angle[1]);
    assert.ok(degrees<=90);
    if (tilted.has(slot) && first.get(slot)!==degrees) {
      console.log('Unpowered contacts',samples);
      return;
    }
    first.set(slot,degrees);
  }
  assert.fail('No pair of unpowered bone readings bracketing a tilt on the same hand. Contacts '+JSON.stringify(samples));
});
