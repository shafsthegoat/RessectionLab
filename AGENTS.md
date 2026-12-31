# Agent guide

## Project in one paragraph

RessectionLab is a local-first research workbench for patient-specific
neurosurgical planning and rehearsal. The desktop workflow runs from **Cases**
through **Scans**, **Anatomy** and **Plan** to **Rehearse**. [Sandbox](docs/current-status.md)
opens an intact head or a prepared exposure for free operation in a resident C++
world. The Electron/React/TypeScript desktop (`desktop/`) talks to the Python
sidecar (`src/resectionlab/`). For Rehearse and saved practice, `SurgicalEngine`
is authoritative for actions, tissue state, replay and save/reopen.
Search and learned policies must share observations, actions,
constraints and evaluation. It is a research prototype, not a medical device.

## Rules that apply to every change

- When a feature, test entry point or guide is added, moved, renamed or retired,
  update its guide and affected index links in the same change. Follow the
  [documentation maintenance policy](CONTRIBUTING.md#documentation-maintenance).
- Keep provenance separate: source imaging, supplied annotations, model estimates,
  population priors and simulator-generated experience. Missing evidence stays
  UNKNOWN, never zero risk. See [README › Evidence and interpretation](README.md#evidence-and-interpretation).
- Geometry uses a declared physical frame in millimeters (RAS+ in the desktop;
  LPS sources convert once). See [viewer contracts](desktop/src/viewer/README.md).
- Do not reopen guarded legacy planning/training paths when reproducing earlier work.
  See [retired training entry points](docs/artifact-reproducibility.md#retired-training-entry-points).
- **Never reduce visual fidelity unless the owner explicitly approves the specific
  reduction.** This applies to every change, including performance work,
  contact fixes, motion, fallback paths and previews. Preserve smooth,
  detailed anatomy. Never expose the simulation grid as blocky tissue.
  Compare with the last visually accepted result, including when the current
  build has already regressed. Fix or remove a regression before shipping.
- For visible desktop changes, follow the
  [UI principles and review checklist](desktop/src/README.md#desktop-ui-principles)
  and inspect the real app at 1440 × 900 and 1050 × 720.
- Patient data, models and many receipts live on the owner's optional HDD, not in
  Git. See the [local storage ledger](docs/local-storage-ledger.md). Ordinary
  development must not require that drive; report missing inputs explicitly.
- An engine performance change must reproduce every recorded state id
  (`scripts/engine_segment_bench.py` exits 1 on any difference). It must keep
  the replaced path selectable through `RESECTIONLAB_REFERENCE_PATHS`. A changed
  physical model is an opt-in, versioned declaration recorded in the state, such
  as `steppingRevision`, `removalField`, `fluidLawRevision` or a
  `closureReadiness` revision. Recordings without it must replay unchanged.
- Leave no clutter: remove what your change supersedes, keep generated runs, logs, snapshots and captures out of Git, and
  replace stale status instead of appending. Check consumers first ([cleanup rules](CONTRIBUTING.md)).
- The primary checkout is shared by several agents. Stage and commit only
  explicit paths (`git add <paths>`, then check `git diff --cached --stat`).
  Never stash, switch branches or reset another agent's work.

## Spend context deliberately

- Find the feature first: [feature and test map](docs/developer-guide.md#find-a-feature-and-its-tests), then the
  [index](docs/agent-index.md) (commands, code map, documentation by topic). Search both; do not read them through.
- Large records are split: the parent file (for example [rehearsal performance](docs/rehearsal-performance.md)) is a
  short table of its parts. Open the one part you need, by line range.
- `.ignore` keeps `artifacts/` and `manifests/experiments/` out of ripgrep. They are evidence, not source: use
  `rg --no-ignore PATTERN artifacts/<group>` when a task is about a recorded run.
- `soft.cpp` and `fluid.cpp` include their parts (`soft_*.hpp`, `fluid_*.hpp`) once each and compile as one unit; the
  first lines of a part say where it sits. Put new results in the matching part of a record, not in a new diary.

## Everyday commands

| Task | Command |
| --- | --- |
| Desktop | `pnpm --dir desktop install --frozen-lockfile`, then `test`, `build` or `start` |
| Python tests | `.venv/bin/python -m pytest tests/<focused files> -q`; run the subsystem you touched |
| Native physics | `.venv/bin/python -m resectionlab.build_physics_native`, then `pytest tests/test_physics_world.py tests/test_physics_grid.py tests/test_physics_episode.py -q` |
| Everything else | [Build and test](docs/agent-index.md#build-and-test): benchmarks, replay gates, hidden harness, packaging |

## Where things are

| Path | Contents |
| --- | --- |
| `src/resectionlab/` | Python engine (`surgical_engine.py` is authoritative) and the sidecar `desktop_bridge.py` |
| `src/resectionlab/physics/` | Native C++ Sandbox world; only `bindings.cpp` includes pybind11 |
| `desktop/src/`, `desktop/src/viewer/` | React renderer and Three.js viewer ([contracts](desktop/src/viewer/README.md)) |
| `desktop/electron/` | Main process, packaging and the hidden `verify-*.cjs` checks (Sandbox drivers in `live-*.cjs`) |
| `scripts/`, `tests/` | Preparation, benchmark and verification entry points; Python tests |
| `docs/` | Guides and records; [current status](docs/current-status.md) says what works today |
| `artifacts/`, `manifests/` | Recorded evidence and declarations; `testcases/`, `outputs/` are ignored local data |
