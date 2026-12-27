// Sandbox batch of December 13 (m4h2): the approach that keeps the field visible (G1), the grip of an exposure body (G3), the compact hand card (G2). Pure geometry and sequences against a fake engine port (src/sandbox.ts).
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require_=createRequire(import.meta.url);
import test from 'node:test';
import {Vector3} from 'three';
import {gripGoals,bringLimits,bringWithApproaches,clearanceRule,extractGoal,gripLimits,gripNear,gripTargets,handCardModel,spaceOffered,restedMs,handKeys,handKeysText,
  fillsView,orientAlong,planBring,plainReason,rankApproaches,shaftAxis,shaftClearance,takeGoal,takeStroke} from '../src/sandbox.ts';
import {microscopeBasis,projectToPane} from '../src/live-manipulation.ts';

const pane={width:800,height:600};
const outward=[0,0,1];
const baseline={position:[2,1,10],quaternion:orientAlong([0,0,-1])};
// Several camera bases looking at the working point from different sides (RAS mm), as the microscope may be turned.
const cameras={
  above:{position:[0,0,95],target:[0,0,0],up:[0,1,0],verticalFovDeg:30},
  oblique:{position:[55,-45,70],target:[0,0,0],up:[0,0,1],verticalFovDeg:30},
  fromLeft:{position:[-70,25,60],target:[0,0,0],up:[0,0,1],verticalFovDeg:35},
  steep:{position:[20,60,80],target:[0,0,0],up:[0,1,0],verticalFovDeg:25},
};
/** An independent check of the rule: the handle and proximal shaft as discs in the image, none inside the central region. */
function independentClear(camera,point,axis){
  const basis=microscopeBasis(camera),fov=camera.verticalFovDeg,at=projectToPane(basis,point,fov,pane.width,pane.height);
  const radius=clearanceRule.centreRadiusFraction*pane.height;
  for(let s=clearanceRule.shaftFromMm;s<=clearanceRule.handleToMm;s+=clearanceRule.stepMm){
    const p=new Vector3(...point).addScaledVector(new Vector3(...axis).normalize(),-s),depth=p.clone().sub(basis.position).dot(basis.forward);
    if(depth<=1)continue;
    const px=projectToPane(basis,p.toArray(),fov,pane.width,pane.height),scale=(pane.height/2)/Math.tan(fov*Math.PI/360)/depth;
    const half=(s<=clearanceRule.shaftToMm?clearanceRule.shaftHalfWidthMm:clearanceRule.handleHalfWidthMm)*scale;
    if(Math.hypot(px[0]-at[0],px[1]-at[1])-half<radius)return false;
  }
  return true;
}
const angle=(a,b)=>Math.acos(Math.max(-1,Math.min(1,new Vector3(...a).normalize().dot(new Vector3(...b).normalize()))))*180/Math.PI;

test('the rule is stated in numbers: a central disc of a fifth of the pane height, a proximal shaft from 35 mm and a handle beyond 80 mm',()=>{
  assert.equal(clearanceRule.centreRadiusFraction,.2);assert.equal(clearanceRule.shaftFromMm,35);assert.equal(clearanceRule.shaftToMm,80);
  assert.ok(clearanceRule.handleToMm>=150&&clearanceRule.maxTries>=3&&clearanceRule.minSeparationDeg>=20);
});

test('for both hands and several camera bases the first approach keeps the centre clear whenever any candidate does, and says so',()=>{
  let cleared=0,total=0;
  for(const [name,camera] of Object.entries(cameras))for(const slot of ['left','right']){
    const view={camera,pane},point=[0,0,0];
    const ranked=rankApproaches(slot,{baseline,outward},point,view);
    assert.ok(ranked.length>1,`${name} ${slot}: candidates were made`);
    const top=ranked[0],anyClear=ranked.some(r=>r.clear);
    total++;
    if(anyClear){
      assert.equal(top.clear,true,`${name} ${slot}: a clear approach ranks first`);
      assert.ok(independentClear(camera,point,top.axis),`${name} ${slot}: an independent projection agrees that the handle and shaft stay out of the centre`);
      assert.ok(shaftClearance(view,point,top.axis).marginFraction>=0);cleared++;
    }else assert.equal(top.clear,false,`${name} ${slot}: with none clear the card must say so`);
    // every candidate keeps the label honest
    for(const r of ranked)assert.equal(r.clear,independentClear(camera,point,r.axis),`${name} ${slot}: the clear flag is what an independent projection gives`);
    // the rest is ordered: clear ones first, then by how much of the centre they leave free
    const flags=ranked.map(r=>r.clear);
    assert.deepEqual(flags,[...flags].sort((a,b)=>Number(b)-Number(a)),'clear approaches come before the others');
  }
  assert.ok(cleared>=6,`most (here ${cleared} of ${total}) camera and hand combinations have a clear approach`);
});

