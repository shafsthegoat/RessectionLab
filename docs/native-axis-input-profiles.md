# Native axis input profiles

The masked actor can inspect registered RAW and FEATURE_UNITS observations
from the exact `AxisColumnNativeSimulator` and its accounting wrapper. The
[legacy training and checkpoint entry points](artifact-reproducibility.md#retired-training-entry-points)
remain closed, including resume and transfer.

`AxisTrainingAccounting(..., input_profile="FEATURE_UNITS")` declares the
profile before creating a simulator. RAW is the default. The validator
compares the declared profile against the immutable registry. The separate
`checkpoint_input_profile` check verifies metadata and divisor buffers in a
supplied record. A matching profile conveys no permission to load weights.

## Observation and policy identities

The adapter, inspector, proposal engine, physics, reward, source data and model
hash are unchanged. Their existing `input_profile: RAW` denotes the raw feature
stream under this new compatibility contract; it is not the learned policy's
transform. The new learner contract explicitly records the raw axis schema,
physical model identity and this interpretation. Accounting version 2 records
`observation_encoding: RAW` separately from the actual policy profile, its
registry manifest and hash. Historical receipts and frozen source archives
are unchanged and retain their original version and RAW-only interpretation.

The axis schema binds an already served observation: no extra observation,
preview, episode or policy forward is requested. Actions have the existing 15
features and six state features, with STOP first and only actual certified rows.
The names alone are insufficient to establish semantics: the exact backend,
source hashes and implementation bytes remain part of the training contract.
In particular, `depth` is the fraction of the action budget used; the adjacent
target feature is supplied-label occupancy in the clipped endpoint neighborhood,
not remaining-target occupancy. Partial-contact features count newly encountered
retained contact, excluding previously charged contact and cells removed now.

FEATURE_UNITS divides the action vector by the unchanged registry vector
`[1,648,648,648,648,120,2.25,1.10,1,1,1,1,648,648,648]`. The 648 mm³ reference
comes from procedural support; it is not a universal bound, a fitted statistic,
or a clipping threshold. There is no centering, clipping, return transform,
critic transform or new coordinate. All six state inputs remain unchanged.

The supported observer still captures the actual transformed actor arrays
inside the existing policy forward. Accounting independently binds those arrays
to its served raw observation and declared float32 divisors, and binds the
chosen current action ID to the transition. It adds no inference or random draw.
Forced STOP records without a forward retain null policy arrays. One profile
cannot be silently logged as another.

## Verification scope

[Profile tests](../tests/test_native_axis_input_profiles.py) and [independent
checks](../tests/test_native_axis_input_profiles_review.py) use generated
fixtures. They compare paired initial tensors, actor and critic inputs, masks,
row order, variable inventories and identical physical transitions. They reject
stale action IDs, mismatched profiles, resealed divisors and unauthorized
wrappers. Scaling preserves exact feature aliases and does not establish a
learning benefit or make the observation Markov complete.
