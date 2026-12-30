import * as THREE from 'three';

/** The drawn form of each part of an instrument, carved out of the engine's own solid of that part.
 *
 * A part is a capsule: a segment a(x) to b(x), affine in the jaw opening x, and a radius (`surgical_tool_profiles.py`, native
 * `ToolPart`). Its surface is drawn along rays from that segment, never longer than the radius, so a form can only take metal
 * away. `instrumentForms.test.mjs` measures both directions on every profile: no drawn point lies more than OUTSIDE_MM outside
 * the solid (the contact law's own touching tolerance) and no point of the solid's surface lies more than INSIDE_MM from drawn
 * metal (one sub-sample of the tissue that stops against it). */
export const OUTSIDE_MM=.05, INSIDE_MM=.25;
/** What a form may take off: a little under INSIDE_MM, so that the facets of the mesh stay within it too. */
const CUT=.23;

type Point=[number,number,number];
export interface SolidPart {a0:Point;b0:Point;a1:Point;b1:Point;radius:number;role:string;form:string}
/** The exact tube that takes the place of the working capsules: the cannula of a sucker or the flat tip of the CUSA. */
export interface Tube {start:Point;end:Point;innerRadius:number;outerRadius:number;openBore?:boolean}
/** Colour (sRGB), metalness, roughness, and whether the place lights up while the engine drives the instrument. */
type Ink=readonly [color:string,metalness:number,roughness:number,lamp?:number];
const steel:Ink=['#d5dce0',.73,.24], bright:Ink=['#f1f5f6',.6,.2], satin:Ink=['#a4afb6',.6,.4], dull:Ink=['#6f7b84',.55,.45],
  groove:Ink=['#20262b',.2,.8], blue:Ink=['#2b62a6',.05,.38], sleeve:Ink=['#c3d6df',0,.42], gold:Ink=['#d2a848',.7,.3],
  flute:Ink=['#3f4a52',.5,.5], casing:Ink=['#7c8892',.35,.4], titanium:Ink=['#c3c8cb',.72,.28], lamp:Ink=['#3a3129',.1,.5,1];

/** Triangles of one part in its own frame: `local` is (across, along the tool's Y, along the axis from the point that `along`
 * weights between the two ends), so a part whose ends move with the jaws is placed again without being built again. */
export interface Piece {part:SolidPart;local:Float32Array;along:Float32Array;normal:Float32Array;ink:Uint8Array;count:number}
/** A ray from the axis: its direction, where it starts (0 at a, 1 at b) and the mm from b, negative on the body. */
interface Ray {x:number;y:number;t:number;u:number;z:number}
type Shape=(ray:Ray)=>number;

const TAU=2*Math.PI, inks=new Map<Ink,number[]>();
function inkBytes(ink:Ink){
  let bytes=inks.get(ink);
  if(!bytes){
    // The root keeps dark tones apart in eight bits; the shader squares it. The fourth byte says that an ink is given.
    const c=new THREE.Color(ink[0]);
    inks.set(ink,bytes=[Math.sqrt(c.r),Math.sqrt(c.g),Math.sqrt(c.b),0,ink[1],ink[2],ink[3]??0,0].map(v=>Math.round(255*v)));
  }
  return bytes;
}
const spanOf=(part:SolidPart,x=2)=>Math.hypot(...part.a0.map((a,i)=>part.b0[i]+x*part.b1[i]-a-x*part.a1[i]));

/** A grid of quads closed around its columns, creased where neighbours turn more than about 35 degrees. A vertex is
 * (across, up, along, weight of the far end). */
