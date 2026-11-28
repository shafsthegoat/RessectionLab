'use strict';

const assert=require('node:assert/strict');
const {inputScript}=require('./verify-eden-planning-helpers.cjs');

function chooseDryFace(survey,affine){
  const columns=new Map(survey.columns.map(([i,j,k])=>[[i,j].join(),k]));
  const wet=new Set(survey.pools.map(p=>p.ij.join()));
  const mid=[0,1].map(a=>survey.columns.reduce((n,p)=>n+p[a],0)/survey.columns.length);
  const candidates=[];
  for(const [i,j,k] of survey.columns){
    if(k==null)continue;
    const distance=Math.hypot(i-mid[0],j-mid[1]);
    if(distance<5||distance>12)continue;
    const heights=[];
    for(let di=-3;di<=3;di++)for(let dj=-3;dj<=3;dj++){
      if(Math.hypot(di,dj)>3)continue;
      const key=[i+di,j+dj].join(),height=columns.get(key);
      if(height!=null&&!wet.has(key))heights.push(height);
    }
    if(heights.length!==29||Math.max(...heights)>k)continue;
    candidates.push({voxel:[i,j,k],relief:Math.max(...heights)-Math.min(...heights),distance});
  }
  candidates.sort((a,b)=>a.relief-b.relief||Math.abs(a.distance-8)-Math.abs(b.distance-8));
  const face=candidates[0];
  assert(face,'The visible survey has no dry, supported three-cell-radius patch');
  const point=affine.slice(0,3).map(row=>row[3]+face.voxel.reduce((n,v,i)=>n+v*row[i],0));
  return {...face,rasMm:point};
}

