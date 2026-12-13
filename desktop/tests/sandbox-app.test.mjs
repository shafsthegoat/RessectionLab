// The Sandbox routing in App.tsx and the main process, read from the production sources: the rail item, the flag (not a
// new tab), what the Sandbox hides from the header, what keeps its session across tabs, and the unsaved-workspace rule.
import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
const read=file=>readFileSync(new URL(file,import.meta.url),'utf8');
const app=read('../src/App.tsx'),main=read('../electron/main.cjs'),preload=read('../electron/preload.cjs');

test('Sandbox is a mode of the Rehearse tab, not a new tab value',()=>{
  assert.match(app,/useState<"cases"\|"data"\|"anatomy"\|"rehearsal"\|"research">/);
  assert.match(app,/const \[sandbox,setSandbox\]=useState\(false\)/);
  assert.match(app,/const activeTab = libraryOpen \? 'cases' : sandboxShowing \? 'sandbox' : workbenchTab;/);
  assert.match(app,/const sandboxShowing = sandbox && workbenchTab === 'rehearsal';/);
});

test('the rail has Sandbox directly under Rehearse with the same visibility rule',()=>{
  const rail=app.slice(app.indexOf("...(!native.binding?.readOnlyStudy ? [{id: 'rehearsal' as const"),app.indexOf("] as const).map(item =>"));
  const rehearse=rail.indexOf("id: 'rehearsal'"),sandbox=rail.indexOf("id: 'sandbox'");
  assert.ok(rehearse>=0&&sandbox>rehearse,'Sandbox follows Rehearse');
  assert.equal(rail.match(/readOnlyStudy/g).length,1,'one condition covers both');
  assert.match(rail,/label: 'Sandbox'/);
  assert.match(app,/if \(item\.id === 'sandbox'\) \{ void enterSandbox\(\); return; \}/);
});

test('Rehearse asks to end a Sandbox session first and keeps none of its state',()=>{
  assert.match(app,/setWorkbenchTab\('rehearsal'\); setCasePanel\(true\); setEndSandboxAsk\(true\); return;/);
  assert.match(app,/End Sandbox and open Rehearse/);
  const end=app.slice(app.indexOf('async function endSandboxForRehearse'));
  assert.ok(end.indexOf('surgical.sandbox.end()')>0&&end.indexOf('surgical.sandbox.end()')<end.indexOf('setSandbox(false)'),'the baseline returns before the flag drops');
});

