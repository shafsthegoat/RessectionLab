/** A distance read off one scan pane by two clicks. It knows the pane's plane and the points, nothing of the engine, the labels or the plan; it is drawn in
 * the pane and nowhere else. While it is on, the pane shows MEASURE_SPAN_MM around the crosshair (`magnified`, mprFraming.ts). */
import {PLANE_AXES} from './coordinates.ts';
import type {Affine,Point3,SlicePlane} from './coordinates.ts';

export interface PaneMeasure {plane:SlicePlane;/** The crosshair the points were set at. */at:Point3;points:Point3[]}

/** The points that still hold: they belong to the crosshair they were set at, so a slice step or a pointer reading leaves none behind. */
export function measuredPoints(measure:PaneMeasure|null,cursor:Point3):Point3[]{
  return measure?.at.every((n,i)=>n===cursor[i])?measure.points:[];
}
/** The next click: a first point, a second one, or a new first. */
export function measureClick(measure:PaneMeasure,point:Point3,cursor:Point3):PaneMeasure{
  const points=measuredPoints(measure,cursor);
  return {plane:measure.plane,at:cursor,points:points.length===1?[points[0],point]:[point]};
}
export function measuredMm(plane:SlicePlane,[a,b]:Point3[]):number{
  const [u,v]=PLANE_AXES[plane];return Math.hypot(b[u]-a[u],b[v]-a[v]);
}
/** The volume's own sample spacing along the two axes of a plane: of each, the voxel axis that runs closest to it. */
export function planeSpacingMm(affine:Affine,plane:SlicePlane):[number,number]{
  const columns=[0,1,2].map(c=>[0,1,2].map(r=>affine[r][c])),length=(v:number[])=>Math.hypot(...v);
  return [PLANE_AXES[plane][0],PLANE_AXES[plane][1]].map(axis=>length(columns.reduce((best,v)=>Math.abs(v[axis])/length(v)>Math.abs(best[axis])/length(best)?v:best))) as [number,number];
}
const HOW='Click both edges.',SLANT='A slanted cut shows the skull thicker (about 15 % at 30°).';
/** What a reader has to know before believing the number, short enough to stay under the crosshair of a small pane. On CT bone is bright, on T2 the fluid is. */
export const measureHelp=(signal:string,ct:boolean)=>`${HOW} ${ct||/T2(?!.*FLAIR)/i.test(signal)?'':`${signal}: compact bone and the fluid under it are both dark, the inner edge is your judgement. `}${SLANT}`;
/** What the pane prints. */
export function measureText(plane:SlicePlane,points:Point3[],affine:Affine,help:string):string{
  if(points.length<2)return points.length?'Click the other edge.':help;
  const [u,v]=planeSpacingMm(affine,plane).map(n=>n.toFixed(1));
  return `${measuredMm(plane,points).toFixed(1)} mm in this plane, scan sampled at ${u===v?u:`${u} × ${v}`} mm`;
}
