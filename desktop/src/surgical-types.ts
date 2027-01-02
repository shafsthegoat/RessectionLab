import type {CranialPlanningAvailability,CranialPlanningComparison} from './cranial-workflow-data';
import type {TwoToolAvailability,TwoToolComparison,TwoToolControls} from './two-tool-data';
import type {PreparationAvailability,PreparationSuggestion,PreparationComparison,PreparationControls} from './preparation-planning-data';
import type {InteractivePlanningAvailability,InteractivePlanningConstraints,InteractivePlanningReport,InteractivePlanningOverlay} from './interactive-planning-data';
import type {Point3, Affine, Shape3} from './viewer/coordinates';
export type SurgicalPose = {position:Point3;quaternion:[number,number,number,number]};
export interface PlanarBladeGeometry {sizeMm:Point3;centerLocalMm:Point3;shaft:{a:Point3;b:Point3;radiusMm:number};inContact:boolean}
export type SuctionMouthGeometry = {startMm:Point3;endMm:Point3;innerRadiusMm:number;outerRadiusMm:number};
export type SurgicalSlot = SurgicalPose & {instrument:string;active:boolean;inserted:boolean;grip:number[];parameters:Record<string,number>;contactGeometry?:Array<{a:Point3;b:Point3;radiusMm:number;part:string}>;planarBladeGeometry?:PlanarBladeGeometry;suctionMouthGeometry?:SuctionMouthGeometry;
  /** What POSE says of the tool this tick, where the engine publishes it: the opening of its jaws, and that it is driven. */
  jawOpeningMm?:number;driven?:boolean};
export interface SurgicalTool {/** The scene's own affine solid of this instrument (`nativeWorld.assembliesV1`). */assembly?:import('./viewer/releasedInstruments').NativeAssembly;physicalProfile?:{revision:1|2|3;profileId?:string;parts:string[];geometryHash:string;totalLengthMm?:number};id:string;name:string;category:string;geometry:string;materials:string[];effect:string;radiusMm:number;shaftRadiusMm:number;workingLengthMm:number;parameters?:Record<string,{min:number;max:number;default:number;unit?:string}>;approximation?:string}
export interface SurgicalRegion {id:number;name:string;material:string;target:boolean;color:string}
export interface ResectionChoice {
  decision:'stop'|'pause'|'redirect'|'continue';
  reason:'uncertain-margin'|'functional-risk'|'vascular-risk'|'limited-exposure'|'field-visibility'|'planned-accessible-tissue'|'other';
  note?:string;
}
export interface ResectionAssessment extends ResectionChoice {
  provenance:'operator-decision';actionNumber:number;elapsedSeconds:number;
  navigationObservationIndex:number|null;mappingObservationIndices:Record<string,number>;
  fieldObservationIndex:number|null;residualEstimateMm3:null;functionalMargin:'UNKNOWN';patientOutcome:'UNKNOWN';
}
export interface OperatorNavigation {
  kind:'navigation'; observationIndex:number; reportedImageRasMm:Point3;
  imageRegion:{name:string;material:string|null}|null; distanceToPlannedTumourMm:number|null;
  registration:{declaredTargetErrorRmsMm:number;evidenceClass:string}|null; shiftCompensation:string;
}
export interface OperatorMapping {
  kind:'mapping'|'model-estimate'; category:'mapping'; probe:string; observationIndex:number;
  position:Point3|null; imageAssociation:'registered-preoperative'|'outside-image'|'unregistered';
  contactDetected:boolean|null; parameters:Record<string,number>; result:'supplied_evidence'|'unknown';
  evidence:Array<Record<string,string|number|boolean>>;
  tracts:Array<{id:string;regionName:string;family:string;estimatedDistanceMm:number|null;provenance:string}>;
  unknownFamilies:string[];
}
export interface SurfacePool {ij:[number,number];topRasMm:Point3;mixedFluidMm3:number}
export interface SurfaceSample {elapsedSeconds:number;surfaceRasMm:Point3|null;visibleColumns:number;obscuredColumns:number;
  assessableColumns?:Array<[number,number,number|null]>;
  centerObscured:boolean;hardwareOccludedColumns?:number;centerHardwareOccluded?:boolean;mixedFluidMm3:number|null;pools:SurfacePool[]}
export interface SurfaceInspection {kind:'surface-fluid-inspection';actionNumber:number;observationIndex:number;
  aimRasMm:Point3;radiusMm:number;sampleColumns:number;fieldOpticsRevision:1|2;before:SurfaceSample;after:SurfaceSample;
  sameSightlineDepth?:{priorActionNumber:number;deeperMm:number}}
export interface OperatorEvidence {navigation:OperatorNavigation|null;mapping:Record<string,OperatorMapping>;
  fieldInspection:SurfaceInspection|null}
