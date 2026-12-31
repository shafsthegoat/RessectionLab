'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {play,readHandFile}=require('./sandbox-hand-stream.cjs');
const {trial}=require('./hand-trials.cjs');

const initial={left:{position:[-1,0,4],quaternion:[1,0,0,0]},right:{position:[1,0,4],quaternion:[0,0,0,1]}};
const jsonl = rows => rows.map(row=>JSON.stringify(row)).join('\n');
const take = {v:2,source:'A',slot:'right',seq:1,kind:'take',epochMs:1000,...initial.right,
  active:false,jawOpeningMm:null,frame:'desk',scale:3,speedMmPerSecond:15};
const sample = {v:2,source:'A',slot:'right',seq:2,kind:'sample',epochMs:1020,...initial.right,
  active:false,jawOpeningMm:null,action:'release'};

test('v2 files share one acquisition origin and reject invalid controls before playback',()=>{
  const {rows}=readHandFile(jsonl([take,{...take,slot:'left',epochMs:1005},sample]));
  assert.deepEqual(rows.map(row=>row.tMs),[0,5,20]);
  assert.ok(rows.every(row=>row.epochMs===undefined));
  assert.deepEqual(readHandFile(jsonl(rows)).rows,rows);
  for(const extra of [{epochMs:990},{seq:1},{v:1},{v:3},{tMs:20},{active:true},{frame:'desk'},
      {mapping:'return'},{slot:'other'},{source:'B'},{inputAt:1000}]) {
    assert.throws(()=>readHandFile(jsonl([take,{...sample,...extra}])),/hand/i);
  }
});

test('hidden replay validates steering on v2 takes only and records effective reference inputs',t=>{
  const paths=process.env.RESECTIONLAB_REFERENCE_PATHS;
  t.after(()=>{
    if (paths===undefined) delete process.env.RESECTIONLAB_REFERENCE_PATHS;
    else process.env.RESECTIONLAB_REFERENCE_PATHS=paths;
  });
  delete process.env.RESECTIONLAB_REFERENCE_PATHS;
  const {epochMs,speedMmPerSecond,...neutral}=take;
  const fast={...neutral,tMs:0,steeringRevision:2};
  assert.deepEqual(readHandFile(jsonl([fast])).rows,[{...fast,speedMmPerSecond:60}]);
  for(const invalid of [{...fast,steeringRevision:1},{...fast,v:1},{...neutral,tMs:0,speedMmPerSecond:60}])
    assert.throws(()=>readHandFile(jsonl([invalid])),/hand/i);
  assert.throws(()=>readHandFile(jsonl([take,{...sample,steeringRevision:2}])),/hand/i);
  process.env.RESECTIONLAB_REFERENCE_PATHS='native-steering-1';
  const recording=readHandFile(jsonl([{...fast,speedMmPerSecond:60}]));
  assert.ok(recording.normalized && !recording.epoch);
  assert.deepEqual(recording.rows,[{...neutral,tMs:0,speedMmPerSecond:15}]);
  assert.equal(readHandFile(jsonl([{...fast,speedMmPerSecond:5}])).rows[0].speedMmPerSecond,5);
});

test('the hidden player uses direct v2 input and ends an open desk take in its own version',async()=>{
  global.window=Object.assign(new EventTarget(),{__sandboxSession:{recordHands(){}}});
  const dispatched=[];
  window.addEventListener('sandbox-hand-sample',({detail:row})=>{
    dispatched.push(row);
    const {slot,source,seq,v}=row;
    const status={take:'anchored',sample:'control',end:'ended'}[row.kind];
    window.dispatchEvent(new CustomEvent('sandbox-hand-receipt',{detail:{slot,source,seq,v,status}}));
  });
  try {
    const {rows}=readHandFile(jsonl([take,sample]));
    const result=await play(rows,false);
    assert.equal(result.stopped,null);
    assert.equal(dispatched[0].mapping,'direct');
    assert.equal(dispatched[0].scale,3);
    assert.equal(dispatched[1].action,'release');
    assert.equal(dispatched[1].inputAt-dispatched[0].inputAt,20);
    assert.deepEqual(dispatched.map(r=>[r.kind,r.seq,r.v]),[['take',1,2],['sample',2,2],['end',3,2]]);
  } finally {delete global.window;}
});

test('repeatable two-hand trials include independent twists, reversals and acquisition gaps',()=>{
  const rows=trial('free',41,initial);
  assert.equal(rows.filter(r=>r.kind==='take').length,36);
  assert.equal(rows.filter(r=>r.kind==='end').length,36);
  assert.equal(rows[8].position[2],7);
  assert.equal(rows[9].position[2],1);
  assert.deepEqual(trial('stress',1,initial),trial('stress',1,initial));
  assert.notDeepEqual(trial('stress',1,initial),trial('stress',2,initial));
  for(const kind of ['free','contact','loaded','stress']){
    const rows=trial(kind,1,initial);
    for(const [i,r] of rows.entries()){
      assert.ok(!i || rows[i-1].tMs<=r.tMs);
      if(r.quaternion)assert.ok(Math.abs(Math.hypot(...r.quaternion)-1)<1e-8);
    }
  }
});

const file=(end=500)=>['left','right'].map(slot=>({source:'A',slot,seq:1,tMs:0,kind:'take'}))
  .concat([{source:'A',slot:'left',seq:2,tMs:100,kind:'sample'},{source:'A',slot:'right',seq:2,tMs:end,kind:'sample'}]);