function sheet(part:SolidPart,rows:number,cols:number,vertex:(row:number,col:number)=>[number,number,number,number],
  ink:(row:number,col:number)=>Ink):Piece{
  const length=spanOf(part), grid=Array.from({length:rows},(_,i)=>Array.from({length:cols},(_,j)=>{
    const [x,y,d,u]=vertex(i,j);return {d,u,at:new THREE.Vector3(x,y,u*length+d)};
  }));
  const corner=(i:number,j:number)=>grid[i][(j+cols)%cols];
  const flat=Array.from({length:rows-1},(_,i)=>Array.from({length:cols},(_,j)=>corner(i+1,j+1).at.clone().sub(corner(i,j).at)
    .cross(corner(i+1,j).at.clone().sub(corner(i,j+1).at)).normalize()));
  const local:number[]=[],along:number[]=[],normal:number[]=[],inked:number[]=[],sum=new THREE.Vector3();
  const put=(i:number,j:number,qi:number,qj:number)=>{
    const {at,d,u}=corner(i,j);
    sum.set(0,0,0);
    for(const a of [i-1,i])if(a>=0&&a<rows-1)for(const b of [j-1,j]){
      const other=flat[a][(b+cols)%cols];if(other.dot(flat[qi][qj])>.82)sum.add(other);
    }
    sum.normalize();
    local.push(at.x,at.y,d);along.push(u);normal.push(sum.x,sum.y,sum.z);inked.push(...inkBytes(ink(qi,qj)));
  };
  const same=(i:number,j:number)=>corner(i,j).at.distanceToSquared(corner(i,j+1).at)<1e-10;
  for(let i=0;i<rows-1;i++)for(let j=0;j<cols;j++){
    if(!same(i,j))for(const [a,b] of [[i,j],[i,j+1],[i+1,j+1]])put(a,b,i,j);
    if(!same(i+1,j))for(const [a,b] of [[i,j],[i+1,j+1],[i+1,j]])put(a,b,i,j);
  }
  return {part,local:new Float32Array(local),along:new Float32Array(along),normal:new Float32Array(normal),
    ink:new Uint8Array(inked),count:along.length};
}

/** The capsule of `part`, cut back where `shape` is shorter than its radius. `rows` are fractions from a to b; with
 * `turnMm` the columns wind around the axis once in that length, so that a flute runs along them. */
function carve(part:SolidPart,{around=20,rows=[0,1],cap=5,turnMm=Infinity,shape,ink=steel}:{around?:number;rows?:readonly number[];
  cap?:number;turnMm?:number;shape?:Shape;ink?:Ink|((ray:Ray)=>Ink)}={}):Piece{
  const r=part.radius,length=spanOf(part),stations:{tilt:number;u:number}[]=[];
  for(let k=0;k<cap;k++)stations.push({tilt:-(1-k/cap)*Math.PI/2,u:0});
  for(const u of length>1e-9?rows:[1])stations.push({tilt:0,u});
  for(let k=1;k<=cap;k++)stations.push({tilt:k/cap*Math.PI/2,u:1});
  const ray=(row:number,col:number):Ray=>{
    const {tilt,u}=stations[row],c=Math.cos(tilt),z=(u-1)*length+r*Math.sin(tilt),angle=TAU*(col/around+z/turnMm);
    return {x:c*Math.cos(angle),y:c*Math.sin(angle),t:Math.sin(tilt),u,z};
  };
  return sheet(part,stations.length,around,(i,j)=>{
    const at=ray(i,j),reach=Math.max(0,Math.min(r,shape?.(at)??r));
    return [reach*at.x,reach*at.y,reach*at.t,at.u];
  },(i,j)=>{
    if(typeof ink!=='function')return ink;
    const p=ray(i,j+.5),q=ray(i+1,j+.5),x=p.x+q.x,y=p.y+q.y,t=p.t+q.t,n=Math.hypot(x,y,t)||1;
    return ink({x:x/n,y:y/n,t:t/n,u:(p.u+q.u)/2,z:(p.z+q.z)/2});
  });
}
/** Keep what lies behind a plane: its outward direction (across, up, along) and its distance from the axis (from b, when the
 * direction has a part along the axis). */