export interface ObservedDressingSite {observationIndex:number;faceRasMm:Point3;approachPose:SurgicalPose}
export interface OperatorObservation extends OperatorEvidence {
  dressingSite?:ObservedDressingSite|null;
  intendedRetainedHemostats?:number;
  bipolarContact?:{slot:string;actionNumber:number;contactDetected:boolean}|null;
  suctionGrip?:Record<string,{engaged:boolean;release?:{reason:'hold-force-exceeded'|'vacuum-off'|'vacuum-reduced'|'support-removed';
    actionNumber:number;elapsedSeconds:number}}>;
  schema:'resectionlab.operator-observation.v1';stateId:string;elapsedSeconds:number;
  frames:{toolAndField:'physical-RAS-mm';navigationAndRegisteredMapping:'preoperative-image-RAS-mm';rigidRegistrationErrorBlinded:false};
  slots:Record<string, Pick<SurgicalSlot,'instrument'|'position'|'quaternion'|'active'|'inserted'|'parameters'>>;
  surfaceSurvey:{actionNumber:number;elapsedSeconds:number;columns:Array<[number,number,number|null]>;pools:SurfacePool[]}|null;
  decisionEvidence:OperatorEvidence|null; residualEstimateMm3:null;functionalMargin:'UNKNOWN';patientOutcome:'UNKNOWN';
}
export interface SurgicalAction {slot:string;operation:string;assessment?:ResectionChoice;fieldDressingRevision?:1;fieldObservationIndex?:number;bedSiteRasMm?:Point3;fieldOpticsRevision?:2;maneuverPhase?:'approach'|'indent'|'hold'|'withdraw';mechanicsRevision?:1|2;clockRevision?:1;steppingRevision?:2|3;worldClockHz?:number;removalField?:true|Record<string,unknown>;fluidLawRevision?:2|3|4;cusaPassiveContactRevision?:1;instrument?:string;pose?:SurgicalPose;path?:SurgicalPose[];parameters?:Record<string,number>;position?:PatientPosition;duration:number}
export interface PlanarBladeManeuver {schema:'resectionlab.planar-blade-maneuver-view.v1';declarationId:string;phase:'ready'|'approached'|'indented'|'held'|'withdrawn';activePhase:string|null;available:boolean;refusal:string|null;inContact:boolean;normalReactionN:number|null;contactAreaMm2:number|null;maxDisplacementMm:number|null;offsetMm:number|null;nextActions:Array<{label:string;action:SurgicalAction}>;details:Record<string,unknown>;contactSurface:{positionsMm:Point3[];triangles:Array<[number,number,number]>;sourceIds:number[]}|null;opticalFrame?:{targetMm:Point3;outward:Point3}}
export interface PatientPosition {preset:string;bodyTiltDeg?:number;headRotationRasDeg?:Point3;heartToSiteRasMm?:Point3;siteHeightAboveHeartMm?:number;heightEstimateSource?:string}
export interface PositionEffects extends PatientPosition {bodyRasToRoom?:[Point3,Point3,Point3];headRasToRoom?:[Point3,Point3,Point3];gravityRasMPerS2:Point3;siteHeightAboveHeartEstimateMm:number;hydrostaticSiteMinusHeartPa:number;hydrostaticSiteMinusHeartMmHg:number;qualitativeContext:string[];mechanicsAssumptions:string}
export interface SurgicalOutcome {status:'accepted'|'partial'|'rejected';reason:string|null;completedFraction:number;events:Array<Record<string,unknown>>;
  stateId?:string;passiveContact?:{slot:string;parts:Array<'shaft'|'tip'>;cusaEffectProximity?:true}}
export interface SurgicalImportOptions {frame:'RAS+'|'LPS+';units:'mm'|'meter'|'micron';material:string;resolution:number;topology:'solid'|'sheet'|'strand';thicknessMm?:number}
export interface SurgicalMeshSeam {kind:'retained_sheet_seam'|'retained_strand_break';points:Point3[];faceId?:number;edge?:[number,number]}
export interface SurgicalSceneSource extends Record<string,unknown> {caseId?:string;provenance?:unknown;adapter?:({type?:string;warnings?:string[];sourcePatient?:unknown}&Record<string,unknown>)|null}
export interface SurgicalPhysicsDescriptor extends Record<string,unknown> {enabled?:boolean;model?:string;profile?:Record<string,unknown>|null;provenance?:unknown;capabilities?:Record<string,unknown>;limits?:string[];wounds?:Array<Record<string,unknown>>;metrics?:Record<string,unknown>;brain?:{model:string;declaration?:LocalTissueDeclaration;lastTick?:LocalTissueTick|null;summary?:Record<string,unknown>;assignment?:{schema:string;kind:string;vesselAttachments:Array<[number,number]>;vesselMotionModel?:string}};vessel?:Record<string,unknown>&{model?:string;summary?:Record<string,unknown>};bipolarThermal?:Record<string,unknown>&{model?:string;summary?:Record<string,unknown>}}
export interface SurgicalDeformationModel {active?:number[];anchors?:number[];remainderSeconds?:number;velocities?:Record<string,Point3>;elasticEnergyNmm?:number;maxNeighborDisplacementRatio?:number;activeNodes?:number;model?:string}
export interface SurgicalDrillingV2 {workJ:Record<string,number>;temperatureC:Record<string,number>;thermalDoseCSeconds?:Record<string,number>;inputEnergyJ:number;cuttingWorkJ:number;heatGeneratedJ:number;coolingLossJ:number;unusedEnergyJ:number;removedVolumeMm3:number}
export interface SurgicalVesselsV2 {faces:Record<string,Record<string,unknown>>;wounds:Record<string,Record<string,unknown>>;contactDose?:Record<string,number>;remainingMm3:number;refilledMm3:number;generatedMm3:number;initialMm3:number;elapsedSeconds:number;pressurePa:number}
export interface SurgicalEnvironment {schema:string;standardized:boolean;physicsSchema:string|null;anatomy:Record<string,string>;target:{regionIds:number[];initialVolumeMm3:number};coverageMeaning:string}
export interface SurgicalVesselMechanics {
  attachmentCouplingPolicy?:'reciprocal-source-springs-v1';
  workingAxisPolicy?:'native-passive-working-axis-v1';
  workingAxisLimitedTicks?:Record<string,number>;
  model:'distributed-source-rods-v1';
  sites:Array<{sourceCell:number;restPositionMm:Point3;positionMm:Point3;restRadiusMm:number;radiusMm:number;activeSupportCells:number[]}>;
  segments:Array<{sourceCells:[number,number];edgeId:string}>;
  contactedCells:Record<string,number[]>;
  surfaceDisplacements?:Record<string,Point3>;
  vertexDisplacementsByLabel?:Record<string,{geometryBinding:string;vertexCount:number;indices:number[];offsetsMm:Point3[]}>;
  geometryModeByLabel?:Record<string,'native-probability-wall'|'edited-native-wall'|'accepted-source-cuboids'>;
  editedWallsByLabel?:Record<string,{identity:string;positionsIJK:Point3[];triangles:[number,number,number][];sourceCells:number[];cuboidSourceCells?:number[];vesselClasses?:number[];tubeRemovedCells?:number[];tubeModelDigest?:string}>;
}
/** Declared stepping law (stepping revision 2 and its world-clock rate); absent means the legacy revision-1 law. */
export interface SteppingModel {schema:'resectionlab.stepping-model.v1';revision:2|3;worldClockHz:number;worldTicks:number;label:string}
export const legacySteppingLabel='Stepping revision 1 · legacy reference law';
/** A practice episode started from a package's embedded checkpoint state with no replay of its prefix. */
export interface SavedStateResume {schema:'resectionlab.saved-state-resume.v1';replayVerified:false;sourceBranchId:string;position:number;stateId:string;episodeId:string;label:string}
export interface RemovalModel {schema:'resectionlab.removal-model.v1';model:'removalFieldV1';revision:number;subSamplesPerAxis:number;fragmentationMarginMm:number;label:string}
export interface FluidLawModel {schema:'resectionlab.fluid-law-model.v1';revision:number;label:string}
export interface LocalTissueDeclaration {revision:3|4;centerRasMm:Point3;halfWidthMm:number;cellsPerElement:1|2|4;cutBoundaryRevision?:1;frazierContactRevision?:1;passiveContactRevision?:1;shiftMembershipRevision?:1}
export interface LocalTissueTick extends Record<string, unknown> {
  passiveContactStatus?:'tangent-unresolved'|'increment-limited';
  passiveContactReactions?:Record<string, {forceOnInstrumentRasN:Point3;magnitudeN:number;sampleCount:number;maximumPenetrationBeforeTickMm:number}>;
}
export interface SurgicalAction {tissueMechanics?:LocalTissueDeclaration}
/** Integrated configuration (practice-input.ts): structure mechanics declared through the Hex8 revision 4 seam. */
export interface SurgicalAction {embeddedVessels?:{revision:1;paths:string[];marginMm?:number;tieNPerMmPerMm?:number};
  membranes?:{revision:1;arachnoid:{centerRasMm:Point3;radiusMm:number}}}
