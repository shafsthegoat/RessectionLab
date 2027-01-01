// Bring to the working point (F), the plain two-hand rules, the depth cue and the take-nothing texts of the Sandbox
// (src/sandbox.ts, src/live-manipulation.ts projectToPane): pure geometry and sequences against a fake engine port.
import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {Quaternion,Vector3} from 'three';
import {arrivalStart,leavesPicture,changeText,approachFor,bringLimits,bringWithApproaches,markPointed,goalNote,bringToStandoff,changeTool,depthCue,latchContact,exteriorPlacement,heldWhat,handKeys,holdingText,orientAlong,placementHops,planBring,plainReason,
  refusalSentence,sandboxHotkey,shaftAxis,siteBringPlan,arrivalText,siteOutcome,siteFailure,contactText,restContactNote,contactAskNeeded,toolMoved,forgetWorking,siteQuestion,standoffGap,standoffPose,strokeCard,workingPoint,workingSourceText} from '../src/sandbox.ts';
import {unassistedWords} from '../src/field-display.ts';
import {microscopeBasis,projectToPane} from '../src/live-manipulation.ts';

const dist=(a,b)=>Math.hypot(...a.map((v,i)=>v-b[i]));
const unit=v=>{const n=Math.hypot(...v);return v.map(x=>x/n);};
const angle=(a,b)=>Math.acos(Math.max(-1,Math.min(1,a.reduce((s,v,i)=>s+v*b[i],0))))*180/Math.PI;
const outward=[0,0,1];                       // the exterior normal: the surgeon looks down -z
const rightBaseline={position:[2,1,10],quaternion:orientAlong([0,0,-1])};
const poseAt=(position,axis=[0,0,-1],roll)=>({position,quaternion:orientAlong(axis,roll)});

test('a stand-off is a few millimetres short of the working point along the approach, and its orientation points the shaft along it',()=>{
  const approach={axis:unit([0,.3,-1]),quaternion:orientAlong(unit([0,.3,-1]))};
  const pose=standoffPose([10,20,-5],approach);
  assert.ok(Math.abs(dist(pose.position,[10,20,-5])-bringLimits.standoffMm)<1e-9,'4 mm clear');
  assert.ok(angle(shaftAxis(pose),approach.axis)<1e-3);
  const behind=new Vector3(...pose.position).sub(new Vector3(10,20,-5)).normalize().toArray();
  assert.ok(angle(behind,approach.axis.map(v=>-v))<1e-3,'the stand-off lies back along the approach');
  assert.ok(Math.abs(standoffGap([10,20,-5],pose)-4)<1e-9);
  // roll is kept by the shortest turn: a roll of 30 degrees about the shaft survives re-aiming
  const rolled=new Quaternion().setFromAxisAngle(new Vector3(0,0,1),Math.PI/6).toArray();
  const aimed=orientAlong(unit([.2,0,-1]),rolled);
  assert.ok(angle(shaftAxis({quaternion:aimed}),unit([.2,0,-1]))<1e-3);
});

test('both hands: a hand that was in the field keeps its pose there; a hand that never was takes the prepared approach tilted toward its own side',()=>{
  const was=poseAt([5,5,0],unit([.1,0,-1]));
  const kept=approachFor('left',{last:was,baseline:rightBaseline,outward});
  assert.equal(kept.source,'last-in-field');assert.ok(angle(kept.axis,shaftAxis(was))<1e-3);
  const left=approachFor('left',{baseline:rightBaseline,outward}),right=approachFor('right',{baseline:rightBaseline,outward});
  assert.equal(left.source,'prepared');
  for(const a of [left,right])assert.ok(Math.abs(angle(a.axis,[0,0,-1])-bringLimits.tiltDeg)<1e-3,'a fixed tilt from the prepared axis');
  assert.ok(left.axis[0]>0&&right.axis[0]<0,'the shafts lean to opposite sides: backing off from the point, the left hand sits toward -x, the right toward +x');
  assert.ok(angle(left.axis,right.axis)>2*bringLimits.tiltDeg-1e-6,'the two shafts do not coincide');
  const fromNormal=approachFor('right',{outward});
  assert.ok(Math.abs(angle(fromNormal.axis,[0,0,-1])-bringLimits.tiltDeg)<1e-3,'without a baseline the inward exterior normal is the prepared axis');
  assert.equal(approachFor('left',{}),null);
});

test('the working point is taken in order: pointer, this hand\'s last tip, the other hand\'s tip, the prepared site',()=>{
  const last=poseAt([1,1,1]),site=poseAt([9,9,9]),other={inserted:true,position:[4,4,4]};
  assert.deepEqual(workingPoint({pointer:[7,7,7],last,other,site}),{point:[7,7,7],source:'pointer'});
  assert.deepEqual(workingPoint({pointer:null,last,other,site}),{point:[1,1,1],source:'last-tip'});
  assert.deepEqual(workingPoint({last:null,other,site}),{point:[4,4,4],source:'other-tip'});
  assert.deepEqual(workingPoint({last:null,other:{inserted:false,position:[4,4,4]},site}),{point:[9,9,9],source:'prepared-site'});
  assert.equal(workingPoint({other:{inserted:false,position:[4,4,4]}}),null);
  assert.equal(workingPoint({pointer:[NaN,0,0]}),null);
});

test('a plan names where, along what and why it cannot: a pointer point for a never-in-field hand; nothing known says so in words',()=>{
  const plan=planBring('left',{pointer:[3,-2,-8],baseline:rightBaseline,site:rightBaseline,outward});
  assert.ok(plan.ok);assert.equal(plan.plan.source,'pointer');assert.equal(plan.plan.approach,'prepared');
  assert.deepEqual(plan.plan.point,[3,-2,-8]);
  assert.ok(Math.abs(dist(plan.plan.standoff.position,plan.plan.point)-bringLimits.standoffMm)<1e-9);
  const right=planBring('right',{last:poseAt([0,0,-6]),baseline:rightBaseline,site:rightBaseline,outward});
  assert.equal(right.plan.source,'last-tip');assert.equal(right.plan.approach,'last-in-field');
  assert.deepEqual(right.plan.standoff.position,[0,0,-2],'the right hand stops 4 mm short of where it last worked, on its own shaft line');
  const none=planBring('left',{});
  assert.equal(none.ok,false);assert.match(none.message,/no working point yet/);
  const noApproach=planBring('left',{pointer:[0,0,0]});
  assert.equal(noApproach.ok,false);assert.match(noApproach.message,/declares no approach/);
});

test('an exterior placement lies behind the stand-off on the approach line; a long gap is placed in hops the engine accepts',()=>{
  const stand=standoffPose([0,0,-10],{axis:[0,0,-1],quaternion:orientAlong([0,0,-1])});
  const out=exteriorPlacement(stand,50);
  assert.ok(Math.abs(dist(out.position,stand.position)-50)<1e-9);assert.ok(out.position[2]>stand.position[2],'outside = against the shaft');
  assert.deepEqual(out.quaternion,stand.quaternion);
  const hops=placementHops([0,0,300],out);
  assert.ok(hops.length>=2);for(const [i,hop] of hops.entries())assert.ok(dist(hop.position,i?hops[i-1].position:[0,0,300])<=bringLimits.hopMm+1e-6);
  assert.deepEqual(hops.at(-1),out);
  assert.equal(placementHops([0,0,20],out).length,1);
});

// --- the sequence against a fake engine ---------------------------------------------------------------------------------
function engine({start,results={},mate}={}){
  const state={instrument:'brain_retractor',inserted:false,active:false,grip:false,held:false,position:[0,0,60],quaternion:orientAlong([0,0,-1]),...start},calls=[];
  const port={
    hand:slot=>slot===state.slot||slot===undefined||true?{...state}:null,
    async send(goal){
      calls.push(goal);
      const r=results[goal.kind]?.(goal,calls)??{ok:true,status:'done',reason:null};
      if(r.ok){
        if(goal.kind==='place'){state.position=[...goal.pose.position];state.quaternion=[...goal.pose.quaternion];}
        if(goal.kind==='move'){state.position=[...goal.pose.position];state.quaternion=[...goal.pose.quaternion];state.inserted=true;}
        if(goal.kind==='deactivate')state.active=false;
        if(goal.kind==='withdraw'){state.inserted=false;state.position=[state.position[0],state.position[1],state.position[2]+50];}
        if(goal.kind==='exchange')state.instrument=goal.instrument;
      }
      return r;
    },
    async whenHand(_slot,ready){return ready({...state});},
    other:()=>mate,
  };
  return {state,calls,port};
}
const plan0=planBring('left',{pointer:[3,-2,-8],baseline:rightBaseline,site:rightBaseline,outward}).plan;

