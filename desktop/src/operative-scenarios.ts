/** Readout text for the engine's opt-in operative scenarios. Every line names
 * what it is: a scenario, a model estimate, navigation as the system reports
 * it, rehearsal truth (audit data a surgeon would not have), or UNKNOWN.
 * Nothing here is computed beyond formatting the engine's own fields, except
 * the renderer's tip proximity, which is labelled estimated. */
import type {OperatorMapping,OperatorNavigation,SurfaceSample,SurgicalOutcome,SurgicalView} from './surgical-types';
import {brainShiftSummary,type BrainShiftViewV1} from './viewer/brainShiftField.ts';
import {nativeWounds} from './viewer/nativeWorld.ts';

type Point3=[number,number,number];
export type ScenarioTone='scenario'|'navigation'|'truth'|'estimate'|'unknown'|'injury'|'bleeding'|'suction';
export interface ScenarioLine {key:string;tone:ScenarioTone;text:string}

export interface NavigationReading {kind:'navigation';reportedImageRasMm:Point3;imageRegion:{regionId:number;name:string;material:string|null}|null;
  distanceToPlannedTumourMm?:number;nearestPlannedTumourImageRasMm?:Point3;registration?:{declaredTargetErrorRmsMm:number}}
export interface NavigationTruth {tipRasMm:Point3;registrationErrorMm:Point3;navigationErrorMm:number;
  nearestTumourEdge?:{discrepancyMm:number};trueDistanceToRemainingTumourMm?:number|null;
  tissueUnderTip?:{name:string;shiftMm:Point3}|null}
export interface MappingFamily {result:string;nearestTract?:string;estimatedDistanceMm?:number;marginMm?:number;reason?:string;decisionWithinUncertainty?:boolean}
export interface MappingObservation {kind:'model-estimate';category:'mapping';probe:string;position:Point3|null;result:string;
  imageAssociation?:'registered-preoperative'|'outside-image'|'unregistered';contactDetected?:boolean;
  parameters:Record<string,number>;effectiveCurrentMa:number|null;estimatedReachMm:number|null;uncertaintyMm:number;
  families:Record<string,MappingFamily>;unknownFamilies:string[];tracts:Array<{id:string;regionName:string;family:string;estimatedDistanceMm:number|null}>}
export interface BleedingWound {id:string;segment:string;kind:string;kindStatus?:string;calibreMm?:number;flowCalibreMm?:number;calibre?:string;
  openingFraction?:number;sealFraction:number;rateMm3PerSecond:number;lossMm3:number;cells:number[];openedAtSeconds:number;
  /** Native world (woundsV1): the wound's current RAS position, carried by the tissue (else the cells' centre). */
  positionRas?:Point3}
export interface VesselBleedingState {wounds:Record<string,BleedingWound>;bloodLossMm3:number;lossByKindMm3:Record<string,number>;
  tumourOozeMm3:number;rateMm3PerSecond:number;depositedMm3:number;
  oozeCells?:Record<string,[faceBits:number,activeAreaMm2:number,outletCell:number,stoppedBy:number,doseActivationSeconds:number,lossMm3:number]>;
  oozeSourceRasMm?:Record<string,Point3>}
export interface InjuryDisplay {contused:number[];lacerated:number[];vesselInjured:number[];totalsMm3:{contused:number;lacerated:number;vessel:number};
  avulsions:number;eventCount:number;events:Array<{kind:string;code:string;structures:string[];regions:string[];instrument:string}>}
export interface TipProximity {tip:Point3;slot:string;instrument:string;
  tract:{name:string;distanceMm:number}|null;vessel:{name:string;distanceMm:number}|null;searchMm:number}

const mm=(n:number|null|undefined,digits=1)=>typeof n==='number'&&Number.isFinite(n)?`${n.toFixed(digits)} mm`:'unknown';
const ml=(mm3:number)=>mm3<100?`${mm3.toFixed(1)} mm³`:`${(mm3/1000).toFixed(mm3<1000?2:1)} mL`;
function bleedingRate(mm3PerSecond:number) {
  const mlPerMinute=mm3PerSecond*.06;
  return mlPerMinute<.05?`${Number(mm3PerSecond.toPrecision(3))} mm³/s`:`${mlPerMinute.toFixed(1)} mL/min`;
}
const familyName:Record<string,string>={motor:'motor',language:'language',vision:'visual',other:'other'};

