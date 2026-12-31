'use strict';
// A single, bounded status channel. This input never reaches a goal setter.
const net = require('node:net');
const slots = ['left','right'];
const steps = ['intrinsics','desk','tips','volume','check'];
const object = o => !!o && typeof o==='object' && !Array.isArray(o);
const only = (o,keys) => object(o) && Object.keys(o).every(k=>keys.includes(k));
const name = s => typeof s==='string' && s.length>0 && s.length<=256;
const number = n => Number.isFinite(n) && n>=0;
const optional = n => n===undefined || number(n);
const point = p => Array.isArray(p) && p.length===3 && p.every(v=>Number.isFinite(v) && Math.abs(v)<1e6);
const scale = s => Number.isFinite(s) && s>=1 && s<=5;
function validTouch(t) {
  return only(t,['pen','index','progress','cached','phase']) && ['A','B'].includes(t.pen) &&
    ['missing','place','pivot','hold','settle','angle','faces','retry'].includes(t.phase) &&
    (t.index===0 || t.index===1) && number(t.progress) && t.progress<=1 &&
    typeof t.cached==='boolean' && (!t.cached || t.index===1) && (t.phase!=='retry' || t.index===1) &&
    (t.phase!=='pivot' || t.index===0);
}
function validFrame(r) {
  if(!only(r,['v','epochMs','cameras','camera','fps','inferenceMs','hands','pens','calibration','scale','recording','replaying','error']) ||
      r.v!==1 || !number(r.epochMs) || !number(r.fps) || !number(r.inferenceMs) || !scale(r.scale) ||
      !Array.isArray(r.cameras) || r.cameras.length>64 || !r.cameras.every(name) || !(r.camera===null || name(r.camera)) ||
      typeof r.recording!=='boolean' || typeof r.replaying!=='boolean' || (r.error!==undefined && typeof r.error!=='string'))return false;
  const c=r.calibration;
  if(!only(c,['step','state','message','date','views','rmsPx','tipMm','checkMm','center','touch']) ||
      (c.touch!==undefined && (c.state!=='busy' || !['tips','check'].includes(c.step) || !validTouch(c.touch))) ||
      !['camera',...steps].includes(c.step) || !['ready','busy','passed','failed'].includes(c.state) ||
      typeof c.message!=='string' || (c.date!==undefined && !name(c.date)) ||
      ![c.views,c.rmsPx,c.checkMm].every(optional) || (c.center!==undefined&&!point(c.center)) ||
      (c.tipMm!==undefined && (!only(c.tipMm,['A','B']) || !Object.values(c.tipMm).every(number))))return false;
  return Array.isArray(r.hands) && r.hands.length<=2 &&
    r.hands.every(h=>only(h,['slot','confidence','landmarks']) && slots.includes(h.slot) && number(h.confidence) &&
      h.confidence<=1 && Array.isArray(h.landmarks) && h.landmarks.length===21 && h.landmarks.every(point)) &&
    new Set(r.hands.map(h=>h.slot)).size===r.hands.length &&
    only(r.pens,slots) && Object.values(r.pens).every(p=>only(p,['pen','position','quaternion']) &&
      ['A','B'].includes(p.pen) && point(p.position) && Array.isArray(p.quaternion) && p.quaternion.length===4 &&
      p.quaternion.every(Number.isFinite) && Math.abs(Math.hypot(...p.quaternion)-1)<.001);
}
function validControl(c) {
  if (!object(c)) return false;
  switch(c.kind) {
    case 'camera': return only(c,['kind','name']) && name(c.name);
    case 'addPen': case 'singlePen': return only(c,['kind']);
    case 'calibrate': return only(c,['kind','step']) && steps.includes(c.step);
    case 'scale': return only(c,['kind','scale']) && scale(c.scale);
    case 'jaw': return only(c,['kind','slot','maxMm']) && slots.includes(c.slot) && (c.maxMm===null || (number(c.maxMm)&&c.maxMm>0&&c.maxMm<=12));
    case 'apply': return only(c,['kind','slot','enabled']) && slots.includes(c.slot) && typeof c.enabled==='boolean';
    case 'action': return only(c,['kind','slot','action']) && slots.includes(c.slot) && ['take','release','extract'].includes(c.action);
    case 'clutch': case 'record': case 'replay': return only(c,['kind','enabled']) && typeof c.enabled==='boolean';
    default: return false;
  }
}
function telemetry(deliver, stop) {
  let writer, timer, latest;
  const interrupt = () => {
    if (!writer) return;
    writer.destroy();
    writer=undefined;
    clearTimeout(timer);
    timer=undefined;
    latest=undefined;
    stop();
    deliver(null);
  };
  const control = c => {
    if (writer && validControl(c) && !writer.write(JSON.stringify(c)+'\n')) interrupt();
  };
  const server = net.createServer(socket=>{
    if (writer) return socket.destroy();
    writer=socket;
    let pending='';
    const disconnected = () => { if (writer===socket) interrupt(); };
    socket.setEncoding('utf8');
    socket.setTimeout(30000,disconnected);
    for(const e of ['end','error','close']) socket.on(e,disconnected);
    socket.on('data',chunk=>{
      if (writer!==socket) return;
      pending+=chunk;
      let i;
      while((i=pending.indexOf('\n'))>=0){
        const line=pending.slice(0,i); pending=pending.slice(i+1);
        if (Buffer.byteLength(line)>16384) return interrupt();
        let r;
        try { r=JSON.parse(line); } catch { return interrupt(); }
        if (!validFrame(r)) return interrupt();
        const age=Date.now()-r.epochMs;
        if(age < -1 || age > 120) continue;
        latest=r;
        timer??=setTimeout(()=>{
          timer=undefined;
          if (latest && Date.now()-latest.epochMs<=120) deliver(latest);
          latest=undefined;
        },8);
      }
      if (Buffer.byteLength(pending)>16384) interrupt();
    });
  });
  return {server,interrupt,control};
}
module.exports={telemetry,validFrame,validControl};