export interface SurgicalView {steppingModelV1?:SteppingModel;removalModelV1?:RemovalModel;fluidLawModelV1?:FluidLawModel;declaredModelsV1?:{embeddedVesselsV1?:Record<string,unknown>;membranesV1?:Record<string,unknown>}}
export interface SurgicalView {cutBoundaryTransportV1?:import('./viewer/cutBoundaryTransport').CutBoundaryTransportPacket}
export interface SurgicalView {sourcePialBoundaryV1?:import('./operative-source-surfaces').SourcePialBoundaryView}
export interface SurgicalView {episodeDisplay?:import('./surgical-episode').EpisodeDisplay}
export interface SimulationProfile {
  schema:'resectionlab.simulation-profile.v1';
  name:'rehearse'|'research';
  values:Record<string,string|null>;
  overrides:Record<string,string|null>;
}
/** Native world episodes only (physics_episode.py, viewer/nativeWorld.ts): display constants and the families' rows. */
export interface SurgicalView {nativeWorldV1?:{schema:string;simulationProfile?:SimulationProfile;profiledSceneDigest?:string;sceneDigest?:string;bodySoftRevision?:number;/** Scalp law revision 2 only: the assumed modulus. */scalpModulusMpa?:number;gravityRasUnit:[number,number,number]|null;fields?:string[];assembliesV1?:import('./viewer/releasedInstruments').NativeAssembly[];
  /** Label -> kg/m³, as the engine weighs a freed body. */
  labelDensitiesV1?:[number,number][]};
  /** Instruments left in the field, no hand holding them (POSE revision 5). */
  leftInstruments?:import('./surgical-state-stream').LeftInstrument[];
  fluidSpeciesV1?:import('./surgical-episode').NativeRows;woundsV1?:import('./surgical-episode').NativeRows;
  coagulationV1?:import('./surgical-episode').NativeRows;rigidBodies?:import('./surgical-episode').NativeRows;
  releasedInstrumentsV1?:import('./surgical-episode').NativeRows;staysV1?:import('./surgical-episode').NativeRows;
  softNodesV1?:import('./surgical-episode').NativeRows;softPiecesV1?:import('./surgical-episode').NativeRows;cutLinksV1?:import('./surgical-episode').NativeRows;injuryV1?:import('./surgical-episode').NativeRows;
  detachedCells?:import('./surgical-episode').NativeRows;bodyCellsV1?:import('./surgical-episode').NativeRows;
  crumbsV1?:import('./surgical-episode').NativeRows;looseLedgerV1?:import('./surgical-episode').NativeRows;startIslandsV1?:import('./surgical-episode').NativeRows;
  temperatureV1?:import('./surgical-episode').NativeRows;
  fluidLedgerV1?:import('./surgical-episode').NativeRows}