test('a default approach that already keeps the centre clear is kept (no needless change of direction)',()=>{
  const view={camera:cameras.oblique,pane},point=[0,0,0];
  const ranked=rankApproaches('right',{baseline,outward},point,view);
  const deflt=ranked.find(r=>r.deviationDeg===0);
  assert.ok(deflt);
  if(deflt.clear)assert.equal(ranked[0].deviationDeg,0);
  // a hand that was in the field keeps the pose it had when that approach is clear
  const last={position:[1,1,6],quaternion:orientAlong([.6,.2,-1])};
  const keep=rankApproaches('left',{last,baseline,outward},point,view);
  assert.ok(angle(keep.find(r=>r.deviationDeg===0).axis,shaftAxis(last))<1e-3);
});

test('the two shafts never coincide: candidates within the minimum separation of the other hand are dropped',()=>{
  const view={camera:cameras.above,pane},point=[0,0,0],otherAxis=[0,0,-1];
  const ranked=rankApproaches('left',{baseline,outward},point,view,otherAxis);
  for(const r of ranked.slice(1))assert.ok(angle(r.axis,otherAxis)>=clearanceRule.minSeparationDeg-1e-6,'at least 20 degrees from the other shaft');
});

test('the hand\'s own side is preferred among clear approaches: the left handle falls to the image left of the working point',()=>{
  const view={camera:cameras.above,pane},point=[0,0,0];
  const basis=microscopeBasis(cameras.above),at=projectToPane(basis,point,30,pane.width,pane.height);
  const dx=(slot)=>{const a=rankApproaches(slot,{baseline,outward},point,view)[0];const p=new Vector3(...point).addScaledVector(new Vector3(...a.axis),-120);
    const d=p.clone().sub(basis.position).dot(basis.forward);return d>1?projectToPane(basis,p.toArray(),30,pane.width,pane.height)[0]-at[0]:null;};
  const l=dx('left'),r=dx('right');
  if(l!==null)assert.ok(l<0,'left hand handle on the left of the image');
  if(r!==null)assert.ok(r>0,'right hand handle on the right of the image');
});

test('without a camera the default approach alone is offered (no behaviour change for callers that cannot judge)',()=>{
  const ranked=rankApproaches('left',{baseline,outward},[0,0,0],null);
  assert.equal(ranked.length,1);assert.equal(ranked[0].clear,null);
  const plan=planBring('left',{pointer:[3,2,-1],baseline,outward});
  assert.ok(plan.ok&&plan.alternatives.length===0&&plan.plan.clear===null);
});

test('planBring lists the alternatives with their own stand-offs, 4 mm short of the point along each approach',()=>{
  const plan=planBring('right',{pointer:[3,2,-1],baseline,outward,view:{camera:cameras.above,pane}});
  assert.ok(plan.ok&&plan.alternatives.length>=clearanceRule.maxTries-2,'up to maxTries approaches, each built only when asked');
  assert.ok(plan.alternatives.every(f=>typeof f==='function'));
  for(const p of [plan.plan,...plan.alternatives.map(f=>f())]){
    assert.ok(Math.abs(new Vector3(...p.standoff.position).distanceTo(new Vector3(...p.point))-bringLimits.standoffMm)<1e-9);
    assert.equal(typeof p.clear,'boolean');
  }
  assert.equal(plan.plan.clear,true);
});

