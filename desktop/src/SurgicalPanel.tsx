import {SimulationProfileDetails} from './SimulationProfileDetails';
import {PracticeControls} from './PracticeControls';
import {SandboxControls,SandboxFault} from './SandboxControls';
import type {SandboxWorldControl} from './SandboxControls';
import type {SandboxStartInfo} from './sandbox';
import {cusaPassiveConfigureAction,cutBoundarySetupIssue,fluidLawOption,integratedCentreUnknown,integratedLabels,integratedNextAction,integratedSetupIssue,integratedStatus,integratedStepping,localTissueConfigureAction,practiceConfigurations,practiceFieldTargets,practiceSolverReading,practiceStartIssue,practiceStartRequest,removalFieldOption,steppingChoices,supportsPassiveBluntContact} from './practice-input';
import type {IntegratedItem,PracticeConfiguration,PracticeFluidLaw,SteppingChoice} from './practice-input';
import {SelectedPlanResult} from './SelectedPlanResult';
import {SurgicalMovieExport} from './SurgicalMovieExport';
import {ExposureControls} from './ExposureControls';
import {cusaAccessMessage} from './operative-exposure-types';
import {ResectionAssessmentPanel} from './ResectionAssessmentPanel';
import {SurgicalWorkflow} from './SurgicalWorkflow';
import {workflowPlannerOptions} from './surgical-workflow-data';
import type {SurgicalWorkflowStage} from './surgical-workflow-data';
import type {Point3} from './viewer/coordinates';
import {PatientPositionControls} from './PatientPositionControls';
import {useEffect,useId,useRef,useState} from 'react';
import type {ReactNode} from 'react';
import {Euler,Quaternion} from 'three';
import type {SurgicalController} from './use-surgical';
import type {SurgicalRegion,SurgicalImportOptions,SurgicalOutcome,SurgicalView} from './surgical-types';
import './SurgicalPanel.css';
import {reconstructedPrefix,surgicalReplayRoutes} from './surgical-authority.ts';
import {nextSurgicalPlaybackFrame,surgicalPlaybackPosition,SurgicalPlaybackClock} from './surgical-playback.ts';
import {ResearchPlanningPanel} from './ResearchPlanningPanel';
import {SectorStrategiesPanel} from './SectorStrategiesPanel';
import {JointStrategiesPanel} from './JointStrategiesPanel';
import {StagedStrategiesPanel} from './StagedStrategiesPanel';
import {PrecisionContinuationPanel} from './PrecisionContinuationPanel';
import {RetractionStudyPanel} from './RetractionStudyPanel';
import {ConsequenceComparisonPanel} from './ConsequenceComparisonPanel';
import {LearnedSectorExecutionPanel} from './LearnedSectorExecutionPanel';
import {RescueLearningPanel} from './RescueLearningPanel';
import {LearnedExecutionPanel} from './LearnedExecutionPanel';
import {PatientCusaLearningPanel} from './PatientCusaLearningPanel';
import {FrozenCusaExecutionPanel} from './FrozenCusaExecutionPanel';
import {aspirationParameterSpecs,cusaContactModel,cusaParameterSpecs,SELECTIVE_CUSA_SCHEMA,supportsFrazierCutWallGrip} from './cusa-research';
import {FullCaseRehearsalPanel} from './FullCaseRehearsalPanel';
import {PlanarBladeManeuverPanel} from './PlanarBladeManeuverPanel';
import {SurgicalOutcomeSummary,amount} from './SurgicalOutcomeSummary';
import {legacySteppingLabel,summarizeSurgicalEvents} from './surgical-types.ts';
import {SandboxField,chooseFieldDisplay,unassistedStart,useFieldDisplay} from './field-display.ts';
import {latestOperatorReading,mappingText,observedSeconds,observedSlots,scenarioReadout,type MappingObservation} from './operative-scenarios.ts';
const materials=['unknown','bone','soft_tissue','tumor','membrane','vessel','fluid','functional_region'];
/** Closed native details still mount their children. Defer large read-only
 * records until opened so replay does not reconcile thousands of hidden rows. */
function RecordedDetails({summary,children}:{summary:ReactNode;children:()=>ReactNode}){
  const [open,setOpen]=useState(false);
  return <details onToggle={event=>setOpen(event.currentTarget.open)}><summary>{summary}</summary>{open?children():null}</details>;
}
function Numeric({value,onChange,label,min,max,step=.1}:{value:number;onChange:(n:number)=>void;label:string;min?:number;max?:number;step?:number}){
  const [draft,setDraft]=useState(String(+value.toFixed(3))),focused=useRef(false);
  useEffect(()=>{if(!focused.current)setDraft(String(+value.toFixed(3)));},[value]);
  return <input aria-label={label} type="number" min={min} max={max} step={step} value={draft} onFocus={()=>{focused.current=true;}} onChange={e=>{setDraft(e.target.value);const n=e.target.valueAsNumber;if(Number.isFinite(n)&&(min===undefined||n>=min)&&(max===undefined||n<=max))onChange(n);}} onBlur={()=>{focused.current=false;}}/>;
}
const parameterSpecs:Record<string,{label:string;min:number;max:number;default:number}>={rpm:{label:'Drill speed · rpm',min:0,max:80000,default:40000},forceN:{label:'Contact force · N',min:0,max:20,default:1},duty:{label:'Drill duty fraction',min:0,max:1,default:1},amplitudeMa:{label:'Stimulus amplitude · mA',min:0,max:20,default:1},frequencyHz:{label:'Frequency · Hz',min:0,max:500,default:60},pulseWidthUs:{label:'Pulse width · µs',min:0,max:1000,default:100},radiusMm:{label:'Tip radius · mm',min:.1,max:12,default:2},depthMm:{label:'Working depth · mm',min:.1,max:20,default:2},flowMm3PerSecond:{label:'Flow · mm³/s',min:0,max:1000,default:20},power:{label:'Power · model units',min:0,max:10,default:1},jawOpeningMm:{label:'Jaw opening · mm',min:0,max:12,default:2}};

/** The Sandbox's one choice of what the display says about tissue labels (field-display.ts). */
export function FieldDisplayChoice(){
  const display=useFieldDisplay();
  return <fieldset className="field-display-choice"><legend>Tissue labels</legend>
    <label><input type="radio" name="field-display" value="unassisted" checked={display==='unassisted'} onChange={()=>chooseFieldDisplay('unassisted')}/>Unassisted</label>
    <label><input type="radio" name="field-display" value="assisted" checked={display==='assisted'} onChange={()=>chooseFieldDisplay('assisted')}/>Assisted</label>
    <p className="surgical-note">{display==='unassisted'?'As in surgery: tissue is coloured from the scan, the slices are the scan alone, and neither a label nor a planned opening is shown.'
      :'Model labels colour the tissue and the slices. Not what a surgeon would see.'}</p>
  </fieldset>;
}

function ActionResult({outcome,title,onWithdraw,teaching=false}:{outcome:Pick<SurgicalOutcome,'reason'|'events'>&{status:string;completedFraction?:number};title:string;onWithdraw?:()=>void;teaching?:boolean}){
  const summaries=summarizeSurgicalEvents(outcome.events??[]);
  const explanation:Record<string,string>={
    TISSUE_ASPIRATION_IN_PROGRESS:'The tip is held at retained tissue while finite aspiration work accumulates.',
    WITHDRAW_BEFORE_EXCHANGE:'Withdraw this instrument before exchanging it.',
    WITHDRAW_BOTH_TOOLS_BEFORE_SETUP:'Withdraw and deactivate both instruments before changing the setup.',
    SHAFT_COLLISION:'Retained tissue blocks the shaft. Shorten or redirect the next stroke.',
    TOOL_COLLISION:'The instruments would collide. Reposition one hand before retrying.',
    RETAINED_TISSUE_COLLISION:'Retained tissue blocks this movement. Shorten or redirect the next stroke.',
    CONTINUUM_SMALL_GRADIENT_DOMAIN:'The requested deformation exceeds this research model’s supported range. The accepted state is unchanged.',
    CONTINUUM_UNSUPPORTED_RIGID_COMPONENT:'The local tissue component lacks declared mechanical support.',
  };
  const why=outcome.reason?explanation[outcome.reason.split(':')[0]]:undefined;
  return <section aria-label={title} className="surgical-preview" role="status"><strong>{title} · {outcome.status}</strong>
    {outcome.status==='partial'&&Number.isFinite(outcome.completedFraction)&&<p>{+(100*outcome.completedFraction!).toFixed(1)}% completed · accepted partial state is displayed.</p>}
    {outcome.reason&&<p>{why??outcome.reason.replaceAll('_',' ')}</p>}
    {onWithdraw&&outcome.reason?.startsWith('WITHDRAW_BEFORE_EXCHANGE')&&<button onClick={onWithdraw}>Set action to withdraw</button>}
    <details><summary>{teaching?'Teaching audit · action events and technical reason':'Action events and technical reason'}</summary>
      {outcome.reason&&<p><code>{outcome.reason}</code></p>}
      {summaries.length?<ul>{summaries.map(s=><li key={s.kind}>{s.label}{s.count>1?` (${s.count} samples)`:''}{s.details.length?`: ${s.details.join(' · ')}`:''}</li>)}</ul>:<p>No effect events were reported.</p>}
    </details>
  </section>;
}
const displayValue=(value:unknown):string=>value===undefined||value===null?'Not supplied':typeof value==='object'?JSON.stringify(value):String(value).replaceAll('_',' ');
function StimulationObservation({observation,preview}:{observation:Record<string,unknown>;preview:boolean}){
  const evidence=Array.isArray(observation.evidence)?observation.evidence:[];
  return <section aria-label="Latest stimulation observation" className="surgical-preview"><strong>{preview?'Preview':'Latest recorded'} stimulation observation</strong>
    {observation.kind==='model-estimate'&&<p>{mappingText(observation as unknown as MappingObservation)}</p>}
    <dl>{[['Probe',observation.probe],['Patient response',observation.result==='supplied_evidence'?'Supplied site evidence':'UNKNOWN'],
      ['Registered image RAS · mm',observation.imageAssociation==='registered-preoperative'?observation.position:'UNKNOWN']].map(([label,value])=><div key={String(label)}><dt>{String(label)}</dt><dd>{displayValue(value)}</dd></div>)}</dl>
    <p>Stimulus: {Object.entries((observation.parameters??{}) as Record<string,unknown>).map(([key,value])=>`${parameterSpecs[key]?.label??key}: ${displayValue(value)}`).join(' · ')||'Parameters not supplied'}</p>
    {evidence.length?<details><summary>Supplied evidence · {evidence.length} records</summary><ol>{evidence.map((record,i)=><li key={i}>{record&&typeof record==='object'?<dl>{Object.entries(record).map(([key,value])=><div key={key}><dt>{key.replaceAll('_',' ')}</dt><dd>{displayValue(value)}</dd></div>)}</dl>:displayValue(record)}</li>)}</ol></details>:observation.result!=='supplied_evidence'&&<p>Patient functional response UNKNOWN.</p>}
  </section>;
}

