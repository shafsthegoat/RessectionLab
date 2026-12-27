# Rehearsal performance · Sixteen milliseconds of scripting per frame (A10, December 18)

Part of [Rehearsal performance](../rehearsal-performance.md).

##### Sixteen milliseconds of scripting per frame (A10, December 18)

**Where the time goes.** A9's two slow *cutting* windows include worker
installs and simultaneous field changes. Isolate the terms on the same
prepared start, 1440 × 900, hidden Electron, recording off, same A9
native build (binary SHA-256 `1eb09198964140a911e72d986d413d9616fb77096947e6581a05d9026f654748`,
separate source receipt to isolate concurrent solver development, no
stale override). All timings here are indicative. Tables give one-minute
load at start and end and swap used in MiB. Each column is a separate
app launch, 60 s CDP CPU profile at 800 µs sampling divided by actual
completed fences. Script includes GC and work outside render, excludes
idle and program samples. Self ranks are exclusive, frame ranks inclusive
from VolumeRenderer.render, in ms per completed frame. Parent and child
times overlap. Names include source-map line numbers, viewer = VolumeRenderer,
source = operativeSourceScene, motion = acceptedSurfaceMotion, cortex =
nativeCorticalMotion, episode = surgical-episode, Three and core = Three.js
module and core. A minified or anonymous function retains its mapped line.

The second sample in each launch disables just the live-session and
live-render harness anatomy listeners for 15 s. Their frame counter stayed
at zero while a separate sampler continued counting fences. This is a
diagnostic only. The ordinary gate keeps **all** listeners. An isolated 10 s
sample rotates WebGL elapsed queries by draw group on alternate frames.
GPU values are medians in ms of sums within a sampled group, including
scheduling and pipeline waits. Different groups sample different frames,
and on this driver the intervals include overlapping pipeline time.
They cannot be added to infer frame time. Other includes instruments,
source anatomy and vessel passes. Zero means a measured zero, dash
means no result. The draw probe wrapper in CPU stacks forwards calls to
Three without issuing these queries. Last, a 3 s call-count sample
instruments selected functions. Each table's load and swap cover these
adjacent samples too.

Idle left both hands at rest. Free motion swept the right CUSA ±1 mm
at 1.2 mm/s after retracting 3 mm. Contact moved the switched-off
CUSA 5 mm along its shaft and held it, the other hand parked. Every
submitted contact frame reported contact. Only pia and deformation
changed, with the same 600 removed cells throughout. A preliminary
continuous steer that also changed removal was excluded.

| Idle | Before | After |
| --- | --- | --- |
| Load / swap MiB | 2.39 → 2.18 / 945 | 3.74 → 2.06 / 1528 → 1496 |
| Fences / fps | 3029 / 50.48 | 3082 / 51.36 |
| Script / frame callback ms | 6.09 / 3.08 | 4.08 / 2.28 |
| Observers / script with observers off | 0.24 / 6.41 | 0.18 / 4.78 |
| Draws median / objects / meshes | 388 / 1218 / 1152 | 388 / 1218 / 1152 |
| Submitted / contact / distinct positions | 3029 / 0 / 1 | 3082 / 0 / 1 |
| Units / pia / deformation / wall | 2402 / 0 / 0 / 0 | 2401 / 0 / 0 / 0 |
| GPU shadow / pia / patch / rim / wall / post / other | 1.19 / 4.66 / 0.00 / 0.00 / — / 10.15 / 24.50 | 1.23 / 4.74 / 0.00 / 0.00 / — / 10.26 / 24.01 |
| Call count frames / field update / source summary | 126 / 120 / 246 | 132 / 120 / 252 |
| Self 1 | Three:1759:needsUpdate 0.454 | Three:1759:needsUpdate 0.413 |
| Self 2 | postMessage 0.424 | postMessage 0.205 |
| Self 3 | Three:17233:renderBufferDirect 0.359 | Three:17233:Yb.renderBufferDirect 0.173 |
| Self 4 | source:4399:appearance 0.264 | setTimeout 0.154 |
| Self 5 | clientWaitSync 0.237 | tick 0.140 |
| Self 6 | viewer:2323:applySourceAppearance 0.203 | clientWaitSync 0.135 |
| Self 7 | checkVisibility 0.134 | viewer:3899:anon 0.125 |
| Self 8 | viewer:3867:anon 0.133 | core:12972:traverse 0.119 |
| Self 9 | Three:15043:refreshMaterialUniforms 0.128 | Three:1623:setup 0.119 |
| Self 10 | Three:18407:setProgram 0.126 | checkVisibility 0.095 |
| Self 11 | Three:1623:setup 0.125 | bindVertexArray 0.088 |
| Self 12 | materialBoundarySurface.ts:2058:materialBoundaryOf 0.120 | source:4639:anon 0.071 |
| Self 13 | setTimeout 0.114 | anon 0.066 |
| Self 14 | core:12972:traverse 0.114 | Three:5064:arraysEqual 0.058 |
| Self 15 | viewer:4172:U 0.095 | Three:9569:renderObject 0.058 |
| Self 16 | source:4584:anon 0.093 | viewer:4204:U 0.058 |
| Self 17 | Three:6123:upload 0.092 | Three:18407:setProgram 0.056 |
| Self 18 | bindVertexArray 0.081 | core:25925:intersectsObject 0.056 |
| Self 19 | sourcePickingBvh.ts:225:probe 0.080 | Three:17897:projectObject 0.055 |
| Self 20 | materialBoundarySurface.ts:44:tP 0.076 | sourcePickingBvh.ts:244:probe 0.050 |
| Frame 1 | viewer:3974:render 3.082 | viewer:4006:render 2.284 |
| Frame 2 | Three:17674:render 2.355 | Three:17674:Yb.render 1.653 |
| Frame 3 | microscopeOptics.ts:137:render 2.242 | microscopeOptics.ts:137:render 1.470 |
| Frame 4 | vesselSlabContext.ts:96:renderAnatomyScene 2.224 | vesselSlabContext.ts:96:renderAnatomyScene 1.456 |
| Frame 5 | draw probe wrapper 2.013 | draw probe wrapper 1.335 |
| Frame 6 | Three:17233:renderBufferDirect 1.983 | Three:17233:Yb.renderBufferDirect 1.307 |
| Frame 7 | Three:18015:renderScene 1.873 | Three:18015:renderScene 1.144 |
| Frame 8 | Three:18165:renderObjects 1.866 | Three:18165:renderObjects 1.140 |
| Frame 9 | Three:18192:renderObject 1.853 | Three:18192:renderObject 1.129 |
| Frame 10 | Three:18407:setProgram 0.860 | Three:1623:setup 0.642 |

