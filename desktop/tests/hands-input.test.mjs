import test from 'node:test';
import assert from 'node:assert/strict';
import {bindHandsKeys} from '../src/hands-input.ts';
import {bindHandsCamera,orbitMicroscope} from '../src/hands-camera.ts';
import {microscopeCamera,microscopeFov} from '../src/viewer/microscope.ts';
import {validMicroscopeSettings} from '../src/viewer/workspaceSettings.ts';

const microscope={target:[12,45,6],outward:[0,0,1],angleDeg:0,azimuthDeg:0,workingDistanceMm:160,
  fieldMm:40,focusOffsetMm:2,light:3};
const initial={operativeView:'surgeon',microscope,camera:microscopeCamera(microscope)};
const projection=s=>JSON.stringify({...s.camera,verticalFovDeg:microscopeFov(s.microscope)});

function bench(t) {
  const win=new EventTarget(), field={dataset:{steerProjection:projection(initial)}};
  const commands=[], cameras=[], selection={slot:'right',held:false,anchored:true};
  let stops=0, epoch=Date.now();
  win.document=Object.assign(new EventTarget(),{
    documentElement:{dataset:{handsMode:'show'}},hasFocus:()=>true,querySelector:()=>field,
  });
  const unbind=bindHandsKeys(win,cmd=>commands.push(cmd),()=>selection,()=>{stops++;});
  const unbindCamera=bindHandsCamera(win,()=>cameras.at(-1)??initial,s=>cameras.push(s));
  t.after(()=>{unbind();unbindCamera();});
  t.mock.method(Date,'now',()=>epoch);
  function key(code,up=false,{repeat=false,editable=false,trusted=true,plane=false}={}) {
    class Key extends Event {
      get isTrusted(){return trusted;}
      get target(){return {closest:selector=>plane?selector==='.hands-plane':
        editable?selector.includes('textarea'):selector.includes('button,summary')};}
    }
    const e=Object.assign(new Key(up?'keyup':'keydown',{cancelable:true}),{code,repeat});
    win.dispatchEvent(e);
    return e.defaultPrevented;
  }
  function frame(position,{pen='A',dt=20,age=0,replaying=false}={}) {
    epoch+=dt;
    win.dispatchEvent(new CustomEvent('sandbox-hands',{detail:{
      calibration:{step:'check',state:'passed'},epochMs:epoch-age,replaying,
      pens:position?{right:{pen,position}}:{},
    }}));
  }
  function draw(settings){
    field.dataset.steerProjection=projection(settings);
    win.document.dispatchEvent(new Event('anatomy-frame'));
  }
  frame([0,0,0]);
  assert.deepEqual(commands.splice(0),[{kind:'clutch',enabled:false}]);
  return {key,frame,draw,commands,cameras,selection,win,stops:()=>stops,frozen:unbind.frozen};
}

test('plane controls retain keyboard navigation during clutch without applying a tool',t=>{
  const b=bench(t);
  assert.ok(b.key('KeyC'));
  assert.ok(!b.key('ArrowRight',false,{plane:true}));
  assert.ok(!b.key('Enter',false,{plane:true}));
  assert.ok(b.key('ArrowRight'));
  assert.ok(b.key('Space',false,{plane:true}));
  assert.deepEqual(b.commands,[{kind:'clutch',enabled:true}]);
});

test('right, away and lift move the camera rather than shifting its focus, even from a straight view',()=>{
  const horizontal=orbitMicroscope(initial,[40,0,0]);
  assert.ok(horizontal.camera.position[0]>initial.camera.position[0]);
  assert.ok(Math.abs(horizontal.microscope.angleDeg-20)<1e-8);
  assert.equal(horizontal.microscope.azimuthDeg,90);
  const vertical=orbitMicroscope(initial,[0,40,50]);
  assert.ok(vertical.camera.position[1]>initial.camera.position[1]);
  assert.deepEqual(vertical.camera.target,initial.camera.target);
  assert.equal(vertical.microscope.fieldMm,80);
  assert.equal(orbitMicroscope(initial,[0,0,-1000]).microscope.fieldMm,12);
  const extreme=orbitMicroscope(initial,[200,0,1000]).microscope;
  assert.equal(extreme.angleDeg,70);
  assert.equal(extreme.fieldMm,120);
  assert.ok(validMicroscopeSettings(extreme));
  assert.equal(microscope.fieldMm,40);
});

