import type {SurgicalResponse,SurgicalView} from './surgical-types';

// Live practice view deltas (resectionlab.view-delta.v1; src/resectionlab/surgical_view_delta.py).
// A practice start, resume or inspect sends viewBase '' and a live step sends the token of the reply this
// store holds. A delta reply carries only the changed view fields (append-only ledgers as tails) and is
// reconstructed here into the complete response, so every consumer sees the same shape as a full reply.
// Unchanged fields are the very objects of the base response. Any mismatch throws: never a stale view.
export const VIEW_DELTA_SCHEMA='resectionlab.view-delta.v1';
export const VIEW_DELTA_COMMANDS=new Set(['step','practice','resumeSavedState','inspect']);

export interface SurgicalViewDelta {schema:string;base:string;changed:string[];removed:string[];
  ledgers:Record<string,{from:number}>;carried:string[];timeline?:{from:number};removedCells?:{added:number[];dropped:number[]}}
export interface SurgicalViewChange {base:SurgicalView;changed:readonly string[]}

const changes=new WeakMap<SurgicalView,SurgicalViewChange>();
// For a view reconstructed from a delta: the view it was built on and the names of the top-level view
// fields that differ from it (changed, appended or removed). Every other field is the same object as in
// `base`. Null for a full reply. A display holding `base` may skip work for fields not named here. The same
// names are the view's non-enumerable `changedFields`, and, when `removed` changed, `removedAdded` and
// `removedDropped` hold the cell ids added to and dropped from it.
export function surgicalViewChange(view:SurgicalView|null|undefined):SurgicalViewChange|null {
  return view?changes.get(view)??null:null;
}

type Wire=SurgicalResponse&{viewDelta?:SurgicalViewDelta;viewToken?:string};
const fail=(why:string):never=>{throw Error('LIVE_VIEW_DELTA_INVALID: '+why);};
const names=(value:unknown,label:string)=>Array.isArray(value)&&value.every(n=>typeof n==='string')?value as string[]:fail(label);
const tail=(base:unknown,ledger:unknown,sent:unknown,label:string)=>{
  const from=(ledger as {from?:unknown})?.from;
  if(!Array.isArray(base)||!Array.isArray(sent)||!Number.isInteger(from)||(from as number)<0||(from as number)>base.length)
    return fail(label);
  return (base as unknown[]).slice(0,from as number).concat(sent);
};

export class SurgicalViewDeltaStore {
  private held:{token:string;caseHash:string;response:Wire}|null=null;
  /** The viewBase a request of `command` names, or undefined when the command takes none. */
  base(command:string,caseHash:string):string|undefined {
    if(!VIEW_DELTA_COMMANDS.has(command))return undefined;
    return command==='step'&&this.held?.caseHash===caseHash?this.held.token:'';
  }
  /** The complete response for `sent` (the viewBase of its request); records it as the next base. */
  accept<T extends SurgicalResponse|null>(response:T,sent:string|undefined,caseHash:string):T {
    const wire=response as Wire|null;
    if(!wire||sent===undefined){if(sent!==undefined)this.held=null;return response;}
    const delta=wire.viewDelta;
    let result:Wire=wire;
    if(delta){
      const held=this.held;
      if(delta.schema!==VIEW_DELTA_SCHEMA||!sent||delta.base!==sent||!held||held.token!==sent||held.caseHash!==caseHash||wire.caseHash!==caseHash)
        return fail('the reply is not a delta of the view this client holds');
      const base=held.response,baseView=base.view as unknown as Record<string,unknown>,sentView=wire.view as unknown as Record<string,unknown>;
      const view:Record<string,unknown>={...baseView};
      for(const name of names(delta.removed,'removed'))delete view[name];
      const changed=names(delta.changed,'changed');
      for(const name of changed){
        if(!Object.hasOwn(sentView,name))fail('missing '+name);
        view[name]=Object.hasOwn(delta.ledgers??{},name)?tail(baseView[name],delta.ledgers[name],sentView[name],name):sentView[name];
      }
      const {viewDelta:_,...rest}=wire;
      const merged:Record<string,unknown>={...rest,view};
      for(const name of names(delta.carried,'carried')){
        if(!Object.hasOwn(base,name))fail('carried '+name);
        merged[name]=(base as unknown as Record<string,unknown>)[name];
      }
      if(delta.timeline)merged.timeline=tail(base.timeline,delta.timeline,wire.timeline,'timeline');
      result=merged as unknown as Wire;
      const fields=[...changed,...delta.removed];
      changes.set(result.view,{base:base.view,changed:fields});
      // The viewer's incremental admission (viewer/incrementalAdmission.ts) reads these from the view itself;
      // they are not enumerable, so the view's keys, JSON and spread copies are those of a full reply.
      const hidden=(name:string,value:unknown)=>Object.defineProperty(view,name,{value,enumerable:false});
      hidden('changedFields',fields);
      if(delta.removedCells){hidden('removedAdded',delta.removedCells.added);hidden('removedDropped',delta.removedCells.dropped);}
    }
    this.held=typeof result.viewToken==='string'&&result.viewToken?{token:result.viewToken,caseHash,response:result}:null;
    return result as unknown as T;
  }
  clear(){this.held=null;}
}
