import * as THREE from 'three';
import type {OperativeSourceAsset} from '../operative-source-surfaces';
import type {Point3} from './coordinates';

interface BoreLocation {
  segmentIndex:number;
  fraction:number;
}

interface LateralBreach {
  id:string;
  station:BoreLocation;
  innerRasMm:Point3;
  outerRasMm:Point3;
  openingRadiusMm:number;
  sourceCell?:number|null;
  flowStatus:'assumed-research'|'unknown';
  sealFraction:number|null;
}

export interface VesselLumenSegment {
  id:string;
  sourcePathIndex:number;
  pointsRasMm:Point3[];
  lumenRadiiMm:number[];
  wallThicknessMm:number;
  sourceCells:(number|null)[];
  cut:{before:BoreLocation;after:BoreLocation}|null;
  lateralBreach?:LateralBreach|null;
  localizedEndClippingRevision?:1;
  continuity?:'intact-modeled-lumen'|'severed'|'source-wall-support-incomplete'|'source-wall-support-removed'|'source-wall-support-unresolved';
  unsupportedSpans?:number[];
  unresolvedSourceSpans?:number[];
}

interface Station {
  point:THREE.Vector3;
  radius:number;
  owner:number;
  ordinal:number;
}

const SIDES=16;
const MAX_JUNCTION_SUBDIVISIONS=3;

interface VesselPiece {
  stations:Station[];
  rim:'start'|'end'|null;
  cutNormal:THREE.Vector3|null;
  startRemoved?:boolean;
  endRemoved?:boolean;
}

function facingStation(stations:Station[],location:BoreLocation) {
  const {segmentIndex,fraction}=location;
  if(!Number.isInteger(segmentIndex)||segmentIndex<0||segmentIndex>=stations.length-1||
    !Number.isFinite(fraction)||fraction<0||fraction>1)throw Error('Invalid operative vessel bore location');
  const a=stations[segmentIndex],b=stations[segmentIndex+1];
  return {point:a.point.clone().lerp(b.point,fraction),radius:THREE.MathUtils.lerp(a.radius,b.radius,fraction),
    owner:fraction<=.5?a.owner:b.owner,ordinal:segmentIndex+fraction};
}

function cutPieces(segment:VesselLumenSegment):VesselPiece[] {
  const {pointsRasMm,lumenRadiiMm,wallThicknessMm,sourceCells,cut}=segment;
  if(pointsRasMm.length<2||lumenRadiiMm.length!==pointsRasMm.length||sourceCells.length!==pointsRasMm.length||
    !Number.isFinite(wallThicknessMm)||wallThicknessMm<=0)throw Error('Invalid operative vessel wall dimensions');
  const stations=pointsRasMm.map((point,index)=>{
    const radius=lumenRadiiMm[index],owner=sourceCells[index];
    if(point.length!==3||!point.every(Number.isFinite)||!Number.isFinite(radius)||radius<=0||
      (owner!==null&&(!Number.isInteger(owner)||owner<0||owner>2147483647)))throw Error('Invalid operative vessel wall station');
    return {point:new THREE.Vector3(...point),radius,owner:owner??-1,ordinal:index};
  });
  if(stations.some((station,i)=>i>0&&station.point.distanceToSquared(stations[i-1].point)<1e-12))
    throw Error('Duplicate operative vessel wall stations');
  if(!cut)return [{stations,rim:null,cutNormal:null}];
  const {before,after}=cut;
  const first=facingStation(stations,before),second=facingStation(stations,after);
  const a=before.segmentIndex+before.fraction,b=after.segmentIndex+after.fraction;
  const direction=second.point.clone().sub(first.point);
  if(a<=0||b>=stations.length-1||a>=b||direction.lengthSq()<1e-12)
    throw Error('Invalid operative vessel severed gap');
  const cutNormal=direction.normalize();
  return [{stations:[...stations.slice(0,Math.ceil(a)),first],rim:'end',cutNormal},
    {stations:[second,...stations.slice(Math.floor(b)+1)],rim:'start',cutNormal}];
}

