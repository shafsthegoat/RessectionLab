# Rehearsal performance · Current-production read-only prefix replay

Part of [Rehearsal performance](../rehearsal-performance.md).

## Current-production read-only prefix replay

The imported endpoint now offers **Replay from start · read only**. It starts
from the original source and protection contract, executes saved public actions
as requested, and captures their actual substeps. Imported checkpoint state
never seeds this reconstruction. The banner reports the reconstructed prefix
and original action count; the remainder stays unverified. Editing, planning,
branching and RL export remain unavailable in this mode. Explicit full-archive
verification is still a separate operation.

Each request computes at most four new actions. Far seeks stop at the actual
reached boundary and report the budget stop. Actions execute once per owner;
frame reads and retained boundary reads execute no physics. Evicted data becomes
unavailable rather than silently recomputing old actions. Rewinding to zero
creates a new bounded owner. Cancellation or a failed action preserves earlier
committed prefix states and reports the failed index.

The desktop owner retains at most 64 MiB of compressed observations, 16 MiB of
compressed checkpoints and 4 MiB of computed receipts. The original immutable
snapshot is borrowed from the existing loaded bundle, with a separate 128 MiB
input limit. Source anatomy, pure geometry/protection runtime, decoded views
and other transient allocations are additional. Source object, action log,
protection and implementation identities bind the owner; no verified/observed
disk cache or editable surgical session is populated. Even a complete matching
endpoint would retain read-only authority.

Prefix frames have their own display acknowledgment names, `prefixToken` and
`prefixFieldTokens`. Canonical commands and boundary requests reject these
arguments. A private owner nonce binds the generation to the original source,
action log, protection and implementation; the generation changes when the
computed prefix grows. Only an exact generation permits omission of resident
timeline, scene, catalog and protection descriptors. An exact observed
`flapComponents` content hash additionally permits omission before view copying.
Missing, stale or changed acknowledgments receive complete data. Authority and
progress always travel in full. The client checks the raw receipt before
buffering, then restores resident data and rechecks the complete computed
timeline only when that frame is demanded. These tokens grant no engine or RL
authority. Restored private frame/checkpoint state is still hashed and compared
before its checked identity is reused for display, avoiding a second hash.

The first production GUI qualification used the complete unchanged original
archive and current Python code, without frozen numerical substitution. It
reconstructed exactly three original actions and CPU-submitted frames 0–11 of
action 2, with every state ID matching the preserved baseline. Warm reads made
zero physics calls. All fourteen harness checks passed, including read-only
authority, original 2,148-action count, no canonical admission and unchanged
source/Python bytes. Only the three reconstructed timeline entries were shown.

Prefix initialization took 7.00 seconds, advancing to boundary 2 took 3.70
seconds, and preparing action 2 with its observations took 41.77 seconds. Warm
frames 1→11 covered two simulated seconds in 7.361 wall seconds (**0.272×**),
with a 787.7 ms p95 CPU-submission gap. This run exposed eleven prefetched full
responses being discarded and refetched: 24 completed frame responses for
twelve submissions, including one unadmitted lookahead completed at shutdown.
This measurement is a separate production workload from the frozen-numerics
0.720× experiment above.

A matched GUI run then retained those full read-only prefix responses within
the existing single-slot 8 MiB prefetch limit. Duplicate fetches fell **11→0**;
twelve submitted frames required thirteen completed responses, including one
unadmitted shutdown lookahead. Warm throughput improved **0.272→0.524×**
(1.93×), with warm elapsed time falling from 7.361 to 3.814 seconds. All fourteen
checks passed again, with the same original archive, Python source manifest,
harness, exact twelve state IDs and three preparation steps. Warm reads again
made zero physics calls. The warm CPU-submission gap p95 fell to 413.4 ms;
worker preparation median was 115.4 ms and demanded IPC median 301.2 ms.
Cold action-2 preparation remained 42.17 seconds. This fix closes duplicate
fetches, not the 1× or compositor targets.

A subsequent current-source bridge comparison measured the prefix display
stream itself. It reconstructed the same three original actions once, then
made 48 step-free reads: full and compact sequences in both orders, covering
all twelve original frames twice per mode. Restoring compact data reproduced
the complete full response's view, computed timeline, verification, playback,
branch, position and archive metadata exactly. Median handler time fell from
**191.6 to 67.9 ms** (2.82×); median wire size fell from **1,305,570 to 77,113
bytes**. Source files and loaded archive bytes stayed unchanged, with no
canonical admission or learning. This is an IPC diagnostic, not GUI throughput.
It took 70.38 seconds overall, including 49.80 seconds of cold observation
preparation. Field digest creation adds preparation work; warm reuse must not
be presented as eliminating that cold cost.