const clip=(x:number,y:number,t:number,distance:number):Shape=>ray=>{
  if(t&&ray.t<0)return Infinity;
  const n=Math.hypot(x,y,t),facing=(x*ray.x+y*ray.y+t*ray.t)/n;
  return facing>1e-6?Math.max(0,distance-(ray.t?0:t/n*ray.z))/facing:Infinity;
};
const both=(...shapes:Shape[]):Shape=>ray=>Math.min(...shapes.map(shape=>shape(ray)));
const flats=(half:number)=>both(clip(0,1,0,half),clip(0,-1,0,half));
const even=(n:number)=>Array.from({length:n+1},(_,i)=>i/n);
type Band=readonly [from:number,to:number];
const inBand=(z:number,[from,to]:Band)=>z>from-1e-9&&z<to+1e-9;
/** Rows of a body with a pair of edges at each band (mm from b), so that a groove or a colour has a sharp border. */
function banded(length:number,bands:readonly Band[],lip=.02){
  const rows=[0,1];
  for(const [from,to] of bands)for(const z of [from-lip,from,to,to+lip])if(z>-length&&z<0)rows.push(1+z/length);
  return rows.sort((a,b)=>a-b);
}
/** Which way a paired limb closes, across the tool: towards the other one. */
const inward=(part:SolidPart)=>(part.b1[0]||part.b0[0]||part.b0[1])>0?-1:1;

function shaft(part:SolidPart,{seam,powered,ink}:{seam:boolean;powered:boolean;ink:Ink}){
  // An indicator between two grooves, near the working end. It is dark until the engine drives the instrument.
  const light:Band=[-4,-3],ring:Band=[-4.35,-2.65],r=part.radius;
  // Two spring arms lie together in the shank of a paired instrument: a seam on each of its flat sides.
  const inSeam=(ray:Ray)=>seam&&Math.abs(ray.x)<.2;
  return carve(part,{around:seam?32:20,rows:banded(spanOf(part),powered?[ring,light]:[]),
    shape:ray=>r-(powered&&inBand(ray.z,ring)&&!inBand(ray.z,light)?.14:0)-(seam&&Math.abs(ray.x)<.1?.2:0),
    ink:ray=>powered&&inBand(ray.z,ring)?inBand(ray.z,light)?lamp:groove:inSeam(ray)?groove:ink});
}
/** Rings around `part` from (radius, mm along the axis after b) pairs, ordered so that the surface faces out. */
function lathe(part:SolidPart,profile:readonly (readonly [number,number])[],around:number,ink:Ink|((row:number,col:number)=>Ink)){
  return sheet(part,profile.length,around,(i,j)=>{
    const [rho,z]=profile[i],angle=TAU*j/around;return [rho*Math.cos(angle),rho*Math.sin(angle),z,1];
  },typeof ink==='function'?ink:()=>ink);
}
/** A flat slotted screw head on both sides of the hinge. */
function screw(part:SolidPart,radius:number,half:number){
  const rings=[[0,-half],[radius*.85,-half],[radius,.05-half],[radius,half-.05],[radius*.85,half],[0,half]];
  return sheet({...part,a0:part.b0,a1:part.b1},rings.length,24,(i,j)=>{
    const [rho,y]=rings[i],angle=-TAU*j/24;return [rho*Math.cos(angle),y,rho*Math.sin(angle),1];
  },(i,j)=>i===2||i!==1&&i!==3&&(j%12===4||j%12===5)?groove:bright);
}
/** The round strips of a paddle are one blade: flat faces, rounded borders. Its half thickness is the most that stays within
 * OUTSIDE_MM of the solid in the hollows between the strips, which is also within INSIDE_MM of their crests. */
