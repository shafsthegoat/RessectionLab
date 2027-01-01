import type {SurgicalView} from './surgical-types';
import {useReference} from './viewer/referencePaths.ts';

/** A renderer completion acknowledges one exact requested object in one source
 * generation. State IDs alone cannot distinguish a preview or a repeated seek. */
export class SurgicalDisplayAdmission<T extends object> {
  private requested:{source:string;generation:number;view:T}|null=null;
  private displayed:{source:string;generation:number;view:T}|null=null;
  expect(source:string,generation:number,view:T|null){
    if(!view){this.requested=null;return null;}
    if(this.requested?.source!==source||this.requested.generation!==generation||this.requested.view!==view)
      this.requested={source,generation,view};
    return this.requested;
  }
  isCurrent(ticket:ReturnType<SurgicalDisplayAdmission<T>['expect']>,view:T|null):boolean {
    return !!ticket&&ticket===this.requested&&ticket.view===view;
  }
  commit(ticket:ReturnType<SurgicalDisplayAdmission<T>['expect']>,view:T|null):boolean {
    if(!this.isCurrent(ticket,view)||!ticket)return false;
    if(this.displayed?.source===ticket.source&&this.displayed.generation===ticket.generation&&this.displayed.view===view)return false;
    this.displayed=ticket;return true;
  }
  invalidate(){this.requested=null;this.displayed=null;}
}

/** The hand state React draws from a view. The force on a card comes with the
 * drawn pose, and the outcome is written out only while suction grips. */
function drawnHands(view:SurgicalView){
  const hands=view.episodeDisplay!.hands;
  if(useReference('native-hand-readings'))return hands;
  return Object.entries(hands).map(([name,{reactionN:_force,outcomeClass,...shown}])=>{
    const slot=view.slots[name];
    return [name,shown,slot?.instrument==='frazier_suction'&&slot.active?outcomeClass:null];
  });
}

// Match modeledVolume dependencies and every hand state shown outside
// the viewport. Scalp line guidance reads the tip position itself.
export function sameNativeControls(a:SurgicalView,b:SurgicalView){
  if(a.scene!==b.scene||a.catalog!==b.catalog||a.physics!==b.physics||a.moved!==b.moved||a.removed!==b.removed||
     a.cusaProgressV1!==b.cusaProgressV1||a.cutEdges!==b.cutEdges||a.transectedEdges!==b.transectedEdges||
     a.vesselMechanics!==b.vesselMechanics||a.operativeExposureV1!==b.operativeExposureV1)return false;
  const prior=a.episodeDisplay,next=b.episodeDisplay;
  if(!prior||!next||prior.episodeId!==next.episodeId)return false;
  if(JSON.stringify([drawnHands(a),prior.stale,prior.slotGeometryPending,prior.slotGeometryRevisions])!==
     JSON.stringify([drawnHands(b),next.stale,next.slotGeometryPending,next.slotGeometryRevisions]))return false;
  return Object.keys(a.slots).length===Object.keys(b.slots).length&&Object.entries(a.slots).every(([name,h])=>{
    const other=b.slots[name];
    return other&&h.instrument!=='scalpel'&&h.instrument===other.instrument&&h.inserted===other.inserted&&
      h.active===other.active&&JSON.stringify(h.parameters)===JSON.stringify(other.parameters);
  });
}
