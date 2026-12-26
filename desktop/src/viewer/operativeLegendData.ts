import type {SurgicalView} from '../surgical-types';
import {inverseAffine, transformPoint} from './coordinates.ts';
import type {Point3} from './coordinates.ts';
import {layerAppearance} from './workspaceSettings.ts';
import type {ViewerWorkspaceSettings} from './workspaceSettings.ts';
import {operativeSurfaceStyle} from './operativeMaterial.ts';
import {TISSUE_CLASSES, WALL_TISSUE_SRGB, wallTissueOf} from './cavityTissue.ts';
import type {WallTissue} from './cavityTissue.ts';

function object(value:unknown):Record<string,unknown> {
  return value && typeof value==='object' && !Array.isArray(value) ? value as Record<string,unknown> : {};
}
const text=(v:unknown)=>typeof v==='string'&&v.length ? v : undefined;
const words=(v:string)=>v.replaceAll('_',' ');

/** `layers` are the case layers the surfaces are drawn from: a mesh takes its colour from the layer's kind (a vein, an artery, gray matter), where the engine's
 * region knows only its material class (a vessel, soft tissue). A swatch is the colour of its surface. */
export function operativeLegend(scene:SurgicalView['scene'],settings:ViewerWorkspaceSettings,layers:ReadonlyArray<{name:string;kind?:string;displayKind?:string}>=[]) {
  const source=scene.source?.adapter;
  const records=object(source?.sourceLayers);
  const manifest=object(source?.sourceManifest);
  const manifestLayers=Array.isArray(manifest.layers)?manifest.layers.map(object):[];
  const acquisitions=Array.isArray(manifest.series)?manifest.series.map(object):[];
  return scene.regions.map(region=>{
    const record=object(records[region.name]);
    const layer=manifestLayers.find(row=>row.id===record.layerId);
    const acquisition=acquisitions.find(row=>row.id===layer?.source_series);
    const p=object(record.provenance);
    const model=text(p.model), supplied=p.kind==='observed_source_annotation';
    const sourceLabel=text(layer?.label)??text(record.layerId)??region.name;
    const isVessel=['vessel','vessels','artery','vein','sinus'].includes(region.material);
    const title=region.target
      ? (supplied?'Supplied ':'')+words(sourceLabel)
      : isVessel && model ? words(region.material)+' estimate' : words(sourceLabel);
    const color=layerAppearance(region.name,region.color,settings,region.material).color;
    const surface=layers.find(item=>item.name===region.name),drawn=surface?.displayKind??surface?.kind??region.material;
    return {name:region.name,title,target:region.target,isVessel,layerId:text(record.layerId),
      model,method:text(p.method)??model,review:text(record.reviewStatus)??text(layer?.review_status),
      series:text(acquisition?.modality)??text(layer?.source_series),sampling:text(record.sampling),
      sourceColor:color,fieldColor:operativeSurfaceStyle(drawn,settings)?.color??color,
      registeredAffine:record.registeredAffine,shape:object(record.sourceArray).shape};
  });
}

const cutFaceWords:Record<WallTissue,string>={white:'white matter',grey:'grey matter',rim:'tumour rim',core:'tumour core',vessel:'vessel'};

/** What the colours of a cut face mean: the classes this case's labels can paint a cut wall with, in the wall's own colours (`cavityTissue.ts`). A colour is
 * the model's label of the tissue at that face. The tumour label and a vessel say estimated where every layer of the class is an estimate, as the hand cards do. */
export function cutFaceKey(regions:ReadonlyArray<{name:string;material:string}>,layers:ReadonlyArray<{name:string;provenance?:string}>=[]) {
  return TISSUE_CLASSES.flatMap(tissue=>{
    const members=regions.filter(region=>wallTissueOf(region.name,region.material)===tissue);
    if(!members.length)return [];
    const estimated=(tissue==='rim'||tissue==='core'||tissue==='vessel')&&
      members.every(region=>layers.find(layer=>layer.name===region.name)?.provenance==='estimated');
    return [{tissue,words:(estimated?'estimated ':'')+cutFaceWords[tissue],color:WALL_TISSUE_SRGB[tissue]}];
  });
}

export function originalLabelLocation(row:ReturnType<typeof operativeLegend>[number],ras:Point3) {
  const a=row.registeredAffine, shape=row.shape;
  if(!Array.isArray(a)||a.length!==4||!a.every(r=>Array.isArray(r)&&r.length===4&&r.every(Number.isFinite))||
    !Array.isArray(shape)||shape.length!==3||!shape.every(n=>Number.isSafeInteger(n)&&n>0))return null;
  try {
    const point=transformPoint(inverseAffine(a),ras).map(Math.round);
    if(!point.every(Number.isFinite))return null;
    return {point,within:point.every((n,i)=>n>=0&&n<shape[i])};
  } catch { return null; }
}
