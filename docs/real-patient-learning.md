# Recorded spatial planning studies and cohort checks

The [PAT05 study](../artifacts/pat05-real-geometric-learning-v1/RESULT.md)
used TRAIN anatomy, a supplied target, a 64³ spatial actor, three decisions
including STOP and two REINFORCE updates of two complete episodes each.
The initial and fixed-latest readouts used the same training anatomy. The
[historical runner](../scripts/run_real_patient_learning.py) rejects execution.
See [source admission](artifact-reproducibility.md#retired-training-entry-points)
for current tests.

## Interpreting the inputs

The annotation-assisted comparison exposes the source target to both search
and the policy. A scan-only experiment must withhold the annotation from both
the observation and proposal generation. Some axis proposals use it to choose
endpoints, so simply hiding the image channel would leak the target. A fixed
grid needs a physical affine and a crop chosen from permitted inputs.

Full-head T1 intensity alone cannot establish working brain support or cortical
access. Support gaps remain preparation failures. Missing functional or vessel
evidence stays unknown. Actions on an acquired anatomy remain simulated
experience.

## What the scores mean

The actor ranks certified geometric proposals. Generating those proposals
already requires native tool previews; this is not direct path generation from
a scan without geometric computation. Report that shared preparation and each
successor-inventory cost as well as network latency. Greedy search scores all
current legal certificates against the permitted annotation and frozen objective;
it can miss a valuable route requiring a negative opening action. No method is
claimed globally optimal. Search uses the full nominal field while the actor uses
the fixed crop; all PAT05 target annotations fit that crop, but representation
and computational access are not identical.

The binary positive-target threshold is a reachability check. In the initial
PAT05 inventory, 52/70 non-STOP actions remove some target and only 26/70 have
positive geometric reward. Continuous target removal, other-tissue removal,
contact bounds, path length and runtime therefore carry the quality comparison.
The reward weights are research assumptions, not calibrated clinical injury
costs. Functional evidence is unavailable in this task. Independent complete-tool
replay and separately recomputed reward/accounting are required for every accepted
episode; neither establishes cutting or retraction fidelity.

The [visited-state imitation study](../artifacts/pat05-real-visited-imitation-v1/RESULT.md)
compared additional examples on the original teacher trajectory with examples
on states visited by a fixed policy. The two branches started from the same
BC8 weights and optimizer state. Six samples contained at most five distinct
states because the initial state appeared twice. This was a bounded application
of [dataset aggregation](https://proceedings.mlr.press/v15/ross11a.html) with
a geometric planner as the teacher. The [five-case TRAIN comparison](../artifacts/remaining-training-frozen-spatial-float64-v1/RESULT.md)
retained PAT16 and PAT20 in the denominator even though 19 and 125 supplied
target cells, respectively, fell outside support. See the [access and proposal
diagnosis](frozen-transfer-access-diagnosis.md) for the three prepared cases. These five cases cannot measure
held-out population generalization.

## Search and cohort helpers

`observed_search.observed_beam_search(task, max_calls=..., beam_width=...,
seconds=..., policy=None, objective_source=...)` uses the task's observed-only
planning clone and its complete legal inventory. It returns a sequence and
accounting. All evaluated prefixes have the existing zero-increment STOP
baseline. Negative opening prefixes remain eligible; beam pruning and incomplete
layers are reported separately. Call-cap STOP results do not establish that STOP
is optimal. Time exhaustion raises `ObservedSearchLimit` with partial accounting
and the best prefix, preserving failure rather than manufacturing a result.
Attempted model transitions are charged even when they fail; the implicit STOP
count includes only the initial state and successfully evaluated finite prefixes.
Next-layer native states are retained incrementally by the exact existing
`(-return, action-ID path)` ranking, with at most `beam_width + 1` during insertion.
Every legal transition is still evaluated. Logical counts of discarded negative
prefixes are preserved independently of which state objects remain in memory.

`transition_mode="eager"` remains the default. The explicit `"lazy_planning"`
option requires a nominal-only planning clone with `advance_planning(action)`;
unsupported tasks fail rather than silently falling back. This commits the same
certified transition but defers its successor inventory until that state is
expanded. Attempted eager/lazy transitions and explicit observation requests are
counted separately. Observation requests are not inventory-build or preview
counts: task setup, caching, and eager transitions can perform additional work.
Use the native preview profiler and the full wall/RSS budget for cost comparisons.

Optional guidance orders all legal expansions by actor logits. It does not use
the critic, alter physical reward, or discard candidates using a policy top-k.
Every attempted actor forward is counted, including failures, and runs without
gradient recording. Exceptional search exits retain partial accounting. Before/after
state-dictionary hashes check parameters and registered buffers, including timeout
and other exceptional exits; mutation raises `ObservedPolicyChanged`. Check costs
are included in total planning time. Ordinary Python counters are outside this
state check. A BC-trained policy's critic is untrained and cannot justify value
guidance.

Shared inventory is not identical information representation. Native search may
read the full permitted nominal target while the actor receives a cropped image.
Report crop/path/target coverage and this limitation before comparing quality or
latency. Private reference labels remain outside planning clones and proposals.

`real_patient_learning.read_development_cohort(path)` verifies the original BTC
manifest bytes. `require_development_role(cohort, subject, role=...)` checks the
six TRAIN and two SELECT canonical identities before a caller loads a case.
PAT29/31 and external final patients are not admitted. SELECT is not a source of
population gradients. Actual bundle, source, support and model provenance checks
remain the real runner's responsibility.

`patient_uniform_bc_indices(counts, batch_size=..., generator=...)` draws a TRAIN
patient uniformly, then a teacher state within that patient. All six groups must
have nonempty histories; STOP-only histories remain eligible. Missing or invalid
cases cannot be silently dropped or replaced by fabricated STOP samples.
`training_patient_schedule(rounds=..., generator=...)` shuffles all six once per
round. Input failures must remain in experiment denominators; the runner must
report actual contributing patients rather than label partial training as six-case
pretraining.

`validate_on_policy_batch(episodes, parameter_hash=...)` accepts complete,
finite-reward TRAIN episodes with one recorded behavior hash and reports per-case
contributions. It checks supplied records only. The caller must establish
whether the policy weights stayed fixed. The spatial loss API accepts the
explicit generated-development context only. Inspect cohort and batch behavior
with [the metadata checks](../tests/test_real_patient_learning.py).
