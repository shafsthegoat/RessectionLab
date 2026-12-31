import {acceptsTake,stationState,toolsParked} from './hands-routing.ts';
import {restingPen} from './hands-position.ts';
import type {HandsFrame} from './hands-protocol';
import {bindHandsKeys} from './hands-input';
import {HandStream, directTake, gapMs, validSample, type HandSample} from './hand-stream';
import {validCameraState} from './viewer/workspaceSettings';
import {useEffect, useRef, useState} from 'react';
import {bindSteeringInterrupts, completedDragIsCurrent, defaultPivot, firstSampleAt, heldDirections, heldVelocity, isApplyKey, leash, microscopeBasis, millimetresPerPixel, planarEndpointIsCurrent, steerGap, steerIntent, steerKeys, steerLimits, steerTarget} from './live-manipulation';
import type {CompletedDrag, PlanarEndpointBinding} from './live-manipulation';
import {liveManipulationMaxSeconds, liveLoopQuantumSeconds} from './surgical-live-loop';
import type {SurgicalPose} from './surgical-types';
import type {SurgicalController} from './use-surgical';
import {amount} from './SurgicalOutcomeSummary';
import {aspirationParameterSpecs, suctionGripAvailable} from './cusa-research';
import {episodeOutcomeText} from './surgical-episode';
import type {EpisodeSlot} from './surgical-episode';
import {followLine, lineCaptured, lineLimits, lineSteering, projectOnLine} from './sandbox-line.ts';
import {extractGoal,handKeys,handKeysText,handHolds, heldWhat,takeGoal} from './sandbox';

type Drag = {surface: HTMLElement; id: number; x: number; y: number; tilt: boolean; lastDelta: [number, number]};
type PlanarEndpoint = PlanarEndpointBinding & {surface: HTMLElement; id: number; origin: [number, number]; sample: [number, number] | null; sampleAt?: number};
type InputOwner = {controller: AbortController; kind: 'steer' | 'grip'; finishing: boolean; gripReleaseContext?: string};
/** One hand's input stream: what it holds (keys, a drag, a powered stroke) and the gesture that carries it to the engine.
 * A key or a drag belongs to the hand that was selected when it went down and stays with that hand until it is released;
 * Tab only changes where the next one goes. So one hand can be steered and applying while the other is steered too. */
const newHand = (slot: string) => ({slot, stream: null as HandStream|null, sequences: new Map<string,number>(), streamAt: -Infinity,
  instrument: undefined as string | undefined, params: {} as Record<string, number>,
  request: null as SurgicalPose | null, ghost: null as SurgicalPose | null, pivot: null as number[] | null, keys: new Set<string>(),
  drag: null as Drag | null, dragPx: [0, 0] as [number, number], wheel: 0, wheelAt: 0, wheelDirection: 0,
  owner: null as InputOwner | null, completedDrag: null as CompletedDrag | null, planarEndpoint: null as PlanarEndpoint | null,
  stroke: null as 'touch' | 'feed' | 'dwell' | null, episode: undefined as string | undefined,
  velocity: null as [number, number, number] | null, drawn: false, gesture: 0, inputAt: undefined as number|undefined,
  // A command carries the time of the first input it answers (`causeAt`): `batchAt` is the first drag sample or notch still in `dragPx` or
  // `wheel`, `askedAt` the first one already in `request`, `freshKeys` the presses no command has carried. Each goes with what it dates.
  batchAt: undefined as number|undefined, askedAt: undefined as number|undefined, freshKeys: new Map<string, number>(), rebase: false, lineDepth: null as number | null, sent: '', sentAt: 0, ghostAt: 0});
type Hand = ReturnType<typeof newHand>;
function sampleReceipt({source,slot,seq,inputAt}: HandSample, status: string, extra = {}) {
  window.dispatchEvent(new CustomEvent('sandbox-hand-receipt',{detail:{source,slot,seq,inputAt,status,...extra}}));
}
const gripKey = 'KeyG';
const extractKey = 'KeyX';
const gripRenewalMs = 250;
const completedDragWindowMs = 750;
const endpointDeliveryWindowMs = 120;
const endpointMaxPixels = 72;
const coordinates = (point: number[]) => point.map(n => amount(n, 2)).join(', ');
const steeringContext = ({result, view}: SurgicalController, slot: string) =>
  JSON.stringify([result?.caseHash, result?.branchId, view?.scene?.sceneId, slot]);
const poseOf = (slot: {position: number[]; quaternion: number[]}): SurgicalPose =>
  ({position: [...slot.position] as SurgicalPose['position'], quaternion: [...slot.quaternion] as SurgicalPose['quaternion']});
const hasShift = (keys: ReadonlySet<string>) => keys.has('ShiftLeft') || keys.has('ShiftRight');
const fineKey = (code: string) => code === 'AltLeft' || code === 'AltRight';

function handView(projectionJson?: string) {
  if (!projectionJson) return;
  let camera;
  try { camera = JSON.parse(projectionJson); } catch { return; }
  if (!validCameraState(camera)) return;
  const {position,target,up} = camera;
  return {position,target,up};
}

function microscope(projectionJson: string | undefined, tip: number[]) {
  if (!projectionJson) return null;
  const projection = JSON.parse(projectionJson);
  const basis = microscopeBasis(projection);
  if (!basis) return null;
  const mmPerPx = millimetresPerPixel(basis, tip, projection.verticalFovDeg, projection.heightPx) ||
    millimetresPerPixel(basis, projection.target, projection.verticalFovDeg, projection.heightPx);
  return mmPerPx > 0 ? {basis, mmPerPx} : null;
}

/** `armed` (Sandbox Operate mode): the instruments are taken whenever it is true and put down when it is false, with no
 * Take button; both hands keep their own held input (`newHand`). Without it the operator takes and puts down the selected
 * instrument (Rehearse). */
