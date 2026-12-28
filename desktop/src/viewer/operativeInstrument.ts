import * as THREE from 'three';
import {instrumentPieces,pieceGeometry,placePieces,type Piece,type PieceGroup,type SolidPart,type Tube} from './instrumentForms.ts';
import type {SurgicalTool, SurgicalSlot} from '../surgical-types';

type Shade = THREE.MeshStandardMaterial;
type Point = [number,number,number];

/** Nearest drawn triangle of a hand instrument. Use the installed mesh, including
 * the actual jaw aperture. A hidden parent or a hidden alternate head contributes
 * no surface. Raycaster by itself includes invisible children. */
export function instrumentHit(ray: THREE.Raycaster, slots: ReadonlyMap<string,{group:THREE.Group}>, planes: readonly THREE.Plane[]) {
  let first: {slot:string; point:Point; distance:number}|null=null;
  for(const [slot,{group}] of slots){
    let visible=true;
    group.traverseAncestors(parent=>{if(!parent.visible)visible=false;});
    if(!visible)continue;
    const shown:THREE.Mesh[]=[];
    group.traverseVisible(child=>{
      if(child instanceof THREE.Mesh && child.material.visible)shown.push(child);
    });
    const hit=ray.intersectObjects(shown,false).find(h=>planes.every(p=>p.distanceToPoint(h.point)>=0));
    if(hit&&(!first||hit.distance<first.distance))first={slot,point:hit.point.toArray(),distance:hit.distance};
  }
  return first;
}

/** Two broad strip reflections in the microscope housing. Evaluate on the
 * drawn normal so the highlights follow the metal through roll and pitch.
 * Share the same program with the warm-up meshes on the microscope pass.
 * An instrument's own meshes give colour, metalness, roughness and lamp for each
 * of their faces; a mesh without them keeps its material (the alpha of an absent
 * attribute is one). */
export function instrumentFinish(m:Shade){
  m.onBeforeCompile=shader=>{
    shader.vertexShader='attribute vec4 instrumentInk,instrumentSurface;varying vec4 vInk,vSurface;\n'+shader.vertexShader
      .replace('#include <begin_vertex>','#include <begin_vertex>\nvInk=vec4(instrumentInk.rgb*instrumentInk.rgb,instrumentInk.a);vSurface=instrumentSurface;');
    shader.fragmentShader='varying vec4 vInk,vSurface;\n'+shader.fragmentShader
      .replace('#include <color_fragment>','#include <color_fragment>\nif(vInk.a<.5)diffuseColor.rgb=vInk.rgb;')
      .replace('#include <roughnessmap_fragment>','#include <roughnessmap_fragment>\nif(vInk.a<.5)roughnessFactor=vSurface.g;')
      .replace('#include <metalnessmap_fragment>','#include <metalnessmap_fragment>\nif(vInk.a<.5)metalnessFactor=vSurface.r;')
      .replace('#include <emissivemap_fragment>','#include <emissivemap_fragment>\nif(vInk.a<.5)totalEmissiveRadiance*=vSurface.b;')
      .replace('#include <opaque_fragment>', `
      vec3 reflected=reflect(-normalize(vViewPosition),normal);
      float strip=dot(reflected,vec3(.89,.44,.1));
      float panel=1.-smoothstep(.035,.18,abs(strip+.38));
      float edge=1.-smoothstep(.0,.12,abs(strip-.68));
      outgoingLight+=metalnessFactor*diffuseColor.rgb*(panel*.85+edge*.52);
      #include <opaque_fragment>`);
  };
  return m;
}

export function annularInstrumentShell(length:number, inner:number, outer:number):THREE.LatheGeometry {
  const lower=-length/2,upper=length/2;
  return new THREE.LatheGeometry([new THREE.Vector2(inner,lower),new THREE.Vector2(outer,lower),
    new THREE.Vector2(outer,upper),new THREE.Vector2(inner,upper),new THREE.Vector2(inner,lower)],32);
}

