# Historical RAW learner review of the native axis adapter

This record describes adapter `072dd5e` and the masked REINFORCE integration
at that revision. The [current input profiles](native-axis-input-profiles.md)
and [transition accounting](native-axis-accounting.md) supersede its execution
instructions. The historical training path is closed.

## Action representation and identity

The adapter emits an observation with **K actual certified actions**, bounded
by `max_primary_rays + 1`; it does not pad to that cap. STOP is always row zero.
Every emitted mask entry is true because rejected or omitted proposals are kept
in the ledger rather than exposed as actions. The shared candidate scorer uses
each row's 15 action features plus the six repeated state features. Its output
size follows K, and REINFORCE retains each transition's own distribution rather
than stacking incompatible action arrays. A focused test also verifies that
optional masked padding cannot acquire probability or change legal scores.

Action IDs bind the adapter model, proposal, cavity and endpoint phase. After a
cut the IDs can change, and an old nonSTOP ID must be rejected. The learner uses
the current observation's integer row for its immediate step and records that
row's current ID for replay; it does not treat an index as a persistent spatial
action. Permuting rows permutes logits, and exact cloned histories reproduce the
new IDs. Greedy ties remain sensitive to provider ordering, which is explicitly
frozen and shared with search. A horizon-terminated episode may end on its final
cut without an additional STOP transition; retain actual transition counts.

The default provider has 26 primary slots and at most 52 native preview attempts,
with at most one accepted primary/fallback endpoint per slot. STOP makes the cap
27. The constructor refuses primary caps above the engine's 128-certificate
capacity. A fallback is eligible only after rejection of its paired primary,
never because the primary has low reward.

## What is learnable, and a concrete alias

At the reviewed revision, a small dynamic fixture completed actor updates
using RAW inputs. FEATURE_UNITS and procedural transfer were closed to this
adapter at that time. The result established no patient planning benefit.

There is a specific representation limit even before patient timing. On the
7×7×8 analytic fixture, certified fine-tool cuts from entries `(3,3,-.5)` and
`(4,3,-.5)` have identical 15-feature rows and the same immediate reward 4.33.
Their exact best two-cut nominal returns are **39.43 and 39.68**. The same state
features are repeated for both, so this scorer necessarily assigns equal logits
to them for every parameter setting. Physical entry/target coordinates, cavity
layout and inter-candidate spatial relationships are absent from its input.
The stochastic policy can sample either, but cannot learn a different relative
probability for this pair. This example does not prove that the fixture's best
overall sequence is unrepresentable, nor establish a patient bottleneck.

The existing critic also retains the six fraction/availability features, so the
previously measured cross-domain state alias remains. More actions alone do not
add information to either network. The expanded physical proposal model and any
future feature changes must be analyzed separately.

## Frozen source, reward and interruption boundaries

The adapter identity includes its version, native anatomy/tool/access hash,
provider and rule hashes, ordering/fallback policy, cap, horizon, physical reward,
partial-contact semantics, feature names and world configuration. Missing motor
or language evidence remains unknown. Contained native removal stays distinct
from retained partial contact.

A cancellation during preparation of the next inventory can arrive after a
native commit. `CommittedTransitionInterrupted` carries the actual reward
and history. The old learner counted returned steps only. [Transition
accounting](native-axis-accounting.md#transition-meaning-and-interruption)
now reports committed but unreturned work separately.

## Timing and the next declaration gate

Complete previews, whole-grid checks, clones and inventory construction incur
physical-model costs. The original fixed-candidate time budget cannot predict
axis performance. See [current engine measurements](rehearsal-performance.md)
for the branch's real-time work.
