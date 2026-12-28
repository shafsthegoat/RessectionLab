// What the page is told when the engine stops, along the whole way: a real engine process and its Sidecar, the main process's own handler (main.cjs) and
// the page's own branch (App.tsx), both taken from their sources and run.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createRequire,stripTypeScriptTypes} from 'node:module';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
const {Sidecar}=createRequire(import.meta.url)('../electron/sidecar.cjs');
const read=file=>fs.readFileSync(new URL(file,import.meta.url),'utf8');
const between=(text,from,to)=>{const a=text.indexOf(from),b=text.indexOf(to,a);assert.ok(a>=0&&b>a,from);return text.slice(a+from.length,b);};
const mainHandler=between(read('../electron/main.cjs'),"engine.on('event', payload => {","\n  });\n  if (!config.forwardStream)");
const pageBranch=stripTypeScriptTypes('async function page(){'+between(read('../src/App.tsx'),'if (event.event === "engineStopped") {','\n        return;\n      }')+'}');
const RESTARTING='The local computation engine stopped. Restarting it; your visible case is preserved.';
const RESTARTED='The local computation engine stopped and was restarted. Your visible case is preserved; open it again to continue.';

/** An engine that dies in the way it is asked to, joined to the page as the app joins it. */
function join(t){
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'engine-stop-')),script=path.join(root,'engine.js');
  fs.writeFileSync(script,`#!/usr/bin/env node
let buffer='';process.stdin.setEncoding('utf8');
process.stdin.on('data',chunk=>{buffer+=chunk;let i;while((i=buffer.indexOf('\\n'))>=0){const m=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);
  if(m.op==='shutdown')process.exit(0);
  if(m.op==='loadCase'){
    if(m.args.path==='killed')process.kill(process.pid,'SIGKILL');
    if(m.args.path==='exit 3')process.exit(3);
    if(m.args.path==='pipe closed'){process.stdout.write(JSON.stringify({id:m.id,event:'result',result:{}})+'\\n',()=>{require('fs').closeSync(0);});setInterval(()=>{},1000);return;}
  }
  process.stdout.write(JSON.stringify({id:m.id,event:'result',result:{pid:process.pid,operations:['ping']}})+'\\n');}});
`,{mode:0o755});
  const transferDir=path.join(root,'transfers');fs.mkdirSync(transferDir);
  const engine=new Sidecar({executable:script,cwd:root,transferDir}),seen={events:[],errors:[],pings:0,lost:0};
  t.after(async()=>{await engine.stop();fs.rmSync(root,{recursive:true,force:true});});
  const api={ping:()=>{seen.pings++;return engine.request('ping');}},nothing=()=>{};
  const page=new Function('api','setError','clearPrior','clearProposal','stoppedEngine','setEngineStopped','setEngineOperations','setOperation',pageBranch+';return page;')(
    api,text=>seen.errors.push(text),nothing,nothing,{current:false},nothing,nothing,nothing);
  const window={isDestroyed:()=>false,webContents:{send:(_channel,event)=>{if(event.event==='engineStopped'){seen.events.push(event);void page();}}}};
  const handler=new Function('payload','engineLost','episodeIpc','window','nativeResets',mainHandler);
  engine.on('event',payload=>handler(payload,()=>{seen.lost++;},{event:()=>false},window,new Set()));
  return {engine,seen};
}
const until=async done=>{for(let i=0;i<500&&!done();i++)await new Promise(resolve=>setTimeout(resolve,10));assert.ok(done(),'in time');};

for(const way of ['killed','exit 3','pipe closed'])test(`an engine that dies unrequested (${way}) is reported to the page, which restarts it and says so in the same words`,async t=>{
  const {engine,seen}=join(t),first=(await engine.request('ping')).pid;
  await engine.request('loadCase',{path:way}).catch(()=>{});
  if(way==='pipe closed')for(let i=0;i<100&&!seen.events.length;i++){await engine.request('ping').catch(()=>{});await new Promise(resolve=>setTimeout(resolve,10));}
  await until(()=>seen.errors.length>=2);
  assert.deepEqual([seen.events.length,seen.lost,seen.pings,seen.errors],[1,1,1,[RESTARTING,RESTARTED]]);
  assert.equal(seen.events[0].requested,false);
  assert.notEqual((await engine.request('ping')).pid,first,'a new engine answers');
});

test('a stop that was requested is not reported to the page as a crash, and nobody asks for a new engine',async t=>{
  const {engine,seen}=join(t);await engine.request('ping');
  await engine.stop();
  await new Promise(resolve=>setTimeout(resolve,50));
  assert.deepEqual([seen.lost,seen.events,seen.pings,seen.errors],[1,[],0,[]],'the main process knows, the page hears nothing');
});