test('Save and Add data are hidden in the Sandbox; the session is held across tabs',()=>{
  assert.match(app,/\{!sandboxShowing&&<button\s+className="header-button"\s+onClick=\{addData\}/);
  assert.match(app,/\{hasStudy && !sandboxShowing && <button\s+className="header-button save-button"/);
  assert.match(app,/!!sandboxSource \|\| \(workbenchTab === "rehearsal" && rehearsalModel==='standard'/,'the hook stays enabled while another tab shows');
  assert.match(app,/sandbox \? \(workbenchTab === "rehearsal" \? 'visible' : 'away'\) : false, openingPlan\);/);
  assert.match(app,/useEffect\(\(\)=>\{if\(sandbox&&workbenchTab!=="rehearsal"\)leaveSandbox\(\);\},\[sandbox,workbenchTab\]\);/,'leaving the tab pauses');
  assert.match(app,/caseData=\{linkedOperative\?native\.volume:sandboxAway\?displayedCase:/,'another tab never draws the Sandbox state');
});

test('a prepared start passed at launch lands in the Sandbox; the flag reaches the renderer from the main process',()=>{
  assert.match(main,/process\.argv\.includes\('--sandbox'\)\)additionalArguments\.push\('--rl-sandbox'\)/);
  assert.match(preload,/sandboxLaunch: typeof process !== 'undefined' && !!process\.argv\?\.includes\('--rl-sandbox'\)/);
  assert.match(app,/sandboxLaunch\.current&&isSandboxStart\(source\.metadata\)/);
});

test('the main process keeps Sandbox work out of the unsaved-workspace prompts and lets the retained baseline through',()=>{
  assert.match(main,/handle\('setSandboxActive', args=>\{if\(typeof args!=='boolean'\)throw new Error\('Invalid Sandbox state'\);rehearsalUnsaved\.suspended=args;return true;\}\);/);
  assert.match(main,/handle\('sandboxReopen'/);
  assert.match(main,/'steppingRevision','retainBaseline','worldClockHz'/);
  assert.match(preload,/setSandboxActive: active => ipcRenderer\.invoke\('research:setSandboxActive', active\)/);
});

test('the Sandbox panel is the Rehearse panel with a flag: one controller, one episode, one steering component',()=>{
  const panel=read('../src/SurgicalPanel.tsx'),controls=read('../src/SandboxControls.tsx'),hook=read('../src/use-surgical.ts');
  assert.match(panel,/if\(sandbox\)\{/);
  assert.match(controls,/<LiveManipulation key=\{c\.slot\+':'\+\(view\.slots\[c\.slot\]\?\.instrument\?\?''\)\} c=\{c\} blocked=\{blocked\} params=\{params\} armed=\{steering\}\/>/);
  assert.equal((hook.match(/new EpisodeRun\(/g)??[]).length,1,'no second episode controller');
  assert.match(hook,/if\(current\.current\.sandbox!==false\)void openForSandbox\(\);/);
  assert.match(hook,/run\('resumeSavedState',\{retainBaseline:true\}\)/);
});

test('entering the Sandbox from Rehearse asks in the app only for the user\'s own unsaved steps, never silently cancels',()=>{
  // Rule 2/3: the question is asked before the Sandbox begins, from the main process's unsaved state; Keep changes nothing.
  const enter=app.slice(app.indexOf('async function enterSandbox'),app.indexOf('async function restartSandboxEngine'));
  assert.match(enter,/!discardUnsaved && surgical\.sandbox\.practiceResumed\(\) && payload && api\?\.sandboxReopen && await api\.rehearsalUnsaved\?\.\(\)/);
  assert.ok(enter.indexOf('setDiscardRehearsalAsk(true)')<enter.indexOf('surgical.sandbox.begin()'),'asked before anything changes');
  assert.match(app,/Opening the Sandbox returns this field to its prepared start\. Your unsaved rehearsal steps will be discarded\./);
  assert.match(app,/Discard and open Sandbox/);assert.match(app,/Keep rehearsing/);
  assert.match(app,/sandboxReopen\(\{caseHash: payload\.caseHash, \.\.\.\(discardUnsaved \? \{discardUnsaved: true\} : \{\}\)\}\)/);
  // The main process: the Discard choice skips the native dialog; the automatic resume is not a change.
  assert.match(main,/handle\('rehearsalUnsaved', \(\)=>rehearsalUnsaved\.dirty\)/);
  assert.match(main,/if\(args\.discardUnsaved===true\)\{await episodeIpc\.withStopped\('Workspace navigation\.',async\(\)=>\{rehearsalUnsaved\.saved\(\);\}\);\}\s*else if\(!await allowNavigation\(\)\)return null;/);
  assert.match(preload,/rehearsalUnsaved: \(\) => ipcRenderer\.invoke\('research:rehearsalUnsaved'\)/);
  assert.match(read('../electron/rehearsal-unsaved.cjs'),/'inspect','resumeSavedState','preview'/);
});

test('an intact start is a Sandbox start everywhere a prepared one is, and the world switch ends the session before it loads the sibling',()=>{
  assert.doesNotMatch(app,/stage==='prepared_exposure_assumed'/,'no stage is spelled out in the app: isSandboxStart owns it');
  assert.match(app,/isSandboxStart\(payload\.metadata\)\);\n  const native=/,'the Rehearse route recognises both');
  const sw=app.slice(app.indexOf('async function switchSandboxWorld'),app.indexOf('/** Retry after the research engine stopped'));
  assert.ok(sw.indexOf('surgical.sandbox.end()')>0&&sw.indexOf('surgical.sandbox.end()')<sw.indexOf('api.sandboxSwitchWorld('),'the lifecycle owner ends the session first');
  assert.match(sw,/keepSandboxOnInstall\.current = true/,'the Sandbox survives the case change');
  assert.match(sw,/await reopenForSandbox\(\)/,'a failed switch reopens the world in hand');
  assert.match(app,/!keepNativeStudy&&!keepSandboxOnInstall\.current&&source\.caseHash!==activeCaseHash\.current\)setSandbox\(false\)/);
  const enter=app.slice(app.indexOf('async function enterSandbox'),app.indexOf('/** Switch to the other world'));
  assert.match(enter,/sandboxEntryWorld\(worldInfo\?\.current \?\? null, worldInfo\?\.siblings \?\? \[\]\)/,'entering opens the intact world when one exists');
  assert.match(main,/handle\('sandboxWorlds'/);assert.match(main,/handle\('sandboxSwitchWorld'/);
  assert.match(preload,/sandboxWorlds: args => ipcRenderer\.invoke\('research:sandboxWorlds', args\)/);
  assert.match(app,/start=\{startInfo\} world=\{sandbox&&startInfo/);
});

test('a Sandbox opened while Rehearse is still resuming the field reopens it with its start retained',()=>{
  const hook=readFileSync(new URL('../src/use-surgical.ts',import.meta.url),'utf8');
  assert.match(hook,/preparedSource\.current===current\.current\.source\|\|plainResume\.current===current\.current\.source\)&&!baseline\.current/);
  assert.match(hook,/plainResume\.current=source;void run\('resumeSavedState'\)/);
});
