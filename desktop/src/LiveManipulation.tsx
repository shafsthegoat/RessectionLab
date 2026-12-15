import {useEffect, useRef, useState} from 'react';
import {bindSteeringInterrupts, completedDragIsCurrent, defaultPivot, heldDirections, heldVelocity, leash, microscopeBasis, millimetresPerPixel, planarEndpointIsCurrent, steerGap, steerIntent, steerKeys, steerLimits, steerTarget} from './live-manipulation';
import type {CompletedDrag, PlanarEndpointBinding} from './live-manipulation';
import {liveManipulationMaxSeconds, liveLoopQuantumSeconds} from './surgical-live-loop';
import type {SurgicalPose} from './surgical-types';
import type {SurgicalController} from './use-surgical';
import {amount} from './SurgicalOutcomeSummary';
import {aspirationParameterSpecs, suctionGripAvailable} from './cusa-research';
import {episodeOutcomeText} from './surgical-episode';
import type {EpisodeSlot} from './surgical-episode';
import {followLine, lineCaptured, lineLimits, lineSteering, projectOnLine} from './sandbox-line.ts';
import {extractGoal,gripLimits,gripNear,handKeys,handKeysText,heldWhat,takeGoal} from './sandbox';

type Drag = {surface: HTMLElement; id: number; x: number; y: number; tilt: boolean; lastDelta: [number, number]};
type PlanarEndpoint = PlanarEndpointBinding & {surface: HTMLElement; id: number; origin: [number, number]; sample: [number, number] | null};
type InputOwner = {controller: AbortController; kind: 'steer' | 'grip'; finishing: boolean; gripReleaseContext?: string};
const gripKey = 'KeyG';
const extractKey = 'KeyX';
const gripRenewalMs = 250;
const completedDragWindowMs = 750;
const endpointDeliveryWindowMs = 120;
const endpointMaxPixels = 72;
const coordinates = (point: number[]) => point.map(n => amount(n, 2)).join(', ');
const steeringContext = ({result, view, slot}: SurgicalController) =>
  JSON.stringify([result?.caseHash, result?.branchId, view?.scene?.sceneId, slot]);
const poseOf = (slot: {position: number[]; quaternion: number[]}): SurgicalPose =>
  ({position: [...slot.position] as SurgicalPose['position'], quaternion: [...slot.quaternion] as SurgicalPose['quaternion']});

function microscope(projectionJson: string | undefined, tip: number[]) {
  if (!projectionJson) return null;
  const projection = JSON.parse(projectionJson);
  const basis = microscopeBasis(projection);
  if (!basis) return null;
  const mmPerPx = millimetresPerPixel(basis, tip, projection.verticalFovDeg, projection.heightPx) ||
    millimetresPerPixel(basis, projection.target, projection.verticalFovDeg, projection.heightPx);
  return mmPerPx > 0 ? {basis, mmPerPx} : null;
}

/** `armed` (Sandbox Operate mode): the selected hand's instrument is taken whenever it is true and put down when it is
 * false, with no Take button. Without it the operator takes and puts down the instrument (Rehearse). */