| Free motion | Before | After |
| --- | --- | --- |
| Load / swap MiB | 2.18 → 1.95 / 945 | 2.06 → 0.95 / 1496 → 1472 |
| Fences / fps | 3024 / 50.40 | 3076 / 51.26 |
| Script / frame callback ms | 6.35 / 3.12 | 4.49 / 2.45 |
| Observers / script with observers off | 0.24 / 6.62 | 0.19 / 4.96 |
| Draws median / objects / meshes | 408 / 1218 / 1152 | 408 / 1218 / 1152 |
| Submitted / contact / distinct positions | 3024 / 0 / 134 | 3076 / 0 / 134 |
| Units / pia / deformation / wall | 2401 / 0 / 0 / 0 | 2401 / 0 / 0 / 0 |
| GPU shadow / pia / patch / rim / wall / post / other | 1.19 / 4.61 / 0.00 / 0.00 / — / 10.02 / 24.55 | 1.19 / 4.63 / 0.00 / 0.00 / — / 10.22 / 25.59 |
| Call count frames / field update / source summary | 129 / 121 / 250 | 130 / 121 / 251 |
| Self 1 | Three:1759:needsUpdate 0.447 | Three:1759:needsUpdate 0.385 |
| Self 2 | postMessage 0.412 | viewer:3899:anon 0.210 |
| Self 3 | Three:17233:renderBufferDirect 0.346 | postMessage 0.209 |
| Self 4 | clientWaitSync 0.230 | Three:17233:Yb.renderBufferDirect 0.191 |
| Self 5 | source:4399:appearance 0.223 | core:12972:traverse 0.168 |
| Self 6 | materialBoundarySurface.ts:2058:materialBoundaryOf 0.178 | setTimeout 0.161 |
| Self 7 | checkVisibility 0.133 | tick 0.122 |
| Self 8 | sourcePickingBvh.ts:225:probe 0.125 | clientWaitSync 0.120 |
| Self 9 | Three:18407:setProgram 0.124 | checkVisibility 0.104 |
| Self 10 | Three:15043:refreshMaterialUniforms 0.123 | Three:1623:setup 0.103 |
| Self 11 | Three:1623:setup 0.122 | anon 0.084 |
| Self 12 | setTimeout 0.119 | sourcePickingBvh.ts:244:probe 0.081 |
| Self 13 | viewer:2323:applySourceAppearance 0.113 | source:4639:anon 0.068 |
| Self 14 | materialBoundarySurface.ts:44:tP 0.108 | Three:18407:setProgram 0.067 |
| Self 15 | viewer:3867:anon 0.102 | core:25925:intersectsObject 0.065 |
| Self 16 | core:12972:traverse 0.100 | bindVertexArray 0.060 |
| Self 17 | Three:6123:upload 0.095 | Three:17897:projectObject 0.060 |
| Self 18 | viewer:4172:U 0.095 | Three:5064:arraysEqual 0.058 |
| Self 19 | anon 0.094 | Three:6123:upload 0.054 |
| Self 20 | source:4584:anon 0.086 | Three:9569:renderObject 0.054 |
| Frame 1 | viewer:3974:render 3.119 | viewer:4006:render 2.452 |
| Frame 2 | Three:17674:render 2.430 | Three:17674:Yb.render 1.707 |
| Frame 3 | microscopeOptics.ts:137:render 2.346 | microscopeOptics.ts:137:render 1.633 |
| Frame 4 | vesselSlabContext.ts:96:renderAnatomyScene 2.317 | vesselSlabContext.ts:96:renderAnatomyScene 1.625 |
| Frame 5 | draw probe wrapper 2.090 | draw probe wrapper 1.389 |
| Frame 6 | Three:17233:renderBufferDirect 2.063 | Three:17233:Yb.renderBufferDirect 1.365 |
| Frame 7 | Three:18015:renderScene 2.035 | Three:18015:renderScene 1.311 |
| Frame 8 | Three:18165:renderObjects 2.029 | Three:18165:renderObjects 1.304 |
| Frame 9 | Three:18192:renderObject 2.014 | Three:18192:renderObject 1.297 |
| Frame 10 | Three:18407:setProgram 0.973 | Three:1623:setup 0.574 |

| Contact | Before | After |
| --- | --- | --- |
| Load / swap MiB | 3.91 → 3.25 / 945 | 1.03 → 2.21 / 1472 |
| Fences / fps | 2623 / 43.71 | 2853 / 47.55 |
| Script / frame callback ms | 13.62 / 3.31 | 9.59 / 2.62 |
| Observers / script with observers off | 0.10 / 13.99 | 0.08 / 10.28 |
| Draws median / objects / meshes | 514 / 1228 / 1162 | 514 / 1228 / 1162 |
| Submitted / contact / distinct positions | 2623 / 2623 / 2391 | 2853 / 2853 / 2338 |
| Units / pia / deformation / wall | 2401 / 2401 / 2401 / 0 | 2401 / 2401 / 2401 / 0 |
| GPU shadow / pia / patch / rim / wall / post / other | 1.79 / 4.73 / 1.97 / 9.12 / 18.48 / 10.17 / 30.22 | 1.79 / 4.82 / 2.18 / 8.87 / 17.98 / 10.28 / 29.20 |
| Call count frames / field update / source summary | 119 / 119 / 238 | 123 / 120 / 243 |
| Self 1 | motion:216:sampleRest 2.298 | motion:279:sampleRest 1.437 |
| Self 2 | sourcePickingBvh.ts:195:probeBounds 0.663 | Three:1759:needsUpdate 0.719 |
| Self 3 | motion:74:constructor 0.644 | episode:1169:episodeViewFields 0.515 |
| Self 4 | Three:1759:needsUpdate 0.589 | motion:410:applyAcceptedSurfaceMotion 0.497 |
| Self 5 | episode:1169:episodeViewFields 0.548 | cortex:175:sample 0.280 |
| Self 6 | motion:345:applyAcceptedSurfaceMotion 0.534 | cortex:137:update 0.229 |
| Self 7 | incrementalVertexUpdate.ts:56:applyMovedVertices 0.372 | cortex:230:protect 0.227 |
| Self 8 | Three:17233:renderBufferDirect 0.344 | Three:17233:Yb.renderBufferDirect 0.188 |
| Self 9 | cortex:175:sample 0.292 | incrementalVertexUpdate.ts:60:applyMovedVertices 0.182 |
| Self 10 | cortex:137:update 0.257 | (garbage collector) 0.176 |
| Self 11 | cortex:230:protect 0.253 | source:3461:poseMaterialBand 0.155 |
| Self 12 | source:4399:appearance 0.248 | motion:87:SJ 0.150 |
| Self 13 | cortex:279:sheet 0.228 | Three:17897:projectObject 0.136 |
| Self 14 | (garbage collector) 0.213 | viewer:2393:updateAcceptedSurfaces 0.136 |
| Self 15 | viewer:2323:applySourceAppearance 0.203 | Three:1623:setup 0.122 |
| Self 16 | source:3415:poseMaterialBand 0.179 | core:25925:intersectsObject 0.119 |
| Self 17 | postMessage 0.172 | postMessage 0.116 |
| Self 18 | Three:1623:setup 0.170 | nativeWorld.ts:283:at 0.106 |
| Self 19 | viewer:2370:updateAcceptedSurfaces 0.145 | source:4639:anon 0.097 |
| Self 20 | Three:17897:projectObject 0.142 | setTimeout 0.093 |
| Frame 1 | viewer:3974:render 3.309 | viewer:4006:render 2.618 |
| Frame 2 | Three:17674:render 2.976 | Three:17674:Yb.render 2.281 |
| Frame 3 | microscopeOptics.ts:137:render 2.417 | draw probe wrapper 1.711 |
| Frame 4 | vesselSlabContext.ts:96:renderAnatomyScene 2.394 | Three:17233:Yb.renderBufferDirect 1.677 |
| Frame 5 | draw probe wrapper 2.324 | microscopeOptics.ts:137:render 1.605 |
| Frame 6 | Three:17233:renderBufferDirect 2.279 | vesselSlabContext.ts:96:renderAnatomyScene 1.573 |
| Frame 7 | Three:18015:renderScene 1.999 | Three:18015:renderScene 1.381 |
| Frame 8 | Three:18165:renderObjects 1.996 | Three:18165:renderObjects 1.376 |
| Frame 9 | Three:18192:renderObject 1.989 | Three:18192:renderObject 1.368 |
| Frame 10 | Three:18407:setProgram 0.963 | Three:1623:setup 0.968 |

