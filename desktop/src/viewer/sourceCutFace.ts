/** Tissue layers of the cut faces of the source-surface scene (display only).
 *
 * A kerf wall carries, per vertex, its depth below the cut edge (`cutDepth`)
 * and the wall's full depth there (`cutTotal`), in millimetres of the working
 * grid. These materials draw the layers a surgeon sees on that face from those
 * two numbers: outer table, diploe and inner table on bone; skin, fat, galea
 * and pericranium on scalp; a single pale band on the dura. The layer
 * thicknesses are illustrative proportions of the measured face, not
 * segmented layers. Where a start names the scalp's layers, a cut's depths are
 * moved so that the bands fall on them (`strataDepth`, `nativeHeadBand.ts`). */
import * as THREE from 'three';
import {operativeColors} from './operativeMaterial.ts';

import type {CutFaceKind} from './cutFaceBands.ts';
export {cutFaceBands, type CutFaceKind} from './cutFaceBands.ts';

/** 1 while Inspect cut looks down a cut: the light then comes along the cut's own walls, so its depth is not in their shade. */
export const cutLampUniform = {value: 0};

const FINISH = `
float cutHash(vec3 q){q=fract(q*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
float cutNoise(vec3 p){vec3 c=floor(p),f=fract(p);f=f*f*(3.-2.*f);
  return mix(mix(mix(cutHash(c),cutHash(c+vec3(1,0,0)),f.x),mix(cutHash(c+vec3(0,1,0)),cutHash(c+vec3(1,1,0)),f.x),f.y),
    mix(mix(cutHash(c+vec3(0,0,1)),cutHash(c+vec3(1,0,1)),f.x),mix(cutHash(c+vec3(0,1,1)),cutHash(c+vec3(1,1,1)),f.x),f.y),f.z);}`;

/** A flap's rest offset attribute (zero where a geometry has none), declared once. */
const restDeclaration = (vertex: string) => (vertex.includes('attribute vec3 finishRestOffset') ? '' : 'attribute vec3 finishRestOffset;\n');

/** Colours (linear-space hex) of each band, top to bottom. */
const PALETTE: Record<CutFaceKind, string[]> = {
  // cortical outer table, cancellous diploe (red-brown marrow), cortical inner table
  bone: ['#e9dcc3', '#94573f', '#e2d3b8'],
  // epidermis, dermis, subcutaneous fat, galea, areolar tissue and pericranium
  scalp: ['#9c5e4e', '#dcab9b', '#e6ae7c', '#eee6dc', '#c79f92'],
  dura: ['#e8ddd8'],
};

// Share the registered surface finish where the uncut shoulder meets it.
function outerBone(rest: string) {
  return `
        float broad=cutNoise(${rest}*.18)-.5,mid=cutNoise(${rest}*.7+9.)-.5,pits=cutNoise(${rest}*4.3+2.);
        vec3 tint=vec3(1.+.10*broad,1.+.06*broad-.03*mid,1.-.05*broad-.06*mid);
        diffuseColor.rgb*=tint*(1.+.10*mid)*mix(1.,.72,smoothstep(.86,.95,pits));`;
}

/** A skin that a cut without a width splits says at each vertex how far (mm) the cut is, by `cutDepth` = distance - LIP_EDGE. An intact one holds 0. */
export const LIP_EDGE = 50;
/** Width (mm, illustrative) of the raw edge each lip shows: a closed cut is a hairline of twice that, drawn by its share of a pixel when it is thinner. */
const RAW_EDGE = .03;

/** Install the layered cut-face finish in a kerf-wall material (idempotent). `light` says how a scalp wall is lit below its
 * edge: as a closed cut, by the measured gape of the cut (`cutGap` attribute, `cutGap.ts`), or as a face in the open. */
