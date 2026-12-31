import {microscopeBasis,projectToPane} from './live-manipulation.ts';
import {namesStop,PLACED_LOAD_THRESHOLD_N} from './sandbox.ts';
import {stopKeys,type AcceptedSlotPose,type StopBody,type StopKey} from './surgical-state-stream.ts';
import type {SurfaceHit} from './sandbox-probe.ts';

type Projection={position:number[];target:number[];up:number[];verticalFovDeg:number};
type Rect={left:number;top:number;width:number;height:number};
type Probe=(from:readonly number[],toward:readonly number[])=>SurfaceHit|null;
export interface StopMark {
  key:StopKey;
  shaft:boolean;
  at:[number,number]|null;
  visibility:'visible'|'covered'|'outside'|'missing'|'unknown';
  cover?:string;
}

function visibleClass(hit:SurfaceHit) {
  const object=hit.object.toLowerCase();
  if(/pial|:pia\b|cortex/.test(object))return 'cortex';
  if(/:skin|scalp/.test(object))return 'scalp';
  if(/dura/.test(object)||hit.material==='membrane')return 'dura';
  if(/skull|bone|diplo/.test(object)||hit.material==='bone')return 'bone';
  if(/vein/.test(object))return 'vein';
  if(/artery/.test(object))return 'artery';
  if(/vessel/.test(object)||hit.material==='vessel')return 'vessel';
  return 'tissue';
}

const surfaceOf=(body:StopBody)=>({
  bone:'bone',dura:'dura',foldedDura:'dura',scalp:'scalp',foldedScalp:'scalp',vein:'vein',artery:'artery',
  vessel:'vessel',tissue:'tissue',contactLimit:'tissue',looseBody:'piece',otherInstrument:'instrument',placedInstrument:'instrument',
})[body];

/** Only a named stop of this drawn pose can supply a mark. Never promote
 * a last effect, an intended motion or the mouth centre to a contact. */
export function hasStop(hand:AcceptedSlotPose) {
  if(!hand.inserted||(!hand.grip&&hand.held&&hand.instrument==='brain_retractor'))return false;
  const loaded=hand.stiffForceN==null?namesStop(hand):hand.stiffForceN>=PLACED_LOAD_THRESHOLD_N;
  return !!(hand.contactLimited||loaded||hand.stopTip==='contactLimit')&&stopKeys.some(key=>hand[key]);
}
export function stopMarks(hand:AcceptedSlotPose, projection:Projection|null, rect:Rect|null, probe:Probe,
                          instrumentAt?:(x:number,y:number)=>number|null):StopMark[] {
  if(!hasStop(hand))return [];
  const basis=projection&&microscopeBasis(projection);
  const marks:StopMark[]=[];
  for(const key of stopKeys) {
    const stop=hand[key];
    if(!stop)continue;
    const witness=hand.stopPoints?.[key],shaft=witness?.shaft??key.endsWith('Shaft');
    if(!projection||!rect||!basis||!witness||rect.width<=0||rect.height<=0) {
      marks.push({key,shaft,at:null,visibility:'unknown'});
      continue;
    }
    const pane=projectToPane(basis,witness.point,projection.verticalFovDeg,rect.width,rect.height);
    if(!pane||pane[0]<0||pane[1]<0||pane[0]>=rect.width||pane[1]>=rect.height) {
      marks.push({key,shaft,at:null,visibility:'outside'});
      continue;
    }
    const at:[number,number]=[Math.round(rect.left+pane[0]),Math.round(rect.top+pane[1])];
    const ray=witness.point.map((x,i)=>x-projection.position[i]),distance=Math.hypot(...ray);
    const hit=probe(projection.position,ray.map(x=>x/distance));
    const body=surfaceOf(stop),cover=hit&&visibleClass(hit);
    // The camera probe only tests anatomy. An instrument can be visible
    // without any tissue behind it. A generic vessel gives no subtype.
    const along=hit?hit.distance-distance:Infinity;
    const same=body===cover||(body==='tissue'&&cover==='cortex')||
      (body==='vessel'&&(cover==='vein'||cover==='artery'));
    const shown=same&&Math.abs(along)<=1;
    // Looking down the shaft can put the entire handpiece in front of
    // the tip. Use the full-precision projection, before rounding the glyph.
    const metal=instrumentAt?.(rect.left+pane[0],rect.top+pane[1]);
    if(!shown&&cover&&along<0&&!(cover==='vessel'&&(body==='vein'||body==='artery')&&along>=-1))
      marks.push({key,shaft,at,visibility:'covered',cover});
    else if(metal!=null&&metal<distance-1)marks.push({key,shaft,at,visibility:'covered',cover:'instrument'});
    else if(shown)marks.push({key,shaft,at,visibility:'visible'});
    else if(body==='instrument'||body==='piece')marks.push({key,shaft,at,visibility:'visible'});
    else marks.push({key,shaft,at,visibility:'missing'});
  }
  return marks;
}

/** The hand's existing contact sentence names its stop and provenance. */
export function visibilityWords(marks:readonly StopMark[]|undefined) {
  const lines=new Set<string>();
  for(const mark of marks??[]) {
    const what=mark.shaft?'Shaft stop':'Tip stop';
    if(mark.visibility==='outside')lines.add(what+' outside the frame');
    if(mark.visibility==='unknown')lines.add(what+' · visibility UNKNOWN');
    if(mark.visibility==='missing')lines.add(what+' not visible in this view');
    if(mark.visibility==='covered') {
      const cover=mark.cover==='instrument'?'an instrument':mark.cover==='cortex'?'the cortex':mark.cover==='dura'?'assumed dura':
        ['vein','artery','vessel'].includes(mark.cover??'')?'a vessel':mark.cover;
      lines.add(what+' hidden behind '+cover);
    }
  }
  return [...lines].join(' · ');
}
