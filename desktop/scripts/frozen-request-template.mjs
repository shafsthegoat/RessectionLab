// Derive the renderer's request template for write_frozen_display_state from a frozen state recorded from
// live app traffic (frozen-studio `freeze`):
//   node desktop/scripts/frozen-request-template.mjs RECORDED_BUNDLE [scripts/frozen_display_requests.json]
// Values equal to the recorded case hash, state id, branch id or position become $caseHash, $stateId,
// $branchId, $position; the recorded case file becomes $casePath. loadCase is answered separately; the inspect and seek forms are kept apart.
import fs from 'node:fs';
import path from 'node:path';

const [bundle, target = path.resolve(import.meta.dirname, '../../scripts/frozen_display_requests.json')] = process.argv.slice(2);
if (!bundle) { console.error('usage: frozen-request-template.mjs RECORDED_BUNDLE [OUT]'); process.exit(2); }
const manifest = JSON.parse(fs.readFileSync(path.join(bundle, 'manifest.json'), 'utf8'));
const inspect = manifest.replies.find(r => r.op === 'surgicalRehearsal' && (r.args.command ?? 'inspect') === 'inspect');
const seek = manifest.replies.find(r => r.op === 'surgicalRehearsal' && r.args.command === 'seek');
if (!inspect) throw Error('The recording has no rehearsal inspect');
const inspected = inspect.events.at(-1).result;
const names = new Map([[manifest.caseHash, '$caseHash'], [inspected.view.stateId, '$stateId'], [inspected.branchId, '$branchId']]);
if (seek) names.set(seek.args.expectedStateId, '$stateId');
const loaded = manifest.replies.find(r => r.op === 'loadCase');
if (loaded?.args.path) names.set(loaded.args.path, '$casePath');
const template = value => Array.isArray(value) ? value.map(template)
  : value && typeof value === 'object' ? Object.fromEntries(Object.entries(value).map(([k, v]) => [k, k === 'position' ? '$position' : template(v)]))
    : names.get(value) ?? value;
const skip = r => r.op === 'loadCase' || (r.op === 'surgicalRehearsal' && ['inspect', 'seek'].includes(r.args.command ?? 'inspect'));
const out = {schema: 'resectionlab.frozen-display-requests.v1',
  source: `derived from ${path.resolve(bundle)} (${manifest.provenance})`,
  inspect: template(inspect.args), seek: seek ? template(seek.args) : {command: 'seek', caseHash: '$caseHash', expectedStateId: '$stateId', position: '$position'},
  requests: manifest.replies.filter(r => !skip(r)).map(r => ({op: r.op, args: template(r.args)}))};
fs.writeFileSync(target, JSON.stringify(out, null, 1) + '\n');
console.log(JSON.stringify({target, inspect: out.inspect, seek: out.seek, requests: out.requests.map(r => r.op + (r.args.command ? '/' + r.args.command : ''))}));
