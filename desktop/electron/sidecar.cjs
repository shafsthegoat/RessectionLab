'use strict';
const {familyAvailabilityRequest,familyRequest,checkedFamilyAvailability,validateFamilyResult}=require('./contact-family.cjs');
const {contactRequest,validateContactResult}=require('./public-contact.cjs');
const {comparisonRequest,validateComparisonResult}=require('./episode-comparison.cjs');
const {vascularRequest,validateVascularResult}=require('./episode-vascular.cjs');

const { spawn } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const { EventEmitter } = require('node:events');
const path = require('node:path');
const fs = require('node:fs/promises');
const { episodeRequest, validateEpisodeResult } = require('./development-episode.cjs');
const { persistentPassiveRequest, validatePersistentPassiveV1Result } = require('./persistent-passive.cjs');
const { validateWorkspaceResult } = require('./workspace-session.cjs');
const { AssetRegistry } = require('./assets.cjs');
const { observedRequest, validateObservedEvent } = require('./observed-landmark-contract.cjs');
const {surgicalTransportLimitMs,progressRenewalCeilingMs}=require('./surgical-timeout.cjs');

const {validateDiagnosticResult,diagnosticRequest}=require('./diagnostic-contract.cjs');
const MAX_RESPONSE_LINE_BYTES=32*1024*1024;
// Binary live state stream (resectionlab.state-stream.v1; src/resectionlab/surgical_state_stream.py): frames on the
// child's fd 3, never on the JSON stdout protocol. Header: 'RLS1', u16 kind, u16 header bytes, u32 payload bytes,
// u32 seq, u32 quantum, u16 loop id bytes, u16 pose generation (zero on legacy frames), u64 input seq, loop id (UTF-8, padded to 8).
const STREAM_MAGIC=Buffer.from('RLS1');
const STREAM_HEADER_BYTES=32;
const MAX_STREAM_PAYLOAD_BYTES=64*1024*1024;
const STREAM_KINDS=new Map([[1,'pose'],[2,'field'],[3,'end'],[4,'unit']]);
const MAX_REUSABLE_UNIT_BYTES=1024*1024;
// A live loop's terminal result waits this long for the END frame of its stream (the two pipes are independent).
const STREAM_END_WAIT_MS=2000;

/** Cuts length-prefixed frames out of arbitrary chunks. With reuseUnits,
 * onFrame may return true only after a synchronous copy that leaves no reader
 * of the UNIT's bytes. All other deliveries own their backing store. */
class StreamFrameReader {
  constructor(onFrame, reuseUnits = false) {
    this.onFrame = onFrame;
    this.reuseUnits = reuseUnits;
    this.unitBuffer = null;
    this.header = Buffer.alloc(STREAM_HEADER_BYTES);
    this.frame = null;
    this.bytes = 0;
    this.failed = null;
  }

