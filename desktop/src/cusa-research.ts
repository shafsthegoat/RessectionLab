import type {SurgicalView} from './surgical-types';

type View = SurgicalView | null | undefined;
type ModelView = Pick<SurgicalView, 'physics'> & {scene?: Pick<SurgicalView['scene'], 'physics'>};
type Model = {enabled: true; profile: Record<string, unknown>};
type ParameterSpec = {label: string; min: number; max: number; default: number};
export const SELECTIVE_CUSA_SCHEMA = 'resectionlab.cusa-selective.v4';
const SUCTION_TRACTION_SCHEMA = 'resectionlab.suction-traction.v2';

function declaredModel(view: ModelView | null | undefined, key: string, schema: string): Model | null {
  const value = (view?.physics ?? view?.scene?.physics)?.[key];
  if (!value || typeof value !== 'object' || !('enabled' in value) || value.enabled !== true || !('profile' in value)) return null;
  const profile = value.profile;
  return profile && typeof profile === 'object' && 'schema' in profile && profile.schema === schema ? value as Model : null;
}

export function cusaContactModel(view: View): Model | null {
  return declaredModel(view, 'cusaV4', SELECTIVE_CUSA_SCHEMA)
    ?? declaredModel(view, 'cusaV3', 'resectionlab.cusa-contact.v3');
}

export function suctionGripAvailable(view: View, slot: string): boolean {
  return view?.slots[slot]?.instrument === 'frazier_suction' && !!declaredModel(view, 'suctionTractionV1', SUCTION_TRACTION_SCHEMA);
}

export function supportsFrazierCutWallGrip(view: ModelView & Pick<SurgicalView, 'operativeExposureV1'>): boolean {
  return !!view.operativeExposureV1 && !!declaredModel(view, 'suctionTractionV1', SUCTION_TRACTION_SCHEMA);
}

export function aspirationParameterSpecs(view: View, instrument: string | undefined): Record<string, ParameterSpec> {
  if (instrument === 'frazier_suction') {
    const vacuum = declaredModel(view, 'suctionTractionV1', SUCTION_TRACTION_SCHEMA)?.profile.defaultAspiration;
    return typeof vacuum === 'number' ? {aspiration: {label: 'Suction vacuum fraction', min: 0, max: 1, default: vacuum}} : {};
  }
  if (instrument !== 'cusa') return {};
  const model = cusaContactModel(view);
  if (!model) return {};
  if (model.profile.schema === SELECTIVE_CUSA_SCHEMA) {
    const {defaultAmplitude, defaultAspiration, defaultIrrigationMlPerMinute} = model.profile;
    if (typeof defaultAmplitude !== 'number' || typeof defaultAspiration !== 'number' || typeof defaultIrrigationMlPerMinute !== 'number') return {};
    return {
      amplitude: {label: 'CUSA amplitude fraction', min: 0, max: 1, default: defaultAmplitude},
      aspiration: {label: 'CUSA vacuum fraction', min: 0, max: 1, default: defaultAspiration},
      irrigation: {label: 'CUSA irrigation · mL/min', min: 0, max: 30, default: defaultIrrigationMlPerMinute},
      duty: cusaParameterSpecs.duty,
    };
  }
  const v2 = (view?.physics ?? view?.scene?.physics)?.profile?.schema === 'resectionlab.tissue-physics.v2';
  return v2 ? {power: cusaParameterSpecs.power, duty: cusaParameterSpecs.duty} : {power: cusaParameterSpecs.power};
}

export function cusaActionParameters(view:SurgicalView|null|undefined,slot:string,parameters:Record<string,number>):Record<string,number> {
  if(view?.slots[slot]?.instrument!=='cusa'||(view.physics??view.scene.physics)?.profile?.schema==='resectionlab.tissue-physics.v2'
      || cusaContactModel(view)?.profile.schema === SELECTIVE_CUSA_SCHEMA)return parameters;
  // Historical native requests have no duty parameter; retain their admission.
  const {duty:_,...supported}=parameters;
  return supported;
}

/** Opt new manual grips into the shift-aware hold when the saved scene supports it. */
export function suctionActionParameters(view:View,slot:string,operation:string,parameters:Record<string,number>):Record<string,number> {
  const {suctionTractionShiftRevision:_, ...draft}=parameters;
  const manual='suctionTractionShiftRevision' in parameters?draft:parameters;
  const hand=view?.slots[slot];
  if(!view?.operativeExposureV1||!view.brainShiftV1||!view.holds||view.holds[slot]||hand?.instrument!=='frazier_suction'||
      (operation!=='activate'&&operation!=='apply'))return manual;
  const model=declaredModel(view,'suctionTractionV1',SUCTION_TRACTION_SCHEMA);
  if(!model||model.profile.holdFrameRevision===1||hand.parameters?.suctionTractionShiftRevision===1)return manual;
  const vacuum=manual.aspiration??hand.parameters?.aspiration??model.profile.defaultAspiration;
  return typeof vacuum==='number'&&vacuum>0&&vacuum<=1?{...manual,suctionTractionShiftRevision:1}:manual;
}

export const cusaParameterSpecs={
  radiusMm:{label:'Fixed CUSA radius · mm',min:1.5,max:1.5,default:1.5},
  power:{label:'CUSA activation fraction',min:0,max:1,default:1},
  duty:{label:'CUSA duty fraction',min:0,max:1,default:1},
};
