'use strict';
const {surgicalTransportLimitMs}=require('./surgical-timeout.cjs');

const NO_PAYLOAD=new Set(['pauseEpisode','resumeEpisode']);

// The owner of the numerical request is the document that started it. FIELD delivery is acknowledged
// independently of the engine's reconstruction base, so a slow renderer cannot queue copies over IPC.
class SurgicalEpisodeIpc {
  constructor({request, changed, report, deliveryMs=5000, drainMs=20000}) {
    this.request=request;
    this.changed=changed;
    this.report=report;
    this.deliveryMs=deliveryMs;
    this.drainMs=drainMs;
    this.current=null;
    this.blocked=0;
  }

  get running(){return this.current!==null;}

  async run(owner,args){
    if(this.current||this.blocked)throw Error('An episode is already running or the workspace is changing.');
    const run={id:args.requestId,owner,attached:true,dirty:false,stopping:false,waiting:null,outstanding:null,end:null,timer:null};
    run.tail=new Promise(resolve=>{run.flushed=resolve;});
    this.current=run;
    run.done=(async()=>{
      try{
        const result=await this.request('surgicalEpisode',args,surgicalTransportLimitMs('surgicalEpisode',args));
        if(result?.commits?.length&&!run.dirty)this.markDirty(run);
        if(run.end)await run.tail;
        if(run.deliveryError)throw run.deliveryError;
        if(run.started&&run.attached&&!run.end&&result?.status==='stopped')throw Error('The episode did not deliver its terminal stream frame.');
        return result;
      }finally{
        this.clearDelivery(run);
        if(this.current===run)this.current=null;
      }
    })();
    return run.done;
  }

  markDirty(run){
    run.dirty=true;
    this.changed();
  }

  event(payload){
    if(payload.op!=='surgicalEpisode')return false;
    const run=this.current;
    if(!run||payload.id!==run.id)return true;
    if(payload.event==='live'&&payload.live?.kind==='started'){
      run.started=true;
      run.native=payload.live.engine==='native';
    }
    if(payload.event==='live'&&payload.live?.kind==='commit')this.markDirty(run);
    this.deliver(run,'research:event',payload);
    return true;
  }

  frame(frame,onUnitCopied){
    const run=this.current;
    if(!run||frame.loopId!==run.id)return false;
    if(!this.canSend(run))return true;
    if(run.discardDisplay&&frame.kind!=='end')return true;
    // Native UNITs form a reliable delta chain bounded by install credits at the publisher.
    // Neither the one-waiter FIELD lane nor a decode acknowledgement may retire one.
    if(frame.kind==='pose'||frame.kind==='unit'){
      const sent=this.deliver(run,'research:stream',frame);
      // The owned UNIT lane queues no bytes. A successful Electron send
      // has copied the frame synchronously before returning.
      if(sent&&frame.kind==='unit')onUnitCopied?.();
    }
    else if(frame.kind==='end'){
      run.end=frame;
      this.pump(run);
    }else if(frame.kind==='field'&&!run.end&&frame.seq>(run.waiting?.seq??run.outstanding??-1)){
      run.waiting=frame;
      this.pump(run);
    }
    return true;
  }

  input(owner,args){
    const run=this.current;
    if(run?.owner!==owner||run.id!==args.episodeId||!this.canSend(run)||
      run.stopping&&!['episodeAck','stopEpisode'].includes(args.command))
      return Promise.resolve({episodeId:args.episodeId,accepted:false,inputSeq:null});
    if(args.command==='stopEpisode'){
      // A discarded native Sandbox will never install another FIELD. Retire even a delivery in transit.
      // The sidecar still flushes END and returns the recorded summary before run.done resolves.
      if(run.native&&args.discardDisplay===true){
        run.discardDisplay=true;
        this.releaseFields(run);
        this.pump(run);
      }
      return this.requestStop(run,args.reason);
    }
    if('discardDisplay' in args)throw Error('Only a stop can discard episode display work.');
    // pauseEpisode and resumeEpisode take no payload: only the episode and the command reach the engine's mailbox.
    if(NO_PAYLOAD.has(args.command))args={episodeId:args.episodeId,command:args.command};
    return this.request('episodeInput',args,10000);
  }

  consumed(owner,id,seq){
    const run=this.current;
    if(run?.owner!==owner||run.id!==id||!this.canSend(run)||run.outstanding!==seq||!Number.isSafeInteger(seq))return false;
    clearTimeout(run.timer);
    run.timer=null;
    run.outstanding=null;
    this.pump(run);
    return true;
  }

  canSend(run){return run.attached&&!run.owner.isDestroyed();}

  deliver(run,channel,payload){
    if(!this.canSend(run))return false;
    try{run.owner.send(channel,payload);return true;}
    catch{
      void this.disconnect(run.owner,'The rehearsal renderer stopped receiving frames.').catch(this.report);
      return false;
    }
  }

  pump(run){
    if(run.outstanding!==null||!this.canSend(run))return;
    if(run.waiting){
      const frame=run.waiting;
      run.waiting=null;
      run.outstanding=frame.seq;
      if(!this.deliver(run,'research:stream',frame))return;
      run.timer=setTimeout(()=>{
        run.deliveryError=Error('The renderer did not consume an episode FIELD. The episode was stopped.');
        this.clearDelivery(run);
        void this.drain('The renderer did not consume an episode FIELD.').catch(this.report);
      },this.deliveryMs);
      run.timer.unref();
    }else if(run.end){
      this.deliver(run,'research:stream',run.end);
      run.flushed();
    }
  }

  releaseFields(run){
    clearTimeout(run.timer);
    run.timer=null;
    run.outstanding=null;
    run.waiting=null;
  }

  clearDelivery(run){
    run.attached=false;
    this.releaseFields(run);
    run.flushed();
  }

  requestStop(run,reason){
    if(run.stop)return run.stop;
    run.stopping=true;
    run.stop=this.request('episodeInput',{episodeId:run.id,command:'stopEpisode',reason},10000);
    return run.stop;
  }

  async drain(reason){
    const run=this.current;
    if(!run)return;
    const done=run.done.then(()=>{},error=>this.report(error));
    const stop=this.requestStop(run,reason).then(receipt=>{
      if(receipt?.accepted===false&&this.current===run)
        return this.request('cancel',{requestId:run.id},10000).catch(this.report);
    }).catch(this.report);
    let timer;
    try{
      await Promise.race([Promise.all([done,stop]),new Promise((_,reject)=>{
        timer=setTimeout(()=>reject(Error('The episode has not stopped. The workspace is still open.')),this.drainMs);
        timer.unref();
      })]);
    }finally{clearTimeout(timer);}
  }

  disconnect(owner,reason){
    if(this.current?.owner!==owner)return Promise.resolve();
    this.clearDelivery(this.current);
    return this.drain(reason);
  }

  async withStopped(reason,operation){
    this.blocked++;
    try{await this.drain(reason);return await operation();}
    finally{this.blocked--;}
  }
}

module.exports={SurgicalEpisodeIpc};