  push(chunk) {
    if (this.failed) return;
    let offset = 0;
    while (offset < chunk.length) {
      if (!this.frame) {
        const head = this.header;
        const count = chunk.copy(head, this.bytes, offset);
        this.bytes += count;
        offset += count;
        if (this.bytes < head.length) return;
        if (!head.subarray(0, 4).equals(STREAM_MAGIC)) return this.fail('bad frame magic');
        const kind = head.readUInt16LE(4), headerBytes = head.readUInt16LE(6);
        const payloadBytes = head.readUInt32LE(8), loopBytes = head.readUInt16LE(20);
        if (!STREAM_KINDS.has(kind) || loopBytes > 128 || headerBytes < STREAM_HEADER_BYTES + loopBytes ||
            headerBytes % 8 || payloadBytes > MAX_STREAM_PAYLOAD_BYTES) return this.fail('bad frame header');
        const length = headerBytes + payloadBytes;
        const spare = kind === 4 ? this.unitBuffer : null;
        if (kind === 4 || kind === 3) this.clearUnitBuffer();
        // Keep the exact backing length to avoid serializing unused bytes.
        this.frame = spare?.length === length ? spare : Buffer.allocUnsafeSlow(length);
        head.copy(this.frame);
      }
      const frame = this.frame;
      const count = chunk.copy(frame, this.bytes, offset);
      this.bytes += count;
      offset += count;
      if (this.bytes < frame.length) return;
      this.frame = null;
      this.bytes = 0;
      const baseHeader = (STREAM_HEADER_BYTES + frame.readUInt16LE(20) + 7) & ~7;
      const publishedEpochMs = frame.readUInt16LE(6) === baseHeader + 8 ? frame.readDoubleLE(baseHeader) : undefined;
      const kind = STREAM_KINDS.get(frame.readUInt16LE(4));
      const copied = this.onFrame({
        kind, seq: frame.readUInt32LE(12), quantum: frame.readUInt32LE(16),
        inputSeq: Number(frame.readBigUInt64LE(24)), loopId: frame.toString('utf8', STREAM_HEADER_BYTES, STREAM_HEADER_BYTES + frame.readUInt16LE(20)),
        bytes: new Uint8Array(frame.buffer, frame.byteOffset, frame.length), publishedEpochMs,
      });
      if (this.reuseUnits && kind === 'unit' && frame.length <= MAX_REUSABLE_UNIT_BYTES && copied === true)
        this.unitBuffer = frame;
    }
  }
  clearUnitBuffer() {
    this.unitBuffer = null;
  }
  fail(why) {
    this.failed = why;
    this.frame = null;
    this.bytes = 0;
    this.clearUnitBuffer();
    throw new Error('STATE_STREAM_INVALID: ' + why);
  }
}
const REHEARSAL_TIMING_PREFIX = 'RESSECTIONLAB_REHEARSAL_TIMING ';
const REHEARSAL_TIMING_SCHEMA = 'resectionlab.rehearsal-timing.v1';
const TIMED_SIDE_OPERATIONS = new Set(['saveCase', 'loadCase', 'anatomySavePackage', 'anatomyOpen']);
const OPERATIONS = new Set(['compareSurgicalAnatomy','prepareSurgicalEnvironment','openBoundSurgicalReplay','compareBoundSurgicalReplays','inspectNativeWallSource','closeNativeWallSource','importSurgicalScene','surgicalRehearsal','surgicalLiveLoop','liveInput','sandboxWorkingSite','surgicalEpisode','episodeInput','inspectMaterialSection','createSurgicalFixture','createRehearsal','inspectRehearsal','stepRehearsal','compareRehearsal','anatomySavePackage','anatomySaveView','anatomyComponents','anatomyAttachedVesselReview','anatomyVesselGapReview','anatomyGraph','anatomyCreate','anatomyReconstruct','anatomyPlan','anatomyRemoval','anatomySection','anatomyLocalAlignment','anatomyCtaArterialCoverage','anatomyOpen','anatomyView','anatomyEdit','anatomySample','anatomyRegister','anatomyImport','anatomyInspectIntake','anatomyImportBatch','anatomyPrepare','anatomyExport','ping', 'publicContactFamilyAvailability', 'executePublicContactFamilyEpisode', 'executePublicSurfaceContactEpisode', 'inspectDevelopmentEpisodeComparison', 'executeDevelopmentEpisode', 'executePersistentPassiveEpisode', 'evaluateDevelopmentEpisodeVascular', 'createSyntheticCase', 'loadCase', 'importNifti', 'importDisplaySeries', 'importDiagnosticLayer', 'importStructuralEvidence', 'saveCase', 'generateRoutes', 'generateNativeRoutes', 'inspectRefinement', 'inspectAxisPlanning', 'inspectObservedLandmarkUpdate', 'cancel', 'inspectEvidence', 'operativeSourceSurfaces', 'trainPatient', 'nativeTraining', 'listRuns', 'replayTraining', 'exportCandidate', 'shutdown']);

function timingText(value) {
  return typeof value === 'string' && value.length <= 128 ? value : undefined;
}

