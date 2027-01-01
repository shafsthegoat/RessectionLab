'use strict';

const { contextBridge, ipcRenderer } = require('electron');

// Only this opt-in preload translates local acquisition clocks. The renderer
// has no new callable API. Only an anchored v2 take can return a pose and view.
const handSources = typeof process !== 'undefined' && process.argv?.includes('--rl-hand-sources');
let handClockShiftMs = 0;
function handClockShift() {
  // Chromium's performance.timeOrigin stays fixed if the system clock
  // steps during case opening. Estimate the shift using only local clocks,
  // never the sample's timestamp. Preserve the old origin through normal
  // millisecond rounding. Ignore a reading interrupted by a long task.
  const start = performance.now(), wall = Date.now(), end = performance.now();
  const shift = wall + .5 - performance.timeOrigin - (start + end) / 2;
  if (end-start <= 1 && Math.abs(shift-handClockShiftMs) > 1)
    handClockShiftMs = Math.round(shift);
  return handClockShiftMs;
}
if (handSources) {
  ipcRenderer.on('research:hands-frame', (_event, frame) => {
    const detail = Number.isFinite(frame?.epochMs)
      ? {...frame, acquisitionAt:frame.epochMs-performance.timeOrigin-handClockShift()}
      : frame;
    window.dispatchEvent(new CustomEvent('sandbox-hands',{detail}));
  });
  ipcRenderer.on('research:hands-preview', (_event, detail) =>
    window.dispatchEvent(new CustomEvent('sandbox-hands-preview',{detail})));
  ipcRenderer.on('research:hand-sample', (_event, id, row) => {
    const {epochMs,...sample} = row;
    let reply = 'no-receipt';
    const answer = ({detail}) => {
      if (detail?.source !== row.source || detail.slot !== row.slot || detail.seq !== row.seq) return;
      const {status,position,quaternion,view} = detail;
      reply = status;
      if (row.v === 2 && row.kind === 'take' && status === 'anchored') {
        reply = {status, anchor:{position,quaternion},
          view:{position:view?.position, target:view?.target, up:view?.up}};
      }
    };
    window.addEventListener('sandbox-hand-receipt', answer);
    try {
      window.dispatchEvent(new CustomEvent('sandbox-hand-sample',
        {detail:{...sample,inputAt:epochMs-performance.timeOrigin-handClockShift()}}));
    } finally {
      window.removeEventListener('sandbox-hand-receipt', answer);
      ipcRenderer.send('research:hand-receipt', id, reply);
    }
  });
}

// Expose only the named viewer comparisons. Other engine flags stay in the sidecar.
const referencePaths = typeof process === 'undefined' ? [] :
  (process.env?.RESECTIONLAB_REFERENCE_PATHS || '').split(',').map(name => name.trim())
    .filter(name => [
      'native-lazy-wall', 'native-motion-resolution', 'wet-floor-bounds', 'native-wet-texture', 'native-probe-full-wall-pose',
      'accepted-surface-cpu-pose', 'native-override-per-vertex', 'native-cortical-fresh-field', 'native-display-cpu',
      'native-vessel-paths', 'native-worker-first', 'native-first-surface', 'native-timer-only', 'native-full-redraw',
      'native-temporary-buffers', 'native-full-reductions', 'native-reset-rebuild', 'native-head-rebuild', 'head-wall-search', 'native-head-whole',
      'native-head-in-step', 'native-soft-bind', 'native-soft-nearest', 'native-soft-bounds', 'native-content-admitted-only',
      'native-cortical-tent', 'native-depth-ray-every-call', 'native-depth-sync', 'native-ray-through', 'native-head-pose-maps', 'native-cell-pose',
      'native-sheet-stencil', 'native-whole-sheets', 'native-head-page', 'native-dura-page', 'native-far-approach', 'native-stepped-tumour', 'bone-inspection-rays', 'native-math-hypot', 'native-reset-lookups', 'episode-page-wall', 'episode-ordered-unit',
      'native-unit-redraw', 'native-all-indices', 'native-draw-hidden', 'native-draw-order', 'native-exact-view', 'native-request-again', 'native-exterior', 'native-late-flush', 'native-dura-whole', 'native-ray-runs', 'native-fence-timer', 'native-draw-before-input', 'native-hand-readings', 'native-guard-objects', 'native-correction-search'
    ].includes(name) || (name === 'native-cell-faces' && process.argv?.includes('--rl-hidden-automation')));