export function LiveManipulation({c, blocked, params, armed}: {c: SurgicalController; blocked: boolean; params: Record<string, number>; armed?: boolean}) {
  const [taken, setEngaged] = useState(false);
  const engaged = armed ?? taken;
  const [pivot, setPivot] = useState<number[] | null>(null);
  const [requested, setRequested] = useState<SurgicalPose | null>(null);
  const [status, setStatus] = useState('');
  const pad = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLElement | null>(null);
  const live = useRef({request: null as SurgicalPose | null, ghost: null as SurgicalPose | null, pivot: null as number[] | null, keys: new Set<string>(),
    drag: null as Drag | null, dragPx: [0, 0] as [number, number], wheel: 0, wheelAt: 0, wheelDirection: 0,
    owner: null as InputOwner | null, completedDrag: null as CompletedDrag | null, planarEndpoint: null as PlanarEndpoint | null,
    dwellAfter: 0, stroke: null as {controller: AbortController; target?: SurgicalPose} | null,
    velocity: null as [number, number, number] | null, gesture: 0, inputAt: undefined as number|undefined, rebase: false, lineDepth: null as number | null, sent: '', sentAt: 0, ghostAt: 0, last: 0, frame: 0});
  const view = c.view, slot = view?.slots[c.slot];
  // Revision 2: the gesture loops of the sidecar; revision 3: goals of the persistent episode (use-surgical routes them).
  const available = (!!c.liveLoopAvailable && view?.steppingModelV1?.revision === 2) ||
    (!!c.episodeAvailable && view?.steppingModelV1?.revision === 3);
  const canGrip = suctionGripAvailable(view, c.slot);
  // Sandbox only (`armed` is set): the keys of the selected tool come from the catalogue (sandbox.ts handKeys). G takes and
  // releases a retained hold (retractor hold, grasp) and X extracts; Frazier suction keeps its held-key grip.
  const keys = armed === undefined ? null : handKeys(view?.catalog.find(t => t.id === slot?.instrument), canGrip);
  const latest = useRef({c, blocked, params, canGrip, keys});
  latest.current = {c, blocked, params, canGrip, keys};
  const active = heldDirections(live.current.keys);
  const hasMotion = (directions: ReturnType<typeof heldDirections>) =>
    directions.axial !== 0 || directions.planar.some(Boolean) || (directions.roll !== 0 && !live.current.pivot);
  const hasHeldMotion = () => [...live.current.keys].some(key => steerKeys.has(key) &&
    key !== 'Space' && (!live.current.pivot || (key !== 'KeyQ' && key !== 'KeyE')));

  /** Tells the operative viewer a manipulation is held, so it renders every display refresh until it ends. */
  function signalActivity(held: boolean) {
    field.current?.dispatchEvent(new CustomEvent('operative-live-activity', {detail: {held}}));
  }

  function accepted() {
    const {c} = latest.current;
    // In an episode the newest engine pose (POSE frames) is newer than the installed view's.
    const hand = c.episodeHand(c.slot) ?? c.view?.slots[c.slot];
    return hand ? poseOf(hand) : null;
  }

  function clearRequest() {
    const s = live.current;
    s.request = null;
    s.velocity = null;
    s.lineDepth = null;
    if (!s.ghost) return;
    s.ghost = null;
    setRequested(null);
    latest.current.c.setLivePose(null);
  }

  function endStroke() {
    const s = live.current;
    s.stroke?.controller.abort();
    s.stroke = null;
  }

  // Query once per press. Cancel any old feed before reading the world. A late answer cannot
  // move a hand after release, a new direction, a pause or a change of hand.
  async function beginStroke() {
    const s = live.current, {c, params} = latest.current;
    endStroke();
    const controller = new AbortController();
    s.stroke = {controller};
    clearRequest();
    if (s.owner) c.liveInput(steerIntent(c.slot, null, null, false, {}), s.owner.controller.signal, s.inputAt);
    const settings = c.action('apply', params, liveLoopQuantumSeconds).parameters ?? {};
    const result = await c.sandbox.cuttingStroke(c.slot as EpisodeSlot, settings, controller.signal);
    if (s.stroke?.controller !== controller || !s.keys.has('Space') || latest.current.c.slot !== c.slot) return;
    if (!result) return;
    const travel = s.keys.has('KeyW') ? result.travelMm : Math.min(result.travelMm, result.firstMm + .25);
    const position = result.start.map((v,i) => v + travel * result.axis[i]) as SurgicalPose['position'];
    s.stroke.target = {position, quaternion: result.quaternion};
    updateInput(performance.now(), 0, true);
  }

  function clearInput(keepMotionKeys = false) {
    const s = live.current;
    const drag = s.drag;
    endStroke();
    if (!keepMotionKeys) s.keys.clear();
    s.completedDrag = null;
    s.planarEndpoint = null;
    s.drag = null;
    s.dragPx = [0, 0];
    s.wheel = 0;
    s.wheelAt = 0;
    s.wheelDirection = 0;
    s.rebase = false;
    if (drag?.surface.hasPointerCapture(drag.id)) drag.surface.releasePointerCapture(drag.id);
    clearRequest();
  }

  function release() {
    const owner = live.current.owner?.controller;
    if (owner && !owner.signal.aborted) {
      const {c} = latest.current;
      if (c.view?.steppingModelV1?.revision === 3) c.liveInput(null, owner.signal, live.current.inputAt);
      owner.abort();
      setStatus('Stopping…');
    }
    clearRequest();
  }

  function stop() {
    if (live.current.owner) delete live.current.owner.gripReleaseContext;
    clearInput();
    release();
  }

  function publish(now: number, force = false, finish = false) {
    const s = live.current, {c, params, canGrip, keys} = latest.current;
    const dirs = heldDirections(s.keys);
    if (s.owner?.controller.signal.aborted || s.owner?.finishing) return;
    if (s.stroke && !s.stroke.target) return;
    if (!force && now < s.dwellAfter && !s.request && dirs.act) return;
    const grip = canGrip && s.keys.has(gripKey);
    const kind = grip ? 'grip' : 'steer';
    const apply = !grip && dirs.act;
    if (finish && (!s.request || grip || apply)) return;
    const vacuum = grip ? params.aspiration ?? c.view?.slots[c.slot]?.parameters.aspiration ??
      aspirationParameterSpecs(c.view,'frazier_suction').aspiration?.default : undefined;
    // Sandbox: a held Space closes the jaws, electrodes or blades of the tools that act closed (sandbox.ts handKeys).
    const parameters = c.action(grip ? 'activate' : apply ? 'apply' : 'move',
      vacuum===undefined ? apply && keys ? {...params,...keys.closing} : params : {...params,aspiration:vacuum},liveLoopQuantumSeconds).parameters ?? {};
    // On the planned line the blade turns slowly (it turns to the line's tangent while shallow): sandbox-line.ts lineLimits.rollDegPerSecond.
    const here = accepted(), onLine = !!c.sandbox.incisionLine && c.view?.slots[c.slot]?.instrument === 'scalpel' && !!here &&
      !!lineCaptured(c.sandbox.incisionLine, here.position, lineSteering.free);
    const intent = steerIntent(c.slot, s.request, s.pivot, apply, parameters, s.gesture, kind, onLine ? lineLimits.rollDegPerSecond : undefined);
    if (s.velocity) {
      intent.velocityMmPerSecond = s.velocity;
      delete intent.target;
    }
    if (finish) intent.finishGesture = true;
    const key = JSON.stringify(intent);
    if (s.owner) {
      const due = (key !== s.sent && (force || now - s.sentAt >= 16)) || (grip && now - s.sentAt >= gripRenewalMs);
      if (s.owner.kind === kind && due && c.liveInput(intent, s.owner.controller.signal,s.inputAt)) {
        s.owner.finishing = finish;
        s.sent = key;
        s.sentAt = now;
      }
      return;
    }
    if (latest.current.blocked || c.pending || (!s.request && !apply && !grip)) return;
    const owner: InputOwner = {controller: new AbortController(), kind, finishing: finish};
    s.owner = owner;
    signalActivity(true);
    s.sent = key;
    s.sentAt = now;
    setStatus(grip ? 'Requesting suction grip…' : 'Manipulating');
    void c.runLiveLoop(intent, c.result ?? undefined, {maxSeconds: liveManipulationMaxSeconds, signal: owner.controller.signal,inputAt:s.inputAt}).then(summary => {
      if (s.owner !== owner) return;
      s.owner = null;
      s.sent = '';
      signalActivity(false);
      const episode=c.view?.steppingModelV1?.revision===3;
      // Inputs pressed after a release belong to the next gesture. An engine or transport stop requires fresh input.
      if (grip) {
        // G-up cleared the previous gesture. A direction pressed since then
        // belongs to the next neutral move only while the operator still holds it.
        const keepMotionKeys = owner.gripReleaseContext === steeringContext(latest.current.c) &&
          summary?.reason === 'Hold released.' && summary.gripNeutralized === true &&
          (episode||summary.display?.status === 'acknowledged') && !s.drag && !s.wheelAt &&
          [...s.keys].every(key => steerKeys.has(key) && key !== 'Space');
        clearInput(keepMotionKeys);
      } else if (summary?.reason !== 'Hold released.' || (!owner.finishing && !owner.controller.signal.aborted)) clearInput();
      const reason = summary?.outcome?.reason ?? (summary?.reason === 'Idle.' ? summary.idle?.at(-1)?.reason : summary?.reason);
      const released=grip?'Grip released.':episode?'Steering input released.':'Stopped.';
      setStatus(!summary ? 'Live manipulation unavailable.' : summary.gripNeutralized === false ? 'Grip release failed.' :
        !reason || reason === 'Hold released.' ? released : reason);
    });
  }

  function hasContinuousInput() {
    const s = live.current;
    return !!s.wheelAt || s.keys.has('Space') || s.keys.has(gripKey) || hasHeldMotion();
  }

  function releaseIfIdle() {
    if (!live.current.drag && !hasContinuousInput()) release();
  }

  function finishMotion(now: number) {
    const s = live.current;
    s.gesture++;
    if (s.drag || s.wheelAt || hasMotion(heldDirections(s.keys))) {
      s.rebase = true;
      updateInput(now, 1 / 60, true);
      return;
    }
    // Space and G may remain held. Pin the next quantum to the current engine pose,
    // which can already be farther along than the last displayed pose.
    clearRequest();
    releaseIfIdle();
    const {c} = latest.current;
    if (s.owner && c.sandbox.native && s.keys.has('Space')) {
      // Stop feeding immediately. A frame can fall between W-up and the start of
      // a lateral sweep (or S-up and Space-up). Only start a stationary dwell
      // when Space remains held for a tick. Any new direction takes effect at once.
      c.liveInput(steerIntent(c.slot, null, null, false, {}), s.owner.controller.signal, s.inputAt);
      s.dwellAfter = now + 25;
    } else if (s.owner) publish(now, true);
  }

  function updateInput(now: number, seconds: number, force = false, finish = false) {
    const s = live.current, {c, blocked} = latest.current;
    if (s.owner?.controller.signal.aborted || s.owner?.finishing ||
      (blocked && (!s.owner || c.pendingCommand !== 'liveLoop'))) return;
    const pose = accepted();
    if (!pose) return;
    const dirs = heldDirections(s.keys);
    const movedByPointer = s.dragPx.some(Boolean);
    if (s.stroke) {
      if (movedByPointer || s.wheel || dirs.planar.some(Boolean) || dirs.roll || dirs.axial < 0) {
        endStroke();
        s.rebase = true;
      } else {
        if (!s.stroke.target) return;
        const gap = steerGap(s.stroke.target, pose);
        s.request = gap.mm < .001 && gap.deg < .01 ? null : s.stroke.target;
        publish(now, force);
        return;
      }
    }
    if (s.wheelAt && !s.wheel && s.request && (steerGap(s.request, pose).mm < .005 || now - s.wheelAt > 1500)) {
      s.wheelAt = 0;
      if (!s.drag && !hasMotion(dirs)) {
        finishMotion(now);
        return;
      }
    }
    const moving = hasMotion(dirs);
    const neutralHold = !!s.owner && hasHeldMotion();
    if (!moving && !neutralHold && !dirs.act && !s.keys.has(gripKey) && !movedByPointer && !s.wheelAt && (!s.drag || !s.request)) {
      releaseIfIdle();
      return;
    }
    if (moving || movedByPointer || s.wheel || s.rebase) {
      const m = microscope(field.current?.dataset.steerProjection, pose.position);
      if (!m) {
        stop();
        setStatus('The operative image is unavailable.');
        return;
      }
      if (moving || movedByPointer || s.wheel) {
        // The native world integrates held translations on its clock. Advancing a pose target on every
        // display frame resends the same key, even when contact prevents the hand reaching it.
        if (c.sandbox.native && moving && !s.drag && !s.wheelAt && !s.pivot && !dirs.roll &&
            !s.keys.has('ShiftLeft') && !s.keys.has('ShiftRight') && !(c.sandbox.incisionLine && c.view?.slots[c.slot]?.instrument === 'scalpel')) {
          if (s.rebase || !s.velocity) s.velocity = heldVelocity(pose, m.basis, dirs);
          s.request = pose;
          s.rebase = false;
          publish(now, force);
          return;
        }
        s.velocity = null;
        s.request = steerTarget(s.rebase ? pose : s.request ?? pose, pose, {dragPx: s.dragPx,
          tilt: !!s.drag?.tilt || s.keys.has('ShiftLeft') || s.keys.has('ShiftRight'), wheel: s.wheel,
          planar: dirs.planar, axial: dirs.axial, roll: dirs.roll, seconds}, m.basis, m.mmPerPx, s.pivot);
        // A scalpel on the planned incision is steered the way a hand follows a marked line (sandbox-line.ts followLine): the request is projected onto the line.
        const line = c.sandbox.incisionLine;
        if (line && !s.pivot && c.view?.slots[c.slot]?.instrument === 'scalpel') {
          // Depth is the hand's own: where it was plus what W, S or the wheel asked for, held within the leash of the accepted depth.
          const here = projectOnLine(line, pose.position).depthMm;
          const asked = (s.lineDepth == null || s.rebase ? here : s.lineDepth) + dirs.axial * steerLimits.speedMmPerSecond * seconds + s.wheel * steerLimits.wheelMmPerNotch;
          const depth = Math.max(here - steerLimits.leashMm, Math.min(here + steerLimits.leashMm, asked));
          const followed = followLine(line, s.request, pose, lineSteering.free, depth, dirs.planar.some(Boolean) || movedByPointer);
          if (followed) { s.request = leash(followed, pose); s.lineDepth = depth; } else s.lineDepth = null;
        } else s.lineDepth = null;
      } else clearRequest();
      s.dragPx = [0, 0];
      s.wheel = 0;
      s.rebase = false;
    }
    if (!finish && s.request && now - s.ghostAt >= 33) {
      s.ghostAt = now;
      const gap = steerGap(s.request, pose);
      const ghost = gap.mm >= .001 || gap.deg >= .01 ? s.request : null;
      const change = ghost && s.ghost ? steerGap(ghost, s.ghost) : null;
      if ((!!ghost !== !!s.ghost) || (change && (change.mm >= .001 || change.deg >= .01))) {
        s.ghost = ghost;
        setRequested(ghost);
        c.setLivePose(ghost);
      }
    }
    publish(now, force, finish);
  }

  function tick(now: number) {
    const s = live.current;
    s.frame = requestAnimationFrame(tick);
    const seconds = s.last ? Math.min(.05, (now - s.last) / 1000) : 0;
    s.last = now;
    continueCompletedDrag(now);
    updateInput(now, seconds);
  }

  function continueCompletedDrag(now: number) {
    const s = live.current, {c, blocked} = latest.current;
    const completed = s.completedDrag;
    if (!completed) return;
    if (s.pivot || s.drag || hasContinuousInput() ||
      !completedDragIsCurrent(completed, steeringContext(c), field.current?.dataset.steerProjection, now)) {
      s.completedDrag = null;
      return;
    }
    if (s.owner || c.pending || blocked) return;
    s.completedDrag = null;
    const pose = accepted();
    const image = pose && microscope(completed.projection, pose.position);
    if (!pose || !image) return;
    // The previous loop and its display admission have ended. Rebase this
    // independent gesture from the accepted pose without inheriting energy or pivot.
    s.request = steerTarget(pose, pose, {dragPx: completed.delta, tilt: completed.tilt}, image.basis, image.mmPerPx, null);
    publish(now, true, true);
    clearRequest();
  }

  function togglePivot() {
    const s = live.current, pose = accepted();
    s.pivot = s.pivot || !pose ? null : defaultPivot(pose);
    finishMotion(performance.now());
    setPivot(s.pivot);
  }

  function recordDrag(drag: Drag, x: number, y: number, tilt: boolean) {
    const s = live.current;
    const dx = x - drag.x, dy = y - drag.y;
    drag.x = x;
    drag.y = y;
    const switched = tilt !== drag.tilt;
    drag.tilt = tilt;
    if (!dx && !dy) return;
    if (switched || dx * drag.lastDelta[0] + dy * drag.lastDelta[1] < 0) {
      s.rebase = true;
      s.dragPx = [0, 0];
    }
    drag.lastDelta = [dx, dy];
    s.dragPx[0] += dx;
    s.dragPx[1] += dy;
    s.gesture++;
  }

  function keyDown(event: KeyboardEvent) {
    if (event.target === event.currentTarget) lineSteering.free = event.altKey;
    if (event.target !== event.currentTarget || event.metaKey || event.ctrlKey || event.altKey) return;
    const s = live.current, {c, params, canGrip, keys} = latest.current;
    const slot = c.view?.slots[c.slot];
    const retained = !!keys?.take && !keys.take.momentary;
    if (!slot || !(steerKeys.has(event.code) || event.code.startsWith('Shift') ||
      event.code === 'Escape' || event.code === 'KeyP' || (event.code === gripKey && (canGrip || retained)) ||
      (event.code === extractKey && !!keys?.extract))) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    s.planarEndpoint = null;
    if (event.code === 'Escape') { s.inputAt=event.timeStamp;stop(); return; }
    if ((event.code === gripKey && retained) || event.code === extractKey) {
      // A retained hold is a discrete goal of the hand (not a held gesture): G takes it, G again releases it, X extracts.
      if (event.repeat) return;
      const hands = c.view?.episodeDisplay?.hands[c.slot], held = (!!hands && (hands.held || hands.grip)) || !!(heldWhat(c.view, c.slot));
      const name = c.slot as EpisodeSlot;
      const grasp = slot.parameters?.jawOpeningMm ?? params.jawOpeningMm;
      // Over the grip of an exposure body (the dural flap) the closing stroke aims at the grip, as the engine test does; elsewhere it is the plain stroke.
      const tool = c.view?.catalog.find(t => t.id === slot.instrument), what = heldWhat(c.view, c.slot);
      const grip = event.code === gripKey ? gripNear(c.view, slot.position, tool?.effect, gripLimits.reachMm) : null;
      if (event.code === gripKey && grip && !held && keys!.take?.type === 'grasp') {
        // The grip of a flap: the open jaws are carried onto it, then closed (use-surgical graspAtGrip).
        void c.sandbox.graspAtGrip(name, grip, {...(grasp === undefined ? {} : {jawOpeningMm: grasp}), ...keys!.closing});
        return;
      }
      const goal = event.code === gripKey ? takeGoal(keys!, name, held, grasp === undefined ? {} : {jawOpeningMm: grasp},
        {position: slot.position, quaternion: slot.quaternion}, grip) : extractGoal(keys!, name, held, what);
      if (goal) c.runEpisodeControl(goal, event.timeStamp);
      else if (event.code === extractKey) setStatus(held && what && what !== 'tissue' ? `X extracts only tissue held by forceps; ${what} is released with G.` : 'Grasp tissue first (G), then X extracts it.');
      return;
    }
    if (event.repeat || s.keys.has(event.code)) return;
    s.completedDrag = null;
    if (event.code === 'KeyP') { togglePivot(); return; }
    s.inputAt=event.timeStamp;
    if (event.code === gripKey) {
      if (slot.active) return;
      const vacuum = params.aspiration ?? slot.parameters.aspiration ?? aspirationParameterSpecs(c.view, slot.instrument).aspiration?.default ?? 0;
      if (!(vacuum > 0)) { setStatus('Set a positive suction vacuum to grip tissue.'); return; }
      s.keys.add(gripKey);
      s.gesture++;
      clearRequest();
      if (s.owner?.kind === 'steer') release();
      else publish(performance.now(), true);
      return;
    }
    s.keys.add(event.code);
    s.gesture++;
    if (c.sandbox.native && slot.instrument === 'cusa' && !s.pivot && s.keys.has('Space') &&
        (event.code === 'Space' || event.code === 'KeyW') && !s.drag && !s.wheelAt &&
        [...s.keys].every(k => k === 'Space' || k === 'KeyW')) {
      void beginStroke();
      return;
    }
    if (event.code === 'Space') {
      publish(performance.now(), true);
      return;
    }
    if (s.drag && event.code.startsWith('Shift')) s.drag.tilt = true;
    s.rebase = true;
    updateInput(performance.now(), 1 / 60, true);
  }

  function keyUp(event: KeyboardEvent) {
    const s = live.current;
    if (event.target === event.currentTarget) lineSteering.free = event.altKey;
    if (event.target !== event.currentTarget || !s.keys.delete(event.code)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    s.inputAt=event.timeStamp;
    if (event.code === gripKey) {
      const releasing = s.owner?.kind === 'grip' && !s.owner.controller.signal.aborted ? s.owner : null;
      stop();
      if (releasing) releasing.gripReleaseContext = steeringContext(latest.current.c);
      return;
    }
    if (s.drag && event.code.startsWith('Shift')) s.drag.tilt = event.shiftKey;
    if (s.stroke && event.code === 'Space') {
      endStroke();
      clearRequest();
      s.rebase = true;
      releaseIfIdle();
      return;
    }
    if (s.stroke && event.code === 'KeyW' && s.stroke.target) endStroke();
    if (event.code !== 'Space') { finishMotion(performance.now()); return; }
    s.gesture++;
    releaseIfIdle();
    if (s.owner) publish(performance.now(), true);
  }

  useEffect(() => {
    if (!engaged || !available || !pad.current) return;
    const s = live.current, element = pad.current;
    const viewport = document.querySelector<HTMLElement>('[data-accepted-tools][data-steer-projection]');
    field.current = viewport;
    const oldTabIndex = viewport?.getAttribute('tabindex') ?? null;
    const oldLabel = viewport?.getAttribute('aria-label') ?? null;
    const oldDescription = viewport?.getAttribute('aria-describedby') ?? null;
    if (viewport) {
      viewport.tabIndex = 0;
      viewport.setAttribute('aria-label', 'Operative instrument controls. Primary drag moves the tip. Shift tilts. Q and E roll. Wheel changes depth. Right-drag pans the camera. Shift with right-drag orbits the camera.');
      viewport.setAttribute('aria-describedby', [oldDescription, 'manipulation-pad-help'].filter(Boolean).join(' '));
      viewport.dataset.operativeSteering = '';
    }
    const surfaces = viewport ? [element, viewport] : [element];
    element.focus({preventScroll: true});
    s.last = 0;
    s.frame = requestAnimationFrame(tick);
    const directlyOnSurface = (event: Event) => event.currentTarget === element ||
      event.target === viewport || (event.target instanceof HTMLCanvasElement && viewport?.contains(event.target));
    const endpointIsIdle = () => {
      const {c, blocked} = latest.current;
      return !blocked && !c.pending && c.view?.slots[c.slot]?.active === false &&
        !s.owner && !s.request && !s.completedDrag && !s.pivot && !s.keys.size && !s.wheelAt;
    };
    const endpointMatches = (press: PlanarEndpoint, event: PointerEvent) => {
      const {c} = latest.current;
      return event.currentTarget === press.surface && directlyOnSurface(event) && event.pointerId === press.id && endpointIsIdle() &&
        planarEndpointIsCurrent(press, event, {now: performance.now(), context: steeringContext(c),
          stateId: c.view?.stateId, projection: viewport?.dataset.steerProjection});
    };
    const withinEndpoint = (press: PlanarEndpoint, event: PointerEvent) => {
      const {left, right, top, bottom} = press.surface.getBoundingClientRect();
      const {clientX:x, clientY:y} = event;
      return x >= left && x < right && y >= top && y < bottom &&
        Math.hypot(x - press.origin[0], y - press.origin[1]) <= endpointMaxPixels;
    };
    const wheel = (event: WheelEvent) => {
      if (!event.deltaY || event.ctrlKey || event.metaKey || !directlyOnSurface(event) || (event.buttons & 2)) return;
      if (latest.current.blocked && latest.current.c.pendingCommand !== 'liveLoop') return;
      event.preventDefault();
      event.stopImmediatePropagation();
      s.completedDrag = null;
      s.planarEndpoint = null;
      (event.currentTarget as HTMLElement).focus({preventScroll: true});
      const direction = -Math.sign(event.deltaY);
      if (s.wheelAt && s.wheelDirection !== direction) {
        s.rebase = true;
        s.wheel = 0;
      }
      const pixels = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 120 : 1);
      s.wheel += event.currentTarget === element ? direction : direction * Math.min(1, Math.abs(pixels) / 100);
      s.wheelDirection = direction;
      s.wheelAt = performance.now();
      s.inputAt=event.timeStamp;
      s.gesture++;
      if (s.rebase || s.wheelAt - s.sentAt >= 16) updateInput(s.wheelAt, 0, s.rebase);
    };
    const pointerDown = (event: PointerEvent) => {
      if (event.button !== 0 || !event.isPrimary || !directlyOnSurface(event)) return;
      // OrbitControls also listens on the pane. Claim the primary gesture in
      // capture phase while steering is armed. The other mouse buttons stay with the camera.
      event.preventDefault();
      event.stopImmediatePropagation();
      if ((latest.current.blocked && latest.current.c.pendingCommand !== 'liveLoop') || s.drag) return;
      s.completedDrag = null;
      const surface = event.currentTarget as HTMLElement;
      surface.focus({preventScroll: true});
      surface.setPointerCapture(event.pointerId);
      if (!surface.hasPointerCapture(event.pointerId)) return;
      s.drag = {surface, id: event.pointerId, x: event.clientX, y: event.clientY, tilt: event.shiftKey, lastDelta: [0, 0]};
      const {c} = latest.current;
      const projection = viewport?.dataset.steerProjection;
      if (projection && c.view?.stateId && event.isTrusted && event.pointerType === 'mouse' && event.buttons === 1 &&
        !event.shiftKey && !event.ctrlKey && !event.metaKey && !event.altKey && endpointIsIdle()) {
        s.planarEndpoint = {surface, id: event.pointerId, origin: [event.clientX, event.clientY], sample: null,
          stamp: event.timeStamp, expiresAt: performance.now() + endpointDeliveryWindowMs,
          context: steeringContext(c), stateId: c.view.stateId, projection};
      }
    };
    const pointerMove = (event: PointerEvent) => {
      const drag = s.drag;
      const endpoint = s.planarEndpoint;
      if (endpoint?.id === event.pointerId) {
        s.planarEndpoint = null;
        if (endpointMatches(endpoint, event)) {
          // Some native senders deliver the release burst before capture takes
          // effect. Unpressed moves never drive the tool or keep energy on.
          stop();
          s.planarEndpoint = {...endpoint, sample: [event.clientX, event.clientY]};
          return;
        }
      }
      if (!drag || drag.id !== event.pointerId) return;
      s.inputAt=event.timeStamp;
      if (!(event.buttons & 1)) { stop(); return; }
      recordDrag(drag, event.clientX, event.clientY, event.shiftKey);
      const now = performance.now();
      if (s.rebase || now - s.sentAt >= 16) updateInput(now, 0, s.rebase);
    };
    const pointerUp = (event: PointerEvent) => {
      const drag = s.drag;
      s.inputAt=event.timeStamp;
      const now = performance.now();
      const endpoint = s.planarEndpoint;
      s.planarEndpoint = null;
      if (!drag && endpoint?.sample && event.button === 0 && endpointMatches(endpoint, event) &&
        event.clientX === endpoint.sample[0] && event.clientY === endpoint.sample[1]) {
        const dx = event.clientX - endpoint.origin[0], dy = event.clientY - endpoint.origin[1];
        const pose = accepted(), image = pose && microscope(endpoint.projection, pose.position);
        if (pose && image && (dx || dy)) {
          s.gesture++;
          s.request = steerTarget(pose, pose, {dragPx: [dx, dy]}, image.basis, image.mmPerPx, null);
          publish(now, true, true);
          clearRequest();
        }
        return;
      }
      if (drag?.id !== event.pointerId || drag.surface !== event.currentTarget) return;
      const complete = !hasContinuousInput();
      if (complete) {
        // A normal positional release may finish its last unsampled target once.
        // Any cancellation uses stop() and sends no further target.
        recordDrag(drag, event.clientX, event.clientY, event.shiftKey);
        const projection = viewport?.dataset.steerProjection;
        if (s.owner?.finishing && !s.owner.controller.signal.aborted && !s.pivot && projection && s.dragPx.some(Boolean)) {
          s.completedDrag = {delta: s.dragPx, tilt: drag.tilt, projection, context: steeringContext(latest.current.c),
            expiresAt: now + completedDragWindowMs};
        } else updateInput(now, 0, true, true);
      }
      s.drag = null;
      s.dragPx = [0, 0];
      s.rebase = false;
      if (!complete) finishMotion(now);
      else if (s.owner?.finishing) clearRequest();
      else release();
    };
    const cancelEndpoint = () => { s.planarEndpoint = null; };
    const checkEndpointExcursion = (event: PointerEvent) => {
      const endpoint = s.planarEndpoint;
      if (endpoint && (!(event.target instanceof Node) || !endpoint.surface.contains(event.target) ||
        !withinEndpoint(endpoint, event))) cancelEndpoint();
    };
    const doubleClick = (event: MouseEvent) => { if (directlyOnSurface(event)) event.stopImmediatePropagation(); };
    const listen = new AbortController();
    const options = {capture: true, signal: listen.signal};
    for (const surface of surfaces) {
      surface.addEventListener('wheel', wheel, {...options, passive: false});
      surface.addEventListener('pointerdown', pointerDown, options);
      surface.addEventListener('pointermove', pointerMove, options);
      surface.addEventListener('pointerup', pointerUp, options);
      surface.addEventListener('gotpointercapture', cancelEndpoint, options);
      surface.addEventListener('keydown', keyDown, options);
      surface.addEventListener('keyup', keyUp, options);
      surface.addEventListener('dblclick', doubleClick, options);
    }
    window.addEventListener('pointerdown', cancelEndpoint, options);
    window.addEventListener('pointermove', checkEndpointExcursion, options);
    bindSteeringInterrupts({surfaces, window, document, signal: listen.signal, stop, activePointer: () => s.drag?.id ?? null,
      pointerEnded: id => { if (s.planarEndpoint?.id === id) s.planarEndpoint = null; }});
    return () => {
      cancelAnimationFrame(s.frame);
      listen.abort();
      if (viewport) {
        if (oldTabIndex === null) viewport.removeAttribute('tabindex');
        else viewport.setAttribute('tabindex', oldTabIndex);
        if (oldLabel === null) viewport.removeAttribute('aria-label');
        else viewport.setAttribute('aria-label', oldLabel);
        if (oldDescription === null) viewport.removeAttribute('aria-describedby');
        else viewport.setAttribute('aria-describedby', oldDescription);
        delete viewport.dataset.operativeSteering;
      }
      signalActivity(false);
      field.current = null;
      const owner = s.owner;
      s.owner = null;
      owner?.controller.abort();
      clearInput();
    };
  }, [engaged, available]);

  if (!available || !slot) return null;
  const s = live.current;
  const gap = requested ? steerGap(requested, poseOf(slot)) : null;
  const atRequestLimit = !!gap && (gap.mm >= steerLimits.leashMm - .005 || gap.deg >= steerLimits.leashDeg - .05);
  const outcome = c.result?.outcome;
  const engineStop = outcome?.reason ? outcome.reason : null;
  const gripRunning = s.owner?.kind === 'grip';
  const heldCellCount = view?.holds?.[c.slot]?.cells.length ?? 0;
  const liveHand=view?.episodeDisplay?.hands[c.slot];
  const held=(liveHand?liveHand.held||liveHand.grip:heldCellCount>0)||(keys!==null&&!!(heldWhat(view,c.slot)));
  const outcomeClass=liveHand?.outcomeClass??(c.episode?.last?.slot===c.slot&&['activate','move'].includes(c.episode.last.goal)
    ?c.episode.last.outcomeClass:null);
  const gripOutcome=outcomeClass?episodeOutcomeText({goal:'move',status:'done',outcomeClass}):null;
  return <section aria-label="Live manipulation" className="live-manipulation" data-steer-engaged={engaged ? 'on' : 'off'}
    data-steer-running={s.owner ? 'on' : 'off'} data-steer-request={requested ? JSON.stringify(requested) : ''} data-steer-pivot={pivot ? JSON.stringify(pivot) : ''}
    data-steer-grip={gripRunning ? slot.active ? 'active' : 'requested' : 'off'}>
    <div className="practice-mode">
      {armed === undefined && <button type="button" aria-pressed={engaged} disabled={(blocked || slot.active) && !engaged}
        title={engaged ? 'Stop steering and release momentary controls' : undefined}
        onClick={() => { if (engaged) stop(); else c.cancel(); setEngaged(!engaged); }}>
      {engaged ? 'Put down instrument' : 'Take instrument'}
      </button>}
      <label className="surgical-note"><input type="checkbox" aria-label="Pivot behind the tip" checked={!!pivot}
        disabled={!engaged} onChange={togglePivot}/> Pivot</label>
    </div>
    {slot.active && !gripRunning && armed === undefined && <p className="surgical-warning">Deactivate the selected instrument before steering.</p>}
    <div ref={pad} aria-label="Manipulation pad" aria-describedby="manipulation-pad-help" role="application" tabIndex={engaged ? 0 : -1}
      className={'practice-jog live-manipulation-pad' + (engaged ? '' : ' is-idle')}>
      <strong>{engaged ? 'Drag in the operative field or here' : armed === undefined ? 'Take the instrument to steer it' : 'Steering is off · Operate and Resume to steer'}</strong>
      <span id="manipulation-pad-help">Drag or arrows move · Shift tilts · W / S or wheel changes depth · Q / E roll · hold Space to apply · P toggles pivot · Escape stops</span>
      {engaged && <span>Right-drag pans the camera · Shift and right-drag orbit</span>}
      {canGrip && <span>Hold G for suction grip · release G to turn off vacuum</span>}
      {engaged&&slot.instrument==='frazier_suction'&&view?.steppingModelV1?.revision===3&&!canGrip&&
        <span>Suction grip requires a declared traction model in this checkpoint.</span>}
    </div>
    {keys && <p className="surgical-note live-keys" aria-label="Keys of the selected tool">{handKeysText(keys, held, slot.active, heldWhat(view, c.slot), gripNear(view, slot.position, view?.catalog.find(t => t.id === slot.instrument)?.effect, gripLimits.reachMm)?.noun ?? null)}</p>}
    {gripRunning && slot.active && <p role="status" className="practice-pose">{held ? liveHand ? 'Tissue held' : `Tissue held · ${heldCellCount} source cell${heldCellCount === 1 ? '' : 's'}` :
      liveHand&&gripOutcome ? `No purchase · ${gripOutcome}` : 'Vacuum on · awaiting tissue contact'}</p>}
    {requested && <p className="practice-pose">Requested tip {coordinates(requested.position)} mm RAS · gap {amount(gap!.mm, 2)} mm, {amount(gap!.deg, 1)}°
      {atRequestLimit && ' · request at limit'}{active.act && !gripRunning && ' · Apply held'}</p>}
    {pivot && <p className="practice-pose">Pivot {coordinates(pivot)} mm RAS</p>}
    {armed === undefined && engineStop && engineStop !== status && <p className="surgical-warning">{engineStop}</p>}
    {status && !(gripRunning && slot.active && s.keys.has(gripKey)) && (armed === undefined || s.owner || /unavailable|failed|Set a positive|Grasp tissue first/.test(status)) &&
      <p role="status" className="practice-hold-status">{status}</p>}
  </section>;
}
