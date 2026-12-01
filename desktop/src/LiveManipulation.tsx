import {useEffect, useRef, useState} from 'react';
import {defaultPivot, heldDirections, microscopeBasis, millimetresPerPixel, steerGap, steerIntent, steerKeys, steerTarget} from './live-manipulation';
import {liveManipulationMaxSeconds, liveLoopQuantumSeconds} from './surgical-live-loop';
import type {SurgicalPose} from './surgical-types';
import type {SurgicalController} from './use-surgical';
import {amount} from './SurgicalOutcomeSummary';
import {aspirationParameterSpecs, suctionGripAvailable} from './cusa-research';

type Drag = {id: number; x: number; y: number; tilt: boolean; lastDelta: [number, number]};
type InputOwner = {controller: AbortController; kind: 'steer' | 'grip'};
const gripKey = 'KeyG';
const gripRenewalMs = 250;
const coordinates = (point: number[]) => point.map(n => amount(n, 2)).join(', ');
const poseOf = (slot: {position: number[]; quaternion: number[]}): SurgicalPose =>
  ({position: [...slot.position] as SurgicalPose['position'], quaternion: [...slot.quaternion] as SurgicalPose['quaternion']});

function microscope(tip: number[]) {
  const pane = document.querySelector<HTMLElement>('[data-accepted-tools][data-steer-projection]');
  if (!pane) return null;
  const projection = JSON.parse(pane.dataset.steerProjection!);
  const basis = microscopeBasis(projection);
  if (!basis) return null;
  const mmPerPx = millimetresPerPixel(basis, tip, projection.verticalFovDeg, projection.heightPx);
  return mmPerPx > 0 ? {basis, mmPerPx} : null;
}

