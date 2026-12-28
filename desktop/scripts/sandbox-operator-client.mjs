#!/usr/bin/env node
// The operator's side of the live Sandbox loop (desktop/electron/sandbox-operator.cjs): one command in, its result and a fresh observation out.
// It reads and writes nothing but DIR. `help` prints the whole vocabulary.
import fs from 'node:fs';
import path from 'node:path';
import {randomBytes} from 'node:crypto';

const HELP = `node desktop/scripts/sandbox-operator-client.mjs --dir DIR COMMAND ['JSON' | @file.json] [--on ID]

The world runs at 1x all the time, also while you think. Every command waits for its result and then prints compact JSON: "status", why it ended ("ended"),
and a new observation: its "id", "app" (PNG of the window) and "field" (PNG of the operative pane, sharper), "screen" (the words in sight and the places of
buttons and tools; "…" stands for words that are cut off or covered) and "drawn" (the pixel of each tool's tip; null when the tip is not in sight).
"samePicture": the field picture is pixel for pixel the one you were given before. "pictureAgeMs": how long the window had drawn nothing newer when it was taken. The world has gone on
meanwhile: if that is seconds, what you did last may not be on the picture yet, and the next one can look different at once.
The tip of a tool with jaws is the point midway between their ends. A grasping tool shows it with one jaw in sight: if the other is buried, that point can lie under tissue.
Points are [x, y] in window pixels = pixels of the app PNG. From a pixel (a, b) of the field PNG: x = pane[0] + a / fieldScale, y = pane[1] + b / fieldScale.

Look at the picture, then decide. A command that acts names the observation you decided on: --on ID. It is sent only if that is the newest one, not older than "staleS"
(30, at most 120), and the field and both hands still look like it; otherwise nothing is sent and you get STALE with a new picture.
status: done (exit 0) · stopped: it ended early, all of it that was held is let go and the rest was not sent (exit 3) · REFUSED: nothing was sent (exit 3) · STALE (exit 4) · cancelled (exit 5) · error (exit 1).
Any command ends at the first refusal, hold lost, tool that is not the one you had, injury, or tissue changed with no power on.
A scalpel, scissors, a dissector, an elevator or a grasping forceps works without power: what it does to tissue in the hand you are moving ends nothing. In the other hand, or in one at rest, it does.
"Simulation behind · 0.3 s" on a hand card is a warning and ends nothing: the engine does what you send, that much late, and the picture is as late. Stop if you want to see first.
"Simulation behind. Motion not started." is a refusal (more than a second behind) and ends the command: the result says how far it got. Withdraw, and drawing back from what the tool
leans on, still go through. Observe until the warning is gone, then go on from where the tool is.

observe                 look. '{"pointer":[600,400]}' first moves the pointer there.
act '{"events":[...]}'  a timeline of inputs, up to 5 s ("maxS" up to 15). Events follow one another; "t" (ms from the start) lets them overlap:
    {"key":"W","ms":600}            hold a key that long (default 60 ms = a tap); "shift":true with it
    {"down":"space"} {"up":"space"} press / let go separately
    {"move":[x,y]}                  move the pointer (F brings the tool to the surface under it)
    {"drag":[[x,y],[x,y]],"ms":800} drag; "button":"right" pans the view, with "shift":true orbits it
    {"wheel":2,"at":[x,y]}          notches, + away from you (over the field: tool forward in Operate, zoom in Navigate; over the panel: scroll)
    {"click":"Brain retractor"}     click a tool, card or button by its printed words, or [x,y]. One that is out of sight is looked for with the wheel over the panel.
                                    On a hand card say which: "Withdraw right hand", "Let go left hand", "Bring right hand".
    Scan panes ("screen.scan"): {"click":[x,y]} in one puts the crosshair there; {"wheel":1,"at":[x,y]} over one, or {"click":"Next Axial slice"} ("Previous ...", Coronal, Sagittal), steps it.
                                    No tool moves and a held key stays held. The navigation pointer takes the panes to the position it reports, while it touches or on Space.
                                    {"click":"Measure Axial"} (Coronal, Sagittal) magnifies that pane around the crosshair. Look, then click two points in it: "measured" gives the distance in that plane.
                                    A slice step or a pointer reading removes the line. The same button gives the pane back.
    {"set":"Jaw opening · mm","value":5}   type a number (open "Tool settings" first)
    {"wait":500}
  Both hands: '{"events":[{"down":"W"},{"key":"tab"},{"key":"left","ms":900},{"up":"W"}]}': a key stays with the hand that was selected when it went down.
  A tool from the tray, [ or ], F or Bring, Withdraw, L or Let go is the last input of a command: it waits until the change is over, and you look before you go on.
  act does not end on touching or stopping: watch it with short commands.
Bounded moves; each ends by itself and says why. Those that end short of what you asked are "stopped":
tipTo  '{"hand":"right","x":620,"y":380,"tolPx":4,"maxS":4}'         arrow keys until the tip is there (sideways only; the tip must be in sight; ends on touching)
feed   '{"hand":"right","key":"W","until":"touch","maxS":4}'         W (in) or S (out) until the words say touch or stop ("none": only time); "maxMm" 15. A blade's first bite is a touch: cut on with act
stroke '{"hand":"right","path":[[630,390],[650,400]],"apply":true}'  carry the tip along a line you give (up to 8 points), "apply": powered, "feed": with W, "pxPerS" 25. Only while the tip
                                                                     is in sight; ends on touching or stopping unless "through":true. A tip in the tissue is carried with a drag of act.
hold   '{"hand":"left","keys":["space"],"ms":1500}'                  hold keys, watching; with power only while the tip is in sight; "through":true as above
hands  FILE.jsonl  or  '{"file":"FILE.jsonl","maxS":40}'
                        play both hands from a file of two-hands rows (v1: take, sample, end; docs/episode-stream-contract.md), up to 15 s, or "maxS" up to 60. Both hands are in the field first.
                        Omit mapping or use "return" on take. On take only, poseSampleRevision 2 limits each changed pose to one tick. It defaults to 1.
                        You see nothing while it plays. It ends at the first row the app refuses and at what ends any command; both hands then stop where they are and a hold stays.
                        A file or a timeline that takes a hold answers when the jaws have stopped, 4 s at most.
                        "receipts" tells what became of the rows, equal ones together: "seq":[first,last]; a take that was "anchored" gives the pose it began at.
cancel                  let go of everything held by hand now, also while a command runs; what waits behind it is not sent. A hold taken with G stays, and a tool
                        on its way (Bring) goes on: stop that with act '{"events":[{"key":"escape"}]}'. Escape by itself is sent whatever the picture, also without --on.
end                     finish the take.
history [N]             your last N commands and results (default 20).

A tool parked with G (the card: "Holding tissue") holds without a hand: the brain retractor, and a scalp hook or a stay suture where the tray has one. Withdraw takes it off what it holds
and brings it out, and moving that hand takes it off too: what it held falls back. To leave it holding, choose another tool from the tray for that hand. Forceps are not parked: they hold
only in the hand, and the tray refuses a change until G has let go. A clip that was applied stays by itself.

Keys: left right up down (tip across the picture), W S (in, out), Q E (roll), shift + arrows (tilt), space or enter (apply), tab (other hand),
G (take or release a hold; a suction holds only while G is down), X (extract), F (bring to the pointer), L (let go of the tool), I (inspect the cut), M (Operate / Navigate), P (pivot), [ ] (tray), alt (steer free of the marked line), escape (stop both hands).
Any command may carry "why":{"cue":"...","decision":"...","expect":"...","abort":"..."}: your own words, kept in the record.
Keys are let go at the end of a command unless "keep":["space"] names them; a kept key is let go "keepMs" (3000, at most 10000) after it unless another command that acts names it in "keep" again. Looking does not renew it.
Refused in a take: Reset, Pause, the World switch, Save, other tabs, display layers, the layout of the panes, the tissue-label display, anything outside the window.`;

