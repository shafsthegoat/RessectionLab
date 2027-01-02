'use strict';
// Hidden real-time practice measurement on a saved late state (docs/rehearsal-performance.md, "Live practice").
//
//   RESSECTIONLAB_REQUIRE_WARM_OPEN=1 RESSECTIONLAB_REHEARSAL_TIMING=1 RESSECTIONLAB_SOURCE_SURFACE_DIRS=ASSET_FOLDER \
//   electron desktop/electron/verify-live-practice.cjs PACKAGE OUTPUT --stepping legacy|r2-20|r2-40 --size 1440x900 [--removal-field] [--stills] [--allow-fallback]
//     [--loop] [--hold-ms 2000] [--cusa-settings] [--fluid-law] [--cavity-camera] [--tip-camera 12] [--frames] [--cpu-profile]
//     [--plan FILE --continuous] [--grip-plan FILE --continuous] [--film-stroke all|cusa|suction|grip] [--scratch DIR] [--shutdown-trace]
//     [--scenario [--duration SECONDS] [--configuration current|integrated] [--seed N] [--stills] [--cpu-profile [--profile-gesture cut-a]] [--plan-until SEGMENT]]
//
// --scenario: a scripted, unrecorded free-manipulation session (live-scenario.cjs) from the resumed state: approach,
// cuts with advances, reversals, releases and lateral sweeps, full withdrawal, a second site, one retained hold with
// the other hand active, a return to the first site, Frazier suction of pooled liquid, CUSA irrigation and the
// haemostasis action after a bleed. Targets are derived at run time from the shown state and the seed; --duration is
// the live-manipulation time (committed approaches and withdrawals come on top). --configuration integrated selects
// the production 'Integrated' practice configuration and declares it after withdrawing both instruments. Metrics per
// session and per 10 s window go to live.json (scenario.metrics, scenario.gates); summarize-live-practice.mjs prints them.
//
// --loop: each held control runs as a live simulation loop (surgical_live_loop; the 'Live simulation loop' option of
// the hold controls) instead of one request per 0.1 s tick. --hold-ms: every hold is a timed press and release
// (both paths), so the two paths receive the same scripted input sequence. --cusa-settings: the CUSA holds use the
// recorded run 8 settings and the descent ends with the tunnel apply, so the held strokes remove tissue.
//
// The app opens PACKAGE; the warm-only open refuses the hour-long cold replay with CACHE_MISS, and the production
// "Resume saved state for practice" control starts a new episode from the package's embedded checkpoint state
// (labelled not replay-verified) under the chosen stepping law. The same scripted trusted inputs (CDP mouse events
// on the production controls) then run a suction pass with a held aspiration, a CUSA placement, descent, held
// advance and held application, a withdrawal and a re-entry. Three quantities are written separately:
//   inputToVisible: trusted input (or, for held ticks after the first, the tick's request) to the completed GPU
//                   fence of the frame that published the matching accepted state, per action kind;
//   rendering:      submitted frames per second and GPU timer ms per frame while a held action is stepping and the
//                   microscope viewing angle changes every animation frame;
//   physics:        per request, engine / view+encode / transport ms (sidecar timing), engine substeps and world
//                   ticks, simulated seconds per wall second; reply bytes, whether it was a live view delta, and
//                   (viewDeltaEvents) the renderer's IPC receipt, delta merge and hand-over to the view.
// The window is never shown; show(), showInactive() and focus() throw.
// A hidden verifier never shows a window: without this, a failed option check below raises Electron's error box on the primary display and the process stays alive.
process.on('uncaughtException', error => { console.error(error?.stack ?? error); process.exit(2); });
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {execFileSync, spawn} = require('node:child_process');
const {app, BrowserWindow, dialog, ipcMain, Menu} = require('electron');
const {alignRendererClock, findCompletion, installPerformanceEvidence, observeSidecar} = require('./practice-performance-evidence.cjs');
const liveRender = require('./live-render-metrics.cjs');
const {startCompositorFilm} = require('./compositor-film.cjs');
const {readFootprints} = require('./session-footprint.cjs');

const wall = () => performance.timeOrigin + performance.now();
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const root = path.resolve(__dirname, '../..');
const argv = process.argv.slice(2);
const option = name => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : undefined; };
const source = fs.realpathSync(argv[0]);
const output = path.resolve(argv[1]);
const stepping = option('--stepping') ?? 'legacy';
const [width, height] = (option('--size') ?? '1440x900').split('x').map(Number);
const stills = argv.includes('--stills');
// Sandbox only: a JSON list of {name, focus [R,A,S], fieldMm, angle, azimuth, waitMs}: after the episode settles, aim the
// microscope at each point (production controls) and save the app and field stills, with frame rate, memory, the
// episode's FIELD latency and the native records the view holds (unit D2 stills).
const stillsPlan = option('--stills-plan') === undefined ? null : JSON.parse(fs.readFileSync(option('--stills-plan'), 'utf8'));
const heldTicks = Number(option('--held-ticks') ?? 8);
// --removal-field: the episode also declares the sub-cell removal field (revision 2 only), through the same control group.
const removalField = argv.includes('--removal-field');
// The measurement is of the production source-surface scene; the 1 mm cell fallback is measured only when asked.
const allowFallback = argv.includes('--allow-fallback');
// --cpu-profile: a renderer CPU profile (Chrome DevTools protocol) of each held sequence or continuous gesture. Continuous profiles use profile-steer-<kind>.cpuprofile.
// --heap-sampling-from S (with --sandbox --session): the renderer's sampling heap profile from S seconds to the end (session.heapprofile).
// --heap-sampling-collected (with --heap-sampling-from): the profile also counts objects collected since, so it gives the allocation rate by site.
// --heap-sampling-workers (with --heap-sampling-from): the same in every worker isolate (worker-N.heapprofile, listed in live.json).
// --draw-census-at S1,S2 (with --sandbox --session): every draw of one frame after each time (draw-census.json).
// --trace-page (hidden Sandbox latency session): record the page scheduler and named synchronous spans.
// --memory-dumps-at S1,S2 (with --sandbox --session): memory-infra dumps and worker heaps at those session seconds (memory-dumps.json, memory-trace.json).
const cpuProfile = argv.includes('--cpu-profile');
const loopMode = argv.includes('--loop');
const holdMs = option('--hold-ms') === undefined ? null : Number(option('--hold-ms'));
const cusaSettings = argv.includes('--cusa-settings');
// --fluid-law: the episode also declares the hydrostatic fluid law (revision 2), through the same control group.
const fluidLaw = argv.includes('--fluid-law');
// --cavity-camera: the microscope is focused on the resection cavity (production focus controls) before the holds,
// so stills and frames show the cavity, not the dural edge.
const cavityCamera = argv.includes('--cavity-camera');
// --tip-camera FIELD_MM: before the held CUSA strokes the microscope is focused on the CUSA tip (its accepted slot
// position) with a FIELD_MM field, tilted 30 degrees (azimuth 75) so the wall in front of the tip is seen; after the
// strokes a wide still (34 mm field, same focus) gives the context. Frames and hold summaries carry the recorded
// removal (removal-field sub-samples, removed cells) and the law-2 liquid levels of the state shown.
const tipCamera = option('--tip-camera') === undefined ? null : Number(option('--tip-camera'));
// --frames: a still of the operative pane about every 200 ms during the CUSA holds (and 600 ms after release),
// OUTPUT/frames/<kind>-<n>.png; capture costs renderer time, so measure without it.
const frames = argv.includes('--frames');
const filmStroke = option('--film-stroke') ?? 'all';
// --frame-ms MS: the frame interval of --frames (default 200 ms; a capture itself takes renderer time).
const frameMs = Number(option('--frame-ms') ?? 200);
// --plan FILE: a CUSA stroke plan instead of the run 8 sequence (no suction pass): {exchange?, settings:[amplitude,
// vacuum, irrigation mL/min, duty], euler:[pitch,yaw,roll] degrees, place, entry, standoff (RAS mm), entryDuration?,
// standoffDuration?, camera:{focus, fieldMm, angle, azimuth}, wideFieldMm?, holds:['advance'|'retract'|'apply', ...], retractTo?,
// orbit? (the first hold also moves the viewing angle every frame: the rendering measurement)}. The
// stroke is driven through the same production controls; frames are taken during every CUSA hold.
// --continuous: with --plan, steer the placed CUSA using the manipulation pad and keyboard. Optional plan.suction
// specifies a second stroke with {instrument?, place, entry, standoff, euler?, camera?, durationMs?, rightPark?}.
const continuous = argv.includes('--continuous');
// --wall-probe: (with --frames) after each frame, the drawn cavity-wall vertices within 9 mm of the CUSA tip and a pick
// ray along the instrument axis, for comparison with the engine's removal field at that state (the page is marked
// data-frozen-state so the renderer handle is reachable, as in the frozen studio; use it on a run that is not measured).
const wallProbe = argv.includes('--wall-probe');
// --grip-plan starts from a separately prepared checkpoint with inactive Frazier in contact. The plan supplies
// {slot, camera:{focus, fieldMm, angle, azimuth}, heldSourceCell?, withdrawNotches?}. G engages suction and each
// trusted wheel notch withdraws the held tip by 0.25 mm. The default is one notch.
const gripPlan = option('--grip-plan') !== undefined;
const planPath = option(gripPlan ? '--grip-plan' : '--plan');
const plan = planPath === undefined ? null : JSON.parse(fs.readFileSync(planPath, 'utf8'));
const withdrawNotches = gripPlan ? plan?.withdrawNotches ?? 1 : 1;
const heldSourceCell = gripPlan ? plan?.heldSourceCell ?? null : null;
// --trials N [--seed S]: instead of the scripted gesture, N cycles of phase-randomised, NOT feedback-paced input
// changes on the taken instrument (live-render-metrics.cjs trialSchedule). CUSA (--plan with standoffCusa): Space
// down, W down, S down + W up (reversal), S up (stop), Space up. Frazier (--grip-plan): G down, a withdrawing wheel
// notch, an advancing notch (reversal), G up. Every run (trials or not) records the live render trace and writes
// run.liveRender (continuous render, state delivery, visible change, input-to-visible, simulation, memory).
const trials = option('--trials') === undefined ? null : Number(option('--trials'));
const trialSeed = Number(option('--seed') ?? 20261203);
const scenario = argv.includes('--scenario');
// --episode: one persistent stepping revision-3 episode through the production controls (live-episode-session.cjs).
const episodeMode = argv.includes('--episode');
// --sandbox: the Sandbox mode of Rehearse on a prepared start, driven through its production controls (live-sandbox-check.cjs sandbox()).
const sandboxMode = argv.includes('--sandbox');
// --sandbox --session --duration S [--seed N] [--record] [--steps b,c,...]: a free Sandbox session of minutes on the production controls,
// measured with the episode meter and judged against the owner's gates (live-sandbox-session.cjs sandboxSession, live-scenario.cjs
// evaluateSessionGates). --record writes one normal-speed MP4 of the window and is never a timed run. --steps runs only the named
// programme steps of each cycle (a development aid: the gates then say what was not run).
const sessionMode = argv.includes('--session');
// --mixed-session adds a bounded unpowered bone impact and powered drill feed to the full Sandbox programme.
const mixedSession = argv.includes('--mixed-session');
// --sandbox --usability: bring to the working point (F), the depth cue and the two-hand sentences on the production controls
// (live-sandbox-bring.cjs sandboxUsability); a short run with stills, not a gate block.
const usabilityMode = argv.includes('--usability');
// --sandbox --bring-check intact|exposed: F (Bring) to places that are not registered cortex sites, timed, with stills (live-sandbox-bring.cjs sandboxBring).
const bringCheck = option('--bring-check');
// --sandbox --access-check STAGE: "see it, cannot reach it, change the exposure, reach it" through the production controls (live-sandbox-access.cjs sandboxAccess).
const accessCheck = option('--access-check');
const sessionRecord = argv.includes('--record');
// The film's frames: every one the window's compositor presents (compositor-film.cjs), or a poll of capturePage each --record-ms.
const recordSource = option('--record-source') ?? (option('--record-ms') ? 'capture-page' : 'compositor'), recordScale = Number(option('--record-scale') ?? 2);
// --steps p --operator DIR [--operator-idle-s N]: a live operator drives the session through the spool directory DIR (sandbox-operator.cjs).
const operatorDir = option('--operator');
// --steps m --hand-stream FILE plays two timed device streams through Operate.
const handStream = option('--hand-stream'), handTrial = option('--hand-trial');
// --field-display unassisted|assisted: whether the Sandbox shows the reconstruction's tissue labels (desktop/src/field-display.ts). A live operator
// works unassisted unless told otherwise; the scripted drivers look for label colours and the Layers control, so they keep the assisted display.
// --lesion-mask emptied|shifted: the window gets another lesion mask than the engine works with (tests/lesion-relabel), so a difference against the
// same run without it was drawn from the label. For `scripts/unassisted_label_check.py`.
const lesionMask = option('--lesion-mask');
if (lesionMask !== undefined) {
  if (!['emptied', 'shifted'].includes(lesionMask)) throw Error('--lesion-mask emptied|shifted');
  const engine = require('./python.cjs');
  engine.sourcePath = [path.resolve(__dirname, '../tests/lesion-relabel'), engine.sourcePath].join(path.delimiter);
  process.env.RESECTIONLAB_TEST_LESION_MASK = lesionMask;
  process.env.RESECTIONLAB_TEST_LESION_MASK_RECEIPT = path.join(output, 'lesion-mask.json');
}
const fieldDisplay = option('--field-display') ?? (operatorDir ? 'unassisted' : 'assisted');
if (!['unassisted', 'assisted'].includes(fieldDisplay)) throw Error('--field-display unassisted|assisted');
const sessionSteps = option('--steps') === undefined ? null : option('--steps').split(',').map(x => x.trim()).filter(Boolean);
const cutRevisit = argv.includes('--cut-revisit');
const untimedRevisit = argv.includes('--untimed-cut-revisit');
const saveReopen = argv.includes('--save-reopen');
// --record-ms N captures the whole window. Cut/revisit streams directly to MP4, other episodes write JPEGs.
const recordMs = Number(option('--record-ms') ?? 0);
assert(Number.isFinite(recordMs) && recordMs >= 0, 'Use a nonnegative capture interval');
const scenarioSeconds = Number(option('--duration') ?? 60);
const configuration = option('--configuration') ?? 'current';
const scenarioLib = require('./live-scenario.cjs');
const profileGesture = option('--profile-gesture') ?? 'cut-a';
const planUntil = option('--plan-until');   // stop the scenario after this segment (a short profiling session)
const bandAb = argv.includes('--band-ab');           // matched reference/incremental band stills after the session
const recordBand = argv.includes('--record-band');   // write the material band's worker inputs (band-record.json)
const streamParity = argv.includes('--stream-parity'); // compare the stream-merged view with a full JSON reply
const bandBuild = option('--band-build');            // reference | incremental: the material band build of the session
// An explicit committed cut at site B after approach-b (a fixed number of 0.25 mm applies along the shaft from the
// approach pose), then close-ups at fixed world targets on that line, the same for every law (implies stills there).
const siteBCut = argv.includes('--site-b-cut');
const siteBApplies = Number(option('--site-b-applies') ?? 33);
// The close-up targets sit where this many applies would reach, so a run with fewer applies keeps the same poses.
const siteBTargetApplies = Number(option('--site-b-target-applies') ?? siteBApplies);
// Extra rim-close stills that hide the band wall, or every source surface but the band wall (which mesh draws what).
const siteBDebug = argv.includes('--site-b-debug');
assert(!loopMode || stepping !== 'legacy', 'The live loop needs stepping revision 2');
assert(bandBuild === undefined || ['reference', 'incremental'].includes(bandBuild), 'Use --band-build reference or incremental');
assert(holdMs === null || (Number.isFinite(holdMs) && holdMs >= 200 && holdMs <= 7500), 'Use --hold-ms between 200 and 7500');
assert(['legacy', 'r2-20', 'r2-40', 'r3-40'].includes(stepping), 'Choose --stepping legacy, r2-20, r2-40 or r3-40');
assert(!episodeMode || (stepping === 'r3-40' && !scenario && !plan && !gripPlan && !trials && !loopMode), '--episode needs --stepping r3-40 and no other session');
assert(!episodeMode || (Number.isFinite(scenarioSeconds) && scenarioSeconds >= 20 && scenarioSeconds <= 1800), 'Use --duration between 20 and 1800 seconds');
assert(!saveReopen || episodeMode, '--save-reopen requires --episode');
assert(!sessionMode || sandboxMode, '--session is a --sandbox option');
// Declared before the run and written into the record: the Resets that only warm up (the gate counts the ten after them), and the seconds at the start of each case
// that the fit of retained memory leaves out.
const resetWarmUps = Number(option('--reset-warm-ups') ?? 1), memoryWarmUpS = Number(option('--memory-warm-up-s') ?? 60);
assert(Number.isInteger(resetWarmUps) && resetWarmUps >= 1 && resetWarmUps <= 20 && (!option('--reset-warm-ups') || Number(option('--reset-cycles') ?? 0) > 0), 'Use --reset-warm-ups between 1 and 20, with --reset-cycles');
assert(Number.isFinite(memoryWarmUpS) && memoryWarmUpS >= 0, 'Use --memory-warm-up-s with zero or more seconds');
const longestSession = operatorDir ? require('./surgical-timeout.cjs').MAX_OPERATOR_SECONDS : Number(option('--reset-cycles') ?? 0) > 0 ? 2700 : 1800;
assert(!sessionMode || (Number.isFinite(scenarioSeconds) && scenarioSeconds >= 30 && scenarioSeconds <= longestSession), `Use --duration between 30 and ${longestSession} seconds`);
assert(!mixedSession || (sessionMode && !sessionSteps && !(Number(option('--reset-cycles') ?? 0) > 0)), '--mixed-session requires the full Sandbox session');
assert(!sessionRecord || sessionMode, '--record is a --sandbox --session option');
assert(['compositor', 'capture-page'].includes(recordSource) && [1, 2].includes(recordScale), 'Choose --record-source compositor or capture-page and --record-scale 1 or 2');
assert(!handTrial || (!handStream && ['free','contact','loaded','stress','aperture'].includes(handTrial)), 'Choose one named hand trial or a file');
assert(!(handStream || handTrial) || (sessionMode && sessionSteps?.join() === 'm'), '--hand-stream FILE requires --session --steps m');
assert(!sessionSteps || sessionSteps.every(id => 'abcdefghijxmop'.includes(id)), 'Use --steps with letters a to j, x (grasp and extract), m (free moves, a development aid), o (the skull opening on the intact head, --opening SPEC.json) or p (a live operator, --operator DIR)');
assert(!!operatorDir === (sessionSteps?.join() === 'p') && !(operatorDir && fs.existsSync(path.join(operatorDir, 'in'))), '--operator DIR (a fresh directory) goes with --steps p alone');
assert(!sandboxMode || (stepping === 'r3-40' && !episodeMode && !scenario && !plan && !gripPlan && !trials && !loopMode), '--sandbox needs --stepping r3-40 and no other session');
assert(!removalField || stepping !== 'legacy', 'The removal field needs stepping revision 2');
assert(!fluidLaw || stepping !== 'legacy', 'Fluid law 2 needs stepping revision 2');
assert(Number.isInteger(width) && Number.isInteger(height), 'Use --size WIDTHxHEIGHT');
assert(!gripPlan || (continuous && !option('--plan') && ['left', 'right'].includes(plan?.slot) && plan.camera),
  '--grip-plan requires --continuous, a hand, and a microscope camera');
assert(Number.isInteger(withdrawNotches) && withdrawNotches >= 1 && withdrawNotches <= 4,
  'Set withdrawNotches to one through four');
assert(heldSourceCell === null || (Number.isSafeInteger(heldSourceCell) && heldSourceCell >= 0),
  'heldSourceCell must be a nonnegative source cell index');
assert(!continuous || (plan && stepping !== 'legacy' && (removalField || gripPlan)),
  '--continuous requires revision 2 and either --plan with --removal-field or --grip-plan');
assert(Number.isFinite(frameMs) && frameMs >= 40, 'Use --frame-ms of at least 40');
assert(trials === null || (Number.isInteger(trials) && trials >= 1 && trials <= 200 && continuous && (gripPlan || plan?.standoffCusa)),
  '--trials needs --continuous and --grip-plan or a --plan with standoffCusa');
assert(['all', 'cusa', 'suction', 'grip'].includes(filmStroke), 'Choose --film-stroke all, cusa, suction or grip');
assert(!scenario || (stepping !== 'legacy' && !plan && !gripPlan && !trials && !loopMode), '--scenario needs stepping revision 2 and no plan, trials or --loop');
assert(!scenario || (Number.isFinite(scenarioSeconds) && scenarioSeconds >= 20 && scenarioSeconds <= 1800), 'Use --duration between 20 and 1800 seconds');
assert(['current', 'integrated'].includes(configuration), 'Choose --configuration current or integrated');
assert(configuration === 'current' || (scenario && !removalField && !fluidLaw), '--configuration integrated is a --scenario option and declares its own models');
const relativeOutput = path.relative(root, output);
assert(relativeOutput.startsWith('..' + path.sep) || relativeOutput.startsWith(path.join('testcases', 'outputs') + path.sep),
  'Choose an ignored test output or a directory outside the checkout');
assert(process.env.RESSECTIONLAB_REQUIRE_WARM_OPEN === '1', 'A warm-only open refuses the cold replay of a late state');
assert(untimedRevisit || process.env.RESSECTIONLAB_REHEARSAL_TIMING === '1', 'Enable the hidden sidecar timing monitor');
fs.mkdirSync(output, {recursive: true});
let captureEnvironment;
function cutRevisitEnvironment() {
  const swap = execFileSync('/usr/sbin/sysctl', ['-n', 'vm.swapusage'], {encoding: 'utf8'}).trim();
  const used = /used = ([\d.]+)M/.exec(swap);
  captureEnvironment = {at: new Date().toISOString(), timed: !untimedRevisit, swap,
    swapUsedMiB: used ? Number(used[1]) : null, loadAverage: os.loadavg()};
  fs.writeFileSync(path.join(output, 'capture-environment.json'), JSON.stringify(captureEnvironment, null, 2));
  return captureEnvironment.swapUsedMiB !== null && captureEnvironment.swapUsedMiB <= 2048;
}
if (untimedRevisit) {
  assert(episodeMode && cutRevisit, '--untimed-cut-revisit requires --episode --cut-revisit');
  cutRevisitEnvironment();
}
if (cutRevisit && !untimedRevisit) {
  assert(episodeMode && recordMs > 0, '--cut-revisit requires a recorded episode or --untimed-cut-revisit');
  if (!cutRevisitEnvironment()) {
    console.error('Cut/revisit capture blocked by swap usage:', captureEnvironment.swap);
    process.exit(75);
  }
}
const paper = path.join(output, 'live.json');
assert(!fs.existsSync(paper), 'Choose a fresh output directory');
const main = path.join(__dirname, 'main.cjs');
const sidecar = observeSidecar(main);
const hashFile = file => createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const engineFolder = path.join(root, 'src/resectionlab');
const engineModules = ['surgical_engine.py', 'surgical_bridge.py', 'surgical_live_loop.py', 'surgical_world_clock.py',
  ...(episodeMode ? ['desktop_bridge.py','surgical_episode_loop.py','surgical_state_stream.py',
    'surgical_material_boundary.py','surgical_label_boundary.py','surgical_view_delta.py'] : []),
  ...fs.readdirSync(engineFolder).filter(name => /^_(world|material|physics)_cpp\..*\.(so|pyd)$/.test(name))];
const report = {schema: 'resectionlab.live-practice-measurement.v1', plan, continuous, scenario: scenario ? {configuration, durationS: scenarioSeconds, seed: trialSeed} : null, gripPlan, stepping, removalField, fluidLaw, cavityCamera, tipCamera, loop: loopMode, holdMs, cusaSettings, viewport: [width, height], source,
  sourceSha256: hashFile(source), windowShown: false, provenance: 'Resumed from a saved state, not replay-verified',
  machine: {model: os.cpus()[0].model, totalGiB: os.totalmem() / 2 ** 30, os: os.release()},
  harnessSha256: hashFile(__filename),
  // The drivers this run may use: the episode and Sandbox parts, and the scenario and metric modules.
  harnessParts: Object.fromEntries(fs.readdirSync(__dirname).filter(name => /^(live|sandbox)-.*\.cjs$/.test(name) && !name.endsWith('.test.cjs'))
    .map(name => [name, hashFile(path.join(__dirname, name))])),
  engineModules: Object.fromEntries(engineModules.map(name => [name, hashFile(path.join(engineFolder, name))])),
  rendererAssets: Object.fromEntries(fs.readdirSync(path.join(root, 'desktop/dist/assets')).filter(n => n.endsWith('.js'))
    .map(n => [n, hashFile(path.join(root, 'desktop/dist/assets', n)).slice(0, 12)])),
  actions: [], holds: [], rendering: null, ipc: [], loops: [], liveInputs: [], manipulation: [], stills: [], errors: []};
