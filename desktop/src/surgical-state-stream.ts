// Binary live state stream (resectionlab.state-stream.v1). See src/resectionlab/surgical_state_stream.py
// and the framing rules linked from docs/episode-stream-contract.md.
// POSE frames carry the engine's ACCEPTED, committed instrument poses, one per quantum, never interpolated or
// throttled. FIELD frames carry the exact view delta of one committed state against the state this desktop
// acknowledged, its bulk numeric fields as revisioned typed field records (persistent buffers edited by range or key). decodeField turns a FIELD frame back into the JSON-form
// reply the view-delta store (surgical-view-delta.ts) merges, so every consumer sees the same view as before, and
// hands the typed arrays to the viewer.
export const STATE_STREAM_SCHEMA='resectionlab.state-stream.v1';
// A FIELD frame is handed to the live-state path under the live loop's own schema (surgical-live-loop.ts).
export const LIVE_STREAM_SCHEMA_CHECK='resectionlab.live-loop.v1';
export const STREAM_POSE=1,STREAM_FIELD=2,STREAM_END=3,STREAM_UNIT=4;
const HEADER_BYTES=32,POSE_BYTES=88,SLOT_BYTES=112,FIELD_BYTES=64,SECTION_BYTES=16;
const REPLY_JSON=1,REMOVED_ADDED=19,REMOVED_DROPPED=20,REMOVAL_ROWS=23,RECORD=32;
const STATUS=['accepted','partial','rejected'] as const;
const OPERATION=['move','apply','activate','deactivate'] as const;
export const OUTCOME_CLASSES:Record<number,string>={0:'accepted',1:'contact-stop',2:'contact-limit',3:'cutting-dwell',4:'refused-tool',
  5:'refused-workspace',6:'refused-guard',7:'engine-limit',8:'grip-release-unavailable',255:'refused-other'};
export const POSE_FINAL=1,POSE_RELEASE_CHECKED=2,POSE_BEHIND=4,POSE_CONTACT=8;
/** POSE layout revision 2 (O1, December 21): each slot carries reactionN as f32 at slot byte 108 (revision 1's zero padding,
 * same size). A record without the flag is revision 1 and decodes without the field. */
export const POSE_REACTION=256;
/** POSE layout revision 3 (O1, December 21): under this flag a slot's bytes 106-111 are three IEEE half floats,
 * softReactionN, stopForceN and placedReactionN (same 112-byte slot). A revision 3 record leaves POSE_REACTION clear;
 * reactionN is derived: the stop's force when the tool is stopped, else the soft reaction. */
export const POSE_SPLIT=512;
/** POSE layout revision 4 (December 26): under this flag a slot's bytes 8-13 (the unused end of its name) are stiffForceN (half float)
 * and four STOP_BODIES codes: the anatomy met at the tip and along the shaft, then the other instrument met there. */
export const POSE_STOP=1024;
/** POSE layout revision 5 (December 26): under this flag a slot's bytes 14-15 are jawOpeningMm (half float), bit 128 of its flags says that the engine
 * drove the tool this tick, and a 36-byte row for each instrument left in the field follows the slots. */
export const POSE_INSTRUMENT=2048;
// POSE revision 6. Native jaw holds use two flag bits per slot and a separate reaction on the jaws.
const GRIP_SHIFT=12,GRIP_CONTENTS=[undefined,'attached','free','mixed'] as const;
// POSE 7. Two bits per hand. The first enables four half floats at 40..47,
// the second reports that the stiff contact was on the guard foot.
const CONTACT_SHIFT=16;
// POSE 8. One optional 16-byte witness for each set flag, in slot and stop order.
const POINT_SHIFT=20,POINT_BYTES=16;
export const stopKeys=['stopTip','stopShaft','instrumentTip','instrumentShaft'] as const;
export type StopKey=typeof stopKeys[number];
export interface StopPoint {point:[number,number,number];label:number;shaft:boolean}
export type StopPoints=Partial<Record<StopKey,StopPoint>>;
export interface MarginReadings {
  softContactN?:number;footLoadN?:number;underEdgeMm?:number;tableAngleDeg?:number;footAgainstBone?:boolean;
}
const LEFT_BYTES=36;
/** What stops a tool. 'vessel': whether a vein or an artery is UNKNOWN; 'tissue': stiff anatomy without a class of its own (brain outside the computed region,
 * falx); 'placedInstrument': one that holds tissue (a retractor under G or left in the field). 'contactLimit' and 'looseBody' come as the tip's and have no place. */
export const STOP_BODIES=[null,'bone','dura','foldedDura','foldedScalp','vein','artery','otherInstrument','placedInstrument','contactLimit','vessel','scalp','tissue','looseBody'] as const;
export type StopBody=NonNullable<typeof STOP_BODIES[number]>;
const known=(n:number)=>Number.isNaN(n)?null:n;
/** An IEEE 754 half float (little-endian u16 bits). */
export function half(bits:number):number{
  const sign=bits&0x8000?-1:1,exponent=(bits>>10)&0x1f,fraction=bits&0x3ff;
  if(exponent===0)return sign*fraction*2**-24;
  if(exponent===31)return fraction?NaN:sign*Infinity;
  return sign*(1+fraction/1024)*2**(exponent-15);
}
const PIAL='sourcePialBoundaryV1',PIAL_FIELD='positionsByVertexLE';

