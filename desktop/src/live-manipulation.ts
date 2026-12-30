import {Quaternion, Vector3} from 'three';
import type {LiveIntent} from './surgical-live-loop';
import type {SurgicalPose} from './surgical-types';

// Live manipulation (Rehearse view, revision-2 episodes): the user steers a REQUESTED pose of the selected hand's
// instrument; the live loop (src/resectionlab/surgical_live_loop.py, intent kind 'steer') moves the engine's
// accepted pose toward it by at most the declared caps, one ordinary checked action per quantum. The engine's
// accepted pose is what the instrument is drawn at; the request is drawn only as the proposal ghost.
//
// Control scheme (microscope-relative, as a surgeon's hand maps to the image at the scope):
//   drag in the field or pad      the tip moves in the image plane (perpendicular to the microscope axis), 1:1 with the
//                                 image at the tip's depth (gain = field of view at that depth / pane height)
//   Shift-drag                    tilt: free mode turns the shaft about the tip; pivot mode is the same planar drag
//   W / S, wheel                  advance / withdraw along the instrument's own axis
//   arrow keys                    planar motion at the speed cap; Shift + arrows tilt
//   Q / E                         roll about the shaft (free mode only; a pivot keeps the shaft's roll)
//   Space (held)                  act: each quantum is an apply along the requested motion (CUSA, suction, bipolar…)
//   P                             toggle a pivot behind the accepted tip, on the shaft line
//   Escape, or releasing every input   stop at the end of the current quantum
export const steerLimits = {
  // Declared research caps (the loop enforces its own maxima: 15 mm/s, 60 deg/s).
  speedMmPerSecond: 5,
  angularDegPerSecond: 30,
  // The request is held within this distance of the accepted pose, so it can never run ahead of the physics: a
  // direction change acts on the next quantum instead of after the tool has caught up with an old request.
  leashMm: 1.5,
  leashDeg: 10,
  wheelMmPerNotch: .25,
  tiltDegPerPixel: .25,
  rollDegPerSecond: 30,
  pivotBehindTipMm: 15,
};

export interface MicroscopeBasis {right: Vector3; up: Vector3; forward: Vector3; position: Vector3; target: Vector3}

/** The microscope's image axes in physical RAS mm from the operative pane's camera state (position, target, up). */
export function microscopeBasis(camera: {position: number[]; target: number[]; up: number[]} | null | undefined): MicroscopeBasis | null {
  if (!camera || ![camera.position, camera.target, camera.up].every(v => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite))) return null;
  const position = new Vector3(...camera.position), target = new Vector3(...camera.target);
  const forward = target.clone().sub(position);
  if (forward.lengthSq() < 1e-12) return null;
  forward.normalize();
  const up = new Vector3(...camera.up).addScaledVector(forward, -new Vector3(...camera.up).dot(forward));
  if (up.lengthSq() < 1e-12) return null;
  up.normalize();
  return {right: forward.clone().cross(up).normalize(), up, forward, position, target};
}

/** Millimetres per CSS pixel in the actual perspective projection at the tip's depth. */
export function millimetresPerPixel(basis: MicroscopeBasis, tip: number[], verticalFovDeg: number, paneHeightPx: number) {
  const depth = new Vector3(...tip).sub(basis.position).dot(basis.forward);
  if (!(depth > 0) || !(paneHeightPx > 0) || !(verticalFovDeg > 0 && verticalFovDeg < 180)) return 0;
  return 2 * depth * Math.tan(verticalFovDeg * Math.PI / 360) / paneHeightPx;
}

const axisOf = (q: Quaternion) => new Vector3(0, 0, 1).applyQuaternion(q).normalize();

/** The pose whose shaft passes through `pivot` with its tip at `tip`: the shortest turn from `orientation`, so roll is kept. */
export function throughPivot(tip: Vector3, pivot: Vector3, orientation: Quaternion): Quaternion {
  const lever = tip.clone().sub(pivot);
  if (lever.lengthSq() < 1e-9) return orientation.clone();
  return new Quaternion().setFromUnitVectors(axisOf(orientation), lever.normalize()).multiply(orientation).normalize();
}