test('a withdrawn hand is placed outside the head on the approach line, then moved to the stand-off at the speed cap, saying each step',async()=>{
  const e=engine(),stages=[];
  const result=await bringToStandoff(e.port,'left',plan0,stage=>stages.push(stage));
  assert.deepEqual(result,{ok:true,message:null,reachedMm:0});
  assert.deepEqual(e.calls.map(c=>c.kind),['place','move'],'only existing goals, place first');
  assert.deepEqual(stages,['placing','moving']);
  const [place,move]=e.calls;
  assert.deepEqual(move.pose,plan0.standoff);assert.equal(move.speedMmPerSecond,bringLimits.speedMmPerSecond);
  assert.ok(angle(shaftAxis(place.pose),shaftAxis(plan0.standoff))<1e-3,'the straight move follows the approach');
  assert.ok(dist(place.pose.position,plan0.standoff.position)>=bringLimits.exteriorMm[0]-1e-6);
  assert.ok(e.state.inserted,'the move inserted it');
});

test('an inserted hand is only moved; an active one is switched off first',async()=>{
  let e=engine({start:{inserted:true,position:[0,0,-3]}});
  await bringToStandoff(e.port,'left',plan0,()=>{});
  assert.deepEqual(e.calls.map(c=>c.kind),['move']);
  e=engine({start:{inserted:true,active:true,position:[0,0,-3]}});const stages=[];
  await bringToStandoff(e.port,'left',plan0,s=>stages.push(s));
  assert.deepEqual(e.calls.map(c=>c.kind),['deactivate','move']);assert.deepEqual(stages,['switching-off','moving']);
});

test('a hand whose straight way would touch tissue is lifted along its shaft, taken over and let down along the approach',async()=>{
  const start={inserted:true,position:[0,0,-3]},e=engine({start}),before={position:[...start.position],quaternion:[...e.port.hand('left').quaternion]};
  assert.equal((await bringToStandoff(e.port,'left',{...plan0,liftMm:8},()=>{})).ok,true);
  assert.deepEqual(e.calls.map(c=>c.kind),['move','move','move']);
  const [up,over,down]=e.calls.map(c=>c.pose),back=(from,to,pose)=>shaftAxis(pose).every((v,i)=>Math.abs(from.position[i]-8*v-to.position[i])<1e-9);
  assert.ok(back(before,up,before)&&back(plan0.standoff,over,plan0.standoff));assert.deepEqual(down,plan0.standoff);
  // The desktop still draws the hand in the cut it has left (session 10, 2026-12-28): it is lifted from where the engine has it, not put back in.
  const late=engine({start}),out={...before,position:[0,0,9]};
  assert.equal((await bringToStandoff(late.port,'left',{...plan0,liftMm:8,liftFrom:out},()=>{})).ok,true);
  assert.ok(back(out,late.calls[0].pose,out),'lifted from the engine\'s place');
  const stopped=engine({start,results:{move:()=>({ok:false,status:'refused',reason:'CONTACT_FORCE_LIMIT'})}});
  assert.equal((await bringToStandoff(stopped.port,'left',{...plan0,liftMm:8},()=>{})).cause,'refused');assert.equal(stopped.calls.length,1);
});

test('a hand in the field whose straight way is blocked is drawn out first and comes in down the corridor; a refused withdrawal stops it with the reason',async()=>{
  let e=engine({start:{inserted:true,position:[0,0,-3]}});const stages=[];
  const result=await bringToStandoff(e.port,'left',{...plan0,viaExterior:true},s=>stages.push(s));
  assert.equal(result.ok,true);
  assert.deepEqual(e.calls.map(c=>c.kind),['withdraw','place','move'],'drawn out, placed behind the stand-off, moved in');
  assert.deepEqual(stages,['placing','placing','moving']);
  e=engine({start:{inserted:true,position:[0,0,-3]},results:{withdraw:()=>({ok:false,status:'refused',reason:'CONTACT_FORCE_LIMIT'})}});
  const refused=await bringToStandoff(e.port,'left',{...plan0,viaExterior:true},()=>{});
  assert.equal(refused.ok,false);assert.equal(refused.cause,'refused');assert.match(refused.message,/could not be drawn back out before taking the clear way in/);
  assert.deepEqual(e.calls.map(c=>c.kind),['withdraw'],'nothing else is sent');
  // a hand outside the head is only placed, as before
  e=engine();await bringToStandoff(e.port,'left',{...plan0,viaExterior:true},()=>{});
  assert.deepEqual(e.calls.map(c=>c.kind),['place','move']);
});

test('the entry-surface guard is answered with a longer placement until it accepts; any other refusal stops with the hand where it is',async()=>{
  const e=engine({results:{place:(goal,calls)=>calls.filter(c=>c.kind==='place').length<3?{ok:false,status:'refused',reason:'OPERATIVE_EXTERIOR_REQUIRED: clear the full instrument above the entry surface'}:undefined}});
  const result=await bringToStandoff(e.port,'left',plan0,()=>{});
  assert.equal(result.ok,true);
  const places=e.calls.filter(c=>c.kind==='place');assert.equal(places.length,3);
  const lengths=places.map(c=>dist(c.pose.position,plan0.standoff.position));
  assert.ok(lengths[0]<lengths[1]&&lengths[1]<lengths[2],'each try is farther out');
  const refused=engine({results:{place:()=>({ok:false,status:'refused',reason:'TOOL_COLLISION:right'})}});
  const r=await bringToStandoff(refused.port,'left',plan0,()=>{},()=>({inserted:true}));
  assert.equal(r.ok,false);assert.equal(refused.calls.length,1,'a collision is not retried');
  assert.match(r.message,/path crosses the right instrument\. Withdraw the right hand first/);
  assert.match(r.message,/left instrument stays where it was/);
  // The native world refuses a placement that would start inside anatomy: no farther placement is tried, and the card names what it would be in.
  const occupied=engine({results:{place:()=>({ok:false,status:'refused',reason:'PLACE_OCCUPIED: Dura (assumed), Vessel (angiography)'})}});
  const o=await bringToStandoff(occupied.port,'left',plan0,()=>{});
  assert.equal(o.ok,false);assert.equal(occupied.calls.length,1);
  assert.match(o.message,/would start inside Dura \(assumed\), Vessel \(angiography\)\. Point at another place and press F\. The left instrument stays where it was\./);
});

test('every refusal leaves the hand in a definite state and says so, with what to do next',async()=>{
  const blocked=engine({start:{inserted:true,position:[0,0,-3]},results:{move:()=>({ok:false,status:'refused',reason:'TOOL_COLLISION:right'})}});
  const r=await bringToStandoff(blocked.port,'left',plan0,()=>{},()=>({inserted:true}));
  assert.equal(r.ok,false);assert.match(r.message,/Withdraw the right hand first/);assert.match(r.message,/left instrument is in the field, \d+ mm short/);
  const stoppedShort=engine({results:{move:goal=>({ok:true,status:'partial',reason:'CONTACT_LIMIT'})}});
  stoppedShort.port.send=async goal=>{stoppedShort.calls.push(goal);if(goal.kind==='place'){stoppedShort.state.position=[...goal.pose.position];return{ok:true,status:'done',reason:null};}
    stoppedShort.state.inserted=true;stoppedShort.state.position=[plan0.standoff.position[0],plan0.standoff.position[1],plan0.standoff.position[2]+9];return{ok:true,status:'done',reason:'CONTACT_LIMIT'};};
  const s=await bringToStandoff(stoppedShort.port,'left',plan0,()=>{});
  assert.equal(s.ok,false);assert.match(s.message,/stopped 13 mm short of the working point: contact limit/);assert.match(s.message,/Press F again/);
  const cancelled=engine({results:{move:()=>({ok:false,status:'cancelled',reason:null})}});
  assert.match((await bringToStandoff(cancelled.port,'left',plan0,()=>{})).message,/^Stopped on the way\. The left instrument is/);
  const held=engine({start:{inserted:true,held:true}});
  const h=await bringToStandoff(held.port,'left',plan0,()=>{});assert.deepEqual(held.calls,[]);assert.match(h.message,/still holds tissue\. Release it \(press G\)/);
  // On its arm the hook counts as the card has it: loaded it stays and Bring refuses, let go it comes along with the hand.
  const loaded=engine({start:{inserted:true,held:true,placed:true,placedReactionN:4.8}});
  assert.equal((await bringToStandoff(loaded.port,'left',plan0,()=>{})).cause,'held');assert.deepEqual(loaded.calls,[]);
  const free=engine({start:{inserted:true,held:true,placed:true,placedReactionN:0}});
  assert.equal((await bringToStandoff(free.port,'left',plan0,()=>{})).ok,true);assert.deepEqual(free.calls.map(c=>c.kind),['move']);
  assert.equal((await bringToStandoff({hand:()=>null,send:async()=>({ok:true})},'left',plan0,()=>{})).ok,false);
});

