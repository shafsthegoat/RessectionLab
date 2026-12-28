// GPU control for the native cut material. Entirely synthetic, hidden and offscreen.
const {app, BrowserWindow} = require('electron');
const path = require('node:path');
const assert = require('node:assert/strict');
const {mkdtempSync, rmSync} = require('node:fs');
const profile = mkdtempSync(path.join(app.getPath('temp'), 'resectionlab-bone-'));
app.setPath('userData', profile);
app.dock?.hide();
app.on('quit', () => rmSync(profile, {force: true, recursive: true}));

const source = `
import * as T from 'three';
import {cutFaceFinish} from './src/viewer/sourceCutFace.ts';
import {boneTransmission,installBoneTransmission} from './src/viewer/thinBone.ts';

export function wedge() {
  // Six one-voxel strips, each with one more 0.5 mm sample under its floor.
  const size=[24,4,16], values=new Uint8Array(24*4*16);
  const renderer=new T.WebGLRenderer({antialias:false,preserveDrawingBuffer:true});
  renderer.outputColorSpace=T.LinearSRGBColorSpace;
  renderer.setSize(192,32);
  const camera=new T.OrthographicCamera(-3,3,.5,-.5,.1,20);
  camera.position.set(2.5,0,10);
  const scene=new T.Scene(), geo=new T.BufferGeometry();
  const pos=[], indices=[];
  for(let i=0;i<6;i++){
    const z=-.5+(i+1)/4;
    for(let x=4*i;x<4*i+4;x++)for(let y=0;y<4;y++)for(let k=0;k<16;k++){
      let kind=k<4?3:k<5+i?2:1;
      // Lower control row. No backing, empty tract, untouched surface,
      // two separated ledges totalling 2 mm and two thick strips.
      if(y===0){
        if(i===0&&kind===3)kind=0;
        if(i===1&&kind===2)kind=1;
        if(i===2&&kind===1)kind=0;
        if(i===3)kind=k>=8?1:k===7||k>=2&&k<=4?2:3;
      }
      values[(x*4+y)*16+k]=kind;
    }
    for(const [x,y] of [[-.5,-.5],[.5,-.5],[.5,.5],[-.5,.5]])pos.push(i+x,y,z);
    for(const v of [0,1,2,0,2,3])indices.push(i*4+v);
  }
  geo.setAttribute('position',new T.Float32BufferAttribute(pos,3));
  geo.setIndex(indices);geo.computeVertexNormals();
  for(const name of ['cutDepth','cutTotal'])
    geo.setAttribute(name,new T.BufferAttribute(new Float32Array(24).fill(name==='cutDepth'?.5:1),1));
  const bed=new T.Mesh(new T.PlaneGeometry(6,1),new T.MeshBasicMaterial());
  const floor=new T.Mesh(geo,new T.MeshStandardMaterial());
  cutFaceFinish(floor.material,'bone');
  installBoneTransmission(floor,{size,values,n:4,spacingMm:2,origin:[0,0,-4],outward:[0,0,1]});
  bed.position.set(2.5,0,-1);
  scene.add(floor,bed,new T.AmbientLight(0xffffff,1));
  function pixels(color,row=16){
    bed.material.color.setHex(color);
    renderer.render(scene,camera);
    const gl=renderer.getContext(), rgba=new Uint8Array(192*4);
    gl.readPixels(0,row,192,1,gl.RGBA,gl.UNSIGNED_BYTE,rgba);
    return Array.from({length:6},(_,i)=>Array.from(rgba.slice(128*i+64,128*i+68)));
  }
  // Compare all 3,072 thick pixels with the unmodified cut material.
  const cue=floor.material;
  floor.material=new T.MeshStandardMaterial();
  cutFaceFinish(floor.material,'bone');
  const thick=()=>{
    bed.material.color.setHex(0xff0000);
    renderer.render(scene,camera);
    const gl=renderer.getContext(), pixels=new Uint8Array(96*32*4);
    gl.readPixels(96,0,96,32,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
    return pixels;
  };
  const before=thick();
  floor.material.dispose();
  floor.material=cue;
  const after=thick();
  let changed=0,peak=0;
  for(let i=0;i<before.length;i+=4){
    let diff=0;
    for(let c=0;c<4;c++)diff=Math.max(diff,Math.abs(before[i+c]-after[i+c]));
    if(diff)changed++;
    peak=Math.max(peak,diff);
  }
  const red=pixels(0xff0000),blue=pixels(0x0000ff);
  const control=[pixels(0xff0000,4),pixels(0x0000ff,4)];
  // A second opaque surface behind the bone, submitted last, must fail the depth test.
  const late=bed.clone();late.material=new T.MeshBasicMaterial({color:0x00ff00});
  late.position.z=-.75;late.renderOrder=3;scene.add(late);
  const lateBlue=pixels(0x0000ff);
  renderer.dispose();
  return {red,blue,late:lateBlue,control,changed,peak,share:[.5,1,1.5,2,2.5,3].map(boneTransmission)};
}
`;

app.whenReady().then(async () => {
  const root=path.resolve(__dirname,'..'), entry=path.join(root,'wedge.ts');
  const {build}=await import('vite');
  const result=await build({root,configFile:false,logLevel:'error',define:{'process.env.NODE_ENV':'"production"'},
    plugins:[{name:'synthetic-wedge',resolveId:id=>id===entry?id:null,load:id=>id===entry?source:null}],
    build:{write:false,minify:false,lib:{entry,name:'Check',formats:['iife']}}});
  const bundle=[result].flat().flatMap(r=>r.output).find(r=>r.type==='chunk').code;
  const window=new BrowserWindow({show:false,webPreferences:{sandbox:true,contextIsolation:true,nodeIntegration:false}});
  window.show=()=>{throw Error('hidden only');};
  await window.loadURL('data:text/html,<title>Bone material test</title>');
  const output=await window.webContents.executeJavaScript(bundle+';(()=>{try{return Check.wedge()}catch(e){return {error:e.stack}}})()');
  if(output.error)throw Error(output.error);
  const {red,blue,late,control,changed,peak,share}=output;
  // M2 Pro blending can round an opaque channel by one code value.
  assert.ok(peak<=1 && changed<=4,JSON.stringify({changed,peak}));
  assert.deepEqual(control[0],control[1]);
  assert.deepEqual(late,blue);
  for(let i=0;i<6;i++){
    const change=red[i][0]-blue[i][0], expected=255*share[i];
    assert.ok(Math.abs(change-expected)<2,JSON.stringify({i,change,expected,red,blue}));
    if(i>=3)assert.deepEqual(red[i],blue[i]);
  }
  console.log(JSON.stringify({red,blue,late,changed,peak}));
  app.exit(0);
}).catch(error=>{console.error(error);app.exit(1);});