/** The V4 research tube fits the stock axial shaft and ends at the working centre. */
export function checkedCusaShaft(tool: SurgicalTool, slot: SurgicalSlot) {
  const parts = tool.physicalProfile?.parts;
  if (tool.id !== 'cusa' || tool.physicalProfile?.profileId !== 'cusa' || !parts || parts.length !== slot.contactGeometry?.length) return false;
  const shaft = slot.contactGeometry[parts.indexOf('shaft')];
  const working = slot.contactGeometry[parts.indexOf('aspiration-lumen')];
  return shaft?.part === 'shaft' && shaft.radiusMm === .5 && shaft.a[0] === 0 && shaft.a[1] === 0 && shaft.a[2] === -40 && shaft.b.every(v => v === 0)
    && working?.part === 'working' && working.radiusMm === 1.5 && working.a.every(v => v === 0) && working.b.every(v => v === 0);
}

export type CusaTipDescriptor={revision:2|3;outerRadiusMm:number;innerRadiusMm:number;exactLengthMm:number;faceLocal:Point;axisLocal:Point};

/** The engine's flat-tip descriptor when it is complete and consistent, else undefined (no flat tube is drawn). */
export function cusaTipDescriptor(slot:SurgicalSlot):CusaTipDescriptor|undefined{
  const tip=(slot as SurgicalSlot&{cusaTip?:Partial<CusaTipDescriptor>}).cusaTip;
  if(!tip||(tip.revision!==2&&tip.revision!==3))return undefined;
  const finite=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v);
  const vector=(v:unknown)=>Array.isArray(v)&&v.length===3&&v.every(finite);
  const ro=tip.outerRadiusMm,ri=tip.innerRadiusMm;
  if(!finite(ro)||!finite(ri)||!(ri>0&&ro>ri))return undefined;
  const axis=tip.axisLocal??[0,0,1];
  if(!vector(tip.faceLocal??[0,0,0])||!vector(axis)||Math.hypot(...axis)<1e-9)return undefined;
  // Revision 2 descriptors of earlier builds carry no length: the engine's exact length was 12 mm.
  const length=tip.exactLengthMm??12;
  if(!finite(length)||!(length>0))return undefined;
  return {revision:tip.revision,outerRadiusMm:ro!,innerRadiusMm:ri!,exactLengthMm:length,
    faceLocal:(tip.faceLocal??[0,0,0]) as Point,axisLocal:axis as Point};
}

/** The exact tube of the solid, from the scene's assembly or from the descriptors a recorded slot carries. */
function tubeOf(tool:SurgicalTool,slot:SurgicalSlot,cusaTube:boolean):Tube|undefined{
  if(tool.assembly)return tool.assembly.flatTube??tool.assembly.suctionMouth;
  const flat=tool.id==='cusa'?cusaTipDescriptor(slot):undefined,mouth=slot.suctionMouthGeometry;
  if(flat){
    const n=Math.hypot(...flat.axisLocal),end=flat.faceLocal;
    return {start:end.map((v,i)=>v-flat.exactLengthMm*flat.axisLocal[i]/n) as Point,end,innerRadius:flat.innerRadiusMm,
      outerRadius:flat.outerRadiusMm,openBore:flat.revision===3};
  }
  if(mouth)return {start:mouth.startMm,end:mouth.endMm,innerRadius:mouth.innerRadiusMm,outerRadius:mouth.outerRadiusMm};
  // The 0.78 mm bore is illustrative. The solver still uses the recorded shaft and working sphere.
  return cusaTube?{start:[0,0,-.01],end:[0,0,0],innerRadius:.39,outerRadius:.5}:undefined;
}

type Form={pieces:Record<PieceGroup,Piece[]>;shared:Map<PieceGroup,THREE.BufferGeometry>};
const forms=new Map<string,Form>();
/** Building a form takes milliseconds, so it is kept: the second tool of a kind and a taken-up tool cost nothing. */
function formOf(parts:readonly SolidPart[],instrument:string,tube?:Tube){
  const key=JSON.stringify([instrument,parts,tube]);
  let form=forms.get(key);
  if(!form){
    if(forms.size>=64)forms.clear();
    forms.set(key,form={pieces:instrumentPieces(parts,instrument,tube),shared:new Map()});
  }
  return form;
}
/** The ghost shows the opening that is asked for, the instrument the one the engine reached. */
const openingOf=(slot:SurgicalSlot,ghost:boolean)=>(ghost?undefined:slot.jawOpeningMm)??slot.parameters.jawOpeningMm??2;