Before A10 the frame callback used about half of idle scripting. The count interval
found shadow-camera fitting, surgical animation, fading, section cap,
vessel-depth setup, camera readback, vessel evidence, allocation census
and a scene matrix walk once per frame in all three states. A second
source summary ran per install. Field optics updated once per unit,
including idle. The liquid floor itself was lazy. The tool depth cue
already runs off the render callback every 140 ms, but contact still
spent 1.09 ms per completed frame in the ray, 0.66 refitting bounds.
Pose-only units ran source appearance on every install (inclusive
0.58 / 0.42 ms per idle / moving frame). Three's needsUpdate checks
the attributes bound to a program on each draw. No layout routine
made the top twenty, and disabling harness listeners did not reproduce
a drop in script time. The timings above are from the corresponding
load and swap rows. Only 174 objects had matrixAutoUpdate in each
state. The pressure run acquired ten initial wall tiles, then no new
wall revisions.

In the final build, scripting time fell by 33%, 29% and 30%.
**FAIL** at 4.08 / 4.49 / 9.59 ms against 4 / 4 / 8. Of that,
2.28 / 2.45 / 2.62 ms was in the frame callback. All 2401 contact
units in the measured interval still updated the sheet and deformation.
The pressure install p95 fell from 8.5 to 5.9 ms. The rest stencil
still took 1.44 ms self per completed frame. The listeners-off samples
were slower in every state. Listener cost alone cannot explain the gap.
The final counts still show animation, fading, section cap, vessel
depth, camera readback, vessel evidence, allocation census and a
matrix walk every frame. Lamp fit is entered each frame but can
return on equal inputs. Fixed roots leave 172 objects on automatic
matrices. Frame and per-unit summaries and optical admission remain,
including the measurements required by the harness. Reusing the
expensive parts preserves current pose, optics and meter timestamps.
Numbers here use the before and after environments above.

The same native unit stream played through the pre-A9 desktop
(a6b02fc6) and A9 (1eb4bc04). Both had 1,264 objects, 1,198 meshes,
46 wall tiles and 974 vessel pieces at each stop. The grouped draws
below use renderer.info at capture, including the shadow pass. A9
changed what a tile retains, without multiplying the number of
scene objects. Counting scene nodes alone overstates the drawing
cost because the field of view culls most vessels.

| Build and window | Load / swap MiB | Deep, revision 655 | Inspect, revision 979 | Profile, revision 979 |
| --- | --- | ---: | ---: | ---: |
| Before A9, 1440 | 3.70 → 3.22 / 945 → 937 | 217 | 189 | 222 |
| A9, 1440 | 2.32 → 1.96 / 945 | 217 | 189 | 222 |
| Before A9, 1050 | 3.22 → 3.05 / 937 | 212 | 185 | 215 |
| A9, 1050 | 2.12 → 2.33 / 945 | 212 | 185 | 215 |

**Two passes on steady work.** The first makes source appearance,
visibility, owner binding, camera fit, level uniforms and sheet ray
bounds follow changes to their inputs. Fixed roots stop forcing a
world-matrix multiply down the source tree. Native sheet normals
still sum triangles in face order. The depth cue and cursor use
the same accelerated ray path. The existing 140 ms cue interval,
motion-triggered probes and all draw passes remain. The first
native fence poll is at 10 ms, then retries as before. Only a
successful WebGL poll completes a frame.

The second shares identical vessel materials without changing per-path
visibility or picking. It precomputes interpolation weights when the
same active displacement cells recur, with exact id and shape checks.
Every draw still visits visible geometry and sets per-object transforms.
See the [invalidation rules](../../desktop/src/viewer/README.md).
Same steady runs as above. Script is ms per completed frame, viewer
install and native probe are p95 ms per call.

| Pass | State | Load / swap MiB | Script | Frame callback | Viewer install | Probe | Draws | Materials |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| pre | idle | 2.39 → 2.18 / 945 | 6.09 | 3.08 | 1.4 | 2.4 | 388 | 1091 |
| pre | free | 2.18 → 1.95 / 945 | 6.35 | 3.12 | 1.3 | 2.6 | 408 | 1091 |
| pre | press | 3.91 → 3.25 / 945 | 13.62 | 3.31 | 8.5 | 7.2 | 514 | 1091 |
| first | idle | 2.24 → 2.04 / 937 | 4.66 | 2.82 | 0.5 | 1.9 | 388 | 1091 |
| first | free | 2.04 → 1.72 / 937 | 5.06 | 3.03 | 0.5 | 1.8 | 408 | 1091 |
| first | press | 1.72 → 2.11 / 937 | 10.39 | 3.26 | 5.9 | 3.2 | 514 | 1091 |
| second | idle | 2.89 → 2.14 / 897 | 4.07 | 2.26 | 0.5 | 2.1 | 388 | 123 |
| second | free | 2.14 → 1.45 / 897 | 4.37 | 2.33 | 0.4 | 1.9 | 408 | 123 |
| second | press | 1.45 → 1.94 / 897 | 16.48 | 2.87 | 12.6 | 3.1 | 514 | 123 |

The 4 / 4 / 8 ms targets remain **FAIL** after two attempts.
Pressure regressed on the second attempt. The bound-weight sampler
alone took 7.52 ms self per frame, compared with 1.52 ms for the
first pass's sampler. The checked-in combination keeps shared
materials and the first pass's much smaller table of corner
**addresses** only.
A different approach would be to drive accepted surface motion from
a resident field rather than resample every affected vertex on the CPU.
Batching vessel draws would also need a depth-order comparison.

Focused viewer tests and type check passed for both experiments
(71 tests, 2.27 → 2.24 / 937, then 103, 2.45 → 2.89 / 897).

