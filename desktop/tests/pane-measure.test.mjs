// A distance measured in a scan pane, in a real hidden window with trusted input: beside a manipulation pad that steers, in all three planes.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {existsSync} from 'node:fs';
import {mkdir,mkdtemp,readFile,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {build} from 'vite';
import {measureHelp} from '../src/viewer/paneMeasure.ts';

const root=fileURLToPath(new URL('../',import.meta.url)),electron=path.join(root,'node_modules/.bin/electron');
// The panes frame, click and draw as ViewerWorkspace does; `view` is what the renderer is given for each pane.
const page=`import {createElement as h,useState} from 'react';import {createRoot} from 'react-dom/client';
  import {SliceScrubber} from '${root}src/viewer/SliceScrubber.tsx';import {keepHands} from '${root}src/viewer/paneHands.ts';import {bindSteeringInterrupts} from '${root}src/live-manipulation.ts';
  import {PaneMeasureLayer,PaneRuler,usePaneMeasure} from '${root}src/viewer/PaneRuler.tsx';import {mprPixel,mprPoint,mprView} from '${root}src/viewer/mprFraming.ts';import {measureHelp} from '${root}src/viewer/paneMeasure.ts';import {inverseAffine,volumeBounds} from '${root}src/viewer/coordinates.ts';
  const affine=[[1,0,0,-100],[0,1.2,0,-120],[0,0,.8,-60],[0,0,0,1]],shape=[200,200,200],bounds=volumeBounds(shape,affine),W=210,H=170,HELP=measureHelp('T1CE',false),stored={fit:'anatomy',zoom:1.5};
  const PLANES=[['axial','Axial',2],['coronal','Coronal',1],['sagittal','Sagittal',0]];
  function Panes(){const [cursor,setCursor]=useState([12,9,40]),ruler=usePaneMeasure(stored,cursor,affine);window.read=at=>{ruler.clear();setCursor(at)};window.crosshair=cursor;window.view={};
    return PLANES.map(([plane,title,axis],i)=>{const view=mprView(bounds,bounds,plane,W,H,ruler.framing);window.view[plane]=view;window.pixel=(p,at)=>mprPixel(window.view[p],p,at);
      return h('div',{key:plane,className:'pane',id:plane,style:{left:110+i*250},onMouseDown:keepHands},h(PaneRuler,{title,on:ruler.plane===plane,help:HELP,onClick:()=>ruler.toggle(plane)}),
        h('div',{className:'image',tabIndex:0,onPointerDown:e=>{const r=e.currentTarget.getBoundingClientRect(),p=mprPoint(view,plane,cursor,e.clientX-r.left,e.clientY-r.top,inverseAffine(affine),shape);if(p)ruler.plane===plane?ruler.press(plane,p):setCursor(p);}},
          ruler.plane===plane&&h(PaneMeasureLayer,{title,view,plane,points:ruler.points,affine,help:HELP})),
        h(SliceScrubber,{title,description:'',navigation:{value:cursor[axis],min:-50,max:80,step:1},onChange:v=>setCursor(c=>c.map((n,k)=>k===axis?v:n))}));});}
  createRoot(document.getElementById('root')).render(h(Panes));
  const pad=document.getElementById('pad');window.stops=0;
  bindSteeringInterrupts({surfaces:[pad],window,document,signal:new AbortController().signal,stop:()=>window.stops++,activePointer:()=>null});`;
const html=(js,css)=>`<!doctype html><meta charset="utf-8"><style>${css}body{margin:0}#pad{position:fixed;left:0;top:0;width:100px;height:100px}body{font-family:-apple-system,sans-serif;letter-spacing:.04em}/* wider than the app's text: five lines */.pane{position:fixed;top:0;width:240px;height:200px}
  .pane .rl-pane-ruler{position:absolute;left:0;top:0;width:24px;height:24px}.image{position:absolute;left:0;top:30px;width:210px;height:170px}
  .rl-slice-scrubber{position:absolute;right:0;top:0;width:30px;height:200px;display:flex;flex-direction:column}.rl-slice-scrubber button{height:30px}.rl-slice-range{writing-mode:vertical-lr;height:140px;margin:0}</style>
  <div id="pad" tabindex="0" data-operative-steering></div><div id="root"></div><script>${js.replaceAll('</script','<\\/script')}</script>`;
const main=`const {app,BrowserWindow}=require('electron');app.dock?.hide();app.whenReady().then(async()=>{
  const win=new BrowserWindow({show:false,focusable:false,width:870,height:300,useContentSize:true,webPreferences:{backgroundThrottling:false}}),wc=win.webContents,out={},wait=ms=>new Promise(r=>setTimeout(r,ms)),js=c=>wc.executeJavaScript(c);
  await wc.loadFile(process.argv.at(-1));wc.debugger.attach('1.3');await wc.debugger.sendCommand('Emulation.setFocusEmulationEnabled',{enabled:true});await wait(300);await js('pad.focus()');
  const press=async([x,y])=>{for(const type of ['mouseMove','mouseDown','mouseUp'])wc.sendInputEvent({type,x:Math.round(x),y:Math.round(y),...(type!=='mouseMove'&&{button:'left',clickCount:1})});await wait(80);};
  const middle=q=>js("(b=>[b.left+b.width/2,b.top+b.height/2])(document.querySelector('"+q+"').getBoundingClientRect())");
  const see=plane=>js("({text:document.querySelector('#"+plane+" .rl-pane-measure')?.textContent??null,top:(t=>t&&t.getBoundingClientRect().top-t.closest('.image').getBoundingClientRect().top)(document.querySelector('#"+plane+" .rl-pane-measure')),line:document.querySelectorAll('#"+plane+" .rl-pane-line line').length,marks:document.querySelectorAll('#"+plane+" .rl-pane-line path').length,on:document.querySelector('#"+plane+" .rl-pane-ruler').ariaPressed,layers:document.querySelectorAll('.rl-pane-measure').length,view:structuredClone(window.view),crosshair,stops,focus:document.activeElement.id})");
  const at=async(plane,point)=>{const b=await js("(b=>[b.left,b.top])(document.querySelector('#"+plane+" .image').getBoundingClientRect())"),p=await js("pixel('"+plane+"',"+JSON.stringify(point)+")");return [b[0]+p[0],b[1]+p[1]];};
  for(const [plane,to] of [['axial',[8,6,0]],['coronal',[6,0,-8]],['sagittal',[0,-6,8]]]){
    const c=await js('crosshair'),end=c.map((n,i)=>n+to[i]),steps=out[plane]={before:await see(plane)};
    await press(await middle('#'+plane+' .rl-pane-ruler'));steps.on=await see(plane);
    await press(await at(plane,c));steps.one=await see(plane);await press(await at(plane,end));steps.two=await see(plane);await press(await at(plane,end));steps.three=await see(plane);await press(await at(plane,c));steps.again=await see(plane);
    await press(await middle('#'+plane+' .rl-slice-scrubber button'));steps.step=await see(plane);
    await press(await middle('#'+plane+' .rl-slice-scrubber button:last-child'));steps.previous=await see(plane);
    await press(await at(plane,c));await press(await at(plane,end));steps.redrawn=await see(plane);
    await js('read(['+c.map(n=>n+5)+'])');await wait(80);steps.read=await see(plane);await js('read(['+c+'])');await wait(80);steps.back=await see(plane);
    await press(await at(plane,c));steps.partial=await see(plane);
    await js('read(['+c+'])');await wait(80);steps.same=await see(plane);
    await press(await middle('#'+plane+' .rl-pane-ruler'));steps.off=await see(plane);
  }
  await press(await middle('#axial .rl-pane-ruler'));await press(await middle('#coronal .rl-pane-ruler'));out.other=[await see('axial'),await see('coronal')];
  console.log('SEEN '+JSON.stringify(out));app.exit(0);}).catch(e=>{console.error(e);app.exit(1);});`;

test('two clicks in a scan pane print the distance between them, and leave the crosshair, the framing and a steering hand as they were',{skip:!existsSync(electron)&&'no Electron'},async()=>{
  const dir=await mkdtemp(path.join(tmpdir(),'pane-measure-'));
  try{
    await mkdir(dir+'/src');await writeFile(dir+'/src/page.js',page);
    const built=await build({root:dir,configFile:false,logLevel:'error',define:{'process.env.NODE_ENV':'"production"'},resolve:{alias:['react-dom','react','lucide-react','three'].map(find=>({find:new RegExp('^'+find+'(?=/|$)'),replacement:root+'node_modules/'+find}))},
      build:{write:false,lib:{entry:dir+'/src/page.js',formats:['iife'],name:'Page'}}});
    await writeFile(dir+'/page.html',html([built].flat()[0].output[0].code,await readFile(root+'src/viewer/viewport-studio.css','utf8')));await writeFile(dir+'/main.cjs',main);
    const env={...process.env};delete env.ELECTRON_RUN_AS_NODE;
    const run=spawnSync(electron,[dir+'/main.cjs',dir+'/page.html'],{env,encoding:'utf8',timeout:60000}),seen=/^SEEN (.*)$/m.exec(run.stdout);
    assert.ok(seen,run.stderr||String(run.error));
    const out=JSON.parse(seen[1]),HELP=measureHelp('T1CE',false);
    for(const [plane,spacing] of [['axial','1.0 × 1.2'],['coronal','1.0 × 0.8'],['sagittal','1.2 × 0.8']]){
      const s=out[plane],mm=text=>{const m=/^([\d.]+) mm in this plane, scan sampled at (.*) mm$/.exec(text);assert.ok(m,`${plane}: ${text}`);assert.equal(m[2],spacing,plane);return +m[1];};
      for(const [name,seen] of Object.entries(s))assert.deepEqual([seen.stops,seen.focus],[0,'pad'],`${plane} ${name}: no hold ended, the pad keeps the keyboard`);
      assert.deepEqual([s.on.text,s.on.on,s.on.line+s.on.marks],[HELP,'true',0]);assert.notDeepEqual(s.on.view[plane],s.before.view[plane]);
      assert.ok(s.on.top>83,`${plane}: the words stay under the crosshair of the smallest pane (80 px), they begin at ${s.on.top}`);
      assert.deepEqual([s.one.text,s.one.marks,s.one.line],['Click the other edge.',1,0]);
      assert.ok(Math.abs(mm(s.two.text)-10)<=.4,`${plane}: 10 mm, clicked to the pixel, reads ${s.two.text}`);assert.deepEqual([s.two.marks,s.two.line],[2,1]);
      assert.deepEqual([s.three.text,s.three.line],['Click the other edge.',0],'a third click starts again');mm(s.again.text);
      for(const name of ['on','one','two','three','again'])assert.deepEqual([s[name].crosshair,s[name].view],[s.before.crosshair,s.on.view],`${plane} ${name}: the crosshair and the picture stay`);
      assert.notDeepEqual(s.step.crosshair,s.before.crosshair);assert.deepEqual([s.step.text,s.step.line+s.step.marks],[HELP,0],'a slice step leaves no line');
      assert.deepEqual(s.previous.crosshair,s.before.crosshair);
      for(const name of ['previous','back','same'])assert.deepEqual([s[name].text,s[name].line+s[name].marks],[HELP,0],plane+' '+name+': neither a line nor a first point may come back');
      assert.equal(s.partial.marks,1);
      assert.equal(s.redrawn.line,1);assert.deepEqual([s.read.text,s.read.line+s.read.marks],[HELP,0],'nor does a pointer reading');
      assert.notDeepEqual(s.read.view[plane].rect,s.redrawn.view[plane].rect,'which takes the magnified pane to the new place');
      assert.deepEqual([s.off.view,s.off.text,s.off.on,s.off.crosshair],[s.before.view,null,'false',s.before.crosshair],`${plane}: the pane comes back exactly`);
    }
    assert.deepEqual(out.other.map(o=>[o.on,o.text,o.layers]),[['false',null,1],['true',HELP,1]],'one pane at a time');
  }finally{await rm(dir,{recursive:true,force:true});}
});
