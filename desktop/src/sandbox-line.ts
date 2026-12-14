// The planned incision of an intact Sandbox start as a line a hand can follow (docs/desktop-workflow.md, Sandbox, "Intact start"), and the
// aiming targets of the other opening tools. Pure geometry over the start's published `openingPlan` (RAS millimetres); nothing here touches
// React, the DOM or the bridge. The plan only guides the user's hand: every request that follows it is an ordinary `place`/`move`/`apply`
// goal that the engine admits or refuses, and the progress shown is the engine's own cut-edge count.
import {Matrix4, Quaternion, Vector3} from 'three';
import {bringLimits, orientAlong, standoffPose} from './sandbox.ts';
import type {BringPlan, HandPose, Vec3} from './sandbox.ts';

export interface PlannedLine {pointsRasMm: number[][]; thicknessMm?: number[]; tipDepthMm?: number[]; axisRas: number[]; corridorHalfWidthMm?: number; depthRangeMm?: number[]}
/** The published `integrated_rehearsal.openingPlan` of an intact start, as far as the desktop reads it. */
export interface OpeningPlan {
  pilotCenterRasMm?: readonly number[];
  incisionLine?: PlannedLine;
  burrPorts?: Array<{centerRasMm: number[]; axisRas: number[]; radiusMm?: number}>;
  kerfCourse?: {guardedPathRasMm?: number[][]; pointsRasMm?: number[][]; axisRas: number[]};
  duralSeam?: PlannedLine;
  flapGrip?: {pointRasMm: number[]; outwardRas: number[]; hingeAxisRas?: number[]};
  duraGrip?: {pointRasMm: number[]; outwardRas: number[]; hingeAxisRas?: number[]};
  boneGrip?: {pointRasMm: number[]; outwardRas: number[]};
}

export const lineLimits = {
  /** The tip is on the planned line (steering follows it) when its distance from the line, measured across the shaft axis, is within this. */
  captureMm: 4,
  /** ... and it is no more than this far above the skin along the axis. Withdrawing beyond it, or holding Alt, is free steering again. */
  releaseAboveMm: 8,
  /** The blade turns to the line's tangent only while at least this much shallower than the published tip depth: a blade turning at the full depth
   * sweeps into bone (the engine's incision test turns 0.3 mm shallower than the vertex depth). */
  turnMarginMm: .3,
  /** The flat's direction at a vertex is taken over this many vertices each side. */
  tangentReach: 3,
  /** The roll rate of a blade on the line (deg/s): slow enough that the turn stays inside the blade capsule. */
  rollDegPerSecond: 8,
};

/** Held-Alt state of the steering surface (free steering off the line); LiveManipulation writes it, the hand's card reads it. */
export const lineSteering = {free: false};

export interface IncisionLine {
  points: Vec3[]; tangents: Vec3[]; tipDepthMm: number[]; axis: Vec3; halfWidthMm: number; depthRangeMm: [number, number];
  /** Cumulative length along the polyline across the axis (mm), one per vertex. */
  alongMm: number[]; lengthMm: number;
}

const v3 = (v: readonly number[]) => new Vector3(v[0], v[1], v[2]);
const arr = (v: Vector3): Vec3 => [v.x, v.y, v.z];
const finite = (v: unknown, n: number): v is number[] => Array.isArray(v) && v.length === n && v.every(Number.isFinite);
const unitOf = (v: readonly number[]): Vector3 | null => { const t = v3(v); return t.lengthSq() > 1e-12 ? t.normalize() : null; };

