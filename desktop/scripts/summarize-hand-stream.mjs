// Compare acquisition, publication and the visible pose. Run on the private folder containing
// hand-stream.json, hand-input.jsonl and session-trace.json after the episode has ended.
import fs from 'node:fs';
import {isDeepStrictEqual} from 'node:util';
import path from 'node:path';
import {Quaternion,Vector3} from 'three';
import {deskMapping} from '../src/desk-mapping.mjs';
import trace from '../electron/sandbox-session-trace.cjs';
import {pathToFileURL} from 'node:url';

const vec=p=>new Vector3(...p.position), rot=p=>new Quaternion(...p.quaternion).normalize();
const degrees=180/Math.PI;
const key=r=>JSON.stringify([r.source,r.slot,r.seq]);
const pair=r=>r.slot+'@'+r.inputAt;
const index=(rows,by)=>new Map(rows.map(row=>[by(row),row]));
function at(rows,t,clock='at'){
  let l=0,h=rows.length;
  while(l<h){const m=(l+h)>>1;if(rows[m][clock]<=t)l=m+1;else h=m;}
  return rows[l-1];
}
function stats(rows) {
  const values=rows.filter(Number.isFinite).sort((a,b)=>a-b);
  const p=f=>values[Math.ceil(values.length*f)-1]??null;
  return {n:values.length,p50:p(.5),p95:p(.95),p99:p(.99),max:p(1)};
}
function error(p,target){
  return p&&target?{mm:vec(p).distanceTo(vec(target)),deg:rot(p).angleTo(rot(target))*degrees}:null;
}
function calibrated(row,take,anchor) {
  if(take.v===2 && take.frame==='desk')return deskMapping(take,anchor,anchor.view).pose(row);
  const zero=take.position?take:anchor;
  return {position:vec(row).sub(vec(zero)).add(vec(anchor)).toArray(),
    quaternion:rot(row).multiply(rot(zero).invert()).multiply(rot(anchor)).toArray()};
}
export function report(input,record,data){
  const poses=data.handPoses??[], frames=(data.handFrames??[]).slice().sort((a,b)=>a.completedAt-b.completedAt);
  if(!poses.length || !frames.length)throw Error('No hand poses or completed frames. Install the hand recorder before running.');
  const episodes=data.latency?.episodes??[];
  const commands=new Map();
  for(const c of episodes.flatMap(e=>e.commands)){
    if(!commands.has(pair(c)))commands.set(pair(c),[]);
    commands.get(pair(c)).push(c);
  }
  const dispatch=index(record.dispatched.filter(d=>!d.automatic),key);
  const receipts=index(record.receipts.filter(r=>r.status!=='watchdog'),key);
  const effects=index(data.inputs??[],pair);
  const origins=new Map(), samples=[], totals={};
  for(const row of input){
    const {slot,source,seq,tMs}=row,d=dispatch.get(key(row)),receipt=receipts.get(key(row));
    const inputAt=d?.inputAt??record.origin+tMs;
    const status=receipt?.status??(d?'no-receipt':'not-dispatched');
    totals[status]=(totals[status]??0)+1;
    const owner=JSON.stringify([slot,source]);
    if(status==='anchored')origins.set(owner,{take:row,anchor:receipt});
    const base=origins.get(owner);
    const request=base&&row.position?calibrated(row,base.take,base.anchor):null;
    const frame=at(frames,inputAt,'completedAt'), pose=at(poses,inputAt);
    const drawn=frame?.slots?.[slot], achieved=pose?.slots?.[slot];
    const cmds=commands.get(pair({slot,inputAt}))??[];
    const meter=effects.get(pair({slot,inputAt}));
    const current=cmds.find(c=>c.first?.acceptedHand),actual=current?.first?.acceptedHand;
    const commandRows=cmds.map(c=>({seq:c.seq,kind:c.kind,eventTimed:c.eventTimed,sentAt:c.sentAt,status:c.first?.status,
      reason:c.first?.noEffectReason??c.classificationEvidence?.reason,transport:c.transport,revision:c.first?.revision}));
    const eligibility=status==='steered'||status==='unchanged';
    samples.push({slot,source,seq,tMs,kind:row.kind,inputAt,status,dispatchedAt:d?.dispatchedAt,lateMs:d?d.dispatchedAt-inputAt:null,
      request,target:receipt?.target,requestedJaw:row.jawOpeningMm,active:row.active,action:row.action,commands:commandRows,
      actual,firstTickError:error(actual,request),achieved,poseAt:pose?.at,revision:pose?.revision,drawn,serial:frame?.serial,completedAt:frame?.completedAt,
      poseError:error(achieved,request),displayError:drawn?.visible?error(drawn,request):null,eligible:eligibility,
      visibleLagMs:meter?.firstVisibleMs??null,physicalLagMs:meter?.ms??null,
      unexpectedPower:!!(actual?.active&&row.active===false&&eligibility),
      unexpectedRemoval:!!(row.active===false&&!row.action&&cmds.some(c=>c.first?.removedSubSamples>0))});
  }
  const summary={origin:record.origin,poses:poses.length,frames:frames.length,stopped:record.stopped,totals,
    watchdogs:record.receipts.filter(r=>r.status==='watchdog').length,autoEnd:record.dispatched.filter(r=>r.automatic).length};
  for(const slot of ['left','right']){
    const rows=samples.filter(r=>r.slot===slot&&r.eligible);
    const matched=rows.filter(r=>r.commands.length);
    summary[slot]={samples:rows.length,commandSamples:matched.length,lateMs:stats(rows.map(r=>r.lateMs)),
      publishedMm:stats(rows.map(r=>r.poseError?.mm)),publishedDeg:stats(rows.map(r=>r.poseError?.deg)),
      displayedMm:stats(rows.map(r=>r.displayError?.mm)),displayedDeg:stats(rows.map(r=>r.displayError?.deg)),
      visibleLagMs:stats(rows.map(r=>r.visibleLagMs)),physicalLagMs:stats(rows.map(r=>r.physicalLagMs)),
      unexpectedPower:matched.filter(r=>r.unexpectedPower).length,unexpectedRemoval:matched.filter(r=>r.unexpectedRemoval).length,
      refused:matched.filter(r=>r.commands.some(c=>c.status==='refused')).length};
  }
  summary.reversals=reversals(input,record,data);
  return {summary,samples};
}