for(const first of ['KeyC','Space'])test('camera clutch holds until both keys and a matching draw, releasing '+first+' first',t=>{
  const b=bench(t);
  assert.ok(b.key('KeyC'));
  b.frame([30,1,1]);
  assert.ok(b.key('Space'));
  b.frame([50,1,1]);
  b.frame([58,5,3]);
  b.frame([64,8,7]);
  assert.equal(b.cameras.length,2);
  assert.deepEqual(b.cameras.at(-1),orbitMicroscope(initial,[14,7,6]));
  for(const code of ['KeyG','KeyX','Enter','ArrowLeft'])assert.ok(b.key(code));
  assert.ok(b.key(first,true));
  b.frame([70,11,9]);
  assert.equal(b.cameras.length,2);
  assert.ok(b.key(first==='Space'?'KeyC':'Space',true));
  assert.ok(b.frozen());
  b.draw(b.cameras[0]);
  assert.ok(b.frozen());
  assert.deepEqual(b.commands,[{kind:'clutch',enabled:true}]);
  b.draw(b.cameras[1]);
  assert.ok(!b.frozen());
  assert.equal(b.stops(),1);
  assert.deepEqual(b.commands.at(-1),{kind:'clutch',enabled:false});
});

test('a powered press ends before clutching and never restarts on a release or repeat',t=>{
  const b=bench(t);
  assert.ok(b.key('Space'));
  b.selection.slot='left';
  b.key('KeyC');
  b.key('KeyC',true);
  b.key('Space',false,{repeat:true});
  assert.ok(b.frozen());
  b.key('Space',true);
  assert.deepEqual(b.commands,[
    {kind:'apply',slot:'right',enabled:true},{kind:'apply',slot:'right',enabled:false},
    {kind:'clutch',enabled:true},{kind:'clutch',enabled:false},
  ]);
  b.key('Space');
  assert.deepEqual(b.commands.at(-1),{kind:'apply',slot:'left',enabled:true});
});

test('tracking loss, stale samples, a pen switch or a replay rebase without a camera jump',t=>{
  const b=bench(t);
  b.key('KeyC'); b.key('Space');
  b.frame([0,0,0]);
  b.frame([30,0,0],{dt:120});
  b.frame([40,0,0],{pen:'B'});
  b.frame();
  b.frame([30,0,0]);
  b.frame([45,0,0],{age:200});
  b.frame([55,0,0]);
  b.frame([70,0,0],{replaying:true});
  b.frame([80,0,0]);
  assert.equal(b.cameras.length,0);
  b.frame([85,0,0]);
  assert.deepEqual(b.cameras,[orbitMicroscope(initial,[5,0,0])]);
  b.win.dispatchEvent(new Event('blur'));
  b.frame([90,0,0]);
  assert.equal(b.cameras.length,1);
  assert.ok(b.frozen());
});

test('trusted controls work after a panel click, preserve editable text and ignore unanchored presses',t=>{
  const b=bench(t);
  assert.ok(!b.key('KeyG',false,{trusted:false}));
  assert.ok(!b.key('Space',false,{editable:true}));
  b.selection.anchored=false;
  b.key('KeyG');
  assert.equal(b.commands.length,0);
  b.selection.anchored=true;
  b.key('KeyG');
  b.key('KeyG',false,{repeat:true});
  b.selection.held=true;
  b.key('KeyG');
  b.key('KeyX');
  assert.deepEqual(b.commands.map(c=>c.action),['take','release','extract']);
  b.key('Escape');
  assert.ok(b.frozen());
  b.win.dispatchEvent(new CustomEvent('sandbox-hands-mode',{detail:{enabled:false}}));
  assert.ok(!b.frozen());
  assert.ok(!b.key('Space'));
});