function DeclaredFields({data}:{data:Record<string,unknown>}){
  return <dl className="surgical-declared-fields">{Object.entries(data).map(([key,value])=><div key={key}><dt>{key.replace(/([a-z])([A-Z])/g,'$1 $2').replaceAll('_',' ')}</dt><dd>{value&&typeof value==='object'&&!Array.isArray(value)?<details><summary>Declared fields</summary><DeclaredFields data={value as Record<string,unknown>}/></details>:displayValue(value)}</dd></div>)}</dl>;
}
function SceneResearchDetails({view,preview}:{view:SurgicalView;preview:boolean}){
  const source=view.scene.source,adapter=source?.adapter,physics=view.physics??view.scene.physics;
  const v2=physics?.profile?.schema==='resectionlab.tissue-physics.v2';
  const continuum=physics?.brain?.model==='resectionlab.voxel-continuum.v1';
  const localHex=physics?.brain?.model==='tissueMechanicsV3';
  const vascular=physics?.vessel?.model==='resectionlab.vascular-graph.v1'?physics.vessel:undefined;
  const patientDerivative=adapter?.type==='native-patient-research-derivative';
  const refinement=source?.workingGridRefinement as {schema?:unknown;factor?:unknown;noNewAnatomy?:unknown}|undefined;
  const mapped=new Set(view.scene.regions.map(r=>r.material));
  const metrics:Record<string,unknown>={...view.metrics,...physics?.metrics};
  const metricLabels:Record<string,string>={severedVesselConnections:'Severed local vessel adjacencies',activeVesselWounds:'Active modeled wound outlets',modeledVesselFluidGeneratedMm3:'Modeled vessel fluid generated · mm³',modeledVesselReservoirMm3:'Modeled vessel fluid retained · mm³'};
  const wounds=physics?.wounds??view.sources?.filter(s=>s.kind==='modeled-vessel-wound');
  return <section aria-label="Scene provenance and research behavior" className="surgical-research-context">
    {patientDerivative&&<div className="surgical-warning"><strong>Patient-derived research estimate</strong><p>This scene is derived from patient anatomy. Material properties and flow behavior are declared research assumptions, not measured patient physiology. Derived geometry is separate from source annotations.</p></div>}
    {adapter?.warnings?.length? <ul className="surgical-warning">{adapter.warnings.map((warning,i)=><li key={i}>{warning}</li>)}</ul>:null}
    <p className="surgical-note">Scene grid: {view.scene.resolutionMm.map(n=>+n.toFixed(3)).join(' × ')} mm · {view.scene.shape.join(' × ')} cells.</p>
    {refinement?.schema==='resectionlab.surgical-working-grid-refinement.v1'&&refinement.factor===2&&refinement.noNewAnatomy===true&&<p className="surgical-warning">Refined computational grid: each parent material cell was subdivided into eight children with the same physical bounds. The image is derived interpolation. This adds no acquired image resolution or anatomical evidence; it is a discretization study.</p>}
    {v2&&<p className="surgical-note">{localHex?'A local hex continuum models tissue loading and relaxation within the recorded patch.':continuum?'Opted-in voxel continuum: small-gradient tissue deformation and declared stress relaxation.':'V2 research mechanics: coupled brain relaxation with an approximate volume penalty.'} {vascular?'The declared vascular graph separates compression, occlusion, transection and wound sealing.':'Work and heat based drilling and clustered bleeding retain their declared assumptions.'} Patient physiology and global perfusion are unvalidated.</p>}
    <details><summary>Provenance, material behavior, and assumptions</summary>
      {source&&<DeclaredFields data={Object.fromEntries(Object.entries(source).filter(([key])=>key!=='adapter'))}/>}
      {adapter&&<details><summary>Source adapter and declared patient source</summary><DeclaredFields data={adapter}/></details>}
      <ul className="surgical-note">
        {mapped.has('bone')&&<li>Bone: rigid cells; {v2?'drilling accumulates work before removal and models heat generation and cooling.':'drilling and kerf cutting remove cells and produce modeled debris.'}</li>}
        {(mapped.has('soft_tissue')||mapped.has('tumor'))&&<li>Brain / soft tissue and tumor: {localHex?'A bounded hex mesh uses source tissue labels, assumed stiffness and viscoelastic relaxation. Retained, partially carved tissue contributes to the solve.':continuum?'source-owned voxel elements with declared material properties, stress relaxation, cut-face separation and explicit local support. Large deformation and patient injury remain unsupported.':v2?'coupled local tissue deformation with timed relaxation after release, distinct assumed stiffness, and an approximate volume penalty.':'lattice patch displacement and compatible-tool removal; no calibrated deformation law.'}</li>}
        {mapped.has('vessel')&&<li>Vessels: local adjacency cutting retains pieces. {vascular?'Source-bound artery, vein, sinus or uncertain edges use declared conductance, compliance and boundaries. An occluded vessel may cause modeled flow deficits without bleeding. Sealing a cut does not reconnect it.':v2?'Clustered wound outlets use assumed pressure, finite vascular reserves, and refill; the fluid budget is tracked.':physics?.capabilities?.damageTriggeredVesselWounds===true?'Declared damage-triggered wound outlets use an assumed local flow proxy.':'Damage-triggered vessel wound behavior is not declared as enabled.'} Global perfusion is unknown.</li>}
        {mapped.has('membrane')&&<li>Membranes: retained cut seams and graph separation; no fabricated physical aperture.</li>}
        {mapped.has('unknown')&&<li>Unknown material remains explicitly unmapped; no tissue behavior is inferred from its label.</li>}
      </ul>
      {view.scene.approximations.length>0&&<ul className="surgical-note">{view.scene.approximations.map((a,i)=><li key={i}>{a}</li>)}</ul>}
      {physics?<><p>Declared research physics: {physics.enabled===true?'enabled':physics.enabled===false?'disabled':'enablement not supplied'}.</p><DeclaredFields data={physics.profile??Object.fromEntries(Object.entries(physics).filter(([key])=>!['wounds','metrics','limits','capabilities'].includes(key)))}/>{physics.limits?.length?<ul className="surgical-note">{physics.limits.map((limit,i)=><li key={i}>{limit}</li>)}</ul>:null}{physics.capabilities&&<details><summary>Declared capabilities</summary><DeclaredFields data={physics.capabilities}/></details>}</>:<p className="surgical-note">No material physics profile was supplied. No patient physiology is inferred.</p>}
    </details>
    {(physics?.capabilities?.damageTriggeredVesselWounds===true||!!wounds?.length)&&<details><summary>{preview?'Preview':'Recorded'} modeled vessel wounds / fluid</summary><p className="surgical-note">Equivalent wound outlets describe the declared local model. These volumes are not estimates of patient blood loss; global perfusion remains unknown.</p><dl className="surgical-declared-fields">{Object.entries(metricLabels).map(([key,label])=><div key={key}><dt>{label}</dt><dd>{displayValue(metrics[key])}</dd></div>)}</dl>{wounds?.length?<details><summary>Wound outlet records · {wounds.length}</summary>{wounds.map((wound,i)=><DeclaredFields key={String(wound.id??i)} data={wound}/>)}</details>:<p>No modeled wound records supplied for this state.</p>}{view.vesselConnections&&Object.keys(view.vesselConnections).length>0&&<details><summary>Local severed connections · {Object.keys(view.vesselConnections).length}</summary><DeclaredFields data={view.vesselConnections}/></details>}{view.vesselWounds&&Object.keys(view.vesselWounds).length>0&&<details><summary>Declared wound interpretations</summary><DeclaredFields data={view.vesselWounds}/></details>}</details>}
  </section>;
}

function LocalTissueSetup({c,disabled}:{c:SurgicalController;disabled:boolean}){
  const [cellsPerElement,setCellsPerElement]=useState<1|2|4>(2);
  const [cutBoundaryRequested,setCutBoundaryRequested]=useState(false);
  const [frazierRequested,setFrazierRequested]=useState(false);
  const [passiveBluntRequested,setPassiveBluntRequested]=useState(false);
  const transportIssueId=useId();
  const view=c.view, brain=view?.physics?.brain;
  useEffect(()=>setPassiveBluntRequested(false),[view?.scene.sceneId,c.result?.branchId]);
  if((view?.steppingModelV1?.revision!==2&&view?.steppingModelV1?.revision!==3)||!brain) return null;
  const active=brain.model==='tissueMechanicsV3'?brain.declaration:undefined;
  if(!active && (brain.assignment || brain.model==='resectionlab.voxel-continuum.v1')) return null;
  const center=active?.centerRasMm ?? c.pose.position;
  const location=center.map(v=>amount(v,1)).join(', ')+' mm RAS';
  const busyTools=Object.values(view.slots).some(slot=>slot.inserted||slot.active)||Object.keys(view.holds??{}).length>0;
  const movingLattice=Number(view.metrics.brainActiveNodes)>0||Object.keys(view.deformationModel?.velocities??{}).length>0||
    Object.keys(view.deformation??{}).length>0;
  const transportIssue=cutBoundarySetupIssue(view);
  const canRequestGrip=cutBoundaryRequested && !transportIssue && supportsFrazierCutWallGrip(view);
  const canRequestPassive=supportsPassiveBluntContact(view);
  const action=localTissueConfigureAction(view,c.slot,center,cellsPerElement,cutBoundaryRequested,
    canRequestGrip && frazierRequested,canRequestPassive && passiveBluntRequested);
  return <details><summary>Local tissue mechanics</summary>
    {active?<p>Hex continuum active around {location}, with a {amount(active.halfWidthMm,1)} mm half-width and {active.cellsPerElement} source {active.cellsPerElement===1?'cell':'cells'} per element edge. Tissue properties are research estimates. {active.passiveContactRevision===1?'Passive dissector indentation is enabled on supported cortex.':''}</p>:
      <><p>Use the proposed tip coordinates to center a local hex continuum at {location}. The patch extends 6 mm along each source axis and uses estimated tissue properties.</p>
        <label>Source cells per hex edge<select value={cellsPerElement} disabled={disabled} onChange={e=>setCellsPerElement(Number(e.target.value) as 1|2|4)}>
          {[1,2,4].map(cells=><option key={cells} value={cells}>{cells}</option>)}
        </select></label>
        <label><input type="checkbox" checked={cutBoundaryRequested} disabled={disabled||!!transportIssue&&!cutBoundaryRequested}
          aria-describedby={transportIssue?transportIssueId:undefined}
          onChange={event=>{setCutBoundaryRequested(event.target.checked);setFrazierRequested(false);}}/> Transport cut boundaries with local tissue motion</label>
        {canRequestGrip&&<label><input type="checkbox" checked={frazierRequested} disabled={disabled}
          onChange={event=>setFrazierRequested(event.target.checked)}/> Limit Frazier tissue grip to supported cut walls</label>}
        {canRequestPassive&&<label><input type="checkbox" checked={passiveBluntRequested} disabled={disabled}
          onChange={event=>setPassiveBluntRequested(event.target.checked)}/> Model passive dissector indentation on registered cortex</label>}
        {transportIssue&&<p id={transportIssueId} className="surgical-note">{transportIssue}</p>}
        {movingLattice?<p>Start from a checkpoint with resting tissue to declare this model.</p>:
          busyTools?<p>Withdraw both instruments and release held tissue before setup.</p>:null}
        <button type="button" disabled={disabled||movingLattice||busyTools||!action}
          onClick={()=>{if(action)void c.runPracticeAction(action,c.result??undefined);}}>Use continuum at proposed tip</button></>}
  </details>;
}

function CusaPassiveContactSetup({c,disabled}:{c:SurgicalController;disabled:boolean}){
  const view=c.view;
  if(!view?.cusaPassiveContactModel) return null;
  const action=cusaPassiveConfigureAction(view,c.slot);
  return <details><summary>Inactive CUSA contact</summary>
    {view.cusaPassiveContactModel.revision===1?<p>Hardware contact and inactive effect-range proximity are reported separately.</p>:
      <><p>Separate inactive effect-range proximity from modeled tube contact on supported cortex.</p>
        {!action&&<p className="surgical-note">Withdraw both instruments and release held tissue before setup.</p>}
        <button type="button" disabled={disabled||!action}
          onClick={()=>{if(action)void c.runPracticeAction(action,c.result??undefined);}}>Enable inactive CUSA contact distinction</button></>}
  </details>;
}

/** Declares the integrated configuration item by item through ordinary recorded configure actions. Each action waits
 * for the previous receipt to be shown; the first refusal stops the sequence and is shown with the engine's reason. */
