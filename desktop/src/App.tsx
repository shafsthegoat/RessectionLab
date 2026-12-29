import {RecordedStrategyComparison} from './RecordedStrategyComparison';
import {NativeApproachPanel} from './NativeApproachPanel';
import {NativeRehearsalPlan,useNativeRehearsalPlan} from './NativeRehearsalPlan';
import {NativeVesselFieldDialog, NativeWallSourceDialog} from './NativeWallSourceDialog';
import {useSurgical} from "./use-surgical";
import {isSandboxStart,preparedFieldNotice,startEditsOf,retryAfterEngineExit,sandboxEntryWorld,sandboxStartInfo,sandboxWorld,sandboxWorldOptions} from "./sandbox";
import type {SandboxWorldId} from "./sandbox";
import {scalpOverviewSettings} from "./SurgeonViewControls";
import {chosenFieldDisplay,scanCentre,useFieldDisplay} from "./field-display";
import {caseImageEvidence,caseLayerEvidence,conditionalRehearsalNotice} from './data-case-evidence';
import {SurgicalPanel} from "./SurgicalPanel";
import {EnvironmentPreparationPanel} from './EnvironmentPreparationPanel';
import {OperativeSteps} from './OperativeSteps';
import {EngineStudyReference} from './EngineStudyReference';
import {recordedMicroscope,recordingMatchesStudy,recordingSelectionKey} from './study-engine-presentation';
import type {VerifiedStudyReplay} from './types';
import {operativeRouteIssue} from './operative-field';
import {savedPracticeEpisode} from './practice-input';
import {defaultSurgeonView} from './viewer/microscope';
import {regionProvenance} from './viewer/operativeProvenance';
import {rehearsalPresentation,initialRehearsalPresentation} from './rehearsal-presentation';
import {operativeFieldFrame} from './full-case-presentation';
import {SurgicalCloseViewControls} from './SurgicalCloseViewControls';
import {SurgeonViewControls,inspectionNotice} from './SurgeonViewControls';
import {hasSavedFullCaseBranch} from './full-case-workspace';
import {useRehearsal} from "./use-rehearsal";
import {RehearsalPanel} from "./RehearsalPanel";
import type {RehearsalApi} from "./rehearsal-types";
import {alignmentBannerWarning,scanLabel,vesselDerivedParent,withVesselDerivedSettings,withoutVesselDerivedSettings,withVesselReviewVisibility} from './native-study-state';
import {useNativeWorkspace} from './use-native-workspace';
import {NativeSidebar,NativeCorrectionBar,NativeResearch} from './NativeWorkspacePanels';
import {isNativeBinding} from './native-anatomy-data';
import type {NativeAnatomyApi,NativeVesselFieldRequest} from './native-anatomy-data';
import {useDiagnosticLayer} from "./use-diagnostic-layer";
import { ImagingWorkspacePanel } from "./ImagingWorkspacePanel";
import { useWorkspaceImaging } from "./use-workspace-imaging";
import { workspaceDisplay, displaySeriesLabel } from "./workspace-imaging-data";
import { hydrateWorkspace } from "./workspace-session";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import * as Tabs from "@radix-ui/react-tabs";
import {
  ArrowDownToLine,
  ArrowUpFromLine,
  Check,
  ChevronDown,
  ChevronRight,
  CircleDot,
  Files,
  FolderPlus,
  PanelLeftOpen,
  Orbit,
  Expand,
  FlaskConical,
  Focus,
  FolderOpen,
  Info,
  Layers3,
  LoaderCircle,
  PanelLeftClose,
  Scan,
  ShieldCheck,
  SlidersHorizontal,
  Shapes,
  Sparkles,
  Target,
  Waypoints,
  X,
} from "lucide-react";
import {
  annotationCenter,
  initialCursor,
  readableName,
  rasPoint,
} from "./case-data";
import { AnnotationCenterButton } from "./AnnotationCenterButton";
import { WorkspaceBreadcrumb } from "./WorkspaceBreadcrumb";
import { readOnlyPreview } from "./preview-api";
import {useEpisodeComparison} from "./use-episode-comparison";
import {requirePersistableEpisode} from "./episode-comparison-data";
import {ContactFamilyPanel} from "./ContactFamilyPanel";
import {hydrateContactFamilyEpisode} from "./contact-family-data";
import type {ContactFamilyView} from "./contact-family-data";
import type {ContactFamilyAvailability,ContactFamilyRequest} from "./contact-family-types";
import {PublicContactPanel} from "./PublicContactPanel";
import {hydratePublicContactEpisode,requirePersistableContact,contactGoalMarker} from "./public-contact-data";
import type {PublicContactView} from "./public-contact-data";
import type {ContactGoalId,ContactSelector} from "./public-contact-types";
import { EpisodePanel } from "./EpisodePanel";
import { hydrateDevelopmentEpisode } from "./episode-data";
import {hydratePersistentPassiveEpisode} from './persistent-passive-view';
import type {PersistentPassiveView} from './persistent-passive-view';
import {PassiveEpisodePanel} from './PassiveEpisodePanel';
import type { EpisodeView } from "./episode-data";
import type { DevelopmentEpisodeRequest } from "./episode-types";
import { RefinementPanel } from "./RefinementPanel";
import { hydratePriorProposal } from "./prior-data";
import { PriorInventory, PriorProvenance } from "./PriorInventory";
import { hydrateStructuralProposal } from "./structural-proposal-data";
import { isOperationCancelled, operationMessage } from "./operation-feedback";
import { routeComparisonPrompt } from "./route-comparison-prompt";
import { StructuralEvidenceInventory } from "./StructuralEvidenceInventory";
import { StructuralImportDialog } from "./StructuralImportDialog";
import { researchSupportGate } from "./case-support";
import { selectComparisonRoutes } from "./route-selection";
import type { SelectedRoute } from "./route-selection";
import type {
  BridgeEvent,
  CasePayload,
  CaseLibraryFolder,
  CertifiedReplay,
  ResectionApi,
  RouteCandidate,
  StructuralProposalView,
  PriorLayerView,
  SearchResult,
  Vec3,
  ViewerCase,
} from "./types";
import { ViewerWorkspace } from "./viewer/ViewerWorkspace";
import { AnatomyPanel } from "./AnatomyPanel";
import { CaseLibraryPanel, WorkbenchDataPanel, anatomyDescription } from "./WorkbenchPanels";
import type { LibraryCase, AnatomyRecord } from "./WorkbenchPanels";
import type { ViewerWorkspaceSettings } from "./viewer/workspaceSettings";
import "./workbench.css";

interface Operation {
  id: string;
  op: string;
  message: string;
  fraction: number;
}
const categoryLabels = {
  pareto: "Retained alternatives",
  dominated: "Dominated alternatives",
  rejected: "Rejected candidates",
};
const mL = (value: number | null | undefined) =>
  value == null ? "Unassessed" : `${(value / 1000).toFixed(3)} mL`;
const millimeters = (value: number | null | undefined) =>
  value == null ? "Unassessed" : `${value.toFixed(1)} mm`;

function routeName(route: RouteCandidate, all: RouteCandidate[]): string {
  const ordinal =
    all.findIndex((candidate) => candidate.route_id === route.route_id) + 1;
  const tool = route.tool_id.replace(/^generic_/, "").replace(/_/g, " ");
  return `Route ${String(ordinal).padStart(2, "0")} · ${tool.charAt(0).toUpperCase() + tool.slice(1)}`;
}

function Logo() {
  return (
    <span className="brand-symbol" aria-hidden="true">
      <i />
      <i />
      <i />
    </span>
  );
}