function vesselPieces(segment:VesselLumenSegment):VesselPiece[] {
  if(segment.continuity==='source-wall-support-removed')return [];
  const pieces=cutPieces(segment);
  const unavailable=new Set([...(segment.unsupportedSpans??[]),...(segment.unresolvedSourceSpans??[])]);
  if(!unavailable.size)return pieces;
  return pieces.flatMap(piece=>{
    const {stations,rim,cutNormal}=piece;
    const retained:VesselPiece[]=[];
    let first=0;
    for(let i=1;i<=stations.length;i++){
      const stop=i===stations.length;
      if(!stop&&!unavailable.has(Math.floor((stations[i-1].ordinal+stations[i].ordinal)/2)))continue;
      if(i-first>=2){
        const retainedRim=(first===0&&rim==='start')||(stop&&rim==='end')?rim:null;
        retained.push({stations:stations.slice(first,i),rim:retainedRim,cutNormal:retainedRim?cutNormal:null,
          startRemoved:first>0,endRemoved:!stop});
      }
      first=i;
    }
    return retained;
  });
}

interface EndPlane {
  plane:THREE.Plane;
  firstSpan:number;
  pastLastSpan:number;
}

type BoreRange = {first:number;pastLast:number;bounds:THREE.Box3;children?:[BoreRange,BoreRange]};

/** Group consecutive spans so a positive lower bound can skip distant cones
 * without changing the order, pruning rule or values of the retained reduction. */
function boreRange(cones:readonly {bounds:THREE.Box3}[],first:number,pastLast:number):BoreRange {
  const bounds=new THREE.Box3();
  if(pastLast-first<=6){
    for(let i=first;i<pastLast;i++)bounds.union(cones[i].bounds);
    return {first,pastLast,bounds};
  }
  const middle=(first+pastLast)>>>1;
  const before=boreRange(cones,first,middle),after=boreRange(cones,middle,pastLast);
  bounds.union(before.bounds).union(after.bounds);
  return {first,pastLast,bounds,children:[before,after]};
}

function endPlane(segment:VesselLumenSegment,stations:Station[],side:'start'|'end',normal:THREE.Vector3):EndPlane {
  const spans=stations.length-1;
  const terminal=stations[side==='start'?0:spans];
  const plane=new THREE.Plane().setFromNormalAndCoplanarPoint(normal,terminal.point);
  if(segment.localizedEndClippingRevision!==1)return {plane,firstSpan:0,pastLastSpan:spans};
  const station=side==='start'?stations:stations.slice().reverse();
  let arc=0;
  let count=0;
  // Match the terminal collar of the continuous round cones in the engine.
  for(let i=0;i<spans;i++){
    const a=station[i],b=station[i+1];
    const reach=terminal.radius+Math.max(a.radius,b.radius)+2*segment.wallThicknessMm;
    if(arc>reach+1e-9)break;
    count++;
    arc+=a.point.distanceTo(b.point);
  }
  return side==='start'?{plane,firstSpan:0,pastLastSpan:count}:{plane,firstSpan:spans-count,pastLastSpan:spans};
}

function boundDistance(x:number,y:number,z:number,bounds:THREE.Box3) {
  const {min,max}=bounds;
  const dx=Math.max(min.x,Math.min(max.x,x))-x;
  const dy=Math.max(min.y,Math.min(max.y,y))-y;
  const dz=Math.max(min.z,Math.min(max.z,z))-z;
  return Math.sqrt(dx*dx+dy*dy+dz*dz);
}

