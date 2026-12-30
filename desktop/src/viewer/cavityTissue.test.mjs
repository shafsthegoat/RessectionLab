import assert from 'node:assert/strict';
import test from 'node:test';
import {TissueClassField, wallTissueAttributes, wallTissueOf, TISSUE_CLASSES} from './cavityTissue.ts';

const regions = [
  {id: 1, name: 'Scalp skin', material: 'soft_tissue'}, {id: 7, name: 'Cerebral cortex', material: 'soft_tissue'},
  {id: 8, name: 'Cerebral white matter', material: 'soft_tissue'}, {id: 12, name: 'Arcuates (tract)', material: 'soft_tissue'},
  {id: 19, name: 'Tumour rim', material: 'tumor'}, {id: 20, name: 'Tumour core', material: 'tumor'}, {id: 21, name: 'Vein', material: 'vessel'},
  {id: 6, name: 'Dura (assumed)', material: 'membrane'},
];

test('labels map to the wall tissues; non-tissue labels carry none', () => {
  const of = id => { const r = regions.find(q => q.id === id); return wallTissueOf(r.name, r.material); };
  assert.deepEqual([7, 8, 12, 19, 20, 21, 1, 6].map(of), ['grey', 'white', 'white', 'rim', 'core', 'vessel', null, null]);
});

test('a 1 mm staircase label boundary is drawn as a smooth curve at the boundary, about 0.4 mm wide', () => {
  // Grey matter where x + y < 20 (a 45-degree staircase in cells), white matter elsewhere; z is uniform.
  const shape = [24, 24, 8], owner = new Uint16Array(shape[0] * shape[1] * shape[2]);
  for (let x = 0; x < 24; x++) for (let y = 0; y < 24; y++) for (let z = 0; z < 8; z++) owner[(x * 24 + y) * 8 + z] = x + y < 20 ? 7 : 8;
  const field = new TissueClassField(owner, shape, regions), w = new Float32Array(TISSUE_CLASSES.length), grey = TISSUE_CLASSES.indexOf('grey');
  // Along lines across the boundary (direction (1,1)/√2) at many offsets along it: the 0.5 crossing.
  const crossings = [];
  for (let s = 6; s <= 14; s += .125) {
    let prev = null;
    for (let t = -3; t <= 3; t += .01) {
      const x = s + t / Math.SQRT2, y = 19 - s + t / Math.SQRT2;
      field.weights(x, y, 4, 0, 0, 0, w);
      if (prev !== null && prev >= .5 && w[grey] < .5) { crossings.push(t); break; }
      prev = w[grey];
    }
  }
  // The label boundary (cell faces) lies on x + y = 19.5 on average: t = 0.5/√2 from the line x + y = 19.
  const mean = crossings.reduce((a, b) => a + b, 0) / crossings.length, ripple = Math.max(...crossings) - Math.min(...crossings);
  assert.ok(Math.abs(mean - .5 / Math.SQRT2) < .05, 'boundary position ' + mean);
  assert.ok(ripple < .05, 'staircase ripple ' + ripple + ' cells');
  // Transition width (10 % to 90 % grey) across the boundary.
  const at = t => { field.weights(10 + t / Math.SQRT2, 9 + t / Math.SQRT2 + .5 / Math.SQRT2 * 0, 4, 0, 0, 0, w); return w[grey]; };
  let t10 = null, t90 = null;
  for (let t = -2; t <= 2; t += .005) { const g = at(t); if (t90 === null && g < .9) t90 = t; if (t10 === null && g < .1) t10 = t; }
  assert.ok(t10 - t90 < .6 && t10 - t90 > .15, 'width ' + (t10 - t90));
});

test('per-vertex attributes: ivory white matter is lighter than the cortical ribbon; weights sum to one', () => {
  const shape = [10, 10, 10], owner = new Uint16Array(1000);
  for (let i = 0; i < 1000; i++) owner[i] = Math.floor(i / 100) < 5 ? 7 : 8;
  const field = new TissueClassField(owner, shape, regions);
  const {tint, tissue} = wallTissueAttributes(field, Float32Array.of(2, 5, 5, 8, 5, 5), Float32Array.of(0, 1, 0, 0, 1, 0));
  const lum = v => .2126 * tint[3 * v] + .7152 * tint[3 * v + 1] + .0722 * tint[3 * v + 2];
  assert.ok(lum(1) > 1.6 * lum(0), 'white matter clearly lighter');
  for (let v = 0; v < 2; v++) assert.ok(Math.abs(tissue[4 * v] + tissue[4 * v + 1] + tissue[4 * v + 2] + tissue[4 * v + 3] - 1) < 1e-3);
});