function requiresObservation(view:SurgicalView|null|undefined) {
  return !!view&&(view.operatorObservationV1!==undefined||!!view.operativeExposureV1);
}

function currentObservation(view:SurgicalView|null|undefined) {
  const observation=view?.operatorObservationV1;
  return observation&&observation.stateId===view?.stateId?observation:null;
}

export function observedSeconds(view:SurgicalView,audit=false) {
  return !audit&&requiresObservation(view)?currentObservation(view)?.elapsedSeconds:view.metrics.elapsedSeconds;
}

export function observedSlots(view:SurgicalView,audit=false) {
  if(!audit&&view.episodeDisplay){
    const slots:Record<string,Pick<SurgicalView['slots'][string],'instrument'|'active'|'inserted'>>={};
    for(const name of Object.keys(view.episodeDisplay.hands)){
      const slot=view.slots[name];
      if(slot)slots[name]={instrument:slot.instrument,active:slot.active,inserted:slot.inserted};
    }
    return slots;
  }
  return !audit&&requiresObservation(view)?currentObservation(view)?.slots??{}:view.slots;
}

export function latestOperatorReading(view:SurgicalView|null|undefined):Record<string,unknown>|null {
  if(!requiresObservation(view))return view?.observations?.at(-1)??null;
  const observation=currentObservation(view);
  if(!observation)return null;
  const rows=[observation.navigation,observation.fieldInspection,...Object.values(observation.mapping)];
  const latest=rows.filter(row=>row!=null).sort((a,b)=>b.observationIndex-a.observationIndex)[0];
  return latest?{...latest}:null;
}

export function latestNavigation(view:SurgicalView|null|undefined,audit=false):{reading:NavigationReading|OperatorNavigation;truth:NavigationTruth|null;index:number}|null {
  if(!audit&&requiresObservation(view)){
    const reading=currentObservation(view)?.navigation;
    return reading?{reading,truth:null,index:reading.observationIndex+1}:null;
  }
  const observations=view?.observations??[];
  const readings=observations.filter(o=>o.kind==='navigation');
  if(!readings.length)return null;
  const truths=audit?((view as {navigationV1?:{privilegedTruth?:{readings?:NavigationTruth[]}}}).navigationV1?.privilegedTruth?.readings)??[]:[];
  return {reading:readings.at(-1) as unknown as NavigationReading,truth:truths.length===readings.length?truths.at(-1)!:null,index:readings.length};
}

export function latestMapping(view:SurgicalView|null|undefined,audit=false):MappingObservation|OperatorMapping|null {
  if(!audit&&requiresObservation(view)){
    const rows=Object.values(currentObservation(view)?.mapping??{});
    return rows.filter(row=>row!=null).sort((a,b)=>b.observationIndex-a.observationIndex)[0]??null;
  }
  const row=[...(view?.observations??[])].reverse().find(o=>o.kind==='model-estimate'&&o.category==='mapping');
  return (row as unknown as MappingObservation)??null;
}