test('a tray change ends at the old working stand-off: switch off, withdraw, exchange, then the new tool is brought where the old one worked',async()=>{
  const worked=poseAt([0,0,-6]);
  const e=engine({start:{inserted:true,active:true,instrument:'cusa',position:worked.position,quaternion:worked.quaternion}});
  e.port.working=()=>({position:[...worked.position],quaternion:[...worked.quaternion]});
  e.port.bring=(slot,working,progress)=>{
    const plan={source:'last-tip',approach:'last-in-field',point:working.position,standoff:standoffPose(working.position,{axis:shaftAxis(working),quaternion:working.quaternion})};
    return bringToStandoff(e.port,slot,plan,progress);
  };
  const stages=[],result=await changeTool(e.port,'left','brain_retractor',s=>stages.push(s),id=>id);
  assert.deepEqual(result,{ok:true,message:null});
  assert.deepEqual(e.calls.map(c=>c.kind),['deactivate','withdraw','exchange','place','move']);
  assert.deepEqual(stages,['deactivating','withdrawing','exchanging','placing','moving'],'progress text for each step');
  assert.equal(e.state.instrument,'brain_retractor');
  assert.ok(dist(e.state.position,[0,0,-2])<1e-9,'4 mm short of where the cutter was working');
});

test('a tray change whose bring fails still exchanged; it says where the new tool is and that F tries again',async()=>{
  const worked=poseAt([0,0,-6]);
  const e=engine({start:{inserted:true,instrument:'cusa',position:worked.position,quaternion:worked.quaternion}});
  e.port.working=()=>({position:[...worked.position],quaternion:[...worked.quaternion]});
  e.port.bring=async()=>({ok:false,message:'The left instrument cannot get there: its path crosses the right instrument.'});
  const result=await changeTool(e.port,'left','brain_retractor',()=>{},id=>id==='brain_retractor'?'Brain retractor':id);
  assert.equal(result.ok,true);assert.match(result.message,/crosses the right instrument\. The Brain retractor is in the left hand; press F to try again\./);
  const fromWithdrawn=engine({start:{inserted:false,instrument:'cusa'}});fromWithdrawn.port.working=()=>assert.fail('a withdrawn hand has no working pose');
  let asked='unset';fromWithdrawn.port.bring=async(slot,working)=>{asked=working;return {ok:true,message:null};};
  assert.equal((await changeTool(fromWithdrawn.port,'left','brain_retractor',()=>{})).ok,true);
  assert.equal(asked,null,'a hand that was withdrawn is brought by the rules of F (its last tip, the other hand, the prepared site)');
});

// --- the two-hand rule, in words ----------------------------------------------------------------------------------------
test('TOOL_COLLISION:<hand> is the pair guard of the engine: the card says which instrument is in the way and which hand to withdraw first',()=>{
  assert.equal(plainReason('TOOL_COLLISION:right'),'the instrument would hit the right instrument','never just "right"');
  assert.equal(plainReason('QUANTUM_CONTROL_REJECTED:left: TOOL_COLLISION:right'),'the instrument would hit the right instrument');
  const w=refusalSentence('left','withdraw','TOOL_COLLISION:right',{inserted:true});
  assert.equal(w,'The left instrument cannot be withdrawn: its path out crosses the right instrument. Withdraw the right hand first (choose it, then Withdraw), then the left hand.');
  assert.doesNotMatch(w,/could not withdraw: right/);
  assert.equal(refusalSentence('right','withdraw','TOOL_COLLISION:left',{inserted:true,holding:true}),'The right instrument cannot be withdrawn: its path out crosses the left instrument, which holds tissue. Release the left hand\'s hold (choose it, press G), withdraw it, then the right hand.');
  assert.match(refusalSentence('right','exchange','TOOL_COLLISION:left'),/The right instrument cannot be changed: its path crosses the left instrument\. Withdraw the left hand first/);
  assert.match(refusalSentence('left','withdraw','RELEASE_BEFORE_WITHDRAWAL'),/still holds tissue\. Release it \(press G\) first, then withdraw/);
  assert.match(refusalSentence('left','place','OPERATIVE_EXTERIOR_REQUIRED: clear the full instrument above the entry surface',{inserted:true}),/the right instrument may be in the way\. Withdraw the right hand first, then press F/);
  assert.match(refusalSentence('left','place','OPERATIVE_EXTERIOR_OCCUPIED',{inserted:false}),/Move it out with the Withdraw button first/);
  assert.match(refusalSentence('left','move','CRANIAL_ACCESS_WINDOW_OUTSIDE'),/cannot pass the bone opening at that angle/);
  assert.equal(refusalSentence('left','withdraw','SOMETHING_NEW'),'The left hand could not withdraw: something new.');
  for(const text of [w,refusalSentence('right','move','TOOL_COLLISION:left')])assert.doesNotMatch(text,/[A-Z]{4,}_/,'no engine code leaks into the card');
});

test('a tray change refused because the other hand is in the way names it on the refused hand\'s card',async()=>{
  const e=engine({start:{inserted:true,instrument:'cusa'},mate:{inserted:true},results:{withdraw:()=>({ok:false,status:'refused',reason:'TOOL_COLLISION:right'})}});
  const r=await changeTool(e.port,'left','brain_retractor',()=>{},id=>id==='cusa'?'CUSA':id);
  assert.equal(r.ok,false);
  assert.match(r.message,/^The left instrument cannot be withdrawn: its path out crosses the right instrument\. Withdraw the right hand first/);
  assert.match(r.message,/The CUSA has not moved and is still in the field\.$/);
});

// --- depth -------------------------------------------------------------------------------------------------------------
test('the depth cue says above, touching and inside from the engine contact flag and the measured surface; with no measure it says only what the flag knows',()=>{
  const cue=input=>depthCue({inserted:true,contact:false,aboveMm:null,...input}),said=({state,mm,text})=>({state,mm,text});
  assert.deepEqual(said(cue({aboveMm:3.04})),{state:'above',mm:3.04,text:'Surface 3.0 mm ahead on axis only'});
  assert.equal(cue({aboveMm:.2}).state,'touching','within half a millimetre of the displayed surface');
  assert.equal(cue({aboveMm:5,contact:true}).state,'touching','the engine\'s contact flag wins');
  assert.equal(cue({aboveMm:5,contact:true}).text,'Touching at the side · surface 5.0 mm ahead on axis only','what is touched is not at the surface ahead');
  assert.equal(cue({aboveMm:1.2,contact:true}).text,'Touching');
  assert.deepEqual(said(cue({aboveMm:-2.26,trustInside:true,contact:true})),{state:'inside',mm:2.26,text:'2.3 mm past the drawn surface on axis'});
  assert.equal(cue({aboveMm:-2.26,trustInside:false}).state,'unknown','without a trustworthy surface, inside is never invented');
  assert.equal(cue({aboveMm:-8.3,trustInside:true}).text,null,'the engine says nothing is touched: no depth inside tissue is claimed');
  assert.equal(cue({aboveMm:-2.26,trustInside:false,contact:true}).text,'Touching','the flag alone says touching, no depth number');
  assert.equal(cue({aboveMm:-2.26,trustInside:false,contact:true}).mm,0);
  assert.equal(cue({}).state,'unknown');assert.equal(cue({}).text,null);
  assert.equal(cue({contact:true}).text,'Touching');assert.equal(cue({contact:true}).mm,null,'no number without a measure');
  assert.equal(cue({contact:true,contactLimited:true}).text,'Touching · held at the contact limit');
  assert.equal(cue({aboveMm:40.3}).text,'Surface 40.3 mm ahead on axis only','a far tool still shows that it moves');
  assert.deepEqual(said(depthCue({inserted:false,contact:true,aboveMm:3})),{state:'unknown',text:null,mm:null},'a withdrawn hand has no depth');
});

test('the contact flags of a tool that does not move are kept, so the tag beside the tip does not alternate',()=>{
  const hand=(contact,pos=[0,0,0])=>({pos,axis:[0,0,-1],contact,limited:false});
  let held=latchContact(null,hand(true),0);
  for(const [now,contact] of [[140,false],[280,true],[420,false],[2400,false]]){
    held=latchContact(held.latch,hand(contact),now);
    assert.equal(held.contact,true,'at '+now);
  }
  assert.equal(latchContact(held.latch,hand(false),3300).contact,false,'off for three seconds: let go');
  assert.equal(latchContact(held.latch,hand(false,[0,0,.5]),2500).contact,false,'the tool moved: what it touched is asked again');
  const moving=latchContact(latchContact(null,hand(true),0).latch,hand(false,[0,0,.5]),500);
  assert.equal(moving.contact,true,'a contact dropped for a moment does not flip the words of a moving tool');
  const gone=latchContact(moving.latch,hand(false,[0,0,1]),1100);
  assert.equal(gone.contact,false,'a second after it was last on, the moving tool is free');
  assert.equal(latchContact(gone.latch,hand(false),1200).contact,false,'coming back to where it was does not bring the contact back');
});

