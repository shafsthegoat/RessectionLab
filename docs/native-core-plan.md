# Resident native core for the 40 Hz rehearsal

## The resident world of December 14 (`_physics_cpp`)

The Sandbox goal of December 14, 2026 requires zero Python inside the complete physics tick. The Python tick enters
4,671 functions per idle tick and 16,460 per cutting tick on the prepared PTNT_9458 start
(`scripts/native_tick_trace.py`), and across the real tool matrix it executes 1,115 functions of 64 modules, about
18,500 source lines. Moving stages one at a time inside that tick (the December 12 design below) reached 4 to 14 %
native share and cannot reach zero. About half of that code is also what the goal replaces: the voxel refusal contact,
authored incision seams and hinge flaps, the current drill and kerf law, hydrostatic fluid and diameter-cubed
bleeding. The owner's decision of December 14: do not port what will be replaced; keep what is worth retaining and
build the replacements directly in C++, in the goal's order.

**One owner.** `resectionlab._physics_cpp` (`src/resectionlab/physics/`, built by
`python -m resectionlab.build_physics_native`) owns every mutable physical quantity and its own tick thread. Its
physics translation units include no Python header and reference no Python symbol (checked at build); only the
binding does. Python posts commands to a mailbox and reads published frames: I/O and thin bindings only. The Python
engine is unchanged, replays every old recording and stays the Sandbox's engine until the native world covers its
tools; a Sandbox session runs on one or the other, never both, and no state is mirrored between them.

**One tick.** Commands drained at the tick boundary, hands left then right, then the families in a fixed order, then
the clock: exactly one period of 1/40 s, never shortened, skipped or rescaled. Pause freezes simulated time, Resume
re-anchors pacing, Reset restores the retained baseline snapshot. A native recording is the baseline snapshot plus
the command log with the tick at which each command was applied; replay must give the same digest.

**One model.** Everything physical lives in one set of families that later phases extend rather than replace:

| Family | Holds | Retained from the Python engine | Built new |
| --- | --- | --- | --- |
| Scene (immutable) | label grid in RAS+ millimetres, material table, registered pia, display embeddings, vessel centrelines, tool geometry, posture and the gravity vector | the prepared start as its only input | |
| Hands and tools | goals, targets, tool bodies | goal vocabulary, steering caps, operative assemblies, flat CUSA tube and Frazier mouth | T1 (`physics/tools.hpp`) poses and sweeps capsules, classifies parts and publishes distal geometry (`tests/test_physics_tools.py`). Force-limited hand coupling follows in phases 2 and 3 |
| Material grid | sub-cell occupancy of every source cell (4³ samples), ownership by body, the edit journal | the sub-cell field, the pia clip and the cavity-wall rows the renderer draws | cuts and removal by any tool's swept geometry under a material failure law (phase 2) |
| Soft tissue | hexahedral elements over the active region, pieces by sub-cell connectivity, viscoelastic history | the Hex8 element, the declared moduli and Prony terms | contact loads, grasps, mass and gravity (phases 2 and 3) |
| Rigid bodies | detached stiff components (bone flap, fragments), contact and impact | | phases 3 and 4 |
| Structures | vessels and membranes embedded in the tissue | centrelines, lumen sections, arachnoid sheet | pressure network and wounds (phase 5) |
| Fluid and heat | liquid in open space, heat in tissue and bone | the conserved integer ledger | transient transport, bleeding, calibrated bone work and heat (phases 4 and 5) |
| Injury | dose ledgers per cell and vessel | the dose semantics | |

**Order.** Real time, persistence and the architecture first; physical complexity after.

