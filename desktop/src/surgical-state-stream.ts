// Binary live state stream (resectionlab.state-stream.v1; src/resectionlab/surgical_state_stream.py; contract in
// testcases/outputs/engine-continuation-20261203/contracts/STATE-STREAM.md and docs/rehearsal-performance.md).
// POSE frames carry the engine's ACCEPTED, committed instrument poses, one per quantum, never interpolated or
// throttled. FIELD frames carry the exact view delta of one committed state against the state this desktop
// acknowledged, its bulk numeric fields as typed sections. decodeField turns a FIELD frame back into the JSON-form
// reply the view-delta store (surgical-view-delta.ts) merges, so every consumer sees the same view as before, and
// hands the typed arrays to the viewer.
export const STATE_STREAM_SCHEMA='resectionlab.state-stream.v1';
// A FIELD frame is handed to the live-state path under the live loop's own schema (surgical-live-loop.ts).
export const LIVE_STREAM_SCHEMA_CHECK='resectionlab.live-loop.v1';
export const STREAM_POSE=1,STREAM_FIELD=2,STREAM_END=3;
const HEADER_BYTES=32,POSE_BYTES=88,SLOT_BYTES=112,FIELD_BYTES=64,SECTION_BYTES=16;
const REPLY_JSON=1,PIAL_ROWS=16,PIAL_ALL=17,REMOVED=18,REMOVED_ADDED=19,REMOVED_DROPPED=20,MOVED=21,DEFORMATION=22,REMOVAL_ROWS=23;
const STATUS=['accepted','partial','rejected'] as const;
const OPERATION=['move','apply','activate','deactivate'] as const;
export const OUTCOME_CLASSES:Record<number,string>={0:'accepted',1:'contact-stop',2:'contact-limit',3:'cutting-dwell',4:'refused-tool',
  5:'refused-workspace',6:'refused-guard',7:'engine-limit',8:'grip-release-unavailable',255:'refused-other'};
export const POSE_FINAL=1,POSE_RELEASE_CHECKED=2,POSE_BEHIND=4,POSE_CONTACT=8;
const PIAL='sourcePialBoundaryV1',PIAL_FIELD='positionsByVertexLE';

/** A frame as the main process forwards it (desktop/electron/sidecar.cjs StreamFrameReader). */
export interface StreamFrame {loopId:string;kind:'pose'|'field'|'end';seq:number;quantum:number;inputSeq:number;bytes:Uint8Array;mainReceivedEpochMs?:number}
export interface AcceptedSlotPose {instrument:string;position:[number,number,number];quaternion:[number,number,number,number];
  active:boolean;inserted:boolean;grip:boolean;held:boolean;
  // Tissue contact of the committed state (the engine records contact per state, not per hand).
  contact:boolean}
/** The engine's accepted pose of one committed quantum: authoritative, draw at once. */
export interface AcceptedPose {loopId:string;poseSeq:number;quantum:number;inputSeq:number;stateId:string;simulatedS:number;
  elapsedSeconds:number;lagS:number;committedEpochMs:number;startEpochMs:number;worldTicks:number;status:string|null;operation:string;outcomeClass:string;
  flags:number;slots:Record<string,AcceptedSlotPose>;mainReceivedEpochMs?:number}
/** Typed bulk fields of a FIELD frame for the viewer (the same values are also in the reconstructed view). */
export interface FieldArrays {pialRowsChanged?:Uint32Array;pialRows?:Uint32Array;
  // pialRows as float32: element 4r is the vertex index bits, 4r+1..4r+3 the x y z voxel position (same buffer).
  pialRowsF32?:Float32Array;removed?:Int32Array;removedAdded?:Int32Array;
  removedDropped?:Int32Array;moved?:Int32Array;deformationKeys?:Int32Array;deformation?:Float64Array;removalRowsChanged?:Int32Array}
export interface FieldHeader {seq:number;full:boolean;final:boolean;skipped:number;stateId:string;token:string;base:string;buildMs:number}

const fail=(why:string):never=>{throw Error('STATE_STREAM_INVALID: '+why);};
const pad8=(n:number)=>(8-n%8)%8;
const text=new TextDecoder('utf-8',{fatal:true});
const hex=(bytes:Uint8Array)=>Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
const cstr=(bytes:Uint8Array)=>{const end=bytes.indexOf(0);return text.decode(end<0?bytes:bytes.subarray(0,end));};

