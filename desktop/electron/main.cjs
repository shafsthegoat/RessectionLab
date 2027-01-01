'use strict';
const {familyAvailabilityRequest,familyRequest,checkedFamilyAvailability,validateFamilyResult}=require('./contact-family.cjs');
const {contactRequest,validateContactResult}=require('./public-contact.cjs');
const {comparisonRequest,validateComparisonResult}=require('./episode-comparison.cjs');
const {vascularRequest,validateVascularResult}=require('./episode-vascular.cjs');

const { app, BrowserWindow, dialog, ipcMain, session, Menu, screen } = require('electron');
const {secondaryWindowOptions,isSecondaryDisplayConnected}=require('./secondary-display.cjs');
const {surgicalTimeoutMs,operatorEpisodeArgs}=require('./surgical-timeout.cjs');
const {runFrozenCusa,loadFrozenWorkspace}=require('./frozen-cusa.cjs');
const {randomUUID}=require('node:crypto');
const path = require('node:path');
const {findWorlds: findSandboxWorlds} = require('./sandbox-worlds.cjs');
const fs = require('node:fs/promises');
const os = require('node:os');
const { pathToFileURL } = require('node:url');
const { episodeRequest } = require('./development-episode.cjs');
const { persistentPassiveRequest } = require('./persistent-passive.cjs');
const { Sidecar } = require('./sidecar.cjs');
const { PrefixEngine } = require('./prefix-engine.cjs');
const { createLogger } = require('./logging.cjs');
const { assertSender, plainArgs } = require('./security.cjs');
const { importDisplaySeries } = require('./display-series-import.cjs');
const { importDiagnosticLayer } = require('./diagnostic-import.cjs');
const { inspectAxisPlanning } = require('./axis-inspection.cjs');
const { observedRequest, validateObservedResult } = require('./observed-landmark-contract.cjs');
const { CaseLibrarySelection } = require('./case-library-selection.cjs');
const { SurgicalEpisodeIpc } = require('./surgical-episode-ipc.cjs');

// A Windows laptop otherwise gives the window its integrated GPU.
if (process.platform === 'win32') app.commandLine?.appendSwitch('force_high_performance_gpu');

let log = message => process.stderr.write(String(message) + '\n');
let window;
let engine;
let allowedUrl;
let quitting = false;
let startupConsumed = false;
let caseLibrary;
let currentCasePath;
let pendingOpenPath;
let frozenCusaAbort;
let frozenCusaAdmission;
const { RehearsalUnsaved } = require('./rehearsal-unsaved.cjs');
const rehearsalUnsaved = new RehearsalUnsaved(async()=>{
  const answer = await dialog.showMessageBox(window, {type:'warning', title:'Unsaved rehearsal',
    message:'This rehearsal has unsaved changes.', detail:'Keep working to save the workspace, or discard these changes before opening another environment.',
    buttons:['Keep working','Discard unsaved rehearsal'],defaultId:0,cancelId:0,noLink:true});
  return answer.response === 1;
});
const nativeResets=new Set();
const episodeIpc=new SurgicalEpisodeIpc({request:(...args)=>engine.request(...args),
  changed:()=>rehearsalUnsaved.changed({command:'step'},{changed:true,outcome:{status:'accepted'}}),report:error=>log(String(error))});
const allowNavigation=()=>episodeIpc.withStopped('Workspace navigation.',()=>rehearsalUnsaved.allowNavigation());
let currentCaseHash;
let currentCaseName = 'research-case';
const secondaryDisplayOnly=process.argv.includes('--secondary-display');
const automationHidden=process.argv.includes('--automation-hidden');
const nativeManifest=filename=>/^(?:patient-anatomy\.json|vascular-review(?:\.[0-9a-f]{12})?\.anatomy\.json)$/.test(path.basename(filename));
if((secondaryDisplayOnly||automationHidden)&&process.platform==='darwin')app.setActivationPolicy('accessory');
let secondaryDisplayId;
let secondaryDisplayUnavailable=false;
const casePaths = new Map();
const unsavedPracticeNames = new Map();
const studyReplaySources = new Map();
const {StudyReplayRecorder}=require('./study-engine-recording.cjs');
const replayRecorder=new StudyReplayRecorder();
function rememberReplayMode(result) {
  if(result?.caseHash){
    if(result.artifacts?.nativeStudyReplay)studyReplaySources.set(result.caseHash,result.artifacts.nativeStudyReplay);
    else studyReplaySources.delete(result.caseHash);
  }
}
const cliValue = name => { const index = process.argv.indexOf(name); return index >= 0 ? process.argv[index + 1] : undefined; };
// Development only: draw a frozen recorded display state (exact recorded bridge replies; no engine, no replay).
const frozenStateDir = !app.isPackaged && cliValue('--frozen-state') ? path.resolve(cliValue('--frozen-state')) : undefined;
let frozenManifest, frozenStartup;
// Nothing in a frozen state can be unsaved: its actions are refused, and a seek only reads recorded replies.
if (frozenStateDir) rehearsalUnsaved.changed = () => {};
const startupCasePath = () => cliValue('--case') ?? (frozenStateDir ? path.join(frozenStateDir, 'case.ressectionlab') : undefined);

/** The engine process stopped; the sidecar starts a fresh one on the next request. What main kept about the dead process's sessions no
 * longer holds: its practice episodes, replay bindings and an admission awaiting display. Case paths and the open case's hash stay: they
 * are how the same case is loaded into the new process (`sandboxReopen`, Leave Sandbox). The episode owner ends with its failed request. */
function engineLost() {
  unsavedPracticeNames.clear(); studyReplaySources.clear(); frozenCusaAdmission = null;
}

