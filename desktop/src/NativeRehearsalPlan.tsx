import {useEffect,useMemo,useRef,useState} from 'react';
import type {RehearsalCorridor,RehearsalCorridorGeometry,RehearsalCorridorId,RehearsalPreparation,RehearsalPreparationStage} from './native-anatomy-data';
import {stageStatuses} from './NativePreparePanel';
import {isOperationCancelled} from './operation-feedback';
import {cusaAccessMessage} from './operative-exposure-types';
import type {ViewerRoute} from './viewer/contracts';
import type {NativeWorkspace} from './use-native-workspace';

export function useNativeRehearsalPlan(workspace:NativeWorkspace, active:boolean){
  const {api,binding}=workspace;
  const targetLayerId=workspace.planning.activeTargetLayerId??undefined;
  const collectionId=binding?.collectionId,snapshotId=binding?.document.snapshot_id;
  const evidenceKey=JSON.stringify([collectionId,snapshotId]);
  const [vesselChoice,chooseVessel]=useState<{key:string;value:string}|null>(null);
  const vesselMode=vesselChoice?.key===evidenceKey?vesselChoice.value:'auto';
  const vesselLayerId=vesselMode==='auto'?undefined:vesselMode==='unknown'?'':vesselMode.slice('layer:'.length);
  const angiographySeries=new Set(binding?.document.series.filter(series=>['TOF','MRA','CTA'].includes(series.modality)).map(series=>series.id));
  const vesselChoices=binding?.document.layers.filter(layer=>['vessels','artery','vein'].includes(layer.kind)&&
    (!layer.availability||layer.availability==='available')&&angiographySeries.has(layer.source_series))??[];
  const key=JSON.stringify([collectionId,snapshotId,targetLayerId,vesselMode]);
  const scope=useRef(key);
  scope.current=key;
  const request=useRef<string|null>(null);
  const [plan,setPlan]=useState<{key:string;result:RehearsalPreparation}|null>(null);
  const [selection,select]=useState<{key:string;id:RehearsalCorridorId}|null>(null);
  const [busy,setBusy]=useState(false);
  const [progress,setProgress]=useState<{message:string;fraction?:number;stages:RehearsalPreparationStage[];stageStarted:number}|null>(null);
  const [cancelled,setCancelled]=useState<RehearsalCorridorId[]|null>(null);
  const [error,setError]=useState('');
  const result=plan?.key===key?plan.result:null;
  const selected=selection?.key===key?selection.id:null;
  const ready=result?.preparedCorridorIds??[];
  const corridors=result?.corridors??[];
  function stopProgress(){
    setProgress(previous=>previous&&{...previous,stages:previous.stages.map(row=>row.status==='running'
      ?{...row,status:'interrupted',elapsedSeconds:(performance.now()-previous.stageStarted)/1000}:row)});
  }

  useEffect(()=>{
    setError('');
    setCancelled(null);
    setProgress(null);
    return ()=>{if(api&&request.current)void api.cancel(request.current).catch(()=>{});};
  },[api,key]);

  useEffect(()=>api?.onEvent(event=>{
    if(event.id!==request.current||event.event!=='progress'||!event.progress)return;
    const {message,fraction,rehearsalStages:stages=[]}=event.progress;
    const running=stages.find(row=>row.status==='running')?.id;
    setProgress(previous=>({message,fraction,stages,stageStarted:running&&
      previous?.stages.some(row=>row.id===running&&row.status==='running')?previous.stageStarted:performance.now()}));
  }),[api]);

  async function run(action:'rehearsalExplore'|'rehearsalRun',id?:RehearsalCorridorId){
    if(!api||!collectionId||!snapshotId||binding?.readOnlyStudy)throw Error('Study unavailable');
    const requestId='prepare-'+crypto.randomUUID();
    request.current=requestId;
    try{
      return await api.anatomyPrepare({action,collectionId,snapshotId,targetLayerId,vesselLayerId,corridorId:id,requestId});
    }finally{
      if(request.current===requestId)request.current=null;
    }
  }

  async function explore(){
    if(busy||request.current||!collectionId||binding?.readOnlyStudy||workspace.draft)return;
    setBusy(true);setProgress({message:'Finding rehearsal corridors…',stages:[],stageStarted:performance.now()});setError('');
    try{
      const next=await run('rehearsalExplore');
      if(scope.current===key)setPlan({key,result:next});
    }catch(error){
      if(scope.current===key){
        stopProgress();
        setError(isOperationCancelled(error)?'Corridor search stopped. Retry to resume.':
          'The corridors could not be loaded. Check the source anatomy and try again.');
      }
    }finally{
      setBusy(false);
    }
  }

  useEffect(()=>{
    if(active&&collectionId&&!result&&!busy&&!error&&!workspace.planning.loading)void explore();
  },[active,key,result,busy,error,workspace.planning.loading,workspace.draft]);

  async function prepare(ids:RehearsalCorridorId[]){
    if(busy||request.current||!result||workspace.draft)return;
    setBusy(true);setCancelled(null);setError('');
    try{
      const completed=new Set(ready);
      const published=new Map(corridors.map(row=>[row.id,row]));
      for(const id of ids){
        if(ids.length>1&&completed.has(id))continue;
        setProgress({message:`Preparing corridor ${id.toUpperCase()}…`,stages:[],stageStarted:performance.now()});
        const next=await run('rehearsalRun',id);
        if(scope.current!==key)return;
        if(next.status!=='prepared'){
          const reason=next.reason??next.outcomes.find(stage=>stage.status==='failed')?.reason??'The opening could not be prepared.';
          if(!next.corridors?.some(row=>row.refusal))
            setError(previous=>[previous,`Corridor ${id.toUpperCase()} · ${reason}`].filter(Boolean).join(' '));
          completed.delete(id);
        }else {
          completed.add(id);
        }
        for(const row of next.corridors??[])published.set(row.id,row);
        setPlan({key,result:{...result,corridors:[...published.values()],preparedCorridorIds:[...completed]}});
      }
    }catch(error){
      if(scope.current===key){
        stopProgress();
        if(isOperationCancelled(error))setCancelled(ids);
        else setError('Preparation stopped. Check the source anatomy and try again.');
      }
    }finally{
      setBusy(false);
    }
  }

  const routes=useMemo<ViewerRoute[]>(()=>result?.corridors?.map((row,index)=>{
    const geometry=row.prepared??row;
    return {
      route_id:'rehearsal-corridor-'+row.id,comparisonSlot:index===0?'A':'B',scope:'geometric-approach',
      label:'Corridor '+row.id.toUpperCase()+(row.prepared?' · prepared':''),selected:selected===row.id,
      entry_mm:geometry.entry,target_mm:geometry.target,
      tool:{working_length_mm:Math.max(0,geometry.depthMm),tip_length_mm:0,shaft_radius_mm:1,tip_radius_mm:1},
      window:{center_mm:geometry.entry,normal_inward:geometry.inward,radius_mm:geometry.boneDiameterMm/2},
    };
  })??[],[result,selected]);
  return {key,selected,ready,corridors,routes,result,busy,progress,cancelled,error,explore,prepare,
    vesselMode,vesselChoices,vesselLayerId,chooseVessel:(value:string)=>chooseVessel({key:evidenceKey,value}),
    select:(id:RehearsalCorridorId)=>{setCancelled(null);select({key,id});},
    cancel:()=>{if(api&&request.current)void api.cancel(request.current).catch(()=>{});}};
}