/** "Model estimate: motor response likely, CST within ~X mm (±U)" or an UNKNOWN reason; no-response is never stated as safe. */
export function mappingText(row:MappingObservation|OperatorMapping,audit=false):string {
  if(!audit||!('families' in row)){
    const response=row.result==='supplied_evidence'?'Supplied site evidence':'Patient functional response UNKNOWN';
    if(row.imageAssociation!=='registered-preoperative')return response;
    const nearest=row.tracts.filter(t=>t.estimatedDistanceMm!=null)
      .sort((a,b)=>a.estimatedDistanceMm!-b.estimatedDistanceMm!)[0];
    return nearest?`${response} · preoperative ${nearest.regionName} ${mm(nearest.estimatedDistanceMm)} from registered site`:
      `${response} · tract distance unavailable at registered site`;
  }
  const uncertainty=`±${row.uncertaintyMm.toFixed(1)} mm`;
  const current=row.effectiveCurrentMa!=null?` at ${row.effectiveCurrentMa.toFixed(1)} mA`:'';
  const responding=Object.entries(row.families).filter(([,f])=>f.result==='model_estimate_response');
  if(responding.length){
    const [family,f]=responding.sort((a,b)=>(a[1].estimatedDistanceMm??0)-(b[1].estimatedDistanceMm??0))[0];
    return `Model estimate${current}: ${familyName[family]??family} response likely, ${tractLabel(row,f.nearestTract)} within ~${(f.estimatedDistanceMm??0).toFixed(1)} mm (${uncertainty})`;
  }
  const silent=Object.entries(row.families).filter(([,f])=>f.result==='model_estimate_no_response');
  if(silent.length){
    const [family,f]=silent.sort((a,b)=>(a[1].estimatedDistanceMm??0)-(b[1].estimatedDistanceMm??0))[0];
    return `Model estimate${current}: no ${familyName[family]??family} response; nearest ${tractLabel(row,f.nearestTract)} ~${(f.estimatedDistanceMm??0).toFixed(1)} mm (${uncertainty}). No response is not evidence of safety`;
  }
  const motor=row.families.motor;
  const reason=motor?.reason??Object.values(row.families).find(f=>f.reason)?.reason;
  if(/no tract evidence/i.test(reason??'')||!row.tracts.length)return 'UNKNOWN: no tract evidence';
  if(/outside declared tract coverage/i.test(reason??''))return 'UNKNOWN: tip outside the declared tract coverage';
  if(/awake/i.test(reason??''))return 'UNKNOWN: this tract needs an awake patient performing tasks';
  if(/cortical/i.test(reason??''))return 'UNKNOWN: a cortical probe without a tract response is not evidence';
  return `UNKNOWN: ${reason??'no model estimate'}`;
}

function tractLabel(row:MappingObservation,id:string|undefined){
  const tract=row.tracts.find(t=>t.id===id);
  const name=(tract?.regionName??id??'tract').replace(/\s*\(tract\)\s*$/i,'');
  return /corticospinal|\bcst\b/i.test(name)?'CST':name;
}

export function bleedingSummary(state:VesselBleedingState|undefined) {
  if(!state)return null;
  const wounds=Object.values(state.wounds??{});
  const open=wounds.filter(w=>w.sealFraction<1);
  const count=(kind:string)=>open.filter(w=>w.kind===kind).length;
  const oozeSites=Object.values(state.oozeCells??{}).filter(site=>site[1]>0&&!site[3]).length;
  return {open:open.length,total:wounds.length,artery:count('artery'),vein:count('vein')+count('sinus'),unknown:count('uncertain'),
    lossMm3:state.bloodLossMm3,rateMm3PerSecond:state.rateMm3PerSecond,oozeMm3:state.tumourOozeMm3,oozeSites,
    unknownLossMm3:wounds.filter(w=>w.kind==='uncertain').reduce((s,w)=>s+w.lossMm3,0)};
}

export function fieldInspection(view:SurgicalView,audit=false) {
  const row=!audit&&requiresObservation(view)?currentObservation(view)?.fieldInspection:
    [...(view.observations??[])].reverse().find(o=>o.kind==='surface-fluid-inspection');
  if(!row)return null;
  const sample=row.after as SurfaceSample|undefined;
  if(!sample)return null;
  return {sample,before:row.before as SurfaceSample|undefined,radiusMm:Number(row.radiusMm),actionNumber:Number(row.actionNumber),columns:Number(row.sampleColumns)};
}

const suctionReleaseText={'hold-force-exceeded':'grip released under load','vacuum-off':'grip released with vacuum off',
  'vacuum-reduced':'grip released after vacuum reduction','support-removed':'grip released after supporting tissue was removed'};

function portFlow(ports:readonly {modeledFlowMm3PerSecond:number|null}[]) {
  let rate=0,unknown=0;
  for(const port of ports){
    if(finite(port.modeledFlowMm3PerSecond))rate+=port.modeledFlowMm3PerSecond;
    else unknown++;
  }
  return {rate,unknown};
}