export interface SurgicalView {cusaPassiveContactModel?:{revision:0|1}}
export interface SurgicalView {vesselMechanics?:SurgicalVesselMechanics;resectionAssessmentV1?:ResectionAssessment;operatorObservationV1?:OperatorObservation}
export interface SurgicalView {
  /** Current engine vacancy around removed drawn tissue: alternating LEB128 run lengths (first occupied), C order. */
  /** Engine tissue under the navigation pointer tip at its latest reading (null tissue: UNKNOWN). */
  navigationTipV1?:{schema:'resectionlab.navigation-tip.v1';stateId:string;reading:number;tissue:{name:string;material:string}|null;provenance:string};
  /** Whole-case blood share of the field fluid ledger (uniform-mixture estimate, with provenance). */
  fieldBloodFractionV1?:{schema:'resectionlab.field-blood-fraction.v1';stateId:string;fraction:number;depositedBloodMm3:number;fluidAddedMm3:number;fluidPresentMm3?:number|null;provenance:string};
  /** Connected pools of the fluid ledger and the height of each free surface (mm along the upward unit). */
  displayFieldPoolsV1?:{gravityRasUnit:number[];frame?:string;pools:Array<{cells:number;volumeMm3:number;topCellRasMm:number[];freeSurfaceHeightMm:number}>};
  sourceVacancyV1?:{schema:'resectionlab.source-vacancy.v1';sceneId:string;stateId:string;low:Point3;shape:Shape3;vacantRunsLE128:string};
  fieldCompositionV1?:{revision:1;sceneId:string;stateId:string;source:'modeled-blood'|null};
  fieldFilmSupportV1?:{sceneId:string;stateId:string;outwardRas:Point3;cells:Array<[number,number|null,
    'supported'|'unsupported'|'unsupported-material'|'ambiguous-owner'|'canopy'|'hardware'|'overflow']>};
  vesselLumenV1?:{sourceCentrelineSha256:string;localizedEndClippingRevision?:1;coverage:{sourcePaths:number;boundPaths:number;excludedPaths:number};
    segments:Array<import('./viewer/operativeVesselLumen').VesselLumenSegment & {
      hydraulicArcMm:[number,number]|null;flowStatus:'unknown'|'assumed-research';
      signedFlowMm3PerSecond:number|null;
      openPorts:Array<{id:string;generatedMm3:number;modeledFlowMm3PerSecond:number|null;sealFraction:number}>;
    }>};
}
export interface SurgicalProtection {configured:boolean;mode:string;contractId:string|null;status:string;missingRequired:string[];clearanceMm?:number;criticalMaxDisplacementMm?:number;anatomicalCompleteness:string;clinicalValidation:string;structures:Array<{id:string;name:string;sourceCells:number;provenance:unknown;reviewStatus:string}>;unknownStructures:string[]}
export interface SurgicalCraniotomySummary {contractHash:string;phase:string;method?:'milling';kerfRemovedMm3:number;flapEvacuatedMm3:number;declaredBoneRemovedMm3:number;milledBoneMm3?:number;milling?:{debrisRemovedMm3:number|null;debrisPresentMm3:number|null;debrisEscapedMm3:number|null;treatmentEntrySupported:false};apertureEvacuated:boolean;openingComplete:boolean;transport:string;clinicalValidation:string}
export interface SurgicalCranialStagesSummary {schema:'resectionlab.cranial-stages.v1';contractHash:string;stateId:string;sceneId:string;phase:string;assessmentCurrent:boolean;startingExposure:string;sourceUnknowns:string[];patchCells:number;requiredBoundaryEdges:number;cutBoundaryEdges:number;boundaryCutComplete:boolean;patchHeld:boolean;patchDetached:boolean;patchExtracted:boolean;bonePrefixVerified:boolean;duraCleared:boolean;workEntrySupported:boolean;wholeExitComplete:boolean;clinicalValidation:string;reason:string|null;membrane?:{removedMembraneMm3:number;actualNativeExtractionEvents:number;retainedRimIntact:boolean}}
export interface SurgicalView {cusaProgressV1?:{schema:string;cells:number[];fraction:number[];model?:'cusaV3'|'cusaV4'};brainShiftV1?:import('./viewer/brainShiftField').BrainShiftViewV1;navigationV1?:{instrument?:SurgicalTool;privilegedTruth?:{readings?:import('./operative-scenarios').NavigationTruth[]}};vesselBleedingV1?:import('./operative-scenarios').VesselBleedingState;surgicalInjuryV1?:import('./operative-scenarios').InjuryDisplay;operativeExposureV1?:import('./operative-exposure-types').OperativeExposure;originalTargetResidualMm3?:number|null;cranialStages?:SurgicalCranialStagesSummary;craniotomy?:SurgicalCraniotomySummary;physicalClock?:{revision:1;maxStepSeconds:number;effectOrder:string[];coupling:string;activation:string;scope:string};planarBladeManeuver?:PlanarBladeManeuver;toolMechanicsRevision?:number;patientPosition?:PatientPosition;positionEffects?:PositionEffects;holds?:Record<string,{cells:number[]}>;protection?:SurgicalProtection;deformation?:Record<string,Point3>;deformationModel?:SurgicalDeformationModel;drillingV2?:SurgicalDrillingV2;vesselsV2?:SurgicalVesselsV2;vesselConnections?:Record<string,Record<string,unknown>>;vesselWounds?:Record<string,Record<string,unknown>>;schema:string;stateId:string;physics?:SurgicalPhysicsDescriptor;scene:{environment?:SurgicalEnvironment;source?:SurgicalSceneSource;physics?:SurgicalPhysicsDescriptor;sceneId:string;shape:Shape3;affine:Affine;regions:SurgicalRegion[];resolutionMm:Point3;approximations:string[]};catalog:SurgicalTool[];slots:Record<string,SurgicalSlot>;removed:number[];moved:Array<[number,number]>;cuts:Array<{tool:string;cells:number[];edges?:Array<[number,number]>;normal?:Point3}>;cutEdges?:Array<[number,number]>;meshCutEdges?:Array<[number,number]>;meshSeams?:SurgicalMeshSeam[];transectedEdges?:Array<[number,number]>;separatedAttachments?:string[];flapComponents?:Array<{cells:number[];separable:boolean|null}>;debris?:Record<string,number>;sources?:Array<Record<string,unknown>>;observations?:Array<Record<string,unknown>>;contact:number[];thermal:Record<string,number>;fluid:Record<string,number>;metrics:Record<string,number|string|Record<string,number>>;history:Array<{action:SurgicalAction;receiptDetail?:'index';recordedEventCount?:number;recordedPathPoseCount?:number;elapsedSeconds?:number;status:string;reason:string|null;completedFraction?:number;events:Array<Record<string,unknown>>}>}
export interface PlanningAvailability {accessAvailable?:boolean;accessReason?:string;skullAvailable?:boolean;modeledBrainLayerAvailable?:boolean;rescueAvailable?:boolean;rescueReason?:string;available:boolean;reasons:string[];checkpointAvailable:boolean;checkpointReason:string|null;sourceRole:string;unknown:string[];scope:string}
export interface PlanningEndpoints {tumor_removed_mm3:number;healthy_removed_mm3:number;vessel_damage_mm2:number;protected_damage_mm3:number;elapsed_seconds:number;[key:string]:number|null}
export interface SurgicalAccessRoute {id:string;nativeAxis:number;entryPose?:SurgicalPose;surfacePose?:SurgicalPose;outsidePose?:SurgicalPose;drillRadiusMm?:number|null;corridorRadiusMm?:number;accessCompleteness?:string;sourceSceneId?:string;geometricTargetCapacityCells?:number;evidence?:unknown}
export interface SurgicalPlanAlternative {modeledOutcomes?:unknown;route?:SurgicalAccessRoute;label?:string;summary?:Record<string,number|null>;branchId:string;method:string;checkpointSha256:string|null;startStateId:string;finalStateId:string;prefixActions:number;stopReason:string;truncated:boolean;earlyStop:boolean;localReward:number;incrementalEndpoints:PlanningEndpoints;cumulativeEndpoints:PlanningEndpoints;unassessedEndpoints:string[];fullTargetFractionRemoved:number;reachableTargetFractionRemoved:null;neurologicalHarm:string;invalidActions:number;travelMm:number;instrumentChanges:number;planSeal:string;cost:{planningSeconds:number;freshReplaySeconds:number;executionCalls:number;freshReplayCalls:number;previewCalls:number;optimizerUpdates:number};verification:{exactStateMatch:boolean;endpointVectorMatch:boolean;scope:string};decisions:Array<{index:number;actionId:string;action:SurgicalAction;scores:number[];observationHash:string;status:string;reason:string|null;stateId:string;reward:number}>}
export interface SurgicalPlanComparison {task?:'vascular-rescue'|'anatomy-access';status?:string;comparisonSeal?:string;directionFailures?:Array<{nativeAxis:number;method:string;reason:string}>;limits?:{maxActionsPerApproach:number;maxWallSeconds:number;maxHealthyRemovalMm3?:number};schema:string;sourceSceneId:string;startStateId:string;sourceRole:string;sourceLabelsHash:string;guardContractId:string;totalWallSeconds:number;optimizerUpdates:number;limitations:string[];alternatives:SurgicalPlanAlternative[]}
export interface SurgicalEscapePreflight {optionId:string;atActionPosition:number;status:'passed'|'refused';reason:string|null;macroFinalStateId:string;cleanupFinalStateId:string;cleanupComplete:boolean;previewCalls:number;committedCalls:number}
export interface SurgicalSectorPlan {schema:string;task:'anatomy-strategy';branchId:string;method:string;label:string;status:'passed'|'unpassed';failureReasons:string[];startStateId:string;finalStateId:string;prefixActions:number;sourceAccessPrefixActions:number;strategy:{hand:'left'|'right';sectorOrder:string[]};continuationOutcome:{deltaTargetMm3:number;deltaNonTargetMm3:number;perSectorRemovedMm3:Record<string,number>;observedFirstProgressOrder:string[];taskGateMet:boolean;cleanupComplete:boolean};decisions:Array<{index:number;actionId?:string;action:SurgicalAction;status:string;reason:string|null;stateId:string;sectorDeltaMm3:Record<string,number>}>;escapePreflights?:SurgicalEscapePreflight[];cost:{planningSeconds:number;executionCalls:number;previewCalls:number;freshReplayCalls:number;preflightPreviewCalls?:number;preflightCommittedCalls?:number;totalPhysicalCalls?:number;optimizerUpdates:number};modeledOutcomes?:unknown}
export interface SurgicalSectorComparison {schema:string;task:'anatomy-strategy';status:string;sourceSceneId:string;startStateId:string;sourceAccessComparisonSeal:string;totalWallSeconds:number;limitations:string[];alternatives:SurgicalSectorPlan[];optionFailures:Array<{option:string;reason:string}>}
export interface FullCaseRehearsal {schema:string;scenario:'primary'|'vascular';status:'ready'|'running'|'complete'|'stopped';phases:Array<{id:string;label:string;startPosition:number;endPosition:number}>;currentPhaseId?:string;stopReason?:string|null;limitations?:string[];originalTargetMm3?:number;fullAnnotationTargetMm3?:number;healthyRemovedMm3?:number;unknownRemovedMm3?:number}
export type FullCaseAction='inspect'|'replay'|'primary'|'vascular'|'attachProtection'|'seekInitial';
export interface FullCaseReadiness {schema:'resectionlab.full-case-readiness.v1';caseHash:string;sceneId:string;stateId:string;status:'ready'|'blocked';availableActions:FullCaseAction[];blockers:Array<{code:string;message:string;details:string[]}>;recovery:{action:'attachProtection'|'seekInitial';label:string;position?:0}|null;protectionContractId:string|null}
/** Display evidence for successful field writes during the preceding recorded
 * interval. Endpoint anatomy and the authoritative field ledgers stay exact. */