class Sidecar extends EventEmitter {
  constructor({ python, cwd, sourcePath, transferDir, executable, runDir, observedSourceRoot, prefixWorker,
    preparedPrefixCacheDirectory, forwardStream, restartLimit = 3, restartWindowMs = 60000 }) {
    super();
    this.assets = new AssetRegistry(transferDir);
    this.pending = new Map();
    this.buffer = '';
    this.bufferBytes = 0;
    this.processing = Promise.resolve();
    this.transferDir = transferDir;
    this.closed = false;
    this.stopping = false;
    this.rehearsalTiming = process.argv.includes('--automation-hidden') && process.env.RESSECTIONLAB_REHEARSAL_TIMING === '1';
    // The binary state stream is offered to live loops unless disabled (RESSECTIONLAB_STATE_STREAM=0). An existing
    // bundled engine takes no new arguments, so it keeps the JSON live events.
    this.streamAvailable = !executable && process.env.RESSECTIONLAB_STATE_STREAM !== '0';
    this.streamEnded = new Set();
    this.streamDeferred = new Map();
    this.forwardStream = forwardStream;
    const env = { ...process.env, PYTHONUNBUFFERED: '1', PYTHONUTF8: '1' };
    delete env.PYTHONHOME;
    delete env.QT_PLUGIN_PATH;
    if (sourcePath) env.PYTHONPATH = sourcePath; else delete env.PYTHONPATH;
    if (preparedPrefixCacheDirectory !== undefined) {
      if (typeof preparedPrefixCacheDirectory !== 'string' || !path.isAbsolute(preparedPrefixCacheDirectory)) throw new Error('Prepared prefix directory must be absolute');
      env.RESSECTIONLAB_PREPARED_PREFIX_CACHE_DIRECTORY = preparedPrefixCacheDirectory;
    }
    const command = executable || python;
    const args = executable ? ['--transfer-dir', transferDir] : ['-u', '-m', 'resectionlab.desktop_bridge', '--transfer-dir', transferDir];
    // A tracked blade can leave a sustained load even after a dropout.
    // Use the recorded unloading policy so a lift or withdrawal can relieve
    // it while admission still blocks new work. Respect explicit overrides.
    if (process.argv.includes('--hands') && process.argv.includes('--hand-sources'))
      env.RESECTIONLAB_NATIVE_INPUT_ADMISSION ??= '5';
    // A loaded blade can spend most of a tick iterating the original
    // balance. Opt new Hands scenes into the direct solve independently
    // of the pen speed. The instrument declaration travels with the scene.
    if (process.argv.includes('--hands') && process.argv.includes('--edge-balance-2'))
      env.RESECTIONLAB_NATIVE_EDGE_BALANCE ??= '2';
    if (this.rehearsalTiming) args.push('--rehearsal-timing');
    if (this.streamAvailable) args.push('--stream-fd', '3');
    if (runDir) args.push('--run-dir', runDir);
    if (observedSourceRoot && !executable) args.push('--observed-source-root', observedSourceRoot);
    if (prefixWorker !== undefined) {
      if (executable || !prefixWorker || !['producer','consumer'].includes(prefixWorker.role)
        || typeof prefixWorker.sourcePath !== 'string' || !path.isAbsolute(prefixWorker.sourcePath)
        || !/^[a-f0-9]{64}$/.test(prefixWorker.sourceSha256)
        || typeof prefixWorker.branchId !== 'string' || !prefixWorker.branchId.trim() || prefixWorker.branchId.includes('\0') || prefixWorker.branchId.length > 128) throw new Error('Invalid trusted prefix worker configuration');
      args.push('--prefix-worker-role',prefixWorker.role,'--prefix-worker-source',prefixWorker.sourcePath,
        '--prefix-worker-sha256',prefixWorker.sourceSha256,'--prefix-worker-branch',prefixWorker.branchId);
    }
    this.launch = { command, args, cwd, env };
    // A stopped engine is started again by the next request: at most `restartLimit` times within `restartWindowMs`.
    this.restartLimit = restartLimit; this.restartWindowMs = restartWindowMs; this.restarts = [];
    this.start();
  }

