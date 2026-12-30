'use strict';
// One display-only peer. Camera data is never parsed as hand telemetry.
const net=require('node:net');
const fields=['epochMs','step','jpeg','pen','index','faces','ambiguous','delta'];
function validPreview(p) {
  if(!p || !Number.isFinite(p.epochMs) || Object.keys(p).some(k=>!fields.includes(k)) ||
     !['camera','intrinsics','desk','tips','check'].includes(p.step) ||
     typeof p.jpeg!=='string' || p.jpeg.length>174764 || !p.jpeg.startsWith('/9j/') ||
     !/^[A-Za-z0-9+/]+=*$/.test(p.jpeg))return false;
  if(p.pen!==undefined){
    if(!['tips','check'].includes(p.step) || !['A','B'].includes(p.pen) ||
       !Number.isInteger(p.index) || p.index<0 || p.index>1 || !Number.isInteger(p.faces) ||
       p.faces<0 || p.faces>5 || typeof p.ambiguous!=='boolean' ||
       (p.delta!==undefined && (p.index!==1 || p.ambiguous || !Array.isArray(p.delta) || p.delta.length!==3 ||
         !p.delta.every(n=>Number.isFinite(n) && Math.abs(n)<=1500))))return false;
  } else if(Object.keys(p).length!==3)return false;
  // Only baseline JPEGs within the tracker's preview dimensions.
  const b=Buffer.from(p.jpeg,'base64');
  if(b.length<16 || b.readUInt16BE(b.length-2)!==0xffd9)return false;
  for(let i=2;i+10<b.length && b[i]===255;){
    const size=b.readUInt16BE(i+2);
    if(size<2 || i+size+2>b.length)return false;
    if(b[i+1]===0xc0){
      const h=b.readUInt16BE(i+5),w=b.readUInt16BE(i+7);
      return w>0 && h>0 && w<=768 && h<=576;
    }
    // Canvas JPEG fixtures may include an ICC profile ahead of quantization.
    if(b[i+1]!==0xdb && !(b[i+1]>=0xe0 && b[i+1]<=0xef))return false;
    i+=2+size;
  }
  return false;
}
function previewChannel(deliver) {
  let peer;
  const interrupt=()=>{
    if(peer){peer.destroy();peer=undefined;deliver(null);}
  };
  const server=net.createServer(socket=>{
    if(peer)return socket.destroy();
    peer=socket;
    let pending='', last=-Infinity;
    socket.setEncoding('utf8');
    for(const event of ['error','end','close'])socket.on(event,()=>{if(peer===socket)interrupt();});
    socket.on('data',chunk=>{
      if(peer!==socket)return;
      pending+=chunk;
      let i;
      while((i=pending.indexOf('\n'))>=0){
        if(i>180000)return interrupt();
        let row;
        try {row=JSON.parse(pending.slice(0,i));}catch{return interrupt();}
        pending=pending.slice(i+1);
        if(!validPreview(row))return interrupt();
        const age=Date.now()-row.epochMs;
        if(age< -1 || age>500 || row.epochMs-last<15)continue;
        last=row.epochMs;
        deliver(row);
      }
      if(pending.length>180000)interrupt();
    });
  });
  return {server,interrupt};
}
module.exports={previewChannel,validPreview};