// Exercise the actual panel on a disposable, verified practice checkpoint.
// The recorder owns the native responses and saves only the normal window.
async function exerciseFieldControls({spec,plan,latest,js,click,wait,paint,pane,focusPoint,range,photo}){
  const start=latest(),hand=spec.hand;
  assert(['left','right'].includes(hand)&&start.position===plan.actions.length);
  assert.equal(start.view.stateId,plan.actions.at(-1).stateAfter);
  assert.equal(start.practiceEpisode?.episodeId,start.branchId);
  const result={sourceStateId:start.view.stateId,sourcePosition:start.position,branch:start.branchId,steps:[],panels:[]};
  let aim=spec.inspectionRasMm;
  if(spec.surveyAction){
    const n=spec.surveyAction;
    assert(Number.isInteger(n)&&n>0&&n<start.position);
    await js(inputScript('Surgical timeline',n));
    await wait(()=>latest().position===n&&latest().view.stateId===plan.actions[n-1].stateAfter,'recorded open-field surface survey');
    const view=latest().view,survey=view.operatorObservationV1?.surfaceSurvey;
    assert.equal(view.operatorObservationV1?.stateId,view.stateId);
    assert.equal(survey?.actionNumber,n);
    assert(survey.columns.length&&view.scene.affine);
    const selected=chooseDryFace(survey,view.scene.affine);
    aim=selected.rasMm;
    result.disposableAim={...selected,sourceStateId:view.stateId,surveyAction:n};
    await js(inputScript('Surgical timeline',start.position));
    await wait(()=>latest().position===start.position&&latest().view.stateId===start.view.stateId&&!latest().playback,
      'verified editable endpoint');
  }
  if(aim){
    await range('Viewing angle',0);
    await range('Field / magnification',30);
    await focusPoint(aim);
  }
  async function normalField(stateId){
    const shown=await pane(stateId,null,{inspectionWorkspace:true});
    assert.equal(shown.view,'surgeon');
    assert.equal(shown.inspection,false);
    assert.equal(shown.teachingAudit,false);
    return shown;
  }
  const initialField=await normalField(start.view.stateId);
  result.initialField={stateId:start.view.stateId,camera:initialField.camera,gpuSerial:initialField.gpuSerial,
    sourceSurfaces:initialField.sourceSurfaces,...await photo('editable-field')};
  let lastFieldSerial=initialField.gpuSerial;
  const assessment='[aria-label="Resection assessment"]';
  const show=async(name,focus=assessment)=>{
    await js(`document.querySelector(${JSON.stringify(focus)}).scrollIntoView({block:'start'})`);
    await paint();
    const view=latest().view;
    const presented=await normalField(view.stateId);
    const text=await js(`document.querySelector(${JSON.stringify(assessment)}).innerText`);
    result.panels.push({name,position:latest().position,stateId:view.stateId,gpuSerial:presented.gpuSerial,
      displayedText:text,...await photo(name)});
    return text;
  };
  async function step(label,perform){
    const before=latest();
    await perform();
    await wait(()=>latest()!==before&&!!latest().outcome,label+' native response');
    const after=latest(),outcome=after.outcome;
    assert(['accepted','partial'].includes(outcome.status),label+' refused: '+(outcome.reasonCode??outcome.reason??outcome.status));
    assert.equal(after.position,before.position+1,label+' did not advance the recorded action');
    assert.equal(after.branchId,start.branchId);
    const native=after.timeline[after.position-1];
    assert.equal(native.stateBefore,before.view.stateId);
    assert.equal(native.stateAfter,after.view.stateId);
    // Give the normal microscope a new submission at the accepted boundary.
    // Return to the same camera before measuring or recording the field.
    const angle=await js(`Number(document.querySelector('[aria-label="Viewing angle"]').value)`);
    await range('Viewing angle',angle<70?angle+1:angle-1);
    await range('Viewing angle',angle);
    await paint();
    const presented=await normalField(after.view.stateId);
    assert(presented.gpuSerial>lastFieldSerial,label+' has no fresh GPU receipt');
    assert(['target','position','up'].every(key=>
      initialField.camera[key].every((v,i)=>Math.abs(v-presented.camera[key][i])<1e-5)),
    label+' changed the microscope camera');
    lastFieldSerial=presented.gpuSerial;
    result.steps.push({label,position:after.position,stateBefore:before.view.stateId,stateAfter:after.view.stateId,
      gpuSerial:presented.gpuSerial,action:native.action,outcome:outcome.status,
      reasonCode:outcome.reasonCode??null,events:outcome.events??[]});
    return after.view;
  }
  await click(hand+' hand');
  const select=async(name)=>{
    if(latest().view.slots[hand].instrument!==name)
      await step('Select '+name,()=>js(inputScript('Practice instrument',name)));
    assert.equal(latest().view.slots[hand].instrument,name);
  };
  const publicEvidence=view=>{
    assert.equal(view.operatorObservationV1?.stateId,view.stateId);
    return view.operatorObservationV1;
  };
  // An exterior test records whether the electrodes actually touched tissue.
  // A negative result is a valid demonstrated diagnostic.
  await select('bipolar_forceps');
  await js(inputScript('Power · model units',0));await paint();
  await js(inputScript('Jaw opening · mm',0));await paint();
  if(!latest().view.slots[hand].inserted)await step('Place the closed bipolar at zero power',()=>click('Place tool'));
  else if((latest().view.slots[hand].parameters.jawOpeningMm??Infinity)>.5)
    await step('Close the bipolar jaws at zero power',()=>click('Apply tool'));
  assert((publicEvidence(latest().view).slots[hand].parameters.jawOpeningMm??Infinity)<=.5);
  const diagnostic=await step('Check bipolar contact at zero power',()=>click('Check bipolar contact at zero power'));
  assert.deepEqual(result.steps.at(-1).action.parameters,{power:0});
  const contact=publicEvidence(diagnostic).bipolarContact;
  assert(contact&&contact.actionNumber===latest().position&&contact.slot===hand);
  result.bipolar=contact;
  const bipolarText=await show('bipolar-contact');
  assert(bipolarText.includes(contact.contactDetected?'Both electrodes contacted':'Bilateral tissue contact unconfirmed'));
  if(latest().view.slots[hand].inserted)await step('Withdraw the bipolar',()=>click('Withdraw tool'));
  await select('dressing_forceps');
  assert(!Object.values(latest().view.slots).some(slot=>slot.active));
  const beforeCount=publicEvidence(latest().view).intendedRetainedHemostats??0;
  if(aim){
    assert(aim.length===3&&aim.every(Number.isFinite));
    for(const [i,axis] of ['R','A','S'].entries()){await js(inputScript('Tool position '+axis,aim[i]));await paint();}
    await js(`(()=>{const el=[...document.querySelectorAll('${assessment} summary')].find(e=>e.textContent==='Assess resection margin'||e.textContent==='Record another margin assessment');
      if(!el.parentElement.open)el.click()})()`);
    await step('Inspect the selected local surface',()=>click('Inspect surface for 2 s'));
  }
  const site=publicEvidence(latest().view).dressingSite;
  assert(site,'No observed accessible material face at the chosen site');
  result.inspectedSite=site;
  await show('dressing-inspected','[aria-label="Haemostatic dressing"]');
  const aligned=await step('Align the withdrawn forceps',()=>click('Align forceps above inspected surface'));
  assert(aligned.slots[hand].position.every((v,i)=>Math.abs(v-site.approachPose.position[i])<1e-5));
  const dressed=await step('Place retained haemostatic dressing',()=>click('Place retained haemostatic dressing'));
  assert.equal(result.steps.at(-1).action.fieldDressingRevision,1);
  assert.equal(result.steps.at(-1).action.fieldObservationIndex,site.observationIndex);
  const evidence=publicEvidence(dressed);
  assert.equal(evidence.intendedRetainedHemostats,beforeCount+1);
  result.intendedRetainedHemostats=evidence.intendedRetainedHemostats;
  assert((await show('dressing-retained')).includes('Tissue beneath the material is obscured'));
  const exposed=await step('Withdraw the dressing forceps',()=>click('Withdraw tool'));
  assert.equal(exposed.slots[hand].inserted,false);
  assert.equal(publicEvidence(exposed).intendedRetainedHemostats,result.intendedRetainedHemostats);
  assert((await show('dressing-after-withdrawal')).includes('Tissue beneath the material is obscured'));
  return result;
}

module.exports={exerciseFieldControls};
