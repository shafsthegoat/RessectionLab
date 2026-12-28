import {useState} from 'react';
import {mappingText} from './operative-scenarios';
import type {ObservedDressingSite, OperatorEvidence, ResectionChoice, SurfaceInspection, SurgicalView} from './surgical-types';
import type {Point3} from './viewer/coordinates';

const decisions:Record<ResectionChoice['decision'], string> = {
  stop:'Stop resection', pause:'Pause and reassess', redirect:'Change corridor', continue:'Continue resection',
};
const reasons:Record<ResectionChoice['reason'], string> = {
  'uncertain-margin':'Uncertain tissue margin', 'functional-risk':'Functional risk',
  'vascular-risk':'Vascular risk', 'limited-exposure':'Limited exposure',
  'field-visibility':'Field visibility', 'planned-accessible-tissue':'Planned accessible tissue', other:'Other',
};

const ras = (p:Point3) => p.map(n=>n.toFixed(1)).join(', ');
const volume = (n:number|null) => n == null ? 'UNKNOWN' : `${Number(n.toPrecision(3))} mm³`;

function FieldReadout({row}:{row:SurfaceInspection}) {
  const sample = row.after;
  const central = sample.surfaceRasMm ? `at physical RAS ${ras(sample.surfaceRasMm)} mm` :
    sample.centerHardwareOccluded ? 'obscured by operative hardware' : sample.centerObscured ? 'obscured by mixed fluid' : 'UNKNOWN';
  return <div aria-label="Local fluid inspection">
    <p>Surface inspection · action {row.actionNumber} · {row.before.elapsedSeconds.toFixed(1)}–{row.after.elapsedSeconds.toFixed(1)} s with both tools inactive.</p>
    <p>Modeled visible mixed fluid {volume(row.before.mixedFluidMm3)} → {volume(row.after.mixedFluidMm3)} within {row.radiusMm} mm of the sampled column.</p>
    <p>Central surface cell {central} · {row.before.visibleColumns} → {sample.visibleColumns} of {row.sampleColumns} columns had a visible surface. Blood fraction and deeper bleeding UNKNOWN.</p>
    {row.fieldOpticsRevision === 2 ? Number(sample.hardwareOccludedColumns) > 0 &&
      <p>Operative hardware blocked {sample.hardwareOccludedColumns} columns at the end of inspection. Fluid in those columns UNKNOWN.</p>
      : <p>Archived tissue and fluid projection. Coverage behind pads and instruments UNKNOWN.</p>}
  </div>;
}

function ObservationReadout({evidence}:{evidence:OperatorEvidence|null|undefined}) {
  const nav = evidence?.navigation;
  const registrationRms = nav?.registration?.declaredTargetErrorRmsMm;
  const mapping = Object.values(evidence?.mapping ?? {});
  const field = evidence?.fieldInspection;
  return <>
    {nav ? <>
      <p>Last recorded pointer sample {nav.observationIndex + 1} · {nav.imageRegion === null
        ? 'outside the preoperative image' : `image label ${nav.imageRegion?.name ?? 'UNKNOWN'}`}.
        {' '}The sample stays fixed as the operative view moves.</p>
      <p>Registered preoperative image RAS {nav.reportedImageRasMm ? `${ras(nav.reportedImageRasMm)} mm` : 'UNKNOWN'}.
        {' '}{nav.distanceToPlannedTumourMm == null ? 'Distance to the preoperative tumour mask UNKNOWN.' :
          `${nav.distanceToPlannedTumourMm.toFixed(1)} mm to the nearest voxel centre in the preoperative tumour mask.`}
        {' '}{registrationRms == null ? 'Registration error UNKNOWN.' : `Assumed RMS registration error ${registrationRms.toFixed(1)} mm.`}
        {' '}{nav.shiftCompensation?.startsWith('none:') ? 'Brain shift uncompensated.' : 'Brain shift compensation UNKNOWN.'}</p>
    </> : <p>Navigation reading UNKNOWN.</p>}
    {mapping.length === 0 && <p>Stimulation evidence UNKNOWN.</p>}
    {mapping.map(sample => <div key={sample.probe}><p>{sample.probe.replaceAll('_',' ')} stimulation,
      sample {sample.observationIndex + 1}
      {sample.imageAssociation === 'registered-preoperative' && sample.position &&
        ` · registered preoperative image site RAS ${ras(sample.position)} mm`}
      {' · '}{mappingText(sample)}
      {sample.unknownFamilies.length > 0 && ` · UNKNOWN for ${sample.unknownFamilies.join(', ')}`}</p>
      {sample.result === 'supplied_evidence' && (sample.evidence?.length ? <ul>{sample.evidence.map((record,i)=>
        <li key={i}>{Object.keys(record).length ? Object.entries(record).map(([k,v])=>
          `${k.replace(/([a-z])([A-Z])/g,'$1 $2').toLowerCase()} ${v}`).join(' · ') : 'Site record supplied. Response detail UNKNOWN.'}</li>)}</ul>
        : <p>Site record supplied. Response detail UNKNOWN.</p>)}
    </div>)}
    {field ? <FieldReadout row={field}/> : <p>Local fluid inspection UNKNOWN.</p>}
  </>;
}

