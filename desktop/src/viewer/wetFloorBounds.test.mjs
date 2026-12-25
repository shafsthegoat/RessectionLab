import assert from 'node:assert/strict';
import test from 'node:test';
import {BufferGeometry} from 'three';
import {WetFloorBuffer} from './surgicalFieldOptics.ts';

const shape=[32,24,16];
const cell=([x,y,z],[,ny,nz]=shape)=>(x*ny+y)*nz+z;
const ledger=(...entries)=>Object.freeze(Object.fromEntries(entries.map(([point,value])=>[cell(point),value])));
const indices=Uint32Array.of(0,1,2);

function tile(center,axis=0,sign=1){
  const normal=[0,0,0];normal[axis]=sign;
  const positions=Float32Array.from([[-.25,-.25],[.25,-.25],[0,.5]].flatMap(([u,v])=>{
    const p=[...center];
    p[(axis+1)%3]+=u;p[(axis+2)%3]+=v;
    return p;
  }));
  return {geometry:new BufferGeometry(),positions,motion:new Float32Array(12),
    normals:Float32Array.from([...normal,...normal,...normal])};
}

function sample(buffer,tiles,wet,grid=shape){
  buffer.reset();
  let probes=0;
  for(const {geometry,positions,motion,normals} of tiles){
    const block=buffer.tile(geometry,indices,positions,motion,4,normals,wet,grid);
    if(!block)continue;
    probes++;
    const id=buffer.cell(block,0,0,3,6,...grid,wet);
    if(id>=0)buffer.add(buffer.vertex(0,positions,normals),buffer.vertex(1,positions,normals),buffer.vertex(2,positions,normals),id);
  }
  return {triangles:structuredClone(buffer.triangles),cells:buffer.cells.slice(0,buffer.triangles.length),probes};
}

function compare(optimized,reference,tiles,wet,grid=shape){
  const {probes,...actual}=sample(optimized,tiles,wet,grid);
  const {probes:referenceProbes,...expected}=sample(reference,tiles,wet,grid);
  assert.deepEqual(actual,expected);
  return {...actual,probes,referenceProbes};
}

test('wet bounds reject disjoint tiles and preserve ordered samples at both reaches on every axis',()=>{
  const optimized=new WetFloorBuffer(true),reference=new WetFloorBuffer(false);
  const center=[8,8,8],wet=ledger([center,1],[[26,21,13],0],[[0,0,0],-.5]);
  const tiles=[];
  for(let axis=0;axis<3;axis++){
    for(const [coordinate,sign] of [[9.7,1],[9.700002,1],[6.300001,-1],[6.299998,-1],[9.05,1],[2,1],[15,-1]]){
      const posed=[...center];posed[axis]=coordinate;
      tiles.push(tile(posed,axis,sign));
    }
  }
  const result=compare(optimized,reference,tiles,wet);
  assert.equal(result.referenceProbes,21);
  assert.ok(result.probes<result.referenceProbes);
  assert.deepEqual(result.cells,Array(9).fill(cell(center)));
});

test('wet bounds follow dry and wet ledgers, ties, motion, replacement tiles and a changed grid',()=>{
  const optimized=new WetFloorBuffer(true),reference=new WetFloorBuffer(false);
  let tiles=[tile([8.5,8,8]),tile([25.5,8,8])];
  const c7=[7,8,8],c8=[8,8,8],c9=[9,8,8],c10=[10,8,8],remote=[25,8,8];
  const check=(wet,expected,grid=shape)=>{
    const {cells}=compare(optimized,reference,tiles,wet,grid);
    assert.deepEqual(cells,expected.map(point=>cell(point,grid)));
  };
  check(ledger([remote,1]),[remote]);
  check(ledger([c8,1],[c7,1],[remote,1]),[c8,remote]);
  check(ledger([c8,.25],[c7,1],[remote,1]),[c7,remote]);
  check(ledger([c7,.5],[remote,1]),[c7,remote]);
  check(ledger([c8,.75],[c7,.5],[remote,1]),[c8,remote]);
  const moved=ledger([c8,.25],[c9,1]);
  check(moved,[c8]);
  tiles[0].motion[0]=tiles[0].motion[4]=tiles[0].motion[8]=1;
  check(moved,[c9]);
  tiles[0].motion[0]=tiles[0].motion[4]=tiles[0].motion[8]=15;
  check(moved,[]);
  tiles[0].motion.fill(0);
  check(moved,[c8]);
  tiles[0]=tile([8.5,8,8],0,-1);
  check(ledger([c10,1]),[c10]);
  check(ledger([c10,0]),[]);
  check(ledger([c10,1]),[c10]);

  const otherShape=[32,48,16];
  const sameLedger=ledger([c8,1]);
  tiles=[tile([8.5,8,8]),tile([4.5,8,8])];
  check(sameLedger,[c8]);
  check(sameLedger,[[4,8,8]],otherShape);
  check(sameLedger,[c8]);
});

test('non-Float32 owner normals retain the ordered probes',()=>{
  const optimized=new WetFloorBuffer(true),reference=new WetFloorBuffer(false);
  const wall=tile([9.75,8,8]),center=[8,8,8];
  // Double subnormals make 1.2 * component / length round to 4/3.
  // The far probe reaches cell 8 beyond the Float32 bounds expansion.
  wall.normals=Float64Array.from(wall.normals,x=>x*3*Number.MIN_VALUE);
  const result=compare(optimized,reference,[wall],ledger([center,1]));
  assert.equal(result.probes,1);
  assert.deepEqual(result.cells,[cell(center)]);
});