**Stable rim slots and local welds.** The [worker and reader](../../desktop/src/viewer/README.md)
use separate slot tables for vertex payloads and ordered triangles.
A region can split, merge or change numbering without resending its
other edge payloads. A greedy weld can now resume at an unmodified
bridge. Previous decisions are reusable only while both candidate
edges and both current endpoints match exactly. Globally constrained
walks and forced tails are still solved as a whole.

Replayed A9's frozen 223 requests (initial build then 222 updates),
comparing each reconstructed result to an independent fresh build.
The SHA-256 covers canonical rim and tile arrays, ordered by key,
including tissue, depth, hidden faces and patch columns. All 223
hashes match individually. SHA-256 of their concatenated hex strings
is `0ee1866467e93fbbf2b1aef2ef739259ff0525b49a5beff762f212bcb9f0b8c4`.
The cross-block seam test and transfer, contraction, clearing and
retained-view tests passed with 151 focused tests and type check
(load 2.04 → 2.13, swap 889 MiB).

| Worker core, excluding initial build | Load / swap MiB | p50 / p95 ms | Rim vertex writes / changed | Ordered triangle writes / changed | Bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| Before | 2.72 → 2.66 / 937 | 8.35 / 18.90 | 93673 / 26285 (3.56×) | 101177 / 34505 (2.93×) | 11868040 |
| Slots | 2.13 → 2.04 / 889 | 8.41 / 19.19 | 26285 / 26285 (1.00×) | 34505 / 34505 (1.00×) | 5647680 |

As in A9, changed means absent from the previous set of
position-and-normal tuples, or ordered triples of those tuples.
Bytes cover the vertex, node and triangle columns and both order
vectors, excluding unchanged protocol overhead, hidden and patch
columns. The slots run reused 15,687 steps in partial strips and
expanded the result on the reader in 0.61 ms p95 at the same load.
This is an output and transfer saving. The worker still visits the
candidate region to pair loops and compare rows. The reader still
materializes all 93,673 vertices to keep held results immutable. The
offline worker stayed just under 20 ms p95 without getting faster.
The earlier 7× figure was from particular live windows.

**Live cost of rim slots.** Two recording-off 120 s diagnostics used
a,b,e,f,g with CDP sampling and an extra worker-side reader for the
A9 change counter. Timing of the worker core excludes that counter,
delivery includes it. The ratio compares actual payload writes against
new tuples. Candidate tuples are listed separately. The two extra
writes at 1050 reflect the stricter word comparison. Times are
indicative. The ordinary uninstrumented runs are the gate.

| Run | Load / swap MiB | Candidate rim vertices | Vertex writes / changed | Triangle writes / changed | Core p95 ms | Worst fenced 10 s / start | Script ms/frame there |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| 1440 | 2.52 → 2.50 / 889 | 555020 | 81783 / 81783 | 105255 / 105255 | 36.1 | 28.9 fps / 110 s | 30.05 |
| 1050 | 2.57 → 2.99 / 889 | 597467 | 83858 / 83856 | 109626 / 109626 | 35.3 | 34.0 fps / 100 s | 25.67 |

In those two windows the largest exclusive costs were Three's VAO
attribute checks (2.82 / 2.77 ms per frame), accepted rest sampling
(1.77 / 1.04), cortical motion sampling (1.37 / 1.16) and wet-floor
cell queries (1.28 / 1.38). Native ray p95 was 11.1 / 11.2 ms per
query, install p95 36.5 / 30.0 ms. Live worker p95 **FAIL**.
An option is to keep even the candidate rows in independent tile
storage, so a change to the vote pairing loops need only revisit
changed positions and frontier edges. The ordered digest would still
have to match after re-indexing.

**Install credit.** Repeated the A6 comparison at 1440 × 900,
steps a–e, 76 s requested, recording off. Values are p50/p95 ms.
Both tables share the indicated loads and swap. The first groups
publication to credit arrival by the sent unit's payload. Band
includes a wall change or applied band build. Pose includes empty
fields and units with only deformation, sheet or rigid-body fields.
Worker is build time for applied bands. The last column times receipt
to the publisher's next mailbox drain. The second table uses A4's
winning command for each applied input. For a window of width w,
blocked time ends at credit for send i−w, clamped to zero if that
credit arrived before the effect tick ended. The normal summarizer's
immediately preceding send measures this only at width one.

| Run | Load / swap MiB | Sends/s | All | Band | Pose or deformation | Other | Worker | Ack to retirement |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| credit1 | 2.9 → 3.69 / 889 → 889 | 37.0 | 11.7/35.7 | 28.1/88.2 | 6.6/15.7 | 13.9/20.2 | 6.3/27.6 | 11.3/24.5 |
| credit2 | 3.34 → 3.89 / 889 → 889 | 37.6 | 12.5/70.3 | 47.7/127.2 | 8.0/25.4 | 14.8/28.0 | 6.6/27 | 11.5/24.0 |
| credit3 | 3.78 → 3.42 / 889 → 889 | 37.9 | 12.1/102.6 | 71.2/164.3 | 7.7/38.3 | 13.8/36.5 | 7/26.4 | 12.0/23.8 |

| Run | Prior band / pose / other | Publication | Blocked | Later field | First visible cut | Move | A8 p95 | Stale | Older wall |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| credit1 | 9 / 6 / 4 | 7.8/55.4 | 4.9/53.1 | 0.0/56.3 | 175.2/974.7 | 54.5/101.4 | 217.8 | 288 of 3784 | 0 of 3773 |
| credit2 | 10 / 5 / 3 | 1.9/88.3 | 0/86.1 | 250.2/2231.5 | 476.1/2473 | 60.2/88.1 | 222.5 | 591 of 3716 | 0 of 3710 |
| credit3 | 9 / 7 / 2 | 2.1/78.1 | 0/74.2 | 268.0/3007.4 | 513.8/3130.9 | 58.5/87.8 | 311 | 690 of 3739 | 0 of 3729 |

**Keep one credit at install.** At width one the nine cuts following
a band spent 33.5/53.1 ms blocked. All six cuts following a pose or
deformation unit spent zero. At widths two and three the corresponding
pose p95s were 0.3 and 0 ms. Early acknowledgement of deformation
cannot remove the observed tail. Greater concurrency increased the
wait for a settled field and the original stale count. Every wall
comparison still passes. The base remains the previous ordered send,
and the viewer still acknowledges only after installing that revision.
These runs include a loaded hold, with different strokes and different
delays to the first removal. They do not establish a causal difference
between individual input latencies.

**Memory by component.** Refit A9's ordinary programme samples with
the same first 30 s excluded. At load 2.81 → 2.94 / swap 969 → 961
and 3.35 → 2.71 / 961, respectively, main grew +26.46 / +16.23
MiB/min. Main JS used slopes rounded to 0.00 / 0.00 and external
−0.46 / +0.23. Renderer grew +127.67 / +88.25, JS used +13.44 /
+7.33, backing +18.33 / +17.52, known draw storage −3.54 / −3.40
and retained field buffers −0.01 / −0.21. Neither the retained
worker rows nor a growing main JS heap accounts for this difference.