function header(frame:StreamFrame){
  const b=frame.bytes,view=new DataView(b.buffer,b.byteOffset,b.byteLength);
  if(b.byteLength<HEADER_BYTES||b[0]!==0x52||b[1]!==0x4c||b[2]!==0x53||b[3]!==0x31)fail('magic');
  const kind=view.getUint16(4,true),headerBytes=view.getUint16(6,true),payload=view.getUint32(8,true);
  if(headerBytes+payload!==b.byteLength)fail('frame size');
  return {kind,payload:b.subarray(headerBytes),seq:view.getUint32(12,true),quantum:view.getUint32(16,true),
    inputSeq:Number(view.getBigUint64(24,true))};
}

/** The accepted pose of a POSE frame. */
export function decodePose(frame:StreamFrame):AcceptedPose {
  const h=header(frame);
  if(h.kind!==STREAM_POSE)fail('not a pose frame');
  const p=h.payload,view=new DataView(p.buffer,p.byteOffset,p.byteLength);
  const count=p[47];
  if(p.byteLength!==POSE_BYTES+count*SLOT_BYTES)fail('pose size');
  const slots:Record<string,AcceptedSlotPose>={},flags=view.getUint32(80,true),contact=!!(flags&POSE_CONTACT);
  for(let i=0;i<count;i++){
    const o=POSE_BYTES+i*SLOT_BYTES,f=(k:number)=>view.getFloat64(o+48+8*k,true),bits=p[o+104];
    slots[cstr(p.subarray(o,o+16))]={instrument:cstr(p.subarray(o+16,o+48)),position:[f(0),f(1),f(2)],quaternion:[f(3),f(4),f(5),f(6)],
      active:!!(bits&1),inserted:!!(bits&2),grip:!!(bits&4),held:!!(bits&8),contact};
  }
  return {loopId:frame.loopId,poseSeq:h.seq,quantum:h.quantum,inputSeq:h.inputSeq,simulatedS:view.getFloat64(0,true),
    elapsedSeconds:view.getFloat64(8,true),lagS:view.getFloat64(16,true),committedEpochMs:view.getFloat64(24,true),
    startEpochMs:view.getFloat64(32,true),worldTicks:view.getUint32(40,true),status:STATUS[p[44]]??null,operation:OPERATION[p[45]]??'other',
    outcomeClass:OUTCOME_CLASSES[p[46]]??'refused-other',stateId:'sha256:'+hex(p.subarray(48,80)),flags,slots,
    ...(frame.mainReceivedEpochMs!==undefined?{mainReceivedEpochMs:frame.mainReceivedEpochMs}:{})};
}

const b64=(bytes:Uint8Array)=>{let s='';for(let i=0;i<bytes.length;i+=0x8000)s+=String.fromCharCode(...bytes.subarray(i,i+0x8000));return btoa(s);};
// Each typed section is copied into its own ArrayBuffer: the viewer may transfer it to a worker (R4).
const own=(body:Uint8Array,offset:number,bytes:number)=>body.slice(offset,offset+bytes).buffer as ArrayBuffer;
const u32=(body:Uint8Array,offset:number,n:number)=>new Uint32Array(own(body,offset,4*n));
const i32=(body:Uint8Array,offset:number,n:number)=>new Int32Array(own(body,offset,4*n));
const f64=(body:Uint8Array,offset:number,n:number)=>new Float64Array(own(body,offset,8*n));

