#!/usr/bin/env node
// The operator's side of the live Sandbox loop (desktop/electron/sandbox-operator.cjs): one command in, its result and a fresh observation out.
// It reads and writes nothing but DIR. `help` prints the whole vocabulary.
import fs from 'node:fs';
import path from 'node:path';

const HELP = `node desktop/scripts/sandbox-operator-client.mjs --dir DIR COMMAND ['JSON' | @file.json] [--on N]

The world runs at 1x all the time, also while you think. Every command waits for its result and then prints compact JSON:
what it did, why it ended ("ended"), and a new observation: "app" (PNG of the window) and "field" (PNG of the operative pane,
sharper), "screen" (the printed words and the places of buttons and tools), "drawn" (where each tool is in the picture:
tip, or null and where the shaft "enters" when tissue hides the tip; "shaft" is a point further up the tool).
Points are [x, y] in window pixels = pixels of the app PNG. From a pixel (a, b) of the field PNG: x = pane[0] + a / fieldScale, y = pane[1] + b / fieldScale.

observe                 look. '{"pointer":[600,400]}' first moves the pointer there.
act '{"events":[...]}'  a timeline of inputs, up to 5 s ("maxS" up to 15). Events follow one another; "t" (ms from the start) lets them overlap:
    {"key":"W","ms":600}            hold a key that long (default 60 ms = a tap); "shift":true with it
    {"down":"space"} {"up":"space"} press / let go separately
    {"move":[x,y]}                  move the pointer (F brings the tool to the surface under it)
    {"drag":[[x,y],[x,y]],"ms":800} drag; "button":"right" pans the view, with "shift":true orbits it
    {"wheel":2,"at":[x,y]}          notches, + away from you (over the field: tool forward in Operate, zoom in Navigate; over the panel: scroll)
    {"click":"Brain retractor"}     click a tool, card or button by its label (scrolled into sight if needed), or [x,y]
    {"set":"Jaw opening · mm","value":5}   type a number (open "Tool settings" first)
    {"wait":500}
  Both hands: '{"events":[{"down":"W"},{"key":"tab"},{"key":"left","ms":900},{"up":"W"}]}': a key stays with the hand that was selected when it went down.
Bounded moves; each ends by itself and says why (reached, timed out, contact, refused, simulation behind, no progress, tool left the view):
tipTo  '{"hand":"right","x":620,"y":380,"tolPx":4,"maxS":4}'         arrow keys until the drawn tip is there (sideways only)
feed   '{"hand":"right","key":"W","until":"touch","maxS":4}'         W (in) or S (out) until the card says touch or stop ("none": only time); "maxMm" 15
stroke '{"hand":"right","path":[[630,390],[650,400]],"apply":true}'  carry the drawn tip along a line you give (up to 8 points), "apply": powered, "feed": with W, "pxPerS" 25
hold   '{"hand":"left","keys":["space"],"ms":1500}'                  hold keys, watching for refusals
cancel                  let go of all motion and power now, also while a command runs. A hold taken with G stays.
end                     finish the take.
history [N]             your last N commands and results (default 20).

Keys: left right up down (tip across the picture), W S (in, out), Q E (roll), shift + arrows (tilt), space or enter (apply), tab (other hand),
G (take or release a hold), X (extract), F (bring to the pointer), L (let go of the tool), I (inspect the cut), M (Operate / Navigate), P (pivot), [ ] (tray), alt (steer free of the marked line), escape (stop both hands).
Any command may carry "why":{"cue":"...","decision":"...","expect":"...","abort":"..."}: your own words, kept in the record.
Motion and power keys are let go at the end of a command unless "keep":["space"] names them; a kept key is let go after "keepMs" (3000, at most 10000) without a further command.
A command is decided on the last observation you were given (or --on N). If that is older than "staleS" (30) or a tool, a refusal or a lost hold changed the scene since,
nothing is sent and you get STALE with a new look; "ifStale":"run" sends it anyway.
Refused in a take: Reset, Pause, the World switch, Save, other tabs, display layers and scan panes, anything outside the window.`;