Bounded native worker depth and exterior query caches by current
tile count plus halo. Empty tiles already dropped crossing, stencil,
tissue and draw storage. The last freed wall and patch now also
return any grown displacement texture to its sheet allocation.
Live slots stay put. Large contractions trim spare wet coat draw
buffers, pooled triangles, vertices and seam storage. The dry ledger
can release the resident coat. [Lifetime tests](../../desktop/src/viewer/README.md)
include an empty bound rim and a shrinking coat. 153 tests and type
check passed at 2.22 → 2.44 / 881. The same 223 digest comparison
passed, worker 19.43 ms p95 at 2.15 → 2.22 / 881.

Repeated the M1/M2 memory-infra probe before and after those bounds.
Hidden 1440 × 900, recording off, 180 s a,b,e,f,g, no forced
collection or teardown, zero captures or readbacks. Eight detailed
samples every 20 s after warm-up, seconds 40–180. Start → end MiB,
least-squares MiB/min, except the named final counts, sizes and
the independent gate fit from all 5 s samples. The private and
resident counters cover different pages. Categories overlap.
These are separate live strokes. In the repeat, the last return
step encountered an obstruction after two successful cycles.
An intervening run went from 2.41 / 881 to 8.80 / 2809, peaked
above load 25 during unrelated activity and missed its return.
Its 5 s slopes were +137.24 / +14.76 / −54.19 / +1.83 for renderer /
main / GPU / sidecar. It is kept separately as mem2.

| Component | Before | After |
| --- | ---: | ---: |
| Load / swap MiB | 1.96 → 2.53 / 881 → 881 | 3.26 → 3.2 / 1568.62 → 1528.62 |
| Renderer working set | 2238.4 → 2284.7, -3.99 | 2349.9 → 2851.9, +199.84 |
| Renderer private | 1913.6 → 1963.4, +37.20 | 1890.6 → 2027.0, +47.55 |
| Renderer traced private | 1893.6 → 1945.6, +29.81 | 1877.4 → 2025.3, +53.91 |
| Page JS committed | 298.3 → 305.1, +42.22 | 457.3 → 546.5, +68.50 |
| Page JS used | 175.4 → 200.4, +49.89 | 186.5 → 244.0, +36.76 |
| v8/main/heap/old_space | 190.0 → 194.2, +36.18 | 343.2 → 431.0, +68.20 |
| Page backing | 735.8 → 754.6, +19.96 | 734.9 → 760.3, -7.31 |
| blink_gc | 137.9 → 174.1, +14.43 | 132.5 → 170.1, +13.48 |
| blink_objects | 6.5 → 13.8, +16.70 | 31.7 → 57.3, +23.05 |
| v8/workers/heap | 63.6 → 24.7, -38.54 | 65.7 → 38.7, -25.33 |
| Band worker JS used | 18.8 → 20.7, +1.50 | 18.8 → 24.4, -4.74 |
| Band worker backing | 309.4 → 319.9, -3.96 | 308.7 → 325.1, +1.50 |
| partition_alloc/partitions/array_buffer | 1137.1 → 1177.8, +15.27 | 1134.4 → 1203.7, +3.13 |
| malloc | 138.0 → 121.2, +2.08 | 140.2 → 139.8, +5.03 |
| webgl | 263.8 → 268.1, +1.74 | 263.8 → 268.1, +1.80 |
| Compositor | 32.3 → 29.0, -0.26 | 32.0 → 30.6, -0.70 |
| Renderer GPU allocator | 38.2 → 38.2, -0.00 | 38.2 → 38.2, +0.86 |
| Main working set | 362.3 → 472.7, +40.96 | 361.3 → 482.2, +41.81 |
| Main traced private | 88.0 → 64.5, -11.05 | 82.4 → 63.9, -13.24 |
| Main JS used | 9.7 → 8.6, -0.54 | 9.0 → 9.1, -1.42 |
| Main external | 14.0 → 2.7, -5.80 | 12.9 → 9.0, -7.60 |
| Tiles / vertices / rim vertices | 140 / 36530 / 4220 | 141 / 37073 / 3625 |
| Atlas bindings / MiB | 141 / 18.53 | 142 / 18.53 |
| Tissue tiles / MiB | 141 / 1.81 | 142 / 1.86 |
| GL buffers in use, MiB | 15.91 | 15.87 |
| Removed samples / ticks | 14543 / 7287 | 14430 / 7335 |
| 5 s fit, renderer / main / GPU / sidecar | 24.08 / 44.15 / -32.68 / -48.22 | 221.68 / 46.17 / 7.72 / 22.62 |

The repeat ended with 141 live interior tiles and 141 crossing
tables, 1166 depth nodes and 1119 exterior samples. The atlas grew
once to 18.53 MiB in both runs. Active tissue columns took under
2 MiB. The renderer's page old space and Blink grew while the workers'
combined heap fell. Main working set rose in both runs even though
its private footprint fell. In vmmap from 60 to 180 s, main tag
253 resident pages increased 237.1 → 295.1 and 152.3 → 192.3 MiB,
while dirty pages decreased 63.6 → 35.1 and 44.9 → 37.8 MiB. Tag
255 residency rose 37.2 → 43.2 and 121.6 → 157.7 MiB. These broad
allocator tags do not identify a single owning object. The bounds
address retention on contraction. They did not cure the working-set
gate. A next comparison could measure the renderer's live allocations
by call site and age between identical warmed resets, isolating the
IPC and harness allocations from the geometry.

**Recording-off confirmation.** The first three runs are 120 s
subsets a,b,e,f,g. The last two are 480 s programmes. Width 1440
means 1440 × 900 and 1050 means 1050 × 720. Native, hidden, seed
20261203, same pinned build as the profiles. All five met the
harness's quiet-machine check. These are single live runs on a
shared machine. Timings are indicative. NM means NOT MEASURED.
The frame meter requires a complete programme. Accounting is total /
applied / cancelled / refused / no effect by law / outside view /
unexplained / lost, with zero superseded. Long tasks are count /
maximum ms, active and by phase, and over the whole elapsed session
including excluded time. Short memory spans cannot qualify.