/** A frame as the main process forwards it (desktop/electron/sidecar.cjs StreamFrameReader). */
export interface StreamFrame {loopId:string;kind:'pose'|'field'|'end'|'unit';seq:number;quantum:number;inputSeq:number;bytes:Uint8Array;mainReceivedEpochMs?:number;publishedEpochMs?:number}
export interface AcceptedSlotPose extends MarginReadings {instrument:string;position:[number,number,number];quaternion:[number,number,number,number];
  active:boolean;inserted:boolean;grip:boolean;held:boolean;
  /** Native episodes: an instrument of this hand was left in the field (a placed hold survives the hand changing tool). */
  placed?:boolean;
  // Gesture streams report state contact. Persistent episodes report the slot's control outcome.
  contact:boolean;contactLimited?:boolean;outcomeClass?:string|null;
  /** POSE revision 2 (native episode): what the world pushes back on the tool this tick, N; 0 when it touches nothing. */
  reactionN?:number;
  /** POSE revision 3 (native episode), N: the soft solve's reaction plus free bodies' impulse while the tool touches anything;
   * the hand's force a stop by stiff anatomy or the other tool balances (0 when nothing stops it); the load on this hand's
   * placed instruments (held by G or left in the field; 0 when none). */
  softReactionN?:number;stopForceN?:number;placedReactionN?:number;
  /** POSE revision 4 (native episode): what the stiff contacts named here push with together, N (null: UNKNOWN), the anatomy they are at the tip and along the
   * shaft, and the other instrument there (null: nothing; absent: a code this page does not know). */
  stopPoints?:StopPoints;
  stiffForceN?:number|null;stopTip?:StopBody|null;stopShaft?:StopBody|null;instrumentTip?:StopBody|null;instrumentShaft?:StopBody|null;
  /** POSE revision 5 (native episode): how far the jaws are open, mm, and whether the engine drove the tool this tick. */
  jawOpeningMm?:number;driven?:boolean;
  gripContents?:'attached'|'free'|'mixed';gripReactionN?:number}

type EventSlot=Omit<AcceptedSlotPose,'grip'|'held'|'position'|'quaternion'>&{
  position:number[];quaternion:number[];grip?:boolean;held?:boolean};
/** The same hand fields on the renderer event for a native POSE and an older JSON view. */
export function acceptedEventSlots(slots:Record<string,EventSlot>){
  return Object.fromEntries(Object.entries(slots).map(([name,slot])=>[name,{instrument:slot.instrument,position:slot.position,
    quaternion:slot.quaternion,active:slot.active,inserted:slot.inserted,grip:!!slot.grip,held:!!slot.held,placed:!!slot.placed,contact:slot.contact,contactLimited:slot.contactLimited,
    // The forces POSE revision 3 carries, and what stops the tool (revision 4): the card says what pushes back from these.
    ...(slot.stopPoints?{stopPoints:slot.stopPoints}:{}),
    stiffForceN:slot.stiffForceN,stopTip:slot.stopTip,stopShaft:slot.stopShaft,instrumentTip:slot.instrumentTip,instrumentShaft:slot.instrumentShaft,
    reactionN:slot.reactionN,softReactionN:slot.softReactionN,stopForceN:slot.stopForceN,placedReactionN:slot.placedReactionN,
    ...(slot.footAgainstBone?{footAgainstBone:true}:{}),
    ...(slot.softContactN!==undefined?{softContactN:slot.softContactN}:{}),
    ...(slot.footLoadN!==undefined?{footLoadN:slot.footLoadN}:{}),
    ...(slot.underEdgeMm!==undefined?{underEdgeMm:slot.underEdgeMm}:{}),
    ...(slot.tableAngleDeg!==undefined?{tableAngleDeg:slot.tableAngleDeg}:{}),
    gripContents:slot.gripContents,gripReactionN:slot.gripReactionN,
    // What the drawing follows (revision 5): the jaws' opening and whether the engine drives the tool.
    jawOpeningMm:slot.jawOpeningMm,driven:slot.driven}]));
}
/** An instrument left in the field: no hand holds it, it still collides and holds tissue. `index` is its place in `nativeWorld.assembliesV1`. */
export interface LeftInstrument {id:number;index:number;jawOpeningMm:number;position:[number,number,number];quaternion:[number,number,number,number]}
/** The engine's accepted pose of one committed quantum: authoritative, draw at once. */
export interface AcceptedPose {loopId:string;poseSeq:number;quantum:number;inputSeq:number;stateId:string;simulatedS:number;
  elapsedSeconds:number;lagS:number;committedEpochMs:number;startEpochMs:number;worldTicks:number;status:string|null;operation:string;outcomeClass:string;
  flags:number;slots:Record<string,AcceptedSlotPose>;mainReceivedEpochMs?:number;
  /** Episode POSE (native world, A4): the newest field revision published at or before this tick; 0 when not declared. The viewer installs
   * the POSE only over the geometry of a FIELD at least this revision (docs/episode-stream-contract.md). */
  geometryRevision?:number;
  /** Native ordered pose lane. The generation changes when the world is reset. */
  poseGeneration?:number;
  /** POSE revision 5 (native episode): the instruments left in the field, in the order they were left. */
  left?:LeftInstrument[]}
