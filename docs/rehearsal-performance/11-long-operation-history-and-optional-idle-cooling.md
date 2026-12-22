# Rehearsal performance · Long-operation history and optional idle cooling

Part of [Rehearsal performance](../rehearsal-performance.md).

## Long-operation history and optional idle cooling

A bounded census exposed a separate full-primary storage blocker. Historical
canonical receipt containers alone, excluding actions and all scalar ownership,
require at least 30,805,752 bytes and exceed the prefix owner's 4 MiB history cap
at projected position 174. This is a static layout calculation, not an observed
current replay stopping position. The first census overcounted shared empty
tuples; its corrected version excludes every empty-list cost conservatively.

The prefix owner now compresses complete receipt bodies and row-local display
projections independently. Full actions still borrow the bounded immutable
input. Checksums bind origin, action log, protection, implementation, ordinal
and canonical/display domain. Only the private execution shell uses interned
status/reason rows for the unchanged collision metric; full receipts remain
available immutably. Public engine history is unchanged. Acknowledged warm
frames decode no receipt/display history. Existing whole-history callbacks
still receive complete immutable receipts on explicit demand, under a declared
per-graph materialization ceiling. Decoded, frozen and thawed graphs may coexist;
that ceiling is not a combined process-memory bound.

Checkpoint, frame, history and endpoint proposals now finish before publication.
A generated allocation-failure regression verifies that a failed frame proposal
cannot evict the previously committed checkpoint. The retained history quota
remains **4 MiB**, including both compressed stores, indexes, digests, metric
interning metadata and containers.

The current storage helpers accepted all **2,148 historical projected receipts**
in a guarded, unadmitted scratch calculation: **3,204,279 bytes**, with **990,025
bytes (23.60%) headroom**. Complete bodies and display rows round-tripped exactly,
including float representations. The calculation took 14.663 seconds, peaked at
69,517,312 bytes RSS, and entered no owner constructor, seek, engine constructor
or physics step. It does not qualify current-generated full-primary receipts,
their transient views, or the actual primary playthrough.

An optional native loop implements the unchanged scalar idle-cooling law on
strictly admitted finite, subthreshold, unpowered cell ledgers. Other inputs use
the existing Python loop. It preserves key order, dictionary identity, signed
zero, separate floating operations and sorted sequential energy accumulation.
Watched dictionaries decline before mutation; all replacement floats are staged
before commit. The local build is restricted to **CPython 3.12/macOS arm64** and
binds its C source, recipe, compiler flags, headers, runtime and binary. Selection
is fixed at import. A missing configuration keeps Python mode; invalid configured
builds or later source/binary/configuration drift raise an error. Verified and
observed/prefix identities include the selected implementation. No runtime
compilation, package installation or new dependency is required.

The ignored pure-helper probe measured 9.194 to 1.753 ms median (5.244×), with
exact full-state bits and checked fallbacks. That is not the integrated gain.
Two alternating matched pairs of the actual original late CUSA action measured
**15.2034 to 13.4290 seconds median** (**11.67% lower latency; 1.132×**), including
live identity guards and symmetric entry/return counters. Each native trial
admitted all 414 cooling intervals. All four complete outcome/history/snapshot/
metrics payloads were byte-identical, and the original full canonical row and
physical endpoint matched. The diagnostic historical seed grants no admission;
an original standalone full action payload remains unavailable. Parent wall was
128.625 seconds (<150), maximum child wall 31.231 seconds (<60), and peak child
RSS 906,493,952 bytes (<1.5 GiB). Setup/export are separate. Two samples per mode
do not establish a full-workload or GUI speedup.

The final guarded surgical/full-case/independent-geometry selection passed
**882 tests, with seven pilot tests skipped, in 149.08 seconds**, including the
explicit optional-native generated checks. Two existing Gymnasium advisories
remain. The focused native selection passed 33 tests; the corrected fallback/
history/cache selection passed 140, with 28 optional-native checks skipped.
Its earlier compact/full-wire assertion failure is preserved; the fix restored
acknowledged metadata before comparison. These qualifications ran no learning;
the two earlier fixture updates remain disclosed in the readiness document.