  /** Spawns the engine process with this sidecar's configuration. Handlers of an earlier child are ignored once a newer one exists. */
  start() {
    const { command, args, cwd, env } = this.launch;
    const child = this.child = spawn(command, args, { cwd, env, stdio: this.streamAvailable ? ['pipe', 'pipe', 'pipe', 'pipe'] : ['pipe', 'pipe', 'pipe'], shell: false });
    const live = () => child === this.child;
    this.closed = false;
    if (this.streamAvailable) {
      this.streamReader = new StreamFrameReader(frame => this.receiveFrame(frame), !!this.forwardStream);
      child.stdio[3].on('data', chunk => {
        if (!live()) return;
        try { this.streamReader.push(chunk); } catch (error) { this.failAll(error); child.kill('SIGTERM'); }
      });
      child.stdio[3].on('error', error => { if (live() && !this.closed) this.failAll(error); });
    }
    child.stdin.on('error', error => { if (live() && !this.closed) this.failAll(error); });
    child.stdout.setEncoding('utf8');
    child.stdout.on('data', chunk => { if (live()) this.consume(chunk); });
    if (this.rehearsalTiming) {
      this.diagnosticBuffer = '';
      this.diagnosticOverflow = false;
      child.stderr.setEncoding('utf8');
      child.stderr.on('data', chunk => { if (live()) this.consumeDiagnostics(chunk); });
    } else {
      child.stderr.on('data', chunk => { if (live()) this.emit('diagnostic', String(chunk).slice(0, 16000)); });
    }
    child.on('error', error => { if (live()) this.failAll(error); });
    child.on('exit', (code, signal) => { if (live() && !this.closed) this.failAll(new Error(`The local research engine stopped (${signal || code}); work in flight was lost. It restarts on the next request.`)); });
  }

  /** Starts a fresh engine process after the last one stopped; refused (with the reason) when it keeps stopping. */
  restart() {
    const now = Date.now();
    this.restarts = this.restarts.filter(at => now - at < this.restartWindowMs);
    if (this.restarts.length >= this.restartLimit)
      throw new Error(`The local research engine keeps stopping (${this.restarts.length} restarts within ${Math.round(this.restartWindowMs / 1000)} seconds); restart RessectionLab to retry.`);
    this.restarts.push(now);
    const old = this.child;
    if (old && old.exitCode === null && old.signalCode === null) { try { old.kill('SIGKILL'); } catch { /* already gone */ } }
    // Nothing of the earlier process is addressed again: its exposed assets, stream bookkeeping and the family catalogue it announced.
    this.assets.clear();
    for (const deferred of this.streamDeferred.values()) clearTimeout(deferred.timer);
    this.streamDeferred.clear(); this.streamEnded.clear();
    this.buffer = ''; this.bufferBytes = 0;
    this.contactFamilyAvailability = undefined;
    this.start();
  }