/** Typed bulk fields of a FIELD frame for the viewer (the same values are also in the reconstructed view). */
export interface FieldArrays {pialRowsChanged?:Uint32Array;pialRows?:Uint32Array;
  // pialRows as float32: element 4r is the vertex index bits, 4r+1..4r+3 the x y z voxel position (same buffer).
  pialRowsF32?:Float32Array;removed?:Int32Array;removedAdded?:Int32Array;
  removedDropped?:Int32Array;moved?:Int32Array;deformationKeys?:Int32Array;deformation?:Float64Array;removalRowsChanged?:Int32Array;
  // The frame's typed field records (field-records.v1), in frame order.
  records?:FieldRecord[]}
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
  return {kind,generation:view.getUint16(22,true),payload:b.subarray(headerBytes),seq:view.getUint32(12,true),quantum:view.getUint32(16,true),
    inputSeq:Number(view.getBigUint64(24,true))};
}

/** Native UNIT contains exactly two ordinary frames in order. Slice views of the IPC
 * allocation and retain the envelope's publication/receipt times for both meters. */
export function decodeEpisodeUnit(frame:StreamFrame){
  const outer=header(frame);
  if(outer.kind!==STREAM_UNIT||frame.seq!==outer.seq||frame.quantum!==frame.seq||
    outer.quantum!==frame.seq||outer.inputSeq!==frame.inputSeq)fail('unit header');
  const size=new DataView(frame.bytes.buffer,frame.bytes.byteOffset,frame.bytes.byteLength).getUint16(20,true);
  if(size>128||text.decode(frame.bytes.subarray(HEADER_BYTES,HEADER_BYTES+size))!==frame.loopId)fail('unit episode');
  let offset=0;
  const part=(kind:'pose'|'field',code:number):StreamFrame=>{
    const bytes=outer.payload.subarray(offset);
    if(bytes.length<HEADER_BYTES)return fail('truncated unit');
    const v=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
    const start=v.getUint16(6,true),end=start+v.getUint32(8,true),n=v.getUint16(20,true);
    if(n>128||start<HEADER_BYTES+n||start%8||end>bytes.length||
      text.decode(bytes.subarray(HEADER_BYTES,HEADER_BYTES+n))!==frame.loopId)return fail('unit size or episode');
    const inner={...frame,kind,bytes:bytes.subarray(0,end)},h=header(inner);
    if(h.kind!==code||h.seq!==frame.seq||h.quantum!==frame.seq||h.inputSeq!==frame.inputSeq)
      return fail('unit tick');
    offset+=end;
    return inner;
  };
  const pose=part('pose',STREAM_POSE),field=part('field',STREAM_FIELD);
  if(offset!==outer.payload.length)fail('unit tail');
  return {pose,field};
}

/** The two reserved bytes are nonzero only on a negotiated native POSE. */
export function poseGeneration(frame:StreamFrame){
  const h=header(frame);
  if(h.kind!==STREAM_POSE||h.seq!==frame.seq||h.quantum!==frame.quantum||h.inputSeq!==frame.inputSeq)
    return fail('pose header');
  return h.generation;
}

