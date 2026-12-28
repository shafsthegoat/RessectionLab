import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import {bleedingFilms, cavityDepths, cavityWallFinish, createResidentWallFilmScope, OOZE_FULL_RATE_MM3_PER_S, OOZE_STREAK_LENGTH_MM} from './cavityWallFinish.ts';

// A vertical wall (x = 0) sampled every 0.25 mm in y and z; gravity is -z.
const wall = [];
for (let y = -3; y <= 3; y += .25) for (let z = -8; z <= 2; z += .25) wall.push(0, y, z);
const positions = Float32Array.from(wall), at = (y, z) => wall.findIndex((_, i) => i % 3 === 0 && Math.abs(wall[i + 1] - y) < 1e-6 && Math.abs(wall[i + 2] - z) < 1e-6) / 3;

test('an active ooze site is a glistening spot feeding a thin streak down the wall along gravity', () => {
  const {blood, clot} = bleedingFilms(positions, [{point: [0, 0, 0], active: true, rate: 1}], [0, 0, -1]);
  assert.ok(blood[at(0, 0)] > .5);
  // Down the wall: still wet 2 mm below, thinning with length; never above the site or far to the side.
  assert.ok(blood[at(0, -2)] > .25 && blood[at(0, -2)] < blood[at(0, 0)]);
  assert.ok(blood[at(0, -2 * OOZE_STREAK_LENGTH_MM / 1.5)] < blood[at(0, -2)]);
  assert.ok(blood[at(0, 1.5)] < .01 && blood[at(1.5, -2)] < .01);
  assert.ok(clot.every(v => v === 0));
});

test('a rivulet runs from an active site down to the recorded pool level and stops there; a submerged site has none', () => {
  const {blood} = bleedingFilms(positions, [{point: [0, 0, 0], active: true, rate: OOZE_FULL_RATE_MM3_PER_S, runMm: 6}], [0, 0, -1]);
  // Still wet 5 mm down (past the free-standing streak's fade), dry under the pool's level.
  assert.ok(blood[at(0, -5)] > .4, String(blood[at(0, -5)]));
  assert.ok(blood[at(0, -7)] < .01);
  const under = bleedingFilms(positions, [{point: [0, 0, 0], active: true, rate: OOZE_FULL_RATE_MM3_PER_S, runMm: -2}], [0, 0, -1]).blood;
  assert.ok(under[at(0, 0)] > .5 && under[at(0, -2)] < .01, 'only the spot at the site under the liquid');
  // A slower site draws a fainter film.
  const slow = bleedingFilms(positions, [{point: [0, 0, 0], active: true, rate: OOZE_FULL_RATE_MM3_PER_S / 10, runMm: 6}], [0, 0, -1]).blood;
  assert.ok(slow[at(0, -3)] < .7 * blood[at(0, -3)]);
});

test('a stopped site is a small dull patch, not a streak; no site draws nothing', () => {
  const {blood, clot} = bleedingFilms(positions, [{point: [0, 0, 0], active: false, rate: 0}], [0, 0, -1]);
  assert.ok(clot[at(0, 0)] > .9 && clot[at(0, -2)] < .01 && blood.every(v => v === 0));
  const none = bleedingFilms(positions, [], [0, 0, -1]);
  assert.ok(none.blood.every(v => v === 0) && none.clot.every(v => v === 0));
});