  request(op, args = {}, timeoutMs = 120000, lease = null) {
    const requestStartedNs = this.rehearsalTiming ? process.hrtime.bigint() : null;
    if (!Number.isSafeInteger(timeoutMs) || timeoutMs < 100 || timeoutMs > surgicalTransportLimitMs(op,args)) return Promise.reject(new Error('Invalid operation time budget'));
    if (!OPERATIONS.has(op)) return Promise.reject(new Error('Unsupported research operation'));
    if (this.stopping || this.closed && (op === 'cancel' || op === 'shutdown')) return Promise.reject(new Error('Local research engine is not running'));
    if (!args || typeof args !== 'object' || Array.isArray(args)) return Promise.reject(new Error('Operation arguments must be an object'));
    if (op === 'importDiagnosticLayer') {
      try { const {descriptorPath,...identity}=args; const checked=diagnosticRequest(identity);
        if(typeof descriptorPath!=='string'||!descriptorPath||descriptorPath.length>4096)throw Error('Choose a local diagnostic descriptor');
        args={...checked,descriptorPath};
      } catch(error) { return Promise.reject(error); }
    }
    if (op === 'inspectObservedLandmarkUpdate') {
      try { args = observedRequest(args); } catch (error) { return Promise.reject(error); }
    }
    if (op === 'publicContactFamilyAvailability' || op === 'executePublicContactFamilyEpisode') {
      try {args=op==='publicContactFamilyAvailability'?familyAvailabilityRequest(args):familyRequest(args,this.contactFamilyAvailability);}catch(error){return Promise.reject(error);}
    }
    if (op === 'executePublicSurfaceContactEpisode') {
      try { args=contactRequest(args); } catch(error) { return Promise.reject(error); }
    }
    if (op === 'inspectDevelopmentEpisodeComparison') {
      try { args=comparisonRequest(args); } catch(error) { return Promise.reject(error); }
    }
    if (op === 'executeDevelopmentEpisode') {
      try { args = episodeRequest(args); } catch (error) { return Promise.reject(error); }
    }
    if (op === 'executePersistentPassiveEpisode') {
      try { args = persistentPassiveRequest(args); } catch (error) { return Promise.reject(error); }
    }
    if (op === 'evaluateDevelopmentEpisodeVascular') {
      try { args=vascularRequest(args); } catch(error) { return Promise.reject(error); }
    }
    if(op==='surgicalEpisode'&&(!this.streamAvailable||args.stateStream!==true)){
      return Promise.reject(new Error('EPISODE_STREAM_UNAVAILABLE: a persistent episode requires the binary state stream'));
    }
    if (op === 'surgicalLiveLoop' && Object.hasOwn(args, 'stateStream')) {
      // Offered only when this process opened the stream pipe; otherwise the loop uses JSON live events.
      const {stateStream, ...rest} = args;
      args = stateStream === true && this.streamAvailable ? {...rest, stateStream: true} : rest;
    }
    // Owned identities let the renderer cancel a specific run before its first
    // event. Transport metadata must not enter the Python operation arguments.
    const requestPrefix = op === 'surgicalRehearsal' || op === 'surgicalLiveLoop' || op === 'surgicalEpisode' ? 'surgical' :
      op === 'anatomyPrepare' && ['run','rehearsalRun','rehearsalExplore'].includes(args.action) ? 'prepare' :
      op === 'inspectNativeWallSource' ? 'wall-source' :
      op === 'anatomyView' ? 'wall-source-view' : null;
    let id = randomUUID();
    if (requestPrefix && Object.hasOwn(args, 'requestId')) {
      const {requestId, ...payload} = args;
      const valid = typeof requestId === 'string' && requestId.startsWith(requestPrefix + '-') &&
        /^[a-f0-9-]{36}$/.test(requestId.slice(requestPrefix.length + 1)) && !this.pending.has(requestId);
      if (!valid) return Promise.reject(new Error('Invalid ' + requestPrefix + ' request identifier'));
      id = requestId; args = payload;
    }
    const command = requestStartedNs === null ? undefined : op === 'surgicalRehearsal'
      ? timingText(Object.hasOwn(args, 'command') ? args.command : 'inspect') : TIMED_SIDE_OPERATIONS.has(op) ? op : undefined;
    const encodingStartedNs = command === undefined ? null : process.hrtime.bigint();
    const message = JSON.stringify({ id, op, args, timeoutMs });
    const encodeRequest = encodingStartedNs === null ? undefined : Number(process.hrtime.bigint() - encodingStartedNs);
    if (Buffer.byteLength(message) > 1024 * 1024) return Promise.reject(new Error('Operation request is too large'));
    if (this.closed) { try { this.restart(); } catch (error) { return Promise.reject(error); } }
    if (lease) lease.id = id;
    const ceilingMs = progressRenewalCeilingMs(op, args);
    return new Promise((resolve, reject) => {
      const expire = () => {
        this.pending.delete(id);
        if (op === 'surgicalEpisode') this.streamReader?.clearUnitBuffer();
        this.child.stdin.write(JSON.stringify({ id: randomUUID(), op: 'cancel', args: { requestId: id } }) + '\n');
        reject(new Error(ceilingMs === null ? 'Operation exceeded its local time budget'
          : Date.now() >= renew.ceilingAt ? 'Verification exceeded its absolute local time ceiling'
            : 'Verification stopped reporting progress within its local time budget'));
      };
      const timeout = setTimeout(expire, timeoutMs + 5000);
      // Replay admission renews its stall window on each progress event, up to an absolute ceiling.
      const renew = ceilingMs === null ? null : { windowMs: timeoutMs + 5000, ceilingAt: Date.now() + ceilingMs, expire };
      const timing = command === undefined ? null : { command, requestStartedNs, encodeRequest,
        caseHash: timingText(args.caseHash), expectedStateId: timingText(args.expectedStateId),
        actionOperation: timingText(args.action?.operation), actionSlot: timingText(args.action?.slot) };
      this.pending.set(id, { resolve, reject, timeout, op, timing, ...(renew ? { renew } : {}),
        ...((op === 'surgicalLiveLoop' || op === 'surgicalEpisode') && args.stateStream === true ? { stateStream: true } : {}),
        ...(op === 'importDiagnosticLayer' ? {diagnosticArgs:{caseHash:args.caseHash,seriesId:args.seriesId}} : {}),
        ...(op === 'evaluateDevelopmentEpisodeVascular' ? { vascularArgs: args } : {}),
        ...(op === 'executePublicContactFamilyEpisode' ? {familyArgs:args,familyCatalog:structuredClone(this.contactFamilyAvailability)} : {}),
        ...(op === 'executePublicSurfaceContactEpisode' ? { contactArgs: args } : {}),
        ...(op === 'inspectDevelopmentEpisodeComparison' ? { comparisonArgs: args } : {}),
        ...(op === 'executeDevelopmentEpisode' ? { episodeArgs: args } : {}),
        ...(op === 'inspectObservedLandmarkUpdate' ? { observedArgs: args } : {}) });
      if (timing) timing.sentNs = process.hrtime.bigint();
      this.child.stdin.write(message + '\n', error => { if (error) this.failAll(error); });
    });
  }