test('transferred wet corners retain the exact sampled floor across ties, motion, drying and reuse',async()=>{
  const {BufferAttribute}=await import('three');
  const tiles=[tile([8.95,8,8]),tile([28,9,9]),tile([10,8,8])];
  for(const {geometry,positions,normals} of tiles){
    geometry.setIndex(new BufferAttribute(indices,1));
    geometry.setAttribute('position',new BufferAttribute(positions,3));
    geometry.setAttribute('ownerNormal',new BufferAttribute(normals,3));
  }
  const worker=new WetFloorBuffer(),live=new WetFloorBuffer(),reference=new WetFloorBuffer(false);
  for(const i of [0,0,1,2,3,0]){
    const wet=i===3?{}:ledger([[8,8,8],1],[[9,8,8],i],[[27,9,9],.25]);
    tiles[0].motion[0]=i*.8;
    const expected=sample(reference,tiles,wet);
    live.reset();
    for(const {geometry,positions,motion,normals} of tiles){
      const rows=worker.sampleBlock(geometry,indices,positions,motion,normals,wet,shape);
      if(rows)live.adoptBlock(geometry,structuredClone(rows,{transfer:[rows.buffer]}));
    }
    assert.deepEqual(live.triangles,expected.triangles);
    assert.deepEqual(live.cells.slice(0,live.triangles.length),expected.cells);
  }
});

test('worker rejection covers the inverse affine, rounding, clamp and a wet ledger coming back',async()=>{
  const {NativeCorticalMotion}=await import('./nativeCorticalMotion.ts');
  const {posedFloorBounds}=await import('./surgicalFieldOptics.ts');
  const field=new NativeCorticalMotion(shape,[[0,-2,0,5],[.5,0,0,0],[0,0,.25,4],[0,0,0,1]],{},()=>true);
  const buffer=new WetFloorBuffer(),block=tile([5,4,5]),margin=field.motionBound(Float64Array.of(2/3,1/3,-1/3),0);
  const bounds=posedFloorBounds(block.positions);
  assert.ok(margin>4&&margin<4.01);
  assert.equal(buffer.outsideWetLedger(bounds,ledger([[17,4,5],1]),shape,margin),true);
  assert.equal(buffer.outsideWetLedger(bounds,ledger([[8,4,5],1]),shape,margin),false);
  assert.equal(buffer.outsideWetLedger(bounds,ledger([[17,4,5],1]),shape,field.motionBound(new Float64Array(),12)),false);
  assert.equal(buffer.outsideWetLedger(bounds,ledger([[17,4,5],1]),shape,NaN),false);
});

test('wet block extrema and shared seam fills follow only their inputs, in exact face order',async()=>{
  const {WetBlocks}=await import('./surgicalFieldOptics.ts');
  const floor=new WetFloorBuffer(),blocks=new WetBlocks();
  const a=new BufferGeometry(),b=new BufferGeometry();
  const values={1:.123456789,2:.42,3:1.2};
  const point=x=>[Math.fround(x),1,2,0,0,0,1,0,0];
  const triangles=[[point(1),point(1.0001),point(-.0002)],[point(1),point(0),point(.0625)],[point(-.0002),point(0),point(1)]];
  const check=(order,down,rebuilt)=>{
    floor.reset();
    const sums=new Map(),addresses=[];
    let lo=Infinity,hi=-Infinity;
    for(const id of order){
      const start=floor.triangles.length;
      for(const i of id===a?[0,1]:[2]){
        floor.triangles.push(triangles[i]);
        floor.cells[floor.triangles.length-1]=i+1;
        for(const v of triangles[i]){
          const key=v.slice(0,3).map(x=>x.toFixed(3)).join(',');
          let sum=sums.get(key);if(!sum)sums.set(key,sum=[0,0]);
          sum[0]+=Math.min(1,values[i+1]);sum[1]++;addresses.push(sum);
          if(down){
            const h=v[0]*down[0]+v[1]*down[1]+v[2]*down[2];
            lo=Math.min(lo,h);hi=Math.max(hi,h);
          }
        }
      }
      floor.adoptions.push({token:id,start,end:floor.triangles.length});
    }
    assert.ok(blocks.resolve(floor,values,1,down));
    assert.equal(blocks.rebuilt,rebuilt);
    assert.equal(blocks.low,lo);assert.equal(blocks.high,hi);
    addresses.forEach(([sum,n],i)=>assert.equal(blocks.seams.fill(i),sum/n));
  };
  const d=[1,.333,-.75];
  check([a,b],d,2);check([a,b],d.slice(),0);
  values[3]=.123;check([a,b],d,0);
  triangles[0][0][0]=Math.fround(1.0002);check([a,b],d,1);
  triangles[0][0][0]=Math.fround(-.0002);check([a,b],d,1);
  check([b,a],d,0);check([b],d,0);check([b,a],null,2);
  values[3]=0;
  assert.equal(blocks.resolve(floor,values,1,null),false);
  values[3]=.876;check([a,b],d,2);
});