function paddle(strips:readonly SolidPart[]){
  const [first]=strips,xs=strips.map(p=>p.b0[0]),low=Math.min(...xs),high=Math.max(...xs),r=first.radius;
  const pitch=(high-low)/Math.max(1,strips.length-1),h=Math.min(r,Math.sqrt((r+.9*OUTSIDE_MM)**2-pitch**2/4));
  const centre:SolidPart={...first,a0:[(low+high)/2,0,first.a0[2]],b0:[(low+high)/2,0,first.b0[2]]},wide=(high-low)/2+r-h;
  const border=Array.from({length:18},(_,k)=>{
    const side=k<9?1:-1,a=-Math.PI/2+Math.PI*(k%9)/8;return [side*(wide+h*Math.cos(a)),side*h*Math.sin(a)];
  });
  // (along, thickness, how far the border is drawn in), from the shank to the working edge.
  const round=[0,22.5,45,67.5,90].map(a=>[h*Math.sin(a*Math.PI/180),Math.cos(a*Math.PI/180),h*(1-Math.cos(a*Math.PI/180))]);
  const rows=[...round.map(([d,thick,back])=>[-d,thick,back]).reverse(),...round];
  return sheet(centre,rows.length,border.length,(i,j)=>{
    const [d,thick,back]=rows[i],[x,y]=border[j];return [x-Math.sign(x)*back,y*thick,d,i<round.length?0:1];
  },i=>i<round.length?satin:bright);
}
/** A jaw closes on its inner face. The crests of its teeth lie at the solid's own surface: what they touch is what the engine
 * holds; the valleys between them are cut back. */
function jaw(part:SolidPart,teeth:number,depth:number,{crest=satin,valley=groove,taper=0}:{crest?:Ink;valley?:Ink;taper?:number}={}){
  const r=part.radius,close=inward(part),rows=[0,.08],inValley=(u:number)=>u>.08&&((u-.08)/.92*teeth)%1<.5;
  for(let k=0;k<teeth;k++)for(const f of [.02,.48,.52,.98])rows.push(.08+.92*(k+f)/teeth);
  const sides=flats(r-Math.min(.12,.35*r)),top=clip(close,0,0,r-.02),bottom=clip(close,0,0,r-depth);
  return carve(part,{around:24,rows:[...rows,1],shape:ray=>Math.min(sides(ray),(!ray.t&&inValley(ray.u)?bottom:top)(ray),
    close*ray.x>0?r:r*(1-taper*ray.u)),
  ink:ray=>close*ray.x>.55&&!ray.t?inValley(ray.u)?valley:crest:steel});
}
/** Cutting edges wind around the head and stay at its radius; the flutes between them are cut back. */
function fluted(part:SolidPart,flutes:number,turnMm:number,around:number,rows:number,cap:number,flatEnds=false){
  const wave=({x,y,z}:Ray)=>.5+.5*Math.cos(flutes*(Math.atan2(y,x)-TAU*z/turnMm));
  return carve(part,{around,rows:even(rows),cap:flatEnds?1:cap,turnMm,shape:ray=>flatEnds&&ray.t?0:part.radius-CUT*wave(ray),
    ink:ray=>wave(ray)>.6?flute:wave(ray)>.25?dull:bright});
}
/** An open tube: outer wall, rim and bore. `marks` are places on the wall (mm behind the end) where its finish changes. */
function openTube(part:SolidPart,{start,end,innerRadius:ri,outerRadius:ro,openBore=true}:Tube,wall:readonly Ink[],marks:readonly number[]=[]){
  const axis:SolidPart={...part,a0:start,b0:end,a1:[0,0,0],b1:[0,0,0]},back=-spanOf(axis);
  const outer=[back,...marks,0].map(z=>[ro,z] as const),rim=outer.length;
  return lathe(axis,[[ri,back],...outer,[ri,0],openBore?[ri,back]:[0,0]],48,row=>row===0?dull:row<rim?wall[row-1]:row===rim?bright:groove);
}
/** The round end of a plain nozzle is cut to a rim around a dark mouth. */
function nozzle(part:SolidPart){
  const r=part.radius,length=spanOf(part),rim=r-.15,wide=Math.sqrt(r*r-rim*rim);
  return lathe(part,[[r,-length],[r,0],[.87*r,.48*r],[wide,rim],[.72*wide,rim],[.68*wide,rim-.08],[0,rim-.08]],24,row=>row>3?groove:row?bright:satin);
}

const gripBands:Record<string,readonly [count:number,from:number,to:number,width:number]>={
  // Fractions of the handle's length from the field, then the width of a groove in mm.
  'motor-handpiece':[9,.18,.55,1.1],'ultrasonic-handpiece':[3,.7,.8,1.4],'driver-grip':[3,.2,.8,1.5],'flat-handle':[12,.08,.32,1.2],
  'pencil-grip':[14,.06,.4,1],'spring-grip':[7,.4,.62,.9],'valve-grip':[3,.7,.82,1.2]};