// --- what a hold took --------------------------------------------------------------------------------------------------
test('what is held is named from the exposure bodies and objects, else it is tissue; a grip that took nothing says so',()=>{
  const view={operativeExposureV1:{bodies:{dura:{heldBy:'right'},bone:{heldBy:null},scalp:{heldBy:null}},objects:[{kind:'cottonoid',heldBy:'left',status:'carried'}]},holds:{left:{cells:[]},right:{cells:[1]}}};
  assert.equal(heldWhat(view,'right'),'the dural flap');assert.equal(heldWhat(view,'left'),'a cottonoid');
  assert.equal(heldWhat({holds:{left:{cells:[4,5]}}},'left'),'tissue');assert.equal(heldWhat({holds:{left:{cells:[]}}},'left'),null);assert.equal(heldWhat(undefined,'left'),null);
  const forceps=handKeys({id:'tumor_forceps',effect:'grasp'},false),frazier=handKeys({id:'frazier_suction',effect:'suction'},true);
  assert.equal(holdingText('Membrane forceps',forceps,{grip:false,held:true},heldWhat(view,'right')),'Holding the dural flap');
  assert.equal(holdingText('Frazier suction',frazier,{grip:false,held:false},null,true),'Suction on · nothing gripped');
  assert.equal(holdingText('Frazier suction',frazier,{grip:true,held:true},'tissue',true),'Holding tissue');
});

test('F is the Sandbox key for bringing the tool to the working point, and it yields to fields',()=>{
  const key=(code,extra={})=>({code,ctrlKey:false,metaKey:false,altKey:false,repeat:false,target:{tagName:'DIV'},...extra});
  assert.equal(sandboxHotkey(key('KeyF')),'bring');
  assert.equal(sandboxHotkey(key('KeyF',{metaKey:true})),null);assert.equal(sandboxHotkey(key('KeyF',{target:{tagName:'INPUT'}})),null);assert.equal(sandboxHotkey(key('KeyF',{repeat:true})),null);
});

test('a RAS point projects to the pane pixel the operative camera draws it at',()=>{
  const camera={position:[0,0,100],target:[0,0,0],up:[0,1,0]},basis=microscopeBasis(camera);
  assert.deepEqual(projectToPane(basis,[0,0,0],40,800,600).map(Math.round),[400,300],'the target is the pane centre');
  const right=projectToPane(basis,[10,0,0],40,800,600),up=projectToPane(basis,[0,10,0],40,800,600);
  assert.ok(right[0]>400&&Math.abs(right[1]-300)<1e-9);assert.ok(up[1]<300&&Math.abs(up[0]-400)<1e-9,'up is up the screen');
  const scale=300/Math.tan(20*Math.PI/180)/100;assert.ok(Math.abs(right[0]-(400+10*scale))<1e-6);
  assert.equal(projectToPane(basis,[0,0,200],40,800,600),null,'behind the camera');
});

test('a working point taken from another instrument\'s tip is shifted toward the hand\'s own side so two tools do not meet at one point',()=>{
  const base={baseline:rightBaseline,site:rightBaseline,outward};
  const left=planBring('left',{...base,other:{inserted:true,position:[0,0,-6]}}).plan,right=planBring('right',{...base,other:{inserted:true,position:[0,0,-6]}}).plan;
  assert.equal(left.source,'other-tip');
  assert.ok(Math.abs(dist(left.point,[0,0,-6])-bringLimits.separationMm)<1e-9);assert.ok(left.point[0]<0&&right.point[0]>0,'left toward -x, right toward +x');
  assert.ok(dist(left.standoff.position,[0,0,-6])>bringLimits.separationMm-1e-9);
  const own=planBring('left',{...base,last:poseAt([0,0,-6])}).plan;assert.deepEqual(own.point,[0,0,-6],'a hand\'s own last tip is not shifted');
  assert.deepEqual(planBring('left',{...base,pointer:[1,2,3]}).plan.point,[1,2,3],'neither is the pointer');
});

test('a hold stopped by the other instrument says that, not "Contact limit reached"',()=>{
  const note=goalNote({goal:'hold',status:'partial',outcomeClass:'contact-limit',reason:'TOOL_COLLISION:right'});
  assert.equal(note.tone,'refused');assert.match(note.text,/^The instrument would hit the right instrument\. Move the other instrument clear, then try again\.$/);
});

test('the stand-off is clear of the tissue under a tip, not of the tip: it does not back off further each time',()=>{
  // The surface lies 5 mm ahead of any tip on this shaft line (z = -10); a tip anywhere along it gives the same working point.
  const surface=(from,axis)=>{const t=(-10-from[2])/axis[2];return from.map((v,i)=>v+axis[i]*t);};
  const last=poseAt([0,0,-6]),again=poseAt([0,0,-14-0]);
  const one=planBring('left',{last,baseline:rightBaseline,surface}).plan,two=planBring('left',{last:poseAt([0,0,-6-0]),baseline:rightBaseline,surface}).plan;
  assert.deepEqual(one.point.map(v=>+v.toFixed(9)),[0,0,-10]);
  assert.deepEqual(one.standoff.position.map(v=>+v.toFixed(9)),[0,0,-6],'4 mm short of the surface along the approach');
  const fromTheStandoff=planBring('left',{last:poseAt(one.standoff.position),baseline:rightBaseline,surface}).plan;
  assert.deepEqual(fromTheStandoff.standoff.position.map(v=>+v.toFixed(9)),[0,0,-6],'bringing again from the stand-off moves nothing');
  const inTheCut=planBring('left',{last:poseAt([0,0,-12]),baseline:rightBaseline,surface}).plan;
  assert.deepEqual(inTheCut.standoff.position.map(v=>+v.toFixed(9)),[0,0,-6],'a tip inside the cut is brought back out to the same stand-off');
  assert.deepEqual(planBring('left',{last:poseAt([0,0,-6]),baseline:rightBaseline,surface:()=>null}).plan.point,[0,0,-6],'with no measured surface the tip is the working point');
  assert.deepEqual(planBring('left',{pointer:[1,2,-3],baseline:rightBaseline,surface}).plan.point,[1,2,-3],'the pointer point is already a surface point');
  void again;
});

test('a site the engine answers is approached along the engine\'s own axis, with no tilt of the hand\'s and no sideways offset',()=>{
  const site={siteRasMm:[7,15,96],outwardRasUnit:[0,0,1],approachRasUnit:unit([0,.27,1])};
  const plan=siteBringPlan(site,[0,0,0,1]);
  assert.deepEqual(plan.point,[7,15,96],'the working point is the registered site itself');
  assert.equal(plan.source,'registered-site');
  assert.ok(angle(shaftAxis(plan.standoff),unit([0,-.27,-1]))<1e-6,'the shaft points into the head along the approach axis');
  assert.ok(Math.abs(dist(plan.standoff.position,plan.point)-bringLimits.standoffMm)<1e-9,'the stand-off is on that axis');
  assert.ok(angle(plan.standoff.position.map((v,i)=>v-plan.point[i]),site.approachRasUnit)<1e-6);
  assert.ok(angle(shaftAxis(siteBringPlan({siteRasMm:[1,2,3],outwardRasUnit:[0,0,1]},null).standoff),[0,0,-1])<1e-6,'without an approach axis the outward axis is used');
  assert.equal(siteBringPlan({siteRasMm:[1,2],outwardRasUnit:[0,0,1]},null),null);
  assert.equal(siteBringPlan({siteRasMm:[1,2,3],outwardRasUnit:[0,0,0]},null),null);
});

test('the native world is asked with the hand and its roll and no separation from the other tip; the Python engine keeps its fixed rule',()=>{
  const roll=[.1,.2,.3,.9],other={inserted:true,position:[4,5,6]};
  assert.deepEqual(siteQuestion(true,'right',[1,2,3],other,roll),{pointRasMm:[1,2,3],slot:'right',rollQuaternion:roll});
  assert.deepEqual(siteQuestion(true,'left',[1,2,3],null,null),{pointRasMm:[1,2,3],slot:'left'});
  assert.deepEqual(siteQuestion(false,'right',[1,2,3],other,roll),{pointRasMm:[1,2,3],avoidRasMm:[4,5,6],minSeparationMm:bringLimits.siteSeparationMm});
  assert.deepEqual(siteQuestion(false,'right',[1,2,3],{inserted:false,position:[4,5,6]},roll),{pointRasMm:[1,2,3]});
});

