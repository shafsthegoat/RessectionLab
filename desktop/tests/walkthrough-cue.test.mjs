import assert from 'node:assert/strict';
import {mkdtemp, rm} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {after, before, test} from 'node:test';
import {fileURLToPath} from 'node:url';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createServer} from 'vite';

let cacheDir, server, WalkthroughCue;

before(async () => {
  cacheDir = await mkdtemp(path.join(os.tmpdir(), 'walkthrough-cue-'));
  server = await createServer({root:fileURLToPath(new URL('../', import.meta.url)), cacheDir,
    logLevel:'error', optimizeDeps:{noDiscovery:true,include:[]},
    server:{middlewareMode:true, hmr:false, ws:false}, appType:'custom'});
  ({WalkthroughCue} = await server.ssrLoadModule('/src/WalkthroughCue.tsx'));
});

after(async () => {
  await server?.close();
  if (cacheDir) await rm(cacheDir, {recursive:true, force:true});
});

function render(action, blocked=false) {
  const c = {run:()=>assert.fail('Rendering a cue must not submit'), runPracticeAction:()=>assert.fail('Rendering a cue must not perform')};
  const origin = {view:{stateId:'accepted', slots:{right:{instrument:'micro_scissors'}},
    catalog:[{id:'micro_scissors', name:'Micro scissors'}]}};
  const cue = {status:'ready', position:286, count:459, label:'Recorded cue', phase:'Treatment',
    token:'archived-cue', action:{slot:'right', ...action}};
  return renderToStaticMarkup(React.createElement(WalkthroughCue, {c, cue, blocked, origin}));
}

function checkAvailability(markup, enabled) {
  for (const label of ['Preview maneuver', 'Perform maneuver']) {
    const button = markup.match(new RegExp(`<button([^>]*)>${label}</button>`));
    assert.ok(button, label);
    assert.equal(!button[1].includes('disabled'), enabled, label);
  }
}

test('a stationary resection decision is reachable at exactly zero seconds without a duration input', () => {
  const decision = {operation:'assessResection', assessment:{decision:'stop', reason:'uncertain-margin'}};
  const markup = render({...decision, duration:0});
  checkAvailability(markup, true);
  assert.doesNotMatch(markup, /Guided maneuver duration|Maneuver settings|Final tip/);
  checkAvailability(render({...decision, duration:0}, true), false);
  for (const duration of [.1, -.1, undefined]) checkAvailability(render({...decision, duration}), false);
});

test('timed stationary cues still expose a duration editor and require a positive interval', () => {
  for (const operation of ['inspect', 'configure', 'exchange', 'position']) {
    const markup = render({operation, duration:.1});
    checkAvailability(markup, true);
    assert.match(markup, /Guided maneuver duration/);
    for (const duration of [0, -.1, 30.01]) checkAvailability(render({operation, duration}), false);
  }
});