export interface SteerInput {
  /** Image-plane drag since the last update, pixels (x right, y down). */
  dragPx?: [number, number];
  tilt?: boolean;
  /** The drag draws a blade (`acrossShaft`), whose roll the engine's stroke law leads. */
  stroke?: boolean;
  /** Wheel notches (positive advances). */
  wheel?: number;
  /** Held keys as unit directions: planar [x, y], axial (+1 advance), roll (+1 clockwise seen from behind). */
  planar?: [number, number];
  axial?: number;
  roll?: number;
  seconds?: number;
}

export interface CompletedDrag {
  delta: [number, number];
  tilt: boolean;
  projection: string;
  context: string;
  expiresAt: number;
  /** The time of its first unsent sample. */
  at?: number;
}

/** When the first of the moves a browser merged into this event was made: a merged event carries the time of its last one. */
export const firstSampleAt = (event: PointerEvent) => event.getCoalescedEvents?.()[0]?.timeStamp || event.timeStamp;

/** A completed drag can rebase on a newer accepted pose in the same hand and view. */
export function completedDragIsCurrent(drag: CompletedDrag, context: string, projection: string | undefined, now: number) {
  return drag.context === context && drag.projection === projection && now <= drag.expiresAt;
}

export interface PlanarEndpointBinding {stamp: number; expiresAt: number; context: string; stateId: string; projection: string}

/** Check an unpressed sample or release from a native mouse burst against its original down. */
export function planarEndpointIsCurrent(press: PlanarEndpointBinding,
  event: Pick<PointerEvent, 'isTrusted' | 'pointerType' | 'isPrimary' | 'buttons' | 'shiftKey' | 'ctrlKey' | 'metaKey' | 'altKey' | 'timeStamp'>,
  current: {now: number; context: string; stateId: string | undefined; projection: string | undefined}) {
  return event.isTrusted && event.pointerType === 'mouse' && event.isPrimary && event.buttons === 0 &&
    !event.shiftKey && !event.ctrlKey && !event.metaKey && !event.altKey &&
    event.timeStamp >= press.stamp && event.timeStamp - press.stamp <= 20 && current.now <= press.expiresAt &&
    current.stateId === press.stateId && current.context === press.context && current.projection === press.projection;
}

/** An image motion as a hand draws a blade: slid along the line of sight into the plane across the shaft, so that it looks the
 * same in the image and neither presses nor lifts. A shaft seen almost from the side keeps the image motion. */
export function acrossShaft(motion: Vector3, pose: SurgicalPose, basis: MicroscopeBasis): Vector3 {
  const shaft = axisOf(new Quaternion(...pose.quaternion).normalize()), sight = basis.right.clone().cross(basis.up).normalize(), facing = sight.dot(shaft);
  return Math.abs(facing) < .35 ? motion : motion.clone().addScaledVector(sight, -motion.dot(shaft) / facing);
}

/** A native held translation has one velocity in RAS until the direction changes. */
export function heldVelocity(pose: SurgicalPose, basis: MicroscopeBasis, dirs: ReturnType<typeof heldDirections>, stroke = false,
  speed: number = steerLimits.speedMmPerSecond): [number, number, number] {
  const planar = new Vector3().addScaledVector(basis.right, dirs.planar[0]).addScaledVector(basis.up, dirs.planar[1]);
  return axisOf(new Quaternion(...pose.quaternion)).multiplyScalar(dirs.axial).add(stroke ? acrossShaft(planar, pose, basis) : planar)
    .normalize().multiplyScalar(speed).toArray();
}

