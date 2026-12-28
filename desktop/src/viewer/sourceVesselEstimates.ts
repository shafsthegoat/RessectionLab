import type {SourceVessels} from '../operative-source-surfaces';
import type {Shape3} from './coordinates';
import type {DecodedVacancy} from './operativeSourceScene';

export type DetachedVesselEstimate = {faces:number[]; cells:number[]};
type Topology = {component:Int32Array; faceCounts:Uint32Array};
const sourceTopology = new WeakMap<SourceVessels,Topology>();

function indexedTopology(asset:SourceVessels):Topology {
  const cached=sourceTopology.get(asset);
  if(cached)return cached;
  const component=Int32Array.from(asset.wallCells,(_,vertex)=>vertex);
  const root=(vertex:number)=>{
    while(component[vertex]!==vertex){
      component[vertex]=component[component[vertex]];
      vertex=component[vertex];
    }
    return vertex;
  };
  const indices=asset.wallTriangles;
  for(let i=0;i<indices.length;i+=3){
    const a=root(indices[i]);
    component[root(indices[i+1])]=a;
    component[root(indices[i+2])]=a;
  }
  for(let i=0;i<component.length;i++)component[i]=root(i);
  const faceCounts=new Uint32Array(component.length);
  for(let i=0;i<indices.length;i+=3)faceCounts[component[indices[i]]]++;
  const topology={component,faceCounts};
  sourceTopology.set(asset,topology);
  return topology;
}

/** Require every face of the original connected component to be an unresolved exterior estimate.
 * The original topology includes mixed-path faces and the coordinate check preserves split seams. */
export function detachedVesselEstimates(asset:SourceVessels,sourceFaces:readonly number[],fullyEstimatedFaces:ReadonlySet<number>,
  owner:Uint16Array,vesselRegions:ReadonlySet<number>):DetachedVesselEstimate[] {
  if(!fullyEstimatedFaces.size)return [];
  const {component,faceCounts}=indexedTopology(asset);
  const facesByComponent=new Map<number,number[]>();
  for(const face of fullyEstimatedFaces){
    const part=component[sourceFaces[3*face]], faces=facesByComponent.get(part);
    if(faces)faces.push(face);
    else facesByComponent.set(part,[face]);
  }
  const candidates=new Map<number,DetachedVesselEstimate>();
  for(const [part,faces] of facesByComponent){
    if(faces.length!==faceCounts[part])continue;
    const cells=new Set<number>();
    for(const face of faces)for(let corner=0;corner<3;corner++)cells.add(asset.wallCells[sourceFaces[3*face+corner]]);
    if([...cells].some(cell=>cell<0||cell>=owner.length||vesselRegions.has(owner[cell])))continue;
    if([...cells].some(cell=>owner[cell]!==0))candidates.set(part,{faces,cells:[...cells]});
  }
  if(!candidates.size)return [];
  // An indexed split at the exact same source position is evidence of a possible attachment.
  const positions=asset.wallPositions, coordinates=new Map<string,number>();
  const low=[Infinity,Infinity,Infinity],high=[-Infinity,-Infinity,-Infinity];
  const positionKey=(vertex:number)=>`${positions[3*vertex]},${positions[3*vertex+1]},${positions[3*vertex+2]}`;
  for(const [part,{faces}] of candidates)for(const face of faces)for(let corner=0;corner<3;corner++){
    const vertex=sourceFaces[3*face+corner],key=positionKey(vertex),other=coordinates.get(key);
    if(other!==undefined&&other!==part){
      candidates.delete(other);
      candidates.delete(part);
    }
    coordinates.set(key,part);
    for(let axis=0;axis<3;axis++){
      const value=positions[3*vertex+axis];
      low[axis]=Math.min(low[axis],value);
      high[axis]=Math.max(high[axis],value);
    }
  }
  if(!candidates.size)return [];
  for(let vertex=0;vertex<component.length;vertex++){
    if(!faceCounts[component[vertex]]||positions[3*vertex]<low[0]||positions[3*vertex]>high[0]||
      positions[3*vertex+1]<low[1]||positions[3*vertex+1]>high[1]||
      positions[3*vertex+2]<low[2]||positions[3*vertex+2]>high[2])continue;
    const part=coordinates.get(positionKey(vertex));
    if(part!==undefined&&part!==component[vertex])candidates.delete(part);
  }
  return [...candidates.values()];
}

/** Every tagged coordinate needs checked working vacancy. Every originally occupied tag also
 * needs explicit departure in the accepted ledger. Missing evidence preserves the estimate. */
export function vacatedVesselEstimate(estimate:DetachedVesselEstimate,owner:Uint16Array,departed:ReadonlySet<number>,
  vacancy:DecodedVacancy,grid:Shape3):boolean {
  const {low,shape,vacant}=vacancy, [,ny,nz]=grid;
  return estimate.cells.every(cell=>{
    if(owner[cell]&&!departed.has(cell))return false;
    const x=Math.floor(cell/(ny*nz))-low[0],y=Math.floor(cell/nz)%ny-low[1],z=cell%nz-low[2];
    return x>=0&&x<shape[0]&&y>=0&&y<shape[1]&&z>=0&&z<shape[2]&&vacant[(x*shape[1]+y)*shape[2]+z]===1;
  });
}