function EvidenceDrawer({
  caseData,
  routes,
  canImport,
  onImport,
  priorView,
}: {
  priorView: PriorLayerView | null;
  caseData: CasePayload | null;
  routes: RouteCandidate[];
  canImport: boolean;
  onImport: (variant: "main" | "nocsf") => Promise<void>;
}) {
  const [advanced, setAdvanced] = useState(false);
  const collection = (caseData?.metadata.source_collection ?? {}) as Record<
    string,
    unknown
  >;
  return (
    <Dialog.Root>
      <Dialog.Trigger asChild>
        <button className="quiet-button inspector-trigger" disabled={!caseData}>
          <Info size={14} /> Inspect evidence <ChevronRight size={14} />
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="dialog-overlay" />
        <Dialog.Content className="evidence-drawer">
          <div className="drawer-heading">
            <span className="eyebrow">CASE RECORD</span>
            <Dialog.Close
              className="icon-button"
              aria-label="Close evidence inspector"
            >
              <X size={18} />
            </Dialog.Close>
          </div>
          <Dialog.Title>Evidence & assumptions</Dialog.Title>
          <Dialog.Description>
            Review the source, physical coordinate frame and unresolved inputs
            behind this workspace.
          </Dialog.Description>
          {caseData && (
            <>
              <section className="record-section">
                <h3>Source identity</h3>
                <dl>
                  <dt>Case</dt>
                  <dd>{caseData.caseId}</dd>
                  <dt>Collection</dt>
                  <dd>
                    {String(
                      collection.name ??
                        collection.accession ??
                        (caseData.metadata.is_synthetic
                          ? "Synthetic geometry fixture"
                          : "Imported source"),
                    )}
                  </dd>
                  <dt>Source equivalence</dt>
                  <dd>
                    {String(
                      caseData.metadata.primary_source_equivalence ??
                        "See source record",
                    )}
                  </dd>
                  <dt>Annotation</dt>
                  <dd>
                    {String(
                      caseData.metadata.annotation_review ?? "Review pending",
                    )}
                  </dd>
                </dl>
              </section>
              <StructuralImportDialog
                disabled={!canImport}
                onImport={onImport}
              />
              <section className="record-section">
                <h3>Physical frame</h3>
                <dl>
                  <dt>Convention</dt>
                  <dd>{caseData.frame} · millimeters</dd>
                  <dt>Source grid</dt>
                  <dd>{caseData.shape.join(" × ")}</dd>
                  <dt>Voxel spacing</dt>
                  <dd>
                    {caseData.spacingMm
                      .map((value) => value.toFixed(2))
                      .join(" × ")}{" "}
                    mm
                  </dd>
                </dl>
                <div className="affine-label">Voxel → source world</div>
                <div className="affine-matrix">
                  {caseData.affine.map((row, index) => (
                    <div key={index}>
                      {row.map((value, column) => (
                        <span key={column}>{value.toFixed(2)}</span>
                      ))}
                    </div>
                  ))}
                </div>
              </section>
              {!!caseData.sourceRefs?.length && (
                <section className="record-section">
                  <h3>Recorded source inputs</h3>
                  <div className="source-inputs">
                    {caseData.sourceRefs.map((source) => (
                      <div key={source.source_id}>
                        <strong>{readableName(source.source_id)}</strong>
                        <span>{source.uri.split("/").pop() ?? source.uri}</span>
                        <small>
                          {source.license ?? "License not recorded"} ·{" "}
                          {source.provenance ?? "Provenance unassessed"}
                        </small>
                        {source.sha256 && (
                          <code title={source.sha256}>
                            SHA256 {source.sha256.slice(0, 16)}…
                          </code>
                        )}
                      </div>
                    ))}
                  </div>
                </section>
              )}
              {caseData.metadata.fractional_annotation != null && (
                <section className="record-section">
                  <h3>Annotation derivation</h3>
                  <p className="structural-method">
                    The binary target is derived from the creator-supplied
                    fractional annotation using an explicit research threshold.
                    The source intensities are not calibrated probabilities.
                  </p>
                  <dl>
                    <dt>Threshold</dt>
                    <dd>
                      {String(
                        (
                          caseData.metadata.fractional_annotation as Record<
                            string,
                            unknown
                          >
                        ).threshold ?? "unrecorded",
                      )}
                    </dd>
                    <dt>Review</dt>
                    <dd>
                      {String(
                        caseData.metadata.annotation_review ?? "unassessed",
                      )}
                    </dd>
                  </dl>
                </section>
              )}
              <StructuralEvidenceInventory
                detailed
                evidence={caseData.structuralEvidence ?? []}
              />
              {priorView && <PriorProvenance proposal={priorView.proposal} />}
              <section className="record-section">
                <h3>Unresolved inputs</h3>
                <ul className="unknown-list">
                  {caseData.unknowns.map((item) => (
                    <li key={item}>
                      <span className="unknown-dot" />
                      {readableName(item)}
                    </li>
                  ))}
                </ul>
              </section>
              <button
                className="quiet-button advanced-toggle"
                onClick={() => setAdvanced(!advanced)}
                aria-expanded={advanced}
              >
                <ChevronDown size={14} className={advanced ? "rotated" : ""} />{" "}
                Advanced audit record
              </button>
              {advanced && (
                <pre className="audit-json">
                  {JSON.stringify(
                    { case: caseData, selectedRoutes: routes },
                    null,
                    2,
                  )}
                </pre>
              )}
            </>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function RouteSelectionControls({
  routes,
  available,
  category,
  routeA,
  routeB,
  onCategory,
  onRoute,
}: {
  routes: RouteCandidate[];
  available: RouteCandidate[];
  category: keyof typeof categoryLabels;
  routeA: string;
  routeB: string;
  onCategory: (category: keyof typeof categoryLabels) => void;
  onRoute: (letter: "A" | "B", routeId: string) => void;
}) {
  if (!routes.length) return null;
  return (
    <>
      <div className="category-row">
        <div className="select-wrap category-select">
          <select
            aria-label="Candidate category"
            value={category}
            onChange={(event) =>
              onCategory(event.target.value as typeof category)
            }
          >
            {Object.entries(categoryLabels).map(([key, value]) => (
              <option value={key} key={key}>
                {value}
              </option>
            ))}
          </select>
          <ChevronDown size={12} />
        </div>
        <span className="count-pill">{available.length}</span>
      </div>
      <div className="route-selectors">
        {(["A", "B"] as const).map((letter) => (
          <label className="route-selector" key={letter}>
            <span
              className={`route-letter ${letter === "A" ? "route-a" : "route-b"}`}
            >
              {letter}
            </span>
            <div className="select-wrap">
              <select
                aria-label={
                  letter === "A" ? "Primary route A" : "Comparison route B"
                }
                value={letter === "A" ? routeA : routeB}
                onChange={(event) => onRoute(letter, event.target.value)}
                disabled={!available.length}
              >
                <option value="">
                  {letter === "A" ? "Select a route" : "Add a comparison"}
                </option>
                {available.map((route) => (
                  <option value={route.route_id} key={route.route_id}>
                    {routeName(route, routes)}
                  </option>
                ))}
              </select>
              <ChevronDown size={12} />
            </div>
          </label>
        ))}
      </div>
    </>
  );
}

export function RouteComparison({
  selected,
  all,
  emptyPrompt,
  onFailure,
}: {
  selected: SelectedRoute[];
  all: RouteCandidate[];
  emptyPrompt: ReturnType<typeof routeComparisonPrompt>;
  onFailure: (point: Vec3) => void;
}) {
  if (!selected.length)
    return (
      <div className="empty-comparison">
        <Waypoints size={28} strokeWidth={1.1} />
        <h3>{emptyPrompt.title}</h3>
        <p>{emptyPrompt.description}</p>
      </div>
    );
  const metrics: { label: string; get: (route: RouteCandidate) => string }[] = [
    {
      label: "Accessible target",
      get: (route) => mL(route.accessible_target_volume_mm3),
    },
    {
      label: "Route length",
      get: (route) => millimeters(route.route_length_mm),
    },
    {
      label: "Clearance¹",
      get: (route) => millimeters(route.geometry.clearance_mm),
    },
    {
      label: "Normal exposure²",
      get: (route) => mL(route.normal_tissue_exposure_mm3),
    },
    {
      label: "Assessment",
      get: (route) =>
        route.category === "rejected"
          ? "Rejected"
          : route.assessment === "incomplete"
            ? "Incomplete"
            : route.assessment,
    },
  ];
  return (
    <div className="comparison-content">
      <table className="comparison-table">
        <thead>
          <tr>
            <th>Modeled metric</th>
            {selected.map((route, index) => (
              <th key={route.route_id}>
                <span
                  className={`route-letter ${route.comparisonSlot === "B" ? "route-b" : "route-a"}`}
                >
                  {route.comparisonSlot}
                </span>
                <span>{routeName(route, all).split(" · ")[0]}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {metrics.map((metric) => (
            <tr key={metric.label}>
              <th>{metric.label}</th>
              {selected.map((route) => (
                <td
                  key={route.route_id}
                  className={
                    metric.label === "Assessment" ? "assessment-cell" : ""
                  }
                >
                  {metric.get(route)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="metric-notes">
        <p>¹ Conservative lower bound</p>
        <p>² Geometric exposure, not tissue removal</p>
        <p>
          Removed target volume <span>Not simulated</span>
        </p>
      </div>
      {selected.map(
        (route, index) =>
          route.geometry.failures.length > 0 && (
            <div className="failure-card" key={route.route_id}>
              <div>
                <span
                  className={`route-letter ${route.comparisonSlot === "B" ? "route-b" : "route-a"}`}
                >
                  {route.comparisonSlot}
                </span>
                <strong>
                  {readableName(route.geometry.failures[0].reason)}
                </strong>
              </div>
              <p>{route.geometry.failures[0].detail}</p>
              <button
                className="text-button"
                onClick={() =>
                  onFailure(route.geometry.failures[0].position_mm)
                }
              >
                Inspect failure location <Focus size={13} />
              </button>
            </div>
          ),
      )}
      <details className="compartment-details">
        <summary>
          Target compartments <ChevronDown size={14} />
        </summary>
        <table>
          <tbody>
            {Object.keys(
              selected[0].accessible_target_volume_mm3_by_compartment,
            ).map((name) => (
              <tr key={name}>
                <th>{readableName(name)}</th>
                {selected.map((route) => (
                  <td key={route.route_id}>
                    {mL(
                      route.accessible_target_volume_mm3_by_compartment[name],
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}

const WORKSPACE_SAVED_MESSAGE = "Workspace saved locally · images, layers and views preserved";

export default function App() {
  const [api, setApi] = useState<ResectionApi | null>(
    window.resectionApi ?? null,
  );
  const study = useNativeWorkspace(api);
  const nativeApi = api as (ResectionApi&NativeAnatomyApi)|null;
  const [newStudyOpen,setNewStudyOpen]=useState(false);
  const [newPatient,setNewPatient]=useState('');
  const [newStudyTimepoint,setNewStudyTimepoint]=useState('preoperative');
  const [payload, setPayload] = useState<CasePayload | null>(null);
  const [sourceInspectionOpen,setSourceInspectionOpen]=useState(false);
  const [vesselField,setVesselField]=useState<NativeVesselFieldRequest|null>(null);
  const [caseData, setCaseData] = useState<ViewerCase | null>(null);
  const [visibleLayers, setVisibleLayers] = useState<Record<string, boolean>>(
    {},
  );
  const [overlayOpacity, setOverlayOpacity] = useState(0.32);
  const [primaryViewer, setPrimaryViewer] = useState<ViewerWorkspaceSettings>({});
  const [workbenchTab,setWorkbenchTab] = useState<"cases"|"data"|"anatomy"|"rehearsal"|"research">("anatomy");
  const rehearsalPlan=useNativeRehearsalPlan(study,workbenchTab==='research');
  const preparedCorridor=rehearsalPlan.selected??rehearsalPlan.ready[0];
  const preparedSelection=JSON.stringify([rehearsalPlan.key,preparedCorridor]);
  const [preparedField,setPreparedField]=useState<{selection:string;caseHash:string}|null>(null);
  const [openingPrepared,setOpeningPrepared]=useState(false);
  // Sandbox: the Rehearse tab in its free-practice mode. `sandbox` is the session (it outlives a visit to another tab);
  // the tab it shows on is still `rehearsal`. See docs/desktop-workflow.md, "Sandbox".
  const [sandbox,setSandbox]=useState(false);
  const [preparedMissing,setPreparedMissing]=useState(false);
  const [endSandboxAsk,setEndSandboxAsk]=useState(false);
  const [discardRehearsalAsk,setDiscardRehearsalAsk]=useState(false);
  // Why the Sandbox could not be opened or ended (the Sandbox stays and offers Retry and Leave).
  const [sandboxOpenError,setSandboxOpenError]=useState<string|null>(null),[endSandboxError,setEndSandboxError]=useState<string|null>(null);
  const sandboxLaunch=useRef(!!(typeof window!=='undefined'&&(window as unknown as {resectionApi?:{sandboxLaunch?:boolean}}).resectionApi?.sandboxLaunch));
  const sandboxHeld=useRef<NonNullable<typeof displayedCase>|null>(null);
  // The other worlds of this patient's Sandbox (an intact head beside a prepared exposure), found beside the open start; a world switch
  // loads the sibling as another case without ending the Sandbox.
  const [worldInfo,setWorldInfo]=useState<{caseHash:string;current:SandboxWorldId;siblings:SandboxWorldId[]}|null>(null);
  const [openingWorld,setOpeningWorld]=useState<SandboxWorldId|null>(null),[worldError,setWorldError]=useState<string|null>(null);
  const keepSandboxOnInstall=useRef(false);
  const introViewFor=useRef<string|null>(null);
  const [preparedOpenError,setPreparedOpenError]=useState(false);
  const [preparedOpenAttempt,retryPreparedOpen]=useState(0);
  const [operativeKey,setOperativeKey]=useState<string|null>(null);
  const [planningEditsPending,setPlanningEditsPending]=useState(false);
  const [recordingSelection,setRecordingSelection]=useState<string|null>(null);
  const currentSelection=study.binding&&study.planning.activeTargetLayerId?{
    collectionId:study.binding.collectionId,patientId:study.binding.document.patient_id,
    snapshotId:study.binding.document.snapshot_id,targetLayerId:study.planning.activeTargetLayerId,
    route:study.planning.selected??null,
  }:null;
  const selectionKey=recordingSelectionKey(currentSelection);
  const latestSelectionKey=useRef(selectionKey);
  latestSelectionKey.current=selectionKey;
  const boundRecording=!!recordingSelection&&recordingSelection===selectionKey&&!!currentSelection&&!!payload&&
    !study.draft&&!planningEditsPending&&recordingMatchesStudy(payload.verifiedStudyReplay,payload.caseHash,currentSelection);
  const viewingStudyRecording=boundRecording&&workbenchTab==='rehearsal';
  // The native study stays resident while its separate, source-bound engine case owns the playback controls.
  const viewingPrepared=workbenchTab==='rehearsal'&&!!payload&&(study.binding?
    preparedField?.selection===preparedSelection&&preparedField.caseHash===payload.caseHash:
    isSandboxStart(payload.metadata));
  const native=viewingStudyRecording||viewingPrepared?{...study,binding:null}:study;
  const replayReceipt=payload?.verifiedStudyReplay??payload?.artifacts?.nativeStudyReplay as VerifiedStudyReplay|undefined;
  const showEngineRecording=workbenchTab==='rehearsal'&&!native.binding&&!!replayReceipt&&replayReceipt.caseHash===payload?.caseHash;
  useEffect(()=>{
    if(recordingSelection&&recordingSelection!==selectionKey)setRecordingSelection(null);
  },[recordingSelection,selectionKey]);
  const nativeRoute=native.planning.selected;
  const routeKey=native.binding && nativeRoute
    ? JSON.stringify([native.binding.collectionId,native.binding.document.snapshot_id,nativeRoute.id,nativeRoute.parameterHash,nativeRoute.measurementHash,nativeRoute.targetLayerId])
    : null;
  const operativeIssue=native.binding && (native.planning.targetSelectionIssue ||
    operativeRouteIssue(nativeRoute,native.planning.activeTargetLayerId,native.binding.document.snapshot_id));
  const showOperative=workbenchTab==='rehearsal' && !!routeKey && operativeKey===routeKey && !operativeIssue && !native.draft && !native.scanPreview;
  const linkedOperative=showOperative&&native.patientFrameReady&&!!native.volume&&!native.original;
  const nativeRoutes=workbenchTab==='research'&&rehearsalPlan.routes.length?rehearsalPlan.routes:
    linkedOperative&&native.state.cranialView==='inspection'?native.planning.routes.filter(route=>route.selected):native.displayRoutes;
  function openOperative(){
    if(!routeKey||operativeIssue||native.draft||native.scanPreview||planningEditsPending)return;
    setRecordingSelection(null);setOperativeKey(routeKey);setWorkbenchTab('rehearsal');setCasePanel(true);
  }
  const [rehearsalModel,setRehearsalModel]=useState<'standard'|'legacy'>('standard');
  const [libraryCases,setLibraryCases] = useState<LibraryCase[]>([]);
  const [openingStartupWorkspace,setOpeningStartupWorkspace] = useState(!!window.resectionApi);
  const [libraryFolder,setLibraryFolder] = useState<CaseLibraryFolder|null>(null);
  const [libraryError,setLibraryError] = useState<string|null>(null);
  const [choosingLibrary,setChoosingLibrary] = useState(false);
  const [loadingLibrary, setLoadingLibrary] = useState(false);
  useEffect(()=>{
    let live=true;
    if(api)void (async()=>{
      setLoadingLibrary(true);
      try{
        const rows=await api.listCases?.();
        const info=await api.caseLibraryInfo?.();
        if(live){
          if(rows)setLibraryCases(rows);
          if(info)setLibraryFolder(info);
          setLibraryError(null);
        }
      }catch(error){
        if(live)setLibraryError(error instanceof Error?error.message:String(error));
      }finally{
        if(live)setLoadingLibrary(false);
      }
    })();
    return ()=>{live=false;};
  },[api,payload,native.binding?.collectionId,native.binding?.document.snapshot_id]);
  const chooseCaseLibrary=async()=>{
    if(!api?.chooseCaseLibrary||choosingLibrary)return;
    setChoosingLibrary(true);
    try {
      const selected=await api.chooseCaseLibrary();
      if(selected){
        const rows=await api.listCases?.();
        const info=await api.caseLibraryInfo?.();
        if(rows)setLibraryCases(rows);
        setLibraryFolder(info??selected);setLibraryError(null);
      }
    } catch(error){setLibraryError(error instanceof Error?error.message:String(error));}
    finally {setChoosingLibrary(false);}
  };
  const [cursor, setCursor] = useState<Vec3 | null>(null);
  const annotationCenterMm = useMemo(
    () => annotationCenter(payload, caseData),
    [payload, caseData],
  );
  const [cameraMode, setCameraMode] = useState<"anatomy" | "instruments">(
    "anatomy",
  );
  const [cameraFitRequest,setCameraFitRequest]=useState(0);
  const [routes, setRoutes] = useState<RouteCandidate[]>([]);
  const [episodeView, setEpisodeView] = useState<EpisodeView | null>(null);
  const [passiveView,setPassiveView] = useState<PersistentPassiveView|null>(null);
  const [passiveStep,setPassiveStep] = useState(0);
  const [episodeWorkflow,setEpisodeWorkflow] = useState<"aspiration"|"public-contact"|"contact-family"|"passive">("aspiration");
  const [publicContactView,setPublicContactView] = useState<PublicContactView|null>(null);
  const [contactStep,setContactStep] = useState(0);
  const [familyView,setFamilyView] = useState<ContactFamilyView|null>(null);
  const [familyStep,setFamilyStep] = useState(0);
  const [contactSelector,setContactSelector] = useState<ContactSelector>("SEARCH");
  const [contactGoal,setContactGoal] = useState<ContactGoalId>("near");
  const [episodeStep, setEpisodeStep] = useState(0);
  const [episodeVisible, setEpisodeVisible] = useState(false);
  const [episodePending, setEpisodePending] = useState(false);
  const [episodeSelector, setEpisodeSelector] = useState<DevelopmentEpisodeRequest["selector"]>("scripted");
  const episodeGeneration = useRef(0);
  const [certifiedReplay, setCertifiedReplay] =
    useState<CertifiedReplay | null>(null);
  const [proposalView, setProposalView] =
    useState<StructuralProposalView | null>(null);
  const [proposalLoadingId, setProposalLoadingId] = useState<string | null>(
    null,
  );
  const proposalRequest = useRef<AbortController | null>(null);
  const clearProposal = useCallback(() => {
    proposalRequest.current?.abort();
    proposalRequest.current = null;
    setProposalLoadingId(null);
    setProposalView(null);
  }, []);
  const [priorView, setPriorView] = useState<PriorLayerView | null>(null);
  const [priorLoadingId, setPriorLoadingId] = useState<string | null>(null);
  const priorRequest = useRef<AbortController | null>(null);
  const clearPrior = useCallback(() => {
    priorRequest.current?.abort();
    priorRequest.current = null;
    setPriorLoadingId(null);
    setPriorView(null);
  }, []);
  useEffect(() => () => priorRequest.current?.abort(), []);
  useEffect(()=>{if(native.binding){setEpisodeVisible(false);setCertifiedReplay(null);clearProposal();clearPrior();setRoutes([])}},[native.binding?.collectionId]);
  const receiveReplay = useCallback(
    (replay: CertifiedReplay | null) => {
      if (replay) {
        setEpisodeVisible(false);
        clearProposal();
        clearPrior();
      }
      setCertifiedReplay(replay);
    },
    [clearProposal, clearPrior],
  );
  useEffect(() => () => proposalRequest.current?.abort(), []);
  const [category, setCategory] = useState<"pareto" | "dominated" | "rejected">(
    "pareto",
  );
  const [routeA, setRouteA] = useState("");
  const [routeB, setRouteB] = useState("");
  const [planningTab, setPlanningTab] = useState("routes");
  const [instrument, setInstrument] = useState("all");
  const [allowEstimatedSupport, setAllowEstimatedSupport] = useState(false);
  const [operation, setOperation] = useState<Operation | null>(null);
  const [hydrating, setHydrating] = useState(false);
  const [frozenCusaPending,setFrozenCusaPending]=useState(false);
  const [frozenCusaRunning,setFrozenCusaRunning]=useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState(
    "Local workspace · Open imaging to begin",
  );
  const [searchSeconds, setSearchSeconds] = useState<number | null>(null);
  const [combinedModels, setCombinedModels] = useState(false);
  const [casePanel, setCasePanel] = useState(true);
  const [engineOperations, setEngineOperations] = useState<Set<string>>(
    new Set(),
  );
  const [engineStopped, setEngineStopped] = useState(false);
  const stoppedEngine = useRef(false);
  const mounted = useRef(true);
  const caseGeneration = useRef(0);
  const activeCaseHash = useRef<string | null>(null);
  const imaging = useWorkspaceImaging(payload, api);
  const resetDisplayToPrimary = imaging.resetDisplayToPrimary;
  const viewerCase = useMemo(() => caseData ? {...caseData, planningHash: payload?.planningHash} : null,
    [caseData, payload?.planningHash]);
  const display = workspaceDisplay(viewerCase, imaging.selected);
  const diagnostic = useDiagnosticLayer(imaging.selected, api);
  const displayedCase = native.binding ? native.volume : display.caseData;
  // A Sandbox session keeps its prepared source (and its engine state) while another tab is showing.
  if (!sandbox) sandboxHeld.current = null;
  else if (viewingPrepared && displayedCase) sandboxHeld.current = displayedCase;
  const sandboxSource = sandbox ? sandboxHeld.current : null;
  const sandboxAway = !!sandboxSource && workbenchTab !== "rehearsal";
  const surgicalBinding = sandboxSource ? null : native.binding;
  const displayedSource = imaging.selected?.descriptor.volume ?? payload;
  const displayedCursor = native.binding ? native.state.cursor : imaging.selected ? imaging.cursor : cursor;
  const displayedLayers = native.binding ? native.state.visible : imaging.selected ? imaging.visibleLayers : visibleLayers;
  const setDisplayedLayers = native.binding ? native.setVisible : imaging.selected ? imaging.setVisibleLayers : setVisibleLayers;
  const viewerSettings = native.binding ? native.state.settings : imaging.selected ? imaging.viewer ?? {} : primaryViewer;
  // Derived vessel parts inherit their layer's opacity for display only; memoised so the viewer
  // sees one settings object per change, not one per render.
  const nativeCompartments = native.volume?.compartments, nativeBound = !!native.binding;
  const displayedViewerSettings = useMemo(() => nativeBound ? withVesselDerivedSettings(viewerSettings, nativeCompartments) : viewerSettings,
    [nativeBound, viewerSettings, nativeCompartments]);
  const setViewerSettings = native.binding ? native.setSettings : imaging.selected ? imaging.setViewer : setPrimaryViewer;
  const fusionSeries = !imaging.selected && primaryViewer.fusion?.seriesId ? imaging.series.find(s=>s.descriptor.seriesId===primaryViewer.fusion?.seriesId && s.descriptor.registration.overlayPermitted) : null;
  const registeredFusion = useMemo(()=>fusionSeries && payload && fusionSeries.descriptor.registration.sourceToReferenceRasMm ? {
    seriesId:fusionSeries.descriptor.seriesId,referenceCaseHash:payload.caseHash,
    registration:{status:fusionSeries.descriptor.registration.status==='verified'?'verified' as const:'source-provided' as const,overlayPermitted:true as const,sourceToReferenceRasMm:fusionSeries.descriptor.registration.sourceToReferenceRasMm},
    volume:fusionSeries.volume,label:fusionSeries.descriptor.modality,
  }:null,[fusionSeries,payload]);
  const surgicalApi = useMemo(()=>api?.surgicalRehearsal ? {
    surgicalRehearsal:(input:import('./surgical-types').SurgicalRequest)=>api.surgicalRehearsal!({...input,...(surgicalBinding?{source:{collectionId:surgicalBinding.collectionId,snapshotId:surgicalBinding.document.snapshot_id,seriesId:native.series}}:{})}),
    inspectMaterialSection:api.inspectMaterialSection,
    cancel:(requestId:string)=>api.cancel(requestId),
    ...(api.surgicalLiveLoop&&api.liveInput&&!surgicalBinding?{surgicalLiveLoop:api.surgicalLiveLoop,liveInput:api.liveInput,...(api.sandboxWorkingSite?{sandboxWorkingSite:api.sandboxWorkingSite}:{}),
      onEvent:(callback:(event:import('./surgical-live-loop').LiveEvent)=>void)=>api.onEvent(event=>callback(event as unknown as import('./surgical-live-loop').LiveEvent)),
      ...(api.onStream?{onStream:api.onStream}:{}),
      ...(api.surgicalEpisode&&api.episodeInput&&api.episodeFieldConsumed&&api.onStream?{surgicalEpisode:api.surgicalEpisode,episodeInput:api.episodeInput,episodeFieldConsumed:api.episodeFieldConsumed}:{})}:{}),
  }:null,[api,surgicalBinding?.collectionId,surgicalBinding?.document.snapshot_id,surgicalBinding?native.series:null]);
  const fieldDisplay = useFieldDisplay();
  const showOpeningPlan = fieldDisplay === 'assisted' || (!sandbox && !sandboxLaunch.current && workbenchTab === 'rehearsal');
  const startEdits = startEditsOf(payload?.artifacts);
  const startInfo = payload ? sandboxStartInfo(payload.metadata, showOpeningPlan, startEdits) : null;
  const openingPlan = showOpeningPlan && startInfo?.kind === 'intact' ? (payload!.metadata.integrated_rehearsal as {openingPlan?: import('./sandbox-line').OpeningPlan}).openingPlan ?? null : null;
  const surgical = useSurgical(sandboxSource ?? displayedCase, surgicalApi,
    !!sandboxSource || (workbenchTab === "rehearsal" && rehearsalModel==='standard' && !native.binding && (!payload?.artifacts?.nativeStudyReplay||!imaging.selected)),
    !payload?.artifacts?.nativeStudyReplay && !!(payload?.artifacts?.surgical_toolbox as {archivePreviewAvailable?:boolean}|undefined)?.archivePreviewAvailable,!!payload?.artifacts?.nativeStudyReplay,
    viewingPrepared || !!sandboxSource, sandbox ? (workbenchTab === "rehearsal" ? 'visible' : 'away') : false, openingPlan);
  // A native pose replaces the view but retains the scene and its annotations.
  const panelRegions=surgical.view?.scene.regions;
  const rehearsalAnatomy=useMemo(()=>panelRegions&&(
    <AnatomyPanel layers={panelRegions.map(r=>({name:r.name,kind:r.material,color:r.color,provenance:regionProvenance((payload?.metadata.anatomy_layers as Record<string,{provenance?:unknown;review_status?:unknown}>|undefined)?.[r.name],r.material,r.target)}))} visibleLayers={displayedLayers} onVisibilityChange={setDisplayedLayers} settings={viewerSettings} onSettingsChange={setViewerSettings}/>
  ),[panelRegions,payload?.metadata.anatomy_layers,displayedLayers,setDisplayedLayers,viewerSettings,setViewerSettings]);
  // Leaving the Sandbox tab pauses the session; coming back shows it paused with Resume.
  const leaveSandbox = surgical.sandbox.leave;
  useEffect(()=>{if(sandbox&&workbenchTab!=="rehearsal")leaveSandbox();},[sandbox,workbenchTab]);
  useEffect(()=>{if(workbenchTab!=='rehearsal')setDiscardRehearsalAsk(false);},[workbenchTab]);
  useEffect(()=>{void api?.setSandboxActive?.(sandbox);if(!sandbox){setEndSandboxAsk(false);setEndSandboxError(null);setSandboxOpenError(null);}},[sandbox,api]);
  const nativeReference=viewingStudyRecording&&study.patientFrameReady&&!study.original?study.volume:null;
  const recordingReferenceSettings=useMemo(()=>rehearsalPresentation(surgical.view?.scene.regions??[]),[surgical.view?.scene.sceneId]);
  const presentedScene=useRef<string|null>(null);
  useEffect(()=>{
    if(surgical.view&&presentedScene.current!==surgical.view.scene.sceneId){
      presentedScene.current=surgical.view.scene.sceneId;
      const view=surgical.view;
      setPrimaryViewer(settings=>defaultSurgeonView(view,initialRehearsalPresentation(view.scene.regions,settings),imaging.selected?null:annotationCenterMm,sandbox&&chosenFieldDisplay()==='unassisted'));
    }
  },[surgical.view?.scene.sceneId]);
  const rehearsal = useRehearsal(!native.binding && !imaging.selected ? viewerCase : null,
    api?.createRehearsal && !api.readOnly && !payload?.artifacts?.nativeStudyReplay ? api as RehearsalApi : null);
  useEffect(()=>{
    if (viewerCase && payload?.artifacts?.patient_rehearsal && !native.binding) {
      const saved = (payload.artifacts.workspace as {rehearsalView?:{visible?:boolean}}|undefined)?.rehearsalView;
      if (saved?.visible) setWorkbenchTab('rehearsal');
      void rehearsal.inspect();
    }
  },[viewerCase?.caseHash,payload?.workspaceSession?.sessionHash,payload?.artifacts?.patient_rehearsal,native.binding?.collectionId]);
  const rehearsalUnavailable = native.binding ? "Open a glioma research bundle with source-bound brain and tumor layers."
    : !payload ? "Open a patient case to begin."
    : imaging.selected ? "Select the reference scan before preparing a rehearsal."
    : !payload.brainMask || !Object.values((payload.metadata.anatomy_layers??{}) as Record<string,{kind?:string}>).some(layer=>layer.kind==='tumor')
      ? "This episode requires brain support and a named tumor layer. Missing anatomy remains unassessed." : undefined;
  const busy = frozenCusaPending || surgical.pending || rehearsal.pending || native.busy || native.planning.pending || !!operation || hydrating || episodePending || imaging.pending || diagnostic.pending;
  const readonly = !!api?.readOnly;
  const controlsBlocked = !!native.binding || busy || engineStopped || !display.planningInteractionPermitted;
  const comparisonAvailable = !readonly && !engineStopped && engineOperations.has("inspectDevelopmentEpisodeComparison");
  const comparison = useEpisodeComparison(episodeView, api, comparisonAvailable, payload?.caseHash ?? null);
  const displayedEpisodeView = comparison.activeView;
  const displayedEpisodeStep = comparison.arm === "search" ? comparison.companionStep : episodeStep;
  const activeContactView = episodeWorkflow === "contact-family" ? familyView : episodeWorkflow === "public-contact" ? publicContactView : null;
  const activeContactStep = episodeWorkflow === "contact-family" ? familyStep : contactStep;
  const publicGoalMarker = useMemo(() => episodeVisible && activeContactView && activeContactView.source.caseHash === payload?.caseHash ? contactGoalMarker(activeContactView,activeContactStep) : null,
    [episodeVisible,activeContactView,activeContactStep,payload?.caseHash]);
  const actorReplayVisible = useRef(false);
  const sourceDialogOpen=sourceInspectionOpen||!!vesselField;
  const fileNavigationBlocked = openingStartupWorkspace || sourceDialogOpen || !!native.draft || !api || busy || comparison.pending || engineStopped || readonly;
  const nativeWallSource=(payload?.metadata.surgical_adapter as {nativeWall?:{schema?:string}}|undefined)?.nativeWall;
  const restoreSourceView = () => {
    resetDisplayToPrimary();
    setEpisodeVisible(false);
    clearPrior();
    clearProposal();
    setCertifiedReplay(null);
    setMessage("Source imaging restored · Source annotations preserved");
  };
  const reportError = (failure: unknown) =>
    setError(
      stoppedEngine.current
        ? "The local computation engine stopped. Your visible case is preserved. Reopen the app to reconnect."
        : operationMessage(failure),
    );

  const installSearch = useCallback((result: SearchResult) => {
    if (
      result.case_hash !== activeCaseHash.current ||
      result.candidates.some((route) => route.case_hash !== result.case_hash)
    ) {
      setError("A route result belongs to another case and was withheld.");
      return;
    }
    setRoutes(result.candidates);
    setSearchSeconds(result.elapsed_seconds);
    setCombinedModels(result.combined_models === true);
    setAllowEstimatedSupport(
      result.assumptions.some((value) =>
        value.includes("Hypothetical window support: estimated"),
      ),
    );
    const retained = result.candidates.filter(
      (route) => route.category === "pareto",
    );
    setCategory("pareto");
    setRouteA(retained[0]?.route_id ?? "");
    setRouteB(retained[1]?.route_id ?? "");
    setMessage(
      `${result.candidates.length} candidates evaluated · Search completed in ${result.elapsed_seconds.toFixed(2)} s`,
    );
  }, []);

  const installCase = useCallback(
    async (sourceInput: CasePayload, runtime: ResectionApi, requestedGeneration?: number, keepStudySelection?:string,
      sourceIsCurrent:()=>boolean=()=>true, keepNativeStudy=false) => {
      const generation = requestedGeneration ?? ++caseGeneration.current;
      const isCurrent=()=>mounted.current&&generation===caseGeneration.current&&sourceIsCurrent();
      if (!isCurrent()) return false;
      setHydrating(true);
      setError(null);
      try {
        const reopened = await hydrateWorkspace(sourceInput, runtime,isCurrent);
        const { source, volume: loaded } = reopened;
        if (!isCurrent() || (keepStudySelection && latestSelectionKey.current!==keepStudySelection))
          return false;
        // Commit only after the complete replacement has hydrated successfully.
        if(!keepStudySelection&&!keepNativeStudy)native.clear();
        setRecordingSelection(keepStudySelection??null);
        imaging.invalidate();
        diagnostic.clear();
        setEpisodeVisible(false);
        // Another case replaces a Sandbox session; its own prepared start (same case, opened for the Sandbox) does not.
        if(!keepNativeStudy&&!keepSandboxOnInstall.current&&source.caseHash!==activeCaseHash.current)setSandbox(false);
        activeCaseHash.current = source.caseHash;
        setRehearsalModel('standard');
        await runtime.workspaceInstalled?.({caseHash:source.caseHash,caseId:source.caseId});
        clearPrior();
        clearProposal();
        resetDisplayToPrimary();
        setPayload(source);
        presentedScene.current=null;
        setCaseData(loaded);
        const opensFullCase=!!source.artifacts?.surgical_toolbox&&(!!source.artifacts.nativeStudyReplay||hasSavedFullCaseBranch(source.artifacts)||savedPracticeEpisode(source.artifacts));
        setWorkbenchTab(opensFullCase?'rehearsal':'anatomy');
        if(opensFullCase)setCameraMode('instruments');
        // `--sandbox`: a prepared start opened at launch lands in the Sandbox.
        if(sandboxLaunch.current&&isSandboxStart(source.metadata)){
          sandboxLaunch.current=false;setSandbox(true);setWorkbenchTab('rehearsal');setCameraMode('instruments');
        }
        setCertifiedReplay(null);
        const saved = source.artifacts?.workspace as
          | Record<string, unknown>
          | undefined;
        const workspace = saved?.case_hash === source.caseHash ? saved : {};
        const layers = (workspace.visibleLayers ?? {}) as Record<
          string,
          unknown
        >;
        setVisibleLayers(
          Object.fromEntries(
            loaded.compartments.map((layer) => [
              layer.name,
              typeof layers[layer.name] === "boolean"
                ? Boolean(layers[layer.name])
                : true,
            ]),
          ),
        );
        if (
          typeof workspace.overlayOpacity === "number" &&
          workspace.overlayOpacity >= 0 &&
          workspace.overlayOpacity <= 0.75
        )
          setOverlayOpacity(workspace.overlayOpacity);
        else setOverlayOpacity(0.32);
        const savedCursor = workspace.cursor;
        setCursor(
          Array.isArray(savedCursor) &&
            savedCursor.length === 3 &&
            savedCursor.every(
              (value) => typeof value === "number" && Number.isFinite(value),
            )
            ? (savedCursor as Vec3)
            : source.targetCentroidMm
              ? rasPoint(source.targetCentroidMm, source.frame)
              : initialCursor(loaded),
        );
        const restored =
          source.artifacts?.savedRouteValidation ===
            "matches_current_session_evaluation" &&
          Array.isArray(workspace.routes)
            ? (workspace.routes as RouteCandidate[])
            : [];
        const checked = restored.filter(
          (route) =>
            route.case_hash === source.caseHash &&
            route.clinical_deficit_probability == null &&
            route.simulated_removed_target_volume_mm3 == null,
        );
        setRoutes(checked);
        const nextCategory = ["pareto", "dominated", "rejected"].includes(
          String(workspace.category),
        )
          ? (workspace.category as typeof category)
          : "pareto";
        setCategory(nextCategory);
        const choices = checked.filter(
          (route) => route.category === nextCategory,
        );
        setRouteA(
          choices.some((route) => route.route_id === workspace.routeA)
            ? String(workspace.routeA)
            : (choices[0]?.route_id ?? ""),
        );
        setRouteB(
          choices.some((route) => route.route_id === workspace.routeB)
            ? String(workspace.routeB)
            : (choices[1]?.route_id ?? ""),
        );
        setSearchSeconds(null);
        setCombinedModels(
          new Set(
            checked.map((route) => route.planning_model_hash).filter(Boolean),
          ).size > 1,
        );
        setAllowEstimatedSupport(
          checked.some((route) =>
            route.assumptions.some((value) =>
              value.includes("Hypothetical window support: estimated"),
            ),
          ),
        );
        const images=reopened.imagingState;
        imaging.restore(source.caseHash, reopened.series,
          images&&source.artifacts?.nativeStudyReplay?{...images,selectedSeriesId:null}:images);
        const restoredViewer=reopened.imagingState?.states.primary.viewer??{};
        const recording=source.verifiedStudyReplay??source.artifacts?.nativeStudyReplay as VerifiedStudyReplay|undefined;
        setPrimaryViewer(recording?.caseHash===source.caseHash&&recording.recordedApproach
          ?recordedMicroscope(recording.recordedApproach,restoredViewer):restoredViewer);
        if (reopened.imagingState) {
          setCursor(reopened.imagingState.states.primary.cursor);
          setVisibleLayers(reopened.imagingState.states.primary.visibleLayers);
        }
        setPublicContactView(null); setContactStep(0); setFamilyView(null); setFamilyStep(0);
        setPassiveView(reopened.passiveView);setPassiveStep(reopened.passiveView?reopened.episodeStep:0);
        setEpisodeWorkflow(reopened.passiveView?"passive":"aspiration");
        setEpisodeView(reopened.episodeView);
        setEpisodeStep(reopened.passiveView?0:reopened.episodeStep);
        setEpisodeVisible(reopened.episodeVisible);
        if (reopened.episodeView && reopened.episodeView.episode.selector !== "RL256_ASPIRATION_MATCHED_SEARCH") setEpisodeSelector(reopened.episodeView.episode.selector);
        if (reopened.episodeVisible) { setCameraMode("instruments"); setPlanningTab("episode"); }
        setMessage(
          reopened.session ? `Workspace reopened · native image views restored${reopened.episodeView||reopened.passiveView ? " · saved replay revalidated" : ""}` :
          `${source.metadata.is_synthetic ? "Synthetic fixture" : source.caseId} ready · Source imaging preserved`,
        );
        return true;
      } catch (failure) {
        if (isCurrent())
          setError(
            failure instanceof Error ? failure.message : String(failure),
          );
        return false;
      } finally {
        if (generation === caseGeneration.current) setHydrating(false);
      }
    },
    [],
  );

  useEffect(()=>{
    const binding=study.binding;
    if(workbenchTab!=='rehearsal'||!binding||binding.readOnlyStudy||viewingStudyRecording||viewingPrepared||!nativeApi)return;
    let current=true;
    const generation=++caseGeneration.current;
    setOpeningPrepared(true);
    setPreparedOpenError(false);
    setPreparedMissing(false);
    void (async()=>{
      try{
        const prepared=await nativeApi.anatomyPrepare({action:'rehearsalOpen',collectionId:binding.collectionId,
          snapshotId:binding.document.snapshot_id,targetLayerId:study.planning.activeTargetLayerId??undefined,
          vesselLayerId:rehearsalPlan.vesselLayerId,corridorId:preparedCorridor});
        if(!prepared&&current&&generation===caseGeneration.current)setPreparedMissing(true);
        if(!prepared||!current||generation!==caseGeneration.current)return;
        setPreparedField({selection:preparedSelection,caseHash:prepared.caseHash});
        setOperativeKey(null);
        if(!await installCase(prepared,nativeApi,generation,undefined,()=>current,true)&&current)setPreparedOpenError(true);
      }catch{
        if(current)setPreparedOpenError(true);
      }finally{
        if(current)setOpeningPrepared(false);
      }
    })();
    return()=>{current=false;setOpeningPrepared(false);};
  },[workbenchTab,preparedSelection,viewingStudyRecording,nativeApi,preparedOpenAttempt]);

  const showEpisode = () => {
    resetDisplayToPrimary();
    if (!displayedEpisodeView || displayedEpisodeView.source.caseHash !== activeCaseHash.current) return;
    setEpisodeWorkflow("aspiration");
    clearPrior(); clearProposal(); setCertifiedReplay(null); setEpisodeVisible(false);
    setEpisodeVisible(true); setCameraMode("instruments");
    setMessage("Generated episode · recorded tool poses and modeled cavity · no patient admission");
  };
  const requestEpisodeStep = (step: number) => {
    if (!displayedEpisodeView || !Number.isInteger(step) || step < 0 || step >= displayedEpisodeView.frames.length) return;
    if (comparison.arm === "search") comparison.setStep(step); else setEpisodeStep(step);
    showEpisode();
  };
  const showPassive = () => {
    resetDisplayToPrimary();
    if(!passiveView||passiveView.source.caseHash!==activeCaseHash.current)return;
    setEpisodeWorkflow('passive');clearPrior();clearProposal();setCertifiedReplay(null);
    setEpisodeVisible(true);setCameraMode('instruments');setPlanningTab('episode');
    setMessage('Generated paired passive episode · discrete retained and access poses · no patient admission');
  };
  const requestPassiveStep = (step:number) => {
    if(!passiveView||!Number.isInteger(step)||step<0||step>=passiveView.frames.length)return;
    setPassiveStep(step);showPassive();
  };
  const selectComparisonArm = (arm: "actor" | "search") => {
    if (controlsBlocked || comparison.pending || !comparison.result || arm === comparison.arm) return;
    if (arm === "search") { actorReplayVisible.current = episodeVisible; comparison.select(arm); showEpisode(); }
    else { comparison.select(arm); setEpisodeVisible(actorReplayVisible.current); }
  };
  const showContact = () => {
    if (!publicContactView || publicContactView.source.caseHash !== activeCaseHash.current) return;
    resetDisplayToPrimary(); clearPrior(); clearProposal(); setCertifiedReplay(null);
    setEpisodeVisible(true); setCameraMode("instruments");
  };
  const requestContactStep = (step:number) => {
    if (!publicContactView || !Number.isInteger(step) || step < 0 || step >= publicContactView.frames.length) return;
    setContactStep(step); showContact();
  };
  const showFamily = () => {
    if (!familyView || familyView.source.caseHash !== activeCaseHash.current) return;
    setEpisodeWorkflow("contact-family"); resetDisplayToPrimary(); clearPrior(); clearProposal(); setCertifiedReplay(null);
    setEpisodeVisible(true); setCameraMode("instruments");
  };
  const requestFamilyStep = (step:number) => {
    if (!familyView || !Number.isInteger(step) || step < 0 || step >= familyView.frames.length) return;
    setFamilyStep(step); showFamily();
  };
  const executeFamily = async (request:ContactFamilyRequest,catalog:ContactFamilyAvailability) => {
    if (!api?.executePublicContactFamilyEpisode || controlsBlocked || readonly) return;
    const generation=++episodeGeneration.current,sourceGeneration=caseGeneration.current;
    setEpisodePending(true); setError(null); setEpisodeVisible(false);
    try {
      const result=await api.executePublicContactFamilyEpisode(request);
      const checked=await hydrateContactFamilyEpisode(result,api,request,catalog);
      if (!mounted.current || generation!==episodeGeneration.current || sourceGeneration!==caseGeneration.current) return;
      if (!await installCase(checked.source,api)) return;
      setFamilyView(checked); setFamilyStep(0); setEpisodeWorkflow("contact-family"); setEpisodeVisible(true);
      setCursor([...checked.episode.publicGoal.rasMm]); setCameraMode("instruments"); setPlanningTab("episode");
      setMessage("Generated family contact · source, public objective and native replay checked · temporary, not saved");
    } catch(failure) {if(mounted.current && generation===episodeGeneration.current)reportError(failure);}
    finally {if(mounted.current && generation===episodeGeneration.current)setEpisodePending(false);}
  };
  const executeContact = async () => {
    if (!api?.executePublicSurfaceContactEpisode || controlsBlocked || readonly) return;
    const generation=++episodeGeneration.current,sourceGeneration=caseGeneration.current;
    setEpisodePending(true); setError(null); setEpisodeVisible(false);
    try {
      const result=await api.executePublicSurfaceContactEpisode({fixture:"generated-public-surface-contact-v1",goalId:contactGoal,selector:contactSelector});
      const checked=await hydratePublicContactEpisode(result,api);
      if (!mounted.current || generation!==episodeGeneration.current || sourceGeneration!==caseGeneration.current) return;
      if (!await installCase(checked.source,api)) return;
      setPublicContactView(checked); setContactStep(0); setEpisodeWorkflow("public-contact"); setEpisodeVisible(true);
      setCursor([...checked.episode.publicGoal.rasMm]); setCameraMode("instruments"); setPlanningTab("episode");
      setMessage("Generated public-contact task · exact replay and public objective checked · temporary, not saved");
    } catch(failure) { if(mounted.current && generation===episodeGeneration.current)reportError(failure); }
    finally { if(mounted.current && generation===episodeGeneration.current)setEpisodePending(false); }
  };
  const executeEpisode = async () => {
    if (!api?.executeDevelopmentEpisode || controlsBlocked || readonly) return;
    const generation = ++episodeGeneration.current;
    setEpisodePending(true); setError(null);
    try {
      const result = await api.executeDevelopmentEpisode({fixture:"generated-sequential-v1",selector:episodeSelector});
      const checked = await hydrateDevelopmentEpisode(result,api);
      if (!mounted.current || generation !== episodeGeneration.current) return;
      if (!await installCase(checked.source,api)) return;
      setEpisodeWorkflow("aspiration"); setEpisodeView(checked); setEpisodeStep(0); setEpisodeVisible(true);
      setCameraMode("instruments"); setPlanningTab("episode");
      setMessage("Generated software episode executed · all recorded frame masks checked · no patient admission");
    } catch (failure) { if (mounted.current && generation === episodeGeneration.current) reportError(failure); }
    finally { if (mounted.current && generation === episodeGeneration.current) setEpisodePending(false); }
  };
  const executePassive = async () => {
    if(!api?.executePersistentPassiveEpisode||controlsBlocked||readonly)return;
    const generation=++episodeGeneration.current;
    setEpisodePending(true);setError(null);
    try{
      const result=await api.executePersistentPassiveEpisode({fixture:'generated-persistent-passive-v1',paired:true});
      const checked=await hydratePersistentPassiveEpisode(result,api);
      if(!mounted.current||generation!==episodeGeneration.current)return;
      if(!await installCase(checked.source,api))return;
      setPassiveView(checked);setPassiveStep(0);setEpisodeWorkflow('passive');setEpisodeVisible(true);
      setCameraMode('instruments');setPlanningTab('episode');
      setMessage('Generated paired passive episode · six backend states checked · no patient admission');
    }catch(failure){if(mounted.current&&generation===episodeGeneration.current)reportError(failure);}
    finally{if(mounted.current&&generation===episodeGeneration.current)setEpisodePending(false);}
  };

  useEffect(() => {
    mounted.current = true;
    let disposed = false;
    if (window.resectionApi) {
      const runtime = window.resectionApi;
      const startup=(runtime as ResectionApi&NativeAnatomyApi).startupWorkspace;
      (startup?startup():runtime.startupCase())
        .then(async (source) => {
          if(source&&!disposed){
            if(isNativeBinding(source)){
              setPayload(null);setCaseData(null);
              const installed=await native.install(source);
              if(installed&&!disposed)await runtime.workspaceInstalled?.({caseHash:source.collectionId,caseId:source.document.patient_id});
            }else await installCase(source,runtime);
          }
        })
        .catch((failure) => {if(!disposed)setError(String(failure));})
        .finally(() => {if(!disposed)setOpeningStartupWorkspace(false);});
      return () => {
        disposed = true;
        mounted.current = false;
      };
    }
    readOnlyPreview()
      .then(async (preview) => {
        if (!preview || disposed) return;
        setApi(preview.api);
        const installed = await installCase(preview.caseData, preview.api);
        if (installed && !disposed && preview.search)
          installSearch(preview.search);
      })
      .catch(() =>
        setMessage(
          "Desktop connection unavailable · Open this workspace in the Mac app",
        ),
      );
    return () => {
      disposed = true;
      mounted.current = false;
    };
  }, [installCase, installSearch,native.install]);

  useEffect(() => {
    if (!api) return;
    return api.onEvent((event: BridgeEvent) => {
      if (event.event === "engineStopped") {
        clearPrior();
        clearProposal();
        stoppedEngine.current = true;
        setEngineStopped(true);
        setEngineOperations(new Set());
        setOperation(null);
        setError(
          "The local computation engine stopped. Restarting it; your visible case is preserved.",
        );
        // Any request starts a fresh engine (a crash loop is refused after three restarts in a minute: then the app must be reopened).
        void api.ping().then((value) => {
          const operations = (value as { operations?: unknown }).operations;
          stoppedEngine.current = false;
          setEngineStopped(false);
          setEngineOperations(new Set(Array.isArray(operations) ? operations.filter((name): name is string => typeof name === "string") : []));
          setError("The local computation engine stopped and was restarted. Your visible case is preserved; open it again to continue.");
        }).catch(() => setError("The local computation engine stopped and could not be restarted. Your visible case is preserved. Reopen the app to reconnect."));
        return;
      }
      if (["cancel", "ping", "inspectEvidence", "operativeSourceSurfaces", "surgicalEpisode", "episodeInput"].includes(event.op ?? ""))
        return;
      if (event.event === "started")
        setOperation({
          id: event.id,
          op: event.op ?? "",
          fraction: 0,
          message: "Preparing local operation…",
        });
      if (event.event === "progress")
        setOperation((current) =>
          current?.id === event.id
            ? { ...current, ...event.progress }
            : current,
        );
      if (["result", "cancelled", "error"].includes(event.event))
        setOperation((current) => (current?.id === event.id ? null : current));
      if (event.event === "cancelled")
        setMessage("Operation cancelled · Current case preserved");
      // The surgical controller displays a warm-open miss beside its saved-state resume control.
      const inlineSurgicalCacheMiss = event.op === "surgicalRehearsal" && event.id.startsWith("surgical-") &&
        event.error?.message.startsWith("CACHE_MISS:");
      if (event.event === "error" && !inlineSurgicalCacheMiss)
        setError(
          event.error?.message ?? "The operation could not be completed.",
        );
    });
  }, [api]);

  useEffect(() => {
    let disposed = false;
    setEngineOperations(new Set());
    if (api && !api.readOnly)
      api
        .ping()
        .then((value) => {
          if (!disposed) {
            const operations = (value as { operations?: unknown }).operations;
            setEngineOperations(
              new Set(
                Array.isArray(operations)
                  ? operations.filter(
                      (value): value is string => typeof value === "string",
                    )
                  : [],
              ),
            );
          }
        })
        .catch(() => {});
    return () => {
      disposed = true;
    };
  }, [api]);

  const act = async (work: () => Promise<unknown>) => {
    setError(null);
    try {
      await work();
    } catch (failure) {
      if (isOperationCancelled(failure))
        setMessage("Operation cancelled · Current case preserved");
      else reportError(failure);
    }
  };
  const executeFrozenCusa=async(branchId:string,kind:'cusa'|'sector'='cusa')=>{
    if(!api?.executeFrozenCusa||!api.finishFrozenCusa||!payload||busy||readonly)return;
    const generation=++caseGeneration.current;
    setFrozenCusaPending(true);
    setFrozenCusaRunning(true);
    setMessage('Executing frozen policy in a new source-bound simulation…');
    await act(async()=>{
      const result=await api.executeFrozenCusa!({caseHash:payload.caseHash,branchId,kind});
      setFrozenCusaRunning(false);
      if(!result){setMessage('Checkpoint selection cancelled · Current case preserved');return;}
      let installed=false;
      try {installed=await installCase(result.case,api,generation);}
      finally {await api.finishFrozenCusa!({admissionId:result.admissionId,accepted:installed});}
      if(installed){
        setWorkbenchTab('rehearsal');
        setMessage(`New frozen policy episode · ${result.taskGateMet?'Task gate passed':`Task gate unpassed (${result.status})`} · ${result.deltaTargetMm3.toFixed(2)} mm³ target / ${result.deltaNonTargetMm3.toFixed(2)} mm³ non-target · ${result.cleanupComplete?'Cleanup complete':'Cleanup incomplete'}`);
      }
    });
    setFrozenCusaRunning(false);
    setFrozenCusaPending(false);
  };
  const load = (kind: "openCase" | "createSyntheticCase" | "openListedCase", id?: string) =>
    act(async () => {
      if (!api || fileNavigationBlocked) return;
      const generation = ++caseGeneration.current;
      let source;
      if (kind === 'openListedCase') {
        if (!id) return;
        source = nativeApi?.openListedWorkspace ? await nativeApi.openListedWorkspace(id) : await api.openListedCase?.(id);
      } else {
        source = kind === 'openCase' && nativeApi?.openWorkspace ? await nativeApi.openWorkspace() : await api[kind]();
      }
      if (!source || !mounted.current || generation !== caseGeneration.current) return;
      imaging.invalidate();
      if (isNativeBinding(source)) {
        setPayload(null);
        setCaseData(null);
        setEpisodeVisible(false);
        setCertifiedReplay(null);
        clearProposal();
        clearPrior();
        setWorkbenchTab('anatomy');
        setCasePanel(true);
        const installed=await native.install(source);
        if (!installed||!mounted.current||generation!==caseGeneration.current) return;
        await api.workspaceInstalled?.({caseHash: source.collectionId, caseId: source.document.patient_id});
      } else {
        await installCase(source, api, generation);
      }
      setCasePanel(true);
    });
  const addData=()=>{
    setCasePanel(true);
    if(native.binding)setWorkbenchTab('data');
    else{setNewStudyOpen(true);setWorkbenchTab('cases');}
  };
  const createStudy=async()=>{
    if(!api||fileNavigationBlocked||!newPatient.trim())return;
    native.setMessage('');
    const created=await native.create(newPatient.trim(),newStudyTimepoint);
    if(!created)return;
    imaging.invalidate();
    setPayload(null);setCaseData(null);setError(null);
    await api.workspaceInstalled?.({caseHash:created.collectionId,caseId:created.document.patient_id});
    setNewPatient('');setNewStudyOpen(false);setWorkbenchTab('data');
  };
  const viewPrior = async (proposalId: string) => {
    if (!payload || !caseData || !api || episodeVisible || certifiedReplay || controlsBlocked)
      return;
    clearPrior();
    clearProposal();
    const controller = new AbortController();
    priorRequest.current = controller;
    setPriorLoadingId(proposalId);
    setMessage("Loading selected population prior · Source imaging preserved");
    setError(null);
    try {
      const view = await hydratePriorProposal(
        payload,
        caseData,
        proposalId,
        api,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        priorRequest.current !== controller ||
        activeCaseHash.current !== view.caseHash
      )
        return;
      setPriorView(view);
      setMessage(
        "Population prior shown · alignment review required · not used in route scoring",
      );
    } catch (failure) {
      if (!controller.signal.aborted && priorRequest.current === controller) {
        setMessage("Prior withheld · Source imaging preserved");
        reportError(failure);
      }
    } finally {
      if (priorRequest.current === controller) {
        priorRequest.current = null;
        setPriorLoadingId(null);
      }
    }
  };
  const viewProposal = async (evidenceId: string) => {
    if (!payload || !caseData || !api || episodeVisible || certifiedReplay || controlsBlocked)
      return;
    clearPrior();
    clearProposal();
    const controller = new AbortController();
    proposalRequest.current = controller;
    setProposalLoadingId(evidenceId);
    setMessage(
      "Loading selected brain-envelope estimate · Source imaging preserved",
    );
    setError(null);
    try {
      const view = await hydrateStructuralProposal(
        payload,
        caseData,
        evidenceId,
        api,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        proposalRequest.current !== controller ||
        activeCaseHash.current !== view.caseHash
      )
        return;
      setProposalView(view);
      setMessage(
        "Estimated envelope shown on source MRI · display only · no working anatomy changed",
      );
    } catch (failure) {
      if (
        !controller.signal.aborted &&
        proposalRequest.current === controller
      ) {
        setMessage("Estimate withheld · Source imaging preserved");
        reportError(failure);
      }
    } finally {
      if (proposalRequest.current === controller) {
        proposalRequest.current = null;
        setProposalLoadingId(null);
      }
    }
  };
  const importStructural = (variant: "main" | "nocsf") =>
    act(async () => {
      if (!api?.importStructuralEvidence || !payload) return;
      const source = await api.importStructuralEvidence({
        caseHash: payload.caseHash,
        variant,
      });
      if (source && (await installCase(source, api)))
        setMessage(
          "Structural proposal added locally · review required · working anatomy unchanged",
        );
    });
  const generateNativeAlternatives = () =>
    act(async () => {
      if (!api?.generateNativeRoutes || !payload) return;
      const oldIds = new Set(routes.map((route) => route.route_id));
      const previous = routes.find((route) => route.route_id === routeA);
      const result = await api.generateNativeRoutes({
        caseHash: payload.caseHash,
      });
      if (result.case_hash !== activeCaseHash.current) return;
      installSearch(result);
      const added = result.candidates.filter(
        (route) => !oldIds.has(route.route_id),
      );
      const chosen =
        added.find((route) => route.category === "pareto") ?? added[0];
      if (chosen) {
        setCategory(chosen.category);
        setRouteA(chosen.route_id);
        setRouteB(
          previous?.category === chosen.category
            ? previous.route_id
            : (added.find(
                (route) =>
                  route.route_id !== chosen.route_id &&
                  route.category === chosen.category,
              )?.route_id ?? ""),
        );
      }
      setMessage(
        `${added.length} additional research routes added · original routes preserved · review the new geometry`,
      );
    });
  const save = () =>
    act(async () => {
      if (!api || !payload) return;
      requirePersistableContact(publicContactView);
      requirePersistableContact(familyView);
      requirePersistableEpisode(episodeWorkflow==='aspiration'?displayedEpisodeView:null);
      rehearsal.pause();
      surgical.pauseFullCase();
      surgical.pausePlayback();
      // Read-only archive/prefix inspection never edits the stored action log.
      // Saving that archive must not start full editable replay admission.
      if(surgical.view&&!surgical.result?.verification?.readOnly&&!await surgical.run('inspect'))throw new Error('The recorded surgical state could not be synchronized before saving.');
      const result = await api.saveCase({
        caseHash: payload.caseHash,
        workspace: {
          routeA,
          routeB,
          category,
          visibleLayers,
          overlayOpacity,
          cursor,
          imaging: imaging.snapshot({cursor, visibleLayers, viewer:primaryViewer}),
          ...(rehearsal.viewPreferences ? {rehearsalView:rehearsal.viewPreferences} : {}),
          episodeReplay: episodeWorkflow==='passive'&&passiveView?.source.caseHash===payload.caseHash ? {
            episodeId:passiveView.episode.episodeId,frameIndex:passiveStep,
            visible:episodeVisible&&episodeWorkflow==='passive'&&!imaging.selected,
          } : episodeWorkflow==='aspiration'&&episodeView?.source.caseHash === payload.caseHash ? {
            episodeId: episodeView.episode.episodeId, frameIndex: episodeStep,
            visible: episodeVisible && !imaging.selected,
          } : null,
        },
      });
      if (result?.saved) {
        setMessage(WORKSPACE_SAVED_MESSAGE);
        api.listCases?.().then(setLibraryCases).catch(()=>{});
      }
    });

  useEffect(() => {
    if (!api) return;
    return api.onEvent((event) => {
      if (event.event !== "menuAction" || busy || sourceDialogOpen || comparison.pending || engineStopped || readonly) return;
      if (event.action === "openCase") void load("openCase");
      if (event.action === "saveCase" && (payload||native.binding)) void (native.binding?native.save():save());
    });
  }, [
    api,
    native.binding,native.series,native.state,native.draft,
    busy,sourceDialogOpen,
    engineStopped,
    readonly,
    payload,
    imaging.snapshot,
    imaging.selected,
    episodeView,
    passiveView,
    displayedEpisodeView,
    publicContactView,
    familyView,
    comparison.pending,
    episodeStep,
    passiveStep,
    episodeWorkflow,
    episodeVisible,
    routeA,
    routeB,
    category,
    visibleLayers,
    overlayOpacity,
    cursor,
  ]);

  const available = useMemo(
    () => routes.filter((route) => route.category === category),
    [routes, category],
  );
  const selected = useMemo(
    () => selectComparisonRoutes(routes, routeA, routeB),
    [routes, routeA, routeB],
  );
  const viewerRoutes = useMemo(
    () =>
      selected.map((route) =>
        payload?.frame.startsWith("LPS")
          ? {
              ...route,
              entry_mm: rasPoint(route.entry_mm, payload.frame),
              target_mm: rasPoint(route.target_mm, payload.frame),
              window: {
                ...route.window,
                center_mm: rasPoint(route.window.center_mm, payload.frame),
                normal_inward: rasPoint(
                  route.window.normal_inward,
                  payload.frame,
                ),
              },
              geometry: {
                ...route.geometry,
                failures: route.geometry.failures.map((failure) => ({
                  ...failure,
                  position_mm: rasPoint(failure.position_mm, payload.frame),
                })),
              },
            }
          : route,
      ),
    [selected, payload],
  );
  const viewerReplay = useMemo(
    () =>
      episodeVisible && activeContactView && activeContactView.source.caseHash === caseData?.caseHash
        ? activeContactView.frames[activeContactStep]
        : episodeVisible && episodeWorkflow === "aspiration" && displayedEpisodeView && displayedEpisodeView.source.caseHash === caseData?.caseHash
        ? displayedEpisodeView.frames[displayedEpisodeStep]
        : certifiedReplay && caseData
        ? {
            removedMask: certifiedReplay.mask,
            step: certifiedReplay.result.step,
            stepCount: certifiedReplay.result.stepCount,
            scope: "native-source-grid" as const,
            caseHash: certifiedReplay.result.caseHash,
            shape: caseData.shape,
            affine: certifiedReplay.result.affine,
            independentlyAccepted: true,
            removedTargetVolumeMm3:
              certifiedReplay.result.simulatedRemovedTargetVolumeMm3,
            removedNormalVolumeMm3:
              certifiedReplay.result.simulatedRemovedNormalVolumeMm3,
            residualTargetVolumeMm3:
              certifiedReplay.result.modeledResidualTargetVolumeMm3,
          }
        : null,
    [certifiedReplay, caseData, episodeVisible, displayedEpisodeView, displayedEpisodeStep,episodeWorkflow,activeContactView,activeContactStep],
  );
  const imageEvidence=caseImageEvidence(payload?.metadata);
  const synthetic = imageEvidence.synthetic;
  const dataCase=payload?.metadata.data_case as Record<string,unknown>|undefined;
  const syntheticOnAcquired=imageEvidence.onAcquiredHost;
  const geometryOnBaseline=imageEvidence.geometryOnly;
  const conditionalNotice=conditionalRehearsalNotice(payload?.metadata);
  const alignmentUncertain=(payload?.metadata.workspace_registration as Record<string,unknown>|undefined)?.review_decision==='accepted_for_registered_overlay_inspection_with_alignment_uncertainty';
  const generatedPrimaryImage=imageEvidence.generatedImage;
  const supportGate = researchSupportGate(payload);
  const needsSupport = supportGate.requiresEstimatedSupport;
  const canGenerate =
    !!payload &&
    !!caseData?.compartments.length &&
    !controlsBlocked &&
    !readonly &&
    !supportGate.blocked &&
    (!needsSupport || allowEstimatedSupport);
  const fractionalAnnotation = payload?.metadata.fractional_annotation as
    | Record<string, unknown>
    | undefined;
  const annotationDescription = syntheticOnAcquired ? 'Mixed source annotations, estimates and synthetic geometry' : synthetic ? "Generated engineering geometry" :
    fractionalAnnotation?.derived_provenance === "estimated"
      ? "Threshold-derived annotation"
      : "Supplied annotation";
  const title = synthetic&&!syntheticOnAcquired
    ? "Synthetic access fixture"
    : (payload?.caseId ?? "No case open");

  function changeCategory(value: typeof category) {
    setCategory(value);
    const next = routes.filter((route) => route.category === value);
    setRouteA(next[0]?.route_id ?? "");
    setRouteB(next[1]?.route_id ?? "");
  }

  const hasStudy = !!(native.binding || caseData);
  useEffect(()=>{
    const hash=payload?.caseHash;
    if(!hash||!api?.sandboxWorlds||!isSandboxStart(payload.metadata)){setWorldInfo(null);return;}
    let live=true;
    api.sandboxWorlds({caseHash:hash}).then(info=>{if(live)setWorldInfo(info?{caseHash:hash,...info}:null);}).catch(()=>{if(live)setWorldInfo(null);});
    return()=>{live=false;};
    // An intact head and the prepared field declared on it are one case: the declaration tells them apart.
  },[payload?.caseHash,startEdits?.digest,api]);
  // The first view of an intact head is from outside: the existing "External scalp overview" preset, once per world, on the planned
  // opening and both parked instruments; in the unassisted display on the whole head.
  useEffect(()=>{
    const view=surgical.view,hash=payload?.caseHash;
    if(startInfo?.kind!=='intact'){introViewFor.current=null;return;}
    if(!sandbox||workbenchTab!=='rehearsal'||!view?.operativeExposureV1||!hash||introViewFor.current===hash||!displayedCase)return;
    const neutral=chosenFieldDisplay()==='unassisted';
    const next=scalpOverviewSettings(view,viewerSettings,surgical.previewVolume??surgical.volume??displayedCase,neutral);
    if(!next)return;
    introViewFor.current=hash;
    // A microscope framed when the scene opened may look at the planned opening: unassisted, it is framed anew when it is asked for.
    setViewerSettings(neutral?{...next.settings,microscope:undefined}:next.settings);
    if(next.fit){setCameraMode('anatomy');setCameraFitRequest(request=>request+1);}
  });
  // A loaded case opens its slices at the centre of the supplied target annotation. The unassisted Sandbox opens them at the centre of the scan.
  const scanCentredFor=useRef<string|null>(null);
  useEffect(()=>{
    const hash=payload?.caseHash;
    if(!sandbox){scanCentredFor.current=null;return;}
    if(!hash||!displayedCase||chosenFieldDisplay()!=='unassisted'||scanCentredFor.current===hash)return;
    scanCentredFor.current=hash;
    setCursor(scanCentre(displayedCase));
  },[sandbox,payload?.caseHash,!!displayedCase]);
  const sandboxWorldState = sandbox ? sandboxWorld({hasCase:!!payload,viewingPrepared,studyBound:!!study.binding,opening:openingPrepared,notCached:preparedMissing,openFailed:preparedOpenError,
    savedPackage:!!payload?.artifacts?.surgical_toolbox&&(hasSavedFullCaseBranch(payload.artifacts)||!!savedPracticeEpisode(payload.artifacts))}) : null;
  const sandboxBlocked = sandboxWorldState !== null && sandboxWorldState.kind !== 'ready';
  async function enterSandbox(discardUnsaved = false) {
    setEndSandboxAsk(false); setDiscardRehearsalAsk(false);
    if (sandbox) { setWorkbenchTab('rehearsal'); setCasePanel(true); return; }
    // Rehearse holds the user's own unsaved steps of this field: ask in the app before the Sandbox returns it to the prepared start.
    if (!discardUnsaved && surgical.sandbox.practiceResumed() && payload && api?.sandboxReopen && await api.rehearsalUnsaved?.()) {
      setWorkbenchTab('rehearsal'); setCasePanel(true); setDiscardRehearsalAsk(true); return;
    }
    // A case with an intact head beside its prepared exposure opens the intact head first; any failure falls back to the field in hand.
    const entry = sandboxEntryWorld(worldInfo?.current ?? null, worldInfo?.siblings ?? []);
    if (entry && payload && api?.sandboxSwitchWorld) {
      setMessage('Opening the intact head…');
      keepSandboxOnInstall.current = true;
      try {
        const source = await api.sandboxSwitchWorld({caseHash: payload.caseHash, world: entry}).catch(() => null);
        if (source && await installCase(source, api, ++caseGeneration.current, undefined, undefined, !!study.binding)) {
          if (study.binding) setPreparedField(field => field && {...field, caseHash: source.caseHash});
          resetDisplayToPrimary(); setEpisodeVisible(false); setCertifiedReplay(null); setCameraMode('instruments'); setPreparedMissing(false);
          surgical.sandbox.begin(); setSandbox(true); setWorkbenchTab('rehearsal'); setCasePanel(true); setMessage('');
          return;
        }
        setMessage('The intact head could not be opened. The Sandbox opens the prepared exposure instead.');
      } finally { keepSandboxOnInstall.current = false; }
    }
    resetDisplayToPrimary(); setEpisodeVisible(false); setCertifiedReplay(null); setCameraMode('instruments');
    setPreparedMissing(false);
    surgical.sandbox.begin();
    setSandbox(true); setWorkbenchTab('rehearsal'); setCasePanel(true);
    // Rehearse already resumed this prepared field: the Sandbox needs a fresh resume that retains the prepared start.
    if (surgical.sandbox.practiceResumed() && payload && api?.sandboxReopen) await reopenForSandbox(discardUnsaved);
  }
  /** Switch to the other world of this patient: the session ends (its state is discarded), the sibling start loads and its idle episode starts. */
  async function switchSandboxWorld(world: SandboxWorldId) {
    if (!payload || !api?.sandboxSwitchWorld || openingWorld) return;
    setWorldError(null); setOpeningWorld(world);
    try {
      const why = await surgical.sandbox.end();
      if (why) { setWorldError(`The world was not switched: ${why}`); return; }
      keepSandboxOnInstall.current = true;
      let failure: string | null = null;
      try {
        const source = await api.sandboxSwitchWorld({caseHash: payload.caseHash, world});
        if (source && await installCase(source, api, ++caseGeneration.current, undefined, undefined, !!study.binding)) {
          if (study.binding) setPreparedField(field => field && {...field, caseHash: source.caseHash});
          setWorkbenchTab('rehearsal');
          return;
        }
        failure = source ? 'It could not be shown.' : 'The open workspace changed.';
      } catch (cause) { failure = String(cause); }
      keepSandboxOnInstall.current = false;
      setWorldError(`The ${world === 'intact' ? 'intact head' : 'prepared exposure'} could not be opened. ${failure} This session was discarded; the current world is open again.`);
      await reopenForSandbox();
    } finally { keepSandboxOnInstall.current = false; setOpeningWorld(null); }
  }
  /** Retry after the research engine stopped: restart it, then open the same prepared field again (resumed, its start retained). */
  async function restartSandboxEngine() {
    const failure = await retryAfterEngineExit({restart: () => api!.ping(), reopen: reopenForSandbox});
    if (failure) setSandboxOpenError(failure);
  }
  async function reopenForSandbox(discardUnsaved = false) {
    if (!payload || !api?.sandboxReopen) return;
    setSandboxOpenError(null);
    const generation = ++caseGeneration.current;
    try {
      const reopened = await api.sandboxReopen({caseHash: payload.caseHash, ...(discardUnsaved ? {discardUnsaved: true} : {})});
      if (!reopened) { setSandbox(false); return; }
      if (await installCase(reopened, api, generation, undefined, undefined, !!study.binding)) setWorkbenchTab('rehearsal');
      else if (generation === caseGeneration.current) setSandboxOpenError('The prepared field could not be opened.');
    } catch (cause) { setSandboxOpenError('The prepared field could not be opened. ' + String(cause)); }
  }
  /** Rehearse opens only once the Sandbox ended: the episode stopped and the prepared start restored. A failure keeps the Sandbox. */
  async function endSandboxForRehearse() {
    setEndSandboxError(null);
    const why = await surgical.sandbox.end();
    if (why) { setEndSandboxError(why); return; }
    await api?.setSandboxActive?.(false);
    setEndSandboxAsk(false);
    setSandbox(false);
    resetDisplayToPrimary(); setEpisodeVisible(false); setCertifiedReplay(null); setCameraMode('instruments');
  }
  /** Leave the Sandbox and discard its session: the case is loaded again, so Rehearse starts from the prepared field. */
  async function leaveSandboxDiscarding() {
    setEndSandboxError(null); setSandboxOpenError(null);
    let reopened: CasePayload | null = null, failure: string | null = null;
    const canReopen = !!payload && !!api?.sandboxReopen;
    try { reopened = canReopen ? await api!.sandboxReopen!({caseHash: payload!.caseHash}) : null; } catch (cause) { failure = String(cause); }
    if (canReopen && !reopened && !failure) return; // the unsaved-work prompt was declined: the Sandbox stays
    await api?.setSandboxActive?.(false);
    setEndSandboxAsk(false); setSandbox(false);
    resetDisplayToPrimary(); setEpisodeVisible(false); setCertifiedReplay(null); setCameraMode('instruments');
    if (reopened && api) await installCase(reopened, api, ++caseGeneration.current, undefined, undefined, !!study.binding);
    else setMessage(failure ? `Left the Sandbox. The case could not be reloaded (${failure}); open it again from Cases.` : 'Left the Sandbox.');
  }
  const libraryOpen = workbenchTab === 'cases' || (!hasStudy && (workbenchTab === 'anatomy' || workbenchTab === 'data'));
  const sandboxShowing = sandbox && workbenchTab === 'rehearsal';
  const activeTab = libraryOpen ? 'cases' : sandboxShowing ? 'sandbox' : workbenchTab;
  const preparedReference=viewingPrepared?study.binding?.document.series.find(scan=>scan.id===study.binding?.document.reference_series):undefined;
  const savedPreparedScan=viewingPrepared?payload?.artifacts?.preparedStudyScan:undefined;
  const patientId = (viewingPrepared?study.binding:native.binding)?.document.patient_id ?? replayReceipt?.patientId ??
    (viewingPrepared&&typeof payload?.metadata.patient_id==='string'?payload.metadata.patient_id:caseData?.caseId) ?? null;
  const scanName = preparedReference?scanLabel(preparedReference):typeof savedPreparedScan==='string'?savedPreparedScan:showEngineRecording?'Engine playback':native.binding ? scanLabel(native.binding.document.series.find(s => s.id === native.series) ?? {id: '', modality: 'Study'})
    : displayedSource ? String(displayedSource.metadata.selected_modality ?? 'Source imaging') : '';
  const inspectorName = {cases: 'Cases', data: 'Scans', anatomy: 'Anatomy', research: native.binding ? 'Planning' : 'Case evidence', rehearsal: sandbox ? 'Sandbox' : 'Rehearsal'}[workbenchTab];

  return (
    <div data-native-series={native.binding?native.series:undefined} data-native-view-state={native.binding?JSON.stringify(native.viewState):undefined} className={`app-shell poc-workbench ${native.binding?"native-workspace":""} ${libraryOpen?"library-open":""} ${workbenchTab === "research" && !native.binding ? "research-open" : "anatomy-only"} ${casePanel ? "" : "case-panel-collapsed"}`}>
      {sourceInspectionOpen&&payload&&nativeApi&&<NativeWallSourceDialog api={nativeApi} caseHash={payload.caseHash}
        close={()=>setSourceInspectionOpen(false)}/>}
      {vesselField&&nativeApi&&<NativeVesselFieldDialog api={nativeApi} request={vesselField} close={()=>setVesselField(null)}/>}
      <header className="app-header">
        <div className="brand">
          <Logo />
          <span>
            Ressection<span className="brand-light">Lab</span>
          </span>
        </div>
        {hasStudy && <div className="workspace-heading">
          <WorkspaceBreadcrumb caseId={patientId}/>
          {scanName && <h2>{scanName}</h2>}
        </div>}
        <div className="header-spacer" />
        {!libraryOpen && !casePanel && <button className="header-button" aria-label="Show case panel" aria-controls="case-evidence-panel" onClick={()=>setCasePanel(true)}><PanelLeftOpen size={16}/> Inspector</button>}
        {!libraryOpen && <>
        <button
          className="header-button"
          onClick={() => load("openCase")}
          disabled={fileNavigationBlocked}
        >
          <FolderOpen size={15} />
          <span>Open</span>
          <kbd>{navigator.platform.startsWith('Mac') ? '⌘O' : 'Ctrl+O'}</kbd>
        </button>
        {!sandboxShowing&&<button
          className="header-button"
          onClick={addData}
          disabled={fileNavigationBlocked||native.binding?.readOnlyStudy}
        >
          <ArrowUpFromLine size={15} />
          <span>Add data</span>
        </button>}
        </>}
        {hasStudy && !sandboxShowing && <button
          className="header-button save-button"
          onClick={native.binding?()=>native.save():save}
          title={showEngineRecording?'Save recorded procedure and playback position':native.binding?'Save native study and plan':undefined}
          disabled={(!payload&&!native.binding) || busy || sourceDialogOpen || !!native.draft || engineStopped || readonly || native.binding?.readOnlyStudy}
        >
          <ArrowDownToLine size={15} />
          <span>Save</span>
        </button>}
      </header>

      <nav className="navigation-rail" aria-label="Workspace navigation">
        {([
          {id: 'cases', label: 'Cases', name: 'Cases', icon: Files},
          {id: 'data', label: 'Scans', name: 'Scans', icon: Scan},
          {id: 'anatomy', label: 'Anatomy', name: '3D workspace', icon: Layers3},
          ...(study.binding&&!native.binding?.readOnlyStudy ? [{id: 'research' as const, label: 'Plan', name: 'Plan & compare', icon: Waypoints}] : []),
          ...(!native.binding?.readOnlyStudy ? [{id: 'rehearsal' as const, label: 'Rehearse', name: 'Rehearse', icon: Orbit},
            {id: 'sandbox' as const, label: 'Sandbox', name: 'Sandbox', icon: Shapes}] : []),
        ] as const).map(item => <button key={item.id}
          className={`rail-button ${activeTab === item.id ? 'selected' : ''}`}
          aria-label={item.name} aria-current={activeTab === item.id ? 'page' : undefined}
          title={planningEditsPending && workbenchTab==='research' && item.id!=='research' ? 'Save or discard the approach edits first' : item.name}
          disabled={(!hasStudy && (item.id === 'data' || item.id === 'anatomy')) ||
            (native.scanPreview && (item.id==='research'||item.id==='rehearsal'||item.id==='sandbox')) ||
            (planningEditsPending && workbenchTab==='research' && item.id!=='research')}
          onClick={() => {
            if (item.id === 'sandbox') { void enterSandbox(); return; }
            if (item.id === 'rehearsal' && sandbox && !sandboxSource) setSandbox(false);
            else if (item.id === 'rehearsal' && sandbox) {
              // One mode at a time: the Sandbox session ends first, so none of its state or controls leak into Rehearse.
              setWorkbenchTab('rehearsal'); setCasePanel(true); setEndSandboxAsk(true); return;
            }
            if (item.id === 'rehearsal') {
              if(native.binding && workbenchTab!=='rehearsal')setOperativeKey(operativeIssue?null:routeKey);
              resetDisplayToPrimary();
              setEpisodeVisible(false);
              setCertifiedReplay(null);
              setCameraMode('instruments');
            } else rehearsal.hide();
            setWorkbenchTab(item.id);
            setCasePanel(true);
          }}>
          <item.icon size={21}/><span>{item.label}</span>
        </button>)}
        <div className="rail-spacer" />
        {!native.binding&&<button className={`rail-button ${workbenchTab==='research'?'selected':''}`} aria-label="Advanced research workflows"
          title="Earlier experimental workflows" onClick={()=>{setWorkbenchTab('research');setCasePanel(true)}}><FlaskConical size={18}/><span>Research</span></button>}

      </nav>

      {libraryOpen && <main className="library-surface" aria-label="Case library">
        <CaseLibraryPanel cases={libraryCases} busy={fileNavigationBlocked || choosingLibrary}
          loading={loadingLibrary || choosingLibrary} onBrowse={() => load('openCase')}
          libraryFolder={libraryFolder} libraryError={libraryError}
          onChooseLibrary={api?.chooseCaseLibrary ? () => void chooseCaseLibrary() : undefined}
          onOpen={id => void load('openListedCase', id)}
          newStudyControl={<button className="outline-button" disabled={fileNavigationBlocked} onClick={() => setNewStudyOpen(true)}>
            <FolderPlus size={16}/> New patient study
          </button>}/>
      </main>}
      <Dialog.Root open={newStudyOpen} onOpenChange={setNewStudyOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="dialog-overlay"/>
          <Dialog.Content className="study-dialog">
            <div className="study-dialog-heading">
              <Dialog.Title>New patient study</Dialog.Title>
              <Dialog.Close className="icon-button" aria-label="Close new study"><X size={17}/></Dialog.Close>
            </div>
            <Dialog.Description>Choose a patient ID and timepoint for the scans in this study.</Dialog.Description>
            <form onSubmit={event => {event.preventDefault(); void act(createStudy);}}>
              <label>Patient ID<input aria-label="New patient ID" value={newPatient} onChange={e=>setNewPatient(e.target.value)}/></label>
              <label>Study timepoint<select aria-label="New study timepoint" value={newStudyTimepoint} onChange={e=>setNewStudyTimepoint(e.target.value)}>
                <option value="preoperative">Pre-op</option><option value="postoperative">Post-op</option>
                <option value="source-session-unknown">Unspecified timepoint</option>
              </select></label>
              {native.message && !native.binding && <p role="status">{native.message}</p>}
              <div className="study-dialog-actions">
                <Dialog.Close asChild><button type="button" className="outline-button">Cancel</button></Dialog.Close>
                <button className="primary-button" disabled={fileNavigationBlocked || !newPatient.trim()}>Create study…</button>
              </div>
            </form>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
      {!libraryOpen && <aside className="case-panel" id="case-evidence-panel" aria-label={inspectorName}>
        <div className="inspector-title"><h2>{inspectorName}</h2>
          <button className="icon-button" aria-label="Collapse case panel" onClick={()=>setCasePanel(false)}><PanelLeftClose size={16}/></button>
        </div>
        {conditionalNotice&&<p className="poc-caution" role="status">{conditionalNotice}</p>}
        {alignmentUncertain&&<p className="poc-caution" role="status">Derived MRA alignment is reviewed for overlays with unresolved quantitative accuracy. Precise navigation and clinical vascular clearance are unsupported; skull CT is unavailable.</p>}
        {workbenchTab==='rehearsal'?<>
          {!sandbox&&discardRehearsalAsk&&<section className="operative-inspector sandbox-end-ask" role="alert" aria-label="Open the Sandbox">
            <p>Opening the Sandbox returns this field to its prepared start. Your unsaved rehearsal steps will be discarded.</p>
            <div className="surgical-actions"><button className="primary-button" onClick={()=>void enterSandbox(true)}>Discard and open Sandbox</button>
              <button onClick={()=>setDiscardRehearsalAsk(false)}>Keep rehearsing</button></div></section>}
          {sandbox&&endSandboxAsk&&sandboxSource&&<section className="operative-inspector sandbox-end-ask" role="alert" aria-label="End the Sandbox">
            <p>Rehearse and the Sandbox do not share a session. Ending the Sandbox returns its prepared start and discards everything done in it.</p>
            {endSandboxError&&<p role="alert" className="surgical-error">The Sandbox could not be ended: {endSandboxError}</p>}
            <div className="surgical-actions"><button className="primary-button" disabled={surgical.sandbox.ending} onClick={()=>void endSandboxForRehearse()}>{endSandboxError?'Try again':'End Sandbox and open Rehearse'}</button>
              {endSandboxError&&<button disabled={surgical.sandbox.ending} onClick={()=>void leaveSandboxDiscarding()}>Leave anyway (discard the Sandbox session)</button>}
              <button onClick={()=>{setEndSandboxAsk(false);setEndSandboxError(null);}}>Keep Sandbox</button></div></section>}
          {sandboxBlocked&&sandboxWorldState?<section className="operative-inspector sandbox-empty" aria-label="Sandbox"><h2>Sandbox</h2>
            <p role={sandboxWorldState.kind==='failed'?'alert':'status'}>{sandboxWorldState.message}</p>
            {sandboxWorldState.kind==='empty'&&sandboxWorldState.offersPlan&&<button className="outline-button" onClick={()=>{setSandbox(false);setWorkbenchTab('research');setCasePanel(true);}}>Open Plan</button>}
            {sandboxWorldState.kind==='failed'&&<div className="surgical-actions"><button onClick={()=>retryPreparedOpen(attempt=>attempt+1)}>Retry</button>
              <button onClick={()=>setSandbox(false)}>Leave Sandbox</button></div>}
          </section>:sandbox&&sandboxOpenError?<section className="operative-inspector sandbox-fault" role="alert" aria-label="Sandbox problem"><h2>Sandbox</h2>
            <p><strong>{sandboxOpenError}</strong></p>
            <div className="surgical-actions"><button onClick={()=>void reopenForSandbox()}>Retry</button><button onClick={()=>void leaveSandboxDiscarding()}>Leave Sandbox</button></div>
          </section>:openingPrepared&&!viewingPrepared?<section className="operative-inspector"><p role="status">Opening the rehearsal field…</p></section>:native.binding ? <>
            {preparedOpenError&&<section className="operative-inspector"><p role="status">The prepared field could not be opened.</p>
              <button onClick={()=>retryPreparedOpen(attempt=>attempt+1)}>Try again</button></section>}
            {!showOperative&&<EnvironmentPreparationPanel key={native.binding.collectionId+"/"+native.binding.document.snapshot_id+"/"+!!native.planning.rehearsalOptions+"/"+routeKey}
              approach={!operativeIssue&&nativeRoute?.targetLayerId?{approachId:nativeRoute.id,parameterHash:nativeRoute.parameterHash,measurementHash:nativeRoute.measurementHash,
                targetLayerId:nativeRoute.targetLayerId,snapshotId:nativeRoute.sourceSnapshotId}:undefined}
              routeName={nativeRoute?.name} measurements={nativeRoute?.measurements}
              binding={native.binding} options={native.planning.rehearsalOptions} busy={busy||native.scanPreview||!!native.draft||planningEditsPending}
              sourceEditing={!!native.draft||planningEditsPending}
              patientCursor={native.patientFrameReady?native.state.cursor:null} onAnatomy={()=>setWorkbenchTab('data')} onPrepare={async (options,sourceIsCurrent)=>{
                if(!api?.prepareSurgicalEnvironment)throw Error('Restart the app to load environment preparation.');
                const generation=++caseGeneration.current;
                const prepared=await api.prepareSurgicalEnvironment(options);
                if(prepared&&await installCase(prepared,api,generation,undefined,sourceIsCurrent))setWorkbenchTab('rehearsal');
              }}/>}
            <section className="operative-inspector">
              <h2>Selected approach</h2>
              {nativeRoute&&<strong>{nativeRoute.name}</strong>}
              {native.planning.loading?<p role="status">Loading saved approaches…</p>:operativeIssue?<p>{operativeIssue}</p>:native.draft?<p>Finish the anatomy correction to preview this approach.</p>:<>
                <p>{native.binding.document.layers.find(l=>l.id===nativeRoute?.targetLayerId)?.label} · {nativeRoute?.measurements?.lengthMm.toFixed(1)} mm path</p>
                {showOperative?<p>The animation uses the selected path and tissue labels. Displacement and aspiration illustrate the tool actions. Tissue response and outcomes remain unassessed.</p>
                  :<button className="primary-button" onClick={openOperative}>Preview operative steps</button>}
              </>}
              <button onClick={()=>setWorkbenchTab('research')}>{showOperative?'Return to plan':'Open plan'}</button>
              {showOperative&&<button onClick={()=>setOperativeKey(null)}>Open instrument environment</button>}
              {api?.openBoundSurgicalReplay&&<div>
                <button disabled={busy||!!native.draft||planningEditsPending||!native.planning.activeTargetLayerId}
                  onClick={()=>void act(async()=>{
                    if(!currentSelection||!selectionKey)return;
                    const {collectionId,snapshotId,targetLayerId,route}=currentSelection;
                    const generation=++caseGeneration.current;
                    const replay=await api.openBoundSurgicalReplay!({collectionId,snapshotId,targetLayerId,
                      ...(route?{approachId:route.id}:{})});
                    if(!replay||latestSelectionKey.current!==selectionKey||generation!==caseGeneration.current)return;
                    if(!recordingMatchesStudy(replay.verifiedStudyReplay,replay.caseHash,currentSelection))
                      throw Error('The recorded patient, target or approach differs from the current plan.');
                    await installCase(replay,api,generation,selectionKey);
                  })}>Open recorded engine episode</button>
                <p className="surgical-note">{native.planning.activeTargetLayerId?
                  'Checks the recorded instruments and actions against this study revision and target. A new procedure requires reviewed brainstem, cerebellum, entry, compartment and instrument-workspace evidence.':
                  'Select a treatment target in Plan to check an engine recording.'}</p>
              </div>}
            </section>
            {api?.compareBoundSurgicalReplays&&currentSelection&&<RecordedStrategyComparison
              key={JSON.stringify([currentSelection.collectionId,currentSelection.snapshotId,currentSelection.targetLayerId,
                native.planning.approaches.map(route=>[route.id,route.measurementHash,route.assessmentStatus])])}
              compare={api.compareBoundSurgicalReplays} disabled={busy||!!native.draft||planningEditsPending||native.planning.pending}
              request={{collectionId:currentSelection.collectionId,snapshotId:currentSelection.snapshotId,targetLayerId:currentSelection.targetLayerId}}/>}
          </> : <>
            {!sandbox&&nativeApi?.inspectNativeWallSource&&nativeWallSource?.schema==='resectionlab.patient-native-wall.v1'&&
              <button className="outline-button" disabled={fileNavigationBlocked||!surgical.view||surgical.displayPending} onClick={()=>{
                surgical.pausePlayback();surgical.pauseFullCase();setSourceInspectionOpen(true);
              }}>Inspect source study</button>}
            {showEngineRecording&&replayReceipt&&<section className="operative-inspector engine-recording-info" aria-label="Source-verified recorded episode">
              <h2>{viewingStudyRecording?'Study-linked recording':'Saved procedural recording'}</h2>
              <strong>{replayReceipt.recordedApproach?.name??'Recorded engine episode'}</strong>
              <p>{replayReceipt.actions} recorded actions · read only</p>
              {!replayReceipt.recordedApproach&&<p>This archive records its own tool path. Its geometry has no saved link to a selected planning approach.</p>}
              {!replayReceipt.actionGenerator&&<p>The archive does not identify its action generator.</p>}
              {viewingStudyRecording&&<button onClick={()=>setWorkbenchTab('research')}>Return to plan</button>}
              <details><summary>Recording and save details</summary>
                <p>Save stores the engine episode and timeline position. Save the native study from Plan to retain the editable approaches.</p>
                <p>Study {replayReceipt.sourceSnapshotId}</p><p>Target {replayReceipt.targetLayerId}</p>
                <p>Branch {replayReceipt.branchId} · endpoint {replayReceipt.endpointStateId}</p>
                <p>Instrument catalog {replayReceipt.instrumentCatalogHash}</p>
                {payload?.verifiedTargetSampling&&<p>Native annotation {Number(payload.verifiedTargetSampling.nativeAnnotationMm3.toFixed(2))} mm³
                  {' · '}{payload.verifiedTargetSampling.nativeGridSpacingMm.map(n=>+n.toFixed(3)).join(' × ')} mm.
                  Engine mask {Number(payload.verifiedTargetSampling.engineAnnotationMm3.toFixed(2))} mm³
                  {' · '}{payload.verifiedTargetSampling.engineGridSpacingMm.map(n=>+n.toFixed(3)).join(' × ')} mm.</p>}
              </details>
            </section>}
            {!viewingPrepared&&!payload?.artifacts?.nativeStudyReplay&&<details className="rehearsal-environment"><summary>Environment · {rehearsalModel==='standard'?'standard':'legacy'}</summary><label className="rehearsal-model">Rehearsal model<select aria-label="Rehearsal model" value={rehearsalModel} onChange={e=>{rehearsal.pause();surgical.cancel();setRehearsalModel(e.target.value as typeof rehearsalModel)}}><option value="standard">Standard instrument environment</option><option value="legacy">Legacy bounded episode</option></select></label></details>}
            {rehearsalModel==='standard'?<>
              {frozenCusaRunning&&<button onClick={()=>void api?.cancelFrozenCusa?.()}>Cancel frozen policy execution</button>}<fieldset disabled={frozenCusaPending} style={{border:0,padding:0,margin:0,minWidth:0}}><SurgicalPanel c={surgical} preparedEntry={viewingPrepared} sandbox={sandbox&&viewingPrepared} start={startInfo} world={sandbox&&startInfo?{options:worldInfo&&worldInfo.caseHash===payload?.caseHash?sandboxWorldOptions(worldInfo.current,worldInfo.siblings):[],start:startInfo,opening:openingWorld,error:worldError,onSwitch:world=>void switchSandboxWorld(world)}:null} onLeaveSandbox={()=>void leaveSandboxDiscarding()} onRestartSandboxEngine={()=>void restartSandboxEngine()} studyRecording={!!payload?.artifacts?.nativeStudyReplay} planningCursor={displayedCursor} onPlanningCursor={point=>{if(imaging.selected)imaging.setCursor(point);else setCursor(point);}} inspectionNotice={inspectionNotice(viewerSettings)} onRunFrozenCusa={api?.executeFrozenCusa?executeFrozenCusa:undefined} onRunFrozenSector={api?.executeFrozenCusa?(method=>executeFrozenCusa(method,'sector')):undefined} frozenCusaPending={frozenCusaPending} learningReport={payload?.artifacts?.patient_rescue_learning} executionReport={payload?.artifacts?.patient_rescue_ppo_bc??payload?.artifacts?.patient_rescue_bc} cusaLearning={payload?.artifacts?.surgical_toolbox} microscopeControls={<><SurgeonViewControls c={surgical} sourceVolume={surgical.previewVolume??surgical.volume??displayedCase} settings={viewerSettings} onSettings={setViewerSettings} onFitAnatomy={()=>{setCameraMode('anatomy');setCameraFitRequest(request=>request+1);}}/>{viewerSettings.operativeView!=='surgeon'&&<SurgicalCloseViewControls c={surgical} source={displayedCase} settings={viewerSettings} cursor={displayedCursor} onSettings={setViewerSettings} onCursor={point=>{if(imaging.selected&&point)imaging.setCursor(point);else setCursor(point);}} onFitAnatomy={()=>{setCameraMode('anatomy');setCameraFitRequest(request=>request+1);}}/>}</>} fieldDisplayControls={<label><input type="checkbox" checked={viewerSettings.smoothSurfaces!==false} onChange={e=>setViewerSettings({...viewerSettings,smoothSurfaces:e.target.checked})}/>Smooth 3D surfaces</label>} onFrameField={()=>{if(surgical.view){const field=operativeFieldFrame(surgical.view,imaging.selected?null:annotationCenterMm,viewerSettings,displayedCase);if(field){if(imaging.selected)imaging.setCursor(field.center);else setCursor(field.center);setViewerSettings(field.settings);setMessage(field.anchor==='target'?'Framed supplied annotation.':'Framed accepted instrument in source scan.');}else setMessage('No accepted instrument or supplied annotation lies within this source scan.');}}} anatomyControls={!!surgical.view&&<details className="rehearsal-anatomy"><summary>Anatomy visibility and appearance</summary><button onClick={()=>setViewerSettings(rehearsalPresentation(surgical.view!.scene.regions,viewerSettings))}>Reference appearance</button>
                {rehearsalAnatomy}
              </details>} onImport={async options=>{if(api?.importSurgicalScene){const imported=await api.importSurgicalScene(options);if(imported&&await installCase(imported,api))setWorkbenchTab('rehearsal')}}} available={!!displayedCase} onFixture={()=>void act(async()=>{if(api?.createSurgicalFixture){const fixture=await api.createSurgicalFixture();if(fixture&&await installCase(fixture,api))setWorkbenchTab('rehearsal')}})}/></fieldset>

            </>:<RehearsalPanel controller={rehearsal} unavailableReason={rehearsalUnavailable}/>}
          </>}
        </>:native.binding?<>
          {workbenchTab==='research'?<><NativeRehearsalPlan plan={rehearsalPlan}/>
            <NativeApproachPanel workspace={native} onPreview={openOperative} onEditStateChange={setPlanningEditsPending}/></>:<NativeSidebar workspace={native} tab={workbenchTab==='data'?'data':'anatomy'}
            onOpenAnatomy={()=>setWorkbenchTab('anatomy')} onOpenPlan={()=>setWorkbenchTab('research')} onOpenScans={()=>setWorkbenchTab('data')}
            onInspectVessel={setVesselField}/>}
        </>:<>
        {workbenchTab!=="research" && <>
            <h1 title={title}>{title}</h1><p className="case-subtitle">{displayedSource ? String(displayedSource.metadata.selected_modality??'Source image') : 'Open a case to begin'}</p>
            {typeof displayedSource?.metadata.observation_role==='string'&&displayedSource.metadata.observation_role.startsWith('baseline_reference')&&<p role="status">Baseline reference acquisition · before synthetic tumor insertion.</p>}
            {workbenchTab==='data' && payload && displayedSource && <WorkbenchDataPanel source={payload} displayed={displayedSource} series={imaging.series} selectedId={imaging.selectedId}
              busy={busy||engineStopped} api={api} onSelect={imaging.select} onImport={request=>void act(()=>imaging.importSeries(request))}
              settings={primaryViewer} onSettingsChange={setPrimaryViewer}/>}
            {workbenchTab==='anatomy' && <>
              {payload && <label className="poc-scan-selector">Source scan<select aria-label="Source scan" value={imaging.selectedId??''} disabled={busy}
                onChange={e=>imaging.select(e.target.value||null)}><option value="">{String(payload.metadata.selected_modality??'Reference image')} · reference</option>
                {imaging.series.map(s=><option key={s.descriptor.seriesId} value={s.descriptor.seriesId}>{displaySeriesLabel(s.descriptor)}</option>)}</select></label>}
              <AnatomyPanel layers={(displayedCase?.compartments??[]).map(layer=>({...layer,label:(displayedSource?.metadata.anatomy_layers as Record<string,{label?:string}>|undefined)?.[layer.name]?.label,provenance:anatomyDescription(caseLayerEvidence(displayedSource?.metadata,layer.name) as AnatomyRecord|undefined,imaging.selected?.descriptor.annotationKind==='estimated'?'Model estimate':annotationDescription)}))}
                visibleLayers={displayedLayers} onVisibilityChange={setDisplayedLayers} settings={viewerSettings} onSettingsChange={setViewerSettings}
                missingStructures={Array.isArray(displayedSource?.metadata.missing_anatomy)?displayedSource.metadata.missing_anatomy as string[]:['Skull','Vessels','Brain structures'].filter(name=>!displayedCase?.compartments.some(layer=>{
                  const kind=(displayedSource?.metadata.anatomy_layers as Record<string,{kind?:string}>|undefined)?.[layer.name]?.kind?.toLowerCase();
                  const kinds=name==='Skull'?['skull','bone']:name==='Vessels'?['vessel','vessels','artery','vein','sinus']:['brain','soft_tissue'];
                  const named=name==='Vessels'?/vessel|artery|arterial|vein|venous|sinus/i.test(layer.name):layer.name.toLowerCase().includes(name==='Brain structures'?'brain':name.toLowerCase());
                  return (kind!==undefined&&kinds.includes(kind))||named;
                }))}
                provenanceLabel="Cached masks · no inference on view changes"/>
              <AnnotationCenterButton center={imaging.selected?null:annotationCenterMm} onCenter={setCursor}/>
              <button className="text-button" onClick={()=>setWorkbenchTab('data')}>Source files & registration <ChevronRight size={13}/></button>
              <p className="muted-note poc-research-note">Research estimates. Missing structures are unassessed.</p>
            </>}
        </>}
        {workbenchTab==="research" && <>

        <h1>{title}</h1>
        <p className="case-subtitle">
          {displayedSource
            ? displayedSource.metadata.is_synthetic
              ? syntheticOnAcquired?(geometryOnBaseline?'Synthetic target on acquired baseline image · geometry only':'Synthetic MRI appearance on acquired anatomy · engineering scenario'):"Geometry demonstration · no patient data"
              : displayedSource.compartments.length > 0
                ? "Annotation-assisted structural workspace"
                : "Source-image workspace · no target annotations"
            : "A focused workspace for inspecting anatomy and candidate routes."}
        </p>
        {payload?.metadata.primary_source_equivalence === "unverified" && (
          <span className="source-badge">
            <CircleDot size={11} /> Public mirror · source match unverified
          </span>
        )}
        {!payload && (
          <button
            className="outline-button demo-button"
            onClick={() => setPlanningTab("episode")}
            disabled={!api || readonly || controlsBlocked}
          >
            <FlaskConical size={15} /> Open generated episode
          </button>
        )}
        {imaging.selected && <section className="control-section" aria-label="Saved model diagnostic">
          <h2>Saved diagnostic</h2>
          <p className="muted-note">Select the prepared atlas T1c, then load its saved diagnostic. This layer is unreviewed, temporary and excluded from planning.</p>
          <button className="outline-button" disabled={busy || engineStopped || readonly || !api?.importDiagnosticLayer || !engineOperations.has("importDiagnosticLayer")}
            onClick={()=>void diagnostic.load()}>{diagnostic.pending ? "Loading diagnostic…" : "Load diagnostic"}</button>
          {diagnostic.view && <><p className="muted-note">Coral contour: model-positive candidate. Neutral hatching: unknown output coverage. Covered negatives leave the MRI unchanged.</p>
            <button className="text-button" onClick={diagnostic.clear}>Remove diagnostic layer</button></>}
          {diagnostic.error && <p role="alert" className="muted-note">{diagnostic.error}</p>}
        </section>}
        {payload && <ImagingWorkspacePanel caseHash={payload.caseHash} series={imaging.series} selectedId={imaging.selectedId}
          busy={busy || engineStopped} importAvailable={!!api?.importDisplaySeries && engineOperations.has("importDisplaySeries") && !readonly}
          onSelect={imaging.select} onImport={request => void act(() => imaging.importSeries(request))} />}
        <section className="case-section">
          <h2>
            Displayed image <span>{displayedSource ? "01" : "—"}</span>
          </h2>
          <div className="sequence-card">
            <span className="sequence-icon">
              <Scan size={19} />
            </span>
            <div>
              <strong>
                {displayedSource
                  ? String(
                      display.primaryOverlaysPermitted&&generatedPrimaryImage ? (syntheticOnAcquired?"Acquired image · generated tumour signal":"Generated image signal") : imaging.selected?.descriptor.modality ?? displayedSource.metadata.selected_modality ?? "Structural MRI",
                    )
                  : "No MRI loaded"}
              </strong>
              <p>
                {displayedSource
                  ? `${displayedSource.shape.join(" × ")} voxels`
                  : "NIfTI source volume"}
              </p>
            </div>
            {displayedSource && <Check size={13} className="subtle-check" />}
          </div>
          {displayedSource && (
            <p className="grid-note">
              {displayedSource.spacingMm
                .map((value) => `${value.toFixed(1)}`)
                .join(" × ")}{" "}
              mm · {displayedSource.frame}
            </p>
          )}
          {displayedSource?.metadata.source_anatomy_review === "not_planning_accepted" && (
            <p className="muted-note" role="note">
              Source-reported coordinates. Anatomical orientation and planning suitability remain unreviewed.
            </p>
          )}
        </section>
        <section className="case-section">
          <h2>
            {imaging.selected ? (imaging.selected.descriptor.annotationKind === "estimated" ? "Estimated labels · display only" : "Source labels · display only") : (publicContactView || familyView) ? "Fixture background annotations" : "Target annotations"}{" "}
            <span>
              {displayedCase?.compartments.length.toString().padStart(2, "0") ?? "—"}
            </span>
          </h2>
          {(publicContactView || familyView) && !imaging.selected && <p className="muted-note">These fixture annotations are unused by the contact reward. The public goal has its own marker.</p>}
          <AnnotationCenterButton
            center={imaging.selected ? null : annotationCenterMm}
            onCenter={setCursor}
          />
          {displayedCase?.compartments.filter(layer=>vesselDerivedParent(layer.name)===null).map((layer) => (
            <label className="layer-row" key={layer.name}>
              <input
                type="checkbox"
                checked={displayedLayers[layer.name] ?? false}
                onChange={(event) =>
                  setDisplayedLayers({
                    ...displayedLayers,
                    [layer.name]: event.target.checked,
                  })
                }
              />
              <span
                className="layer-swatch"
                style={{ background: layer.color }}
              />
              <div>
                <strong>{readableName(layer.name)}</strong>
                <span>
                  {((layer.volumeMm3??0) / 1000).toFixed(2)} mL ·{" "}
                  {imaging.selected ? imaging.selected.descriptor.annotationKind : annotationDescription.toLowerCase()}
                </span>
              </div>
            </label>
          ))}
          {!displayedCase?.compartments.length && (
            <p className="muted-note">
              Import a supplied mask to inspect its target compartments.
            </p>
          )}
          <div className="opacity-control">
            <label htmlFor="opacity">
              {diagnostic.view ? "Diagnostic opacity" : "Overlay opacity"} <span>{Math.round(overlayOpacity * 100)}%</span>
            </label>
            <input
              id="opacity"
              type="range"
              min="0"
              max="0.75"
              step="0.01"
              value={overlayOpacity}
              onChange={(event) =>
                setOverlayOpacity(Number(event.target.value))
              }
              disabled={!caseData}
            />
          </div>
        </section>
        <StructuralEvidenceInventory
          evidence={payload?.structuralEvidence ?? []}
          inspection={{
            selectedId: proposalView?.evidenceId,
            loadingId: proposalLoadingId ?? undefined,
            disabled: controlsBlocked || episodeVisible || !!certifiedReplay,
            onSelect: (id) => void viewProposal(id),
            onClear: restoreSourceView,
            outsideCount: proposalView?.annotationOutsideVoxelCount,
            onOutside: proposalView?.outsideAnnotationPointMm
              ? () => setCursor(proposalView.outsideAnnotationPointMm)
              : undefined,
          }}
        />
        {!!payload?.structuralEvidence?.length && certifiedReplay && (
          <p className="proposal-mode-hint">
            Return to source view to inspect structural estimates.
          </p>
        )}
        <PriorInventory
          items={payload?.priorProposals ?? []}
          selected={priorView}
          loadingId={priorLoadingId}
          disabled={controlsBlocked || episodeVisible || !!certifiedReplay}
          onSelect={(id) => void viewPrior(id)}
          onClear={restoreSourceView}
          cursor={cursor}
        />
        {!payload?.priorProposals?.length && (
          <section className="case-section functional-section">
            <h2>Functional evidence</h2>
            <div className="evidence-line">
              <span>Motor network</span>
              <span className="unassessed-pill">Unassessed</span>
            </div>
            <div className="evidence-line">
              <span>Language network</span>
              <span className="unassessed-pill">Unassessed</span>
            </div>
            <p className="muted-note">
              Missing evidence remains unknown. Population priors require
              registration and review.
            </p>
          </section>
        )}
        <div className="case-panel-bottom">
          <EvidenceDrawer
            caseData={payload}
            routes={selected}
            canImport={
              !!api?.importStructuralEvidence &&
              engineOperations.has("importStructuralEvidence") &&
              !controlsBlocked &&
              !readonly
            }
            onImport={importStructural}
            priorView={priorView}
          />
          <div className="local-note">
            <span className="status-dot" />
            {readonly
              ? "Read-only public-case preview"
              : "Local processing · source preserved"}
          </div>
        </div>
        </>}
        </>}
      </aside>}

      <main className="anatomy-panel" hidden={libraryOpen} aria-label="Imaging workspace">
        {workbenchTab==='research' && <div className="planning-framing">
          <div
            className="view-presets"
            role="group"
            aria-label="Camera framing"
          >
            <button
              className={cameraMode === "anatomy" ? "active" : ""}
              onClick={() => {setCameraMode("anatomy");setCameraFitRequest(value=>value+1);}}
              aria-pressed={cameraMode === "anatomy"}
            >
              <Focus size={14} /> Focus anatomy
            </button>
            <button
              className={cameraMode === "instruments" ? "active" : ""}
              onClick={() => {setCameraMode("instruments");setCameraFitRequest(value=>value+1);}}
              aria-pressed={cameraMode === "instruments"}
            >
              <Expand size={14} /> Fit instruments
            </button>
          </div>
        </div>}
        {priorView && (
          <div className="prior-view-notice">
            <span className="prior-population-badge">Population prior</span>
            <div>
              <strong>{priorView.title}</strong>
              <span>
                Alignment review required · inspection only · not used in route
                scoring
              </span>
            </div>
            <button className="text-button" onClick={restoreSourceView}>
              Source view <X size={12} />
            </button>
          </div>
        )}
        {proposalView && (
          <div className="proposal-view-notice" role="status">
            <span className="proposal-contour-key" />
            <div>
              <strong>{proposalView.label}</strong>
              <span>
                {proposalView.reviewStatus === "review_required"
                  ? "Review required"
                  : proposalView.reviewStatus === "rejected"
                    ? "Rejected estimate"
                    : "Reviewed envelope"}{" "}
                · view only · cortical access not certified
              </span>
            </div>
            <button className="text-button" onClick={restoreSourceView}>
              Source view <X size={12} />
            </button>
          </div>
        )}
        {episodeVisible && episodeWorkflow === "aspiration" && displayedEpisodeView && (
          <div className="modeled-replay-notice" role="status"><span>GENERATED · modeled cavity · {comparison.arm === "search" ? "matched search" : "selected episode"} · frame {displayedEpisodeStep}/{displayedEpisodeView.frames.length-1} · {displayedEpisodeView.episode.replayFrames[displayedEpisodeStep].phase} · no patient admission</span><button className="text-button" onClick={restoreSourceView}>Source view <X size={12}/></button></div>
        )}
        {certifiedReplay && (
          <div className="modeled-replay-notice">
            <span>
              <span className="layer-swatch" />
              Modeled removal · native source grid · selection step{" "}
              {certifiedReplay.result.step}/{certifiedReplay.result.stepCount}
            </span>
            <button className="text-button" onClick={restoreSourceView}>
              Source view <X size={12} />
            </button>
          </div>
        )}
        {episodeVisible && activeContactView && <div className="modeled-replay-notice" role="status"><span>GENERATED · public retained-contact · frame {activeContactStep}/{activeContactView.frames.length-1} · no patient admission</span><button className="text-button" onClick={restoreSourceView}>Source view <X size={12}/></button></div>}
        {episodeVisible&&episodeWorkflow==='passive'&&passiveView&&caseData&&passiveView.source.caseHash===caseData.caseHash&&
          <div className="modeled-replay-notice" role="status"><span>GENERATED · two persistent tool poses · state {passiveStep}/5 · declared {passiveView.frames[passiveStep].elapsedGeneratedSeconds.toFixed(1)} s · no patient admission</span>
            <button className="text-button" onClick={restoreSourceView}>Source view <X size={12}/></button></div>}
        {native.binding&&!showOperative&&native.registration==='alignment preview'&&<div className="workspace-alignment-banner" role="status">Estimated scan alignment <span>{alignmentBannerWarning(native.volume?.alignmentQuality)??'Shared structures · verify in Scans before planning'}</span></div>}
        <NativeCorrectionBar workspace={native}/>
        <div className={linkedOperative?"viewer-shell has-operative-reference":showEngineRecording?"viewer-shell has-engine-reference":"viewer-shell"}
          data-engine-replay-layout={showEngineRecording?'source-bound':undefined}>
          {showOperative && native.binding && nativeApi && nativeRoute && <OperativeSteps key={routeKey} api={nativeApi} collectionId={native.binding.collectionId} route={nativeRoute} visibleLayers={native.state.visible} linkedOverview={linkedOperative} sourceVolume={linkedOperative?native.volume:null}/>}
          {(!showOperative||linkedOperative) && displayedCase && (
            <ViewerWorkspace
              engineInspection={showEngineRecording}
              approachOverview={linkedOperative}
              surgicalInteraction={!showOperative&&workbenchTab==="rehearsal"?surgical.interaction:undefined}
              worldNotice={!showOperative&&workbenchTab==="rehearsal"?preparedFieldNotice(startEdits,sandbox):undefined}
              rehearsalState={showOperative||surgical.interaction.view?null:rehearsal.viewerState}
              workspaceSettings={displayedViewerSettings}
              readCamera={native.binding?native.readCamera:undefined}
              onWorkspaceSettingsChange={settings=>setViewerSettings(withoutVesselDerivedSettings(settings))}
              sourceLabel={preparedReference?.modality??(native.binding?native.binding.document.series.find(s=>s.id===native.series)?.modality:String(displayedSource?.metadata.selected_modality??'Image'))}
              sourcePreview={!!native.binding&&native.scanPreview}
              onSliceStroke={native.binding?native.onStroke:undefined}
              registeredFusion={native.binding?null:registeredFusion}
              diagnosticLayer={native.binding?null:diagnostic.view?.layer ?? null}
              diagnosticSourceSha256={diagnostic.view?.sourceSha256 ?? null}
              generatedSignal={display.primaryOverlaysPermitted && generatedPrimaryImage}
              generatedSignalLabel={syntheticOnAcquired?'acquired image · generated tumour signal':undefined}
              segmentationOnly={!native.binding && displayedSource?.metadata.generated_signal===true}
              publicGoal={!native.binding && display.primaryOverlaysPermitted ? publicGoalMarker : null}
              caseData={linkedOperative?native.volume:sandboxAway?displayedCase:surgical.previewVolume??surgical.volume??displayedCase}
              visibleLayers={native.binding?withVesselReviewVisibility(displayedLayers,native.volume?.compartments,native.binding.document.layers as ReadonlyArray<{id:string;rooted_parent?:string}>):displayedLayers}
              overlayOpacity={overlayOpacity}
              cursor={displayedCursor}
              onCursorChange={native.binding ? native.setCursor : imaging.selected ? imaging.setCursor : setCursor}
              routes={native.binding?(native.patientFrameReady?nativeRoutes:[]):display.primaryOverlaysPermitted?viewerRoutes:[]}
              selectedStructure={native.binding?native.selectedStructure:null}
              vesselTrace={native.binding&&workbenchTab==='anatomy'?native.vesselTrace:null}
              onPickStructure={native.binding?native.pickStructureWithPoint:undefined}
              ctaCoverage={native.ctaCoverage&&!surgical.view?{
                mode:native.ctaCoverageMode,onChange:native.changeCtaCoverage}:undefined}
              structureFocusRequest={native.structureFocusRequest}
              structureFocusPoint={native.structureFocusPoint}
              cameraMode={cameraMode}
              cameraFitRequest={cameraFitRequest}
              replay={!native.binding && display.primaryOverlaysPermitted ? viewerReplay : null}
              passiveReplay={display.primaryOverlaysPermitted&&episodeVisible&&episodeWorkflow==='passive'&&passiveView&&caseData&&passiveView.source.caseHash===caseData.caseHash?passiveView.frames[passiveStep]:null}
              structuralProposal={!native.binding && display.primaryOverlaysPermitted ? proposalView : null}
              priorLayer={!native.binding && display.primaryOverlaysPermitted ? priorView : null}
            />
          )}
          {showEngineRecording&&replayReceipt&&caseData&&<EngineStudyReference receipt={replayReceipt} engineScene={surgical.view?.scene}
            operativeSettings={viewerSettings} onOperativeSettings={setViewerSettings}
            nativeSource={!!nativeReference} targetLabel={nativeReference?study.binding?.document.layers.find(l=>l.id===replayReceipt.targetLayerId)?.label??replayReceipt.targetLayerId:replayReceipt.targetLayerId.replaceAll('_',' ')}
            reference={nativeReference?{caseData:nativeReference,visibleLayers:study.state.visible,workspaceSettings:study.state.settings,
              cursor:study.state.cursor,overlayOpacity}:{caseData,visibleLayers,workspaceSettings:recordingReferenceSettings,cursor:null,overlayOpacity}}/>}
          {!hasStudy && !libraryOpen && <div className="welcome-overlay">
            <Scan size={28} strokeWidth={1.5}/>
            <h2>No study open</h2>
            <button className="outline-button" onClick={()=>setWorkbenchTab('cases')}>Browse cases</button>
          </div>}
          {native.binding&&!displayedCase&&!native.busy&&<div className="welcome-overlay"><h2>{native.binding.document.series.length?'Scan unavailable':'Add your first scan'}</h2><p>{native.message}</p>{native.binding.document.series.length?<button className="primary-button" onClick={()=>native.run(native.refresh)}>Retry</button>:<button className="primary-button" onClick={addData}>Add scans</button>}</div>}
          {(hydrating||(native.busy&&!native.scanPreview)) && (
            <div className="viewer-loading">
              <LoaderCircle size={22} className="spin" />
              <span>{native.binding?native.message:"Preparing source images…"}</span>{native.busy&&<button className="header-button" onClick={native.cancel}>Cancel</button>}
            </div>
          )}
        </div>
        {workbenchTab === 'research' && <div className="workspace-caption">
          {cameraMode === 'anatomy' ? 'Anatomy focus may crop instruments' : 'Complete rendered instrument envelopes'}
        </div>}
      </main>

      <aside className="planning-panel" data-route-panel tabIndex={-1}>
        <Tabs.Root value={planningTab} onValueChange={(tab) => {
                setPlanningTab(tab);
        }} className="planning-tabs">
          <Tabs.List
            className="planning-tab-list"
            aria-label="Planning workflows"
          >
            <Tabs.Trigger value="routes">
              <Waypoints size={14} /> Routes
            </Tabs.Trigger>
            <Tabs.Trigger value="episode"><FlaskConical size={14} /> Episode</Tabs.Trigger>
            <Tabs.Trigger value="refinement">
              <Sparkles size={14} /> Refine
            </Tabs.Trigger>
          </Tabs.List>
          <Tabs.Content value="episode" className="planning-tab-content">
            <label className="field-label" htmlFor="episode-workflow">Generated task</label><select id="episode-workflow" value={episodeWorkflow} disabled={controlsBlocked||comparison.pending} onChange={event=>{setEpisodeWorkflow(event.target.value as "aspiration"|"public-contact"|"contact-family"|"passive");setEpisodeVisible(false);}}><option value="aspiration">Aspiration & trained-transfer comparison</option><option value="public-contact">Public retained-contact goal</option><option value="contact-family">Generated family · learned / search</option><option value="passive">Persistent passive pair · generated</option></select>
            {episodeWorkflow==='passive'?<PassiveEpisodePanel view={passiveView?.source.caseHash===payload?.caseHash?passiveView:null} step={passiveStep} busy={controlsBlocked||comparison.pending} visible={episodeVisible} onExecute={executePassive} onStep={requestPassiveStep} onShow={showPassive} onSource={restoreSourceView} unavailableReason={engineStopped?'The local engine stopped.':readonly?'This browser preview is read only.':!api?.executePersistentPassiveEpisode||!engineOperations.has('executePersistentPassiveEpisode')?'This engine does not provide generated passive episodes.':undefined}/>
            :episodeWorkflow === "contact-family" ? <ContactFamilyPanel api={api} view={familyView?.source.caseHash===payload?.caseHash?familyView:null} step={familyStep} busy={controlsBlocked||comparison.pending} visible={episodeVisible} onExecute={executeFamily} onStep={requestFamilyStep} onShow={showFamily} onSource={restoreSourceView} onFocusGoal={()=>{if(familyView){setCursor([...familyView.episode.publicGoal.rasMm]);showFamily();}}} unavailableReason={engineStopped?"The local engine stopped.":readonly?"This browser preview is read only.":!api?.executePublicContactFamilyEpisode||!engineOperations.has("executePublicContactFamilyEpisode")?"This engine does not provide the contact family.":undefined}/> : episodeWorkflow === "public-contact" ? <PublicContactPanel view={publicContactView?.source.caseHash===payload?.caseHash?publicContactView:null} step={contactStep} selector={contactSelector} goalId={contactGoal} busy={controlsBlocked||comparison.pending} visible={episodeVisible} onSelector={setContactSelector} onGoal={setContactGoal} onExecute={executeContact} onStep={requestContactStep} onShow={showContact} onSource={restoreSourceView} onFocusGoal={()=>{if(publicContactView){setCursor([...publicContactView.episode.publicGoal.rasMm]);showContact();}}} unavailableReason={engineStopped?"The local engine stopped.":readonly?"This browser preview is read only.":!api?.executePublicSurfaceContactEpisode||!engineOperations.has("executePublicSurfaceContactEpisode")?"This engine does not provide the public-contact task.":undefined}/> : <>
            <EpisodePanel vascularApi={!readonly && !engineStopped && engineOperations.has("evaluateDevelopmentEpisodeVascular") ? api : null} view={displayedEpisodeView?.source.caseHash === payload?.caseHash ? displayedEpisodeView : null} step={displayedEpisodeStep}
              comparison={{actor:episodeView, result:comparison.result, arm:comparison.arm, available:comparisonAvailable, pending:comparison.pending, error:comparison.error, inspect:comparison.inspect, select:selectComparisonArm}}
              selector={episodeSelector} onSelector={setEpisodeSelector} busy={controlsBlocked || comparison.pending}
              onExecute={executeEpisode} onStep={requestEpisodeStep} onShow={showEpisode} onSource={restoreSourceView} visible={episodeVisible}
              unavailableReason={engineStopped ? "The local engine stopped. Reopen the app to execute." : readonly ? "This browser preview is read only. Open the desktop app to execute." : !api?.executeDevelopmentEpisode || !engineOperations.has("executeDevelopmentEpisode") ? "This engine does not provide generated development episodes." : undefined}/>
            </>}
          </Tabs.Content>
          <Tabs.Content value="routes" className="planning-tab-content">
            <div className="planning-title">
              <span className="eyebrow">INSTRUMENT-AWARE SEARCH</span>
              <h2>Compare the alternatives</h2>
              {!routes.length && (
                <p>
                  Inspect modeled access under shared geometric assumptions.
                </p>
              )}
            </div>
            <details className="search-setup" open={!routes.length}>
              <summary>
                Search settings <ChevronDown size={13} />
              </summary>
              <label className="field-label" htmlFor="instrument">
                Instrument configuration
              </label>
              <div className="select-wrap">
                <select
                  id="instrument"
                  value={instrument}
                  onChange={(event) => setInstrument(event.target.value)}
                  disabled={controlsBlocked}
                >
                  <option value="all">Compare both generic tools</option>
                  <option value="generic_suction">
                    Suction · shaft Ø2.8 mm
                  </option>
                  <option value="generic_aspirator">
                    Aspirator · shaft Ø5.4 mm
                  </option>
                </select>
                <ChevronDown size={14} />
              </div>
              <p className="instrument-note">
                Generic research geometry · whole shaft and active tip
              </p>
              {needsSupport && !supportGate.blocked && (
                <label className="support-choice">
                  <input
                    type="checkbox"
                    checked={allowEstimatedSupport}
                    onChange={(event) =>
                      setAllowEstimatedSupport(event.target.checked)
                    }
                    disabled={controlsBlocked || readonly}
                  />
                  <span>
                    Use estimated image support for{" "}
                    <strong>hypothetical</strong> access windows
                  </span>
                </label>
              )}
              {supportGate.reason && (
                <div className="capability-note">{supportGate.reason}</div>
              )}
              <button
                className="primary-button generate-button"
                disabled={!canGenerate}
                onClick={() =>
                  act(async () => {
                    if (api)
                      installSearch(
                        await api.generateRoutes({
                          caseHash: payload?.caseHash,
                          allowEstimatedSupport,
                          toolIds:
                            instrument === "all" ? undefined : [instrument],
                        }),
                      );
                  })
                }
              >
                {operation?.op === "generateRoutes" ? (
                  <LoaderCircle size={16} className="spin" />
                ) : (
                  <Waypoints size={16} />
                )}{" "}
                Generate candidate routes
              </button>
            </details>
            {!!payload?.artifacts?.withheldRoutesReason && !routes.length && (
              <div className="capability-note">
                Saved routes need a fresh search in this engine session. Your
                source case and view settings are preserved.
              </div>
            )}
            <div className="routes-divider" />
            <RouteSelectionControls
              routes={routes}
              available={available}
              category={category}
              routeA={routeA}
              routeB={routeB}
              onCategory={changeCategory}
              onRoute={(letter, routeId) =>
                letter === "A" ? setRouteA(routeId) : setRouteB(routeId)
              }
            />
            {combinedModels && (
              <div className="model-scope-note">
                Separate tool/access models are shown together. Retained sets
                are evaluated within each declared model.
              </div>
            )}
            <RouteComparison
              selected={selected}
              all={routes}
              emptyPrompt={routeComparisonPrompt({
                hasCase: !!payload,
                hasTargetAnnotations: !!caseData?.compartments.length,
                candidateCount: routes.length,
                availableCount: available.length,
                support: supportGate,
                estimatedSupportChosen: allowEstimatedSupport,
                readOnly: readonly,
                engineStopped,
                generating:
                  operation?.op === "generateRoutes" ||
                  operation?.op === "generateNativeRoutes",
              })}
              onFailure={(point) => {
                setCursor(rasPoint(point, payload?.frame ?? "RAS+"));
                setCameraMode("anatomy");
              }}
            />
            {searchSeconds != null && (
              <div className="search-provenance">
                <Check size={12} />
                {combinedModels
                  ? `${routes.length} candidates across separate search models`
                  : `${routes.length} evaluations · ${searchSeconds.toFixed(2)} s · Search`}
              </div>
            )}
          </Tabs.Content>
          <Tabs.Content
            forceMount
            value="refinement"
            className="planning-tab-content refinement-content"
          >
            <RefinementPanel
              api={api}
              caseData={payload}
              route={routes.find((route) => route.route_id === routeA)}
              busy={controlsBlocked}
              onReplay={receiveReplay}
              replayVisible={certifiedReplay !== null}
              onError={reportError}
              routeLabel={
                routes.find((route) => route.route_id === routeA)
                  ? routeName(
                      routes.find((route) => route.route_id === routeA)!,
                      routes,
                    )
                  : "Choose route A"
              }
              canInspect={engineOperations.has("inspectRefinement")}
              canGenerateNative={
                engineOperations.has("generateNativeRoutes") &&
                !supportGate.blocked &&
                routes.length > 0 &&
                !readonly
              }
              onGenerateNative={generateNativeAlternatives}
            />
          </Tabs.Content>
        </Tabs.Root>
        <div className="research-note">
          <FlaskConical size={15} />
          <p>
            <strong>Research use only</strong>
            <span>
              Clinical outcomes are not predicted. Functional and vascular
              anatomy remain unassessed.
            </span>
          </p>
        </div>
      </aside>

      {error && (
        <div className="error-notice" role="alert">
          <Info size={16} />
          <div>
            <strong>Unable to complete the operation</strong>
            <p>{error}</p>
          </div>
          <button
            className="icon-button"
            aria-label="Dismiss error"
            onClick={() => setError(null)}
          >
            <X size={16} />
          </button>
        </div>
      )}
      <footer className="status-bar">
        <span className={`status-dot ${busy ? "working" : ""}`} />
        <span
          className="status-message"
          role="status"
          aria-live="polite"
          aria-atomic="true"
        >
          {engineStopped
            ? "Local engine stopped · Reopen the app to reconnect"
            : hydrating
              ? "Transferring source imaging to the local viewer…"
              : viewingPrepared && message!==WORKSPACE_SAVED_MESSAGE ? (surgical.result?.preparedViewOnlyReason?
                'Prepared field · view only':surgical.view?'Prepared field ready':'Opening the rehearsal field…')
              : native.scanPreview ? native.message : (operation?.message ?? (native.binding?native.message:message))}
        </span>
        {native.scanPreview ? (
          <button type="button" className="anatomy-preparation-action" onClick={native.busy?native.cancel:native.resumeAnatomy}>
            {native.busy?'Cancel':'Load anatomy'}
          </button>
        ) : operation && (
          <>
            <div className="operation-track">
              <i
                style={{
                  width: `${Math.max(0, Math.min(100, operation.fraction * 100))}%`,
                }}
              />
            </div>
            <button
              className="cancel-operation"
              onClick={() =>
                void act(async () => {
                  await api?.cancel(operation.id);
                })
              }
            >
              Cancel <X size={11} />
            </button>
          </>
        )}
        <span className="status-frame"><span className="status-local"><ShieldCheck size={13}/> Local research</span>
          {readonly && <strong>READ-ONLY PREVIEW</strong>}
          {displayedCursor
            ? `RAS  ${displayedCursor.map((value) => value.toFixed(1)).join("  /  ")} mm`
            : ""}
        </span>
      </footer>
    </div>
  );
}