function handle(part:SolidPart,instrument:string){
  const {form,radius:r}=part,length=spanOf(part),[count,from,to,width]=gripBands[form]??[0,0,0,0];
  const bands=Array.from({length:count},(_,i):Band=>{
    const z=-length*(1-from-(to-from)*i/Math.max(1,count-1));return [z-width/2,z+width/2];
  });
  const base=form==='ultrasonic-handpiece'?sleeve:form==='motor-handpiece'?casing:form==='driver-grip'||instrument==='needle_driver'?gold:
    /^(flat|pencil)/.test(form)?satin:steel;
  const cut=(ray:Ray)=>bands.some(band=>inBand(ray.z,band));
  return carve(part,{around:r>5?40:28,cap:r>5?7:5,rows:banded(length,bands),shape:ray=>r-(cut(ray)?.18:0),
    ink:ray=>cut(ray)?form==='motor-handpiece'?blue:dull:base});
}

/** What the pieces of an instrument do together: the jaws follow the opening, and of the two heads one is drawn, fluted at
 * rest and as the surface its edges sweep while the engine drives it. */
export type PieceGroup='body'|'handle'|'jaws'|'head'|'driven-head';
const plain:Partial<Record<string,(part:SolidPart,instrument:string)=>Piece>>={
  chuck:part=>carve(part,{around:36,shape:ray=>part.radius-(jawOfChuck(ray)?CUT:0),ink:ray=>jawOfChuck(ray)?groove:dull}),
  // The full round guard stops against the rim. Only the graduations change its finish.
  'guard-post':part=>{
    // Millimetre graduations from the flute's distal plane (local z=0).
    // The post continues past that plane to support the shoe.
    const length=spanOf(part),bands:Band[]=[];
    for(let mm=1;mm < -part.a0[2];mm++){
      const z=-mm-part.b0[2],half=mm%5?.075:.145;
      if(z-half>-length&&z+half<0)bands.push([z-half,z+half]);
    }
    return carve(part,{rows:banded(length,bands),
      ink:ray=>bands.some(band=>inBand(ray.z,band))?groove:bright});
  },
  'guard-foot':part=>carve(part,{ink:bright}),
  // Sliding ram and opposing fixed foot are both full collision capsules.
  'blunt-toe':(part,instrument)=>instrument==='bone_punch'
    ?carve(part,{around:28,rows:even(12),ink:ray=>ray.u===1?bright:ray.u>.8?groove:satin})
    :carve(part),
  // One cutting edge on the belly side, a full back, and a point cut back from it.
  'blade-heel':part=>blade(part,false),'blade-point':part=>blade(part,true),
  'scissor-edge':part=>{
    // The two blades slide on each other in the plane Y=0 and thin out towards their points.
    const r=part.radius,side=Math.sign(part.b0[1]),close=inward(part);
    return carve(part,{around:24,rows:even(6),shape:both(clip(0,-side,0,Math.abs(part.b0[1])),clip(0,side,0,r-.06),
      clip(close,side,0,r-.13),ray=>r*(1-.4*Math.max(0,ray.u-.4))),
    ink:ray=>close*ray.x>.35?bright:side*ray.y<-.6?satin:steel});
  },
  pivot:part=>screw(part,.45,.31),
  'forceps-arm':part=>arm(part,satin),'insulated-arm':part=>arm(part,blue),
  'serrated-jaw':part=>jaw(part,6,.2),'dressing-jaw':part=>jaw(part,9,.14),'gripping-cup':part=>jaw(part,3,CUT),
  'needle-jaw':part=>jaw(part,10,.08,{crest:gold,valley:gold}),'fine-jaw':part=>jaw(part,1,.05,{taper:.5,valley:satin}),
  'clip-seat':part=>jaw(part,2,CUT,{crest:blue,valley:blue}),
  electrode:(part,instrument)=>carve(part,{rows:even(3),ink:bright,shape:instrument==='bipolar_forceps'
    ?both(flats(part.radius-.06),ray=>part.radius*(1-.3*ray.u)):undefined}),
  'driver-bit':part=>carve(part,{around:32,ink:ray=>Math.abs(ray.x*ray.y)>.35?groove:satin,
    shape:ray=>part.radius-CUT*Math.min(1,4*(ray.x*ray.y)**2)}),
  'probe-tip':part=>{
    const collar:Band=[-1.6,-1.3];
    return carve(part,{rows:banded(spanOf(part),[collar]),shape:ray=>part.radius-(inBand(ray.z,collar)?.12:0),
      ink:ray=>ray.z<collar[0]?blue:ray.z<collar[1]?groove:bright});
  },
  'blunt-hook':part=>carve(part,{around:24,ink:bright,shape:flats(part.radius-.2)}),
  'irrigation-nozzle':nozzle,
};
const jawOfChuck=({x,y}:Ray)=>Math.cos(3*Math.atan2(y,x))>.88;
const arm=(part:SolidPart,ink:Ink)=>carve(part,{around:24,shape:flats(part.radius-Math.min(.17,.4*part.radius)),ink});
function blade(part:SolidPart,point:boolean){
  // Native blade revisions 2 and 3 already specify the 0.38 mm blank.
  // Carve the wider catalogue covers down to that stock at most. Removing
  // a fixed 0.23 mm per side from a 0.19 mm radius collapses both faces.
  const r=part.radius,keep=Math.min(r,Math.max(.19,r-CUT)),edge=Math.asin(keep/r);
  const bevel=(side:number)=>clip(-Math.sin(edge),side*Math.cos(edge),0,keep);
  return carve(part,{around:32,rows:even(4),cap:8,shape:both(flats(keep),bevel(1),bevel(-1),...(point?[clip(1,0,1,keep)]:[])),
    ink:ray=>ray.x<-.1?bright:satin});
}