export interface SurgicalFieldTransfer {kind:'transfer'|'uptake'|'deposit'|'escape';field:'fluid'|'debris';provenance:'mixed'|'debris'|'irrigation'|'wound'|'declared-source';fromCell:number|null;toCell:number|null;volumeMm3:number;startSeconds:number;endSeconds:number}
export interface SurgicalFlowDisplay {schema:'resectionlab.recorded-field-transfers.v1';sceneId:string;actionIndex:number;frameIndex:number;beforeStateId:string;stateId:string;startSeconds:number;endSeconds:number;truncated:boolean;operations:SurgicalFieldTransfer[]}
export interface SurgicalPlayback {readOnly:true;branchId:string;position:number;actionIndex:number;frameIndex:number;frameCount:number;observedTimeSeconds:number;actionElapsedSeconds:number;actionDurationSeconds:number;isActionBoundary:boolean;frames:Array<{frameIndex:number;observedTimeSeconds:number;kind:string}>;effectiveActivation?:Record<string,boolean>;flowDisplay?:SurgicalFlowDisplay}
export type SurgicalViewFieldTokens=Partial<Record<'flapComponents',string>>;
export interface SurgicalPreparedCache {mode:'prepare'|'only'|'disabled';loadedActions:number;publishedActions:number;misses:number;lastSkip:string|null}
export interface SurgicalPrefixOrigin {schema:'resectionlab.prefix-origin.v1';kind:'fresh-reconstruction';activationId:string;caseHash:string;branchId:string;sourceArchiveSha256:string;sceneId:string}
export interface SurgicalPrefixVerification {readOnly:true;status:'reconstructed-prefix';verifiedThrough:number;totalActions:number;archiveEndpointVerified:boolean;originSnapshotHash:string;actionLogHash:string;implementation:string|Record<string,unknown>;protectionContractHash?:string;prefixImplementation?:string|Record<string,unknown>;preparedCache?:SurgicalPreparedCache;endpointValidationError?:string|null;failure?:{actionIndex?:number;type?:string;reason?:string}|null;requestedPosition?:number;budgetStopped?:boolean;limitations?:string[]}
export interface SurgicalExitRecovery {schema:'resectionlab.checked-cusa-recovery.v1';sourceSceneId:string;sourceStateId:string;sourceBranchId:string;finalBranchId:string;finalStateId:string;sourceNativeActions:number;finalNativeActions:number;status:'accepted'|'refused';mode:string|null;reason:string|null;cleanupPending:string[];exactNativeReplay:true;sourceMetrics:{targetRemovedMm3:number;nonTargetRemovedMm3:number};finalMetrics:{targetRemovedMm3:number;nonTargetRemovedMm3:number};cost:{physicalCalls:number;maxPhysicalCalls:number};wallSeconds:number;scope:string;comparisonSeal:string}
export interface SurgicalResponse {planningEvidence?:import('./PlanningEvidencePanel').PlanningEvidence;cranialPlanningAvailability?:CranialPlanningAvailability|null;cranialPlanning?:CranialPlanningComparison|null;preparationPlanningAvailability?:PreparationAvailability;preparationSuggestion?:PreparationSuggestion|null;preparationPlanning?:PreparationComparison|null;strategyPlanningAvailability?:TwoToolAvailability;strategyPlanning?:TwoToolComparison|null;interactivePlanningAvailability?:InteractivePlanningAvailability;interactivePlanning?:InteractivePlanningReport|null;approachPreview?:{kind?:'strategy'|'preparation';phaseId?:string;view:SurgicalView;outcome:SurgicalOutcome|null;candidateId:string;reportSeal:string;receipt?:Record<string,unknown>}|null;fullCaseReadiness?:FullCaseReadiness;consequenceComparison?:unknown|null;consequenceAnalysis?:unknown|null;researchSetup?:{description:string;finiteCusaStart:number;finiteCusaEnd:number;kind:string};prefixOrigin?:SurgicalPrefixOrigin;requestedPosition?:number;budgetStopped?:boolean;readOnly?:boolean;caseHash:string;view:SurgicalView;outcome:SurgicalOutcome|null;position:number;branchId:string;branches:Array<{id:string;steps:number}>;verification?:{readOnly:true;status:'unverified-import';causalReplayVerified:false;limitations:string[]}|SurgicalPrefixVerification;timeline?:SurgicalView['history'];timelineToken?:string;viewToken?:string;timelineOmitted?:boolean;viewFieldTokens?:SurgicalViewFieldTokens;viewFieldsOmitted?:Array<keyof SurgicalViewFieldTokens>;fullCase?:FullCaseRehearsal|null;playback?:SurgicalPlayback|null;previousScenes?:Array<{index:number;label:string;branches:number}>;planningAvailability?:PlanningAvailability;planning?:SurgicalPlanComparison|null;sectorPlanning?:SurgicalSectorComparison|null;jointPlanning?:unknown|null;jointBaselineHistory?:unknown[]|null;stagedPlanning?:unknown|null;precisionPlanning?:unknown|null;exitRecovery?:SurgicalExitRecovery|null;retractionStudy?:unknown|null}
export interface SurgicalRequest {viewBase?:string;pialPositionRanges?:true;practiceHistory?:'selected';phase?:string;constraints?:InteractivePlanningConstraints|TwoToolControls|PreparationControls;expectedPlanSeal?:string;candidateId?:string;expectedComparisonSeal?:string;policyInput?:import('./consequence-comparison-data').ConsequencePolicyInput;cumulativeReentry?:boolean;initialAccessRadiusMm?:.6;exploreExteriorFaces?:boolean;caseHash:string;source?:{collectionId:string;snapshotId:string;seriesId:string};command:string;expectedStateId?:string;action?:SurgicalAction;mapping?:SurgicalRegion[];position?:number;frameIndex?:number;cacheOnly?:boolean;timelineToken?:string;viewFieldTokens?:SurgicalViewFieldTokens;prefixToken?:string;prefixFieldTokens?:SurgicalViewFieldTokens;branchId?:string;sceneIndex?:number;acknowledgeResearchUnknowns?:boolean;opponent?:'stop'|'checkpoint'|'vascular-rescue'|'anatomy-access'|'anatomy-strategy'|'anatomy-joint-strategy'|'anatomy-staged-strategy'|'anatomy-precision-reentry'|'anatomy-cranial-strategy';allowModeledBrainCorridor?:boolean;scenario?:'primary'|'vascular';maxActions?:number}
export interface SequenceQuantity {unit:string;status:string;aggregation?:string;cumulative:number|null;baseline:number|null;incremental:number|null;reason?:string}
export interface SurgicalSequenceOutcome {schema:'resectionlab.sequence-outcome.v1'|'resectionlab.sequence-outcome.v2';sceneId:string;stateId:string;baselineStateId:string;target:{sourceVolumeMm3?:number;removedMm3?:number;residualMm3?:number;fractionRemoved?:number;residualCentroidRasMm?:Point3|null;octants?:Array<{region:string;residualMm3:number}>};dimensions:{targetRemovedMm3:SequenceQuantity;nonTargetRemovedMm3:SequenceQuantity;elapsedSeconds:SequenceQuantity;toolExchanges:SequenceQuantity;acceptedActions:SequenceQuantity;[key:string]:SequenceQuantity|Record<string,SequenceQuantity>};withdrawalComplete:boolean;protection:{contractId:string|null;status:string;missingRequired:string[]};missingEvidence:string[];accounting:string;limitations:string[]}
export interface SurgicalSequenceOutcome {targetScope:string;originalTarget:{status:string;sourceVolumeMm3:number|null;removedMm3:number|null;residualMm3:number|null;fractionRemoved:number|null;residualCentroidRasMm?:Point3|null;reason?:string}}
export interface SurgicalResponse {planningEvidence?:import('./PlanningEvidencePanel').PlanningEvidence;sequenceOutcome?:SurgicalSequenceOutcome}
export interface SurgicalResponse {planningEvidence?:import('./PlanningEvidencePanel').PlanningEvidence;planningAdmission?:{schema:string;available:boolean;scope:string;sourceClass:string;sourceRole?:string|null;policyHash:string|null;clinicalValidation:false;blockers:Array<{code:string;message:string}>}}
export interface SurgicalRequest {requestId?:string;planningHorizon?:1|2|3|4|5;beamWidth?:2|3|4;includeSequenceOutcome?:boolean}
export interface SurgicalApi {
  surgicalRehearsal(input:SurgicalRequest&{command:'resetPractice';nativeResetJson:true|undefined}):
    Promise<SurgicalResponse|(Omit<SurgicalResponse,'view'>&{view:string})|null>;
  surgicalRehearsal(input:SurgicalRequest):Promise<SurgicalResponse|null>;createSurgicalFixture():Promise<import('./types').CasePayload|null>;cancel?(requestId:string):Promise<unknown>}