export function cutFaceFinish(material: THREE.MeshStandardMaterial, kind: CutFaceKind, preserveSurface = false, light: 'closed' | 'gape' | 'open' = 'closed', marrow = false) {
  const gape = light === 'gape';
  if (material.userData.cutFace === kind) return;
  material.userData.cutFace = kind;
  const colours = PALETTE[kind].map((hex) => new THREE.Color(hex));
  const previous = material.onBeforeCompile, key = material.customProgramCacheKey();
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    colours.forEach((c, i) => (shader.uniforms[`uCut${i}`] = {value: c}));
    if (kind === 'scalp') shader.uniforms.uCutLamp = cutLampUniform;
    shader.vertexShader = (gape ? 'attribute float cutGap;varying float vCutGap;\n' : '') +
      'attribute float cutDepth;attribute float cutTotal;varying float vCutDepth;varying float vCutTotal;varying vec3 vCutRest;\n' +
      shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n' + (gape ? 'vCutGap=cutGap;' : '') + 'vCutDepth=cutDepth;vCutTotal=cutTotal;vCutRest=position;');
    if (kind==='bone') shader.uniforms.uOuterBone = {value:new THREE.Color(operativeColors.bone)};
    if (marrow) shader.vertexShader = 'attribute float cutMarrow;varying float vCutMarrow;\n' +
      shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvCutMarrow=cutMarrow;');
    const uniforms = (marrow ? 'varying float vCutMarrow;' : '') + (kind==='bone' ? 'uniform vec3 uOuterBone;' : kind==='scalp' ? 'uniform float uCutLamp;' : '') + colours.map((_, i) => `uniform vec3 uCut${i};`).join('');
    let body: string;
    if (kind === 'bone') body = `
      float d=vCutDepth,t=max(vCutTotal,.01);
      // The cut wall is the isosurface of the cut's field: only its part within the vault is bone.
      if(d<0.||d>t)discard;
      ${marrow ? 'float diploe=smoothstep(.35,.65,vCutMarrow);' : `float outer=clamp(.32*t,.8,2.2),inner=clamp(.2*t,.6,1.5);
      float s=min(1.,.85*t/(outer+inner));outer*=s;inner*=s;
      float w=.12;
      float diploe=smoothstep(outer-w,outer+w,d)*(1.-smoothstep(t-inner-w,t-inner+w,d));`}
      // Cancellous bone: marrow spaces and bleeding points; cortical bone: dense, faintly lamellar.
      float pores=cutNoise(vCutRest*3.1),fine=cutNoise(vCutRest*7.3+5.);
      vec3 spongy=uCut1*(.72+.42*pores)*mix(1.,.55,step(.74,fine));
      vec3 cortical=mix(uCut0,uCut2,${marrow ? 'smoothstep(.2*t,.8*t,d)' : 'step(t*.5,d)'})*(.94+.08*cutNoise(vCutRest*1.7));
      diffuseColor.rgb=uOuterBone;
      ${outerBone('vCutRest')}
      diffuseColor.rgb=mix(diffuseColor.rgb,mix(cortical,spongy,diploe),smoothstep(0.,.25,d));`;
    else if (kind === 'scalp') body = `
      float d=vCutDepth,t=max(vCutTotal,.01);
      float dermis=min(clamp(.3*t,.6,2.2),.5*t),deep=max(t-clamp(.22*t,.5,1.6),.6*t);
      float w=.1;
      float lob=cutNoise(vCutRest*1.9),fine=cutNoise(vCutRest*5.7+3.);
      vec3 fat=uCut2*(.86+.22*lob)*mix(1.,.82,smoothstep(.6,.75,fine));
      vec3 c=mix(uCut0,uCut1,smoothstep(.12,.3,d));
      c=mix(c,fat,smoothstep(dermis-w,dermis+w,d));
      float galea=deep+.55*(t-deep);
      c=mix(c,uCut3,smoothstep(deep-w,deep+w,d));
      c=mix(c,uCut4,smoothstep(galea-w,galea+w,d));
      // Its edge keeps the skin's own colour. Light reaches a point of the wall through the mouth of the cut: a closed cut is a dark
      // line below its lips, and the layers show as the lips are drawn apart (cutGap.ts) or are lit straight down (Inspect cut).
      float open=${gape ? 'vCutGap/(vCutGap+d+.01)' : light === 'open' ? '1.' : '0.'};
      c=mix(c,vec3(.16,.035,.035),(1.-smoothstep(.04,.3,open))*${gape ? '.85' : '.6'}*smoothstep(.25,1.1,d)*(1.-uCutLamp));
      diffuseColor.rgb=${preserveSurface ? 'mix(diffuseColor.rgb,c,smoothstep(0.,.15,d))' : 'c'};`;
    else body = `
      diffuseColor.rgb=uCut0*(.96+.06*cutNoise(vCutRest*4.));`;
    const condition = preserveSurface ? 'if (vCutDepth > 0.0)' : '';
    const lip = preserveSurface && kind === 'scalp' ? `if(vCutDepth<-1.){
      float away=vCutDepth+${LIP_EDGE.toFixed(1)},px=max(fwidth(vCutDepth),1e-5);
      float raw=clamp((${RAW_EDGE}-away)/px+.5,0.,1.)-clamp((-${RAW_EDGE}-away)/px+.5,0.,1.);
      diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.16,.035,.035),.85*raw);}` : '';
    shader.fragmentShader = (gape ? 'varying float vCutGap;' : '') + 'varying float vCutDepth;varying float vCutTotal;varying vec3 vCutRest;' + uniforms + '\n' + FINISH + '\n' +
      shader.fragmentShader.replace('#include <color_fragment>', '#include <color_fragment>\n' + condition + '{' + body + '}' + lip);
    if (kind === 'bone') {
      // Bias only the cut bone's lamp lookup, in physical world mm. The
      // third row converts a distance along the directional light's axis
      // into orthographic shadow depth even when the fitted range changes.
      // Leave the caster, camera depth and every other receiver untouched.
      shader.vertexShader = shader.vertexShader.replace('#include <shadowmap_vertex>', `#include <shadowmap_vertex>
        #if defined(USE_SHADOWMAP) && NUM_DIR_LIGHT_SHADOWS > 0
          mat4 lampDepth = directionalShadowMatrix[0];
          const float CUT_BONE_LAMP_BIAS_MM = .09;
          float stepBias = CUT_BONE_LAMP_BIAS_MM * length(vec3(lampDepth[0].z,lampDepth[1].z,lampDepth[2].z));
          #ifdef USE_REVERSED_DEPTH_BUFFER
            vDirectionalShadowCoord[0].z += stepBias;
          #else
            vDirectionalShadowCoord[0].z -= stepBias;
          #endif
        #endif`);
      shader.fragmentShader = shader.fragmentShader.replace('#include <roughnessmap_fragment>',
        '#include <roughnessmap_fragment>\nroughnessFactor=mix(.86,roughnessFactor,smoothstep(0.,.25,vCutDepth));');
      // A little diffuse fill from the microscope side of the cavity.
      // Use the normal of the lit face in view space, not a screen-space
      // gradient. Light falls off from the outer to the inner table.
      shader.fragmentShader = shader.fragmentShader.replace('#include <opaque_fragment>', `
        {
          float depthRatio = clamp(vCutDepth/max(vCutTotal,.01),0.,1.);
          float wallLight = .5+.5*dot(normal,normalize(vec3(-.55,.76,.36)));
          // Illustrative falloff inside the wall. Keep the lip light and
          // let the face looking away from the lamp darken more quickly.
          float opticalDepth = depthRatio*(1.60-1.05*wallLight);
          float fill = mix(.37,.055,depthRatio)*(.40+.60*wallLight);
          // Contact shadow at the registered inner rim. Its width is illustrative.
          float rim = smoothstep(0.,.20,vCutTotal-vCutDepth);
          vec3 cutLight = (outgoingLight*exp(-opticalDepth)+diffuseColor.rgb*fill)*mix(.52,1.,rim);
          outgoingLight = mix(outgoingLight,cutLight,smoothstep(0.,.25,vCutDepth));
        }
        #include <opaque_fragment>`);
    }
  };
  material.customProgramCacheKey = () => key + '/cut-face-v' + (kind === 'scalp' ? 5 : 2) + '-' + kind + (light === 'closed' ? '' : '/' + light) + (marrow ? '/marrow' : '') + (preserveSurface ? '/incision-2' : '') + (kind === 'bone' ? '/lamp-depth' : '') + (kind === 'bone' ? '/wall-light-v4' : '');
  material.needsUpdate = true;
}

