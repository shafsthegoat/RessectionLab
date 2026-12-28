import {surgicalFieldAmounts} from '../full-case-presentation';
import type {SurgicalInteraction, SurgicalView} from '../surgical-types';
import {nativeBlood,observedSlots,practiceStatus,type ScenarioLine} from '../operative-scenarios';
import {ScenarioReadout} from './ScenarioReadout';

const finite = (n: unknown): n is number => typeof n === 'number' && Number.isFinite(n);
const quantity = (n: unknown, unit: string) => finite(n) ? `${+n.toFixed(2)} ${unit}` : 'UNKNOWN';

function AuditMetrics({view,total,other}:{view:SurgicalView;total?:number|null;other?:number|null}) {
  const field=surgicalFieldAmounts(view);
  const remaining=view.originalTargetResidualMm3;
  const removed=finite(total)&&finite(remaining)?total-remaining:null;
  const checkpoint=view.episodeDisplay?' at checkpoint':'';
  return <dl>
    <div><dt>Original target removed{checkpoint}</dt><dd>{quantity(removed,'mm³')}</dd></div>
    <div><dt>Original target remaining{checkpoint}</dt><dd>{quantity(remaining,'mm³')}</dd></div>
    <div><dt>Non-target brain removed{checkpoint}</dt><dd>{quantity(other,'mm³')}</dd></div>
    <div><dt>Free-field fluid{view.episodeDisplay?.stale.includes('fluid')?checkpoint:''}</dt><dd>{quantity(field.spatialFluidMm3,'mm³')}</dd></div>
    <div><dt>Outlet reservoir{view.episodeDisplay?.stale.includes('sources')?checkpoint:''}</dt><dd>{quantity(field.reservoirFluidMm3,'mm³')}</dd></div>
    <div><dt>Retained fluid total{checkpoint}</dt><dd>{quantity(field.retainedFluidMm3,'mm³')}</dd></div>
    <div><dt>Field debris{checkpoint}</dt><dd>{quantity(view.metrics.debrisMm3,'mm³')}</dd></div>
    {finite(view.metrics.brainMaxDisplacementMm)&&<div><dt>Max local tissue displacement{checkpoint}</dt><dd>{quantity(view.metrics.brainMaxDisplacementMm,'mm')}</dd></div>}
  </dl>;
}

/** Publish observations from the state actually installed in the visible scene. */
export function PracticeHud({view,liveClock,interaction,membrane,scenarios=[],audit=false,unassisted=false,auditControl}:{
  view:SurgicalView;liveClock?:SurgicalView['episodeDisplay'];interaction:SurgicalInteraction;membrane?:string|null;scenarios?:readonly ScenarioLine[];
  audit?:boolean;/** No word on the target or what is left of it. */unassisted?:boolean;auditControl?:React.ReactNode;
}) {
  const hud=interaction.practiceHud;
  if(!hud)return null;
  const hand=interaction.selectedSlot;
  const slot=observedSlots(view,audit)[hand];
  const active=slot&&(interaction.effectiveActivation?.[hand]??slot.active);
  const outcome=interaction.outcome;
  const status=view.episodeDisplay?'Live episode':interaction.recordedFrame?'Recorded frame':outcome?`${outcome.status} action`:'Verified checkpoint';
  const liveOutcome=!interaction.recordedFrame&&!interaction.readOnly?outcome:null;
  const line=practiceStatus(view,hud.originalTargetVolumeMm3,audit,liveOutcome,hand),blood=nativeBlood(view);
  // A quiet field can retain a committed anatomy view for minutes. Only the live clock follows the newer pose.
  const seconds=liveClock&&liveClock.episodeId===view.episodeDisplay?.episodeId?liveClock.elapsedSeconds:view.episodeDisplay?.elapsedSeconds;
  const elapsed=finite(seconds)?`${Math.floor(seconds/60)}:${String(Math.floor(seconds%60)).padStart(2,'0')}`:line.elapsed;
  const handActive=view.episodeDisplay?view.slots[hand]?.active:active;
  const urgent=line.urgent&&<b data-tone={line.urgent.tone}>{line.urgent.text}</b>;
  const contact=line.urgent?.tone==='contact';
  const suction=scenarios.filter(scenario=>scenario.tone==='suction');
  return <details className="operative-readout practice-hud" aria-label="Practice metrics" data-operative-readout-state={view.stateId}
    onDoubleClick={event=>event.stopPropagation()} onPointerDown={event=>event.stopPropagation()}>
    <summary title={audit?'Teaching audit of simulated state':'Show operative observations'} data-urgent={line.vessel?.flowing?'bleeding':line.urgent?.tone}
      data-vessel={line.vessel&&(line.vessel.flowing?'bleeding':'still')} data-cusa-proximity={line.urgent?.cusaEffectProximity}>
      {contact&&urgent}{audit&&<b>Teaching audit</b>}<span>{elapsed}</span>{!unassisted&&<span>{line.removed}</span>}{line.bloodLoss&&<span>{line.bloodLoss}</span>}
      {!contact&&urgent}
      {line.urgent?.detail&&<small data-tone={line.urgent.tone}>{line.urgent.detail}</small>}
      {suction.map(scenario=><small key={scenario.key} title={scenario.text}>{scenario.text}</small>)}
      {line.vessel&&<span className="practice-vessel">{line.vessel.text}</span>}
    </summary>
    <div className="practice-hud-body">
      <strong>{status} · {hand} {handActive===undefined?'activation UNKNOWN':handActive?'active':'inactive'}</strong>
      {contact&&<span>{elapsed}{unassisted?'':` · ${line.removed}`}</span>}
      {audit&&membrane&&<span>{membrane}</span>}
      {!audit&&<span>Patient functional response UNKNOWN · {blood?`modelled blood loss ${blood.loss}`:'blood loss unmeasured'}</span>}
      <ScenarioReadout lines={scenarios.filter(scenario=>scenario.tone!=='suction')}/>
      {auditControl}
      {audit&&<AuditMetrics view={view} total={hud.originalTargetVolumeMm3} other={hud.nonTargetBrainRemovedMm3}/>}
    </div>
  </details>;
}