test('a site is a plan, no clear approach is a sentence for the card that names the other hand, and any other refusal leaves the rules of F',()=>{
  const site={status:'site',siteRasMm:[1,2,3],outwardRasUnit:[0,0,1],approachRasUnit:[0,0,1]};
  const outcome=siteOutcome('right',site,[0,0,0,1]);
  assert.ok(outcome&&'plan' in outcome&&dist(outcome.plan.point,[1,2,3])<1e-9);
  const refused=siteOutcome('right',{status:'refused',code:'NO_CLEAR_APPROACH',reason:'the way to every site near that point is blocked by the left instrument (brain retractor)'},null);
  assert.ok(refused&&'refused' in refused);
  assert.match(refused.refused,/^There is no clear way to the working point: the way to every site near that point is blocked by the left instrument \(brain retractor\)\. Move the left instrument away/);
  assert.match(siteOutcome('left',{status:'refused',code:'NO_CLEAR_APPROACH',reason:'x'},null).refused,/Move the right instrument away/);
  assert.equal(siteOutcome('right',{status:'refused',code:'CORTEX_NOT_EXPOSED',reason:'the dura is attached'},null),null);
  assert.equal(siteOutcome('right',null,null),null);
});

test('a surface answer is the pointed place: the pointed surface on the card with the region it is on, and a refusal about it names what is in the way',()=>{
  const reply={status:'site',siteRasMm:[22,-10,111],outwardRasUnit:[0,0,1],approachRasUnit:unit([.4,.3,.85]),surface:'Scalp skin',rule:'surface normal'};
  const outcome=siteOutcome('right',reply,[0,0,0,1],true);
  assert.ok(outcome&&'plan' in outcome);
  assert.equal(outcome.plan.source,'pointer');
  assert.equal(outcome.plan.surface,'Scalp skin');
  assert.deepEqual(outcome.plan.point,[22,-10,111]);
  assert.ok(angle(outcome.plan.standoff.position.map((v,i)=>v-outcome.plan.point[i]),reply.approachRasUnit)<1e-6,'the stand-off is on the engine\'s approach axis');
  assert.equal(arrivalText(outcome.plan,4),'Last Bring: at the working point · pointed surface (Scalp skin) · tool reference 4 mm away');
  assert.equal(arrivalText({source:'pointer'},4),'Last Bring: at the working point · pointed surface · tool reference 4 mm away');
  assert.equal(siteOutcome('right',{...reply,surface:undefined},null,true).plan.source,'registered-site','a registered site answer is unchanged');
  assert.equal(siteOutcome('right',{...reply,surface:undefined},null,true).plan.source,'registered-site','a registered site answer is unchanged');
});

test('a hand stopped at contact names what it is stopped on, nearest first, at most three',()=>{
  assert.equal(contactText([{what:'Skull cortical bone',kind:'stiff',depthMm:.31},{what:'Dura (assumed)',kind:'stiff',depthMm:-.2}]),'Stopped on Skull cortical bone (0.3 mm in), Dura (assumed).');
  assert.equal(contactText([{what:'left instrument (brain retractor)',kind:'tool',depthMm:-.4}]),'Stopped on the left instrument (brain retractor).');
  assert.equal(contactText([1,2,3,4].map(i=>({what:'r'+i,kind:'soft',depthMm:0}))),'Stopped on r1, r2, r3.');
  assert.equal(contactText([]),null);
  assert.equal(contactText(null),null);
  // the engine says which part of the tool: the tip and the shaft are named apart, and a long tip list does not crowd the shaft out
  assert.equal(contactText([...[1,2,3,4].map(i=>({what:'r'+i,kind:'soft',depthMm:0,part:'tip'})),{what:'Skull cortical bone',kind:'stiff',depthMm:.4,part:'shaft'}]),
    'Stopped on r1 at the tip, r2 at the tip, r3 at the tip, Skull cortical bone against the shaft (0.4 mm in).');
  // what does not give way comes first: deeper dents in brain do not push the bone out of the named ones
  assert.equal(contactText([{what:'Tumour rim',kind:'soft',depthMm:.6,part:'shaft'},{what:'Cerebral cortex',kind:'soft',depthMm:.3,part:'shaft'},{what:'Skull cortical bone',kind:'stiff',depthMm:0,part:'shaft'}]),
    'Stopped on Skull cortical bone against the shaft, Tumour rim against the shaft (0.6 mm in).');
});

test('a way that first touches soft tissue ends there: the stand-off is the engine\'s, farther back, and the hand never adds an automatic press',async()=>{
  const reply={status:'site',siteRasMm:[0,0,-10],outwardRasUnit:[0,0,1],approachRasUnit:[0,0,1],surface:'Cerebral cortex',yielding:['Cerebral cortex'],standoffMm:13,touchBackMm:9};
  const out=siteOutcome('left',reply,null,true).plan;
  assert.deepEqual(out.yielding,reply.yielding);
  assert.ok(dist(out.standoff.position,[0,0,3])<1e-9,'13 mm out along the approach axis');
  assert.equal(siteOutcome('left',{...reply,standoffMm:undefined,touchBackMm:undefined,yielding:[]},null,true).plan.standoff.position[2],-6,'a clear way keeps the usual 4 mm');
  const e=engine({start:{inserted:true}});
  await bringToStandoff(e.port,'left',out,()=>{});
  assert.deepEqual(e.calls.map(c=>c.kind),['move']);
});

test('a tool change never enters tissue: the new tool is asked for by place, with ways clear of soft tissue, and a refusal leaves it withdrawn with its reason',async()=>{
  const asked=[];
  const t=engine({start:{instrument:'cusa',inserted:true}});
  const refusal='There is no clear way to the working point: no clear approach for the frazier suction to Tumour rim within 80 degrees of its surface normal; in the way: Cerebral cortex (87 of 169 ways). Point at another place, or move what is in the way, then press F.';
  t.port.working=()=>({position:[1,2,-17],quaternion:[0,0,0,1]});
  t.port.bring=async(slot,working,progress,options)=>{asked.push({slot,working,options});return {ok:false,message:refusal};};
  const result=await changeTool(t.port,'left','frazier_suction',()=>{},id=>id);
  assert.deepEqual(t.calls.map(c=>c.kind),['withdraw','exchange'],'withdrawn, exchanged, and nothing sent into the field');
  assert.deepEqual(asked.map(a=>a.options),[{noPress:true}],'the question is for the new tool and refuses soft tissue');
  assert.equal(result.ok,true);assert.ok(result.message.startsWith(refusal),'the refusal and the obstacle it names are the card\'s');
  assert.match(result.message,/The frazier_suction is in the left hand; press F to try again\./);
  // a hold left in the field takes the same question
  const held=engine({start:{instrument:'brain_retractor',inserted:true,held:true}});held.port.keepsPlaced=true;
  const askedHeld=[];held.port.bring=async(slot,working,progress,options)=>{askedHeld.push(options);return {ok:true,message:null};};
  await changeTool(held.port,'left','frazier_suction',()=>{},id=>id);
  assert.deepEqual(askedHeld,[{noPress:true}]);
  assert.deepEqual(siteQuestion(true,'left',[1,2,3],null,null,true),{pointRasMm:[1,2,3],slot:'left',noPress:true});
  assert.deepEqual(siteQuestion(true,'left',[1,2,3],null,null),{pointRasMm:[1,2,3],slot:'left'});
});

test('a Bring that did not arrive leaves no working pose behind',()=>{
  const memory={last:{left:{position:[0,0,-17]},right:{position:[1,1,1]}},anchor:{left:{point:[0,0,-17]},right:null}};
  forgetWorking(memory,'left');
  assert.equal(memory.last.left,undefined);assert.equal(memory.anchor.left,undefined);
  assert.deepEqual(memory.last.right,{position:[1,1,1]},'the other hand keeps its own');
});