export function scenarioReadout(view:SurgicalView|null|undefined,proximity?:TipProximity|null,audit=false):ScenarioLine[] {
  if(!view)return [];
  const lines:ScenarioLine[]=[];
  const cutWallGrip=view.physics?.brain?.declaration?.frazierContactRevision===1;
  for(const [hand,grip] of Object.entries(currentObservation(view)?.suctionGrip??{})){
    const release=grip.release;
    const status=grip.engaged?'grip engaged at this state':release?
      `${suctionReleaseText[release.reason]} · action ${release.actionNumber} at ${release.elapsedSeconds.toFixed(1)} s`:'no grip at this state';
    lines.push({key:`suction-grip-${hand}`,tone:'suction',text:`Simulated ${hand} ${cutWallGrip?'cut-wall ':''}suction · ${status}${cutWallGrip?' · grip requires supported, edited tissue':''}`});
  }
  const shift=audit?brainShiftSummary(view.brainShiftV1 as BrainShiftViewV1|undefined):null;
  if(shift)lines.push({key:'shift',tone:'scenario',text:shift.started?
    `Brain shift scenario · peak ${mm(shift.peakMm)}${shift.level<shift.steps?` (settling to ${mm(shift.declaredPeakMm)})`:''} · target moved ${mm(shift.targetMovedMm)}`:
    'Brain shift scenario · begins at dural opening'});
  const nav=latestNavigation(view,audit);
  if(nav){
    const {reading,truth}=nav;
    const registered=reading.registration?.declaredTargetErrorRmsMm;
    // What the tip is on is the engine's tissue now (seen through the microscope); the image label is the
    // preoperative image at the reported, registered and unshifted position, which can differ.
    const tip=view.navigationTipV1&&view.navigationTipV1.stateId===view.stateId?view.navigationTipV1:null;
    const on=tip?`tip on ${tip.tissue?.name??'UNKNOWN'} · `:'';
    lines.push({key:'nav',tone:'navigation',text:`Navigation · ${on}${tip?'preoperative image at the reported position shows':'image shows'} ${reading.imageRegion?.name??'outside image'} · ${mm(reading.distanceToPlannedTumourMm)} to nearest preoperative tumour voxel centre`+
      (typeof registered==='number'?` · declared registration RMS ${mm(registered)}`:'')+' · uncompensated for shift'});
    if(truth)lines.push({key:'nav-truth',tone:'truth',text:`Rehearsal truth · navigation off ${mm(truth.navigationErrorMm)}`+
      (truth.trueDistanceToRemainingTumourMm!=null?` · tumour actually ${mm(truth.trueDistanceToRemainingTumourMm)} away`:'')+
      (truth.nearestTumourEdge?` · edge moved ${mm(truth.nearestTumourEdge.discrepancyMm)}`:'')});
  }
  const mapping=latestMapping(view,audit);
  if(mapping)lines.push({key:'map',tone:audit&&mapping.result!=='unknown'?'estimate':'unknown',
    text:mappingText(mapping,audit)});
  const field=fieldInspection(view,audit);
  if(field){
    const observed=field.sample;
    const duration=observed.elapsedSeconds-(field.before?.elapsedSeconds??NaN);
    const initial=field.before?.mixedFluidMm3;
    const first=field.before?.assessableColumns,last=observed.assessableColumns;
    const changedCoverage=(first!==undefined||last!==undefined)&&!(first&&last&&first.length===last.length&&
      first.every(([i,j],n)=>i===last[n][0]&&j===last[n][1]));
    const pair=changedCoverage
      ?(observed.mixedFluidMm3==null?'mixed fluid UNKNOWN':`${ml(observed.mixedFluidMm3)} visible mixed fluid`)
        +' at the final observation · measured area changed'
      :finite(initial)&&finite(observed.mixedFluidMm3)&&duration>0
      ?`visible mixed fluid ${Number(initial.toFixed(2))} → ${Number(observed.mixedFluidMm3.toFixed(2))} mm³ in ${Number(duration.toFixed(1))} s`
      :observed.mixedFluidMm3==null?'mixed fluid UNKNOWN':`${ml(observed.mixedFluidMm3)} visible mixed fluid`;
    const comparison=!audit&&currentObservation(view)?.fieldInspection?.sameSightlineDepth;
    const depth=comparison&&finite(comparison.deeperMm)&&Number(comparison.deeperMm.toFixed(1))!==0
      ?` · axial surface ${mm(Math.abs(comparison.deeperMm))} ${comparison.deeperMm>0?'deeper':'shallower'} than at action ${comparison.priorActionNumber} (includes tissue motion)`:'';
    lines.push({key:'local-field',tone:'scenario',text:`Last surface inspection · action ${field.actionNumber} · ${field.radiusMm} mm radius · `+
      pair+(observed.centerObscured?' · centre obscured':` · ${observed.visibleColumns}/${field.columns} surface columns visible`)+
      (observed.hardwareOccludedColumns?` · ${observed.hardwareOccludedColumns} blocked by hardware`:'')+depth});
  }
  const lumen=view.vesselLumenV1?.coverage;
  if(lumen)lines.push({key:'vessel-coverage',tone:'estimate',
    text:`Source vessel estimate · ${lumen.boundPaths}/${lumen.sourcePaths} fitted paths map to vessel cells`+
      (lumen.excludedPaths?` · wall geometry UNKNOWN on ${lumen.excludedPaths} paths`:'')+' · patient flow UNKNOWN'});
  if(view.vesselLumenV1?.segments.some(segment=>segment.unresolvedSourceSpans?.length))lines.push({key:'vessel-source-extent',tone:'estimate',
    text:'Some fitted vessel continuations show source geometry only · local wall support UNKNOWN'});
  if(!audit)return lines;
  if(view.vesselLumenV1){
    const {segments}=view.vesselLumenV1;
    const lost=segments.filter(row=>row.continuity==='source-wall-support-removed').length;
    const incomplete=segments.filter(row=>row.continuity==='source-wall-support-incomplete').length;
    if(lost||incomplete)lines.push({key:'vessel-retained-coverage',tone:'estimate',
      text:`Simulated vessel walls · paths without support ${lost} · paths with partial support ${incomplete} · affected flow UNKNOWN`});
  }
  for(const path of view.vesselLumenV1?.segments??[]){
    const {rate,unknown}=portFlow(path.openPorts??[]);
    const unknownOutflow=rate>0?` · known modeled wound outflow ${bleedingRate(rate)} · total wound outflow UNKNOWN`:
      ' · modeled wound outflow UNKNOWN';
    if(path.flowStatus!=='assumed-research'||!path.hydraulicArcMm||!finite(path.signedFlowMm3PerSecond)){
      if(unknown)lines.push({key:`lumen-flow-${path.id}`,tone:'unknown',text:`Vessel path ${path.sourcePathIndex}${unknownOutflow}`});
      continue;
    }
    const [start,end]=path.hydraulicArcMm;
    const distal=`${Number(path.signedFlowMm3PerSecond.toPrecision(3))} mm³/s`;
    const outflow=unknown?unknownOutflow:path.openPorts.length?` · modeled wound outflow ${bleedingRate(rate)}`:' · no modeled wound outlet';
    lines.push({key:`lumen-flow-${path.id}`,tone:'truth',
      text:`Assumed pressure · path ${path.sourcePathIndex} · arc ${start.toFixed(1)}–${end.toFixed(1)} mm · downstream axial flow ${distal}`+
        outflow});
  }
  const bleeding=bleedingSummary(view.vesselBleedingV1 as VesselBleedingState|undefined);
  if(bleeding&&(bleeding.total||bleeding.lossMm3>0)){
    const kinds=[bleeding.artery&&`${bleeding.artery} arterial`,bleeding.vein&&`${bleeding.vein} venous`,bleeding.unknown&&`${bleeding.unknown} kind UNKNOWN`].filter(Boolean).join(', ');
    const mixed=bleeding.unknownLossMm3>0&&bleeding.unknownLossMm3<bleeding.lossMm3;
    const sources=[];
    if(bleeding.open)sources.push(`${bleeding.open} open wound${bleeding.open>1?'s':''} (${kinds})`);
    else if(bleeding.total)sources.push('vascular wounds sealed');
    if(bleeding.oozeSites)sources.push(`modelled tumour-bed ooze · ${bleeding.oozeSites} active ${bleeding.oozeSites===1?'site':'sites'}`);
    else if(bleeding.oozeMm3>0)sources.push('recorded tumour-bed ooze');
    lines.push({key:'bleed',tone:'bleeding',text:`Bleeding · ${sources.join(' · ')||'source unspecified'} · loss ${ml(bleeding.lossMm3)}`+
      (bleeding.rateMm3PerSecond>0?` · ${bleedingRate(bleeding.rateMm3PerSecond)}`:'')+
      (bleeding.unknown||bleeding.unknownLossMm3>0?` · UNKNOWN kind bled at the arterial law${mixed?` (${ml(bleeding.unknownLossMm3)})`:''}`:'')});
  }
  const injury=view.surgicalInjuryV1 as InjuryDisplay|undefined;
  if(injury&&injury.eventCount){
    const structures=[...new Set(injury.events.flatMap(e=>e.structures))];
    const checkpoint=view.episodeDisplay?.stale.includes('surgicalInjuryV1')?' at checkpoint':'';
    lines.push({key:'injury',tone:'injury',text:`Injury recorded${checkpoint} · contused ${injury.totalsMm3.contused.toFixed(0)} mm³ · lacerated ${injury.totalsMm3.lacerated.toFixed(0)} mm³`+
      (injury.vesselInjured.length?` · ${injury.vesselInjured.length} vessel cells`:'')+(injury.avulsions?` · ${injury.avulsions} avulsion${injury.avulsions>1?'s':''}`:'')+
      (structures.length?` · ${structures.join(', ')}`:'')});
  }
  if(proximity&&(proximity.tract||proximity.vessel))lines.push({key:'near',tone:'estimate',text:`Estimated from labels, ${proximity.instrument.replaceAll('_',' ')} tip · `+
    [proximity.tract?`${proximity.tract.name} ${mm(proximity.tract.distanceMm)}`:`no tract within ${proximity.searchMm} mm`,
     proximity.vessel?`${proximity.vessel.name} ${mm(proximity.vessel.distanceMm)}`:`no vessel within ${proximity.searchMm} mm`].join(' · ')});
  return lines;
}

