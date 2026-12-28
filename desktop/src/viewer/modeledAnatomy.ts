import type {ViewerVolume} from './contracts';
import type {EngineSurfaceReference} from './engineImplicitSurface';
import type {OperativeVesselSurface} from './operativeVesselSurface';
export interface ModeledAnatomyIdentity {
  readonly source:ViewerVolume;
  readonly mappingKey:string;
  readonly surfaceReference?:EngineSurfaceReference;
  readonly delta?:{from:object;indices:readonly number[]};
  readonly token?:object;
  readonly modifiedIndices:readonly number[];
  readonly vesselSurfaces?:ReadonlyMap<string,OperativeVesselSurface>;
}
// Only modeledVolume registers derived source-owned states. An arbitrary
// displayIdentity or timeline index cannot admit a volume to resident updates.
const identities=new WeakMap<ViewerVolume,ModeledAnatomyIdentity>();
export function registerModeledAnatomy(source:ViewerVolume,volume:ViewerVolume,mappingKey:string,modifiedIndices:Iterable<number>|(()=>Iterable<number>),surfaceReference?:EngineSurfaceReference,vesselSurfaces?:ReadonlyMap<string,OperativeVesselSurface>,delta?:ModeledAnatomyIdentity["delta"]):void {
  if(volume.mri!==source.mri||volume.caseHash!==source.caseHash||JSON.stringify([volume.shape,volume.affine,volume.frame])!==JSON.stringify([source.shape,source.affine,source.frame]))
    throw Error('Modeled anatomy must retain its exact source image and grid');
  const count=source.mri.length,sorted=(values:Iterable<number>)=>{
    const indices=[...new Set(values)].sort((a,b)=>a-b);
    if(indices.some(index=>!Number.isInteger(index)||index<0||index>=count))throw Error('Invalid modeled anatomy change index');
    return Object.freeze(indices);
  };
  // A follow-up state is compared by its delta. Its whole effect union is sorted only when a comparison asks for it.
  let indices=typeof modifiedIndices==='function'?undefined:sorted(modifiedIndices);
  identities.set(volume,Object.freeze({source,mappingKey,surfaceReference,vesselSurfaces,
    get modifiedIndices(){return indices??=sorted((modifiedIndices as ()=>Iterable<number>)());},
    token:{},delta:delta&&Object.freeze({from:delta.from,indices:Object.freeze(delta.indices)})}));
}
export function modeledAnatomy(volume:ViewerVolume):ModeledAnatomyIdentity|undefined {return identities.get(volume);}
export function modeledSourceIdentity(volume:ViewerVolume):ViewerVolume|string {
  const source=identities.get(volume)?.source??volume;
  return source.displayIdentity??source;
}

/** An identity token, never a link to the previous volume or its masks.
 * On reset, eviction, coalescing or a seek, compare the entire effect union. */
export function modeledCandidates(a:ModeledAnatomyIdentity,b:ModeledAnatomyIdentity):readonly number[]{
  if(a.token&&a.token===b.delta?.from)return b.delta.indices;
  const before=a.modifiedIndices,after=b.modifiedIndices,candidates:number[]=[];
  for(let i=0,j=0;i<before.length||j<after.length;){
    const id=Math.min(before[i]??Infinity,after[j]??Infinity);
    candidates.push(id);
    if(before[i]===id)i++;
    if(after[j]===id)j++;
  }
  return candidates;
}