export interface SurgicalInteraction {
  reachInspection?:import('./sandbox-reach').ReachInspection|null;
  /** The live episode's newest navigation reading: the linked slices go there. */pointerReading?:import('./pointer-reading').LinkedPointerReading|null;insertedInstrumentsOnly?:boolean;planningOverlay?:InteractivePlanningOverlay;playbackDisplay?:{playing:boolean;speed:number;startSeconds:number;endSeconds:number};view:SurgicalView|null;preview?:SurgicalView|null;outcome?:SurgicalOutcome|null;readOnly?:boolean;recordedFrame?:{branchId:string;position:number;frameIndex:number};flowDisplay?:SurgicalFlowDisplay;effectiveActivation?:Record<string,boolean>;parameters?:Record<string,number>;pose:SurgicalPose;path:SurgicalPose[];selectedSlot:string;mode:'navigate'|'draw'|'translate'|'rotate'|'steer';onPose:(pose:SurgicalPose)=>void;onStroke:(point:Point3,phase:'start'|'move'|'end')=>void;onDisplayReady?:(view:SurgicalView|null)=>void;onDisplayError?:(view:SurgicalView|null,message:string)=>void}

export interface SurgicalEventSummary {kind:string;label:string;count:number;details:string[]}
/** Summarize repeated microstep events without inventing effects or a reason. */
export function summarizeSurgicalEvents(events:Array<Record<string,unknown>>):SurgicalEventSummary[]{
  const groups=new Map<string,Array<Record<string,unknown>>>();
  for(const event of events){const kind=String(event.kind??'event');const items=groups.get(kind)??[];items.push(event);groups.set(kind,items);}
  const names:Record<string,string>={drill_work:'Bone cutting work',drill_contact_dwell:'Drill held at uncut bone',coupled_hold_created:'Coupled tissue hold',removal:'Tissue removal',incision:'Incision',sheet_opening:'Sheet cut',strand_transection:'Strand transection',attachment_release:'Attachment release',bone_kerf:'Bone kerf',detached_extraction:'Fragment extraction',grasp_created:'Grasp created',hold_created:'Hold created',aspiration:'Aspiration',irrigation:'Irrigation',local_energy:'Local energy',mapping:'Stimulation observation',contact_stop:'Contact stop',no_material_effect:'No material effect'};
  const numeric:Record<string,string>={cells:'cells',edges:'grid edges',meshEdges:'mesh edges',attachments:'attachments',volumeMm3:'mm³',removedVolumeMm3:'mm³ removed',inputEnergyJ:'J input',cuttingWorkJ:'J cutting work',fluid:'fluid mm³',debris:'debris mm³',exposure:'exposure units'};
  return [...groups].map(([kind,items])=>{
    const details:string[]=[];
    for(const [key,label] of Object.entries(numeric)){const values=items.map(e=>e[key]).filter((n):n is number=>typeof n==='number'&&Number.isFinite(n));if(values.length)details.push(`${+values.reduce((a,b)=>a+b,0).toFixed(3)} ${label}`);}
    const components=items.map(e=>e.components).filter((n):n is number=>typeof n==='number'&&Number.isFinite(n));if(components.length)details.push(`${components.at(-1)} retained components at last sample`);
    const controlled=new Set(items.flatMap(e=>Array.isArray(e.controlledBleedingSources)?e.controlledBleedingSources.map(String):[]));if(controlled.size)details.push(`${controlled.size} bleeding sources controlled`);
    for(const reason of new Set(items.flatMap(e=>typeof e.reason==='string'?[e.reason]:[])))details.push(reason);
    if(items.some(e=>e.piecesRetained===true))details.push('Pieces retained');
    if(kind==='mapping'){const last=items.at(-1)!;details.push(`Result: ${String(last.result??'unknown').replaceAll('_',' ')}`);}
    return {kind,label:names[kind]??kind.replaceAll('_',' '),count:items.length,details};
  });
}