  requestLease(op, args = {}, timeoutMs = 120000) {
    const state = {id:null};
    const promise = this.request(op,args,timeoutMs,state);
    return {get id(){return state.id;},promise,
      cancel:()=>state.id && !this.closed && !this.stopping
        ? this.request('cancel',{requestId:state.id},30000) : Promise.resolve({cancelled:false})};
  }

  consumeDiagnostics(chunk) {
    this.diagnosticBuffer += chunk;
    let newline;
    while ((newline = this.diagnosticBuffer.indexOf('\n')) >= 0) {
      const line = this.diagnosticBuffer.slice(0, newline);
      this.diagnosticBuffer = this.diagnosticBuffer.slice(newline + 1);
      if (!this.diagnosticOverflow && line) {
        let row;
        if (line.length <= REHEARSAL_TIMING_PREFIX.length + 4096 && line.startsWith(REHEARSAL_TIMING_PREFIX)) {
          try { row = JSON.parse(line.slice(REHEARSAL_TIMING_PREFIX.length)); } catch { /* ordinary diagnostic */ }
        }
        if (row?.schema === REHEARSAL_TIMING_SCHEMA && row.process === 'python') this.emit('rehearsalTiming', row);
        else this.emit('diagnostic', line.slice(0, 16000));
      }
      this.diagnosticOverflow = false;
    }
    if (this.diagnosticBuffer.length > 16000) {
      if (!this.diagnosticOverflow) this.emit('diagnostic', this.diagnosticBuffer.slice(0, 16000));
      this.diagnosticBuffer = '';
      this.diagnosticOverflow = true;
    }
  }

  consume(chunk) {
    if (this.closed) return;
    // stdout's UTF-8 decoder keeps each scalar in one chunk. Only inspect the new text;
    // rescanning a growing partial line repeatedly flattens large live-rehearsal replies.
    let offset = 0;
    while (offset < chunk.length) {
      const newline = chunk.indexOf('\n', offset);
      const segment = newline < 0 ? chunk.slice(offset) : chunk.slice(offset, newline);
      const byteCount = this.bufferBytes + Buffer.byteLength(segment, 'utf8');
      if (byteCount > MAX_RESPONSE_LINE_BYTES) {
        this.buffer = '';
        this.bufferBytes = 0;
        this.child.kill('SIGTERM');
        this.failAll(new Error('Local engine response exceeded its 32 MiB protocol limit'));
        return;
      }
      if (newline < 0) {
        this.buffer += segment;
        this.bufferBytes = byteCount;
        return;
      }
      const line = this.buffer + segment;
      this.buffer = '';
      this.bufferBytes = 0;
      offset = newline + 1;
      if (!line.trim()) continue;
      const lineReadyNs = this.rehearsalTiming ? process.hrtime.bigint() : null;
      this.processing = this.processing.then(() => {
        if (lineReadyNs === null) return this.handle(JSON.parse(line));
        const parseStartedNs = process.hrtime.bigint();
        const message = JSON.parse(line);
        return this.handle(message, {lineReadyNs, parseStartedNs, parsedNs: process.hrtime.bigint(), responseBytes: byteCount + 1});
      }).catch(error => {
        this.failAll(error); this.child.kill('SIGTERM');
      });
    }
  }