let persisted = 0, partWriting = false, partAgain = false;
const persist = () => { persisted++; fs.writeFileSync(paper, JSON.stringify(report, null, 1) + '\n'); };
/** The report so far, while a session runs: written beside this process, which also carries every pose and command of the app. The newest wins, and never over a `persist`. */
const persistSoon = async () => {
  if (partWriting) { partAgain = true; return; }
  partWriting = true;
  const mark = persisted;
  try {
    await fs.promises.writeFile(paper + '.part', JSON.stringify(report, null, 1) + '\n');
    if (mark === persisted) fs.renameSync(paper + '.part', paper); else await fs.promises.unlink(paper + '.part');
  } catch (error) { report.errors.push('The report of a running session was not written: ' + error.message); }
  partWriting = false;
  if (partAgain) { partAgain = false; persistSoon(); }
};
const shutdownTrace = argv.includes('--shutdown-trace');
const traceShutdown = stage => {
  if (shutdownTrace) fs.appendFileSync(path.join(output, 'shutdown.jsonl'), JSON.stringify({stage, at: wall()}) + '\n');
};
const difference = (after, before) => after.map((n, i) => n - before[i]);
const dot = (a, b) => a.reduce((sum, n, i) => sum + n * b[i], 0);
const liquidVolume = record => record?.liquid?.reduce((sum, row) => sum + row[2], 0) ?? null;
const recordedDifference = (after, before) => Number.isFinite(before) && Number.isFinite(after) ? after - before : null;

function gripDisplacement(before, after, owner = null) {
  const initial = new Map(before.cells.map((cell, i) => [cell, before.deformationMm[i]]));
  const positions = after.cells.flatMap((cell, i) => {
    if (owner !== null && cell !== owner) return [];
    const beforeMm = initial.get(cell), afterMm = after.deformationMm[i];
    if (!beforeMm || !afterMm) return [];
    const displacement = difference(afterMm, beforeMm);
    return [{cell, beforeMm, afterMm, changeMm: Math.hypot(...displacement), displacement}];
  });
  return positions.sort((a, b) => b.changeMm - a.changeMm)[0] ?? null;
}

function fencedWithdrawal(events, displayed, trace, complete, {slot, start, shaft, loopId, afterQuantum, owners, minimumMm}) {
  for (const event of events) {
    if (event.type !== 'state' || event.loopId !== loopId || event.quantum <= afterQuantum ||
        event.status === 'rejected' || event.operation !== 'move' || !event.grip?.active ||
        !event.grip.cells.some(cell => owners.includes(cell))) continue;
    const frame = displayed.find(row => row.stateId === event.stateId);
    const proof = frame && complete(trace, {at: event.receivedAt}, frame.source, event.stateId);
    const tool = proof && displayed.find(row => row.serial === proof.frame.serial)?.tools?.[slot];
    if (!tool) continue;
    const pulledMm = shaft.reduce((sum, direction, axis) => sum + direction * (start[axis] - tool.position[axis]), 0);
    if (pulledMm >= minimumMm) return {event, pulledMm, tool};
  }
  return null;
}

function steeringMeasurements(run, loops, evidence, toRenderer) {
  const revisions = [], shown = [], quanta = [], submitted = [], endpointRecoveries = [];
  const framesBySerial = new Map(evidence.frames.map(frame => [frame.serial, frame]));
  for (const loop of loops) {
    const loopId = loop.requestId, source = loop.request.caseHash;
    const events = evidence.events.filter(e => e.loopId === loopId);
    const recoveryByState = new Map();
    for (const event of events.filter(e => e.type === 'endpoint-inspect')) {
      recoveryByState.set(event.stateId, Math.min(recoveryByState.get(event.stateId) ?? Infinity, event.handedAt));
      const recovered = findCompletion(evidence, {at: event.handedAt}, source, event.stateId);
      endpointRecoveries.push({loopId, stateId: event.stateId, receivedAt: event.receivedAt, handedAt: event.handedAt,
        fenceAt: recovered?.fence.at ?? null, serial: recovered?.frame.serial ?? null});
    }
    const inputs = [{seq: loop.request.seq, intent: loop.intent}, ...report.liveInputs.filter(r => r.loopId === loopId)];
    const inputBySeq = new Map(inputs.map(r => [r.seq, r]));
    for (const event of events.filter(e => e.type === 'input')) {
      const row = inputBySeq.get(event.seq);
      if (row) revisions.push({...event, intent: row.intent});
    }
    quanta.push(...loop.quanta.map(r => ({...r, loopId})));
    for (const row of loop.shown) {
      const received = events.find(e => e.type === 'state' && e.quantum === row.quantum && e.stateId === row.stateId);
      const acknowledgement = events.find(e => e.type === 'ack' && e.quantum === row.quantum && e.stateId === row.stateId);
      const sampledAt = toRenderer(row.startEpochMs);
      // A recovered full inspection can publish the very same accepted state ID. The stream
      // owns only a publication before that handoff, even while both results are in the trace.
      const inspectedAt = recoveryByState.get(row.stateId) ?? Infinity;
      const done = findCompletion(evidence, {at: received?.receivedAt ?? sampledAt}, source, row.stateId, inspectedAt);
      const display = done && evidence.displayed.find(s => s.serial === done.frame.serial && s.stateId === row.stateId && s.source === source);
      const drain = evidence.deferred.find(event => event.states?.some(state => state.stateId === row.stateId));
      const deferred = drain?.states.find(state => state.stateId === row.stateId);
      const settled = display?.deferredPending === '0' ? done.fence : display && drain && evidence.fences.find(fence => {
        const frame = framesBySerial.get(fence.serial);
        return frame?.submittedAt >= drain.drainedAt && fence.at < inspectedAt && !fence.preview && fence.completed && fence.source === source &&
          fence.stateId === row.stateId && frame.displayIdentity === done.frame.displayIdentity;
      });
      shown.push({...row, loopId, sampledAt, receivedAt: received?.receivedAt ?? null, receivedByRenderer: !!received,
        fenceAt: done?.fence.at ?? null, serial: done?.frame.serial ?? null, recorded: display?.recorded ?? null,
        tool: display?.tools?.[run.slot] ?? null, deferredPending: display?.deferredPending ?? null,
        deferred: deferred ? {...deferred, drainedAt: drain.drainedAt} : null, settledFieldFenceAt: settled?.at ?? null,
        ...(acknowledgement ? {acknowledgedAt: acknowledgement.at} : {}),
        ...(run.kind === 'grip' ? {grip: received?.grip ?? null, camera: display?.camera ?? null} : {})});
    }
  }
  const trusted = [], missingTrusted = [];
  let cursor = 0;
  for (const command of run.commanded) {
    const index = evidence.input.findIndex((event, i) => i >= cursor && event.type === command.type &&
      (command.code === undefined || command.code === event.code) && (command.x === undefined || command.x === event.x));
    if (index < 0) { missingTrusted.push(command.name); continue; }
    trusted.push({...command, ...evidence.input[index]});
    cursor = index + 1;
  }
  const inputs = trusted.map((input, i) => {
    const isMotion = input.name.startsWith('drag-') || input.name.startsWith('grip-withdraw-') ||
      input.name === 'advance' || input.name === 'reverse';
    const operation = input.name === 'act' ? 'apply' : input.name === 'grip-activate' ? 'activate' : isMotion ? 'move' : null;
    if (!operation) return {...input, inputToVisibleMs: null};
    const following = trusted[i + 1]?.eventAt ?? Infinity;
    const before = shown.findLast(row => row.fenceAt !== null && row.fenceAt < input.eventAt && row.tool)?.tool ?? run.initial.tools[run.slot];
    const oldIntent = revisions.findLast(r => r.at < input.eventAt)?.intent;
    const goal = oldIntent?.target?.position ?? before.position;
    const forInput = revisions.filter(r => r.at >= input.eventAt && r.at < following && r.intent && !!r.intent.apply === (operation === 'apply'));
    const match = shown.find(row => {
      if (row.fenceAt === null || row.sampledAt < input.eventAt) return false;
      const revision = forInput.find(r => r.loopId === row.loopId && r.seq === row.inputSeq);
      if (!revision || !quanta.some(r => r.loopId === row.loopId && r.quantum === row.quantum && r.operation === operation && r.status !== 'rejected')) return false;
      if (!isMotion) return true;
      const requested = difference(revision.intent.target.position, goal);
      return row.tool && dot(difference(row.tool.position, before.position), requested) > 1e-5;
    });
    return {...input, operation, inputSeq: match?.inputSeq ?? null, stateId: match?.stateId ?? null, loopId: match?.loopId ?? null,
      fenceAt: match?.fenceAt ?? null, sampledAt: match?.sampledAt ?? null, candidateRevisions: forInput.length,
      inputToVisibleMs: match ? match.fenceAt - input.eventAt : null};
  });
  const start = inputs.find(r => r.operation)?.eventAt;
  const end = inputs.findLast(r => ['release', 'grip-release'].includes(r.name))?.eventAt;
  if (Number.isFinite(start) && Number.isFinite(end)) submitted.push(...evidence.frames.filter(f => f.at >= start && f.at <= end && !f.preview));
  const serials = new Set(submitted.map(f => f.serial));
  const gpuMs = evidence.gpuTimers.filter(t => serials.has(t.serial) && t.completed && Number.isFinite(t.milliseconds)).map(t => t.milliseconds);
  const wallSeconds = loops.reduce((sum, loop) => sum + loop.wallSeconds, 0);
  const simulatedSeconds = loops.reduce((sum, loop) => sum + loop.simulatedSeconds, 0);
  const worldTicks = loops.reduce((sum, loop) => sum + loop.worldTicks, 0);
  const gestureSeconds = Number.isFinite(start) && Number.isFinite(end) ? (end - start) / 1000 : null;
  const endEvent = evidence.events.findLast(r => r.type === 'end');
  const stateFenced = shown.findLast(r => r.stateId === loops.at(-1).stateId && r.fenceAt !== null);
  const act = inputs.find(r => r.name === 'act');
  const ceaseAct = inputs.find(r => r.name === 'cease-act');
  const activeFrames = act && ceaseAct ? submitted.filter(f => f.at >= act.eventAt && f.at <= ceaseAct.eventAt) : [];
  const activeSeconds = act && ceaseAct ? (ceaseAct.eventAt - act.eventAt) / 1000 : null;
  const beforeLiquid = liquidVolume(run.initial.recorded), afterLiquid = liquidVolume(run.final.recorded);
  const effects = act ? shown.filter(r => r.fenceAt !== null && r.sampledAt >= act.eventAt && (
    run.kind === 'cusa' ? recordedDifference(r.recorded?.subSamples, run.initial.recorded?.subSamples) > 0 :
      recordedDifference(liquidVolume(r.recorded), beforeLiquid) < 0)) : [];
  const firstEffect = effects[0];
  const firstSettled = effects.find(row => row.settledFieldFenceAt !== null);
  let grip = null;
  if (run.kind === 'grip') {
    const acquired = shown.find(row => row.fenceAt !== null && row.grip?.active && row.grip.cells.length > 0);
    const moves = acquired ? shown.filter(row => row.fenceAt > acquired.fenceAt && row.grip?.active &&
      quanta.some(step => step.loopId === row.loopId && step.quantum === row.quantum && step.operation === 'move' && step.status !== 'rejected')) : [];
    const measured = moves.map(row => ({row, evidence: gripDisplacement(acquired.grip, row.grip, heldSourceCell)}))
      .filter(row => row.evidence !== null).sort((a, b) => b.evidence.changeMm - a.evidence.changeMm)[0];
    const terminal = loops.at(-1);
    const release = stateFenced?.grip;
    const releasedIndex = measured && release?.releasedCells?.indexOf(measured.evidence.cell);
    const releasedMm = Number.isInteger(releasedIndex) && releasedIndex >= 0 ? release.releasedDeformationMm[releasedIndex] : null;
    const poseCamera = JSON.stringify(run.initial.camera);
    grip = {acquiredStateId: acquired?.stateId ?? null, acquiredCells: acquired?.grip.cells ?? [],
      changedStateId: measured?.row.stateId ?? null, maxHeldCellChange: measured?.evidence ?? null,
      terminalStateId: terminal.stateId, terminalGrip: stateFenced?.grip ?? null,
      releasedCellDeformationMm: releasedMm,
      simulatedSecondsAfterLoading: measured ? terminal.simulatedSeconds - measured.row.simulatedS : null,
      matchingCamera: !!acquired && !!measured && !!stateFenced && !!run.initial.camera &&
        [acquired, measured.row, stateFenced].every(row => JSON.stringify(row.camera) === poseCamera),
      neutralized: terminal.gripNeutralized === true && terminal.quanta.at(-1)?.operation === 'deactivate' &&
        stateFenced?.grip?.active === false && stateFenced.grip.cells.length === 0};
  }
  return {inputs, missingTrusted, revisions, shown, loopIds: loops.map(l => l.requestId),
    endedBeforeRelease: !!endEvent && Number.isFinite(end) && endEvent.at < end,
    terminal: loops.map(loop => {
      const ended = evidence.events.find(event => event.type === 'end' && event.loopId === loop.requestId);
      return {reason: loop.reason, status: loop.outcome?.status, engineReason: loop.outcome?.reason,
        ...(loop.display ? {display: loop.display, recoveryRequested: ended?.recoveryRequested ?? null} : {})};
    }),
    ...(endpointRecoveries.length ? {endpointRecoveries} : {}),
    motion: {quanta: quanta.length, moves: quanta.filter(r => r.operation === 'move' && r.status !== 'rejected').length,
      applications: quanta.filter(r => r.operation === 'apply' && r.status !== 'rejected').length,
      stops: quanta.filter(r => r.stop).map(r => ({quantum: r.quantum, status: r.status, reason: r.stop}))},
    timing: {moveMs: quanta.filter(q => q.operation === 'move').map(q => q.stepMs),
      applyMs: quanta.filter(q => q.operation === 'apply').map(q => q.stepMs),
      buildMs: shown.map(row => row.buildMs),
      receivedToVisibleMs: shown.filter(row => row.receivedAt !== null && row.fenceAt !== null).map(row => row.fenceAt - row.receivedAt),
      deferredMs: shown.map(row => row.deferred?.pendingMs ?? null)},
    physics: {worldTicks, simulatedSeconds, wallSeconds, gestureSeconds,
      worldTicksPerWallSecond: wallSeconds > 0 ? worldTicks / wallSeconds : null,
      simulatedPerWallSecond: wallSeconds > 0 ? simulatedSeconds / wallSeconds : null,
      worldTicksPerGestureSecond: gestureSeconds > 0 ? worldTicks / gestureSeconds : null},
    rendering: {frames: submitted.length, fps: gestureSeconds > 0 ? submitted.length / gestureSeconds : null, gpuMs,
      actHeldFrames: activeFrames.length, actHeldSeconds: activeSeconds,
      actHeldFps: activeSeconds > 0 ? activeFrames.length / activeSeconds : null,
      frameIntervalsMs: submitted.slice(1).map((f, i) => f.at - submitted[i].at)},
    delivery: {sent: shown.length, fenced: shown.filter(r => r.fenceAt !== null).length,
      skipped: shown.reduce((sum, row) => sum + row.skippedBefore, 0),
      releaseToFinalFenceMs: stateFenced && Number.isFinite(end) && stateFenced.fenceAt >= end ? stateFenced.fenceAt - end : null,
      releaseToEndMs: endEvent && Number.isFinite(end) && endEvent.at >= end ? endEvent.at - end : null},
    ...(grip ? {grip} : {}),
    effect: {stateId: firstEffect?.stateId ?? null, inputToRecordedEffectFenceMs: firstEffect ? firstEffect.fenceAt - act.eventAt : null,
      settledStateId: firstSettled?.stateId ?? null,
      inputToSettledFieldFenceMs: firstSettled ? firstSettled.settledFieldFenceAt - act.eventAt : null,
      removedSubSamples: recordedDifference(run.final.recorded?.subSamples, run.initial.recorded?.subSamples),
      removedCells: recordedDifference(run.final.recorded?.cells, run.initial.recorded?.cells),
      liquidBeforeMm3: beforeLiquid, liquidAfterMm3: afterLiquid,
      netLiquidChangeMm3: recordedDifference(afterLiquid, beforeLiquid)}};
}
// `--shown`: a person at the machine measures the same session in a visible, frontmost window (scripts/shown_rehearsal.py). Only from a terminal:
// automation never puts a window on the display.
const shown = argv.includes('--shown');
assert(!shown || (sessionMode && process.stdin.isTTY), '--shown shows a window on the main display. Start it yourself, from a terminal');
if (!shown) for (const method of ['show', 'showInactive', 'focus']) BrowserWindow.prototype[method] = function () {
  report.windowShown = true; throw Error('Hidden verifier refused BrowserWindow.' + method);
};
// Every surgical request and response, timed in the main process; the held-tick observer reads these.
let receipts = [];
const handle = ipcMain.handle.bind(ipcMain);
const savePath = path.join(output, 'saved-episode.ressectionlab');
ipcMain.handle = (channel, handler) => handle(channel, async (...args) => {
  const request = args[1], started = wall();
  const opensWorkspace = channel === 'research:openWorkspace' || channel === 'research:openCase';
  const input = channel === 'research:liveInput' && request?.seq !== undefined
    ? {started, loopId: request.loopId, seq: request.seq, intent: request.intent ?? null, release: !!request.release}
    : null;
  if (input) report.liveInputs.push(input);
  let result;
  try {
    result = await handler(...args);
  } catch (error) {
    if (channel === 'research:surgicalRehearsal')
      report.ipc.push({command: request?.command, started, received: wall(), error: String(error)});
    if (saveReopen && channel === 'research:saveCase') report.savedEpisode = {error: String(error)};
    if (saveReopen && opensWorkspace) report.loadedEpisode = {error: String(error)};
    throw error;
  }
  if (saveReopen && channel === 'research:saveCase') report.savedEpisode = {started, completed: wall(), result};
  if (saveReopen && opensWorkspace) report.loadedEpisode = {started, completed: wall(), caseHash: result?.caseHash};
  if (input) Object.assign(input, {received: wall(), result});
  if (channel === 'research:sandboxReachMap' && accessCheck === 'reach-map')
    (report.reachMaps ??= []).push({request, started, received: wall(), result});
  if (channel === 'research:operativeSourceSurfaces')
    report.sourceSurfaces = {status: result?.status, code: result?.code ?? null, reason: result?.reason ?? null,
      assetName: result?.assetName ?? null, assetFolder: result?.assetFolder ?? null, ms: wall() - started};
  if (channel === 'research:surgicalRehearsal') {
    const wire = result;
    const nativeResetJson = request?.command === 'resetPractice' && typeof result?.view === 'string';
    if (nativeResetJson) result = {...wire, view: JSON.parse(wire.view)};
    const row = {...(nativeResetJson ? {nativeResetJson: true} : {}), requestId: request?.requestId ?? null, command: request?.command, expectedStateId: request?.expectedStateId,
      operation: request?.action?.operation, slot: request?.action?.slot, action: request?.action ?? null, started, received: wall(),
      stateId: result?.view?.stateId, position: result?.position, caseHash: result?.caseHash,
      status: result?.outcome?.status ?? null, reason: result?.outcome?.reason ?? null,
      eventKinds: Array.isArray(result?.outcome?.events) ? [...new Set(result.outcome.events.map(e => e?.kind).filter(Boolean))] : null,
      elapsedSeconds: result?.view?.metrics?.elapsedSeconds ?? result?.viewDelta?.patches?.metrics?.find(op => op[0].length === 1 && op[0][0] === 'elapsedSeconds')?.[1], worldTicks: result?.view?.steppingModelV1?.worldTicks ?? null,
      stepping: result?.view?.steppingModelV1?.label ?? null, viewDelta: !!result?.viewDelta,
      steppingRevision: result?.view?.steppingModelV1?.revision, worldClockHz: result?.view?.steppingModelV1?.worldClockHz,
      removalModel: result?.view?.removalModelV1?.label ?? null, removalFieldRows: result?.viewDelta?.removalFieldV1Changed?.length ?? null,
      patchedFields: result?.viewDelta?.patches ? Object.keys(result.viewDelta.patches) : null,
      viewFieldsSent: result?.view ? Object.keys(result.view).length : null};
    report.ipc.push(row); receipts.push(row);
    return wire;
  }
  if (channel === 'research:surgicalLiveLoop')
    report.loops.push({requestId: request?.requestId, started, received: wall(), intent: request?.intent, request: request ?? null, reason: result?.reason ?? null,
      stateId: result?.stateId ?? null, outcome: result?.outcome ?? null, quantumSeconds: result?.quantumSeconds, wallSeconds: result?.wallSeconds,
      simulatedSeconds: result?.simulatedSeconds, worldTicks: result?.worldTicks, quanta: result?.quanta ?? [], shown: result?.shown ?? [],
      idle: result?.idle ?? [], gripNeutralized: result?.gripNeutralized, ...(result?.display ? {display: result.display} : {})});
  return result;
});
const scratchParent = option('--scratch') ? path.resolve(option('--scratch')) : continuous ? output : os.tmpdir();
fs.mkdirSync(scratchParent, {recursive: true});
const scratch = fs.mkdtempSync(path.join(scratchParent, 'rslab-live-'));
app.setPath('userData', path.join(scratch, 'profile'));
if (process.platform === 'darwin') app.setActivationPolicy(shown ? 'regular' : 'accessory');
process.argv.push('--case', source, ...(shown ? [] : ['--automation-hidden']), ...(sandboxMode ? ['--sandbox'] : []));
delete process.env.RESSECTIONLAB_DEV_URL;
dialog.showMessageBox = async (...args) => { throw Error('Unexpected dialog ' + args.at(-1)?.title); };
if (saveReopen) {
  assert(!fs.existsSync(savePath), 'Choose a fresh save destination');
  dialog.showSaveDialog = async () => ({canceled: false, filePath: savePath});
  dialog.showOpenDialog = async () => ({canceled: false, filePaths: [savePath]});
}

const tracePage = argv.includes('--trace-page');
assert(!tracePage || (sessionMode && !sessionRecord && process.env.RESSECTIONLAB_EPISODE_LATENCY === '1' &&
  !option('--memory-dumps-at')), '--trace-page needs a hidden latency session without video or memory dumps');