const fail = message => { console.error(message); process.exit(2); };
const argv = process.argv.slice(2), take = name => { const i = argv.indexOf(name); return i < 0 ? undefined : argv.splice(i, 2)[1]; };
const dir = take('--dir'), on = take('--on'), waitS = Number(take('--timeout') ?? 0), [cmd, body] = argv;
if (!cmd || cmd === 'help' || cmd === '--help') { console.log(HELP); process.exit(0); }
if (!dir) fail('Which operator directory? --dir DIR');
const root = path.resolve(dir), at = (...parts) => path.join(root, ...parts), read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const numbers = folder => { try { return fs.readdirSync(at(folder)).flatMap(name => /^(\d+)\.(json|claim)$/.exec(name)?.[1] ?? []).map(Number); } catch { return []; } };
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

if (cmd === 'history') {
  const text = fs.existsSync(at('operator-log.jsonl')) ? fs.readFileSync(at('operator-log.jsonl'), 'utf8') : '', rows = text.split('\n').filter(Boolean).map(line => JSON.parse(line)).slice(-(Number(body) || 20));
  const short = (value, n) => { const s = typeof value === 'string' ? value : JSON.stringify(value ?? ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; };
  console.log('#  | on | clock s | command | ended | why (cue; decision)');
  for (const row of rows) console.log(row.auto ? `   |    | ${row.app ?? ''} | (${row.auto}) | released ${row.released?.join(', ')} |` : row.seq === undefined ? `   |    |  | session over | ${row.ended} |`
    : `${row.seq} | ${row.on ?? ''} | ${row.appStarted ?? row.appReceived ?? ''}-${row.appFinished ?? ''} | ${row.cmd} ${short(row.command ?? '', 160)} | ${row.result?.status === 'done' ? '' : (row.result?.status ?? '') + ': '}${short(row.result?.ended ?? 'done', 140)} | ${short([row.why?.cue, row.why?.decision].filter(Boolean).join('; '), 160)}`);
  process.exit(0);
}

let args = {};
if (body) { try { args = JSON.parse(body.startsWith('@') ? fs.readFileSync(body.slice(1), 'utf8') : body); } catch (error) { fail(`That is not JSON: ${error.message}`); } }
if (Array.isArray(args)) args = {events: args};
const {why, ...rest} = args;
const over = () => fs.existsSync(at('ended.json')) ? `The session is over: ${read(at('ended.json')).ended}` : null;
for (const until = Date.now() + (waitS || 600) * 1000; !fs.existsSync(at('ready.json'));) { if (Date.now() > until) fail('The session did not start.'); await sleep(250); }
if (over()) fail(over());
// The newest observation this side was given is what the command was decided on.
const shown = numbers('out').sort((a, b) => b - a).find(n => read(at('out', n + '.json')).observation?.app);
let seq = Math.max(0, ...numbers('in')) + 1;
for (;; seq++) { try { fs.mkdirSync(at('in', seq + '.claim')); break; } catch (error) { if (error.code !== 'EEXIST') throw error; } }
fs.writeFileSync(at('in', seq + '.part'), JSON.stringify({cmd, args: rest, ...(why ? {why} : {}), on: on === undefined ? shown ?? null : Number(on), sent: new Date().toISOString()}));
fs.renameSync(at('in', seq + '.part'), at('in', seq + '.json'));
const answer = at('out', seq + '.json');
for (const until = Date.now() + (waitS || (rest.maxS ?? 5) + 60) * 1000; !fs.existsSync(answer);) {
  if (Date.now() > until) fail(`No result for command ${seq} yet: ${answer}`);
  if (over()) { await sleep(300); if (!fs.existsSync(answer)) fail(over()); }
  await sleep(30);
}
const result = read(answer);
console.log(JSON.stringify(result));
process.exit(result.status === 'error' ? 1 : 0);