To build an optional local kernel, choose a fresh output directory:

```sh
PYTHONPATH=src .venv/bin/python -m resectionlab.build_surgical_idle_native --output-dir testcases/outputs/native-idle-local
RESSECTIONLAB_IDLE_THERMAL_BUILD="$PWD/testcases/outputs/native-idle-local/build-receipt.json" ./scripts/open_shared_rehearsal.sh --allow-primary-display
```

This selects the development interpreter's explicit build. Packaged sidecars
and other runtimes need separate qualification. Leave the variable unset for
Python mode. Existing caches and the earlier full vascular GUI receipt do not
qualify this later implementation. The separately repeated qualification below
binds the later source and selected native build. Full-primary playback and the
remaining engineering gates stay open.

## Optional native prefix JSON snapshots

A separate optional C writer preserves the exact compact JSON bytes used by
prefix frame, checkpoint and receipt capture. It admits only exact built-in
trees within depth 64, one million expanded nodes and a 16 MiB ASCII ceiling.
Unsupported inputs retain the legacy encoder. Generic encoding callbacks also
retain their previous behavior; the native snapshot is selected explicitly only
for capture-owned trees. State-ID rehashing is unchanged.

The writer takes its complete immutable snapshot before returning to Python
chunking, compression or growth callbacks. It uses captured stock C string and
finite-float formatting helpers and its own signed-int64 decimal conversion.
This avoids the integer signal checks that blocked the earlier whole-tree stock
encoder prototype. The writer checks pending signals before final admission,
then completes source reads without an interpreter callback. The critical write
neither disables signals nor calls Python. Conservative recursion
headroom and strict runtime/helper identity checks bound this private-ABI path.

The revised ignored writer prototype used the same two independently audited
v3 states: **55.884→11.090 ms** early and **63.086→14.003 ms** late, with exact
raw JSON, float bits, order and compressed bytes. Its twelve actual-state
pipelines, 36 small generated pipelines and pending-signal fixture finished in
5.686 seconds with 238,452,736-byte sampled process-tree RSS (<30 s/1 GiB).
The signal fixture kept 200,000 pre-handler floats intact during a 51.282 ms
write; the handler mutated the source only after the snapshot. This is component
evidence, not a fresh-engine or application throughput measurement.

The production build is restricted to **CPython 3.12.12/macOS arm64**. Selection
is fixed at import through `RESSECTIONLAB_PREFIX_JSON_BUILD`; unset means Python
mode. Invalid configuration or subsequent source/build/binary/runtime drift
fails closed. The prefix seal binds the adapter, recipe and selected identity.
Full checks bind runtime image bytes at owner admission and action publication;
warm reads check loaded helpers and file identity metadata. No planning, RL or
canonical authority is granted. The 48 MiB logical native scratch allowance plus
bounded C stack/metadata is separate from input graphs, compression, retained
storage and process RSS. Allocation-error cleanup was source-reviewed, without
allocator fault injection.

The single explicit build took **0.441 seconds** (0.301 s compiler) and produced
a 70,464-byte binary. The final guarded qualification passed **929 tests in
161.32 seconds**, with two existing Gymnasium advisories. The pilot module was
excluded entirely. The parent selected the native JSON codec; generated child
checks covered both optional builds and Python fallbacks. External wall time was
161.721 seconds (<240), sampled process-tree RSS 1,606,320,128 bytes (<3 GiB), and
all 259 bound source/test files stayed unchanged. An earlier focused run passed
139 checks but hit one test-fixture `E2BIG` before launching a child, caused by
an oversized pytest parameter ID; concise IDs fixed the fixture. Its failure is
preserved. These checks selected no learning path; the earlier two fixture
updates remain disclosed above.