| Gate | cut1440 | cut1050 | repeatcut1050 | full1440 | full1050 |
| --- | --- | --- | --- | --- | --- |
| Load / swap | 3.39 → 4.42 / 1432.62 → 1424.62 | 3.97 → 2.98 / 1424.62 → 1392.62 | 2.91 → 3.17 / 1336.62 → 1289.12 | 2.96 → 3.34 / 1392.62 → 1344.62 | 3.28 → 3.09 / 1336.62 → 1336.62 |
| Programme, seconds | NM 120.0 | FAIL 125.2 | NM 120.8 | PASS 484.2 | PASS 480.1 |
| Simulation ticks/s, all / worst | FAIL 39.99 / 39.4 | FAIL 40 / 38.84 | FAIL 40 / 39.44 | FAIL 39.52 / 21.26 | FAIL 40 / 39.45 |
| Owed p95 / max / slope per min | NM 6 / 94 / -1.07 | NM 2 / 33 / -0.44 | FAIL 23 / 83 / 2.47 | PASS 1 / 274 / 0.71 | PASS 0 / 32 / -0.07 |
| Fenced fps, all / worst | NM 45.07 / 33.8 | NM 43.48 / 33.5 | FAIL 45.53 / 29.3 | FAIL 42.41 / 17.6 | FAIL 44.61 / 29.6 |
| Worst start s, phase, long tasks | 100, cut, 2 | 90, cut, 1 | 110, cut, 2 | 280, cut, 23 | 190, cut, 7 |
| A3 tip, p50 / p95 / max ms | FAIL 81.2 / 706.3 / 2302.8 | FAIL 88.7 / 832.5 / 1162 | FAIL 78.4 / 530.9 / 1224.7 | FAIL 90.9 / 907.7 / 2314.5 | FAIL 83.1 / 1048.2 / 4179.6 |
| A4 field, p50 / p95 / max ms | FAIL 81.2 / 706.3 / 2302.8 | FAIL 86.5 / 633.3 / 1162 | FAIL 78.4 / 530.9 / 1224.7 | FAIL 90.4 / 907.7 / 1806.7 | FAIL 83.6 / 1359.7 / 2217.1 |
| A7 field or card, p50 / p95 / max ms | FAIL 78.7 / 706.3 / 2302.8 | FAIL 73.5 / 513.9 / 1162 | FAIL 76.2 / 530.9 / 1224.7 | FAIL 78.9 / 524.7 / 1223.8 | FAIL 75.9 / 667.8 / 1483.5 |
| A8 engine response, p50 / p95 / max ms | FAIL 64.2 / 217.6 / 325.2 | FAIL 68.4 / 209.2 / 320.6 | FAIL 62.3 / 240.8 / 330.2 | FAIL 72.8 / 215.9 / 872.7 | FAIL 68.7 / 240.6 / 1483.5 |
| A8 accounting | FAIL 107 / 86 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 125 / 101 / 23 / 0 / 0 / 0 / 1 / 0 | FAIL 107 / 86 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 394 / 309 / 70 / 3 / 2 / 0 / 10 / 0 | FAIL 386 / 305 / 68 / 1 / 1 / 0 / 11 / 0 |
| A4 accounting | NM 107 / 87 / 20 / 0 / 0 / 0 / 0 / 0 | NM 125 / 102 / 23 / 0 / 0 / 0 / 0 / 0 | FAIL 107 / 86 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 394 / 315 / 70 / 3 / 2 / 0 / 4 / 0 | FAIL 386 / 308 / 68 / 1 / 1 / 0 / 8 / 0 |
| A7 accounting | NM 107 / 87 / 20 / 0 / 0 / 0 / 0 / 0 | NM 125 / 102 / 23 / 0 / 0 / 0 / 0 / 0 | FAIL 107 / 86 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 394 / 315 / 70 / 3 / 2 / 0 / 4 / 0 | FAIL 386 / 308 / 68 / 1 / 1 / 0 / 8 / 0 |
| A3 accounting | NM 107 / 87 / 20 / 0 / 0 / 0 / 0 / 0 | NM 125 / 99 / 23 / 0 / 0 / 3 / 0 / 0 | FAIL 107 / 86 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 394 / 305 / 70 / 3 / 2 / 9 / 5 / 0 | FAIL 386 / 291 / 68 / 1 / 1 / 11 / 14 / 0 |
| Original stale | FAIL 432 / 5530 | FAIL 319 / 5569 | FAIL 460 / 5617 | FAIL 1812 / 20323 | FAIL 1487 / 21226 |
| Wall older / compared | 0 / 5506 | 0 / 5530 | 0 / 5588 | 0 / 20156 | 0 / 21046 |
| Memory span s | 90.02 | 95.19 | 90.73 | 454.21 | 450.09 |
| Renderer / GPU / main / sidecar MiB/min | FAIL 252.54 / 4.47 / 64.71 / -48.13 | FAIL 177.65 / 4.18 / 69.26 / 34.22 | FAIL 229.97 / 5.15 / 70.95 / -56.34 | FAIL 116.38 / 0.13 / 29.97 / 1.99 | FAIL 82.53 / 0.37 / 33.54 / 4.87 |
| Removal / hold / liquid / further cut | PASS / NM / PASS / PASS | PASS / NM / PASS / NM | PASS / NM / PASS / PASS | PASS / PASS / PASS / PASS | PASS / PASS / PASS / PASS |
| Reset | NM | NM | NM | PASS | PASS |
| Long tasks, active | 3/58 | 1/50 | 2/53 | 67/145 | 32/76 |
| Long tasks, idle | 0 | 0 | 0 | 0 | 0 |
| Long tasks, cut | 3/58 | 1/50 | 2/53 | 65/145 | 30/62 |
| Long tasks, exchange | 0 | 0 | 0 | 0 | 0 |
| Long tasks, fluid | 0 | 0 | 0 | 0 | 0 |
| Long tasks, probe | 0 | 0 | 0 | 0 | 0 |
| Long tasks, wall | 3/58 | 1/50 | 2/53 | 71/145 | 37/95 |
| Long tasks, hold | — | — | — | 0 | 0 |
| Long tasks, hold-cut | — | — | — | 1/52 | 1/52 |
| Long tasks, bipolar | — | — | — | 1/79 | 1/76 |
| Long tasks, pause | — | — | — | 0 | 0 |
| Long tasks, reset | — | — | — | 0 | 0 |

The first two short runs stayed above 30 fps. Both minima included
a view probe. Neither programme minimum included one. In the first
small run a vessel blocked the cutter at step g in both cycles.
I repeated the same small run without changing code or controls.
Both returns then worked. That run missed the frame target at
29.3 fps in the last full window. Both small runs are retained.

Both complete programmes passed all steps and three resets in
aggregate. At 1440 a later stroke f timed out beside a hold, g
missed A by 3.3 mm, and on a later cycle the left retractor blocked
d. Removal grew from 20,321 to 49,616 sub-samples during the
stroke that timed out. No step failed at 1050. Neither programme trace contained
`NOT_HOLDING`. The refusals were two empty grips and one extraction
of attached tissue at 1440 and one such extraction at 1050. The
second hold command at 1050 (920) had no effect by law. Some
releases still lacked visible evidence. No control changes. Both
programmes, cut1440 and the short repeat logged a late `research:ping` after the
session report was written. Neither 480 s run qualifies ten minutes.

**Slowest windows.** Each row uses the corresponding load and swap
above. Times are ms. Bands are applied wall builds. Apply is just
the main-thread band work. Install is the whole viewer update,
including pose-only updates. Count starts in the 10 s wall interval
and include their entire duration. Count band completions in the
same interval. The last column counts all wall-time long tasks
starting there and how many overlapped an install. This includes
one excluded task at 290 s. Overlap does not assign all the task
time to the install.

