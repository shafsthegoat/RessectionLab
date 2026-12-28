'use strict';
const {Quaternion,Vector3}=require('three');

// Device input only. The drawn pose at take supplies orientation. Never use a subsequent
// pose, admission result, force or tissue label to alter a trajectory.
function trial(kind,seed,initial) {
  const rows=[], seq={left:0,right:0};
  let state=seed>>>0;
  const noise=()=>((state=(Math.imul(state,1664525)+1013904223)>>>0)/2**32-.5);
  const slots=['left','right'];
  const add=(slot,tMs,source,type,pose={},fields={})=>rows.push({v:1,slot,seq:++seq[slot],tMs,source,
    kind:type,...(type==='end'?{}:{active:false,jawOpeningMm:null,...pose,...fields})});
  const both=(time,source,type,fn,fields)=>slots.forEach((slot,i)=>add(slot,time,source,type,fn?.(slot,1-2*i),fields));
  const pose=(slot,axial=0,roll=0,lateral=0,tilt=0)=>{
    const p=initial[slot], q=new Quaternion(...p.quaternion).normalize();
    const a=new Vector3(...p.position).add(new Vector3(lateral,0,axial).applyQuaternion(q));
    const turn=q.multiply(new Quaternion().setFromAxisAngle(new Vector3(0,0,1),roll*Math.PI/180))
      .multiply(new Quaternion().setFromAxisAngle(new Vector3(0,1,0),tilt*Math.PI/180));
    return {position:a.toArray(),quaternion:turn.toArray()};
  };
  if (kind==='aperture') {
    both(0,'A','take',slot=>pose(slot));
    for(let t=20;t<2400;t+=20) {
      add('left',t,'A','sample',pose('left'),{jawOpeningMm:t < 800 ? 1.5 : t < 1600 ? .75 : 1.25});
      add('right',t,'A','sample',pose('right'),{active:t>=500 && t<1200});
    }
    both(2400,'A','end');
  } else if (kind==='free' || kind==='contact') {
    let t=0;
    for(const mapping of ['absolute','incremental','return']) for(const speedMmPerSecond of [5,15]) for(const duration of [100,200,600]) {
      const source=[kind,mapping,speedMmPerSecond,duration].join('-');
      both(t,source,'take',slot=>pose(slot),{mapping,speedMmPerSecond});
      for(let dt=25;dt<=2*duration;dt+=25) {
        const f=1-Math.abs(1-dt/duration);
        both(t+dt,source,'sample',(slot,k)=>pose(slot,(kind==='free'?-3:3)*f,k*20*f));
      }
      // No additional outward samples. Observe the completed return before closing the gesture.
      both(t+2*duration+85,source,'end');
      t+=2*duration+550;
    }
  } else if (kind==='stress' || kind==='loaded') {
    const total=kind==='loaded'?52000:12000;
    for(const [i,slot] of slots.entries()) {
      let source='A';
      const k=1-2*i;
      for(let t=0;t<=total;t+=20) {
        if(t===total) {add(slot,t,source,'end');break;}
        if(kind==='stress' && !i && t>=2600 && t<2860) continue;
        if(t===0 || (kind==='stress' && !i && [3000,4500,6200].includes(t)) || (kind==='loaded' && !i && [4500,25000].includes(t))) {
          if(t===6200 || t===25000) source='B';
          add(slot,t,source,'take',pose(slot));continue;
        }
        if(kind==='stress' && t%340===0) { seq[slot]++;continue; }
        const time=t/1000, jitter=kind==='stress'?noise()*7:0;
        const wave=Math.asin(Math.sin(time*(i?2.4:1.8)))*2/Math.PI;
        const tremor=kind==='stress' ? .028*Math.sin(2*Math.PI*9*time)+noise()*.01:0;
        const jump=kind==='stress' && !i && (t===2860 || t===4400)?9:0;
        const axial=(i?-1.8:-.55)*wave+tremor+jump;
        const lateral=(i?1.2:.7)*Math.sin(time*(i?1.2:1.9));
        const rotation=k*13*Math.sin(time*(i?1.65:1.1));
        add(slot,t+jitter,source,'sample',pose(slot,axial,rotation,lateral,3*Math.sin(time*.8)));
      }
    }
  } else throw Error('Unknown hand trial');
  return rows.sort((a,b)=>a.tMs-b.tMs);
}
module.exports={trial};