function IntegratedSetup({c,disabled,open}:{c:SurgicalController;disabled:boolean;open:boolean}){
  const view=c.view,r=c.result;
  const [running,setRunning]=useState(false),[refusal,setRefusal]=useState<{item:IntegratedItem;reason:string}|null>(null),[,setTick]=useState(0);
  const step=useRef<{awaiting:string|null;busy:boolean}>({awaiting:null,busy:false});
  const rows=r?(r.timeline??r.view.history).slice(0,r.position):[];
  const status=view?integratedStatus(view,rows):null;
  const issue=view?integratedSetupIssue(view):null;
  useEffect(()=>{
    const s=step.current;
    if(!running||!view||!r||s.busy||c.pending||(s.awaiting!==null&&view.stateId!==s.awaiting))return;
    s.awaiting=null;
    // The patch centre comes by rule (declared patch, landmark, dural opening), never from the tool pose; the desktop has no
    // landmark until the bridge publishes the engine's centre, so none is passed.
    const next=integratedNextAction(view,(r.timeline??r.view.history).slice(0,r.position),c.slot,null);
    if(!next){setRunning(false);return;}
    const stop=(reason:string)=>{setRefusal({item:next.item,reason});setRunning(false);};
    if('issue' in next){stop(next.issue);return;}
    const blocked=integratedSetupIssue(view);
    if(blocked){stop(blocked);return;}
    s.busy=true;
    void c.runPracticeAction(next.action).then(receipt=>{
      s.busy=false;
      const outcome=receipt?.outcome;
      if(receipt&&outcome?.status==='accepted')s.awaiting=receipt.view.stateId;
      else stop(outcome?.reason?`${outcome.status}: ${outcome.reason}`:'No engine receipt; see the error notice.');
      setTick(n=>n+1);
    });
  });
  if(!view||!status)return null;
  return <details open={open||running||!!refusal} aria-label="Integrated configuration" className="integrated-configuration"
    data-integrated-status={JSON.stringify(status)} data-integrated-running={running?'on':'off'}
    data-integrated-refusal={refusal?JSON.stringify(refusal):''}>
    <summary>Integrated configuration · {status.complete?'active':'not active'}</summary>
    <ul className="surgical-note">{status.items.map(row=><li key={row.item}>{integratedLabels[row.item]} · {row.state==='active'?(row.evidence==='receipt'?'declared (accepted configure receipt)':'active in state'):row.state==='different'?`state carries ${row.detail}`:row.state==='not-applicable'?`not applicable at this site (${row.detail})`:'not declared'}</li>)}
      <li>Injury ledger and vessel bleeding · scene properties · {status.sceneProperties.injuryLedger?'injury ledger present':'no injury ledger in this view'}, {status.sceneProperties.vesselBleeding?'bleeding present':'no bleeding record in this view'}</li></ul>
    {refusal&&<p role="alert" className="surgical-warning">Refused · {integratedLabels[refusal.item]} · {refusal.reason}. Later items were not declared.</p>}
    {!status.complete&&issue&&<p className="surgical-note">{issue}</p>}
    {!status.complete&&!status.patchCentre&&<p className="surgical-note">{integratedCentreUnknown}</p>}
    {!status.complete&&<button type="button" disabled={disabled||running||!!issue}
      onClick={()=>{setRefusal(null);step.current={awaiting:null,busy:false};setRunning(true);}}>{running?'Declaring…':'Declare integrated configuration'}</button>}
  </details>;
}

function MechanicsV2Details({view,preview}:{view:SurgicalView;preview:boolean}){
  const drill=view.drillingV2,brain=view.deformationModel,vessels=view.vesselsV2;
  const continuum=view.physics?.brain?.model==='resectionlab.voxel-continuum.v1'?view.physics.brain.summary:undefined;
  const localHex=view.physics?.brain?.model==='tissueMechanicsV3';
  const tick=localHex?view.physics?.brain?.lastTick:undefined;
  const vascular=view.physics?.vessel?.model==='resectionlab.vascular-graph.v1'?view.physics.vessel:undefined;
  const bipolar=view.physics?.bipolarThermal?.model==='resectionlab.bipolar-thermal.v1'?view.physics.bipolarThermal:undefined;
  const sum=(values:Record<string,number>|undefined)=>values?Object.values(values).reduce((a,b)=>a+b,0):undefined;
  const displacement=view.deformation?Math.max(0,...Object.values(view.deformation).map(v=>Math.hypot(...v))):undefined;
  const temperature=drill&&Object.keys(drill.temperatureC).length?Object.values(drill.temperatureC).reduce((max,value)=>Math.max(max,value),-Infinity):view.metrics.drillMaxTemperatureC;
  const rows:Array<[string,unknown]>=[
    ['Drill input energy · J',drill?.inputEnergyJ??view.metrics.drillInputEnergyJ],
    ['Pending cutting work · J',sum(drill?.workJ)??view.metrics.drillPendingWorkJ],
    ['Generated heat · J',drill?.heatGeneratedJ??view.metrics.drillHeatGeneratedJ],
    ['Maximum modeled drill temperature · °C',temperature],
    ...(bipolar?[
      ['Bipolar deposited heat · J',view.metrics.bipolarHeatInputJ],
      ['Bipolar stored / bath / removed heat · J',[view.metrics.bipolarHeatStoredJ,view.metrics.bipolarHeatBathExportJ,view.metrics.bipolarHeatRemovedJ]],
      ['Bipolar current / peak modeled temperature · °C',[view.metrics.bipolarMaxTemperatureC,view.metrics.bipolarPeakTemperatureC]],
      ['Bipolar heat budget residual · J',view.metrics.bipolarHeatResidualJ],
      ['Bipolar excess temperature exposure · mm³·K·s · no injury calibration',view.metrics.bipolarExcessTemperatureVolumeTimeMm3KSeconds],
    ] as Array<[string,unknown]>:[]),
    ['Brain elastic energy · N·mm',localHex?tick?.elasticEnergyNmm:brain?.elasticEnergyNmm],
    ['Active deformation cells',localHex?view.metrics.brainActiveNodes:brain?.activeNodes??brain?.active?.length],
    ['Maximum displacement · mm',localHex?view.metrics.brainMaxDisplacementMm:displacement],
    ['Maximum neighbor displacement / spacing',localHex?tick?.maxNeighborDisplacementRatio:brain?.maxNeighborDisplacementRatio],
    ...(localHex?[
      ['Retained hex elements',tick?.retainedElements],
      ['Retained patch volume · mm³',tick?.retainedVolumeMm3],
      ['Supported nodes',tick?.supportedNodes],
      ['Solver relative residual',tick?.relativeResidual],
    ] as Array<[string,unknown]>:[]),
    ...(continuum?[
      ['Continuum active elements / DOFs',`${amount(continuum.activeElements,0)} / ${amount(continuum.activeDofs,0)}`],
      ['Modeled viscous dissipation · N·mm',continuum.dissipatedEnergyNmm],
      ['Stored energy exported with removed tissue · N·mm',continuum.removedStoredEnergyNmm],
      ['Modeled mechanical exposure by original label · no injury calibration',continuum.exposureBySourceLabel],
    ] as Array<[string,unknown]>:[]),
    ...(vascular?[
      ['Declared vascular graph coverage',vascular.coverage],
      ['Pressure-supporting vascular storage · mm³',vascular.summary?.storageMm3],
      ['Boundary inflow / outflow · mm³',[vascular.summary?.boundaryInMm3,vascular.summary?.boundaryOutMm3]],
      ['Cut / occluded / compressed graph edges',[vascular.summary?.cutEdgeCount,vascular.summary?.occludedEdgeCount,vascular.summary?.compressedEdgeCount]],
      ['Generated wound fluid · mm³',vascular.summary?.generatedMm3],
      ['Vascular budget residual · mm³',vascular.summary?.conservationResidualMm3],
      ['Declared supply / drainage flow deficits · no injury calibration',vascular.summary?.regions],
    ] as Array<[string,unknown]>:[
    ['Vascular pressure · Pa',vessels?.pressurePa],
    ['Vascular reserve remaining · mm³',vessels?.remainingMm3],
    ['Vascular refill · mm³',vessels?.refilledMm3],
    ['Generated wound fluid · mm³',vessels?.generatedMm3],
    ['Vascular budget residual · mm³',vessels?vessels.initialMm3+vessels.refilledMm3-vessels.remainingMm3-vessels.generatedMm3:undefined],
    ] as Array<[string,unknown]>),
  ];
  return <details><summary>{preview?'Preview':'Recorded'} V2 mechanics and fluid budget</summary><dl className="surgical-declared-fields">{rows.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{typeof value==='number'&&Number.isFinite(value)?+value.toFixed(5):displayValue(value)}</dd></div>)}</dl>{bipolar&&<details><summary>Declared bipolar heat model and assumptions</summary><DeclaredFields data={bipolar}/><p>Delivered heat and temperature are modeled quantities. The coagulation proxy and vessel patency remain separate; temperature does not predict injury or successful hemostasis.</p></details>}{vascular&&<details><summary>Declared vascular graph and assumptions</summary><DeclaredFields data={vascular}/></details>}<p className="surgical-note">{vascular?'The graph budget compares initial pressure-supporting storage plus boundary inflow against remaining storage, boundary outflow and generated wound fluid. Zero unstressed volume and all flow coefficients are declared assumptions.':'The vascular budget compares initial reserve plus refill against remaining reserve and generated fluid.'} These modeled quantities do not estimate patient blood loss or predict tissue injury.</p></details>;
}

function SteppingSelect({value,onChange,removalField,onRemovalField,fluidLaw,onFluidLaw,disabled,resume=false,configuration,onConfiguration}:{value:SteppingChoice;onChange:(value:SteppingChoice)=>void;removalField:boolean;onRemovalField:(value:boolean)=>void;fluidLaw:PracticeFluidLaw;onFluidLaw:(value:PracticeFluidLaw)=>void;disabled:boolean;resume?:boolean;configuration:PracticeConfiguration;onConfiguration:(value:PracticeConfiguration)=>void}){
  const choice=<label>Practice configuration<select aria-label="Practice configuration" value={configuration} disabled={disabled} onChange={e=>onConfiguration(e.target.value as PracticeConfiguration)}>
    {practiceConfigurations.map(row=><option key={row.value} value={row.value}>{row.label}</option>)}</select></label>;
  if(configuration==='integrated')return <>{choice}<p className="surgical-note">Starts under stepping revision {integratedStepping.steppingRevision} at {integratedStepping.worldClockHz} Hz. After both instruments are withdrawn, Integrated configuration declares removal field revision 2 with the open CUSA tube, Hex8 tissue mechanics revision 4, inactive CUSA contact, embedded vessels, the arachnoid membrane and fluid law revision 4, one recorded action each.</p></>;
  return <>{choice}<label>Stepping law<select aria-label="Practice stepping law" value={value} disabled={disabled} onChange={e=>onChange(e.target.value as SteppingChoice)}>
    {steppingChoices.map(row=><option key={row.value} value={row.value}>{resume&&row.value==='legacy'?'Saved checkpoint stepping law':row.label}</option>)}</select></label>
    <label title={value==='legacy'?'Revision 2 only: a legacy episode never switches model.':undefined}><input type="checkbox" aria-label="Practice removal field"
      checked={removalField&&value!=='legacy'} disabled={disabled||value==='legacy'} onChange={e=>onRemovalField(e.target.checked)}/>{removalFieldOption}</label>
    <label title={value==='legacy'?'Choosing a fluid law requires stepping revision 2.':undefined}><input type="checkbox" aria-label={`Practice fluid law ${fluidLaw||2}`}
      checked={!!fluidLaw&&value!=='legacy'} disabled={disabled||value==='legacy'} onChange={e=>onFluidLaw(e.target.checked?2:false)}/>
      {fluidLaw===3?'Hydrostatic fluid law (revision 3)':fluidLawOption}</label>
    {fluidLaw&&value!=='legacy'&&<label>Fluid transport<select aria-label="Practice fluid transport" value={fluidLaw} disabled={disabled}
      onChange={e=>onFluidLaw(e.target.value==='3'?3:2)}><option value={2}>Revision 2 · hydrostatic equilibrium</option>
      <option value={3}>Revision 3 · local fluid transport</option></select></label>}</>;
}

