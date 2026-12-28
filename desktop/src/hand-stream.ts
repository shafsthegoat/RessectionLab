import {Quaternion, Vector3} from 'three';
import type {SurgicalPose} from './surgical-types';
import {leash, steerGap} from './live-manipulation';

export type HandSample = SurgicalPose & {
  v: 1; source: string; slot: 'left'|'right'; seq: number; tMs: number; inputAt: number;
  kind: 'take'|'sample'|'end'; active: boolean; jawOpeningMm: number|null;
  action?: 'take'|'release'|'extract';
  // Only a take can set trial conditions. They never change a native bound.
  mapping?: 'absolute'|'incremental'|'return'; speedMmPerSecond?: 5|15; jawMotionRevision?: 1|2;
  poseSampleRevision?: 1|2;
};
export const gapMs = 120;

export function validSample(row: HandSample, generatedComparison = false) {
  if (!row || row.v !== 1 || !['left','right'].includes(row.slot) || typeof row.source !== 'string' || !row.source ||
      !Number.isSafeInteger(row.seq) || row.seq < 1 || !Number.isFinite(row.inputAt) || !Number.isFinite(row.tMs) || row.tMs < 0) return false;
  if (row.jawMotionRevision !== undefined && (row.kind !== 'take' || ![1,2].includes(row.jawMotionRevision))) return false;
  if (row.poseSampleRevision !== undefined && (row.kind !== 'take' || ![1,2].includes(row.poseSampleRevision))) return false;
  if (row.mapping !== undefined) {
    if (row.kind !== 'take') return false;
    const trial = generatedComparison && (row.mapping === 'absolute' || row.mapping === 'incremental');
    if (row.mapping !== 'return' && !trial) return false;
  }
  if (row.kind === 'end') return true;
  if (row.kind === 'take') {
    if (row.active !== false || row.jawOpeningMm !== null || row.action !== undefined ||
        ![5,15].includes(row.speedMmPerSecond ?? 5)) return false;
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
  private span = new Vector3();
  private offset = new Vector3();
  correct(delta: Vector3, before: Vector3, residual: Vector3) {
    if (delta.lengthSq() > 1e-16) {
      // A lateral tremor can make consecutive increments point the same way
      // even when the hand has reversed along the reach from its anchor.
      const returning = this.direction.dot(before) >= 0 && delta.dot(before) < 0;
      if ((returning || delta.dot(this.direction) < 0) && delta.dot(residual) < 0) {
        this.span.copy(before);
        this.offset.copy(residual);
      }
      this.direction.copy(delta);
    }
    const fraction = this.span.lengthSq() ? before.clone().add(delta).dot(this.span)/this.span.lengthSq() : 0;
    if (fraction <= 0) this.offset.setScalar(0);
    return this.offset.clone().multiplyScalar(Math.max(0,Math.min(1,fraction)));
  }
}

export class HandStream {
  timer?: ReturnType<typeof setTimeout>;
  private move = new ReturnPath();
  private spin = new ReturnPath();
  private last: SurgicalPose;
  private zero: SurgicalPose;
  private requested: SurgicalPose;
  active = false;
  jaw: number|null = null;
  sampleParameters?: {poseSampleRevision: 2; poseSampleAxes: number; poseSampleSeq: number};
  constructor(readonly take: HandSample, readonly anchor: SurgicalPose, public at = take.inputAt) {
    this.last = this.zero = take.position ? take : anchor;
    this.requested = anchor;
  }
  next(sample: HandSample, here: SurgicalPose) {
    const gap = steerGap(sample,this.last);
    if (gap.mm > 4 || gap.deg > 20+1e-6) return null;
    const dp = vec(sample).sub(vec(this.last)), dq = turn(rot(sample),rot(this.last));
    if (this.take.poseSampleRevision === 2) {
      // Compare consecutive device poses. A residual to the displayed tool
      // is not another reach. A turn alone cannot renew translation.
      const axes = (dp.lengthSq() > 1e-16 ? 1 : 0) | (dq.lengthSq() > 1e-16 ? 2 : 0);
      this.sampleParameters = {poseSampleRevision:2,poseSampleAxes:axes,poseSampleSeq:sample.seq};
    }
    const p = vec(sample).sub(vec(this.zero)).add(vec(this.anchor));
    const q = rot(sample).multiply(rot(this.zero).invert()).multiply(rot(this.anchor));
    if (this.take.mapping === 'incremental') {
      p.copy(vec(here).add(dp));
      q.copy(rotation(dq).multiply(rot(here)));
    } else if (this.take.mapping !== 'absolute') {
      const old = vec(this.requested), prev = rot(this.requested);
      p.sub(this.move.correct(dp,old.clone().sub(vec(this.anchor)),old.sub(vec(here))));
      q.premultiply(rotation(this.spin.correct(dq,turn(prev,rot(this.anchor)),turn(prev,rot(here)))).invert());
    }
    this.requested = {position:vec(sample).sub(vec(this.zero)).add(vec(this.anchor)).toArray(),
      quaternion:rot(sample).multiply(rot(this.zero).invert()).multiply(rot(this.anchor)).toArray()};
    this.last = sample;
    this.at = sample.inputAt;
    this.active = sample.active;
    this.jaw = sample.jawOpeningMm;
    return leash({position:p.toArray(),quaternion:q.toArray()},here);
  }
}