The subsequent actual Electron prefix-stream pass CPU-submitted all twelve
original frame identities and passed all fourteen checks. Warm frames 1→11
covered two simulated seconds in **1.892 wall seconds (1.057×)**, up from
0.524× on the previous full-response production path. The wider submitted
frame 0→11 window covered 2.2 simulated seconds in 2.1432 wall seconds (1.027×).
Both windows exclude cold action preparation. Median warm IPC fell to **78.5
ms**, with a 101.4 ms p95, and median wire size fell 94.1% to 76,339 bytes.
Worker preparation median remained 116.4 ms. CPU-submission gaps had a 172.2 ms
median and **258.9 ms p95**, not a compositor/delivery measurement. There were
thirteen completed responses for twelve submissions, with no duplicate fetches
and one unadmitted lookahead.

Cold action-2 preparation took **50.22 seconds**, compared with 42.17 seconds
in the previous individual GUI pass. Prefix initialization took 7.11 seconds
and seeking boundary 2 took 3.82 seconds. These cold costs remain an explicit
blocker for sustained operation. The archive stayed read only at 3/2,148
actions, with exactly three preparation steps and zero warm steps. Retained
frames, including stream metadata, totaled 33,609,379 bytes within 64 MiB;
checkpoints and receipts retained their earlier sizes. The whole Python process
peaked at 756,056,064 resident bytes in this run.

The changed Python display transport has a new source manifest, preserved
throughout the run. The harness also changed its post-playback check to count
actual hydrated UI timeline entries against complete prefix progress, because
compact wire responses omit the timeline. Timers, submitted-frame matching,
pause and the strict three-step monitor were unchanged. The short warm-rate
result does not qualify full-operation playback, cold preparation, microscope
readability or the 50 ms compositor target.

Cold capture profiling subsequently isolated Python JSON iteration as a material
cost. A bounded native-fragment encoder preserves insertion order, escaping,
numeric spelling and raw/compressed caps without allocating a complete large
JSON string first. Fragments have a conservative 16 KiB bound and at most 512
entries; large strings use bounded pieces. Unsupported/custom and circular
values retain the standard encoder path. Nine balanced pairs on a saved
checkpoint measured **122.1→54.8 ms** (2.23×), with identical compressed bytes,
JSON bytes and decoded values. The first scalar-only candidate regressed and
remains preserved as a failed performance experiment.

A frozen `1d032b46` versus current-source three-action probe then matched all
**152** observed action-2 frame records, its canonical prefix endpoint and all
outcome statuses exactly. Cold preparation fell **49.43→40.70 seconds**
(1.21×); total evaluation fell 69.95→61.11 seconds. Both runs prepared only
three saved actions and performed zero physics during reads. These receipts
preserve the smaller end-to-end gain separately from pure serialization speed.

Compression callbacks also repeatedly traversed the retained frame graph to
check its memory cap. The owner now retains an exact graph count, refreshed on
publication and every eviction/rebuild. Proposed publication is still measured
as a complete map, including table capacity and shared references; staged data
uses its existing independent admission. A representative generated 152-frame
ownership graph reduced encoding with these callbacks **201.9→54.2 ms** (3.72×),
with identical compressed/JSON bytes and exact fresh ownership checks. This
microbenchmark used copies of one preserved checkpoint, with zero engine
actions; it is separate from actual capture timing.

The final combined encoder/accounting probe reduced the same action-2 cold
preparation **49.43→19.88 seconds** (2.49× over the frozen source, 2.05× over
the encoder-only version). All 152 observed frame records, the canonical prefix
endpoint and outcome statuses remained exact across all three versions.
Overall evaluation, including 48 balanced full/compact reads, fell
69.95→40.34 seconds. Each source version was measured once end to end; these
are not repeated timing trials. The original archive stayed unchanged, only
three saved preparation actions executed, and display reads performed zero
physics steps. Whole-operation and matched headless targets remain separate.

The final current-production Electron check independently measured the same
action's cold handler **50.22→20.22 seconds** (2.48×). Warm frames 1→11 covered
two simulated seconds in 1.891 wall seconds (**1.058×**), essentially unchanged
from the stream-only pass. All twelve original frame identities were submitted
in order; one prefetched frame 12 remained unadmitted. Warm IPC median/p95 was
81.1/112.9 ms, worker preparation median 115.3 ms, and warm CPU-submission gap
p95 252.9 ms. These exclude cold preparation and are not compositor intervals.
The strict guard allowed three original preparation actions and zero read-time
steps; the twenty checks included the separate post-timing close-view QA.
Whole-Python peak RSS was 788,660,224 bytes; private frame/checkpoint/history
retention remained 33,609,379/432,316/268,522 bytes, with 111,442,521 bytes of
immutable input shared separately. Source archive and loaded Python files
remained unchanged. No numerical, cache-admission or RL authority was relaxed.