/** Compact evaluator evidence; policy inputs remain the published RL observation. */
export interface AnatomyComparisonResult {
  schema:'resectionlab.surgical-anatomy-comparison.v1';patient:string;
  controls:Record<string,unknown>;maskChanges:Record<string,{changedCells:number;addedCells:number;removedCells:number}>;
  before:Record<string,unknown>;after:Record<string,unknown>;
  delta:{matchedPrefixObservationChangedValues:Record<string,number>;matchedPrefixLocalChannels:Record<string,number>;policyActionsChanged:boolean;targetVolumeMm3:number};
  limitations:string[];
}

export interface SelectedPlanDecision {
  schema:'resectionlab.native-route-decision.v1';decisionId:string;patientId:string;sourceSnapshotId:string;planRevision:string;
  routeId:string;routeName:string;parameterHash:string;measurementHash:string;targetLayerId:string;targetBinding:string;
  caseHash:string;sceneId:string;branchId:string;stateId:string;admissionCodes:string[];forecast:import('./native-anatomy-data').SelectedRouteForecast;
  geometry:{lengthMm:number;traversedNonTargetMm3:number|null;unknowns:string[]};
  preparation:{gridSpacingMm:number;allowEstimatedAlignment:boolean;layers:Record<string,{layerId:string;sampledMaskHash:string}>};
  measured:{actions:number;nonTargetRemovedMm3:number;targetRemovedMm3:number;originalTargetResidualMm3:number;elapsedSeconds:number;insertedTools:number;activeTools:number};
}
export interface SurgicalResponse {selectedPlanDecision?:SelectedPlanDecision}