/** The next requested pose: the previous request moved by this input, then held within the leash of the accepted pose. */
export function steerTarget(request: SurgicalPose, accepted: SurgicalPose, input: SteerInput, basis: MicroscopeBasis,
  mmPerPx: number, pivot: number[] | null): SurgicalPose {
  const tip = new Vector3(...request.position);
  let q = new Quaternion(...request.quaternion).normalize();
  const seconds = input.seconds ?? 0, speed = steerLimits.speedMmPerSecond;
  const [dx, dy] = input.dragPx ?? [0, 0];
  const pivotPoint = pivot ? new Vector3(...pivot) : null;
  if (input.tilt && !pivotPoint && (dx || dy)) {
    // Free tilt about the tip: drag right turns the shaft about the image up axis, drag down about the image right axis.
    const rad = Math.PI / 180 * steerLimits.tiltDegPerPixel;
    q = new Quaternion().setFromAxisAngle(basis.up, dx * rad).multiply(new Quaternion().setFromAxisAngle(basis.right, dy * rad)).multiply(q).normalize();
  } else {
    const drawn = new Vector3().addScaledVector(basis.right, dx * mmPerPx).addScaledVector(basis.up, -dy * mmPerPx);
    tip.add(input.stroke ? acrossShaft(drawn, accepted, basis) : drawn);
    if (input.stroke) q = new Quaternion(...accepted.quaternion).normalize();
  }
  const [px, py] = input.planar ?? [0, 0];
  if ((px || py) && seconds) {
    if (input.tilt && !pivotPoint) {
      const rad = Math.PI / 180 * steerLimits.angularDegPerSecond * seconds;
      q = new Quaternion().setFromAxisAngle(basis.up, px * rad).multiply(new Quaternion().setFromAxisAngle(basis.right, -py * rad)).multiply(q).normalize();
    } else tip.addScaledVector(basis.right, px * speed * seconds).addScaledVector(basis.up, py * speed * seconds);
  }
  const axial = (input.axial ?? 0) * speed * seconds + (input.wheel ?? 0) * steerLimits.wheelMmPerNotch;
  if (axial) tip.addScaledVector(axisOf(q), axial);
  if (input.roll && seconds && !pivotPoint)
    q = q.multiply(new Quaternion().setFromAxisAngle(new Vector3(0, 0, 1), input.roll * Math.PI / 180 * steerLimits.rollDegPerSecond * seconds)).normalize();
  if (pivotPoint) q = throughPivot(tip, pivotPoint, q);
  return leash({position: tip.toArray() as [number, number, number], quaternion: q.toArray() as [number, number, number, number]}, accepted);
}

/** `request` held within `steerLimits.leashMm` / `leashDeg` of `accepted`. */
export function leash(request: SurgicalPose, accepted: SurgicalPose): SurgicalPose {
  const from = new Vector3(...accepted.position), offset = new Vector3(...request.position).sub(from);
  if (offset.length() > steerLimits.leashMm) offset.setLength(steerLimits.leashMm);
  const a = new Quaternion(...accepted.quaternion).normalize(), r = new Quaternion(...request.quaternion).normalize();
  const angle = a.angleTo(r), cap = steerLimits.leashDeg * Math.PI / 180;
  const q = angle > cap ? a.clone().rotateTowards(r, cap) : r;
  return {position: from.add(offset).toArray() as [number, number, number], quaternion: q.toArray() as [number, number, number, number]};
}

/** Distance (mm) and angle (degrees) between the requested and the accepted pose. */
export function steerGap(request: SurgicalPose, accepted: SurgicalPose) {
  return {mm: new Vector3(...request.position).distanceTo(new Vector3(...accepted.position)),
    deg: new Quaternion(...request.quaternion).normalize().angleTo(new Quaternion(...accepted.quaternion).normalize()) * 180 / Math.PI};
}

/** The point `steerLimits.pivotBehindTipMm` up the accepted shaft (behind the tip). */
export function defaultPivot(accepted: SurgicalPose, behindMm = steerLimits.pivotBehindTipMm): [number, number, number] {
  return new Vector3(...accepted.position).addScaledVector(axisOf(new Quaternion(...accepted.quaternion).normalize()), -behindMm).toArray() as [number, number, number];
}

