import {Fragment,useState} from 'react';
import type {OperativeExposure, ExposureBodyName} from './operative-exposure-types';
import type {Point3} from './viewer/coordinates';
import type {SandboxStartInfo} from './sandbox';

const bodyNames: ExposureBodyName[] = ['scalp', 'bone', 'dura'];
const titles = {scalp: 'Scalp and galea', bone: 'Calvarial flap', dura: 'Dural flap'};
const showPoint = (point: Point3) => point.map(value => Number(value.toFixed(1))).join(', ');
const describe = (value: string) => value.replace(/[-_]/g, ' ');

export function ExposureControls({exposure, draft, preparedEntry=false, start=null}: {
  /** The Sandbox start's own words: an intact head says what is planned and not done, never that it is open. */
  start?: SandboxStartInfo | null;
  exposure: OperativeExposure;
  draft?: (point: Point3) => void;
  preparedEntry?: boolean;
}) {
  const [selected, select] = useState<ExposureBodyName>('scalp');
  const body = exposure.bodies[selected];
  const prepared = exposure.preparedExposure;
  const losses = prepared ? bodyNames.filter(name=>exposure.bodies[name].removedCells?.length) : [];
  const vascularLabel = prepared?.missingLayers.includes('angiography_vessel')?'vessels':'vessel completeness';
  const carried = exposure.objects.filter(item => item.status === 'carried').length;
  const retrieved = exposure.objects.filter(item => item.status === 'retrieved').length;
  const placed = exposure.objects.length - carried - retrieved;
  const Inspection=preparedEntry?'details':Fragment;
  return <section className="exposure-controls" aria-label="Operative exposure"
    data-removed-sources={prepared?JSON.stringify(Object.fromEntries(bodyNames.map(name=>
      [name,exposure.bodies[name].removedCells?.length??0]))):undefined}>
    <header><h3>Operative exposure</h3>
      <span>{exposure.complete
        ? 'Closure complete'
        : start?.kind==='intact'&&!prepared
          ? start.label
        : prepared
          ? `Prepared exposure · assumed before rehearsal · ${prepared.openingActions} opening actions`
          : exposure.accessOpen ? 'Open surgical field' : 'Layered exposure'}</span>
    </header>
    {start?.kind==='intact'&&!prepared&&start.planLine&&<p className="surgical-note" aria-label="Opening plan">{start.planLine}</p>}
    {prepared && <p className="surgical-note">
      Footprint: bone flap Ø {(2 * prepared.plannedOpening.boneRadiusMm).toFixed(1)} mm · dural opening Ø {(2 * prepared.duralOpening.radiusMm).toFixed(1)} mm
      {preparedEntry?<>{' '}· Opening and dura assumed from the reconstruction.<br/>UNKNOWN · tracts, function, {vascularLabel}</>:
        <>{' '}· Provenance: {prepared.provenance} ({prepared.mode}, {prepared.rule.normalSource})
        {' '}· UNKNOWN layers: {prepared.missingLayers.length > 0 ? prepared.missingLayers.map(describe).join(', ') : 'none'}</>}
    </p>}
    {!!losses.length&&<p className="surgical-warning" role="status" aria-label="Exposure tissue removed">
      <strong>Exposure tissue removed.</strong> The committed field shows loss from {losses.map(name=>
        titles[name].toLowerCase()).join(', ')}. Check the instrument path before continuing.
    </p>}
    <Inspection>{preparedEntry&&<summary>Inspect exposure</summary>}
    {preparedEntry&&prepared&&<p className="surgical-note">{prepared.provenance} ({prepared.mode}, {prepared.rule.normalSource})
      {' '}· UNKNOWN layers: {prepared.missingLayers.map(describe).join(', ')}</p>}
    <div className="exposure-layers" role="group" aria-label="Inspect a tissue layer">
      {bodyNames.map(name => <button key={name} aria-pressed={name === selected} onClick={() => select(name)}>
        <strong>{titles[name]}</strong><small>{describe(exposure.bodies[name].status)}</small>
      </button>)}
    </div>
    <p>{prepared
      ? `Prepared open boundary (${body.cutCount} of ${body.edgeCount} seam edges initialized open)`
      : `${body.cutCount} of ${body.edgeCount} perimeter attachments divided`}
      {body.heldBy && <> · Grasped by {body.heldBy} hand</>}
      {selected !== 'bone' && <> · Fold {Math.round(180 * body.angleRad / Math.PI)}°</>}
      {body.closedAnchors.length > 0 && <> · {body.closedAnchors.length} closure points secured</>}
    </p>
    <details><summary>Grip and closure landmarks</summary>
      <p className="surgical-note">Source-bound positions in RAS millimeters. Selecting a point sets the proposed tool tip.</p>
      <div className="surgical-actions">
        {[{label:'Grip', point:body.gripMm}, ...body.anchorsMm.map((point, i) => ({label:`Anchor ${i + 1}`, point}))].map(({label, point}) =>
          <button key={label} disabled={!draft} onClick={() => draft?.(point)}>{label} · {showPoint(point)}</button>)}
      </div>
    </details>
    {exposure.objects.length > 0 && <details>
      <summary>Field count · {placed} in place · {carried} carried · {retrieved} retrieved</summary>
      <ul>{exposure.objects.map(item => <li key={item.id}>{describe(item.kind)} · {item.body} · {describe(item.status)}</li>)}</ul>
    </details>}
    </Inspection>
  </section>;
}