const coordinates=(point:readonly number[])=>point.map(n=>n.toFixed(1)).join(', ');

function CorridorValues({geometry,lesionEvidence}:{geometry:RehearsalCorridorGeometry;lesionEvidence:RehearsalCorridor['lesionEvidence']}){
  return <dl className="surgical-declared-fields">
    <div><dt>Entry</dt><dd>{coordinates(geometry.entry)} mm RAS</dd></div>
    <div><dt>Inward axis</dt><dd>{geometry.inward.map(n=>n.toFixed(2)).join(', ')} RAS</dd></div>
    <div><dt>Depth to lesion centre along axis</dt><dd>{geometry.depthMm.toFixed(1)} mm</dd></div>
    <div><dt>Straight reach · axis projection · {lesionEvidence}</dt><dd>{geometry.straightReachPercent.toFixed(1)}% of lesion voxels</dd></div>
    {geometry.nearestVesselMm===null?<div><dt>Vessels</dt><dd>UNKNOWN</dd></div>:
      <div><dt>Nearest represented vessel voxel to the axis</dt><dd>{geometry.nearestVesselMm.toFixed(1)} mm</dd></div>}
    <div><dt>Window diameters · assumed preparation</dt><dd>Bone {geometry.boneDiameterMm.toFixed(1)} mm · Dura {geometry.duralDiameterMm.toFixed(1)} mm</dd></div>
  </dl>;
}