// Explicit benchmark startup mode only. Keep the ordinary invoke promise and
// preload dependencies unchanged when the flag is absent (including VM tests).
const receiptFlag = typeof process === 'undefined' ? undefined : process?.env?.RESSECTIONLAB_PLAYBACK_RECEIPT_OBSERVER;
if (receiptFlag !== undefined && receiptFlag !== '1') throw new Error('SURGICAL_RECEIPT_OBSERVER:INVALID_STARTUP_FLAG');
let surgicalRehearsal = args => ipcRenderer.invoke('research:surgicalRehearsal', args);
let receiptApi = {};
if (receiptFlag === '1') {
  let listener = null, registered = false, notificationSerial = 0, failure = null;
  const fail = (reason, cause) => {
    failure ??= new Error('SURGICAL_RECEIPT_OBSERVER:' + reason, { cause });
    throw failure;
  };
  const check = () => { if (failure) throw failure; };
  receiptApi = { onSurgicalReceipt(callback) {
    check();
    if (registered) fail('ALREADY_REGISTERED');
    if (typeof callback !== 'function') fail('CALLBACK_REQUIRED');
    registered = true; listener = callback;
    return () => { listener = null; };
  } };
  surgicalRehearsal = args => {
    if (args?.command !== 'seekPrefixFrame') return ipcRenderer.invoke('research:surgicalRehearsal', args);
    check();
    if (!listener) fail('NO_ACTIVE_SUBSCRIPTION');
    if (notificationSerial >= 20000) fail('NOTIFICATION_CAP');
    const request = Object.freeze({ branchId: args.branchId, position: args.position,
      frameIndex: args.frameIndex, ...(typeof args.caseHash === 'string' ? { caseHash: args.caseHash } : {}) });
    if (typeof request.branchId !== 'string' || !request.branchId ||
        !Number.isSafeInteger(request.position) || request.position < 0 ||
        !Number.isSafeInteger(request.frameIndex) || request.frameIndex < 0) fail('INVALID_REQUEST_IDENTITY');
    return ipcRenderer.invoke('research:surgicalRehearsal', args).then(result => {
      check();
      if (!listener) fail('NO_ACTIVE_SUBSCRIPTION');
      if (notificationSerial >= 20000) fail('NOTIFICATION_CAP');
      const branchId = result?.playback?.branchId ?? result?.branchId;
      const position = result?.playback?.position ?? result?.position;
      const frameIndex = result?.playback?.frameIndex;
      const stateId = result?.view?.stateId;
      if (branchId !== request.branchId || position !== request.position || frameIndex !== request.frameIndex ||
          typeof stateId !== 'string' || !stateId) fail('INVALID_RESULT_IDENTITY');
      const receipt = Object.freeze({ command: 'seekPrefixFrame', branchId, position, frameIndex,
        stateId, notificationSerial: ++notificationSerial, request });
      try {
        const returned = listener(receipt);
        if (returned && typeof returned.then === 'function') {
          // This is a synchronous receipt edge; an async listener cannot supply
          // that contract. Consume its rejection before failing the mode.
          Promise.resolve(returned).catch(() => {});
          fail('ASYNC_CALLBACK');
        }
      } catch (error) { fail('CALLBACK_FAILED', error); }
      return result;
    });
  };
}