The owner retained 33,481,180 bytes of frames, 432,316 bytes of checkpoints and
268,522 bytes of receipts. It shared 111,442,521 bytes of existing immutable
input; peak resident memory for the complete Python process was 854,032,384
bytes. These are one-run observations, not a whole-application memory bound.
The matched prefetch run retained the same private bytes and recorded a
792,887,296-byte whole-Python peak RSS.
The earlier 16 MiB-window attempt failed honestly during action 2 and retained
its earlier committed prefix. The bridge's explicit 64 MiB window is within
the replay class's unchanged hard ceiling.

This qualifies a bounded current-production replay path, not the full primary
or vascular operation, a microscope demonstration, compositor timing, or the
remaining playback targets.

## Headless diagnostics and canonical audit

The latest ten warm display intervals totaled 5,019.4 ms. Aligned trace clocks
attribute mean per-interval time to 257.9 ms IPC, 174.7 ms worker preparation,
49.5 ms render CPU and 19.9 ms combined remaining gaps. The 185 ms IPC median
hides two handler tails of 634 and 457 ms. The trace does not isolate GPU fence
completion or split the small remaining preparation gap into hydration, cloning
and modeled-volume work. Playback's requested wait was already clamped to zero.
The implemented bounded prefetch overlaps this serial chain while preserving
FIFO display admission. The older numerical implementation's IPC alone still
averages longer than the 200 ms source interval; overlap cannot remove that cost.

Controlled backend measurements started from authenticated frozen legacy
endpoint states and executed real fresh `inspect` transitions. At the primary
endpoint with 2,148 prior actions, the median fell from **2,677.35 to 244.33 ms**
(10.96×); at the vascular endpoint, 304.22 to 130.11 ms (2.34×). Complete
transition signatures matched in each comparison. These are diagnostic inspect
workloads, not matched resection/field-management policy throughput. Public
`clone()` intentionally retains detached history; engine-internal transactional
steps avoid recopying committed ancestry. Owned-state hashing retains the same
canonical JSON identity and detects public edits.

The frozen optimized implementation also replayed all **73 vascular actions**
canonically in 92.624 seconds. Every complete action trace record equaled the
original canonical trace, including events, partial reasons and conservation
ledgers. The full primary audit reached its 45-minute wall cap at **885 of 2,148
actions**. Every completed trace row matched exactly, but its endpoint was never
verified and no complete cache admission was published. These frozen audit
receipts predate the later current optional-CUSA/RL/display changes. They cannot
qualify the final current implementation's complete patient replay.

A separate **current-source** prefix probe canonically replayed only the
original first three legacy actions in memory, then prepared action 2 in
isolated observed caches. It executed six preparation step calls (three
canonical, two boundary replay, one observed action). Twelve timed display reads
ran under the published no-step monitor, matched all original frame IDs, and
took **98.7 ms median / 99.2 ms mean / 102.8 ms p95**. Total evaluation was
33.02 seconds, including 10.22 seconds canonical preparation and 18.02 seconds
observed-action preparation. It wrote no duplicate patient workspace or source
file. Its shortened archive is not a full-case admission or GUI qualification.

One further genuine original drilling action from an authenticated current
boundary took **6.17 seconds** without a profiler. A separate cProfile execution
produced the exact canonical receipt and endpoint too. In that instrumented
sample, the action called `touched` 8,170 times, including 7,270 bone predicates
inside contact localization, with 7,555 capsule-cover misses. This identifies repeated contact
queries as an engineering target; profiled inclusive times are not uninstrumented
throughput. The failed first diagnostic compared unlike receipt/history shapes;
its failure remains preserved, followed by the corrected exact-history check.

Two subsequent exact optimizations reuse immutable candidate-grid slabs and a
sorted representation of each occupancy object's immutable cleared-cell set.
The spatial cache retains at most 8 MiB of candidate grid/world-center payload
plus its existing 8 MiB of final covers; it caches no occupancy or feasibility.
Every query still computes its own distances and current material membership.
The cleared-set representation has a separate 8 MiB cap per occupancy object;
small queries and unusual or publicly replaced sets retain their prior lookup.

Three matched fresh original action-2 trials measured **5.899 → 4.511 seconds
median** (1.31×). Complete result, history, snapshot and metrics were identical,
including the canonical endpoint hash. Candidate-grid reuse alone measured
5.173 seconds. This single early drilling action does not qualify the requested
10× matched full workload or sustained candidate-policy throughput. Independent
geometry and ownership probes found no mismatches. A subsequent current-source
prefix check again matched all twelve original observed IDs with zero read-time
steps; its wall times overlap the broad regression run and are not a matched
performance comparison.