function RehearsalProgress({plan}:{plan:ReturnType<typeof useNativeRehearsalPlan>}){
  const {busy,progress}=plan;
  const panel=useRef<HTMLDivElement|null>(null);
  const showRunningStages=busy&&!!progress?.stages.length;
  const [now,setNow]=useState(()=>performance.now());
  useEffect(()=>{
    if(showRunningStages)panel.current?.scrollIntoView({block:'nearest'});
  },[showRunningStages]);
  useEffect(()=>{
    if(!busy)return;
    const timer=window.setInterval(()=>setNow(performance.now()),250);
    return ()=>window.clearInterval(timer);
  },[busy]);
  if(!progress)return null;
  const stages=progress.stages.length>0&&<ul className="preparation-stages" aria-label="Rehearsal preparation stages">
    {progress.stages.map(stage=>{
      const running=stage.status==='running'&&busy;
      const seconds=running?Math.max(0,now-progress.stageStarted)/1000:stage.elapsedSeconds;
      return <li key={stage.id} data-preparation-stage={stage.id} data-stage-status={stage.status}>
        <div><strong>{stage.label}</strong><span>{stage.status==='ready'?'Waiting':stageStatuses[stage.status]??stage.status}
          {seconds!==undefined&&` · ${seconds.toFixed(1)}\u00a0s`}</span></div>
      </li>;
    })}
  </ul>;
  return <div className="preparation-progress" ref={panel} style={{scrollMarginTop:58}}>
    {busy&&<div role="status">
      <progress max={1} value={progress.fraction} aria-label="Rehearsal preparation"/>
      {!progress.stages.length&&<span>{progress.message}</span>}
    </div>}
    {busy||plan.cancelled||plan.error?stages:stages&&<details><summary>Preparation stage timings</summary>{stages}</details>}
    {busy&&<button onClick={plan.cancel}>Cancel preparation</button>}
    {plan.cancelled&&<p role="status">Preparation cancelled. Completed stages remain available.</p>}
  </div>;
}