export function SurgicalPanel({c,preparedEntry=false,sandbox=false,handsMode=false,studyRecording=false,onFixture,onImport,available,anatomyControls,onFrameField,fieldDisplayControls,microscopeControls,learningReport,executionReport,cusaLearning,onRunFrozenCusa,onRunFrozenSector,frozenCusaPending=false,inspectionNotice,planningCursor,onPlanningCursor,onLeaveSandbox,onRestartSandboxEngine,start=null,world=null}:{start?:SandboxStartInfo|null;world?:SandboxWorldControl|null;onLeaveSandbox?:()=>void;onRestartSandboxEngine?:()=>void;preparedEntry?:boolean;sandbox?:boolean;handsMode?:boolean;studyRecording?:boolean;planningCursor?:Point3|null;onPlanningCursor?:(p:Point3)=>void;inspectionNotice?:string|null;onRunFrozenCusa?:(branchId:string)=>Promise<void>;onRunFrozenSector?:(method:string)=>Promise<void>;frozenCusaPending?:boolean;cusaLearning?:unknown;executionReport?:unknown;learningReport?:unknown;anatomyControls?:ReactNode;onFrameField?:()=>void;fieldDisplayControls?:ReactNode;microscopeControls?:ReactNode;c:SurgicalController;onFixture:()=>void;onImport?:(options:SurgicalImportOptions)=>Promise<void>|void;available:boolean}){
  const [importOptions,setImportOptions]=useState<SurgicalImportOptions>({frame:'RAS+',units:'mm',material:'unknown',resolution:1,topology:'solid',thicknessMm:1});
  const [importing,setImporting]=useState(false),[importError,setImportError]=useState<string|null>(null);
  const [search,setSearch]=useState(''),[duration,setDuration]=useState(1),[operation,setOperation]=useState('apply'),[playing,setPlaying]=useState(false),[playbackSpeed,setPlaybackSpeed]=useState(1);
  const [workflowStage,setWorkflowStage]=useState<SurgicalWorkflowStage>('case');
  const [stepping,setStepping]=useState<SteppingChoice>('legacy'),[removalField,setRemovalField]=useState(false),[fluidLaw,setFluidLaw]=useState<PracticeFluidLaw>(false);
  const [configuration,setConfiguration]=useState<PracticeConfiguration>('current');
  const [mapping,setMapping]=useState<SurgicalRegion[]|null>(null),[seekTarget,setSeekTarget]=useState<number|null>(null);
  const playbackClock=useRef(new SurgicalPlaybackClock());
  useEffect(()=>{c.setPlaybackDisplay({playing,speed:playbackSpeed});},[playing,playbackSpeed]);
  useEffect(()=>()=>c.stopPlayback(),[]);
  // While this panel is a Sandbox, the window follows its display choice; every other workspace keeps the labelled display.
  const fieldDisplay=useFieldDisplay(),assisted=!sandbox||fieldDisplay==='assisted';
  const v=c.view,selected=v?.slots[c.slot],tool=v?.catalog.find(t=>t.id===selected?.instrument),r=c.result;
  const practice=!studyRecording&&!!r?.practiceEpisode&&r.practiceEpisode.episodeId===r.branchId;
  const startIssue=practiceStartIssue(r,studyRecording,!!c.preview);
  const workflowSceneId=r?.cranialPlanningAvailability?.sourceSceneId??v?.scene.sceneId;
  const displayed=c.preview??v;
  const handReadings=displayed?observedSlots(displayed):{};
  const routes=surgicalReplayRoutes(r),prefix=reconstructedPrefix(r),observed=r?.playback,imported=routes.imported,unverifiedImport=imported&&!prefix,readOnly=studyRecording||!!observed||imported||r?.readOnly===true,position=surgicalPlaybackPosition(observed,r?.position??0);
  const freshOrigin=!!prefix&&!!r?.prefixOrigin,preparedOnly=prefix?.preparedCache?.mode==='only'&&!freshOrigin;
  const v2=displayed?.physics?.profile?.schema==='resectionlab.tissue-physics.v2';
  const cusaModel=cusaContactModel(v),cusaSelected=!!cusaModel&&tool?.id==='cusa';
  const aspiratorSpecs=aspirationParameterSpecs(v,tool?.id);
  const specs:typeof parameterSpecs={...parameterSpecs,...(cusaSelected?{radiusMm:cusaParameterSpecs.radiusMm}:{}),...aspiratorSpecs};
  const latestOutcome=c.preview?c.previewOutcome:observed?(observed.frameIndex===observed.frameCount-1?r?.outcome??r?.timeline?.[observed.actionIndex]:null):r?.outcome??(prefix?r?.timeline?.[(r?.position??0)-1]:v?.history.at(-1));
  const outcomeError=!!latestOutcome?.reason&&(c.error===latestOutcome.reason||c.error===`${latestOutcome.status}: ${latestOutcome.reason}`);
  const importantOutcome=!!latestOutcome&&(['partial','rejected'].includes(latestOutcome.status)||latestOutcome.reason?.startsWith('TISSUE_ASPIRATION_IN_PROGRESS'));
  // An active dwell on an already divided seam can touch tissue without creating a new cut.
  const materialFeedback=latestOutcome?.events?.some(event=>event.kind==='no_material_effect')?
    'No additional tissue change was recorded.':null;
  const observation=latestOperatorReading(displayed);
  const q=new Euler().setFromQuaternion(new Quaternion(...c.pose.quaternion));
  const steps=r?.branches.find(b=>b.id===r.branchId)?.steps??0;
  const editableAssessment=!readOnly&&!studyRecording&&(practice?position===steps:workflowStage==='rehearse');
  // Registered openings share one case workflow despite distinct native scenes.
  // Reset navigation for a new source, after which Inspect owns its destination.
  useEffect(()=>{setWorkflowStage(studyRecording||practice?'rehearse':'case');setPlaying(false);},[workflowSceneId,studyRecording,practice]);
  useEffect(()=>{setMapping(null);setImportError(null);setOperation('apply');setDuration(1);},[v?.scene.sceneId]);
  useEffect(()=>setPlaying(false),[c.playbackVersion]);
  useEffect(()=>{if(!c.pending)setSeekTarget(null);},[c.pending,r?.position,r?.branchId]);
  const playback=r?nextSurgicalPlaybackFrame(r,steps,playbackSpeed):null;
  useEffect(()=>{if(!playing){playbackClock.current.reset();c.stopPlayback();return;}if(c.pending)return;if(!playback){
      setPlaying(false);
      // Frame seeks leave the editable cursor at its previous boundary.
      if(observed&&observed.frameIndex===observed.frameCount-1&&position===steps&&r?.position!==steps)
        void c.run(routes.boundary,{branchId:r?.branchId,position:steps});
      return;
    }
    if(!c.startPlayback()){setPlaying(false);return;}
    // Cold frame admission can take longer than an action. Start the wall clock
    // when its first observed frame is visible so loading cannot fast-forward it.
    const delay=observed?playbackClock.current.delay(observed.observedTimeSeconds,playback.milliseconds,playbackSpeed,performance.now()):0;
    const timer=setTimeout(()=>{void c.runPlayback({branchId:playback.branchId,position:playback.position,frameIndex:playback.frameIndex}).then(ok=>{if(!ok)setPlaying(false);});},delay);return()=>clearTimeout(timer);},[playing,c.pending,r,steps,playbackSpeed]);
  const keys=[...(v?.operativeExposureV1?[]:['radiusMm']),...Object.keys(aspiratorSpecs),...(v2&&tool?.id==='cranial_drill'?['rpm','forceN','duty']:v2&&(tool?.materials.includes('vessel')||(practice&&tool?.effect==='retract'))?['forceN']:[]),...(tool?.effect==='probe'?['amplitudeMa','frequencyHz','pulseWidthUs']:[]),...(['incise','kerf','sheet_cut','transect','irrigate'].includes(tool?.effect??'')||(practice&&['suction','coagulate','retract'].includes(tool?.effect??''))?['depthMm']:[]),...(['suction','irrigate'].includes(tool?.effect??'')?['flowMm3PerSecond']:[]),...(tool?.effect==='coagulate'?['power']:[]),...(['forceps','scissors'].includes(tool?.geometry??'')?['jawOpeningMm']:[])];
  const params=Object.fromEntries(keys.map(k=>[k,cusaSelected&&k==='radiusMm'?1.5:c.parameters[k]??(k==='radiusMm'?tool?.radiusMm:undefined)??specs[k].default]));
  const compatible=tool?.materials.length===0||v?.scene.regions.some(row=>tool?.materials.includes(row.material));
  const changeMap=(fn:(rows:SurgicalRegion[])=>void)=>{const rows=structuredClone(mapping??v?.scene.regions??[]);fn(rows);setMapping(rows);};
  const stopRun=(command:string,extra:Record<string,unknown>={})=>{setPlaying(false);void c.run(command,extra);};
  const pauseAdvanced=()=>{setPlaying(false);c.pausePlayback();setWorkflowStage('rehearse');};
  const playRecordedBranch=(branchId:string)=>{setPlaying(false);c.pausePlayback();void c.run('selectBranch',{branchId,position:0}).then(ok=>{if(ok){setWorkflowStage('rehearse');setPlaying(true);}});};
  const poseSettings=v&&<details><summary>Pose, stroke and tool settings</summary>
    <fieldset disabled={c.pending||playing||readOnly||!!v.planarBladeManeuver||!!c.approachPreview} className="surgical-controls">
    <p className="surgical-note">{tool?.name} · {tool?.materials.length?`Compatible: ${tool.materials.join(', ')}`:'Modeled fluid and debris'}</p>
    <label>Viewport<select aria-label="Instrument interaction" value={c.mode} onChange={e=>c.setMode(e.target.value as typeof c.mode)}><option value="navigate">Navigate anatomy</option><option value="draw">Draw stroke on anatomy</option><option value="translate">Translate tool</option><option value="rotate">Rotate tool</option></select></label>
    <div className="surgical-vector">{c.pose.position.map((n,i)=><label key={i}>{['R','A','S'][i]} mm<Numeric label={`Tool position ${['R','A','S'][i]}`} step={.5} value={n} onChange={value=>{const p=[...c.pose.position] as [number,number,number];p[i]=value;c.setPose({...c.pose,position:p});}}/></label>)}</div>
    <div className="surgical-vector">{[q.x,q.y,q.z].map((n,i)=><label key={i}>{['Pitch','Yaw','Roll'][i]} °<Numeric label={`Tool ${['pitch','yaw','roll'][i]}`} value={n*180/Math.PI} onChange={value=>{const a=[q.x,q.y,q.z];a[i]=value*Math.PI/180;const b=new Quaternion().setFromEuler(new Euler(a[0],a[1],a[2]));c.setPose({...c.pose,quaternion:b.toArray()});}}/></label>)}</div>
    {keys.map(k=><label key={k}>{specs[k].label}<Numeric label={specs[k].label} min={specs[k].min} max={specs[k].max} value={params[k]} onChange={n=>c.setParameters({...params,[k]:n})}/></label>)}
    {['scissors','forceps'].includes(tool?.geometry??'')&&<div className="surgical-actions"><button onClick={()=>c.setParameters({...params,jawOpeningMm:0})}>Close jaws</button><button onClick={()=>c.setParameters({...params,jawOpeningMm:2})}>Open jaws</button><small>Cutting and grasping require a jaw opening of 0.5 mm or less.</small></div>}
    <label>Duration · s<Numeric label="Action duration" min={.01} max={30} value={duration} onChange={n=>{setDuration(n);c.clearPreview();}}/></label>
    <p>{c.path.length} stroke points{c.path.length?' · editing pose replaces this stroke':''} · {amount(observedSeconds(v))} simulated s</p>
    </fieldset>
    {practice&&<LocalTissueSetup c={c} disabled={c.pending||playing||readOnly||!!c.preview||position<steps||!!v.planarBladeManeuver}/>}
    {practice&&<CusaPassiveContactSetup c={c} disabled={c.pending||playing||readOnly||!!c.preview||position<steps||!!v.planarBladeManeuver}/>}
    </details>;
  const ReplayContainer=preparedEntry?'details':'section';
  const modelDetails=v&&<>
    <p>Action {position} / {steps}{practice?'':' · '+r?.branchId}</p>
    {practice&&<p aria-label="Stepping law" className="surgical-note">{v.steppingModelV1?.label??legacySteppingLabel}</p>}
    {practice&&v.removalModelV1&&<p aria-label="Removal model" className="surgical-note">{v.removalModelV1.label}</p>}
    {practice&&v.fluidLawModelV1&&<p aria-label="Fluid law" className="surgical-note">{v.fluidLawModelV1.label}</p>}
    {v.physics?.brain?.declaration?.cutBoundaryRevision===1&&<p aria-label="Cut boundary transport" className="surgical-note">Cut boundary transport · revision 1</p>}
    {practice&&r?.savedStateResume&&<p aria-label="Saved state resume" className="surgical-warning">{r.savedStateResume.label} · parent action {r.savedStateResume.position}. Save and reopen to replay-verify; seeking is unavailable.</p>}
  </>;
  if(sandbox){
    // The Sandbox: the same hook, episode, steering and viewer; a short panel (docs/desktop-workflow.md, "Sandbox").
    const view=v;
    return <section className="surgical-panel sandbox-panel" aria-label={handsMode?'Hands session':'Surgical instrument toolbox'} data-state-id={displayed?.stateId} data-recorded-position={r?.position}
      data-practice-active={practice} data-sandbox="" data-field-display={fieldDisplay}
      onClick={event=>{
        // Picking a camera preset scrolls its controls into view. Return to the hands and tray when the choice is made.
        if(!(event.target as Element).closest('.surgeon-view-modes button, .sandbox-hand-pick'))return;
        const panel=event.currentTarget.closest('.case-panel');
        if(panel)panel.scrollTop=0;
      }}>
      <SandboxField/>
      {!view||!practice?<>
        <header className="rehearsal-heading"><h2>{handsMode?'Hands':'Sandbox'}</h2><span className="surgical-note">Research model · uncalibrated</span></header>
        {c.sandbox.fault?<SandboxFault c={c} onLeave={onLeaveSandbox} onRestartEngine={onRestartSandboxEngine}/>:<p role="status">Opening the prepared field…</p>}
      </>:<>
        {r?.preparedViewOnlyReason?<>
          <header className="rehearsal-heading"><h2>{handsMode?'Hands':'Sandbox'}</h2><span className="surgical-note">Research model · uncalibrated</span></header>
          <p role="status" className="surgical-warning" aria-label="View-only opening"><strong>View only.</strong> {cusaAccessMessage(r.preparedViewOnlyReason)} Choose another corridor in Plan to use instruments.</p>
        </>:<SandboxControls c={c} handsOnly={handsMode} params={params} world={!assisted&&world?.start?{...world,start:unassistedStart(world.start)}:world} onLeave={onLeaveSandbox} onRestartEngine={onRestartSandboxEngine} blocked={position<steps||c.pending||readOnly||!!c.preview||!!view.planarBladeManeuver}/>}
        {!handsMode&&<>
        {/* The body list of an intact head counts and locates the planned opening. */}
        {displayed?.operativeExposureV1&&((!assisted&&start?.kind==='intact')||start?.declared?<section className="exposure-controls" aria-label="Operative exposure">
            <header><h3>Operative exposure</h3><span>{unassistedStart(start).label}</span></header><p className="surgical-note">{unassistedStart(start).planLine}</p></section>
          :<ExposureControls exposure={displayed.operativeExposureV1} preparedEntry start={start}/>)}
        <details className="sandbox-tool-settings"><summary>Tool settings</summary>
          <fieldset disabled={c.pending||readOnly} className="surgical-controls">
            <p className="surgical-note">{tool?.name}{assisted&&tool?.materials.length?` · compatible: ${tool.materials.join(', ')}`:''}</p>
            {keys.map(k=><label key={k}>{specs[k].label}<Numeric label={specs[k].label} min={specs[k].min} max={specs[k].max} value={params[k]} onChange={n=>c.setParameters({...params,[k]:n})}/></label>)}
          </fieldset></details>
        {microscopeControls}
        <details className="rehearsal-anatomy"><summary>Field and anatomy display</summary><FieldDisplayChoice/>
          {assisted&&onFrameField&&<button onClick={onFrameField}>Frame operative field</button>}{fieldDisplayControls}{assisted&&anatomyControls}</details>
        <details><summary>Source and model details</summary>
          <SimulationProfileDetails profile={c.view?.nativeWorldV1?.simulationProfile}/>
          <p className="surgical-note">The prepared exposure is assumed from the reconstruction, not recorded surgery. Volumes use the engine source grid. Missing anatomy, vessels, tracts and function stay UNKNOWN, never zero risk. Uncalibrated research model; not a medical device.</p>
          {assisted?<RecordedDetails summary="Source provenance and research assumptions">{()=><SceneResearchDetails view={displayed??view} preview={false}/>}</RecordedDetails>
            :<p className="surgical-note">The list of modelled tissues is shown in the assisted display.</p>}
        </details>
        </>}
      </>}
    </section>;
  }
  return <section className="surgical-panel" aria-label="Surgical instrument toolbox" data-state-id={displayed?.stateId} data-recorded-position={r?.position} data-practice-active={practice}>
    <header className="rehearsal-heading"><h2>{practice?'Operative practice':studyRecording?'Engine playback':'Case planning and rehearsal'}</h2><span className="surgical-note">Research model · uncalibrated</span></header>
    {v&&<section className="rehearsal-state" aria-label="Current rehearsal state" role="status"
      data-field-targets={practice?JSON.stringify(practiceFieldTargets(v)):undefined} data-engine-solver={practice?JSON.stringify(practiceSolverReading(v)):undefined}>
      <strong>{c.preview?'Preview · uncommitted':observed?'Read-only replay':preparedEntry?'Prepared field':practice?(readOnly?'Practice replay · read only':'Practice episode · editable'):r?.selectedPlanDecision?'Planned route · intact state · editable':readOnly?'Read-only recorded state':'Committed state · editable'}</strong>
      {!preparedEntry&&modelDetails}
      {preparedEntry&&practice&&r?.savedStateResume&&<p className="surgical-warning">Saved state · replay not verified</p>}
      {!practice&&<div className="practice-entry"><button className="primary-button" disabled={c.pending||playing||!!startIssue}
        onClick={()=>{if(!r||startIssue)return;stopRun('practice',{branchId:r.branchId,position:r.position,checkpointSeal:r.practiceAdmission!.checkpointSeal,...practiceStartRequest(configuration,stepping,removalField,fluidLaw)});}}>Practice from this verified state</button>
        {!startIssue&&<SteppingSelect value={stepping} onChange={setStepping} removalField={removalField} onRemovalField={setRemovalField} fluidLaw={fluidLaw} onFluidLaw={setFluidLaw} disabled={c.pending||playing} configuration={configuration} onConfiguration={setConfiguration}/>}
        {startIssue&&<p>{startIssue}</p>}</div>}
      {practice&&!preparedEntry&&<IntegratedSetup c={c} open={configuration==='integrated'} disabled={c.pending||playing||readOnly||!!c.preview||position<steps||!!v.planarBladeManeuver}/>}
      {r?.selectedPlanDecision&&<SelectedPlanResult decision={r.selectedPlanDecision}/>}
      {inspectionNotice&&<p className="surgical-warning">{inspectionNotice}</p>}
      {!practice&&!studyRecording&&r?.planningAdmission&&<p aria-label="Planning source admission" className={r.planningAdmission.available?'surgical-note':'surgical-warning'}>{`${r.planningAdmission.scope==='legacy-engineering'?'Legacy engineering planning':'Source-bound procedure planning'} · ${[r.planningAdmission.sourceClass,r.planningAdmission.sourceRole].filter(Boolean).join(' · ')}.`}{!r.planningAdmission.available&&` Planning unavailable: ${r.planningAdmission.blockers.map(b=>b.message).join('; ')}`} Historical replay and manual research rehearsal do not establish patient task admission.</p>}
      {c.preview&&<><p>{c.approachPreview?'Install checked branch below commits this plan. Cancel returns to the planning checkpoint.':'Apply commits; Cancel returns to committed anatomy.'}</p><button onClick={c.cancel}>Cancel preview</button></>}
      {c.canCancelComputation&&<button disabled={c.cancelling} onClick={()=>void c.cancelComputation()}>{c.cancelling?'Cancelling…':'Cancel computation'}</button>}
      {practice&&!observed&&position<steps&&<button disabled={c.pending} onClick={()=>stopRun(routes.boundary,{branchId:r?.branchId,position:steps})}>Return to practice endpoint</button>}
      {observed&&<button disabled={c.pending} onClick={()=>stopRun(routes.boundary,{branchId:r?.branchId,position})}>Return to recorded boundary</button>}
      {imported&&!observed&&<button disabled={c.pending} onClick={()=>stopRun('inspect',{branchId:r?.branchId})}>Verify saved replay</button>}
    </section>}
    {v?.operativeExposureV1&&!unverifiedImport&&<ResectionAssessmentPanel key={`${v.scene.sceneId}:${r?.branchId}:${v.resectionAssessmentV1?.actionNumber??0}`}
      view={v} busy={c.pending||playing||!!c.preview||!!c.approachPreview} aim={c.pose.position}
      onInspect={()=>stopRun('step',{action:{slot:c.slot,operation:'inspect',duration:2,fieldOpticsRevision:2,bedSiteRasMm:c.pose.position}})}
      onCheckContact={editableAssessment && selected?.instrument==='bipolar_forceps' && !Object.values(v.slots).some(h=>h.active)
        ?()=>stopRun('step',{action:{slot:c.slot,operation:'apply',duration:.1,parameters:{power:0}}}):undefined}
      closedBipolar={v.operatorObservationV1?.stateId===v.stateId &&
        (v.operatorObservationV1.slots[c.slot]?.parameters.jawOpeningMm??Infinity)<=.5}
      dressing={editableAssessment && selected?.instrument==='dressing_forceps'
        ?{exterior:!selected.inserted && !Object.values(v.slots).some(h=>h.active),
          align:site=>stopRun('step',{action:{slot:c.slot,operation:'place',duration:1,
            parameters:{jawOpeningMm:0},pose:site.approachPose}}),
          place:site=>stopRun('step',{action:{slot:c.slot,operation:'apply',fieldDressingRevision:1,
          fieldObservationIndex:site.observationIndex,duration:1,
          pose:{position:site.faceRasMm,quaternion:selected.quaternion}}})}:undefined}
      onRecord={editableAssessment
        ?assessment=>stopRun('step',{action:{slot:c.slot,operation:'assessResection',duration:0,assessment}}):undefined}/>}
    {c.pending&&<p role="status">{preparedEntry&&!v?'Opening the rehearsal field…':c.pendingCommand==='inspect'?'Verifying saved source-bound rehearsal… First opening can take several minutes.':playing||observed||['seek','seekFrame','seekPrefix','seekPrefixFrame','selectBranch','selectScene'].includes(c.pendingCommand??'')?'Preparing an exact recorded state… Cold verification can take several minutes; the previous accepted display remains visible.':c.simulationPending?'Computing instrument action…':'Preparing accepted display… Previous anatomy and quantities remain visible.'}</p>}{c.error&&!outcomeError&&(!preparedEntry||v)&&<p role="alert" className="surgical-error">{c.error}</p>}
    {!preparedEntry&&!v&&!c.pending&&/CACHE_MISS|cancelled/i.test(c.error??'')&&<section className="practice-entry" aria-label="Resume saved state">
      <p>This saved state has no verified replay on this machine. It can start a practice episode from its embedded engine state without replaying its actions. The episode is labelled as not replay-verified until it is saved and reopened.</p>
      <SteppingSelect value={stepping} onChange={setStepping} removalField={removalField} onRemovalField={setRemovalField} fluidLaw={fluidLaw} onFluidLaw={setFluidLaw} disabled={c.pending} resume configuration={configuration} onConfiguration={setConfiguration}/>
      <button className="primary-button" onClick={()=>void c.run('resumeSavedState',practiceStartRequest(configuration,stepping,removalField,fluidLaw))}>Resume saved state for practice</button></section>}
    {preparedEntry&&!v&&!c.pending&&c.error&&<section className="practice-entry"><p role="status">The prepared field could not be opened.</p>
      <button onClick={()=>void c.run('resumeSavedState')}>Try again</button></section>}
    {!v?(!preparedEntry&&<button className="primary-button" disabled={!available||c.pending||importing} onClick={()=>void c.create()}>Prepare instrument scene</button>):<>

    {latestOutcome&&importantOutcome&&<ActionResult outcome={latestOutcome} teaching={practice||!!v.operativeExposureV1} title={c.preview?'Preview result':observed?'Recorded action endpoint result':'Last action result'} onWithdraw={!readOnly&&!practice?()=>{setOperation('withdraw');c.clearPreview();}:undefined}/>}
    {!practice&&!studyRecording&&!v.planarBladeManeuver&&<SurgicalWorkflow key={workflowSceneId} c={c} artifact={cusaLearning} playRecorded={playRecordedBranch} stage={workflowStage} onStage={setWorkflowStage} cursor={planningCursor} onCursor={onPlanningCursor} pause={()=>{setPlaying(false);c.pauseFullCase();c.pausePlayback();}}/>}
    <div hidden={!practice&&!studyRecording&&!v.planarBladeManeuver&&workflowStage!=='rehearse'} className="workflow-rehearsal" aria-label="Rehearse and edit branch">
    <div className="surgical-slots">{Object.keys(v.slots).map(s=>{
      const t=handReadings[s];
      return <button key={s} disabled={c.pending||playing||readOnly} aria-pressed={c.slot===s} onClick={()=>c.selectSlot(s)}><strong>{s} hand</strong>
        {t?<><span>{t.instrument==='cusa'?'CUSA':v.catalog.find(x=>x.id===t.instrument)?.name}</span><small>{t.inserted?'Inserted':'Withdrawn'}{(observed?.effectiveActivation?.[s]??t.active)?' · active':t.inserted?' · inactive':''}{observed?' · observed':''}</small></>:<span>Tool state UNKNOWN</span>}
        {!practice&&!v.operativeExposureV1&&v.holds?.[s]&&<small>{v.holds[s].cells.length?`Holding ${v.holds[s].cells.length} source cell${v.holds[s].cells.length===1?'':'s'}`:'Hold empty · no retained tissue'}</small>}
      </button>;
    })}</div>
    {displayed?.operativeExposureV1&&<ExposureControls exposure={displayed.operativeExposureV1} preparedEntry={preparedEntry} start={start}
      draft={c.pending||readOnly||playing||c.preview?undefined:point=>c.setPose({...c.pose,position:[...point]})}/>}
    {r?.preparedViewOnlyReason&&<p role="status" className="surgical-warning" aria-label="View-only opening">
      <strong>View only.</strong> {cusaAccessMessage(r.preparedViewOnlyReason)} Choose another corridor in Plan to use instruments.
    </p>}
    {practice&&!r?.preparedViewOnlyReason&&<PracticeControls key={r!.branchId} c={c} preparedEntry={preparedEntry} modelDetails={preparedEntry?modelDetails:undefined}
      blocked={position<steps||c.pending||playing||readOnly||!!c.preview||!!v.planarBladeManeuver} params={params} duration={duration} settings={poseSettings}/>}
    {practice&&v.planarBladeManeuver&&<PlanarBladeManeuverPanel c={c} disabled={playing||readOnly} pause={()=>{setPlaying(false);c.pauseFullCase();}}/>}
    {!practice&&!studyRecording&&<><details><summary>Exchange instrument</summary><input aria-label="Search instruments" placeholder="Search instruments…" value={search} onChange={e=>setSearch(e.target.value)}/>
    <div className="surgical-toolbox">{v.catalog.filter(t=>(t.name+' '+t.category).toLowerCase().includes(search.toLowerCase())).map(t=><button key={t.id} aria-pressed={selected?.instrument===t.id} disabled={c.pending||playing||readOnly||!!v.planarBladeManeuver||selected?.instrument===t.id} onClick={()=>{if(selected?.instrument!==t.id)stopRun('step',{action:{slot:c.slot,operation:'exchange',instrument:t.id,duration:1}})}}><small>{t.category}</small>{t.name}</button>)}</div>
    <p className="surgical-note">Choosing a different instrument commits an exchange. The selected instrument does not advance time.</p></details>

    {v.planarBladeManeuver&&<PlanarBladeManeuverPanel c={c} disabled={playing||readOnly} pause={()=>{setPlaying(false);c.pauseFullCase();}}/>}
    <section className="manual-actions" aria-label="Manual instrument actions"><h3>Manual action</h3>{c.approachPreview&&<p className="surgical-note">Install or cancel the checked plan preview before a manual instrument action.</p>}
    {v.planarBladeManeuver&&<p className="surgical-note">Use the declared fixed blade maneuver above. Other instrument actions are unavailable in this scene.</p>}
    {!compatible&&<p className="surgical-warning">No compatible material is mapped in this scene. Placement and inspection remain available; tissue effects require compatible material.</p>}
    <fieldset disabled={c.pending||playing||readOnly||!!v.planarBladeManeuver||!!c.approachPreview} className="surgical-controls">
    <label>Action<select aria-label="Instrument action" value={operation} onChange={e=>{setOperation(e.target.value);c.clearPreview();}}>{['apply','place','move','hold','grasp','extract','activate','deactivate','release','withdraw','inspect'].map(op=><option key={op}>{op}</option>)}</select></label>
    </fieldset>
    <div className="surgical-actions"><button disabled={c.pending||playing||readOnly||!!v.planarBladeManeuver||!!c.approachPreview} onClick={()=>stopRun('preview',{action:c.action(operation,params,duration)})}>Preview</button><button className="primary-button" disabled={c.pending||playing||readOnly||!!v.planarBladeManeuver||!!c.approachPreview} onClick={()=>stopRun('step',{action:c.action(operation,params,duration)})}>Apply</button>{!c.preview&&!c.pending&&<button onClick={c.cancel}>Cancel</button>}</div>
    {poseSettings}
    <fieldset disabled={c.pending||playing||readOnly||!!v.planarBladeManeuver||!!c.approachPreview} className="surgical-controls">
    {!cusaContactModel(v)&&Object.values(v.slots).filter(slot=>slot.instrument==='cusa'&&slot.inserted).length===1&&<button disabled={Object.values(v.slots).some(slot=>slot.grip.length||(slot.instrument!=='cusa'&&slot.inserted))||Object.keys(v.holds??{}).length>0||Number(v.metrics.nonTargetRemovedMm3)>200||(r?.position??0)>180||r?.exitRecovery?.sourceStateId===v.stateId}
      onClick={()=>{c.pauseFullCase();stopRun('recoverExit');}}>Checked withdrawal</button>}
    {!cusaContactModel(v)&&Object.values(v.slots).some(slot=>slot.instrument==='cusa'&&slot.inserted)&&<details><summary>Checked withdrawal limits</summary><p className="surgical-note">Checked withdrawal uses the recorded outside placement and native collision checks, with zero additional non-target removal. A latest partial shaft-collision action must match its observed tip pose before its accepted steps can be reversed. Development research sources only.</p></details>}
    </fieldset></section></>}
    {practice&&microscopeControls}
    <ReplayContainer className="rehearsal-replay" aria-label="Replay controls">{preparedEntry?<summary>Replay details</summary>:<h3>Replay</h3>}
    {unverifiedImport&&<section className="surgical-warning" aria-label="Unverified imported checkpoint" role="status"><strong>Imported endpoint · unverified · read only</strong><p>The saved checkpoint matches its source and state hash. Its actions have not been replay-verified in this session. Reconstruct a read-only prefix from the beginning, or verify the full archive before planning and instrument edits.</p><button disabled={c.pending} onClick={()=>{setPlaying(false);void c.run('seekPrefix',{position:0,branchId:r?.branchId}).then(ok=>{if(ok)setPlaying(true);});}}>Replay from start · read only</button><button disabled={c.pending} onClick={()=>{setPlaying(false);void c.run('seekPrefix',{position:0,branchId:r?.branchId,cacheOnly:true}).then(ok=>{if(ok)setPlaying(true);});}}>Replay prepared observations · read only</button><button disabled={c.pending} onClick={()=>stopRun('inspect',{branchId:r?.branchId})}>Verify replay for planning</button></section>}
    {prefix&&<section className="surgical-warning" aria-label="Reconstructed prefix" role="status"><strong>{preparedOnly?'Prepared observations · read only':'Reconstructed prefix · read only'}</strong><p>{preparedOnly?'Prepared':'Reconstructed'} {prefix.verifiedThrough} / {prefix.totalActions} recorded actions. Full archive planning verification is still required; prefix reconstruction does not authorize instrument edits or planning.</p>{preparedOnly&&<p>Replay uses previously prepared observations. Missing observations stop replay without reconstructing actions.</p>}{freshOrigin&&<p>Reconstructs the saved actions during playback.</p>}{(r?.budgetStopped??prefix.budgetStopped)&&<p>Reconstruction stopped at boundary {r?.position}{(r?.requestedPosition??prefix.requestedPosition)!==undefined?` while requesting ${r?.requestedPosition??prefix.requestedPosition}`:''}. {prefix.failure?(preparedOnly?'Prepared observations are unavailable at this boundary. Start a fresh read-only reconstruction to prepare missing actions.':'The failed action was not admitted.'):'The request budget was reached; seek again to continue from this boundary.'}</p>}{prefix.failure?.reason&&<p>Action {(prefix.failure.actionIndex??0)+1}: {prefix.failure.reason}</p>}{prefix.endpointValidationError&&<p>Saved endpoint check: {prefix.endpointValidationError}</p>}{preparedOnly&&<button disabled={c.pending} onClick={()=>{setPlaying(false);void c.run('seekPrefix',{position:0,branchId:r?.branchId}).then(ok=>{if(ok)setPlaying(true);});}}>Replay from start · read only</button>}<button disabled={c.pending} onClick={()=>stopRun('inspect',{branchId:r?.branchId})}>Verify replay for planning</button></section>}
    <label>Branch<select aria-label="Surgical branch" disabled={c.pending} value={r?.branchId} onChange={e=>stopRun(routes.branch,{branchId:e.target.value})}>{r?.branches.map(b=><option key={b.id} value={b.id}>{b.id} · {b.steps} actions</option>)}</select></label>
    <div className="surgical-actions"><button disabled={unverifiedImport||!steps||(!playing&&c.pending)} aria-pressed={playing} onClick={()=>{c.cancel();c.pauseFullCase();if(playing){c.pausePlayback();setPlaying(false);return;}if(position>=steps){void c.run(routes.boundary,{position:0,branchId:r?.branchId}).then(ok=>{if(ok)setPlaying(true);});}else setPlaying(true);}}>{playing?'Pause replay':'Play replay'}</button><span>{observed&&!observed.isActionBoundary?'Action '+(observed.actionIndex+1)+' · '+observed.frames[observed.frameIndex].kind:'Recorded action boundary '+position} / {steps} · {Number(v.metrics.elapsedSeconds).toFixed(2)} s</span></div>
    <div className="surgical-actions"><button aria-label="Previous recorded state" disabled={unverifiedImport||c.pending||position===0} onClick={()=>stopRun(routes.boundary,{branchId:r?.branchId,position:Math.max(0,position-1)})}>Previous action</button><button aria-label="Next recorded state" disabled={unverifiedImport||c.pending||!r||position>=steps} onClick={()=>stopRun(routes.boundary,{branchId:r?.branchId,position:position+1})}>Next action</button></div>
    <SurgicalMovieExport controller={c} disabled={!!r?.verification?.readOnly||!steps||playing||c.pending||!!c.preview}/>
    <label>Replay speed<select aria-label="Replay speed" value={playbackSpeed} onChange={e=>setPlaybackSpeed(+e.target.value)}>{[.25,.5,1,2,4].map(speed=><option key={speed} value={speed}>{speed}×</option>)}</select></label>
    <input aria-label="Surgical timeline" type="range" min="0" max={steps} value={seekTarget??position} disabled={!r||unverifiedImport} onChange={e=>{const position=+e.target.value;setSeekTarget(position);stopRun(routes.boundary,{branchId:r?.branchId,position});}}/>
    {seekTarget!==null&&c.pending&&<p role="status">Preparing recorded state {seekTarget}… Displaying the previous accepted state.</p>}
    {observed&&<section className="surgical-preview" aria-label="Observed microstep replay"><strong>Observed microstep · read only</strong><p>Action {observed.actionIndex+1} · frame {observed.frameIndex} / {observed.frameCount-1} · {observed.observedTimeSeconds.toFixed(3)} simulated s</p><p>{observed.actionElapsedSeconds.toFixed(3)} / {observed.actionDurationSeconds.toFixed(3)} s within action</p>
      <input aria-label="Observed action frames" type="range" min="0" max={observed.frameCount-1} value={observed.frameIndex} onChange={e=>stopRun(routes.frame,{branchId:observed.branchId,position:observed.position,frameIndex:+e.target.value})}/>
      <div className="surgical-actions"><button disabled={c.pending||observed.frameIndex===0} onClick={()=>stopRun(routes.frame,{branchId:observed.branchId,position:observed.position,frameIndex:observed.frameIndex-1})}>Previous microstep</button><button disabled={c.pending||observed.frameIndex===observed.frameCount-1} onClick={()=>stopRun(routes.frame,{branchId:observed.branchId,position:observed.position,frameIndex:observed.frameIndex+1})}>Next microstep</button><button disabled={c.pending} onClick={()=>stopRun(routes.boundary,{branchId:r?.branchId,position})}>Return to recorded state {position}</button></div>
    </section>}
    <div hidden={studyRecording||practice} className="surgical-actions"><button disabled={c.pending||readOnly||!r?.position} onClick={()=>stopRun('undo')}>Undo</button><button disabled={c.pending||readOnly||r?.position===steps} onClick={()=>stopRun('redo')}>Redo</button><button disabled={c.pending||readOnly} onClick={()=>stopRun('reset')}>Reset</button><button disabled={c.pending||readOnly} onClick={()=>stopRun('branch')}>Branch</button></div>
    {playing&&<p role="status">{c.pending?'Buffering an exact recorded microstep…':`Playing observed engine states at ${playbackSpeed}×.`}</p>}
    <RecordedDetails summary="Action timeline">{()=><ol>{(r?.timeline??v.history).map((h,i)=><li key={i}><button disabled={c.pending||unverifiedImport} onClick={()=>stopRun(routes.boundary,{branchId:r?.branchId,position:i+1})}>{i+1}. {h.action.operation} · {h.status}</button>{h.reason&&<small>{h.reason}</small>}</li>)}</ol>}</RecordedDetails>
    <details><summary>Teaching audit · recorded field transfers</summary>
    <p className="surgical-note">{playing?(c.pending?'Buffering an exact recorded microstep…':`Playing observed engine states at ${playbackSpeed}×. Buffering can slow wall-clock playback.`):((v?.toolMechanicsRevision??0)>=1?'Replay reconstructs accepted native microsteps. Instrument capsules and static jaw opening match collision geometry; recorded RPM drives drill phase.':'Replay reconstructs successful engine microsteps and finalized action boundaries. Anatomy and tool poses stay exact. Active jaw close/release and recorded-RPM drill rotation are illustrative working-part animation during playback; they imply no additional cutting events.')}</p>
    {observed&&<section className="surgical-preview" aria-label="Recorded field transfers"><strong>Recorded field transfers</strong>
      {observed.flowDisplay?<><p>{observed.flowDisplay.startSeconds.toFixed(3)}–{observed.flowDisplay.endSeconds.toFixed(3)} simulated s · anatomy shown at interval end.</p>
        <label><input type="checkbox" checked={c.showFlowTransfers} onChange={e=>c.setShowFlowTransfers(e.target.checked)}/>Show recorded flow effects</label>
        <p className="surgical-note">During playback, droplets replay the preceding recorded interval once as an illustrative overlay. Their radius uses the operation volume with a 3× display gain; this is not a fluid surface or measured velocity. Deposits grow at the recorded outlet cell, uptake shrinks locally, and only recorded neighboring-cell transfers move. Pause and scrub show static evidence. Arrows show recorded neighboring-cell transfers. Diamonds mark local deposit, uptake or escape; they show no route to a tool. Off-grid escapes have no glyph. Arrow and diamond sizes are fixed. Blue is fluid and gray-brown is debris. Red and cyan deposits identify modeled wound and irrigation releases; transported fluid is mixed.</p>
        {observed.flowDisplay.truncated?<p role="status">Some transfer indicators were omitted. Quantitative field ledgers remain complete.</p>:observed.flowDisplay.operations.length===0?<p>No field operations were recorded in this interval.</p>:null}
        <RecordedDetails summary={`Sampled field operations · ${observed.flowDisplay.operations.length}`}>{()=><ol>{observed.flowDisplay!.operations.map((op,i)=><li key={i}>{op.kind} · {op.field} · {op.provenance} · {op.volumeMm3.toPrecision(4)} mm³ · {op.fromCell??(op.kind==='escape'?'off-grid outlet':'source')} → {op.toCell??'sink'} · {op.startSeconds.toFixed(3)}–{op.endSeconds.toFixed(3)} s</li>)}</ol>}</RecordedDetails>
      </>:<p>Transfer records are unavailable for this observation. Static field markers show the recorded endpoint.</p>}
    </section>}
    </details></ReplayContainer>
    {latestOutcome&&!importantOutcome&&<details><summary>{c.preview?'Preview action events':'Last action result'} · {latestOutcome.status}{materialFeedback&&` · ${materialFeedback}`}</summary><ActionResult outcome={latestOutcome} teaching={practice||!!v.operativeExposureV1} title={c.preview?'Preview result':observed?'Recorded action endpoint result':'Last action result'}/></details>}
    {observation&&(observation.kind==='mapping'||observation.category==='mapping')&&<StimulationObservation observation={observation} preview={!!c.preview}/>}
    {observation?.kind==='navigation'&&<section aria-label="Latest navigation reading" className="surgical-preview"><strong>{c.preview?'Preview':'Latest'} navigation reading</strong>
      {scenarioReadout(displayed).filter(line=>line.key.startsWith('nav')).map(line=><p key={line.key}>{line.text}</p>)}</section>}

    </div>
    <details className="workflow-checkpoint-burdens" open={!practice&&!v.operativeExposureV1&&(workflowStage==='rehearse'||!!v.planarBladeManeuver)} hidden={!v.planarBladeManeuver&&workflowStage!=='compare'&&workflowStage!=='rehearse'}><summary>{preparedEntry?'Research measurements':'Teaching audit · checkpoint and preview burdens'}</summary><SurgicalOutcomeSummary c={c}/></details>
    <section className="rehearsal-view-controls" aria-label="View and inspection controls">
      {!practice&&microscopeControls}
      <details><summary>Field and anatomy display</summary>{onFrameField&&<button onClick={onFrameField}>Frame operative field</button>}{fieldDisplayControls}{anatomyControls}</details>
    </section>
    <details hidden={studyRecording||practice} className="rehearsal-secondary"><summary>Advanced research workflows</summary>
    {!v.planarBladeManeuver&&<FullCaseRehearsalPanel c={c} pause={()=>{setPlaying(false);setWorkflowStage('rehearse');}}/>}
    <RescueLearningPanel c={c} report={learningReport} pause={pauseAdvanced}/>
    <ConsequenceComparisonPanel c={c} pause={pauseAdvanced}/>
    <LearnedExecutionPanel c={c} report={executionReport} pause={pauseAdvanced}/>
    <LearnedSectorExecutionPanel c={c} artifact={cusaLearning} pause={pauseAdvanced}/>
    <PatientCusaLearningPanel c={c} artifact={cusaLearning} pause={pauseAdvanced}/>
    <FrozenCusaExecutionPanel c={c} pending={frozenCusaPending} onRun={onRunFrozenCusa} onRunSector={onRunFrozenSector} pause={pauseAdvanced}/>
    <JointStrategiesPanel c={c} artifact={cusaLearning} pause={pauseAdvanced}/>
    <RetractionStudyPanel c={c} pause={pauseAdvanced}/>
    {!workflowPlannerOptions(r,cusaLearning).includes('staged')&&<StagedStrategiesPanel c={c} artifact={cusaLearning}
      pause={pauseAdvanced}
      play={playRecordedBranch}/>}

    <PrecisionContinuationPanel c={c} artifact={cusaLearning}
      pause={pauseAdvanced}
      play={playRecordedBranch}/>
    <fieldset disabled={readOnly} className="surgical-controls"><ResearchPlanningPanel c={c} pause={pauseAdvanced}/></fieldset>
    <fieldset disabled={readOnly} className="surgical-controls"><SectorStrategiesPanel c={c} pause={pauseAdvanced}/></fieldset>
    </details>
    <RecordedDetails summary="Source provenance and research assumptions">{()=><SceneResearchDetails view={displayed??v} preview={!!c.preview}/>}</RecordedDetails>
    <details><summary>Teaching audit · mechanics, fluid ledgers and effects</summary>
    {displayed&&v2&&<MechanicsV2Details view={displayed} preview={!!c.preview}/>}
    {displayed&&cusaContactModel(displayed)&&<details><summary>CUSA contact and aspiration</summary><p className="surgical-note">Active contact supplies finite capacity; whole voxels remain until complete. Activation and duty are fractions, with fixed 1.5 mm tip radius. Rates and complete fragment capture are uncalibrated research assumptions.</p><dl>{[['cusaAspiratedSolidMm3','Aspirated solid · mm³'],['cusaPendingCapacityMm3','Pending contact capacity · mm³'],['cusaInputCapacityMm3','Supplied capacity · mm³'],['cusaUnusedCapacityMm3','Unused capacity · mm³'],['cusaDiscardedCapacityMm3','Discarded capacity · mm³']].map(([key,label])=><div key={key}><dt>{label}</dt><dd>{amount(displayed.metrics[key],3)}</dd></div>)}</dl><p className="surgical-note">Pending capacity is work toward voxel clearance, not removed tissue. Liquid aspiration and field fluid use separate ledgers.</p><DeclaredFields data={cusaContactModel(displayed)!}/></details>}
    <details><summary>{c.preview?'Preview':'Recorded'} effect details</summary><dl>
      {[['Thermal exposure · model units',displayed?.metrics.thermalExposure??(displayed?.thermal?Object.values(displayed.thermal).reduce((a,b)=>a+b,0):undefined)],['Fluid added · mm³',displayed?.metrics.fluidAddedMm3],['Fluid removed · mm³',displayed?.metrics.fluidRemovedMm3],['Fluid escaped · mm³',displayed?.metrics.fluidEscapedMm3],['Debris present · mm³',displayed?.metrics.debrisMm3],['Grid cut edges',displayed?.cutEdges?.length],['Transected grid edges',displayed?.transectedEdges?.length],['Mesh cut edges',displayed?.meshCutEdges?.length],['Retained mesh seams',displayed?.meshSeams?.length],['Separated attachments',displayed?.separatedAttachments?.length],['Retained flap components',displayed?.flapComponents?.length],['Separable flap components',displayed?.flapComponents?.filter(f=>f.separable===true).length],['Flaps with unknown separability',displayed?.flapComponents?.filter(f=>f.separable===null).length],...Object.entries(displayed?.slots??{}).map(([slot,state])=>[`${slot} hand held cells`,state.grip.length])].map(([label,value])=><div key={String(label)}><dt>{String(label)}</dt><dd>{typeof value==='number'?+value.toFixed(3):displayValue(value)}</dd></div>)}
    </dl></details>
    <p className="surgical-note">Surgeon / Microscope shows retained fluid and local sheen, granular debris, and cut seams. The fluid ledger reports mixed volume in mm³. In source-label or external view, cyan marks cumulative contact, orange marks heat, red marks the first obstruction and gold marks recorded cuts. Mesh seams mark cuts in the topology graph.</p>
    {r?.exitRecovery?.sourceSceneId===v.scene.sceneId&&<section className="checked-exit-recovery" aria-label="Checked withdrawal evidence">
      <h4>Recorded checked withdrawal · {r.exitRecovery.status==='accepted'?'complete':'refused'}</h4>
      <p>{r.exitRecovery.sourceNativeActions} → {r.exitRecovery.finalNativeActions} native actions · {r.exitRecovery.mode?.replaceAll('_',' ')??r.exitRecovery.reason}. Independent native replay exact.</p>
      <p>Target {r.exitRecovery.sourceMetrics.targetRemovedMm3.toFixed(3)} → {r.exitRecovery.finalMetrics.targetRemovedMm3.toFixed(3)} mm³ · non-target {r.exitRecovery.sourceMetrics.nonTargetRemovedMm3.toFixed(3)} → {r.exitRecovery.finalMetrics.nonTargetRemovedMm3.toFixed(3)} mm³.</p>
      <p>{r.exitRecovery.cost.physicalCalls} / 240 public native calls including final replay · {r.exitRecovery.wallSeconds.toFixed(1)} / 45 wall seconds. This records instrument recovery; resection task and clinical outcomes remain separate.</p>
      <button disabled={c.pending} data-exit-recovery-branch={r.exitRecovery.finalBranchId} data-exit-recovery-position={r.exitRecovery.finalNativeActions} onClick={()=>stopRun('selectBranch',{branchId:r.exitRecovery!.finalBranchId,position:r.exitRecovery!.finalNativeActions})}>Inspect withdrawal result</button>
    </section>}
      <details><summary>Accepted instrument poses and holds</summary><DeclaredFields data={v.slots}/></details>
    </details>
    <details hidden={practice}><summary>Environment and source setup</summary>
    {r?.researchSetup&&<p role="note" className="surgical-warning" aria-label="Exposure assumptions">{r.researchSetup.description}</p>}
    <section className="environment-summary" aria-label="Environment readiness">
      <strong>{v.scene.environment?.standardized?'Standard V2 research environment':'Saved research environment'}</strong>
      <p>{v.scene.resolutionMm.map(n=>+n.toFixed(3)).join(' × ')} mm · {v2?'V2 mechanics':'Historical mechanics profile'} · RAS+ mm</p>
      {cusaModel&&<p>{cusaModel.profile.schema===SELECTIVE_CUSA_SCHEMA?'CUSA v4 · tissue-selective aspiration with uncalibrated material response.':'CUSA v3 contact model enabled · finite, uncalibrated aspiration capacity.'}</p>}
      <p>{Object.entries(v.scene.environment?.anatomy??{}).map(([role,status])=>`${role}: ${status==='supplied'?'mapped':status}`).join(' · ')}</p>
      <p className="surgical-note">Mapped masks may be source annotations or unreviewed estimates. See source provenance; missing anatomy and function remain unknown.</p>
      <p className={v.protection?.mode==='strict-research'?'surgical-note':'surgical-warning'} role="status">Protection: {v.protection?.mode??'unconfigured-research'}. {v.protection?.configured?`${v.protection.structures.length} declared exclusion masks; clearance ${amount(v.protection.clearanceMm)} mm.`:'No critical-structure exclusion contract is bound to this episode.'} Anatomical completeness remains unknown.</p>
      {!!v.protection?.missingRequired.length&&<p className="surgical-warning">Required evidence unavailable: {v.protection.missingRequired.join(', ')}.</p>}
      {!v.scene.environment?.standardized&&<button disabled={c.pending||readOnly} onClick={()=>void c.create(v.scene.regions)}>Create standard V2 environment</button>}
    </section>
    <section aria-label="Instrument mechanics revision"><p className="surgical-note">{(v.toolMechanicsRevision??0)>=1?'Revised contact mechanics · finite CUSA, closed bipolar contact, checked fragment exit.':'Historical instrument behavior is preserved for this episode.'}</p>{(v.toolMechanicsRevision??0)<2&&<button disabled={c.pending||readOnly||!!v.planarBladeManeuver||Object.values(v.slots).some(s=>s.inserted||s.active)||Object.keys(v.holds??{}).length>0} onClick={()=>stopRun('step',{action:{slot:c.slot,operation:'configure',mechanicsRevision:2,duration:.1}})}>{v.toolMechanicsRevision===1?'Upgrade operative tool geometry':'Enable revised instrument mechanics'}</button>}</section>
    <section aria-label="Physical clock"><p className="surgical-note">{v.physicalClock?'Shared physical clock v1 · Both active instruments continue during timed actions.':'Historical timing is preserved for this episode.'}</p>{!v.physicalClock&&<><button disabled={c.pending||readOnly||!!v.planarBladeManeuver||Object.values(v.slots).some(s=>s.inserted||s.active)||Object.keys(v.holds??{}).length>0} onClick={()=>stopRun('step',{action:{slot:c.slot,operation:'configure',clockRevision:1,duration:.1}})}>Enable shared physical clock</button><p className="surgical-note">Enable with both tools withdrawn and inactive. Earlier actions keep their recorded timing.</p></>}</section>
    <PatientPositionControls c={c} readOnly={readOnly||!!v.planarBladeManeuver}/>
    {!!r?.previousScenes?.length&&<label>Previous environment<select aria-label="Previous environment" value="" disabled={c.pending||readOnly} onChange={e=>{if(e.target.value!=='')stopRun('selectScene',{sceneIndex:+e.target.value});}}><option value="">Reopen a previous environment…</option>{r.previousScenes.map(s=><option key={s.index} value={s.index}>{s.label} · {s.branches} branches</option>)}</select></label>}
    <fieldset disabled={readOnly} className="surgical-controls"><details><summary>Material mapping · later rows own overlaps</summary><p className="surgical-note">Target assignment changes removal metrics. Unknown regions stay visible. Mapping creates a new scene.</p>{(mapping??v.scene.regions).map((row,i,rows)=><div className="surgical-map-row" key={row.id}><strong>{row.name}</strong><label>Material<select aria-label={`${row.name} material`} value={row.material} onChange={e=>changeMap(next=>{next[i].material=e.target.value;})}>{[...new Set([...materials,row.material])].map(m=><option key={m}>{m}</option>)}</select></label><label><input type="checkbox" checked={row.target} onChange={e=>changeMap(next=>{next[i].target=e.target.checked;})}/>Target region</label><div className="surgical-actions"><button disabled={i===0} aria-label={`Lower ${row.name} precedence`} onClick={()=>changeMap(next=>{[next[i-1],next[i]]=[next[i],next[i-1]];})}>↑ Lower priority</button><button disabled={i===rows.length-1} aria-label={`Raise ${row.name} precedence`} onClick={()=>changeMap(next=>{[next[i+1],next[i]]=[next[i],next[i+1]];})}>↓ Higher priority</button></div></div>)}<button disabled={c.pending||!mapping||JSON.stringify(mapping)===JSON.stringify(v.scene.regions)} onClick={()=>{setPlaying(false);void c.create(mapping??v.scene.regions);}}>Apply mapping / new scene</button></details></fieldset>
    </details>
    </>}
    <details hidden={practice||studyRecording}><summary>Import geometry and engineering test scenes</summary>
    <button disabled={c.pending||importing||readOnly} onClick={onFixture}>Open engineering test scene</button>
    {onImport&&<details><summary>Import segmentation / geometry</summary><p className="surgical-note">Choose NIfTI labels (.nii/.nii.gz), OBJ, or STL. Declare the source coordinates and units before selecting a file. Imported segmentation has no acquired MRI intensity image.</p><fieldset disabled={c.pending||importing||readOnly} className="surgical-controls">
      <label>Source frame<select aria-label="Import source frame" value={importOptions.frame} onChange={e=>setImportOptions({...importOptions,frame:e.target.value as SurgicalImportOptions['frame']})}><option value="RAS+">RAS+</option><option value="LPS+">LPS+</option></select></label>
      <label>Source units<select aria-label="Import source units" value={importOptions.units} onChange={e=>setImportOptions({...importOptions,units:e.target.value as SurgicalImportOptions['units']})}><option value="mm">Millimeters</option><option value="meter">Meters</option><option value="micron">Microns</option></select></label>
      <label>Initial material<select aria-label="Import material" value={importOptions.material} onChange={e=>setImportOptions({...importOptions,material:e.target.value})}>{materials.map(m=><option key={m}>{m}</option>)}</select></label>
      <p className="surgical-note">NIfTI nonzero labels start with this material; edit individual regions after preparation. Mesh settings below do not resample a NIfTI grid.</p>
      <label>Mesh topology<select aria-label="Import mesh topology" value={importOptions.topology} onChange={e=>setImportOptions({...importOptions,topology:e.target.value as SurgicalImportOptions['topology']})}><option value="solid">Closed solid</option><option value="sheet">Open sheet</option><option value="strand">OBJ line strand</option></select></label>
      <label>Mesh grid · mm<Numeric label="Import mesh resolution" value={importOptions.resolution} min={.01} max={100} onChange={n=>setImportOptions({...importOptions,resolution:n})}/></label>
      {importOptions.topology!=='solid'&&<label>{importOptions.topology==='strand'?'Strand diameter':'Sheet thickness'} · mm<Numeric label="Import thickness" value={importOptions.thicknessMm??1} min={.01} max={100} onChange={n=>setImportOptions({...importOptions,thicknessMm:n})}/></label>}
      <p className="surgical-note">Mesh occupancy uses voxel centers; features smaller than the grid may disappear. Original sheet and strand topology is retained; cuts show graph seams, not a physical opening.</p>
      <button onClick={()=>{setImporting(true);setImportError(null);Promise.resolve().then(()=>onImport({...importOptions,...(importOptions.topology==='solid'?{thicknessMm:undefined}:{})})).catch(e=>setImportError(String(e))).finally(()=>setImporting(false));}}>{importing?'Importing…':'Choose segmentation file…'}</button>
      </fieldset>{importError&&<p role="alert" className="surgical-error">{importError}</p>}</details>}
    </details>
  </section>;
}