function roundTubeDistance(segment:VesselLumenSegment,wallOffset:number) {
  const pieces=vesselPieces(segment).map(({stations,rim,cutNormal,startRemoved,endRemoved})=>{
    const cones=stations.slice(1).map((b,i)=>{
      const a=stations[i],axis=b.point.clone().sub(a.point);
      const length=axis.length(),dr=a.radius-b.radius;
      const slope=Math.sqrt(Math.max(0,1-(dr/length)**2));
      axis.divideScalar(length);
      const ra=a.radius+wallOffset,rb=b.radius+wallOffset;
      const bounds=new THREE.Box3().setFromPoints([a.point,b.point]).expandByScalar(Math.max(ra,rb));
      return {a:a.point,b:b.point,ra,rb,axis,length,dr,slope,bounds};
    });
    const planes:EndPlane[]=[];
    if(startRemoved)planes.push(endPlane(segment,stations,'start',cones[0].axis.clone().negate()));
    if(endRemoved)planes.push(endPlane(segment,stations,'end',cones.at(-1)!.axis));
    if(cutNormal&&rim)planes.push(endPlane(segment,stations,rim,rim==='start'?cutNormal.clone().negate():cutNormal));
    return {cones,planes,range:boreRange(cones,0,cones.length)};
  });
  const stack:BoreRange[]=[];
  const localEnds=segment.localizedEndClippingRevision===1;
  // The swept spheres of one span lie inside its expanded box. Leave a
  // conservative roundoff guard for the original subtraction of squared
  // distances before the square root in the cone test.
  let scale=1;
  for(const {range} of pieces)for(const p of [range.bounds.min,range.bounds.max])
    scale=Math.max(scale,Math.abs(p.x),Math.abs(p.y),Math.abs(p.z));
  const paddingFor=(x:number,y:number,z:number)=>{
    const magnitude=Math.max(scale,Math.abs(x),Math.abs(y),Math.abs(z));
    return magnitude<1e100?256*Math.sqrt(Number.EPSILON)*magnitude:Infinity;
  };
  const outsideBox=(x:number,y:number,z:number,padding:number,{min,max}:THREE.Box3)=>
    x<min.x-padding||x>max.x+padding||y<min.y-padding||y>max.y+padding||z<min.z-padding||z>max.z+padding;
  const evaluate=(point:THREE.Vector3,signOnly=false)=>{
    const {x,y,z}=point,padding=signOnly?paddingFor(x,y,z):Infinity;
    let d=Infinity;
    for(const {cones,planes,range} of pieces){
      let radial=Infinity;
      stack.push(range);
      while(stack.length){
        const {first,pastLast,bounds,children}=stack.pop()!;
        if(signOnly&&outsideBox(x,y,z,padding,bounds))continue;
        if(radial!==Infinity){
          const bound=boundDistance(x,y,z,bounds);
          if(bound>0&&bound>=radial)continue;
        }
        if(children){stack.push(children[1],children[0]);continue;}
        for(let i=first;i<pastLast;i++){
          const {a,b,ra,rb,axis,length,dr,slope,bounds}=cones[i];
          if(signOnly&&outsideBox(x,y,z,padding,bounds))continue;
          const bound=boundDistance(x,y,z,bounds);
          if(bound>0&&bound>=radial)continue;
          const ax=x-a.x,ay=y-a.y,az=z-a.z;
          const aDistance2=ax*ax+ay*ay+az*az;
          const along=ax*axis.x+ay*axis.y+az*axis.z;
          const side=Math.sqrt(Math.max(0,aDistance2-along*along));
          const region=along*slope-side*dr/length;
          let cone:number;
          if(slope===0||region>length*slope){
            const bx=x-b.x,by=y-b.y,bz=z-b.z;
            const bDistance=Math.sqrt(bx*bx+by*by+bz*bz)-rb;
            cone=slope===0?Math.min(Math.sqrt(aDistance2)-ra,bDistance):bDistance;
          }else if(region<0)cone=Math.sqrt(aDistance2)-ra;
          else cone=side*slope+along*dr/length-ra;
          if(localEnds)for(const {plane,firstSpan,pastLastSpan} of planes){
            if(i>=firstSpan&&i<pastLastSpan)cone=Math.max(cone,plane.distanceToPoint(point));
          }
          if(signOnly&&(localEnds||!planes.length)&&cone<0){stack.length=0;return -1;}
          radial=Math.min(radial,cone);
        }
      }
      if(!localEnds)for(const {plane} of planes)radial=Math.max(radial,plane.distanceToPoint(point));
      if(signOnly&&radial<0)return -1;
      d=Math.min(d,radial);
    }
    return d;
  };
  return Object.assign((point:THREE.Vector3)=>evaluate(point),{
    outside:(point:THREE.Vector3)=>evaluate(point,true)>=0,
    lowerBound:(point:THREE.Vector3)=>{
      const {x,y,z}=point,padding=paddingFor(x,y,z);
      let lower=Infinity;
      for(const {range} of pieces)lower=Math.min(lower,boundDistance(x,y,z,range.bounds));
      return lower-padding;
    },
  });
}

/** Signed distance to the continuous inner round cones used by the engine. */
export function operativeJoinedBore(segment:VesselLumenSegment) {
  return roundTubeDistance(segment,0);
}

type VesselField=(point:THREE.Vector3)=>number;
type JoinedBore=VesselField & Partial<ReturnType<typeof operativeJoinedBore>>;

