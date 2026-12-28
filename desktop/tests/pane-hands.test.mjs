// Looking at a scan never drops what a hand holds: the slice controls beside a manipulation pad in a real hidden window, with trusted input.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {existsSync} from 'node:fs';
import {mkdir,mkdtemp,readFile,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {build} from 'vite';

const root=fileURLToPath(new URL('../',import.meta.url)),electron=path.join(root,'node_modules/.bin/electron');
const page=`import {createElement as h,useState} from 'react';import {createRoot} from 'react-dom/client';
  import {SliceScrubber} from '${root}src/viewer/SliceScrubber.tsx';import {keepHands} from '${root}src/viewer/paneHands.ts';import {bindSteeringInterrupts} from '${root}src/live-manipulation.ts';
  function Pane(){const [value,setValue]=useState(0);window.slice=value;return h('div',{className:'pane',onMouseDown:keepHands},h('div',{id:'image',tabIndex:0,onWheel:e=>setValue(v=>v+Math.sign(e.deltaY))}),
    h(SliceScrubber,{title:'Axial',description:'',navigation:{value,min:-50,max:50,step:1},onChange:setValue}));}
  createRoot(document.getElementById('root')).render(h(Pane));
  const pad=document.getElementById('pad');window.stops=0;
  bindSteeringInterrupts({surfaces:[pad],window,document,signal:new AbortController().signal,stop:()=>window.stops++,activePointer:()=>null});`;
const html=js=>`<!doctype html><meta charset="utf-8"><style>body{margin:0}#pad{position:fixed;left:0;top:0;width:100px;height:100px}.pane{position:fixed;left:200px;top:0;width:300px;height:300px}#image{position:absolute;inset:0 40px 0 0}
  .rl-slice-scrubber{position:absolute;right:0;top:0;width:30px;height:300px;display:flex;flex-direction:column}.rl-slice-scrubber button{height:30px}.rl-slice-range{writing-mode:vertical-lr;direction:rtl;height:240px;margin:0}</style>
  <div id="pad" tabindex="0" data-operative-steering></div><div id="root"></div><script>${js.replaceAll('</script','<\\/script')}</script>`;
const main=`const {app,BrowserWindow}=require('electron');app.dock?.hide();app.whenReady().then(async()=>{
  const win=new BrowserWindow({show:false,focusable:false,width:600,height:400,useContentSize:true,webPreferences:{backgroundThrottling:false}}),wc=win.webContents,out={},wait=ms=>new Promise(r=>setTimeout(r,ms)),js=c=>wc.executeJavaScript(c);
  await wc.loadFile(process.argv.at(-1));wc.debugger.attach('1.3');await wc.debugger.sendCommand('Emulation.setFocusEmulationEnabled',{enabled:true});await wait(300);
  const at=(type,x,y,more={})=>wc.sendInputEvent({type,x,y,button:'left',clickCount:1,...more});
  const press=async(x,y,to)=>{at('mouseMove',x,y,{button:undefined});at('mouseDown',x,y);await wait(40);if(to){at('mouseMove',x,to,{modifiers:['leftButtonDown']});await wait(40);}at('mouseUp',x,to??y);await wait(60);};
  const steps={image:()=>press(300,150),next:()=>press(485,15),previous:()=>press(485,285),drag:()=>press(485,150,90),wheel:async()=>{wc.sendInputEvent({type:'mouseWheel',x:300,y:150,deltaX:0,deltaY:-120,canScroll:true});await wait(120);},
    end:()=>press(485,150,32),disabled:()=>press(485,15)};
  for(const hands of ['steer','down']){out[hands]=[];await js("document.querySelector('#pad').toggleAttribute('data-operative-steering',"+(hands==='steer')+")");
    for(const [name,step] of Object.entries(steps)){await js("pad.focus();window.stops=0");const before=await js('slice');await step();out[hands].push([name,await js('stops'),await js('document.activeElement.id||document.activeElement.tagName'),before,await js('slice'),await js("document.querySelector('button').disabled")]);}}
  console.log('SEEN '+JSON.stringify(out));app.exit(0);}).catch(e=>{console.error(e);app.exit(1);});`;

test('a press, a drag and the wheel in a slice pane work the pane and leave a steering hand its keyboard',{skip:!existsSync(electron)&&'no Electron'},async()=>{
  const dir=await mkdtemp(path.join(tmpdir(),'pane-hands-'));
  try{
    await mkdir(dir+'/src');await writeFile(dir+'/src/page.js',page);
    const built=await build({root:dir,configFile:false,logLevel:'error',define:{'process.env.NODE_ENV':'"production"'},resolve:{alias:['react-dom','react','lucide-react','three'].map(find=>({find:new RegExp('^'+find+'(?=/|$)'),replacement:root+'node_modules/'+find}))},
      build:{write:false,lib:{entry:dir+'/src/page.js',formats:['iife'],name:'Page'}}});
    await writeFile(dir+'/page.html',html([built].flat()[0].output[0].code));await writeFile(dir+'/main.cjs',main);
    const env={...process.env};delete env.ELECTRON_RUN_AS_NODE;
    const run=spawnSync(electron,[dir+'/main.cjs',dir+'/page.html'],{env,encoding:'utf8',timeout:60000}),seen=/^SEEN (.*)$/m.exec(run.stdout);
    assert.ok(seen,run.stderr||String(run.error));
    const {steer,down}=JSON.parse(seen[1]),row=(rows,name)=>rows.find(r=>r[0]===name);
    assert.deepEqual(steer.filter(([,stops,focus])=>stops||focus!=='pad'),[],'no hold ended, the pad keeps the keyboard');
    assert.equal(row(steer,'next')[4],row(steer,'next')[3]+1);assert.equal(row(steer,'previous')[4],row(steer,'previous')[3]-1);
    assert.ok(row(steer,'drag')[4]>15&&row(steer,'drag')[4]<40,'the scrubber follows the drag: '+row(steer,'drag')[4]);
    assert.notEqual(row(steer,'wheel')[4],row(steer,'wheel')[3]);assert.equal(row(steer,'end')[4],50);assert.equal(row(steer,'end')[5],true,'at the end the step up is disabled, and a press on it');
    assert.equal(row(down,'image')[2],'image','with the hands down a pane takes the keyboard as before');assert.equal(row(down,'image')[1],1);
  }finally{await rm(dir,{recursive:true,force:true});}
});
