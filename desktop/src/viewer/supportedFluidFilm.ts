import * as THREE from 'three';
import type {SurgicalView} from '../surgical-types';
import type {Affine,Point3} from './coordinates';
import {placeInSourceFrame} from './sceneGeometry.ts';

/** Displayed area, its corresponding rest position, and its owner-side normal, all in IJK. */
export type FluidFloorVertex=[number,number,number,number,number,number,number,number,number];
export type FluidFloorTriangle=[FluidFloorVertex,FluidFloorVertex,FluidFloorVertex];
export interface FluidFloorSource {
  triangles:readonly FluidFloorTriangle[];
  destination(owner:number):Point3|null;
}
type Polygon=FluidFloorVertex[];
type Plane=[number,number,number];
type AreaIntegral={area:number;minimum:number;middle:number;maximum:number;mean:number};
type Tile={surface:Polygon[];integrals:AreaIntegral[];floor:number;ceiling:number;capacity:number};
const EPS=1e-9;
const OWNER_SUBDIVISIONS=4;
const MAX_TILES=32;

function area(p:Polygon){
  if(p.length<3)return 0;
  const [x0,y0]=p[0];
  let sum=0;
  for(let i=0;i<p.length;i++){
    const [x,y]=p[i], [u,v]=p[(i+1)%p.length];
    sum+=(x-x0)*(v-y0)-(y-y0)*(u-x0);
  }
  return sum/2;
}

function between(a:FluidFloorVertex,b:FluidFloorVertex,t:number){
  return a.map((x,i)=>x+(b[i]-x)*t) as FluidFloorVertex;
}

function clip(p:Polygon, side:(v:FluidFloorVertex)=>number):Polygon {
  if(!p.length)return p;
  const values=p.map(side);
  if(values.every(v=>v>=0))return p;
  const out:Polygon=[];
  p.forEach((a,i)=>{
    const j=(i+1)%p.length, u=values[i], v=values[j];
    if(u>=0)out.push(a);
    if((u>0&&v<0)||(u<0&&v>0))out.push(between(a,p[j],u/(u-v)));
  });
  return out.length>=3?out:[];
}

function side(a:FluidFloorVertex,b:FluidFloorVertex,p:FluidFloorVertex){
  return (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);
}

function overlap(a:Polygon,b:Polygon){
  return b.reduce((p,v,i)=>clip(p,x=>side(v,b[(i+1)%b.length],x)),a);
}

function subtract(a:Polygon,b:Polygon){
  const outside:Polygon[]=[];
  for(let i=0;i<b.length&&a.length;i++){
    const v=b[i], w=b[(i+1)%b.length];
    const left=clip(a,x=>-side(v,w,x));
    if(area(left)>EPS)outside.push(left);
    a=clip(a,x=>side(v,w,x));
  }
  return outside;
}

function floorPlane([a,b,c]:FluidFloorTriangle):Plane {
  const u=[b[0]-a[0],b[1]-a[1],b[2]-a[2]],v=[c[0]-a[0],c[1]-a[1],c[2]-a[2]];
  const inverse=1/(u[0]*v[1]-u[1]*v[0]);
  const x=(u[2]*v[1]-u[1]*v[2])*inverse,y=(u[0]*v[2]-u[2]*v[0])*inverse;
  return [x,y,a[2]-x*a[0]-y*a[1]];
}

function altitude(p:FluidFloorVertex,[a,b,c]:Plane){return a*p[0]+b*p[1]+c;}

