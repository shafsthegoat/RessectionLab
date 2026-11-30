import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {capAxes,decodeSection,decodeUnresolvedVessels,SectionCap} from './sectionCap.ts';
import {sampleSection,paintSolidSection} from './operativeSection.ts';

const affine=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
const plane={origin:[-.5,-.5,0],across:[1,0,0],down:[0,1,0],width:3,height:1,stepMm:1};
const identity={caseHash:'case',sceneId:'scene',stateId:'state',branchId:'branch',position:8};
const layers=[{name:'Cortex',kind:'soft_tissue',color:'#ddbbbb',mask:new Uint8Array(3)},
  {name:'Skull',kind:'bone',color:'#e8dbb8',mask:new Uint8Array(3)}];
const regions=[{name:'Skull',id:411},{name:'Cortex',id:17}];
function packet(request,labels){
  const bytes=Buffer.alloc(labels.length*2);
  labels.forEach((label,i)=>bytes.writeUInt16LE(label,i*2));
  return {...request,status:'ready',frameIndex:request.frameIndex??null,width:request.plane.width,height:request.plane.height,
    regionIdsU16LE:bytes.toString('base64')};
}

test('the cut axes follow the head exterior and the accepted cap leaves a bright unowned cell open',()=>{
  const {across,down}=capAxes([1,0,0],[0,0,1]);
  assert.deepEqual(down.map(v=>v||0),[0,0,-1]);
  assert.ok(Math.abs(across[1])===1);
  const request={...identity,plane};
  const labels=decodeSection(packet(request,[411,0,17]),request,regions,layers);
  assert.deepEqual([...labels],[2,0,1], 'registry IDs are mapped to compartment indices');
  const sample=sampleSection(layers,Float32Array.from([40,500,30]),[3,1,1],affine,plane,labels);
  const pixels=paintSolidSection(sample,layers);
  assert.deepEqual([pixels[3],pixels[7],pixels[11]],[255,0,255]);
  // The preoperative sample still reads the source mask and image independently.
  const source=sampleSection([{...layers[0],mask:Uint8Array.from([0,1,0])}],Float32Array.from([40,500,30]),[3,1,1],affine,plane);
  assert.deepEqual([...source.label],[0,1,0]);
  assert.equal(source.signal[1],500);
});

test('a packet must match the accepted case, branch, state, cursor, frame and dimensions',()=>{
  const request={...identity,frameIndex:1,plane};
  const packed=packet(request,[411,0,17]);
  for (const [field,value] of [['caseHash','other'],['sceneId','other'],['stateId','other'],['branchId','other'],
    ['position',9],['frameIndex',null],['width',2],['height',2],['regionIdsU16LE',''],
    ['plane',{...plane,origin:[0,0,0]}]]){
    assert.equal(decodeSection({...packed,[field]:value},request,regions,layers),null,field);
  }
  assert.equal(decodeSection(packet(request,[411,2,17]),request,regions,layers),null);
});

test('a delayed section from another state cannot become visible or pickable',async()=>{
  const section=new SectionCap(),volume={caseHash:'case',shape:[3,1,1],mri:Float32Array.from([40,500,30]),compartments:layers};
  const p=new THREE.Plane(new THREE.Vector3(0,0,1),0),centre=new THREE.Vector3();
  const pending=[];
  const read=request=>new Promise(resolve=>pending.push({request,resolve}));
  const update=stateId=>section.update(p,volume,affine,centre,[1,0,0],regions,{identity:{...identity,stateId},read},()=>{});
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  update('old');await flush();update('new');await flush();
  assert.equal(pending.length,1,'one bounded section request in flight');
  pending[0].resolve(packet(pending[0].request,new Uint16Array(340*340).fill(411)));await flush();
  assert.equal(section.mesh.visible,false);
  update('new');await flush();
  assert.equal(pending.length,2);
  pending[1].resolve({...pending[0].request,status:'unavailable'});await flush();
  update('new');
  assert.equal(section.status,'unavailable');
  assert.equal(section.layerAt(new THREE.Vector2(.5,.5)),null);
  assert.equal(section.rgbaAt(new THREE.Vector2(.5,.5)),null);
  section.dispose();
});

test('the pick diagnostic reads the same installed texels as the rendered cap',async()=>{
  const section=new SectionCap(),volume={caseHash:'case',shape:[3,1,1],mri:Float32Array.from([40,500,30]),compartments:layers};
  const p=new THREE.Plane(new THREE.Vector3(0,0,1),0),centre=new THREE.Vector3();
  const read=async request=>{
    const {width,height}=request.plane,labels=new Uint16Array(width*height);
    const middle=Math.floor(height/2)*width+Math.floor(width/2);
    labels[middle]=411;
    const bit=middle+3,mask=Buffer.alloc(Math.ceil(labels.length/8));
    mask[bit>>3]=1<<(bit&7);
    return {...packet(request,labels),vascularCoverage:{annularWallSamples:0,unboundVesselSamples:1},
      unresolvedVesselMaskBitsLE:mask.toString('base64')};
  };
  const update=()=>section.update(p,volume,affine,centre,[1,0,0],regions,{identity,read},()=>{});
  update();await new Promise(resolve=>setImmediate(resolve));update();
  assert.equal(section.status,'ready');
  assert.equal(section.layerAt(new THREE.Vector2(.5,.5)),'Skull');
  assert.equal(section.classificationAt(new THREE.Vector2(.5,.5)),'solid');
  assert.equal(section.rgbaAt(new THREE.Vector2(.5,.5))[3],255);
  assert.deepEqual(section.rgbaAt(new THREE.Vector2(.51,.5)),[0,0,0,0]);
  assert.equal(section.classificationAt(new THREE.Vector2(.51,.5)),'unresolved-vessel');
  assert.equal(section.classificationAt(new THREE.Vector2(.52,.5)),'open');
  assert.equal(section.layerAt(new THREE.Vector2(.51,.5)),null);
  section.dispose();
});

test('local uncertainty masks are checked and prior label-only sections remain readable',async()=>{
  const labels=Uint16Array.from([2,0,1]),request={...identity,plane};
  const legacy=packet(request,[411,0,17]);
  assert.equal(decodeUnresolvedVessels(legacy,labels),undefined);
  assert.deepEqual(decodeSection(legacy,request,regions,layers),labels);
  const encode=(byte,count=1)=>(
    {...legacy,unresolvedVesselMaskBitsLE:Buffer.from([byte]).toString('base64'),
      vascularCoverage:{annularWallSamples:0,unboundVesselSamples:count}}
  );
  assert.deepEqual(decodeUnresolvedVessels(encode(2),labels),Uint8Array.from([2]));
  for(const invalid of [encode(1),encode(8),encode(2,2),{...encode(2),unresolvedVesselMaskBitsLE:'garbage'},
    {...encode(2),unresolvedVesselMaskBitsLE:'!!!='}])assert.equal(decodeUnresolvedVessels(invalid,labels),null);
  const section=new SectionCap(),volume={caseHash:'case',shape:[3,1,1],mri:Float32Array.from([40,500,30]),compartments:layers};
  const p=new THREE.Plane(new THREE.Vector3(0,0,1),0),centre=new THREE.Vector3();
  const read=async request=>packet(request,new Uint16Array(request.plane.width*request.plane.height));
  const update=()=>section.update(p,volume,affine,centre,[1,0,0],regions,{identity,read},()=>{});
  update();await new Promise(resolve=>setImmediate(resolve));update();
  assert.equal(section.status,'ready');
  assert.equal(section.classificationAt(new THREE.Vector2(.5,.5)),'indeterminate');
  section.dispose();
});