export function instrumentPieces(parts:readonly SolidPart[],instrument:string,tube?:Tube):Record<PieceGroup,Piece[]>{
  const out:Record<PieceGroup,Piece[]>={body:[],handle:[],jaws:[],head:[],'driven-head':[]};
  const forms=new Set(parts.map(p=>p.form)),strips=parts.filter(p=>p.form==='paddle-strip'),flat=forms.has('flat-annular-tip');
  const flatEnds=!!tube&&(forms.has('side-cutter')||forms.has('fluted-burr'));
  if(strips.length)out.body.push(paddle(strips));
  const look={seam:forms.has('forceps-arm')||forms.has('scissor-edge'),ink:flat?sleeve:forms.has('insulated-arm')?blue:steel};
  const powered=/drill|craniotome|cusa|suction|irrigation|bipolar|probe/.test(instrument);
  for(const part of parts){
    const {form}=part,moves=[...part.a1,...part.b1].some(Boolean),group=moves?'jaws':handleForms.has(form)?'handle':'body';
    if(form==='paddle-strip')continue;
    if(tube&&flat&&part.role==='working'){
      // A dark witness line and a satin end keep the wall and its edge apart from behind the face.
      out.body.push(openTube(part,tube,[titanium,groove,satin],[-1.05,-.85]));
    }else if(tube&&!flat&&!flatEnds&&(form==='shaft'||form==='proximal-shank'||form.endsWith('lumen'))){
      // One open cannula from the mouth back to the handle.
      const [from,to]=[part.a0[2],part.b0[2]].sort((a,b)=>a-b);
      if(from<to)out[group].push(openTube(part,form.endsWith('lumen')?tube:{...tube,start:[0,0,from],end:[0,0,to]},[steel,lamp,steel],
        form==='shaft'?[-4,-3]:[]));
    }else if(form==='shaft'||form==='proximal-shank'){
      out[group].push(shaft(part,{...look,powered:powered&&form==='shaft'}));
      if(form==='shaft'&&forms.has('forceps-arm'))out.body.push(screw(part,.36,.33));
    }else if(form==='fluted-burr'&&!flatEnds){
      out.head.push(fluted(part,8,14,96,1,14));out['driven-head'].push(carve(part,{around:48,cap:14,ink:swept}));
    }else if(form==='side-cutter'||form==='fluted-burr'){
      const rows=Math.max(8,Math.round(spanOf(part)/.35));
      // A closed cylindrical cutter has one cap station per end, at the axis
      // on the face. Keep the guard and solid shaft as their own parts.
      out.head.push(form==='fluted-burr'?fluted(part,8,14,96,rows,5,true):fluted(part,4,6.5,48,rows,5,flatEnds));
      out['driven-head'].push(carve(part,{around:32,rows:even(rows),ink:swept,
        ...(flatEnds?{cap:1,shape:(ray:Ray)=>ray.t?0:part.radius}:{})}));
    }else out[group].push(plain[form]?.(part,instrument)??(group==='handle'?handle(part,instrument):carve(part)));
  }
  return out;
}
const swept=(ray:Ray)=>Math.floor(ray.z/.31)%2?satin:casing;
const handleForms=new Set(['proximal-shank','motor-handpiece','ultrasonic-handpiece','driver-grip','flat-handle','spring-grip',
  'lever-arm','valve-grip','pencil-grip','angled-neck','finger-loop']);

