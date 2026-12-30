import * as THREE from 'three';
import type {SurgicalPose, SurgicalSlot, SurgicalView} from '../surgical-types';
import {nativeBodyPoses} from './nativeWorld.ts';
import {surgicalToolMesh, updateSurgicalToolMesh} from './surgicalGeometry.ts';

type Point = [number, number, number];
type Tube = {start: Point; end: Point; innerRadius: number; outerRadius: number; openBore: boolean; length: number};
/** The scene's immutable affine assembly in tip-local millimetres. */
export interface NativeAssembly {
  instrument: string;
  maxAperture?: number;
  parts: {a0: Point; b0: Point; a1: Point; b1: Point; radius: number; role: string; form: string}[];
  flatTube?: Tube;
  suctionMouth?: Tube;
}

/** An instrument no hand holds: its place in the scene's assemblies, its jaw opening and the pose of its tip. */
type Row = SurgicalPose & {id: number; index: number; aperture: number};
/** Dropped tools: free bodies of the world. A rigid pose is at the centre of mass; the drawn mesh is rooted at the tip. */
export function releasedRows(view: SurgicalView): Row[] {
  const rows=view.releasedInstrumentsV1, bodies=nativeBodyPoses(view.rigidBodies);
  return rows?.width!==5?[]:[...rows.keys].flatMap((id,i)=>{
    const body=bodies.get(id), [index,aperture,...arm]=rows.rows.subarray(i*5,i*5+5);
    if (!body) return [];
    const tip=new THREE.Vector3(...body.position).sub(new THREE.Vector3(...arm).applyQuaternion(new THREE.Quaternion(...body.quaternion)));
    return [{id, index, aperture, position:tip.toArray(), quaternion:body.quaternion}];
  });
}
/** Instruments left on their arms: they hold tissue, and the hand that placed them holds another tool. */
export const leftRows=(left: SurgicalView['leftInstruments']): Row[] => (left??[]).map(({jawOpeningMm,...row})=>({...row,aperture:jawOpeningMm}));

type Drawn = {assembly: NativeAssembly; slot: SurgicalSlot; group: THREE.Group};
/** Own meshes independently of the hand slots. Never extrapolate between publications. A hand draws its tool with the same mesh. */
export class InstrumentsInField {
  readonly drawn = new Map<number, Drawn>();
  readonly tag: string;
  constructor(tag: 'rigidBody'|'leftInstrument') { this.tag=tag; }
  show(parent: THREE.Group, view: SurgicalView, rows: readonly Row[], dispose: (object: THREE.Object3D)=>void) {
    const keep=new Set<number>(), catalog=view.nativeWorldV1?.assembliesV1;
    if (catalog) for (const {id,index,aperture,position,quaternion} of rows) {
      const assembly=catalog[index], tool=assembly&&view.catalog.find(t=>t.id===assembly.instrument);
      if (!tool) continue;
      const slot={instrument:assembly.instrument, parameters:{}, jawOpeningMm:aperture, grip:[], position, quaternion,
        active:false, inserted:true} as SurgicalSlot;
      let object=this.drawn.get(id);
      if (object?.assembly!==assembly) {
        if (object) {parent.remove(object.group);dispose(object.group);}
        const group=surgicalToolMesh({...tool,assembly},slot);
        group.userData[this.tag]=id;
        parent.add(group);
        this.drawn.set(id,object={assembly,slot,group});
      }
      object!.slot=slot;
      updateSurgicalToolMesh(object!.group,slot);
      keep.add(id);
    }
    for (const [id,{group}] of this.drawn) if (!keep.has(id)) {
      parent.remove(group);dispose(group);this.drawn.delete(id);
    }
  }
}