| Run | s / step | fps | Ticks/s | Tick p95 | Bands | Worker p95 | Apply p95 | Installs | Install p95 | Total install ms | Long / overlapping install |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cut1440 | 100 f/g | 33.8 | 39.94 | 38.85 | 80 | 40.7 | 16.5 | 275 | 28.9 | 5691 | 2 / 2 |
| cut1050 | 90 f/g | 33.5 | 39.98 | 42.68 | 69 | 53.1 | 15.4 | 275 | 29.9 | 5317 | 1 / 1 |
| repeatcut1050 | 110 g | 29.3 | 40.01 | 72.9 | 151 | 26.7 | 14.4 | 244 | 37 | 5314 | 2 / 2 |
| full1440 | 280 f/g | 17.6 | 35.52 | 55.81 | 140 | 9.5 | 17.1 | 178 | 49 | 5677 | 23 / 23 |
| full1440 | 290 g/j | 19.87 | 21.26 | 154.33 | 40 | 152.5 | 119.6 | 57 | 129.4 | 4104 | 36 / 35 |
| full1440 | 240 c/d/e | 28.2 | 39.89 | 35.13 | 90 | 25.5 | 12.9 | 266 | 27.1 | 5650 | 0 / 0 |
| full1050 | 190 g/x | 29.6 | 40.05 | 67.92 | 95 | 28.5 | 24 | 240 | 37 | 6054 | 7 / 7 |
| full1050 | 140 b/d | 30.2 | 40.59 | 42.62 | 97 | 37.9 | 23.1 | 256 | 41.1 | 5727 | 5 / 5 |
| full1050 | 180 f/g | 31.9 | 39.95 | 53.07 | 66 | 38.8 | 26.3 | 260 | 39.8 | 5984 | 9 / 9 |

In the two slowest programme windows at each size, viewer installs
occupied more than half the window except at 290 s. At 280 s all
23 long tasks overlapped an install. The worker was relatively fast
in that window. The next window also had slow builds and physics
ticks, and owed ticks reached 274. At 1050 the slowest window
maintained the motion rate with seven long tasks, all overlapping
installs. Standalone pose costs do not explain these tails. The
install is the place to separate the accepted sheet, rays, film
and wall work on a replay of the large held stroke.

**Cut delivery.** A4 applied removals, p95 ms. The command path
intervals overlap. Their percentiles cannot be added. As in A9, separate
process clocks can shift apparent transit times. The smaller short
run had a median pipe interval of −25.9 ms. Publication through
credit uses the publisher clock and the decoder to frame interval
uses the renderer clock.

| Cuts, p95 ms | n | Load / swap | Publication | Prior credit | After credit | Encode | Decode | Worker | Install | Decoder to frame | Install to frame | Submit | Fence |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cut1440 | 30 | 3.39 → 4.42 / 1432.62 → 1424.62 | 37.7 | 33.6 | 4.2 | 2 | 2.4 | 41.7 | 38.5 | 66.5 | 1 | 42.4 | 59.9 |
| cut1050 | 25 | 3.97 → 2.98 / 1424.62 → 1392.62 | 89.7 | 85.9 | 22 | 2 | 2.1 | 55.1 | 33.7 | 84.3 | 1.7 | 3.9 | 39 |
| repeatcut1050 | 29 | 2.91 → 3.17 / 1336.62 → 1289.12 | 82.6 | 81.6 | 3.3 | 2.1 | 2.3 | 52.5 | 31.5 | 84.9 | 2.2 | 34.5 | 34.9 |
| full1440 | 71 | 2.96 → 3.34 / 1392.62 → 1344.62 | 82 | 78.3 | 4.3 | 2.2 | 3.5 | 56.6 | 41.2 | 83.3 | 1.5 | 46.7 | 44.7 |
| full1050 | 83 | 3.28 → 3.09 / 1336.62 → 1336.62 | 63.7 | 59 | 4.7 | 1.9 | 2.3 | 45.7 | 39.8 | 79.7 | 1.5 | 42.1 | 41.9 |

Across **all** applied bands the worker took 42.8 / 35.3 ms p95
in the programmes. Publication to acknowledgement p95 for all units
was 46.4 / 41.4 ms, for bands 105.6 / 97.9 and for pose or deformation
28.4 / 18.3. The 33 / 43 cuts following a band waited 93.7 / 75 ms
p95 for its credit. The 15 / 13 following pose or deformation
waited 4.4 / 0 ms p95. These use the full1440 / full1050 environments
in the delivery table. Keep ordered install credit. Both worker
and decoder to frame remain **FAIL**.

**Ordinary memory samples.** Same 30 s exclusion as the gate,
start → end in MiB and fitted slope in MiB/min. Geometry and
texture counts use objects. Components can overlap.

| MiB, slope/min | A9full1440 | A9full1050 | full1440 | full1050 |
| --- | ---: | ---: | ---: | ---: |
| Load / swap MiB | 2.81 → 2.94 / 969 → 961 | 3.35 → 2.71 / 961 → 961 | 2.96 → 3.34 / 1392.62 → 1344.62 | 3.28 → 3.09 / 1336.62 → 1336.62 |
| renderer | 2413.8 → 3152.2, +127.67 | 2426.3 → 3160.8, +88.25 | 2464.5 → 3406.9, +116.38 | 2475.1 → 3065.7, +82.53 |
| main | 293.6 → 529.2, +26.46 | 276.8 → 450.9, +16.23 | 276.2 → 579.7, +29.97 | 313.5 → 563.7, +33.54 |
| gpu | 424.2 → 420.7, +0.07 | 423.9 → 427.7, +0.82 | 424.8 → 428.3, +0.13 | 426.0 → 416.5, +0.37 |
| sidecar | 991.5 → 855.6, -18.77 | 805.9 → 829.8, +2.04 | 967.8 → 864.0, +1.99 | 804.9 → 843.7, +4.87 |
| Renderer totalSize | 492.7 → 559.6, +18.05 | 505.2 → 573.8, +4.78 | 520.4 → 726.0, +23.66 | 472.8 → 538.1, -0.73 |
| Renderer usedSize | 210.0 → 438.3, +13.44 | 263.7 → 494.3, +7.33 | 297.9 → 648.4, +20.85 | 330.0 → 330.3, +1.22 |
| Renderer backingStorageSize | 756.2 → 859.1, +18.33 | 786.0 → 1069.2, +17.52 | 813.6 → 1074.6, +20.69 | 800.7 → 817.6, +11.85 |
| Renderer embedderHeapUsedSize | 7.5 → 66.3, -0.49 | 13.7 → 44.8, +1.08 | 20.7 → 88.3, +1.13 | 29.5 → 49.9, +1.33 |
| Main heapTotal | 15.9 → 17.6, -0.13 | 17.6 → 13.2, +0.28 | 15.6 → 46.4, +2.01 | 12.4 → 19.6, -0.04 |
| Main heapUsed | 8.2 → 7.8, +0.00 | 9.3 → 8.1, +0.00 | 8.3 → 12.9, -0.06 | 8.4 → 9.5, -0.34 |
| Main external | 14.8 → 7.0, -0.46 | 25.7 → 14.5, +0.23 | 16.9 → 36.7, +1.66 | 22.0 → 26.1, -1.32 |
| geometryBytes | 285.7 → 253.6, -3.66 | 285.7 → 253.6, -3.49 | 285.9 → 255.0, -3.81 | 286.4 → 253.6, -4.29 |
| textureBytes | 35.5 → 35.5, -0.00 | 35.5 → 35.5, +0.00 | 35.5 → 35.5, -0.00 | 35.5 → 35.5, -0.00 |
| totalKnownBytes | 405.1 → 374.3, -3.54 | 378.1 → 347.1, -3.40 | 405.3 → 375.7, -3.55 | 379.3 → 346.5, -4.29 |
| geometries | 864.0 → 862.0, +1.73 | 857.0 → 864.0, -3.81 | 868.0 → 887.0, -4.29 | 880.0 → 856.0, -7.04 |
| textures | 41.0 → 44.0, +0.19 | 41.0 → 44.0, +0.27 | 41.0 → 45.0, +0.48 | 42.0 → 44.0, +0.18 |
| Field buffers | 3.7 → 4.3, -0.01 | 4.8 → 3.3, -0.21 | 4.8 → 4.5, -0.03 | 2.8 → 4.3, -0.11 |