export function LiveManipulation({c, blocked, params}: {c: SurgicalController; blocked: boolean; params: Record<string, number>}) {
  const [engaged, setEngaged] = useState(false);
  const [pivot, setPivot] = useState<number[] | null>(null);
  const [requested, setRequested] = useState<SurgicalPose | null>(null);
  const [status, setStatus] = useState('');
  const pad = useRef<HTMLDivElement>(null);
  const live = useRef({request: null as SurgicalPose | null, pivot: null as number[] | null, keys: new Set<string>(),
    drag: null as Drag | null, dragPx: [0, 0] as [number, number], wheel: 0, wheelAt: 0, wheelDirection: 0,
    owner: null as InputOwner | null,
    gesture: 0, rebase: false, sent: '', sentAt: 0, ghostAt: 0, last: 0, frame: 0});
  const view = c.view, slot = view?.slots[c.slot];
  const available = !!c.liveLoopAvailable && view?.steppingModelV1?.revision === 2;
  const canGrip = suctionGripAvailable(view, c.slot);
  const latest = useRef({c, blocked, params, canGrip});
  latest.current = {c, blocked, params, canGrip};
  const active = heldDirections(live.current.keys);
  const hasMotion = (directions: ReturnType<typeof heldDirections>) =>
    directions.axial !== 0 || directions.planar.some(Boolean) || (directions.roll !== 0 && !live.current.pivot);
  const hasHeldMotion = () => [...live.current.keys].some(key => steerKeys.has(key) &&
    key !== 'Space' && (!live.current.pivot || (key !== 'KeyQ' && key !== 'KeyE')));

  function accepted() {
    const {c} = latest.current;
    const hand = c.view?.slots[c.slot];
    return hand ? poseOf(hand) : null;
  }

  function clearRequest() {
    if (!live.current.request) return;
    live.current.request = null;
    setRequested(null);
    latest.current.c.setLivePose(null);
  }

  function clearInput() {
    const s = live.current;
    const pointer = s.drag?.id;
    s.keys.clear();
    s.drag = null;
    s.dragPx = [0, 0];
    s.wheel = 0;
    s.wheelAt = 0;
    s.wheelDirection = 0;
    s.rebase = false;
    if (pointer !== undefined && pad.current?.hasPointerCapture(pointer)) pad.current.releasePointerCapture(pointer);
    clearRequest();
  }

  function release() {
    const owner = live.current.owner?.controller;
    if (owner && !owner.signal.aborted) {
      owner.abort();
      setStatus('Stopping…');
    }
    clearRequest();
  }

  function stop() {
    clearInput();
    release();
  }

  function publish(now: number, force = false) {
    const s = live.current, {c, params, canGrip} = latest.current;
    const dirs = heldDirections(s.keys);
    const target = s.request ?? accepted();
    if (!target || s.owner?.controller.signal.aborted) return;
    const grip = canGrip && s.keys.has(gripKey);
    const kind = grip ? 'grip' : 'steer';
    const apply = !grip && dirs.act;
    const parameters = c.action(grip ? 'activate' : apply ? 'apply' : 'move', params, liveLoopQuantumSeconds).parameters ?? {};
    const intent = steerIntent(c.slot, target, s.pivot, apply, parameters, s.gesture, kind);
    const key = JSON.stringify(intent);
    if (s.owner) {
      const due = (key !== s.sent && (force || now - s.sentAt >= 16)) || (grip && now - s.sentAt >= gripRenewalMs);
      if (s.owner.kind === kind && due && c.liveInput(intent, s.owner.controller.signal)) {
        s.sent = key;
        s.sentAt = now;
      }
      return;
    }
    if (latest.current.blocked || c.pending) return;
    const owner: InputOwner = {controller: new AbortController(), kind};
    s.owner = owner;
    s.sent = key;
    s.sentAt = now;
    setStatus(grip ? 'Requesting suction grip…' : 'Manipulating');
    void c.runLiveLoop(intent, c.result ?? undefined, {maxSeconds: liveManipulationMaxSeconds, signal: owner.controller.signal}).then(summary => {
      if (s.owner !== owner) return;
      s.owner = null;
      s.sent = '';
      // Inputs pressed after a release belong to the next gesture. An engine or transport stop requires fresh input.
      if (grip || !owner.controller.signal.aborted || summary?.reason !== 'Hold released.') clearInput();
      const reason = summary?.outcome?.reason ?? (summary?.reason === 'Idle.' ? summary.idle?.at(-1)?.reason : summary?.reason);
      setStatus(!summary ? 'Live manipulation unavailable.' : summary.gripNeutralized === false ? 'Grip release failed.' :
        !reason || reason === 'Hold released.' ? grip ? 'Grip released.' : 'Stopped.' : reason);
    });
  }

  function releaseIfIdle() {
    const s = live.current, dirs = heldDirections(s.keys);
    if (!s.drag && !s.wheelAt && !dirs.act && !s.keys.has(gripKey) && !hasHeldMotion()) release();
  }

  function updateInput(now: number, seconds: number, force = false) {
    const s = live.current, {c, blocked} = latest.current;
    if (s.owner?.controller.signal.aborted || (blocked && (!s.owner || c.pendingCommand !== 'liveLoop'))) return;
    const pose = accepted();
    if (!pose) return;
    const dirs = heldDirections(s.keys);
    const movedByPointer = s.dragPx.some(Boolean);
    if (s.wheelAt && !s.wheel && s.request && (steerGap(s.request, pose).mm < .005 || now - s.wheelAt > 1500)) s.wheelAt = 0;
    const moving = hasMotion(dirs);
    const neutralHold = !!s.owner && hasHeldMotion();
    if (!moving && !neutralHold && !dirs.act && !s.keys.has(gripKey) && !movedByPointer && !s.wheelAt && (!s.drag || !s.request)) {
      releaseIfIdle();
      return;
    }
    const m = microscope(pose.position);
    if (!m) {
      stop();
      setStatus('The operative image is unavailable.');
      return;
    }
    if (moving || movedByPointer || s.wheel || s.rebase) {
      s.request = steerTarget(s.rebase ? pose : s.request ?? pose, pose, {dragPx: s.dragPx,
        tilt: !!s.drag?.tilt || s.keys.has('ShiftLeft') || s.keys.has('ShiftRight'), wheel: s.wheel,
        planar: dirs.planar, axial: dirs.axial, roll: dirs.roll, seconds}, m.basis, m.mmPerPx, s.pivot);
      s.dragPx = [0, 0];
      s.wheel = 0;
      s.rebase = false;
    }
    if (s.request && now - s.ghostAt >= 33) {
      s.ghostAt = now;
      setRequested(s.request);
      const gap = steerGap(s.request, pose);
      c.setLivePose(gap.mm >= .001 || gap.deg >= .01 ? s.request : null);
    }
    publish(now, force);
  }

  function tick(now: number) {
    const s = live.current;
    s.frame = requestAnimationFrame(tick);
    const seconds = s.last ? Math.min(.05, (now - s.last) / 1000) : 0;
    s.last = now;
    updateInput(now, seconds);
  }

  function togglePivot() {
    const s = live.current, pose = accepted();
    s.pivot = s.pivot || !pose ? null : defaultPivot(pose);
    s.gesture++;
    s.rebase = true;
    setPivot(s.pivot);
  }

  function recordDrag(drag: Drag, x: number, y: number, tilt: boolean) {
    const s = live.current;
    const dx = x - drag.x, dy = y - drag.y;
    drag.x = x;
    drag.y = y;
    drag.tilt = tilt;
    if (!dx && !dy) return;
    if (dx * drag.lastDelta[0] + dy * drag.lastDelta[1] < 0) {
      s.rebase = true;
      s.dragPx = [0, 0];
    }
    drag.lastDelta = [dx, dy];
    s.dragPx[0] += dx;
    s.dragPx[1] += dy;
    s.gesture++;
  }

  useEffect(() => {
    if (!engaged || !available || !pad.current) return;
    const s = live.current, element = pad.current;
    element.focus({preventScroll: true});
    s.last = 0;
    s.frame = requestAnimationFrame(tick);
    const blur = () => stop();
    const visibility = () => { if (document.hidden) stop(); };
    const wheel = (event: WheelEvent) => {
      if (!event.deltaY || event.ctrlKey || event.metaKey) return;
      if (latest.current.blocked && latest.current.c.pendingCommand !== 'liveLoop') return;
      event.preventDefault();
      element.focus({preventScroll: true});
      const direction = -Math.sign(event.deltaY);
      if (s.wheelAt && s.wheelDirection !== direction) {
        s.rebase = true;
        s.wheel = 0;
      }
      s.wheel += direction;
      s.wheelDirection = direction;
      s.wheelAt = performance.now();
      s.gesture++;
    };
    element.addEventListener('wheel', wheel, {passive: false});
    window.addEventListener('blur', blur);
    document.addEventListener('visibilitychange', visibility);
    return () => {
      cancelAnimationFrame(s.frame);
      element.removeEventListener('wheel', wheel);
      window.removeEventListener('blur', blur);
      document.removeEventListener('visibilitychange', visibility);
      const owner = s.owner;
      s.owner = null;
      owner?.controller.abort();
      clearInput();
    };
  }, [engaged, available]);

  if (!available || !slot) return null;
  const s = live.current;
  const gap = requested ? steerGap(requested, poseOf(slot)) : null;
  const outcome = c.result?.outcome;
  const engineStop = outcome?.reason ? outcome.reason : null;
  const gripRunning = s.owner?.kind === 'grip';
  const heldCellCount = view?.holds?.[c.slot]?.cells.length ?? 0;
  return <section aria-label="Live manipulation" className="live-manipulation" data-steer-engaged={engaged ? 'on' : 'off'}
    data-steer-running={s.owner ? 'on' : 'off'} data-steer-request={requested ? JSON.stringify(requested) : ''} data-steer-pivot={pivot ? JSON.stringify(pivot) : ''}
    data-steer-grip={gripRunning ? slot.active ? 'active' : 'requested' : 'off'}>
    <div className="practice-mode">
      <button type="button" aria-pressed={engaged} disabled={(blocked || slot.active) && !engaged}
        onClick={() => { if (engaged) stop(); else c.cancel(); setEngaged(!engaged); }}>
        {engaged ? 'Put down instrument' : 'Take instrument'}
      </button>
      <label className="surgical-note"><input type="checkbox" aria-label="Pivot behind the tip" checked={!!pivot}
        disabled={!engaged} onChange={togglePivot}/> Pivot</label>
    </div>
    {slot.active && !gripRunning && <p className="surgical-warning">Deactivate the selected instrument before steering.</p>}
    <div ref={pad} aria-label="Manipulation pad" aria-describedby="manipulation-pad-help" role="application" tabIndex={engaged ? 0 : -1}
      className={'practice-jog live-manipulation-pad' + (engaged ? '' : ' is-idle')}
      onBlur={stop}
      onKeyDown={e => {
        if (!engaged || e.metaKey || e.ctrlKey || e.altKey) return;
        if (e.code === 'Escape') {
          e.preventDefault();
          e.stopPropagation();
          stop();
          return;
        }
        if (e.code === 'KeyP') {
          e.preventDefault();
          if (!e.repeat) togglePivot();
          return;
        }
        if (e.code === gripKey && canGrip) {
          e.preventDefault();
          e.stopPropagation();
          if (e.repeat || s.keys.has(gripKey) || (slot.active && !gripRunning)) return;
          const vacuum = params.aspiration ?? slot.parameters.aspiration ?? aspirationParameterSpecs(view, slot.instrument).aspiration?.default ?? 0;
          if (!(vacuum > 0)) { setStatus('Set a positive suction vacuum to grip tissue.'); return; }
          s.keys.add(gripKey);
          s.gesture++;
          if (s.owner?.kind === 'steer') release();
          else publish(performance.now(), true);
          s.rebase = true;
          return;
        }
        if (!steerKeys.has(e.code) && !e.code.startsWith('Shift')) return;
        e.preventDefault();
        e.stopPropagation();
        if (e.repeat || s.keys.has(e.code)) return;
        s.keys.add(e.code);
        s.gesture++;
        if (e.code === 'Space' && s.owner) publish(performance.now(), true);
        else s.rebase = true;
      }}
      onKeyUp={e => {
        if (s.drag && e.code.startsWith('Shift')) s.drag.tilt = e.shiftKey;
        if (!s.keys.delete(e.code)) return;
        e.preventDefault();
        e.stopPropagation();
        if (e.code === gripKey) { stop(); return; }
        s.gesture++;
        releaseIfIdle();
        if (e.code === 'Space' && s.owner && (s.drag || hasHeldMotion() || s.wheelAt)) publish(performance.now(), true);
        else if (e.code !== 'Space') s.rebase = true;
      }}
      onPointerDown={e => {
        if (!engaged || e.button !== 0 || !e.isPrimary || (blocked && c.pendingCommand !== 'liveLoop')) return;
        e.currentTarget.focus({preventScroll: true});
        e.currentTarget.setPointerCapture(e.pointerId);
        s.drag = {id: e.pointerId, x: e.clientX, y: e.clientY, tilt: e.shiftKey, lastDelta: [0, 0]};
      }}
      onPointerMove={e => {
        const drag = s.drag;
        if (!drag || drag.id !== e.pointerId) return;
        if (!(e.buttons & 1)) { s.drag = null; releaseIfIdle(); return; }
        recordDrag(drag, e.clientX, e.clientY, e.shiftKey);
      }}
      onPointerUp={e => {
        const drag = s.drag;
        if (!drag || drag.id !== e.pointerId) return;
        recordDrag(drag, e.clientX, e.clientY, e.shiftKey);
        // Deliver the last drag delta before sending release. The engine may already have sampled its final quantum.
        if (s.dragPx.some(Boolean)) updateInput(performance.now(), 0, true);
        s.drag = null;
        s.dragPx = [0, 0];
        releaseIfIdle();
      }}
      onLostPointerCapture={e => { if (s.drag?.id === e.pointerId) stop(); }}
      onPointerCancel={stop}>
      <strong>{engaged ? 'Drag to move the tip in the image' : 'Take the instrument to steer it'}</strong>
      <span id="manipulation-pad-help">Arrows or drag move · Shift tilts · W / S or wheel advance and withdraw · Q / E roll · hold Space to apply · P toggles pivot · Escape stops</span>
      {canGrip && <span>Hold G for suction grip · release G to turn off vacuum</span>}
    </div>
    {gripRunning && slot.active && <p className="practice-pose">{heldCellCount ? `Tissue held · ${heldCellCount} source cell${heldCellCount === 1 ? '' : 's'}` : 'Grip vacuum active · awaiting tissue contact'}</p>}
    {requested && <p className="practice-pose">Requested tip {coordinates(requested.position)} mm RAS · gap {amount(gap!.mm, 2)} mm, {amount(gap!.deg, 1)}°
      {active.act && !gripRunning && ' · Apply held'}</p>}
    {pivot && <p className="practice-pose">Pivot {coordinates(pivot)} mm RAS</p>}
    {engineStop && engineStop !== status && <p className="surgical-warning">{engineStop}</p>}
    {status && <p role="status" className="practice-hold-status">{gripRunning && slot.active && s.keys.has(gripKey) ? 'Suction grip engaged' : status}</p>}
  </section>;
}
