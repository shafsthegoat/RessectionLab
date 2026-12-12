'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const {episodeCoverage,cutRevisitCoverage} = require('./live-episode-session.cjs');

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

test('cut and revisit coverage requires cuts in both passes, idle simulation time and paired stills',()=>{
  const milestoneStills=['contact','mid-cut','withdrawn','idle-end','revisit'].flatMap(name=>
    ['operative','oblique'].map(view=>({name,view})));
  const match=inputAt=>({episodeId:'cut',slot:'right',effect:'removal',inputAt});
  const episode={measured:{episodeId:'cut',meter:{matches:[match(1000),match(11000),match(27000)]}},
    phases:[{name:'right-0',start:500,end:15000},{name:'right-2',start:26500,end:29000}],
    milestones:[{name:'idle-end',idleSimSeconds:10}],recording:{milestoneStills,failures:0}};
  assert.equal(cutRevisitCoverage(episode),true);
  const shorter=structuredClone(episode);shorter.measured.meter.matches[1].inputAt=10999;
  assert.equal(cutRevisitCoverage(shorter),false);
  const noRevisit=structuredClone(episode);noRevisit.measured.meter.matches.pop();
  assert.equal(cutRevisitCoverage(noRevisit),false);
  const shortIdle=structuredClone(episode);shortIdle.milestones[0].idleSimSeconds=9;
  assert.equal(cutRevisitCoverage(shortIdle),false);
  const missingStill=structuredClone(episode);missingStill.recording.milestoneStills.pop();
  assert.equal(cutRevisitCoverage(missingStill),false);
});
