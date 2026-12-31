import type {HandSlot,HandsControl,HandsFrame} from './hands-protocol';
import {HandsCamera} from './hands-camera.ts';

const controls=new Set(['KeyC','KeyG','KeyX','Space','Escape']);
const manual=new Set(['Enter','ArrowRight','ArrowLeft','ArrowUp','ArrowDown','KeyW','KeyS','KeyE','KeyQ','KeyP','KeyL']);

// Only deliberate keyboard/pedal input produces an action or enables power.
// Bind a press to its original hand even if the other card is selected later.
export function bindHandsKeys(win:Window, send:(command:HandsControl)=>void,
  selection:()=>{slot:HandSlot; held:boolean; anchored:boolean}, stop:()=>void) {
  const events = new AbortController();
  const options = {capture:true,signal:events.signal};
  let enabled = !!win.document.documentElement.dataset.handsMode;
  let connected = false, clutch = false, apply:HandSlot|undefined;
  let heldC=false, heldSpace=false, releasing=false;
  let camera=new HandsCamera();
  const frozen=()=>enabled && clutch;
  function releaseApply() {
    if (apply) send({kind:'apply',slot:apply,enabled:false});
    apply=undefined;
  }
  function freeze() {
    clutch=true;
    win.dispatchEvent(new CustomEvent('hands-frozen',{detail:true}));
    releasing=false;
    camera=new HandsCamera();
    releaseApply();
    if (connected) send({kind:'clutch',enabled:true});
    stop();
  }
  function cancel() {
    heldC=heldSpace=false;
    freeze();
  }
  function resume() {
    if (!enabled || !connected || !win.document.hasFocus() || heldC || heldSpace || !camera.drawn(win.document))return;
    releasing=clutch=false;
    win.dispatchEvent(new CustomEvent('hands-frozen',{detail:false}));
    send({kind:'clutch',enabled:false});
  }
  win.document.addEventListener('anatomy-frame',()=>{ if(releasing)resume(); },options);
  win.addEventListener('sandbox-hands-mode', e=>{
    const active=(e as CustomEvent).detail.enabled;
    if (enabled===active) return;
    enabled=active;
    if(enabled) resume(); else cancel();
  },options);
  win.addEventListener('sandbox-hands', e=>{
    const frame=(e as CustomEvent<HandsFrame|null>).detail;
    if (!!frame!==connected) {
      connected=!!frame;
      if (connected) resume();
      else if(enabled) cancel();
    }
    if(frame && enabled && heldC && heldSpace)camera.track(win,frame,Date.now());
  },options);
  // Capture also sees focus changes between controls inside the same window.
  win.addEventListener('blur',e=>{ if(e.target===win && enabled)cancel(); },options);
  win.addEventListener('focus',e=>{ if(e.target===win)resume(); },options);
  win.addEventListener('keydown',e=>{
    if(!enabled || !e.isTrusted || (!controls.has(e.code) && !(clutch && manual.has(e.code))))return;
    const target=e.target as Element|null;
    if(manual.has(e.code) && target?.closest?.('.hands-plane'))return;
    if (!clutch && (e.metaKey || e.ctrlKey || e.altKey ||
        target?.closest?.('textarea,[contenteditable=true],input:not([type=checkbox]):not([type=range]):not([type=button])')))return;
    // The last mouse click can leave a button, select or checkbox focused.
    // Consume both pedal edges so Space never also clicks that control.
    e.preventDefault(); e.stopImmediatePropagation();
    if(e.repeat)return;
    if(e.code==='Escape') { cancel(); return; }
    if(e.code==='KeyC') {
      heldC=true;
      freeze();
      return;
    }
    if(e.code==='Space' && (connected || clutch))heldSpace=true;
    if(!connected || clutch || !controls.has(e.code))return;
    const {slot,held,anchored}=selection();
    if(!anchored)return;
    if(e.code==='Space'){
      if(!apply){ apply=slot; send({kind:'apply',slot,enabled:true}); }
    }else if(!apply) send({kind:'action',slot,action:e.code==='KeyX'?'extract':held?'release':'take'});
  },options);
  win.addEventListener('keyup',e=>{
    if(!enabled || !e.isTrusted)return;
    if(e.code==='KeyC' && heldC) {
      heldC=false;
      releasing=true;
    }else if(e.code==='Space' && heldSpace){
      heldSpace=false;
      releaseApply();
    }else return;
    e.preventDefault(); e.stopImmediatePropagation();
    camera.rebase();
    if(releasing)resume();
  },options);
  return Object.assign(()=>{
    events.abort();
    if(enabled) cancel();
  },{frozen});
}