async function startEngine() {
  const bundled = path.join(process.resourcesPath, 'research-engine', 'ressectionlab-engine');
  const repo = path.resolve(__dirname, '../..');
  caseLibrary = new CaseLibrarySelection({userData:app.getPath('userData'),defaultRoot:app.isPackaged?null:repo,externalRoot:process.env.RESSECTIONLAB_DATA_ROOT||null,
    preparedRoot:app.isPackaged?path.join(app.getPath('userData'),'prepared-cases'):path.join(repo,'outputs/poc-cases'),nativePaths:[path.join(app.getPath('downloads'),'RessectionLab-Native-Anatomy-sub-06/patient-anatomy.json')]});
  await caseLibrary.restore();
  const runDir = path.join(app.getPath('userData'), 'research-runs');
  let config = app.isPackaged
    ? { executable: bundled, cwd: app.getPath('userData'), runDir }
    : { ...require('./python.cjs'), cwd: repo, runDir };
  if (frozenStateDir) {
    // The stand-in bridge answers from the recorded replies only; Electron's own Node runs it.
    frozenManifest = require('./frozen-state.cjs').readManifest(frozenStateDir);
    process.env.RL_FROZEN_STATE = frozenStateDir; process.env.RL_FROZEN_NODE = process.execPath;
    config = { executable: path.join(__dirname, 'frozen-bridge.sh'), cwd: app.getPath('userData'), runDir };
    log(`${frozenManifest.label} · action ${frozenManifest.position} · ${frozenManifest.provenance}`);
  }
  // Existing packaged engines do not accept the new argument. They remain
  // startable and refuse the unsupported observation operation independently.
  if (!app.isPackaged && !frozenStateDir) config.observedSourceRoot = repo;
  await fs.mkdir(app.getPath('userData'), { recursive: true });
  await fs.access(config.executable || config.python);
  // The prefix engine retains the ordinary EventEmitter stream contract.
  const pipelineEnabled = !app.isPackaged && process.env.RESSECTIONLAB_PREFIX_PIPELINE === '1';
  const referenceUnitAllocations = (process.env.RESECTIONLAB_REFERENCE_PATHS || '').split(',')
    .some(name => name.trim() === 'episode-unit-allocations');
  const forwardStream = (frame,onUnitCopied) => {
    if(!episodeIpc.frame(frame,onUnitCopied)&&window&&!window.isDestroyed())window.webContents.send('research:stream',frame);
  };
  const forwardStreamSynchronously = frame => {
    let copied=false;
    forwardStream(frame,()=>{copied=true;});
    return copied;
  };
  if (!pipelineEnabled && !referenceUnitAllocations) config.forwardStream = forwardStreamSynchronously;
  const createWorker = async ({prefixWorker} = {}) => {
    const allocateTransferDir=async root=>{
      const directory=await fs.mkdtemp(path.join(root,'ressectionlab-'));
      try {await fs.chmod(directory,0o700);return directory;}
      catch(error) {await fs.rm(directory,{recursive:true,force:true});throw error;}
    };
    let transferDir;
    const external=caseLibrary.current.external;
    if(external) {
      try {
        await external.verifiedRoot();
        const staging=path.join(external.root,'staging'),transfers=path.join(staging,'transfers');
        if(await fs.realpath(staging)!==staging)throw new Error('External staging directory is redirected.');
        try {await fs.mkdir(transfers);} catch(error) {if(error.code!=='EEXIST')throw error;}
        if(await fs.realpath(transfers)!==transfers)throw new Error('External transfer directory is redirected.');
        transferDir=await allocateTransferDir(transfers);
      } catch(error) {log('Using local engine transfers. '+error.message);}
    }
    transferDir??=await allocateTransferDir(os.tmpdir());
    try { return new Sidecar({...config, transferDir, ...(prefixWorker ? {prefixWorker} : {})}); }
    catch (error) { await fs.rm(transferDir, {recursive:true, force:true}); throw error; }
  };
  const maxWallMs = process.env.RESSECTIONLAB_PREFIX_PIPELINE_MAX_WALL_MS === undefined
    ? 7200000 : Number(process.env.RESSECTIONLAB_PREFIX_PIPELINE_MAX_WALL_MS);
  if (pipelineEnabled && (!Number.isSafeInteger(maxWallMs) || maxWallMs < 100 || maxWallMs > 7200000))
    throw new Error('Invalid prefix pipeline wall-time budget');
  engine = pipelineEnabled
    ? await PrefixEngine.create({createWorker, enabled:true, sourceForHash:hash => casePaths.get(hash), maxWallMs})
    : await createWorker();
  engine.on('event', payload => {
    if(payload.event==='engineStopped')engineLost();
    if(episodeIpc.event(payload)||!window||window.isDestroyed())return;
    if(payload.event==='engineStopped'&&payload.requested)return; // the page would ask for a new engine
    // The operation indicator consumes the terminal identity. The request
    // promise delivers the complete native reset view exactly once.
    const {event,op,id}=payload;
    window.webContents.send('research:event',event==='result'&&op==='surgicalRehearsal'&&nativeResets.has(id)
      ?{event,op,id}:payload);
  });
  if (!config.forwardStream) engine.on('stream', forwardStream);
  engine.on('diagnostic', message => log(message));
}

function handle(name, operation, owned=false) {
  ipcMain.handle(`research:${name}`, async (event, ...args) => {
    assertSender(event, window, allowedUrl);
    if (!engine) throw new Error('Local research engine is unavailable');
    return owned?operation(event.sender,...args):operation(...args);
  });
}

async function pick(title, extensions) {
  const selected = await dialog.showOpenDialog(window, { title, properties: ['openFile'], filters: [{ name: 'Local research data', extensions }] });
  return selected.canceled ? null : selected.filePaths[0];
}