/** The accepted pose of a POSE frame. */
export function decodePose(frame:StreamFrame,episode=false):AcceptedPose {
  const h=header(frame);
  if(h.kind!==STREAM_POSE)fail('not a pose frame');
  const p=h.payload,view=new DataView(p.buffer,p.byteOffset,p.byteLength);
  const count=p[47];
  const slotsEnd=POSE_BYTES+count*SLOT_BYTES,carries=!!(view.getUint32(80,true)&POSE_INSTRUMENT);
  if(p.byteLength<slotsEnd)fail('pose size');
  let after=slotsEnd;
  if(((view.getUint32(80,true)>>>POINT_SHIFT)&255) >>> (Math.min(2,count)*4))fail('pose witness');
  const slots:Record<string,AcceptedSlotPose>={},flags=view.getUint32(80,true),contact=!!(flags&POSE_CONTACT),reaction=!!(flags&POSE_REACTION),split=!!(flags&POSE_SPLIT),stop=!!(flags&POSE_STOP);
  for(let i=0;i<count;i++){
    const o=POSE_BYTES+i*SLOT_BYTES,f=(k:number)=>view.getFloat64(o+48+8*k,true),bits=p[o+104];
    const grip=carries&&i<2&&(bits&4)?GRIP_CONTENTS[(flags>>>(GRIP_SHIFT+2*i))&3]:undefined;
    const measured=carries&&i<2?(flags>>>(CONTACT_SHIFT+2*i))&3:0;
    const margin:MarginReadings={};
    let stopPoints:StopPoints|undefined;
    if(i<2)for(let j=0;j<stopKeys.length;j++){
      if(!(flags & (1 << (POINT_SHIFT + i*4 + j))))continue;
      if(!carries||!stop||!STOP_BODIES[p[o+10+j]]||after+POINT_BYTES>p.byteLength)fail('pose witness');
      const point:[number,number,number]=[view.getFloat32(after,true),view.getFloat32(after+4,true),view.getFloat32(after+8,true)];
      if(!point.every(Number.isFinite)||p[after+14]>1)fail('pose witness');
      (stopPoints??={})[stopKeys[j]]={point,label:view.getUint16(after+12,true),shaft:p[after+14]===1};
      after+=POINT_BYTES;
    }
    if(measured&1){
      if(measured&2)margin.footAgainstBone=true;
      (['softContactN','footLoadN','underEdgeMm','tableAngleDeg'] as const).forEach((key,j)=>{
        const value=half(view.getUint16(o+40+j*2,true));
        if(value>=0&&Number.isFinite(value))margin[key]=value;
      });
    }
    slots[cstr(p.subarray(o,o+16))]={...margin,...(stopPoints?{stopPoints}:{}),instrument:cstr(p.subarray(o+16,o+(measured&1?40:48))),position:[f(0),f(1),f(2)],quaternion:[f(3),f(4),f(5),f(6)],
      active:!!(bits&1),inserted:!!(bits&2),grip:!!(bits&4),held:!!(bits&8),
      contact:episode?!!(bits&16):contact,
      ...(episode?{contactLimited:!!(bits&32),placed:!!(bits&64),outcomeClass:p[o+105]===255?null:OUTCOME_CLASSES[p[o+105]]??null}:{}),
      ...(reaction&&!split?{reactionN:view.getFloat32(o+108,true)}:{}),
      ...(split?(()=>{const soft=half(view.getUint16(o+106,true)),stop=half(view.getUint16(o+108,true));
        return {reactionN:stop>0?stop:soft,softReactionN:soft,stopForceN:stop,placedReactionN:half(view.getUint16(o+110,true))};})():{}),
      ...(stop?{stiffForceN:known(half(view.getUint16(o+8,true))),stopTip:STOP_BODIES[p[o+10]],stopShaft:STOP_BODIES[p[o+11]],
        instrumentTip:STOP_BODIES[p[o+12]],instrumentShaft:STOP_BODIES[p[o+13]]}:{}),
      ...(grip?{gripContents:grip,gripReactionN:half(view.getUint16(o+6,true))}:{}),
      ...(carries?{jawOpeningMm:half(view.getUint16(o+14,true)),driven:!!(bits&128)}:{})};
  }
  const left:LeftInstrument[]=[];
  if(carries?(p.byteLength-after)%LEFT_BYTES!==0:p.byteLength!==after)fail('pose size');
  if(carries)for(let o=after;o<p.byteLength;o+=LEFT_BYTES){
    const f=(k:number)=>view.getFloat32(o+8+4*k,true);
    left.push({id:view.getUint32(o,true),index:view.getUint16(o+4,true),jawOpeningMm:half(view.getUint16(o+6,true)),
      position:[f(0),f(1),f(2)],quaternion:[f(3),f(4),f(5),f(6)]});
  }
  return {loopId:frame.loopId,poseSeq:h.seq,quantum:h.quantum,inputSeq:h.inputSeq,simulatedS:view.getFloat64(0,true),
    elapsedSeconds:view.getFloat64(8,true),lagS:view.getFloat64(16,true),committedEpochMs:view.getFloat64(24,true),
    startEpochMs:view.getFloat64(32,true),worldTicks:view.getUint32(40,true),status:STATUS[p[44]]??null,operation:OPERATION[p[45]]??'other',
    outcomeClass:OUTCOME_CLASSES[p[46]]??'refused-other',stateId:'sha256:'+hex(p.subarray(48,80)),flags,slots,
    ...(episode&&h.generation?{poseGeneration:h.generation}:{}),
    ...(episode?{geometryRevision:view.getUint32(84,true)}:{}),...(carries?{left}:{}),
    ...(frame.mainReceivedEpochMs!==undefined?{mainReceivedEpochMs:frame.mainReceivedEpochMs}:{})};
}

const b64=(bytes:Uint8Array)=>{let s='';for(let i=0;i<bytes.length;i+=0x8000)s+=String.fromCharCode(...bytes.subarray(i,i+0x8000));return btoa(s);};
// Each typed section is copied into its own ArrayBuffer: the viewer may transfer it to a worker (R4).
const own=(body:Uint8Array,offset:number,bytes:number)=>body.slice(offset,offset+bytes).buffer as ArrayBuffer;
const i32=(body:Uint8Array,offset:number,n:number)=>new Int32Array(own(body,offset,4*n));