test('the wall lamp light falls with depth by inverse square only and its finish is installed once', () => {
  const depth = cavityDepths(positions, [0, 0, 1]);
  assert.equal(depth[at(0, 2)], 0);
  assert.ok(Math.abs(depth[at(0, -8)] - 10) < 1e-6);
  const material = new THREE.MeshStandardMaterial();
  cavityWallFinish(material); cavityWallFinish(material);
  const shader = {uniforms: {}, vertexShader: '#include <begin_vertex>', fragmentShader: '#include <color_fragment>\n#include <roughnessmap_fragment>\n#include <normal_fragment_maps>\n#include <clearcoat_normal_fragment_maps>\n#include <lights_fragment_end>'};
  material.onBeforeCompile(shader, null);
  assert.equal(shader.vertexShader.match(/attribute float bloodFilm/g).length, 1);
  assert.match(shader.fragmentShader, /smoothstep\(\.3,7\.0,vCavityDepth\)/);
  // Fine relief is sampled in physical rest space and differentiated on the displayed surface.
  assert.match(shader.vertexShader, /vWallRestMm=mat3\(modelMatrix\)\*position/);
  assert.match(shader.fragmentShader, /wallBand\(vWallRestMm,\.90\).*wallBand\(vWallRestMm\+17\.,\.22\)/);
  assert.match(shader.fragmentShader, /wallGradient\(normal,-vViewPosition,height\)\*\(1\.-liningCover\)/);
  assert.match(shader.fragmentShader, /normal=normalize\(normal-\.74\*reliefGradient\)/);
  assert.match(shader.fragmentShader, /wetNormal=normalize\(normal-1\.25\*reliefGradient\)/);
  // Highlights: per-tissue roughness with a floor, and the specular falling off with depth (to 0.15 by 7 mm).
  assert.match(shader.fragmentShader, /roughnessFactor=max\(/);
  assert.match(shader.fragmentShader, /reflectedLight\.directSpecular\*=\.35\*specDepth/);
  // Depth acts only through the lamp's inverse square at the working distance (about 15 % at 25 mm).
  assert.match(shader.fragmentShader, /float specDepth=\(300\.0\*300\.0\//);
  assert.match(shader.fragmentShader, /clearcoatNormal=normalize\(clearcoatNormal-\.74\*reliefGradient\)/);
  // Unrecorded texture is achromatic. A separately supplied blood film can tighten the wet lobe.
  assert.match(shader.fragmentShader, /diffuseColor\.rgb\*=1\.\+dot\(wallBands,vec2\(/);
  assert.doesNotMatch(shader.fragmentShader, /float mottle|,blush=/);
  assert.match(shader.fragmentShader, /recordedFilm=clamp\(vBlood,0\.,1\.\)\*\(1\.-liningCover\)/);
  assert.match(shader.fragmentShader, /float a=wetRoughness\*wetRoughness/);
  // Wet parenchyma: wrapped (subsurface-like) falloff with a per-tissue scatter tint, a bounded narrow wet
  // lobe, the lamp's white only (no cyan fill colour), and less light from the mouth on steep walls.
  assert.match(shader.fragmentShader, /wrapGain/);
  assert.match(shader.fragmentShader, /wetSpec\/\(1\.\+wl\//);
  assert.match(shader.fragmentShader, /reflectedLight\.indirectDiffuse=dot\(reflectedLight\.indirectDiffuse,LUM\)\/albLum/);
  assert.match(shader.fragmentShader, /reflectedLight\.indirectDiffuse\*=mix\(/);
  // Without a cavity field there is no obscurance; with one, the field is sampled over the wall.
  assert.doesNotMatch(shader.fragmentShader, /wallTissueAt/);
  const lit = new THREE.MeshStandardMaterial();
  cavityWallFinish(lit, {uCavityOn: {value: true}, uCavity: {value: null}, uCavityOrigin: {value: new THREE.Vector3()}, uCavityStep: {value: .25}, uCavityLevel: {value: .5}});
  const shader2 = {uniforms: {}, vertexShader: '#include <begin_vertex>', fragmentShader: '#include <clipping_planes_fragment>\n#include <color_fragment>\n#include <roughnessmap_fragment>\n#include <normal_fragment_maps>\n#include <clearcoat_normal_fragment_maps>\n#include <lights_fragment_end>'};
  lit.onBeforeCompile(shader2, null);
  assert.match(shader2.fragmentShader, /occ\+=wallTissueAt\(/);
  assert.ok(shader2.uniforms.uCavityLevel);
});

test('source-rest injury marks use retained tissue for contusion and the removed side for laceration', () => {
  const fragmentShader = '#include <color_fragment>';
  const marks = {uMarksOn: {value: true}, uMarks: {value: null}, uMarksOrigin: {value: new THREE.Vector3()}};
  const material = new THREE.MeshStandardMaterial();
  cavityWallFinish(material, undefined, {...marks, sourceRest: true});
  const shader = {uniforms: {}, vertexShader: '#include <begin_vertex>', fragmentShader};
  material.onBeforeCompile(shader, null);
  assert.match(shader.vertexShader, /vWallRest=position;.*vWallRestNormal=normal;/);
  assert.match(shader.fragmentShader, /retainedMark=wallMarkAt\(vWallRest-offset\)/);
  assert.match(shader.fragmentShader, /smoothstep\(\.08,\.45,retainedMark.r\)/);
  assert.match(shader.fragmentShader, /wallMarkAt\(vWallRest\+offset\).g/);
  const legacy = new THREE.MeshStandardMaterial();
  cavityWallFinish(legacy, undefined, marks);
  const legacyShader = {uniforms: {}, vertexShader: '', fragmentShader};
  legacy.onBeforeCompile(legacyShader, null);
  assert.doesNotMatch(legacyShader.fragmentShader, /wallMarkAt\(vWallRest\+offset\)/);
  assert.notEqual(material.customProgramCacheKey(), legacy.customProgramCacheKey());
});

test('binary material bands use the carved field to soften lighting while preserving occlusion and injury sampling', () => {
  const field = {uCavityOn: {value: true}, uCavity: {value: null}, uCavityOrigin: {value: new THREE.Vector3()},
    uCavityStep: {value: .25}, uCavityLevel: {value: .5}};
  const shader = mode => {
    const material = new THREE.MeshStandardMaterial();
    const code = {uniforms: {}, vertexShader: '#include <begin_vertex>',
      fragmentShader: '#include <clipping_planes_fragment>\n#include <color_fragment>\n#include <normal_fragment_maps>\n#include <lights_fragment_end>\n#include <opaque_fragment>'};
    const marks = {uMarksOn: {value: true}, uMarks: {value: null}, uMarksOrigin: field.uCavityOrigin, sourceRest: true};
    cavityWallFinish(material, field, marks, undefined, mode);
    material.onBeforeCompile(code, null);
    return {path: material.customProgramCacheKey(), fragment: code.fragmentShader};
  };
  const binary = shader('field'), distance = shader('facet'), front = shader('front');
  assert.match(front.fragment, /float depth=max\(vCavityDepth,0\.\)/);
  assert.match(front.fragment, /float apertureLight=.*exp.*\n\s+\+.*exp/);
  assert.match(front.fragment, /float incident=dot\(reflectedLight.directDiffuse,LUM\)/);
  assert.match(front.fragment, /wetSpec\*=lit\*/);
  assert.match(front.fragment, /edgeReturn=lampWhite\*lit\*lip\*wet/);
  assert.match(front.fragment, /open=mix\(open,ndv/);
  assert.match(front.fragment, /specDepth\*=glossGain/);
  assert.match(front.fragment, /float facing=smoothstep.*open/);
  assert.match(front.fragment, /outgoingLight=mix\(outgoingLight,totalDiffuse\+gloss\*retained,floorFacing/);
  assert.doesNotMatch(binary.fragment+distance.fragment,/floorFacing/);
  assert.doesNotMatch(front.fragment, /vec3 facet=cross|bandCarveAt/);
  assert.doesNotMatch(binary.fragment + distance.fragment, /apertureLight/);
  assert.doesNotMatch(binary.fragment, /vec3 facet=cross/);
  assert.match(distance.fragment, /vec3 facet=cross/);
  assert.match(binary.fragment, /float h=2\.\*uCavityStep/);
  assert.match(binary.fragment, /normal=normalize\(normal\+tangent\*\.5\*clamp\(agreement\*2\.,0\.,1\.\)/);
  assert.doesNotMatch(distance.fragment, /bandCarveAt/);
  assert.match(binary.fragment, /float height=.*\*\.5;/);
  assert.match(binary.fragment, /occ\+=wallTissueAt/);
  for (const {fragment} of [binary, distance, front]) {
    assert.deepEqual(fragment.match(/if\([^;\n]+\)discard;/g), ['if(vCavityKeep<0.)discard;']);
    assert.match(fragment, /wallMarkAt\(vWallRest\+offset\)/);
  }
  assert.notEqual(binary.path, distance.path);
});

test('a wall where every site is bleeding reads wet red; the same wall after tamponade is dry with no char; bipolar chars', () => {
  // A 10 x 10 mm wall patch with a site every 0.5 mm (denser than the sheen threshold).
  const pts = [], sites = [];
  for (let x = 0; x <= 10; x += .5) for (let y = 0; y <= 10; y += .5) { pts.push(x, y, 0); sites.push([x, y, 0]); }
  const positions = Float32Array.from(pts), at = (stop) => sites.map(point => ({point, active: stop === 0, rate: 1, stop}));
  const wet = bleedingFilms(positions, at(0), [0, -1, 0]), pressed = bleedingFilms(positions, at(3), [0, -1, 0]), burnt = bleedingFilms(positions, at(1), [0, -1, 0]);
  const mean = a => a.reduce((s, v) => s + v, 0) / a.length;
  // A thin translucent film where sites are dense (the tissue shows through), not an opaque band.
  assert.ok(mean(wet.blood) > .35 && mean(wet.blood) < .5 && mean(wet.clot) === 0);
  assert.ok(mean(pressed.blood) === 0 && Math.max(...pressed.clot) <= .3 + 1e-6, 'tamponade leaves a faint mark below the char threshold');
  assert.ok(mean(burnt.clot) > .9, 'bipolar coagulation marks the bed');
});

test('the indexed films equal a brute-force sum over every site within the stated reach (0.01)', async () => {
  const m = await import('./cavityWallFinish.ts');
  let seed = 11; const r = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const pos = new Float32Array(3 * 3000).map(() => r() * 30 - 15);
  const sites = Array.from({length: 300}, () => ({point: [r() * 30 - 15, r() * 30 - 15, r() * 30 - 15], active: r() > .3, rate: r() * .02,
    stop: r() > .5 ? 1 : 3, ...(r() > .5 ? {runMm: r() * 6 - 1} : {})}));
  const {blood, clot} = m.bleedingFilms(pos, sites, [0, 0, -1]);
  const smooth = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
  const norm = 1 / (2 * Math.PI * m.OOZE_DENSITY_SIGMA_MM ** 2), strongest = Math.max(0, ...sites.filter(s => !s.active).map(s => m.STOP_MARK[s.stop] ?? 1));
  let worst = 0;
  for (let v = 0; v < 3000; v++) {
    let film = 0, active = 0, stopped = 0, dry = 0;
    for (const s of sites) {
      const d = [0, 1, 2].map(a => pos[3 * v + a] - s.point[a]), dist2 = d[0] ** 2 + d[1] ** 2 + d[2] ** 2, w = norm * Math.exp(-dist2 / (2 * m.OOZE_DENSITY_SIGMA_MM ** 2));
      if (!s.active) { const mark = m.STOP_MARK[s.stop] ?? 1; stopped += w * mark; dry = Math.max(dry, mark * Math.exp(-dist2 / (m.CLOT_PATCH_MM ** 2))); continue; }
      active += w;
      const along = -d[2], across = Math.sqrt(Math.max(0, dist2 - along * along)), strength = Math.min(1, .45 + .55 * s.rate / m.OOZE_FULL_RATE_MM3_PER_S);
      const lateral = along > 0 ? Math.exp(-(across ** 2) / m.OOZE_STREAK_HALF_WIDTH_MM ** 2) : 0;
      const streak = !lateral ? 0 : s.runMm === undefined ? lateral * Math.exp(-along / m.OOZE_STREAK_LENGTH_MM)
        : s.runMm > 0 ? lateral * (1 - .35 * Math.min(1, along / s.runMm)) * smooth(s.runMm + .3, s.runMm, along) : 0;
      film = Math.max(film, strength * Math.max(Math.exp(-dist2 / m.OOZE_SPOT_MM ** 2), .8 * streak));
    }
    const sheen = smooth(m.OOZE_SHEEN_DENSITY * .4, m.OOZE_SHEEN_DENSITY * 2, active);
    worst = Math.max(worst, Math.abs(blood[v] - Math.max(.4 * sheen, film * (1 - sheen))),
      Math.abs(clot[v] - Math.max(dry, strongest * smooth(m.OOZE_SHEEN_DENSITY * .2, m.OOZE_SHEEN_DENSITY, stopped))));
  }
  assert.ok(worst < .01, 'worst ' + worst);
});

test('resident clot reuse tracks the exact local stopped buckets and global strongest mark', () => {
  const positions = new Float32Array([0, 0, 0, 1.2, -.8, .4]);
  const local = {point: [0, 0, 0], active: false, rate: 0, stop: 1};
  const remote = {...local, point: [50, 0, 0]};
  const down = [0, 0, -1], evaluate = createResidentWallFilmScope();
  const count = (points, sites) => {
    let calls = 0;
    const exp = Math.exp;
    Math.exp = x => { calls++; return exp(x); };
    try {
      return {calls: () => calls, ...evaluate(() => bleedingFilms(points, sites, down))};
    } finally {
      Math.exp = exp;
    }
  };
  const initial = count(positions, [local, remote]);
  assert.ok(initial.calls() > 0);
  const reference = structuredClone(initial.clot, {transfer: [initial.clot.buffer]});
  const distantChange = [local, {...remote, point: [55, 0, 0]}];
  const reused = count(positions, distantChange);
  assert.equal(reused.calls(), 0);
  assert.deepEqual(reused.clot, reference);
  assert.ok(count(positions.slice(), distantChange).calls() > 0, 'a remeshed chunk uses a new buffer');
  const changed = [{...local, point: [1, 0, 0], stop: 3}, remote];
  assert.deepEqual(count(positions, changed).clot, bleedingFilms(positions, changed, down).clot);
  const weaker = [changed[0], {...remote, stop: 3}];
  const lowerCeiling = count(positions, weaker);
  assert.ok(lowerCeiling.calls() > 0, 'the strongest mark changed outside the chunk');
  assert.deepEqual(lowerCeiling.clot, bleedingFilms(positions, weaker, down).clot);
  const activeChange = [...weaker, {point: [1, 0, 0], active: true, rate: .003, runMm: .5}];
  const wet = evaluate(() => bleedingFilms(positions, activeChange, [0, -1, 0]));
  assert.deepEqual(wet, bleedingFilms(positions, activeChange, [0, -1, 0]));
});

test('a remeshed chunk only reuses vertices with exactly matching coordinates and stopped neighbors', () => {
  const previous = new Float32Array([0, 0, 0, 30, 0, 0]);
  const remeshed = new Float32Array([30, 0, 0, 0, 0, 0, .1, 0, 0]);
  const nearby = {point: [0, 0, 0], active: false, rate: 0, stop: 1};
  const far = {...nearby, point: [30, 0, 0]};
  const down = [0, 0, -1], evaluate = createResidentWallFilmScope();
  const count = (positions, sites) => {
    let calls = 0;
    const exp = Math.exp;
    Math.exp = x => { calls++; return exp(x); };
    try {
      const result = evaluate(() => bleedingFilms(positions, sites, down, 1, 17));
      return {...result, calls};
    } finally {
      Math.exp = exp;
    }
  };
  const first = count(previous, [nearby, far]);
  assert.equal(first.calls, 4);
  structuredClone(first.clot, {transfer: [first.clot.buffer]});
  const sites = [{...nearby, point: [.4, 0, 0]}, far];
  const second = count(remeshed, sites);
  assert.equal(second.calls, 4, 'recompute the moved and locally changed vertices only');
  assert.deepEqual(second.clot, bleedingFilms(remeshed, sites, down).clot);
  assert.equal(count(remeshed.slice(), sites).calls, 0, 'an identical remesh reuses all vertices');
  evaluate.forget([17]);
  assert.equal(count(remeshed.slice(), sites).calls, 6, 'a removed chunk leaves no reusable generation');
});

test('native wall films refilm only the pieces whose geometry or sites changed, equal to a full refilm (A11)', async()=>{
  const {OperativeSourceScene}=await import('./operativeSourceScene.ts');
  const piece=offset=>{
    const g=new THREE.BufferGeometry(),n=64,p=new Float32Array(3*n);
    for(let i=0;i<n;i++){p[3*i]=offset+(i%8)*.5;p[3*i+1]=Math.floor(i/8)*.5;p[3*i+2]=5-.02*i;}
    g.setAttribute('position',new THREE.BufferAttribute(p,3));
    g.setAttribute('bloodFilm',new THREE.BufferAttribute(new Float32Array(n),1));
    g.setAttribute('clotFilm',new THREE.BufferAttribute(new Float32Array(n),1));
    return {mesh:new THREE.Mesh(g)};
  };
  const make=(rim,tiles)=>{
    const s=Object.create(OperativeSourceScene.prototype);
    Object.assign(s,{affine:[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],shape:[16,16,16],outwardVoxel:[0,0,1],nativeFilmsKey:'',
      nativeFilmPieces:new WeakMap(),materialBand:{wall:rim,tiles:new Map(tiles.map((t,i)=>[i,{piece:t}]))}});
    return s;
  };
  const wounds=(flow)=>({keys:Uint32Array.from([1]),width:12,rows:Float64Array.from([1.5,1.5,4.6,flow,1,0,0,0,0,0,0,1])});
  const view=flow=>({nativeWorldV1:{gravityRasUnit:[0,0,-1]},woundsV1:wounds(flow),coagulationV1:{keys:Uint32Array.from([(2*16+2)*16+4]),rows:Float64Array.from([1.2])}});
  const arrays=pieces=>pieces.map(t=>[...t.mesh.geometry.getAttribute('bloodFilm').array,...t.mesh.geometry.getAttribute('clotFilm').array]);
  const rim=piece(0),a=piece(4),b=piece(8);
  const live=make(rim,[a,b]);
  live.updateNativeBleeding(view(2));
  const before=a.mesh.geometry.getAttribute('bloodFilm').version;
  const b2=piece(8.25);
  live.materialBand.tiles.set(1,{piece:b2});
  live.updateNativeBleeding(view(2));
  assert.equal(a.mesh.geometry.getAttribute('bloodFilm').version,before,'an unchanged tile keeps its films');
  const fresh=make(piece(0),[piece(4),piece(8.25)]);
  fresh.updateNativeBleeding(view(2));
  assert.deepEqual(arrays([rim,a,b2]),arrays([fresh.materialBand.wall,...[...fresh.materialBand.tiles.values()].map(t=>t.piece)]));
  live.updateNativeBleeding(view(3));
  const again=make(piece(0),[piece(4),piece(8.25)]);
  again.updateNativeBleeding(view(3));
  assert.notEqual(a.mesh.geometry.getAttribute('bloodFilm').version,before,'changed sites refilm every piece');
  assert.deepEqual(arrays([rim,a,b2]),arrays([again.materialBand.wall,...[...again.materialBand.tiles.values()].map(t=>t.piece)]));
});

test('native film uniforms keep gravity, active rates, sealed and cleared sites, with an exact dense fallback',async()=>{
  const {NativeWallFilms}=await import('./cavityWallFinish.ts');
  const films=new NativeWallFilms(),u=films.uniforms;
  const sites=[{point:[2,4,8],active:true,rate:.006},{point:[2,7,8],active:false,rate:0,stop:1}];
  assert.ok(films.update(sites,[0,0,-2],.5));
  assert.equal(u.filmCount.value,2);
  assert.deepEqual(u.filmSites.value[0].toArray(),[2,4,8,.7250000000000001]);
  assert.equal(u.filmSites.value[1].w,-1);
  assert.deepEqual(u.filmDown.value.toArray(),[0,0,-1]);
  assert.equal(u.filmSpacing.value,.5);
  assert.equal(films.update(Array(33).fill(sites[0]),[0,0,-1],1),false);
  assert.equal(u.filmCount.value,-1);
  assert.ok(films.update([],[0,0,-1],1));
  assert.equal(u.filmCount.value,0);
});

test('dense thermal films send only affected rest blocks and include erasure',async()=>{
  const {NativeFilmBlocks,rimBlock}=await import('./nativeFilmBlocks.ts');
  const blocks=new NativeFilmBlocks(),rim={positions},remote={positions:positions.map(x=>x+80)};
  const tiles=new Map([[5,remote]]);
  const marks=[...Array(100)].map((_,i)=>({point:[.01*i,1,0],rate:0,stop:1,active:false}));
  const input={spacing:1,points:Float64Array.from(marks.flatMap(m=>m.point))};
  const initial=blocks.update(input,rim,tiles);
  assert.deepEqual(initial.get(rimBlock),bleedingFilms(positions,marks,[0,0,-1]).clot);
  assert.ok(initial.get(5).every(x=>x===0));
  assert.equal(blocks.update(input,rim,tiles).size,0);
  const next=blocks.update({...input,points:Float64Array.of(80,80,80)},rim,tiles);
  assert.ok(next.get(rimBlock).every(x=>x===0));
  assert.ok(next.get(5).some(x=>x>0));
  tiles.delete(5);
  assert.equal(blocks.update({...input,points:Float64Array.of(81,80,80)},rim,tiles).size,0);
});