test('a pointed Bring that ends short at contact keeps the tool in the field, in contact, and says only that; an unpointed one is drawn back out',async()=>{
  const stand=plan0.standoff.position;
  const shortBy=(mm)=>{const e=engine({start:{inserted:true}});const send=e.port.send;
    e.port.send=async g=>{const r=await send(g);if(g.kind==='move')e.state.position=[stand[0],stand[1],stand[2]+mm];return r;};return e;};
  let e=shortBy(3);
  assert.equal(plan0.source,'pointer');
  let result=await bringWithApproaches(e.port,'left',[plan0],()=>{});
  assert.equal(result.ok,false);assert.match(result.message,/^The left instrument stopped 7 mm short of the working point at contact\. Press F again or steer it the rest of the way\.$/);
  assert.deepEqual(e.calls.map(c=>c.kind),['move'],'nothing is drawn back out');assert.equal(e.state.inserted,true);
  // where the engine names what the tool is on, the card says the offered way does not get past it
  e=shortBy(3);e.port.contactName=async()=>'Vein at the tip';
  result=await bringWithApproaches(e.port,'left',[plan0],()=>{});
  assert.equal(result.message,'The left instrument stopped 7 mm short of the working point, where it was on Vein at the tip: the offered way does not get past it. Steer it by hand or point at another place.');
  e=shortBy(3);
  result=await bringWithApproaches(e.port,'left',[{...plan0,source:'last-tip'}],()=>{});
  assert.deepEqual(e.calls.map(c=>c.kind),['move','withdraw']);assert.match(result.message,/was drawn back out/);
});

test('a pointed Bring answered by a registered site, or stopped by the other instrument, keeps the tool where it met something',async()=>{
  const stand=plan0.standoff.position;
  const shortBy=(mm)=>{const e=engine({start:{inserted:true}});const send=e.port.send;
    e.port.send=async g=>{const r=await send(g);if(g.kind==='move')e.state.position=[stand[0],stand[1],stand[2]+mm];return r;};return e;};
  const registered={...plan0,source:'registered-site'};
  // answered by a registered cortex site but pointed: marked so, it stays; unmarked, it is drawn back out
  let e=shortBy(3);
  let result=await bringWithApproaches(e.port,'left',markPointed(true,[registered]),()=>{});
  assert.deepEqual(e.calls.map(c=>c.kind),['move']);assert.match(result.message,/^The left instrument stopped 7 mm short of the working point at contact\. Press F again or steer it the rest of the way\.$/);
  e=shortBy(3);
  await bringWithApproaches(e.port,'left',markPointed(false,[registered]),()=>{});
  assert.deepEqual(e.calls.map(c=>c.kind),['move','withdraw']);
  assert.equal(markPointed(true,[()=>registered])[0]().pointed,true);
  // stopped against the other instrument (the hand's cap held it): the same
  e=engine({start:{inserted:true},results:{move:()=>({ok:false,status:'partial',reason:'CONTACT_FORCE_LIMIT'})}});
  result=await bringWithApproaches(e.port,'left',markPointed(true,[registered]),()=>{});
  assert.deepEqual(e.calls.map(c=>c.kind),['move']);assert.match(result.message,/stopped against something in its way/);assert.doesNotMatch(result.message,/drawn back out/);
  e=engine({start:{inserted:true},results:{move:()=>({ok:false,status:'partial',reason:'CONTACT_FORCE_LIMIT'})}});
  await bringWithApproaches(e.port,'left',[{...registered}],()=>{});
  assert.deepEqual(e.calls.map(c=>c.kind),['move','withdraw']);
});

test('a stopped Bring reports the contact the pose names without guessing the other hand was in the way',async()=>{
  const stop=async contactName=>{
    const e=engine({start:{inserted:true,position:[3,-2,5]},mate:{inserted:true,holding:true},
      results:{move:()=>({ok:false,status:'partial',reason:'CONTACT_FORCE_LIMIT'})}});
    e.port.contactName=contactName;
    const result=await bringWithApproaches(e.port,'left',[plan0],()=>{},e.port.other);
    assert.equal(result.ok,false);
    assert.deepEqual(e.calls.map(c=>c.kind),['move'],'the pointed hand stays at contact');
    assert.match(result.message,/13 mm short of the working point/);
    return result.message;
  };
  for(const met of ['assumed folded dura at the tip and against the shaft','right instrument at the tip','a loose piece']){
    const message=await stop(async()=>met);
    assert.ok(message.includes(met),message);
    assert.doesNotMatch(message,/may be what it met|move the right instrument away/);
  }
  for(const ask of [undefined,async()=>null,async()=>{throw new Error('lost pose');}]){
    assert.match(await stop(ask),/stopped against something in its way/);
  }
});

test('a Bring move ends at the first contact the engine reports: short of the stand-off the tissue has moved, at it the way is done',async()=>{
  const stand=plan0.standoff.position;
  const stoppedAt=(e,mm)=>()=>{e.state.position=[stand[0],stand[1],stand[2]+mm];return {ok:false,status:'cancelled',reason:'FIRST_CONTACT'};};
  // without the engine's flag the move goal is the ordinary one
  let e=engine({start:{inserted:true}});
  await bringToStandoff(e.port,'left',plan0,()=>{});
  assert.equal(e.calls.at(-1).parameters,undefined);
  // short of the stand-off, an unpointed Bring says what it met and that the tissue has moved, and the sequence draws the hand back (cause 'short')
  e=engine({start:{inserted:true},results:{move:()=>stoppedAt(e,9)()}});e.port.stopOnContact=true;e.port.contactName=async()=>'Cerebral cortex (1.2 mm in)';
  let result=await bringToStandoff(e.port,'left',plan0,()=>{});
  assert.deepEqual(e.calls.at(-1).parameters,{stopOnContact:1});
  assert.equal(result.ok,false);assert.equal(result.cause,'short');assert.ok(Math.abs(result.reachedMm-9)<.5,String(result.reachedMm));
  assert.match(result.message,/met Cerebral cortex \(1\.2 mm in\), 13 mm short of the working point: the tissue has moved since this place was clear/);
  assert.deepEqual(e.calls.map(c=>c.kind),['move'],'nothing is driven on');
  // at the stand-off (within the reached tolerance) the contact is the arrival
  e=engine({start:{inserted:true},results:{move:()=>stoppedAt(e,.3)()}});e.port.stopOnContact=true;
  result=await bringToStandoff(e.port,'left',plan0,()=>{});
  assert.equal(result.ok,true);assert.deepEqual(e.calls.map(c=>c.kind),['move']);
});

test('a stopped hand is asked about once per stop, not on every frame it stays stopped',()=>{
  assert.equal(contactAskNeeded(undefined,0,[1,2,3]),true);
  assert.equal(contactAskNeeded({at:0,pos:[1,2,3]},1500,[1.1,2,3]),false,'pinned in the same place: no new question');
  assert.equal(contactAskNeeded({at:0,pos:[1,2,3]},20000,[1,2,3.3]),false);
  assert.equal(contactAskNeeded({at:0,pos:[1,2,3]},2000,[1,2,3.8]),true,'moved on and stopped somewhere else');
  assert.equal(contactAskNeeded({at:0,pos:[1,2,3]},31000,[1,2,3]),true,'a stop that lasts half a minute is looked at again');
  assert.equal(contactAskNeeded({at:0,pos:[1,2,3],axis:[0,0,1]},2000,[1,2,3],[0,.17,.985]),true,'leaned 10 degrees about a still tip: the shaft meets something else');
  assert.equal(toolMoved({pos:[1,2,3],axis:[0,0,1]},[1,2,3.5],[0,.05,.999],.8),false,'the name is kept while the pose is');
});

test('a way that presses soft tissue aside is told on arrival, and only then',()=>{
  const reply={status:'site',siteRasMm:[1,2,3],outwardRasUnit:[0,0,1],approachRasUnit:[0,0,1],surface:'Tumour rim',yielding:['Tumour rim','Cerebral cortex']};
  const plan=siteOutcome('left',reply,null,true).plan;
  assert.deepEqual(plan.yielding,['Tumour rim','Cerebral cortex']);
  assert.equal(arrivalText(plan,9),'Last Bring: at the working point · pointed surface (Tumour rim) · stopped at first contact with Tumour rim, Cerebral cortex, 9 mm short of the point: the way in is narrower than the tool');
  assert.equal(siteOutcome('left',{...reply,yielding:[]},null,true).plan.yielding,undefined);
  assert.equal(arrivalText({source:'pointer',surface:'Scalp skin',yielding:[]},4),'Last Bring: at the working point · pointed surface (Scalp skin) · tool reference 4 mm away');
});