/** The two faces of the assumed dural sheet: the outer face is the dura's
 * outer layer; the back face (seen once the leaf is reflected) its smooth,
 * paler inner surface. Fine collagen grain, travelling with the rest position. */
export function duraSheetFinish(material: THREE.MeshStandardMaterial) {
  if (material.userData.duraSheet) return;
  material.userData.duraSheet = true;
  const inner = new THREE.Color('#e6dedd');
  const previous = material.onBeforeCompile, key = material.customProgramCacheKey();
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    shader.uniforms.uDuraInner = {value: inner};
    shader.vertexShader = restDeclaration(shader.vertexShader) + 'varying vec3 vDuraRest;\n' +
      shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvDuraRest=position+finishRestOffset;');
    shader.fragmentShader = 'varying vec3 vDuraRest;uniform vec3 uDuraInner;\n' + FINISH + '\n' +
      shader.fragmentShader.replace('#include <color_fragment>', `#include <color_fragment>
      {
        // Collagen bundles run in sheets: a fine directional grain, and faint meningeal tone.
        float grain=cutNoise(vDuraRest*vec3(5.5,1.4,5.5))-.5,broad=cutNoise(vDuraRest*.45)-.5;
        diffuseColor.rgb*=1.+.13*grain+.08*broad;
        if(!gl_FrontFacing)diffuseColor.rgb=mix(diffuseColor.rgb,uDuraInner,.55);
      }`);
    // Illustrative scatter from the incident environment. Preserve a cool
    // membrane in the wall shadow and soften the coaxial highlight.
    shader.fragmentShader = shader.fragmentShader.replace('#include <opaque_fragment>', `
      outgoingLight = outgoingLight/(1.+1.45*outgoingLight) + 2.1*reflectedLight.indirectDiffuse;
      #include <opaque_fragment>`);
  };
  material.customProgramCacheKey = () => key + '/dura-sheet-v3';
  material.needsUpdate = true;
}

