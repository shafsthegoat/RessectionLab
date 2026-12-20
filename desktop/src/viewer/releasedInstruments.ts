import * as THREE from 'three';
import type {SurgicalSlot, SurgicalView} from '../surgical-types';
import {nativeBodyPoses} from './nativeWorld.ts';
import {surgicalToolMesh, updateSurgicalToolMesh} from './surgicalGeometry.ts';

type Point = [number, number, number];
type Tube = {start: Point; end: Point; innerRadius: number; outerRadius: number; openBore: boolean; length: number};
/** The scene's immutable affine assembly in tip-local millimetres. */
export interface NativeAssembly {
  instrument: string;
  parts: {a0: Point; b0: Point; a1: Point; b1: Point; radius: number; role: string; form: string}[];
  flatTube?: Tube;
  suctionMouth?: Tube;
}

function releasedSlot(assembly: NativeAssembly, aperture: number): SurgicalSlot {
  const endpoint = (p: Point, d: Point): Point => [p[0]+aperture*d[0], p[1]+aperture*d[1], p[2]+aperture*d[2]];
  const contactGeometry = assembly.parts.map(p => ({a:endpoint(p.a0,p.a1), b:endpoint(p.b0,p.b1), radiusMm:p.radius, part:p.role}));
  const mouth=assembly.suctionMouth, tube=assembly.flatTube;
  const shaft=contactGeometry[assembly.parts.findIndex(p=>p.form==='shaft')];
  return {instrument:assembly.instrument, parameters:{jawOpeningMm:aperture}, contactGeometry, grip:[],
    position:[0,0,0], quaternion:[0,0,0,1], active:false, inserted:true,
    ...(mouth?{suctionMouthGeometry:{startMm:mouth.start,endMm:mouth.end,innerRadiusMm:mouth.innerRadius,outerRadiusMm:mouth.outerRadius}}:{}),
    ...(tube?{cusaTip:{revision:tube.openBore?3:2, innerRadiusMm:tube.innerRadius,outerRadiusMm:tube.outerRadius,
      exactLengthMm:tube.length,faceLocal:tube.end,axisLocal:[0,0,1],
      ...(shaft?{shaft:{aLocal:shaft.a,bLocal:shaft.b,radiusMm:shaft.radiusMm}}:{})}}:{})};
}

type Drawn = {assembly: NativeAssembly; aperture: number; slot: SurgicalSlot; group: THREE.Group};
/** Own meshes independently of the hand slots. Never extrapolate between FIELDs.
 * A rigid pose is at the centre of mass. The same tool mesh used by a hand is rooted at its tip. */
export class ReleasedInstruments {
  readonly drawn = new Map<number, Drawn>();
  update(parent: THREE.Group, view: SurgicalView, dispose: (object: THREE.Object3D)=>void, selectiveCusa=false) {
    const rows=view.releasedInstrumentsV1, catalog=view.nativeWorldV1?.assembliesV1;
    if (!rows?.keys.length && !this.drawn.size) return;
    const keep=new Set<number>(), bodies=nativeBodyPoses(view.rigidBodies);
    if (catalog && rows?.width===5) for(let i=0;i<rows.keys.length;i++) {
      const id=rows.keys[i], body=bodies.get(id), r=rows.rows.subarray(i*5,i*5+5);
      const assembly=catalog[r[0]], aperture=r[1];
      if (!assembly || !body) continue;
      let object=this.drawn.get(id);
      if (!object || object.assembly!==assembly || object.aperture!==aperture) {
        const tool=view.catalog.find(t=>t.id===assembly.instrument);
        if (!tool) continue;
        if (object) {parent.remove(object.group);dispose(object.group);}
        const slot=releasedSlot(assembly,aperture);
        const group=surgicalToolMesh(tool,slot,false,selectiveCusa);
        group.userData.rigidBody=id;
        object={assembly,aperture,slot,group};
        parent.add(group);
        this.drawn.set(id,object);
      }
      const {slot,group}=object;
      slot.quaternion=body.quaternion;
      const arm=new THREE.Vector3(r[2],r[3],r[4]).applyQuaternion(new THREE.Quaternion(...body.quaternion));
      slot.position=new THREE.Vector3(...body.position).sub(arm).toArray();
      updateSurgicalToolMesh(group,slot);
      keep.add(id);
    }
    for (const [id,{group}] of this.drawn) if (!keep.has(id)) {
      parent.remove(group);dispose(group);this.drawn.delete(id);
    }
  }
}
