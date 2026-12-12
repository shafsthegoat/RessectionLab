import {useEffect,useMemo,useRef,useState} from 'react';
import type {RehearsalCorridorId,RehearsalPreparation} from './native-anatomy-data';
import type {ViewerRoute} from './viewer/contracts';
import type {NativeWorkspace} from './use-native-workspace';

export function useNativeRehearsalPlan(workspace:NativeWorkspace, active:boolean){
  const {api,binding}=workspace;
  const targetLayerId=workspace.planning.activeTargetLayerId??undefined;
  const collectionId=binding?.collectionId,snapshotId=binding?.document.snapshot_id;
  const key=JSON.stringify([collectionId,snapshotId,targetLayerId]);
  const scope=useRef(key);
  scope.current=key;
  const request=useRef<string|null>(null);
  const [plan,setPlan]=useState<{key:string;result:RehearsalPreparation}|null>(null);
  const [selection,select]=useState<{key:string;id:RehearsalCorridorId}|null>(null);
  const [busy,setBusy]=useState(false);
  const [progress,setProgress]=useState('');
  const [error,setError]=useState('');
  const result=plan?.key===key?plan.result:null;
  const selected=selection?.key===key?selection.id:null;
  const ready=result?.preparedCorridorIds??[];
  const corridors=result?.corridors??[];

  useEffect(()=>{
    setError('');
    return ()=>{if(api&&request.current)void api.cancel(request.current).catch(()=>{});};
  },[api,key]);

  useEffect(()=>api?.onEvent(event=>{
    if(event.id===request.current&&event.event==='progress'&&event.progress?.message)setProgress(event.progress.message);
  }),[api]);

  async function run(action:'rehearsalExplore'|'rehearsalRun',id?:RehearsalCorridorId){
    if(!api||!collectionId||!snapshotId||binding?.readOnlyStudy)throw Error('Study unavailable');
    const requestId='prepare-'+crypto.randomUUID();
    request.current=requestId;
    try{
      return await api.anatomyPrepare({action,collectionId,snapshotId,targetLayerId,corridorId:id,requestId});
    }finally{
      if(request.current===requestId)request.current=null;
    }
  }

  async function explore(){
    if(busy||request.current||!collectionId||binding?.readOnlyStudy||workspace.draft)return;
    setBusy(true);setProgress('Finding rehearsal corridors…');setError('');
    try{
      const next=await run('rehearsalExplore');
      if(scope.current===key)setPlan({key,result:next});
    }catch{
      if(scope.current===key)setError('The corridors could not be loaded. Check the source anatomy and try again.');
    }finally{
      setBusy(false);setProgress('');
    }
  }

  useEffect(()=>{
    if(active&&collectionId&&!result&&!busy&&!error&&!workspace.planning.loading)void explore();
  },[active,key,result,busy,error,workspace.planning.loading,workspace.draft]);

  async function prepare(ids:RehearsalCorridorId[]){
    if(busy||request.current||!result||workspace.draft)return;
    setBusy(true);setProgress('Preparing the selected opening…');setError('');
    try{
      const completed=new Set(ready);
      for(const id of ids){
        if(ids.length>1&&completed.has(id))continue;
        const next=await run('rehearsalRun',id);
        if(scope.current!==key)return;
        if(next.status!=='prepared'){
          setError(next.reason??next.outcomes.find(stage=>stage.status==='failed')?.reason??'The opening could not be prepared.');
          break;
        }
        completed.add(id);
        setPlan({key,result:{...result,preparedCorridorIds:[...completed]}});
      }
    }catch(error){
      if(scope.current===key)setError(/cancel/i.test(String(error))?'Preparation stopped. You can resume it here.':
        'Preparation stopped. Check the source anatomy and try again.');
    }finally{
      setBusy(false);setProgress('');
    }
  }

  const routes=useMemo<ViewerRoute[]>(()=>result?.corridors?.map((row,index)=>({
    route_id:'rehearsal-corridor-'+row.id,comparisonSlot:index===0?'A':'B',scope:'geometric-approach',
    label:'Corridor '+row.id.toUpperCase(),selected:selected===row.id,entry_mm:row.entry,target_mm:row.target,
    tool:{working_length_mm:row.depthMm,tip_length_mm:0,shaft_radius_mm:1,tip_radius_mm:1},
    window:{center_mm:row.entry,normal_inward:row.inward,radius_mm:row.boneDiameterMm/2},
  }))??[],[result,selected]);
  return {key,selected,ready,corridors,routes,result,busy,progress,error,explore,prepare,
    select:(id:RehearsalCorridorId)=>select({key,id}),
    cancel:()=>{if(api&&request.current)void api.cancel(request.current).catch(()=>{});}};
}