/** The line from a published `incisionLine` (or null when the start publishes none or it is malformed). */
export function parseIncisionLine(source: PlannedLine | null | undefined): IncisionLine | null {
  if (!source || !Array.isArray(source.pointsRasMm) || source.pointsRasMm.length < 2 || !source.pointsRasMm.every(p => finite(p, 3)) || !finite(source.axisRas, 3)) return null;
  const axisV = unitOf(source.axisRas);
  if (!axisV) return null;
  const points = source.pointsRasMm.map(p => [...p] as Vec3), last = points.length - 1;
  const range: [number, number] = finite(source.depthRangeMm, 2) ? [source.depthRangeMm![0], source.depthRangeMm![1]] : [0, 8];
  const depth = Array.isArray(source.tipDepthMm) && source.tipDepthMm.length === points.length && source.tipDepthMm.every(Number.isFinite) ? source.tipDepthMm : points.map(() => range[1]);
  const across = (v: Vector3) => v.addScaledVector(axisV, -v.dot(axisV));
  const tangents = points.map((_, k) => {
    const ahead = across(v3(points[Math.min(k + lineLimits.tangentReach, last)]).sub(v3(points[Math.max(k - lineLimits.tangentReach, 0)])));
    return ahead.lengthSq() > 1e-12 ? arr(ahead.normalize()) : arr(across(v3(points[Math.min(k + 1, last)]).sub(v3(points[Math.max(k - 1, 0)]))).normalize());
  });
  const alongMm = [0];
  for (let k = 1; k <= last; k++) alongMm.push(alongMm[k - 1] + across(v3(points[k]).sub(v3(points[k - 1]))).length());
  return {points, tangents, tipDepthMm: depth.map(d => Math.min(d, range[1])), axis: arr(axisV), halfWidthMm: source.corridorHalfWidthMm ?? .5, depthRangeMm: range, alongMm, lengthMm: alongMm[last]};
}

export interface LineFix {
  /** The segment and the fraction along it of the nearest point of the line (across the axis). */
  index: number; u: number;
  /** That point on the skin (RAS mm), the flat's direction there and the published tip depth there. */
  point: Vec3; tangent: Vec3; tipDepthMm: number;
  /** Distance of the position from the line across the axis, and its depth along the axis from the skin point (positive inward). */
  lateralMm: number; depthMm: number;
  /** Distance along the line from its start. */
  along: number;
}

/** The nearest point of the line to a position, in the plane across the published axis. */
export function projectOnLine(line: IncisionLine, position: readonly number[]): LineFix {
  const axis = v3(line.axis), x = v3(position);
  const across = (v: Vector3) => v.clone().addScaledVector(axis, -v.dot(axis));
  const xl = across(x);
  let best = {index: 0, u: 0, d: Infinity};
  for (let i = 0; i + 1 < line.points.length; i++) {
    const a = across(v3(line.points[i])), b = across(v3(line.points[i + 1])), ab = b.clone().sub(a);
    const len2 = ab.lengthSq(), u = len2 > 1e-12 ? Math.max(0, Math.min(1, xl.clone().sub(a).dot(ab) / len2)) : 0;
    const d = xl.distanceTo(a.addScaledVector(ab, u));
    if (d < best.d) best = {index: i, u, d};
  }
  const {index, u} = best, a = v3(line.points[index]), b = v3(line.points[index + 1]);
  const point = a.clone().lerp(b, u);
  const tangent = v3(line.tangents[index]).lerp(v3(line.tangents[index + 1]), u).normalize();
  const tip = line.tipDepthMm[index] + (line.tipDepthMm[index + 1] - line.tipDepthMm[index]) * u;
  return {index, u, point: arr(point), tangent: arr(tangent), tipDepthMm: tip, lateralMm: best.d, depthMm: x.clone().sub(point).dot(axis),
    along: line.alongMm[index] + (line.alongMm[index + 1] - line.alongMm[index]) * u};
}

/** Whether a tip is held on the line: within `captureMm` across the axis and no more than `releaseAboveMm` above the skin. `free` (Alt held) is never captured. */
export function lineCaptured(line: IncisionLine, position: readonly number[], free = false): LineFix | null {
  if (free) return null;
  const fix = projectOnLine(line, position);
  return fix.lateralMm <= lineLimits.captureMm && fix.depthMm >= -lineLimits.releaseAboveMm ? fix : null;
}