/** Finite area certification of rest + 0.75 normalized owner-normal, as used by cavity picking. */
function collectOwned(triangle:FluidFloorTriangle,destination:Point3,output:Polygon[],depth:number){
  if(area(triangle)<=EPS)return;
  const lower=triangle[0].map((x,i)=>Math.min(x,triangle[1][i],triangle[2][i]));
  const upper=triangle[0].map((x,i)=>Math.max(x,triangle[1][i],triangle[2][i]));
  const n0=lower.slice(6),n1=upper.slice(6);
  const least=Math.hypot(...n0.map((n,i)=>n*n1[i]>0?Math.min(Math.abs(n),Math.abs(n1[i])):0));
  const most=Math.hypot(...n0.map((n,i)=>Math.max(Math.abs(n),Math.abs(n1[i]))));
  let enclosed=true;
  for(let i=0;i<3;i++){
    const [lo,hi]=least<=EPS?[-1,1]:[
      Math.max(-1,Math.min(n0[i]/least,n0[i]/most,n1[i]/least,n1[i]/most)),
      Math.min(1,Math.max(n0[i]/least,n0[i]/most,n1[i]/least,n1[i]/most))];
    const minimum=lower[i+3]+.75*lo, maximum=upper[i+3]+.75*hi;
    if(maximum<destination[i]-.5||minimum>=destination[i]+.5)return;
    if(minimum<destination[i]-.5+EPS||maximum>destination[i]+.5-EPS)enclosed=false;
  }
  if(enclosed){output.push(triangle);return;}
  if(depth<=0)return;
  const [a,b,c]=triangle, ab=between(a,b,.5),bc=between(b,c,.5),ca=between(c,a,.5);
  for(const piece of [[a,ab,ca],[ab,b,bc],[ca,bc,c],[ab,bc,ca]] as FluidFloorTriangle[])
    collectOwned(piece,destination,output,depth-1);
}

function exposedTile(source:FluidFloorSource,cell:Point3,destination:Point3):Tile|null {
  const [x,y,z]=cell, parts:Array<{p:Polygon;plane:Plane}>=[];
  for(const triangle of source.triangles){
    if(triangle.every(p=>p[0]<x-.5)||triangle.every(p=>p[0]>x+.5)||
        triangle.every(p=>p[1]<y-.5)||triangle.every(p=>p[1]>y+.5))continue;
    const projected=area(triangle);
    if(Math.abs(projected)<=EPS)continue;
    let p=projected>0?triangle:triangle.slice().reverse();
    p=clip(p,v=>v[0]-x+.5);p=clip(p,v=>x+.5-v[0]);
    p=clip(p,v=>v[1]-y+.5);p=clip(p,v=>y+.5-v[1]);
    if(area(p)>EPS)parts.push({p,plane:floorPlane(triangle)});
  }
  const exposed:Polygon[]=[];
  parts.forEach(({p,plane},index)=>{
    let supported=clip(p,v=>v[2]-z+.5);
    supported=clip(supported,v=>z+.5-v[2]);
    let visible=area(supported)>EPS?[supported]:[];
    parts.forEach(({p:canopy,plane:top},other)=>{
      if(other===index||!visible.length)return;
      const diff=top.map((v,i)=>v-plane[i]) as Plane;
      visible=visible.flatMap(piece=>{
        const crossing=overlap(piece,canopy);
        if(area(crossing)<=EPS)return [piece];
        const blocked=clip(crossing,v=>altitude(v,diff)+EPS);
        return area(blocked)>EPS?subtract(piece,blocked):[piece];
      });
    });
    for(const piece of visible)for(let i=1;i+1<piece.length;i++)
      collectOwned([piece[0],piece[i],piece[i+1]],destination,exposed,OWNER_SUBDIVISIONS);
  });
  const total=exposed.reduce((sum,p)=>sum+area(p),0);
  if(total<=EPS||total>1+EPS)return null;
  const integrals=exposed.map(p=>{
    const [minimum,middle,maximum]=p.map(v=>v[2]).sort((a,b)=>a-b);
    return {area:area(p),minimum,middle,maximum,mean:(minimum+middle+maximum)/3};
  });
  const floor=Math.min(...integrals.map(v=>v.minimum)),ceiling=z+.5;
  return {surface:exposed,integrals,floor,ceiling,capacity:volume(integrals,ceiling)};
}

/** Exact projected-area integral under a horizontal plane on a linear triangle. */
function volume(pieces:AreaIntegral[],level:number){
  let sum=0;
  for(const {area,minimum,middle,maximum,mean} of pieces){
    if(level<=minimum)continue;
    if(level>=maximum){sum+=area*(level-mean);continue;}
    // Clip at a height between vertices by adding the filled corner or
    // removing the negative volume in the single unflooded corner.
    if(level<middle){
      const height=level-minimum;
      sum+=area*height**3/(3*(middle-minimum)*(maximum-minimum));
    }else{
      const height=maximum-level;
      sum+=area*(level-mean+height**3/(3*(maximum-minimum)*(maximum-middle)));
    }
  }
  return sum;
}