export function NativeRehearsalPlan({plan}:{plan:ReturnType<typeof useNativeRehearsalPlan>}){
  const row=plan.corridors.find(item=>item.id===plan.selected);
  const coords=(point:readonly number[])=>point.map(n=>n.toFixed(1)).join(', ');
  const failure=plan.result?.reason??plan.result?.outcomes.find(stage=>stage.status==='failed')?.reason;
  return <section className="operative-inspector" aria-label="Rehearsal corridors">
    <h2>Rehearsal corridors</h2>
    {plan.busy&&<p role="status">{plan.progress}<button onClick={plan.cancel}>Cancel</button></p>}
    {plan.error&&<p role="status">{plan.error}</p>}
    {failure&&<p role="status">{failure}</p>}
    {(plan.result?.status==='failed'||(!plan.result&&plan.error))&&!plan.busy&&<button onClick={()=>void plan.explore()}>Retry</button>}
    {!!plan.corridors.length&&<>
      <div className="approach-cards">
        {plan.corridors.map(item=><button key={item.id} className={`approach-card ${item.id===plan.selected?'selected':''}`}
          type="button" aria-label={`Corridor ${item.id.toUpperCase()}`} aria-pressed={item.id===plan.selected}
          disabled={plan.busy} onClick={()=>plan.select(item.id)}>
          <span className="approach-card-heading"><b>Corridor {item.id.toUpperCase()}</b>
            {plan.ready.includes(item.id)&&<span>Ready to rehearse</span>}</span>
          <span>{item.depthMm.toFixed(1)} mm to lesion centre · {item.lesionEvidence}</span>
        </button>)}
      </div>
      {row&&<dl className="surgical-declared-fields">
        <div><dt>Entry · model estimate</dt><dd>{coords(row.entry)} mm RAS</dd></div>
        <div><dt>Inward axis · model estimate</dt><dd>{row.inward.map(n=>n.toFixed(2)).join(', ')} RAS</dd></div>
        <div><dt>Straight reach · {row.lesionEvidence}</dt><dd>{row.straightReachPercent.toFixed(1)}% through the assumed window</dd></div>
        <div><dt>Nearest vessel voxel to the axis · model estimate</dt><dd>{row.nearestVesselMm===null?'UNKNOWN':row.nearestVesselMm.toFixed(1)+' mm'}</dd></div>
        <div><dt>Window diameters · assumed preparation</dt><dd>Bone {row.boneDiameterMm.toFixed(1)} mm · Dura {row.duralDiameterMm.toFixed(1)} mm</dd></div>
      </dl>}
      <p>UNKNOWN · tracts, function, vessel completeness</p>
      <details><summary>How reach is estimated</summary><p>Counts lesion voxels in parallel lines through the planned dural window, with room for the modeled instrument shaft.</p></details>
      <div className="tool-row">
        <button className="primary-button" disabled={!row||plan.busy}
          onClick={()=>{if(row)void plan.prepare([row.id]);}}>Prepare for rehearsal</button>
        {plan.corridors.length>1&&<button disabled={plan.busy||plan.ready.length===plan.corridors.length}
          onClick={()=>void plan.prepare(plan.corridors.map(item=>item.id))}>Prepare both</button>}
      </div>
    </>}
    {plan.result?.status==='available'&&!plan.corridors.length&&<p>No rehearsal corridor could be established on this reconstruction.</p>}
  </section>;
}
