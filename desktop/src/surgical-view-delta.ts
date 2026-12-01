import type {SurgicalResponse,SurgicalView} from './surgical-types';

// Live practice view deltas (resectionlab.view-delta.v1; src/resectionlab/surgical_view_delta.py).
// A practice start, resume or inspect sends viewBase '' and a live step sends the token of the reply this
// store holds. A delta reply carries only the changed view fields (append-only ledgers as tails) and is
// reconstructed here into the complete response, so every consumer sees the same shape as a full reply.
// Unchanged fields are the very objects of the base response. Any mismatch throws: never a stale view.
export const VIEW_DELTA_SCHEMA='resectionlab.view-delta.v1';
export const VIEW_DELTA_COMMANDS=new Set(['step','practice','resumeSavedState','inspect']);

export type SurgicalViewPatchOp=[(string|number)[],unknown]|[(string|number)[]];
export interface SurgicalViewDelta {schema:string;base:string;changed:string[];removed:string[];
  ledgers:Record<string,{from:number}>;carried:string[];timeline?:{from:number};removedCells?:{added:number[];dropped:number[]};
  patches?:Record<string,SurgicalViewPatchOp[]>;removalFieldV1Changed?:number[];
  pialPositionRanges?:{length:number;edits:[number,string][]}}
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

// A field sent as a patch of the base's value: each op sets (or, without a value, deletes) one path. Only the
// containers on an edited path are copied, so the base's objects are never modified and every untouched
// sub-object stays the base's own. Each container is copied once per patch, however many ops edit it: the
// per-op copy was quadratic (a fluid-law-2 CUSA state patches about a thousand cells of the `fluid` dict and
// the removal field's rows, 145-190 ms per state live; once is under 2 ms).
export function applyViewPatch(value:unknown,ops:unknown,label:string):unknown {
  if(!Array.isArray(ops))return fail('patch '+label);
  const root:Record<string,unknown>={'':value};
  const copied=new WeakSet<object>([root]);
  for(const op of ops as unknown[]){
    if(!Array.isArray(op)||(op.length!==1&&op.length!==2)||!Array.isArray(op[0]))return fail('patch '+label);
    const path:(string|number)[]=['',...(op[0] as (string|number)[])];
    let node:Record<string|number,unknown>|unknown[]=root;
    for(const key of path.slice(0,-1)){
      const child:unknown=(node as Record<string|number,unknown>)[key];
      let copy:Record<string|number,unknown>|unknown[];
      if(child!==null&&typeof child==='object'&&copied.has(child)){node=child as Record<string|number,unknown>|unknown[];continue;}
      if(Array.isArray(child))copy=child.slice();
      else if(child!==null&&typeof child==='object')copy={...(child as Record<string,unknown>)};
      else return fail('patch path '+label);
      copied.add(copy);
      (node as Record<string|number,unknown>)[key]=copy;node=copy;
    }
    const leaf=path[path.length-1];
    if(Array.isArray(node)?typeof leaf!=='number'||leaf<0||leaf>=node.length:typeof leaf!=='string')return fail('patch key '+label);
    if(op.length===2)(node as Record<string|number,unknown>)[leaf]=op[1];
    else if(Array.isArray(node))return fail('patch delete '+label);
    else delete (node as Record<string,unknown>)[leaf as string];
  }
  return root[''];
}

function applyPialRanges(packet: unknown, ranges: NonNullable<SurgicalViewDelta['pialPositionRanges']>) {
  const base = packet as Record<string, unknown> | undefined;
  const encoded = base?.positionsByVertexLE;
  const bindings = ['positionsSha256', 'trianglesSha256', 'ownersSha256'];
  if (base?.schema !== 'resectionlab.source-pial-boundary.v1' || typeof encoded !== 'string' ||
      encoded.length % 4 || !bindings.every(key => typeof base[key] === 'string' && base[key]) ||
      ranges?.length !== encoded.length || !Array.isArray(ranges.edits) || !ranges.edits.length) {
    return fail('pial position range base');
  }
  const parts: string[] = [];
  let cursor = 0;
  for (const edit of ranges.edits) {
    if (!Array.isArray(edit) || edit.length !== 2) return fail('pial position range edit');
    const [offset, replacement] = edit;
    if (!Number.isSafeInteger(offset) || offset < cursor || offset % 4 || typeof replacement !== 'string' ||
        !replacement.length || replacement.length % 4 || offset + replacement.length > encoded.length) {
      return fail('pial position range bounds');
    }
    if (!/^[A-Za-z0-9+/]*={0,2}$/.test(replacement) ||
        (replacement.includes('=') && offset + replacement.length !== encoded.length)) {
      return fail('pial position range encoding');
    }
    parts.push(encoded.slice(cursor, offset), replacement);
    cursor = offset + replacement.length;
  }
  parts.push(encoded.slice(cursor));
  return {...base, positionsByVertexLE: parts.join('')};
}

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
      const patches=delta.patches??{};
      const pial='sourcePialBoundaryV1';
      if(delta.pialPositionRanges!==undefined&&(!changed.includes(pial)||delta.removed.includes(pial)||
          Object.hasOwn(sentView,pial)||Object.hasOwn(patches,pial)||Object.hasOwn(delta.ledgers??{},pial)))
        return fail('ambiguous pial position ranges');
      for(const name of changed){
        if(name===pial&&delta.pialPositionRanges!==undefined){
          view[name]=applyPialRanges(baseView[name],delta.pialPositionRanges);
          continue;
        }
        if(Object.hasOwn(patches,name)){
          if(Object.hasOwn(sentView,name)||!Object.hasOwn(baseView,name))fail('patch base '+name);
          view[name]=applyViewPatch(baseView[name],patches[name],name);
          continue;
        }
        if(!Object.hasOwn(sentView,name))fail('missing '+name);
        view[name]=Object.hasOwn(delta.ledgers??{},name)?tail(baseView[name],delta.ledgers[name],sentView[name],name):sentView[name];
      }
      for(const name of Object.keys(patches))if(!changed.includes(name))fail('patch outside changed '+name);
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
      // Source cells whose removalFieldV1 row (membership or sub-sample mask words) changed since the base,
      // including cells that left the field; on the view and on its (new) cusaV4 object.
      if(delta.removalFieldV1Changed){
        hidden('removalFieldV1Changed',delta.removalFieldV1Changed);
        const cusa=view.cusaV4;
        if(cusa&&typeof cusa==='object'&&cusa!==(baseView.cusaV4 as unknown))
          Object.defineProperty(cusa,'removalFieldV1Changed',{value:delta.removalFieldV1Changed,enumerable:false});
      }
    }
    this.held=typeof result.viewToken==='string'&&result.viewToken?{token:result.viewToken,caseHash,response:result}:null;
    return result as unknown as T;
  }
  clear(){this.held=null;}
}