// --- field records (resectionlab.field-records.v1; surgical_state_stream.py) -------------------------------------
// Each bulk physical field travels as a revisioned typed record: field id, op, dtype, width (elements per row),
// rows after apply, revision, base revision (the revision it edits; 0 for FULL), then FULL rows, RANGES
// (start,count) pairs and their rows, KEYED ascending i32 keys, rows and deleted keys, or ABSENT. The renderer keeps
// one persistent buffer per field, edits it in place by range or key, and may coalesce records it has not drawn.
export const FIELD_RECORDS_SCHEMA='resectionlab.field-records.v1';
export const RECORD_FULL=0,RECORD_RANGES=1,RECORD_KEYED=2,RECORD_ABSENT=3;
export const FIELD_PIAL_POSITIONS=1,FIELD_REMOVED=2,FIELD_MOVED=3,FIELD_DEFORMATION=4,FIELD_FLUID=5;
export const FIELD_MATERIAL_WALL=6;
/** Native-world families (physics_episode.py), under their native publication names and row layouts. */
export const FIELD_FLUID_SPECIES=8,FIELD_WOUNDS=9,FIELD_COAGULATION=10,FIELD_RIGID_BODIES=11,FIELD_DETACHED_CELLS=12,FIELD_TEMPERATURE=13;
export const FIELD_FLUID_LEDGER=14,FIELD_INJURY=15,FIELD_RELEASED_INSTRUMENTS=16,FIELD_BODY_CELLS=17;
export const FIELD_CRUMBS=18,FIELD_LOOSE_LEDGER=19,FIELD_START_ISLANDS=20,FIELD_STAYS=21,FIELD_SOFT_NODES=22,FIELD_SOFT_PIECES=23,FIELD_CUT_LINKS=24;
const RECORD_BYTES=32,DTYPE_U32=3,DTYPE_I32=2,DTYPE_F64=5;
type Kind='dense'|'keyed';
type Rows=Uint32Array|Int32Array|Float64Array;
const SPEC:Record<number,{name:string;kind:Kind;dtype:number;width:number}>={
  [FIELD_PIAL_POSITIONS]:{name:PIAL,kind:'dense',dtype:DTYPE_U32,width:4},
  [FIELD_REMOVED]:{name:'removed',kind:'keyed',dtype:DTYPE_I32,width:0},
  [FIELD_MOVED]:{name:'moved',kind:'dense',dtype:DTYPE_I32,width:2},
  [FIELD_DEFORMATION]:{name:'deformation',kind:'keyed',dtype:DTYPE_F64,width:3},
  [FIELD_FLUID]:{name:'fluid',kind:'keyed',dtype:DTYPE_F64,width:1},
  [FIELD_MATERIAL_WALL]:{name:'materialBoundaryV1',kind:'keyed',dtype:DTYPE_U32,width:-1},
  [FIELD_FLUID_SPECIES]:{name:'fluidSpeciesV1',kind:'keyed',dtype:DTYPE_F64,width:3},
  [FIELD_WOUNDS]:{name:'woundsV1',kind:'keyed',dtype:DTYPE_F64,width:12},
  [FIELD_COAGULATION]:{name:'coagulationV1',kind:'keyed',dtype:DTYPE_F64,width:1},
  [FIELD_RIGID_BODIES]:{name:'rigidBodies',kind:'keyed',dtype:DTYPE_F64,width:13},
  [FIELD_DETACHED_CELLS]:{name:'detachedCells',kind:'keyed',dtype:DTYPE_U32,width:1},
  [FIELD_TEMPERATURE]:{name:'temperatureV1',kind:'keyed',dtype:DTYPE_F64,width:3},
  [FIELD_FLUID_LEDGER]:{name:'fluidLedgerV1',kind:'keyed',dtype:DTYPE_F64,width:12},
  [FIELD_INJURY]:{name:'injuryV1',kind:'keyed',dtype:DTYPE_U32,width:2},
  [FIELD_RELEASED_INSTRUMENTS]:{name:'releasedInstrumentsV1',kind:'keyed',dtype:DTYPE_F64,width:5},
  [FIELD_BODY_CELLS]:{name:'bodyCellsV1',kind:'keyed',dtype:DTYPE_U32,width:3},
  [FIELD_CRUMBS]:{name:'crumbsV1',kind:'keyed',dtype:DTYPE_U32,width:2},
  [FIELD_LOOSE_LEDGER]:{name:'looseLedgerV1',kind:'keyed',dtype:DTYPE_U32,width:2},
  [FIELD_START_ISLANDS]:{name:'startIslandsV1',kind:'keyed',dtype:DTYPE_U32,width:3},
  [FIELD_STAYS]:{name:'staysV1',kind:'keyed',dtype:DTYPE_F64,width:9},
  [FIELD_SOFT_NODES]:{name:'softNodesV1',kind:'keyed',dtype:DTYPE_U32,width:3},
  [FIELD_SOFT_PIECES]:{name:'softPiecesV1',kind:'keyed',dtype:DTYPE_U32,width:25},
  [FIELD_CUT_LINKS]:{name:'cutLinksV1',kind:'keyed',dtype:DTYPE_U32,width:3}};
const ITEM:Record<number,number>={[DTYPE_U32]:4,[DTYPE_I32]:4,[DTYPE_F64]:8};
function typed(dtype:number,n:number):Rows{return dtype===DTYPE_U32?new Uint32Array(n):dtype===DTYPE_I32?new Int32Array(n):new Float64Array(n);}
function view(dtype:number,buffer:ArrayBuffer):Rows{return dtype===DTYPE_U32?new Uint32Array(buffer):dtype===DTYPE_I32?new Int32Array(buffer):new Float64Array(buffer);}

/** One decoded record: ranges are [start,count] pairs (RANGES); keys/deleted are ascending (KEYED, FULL keyed). */
export interface FieldRecord {field:number;op:number;width:number;rows:number;revision:number;base:number;
  ranges?:Uint32Array;keys?:Int32Array;deleted?:Int32Array;data?:Rows}
/** A persistent field buffer: rows*width live elements of data (capacity may be larger); keyed fields hold keys. */
export interface FieldBuffer {field:number;revision:number;width:number;rows:number;data:Rows;keys?:Int32Array}