/** Preserve the signed source skin's existing faces and tracks of displacement.
 * Only its supported samples can resolve to accepted mechanical owners. */
export function ordinaryVesselSourceExterior(segment:VesselLumenSegment,asset:NonNullable<OperativeSourceAsset['vessels']>,
  sourceFaces:readonly number[],retainedOwner:(cell:number)=>number|null,joins:JoinedBore[],
  unresolvedEnds:readonly [boolean,boolean]) {
  const first=asset.centrelineOffsets[segment.sourcePathIndex];
  const source=segment.pointsRasMm.map((_,i)=>new THREE.Vector3().fromArray(asset.centrelinePoints,3*(first+i)));
  const displacements=segment.pointsRasMm.map((p,i)=>new THREE.Vector3(...p).sub(source[i]));
  const spans=source.slice(1).map((b,i)=>{
    const axis=b.clone().sub(source[i]);
    const gradient=displacements[i+1].clone().sub(displacements[i]);
    return {a:source[i],axis,lengthSq:axis.lengthSq(),gradient};
  });
  const unknown=new Set(segment.unresolvedSourceSpans);
  const positions:number[]=[],normals:number[]=[],cells:number[]=[],unresolved:boolean[]=[],estimates=new Set<number>();
  const fullyEstimatedFaces=new Set<number>();
  const vertices=new Map<number,number>();
  const delta=new THREE.Vector3();
  const toLocalVertex=(vertex:number)=>{
    const mapped=vertices.get(vertex);
    if(mapped!==undefined)return mapped;
    const point=new THREE.Vector3().fromArray(asset.wallPositions,3*vertex);
    const normal=new THREE.Vector3().fromArray(asset.wallNormals,3*vertex);
    let nearest=0,along=0,distance=Infinity;
    for(const [i,{a,axis,lengthSq}] of spans.entries()){
      delta.subVectors(point,a);
      const t=lengthSq>0?THREE.MathUtils.clamp(delta.dot(axis)/lengthSq,0,1):0;
      const squared=delta.addScaledVector(axis,-t).lengthSq();
      if(squared<distance){nearest=i;along=t;distance=squared;}
    }
    const {axis,lengthSq,gradient}=spans[nearest];
    point.add(displacements[nearest]).addScaledVector(gradient,along);
    // Transform the source normal by the inverse transpose of the local
    // axial displacement gradient. Rigid translation keeps its original normal.
    const denominator=lengthSq+axis.dot(gradient);
    if(along>0&&along<1&&denominator>1e-10)normal.addScaledVector(axis,-normal.dot(gradient)/denominator).normalize();
    const index=cells.length;
    vertices.set(vertex,index);
    positions.push(...point.toArray()); normals.push(...normal.toArray());
    unresolved.push(unknown.has(nearest));
    cells.push(unresolved[index]?-1:retainedOwner(asset.wallCells[vertex])??-1);
    return index;
  };
  const indices=sourceFaces.map(toLocalVertex);
  for(let i=0;i<indices.length;i+=3){
    const a=unresolved[indices[i]],b=unresolved[indices[i+1]],c=unresolved[indices[i+2]];
    if(a||b||c)estimates.add(i/3);
    if(a&&b&&c)fullyEstimatedFaces.add(i/3);
  }
  const lining=operativeVesselWall(segment,joins,unresolvedEnds,false),offset=cells.length;
  for(const value of lining.geometry.getAttribute('position').array)positions.push(value);
  for(const value of lining.geometry.getAttribute('normal').array)normals.push(value);
  for(const value of lining.geometry.index!.array)indices.push(offset+value);
  for(const cell of lining.cells)cells.push(cell);
  lining.geometry.dispose();
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  geometry.setAttribute('normal',new THREE.Float32BufferAttribute(normals,3));
  geometry.setIndex(indices);
  geometry.userData.sourceExteriorTriangles=sourceFaces.length/3;
  geometry.userData.acceptedLiningTriangles=lining.innerTriangles;
  return {geometry,cells:Int32Array.from(cells),estimates,fullyEstimatedFaces,rimTriangles:0};
}

