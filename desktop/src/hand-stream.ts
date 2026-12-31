import {Quaternion, Vector3} from 'three';
import type {SurgicalPose} from './surgical-types';
import type {ViewerCameraState} from './viewer/workspaceSettings';
import {deskMapping} from './desk-mapping.mjs';
import {leash, steerGap} from './live-manipulation';

export type HandSample = SurgicalPose & {
  v: 1|2; source: string; slot: 'left'|'right'; seq: number; tMs: number; inputAt: number;
  kind: 'take'|'sample'|'end'; active: boolean; jawOpeningMm: number|null;
  action?: 'take'|'release'|'extract';
  frame?: 'ras'|'desk'; scale?: number;
  pen?: 'A'|'B';
  // Only a v2 take can explicitly select the faster native steering law.
  mapping?: 'absolute'|'incremental'|'return'|'direct'; speedMmPerSecond?: 5|15|60; steeringRevision?: 2; jawMotionRevision?: 1|2;
  poseSampleRevision?: 1|2;
  returnPathRevision?: 1|2;
};
export const gapMs = 120;
// Socket takes arrive marked direct. Replayed v2 takes can omit that internal field.
export const directTake = (row: HandSample) => row.kind === 'take' && (row.v === 2 || row.mapping === 'direct');

export function validSample(row: HandSample, generatedComparison = false) {
  if (!row || (row.v !== 1 && row.v !== 2) || !['left','right'].includes(row.slot) || typeof row.source !== 'string' || !row.source ||
      !Number.isSafeInteger(row.seq) || row.seq < 1 || !Number.isFinite(row.inputAt) || !Number.isFinite(row.tMs) || row.tMs < 0) return false;
  if (row.pen !== undefined && (row.v!==2 || row.kind!=='take' || row.frame!=='desk' ||
      (row.pen!=='A' && row.pen!=='B'))) return false;
  if (row.steeringRevision !== undefined &&
      (row.v !== 2 || row.kind !== 'take' || row.steeringRevision !== 2)) return false;
  if (row.v === 2 && row.kind === 'take') {
    if (!row.position || !row.quaternion || (row.mapping !== undefined && row.mapping !== 'direct') ||
        row.jawMotionRevision !== undefined || row.poseSampleRevision !== undefined || row.returnPathRevision !== undefined ||
        (row.frame !== undefined && row.frame !== 'ras' && row.frame !== 'desk') ||
        (row.scale !== undefined && (row.frame !== 'desk' || !Number.isFinite(row.scale) || row.scale < 1 || row.scale > 5))) return false;
  } else if (row.frame !== undefined || row.scale !== undefined ||
      (row.v === 2 && (row.speedMmPerSecond !== undefined || (row.kind === 'end' && row.action !== undefined)))) return false;
  if (row.jawMotionRevision !== undefined && (row.kind !== 'take' || ![1,2].includes(row.jawMotionRevision))) return false;
  if (row.poseSampleRevision !== undefined && (row.kind !== 'take' || ![1,2].includes(row.poseSampleRevision))) return false;
  if (row.returnPathRevision !== undefined && (row.kind !== 'take' || ![1,2].includes(row.returnPathRevision))) return false;
  if (row.mapping !== undefined) {
    if (row.kind !== 'take') return false;
    const trial = generatedComparison && (row.mapping === 'absolute' || row.mapping === 'incremental');
    if (row.mapping === 'direct') {
      if (!row.position || !row.quaternion || row.returnPathRevision !== undefined ||
          (row.poseSampleRevision !== undefined && row.poseSampleRevision !== 2) ||
          (row.jawMotionRevision !== undefined && row.jawMotionRevision !== 2)) return false;
    } else if (row.mapping !== 'return' && !trial) return false;
  }
  if (row.kind === 'end') return true;
  if (row.kind === 'take') {
    if (row.active !== false || row.jawOpeningMm !== null || row.action !== undefined ||
        !(row.speedMmPerSecond === undefined || [5,15].includes(row.speedMmPerSecond) ||
          (row.steeringRevision === 2 && row.speedMmPerSecond === 60))) return false;
    if (row.position === undefined && row.quaternion === undefined) return true;
  } else if (row.kind !== 'sample' || typeof row.active !== 'boolean' ||
      !(row.jawOpeningMm === null || (Number.isFinite(row.jawOpeningMm) && row.jawOpeningMm >= 0)) ||
      (row.action !== undefined && (row.active || !['take','release','extract'].includes(row.action)))) return false;
  const tuple = (a: unknown, n: number) => Array.isArray(a) && a.length === n && Array.from(a).every(Number.isFinite);
  return tuple(row.position,3) && tuple(row.quaternion,4) && Math.abs(Math.hypot(...row.quaternion)-1) < .001;
}

