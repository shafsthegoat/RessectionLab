/** Geometry preparation shared by the registered source scene and its workers. */
import type {SourceVessels} from '../operative-source-surfaces';
import type {Affine} from './coordinates';
import {ordinaryVesselSourceExterior, operativeJoinedBore, operativeVesselWall, type VesselLumenSegment} from './operativeVesselLumen.ts';
import {normalsToVoxel, rasToVoxel} from './sourceSurfaceGeometry.ts';

export type VesselMotionSource = {
  asset: SourceVessels; affine: Affine; owner?: Uint16Array; cellCount: number; vesselRegions: ReadonlySet<number>;
};
export type VesselMotionWall = {index:number; adjacent:number[]; unresolved:readonly [boolean,boolean]; exterior:boolean};
export type VesselMotionPlan = {walls:VesselMotionWall[]; paths:Map<number,VesselLumenSegment>; removed:ReadonlySet<number>};
export type VesselMotionBuffers = {
  index:number; positions:Float32Array; normals:Float32Array; indices:Uint16Array|Uint32Array; cells:Int32Array;
  rimTriangles:number; exterior?:{estimates:Set<number>; fullyEstimatedFaces:Set<number>; sourceTriangles:number; liningTriangles:number};
};

export function vesselFacesByPath(asset:SourceVessels) {
  const faces=new Map<number,number[]>(), {wallTriangles,wallSegment}=asset;
  for(let i=0;i<wallTriangles.length;i+=3){
    const a=wallTriangles[i],b=wallTriangles[i+1],c=wallTriangles[i+2],path=wallSegment[a];
    if(path>=asset.segmentKind.length||wallSegment[b]!==path||wallSegment[c]!==path)continue;
    const row=faces.get(path);
    if(row)row.push(a,b,c);else faces.set(path,[a,b,c]);
  }
  return faces;
}

export function vesselWallOwner(source:VesselMotionSource,removed:ReadonlySet<number>,cell:number|null):number|null {
  return cell===null||!Number.isInteger(cell)||cell<0||cell>=source.cellCount||removed.has(cell)||
    (source.owner!==undefined&&!source.vesselRegions.has(source.owner[cell]))?null:cell;
}

export function buildVesselMotion(source:VesselMotionSource,plan:VesselMotionPlan,faces?:ReadonlyMap<number,number[]>):VesselMotionBuffers[] {
  const {asset,affine}=source,{paths,removed,walls}=plan;
  const bores=new Map<number,ReturnType<typeof operativeJoinedBore>>();
  const bore=(index:number)=>{
    let joined=bores.get(index);
    if(!joined){joined=operativeJoinedBore(paths.get(index)!);bores.set(index,joined);}
    return joined;
  };
  const owner=(cell:number)=>vesselWallOwner(source,removed,cell);
  return walls.map(({index,adjacent,unresolved,exterior})=>{
    const segment=paths.get(index)!,joins=adjacent.map(bore);
    const result=exterior?ordinaryVesselSourceExterior(segment,asset,faces!.get(index)!,owner,joins,unresolved):
      {...operativeVesselWall(segment,joins,unresolved),estimates:undefined,fullyEstimatedFaces:undefined};
    const {geometry,cells,rimTriangles,estimates,fullyEstimatedFaces}=result;
    return {index,positions:rasToVoxel(geometry.getAttribute('position').array as Float32Array,affine),
      normals:normalsToVoxel(geometry.getAttribute('normal').array as Float32Array,affine),
      indices:geometry.getIndex()!.array as Uint16Array|Uint32Array,cells,rimTriangles,
      ...(estimates&&fullyEstimatedFaces?{exterior:{estimates,fullyEstimatedFaces,sourceTriangles:geometry.userData.sourceExteriorTriangles,
        liningTriangles:geometry.userData.acceptedLiningTriangles}}:{})};
  });
}