export interface SurgicalPracticeEpisode {
  schema:'resectionlab.surgical-practice.v1';
  episodeId:string;
  parent:{branchId:string;position:number;stateId:string;caseHash:string;sceneId:string;
    modelHash:string;targetBinding:{regionId?:number;name:string;annotationHash:string;regions?:Array<{regionId:number;name:string;annotationHash:string}>};instrumentCatalogHash:string;
    actionsHash:string;checkpointSeal:string};
}
export interface SurgicalResponse {
  walkthroughCue?:import('./WalkthroughCue').PracticeCue;
  practiceAdmission?:{available:boolean;reason:string|null;checkpointSeal:string|null};
  practiceEpisode?:SurgicalPracticeEpisode;
  preparedViewOnlyReason?:string;
  practiceMetrics?:{originalTargetVolumeMm3:number|null;nonTargetBrainRemovedMm3:number|null};
  savedStateResume?:SavedStateResume;
}
export interface SurgicalRequest {retainBaseline?:true;checkpointSeal?:string;expectedEpisodeId?:string;guidedCueToken?:string;steppingRevision?:2|3;worldClockHz?:number;removalField?:true;fluidLawRevision?:2|3}
export interface SurgicalInteraction {
  /** The episode endpoint has to complete a frame with all deferred geometry installed. */
  requireSettledGeometry?:boolean;
  /** Native delivery credit. This is an installation, never proof of a presented frame. */
  onUnitInstalled?:(view:SurgicalView)=>void;
  /** Native motion with unchanged raster and controls, while the same renderer owns the view. */
  bindMotion?:(interaction:SurgicalInteraction,install:(next:SurgicalInteraction)=>void)=>()=>void;
  practiceHud?:{episodeId:string;originalTargetVolumeMm3?:number|null;nonTargetBrainRemovedMm3?:number|null};
  materialSection?:{
    identity:MaterialSectionIdentity;
    read:(request:MaterialSectionRequest)=>Promise<MaterialSectionResponse>;
  };
}

export interface MaterialSectionIdentity {
  caseHash:string;sceneId:string;stateId:string;branchId:string;position:number;frameIndex?:number;
}
export interface MaterialSectionRequest extends MaterialSectionIdentity {
  plane:import('./viewer/operativeSection').SectionPlane;
}
export type MaterialSectionResponse={status:'unavailable'}|(Omit<MaterialSectionIdentity,'frameIndex'>&{
  status:'ready';frameIndex:number|null;width:number;height:number;regionIdsU16LE:string;
  plane:MaterialSectionRequest['plane'];
  vascularCoverage?:{annularWallSamples:number;unboundVesselSamples:number};
  unresolvedVesselMaskBitsLE?:string;
});
export interface SurgicalApi {
  inspectMaterialSection?(input:MaterialSectionRequest):Promise<MaterialSectionResponse>;
}
/** The engine's answer to where a tool can work on the exposed cortex (desktop_bridge.sandbox_working_site): a registered pial site with the corridor's outward axis, or a named refusal. */
/** The volume of surgical freedom of a hand's instrument about its axis (physics_clearance.surgical_freedom), or what stands where it would. */
export type WorkingSpace={defined:true;volumeMm3:number;angleOfAttackDeg:{reference:'anterior'|'superior';alongReference:number;acrossReference:number};
  directions:Array<{azimuthDeg:number;leanDeg:number;limit:Array<{what:string;part:'tip'|'shaft'}>}>}|{defined:false;blockedBy:Array<{what:string;part:'tip'|'shaft'}>}
  |{defined:false;notMeasured:'budget'|'input'|'busy'|'failed'};
export type TouchReply={freedom?:WorkingSpace;freedomTouchFree?:WorkingSpace;status:'touching';contacts:Array<{what:string;kind:string;depthMm:number;samples:number}>;clearance?:{restoreMs:number;queryMs:number;spaceMs?:number}};
export type WorkingSiteReply=TouchReply|{status:'site';bore?:{followed:boolean;offsetMm:number;reason?:string};siteRasMm:number[];outwardRasUnit:number[];approachRasUnit:number[];normalRasUnit:number[];standoffRasMm:number[];standoffMm:number;distanceFromPointMm:number;veinEstimateVoxels:number;source:string;surface?:string;rule?:string;yielding?:string[];snappedMm?:number;clearance?:{minGapMm:number|null;tiltDeg:number;checked:number};routeViaExterior?:boolean;routeLiftMm?:number;routeFrom?:{position:number[];quaternion:number[]}|null}|{status:'refused';code:string;reason:string;straightStopMm?:number;instrumentInTheWay?:{name:string;everyWay:boolean}};
export interface SurgicalApi {
  sandboxReachMap?(input:import('./sandbox-reach').ReachRequest):Promise<import('./sandbox-reach').ReachReply>;
  sandboxWorkingSite?(input:{caseHash:string;pointRasMm:number[];avoidRasMm?:number[];minSeparationMm?:number;slot?:string;rollQuaternion?:number[];touching?:boolean|{freedomAxis:number[]};noPress?:boolean}):Promise<WorkingSiteReply>;surgicalLiveLoop?(input:import('./surgical-live-loop').LiveLoopRequest):Promise<import('./surgical-live-loop').LiveLoopSummary|null>;
  liveInput?(input:import('./surgical-live-loop').LiveInputRequest):Promise<unknown>;onEvent?(callback:(event:import('./surgical-live-loop').LiveEvent)=>void):()=>void;
  // Binary live state-stream frames (surgical-state-stream.ts), when the sidecar opened the stream pipe.
  onStream?(callback:(frame:import('./surgical-state-stream').StreamFrame)=>void):()=>void;
  // Persistent revision-3 episode (surgical-episode-run.ts): one request until stopped; its inputs go to its mailbox.
  surgicalEpisode?:import('./surgical-episode-run').EpisodeApi['surgicalEpisode'];
  episodeInput?:import('./surgical-episode-run').EpisodeApi['episodeInput'];
  episodeFieldConsumed?:import('./surgical-episode-run').EpisodeApi['episodeFieldConsumed']}
