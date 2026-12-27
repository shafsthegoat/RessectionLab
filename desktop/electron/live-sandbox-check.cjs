'use strict';
// The --sandbox check: pause, resume, leave, return and Reset through the production controls.

const assert = require('node:assert/strict');
const {install} = require('./live-session-page.cjs');
const {delay, keyCodes} = require('./live-session-tools.cjs');

/** --sandbox of verify-live-practice.cjs: the Sandbox mode of Rehearse driven through its production controls with trusted
 * CDP input. The app was launched with `--sandbox` on a prepared start, so the idle episode is already running (the episode
 * harness `install` was put in the page before it started). Steps, in order: five seconds with no input; a trusted drag, a
 * held advance to contact and a held apply; Pause (clock frozen three seconds) and Resume; two hands (Tab, the tool tray by
 * trusted click, a retained retractor hold while the right hand cuts, a tray change that withdraws first, the card's reason
 * for a tool that did nothing, the fade); leaving the tab and returning (the clock continues, the state is kept); Reset (the
 * starting state id, clock zero, holds gone, the cut gone from the view); a second cut and Reset; Reset while paused. Every result is a named check; nothing is inferred from a state the user could not see. */
async function sandbox({js, q, press, until, wait, send, byName, choose, hand, shot, ipcRows, log, idleSeconds = 5}) {
  const out = {steps: [], checks: {}, stills: [], error: null, idleSeconds};
  const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
    windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1]});
  const check = (name, value, evidence) => { out.checks[name] = !!value; out.steps.push({name, passed: !!value, ...(evidence === undefined ? {} : {evidence})});
    log('sandbox', name, value ? 'ok' : 'FAILED'); return !!value; };
  const ui = () => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,
    baseline:s.dataset.sandboxBaseline,episode:s.dataset.episodeId??null,text:s.querySelector('.sandbox-status')?.textContent??''}:null})()`);
  const episode = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;const n=r.poses.newest;
    return {id:r.id,engine:r.log.started?(r.log.started.engine??'python'):null,paused:r.paused,poses:r.log.poses.length,sent:r.log.sent.filter(s=>s.command==='setGoal').length,
      newest:n?{revision:n.quantum,simulatedS:n.simulatedS,flags:n.flags,right:n.slots.right,left:n.slots.left}:null}})()`);
  const removal = () => js('window.__episodeHarness.lastDrawnFrame?.removal??null');
  // The engine's own removal effects matched to drawn frames (the episode meter), counted per episode.
  const removalEffects = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;return r?r.meter.summary().matches.filter(m=>m.effect==='removal'&&m.episodeId===r.id).length:0})()`);
  const steering = () => js(`document.querySelector('[aria-label="Live manipulation"]')?.dataset.steerEngaged??null`);
  const exists = label => js(`!!(${byName(label)})`);
  const running = async () => (await ui())?.run === 'running';
  const field = () => js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();
    return {x:Math.round(r.x+r.width/2),y:Math.round(r.y+r.height/2)}})()`);
  const mouse = (type, x, y, buttons = 0) => send('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' && !buttons ? 'none' : 'left', buttons, clickCount: type === 'mouseMoved' ? 0 : 1});
  const now = () => js('performance.now()');
  const still = async name => { const row = await shot(name); out.stills.push(row); return row; };
  try {
    await js('void(window.__episodeHarness.rightPoses=new Map())');   // the harness draws-frame record needs it
    await wait(async () => (await running()) && !!(await episode())?.newest, 'Sandbox running with a pose', 300000);
    await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")&&window.__episodeHarness.frames>3'), 'viewer settled', 180000);
    await delay(1500);
    const start = await ui(), startEpisode = await episode(), startRemoval = await removal();
    out.start = {ui: start, episodeId: startEpisode.id, engine: startEpisode.engine, removal: startRemoval, right: startEpisode.newest?.right, left: startEpisode.newest?.left};
    check('opensRunning', start.run === 'running' && start.baseline === 'retained' && start.mode === 'operate', start);
    check('noSaveOrAddData', !await exists('Save') && !await exists('Add data'));
    check('replayAndProcedureControlsHidden', !await js(`/Replay controls|Place tool|Move tool|Apply tool|Activate tool|Observe interval|Jog and commit|Resume saved state/.test(document.querySelector('.surgical-panel')?.innerText??'')`));
    check('operateTakesInstrumentWithoutClick', !await exists('Take instrument') && await steering() === 'on', {steering: await steering()});
    await still('01-start');

    // 1. Physics evolves with no input.
    const idle0 = await episode(), t0 = await now();
    await delay(idleSeconds * 1000);
    const idle1 = await episode(), seconds = (await now() - t0) / 1000;
    const advanced = idle1.newest.simulatedS - idle0.newest.simulatedS, poseCount = idle1.poses - idle0.poses;
    out.idle = {wallSeconds: seconds, simulatedSeconds: advanced, poses: poseCount, ticksPerSecond: poseCount / seconds,
      simulatedOverWall: advanced / seconds, goalsSent: idle1.sent};
    check('idleTicksWithNoInput', poseCount >= 20 && advanced >= 1 && idle1.sent === 0, out.idle);
    check('statusShowsClock', /simulated/.test((await ui()).text), (await ui()).text);
    await still('02-idle');

    // 2. Steer: a trusted drag, a held advance to contact, a held apply.
    const cut = async label => {
      await hand('right');
      const before = await removal(), effects0 = await removalEffects(), pose0 = (await episode()).newest.right.position;
      const p = await field();
      await mouse('mouseMoved', p.x, p.y);
      await mouse('mousePressed', p.x, p.y, 1);
      // The recorded standoff plan's own small drags (7 px steps), then a short advance and a held apply while advancing.
      for (const dx of [7, 7, 14]) { await mouse('mouseMoved', p.x + dx, p.y, 1); await delay(275); }
      await mouse('mouseReleased', p.x + 14, p.y, 0);
      await delay(400);
      const dragged = Math.hypot(...(await episode()).newest.right.position.map((v, i) => v - pose0[i]));
      await keyTo('KeyW', true);
      await delay(600);
      await keyTo('Space', true);
      await delay(3500);
      await keyTo('Space', false);
      await keyTo('KeyW', false);
      const contact = !!(await js('window.__episodeHarness.firstRightContact?.at'));
      await keyTo('KeyS', true); await delay(1100); await keyTo('KeyS', false);
      await delay(1500);
      const after = await removal();
      const effect = {label, dragMm: dragged, contact, engineRemovalEffects: (await removalEffects()) - effects0, removedSubSamples: (after?.subSamples ?? 0) - (before?.subSamples ?? 0), removedCells: (after?.cells ?? 0) - (before?.cells ?? 0), before, after};
      if (out.start.engine === 'native') effect.stroke = await js('window.__episodeHarness.strokes.at(-1)');
      out.steps.push({name: label, ...effect});
      return effect;
    };
    const first = await cut('cut-1');
    check('trustedDragMovedTool', first.dragMm > .2, first);
    check('heldApplyCut', first.engineRemovalEffects > 0 || first.removedSubSamples > 0 || first.removedCells > 0, first);
    await still('03-cut');

    // 3. Pause, frozen clock, Resume.
    const beforePause = await episode();
    await press('Pause');
    await wait(async () => (await ui())?.run === 'paused' && (await episode())?.paused === true, 'engine paused event', 15000);
    const p0 = await episode();
    await delay(3000);
    const p1 = await episode();
    check('pausedByEngineEvent', (await ui()).run === 'paused' && p1.paused === true, await ui());
    check('clockFrozenThreeSeconds', p1.newest.simulatedS === p0.newest.simulatedS && p1.poses === p0.poses && p1.newest.revision === p0.newest.revision, {p0, p1});
    check('noToolEnergisedWhilePaused', !p1.newest.right.active && !p1.newest.left.active && await steering() === 'off', {right: p1.newest.right.active, left: p1.newest.left.active, steering: await steering()});
    check('pausedHidesNothingButShowsResume', await exists('Resume') && !await exists('Pause'));
    await still('04-paused');
    await press('Resume');
    await wait(async () => (await ui())?.run === 'running' && (await episode())?.paused === false, 'engine resumed event', 15000);
    await delay(1500);
    const resumed = await episode();
    out.pause = {pausedAt: p0.newest.simulatedS, resumedAfterOneAndAHalfSeconds: resumed.newest.simulatedS, sentBefore: beforePause.sent};
    check('resumeContinuesWithoutCatchUp', resumed.newest.simulatedS > p0.newest.simulatedS && resumed.newest.simulatedS - p0.newest.simulatedS < 4, out.pause);
    check('resumeRearmsSteering', await steering() === 'on');
    await still('05-resumed');

    // 4. Two hands in one session, with trusted input only: Tab takes the left hand, the retractor comes from the tray and a
    // G hold is kept while the right hand cuts again; the right hand then changes to bipolar through the tray (the app
    // withdraws it first), and Space with nothing at its tips says why nothing happened on the hand's card.
    const handCard = (slot, what) => js(`(()=>{const e=document.querySelector('[aria-label="${slot} hand ${what}"]');return e?e.textContent.trim():null})()`);
    const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
    const pose = async slot => (await episode())?.newest?.[slot];
    const goalsSince = at => js(`(()=>{const r=globalThis.__resectionlabEpisode;return r?r.log.sent.filter(s=>s.at>=${at}&&s.command==='setGoal'&&s.slot).map(s=>({slot:s.slot,kind:s.goal.kind,instrument:s.goal.instrument??null,hasPath:!!s.goal.path,hasStroke:!!s.goal.pose,refused:!!s.refused,refusal:s.refusalReason??null})):[]})()`);
    const goalEnds = at => js(`window.__episodeHarness.goals.filter(g=>g.at>=${at}).map(g=>({slot:g.slot,goal:g.goal,status:g.status,outcomeClass:g.outcomeClass,reason:g.reason??null}))`);
    const watch = (selector, key) => js(`(()=>{window.__watch??={};const seen=window.__watch[${q(key)}]=new Set();(window.__watchStop??={})[${q(key)}]?.();
      const read=()=>{const e=document.querySelector(${q(selector)});if(e)seen.add(e.textContent.trim())};
      const observer=new MutationObserver(read);observer.observe(document.body,{subtree:true,childList:true,characterData:true});
      const timer=setInterval(read,25);window.__watchStop[${q(key)}]=()=>{observer.disconnect();clearInterval(timer)};return true})()`);
    const watched = key => js(`(()=>{window.__watchStop?.[${q(key)}]?.();return [...(window.__watch?.[${q(key)}]??[])]})()`);
    const holdKey = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
    out.twoHands = {};
    await keyTo('Tab', true); await keyTo('Tab', false);
    await wait(async () => (await selectedHand()) === 'left hand', 'Tab selects the left hand', 10000);
    check('tabTakesTheLeftHand', true, {selected: await selectedHand()});
    check('tabLeavesNoGoalOnTheRightHand', !(await pose('right')).active, {right: (await pose('right'))});
    const leftBefore = await pose('left');
    out.twoHands.leftBefore = leftBefore.instrument;
    const toolAt = await now();
    await press('Brain retractor');
    await wait(async () => (await pose('left'))?.instrument === 'brain_retractor', 'retractor exchanged into the left hand from the tray', 30000);
    // The change ends with the app bringing the new tool to the working point; steering before that would replace its goals.
    await wait(() => js(`!document.querySelector('[aria-label="Left hand progress"]')`), 'left tool change finished', 60000);
    const toolGoals = await goalsSince(toolAt);
    out.twoHands.retractorGoals = toolGoals;
    check('trayClickExchangedLeftHand', toolGoals.some(g => g.slot === 'left' && g.kind === 'exchange' && g.instrument === 'brain_retractor') && (await selectedHand()) === 'left hand', toolGoals);
    await wait(() => js(`document.querySelector('[aria-label="Left hand"]')?.textContent.includes('Brain retractor')`), 'left card names the retractor', 10000);
    await still('06-tray-retractor');
    // Bring the retractor into the field (a trusted drag, then a held advance) and take the hold with G.
    {
      const p = await field();
      await mouse('mouseMoved', p.x, p.y); await mouse('mousePressed', p.x, p.y, 1);
      for (const dx of [7, 7, 14]) { await mouse('mouseMoved', p.x + dx, p.y, 1); await delay(275); }
      await mouse('mouseReleased', p.x + 14, p.y, 0);
      await delay(400);
      // Advance until the retractor touches tissue (up to ten seconds), so the hold has something to take.
      for (let i = 0; i < 8 && !(await pose('left')).contact; i++) await holdKey('KeyW', 1000);
      // The blade lies across the field above the tissue. Tilt the shaft about its tip (Shift and an arrow), then advance along
      // the new axis, which carries the tip into depth; try one tilt, then the other, until the blade meets tissue.
      const tilted = {};
      for (const tilt of ['ArrowUp', 'ArrowDown']) {
        if ((await pose('left')).contact) break;
        await keyTo('ShiftLeft', true); await holdKey(tilt, 2000); await keyTo('ShiftLeft', false);
        tilted[tilt] = true;
        for (let i = 0; i < 8 && !(await pose('left')).contact; i++) await holdKey('KeyW', 1000);
        if (!(await pose('left')).contact) {
          for (let i = 0; i < 8; i++) await holdKey('KeyS', 1000);
          await keyTo('ShiftLeft', true); await holdKey(tilt === 'ArrowUp' ? 'ArrowDown' : 'ArrowUp', 2000); await keyTo('ShiftLeft', false);
        }
      }
      out.twoHands.leftTilts = tilted;
      await delay(800);
      out.twoHands.leftContactBeforeHold = (await pose('left')).contact;
    }
    const holdAt = await now();
    await holdKey('KeyG', 120);
    await wait(async () => (await goalEnds(holdAt)).some(g => g.slot === 'left' && g.goal === 'hold'), 'hold goal ended', 20000);
    await delay(1000);
    const holdGoal = (await goalsSince(holdAt)).find(g => g.kind === 'hold'), holdEnd = (await goalEnds(holdAt)).find(g => g.goal === 'hold');
    const leftHeld = await pose('left');
    out.twoHands.hold = {sent: holdGoal, end: holdEnd, held: leftHeld.held, grip: leftHeld.grip, card: await handCard('Left', 'holding'), effect: await handCard('Left', 'last effect')};
    check('holdGoalWithoutPath', !!holdGoal && !holdGoal.hasPath && !holdGoal.refused, out.twoHands.hold);
    check('holdCardIsHonest', leftHeld.held ? /Holding/.test(out.twoHands.hold.card ?? '') : /nothing was held|Refused/.test(out.twoHands.hold.effect ?? ''), out.twoHands.hold);
    await still('07-hold');
    await keyTo('Tab', true); await keyTo('Tab', false);
    await wait(async () => (await selectedHand()) === 'right hand', 'Tab selects the right hand again', 10000);
    const withHold = await cut('cut-with-hold');
    const leftAfter = await pose('left');
    out.twoHands.cutWithHold = {removedSubSamples: withHold.removedSubSamples, effects: withHold.engineRemovalEffects, leftHeld: leftAfter.held, leftBefore: leftHeld.held};
    check('rightCutsWhileLeftHolds', (withHold.engineRemovalEffects > 0 || withHold.removedSubSamples > 0 || withHold.removedCells > 0) && leftAfter.held === leftHeld.held, out.twoHands.cutWithHold);
    out.twoHands.rightEffect = await handCard('Right', 'last effect');
    await still('08-cut-with-hold');
    // Right hand to bipolar through the tray: the app withdraws it first and says each step.
    const swapAt = await now();
    await watch('[aria-label="Right hand progress"]', 'rightProgress');
    await press('Bipolar forceps');
    await wait(async () => (await pose('right'))?.instrument === 'bipolar_forceps', 'bipolar exchanged into the right hand from the tray', 60000);
    await wait(() => js(`!document.querySelector('[aria-label="Right hand progress"]')`), 'right tool change finished', 60000);
    const progress = await watched('rightProgress'), swapGoals = (await goalsSince(swapAt)).filter(g => g.slot === 'right').map(g => g.kind);
    out.twoHands.swap = {goals: swapGoals, progress, stillHeld: (await pose('left')).held};
    check('trayWithdrawsThenExchanges', JSON.stringify(swapGoals.filter(k => k === 'withdraw' || k === 'exchange')) === '["withdraw","exchange"]', out.twoHands.swap);
    check('trayShowsEachStep', progress.includes('Withdrawing…') && progress.includes('Exchanging…'), progress);
    check('otherHandKeepsItsHoldDuringTheSwap', out.twoHands.swap.stillHeld === leftHeld.held, out.twoHands.swap);
    await still('09-bipolar');
    // Space with nothing between the tips: the card says why nothing happened, in the engine's words.
    {
      await delay(500);
      const p = await field();
      await mouse('mouseMoved', p.x, p.y); await mouse('mousePressed', p.x, p.y, 1);
      for (const dx of [-7, -7, -14]) { await mouse('mouseMoved', p.x + dx, p.y, 1); await delay(275); }
      await mouse('mouseReleased', p.x - 14, p.y, 0);
      await holdKey('KeyW', 2500);
    }
    // Hold Space until the engine answers this apply, then read the card: it must say what that row says, in either case.
    const rightRows = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;return r?[...r.effectsBySeq.values()].filter(e=>e.slot==='right').slice(-8):[]})()`);
    const seqBefore = Math.max(0, ...(await rightRows()).map(e => e.inputSeq));
    const answer = async () => (await rightRows()).filter(e => e.operation === 'apply' && e.inputSeq > seqBefore).at(-1);
    await keyTo('Space', true);
    await wait(async () => !!(await answer()), 'the engine answered the bipolar apply', 15000);
    await delay(600);
    const applied = await answer();
    out.twoHands.bipolarEffect = await handCard('Right', 'last effect');
    out.twoHands.bipolarRows = await rightRows();
    out.twoHands.bipolarPose = await pose('right');
    await keyTo('Space', false);
    const said = applied.electricalJ > 0 ? /^Delivered [\d.e-]+ J of heat/ : applied.status === 'refused' || applied.status === 'rejected' ? /^Refused: / : /^Nothing happened: /;
    check('noEffectReasonOnTheCard', said.test(out.twoHands.bipolarEffect ?? ''), {card: out.twoHands.bipolarEffect, applied});
    check('statusLineCarriesNoOutcomeWords', !/Accepted|Contact limit|Refused|Nothing happened/.test((await ui()).text), (await ui()).text);
    await still('10-bipolar-space');
    await delay(7000);
    check('effectFadesToNeutral', (await handCard('Right', 'last effect')) === null, await handCard('Right', 'last effect'));

    // 4b. Leave for Anatomy and come back: the clock continues from where it was, and the state is retained.
    const clockSeconds = () => js(`(()=>{const v=document.querySelector('[aria-label="Sandbox controls"]')?.dataset.simSeconds;return v===undefined?null:Number(v)})()`);
    const chip = () => js(`document.querySelector('.practice-hud summary span')?.textContent.trim()??null`);
    const chipText = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
    await press('Pause');
    await wait(async () => (await ui())?.run === 'paused', 'paused before leaving', 15000);
    await delay(500);
    const beforeLeave = {clock: await clockSeconds(), chip: await chip(), right: (await pose('right')).instrument, left: (await pose('left')), id: (await episode()).id};
    out.leave = {before: beforeLeave};
    check('chipAndPanelAgreeWhilePaused', beforeLeave.chip === chipText(beforeLeave.clock), beforeLeave);
    check('clockIsSessionTimeNotEpisodeTime', beforeLeave.clock > 20, beforeLeave);
    await press('3D workspace');
    await delay(2500);
    check('noSandboxControlsInAnatomy', !await js('!!document.querySelector("[aria-label=\\"Sandbox controls\\"]")'));
    await press('Sandbox');
    await wait(async () => (await ui())?.run === 'paused', 'back in the Sandbox, paused', 20000);
    const returned = await ui();
    out.leave.returned = returned.text;
    check('returnedStateReadsSimplyPaused', /^Paused\b(?! ·.*stopped)/.test(returned.text) && !/simulation stopped/.test(returned.text), returned.text);
    check('returnShowsResume', await exists('Resume'));
    const clockReturned = await clockSeconds();
    check('clockKeptAcrossLeaving', Math.abs(clockReturned - beforeLeave.clock) < 1.5, {before: beforeLeave.clock, after: clockReturned});
    await press('Resume');
    await wait(async () => (await ui())?.run === 'running', 'running after return', 20000);
    await delay(2500);
    const afterResume = {clock: await clockSeconds(), right: (await pose('right'))?.instrument, left: await pose('left'), chip: await chip()};
    out.leave.after = afterResume;
    check('clockContinuesAfterReturn', afterResume.clock > clockReturned && afterResume.clock - clockReturned < 8, {clockReturned, afterResume});
    check('stateRetainedAcrossLeaving', afterResume.right === 'bipolar_forceps' && afterResume.left.instrument === 'brain_retractor' && afterResume.left.held === beforeLeave.left.held, {beforeLeave, afterResume});
    check('chipAndPanelAgreeRunning', Math.abs(afterResume.clock - (Number(afterResume.chip.split(':')[0]) * 60 + Number(afterResume.chip.split(':')[1]))) < 2.5, afterResume);
    await still('11-returned');

    // 4c. Grasp and extract, now that the engine accepts both goals: the left hand changes to the tumor forceps through the tray,
    // G takes a grasp and X extracts what it holds (with nothing held X says so and sends nothing).
    {
      await keyTo('Tab', true); await keyTo('Tab', false);
      await wait(async () => (await selectedHand()) === 'left hand', 'Tab selects the left hand for the grasp', 10000);
      // After the retained-hold checks, clear the grasp corridor. Exchanging under load
      // would leave the old blade at the very site the forceps are asked to enter.
      // G belongs to the manipulation pad. Use it before the withdraw button takes focus.
      if (out.start.engine === 'native' && (await pose('left')).held) {
        await holdKey('KeyG', 120);
        await wait(async () => !(await pose('left')).held, 'retractor released before grasp', 20000);
      }
      if (out.start.engine === 'native' && (await pose('right')).inserted) {
        await press('Withdraw right hand');
        await wait(async () => !(await pose('right')).inserted, 'bipolar withdrawn before grasp', 30000);
        await wait(() => js(`!document.querySelector(".sandbox-hand-pick:disabled")`), 'withdrawal finished', 30000);
      }
      const graspAt = await now();
      await press('Tumor forceps');
      await wait(async () => (await pose('left'))?.instrument === 'tumor_forceps', 'tumor forceps exchanged into the left hand from the tray', 60000);
      await wait(() => js(`!document.querySelector('[aria-label="Left hand progress"]')`), 'left tool change finished', 60000);
      if (out.start.engine === 'native') {
        out.twoHands.graspApproach = {sites: await js(`window.__episodeHarness.bring.filter(e=>e.at>=${graspAt})`), ends: await goalEnds(graspAt),
          left: await pose('left'), right: await pose('right'), card: await handCard('Left', 'tool change stopped')};
        assert.ok(out.twoHands.graspApproach.left.inserted, out.twoHands.graspApproach.card ?? 'forceps did not arrive');
        // Stopped far short, against the skull or the other instrument, the card says to steer clear and press F: withdraw, point at the
        // tissue below the cut and bring the forceps there, as a person would.
        if (Number(/(\d+) mm short/.exec(out.twoHands.graspApproach.card ?? '')?.[1] ?? 0) > 10) {
          await press('Withdraw left hand');
          await wait(async () => !(await pose('left')).inserted, 'forceps withdrawn for a pointed bring', 30000);
          await wait(() => js(`!document.querySelector(".sandbox-hand-pick:disabled")`), 'withdrawal finished', 30000);
          const p = await field();
          await mouse('mouseMoved', p.x, p.y + 60);
          await holdKey('KeyF', 80);
          await delay(700);
          await wait(() => js(`!document.querySelector('[aria-label="Left hand progress"]')`), 'pointed bring finished', 60000);
          out.twoHands.graspApproach.pointed = {left: await pose('left'), card: await handCard('Left', 'tool change stopped'), effect: await handCard('Left', 'last effect')};
          assert.ok(out.twoHands.graspApproach.pointed.left.inserted, out.twoHands.graspApproach.pointed.effect ?? 'forceps did not arrive');
        }
        // The old working line runs into the cavity just cut with the right hand.
        // Move the open jaws to its neighbour before the full W advance and G.
        await holdKey('ArrowUp', 600);
        await delay(300);
        out.twoHands.graspApproach.adjacent = await pose('left');
      }
      // One closing of the jaws. The hand and its card are read together, before X: an extraction may end the hold it acts on.
      const close = async advanceMs => {
        const at = await now();
        await holdKey('KeyW', advanceMs);
        await delay(600);
        await holdKey('KeyG', 120);
        await wait(async () => (await goalEnds(at)).some(g => g.slot === 'left' && g.goal === 'grasp'), 'grasp goal ended', 20000);
        await delay(800);
        const hand = await pose('left'), card = await handCard('Left', 'holding'), effect = await handCard('Left', 'last effect');
        return {hand, held: hand.held, card, effect, sent: (await goalsSince(at)).find(g => g.kind === 'grasp'), end: (await goalEnds(at)).find(g => g.goal === 'grasp'),
          lost: await js(`window.__episodeHarness.holdsEnded.filter(e=>e.at>=${at}&&e.slot==='left')`)};
      };
      // The card must say what the engine did: a hold, a hold the engine reported lost, a refusal, or no purchase.
      const honest = g => g.held ? /Holding/.test(g.card ?? '') : g.lost.length ? /^(Hold ended|Grip lost) ·/.test(g.effect ?? '')
        : g.end?.status === 'refused' ? /^Refused/.test(g.effect ?? '') : /nothing was grasped/i.test(g.effect ?? '');
      const attempts = [await close(2500)];
      // Jaws closed on nothing are refused, and the card says to rest the open jaws on the tissue: move to the neighbour and try again.
      while (attempts.length < 3 && attempts.at(-1).end?.reason === 'NO_MATERIAL_BETWEEN_JAWS') { await holdKey('ArrowUp', 400); attempts.push(await close(1500)); }
      const grasped = attempts.at(-1);
      const extractAt = await now();
      await holdKey('KeyX', 120);
      await delay(1500);
      const extractSent = (await goalsSince(extractAt)).find(g => g.kind === 'extract');
      out.twoHands.grasp = {...grasped, attempts, extractSent, extractEnd: (await goalEnds(extractAt)).find(g => g.goal === 'extract') ?? null,
        padMessage: await js(`document.querySelector('.practice-hold-status')?.textContent??null`)};
      check('graspGoalAcceptedByTheEngine', !!grasped.sent && !grasped.sent.refused && !!grasped.end && grasped.end.status !== 'refused', out.twoHands.grasp);
      check('extractOnlyWhileHeld', grasped.held ? !!extractSent && !extractSent.refused : !extractSent && /Grasp tissue first/.test(out.twoHands.grasp.padMessage ?? ''), out.twoHands.grasp);
      check('graspCardIsHonest', attempts.every(honest), out.twoHands.grasp);
      await still('11b-grasp');
      await keyTo('Tab', true); await keyTo('Tab', false);
      await wait(async () => (await selectedHand()) === 'right hand', 'Tab back to the right hand', 10000);
    }

    // 5. Reset (state id of the start, cut gone, new episode), cut again, reset again.
    const startStateId = ipcRows().find(r => r.command === 'resumeSavedState')?.stateId;
    const reset = async (name, {paused = false} = {}) => {
      const before = await episode(), rows = ipcRows().filter(r => r.command === 'resetPractice').length;
      await press('Reset');
      check(name + 'Asks', await js(`/Reset discards everything done in this Sandbox session\./.test(document.querySelector('[aria-label="Sandbox controls"]')?.innerText??'')`));
      await press('Confirm reset');
      await wait(() => ipcRows().filter(r => r.command === 'resetPractice').length > rows, name + ' reply', 120000);
      await wait(async () => { const u = await ui(), e = await episode(); return u?.run === 'running' && e?.id && e.id !== before.id && !!e.newest; }, name + ' running again', 180000);
      await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")'), name + ' viewer settled', 120000);
      await delay(1500);
      const reply = ipcRows().filter(r => r.command === 'resetPractice').at(-1), now_ = await episode(), r = await removal();
      const row = {name, previousEpisode: before.id, episode: now_.id, replyStateId: reply.stateId, startStateId, removal: r, startRemoval: out.start.removal,
        newest: {left: now_.newest.left.instrument, right: now_.newest.right.instrument}, mode: (await ui()).mode, wasPaused: paused};
      out.steps.push(row);
      check(name + 'StateIdIsStart', reply.stateId === startStateId && !!startStateId, row);
      check(name + 'NewEpisodeId', now_.id !== before.id, row);
      check(name + 'CutGoneFromView', (r?.subSamples ?? 0) === (out.start.removal?.subSamples ?? 0) && (r?.cells ?? 0) === (out.start.removal?.cells ?? 0), row);
      check(name + 'InstrumentsAsAtStart', row.newest.left === out.start.left.instrument && row.newest.right === out.start.right.instrument, row);
      check(name + 'OperateRestored', row.mode === 'operate' && await steering() === 'on', row);
      const clockNow = await js(`(()=>{const v=document.querySelector('[aria-label="Sandbox controls"]')?.dataset.simSeconds;return v===undefined?null:Number(v)})()`);
      row.clock = clockNow; row.holds = {left: now_.newest.left.held || now_.newest.left.grip, right: now_.newest.right.held || now_.newest.right.grip};
      row.holdingText = await js(`[...document.querySelectorAll('.sandbox-holding')].map(e=>e.textContent)`);
      check(name + 'ClockBackToZero', clockNow !== null && clockNow < 6, row);
      check(name + 'HoldsGone', !row.holds.left && !row.holds.right && !row.holdingText.length, row);
      return row;
    };
    await reset('reset1');
    await still('13-reset-1');
    const second = await cut('cut-2');
    check('cutAgainAfterReset', second.engineRemovalEffects > 0 || second.removedSubSamples > 0 || second.removedCells > 0, second);
    await still('14-cut-2');
    await reset('reset2');
    await still('15-reset-2');

    // 6. Reset while paused.
    await press('Pause');
    await wait(async () => (await ui())?.run === 'paused', 'paused before reset', 15000);
    await reset('resetWhilePaused', {paused: true});
    await still('12-reset-paused');
    const refused = ipcRows().filter(r => r.command === 'resetPractice' && !r.stateId).length;
    check('noRefusedResets', refused === 0, refused);
  } catch (error) { out.error = String(error.stack ?? error); check('sessionCompleted', false, out.error); }
  // A requested native run can fall back to Python. Keep the actual engine and field omissions across resets.
  out.episodes = await js(`window.__episodeHarness.ends.map(({episodeId,summary})=>({episodeId,
    engine:summary?(summary.engine??'python'):null,ticks:summary?.ticks??null,unsupportedFields:summary?.unsupportedFields??null,
    nativeGate:summary?.nativeGate??null}))`).catch(() => null);
  const expected = process.env.RESECTIONLAB_SANDBOX_WORLD === 'python' ? 'python' : 'native';
  check('sandboxEngine', out.start?.engine === expected && out.start.ui.text.includes(expected === 'native' ? 'C++ engine' : 'Python engine') &&
    out.episodes?.length > 0 && out.episodes.every(e => e.engine === expected), {expected, started: out.start?.engine});
  out.passed = !out.error && Object.values(out.checks).every(Boolean);
  return out;
}


// ---- Free Sandbox session (--sandbox --session) ---------------------------------------------------------------------------
// A programme of minutes on the production Sandbox controls, measured with the episode's own meter. Everything the app is
// asked to do is a trusted mouse or keyboard event (tray clicks, Tab, Space, G, X, W/S, arrows, drags, the wheel, K through the
// Pause button, Reset and its inline confirmation). Targets come from the poses the engine accepted. The records are the
// renderer's (accepted poses, GPU fences, long tasks) and the episode's (goal ends, engine effects, one-second rate rows); the
// persistence rows come from the engine through the episode's requestView command, not from pixels.

module.exports = {sandbox};
