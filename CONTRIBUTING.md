# Keep the repository focused

This policy governs code, documentation and artifacts across the repository.
It supersedes older instructions to keep obsolete material in the tracked tree.

- Keep tracked material that supports a current workflow, maintained shared
  component, or named active branch/milestone. Remove dead code, abandoned
  experiments, superseded documentation and unused artifacts when that need ends.
  Speculative future value is a reason to archive useful material outside Git.
- Retire related code, dedicated tests, obsolete fixtures and documentation
  together. Check dynamic/path-based consumers and planned active integrations,
  update references, and run the relevant checks. Preserve supported behavior,
  scientific constraints and shared fixtures that still have consumers.
- Generated runs, raw logs, captures, checkpoints, bulk data and repeated source
  snapshots default to ignored locations. Promote only the small evidence needed
  to review current work. Reuse an existing source bundle instead of copying it
  for every seed or attempt.
- Before removing valuable or irreproducible research, preserve exact bytes in
  a verified existing external archive and retain a concise index/restore pointer.
  Verify restoration and independent durable preservation before removal. Keep
  scientific failures, exclusions and provenance inspectable there. Ordinary
  dead code needs a normal reversible Git deletion, not a permanent legacy tree.
- Whoever supersedes a script, launcher, experiment or guide removes it in the same change. Before deleting, check
  imports, bare-name loads (`import_module("name")`), path strings, shared test fixtures and
  `rg --no-ignore` over `artifacts/` and `manifests/`; then run `pytest --collect-only` and the affected tests.
- Status pages state what is true now. Replace outdated status instead of appending dated history.
- At branch/milestone closeout, remove or archive material whose active purpose
  ended. Review newly tracked files and `git diff --stat` before committing; clean
  up alongside the work rather than postponing another large repository purge.

Historical documents describe their recorded work; they do not require indefinite
tracking of every supporting file. Permanent user datasets, active untracked work
and installed runtimes are separate from repository cleanup.

An optional user-only HDD holds additional datasets, models, projects and archives.
See the [local storage ledger](docs/local-storage-ledger.md) for its location,
contents and collaborator access limits; maintain that ledger when assets change.

## Documentation maintenance

- When a change affects how to find, use or test a feature, update its existing
  guide alongside the code. Give the implementation entry point and the smallest
  relevant check. Name any inputs that check requires.
- Keep the [feature and test map](docs/developer-guide.md#find-a-feature-and-its-tests)
  current when a workflow or its representative check changes. Update the
  [topic index](docs/agent-index.md#documentation-by-topic) when adding, renaming or retiring
  a maintained guide. Check affected paths, heading links and commands.
- Keep one home for each procedure. Link to it from the index, replace stale
  instructions in place and remove obsolete pointers. Put results and evidence
  in the existing result summary. Omit duplicate inventories and per-step diaries.

## Desktop interface changes

Preserve visual fidelity. Only the owner can approve a specific reduction, and
that approval must be explicit. A faster benchmark, a passing geometry test
or a request to improve responsiveness does not grant permission. If a
change makes the picture worse, correct it or leave that change out. Keep
the last visually accepted comparison available for review.

Use the [desktop UI principles and review checklist](desktop/src/README.md#desktop-ui-principles)
when changing a visible workflow. In the change description, identify the task
that gets easier and where the action fits in the existing workspace. For a
layout or rendering change, describe what you saw in the actual app at normal
and compact window sizes.
