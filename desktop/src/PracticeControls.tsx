import {Fragment,useEffect,useRef,useState} from 'react';
import type {KeyboardEvent, ReactNode} from 'react';
import type {SurgicalAction, SurgicalOutcome, SurgicalPose} from './surgical-types';
import type {SurgicalController} from './use-surgical';
import {WalkthroughCue} from './WalkthroughCue';
import {CranialPracticeTask} from './CranialPracticeTask';
import {PracticeHoldControls} from './PracticeHoldControls';
import {LiveManipulation} from './LiveManipulation';
import {amount} from './SurgicalOutcomeSummary';
import {jogPracticePose, practiceDrag, practiceJogKey, practiceWithdrawalAction} from './practice-input';
import {episodeStaleFields,goalOfLiveControl} from './surgical-episode';
import type {EpisodeWallStatus} from './surgical-episode';

const coordinates = (point: number[]) => point.map(n => amount(n, 2)).join(', ');

export function PracticeControls({c, blocked, settings, params, duration, preparedEntry=false, modelDetails}: {
  c: SurgicalController;
  blocked: boolean;
  settings: ReactNode;
  params: Record<string, number>;
  duration: number;
  preparedEntry?:boolean;
  modelDetails?:ReactNode;
}) {
  const drag = useRef<{id: number; x: number; y: number; pose: SurgicalPose; depth: boolean} | null>(null);
  const [inputMode,setInputMode] = useState<'jog'|'hold'|'live'>(preparedEntry?'live':'jog');
  const continuous = inputMode !== 'jog';
  const [request, setRequest] = useState<{action: SurgicalAction; position: number; previousOutcome: SurgicalOutcome | null} | null>(null);
  const [wall,setWall]=useState<EpisodeWallStatus|null>(null);
  useEffect(()=>{
    const listener=(event:Event)=>setWall((event as CustomEvent<EpisodeWallStatus|null>).detail);
    document.addEventListener('surgical-episode-wall',listener);
    return ()=>document.removeEventListener('surgical-episode-wall',listener);
  },[]);
  const result = c.result, view = c.view, slot = view?.slots[c.slot];
  if (!result || !view || !slot) return null;
  const tool = view.catalog.find(item => item.id === slot.instrument);
  // Live manipulation: revision-2 episodes with the sidecar's live loop, revision-3 episodes with the persistent episode;
  // a legacy episode never offers it.
  const liveAvailable = (!!c.liveLoopAvailable && view.steppingModelV1?.revision === 2) ||
    (!!c.episodeAvailable && view.steppingModelV1?.revision === 3);
  const liveEpisode=inputMode==='live'&&liveAvailable&&view.steppingModelV1?.revision===3;
  const parent = result.practiceEpisode!.parent;
  const outcome = result.outcome;
  const actual = slot.position;
  const draft = c.pose;
  const dot = slot.quaternion.reduce((sum,value,i) => sum + value * draft.quaternion[i], 0);
  const tiltDegrees = 2 * Math.acos(Math.min(1,Math.abs(dot))) * 180 / Math.PI;
  const proposed = actual.some((n, i) => Math.abs(n - draft.position[i]) > .0001) ||
    tiltDegrees > .01 || c.path.length > 0;
  // Revision 3 withdraws along the shaft too (the episode's withdraw goal: retract, then withdraw in place).
  const axialWithdrawal = !!view.operativeExposureV1 && (view.steppingModelV1?.revision === 2 || view.steppingModelV1?.revision === 3);
  const withdrawal = practiceWithdrawalAction(result,c.slot,duration,!axialWithdrawal && proposed ? draft : undefined);
  const proposedWithdrawal = axialWithdrawal && proposed ? practiceWithdrawalAction(result,c.slot,duration,draft) : null;
  const episodeHand=view.episodeDisplay?.hands[c.slot];
  const drawnWall=wall?.episodeId===view.episodeDisplay?.episodeId?wall:null;
  const pendingSlots=view.episodeDisplay?.slotGeometryPending??[];
  const held=episodeHand ? episodeHand.grip||episodeHand.held : slot.grip.length>0||!!view.holds?.[c.slot];
  const exchangeBlocked = axialWithdrawal && (slot.inserted || slot.active || held);
  const withdrawIssue = !slot.inserted || withdrawal ? '' : axialWithdrawal
    ? 'Release held tissue and deactivate the instrument before withdrawal.'
    : 'Propose an exterior pose for checked withdrawal.';
  const submit = (action: SurgicalAction, inputAt?:number) => {
    if (blocked) return;
    const goal=liveEpisode&&goalOfLiveControl(action);
    if(goal){c.runEpisodeControl(goal,inputAt);return;}
    setRequest({action, position:result.position, previousOutcome:result.outcome});
    void c.runPracticeAction(action,undefined,undefined,undefined,inputAt);
  };
  const send = (operation: string, inputAt:number, instrument?: string) => {
    submit(operation === 'exchange' ? {slot: c.slot, operation, instrument, duration} : c.action(operation, params, duration),inputAt);
  };
  function jogKey(event: KeyboardEvent<HTMLButtonElement>) {
    if (blocked || event.altKey || event.metaKey || event.ctrlKey) return;
    const jog = practiceJogKey(event.key, event.shiftKey);
    if (jog) {
      event.preventDefault();
      c.setPose(jogPracticePose(draft, jog));
    } else if (event.key === 'Enter') {
      event.preventDefault();
      if (!event.repeat) send('move',event.timeStamp);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      c.cancel();
    }
  }
  const lastRequested = request?.action.path?.at(-1)?.position ?? request?.action.pose?.position;
  const attempted = !!request && !!outcome && request.previousOutcome !== outcome && request.action.slot === c.slot &&
    result.position === request.position + (outcome.status === 'rejected' ? 0 : 1);
  const OtherControls=preparedEntry?'details':Fragment;
  return <section className="practice-controls" aria-label="Instrument practice" aria-busy={c.pending}
    data-practice-episode={result.branchId} data-practice-state-id={view.stateId} data-practice-action-status={outcome?.status ?? 'ready'}
    data-practice-accepted-position={JSON.stringify(actual)} data-practice-proposed-position={JSON.stringify(draft.position)}>
    {result.walkthroughCue&&<WalkthroughCue key={view.stateId} c={c} cue={result.walkthroughCue} blocked={blocked} origin={result}/>}
    <CranialPracticeTask result={result}/>
    <OtherControls>{preparedEntry&&<summary>Other instrument controls</summary>}
    <fieldset disabled={blocked} className="surgical-controls">
      <label>Instrument<select aria-label="Practice instrument" value={slot.instrument} disabled={exchangeBlocked}
        title={exchangeBlocked ? 'Withdraw the selected instrument before exchange' : undefined} onChange={e => send('exchange', e.timeStamp, e.target.value)}>
        {view.catalog.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
      <div className="practice-tools">
        <button onClick={e => send('place',e.timeStamp)}>Place tool</button>
        <button onClick={e => send('move',e.timeStamp)}>Move tool</button>
        <button className="primary-button" onClick={e => send('apply',e.timeStamp)}>Apply tool</button>
        <button onClick={e => send(slot.active ? 'deactivate' : 'activate',e.timeStamp)}>{slot.active ? 'Deactivate tool' : 'Activate tool'}</button>
        {tool?.effect === 'retract' && <button onClick={e => send('hold',e.timeStamp)}>Hold tissue</button>}
        {(tool?.effect === 'grasp' || (view.operativeExposureV1 && ['dressing_forceps','raney_clip_applier'].includes(slot.instrument))) &&
          <button onClick={e => send('grasp',e.timeStamp)}>{tool?.effect === 'grasp' ? 'Grasp tissue' : 'Retrieve material'}</button>}
        {tool?.effect === 'grasp' && (!view.operativeExposureV1 || slot.instrument === 'tumor_forceps') &&
          <button onClick={e => send('extract',e.timeStamp)}>Extract tissue</button>}
        <button onClick={e => send('inspect',e.timeStamp)}>Observe interval</button>
        <button onClick={e => send('release',e.timeStamp)}>Release tool</button>
        <button disabled={!withdrawal} title={withdrawal?.pose ? `Check the route to ${coordinates(withdrawal.pose.position)} mm RAS` :
          withdrawal ? 'Retract along the accepted shaft and check exterior clearance' : withdrawIssue}
          onClick={e => {
            if (withdrawal) submit(axialWithdrawal ? withdrawal : {...c.action('withdraw', params, duration), pose: withdrawal.pose},e.timeStamp);
          }}>Withdraw tool</button>
        {proposedWithdrawal && <button onClick={e => submit(proposedWithdrawal,e.timeStamp)}>Withdraw to proposed pose</button>}
      </div>
    </fieldset>
    <div role="group" aria-label="Instrument control mode" className="practice-mode">
      <button type="button" aria-pressed={inputMode === 'jog'} disabled={blocked} onClick={()=>setInputMode('jog')}>Jog and commit</button>
      {view.steppingModelV1?.revision!==3 && <button type="button" aria-pressed={inputMode === 'hold'} disabled={blocked} onClick={()=>{if(!continuous)c.cancel();setInputMode('hold');}}>Hold controls</button>}
      {liveAvailable && <button type="button" aria-pressed={inputMode === 'live'} disabled={blocked && inputMode !== 'live'}
        onClick={()=>{if(!continuous)c.cancel();setInputMode('live');}}>Live manipulation</button>}
    </div>
    {view.steppingModelV1?.revision===3&&!liveAvailable&&<p className="surgical-note">Live manipulation requires the binary state stream.</p>}
    {liveEpisode&&<p className="surgical-note">Live controls use the episode clock. The duration setting applies to checked actions such as Apply tool.</p>}
    </OtherControls>
    {/* Keep the steering target above status rows that appear and wrap during a gesture. */}
    {inputMode === 'live' && liveAvailable && <LiveManipulation key={c.slot + ':' + slot.instrument} c={c} blocked={blocked} params={params}/>}
    {c.episode && <div role="status" className="practice-hold-status" data-episode-id={c.episode.episodeId}
      data-episode-outcome={c.episode.last ? `${c.episode.last.goal}:${c.episode.last.status}:${c.episode.last.outcomeClass ?? ''}` : ''}>
      {preparedEntry?'Instrument in use':'Episode running'}{c.episode.behind ? (preparedEntry?' · simulation slower than real time':' · engine behind real time') : ''}{c.episode.message ? ` · ${c.episode.message}` : ''}
      <button type="button" onClick={() => void c.stopEpisode('Leave.')}>{preparedEntry?'Stop live practice':'End episode'}</button></div>}
    {!!view.episodeDisplay?.stale.length && <details className="surgical-note" aria-label="Stale episode fields">
      <summary>{preparedEntry?'Some views show the starting field':'Some views show the episode’s starting state'}</summary>
      <p>{view.episodeDisplay.stale.map(field=>episodeStaleFields[field]).join(' · ')}</p>
    </details>}
    {drawnWall&&(drawnWall.pending||!!drawnWall.ageTicks)&&<p className="surgical-note" role="status">
      {preparedEntry?'Cavity view is catching up':drawnWall.wallRevision===null?'Cavity wall awaiting its first drawn sample':`Cavity wall last sampled ${drawnWall.ageTicks} ticks earlier`}
      {!preparedEntry&&drawnWall.pending&&drawnWall.wallRevision!==null?' · newer wall pending':''}
    </p>}
    {!!pendingSlots.length&&<p className="surgical-note" role="status">{preparedEntry?'Instrument view is catching up':'Instrument geometry pending'} · {pendingSlots.map(slot=>`${slot} hand`).join(', ')}</p>}
    {inputMode === 'live' && liveAvailable ? null :
    continuous ? <PracticeHoldControls c={c} blocked={blocked} params={params} onRequest={(action,origin)=>{
      setRequest({action,position:origin.position,previousOutcome:origin.outcome});
    }}/> :
    <fieldset disabled={blocked} className="surgical-controls">
      <button type="button" aria-label="Instrument jog pad" aria-describedby="practice-jog-help" className="practice-jog"
        onKeyDown={jogKey}
        onPointerDown={event => {
          if (blocked || event.button !== 0 || !event.isPrimary) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          drag.current = {id:event.pointerId, x:event.clientX, y:event.clientY, pose:draft, depth:event.shiftKey};
        }}
        onPointerMove={event => {
          const start = drag.current;
          if (!blocked && start?.id === event.pointerId && event.buttons === 1)
            c.setPose(jogPracticePose(start.pose, practiceDrag(event.clientX - start.x, event.clientY - start.y, start.depth)));
        }}
        onPointerUp={() => {drag.current = null;}} onLostPointerCapture={() => {drag.current = null;}}
        onPointerCancel={() => {drag.current = null;c.cancel();}}>
        <strong>Jog instrument</strong><span>Drag across shaft · Shift-drag for depth</span>
      </button>

    </fieldset>}
    {withdrawIssue&&<p className="surgical-note">{withdrawIssue}</p>}
    <div className="practice-pose" aria-live="polite">
      <p><strong>Accepted tip</strong> {coordinates(actual)} mm RAS · {slot.active ? 'active' : 'inactive'}</p>
      {proposed && <p><strong>Proposed tip</strong> {coordinates(draft.position)} mm RAS{tiltDegrees > .01 ? ' · '+amount(tiltDegrees,1)+'° from accepted' : ''} · {c.path.length ? c.path.length+' stroke points' : 'uncommitted'} <button disabled={blocked} onClick={c.cancel}>Discard</button></p>}
      {attempted && lastRequested && outcome.status !== 'accepted' && <p>Requested tip {coordinates(lastRequested)} mm RAS</p>}
    </div>
    {!continuous&&<p id="practice-jog-help" className="surgical-note">On the jog pad, arrows shift 0.5 mm, Page Down / Up advances or retracts, and Shift + arrows tilts 2°. Enter moves to the proposal. Escape discards it.</p>}
    {settings}
      <details><summary>{preparedEntry?'Source and model details':'Source checkpoint and model limits'}</summary>
        {modelDetails??<><p>Parent {parent.branchId} · action {parent.position}</p><p>{parent.stateId}</p></>}
        <p>Volumes use the engine source grid. Unsupported neural membership, vascular risk and functional outcomes are unknown. Neurological outcome probabilities are unavailable.</p>
      </details>
  </section>;
}