/** Keep the nonnegative side of a signed field, preserving wall ownership. */
function clipWallFaces(positions:number[],cells:number[],indices:number[],distance:VesselField,maxDepth:number,minSpanMm=0,
  outside=(point:THREE.Vector3)=>distance(point)>=0,lowerBound?:VesselField) {
  const vertices=Array.from({length:cells.length},(_,i)=>new THREE.Vector3().fromArray(positions,3*i));
  const initial=vertices.length;
  const distances=lowerBound?Array<number>(initial):vertices.map(distance);
  const lowerBounds:number[]=[];
  const lowerAt=(i:number)=>lowerBounds[i]??(lowerBounds[i]=lowerBound!(vertices[i]));
  const signed=(i:number)=>distances[i]??(distances[i]=distance(vertices[i]));
  const output:number[]=[];
  const probe=new THREE.Vector3();
  const append=(a:number,b:number,fraction:number,witness=true,signOnly=false)=>{
    const point=vertices[a].clone().lerp(vertices[b],fraction),i=cells.length;
    cells.push(cells[fraction<=.5?a:b]);
    positions.push(point.x,point.y,point.z);
    vertices.push(point);
    distances[i]=witness?(signOnly?(outside(point)?0:-1):distance(point)):NaN;
    return i;
  };
  const boundary=(a:number,b:number)=>{
    let lo=0,hi=1;
    const sign=distances[a]>=0;
    for(let i=0;i<7;i++){
      const mid=(lo+hi)*.5;
      if(outside(probe.copy(vertices[a]).lerp(vertices[b],mid))===sign)lo=mid;
      else hi=mid;
    }
    // A boundary vertex goes directly into output triangles; it is never a subdivision witness.
    return append(a,b,(lo+hi)*.5,false);
  };
  function refine(a:number,b:number,c:number,depth:number){
    const ab=vertices[a].distanceTo(vertices[b]),bc=vertices[b].distanceTo(vertices[c]),ca=vertices[c].distanceTo(vertices[a]);
    const span=Math.max(ab,bc,ca),leaf=depth===0||span<=minSpanMm;
    // A vertex farther than the longest edge from every supported box implies
    // the same nonnegative early exit as the full-distance witness.
    if(lowerBound&&depth===maxDepth&&Math.max(lowerAt(a),lowerAt(b),lowerAt(c))>span){output.push(a,b,c);return;}
    const da=signed(a),db=signed(b),dc=signed(c);
    const oa=da>=0,ob=db>=0,oc=dc>=0;
    if(oa&&ob&&oc&&(Math.max(da,db,dc)>=span||leaf)){output.push(a,b,c);return;}
    if(!oa&&!ob&&!oc&&(Math.min(da,db,dc)<=-span||leaf))return;
    if(leaf){
      const clipped:number[]=[];
      const triangle=[a,b,c];
      for(let i=0;i<3;i++){
        const from=triangle[i],to=triangle[(i+1)%3];
        if(distances[from]>=0)clipped.push(from);
        if((distances[from]>=0)!==(distances[to]>=0))clipped.push(boundary(from,to));
      }
      for(let i=1;i<clipped.length-1;i++)output.push(clipped[0],clipped[i],clipped[i+1]);
      return;
    }
    if(bc===span)[a,b,c]=[b,c,a];
    else if(ca===span)[a,b,c]=[c,a,b];
    // A midpoint at the last split only supplies a sign to its two leaf triangles.
    const i=append(a,b,.5,true,!!lowerBound&&depth===1);
    refine(a,i,c,depth-1);
    refine(i,b,c,depth-1);
  }
  for(let i=0;i<indices.length;i+=3)refine(indices[i],indices[i+1],indices[i+2],maxDepth);
  return output;
}

