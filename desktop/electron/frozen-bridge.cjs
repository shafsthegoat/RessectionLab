'use strict';
// Stand-in for the Python bridge when the app opens a frozen recorded display state (`--frozen-state DIR`).
// It speaks the bridge's JSON-line protocol on stdin/stdout and answers each request with the replies that
// were recorded for it, verbatim; transfer arrays are written back into this session's transfer directory.
// No engine, replay or physics runs here: requests that would change state, and requests that were not
// recorded, are refused with an explicit error.
const fs = require('node:fs');
const path = require('node:path');
const readline = require('node:readline');
const {readManifest, requestKey, thawValue, mutates} = require('./frozen-state.cjs');

function createFrozenBridge({bundle, transferDir, write, log = () => {}}) {
  const manifest = readManifest(bundle);
  // Keys are recomputed here (not trusted from the file), so any writer's argument JSON matches the same way.
  const replies = new Map(manifest.replies.map(reply => [requestKey(reply.op, reply.args), reply]));
  const written = new Map();
  let serial = 0;
  const restore = sha => {
    if (!/^[a-f0-9]{64}$/.test(sha)) throw new Error('Invalid frozen asset name');
    let file = written.get(sha);
    if (!file) {
      file = path.join(transferDir, `frozen-${++serial}-${sha.slice(0, 16)}.bin`);
      fs.copyFileSync(path.join(bundle, 'assets', sha), file);
      written.set(sha, file);
    }
    return file;
  };
  const misses = [];
  function answer(message) {
    const {id, op, args = {}} = message ?? {};
    if (op === 'shutdown') return 'shutdown';
    if (op === 'cancel') return null;
    write({id, event: 'started'});
    if (mutates(op, args)) {
      write({id, event: 'error', error: {code: 'FROZEN_STATE_READ_ONLY', message: `${manifest.label}: actions are disabled (action ${manifest.position})`}});
      return null;
    }
    const reply = replies.get(requestKey(op, args));
    if (!reply) {
      const what = op === 'surgicalRehearsal' ? `${op}/${args.command ?? 'inspect'}` : op;
      misses.push(requestKey(op, args));
      log(`frozen state: no recorded reply for ${what}`);
      write({id, event: 'error', error: {code: 'FROZEN_STATE_NOT_RECORDED', message: `${manifest.label}: no recorded reply for ${what}`}});
      return null;
    }
    for (const event of reply.events) if (event.event !== 'started') write({id, ...thawValue(event, restore)});
    return null;
  }
  return {manifest, answer, misses};
}

if (require.main === module) {
  const argv = process.argv.slice(2), at = name => argv[argv.indexOf(name) + 1];
  const transferDir = at('--transfer-dir'), bundle = process.env.RL_FROZEN_STATE;
  if (!transferDir || !bundle) { process.stderr.write('frozen bridge needs --transfer-dir and RL_FROZEN_STATE\n'); process.exit(2); }
  const bridge = createFrozenBridge({bundle, transferDir, write: event => process.stdout.write(JSON.stringify(event) + '\n'),
    log: line => process.stderr.write(line + '\n')});
  const lines = readline.createInterface({input: process.stdin});
  lines.on('line', line => {
    if (!line.trim()) return;
    let message;
    try { message = JSON.parse(line); } catch { process.stdout.write(JSON.stringify({id: null, event: 'error', error: {code: 'INVALID_REQUEST', message: 'Malformed request'}}) + '\n'); return; }
    if (bridge.answer(message) === 'shutdown') process.exit(0);
  });
  lines.on('close', () => process.exit(0));
}

module.exports = {createFrozenBridge};