/** The pose whose shaft (+z, toward the tip) is `axis` and whose flat (+x) lies along `flat` (the component of `flat` across the shaft). */
export function orientFlat(axis: readonly number[], flat: readonly number[]): HandPose['quaternion'] {
  const z = unitOf(axis)!, f = v3(flat), x = f.addScaledVector(z, -f.dot(z));
  if (x.lengthSq() < 1e-12) return orientAlong(arr(z));
  x.normalize();
  const y = z.clone().cross(x);
  return new Quaternion().setFromRotationMatrix(new Matrix4().makeBasis(x, y, z)).normalize().toArray() as HandPose['quaternion'];
}

/** The request of a hand that follows the line: the free request projected onto the line (the corridor, not the plane), its depth held between the
 * skin side and the published tip depth (never beyond the declared depth range), the blade's flat along the line's tangent while it is shallow and the
 * accepted orientation otherwise. `moving` (planar input this update) limits the depth to the travel depth. `depthMm` is the hand's own depth along the axis (the caller adds only what W, S or the wheel asked for: a drag across
 * a tilted image plane moves the free request along the axis too, and that must not become depth). Null when the request is not on the line (free steering). */
export function followLine(line: IncisionLine, request: HandPose, accepted: HandPose, free = false, depthMm?: number, moving = false): HandPose | null {
  if (!lineCaptured(line, request.position, free)) return null;
  const fix = projectOnLine(line, request.position);
  const deepest = Math.min(fix.tipDepthMm, line.depthRangeMm[1]);
  // Along the line the blade travels `turnMarginMm` shallower than the published tip depth (the engine's own incision test does), so it can turn with the line; a
  // hand that is not moving along it may stand at the full tip depth.
  const depth = Math.min(depthMm ?? fix.depthMm, moving ? deepest - lineLimits.turnMarginMm : deepest);
  const position = arr(v3(fix.point).addScaledVector(v3(line.axis), depth));
  const shallow = depth <= deepest - lineLimits.turnMarginMm;
  return {position, quaternion: shallow ? orientFlat(line.axis, fix.tangent) : [...accepted.quaternion] as HandPose['quaternion']};
}

/** The cut part of the planned line from the engine's own seam-edge count: the share of the edges is the share of the line. */
export function incisionProgress(line: IncisionLine, cutEdges: number | null | undefined, seamEdges: number | null | undefined): {cutMm: number; totalMm: number} | null {
  if (cutEdges == null || !seamEdges || seamEdges <= 0) return null;
  return {cutMm: line.lengthMm * Math.min(cutEdges, seamEdges) / seamEdges, totalMm: line.lengthMm};
}

/** The line on the hand's card: where the tip is and how much the engine says is cut. */
export function lineCardText(onLine: boolean, progress: {cutMm: number; totalMm: number} | null): string | null {
  if (!onLine && !progress) return null;
  const done = progress ? ` · ${Math.round(progress.cutMm)} of ${Math.round(progress.totalMm)} mm cut` : '';
  return (onLine ? 'On the planned incision' : 'Planned incision') + done;
}

// --- the bring targets of the opening tools -------------------------------------------------------------------------------------
export type OpeningTargetKind = 'planned-incision' | 'burr-port' | 'kerf-course' | 'dural-seam' | 'flap-grip' | 'bone-grip' | 'dura-grip';
export const openingTargetText: Record<OpeningTargetKind, string> = {'planned-incision': 'planned incision', 'burr-port': 'burr port', 'kerf-course': 'start of the kerf course',
  'dural-seam': 'start of the dural seam', 'flap-grip': 'grip of the scalp flap', 'bone-grip': 'grip of the bone flap', 'dura-grip': 'grip of the dural flap'};
export interface OpeningTarget {kind: OpeningTargetKind; point: Vec3; axis: Vec3; flat: Vec3; standoffMm: number}