function bindOperations() {
  const openWorkspace = async selected => {
    const filename=await fs.realpath(selected);
    if (!await allowNavigation()) return null;
    const portable=filename.endsWith('.rsworkspace');
    const native=nativeManifest(filename)||portable;
    const readOnlyPackage=caseLibrary.isManagedNativePath(selected)||caseLibrary.isManagedNativePath(filename);
    const result=await engine.request(native?'anatomyOpen':'loadCase',{path:filename,...(portable?{
      workingRoot:path.join(app.getPath('userData'),'patient-studies'),...(readOnlyPackage?{readOnlyPackage:true}:{})
    }:{})},300000);
    rememberReplayMode(result);
    currentCasePath=filename;if(result?.caseHash)casePaths.set(result.caseHash,filename);await caseLibrary.remember(filename);return result;
  };
  // Sandbox (docs/desktop-workflow.md): free practice that is never saved, so its work never makes the workspace unsaved.
  handle('setSandboxActive', args=>{if(typeof args!=='boolean')throw new Error('Invalid Sandbox state');rehearsalUnsaved.suspended=args;return true;});
  // The current prepared case opened again, so the Sandbox can resume it afresh (and retain its start).
  // Whether the workspace holds the user's own unsaved rehearsal work (the Sandbox entry asks in the app, not in a native dialog).
  handle('rehearsalUnsaved', ()=>rehearsalUnsaved.dirty);
  handle('sandboxReopen', async args=>{
    args=plainArgs(args,['caseHash','discardUnsaved']);
    const filename=casePaths.get(args.caseHash);
    if(!filename||args.caseHash!==currentCaseHash)throw new Error('The prepared field is not the open workspace');
    // The renderer asked in the app and the user chose to discard: stop the episode, then the work is gone.
    if(args.discardUnsaved===true){await episodeIpc.withStopped('Workspace navigation.',async()=>{rehearsalUnsaved.saved();});}
    else if(!await allowNavigation())return null;
    const source=await engine.request('loadCase',{path:filename},300000);
    rememberReplayMode(source);
    casePaths.set(source.caseHash,filename);
    return source;
  });
  // The other worlds of this Sandbox patient (an intact head and a prepared exposure), found through the receipts beside the open start.
  const sandboxWorldPaths=new Map();
  handle('sandboxWorlds', async args=>{
    args=plainArgs(args,['caseHash']);
    const filename=casePaths.get(args.caseHash);
    sandboxWorldPaths.clear();
    if(!filename||args.caseHash!==currentCaseHash)return null;
    const worlds=await findSandboxWorlds(filename).catch(()=>null);
    if(!worlds)return null;
    for(const sibling of worlds.siblings)sandboxWorldPaths.set(sibling.world,sibling.path);
    return {current:worlds.current,siblings:worlds.siblings.map(sibling=>sibling.world)};
  });
  // Open the other world's start for the Sandbox. The renderer ended the session first; this is the same load as a reopen.
  handle('sandboxSwitchWorld', async args=>{
    args=plainArgs(args,['caseHash','world']);
    const filename=sandboxWorldPaths.get(args.world);
    if(!filename||args.caseHash!==currentCaseHash)throw new Error('That world is not offered for the open Sandbox');
    if(!await allowNavigation())return null;
    const source=await engine.request('loadCase',{path:filename},300000);
    rememberReplayMode(source);
    casePaths.set(source.caseHash,filename);
    return source;
  });
  handle('workspaceInstalled', args=>{args=plainArgs(args,['caseHash','caseId']);currentCaseHash=args.caseHash;currentCaseName=String(args.caseId||'research-case').replace(/[^a-zA-Z0-9._-]/g,'-');unsavedPracticeNames.clear();rehearsalUnsaved.installed();return true;});
  handle('openWorkspace',async()=>{
    const filename=pendingOpenPath||await pick('Open patient workspace',['rsworkspace','ressectionlab','rslab','json']);pendingOpenPath=null;
    return filename?openWorkspace(path.resolve(filename)):null;
  });
  handle('openListedWorkspace',async id=>openWorkspace(await caseLibrary.resolve(id)));
  handle('startupWorkspace',async()=>{
    // A frozen state answers every startup request of one renderer load with the same open (a development
    // renderer mounts twice); a reload opens it again. It holds no engine session to lose.
    if(frozenStateDir)return frozenStartup??=openWorkspace(startupCasePath());
    if(startupConsumed)return null;startupConsumed=true;
    const filename=pendingOpenPath||cliValue('--anatomy')||startupCasePath();pendingOpenPath=null;
    if(filename)return openWorkspace(path.resolve(filename));
    const cases=await caseLibrary.list();return cases.length?openWorkspace(await caseLibrary.resolve(cases[0].id)):null;
  });
  const openSaved = async filename => {
    if (!await allowNavigation()) return null;
    const result = await engine.request('loadCase', {path: filename});
    rememberReplayMode(result);
    currentCasePath = filename;
    casePaths.set(result.caseHash,filename);
    await caseLibrary.remember(filename);
    return result;
  };
  handle('anatomyCreate', async args => {
    if (!await allowNavigation()) return null;
    plainArgs(args,['patientId','timepoint']);
    const selected=await dialog.showOpenDialog(window,{title:'Choose an empty patient collection directory',properties:['openDirectory','createDirectory']});
    if(selected.canceled)return null;
    const result=await engine.request('anatomyCreate',{...args,path:selected.filePaths[0]});
    currentCasePath=path.join(selected.filePaths[0],'patient-anatomy.json');
    await caseLibrary.remember(currentCasePath);
    return result;
  });
  handle('anatomyOpen', async () => {
    const filename = cliValue('--anatomy') || await pick('Open native patient collection', ['json']);
    return filename&&await allowNavigation()?engine.request('anatomyOpen', {path:path.resolve(filename)}):null;
  });
  const anatomyKeys = {
    anatomySaveView: ['viewState','saveArchive'],
    anatomyComponents: ['layerId','focus'],
    anatomyAttachedVesselReview: ['layerId','seriesId','findingId','reviewId','centerIjk'],
    anatomyVesselGapReview: ['layerId','seriesId','findingId','reviewId'],
    anatomyGraph: ['layerId','point','displaySeriesId'],
    anatomyReconstruct: ['seriesId','model','synthsegVersion','brainLayerId'],
    anatomyPlan: ['action','approach','approachId','parameterHash','reviewApproachId','assess','start','end','radiusMm','patchRadiusMm','entryPatch','constraints','targetLayerId','candidateBinding','sensitivityConfig'], anatomyRemoval: ['point','radiusMm','reset'],
    anatomySection: ['seriesId','center','normal','spacingMm','movingId','checkerboard','layers','original','registrationReview'],
    anatomyLocalAlignment: ['seriesId','center'],
    anatomyDiffusionBaseline: ['assetId'],
    anatomyCtaArterialCoverage: ['seriesId','focusLayerIds','widerLayerIds'],
    anatomyView: ['seriesId','layers','original','highlightLayer','highlightComponents','reviewId','previewAlignment','vesselScope','vesselDetail','patientModel','vesselSurfaceMode','sourceExtent','localVesselField','requestId'],
    anatomyEdit: ['action','layerId','author','points','radiusMm','threshold','reviewId','componentIds','findingId','seriesId'],
    anatomySample: ['point','layerId','independentSeries'],
    anatomyRegister: ['action','seriesId','movingPoints','referencePoints','reviewer','nativeWallScope'],
  };
  for (const [operation, keys] of Object.entries(anatomyKeys))
    handle(operation, args => engine.request(operation, plainArgs(args, ['collectionId','snapshotId',...keys]), operation==='anatomyReconstruct'?1800000:300000));
  const pendingIntake=new Map();
  let intakeScope=null;
  handle('anatomyPickIntake', async args => {
    const {collectionId,snapshotId,kind}=plainArgs(args,['collectionId','snapshotId','kind']);
    if(!['nifti','dicom','labels'].includes(kind))throw Error('Choose a supported imaging input');
    const selected=await dialog.showOpenDialog(window,{
      title:kind==='dicom'?'Add DICOM folders':kind==='labels'?'Add NIfTI segmentations':'Add NIfTI scans',
      properties:[kind==='dicom'?'openDirectory':'openFile','multiSelections'],
      ...(kind==='dicom'?{}:{filters:[{name:'NIfTI',extensions:['nii','gz']}]})
    });
    if(selected.canceled)return null;
    if(selected.filePaths.length>128)throw Error('Choose at most 128 files or folders at a time');
    const paths=[...new Set(await Promise.all(selected.filePaths.map(filename=>fs.realpath(filename))))];
    const inspected=await engine.request('anatomyInspectIntake',{collectionId,snapshotId,kind,paths},300000);
    const scope=JSON.stringify([collectionId,snapshotId]);
    if(scope!==intakeScope){pendingIntake.clear();intakeScope=scope;}
    if(inspected.items.length>256||pendingIntake.size+inspected.items.length>512)
      throw Error('Choose a smaller set of scan series');
    return {items:inspected.items.map(({path:filename,seriesUid,sourceReceipt,...item})=>{
      if(!paths.includes(filename)||item.kind!==kind)throw Error('Intake inspection returned unselected imaging');
      if(item.supported!==false&&(typeof sourceReceipt!=='string'||!/^[a-f0-9]{64}$/.test(sourceReceipt)))
        throw Error('Intake could not verify the selected imaging source');
      const existing=[...pendingIntake].find(([,row])=>row.path===filename&&row.kind===kind&&
        row.seriesUid===seriesUid&&row.sourceReceipt===sourceReceipt);
      const selectionId=existing?.[0]??randomUUID();
      pendingIntake.set(selectionId,{path:filename,kind,seriesUid,sourceReceipt,supported:item.supported!==false});
      return {...item,selectionId};
    })};
  });
  handle('anatomyImportBatch', async args => {
    const {collectionId,snapshotId,patientId,timepoint,items,confirmedAssociation,sourcePatientId}=plainArgs(args,[
      'collectionId','snapshotId','patientId','timepoint','items','confirmedAssociation','sourcePatientId',
    ]);
    if(confirmedAssociation!==true)throw Error('Confirm the patient and study association');
    if(intakeScope!==JSON.stringify([collectionId,snapshotId]))throw Error('Choose imaging files for the current study revision');
    if(!Array.isArray(items)||!items.length||items.length>256)throw Error('Review the selected imaging series');
    const selections=new Set();
    const reviewed=items.map(item=>{
      const {selectionId,kind,...fields}=plainArgs(item,['selectionId','kind','modality','seriesId','sourceInputIndex','roleMap','label']);
      const selection=pendingIntake.get(selectionId);
      if(!selection?.supported||kind!==selection.kind||selections.has(selectionId))throw Error('Review each supported file or series once');
      selections.add(selectionId);
      const {path:filename,seriesUid,sourceReceipt}=selection;
      return {...fields,path:filename,kind,seriesUid,sourceReceipt};
    });
    const result=await engine.request('anatomyImportBatch',{
      collectionId,snapshotId,patientId,timepoint,confirmedAssociation,sourcePatientId,items:reviewed,
    },300000);
    for(const id of selections)pendingIntake.delete(id);
    return result;
  });
  handle('anatomyPrepare', async args=>{
    args=plainArgs(args,['collectionId','snapshotId','action','planId','retryFailed','tumorIndication','fullHeadConfirmed','includeDuralProxy','targetLayerId','vesselLayerId','corridorId','requestId']);
    if(args.action==='rehearsalOpen'){
      const {collectionId,snapshotId,targetLayerId,vesselLayerId,corridorId}=args;
      const status={action:'rehearsalStatus',collectionId,snapshotId,targetLayerId,vesselLayerId,corridorId};
      let prepared=await engine.request('anatomyPrepare',status,300000);
      if(!prepared?.packagePath&&corridorId===undefined&&prepared?.status==='available')
        prepared=await engine.request('anatomyPrepare',{...status,corridorId:'b'},300000);
      if(!prepared?.packagePath||!await allowNavigation())return null;
      const source=await engine.request('loadCase',{path:prepared.packagePath,
        preparedRehearsalSource:prepared.preparedRehearsalSource},300000);
      rememberReplayMode(source);
      casePaths.set(source.caseHash,prepared.packagePath);
      currentCasePath=null;
      return source;
    }
    return engine.request('anatomyPrepare',args,['run','rehearsalRun','rehearsalExplore'].includes(args.action)?3600000:300000);
  });
  handle('anatomyImport', async args => {
    args=plainArgs(args,['collectionId','snapshotId','kind','modality','timepoint','patientId','seriesId','label','roleMap','sequenceBySeries']);
    const selected=await dialog.showOpenDialog(window,{title:'Import this patient’s imaging',properties:[args.kind==='dicom'?'openDirectory':'openFile']});
    if(selected.canceled)return null;
    return engine.request('anatomyImport',{...args,path:selected.filePaths[0]},300000);
  });
  handle('anatomySavePackage', args => episodeIpc.withStopped('Save workspace package.',async()=>{
    args=plainArgs(args,['collectionId','snapshotId']);
    const selected=await dialog.showSaveDialog(window,{title:'Save portable patient study',defaultPath:'Patient-study.rsworkspace',filters:[{name:'Patient study',extensions:['rsworkspace']}]});
    if(selected.canceled||!selected.filePath)return null;
    const directory=await fs.realpath(path.dirname(selected.filePath));
    if(caseLibrary.isManagedNativePath(selected.filePath)||caseLibrary.isManagedNativePath(path.join(directory,path.basename(selected.filePath))))
      throw new Error('Choose a save location outside the published native study collection.');
    const result=await engine.request('anatomySavePackage',{...args,path:selected.filePath},300000);
    await caseLibrary.remember(selected.filePath);return result;
  }));
  handle('anatomyExport', async args => {
    const selected=await dialog.showOpenDialog(window,{title:'Select simulation snapshot destination',properties:['openDirectory','createDirectory']});
    if(selected.canceled)return null;
    return engine.request('anatomyExport',{...plainArgs(args,['collectionId','snapshotId']),path:selected.filePaths[0]},300000);
  });
  handle('ping', () => engine.request('ping'));
  handle('createSurgicalFixture', async () => {
    if (!await allowNavigation()) return null;
    const result=await engine.request('createSurgicalFixture', {}); currentCasePath=null; return result;
  });
  handle('compareBoundSurgicalReplays', async args=>{
    args=plainArgs(args,['collectionId','snapshotId','targetLayerId']);
    const selected=await dialog.showOpenDialog(window,{title:'Compare two recorded procedures',
      properties:['openFile','multiSelections'],filters:[{name:'Recorded engine procedures',extensions:['ressectionlab','rslab']}]});
    if(selected.canceled)return null;
    if(selected.filePaths.length!==2)throw Error('Select two recorded procedures in the file chooser.');
    return engine.request('compareBoundSurgicalReplays',{...args,paths:selected.filePaths},300000);
  });
  handle('openBoundSurgicalReplay', async args=>{
    args=plainArgs(args,['collectionId','snapshotId','targetLayerId','approachId']);
    if(!await allowNavigation())return null;
    const filename=await pick('Open recorded engine episode for this study',['ressectionlab','rslab']);
    if(!filename)return null;
    const result=await engine.request('openBoundSurgicalReplay',{...args,path:filename},300000);
    rememberReplayMode(result);casePaths.delete(result.caseHash);
    // Save a new replay workspace, preserving the selected archive.
    currentCasePath=null;
    return result;
  });
  handle('prepareSurgicalEnvironment', async args=>{
    if(!await allowNavigation())return null;
    args=plainArgs(args,['collectionId','snapshotId','layers','allowUnreviewedRegistration','approach','nativeWallCenter','vesselGeometry']);
    const result=await engine.request('prepareSurgicalEnvironment',args,300000);rememberReplayMode(result);currentCasePath=null;return result;
  });
  handle('inspectNativeWallSource', async args=>{
    args=plainArgs(args,['caseHash','choose','requestId']);
    if(!currentCaseHash||args.caseHash!==currentCaseHash)throw Error('Open the native-wall rehearsal first');
    const filename=args.choose===true?await pick('Locate the original native study',['rsworkspace','json']):null;
    if(args.choose===true&&!filename)return null;
    if(args.caseHash!==currentCaseHash)return null;
    const result=await engine.request('inspectNativeWallSource',{
      caseHash:args.caseHash,...(filename?{path:filename}:{}),
      ...(Object.hasOwn(args,'requestId')?{requestId:args.requestId}:{}),
    },300000);
    if(result&&args.caseHash!==currentCaseHash){
      await engine.request('closeNativeWallSource',{collectionId:result.collectionId});
      return null;
    }
    return result;
  });
  handle('closeNativeWallSource', args=>engine.request('closeNativeWallSource',plainArgs(args,['collectionId'])));
  handle('importSurgicalScene', async args => {
    if (!await allowNavigation()) return null;
    args=plainArgs(args,['frame','units','material','resolution','topology','thicknessMm']);
    const filename=await pick('Import segmented geometry', ['nii','gz','obj','stl']);
    if (!filename) return null;
    const result=await engine.request('importSurgicalScene', {...args,path:filename}, 120000);currentCasePath=null;return result;
  });
  handle('compareSurgicalAnatomy', args => engine.request('compareSurgicalAnatomy', plainArgs(args,['beforeCaseHash','afterCaseHash','changedLayers','prefix','decisions']),300000));
  handle('executeFrozenCusa', async args => {
    args=plainArgs(args,['caseHash','branchId','kind']);
    if(studyReplaySources.has(args.caseHash))throw Error('STUDY_REPLAY_ONLY: open a writable research environment before running a policy');
    const kind=args.kind??'cusa';
    if(!['cusa','sector'].includes(kind))throw Error('Unknown frozen policy kind');
    if(app.isPackaged)throw Error('Frozen CUSA execution requires the local research checkout and matching Python runtime');
    if(frozenCusaAbort||frozenCusaAdmission)throw Error('A frozen CUSA episode is already running or awaiting display');
    if(args.caseHash!==currentCaseHash||typeof args.branchId!=='string'||!args.branchId||args.branchId.length>128)throw Error('Choose an access approach from the current case');
    frozenCusaAbort=new AbortController();
    try {
      const checkpoint=await pick(kind==='sector'?'Choose a compatible frozen sector checkpoint':'Choose a compatible frozen CUSA checkpoint',['pt']);
      if(!checkpoint)return null;
      const repo=path.resolve(__dirname,'../..');
      const folder=path.join(repo,kind==='sector'?'testcases/outputs/sector-desktop':'testcases/outputs/cusa-desktop',new Date().toISOString().replace(/[:.]/g,'-')+'-'+randomUUID().slice(0,8));
      await fs.mkdir(folder,{recursive:true});
      const source=path.join(folder,'input.ressectionlab');
      // Snapshot the current cached workspace, including unsaved approaches.
      // The original file and its navigation/save state remain untouched.
      await engine.request('saveCase',{caseHash:args.caseHash,path:source,overwrite:false,forFrozenExecution:true},300000);
      const result=await runFrozenCusa({repo,source,branchId:args.branchId,checkpoint,kind,
        output:path.join(folder,'execution'),signal:frozenCusaAbort.signal});
      frozenCusaAbort.signal.throwIfAborted();
      const next=await loadFrozenWorkspace(filename=>engine.request('loadCase',{path:filename},300000),
        source,result.workspacePath,frozenCusaAbort.signal);
      const admissionId=randomUUID();
      frozenCusaAdmission={admissionId,source,result,caseHash:next.caseHash};
      return {case:next,...result,admissionId};
    } catch(error) {
      if(frozenCusaAbort.signal.aborted)throw Error('Operation cancelled · Frozen policy source and any experiment evidence were preserved');
      throw error;
    } finally {frozenCusaAbort=null;}
  });
  handle('finishFrozenCusa',async args=>{
    args=plainArgs(args,['admissionId','accepted']);
    const pending=frozenCusaAdmission;
    if(!pending||args.admissionId!==pending.admissionId||typeof args.accepted!=='boolean')throw Error('Frozen episode display admission is unavailable');
    if(args.accepted){
      currentCasePath=pending.result.workspacePath;casePaths.set(pending.caseHash,pending.result.workspacePath);
      // Library bookkeeping cannot invalidate an already displayed native case.
      try {await caseLibrary.remember(pending.result.workspacePath);}catch(error){log('Could not remember frozen episode: '+error);}
    }else await engine.request('loadCase',{path:pending.source},300000);
    frozenCusaAdmission=null;return true;
  });
  handle('cancelFrozenCusa',()=>{frozenCusaAbort?.abort();return true;});
  handle('recordEngineMovie', async args=>{
    args=plainArgs(args,['command','id','caseHash','branchId','stateId','rect']);
    if(args.command!=='begin') return replayRecorder.command(args,window);
    if(typeof args.caseHash!=='string' || typeof args.branchId!=='string') throw Error('Choose a recorded branch.');
    const binding=studyReplaySources.get(args.caseHash);
    const source=binding ? [binding.patientId,binding.targetLayerId,binding.sourceSnapshotId?.slice(0,10)].filter(Boolean).join(' · ') : null;
    return replayRecorder.begin({caseHash:args.caseHash,branchId:args.branchId,source,choose:async()=>{
      const choice=await dialog.showSaveDialog(window,{title:'Export observed engine replay',defaultPath:'engine-replay.mp4',
        filters:[{name:'MPEG-4 video',extensions:['mp4']}]});
      return choice.canceled?null:choice.filePath;
    }});
  });
  handle('surgicalRehearsal', async args => {
    args=plainArgs(args, ['nativeResetJson','viewBase','pialPositionRanges','steppingRevision','retainBaseline','worldClockHz','removalField','fluidLawRevision','expectedEpisodeId','guidedCueToken','checkpointSeal','includeSequenceOutcome','practiceHistory','requestId','caseHash','command','expectedStateId','action','mapping','position','frameIndex','cacheOnly','timelineToken','viewFieldTokens','prefixToken','prefixFieldTokens','branchId','source','sceneIndex','acknowledgeResearchUnknowns','opponent','allowModeledBrainCorridor','scenario','maxActions','initialAccessRadiusMm','exploreExteriorFaces','cumulativeReentry','planningHorizon','beamWidth','policyInput','expectedComparisonSeal','constraints','candidateId','expectedPlanSeal','phase','offsetMm','contextVoxelShift']);
    if(studyReplaySources.has(args.caseHash)&&!['inspect','seek','seekFrame'].includes(args.command))throw Error('STUDY_REPLAY_ONLY: use the recorded branch replay controls');
    if(args.command==='attachProtection'){
      if(!currentCaseHash||args.caseHash!==currentCaseHash||typeof args.expectedStateId!=='string'||!args.expectedStateId||args.source)throw Error('Choose the accepted state in the current workspace before attaching protection');
      const caseHash=currentCaseHash,protectionPath=await pick('Choose surgical-rl-protection-v1 JSON',['json']);
      if(!protectionPath)return null;
      if(currentCaseHash!==caseHash)throw Error('Workspace changed while choosing protection');
      args={...args,protectionPath};
    }
    // A large nested reset view otherwise crosses both the message port
    // and the isolated preload bridge as individual JS objects.
    const compact=args.command==='resetPractice'&&args.nativeResetJson===true;
    delete args.nativeResetJson;
    const id=compact?'surgical-'+randomUUID():null;
    if(id)nativeResets.add(id);
    let result;
    try{
      result=await engine.request('surgicalRehearsal',id?{...args,requestId:id}:args,surgicalTimeoutMs(args.command));
    }finally{if(id)nativeResets.delete(id);}
    if(['practice','resumeSavedState'].includes(args.command) && result?.practiceEpisode){
      const original=casePaths.get(args.caseHash);
      const stem=original?path.basename(original,path.extname(original)):currentCaseName;
      const suffix=String(result.practiceEpisode.episodeId).replace(/[^a-zA-Z0-9-]/g,'').slice(-8);
      unsavedPracticeNames.set(args.caseHash,path.join(original?path.dirname(original):'',`${stem}-practice-${suffix}.ressectionlab`));
    }
    rehearsalUnsaved.changed(args,result);replayRecorder.observe(result);
    return compact&&result?.view?{...result,view:JSON.stringify(result.view)}:result;
  });
  // Live simulation loop (src/resectionlab/surgical_live_loop.py): the sidecar steps quanta while a control is held
  // and streams shown states as 'live' research events; input, acknowledgements and release are liveInput messages.
  handle('surgicalLiveLoop', async args => {
    args=plainArgs(args, ['requestId','caseHash','expectedStateId','expectedEpisodeId','viewBase','pialPositionRanges','practiceHistory','quantumSeconds','maxSeconds','intent','seq','displayIntervalSeconds','stateStream']);
    if(studyReplaySources.has(args.caseHash))throw Error('STUDY_REPLAY_ONLY: use the recorded branch replay controls');
    // Development measurement knob: RESSECTIONLAB_LIVE_QUANTUM_S sets the live quantum (0.025 = one 40 Hz world tick);
    // each quantum is still one ordinary recorded action of that duration (surgical_live_loop bounds 0.025-0.2 s).
    const quantumOverride=Number(process.env.RESSECTIONLAB_LIVE_QUANTUM_S);
    if(process.env.RESSECTIONLAB_LIVE_QUANTUM_S&&Number.isFinite(quantumOverride)&&quantumOverride>=.025&&quantumOverride<=.2)args.quantumSeconds=quantumOverride;
    const result=await engine.request('surgicalLiveLoop',args,3600000);
    if(result?.quanta?.some(row=>row.status!=='rejected'))rehearsalUnsaved.changed({command:'step'},{changed:true,outcome:{status:'accepted'}});
    return result;
  });
  handle('liveInput', async args => engine.request('liveInput', plainArgs(args, ['loopId','seq','intent','release','ack','stop']), 10000));
  // Where a tool can work on the exposed cortex (desktop_bridge.sandbox_working_site): a read of the open session's scene, answered while an episode runs.
  handle('sandboxReachMap', async args => engine.request('sandboxReachMap', plainArgs(args, ['caseHash','episodeId','slot','instrument','savedQuaternion']), 60000));
  handle('sandboxWorkingSite', async args => engine.request('sandboxWorkingSite', plainArgs(args, ['caseHash','pointRasMm','avoidRasMm','minSeparationMm','slot','rollQuaternion','touching','noPress']), 20000));
  // Persistent episode (docs/episode-stream-contract.md). One surgicalEpisode request runs
  // until stopped; its JSON events are 'live' research events and its POSE and FIELD frames the binary stream. Goals,
  // acknowledgements, save and stop are episodeInput messages to its mailbox (never waiting for the engine).
  handle('surgicalEpisode', async (owner,args) => {
    args=plainArgs(args, ['requestId','caseHash','expectedStateId','expectedEpisodeId','practiceHistory','realTime','maxWallSeconds','stateStream','sandbox','cavityWall','poseLaneVersion']);
    if('poseLaneVersion' in args&&args.poseLaneVersion!==1)throw Error('Unsupported pose lane');
    for(const name of ['sandbox','cavityWall'])if(name in args&&typeof args[name]!=='boolean')throw Error(name+' must be a boolean');
    if(studyReplaySources.has(args.caseHash))throw Error('STUDY_REPLAY_ONLY: use the recorded branch replay controls');
    if(automationHidden && cliValue('--operator'))args=operatorEpisodeArgs(args,Number(cliValue('--duration')));
    return episodeIpc.run(owner,args);
  },true);
  handle('episodeInput', (owner,args) => episodeIpc.input(owner,plainArgs(args, ['episodeId','command','goal','slot','revision','reason','fields','discardDisplay','inputEpochMs'])),true);
  handle('episodeFieldConsumed', (owner,args) => {
    args=plainArgs(args,['episodeId','revision']);
    return episodeIpc.consumed(owner,args.episodeId,args.revision);
  },true);
  handle('inspectMaterialSection', async args => {
    args=plainArgs(args,['caseHash','sceneId','stateId','branchId','position','frameIndex','plane']);
    if(args.caseHash!==currentCaseHash)return {status:'unavailable'};
    const result=await engine.request('inspectMaterialSection',args,5000);
    return args.caseHash===currentCaseHash?result:{status:'unavailable'};
  });
  for (const op of ['createRehearsal','inspectRehearsal','stepRehearsal','compareRehearsal']) {
    handle(op, async args => {const result=await engine.request(op, plainArgs(args, op === 'stepRehearsal'
      ? ['caseHash','expectedStateId','action'] : op === 'compareRehearsal'
      ? ['caseHash','expectedStateId'] : ['caseHash']), 120000);if(op!=='inspectRehearsal')rehearsalUnsaved.changed({command:'step'},result);return result;});
  }
  handle('listCases', () => caseLibrary.list());
  handle('caseLibraryInfo', () => caseLibrary.info());
  handle('chooseCaseLibrary', args => {
    plainArgs(args??{},[]);
    return caseLibrary.choose(()=>dialog.showOpenDialog(window,{title:'Choose case library',properties:['openDirectory'],...(caseLibrary.info().folder?{defaultPath:caseLibrary.info().folder}:{})}));
  });
  handle('openListedCase', async id => openSaved(await caseLibrary.resolve(id)));
  handle('startupCase', async () => {
    if (frozenStateDir) return frozenStartup ??= openSaved(startupCasePath());
    if (startupConsumed) return null;
    startupConsumed = true;
    const casePath = startupCasePath();
    if (casePath) return openSaved(path.resolve(casePath));
    if (process.argv.includes('--demo')) return engine.request('createSyntheticCase');
    const cases = await caseLibrary.list();
    if (!cases.length) return null;
    return openSaved(await caseLibrary.resolve(cases[0].id));
  });
  handle('publicContactFamilyAvailability',async args=>checkedFamilyAvailability(await engine.request('publicContactFamilyAvailability',familyAvailabilityRequest(args),30000)));
  handle('executePublicContactFamilyEpisode',async args=>{const catalog=structuredClone(engine.contactFamilyAvailability);const request=familyRequest(args,catalog);return validateFamilyResult(await engine.request('executePublicContactFamilyEpisode',request,30000),request,catalog);});
  handle('executePublicSurfaceContactEpisode', async args => { const request=contactRequest(args); return validateContactResult(await engine.request('executePublicSurfaceContactEpisode',request,30000),request); });
  handle('inspectDevelopmentEpisodeComparison', async args => { const request=comparisonRequest(args); return validateComparisonResult(await engine.request('inspectDevelopmentEpisodeComparison',request,30000),request); });
  handle('executeDevelopmentEpisode', args => engine.request('executeDevelopmentEpisode', episodeRequest(args), 30000));
  handle('executePersistentPassiveEpisode', args => engine.request('executePersistentPassiveEpisode', persistentPassiveRequest(args), 30000));
  handle('evaluateDevelopmentEpisodeVascular', async args => { const request=vascularRequest(args); return validateVascularResult(await engine.request('evaluateDevelopmentEpisodeVascular',request),request); });
  handle('createSyntheticCase', async () => await allowNavigation()?engine.request('createSyntheticCase'):null);
  handle('openCase', async () => {
    const selected = await pick('Open a saved research case', ['ressectionlab', 'rslab']);
    return selected ? openSaved(selected) : null;
  });
  handle('importNifti', async () => {
    if (!await allowNavigation()) return null;
    const structuralPath = await pick('Select the structural MRI', ['nii', 'gz']);
    if (!structuralPath) return null;
    const tumorMaskPath = await pick('Select the tumor segmentation (Cancel to import MRI only)', ['nii', 'gz']);
    const result = await engine.request('importNifti', { structuralPath, ...(tumorMaskPath ? { tumorMaskPath } : {}) });
    currentCasePath = null;
    return result;
  });
  handle('importDiagnosticLayer', args => importDiagnosticLayer(args, { pick, request: (...requestArgs) => engine.request(...requestArgs) }));
  handle('importDisplaySeries', args => importDisplaySeries(args, { pick, request: (...requestArgs) => engine.request(...requestArgs) }));
  // Older clients receive the policy refusal without asking the user to select files.
  handle('importStructuralEvidence', args => engine.request('importStructuralEvidence', plainArgs(args, ['caseHash', 'variant'])));
  handle('saveCase', args => episodeIpc.withStopped('Save workspace.',async()=>{
    plainArgs(args, ['caseHash', 'workspace']);
    const practiceName=unsavedPracticeNames.get(args.caseHash);
    const selected = await dialog.showSaveDialog(window, { title: practiceName?'Save practice episode':'Save anatomy workspace', defaultPath: practiceName || casePaths.get(args.caseHash) || currentCaseName+'.ressectionlab', filters: [{ name: 'RessectionLab case', extensions: ['ressectionlab'] }] });
    if (selected.canceled || !selected.filePath) return null;
    const result = await engine.request('saveCase', { ...args, path: selected.filePath, overwrite: true });
    currentCasePath = selected.filePath;
    casePaths.set(args.caseHash,selected.filePath);
    unsavedPracticeNames.delete(args.caseHash);
    rehearsalUnsaved.saved();
    await caseLibrary.remember(selected.filePath);
    return result;
  }));
  handle('generateRoutes', args => engine.request('generateRoutes', plainArgs(args, ['caseHash', 'toolIds', 'allowEstimatedSupport', 'config'])));
  handle('generateNativeRoutes', args => engine.request('generateNativeRoutes', plainArgs(args, ['caseHash'])));
  handle('inspectRefinement', args => engine.request('inspectRefinement', plainArgs(args, ['caseHash', 'routeId'])));
  handle('inspectAxisPlanning', args => inspectAxisPlanning(args, { request: (...requestArgs) => engine.request(...requestArgs) }));
  handle('inspectObservedLandmarkUpdate', async args => {
    const request = observedRequest(args);
    const result = await engine.request('inspectObservedLandmarkUpdate', request);
    return validateObservedResult(result, request);
  });
  handle('inspectEvidence', args => engine.request('inspectEvidence', plainArgs(args, ['caseHash'])));
  // Read-only display surfaces beside the opened case file; the renderer never names a path.
  // The engine checks the asset (case, host, grid, every array digest) and keeps its
  // transfer files until the next case install; the renderer reads each array as a
  // transfer asset, whose bytes the asset registry checks against the engine's digest.
  handle('operativeSourceSurfaces', async args => {
    args=plainArgs(args, ['caseHash','rebuild']);
    const casePath=casePaths.get(args.caseHash)??currentCasePath;
    const rebuild=args.rebuild===true;
    return engine.request('operativeSourceSurfaces', {caseHash:args.caseHash,...(rebuild?{rebuild}:{}),
      ...(casePath&&path.isAbsolute(casePath)?{casePath}:{})}, rebuild?1800000:120000);
  });
  handle('trainPatient', args => engine.request('trainPatient', plainArgs(args, ['caseHash', 'budgetSeconds', 'seed', 'routeId', 'resumeRunId']), 300000));
  handle('listRuns', args => engine.request('listRuns', plainArgs(args, ['caseHash'])));
  handle('replayTraining', args => engine.request('replayTraining', plainArgs(args, ['caseHash', 'runId', 'step'])));
  handle('exportCandidate', args => engine.request('exportCandidate', plainArgs(args, ['caseHash', 'runId'])));
  handle('cancel', requestId => {
    if (typeof requestId !== 'string' || requestId.length > 128) throw new Error('Invalid request identifier');
    return engine.request('cancel', { requestId });
  });
  handle('readAsset', assetId => engine.assets.read(assetId));
}