/** The instrument in tip-local mm, its forms carved out of the solid the engine collides and cuts with: the scene's affine
 * assembly where the engine publishes it, else the capsules recorded with the slot. */
export function operativeInstrument(tool:SurgicalTool,slot:SurgicalSlot,ghost:boolean,cusaTube=false):THREE.Group {
  const still:Point=[0,0,0],names=tool.physicalProfile?.parts??[];
  const parts:readonly SolidPart[]=tool.assembly?.parts??(slot.contactGeometry??[]).map((segment,i)=>
    ({a0:segment.a,b0:segment.b,a1:still,b1:still,radius:segment.radiusMm,role:segment.part,form:names[i]}));
  const group=new THREE.Group(),form=formOf(parts,tool.id,tubeOf(tool,slot,cusaTube)),opening=openingOf(slot,ghost);
  group.name='instrument:'+tool.id;
  group.userData.physicsContactGeometry=true;
  const material=ghost?new THREE.MeshStandardMaterial({color:'#8ce8d2',transparent:true,opacity:.2,depthWrite:false})
    :instrumentFinish(new THREE.MeshStandardMaterial());
  if(!ghost)group.userData.profileIndicator=material;
  for(const [name,pieces] of Object.entries(form.pieces) as [PieceGroup,Piece[]][]){
    // The requested-pose ghost shows the working part only: a translucent handpiece over the field hid the tissue.
    if(!pieces.length||ghost&&(name==='handle'||name==='driven-head'))continue;
    let geometry=form.shared.get(name);
    if(name==='jaws')group.userData.jaws={pieces,opening,geometry:geometry=pieceGeometry(pieces,opening)};
    else if(!geometry)form.shared.set(name,geometry=pieceGeometry(pieces,opening));
    const mesh=new THREE.Mesh(geometry,material);
    mesh.name='instrument:'+name;mesh.castShadow=mesh.receiveShadow=!ghost;group.add(mesh);
  }
  return group;
}

/** Follow what the engine says of the tool this tick: how far its jaws are open, and whether it is driven. */
export function updateOperativeInstrument(group:THREE.Group,slot:SurgicalSlot,ghost:boolean){
  const jaws=group.userData.jaws as {pieces:Piece[];opening:number;geometry:THREE.BufferGeometry}|undefined,opening=openingOf(slot,ghost);
  if(jaws&&jaws.opening!==opening){
    placePieces(jaws.geometry,jaws.pieces,opening);
    jaws.geometry.boundingSphere=jaws.geometry.boundingBox=null;jaws.opening=opening;
  }
  const driven=!ghost&&(slot.driven??slot.active);
  (group.userData.profileIndicator as Shade|undefined)?.emissive.set(driven?'#ff9a2e':'#000000');
  for(const mesh of group.children)if(/head$/.test(mesh.name))mesh.visible=ghost||driven===(mesh.name==='instrument:driven-head');
}

const prepared=new WeakSet<object>();
/** Build the forms of a scene's instruments while the page is idle, so that taking one up does not hold a frame. */
export function prepareInstruments(assemblies:readonly NonNullable<SurgicalTool['assembly']>[]){
  if(prepared.has(assemblies)||typeof requestIdleCallback!=='function')return;
  prepared.add(assemblies);
  const waiting=[...assemblies],next=()=>{
    const assembly=waiting.shift();if(!assembly)return;
    const {pieces,shared}=formOf(assembly.parts,assembly.instrument,assembly.flatTube??assembly.suctionMouth);
    for(const name of ['body','handle','head','driven-head'] as const)
      if(pieces[name].length&&!shared.has(name))shared.set(name,pieceGeometry(pieces[name],2));
    requestIdleCallback(next,{timeout:1000});
  };
  requestIdleCallback(next,{timeout:1000});
}