/** Decodes FIELD frames; keeps the pial rows of the tokens still in flight (the base of the next frame). */
export class FieldStreamDecoder {
  private rows=new Map<string,Uint32Array>();
  clear(){this.rows.clear();}
  /** The JSON-form reply (a view delta or full reply) of a FIELD frame and its typed arrays. */
  decode(frame:StreamFrame):{header:FieldHeader;reply:Record<string,unknown>;arrays:FieldArrays} {
    const h=header(frame);
    if(h.kind!==STREAM_FIELD)fail('not a field frame');
    const p=h.payload,view=new DataView(p.buffer,p.byteOffset,p.byteLength);
    const seq=view.getUint32(0,true),count=view.getUint32(4,true),flags=view.getUint32(8,true),skipped=view.getUint32(12,true);
    const tokenBytes=view.getUint16(48,true),baseBytes=view.getUint16(50,true);
    let offset=FIELD_BYTES;
    const token=text.decode(p.subarray(offset,offset+tokenBytes)),base=text.decode(p.subarray(offset+tokenBytes,offset+tokenBytes+baseBytes));
    offset+=tokenBytes+baseBytes+pad8(tokenBytes+baseBytes);
    const head:FieldHeader={seq,full:!!(flags&1),final:!!(flags&2),skipped,stateId:'sha256:'+hex(p.subarray(16,48)),token,base,
      buildMs:view.getFloat64(56,true)};
    let reply:Record<string,unknown>|null=null;
    const arrays:FieldArrays={},seen=new Set<number>();
    for(let i=0;i<count;i++){
      if(offset+SECTION_BYTES>p.byteLength)fail('section header');
      const code=view.getUint16(offset,true),n=view.getUint32(offset+4,true),size=Number(view.getBigUint64(offset+8,true));
      const body=p.subarray(offset+SECTION_BYTES,offset+SECTION_BYTES+size);
      if(body.byteLength!==size||seen.has(code))fail('section '+code);
      seen.add(code);offset+=SECTION_BYTES+size;
      if(code===REPLY_JSON)reply=JSON.parse(text.decode(body.subarray(0,n)));
      else if(code===PIAL_ROWS){arrays.pialRowsChanged=u32(body,0,n);arrays.pialRows=u32(body,n*4+pad8(n*4),4*n);}
      else if(code===PIAL_ALL)arrays.pialRows=u32(body,0,n);
      else if(code===REMOVED)arrays.removed=i32(body,0,n);
      else if(code===REMOVED_ADDED)arrays.removedAdded=i32(body,0,n);
      else if(code===REMOVED_DROPPED)arrays.removedDropped=i32(body,0,n);
      else if(code===MOVED)arrays.moved=i32(body,0,n);
      else if(code===DEFORMATION){arrays.deformationKeys=i32(body,0,n);arrays.deformation=f64(body,n*4+pad8(n*4),3*n);}
      else if(code===REMOVAL_ROWS)arrays.removalRowsChanged=i32(body,0,n);
      else fail('unknown section '+code);
    }
    if(offset!==p.byteLength||!reply)fail('frame body');
    if(arrays.pialRows)arrays.pialRowsF32=new Float32Array(arrays.pialRows.buffer);
    const wire=reply as Record<string,unknown>&{view:Record<string,unknown>;viewDelta?:Record<string,unknown>};
    const v=wire.view;
    if(seen.has(PIAL_ALL)||seen.has(PIAL_ROWS)){
      const packet=v[PIAL] as Record<string,unknown>|undefined;
      if(!packet||typeof packet!=='object')fail('pial packet');
      let rows:Uint32Array;
      if(seen.has(PIAL_ALL)){
        rows=new Uint32Array(arrays.pialRows!);
        packet![PIAL_FIELD]=b64(new Uint8Array(rows.buffer));
      }else{
        const held=this.rows.get(base);
        if(!held)return fail('pial rows without the base they edit');
        rows=new Uint32Array(held);
        const changed=arrays.pialRowsChanged!,values=arrays.pialRows!;
        for(let r=0;r<changed.length;r++)rows.set(values.subarray(4*r,4*r+4),4*changed[r]);
        // The base64 field as range edits of the base's string (surgical-view-delta.ts applyPialRanges): 3 rows of
        // 16 bytes are 64 characters, so each edited group of three rows is one aligned replacement.
        const bytes=new Uint8Array(rows.buffer),length=4*Math.ceil(bytes.length/3),edits:[number,string][]=[];
        let previous=-1;
        for(let r=0;r<changed.length;r++){
          const group=Math.floor(changed[r]/3);
          if(group===previous)continue;
          previous=group;
          edits.push([group*64,b64(bytes.subarray(group*48,Math.min(bytes.length,group*48+48)))]);
        }
        if(!wire.viewDelta)fail('pial rows in a full frame');
        if(edits.length){delete v[PIAL];wire.viewDelta!.pialPositionRanges={length,edits};}
        else packet![PIAL_FIELD]=b64(bytes);
      }
      this.rows=new Map([...(this.rows.has(base)?[[base,this.rows.get(base)!] as [string,Uint32Array]]:[]),[token,rows]]);
    }else if(this.rows.has(base))this.rows=new Map([[base,this.rows.get(base)!],[token,this.rows.get(base)!]]);
    if(arrays.removed)v.removed=Array.from(arrays.removed);
    if(arrays.removedAdded)wire.viewDelta!.removedCells={added:Array.from(arrays.removedAdded),dropped:Array.from(arrays.removedDropped??[])};
    if(arrays.moved){const m=arrays.moved,out=new Array(m.length/2);for(let i=0;i<out.length;i++)out[i]=[m[2*i],m[2*i+1]];v.moved=out;}
    if(arrays.deformationKeys){
      const k=arrays.deformationKeys,d=arrays.deformation!,out:Record<string,number[]>={};
      for(let i=0;i<k.length;i++)out[String(k[i])]=[d[3*i],d[3*i+1],d[3*i+2]];
      v.deformation=out;
    }
    if(arrays.removalRowsChanged)wire.viewDelta!.removalFieldV1Changed=Array.from(arrays.removalRowsChanged);
    return {header:head,reply:wire,arrays};
  }
}