  receiveFrame(frame) {
    if (this.closed) return;
    const pending = this.pending.get(frame.loopId);
    if (!pending || (pending.op !== 'surgicalLiveLoop' && pending.op !== 'surgicalEpisode') || !pending.stateStream) return;
    frame.mainReceivedEpochMs = performance.timeOrigin + performance.now();
    if (frame.kind === 'end') {
      this.streamEnded.add(frame.loopId);
      const deferred = this.streamDeferred.get(frame.loopId);
      if (deferred) { this.streamDeferred.delete(frame.loopId); clearTimeout(deferred.timer); deferred.run(); }
    }
    const copied = this.forwardStream?.(frame);
    const hasListeners = this.emit('stream', frame);
    return !hasListeners && pending.op === 'surgicalEpisode' && copied === true;
  }

  async handle(message, transport = null) {
    const pending = this.pending.get(message.id);
    if (!pending) return;
    if (pending.stateStream && ['result', 'error', 'cancelled'].includes(message.event) && !this.streamEnded.has(message.id)) {
      // Every frame of the loop precedes its terminal event: wait for END (bounded), then finish in order.
      await new Promise(resolve => {
        const timer = setTimeout(() => { this.streamDeferred.delete(message.id); resolve(); }, STREAM_END_WAIT_MS);
        this.streamDeferred.set(message.id, {timer, run: resolve});
      });
    }
    if (pending.stateStream && ['result', 'error', 'cancelled'].includes(message.event)) this.streamEnded.delete(message.id);
    if (!['started', 'progress', 'live', 'result', 'error', 'cancelled'].includes(message.event)) throw new Error('Unknown local engine event');
    // A live loop's shown state (resectionlab.live-loop.v1): forwarded at once like a result, its assets exposed.
    if (message.event === 'live') {
      if ((pending.op !== 'surgicalLiveLoop' && pending.op !== 'surgicalEpisode') || !message.live || typeof message.live !== 'object') throw new Error('Unexpected live state');
      // A persistent episode's events (resectionlab.episode-stream.v1) carry no view and no assets.
      if (pending.op === 'surgicalLiveLoop') message.live.reply = await this.assets.expose(message.live.reply);
      this.emit('event', { op: pending.op, ...message,
        ...(transport ? {mainReceivedEpochMs: performance.timeOrigin + performance.now(), responseBytes: transport.responseBytes} : {}) });
      return;
    }
    const terminal = ['result', 'error', 'cancelled'].includes(message.event);
    if (message.event === 'progress' && pending.renew) {
      clearTimeout(pending.timeout);
      pending.timeout = setTimeout(pending.renew.expire,
        Math.max(0, Math.min(pending.renew.windowMs, pending.renew.ceilingAt - Date.now())));
    }
    const timing = terminal && transport ? pending.timing : null;
    let exposeAssets;
    const observed = pending.op === 'inspectObservedLandmarkUpdate';
    // Validate the complete observation envelope and payload before any asset
    // traversal or event forwarding, not just after the request resolves.
    if (observed) validateObservedEvent(message, pending.observedArgs);
    if (message.event === 'result') {
      if (pending.op === 'importDiagnosticLayer') validateDiagnosticResult(message.result,pending.diagnosticArgs);
      if (pending.op === 'evaluateDevelopmentEpisodeVascular') validateVascularResult(message.result,pending.vascularArgs);
      if (pending.op === 'publicContactFamilyAvailability') this.contactFamilyAvailability=checkedFamilyAvailability(message.result);
      if (pending.op === 'executePublicContactFamilyEpisode') validateFamilyResult(message.result,pending.familyArgs,pending.familyCatalog);
      if (pending.op === 'executePublicSurfaceContactEpisode') validateContactResult(message.result,pending.contactArgs);
      if (pending.op === 'inspectDevelopmentEpisodeComparison') validateComparisonResult(message.result,pending.comparisonArgs);
      if (pending.op === 'executeDevelopmentEpisode') validateEpisodeResult(message.result, pending.episodeArgs);
      if (pending.op === 'executePersistentPassiveEpisode') validatePersistentPassiveV1Result(message.result);
      if (pending.op === 'loadCase') validateWorkspaceResult(message.result);
      if (['loadCase', 'importNifti', 'importStructuralEvidence', 'createSyntheticCase', 'executeDevelopmentEpisode', 'executePersistentPassiveEpisode', 'executePublicSurfaceContactEpisode', 'executePublicContactFamilyEpisode'].includes(pending.op)) this.assets.clear();
      if (!observed) {
        const startedNs = timing ? process.hrtime.bigint() : null;
        message.result = await this.assets.expose(message.result);
        if (timing) exposeAssets = Number(process.hrtime.bigint() - startedNs);
      }
    }
    const forwardStartedNs = timing ? process.hrtime.bigint() : null;
    this.emit('event', { ...message, op: pending.op });
    const forwardEvent = timing ? Number(process.hrtime.bigint() - forwardStartedNs) : undefined;
    if (terminal) {
      clearTimeout(pending.timeout); this.pending.delete(message.id);
      if (pending.op === 'surgicalEpisode') this.streamReader?.clearUnitBuffer();
      if (message.event === 'result') pending.resolve(message.result);
      else pending.reject(new Error(message.event === 'cancelled' ? 'Operation cancelled' : `${message.error?.code || 'ENGINE_ERROR'}: ${message.error?.message || 'Local research operation failed'}`));
    }
    if (timing) {
      const result = message.result;
      const outcome = timing.command === 'preview' ? result : result?.outcome;
      this.emit('rehearsalTiming', { schema: REHEARSAL_TIMING_SCHEMA, process: 'electron',
        requestId: message.id, command: timing.command, terminalEvent: message.event,
        caseHash: timing.caseHash, expectedStateId: timing.expectedStateId,
        actionOperation: timing.actionOperation, actionSlot: timing.actionSlot,
        branchId: timingText(result?.branchId), position: result?.position,
        responseStateId: timingText(result?.view?.stateId), status: timingText(outcome?.status),
        reasonCode: timingText(outcome?.reasonCode ?? message.error?.code), responseBytes: transport.responseBytes,
        requestSentMainMonotonicNs: timing.sentNs.toString(),
        responseLineReadyMainMonotonicNs: transport.lineReadyNs.toString(),
        durationsNs: { encodeRequest: timing.encodeRequest,
          requestToResponseLine: Number(transport.lineReadyNs - timing.sentNs),
          responseParseQueue: Number(transport.parseStartedNs - transport.lineReadyNs),
          responseParse: Number(transport.parsedNs - transport.parseStartedNs),
          exposeAssets, forwardEvent, requestToSidecarTerminal: Number(process.hrtime.bigint() - timing.requestStartedNs) },
      });
    }
  }