export function parseRecord(body:Uint8Array,wallWidth?:number):FieldRecord {
  if(body.byteLength<RECORD_BYTES)fail('record header');
  const v=new DataView(body.buffer,body.byteOffset,body.byteLength);
  const field=v.getUint16(0,true),packed=body[2]&128,op=body[2]&127,dtype=body[3],width=v.getUint32(4,true),rows=v.getUint32(8,true);
  const revision=v.getUint32(12,true),base=v.getUint32(16,true),count=v.getUint32(20,true),deleted=v.getUint32(24,true);
  const spec=SPEC[field];
  if(packed&&(field!==FIELD_MATERIAL_WALL||width!==35||(op!==RECORD_FULL&&op!==RECORD_KEYED)))fail('packed wall');
  const declaredWidth=field===FIELD_MATERIAL_WALL&&wallWidth!==undefined?(op===RECORD_ABSENT?0:wallWidth):spec?.width;
  if(!spec||spec.dtype!==dtype||declaredWidth!==width||op>RECORD_ABSENT||
    (field===FIELD_MATERIAL_WALL&&op===RECORD_RANGES))fail('record header');
  const item=ITEM[dtype];let o=RECORD_BYTES;
  const take=(n:number,size:number)=>{const b=own(body,o,n*size);if(b.byteLength!==n*size)fail('record size');o+=n*size;return b;};
  const align=()=>{o+=pad8(o);};
  // Native mask walls omit null blocks and all-negative clamped distances.
  // Expand once, before the ordinary revision and key merge.
  const keyedData=()=>{
    if(!packed)return view(dtype,take(count*width,item));
    const flags=new Uint32Array(take(count,4)),data=new Uint32Array(count*width);
    for(let i=0;i<count;i++){
      if(flags[i]>=(1<<20)||(flags[i]&(3<<18))===(3<<18))fail('packed wall flags');
      data[i*width]=flags[i]&0x7ffff;
    }
    for(const [skip,lo,hi] of [[1<<16,1,3],[1<<17,3,19],[3<<18,19,35]]){
      for(let i=0;i<count;i++){
        const at=i*width;
        if(flags[i]&skip){
          if(lo!==1)data.fill(lo===19&&(flags[i]&(1<<19))?0x81818181:0x7f7f7f7f,at+lo,at+hi);
        }else{
          if(o+4*(hi-lo)>body.byteLength)fail('record size');
          for(let j=lo;j<hi;j++,o+=4)data[at+j]=v.getUint32(o,true);
        }
      }
    }
    return data;
  };
  const rec:FieldRecord={field,op,width,rows,revision,base};
  if(op===RECORD_FULL&&spec.kind==='dense')rec.data=view(dtype,take(rows*width,item));
  else if(op===RECORD_FULL){rec.keys=new Int32Array(take(count,4));align();rec.data=keyedData();}
  else if(op===RECORD_RANGES){
    rec.ranges=new Uint32Array(take(2*count,4));
    let n=0;for(let i=0;i<count;i++)n+=rec.ranges[2*i+1];
    rec.data=view(dtype,take(n*width,item));
  }else if(op===RECORD_KEYED){
    rec.keys=new Int32Array(take(count,4));align();rec.data=keyedData();
    rec.deleted=new Int32Array(take(deleted,4));o+=pad8(deleted*4);
  }
  if(o!==body.byteLength)fail('record size');
  return rec;
}

function withCapacity(data:Rows,elements:number,dtype:number):Rows{
  if(data.length>=elements)return data;
  const next=typed(dtype,Math.max(elements,2*data.length,64));next.set(data);return next;
}

/** Applies ``rec`` to ``held`` in place where it can (the persistent buffer); returns the buffer, or null for ABSENT. */
export function applyRecord(held:FieldBuffer|undefined,rec:FieldRecord,spareWall?:Uint32Array):FieldBuffer|null {
  const spec=SPEC[rec.field],w=rec.width;
  if(rec.op===RECORD_ABSENT)return null;
  if(rec.op===RECORD_FULL){
    const data=withCapacity(held&&held.data.constructor===rec.data!.constructor?held.data:typed(spec.dtype,0),rec.data!.length,spec.dtype);
    data.set(rec.data!);
    if(spec.kind==='dense')return Object.assign(held??{} as FieldBuffer,{field:rec.field,revision:rec.revision,width:w,rows:rec.rows,data,keys:undefined});
    return Object.assign(held??{} as FieldBuffer,{field:rec.field,revision:rec.revision,width:w,rows:rec.rows,data,keys:new Int32Array(rec.keys!)});
  }
  if(!held||held.revision!==rec.base)return fail('record base revision');
  if(rec.op===RECORD_RANGES){
    const keep=Math.min(held.rows,rec.rows),data=withCapacity(held.data,rec.rows*w,spec.dtype);
    const written=new Uint8Array(rec.rows);written.fill(1,0,keep);
    let at=0;
    for(let i=0;i<rec.ranges!.length;i+=2){
      const start=rec.ranges![i],count=rec.ranges![i+1];
      if(start+count>rec.rows)fail('record range');
      data.set(rec.data!.subarray(at*w,(at+count)*w),start*w);written.fill(1,start,start+count);at+=count;
    }
    if(written.indexOf(0)>=0)fail('record leaves rows unwritten');
    held.data=data;held.rows=rec.rows;held.revision=rec.revision;return held;
  }
  // KEYED: merge the ascending upserts into the ascending held keys, then drop the deleted keys.
  const oldKeys=held.keys!,oldRows=held.data,up=rec.keys!,rows=rec.data!,del=rec.deleted!;
  const n=held.rows;
  // Bound a malformed advertised count before allocating. An upsert often
  // replaces almost every key, so n + up.length can be twice the live size.
  if(rec.rows>n+up.length)fail('record key count');
  // Ordered native delivery can return a retired mask for this merge.
  // Every live word is overwritten. Never write either of the merge inputs.
  const spare=rec.field===FIELD_MATERIAL_WALL&&w===35&&spareWall&&
    spareWall.buffer!==oldRows.buffer&&spareWall.buffer!==rows.buffer?spareWall:undefined;
  const keys=new Int32Array(rec.rows),data=spare
    ?(spare.length>=rec.rows*w?spare:new Uint32Array(Math.max(2*spare.length,rec.rows*w)))
    :typed(spec.dtype,rec.rows*w);
  let i=0,j=0,d=0,k=0;
  const deleted=(key:number)=>{while(d<del.length&&del[d]<key)d++;return d<del.length&&del[d]===key;};
  while(i<n||j<up.length){
    const takeUp=j<up.length&&(i>=n||up[j]<=oldKeys[i]);
    const key=takeUp?up[j]:oldKeys[i];
    if(takeUp){if(i<n&&oldKeys[i]===key)i++;}
    if(!deleted(key)){
      if(k===rec.rows)fail('record key count');
      keys[k]=key;
      // Keep acknowledged bases immutable without allocating a typed view
      // for every surviving row of the displacement and material tables.
      const source=takeUp?rows:oldRows,offset=(takeUp?j:i)*w;
      for(let c=0;c<w;c++)data[k*w+c]=source[offset+c];
      k++;
    }
    if(takeUp)j++;else i++;
  }
  if(k!==rec.rows)fail('record key count');
  held.keys=keys;held.data=data;held.rows=k;held.revision=rec.revision;return held;
}

