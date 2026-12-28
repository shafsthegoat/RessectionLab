'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {PassThrough}=require('node:stream');
const {finished}=require('node:stream/promises');
const {Sidecar,MAX_RESPONSE_LINE_BYTES}=require('./sidecar.cjs');
function fixture(){
  const engine=Object.create(Sidecar.prototype),received=[],failures=[],kills=[];
  Object.assign(engine,{closed:false,buffer:'',bufferBytes:0,processing:Promise.resolve(),pending:new Map(),child:{kill:signal=>kills.push(signal)}});
  engine.handle=async message=>received.push({id:message.id,length:message.result.payload.length});
  engine.emit=(_event,value)=>failures.push(value);
  return {engine,received,failures,kills};
}
const line=(id,size)=>JSON.stringify({id,event:'result',result:{payload:'x'.repeat(size)}})+'\n';
test('actual consume admits a split long surgical response larger than the former 8 MiB buffer',async()=>{
  const f=fixture(),message=line('long-surgical',9*1024*1024);
  for(let i=0;i<message.length;i+=64*1024)f.engine.consume(message.slice(i,i+64*1024));
  await f.engine.processing;
  assert.deepEqual(f.received,[{id:'long-surgical',length:9*1024*1024}]);
  assert.equal(f.engine.buffer,'');assert.equal(f.engine.bufferBytes,0);assert.equal(f.engine.closed,false);assert.deepEqual(f.failures,[]);assert.deepEqual(f.kills,[]);
});
test('the 32 MiB limit applies per response line rather than to a batch of valid stdout messages',async()=>{
  const f=fixture();f.engine.consume(line('first',17*1024*1024)+line('second',17*1024*1024));await f.engine.processing;
  assert.deepEqual(f.received,[{id:'first',length:17*1024*1024},{id:'second',length:17*1024*1024}]);assert.equal(f.engine.closed,false);
});
test('over-limit complete, partial and UTF-8 responses fail before JSON parsing and clear retained buffers',async()=>{
  for(const message of ['x'.repeat(MAX_RESPONSE_LINE_BYTES+1),'x'.repeat(MAX_RESPONSE_LINE_BYTES+1)+'\n','é'.repeat(MAX_RESPONSE_LINE_BYTES/2+1)]){
    const f=fixture();f.engine.consume(message);await f.engine.processing;
    assert.equal(f.engine.closed,true);assert.equal(f.engine.buffer,'');assert.equal(f.engine.bufferBytes,0);assert.deepEqual(f.received,[]);assert.deepEqual(f.kills,['SIGTERM']);
    assert.match(f.failures[0].error.message,/32 MiB protocol limit/);
    f.engine.consume(line('ignored after failure',1));await f.engine.processing;assert.deepEqual(f.received,[]);
  }
});


// Use the same Node UTF-8 stream decoder as the child process. Supply arbitrary byte splits to it.
async function decodedBytes(consume, bytes, stride) {
  const stream = new PassThrough().setEncoding('utf8');
  stream.on('data', consume);
  const drained = finished(stream);
  for (let i = 0; i < bytes.length; i += stride) stream.write(bytes.subarray(i, i + stride));
  stream.end();
  await drained;
}

test('a decoded stream preserves split UTF-8, batched lines, ordering and timing wire bytes', async () => {
  const {engine} = fixture(), handled = [];
  engine.rehearsalTiming = true;
  engine.handle = async (message, transport) => handled.push({message, transport});
  const messages = [{id:'first', text:'café 静 𓀀'}, {id:'second', text:'µ'}, {id:'last', text:'🤍'}];
  const lines = messages.map((message, i) => JSON.stringify(message) + (i === 0 ? '\r\n' : '\n'));
  await decodedBytes(chunk => engine.consume(chunk), Buffer.from(' \n' + lines[0]), 1);
  engine.consume(lines[1] + lines[2].slice(0, -1));
  await engine.processing;
  assert.deepEqual(handled.map(x => x.message), messages.slice(0, 2));
  assert.equal(engine.bufferBytes, Buffer.byteLength(lines[2]) - 1);
  engine.consume('\n');
  await engine.processing;
  assert.deepEqual(handled.map(x => x.message), messages);
  assert.deepEqual(handled.map(x => x.transport.responseBytes), lines.map(line => Buffer.byteLength(line)));
  for (const {transport} of handled) {
    assert.ok(transport.lineReadyNs <= transport.parseStartedNs && transport.parseStartedNs <= transport.parsedNs);
  }
});

test('the exact byte limit excludes the newline, and a split multibyte character counts all of its bytes', async () => {
  const empty = line('limit', 0);
  const extra = MAX_RESPONSE_LINE_BYTES - Buffer.byteLength(empty) + 1;
  const exact = fixture();
  exact.engine.consume(empty.slice(0, -4) + 'x'.repeat(extra) + empty.slice(-4));
  await exact.engine.processing;
  assert.equal(exact.engine.closed, false);
  assert.deepEqual(exact.received, [{id:'limit', length:extra}]);

  const over = fixture();
  over.engine.consume('x'.repeat(MAX_RESPONSE_LINE_BYTES - 1));
  await decodedBytes(chunk => over.engine.consume(chunk), Buffer.from('é'), 1);
  await over.engine.processing;
  assert.equal(over.engine.closed, true);
  assert.deepEqual(over.kills, ['SIGTERM']);
  assert.equal(over.engine.bufferBytes, 0);
  assert.match(over.failures[0].error.message, /32 MiB protocol limit/);
});

test('malformed standard output retains the existing error and close behavior', async () => {
  const f = fixture();
  f.engine.consume('{bad json}\n');
  await f.engine.processing;
  assert.equal(f.engine.closed, true);
  assert.deepEqual(f.kills, ['SIGTERM']);
  assert.equal(f.failures[0].event, 'engineStopped');
  assert.deepEqual(f.received, []);
});

test('stderr diagnostics and Python timing stay separate from framed stdout', async () => {
  const {engine} = fixture(), events = [];
  engine.diagnosticBuffer = '';
  engine.diagnosticOverflow = false;
  engine.emit = (name, value) => events.push([name, value]);
  const timing = {schema:'resectionlab.rehearsal-timing.v1', process:'python', note:'café 静'};
  const text = `diagnostic µ\nRESSECTIONLAB_REHEARSAL_TIMING ${JSON.stringify(timing)}\n`;
  engine.consume(line('stdout', 1).slice(0,-1));
  const before = engine.bufferBytes;
  await decodedBytes(chunk => engine.consumeDiagnostics(chunk), Buffer.from(text), 1);
  assert.deepEqual(events, [['diagnostic', 'diagnostic µ'], ['rehearsalTiming', timing]]);
  assert.equal(engine.bufferBytes, before);
  engine.consume('\n');
  await engine.processing;
  assert.equal(engine.bufferBytes, 0);
});