test('native first surface uses the full colour at a gap and on vessels, deep lighting finishes at reference precision',async()=>{
  const {DeepProbes,finishProbes}=await import('./cavityTissue.ts');
  const shape=[16,16,16],labels=Uint16Array.from({length:4096},(_,i)=>i%16<3?0:i%16===14?21:(i>>8)<8?7:19);
  const field=new TissueClassField(labels,shape,regions),positions=[],normals=[];
  for(let z=1;z<14;z+=.125){
    positions.push(7.6,8,z);normals.push(1,0,.1);
  }
  const p=Float32Array.from(positions),n=Float32Array.from(normals),probes=new DeepProbes(p.length/3);
  const first=wallTissueAttributes(field,p,n,undefined,undefined,true,probes);
  const ref=wallTissueAttributes(field,p,n,undefined,undefined,true);
  assert.ok(probes.count>0);
  const reply=finishProbes(field,probes.samples,probes.count);
  for(let i=0;i<probes.count;i++){
    const v=probes.indices[i];
    assert.ok(p[3*v+2]>3&&p[3*v+2]<11);
    for(let c=0;c<4;c++)assert.ok(Math.abs(first.tissue[4*v+c]-ref.tissue[4*v+c])<.01001);
    first.tint.set(reply.tint.subarray(3*i,3*i+3),3*v);
    first.tissue.set(reply.tissue.subarray(4*i,4*i+4),4*v);
  }
  assert.deepEqual(first,ref);
});

test('a late wall probe cannot paint a reused buffer, dropped block or reset episode',async()=>{
  const {BufferAttribute,BufferGeometry}=await import('three');
  const {NativeWallLight}=await import('./nativeWallLight.ts');
  const prior=globalThis.Worker,workers=[];
  globalThis.Worker=class{
    constructor(){workers.push(this);}
    postMessage(){}
    terminate(){}
    reply(seq,v){
      this.onmessage({data:{seq,key:5,tint:new Float32Array(3).fill(v),tissue:new Float32Array(4).fill(v)}});
    }
  };
  let draws=0;
  const init={labels:new Uint16Array(8),shape:[2,2,2],regions};
  const create=()=>new NativeWallLight(init,()=>draws++);
  const geometry=new BufferGeometry();
  for(const [name,n] of [['wallTint',3],['wallTissue',4],['position',3]])
    geometry.setAttribute(name,new BufferAttribute(new Float32Array(n),n));
  const probes={indices:Uint32Array.of(0),samples:new Float64Array(8),count:1};
  try{
    const first=create();
    first.replace(5,1,geometry,probes);
    first.replace(5,2,geometry,probes);
    workers[0].reply(1,3);
    assert.equal(draws,0);
    workers[0].reply(2,4);
    first.replace(5,3,geometry,probes);
    first.replace(5,4);
    workers[0].reply(3,8);
    assert.equal(draws,1);
    assert.equal(geometry.getAttribute('wallTissue').getX(0),4);
    first.replace(5,5,geometry,probes);
    first.dispose();
    const second=create();
    second.replace(5,5,geometry,probes);
    workers[0].reply(5,16);
    workers[1].reply(5,32);
    workers[1].reply(5,64);
    assert.equal(draws,2);
    assert.equal(geometry.getAttribute('wallTint').getX(0),32);
    assert.equal(geometry.getAttribute('position').getX(0),0);
    second.dispose();
  }finally{
    if(prior===undefined)delete globalThis.Worker;else globalThis.Worker=prior;
    geometry.dispose();
  }
});

test('sparse wall probes share a round-trip buffer and retain exact fallback input',async()=>{
  const {BufferAttribute,BufferGeometry}=await import('three');
  const {DeepProbes,finishProbes}=await import('./cavityTissue.ts');
  const {NativeWallLight}=await import('./nativeWallLight.ts');
  const shape=[4,4,4],labels=new Uint16Array(64).fill(7),field=new TissueClassField(labels,shape,regions);
  const probes=new DeepProbes(10000,true),weights=new Float32Array([.99,0,0,0,0]);
  assert.equal(probes.samples.length,0);
  for(let j=0;j<17;j++){probes.vertex=j;probes.add(2,2,2,weights);}
  assert.equal(probes.indices.length,32);
  const expected=finishProbes(field,probes.samples,probes.count);
  const prior=globalThis.Worker,geometry=new BufferGeometry();
  geometry.setAttribute('wallTint',new BufferAttribute(new Float32Array(51),3));
  geometry.setAttribute('wallTissue',new BufferAttribute(new Float32Array(68),4));
  let last,posts=0;
  globalThis.Worker=class{
    postMessage(input,transfer){
      if('labels' in input)return;
      if(posts++)assert.equal(input.samples.buffer,last);
      const msg=structuredClone(input,{transfer});
      assert.equal(input.samples.byteLength,0);
      if(posts===3){this.onerror();return;}
      const done=finishProbes(field,msg.samples,msg.count,msg.pooled);
      assert.equal(done.tint.buffer,done.tissue.buffer);
      assert.deepEqual(done,expected);
      const data=structuredClone({key:1,seq:msg.seq,...done},{transfer:[done.tint.buffer]});
      last=data.tint.buffer;
      this.onmessage({data});
    }
    terminate(){}
  };
  try{
    const worker=new NativeWallLight({shape,labels,regions},()=>{},true);
    for(let i=1;i<=3;i++){
      geometry.getAttribute('wallTint').array.fill(-1);
      worker.replace(1,i,geometry,probes);
      assert.deepEqual(geometry.getAttribute('wallTint').array,expected.tint);
      assert.equal(worker.pending.size,0);
    }
    assert.equal(posts,3);
    assert.equal(probes.samples.length,256);
    worker.dispose();
  }finally{
    if(prior===undefined)delete globalThis.Worker;else globalThis.Worker=prior;
    geometry.dispose();
  }
});