export function NativeRehearsalPlan({plan}:{plan:ReturnType<typeof useNativeRehearsalPlan>}){
  const row=plan.corridors.find(item=>item.id===plan.selected);
  const field=row?.prepared?.workingField;
  const requestedWindow=row?.prepared?.requestedWindow;
  const failure=plan.result?.reason??plan.result?.outcomes.find(stage=>stage.status==='failed')?.reason;
  return <section className="operative-inspector" aria-label="Rehearsal corridors">
    <h2>Rehearsal corridors</h2>
    <RehearsalProgress plan={plan}/>
    {plan.error&&<p role="status">{plan.error}</p>}
    {failure&&<p role="status">{failure}</p>}
    {plan.result?.notices?.map(notice=><p key={notice}>{notice}</p>)}
    {plan.result?.status==='blocked'&&<p>Rehearsal needs labeled scalp, skull, cerebral cortex and white matter,
      one lesion annotation or estimate, and registered scan geometry. CSF, other brain-region labels
      and angiography evidence are optional. Missing labels remain unknown.</p>}
    {!!plan.vesselChoices.length&&<label>Angiography evidence
      <select aria-label="Angiography evidence" value={plan.vesselMode} disabled={plan.busy}
        onChange={event=>plan.chooseVessel(event.target.value)}>
        <option value="auto">Use a single usable layer automatically</option>
        {plan.vesselChoices.map(layer=><option key={layer.id} value={'layer:'+layer.id}>{layer.label}</option>)}
        <option value="unknown">Continue with vessels UNKNOWN</option>
      </select>
    </label>}
    {plan.result?.evidence&&<details><summary>Reconstruction used</summary>
      <p>Head tissues · {plan.result.evidence.headStages.join(', ')}</p>
      <p>Lesion · {plan.result.evidence.lesionStage}</p>
      <p>Vessels · {plan.result.evidence.vesselStage??'UNKNOWN'}</p>
    </details>}
    {(plan.result?.status==='failed'||(!plan.result&&plan.error))&&!plan.busy&&<button onClick={()=>void plan.explore()}>Retry</button>}
    {!!plan.corridors.length&&<>
      <div className="approach-cards">
        {plan.corridors.map(item=><button key={item.id} className={`approach-card ${item.id===plan.selected?'selected':''}`}
          type="button" aria-label={`Corridor ${item.id.toUpperCase()}`} aria-pressed={item.id===plan.selected}
          disabled={plan.busy} onClick={()=>plan.select(item.id)}>
          <span className="approach-card-heading"><b>Corridor {item.id.toUpperCase()}</b>
            {plan.ready.includes(item.id)?<span>{item.prepared?.workingField?.cusaAccess==='view-only'?'View only':
              item.prepared?.workingField?.limited||item.prepared?.requestedWindow?
              'Limited working field':'Ready to rehearse'}</span>:
              item.refusal&&<span>Preparation refused</span>}</span>
          <span>{(item.prepared??item).depthMm.toFixed(1)} mm to lesion centre along axis · {item.lesionEvidence}</span>
        </button>)}
      </div>
      <div className="tool-row">
        <button className="primary-button" disabled={!row||plan.busy}
          onClick={()=>{if(row)void plan.prepare(plan.cancelled??[row.id]);}}>{plan.cancelled?'Resume preparation':'Prepare for rehearsal'}</button>
        {plan.corridors.length>1&&<button disabled={plan.busy||plan.ready.length===plan.corridors.length}
          onClick={()=>void plan.prepare(plan.corridors.map(item=>item.id))}>Prepare both</button>}
      </div>
      {row&&<>
        {row.refusal&&<p className="surgical-warning" role="status">{row.refusal}</p>}
        {row.prepared&&<h3>Proposed corridor</h3>}
        <CorridorValues geometry={row} lesionEvidence={row.lesionEvidence}/>
        {row.prepared&&<>
          <h3>Prepared corridor</h3>
          <CorridorValues geometry={row.prepared} lesionEvidence={row.lesionEvidence}/>
          {field&&<dl className="surgical-declared-fields" aria-label="Prepared working field">
            <div><dt>Visible cortex along the corridor · model estimate</dt><dd>{field.visibleCorticalAreaMm2.toFixed(0)} mm²</dd></div>
            <div><dt>Clear shaft tilt around the working axis · model estimate</dt><dd>{field.cusaAccess==='view-only'?
              'No clear start':field.workingConeHalfAngleDeg.toFixed(0)+'° in each tested direction'}</dd></div>
          </dl>}
          {field?.cusaAccess==='view-only'&&<p className="surgical-warning" role="status"><strong>View only.</strong>{' '}
            {cusaAccessMessage(field.cusaAccessReason)} You can inspect this opening in Rehearse.
            Choose another corridor to use instruments.</p>}
          {field?.limited&&field.cusaAccess!=='view-only'&&<p className="surgical-warning" role="status"><strong>Limited working field.</strong>{' '}
            The prepared opening passed the exposure checks. This model has less visible cortex or shaft room
            than the rehearsal minimum of {field.minimumCorticalAreaMm2} mm² and {field.minimumConeHalfAngleDeg}°.</p>}
          {requestedWindow&&<p className="surgical-warning" role="status"><strong>Smaller prepared window.</strong>{' '}
            The {requestedWindow.boneDiameterMm.toFixed(1)} mm bone and {requestedWindow.duralDiameterMm.toFixed(1)} mm dural opening
            failed the exposure checks. This corridor uses the smaller window shown above.</p>}
          {row.prepared.straightReachPercent<row.straightReachPercent&&<p className="surgical-warning" role="status">
            <strong>Less straight reach after preparation.</strong>{' '}
            With the prepared window and working site, {(100-row.prepared.straightReachPercent).toFixed(1)}% of the lesion estimate lies
            outside straight paths parallel to this axis. Compare the prepared values when choosing a corridor.</p>}
          <p>Registered cortical site · {coordinates(row.prepared.workingSite)} mm RAS</p>
          {row.prepared.scalpReflectionDeg!==null&&row.prepared.duralReflectionDeg!==null&&
            <p>Recorded reflection · scalp {row.prepared.scalpReflectionDeg.toFixed(1)}° · dura {row.prepared.duralReflectionDeg.toFixed(1)}°</p>}
          {row.prepared.reasons.map(reason=><p key={reason}>{reason}</p>)}
        </>}
      </>}
      <p>UNKNOWN · tracts, function, {plan.result?.evidence?.vesselStage===null?'vessels':'vessel completeness'}</p>
      <details><summary>How reach is estimated</summary>
        <p><strong>Axis projection.</strong> The share of lesion voxels behind the entry whose projection parallel to the corridor axis fits within the dural opening with 1 mm of room for the shaft. The proposal uses a circular window. The prepared corridor uses the saved footprint and working axis. For view-only openings the axis is proposed. This calculation includes no obstacle checks along the path.</p>
        <p><strong>Prepared working field.</strong> Visible cortex is the projected cortical area seen straight through the modeled opening.
          Clear shaft tilt is the largest tested angle from the working axis that cleared the opening and modeled obstacles in every tested direction.</p>
        <p><strong>Research comparison · sampled CUSA reach with clearance.</strong> The share of lesion estimate volume near sampled tip sites with at least one straight CUSA path through the prepared dural window. The calculation tries several angles and checks clearance from modeled vessels and rigid tissue along the shaft and handpiece.</p>
      </details>
    </>}
    {plan.result?.status==='available'&&!plan.corridors.length&&<p>No rehearsal corridor could be established on this reconstruction.</p>}
  </section>;
}