const perpendicular = (axis: Vector3) => axis.clone().cross(Math.abs(axis.x) < .9 ? new Vector3(1, 0, 0) : new Vector3(0, 1, 0)).normalize();
const lineStart = (line: IncisionLine, kind: OpeningTargetKind, pointer: readonly number[] | null | undefined): OpeningTarget => {
  const fix = pointer && pointer.length === 3 && pointer.every(Number.isFinite) ? projectOnLine(line, pointer) : null;
  const k = fix ? fix : {point: line.points[0], tangent: line.tangents[0]};
  return {kind, point: k.point, axis: line.axis, flat: k.tangent, standoffMm: bringLimits.standoffMm};
};

/** Where the opening tool `tool` is aimed on this plan, the way the engine's own opening test aims it (tests/test_sandbox_intact_start.py): the scalpel at the
 * nearest point of the incision to the pointer (the line's start without one), the drill on the burr port's axis, the craniotome at the start of the
 * guarded kerf course, the dural scissors at the seam's start, the forceps and flap holder at the published grips. Null for any other tool or plan. */
export function openingTarget(plan: OpeningPlan | null | undefined, tool: string | undefined, pointer?: readonly number[] | null): OpeningTarget | null {
  if (!plan || !tool) return null;
  if (tool === 'scalpel') { const line = parseIncisionLine(plan.incisionLine); return line ? lineStart(line, 'planned-incision', pointer) : null; }
  if (tool === 'dural_scissors') { const line = parseIncisionLine(plan.duralSeam); return line ? lineStart(line, 'dural-seam', pointer) : null; }
  if (tool === 'cranial_drill') {
    const port = plan.burrPorts?.[0], axis = port && finite(port.axisRas, 3) ? unitOf(port.axisRas) : null;
    if (!port || !axis || !finite(port.centerRasMm, 3)) return null;
    // The engine test starts the drill 1.3 mm outside the outer table on the port's axis, then drives in.
    return {kind: 'burr-port', point: arr(v3(port.centerRasMm).addScaledVector(axis, -1.3)), axis: arr(axis), flat: arr(perpendicular(axis)), standoffMm: bringLimits.standoffMm};
  }
  if (tool === 'craniotome') {
    const path = plan.kerfCourse?.guardedPathRasMm, axis = plan.kerfCourse && finite(plan.kerfCourse.axisRas, 3) ? unitOf(plan.kerfCourse.axisRas) : null;
    if (!path || path.length < 2 || !axis || !path.every(p => finite(p, 3))) return null;
    // The foot trails the travel: the flat is the course's backward direction at the start; the cutter waits 20 mm out, up the burr hole.
    return {kind: 'kerf-course', point: [...path[0]] as Vec3, axis: arr(axis), flat: arr(v3(path[0]).sub(v3(path[1]))), standoffMm: 20};
  }
  const grip = tool === 'bone_flap_holder' ? plan.boneGrip : tool === 'membrane_forceps' || tool === 'tumor_forceps' ? plan.flapGrip : null;
  if (grip && finite(grip.pointRasMm, 3) && finite(grip.outwardRas, 3)) {
    const down = unitOf(grip.outwardRas.map(v => -v));
    const hinge = 'hingeAxisRas' in grip && finite(grip.hingeAxisRas, 3) ? grip.hingeAxisRas : null;
    if (down) return {kind: tool === 'bone_flap_holder' ? 'bone-grip' : 'flap-grip', point: [...grip.pointRasMm] as Vec3, axis: arr(down),
      flat: hinge ? [...hinge] as Vec3 : arr(perpendicular(down)), standoffMm: bringLimits.standoffMm};
  }
  return null;
}

/** The `BringPlan` that takes the hand to a target: the stand-off `standoffMm` clear of it along the tool's own axis, the flat set as published. */
export function targetBringPlan(target: OpeningTarget): BringPlan {
  const quaternion = orientFlat(target.axis, target.flat);
  return {source: target.kind, approach: 'prepared', point: [...target.point] as Vec3, standoff: standoffPose(target.point, {axis: target.axis, quaternion}, target.standoffMm),
    clear: null, marginFraction: null, deviationDeg: 0};
}
