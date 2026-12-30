/** Detached, ordered FIELD 4 and 5 snapshots. The consumer never spares
 * these buffers for a later merge. Keep the legacy object view available
 * to probes and reports, without decoding a tuple per cell per unit. */
export type FieldColumns={keys:Int32Array;values:Float64Array};
const vectors=new WeakMap<object,VectorRows>();
const fluids=new WeakMap<object,FieldColumns>();
export function vectorRows(record?:object){return record&&vectors.get(record);}
export function fluidRows(record?:object){return record&&fluids.get(record);}

export class VectorRows {
  readonly keys:Int32Array;
  readonly values:Float64Array;
  private readonly slots:Int32Array;
  constructor(keys:Int32Array,values:Float64Array,prior?:VectorRows){
    this.keys=keys;
    this.values=values;
    if(prior&&prior.matches(keys)){
      this.slots=prior.slots;
      return;
    }
    let size=8;
    while(size<keys.length*2)size*=2;
    const slots=this.slots=new Int32Array(size);
    for(let i=0;i<keys.length;i++){
      let at=this.hash(keys[i]);
      while(slots[at])at=(at+1)&(size-1);
      slots[at]=i+1;
    }
  }
  private matches(keys:Int32Array){
    if(keys.length!==this.keys.length)return false;
    for(let i=0;i<keys.length;i++)if(keys[i]!==this.keys[i])return false;
    return true;
  }
  /** Slots are shared only after comparing every key of the detached snapshots. */
  sameLayout(prior?:VectorRows){return this.slots===prior?.slots;}
  private hash(id:number){return Math.imul(id^(id>>>16),0x45d9f3b)&(this.slots.length-1);}
  offset(id:number){
    const {slots,keys}=this;
    let at=this.hash(id);
    while(slots[at]){
      const i=slots[at]-1;
      if(keys[i]===id)return 3*i;
      at=(at+1)&(slots.length-1);
    }
    return -1;
  }
  read(id:number,into:[number,number,number]){
    const i=this.offset(id);
    if(i<0)return;
    const v=this.values;
    into[0]=v[i];into[1]=v[i+1];into[2]=v[i+2];
    return into;
  }
  changed(prior?:VectorRows){
    if(!prior)return this.keys.length;
    let fresh=0;
    for(let i=0;i<this.keys.length;i++){
      const o=this.slots===prior.slots?i*3:prior.offset(this.keys[i]);
      if(o<0||!Object.is(this.values[3*i],prior.values[o])||!Object.is(this.values[3*i+1],prior.values[o+1])||
        !Object.is(this.values[3*i+2],prior.values[o+2]))fresh++;
    }
    return fresh;
  }
  /** Only consumers of the old object API materialise individual tuples.
   * Worker messages carry the columns, never this read-only facade. */
  record(){
    type Dict=Record<string,[number,number,number]>;
    const target:Dict={};
    const offset=(key:string|symbol)=>typeof key==='string'&&String(+key)===key?this.offset(+key):-1;
    const record=new Proxy(target,{
      ownKeys:()=>Array.from(this.keys,String),
      has:(_,key)=>Reflect.has(target,key)||offset(key)>=0,
      getOwnPropertyDescriptor:(_,key)=>Reflect.getOwnPropertyDescriptor(target,key)??
        (offset(key)<0?undefined:{enumerable:true,configurable:true,get:()=>Reflect.get(record,key)}),
      get:(_,key)=>{
        if(Reflect.has(target,key))return Reflect.get(target,key);
        const at=offset(key);
        if(at<0)return;
        return target[key as string]=[this.values[at],this.values[at+1],this.values[at+2]];
      },
    }) as Dict;
    vectors.set(record,this);
    return record;
  }
}

export function fluidRecord(keys:Int32Array,values:Float64Array){
  // Optical readers also perform sparse numeric lookups and may post a
  // plain object to the legacy liquid worker. Keep scalar values there.
  const record:Record<string,number>={};
  for(let i=0;i<keys.length;i++)record[keys[i]]=values[i];
  fluids.set(record,{keys,values});
  return record;
}