contextBridge.exposeInMainWorld('resectionApi', Object.freeze({
  viewerReferencePaths: Object.freeze(referencePaths),
  sandboxPoseLane: typeof process !== 'undefined' && process.env?.RESECTIONLAB_SANDBOX_POSE_LANE === '1',
  openWorkspace: () => ipcRenderer.invoke('research:openWorkspace'),
  startupWorkspace: () => ipcRenderer.invoke('research:startupWorkspace'),
  openListedWorkspace: id => ipcRenderer.invoke('research:openListedWorkspace',id),
  anatomySaveView: args => ipcRenderer.invoke('research:anatomySaveView',args),
  anatomyComponents: args => ipcRenderer.invoke('research:anatomyComponents',args),
  anatomyAttachedVesselReview: args => ipcRenderer.invoke('research:anatomyAttachedVesselReview',args),
  anatomyVesselGapReview: args => ipcRenderer.invoke('research:anatomyVesselGapReview',args),
  anatomyGraph: args => ipcRenderer.invoke('research:anatomyGraph', args),
  anatomySavePackage: args => ipcRenderer.invoke('research:anatomySavePackage', args),
  anatomyCreate: args => ipcRenderer.invoke('research:anatomyCreate', args),
  anatomyReconstruct: args => ipcRenderer.invoke('research:anatomyReconstruct', args),
  anatomyPlan: args => ipcRenderer.invoke('research:anatomyPlan', args),
  anatomyRemoval: args => ipcRenderer.invoke('research:anatomyRemoval', args),
  anatomySection: args => ipcRenderer.invoke('research:anatomySection', args),
  anatomyLocalAlignment: args => ipcRenderer.invoke('research:anatomyLocalAlignment', args),
  anatomyDiffusionBaseline: args => ipcRenderer.invoke('research:anatomyDiffusionBaseline', args),
  anatomyCtaArterialCoverage: args => ipcRenderer.invoke('research:anatomyCtaArterialCoverage', args),
  anatomyOpen: args => ipcRenderer.invoke('research:anatomyOpen', args),
  anatomyView: args => ipcRenderer.invoke('research:anatomyView', args),
  anatomyEdit: args => ipcRenderer.invoke('research:anatomyEdit', args),
  anatomySample: args => ipcRenderer.invoke('research:anatomySample', args),
  anatomyRegister: args => ipcRenderer.invoke('research:anatomyRegister', args),
  anatomyImport: args => ipcRenderer.invoke('research:anatomyImport', args),
  anatomyPickIntake: args => ipcRenderer.invoke('research:anatomyPickIntake', args),
  anatomyImportBatch: args => ipcRenderer.invoke('research:anatomyImportBatch', args),
  anatomyPrepare: args => ipcRenderer.invoke('research:anatomyPrepare', args),
  anatomyExport: args => ipcRenderer.invoke('research:anatomyExport', args),
  importSurgicalScene: args => ipcRenderer.invoke('research:importSurgicalScene',args),
  createSurgicalFixture: () => ipcRenderer.invoke('research:createSurgicalFixture'),
  compareSurgicalAnatomy: args => ipcRenderer.invoke('research:compareSurgicalAnatomy', args),
  surgicalRehearsal,
  inspectMaterialSection: args => ipcRenderer.invoke('research:inspectMaterialSection', args),
  recordEngineMovie: args => ipcRenderer.invoke('research:recordEngineMovie',args),
  executeFrozenCusa: args => ipcRenderer.invoke('research:executeFrozenCusa',args),
  finishFrozenCusa: args => ipcRenderer.invoke('research:finishFrozenCusa',args),
  cancelFrozenCusa: () => ipcRenderer.invoke('research:cancelFrozenCusa'),
  ...receiptApi,
  createRehearsal: args => ipcRenderer.invoke('research:createRehearsal', args),
  inspectRehearsal: args => ipcRenderer.invoke('research:inspectRehearsal', args),
  stepRehearsal: args => ipcRenderer.invoke('research:stepRehearsal', args),
  compareRehearsal: args => ipcRenderer.invoke('research:compareRehearsal', args),
  startupCase: () => ipcRenderer.invoke('research:startupCase'),
  listCases: () => ipcRenderer.invoke('research:listCases'),
  caseLibraryInfo: () => ipcRenderer.invoke('research:caseLibraryInfo'),
  chooseCaseLibrary: () => ipcRenderer.invoke('research:chooseCaseLibrary'),
  openListedCase: id => ipcRenderer.invoke('research:openListedCase', id),
  ping: () => ipcRenderer.invoke('research:ping'),
  publicContactFamilyAvailability: args => ipcRenderer.invoke('research:publicContactFamilyAvailability',args),
  executePublicContactFamilyEpisode: args => ipcRenderer.invoke('research:executePublicContactFamilyEpisode',args),
  executePublicSurfaceContactEpisode: args => ipcRenderer.invoke('research:executePublicSurfaceContactEpisode', args),
  inspectDevelopmentEpisodeComparison: args => ipcRenderer.invoke('research:inspectDevelopmentEpisodeComparison', args),
  executeDevelopmentEpisode: args => ipcRenderer.invoke('research:executeDevelopmentEpisode', args),
  executePersistentPassiveEpisode: args => ipcRenderer.invoke('research:executePersistentPassiveEpisode', args),
  evaluateDevelopmentEpisodeVascular: args => ipcRenderer.invoke('research:evaluateDevelopmentEpisodeVascular', args),
  createSyntheticCase: () => ipcRenderer.invoke('research:createSyntheticCase'),
  openCase: () => ipcRenderer.invoke('research:openCase'),
  importNifti: () => ipcRenderer.invoke('research:importNifti'),
  importDiagnosticLayer: args => ipcRenderer.invoke('research:importDiagnosticLayer', args),
  importDisplaySeries: args => ipcRenderer.invoke('research:importDisplaySeries', args),
  importStructuralEvidence: args => ipcRenderer.invoke('research:importStructuralEvidence', args || {}),
  saveCase: args => ipcRenderer.invoke('research:saveCase', args || {}),
  workspaceInstalled: args => ipcRenderer.invoke('research:workspaceInstalled', args),
  handsLaunch: typeof process !== 'undefined' && !!process.argv?.includes('--rl-hands'),
  ...(typeof process !== 'undefined' && process.argv?.includes('--rl-hand-sources') ? {
    handsAvailable:true,
    handsControl:command=>ipcRenderer.send('research:hands-control',command),
  } : {}),
  sandboxLaunch: typeof process !== 'undefined' && !!process.argv?.includes('--rl-sandbox'),
  setSandboxActive: active => ipcRenderer.invoke('research:setSandboxActive', active),
  rehearsalUnsaved: () => ipcRenderer.invoke('research:rehearsalUnsaved'),
  sandboxWorlds: args => ipcRenderer.invoke('research:sandboxWorlds', args),
  sandboxSwitchWorld: args => ipcRenderer.invoke('research:sandboxSwitchWorld', args),
  sandboxReopen: args => ipcRenderer.invoke('research:sandboxReopen', args),
  compareBoundSurgicalReplays: args => ipcRenderer.invoke('research:compareBoundSurgicalReplays', args),
  openBoundSurgicalReplay: args => ipcRenderer.invoke('research:openBoundSurgicalReplay', args),
  prepareSurgicalEnvironment: args => ipcRenderer.invoke('research:prepareSurgicalEnvironment', args),
  inspectNativeWallSource: args => ipcRenderer.invoke('research:inspectNativeWallSource', args),
  closeNativeWallSource: args => ipcRenderer.invoke('research:closeNativeWallSource', args),
  generateRoutes: args => ipcRenderer.invoke('research:generateRoutes', args || {}),
  generateNativeRoutes: args => ipcRenderer.invoke('research:generateNativeRoutes', args || {}),
  inspectRefinement: args => ipcRenderer.invoke('research:inspectRefinement', args || {}),
  inspectAxisPlanning: args => ipcRenderer.invoke('research:inspectAxisPlanning', args || {}),
  inspectObservedLandmarkUpdate: args => ipcRenderer.invoke('research:inspectObservedLandmarkUpdate', args || {}),
  inspectEvidence: args => ipcRenderer.invoke('research:inspectEvidence', args || {}),
  operativeSourceSurfaces: args => ipcRenderer.invoke('research:operativeSourceSurfaces', args || {}),
  trainPatient: args => ipcRenderer.invoke('research:trainPatient', args || {}),
  listRuns: args => ipcRenderer.invoke('research:listRuns', args || {}),
  replayTraining: args => ipcRenderer.invoke('research:replayTraining', args || {}),
  exportCandidate: args => ipcRenderer.invoke('research:exportCandidate', args || {}),
  cancel: requestId => ipcRenderer.invoke('research:cancel', requestId),
  surgicalLiveLoop: args => ipcRenderer.invoke('research:surgicalLiveLoop', args || {}),
  liveInput: args => ipcRenderer.invoke('research:liveInput', args || {}),
  sandboxReachMap: args => ipcRenderer.invoke('research:sandboxReachMap', args || {}),
  sandboxWorkingSite: args => ipcRenderer.invoke('research:sandboxWorkingSite', args || {}),
  ...(typeof process !== 'undefined'&&process.argv?.includes('--rl-episode-stream') ? {
    surgicalEpisode:args=>ipcRenderer.invoke('research:surgicalEpisode',args||{}),
    // Return page-relative input to the current system clock. The
    // renderer queue and any pending transition still count in its age.
    episodeInput:args=>ipcRenderer.invoke('research:episodeInput',
      handSources&&Number.isFinite(args?.inputEpochMs)
        ? {...args,inputEpochMs:args.inputEpochMs+handClockShift()} : args||{}),
    episodeFieldConsumed:args=>ipcRenderer.invoke('research:episodeFieldConsumed',args||{}),
  }:{}),
  readAsset: assetId => ipcRenderer.invoke('research:readAsset', assetId),
  onEvent: callback => {
    if (typeof callback !== 'function') throw new TypeError('Event callback required');
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on('research:event', handler);
    return () => ipcRenderer.removeListener('research:event', handler);
  },
  // Binary live state-stream frames (resectionlab.state-stream.v1): {loopId, kind, seq, quantum, inputSeq, bytes}.
  onStream: callback => {
    if (typeof callback !== 'function') throw new TypeError('Stream callback required');
    const handler = (_event, frame) => callback(frame);
    ipcRenderer.on('research:stream', handler);
    return () => ipcRenderer.removeListener('research:stream', handler);
  },
}));