Both renderer slopes were somewhat lower than A9 and both main
slopes higher. Draw storage fell in all four programmes. The
main process's JS and external allocations do not track its
resident increase. Neither comparison establishes a causal
working-set improvement. **FAIL** on both processes.

**Same-revision images.** The image-only fixture replays the actual
ordered unit bytes, rewriting just the episode id. It waits for each
install credit, then pauses at the requested revision. I checked
both the installed and drawn revisions and opened the pairs at
both sizes. No change was apparent in the shaft over the cavities,
the two overlapping cavities and the third separate cavity, their
side walls, the round burr opening, the narrow kerf or the faint
pooled liquid. The image check uses the A9 and final viewer bundles
`index-Cdm7emuX` and `index-BycRCY_C`. The latter includes the
storage changes in both comparisons. This fixture supplies no
performance measurements.

| Size and view group | Before, load / swap MiB | After | Before repeat | After repeat |
| --- | --- | --- | --- | --- |
| 1440 c | 2.32 → 1.96 / 945 | 3.93 → 2.59 / 1624 → 1608 | 2.43 → 2.63 / 1472 | 2.88 → 3.56 / 1464 |
| 1440 h | 1.96 → 2.12 / 945 | 2.59 → 2.55 / 1608 → 1592 | 2.63 → 2.40 / 1472 → 1464 | 3.56 → 3.18 / 1464 |
| 1050 c | 2.12 → 2.33 / 945 | 2.55 → 2.16 / 1592 → 1584 | 2.40 → 2.86 / 1464 | 3.18 → 2.86 / 1464 → 1456 |
| 1050 h | 2.33 → 2.02 / 945 | 2.16 → 2.00 / 1584 → 1576 | 2.86 → 2.87 / 1464 | 2.86 → 2.18 / 1456 |
| 1440 Python | 2.02 → 2.88 / 945 | 2.00 → 2.70 / 1576 | — | — |

Each entry below counts different pixels in the field crop, its
repeat, then the repeat's full WebGL canvas on a new draw before
compositing. Field crops are 712 × 778 and 479 × 598, canvases
1072 × 818 and 724 × 638. Within each pair the draw counts match.
The environment rows above apply by group and size.

| Group and still | Revision | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: | ---: |
| c deep | 655 | 1 / 0 / 0 | 0 / 1 / 0 |
| c inspect | 979 | 0 / 0 / 0 | 0 / 0 / 3 |
| c profile | 979 | 0 / 0 / 0 | 0 / 0 / 0 |
| h burr | 105 | 1 / 1 / 0 | 1 / 0 / 0 |
| h kerf | 105 | 1 / 1 / 0 | 1 / 1 / 0 |
| h pool | 105 | 2 / 1 / 0 | 0 / 0 / 0 |

The first field differences are all outside the central 80%,
at most four channel levels. Repeating **the same build** also
changed up to two field pixels by up to four levels. In the raw
canvas comparison, three pixels at (169,370), (171,372) and
(172,372) in the smaller inspect image changed by up to two levels.

To check those three pixels, I opened five additional redraws per
build at the same paused revision 979. A9 itself produced both
variants. Its first four redraws match all five A10 redraws exactly.
Its fifth matches the earlier A9 image exactly. Load / swap MiB
2.57 → 2.52 / 1337 before, 2.52 → 2.82 / 1337 after. No systematic
difference was visible. Strict bit identity across arbitrary draws
is unproven.

The files are under `a10/runs/{pre,post,dupold,dupnew}{c,h}{1440,1050}/stills/`,
named `{deep,inspect,profile,burr,kerf,pool}-field-{1440x900,1050x720}.png`.
Replace `field` with `canvas` for the raw repeat. The five additional
redraws are `cycle{old,new}c1050/stills/inspect-canvas-{0..4}-1050x720.png`.
I also opened the Python pairs. At revision 641
`{pre,post}py/stills/python640-field-1440x900.png` had zero changed
pixels. The other two Python crops matched but stopped at different
revisions and are excluded from this comparison.

**Replay and checks.** Separate 1440 × 900 recording, a,b,e,
60 s requested, one native episode, 3,125 ticks (load 2.86 → 2.51,
swap 1337 MiB). The unpaced four-worker replay on the same build
(2.51 → 2.85 / 1337) matched all sections and the recorded digest
`sha256:a42207db78d446a12d1fb2b9575d8b418e92e68c64cb6ce6ece07ce01d813bcf`.
No rebaseline. This checks the recorded short session only.

Desktop suites passed 459 Electron, 1,094 client and 838 viewer tests
(load 2.18 → 8.92 / swap 1457 → 1433 MiB). Type check and production
build passed (8.92 / 1433, chunk size warning). On the checkout's
native build, the episode, world, grid and state-stream Python tests
initially passed 100 of 101. The paced idle test read frame 120 then
stats 121 from the running thread. Load 8.92 → 3.22 / swap 1433 MiB,
using the next job's start sample for the end.
The unchanged suite passed all 101 on repeat (2.82 → 2.25 / 1337).

Evidence under `testcases/outputs/sandbox-20261214/a10/` includes
the summaries, stills, replay summary and restore instructions.
The larger inputs, traces, native build, recording and replay are
on the marked drive under `qc/sandbox-20261214/a10/evidence.tar`.
The original frozen band input remains in the A9 archive.
Verified the archive SHA-256 and restored all 810 payload files
against their original hashes. The archive excludes one macOS
AppleDouble metadata file. Net evidence growth on disk was
119.15 MiB locally and 1,656.25 MiB on the drive after removing
verified duplicates (archive and restore load 2.04 → 3.61, swap
1265 MiB).