/** One record equal to ``first`` then ``second`` (same field; ``second`` edits ``first``'s revision): union of
 * ranges or keys, the later rows win. A renderer that receives frames faster than it draws coalesces them. */
export function coalesceRecords(first:FieldRecord,second:FieldRecord):FieldRecord {
  if(first.field!==second.field)fail('coalesce across fields');
  if(second.op===RECORD_FULL||second.op===RECORD_ABSENT)return second;
  if(second.base!==first.revision||first.op===RECORD_ABSENT)fail('record base revision');
  const spec=SPEC[first.field],w=first.width;
  if(first.op===RECORD_FULL){
    const held=applyRecord(undefined,first)!,after=applyRecord(held,second)!;
    return {field:first.field,op:RECORD_FULL,width:w,rows:after.rows,revision:second.revision,base:0,
      data:after.data.slice(0,after.rows*w) as Rows,...(after.keys?{keys:after.keys.slice()}:{})};
  }
  if(spec.kind==='dense'){
    const rows=new Map<number,Rows>();
    for(const rec of [first,second]){
      let at=0;
      for(let i=0;i<rec.ranges!.length;i+=2){
        for(let r=0;r<rec.ranges![i+1];r++,at++){const row=rec.ranges![i]+r;if(row<second.rows)rows.set(row,rec.data!.subarray(at*w,(at+1)*w));}
      }
    }
    const index=[...rows.keys()].sort((a,b)=>a-b),data=typed(spec.dtype,index.length*w),ranges:number[]=[];
    index.forEach((row,k)=>{data.set(rows.get(row)!,k*w);if(k&&index[k-1]===row-1)ranges[ranges.length-1]++;else ranges.push(row,1);});
    return {field:first.field,op:RECORD_RANGES,width:w,rows:second.rows,revision:second.revision,base:first.base,
      ranges:Uint32Array.from(ranges),data};
  }
  const up=new Map<number,Rows>(),deleted=new Set<number>(first.deleted);
  first.keys!.forEach((key,k)=>up.set(key,first.data!.subarray(k*w,(k+1)*w)));
  for(const key of second.deleted!){up.delete(key);deleted.add(key);}
  second.keys!.forEach((key,k)=>{up.set(key,second.data!.subarray(k*w,(k+1)*w));deleted.delete(key);});
  const keys=Int32Array.from([...up.keys()].sort((a,b)=>a-b)),data=typed(spec.dtype,keys.length*w);
  keys.forEach((key,k)=>data.set(up.get(key)!,k*w));
  return {field:first.field,op:RECORD_KEYED,width:w,rows:second.rows,revision:second.revision,base:first.base,keys,data,
    deleted:Int32Array.from([...deleted].sort((a,b)=>a-b))};
}

/** The JSON view value a buffer stands for (exactly the value the JSON path sends). */
function jsonValue(buffer:FieldBuffer,packet?:Record<string,unknown>):unknown {
  const live=buffer.data.subarray(0,buffer.rows*buffer.width),w=buffer.width;
  switch(buffer.field){
    case FIELD_PIAL_POSITIONS:return {...packet,[PIAL_FIELD]:b64(new Uint8Array(live.buffer,live.byteOffset,live.byteLength))};
    case FIELD_REMOVED:return Array.from(buffer.keys!.subarray(0,buffer.rows));
    case FIELD_MOVED:{const out=new Array(buffer.rows);for(let i=0;i<out.length;i++)out[i]=[live[2*i],live[2*i+1]];return out;}
    default:{
      const out:Record<string,unknown>={};
      for(let i=0;i<buffer.rows;i++)out[String(buffer.keys![i])]=w===1?live[i]:Array.from(live.subarray(i*w,(i+1)*w));
      return out;
    }
  }
}

