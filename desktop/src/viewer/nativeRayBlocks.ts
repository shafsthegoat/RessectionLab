/** Broad phase only. A ray outside a run's rest bounds expanded by the
 * maximum per-axis displacement cannot hit any displayed triangle in it.
 * Runs stay in original face order, including hidden faces (collapsed). */
export const runSize=96*3;
export function nativeRayBlocks(position:Float32Array,index:Uint32Array|Uint16Array|null){
  const count=index?.length??position.length/3;
  const boxes=new Float32Array(6*Math.ceil(count/runSize));
  for(let start=0,b=0;start<count;start+=runSize,b+=6){
    let lx=Infinity,ly=Infinity,lz=Infinity,hx=-Infinity,hy=-Infinity,hz=-Infinity;
    for(let i=start,end=Math.min(start+runSize,count);i<end;i++){
      const k=3*(index?index[i]:i),x=position[k],y=position[k+1],z=position[k+2];
      lx=Math.min(lx,x);ly=Math.min(ly,y);lz=Math.min(lz,z);
      hx=Math.max(hx,x);hy=Math.max(hy,y);hz=Math.max(hz,z);
    }
    boxes[b]=lx;boxes[b+1]=ly;boxes[b+2]=lz;boxes[b+3]=hx;boxes[b+4]=hy;boxes[b+5]=hz;
  }
  return boxes;
}
