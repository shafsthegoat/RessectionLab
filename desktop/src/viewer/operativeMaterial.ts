import * as THREE from 'three';
import type {ViewerWorkspaceSettings} from './workspaceSettings';
import {UNASSISTED_VEIN,unassisted} from '../field-display.ts';
import {ILLUSTRATIVE_PIAL_ROUGHNESS,setLesionFinish} from './generatedTissueFinish.ts';
// Tissue colour is illustrative. Linked slice overlays retain the original label palette.
export const operativeColors={brain:'#c68788',grayMatter:'#b38b8b',whiteMatter:'#dbc1b1',bone:'#d5bd91',
  dura:'#d2bcb3',tumor:'#aa7188',tumorCore:'#9b8a8f',tumorRim:'#b8908b',csf:'#a3b9bc',ventricles:'#82a8b3',artery:'#b85f58',vein:'#3f4f86',sinus:'#746a85'} as const;

/** Opacity of the assumed arachnoid: the sulcal vessels and darker CSF show through it. */
export const ARACHNOID_OPACITY=.22;

export function neutralLesionAppearance(kind: string | undefined, settings?: ViewerWorkspaceSettings) {
  return kind === 'tumor' && settings?.operativeView === 'surgeon' && settings.microscope?.tissueStyle !== 'labels' &&
    !settings.microscope?.inspectionCutaway && !settings.microscope?.inspectionTransparency;
}

/** Labels the unassisted display does not tell apart, in colour, gloss or finish. */
const parenchyma=new Set(['whiteMatter','white-matter','tract','tumor','tumorCore','tumorRim']);
export function operativeSurfaceStyle(kind:string|undefined,settings:ViewerWorkspaceSettings){
  if(settings.operativeView!=='surgeon'||settings.microscope?.tissueStyle==='labels')return null;
  // Use the surrounding parenchymal finish for exposed lesion geometry in ordinary optics.
  // Its depth, ownership, scan signal and any accepted resection faces stay physical.
  if(neutralLesionAppearance(kind,settings)||unassisted()&&parenchyma.has(kind??''))kind='grayMatter';
  switch(kind){
    case 'scalp':return {color:'#bf8d7e',roughness:.64};
    case 'galea':return {color:'#dcc7b9',roughness:.6};
    case 'diploe':return {color:'#ae8b71',roughness:.88};
    case 'brain':case 'soft_tissue':case 'tissue':case 'head-envelope':return {color:operativeColors.brain,roughness:.53};
    case 'gray-matter':case 'grayMatter':return {color:operativeColors.grayMatter,roughness:.53};
    // A tract bundle is not visible as such in an operative field.
    case 'white-matter':case 'whiteMatter':case 'tract':return {color:operativeColors.whiteMatter,roughness:.64};
    case 'extracranial':return {color:'#9a6356',roughness:.62};
    case 'tumor':return {color:operativeColors.tumor,roughness:.58};
    // Cut faces of the generated tumour (cavity wall only). The core: grey, fleshy and vascular,
    // distinct from cortex and white matter. The rim: an infiltrated margin, near brain tone.
    // The assumed arachnoid over a sulcus: a thin, glistening, faintly milky membrane.
    case 'arachnoid':return {color:'#efe3df',roughness:.1};
    case 'tumorCore':return {color:operativeColors.tumorCore,roughness:.5};
    case 'tumorRim':return {color:operativeColors.tumorRim,roughness:.54};
    case 'vessel':case 'vessels':return {color:'#ac6579',roughness:.67};
    case 'artery':case 'vein':case 'sinus':return {color:kind==='artery'||!unassisted()?operativeColors[kind]:UNASSISTED_VEIN,roughness:.46};
    case 'bone':case 'skull':return {color:operativeColors.bone,roughness:.86};
    case 'membrane':return {color:operativeColors.dura,roughness:.4};
    // Illustrative, uncalibrated wet collagen under the same lamp as the dry cut edge.
    case 'dura':return {color:'#afc6cc',roughness:.50};
    case 'csf':case 'ventricles':return {color:operativeColors[kind],roughness:.44};
    default:return null;
  }
}

// Many source pieces share a palette. Parse each hex style once during
// the native appearance pass. Color.set copies the result into the material.
export class SourcePalette {
  private readonly values=new Map<string,THREE.Color>();
  resolve(style:string){
    const hit=this.values.get(style);
    if(hit)return hit;
    if(!/^#[0-9a-f]{6}$/i.test(style))return style;
    const value=new THREE.Color(style);
    this.values.set(style,value);
    return value;
  }
}

export function applyOperativeSurface(material:THREE.MeshStandardMaterial,kind:string|undefined,settings:ViewerWorkspaceSettings,acceptedRegisteredPia=false,palette?:SourcePalette){
  if(kind==='tumor')setLesionFinish(material,unassisted()||neutralLesionAppearance(kind,settings));
  if(unassisted()&&parenchyma.has(kind??''))kind='grayMatter';
  material.userData.setBoneTransmission?.(settings.operativeView==='surgeon' && settings.microscope?.tissueStyle!=='labels' &&
    !settings.microscope?.inspectionCutaway && !settings.microscope?.inspectionTransparency && !material.transparent && material.opacity===1);
  const active=material.userData.tissueFinish;
  if(active)active.value=settings.microscope?.tissueStyle!=='labels'&&(settings.operativeView==='surgeon'||settings.layerOpacity&&Object.values(settings.layerOpacity).every(o=>o===1));
  const pia=material.userData.illustrativePialFinish as {value:boolean}|undefined;
  if(pia)pia.value=acceptedRegisteredPia&&settings.operativeView==='surgeon'&&settings.microscope?.tissueStyle!=='labels'&&
    !settings.microscope?.inspectionCutaway&&!settings.microscope?.inspectionTransparency&&!material.transparent&&material.opacity===1;
  if(material.userData.operativePia)material.userData.operativePia.value=!!palette&&acceptedRegisteredPia&&
    settings.operativeView==='surgeon'&&settings.microscope?.tissueStyle!=='labels'&&!material.transparent;
  const wet=material.userData.wetFilm as {value:number;strength:number}|undefined;
  // The registered pia keeps its dielectric return. Only the assumed camera-facing film is bypassed.
  if(wet)wet.value=settings.operativeView==='surgeon'&&settings.microscope?.tissueStyle!=='labels'&&!pia?.value?wet.strength:0;
  const style=operativeSurfaceStyle(kind,settings);
  if(style){material.color.set(palette?.resolve(style.color)??style.color);material.roughness=pia?.value?ILLUSTRATIVE_PIAL_ROUGHNESS:style.roughness;material.metalness=0;}
  else if(material instanceof THREE.MeshPhysicalMaterial)material.roughness=.43;
  else material.roughness=kind==='tumor'?.48:['vessel','vessels','artery','vein','sinus'].includes(kind??'')?.32:.52;
  if(palette&&style&&['vein','artery','sinus'].includes(kind??''))material.roughness=.31;
}