| Unit | Content | State |
| --- | --- | --- |
| U0 foundation | scene, clock, hands and goal handling, tick thread, mailbox, pause, resume, reset, snapshot, digest, binding, field publication | landed (`441d0d27`, `c980edbe`): steering and goal handling equal to the Python episode's over 400 seeded cases and a 110-tick script; snapshot, restore and command-log replay give equal digests; paced at 40 Hz (120 to 121 ticks in 3 s) with a bare tick of 0.13 µs; no Python call on any thread during the tick and no Python symbol in the physics objects (`tests/test_physics_world.py`) |
| U1 material grid | sub-cell occupancy with the pia clip, ownership, edit journal, wall and removed-cell rows equal to the Python field's for the same edits | landed (`physics/grid.hpp`): on both PTNT_9458 starts the rest material and pia bytes equal the engine's table, and 300 seeded sub-sample removals at the registered site give the Python field's masks, emptied order, label ledger and `MaterialWall` rows (published incrementally from the journal); capsule and box edits equal a brute-force evaluation; restore gives the baseline digest and wall (`tests/test_physics_grid.py`). A 2 mm capsule step clears in about 25 µs and a full wall resample takes 1.7 ms. N1 (`physics/pia_table.cpp`, 4 workers) cut uncached scene builds after engine open from 90.28 to 3.76 s on the prepared start and from 94.59 to 3.73 s intact (one-minute loads at finish 2.74 and 5.28 before, 1.31 and 1.50 after). Each start matches its Python reference (`RESECTIONLAB_REFERENCE_PATHS=pia-table`) across all 953,118 pial-region cells and in its scene digest. The table bytes agree at 1, 2 and 4 workers. |
| U2 soft tissue | the retained Hex8 law and history on an active region with pieces; element and solve checked against the Python kernel; pial and deformation rows | landed (`physics/hex8.hpp`, `physics/soft.hpp`): the element, rotation, force, tangent, Prony update and strain equal the Python Hex8 to 1e-15; uniaxial stress and simple shear exact at nu 0.45 and 0.495, no locking, Prony relaxation within 0.9 % to 20 s, refinement 1.3 and 1.5 %; pieces separate, split and bridge; snapshot, restore and digest mid-relaxation; a 2 mm Frazier hold at the PTNT_9458 site within 12 % of the Python patch (`tests/test_physics_soft.py`). U2b (`physics/soft_solver.hpp`, `physics/pool.hpp`): conjugate gradients per component, preconditioned by a piece-aware geometric multigrid (2:1 agglomeration, trilinear transfer inside each coarse piece, Chebyshev block-Jacobi smoothing, Cholesky per component at the coarsest level) on an assembled block-sparse operator rebuilt from the state every tick, warm-started by projection on the last four solutions (archived, soft version 2), on a fixed-chunk worker pool: 1, 2 and 4 workers and a reversed task order give identical bytes. Tolerance unchanged (1e-8). On the real start (4 workers, load 3.4 to 3.7): PCG median 10 to 12, max 45 (was 256 to 366, max 615); moving hold median 4.9, 12.2 and 23 to 31 ms at 1,223, 4,112 and 8,569 elements (was 62, 283 and 691 ms; 1 worker 8.7, 28 and 57 to 60 ms); rest 0.02 to 0.15 ms; tick after a cut 20, 57 and 114 to 144 ms (was 96, 432 and 959). U2c updates edited elements and neighbouring faces using stable slots, retains the hierarchy when connectivity survives and combines sparse products with row updates. Two seeded 128-step sequences match full rebuilds (`RESECTIONLAB_REFERENCE_PATHS=soft-full-rebuild`) and fresh restores byte for byte. At the same three sizes, five-run medians on PTNT_9458 with 4 workers (load 2.6–2.8 before, 1.5–1.7 after) give cut ticks of 19.3 → 10.3, 57.1 → 26.6 and 110.3 → 52.7 ms and moving holds of 4.7, 11.5 and 22.2 ms after. This capsule changes 11 pieces and leaves the node graph intact. All four warm vectors already survived the cut. PCG still takes 31, 41 and 42 iterations (8.0, 21.7 and 43.1 ms), leaving the 15 ms middle target and twice-moving-time outer targets open. A changed graph still requires a hierarchy rebuild. The moving hold targets of 10 ms at 4,000 and 20 ms at 8,000 elements and p95 within 1.5 times the median also remain open. |
| U3 the app on the native world | the bridge's episode on the runner with the existing stream contract, Pause, Resume, Reset, the tracing gate and the speed gates measured in the real app at both sizes | landed December 14: `physics_episode.py` (`NativeEpisodeRunner`, `RESECTIONLAB_SANDBOX_WORLD=native`), the runner's control frame, `native_tick_trace.py --native`; free-flight hands, the material wall and removed cells, Pause/Resume and Reset run in the hidden app; tissue contact, holds and Save are not native yet ([Sandbox](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate)) |
| Phase 2 | contact forces between tool solids and tissue, free cuts and CUSA removal by failure laws, grasps and holds anywhere, vessels and membranes, injury | D1 [static display](../desktop/src/viewer/README.md#source-resolution-surfaces) draws native FIELD 6 masks on scalp, skull and dura alongside the cortical band. The [intact fixture](../tests/fixtures/native-head-cuts.json) exercises all four before tool-driven cuts. |
| Phase 3 | mass, inertia, one gravity vector, friction, impact, rigid bodies, hanging flaps, falling fragments | not started |
| Phase 4 | kerfs, drilling, fracture, fragments, calibrated work and heat | not started |
| Phase 5 | pressure-driven bleeding, transient fluid transport, coagulation, suction, irrigation | not started |

Each unit is integrated into the app and benchmarked when it lands, and the Python code it supersedes for the Sandbox
is retired once the native world is the Sandbox's engine.

The sections below are the December 12 design for moving ownership stage by stage inside the Python tick. The
material-field ownership built from it stays in use by the Python engine; its remaining units are not pursued.

Written on December 12, 2026 as the hand-over for native ownership of state, when the real-time engine branch
was closed. The unit table records the material field work built since that closeout.
Evidence paths of the form `testcases/outputs/surgical-sandbox-20261210/...`
refer to that round's working folder, archived on the owner's drive under
`qc/surgical-sandbox-20261210/round-3-20261212/` ([storage ledger](local-storage-ledger.md)). Without the
drive, the commands under "Reproducible without earlier agents' programs" still apply.
The closeout design describes shaf/the-game-engine-branch at 4bea1532 and concurrent edits.
Use the current checkout and the unit table when applying its integration details.
Paths in the design are relative to src/resectionlab unless prefixed with scripts/, tests/ or desktop/. Evidence paths are relative to testcases/outputs/surgical-sandbox-20261210. The design and new measurement protocol below stand independently of these archived reports.

## Decision and budget

Move ownership into one `_material_cpp.WorldStore` per mutable engine state. Extend the already qualified material build in translation units.
SurgicalEngine keeps admission, recording and replay authority. The native call advances that engine's data. Reuse world_state.SceneTables for immutable inputs. Retire Resident.load/store for each migrated field and retain those converters only for legacy runs.
Do not expand v12 `_resident`. Its JSON import, candidate copies and exclusions for tissuePhysicsV2 rule it out here.
Keep the existing geometry, contact and world extensions for their existing clients. Share pure C++ implementations by source inside the owner binary as each stage joins it.
No borrowed C++ object crosses independently built pybind modules. No additional simulation process, mirror reconciliation or parallel Python state. Retain removal reconciliation required by the law.

On resumption start 1 and the isolated contract tests of 2 in separate files. The first live owner is the material field.
The measured goal is sustained 25 ms wall time per accepted world tick on a real head with continuum, both coupled structures, injury and fluid active.
Measure from input processing through synchronous publication and all commit work. Also report compute alone, latency tails, backlog, refusal hitches and save pauses.
The shared declaration file currently starts at stepping 2, 40 Hz, tube 3, pia-clipped-v1 and fluid 4. The episode explicitly records the upgrade to stepping 3.
The scenario-4 probe uses pia-clipped-v3 without label-net or fracture. The 160-quantum receipt uses v1 and tip 2. The label stream and fluid-5 chains are separate evidence.
Qualify the single integrated configuration in desktop/src/integrated-configuration.json as actually declared. Record the setup actions and the effective state declarations for every run. No implicit law upgrade.

| Evidence on CTRL_1277 | Observed wall time and interpretation |
| --- | --- |
| H, hex-native/STUDY.md §b | Carve quantum p50 31.2 ms, idle 11.4–14.2. Mean Hex8 4.8 carving, 5.7 with helper, including 3.02 gather and about 1.6 own arithmetic in the latter. All 802 solved ticks took zero PCG iterations. |
| C, coupling/u3/p5-plain.json and p5-cover.json | Plain carve p50/p95 29.65/71.25 ms, late carve 85.89/120.21. Instrumented carve 34.5 ms, native 7.6%, 136 calls/tick. Exclusive Python narrow substep 12.63 early, 50.38 late. Build across all callers 4.47 early vs 0.33 inside H's solve tick. |
| S, coupling/u4/SPEC-scene-proof.md §0 and docs-drafts/coupling-u3-tick-profile.md correction | Two metadata proofs 5.1–5.2 ms/tick. One clone about 1–1.3 ms. Six wrappers shared one code object, so the apparent 4.2–7.6 ms clone is invalid. |
| B, lead/handbacks/stream.md and live-tick/bridge/runs/stream-proof | Non-label tick p95 50.20 ms, publication p95 59.83, commit install p95 103.08 per commit. Label wall_changes 2.432 s in four calls over 1,479 ticks despite zero misses. Label sample p95 1,689 ms. |
| Desktop, 60 s hidden episode captures, lead/handbacks/desk7.md | 1440×900 and 1050×720 reached 23.77 and 23.86 ticks/s, 1,069 and 1,052 ticks behind. GPU-fenced response p95 274 and 229 ms, 37 and 42 unmatched inputs of 166. Captured runs include recording overhead. |
| U, lead/handbacks/u9.md step 1 closeout on the unsplit late carve | 79 ticks, median/p95 76.64/99.98 ms, narrow substeps 52.48 ms, measured native share 3.97%, 134.86 crossings. Only the MapContext constructor was timed for material. The reported 14 ms split fallback cannot explain this run. |
| F, coupling/u4/SPEC-native-fluid-shift.md and lead/handbacks/fluid7.md | C has under 0.2 ms of field and hydrostatic work. A different wet complication prototype measured 1.89 ms settling on a CUSA hold. Measure the recorded current wet chain before choosing kernels. |

The earlier measured native share ranged from 4 to 14% of staged wall time. These numbers bound work to investigate. They overlap and come from different states, profilers and builds. Never add them as savings.
Each unit must show its own paired complete-tick delta and unchanged evidence before enabling a speed path. Keep ownership work separate from claims about speed.

## The data contract

`PreparedScene` pins the proven scene arrays (labels u16, RAS+ affine/inverse and spacing f64, millimetres), evidence bindings, law constants and immutable geometry.
Share read-only label nets, pia, vacant g/carrier tables, rod and sheet rest geometry. Key by scene proof, declarations and numeric build. Fill lazy pages once under a lock.
`PreparedPatch` is immutable per exact domain, including box and halo, host cells, omissions, face cuts, partial words, split membership and material law.
It holds i64 element nodes [E,8], source/gid indices, CSR interpolation/scatter and sliding matrices, f64 reference operators, Gauss data, moduli and support.
New topology makes a new patch. Only immutable entries may be shared. A `WorldStore` holds a prepared handle, typed families, lineage and transaction state.
Per-writer `Scratch` owns rotations, RHS, PCG vectors, sparse factors, occupancy lookup, floods, cube and gather caches. Nothing in Scratch is serialized.
All arrays below are contiguous in logical row order. Validate rank, native dtype, strides, range, shape products and non-overlap at the binding. Keep presence flags, exact string keys and independent insertion-order indices per map. CSR offsets are i64.
S = n³ for n in {2,4,8}, W = ceil(S/32), P = declared Prony branch count. IDs and cells are i64, generations and revisions u64. Check bounds before narrowing.

| Family and state path | Native layout and authority |
| --- | --- |
| `FieldStore`, cusaV4.removalFieldV1 | Sparse cell→slot i32, cell[C], flags u8[C] for mask/empty/front, mask little-endian u32[C,W], uncut i8[C,S], sorted unique emptied ids, per-source revision. Bit `(a*n+b)*n+c`, LSB first. Missing mask reads full before clipping, absent front +127. Empty, absent and present-empty are distinct. |
| `PatchState[2]`, tissueMechanicsV3 and optional multiPatch.secondary | Each has origin/count i64[3], publishedBox, recentres, lastTick and history. Store active u f64[N,3], retained u8[E], key (gid, optional anchor), corner indices i64[E,8], z f64[P,E,8,3]. Serialize kept rows only as [corners, z0, …], each [8,3]. No duplicated JSON history. |
| History across topology changes | Bind history to the publishing topology until the next publication. On import or reassignment use an ordered keyed bank of independent [8,3] corner rows and branch rows instead of active connectivity until republished. Gather into solve scratch in element order, preserving last assignment at a shared node, positive zeros for missing nodes, piece inheritance and pieceKept. Never merge different imported corner values by node. |
| `DormantStore`, persistence.buckets | Ordered bucket→gid→piece spans, sinceSeconds f64, modes f64[P], flat entries f64[rows,(1+P)*24], cell spans and published f64[3*K]. Preserve young bucket, refresh phase, counters and original time. Transfer only on the existing law's boundaries. |
| Fracture and motion | Derived split block[E], labels[B,m,m,m], pieceRows[B,K] i64 with -1 sentinels, m = cellsPerElement*n. Live fracture.fragments keep string fid, cause, action/time, source CSR, u32[rows,W] subSamples, displacement f64[3], motion/support and all ledger/event fields. Keep legacy detachedFragments separate. Preserve any subsequently landed motion revision verbatim. |
| Shared deformation, exposure and constraints | Ordered source→f64[3] displacement, carried ids, sparse cell→f64 dose, peak f64s, ordered contused/tear records. Hold cell spans, offsets and targets, traction and contact state use existing hand keys. No deletion of dormant, carried or fragment offsets outside current ownership. |
| `FluidState`, fluid, debris, fluidLawV2 and brainShiftV1 | Ordered sparse (cell, f64 mm³) maps including per-kind inflows. Bodies in law order, cell CSR, id, seed, volumeQ/bloodQ i64, tagged optional fields, ledger counters, f64 residuals, clocks and shift level/onset. Writers may deposit nonquantized amounts. Quantize at the existing law boundaries including _load with declared 2^20 scale. Preserve arbitrary-size integers or decline before mutation. |
| `ContainerTable` and shift lookup, derived | Sorted source ids, revision, open u8[rows,S], capacityQ, cell or -1, CSR of f64 heights and i64 counts, spatial cell→row, dz and occupancy tag. Pin immutable per-level ShiftMap arrays, member CSR in stored order. Mutable cleared and moved overrides belong to this world. |
| `CoupledState`, embeddedVesselsV1.paths and membranesV1.arachnoid | Name and segment spans, including split ends, node displacement and nullable tangentAtMm f64[N,3], cut/failure records, opened triangle ids, provider lastTick. Derive alive flags, CSR blocks and tie rows (node, element/piece, eight weights, stiffness, scaling, tag) by exact inputs. |

Small unmigrated records stay once in the state graph, including declaration/provenance, exact [num,den] carry, injury events, clocks and typed reports still written by Python.
Move a record behind the same accessor when its writer moves. Never shadow a scalar in both places. Preserve UNKNOWN and all diagnostic, failure and clamp fields.
`surgical_resident_world.world(engine)` resolves the owner through registered state views. An engine attribute may cache only a validated binding to the current root and family handles.
Adopt once on configure or entry from a plain checkpoint, including test assignments. On external replacement invalidate affected ownership and cursors. Reject or keep legacy representation for unsupported graphs without coercion.
`view(family, column)` returns read-only NumPy with a read-only buffer exporter pinning the actual allocation. Test setflags, slices and base lifetime.
Growth replaces the allocation and increments generation. A shared_ptr to a reallocating vector alone would dangle. Borrow only until the next write. A pinned old view is never a publication snapshot by implication.
Only store methods mutate. Python reference kernels take the same read views and use checked row setters or non-exported scratch outputs with declared dirty ranges, committed before returning. Never export an escapable writable alias.
Hold the GIL at this boundary initially and enforce a single writer even where NumPy releases it. Readers on other threads receive immutable detached versions.
Absent or unqualified extension selects `NumpyWorld` with the identical layouts, operations and journal. Separate storage selection from kernel selection, including `material-polytope-builder` which currently disables module().
An explicit old representation is a separate reference run only. Switching an algorithm must never export and reload a live store.

## Transactions and invalidation

1. Keep clone-based public step, preview, detached bridge transactions and guarded paths. For `clone` deep-copy ancestry. For `fork` and `_transition_clone` retain only today's append-only entry sharing.
   One copy memo across all families maps each owner to one fresh uid. Copy used buffers once initially. Use immutable shared family pages with detach-before-write for measured expensive checkpoints.
   Forked pages cannot be mutated through the parent, including by Python. Drop mutable scratch, writer, transaction and cursor bindings. Transfer the verified writer only at the existing bridge handoff.
   Teach `_microstep_checkpoint`, `_shared_ledger_checkpoint`, both graph copiers, `deepcopy` and restore-by-assignment the same rule. No full JSON fork. On adoption transfer the candidate owner to the continuing lineage, invalidate the old writable binding and retain pinned allocations only until readers release them.
2. Enable in-place operation only inside an enrolled, exclusive revision-3 EpisodeLoop on stock SurgicalEngine, stock hooks, plain root, quantum or one-tick advance, no foreign check and no v12 handle.
   Preserve `uncommitted_ticks_refusal` for procedure policy and closure. Keep clone semantics for observers, subclasses, unsupported guards and externally mutable sessions.
   `TickJournal` is owned by the loop, outside the copied engine. Start with a pristine fork just before the first tick, renew after every four accepted ticks and after any commit, exchange or external intervention.
3. Use `_prepare_step(..., _uncommitted=True, _in_place=True)` with the original revisions, validation, active hand, postchecks, finalization and reconciliation.
   Invalidate `_committed_identity` before the first write, including on nested calls. Stage changes privately. On acceptance, including partial, append an immutable copy of the original input and prepared result to redo and seal one dirty batch.
   Record the revised controls in the loop. Publish only after acceptance. Keep no per-tick id or action entry. Commit at the existing kind changes, discrete boundaries, period (currently 2 s), save and close.
   `commit_ticks` combines outcomes once, attaches goal rows through the loop, installs an independent fork via `episode_commit` and resets redo. Never change action counts used by fragment or injury receipts.
4. On rejection or exception after mutation restore a fresh copy of the base and replay only accepted inputs since it, at most three before a failing tick. Suppress external callbacks, publication, capture, journal recursion and id creation.
   Restore semantic runtime attributes, including absence, from an explicit audited list and rebuild derived caches. Preserve base actions/history lengths and accepted outcome order. Do not shallow-restore stale store pointers or mutated arrays from __dict__.
   Compare prepared actions and outcomes. Divergence raises JournalDiverged and discards the episode writer. Propagate cancellation or original failure. Only genuine control refusals retry the other hand.
   The inner trajectory Journal still checkpoints every eight cost units with its existing ledger truncation and attribute semantics. Rebind owner after every state swap, including verification's keep=True round trip.
   A known inner rollback may conservatively retain attempted dirty ids and must include replayed writes. An abandoned outer candidate publishes nothing. On unprovable continuity invalidate and rebuild.
5. Before enabling in-place ticks produce a per-site audit with owner, writers, mutation mode, key, forced-miss test and fallback. Expand the initial 47-site estimate with `rg -n 'id\(|\bis( not)? (self\.|engine\.|state|words|held|old)|_memo|_cache' src/resectionlab/surgical_*.py`.
   Also search id-indexed maps, retained closures, operator.is_, aliases, length checks and module globals. Keep identity only for pinned immutable assets or proven wholesale replacements.
   Examples include scene lumen sections under binding proof and immutable patch topology. Use detached values for staticLattice.cells, mutable edges, undeclared dictionaries and unowned move inputs.
   Use (uid, family, generation, revision, dependencies) on controlled data. Cover v4 history_cached, v3 cut_transport, passive witnesses, pial _single_transport / _base_motion_result, PialBand, occupancy pins, fluid table and both gather tokens.
   Replace both word identity shortcuts in table. The proposed equality-on-identity-miss leaves same-list edits invisible. Include capacity, orientation and occupancy independently.
   Audit live_loop._key_copy, MOVED_PAIRS, MaterialWall.label_inputs/sample_mask, EpisodeViewFields and view_delta. Tuple keys retaining mutable children and shallow dict copies can equal themselves after a write.

## One change stream, two visibility boundaries

`ChangeBatch {uid, sequence, family, op, ids[], kinds[], box[6], fieldPaths[], full}`. Use i64 sorted unique ids, OR per-id flags, inclusive i32 ijk box for cells.
Keep the wall API's MASK=1, EMPTIED=2, UNCUT_ROW=4, VACANT=8, DROPPED=16. Other families use their own tags, including topology, history, motion, inventory and ledger.
Use stable source and element keys (patch, gid, anchor), provider ids and ranges, never reusable slot numbers. Record removals, ordering, optional-key presence and scalar-only changes.
A checked write advances a non-reused mutation serial immediately. Intra-tick consumers see pending writes before the next gather, build or flood. Rollback invalidates speculative scratch with a fresh serial.
At acceptance append the coalesced batch to one bounded lineage ring (start with 4,096 records and a byte cap, mark overflow full). Recording commits span one or more accepted batches.
`changes_since(cursor)` is non-destructive. Keep separate consumer cursors, never separate writer logs. Validate uid and contiguous sequence. A gap, adoption, fork, unknown replacement or expired cursor requests a counted full refresh.
Keep begin/accept_wall_transition, save/restore_wall_checkpoint and wall_cursor/wall_changes as adapters. An accepted candidate transfers its pending batch to the continuing lineage only after base validation.
Independent forks start new lineages. Pass an immutable source cursor and delta with a committed fork to the cache writer. This avoids a process-wide ancestry registry.

| Reader | Work permitted by a complete delta |
| --- | --- |
| Contact and wall | Expand old and new edit bands, displaced bodies outside the band, removed and present flips, carrier dependencies and vacant neighbours. Track coverage counts and reverse carrier membership. Recheck membership before deleting DROPPED. On unknown occupancy changes rescan affected owners or rebuild. |
| Cube and transport | Invalidate incident cubes and follow neighbours for material, owner relocation, support or corner changes, including non-majority split pieces. Retain exact sourced-subset and corner checks until proven. Keep CubeCache.sync on relocated gathers until replaced by equivalent stamp evidence. |
| Mechanics | Map source changes to blocks and the face/halo neighbours. Include rigid, carried, held, removed, cuts, fragments, host-set and box changes. Rebuild affected topology or the entire patch if connectivity can propagate. Dirty support never authorizes skipping the coupled solve. |
| Fluid | Use pia-clipped masks for changed partial sources. Invalidate old and new spatial cells and adjacent links. Relocate on owner-tag changes, rebuild heights on turn and capacities on capacityQ changes. Prove cached flood dependencies including frontier or reflood. |
| Stream | Emit immutable typed ranges with episode, accepted tick, source revision, input sequence and acknowledged base. Maintain dirty union until acknowledged, coalesce lagging displays, resync on loss, flush final fields and digest. Never hold writer views in a worker. Compare decoded fields even when ids match. |
| Cache | Use field paths and lineage proof at recording commits only. Mixed fields include every Python-owned sibling. Reuse only proven unchanged encoded parts. On uncertain keys perform full capture. |

## Exact bytes and replay

Episode ticks already defer ids (46 calls in 2,413 ticks in the bridge audit). The recurring expansion is v4 history and field materialization. Preserve the existing commit cadence.
Use registered exact-type Mapping/Sequence views with ordering, presence, write-through mutations, explicit `to_json` and memo-aware fork. No empty dict subclass or permissive default=str.
Support legacy nested writes through proxies or migrate their writers before activation. Convert outside-facing snapshots, worker pickle payloads, bridge replies and reports to detached builtins.
Keep `_copy_engine_data_split` for owner-preserving internal copies. Give export its own walker. Preserve aliases for internal copies and existing alias rejection at segmented seams.
Route `core.freeze_json`, `_thaw_owned`, `_canonical_chunk`, semantic fallback, snapshot, cache, segmented verification, view and rest readers through this contract.
Audit exact-type checks such as `type(fluid) is dict` and `_max_change`. Unknown values retain original validation, conversion or refusal. Until every fast path is view-aware, force the registered slow walker for any parent containing views.

* `state_id` hashes the existing envelope with scene identity, state and conditional protectionContract and cranialStagesContract hashes.
  Engine actions/history stay outside, tissueMechanicsV3.history and lastTick stay inside. Never infer inclusion from the word “diagnostic”. Keep replay's stored surfaceGreen and historical guard handling.
  At commit, explicit request, proof or snapshot, splice the view's canonical JSON bytes into the normal recursive writer before native dispatch. Reference bytes are UTF-8 of json.dumps with sort_keys=True, separators=(',', ':'), ensure_ascii=True and allow_nan=False after existing conversion.
  Sort string keys lexically, e.g. "10" before "9". Preserve arrays in order, little-endian words as unsigned decimal ints, exact integer/bool types, -0.0, Python float repr, escaping and nulls.
  Stream those same tokens once into SHA-256 with the existing sha256: prefix. No hashing of per-field hashes. Cache exact byte spans only for completely controlled dependencies. Keep `digest` and `state-id-memo` oracles.
* `snapshot` uses one id for record and checkpoint, current position, all existing schema/policy fields, actions and detached ordered checkpoint state.
  Preserve insertion order separately for cells, front, history, buckets and fluid, including delete/reinsert. Use existing package writer and compare uncompressed manifest payloads for identical metadata, excluding unrelated archive timestamps.
  `order_digest`, `json_exact` and segmented snapshots must see original ordered types. Keep segmented gzip level 6. Canonical equality alone cannot prove continuation.
* `_ReplayWriter.capture` still writes every position. Encode ordered compact JSON, gzip level 1 with mtime=0, SHA-256 of compressed bytes, same part names, sizes, budgets, descriptors, manifest and authentication.
  Reuse by verified predecessor plus field revision or exact ordered bytes. A sorted digest can miss order changes. Re-encode on branch mismatch, eviction or mixed ownership without exact evidence.
  Compare part and descriptor bytes at fixed fingerprint. Implementation changes legitimately change signed metadata. Keep full history alignment, provisional restrictions and before/after fingerprint checks.
* Restore authenticates existing bytes and verifies state, policy, prefix and order as today. Adopt typed leaves once, recheck id and ordered bytes, then discard import containers.
  Cold replay starts intact and applies recorded actions. Warm restore, branch, redo, continuation and snapshot load must yield the same next action. No new package schema.

## Scheduling and arithmetic

Use a prepared call plan selected by declared law, stock hooks and qualified numeric backend. `advance_tick(WorldStore&, Controls, Scratch&)` may run a whole supported tick only after every dependency is resident.
Initially fuse contiguous stages in order within each call. Leave the rest in Python on views. Preflight support, count each fallback and return typed continuation data at an explicit seam. Never repeat a partially applied action.
The runtime order is fixed independently of the implementation order.

1. `_execute_quantum` defers the shared clock. Validate and execute left then right at the same time origin. Preserve trajectory substeps, active-hand contact, effects, injury, heat accumulation, stop rollback, partial outcomes and remaining dwell. One clock boundary.
2. `world_clock.world_tick` applies stationary instruments, heat integration and brain shift. Dispatch v3→v4. Arrange, recentre, build, reconcile, detach and rebuild as necessary. Transfer persistence and anchors, gather history, rotations, equilibrium, loads and supports.
3. Gather providers by the existing sorted names, blocks and ties in provider order. Assemble constraints. Keep contact admission rounds, projected solves, Prony update, publication, provider commit, reactions, tube reports and strain injury in source order.
   Finish primary first. The secondary uses its updated trace without a second provider gather. Preserve all failure paths.
4. Run traction after_tick, pin occupancy until shaft admission, recheck shafts and reconcile late removals. Run vessel.tick then effects.tick_fields including graph interval, wall loss, bleeding, sources and hydrostatic tick. Integrated fluid 4 bypasses _world_cpp.field_laws.
5. Increment ticks, run existing checks and finalize/reconcile before acceptance. In `execute_advance` retain awake test, conditional before-snapshot, awake world tick, _finalize_tick and rest comparison. Only proven rest uses count advancement.
   Never skip injury, fluid, coupling, admission or world ticks to catch up. Coalesce display only.

Single writer, serial first. Fix library, threads, IEEE mode and reduction order to the qualifying process. No unordered iteration, atomic floating accumulation or completion-order merges.
Only partition independent rows into fixed index ranges with private outputs. Merge by original index and tie order, reduce in original order, then publish. Prove 1/2/4 workers and perturbed task order identical before parallel use.
For unchanged laws reproduce call shapes, strides, zero signs, duplicates, traversal and reduction trees. Local probes found matching dgemm/dot, dgesdd, selected einsum contractions with explicit FMA and CSR loops. Qualify each shape and platform separately.
Determinants, eigensolves, energy sums, shifted exp, fluid fsum and centres need their own proof. A batched inverse matmul changed 2,004 of 6,000 scalar outputs. Leave unproven operations on their original library path.
At relative residual >1e-8 retain the entire SciPy PCG continuation, maximum 200 iterations, quantized unrotated preconditioner, structural elimination, shift, SuperLU COLAMD/SymmetricMode and lu.solve.
No solver swap on the strength of a zero-iteration trace. Factor and iteration timings require a loaded receipt. Count this as Python even if BLAS is busy.
If a measured blocker cannot match, propose a recorded revision such as `hex8ArithmeticRevision: 1` or `cusaPlanArithmetic: "scalar-v1"`. Specify every scalar loop, factor ordering, pivot/tie, reduction, rounding and threshold in Python first, then C++ without contraction.
For a Hex8 proposal start with per-quantity max error ≤1e-8 × max(old absolute peak, predeclared unit-specific near-zero scale) on loaded, cut and near-threshold cases. Freeze and review those scales before running comparisons. Report worst errors, event/decision differences, clamp and convergence counts. Require review of every difference.
Add validation, save/replay, tests and the shared integrated declaration together. No new declaration in the migration units below. Old law remains available forever. Within each revision demand exact equality.

## Ordered units for a future resumption

Rows name exclusive files, with `surgical_X.py` abbreviated X. Each unit owns its new tests. Give one integrator exclusive turns for reference_paths.py, build, fingerprints, shared headers and documentation.
At closeout engine, tissue_mechanics_v4, suction, live_loop, episode_loop and material files were shared with active work. Re-read their landed versions before 3–10. No immediate edits are implied.
Numbers are milliseconds of exposed work unless stated. The removable fraction is unknown until measured. Each row requires the common proof matrix below plus its named cases. Switches select the prior implementation.

| Unit, tier and prerequisites | Exclusive files, deliverable and reversal | Cost basis, additional tests and proof |
| --- | --- | --- |
| 1. Freeze workloads and audit, partly built December 12 | [Recorded app workload](rehearsal-performance.md#frozen-complete-episode-ticks) in `scripts/live_tick_profile.py` and the opt-in episode receipt. Replays mailbox commands at the revision where the writer admitted them. | [Three app traces](rehearsal-performance.md#three-recorded-app-workloads-december-12) cover late CTRL_1277, CTRL_1686 and PTNT_9458 corridor 2. The profile checks their 195, 199 and 117 app commit IDs. Use separate wall, stages and native coverage passes. |
| 2. World and field contract, partly built December 12 | New resident_world.hpp, resident_world.cpp, surgical_resident_world.py. Implement PreparedScene handle, FieldStore, NumpyWorld, changes_since, fork and exported buffers in isolation. Leave production unbound. | The material field columns and NumPy fallback live in the existing material extension and adapter. [14 isolated checks](cpp-acceleration.md#owned-material-field-columns-december-12) cover n=2/4/8, ordered reconstruction, held views and aborted forks. PreparedScene and the common change stream remain planned. |
| 3. Trusted scene scope, complex, 1 | scene, live_loop.EpisodeRunner.run, episode_loop, world_clock._rest_snapshot. Switches episode-scene-proof-per-tick, rest-snapshot-deepcopy and episode-ledger-digest independently. | S 5.1–5.2. Settled awake rest snapshot 4.97→1.51 in a probe. On the CTRL_1686 app trace, the trusted writer's canonical ledger cache reduced the rest digest from 2.51 to 0.76 ms per tick. Test nested scopes, metadata edits, exception and cancellation at every boundary, detached snapshots and rest checks. |
| 4. Adopt material and codec, built for the removal field December 12 | engine, core.py, resident_world, removal_field, material_boundary, material_native, material_native.cpp, segmented_verification, verified_cache. Bind in build_material_native.py. First test NumPy adoption, then native. Switch material-field-store. | Native and NumPy ownership and ordered codecs are wired. Replay matched 85 CTRL_1277 positions, six CTRL_1686 positions and 54 archived deep-carve IDs. The real-head save matched 800,431 ordered snapshot bytes and 36 cache files, then the next action after a cold checkpoint reopen in each representation. |
| 5. Fused material and publication, partly built December 12 | resident_world.cpp, material_native.cpp, material_native, material_boundary, removal_field, cusa_flat_tip.gather/plan, state_stream, live_loop, view_delta. Switches cusa-plan-loops, material-store-kernels, material-journal, cusa-gather-weight-table, cusa-discarded-gather-table-only, cusa-sweep-endpoint-arrays and the episode publication switches. | The owned front feeds the native polytope builder. Mask and front reads share a batch, and grouped transport reuses Hex8 weights on the stock unsplit lattice. The episode warms the pial tables, overlays the exact voxel rows, reads owned mask-wall changes by cursor, and coalesces pending samples against the acknowledged base. The frozen late-carve p95 reached 42.06 ms. Recorded app workloads reuse mapped integral cube corners and accelerate cold pial closest points. [Gather and tail measurements](rehearsal-performance.md#material-gather-and-the-episode-tail-december-12), [publication stages](rehearsal-performance.md#episode-publication-preparation-and-reader-backpressure-december-12). |
| 6. Resident Hex8, critical, 5 | The v4 builder reuses its last model across identical stamped inputs (`hex-build-inputs` restores construction of the full key). [Recorded steering comparison](rehearsal-performance.md#hex8-model-keys-during-recorded-steering). Remaining: new resident_hex.cpp, tissue_mechanics_v3, tissue_mechanics_v4.build/history_cached/_tick/_publish, mechanics_coupling, suction_traction. Move history first, then qualified operator runs. Switches hex-state-dicts and hex-native. | H own 1.6, solve about 0.23, C build 4.47 inclusive of other callers. Compare every u/z bit, dropped rows, bucket age, recenter, fragment split, multipatch, force, failed solve, support and all reports. Require loaded and unloaded trials. |
| 7. Wet world and shift, critical, 6 | New resident_fluid.cpp, fluid_container.table/solve, fluid_hydrostatic._load/_store/tick, brain_shift.advance/occupancy, suction_acquisition, effects. Switches fluid-state-dicts, fluid-container-native, fluid-solve-native, brain-shift-lookup-native. | F dry <0.2. The recorded PTNT_9458 run exposed exterior pia lookup and flood cost. Scalar exterior reads reuse positive and negative results, batched face queries preserve the exterior entries, and floods warm the prior trace when its bounding box is sparse. [Stage results and reference switches](rehearsal-performance.md#material-and-fluid-geometry-on-recorded-sessions). Prove wet chain, shifted re-entry, in-place word edit, turn, split/merge, UNKNOWN, spill and overflow, dry and quantization boundaries, exact ledger and ordered reservoirs. |
| 8. Coupling, complex, 7 | New resident_coupling.cpp, embedded_vessels._contacts, membranes, mechanics_coupling.gather/_assembled/commit, tissue_mechanics_v4. Switches coupled-state-dicts, coupled-native and vessel-contacts-all-capsules. | C vessel block 2.33–2.60, about 95% contacts, membrane 0.19, commit 0.11. Test ordered ties, two rods/35 capsules, no contacts, cut ends, released anchors, tear and singular/failure rollback. Repeat helper and wet. |
| 9. Transaction and capture, critical, 3–8 and complete memo audit | engine.tick_uncommitted/commit_ticks, rollback_journal, world_clock, world_state, episode_loop, live_loop, bridge.episode_commit, verified_cache, state_stream. Gate episode-tick-clone and verified-capture-full separately. | S clone 1–1.3, B install 103.08 p95 includes much more than capture. The frozen in-memory late branch measured 1.92 ms p95 for installation, with no authenticated cache writer. Receipt attribution divides install and publication. Force rejection at 3/4/7/11 and rollback every seventh over 200 ticks. Compare state, runtime, every view, commit ids and warm/cold branch. |
| 10. One native call, critical, 9 | New resident_tick.cpp, engine._execute_quantum, world_clock.world_tick/execute_advance, effects, injury, vessels_v2, live_loop. Move remaining measured writers and scratch into WorldStore. Switch resident-tick restores staged dispatch. | C 136 crossings, U 3.97% observed native. Measure residuals anew. Compare all stages, refusals, workers and continuations, then verify the sustained session including display, save and revisit. |

### Integration details that determine correctness

* Unit 1 registers original functions before any timer wrappers. Reject duplicate code objects with a warning. Unwrap only real __wrapped__ links. Instrument bound methods and time native intervals minus Python callbacks.
  Count actual argument, return, clone, gather, encode and worker copies at allocation sites. sys.monitoring first-argument payload is only a lower bound on traffic. Record crossings, fallbacks by reason, Python stages, live bytes and process-tree RSS from warm start through teardown.
* Unit 3 uses metadata_scope only with exclusive scene access. Prove at entry, every 40 ticks at most before that interval's publication, before commit_ticks, both sides of exchange and on exit.
  Reprove and clear before suspending the scope around foreign callbacks including before_tick, until, check, save, publish and on_commit. Validate on return. Preserve binding and array checks. Unknown mutability retains per-tick proof.
  Map the exact scene-change ValueError to fatal EpisodeSceneChanged across set_goal and step. Abort without flushing pending work, invalidate tentative frames and resync from the last installed fork after revalidation.
  Keep _rest untouched. Marshal only audited exact builtins with matching semantics. Fall back to deepcopy for unknowns and pin immutable versions for typed inputs. Keep the ledger digest and every wake condition.
* Unit 4 moves the existing Lattice data and current_masks_and_radii/uncut_values access behind FieldStore. Remove _Mirror.reconcile and all identity probes from the new path upon adoption. Legacy dict runs may retain the entire old path in isolation.
  Keep cells and uncutDistance as ordered string-key views, the latter packed as S/4 little-endian u32 words. Preserve sorted emptied and exact removedSubSamples, removedByLabel, removedByTract, reconciled totals and carryExact.
* Unit 5 uses flat_tip.plan first-occurrence source order, residual membership by (source,bit) and strict minimum gap with first-index ties. Keep exact NumPy centres, winner transforms and Fraction allocation until qualified, including integers larger than i64.
  Fuse eligible gather, selection and subsequent writes in contiguous spans. Clear bits from the already clipped sweep.masks, lower front by signed minimum and book totals in the original order. Enrol carve, reconcile, remove_sub_samples, record_front and _record_vacant_front.
  Keep landed wall_cursor, wall_changes and split piece_of semantics. Schema v3 requires tube 3, pia-clipped-v3 and label-net-v1. Carry vacancy, f/g and carriers. A carrier owns material while the nearest geometric fine sample maps each clipped vertex.
  Invalidate materialBoundaryV1 on sourceVacancyV1 dependencies even for unchanged masks. Verify this pending closeout fix. Where absent, include split memberships and piece rows in transport and its decoder before claiming fracture display parity.
* Unit 7 keeps original shapes for matrix products and NumPy exp/exp2. Qualify held/solve_level against pairwise sums at 8 and 128 boundaries, rint ties, signed zero, sequential cell_fill and stable ordering by descending fraction then cell. A 5,544-case pairwise probe alone cannot prove the whole law.
* Unit 9 measures the four-tick base interval against clone cost including rejects. If a checkpoint still copies most bytes, detach only touched pages on the first write. Keep full capture selectable even when other stages are native.
* At every binding change build with `$P -m resectionlab.build_material_native`. Keep C++17, -O3 -fno-fast-math -ffp-contract=off, temporary build and atomic renames.
  Extend receipt and _load to every source/header, recipe, ABI, library and binary digest. Exercise _qualify and strict_live_identity, mutation and stale-build refusal, verified_cache._MODULES and packaged import. Restart processes after rebuild.

## Proof matrix and measurements

These are future commands. Run from the repository root on a frozen checkout. No profiles were run for this design.
Set `P=.venv/bin/python`, `D=testcases/outputs/surgical-sandbox-20261210`, `R=testcases/outputs/engine-continuation-20261203`, `L=$D/live-tick`, `B=$L/bridge`, `E=$B/runs/stream-proof`, `T=$D/tip-contact`, `F=$D/fluid/u7`.
Set `G=$R/render-loop/inputs/registered`, `A=$G/transport-cusa-standoff.ressectionlab`, `J=$R/state-stream/inputs/transport-cusa-standoff.ressectionlab`, `K=$E/ctrl1277-episode-saved.ressectionlab`. Use a fresh writable output directory `O` for each arm.
Under the supervised job rules run `$P scripts/dev_job.py lease` before each job. Stop on EXPIRED. Prefix each command with `$P scripts/dev_job.py run --name native1-TAG --kind replay --wait --` replacing TAG with a unique name. Use kind test for builds/tests, capture for authorized hidden runs. Serialize jobs.
Use fresh processes with default selection, `env RESECTIONLAB_REFERENCE_PATHS=NAME` for each replacement separately and combined, Python kernels over native views, and extension absent. Preserve the existing material-polytope-builder, material-polytope-fused, material-polytope-resident and material-transport-native choices. A legacy dict switch forces dependent readers back to compatible implementations. For absence block imports and find_spec process-locally before loading, assert NumPy owner and zero native calls. Leave the shared binary alone.
For each production change require all applicable frozen sets below, identical admission and outcomes, exact ids at every recorded position, ordered snapshots and next-action equality. Exercise digest/state-id-memo and forced full rebuilds. A missing receipt is an open gate.
Profile matched runs separately from untimed correctness. Record binary and source hashes, library settings, action list, checkpoint, effective configuration, phase counts, compute and end-to-end p50/p95/max, commits, input latency, lag and memory. Compare medians over repeated interleaved runs.

### Reproducible without earlier agents' programs

Tracked commands still need local case packages and surface assets. Run these with the job prefix. The six-action witness includes contact force but did not establish a nonzero main PCG iteration count.
* `$P -m pytest -q tests/test_surgical_material_native.py tests/test_material_split_transport.py tests/test_surgical_label_boundary.py tests/test_surgical_episode_loop.py tests/test_surgical_episode_bridge.py tests/test_surgical_state_stream.py` plus the unit tests. The final combined stream regression was still open at closeout. Split long suites into separate jobs.
* `$P scripts/engine_segment_bench.py $D/patients/u6/ctrl1686-existing-patch-witness/patch-contact.ressectionlab --from checkpoint --checkpoint $D/patients/ctrl1686-standoff/run-static/cusa-standoff.ressectionlab --profile $O/load.prof --json $O/load.json`. Require 277–282 checked.
* `$P scripts/live_tick_profile.py $J --quanta 160 --seed 1 --native-coverage --out $O/current.json` measures the package declarations only. Freeze this baseline before changes. It cannot replace the historic configured comparison.

Unit 1 must supply the following tracked CLI before production work. This is its proposed command contract. It must work without private probe scripts.
Load the embedded checkpoint via engine_segment_bench.load_package/start_from_state, preserve the prefix, withdraw inserted hands, apply integrated_rehearsal declarations and record stepping 3. Derive site A and exterior depth from the shown state as in desktop/electron/live-scenario.cjs deriveTargets with seed 1. Save targets and effective actions.
Drive EpisodeLoop unpaced. Exchange right CUSA, place exterior, approach at 10 mm/s. Activate amplitude 1, aspiration 0.5, irrigation 2, duty 1. Apply axial targets 1, 0.4, 1.6, 0.8, 2 mm at 2 mm/s. Hold apply 3 s, deactivate and back out to −3 mm.
Idle 70 s, reactivate and move to 1 mm at 5 mm/s. Apply at 2.4, 1.4 and 2.8 mm at 2 mm/s, apply 2 s, deactivate and idle 3 s. Report observed shift levels. Helper adds left retractor approach with right cut, hold, 2 s cut, release and withdrawal before stationary apply.
Use one file per run containing initial id, actual controls and durations, every commit boundary, action, outcome, stateAfter and endpoint. Replay the same inputs on a fresh fork. Fail on first mismatch. Compare identical boundaries only.
* `$P scripts/resident_tick_profile.py $A --scenario late --mode wall --out $O/late.json` supplies the actual 25 ms budget. Repeat with `--mode coverage` for 3–10, `--mode copies` for 2/4/5/9 and `--mode stages` for narrow substep, plan, cache, shift, rest and solver timing. In each case change the filename to the mode.
* `$P scripts/resident_tick_profile.py $A --scenario helper --mode stages --out $O/helper.json` separates host build, ties, provider contacts and commit. Require evidence of actual purchase for any claim about loaded holds.
* `$P scripts/resident_tick_profile.py $A --scenario loaded --mode stages --out $O/loaded.json` uses admitted passive indentation or hold at the prepared patch, logging residual, contact solves, factor time, iterations and convergence. Fail as uncovered if no nonzero iterations.
* `$P scripts/resident_tick_profile.py $A --scenario split --mode stages --out $O/split.json` requires a compatible recorded fracture declaration and exercised split blocks. Count actual fallback calls. Report unsupported if the case cannot generate these.
* `$P scripts/resident_tick_profile.py $A --scenario bridge --mode copies --out $O/bridge.json` uses EpisodeRunner, acknowledged and delayed streams, 60 Hz retargeting, refusal, exchange, mid-save, cold/warm continuation, frame oracle and capture timing. Export the prepared revision-3 package for desktop checks.
* `$P scripts/resident_tick_profile.py $A --scenario wet --mode stages --out $O/wet.json` measures table, flood, solve, booking and shift per wet tick on the integrated law. Require actual deposits, aspiration and redistribution. Report absent events explicitly.

### Historical comparisons when the original fixtures are available

Preserve the original packages, same-stem JSON receipts, scenario setup and targets, and trusted wet checkpoint with ordered actions and fingerprints on the data drive. Import these as data into unit 1 where possible. If lost, regenerate a separately named baseline on the last qualified build. Never promote it to an old receipt.
* Deep 54 ids against `$T/u7/ids-new2.json` — `env DEEPEN=24 DSTEP=0.25 $P $T/u7/d_profile.py $T/u5/b-v3-1050x720/live.json $O/54.json`. Compare ids arrays. Avoid the optional timers tied to _Mirror.
* Configured 160 ids — `$P scripts/live_tick_profile.py $J --config $L/integrated.json --quanta 160 --seed 1 --compare $L/reference-integrated.json --native-coverage --out $O/160.json`. This did zero native material work in U.
* Late, helper and idle — `$P $D/coupling/u3/probe.py $O/c.json --late-carve --idle-seconds 50 --no-diag --no-profile --coverage`. Substitute `--helper --idle-seconds 2` or `--idle-seconds 75` for the two scenario options. Remove coverage for wall and also remove --no-profile for cProfile.
  Uses A and `$D/harness/scenario-4-integrated-1440x900-180s/live.json`. Earlier late 38 and helper 41 commit sets were reversed in one spec. The old 25-commit idle replay had a failed self-check. U later matched 66 late commits. Replay original action lists separately from today's periodic grouping.
* H breakdown — `$P $D/hex-native/tools/profile_ticks.py ctrl1277 $O/hex.json --mode timers`. Substitute tube and persist for generated loaded coupons. ctrl1277-load hit TOOL_COLLISION:right. Coupon triangular solve 19–44 ms at 764 elements cannot be extrapolated.
* Wet 73 actions — in O use a private copy of `$F/fluid7-r2-targeted.json` and its `.replay.pkl` companion. Run `$P -m cProfile -o $O/wet.prof $F/ctrl1277_u7.py replay $O/fluid7-r2-targeted.json` with landed hooks.
  If reproducing the pre-integration tree only, insert `$F/fluid7_contract.py script` before the driver. Require firstDifference null, no refusals, 71 accepted, two partial, final `sha256:c21ee6dddee47aea736942705fe83ec86db770105e7760058d5ee2e0d6699f78`. Boundary 2, wall loss 2 and fluid 5 differ from integrated fluid 4.
  Original 8,162 checked ticks balanced including 1.21555 mm³ closed overflow in spill. Quarantine fluid7-chain.json separately. Its first action matched only when stale relocated cubes were reused (90108c90… vs d3daee18… from Python and fresh native gathers). Keep the regression and investigate affected archives without rewriting their ids.
* Cold 353 — `env RL_NO_TIMERS=1 $P $B/stream_proof.py cold ctrl1277 $K $O/cold.json --cache $O/empty`. Require SHA-256 of default json.dumps of all stateAfter strings in order equal to `0f69ea6707ef1fc33b288a2035feb3d1b1f8349e1363f921830386faa65c963f`.
* Save and commit segment — `$P scripts/resident_tick_profile.py $K --scenario export-history --cache $O/empty --out $O/saved.json` (unit 1 CLI, run after cold in the same O) exports a private copy of K as `$O/saved.ressectionlab` and `$O/saved.json` with actions rows index (1-based), label and stateAfter from VerifiedSurgicalCache.read_entry_history(name,353) after verifying that chain digest.
  `$P scripts/engine_segment_bench.py $O/saved.ressectionlab --from checkpoint --checkpoint $B/runs/ctrl1277-p0.ressectionlab --json $O/segment.json --profile $O/segment.prof`. Require idsChecked=71 for 283–353. Endpoint-only success is insufficient.
* Save/reopen latency — `env RL_NO_TIMERS=1 $P $B/stream_proof.py episode ctrl1277 $B/runs/ctrl1277-p0.ressectionlab $O/episode.json --cache $O/cache`. Replay its own timed input list. Distinct paced sessions differ.
* Label contact and publication — `env RL_NO_TIMERS=1 RL_STREAM_REQUIRE_LABEL=1 RL_STREAM_CONTACT_PROOF=1 RL_STREAM_AUDIT_REPLAY=1 $P $B/stream_proof.py audit ctrl1277 $E/ctrl1277-label-p0.ressectionlab $O/label.json --cache $O/cache`. Earlier deep contact was refused. Require actual contact stops, continuing cuts and full field parity.

### Desktop exit

Use a verified prepared integrated revision-3 package `Q` from the bridge run. For the historic desktop workload only use `Q=$B/ctrl1277-episode-saved.ressectionlab` (position 311, distinct from K).
After authorization, with the production bundle built and O under the marker-verified owner drive’s qc/surgical-sandbox-20261210/captures-YYYYMMDD directory, run at `Z=1440x900` and `Z=1050x720` separately.
`env RESSECTIONLAB_REQUIRE_WARM_OPEN=1 RESSECTIONLAB_REHEARSAL_TIMING=1 RESSECTIONLAB_SOURCE_SURFACE_DIRS=$G RSLAB_EXPECT_CUT_BOUNDARY=1 RESSECTIONLAB_STATE_STREAM=1 desktop/node_modules/.bin/electron desktop/electron/verify-live-practice.cjs "$Q" "$O/$Z" --size $Z --stepping r3-40 --episode --duration 180 --seed 20261210 --scratch "$O/scratch-$Z"`
Repeat with `--record-ms 150` in fresh directories for visual inspection. The verifier enforces hidden mode. Do not pass --configuration integrated to --episode. Confirm actual declarations and exercise both hands, progressive removal, exchange, withdrawal, revisit and wet consequences. Extend the script for uncovered phases before signing off.
Require sustained 40 ticks/s without growing backlog over active windows, exact replay and correct final display. Report matched and unmatched inputs, GPU-fenced response, stale geometry, field age, clamps, missed deadlines and memory separately. No measured pass yet.