export type UrgentTone='bleeding'|'injury'|'navigation'|'contact';
export interface PracticeStatus {elapsed:string;removed:string;bloodLoss:string;urgent:{tone:UrgentTone;text:string;detail?:string;cusaEffectProximity?:true}|null;
  /** What the C++ world says of the vessels its tools have opened; absent without a wound. */
  vessel?:{text:string;flowing:boolean}}
const finite=(n:unknown):n is number=>typeof n==='number'&&Number.isFinite(n);

/** What the C++ world's ledger and wound rows say about blood: its simulated account, not a measurement. Null without them (a
 * Python episode, or no ledger received). */
export function nativeBlood(view:SurgicalView):{loss:string;vessel?:{text:string;flowing:boolean}}|null{
  const ledger=view.nativeWorldV1?view.fluidLedgerV1:undefined;
  if(ledger?.width!==12||ledger.rows.length<12)return null;
  // Ledger columns (docs/episode-stream-contract.md): 2 bled, 6 the blood still held.
  const bled=ledger.rows[2],held=ledger.rows[6],wounds=nativeWounds(view.woundsV1),open=wounds.filter(wound=>!wound.sealed);
  // Each number stays on one line with its unit where the narrow window wraps this sentence.
  const flow=open.reduce((sum,wound)=>sum+wound.flowMm3PerS,0),mm3=(n:number)=>`${Math.round(n)}\u00a0mm³`;
  const vessel=open.some(wound=>wound.flowMm3PerS>=1)?{flowing:true,
    text:`A vessel is open and bleeding, modelled ${mm3(flow)}/s · ${mm3(bled)} bled, ${mm3(held)} in the field`}:
    open.length?{flowing:false,text:'A cut vessel is open · no flow now'}:wounds.length?{flowing:false,text:'The cut vessel is sealed'}:undefined;
  return {loss:ml(bled),...(vessel?{vessel}:{})};
}