const relay = [];
app.once('browser-window-created', (_, win) => {   // the app's own; the recorder opens another one
  if (sessionMode && process.env.RESSECTIONLAB_EPISODE_LATENCY === '1') {
    const wc = win.webContents, send = wc.send.bind(wc);
    wc.send = (channel, frame, ...args) => {
      if (channel !== 'research:stream') return send(channel, frame, ...args);
      const start = wall();
      const result = send(channel, frame, ...args);
      relay.push({episodeId: frame.loopId, revision: frame.seq, kind: frame.kind, bytes: frame.bytes.byteLength,
        at: start, queueMs: start - frame.mainReceivedEpochMs, sendMs: wall() - start});
      return result;
    };
  }
  if (episodeMode) {
    const wc = win.webContents, send = wc.send.bind(wc);
    report.episodeGoalDiagnostics = [];
    wc.send = (channel, payload, ...args) => {
      if (channel === 'research:event' && payload?.op === 'surgicalEpisode' && payload.live?.kind === 'goal')
        report.episodeGoalDiagnostics.push({at: wall(), ...payload.live});
      return send(channel, payload, ...args);
    };
  }
  win.webContents.on('console-message', event => { if (event.level === 'error' || event.level === 'warning') report.errors.push({level: event.level, message: String(event.message).slice(0, 2000)}); });
  win.on('show', () => { if (!shown) win.hide(); report.windowShown = true; });
  win.webContents.once('did-finish-load', async () => {
    const wc = win.webContents, js = code => wc.executeJavaScript(code, true), q = JSON.stringify;
    const detachInputDebugger = () => { if (!wc.isDestroyed() && wc.debugger.isAttached()) wc.debugger.detach(); };
    const wait = async (check, label, limit = 120000) => {
      const begun = performance.now();
      while (!(await check())) {
        if (performance.now() - begun > limit) throw Error('Timed out waiting for ' + label);
        await delay(20);
      }
    };
    const until = (expr, limit) => wait(() => js(expr), expr, limit);
    // The choice is made on the panel's own control. `history` is the page's own record of what was up, and from when: written again at the end of the run.
    const readFieldDisplay = async () => { report.fieldDisplay = {asked: fieldDisplay, ...await js('window.__rlFieldDisplay ?? null')}; };
    const chooseFieldDisplay = async () => {
      await until(`!!document.querySelector('input[name="field-display"]')`);
      await js(`(()=>{const r=document.querySelector('input[name="field-display"][value="${fieldDisplay}"]');if(!r.checked)r.click();})()`);
      await until(`['${fieldDisplay}','withheld'].includes(document.querySelector('.rl-viewer')?.dataset.fieldDisplay)`);
      // The window covers an unassisted field it cannot give (field-display.ts). A take is not begun on it.
      if (operatorDir && await js(`document.querySelector('.rl-viewer').dataset.fieldDisplay==='withheld'`)) throw Error('This start has no prepared brain surface, so there is no unassisted field to operate on');
      await readFieldDisplay();
    };
    const byName = name => `[...document.querySelectorAll('button,summary,input,select')].find(e=>
      e.getAttribute('aria-label')===${q(name)}||(e.matches('button,summary')&&(e.textContent.trim()===${q(name)}
      ||e.querySelector('strong')?.textContent.trim()===${q(name)})))`;
    const send = (method, payload) => wc.debugger.sendCommand('Input.' + method, payload);
    const startCpuProfile = async (interval = 500) => {
      await wc.debugger.sendCommand('Profiler.enable');
      await wc.debugger.sendCommand('Profiler.setSamplingInterval', {interval});
      await wc.debugger.sendCommand('Profiler.start');
    };
    const saveCpuProfile = async name => {
      const {profile} = await wc.debugger.sendCommand('Profiler.stop');
      const file = `profile-${name}.cpuprofile`;
      fs.writeFileSync(path.join(output, file), JSON.stringify(profile));
      return file;
    };
    const point = async expr => {
      await until(`!!(${expr}) && !(${expr}).matches(':disabled')`, 180000);
      for (;;) {
        const p = await js(`(()=>{const e=${expr};let s=null;for(let p=e.parentElement;p;p=p.parentElement)
          if(p.tagName==='DETAILS'&&!p.open&&p.querySelector(':scope > summary')!==e)s=p.querySelector(':scope > summary');
          const t=s??e;let out=null;
          // A sticky band can cover the centre of the view (the hand cards over the tool tray at 1050 x 720): the control is brought to the first
          // alignment at which the point under its centre is the control itself, as a person scrolling the tray would.
          for(const block of ['center','end','start','nearest']){
            t.scrollIntoView({block,inline:'nearest',behavior:'instant'});const r=t.getBoundingClientRect();
            const x=Math.round(r.x+r.width/2),y=Math.round(r.y+r.height/2);out={x,y,expand:!!s,visible:t.contains(document.elementFromPoint(x,y))};
            if(out.visible)break;}
          return out;})()`);
        assert(p.visible, 'Control is obscured: ' + expr);
        if (!p.expand) return p;
        await click(p);
        await delay(60);
      }
    };
    const click = async ({x, y}) => {
      await send('dispatchMouseEvent', {type: 'mouseMoved', x, y});
      await send('dispatchMouseEvent', {type: 'mousePressed', button: 'left', buttons: 1, clickCount: 1, x, y});
      await send('dispatchMouseEvent', {type: 'mouseReleased', button: 'left', buttons: 0, clickCount: 1, x, y});
    };
    const key = async (name, code, vk) => {
      for (const type of ['keyDown', 'keyUp']) await send('dispatchKeyEvent', {type, key: name, code, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk});
    };
    const press = async label => click(await point(byName(label)));
    const number = async (label, value) => {
      const expr = byName(label);
      await click(await point(expr));
      await js(`(${expr}).select()`);
      await send('insertText', {text: String(value)});
      await key('Tab', 'Tab', 9);
      assert(Math.abs(Number(await js(`(${expr}).value`)) - value) < 1e-6, label);
    };
    const choose = async (label, value) => js(`(()=>{const e=${byName(label)};const set=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set;
      set.call(e,${q(value)});e.dispatchEvent(new Event('change',{bubbles:true}));return e.value})()`);
    const accepted = () => js(`(()=>{const p=document.querySelector('.surgical-panel');return p&&{stateId:p.dataset.stateId,position:Number(p.dataset.recordedPosition)}})()`);
    const ready = (id, limit = 180000) => until(`document.querySelector('.surgical-panel')?.dataset.stateId===${q(id)}
      && document.querySelector('[data-accepted-tools]')?.dataset.surgicalStateId===${q(id)}
      && document.querySelector('.rl-viewer')?.dataset.surfacesPending==='0' && !document.querySelector('.viewer-loading')
      && document.querySelector('[data-accepted-tools]')?.dataset.deferredPending!=='1'`, limit);
    let clock = null;
    const toRenderer = epoch => epoch - clock.offset;
    const completion = async (input, stateId, caseHash, limit = 30000) => {
      let found = null;
      await wait(async () => (found = await js(`(${findCompletion.toString()})(window.practicePerformance,${q(input)},${q(caseHash)},${q(stateId)})`)), 'GPU fence for ' + stateId, limit);
      return found;
    };
    // One trusted click on a production control that commits one engine action.
    const act = async (kind, label, prepare) => {
      if (prepare) await prepare();
      const before = await accepted();
      const p = await point(byName(label));
      await js(`window.practicePerformance.input={expected:'click',label:${q(label)}};null`);
      const mark = receipts.length;
      await click(p);
      await wait(() => receipts.slice(mark).some(r => r.command === 'step'), label + ' response', 300000);
      const receipt = receipts.slice(mark).find(r => r.command === 'step');
      const input = await js('window.practicePerformance.input?.trusted');
      const row = {kind, label, status: receipt.status, reason: receipt.reason, before: before.stateId, stateId: receipt.stateId,
        bridgeMs: receipt.received - receipt.started, inputToResponseMs: input ? toRenderer(receipt.received) - input.at : null,
        requestId: receipt.requestId};
      if (receipt.status !== 'rejected' && input) {
        const done = await completion(input, receipt.stateId, receipt.caseHash);
        Object.assign(row, {inputToVisibleMs: done.fence.at - input.at, responseToVisibleMs: done.fence.at - toRenderer(receipt.received),
          frameCpuMs: done.frame.cpuMs, serial: done.frame.serial});
        await ready(receipt.stateId);
      }
      report.actions.push(row); persist();
      console.log(stepping, kind, label, row.status, Math.round(row.inputToVisibleMs ?? -1), 'ms');
      return row;
    };
    // A held control: trusted pointer press, N accepted ticks, release. Each tick's accepted state must reach a GPU fence.
    // Live loop mode: the 'Live simulation loop' option, ticked each time the hold controls are shown.
    const holdControls = async () => {
      await press('Hold controls');
      if (!loopMode) return;
      const box = byName('Live simulation loop');
      await until(`!!(${box})`, 30000);
      if (!await js(`(${box}).checked`)) { await click(await point(box)); await until(`(${box}).checked`, 10000); }
      await until("document.querySelector('[data-live-loop]')?.dataset.liveLoop==='on'", 10000);
    };
    const liveEvents = () => js('window.liveLoopEvents');
    // A held control as a live loop (or, with --hold-ms, a timed hold of either path): trusted press, a fixed hold,
    // trusted release. Measured separately: the simulation (sidecar quanta), the display (shown states, each to its
    // GPU fence) and the input (press to the first shown state; release to the final state's fence).
    const timedHold = async (kind, label, {orbit = false} = {}) => {
      const p = await point(byName(label));
      await js(`window.practicePerformance.input={expected:'pointerdown',label:${q(label)}};window.liveLoopEvents=[];null`);
      const mark = receipts.length, loopMark = report.loops.length;
      let orbitRun = null, frameRun = null, framesStop = false;
      if (cpuProfile) await startCpuProfile();
      if (orbit) orbitRun = js(orbitScript(360));
      if (frames && /cusa/.test(kind)) frameRun = (async () => {
        const t0 = performance.now();
        const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
        const crop = {x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)};
        const dir = path.join(output, 'frames'); fs.mkdirSync(dir, {recursive: true});
        const rows = [];
        for (let i = 0; !framesStop && i < 80; i++) {
          const meta = () => js(`(()=>{const d=document.querySelector('[data-accepted-tools]')?.dataset??{};return {at:performance.now(),stateId:d.surgicalStateId,
            deferredPending:d.deferredPending??null,recorded:JSON.parse(d.recordedRemoval??'null'),tools:JSON.parse(d.acceptedTools??'null')};})()`);
          const before = await meta();
          const image = await wc.capturePage(crop, {stayHidden: true, stayAwake: true});
          const after = await meta();
          const at = before.at, stateId = before.stateId;
          const file = `${kind}-${String(i).padStart(2, '0')}.png`;
          fs.writeFileSync(path.join(dir, file), image.toPNG());
          // A frame is attributed to a state only when the shown state did not change across the capture.
          rows.push({file, at, wallMs: at - t0, stateId, stable: after.stateId === stateId && after.deferredPending === before.deferredPending,
            deferredPending: before.deferredPending, recorded: before.recorded, tools: before.tools,
            wall: wallProbe ? await js(`(${probeWall.toString()})(${q(before.tools?.right ?? null)})`) : undefined});
          await delay(frameMs);
        }
        return rows;
      })();
      await send('dispatchMouseEvent', {type: 'mouseMoved', x: p.x, y: p.y});
      await send('dispatchMouseEvent', {type: 'mousePressed', button: 'left', buttons: 1, clickCount: 1, x: p.x, y: p.y});
      await wait(() => js('!!window.practicePerformance.input?.trusted'), label + ' press', 10000);
      const pressed = await js('window.practicePerformance.input.trusted');
      await js('window.lastTrustedPointerUp=null');
      const recordedBefore = await js(`JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.recordedRemoval??'null')`);
      const until_ = performance.now() + (holdMs ?? 2000);
      while (performance.now() < until_ && await js("document.querySelector('[data-practice-hold]')?.dataset.practiceHold!=='idle'")) await delay(20);
      await send('dispatchMouseEvent', {type: 'mouseReleased', button: 'left', buttons: 0, clickCount: 1, x: p.x, y: p.y});
      await wait(() => js('window.lastTrustedPointerUp!==null'), label + ' release', 10000);
      const released = {at: await js('window.lastTrustedPointerUp')};
      await wait(() => js("document.querySelector('[data-practice-hold]')?.dataset.practiceHold==='idle'"), label + ' idle', 120000);
      if (loopMode) await wait(async () => report.loops.length > loopMark, label + ' loop result', 120000);
      await delay(400);
      if (frameRun) { await delay(200); framesStop = true; (report.frames ??= {})[kind] = await frameRun; }
      const rendering = orbitRun ? await orbitRun : null;
      if (cpuProfile) await saveCpuProfile(kind);
      const summary = {kind, label, orbit, loop: loopMode, pressedAt: pressed.at, releasedAt: released?.at ?? null, rendering, rows: [], shown: [], recordedBefore,
        recordedAfter: await js(`JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.recordedRemoval??'null')`)};
      if (loopMode) {
        const run = report.loops[loopMark], events = await liveEvents();
        const shown = events.filter(e => e.type === 'state' && e.loopId === run.requestId);
        for (const e of shown) {
          const done = await completion({at: pressed.at}, e.stateId, receipts.at(-1)?.caseHash ?? report.caseHash, 15000).catch(() => null);
          summary.shown.push({stateId: e.stateId, quantum: e.quantum, inputSeq: e.inputSeq, skippedBefore: e.skippedBefore, buildMs: e.buildMs,
            lagS: e.lagS, receivedAt: e.receivedAt, mergeMs: e.mergeMs, fenceAt: done?.fence.at ?? null,
            sampleToVisibleMs: done ? done.fence.at - toRenderer(e.startEpochMs) : null,
            receivedToVisibleMs: done ? done.fence.at - e.receivedAt : null,
            // The renderer's synchronous admission of this state (setSurgical) and, when the viewer reports it, the
            // deferred tier (wall, liquid, films) that finished after the state was first visible.
            admissionMs: done?.frame.surgicalAppearance?.stateId === e.stateId ? done.frame.surgicalAppearance.ms : null,
            deferred: await js(`(window.deferredEvents??[]).flatMap(d=>d.states).find(s=>s.stateId===${q(e.stateId)})??null`)});
        }
        Object.assign(summary, {requestId: run.requestId, reason: run.reason, quanta: run.quanta, wallSeconds: run.wallSeconds,
          simulatedSeconds: run.simulatedSeconds, worldTicks: run.worldTicks, finalStateId: run.stateId,
          inputs: events.filter(e => e.type === 'input' && e.loopId === run.requestId), acks: events.filter(e => e.type === 'ack' && e.loopId === run.requestId).length});
        const first = summary.shown.find(r => r.fenceAt !== null);
        summary.pressToVisibleMs = first ? first.fenceAt - pressed.at : null;
        const last = summary.shown.find(r => r.stateId === run.stateId && r.fenceAt !== null);
        summary.stopLatencyMs = last && released ? last.fenceAt - released.at : null;
        summary.droppedShownStates = summary.shown.filter(r => r.fenceAt === null).length;
      } else {
        const steps = receipts.slice(mark).filter(r => r.command === 'step');
        for (const [i, r] of steps.entries()) {
          const row = {tick: i + 1, status: r.status, reason: r.reason, stateId: r.stateId, requestId: r.requestId, started: r.started, received: r.received};
          if (r.status !== 'rejected') {
            const done = await completion(i === 0 ? pressed : {at: toRenderer(r.started)}, r.stateId, r.caseHash, 15000).catch(() => null);
            Object.assign(row, {fenceAt: done?.fence.at ?? null, sampleToVisibleMs: done ? done.fence.at - toRenderer(r.started) : null});
          }
          summary.rows.push(row);
        }
        const accepted = summary.rows.filter(r => r.status !== 'rejected');
        summary.pressToVisibleMs = accepted[0]?.fenceAt != null ? accepted[0].fenceAt - pressed.at : null;
        const last = accepted.at(-1);
        summary.stopLatencyMs = last?.fenceAt != null && released ? last.fenceAt - released.at : null;
        summary.firstRequest = steps[0]?.started ?? null; summary.lastResponse = steps.at(-1)?.received ?? null;
      }
      report.holds.push(summary); persist();
      console.log(stepping, loopMode ? 'loop' : 'request', kind, 'press', Math.round(summary.pressToVisibleMs ?? -1), 'stop', Math.round(summary.stopLatencyMs ?? -1),
        loopMode ? `quanta ${summary.quanta.length} shown ${summary.shown.length} sim ${summary.simulatedSeconds?.toFixed(2)}s / ${summary.wallSeconds?.toFixed(2)}s` : `ticks ${summary.rows.length}`);
      const finalId = loopMode ? summary.finalStateId : summary.rows.findLast(r => r.status !== 'rejected')?.stateId;
      if (finalId && loopMode) {
        // The loop's final state is sent last, just before the loop's own reply; it has been seen to be lost by the
        // desktop (the display then stays on an earlier state). Recorded, not waited on for three minutes.
        summary.finalStateShown = await ready(finalId, 15000).then(() => true, () => false);
        if (!summary.finalStateShown) {
          summary.displayedAfter = await accepted();
          report.finalStateDropped = [...(report.finalStateDropped ?? []), {kind, finalStateId: finalId, displayed: summary.displayedAfter.stateId}];
        }
        persist();
      } else if (finalId) await ready(finalId);
      return summary;
    };
    const hold = async (kind, label, ticks, {orbit = false} = {}) => {
      if (loopMode || holdMs !== null) return timedHold(kind, label, {orbit});
      const p = await point(byName(label));
      await js(`window.practicePerformance.input={expected:'pointerdown',label:${q(label)}};null`);
      const mark = receipts.length;
      if (cpuProfile) await startCpuProfile();
      let orbitRun = null;
      if (orbit) orbitRun = js(orbitScript(360));
      await send('dispatchMouseEvent', {type: 'mouseMoved', x: p.x, y: p.y});
      await send('dispatchMouseEvent', {type: 'mousePressed', button: 'left', buttons: 1, clickCount: 1, x: p.x, y: p.y});
      const steps = () => receipts.slice(mark).filter(r => r.command === 'step');
      try {
        // The control itself stops at 20 steps, eight seconds, a refusal or an engine limit.
        await wait(async () => steps().length >= ticks || steps().some(r => r.status !== 'accepted') ||
          (steps().length > 0 && await js("document.querySelector('[data-practice-hold]')?.dataset.practiceHold==='idle'")),
          label + ' ticks', 300000);
      } finally {
        await send('dispatchMouseEvent', {type: 'mouseReleased', button: 'left', buttons: 0, clickCount: 1, x: p.x, y: p.y});
      }
      await wait(() => js("document.querySelector('[data-practice-hold]')?.dataset.practiceHold!=='active'"), label + ' release', 300000).catch(() => {});
      await delay(400);
      const rendering = orbitRun ? await orbitRun : null;
      if (cpuProfile) await saveCpuProfile(kind);
      const input = await js('window.practicePerformance.input?.trusted');
      const rows = [];
      let skipped = 0;
      for (const [i, r] of steps().entries()) {
        const row = {kind, label, tick: i + 1, status: r.status, reason: r.reason, stateId: r.stateId, bridgeMs: r.received - r.started,
          requestToResponseMs: r.received - r.started, requestId: r.requestId};
        if (r.status !== 'rejected') {
          const start = i === 0 && input ? input : {at: toRenderer(r.started)};
          const done = await completion(start, r.stateId, r.caseHash, 15000).catch(() => null);
          if (!done) skipped++;
          else Object.assign(row, {inputToVisibleMs: done.fence.at - start.at, fromTrustedInput: i === 0 && !!input,
            responseToVisibleMs: done.fence.at - toRenderer(r.received)});
        }
        rows.push(row);
      }
      const accepted = rows.filter(r => r.status === 'accepted').length;
      const summary = {kind, label, orbit, ticks: rows.length, accepted, skippedAcceptedStates: skipped, rows, rendering};
      report.holds.push(summary); persist();
      console.log(stepping, kind, label, 'ticks', rows.length, 'skipped', skipped, rows.map(r => Math.round(r.inputToVisibleMs ?? -1)).join(','));
      const last = rows.findLast(r => r.status !== 'rejected');
      if (last) await ready(last.stateId);
      return summary;
    };
    // Drawn cavity wall near the tip: rest-frame vertices (geometry through matrixWorld, before the brain-shift display
    // displacement of the vertex shader) within 9 mm of the tip, and the renderer's own pick (mesh.raycast, which
    // applies the displayed brain shift) of a ray along the instrument axis from 3 mm behind the tip.
    const probeWall = tool => {
      const r = globalThis.rlFrozenRenderer;
      if (!r || !tool) return null;
      const [x, y, z, w] = tool.quaternion, n = Math.hypot(x, y, z, w);
      const u = [x / n, y / n, z / n], s = w / n, v = [0, 0, 1];
      const cr = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
      const t1 = cr(u, v).map((c, i) => c + s * v[i]), t2 = cr(u, t1), axis = v.map((c, i) => c + 2 * t2[i]);
      const tip = tool.position, origin = tip.map((c, i) => c - 3 * axis[i]);
      const near = [], meshes = {}, hits = [];
      const R = new r.pickRay.constructor(), V = R.ray.origin.constructor;
      R.set(new V(...origin), new V(...axis)); R.near = 0; R.far = 25;
      r.scene.updateMatrixWorld(true);
      r.scene.traverseVisible(o => {
        if (!o.isMesh) return;
        if (/cavity-wall/.test(o.name)) {
          const pos = o.geometry.attributes.position, e = o.matrixWorld.elements;
          meshes[o.name] = (meshes[o.name] ?? 0) + pos.count;
          for (let k = 0; k < pos.count; k++) {
            const a = pos.getX(k), b = pos.getY(k), c = pos.getZ(k);
            const p = [e[0] * a + e[4] * b + e[8] * c + e[12], e[1] * a + e[5] * b + e[9] * c + e[13], e[2] * a + e[6] * b + e[10] * c + e[14]];
            if (near.length < 20000 && Math.hypot(p[0] - tip[0], p[1] - tip[1], p[2] - tip[2]) < 9) near.push(p.map(c => +c.toFixed(3)));
          }
        }
        if (/^(source|cavity|liquid|field)/.test(o.name)) { const list = []; try { o.raycast(R, list); } catch {} for (const h of list) hits.push({distanceMm: h.distance, mesh: o.name}); }
      });
      hits.sort((a, b) => a.distanceMm - b.distanceMm);
      return {tip, axis, origin, hit: hits.find(h => /cavity-wall/.test(h.mesh)) ?? null, firstHits: hits.slice(0, 4), meshes, near};
    };
    const orbitScript = n => `(async()=>{
      const setv=(name,v)=>{const el=document.querySelector('[aria-label="'+name+'"]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,String(v));el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));};
      const raf=()=>new Promise(r=>requestAnimationFrame(r));
      const frames=[],timers=[];
      const onF=e=>{const d=e.detail;frames.push({serial:d.serial,at:d.at,cpuMs:d.cpuMs,stateId:d.surgicalStateId});};
      const onT=e=>{const d=e.detail;timers.push({serial:d.serial,completed:d.completed,ms:d.milliseconds});};
      document.addEventListener('anatomy-frame',onF);document.addEventListener('anatomy-gpu-time',onT);
      const start=Number(document.querySelector('[aria-label="Viewing angle"]').value);
      const t0=performance.now();
      for(let i=0;i<${n};i++){const k=i%90;setv('Viewing angle',k<=45?k:90-k);await raf();}
      const t1=performance.now();
      await new Promise(r=>setTimeout(r,500));
      document.removeEventListener('anatomy-frame',onF);document.removeEventListener('anatomy-gpu-time',onT);
      setv('Viewing angle',start);
      const inLoop=frames.filter(f=>f.at>=t0&&f.at<=t1),serials=new Set(inLoop.map(f=>f.serial));
      const gpu=timers.filter(t=>serials.has(t.serial)&&t.completed&&t.ms!==undefined).map(t=>t.ms);
      const intervals=inLoop.slice(1).map((f,i)=>f.at-inLoop[i].at);
      return {wallMs:t1-t0,renderedFrames:inLoop.length,renderedFps:1000*inLoop.length/(t1-t0),intervalsMs:intervals,
        gpuMs:gpu,cpuSubmitMs:inLoop.map(f=>f.cpuMs),acceptedStatesDrawn:new Set(inLoop.map(f=>f.stateId)).size,
        viewport:[innerWidth,innerHeight],devicePixelRatio};
    })()`;
    const still = async name => {
      const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
      await send('dispatchMouseEvent', {type: 'mouseMoved', x: 5, y: height - 5});
      await js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
      await delay(300);
      const crop = {x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)};
      const image = await wc.capturePage(crop, {stayHidden: true, stayAwake: true});
      const file = `${name}-${stepping}-${width}x${height}.png`;
      fs.writeFileSync(path.join(output, file), image.toPNG());
      report.stills.push({name, file, stateId: (await accepted()).stateId, crop, camera: await js(`JSON.parse(document.querySelector('[data-accepted-tools]').dataset.opticalCamera??'null')`)});
    };
    // Read the production pane at a visibility event or around a capture. A changed pane ID cannot identify a
    // screenshot taken across two states. A deferred wall likewise is a different observation from an admitted pose.
    const operativeSnapshot = () => {
      const pane = document.querySelector('[data-accepted-tools]'), d = pane?.dataset ?? {};
      const panel = document.querySelector('.surgical-panel');
      return {at: performance.now(), stateId: d.surgicalStateId, panelStateId: panel?.dataset.stateId,
        deferredPending: d.deferredPending ?? null, recorded: JSON.parse(d.recordedRemoval ?? 'null'),
        tools: JSON.parse(d.acceptedTools ?? 'null'), camera: JSON.parse(d.opticalCamera ?? 'null')};
    };
    const snapshot = () => js(`(${operativeSnapshot.toString()})()`);
    const operativeCapture = async (file, crop, probe = false) => {
      const before = await snapshot();
      const png = (await wc.capturePage(crop, {stayHidden: true, stayAwake: true})).toPNG();
      const after = await snapshot();
      fs.writeFileSync(path.join(output, 'frames', file), png);
      return {...before, file, captureFinishedAt: after.at, sha256: createHash('sha256').update(png).digest('hex'),
        stable: after.stateId === before.stateId && after.deferredPending === before.deferredPending,
        ...(probe ? {wall: await js(`(${probeWall.toString()})(${q(before.tools?.right ?? null)})`)} : {})};
    };
    const film = async (kind, crop, pending) => {
      const rows = [];
      do {
        const began = performance.now();
        rows.push(await operativeCapture(`${kind}-${String(rows.length).padStart(3, '0')}.png`, crop, wallProbe && kind === 'cusa'));
        await delay(Math.max(0, frameMs - (performance.now() - began)));
      } while (pending() && rows.length < 240);
      const manifest = ['ffconcat version 1.0'];
      for (const [i, row] of rows.entries()) {
        const seconds = i + 1 < rows.length ? (rows[i + 1].at - row.at) / 1000 : .5;
        manifest.push(`file '${row.file}'`, `duration ${seconds.toFixed(6)}`);
      }
      manifest.push(`file '${rows.at(-1).file}'`);
      fs.writeFileSync(path.join(output, 'frames', `${kind}.ffconcat`), manifest.join('\n') + '\n');
      (report.frames ??= {})[kind] = rows;
    };
    const take = async (kind, slot) => {
      const pad = 'document.querySelector(\'[aria-label="Manipulation pad"]\')';
      await press('Live manipulation');
      await press('Take instrument');
      const p = await point(pad);
      const initial = await snapshot();
      const section = "document.querySelector('[aria-label=\"Live manipulation\"]')";
      const focus = await js(`({focused:document.activeElement===${pad}, engaged:(${section})?.dataset.steerEngaged})`);
      assert(focus.engaged === 'on', 'The manipulation control did not engage');
      const crop = await js(`(()=>{const r=document.querySelector('[data-accepted-tools]').getBoundingClientRect();
        const x=Math.max(0,Math.ceil(r.x)),y=Math.max(0,Math.ceil(r.y));
        return {x,y,width:Math.floor(Math.min(innerWidth,r.right)-x),height:Math.floor(Math.min(innerHeight,r.bottom)-y)};})()`);
      assert(crop.width >= 100 && crop.height >= 100, 'The operative pane is obscured');
      fs.mkdirSync(path.join(output, 'frames'), {recursive: true});
      const captureGesture = frames && (filmStroke === 'all' || filmStroke === kind);
      const run = {kind, slot, focus, crop, initial, commanded: [], captureDuringMeasurement: captureGesture};
      report.manipulation.push(run);
      if (frames || stills) run.before = await operativeCapture(`${kind}-before.png`, crop, wallProbe && kind === 'cusa');
      if (stills) run.focusStill = await operativeCapture(`${kind}-focused-app.png`);
      await js(`(()=>{ const snapshot=${operativeSnapshot.toString()};
        const trace=window.steeringEvidence={input:[], displayed:[]};
        for (const key of ['frames','fences','publications','gpuTimers']) window.practicePerformance[key].length=0;
        window.liveLoopEvents.length=0;window.deferredEvents.length=0;
        const input=e=>{
          if(!e.isTrusted || !e.target.closest?.('[aria-label="Manipulation pad"]') ||
            (e.type==='pointermove' && e.buttons!==1)) return;
          trace.input.push({type:e.type,code:e.code,x:e.clientX,at:performance.now(),eventAt:e.timeStamp,buttons:e.buttons,
            focused:document.activeElement?.getAttribute('aria-label')});
        };
        const displayed=e=>{const s=snapshot(); if(s.stateId===e.detail.surgicalStateId&&!e.detail.preview)
          trace.displayed.push({...s, serial:e.detail.frameSerial, source:e.detail.sourceCaseHash});};
        const types=['pointerdown','pointermove','pointerup','keydown','keyup','wheel'];
        for(const type of types) window.addEventListener(type,input,true);
        document.addEventListener('anatomy-surgical-display',displayed);
        trace.stop=()=>{for(const type of types) window.removeEventListener(type,input,true);
          document.removeEventListener('anatomy-surgical-display',displayed);};
      })()`);
      const traceStart = await js(`(${liveRender.resetLiveRenderTrace.toString()})()`);
      const loopMark = report.loops.length, memory = [liveRender.sampleMemory(app, sidecar.pids())];
      const memoryTimer = setInterval(() => memory.push(liveRender.sampleMemory(app, sidecar.pids())), 500);
      const liveRenderSummary = async () => {
        clearInterval(memoryTimer);
        memory.push(liveRender.sampleMemory(app, sidecar.pids()));
        const trace = await js(`(${liveRender.takeLiveRenderTrace.toString()})()`);
        const file = `trace-${kind}-${width}x${height}.json`;
        fs.writeFileSync(path.join(output, file), JSON.stringify({clockOffset: clock.offset, traceStart, memory, trace}) + '\n');
        const inputs = trace.inputs.map(row => row.at);
        const start = inputs.length ? Math.min(...inputs) : traceStart, end = inputs.length ? Math.max(...inputs) : start;
        return {file, ...liveRender.summarizeLiveRender(trace, {start, end, slot, toRenderer, loops: report.loops.slice(loopMark),
          memory: liveRender.summarizeMemory(memory), label: `${kind} ${width}x${height}${trials ? ` trials ${trials}` : ''}`})};
      };
      const dispatch = async (event, method, payload) => {
        run.commanded.push(event);
        await send(method, payload);
      };
      const mouse = async (name, type, dx = 0) => {
        const button = type !== 'mouseMoved', pressed = type !== 'mouseReleased';
        return dispatch({name,type: button ? (pressed ? 'pointerdown' : 'pointerup') : 'pointermove', x: p.x + dx}, 'dispatchMouseEvent',
          {type, x: p.x + dx, y: p.y, buttons: pressed ? 1 : 0, ...(button ? {button: 'left', clickCount: 1} : {})});
      };
      const keyEvent = async (name, code, down) => {
        const [key, vk] = {KeyW:['w',87],KeyS:['s',83],KeyG:['g',71],Space:[' ',32]}[code];
        return dispatch({name, type: down ? 'keydown' : 'keyup', code}, 'dispatchKeyEvent',
          {type: down ? 'keyDown' : 'keyUp', code, key, windowsVirtualKeyCode:vk, nativeVirtualKeyCode:vk});
      };
      if (trials) {
        // Phase-randomised input changes: each step waits its drawn interval, never for anything the app shows.
        const cycle = kind === 'grip'
          ? [['grip-activate', 'KeyG', true, [300, 500]], ['grip-withdraw', 'wheel', 120, [350, 550]],
            ['grip-advance', 'wheel', -120, [250, 450]], ['grip-release', 'KeyG', false, [250, 450]]]
          : [['act', 'Space', true, [300, 500]], ['advance', 'KeyW', true, [100, 250]], ['reverse', 'KeyS', true, [250, 450]],
            ['cease-advance', 'KeyW', false, [1, 3]], ['cease-reverse', 'KeyS', false, [150, 300]], ['cease-act', 'Space', false, [100, 250]]];
        const schedule = liveRender.trialSchedule(trials, cycle, trialSeed);
        run.trials = {cycles: trials, seed: trialSeed, schedule: schedule.map(({name, waitMs}) => ({name, waitMs}))};
        await send('dispatchMouseEvent', {type: 'mouseMoved', x: p.x, y: p.y});
        const loops0 = report.loops.length;
        if (cpuProfile) await startCpuProfile();
        // --frames: a RECORDED run (stills every --frame-ms during the trials); its timings include capture.
        let filming = !!frames;
        const trialFilm = frames ? film(kind, crop, () => filming) : null;
        try {
          for (const step of schedule) {
            await delay(step.waitMs);
            if (step.code === 'wheel') await dispatch({name: step.name, type: 'wheel', x: p.x}, 'dispatchMouseEvent',
              {type: 'mouseWheel', x: p.x, y: p.y, deltaX: 0, deltaY: step.down});
            else await keyEvent(step.name, step.code, step.down);
          }
        } finally {
          for (const code of kind === 'grip' ? ['KeyG'] : ['KeyW', 'KeyS', 'Space']) await keyEvent('final-' + code, code, false).catch(() => {});
          filming = false;
          if (trialFilm) await trialFilm;
        }
        await wait(async () => report.loops.length > loops0 && await js(`document.querySelector('[aria-label="Live manipulation"]')?.dataset.steerRunning==='off'`),
          'trial loops ended', 30000);
        if (cpuProfile) run.cpuProfile = await saveCpuProfile('trials-' + kind);
        const id = report.loops.at(-1).stateId;
        run.finalStateShown = id ? await ready(id, 15000).then(() => true, () => false) : false;
        run.final = await snapshot();
        run.liveRender = await liveRenderSummary();
        run.effect = {removedSubSamples: recordedDifference(run.final.recorded?.subSamples, run.initial.recorded?.subSamples),
          removedCells: recordedDifference(run.final.recorded?.cells, run.initial.recorded?.cells)};
        persist();
        await press('Put down instrument');
        return run;
      }
      const mark = report.loops.length;
      let recording = captureGesture;
      const filmRun = captureGesture ? film(kind, crop, () => recording) : null;
      let profiling = false;
      try {
        if (cpuProfile) {
          await wc.debugger.sendCommand('Performance.enable');
          const {metrics} = await wc.debugger.sendCommand('Performance.getMetrics');
          // CDP sample times use monotonic microseconds. DOM event timestamps
          // in this receipt are milliseconds since the renderer's navigation.
          run.profileNavigationStartS = metrics.find(metric => metric.name === 'NavigationStart')?.value;
          await startCpuProfile();
          profiling = true;
        }
        await send('dispatchMouseEvent', {type: 'mouseMoved', x: p.x, y: p.y});
        if (kind === 'grip') {
          const held = () => js(`window.liveLoopEvents.filter(e=>e.type==='state'&&e.grip?.active&&e.grip.cells.length>0&&
            (${q(heldSourceCell)}===null||e.grip.cells.includes(${q(heldSourceCell)})))`);
          await keyEvent('grip-activate', 'KeyG', true);
          try {
            const acquired = await wait(async () => (await held()).length > 0, 'held suction tissue', 10000).then(() => true, () => false);
            if (acquired) {
              const before = (await held()).at(-1);
              if (frames || stills) run.acquiredStill = await operativeCapture('grip-acquired.png', crop);
              let moved;
              const wheel = name => dispatch({name, type: 'wheel', x: p.x}, 'dispatchMouseEvent',
                {type: 'mouseWheel', x: p.x, y: p.y, deltaX: 0, deltaY: 120});
              if (withdrawNotches === 1) {
                await wheel('reverse');
                await wait(async () => (moved = (await held()).find(e => e.quantum > before.quantum && e.operation === 'move' &&
                  (gripDisplacement(before.grip, e.grip, heldSourceCell)?.changeMm ?? 0) > 1e-4)), 'held-source displacement', 12000).catch(() => {});
              } else {
                const start = (await snapshot()).tools[slot];
                const [x, y, z, w] = start.quaternion;
                const shaft = [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)];
                run.withdrawal = {requestedNotches: withdrawNotches, reached: []};
                let afterQuantum = before.quantum;
                for (let notch = 1; notch <= withdrawNotches; notch++) {
                  const name = `grip-withdraw-${notch}`;
                  await wheel(name);
                  const owners = heldSourceCell === null ? before.grip.cells : [heldSourceCell];
                  const progress = {slot, start: start.position, shaft, loopId: before.loopId, afterQuantum, owners,
                    minimumMm: .25 * notch - .005};
                  let point;
                  const reached = await wait(async () => (point = await js(`(${fencedWithdrawal.toString()})(window.liveLoopEvents,
                    window.steeringEvidence.displayed,window.practicePerformance,${findCompletion.toString()},${q(progress)})`)),
                  `fenced grip withdrawal notch ${notch}`, 12000).then(() => true, () => false);
                  if (!reached) break;
                  moved = point.event;
                  afterQuantum = moved.quantum;
                  run.withdrawal.reached.push({name, stateId: moved.stateId, pulledMm: point.pulledMm, tool: point.tool});
                }
              }
              if ((frames || stills) && moved) {
                let settled = await ready(moved.stateId, 2000).then(() => true, () => false);
                if (!settled && withdrawNotches > 1) {
                  const afterQuantum = moved.quantum;
                  const endTool = run.withdrawal.reached.at(-1).tool;
                  // The held pose can accrue stationary world ticks before the worker and frame settle.
                  // Capture only a newer view carrying the same held source at the admitted end of the pull.
                  settled = await wait(async () => {
                    const shown = await snapshot();
                    if (shown.stateId !== shown.panelStateId || shown.deferredPending === '1' ||
                        JSON.stringify(shown.tools?.[slot]) !== JSON.stringify(endTool)) return false;
                    const state = (await held()).find(e => e.stateId === shown.stateId && e.quantum >= afterQuantum &&
                      e.grip.cells.some(cell => moved.grip.cells.includes(cell)));
                    if (!state) return false;
                    moved = state;
                    return true;
                  }, 'settled held pose', 2000).then(() => true, () => false);
                }
                if (settled) {
                  run.loadedStill = await operativeCapture('grip-loaded.png', crop);
                  if (stills) run.loadedApp = await operativeCapture('grip-loaded-app.png');
                }
              }
            }
          } finally {
            await keyEvent('grip-release', 'KeyG', false);
          }
        } else {
          await mouse('grab', 'mousePressed');
          await delay(75);
        }
        if (kind === 'cusa') {
          // Alternate small planar commands, then change from positioning to cutting while forward remains held.
          // The cut stays on the plan's shaft line. Reverse along the same axis with act released.
          for (const [i, dx] of [7, 0, 7, 0, 7, 0].entries()) {
            await mouse(`drag-${i + 1}`, 'mouseMoved', dx);
            await delay(275);
          }
          await keyEvent('advance', 'KeyW', true);
          await delay(plan.advanceMs ?? 260);
          await keyEvent('act', 'Space', true);
          await delay(plan.carveMs ?? 1550);
          await keyEvent('cease-act', 'Space', false);
          await keyEvent('cease-advance', 'KeyW', false);
          await keyEvent('reverse', 'KeyS', true);
          await delay(plan.reverseMs ?? 1100);
          await keyEvent('cease-reverse', 'KeyS', false);
        } else if (kind === 'suction') {
          await keyEvent('act', 'Space', true);
          await delay(plan.suction.durationMs ?? 1800);
          await keyEvent('cease-act', 'Space', false);
        }
        if (kind !== 'grip') await mouse('release', 'mouseReleased');
        await wait(() => report.loops.length > mark, 'steering loop result', 30000);
        const loops = report.loops.slice(mark);
        const id = loops.at(-1).stateId;
        const finalStateShown = id ? await ready(id, 15000).then(() => true, () => false) : false;
        run.finalStateShown = finalStateShown;
        if (profiling) {
          profiling = false;
          run.cpuProfile = await saveCpuProfile('steer-' + kind);
        }
        run.final = await snapshot();
        const evidence = await js(`(()=>{const trace=window.steeringEvidence;trace.stop();
          const {frames,fences,publications,gpuTimers}=window.practicePerformance;
          return {input:trace.input,displayed:trace.displayed,frames,fences,publications,gpuTimers,events:window.liveLoopEvents,deferred:window.deferredEvents};})()`);
        Object.assign(run, steeringMeasurements(run, loops, evidence, toRenderer));
        run.liveRender = await liveRenderSummary();
        if (!finalStateShown) (report.finalStateDropped ??= []).push({kind, finalStateId: id, displayed: run.final.stateId});
        console.log(kind, run.finalStateShown ? 'final shown' : 'final missing', run.physics.worldTicks, 'world ticks',
          run.shown.length, 'sent states', run.inputs.filter(r => r.inputToVisibleMs !== null).length, 'input samples',
          'subsamples', run.initial.recorded?.subSamples, '->', run.final.recorded?.subSamples);
      } finally {
        recording = false;
        if (profiling) run.cpuProfile = await saveCpuProfile('steer-' + kind);
        if (filmRun) await filmRun;
        persist();
      }
      if (frames || stills) run.after = await operativeCapture(`${kind}-after.png`, crop, wallProbe && kind === 'cusa');
      if (stills) {
        const appStill = await operativeCapture(`${kind}-app.png`);
        run.appStill = appStill;
      }
      await press('Put down instrument');
      await press('Jog and commit');
      return run;
    };
    // --scenario (live-scenario.cjs): one unrecorded free-manipulation session through the production controls.
    const runScenario = async ({aim, tools}) => {
      const sc = Object.assign(report.scenario, {segments: [], commits: [], gestures: [], stills: [], solver: [], captures: [], setup: null, completed: false});
      const stateSection = "document.querySelector('[aria-label=\"Current rehearsal state\"]')";
      const targetsNow = () => js(`JSON.parse((${stateSection})?.dataset.fieldTargets??'null')`);
      const integratedNow = () => js(`(()=>{const e=document.querySelector('[aria-label="Integrated configuration"]');return e?{status:JSON.parse(e.dataset.integratedStatus||'null'),
        running:e.dataset.integratedRunning,refusal:e.dataset.integratedRefusal?JSON.parse(e.dataset.integratedRefusal):null}:null})()`);
      const enabled = expr => js(`!!(${expr}) && !(${expr}).matches(':disabled')`);
      const rendererNow = () => js('performance.now()');
      const deadline = Date.now() + (scenarioSeconds * 4 + 900) * 1000;
      const inTime = () => { if (Date.now() > deadline) throw Error('SCENARIO_DEADLINE: the session exceeded its wall bound'); };
      // A tolerant number entry: the production field, its value read back (recorded, not asserted).
      const setNumber = async (label, value) => {
        const expr = byName(label);
        if (!await js(`!!(${expr})`)) return false;
        await click(await point(expr)); await js(`(${expr}).select()`);
        await send('insertText', {text: String(+value.toFixed(6))}); await key('Tab', 'Tab', 9);
        return Math.abs(Number(await js(`(${expr}).value`)) - value) < 1e-3;
      };
      // One committed production control (one recorded engine action); a refusal is recorded, never retried.
      const commit = async (kind, label, prepare, {physical = true} = {}) => {
        inTime();
        if (prepare) await prepare();
        const expr = byName(label);
        const row = {kind, label, physical, segment: sc.current ?? null};
        if (!await enabled(expr)) { Object.assign(row, {status: 'unavailable', reason: 'control unavailable in this state'}); sc.commits.push(row); return row; }
        const p = await point(expr);
        await js(`window.practicePerformance.input={expected:'click',label:${q(label)}};null`);
        const mark = receipts.length;
        await click(p);
        await wait(() => receipts.slice(mark).some(r => r.command === 'step'), label + ' response', 300000);
        const receipt = receipts.slice(mark).find(r => r.command === 'step');
        const input = await js('window.practicePerformance.input?.trusted');
        Object.assign(row, {status: receipt.status, reason: receipt.reason, stateId: receipt.stateId, inputAt: input?.at ?? null,
          bridgeMs: receipt.received - receipt.started, startedRenderer: toRenderer(receipt.started), receivedRenderer: toRenderer(receipt.received),
          eventKinds: receipt.eventKinds});
        if (receipt.status !== 'rejected' && input) {
          const done = await completion(input, receipt.stateId, receipt.caseHash).catch(() => null);
          row.inputToVisibleMs = done ? done.fence.at - input.at : null;
          await ready(receipt.stateId, 60000).catch(() => { row.notSettled = true; });
        }
        sc.commits.push(row); persist();
        console.log('scenario', sc.current, kind, row.status, row.reason ?? '', Math.round(row.inputToVisibleMs ?? -1), 'ms');
        return row;
      };
      const hand = async slot => { await press(slot + ' hand'); await until(`[...document.querySelectorAll('.surgical-slots button')].some(b=>b.getAttribute('aria-pressed')==='true'&&b.querySelector('strong')?.textContent.trim()===${q(slot + ' hand')})`, 10000); };
      const handState = async slot => (await targetsNow())?.hands?.[slot] ?? null;
      const jogMode = async () => { if (await js(`!!(${byName('Jog and commit')})`)) await press('Jog and commit'); };
      const withdraw = async slot => {
        await hand(slot); await jogMode();
        let state = await handState(slot);
        if (state?.active) await commit('deactivate', 'Deactivate tool', () => setNumber('Action duration', .1), {physical: false});
        if ((await handState(slot))?.held) await commit('release', 'Release tool', () => setNumber('Action duration', .1));
        state = await handState(slot);
        if (!state?.inserted) return null;
        return commit('withdraw', 'Withdraw tool', () => setNumber('Action duration', 3));
      };
      const exchange = async (slot, instrument) => {
        await hand(slot); await jogMode();
        if (!instrument || (await handState(slot))?.instrument === instrument) return true;
        if (!await enabled(byName('Practice instrument'))) {
          sc.commits.push({kind: 'exchange', instrument, status: 'unavailable', reason: 'exchange control disabled', physical: false, segment: sc.current});
          return false;
        }
        const mark = receipts.length;
        await choose('Practice instrument', instrument);
        await wait(() => receipts.slice(mark).some(r => r.command === 'step'), 'exchange response', 120000);
        const receipt = receipts.slice(mark).find(r => r.command === 'step');
        sc.commits.push({kind: 'exchange', label: 'Practice instrument', instrument, status: receipt.status, reason: receipt.reason, physical: false, segment: sc.current,
          startedRenderer: toRenderer(receipt.started), receivedRenderer: toRenderer(receipt.received)});
        if (receipt.status !== 'rejected') await ready(receipt.stateId, 60000).catch(() => {});
        return receipt.status !== 'rejected';
      };
      // Place on the shaft line of `site` at the exterior depth, then a checked committed move to the site.
      const approach = async (slot, site) => {
        await hand(slot); await jogMode();
        const t = sc.targets, euler = scenarioLib.eulerXYZDegrees(site.quaternion), axis = scenarioLib.shaft(site.quaternion);
        const state = await handState(slot);
        const accepted = (await tools())[slot];
        if (state?.inserted && accepted && Math.hypot(...accepted.position.map((v, i) => v - site.position[i])) < .01) return {status: 'at site'};
        if (!state?.inserted) {
          const place = site.position.map((v, i) => v - axis[i] * t.exteriorDepthMm);
          // The engine refuses one path segment over 250 mm (PATH_TOO_LONG): a hand withdrawn far away is brought
          // in by placements of at most 200 mm, each a recorded action outside the head.
          const placeAt = (kind, at) => commit(kind, 'Place tool', async () => {
            await setNumber('Tool pitch', euler[0]); await setNumber('Tool yaw', euler[1]); await setNumber('Tool roll', euler[2]);
            for (const [i, axisName] of ['R', 'A', 'S'].entries()) await setNumber('Tool position ' + axisName, at[i]);
            await setNumber('Action duration', .1);
          });
          for (let hop = 0; hop < 8; hop++) {
            const from = (await tools())[slot]?.position;
            const gap = from ? Math.hypot(...place.map((v, i) => v - from[i])) : 0;
            if (gap <= 200) break;
            const transit = await placeAt('place-transit', from.map((v, i) => v + (place[i] - v) * 200 / gap));
            if (transit.status === 'rejected' || transit.status === 'unavailable') return transit;
          }
          const placed = await placeAt('place', place);
          if (placed.status === 'rejected' || placed.status === 'unavailable') return placed;
        }
        return commit('move', 'Move tool', async () => {
          for (const [i, axisName] of ['R', 'A', 'S'].entries()) await setNumber('Tool position ' + axisName, site.position[i]);
          await setNumber('Action duration', Math.min(30, Math.max(1, t.exteriorDepthMm / 10)));
        });
      };
      const refused = row => !row || row.status === 'rejected' || row.status === 'unavailable';
      // An approach that the engine stopped short (status partial, e.g. a tool collision) did not reach its site.
      const short = row => refused(row) || row.status === 'partial';
      // The second hand: entry poses that diverge from the first instrument's shaft (live-scenario.helperCandidates),
      // tried in order; each refusal is recorded with the engine's reason and the next entry is tried. `standBackMm`
      // stops the tip short of the site along its own shaft.
      const approachCandidates = async (slot, candidates, {standBackMm = 0, limit = 8} = {}) => {
        const attempts = [];
        for (const c of candidates.slice(0, limit)) {
          const site = {position: c.position.map((v, i) => v - c.axis[i] * standBackMm), quaternion: c.quaternion};
          const commits0 = sc.commits.length;
          const result = await approach(slot, site);
          const refusal = sc.commits.slice(commits0).find(r => short(r));
          attempts.push({tiltDeg: c.tiltDeg, azimuthDeg: c.azimuthDeg, status: short(result) || refusal ? 'refused' : 'reached',
            reason: refusal ? `${refusal.kind} ${refusal.status}: ${refusal.reason}` : null,
            engineSeconds: sc.commits.slice(commits0).reduce((a, r) => a + (r.bridgeMs ?? 0), 0) / 1000});
          if (!short(result) && !refusal) return {reached: c, site, attempts};
          if ((await handState(slot))?.inserted) await withdraw(slot);
        }
        return {reached: null, attempts};
      };
      const cutterPose = async () => {
        const now = (await tools())[derived.cutter];
        return now?.inserted ? now : {position: derived.siteA.position, quaternion: derived.siteA.quaternion};
      };
      const refusalText = attempts => [...new Set(attempts.map(a => a.reason))].join('; ') || 'no entry tried';
      const cusaSettings = async irrigate => {
        // The run 8 CUSA settings (amplitude 1, vacuum 0.5, duty 1); irrigation 2 mL/min when the segment irrigates.
        await setNumber('CUSA amplitude fraction', 1); await setNumber('CUSA vacuum fraction', .5);
        await setNumber('CUSA irrigation · mL/min', irrigate ? 2 : 0); await setNumber('CUSA duty fraction', 1);
      };
      const keyCodes = {KeyW: ['w', 87], KeyS: ['s', 83], Space: [' ', 32], ArrowLeft: ['ArrowLeft', 37], ArrowRight: ['ArrowRight', 39]};
      const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
        windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1]});
      // One live gesture: take the instrument, the seeded key schedule, put it down. Loops end on release.
      const gesture = async (name, slot, ms, act, seed, irrigate = false) => {
        inTime();
        await hand(slot);
        if (await js(`!!(${byName('Live manipulation')})`)) await press('Live manipulation');
        else return sc.gestures.push({name, slot, skipped: 'live manipulation unavailable'});
        await press('Take instrument');
        const section = "document.querySelector('[aria-label=\"Live manipulation\"]')";
        await until(`(${section})?.dataset.steerEngaged==='on'`, 10000);
        const pad = await point('document.querySelector(\'[aria-label="Manipulation pad"]\')');
        await send('dispatchMouseEvent', {type: 'mouseMoved', x: pad.x, y: pad.y});
        const loops0 = report.loops.length, schedule = scenarioLib.gestureSchedule(ms, {act, seed});
        const profiling = cpuProfile && name === profileGesture;
        // The renderer CPU profile of one gesture; its clock is aligned to performance.now() at the start.
        if (profiling) { await startCpuProfile(); sc.profile = {gesture: name, startedRenderer: await rendererNow()}; }
        const row = {name, slot, act, irrigate, scheduled: schedule.length, start: await rendererNow(), segment: sc.current};
        const down = new Set();
        try {
          for (const step of schedule) {
            await delay(step.waitMs);
            if (!step.code || !keyCodes[step.code]) continue;
            await keyTo(step.code, step.down);
            if (step.down) down.add(step.code); else down.delete(step.code);
          }
        } finally {
          for (const code of [...down, 'Space', 'KeyW', 'KeyS']) await keyTo(code, false).catch(() => {});
        }
        await wait(async () => await js(`(${section})?.dataset.steerRunning==='off'`), name + ' loops ended', 30000).catch(() => { row.loopStillRunning = true; });
        row.end = await rendererNow();
        if (profiling) Object.assign(sc.profile, {stoppedRenderer: row.end, file: await saveCpuProfile('scenario-' + name)});
        row.loops = report.loops.slice(loops0).map(l => l.requestId);
        const id = report.loops.at(-1)?.stateId;
        if (report.loops.length > loops0 && id) row.finalStateShown = await ready(id, 15000).then(() => true, () => false);
        sc.gestures.push(row); persist();
        await press('Put down instrument');
        console.log('scenario gesture', name, slot, 'loops', row.loops.length, 'shown', row.finalStateShown);
        return row;
      };
      const takeStill = async (name, focus, fieldMm) => {
        if (!stills) return;
        const began = await rendererNow();
        const camera = await aim({focus, fieldMm, angle: 30, azimuth: 75});
        const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
        fs.mkdirSync(path.join(output, 'frames'), {recursive: true});
        const crop = {x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)};
        const row = await operativeCapture(`scenario-${name}.png`, crop);
        // Which drawn cavity wall is shown: the material-boundary band (materialBoundaryV1) or another wall path.
        row.drawnWalls = await js(`(()=>{const r=globalThis.rlFrozenRenderer;if(!r)return null;const out=[];r.scene.traverse(o=>{if(o.isMesh&&/cavity-wall|pial-patch/.test(o.name))
          out.push({name:o.name,visible:o.visible,materialBoundary:!!o.userData.materialBoundary,vertices:o.geometry?.attributes?.position?.count??0});});return out;})()`);
        sc.stills.push({name, camera, ...row});
        sc.captures.push([began, await rendererNow()]);
        await aim(sc.workCamera);
      };
      // Close-up through the renderer's own camera: moved along `dir` to `distance` from `target` (the microscope field
      // is clamped near 10 mm, so the field follows the distance and the fov). `hide`: 'instruments' takes every mesh of
      // an instrument (an `instrument:` group and all its descendants, so neither draws nor casts a shadow) off layer 0;
      // 'named' only the meshes whose own name starts with `instrument:` (unnamed handpiece parts stay and cast).
      const closeStill = async (name, target, dir, distance, hide) => {
        const began = await rendererNow();
        await js(`(()=>{const r=globalThis.rlFrozenRenderer,c=r.camera,t=${JSON.stringify(target)},d=${JSON.stringify(dir)},hide=${JSON.stringify(hide)};
          window.__stillHidden=[];const tool=o=>{for(let p=o;p;p=p.parent)if(/^instrument:/.test(p.name))return true;return false;};
          // hide: 'instruments' (by ancestry), 'named' (instrument:* meshes), or 'mesh:REGEX' (instruments and meshes whose name matches).
          const pick=hide&&hide.startsWith('mesh:')?new RegExp(hide.slice(5)):null;
          if(hide)r.scene.traverse(o=>{if(o.isMesh&&o.layers.isEnabled(0)&&(hide==='named'?/^instrument:/.test(o.name):pick?(tool(o)||pick.test(o.name)):tool(o))){o.layers.disable(0);window.__stillHidden.push(o);}});
          const n=Math.hypot(...d);r.controls.target.set(...t);c.position.set(t[0]+d[0]/n*${distance},t[1]+d[1]/n*${distance},t[2]+d[2]/n*${distance});
          c.lookAt(...t);c.updateMatrixWorld(true);r.controls.dispatchEvent({type:'change'});r.requestRender();})()`);
        await paintFrames(); await delay(400); await paintFrames();
        // Frame cost at this pose: GPU time (timer query) and CPU submission of 40 forced frames, and the lamp's shadow box.
        const cost = await js(`new Promise(done=>{const r=globalThis.rlFrozenRenderer,gpu=[],cpu=[],canvas=r.renderer.domElement;
          const g=e=>{if(Number.isFinite(e.detail?.milliseconds))gpu.push(e.detail.milliseconds);},f=e=>{if(Number.isFinite(e.detail?.cpuMs))cpu.push(e.detail.cpuMs);};
          canvas.addEventListener('anatomy-gpu-time',g);canvas.addEventListener('anatomy-frame',f);let n=0;
          const q=(v,p)=>{const s=[...v].sort((a,b)=>a-b);return s.length?Math.round(1000*s[Math.min(s.length-1,Math.floor(p*s.length))])/1000:null;};
          const tick=()=>{if(n++<40){r.requestRender();requestAnimationFrame(tick);return;}
            setTimeout(()=>{canvas.removeEventListener('anatomy-gpu-time',g);canvas.removeEventListener('anatomy-frame',f);
              const cam=r.operativeLight?.shadow?.camera;
              done({frames:n-1,gpuMs:{n:gpu.length,median:q(gpu,.5),p95:q(gpu,.95)},cpuMs:{n:cpu.length,median:q(cpu,.5),p95:q(cpu,.95)},
                shadow:cam?{extent:cam.right,far:cam.far,mapSize:r.operativeLight.shadow.mapSize.x,radius:r.operativeLight.shadow.radius,
                  texelMm:2*cam.right/r.operativeLight.shadow.mapSize.x,fit:r.shadowFit??null}:null});},500);};
          requestAnimationFrame(tick);})`).catch(e => ({error: String(e)}));
        const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
        fs.mkdirSync(path.join(output, 'frames'), {recursive: true});
        const crop = {x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)};
        const row = await operativeCapture(`scenario-${name}.png`, crop);
        row.view = await js(`(()=>{const r=globalThis.rlFrozenRenderer,c=r.camera,field=2*${distance}*Math.tan(c.fov*Math.PI/360);
          const casting=[];r.scene.traverse(o=>{if(o.isMesh&&o.castShadow&&o.layers.isEnabled(0)){let p=o;while(p&&!/^instrument:/.test(p.name))p=p.parent;if(p)casting.push(o.name||'(unnamed in '+p.name+')');}});
          for(const o of window.__stillHidden??[])o.layers.enable(0);const hidden=(window.__stillHidden??[]).length;window.__stillHidden=[];r.requestRender();
          return {position:c.position.toArray(),target:${JSON.stringify(target)},fov:c.fov,verticalFieldMm:field,hide:${JSON.stringify(hide)},hidden,
            instrumentShadowCasters:casting,shadowMap:r.renderer?.shadowMap?{enabled:r.renderer.shadowMap.enabled,type:r.renderer.shadowMap.type}:null};})()`);
        row.drawnWalls = await js(`(()=>{const r=globalThis.rlFrozenRenderer;const out=[];r.scene.traverse(o=>{if(o.isMesh&&/cavity-wall|pial-patch/.test(o.name))
          out.push({name:o.name,visible:o.visible,materialBoundary:!!o.userData.materialBoundary,vertices:o.geometry?.attributes?.position?.count??0});});return out;})()`);
        row.cost = cost;
        sc.stills.push({name, ...row});
        sc.captures.push([began, await rendererNow()]);
      };
      const paintFrames = () => js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
      // --- start: what the shown state carries, before any setup.
      const start = {targets: await targetsNow(), tools: await tools()};
      sc.start = start;
      assert(start.targets, 'The practice state publishes no field targets');
      const derived = sc.targets = scenarioLib.deriveTargets(start, {seed: trialSeed});
      sc.current = 'setup';
      if (configuration === 'integrated') {
        for (const slot of Object.keys(start.tools)) if (start.tools[slot]?.inserted) await withdraw(slot);
        await jogMode();
        const button = byName('Declare integrated configuration');
        const before = await integratedNow();
        sc.setup = {before};
        if (await enabled(button)) {
          const mark = receipts.length;
          await press('Declare integrated configuration');
          await wait(async () => (await integratedNow())?.running === 'off', 'integrated declarations', 600000);
          sc.setup.actions = receipts.slice(mark).filter(r => r.command === 'step').map(r => ({action: r.action, status: r.status, reason: r.reason, stateId: r.stateId}));
        } else sc.setup.unavailable = await js(`document.querySelector('[aria-label="Integrated configuration"]')?.innerText??null`);
        sc.setup.after = await integratedNow();
        await ready((await accepted()).stateId, 60000).catch(() => {});
        console.log('scenario integrated', JSON.stringify(sc.setup.after?.status?.items?.map(i => [i.item, i.state])), sc.setup.after?.refusal ?? '');
        persist();
      }
      // The exterior depth: how far back along the shaft the engine's withdrawal left the working instrument.
      const afterSetup = (await tools())[derived.cutter];
      derived.exteriorDepthMm = !afterSetup?.inserted && derived.inserted
        ? Math.max(10, derived.axis.reduce((a, c, i) => a + c * (derived.siteA.position[i] - afterSetup.position[i]), 0)) : 60;
      // The microscope on site A through the production focus controls (the field being worked is what is drawn).
      sc.workCamera = {focus: derived.siteA.position, fieldMm: 24, angle: 30, azimuth: 75};
      sc.camera = await aim(sc.workCamera);
      // --- the measured session.
      await js(`(()=>{const e=${stateSection};window.scenarioSolver=[];const push=()=>{const v=e?.dataset.engineSolver;if(!v||v==='null')return;
        const r=JSON.parse(v);if(window.scenarioSolver.at(-1)?.stateId!==r.stateId)window.scenarioSolver.push({at:performance.now(),...r});};
        push();new MutationObserver(push).observe(e,{attributes:true,attributeFilter:['data-engine-solver']});})()`);
      const traceStart = await js(`(${liveRender.resetLiveRenderTrace.toString()})()`);
      const memory = [liveRender.sampleMemory(app, sidecar.pids())];
      // What the session accumulates, sampled with the memory (main epoch): recorded position and history of the shown
      // state, live loops and their quanta, live states received by the renderer, committed actions.
      const counters = [];
      const loopMark = report.loops.length, commitMark = () => sc.commits.length;
      const sampleCounters = async () => {
        const at = wall();
        const row = await js(`(()=>{const p=document.querySelector('.surgical-panel');const t=JSON.parse((${stateSection})?.dataset.fieldTargets??'null');
          return {position:Number(p?.dataset.recordedPosition),historyLength:t?.historyLength??null,shownStates:window.liveRenderTrace?.states?.length??null}})()`).catch(() => null);
        if (!row) return;
        const loops = report.loops.slice(loopMark);
        counters.push({at, ...row, loops: loops.length, quanta: loops.reduce((a, l) => a + (l.quanta?.length ?? 0), 0), commits: commitMark()});
      };
      await sampleCounters();
      // Physical footprint of the sidecar (what macOS charges the process: dirty plus compressed pages), beside its RSS.
      const sampleFootprint = async () => {
        const values = await readFootprints(sidecar.pids());
        if (values.length && !values.includes(null)) memory.push({at: wall(), sidecarFootprint: Math.round(values.reduce((a, v) => a + v.mib, 0) * 100) / 100});
      };
      let footprintBusy = false;
      const memoryTimer = setInterval(() => {
        memory.push(liveRender.sampleMemory(app, sidecar.pids())); void sampleCounters();
        if (!footprintBusy) { footprintBusy = true; void sampleFootprint().finally(() => { footprintBusy = false; }); }
      }, 1000);
      const sessionStart = await rendererNow();
      const clockStart = (await targetsNow())?.elapsedSeconds ?? null;
      let seed = trialSeed, idleProbe = null;
      // The deepest point the cutter reached in the cut gestures (its accepted tips along its own shaft).
      derived.worked = [...derived.siteA.position];
      const updateWorked = gestureRow => {
        const ids = new Set(gestureRow?.loops ?? []), axis = derived.axis;
        for (const l of report.loops) if (ids.has(l.requestId)) for (const qq of l.quanta ?? []) {
          if (!qq.acceptedTipRasMm || qq.status === 'rejected') continue;
          const ahead = qq.acceptedTipRasMm.reduce((a, v, i) => a + (v - derived.worked[i]) * axis[i], 0);
          if (ahead > 0) derived.worked = [...qq.acceptedTipRasMm];
        }
      };
      const instrumentFor = (targets, ids, effects) => targets?.instruments?.find(t => ids.includes(t.id))?.id
        ?? targets?.instruments?.find(t => effects.includes(t.effect))?.id ?? null;
      // The source scene's asynchronous display work (material band and field-wall worker requests and their
      // outcome, band-wall poses), drained from each frame record; renderer performance.now() times.
      await js(`(()=>{const log=window.__rlSourceAsync=[];document.addEventListener('anatomy-frame',e=>{const a=e.detail?.sourceAsync;
        if(a)for(const x of a)log.push({...x,frameSerial:e.detail.serial,frameAt:e.detail.at});},true);return true;})()`);
      try {
        const plan = scenarioLib.scenarioPlan(scenarioSeconds);
        for (const segment of planUntil ? plan.slice(0, plan.findIndex(r => r.name === planUntil) + 1 || plan.length) : plan) {
          inTime();
          sc.current = segment.name;
          const slot = segment.hand === 'cutter' ? derived.cutter : segment.hand === 'helper' ? derived.helper : null;
          const row = {name: segment.name, kind: segment.kind, slot, start: await rendererNow()};
          sc.segments.push(row);
          if (segment.hand && !slot) { row.skipped = 'this case has one hand'; continue; }
          const now = await targetsNow();
          if (segment.kind === 'approach') {
            if (!await exchange(slot, derived.cutterInstrument)) { row.skipped = 'instrument exchange refused'; continue; }
            row.result = (await approach(slot, derived[segment.site]))?.status;
            if (refused({status: row.result})) row.skipped = 'approach refused: ' + sc.commits.at(-1)?.reason;
            if (segment.name === 'approach-b') await takeStill('cusa-tip', derived.siteB.position, 12);
            if (segment.name === 'approach-b' && siteBCut && !row.skipped) {
              // Explicit committed applies along the shaft from the approach pose: the same count under every law, so the
              // tool line, and the targets on it, are the same world points; where the material starts differs by law.
              const axisB = scenarioLib.shaft(derived.siteB.quaternion), origin = (await tools())[slot]?.position ?? derived.siteB.position;
              await cusaSettings(false);
              if (!(await handState(slot))?.active) await commit('activate', 'Activate tool', () => setNumber('Action duration', .1), {physical: false});
              sc.siteBCut = {axis: axisB, origin, applies: siteBApplies, rows: []};
              for (let k = 1; k <= siteBApplies; k++) {
                const at = origin.map((v, i) => v + axisB[i] * .25 * k), mark = receipts.length;
                const done = await commit('apply', 'Apply tool', async () => {
                  for (const [i, axisName] of ['R', 'A', 'S'].entries()) await setNumber('Tool position ' + axisName, at[i]);
                  await setNumber('Action duration', .5);
                });
                const receipt = receipts.slice(mark).find(r => r.command === 'step');
                sc.siteBCut.rows.push({k, status: done.status, reason: done.reason ?? null,
                  removalFieldRows: (receipt?.removalFieldRows ?? 0) + (receipt?.carved ?? []).reduce((x, y) => x + y, 0),
                  reached: (await tools())[slot]?.position ?? null});
                if (done.status === 'rejected' || done.status === 'unavailable') break;
              }
              sc.siteBCut.firstCarve = sc.siteBCut.rows.find(r => r.removalFieldRows > 0)?.k ?? null;
              const f = axisB, back = f.map(v => -v), side = [f[1], -f[0], 0], m = Math.hypot(...side) || 1;
              const oblique = back.map((v, i) => v + .7 * side[i] / m), steep = back.map((v, i) => v + .35 * side[i] / m);
              const on = depth => origin.map((v, i) => v + f[i] * depth);
              // Targets: the wall 1.25 mm above the deepest apply, the rim 2.75 mm above it.
              const wall = on(.25 * (siteBTargetApplies - 5)), rim = on(.25 * (siteBTargetApplies - 11));
              sc.siteBCut.targets = {wall, rim};
              for (const [label, target, dir, distance, hide] of [
                ['rim-close', rim, steep, 24, 'instruments'], ['wall-oblique', wall, oblique, 48, 'instruments'],
                ['down', wall, back, 48, 'instruments'], ['down-named-hidden', wall, back, 48, 'named'],
                ...(siteBDebug ? [['rim-close-no-wall', rim, steep, 24, 'mesh:^source-cavity-wall$'], ['rim-close-no-patch', rim, steep, 24, 'mesh:pial-patch'],
                  ['rim-close-wall-only', rim, steep, 24, 'mesh:^source-(surface|vessels)'], ['wall-oblique-wall-only', wall, oblique, 48, 'mesh:^source-(surface|vessels)']] : [])])
                await closeStill('site-b-' + label, target, dir, distance, hide).catch(e => console.log('still', e));
              if ((await handState(slot))?.active) await commit('deactivate', 'Deactivate tool', () => setNumber('Action duration', .1), {physical: false});
            }
          } else if (segment.kind === 'cut' || segment.kind === 'sweep') {
            if (!(await handState(slot))?.inserted) { row.skipped = 'the instrument is not in the field'; continue; }
            await hand(slot); await jogMode(); await cusaSettings(!!segment.irrigate);
            const g = await gesture(segment.name, slot, segment.ms, segment.kind === 'cut', seed++, !!segment.irrigate);
            row.gesture = g.name; updateWorked(g);
            if (segment.name === 'cut-b-held') {
              const helper = (await targetsNow())?.hands?.[derived.helper];
              row.holdRetainedAfter = !!helper?.held; row.heldCellsAfter = helper?.heldCells ?? 0;
              await takeStill('hold', derived.worked, 20);
            }
          } else if (segment.kind === 'withdraw') {
            row.result = (await withdraw(slot))?.status ?? 'not inserted';
            // The engine's own exterior: how far back along the shaft the withdrawal left the instrument.
            const out = (await tools())[slot];
            const depth = out && !out.inserted ? derived.axis.reduce((a, c, i) => a + c * (derived.siteA.position[i] - out.position[i]), 0) : 0;
            if (depth > 10) derived.exteriorDepthMm = depth;
            if (segment.name === 'withdraw-a') await takeStill('cavity-wall', derived.siteA.position, 16);
          } else if (segment.kind === 'hold') {
            const instrument = instrumentFor(now, ['brain_retractor'], ['retract']) ?? instrumentFor(now, [], ['grasp']);
            if (!instrument) { row.skipped = 'no retract or grasp instrument in this case\'s catalogue'; continue; }
            if (!await exchange(slot, instrument)) { row.skipped = 'instrument exchange refused'; continue; }
            const entry = await approachCandidates(slot, scenarioLib.helperCandidates(await cutterPose(), {worked: derived.worked, seed: trialSeed}));
            row.attempts = entry.attempts;
            if (!entry.reached) { row.skipped = 'every entry refused: ' + refusalText(entry.attempts); continue; }
            row.entry = {tiltDeg: entry.reached.tiltDeg, azimuthDeg: entry.reached.azimuthDeg, position: entry.site.position};
            const label = now.instruments.find(t => t.id === instrument)?.effect === 'retract' ? 'Hold tissue' : 'Grasp tissue';
            const held = await commit('hold', label, () => setNumber('Action duration', .5));
            row.result = held.status;
            const helper = (await targetsNow())?.hands?.[slot];
            row.held = !!helper?.held; row.heldCells = helper?.heldCells ?? 0;
            if (refused(held)) row.skipped = 'hold refused: ' + held.reason;
          } else if (segment.kind === 'release') {
            const state = await handState(slot);
            if (state?.held) row.result = (await commit('release', 'Release tool', () => setNumber('Action duration', .1)))?.status;
            row.withdrawn = (await withdraw(slot))?.status ?? 'not inserted';
          } else if (segment.kind === 'injury') {
            // The engine's injury path: open the nearest uncut vessel lumen in reach with the case's scissors.
            row.lumenNear = now?.lumenNear ?? null;
            const vessel = now?.lumenNear?.[0];
            const scissors = instrumentFor(now, ['micro_scissors'], ['transect', 'sheet_cut']);
            if (!vessel) { row.skipped = now?.lumenNear ? 'no uncut vessel lumen within 15 mm of the working centre' : 'the case state has no vessel lumen record'; continue; }
            if (!scissors) { row.skipped = 'no scissors in this case\'s catalogue'; continue; }
            if (!await exchange(slot, scissors)) { row.skipped = 'instrument exchange refused'; continue; }
            const entry = await approachCandidates(slot, scenarioLib.helperCandidates(await cutterPose(), {site: vessel.pointRasMm, seed: trialSeed}), {standBackMm: 2});
            row.attempts = entry.attempts;
            if (!entry.reached) { row.skipped = `every entry to ${vessel.id} refused: ` + refusalText(entry.attempts); continue; }
            const cut = await commit('injury', 'Apply tool', async () => {
              await setNumber('Jaw opening · mm', .4);
              for (const [i, axisName] of ['R', 'A', 'S'].entries()) await setNumber('Tool position ' + axisName, vessel.pointRasMm[i]);
              await setNumber('Action duration', .3);
            });
            row.vessel = vessel.id; row.result = cut.status; row.events = cut.eventKinds;
            if (refused(cut)) row.skipped = `cutting ${vessel.id} refused: ${cut.reason}`;
            else if (!(cut.eventKinds ?? []).some(k => /transection|breach|wound/.test(k)))
              row.skipped = `the engine accepted the cut of ${vessel.id} but reported no lumen opening (events: ${(cut.eventKinds ?? []).join(', ') || 'none'})`;
            row.withdrawn = (await withdraw(slot))?.status;
          } else if (segment.kind === 'idle') {
            // Nothing held for idleMs: does the shown world change (clock, liquid, state) while no control is held?
            const before = await targetsNow(), receipts0 = receipts.length, loops0 = report.loops.length, t0 = await rendererNow();
            await delay(segment.idleMs);
            const after = await targetsNow();
            idleProbe = row.probe = {wallSeconds: ((await rendererNow()) - t0) / 1000, stateChanged: before?.stateId !== after?.stateId,
              advancedS: (after?.elapsedSeconds ?? NaN) - (before?.elapsedSeconds ?? NaN),
              fluidHeldMm3: [before?.fluidHeldMm3 ?? null, after?.fluidHeldMm3 ?? null],
              openWounds: [before?.bleeding?.length ?? null, after?.bleeding?.length ?? null],
              engineRequests: receipts.length - receipts0, liveLoops: report.loops.length - loops0};
          } else if (segment.kind === 'observe') {
            // Simulated time for the bleed to fill the cavity: the production 'Observe interval' control, 2 s each.
            const before = await targetsNow();
            row.fluidBeforeMm3 = before?.fluidHeldMm3 ?? null;
            const wounds = before?.bleeding ?? [], ooze = before?.oozeSourcesRasMm ?? [];
            if (!wounds.length && !ooze.length) { row.skipped = 'no open wound or ooze source after the injury: ' + (sc.segments.find(r => r.name === 'injury')?.skipped ?? 'none opened'); continue; }
            await hand(slot); await jogMode();
            for (let i = 0; i < 4; i++) {
              const observed = await commit('observe', 'Observe interval', () => setNumber('Action duration', 2), {physical: false});
              if (refused(observed)) { row.skipped = 'observe refused: ' + observed.reason; break; }
              if (((await targetsNow())?.pools ?? []).length && i >= 1) break;
            }
            const after = await targetsNow();
            row.fluidAfterMm3 = after?.fluidHeldMm3 ?? null; row.pools = (after?.pools ?? []).slice(0, 3);
            if (!row.skipped) row.bleeding = `${wounds.length} open wound(s) [${wounds.map(w => w.id).join(', ')}], ${ooze.length} ooze source(s); liquid held ${row.fluidBeforeMm3?.toFixed?.(2)} -> ${row.fluidAfterMm3?.toFixed?.(2)} mm³ over ${((after?.elapsedSeconds ?? NaN) - (before?.elapsedSeconds ?? NaN)).toFixed(1)} simulated s`;
            if (after?.pools?.[0]) await takeStill('liquid', after.pools[0].topRasMm, 16);
          } else if (segment.kind === 'suction') {
            const pool = now?.pools?.[0];
            if (!pool) { row.skipped = 'no pooled liquid in the shown state'; continue; }
            row.target = {position: pool.topRasMm, volumeMm3: pool.volumeMm3};
            const frazier = instrumentFor(now, ['frazier_suction'], ['suction']);
            if (!frazier || !await exchange(slot, frazier)) { row.skipped = 'no suction instrument or exchange refused'; continue; }
            await setNumber('Suction vacuum fraction', .5);
            const entry = await approachCandidates(slot, scenarioLib.helperCandidates(await cutterPose(), {site: pool.topRasMm, seed: trialSeed}), {standBackMm: 1});
            row.attempts = entry.attempts;
            if (!entry.reached) { row.skipped = 'every entry to the pool refused: ' + refusalText(entry.attempts); continue; }
            const before = (await targetsNow())?.fluidHeldMm3 ?? null;
            row.gesture = (await gesture(segment.name, slot, segment.ms, true, seed++)).name;
            const after = (await targetsNow())?.fluidHeldMm3 ?? null;
            row.fluidMm3 = [before, after];
            row.suctionedMm3 = before !== null && after !== null ? before - after : null;
            row.withdrawn = (await withdraw(slot))?.status;
          } else if (segment.kind === 'haemostasis') {
            const open = (now?.bleeding ?? []).filter(w => w.centroidRasMm).slice(0, 3);
            row.wounds = open;
            if (!open.length) { row.skipped = 'no open bleeding wound in the shown state'; continue; }
            const bipolar = instrumentFor(now, ['bipolar_forceps'], ['coagulate']);
            if (!bipolar || !await exchange(slot, bipolar)) { row.skipped = 'no coagulating instrument or exchange refused'; continue; }
            row.applied = [];
            for (const wound of open) {
              const entry = await approachCandidates(slot, scenarioLib.helperCandidates(await cutterPose(), {site: wound.centroidRasMm, seed: trialSeed}), {standBackMm: 1.5});
              if (!entry.reached) { row.applied.push({id: wound.id, refused: refusalText(entry.attempts)}); continue; }
              const sealed = await commit('haemostasis', 'Apply tool', async () => {
                await setNumber('Power · model units', 1); await setNumber('Jaw opening · mm', .12);
                for (const [i, axisName] of ['R', 'A', 'S'].entries()) await setNumber('Tool position ' + axisName, wound.centroidRasMm[i]);
                await setNumber('Action duration', 2.2);
              });
              row.applied.push({id: wound.id, status: sealed.status, reason: sealed.reason, events: sealed.eventKinds});
              await withdraw(slot);
            }
            const after = (await targetsNow())?.bleeding ?? [];
            row.sealed = open.filter(w => !after.some(a => a.id === w.id)).map(w => ({id: w.id, sealFraction: 'bleeding stopped'}))
              .concat(after.filter(a => open.some(w => w.id === a.id) && a.sealFraction > (open.find(w => w.id === a.id).sealFraction ?? 0))
                .map(a => ({id: a.id, sealFraction: a.sealFraction})));
            if (!row.sealed.length) row.skipped = 'the haemostasis actions sealed no wound: ' + row.applied.map(a => `${a.id} ${a.refused ?? a.status + (a.reason ? ' ' + a.reason : '')}`).join('; ');
          }
          row.end = await rendererNow();
          persist();
        }
        sc.completed = true;
      } catch (error) {
        sc.error = String(error.stack ?? error);
      } finally {
        clearInterval(memoryTimer);
        memory.push(liveRender.sampleMemory(app, sidecar.pids()));
        const sessionEnd = await rendererNow();
        const trace = await js(`(${liveRender.takeLiveRenderTrace.toString()})()`);
        sc.solver = await js('window.scenarioSolver??[]');
        fs.writeFileSync(path.join(output, `trace-scenario-${width}x${height}.json`), JSON.stringify({clockOffset: clock.offset, traceStart, memory, trace}) + '\n');
        const loops = report.loops.slice(loopMark);
        const refusals = [...loops.flatMap(l => [l.reason !== 'Hold released.' ? l.reason : null, l.outcome?.status === 'rejected' || l.outcome?.status === 'partial' ? l.outcome?.reason : null,
          ...(l.quanta ?? []).filter(qq => qq.status === 'rejected' || qq.stop).map(qq => qq.stop ?? 'rejected quantum')]),
          ...sc.commits.filter(c => c.status === 'rejected' || c.status === 'partial').map(c => `${c.kind}: ${c.reason}`)].filter(Boolean);
        const commits = sc.commits.map(c => ({...c, inputAt: c.inputAt ?? null}));
        sc.window = {start: sessionStart, end: sessionEnd, wallSeconds: (sessionEnd - sessionStart) / 1000};
        const clockEnd = (await targetsNow())?.elapsedSeconds ?? null;
        sc.counters = counters;
        sc.sourceAsync = await js('window.__rlSourceAsync ?? []');
        sc.metrics = scenarioLib.sessionMetrics({trace, loops, toRenderer, memory, commits, solver: sc.solver, refusals, captures: sc.captures, counters,
          clock: clockStart !== null && clockEnd !== null ? {startS: clockStart, endS: clockEnd, idleProbe} : null,
          gestures: sc.gestures.filter(g => g.start !== undefined), start: sessionStart, end: sessionEnd});
        sc.required = scenarioLib.requiredSegments(sc);
        sc.gates = scenarioLib.evaluateGates(sc.metrics);
        sc.final = {integrated: await integratedNow(), targets: await targetsNow(), labels: await js(`({stepping:document.querySelector('[aria-label="Stepping law"]')?.textContent,
          removal:document.querySelector('[aria-label="Removal model"]')?.textContent,fluidLaw:document.querySelector('[aria-label="Fluid law"]')?.textContent})`)};
        persist();
        for (const line of scenarioLib.gateText(sc.gates)) console.log('scenario gate', line);
        for (const r of sc.required) console.log('scenario required', r.exercised ? 'EXERCISED    ' : 'NOT EXERCISED', r.id, '-', r.evidence ?? r.reason);
        await scenarioVerification(sc);
        persist();
      }
    };
    // After the measured session: matched stills of the cavity under the reference (full) and the incremental band
    // build of the same held state at both window sizes (--band-ab), the recorded band inputs (--record-band), and
    // the stream-merged view against a full JSON reply of the same state (--stream-parity, last: it may reset the
    // sidecar's delta base).
    const scenarioVerification = async sc => {
      sc.bandBuild = bandBuild ?? 'incremental';
      if (bandAb) {
        sc.bandAb = [];
        for (const [w, h] of [[1440, 900], [1050, 720]]) {
          win.setContentSize(w, h); await until(`innerWidth===${w} && innerHeight===${h}`);
          await js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
          for (const mode of ['reference', 'incremental']) {
            await js(`localStorage.setItem('rl.materialBandBuild',${q(mode)});window.__rlBandRebuilt=null;
              document.addEventListener('rl-material-band-rebuilt',e=>{window.__rlBandRebuilt=e.detail;},{once:true});
              document.dispatchEvent(new CustomEvent('rl-rebuild-material-band'));null`);
            await until(`!!window.__rlBandRebuilt && document.querySelector('[data-accepted-tools]')?.dataset.deferredPending!=='1'`, 120000);
            const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
            await send('dispatchMouseEvent', {type: 'mouseMoved', x: 5, y: h - 5});
            await js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
            await delay(500);
            const crop = {x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)};
            const png = (await wc.capturePage(crop, {stayHidden: true, stayAwake: true})).toPNG();
            const file = `band-${mode}-${w}x${h}.png`;
            fs.writeFileSync(path.join(output, file), png);
            sc.bandAb.push({mode, size: [w, h], file, sha256: createHash('sha256').update(png).digest('hex'),
              stateId: (await snapshot()).stateId, band: await js('window.__rlBandRebuilt')});
          }
        }
        await js(`localStorage.removeItem('rl.materialBandBuild');null`);
        win.setContentSize(width, height); await until(`innerWidth===${width} && innerHeight===${height}`);
      }
      if (recordBand) {
        const text = await js(`(()=>{const r=window.__rlMaterialBandRecord;if(!r)return null;
          const b64=a=>{const u=new Uint8Array(a.buffer,a.byteOffset,a.byteLength);let s='';for(let i=0;i<u.length;i+=32768)s+=String.fromCharCode.apply(null,u.subarray(i,i+32768));return btoa(s);};
          const i=r.init,key=row=>JSON.stringify(row);let held=new Map();
          const requests=r.requests.map(q=>{const next=new Map(q.rows.map(row=>[row[0],key(row)]));
            const set=q.rows.filter(row=>held.get(row[0])!==next.get(row[0])),drop=[...held.keys()].filter(c=>!next.has(c));held=next;
            return {digest:q.digest,quantumMm:q.quantumMm,law:q.law,stateId:q.stateId,at:q.at,rows:q.rows.length,set,drop};});
          return JSON.stringify({schema:'resectionlab.material-band-record.v1',init:{...i,labels:b64(i.labels),
            pial:i.pial&&{positions:b64(i.pial.positions),normals:b64(i.pial.normals),triangles:b64(i.pial.triangles)}},requests});})()`);
        if (text) fs.writeFileSync(path.join(output, 'band-record.json'), text);
        sc.bandRecord = text ? {file: 'band-record.json', bytes: text.length} : {missing: 'no band was created after the recording flag was set'};
      }
      if (streamParity) {
        sc.streamParity = await js(`new Promise(resolve=>{document.addEventListener('rl-stream-parity-result',e=>resolve(e.detail),{once:true});
          document.dispatchEvent(new CustomEvent('rl-stream-parity'));})`);
        const differing = Object.entries(sc.streamParity.fields ?? {}).filter(([, f]) => !f.equal).map(([name]) => name);
        console.log('stream parity', sc.streamParity.status, sc.streamParity.heldStateId, 'differing fields:', differing.join(', ') || 'none');
      }
    };
    try {
      if (wallProbe || (scenario && (stills || siteBCut))) await js("document.documentElement.dataset.frozenState='live-wall-probe';null");
      wc.setBackgroundThrottling(false); wc.debugger.attach('1.3');
      await wc.debugger.sendCommand('Emulation.setFocusEmulationEnabled', {enabled: true});
      const ratio = shown ? await js('window.devicePixelRatio') : +(option('--pixel-ratio') ?? 1);   // 2 draws as a Retina screen does
      if (await js('window.devicePixelRatio') !== ratio) {
        await wc.debugger.sendCommand('Emulation.setDeviceMetricsOverride', {width: 0, height: 0, mobile: false, deviceScaleFactor: ratio});
        await until(`window.devicePixelRatio===${ratio}`);
      }
      win.setContentSize(width, height); await until(`innerWidth===${width} && innerHeight===${height}`);
      assert(shown || !win.isVisible());
      if (shown) {
        await wait(() => win.isVisible(), 'the window on the display', 30000);
        app.focus({steal: true}); win.moveTop(); win.focus();
        // The display's own cadence in this window, asked for before and after the session: a callback for each refresh would keep the card awake.
        const cadence = () => js(`new Promise(done=>{const at=[];const next=t=>{at.push(t);at.length<180?requestAnimationFrame(next):done((at.at(-1)-at[0])/(at.length-1))};requestAnimationFrame(next)})`);
        const {screen} = require('electron'), rows = [];
        report.shown = {displayHz: screen.getDisplayMatching(win.getBounds()).displayFrequency, pixelRatio: ratio, refreshMs: [await cadence()], rows, cadence};
        Object.defineProperty(report.shown, 'cadence', {enumerable: false});
        report.shown.timer = setInterval(() => rows.push([Date.now(), win.isVisible(), win.isFocused(), win.isMinimized()]), 1000);
        Object.defineProperty(report.shown, 'timer', {enumerable: false});
      }
      await js(`(${installPerformanceEvidence.toString()})()`);
      if (recordBand) await js(`localStorage.setItem('rl.materialBandRecord','on');null`);
      if (bandBuild === 'reference') await js(`localStorage.setItem('rl.materialBandBuild','reference');null`);
      else await js(`localStorage.removeItem('rl.materialBandBuild');null`);
      await js('window.practicePerformance.active=true');
      // The Sandbox episode starts by itself once the prepared state resumes: its record must be in the page first.
      if (sandboxMode) await js(require('./live-episode-session.cjs').installScript);
      await js(`(${liveRender.installLiveRenderTrace.toString()})()`);
      // Renderer side of each reply that took part in the live view delta: IPC receipt, merge, hand-over to the view.
      await js("window.viewDeltaEvents=[];document.addEventListener('surgical-view-delta',e=>window.viewDeltaEvents.push(e.detail));null");
      // The renderer's deferred admission tier: per drain, each covered state's pending window (VolumeRenderer).
      await js("window.deferredEvents=[];document.addEventListener('anatomy-deferred',e=>{window.deferredEvents.push(e.detail);if(window.deferredEvents.length>4000)window.deferredEvents.shift();});null");
      // Live loop events (use-surgical.ts): shown states, inputs and acknowledgements, renderer clock.
      await js(`window.liveLoopEvents=[];
        document.addEventListener('surgical-view-delta',e=>{
          if(e.detail.command==='liveLoop')window.liveLoopEvents.push({type:'state',...e.detail});
          else if(e.detail.command==='liveEndpointInspect')window.liveLoopEvents.push({type:'endpoint-inspect',...e.detail});
        });
        document.addEventListener('surgical-live-input',e=>window.liveLoopEvents.push({type:'input',...e.detail}));
        document.addEventListener('surgical-live-ack',e=>window.liveLoopEvents.push({type:'ack',...e.detail}));
        document.addEventListener('surgical-live-end',e=>window.liveLoopEvents.push({type:'end',...e.detail}));
        // The trusted release of a timed hold (both paths); the evidence module records presses only.
        document.addEventListener('pointerup',e=>{if(e.isTrusted)window.lastTrustedPointerUp=performance.now();},true);null`);
      clock = await alignRendererClock(js);
      assert(clock.valid, 'Renderer clock alignment failed');
      report.clock = {offset: clock.offset, maxErrorMs: clock.maxErrorMs};
      report.gpu = app.getGPUFeatureStatus();
      await until("!!document.querySelector('.rl-viewer canvas') && !document.querySelector('.viewer-loading')", 300000);
      const enterAt = wall();
      // --sandbox lands in the Sandbox at launch; everything else enters Rehearse from the rail. The words shown while the
      // prepared field opens are sampled, so a stretch with nothing to say would show.
      if (sandboxMode) await js(`(()=>{const seen=window.__openingSeen=[];const t0=performance.now();window.__openingTimer=setInterval(()=>{
        const e=document.querySelector('.sandbox-panel, .sandbox-empty');
        const text=[...(e?.querySelectorAll('[role=status]')??[])].map(n=>n.textContent.trim()).join(' | ').slice(0,120);
        if(seen.at(-1)?.text!==text)seen.push({atMs:Math.round(performance.now()-t0),text});},100);return true})()`);
      if (!sandboxMode) await press('Rehearse');
      // A prepared package resumes on entry. Other checkpoints and verified sources have explicit controls.
      const resumeLabel = 'Resume saved state for practice', verifiedLabel = 'Practice from this verified state';
      const prepared = sandboxMode ? `!!document.querySelector('.surgical-panel[data-sandbox] [aria-label="Sandbox controls"]')`
        : `document.querySelector('.surgical-panel .rehearsal-state strong')?.textContent==='Prepared field' && !!document.querySelector('[data-practice-episode]')`;
      await until(`(${prepared}) || !!(${byName(resumeLabel)}) || (!!(${byName(verifiedLabel)}) && !(${byName(verifiedLabel)}).disabled)`, 300000);
      const automatic = await js(prepared);
      const resumeButton = automatic || await js(`!!(${byName(resumeLabel)})`) ? resumeLabel : verifiedLabel;
      const startCommand = resumeButton === resumeLabel ? 'resumeSavedState' : 'practice';
      let resumeAt = enterAt;
      if (automatic) {
        assert((episodeMode || sandboxMode) && configuration === 'current' && !removalField && !fluidLaw,
          'Prepared fields run with their saved declarations in episode mode');
      } else {
        await choose('Practice stepping law', stepping);
        if (configuration !== 'current') assert.equal(await choose('Practice configuration', configuration), configuration);
        if (removalField) { await press('Practice removal field'); await until(`(${byName('Practice removal field')}).checked`); }
        if (fluidLaw) { await press('Practice fluid law 2'); await until(`(${byName('Practice fluid law 2')}).checked`); }
        resumeAt = wall();
        await press(resumeButton);
      }
      await wait(() => {
        const row = report.ipc.find(r => r.command === startCommand);
        if (row?.error) throw Error(row.error);
        return !!row?.stateId;
      }, 'editable practice state', 300000);
      const resumed = report.ipc.find(r => r.command === startCommand);
      if (automatic) assert(resumed.steppingRevision === 3 && resumed.worldClockHz === 40,
        'Prepared episode must have saved revision 3 at 40 Hz');
      report.provenance = startCommand === 'practice' ? 'Practice from a verified state' : 'Resumed from a saved state, not replay-verified';
      report.resume = {automatic, bridgeMs: resumed.received - resumed.started, clickToResponseMs: resumed.received - resumeAt,
        position: resumed.position, stateId: resumed.stateId, stepping: resumed.stepping};
      // A Sandbox episode starts by itself, so the resumed state is shown only briefly: it is ready when the episode runs.
      if (!sandboxMode) await ready(resumed.stateId);
      else await until("document.querySelector('[aria-label=\"Sandbox controls\"]')?.dataset.sandboxRun==='running'", 300000);
      report.resume.clickToVisibleMs = wall() - resumeAt;
      if (sandboxMode) report.sandboxOpening = await js('(()=>{clearInterval(window.__openingTimer);return window.__openingSeen})()');
      if (sandboxMode) report.launchToRunningS = (wall() - performance.timeOrigin) / 1000;
      console.log('saved state', report.resume.position, 'admitted in', Math.round(report.resume.clickToVisibleMs), 'ms');
      persist();
      report.labels = await js(`({stepping:document.querySelector('[aria-label="Stepping law"]')?.textContent,
        removal:document.querySelector('[aria-label="Removal model"]')?.textContent,
        fluidLaw:document.querySelector('[aria-label="Fluid law"]')?.textContent,
        resumed:document.querySelector('[aria-label="Saved state resume"]')?.textContent})`);
      const surgeon = "document.querySelector('[aria-label=\"Surgeon microscope view\"]')?.dataset.operativeView==='surgeon'";
      if (!await js(surgeon)) await press('Surgeon / Microscope');
      await until(surgeon, 60000);
      if (!sandboxMode) await ready((await accepted()).stateId);
      await wait(() => report.sourceSurfaces?.status, 'source-surface reply', 180000);
      report.scene = report.sourceSurfaces.status === 'available' ? 'source surfaces' : '1 mm engine-cell fallback';
      assert(allowFallback || report.sourceSurfaces.status === 'available',
        'Source surfaces unavailable (' + report.sourceSurfaces.code + '); set RESSECTIONLAB_SOURCE_SURFACE_DIRS or pass --allow-fallback');
      if (report.sourceSurfaces.status !== 'available')
        await until("!!document.querySelector('[data-source-surfaces=unavailable]')", 30000);
      if (!sandboxMode) await ready((await accepted()).stateId);
      await delay(1500);
      // The warm-only refusal leaves an app error notice over the field; dismiss it with its own control.
      if (await js(`!!(${byName('Dismiss error')})`)) await press('Dismiss error');
      if (cavityCamera) {
        // The cavity of the late real-head state, seen down the exterior direction (the frozen-studio top look).
        const setv = (name, value) => js(`(()=>{const el=document.querySelector(${q('[aria-label="' + name + '"]')});if(!el)throw Error('Missing '+${q(name)});
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,${q(String(value))});
          el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));})()`);
        const paint = () => js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
        await setv('Viewing angle', 0); await setv('Angle direction', 45); await setv('Working distance', 160); await setv('Field / magnification', 34);
        for (const [i, axis] of ['R', 'A', 'S'].entries()) { await setv('Microscope focus ' + axis, [30.14, 37.41, 27.8][i]); await paint(); }
        await js(`(()=>{const b=[...document.querySelectorAll('button')].find(el=>el.textContent.trim()==='Apply microscope focus'||el.getAttribute('aria-label')==='Apply microscope focus');if(!b)throw Error('Missing focus control');b.click();})()`);
        // Tilted 35 degrees (azimuth 75), as the frozen-studio tilt look: the CUSA enters near the exterior
        // direction, so straight down the axis its handpiece fills the field.
        await setv('Angle direction', 75); await paint();
        for (let a = 1; a <= 35; a++) { await setv('Viewing angle', a); await paint(); }
        await paint(); await delay(500);
        report.camera = await js(`JSON.parse(document.querySelector('[data-accepted-tools]').dataset.opticalCamera??'null')`);
      }
      if (stills) {
        const image = await wc.capturePage(undefined, {stayHidden: true, stayAwake: true});
        fs.writeFileSync(path.join(output, `app-${stepping}-${width}x${height}.png`), image.toPNG());
        await still('before');
      }
      const setv = (name, value) => js(`(()=>{const el=document.querySelector(${q('[aria-label="' + name + '"]')});if(!el)throw Error('Missing '+${q(name)});
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,${q(String(value))});
        el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));})()`);
      const paint = () => js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
      // The microscope focused on a point with a field, tilted ANGLE degrees toward AZIMUTH (production controls).
      const aim = async ({focus, fieldMm, angle = 30, azimuth = 75}) => {
        await setv('Viewing angle', 0); await setv('Angle direction', 45); await setv('Working distance', 160); await setv('Field / magnification', fieldMm);
        for (const [i, axis] of ['R', 'A', 'S'].entries()) { await setv('Microscope focus ' + axis, focus[i]); await paint(); }
        await js(`(()=>{const b=[...document.querySelectorAll('button')].find(el=>el.textContent.trim()==='Apply microscope focus'||el.getAttribute('aria-label')==='Apply microscope focus');if(!b)throw Error('Missing focus control');b.click();})()`);
        await setv('Angle direction', azimuth); await paint();
        for (let a = 1; a <= Math.abs(angle); a++) { await setv('Viewing angle', a * Math.sign(angle)); await paint(); }
        await paint(); await delay(500);
        return js(`JSON.parse(document.querySelector('[data-accepted-tools]').dataset.opticalCamera??'null')`);
      };
      const paneShot = async file => {
        if (continuous && !frames && !stills) return;
        const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
        await js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))'); await delay(300);
        fs.mkdirSync(path.join(output, 'frames'), {recursive: true});
        const crop = {x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)};
        (report.planStills ??= []).push(await operativeCapture(file, crop, wallProbe));
      };
      const tools = () => js(`JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.acceptedTools??'{}')`);
      if (sandboxMode) {
        const suffix = width + 'x' + height;
        // Stills of one moment: the whole window (panel and field) and the operative field alone.
        const shot = async name => {
          await send('dispatchMouseEvent', {type: 'mouseMoved', x: 5, y: height - 5});
          await js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))'); await delay(400);
          const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
          const appImage = await wc.capturePage(undefined, {stayHidden: true, stayAwake: true});
          const fieldImage = await wc.capturePage({x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)}, {stayHidden: true, stayAwake: true});
          fs.mkdirSync(path.join(output, 'stills'), {recursive: true});
          const app = `stills/${name}-app-${suffix}.png`, field = `stills/${name}-field-${suffix}.png`;
          const fieldPng = fieldImage.toPNG(); fs.writeFileSync(path.join(output, app), appImage.toPNG()); fs.writeFileSync(path.join(output, field), fieldPng);
          // Where the readout with the running clock stands, in pixels of the field image: a comparison of two runs leaves it out.
          const scale = fieldPng.readUInt32BE(16) / Math.floor(pane.width);   // the picture's own width: a hidden window reports a pixel ratio of 1 and is captured at 2
          const readout = await js(`(()=>{const r=document.querySelector('.practice-hud > summary')?.getBoundingClientRect();return r?[r.left,r.top,r.right,r.bottom]:null})()`);
          return {name, app, field, readout: readout?.map((v, i) => Math.round((v - Math.ceil(i % 2 ? pane.y : pane.x)) * scale)) ?? null, controls: await js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,
            text:s.querySelector('.sandbox-status')?.textContent}:null})()`), removal: await js('window.__episodeHarness.lastDrawnFrame?.removal??null')};
        };
        const hand = async slot => {
          const selected = `[...document.querySelectorAll('.surgical-slots button')].some(b=>b.getAttribute('aria-pressed')==='true'&&b.querySelector('strong')?.textContent.trim()===${q(slot + ' hand')})`;
          if (!await js(selected)) await press(slot + ' hand');
          await until(selected, 10000);
        };
        if (sessionMode) {
          // One normal-speed MP4 of the whole window (never frame dumps). A recorded session is not a timed run.
          let video = null;
          const film = sessionRecord && recordSource === 'compositor' ? {begin: async () => { video = await startCompositorFilm(wc, path.join(output, 'session.mp4'), width * recordScale, height * recordScale); }, end: () => video?.finish()} : null;
          if (sessionRecord && !film) {
            const intervalMs = Number(option('--record-ms') ?? 100);
            const ffmpeg = spawn('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', '-use_wallclock_as_timestamps', '1', '-f', 'image2pipe', '-framerate', '1000',
              '-vcodec', 'mjpeg', '-i', 'pipe:0', '-fps_mode', 'vfr', '-threads', '2', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '21', '-pix_fmt', 'yuv420p',
              '-movflags', '+faststart', path.join(output, 'session.mp4')], {stdio: ['pipe', 'ignore', 'inherit']});
            const encoded = new Promise(resolve => { ffmpeg.once('close', resolve); ffmpeg.once('error', () => resolve(1)); });
            video = {stop: false, frames: [], failures: 0, missed: 0, intervalMs,
              abandon: reason => require('./compositor-film.cjs').endPartialFilm(ffmpeg, encoded, path.join(output, 'session.mp4'), reason, {frames: video.frames.length})};
            ffmpeg.stdin.on('error', () => { video.failures++; video.stop = true; });
            video.done = (async () => {
              try {
                let deadline = performance.now();
                while (!video.stop) {
                  const requestedAt = wall();
                  const image = await wc.capturePage(undefined, {stayHidden: true, stayAwake: true});
                  if (!ffmpeg.stdin.write(image.toJPEG(87))) await new Promise(resolve => {
                    const ready = () => { ffmpeg.stdin.off('drain', ready); ffmpeg.stdin.off('error', ready); resolve(); };
                    ffmpeg.stdin.once('drain', ready); ffmpeg.stdin.once('error', ready);
                  });
                  video.frames.push(requestedAt);
                  deadline += intervalMs;
                  while (deadline < performance.now()) { deadline += intervalMs; video.missed++; }
                  await delay(Math.max(0, deadline - performance.now()));
                }
              } finally { ffmpeg.stdin.end(); if (await encoded !== 0) video.failures++; }
            })();
          }
          const slim = ({rawTrace, ...rest}) => rest;
          if (cpuProfile) {
            await startCpuProfile(4000);
            report.profile = {startedRenderer: await js('performance.now()')};
          }
          // --heap-sampling-from S: V8's sampling heap profiler from S seconds into the session to its end. The saved
          // profile keeps only allocations still live at the end, by call stack (retained growth after warm-up).
          // --memory-dumps-at S1,S2,...: Chromium memory-infra dumps (all processes, detailed) and every worker isolate's heap at
          // those session seconds, written to memory-trace.json and memory-dumps.json (diagnostic; no forced collection).
          const dumpAt = (option('--memory-dumps-at') ?? '').split(',').filter(Boolean).map(Number).filter(Number.isFinite);
          const dumpRows = [], dumpTimers = [], workers = new Map();
          if (dumpAt.length) {
            const {contentTracing} = require('electron');
            wc.debugger.on('message', (_, method, params) => {
              if (method === 'Target.attachedToTarget') workers.set(params.sessionId, params.targetInfo);
              if (method === 'Target.detachedFromTarget') workers.delete(params.sessionId);
            });
            await wc.debugger.sendCommand('Target.setAutoAttach', {autoAttach: true, waitForDebuggerOnStart: false, flatten: true});
            await contentTracing.startRecording({included_categories: ['disabled-by-default-memory-infra'], excluded_categories: ['*'],
              memory_dump_config: {allowed_dump_modes: ['background', 'light', 'detailed'], triggers: []}, recording_mode: 'record-until-full',
              trace_buffer_size_in_kb: 131072});
            for (const at of dumpAt) dumpTimers.push(setTimeout(async () => {
              const row = {at, renderer: await js('performance.now()').catch(() => null)};
              row.workers = await Promise.all([...workers].map(async ([id, w]) => ({url: w.url, type: w.type,
                heap: await wc.debugger.sendCommand('Runtime.getHeapUsage', {}, id).catch(String)})));
              row.page = await wc.debugger.sendCommand('Runtime.getHeapUsage').catch(String);
              row.dump = await wc.debugger.sendCommand('Tracing.requestMemoryDump', {deterministic: false, levelOfDetail: 'detailed'}).catch(String);
              row.app = app.getAppMetrics();
              dumpRows.push(row);
            }, at * 1000));
          }
          // --draw-census-at S1,S2: for the next frame after each time, every draw (object name, render target pass,
          // program attribute count), then one second of draw calls and their wall time per pass, written to draw-census.json (diagnostic, A12).
          const censusAt = (option('--draw-census-at') ?? '').split(',').filter(Boolean).map(Number).filter(Number.isFinite);
          const census = [], censusTimers = censusAt.map(at => setTimeout(async () => {
            census.push(await js(`new Promise(resolve=>{const r=globalThis.rlFrozenRenderer?.renderer;if(!r)return resolve(null);
              const original=r.renderBufferDirect,draws=[];let frame=r.info.render.frame;
              r.renderBufferDirect=function(camera,scene,geometry,material,object,group){
                const target=r.getRenderTarget();draws.push([object.name||object.type,target?(target.width+'x'+target.height):'screen',
                  Object.keys(geometry.attributes).length,material.type,object.isInstancedMesh?object.count:1]);
                return original.apply(this,arguments);};
              const window_=()=>{
                // Then one second of every draw: calls and wall time inside renderBufferDirect and render, per pass.
                const render=r.render,passes={};let frames=0,renders=0,renderMs=0,inRender=false,ended=false;
                r.renderBufferDirect=function(){const t=performance.now();try{return original.apply(this,arguments);}finally{
                  const target=r.getRenderTarget(),k=target?(target.width+'x'+target.height):'screen',row=passes[k]??={draws:0,ms:0};
                  row.draws++;row.ms+=performance.now()-t;}};
                r.render=function(){const t=performance.now();renders++;try{return render.apply(this,arguments);}finally{renderMs+=performance.now()-t;}};
                const tick=()=>{if(ended)return;frames++;requestAnimationFrame(tick);};requestAnimationFrame(tick);
                setTimeout(()=>{ended=true;r.renderBufferDirect=original;r.render=render;
                  resolve({at:${at},frame:r.info.render.frame,draws,second:{frames,renders,renderMs,passes}});},1000);
              };
              let finished=false;const done=()=>{if(finished)return;finished=true;window_();};
              const wait=()=>r.info.render.frame>frame+1?done():requestAnimationFrame(wait);requestAnimationFrame(wait);
              setTimeout(done,3000);})`).catch(String));
          }, at * 1000));
          const heapFrom = Number(option('--heap-sampling-from') ?? NaN);
          let heapTimer = null;
          // --heap-sampling-workers (with --heap-sampling-from): the same sampling in every worker isolate (the material band,
          // liquid and inspection workers), from the same second or the worker's start if later, one profile per worker.
          const heapSettings = {samplingInterval: 32768, ...(argv.includes('--heap-sampling-collected') ? {includeObjectsCollectedByMajorGC: true, includeObjectsCollectedByMinorGC: true} : {})};
          const heapWorkers = new Map(), attachedWorkers = new Map(), sampleWorkers = Number.isFinite(heapFrom) && argv.includes('--heap-sampling-workers');
          const sampleWorker = (id, info) => wc.debugger.sendCommand('HeapProfiler.enable', {}, id)
            .then(() => wc.debugger.sendCommand('HeapProfiler.startSampling', heapSettings, id))
            .then(() => heapWorkers.set(id, {url: info.url, type: info.type, startedAt: Date.now()})).catch(() => null);
          if (sampleWorkers) {
            wc.debugger.on('message', (_, method, params) => {
              if (method === 'Target.attachedToTarget') {
                attachedWorkers.set(params.sessionId, params.targetInfo);
                if (heapTimer === 'started') void sampleWorker(params.sessionId, params.targetInfo);
              }
              if (method === 'Target.detachedFromTarget') { attachedWorkers.delete(params.sessionId); heapWorkers.delete(params.sessionId); }
            });
            await wc.debugger.sendCommand('Target.setAutoAttach', {autoAttach: true, waitForDebuggerOnStart: false, flatten: true});
          }
          if (Number.isFinite(heapFrom)) heapTimer = setTimeout(() => {
            heapTimer = 'started';
            if (sampleWorkers) for (const [id, info] of attachedWorkers) void sampleWorker(id, info);
            void wc.debugger.sendCommand('HeapProfiler.enable').then(() => wc.debugger.sendCommand('HeapProfiler.startSampling',
              heapSettings)).then(async () => { report.heapSampling = {startedRenderer: await js('performance.now()')}; })
              .catch(error => { report.heapSampling = {error: String(error)}; });
          }, heapFrom * 1000);
          await chooseFieldDisplay();
          const stopPageTrace = tracePage && await require('./page-occupancy.cjs').tracePage(wc, js, output);
          report.sandboxSession = await require('./live-episode-session.cjs').sandboxSession({js, q, press, number, until, wait, send, byName, hand, shot, aim,
            ipcRows: () => report.ipc, log: (...a) => console.log(...a), appMetrics: () => liveRender.sampleMemory(app, sidecar.pids()),
            durationS: scenarioSeconds, seed: trialSeed, size: [width, height], steps: sessionSteps, record: sessionRecord, mixed: mixedSession, traceDirectory: output, relay,
            capture: () => wc.capturePage(undefined, {stayHidden: true, stayAwake: true}), mouse: event => wc.sendInputEvent(event),
            handStream: (handStream || handTrial) && {file:handStream && path.resolve(handStream),output,kind:handTrial,seed:trialSeed},
            operator: {dir: operatorDir && path.resolve(operatorDir), record: path.join(output, 'operator-record'), idleS: Number(option('--operator-idle-s') ?? 900), display: fieldDisplay},
            opening: option('--opening') ? JSON.parse(fs.readFileSync(option('--opening'), 'utf8')) : null,
            // The bleeding step's vessel candidates from the scene (read only, before the session clock starts).
            sceneVessels: mixedSession ? (() => { try { return JSON.parse(execFileSync(path.join(process.cwd(), '.venv/bin/python'),
              ['-m', 'resectionlab.physics_vessel_targets', source], {encoding: 'utf8', timeout: 120000})); } catch { return []; } })() : [],
            heapUsage: () => wc.debugger.sendCommand('Runtime.getHeapUsage').catch(() => null),
            resetCycles: Number(option('--reset-cycles') ?? 0), resetWarmUps, memoryWarmUpS, processes: () => ({app: app.getAppMetrics().map(m => ({pid: m.pid, type: m.type})), sidecar: sidecar.pids()}),
            heapSnapshot: argv.includes('--heap-snapshots') ? cycle => wc.takeHeapSnapshot(path.join(output, 'reset-' + cycle + '.heapsnapshot')) : undefined,
            launch: {toRunningS: report.launchToRunningS}, film, persist: partial => { report.sandboxSession = slim(partial); persistSoon(); }})
            .finally(() => stopPageTrace && stopPageTrace());
          await readFieldDisplay();
          if (video) {
            if (video.finish) await video.finish();
            else {
              video.stop = true;
              await require('./compositor-film.cjs').within(video.done, 60000, 'The film was not closed').catch(async error => { video.failures++; video.unfinished = await video.abandon(error.message); });
            }
            const f = video.frames;
            const rendererOrigin = await js('performance.timeOrigin');
            report.sandboxSession.captureTimes = video.finish
              ? {epochMs: f, rendererOrigin, pageOffsetMs: video.pageOffsetMs, clockErrorMs: video.clockErrorMs, deliveryLagMs: video.deliveriesMs, source: video.timestampBasis}
              : {requests: f, rendererOrigin};
            report.sandboxSession.recording = {file: video.unfinished ? video.unfinished.file : 'session.mp4', frames: f.length, seconds: f.length > 1 ? (f.at(-1) - f[0]) / 1000 : 0,
              intervalMs: video.intervalMs, source: video.source ?? 'capturePage', missed: video.missed, failures: video.failures, unfinished: video.unfinished ?? null,
              ...(video.finish ? {messages: video.messages, repeated: video.repeated, size: video.size, highWaterBytes: video.highWaterBytes, error: video.error, track: video.track, before: video.before, pacing: video.pacing ?? 'off',
                stopRequestedAtMs: video.stopRequestedAtMs} : {}),
              note: 'a recorded run: its timings are not qualifying'};
          }
          if (cpuProfile) Object.assign(report.profile, {stoppedRenderer: await js('performance.now()'), file: await saveCpuProfile('session')});
          if (censusAt.length) { censusTimers.forEach(clearTimeout); fs.writeFileSync(path.join(output, 'draw-census.json'), JSON.stringify(census)); }
          if (dumpAt.length) {
            dumpTimers.forEach(clearTimeout);
            fs.writeFileSync(path.join(output, 'memory-dumps.json'), JSON.stringify(dumpRows));
            await require('electron').contentTracing.stopRecording(path.join(output, 'memory-trace.json')).catch(() => null);
          }
          if (heapTimer === 'started' && report.heapSampling?.startedRenderer) {
            const {profile} = await wc.debugger.sendCommand('HeapProfiler.stopSampling');
            fs.writeFileSync(path.join(output, 'session.heapprofile'), JSON.stringify(profile));
            const workerProfiles = [];
            for (const [id, w] of heapWorkers) {
              const result = await wc.debugger.sendCommand('HeapProfiler.stopSampling', {}, id).catch(String);
              if (typeof result === 'string' || !result?.profile) { workerProfiles.push({...w, error: result}); continue; }
              const file = `worker-${workerProfiles.length}.heapprofile`;
              fs.writeFileSync(path.join(output, file), JSON.stringify(result.profile));
              workerProfiles.push({...w, file, seconds: (Date.now() - w.startedAt) / 1000});
            }
            if (sampleWorkers) report.heapSamplingWorkers = workerProfiles;
            Object.assign(report.heapSampling, {stoppedRenderer: await js('performance.now()'), file: 'session.heapprofile'});
          } else if (heapTimer && heapTimer !== 'started') clearTimeout(heapTimer);
          const {rawTrace} = report.sandboxSession;
          if (rawTrace?.latency) rawTrace.latency.relay = (rawTrace.latency.relay ?? []).concat(relay);
          delete report.sandboxSession.rawTrace;
          if (rawTrace) {
            const s = report.sandboxSession;
            s.nativeRecording = !!process.env.RESECTIONLAB_NATIVE_RECORD_DIR;
            s.referencePaths = process.env.RESECTIONLAB_REFERENCE_PATHS ?? '';
            // The kernel's per-process high-water marks include short spikes
            // between samples. Query once after active work, before shutdown.
            const living = Object.entries(s.processesSeen ?? {}).filter(([, p]) => p.goneAt === null), pids = living.map(([key]) => key.split('/')[1]);
            if (process.platform === 'darwin' && pids.length && !s.highWater) try {
              s.highWater = JSON.parse(execFileSync(path.join(process.cwd(), '.venv/bin/python'),
                ['-S','scripts/native_session_budget.py', '--footprints', ...pids.map(String)], {encoding:'utf8',timeout:5000}));
              // One that ended after the last row, as the filming window does.
              for (const [key, p] of living) if (!s.highWater[key.split('/')[1]]) p.goneAt = Date.now();
            } catch { s.highWater = null; }
            if (shown) { clearInterval(report.shown.timer); report.shown.refreshMs.push(await report.shown.cadence()); s.shown = report.shown; }
            s.activeWindows = liveRender.activeWindows({...s, windowShown: report.windowShown}, rawTrace);
            require('./sandbox-session-trace.cjs').writeSessionTrace(output, rawTrace);
          }
          // What `scripts/live_tick_profile.py --recorded` reads (G4d): the terminal summary of the episode, with its control trace
          // (RESECTIONLAB_EPISODE_CONTROL_TRACE=1) and publication profile (RESECTIONLAB_EPISODE_PUBLICATION_PROFILE=1), in the fields the --episode session
          // writes: `episode.ends[].summary`. A session has one episode per Reset, so `episode.ends` holds the last one (it starts from the prepared
          // start, as a replay must); every episode's end is in `sandboxSession.ends`, and every control trace is also its own file, which the profiler
          // accepts directly.
          {
            const ends = report.sandboxSession.ends ?? [];
            const withTrace = ends.filter(e => e.summary?.controlTrace);
            report.episode = {ends: ends.length ? [ends.at(-1)] : [], sessionEpisodes: ends.length,
              note: 'the last episode of the Sandbox session; sandboxSession.ends holds every episode, control-trace-N.json each trace'};
            withTrace.forEach((e, i) => fs.writeFileSync(path.join(output, `control-trace-${i + 1}.json`), JSON.stringify(e.summary.controlTrace)));
            report.sandboxSession.controlTraceFiles = withTrace.map((e, i) => ({file: `control-trace-${i + 1}.json`, episodeId: e.episodeId, ticks: e.summary.controlTrace.ticks, status: e.summary.controlTrace.status}));
          }
          persist();
        } else if (stillsPlan) {
          const rows = report.sandboxStills = [];
          await wait(() => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');const r=globalThis.__resectionlabEpisode;return s?.dataset.sandboxRun==='running'&&!!r&&!r.finished&&!!r.poses.newest})()`), 'Sandbox running', 300000);
          await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")'), 'viewer settled', 180000);
          const native = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r)return null;const f=r.fieldsView??{};
            const body=f.fluidBodiesV2,w=f.vesselBleedingV1;
            return {engine:r.log.started?.engine,revision:r.consumer?.revision,gravity:f.nativeWorldV1?.gravityRasUnit??null,
              liquid:body?.bodies?.map(b=>({cells:b.cells.length,mm3:b.volumeMm3,level:b.levelMm,blood:b.bloodShare,settled:b.settled,inflow:b.bloodInflowCells?.length}))??null,
              wounds:w?Object.values(w.wounds).map(x=>({id:x.id,rate:x.rateMm3PerSecond,sealed:x.sealFraction>=1,at:x.positionRas})):null,
              bodies:f.rigidBodies?Array.from(f.rigidBodies.keys).map((id,i)=>({id,at:Array.from(f.rigidBodies.rows.slice(13*i,13*i+3)),turn:Array.from(f.rigidBodies.rows.slice(13*i+3,13*i+7))})):null,
              drawn:JSON.parse(document.querySelector('[data-source-surfaces]')?.dataset.sourceSurfaces??'null')?.freeBodies??[],
              detached:f.detachedCells?.keys.length??0,deformed:f.deformation?Object.keys(f.deformation).length:0,
              coagulated:f.coagulationV1?Array.from(f.coagulationV1.rows).filter(o=>o>=1).length:0,
              hotCells:f.temperatureV1?f.temperatureV1.keys.length:0,
              latency:r.meter?.summary?.()?.fieldToFrame??null}})()`);
          for (const item of stillsPlan) {
            await delay(item.waitMs ?? 0);
            if (item.focus) await aim(item);
            const f0 = await js('window.__episodeHarness?.frames??0'), t0 = wall();
            await delay(2000);
            const fps = ((await js('window.__episodeHarness?.frames??0')) - f0) / ((wall() - t0) / 1000);
            const row = await shot(item.name);
            rows.push({...row, plan: item, fps, memory: liveRender.sampleMemory(app, sidecar.pids()), native: await native(),
              load: os.loadavg()});
            persist();
          }
          report.sandboxStillsEpisode = await js(`(()=>{const r=globalThis.__resectionlabEpisode;return r?{engine:r.log.started?.engine,meter:r.meter?.summary?.()??null}:null})()`);
        } else if (accessCheck) {
          await chooseFieldDisplay();
          report.sandboxAccess = await require('./live-episode-session.cjs').sandboxAccess({js, q, press, wait, send, shot, log: (...a) => console.log(...a), size: [width, height], stage: accessCheck,
            lastMap: () => report.reachMaps?.at(-1)?.result,
            options: option('--access-options') ? JSON.parse(option('--access-options').startsWith('@') ? fs.readFileSync(option('--access-options').slice(1), 'utf8') : option('--access-options')) : {}});
        } else if (bringCheck) {
          await chooseFieldDisplay();
          report.sandboxBring = await require('./live-episode-session.cjs').sandboxBring({js, q, press, wait, send, shot, log: (...a) => console.log(...a), size: [width, height], world: bringCheck});
        } else if (usabilityMode) {
          await chooseFieldDisplay();
          report.sandboxUsability = await require('./live-episode-session.cjs').sandboxUsability({js, q, press, wait, send, shot,
            log: (...a) => console.log(...a), size: [width, height]});
        } else {
          await chooseFieldDisplay();
          report.sandbox = await require('./live-episode-session.cjs').sandbox({js, q, press, wait, send, byName, hand, shot,
            ipcRows: () => report.ipc, log: (...a) => console.log(...a)});
        }
        persist();
      } else if (episodeMode) {
        if(tipCamera!==null){
          const initial=await tools();
          if(initial.right?.position)report.camera=await aim({focus:initial.right.position,fieldMm:tipCamera,
            ...(cutRevisit?{angle:36,azimuth:-165}:{})});
        }else if(cutRevisit&&!automatic){
          const settings='Microscope settings and inspection';
          const closed=await js(`(${byName(settings)})?.parentElement.open===false`);
          if(closed)await press(settings);
          await press('Frame operative opening');
          if(closed)await press(settings);
          await paint();
          report.camera=(await snapshot()).camera;
        }
        if (cutRevisit && !untimedRevisit && !cutRevisitEnvironment()) throw Error('Swap increased before recording: '+captureEnvironment.swap);
        const recording = {stop: false, paused:false, active:null, frames: [], intervalMs: recordMs, done: null, missed: 0, failures: 0};
        const milestoneStills = [];
        const captureMilestone = async name => {
          const camera = await snapshot(), suffix = width + 'x' + height;
          const take = async view => {
            const drawn = await snapshot(), frame = await js('window.__episodeHarness?.lastDrawnFrame??null');
            const at = wall(), image = await wc.capturePage(undefined, {stayHidden:true,stayAwake:true});
            const file = name + '-' + view + '-' + suffix + '.jpg';
            fs.writeFileSync(path.join(output, file), image.toJPEG(93));
            milestoneStills.push({name, view, file, at: toRenderer(at), camera:drawn.camera, stateId:drawn.stateId,
              tools:drawn.tools, frame});
          };
          await take('operative');
          const summary = byName('Microscope settings and inspection');
          const angle = Number(await js(`(${byName('Viewing angle')})?.value`));
          assert(Number.isFinite(angle) && camera.camera, 'The microscope camera controls are unavailable');
          const closed = await js(`(()=>{const settings=(${summary})?.parentElement;if(settings?.open===false){settings.open=true;return true;}return false;})()`);
          // The oblique is a separate photograph. The operative video keeps the surgeon's camera.
          recording.paused = true;
          try {
            await recording.active;
            await setv('Viewing angle', angle >= 35 ? angle - 20 : angle + 20);
            await paint();
            await take('oblique');
          } finally {
            await setv('Viewing angle', angle);
            if (closed) await js(`void((${summary}).parentElement.open=false)`);
            await paint();
            recording.paused = false;
          }
        };
        if (cutRevisit && recordMs > 0) {
          const video = spawn('ffmpeg', ['-hide_banner','-loglevel','error','-y','-use_wallclock_as_timestamps','1',
            '-f','image2pipe','-framerate','1000','-vcodec','mjpeg','-i','pipe:0','-fps_mode','vfr','-threads','2',
            '-c:v','libx264','-preset','ultrafast','-crf','21','-pix_fmt','yuv420p','-movflags','+faststart',
            path.join(output,'episode.mp4')], {stdio:['pipe','ignore','inherit']});
          const encoded = new Promise(resolve => {video.once('close',resolve);video.once('error',()=>resolve(1));});
          video.stdin.on('error',()=>{recording.failures++;recording.stop=true;});
          recording.done = (async () => {
            try {
              let deadline = performance.now();
              while (!recording.stop) {
                if (recording.paused) { await delay(2); deadline = performance.now(); continue; }
                const requestedAt = wall();
                recording.active = wc.capturePage(undefined,{stayHidden:true,stayAwake:true});
                const image = await recording.active;
                recording.active = null;
                if (!video.stdin.write(image.toJPEG(87))) await new Promise(resolve => {
                  const ready = () => {video.stdin.off('drain',ready);video.stdin.off('error',ready);resolve();};
                  video.stdin.once('drain',ready);video.stdin.once('error',ready);
                });
                recording.frames.push(requestedAt);
                deadline += recordMs;
                while (deadline < performance.now()) {deadline += recordMs;recording.missed++;}
                await delay(Math.max(0,deadline-performance.now()));
              }
            } finally {
              video.stdin.end();
              if (await encoded !== 0) recording.failures++;
            }
          })();
        } else if (recordMs > 0) {
          fs.mkdirSync(path.join(output, 'frames'), {recursive: true});
          recording.done = (async () => {
            let deadline=performance.now();
            while (!recording.stop) {
              try {
                const file = `ep-${String(recording.frames.length).padStart(5, '0')}.jpg`;
                const requestedAt=wall(),image=await wc.capturePage(undefined, {stayHidden:true,stayAwake:true});
                await fs.promises.writeFile(path.join(output,'frames',file),image.toJPEG(85));
                recording.frames.push(requestedAt);
              } catch { recording.failures++; }
              deadline+=recordMs;
              while(deadline<performance.now()){deadline+=recordMs;recording.missed++;}
              await delay(Math.max(0,deadline-performance.now()));
            }
          })();
        }
        const hand = async slot => {
          const selected=`[...document.querySelectorAll('.surgical-slots button')].some(b=>b.getAttribute('aria-pressed')==='true'&&b.querySelector('strong')?.textContent.trim()===${q(slot+' hand')})`;
          if(!await js(selected))await press(slot+' hand');
          await until(selected,10000);
        };
        report.episode = await require('./live-episode-session.cjs').run({js, q, press, point, until, wait, send, byName, choose, hand,number,snapshot,
          appMetrics: () => liveRender.sampleMemory(app, sidecar.pids()), durationS: scenarioSeconds, seed: trialSeed, log: (...a) => console.log(...a),
          cutRevisit, onMilestone: cutRevisit ? captureMilestone : undefined});
        if (captureEnvironment) report.episode.captureEnvironment = captureEnvironment;
        if (untimedRevisit && !recordMs) report.episode.recording = {untimed:true, failures:0, milestoneStills};
        for (const row of report.episode.outcomes) {
          const diagnostic = report.episodeGoalDiagnostics.find(g => g.episodeId === row.episodeId && g.setSeq === row.setSeq && g.slot === row.slot);
          row.reason = diagnostic?.reason ?? null;
          row.reasonCode = diagnostic?.reasonCode ?? null;
        }
        for (const phase of report.episode.phases) {
          const inputs = report.episode.sent.filter(input => input.slot === phase.slot && input.at >= phase.start && input.at <= phase.end);
          phase.engineStops = report.episodeGoalDiagnostics.filter(goal => goal.episodeId === report.episode.measured?.episodeId
            && goal.slot === phase.slot && ['refused', 'partial', 'rejected'].includes(goal.status)
            && inputs.some(input => input.seq === goal.setSeq));
        }
        if (recordMs > 0) {
          await delay(3000);   // the committed endpoint drawn after the episode ends
          recording.stop = true; await recording.done;
          const f = recording.frames;
          report.episode.recording = {untimed:untimedRevisit, intervalMs: recordMs, frames: f.length, seconds: f.length > 1 ? (f.at(-1) - f[0]) / 1000 : 0,
            missed:recording.missed,failures:recording.failures,
            rendererTimeMs:f.map(toRenderer),meanIntervalMs: f.length > 1 ? (f.at(-1) - f[0]) / (f.length - 1) : null,
            ...(cutRevisit?{milestoneStills:milestoneStills.map(still=>still.view==='operative'
              ? {...still,videoSeconds:(still.at-toRenderer(f[0]))/1000} : still)}:{})};
        }
        persist();
        if (stills && report.episode.endDisplay) {
          const captureView = async name => {
            await paint(); await delay(250);
            const native = await wc.capturePage(undefined, {stayHidden: true, stayAwake: true});
            const file = `${name}-${width}x${height}.png`;
            fs.writeFileSync(path.join(output, file), native.resize({width, height, quality: 'best'}).toPNG());
            report.stills.push({name, file, stateId: (await accepted()).stateId, camera: (await snapshot()).camera});
          };
          await press(await js(`!!(${byName('External scalp overview')})`) ? 'External scalp overview' : 'External anatomy view');
          await captureView('overview');
          await press('Surgeon / Microscope');
          const details = byName('Microscope settings and inspection');
          if (await js(`(${details})?.parentElement.open===false`)) await press('Microscope settings and inspection');
          if (await js(`!!(${byName('Frame operative opening')})`)) await press('Frame operative opening');
          await captureView('operative');
          const angle = Number(await js(`(${byName('Viewing angle')})?.value`));
          await setv('Viewing angle', Math.min(65, angle + 24));
          await captureView('oblique');
          await setv('Viewing angle', angle);
        }
        if (saveReopen && report.episode.endDisplay) {
          const outcome = report.persistence = {path: savePath};
          const declarations = () => js(`({
            labels: Object.fromEntries(['Stepping law','Removal model','Fluid law'].map(label=>
              [label,document.querySelector('[aria-label="'+label+'"]')?.textContent??null])),
            integrated: JSON.parse(document.querySelector('[aria-label="Integrated configuration"]')?.dataset.integratedStatus??'null')
          })`);
          const menu = label => Menu.getApplicationMenu().items.find(item => item.label === 'File')
            .submenu.items.find(item => item.label === label).click();
          try {
            const before = outcome.before = {display: await snapshot(), declarations: await declarations()};
            menu('Save Workspace…');
            await wait(() => {
              if (report.savedEpisode?.error) throw Error(report.savedEpisode.error);
              return report.savedEpisode?.result?.saved;
            }, 'practice workspace saved', 60000);
            await until("document.body.innerText.includes('Workspace saved locally')", 10000);
            await paint();
            const openedAt = wall();
            menu('Open Case…');
            await wait(() => {
              if (report.loadedEpisode?.error) throw Error(report.loadedEpisode.error);
              return report.loadedEpisode?.caseHash;
            }, 'saved practice workspace loaded', 60000);
            await press('Rehearse');
            let inspection;
            await wait(() => {
              inspection = report.ipc.find(row => ['inspect','resumeSavedState'].includes(row.command) && row.started >= report.loadedEpisode.completed);
              return inspection;
            }, 'saved practice workspace inspected', 60000);
            if (inspection.error?.includes('CACHE_MISS')) {
              outcome.reopenMode = 'saved checkpoint resume';
              await until(`!!(${byName(resumeLabel)})`, 10000);
              await choose('Practice stepping law', stepping);
              await press(resumeLabel);
            } else {
              if (inspection.error) throw Error(inspection.error);
              assert.equal(inspection.stateId, before.display.stateId, 'Workspace opened at its saved endpoint');
              outcome.reopenMode = inspection.command === 'resumeSavedState' ? 'prepared field resume' : 'verified workspace';
            }
            await ready(before.display.stateId, 60000);
            await paint();
            outcome.reopenMs = wall() - openedAt;
            outcome.reopened = {display: await snapshot(), declarations: await declarations()};
            const {recorded, tools: reopenedTools} = outcome.reopened.display;
            assert.deepEqual(recorded?.subSamples, before.display.recorded?.subSamples, 'Reopened sub-cell removal ledger');
            assert.deepEqual(reopenedTools, before.display.tools, 'Reopened tools');
            assert.deepEqual(outcome.reopened.declarations, before.declarations, 'Reopened model labels');
            outcome.reopened.removedSubSamplesSinceStart =
              (recorded?.subSamples ?? 0) - (report.episode.startDisplay?.recorded?.subSamples ?? 0);
            await hand('right');
            if (await js(`!!(${byName('Deactivate tool')})`)) {
              await press('Jog and commit');
              const mark = report.ipc.length;
              await press('Deactivate tool');
              await wait(() => {
                const row = report.ipc.slice(mark).find(r => r.command === 'step');
                if (!row) return false;
                outcome.reopenDeactivation = {status: row.status, reason: row.reason ?? row.error, stateId: row.stateId};
                if (row.status !== 'accepted') throw Error(row.reason ?? row.error ?? 'Reopened instrument deactivation failed');
                return true;
              }, 'reopened instrument deactivation', 15000);
              await ready(outcome.reopenDeactivation.stateId, 15000);
            }
            await press('Live manipulation');
            await press('Take instrument');
            const original = reopenedTools.right.position;
            const pad = 'document.querySelector(\'[aria-label="Manipulation pad"]\')';
            await until(`document.activeElement===${pad}`, 5000);
            await send('dispatchKeyEvent', {type: 'keyDown', code: 'KeyS', key: 's', windowsVirtualKeyCode: 83});
            try {
              await wait(() => js(`(()=>{const p=globalThis.__resectionlabEpisode?.poses.newest?.slots?.right?.position;
                return p&&Math.hypot(...p.map((v,i)=>v-${q(original)}[i]))>.1})()`), 'physical travel after reopening', 5000);
            } finally {
              await send('dispatchKeyEvent', {type: 'keyUp', code: 'KeyS', key: 's', windowsVirtualKeyCode: 83});
              await press('Put down instrument');
              if (await js(`!!(${byName('End episode')})`)) await press('End episode');
            }
            await wait(async () => {
              const end = await snapshot();
              if (!end.stateId || end.stateId.startsWith('episode:') || end.stateId === before.display.stateId
                || end.stateId !== end.panelStateId || end.deferredPending === '1') return false;
              const tip = end.tools.right?.position;
              if (!tip || Math.hypot(...tip.map((value, index) => value - original[index])) <= .1) return false;
              outcome.continued = end;
              return true;
            }, 'continued endpoint drawn', 50000);
          } catch (error) { outcome.error = String(error.stack ?? error); }
        }
        persist();
      } else if (scenario) await runScenario({aim, tools});
      else if (gripPlan) {
        await press(plan.slot + ' hand');
        const tool = (await tools())[plan.slot];
        assert(tool?.instrument === 'frazier_suction' && tool.inserted,
          'The supplied checkpoint must already place the Frazier in contact');
        report.camera = await aim(plan.camera);
        await paneShot('grip-contact-ready.png');
        await take('grip', plan.slot);
      } else if (plan?.standoffCusa) {
        // Trials from a saved inactive CUSA standoff (the December 3 registered cut checkpoint).
        await press('right hand');
        const tool = (await tools()).right;
        assert(tool?.instrument === 'cusa' && tool.inserted, 'Check the admitted inactive right CUSA standoff');
        assert(Math.hypot(...difference(tool.position, plan.standoffCusa.standoff)) < .001, 'The admitted CUSA tip left the checked standoff');
        report.camera = await aim(plan.camera);
        await take('cusa', 'right');
      } else if (plan) {
      const exchange = async (slot, instrument) => {
        await press(slot + ' hand');
        if (!instrument || (await tools())[slot]?.instrument === instrument) return;
        // The production instrument selector commits the exchange as one engine action.
        const mark = receipts.length;
        await choose('Practice instrument', instrument);
        await wait(() => receipts.slice(mark).some(r => r.command === 'step'), 'exchange response', 300000);
        const receipt = receipts.slice(mark).find(r => r.command === 'step');
        report.actions.push({kind: 'exchange', label: 'Practice instrument', status: receipt.status, reason: receipt.reason, stateId: receipt.stateId, requestId: receipt.requestId});
        assert(receipt.status === 'accepted', 'Exchange refused: ' + receipt.reason);
        await ready(receipt.stateId);
      };
      await exchange('right', plan.exchange);
      const settings = async () => {
        const [amplitude, aspiration, irrigation, duty] = plan.settings;
        await number('CUSA amplitude fraction', amplitude); await number('CUSA vacuum fraction', aspiration);
        await number('CUSA irrigation · mL/min', irrigation); await number('CUSA duty fraction', duty);
      };
      const to = async (p, duration) => {
        await number('Tool position R', p[0]); await number('Tool position A', p[1]); await number('Tool position S', p[2]);
        await number('Action duration', duration);
      };
      const place = async (stroke, configure) => {
        const placed = await act('place', 'Place tool', async () => {
          if (configure) await configure();
          if (stroke.euler) { await number('Tool pitch', stroke.euler[0]); await number('Tool yaw', stroke.euler[1]); await number('Tool roll', stroke.euler[2]); }
          await to(stroke.place, .1);
        });
        assert(placed.status === 'accepted', 'Place refused: ' + placed.reason);
      };
      const approach = async stroke => {
        for (const [label, p, d] of [['entry', stroke.entry, stroke.entryDuration ?? 2.9], ['standoff', stroke.standoff, stroke.standoffDuration ?? 1]]) {
          const row = await act('move', 'Move tool', () => to(p, d));
          assert(row.status === 'accepted', label + ' move refused: ' + row.reason);
        }
      };
      if (continuous && stills) { await aim(plan.camera); await paneShot('tip-clear-before.png'); }
      await place(plan, settings);
      report.placedTool = (await tools()).right;
      await approach(plan);
      if (!continuous) await act('activate', 'Activate tool', async () => { await settings(); await number('Action duration', .1); });
      report.standoffTool = (await tools()).right;
      if (plan.wideFieldMm) { await aim({...plan.camera, fieldMm: plan.wideFieldMm}); await paneShot('wide-before.png'); }
      report.camera = await aim(plan.camera);
      await paneShot('tip-before.png');
      if (continuous) {
        await take('cusa', 'right');
      } else {
        await holdControls();
        for (const [n, kind] of plan.holds.entries()) {
          const held = await hold(`held-cusa-${kind}-${n}`, {advance: 'Hold to advance', retract: 'Hold to retract', apply: 'Hold to apply'}[kind], heldTicks, {orbit: !!plan.orbit && n === 0});
          if (held.finalStateShown === false) break;
        }
      }
      await paneShot('tip-after.png');
      report.finalTool = (await tools()).right;
      if (!report.finalStateDropped) {
        await press('Jog and commit');
        // A committed withdrawal to the stand-off point uncovers the carved wall (the cut is coaxial with the shaft).
        if (plan.retractTo) {
          const retracted = await act('move', 'Move tool', () => to(plan.retractTo, 1));
          assert(retracted.status === 'accepted', 'Match the starting camera and tip: ' + retracted.reason);
          await paneShot('tip-retracted.png');
        }
        if (plan.wideFieldMm) { await aim({...plan.camera, fieldMm: plan.wideFieldMm}); await paneShot('wide-after.png'); }
        if (!continuous) await act('deactivate', 'Deactivate tool', async () => { await number('Action duration', .1); });
        if (continuous && (plan.suction || stills)) {
          const withdrawn = await act('withdraw', 'Withdraw tool', () => number('Action duration', 3));
          assert(withdrawn.status === 'accepted', 'CUSA withdrawal refused: ' + withdrawn.reason);
          if (stills) { await aim(plan.camera); await paneShot('tip-clear-after.png'); }
        }
        if (continuous && plan.suction) {
          const suction = plan.suction;
          // Withdraw returns to the approach's exterior placement. A second checked exterior pose can keep the
          // withdrawn shaft clear of the other hand's trajectory, which is still checked for tool collision.
          if (suction.rightPark) await place(suction.rightPark);
          await exchange('left', suction.instrument ?? 'frazier_suction');
          await place(suction, async () => {
            if (suction.aspiration !== undefined) await number('Suction vacuum fraction', suction.aspiration);
            if (suction.flowMm3PerSecond !== undefined) await number('Flow · mm³/s', suction.flowMm3PerSecond);
          });
          await approach(suction);
          if (suction.camera) await aim(suction.camera);
          await take('suction', 'left');
        }
      } else if (plan.wideFieldMm) { await aim({...plan.camera, fieldMm: plan.wideFieldMm}); await paneShot('wide-after.png'); }
      } else {
      // Suction pass over the pool (recorded actions 1,515-1,522 of the run 8 continuation, through the controls).
      await press('left hand');
      await act('place', 'Place tool');
      await act('move', 'Move tool', async () => {
        await number('Tool position R', 75.23927588198563); await number('Tool position A', 52.19992469047051); await number('Tool position S', 52.42181710920346);
        await number('Action duration', .7);
      });
      await act('move', 'Move tool', async () => {
        await number('Tool position R', 33.1); await number('Tool position A', 37.3); await number('Tool position S', 32.2);
        await number('Action duration', .6);
      });
      await holdControls();
      await hold('held-suction', 'Hold to apply', heldTicks);
      await hold('held-suction-rendering', 'Hold to apply', heldTicks, {orbit: true});
      if (stills) await still('after-suction');
      await press('Jog and commit');
      await act('move', 'Move tool', async () => {
        await number('Tool position R', 41.51637192506813); await number('Tool position A', 40.26145292928199); await number('Tool position S', 36.27247840076648);
        await number('Action duration', .4);
      });
      await act('withdraw', 'Withdraw tool', async () => { await number('Action duration', 1); });
      // CUSA: placement on the planned line, descent, held advance and application, withdrawal and re-entry.
      await press('right hand');
      // CUSA amplitude, vacuum, irrigation and duty through the production parameter controls (run 8 settings: 1, 0.5, 2, 1).
      const cusa = async (amplitude, aspiration, irrigation, duty) => {
        await number('CUSA amplitude fraction', amplitude); await number('CUSA vacuum fraction', aspiration);
        await number('CUSA irrigation · mL/min', irrigation); await number('CUSA duty fraction', duty);
      };
      const line = async () => {
        if (cusaSettings) await cusa(1, .5, 2, 1);
        await number('Tool position R', 106.00735883126542); await number('Tool position A', 59.37948895392761); await number('Tool position S', 65.49962000621674);
        await number('Action duration', .1);
      };
      await act('place', 'Place tool', line);
      await act('move', 'Move tool', async () => {
        await number('Tool position R', 42.857462249521795); await number('Tool position A', 37.02336985972744); await number('Tool position S', 35.258183189143665);
        await number('Action duration', 2.94);
      });
      if (cusaSettings) {
        // The recorded run 8 CUSA settings and the tunnel apply (live2/field-probe.log), so the held strokes cut.
        await act('apply', 'Apply tool', async () => {
          await cusa(0, 1, 0, 1);
          await number('Tool position R', 25.7); await number('Tool position A', 30.9); await number('Tool position S', 27.0);
          await number('Action duration', 1.33);
        });
        await cusa(1, .5, 2, 1);
      } else if (removalField) {
        // Into the tumour along the line (recorded run 8 continuation tunnel point), so the held strokes cut.
        await act('move', 'Move tool', async () => {
          await number('Tool position R', 25.7); await number('Tool position A', 30.9); await number('Tool position S', 27.0);
          await number('Action duration', 1.33);
        });
      }
      await act('activate', 'Activate tool', async () => { await number('Action duration', .1); });
      const focusOn = async (focus, fieldMm, angle) => {
        const setv = (name, value) => js(`(()=>{const el=document.querySelector(${q('[aria-label="' + name + '"]')});if(!el)throw Error('Missing '+${q(name)});
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,${q(String(value))});
          el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));})()`);
        const paint = () => js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
        await setv('Viewing angle', 0); await setv('Angle direction', 45); await setv('Working distance', 160); await setv('Field / magnification', fieldMm);
        for (const [i, axis] of ['R', 'A', 'S'].entries()) { await setv('Microscope focus ' + axis, focus[i]); await paint(); }
        await js(`(()=>{const b=[...document.querySelectorAll('button')].find(el=>el.textContent.trim()==='Apply microscope focus'||el.getAttribute('aria-label')==='Apply microscope focus');if(!b)throw Error('Missing focus control');b.click();})()`);
        await setv('Angle direction', 75); await paint();
        for (let a = 1; a <= angle; a++) { await setv('Viewing angle', a); await paint(); }
        await paint(); await delay(500);
      };
      let tipFocus = null;
      if (tipCamera) {
        const tools = await js(`JSON.parse(document.querySelector('[data-accepted-tools]')?.dataset.acceptedTools??'{}')`);
        tipFocus = tools.right?.position ?? null;
        assert(Array.isArray(tipFocus) && tipFocus.length === 3, 'No accepted CUSA tip position');
        report.tipFocus = tipFocus;
        await focusOn(tipFocus, tipCamera, 30);
        report.camera = await js(`JSON.parse(document.querySelector('[data-accepted-tools]').dataset.opticalCamera??'null')`);
      }
      await holdControls();
      await hold('held-cusa-advance', 'Hold to advance', heldTicks);
      await hold('held-cusa-apply', 'Hold to apply', heldTicks);
      if (tipCamera) {
        // The wide context still at the same focus.
        await focusOn(tipFocus, 34, 30);
        const pane = await js(`document.querySelector('[data-accepted-tools]').getBoundingClientRect().toJSON()`);
        const image = await wc.capturePage({x: Math.ceil(pane.x), y: Math.ceil(pane.y), width: Math.floor(pane.width), height: Math.floor(pane.height)}, {stayHidden: true, stayAwake: true});
        fs.mkdirSync(path.join(output, 'frames'), {recursive: true});
        fs.writeFileSync(path.join(output, 'frames', 'wide-after.png'), image.toPNG());
      }
      await press('Jog and commit');
      await act('deactivate', 'Deactivate tool', async () => { await number('Action duration', .1); });
      await act('withdraw', 'Withdraw tool', async () => { await number('Action duration', 1); });
      await act('place', 'Place tool', line);
      await act('move', 'Move tool', async () => {
        await number('Tool position R', 42.857462249521795); await number('Tool position A', 37.02336985972744); await number('Tool position S', 35.258183189143665);
        await number('Action duration', 2.94);
      });
      if (stills) await still('after-sequence');
      }
      report.final = await accepted();
      report.passed = !report.finalStateDropped;
      if (trials) {
        const run = report.manipulation[0];
        const rows = run.liveRender.inputToVisible.byKind;
        report.manipulationChecks = {finalStateShown: run.finalStateShown,
          eachKindMeasured: Object.values(rows).every(row => row.inputs === 0 || row.measured > 0)};
        report.passed &&= Object.values(report.manipulationChecks).every(Boolean);
      } else if (gripPlan) {
        const grip = report.manipulation[0];
        report.manipulationChecks = {allTrustedControlsObserved: grip.missingTrusted.length === 0,
          tissueHeld: grip.grip.acquiredCells.length > 0,
          ...(heldSourceCell === null ? {} : {expectedSourceCellHeld: grip.grip.acquiredCells.includes(heldSourceCell)}),
          ...(withdrawNotches === 1 ? {} : {boundedWithdrawalCompleted: grip.withdrawal?.reached.length === withdrawNotches &&
            grip.inputs.filter(input => input.name.startsWith('grip-withdraw-') && input.fenceAt !== null).length === withdrawNotches}),
          heldTissueDeformed: (grip.grip.maxHeldCellChange?.changeMm ?? 0) > 1e-4,
          matchingCamera: grip.grip.matchingCamera,
          gripNeutralized: grip.grip.neutralized,
          allSentStatesFenced: grip.delivery.sent > 0 && grip.delivery.sent === grip.delivery.fenced};
        report.passed &&= Object.values(report.manipulationChecks).every(Boolean);
      } else if (sandboxMode && sessionMode) {
        // The harness ran to its end. Whether the gates hold is the gate block's answer, not this run's exit code.
        report.manipulationChecks = {sessionCompleted: !report.sandboxSession.error && report.sandboxSession.completed === true,
          gatesEvaluated: Array.isArray(report.sandboxSession.gates) && report.sandboxSession.gates.length > 0,
          // A cut that removed nothing, or a step that was blocked, fails the run and not only its row.
          stepsDone: Object.values(report.sandboxSession.steps ?? {}).every(step => step.ok !== false)};
        report.passed &&= Object.values(report.manipulationChecks).every(Boolean);
      } else if (sandboxMode && stillsPlan) {
        report.manipulationChecks = {stillsTaken: (report.sandboxStills ?? []).length === stillsPlan.length,
          nativeEngine: report.sandboxStills?.every(r => r.native?.engine === 'native') ?? false};
        report.passed &&= report.manipulationChecks.stillsTaken;
      } else if (sandboxMode && accessCheck) {
        report.manipulationChecks = {accessCheckCompleted: !report.sandboxAccess.error};
        report.passed &&= Object.values(report.manipulationChecks).every(Boolean);
      } else if (sandboxMode && bringCheck) {
        report.manipulationChecks = {bringCheckCompleted: !report.sandboxBring.error};
        report.passed &&= Object.values(report.manipulationChecks).every(Boolean);
      } else if (sandboxMode && usabilityMode) {
        report.manipulationChecks = {usabilityCompleted: !report.sandboxUsability.error};
        report.passed &&= Object.values(report.manipulationChecks).every(Boolean);
      } else if (sandboxMode) {
        report.manipulationChecks = {...report.sandbox.checks, sessionCompleted: !report.sandbox.error};
        report.passed &&= report.sandbox.passed === true;
      } else if (episodeMode) {
        const e = report.episode, m = e.measured;
        const acceptedGoal=(goal,slot)=>e.outcomes.some(o=>o.episodeId===m?.episodeId&&o.setSeq!==null&&o.goal===goal&&o.slot===slot&&o.outcomeClass==='accepted');
        const start=e.startDisplay?.recorded,end=e.endDisplay?.recorded;
        const removal=(end?.subSamples??end?.cells??0)-(start?.subSamples??start?.cells??0);
        report.manipulationChecks = {sessionCompleted: !e.error&&!m?.failure, episodeRan: !!m && m.poses > 0, goalsSent: !!m && m.meter.inputs > 0,
          physicalCoverage:cutRevisit?require('./live-episode-session.cjs').cutRevisitCoverage(e):e.coverage.passed,
          bothHandsMoved:['left','right'].every(slot=>e.phases.some(p=>p.slot===slot&&p.maxMm>.1)),
          cutActivated:acceptedGoal('activate','right'),cutReleased:acceptedGoal('deactivate','right'),
          carved:removal>0,exchanged:e.outcomes.some(o=>o.goal==='exchange'&&o.slot==='left'&&o.outcomeClass==='accepted'&&o.confirmed),
          withdrew:acceptedGoal('withdraw','right'),returned:acceptedGoal('place','right')&&e.outcomes.some(o=>o.phase==='return-to-field'&&
            o.outcomeClass==='accepted'&&o.inserted&&o.travelTowardFieldMm>1),
          handCardsAgree:e.outcomes.filter(o=>o.handCard).every(o=>o.handCard.matched),
          endedCleanly:!!e.endDisplay&&e.ends?.length===1&&e.ends[0].episodeId===m?.episodeId&&!e.ends[0].failure&&
            e.ends[0].summary?.status==='stopped'&&e.ends[0].summary.stateId===e.endDisplay.stateId};
        const approach = e.outcomes.find(o => o.phase === 'inactive-approach');
        if (approach) report.manipulationChecks.approached = cutRevisit ? approach.outcomeClass==='accepted'&&approach.travelMm>.1 :
          m?.meter.matches.some(row => row.seq === approach.setSeq && row.episodeId === approach.episodeId && row.slot === approach.slot && row.effect === 'move');
        if(recordMs>0&&!cutRevisit)report.manipulationChecks.videoDuration=e.recording.seconds>=scenarioSeconds;
        if(cutRevisit) {
          delete report.manipulationChecks.bothHandsMoved;
          delete report.manipulationChecks.exchanged;
          delete report.manipulationChecks.cutActivated;
          delete report.manipulationChecks.cutReleased;
          const operative = e.recording?.milestoneStills.filter(still=>still.view==='operative') ?? [];
          const first = operative[0]?.camera;
          report.manipulationChecks.operativeCameraStable = operative.length===6 && !!first &&
            operative.every(({camera})=>camera&&['position','target','up'].every(key=>
              camera[key].every((value,i)=>Math.abs(value-first[key][i])<1e-4)));
        }
        if(saveReopen){
          report.manipulationChecks.savedReopenedContinued=!!report.persistence?.continued&&!report.persistence?.error;
          report.manipulationChecks.reopenedCavity=report.persistence?.reopened?.removedSubSamplesSinceStart>0;
        }
        report.passed &&= Object.values(report.manipulationChecks).every(Boolean);
      } else if (scenario) {
        const sc = report.scenario;
        report.manipulationChecks = {sessionCompleted: sc.completed === true, gesturesRan: sc.gestures.length > 0,
          configurationAsRequested: configuration === 'current' || sc.final?.integrated?.status?.complete === true};
        report.passed &&= sc.completed === true;
      } else if (continuous) {
        const carve = report.manipulation.find(r => r.kind === 'cusa');
        const suction = report.manipulation.find(r => r.kind === 'suction');
        const actInput = carve?.inputs.find(r => r.name === 'act');
        const advancing = carve?.inputs.find(r => r.name === 'advance');
        report.manipulationChecks = {
          pointerMovedTool: !!carve?.inputs.some(r => r.name.startsWith('drag-') && r.fenceAt !== null),
          keyboardAdvancedTool: !!carve?.inputs.some(r => r.name === 'advance' && r.fenceAt !== null),
          keyboardReversedTool: !!carve?.inputs.some(r => r.name === 'reverse' && r.fenceAt !== null),
          activationChangedDuringMotion: !!actInput?.loopId && actInput.loopId === advancing?.loopId &&
            actInput.inputSeq > advancing.inputSeq,
          allTrustedControlsObserved: report.manipulation.every(r => r.missingTrusted.length === 0),
          carved: (carve?.effect.removedSubSamples ?? 0) > 0,
          aspirated: !plan.suction || (suction?.effect.netLiquidChangeMm3 ?? 0) < 0,
          allSentStatesFenced: report.manipulation.length > 0 && report.manipulation.every(r => r.delivery.sent > 0 && r.delivery.fenced === r.delivery.sent),
        };
        report.passed &&= Object.values(report.manipulationChecks).every(Boolean);
      }
      if (continuous && report.loops.some(loop => loop.display)) {
        const acknowledged = report.loops.every(loop => loop.display?.status === 'acknowledged');
        report.manipulationChecks.terminalStreamAcknowledged = acknowledged;
        report.passed &&= acknowledged;
      }
      report.viewDeltaEvents = await js('window.viewDeltaEvents');
      report.stages = sidecar.stages;
      report.sidecarLifecycle = sidecar.lifecycle;
      assert(shown || !win.isVisible() && !report.windowShown);
      persist();
      console.log(paper, report.passed ? 'passed' : 'EVIDENCE CHECK FAILED');
      traceShutdown('receipt-persisted');
      detachInputDebugger();
      traceShutdown('debugger-detached');
      await sidecar.stop();
      traceShutdown('sidecar-stopped');
      app.exit(report.passed ? 0 : 2);
    } catch (error) {
      report.error = String(error.stack ?? error);
      report.failureState = await js(`(()=>{const d=document.querySelector('[data-accepted-tools]')?.dataset??{};return {panel:document.querySelector('.surgical-panel')?.dataset.stateId,
        drawn:d.surgicalStateId,deferredPending:d.deferredPending,surfacesPending:document.querySelector('.rl-viewer')?.dataset.surfacesPending,
        loading:!!document.querySelector('.viewer-loading'),hold:document.querySelector('[data-practice-hold]')?.dataset.practiceHold,
        live:(window.liveLoopEvents??[]).slice(-6)};})()`).catch(e => String(e));
      report.body = await js('document.body.innerText.slice(0,6000)').catch(() => null);
      report.stages = sidecar.stages;
      try { fs.writeFileSync(path.join(output, 'failure.png'), (await wc.capturePage(undefined, {stayHidden: true, stayAwake: true})).toPNG()); } catch {}
      console.error(error);
      try { detachInputDebugger(); } catch {}
      await sidecar.stop().catch(() => {});
      persist(); app.exit(1);
    }
  });
});
app.on('quit', () => {
  traceShutdown('profile-cleanup-started');
  fs.rmSync(scratch, {recursive: true, force: true});
  traceShutdown('profile-cleanup-finished');
});
require(main);