async function createWindow() {
  const secondary=secondaryDisplayOnly&&!automationHidden?secondaryWindowOptions(screen.getAllDisplays(),screen.getPrimaryDisplay().id):null;
  secondaryDisplayId=secondary?.displayId;
  const devUrl = !app.isPackaged && process.env.RESSECTIONLAB_DEV_URL;
  if (devUrl && devUrl !== 'http://127.0.0.1:5173/') throw new Error('Development preview must use the configured local address');
  allowedUrl = devUrl || pathToFileURL(path.join(__dirname, '../dist/index.html')).href;
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  session.defaultSession.setPermissionCheckHandler(() => false);
  session.defaultSession.webRequest.onHeadersReceived((details, callback) => callback({ responseHeaders: {
    ...details.responseHeaders,
    'Content-Security-Policy': ["default-src 'self'; script-src 'self'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'" + (devUrl ? ' ws://127.0.0.1:5173' : '') + "; object-src 'none'; base-uri 'none'; frame-src 'none'"],
  } }));
  const additionalArguments=[];
  if (automationHidden) additionalArguments.push('--rl-hidden-automation');
  if(engine?.streamAvailable)additionalArguments.push('--rl-episode-stream');
  const handsLaunch = process.argv.includes('--hands');
  if (handsLaunch) additionalArguments.push('--rl-hands');
  if (handsLaunch || process.argv.includes('--sandbox'))additionalArguments.push('--rl-sandbox');
  const handSources = process.argv.includes('--hand-sources');
  if (handSources) {
    if ((!handsLaunch && !process.argv.includes('--sandbox')) || frozenStateDir || devUrl || !cliValue('--hand-sources'))
      throw Error('Local hand sources require a Sandbox launch and a new socket directory');
    additionalArguments.push('--rl-hand-sources');
  }
  if(frozenManifest)additionalArguments.push('--rl-frozen-state='+encodeURIComponent(JSON.stringify({
    label:frozenManifest.label,position:frozenManifest.position,stateId:frozenManifest.stateId})));
  window = new BrowserWindow({ width: 1460, height: 980, minWidth: 1050, minHeight: 720, ...secondary?.options, title: 'RessectionLab', backgroundColor: '#080909', show: false,
    webPreferences: { preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true, allowRunningInsecureContent: false, devTools: !app.isPackaged,
      additionalArguments },
  });
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  const owner=window.webContents;
  const disconnect=reason=>void episodeIpc.disconnect(owner,reason).catch(error=>log(String(error)));
  owner.on('did-start-navigation',(details,_url,isInPlace,isMainFrame)=>{
    if((details.isMainFrame??isMainFrame)&&!(details.isSameDocument??isInPlace))disconnect('The rehearsal window navigated.');
  });
  owner.on('destroyed',()=>disconnect('The rehearsal window closed.'));
  if (frozenStateDir) window.webContents.on('did-start-loading', () => { frozenStartup = undefined; });
  window.webContents.on('will-navigate', event => event.preventDefault());
  window.webContents.on('will-attach-webview', event => event.preventDefault());
  window.webContents.on('console-message', (_event, details) => { if (details.level === 'error' || details.level === 'warning') log(`Renderer ${details.level}: ${details.message}`); });
  owner.on('render-process-gone', (_event, details) => {log(`Renderer stopped: ${details.reason}`);disconnect('The rehearsal renderer stopped.');});
  const menuAction = action => { if (window && !window.isDestroyed()) window.webContents.send('research:event', {event: 'menuAction', action}); };
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { role: 'appMenu' },
    { label: 'File', submenu: [
      { label: 'Open Case…', accelerator: 'CmdOrCtrl+O', click: () => menuAction('openCase') },
      { label: 'Save Workspace…', accelerator: 'CmdOrCtrl+S', click: () => menuAction('saveCase') },
      { type: 'separator' }, { role: 'close' },
    ] }, { role: 'editMenu' }, { role: 'viewMenu' }, { role: 'windowMenu' },
  ]));
  const secondaryAvailable=()=>!secondaryDisplayOnly||isSecondaryDisplayConnected(screen.getAllDisplays(),screen.getPrimaryDisplay().id,secondaryDisplayId);
  const guardSecondaryDisplay=()=>{
    if(secondaryDisplayOnly&&!secondaryAvailable()){
      secondaryDisplayUnavailable=true;window?.hide();log('Secondary display unavailable. Window hidden; restart with a connected secondary display to continue.');
    }
  };
  if(secondaryDisplayOnly){screen.on('display-removed',guardSecondaryDisplay);screen.on('display-metrics-changed',guardSecondaryDisplay);}
  window.once('ready-to-show', () => {if(!automationHidden&&secondaryAvailable()&&!secondaryDisplayUnavailable){if(secondaryDisplayOnly)window.showInactive();else window.show();}});
  const closingWindow=window;
  let closePending=false,closeAllowed=false;
  window.on('close', event=>{
    if(quitting||closeAllowed||!episodeIpc.running&&!rehearsalUnsaved.dirty)return;
    event.preventDefault();
    if(closePending)return;
    closePending=true;
    void allowNavigation().then(async allowed=>{
      if(allowed)await module.exports.finishHandsMeter?.(closingWindow.webContents).catch(e=>log(String(e)));
      if(allowed&&!closingWindow.isDestroyed()){closeAllowed=true;rehearsalUnsaved.saved();closingWindow.close();}
    }).catch(error=>log(String(error))).finally(()=>{closePending=false;});
  });
  window.on('closed', () => {void replayRecorder.clear().catch(error=>log(String(error)));screen.removeListener('display-removed',guardSecondaryDisplay);screen.removeListener('display-metrics-changed',guardSecondaryDisplay);window = undefined;});
  await window.loadURL(allowedUrl);
  if (handSources && !closingWindow.isDestroyed()) {
    const directory = cliValue('--hand-sources');
    await require('./sandbox-hand-sources.cjs').bindHandSources({
      directory, window:closingWindow, ipcMain, allowedUrl, automationHidden,
    });
    log('Listening for left and right hand samples in ' + directory);
  }
}