const vec = (p: SurgicalPose) => new Vector3(...p.position);
const rot = (p: SurgicalPose) => new Quaternion(...p.quaternion).normalize();
function turn(to: Quaternion, from: Quaternion) {
  const q = to.clone().multiply(from.clone().invert());
  const v = new Vector3(q.x,q.y,q.z);
  return v.setLength(2*Math.atan2(v.length(),Math.abs(q.w))*(q.w<0?-1:1));
}
function rotation(v: Vector3) {
  return new Quaternion().setFromAxisAngle(v.clone().normalize(),v.length());
}

// On a reversal, pay back only the distance the instrument actually travelled. Decay that
// correction along the return to the calibrated origin. A perpendicular motion keeps its scale.
class ReturnPath {
  direction = new Vector3();
  readonly span = new Vector3();
  private offset = new Vector3();
  correct(delta: Vector3, before: Vector3, residual: Vector3, followReach = false) {
    if (delta.lengthSq() > 1e-16) {
      // A lateral tremor can make consecutive increments point the same way
      // even when the hand has reversed along the reach from its anchor.
      const returning = this.direction.dot(before) >= 0 && delta.dot(before) < 0;
      if ((returning || delta.dot(this.direction) < 0) && (delta.dot(residual) < 0 || (returning && followReach))) {
        this.span.copy(before);
        this.offset.copy(residual);
        if (followReach && residual.dot(before) < 0) this.offset.setScalar(0);
      }
      this.direction.copy(delta);
    }
    // Return 2. On the way home, scale the remaining achieved reach by
    // the remaining device fraction. Spring release can already have
    // travelled part of that reach. Keep lateral input independent.
    const span2 = this.span.lengthSq();
    if (followReach && span2 && delta.dot(this.span) < 0) {
      const fraction = before.dot(this.span)/span2;
      if (fraction > 0) {
        const error = Math.min(fraction*span2,residual.dot(this.span)) - fraction*this.offset.dot(this.span);
        // The previous target already discounted the motion in flight.
        // A later POSE can still be from the way out. Only tighten this
        // bound when the tool has come back faster (e.g. spring release).
        if (error > 1e-9*Math.sqrt(span2))
          this.offset.addScaledVector(this.span,error/(span2*fraction));
      }
    }
    const fraction = this.span.lengthSq() ? before.clone().add(delta).dot(this.span)/this.span.lengthSq() : 0;
    if (fraction <= 0) this.offset.setScalar(0);
    return this.offset.clone().multiplyScalar(Math.max(0,Math.min(1,fraction)));
  }
}