/** Decodes FIELD frames into JSON-form replies; keeps one persistent buffer per typed field of the held view. */
export class FieldStreamDecoder {
  private token:string|null=null;
  readonly buffers=new Map<number,FieldBuffer>();
  clear(){this.buffers.clear();this.token=null;}
  /** The JSON-form reply (a view delta or full reply) of a FIELD frame, its records and its typed arrays. */
  decode(frame:StreamFrame):{header:FieldHeader;reply:Record<string,unknown>;arrays:FieldArrays;records:FieldRecord[]} {
    const h=header(frame);
    if(h.kind!==STREAM_FIELD)fail('not a field frame');
    const p=h.payload,dv=new DataView(p.buffer,p.byteOffset,p.byteLength);
    const seq=dv.getUint32(0,true),count=dv.getUint32(4,true),flags=dv.getUint32(8,true),skipped=dv.getUint32(12,true);
    const tokenBytes=dv.getUint16(48,true),baseBytes=dv.getUint16(50,true);
    let offset=FIELD_BYTES;
    const token=text.decode(p.subarray(offset,offset+tokenBytes)),base=text.decode(p.subarray(offset+tokenBytes,offset+tokenBytes+baseBytes));
    offset+=tokenBytes+baseBytes+pad8(tokenBytes+baseBytes);
    const head:FieldHeader={seq,full:!!(flags&1),final:!!(flags&2),skipped,stateId:'sha256:'+hex(p.subarray(16,48)),token,base,
      buildMs:dv.getFloat64(56,true)};
    let reply:Record<string,unknown>|null=null;
    const arrays:FieldArrays={},seen=new Set<number>(),records:FieldRecord[]=[];
    for(let i=0;i<count;i++){
      if(offset+SECTION_BYTES>p.byteLength)fail('section header');
      const code=dv.getUint16(offset,true),n=dv.getUint32(offset+4,true),size=Number(dv.getBigUint64(offset+8,true));
      const body=p.subarray(offset+SECTION_BYTES,offset+SECTION_BYTES+size);
      if(body.byteLength!==size||(code!==RECORD&&seen.has(code)))fail('section '+code);
      seen.add(code);offset+=SECTION_BYTES+size;
      if(code===REPLY_JSON)reply=JSON.parse(text.decode(body.subarray(0,n)));
      else if(code===REMOVED_ADDED)arrays.removedAdded=i32(body,0,n);
      else if(code===REMOVED_DROPPED)arrays.removedDropped=i32(body,0,n);
      else if(code===REMOVAL_ROWS)arrays.removalRowsChanged=i32(body,0,n);
      else if(code===RECORD){
        const rec=parseRecord(body.subarray(0,n));
        if(records.some(r=>r.field===rec.field))fail('repeated record');
        records.push(rec);
      }else fail('unknown section '+code);
    }
    if(offset!==p.byteLength||!reply)fail('frame body');
    const wire=reply as Record<string,unknown>&{view:Record<string,unknown>;viewDelta?:Record<string,unknown>};
    const v=wire.view;
    // A full frame, or a delta of a base this decoder does not hold, starts from no buffers: only FULL records apply.
    if(!wire.viewDelta||base!==this.token)this.buffers.clear();
    for(const rec of records){
      const before=this.buffers.get(rec.field),previousRows=before?before.rows:-1;
      const after=applyRecord(before,rec);
      if(!after){this.buffers.delete(rec.field);continue;}
      this.buffers.set(rec.field,after);
      const name=SPEC[rec.field].name,live=after.data.subarray(0,after.rows*after.width);
      if(rec.field===FIELD_PIAL_POSITIONS){
        const packet=v[PIAL] as Record<string,unknown>|undefined;
        if(!packet||typeof packet!=='object')fail('pial packet');
        arrays.pialRows=new Uint32Array(live);arrays.pialRowsF32=new Float32Array(arrays.pialRows.buffer);
        if(rec.op===RECORD_RANGES&&previousRows===after.rows&&wire.viewDelta){
          // The base64 field as range edits of the base's string (surgical-view-delta.ts applyPialRanges): 3 rows of
          // 16 bytes are 64 characters, so each edited group of three rows is one aligned replacement.
          const changed:number[]=[];
          for(let r=0;r<rec.ranges!.length;r+=2)for(let k=0;k<rec.ranges![r+1];k++)changed.push(rec.ranges![r]+k);
          arrays.pialRowsChanged=Uint32Array.from(changed);
          const bytes=new Uint8Array(arrays.pialRows.buffer),length=4*Math.ceil(bytes.length/3),edits:[number,string][]=[];
          let previous=-1;
          for(const row of changed){
            const group=Math.floor(row/3);
            if(group===previous)continue;
            previous=group;
            edits.push([group*64,b64(bytes.subarray(group*48,Math.min(bytes.length,group*48+48)))]);
          }
          if(edits.length){delete v[PIAL];wire.viewDelta.pialPositionRanges={length,edits};}
          else v[PIAL]=jsonValue(after,packet!);
        }else v[PIAL]=jsonValue(after,packet!);
        continue;
      }
      v[name]=jsonValue(after);
      if(rec.field===FIELD_REMOVED)arrays.removed=new Int32Array(after.keys!.subarray(0,after.rows));
      else if(rec.field===FIELD_MOVED)arrays.moved=new Int32Array(live);
      else if(rec.field===FIELD_DEFORMATION){arrays.deformationKeys=new Int32Array(after.keys!);arrays.deformation=new Float64Array(live);}
    }
    this.token=token;
    if(arrays.removedAdded)wire.viewDelta!.removedCells={added:Array.from(arrays.removedAdded),dropped:Array.from(arrays.removedDropped??[])};
    if(arrays.removalRowsChanged)wire.viewDelta!.removalFieldV1Changed=Array.from(arrays.removalRowsChanged);
    return {header:head,reply:wire,arrays:{...arrays,records},records};
  }
}