const ownsAppInstance = app.requestSingleInstanceLock();
if (!ownsAppInstance) app.quit();
app.on('open-file',(event,filename)=>{event.preventDefault();pendingOpenPath=filename;if(window&&!window.isDestroyed())window.webContents.send('research:event',{event:'menuAction',action:'openCase'});});
app.on('second-instance', (_event,argv) => {
  if(automationHidden){log('Hidden automation instance remains hidden.');return;}
  if(argv.includes('--secondary-display')&&!secondaryDisplayOnly){log('Refused secondary-display request for an existing unrestricted window. Close the existing app and relaunch with --secondary-display.');return;}
  if(secondaryDisplayOnly&&(secondaryDisplayUnavailable||!isSecondaryDisplayConnected(screen.getAllDisplays(),screen.getPrimaryDisplay().id,secondaryDisplayId))){window?.hide();log('Secondary display unavailable; ignored second-instance request.');return;}
  const index=argv.findIndex(a=>a==='--case'||a==='--anatomy');
  const filename=index>=0?argv[index+1]:argv.find(a=>/\.(ressectionlab|rslab)$/.test(a)||nativeManifest(a)||a.endsWith('.rsworkspace'));
  if(filename){pendingOpenPath=path.resolve(filename);if(window&&!window.isDestroyed())window.webContents.send('research:event',{event:'menuAction',action:'openCase'});}

  if (window && !window.isDestroyed()) { if(secondaryDisplayOnly){window.showInactive();}else{if (window.isMinimized()) window.restore(); window.show(); window.focus();} }
});
if (ownsAppInstance) app.whenReady().then(async () => { log = createLogger(app.getPath('logs')); log(`Starting ${app.getVersion()} (${app.isPackaged ? 'packaged' : 'development'})`); await startEngine(); bindOperations(); await createWindow(); }).catch(error => {
  if(!secondaryDisplayOnly&&!automationHidden)dialog.showErrorBox('RessectionLab could not start', error.message); log(error.stack); app.quit();
});
app.on('window-all-closed', () => app.quit());
let quitPending=false;
app.on('before-quit', event => {
  if(quitting||!engine)return;
  event.preventDefault();
  if(quitPending)return;
  quitPending=true;
  void allowNavigation().then(async allowed=>{
    if(allowed&&window)await module.exports.finishHandsMeter?.(window.webContents).catch(e=>log(String(e)));
    if(allowed){quitting=true;frozenCusaAbort?.abort();void engine.stop().finally(()=>app.quit());}
  }).catch(error=>log(String(error))).finally(()=>{quitPending=false;});
});

// Development session meters can account for the bridge without exposing process IDs to the page.
if (!app.isPackaged && typeof module !== 'undefined' && process.env.RESECTIONLAB_HANDS_TIMING === '1') {
  module.exports.sidecarPids = () => [
    engine, engine?.ordinary, engine?.consumer, engine?.producer,
  ].flatMap(worker => worker?.child?.pid && worker.child.exitCode === null ? [worker.child.pid] : []);
}
