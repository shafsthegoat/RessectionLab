# Sandbox wall rebuild comparison

The [viewer changes](../../desktop/src/viewer/docs/05-one-outstanding-build-under-continuous-cuts.md#rebuilding-the-native-cavity-wall)
reduce work when edits touch a small part of a wall. The measurements below cover the viewer, native builder and head wall search
separately. The integrated build includes both former patches.

## Viewer

On an Apple M2 Pro with Node 22.17.1, the three archived Sandbox runs
(R1, A9 and A10) contained 1,247 wall requests. Replay compared the
committed changes to `632a42e2` with unrelated local edits excluded.
The two versions took turns going first. Output hashes cover the
ordered rim slots, transferred mesh arrays, tile changes, clips and
installed geometry. All matched, including three resets. Another 227
generated wall updates matched across tile seams, gaps and resets.

| Worker and rim installation | Updates | Median ms before → after | p95 ms before → after |
| --- | ---: | ---: | ---: |
| All except resets | 1,244 | 23.66 → 15.71 | 124.09 → 83.77 |
| Rebuilding a rim | 471 | 65.99 → 40.21 | 211.76 → 133.38 |

These are elapsed CPU-side times on a shared machine. Transfer, GPU
drawing and frame scheduling are excluded. The usual native path delivers
section 33 to the viewer directly. The worker timings apply when the
viewer builds the wall.

The resident texture comparison reduced partial uploads from 5,524,480
to 3,654,932 texels across 1,240 boxes. The four complete allocations
were unchanged. Eleven hidden WebGL 2 readbacks matched all 15,560,128
texels, including one-sample updates, a full upload, growth and reset.
The [display tests](../../desktop/src/viewer/materialBoundaryDisplay.test.mjs)
cover the CPU values and the exact upload bounds.

## Native builder and head wall search

- [Native wall builder](../../src/resectionlab/physics/wall.cpp) targets the C++ builder,
  its wire test and reference switch. In a standalone paired comparison
  the median build and serialization time fell from 3.66 to 2.76 ms over
  two passes. The original builder, the optimized builder and
  `RESECTIONLAB_REFERENCE_PATHS=native-wall-rebuild` produced identical
  bytes for all 1,474 recorded and generated wall updates. An isolated
  extension passed 162 physics tests and reproduced all 12 recorded
  state IDs. The comparison used a separate extension.
- [Head wall search](../../desktop/src/viewer/cutGap.ts) requires the separately
  developed `desktop/src/viewer/cutGap.ts` with SHA-256
  `4181177459e5e461de6fd745d3c7c5640b1eac73542ceea9b078f5701392ab71`.
  The file was outside the base commit. Across 15 recorded requests
  total time fell from 16.02 to 10.25 seconds with identical outputs.
  A further 458 generated edits matched. Use `RESECTIONLAB_REFERENCE_PATHS=head-wall-search` for the original search.

The original patches are in commit `7692e347` under this directory.
The recordings remain in the owner's local QC archive. The focused viewer
tests linked in the viewer guide run without those recordings.
