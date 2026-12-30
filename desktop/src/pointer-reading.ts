/** What the navigation system says of its pointer (engine: surgical_navigation.pointer_screen). Only the position it reports, the registration error
 * the scene declares and whether the tip touches come this far: the row also names the scan's region at that point and its distance to the planned
 * tumour, and neither is for the page. The reported position is not the tip: it carries the declared error, as the screen of such a system does. */
export interface PointerReading {reportedImageRasMm:[number,number,number];registrationRmsMm:number|null;contact:boolean}
export interface LinkedPointerReading extends PointerReading {/** Grows with each reading the panes are to follow. */index:number;slot:string}

export function pointerReading(readout:unknown):PointerReading|null{
  const row=readout as {kind?:unknown;reportedImageRasMm?:unknown;registration?:{declaredTargetErrorRmsMm?:unknown}|null;contact?:unknown}|null|undefined;
  if(!row||typeof row!=='object'||row.kind!=='navigation')return null;
  const at=row.reportedImageRasMm,rms=row.registration?.declaredTargetErrorRmsMm;
  if(!Array.isArray(at)||at.length!==3||!at.every(Number.isFinite))throw Error('EPISODE_INVALID: navigation reading');
  return {reportedImageRasMm:[at[0],at[1],at[2]],registrationRmsMm:typeof rms==='number'&&Number.isFinite(rms)?rms:null,contact:row.contact===true};
}

export const pointerText=(reading:{reportedImageRasMm:readonly number[];registrationRmsMm?:number|null})=>
  `Navigation · RAS ${reading.reportedImageRasMm.map(v=>v.toFixed(1)).join(' / ')} mm`
  +(typeof reading.registrationRmsMm==='number'?` · declared registration RMS ${reading.registrationRmsMm.toFixed(1)} mm`:'')+' · uncompensated for shift';

/** The readings the linked slices follow: the newest one, at most every `everyMs`. A pointer that rests sends the same place again and again; that is
 * one reading, so slices the user has stepped away stay where they are until the pointer moves or is asked anew (`press`, the input it answers). */
export class PointerFollower {
  private last:{at:readonly number[];press:number|null}|null=null;
  private waiting:Omit<LinkedPointerReading,'index'>|null=null;
  private timer:ReturnType<typeof setTimeout>|null=null;
  private index=0;
  private readonly show:(reading:LinkedPointerReading)=>void;
  private readonly everyMs:number;
  constructor(show:(reading:LinkedPointerReading)=>void,everyMs=100){this.show=show;this.everyMs=everyMs;}
  take(slot:string,reading:PointerReading,press:number|null=null){
    const last=this.last;
    if(last&&last.press===press&&Math.hypot(...reading.reportedImageRasMm.map((v,i)=>v-last.at[i]))<.05)return;
    this.last={at:reading.reportedImageRasMm,press};
    this.waiting={...reading,slot};
    if(this.timer===null)this.flush();
  }
  private flush(){
    const next=this.waiting;this.waiting=null;this.timer=null;
    if(!next)return;
    this.show({...next,index:++this.index});
    this.timer=setTimeout(()=>this.flush(),this.everyMs);
  }
  /** Another session or start: what is waiting is not shown. */
  clear(){if(this.timer!==null)clearTimeout(this.timer);this.timer=null;this.waiting=null;this.last=null;}
}
