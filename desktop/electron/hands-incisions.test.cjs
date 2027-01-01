'use strict';
const assert=require('node:assert/strict');
const {test}=require('node:test');
const {lineOf,pattern}=require('./hands-incisions.cjs');
const {azimuth}=require('./hands-workload.cjs');

for(const count of [10,20])test(count+' 10 mm patient strokes share one desk registration and cross at full lift',()=>{
  const path=pattern(count),c=Math.cos(azimuth),s=Math.sin(azimuth);
  assert.deepEqual(path,pattern(count));
  if(count===10)assert.deepEqual(path,pattern());
  assert.equal(path.length,176*count);
  const lines=Array.from({length:count},(_,i)=>lineOf(i)/3).sort((a,b)=>a-b);
  assert.deepEqual(lines.slice(1).map((x,i)=>Math.round(1e6*(x-lines[i]))/1e6),Array(count-1).fill(count===10?2:1));
  let last=[-15*c,-15*s,36];
  for(let i=0;i<count;i++){
    const pass=path.filter(p=>p.stroke===i);
    assert.equal(pass.length,176);
    assert.deepEqual([...new Set(pass.map(p=>p.phase))],['cross','approach','draw','lift','air']);
    const draw=pass.filter(p=>p.phase==='draw');
    assert.equal(draw.length,72);
    let along=-15;
    for(const {phase,position,quaternion} of pass){
      const [x,y,z]=position;
      assert.ok(Math.abs(Math.hypot(...quaternion)-1)<1e-8);
      assert.ok(Math.hypot(...position.map((v,j)=>v-last[j]))<1.8);
      if(phase==='cross'||phase==='air')assert.equal(z,36);
      if(phase==='draw'){
        assert.ok(Math.abs((y*c-x*s)-lineOf(i))<=.241);
        assert.ok(x*c+y*s>along);
        along=x*c+y*s;
        assert.ok(Math.abs(z-1)<.451);
      }
      last=position;
    }
    assert.ok(Math.abs((along+15)/3-10)<1e-8);
  }
});