/** The operative status reports observations. Model accounting requires an explicit teaching audit, except the native world's blood line, which says it is modelled. */
export function practiceStatus(view:SurgicalView,originalTargetMm3?:number|null,audit=false,
  outcome?:SurgicalOutcome|null,selectedHand?:string):PracticeStatus {
  const seconds=observedSeconds(view,audit);
  const elapsed=finite(seconds)?`${Math.floor(seconds/60)}:${String(Math.floor(seconds%60)).padStart(2,'0')}`:'time unknown';
  const blood=nativeBlood(view),vessel=blood?.vessel?{vessel:blood.vessel}:{};
  if(!audit){
    const field=fieldInspection(view);
    const receipt=outcome?.status==='accepted'&&outcome.stateId&&outcome.stateId===view.stateId
      &&(!selectedHand||outcome.passiveContact?.slot===selectedHand)?outcome.passiveContact:undefined;
    const parts=receipt?.parts;
    const shaft=parts?.includes('shaft'),tip=parts?.includes('tip');
    const cusa=receipt&&view.cusaPassiveContactModel?.revision===1&&observedSlots(view)?.[receipt.slot]?.instrument==='cusa';
    const contact=cusa?(shaft?'Shaft contacted tissue':tip?'Inactive CUSA contact guard engaged':null):
      shaft&&tip?'Tip and shaft contacted tissue':shaft?'Shaft contacted tissue':tip?'Tip contacted tissue':null;
    const proximity=cusa&&receipt?.cusaEffectProximity?'Inactive CUSA effect range near tissue':null;
    return {elapsed,removed:'Residual UNKNOWN',bloodLoss:'',...vessel,urgent:contact?{tone:'contact',text:contact,
      ...(proximity?{detail:proximity,cusaEffectProximity:true}:{})}:proximity?{tone:'contact',text:proximity,cusaEffectProximity:true}:
      field?.sample.centerObscured?{tone:'bleeding',text:'Field obscured at last inspection'}:null};
  }
  const remaining=view.originalTargetResidualMm3;
  const atCheckpoint=(field:'originalTargetResidualMm3'|'surgicalInjuryV1')=>view.episodeDisplay?.stale.includes(field)?' at checkpoint':'';
  const removed=finite(originalTargetMm3)&&originalTargetMm3>0&&finite(remaining)?
    `${+(100*(originalTargetMm3-remaining)/originalTargetMm3).toFixed(1)}% of target${atCheckpoint('originalTargetResidualMm3')}`:'target removal unknown';
  const bleeding=bleedingSummary(view.vesselBleedingV1 as VesselBleedingState|undefined);
  const ports=view.vesselLumenV1?.segments.flatMap(s=>s.openPorts??[])??[];
  const woundVolume=ports.reduce((total,port)=>total+port.generatedMm3,0);
  const bloodLoss=blood?`loss ${blood.loss}`:bleeding&&finite(bleeding.lossMm3)?`loss ${ml(bleeding.lossMm3+woundVolume)}`:
    ports.length?`modeled vessel loss ${ml(woundVolume)}`:'blood loss not modelled';
  let urgent:PracticeStatus['urgent']=null;
  const injury=view.surgicalInjuryV1 as InjuryDisplay|undefined;
  const truth=latestNavigation(view,true)?.truth;
  const {rate:woundRate,unknown}=portFlow(ports);
  if(woundRate>0){
    urgent={tone:'bleeding',text:unknown?`Known modeled vessel outflow ${bleedingRate(woundRate)} · total UNKNOWN`:
      `Modeled vessel outflow ${bleedingRate(woundRate)}`};
  }else if(bleeding&&(bleeding.open||bleeding.oozeSites&&bleeding.rateMm3PerSecond>0)){
    const detail=bleeding.open?`${bleeding.open} open${bleeding.unknown?' · kind UNKNOWN':''}`:'Modelled tumour-bed ooze';
    urgent={tone:'bleeding',text:`Bleeding${bleeding.rateMm3PerSecond>0?` ${bleedingRate(bleeding.rateMm3PerSecond)}`:''}`,
      detail:detail+(unknown?' · vessel outflow UNKNOWN':'')};
  }else if(unknown){
    urgent={tone:'bleeding',text:'Modeled vessel outflow UNKNOWN'};
  }
  else if(injury?.eventCount){
    const structures=[...new Set(injury.events.flatMap(e=>e.structures))];
    urgent={tone:'injury',text:`Injury${atCheckpoint('surgicalInjuryV1')} · lacerated ${injury.totalsMm3.lacerated.toFixed(0)} mm³`,...(structures.length?{detail:`${structures[0]}${structures.length>1?` +${structures.length-1}`:''}`}:{})};
  }else if(truth&&finite(truth.navigationErrorMm)&&truth.navigationErrorMm>=1)
    urgent={tone:'navigation',text:`Rehearsal truth · navigation off ${mm(truth.navigationErrorMm)}`};
  return {elapsed,removed,bloodLoss,urgent,...vessel};
}
