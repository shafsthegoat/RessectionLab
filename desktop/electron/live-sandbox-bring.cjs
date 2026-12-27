'use strict';
// The --usability and --bring-check drivers of the hidden Sandbox harness.

const {touching} = require('./live-sandbox-access.cjs');
const {shaft} = require('./live-scenario.cjs');
const {summarizeEpisode, installSessionRecorder} = require('./live-session-page.cjs');
const {delay, keyCodes, fieldCamera, centreClearance} = require('./live-session-tools.cjs');

async function sandboxUsability({js, q, press, until, wait, send, shot, ipcRows, log, size}) {
  const out = {steps: [], stills: [], size, error: null};
  const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
    windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1], ...(down && keyCodes[code][0].length === 1 ? {text: keyCodes[code][0]} : {})});
  const holdKey = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
  const mouse = (type, x, y, buttons = 0) => send('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' && !buttons ? 'none' : 'left', buttons, clickCount: type === 'mouseMoved' ? 0 : 1});
  const now = () => js('performance.now()');
  const ui = () => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,text:s.querySelector('.sandbox-status')?.textContent??''}:null})()`);
  const episode = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;const n=r.poses.newest;return {id:r.id,paused:r.paused,newest:n?{revision:n.quantum,simulatedS:n.simulatedS,right:n.slots.right,left:n.slots.left}:null}})()`);
  const pose = async slot => (await episode())?.newest?.[slot];
  const text = (label) => js(`(()=>{const e=document.querySelector('[aria-label=${q(label)}]');return e?e.textContent.trim():null})()`);
  const card = slot => js(`(()=>{const n=l=>{const e=document.querySelector('[aria-label="'+l+'"]');return e?e.textContent.trim():null};
    const cap=${q(slot[0].toUpperCase() + slot.slice(1))}+' hand';
    return {holding:n(cap+' holding'),depth:n(cap+' depth'),depthState:document.querySelector('[aria-label="'+cap+' depth"]')?.dataset.depthState??null,
      effect:n(cap+' last effect'),progress:n(cap+' progress'),stopped:n(cap+' tool change stopped'),keys:n('Keys of the selected tool'),
      chip:document.querySelector('.sandbox-depth-chip')?.textContent??null,chipState:document.querySelector('.sandbox-depth-chip')?.dataset.depthState??null,
      pad:document.querySelector('.practice-hold-status')?.textContent??null}})()`);
  const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
  const goalEnds = at => js(`window.__episodeHarness.goals.filter(g=>g.at>=${at}).map(g=>({slot:g.slot,goal:g.goal,status:g.status,outcomeClass:g.outcomeClass,reason:g.reason??null,at:g.at}))`);
  const field = () => js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();return {x:Math.round(r.x+r.width/2),y:Math.round(r.y+r.height/2),w:r.width,h:r.height,left:r.left,top:r.top}})()`);
  const still = async name => { const row = await shot(name); out.stills.push(row); return row; };
  const dist = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
  const step = (name, row) => { out.steps.push({name, ...row}); log('usability', name, JSON.stringify(row).slice(0, 300)); return row; };
  const selectHand = async slot => {
    if ((await selectedHand()) === slot + ' hand') return;
    await keyTo('Tab', true); await keyTo('Tab', false);
    await wait(async () => (await selectedHand()) === slot + ' hand', 'Tab selects the ' + slot + ' hand', 10000);
  };
  // The tool-change sequence of a hand ends when its progress line is gone and the new tool is in place.
  const changeDone = (slot, instrument) => wait(async () => {
    const c = await card(slot);
    return (await pose(slot))?.instrument === instrument && !c.progress;
  }, slot + ' tool change finished', 90000);
  // Advance with W until the cue says touching (or inside), recording what it said on the way.
  const advanceToTouching = async slot => {
    const seen = [], t0 = await now();
    for (let i = 0; i < 60; i++) {
      const c = await card(slot);
      if (!seen.length || seen.at(-1).text !== c.depth) seen.push({t: Math.round(await now() - t0), text: c.depth, state: c.depthState, chip: c.chip});
      if (c.depthState === 'touching' || c.depthState === 'inside') break;
      await holdKey('KeyW', 450); await delay(150);
    }
    return seen;
  };
  const tipOver = async slot => { const p = await pose(slot); return p ? {position: p.position, inserted: p.inserted, contact: p.contact, held: p.held, grip: p.grip, active: p.active, instrument: p.instrument} : null; };
  try {
    await js(`(${installSessionRecorder.toString()})(false, ${summarizeEpisode})`);
    await js(`document.addEventListener('surgical-episode-bodyhold',e=>(window.__bodyHoldLog??=[]).push(e.detail))`);
    await js('void(window.__episodeHarness.rightPoses=new Map())');
    await wait(async () => (await ui())?.run === 'running' && !!(await episode())?.newest, 'Sandbox running with a pose', 300000);
    await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")&&window.__episodeHarness.frames>3'), 'viewer settled', 180000);
    await delay(1500);
    const start = await episode();
    step('start', {left: await tipOver('left'), right: await tipOver('right'), cards: {left: await card('left'), right: await card('right')}});
    await still('u01-start');

    // (1) The left hand: Tab, tray -> Brain retractor (the new tool is brought to the working point by the change itself), then F again.
    await selectHand('left');
    const toolAt = await now();
    await press('Brain retractor');
    await wait(async () => (await pose('left'))?.instrument === 'brain_retractor', 'retractor exchanged', 90000);
    const exchangedAt = await now();
    const exchangeEnd = (await goalEnds(toolAt)).find(g => g.slot === 'left' && g.goal === 'exchange');
    await changeDone('left', 'brain_retractor');
    const brought = await tipOver('left');
    step('tray-retractor', {exchangeEndedAt: exchangeEnd?.at ?? null, broughtAfterExchangeS: (await now() - (exchangeEnd?.at ?? exchangedAt)) / 1000, goals: (await goalEnds(toolAt)).map(g => `${g.slot}:${g.goal}:${g.status}`),
      left: brought, rightTip: (await pose('right'))?.position, distToRightTip: brought?.position && (await pose('right'))?.position ? dist(brought.position, (await pose('right')).position) : null, card: await card('left')});
    await still('u02-retractor-brought');
    // F with the pointer outside the field: the hand's last tip / the other hand / the prepared site.
    const fAt = await now();
    await mouse('mouseMoved', 5, size[1] - 5);
    await holdKey('KeyF', 80);
    await delay(700);
    await wait(async () => !(await card('left')).progress, 'bring finished', 60000);
    const leftAt = await tipOver('left'), cam = await fieldCamera(js);
    // The working point of the left hand is the surface 4 mm ahead of its tip along the shaft; its own tip stands in for it here.
    step('F-left', {goals: (await goalEnds(fAt)).map(g => `${g.slot}:${g.goal}:${g.status}${g.reason ? ':' + g.reason : ''}`), left: leftAt, card: await card('left'),
      centre: leftAt?.position ? centreClearance(cam, leftAt.position, leftAt.position, shaft((await pose('left')).quaternion)) : null,
      note: await text('Left hand last effect')});
    // Advance to touching.
    const seen = await advanceToTouching('left');
    const beforeG = {cue: await card('left'), pose: await tipOver('left')};
    step('advance-left', {cueTrace: seen, atTouch: beforeG});
    await still('u03-left-touching');
    const holdAt = await now();
    await holdKey('KeyG', 120);
    await wait(async () => (await goalEnds(holdAt)).some(g => g.slot === 'left' && (g.goal === 'hold' || g.goal === 'grasp')), 'hold goal ended', 30000).catch(() => {});
    await delay(1200);
    const afterHold = await pose('left');
    step('G-left', {goals: await goalEnds(holdAt), held: afterHold?.held, grip: afterHold?.grip, cardAtG: beforeG.cue, cardAfter: await card('left')});
    await still('u04-left-hold');
    // Release if held, then withdraw the left hand so the right hand's tray change is not blocked by it.
    if (afterHold?.held || afterHold?.grip) { await holdKey('KeyG', 120); await delay(800); }

    // (2) The right hand: tray -> Membrane forceps, the pointer over the reflected dural flap, F, advance, G.
    await selectHand('right');
    const t2 = await now();
    await press('Membrane forceps');
    // The engine may refuse the CUSA's way out while the left blade is across it; the card says which hand to withdraw first. Follow it.
    await wait(async () => (await pose('right'))?.instrument === 'membrane_forceps' || !!(await card('right')).stopped, 'right tool change finished or stopped', 90000).catch(() => {});
    const stoppedCard = await card('right');
    if (stoppedCard.stopped) {
      step('tray-membrane-refused', {goals: (await goalEnds(t2)).map(g => `${g.slot}:${g.goal}:${g.status}${g.reason ? ':' + g.reason : ''}`), sentence: stoppedCard.stopped, card: stoppedCard});
      await still('u04b-refusal');
      await selectHand('left');
      await press('Withdraw left hand');
      await wait(async () => (await pose('left'))?.inserted === false, 'left withdrawn', 60000);
      step('left-withdrawn', {left: await tipOver('left'), card: await card('left')});
      await selectHand('right');
      await press('Membrane forceps');
    }
    await wait(async () => (await pose('right'))?.instrument === 'membrane_forceps', 'membrane forceps exchanged', 90000).catch(e => step('tray-membrane', {error: String(e)}));
    await changeDone('right', 'membrane_forceps').catch(() => {});
    step('tray-membrane', {goals: (await goalEnds(t2)).map(g => `${g.slot}:${g.goal}:${g.status}${g.reason ? ':' + g.reason : ''}`), right: await tipOver('right'), card: await card('right')});
    // Where the dural flap is on screen: the exposure body's centres through the field's camera.
    const flap = await js(`(()=>{const v=window.__episodeHarness.lastView,body=v?.operativeExposureV1?.bodies?.dura;if(!body)return null;
      const c=body.centersMm,n=c.length;if(!n)return {status:body.status,cells:0};const m=[0,1,2].map(i=>c.reduce((s,p)=>s+p[i],0)/n);
      const el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect();
      const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
      const f=norm(sub(pr.target,pr.position)),u0=pr.up,u=norm(sub(u0,f.map(x=>x*dot(u0,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
      const rel=sub(m,pr.position),depth=dot(rel,f),scale=(rect.height/2)/Math.tan(pr.verticalFovDeg*Math.PI/360)/depth;
      return {status:body.status,cells:n,heldBy:body.heldBy,centreMm:m,px:[rect.left+rect.width/2+dot(rel,r)*scale,rect.top+rect.height/2-dot(rel,u)*scale],rect:[rect.left,rect.top,rect.right,rect.bottom]}})()`);
    // The pixels of the field whose picked surface point (the viewer's own probe) lies at a dural cell: the pointer goes over the flap itself.
    // The pixels near the projection of the grip whose picked surface point (the viewer's own probe) lies at a dural cell: the pointer goes over the flap
    // itself. A 7 x 7 neighbourhood, one probe per 25 ms, so the episode is never starved (a dense scan of the whole pane starved it).
    const onFlap = flap?.cells ? await js(`(async()=>{const body=window.__episodeHarness.lastView.operativeExposureV1.bodies.dura,c=body.centersMm,g=body.gripMm,
      el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect(),out=[];
      const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
      const f=norm(sub(pr.target,pr.position)),u=norm(sub(pr.up,f.map(x=>x*dot(pr.up,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
      const rel=sub(g,pr.position),depth=dot(rel,f),scale=(rect.height/2)/Math.tan(pr.verticalFovDeg*Math.PI/360)/depth;
      const gx=rect.left+rect.width/2+dot(rel,r)*scale,gy=rect.top+rect.height/2-dot(rel,u)*scale;
      for(let j=-3;j<=3;j++)for(let i=-3;i<=3;i++){const x=Math.min(rect.right-20,Math.max(rect.left+20,gx+i*18)),y=Math.min(rect.bottom-20,Math.max(rect.top+20,gy+j*18));let hit=null,cover=null;
        document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'cover',x,y,reply:n=>{cover=n}}}));
        document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x,y,reply:p=>{hit=p}}}));
        if(hit&&!cover){let best=1e9;for(const q of c){const d=Math.hypot(q[0]-hit[0],q[1]-hit[1],q[2]-hit[2]);if(d<best)best=d;}
          if(best<2.2)out.push({x:Math.round(x),y:Math.round(y),mm:+best.toFixed(2),r:Math.hypot(hit[0]-g[0],hit[1]-g[1],hit[2]-g[2])});}
        await new Promise(r=>setTimeout(r,25));}
      return out.sort((a,b)=>a.r-b.r).slice(0,12)})()`) : [];
    const gripMm = await js(`window.__episodeHarness.lastView?.operativeExposureV1?.bodies?.dura?.gripMm??null`);
    step('flap', {...(flap ?? {error: 'no dural body in the exposure'}), gripMm, pixelsOnFlap: onFlap.length, firstPixels: onFlap.slice(0, 4)});
    if (flap?.px) {
      const pick = onFlap[0];
      const x = pick ? pick.x : Math.round(Math.min(flap.rect[2] - 20, Math.max(flap.rect[0] + 20, flap.px[0]))), y = pick ? pick.y : Math.round(Math.min(flap.rect[3] - 20, Math.max(flap.rect[1] + 20, flap.px[1])));
      step('flap-pointer', {pointer: [x, y], from: pick ? 'a pixel whose picked surface point lies at a dural cell' : 'the projection of the flap centre (no pixel picked a dural cell)'});
      await mouse('mouseMoved', x, y); await delay(300);
      const f2 = await now();
      await holdKey('KeyF', 80);
      await delay(700);
      await wait(async () => !(await card('right')).progress, 'right bring finished', 60000);
      const atFlap = await tipOver('right');
      step('F-right-flap', {pointer: [x, y], goals: (await goalEnds(f2)).map(g => `${g.slot}:${g.goal}:${g.status}${g.reason ? ':' + g.reason : ''}`), right: atFlap, card: await card('right'),
        tipToGripMm: gripMm && atFlap?.position ? dist(atFlap.position, gripMm) : null, pickedGripMm: onFlap[0]?.r ?? null, note: await text('Right hand last effect')});
      await still('u05-right-at-flap');
      // The grasp of a flap is taken from the stand-off: F put the tip 4 mm over the grip, the hint says "G takes the grip", and the closing stroke goes to
      // 1 mm past it. (Advancing with W first is not the flow: on the new start the forceps carries on through the flap and the cue never says touching at it.)
      step('keys-at-grip', {keys: (await card('right')).keys});
      const g2 = await now();
      await holdKey('KeyG', 120);
      await wait(async () => (await goalEnds(g2)).some(g => g.slot === 'right' && g.goal === 'grasp'), 'grasp goal ended', 30000).catch(() => {});
      await delay(1500);
      const held2 = await pose('right'), flapAfter = await js(`window.__episodeHarness.lastView?.operativeExposureV1?.bodies?.dura?.heldBy??null`);
      step('G-right', {goals: await goalEnds(g2), held: held2?.held, grip: held2?.grip, duraHeldBy: flapAfter, card: await card('right'),
        duraStatus: await js(`window.__episodeHarness.lastView?.operativeExposureV1?.bodies?.dura?.status??null`),
        tipToGripMm: gripMm && held2?.position ? dist(held2.position, gripMm) : null,
        displayedHeldBy: await js(`window.__episodeHarness.lastView?.operativeExposureV1?.bodies?.dura?.heldBy??null`),
        graspEffects: await js(`window.__episodeHarness.goals.filter(g=>g.goal==='grasp'&&g.slot==='right').map(g=>({setSeq:g.setSeq,status:g.status,reason:g.reason??null,effect:globalThis.__resectionlabEpisode?.effectOf(g.setSeq)??null,
          hand:globalThis.__resectionlabEpisode?.poses.newest?.slots?.right&&{held:globalThis.__resectionlabEpisode.poses.newest.slots.right.held,grip:globalThis.__resectionlabEpisode.poses.newest.slots.right.grip}}))`)});
      // The card learns of a flap held through the exposure bodies from the engine a moment after the grasp ends (a requestView of the exposure).
      const learnedAt = await now();
      await wait(async () => /flap/.test((await card('right')).holding ?? ''), 'the card says what the right hand holds', 15000).catch(() => {});
      step('G-right-card', {holding: (await card('right')).holding, effect: (await card('right')).effect, learnedAfterMs: Math.round(await now() - learnedAt), bodyHoldLog: await js('window.__bodyHoldLog??null'), keys: (await card('right')).keys,
        engineHeldBy: (await js(`window.__sandboxSession.view(['operativeExposureV1'])`).catch(() => null))?.exposure?.dura ?? null});
      await still('u06-right-grasp');
      if (/flap/.test((await card('right')).holding ?? '')) {
        // X is not offered for a flap (the engine's extraction takes only retained tissue): the hint does not list it and the key says so.
        const x2 = await now();
        await holdKey('KeyX', 120); await delay(1200);
        step('X-right', {hintHasX: /X extracts/.test((await card('right')).keys ?? ''), goals: (await goalEnds(x2)).filter(g => g.goal === 'extract'), status: await js(`document.querySelector('.practice-hold-status')?.textContent??null`)});
        const r2 = await now();
        await holdKey('KeyG', 120);
        await wait(async () => (await goalEnds(r2)).some(g => g.slot === 'right' && g.goal === 'release'), 'release goal ended', 20000).catch(() => {});
        await delay(1500);
        const truth = await js(`window.__sandboxSession.view(['operativeExposureV1'])`).catch(() => null);
        step('G-release', {goals: await goalEnds(r2), card: await card('right'), engineDura: truth?.exposure?.dura ?? null});
        await still('u07-right-released');
      }
    }
    // (3) A refusal in words: withdraw the right hand while the left one is inserted across its way, when the engine says so.
    const w = await now();
    await selectHand('left');
    step('final', {left: await tipOver('left'), right: await tipOver('right'), cards: {left: await card('left'), right: await card('right')}, ui: await ui()});
    await still('u08-final');
  } catch (error) {
    out.error = String(error.stack ?? error); log('usability', 'FAILED', out.error);
    // What the page saw up to the failure: the goals of both hands with their ends, and the renderer's long tasks.
    out.debug = await js(`({goals:window.__episodeHarness.goals.map(g=>({at:Math.round(g.at),slot:g.slot,goal:g.goal,status:g.status,outcomeClass:g.outcomeClass,reason:g.reason??null})),
      longTasks:(window.__episodeHarness.longTasks??[]).slice(-30).map(t=>({at:Math.round(t.at),ms:Math.round(t.ms)})),now:Math.round(performance.now())})`).catch(() => null);
  }
  out.passed = !out.error;
  return out;
}

// --sandbox --bring-check intact|exposed: Bring (F, the app's own control) to places the pointer is on that are not registered pial sites (unit W1).
// intact: the right hand's scalpel to the scalp under the pointer at three places. exposed: the CUSA cuts a short cavity, is withdrawn, and the
// left hand's suction is brought to the cavity floor under the pointer. Each Bring is timed from the key to the end of the card's progress line, the tip's
// distance to the pointed surface point is read from the accepted poses, and a still is taken.
async function sandboxBring({js, q, press, wait, send, shot, log, size, world}) {
  const out = {world, steps: [], stills: [], brings: [], size, error: null};
  const keyTo = (code, down) => send('dispatchKeyEvent', {type: down ? 'keyDown' : 'keyUp', code, key: keyCodes[code][0],
    windowsVirtualKeyCode: keyCodes[code][1], nativeVirtualKeyCode: keyCodes[code][1], ...(down && keyCodes[code][0].length === 1 ? {text: keyCodes[code][0]} : {})});
  const holdKey = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
  const mouse = (type, x, y) => send('dispatchMouseEvent', {type, x, y, button: type === 'mouseMoved' ? 'none' : 'left', buttons: 0, clickCount: 0});
  const now = () => js('performance.now()');
  const ui = () => js(`(()=>{const s=document.querySelector('[aria-label="Sandbox controls"]');return s?{run:s.dataset.sandboxRun,mode:s.dataset.sandboxMode,text:s.querySelector('.sandbox-status')?.textContent??''}:null})()`);
  const episode = () => js(`(()=>{const r=globalThis.__resectionlabEpisode;if(!r||r.finished)return null;const n=r.poses.newest;return {id:r.id,paused:r.paused,newest:n?{right:n.slots.right,left:n.slots.left}:null}})()`);
  const pose = async slot => (await episode())?.newest?.[slot];
  const cap = slot => slot[0].toUpperCase() + slot.slice(1) + ' hand';
  const text = label => js(`(()=>{const e=document.querySelector('[aria-label=${q(label)}]');return e?e.textContent.trim():null})()`);
  const progress = slot => text(cap(slot) + ' progress');
  const stopped = slot => text(cap(slot) + ' tool change stopped');
  const effect = slot => text(cap(slot) + ' last effect');
  const selectedHand = () => js(`[...document.querySelectorAll('.surgical-slots button')].find(b=>b.getAttribute('aria-pressed')==='true')?.querySelector('strong')?.textContent.trim()??null`);
  const selectHand = async slot => {
    if ((await selectedHand()) === slot + ' hand') return;
    await keyTo('Tab', true); await keyTo('Tab', false);
    await wait(async () => (await selectedHand()) === slot + ' hand', 'Tab selects the ' + slot + ' hand', 10000);
  };
  const goalEnds = at => js(`window.__episodeHarness.goals.filter(g=>g.at>=${at}).map(g=>({slot:g.slot,goal:g.goal,status:g.status,reason:g.reason??null,at:Math.round(g.at)}))`);
  const events = from => js(`(window.__episodeHarness.bring??[]).slice(${from}).map(e=>({...e,at:Math.round(e.at)}))`);
  const surfaceAt = (x, y) => js(`(()=>{let out=null,cover=null;const x=${x},y=${y};document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'cover',x,y,reply:n=>{cover=n}}}));if(!cover)document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x,y,reply:p=>{out=p}}}));return out})()`);
  const field = () => js(`(()=>{const r=document.querySelector('[data-accepted-tools][data-steer-projection]').getBoundingClientRect();return {left:r.left,top:r.top,w:r.width,h:r.height}})()`);
  const camera = () => js(`(()=>{const el=document.querySelector('[data-accepted-tools][data-steer-projection]'),pr=JSON.parse(el.dataset.steerProjection),rect=el.getBoundingClientRect();
    const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),norm=a=>{const l=Math.hypot(...a);return a.map(x=>x/l)};
    const f=norm(sub(pr.target,pr.position)),u=norm(sub(pr.up,f.map(x=>x*dot(pr.up,f)))),r=[f[1]*u[2]-f[2]*u[1],f[2]*u[0]-f[0]*u[2],f[0]*u[1]-f[1]*u[0]];
    return {position:pr.position,forward:f,up:u,right:r,fov:pr.verticalFovDeg,rect:[rect.left,rect.top,rect.right,rect.bottom]}})()`);
  const dist = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
  const still = async name => { const row = await shot(name); out.stills.push(row); return row; };
  const step = (name, row) => { out.steps.push({name, ...row}); log('bring-check', name, JSON.stringify(row).slice(0, 360)); return row; };
  const pixelOf = (cam, point) => {
    const rel = point.map((v, i) => v - cam.position[i]), dot = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0), depth = dot(rel, cam.forward);
    const scale = ((cam.rect[3] - cam.rect[1]) / 2) / Math.tan(cam.fov * Math.PI / 360) / depth;
    return {x: (cam.rect[0] + cam.rect[2]) / 2 + dot(rel, cam.right) * scale, y: (cam.rect[1] + cam.rect[3]) / 2 - dot(rel, cam.up) * scale};
  };
  /** F with the pointer on pixel `px`: from the key to the card's progress line going away (the hand brought), the plan the app made, the tip at the end. */
  const bring = async (slot, px, label) => {
    const from = (await js('(window.__episodeHarness.bring??[]).length')), t0 = await now(), goalFrom = t0;
    const under = await surfaceAt(Math.round(px.x), Math.round(px.y));
    await mouse('mouseMoved', Math.round(px.x), Math.round(px.y)); await delay(200);
    const keyAt = await now();
    await holdKey('KeyF', 60);
    await delay(500);
    let sawProgress = false;
    await wait(async () => {
      const p = await progress(slot);
      if (p) { sawProgress = true; return false; }
      return (await events(from)).some(e => e.event === 'surgical-bring-result') || (!sawProgress && (await now()) - keyAt > 3000);
    }, label + ' brought', 60000);
    const endAt = await now(), tip = await pose(slot), log_ = await events(from);
    const plan = log_.find(e => e.event === 'surgical-bring-plan'), site = log_.find(e => e.event === 'surgical-episode-working-site'), result = log_.findLast(e => e.event === 'surgical-bring-result');
    // the tool at the surface: its tip's distance to the surface point it was brought to (the stand-off is 4 mm) and how long the key to the tip at the stand-off took
    const reached = plan?.point && tip?.position ? dist(tip.position, plan.point) : null;
    const row = {label, slot, pointer: [Math.round(px.x), Math.round(px.y)], pointedRasMm: under, keyToEndS: (endAt - keyAt) / 1000, sawProgress,
      source: plan?.source ?? null, surface: site?.answer?.surface ?? plan?.surface ?? null, answer: site?.answer ?? null, planPoint: plan?.point ?? null, standoff: plan?.standoff ?? null,
      bringResult: result ? {ok: result.ok, message: result.message, reachedMm: result.reachedMm} : null, tip: tip ? {position: tip.position, inserted: tip.inserted, contact: tip.contact, instrument: tip.instrument} : null,
      tipToPointMm: reached, card: {effect: await effect(slot), stopped: await stopped(slot), progress: await progress(slot)}, goals: await goalEnds(goalFrom)};
    out.brings.push(row);
    return row;
  };
  try {
    await js(`(${installSessionRecorder.toString()})(false, ${summarizeEpisode})`);
    await js('void(window.__episodeHarness.rightPoses=new Map())');
    await wait(async () => (await ui())?.run === 'running' && !!(await episode())?.newest, 'Sandbox running with a pose', 300000);
    await wait(() => js('document.querySelector(".rl-viewer")?.dataset.surfacesPending==="0"&&!document.querySelector(".viewer-loading")&&window.__episodeHarness.frames>3'), 'viewer settled', 180000);
    await delay(1500);
    step('start', {right: await pose('right'), left: await pose('left'), ui: await ui()});
    await still('w1-start');
    const f = await field();
    // Places in the pane that the app's own pick reads as surfaces at least 20 mm apart.
    const grid = [[.5, .5], [.32, .38], [.68, .62], [.4, .72], [.64, .3], [.5, .25], [.5, .78], [.25, .6], [.75, .45]];
    const picked = [];
    for (const [fx, fy] of grid) {
      const px = {x: f.left + f.w * fx, y: f.top + f.h * fy}, hit = await surfaceAt(Math.round(px.x), Math.round(px.y));
      if (hit && picked.every(p => dist(p.hit, hit) >= 20)) picked.push({px, hit});
      if (picked.length === 3) break;
    }
    step('places', {picked: picked.map(p => ({px: [Math.round(p.px.x), Math.round(p.px.y)], hit: p.hit}))});
    if (world === 'intact') {
      await selectHand('right');
      for (let i = 0; i < picked.length; i++) {
        const row = await bring('right', picked[i].px, 'scalpel to the scalp, place ' + (i + 1));
        step('F-scalpel-' + (i + 1), row);
        await delay(800);
        await still('w1b-intact-scalpel-' + (i + 1));
      }
    } else {
      // The CUSA at its stand-off cuts a short cavity (Space applies, W feeds), is withdrawn, and the left hand's suction goes to the floor.
      await selectHand('right');
      const before = await pose('right');
      // 'exposed': one pass of the cutter and a raster of three rows (a narrow pocket). 'wide': the same strokes repeated at two depths in six rows 280 ms of ArrowUp
      // apart, a pocket wide enough for the suction's shaft; the extent is measured from the tip's own accepted poses, 5 mm of cutter tube more than they span.
      const trace = [];
      const sample = async () => { const p = await pose('right'); if (p?.position) trace.push(p.position); };
      const rowsOf = 3, passes = 1, up = 700;
      const plunges = [];   // the tip's accepted pose at the bottom of each plunge of the wide pocket
      if (world === 'wide') {
        // ordinary CUSA strokes: 3 x 3 plunges 1.6 mm apart (the tube is about 2.4 mm across, so neighbours overlap): Space and W for 4 s, S back out (Space off), then an arrow key
        // until the tip has moved 1.6 mm across the corridor, serpentine, so the openings run together into one pocket.
        const hold = async (code, ms) => { await keyTo(code, true); await delay(ms); await keyTo(code, false); };
        const stepAcross = async code => {
          const from = (await pose('right'))?.position;
          await keyTo(code, true);
          for (let i = 0; i < 40; i++) { await delay(100); const p = (await pose('right'))?.position; if (p && from && dist(p, from) >= 1.6) break; }
          await keyTo(code, false); await delay(200);
        };
        for (let row = 0; row < 3; row++) {
          for (let col = 0; col < 3; col++) {
            await keyTo('Space', true); await delay(250); await keyTo('KeyW', true); await delay(4000); await keyTo('KeyW', false); await keyTo('Space', false);
            await delay(300);
            const bottom = (await pose('right'))?.position; if (bottom) { plunges.push(bottom); trace.push(bottom); }
            await hold('KeyS', 4400); await delay(200);
            if (col < 2) await stepAcross(row % 2 ? 'ArrowLeft' : 'ArrowRight');
          }
          if (row < 2) await stepAcross('ArrowUp');
        }
      } else {
        await keyTo('Space', true); await delay(300);
        for (let pass = 0; pass < passes; pass++) {
          await holdKey('KeyW', 2000); await sample();
          for (let row = 0; row < rowsOf; row++) {
            const code = (row + pass) % 2 ? 'ArrowLeft' : 'ArrowRight';
            await keyTo(code, true);
            for (let t = 0; t < 2200; t += 300) { await delay(300); await sample(); }
            await keyTo(code, false);
            await holdKey('ArrowUp', up); await sample();
          }
        }
        await keyTo('Space', false);
      }
      await delay(800);
      const after = await pose('right');
      const axis0 = [-0.20436, 0.23227, 0.95094], mean = trace.reduce((m, p) => m.map((v, i) => v + p[i] / trace.length), [0, 0, 0]);
      const rel = trace.map(p => p.map((v, i) => v - mean[i])), depthAxis = rel.map(p => p.reduce((s2, v, i) => s2 + v * axis0[i], 0));
      const lateral = rel.map((p, k) => p.map((v, i) => v - depthAxis[k] * axis0[i]));
      // two lateral axes: the principal directions of the tip's travel across the corridor
      const dot = (a2, b2) => a2.reduce((s2, v, i) => s2 + v * b2[i], 0);
      const e1 = (() => { const c = [0, 0, 1]; const n = dot(c, axis0); const v = c.map((x, i) => x - n * axis0[i]); const l = Math.hypot(...v); return v.map(x => x / l); })();
      const e2 = [axis0[1] * e1[2] - axis0[2] * e1[1], axis0[2] * e1[0] - axis0[0] * e1[2], axis0[0] * e1[1] - axis0[1] * e1[0]];
      const span = e => { const v = lateral.map(p => dot(p, e)); return Math.max(...v) - Math.min(...v); };
      step('cut', {before: before?.position, after: after?.position, feedMm: before?.position && after?.position ? dist(before.position, after.position) : null, effect: await effect('right'),
        tipSpanMm: [span(e1), span(e2)], depthSpanMm: Math.max(...depthAxis) - Math.min(...depthAxis), samples: trace.length,
        approximateOpeningMm: [span(e1) + 2.4, span(e2) + 2.4]});
      // The pocket's own floor and wall (wide): the app's pick nearest the middle plunge's bottom, and nearest a point beside the corner plunge's bottom 2 mm up the wall.
      const near = async target => {
        const cam2 = await camera(), c0 = pixelOf(cam2, target);
        const got = await js(`(()=>{const c=${q(c0)},t=${q(target)};let best=null;
          for(let dx=-60;dx<=60;dx+=6)for(let dy=-60;dy<=60;dy+=6){const x=Math.round(c.x+dx),y=Math.round(c.y+dy);let p=null,cover=null;
            document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'cover',x,y,reply:n=>{cover=n}}}));
            if(!cover)document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x,y,reply:v=>{p=v}}}));
            if(p){const d=Math.hypot(p[0]-t[0],p[1]-t[1],p[2]-t[2]);if(!best||d<best.d)best={d,x,y,p};}}
          return best})()`);
        return got;
      };
      let wide = null;
      if (world === 'wide' && plunges.length >= 5) {
        const middle = plunges[4], corner = plunges[0], aim = [-0.20436, 0.23227, 0.95094];
        const outwardFromMiddle = corner.map((v, i) => v - middle[i]), len = Math.hypot(...outwardFromMiddle);
        const wallTarget = corner.map((v, i) => v + outwardFromMiddle[i] / len * 1.4 + aim[i] * 2.5);
        wide = {floor: await near(middle.map((v, i) => v + aim[i] * .6)), wall: await near(wallTarget), middle, corner, wallTarget};
      }
      // wide only: first with the CUSA still in the bore (the other instrument is the obstacle), then with it withdrawn by the ordinary Withdraw button.
      let blocked = null;
      if (wide && wide.floor) {
        await selectHand('left');
        blocked = await bring('left', {x: wide.floor.x, y: wide.floor.y}, 'suction to the cavity floor with the CUSA still in the bore');
        step('F-suction-floor-cusa-in-bore', blocked);
        await delay(600);
        await still('w1b-' + world + '-blocked-by-cusa');
        await selectHand('right');
      }
      await press('Withdraw right hand');
      await wait(async () => (await pose('right'))?.inserted === false, 'right withdrawn', 60000);
      await delay(1000);
      await still('w1b-' + world + '-cavity');
      // The cavity floor: of 48 x 48 places in the pane, the one whose displayed surface (the app's own pick) lies deepest below the surface 60 px around it; the wall:
      // the place in the pane, within 14 mm of that floor, whose height lies nearest half way between the floor and the rim around it.
      const deepest = wide ? {depth: null, x: wide.floor?.x, y: wide.floor?.y, p: wide.floor?.p, floorErrMm: wide.floor?.d, wall: wide.wall ? {x: wide.wall.x, y: wide.wall.y, p: wide.wall.p, errMm: wide.wall.d} : null, plunges: plunges.length}
        : await js(`(()=>{const f=${q(f)},up=[-0.20436,0.23227,0.95094],N=48,grid=[];
        const probe=(x,y)=>{let p=null,cover=null;document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'cover',x,y,reply:n=>{cover=n}}}));if(!cover)document.dispatchEvent(new CustomEvent('operative-surface-probe',{detail:{kind:'under',x,y,reply:v=>{p=v}}}));return p};
        for(let i=0;i<N;i++){grid.push([]);for(let j=0;j<N;j++){const x=Math.round(f.left+f.w*(i+.5)/N),y=Math.round(f.top+f.h*(j+.5)/N),p=probe(x,y);
          grid[i].push(p?{x,y,p,h:p[0]*up[0]+p[1]*up[1]+p[2]*up[2]}:null);}}
        let best=null;const R=2;
        for(let i=R;i<N-R;i++)for(let j=R;j<N-R;j++){const c=grid[i][j];if(!c)continue;
          const ring=[grid[i-R][j],grid[i+R][j],grid[i][j-R],grid[i][j+R]];if(ring.some(r=>!r))continue;
          const depth=ring.reduce((m,r)=>Math.max(m,r.h),-1e9)-c.h;
          if(!best||depth>best.depth)best={depth,x:c.x,y:c.y,p:c.p,h:c.h,i,j};}
        let wall=null;
        if(best){const rim=best.h+best.depth,mid=best.h+best.depth/2;
          for(let i=0;i<N;i++)for(let j=0;j<N;j++){const c=grid[i][j];if(!c)continue;
            const d=Math.hypot(c.p[0]-best.p[0],c.p[1]-best.p[1],c.p[2]-best.p[2]);if(d>14||d<2.5)continue;
            const err=Math.abs(c.h-mid);if(c.h>=best.h+.5&&c.h<=rim-.5&&(!wall||err<wall.err))wall={err,x:c.x,y:c.y,p:c.p,h:c.h};}}
        return {...best,wall}})()`);
      step('floor', {deepest});
      const px = {x: deepest.x, y: deepest.y};
      await selectHand('left');
      const row = await bring('left', px, 'suction to the cavity floor');
      step('F-suction-floor', row);
      await delay(800);
      await still('w1b-' + world + '-suction-floor');
      if (deepest.wall) {
        const wallRow = await bring('left', {x: deepest.wall.x, y: deepest.wall.y}, 'suction to the cavity wall');
        step('F-suction-wall', wallRow);
        await delay(800);
        await still('w1b-' + world + '-suction-wall');
      }
    }
  } catch (error) {
    out.error = String(error.stack ?? error); log('bring-check', 'FAILED', out.error);
    out.debug = await js(`({goals:window.__episodeHarness.goals.map(g=>({at:Math.round(g.at),slot:g.slot,goal:g.goal,status:g.status,reason:g.reason??null})),bring:window.__episodeHarness.bring.slice(-12),now:Math.round(performance.now())})`).catch(() => null);
  }
  out.passed = !out.error;
  return out;
}

module.exports = {sandboxUsability, sandboxBring};
