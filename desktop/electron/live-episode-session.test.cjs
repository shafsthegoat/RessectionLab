'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const {episodeCoverage,cutRevisitCoverage,reversePressMs} = require('./live-episode-session.cjs');

test('the episode gate requires matches for each mandatory gesture in the same episode',()=>{
  const episodeId='test-episode';
  const phases=[{name:'right-0',slot:'right',start:10,end:20,act:true},{name:'left-0',slot:'left',start:21,end:30}];
  const outcomes=['activate-0','deactivate-0','left-withdraw-0','withdraw-1','return-to-field'].map((phase,i)=>({
    phase,episodeId,setSeq:30+i,outcomeClass:'accepted',slot:phase.startsWith('left')?'left':'right',
  }));
  const matches=[{episodeId,slot:'right',inputAt:15,seq:2,effect:'move'},{episodeId,slot:'right',inputAt:17,seq:3,effect:'removal'},
    {episodeId,slot:'left',inputAt:23,seq:4,effect:'move'},...outcomes.map(o=>({episodeId,slot:o.slot,seq:o.setSeq,effect:'instrument'}))];
  const coverage=(rows,measured=rows.length)=>episodeCoverage({phases,outcomes,measured:{episodeId,meter:{matches:rows,measured}}});
  assert(coverage(matches).passed);
  assert.equal(coverage([]).passed,false);
  assert.equal(coverage(matches,0).passed,false);
  const substituted=matches.map(m=>m.seq===4?{...m,episodeId:'other-episode'}:m);
  assert.equal(coverage(substituted).passed,false);
  const noCarve=matches.filter(m=>m.effect!=='removal');
  assert.equal(coverage(noCarve).passed,false);
});

test('short reverse strokes until the drawn hand has advanced along its shaft',()=>{
  const start={position:[3,4,5],quaternion:[0,0,0,1],inserted:true};
  assert.equal(reversePressMs(800,start,{...start,position:[10,4,6]}),200);
  assert.equal(reversePressMs(150,start,start),150);
  assert.equal(reversePressMs(800,start,{...start,position:[3,4,9]}),800);
  assert.equal(reversePressMs(800,start,null),800);
});

test('cut and revisit coverage requires cuts in both passes, idle simulation time, final withdrawal and paired stills',()=>{
  const milestoneStills=['contact','mid-cut','withdrawn','idle-end','revisit','after-revisit'].flatMap(name=>
    ['operative','oblique'].map(view=>({name,view})));
  const match=inputAt=>({episodeId:'cut',slot:'right',effect:'removal',inputAt});
  const episode={measured:{episodeId:'cut',meter:{matches:[match(1000),match(11000),match(27000)]}},
    outcomes:[{phase:'withdraw-after-revisit',episodeId:'cut',slot:'right',outcomeClass:'accepted',handCard:{matched:true}}],
    phases:[{name:'right-0',start:500,end:15000},{name:'right-2',start:26500,end:29000}],
    milestones:[{name:'idle-end',idleSimSeconds:10}],recording:{milestoneStills,failures:0}};
  assert.equal(cutRevisitCoverage(episode),true);
  assert.equal(cutRevisitCoverage({...episode,outcomes:[]}),false);
  const shorter=structuredClone(episode);shorter.measured.meter.matches[1].inputAt=10999;
  assert.equal(cutRevisitCoverage(shorter),false);
  const noRevisit=structuredClone(episode);noRevisit.measured.meter.matches.pop();
  assert.equal(cutRevisitCoverage(noRevisit),false);
  const shortIdle=structuredClone(episode);shortIdle.milestones[0].idleSimSeconds=9;
  assert.equal(cutRevisitCoverage(shortIdle),false);
  const missingStill=structuredClone(episode);missingStill.recording.milestoneStills.pop();
  assert.equal(cutRevisitCoverage(missingStill),false);
});

test('the --sandbox session is exported with the episode record it needs in the page before the episode starts',()=>{
  const session=require('./live-episode-session.cjs');
  assert.equal(typeof session.sandbox,'function');
  assert.match(session.installScript,/__episodeHarness/);
  assert.match(session.installScript,/episodeHarness=''|dataset\.episodeHarness/);
});

test('session inputs: an applied input takes its shortest time, and every class is counted with the lost ones named', () => {
  const {sessionInputRows, sessionAccounting, arrowSolve, arrowFor} = require('./live-episode-session.cjs');
  const row = (seq, slot, kind, inputAt, ms, classification, reason) => ({seq, slot, kind, inputAt, ms, classificationEvidence: {classification, reason}});
  const episodes = [{episodeId: 'e1', meter: {commandEvidence: [row(1, 'right', 'steer', 100, 60, 'applied', 'ok'), row(2, 'right', 'steer', 100, 45, 'applied', 'ok'),
    row(3, 'right', 'activate', 200, null, 'refused', 'MAILBOX_REFUSED'), row(4, 'left', 'move', 300, null, 'unexplained', 'no frame'),
    row(5, 'left', 'hold', 400, null, 'no-effect-by-law', 'NO_COMPATIBLE_STRUCTURE'), row(6, 'right', 'apply', 500, null, 'refused', 'TOOL_COLLISION')]}}];
  const rows = sessionInputRows(episodes);
  assert.equal(rows.length, 5);
  assert.equal(rows.find(r => r.seq === 2).ms, 45);
  const accounting = sessionAccounting(rows);
  assert.equal(accounting.n, 5);
  assert.equal(accounting.counts.applied, 1);
  assert.equal(accounting.counts.refused, 2);
  assert.equal(accounting.lost, 1);
  assert.equal(accounting.unexplained, 1);
  assert.equal(accounting.counts['no-effect-by-law'], 1);
  assert.equal(accounting.unexplainedRows[0].seq, 4);
  assert.equal(sessionAccounting([]).n, 0);
  // arrow keys: solve the key times that move the tip by a lateral vector
  const solved = arrowSolve([2, 0, 0], [0, 3, 0], [4, -6, 0]);
  assert(Math.abs(solved.right - 2) < 1e-9 && Math.abs(solved.up + 2) < 1e-9);
  assert.equal(arrowSolve([1, 0, 0], [2, 0, 0], [1, 1, 0]), null);
  assert.deepEqual([0, 90, 180, 270, 350, 44, 135].map(arrowFor), ['ArrowRight', 'ArrowUp', 'ArrowLeft', 'ArrowDown', 'ArrowRight', 'ArrowRight', 'ArrowLeft']);
});

test('three measured key velocities give the key times that reach a 3D target, or nothing when they do not span space', () => {
  const {solve3} = require('./live-episode-session.cjs');
  const t = solve3([[2, 0, 0], [0, 3, 0], [0, 0, -5]], [4, -6, 10]);
  assert(Math.abs(t[0] - 2) < 1e-9 && Math.abs(t[1] + 2) < 1e-9 && Math.abs(t[2] + 2) < 1e-9);
  assert.equal(solve3([[1, 0, 0], [2, 0, 0], [0, 0, 1]], [1, 1, 1]), null);
  const skew = solve3([[1, 0, 0], [1, 1, 0], [1, 1, 1]], [3, 2, 1]);
  assert.deepEqual(skew.map(v => Math.round(v * 1e9) / 1e9), [1, 1, 1]);
});