Build into a fresh ignored directory, then select its receipt explicitly:

```sh
PYTHONPATH=src .venv/bin/python -m resectionlab.build_surgical_prefix_json_native --output-dir testcases/outputs/prefix-json-local
RESSECTIONLAB_PREFIX_JSON_BUILD="$PWD/testcases/outputs/prefix-json-local/build-receipt.json" ./scripts/open_shared_rehearsal.sh --allow-primary-display
```

The idle-cooling build variable is independent; set both to select both kernels.
Other runtimes and packaged sidecars need separate qualification. The v4 GUI
receipt below predates this codec; the separate v5 receipt qualifies its selected
saved-replay implementation and measures its application result.

## Complete vascular GUI replay

The production application at `cc868257` completed the original **73-action vascular
branch**, from source through its final saved endpoint, with its existing tool
and effect layers active.
All **1,149 fresh observed tuples** were CPU-submitted in order, including 113
legitimate repeated state hashes at distinct action/frame positions. No fetched
observation was duplicated, omitted or left unadmitted. The application stopped
automatically at action 72/frame 2; the complete reconstructed timeline contained
73 entries. This qualifies the full vascular saved-replay path, not the primary
2,148-action operation or an editable planning session.

A separate post-GUI, zero-step process decoded and independently hashed every
fresh state, checked adjacent ancestry, timestamps, effective activation and
heavy-field tokens, and reproduced every complete historical canonical action
record, including fluid/wound/debris accounting. The endpoint matched
`sha256:af496ffbde3ca2ab71477c9226fe9f846f08171efd308362431414584cd3c87e`.
Historical microframe hashes were unavailable: their original count/order and
all 73 canonical boundaries are checked, while fresh microframe identities are
independently checked against the actual CPU submissions. These are CPU
submissions, not compositor presentation measurements.
The receipt binds the complete Python/build manifest. Later source changes
require fresh cache admission; this result does not authorize their cached replay.

| Full vascular measurement | Result |
| --- | ---: |
| Saved simulated duration | 202.569 s |
| Replay command through final CPU submission, including cold reconstruction | 395.930 s / **0.512×** |
| Same-action CPU intervals, excluding gaps between actions | 153.827 s / **1.317×** |
| Guarded Python sidecar wall, including source opening/setup | 413.564 s |
| Separate post-GUI independent audit | 69.123 s |
| 73 cold bridge executions, cumulative / p95 | 230.108 s / 8.210 s |
| 1,076 warm bridge executions, cumulative / p95 | 99.211 s / 116.065 ms |
| Warm CPU-submission interval, median / p95 | 136.3 / 205.5 ms |
| Peak whole Python resident memory during GUI | 805,994,496 bytes |
| Peak retained checkpoints / observations / receipts | 16,757,408 / 67,038,087 / 926,278 bytes |

The retained limits remained 16 MiB for checkpoints, 64 MiB for observations and
4 MiB for receipts. The 10,235,381-byte immutable source record was borrowed from
its private owner within the separate 128 MiB input ceiling. The independent
audit spool held 215,884,624 compressed bytes and an 845,738-byte manifest, below
their 1 GiB/16 MiB caps. Copy/hash/write time was 0.195 seconds and remained
included in GUI timing. Source anatomy, JavaScript/GPU allocations and transient
allocations are additional to the retained graph counts; the whole-process
Python limit was 3 GiB. No canonical engine session, disk replay cache or frame
admission was created, even after the endpoint matched.

The cold path is the largest measured remaining cost. Its bridge timing includes
physical reconstruction, observed-state capture and view preparation; this run
does not separate those internals. Warm IPC totaled 106.334 seconds (p95 125.805
ms), while 464 mesh preparations totaled 52.418 seconds and can overlap backend
work. These totals must not be added as independent wall intervals. The 448 bone
jobs had median/p95 117.6/139.8 ms. Late vascular actions needed no new surface
meshes, leaving backend/IPC/handoff costs visible without remeshing.

