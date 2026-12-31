/** One immutable prepared start, one instrument, two accepted directions. Indices are zero based. */
export type ReachPoint = [number, number, number];
export type ReachRequest = {
  caseHash:string; episodeId:string; slot:string; instrument:string; savedQuaternion:number[];
};
export type ReachGroup = 'both'|'current'|'saved'|'neither'|'unknown';
interface Structure {
  id:number; name:string; label:number; posed:boolean; material:string; provenance:string; poseProvenance?:string;
  cellsByOffset?:number[]; support?:'UNKNOWN';
}
interface Direction {
  name:string; axis:ReachPoint; quaternion:number[]; apertureMm:number;
  limits:Array<Array<number|null>>; shortMm:Array<number|null>;
  classification:string; firstFlip:number[];
  counts:{reachable:number; blocked:number; sensitive:number; unknown:number; nominalReachable:number};
}
export interface ReachMap {
  schema:'sandbox-reach-v1'; headline:string; frame:'RAS+ mm';
  start:{episodeId:string; caseHash:string; slot:string; pauseRevision:number}; instrument:string;
  targets:{ras:ReachPoint[]; retainedSamples:number[]; spacingMm:number; corridor:ReachPoint; provenance:Record<string,string>};
  structures:Structure[]; variants:Array<{structures:number[];mm:number}>; offsetsMm:number[];
  directions:[Direction,Direction];
  comparison:{
    reverses:boolean; reversalVariants:number[]; ties:number[]; sensitive:number;
    alwaysAOnly:number[]; alwaysBOnly:number[];
    byVariant:Array<{aOnly:number;bOnly:number;both:number;neither:number;unknown:number}>;
  };
}
export type ReachReply = {status:'map';map:ReachMap;cachedStart:boolean;prepareMs:number;measureMs:number}
  | {status:'refused';code:string;reason:string};
export type ReachFocus = {map:ReachMap; index:number};
export type ReachInspection = ReachFocus & {select:(index:number)=>void; close:()=>void};

export function sameReachStart(map:ReachMap, episodeId?:string, caseHash?:string) {
  return !!episodeId && !!caseHash && map.start.caseHash===caseHash && map.start.episodeId===episodeId;
}

export function groupAt(map:ReachMap, index:number, variant=0):ReachGroup {
  const a=map.directions[0].limits[variant]?.[index], b=map.directions[1].limits[variant]?.[index];
  if(a==null || b==null)return 'unknown';
  return a===0 ? b===0?'both':'current' : b===0?'saved':'neither';
}

export const changesAt=(map:ReachMap,index:number) => map.directions.some(d=>d.classification[index]==='S');

function shortName(name:string) {
  return name.replace(/ \((?:assumed|estimated)\)$/i,'').replace('Vessel (angiography)','Angiographic vessel');
}
export function structureName(structure:Structure) {
  const name=shortName(structure.name);
  if(!structure.posed)return name;
  return /galea|scalp|skin|subcutaneous/i.test(name)?'Folded scalp':/dura/i.test(name)?'Folded dura':
    /skull|bone|diplo/i.test(name)?'Bone flap':'Folded '+name.toLowerCase();
}

export function evidenceAt(map:ReachMap,structure:Structure) {
  const absent=map.offsetsMm.filter((_,i)=>structure.cellsByOffset?.[i]===0);
  const lost=absent.map(v=>(v<0?'−':'+')+Math.abs(v)+' mm').join(', ');
  const layer=shortName(structure.name);
  const name=structure.posed ? layer+' · '+structureName(structure).toLowerCase() : layer;
  return [name,structure.provenance,structure.posed?'assumed pose':null,
    structure.support==='UNKNOWN'?'retained support UNKNOWN':null,lost?'erased at '+lost:null].filter(Boolean).join(' · ');
}

export function variantName(map:ReachMap,index:number) {
  const v=map.variants[index];
  if(!v || !v.structures.length)return 'Original outline';
  const name=v.structures.length>1?'All estimates':structureName(map.structures[v.structures[0]-1]);
  return name+' '+(v.mm<0?'−':'+')+Math.abs(v.mm)+' mm';
}

export function rankingText(map:ReachMap) {
  const c=map.comparison;
  if(!c.reverses)return map.headline;
  const index=c.reversalVariants[0];
  return index==null?'The order reverses across variants. The original counts tie.':
    'The order reverses with '+variantName(map,index)+'.';
}

/** Identify the blocker with its own evidence. Only the posed body's location is assumed. */
export function stopAt(map:ReachMap,direction:0|1,index:number,variant=0) {
  const d=map.directions[direction], code=d.limits[variant]?.[index];
  if(code==null)return 'Vessel evidence UNKNOWN';
  if(code===0)return 'Reaches the point';
  const item=map.structures[Math.abs(code)-1];
  if(!item)return 'Obstacle UNKNOWN';
  const depth=variant===0?d.shortMm[index]:null;
  return [structureName(item),item.posed?'assumed pose':item.provenance,code>0?'tip':'shaft',
    depth==null?null:depth.toFixed(2)+' mm short'].filter(Boolean).join(' · ');
}

export function flipAt(map:ReachMap,direction:0|1,index:number) {
  const d=map.directions[direction], change=d.firstFlip[index];
  if(!change)return d.classification[index]==='?'||map.variants.length===1?'Sensitivity UNKNOWN':
    d.classification[index]==='R'?'Reaches in all variants':'Blocked in all variants';
  return variantName(map,change)+' → '+stopAt(map,direction,index,change);
}

export function nearestSite(map:ReachMap, point:readonly number[]) {
  let nearest=0, best=Infinity;
  map.targets.ras.forEach(([x,y,z],i)=>{
    const d=(x-point[0])**2+(y-point[1])**2+(z-point[2])**2;
    if(d<best){nearest=i;best=d;}
  });
  return nearest;
}

export function turnBetween(a:number[],b:number[]) {
  return Math.acos(Math.min(1,Math.max(-1,a.reduce((s,v,i)=>s+v*b[i],0))))*180/Math.PI;
}