export function LiveManipulation({c, blocked, params, armed}: {c: SurgicalController; blocked: boolean; params: Record<string, number>; armed?: boolean}) {
  const [taken, setEngaged] = useState(false);
  const engaged = armed ?? taken;
  const [, setPivot] = useState<number[] | null>(null);
  const [requested, setRequested] = useState<SurgicalPose | null>(null);
  const [status, setStatus] = useState('');
  const pad = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLElement | null>(null);
  const live = useRef({hands: new Map<string, Hand>(), last: 0, frame: 0});
  const view = c.view, slot = view?.slots[c.slot];
  // Revision 2: the gesture loops of the sidecar; revision 3: goals of the persistent episode (use-surgical routes them).
  const available = (!!c.liveLoopAvailable && view?.steppingModelV1?.revision === 2) ||
    (!!c.episodeAvailable && view?.steppingModelV1?.revision === 3);
  const canGrip = suctionGripAvailable(view, c.slot);
  // Sandbox only (`armed` is set): the keys of the selected tool come from the catalogue (sandbox.ts handKeys). G takes and
  // releases a retained hold (retractor hold, grasp) and X extracts; Frazier suction keeps its held-key grip.
  const keys = armed === undefined ? null : handKeys(view?.catalog.find(t => t.id === slot?.instrument), canGrip);
  const latest = useRef({c, blocked, params, armed});
  latest.current = {c, blocked, params, armed};

  /** The instrument in a hand: that of the newest engine pose, from which a target starts, else the installed view's. */
  const toolOf = (name: string) => latest.current.c.episodeHand(name)?.instrument ?? latest.current.c.view?.slots[name]?.instrument;
  const hand = (name: string) => {
    let s = live.current.hands.get(name);
    if (!s) {
      live.current.hands.set(name, s = newHand(name));
      s.instrument = toolOf(name);
      s.episode = latest.current.c.episode?.episodeId;
    }
    return s;
  };
  const hands = () => [...live.current.hands.values()];
  const picked = () => hand(latest.current.c.slot);
  const holder = (code: string) => hands().find(s => s.keys.has(code));
  const dragging = () => hands().find(s => s.drag);
  // Tool settings are those of the selected hand; a hand keeps the settings it was steered with while the other is selected.
  if (slot) hand(c.slot).params = params;
  const hasMotion = (s: Hand, directions: ReturnType<typeof heldDirections>) =>
    directions.axial !== 0 || directions.planar.some(Boolean) || (directions.roll !== 0 && !s.pivot);
  const hasHeldMotion = (s: Hand) => [...s.keys].some(key => steerKeys.has(key) &&
    !isApplyKey(key) && (!s.pivot || (key !== 'KeyQ' && key !== 'KeyE')));
  /** The keys and grip of a hand's own tool. */
  function toolKeys(name: string) {
    const {c, armed} = latest.current;
    const canGrip = suctionGripAvailable(c.view, name);
    return {canGrip, keys: armed === undefined ? null :
      handKeys(c.view?.catalog.find(t => t.id === toolOf(name)), canGrip)};
  }
  /** Sandbox: a hand with no instrument, or whose instrument is being changed, takes no input. */
  function closed(name: string) {
    const {c, armed} = latest.current;
    return armed !== undefined && (!toolOf(name) || !c.view?.slots[name]?.instrument || (c.sandbox?.handBusy?.(name) ?? c.sandbox?.toolChanges?.[name]?.stage != null));
  }
  /** Only the selected hand's words are shown. */
  function say(s: Hand, text: string) { if (s.slot === latest.current.c.slot) setStatus(text); }

  /** Tells the operative viewer a manipulation is held, so it renders every display refresh until it ends. */
  function signalActivity() {
    field.current?.dispatchEvent(new CustomEvent('operative-live-activity', {detail: {held: hands().some(s => s.owner)}}));
  }

  function accepted(s: Hand) {
    const {c} = latest.current;
    // In an episode the newest engine pose (POSE frames) is newer than the installed view's.
    const pose = c.episodeHand(s.slot) ?? c.view?.slots[s.slot];
    return pose ? poseOf(pose) : null;
  }

  /** A scalpel is drawn only where the session declares a law for it; otherwise it is steered like any other tool. */
  function drawnBlade(s: Hand) {
    const {c} = latest.current;
    return c.sandbox.native && !!c.sandbox.strokeLaw && c.view?.slots[s.slot]?.instrument === 'scalpel';
  }

  function clearRequest(s: Hand) {
    s.request = null;
    s.askedAt = undefined;
    s.velocity = null;
    s.drawn = false;
    s.lineDepth = null;
    if (!s.ghost) return;
    s.ghost = null;
    setRequested(null);
    latest.current.c.setLivePose(null);
  }

  /** One press, one command: the engine checks the stroke, chooses its end and powers the tool, or refuses, in the same tick. */
  function beginStroke(s: Hand) {
    clearRequest(s);
    s.stroke = s.keys.has('KeyW') ? 'feed' : 'touch';
    publish(s, performance.now(), true);
  }

  function clearInput(s: Hand, keepMotionKeys = false) {
    const drag = s.drag;
    s.stroke = null;
    if (!keepMotionKeys) { s.keys.clear(); s.freshKeys.clear(); }
    s.completedDrag = null;
    s.planarEndpoint = null;
    s.drag = null;
    s.dragPx = [0, 0];
    s.wheel = 0;
    s.batchAt = undefined;
    s.wheelAt = 0;
    s.wheelDirection = 0;
    s.rebase = false;
    if (drag?.surface.hasPointerCapture(drag.id)) drag.surface.releasePointerCapture(drag.id);
    clearRequest(s);
  }

  function release(s: Hand) {
    const owner = s.owner?.controller;
    if (owner && !owner.signal.aborted) {
      const {c} = latest.current;
      if (c.view?.steppingModelV1?.revision === 3) c.liveInput(null, owner.signal, s.inputAt);
      owner.abort();
      say(s, 'Stopping…');
    }
    clearRequest(s);
  }

  function disconnect(s: Hand) {
    if(s.stream?.desk)window.dispatchEvent(new CustomEvent('sandbox-hand-registration',{detail:{slot:s.slot}}));
    clearTimeout(s.stream?.timer);
    s.stream = null;
  }

  function stop(s: Hand) {
    disconnect(s);
    if (s.owner) delete s.owner.gripReleaseContext;
    clearInput(s);
    release(s);
  }

  /** Escape, and whatever takes the input away (focus, window): every hand stops. */
  function stopAll(inputAt?: number) {
    for (const s of hands()) { s.inputAt = inputAt; stop(s); }
  }

  /** What a hand held goes with its instrument (and with the panel): nothing more is sent for it. */
  function drop(s: Hand) {
    disconnect(s);
    const owner = s.owner;
    s.owner = null;
    owner?.controller.abort();
    clearInput(s);
  }

  /** A hand whose instrument or episode is replaced keeps nothing of the old one: no held input, no asked pose and no pivot. */
  function forget(s: Hand) {
    drop(s);
    unpivot(s);
    s.sent = '';
    signalActivity();
  }

  function unpivot(s: Hand) {
    s.pivot = null;
    setPivot(null);
  }

  /** Before any input is taken and on every frame, not on the frame alone: a key that arrives between a tool's replacement and the next
   * frame would turn the new tool about the old one's pivot. */
  function reconcile() {
    for (const s of hands()) {
      const instrument = toolOf(s.slot), episode = latest.current.c.episode?.episodeId;
      if ((instrument !== s.instrument && s.instrument !== undefined) || (episode !== s.episode && s.episode !== undefined)) forget(s);
      s.instrument = instrument;
      s.episode = episode;
    }
  }

  /** The time of the first input the next command answers: the oldest drag sample, notch or key press no command has carried yet, else the hand's last event. */
  function causeAt(s: Hand) {
    const first = Math.min(s.askedAt ?? Infinity, ...s.freshKeys.values());
    return first < Infinity ? first : s.inputAt;
  }
  function carried(s: Hand) { s.askedAt = undefined; s.freshKeys.clear(); }

  /** `at`: the input this command alone answers (a pedal release, a drag sent after its end), whatever else it carries. */
  function publish(s: Hand, now: number, force = false, finish = false, at?: number) {
    const {c, armed} = latest.current, {params} = s, {canGrip, keys} = toolKeys(s.slot);
    const dirs = heldDirections(s.keys);
    // Every path to the engine comes through here: a hand whose tool is being changed or brought sends nothing.
    if (s.owner?.controller.signal.aborted || s.owner?.finishing || closed(s.slot)) return;
    const grip = canGrip && s.keys.has(gripKey);
    const kind = grip ? 'grip' : 'steer';
    const apply = !grip && (s.stream?.active ?? dirs.act);
    if (finish && (!s.request || grip || apply)) return;
    const vacuum = grip ? params.aspiration ?? c.view?.slots[s.slot]?.parameters.aspiration ??
      aspirationParameterSpecs(c.view,'frazier_suction').aspiration?.default : undefined;
    // A finger edit leaves the aperture in the hand, including after this stream ends.
    const direct = s.stream?.direct;
    const finger = apply && !direct ? null : s.stream?.jaw;
    const tray = armed === undefined ? params : c.sandbox.jawParameters?.(s.slot, params, apply, finger != null) ?? params;
    // Sandbox: a held Space closes the jaws, electrodes or blades of the tools that act closed (sandbox.ts handKeys).
    let parameters = c.action(grip ? 'activate' : apply ? 'apply' : 'move',
      vacuum===undefined ? apply && keys && !direct ? {...tray,...keys.closing} : tray : {...tray,aspiration:vacuum},liveLoopQuantumSeconds,s.slot).parameters ?? {};
    if (direct) {
      // No remembered aperture or pedal-assisted closure. A live sample
      // expires in the native mailbox as well as at the input boundary.
      parameters = {...parameters,poseSampleMaxAgeMs:gapMs,releasePush:0};
      delete parameters.jawOpeningMm;
      delete parameters.jawMotionRevision;
    }
    // An explicit aperture is a new finger command, unlike the tray's remembered value.
    if (finger != null && s.stream) {
      parameters = {...parameters, jawOpeningMm:finger, jawMotionRevision:direct ? 2 : s.stream.take.jawMotionRevision ?? 1};
    }
    if (s.stream) parameters = {...parameters,...s.stream.sampleParameters,...s.stream.goalParameters};
    // On the planned line the blade turns slowly (it turns to the line's tangent while shallow): sandbox-line.ts lineLimits.rollDegPerSecond.
    const here = accepted(s), onLine = !c.sandbox.native && !!c.sandbox.incisionLine && c.view?.slots[s.slot]?.instrument === 'scalpel' && !!here &&
      !!lineCaptured(c.sandbox.incisionLine, here.position, lineSteering.free);
    // A scalpel drawn over the image: the hand keeps its lean, the blade its own plane (episode-stream-contract `stroke`).
    if (s.drawn && kind === 'steer') {
      const stroke = c.sandbox.strokeLaw!;
      parameters = {...parameters, stroke, ...(stroke === 5 && finish ? {strokeEnd:1} : {})};
    }
    const intent = steerIntent(s.slot, s.request, s.pivot, apply, parameters, s.gesture, kind, onLine ? lineLimits.rollDegPerSecond : undefined);
    if (s.stream) {
      const fast = s.stream.take.steeringRevision === 2;
      intent.speedMmPerSecond = s.stream.take.speedMmPerSecond ?? (fast ? 60 : steerLimits.speedMmPerSecond);
      if (fast) intent.angularDegPerSecond = 240;
    }
    if (s.velocity) {
      intent.velocityMmPerSecond = s.velocity;
      delete intent.target;
    }
    if (apply && s.stroke && s.stroke !== 'dwell') intent.stroke = s.stroke;
    if (finish) intent.finishGesture = true;
    const key = JSON.stringify(intent);
    if (s.owner) {
      const due = (key !== s.sent && (force || now - s.sentAt >= 16)) || (grip && now - s.sentAt >= gripRenewalMs);
      if (key === s.sent) carried(s);
      if (s.owner.kind === kind && due && c.liveInput(intent, s.owner.controller.signal, at ?? causeAt(s))) {
        carried(s);
        s.owner.finishing = finish;
        s.sent = key;
        s.sentAt = now;
      }
      return;
    }
    if (latest.current.blocked || c.pending || (!s.request && !apply && !grip)) return;
    const owner: InputOwner = {controller: new AbortController(), kind, finishing: finish};
    s.owner = owner;
    signalActivity();
    s.sent = key;
    s.sentAt = now;
    say(s, grip ? 'Requesting suction grip…' : 'Manipulating');
    const inputAt = at ?? causeAt(s);
    carried(s);
    void c.runLiveLoop(intent, c.result ?? undefined, {maxSeconds: liveManipulationMaxSeconds, signal: owner.controller.signal,inputAt}).then(summary => {
      if (s.owner !== owner) return;
      s.owner = null;
      s.sent = '';
      signalActivity();
      const episode=c.view?.steppingModelV1?.revision===3;
      // Inputs pressed after a release belong to the next gesture. An engine or transport stop requires fresh input.
      if (grip) {
        // G-up cleared the previous gesture. A direction pressed since then
        // belongs to the next neutral move only while the operator still holds it.
        const keepMotionKeys = owner.gripReleaseContext === steeringContext(latest.current.c, s.slot) &&
          summary?.reason === 'Hold released.' && summary.gripNeutralized === true &&
          (episode||summary.display?.status === 'acknowledged') && !s.drag && !s.wheelAt &&
          [...s.keys].every(key => steerKeys.has(key) && !isApplyKey(key));
        clearInput(s, keepMotionKeys);
      } else if (summary?.reason !== 'Hold released.' || (!owner.finishing && !owner.controller.signal.aborted)) clearInput(s);
      const reason = summary?.outcome?.reason ?? (summary?.reason === 'Idle.' ? summary.idle?.at(-1)?.reason : summary?.reason);
      const released=grip?'Grip released.':episode?'Steering input released.':'Stopped.';
      say(s, !summary ? 'Live manipulation unavailable.' : summary.gripNeutralized === false ? `Grip release failed.${armed === undefined ? '' : ' The suction is still on: press G to switch it off.'}` :
        !reason || reason === 'Hold released.' ? released : reason);
    });
  }

  function hasContinuousInput(s: Hand) {
    return !!s.wheelAt || heldDirections(s.keys).act || s.keys.has(gripKey) || hasHeldMotion(s);
  }

  function releaseIfIdle(s: Hand) {
    if (!s.drag && !hasContinuousInput(s)) release(s);
  }

  function finishMotion(s: Hand, now: number) {
    s.gesture++;
    if (s.drag || s.wheelAt || hasMotion(s, heldDirections(s.keys))) {
      s.rebase = true;
      updateInput(s, now, 1 / 60, true);
      return;
    }
    // Space and G may remain held. Pin the next quantum to the current engine pose,
    // which can already be farther along than the last displayed pose.
    clearRequest(s);
    releaseIfIdle(s);
    // A held Space keeps the device on: it works on at the tip from the moment the feed key is let go.
    if (s.owner) publish(s, now, true);
  }

  function updateInput(s: Hand, now: number, seconds: number, force = false, finish = false) {
    const {c, blocked} = latest.current;
    if (s.owner?.controller.signal.aborted || s.owner?.finishing ||
      (blocked && (!s.owner || c.pendingCommand !== 'liveLoop'))) return;
    const pose = accepted(s);
    if (!pose) return;
    const dirs = heldDirections(s.keys);
    const movedByPointer = s.dragPx.some(Boolean);
    if (s.stroke) {
      if (movedByPointer || s.wheel || dirs.planar.some(Boolean) || dirs.roll || dirs.axial < 0) {
        s.stroke = null;
        s.rebase = true;
      } else {
        if (c.sandbox.strokeDone(s.slot as EpisodeSlot)) s.stroke = 'dwell';
        publish(s, now, force);
        return;
      }
    }
    if (s.wheelAt && !s.wheel && s.request && (steerGap(s.request, pose).mm < .005 || now - s.wheelAt > 1500)) {
      s.wheelAt = 0;
      if (!s.drag && !hasMotion(s, dirs)) {
        finishMotion(s, now);
        return;
      }
    }
    const moving = hasMotion(s, dirs);
    const neutralHold = !!s.owner && hasHeldMotion(s);
    if (!moving && !neutralHold && !dirs.act && !s.keys.has(gripKey) && !movedByPointer && !s.wheelAt && (!s.drag || !s.request)) {
      s.freshKeys.clear();
      releaseIfIdle(s);
      return;
    }
    if (moving || movedByPointer || s.wheel || s.rebase) {
      const m = microscope(field.current?.dataset.steerProjection, pose.position);
      if (!m) {
        s.inputAt = undefined;   // no input asked for this stop
        stop(s);
        say(s, 'The operative image is unavailable.');
        return;
      }
      const scalpel = drawnBlade(s);
      if (moving || movedByPointer || s.wheel) {
        // The native world integrates held translations on its clock. Advancing a pose target on every
        // display frame resends the same key, even when contact prevents the hand reaching it.
        if (c.sandbox.native && moving && !s.drag && !s.wheelAt && !s.pivot && !dirs.roll &&
            !hasShift(s.keys)) {
          s.drawn = scalpel;
          if (s.rebase || !s.velocity) {
            const fine = s.keys.has('AltLeft') || s.keys.has('AltRight');
            s.velocity = heldVelocity(pose, m.basis, dirs, scalpel, fine ? 1 : steerLimits.speedMmPerSecond);
          }
          s.request = pose;
          s.rebase = false;
          publish(s, now, force);
          return;
        }
        s.velocity = null;
        const tilt = !!s.drag?.tilt || hasShift(s.keys);
        s.drawn = scalpel && movedByPointer && !tilt && !s.wheel && !s.pivot && !dirs.axial && !dirs.roll;
        if (s.rebase) s.askedAt = undefined;
        if (movedByPointer || s.wheel) { s.askedAt ??= s.batchAt; s.batchAt = undefined; }
        s.request = steerTarget(s.rebase ? pose : s.request ?? pose, pose, {dragPx: s.dragPx,
          tilt, stroke: s.drawn, wheel: s.wheel,
          planar: dirs.planar, axial: dirs.axial, roll: dirs.roll, seconds}, m.basis, m.mmPerPx, s.pivot);
        // In the native world the mark is visual only. The hand chooses the route and roll.
        const line = c.sandbox.native ? null : c.sandbox.incisionLine;
        if (line && !s.pivot && c.view?.slots[s.slot]?.instrument === 'scalpel') {
          // Depth is the hand's own: where it was plus what W, S or the wheel asked for, held within the leash of the accepted depth.
          const here = projectOnLine(line, pose.position).depthMm;
          const asked = (s.lineDepth == null || s.rebase ? here : s.lineDepth) + dirs.axial * steerLimits.speedMmPerSecond * seconds + s.wheel * steerLimits.wheelMmPerNotch;
          const depth = Math.max(here - steerLimits.leashMm, Math.min(here + steerLimits.leashMm, asked));
          const followed = followLine(line, s.request, pose, lineSteering.free, depth, dirs.planar.some(Boolean) || movedByPointer);
          if (followed) { s.request = leash(followed, pose); s.lineDepth = depth; } else s.lineDepth = null;
        } else s.lineDepth = null;
      } else clearRequest(s);
      s.dragPx = [0, 0];
      s.wheel = 0;
      s.rebase = false;
    }
    // The asked pose is previewed for Rehearse's live steering only: the Sandbox's surgeon view draws it small beside the field, not where the tool is asked to go.
    if (armed === undefined && !finish && s.request && now - s.ghostAt >= 33) {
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
    publish(s, now, force, finish);
  }

  function tick(now: number) {
    const state = live.current;
    state.frame = requestAnimationFrame(tick);
    const seconds = state.last ? Math.min(.05, (now - state.last) / 1000) : 0;
    state.last = now;
    reconcile();
    for (const s of hands()) {
      if (closed(s.slot)) { if (s.stream || s.drag || s.keys.size || s.completedDrag || s.planarEndpoint) { drop(s); signalActivity(); } continue; }
      if (s.stream) continue;
      expireEndpoint(s, now);
      continueCompletedDrag(s, now);
      updateInput(s, now, seconds);
    }
  }

  function continueCompletedDrag(s: Hand, now: number) {
    const {c, blocked} = latest.current;
    const completed = s.completedDrag;
    if (!completed) return;
    if (s.pivot || s.drag || hasContinuousInput(s) ||
      !completedDragIsCurrent(completed, steeringContext(c, s.slot), field.current?.dataset.steerProjection, now)) {
      s.completedDrag = null;
      return;
    }
    if (s.owner || c.pending || blocked) return;
    s.completedDrag = null;
    const pose = accepted(s);
    const image = pose && microscope(completed.projection, pose.position);
    if (!pose || !image) return;
    // The previous loop and its display admission have ended. Rebase this
    // independent gesture from the accepted pose without inheriting energy or pivot.
    s.drawn = !completed.tilt && drawnBlade(s);
    s.request = steerTarget(pose, pose, {dragPx: completed.delta, tilt: completed.tilt, stroke: s.drawn}, image.basis, image.mmPerPx, null);
    publish(s, now, true, true, completed.at);
    clearRequest(s);
  }

  function interruptStream(s: Hand, at: number) {
    if (!s.stream) return;
    endSteering(s,at);
  }

  // The final positional goal can be blocked indefinitely, e.g. across the
  // flat of a blade. Bound its life as well as that of a queued short drag.
  // Never replay motion accumulated against the obstruction.
  function expireEndpoint(s: Hand, now: number) {
    if (!s.owner?.finishing || !latest.current.c.sandbox.native || now - s.sentAt < completedDragWindowMs) return;
    s.inputAt = undefined;
    release(s);
    s.owner = null;
    s.sent = '';
    s.completedDrag = null;
    discardDrag(s);
    s.rebase = true;
    signalActivity();
  }

  // An obstructed final drag can remain live until it reaches the released
  // pointer position. A key or wheel must be able to steer away immediately.
  function takeManualControl(s: Hand, at: number) {
    if (s.stream || (s.owner?.finishing && latest.current.c.sandbox.native)) endSteering(s,at);
  }

  function endSteering(s: Hand, at: number) {
    s.inputAt = at;
    stop(s);
    s.owner = null;
    s.sent = '';
    signalActivity();
  }

  function togglePivot(s: Hand) {
    const pose = accepted(s);
    s.pivot = s.pivot || !pose ? null : defaultPivot(pose);
    finishMotion(s, performance.now());
    setPivot(s.pivot);
  }

  /** Shift held for the other hand's keys does not tilt this hand's drag. */
  const dragTilt = (s: Hand, shift: boolean) => shift && (hasShift(s.keys) || !hands().some(other => other !== s && hasShift(other.keys)));

  function discardDrag(s: Hand) {
    s.dragPx = [0, 0];
    if (!s.wheel) s.batchAt = undefined;
  }

  function recordDrag(s: Hand, drag: Drag, x: number, y: number, tilt: boolean, at: number) {
    const dx = x - drag.x, dy = y - drag.y;
    drag.x = x;
    drag.y = y;
    const switched = tilt !== drag.tilt;
    drag.tilt = tilt;
    if (!dx && !dy) return;
    if (switched || dx * drag.lastDelta[0] + dy * drag.lastDelta[1] < 0) {
      s.rebase = true;
      discardDrag(s);
    }
    drag.lastDelta = [dx, dy];
    s.batchAt ??= at;
    s.dragPx[0] += dx;
    s.dragPx[1] += dy;
    s.gesture++;
  }

  function keyDown(event: KeyboardEvent) {
    if(toolsParked(stationState(window)))return;
    if (event.target === event.currentTarget) lineSteering.free = event.altKey;
    if (event.target !== event.currentTarget || event.metaKey || event.ctrlKey || (event.altKey && latest.current.armed === undefined)) return;
    reconcile();
    const s = picked(), {c, armed} = latest.current, {canGrip, keys} = toolKeys(s.slot);
    const slot = c.view?.slots[s.slot];
    // Modifier alone never takes over a stream, stops a Bring or powers a tool.
    if (armed !== undefined && c.sandbox.native && fineKey(event.code)) {
      event.preventDefault();
      if (holder(event.code) || event.repeat || closed(s.slot)) return;
      s.keys.add(event.code);
      if (s.velocity && !s.stream) {
        s.rebase = true;
        s.freshKeys.set(event.code,event.timeStamp);
        updateInput(s,performance.now(),0,true);
      }
      return;
    }
    // The installed view's pose of a hand is not renewed by a move of that hand alone: a goal starts from the engine's newest one.
    const newest = accepted(s);
    const retained = !!keys?.take && !keys.take.momentary;
    // Enter applies as Space does (Sandbox): the second apply key, for one hand while Space is held for the other.
    const steers = event.code === 'Enter' ? armed !== undefined : steerKeys.has(event.code) || event.code.startsWith('Shift');
    if (!slot || !(steers || event.code === 'Escape' || event.code === 'KeyP' || (event.code === gripKey && (canGrip || retained)) ||
      (event.code === extractKey && !!keys?.extract))) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    for (const each of hands()) each.planarEndpoint = null;
    const interrupted = !event.repeat && c.sandbox?.cancelBring?.(s.slot as EpisodeSlot, event.timeStamp);
    if (event.code === 'Escape') {
      if (event.repeat) return;
      // A Bring started from the opposite card does not have to be the selected hand.
      const otherInterrupted = c.sandbox?.cancelBring?.(s.slot === 'right' ? 'left' : 'right', event.timeStamp);
      if (!interrupted && !otherInterrupted) stopAll(event.timeStamp);
      c.sandbox?.stopStrokes?.(event.timeStamp);
      return;
    }
    // The press that stops a Bring only stops it: the tool stands wherever the way had reached, perhaps already on tissue,
    // and its next motion takes a press of its own. Backing out is the one motion that cannot press or cut.
    if (interrupted && event.code !== 'KeyS') return;
    // A key already down is with the hand that took it until it is released.
    if (holder(event.code) || closed(s.slot)) return;
    if (!event.repeat) takeManualControl(s,event.timeStamp);
    if ((event.code === gripKey && retained) || event.code === extractKey) {
      // A retained hold is a discrete goal of the hand (not a held gesture): G takes it, G again releases it, X extracts.
      if (event.repeat) return;
      const name = s.slot as EpisodeSlot, holds = heldWhat(c.view, s.slot);
      // A second tap can interrupt motion, but only a confirmed purchase can be released.
      const closing = event.code === gripKey && ['grasp', 'hold'].includes(c.sandbox?.strokePending?.(name) ?? '');
      if (closing) { c.sandbox.stopStrokes(event.timeStamp, name); return; }
      const held = handHolds(c.sandbox?.handState?.(name), c.view?.episodeDisplay?.hands[s.slot], holds);
      const grasp = slot.parameters?.jawOpeningMm ?? s.params.jawOpeningMm;
      const what = holds;
      const goal = event.code === gripKey ? takeGoal(keys!, name, held, grasp === undefined ? {} : {jawOpeningMm: grasp},
        newest ?? undefined, c.sandbox?.handState?.(name)?.softReactionN) : extractGoal(keys!, name, held, what);
      if (goal) c.runEpisodeControl(goal, event.timeStamp);
      else if (event.code === extractKey) say(s, held && what && what !== 'tissue' ? `X extracts only tissue held by forceps; ${what} is released with G.` : 'Grasp tissue first (G), then X extracts it.');
      return;
    }
    if (event.repeat) return;
    s.completedDrag = null;
    s.inputAt=event.timeStamp;
    if (event.code === 'KeyP') { togglePivot(s); return; }
    if (event.code === gripKey) {
      // Suction that is on with no gesture holding it: switching it off failed. G asks for that again, at the operator's word only.
      if (armed !== undefined && !s.owner && c.episodeHand(s.slot)?.active) { c.runEpisodeControl({kind: 'deactivate', slot: s.slot as EpisodeSlot}, event.timeStamp); return; }
      if (c.episodeHand(s.slot)?.active ?? slot.active) return;
      const vacuum = s.params.aspiration ?? slot.parameters.aspiration ?? aspirationParameterSpecs(c.view, slot.instrument).aspiration?.default ?? 0;
      if (!(vacuum > 0)) { say(s, 'Set a positive suction vacuum to grip tissue.'); return; }
      s.keys.add(gripKey);
      s.freshKeys.set(gripKey, event.timeStamp);
      s.gesture++;
      clearRequest(s);
      if (s.owner?.kind === 'steer') release(s);
      else publish(s, performance.now(), true);
      return;
    }
    s.keys.add(event.code);
    // Shift alone asks for nothing: what it tilts is timed by its own input.
    if (steerKeys.has(event.code)) s.freshKeys.set(event.code, event.timeStamp);
    s.gesture++;
    if (c.sandbox.native && slot.instrument === 'cusa' && !s.pivot && heldDirections(s.keys).act &&
        (isApplyKey(event.code) || event.code === 'KeyW') && !s.drag && !s.wheelAt &&
        [...s.keys].every(k => isApplyKey(k) || k === 'KeyW')) {
      beginStroke(s);
      return;
    }
    if (isApplyKey(event.code)) {
      publish(s, performance.now(), true);
      return;
    }
    if (s.drag && event.code.startsWith('Shift')) s.drag.tilt = true;
    s.rebase = true;
    updateInput(s, performance.now(), 1 / 60, true);
  }

  function keyUp(event: KeyboardEvent) {
    if (event.target === event.currentTarget) lineSteering.free = event.altKey;
    reconcile();
    const s = event.target === event.currentTarget ? holder(event.code) : undefined;
    if (!s) return;
    s.keys.delete(event.code);
    s.freshKeys.delete(event.code);
    event.preventDefault();
    event.stopImmediatePropagation();
    s.inputAt=event.timeStamp;
    if (fineKey(event.code) && !s.velocity) return;
    if (event.code === gripKey) {
      const releasing = s.owner?.kind === 'grip' && !s.owner.controller.signal.aborted ? s.owner : null;
      stop(s);
      if (releasing) releasing.gripReleaseContext = steeringContext(latest.current.c, s.slot);
      return;
    }
    if (s.drag && event.code.startsWith('Shift')) s.drag.tilt = event.shiftKey;
    // The other apply key still holds this hand's tool on.
    if (isApplyKey(event.code) && heldDirections(s.keys).act) return;
    if (event.code === 'KeyW') s.stroke = null;
    if (!isApplyKey(event.code)) { finishMotion(s, performance.now()); return; }
    if (s.stroke) {
      s.stroke = null;
      clearRequest(s);
      s.rebase = true;
    }
    s.gesture++;
    releaseIfIdle(s);
    // The last apply key up switches the tool off now, whatever else stays held: a still drag sends nothing of its own,
    // so waiting for its next move would leave the tool on.
    if (s.owner) publish(s, performance.now(), true, false, event.timeStamp);
  }

  useEffect(() => {
    if (!engaged || !available || !pad.current) {
      if (latest.current.armed === undefined) return;
      const inactive = (event: Event) => {
        const row = (event as CustomEvent<HandSample>).detail;
        if (row?.source && row.slot && row.seq != null) sampleReceipt(row,'not-armed');
      };
      window.addEventListener('sandbox-hand-sample',inactive);
      return () => window.removeEventListener('sandbox-hand-sample',inactive);
    }
    const control=window.resectionApi?.handsControl;
    const unbindKeys=armed && control && bindHandsKeys(window,control,()=>{
      const {c}=latest.current, slot=c.slot as EpisodeSlot;
      const stream=hand(slot).stream;
      return {slot,anchored:!!stream?.desk && !stream.expired && stream.take.source!=='bare-hand' && !toolsParked(stationState(window)),
        held:handHolds(c.sandbox.handState(slot),c.view?.episodeDisplay?.hands[slot],heldWhat(c.view,slot))};
    },()=>stopAll(performance.now()));
    const state = live.current, element = pad.current;
    const viewport = document.querySelector<HTMLElement>('[data-accepted-tools][data-steer-projection]');
    field.current = viewport;
    const oldTabIndex = viewport?.getAttribute('tabindex') ?? null;
    const oldLabel = viewport?.getAttribute('aria-label') ?? null;
    const oldDescription = viewport?.getAttribute('aria-describedby') ?? null;
    const describeViewport=()=>viewport?.setAttribute('aria-label',stationState(window)
      ? 'Tracked pen controls. Drag to orbit. Scroll to zoom.'
      : 'Operative instrument controls. Primary drag moves the tip. Shift tilts. Q and E roll. Wheel changes depth. Right-drag pans the camera. Shift with right-drag orbits the camera.');
    if (viewport) {
      viewport.tabIndex = 0;
      describeViewport();
      viewport.setAttribute('aria-describedby', [oldDescription, 'manipulation-pad-help'].filter(Boolean).join(' '));
      viewport.dataset.operativeSteering = '';
    }
    const surfaces = viewport ? [element, viewport] : [element];
    element.focus({preventScroll: true});
    state.last = 0;
    state.frame = requestAnimationFrame(tick);
    const directlyOnSurface = (event: Event) => event.currentTarget === element ||
      event.target === viewport || (event.target instanceof HTMLCanvasElement && viewport?.contains(event.target));
    const endpointIsIdle = (s: Hand) => {
      const {c, blocked} = latest.current;
      return !blocked && !c.pending && c.view?.slots[s.slot]?.active === false &&
        !s.owner && !s.request && !s.completedDrag && !s.pivot && !s.keys.size && !s.wheelAt;
    };
    const endpointMatches = (s: Hand, press: PlanarEndpoint, event: PointerEvent) => {
      const {c} = latest.current;
      return event.currentTarget === press.surface && directlyOnSurface(event) && event.pointerId === press.id && endpointIsIdle(s) &&
        planarEndpointIsCurrent(press, event, {now: performance.now(), context: steeringContext(c, s.slot),
          stateId: c.view?.stateId, projection: viewport?.dataset.steerProjection});
    };
    const withinEndpoint = (press: PlanarEndpoint, event: PointerEvent) => {
      const {left, right, top, bottom} = press.surface.getBoundingClientRect();
      const {clientX:x, clientY:y} = event;
      return x >= left && x < right && y >= top && y < bottom &&
        Math.hypot(x - press.origin[0], y - press.origin[1]) <= endpointMaxPixels;
    };
    const wheel = (event: WheelEvent) => {
      // In Hands the pen owns the instrument. Inspecting the field must
      // never turn a wheel or drag into a new cutting command.
      const station=stationState(window);
      if(station?.editingPlane || (station && !station.tray && event.currentTarget===viewport))return;
      if(station?.tray || (unbindKeys && unbindKeys.frozen())){event.preventDefault();event.stopImmediatePropagation();return;}
      if (!event.deltaY || event.ctrlKey || event.metaKey || !directlyOnSurface(event) || (event.buttons & 2)) return;
      if (latest.current.blocked && latest.current.c.pendingCommand !== 'liveLoop') return;
      event.preventDefault();
      event.stopImmediatePropagation();
      reconcile();
      // The wheel goes with a drag in progress, else to the selected hand.
      const s = dragging() ?? picked();
      if (closed(s.slot)) return;
      takeManualControl(s,event.timeStamp);
      s.completedDrag = null;
      s.planarEndpoint = null;
      (event.currentTarget as HTMLElement).focus({preventScroll: true});
      const direction = -Math.sign(event.deltaY);
      if (s.wheelAt && s.wheelDirection !== direction) {
        s.rebase = true;
        s.wheel = 0;
        if (!s.dragPx.some(Boolean)) s.batchAt = undefined;
      }
      const pixels = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 120 : 1);
      s.wheel += event.currentTarget === element ? direction : direction * Math.min(1, Math.abs(pixels) / 100);
      s.wheelDirection = direction;
      s.wheelAt = performance.now();
      s.inputAt=event.timeStamp;
      s.batchAt ??= event.timeStamp;
      s.gesture++;
      if (s.rebase || s.wheelAt - s.sentAt >= 16) updateInput(s, s.wheelAt, 0, s.rebase);
    };
    const pointerDown = (event: PointerEvent) => {
      // In Hands the pen owns the instrument. Inspecting the field must
      // never turn a wheel or drag into a new cutting command.
      const station=stationState(window);
      if(station?.editingPlane || (station && !station.tray && event.currentTarget===viewport))return;
      if(station?.tray || (unbindKeys && unbindKeys.frozen())){event.preventDefault();event.stopImmediatePropagation();return;}
      if (event.button !== 0 || !event.isPrimary || !directlyOnSurface(event)) return;
      // OrbitControls also listens on the pane. Claim the primary gesture in
      // capture phase while steering is armed. The other mouse buttons stay with the camera.
      event.preventDefault();
      event.stopImmediatePropagation();
      if ((latest.current.blocked && latest.current.c.pendingCommand !== 'liveLoop') || dragging()) return;
      reconcile();
      const s = picked();
      if (closed(s.slot)) return;
      // Successive short drags retain their endpoint ordering (see pointerUp).
      expireEndpoint(s,performance.now());
      interruptStream(s,event.timeStamp);
      s.completedDrag = null;
      const surface = event.currentTarget as HTMLElement;
      surface.focus({preventScroll: true});
      surface.setPointerCapture(event.pointerId);
      if (!surface.hasPointerCapture(event.pointerId)) return;
      s.drag = {surface, id: event.pointerId, x: event.clientX, y: event.clientY, tilt: dragTilt(s, event.shiftKey), lastDelta: [0, 0]};
      const {c} = latest.current;
      const projection = viewport?.dataset.steerProjection;
      if (projection && c.view?.stateId && event.isTrusted && event.pointerType === 'mouse' && event.buttons === 1 &&
        !event.shiftKey && !event.ctrlKey && !event.metaKey && !event.altKey && endpointIsIdle(s)) {
        s.planarEndpoint = {surface, id: event.pointerId, origin: [event.clientX, event.clientY], sample: null,
          stamp: event.timeStamp, expiresAt: performance.now() + endpointDeliveryWindowMs,
          context: steeringContext(c, s.slot), stateId: c.view.stateId, projection};
      }
    };
    const pointerMove = (event: PointerEvent) => {
      reconcile();
      const pressed = hands().find(s => s.planarEndpoint?.id === event.pointerId);
      if (pressed?.planarEndpoint) {
        const endpoint = pressed.planarEndpoint;
        pressed.planarEndpoint = null;
        if (endpointMatches(pressed, endpoint, event)) {
          // Some native senders deliver the release burst before capture takes
          // effect. Unpressed moves never drive the tool or keep energy on.
          stop(pressed);
          pressed.planarEndpoint = {...endpoint, sample: [event.clientX, event.clientY], sampleAt: firstSampleAt(event)};
          return;
        }
      }
      const s = dragging(), drag = s?.drag;
      if (!s || !drag || drag.id !== event.pointerId) return;
      const at = s.inputAt = firstSampleAt(event);
      if (!(event.buttons & 1)) { stop(s); return; }
      recordDrag(s, drag, event.clientX, event.clientY, dragTilt(s, event.shiftKey), at);
      const now = performance.now();
      if (s.rebase || now - s.sentAt >= 16) updateInput(s, now, 0, s.rebase);
    };
    const pointerUp = (event: PointerEvent) => {
      reconcile();
      const s = dragging() ?? hands().find(each => each.planarEndpoint?.id === event.pointerId);
      if (!s) return;
      const drag = s.drag;
      s.inputAt=event.timeStamp;
      const now = performance.now();
      const endpoint = s.planarEndpoint;
      s.planarEndpoint = null;
      if (!drag && endpoint?.sample && event.button === 0 && endpointMatches(s, endpoint, event) &&
        event.clientX === endpoint.sample[0] && event.clientY === endpoint.sample[1]) {
        const dx = event.clientX - endpoint.origin[0], dy = event.clientY - endpoint.origin[1];
        const pose = accepted(s), image = pose && microscope(endpoint.projection, pose.position);
        if (pose && image && (dx || dy)) {
          s.gesture++;
          s.drawn = drawnBlade(s);
          s.request = steerTarget(pose, pose, {dragPx: [dx, dy], stroke: s.drawn}, image.basis, image.mmPerPx, null);
          publish(s, now, true, true, endpoint.sampleAt);
          clearRequest(s);
        }
        return;
      }
      if (drag?.id !== event.pointerId || drag.surface !== event.currentTarget) return;
      const complete = !hasContinuousInput(s);
      if (complete) {
        // A normal positional release may finish its last unsampled target once.
        // Any cancellation uses stop() and sends no further target.
        recordDrag(s, drag, event.clientX, event.clientY, dragTilt(s, event.shiftKey), event.timeStamp);
        const projection = viewport?.dataset.steerProjection;
        if (s.owner?.finishing && !s.owner.controller.signal.aborted && !s.pivot && projection && s.dragPx.some(Boolean)) {
          s.completedDrag = {delta: s.dragPx, tilt: drag.tilt, projection, context: steeringContext(latest.current.c, s.slot),
            expiresAt: now + completedDragWindowMs, at: s.batchAt};
        } else updateInput(s, now, 0, true, true);
      }
      s.drag = null;
      discardDrag(s);
      s.rebase = false;
      if (!complete) finishMotion(s, now);
      else if (s.owner?.finishing) clearRequest(s);
      else release(s);
    };
    const cancelEndpoint = () => { for (const s of hands()) s.planarEndpoint = null; };
    const checkEndpointExcursion = (event: PointerEvent) => {
      const endpoint = hands().find(s => s.planarEndpoint)?.planarEndpoint;
      if (endpoint && (!(event.target instanceof Node) || !endpoint.surface.contains(event.target) ||
        !withinEndpoint(endpoint, event))) cancelEndpoint();
    };
    const doubleClick = (event: MouseEvent) => { if (directlyOnSurface(event)) event.stopImmediatePropagation(); };
    const listen = new AbortController();
    const options = {capture: true, signal: listen.signal};
    // Only expose the aperture range. Neither the catalogue nor instrument
    // names cross the tracker boundary. Refresh on reconnect and on exchange.
    if(control && armed) {
      const limits=new Map<string,number|null>();
      window.addEventListener('sandbox-hands', event=>{
        const frame=(event as CustomEvent<HandsFrame|null>).detail;
        if(!frame || !document.documentElement.dataset.handsMode){
          limits.clear(); return;
        }
        const {c}=latest.current;
        for(const slot of ['left','right'] as const){
          const actual=c.sandbox.handState(slot);
          const station=stationState(window);
          const marker=frame.pens[slot],center=frame.calibration.center;
          const freePinch=!station||(!toolsParked(station) && station.mounts.left?.carrier!=='bare-hand' &&
            marker && center && marker.pen===station.mounts[slot]?.carrier && !restingPen(marker,center));
          const forceps=freePinch && actual?.inserted && c.view?.catalog.some(t=>t.id===actual.instrument && t.geometry==='forceps');
          const maxMm=forceps ? c.view?.nativeWorldV1?.assembliesV1?.find(t=>t.instrument===actual.instrument)?.maxAperture || null : null;
          if(limits.get(slot)!==maxMm){
            control({kind:'jaw',slot,maxMm});
            limits.set(slot,maxMm);
          }
        }
      },options);
    }
    // Use the very pose the viewer submitted for this hand. A device needs no access to the world.
    let drawn: Record<string,SurgicalPose & {inserted:boolean;visible:boolean;instrument:string}> = {};
    document.addEventListener('anatomy-frame', event => {
      const slots = (event as CustomEvent).detail.engineFrame?.slots;
      if (slots) drawn = slots;
    }, options);
    window.addEventListener('sandbox-hand-sample', event => {
      const row = (event as CustomEvent<HandSample>).detail;
      const {c,armed,blocked} = latest.current;
      if (armed === undefined || !row || row.source == null || row.slot == null || row.seq == null) return;
      if (!armed || !c.sandbox.native) return sampleReceipt(row,'not-armed');
      const player = (window as Window & {__sandboxHandPlayer?: {comparisonTakes?: WeakSet<HandSample>}}).__sandboxHandPlayer;
      if (!validSample(row,player?.comparisonTakes?.has(row))) return sampleReceipt(row,'invalid');
      if(unbindKeys && unbindKeys.frozen() && row.v===2 && row.kind!=='end')return sampleReceipt(row,'not-armed');
      reconcile();
      const {slot,source,seq,inputAt} = row, now = performance.now(), s = hand(slot);
      const receipt = (status: string, extra = {}) => sampleReceipt(row,status,extra);
      const stream = s.stream;
      if (seq <= (s.sequences.get(source) ?? 0) || inputAt > now+1 || (stream && inputAt < stream.at)) return receipt('out-of-order');
      if ((stream?.direct || directTake(row)) && inputAt < s.streamAt) return receipt('out-of-order');
      s.sequences.set(source,seq);
      if (row.kind !== 'take' && source !== stream?.take.source) return receipt('not-owner');
      if (row.kind !== 'take' && row.v !== stream?.take.v) return receipt('invalid');
      if (row.kind === 'end') {
        s.streamAt = inputAt;
        interruptStream(s,inputAt);
        return receipt('ended');
      }
      if (now-inputAt > gapMs || (stream && row.kind !== 'take' && inputAt-stream.at > gapMs)) {
        if (stream?.take.source === source) interruptStream(s,inputAt);
        return receipt('gap');
      }
      const take=row.kind==='take'?row:stream?.take;
      const station=stationState(window);
      const area=take?.pen ? station?.area : undefined;
      if(take && (!acceptsTake(station,take,toolOf(slot)) ||
         (take.pen && (!area || area.scale!==(take.scale??3))))){
        if(stream?.take.source===source)interruptStream(s,inputAt);
        return receipt('not-armed');
      }
      const here = accepted(s), displayed = drawn[slot];
      if (closed(slot) || !here || blocked || c.pending) {
        if (stream?.take.source === source) interruptStream(s,inputAt);
        return receipt('unavailable');
      }
      const watchdog = (owner: HandStream) => {
        clearTimeout(owner.timer);
        owner.expired=false;
        const end=()=>{
          if(s.stream!==owner)return;
          interruptStream(s,inputAt+gapMs);
          receipt('watchdog');
        };
        owner.timer = setTimeout(() => {
          if (s.stream !== owner) return;
          // Wireless capture and processing can consume most of a sample's
          // lifetime. Stop the goal on time, but keep an unpowered pen's
          // registration for the next in-flight frame. Both acquisition
          // age and inter-sample gap must still pass the checks above.
          if(!owner.take.pen || owner.active || owner.jaw!==null || row.action)return end();
          owner.expired=true;
          s.inputAt=inputAt+gapMs;
          release(s);
          s.owner=null;
          s.sent='';
          signalActivity();
          window.dispatchEvent(new CustomEvent('sandbox-hand-registration',{detail:{slot}}));
          owner.timer=setTimeout(end,Math.max(0,now+gapMs-performance.now()));
        },Math.max(0,inputAt+gapMs-performance.now()));
      };
      if (row.kind === 'take') {
        if (!displayed?.inserted || !displayed.visible || displayed.instrument !== toolOf(slot)) return receipt('not-visible');
        // A pinch moves relative to its original grasp, in the same axes as
        // the board. Only marked pens have an absolute calibrated tool pose.
        const deskView = row.source==='bare-hand' ? station?.area?.view : area?.view;
        const view = deskView ?? (row.v === 2 ? handView(viewport?.dataset.steerProjection) : undefined);
        if (row.v === 2 && !view) {
          if (stream?.take.source === source) interruptStream(s,inputAt);
          return receipt('unavailable');
        }
        s.inputAt = inputAt;
        stop(s);
        s.owner = null;
        s.sent = '';
        unpivot(s);
        signalActivity();
        // Physical pens use the patient-space registration even after a
        // dropout. Re-anchoring at the lagging accepted pose loses travel.
        // A take only establishes coordinates. No motion is sent here.
        const anchor = area?.desk.pose(row) ?? poseOf(displayed);
        s.streamAt = inputAt;
        s.stream = new HandStream(row,anchor,view,area?.desk);
        if(s.stream.desk)window.dispatchEvent(new CustomEvent('sandbox-hand-registration',{detail:{slot,desk:s.stream.desk}}));
        watchdog(s.stream);
        window.dispatchEvent(new CustomEvent('sandbox-hand-anchor',{detail:{source,slot,seq,inputAt,...poseOf(anchor)}}));
        return receipt('anchored',view ? {...anchor,v:2,view} : anchor);
      }
      if (!stream) return receipt('not-owner');
      if (row.v === 1 && stream.direct && row.action !== undefined) return receipt('invalid');
      s.streamAt = inputAt;
      const target = stream.next(row,here);
      if (!target) { interruptStream(s,inputAt); return receipt('jump'); }
      watchdog(stream);
      if(stream.desk)window.dispatchEvent(new CustomEvent('sandbox-hand-registration',{detail:{slot,desk:stream.desk,target}}));
      s.inputAt = inputAt;
      if (row.action) {
        if (s.owner) { release(s); s.owner = null; s.sent = ''; signalActivity(); }
        const {keys} = toolKeys(slot), what = heldWhat(c.view,slot);
        const held = handHolds(c.sandbox.handState(slot),c.view?.episodeDisplay?.hands[slot],what);
        const goal = !keys ? null : row.action === 'extract' ? extractGoal(keys,slot,held,what) :
          held === (row.action === 'release') ? takeGoal(keys,slot,held,s.params,here,c.sandbox.handState(slot)?.softReactionN) : null;
        if (!goal) return receipt('ineligible');
        // runEpisodeControl ends this gesture synchronously. This stream alone owns the new one-shot.
        c.runEpisodeControl(goal,inputAt);
        s.stream = stream;
        watchdog(stream);
        return receipt('control',{goal});
      }
      if (c.sandbox.strokePending(slot)) return receipt('stroke-pending');
      if (stream.retainingTarget) return receipt('unchanged',{target,reason:'pending-retreat'});
      if (stream.sampleParameters?.poseSampleAxes === 0 && !row.active && row.jawOpeningMm === null) {
        // A direct pedal-up or stop must also supersede a sample still
        // waiting for the next tick. Keep the calibrated source attached.
        if (stream.direct && s.owner) {
          release(s);
          s.owner = null;
          s.sent = '';
          signalActivity();
        }
        s.request = null;
        return receipt('unchanged');
      }
      const still = steerGap(target,here);
      s.request = !stream.direct && row.active && still.mm < 1e-6 && still.deg < 1e-5 ? null : target;
      const previous = s.sent;
      publish(s,now,true,false,inputAt);
      receipt(s.sent !== previous ? 'steered' : 'unchanged',{target});
    }, options);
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
    window.addEventListener('hands-station',()=>{
      describeViewport();
      // A new calibrated session has its own local gesture sequence.
      if(!stationState(window))for(const s of hands())s.sequences.delete('bare-hand');
    },{signal:listen.signal});
    // Set-down must also cancel the native move. The controller's input-end
    // notification below only drops local ownership of an existing command.
    document.addEventListener('hands-park',event=>{
      const slot=(event as CustomEvent).detail?.slot;
      for(const s of hands())if(!slot||s.slot===slot)endSteering(s,performance.now());
    },{signal:listen.signal});
    // The controller took a hand (or both) for a tool change, a Bring or a command of its own: what is held or pending is put down.
    document.addEventListener('sandbox-hand-input-end', event => {
      const {slot: name, moves} = (event as CustomEvent<{slot?: string | null; moves?: boolean} | undefined>).detail ?? {};
      // A command that carries the tool away leaves no pivot behind its tip.
      for (const s of hands()) if (!name || s.slot === name) { drop(s); if (moves) unpivot(s); }
      signalActivity();
    }, {signal: listen.signal});
    window.addEventListener('pointerdown', cancelEndpoint, options);
    window.addEventListener('pointermove', checkEndpointExcursion, options);
    bindSteeringInterrupts({surfaces, window, document, signal: listen.signal, stop: at => stopAll(at),
      // A cancelled or lost pointer ends the hand it was dragging, not the other one.
      activePointer: () => dragging()?.drag?.id ?? null,
      stopPointer: at => { const s = dragging(); if (s) { s.inputAt = at; stop(s); } },
      pointerEnded: id => { for (const s of hands()) if (s.planarEndpoint?.id === id) s.planarEndpoint = null; }});
    return () => {
      if(unbindKeys)unbindKeys();
      cancelAnimationFrame(state.frame);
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
      for (const s of hands()) drop(s);
      signalActivity();
      field.current = null;
    };
  }, [engaged, available]);

  if (!available || !slot) return null;
  const s = hand(c.slot), active = heldDirections(s.keys);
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
    data-steer-running={s.owner ? 'on' : 'off'} data-steer-request={requested ? JSON.stringify(requested) : ''} data-steer-pivot={s.pivot ? JSON.stringify(s.pivot) : ''}
    data-steer-grip={gripRunning ? slot.active ? 'active' : 'requested' : 'off'}>
    <div className="practice-mode">
      {armed === undefined && <button type="button" aria-pressed={engaged} disabled={(blocked || slot.active) && !engaged}
        title={engaged ? 'Stop steering and release momentary controls' : undefined}
        onClick={() => { if (engaged) stop(picked()); else c.cancel(); setEngaged(!engaged); }}>
      {engaged ? 'Put down instrument' : 'Take instrument'}
      </button>}
      <label className="surgical-note"><input type="checkbox" aria-label="Pivot behind the tip" checked={!!s.pivot}
        disabled={!engaged} onChange={event => { reconcile(); const s = picked(); s.inputAt = event.timeStamp; togglePivot(s); }}/> Pivot</label>
    </div>
    {slot.active && !gripRunning && armed === undefined && <p className="surgical-warning">Deactivate the selected instrument before steering.</p>}
    <div ref={pad} aria-label="Manipulation pad" aria-describedby="manipulation-pad-help" role="application" tabIndex={engaged ? 0 : -1}
      className={'practice-jog live-manipulation-pad' + (engaged ? '' : ' is-idle')}>
      <strong>{engaged ? 'Drag in the operative field or here' : armed === undefined ? 'Take the instrument to steer it' : 'Steering is off · Operate and Resume to steer'}</strong>
      <span id="manipulation-pad-help">Drag or arrows move · Shift tilts · W / S or wheel changes depth · Q / E roll · hold Space to apply · P toggles pivot · Escape stops</span>
      {armed !== undefined && <span>Both hands: a held key or drag stays with its hand when Tab takes the other · Enter also applies</span>}
      {engaged && <span>Right-drag pans the camera · Shift and right-drag orbit</span>}
      {canGrip && <span>Hold G for suction grip · release G to turn off vacuum</span>}
      {engaged&&slot.instrument==='frazier_suction'&&view?.steppingModelV1?.revision===3&&!canGrip&&
        <span>Suction grip requires a declared traction model in this checkpoint.</span>}
    </div>
    {keys && slot.instrument && <p className="surgical-note live-keys" aria-label="Keys of the selected tool">{handKeysText(keys, held, slot.active, heldWhat(view, c.slot))}</p>}
    {gripRunning && slot.active && <p role="status" className="practice-pose">{held ? liveHand ? 'Tissue held' : `Tissue held · ${heldCellCount} source cell${heldCellCount === 1 ? '' : 's'}` :
      liveHand&&gripOutcome ? `No purchase · ${gripOutcome}` : 'Vacuum on · awaiting tissue contact'}</p>}
    {requested && <p className="practice-pose">Requested tip {coordinates(requested.position)} mm RAS · gap {amount(gap!.mm, 2)} mm, {amount(gap!.deg, 1)}°
      {atRequestLimit && ' · request at limit'}{active.act && !gripRunning && ' · Apply held'}</p>}
    {s.pivot && <p className="practice-pose">Pivot {coordinates(s.pivot)} mm RAS</p>}
    {armed === undefined && engineStop && engineStop !== status && <p className="surgical-warning">{engineStop}</p>}
    {status && !(gripRunning && slot.active && s.keys.has(gripKey)) && (armed === undefined || s.owner || /unavailable|failed|Set a positive|Grasp tissue first/.test(status)) &&
      <p role="status" className="practice-hold-status">{status}</p>}
  </section>;
}