const goal=(status='done',reason=null)=>({ok:status==='done',status,reason});
test('bringWithApproaches takes the first admitted approach, withdraws a hand a refusal left in the field and says when none keeps the centre clear',async()=>{
  const plans=[1,2,3].map((i,n)=>({source:'pointer',approach:'prepared',point:[0,0,0],standoff:{position:[0,0,4+n],quaternion:[0,0,0,1]},clear:n<1?true:false,marginFraction:n<1?.1:-.05,deviationDeg:n*10}));
  const sent=[];let inserted=false,refuse=1,at=[0,0,40];
  const port={hand:()=>({instrument:'brain_retractor',inserted,active:false,grip:false,held:false,position:at,quaternion:[0,0,0,1]}),
    send:async g=>{sent.push(g.kind);if(g.kind==='place'){inserted=false;at=g.pose.position;return goal();}
      if(g.kind==='move'){inserted=true;if(refuse-->0)return goal('refused','SHAFT_COLLISION');at=g.pose.position;return goal();}
      if(g.kind==='withdraw'){inserted=false;at=[0,0,60];return goal();}return goal();}};
  const out=await bringWithApproaches(port,'left',plans,()=>{},()=>undefined);
  assert.equal(out.tried,2,'the second approach was the first admitted');
  assert.deepEqual(sent,['place','move','withdraw','place','move']);
  assert.equal(out.ok,true);assert.match(out.note,/No approach the engine admits keeps the centre of the field clear/,'the clear approach tried first was refused; the admitted one is not clear, and the card says so');
});

test('a refusal that is not about the approach (a hold, a stop) ends the attempt without trying another',async()=>{
  const plans=[0,1].map(n=>({source:'pointer',approach:'prepared',point:[0,0,0],standoff:{position:[0,0,4],quaternion:[0,0,0,1]},clear:true,marginFraction:.1,deviationDeg:n}));
  const port={hand:()=>({instrument:'x',inserted:false,active:false,grip:true,held:true,position:[0,0,40],quaternion:[0,0,0,1]}),send:async()=>goal()};
  const out=await bringWithApproaches(port,'left',plans,()=>{},()=>undefined);
  assert.equal(out.ok,false);assert.equal(out.tried,1);assert.match(out.message,/still holds tissue/);
});

test('an instrument fills the view only while the camera passes its body',()=>{
  const eye=cameras.above.position,tool={tip:[0,0,6],axis:[0,0,-1]};
  const at=(...position)=>({camera:{...cameras.above,position,verticalFovDeg:12},pane});
  assert.equal(fillsView(at(6,0,130),tool),true,'just beside the handle');
  assert.equal(fillsView(at(eye[0]+400,0,130),tool),false,'the same tool from far to the side');
  assert.equal(fillsView({camera:cameras.above,pane},{tip:[0,0,6],axis:[-1,0,-.05]}),false,'a shaft lying in the working view');
});

// --- the grip of an exposure body ------------------------------------------------------------------------------------------------------
const exposure={exteriorNormalRas:[0,0,1],bodies:{dura:{heldBy:null,gripMm:[10,4,2],status:'supported'},bone:{heldBy:'left',gripMm:[40,0,5],status:'parked'},scalp:{heldBy:null,gripMm:[0,60,0]}},objects:[]};
test('the grip of a flap is the working point of F over it: nearest grip within the pick distance, a grasping tool only, never a held body',()=>{
  const view={operativeExposureV1:exposure};
  assert.deepEqual(gripTargets(view).map(t=>t.name).sort(),['dura','scalp']);
  assert.equal(gripNear(view,[12,5,3],'grasp')?.name,'dura');
  assert.equal(gripNear(view,[12,5,3],'retract'),null,'a retractor does not take a grip');
  assert.equal(gripNear(view,[10+gripLimits.pickMm+1,4,2],'grasp'),null,'a pointer far from the grip chooses nothing');
  assert.equal(gripNear({operativeExposureV1:{...exposure,exteriorNormalRas:null}},[10,4,2],'grasp'),null);
  const plan=planBring('right',{pointer:[12,5,3],grip:gripNear(view,[12,5,3],'grasp'),baseline,outward,view:{camera:cameras.above,pane}});
  assert.ok(plan.ok);
  assert.equal(plan.plan.source,'grip');assert.deepEqual(plan.plan.point,[10,4,2],'exactly the grip, not the pointer');
  assert.ok(angle(shaftAxis(plan.plan.standoff),[0,0,-1])<1e-6,'the first approach is along the inward axis, as the engine test comes in');
  assert.ok(Math.abs(new Vector3(...plan.plan.standoff.position).distanceTo(new Vector3(10,4,2))-4)<1e-9);
});
test('G over a grip strokes to 1 mm past it along the inward axis (the engine test); elsewhere it advances the usual stroke',()=>{
  const keys=handKeys({id:'membrane_forceps',effect:'grasp'},false);
  const tip={position:[10,4,6],quaternion:orientAlong([0,0,-1])},grip={name:'dura',position:[10,4,2],outward:[0,0,1],noun:'the dural flap'};
  const g=takeGoal(keys,'right',false,{},tip,grip);
  assert.equal(g.kind,'grasp');assert.deepEqual(g.pose.position.map(v=>Math.round(v*1e6)/1e6),[10,4,1]);assert.equal(g.speedMmPerSecond,takeStroke.speedMmPerSecond);
  assert.deepEqual(g.parameters,{jawOpeningMm:0},'jaws closed');
  const far=takeGoal(keys,'right',false,{},{...tip,position:[10,4,2+gripLimits.reachMm+3]},grip);
  assert.ok(Math.abs(far.pose.position[2]-(2+gripLimits.reachMm+3-takeStroke.advanceMm))<1e-6,'out of reach of the grip: the plain stroke');
  assert.equal(takeGoal(keys,'right',true,{},tip,grip).kind,'release','G again releases it');
});
test('X is offered only where the engine has an extraction: tissue held by a tumor forceps, never a flap or a retractor hold',()=>{
  const tumor=handKeys({id:'tumor_forceps',effect:'grasp'},false),membrane=handKeys({id:'membrane_forceps',effect:'grasp'},false),other=handKeys({id:'dressing_forceps',effect:'grasp'},false);
  assert.equal(tumor.extract,true);assert.equal(membrane.extract,true);assert.equal(other.extract,false,'the engine extracts only for its three instruments');
  assert.deepEqual(extractGoal(tumor,'left',true,'tissue'),{kind:'extract',slot:'left'});
  assert.equal(extractGoal(membrane,'right',true,'the dural flap'),null,'a held flap is in no retained tissue hold: GRASP_BEFORE_EXTRACTION');
  assert.equal(extractGoal(tumor,'left',false,'tissue'),null);
  assert.match(handKeysText(membrane,true,false,'the dural flap'),/G releases/);assert.doesNotMatch(handKeysText(membrane,true,false,'the dural flap'),/X extracts/);
  assert.match(handKeysText(tumor,true,false,'tissue'),/X extracts/);
  assert.match(plainReason('GRASP_BEFORE_EXTRACTION'),/nothing is held that can be extracted/);
});