export class HandStream {
  timer?: ReturnType<typeof setTimeout>;
  expired = false;
  at: number;
  get direct() { return directTake(this.take); }
  readonly desk?: ReturnType<typeof deskMapping>;
  private move = new ReturnPath();
  private spin = new ReturnPath();
  private last: SurgicalPose;
  private zero: SurgicalPose;
  private requested: SurgicalPose;
  private previousTarget?: SurgicalPose;
  retainingTarget = false;
  active = false;
  jaw: number|null = null;
  sampleParameters?: {steeringRevision?: 2; poseSampleRevision: 2; poseSampleAxes: number; poseSampleSeq: number};
  // Return 2 also bounds the native spring release at each pose it asks for (physics/contact.cpp RELEASE).
  readonly goalParameters?: {trackedReturnRevision: 2};
  constructor(readonly take: HandSample, readonly anchor: SurgicalPose, view?: ViewerCameraState,
              registeredDesk?: ReturnType<typeof deskMapping>) {
    this.at = take.inputAt;
    if (take.frame === 'desk') {
      if (!view) throw Error('Desk input needs a camera at take');
      this.desk = registeredDesk ?? deskMapping(take,anchor,view);
    }
    this.last = this.zero = take.position ? take : anchor;
    this.requested = anchor;
    if (take.returnPathRevision === 2 && (take.mapping ?? 'return') === 'return') this.goalParameters = {trackedReturnRevision:2};
  }
  next(sample: HandSample, here: SurgicalPose) {
    const gap = steerGap(sample,this.last);
    const fast = this.take.steeringRevision === 2;
    const intervals = fast ? (sample.inputAt-this.at)/20 : 1;
    if (gap.mm > 4*intervals+(fast ? 1e-6 : 0) || gap.deg > 20*intervals+1e-6) return null;
    const dp = vec(sample).sub(vec(this.last)), dq = turn(rot(sample),rot(this.last));
    if (this.direct || this.take.poseSampleRevision === 2) {
      // Compare consecutive device poses. A residual to the displayed tool
      // is not another reach. A turn alone cannot renew translation.
      const axes = (dp.lengthSq() > 1e-16 ? 1 : 0) | (dq.lengthSq() > 1e-16 ? 2 : 0);
      this.sampleParameters = {poseSampleRevision:2,poseSampleAxes:axes,poseSampleSeq:sample.seq,
        ...(fast ? {steeringRevision:2} : {})};
    }
    if (this.direct) {
      // A rigid registration from the neutral device pose to the displayed
      // tool. Contact can clip the physical increment, never the input.
      this.last = sample;
      this.at = sample.inputAt;
      this.active = sample.active;
      this.jaw = sample.jawOpeningMm;
      return this.desk?.pose(sample) ?? {
        position:vec(sample).sub(vec(this.zero)).add(vec(this.anchor)).toArray(),
        quaternion:rot(sample).multiply(rot(this.zero).invert()).multiply(rot(this.anchor)).normalize().toArray()
      };
    }
    const p = vec(sample).sub(vec(this.zero)).add(vec(this.anchor));
    const q = rot(sample).multiply(rot(this.zero).invert()).multiply(rot(this.anchor));
    if (this.take.mapping === 'incremental') {
      p.copy(vec(here).add(dp));
      q.copy(rotation(dq).multiply(rot(here)));
    } else if (this.take.mapping !== 'absolute') {
      const old = vec(this.requested), prev = rot(this.requested);
      p.sub(this.move.correct(dp,old.clone().sub(vec(this.anchor)),old.sub(vec(here)),this.take.returnPathRevision === 2));
      q.premultiply(rotation(this.spin.correct(dq,turn(prev,rot(this.anchor)),turn(prev,rot(here)))).invert());
    }
    this.requested = {position:vec(sample).sub(vec(this.zero)).add(vec(this.anchor)).toArray(),
      quaternion:rot(sample).multiply(rot(this.zero).invert()).multiply(rot(this.anchor)).toArray()};
    const target = leash({position:p.toArray(),quaternion:q.toArray()},here);
    const prior = this.previousTarget, axis = this.move.span;
    // A late outward POSE can put an already-issued retreat beyond the
    // leash. Never renew it outside the leash or issue a forward correction.
    // Keep the current goal until a fresh target fits. Control edges win.
    this.retainingTarget = !!prior && this.take.returnPathRevision === 2 &&
      !sample.action && !sample.active && !this.active && sample.jawOpeningMm === null && this.jaw === null &&
      dp.dot(axis) <= 0 && p.clone().sub(vec(prior)).dot(axis) <= 1e-9 &&
      vec(target).sub(vec(prior)).dot(axis) > 1e-9;
    if (!this.retainingTarget) this.previousTarget = target;
    this.last = sample;
    this.at = sample.inputAt;
    this.active = sample.active;
    this.jaw = sample.jawOpeningMm;
    return this.previousTarget!;
  }
}