export function ResectionAssessmentPanel({view, onRecord, busy, aim, onInspect, dressing, onCheckContact, closedBipolar}:{
  view:SurgicalView; onRecord?:(choice:ResectionChoice)=>void; busy:boolean; aim:Point3; onInspect:()=>void;
  dressing?:{align:(site:ObservedDressingSite)=>void;place:(site:ObservedDressingSite)=>void;exterior:boolean};
  onCheckContact?:()=>void;closedBipolar?:boolean;
}) {
  const [decision, setDecision] = useState<ResectionChoice['decision']|''>('');
  const [reason, setReason] = useState<ResectionChoice['reason']|''>('');
  const [note, setNote] = useState('');
  const [open, setOpen] = useState(false);
  const assessment = view.resectionAssessmentV1;
  const evidence = view.operatorObservationV1?.stateId === view.stateId ? view.operatorObservationV1 : undefined;
  const inspected = evidence?.fieldInspection;
  const dressingSite = evidence?.dressingSite;
  const retainedDressings = evidence?.intendedRetainedHemostats ?? 0;
  const contact = evidence?.bipolarContact;
  const newerField = inspected && inspected.actionNumber > (assessment?.actionNumber ?? 0);
  if (!assessment && !onRecord && !newerField) return null;
  return <section aria-label="Resection assessment">
    {assessment && <div className="rehearsal-state" role="status"
      data-recorded-action={assessment.actionNumber} data-recorded-choice={assessment.decision}>
      <strong>Recorded choice · {decisions[assessment.decision]}</strong>
      <p>Action {assessment.actionNumber} · {reasons[assessment.reason]}{assessment.note && ` · ${assessment.note}`}</p>
      <p>Residual volume, functional margin and patient outcome UNKNOWN.</p>
      <details><summary>Evidence at this decision</summary>
        <ObservationReadout evidence={evidence?.decisionEvidence}/>
      </details>
    </div>}
    {newerField && !open && <FieldReadout row={inspected}/>}
    {retainedDressings > 0 &&
      <p role="status">Haemostatic dressings intentionally retained · {retainedDressings}. Tissue beneath the material is obscured.</p>}
    {contact && <p role="status">Action {contact.actionNumber} · {contact.slot} bipolar · {contact.contactDetected
      ? 'Both electrodes contacted modeled tissue.' : 'Bilateral tissue contact unconfirmed.'}</p>}
    {onCheckContact && <section aria-label="Bipolar contact check">
      <button disabled={busy || !closedBipolar} onClick={onCheckContact}>Check bipolar contact at zero power</button>
      {!closedBipolar && <p>Seat the closed electrodes at zero power before checking contact.</p>}
    </section>}
    {dressing && !retainedDressings && evidence && 'dressingSite' in evidence && <section aria-label="Haemostatic dressing">
      <p>{dressingSite ? `Inspected surface · physical RAS ${ras(dressingSite.faceRasMm)} mm. Withdraw the forceps, then align above this site with both instruments inactive.` :
        'Inspect a visible tissue surface with both instruments inactive to select a dressing site.'}</p>
      <button disabled={busy || !dressingSite || !dressing.exterior} onClick={()=>{if (dressingSite) dressing.align(dressingSite);}}>
        Align forceps above inspected surface
      </button>
      <button disabled={busy || !dressingSite || !dressing.exterior} onClick={()=>{if (dressingSite) dressing.place(dressingSite);}}>
        Place retained haemostatic dressing
      </button>
    </section>}
    {onRecord && <details open={open} onToggle={event=>setOpen(event.currentTarget.open)}>
      <summary>{assessment ? 'Record another margin assessment' : 'Assess resection margin'}</summary>
      {open && <fieldset className="surgical-controls" disabled={busy}>
        <legend>Current evidence</legend><ObservationReadout evidence={evidence}/>
        <p>Aim the draft tip at the operative field. Current inspection aim · physical RAS {ras(aim)} mm.</p>
        <button onClick={onInspect} disabled={Object.values(view.slots).some(hand=>hand.active)}>Inspect surface for 2 s</button>
        {Object.values(view.slots).some(hand=>hand.active) && <p>Deactivate both instruments to observe local refill.</p>}
        <p>Residual volume and functional clearance UNKNOWN.</p>
        <label>Decision<select value={decision} onChange={event=>setDecision(event.target.value as typeof decision)}>
          <option value="">Choose decision</option>{Object.entries(decisions).map(([id, label])=><option key={id} value={id}>{label}</option>)}
        </select></label>
        <label>Reason<select value={reason} onChange={event=>setReason(event.target.value as typeof reason)}>
          <option value="">Choose reason</option>{Object.entries(reasons).map(([id, label])=><option key={id} value={id}>{label}</option>)}
        </select></label>
        <label>Operative note{reason !== 'other' && ' (optional)'}<input value={note} maxLength={320}
          onChange={event=>setNote(event.target.value)}/></label>
        <button disabled={!decision || !reason || (reason === 'other' && !note.trim())} onClick={()=>{
          if (decision && reason) onRecord({decision, reason, ...(note.trim() ? {note:note.trim()} : {})});
        }}>Record decision</button>
      </fieldset>}
    </details>}
  </section>;
}