export function steerIntent(slot: string, request: SurgicalPose | null, pivot: number[] | null, apply: boolean, parameters: Record<string, number>,
  gesture?: number, kind: 'steer' | 'grip' = 'steer', angularDegPerSecond: number = steerLimits.angularDegPerSecond): LiveIntent {
  return {kind, slot, parameters, speedMmPerSecond: steerLimits.speedMmPerSecond, angularDegPerSecond,
    ...(request ? {target:{position: [...request.position], quaternion: [...request.quaternion]}, ...(pivot ? {pivot: [...pivot]} : {})} :
      {holdPosition: true}), apply,
    ...(gesture === undefined ? {} : {gesture})};
}

/** Held keys to steer directions (KeyboardEvent.code). */
/** Space, and Enter as a second one (Sandbox: one hand applies while Space is held for the other). */
export const isApplyKey = (code: string) => code === 'Space' || code === 'Enter';
export function heldDirections(keys: ReadonlySet<string>) {
  const k = (code: string) => keys.has(code) ? 1 : 0;
  return {planar: [k('ArrowRight') - k('ArrowLeft'), k('ArrowUp') - k('ArrowDown')] as [number, number],
    axial: k('KeyW') - k('KeyS'), roll: k('KeyE') - k('KeyQ'), act: keys.has('Space') || keys.has('Enter')};
}
export const steerKeys = new Set(['ArrowRight', 'ArrowLeft', 'ArrowUp', 'ArrowDown', 'KeyW', 'KeyS', 'KeyE', 'KeyQ', 'Space', 'Enter']);

/** What ends a held steering input without the operator releasing it: focus leaving the operative surfaces, the window
 * losing focus or becoming hidden, and the pointer being cancelled or losing its capture. Each calls `stop` (every
 * goal of the hand is cancelled and a suction grip is released through the ordinary deactivation). */
export function bindSteeringInterrupts(options: {surfaces: readonly EventTarget[]; window: EventTarget; document: EventTarget & {hidden: boolean};
  signal: AbortSignal; stop: (inputAt?: number) => void; activePointer: () => number | null; pointerEnded?: (id: number) => void; stopPointer?: (inputAt?: number) => void}) {
  const {surfaces, signal, stop} = options;
  const capture = {capture: true, signal};
  const pointerEnd = (event: Event) => {
    const id = (event as PointerEvent).pointerId;
    options.pointerEnded?.(id);
    if (options.activePointer() === id) (options.stopPointer ?? stop)(event.timeStamp);
  };
  for (const surface of surfaces) {
    surface.addEventListener('focusout', event => {
      if (!surfaces.some(other => (event as FocusEvent).relatedTarget === other)) stop(event.timeStamp);
    }, capture);
    surface.addEventListener('pointercancel', pointerEnd, capture);
    surface.addEventListener('lostpointercapture', pointerEnd, capture);
  }
  // Element blur crosses the window during capture: focusout owns transitions between controls, this is window blur only.
  options.window.addEventListener('blur', event => stop(event.timeStamp), {signal});
  options.document.addEventListener('visibilitychange', event => { if (options.document.hidden) stop(event.timeStamp); }, capture);
}

/** The pane-relative pixel of a RAS point in the operative camera (`microscopeBasis`, vertical field of view, pane size), or null
 * behind the camera. y grows downward. */
export function projectToPane(basis: MicroscopeBasis, point: readonly number[], verticalFovDeg: number, width: number, height: number): [number, number] | null {
  const rel = new Vector3(point[0], point[1], point[2]).sub(basis.position);
  const depth = rel.dot(basis.forward);
  if (!(depth > 0) || !(height > 0) || !(verticalFovDeg > 0 && verticalFovDeg < 180)) return null;
  const scale = (height / 2) / Math.tan(verticalFovDeg * Math.PI / 360) / depth;
  return [width / 2 + rel.dot(basis.right) * scale, height / 2 - rel.dot(basis.up) * scale];
}