const say = (code, message) => { console.error(message); process.exit(code); };
const argv = process.argv.slice(2), take = name => { const i = argv.indexOf(name); return i < 0 ? undefined : argv.splice(i, 2)[1]; };
const dir = take('--dir'), on = take('--on'), waitS = Number(take('--timeout') ?? 0), [cmd, body] = argv;
if (!cmd || cmd === 'help' || cmd === '--help') { console.log(HELP); process.exit(0); }
if (!dir) say(2, 'Which operator directory? --dir DIR');
const root = path.resolve(dir), at = (...parts) => path.join(root, ...parts), read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

if (cmd === 'history') {
  const text = fs.existsSync(at('operator-log.jsonl')) ? fs.readFileSync(at('operator-log.jsonl'), 'utf8') : '', rows = text.split('\n').filter(Boolean).map(line => JSON.parse(line)).slice(-(Number(body) || 20));
  const short = (value, n) => { const s = typeof value === 'string' ? value : JSON.stringify(value ?? ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; };
  console.log('on -> id | clock | command | ended | why (cue; decision)');
  for (const row of rows) console.log(row.auto ? ` | | (${row.auto}) | let go ${row.released?.join(', ')} |` : row.seq === undefined ? ` | | session over | ${row.ended} |`
    : `${row.on ?? ''} -> ${row.observationText?.id ?? ''} | ${row.observationText?.t?.app ?? ''} | ${row.cmd} ${short(row.command ?? '', 160)} | ${row.result?.status === 'done' ? '' : (row.result?.status ?? '') + ': '}${short(row.result?.ended ?? 'done', 140)} | ${short([row.why?.cue, row.why?.decision].filter(Boolean).join('; '), 160)}`);
  process.exit(0);
}

let args = {};
if (cmd === 'hands' && body && !body.trim().startsWith('{')) args = {file: body};
else if (body) { try { args = JSON.parse(body.startsWith('@') ? fs.readFileSync(body.slice(1), 'utf8') : body); } catch (error) { say(2, `That is not JSON: ${error.message}`); } }
if (Array.isArray(args)) args = {events: args};
if (cmd === 'hands' && args.file) {
  const {file, ...more} = args;
  try { args = {...more, rows: fs.readFileSync(file, 'utf8').split(/\r?\n/).filter(line => line.trim()).map((line, i) => { try { return JSON.parse(line); } catch { throw Error(`line ${i + 1} is not JSON`); } })}; } catch (error) { say(2, `${file}: ${error.message}`); }
}
const stop = cmd === 'act' && args.events?.length === 1 && Object.keys(args.events[0] ?? {}).join() === 'key' && /^escape$/i.test(args.events[0].key);
if (!['observe', 'cancel', 'end'].includes(cmd) && !stop && on === undefined) say(2, 'Which picture did you decide this on? --on ID (the "id" of the last observation, once you have looked at it)');
const {why, ...rest} = args;
const over = () => fs.existsSync(at('ended.json')) ? `The session is over: ${read(at('ended.json')).ended}` : null;
// The window takes minutes to open. An asker is told so well before its own shell gives up on it.
for (const until = Date.now() + (waitS || 90) * 1000; !fs.existsSync(at('ready.json'));) { if (Date.now() > until) say(75, 'The session has not opened yet: nothing was asked and nothing is wrong. Ask again.'); await sleep(250); }
if (over()) say(2, over());
/** Leave a command: named by its moment, so that the bridge takes them in order, and there whole or not at all. */
const leave = command => { const name = `${String(Date.now()).padStart(14, '0')}-${randomBytes(4).toString('hex')}.json`; fs.writeFileSync(at('in', '.' + name + '.part'), JSON.stringify({...command, sent: new Date().toISOString()})); fs.renameSync(at('in', '.' + name + '.part'), at('in', name)); return name; };
const name = leave({cmd, args: rest, ...(why ? {why} : {}), on: on ?? null}), answer = at('out', name);
// An asker that is stopped, or gives up, takes its command back.
const back = (code, message) => { if (cmd !== 'cancel') leave({cmd: 'cancel', args: {}}); say(code, message); };
for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) process.on(signal, () => back(5, 'Stopped: the command is cancelled.'));
for (const until = Date.now() + (waitS || (rest.maxS ?? (cmd === 'hands' ? 15 : 5)) + 60) * 1000; !fs.existsSync(answer);) {
  if (Date.now() > until) back(1, 'No result came: the command is cancelled. Look again (observe).');
  if (over()) { await sleep(300); if (!fs.existsSync(answer)) say(2, over()); }
  await sleep(30);
}
const result = read(answer);
console.log(JSON.stringify(result));
process.exit({done: 0, stopped: 3, REFUSED: 3, STALE: 4, cancelled: 5}[result.status] ?? 1);
