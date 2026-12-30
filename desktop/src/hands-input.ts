import type {HandSlot,HandsControl,HandsFrame} from './hands-protocol';

// Only deliberate keyboard/pedal input produces an action or enables power.
// Bind a press to its original hand even if the other card is selected later.
export function bindHandsKeys(win:Window, send:(command:HandsControl)=>void,
  selection:()=>{slot:HandSlot; held:boolean; anchored:boolean}, stop:()=>void) {
  const events = new AbortController();
  const options = {capture:true,signal:events.signal};
  let enabled = !!win.document.documentElement.dataset.handsMode;
  let connected = false, clutch = false, apply:HandSlot|undefined;
  function freeze() {
    if (apply) send({kind:'apply',slot:apply,enabled:false});
    apply=undefined;
    clutch=true;
    if (connected) send({kind:'clutch',enabled:true});
    stop();
  }
  function resume() {
    if (!enabled || !connected || !win.document.hasFocus()) return;
    clutch=false;
    send({kind:'clutch',enabled:false});
  }
  win.addEventListener('sandbox-hands-mode', e=>{
    const active=(e as CustomEvent).detail.enabled;
    if (enabled===active) return;
    enabled=active;
    if(enabled) resume(); else freeze();
  },options);
  win.addEventListener('sandbox-hands', e=>{
    const frame=(e as CustomEvent<HandsFrame|null>).detail;
    if (!!frame===connected) return;
    connected=!!frame;
    if (connected) resume();
    else if(enabled) freeze();
  },options);
  win.addEventListener('blur',()=>{ if(enabled) freeze(); },options);
  win.addEventListener('focus',resume,options);
  win.addEventListener('keydown',e=>{
    if(!enabled || !e.isTrusted || e.metaKey || e.ctrlKey || e.altKey ||
       !['KeyC','KeyG','KeyX','Space','Escape'].includes(e.code)) return;
    if(e.target instanceof Element && e.target.closest('input,select,textarea,[contenteditable=true]'))return;
    if(e.code==='Escape') { freeze(); return; }
    if(e.code==='Space' && e.target instanceof Element && e.target.closest('button,summary'))return;
    e.preventDefault(); e.stopImmediatePropagation();
    if(e.repeat || !connected) return;
    if(e.code==='KeyC') { freeze(); return; }
    if(clutch)return;
    const {slot,held,anchored}=selection();
    if(!anchored)return;
    if(e.code==='Space'){
      if(!apply){ apply=slot; send({kind:'apply',slot,enabled:true}); }
    }else if(!apply) send({kind:'action',slot,action:e.code==='KeyX'?'extract':held?'release':'take'});
  },options);
  win.addEventListener('keyup',e=>{
    if(!enabled || !e.isTrusted) return;
    if(e.code==='KeyC' && clutch) resume();
    else if(e.code==='Space' && apply) {
      send({kind:'apply',slot:apply,enabled:false});
      apply=undefined;
    }else return;
    e.preventDefault(); e.stopImmediatePropagation();
  },options);
  return () => {
    events.abort();
    if(enabled) freeze();
  };
}