  failAll(error) {
    this.closed = true;
    this.streamReader?.clearUnitBuffer();
    for (const pending of this.pending.values()) { clearTimeout(pending.timeout); pending.reject(error); }
    this.pending.clear();
    // `requested`: stopped on purpose, so nobody should ask for a new one.
    this.emit('event', { event: 'engineStopped', requested: this.stopping, error: { code: 'ENGINE_STOPPED', message: error.message } });
  }

  async stop() {
    if (this.stopPromise) {
      await this.stopPromise;
      return;
    }
    this.stopping = true;
    this.stopPromise = (async()=>{
      // A timeout/cancel reply can precede numerical worker completion. Do not
      // start its replacement or delete its files until the process has exited.
      if (this.child.pid && this.child.exitCode === null && this.child.signalCode === null) {
        await new Promise((resolve,reject)=>{
          let term,kill,deadline;
          const finished=()=>{clearTimeout(term);clearTimeout(kill);clearTimeout(deadline);resolve();};
          this.child.once('exit',finished);
          term=setTimeout(()=>this.child.kill('SIGTERM'),1500);
          kill=setTimeout(()=>this.child.kill('SIGKILL'),3000);
          deadline=setTimeout(()=>{this.child.removeListener('exit',finished);reject(new Error('Local research engine did not exit; replacement refused'));},5000);
          if (!this.closed) {
            this.child.stdin.write(JSON.stringify({id:randomUUID(),op:'shutdown',args:{}})+'\n',()=>{});
            this.child.stdin.end();
          }
        });
      }
      await fs.rm(this.transferDir,{recursive:true,force:true});
    })();
    return this.stopPromise;
  }
}

module.exports = { Sidecar, OPERATIONS, MAX_RESPONSE_LINE_BYTES, StreamFrameReader };