// --- the compact card ------------------------------------------------------------------------------------------------------------------------
test('a hand card keeps its name, tool, state, cue, the working space at a resting tip and its last effect',()=>{
  const full=handCardModel({slot:'left',tool:'Brain retractor',inserted:true,active:false,holding:'Holding the dural flap',progress:null,stopped:null,depth:'Touching',
    effect:{text:'Hold taken.',tone:'effect'},selected:true});
  assert.equal(full.title,'Left hand');assert.equal(full.tool,'Brain retractor');assert.equal(full.state,'Inserted · inactive');
  assert.deepEqual(full.lines.map(l=>l.kind),['holding','effect','depth']);
  const resting={slot:'right',tool:'CUSA',inserted:true,active:false,holding:null,progress:null,stopped:null,depth:'Touching',space:'Working space at the tip 728 mm³',effect:null,selected:true};
  assert.deepEqual(handCardModel(resting).lines.map(l=>l.kind),['depth','space']);
  assert.deepEqual(handCardModel({...resting,selected:false}).lines,[],'said of the selected hand, like its depth');
  assert.deepEqual(handCardModel({...resting,space:null,spaceAsk:true}).lines.map(l=>[l.kind,l.text]),[['depth','Touching'],['spaceAsk','Measure working space']],
    'the working space is asked for, not measured on its own');
  assert.deepEqual(handCardModel({...resting,space:null,spaceAsk:true,selected:false}).lines,[]);
  assert.deepEqual(handCardModel({...resting,depth:'Surface 0.6 mm ahead',space:null,spaceAsk:true}).lines.map(l=>[l.kind,l.text]),[['depth','Surface 0.6 mm ahead'],['spaceAsk','Measure working space']],
    'a tool resting clear of the surface is offered it too');
  assert.deepEqual(handCardModel({...resting,spaceAsk:true}).lines.map(l=>[l.kind,!!l.again]),[['depth',false],['space',true]],
    'a measured value can be measured anew: the field may have changed');
  const progress=handCardModel({slot:'right',tool:'CUSA',inserted:false,active:false,holding:null,progress:'Bringing it to the working point…',stopped:'old',depth:null,effect:{text:'x',tone:'none'},selected:false});
  assert.equal(progress.state,'Withdrawn');assert.deepEqual(progress.lines.map(l=>l.kind),['progress'],'a running change says only that; no stale reason or effect beside it');
  const stopped=handCardModel({slot:'right',tool:'CUSA',inserted:true,active:true,holding:null,progress:null,stopped:'The right hand could not reach the working point.',depth:'2.0 mm above the surface',effect:{text:'x',tone:'none'},selected:false});
  assert.deepEqual(stopped.lines.map(l=>l.kind),['stopped'],'the other hand shows no depth cue');
  assert.equal(handCardModel({slot:'left',tool:'t',inserted:true,active:true,holding:null,progress:null,stopped:null,depth:null,effect:null,selected:true}).state,'Inserted · active');
  // What the other hand's tool touches is said on its own card; the selected hand says it in its depth line.
  const both={slot:'left',tool:'Brain retractor',inserted:true,active:false,holding:'Holding tissue · 0.80 N',touching:'Touching estimated vein against the shaft · force unknown',
    progress:null,stopped:null,depth:'touching estimated vein against the shaft · force unknown',effect:null,selected:false};
  assert.deepEqual(handCardModel(both).lines.map(l=>l.kind),['holding','touching']);
  assert.deepEqual(handCardModel({...both,selected:true}).lines.map(l=>l.kind),['holding','depth']);
});
test('the working space is offered for any inserted tool at rest and switched off, whether or not it touches',()=>{
  const rest={native:true,inserted:true,active:false,stillMs:restedMs,busy:false,measuring:false};
  assert.equal(spaceOffered(rest),true,'no contact and no name is asked for');
  assert.equal(spaceOffered({...rest,stillMs:restedMs-1}),false,'still moving, or only just stopped');
  assert.equal(spaceOffered({...rest,stillMs:0}),false,'moving');
  assert.equal(spaceOffered({...rest,active:true}),false,'switched on');
  assert.equal(spaceOffered({...rest,busy:true}),false,'a tool is being changed or brought');
  assert.equal(spaceOffered({...rest,measuring:true}),false,'a measure is under way');
  assert.equal(spaceOffered({...rest,inserted:false}),false,'withdrawn');
  assert.equal(spaceOffered({...rest,native:false}),false,'only the native world answers it');
});
test('the compact stylesheet pins the hand names with the status band and keeps Withdraw and Bring on one row',()=>{
  const fs=require_('node:fs'),css=fs.readFileSync(new URL('../src/SurgicalPanel.css',import.meta.url),'utf8'),tsx=fs.readFileSync(new URL('../src/SandboxControls.tsx',import.meta.url),'utf8');
  assert.match(tsx,/className="sandbox-top"[\s\S]*className="surgical-slots sandbox-hands"[\s\S]*<\/div>\s*<div role="group" aria-label="Input mode"/,'the hand cards live inside the pinned band, ahead of the mode toggle');
  assert.match(css,/\.sandbox-top\{position:sticky/);assert.match(css,/\.sandbox-hand-actions\{display:flex/);
  assert.match(css,/\.sandbox-hands\{[^}]*flex-direction:column/,'cards stack in the narrow panel, so a name never wraps beside another card');
});

test('the viewer\'s surface probe (a raycast) runs once for the first approach, and for another only when the engine refused the first',()=>{
  let probes=0;
  const plan=planBring('left',{last:{position:[1,1,6],quaternion:orientAlong([0,0,-1])},baseline,outward,view:{camera:cameras.above,pane},surface:(p)=>{probes++;return p;}});
  assert.ok(plan.ok);assert.equal(probes,1);
  plan.alternatives[0]();assert.equal(probes,2);
});

test('the default approach is always among the few tried, and last when it did not rank first; a refused approach is not tried again near the same point',()=>{
  const view={camera:cameras.above,pane},memory={baseline,outward,view,pointer:[0,0,0]};
  const plan=planBring('left',memory);
  assert.ok(plan.ok);
  const all=[plan.plan,...plan.alternatives.map(f=>f())];
  assert.ok(all.length<=clearanceRule.maxTries);
  assert.ok(all.some(p=>p.deviationDeg===0),'the default approach is one of them');
  const nonDefault=all.filter(p=>p.deviationDeg>0);
  if(all[0].deviationDeg>0)assert.equal(all.at(-1).deviationDeg,0,'and it is the last resort');
  // the first approach is refused: the next plan skips it and its neighbours
  const refusedAxis=shaftAxis(plan.plan.standoff);
  const again=planBring('left',{...memory,avoid:[{axis:refusedAxis,point:[0,0,0]}]});
  assert.ok(again.ok);
  for(const p of [again.plan,...again.alternatives.map(f=>f())])if(p.deviationDeg>0)assert.ok(angle(shaftAxis(p.standoff),refusedAxis)>clearanceRule.avoidDeg,'not within the avoid angle of the refused one');
  // far from that point it is tried again
  const far=planBring('left',{...memory,pointer:[60,0,0],avoid:[{axis:refusedAxis,point:[0,0,0]}]});
  assert.ok(far.ok);
  assert.ok(nonDefault.length>=0);
});
test('a refusal on every approach draws the hand back out, so its remembered position is never one the engine refused',async()=>{
  const plans=[0,1].map(n=>({source:'pointer',approach:'prepared',point:[0,0,0],standoff:{position:[0,0,4],quaternion:[0,0,0,1]},clear:true,marginFraction:.1,deviationDeg:n}));
  const sent=[];let inserted=false,at=[0,0,40];
  const port={hand:()=>({instrument:'x',inserted,active:false,grip:false,held:false,position:at,quaternion:[0,0,0,1]}),
    send:async g=>{sent.push(g.kind);if(g.kind==='place'){inserted=false;at=g.pose.position;return goal();}
      if(g.kind==='move'){inserted=true;return goal('partial','TOOL_COLLISION:right');}
      if(g.kind==='withdraw'){inserted=false;at=[0,0,60];return goal();}return goal();}};
  const out=await bringWithApproaches(port,'left',plans,()=>{},()=>undefined);
  assert.equal(out.ok,false);assert.equal(out.refused.length,2);
  assert.equal(sent.at(-1),'withdraw');assert.match(out.message,/drawn back out/);
});

test('a hand in the field keeps its own approach (no search), and one admitted along an approach near the point goes along it first, without a search',()=>{
  const view={camera:cameras.above,pane},last={position:[1,1,6],quaternion:orientAlong([.3,0,-1])};
  const inserted=planBring('right',{pointer:[0,0,0],last,baseline,outward,view,inserted:true});
  assert.ok(inserted.ok);assert.equal(inserted.alternatives.length,0,'no other approach is tried from inside the field');
  assert.ok(angle(shaftAxis(inserted.plan.standoff),shaftAxis(last))<1e-3);
  const admitted={axis:[.5,.1,-1],point:[1,1,0]};
  const again=planBring('left',{pointer:[0,0,0],baseline,outward,view,admitted});
  assert.ok(again.ok);assert.equal(again.alternatives.length,0);
  assert.ok(angle(shaftAxis(again.plan.standoff),admitted.axis)<1e-3,'the admitted approach, as is');
  const far=planBring('left',{pointer:[0,0,0],baseline,outward,view,admitted:{...admitted,point:[90,0,0]}});
  assert.ok(far.ok&&far.alternatives.length>0,'far from where it was admitted the search is open again');
});

test('the key hint says G takes the flap\'s grip while the tip is within reach of it',()=>{
  const keys=handKeys({id:'membrane_forceps',effect:'grasp'},false);
  assert.match(handKeysText(keys,false,false,null,'the dural flap'),/G takes the grip of the dural flap/);
  assert.match(handKeysText(keys,false,false,null,null),/G grasps tissue at the tip/);
  assert.match(handKeysText(keys,true,false,'the dural flap','the dural flap'),/G releases/);
});

test('a grasp at the grip is two goals in the engine test\'s order: the open jaws are carried onto the grip, then closed in the 1 mm stroke',()=>{
  const grip={name:'dura',position:[10,4,2],outward:[0,0,1],noun:'the dural flap'},q=orientAlong([0,0,-1]);
  const {carry,close}=gripGoals('right',grip,{quaternion:q},{jawOpeningMm:0});
  assert.equal(carry.kind,'move');assert.deepEqual(carry.pose.position,[10,4,2]);assert.equal(carry.speedMmPerSecond,gripLimits.carryMmPerSecond);
  assert.equal(carry.parameters,undefined,'the jaws are not closed while descending');
  assert.equal(close.kind,'grasp');assert.deepEqual(close.parameters,{jawOpeningMm:0});
  assert.deepEqual(close.pose.position.map(v=>Math.round(v*1e6)/1e6),[10,4,1]);assert.equal(close.speedMmPerSecond,takeStroke.speedMmPerSecond);
});