function lateralOpening(segment:VesselLumenSegment,breach:LateralBreach,neighborDistance:VesselField) {
  const {innerRasMm,outerRasMm,openingRadiusMm:radius,station,sourceCell}=breach;
  const {segmentIndex,fraction}=station;
  if(!Number.isInteger(segmentIndex)||segmentIndex<0||segmentIndex>=segment.pointsRasMm.length-1||!Number.isFinite(fraction)||
    fraction<0||fraction>1||![innerRasMm,outerRasMm].every(p=>p.length===3&&p.every(Number.isFinite))||
    !Number.isFinite(radius)||radius<=0)throw Error('Invalid operative lateral vessel opening');
  const inside=new THREE.Vector3(...innerRasMm),outside=new THREE.Vector3(...outerRasMm);
  const axis=outside.clone().sub(inside),length=axis.length();
  if(length<1e-6)throw Error('Invalid operative lateral vessel opening depth');
  axis.divideScalar(length);

  const pointOffset=new THREE.Vector3();
  const channel=(point:THREE.Vector3)=>{
    pointOffset.subVectors(point,inside);
    const station=THREE.MathUtils.clamp(pointOffset.dot(axis),0,length);
    return pointOffset.addScaledVector(axis,-station).length()-radius;
  };

  // Reverse the capsule's faces so the exposed channel faces into the new void.
  // Only the part inside the remaining annulus is rendered. There is no cap.
  const capsule=new THREE.CapsuleGeometry(radius,length,6,32,2);
  capsule.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),axis));
  capsule.translate(...inside.clone().lerp(outside,.5).toArray());
  const positions=Array.from(capsule.getAttribute('position').array),indices=Array.from(capsule.index!.array);
  capsule.dispose();
  for(let i=0;i<indices.length;i+=3)[indices[i+1],indices[i+2]]=[indices[i+2],indices[i+1]];
  const source=sourceCell===undefined?segment.sourceCells[segmentIndex+(fraction>.5?1:0)]:sourceCell;
  const cells=Array<number>(positions.length/3).fill(source??-1);
  const inner=operativeJoinedBore(segment),outer=roundTubeDistance(segment,segment.wallThicknessMm);
  const lining=clipWallFaces(positions,cells,indices,point=>Math.min(-outer(point),inner(point),neighborDistance(point)),3,radius*.15);
  return {radius,channel,positions,cells,lining};
}

/** Build the solid wall in physical RAS millimetres. Each accepted cut leaves
 * two facing annuli. An exact source junction can share geometric lumen with
 * another path without adding a hydraulic connection or terminal outlet. */