/** Subtle natural variation of the bone surface: broad mottling between ivory,
 * yellow and grey, fine vascular foramina. Rest coordinates, so a parked flap
 * keeps its pattern. */
export function boneSurfaceFinish(material: THREE.MeshStandardMaterial) {
  if (material.userData.boneSurface) return;
  material.userData.boneSurface = true;
  const previous = material.onBeforeCompile, key = material.customProgramCacheKey();
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    shader.vertexShader = restDeclaration(shader.vertexShader) + 'varying vec3 vBoneRest;\n' +
      shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvBoneRest=position+finishRestOffset;');
    shader.fragmentShader = 'varying vec3 vBoneRest;\n' + FINISH + '\n' +
      shader.fragmentShader.replace('#include <color_fragment>', `#include <color_fragment>
      {
        ${outerBone('vBoneRest')}
      }`);
  };
  material.customProgramCacheKey = () => key + '/bone-surface';
  material.needsUpdate = true;
}

/** One thermal field for all source sheets and cut faces. Install lazily (no program change on a cold start).
 * The texture modulates the lit finish so the local grain, cut layers and coagulation marks are retained. */
export class NativeHeatFinish {
  private installed = new WeakSet<THREE.Material>();
  private uniforms = {
    uHeatOn: {value: false}, uHeat: {value: null as THREE.Data3DTexture | null},
    uHeatOrigin: {value: new THREE.Vector3()},
  };
  set(box: ReturnType<typeof import('./nativeWorld.ts').nativeHeatBox>) {
    const u = this.uniforms;
    u.uHeatOn.value = !!box;
    const old = u.uHeat.value;
    if (!box) { old?.dispose(); u.uHeat.value = null; return; }
    const [w, h, d] = box.size;
    u.uHeatOrigin.value.fromArray(box.origin);
    if (old && old.image.width === w && old.image.height === h && old.image.depth === d) {
      old.image.data = box.data;
      old.needsUpdate = true;
      return;
    }
    old?.dispose();
    const texture = new THREE.Data3DTexture(box.data, w, h, d);
    texture.format = THREE.RGFormat;
    texture.minFilter = texture.magFilter = THREE.LinearFilter;
    texture.needsUpdate = true;
    u.uHeat.value = texture;
  }
  has(material: THREE.Material) { return this.installed.has(material); }
  install(material: THREE.Material, bone: boolean, coordinate = 'position', compileOnly = false) {
    if ((!compileOnly && !this.uniforms.uHeatOn.value) || this.installed.has(material)) return;
    this.installed.add(material);
    const previous = material.onBeforeCompile, key = material.customProgramCacheKey();
    material.onBeforeCompile = (shader, renderer) => {
      previous.call(material, shader, renderer);
      Object.assign(shader.uniforms, this.uniforms);
      const declaration = coordinate === 'position' || shader.vertexShader.includes('attribute vec3 '+coordinate)
        ? '' : 'attribute vec3 '+coordinate+';\n';
      shader.vertexShader = declaration + 'varying vec3 vHeatRest;\n' +
        shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvHeatRest='+coordinate+';');
      shader.fragmentShader = `
        uniform bool uHeatOn;
        uniform highp sampler3D uHeat;
        uniform vec3 uHeatOrigin;
        varying vec3 vHeatRest;
      ` + shader.fragmentShader.replace('#include <opaque_fragment>', `
        if (uHeatOn) {
          vec3 uvw = (vHeatRest-uHeatOrigin+.5)/vec3(textureSize(uHeat,0));
          float tone = texture(uHeat,uvw).${bone ? 'g' : 'r'};
          ${bone ? `
          // The trilinear sample already spans the neighbouring cells.
          // Keep the rim tied to the local dose, without a second dilation
          // along each triangle normal. Preserve the texture and illumination.
          float stain = tone*tone;
          outgoingLight *= mix(vec3(1.),vec3(.69,.56,.46),stain);` : `
          float grey = dot(outgoingLight,vec3(.2126,.7152,.0722));
          outgoingLight = mix(outgoingLight,vec3(grey),.65*tone)*(1.-.76*tone);`}
        }
        #include <opaque_fragment>`);
    };
    material.customProgramCacheKey = () => key+'/native-heat-local/'+coordinate+'/'+bone;
    material.needsUpdate = true;
  }
}
