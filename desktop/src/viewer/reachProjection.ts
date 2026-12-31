/** Orthographic review of registered points. The microscope and its controls are left untouched. */
import {Vector3} from 'three';
import {changesAt, groupAt, type ReachGroup, type ReachMap, type ReachPoint} from '../sandbox-reach.ts';

export interface ReachCamera { yaw:number; pitch:number; scale:number; cut:number; panX:number; panY:number }
export const openingView:ReachCamera={yaw:0,pitch:0,scale:1,cut:0,panX:0,panY:0};
export interface ReachDot {
  x:number; y:number; depth:number; index:number; radius:number; group:ReachGroup; changes:boolean;
}
export const reachColours:Record<ReachGroup,string>={
  both:'#7abcf3', current:'#f0b963', saved:'#f0b963', neither:'#938399', unknown:'#b4b9b7',
};

export function projectOutline(map:ReachMap,camera:ReachCamera,width:number,height:number) {
  const pts=map.targets.ras.map(p=>new Vector3(...p));
  const centre=new Vector3();
  for(const p of pts)centre.add(p);
  centre.divideScalar(pts.length);
  const radial=Math.max(1,...pts.map(p=>p.distanceTo(centre)));
  const toward=new Vector3(...map.targets.corridor).normalize().negate();
  const up=Math.abs(toward.y)>.99?new Vector3(0,0,1):new Vector3(0,1,0);
  const side=up.clone().cross(toward).normalize().applyAxisAngle(up,camera.yaw);
  toward.applyAxisAngle(up,camera.yaw).applyAxisAngle(side,camera.pitch);
  const top=toward.clone().cross(side);
  const perMm=Math.max(.01, Math.min(width,height)*.435/radial*camera.scale);
  const ox=width/2+camera.panX, oy=height/2+camera.panY;
  const radius=Math.max(2.25,Math.min(18,map.targets.spacingMm*.34*perMm));
  const sites:ReachDot[]=pts.map((p,index)=>{
    p.sub(centre);
    return {x:ox+perMm*p.dot(side),y:oy-perMm*p.dot(top),depth:p.dot(toward),index,radius,
      group:groupAt(map,index),changes:changesAt(map,index)};
  });
  const ordered=sites.slice().sort((a,b)=>a.depth-b.depth);
  const back=ordered[0].depth, near=ordered[ordered.length-1].depth;
  const shown=near-(near-back)*camera.cut;
  function vector(axis:ReachPoint) {
    const v=new Vector3(...axis);
    return {x:v.dot(side),y:-v.dot(top),z:v.dot(toward)};
  }
  return {sites,ordered:ordered.filter(p=>p.depth<=shown+1e-8),back,near,vector,perMm};
}

export function pickDot(dots:ReachDot[],x:number,y:number) {
  // The last submitted point sits nearest the viewer. Prefer it over a hidden centre.
  let nearest:ReachDot|undefined,best=10;
  for(let i=dots.length-1;i>=0;i--){
    const d=dots[i],gap=Math.hypot(d.x-x,d.y-y);
    if(gap<=d.radius)return d.index;
    if(gap<best){best=gap;nearest=d;}
  }
  return nearest?.index;
}

/** Project a ray from the selected point out towards the handle. Clip its
 * length, never its slope. An end-on direction has no visible shaft. */
export function handleRay({x,y,radius}:ReachDot,v:{x:number;y:number;z:number},width:number,height:number) {
  const norm=Math.hypot(v.x,v.y);
  if(norm<.04)return {kind:'axial' as const,toward:v.z>0};
  const length=Math.min(width,height)*.35;
  const room=(pos:number,axis:number,extent:number)=>
    axis===0?Infinity:(axis>0?pos-14:extent-14-pos)/Math.abs(axis);
  const visible=Math.min(length,room(x,v.x,width),room(y,v.y,height));
  if(visible*norm<radius+19)return {kind:'short' as const};
  return {kind:'line' as const,x:x-v.x*visible,y:y-v.y*visible};
}
