// Read the original four short, single-pen Phase 3 captures without starting
// Electron. Compare the production meter with every archived clock reading.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import test from 'node:test';
import {EpisodeResponseMeter} from '../src/surgical-episode.ts';
import {sessionAccounting,sessionInputRows} from '../electron/live-session-accounting.cjs';

const root=process.env.RESECTIONLAB_HANDS_REPLAY_DIR;
const captures={'replay-a':201,'replay-b':201,'free-a':251,'free-b':251};
for(const [name,count] of Object.entries(captures))test('offline Hands accounting · '+name,
  {skip:!root && 'Set RESECTIONLAB_HANDS_REPLAY_DIR to the archived Phase 3 directory'},()=>{
    const read=file=>JSON.parse(readFileSync(join(root,name,file+'.json'),'utf8'));
    const trace=read('session-trace'),record=read('hand-stream');
    const source=readFileSync(join(root,name,'hand-input.jsonl'),'utf8').trim().split('\n').map(JSON.parse);
    assert.equal(record.stopped,null);
    assert.deepEqual(record.skipped,[]);
    assert.equal(source.length,count+1);
    assert.equal(record.dispatched.length,source.length);
    assert.equal(record.receipts.length,source.length);
    for(const [i,row] of record.dispatched.entries()){
      const receipt=record.receipts[i];
      for(const key of ['source','slot','seq','inputAt'])assert.equal(receipt[key],row[key]);
      for(const key of ['source','slot','seq'])assert.equal(row[key],source[i][key]);
      assert.equal(row.inputAt,record.origin+source[i].tMs);
      assert.equal(row.automatic,false);
      assert.equal(source[i].kind,i===0?'take':i===count?'end':'sample');
      if(source[i].kind==='sample')assert.ok(['steered','unchanged'].includes(receipt.status));
      else assert.equal(receipt.status,i===0?'anchored':'ended');
    }
    assert.equal(trace.latency.episodes.length,1);
    const [{episodeId,commands,completed,earlyCards}]=trace.latency.episodes;
    const sent=record.commands.filter(c=>c.slot);
    assert.equal(sent.length,count);
    assert.equal(commands.length,count);
    const meter=EpisodeResponseMeter.fromMeasurement({episodeId,startSlots:{},native:true,hasInputEffects:true},sent);
    const poses=new Map();
    for(const row of trace.handPoses){
      const pose={...row,quantum:row.revision,loopId:trace.loops[row.loop]};
      assert.equal(pose.loopId,episodeId);
      poses.set(pose.quantum,pose);
      meter.pose(pose,row.at);
    }
    for(const [i,c] of commands.entries()){
      assert.equal(c.seq,sent[i].seq);
      assert.equal(c.first.inputSeq,c.seq);
      assert.deepEqual(c.first,c.last); // These archives have one effect per command.
      meter.effect(c.first);
      if(c.outcome)meter.goal(c.outcome);
      // The compact pose omitted contactLimited. Restore just that measurement
      // from the pre-command native pose after checking every shared field.
      const motion=c.classificationEvidence.motion;
      if(motion?.before){
        const prior=poses.get(motion.beforeRevision).slots[c.slot];
        for(const [key,value] of Object.entries(prior))if(value!==null)assert.deepEqual(value,motion.before[key]);
        if(!('contactLimited' in prior))prior.contactLimited=motion.before.contactLimited;
      }
    }
    for(const frame of [...completed,...earlyCards]){
      meter.frame(frame.serial,frame);
      meter.fence(frame.serial,frame.fenceAt);
    }
    const rows=sessionInputRows([{episodeId,meter:meter.summary()}]);
    const original=new Map(trace.inputs.map(r=>[r.seq,r]));
    assert.equal(original.size,count);
    assert.equal(rows.length,count);
    const contact=name.startsWith('replay');
    for(const key of ['','firstVisible','fieldOrCard','response']){
      const field=s=>key?key+s[0].toUpperCase()+s.slice(1):s;
      const metrics=sessionAccounting(rows.map(r=>({...r,classification:r[field('classification')],
        unexplainedCommands:r[field('unexplainedCommands')]})));
      assert.equal(metrics.unexplainedCommands,0);
      assert.equal(metrics.lostCommands,0);
      for(const row of rows){
        const old=original.get(row.seq);
        assert.equal(row.inputAt,old.inputAt);
        assert.equal(row[field('ms')],old[field('ms')]);
        const before=old[field('classification')],after=row[field('classification')];
        if(before!=='unexplained')assert.equal(after,before);
        else {
          assert.equal(after,contact?'no-effect-by-law':'superseded');
          assert.match(row[field('evidence')],contact?/^CONTACT_UNLOADING:/:/^SAMPLE_SUPERSEDED_AFTER_CANCEL:/);
          assert.equal(row[field('ms')],null);
        }
      }
    }
  });