/** Opacity is normalized geometric thickness. Mixed composition is left neutral. */
export function fillFluidTile(tile:Tile,amount:number){
  if(!Number.isFinite(amount)||!(amount>0)||amount>tile.capacity)return null;
  let low=tile.floor,high=tile.ceiling;
  for(let step=0;step<40;step++){
    const level=(low+high)/2;
    if(volume(tile.integrals,level)<amount)low=level;
    else high=level;
  }
  const level=(low+high)/2;
  if(Math.abs(volume(tile.integrals,level)-amount)>1e-9)return null;
  return {level,wetted:tile.surface.map(p=>clip(p,v=>level-v[2])).filter(p=>area(p)>EPS)};
}

export function withinFluidIncidence(cameraDirection:THREE.Vector3,outwardRas:Point3){
  // Within 30° of the fixed gravity axis, the normal-incidence approximation
  // omits at most 15.5% of the parallel-layer chord. Grazing uses stock optics.
  return -(cameraDirection.x*outwardRas[0]+cameraDirection.y*outwardRas[1]+cameraDirection.z*outwardRas[2])>=Math.sqrt(3)/2;
}

export class SupportedFluidGeometry {
  private ownerSurface?:FluidFloorSource;
  private tiles=new Map<string,Tile|null>();

  /** Film over the supported wet cells. Every wet cell must be listed by the support (else the
   * binding is stale: null). A cell the engine does not certify (unsupported, overflow, canopy,
   * hardware, ambiguous) or whose amount exceeds its tile stays with the stock display. */
  update(view:SurgicalView,authority:FluidFloorSource,capacity:number,color?:THREE.ColorRepresentation){
    const support=view.fieldFilmSupportV1;
    const composition=view.fieldCompositionV1;
    if(!support||support.sceneId!==view.scene.sceneId||support.stateId!==view.stateId||
        composition?.sceneId!==support.sceneId||composition.stateId!==support.stateId||
        composition.revision!==1||(composition.source!==null&&composition.source!=='modeled-blood'))return null;
    const wet=new Set(Object.keys(view.fluid).filter(key=>view.fluid[key]>0));
    const listed=new Set(support.cells.map(([id])=>String(id)));
    if(listed.size!==support.cells.length||[...wet].some(id=>!listed.has(id)))return null;
    const rows=support.cells.filter(([id,owner,kind])=>wet.has(String(id))&&kind==='supported'&&owner!==null);
    if(rows.length>MAX_TILES)return null;
    if(this.ownerSurface!==authority){this.ownerSurface=authority;this.tiles.clear();}
    const [,ny,nz]=view.scene.shape, keys=new Set<string>(), attached:number[]=[];
    const positions:number[]=[],colors:number[]=[];
    let volumeMm3=0;
    for(const [id,owner] of rows){
      if(!Number.isSafeInteger(id)||!Number.isSafeInteger(owner))return null;
      const destination=authority.destination(owner!);
      if(!destination)continue;
      const key=`${id}:${owner}`;
      keys.add(key);
      if(!this.tiles.has(key)){
        const coordinates:Point3=[Math.floor(id/(ny*nz)),Math.floor(id/nz)%ny,id%nz];
        this.tiles.set(key,exposedTile(authority,coordinates,destination));
      }
      const tile=this.tiles.get(key),amount=view.fluid[String(id)];
      const film=tile&&fillFluidTile(tile,amount/capacity);
      if(!film)continue;
      attached.push(id);volumeMm3+=amount;
      for(const patch of film.wetted)for(let i=1;i+1<patch.length;i++)for(const vertex of [patch[0],patch[i],patch[i+1]]){
        positions.push(vertex[0],vertex[1],vertex[2]);
        colors.push(1,1,1,Math.min(1,Math.max(0,film.level-vertex[2])));
      }
    }
    for(const key of this.tiles.keys())if(!keys.has(key))this.tiles.delete(key);
    if(!positions.length)return null;
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
    geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,4));
    const material=new THREE.MeshBasicMaterial({color:composition.source==='modeled-blood'?'#7e1f1a':color??'#aeb9b5',
      vertexColors:true,transparent:true,depthWrite:false,
      polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1,side:THREE.DoubleSide,forceSinglePass:true});
    const mesh=new THREE.Mesh(geometry,material);
    mesh.name='field:supported-film';mesh.raycast=()=>{};
    placeInSourceFrame(mesh,view.scene.affine as Affine);
    return {mesh,attached:new Set(attached),volumeMm3,outward:support.outwardRas};
  }

  clear(){this.ownerSurface=undefined;this.tiles.clear();}
}