Evidence: `backend-baseline.json`, `backend-digest-optimized.json`,
`vascular-canonical-after.json`, `vascular-exact-trace-comparison.json`, and
`primary-canonical-after-incomplete.json` in the ignored evidence directory.

A later stock-engine drill contact search reuses one validated occupancy owner
within that pure search. Every new search validates again after its first
geometric query; effects and microsteps never share this lease. Definition-time
method/kernel/helper identities, code and defaults admit only the finite stock
Python query path. Instance/class/body replacements, custom cache/grid/owners
and engine subclasses retain dynamic `touched` dispatch. The first geometric
query still precedes occupancy validation. An independent review caught a
replaceable-kernel gap in the first draft; the corrected guard and stateful
override regressions passed before the patient comparison.

Three balanced original action-2 pairs measured **4.251→3.985 seconds median**
(6.26% less fresh step time). Two separate profiling trials reduced occupancy
calls from 8,770 to 1,800; all 8,170 geometry/material queries and 7,270 bone
queries remained unchanged. All eight complete outcomes, histories, snapshots
and metrics matched the preserved canonical transition exactly, including
endpoint `sha256:3c60100d51b55b4f1a16534e24c338d7fee685f12253eca972a76dca01585788`.
The batch took 55.50 seconds with a 120-second cap. Each trial used a fresh
stock engine/cache from the same authenticated prior-implementation boundary-2
benchmark seed; this granted no current cache authority. Loading (0.859–0.918 s)
and construction/seed restoration (0.049–0.051 s) were reported separately.
This modest single-action gain does not qualify 10× matched full-workload
throughput. Read-only prefix subclasses use the original path, so this result
does not establish another GUI cold-preparation gain. No policy or optimizer ran.

One later diagnostic used a preserved boundary-1,954 primary checkpoint for
exactly its next original CUSA action. The checkpoint omitted prior receipts,
so all 1,954 were reconstructed from the complete canonical publication with
the stock receipt fields; this projection matched all 42 shared-prefix receipts
from the fresh vascular run and three preserved native receipts. This is an
explicit historical diagnostic seed, with no current cache or planning authority.
The one public step accepted 19 removed cells and exactly matched its complete
canonical record and physical endpoint. The first missing-receipt attempt
stopped before any step and remains preserved.

The corrected diagnostic took 43.720 seconds including setup under its
60-second/1.5 GiB bounds. Its **34.364-second profiled step is not normal
transition throughput**. With 414 microsteps, cumulative occupancy cost was
13.058 seconds; the strict integer-type generator visited 103,809,893 ledger
entries and accounted for 7.583 seconds of self time. Thermal updates took
6.786 seconds and rollback checkpoint validation/copying 6.478 seconds. Of the
latter, 6.325 seconds was flat-type validation; actual deepcopy plus native
list/dict copying totaled 0.146 seconds. Thermal cost was mainly repeated cooling
of the retained bone-cell ledger, rather than dose integration. Geometry took only
0.238 seconds. Thus the early drilling profile does not describe late CUSA
costs; large retained ledgers require separate measurement. Source, protection,
action and start/end identities remained unchanged, with zero policy executions
or optimizer updates.

The subsequent optimization moves only strict integer-list validation into
import-bound C iterators. It preserves `type(cell) is int`, order and
short-circuiting; no validation or fresh tuple-key snapshot is skipped. Exact
built-in removed lists use it in occupancy and rollback checkpoint admission.
Occupancy list subclasses keep the original generator; checkpoint subclasses
keep ordinary deepcopy. All flat-map guards, collision/protection checks and
physical laws remain unchanged. The 50,000-ID pure-predicate fixture measured
1.5364→0.7605 ms median, with strict-type, mutation, error and callback checks;
this isolated predicate result is separate from the physical comparison.

Three alternating fresh before/after pairs of the same late CUSA action measured
**15.4605→13.3691 seconds median** (13.53% less step time; 1.1564×). Every complete
outcome/history/snapshot/metrics payload was byte-identical across all six
independent engines. Each also matched the original full canonical row and
physical endpoint. An original standalone full action-1,955 payload was
unavailable; the original comparison does not claim unavailable metrics JSON.
Setup and export timings are recorded separately per trial. The entire batch
took 176.729 seconds within 180; every child stayed below 60 seconds and peak
RSS was 1,124,581,376 bytes, below 1.5 GiB. The 211-file frozen/current manifests
differ only in `surgical_engine.py` and remained unchanged during timing.
This is one late action, not a 10× full-workload or online-decision qualification.
No policy, optimizer, cache publication or editable admission ran.