test('native tissue cache matches full lighting across reuse, permutations, growth, shrink and transfer',async()=>{
  const {NativeTissueTable,finishProbes}=await import('./cavityTissue.ts');
  const shape=[16,16,16],labels=Uint16Array.from({length:4096},(_,i)=>i%16<3?0:i%16===14?21:(i>>8)<8?7:19);
  const field=new TissueClassField(labels,shape,regions);
  for(const refine of [false,true]){
    const table=new NativeTissueTable();
    let hits=0,pending=0;
    for(const n of [128,128,136,64,51,32,19,1024,8192,16]){
      const p=Float32Array.from({length:3*n},(_,i)=>[7.6,8,1+((n-(i/3|0))%104)/8][i%3]);
      const q=Float32Array.from({length:3*n},(_,i)=>[-1,0,-.1][i%3]);
      const {hits:k,tissue,tint,probes}=table.update(field,p,q,refine);
      hits+=k;
      if(probes){
        pending+=probes.count;
        const reply=finishProbes(field,probes.samples,probes.count);
        for(let i=0;i<probes.count;i++){
          tint.set(reply.tint.subarray(3*i,3*i+3),3*probes.indices[i]);
          tissue.set(reply.tissue.subarray(4*i,4*i+4),4*probes.indices[i]);
        }
      }
      assert.deepEqual({tint,tissue},wallTissueAttributes(field,p,q.map(x=>-x),undefined,undefined,true));
      structuredClone({p,q,tint,tissue},{transfer:[p.buffer,q.buffer,tint.buffer,tissue.buffer]});
    }
    assert.ok(hits>0);
    assert.equal(pending>0,refine);
    assert.ok(table.bytes<2048);
  }
});

test('native tissue probes retain the separable float32 sums across block seams and grid edges',async()=>{
  const {TISSUE_SIGMA_CELLS:sigma}=await import('./cavityTissue.ts');
  const shape=[17,12,10],classes=[8,7,19,20,21],labels=[...classes,0,6];
  const owner=Uint16Array.from({length:17*12*10},(_,i)=>labels[(i*i+Math.floor(i/11))%labels.length]);
  const field=new TissueClassField(owner,shape,regions);
  const radius=Math.ceil(3*sigma),kernel=Float32Array.from({length:2*radius+1},(_,i)=>Math.exp(-((i-radius)**2)/(2*sigma**2)));
  // Independent unblocked convolution. Each complete z or y pass rounds
  // once, including when only part of a kernel overlaps the original grid.
  function expected(x,y,z,id){
    let sx=0;
    for(let i=0;i<kernel.length;i++){
      const a=x+i-radius;
      if(a<0||a>=shape[0])continue;
      let sy=0;
      for(let j=0;j<kernel.length;j++){
        const b=y+j-radius;
        if(b<0||b>=shape[1])continue;
        let sz=0;
        for(let k=0;k<kernel.length;k++){
          const c=z+k-radius;
          if(c>=0&&c<shape[2]&&owner[(a*shape[1]+b)*shape[2]+c]===id)sz+=kernel[k];
        }
        sy+=kernel[j]*Math.fround(sz);
      }
      sx+=kernel[i]*Math.fround(sy);
    }
    return Math.fround(sx);
  }
  const a=new Float32Array(5),b=new Float32Array(5);
  for(const x of [0,6,7,8,15,16])for(const y of [0,4,7,8,11])for(const z of [0,5,7,8,9]){
    assert.deepEqual(field.sample(x,y,z,a,true),Float32Array.from(classes,id=>expected(x,y,z,id)));
    for(const d of [-.25,.125,.625])
      assert.deepEqual(field.sample(x+d,y+d,z-d,a,true),field.sample(x+d,y+d,z-d,b));
  }
});