export function operativeVesselWall(segment:VesselLumenSegment,joins:JoinedBore[]=[],
  unresolvedEnds:readonly [boolean,boolean]=[false,false],includeExterior=true) {
  const {wallThicknessMm}=segment;
  const sections=vesselPieces(segment);
  const lateralBreach=segment.lateralBreach;
  const unresolved=[...(segment.unsupportedSpans??[]),...(segment.unresolvedSourceSpans??[])];
  const visibleBreach=lateralBreach&&!unresolved.includes(lateralBreach.station.segmentIndex)?lateralBreach:null;
  const sides=visibleBreach?48:SIDES;

  const positions:number[]=[];
  const indices:number[]=[];
  const cells:number[]=[];
  const transport=new THREE.Quaternion();
  let innerTriangles=0,rimTriangles=0;
  for(const section of sections){
    const {stations:run,rim,cutNormal,startRemoved,endRemoved}=section;
    const tangents=run.map((station,i)=>{
      if(cutNormal&&((i===0&&rim==='start')||(i===run.length-1&&rim==='end')))return cutNormal;
      const incoming=i>0?station.point.clone().sub(run[i-1].point).normalize():new THREE.Vector3();
      const outgoing=i<run.length-1?run[i+1].point.clone().sub(station.point).normalize():new THREE.Vector3();
      const tangent=incoming.add(outgoing);
      if(tangent.lengthSq()<1e-12)return station.point.clone().sub(run[i-1].point).normalize();
      return tangent.normalize();
    });
    const first=tangents[0];
    const radial=(Math.abs(first.z)<.9?new THREE.Vector3(0,0,1):new THREE.Vector3(0,1,0)).cross(first).normalize();
    const frames=tangents.map((tangent,i)=>{
      if(i>0)radial.applyQuaternion(transport.setFromUnitVectors(tangents[i-1],tangent));
      return {u:radial.clone(),v:tangent.clone().cross(radial)};
    });
    const planes:EndPlane[]=[];
    if(startRemoved||rim==='start')planes.push(endPlane(segment,run,'start',tangents[0].clone().negate()));
    if(endRemoved||rim==='end')planes.push(endPlane(segment,run,'end',tangents.at(-1)!));
    const storePoint=(point:THREE.Vector3,station:number)=>{
      for(const {plane,firstSpan,pastLastSpan} of planes){
        if(station<firstSpan||station>pastLastSpan)continue;
        const past=plane.distanceToPoint(point);
        if(past>0)point.addScaledVector(plane.normal,-past);
      }
      positions.push(...point.toArray());
    };
    const ring=(i:number,radius:number,axial=0)=>{
      const start=cells.length,{u,v}=frames[i],{point,owner}=run[i];
      const centre=point.clone().addScaledVector(tangents[i],axial);
      for(let k=0;k<sides;k++){
        const angle=2*Math.PI*k/sides;
        storePoint(centre.clone().addScaledVector(u,radius*Math.cos(angle)).addScaledVector(v,radius*Math.sin(angle)),i);
        cells.push(owner);
      }
      return start;
    };
    const strip=(a:number,b:number,reverse:boolean)=>{
      for(let k=0;k<sides;k++){
        const j=(k+1)%sides;
        if(reverse)indices.push(a+k,b+k,a+j,a+j,b+k,b+j);
        else indices.push(a+k,a+j,b+k,a+j,b+j,b+k);
      }
    };
    const outer=includeExterior?run.map((s,i)=>ring(i,s.radius+wallThicknessMm)):[];
    const inner=run.map((s,i)=>ring(i,s.radius));
    for(let i=1;i<run.length;i++){
      if(includeExterior)strip(outer[i-1],outer[i],false);
      strip(inner[i-1],inner[i],true);
      innerTriangles+=2*sides;
    }
    const roundedEnd=(i:number,side:number,previous:number,radius:number,inward:boolean)=>{
      for(let step=1;step<4;step++){
        const angle=Math.PI*step/8;
        const next=ring(i,radius*Math.cos(angle),side*radius*Math.sin(angle));
        if(side<0)strip(next,previous,inward);else strip(previous,next,inward);
        previous=next;
      }
      const pole=cells.length;
      storePoint(run[i].point.clone().addScaledVector(tangents[i],side*radius),i);
      cells.push(run[i].owner);
      for(let k=0;k<sides;k++){
        const a=previous+k,b=previous+(k+1)%sides;
        if((side<0)!==inward)indices.push(b,a,pole);else indices.push(a,b,pole);
      }
    };
    // The modeled volume can end while the unknown patient vessel continues.
    // These concentric ends represent finite geometric support, never ports.
    for(const [end,i,side] of [[0,0,-1],[1,run.length-1,1]] as const){
      if(!unresolvedEnds[end]||run[i].ordinal!==(end===0?0:segment.pointsRasMm.length-1))continue;
      if(includeExterior)roundedEnd(i,side,outer[i],run[i].radius+wallThicknessMm,false);
      roundedEnd(i,side,inner[i],run[i].radius,true);
      innerTriangles+=7*sides;
    }
    if(rim&&includeExterior){
      const i=rim==='start'?0:run.length-1;
      const r=run[i].radius;
      strip(ring(i,r+wallThicknessMm),ring(i,r),i===0);
      rimTriangles+=2*sides;
    }
  }
  const neighborDistance=(point:THREE.Vector3)=>joins.reduce((d,bore)=>Math.min(d,bore(point)),Infinity);
  const bounded=joins.every((bore):bore is ReturnType<typeof operativeJoinedBore>=>!!bore.outside&&!!bore.lowerBound)?joins:undefined;
  const outsideNeighbors=bounded?(point:THREE.Vector3)=>bounded.every(bore=>bore.outside(point)):undefined;
  const neighborLowerBound=bounded?(point:THREE.Vector3)=>{
    let lower=Infinity;
    for(const bore of bounded)lower=Math.min(lower,bore.lowerBound(point));
    return lower;
  }:undefined;
  let wallIndices=joins.length?clipWallFaces(positions,cells,indices,neighborDistance,MAX_JUNCTION_SUBDIVISIONS,0,outsideNeighbors,neighborLowerBound):indices;
  let breachLiningTriangles=0;
  if(visibleBreach&&sections.length){
    const {radius,channel,positions:liningPositions,cells:liningCells,lining}=lateralOpening(segment,visibleBreach,neighborDistance);
    wallIndices=clipWallFaces(positions,cells,wallIndices,channel,14,radius*.3);
    const vertexOffset=cells.length;
    positions.push(...liningPositions);
    cells.push(...liningCells);
    for(const i of lining)wallIndices.push(vertexOffset+i);
    breachLiningTriangles=lining.length/3;
  }
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  geometry.setIndex(wallIndices);
  geometry.computeVertexNormals();
  return {geometry,cells:Int32Array.from(cells),innerTriangles,rimTriangles,breachLiningTriangles};
}