A separate no-step capture diagnostic reused two independently audited states
(early drill action 2/frame 76 and final inspect action 72/frame 0). Ten captures
and 14 compressed-state encodes reproduced the retained blobs byte for byte;
source/build identities and the no-step guard remained intact. Total diagnostic
time was 2.285 seconds with 131,923,968-byte peak RSS. Capture medians were
97.19/109.01 ms, including 56.64/64.26 ms encoding and 30.31/34.46 ms state hashing.
Separate component passes measured JSON formatting plus UTF-8 at 51.22/58.11 ms
versus 4.84/5.93 ms compression. These passes repeat unchanged states; they are
not fresh transitions or independent partitions of a GUI interval. Local
monitoring overhead is included, and the small empty-owner stage does not
qualify a 152-frame eviction tail. No production function changed or replay
speedup resulted. That first probe did not split bound validation, traversal and
native encoding.

A subsequent component diagnostic reused the exact 211-file source version of
those audited states. Its first attempt correctly refused the later engine
identity before encoding; both receipts are preserved. The corrected no-step
probe found 146,850/164,960 scalar admission calls per sampled state. Its local
profiler heavily inflated elapsed time, so instrumented fractions are not
ordinary encoder throughput. Repeated failed container-admission scans accounted
for only 0.185/1.430 instrumented ms and failed the declared materiality gate;
that candidate was stopped.

An ignored scalar-admission prototype then measured three balanced unprofiled
pairs per state. Median encoding fell from 56.652 to 53.368 ms early and from
63.994 to 60.908 ms late. All compressed and raw bytes matched, with identical
fragment counts and maxima; direct fragment-list equivalence was checked on
generated cases. Nineteen generated cases covered Unicode, signed zero,
nonfinite/large numbers, subclasses, cycles and small budgets. The probe took
2.271 seconds, peaked at 121,995,264 bytes RSS and executed zero steps. One early
pair regressed. The roughly 3 ms component gain remains unpromoted, with no
full-capture, current-engine admission or replay speedup claimed.

A separate pure idle-cooling NumPy prototype reused the bound 15,238-cell late
ledger. All 30 paired calls preserved complete floating-point bits, key order
and dictionary identities, including fallback fixtures. It was slower after
validation, conversion and writes: 8.024 to 12.280 ms median. The 2.613-second,
128,286,720-byte-RSS experiment executed no engine constructors or steps and
changed no production source. That candidate was rejected.

A separate ignored C structural-admission prototype then admitted complete
strict built-in JSON trees under a conservative 16 MiB ASCII bound, followed by
stock `json.dumps` and the existing compression format. Three balanced pairs
per unchanged audited state measured **54.614 to 14.594 ms** early and **61.974
to 17.749 ms** late, saving 40.020/44.224 ms. Complete raw compact JSON, decoded
floating bits/key order and compressed bytes matched. The single 5.421-second
run peaked at 235,552,768 bytes RSS, compiled once and performed 12 actual-state
encodes plus 36 separate generated-fixture encodes, with no owner/engine
construction or physics. Both declared component gates (10 ms and 20% lower
median latency) passed. This is a material candidate, not a production change:
mutation between admission and encoding, atomic callback behavior and transient
memory need their own proof. The existing idle kernel/build and all production
sources stayed unchanged. Evidence is `native-json-admission-prototype/`.