// Delay includes publication. A missing retreat is censored, never a zero.
// Count prior commands unobserved at the reversal by the latest published POSE watermark.
export function reversals(input,record,data) {
  const results=[], poses=data.handPoses, rows=data.latency?.episodes?.flatMap(e=>e.commands)??[];
  for(const take of input.filter(r=>r.kind==='take'&&/^(free|contact)-/.test(r.source))){
    const {source,slot}=take,[kind,mapping,rate,length]=source.split('-'),ms=Number(length);
    const start=record.origin+take.tMs, reversal=start+ms+25;
    const prior=at(poses,reversal), zero=at(poses,start)?.slots?.[slot];
    const out={slot,source,mapping,speed:Number(rate),duration:ms,kind,reversal};
    const accepted=record.receipts.some(r=>r.seq===take.seq&&r.slot===slot&&r.source===source&&r.status==='anchored');
    const rev=record.receipts.find(r=>r.source===source&&r.slot===slot&&r.inputAt===reversal);
    if(!accepted || !prior || !zero || rev?.status!=='steered'){
      results.push({...out,problem:!accepted?'no anchor':!zero||!prior?'no POSE':rev?.status??'no reversal'});continue;
    }
    const axis=new Vector3(0,0,kind==='free'?-1:1).applyQuaternion(rot(take));
    const trajectory=[prior,...poses.filter(p=>p.at>reversal && p.at<start+2*ms+500)];
    const hands=trajectory.map(p=>p.slots[slot]);
    const distance=hands.map(h=>vec(h).sub(vec(zero)).dot(axis));
    const angle=hands.map(h=>{
      const d=rot(zero).invert().multiply(rot(h));
      return (slot==='left'?1:-1)*2*Math.atan2(d.z*Math.sign(d.w),Math.abs(d.w))*degrees;
    });
    const direction=(v,len)=>{
      const j=v.findIndex((x,i)=>i && x<v[i-1]-1e-5);
      return {travel:v[0],lost:len-v[0],forward:Math.max(...v)-v[0],delayMs:j>0?trajectory[j].at-reversal:null,end:v.at(-1)};
    };
    const issued=rows.filter(c=>c.slot===slot && c.inputAt>=start && c.inputAt<reversal && c.sentAt<=reversal);
    const pending=prior.inputSeq==null?null:issued.filter(c=>c.seq!=null&&c.seq>prior.inputSeq).length;
    results.push({...out,pending,mm:direction(distance,3),deg:direction(angle,20),
      forceN:prior.slots[slot].reactionN,peakForceN:stats(hands.map(h=>h.reactionN)).max,
      issued:issued.length,drawn:at(data.handFrames,reversal,'completedAt')?.slots[slot]?.visible??null});
  }
  return results;
}
// Credit acknowledgements share the transport counter with hand inputs.
// Compare the ordered goals and cancellations, including poseSampleSeq,
// parameters and refusals. The native recording also keeps execution ticks.
export function compareCommands(first,second){
  const commands=record=>record.commands.filter(c=>c.command!=='episodeAck')
    .map(({at,inputAt,dispatchedAt,transport,seq,...command})=>command);
  const a=commands(first), b=commands(second);
  const firstDifference=Array.from({length:Math.max(a.length,b.length)},(_,i)=>i)
    .find(i=>!isDeepStrictEqual(a[i],b[i]));
  const admitted=r=>!r.stopped && !r.skipped?.length && r.receipts.length>0 &&
    r.receipts.every(x=>['anchored','steered','control','unchanged','ended'].includes(x.status)) &&
    !r.commands.some(x=>x.refused);
  return {counts:[a.length,b.length],firstDifference:firstDifference??null,
    matched:!!a.length && firstDifference===undefined && admitted(first) && admitted(second)};
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  const dir=process.argv[2],read=name=>fs.readFileSync(path.join(dir,name),'utf8');
  const {summary,samples}=report(read('hand-input.jsonl').trim().split(/\r?\n/).map(s=>JSON.parse(s)),
    JSON.parse(read('hand-stream.json')),trace.readSessionTrace(dir,true));
  if(process.argv[3]){
    const from=process.argv[3];
    if(fs.realpathSync(dir)===fs.realpathSync(from))throw Error('Choose two distinct runs');
    if(read('hand-input.jsonl')!==fs.readFileSync(path.join(from,'hand-input.jsonl'),'utf8'))
      throw Error('The runs used different hand inputs');
    summary.commandComparison=compareCommands(JSON.parse(fs.readFileSync(path.join(from,'hand-stream.json'),'utf8')),
      JSON.parse(read('hand-stream.json')));
    if(!summary.commandComparison.matched)process.exitCode=1;
  }
  fs.writeFileSync(path.join(dir,'hand-samples.jsonl'),samples.map(r=>JSON.stringify(r)).join('\n')+'\n');
  fs.writeFileSync(path.join(dir,'hand-summary.json'),JSON.stringify(summary,null,2));
  console.log(JSON.stringify(summary,null,2));
}