async function run(rows,verb,refuse=false) {
  global.window=Object.assign(new EventTarget(),{__sandboxSession:{recordHands(){}}});
  window.addEventListener('sandbox-hand-sample',({detail:r})=>{
    const status=r.kind==='take'?'anchored':r.kind==='end'?'ended':refuse?'jump':'steered';
    window.dispatchEvent(new CustomEvent('sandbox-hand-receipt',{detail:{...r,status}}));
  });
  try {
    const pending=play(rows);
    await verb?.();
    const result=await pending;
    assert.equal(window.__sandboxHandPlayer,undefined);
    assert.equal(result.dispatched.filter(r=>r.automatic).length,2);
    assert.equal(result.receipts.filter(r=>r.kind==='end').length,2);
    return result;
  } finally {delete global.window;}
}
test('only the generated comparison trial can submit a comparison take',async()=>{
  global.window=Object.assign(new EventTarget(),{__sandboxSession:{recordHands(){}}});
  const seen=[];
  window.addEventListener('sandbox-hand-sample',({detail})=>{
    if(detail.kind==='take'){
      const takes=window.__sandboxHandPlayer.comparisonTakes;
      seen.push([takes.has(detail),takes.has({...detail})]);
    }
    window.dispatchEvent(new CustomEvent('sandbox-hand-receipt',{detail:{...detail,status:detail.kind==='take'?'anchored':'ended'}}));
  });
  try {
    const rows=trial('contact',41,initial).slice(0,2);
    await assert.rejects(play(rows,true,true),/mapping.*return/);
    await assert.rejects(play(rows,false),/mapping.*return/);
    await play(rows,false,true);
    assert.deepEqual(seen,[[true,false],[true,false]]);
  } finally {delete global.window;}
});

test('open hands end on normal completion',async()=>assert.equal((await run(file(125))).stopped,null));
test('operator stops both streams on a refused pose jump',async()=>{
  const result=await run(file(),null,true);
  assert.equal(result.stopped.reason,'jump');
  assert.equal(result.dispatched.filter(r=>!r.automatic).length,3);
});
test('bridge cancellation ends both hands without a later sample',async()=>{
  const result=await run(file(900),async()=>{
    await new Promise(resolve=>setTimeout(resolve,250));
    window.__sandboxHandPlayer.stop('cancel');
  });
  assert.equal(result.stopped.reason,'cancel');
  assert.equal(result.dispatched.filter(r=>!r.automatic).length,3);
});
test('lost live operator lease interrupts the play even when the page remains healthy',async()=>{
  const result=await run(file(2000));
  assert.equal(result.stopped.reason,'lease');
  assert.equal(result.dispatched.filter(r=>!r.automatic).length,3);
});

test('samples join by slot and acquisition, with the last completed picture at that instant',async()=>{
  const {report}=await import('../scripts/summarize-hand-stream.mjs');
  const id={slot:'left',source:'test'}, p=initial.left;
  const input=[{...id,kind:'take',tMs:0,seq:1,...p},{...id,kind:'sample',seq:2,tMs:20,...p,position:[1,0,4],active:false}];
  const record={origin:100,dispatched:input.map(r=>({...r,dispatchedAt:r.tMs+106})),
    receipts:[{...id,seq:1,status:'anchored',...p},{...id,seq:2,status:'steered'}]};
  const slots={left:{...p,visible:true}};
  const data={handPoses:[{at:95,slots},{at:117,slots:{left:{...p,position:[0,0,4]}}}],
    handFrames:[{completedAt:104,slots,serial:1},{completedAt:121,slots,serial:2}],
    latency:{episodes:[{commands:[{slot:'right',seq:11,inputAt:120},{slot:'left',seq:12,inputAt:120,first:{status:'accepted'}}]}]}};
  const {summary,samples}=report(input,record,data);
  assert.equal(samples[1].serial,1);
  assert.equal(samples[1].lateMs,6);
  assert.equal(samples[1].commands.length,1);
  assert.equal(samples[1].commands[0].seq,12);
  assert.equal(summary.left.displayedMm.p50,2);
  assert.equal(summary.left.publishedMm.p50,1);
  assert.equal(summary.right.visibleLagMs.p50,null);
});

test('stationary jaw travel on the left is independent of drive on the right',()=>{
  const rows=trial('aperture',1,initial);
  const left=rows.filter(r=>r.slot==='left'&&r.kind==='sample');
  const right=rows.filter(r=>r.slot==='right'&&r.kind==='sample');
  assert.deepEqual([...new Set(left.map(r=>r.jawOpeningMm))],[1.5,.75,1.25]);
  assert.ok(left.every(r=>!r.active && r.position.every((x,i)=>x===initial.left.position[i])));
  assert.ok(right.some(r=>r.active) && !right.at(-1).active && right.every(r=>r.jawOpeningMm===null));
});


test('two replay runs compare command order and goals independently of their wall clocks',async()=>{
  const {compareCommands}=await import('../scripts/summarize-hand-stream.mjs');
  const command={at:120,inputAt:100,seq:42,slot:'left',command:'setGoal',goal:{parameters:{steeringRevision:2}}};
  const first={receipts:[{status:'steered'}],commands:[command]};
  const other={...first,commands:[{...command,at:1320,inputAt:1300}]};
  assert.equal(compareCommands(first,other).matched,true);
  assert.equal(compareCommands(first,{...other,commands:[{command:'episodeAck'},{...command,seq:51}]}).matched,true);
  for(const change of [{command:'cancelGoal'},{slot:'right'},{goal:{parameters:{}}},{refused:true}])
    assert.equal(compareCommands(first,{...other,commands:[{...command,...change}]}).matched,false);
  for(const change of [{stopped:{reason:'late'}},{receipts:[{status:'watchdog'}]},{skipped:[{}]},{commands:[]}])
    assert.equal(compareCommands(first,{...other,...change}).matched,false);
});