test('every refusal reaches the card with the engine\'s own reason, and the advice after it is chosen by the CODE, not by reading the sentence',()=>{
  const sentence='no clear approach for the cusa to Scalp skin within 80 degrees of its surface normal; in the way: Skull cortical bone (162 of 162 ways)';
  const advice={
    NO_CLEAR_APPROACH:/Move the left instrument away or point at another place, then press F\.$/,
    SURFACE_BLOCKED:/Point at another place, or move what is in the way, then press F\.$/,
    NO_FACING_WAY:/Point at another place, then press F\.$/,
    NO_SURFACE:/Point at a surface the field draws \(tissue, not open space\), then press F\.$/,
    OWN_INSTRUMENT:/Point at the tissue, not at the right hand's own instrument, then press F\.$/};
  for(const [code,pattern] of Object.entries(advice)){
    // the same sentence under each code: only the code can change the advice (a "no way toward ... faces it" reason used to be told to move the other instrument)
    const out=siteOutcome('right',{status:'refused',code,reason:sentence},null,true);
    assert.equal(out.refused.startsWith(`There is no clear way to the working point: ${sentence}. `),true,code);
    assert.match(out.refused,pattern,code);
  }
  const faces=siteOutcome('left',{status:'refused',code:'NO_FACING_WAY',reason:'no way toward Scalp skin faces it: every axis lies along its surface or through it'},null,true);
  assert.doesNotMatch(faces.refused,/instrument away/,'the old regex sent this refusal to the other hand');
  // a code this renderer does not know, and the legacy registered-site codes, are never silent either
  assert.equal(siteOutcome('right',{status:'refused',code:'SOMETHING_NEW',reason:'x'},null,true).refused,'The engine refused the working point (SOMETHING_NEW): x. The right tool has not moved.');
  assert.match(siteOutcome('right',{status:'refused',code:'NO_SITE_NEAR',reason:'no registered pia within 12 mm'},null,true).refused,/^The physics world is not ready to say where the right tool can work \(no registered pia within 12 mm\)\./);
  assert.equal(siteOutcome('right',{status:'refused',code:'NO_SITE_NEAR',reason:'x'},null,false),null,'the Python engine keeps the rules of F for a start with no registered pia');
  assert.equal(siteOutcome('right',{status:'refused',code:'SOMETHING_NEW',reason:'x'},null,false).refused.includes('SOMETHING_NEW'),true);
  // no answer at all, and a bridge error, are told
  assert.match(siteOutcome('left',null,null,true).refused,/^The engine gave no answer to where the left tool can work/);
  assert.equal(siteOutcome('left',null,null,false),null);
  assert.equal(siteFailure('right','Local research engine is not running').refused,'The engine could not be asked where the right tool can work: Local research engine is not running. Try again; the tool has not moved.');
});

test('the native world tells a vessel estimate under the site on the card and does not move the site for it; the Python engine says nothing new',()=>{
  const site={status:'site',siteRasMm:[1,2,3],outwardRasUnit:[0,0,1],approachRasUnit:[0,0,1],veinEstimateVoxels:66};
  assert.equal(siteOutcome('right',site,null,true).plan.vesselVoxels,66);
  assert.equal(siteOutcome('right',site,null,false).plan.vesselVoxels,undefined);
  assert.equal(siteOutcome('right',{...site,veinEstimateVoxels:0},null,true).plan.vesselVoxels,undefined);
  assert.equal(arrivalText({source:'registered-site'},4.2),'Last Bring: at the working point · registered cortex site · tool reference 4 mm away');
  assert.equal(arrivalText({source:'registered-site',vesselVoxels:66},4),'Last Bring: at the working point · registered cortex site · tool reference 4 mm away · vessel estimated on the way to it (66 voxels)');
});

test('the native answer says when a hand in the field has to come in from outside',()=>{
  const site={status:'site',siteRasMm:[1,2,3],outwardRasUnit:[0,0,1],approachRasUnit:[0,0,1],routeViaExterior:true};
  assert.equal(siteOutcome('right',site,null,true).plan.viaExterior,true);
  assert.equal(siteOutcome('right',{...site,routeViaExterior:false,routeLiftMm:8},null,true).plan.liftMm,8);
  assert.equal(siteOutcome('right',{...site,routeLiftMm:8},null,false).plan.liftMm,undefined);
  const from={position:[1,2,9],quaternion:[0,0,0,1]};
  assert.deepEqual(siteOutcome('right',{...site,routeViaExterior:false,routeLiftMm:8,routeFrom:from},null,true).plan.liftFrom,from);
  assert.equal(siteOutcome('right',site,null,false).plan.viaExterior,undefined,'the Python engine never draws a hand out for it');
  assert.equal(siteOutcome('right',{...site,routeViaExterior:false},null,true).plan.viaExterior,undefined);
});

test('a tool at rest says what its shaft is against only when that is stiff, and as touching', () => {
  const bone={what:'Skull cortical bone',kind:'stiff',depthMm:.05,part:'shaft'},cortex={what:'Cerebral cortex',kind:'soft',depthMm:.17,part:'shaft'};
  assert.equal(restContactNote([cortex,bone]),'Touching Skull cortical bone against the shaft, Cerebral cortex against the shaft (0.2 mm in).');
  assert.equal(restContactNote([cortex]),null);
  assert.equal(restContactNote([{...bone,part:'tip'}]),null);
  assert.equal(restContactNote(null),null);
});

test('a stroke answer that arrives after a tool change began leaves the progress of the change on the card',()=>{
  assert.equal(strokeCard({status:'stroke'},true),undefined);
  assert.equal(strokeCard({status:'refused',reason:'a vessel is in the way'},true),undefined);
  assert.equal(strokeCard({status:'stroke'},false),null);
  assert.match(strokeCard({status:'refused',reason:'a vessel is in the way'},false),/^Cannot cut here\. a vessel is in the way/);
});

test('a registered site beside the pointed place is not called the working point: the card says how far it is',()=>{
  const reply={status:'site',siteRasMm:[1,2,3],outwardRasUnit:[0,0,1],approachRasUnit:[0,0,1],distanceFromPointMm:3.94};
  const plan=siteOutcome('right',reply,null,true).plan;
  assert.equal(plan.offsetMm,3.94);
  assert.doesNotMatch(arrivalText(plan,4),/pointed at/,'an unpointed Bring never reports a pointer offset');
  assert.equal(arrivalText({...plan,pointed:true},4),
    'Brought to the nearest registered site, 3.9 mm from the place pointed at · steer to it by hand');
  assert.match(arrivalText({...plan,pointed:true,vesselVoxels:66},4),/place pointed at · steer to it by hand · vessel estimated on the way to it \(66 voxels\)$/);
  // Within a grid cell of the pointed place it is the working point, and a pointed surface is the place itself whatever it was snapped by.
  assert.equal(arrivalText({...plan,pointed:true,offsetMm:1},4),'Last Bring: at the working point · registered cortex site · tool reference 4 mm away');
  assert.equal(siteOutcome('right',{...reply,surface:'Cerebral cortex'},null,true).plan.offsetMm,undefined);
});

test('unassisted, no Bring sentence names a parenchymal label or a vessel that is only estimated; assisted, they stay',()=>{
  // The label table the scene is built from: [name, material, display kind, , role].
  const table=readFileSync(new URL('../../src/resectionlab/surgical_host_rehearsal.py',import.meta.url),'utf8');
  const rows=[...table.matchAll(/^    \('([^']+)', '([^']+)', '([^']+)', '#[0-9a-f]{6}', '([^']+)', /gm)].map(([,name,kind,displayKind,role])=>({name,kind,displayKind,role}));
  const hidden=rows.filter(row=>unassistedWords(rows)(row.name)!==row.name);
  assert.ok(hidden.length>=7&&hidden.some(row=>row.kind==='tumor')&&hidden.some(row=>row.role==='cortex')&&hidden.every(row=>row.kind!=='vessel'),JSON.stringify(hidden));
  const spaced=word=>word.replace(/_/g,' ').replace(/([a-z])([A-Z])/g,'$1 $2').toLowerCase();
  const names=new Set(hidden.flatMap(row=>[row.name.toLowerCase(),spaced(row.role),spaced(row.displayKind)]).filter(word=>word!=='tissue'));   // `tissue` alone names no region
  const leaks=text=>[...names].filter(name=>text.toLowerCase().includes(name)).concat(/vessel|voxel|registered|prepared|planned/i.exec(text)?.[0]??[]);
  const site={status:'site',siteRasMm:[1,2,3],outwardRasUnit:[0,0,1],approachRasUnit:[0,0,1],distanceFromPointMm:.4,veinEstimateVoxels:45};
  const plan=siteOutcome('right',site,null,true,false).plan;
  const say=(source,labels,offsetMm,yielding)=>arrivalText({source,vesselVoxels:45,yielding,pointed:offsetMm!==undefined,offsetMm},4,labels);
  for(const source of Object.keys(workingSourceText))for(const offsetMm of [undefined,.4,3.9])for(const yielding of [undefined,['brain']]){
    const text=say(source,false,offsetMm,yielding);
    assert.deepEqual(leaks(text),[],text);
    assert.doesNotMatch(text,/undefined| ·  |· ·/);
  }
  assert.equal(say(plan.source,false,plan.offsetMm),'Last Bring: at the working point · surface near the pointer · tool reference 4 mm away');
  assert.equal(say(plan.source,false),'Last Bring: at the working point · surface nearby · tool reference 4 mm away','without a pointer it claims none');
  assert.equal(say(plan.source,false,3.9),'Brought to a surface 3.9 mm from the place pointed at · steer to it by hand');
  assert.equal(arrivalText({source:'pointer',vesselVoxels:45,surface:'Scalp skin'},4,false),'Last Bring: at the working point · pointed surface (Scalp skin) · tool reference 4 mm away');
  assert.equal(say('registered-site',true),'Last Bring: at the working point · registered cortex site · tool reference 4 mm away · vessel estimated on the way to it (45 voxels)');
  // A world that is not ready answers with the reason of the registered-site search, which names what lies under the dura.
  for(const code of ['NO_REGISTERED_PIA','CORTEX_NOT_EXPOSED','NO_SITE_NEAR']){
    const refusal=labels=>siteOutcome('right',{status:'refused',code,reason:'the dura is closed: the cortex is not exposed'},null,true,labels).refused;
    assert.deepEqual(leaks(refusal(false)),[],refusal(false));
    assert.match(refusal(true),/\(the dura is closed: the cortex is not exposed\)/);
  }
  // A blocked way: the engine names every blocker of the scene, in view or not. Unassisted says how near the best way gets and names none of them.
  const all=rows.map(row=>row.name);
  const reason=`no clear approach for the suction to ${all[0]} within 60 degrees of its surface normal; straight in, ${all.at(-1)} would stop it 12 mm short of the stand-off; in the way: ${all.join(', ')}`;
  for(const code of ['SURFACE_BLOCKED','NO_CLEAR_APPROACH','NO_FACING_WAY','NO_SURFACE','OWN_INSTRUMENT','A_CODE_OF_LATER']){
    const refusal=labels=>siteOutcome('right',{status:'refused',code,reason,straightStopMm:12.4},null,true,labels).refused,plain=refusal(false);
    assert.deepEqual(all.filter(name=>plain.toLowerCase().includes(name.toLowerCase())),[],plain);
    assert.deepEqual(leaks(plain),[],plain);
    assert.ok(refusal(true).includes(reason),'assisted keeps the engine sentence');
  }
  const blocked=more=>siteOutcome('right',{status:'refused',code:'SURFACE_BLOCKED',reason,...more},null,true,false).refused.split('. ')[0];
  assert.equal(blocked({straightStopMm:12.4}),'There is no clear way to the working point: something is in the way; straight in, the tool would stop 12 mm short of the stand-off');
  assert.equal(blocked({straightStopMm:0}),'There is no clear way to the working point: something is in the way; straight in, the tool would stop just short of the stand-off');
  assert.equal(blocked({}),'There is no clear way to the working point: something is in the way');
  // Another instrument is the operator's own doing: it is named, and said to be all that is in the way only where it is.
  const name='left instrument (brain retractor)';
  assert.match(blocked({instrumentInTheWay:{name,everyWay:true}}),/: the left instrument \(brain retractor\) is in the way$/);
  assert.match(blocked({instrumentInTheWay:{name,everyWay:false}}),/: something is in the way, in some directions the left instrument \(brain retractor\)$/);
});

test('a Bring reports a blocked opening direction even if it reached the same point another way',()=>{
  for (const followed of [true,false]) {
    const bore={followed,offsetMm:1.87};
    const site={status:'site',surface:'Bone',siteRasMm:[1,2,3],outwardRasUnit:[0,0,1],approachRasUnit:[0,0,1],bore};
    const {plan}=siteOutcome('left',site,null,true);
    assert.deepEqual(plan.point,[1,2,3]);
    const message=arrivalText(plan,4);
    assert.match(message,followed?/parallel to the opening/:/opening direction blocked/);
    assert.match(message,/point 1.9 mm off centre/);
  }
});

// A camera 200 mm above the field, 40 mm of it in view: half the picture is 20 mm at the working point.
const overhead={camera:{position:[0,0,200],target:[0,0,0],up:[0,1,0],verticalFovDeg:2*Math.atan(20/200)*180/Math.PI},pane:{width:800,height:800}};
const leaning=standoffPose([0,0,0],{axis:unit([-1,0,-1]),quaternion:orientAlong(unit([-1,0,-1]))});
const inPicture=pose=>{const at=projectToPane(microscopeBasis(overhead.camera),pose.position,overhead.camera.verticalFovDeg,800,800);return at.every(v=>v>=0&&v<=800);};
test('a tool is set down just outside the picture, over open way only, and never farther than the usual start',()=>{
  const edge=leavesPicture(overhead,leaning);
  assert.ok(edge>15&&edge<28);
  assert.ok(inPicture(exteriorPlacement(leaning,edge-.2))&&!inPicture(exteriorPlacement(leaning,edge)));
  const start=arrivalStart({standoff:leaning,openStartMm:0},overhead);
  assert.equal(start,edge+bringLimits.startOutsideMm);assert.ok(!inPicture(exteriorPlacement(leaning,start)));
  assert.equal(arrivalStart({standoff:leaning,openStartMm:start+2},overhead),start+2,'something lies on the way up to here: the tool starts before it');
  assert.equal(arrivalStart({standoff:leaning},overhead),null,'the engine did not say the way is open');
  assert.equal(arrivalStart({standoff:leaning,openStartMm:0},null),null);
  const upright=standoffPose([0,0,0],{axis:[0,0,-1],quaternion:orientAlong([0,0,-1])});
  assert.equal(arrivalStart({standoff:upright,openStartMm:0},overhead),null,'a way straight down the view never leaves it');
  const away=standoffPose([60,0,0],{axis:unit([-1,0,-1]),quaternion:orientAlong(unit([-1,0,-1]))});
  assert.equal(arrivalStart({standoff:away,openStartMm:0},overhead),null,'a place outside the picture keeps the usual start');
});
test('the near start goes through the same placement check and the same move; refused, the usual start is asked',async()=>{
  const plan={source:'pointer',approach:'prepared',point:[0,0,0],standoff:leaning,clear:null,marginFraction:null,deviationDeg:0,openStartMm:0};
  const run=async(answers,extra={})=>{
    const sent=[],hand={instrument:'cusa',inserted:false,active:false,grip:false,held:false,position:[0,0,60],quaternion:leaning.quaternion};
    const port={view:()=>overhead,stopOnContact:true,hand:()=>({...hand}),send:async goal=>{sent.push(goal);const answer=answers.shift()??{ok:true,status:'done',reason:null};
      if(answer.ok){hand.inserted=true;hand.position=goal.pose.position;}return answer;},...extra};
    return {sent,result:await bringToStandoff(port,'right',plan,()=>{})};
  };
  const back=goal=>dist(goal.pose.position,leaning.position),near=arrivalStart(plan,overhead);
  const first=await run([]);
  assert.deepEqual(first.sent.map(g=>g.kind),['place','move']);assert.ok(Math.abs(back(first.sent[0])-near)<1e-6);
  const usual=await run([],{view:undefined});
  assert.ok(Math.abs(back(usual.sent[0])-30)<1e-6);assert.deepEqual(first.sent[1],usual.sent[1],'the move in does not change');
  const refused={ok:false,status:'refused',reason:'PLACE_OCCUPIED: Scalp skin'};
  const moved=await run([refused]);
  assert.deepEqual(moved.sent.map(g=>g.kind),['place','place','move']);assert.ok(Math.abs(back(moved.sent[1])-30)<1e-6);
  const shut=await run([refused,refused]);
  assert.equal(shut.result.ok,false);assert.equal(shut.sent.length,2);assert.match(shut.result.message,/would start inside Scalp skin/);
  const stopped=await run([{ok:false,status:'cancelled',reason:null}]);
  assert.equal(stopped.sent.length,1,'a stop is a stop');
});
test('the card names the tool as arriving only once the engine has answered',()=>{
  assert.equal(changeText({stage:'moving',asking:true},'CUSA'),'Finding a clear way in…');
  assert.equal(changeText({stage:'placing',arriving:[0,0,0]},'CUSA'),'CUSA arriving…');
  assert.equal(changeText({stage:'withdrawing'},'CUSA'),'Withdrawing…');
  const reply={status:'site',siteRasMm:[0,0,0],outwardRasUnit:[0,0,1],openStartMm:6};
  assert.equal(siteOutcome('right',reply,null,true).plan.openStartMm,6);
  assert.equal(siteOutcome('right',{...reply,openStartMm:undefined},null,true).plan.openStartMm,undefined);
});