/** One buffer for the pieces that share a mesh, placed at a jaw opening. */
export function pieceGeometry(pieces:readonly Piece[],opening:number){
  const count=pieces.reduce((n,p)=>n+p.count,0),geometry=new THREE.BufferGeometry(),ink=new Uint8Array(8*count);
  let at=0;for(const piece of pieces){ink.set(piece.ink,8*at);at+=piece.count;}
  const packed=new THREE.InterleavedBuffer(ink,8);
  geometry.setAttribute('position',new THREE.BufferAttribute(new Float32Array(3*count),3));
  geometry.setAttribute('normal',new THREE.BufferAttribute(new Float32Array(3*count),3));
  geometry.setAttribute('instrumentInk',new THREE.InterleavedBufferAttribute(packed,4,0,true));
  geometry.setAttribute('instrumentSurface',new THREE.InterleavedBufferAttribute(packed,4,4,true));
  placePieces(geometry,pieces,opening);
  return geometry;
}
const X=new THREE.Vector3(1,0,0),Y=new THREE.Vector3(0,1,0),start=new THREE.Vector3(),span=new THREE.Vector3(),
  across=new THREE.Vector3(),up=new THREE.Vector3(),axis=new THREE.Vector3();
/** Write the pieces for a jaw opening into the buffers they already have. */
export function placePieces(geometry:THREE.BufferGeometry,pieces:readonly Piece[],opening:number){
  const position=geometry.getAttribute('position') as THREE.BufferAttribute,normal=geometry.getAttribute('normal') as THREE.BufferAttribute;
  const P=position.array,N=normal.array;let o=0;
  for(const {part,local,along,normal:n,count} of pieces){
    start.set(...part.a0).addScaledVector(span.set(...part.a1),opening);
    span.set(...part.b0).addScaledVector(axis.set(...part.b1),opening).sub(start);
    if(span.lengthSq()>1e-18)axis.copy(span).normalize();else axis.set(0,0,1);
    up.copy(Math.abs(axis.y)>.99?X:Y);up.addScaledVector(axis,-up.dot(axis)).normalize();across.crossVectors(up,axis);
    for(let i=0;i<count;i++,o+=3){
      const x=local[3*i],y=local[3*i+1],d=local[3*i+2],u=along[i],p=n[3*i],q=n[3*i+1],s=n[3*i+2];
      P[o]=start.x+span.x*u+across.x*x+up.x*y+axis.x*d;N[o]=across.x*p+up.x*q+axis.x*s;
      P[o+1]=start.y+span.y*u+across.y*x+up.y*y+axis.y*d;N[o+1]=across.y*p+up.y*q+axis.y*s;
      P[o+2]=start.z+span.z*u+across.z*x+up.z*y+axis.z*d;N[o+2]=across.z*p+up.z*q+axis.z*s;
    }
  }
  position.needsUpdate=normal.needsUpdate=true;
}