// Development frozen recorded state (main's --frozen-state): a permanent, unmissable label. Such a view is
// not replay-verified and cannot validate engine or physics changes.
const frozenArgument = typeof process === 'undefined' ? undefined : process?.argv?.find?.(a => a.startsWith('--rl-frozen-state='));
if (frozenArgument) {
  const frozen = JSON.parse(decodeURIComponent(frozenArgument.slice('--rl-frozen-state='.length)));
  const text = `${frozen.label} · action ${frozen.position}`;
  window.addEventListener('DOMContentLoaded', () => {
    document.documentElement.dataset.frozenState = String(frozen.position);
    const banner = document.createElement('div');
    banner.setAttribute('role', 'status');banner.setAttribute('aria-label', 'Frozen recorded state');banner.textContent = text;
    banner.style.cssText = 'position:fixed;left:50%;top:8px;transform:translateX(-50%);z-index:2147483647;pointer-events:none;'
      + 'padding:4px 10px;border-radius:4px;background:rgba(120,20,20,.88);color:#fff;font:600 12px/1.3 system-ui,sans-serif;';
    document.body.appendChild(banner);
    // A bundle may hold more than one recorded state: name the one on the timeline.
    setInterval(() => {
      const shown = document.querySelector('[aria-label="Surgical timeline"]')?.value;
      const next = shown === undefined || shown === '' ? text : `${frozen.label} · action ${shown}`;
      if (banner.textContent !== next) { banner.textContent = next; document.documentElement.dataset.frozenState = String(shown ?? frozen.position); }
    }, 250);
  });
}