Production design found a concrete atomicity blocker: the pinned CPython 3.12
integer-to-decimal path can [check Python signals](https://github.com/python/cpython/blob/v3.12.12/Objects/longobject.c)
during the stock whole-tree
encoder. A signal handler could mutate the admitted tree before encoding ends.
The prototype remains valid for its unchanged private inputs, but that design
cannot yet be used as a general bounded production fast path. Signal checks
have not been disabled or bypassed.

A separate exact-source row-enumeration prototype replaced a repeated global
mesh-row sort with bounded raster enumeration. Complete output-buffer hashes
matched across 19 paired states and a forced fallback. Warm assembly improved
79.405 to 74.202 ms (5.204 ms, 6.55%), below its declared 10 ms and 15% gate.
It was stopped without a production change or retry. The single job took
11.239 seconds with 740,425,728-byte sampled Node RSS, 3,056-byte transient
scratch and unchanged 111,711,761-byte retained worker storage. These are CPU
component measurements, not a GUI speedup. Evidence is
`row-enumeration-prototype/{report,analysis}.json`.

The actual endpoint screenshot shows the read-only 73/73 label and enlarged
target/context. Both tools are withdrawn. The optional operative-field camera
stayed pinned to the early accepted tool, leaving its axial slice outside image
support. This is a demonstrated view limitation; full-sequence microscope
readability and an actual-app demonstration remain open.
The existing equivalent-volume fluid/debris glyphs do not qualify the requested
droplet, pooling, irrigation-stream and aspiration visualization.

Evidence is under `desktop-full-vascular-current-v3/`. Two failed attempts remain
preserved: an inert Electron entry-point launch with zero actions, then a
one-action/three-observation run stopped before action two by immutable-record
serialization and lazy subclass-inventory checks. The corrected harness keeps
strict ancestry and inventory guards. A separate no-step audit of that partial
spool verified its first row/states and correctly refused full-run acceptance.
The harness fixes passed 15 generated Python and 11 Node checks and independent
review before the successful retry; no training command or policy ran.

### Repeated full vascular qualification with compressed history/native cooling

The later implementation completed the same **73 actions and 1,149 observations**
with all 15 harness checks passing. Independent review compared the submitted
tuples to the audited tuples in exact order, retaining all 113 repeated hashes.
All 73 complete historical canonical records and the final endpoint matched.
The separate audit executed zero physics steps. All fresh observation IDs also
match the available prior v3 run; original historical microframe hashes remain
unavailable. The native source, adapter, recipe, build receipt and binary bindings
were rehashed after the run and matched. No planning/cache authority was granted.

| Later full vascular measurement | Result |
| --- | ---: |
| Replay command through automatic stop, including cold reconstruction | 410.825 s / **0.493×** |
| Same-action CPU-submission ratio, excluding inter-action gaps | **1.272×** |
| Guarded Python sidecar wall, including source opening/setup | 430.989 s |
| Separate independent audit | 69.725 s |
| 73 cold bridge executions, cumulative / p95 | 239.140 s / 8.518 s |
| 1,076 warm bridge executions, cumulative / p95 | 100.412 s / 124.305 ms |
| Warm CPU-submission interval, median / p95 | 125.8 / 219.9 ms |
| Peak whole Python resident memory | 789,381,120 bytes |
| Peak retained checkpoints / observations / receipts | 16,757,408 / 67,038,087 / 137,061 bytes |

The observed total wall time was **3.76% longer** than the prior 395.930-second
run. Same-action intervals were also slower. Multiple backend changes and
different host runs prevent attributing that difference to a single component;
this is **not a GUI speedup**. Receipt retention fell 85.20% in this workload,
under the unchanged 4 MiB quota. Other retained quotas and the 3 GiB Python limit
passed. The independent spool again held 215,884,624 compressed bytes, below
1 GiB. Copy/hash/write overhead remains included in playback timing.

The endpoint screenshot again shows 73/73 read only and withdrawn tools. Dense
translucent anatomy and a pinned early-tool axial plane outside image support
remain visible limitations. Static effect glyphs do not establish flowing fluid
effects. Full-sequence operative readability, actual compositor timing and the
full primary replay remain open. This run performed no policy or optimizer work;
the two earlier fixture updates remain separately disclosed.

Evidence is under `desktop-full-vascular-native-history-v4/`, with the explicit
native/prelaunch binding in the sibling
`desktop-full-vascular-native-history-v4-binding.json`. This receipt qualifies
that read-only saved replay implementation, not subsequent source versions.

### Full vascular qualification with native JSON snapshots

The next full run selected both explicit native builds and passed all 15 harness
checks. It executed the 73 original actions once, CPU-submitted all 1,149 audited
tuples in order, and preserved all 113 adjacent repeated state IDs. The separate
zero-step audit matched every complete historical canonical record and the saved
endpoint. Available fresh trajectories also matched both v3 and v4 exactly;
original historical all-microframe IDs remain unavailable. All source, renderer,
C/build/binary/helper-image bindings and the original archive stayed unchanged.
No canonical, planning or RL authority was granted.

A separate local `PY_RETURN` observer recorded **1,369 actual native JSON
admissions, zero fallbacks and zero outside-command returns**. Warm reads encoded
zero snapshots. These counts are encoder calls, not frames, and the observer
retains only numeric counters. Its cost is included. The original global
physics-step guard remains separate. Focused qualification passed **28 tests in
1.023 seconds** (1.359 s external wall, 87,244,800-byte process-tree RSS). The first
run's four failures exposed exit cleanup masking the original drift diagnostic;
both context-manager exits now preserve that error while retaining sticky
failure and unconditional cleanup. Original failure evidence is preserved.

| Native JSON full vascular measurement | Result |
| --- | ---: |
| Play command through automatic stop, including cold reconstruction | 388.511 s / **0.5214×** |
| Same-action CPU-submission intervals | 171.944 s / **1.1781×** |
| Guarded Python sidecar / separate zero-step audit | 409.236 / 78.190 s |
| 73 cold bridge executions, cumulative / p95 | 202.633 s / 6.729 s |
| 1,076 warm bridge executions, cumulative / median / p95 | 113.541 s / 108.405 / 151.681 ms |
| Warm CPU-submission gaps, median / p95 | 145.35 / 238.4 ms |
| Peak whole Python resident memory | 751,730,688 bytes |

Play-command wall time was **5.43% lower** than v4, while same-action intervals
were **7.98% longer**. The renderer and JS benchmark were unchanged, but codec,
seal and monitoring changes plus separate host runs prevent isolating causality.
Cold reconstruction improved in this observation; warm reads did not. Neither
1× cold-inclusive playback nor the delivered-frame target passed. Component
measurements must not be substituted for the full-run result.

Retained checkpoint/frame/history/input peaks remained 16,757,408 / 67,038,087 /
137,061 / 10,235,381 bytes, within the unchanged 16/64/4/128 MiB limits. The
215,884,624-byte spool and 845,738-byte manifest stayed within 1 GiB/16 MiB;
0.201 seconds of spool copy/hash/write is included. Python and audit memory and
the separate 600/180-second limits passed. These counters are separate from
whole Electron/GPU memory.

Actual endpoint pixels show 73/73 read only, disabled close-tool view, a large
purple target with static yellow glyphs and dense translucent context. The
pinned axial plane at −369.9 mm is outside image support and blank. This endpoint
does not establish full-sequence readability, flowing effects or compositor
cadence. Full-primary playback remains open. No policy or optimizer ran in this
replay/audit; the earlier two fixture updates remain separately disclosed.

Evidence is `desktop-full-vascular-native-json-v5/{report,analysis,physics-guard,spool-audit}.json`,
with sibling prelaunch/post-run binding receipts. The codec milestone is
`66fe1b18`, and the reviewed qualification monitor is `2e379cc3`.

A subsequent no-step probe reused the same two audited v3 states under both
current native build selections. Exactly 12 decode/full-digest rounds preserved
every expected state ID; no owner, engine or geometry constructor ran.

| Separate warm-read component median | Early state | Late state |
| --- | ---: | ---: |
| Bounded zlib/JSON decode | 9.726 ms | 11.423 ms |
| Complete production state digest | 30.069 ms | 34.863 ms |
| Separate exact admission probe | 17.958 ms | 18.707 ms |
| Separate sorted JSON/UTF-8/SHA probe | 11.778 ms | 15.420 ms |

The two implementation-check seal pairs together measured 18.871 ms median.
These separate probes are not additive timing partitions or complete warm-bridge
attribution; view/metrics, bridge JSON-budget checks and IPC remain unmeasured.
The single probe took 3.790 seconds with 175,947,776-byte sampled process-tree
RSS (<30 s/1 GiB), and 53,869,398-byte logical payload scratch (<64 MiB).
Source, inputs, runtime, both builds and exact state identities stayed unchanged.
Evidence is `warm-read-decomposition-probe/`. It identifies a digest target for
another bounded prototype; it qualifies no further production optimization.

### Exact canonical snapshot hashing

A separate ignored prototype replaced the complete strict state-digest pipeline
with a bounded sorted ASCII snapshot followed by SHA-256 over every byte. Three
balanced pairs per audited state measured **30.185→7.971 ms** early and
**35.204→11.625 ms** late, saving 22.213/23.579 ms (73.59%/66.98%). Complete sorted
JSON bytes, decoded float bits/key order and the original complete state IDs
matched. The run used twelve actual pipelines, 64 fixture pipelines, 36 direct
admission calls and one pending-signal encode: 75 native entries total. All 19
eligible fixtures were required to admit. During a 19.655 ms sorted write, a
1 ms pending signal mutated the input only after the immutable snapshot existed.

The single compile/run took 5.013 seconds with 331,563,008-byte sampled
process-tree RSS (<30 s/1 GiB). No owner/engine constructor, action, policy or
optimizer ran. These component gains do not establish application throughput.
Evidence is `native-canonical-json-prototype/`.

The subsequent implementation adds a separate `try_encode_canonical` entrypoint
to the optional prefix kernel; insertion-order capture remains separate. A
private prefix helper recomputes the full scene/state/protection digest from
decoded state. It retains the original property for custom engine types,
property or attribute-lookup overrides, altered digest/JSON dependencies and
unsupported native inputs. Static descriptor/module guards preserve fallback
side effects. The public engine property and numerical laws remain unchanged;
implementation-bound caches can still invalidate conservatively.

Canonical ordering uses exact Unicode codepoints and an iterative heapsort of
borrowed key/value pairs. A preallocated arena is at most 16 MiB; the canonical
logical scratch allowance is 64 MiB plus bounded C stack/scalar metadata.
Insertion capture retains its 48 MiB allowance and allocates no pair arena.
Both paths retain depth 64, one million expanded nodes, 16 MiB ASCII, strict
runtime/helper identity and immutable completion before Python callbacks.
Allocation cleanup is source-reviewed, without allocator fault injection.
The revised build schema is `surgical-prefix-json-native.v2`; old build receipts
must not be substituted for its fresh explicit build. Production regression and
the subsequent GUI result have separate receipts.

The single revised build took **0.636 seconds** (0.448 s compiler), produced a
71,072-byte binary and emitted no warnings. The guarded regression selection
passed **952 tests in 182.99 seconds**, with two existing Gymnasium advisories.
The pilot module was excluded entirely. Parent mode selected native canonical
JSON; generated subprocess checks covered both explicit native builds and
fallbacks. External wall was 183.462 seconds (<240), sampled process-tree RSS
1,212,989,440 bytes (<3 GiB), and all 259 bound source/test files stayed unchanged.
No learning path was selected. A separate dual-counter qualification passed
34 generated tests in 1.034 seconds (1.423 s external, 89,358,336-byte tree RSS),
retaining the original physics-step guard and distinguishing canonical hashing
from insertion-order capture.
