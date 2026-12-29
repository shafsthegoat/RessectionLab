"""Desktop transaction/persistence boundary for the general instrument engine."""
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from uuid import uuid4
from types import MappingProxyType
import numpy as np
from .core import CaseData, SourceRef, freeze_json, thaw_json, semantic_digest
from . import reference_paths
from .surgical_scene import from_case, engineering_scene
from .surgical_engine import SCHEMA as ENGINE_SCHEMA, SurgicalEngine, _detached
from . import surgical_practice as practice
from . import surgical_view_delta as view_delta
from .surgical_replay_cache import SurgicalReplayCache

OPERATIONS = frozenset({'surgicalRehearsal', 'inspectMaterialSection', 'createSurgicalFixture', 'importSurgicalScene', 'prepareSurgicalEnvironment', 'compareSurgicalAnatomy', 'compareBoundSurgicalReplays', 'openBoundSurgicalReplay', 'inspectNativeWallSource', 'closeNativeWallSource'})
ARTIFACT = 'surgical_toolbox'
RESULT_BYTES = 32 * 1024**2 - 4096  # Reserve the bounded JSONL envelope.
_NATIVE_PREVIEW = SurgicalEngine.preview
PREFIX_COMMANDS = frozenset({'seekPrefix', 'seekPrefixFrame'})


def _cache_directory(session, name):
    root = getattr(session, 'surgical_cache_root', None)
    return root / name if root is not None else None


def _open_options(session, signed_replay):
    """Cache policy for opening a package (verified cache module docstring).

    ``session.surgical_require_warm_open`` (or RESSECTIONLAB_REQUIRE_WARM_OPEN=1)
    refuses a cold replay with CACHE_MISS; ``session.surgical_allow_provisional``
    (or RESSECTIONLAB_ALLOW_PROVISIONAL=1) admits an entry verified under a different implementation, labelled
    provisional. A signed open keeps capturing its later steps so each saved
    checkpoint can be published.
    """
    if not signed_replay:
        return {}
    return {'require_warm': getattr(session, 'surgical_require_warm_open', None),
            'provisional': bool(getattr(session, 'surgical_allow_provisional', False)
                                or os.environ.get('RESSECTIONLAB_ALLOW_PROVISIONAL') == '1'),
            'continue_capture': getattr(session, 'surgical_cache_root', None) is not None}


def _open_report(cache, engine):
    if cache is None or cache is False:
        return None
    return {'hit': cache.last_hit, 'miss': cache.last_miss, 'skip': cache.last_skip,
            'provisional': engine.__dict__.get('_provisional'),
            'liveCapture': engine.__dict__.get('_verified_writer') is not None}


def _carry_open_labels(full, engine):
    """The displayed engine of an exact endpoint keeps the provisional label and the live capture."""
    if engine is full or engine.actions != full.actions or engine.state_id != full.state_id:
        return
    if '_provisional' in full.__dict__:
        engine.__dict__['_provisional'] = full.__dict__['_provisional']
    writer = full.__dict__.pop('_verified_writer', None)
    if writer is not None:
        writer.follow(engine)


def publish_saved_checkpoint(session, toolbox):
    """After saveCase: publish the saved branch from the live engine that produced it, when it is being captured."""
    from .surgical_verified_cache import publish_live
    if not isinstance(toolbox, dict) or toolbox.get('branchId') not in toolbox.get('branches', {}):
        return None
    record = toolbox['branches'][toolbox['branchId']]
    for cached in getattr(session, 'surgical_sessions', {}).values():
        engine = cached[1] if isinstance(cached, (list, tuple)) and len(cached) > 1 else None
        if (engine is not None and engine.actions == record['actions']
                and ('_verified_writer' in engine.__dict__ or '_provisional' in engine.__dict__)):
            return publish_live(engine, record)
    return {'published': False, 'reason': 'no-live-capture'}


def _verified_cache(session):
    from .surgical_verified_cache import VerifiedSurgicalCache
    from .surgical_segmented_verification import configured_snapshots
    cache = VerifiedSurgicalCache(directory=_cache_directory(session, 'verified'))
    # A followed live engine writes a compact snapshot every N actions (default 50) beside the cache, so a later
    # verification of the recording can run in segments. session.surgical_snapshot_every = 0 disables it.
    cache.snapshots = configured_snapshots(_cache_directory(session, 'snapshots'),
                                           getattr(session, 'surgical_snapshot_every', None))
    return cache


def _replay_progress(progress, *, interval=0.5, clock=time.monotonic):
    """Report canonical replay position at most every ``interval`` seconds.

    Each event also tells Electron and the sidecar that the admission is still
    advancing, so a long verification is bounded by stalls, not a fixed hour.
    """
    last = [None]

    def report(done, total):
        now = clock()
        if done not in (0, total) and last[0] is not None and now - last[0] < interval:
            return
        last[0] = now
        progress(.05 + .9 * done / max(total, 1),
                 f'Verifying saved actions by replay: {done} of {total}',
                 {'replayVerified': done, 'replayTotal': total})
    return report


def cache_directories(session):
    """Report actual cache owners without touching or admitting their contents."""
    paths = {}
    replay = getattr(session, 'surgical_replay_cache', None)
    if replay is not None and replay.verified_cache is not None:
        paths['verified'] = replay.verified_cache.directory
    frames = getattr(session, 'surgical_frame_cache', None)
    if frames is not None:
        paths['observed'] = frames.store.owner.directory
    prefix = getattr(session, 'surgical_prefix_session', None)
    if prefix is not None and prefix[3]._prepared_store is not None:
        paths['prepared'] = prefix[3]._prepared_store.directory
    return {name: str(path.resolve()) for name, path in paths.items()}


def display_timeline(history):
    """Bound redundant UI event samples; canonical replay history stays exact."""
    def detach(value):
        # Private frozen prefix receipts are already recursively immutable.
        return thaw_json(value) if isinstance(value, (MappingProxyType, tuple)) else copy.deepcopy(value)
    result = []
    numeric = {'drill_work': ('inputEnergyJ', 'cuttingWorkJ', 'removedVolumeMm3'),
               'removal': ('cells', 'volumeMm3'), 'aspiration': ('fluid', 'debris'),
               'irrigation': ('volumeMm3',)}
    for entry in history:
        row = {k: ({name: detach(value) for name, value in v.items() if name != 'path'}
                   if k == 'action' else detach(v)) for k,v in entry.items() if k != 'events'}
        path = entry.get('action', {}).get('path')
        if path is not None:
            # Playback obtains actual poses from the canonical action archive.
            # The UI timeline needs operation/outcome, not every dense waypoint.
            row['recordedPathPoseCount'] = len(path)
            if path: row['recordedPathEndpoints'] = [detach(path[0]), detach(path[-1])]
        events, groups = [], {}
        for event in entry.get('events', []):
            kind = event.get('kind')
            if kind not in numeric:
                events.append(detach(event)); continue
            if kind not in groups:
                summary = {'kind': kind, 'summarySamples': 0}
                groups[kind] = summary; events.append(summary)
            summary = groups[kind]; summary['summarySamples'] += 1
            for key in numeric[kind]: summary[key] = summary.get(key, 0) + event.get(key, 0)
            if kind == 'drill_work':
                summary.setdefault('removedCells', []).extend(event.get('removedCells', []))
                summary['pendingCells'] = event.get('pendingCells', 0)
        row['events'] = events; result.append(row)
    return result


def cusa_progress_display(engine):
    """Display-only CUSA V3 progress of each pending cell, as a fraction of its removal threshold.

    The engine removes whole cells and keeps exact pending work in
    ``cusaV3.progressExact``. A renderer may use these fractions to draw a
    partly worked cell as partly occupied; removal, counts and picking stay
    with the engine. Returns None when no cell is pending.
    """
    from fractions import Fraction
    state = getattr(engine, 'state', None)
    if not isinstance(state, dict):
        return None
    # cusaV4, when declared, replaces V3 with the same per-cell progress layout.
    v4 = state.get('cusaV4')
    pending = ((v4 if v4 is not None else state.get('cusaV3')) or {}).get('progressExact') or {}
    if not pending:
        return None
    cells = sorted(int(key) for key in pending)
    volume = Fraction.from_float(float(engine.scene.voxel_mm3))
    if v4 is not None:
        from . import surgical_cusa_v4 as cusa_v4
        profile = cusa_v4.profile(engine)
        thresholds = []
        for cell in cells:
            rate = profile['relativeRate'].get(cusa_v4._kind(engine, profile, cell) or '', 0.)
            thresholds.append(volume / Fraction.from_float(float(rate)) if rate > 0 else None)
    else:
        resistance = None
        if 'gliomaMaterialsV1' in engine.scene.properties:
            from .surgical_glioma_materials import material_values
            resistance = material_values(engine, cells, 'referenceCapacityPerSolidVolume')
        thresholds = [volume if resistance is None else volume * Fraction.from_float(float(resistance[index]))
                      for index in range(len(cells))]
    fractions = []
    for cell, threshold in zip(cells, thresholds):
        value = 0. if threshold is None else float(Fraction(*pending[str(cell)]) / threshold)
        fractions.append(round(min(1., max(0., value)), 4))
    return {'schema': 'resectionlab.cusa-progress-display.v1', 'cells': cells, 'fraction': fractions,
            'model': 'cusaV4' if v4 is not None else 'cusaV3'}


def brain_shift_display(engine):
    """Resolved scenario geometry the renderer needs to evaluate the engine's analytic field per vertex.

    ``view()['brainShiftV1']`` already carries the declaration, opening frame
    and lattice samples; this adds the declared shifting region ids and the
    resolved cortical surface depth of the same cached field. Display only.
    """
    declared = engine.__dict__.get('_brain_shift')
    if declared is None:
        return None
    from .surgical_brain_shift import geometry
    geo = geometry(engine.scene, declared)
    shown = {'regionIds': list(declared['regionIds']), 'surfaceDepthMm': float(geo.surface),
             'cellMm': float(geo.cell_mm)}
    lattice = brain_shift_lattice(engine, geo)
    if lattice is not None:
        shown['lattice'] = lattice
    return shown


_SHIFT_LATTICES = {}


def brain_shift_lattice(engine, geo):
    """The engine's current displacement magnitude along its shift direction on every working cell of
    a box under the opening (taper toward rigid support and pull-back from obstacles included), as
    uint8 quanta of ``quantumVox`` voxels in C order. Cached per settling level. Display only."""
    from .surgical_brain_shift import active_map, _display_lattice_bounds
    shift = active_map(engine)
    if shift is None:
        return None
    use_reference = reference_paths.use_reference('view-shift-display-window')
    key = (id(geo), id(shift), float(shift.scale), use_reference)
    cached = _SHIFT_LATTICES.get(key)
    if cached is not None:
        return cached
    scene = engine.scene
    if use_reference or not hasattr(geo, 'display_lattice_bounds'):
        depth, lateral = geo._frame(scene.points(geo.cells))
        window = _display_lattice_bounds(geo, depth, lateral, geo.ijk, scene.shape)
    else:
        window = geo.display_lattice_bounds
    if window is None:
        return None
    low, high = window
    grid = np.stack(np.meshgrid(*(np.arange(a, b) for a, b in zip(low, high)), indexing='ij'), axis=-1).reshape(-1, 3)
    flat = np.ravel_multi_index(grid.T, scene.shape)
    # Continuous engine amplitude at every cell (CSF and pia included), with the pull-back of cells
    # that could not move their full distance.
    magnitude = geo.evaluate(grid) * shift.scale
    position = np.minimum(np.searchsorted(geo.cells, flat), len(geo.cells) - 1)
    domain = geo.cells[position] == flat
    magnitude[domain] *= shift.factor[position[domain]]
    unit = np.asarray(shift.unit_vox, float)
    length = float(np.linalg.norm(unit)) or 1.
    peak = float(magnitude.max()) * length
    quantum = max(peak / 255., 1e-6)
    data = np.clip(np.rint(magnitude * length / quantum), 0, 255).astype(np.uint8)
    result = {'schema': 'resectionlab.brain-shift-lattice.v1', 'low': low.tolist(), 'shape': (high - low).tolist(),
              'directionVox': (unit / length).tolist(), 'quantumVox': quantum,
              'magnitudeU8': base64.b64encode(data.tobytes()).decode('ascii'),
              'provenance': 'engine displacement (taper and pull-back included) before rounding to whole cells'}
    _SHIFT_LATTICES.clear()
    _SHIFT_LATTICES[key] = result
    return result


def injury_display(engine):
    """Contused and lacerated source cells of ``surgicalInjuryV1`` for drawing; counts stay with the engine."""
    state = getattr(engine, 'state', None)
    record = state.get('injuryV1') if isinstance(state, dict) else None
    if record is None:
        return None
    return {'schema': 'resectionlab.surgical-injury-display.v1', 'contused': sorted(map(int, record['contused'])),
            'lacerated': sorted(map(int, record['lacerated'])), 'vesselInjured': sorted(map(int, record['vesselInjured'])),
            'totalsMm3': copy.deepcopy(record['totalsMm3']), 'avulsions': len(record['avulsions']),
            'events': [{k: copy.deepcopy(v) for k, v in event.items() if k != 'cellIds'} for event in record['events'][-6:]],
            'eventCount': len(record['events'])}


SOURCE_VACANCY_SCHEMA = 'resectionlab.source-vacancy.v1'


def _surface_tissue_regions(scene):
    """Regions drawn as source surfaces that removal can expose: brain, tumour, vessels and the dura."""
    out = []
    for region in scene.regions:
        name, material = region['name'].lower(), region['material']
        if material in ('tumor', 'vessel', 'membrane', 'functional_region') or (
                material == 'soft_tissue' and not any(word in name for word in ('scalp', 'galea', 'subcutaneous', 'head tissue', 'skin'))):
            out.append(int(region['id']))
    return out


def encode_runs(vacant):
    """Run lengths of a flat boolean array, the first run occupied (it may be empty), as base64 LEB128."""
    flags = np.asarray(vacant, dtype=bool).ravel()
    if not flags.size:
        return ''
    edges = np.flatnonzero(flags[1:] != flags[:-1]) + 1
    bounds = np.concatenate(([0], edges, [flags.size]))
    runs = np.diff(bounds)
    if flags[0]:
        runs = np.concatenate(([0], runs))
    out = bytearray()
    for value in runs.tolist():
        while True:
            byte = value & 0x7f
            value >>= 7
            if value:
                out.append(byte | 0x80)
            else:
                out.append(byte)
                break
    return base64.b64encode(bytes(out)).decode('ascii')


def decode_runs(text, count):
    """Inverse of :func:`encode_runs` for a box of ``count`` cells."""
    data = base64.b64decode(text, validate=True)
    runs, value, shift = [], 0, 0
    for byte in data:
        value |= (byte & 0x7f) << shift
        shift += 7
        if not byte & 0x80:
            runs.append(value)
            value, shift = 0, 0
    if shift or sum(runs) != count:
        raise ValueError('vacancy runs do not cover the box')
    return np.repeat(np.arange(len(runs)) % 2 == 1, runs)


def source_vacancy_display(engine, view):
    """Publish exact current vacancy around removed surface tissue for source-surface clipping.

    The box covers every removed cell of a drawn tissue (brain, tumour, vessel, dura), padded by
    two cells and the declared brain shift. Vacancy is the engine's current occupancy (so tissue
    transported into the box stays solid), sent as alternating run lengths in C order. Any
    resection size is sent; payload grows with the number of runs, not the box volume. Display only.
    """
    removed = view.get('removed')
    if not engine._operative or not removed:
        return None
    scene = engine.scene
    tissue = _surface_tissue_regions(scene)
    if not tissue:
        return None
    indices = np.asarray(removed, dtype=np.int64)
    seeds = indices[np.isin(scene.labels.ravel()[indices], tissue)]
    if not len(seeds):
        return None
    points = np.column_stack(np.unravel_index(seeds, scene.shape))
    extent = np.asarray(scene.shape, dtype=np.int64)
    peak = float((view.get('brainShiftV1') or {}).get('currentPeakMm', 0.))
    padding = np.minimum(extent, 2 + np.ceil(peak * np.linalg.norm(scene.inverse[:3, :3], axis=1))).astype(np.int64)
    low = np.maximum(0, points.min(axis=0) - padding)
    high = np.minimum(extent, points.max(axis=0) + padding + 1)
    # Index only the box: the shifted occupancy is lazy and materialising the grid costs ~0.1 s.
    x, y, z = (np.arange(a, b, dtype=np.int64) for a, b in zip(low, high))
    flat = ((x[:, None, None] * extent[1] + y[None, :, None]) * extent[2] + z[None, None, :]).ravel()
    vacant = np.asarray(engine.occupancy()[flat]) == 0
    return {'schema': SOURCE_VACANCY_SCHEMA, 'sceneId': scene.identity, 'stateId': view['stateId'],
            'low': low.tolist(), 'shape': (high - low).tolist(), 'vacantRunsLE128': encode_runs(vacant)}


def navigation_tip_display(engine, view):
    """The engine tissue under the navigation pointer tip at its latest reading (or UNKNOWN).

    The tip touches what the operator sees through the microscope; the screen's image label is the
    preoperative image at the reported (registered, unshifted) position and is kept separate."""
    record = engine.state.get('navigationV1') if isinstance(getattr(engine, 'state', None), dict) else None
    readings = (record or {}).get('readings') or []
    if not readings:
        return None
    tissue = readings[-1].get('tissueUnderTip')
    return {'schema': 'resectionlab.navigation-tip.v1', 'stateId': view.get('stateId'), 'reading': len(readings),
            'tissue': None if not tissue else {'name': tissue['name'], 'material': tissue['material']},
            'provenance': 'engine tissue within the pointer tip reach at the reading; none is UNKNOWN'}


def field_blood_fraction_display(view):
    """Whole-case blood share of the field fluid ledger (deposited blood over all fluid added).

    A uniform-mixture estimate with its provenance, never a per-cell composition; display only."""
    metrics = view.get('metrics') or {}
    added, blood = metrics.get('fluidAddedMm3'), metrics.get('depositedBloodMm3')
    if not isinstance(added, (int, float)) or not isinstance(blood, (int, float)) or added <= 0:
        return None
    return {'schema': 'resectionlab.field-blood-fraction.v1', 'stateId': view.get('stateId'),
            'fraction': float(min(1., max(0., blood / added))), 'depositedBloodMm3': float(blood), 'fluidAddedMm3': float(added),
            'fluidPresentMm3': metrics.get('fluidPresentMm3'),
            'provenance': 'fluid ledger: deposited blood over all fluid added this case; assumes the pool is uniformly mixed'}


def stepping_display(engine):
    """The declared stepping law of this state, or None for the legacy revision-1 reference law."""
    from . import surgical_world_clock as world_clock
    declared = engine.state.get(world_clock.FIELD)
    if not declared:
        return None  # The legacy law; the desktop labels its absence as revision 1.
    return {'schema': 'resectionlab.stepping-model.v1', 'revision': declared['revision'],
            'worldClockHz': declared['rateHz'], 'worldTicks': declared['ticks'],
            'label': f"Stepping revision {declared['revision']} · world clock {declared['rateHz']} Hz"}


def _stepping_declaration(args):
    """The ``configure`` action a new practice episode records first, or None for the legacy law."""
    from . import surgical_world_clock as world_clock
    revision, rate = args.get('steppingRevision'), args.get('worldClockHz')
    if revision is None:
        if rate is not None:
            raise ValueError('A world-clock rate requires steppingRevision 2 or 3')
        return None
    if type(revision) is not int or revision not in world_clock.REVISIONS:
        raise ValueError('INVALID_STEPPING_REVISION')
    if rate is not None and (type(rate) is not int or not 1 <= rate <= 1000):
        raise ValueError('INVALID_WORLD_RATE')
    return {'slot': 'left', 'operation': 'configure', 'steppingRevision': revision,
            **({'worldClockHz': rate} if rate is not None else {})}


def _removal_field_declaration(args, stepping):
    """The ``configure`` action that declares the sub-cell removal field (removalFieldV1), or None.

    ``removalField`` is ``true`` (the default declaration) or a declaration (surgical_removal_field.validate).
    Only a stepping-revision-2 episode may declare it: a legacy (revision 1) episode never switches model.
    """
    value = args.get('removalField')
    if value is None or value is False:
        return None
    if stepping is None:
        raise ValueError('REMOVAL_FIELD_REQUIRES_STEPPING_REVISION_2')
    from . import surgical_removal_field as removal_field
    if value is True:
        value = removal_field.default_declaration()
    elif not isinstance(value, dict):
        raise ValueError('REMOVAL_FIELD_DECLARATION_INVALID')
    return {'slot': 'left', 'operation': 'configure', 'removalField': copy.deepcopy(value)}


def _fluid_law_declaration(args, stepping):
    """The ``configure`` action that declares a hydrostatic fluid law, or None.

    ``fluidLawRevision`` is ``2``, ``3``, ``4``, ``5`` or absent. Only a stepping-revision-2 episode may declare it (the law also needs a
    patient position, checked by the engine): a legacy episode never switches law.
    """
    value = args.get('fluidLawRevision')
    boundary = args.get('fluidBoundaryRevision')
    if 'fluidBoundaryRevision' in args and (value != 5 or type(boundary) is not int or boundary != 2):
        raise ValueError('INVALID_FLUID_BOUNDARY_REVISION')
    if value is None:
        return None
    if type(value) is not int or value not in (2, 3, 4, 5):
        raise ValueError('INVALID_FLUID_LAW_REVISION')
    if stepping is None:
        raise ValueError('FLUID_LAW_2_REQUIRES_STEPPING_REVISION_2')
    declaration = {'slot': 'left', 'operation': 'configure', 'fluidLawRevision': value}
    if boundary is not None:
        declaration['fluidBoundaryRevision'] = boundary
    return declaration


def fluid_law_display(engine):
    """The declared fluid law of this state (fluidLawModelV1), or None under the legacy law."""
    from . import surgical_fluid_hydrostatic as hydrostatic
    if type(getattr(engine, 'state', None)) is not dict or not hydrostatic.enabled(engine):
        return None
    version = hydrostatic.descriptor(engine)['revision']
    finite = hydrostatic.finite_boundary(engine.state)
    law = ('open-space container with finite unknown-space outlets' if finite else
           'open-space container with explicit outlets' if version == 5 else
           'open-space container' if version == 4 else
           'local hydrostatic transport' if version == hydrostatic.TRANSIENT_REVISION else 'hydrostatic bodies')
    return {'schema': 'resectionlab.fluid-law-model.v1', 'revision': version,
            **({'boundaryRevision': 2} if finite else {}),
            'label': f"Fluid law {version} · {law}"}


def removal_field_display(engine):
    """The declared removal model of this state (removalFieldV1), or None for whole-cell removal."""
    from . import surgical_removal_field as removal_field
    field = removal_field.state(engine) if type(getattr(engine, 'state', None)) is dict else None
    if field is None:
        return None
    n = field['declaration']['subSamplesPerAxis']
    return {'schema': 'resectionlab.removal-model.v1', 'model': removal_field.PROPERTY, 'revision': field['revision'],
            'subSamplesPerAxis': n, 'fragmentationMarginMm': field['declaration']['fragmentationMarginMm'],
            'label': f"Removal field · {n}×{n}×{n} sub-samples per cell"}


def _upgrade_declaration(engine, declaration):
    """The declaration a resumed saved state records: a revision-2 to revision-3 upgrade carries no rate (the clock
    keeps its own); every other declaration unchanged. Returns a new dict, never the caller's modified."""
    from . import surgical_world_clock as world_clock
    held = engine.state.get(world_clock.FIELD)
    if (declaration is None or 'steppingRevision' not in declaration or not held
            or held['revision'] != world_clock.REVISION or declaration['steppingRevision'] != world_clock.REVISION_3):
        return declaration
    return {k: v for k, v in declaration.items() if k != 'worldClockHz'}


def _already_declared(engine, declaration):
    """Whether a resumed saved state already carries this model declaration (True), or none of it (False).

    A state that carries the same model under a different declaration raises: the request would switch law.
    """
    from . import surgical_fluid_hydrostatic as hydrostatic
    from . import surgical_removal_field as removal_field
    from . import surgical_world_clock as world_clock
    if 'steppingRevision' in declaration:
        held = engine.state.get(world_clock.FIELD)
        if not held:
            return False
        if (held['revision'] == world_clock.REVISION and declaration['steppingRevision'] == world_clock.REVISION_3
                and declaration.get('worldClockHz', held['rateHz']) == held['rateHz']):
            # An explicit recorded upgrade of a saved revision-2 state to revision 3 at its own rate: declared as the
            # child's first action (without a rate, ``_upgrade_declaration``); the engine refuses it unless both
            # instruments are withdrawn.
            return False
        if held['revision'] != declaration['steppingRevision'] or held['rateHz'] != declaration.get('worldClockHz', world_clock.RATE_HZ):
            raise ValueError(f"SAVED_STATE_LAW_DIFFERS: the saved state already declares stepping revision {held['revision']}"
                             f" at {held['rateHz']} Hz")
        return True
    if 'removalField' in declaration:
        held = removal_field.state(engine)
        if held is None:
            return False
        if held['declaration'] != removal_field.validate(declaration['removalField'], engine.scene.spacing):
            raise ValueError('SAVED_STATE_LAW_DIFFERS: the saved state already declares a different removal field')
        return True
    if 'fluidLawRevision' in declaration:
        if not hydrostatic.enabled(engine):
            return False
        revision = hydrostatic.descriptor(engine)['revision']
        if revision != declaration['fluidLawRevision']:
            raise ValueError(f'SAVED_STATE_LAW_DIFFERS: the saved state already declares fluid law revision {revision}')
        if 'fluidBoundaryRevision' in declaration:
            held = engine.state[hydrostatic.FIELD]
            if held.get('boundaryRevision') == 1 and not held['ledgerV4']['out']['unknownSpaceQ']:
                return False  # A recorded configure may enable the finite boundary before the first export.
            if held.get('boundaryRevision') != declaration['fluidBoundaryRevision']:
                raise ValueError('SAVED_STATE_LAW_DIFFERS: the saved state declares a different fluid boundary')
        return True
    return False


def _resume_saved_engine(raw, scene_builder, resolve_branch_scene, check):
    """An engine at the saved branch endpoint, built from its embedded checkpoint state with no replay.

    Built as a verified-cache restore builds it (same scene, protection and stage contracts), but the
    state is only checked against its own recorded identity: it is NOT replay-verified.
    """
    record = thaw_json(raw)
    branch_id = record['branchId']
    snapshot = record['branches'][branch_id]
    saved = snapshot.get('checkpoint')
    count = len(snapshot['actions'])
    if (not isinstance(saved, dict) or saved.get('position') != count or saved.get('stateId') != snapshot['stateId']
            or record.get('position') != count or not isinstance(saved.get('state'), dict)):
        raise ValueError('SAVED_STATE_UNAVAILABLE: the saved branch has no embedded checkpoint state at its endpoint')
    base_scene = scene_builder(record['mapping'])
    scene = (resolve_branch_scene(base_scene, record, branch_id)
             if record.get('cranialPlanningRoots') is not None else base_scene)
    if snapshot.get('sceneId') != scene.identity or snapshot.get('schema') != ENGINE_SCHEMA:
        raise ValueError('SAVED_STATE_UNAVAILABLE: the saved scene or engine version differs')
    options = {}
    if 'protectionContract' in snapshot:
        from .surgical_rl_protection import restore_protection_contract
        protection, config = restore_protection_contract(scene, snapshot['protectionContract'])
        options = {'protection': protection, 'guard_config': config}
    if 'cranialStagesContract' in snapshot:
        options['cranial_stages'] = snapshot['cranialStagesContract']
    if check is not None:
        check()
    engine = SurgicalEngine(scene, **options)
    engine.state = saved.pop('state')
    engine.actions = snapshot['actions']
    engine.history = []
    engine._legacy_guard_partial_actions = frozenset(snapshot.get('legacyGuardPartialActions', ()))
    if engine.state_id != saved['stateId']:
        raise ValueError('SAVED_STATE_IDENTITY_DIFFERS: the embedded state does not hash to its recorded id')
    snapshot['checkpoint'] = {**saved, 'state': None}
    return engine, record, base_scene


def _with_display_fields(engine, view, carried=frozenset(), reuse=None):
    """Add the display fields; a field named in ``carried`` is the live client's unchanged value.

    ``reuse`` holds the live client's values of display fields whose inputs did not change
    (surgical_view_delta.DISPLAY_DEPENDS); they are rebuilt from those values with this view's state id.
    """
    stepping = stepping_display(engine)
    if stepping is not None:
        view['steppingModelV1'] = stepping
    removal = removal_field_display(engine)
    if removal is not None:
        view['removalModelV1'] = removal
    fluid_law = fluid_law_display(engine)
    if fluid_law is not None:
        view['fluidLawModelV1'] = fluid_law
    progress = cusa_progress_display(engine)
    if progress is not None:
        view['cusaProgressV1'] = progress
    shift = brain_shift_display(engine)
    if shift is not None and isinstance(view.get('brainShiftV1'), dict) and 'brainShiftV1' not in carried:
        view['brainShiftV1'] = {**view['brainShiftV1'], 'display': shift}
    injured = injury_display(engine)
    if injured is not None:
        view['surgicalInjuryV1'] = injured
    held = (reuse or {}).get('sourceVacancyV1')
    vacancy = ({**held, 'stateId': view['stateId']} if type(held) is dict and engine._operative and view.get('removed')
               else source_vacancy_display(engine, view))
    if vacancy is not None:
        view['sourceVacancyV1'] = vacancy
    tip = navigation_tip_display(engine, view)
    if tip is not None:
        view['navigationTipV1'] = tip
    blood = field_blood_fraction_display(view)
    if blood is not None:
        view['fieldBloodFractionV1'] = blood
    return view


def _live_reply(session, result, delta, base, *, identity, record, engine, case, indexed):
    """Stamp a practice reply with its live view token and make it the session's base (surgical_view_delta)."""
    if not indexed or result.get('readOnly') or case is None:
        view_delta.forget(session)
        return
    timeline = record['timeline'][record['branchId']]
    observations = engine.state.get('observations') if type(engine.state) is dict else None
    observations = list(observations) if type(observations) is list else None
    if delta is None:
        held = {name: value for name, value in result['view'].items() if name not in ('history', 'observations')}
        top = {name: result[name] for name in view_delta.TOP_DEPENDS if name in result}
    else:
        held = delta['held']
        top = {name: result[name] if name in result else base.top[name]
               for name in view_delta.TOP_DEPENDS if name in result or name in base.top}
        carried = sorted(name for name in delta['carry'] if name not in result)
        if 'timeline' not in result:
            carried.append('timeline')
        result['viewDelta'] = {'schema': view_delta.SCHEMA, 'base': base.token, 'changed': delta['changed'],
                               'removed': delta['removed'], 'ledgers': delta['ledgers'], 'carried': carried,
                               **{name: delta[name] for name in ('timeline', 'removedCells', 'patches',
                                                                  'removalFieldV1Changed', 'pialPositionRanges') if name in delta}}
    view_delta.remember(session, result, identity=identity, episode=record['branchId'], engine=engine, case=case,
                        held_view=held, observations=observations, timeline=timeline, position=record['position'],
                        top=top, keys=delta.get('memo') if delta is not None else None)


class QuietStep:
    """A committed live-loop quantum whose reply is built only if the loop shows it (surgical_live_loop).

    The step, its record row, the deferred archive commit and the sole-writer identity are already done; only the
    view, the delta against the client's base and the reply are left. ``reply`` may run only while this quantum's
    engine is still the cached endpoint (before the next quantum), and builds exactly the reply the ordinary step
    path would have built for the same base.
    """
    __slots__ = ('session', 'args', 'identity', 'record', 'engine', 'entry', 'outcome', 'assemble', 'complete')

    def __init__(self, session, args, identity, record, engine, entry, outcome, assemble, complete=None):
        self.session, self.args, self.identity, self.record = session, args, identity, record
        self.engine, self.entry, self.outcome, self.assemble = engine, entry, outcome, assemble
        # A live transaction's quantum defers its outcome's metrics (live_transaction_step); this adds them.
        self.complete = complete

    @property
    def state_id(self):
        return self.outcome['stateId']

    def reply(self, view_base, *, stream=False):
        """The reply for the client's base ``view_base``. ``stream`` (surgical_state_stream): the binary FIELD
        frame carries it, so its JSON display budget is not proved here (the frame has its own byte limit)."""
        from .desktop_bridge import _require_json_budget
        cached = getattr(self.session, 'surgical_sessions', {}).get(self.identity)
        if (cached is None or cached[1] is not self.engine or self.record['position'] != len(self.engine.actions)
                or self.session.__dict__.get('surgical_step_identity', (None, None))[1] is not self.engine):
            raise ValueError('LIVE_LOOP_STALE: the cached engine moved past this quantum before its reply')
        args = {**self.args, 'viewBase': view_base}
        base = view_delta.base_for(self.session, args, self.identity, self.record['branchId'], self.engine,
                                   self.entry.case)
        # Deferred views run after dispatch's action scope exits. Apply the same
        # metadata proof across their builders and recheck before publishing.
        from .surgical_scene import metadata_scope
        with metadata_scope():
            result, live_delta = self.assemble(base)
        _live_reply(self.session, result, live_delta, base, identity=self.identity, record=self.record,
                    engine=self.engine, case=self.entry.case, indexed=True)
        if not stream:
            _require_json_budget(result, RESULT_BYTES, 'SURGICAL_RESULT_LIMIT',
                                 'Practice response exceeds the display budget', _builtin_fast=True)
        return result


def _quiet_step(session, args, identity, record, engine, entry, outcome, assemble):
    return QuietStep(session, args, identity, record, engine, entry, outcome, assemble)


# --- live transaction: a live loop's quanta without the per-request admission ----------------------------------
_TRANSACTION_EXCLUDED_RECORD = ('fullCase', 'sequentialEpisodes', 'preparationComparisons', 'preparationApplications',
                                'taskAdmission', 'planningEvidence')


class LiveTransaction:
    """The admission of one live loop's quanta (surgical_live_loop), proved once and checked by identity.

    A live loop's quantum used to be a full bridge request (``dispatch``): argument and key checks, the archive
    and episode admission, the reviewed task domain, a fork of the cached engine, the step, the record update and
    the deferred commit. Within one loop nothing but its quanta writes the session, so after the first quantum
    has passed the ordinary request, each later quantum needs only proof that the session is still exactly what
    that request admitted: the same case entry and frozen archive, the cached engine the last quantum committed,
    with its sole-writer state id, its record and the pending commit (``step``). Anything else, or an action the
    transaction does not cover, returns None and the loop takes the ordinary request.
    """
    __slots__ = ('identity', 'episode', 'entry', 'artifacts')

    def __init__(self, identity, episode, entry, artifacts):
        self.identity, self.episode, self.entry, self.artifacts = identity, episode, entry, artifacts

    @classmethod
    def admit(cls, session, identity, episode):
        """A transaction for the episode the last (ordinary, quiet) quantum committed, or None."""
        if (reference_paths.use_reference('live-transaction') or session.__dict__.get('surgical_live_grip') is not None
                or session.__dict__.get('surgical_live_quiet') is not True
                or not getattr(session, 'surgical_defer_practice_commit', True)):
            return None
        entry = getattr(session, 'cases', {}).get(identity)
        cached = getattr(session, 'surgical_sessions', {}).get(identity)
        if entry is None or cached is None or len(cached) < 5 or cached[3] is not entry.artifacts:
            return None
        artifacts = entry.artifacts
        raw = artifacts.get(ARTIFACT)
        record = cached[2]
        if ('nativeStudyReplay' in artifacts or not raw or 'practiceEpisodes' not in raw or raw['branchId'] != episode
                or raw['position'] != len(raw['branches'][raw['branchId']]['actions'])
                or record.get('branchId') != episode or any(record.get(key) for key in _TRANSACTION_EXCLUDED_RECORD)):
            return None
        from .surgical_task_domain import reviewed_domain
        engine = cached[1]
        if (type(engine) is not SurgicalEngine or reviewed_domain(engine.scene) is not None
                or 'planarBladeManeuverV1' in engine.scene.properties):
            return None
        return cls(identity, episode, entry, artifacts)

    def current(self, session, expected_state_id):
        """``(engine, record, base_scene)`` when the session is exactly what the last quantum left, else None."""
        identity = self.identity
        cached = getattr(session, 'surgical_sessions', {}).get(identity)
        known = session.__dict__.get('surgical_step_identity')
        prefix = getattr(session, 'surgical_prefix_session', None)
        if (cached is None or len(cached) < 5 or getattr(session, 'cases', {}).get(identity) is not self.entry
                or self.entry.artifacts is not self.artifacts or cached[3] is not self.artifacts
                or known is None or known[0] != identity or known[1] is not cached[1] or known[2] != expected_state_id
                or session.__dict__.get('surgical_pending_commit') != identity
                or session.__dict__.get('surgical_live_quiet') is not True
                or session.__dict__.get('surgical_live_grip') is not None
                or (prefix and prefix[0] is self.entry)):
            return None
        engine, record = cached[1], cached[2]
        if (type(engine) is not SurgicalEngine or record.get('branchId') != self.episode
                or record['position'] != len(engine.actions) or any(record.get(key) for key in _TRANSACTION_EXCLUDED_RECORD)
                or any(key in engine.__dict__ for key in ('_resident', '_verified_writer', '_provisional'))
                or not isinstance(record['branches'].get(self.episode), dict)
                or not record['branches'][self.episode].get('pendingCommit')):
            return None
        return engine, record, cached[4]


def live_transaction_step(session, transaction, args, request):
    """One live quantum through ``transaction``: the ordinary quiet step's result, or None to take the request.

    ``args`` are the quantum's step arguments (surgical_live_loop). The engine step, the record update, the
    deferred commit and the reply builder are the ordinary path's (``_dispatch``, ``_assembler``); the step runs
    on the cached engine with ``step_detached`` (one state copy, not two), and the accepted outcome's metrics are
    computed when its reply is built or the loop ends (``QuietStep.complete``). A refusal returns None before
    anything is committed, so the ordinary request answers it in full exactly as before.
    """
    action = args.get('action')
    if (not isinstance(action, dict) or action.get('operation') not in ('move', 'apply') or 'guidedCueToken' in args
            or args.get('expectedEpisodeId') != transaction.episode):
        return None
    current = transaction.current(session, args.get('expectedStateId'))
    if current is None:
        return None
    prior_engine, prior, base_scene = current
    identity, entry = transaction.identity, transaction.entry
    request.check()
    stepped = prior_engine.step_detached(action, check=request.check, before_state_id=args['expectedStateId'])
    if stepped is NotImplemented:
        return None
    engine, outcome = stepped
    if engine is None or outcome['status'] == 'rejected' or not isinstance(outcome.get('stateId'), str):
        return None
    record = {**prior, 'branches': dict(prior['branches']), 'timeline': dict(prior['timeline'])}
    branch = record['branchId']
    record['branches'][branch] = _pending_branch(engine, outcome['stateId'])
    record['position'] = len(engine.actions)
    prior_timeline = record.get('timeline', {}).get(branch)
    if type(prior_timeline) is list and engine.history and len(prior_timeline) == len(engine.history) - 1:
        record['timeline'][branch] = [*prior_timeline, _detached(engine.history[-1])]
    else:
        record.setdefault('timeline', {})[branch] = _detached(engine.history)
    verified = outcome['stateId']

    def complete():
        # step's outcome: its metrics are those of the committed state, in step's key order, in place.
        if 'metrics' not in outcome:
            missing = object()
            passive = outcome.pop('passiveContact', missing)
            outcome['metrics'] = engine.metrics()
            if passive is not missing:
                outcome['passiveContact'] = passive

    def assemble(live_base):
        complete()
        return _assembler(session, args, identity, record, engine, outcome, artifacts=transaction.artifacts,
                          command='step', entry=entry, full_case=False, indexed_practice=True, open_report=getattr(
                              session, 'surgical_open_reports', {}).get(identity), practice_child=True,
                          stepped_metrics=outcome['metrics'], study_replay=None, unchanged_tool=False,
                          verified_display_state_id=verified)(live_base)

    request.begin_commit()
    if '_wall_transition' in engine.__dict__:
        from .surgical_material_boundary import accept_wall_transition
        accept_wall_transition(prior_engine, engine, detached=True)
    cache = session.surgical_sessions
    cache[identity] = (None, engine, record, entry.artifacts, base_scene)
    session.surgical_sessions = dict(list(cache.items())[-4:])
    session.surgical_pending_commit = identity
    session.surgical_step_identity = (identity, engine, outcome['stateId'])
    return QuietStep(session, args, identity, record, engine, entry, outcome, assemble, complete)


# --- persistent episode (stepping revision 3): one writer, commits at boundaries --------------------------------
def _view_only_opening(artifacts):
    """A failed full-profile approach admits inspection, including after save/reopen."""
    access = artifacts.get('preparedCusaAccess')
    if isinstance(access, (dict, MappingProxyType)) and access.get('cusaAccess') == 'view-only':
        return str(access.get('cusaAccessReason') or 'No clear path for the full CUSA profile was found.')
    return None


def episode_admit(session, identity, episode, expected_state_id):
    """The cached engine of an editable revision-3 practice endpoint for a persistent episode (surgical_live_loop).

    The same ownership as a live loop's first quantum: the exact indexed practice episode at its endpoint, with the
    state id the bridge last returned. Returns ``(engine, record)``; the episode works on a fork and installs each
    committed state with ``episode_commit``, so the cached engine is never an uncommitted tick.

    A live verified-cache capture following the cached engine (``surgical_verified_cache``: a warm open or a canonical
    replay with ``continue_capture``) stays with the committed engines: the episode's own fork carries none, and
    ``episode_commit`` moves it to each installed state and captures that state, so the ``saveCase`` of an episode
    publishes the saved checkpoint as a warm entry by the existing ``publish_saved_checkpoint``.
    """
    from . import surgical_world_clock as world_clock
    entry = getattr(session, 'cases', {}).get(identity)
    cached = getattr(session, 'surgical_sessions', {}).get(identity)
    if entry is None or cached is None or len(cached) < 4 or cached[3] is not entry.artifacts:
        raise ValueError('EPISODE_STALE: the episode is not open')
    engine, record = cached[1], cached[2]
    known = session.__dict__.get('surgical_step_identity')
    current = known[2] if known is not None and known[0] == identity and known[1] is engine else engine.state_id
    if expected_state_id != current:
        raise ValueError('SURGICAL_STATE_STALE: The scene changed. Refresh before applying this action.')
    if (record.get('branchId') != episode or episode not in record.get('practiceEpisodes', {})
            or record['position'] != len(engine.actions)
            or record['position'] != len(record['branches'][episode]['actions'])):
        raise ValueError('EPISODE_STALE: a persistent episode runs on the exact editable practice endpoint')
    if _view_only_opening(entry.artifacts):
        raise ValueError('PREPARED_FIELD_VIEW_ONLY: choose a different approach in Plan.')
    if 'nativeStudyReplay' in entry.artifacts or any(record.get(key) for key in _TRANSACTION_EXCLUDED_RECORD):
        raise ValueError('EPISODE_UNAVAILABLE: this record admits replay or planning only')
    if type(engine) is not SurgicalEngine or '_resident' in engine.__dict__:
        raise ValueError('EPISODE_UNAVAILABLE: a persistent episode needs an ordinary editable engine')
    if not world_clock.revision_3(engine):
        raise ValueError('EPISODE_LOOP_REQUIRES_STEPPING_REVISION_3')
    view_delta.forget(session)
    return engine, record


def episode_commit(session, identity, episode, engine, state_id):
    """Install the committed state ``engine`` (a detached fork the episode no longer edits) as the episode's endpoint.

    The record row, the deferred archive commit and the sole-writer identity are those of a live transaction's
    quantum (``live_transaction_step``); a save or any other request flushes it (``flush_pending_commit``).
    The live verified-cache capture of the prior endpoint, if any, moves to ``engine`` and captures its committed
    transition (the writer's own lineage check: ``stateBefore`` must be a captured state).
    """
    entry = session.cases[identity]
    cached = session.surgical_sessions[identity]
    prior = cached[2]
    if prior.get('branchId') != episode:
        raise ValueError('EPISODE_STALE: the selected episode changed under the persistent episode')
    writer = cached[1].__dict__.pop('_verified_writer', None)
    engine.__dict__.pop('_verified_writer', None)
    if writer is not None:
        engine.__dict__['_verified_writer'] = writer
        writer.after_step(engine)
    record = {**prior, 'branches': dict(prior['branches']), 'timeline': dict(prior.get('timeline', {}))}
    record['branches'][episode] = _pending_branch(engine, state_id)
    record['position'] = len(engine.actions)
    prior_timeline = record['timeline'].get(episode)
    if type(prior_timeline) is list and len(prior_timeline) < len(engine.history):
        record['timeline'][episode] = [*prior_timeline, *_detached(engine.history[len(prior_timeline):])]
    else:
        record['timeline'][episode] = _detached(engine.history)
    cache = session.surgical_sessions
    cache[identity] = (cached[0], engine, record, entry.artifacts, *cached[4:])
    session.surgical_pending_commit = identity
    session.surgical_step_identity = (identity, engine, state_id)
    return record


def display_receipt(entry):
    """Row-local prefix display projection; canonical receipt stays complete."""
    return display_timeline((entry,))[0]


def _practice_timeline(history, position=None, start=0):
    """Index every recorded boundary. Include the complete receipt at the requested cursor.

    This display index is rebuilt from the selected authoritative branch on each request.
    An earlier action's events and waypoints are available by seeking to its boundary.
    Preserve exterior placement poses for the desktop's checked withdrawal command.
    ``start`` returns only the rows of boundaries after it (a live view delta's tail).
    """
    rows = []
    for boundary, receipt in enumerate(history[start:] if start else history, start + 1):
        if boundary == position:
            rows.append(receipt)
            continue
        action = receipt['action']
        path = action.get('path')
        indexed_action = {name: value for name, value in action.items() if name != 'path'}
        row = {name: receipt[name] for name in ('stateBefore', 'stateAfter', 'status', 'reason',
               'completedFraction', 'elapsedSeconds') if name in receipt}
        if path is not None:
            row['recordedPathPoseCount'] = len(path)
            if action['operation'] == 'place' and len(path) == 1:
                indexed_action['path'] = path
        row.update(action=indexed_action, events=[], recordedEventCount=len(receipt['events']),
                   receiptDetail='index')
        rows.append(row)
    # Frame admissions hold recursively frozen receipts; thaw only the selected fields.
    if isinstance(history, tuple):
        return [thaw_json(row) for row in rows]
    return _detached(rows)


def _frame_admission(session, frames, engine, snapshot, history, replay_cache,
                     identity, branch_id, check, *, indexed_practice=False):
    """Private immutable playback input for one admitted branch generation."""
    admissions = getattr(session, 'surgical_frame_admissions', {})
    key = (identity, branch_id)
    item = admissions.get(key)
    # Both references belong to the canonical private session record, never
    # request JSON. Workspace replacement and cursor reconstruction replace
    # those objects and require a new admission.
    if (item is None or item[0] is not snapshot or item[1] is not history or item[2] is not engine.scene
            or item[7] != indexed_practice):
        token = frames.admit(engine, snapshot, replay_cache, verified_history=history, check=check)
        shown = (_practice_timeline(token.history) if indexed_practice else display_timeline(thaw_json(token.history)))
        serial = getattr(session, 'surgical_frame_serial', 0) + 1
        session.surgical_frame_serial = serial
        stream_token = token.snapshot_hash + '/' + token.history_hash + '/' + str(serial)
        item = (snapshot, history, engine.scene, token, shown, stream_token, engine, indexed_practice)
        admissions.pop(key, None)
        admissions[key] = item
        session.surgical_frame_admissions = dict(list(admissions.items())[-4:])
    return item[3], item[4], item[5]


def _cranial_generated_control(case):
    from .surgical_patient_role import patient_role_evidence
    data = case.metadata.get('data_case', {})
    return (data.get('role') is None and data.get('split') is None and not data.get('family_id') and
        patient_role_evidence(case).get('status') == 'generated_control')


def _cranial_critical_blockers(record, root_ids=None):
    """Acquired-source floor, matching the declared patient task guard review."""
    blockers = []
    for row in record.get('cranialPlanningRoots', {}).get('roots', []):
        if root_ids is not None and row['id'] not in root_ids:
            continue
        guard = row['sourceSnapshot'].get('protectionContract') or {}
        annotations = {a['structureId']: a for a in guard.get('annotations', [])}
        for structure in sorted({'brainstem', 'cerebellum', *guard.get('required', [])}):
            annotation = annotations.get(structure)
            if annotation is None or not annotation.get('cells'):
                code = 'MISSING_CRITICAL_ANNOTATIONS'
            elif annotation.get('reviewStatus') not in ('reviewed', 'engineering-reviewed'):
                code = 'CRITICAL_ANNOTATION_REVIEW_REQUIRED'
            else:
                continue
            blockers.append({'rootId': row['id'], 'structureId': structure, 'code': code,
                'message': f"Opening {row['id']} requires nonempty reviewed {structure} source evidence."})
    return blockers


def _cranial_context_availability(case, record, available):
    """Apply the critical-anatomy evidence floor to every source; label, never refuse, by class."""
    if available is None:
        return available
    result = copy.deepcopy(available)
    result['sourceClass'] = 'generated-control' if _cranial_generated_control(case) else 'patient-or-unverified'
    blockers = _cranial_critical_blockers(record)
    for row in result.get('roots', []):
        failed = [b for b in blockers if b['rootId'] == row['rootId']]
        if failed:
            row['available'] = False
            row.setdefault('blockers', []).extend(failed)
    if blockers:
        result['available'] = result['available'] and any(r['available'] for r in result.get('roots', []))
        result.setdefault('blockers', []).extend(blockers)
    return result


def _cranial_source_role(session, case):
    """Return the recorded source role as a provenance label; it never authorizes or refuses.

    App-owned role evidence still decides whether TRAIN or DEVELOPMENT is
    verified. A role that cannot be verified is reported as recorded, with an
    ``-UNVERIFIED`` suffix, rather than raising.
    """
    from .surgical_patient_role import patient_role_evidence
    data = case.metadata.get('data_case', {})
    role = data.get('role')
    split = data.get('split')
    evidence = patient_role_evidence(case, getattr(session, 'surgical_patient_role_root', None))
    if (evidence.get('status') == 'generated_control' and role is None and
            split is None and not data.get('family_id')):
        return 'GENERATED_CONTROL'
    if role not in (None, 'TRAIN', 'DEVELOPMENT') or (split is not None and split != role):
        return f'{role or split}-UNVERIFIED'
    if role == 'TRAIN':
        return 'TRAIN' if evidence.get('status') == 'verified_train_source' else 'TRAIN-UNVERIFIED'
    from .surgical_source_roles import development_role
    try:
        development_role(thaw_json(case.metadata.get('surgical_adapter', {})), declarations_root=getattr(
            session, 'surgical_development_declarations_root',
            Path(__file__).resolve().parents[2]/'testcases/downloaded-datasets'))
    except ValueError:
        return f'{role}-UNVERIFIED' if role else 'UNVERIFIED'
    return 'DEVELOPMENT'


def _pending_branch(engine, state_id):
    """The branch record of an uncommitted interactive step: its actions and identity, no state snapshot."""
    return {'schema': ENGINE_SCHEMA, 'sceneId': engine.scene.identity, 'actions': list(engine.actions),
            'stateId': state_id, 'pendingCommit': True}


def flush_pending_commit(session):
    """Write the deferred snapshot of the last interactive practice step into the case archive.

    Practice steps answer with the new view first; the full engine snapshot and the frozen archive are
    written here, before any request other than another step or preview of the same episode
    (desktop_bridge.BridgeSession.execute calls this first). Saving, seeking and reopening read the archive.
    """
    identity = session.__dict__.pop('surgical_pending_commit', None)
    if identity is None:
        return False
    cached = getattr(session, 'surgical_sessions', {}).get(identity)
    entry = getattr(session, 'cases', {}).get(identity)
    if cached is None or entry is None or len(cached) < 4 or cached[3] is not entry.artifacts:
        return False
    engine, record = cached[1], cached[2]
    branch = record['branches'].get(record['branchId'])
    if not isinstance(branch, dict) or not branch.get('pendingCommit'):
        return False
    snapshot = engine.snapshot()
    if snapshot['stateId'] != branch['stateId'] or len(snapshot['actions']) != len(branch['actions']):
        raise ValueError('PRACTICE_COMMIT_DIFFERS: the cached engine moved past its displayed step')
    record['branches'][record['branchId']] = snapshot
    compact = {k: v for k, v in record.items() if k != 'timeline'}
    entry.artifacts = MappingProxyType({**dict(entry.artifacts), ARTIFACT: freeze_json(compact)})
    session.surgical_sessions[identity] = (cached[0], engine, record, entry.artifacts, *cached[4:])
    return True


class PracticeResetRefused(ValueError):
    """A refusal of ``resetPractice``: ``code`` names it on the wire, the message starts with it."""

    def __init__(self, code, message):
        super().__init__(f'{code}: {message}')
        self.code = code


class PracticeBaseline:
    """The retained start of a practice episode: what ``resumeSavedState`` with ``retainBaseline`` installed.

    ``engine`` is a private fork of the committed endpoint (never ticked, viewed or exposed); the ``record`` is the
    practice child's own record without its (large, rebuildable) branch snapshot; ``label`` is the saved-state resume
    label. ``resetPractice`` installs a fresh fork of the engine and the record under a new episode id, so the
    session's committed state is replaced with no replay, package read or reopening. ``current`` is the practice
    episode id the session now displays (the request must name it).
    """

    def __init__(self, entry, engine, record, base_scene, label):
        self.entry = entry
        self.engine = engine
        self.base_scene = base_scene
        self.label = dict(label)
        self.state_id = engine.state_id
        self.current = record['branchId']
        self.source_id = record['branchId']
        self.record = {**record, 'branches': {}, 'timeline': dict(record.get('timeline', {}))}
        self.record['timeline'] = {self.source_id: list(record.get('timeline', {}).get(self.source_id, ()))}
        self.record['branches'] = {self.source_id: _pending_branch(engine, self.state_id)}

    def instantiate(self):
        """``(engine, record, base_scene, label)``: an independent fork under a new practice episode id."""
        old, new = self.source_id, 'practice-' + str(uuid4())
        record = {**self.record}
        if record.get('cranialPlanningRoots') is not None:
            raise PracticeResetRefused('PRACTICE_BASELINE_UNSUPPORTED', 'a cranial planning root is bound to the episode id')
        for key in ('branches', 'timeline', 'parents', 'practiceEpisodes'):
            if key in record:
                record[key] = {new if name == old else name: value for name, value in record[key].items()}
        record['branchId'] = new
        record['practiceEpisodes'][new] = {**record['practiceEpisodes'][new], 'episodeId': new}
        record['branches'][new] = _pending_branch(self.engine, self.state_id)
        record['timeline'][new] = list(self.record['timeline'][old])
        engine = self.engine.fork()
        engine.__dict__.pop('_verified_writer', None)
        return engine, record, self.base_scene, self.label


def retain_practice_baseline(session, identity, entry, engine, record, base_scene, label):
    """Keep one baseline for ``identity`` (replacing any earlier): an independent fork of ``engine`` and its records."""
    fork = engine.fork()
    fork.__dict__.pop('_verified_writer', None)
    session.__dict__.setdefault('surgical_practice_baselines', {})[identity] = PracticeBaseline(
        entry, fork, record, base_scene, label)


def practice_baseline(session, identity, entry, expected_episode):
    """The retained baseline of ``identity`` when it still belongs to this open case and to the displayed episode."""
    baseline = session.__dict__.get('surgical_practice_baselines', {}).get(identity)
    if baseline is None or baseline.entry is not entry:
        raise PracticeResetRefused('PRACTICE_BASELINE_MISSING', 'resume the saved state with retainBaseline to keep a baseline')
    if baseline.current != expected_episode:
        raise PracticeResetRefused('EPISODE_STALE', 'the displayed practice episode changed. Refresh before resetting it.')
    return baseline


def quiesce_episode(session, identity, reason='reset'):
    """Stop the live episode writer of ``identity`` (without saving) and wait until it is gone."""
    runner = session.__dict__.get('surgical_episode_runners', {}).get(identity)
    if runner is None or runner.finished.is_set():
        return False
    if runner.thread is threading.current_thread():
        raise PracticeResetRefused('EPISODE_RUNNING', 'a writer cannot reset its own episode')
    runner.stop(reason)
    if not runner.wait_finished(120.):
        raise PracticeResetRefused('EPISODE_NOT_STOPPED', 'the episode writer did not finish')
    return True


def forget_practice_derived(session, identity):
    """Drop what is keyed to the replaced committed state: the live view base and lineage, the sole-writer identity,
    the deferred archive commit and the engines kept for frame and material-section reads of this case."""
    for name in ('surgical_live_view', 'surgical_live_lineage', 'surgical_live_quiet', 'surgical_live_grip',
                 'surgical_step_identity', 'surgical_pending_commit'):
        session.__dict__.pop(name, None)
    for name in ('surgical_material_frames', 'surgical_frame_admissions'):
        held = session.__dict__.get(name)
        if held:
            session.__dict__[name] = {key: value for key, value in held.items()
                                      if not (isinstance(key, tuple) and key and key[0] == identity)}


def flush_before(session, operation, args):
    """Flush a deferred practice commit unless this request is another step or preview of that episode."""
    pending = session.__dict__.get('surgical_pending_commit')
    interactive = (operation == 'surgicalRehearsal' and isinstance(args, dict)
                   and args.get('command') in ('step', 'preview'))
    if pending is not None and operation != 'inspectMaterialSection' and not (
            interactive and args.get('caseHash') == pending):
        flush_pending_commit(session)
    if not interactive and operation != 'inspectMaterialSection':
        session.__dict__.pop('surgical_step_identity', None)
        # Reading the registered display asset uses only the case and transfer
        # store. The desktop still holds the same practice reply afterwards.
        base = session.__dict__.get('surgical_live_view')
        if not (operation == 'operativeSourceSurfaces' and base is not None and isinstance(args, dict)
                and args.get('caseHash') == base.identity and not reference_paths.use_reference('source-read-view-base')):
            session.__dict__.pop('surgical_live_view', None)
        # A live loop owns these only while its quanta run (surgical_live_loop); nothing else may inherit them.
        session.__dict__.pop('surgical_live_lineage', None)
        session.__dict__.pop('surgical_live_quiet', None)


def _assembler(session, args, identity, record, engine, outcome, *, artifacts, command, entry, full_case,
               indexed_practice, open_report, practice_child, stepped_metrics, study_replay, unchanged_tool,
               verified_display_state_id):
    """``assemble(live_base)``: the reply builder of one request over its final values (_dispatch and
    live_transaction_step build their replies with it)."""
    from .surgical_planning_admission import planning_admission

    def assemble(live_base):
        """The reply of this request (with its live delta, or None) for the client's base ``live_base``."""
        live_delta = None
        if live_base is not None and record['position'] == len(engine.actions):
            # A delta against the reply the client holds (surgical_view_delta); unchanged fields are not built.
            held_view, _, shown_view, live_delta = view_delta.build_view(
                live_base, engine, state_id=verified_display_state_id,
                metrics=copy.deepcopy(stepped_metrics) if stepped_metrics is not None else None,
                display=_with_display_fields, pial_position_ranges=args.get('pialPositionRanges') is True)
            shown_timeline = record['timeline'][record['branchId']]
            tail = view_delta.timeline_rows(live_base, shown_timeline, record['position'], _practice_timeline)
            if tail is None:
                shown_timeline = _practice_timeline(shown_timeline, record['position'])
                shown_view['history'] = shown_timeline[:len(engine.actions)]
                live_delta['changed'].append('history')
            elif tail[0] is not None:
                shown_timeline = tail[0]
                shown_view['history'] = shown_timeline
                live_delta['changed'].append('history')
                live_delta['ledgers']['history'] = live_delta['timeline'] = {'from': tail[1]}
            else:
                shown_timeline = None
            live_delta['held'] = held_view
        else:
            shown_view = _with_display_fields(engine, engine.view(_state_id=verified_display_state_id,
                include_history=not (full_case or indexed_practice),
                **({'_metrics': copy.deepcopy(stepped_metrics)} if stepped_metrics is not None else {})))
            shown_timeline = record.get('timeline', {}).get(record['branchId'], engine.history)
            if full_case or indexed_practice:
                shown_timeline = (_practice_timeline(shown_timeline, record['position']) if indexed_practice
                                  else display_timeline(shown_timeline))
                shown_view['history'] = shown_timeline[:len(engine.actions)]
        carry = live_delta['carry'] if live_delta is not None else frozenset()
        result = {'caseHash': identity, 'view': shown_view, 'outcome': outcome,
                  **({} if 'planningAdmission' in carry else
                     {'planningAdmission': planning_admission(engine.scene, engine.protection)}),
                  'changed': command == 'recoverExit' or command not in {'inspect', 'previewApproach', 'previewStrategy','suggestPreparation','previewPreparation'} and not unchanged_tool and (outcome is None or outcome['status'] != 'rejected'),
                  **({'timeline': shown_timeline} if shown_timeline is not None or live_delta is None else {}),
                  'previousScenes': [{'index': i, 'label': f"Environment {i + 1}", 'branches': len(s.get('branches', {}))} for i, s in enumerate(artifacts.get('surgical_prior_scenes', []))],
                  'branchId': record['branchId'], 'position': record['position'],
                  'fullCase': copy.deepcopy(record.get('fullCase', {}).get(record['branchId'])),
                  'branches': [{'id': k, 'steps': len(v['actions']), 'parent': record.get('parents', {}).get(k)} for k, v in record['branches'].items()]}
        if open_report is not None:
            result['verifiedCache'] = open_report
        if '_provisional' in engine.__dict__:
            result['provisional'] = copy.deepcopy(engine.__dict__['_provisional'])
        if (engine.scene.source.get('adapter') or {}).get('selectedApproach'):
            from .surgical_selected_decision import selected_plan_decision
            decision = selected_plan_decision(engine, result['planningAdmission'] if 'planningAdmission' in result
                                              else live_base.top['planningAdmission'], branch_id=record['branchId'])
            if decision is not None:
                # A receipt of the planned route at the intact state; the scene stays operable.
                result['selectedPlanDecision'] = decision
        if study_replay:
            result['readOnly'] = True
            result['branches'] = [b for b in result['branches'] if b['id'] == study_replay['branchId']]
        if practice_child:
            result['practiceEpisode'] = copy.deepcopy(record['practiceEpisodes'][record['branchId']])
            resumed = getattr(session, 'surgical_saved_state_resumes', {}).get(identity)
            if resumed is not None and resumed['episodeId'] == record['branchId']:
                result['savedStateResume'] = dict(resumed)
            if engine._operative:
                from .surgical_walkthrough_guide import KEY, next_cue
                guide = (entry.artifacts if entry is not None else artifacts).get(KEY)
                cue = next_cue(guide, engine, record['branchId'], identity, owner=entry)
                if cue is not None:
                    result['walkthroughCue'] = cue
            if record['position'] != len(record['branches'][record['branchId']]['actions']):
                result['readOnly'] = True
        restriction = _view_only_opening(artifacts)
        if restriction:
            result['readOnly'] = True
            result['preparedViewOnlyReason'] = restriction
            result['practiceAdmission'] = practice.refusal(restriction)
        elif study_replay:
            result['practiceAdmission'] = practice.refusal('This source-bound imported recording permits replay only.')
        elif entry is None:
            result['practiceAdmission'] = practice.refusal('Open a verified case checkpoint to start practice.')
        else:
            result['practiceAdmission'] = practice.admission(engine, record, identity)
            if (result['practiceAdmission']['available'] or practice_child) and 'practiceMetrics' not in carry:
                result['practiceMetrics'] = practice.metrics(engine, entry.case)
        if args.get('includeSequenceOutcome') is True:
            from .surgical_sequence_outcomes import sequence_outcome
            result['sequenceOutcome'] = sequence_outcome(engine)
        return result, live_delta

    return assemble


def dispatch(session, operation, args, request, progress):
    if operation == 'surgicalRehearsal' and isinstance(args, dict) and args.get('command') == 'resetPractice':
        # Check first, then end the one writer without saving and discard the deferred commit of the state it leaves.
        identity = args.get('caseHash')
        entry = getattr(session, 'cases', {}).get(identity)
        if entry is not None and isinstance(args.get('expectedEpisodeId'), str):
            practice_baseline(session, identity, entry, args['expectedEpisodeId'])
            quiesce_episode(session, identity)
            forget_practice_derived(session, identity)
    flush_before(session, operation, args)
    if operation == 'surgicalRehearsal' and isinstance(args, dict) and args.get('command') in ('step', 'preview'):
        # One interactive action: the compiled backend's files are checked at its entry and exit
        # (native_backend.action_scope); its loaded code and bindings are still checked at every call.
        # The scene's metadata is proved at its first check and again at the end, before the reply leaves
        # (surgical_scene.metadata_scope); the bridge runs no foreign code in between.
        from . import native_backend
        from .surgical_scene import metadata_scope
        with native_backend.action_scope(), metadata_scope():
            return _dispatch(session, operation, args, request, progress)
    return _dispatch(session, operation, args, request, progress)


def _dispatch(session, operation, args, request, progress):
    command_started = time.monotonic()
    from .desktop_bridge import BridgeError, _keys, _require_json_budget
    if operation == 'inspectMaterialSection':
        from .surgical_material_section import inspect
        return inspect(session, args, request)
    if operation == 'compareSurgicalAnatomy':
        _keys(args, {'beforeCaseHash', 'afterCaseHash', 'changedLayers', 'prefix', 'decisions'})
        _require_json_budget(args, 256 * 1024, 'SURGICAL_REQUEST_LIMIT', 'Comparison request exceeds budget')
        from .surgical_anatomy_comparison import compare_anatomy
        before, after = (session._get_case(args[key]) for key in ('beforeCaseHash', 'afterCaseHash'))
        if any('nativeStudyReplay' in item.artifacts or 'practiceEpisodes' in item.artifacts.get(ARTIFACT, {})
               for item in (before, after)):
            raise ValueError('STUDY_REPLAY_ONLY: a recording cannot start a new branch comparison')
        result = compare_anatomy(before, after,
            changed_layers=args.get('changedLayers', ['vessels']), prefix=args.get('prefix', []),
            decisions=args.get('decisions', 1), check=request.check, progress=progress)
        _require_json_budget(result, 2 * 1024 * 1024, 'SURGICAL_RESULT_LIMIT', 'Comparison result exceeds budget')
        return result
    if operation == 'compareBoundSurgicalReplays':
        from .desktop_bridge import _path
        from .surgical_strategy_comparison import compare_recordings
        _keys(args, {'collectionId', 'snapshotId', 'targetLayerId', 'paths'})
        collection = getattr(session, 'anatomy_collections', {}).get(args['collectionId'])
        if collection is None or collection.identity() != args['snapshotId']:
            raise ValueError('Reopen the current study before comparing recorded procedures')
        if args['collectionId'] in getattr(session, 'anatomy_drafts', {}):
            raise ValueError('Finish the anatomy correction before comparing procedures')
        paths = args['paths']
        if not isinstance(paths, list) or len(paths) != 2:
            raise ValueError('Select two recorded procedures')
        return compare_recordings(collection, args['targetLayerId'], [_path(p, kind='case') for p in paths],
                                  request, progress)
    if operation == 'openBoundSurgicalReplay':
        _keys(args, {'collectionId', 'snapshotId', 'targetLayerId', 'approachId', 'path'})
        from .desktop_bridge import _path
        from .workspace_bundle import load_workspace
        from .surgical_study_replay import validate_saved_binding, verify_recording
        collection = getattr(session, 'anatomy_collections', {}).get(args['collectionId'])
        if collection is None or collection.identity() != args['snapshotId']:
            raise ValueError('Native anatomy changed; reopen the study before checking a recording')
        if args['collectionId'] in getattr(session, 'anatomy_drafts', {}):
            raise ValueError('Finish the anatomy correction before checking a recorded episode')
        progress(.1, 'Checking recorded study, target and source images')
        case, artifacts, workspace = load_workspace(_path(args.get('path'), kind='case'),
            cancelled=request.cancelled.is_set)
        if 'nativeStudyReplay' in artifacts:
            validate_saved_binding(case, artifacts)
        receipt, sampling = verify_recording(collection, args['targetLayerId'], case, artifacts.get(ARTIFACT),
            approach_id=args.get('approachId'), check=request.check)
        # Opening via the native study creates a replay-only workspace. The
        # marker restricts operations even after save/reopen; it grants no trust.
        artifacts['nativeStudyReplay'] = receipt
        installed = session._install_case(case, artifacts, request, workspace=workspace or
            {'sources': [], 'imagingState': None, 'episode': None, 'selection': None, 'sessionHash': None})
        return {**installed, 'verifiedStudyReplay': receipt, 'verifiedTargetSampling': sampling}
    if operation == 'inspectNativeWallSource':
        from .surgical_native_wall_source import open_source_inspection

        _keys(args, {'caseHash', 'path'})
        entry = session._get_case(args['caseHash'])
        progress(.1, 'Checking the native study and saved rehearsal field')
        return open_source_inspection(session, entry.case, args.get('path'), request.check)
    if operation == 'closeNativeWallSource':
        from .surgical_native_wall_source import close_source_inspection

        _keys(args, {'collectionId'})
        close_source_inspection(session, args['collectionId'])
        return True
    if operation == 'prepareSurgicalEnvironment':
        _keys(args, {'collectionId', 'snapshotId', 'layers', 'allowUnreviewedRegistration', 'approach', 'nativeWallCenter',
                     'vesselGeometry'})
        from .surgical_patient import prepare_surgical_environment
        from .imaging import load_case, read_case_artifacts
        collection = getattr(session, 'anatomy_collections', {}).get(args['collectionId'])
        if collection is None or collection.identity() != args['snapshotId']:
            raise ValueError('Native anatomy changed; reopen before preparing an environment')
        if args['collectionId'] in getattr(session, 'anatomy_drafts', {}):
            raise ValueError('Accept or discard the segmentation draft before preparing an environment')
        if type(args.get('allowUnreviewedRegistration', False)) is not bool:
            raise ValueError('Research registration choice must be explicit')
        center = args.get('nativeWallCenter')
        progress(0.1, 'Preparing a local native vascular wall and patient tissue' if center is not None else
                 'Preparing standard 1 mm research environment from selected source masks')
        with tempfile.TemporaryDirectory(prefix='surgical-environment-') as directory:
            report = prepare_surgical_environment(collection.root, directory, layer_ids=args['layers'],
                resolution_mm=1., allow_unreviewed_registration=args.get('allowUnreviewedRegistration', False),
                approach=args.get('approach'), native_wall_center=center,
                vessel_geometry=args.get('vesselGeometry'), check=request.check)
            if report['sourceCollectionHash'] != args['snapshotId']:
                raise ValueError('Source collection changed during environment preparation')
            request.check()
            case = load_case(report['casePath'])
            artifacts = read_case_artifacts(report['casePath'])
        return session._install_case(case, artifacts, request)
    if operation == 'importSurgicalScene':
        _keys(args, {'path', 'frame', 'units', 'material', 'resolution', 'topology', 'thicknessMm'})
        from .surgical_adapters import from_nifti, from_mesh
        from .workspace_bundle import OriginalFile, view_state
        path = Path(args['path'])
        if path.stat().st_size > 256 * 1024**2: raise ValueError('Source file exceeds the 256 MiB import budget')
        if path.name.endswith(('.nii', '.nii.gz')):
            import nibabel as nib
            im = nib.load(path)
            if np.prod(im.shape) > 64_000_000: raise ValueError('Labelmap exceeds the interactive grid budget')
            labels = np.unique(np.asanyarray(im.dataobj))
            s = from_nifti(path, {int(i): args.get('material', 'unknown') for i in labels if i},
                           frame=args['frame'], units=args.get('units'))
        else:
            s = from_mesh(path, args.get('material', 'unknown'), frame=args['frame'], units=args['units'],
                          resolution=args.get('resolution', 1.), topology=args.get('topology', 'solid'),
                          thickness_mm=args.get('thicknessMm'))
        case = CaseData(case_id=path.name, mri=np.zeros(s.shape, np.float32),
            compartments={r['name']: s.labels == r['id'] for r in s.regions}, affine=s.affine,
            source_refs=(SourceRef('imported-segmentation', path.resolve().as_uri(), s.source['sha256'], native_frame=args['frame']),),
            metadata={'generated_signal': True, 'surgical_adapter': s.source, 'surgical_properties': s.properties,
                'anatomy_layers': {r['name']: {'kind': r['material'], 'color': r['color'], 'provenance': 'supplied segmented geometry'} for r in s.regions},
                'description': 'Imported segmentation; no acquired intensity image supplied'})
        return session._install_case(case, {}, request, workspace={'sources': [], 'imagingState': view_state(case, []),
            'episode': None, 'selection': None, 'sessionHash': None,
            'originals': (OriginalFile.from_path(path, role='annotation', expected_sha256=s.source['sha256']),)})
    if operation == 'createSurgicalFixture':
        _keys(args, set())
        s = engineering_scene()
        case = CaseData(case_id=s.source['caseId'], mri=s.labels.astype('float32'),
            compartments={r['name']: s.labels == r['id'] for r in s.regions}, affine=s.affine, source_refs=(SourceRef("surgical-engineering-v1", "synthetic://resectionlab/surgical-engineering-v1", native_frame="RAS+", provenance="simulated"),) ,
            metadata={'is_synthetic': True, 'generated': True, 'anatomy_layers': {r['name']: {'kind': r['material'], 'color': r['color'],
                       'provenance': 'generated engineering fixture'} for r in s.regions}, 'surgical_properties': s.properties})
        return session._install_case(case, {}, request)
    argument_keys = {'caseHash', 'command', 'expectedStateId', 'action', 'mapping', 'position', 'branchId', 'source', 'sceneIndex', 'acknowledgeResearchUnknowns', 'allowModeledBrainCorridor', 'maxHealthyRemovalMm3', 'maxWallSeconds', 'opponent', 'scenario', 'maxActions', 'frameIndex', 'timelineToken', 'viewFieldTokens','initialAccessRadiusMm','exploreExteriorFaces','cumulativeReentry'}
    if args.get('command') == 'plan' and args.get('opponent') in (
            'anatomy-staged-strategy', 'anatomy-cranial-strategy'):
        argument_keys.update({'planningHorizon', 'beamWidth'})
    if args.get('command') in {'step', 'preview'}:
        argument_keys.update({'expectedEpisodeId', 'guidedCueToken'})
    if args.get('command') == 'practice':
        argument_keys = {'caseHash', 'command', 'expectedStateId', 'branchId', 'position', 'checkpointSeal',
                         'steppingRevision', 'worldClockHz', 'removalField', 'fluidLawRevision', 'fluidBoundaryRevision'}
    if args.get('command') == 'resumeSavedState':
        argument_keys = {'caseHash', 'command', 'expectedStateId', 'steppingRevision', 'worldClockHz', 'removalField',
                         'fluidLawRevision', 'fluidBoundaryRevision', 'retainBaseline'}
        if type(args.get('retainBaseline', False)) is not bool:
            raise ValueError('INVALID_ARGUMENT: retainBaseline must be a boolean')
    if args.get('command') == 'resetPractice':
        argument_keys = {'caseHash', 'command', 'expectedEpisodeId'}
        if type(args.get('expectedEpisodeId')) is not str:
            raise ValueError('INVALID_ARGUMENT: resetPractice names the displayed practice episode')
    if args.get('command') in (practice.MANUAL_COMMANDS - {'inspectArchive'}) | {'practice', 'resumeSavedState', 'resetPractice'}:
        argument_keys.add('practiceHistory')
    if args.get('command') in {'step', 'practice', 'resumeSavedState', 'inspect', 'resetPractice'}:
        # The live view delta (surgical_view_delta): a client that sends it receives tokened replies.
        argument_keys.add('viewBase')
    if args.get('command') == 'step':
        argument_keys.add('pialPositionRanges')
        if 'pialPositionRanges' in args and type(args['pialPositionRanges']) is not bool:
            raise ValueError('Invalid pial position range capability')
    stepping_declaration = _stepping_declaration(args) if args.get('command') in {'practice', 'resumeSavedState'} else None
    removal_declaration = (_removal_field_declaration(args, stepping_declaration)
                           if args.get('command') in {'practice', 'resumeSavedState'} else None)
    fluid_law_declaration = (_fluid_law_declaration(args, stepping_declaration)
                             if args.get('command') in {'practice', 'resumeSavedState'} else None)
    if 'practiceHistory' in args and args['practiceHistory'] != 'selected':
        raise ValueError('Unknown practice history display mode')
    if args.get('command') == 'inspect':
        argument_keys.add('includeSequenceOutcome')
    if args.get('command') == 'seekPrefixFrame':
        argument_keys.update({'prefixToken', 'prefixFieldTokens'})
    if args.get('command') == 'attachProtection':
        argument_keys.add('protectionPath')
    if args.get('command') == 'reevaluateConsequences':
        argument_keys.update({'policyInput', 'expectedComparisonSeal'})
    if args.get('command') in {'generateApproaches', 'previewApproach', 'applyApproach', 'generateStrategies', 'previewStrategy', 'applyStrategy',
                              'generatePreparations','previewPreparation','applyPreparation'}:
        argument_keys.update({'constraints', 'candidateId', 'expectedPlanSeal'})
    if args.get('command') == 'seekPrefix' and type(args.get('position')) is int and args['position'] == 0:
        argument_keys.add('cacheOnly')
    if args.get('command') in {'previewStrategy','previewPreparation','applyPreparation'}: argument_keys.add('phase')
    if args.get('command') == 'analyzeStrategySensitivity': argument_keys.update({'offsetMm', 'contextVoxelShift', 'expectedPlanSeal'})
    _keys(args, argument_keys)
    if args.get('command') == 'plan' and args.get('opponent') == 'anatomy-cranial-strategy':
        _keys(args, {'caseHash', 'command', 'expectedStateId', 'opponent',
            'acknowledgeResearchUnknowns', 'planningHorizon', 'beamWidth'})
        if (type(args.get('planningHorizon', 5)) is not int or
                not 1 <= args.get('planningHorizon', 5) <= 5 or
                type(args.get('beamWidth', 3)) is not int or
                not 2 <= args.get('beamWidth', 3) <= 4):
            raise ValueError('Keep cranial horizon 1..5 and beam width 2..4')
    if 'includeSequenceOutcome' in args and type(args['includeSequenceOutcome']) is not bool:
        raise ValueError('Complete-sequence outcome request must be boolean')
    if args.get('command') == 'recoverExit':
        _keys(args, {'caseHash', 'command', 'expectedStateId'})
    if args.get('command') == 'reevaluateConsequences':
        _keys(args, {'caseHash', 'command', 'expectedStateId', 'policyInput', 'expectedComparisonSeal'})
    if args.get('command') in {'generateApproaches', 'generateStrategies','generatePreparations'}:
        _keys(args, {'caseHash', 'command', 'expectedStateId', 'constraints', 'acknowledgeResearchUnknowns'})
    if args.get('command')=='suggestPreparation':
        _keys(args,{'caseHash','command','expectedStateId','acknowledgeResearchUnknowns'})
    if args.get('command') == 'analyzeStrategySensitivity':
        control = 'contextVoxelShift' if 'contextVoxelShift' in args else 'offsetMm'
        _keys(args, {'caseHash', 'command', 'expectedStateId', control, 'expectedPlanSeal', 'acknowledgeResearchUnknowns'})
    if args.get('command') in {'previewApproach', 'applyApproach', 'previewStrategy', 'applyStrategy'}:
        _keys(args, {'caseHash', 'command', 'expectedStateId', 'candidateId', 'expectedPlanSeal', *({'phase'} if args.get('command') == 'previewStrategy' else set())})
    if args.get('command') in {'previewPreparation','applyPreparation'}:
        _keys(args,{'caseHash','command','expectedStateId','candidateId','expectedPlanSeal','phase'})
    if 'cumulativeReentry' in args and (args.get('command') != 'plan' or
            args.get('opponent') != 'anatomy-staged-strategy' or
            type(args['cumulativeReentry']) is not bool):
        raise ValueError('Cumulative re-entry applies only to staged source planning')
    if 'exploreExteriorFaces' in args and (args.get('command') != 'plan' or
            args.get('opponent') != 'anatomy-staged-strategy' or
            type(args['exploreExteriorFaces']) is not bool):
        raise ValueError('Exterior face exploration applies only to staged source planning')
    if 'initialAccessRadiusMm' in args and (args.get('command')!='plan' or
            args.get('opponent')!='anatomy-staged-strategy'):
        raise ValueError('Initial access configuration applies only to staged source planning')
    _require_json_budget(args, 256 * 1024, 'SURGICAL_REQUEST_LIMIT', 'Instrument request exceeds budget')
    entry = None
    source = args.get('source')
    destination = None
    if source:
        from .surgical_adapters import from_native_collection
        from .surgical_scene import KINDS
        if set(source) != {'collectionId', 'snapshotId', 'seriesId'}: raise ValueError('Invalid native source binding')
        collection = getattr(session, 'anatomy_collections', {}).get(source['collectionId'])
        if collection is None or collection.identity() != source['snapshotId']:
            raise ValueError('Native anatomy changed; reopen before rehearsing')
        if json.loads((collection.root / 'patient-anatomy.json').read_text())['snapshot_id'] != source['snapshotId']:
            raise ValueError('Native source changed on disk')
        if source['seriesId'] != collection.document['reference_series']:
            raise ValueError('Select the registered reference series for surgical interaction')
        if source['collectionId'] in getattr(session, 'anatomy_drafts', {}):
            raise ValueError('Accept or discard the segmentation draft before rehearsing')
        identity = 'sha256:' + hashlib.sha256((collection.identity() + ':' + source['seriesId']).encode()).hexdigest()
        if args['caseHash'] != identity: raise ValueError('Displayed native geometry does not match the simulation source')
        def scene_builder(mapping=None):
            region_map = {r['name']: r for r in mapping} if mapping else {r['id']: {'name': r['id'],
                'material': KINDS.get(r.get('kind'), 'unknown'), 'color': r.get('color', '#92a7b8'),
                'target': r.get('kind') == 'tumor'} for r in collection.document['layers']}
            return from_native_collection(collection, region_map, frame='RAS+')
        destination = collection.root / 'surgical-toolbox.json'
        artifacts = json.loads(destination.read_text()) if destination.exists() else {}
        if artifacts.get('sourceIdentity', identity) != identity:
            raise ValueError('Saved tools belong to an older anatomy revision; preserve that file and prepare a new source session')
    else:
        entry = session._get_case(args['caseHash'])
        identity = entry.case.semantic_hash
        scene_builder = lambda mapping=None: from_case(entry.case, mapping)
        prior_admission = getattr(session, 'surgical_sessions', {}).get(identity)
        hot_frame = (args.get('command') == 'seekFrame' and prior_admission and len(prior_admission) > 3
                     and prior_admission[3] is entry.artifacts)
        # A frame is a read-only request over the exact immutable artifact we
        # already admitted. It returns before persistence. Borrow this object
        # rather than thawing every saved branch/path/checkpoint on each frame.
        # Replacement archives and all editable commands retain full admission.
        hot_practice = (prior_admission and len(prior_admission) > 3 and prior_admission[3] is entry.artifacts
                        and 'practiceEpisodes' in entry.artifacts.get(ARTIFACT, {})
                        and not (args.get('command') == 'inspect' and args.get('branchId') is not None))
        artifacts = entry.artifacts if hot_frame or hot_practice or args.get('command') in PREFIX_COMMANDS else thaw_json(entry.artifacts)
    command = args.get('command', 'inspect')
    resetting = command == 'resetPractice'
    resume_saved = command in ('resumeSavedState', 'resetPractice')
    if command not in {'practice', 'resumeSavedState', 'resetPractice', 'create', 'inspect', 'inspectArchive', 'preview', 'step', 'recoverExit', 'undo', 'redo', 'seek', 'branch', 'selectBranch', 'reset', 'selectScene', 'plan', 'fullCase', 'attachProtection', 'reevaluateConsequences', 'generateApproaches', 'previewApproach', 'applyApproach', 'generateStrategies', 'previewStrategy', 'applyStrategy', 'analyzeStrategySensitivity',
                       'suggestPreparation','generatePreparations','previewPreparation','applyPreparation','seekFrame', *PREFIX_COMMANDS}:
        raise ValueError('Unsupported surgical command')
    study_replay = artifacts.get('nativeStudyReplay')
    if _view_only_opening(artifacts) and command not in {'inspect', 'resumeSavedState', 'seek', 'seekFrame'}:
        raise ValueError('PREPARED_FIELD_VIEW_ONLY: choose a different approach in Plan.')
    if 'nativeStudyReplay' in artifacts:
        # Archived receipts are restrictions only. Every displayed frame still
        # comes from native reconstruction. Other branches need their own join.
        if (not isinstance(study_replay, (dict, MappingProxyType)) or command not in
                {'inspect', 'seek', 'seekFrame'}
                or args.get('branchId', study_replay['branchId']) != study_replay['branchId']
                or artifacts.get(ARTIFACT, {}).get('branchId') != study_replay['branchId']):
            raise ValueError('STUDY_REPLAY_ONLY: the source-bound recording permits replay of its recorded branch only')
    raw = artifacts.get(ARTIFACT)
    timing = getattr(request, 'rehearsal_timing', None)
    if timing is not None and raw is not None:
        timing.bind_source(raw.get('branchId'), raw.get('position'))
    if command in {'practice', 'resumeSavedState', 'resetPractice'} and (entry is None or not raw):
        raise ValueError('Open a verified case checkpoint to start a separate practice episode.')
    baseline = None
    if resetting:
        baseline = practice_baseline(session, identity, entry, args['expectedEpisodeId'])
    # A resumed saved state starts a new episode whatever the saved branch was.
    practice_child = not resume_saved and raw is not None and (
        'practiceEpisodes' in raw or str(raw.get('branchId', '')).startswith('practice-'))
    if (command in {'step', 'preview'} and (practice_child or 'expectedEpisodeId' in args)
            and (not practice_child or args.get('expectedEpisodeId') != raw['branchId'])):
        raise ValueError('The displayed practice episode changed. Refresh before applying another action.')
    if practice_child:
        if 'practiceEpisodes' not in raw or command not in practice.MANUAL_COMMANDS:
            raise ValueError('Practice episodes permit manual actions at the accepted endpoint and read-only replay.')
        if args.get('branchId', raw['branchId']) != raw['branchId']:
            raise ValueError('This practice workspace contains only its own episode.')
        if command in {'step', 'preview'} and raw['position'] != len(raw['branches'][raw['branchId']]['actions']):
            raise ValueError('Return to the practice episode endpoint before applying another instrument action.')
        resumed = getattr(session, 'surgical_saved_state_resumes', {}).get(identity)
        if (resumed is not None and resumed['episodeId'] == raw['branchId']
                and command in {'seek', 'seekFrame', 'undo', 'redo', 'selectBranch'}):
            raise ValueError('SAVED_STATE_RESUME_NO_REPLAY: an episode resumed from a saved state has no verified '
                             'history to seek; save it and reopen it to replay-verify its actions.')
    from .surgical_environment import (
        standardize, default_target_names, resolve_branch_scene, SCHEMA as ENVIRONMENT_SCHEMA)
    original_builder = scene_builder
    scene_builder = lambda mapping=None: standardize(original_builder(mapping), default_target_names(entry.case) if entry is not None and mapping is None else None,
        raw.get('physicsProfile') if raw and command != 'create' else None) if (
        command == 'create' or raw and raw.get('environmentSchema') == ENVIRONMENT_SCHEMA) else original_builder(mapping)
    if command in PREFIX_COMMANDS:
        # This independent read-only owner never populates the editable session,
        # canonical admission, or either authenticated whole-archive cache.
        prefix_keys = {'caseHash', 'command', 'branchId', 'position', 'frameIndex'}
        if command == 'seekPrefix' and type(args.get('position')) is int and args['position'] == 0:
            prefix_keys.add('cacheOnly')
        if command == 'seekPrefixFrame':
            prefix_keys.update({'prefixToken', 'prefixFieldTokens'})
        _keys(args, prefix_keys)
        if 'cacheOnly' in args and type(args['cacheOnly']) is not bool:
            raise ValueError('Prepared-only replay requires a boolean cacheOnly flag')
        if 'prefixToken' in args and (not isinstance(args['prefixToken'], str)
                or not 1 <= len(args['prefixToken']) <= 1024):
            raise ValueError('Invalid read-only prefix display generation')
        prefix_fields = args.get('prefixFieldTokens', {})
        if (not isinstance(prefix_fields, dict) or set(prefix_fields) - {'flapComponents'}
                or any(not isinstance(value, str) or len(value) != 64
                       or any(c not in '0123456789abcdef' for c in value)
                       for value in prefix_fields.values())):
            raise ValueError('Invalid read-only prefix field acknowledgement')
        if entry is None or raw is None:
            raise ValueError('Read-only prefix replay requires a saved workspace branch')
        selected = args.get('branchId', raw.get('branchId'))
        if not isinstance(selected, str) or selected not in raw.get('branches', {}):
            raise ValueError('Unknown prefix replay branch')
        if command == 'seekPrefix' and 'frameIndex' in args:
            raise ValueError('Boundary prefix requests do not select observed frames')
        owned = getattr(session, 'surgical_prefix_session', None)
        restarting = command == 'seekPrefix' and type(args.get('position')) is int and args['position'] == 0
        if restarting:
            # An explicit rewind starts a new bounded reconstruction, including
            # after an old boundary/frame was evicted. It grants no authority.
            owned = None
        matches_owner = bool(owned and owned[0] is entry and owned[1] is entry.artifacts and owned[2] == selected)
        if not restarting and not matches_owner:
            raise BridgeError('SURGICAL_PREFIX_OWNER_REQUIRED',
                'Read-only replay source, branch or session changed; explicitly restart from the beginning before continuing.')
        if not matches_owner:
            from .surgical_prefix_replay import SurgicalPrefixReplay
            from .surgical_prefix_cache import PreparedPrefixStore, DIRECTORY_ENV
            # This branch belongs to the bundle's privately frozen artifact.
            # Future reads retain that exact origin, independently of edits or
            # canonical session state.
            frozen_snapshot = raw['branches'][selected]
            # Only the small mapping/profile need ordinary JSON. Keep the
            # original private frozen action log/checkpoint shared and bounded.
            raw_profile, raw_mapping = thaw_json(raw.get('physicsProfile')), thaw_json(raw['mapping'])
            prefix_scene = original_builder(raw_mapping)
            if raw.get('environmentSchema') == ENVIRONMENT_SCHEMA:
                prefix_scene = standardize(prefix_scene, physics_profile=raw_profile)
            if raw.get('cranialPlanningRoots') is not None:
                prefix_scene = resolve_branch_scene(prefix_scene, raw, selected)
            owner = SurgicalPrefixReplay._borrow_frozen_snapshot(prefix_scene, frozen_snapshot,
                max_input_bytes=128 * 1024**2, max_frame_bytes=64 * 1024**2,
                _display_row_projection=display_receipt, _prepared_store=PreparedPrefixStore(
                    directory=os.environ.get(DIRECTORY_ENV) or _cache_directory(session, 'prepared')),
                _cache_only=args.get('cacheOnly', False))
            request.check()
            owned = (entry, entry.artifacts, selected, owner)
            session.surgical_prefix_session = owned
        owner = owned[3]
        progress(.1, 'Loading prepared observations in a separate read-only prefix' if
                 owner._cache_only else
                 'Reconstructing saved actions in a separate read-only prefix')
        result = (owner.seek(args.get('position'), check=request.check) if command == 'seekPrefix'
                  else owner.seek_frame(args.get('position'), args.get('frameIndex'), check=request.check,
                                        prefix_token=args.get('prefixToken'), prefix_field_tokens=prefix_fields))
        if 'playback' in result:
            result['playback']['branchId'] = selected
        result.update(caseHash=identity, branchId=selected, changed=False, outcome=None,
            fullCase=None, branches=[{'id': name, 'steps': len(snapshot['actions'])}
                                     for name, snapshot in raw['branches'].items()])
        _require_json_budget(result, RESULT_BYTES, 'SURGICAL_RESULT_LIMIT', 'Read-only prefix exceeds the display budget', _builtin_fast=True)
        request.check()
        return result
    prefix_owner = getattr(session, 'surgical_prefix_session', None)
    prior_canonical = getattr(session, 'surgical_sessions', {}).get(identity)
    if (entry is not None and prefix_owner and prefix_owner[0] is entry
            and prefix_owner[1] is entry.artifacts and command not in {'inspect', 'inspectArchive'}
            and not (prior_canonical and len(prior_canonical) > 3 and prior_canonical[3] is entry.artifacts)):
        raise BridgeError('SURGICAL_PREFIX_READ_ONLY',
            'Reconstructed prefixes are read only. Explicitly verify the full archive before planning or editing.')
    if command == 'inspectArchive':
        if raw is None:
            return None
        if raw.get('fullCase'):
            from .surgical_archive_view import inspect_archive_checkpoint
            selected = args.get('branchId', raw.get('branchId'))
            archive_scene = scene_builder(raw['mapping'])
            if raw.get('cranialPlanningRoots') is not None:
                archive_scene = resolve_branch_scene(archive_scene, raw, selected)
            result = inspect_archive_checkpoint(archive_scene, raw,
                branch_id=selected, check=request.check)
            result.update(caseHash=identity, changed=False)
            _require_json_budget(result, RESULT_BYTES, 'SURGICAL_RESULT_LIMIT', 'Imported checkpoint exceeds the display budget')
            # Display data never enters surgical_sessions, artifacts, or either
            # replay cache. Ordinary inspect still requires canonical replay.
            return result
        command = 'inspect'
    if command == 'selectScene':
        index = args.get('sceneIndex')
        prior = artifacts.get('surgical_prior_scenes', [])
        if type(index) is not int or not 0 <= index < len(prior):
            raise ValueError('Previous environment is unavailable')
        # Exchange complete archives, including their mapping, physics and branches.
        selected = prior[index]
        prior[index] = raw
        raw = selected
        artifacts[ARTIFACT] = raw
        scene_builder = lambda mapping=None: standardize(original_builder(mapping), physics_profile=raw.get('physicsProfile')) if raw.get('environmentSchema') == ENVIRONMENT_SCHEMA else original_builder(mapping)
    verify_branch = command == 'inspect' and args.get('branchId') is not None
    if verify_branch:
        if raw is None or args['branchId'] not in raw['branches']:
            raise ValueError('Unknown verification branch')
        raw = copy.deepcopy(raw)
        raw['branchId'] = args['branchId']
        raw['position'] = len(raw['branches'][raw['branchId']]['actions'])
        artifacts[ARTIFACT] = raw
    cache = getattr(session, 'surgical_sessions', {})
    replay_cache = getattr(session, 'surgical_replay_cache', None)
    # Full cases and practice episodes may admit a signed local entry that
    # this machine published after its own complete canonical replay.
    signed_replay = bool(raw and (raw.get('fullCase') or practice_child))
    if replay_cache is None:
        replay_cache = SurgicalReplayCache(verified_cache=_verified_cache(session)
            if signed_replay else False)
        session.surgical_replay_cache = replay_cache
    elif signed_replay and replay_cache.verified_cache is None:
        replay_cache.verified_cache = _verified_cache(session)
    cached = cache.get(identity)
    open_report = getattr(session, 'surgical_open_reports', {}).get(identity)
    owns_authenticated_inspection = False
    # Bundle artifacts are recursively immutable and privately constructed by
    # freeze_json at this boundary. Only an exact object we installed may reuse
    # hot admission. Replacement (even equal bytes) and scene exchange require
    # fresh replay. Native JSON remains externally writable and is always hashed.
    saved_hash = semantic_digest(raw) if destination else None
    admitted_bundle = (entry is not None and cached and len(cached) > 3
                       and cached[3] is entry.artifacts and command != 'selectScene' and not verify_branch)
    admitted_native = (destination is not None and cached and cached[0] == saved_hash
                       and command != 'selectScene' and not verify_branch)
    if command == 'create' and raw is not None and args.get('mapping') == raw.get('mapping') and raw.get('environmentSchema') == ENVIRONMENT_SCHEMA:
        command = 'inspect'  # An unchanged mapping must not erase a timeline.
    if command == 'create' or raw is None and command != 'inspect':
        scene = scene_builder(args.get('mapping'))
        base_scene = scene
        from .surgical_rl_protection import GuardConfig
        from .surgical_source_inspection import legacy_marker
        # A marked exact-grid source keeps its unguarded intact view (the
        # desktop source display binds it); declared protection still applies.
        # Neither form refuses any action.
        engine = (SurgicalEngine(scene) if legacy_marker(scene) else
                  SurgicalEngine(scene, guard_config=GuardConfig(require_critical_coverage=False)))
        record = {'environmentSchema': ENVIRONMENT_SCHEMA, 'physicsProfile': copy.deepcopy(scene.properties['tissuePhysicsV2']), 'mapping': scene.regions, 'branches': {'main': engine.snapshot()}, 'branchId': 'main', 'position': 0, 'parents': {'main': None}, 'timeline': {'main': []}}
    elif raw is None:
        return None
    elif resetting:
        engine, record, base_scene, resumed_label = baseline.instantiate()
    elif resume_saved:
        engine, record, base_scene = _resume_saved_engine(raw, scene_builder, resolve_branch_scene, request.check)
        resumed_label = {'schema': 'resectionlab.saved-state-resume.v1', 'replayVerified': False,
                         'sourceBranchId': record['branchId'], 'position': len(engine.actions),
                         'stateId': engine.state_id,
                         'label': 'Resumed from a saved state, not replay-verified'}
    elif admitted_bundle or admitted_native:
        # Microstep reads return before persistence and never mutate record or
        # the editable engine. Avoid copying the entire long archive twice.
        engine = cached[1]
        if command == 'seekFrame':
            record = cached[2]
        elif practice_child:
            # Child edits replace exactly one snapshot and timeline. These
            # detached dictionaries preserve the last committed frame on error.
            prior = cached[2]
            record = {**prior, 'branches': dict(prior['branches']), 'timeline': dict(prior['timeline'])}
        else:
            record = copy.deepcopy(cached[2])
        base_scene = cached[4] if len(cached) > 4 else (
            scene_builder(record['mapping']) if record.get('cranialPlanningRoots') is not None else engine.scene)
    else:
        record = copy.deepcopy(raw)
        base_scene = scene_builder(record['mapping'])
        scene = (resolve_branch_scene(base_scene, record, record['branchId'])
            if record.get('cranialPlanningRoots') is not None else base_scene)
        snapshot = record['branches'][record['branchId']]
        signed_cache = replay_cache.verified_cache if signed_replay else None
        previous_hits = signed_cache.hits if signed_cache is not None else 0
        full = SurgicalEngine.restore(scene, snapshot, check=request.check,
            use_cache=signed_replay, verified_cache=signed_cache,
            progress=_replay_progress(progress), **_open_options(session, signed_replay))
        open_report = _open_report(replay_cache.verified_cache, full)
        hit = signed_cache.last_hit if signed_cache is not None and signed_cache.hits > previous_hits else None
        exact_hit = bool(hit and hit['match'] == 'exact' and 'provisional' not in hit)
        if open_report is not None:
            session.__dict__.setdefault('surgical_open_reports', {})[identity] = open_report
        if practice_child:
            practice.verify_episode(full, record, identity)
        if record.get('sequentialEpisodes') is not None:
            from .surgical_recorded_sequential import validate_episode_record
            validate_episode_record(scene, record, identity, check=request.check)
        if record.get('planningEvidence') is not None:
            from .surgical_planning_evidence import verify_planning_replay
            verify_planning_replay(scene, record, full, check=request.check)
        engine, timeline = replay_cache.seek(full, snapshot, record['position'], check=request.check,
            include_history=True, _admitted_endpoint=exact_hit)
        owns_authenticated_inspection = (command == 'inspect' and exact_hit and engine is full
            and record['position'] == len(full.actions)
            and engine.__dict__.get('_resident') is None
            and all(engine is not committed[1] for committed in cache.values()))
        _carry_open_labels(full, engine)
        record.setdefault('timeline', {})[record['branchId']] = timeline
        # A replay-verified admission replaces any earlier resumed (unverified) label.
        getattr(session, 'surgical_saved_state_resumes', {}).pop(identity, None)
        getattr(session, 'surgical_practice_baselines', {}).pop(identity, None)
    if resume_saved:
        if command == 'resumeSavedState' and args.get('retainBaseline') is not True and 'startEditsV1' in engine.state:
            from .surgical_start_edits import SANDBOX_ONLY   # the Sandbox resumes with its baseline retained, Rehearse without
            raise ValueError(SANDBOX_ONLY)
        command = 'practice'  # The resumed engine starts a new practice child below.
    def owner_for_branch(branch_id, current_engine):
        snapshot = record['branches'][branch_id]
        if snapshot['sceneId'] == current_engine.scene.identity:
            return current_engine
        selected_scene = resolve_branch_scene(base_scene, record, branch_id)
        return SurgicalEngine.restore(selected_scene, snapshot, check=request.check,
            use_cache=bool(record.get('fullCase')), verified_cache=replay_cache.verified_cache
            if getattr(session, 'surgical_cache_root', None) is not None else None)

    def inherit_root(branch_id, parent_branch_id):
        registry = record.get('cranialPlanningRoots')
        root_id = registry.get('branchRoots', {}).get(parent_branch_id) if registry is not None else None
        if root_id is not None:
            from .surgical_cranial_planning_roots import bind_branch_root
            bind_branch_root(base_scene, record, branch_id, root_id)

    cranial_computation = None
    from .surgical_task_domain import reviewed_domain, action_rejection, BRIDGE_COMMANDS
    task_domain = reviewed_domain(engine.scene)
    cranial_request = command == 'plan' and args.get('opponent') == 'anatomy-cranial-strategy'
    if task_domain is not None and command not in BRIDGE_COMMANDS and not cranial_request:
        raise BridgeError('REVIEWED_TASK_DOMAIN_COMMAND_UNSUPPORTED',
            'This reviewed task box admits manual checked actions and read-only replay; autonomous preparation/planning is not admitted.')
    from .surgical_planning_admission import require_planning_admission, planning_admission
    if command in {'plan','fullCase','recoverExit','generateApproaches','previewApproach','applyApproach',
            'generateStrategies','previewStrategy','applyStrategy','analyzeStrategySensitivity',
            'suggestPreparation','generatePreparations','previewPreparation','applyPreparation'}:
        require_planning_admission(engine)
    if not study_replay and (record.get('preparationComparisons') or record.get('preparationApplications')) and planning_admission(engine.scene, engine.protection)['available']:
        from .surgical_preparation_workspace import bind_for_branch
        bind_for_branch(engine,record,identity,check=request.check)
    elif not study_replay and record.get('taskAdmission') is not None:
        from .surgical_task_admission import bind_admission
        bind_admission(engine, record['taskAdmission'])
    request.check()
    cursor_commands = {'undo', 'redo', 'seek', 'selectBranch'}
    # Cursor reconstruction returns a detached engine and never writes its
    # current-engine input. Avoid copying a complete unchanged effect state
    # before immediately replacing it with that reconstructed result. The native
    # preview owns its transaction candidate and returns before persistence.
    pure_preview = (command == 'preview' and type(engine) is SurgicalEngine
                    and getattr(engine.preview, '__func__', None) is _NATIVE_PREVIEW)
    known = getattr(session, 'surgical_step_identity', None)
    # The previous step's own id of this cached, unmutated engine; anything else hashes the state.
    known_state_id = known[2] if known is not None and known[0] == identity and known[1] is engine else None
    prior_engine = engine
    live_step = (command == 'step' and practice_child and admitted_bundle and args.get('practiceHistory') == 'selected'
                 and not record.get('fullCase') and type(engine) is SurgicalEngine
                 and engine.__dict__.get('_resident') is None)
    live_base = (view_delta.base_for(session, args, identity, record['branchId'], engine, entry.case)
                 if live_step else None)
    if live_step:
        # The step itself is a transaction on a detached candidate; the cached engine only has to stay
        # untouched if anything after the step fails. A fork copies every container (not the ledger
        # entries, which no code edits): 1.8 ms on the late real-head state against 42 ms for clone().
        engine = engine.fork()
    elif (command not in cursor_commands and command != 'seekFrame' and not pure_preview and not resume_saved
            and not (owns_authenticated_inspection and not reference_paths.use_reference('warm-verified-inspect-clone'))):
        # Inspect can populate caches. Its newly restored private endpoint can
        # own that work, while an already committed engine needs detachment.
        engine = engine.clone()
    if (command not in ('create', 'inspect', 'selectScene') and not resume_saved
            and args.get('expectedStateId') != (known_state_id or engine.state_id)):
        raise BridgeError('SURGICAL_STATE_STALE', 'The scene changed. Refresh before applying this action.')
    if command in ('step', 'preview'):
        if 'guidedCueToken' in args:
            if not isinstance(args.get('action'), dict) or not isinstance(args['guidedCueToken'], str) or not practice_child or entry is None:
                raise ValueError('A recorded maneuver requires the displayed action and its guide token from the accepted practice episode.')
            from .surgical_walkthrough_guide import KEY, matches_displayed_action, next_cue
            cue = next_cue(entry.artifacts.get(KEY), engine, record['branchId'], identity, owner=entry)
            if cue is None or cue['status'] != 'ready' or cue['token'] != args['guidedCueToken']:
                raise BridgeError('SURGICAL_GUIDE_STALE', 'The recorded maneuver changed. Refresh the practice guide.')
            if not matches_displayed_action(cue['action'], args['action']):
                raise BridgeError('SURGICAL_GUIDE_ACTION_CHANGED', 'The submitted action differs from the recorded maneuver.')
            action = cue['action']
        else:
            action = args['action']
    if 'planarBladeManeuverV1' in engine.scene.properties and command in ('plan', 'fullCase', 'recoverExit', 'attachProtection', 'generateApproaches', 'previewApproach', 'applyApproach', 'generateStrategies', 'previewStrategy', 'applyStrategy', 'analyzeStrategySensitivity',
        'suggestPreparation','generatePreparations','previewPreparation','applyPreparation'):
        raise ValueError('PLANAR_MANEUVER_ONLY: this opt-in scene admits only the declared blade actions and supported replay')
    outcome = None
    verified_display_state_id = None
    deferred_commit = False
    grip, checked_grip_release = None, None
    indexed_practice = args.get('practiceHistory') == 'selected' and (practice_child or command == 'practice')
    unchanged_tool = False
    stepped_metrics = None
    approach_preview = None
    preparation_suggestion = None
    if command == 'preview':
        refusal = action_rejection(engine, action, domain=task_domain, check=request.check) if task_domain is not None else None
        include_history = not bool(record.get('fullCase'))
        if refusal is not None:
            view = engine.view(_state_id=refusal['stateId'], include_history=include_history and not indexed_practice)
            if indexed_practice and include_history:
                view['history'] = _practice_timeline(engine.history, len(engine.history))
            preview = {**refusal, 'preview': True, 'view': _with_display_fields(engine, view)}
        else:
            projection = {'_history_projection': _practice_timeline} if indexed_practice and pure_preview else {}
            preview = engine.preview(action, check=request.check, include_history=include_history, **projection)
            if indexed_practice and not pure_preview:
                # Extension preview methods retain the original call signature.
                history = preview['view']['history']
                preview['view']['history'] = _practice_timeline(history, len(history))
        result = {**preview, 'caseHash': identity}
        _require_json_budget(result, RESULT_BYTES, 'SURGICAL_RESULT_LIMIT', 'Preview exceeds the display budget')
        return result
    if command == 'seekFrame':
        from .surgical_frame_replay import SurgicalFrameCache
        frames = getattr(session, 'surgical_frame_cache', None)
        if frames is None:
            frames = session.surgical_frame_cache = SurgicalFrameCache(directory=_cache_directory(session, 'observed'))
        branch_id = args.get('branchId', record['branchId'])
        if branch_id not in record['branches']: raise ValueError('Unknown playback branch')
        owned = getattr(session, 'surgical_frame_admissions', {}).get((identity, branch_id))
        snapshot = record['branches'][branch_id]
        history = record.get('timeline', {}).get(branch_id)
        playback_engine = (owned[6] if owned is not None and len(owned) > 6 and
            owned[0] is snapshot and owned[1] is history else owner_for_branch(branch_id, engine))
        token, shown_timeline, timeline_token = _frame_admission(session, frames, playback_engine,
            record['branches'][branch_id], record.get('timeline', {}).get(branch_id), replay_cache,
            identity, branch_id, request.check, indexed_practice=indexed_practice)
        displayed, _, playback = frames.seek(playback_engine, token.snapshot, args.get('position'),
            args.get('frameIndex'), replay_cache, check=request.check,
            verified_history=token.history, admission=token, display_only=True)
        playback['branchId'] = branch_id
        # The frame cache just verified this complete state identity. Reuse it
        # for display instead of hashing the large effect state a second time.
        compact = args.get('timelineToken') == timeline_token
        known_fields = args.get('viewFieldTokens', {})
        if not isinstance(known_fields, dict) or set(known_fields) - {'flapComponents'} or any(
                not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value)
                for value in known_fields.values()):
            raise ValueError('Invalid recorded view field acknowledgement')
        field_tokens = playback.get('fieldTokens')
        if field_tokens is None:
            # Older observed-frame adapters can expose the same authenticated
            # descriptor without changing the frozen numerical implementation.
            item = frames.store.load(token, args.get('position'))
            frame = item['frames'][args['frameIndex']] if item is not None else {}
            field_tokens = {name: blob['sha256'] for name, blob in
                frame.get('fields', {}).get('fields', {}).items() if name == 'flapComponents'} if (
                frame.get('stateId') == playback['frameStateId']) else {}
        omitted = [name for name, digest in field_tokens.items()
                   if compact and known_fields.get(name) == digest and name in displayed.state]
        # Current engines avoid detaching an acknowledged heavy value at all.
        # Older replay adapters still produce a full view and discard it below.
        view_options = {'_omit_fields': omitted} if getattr(displayed, '_view_omit_fields', None) else {}
        shown_view = _with_display_fields(displayed, displayed.view(_state_id=playback['frameStateId'], include_history=False, **view_options))
        if not compact:
            if indexed_practice:
                shown_timeline = _detached(shown_timeline)
            shown_view['history'] = shown_timeline[:len(displayed.actions)]
        else:
            # Resident source/catalog/guard descriptors share this immutable
            # admission generation. Effects and numerical ledgers stay fresh.
            for name in ('scene', 'catalog', 'protection'):
                shown_view.pop(name, None)
            for name in omitted:
                shown_view.pop(name, None)
        result = {'caseHash': identity, 'view': shown_view, 'outcome': None, 'changed': False,
            **({} if compact else {'timeline': shown_timeline}),
            'timelineToken': timeline_token, 'timelineOmitted': compact,
            'viewFieldTokens': field_tokens, 'viewFieldsOmitted': omitted,
            'playback': playback, 'branchId': branch_id, 'position': record['position'],
            **({'verifiedCache': open_report} if open_report is not None else {}),
            **({'provisional': copy.deepcopy(engine.__dict__['_provisional'])} if '_provisional' in engine.__dict__ else {}),
            **({} if compact else {'fullCase': copy.deepcopy(record.get('fullCase', {}).get(branch_id))}),
            'branches': [{'id': k, 'steps': len(v['actions']), 'parent': record.get('parents', {}).get(k)} for k,v in record['branches'].items()]}
        if practice_child:
            if indexed_practice and playback['frameIndex'] == playback['frameCount'] - 1:
                result['outcome'] = thaw_json(token.history[playback['actionIndex']])
            result['practiceEpisode'] = copy.deepcopy(record['practiceEpisodes'][branch_id])
            result['practiceMetrics'] = practice.metrics(displayed, entry.case)
            result['readOnly'] = True
            if 'hostRehearsalV1' in displayed.scene.properties:
                # The sandbox patch centre by the engine's rule (exposed field under the dural opening, UNKNOWN when
                # the scene has none) and whether the tissue declaration must carry a legacy lattice at rest
                # (staticLattice: needed / not-needed); the desktop reads both instead of recomputing them.
                from .surgical_patch_centre import publication as patch_centre
                result['patchCentre'] = patch_centre(displayed.scene, engine=displayed)
        if study_replay:
            result['branches'] = [row for row in result['branches'] if row['id'] == branch_id]
            result['readOnly'] = True
        _require_json_budget(result, RESULT_BYTES, 'SURGICAL_RESULT_LIMIT', 'Playback frame exceeds the display budget')
        if entry is not None and 'hostRehearsalV1' in displayed.scene.properties:
            from .surgical_material_section import remember_frame
            section_key = (identity, displayed.scene.identity, playback['frameStateId'], branch_id,
                           playback['position'], playback['frameIndex'])
            remember_frame(session, section_key, entry.artifacts, displayed)
        return result
    if command == 'practice' and resetting:
        # The baseline's endpoint under a new episode id: the declarations are already in its recorded actions.
        practice_child = True
        session.__dict__.setdefault('surgical_saved_state_resumes', {})[identity] = {
            **resumed_label, 'episodeId': record['branchId']}
    elif command == 'practice':
        start_args = args
        if resume_saved:
            # The saved state is the parent checkpoint; it is sealed here, not by an earlier verified inspect.
            binding = practice.source_binding(engine, identity, record['branches'][record['branchId']], record)
            seal = practice.checkpoint(binding, record['branchId'], len(engine.actions), engine.state_id,
                                       engine.actions)['checkpointSeal']
            start_args = {'branchId': record['branchId'], 'position': len(engine.actions), 'checkpointSeal': seal}
        record = practice.start(engine, record, identity, start_args, base_scene)
        practice_child = True
        declarations = [(stepping_declaration, 'STEPPING_DECLARATION_REFUSED'),
                        (removal_declaration, 'REMOVAL_FIELD_DECLARATION_REFUSED'),
                        (fluid_law_declaration, 'FLUID_LAW_DECLARATION_REFUSED')]
        if resume_saved:
            # A saved state recorded under these laws already carries them: the same request is not declared
            # twice, and a different one is refused (a law is never switched within an episode's ancestry).
            declarations = [(_upgrade_declaration(engine, d), code) for d, code in declarations
                            if d is not None and not _already_declared(engine, d)]
        if any(d is not None for d, _ in declarations):
            # The child's first recorded actions declare the models, so the episode replays under them.
            for declaration, code in declarations:
                if declaration is None:
                    continue
                outcome = engine.step(declaration, check=request.check)
                if outcome['status'] != 'accepted':
                    raise ValueError(code + ': ' + str(outcome.get('reason')))
            record['branches'][record['branchId']] = engine.snapshot()
            record['position'] = len(engine.actions)
            record['timeline'][record['branchId']] = _detached(engine.history)
        if resume_saved:
            session.__dict__.setdefault('surgical_saved_state_resumes', {})[identity] = {
                **resumed_label, 'episodeId': record['branchId']}
            if args.get('retainBaseline') is True:
                # One baseline per case: an independent fork of the endpoint and the records that define it.
                retain_practice_baseline(session, identity, entry, engine, record, base_scene, resumed_label)
            else:
                getattr(session, 'surgical_practice_baselines', {}).pop(identity, None)
        else:
            getattr(session, 'surgical_saved_state_resumes', {}).pop(identity, None)
            getattr(session, 'surgical_practice_baselines', {}).pop(identity, None)
    elif command in ('suggestPreparation','generatePreparations'):
        if args.get('acknowledgeResearchUnknowns') is not True:
            raise ValueError('Acknowledge the intracerebral preparation costs, assumed mechanics and missing anatomy')
        from . import surgical_preparation_planning as prep_planning
        from .surgical_preparation_workspace import install_report as install_preparation_report
        if entry is None:raise ValueError('Use a saved acquired native source derivative for preparation comparison')
        native_path=prep_planning.native_collection(entry.case,engine.scene)
        available=prep_planning.availability(engine,record,native_path)
        if not available['available']:raise ValueError(available['reason'])
        if command=='suggestPreparation':preparation_suggestion=prep_planning.suggest(engine,native_path,check=request.check)
        else:
            generated=prep_planning.generate(engine,args.get('constraints'),native_path,check=request.check,progress=progress)
            install_preparation_report(engine,record,identity,generated,check=request.check)
    elif command in ('previewPreparation','applyPreparation'):
        from .surgical_preparation_workspace import current_report as current_preparation, install_application as install_preparation
        from .surgical_preparation_planning import materialize as materialize_preparation
        item=current_preparation(engine,record,identity,args.get('expectedPlanSeal'),check=request.check)
        if command=='previewPreparation':
            shown,receipt=materialize_preparation(engine,item['report'],args.get('candidateId'),args.get('phase'),check=request.check)
            approach_preview={'view':shown.view(),'outcome':{'status':'accepted','reason':None,'completedFraction':1.,'events':[]},
                'kind':'preparation','phaseId':args.get('phase'),'candidateId':args.get('candidateId'),
                'reportSeal':item['report']['reportSeal'],'receipt':receipt}
        else:
            engine,receipt=install_preparation(engine,record,identity,item,args.get('candidateId'),args.get('phase'),check=request.check)
            outcome={'status':'accepted','reason':'Checked preparation branch installed; its costs and declared task remain source-bound',
                'completedFraction':1.,'events':[]}
    elif command == 'generateStrategies':
        if args.get('acknowledgeResearchUnknowns') is not True:
            raise ValueError('Acknowledge the finite two-tool research task and missing anatomy')
        from .surgical_two_tool import generate_comparison
        from .surgical_strategy_workspace import install_report
        generated = generate_comparison(engine, args.get('constraints'), check=request.check, progress=progress)
        install_report(engine, record, identity, generated, check=request.check)
    elif command == 'analyzeStrategySensitivity':
        if args.get('acknowledgeResearchUnknowns') is not True:
            raise ValueError('Acknowledge the uncalibrated sensitivity stress and missing anatomy')
        if 'contextVoxelShift' in args:
            from .surgical_anatomical_sensitivity import generate_sensitivity
            controls = {'contextVoxelShift': args['contextVoxelShift']}
        else:
            from .surgical_strategy_sensitivity import generate_sensitivity
            controls = {'offsetMm': args.get('offsetMm')}
        from .surgical_strategy_workspace import current_report, install_sensitivity
        item = current_report(engine, record, identity, args.get('expectedPlanSeal'), check=request.check)
        study = generate_sensitivity(engine, item['report'], controls, check=request.check, progress=progress)
        install_sensitivity(engine, record, identity, item, study, check=request.check)
    elif command in {'previewStrategy', 'applyStrategy'}:
        from .surgical_two_tool import materialize
        from .surgical_strategy_workspace import current_report, install_application
        item = current_report(engine, record, identity, args.get('expectedPlanSeal'), check=request.check)
        candidate_id = args.get('candidateId')
        candidate, checkpoints, receipt = materialize(engine, item['report'], candidate_id, check=request.check)
        if command == 'previewStrategy':
            phase = args.get('phase', 'operate')
            if phase not in ('inspect', 'access', 'position-secondary', 'operate', 'reassess', 'withdraw'):
                raise ValueError('Unknown strategy checkpoint')
            shown = checkpoints.get(phase, candidate)
            approach_preview = {'view': shown.view(), 'outcome': {'status': 'accepted', 'reason': None,
                'completedFraction': 1., 'events': []}, 'kind': 'strategy', 'phaseId': phase,
                'candidateId': candidate_id, 'reportSeal': item['report']['reportSeal'], 'receipt': receipt}
        else:
            parent = {'branchId': record['branchId'], 'position': record['position']}
            branch = 'strategy-'+str(len(record['branches']))
            while branch in record['branches']: branch += '-next'
            engine = candidate
            record['branches'][branch] = engine.snapshot()
            record.setdefault('timeline', {})[branch] = copy.deepcopy(engine.history)
            record.setdefault('parents', {})[branch] = parent
            record.update(branchId=branch, position=len(engine.actions))
            install_application(record, item, branch, engine, candidate_id, receipt)
            outcome = {'status': 'accepted', 'reason': 'Checked complete two-tool strategy installed',
                       'completedFraction': 1., 'events': []}
    elif command == 'generateApproaches':
        if args.get('acknowledgeResearchUnknowns') is not True:
            raise ValueError('Acknowledge the post-exposure research scope and missing anatomy before generating approaches')
        from .surgical_interactive_planning import generate_interactive_approaches
        from .surgical_interactive_workspace import install_report
        generated = generate_interactive_approaches(engine, args.get('constraints'),
            check=request.check, progress=progress)
        install_report(engine, record, identity, generated)
    elif command in {'previewApproach', 'applyApproach'}:
        from .surgical_interactive_planning import materialize_interactive_approach
        from .surgical_interactive_workspace import current_report, install_application
        item = current_report(engine, record, identity, args.get('expectedPlanSeal'))
        candidate_id = args.get('candidateId')
        candidate, receipt = materialize_interactive_approach(engine, item['report'], candidate_id,
            check=request.check)
        if command == 'previewApproach':
            approach_preview = {'view': candidate.view(), 'outcome': {'status': 'accepted',
                'reason': None,
                'completedFraction': 1., 'events': []},
                'candidateId': candidate_id, 'reportSeal': item['report']['reportSeal'], 'receipt': receipt}
        else:
            parent = {'branchId': record['branchId'], 'position': record['position']}
            branch = 'approach-' + str(len(record['branches']))
            while branch in record['branches']:
                branch += '-next'
            engine = candidate
            record['branches'][branch] = engine.snapshot()
            record.setdefault('timeline', {})[branch] = copy.deepcopy(engine.history)
            record.setdefault('parents', {})[branch] = parent
            record.update(branchId=branch, position=len(engine.actions))
            install_application(record, item, branch, engine, candidate_id, receipt)
            outcome = {'status': 'accepted', 'reason': 'Checked source-bound approach installed',
                       'completedFraction': 1., 'events': []}
    elif command == 'reevaluateConsequences':
        from .surgical_consequence_analysis import reevaluate_analysis
        comparison = record.get('consequenceComparison')
        if comparison is None:
            raise ValueError('Open the admitted checked-alternative comparison before reassessing its policy')
        record = reevaluate_analysis(engine, record, comparison, identity,
            args.get('policyInput'), args.get('expectedComparisonSeal'))
        # This appends analysis evidence only. The checked programs, common
        # checkpoint and frozen experiment remain exactly their saved values.
    elif command == 'attachProtection':
        from .full_case_rehearsal import bind_case_protection
        path = args.get('protectionPath')
        if not isinstance(path, str) or not path.strip():
            raise ValueError('Select an explicit source-bound protection manifest')
        if engine.actions:
            raise ValueError('Return to an intact initial checkpoint before attaching protection')
        if record.get('cranialPlanningRoots', {}).get('branchRoots', {}).get(record['branchId']) is not None:
            raise ValueError('Return to the common source and prepare new cranial roots before changing their frozen protection')
        bound = bind_case_protection(engine, protection_path=path)
        if bound._protection_contract == engine._protection_contract:
            unchanged_tool = True
        else:
            parent = {'branchId': record['branchId'], 'position': record['position']}
            # Keep the old branch, its guard and every recorded action intact.
            engine = bound
            branch_id = 'protection-' + str(len(record['branches']))
            while branch_id in record['branches']:
                branch_id += '-next'
            record['branchId'] = branch_id
            record.setdefault('parents', {})[branch_id] = parent
            record['branches'][branch_id] = engine.snapshot()
            record['position'] = 0
            record.setdefault('timeline', {})[branch_id] = []
    elif command == 'fullCase':
        from .full_case_rehearsal import bind_case_protection, new_director, run_slice, resume_director
        from .full_case_readiness import full_case_readiness
        scenario = args.get('scenario', 'primary')
        readiness = full_case_readiness(engine)
        if scenario not in ('primary', 'vascular'):
            raise ValueError('Choose primary or vascular full-case scenario')
        if scenario not in readiness['availableActions']:
            raise BridgeError('FULL_CASE_UNAVAILABLE', readiness['blockers'][0]['message'])
        # Recheck protection for resumed directors too. Bookkeeping is never
        # authority to execute against a missing, changed or relaxed contract.
        engine = bind_case_protection(engine)
        director = record.get('fullCase', {}).get(record['branchId'])
        if not director or director.get('scenario') != scenario or director.get('lastStateId', director.get('startStateId')) != engine.state_id:
            parent = {'branchId': record['branchId'], 'position': record['position']}
            annotation = None
            if entry is not None:
                names = {r['name'] for r in engine.scene.regions if r.get('target')}
                annotation = sum(int(np.count_nonzero(entry.case.compartments[name])) for name in names if name in entry.case.compartments) * engine.scene.voxel_mm3
            director = new_director(engine, scenario, full_annotation_target_mm3=annotation)
            record['branchId'] = 'full-' + scenario + '-' + str(len(record['branches']))
            record.setdefault('parents', {})[record['branchId']] = parent
        director = resume_director(director)
        engine, director = run_slice(engine, director, max_actions=args.get('maxActions', 2), check=request.check, progress=progress)
        record.setdefault('fullCase', {})[record['branchId']] = director
        record['branches'][record['branchId']] = engine.snapshot()
        record['position'] = len(engine.actions)
        record.setdefault('timeline', {})[record['branchId']] = copy.deepcopy(engine.history)
        outcome = {'status': 'accepted', 'reason': director.get('stopReason') or director.get('currentPhaseId'), 'completedFraction': 1., 'events': []}
    elif command == 'plan' and args.get('opponent') == 'anatomy-precision-reentry':
        from .surgical_precision_reentry import (
            continue_precision_reentry, install_precision_continuation)
        from .surgical_staged_planning import require_staged_development
        if entry is None:
            raise ValueError('Precision continuation requires a declared DEVELOPMENT patient')
        require_staged_development(entry.case)
        precision = continue_precision_reentry(engine, record,
            acknowledge_unknowns=args.get('acknowledgeResearchUnknowns', False),
            check=request.check, progress=progress)
        install_precision_continuation(record, precision, engine.scene)
        candidate = precision['engine']
        branch_id = precision['report']['finalBranchId']
        replay_cache.seek(candidate, record['branches'][branch_id],
                          len(candidate.actions), check=request.check)
        outcome = {'status': 'accepted', 'reason': 'precision_continuation_recorded',
                   'completedFraction': 1., 'events': []}
    elif command == 'plan' and args.get('opponent') == 'anatomy-cranial-strategy':
        from .surgical_cranial_planning import (
            compare_cranial_strategies, install_cranial_comparison)
        if entry is None:
            raise ValueError('Save a trusted unreserved source before complete cranial planning')
        if args.get('acknowledgeResearchUnknowns') is not True:
            raise ValueError('Acknowledge the complete cranial sequence research assumptions and missing evidence')
        # The role is a provenance label on the outcome; the planner's own root
        # qualification decides what runs, the same for every source class.
        source_role = _cranial_source_role(session, entry.case)
        if (record['position'] != 0 or engine.actions or engine.scene.identity != base_scene.identity or
                record['branches'][record['branchId']]['actions'] or
                record.get('cranialPlanningRoots', {}).get('branchRoots', {}).get(record['branchId']) is not None):
            raise ValueError('Return to the unacted common patient source before complete cranial planning')
        cranial_computation = compare_cranial_strategies(base_scene, record,
            planning_horizon=args.get('planningHorizon', 5), beam_width=args.get('beamWidth', 3),
            started_at=command_started, check=request.check, progress=progress)
        install_cranial_comparison(record, cranial_computation, base_scene)
        for candidate, row in cranial_computation['branches']:
            branch_id = row['branchId']
            replay_cache.seek(candidate, record['branches'][branch_id],
                len(candidate.actions), check=request.check)
        cranial_computation['budget'].check()
        outcome = {'status': 'accepted', 'reason': 'complete_cranial_comparison_recorded',
                   'completedFraction': 1., 'events': [], 'sourceRole': source_role}
    elif command == 'plan' and args.get('opponent') == 'anatomy-staged-strategy':
        from .surgical_staged_planning import (
            compare_staged_strategies, install_staged_comparison,
            require_staged_development)
        from .surgical_planning import validate_saved_comparison
        from .surgical_sector_planning import validate_saved_sector_comparison
        if entry is None:
            raise ValueError('Save and prepare a declared DEVELOPMENT source before staged execution')
        role = require_staged_development(entry.case)
        access, sectors = record.get('planning'), record.get('sectorPlanning')
        if (not isinstance(access, dict) or not isinstance(sectors, dict) or
                sectors.get('sourceAccessComparisonSeal') != access.get('comparisonSeal')):
            raise ValueError('Staged work requires a paired source access/sector comparison')
        if (record['position'] != 0 or engine.actions or
                record['branches'][record['branchId']]['actions'] or
                engine.state_id != access.get('startStateId') or 'stagedPlanning' in record):
            raise ValueError('Open an original common intact source for staged work')
        validate_saved_comparison(engine.scene, record, access)
        validate_saved_sector_comparison(engine.scene, record, sectors)
        staged = compare_staged_strategies(engine, record,
            acknowledge_unknowns=args.get('acknowledgeResearchUnknowns', False),
            initial_access_radius_mm=args.get('initialAccessRadiusMm'),
            explore_fresh_corridors=args.get('exploreExteriorFaces', False),
            include_opposite_faces=args.get('exploreExteriorFaces', False),
            cumulative_reentry=args.get('cumulativeReentry', False),
            planning_horizon=args.get('planningHorizon', 1),
            beam_width=args.get('beamWidth', 3),
            check=request.check, progress=progress)
        if staged['report'].get('interruption'):
            raise ValueError('Staged comparison interrupted: '+staged['report']['interruption'])
        install_staged_comparison(record, staged, engine.scene)
        for candidate, row in staged['branches']:
            replay_cache.seek(candidate, record['branches'][row['branchId']],
                              len(candidate.actions), check=request.check)
        outcome = {'status': 'accepted', 'reason': 'staged_comparison_recorded',
                   'completedFraction': 1., 'events': []}
    elif command == 'plan' and args.get('opponent') == 'anatomy-joint-strategy':
        from .surgical_joint_planning import (
            compare_joint_strategies, install_joint_comparison, validate_joint_report)
        from .surgical_planning import validate_saved_comparison
        from .surgical_sector_planning import validate_saved_sector_comparison
        if 'jointPlanning' in record:
            raise ValueError('Open an original classic source before generating another joint comparison')
        access, sectors = record.get('planning'), record.get('sectorPlanning')
        if (not isinstance(access, dict) or not isinstance(sectors, dict) or
                access.get('task') != 'anatomy-access' or
                sectors.get('task') != 'anatomy-strategy' or
                sectors.get('sourceAccessComparisonSeal') != access.get('comparisonSeal')):
            raise ValueError('Generate paired classic access and sector comparisons before joint planning')
        if (record['position'] != 0 or record['branches'][record['branchId']]['actions'] or
                engine.actions or engine.state_id != access['startStateId']):
            raise ValueError('Return to the common intact source branch before joint planning')
        if args.get('allowModeledBrainCorridor') is not True:
            raise ValueError('Explicit mapped-brain corridor opt-in is required')
        validate_saved_comparison(engine.scene, record, access)
        validate_saved_sector_comparison(engine.scene, record, sectors)
        joint = compare_joint_strategies(engine,
            acknowledge_unknowns=args.get('acknowledgeResearchUnknowns', False),
            max_native_actions=args.get('maxActions', 48),
            check=request.check, progress=progress)
        created = install_joint_comparison(record, joint,
            joint['report']['accessComparison'], joint['report']['sectorComparison'])
        record['jointPlanning'] = copy.deepcopy(joint['report'])
        validate_joint_report(engine.scene, record, record['jointPlanning'])
        for branch_id, item in created.items():
            candidate = item['candidate']
            # Live endpoint admission is read-only cache priming. It performs
            # no additional physics for these just-verified native endpoints.
            replay_cache.seek(candidate, record['branches'][branch_id], len(candidate.actions),
                              check=request.check)
            record.setdefault('timeline', {})[branch_id] = copy.deepcopy(candidate.history)
        outcome = {'status': 'accepted', 'reason': 'joint_comparison_recorded',
                   'completedFraction': 1., 'events': []}
    elif command == 'plan':
        sector_planning = args.get('opponent') == 'anatomy-strategy'
        if sector_planning:
            from .surgical_sector_planning import compare_sector_strategies
            source_access = record.get('planning')
            if not isinstance(source_access, dict) or source_access.get('task') != 'anatomy-access':
                raise ValueError('Generate source-bound access approaches before comparing sector strategies')
            branches, comparison = compare_sector_strategies(engine,
                source_access, record['branches'],
                acknowledge_unknowns=args.get('acknowledgeResearchUnknowns', False),
                max_actions_per_strategy=args.get('maxActions', 48),
                max_total_non_target_mm3=args.get('maxHealthyRemovalMm3', 200.),
                max_wall_seconds=args.get('maxWallSeconds', 120.),
                check=request.check, progress=progress)
        elif args.get('opponent') == 'anatomy-access':
            from .surgical_access_planning import compare_access_approaches
            branches, comparison = compare_access_approaches(engine,
                acknowledge_unknowns=args.get('acknowledgeResearchUnknowns', False),
                allow_modeled_brain_corridor=args.get('allowModeledBrainCorridor', False),
                max_actions_per_approach=args.get('maxActions', 48),
                max_healthy_removed_mm3=args.get('maxHealthyRemovalMm3', 200.),
                max_wall_seconds=args.get('maxWallSeconds', 120.),
                check=request.check, progress=progress)
        elif args.get('opponent') == 'vascular-rescue':
            from .surgical_strategy_planning import compare_rescue
            branches, comparison = compare_rescue(engine, record,
                acknowledge_unknowns=args.get('acknowledgeResearchUnknowns', False),
                check=request.check, progress=progress)
        else:
            from .surgical_planning import compare_continuations
            branches, comparison = compare_continuations(engine,
                acknowledge_unknowns=args.get('acknowledgeResearchUnknowns', False),
                opponent=args.get('opponent', 'stop'), check=request.check, progress=progress)
        # Install only after every complete continuation replay check passes.
        # The original live branch and cursor remain unchanged.
        for candidate, report in branches:
            branch_id = 'plan-' + str(len(record['branches'])) + '-' + report['method']
            report['branchId'] = branch_id
            record['branches'][branch_id] = candidate.snapshot()
            # These live endpoints and their independent continuation replays
            # just passed above. Keep them in the existing bounded session
            # cache so selecting an alternative can immediately show it.
            replay_cache.seek(candidate, record['branches'][branch_id], len(candidate.actions), check=request.check)
            record.setdefault('timeline', {})[branch_id] = copy.deepcopy(candidate.history)
            record.setdefault('parents', {})[branch_id] = {'branchId': record['branchId'], 'position': record['position']}
        comparison['comparisonSeal'] = semantic_digest(comparison)
        if record.get('sectorPlanning') is not None:
            if sector_planning:
                history = record.setdefault('sectorPlanningHistory', [])
                if len(history) >= 8:
                    raise ValueError('Save this workspace and open a new source before adding more sector comparisons')
                history.append({'comparison': copy.deepcopy(record['sectorPlanning']),
                    'sourceAccessComparison': copy.deepcopy(record.get('sectorSourceAccessComparison', record['planning']))})
            elif 'sectorSourceAccessComparison' not in record:
                record['sectorSourceAccessComparison'] = copy.deepcopy(record['planning'])
        if sector_planning:
            record['sectorSourceAccessComparison'] = copy.deepcopy(source_access)
        record['sectorPlanning' if sector_planning else 'planning'] = comparison
    elif command == 'recoverExit':
        from .surgical_staged_exit import recover_checked_cusa
        from .surgical_staged_planning import require_staged_development
        if entry is None:
            raise ValueError('Save a declared research source before checked withdrawal')
        if not entry.case.metadata.get('is_synthetic'):
            require_staged_development(entry.case)
        previous = record.get('exitRecovery')
        if previous and previous['sourceStateId'] == engine.state_id:
            raise ValueError('Checked withdrawal was already evaluated at this native state')
        parent = {'branchId': record['branchId'], 'position': record['position']}
        candidate, recovery = recover_checked_cusa(engine, check=request.check)
        recovery['sourceBranchId'] = parent['branchId']
        if recovery['status'] == 'accepted':
            branch = 'exit-recovery-'+str(len(record['branches']))
            engine = candidate
            record['branches'][branch] = engine.snapshot()
            inherit_root(branch, parent['branchId'])
            record.setdefault('timeline', {})[branch] = copy.deepcopy(engine.history)
            record.setdefault('parents', {})[branch] = parent
            record.update(branchId=branch, position=len(engine.actions))
            replay_cache.seek(engine, record['branches'][branch], len(engine.actions), check=request.check)
        recovery['finalBranchId'] = record['branchId']
        recovery['comparisonSeal'] = semantic_digest(recovery)
        if previous:
            record.setdefault('exitRecoveryHistory', []).append(previous)
        record['exitRecovery'] = recovery
        outcome = {'status': 'accepted' if recovery['status'] == 'accepted' else 'rejected',
            'reason': 'checked_withdrawal_'+str(recovery.get('mode') or recovery.get('reason')),
            'completedFraction': 1. if recovery['status'] == 'accepted' else 0., 'events': []}
    elif command == 'step':
        source_branch_id = record['branchId']
        unchanged_tool = action.get('operation') == 'exchange' and engine.state['slots'].get(action.get('slot'), {}).get('instrument') == action.get('instrument')
        grip = session.__dict__.get('surgical_live_grip')
        if grip is not None and not live_step:
            raise ValueError('A live grip requires the detached practice step path.')
        refusal = action_rejection(engine, action, domain=task_domain, check=request.check) if task_domain is not None else None
        reusable = False
        if grip is not None:
            from .desktop_bridge import _stock_request_cancellation
            reusable = (session.__dict__.get('surgical_live_quiet') is True
                        and getattr(session, 'surgical_defer_practice_commit', True)
                        and refusal is None and not unchanged_tool and record['position'] == len(prior_engine.actions)
                        and _stock_request_cancellation(request.check)
                        and not any(key in prior_engine.__dict__ for key in ('_verified_writer', '_provisional'))
                        and not any(record.get(key) for key in ('preparationComparisons', 'preparationApplications', 'taskAdmission'))
                        and not any(reference_paths.use_reference(path) for path in
                                    ('live-grip-neutral-reuse', 'native-file-check', 'scene-check-scope')))
        checked = None
        if reusable and action.get('operation') == 'deactivate' and known_state_id is not None:
            # Follow the same current source and cancellation checks as the ordinary step.
            request.check()
            if engine._operative or 'vascularGraphV1' in engine.state or 'vascularGraphV1' in engine.scene.properties:
                engine.scene.require_cache_source()
            checked = grip._take_checked_grip_release(prior_engine, known_state_id, action)
        if checked is not None:
            engine, outcome = checked
        else:
            if live_step and known_state_id is not None and refusal is None and not unchanged_tool:
                # This fork owns the exact parent whose state id the bridge already computed.
                engine._step_base_state_id = known_state_id
            outcome = refusal if refusal is not None else ({'status': 'accepted', 'reason': 'Instrument already selected; state unchanged.', 'completedFraction': 1., 'events': []} if unchanged_tool else engine.step(action, check=request.check))
        if grip is not None and outcome['status'] != 'rejected':
            # This effect is still detached. Retain its neutral continuation only if this exact effect commits.
            checked_grip_release = grip._check_grip_candidate(engine, action, request.check, reusable=reusable)
        stepped_metrics = (outcome.get('metrics') if live_step and refusal is None and not unchanged_tool
                           and isinstance(outcome.get('metrics'), dict) else None)
        if outcome['status'] != 'rejected' and not unchanged_tool:
            full = record['branches'][record['branchId']]
            planned_ids = {row['branchId'] for key in ('planning', 'sectorPlanning', 'stagedPlanning', 'cranialPlanning')
                           for row in (record.get(key) or {}).get('alternatives', [])}
            cranial = record.get('cranialPlanning') or {}
            if cranial.get('sourceBranchId') is not None:
                planned_ids.add(cranial['sourceBranchId'])
            registry = record.get('cranialPlanningRoots') or {}
            root_sources = {row['id']: row['sourceSnapshot']['stateId'] for row in registry.get('roots', [])}
            planned_ids.update(branch for branch, root_id in registry.get('branchRoots', {}).items()
                if record['branches'][branch]['stateId'] == root_sources.get(root_id))
            consequences = record.get('consequenceComparison') or {}
            planned_ids.update(consequences.get('alternativeBranchIds', []))
            if consequences.get('baselineBranchId') is not None:
                planned_ids.add(consequences['baselineBranchId'])
            planned_ids.update(value for key in ('precisionPlanning', 'exitRecovery')
                for field in ('sourceBranchId', 'finalBranchId')
                if (value := (record.get(key) or {}).get(field)) is not None)
            planned_ids.update(value for evidence in record.get('exitRecoveryHistory', [])
                for field in ('sourceBranchId', 'finalBranchId')
                if (value := evidence.get(field)) is not None)
            from .surgical_interactive_workspace import protected_branches
            planned_ids.update(protected_branches(record))
            planned_ids.update(r['branchId'] for r in (record.get('sequentialEpisodes') or {}).get('episodes', []))
            if record.get('sequentialEpisodes') is not None: planned_ids.add('main')
            if record.get('planningEvidence') is not None:
                evidence = record['planningEvidence']
                planned_ids.add(evidence['baselineBranchId'])
                planned_ids.update(row['branchId'] for row in evidence['alternatives'])
            from .surgical_strategy_workspace import protected_branches as strategy_branches
            planned_ids.update(strategy_branches(record))
            from .surgical_preparation_workspace import protected_branches as preparation_branches
            planned_ids.update(preparation_branches(record))
            if not practice_child and (record['position'] != len(full['actions']) or record['branchId'] in planned_ids):
                parent = {'branchId': record['branchId'], 'position': record['position']}
                record['branchId'] = 'branch-' + str(len(record['branches']))
                record.setdefault('parents', {})[record['branchId']] = parent
            deferred_commit = (practice_child and admitted_bundle and isinstance(outcome.get('stateId'), str)
                               and getattr(session, 'surgical_defer_practice_commit', True))
            if deferred_commit:
                # An interactive frame needs the action count and identity, not the full state snapshot;
                # flush_pending_commit writes the snapshot before any request that reads the archive.
                record['branches'][record['branchId']] = _pending_branch(engine, outcome['stateId'])
                verified_display_state_id = outcome['stateId']
            else:
                record['branches'][record['branchId']] = engine.snapshot()
            if record['branchId'] != source_branch_id:
                inherit_root(record['branchId'], source_branch_id)
            record['position'] = len(engine.actions)
            prior_timeline = record.get('timeline', {}).get(record['branchId'])
            if (practice_child and type(prior_timeline) is list and engine.history
                    and len(prior_timeline) == len(engine.history) - 1):
                # Earlier rows are already detached; copy only the new receipt.
                record['timeline'][record['branchId']] = [*prior_timeline, _detached(engine.history[-1])]
            else:
                record.setdefault('timeline', {})[record['branchId']] = _detached(engine.history)
    elif command in ('undo', 'redo', 'seek', 'selectBranch'):
        if command == 'selectBranch':
            if args['branchId'] not in record['branches']: raise ValueError('Unknown branch')
            record['branchId'] = args['branchId']
            record['position'] = len(record['branches'][record['branchId']]['actions'])
        snapshot = record['branches'][record['branchId']]
        n = {'undo': record['position'] - 1, 'redo': record['position'] + 1}.get(command, args.get('position', record['position']))
        if type(n) is not int or not 0 <= n <= len(snapshot['actions']): raise ValueError('History position is unavailable')
        frame_cache = getattr(session, 'surgical_frame_cache', None)
        observed_boundary = frame_cache.boundary(snapshot, n, verified_history=record.get('timeline', {}).get(record['branchId'])) if frame_cache is not None else None
        if observed_boundary is not None:
            engine, timeline = observed_boundary
        else:
            engine = owner_for_branch(record['branchId'], engine)
            engine, timeline = replay_cache.seek(engine, snapshot, n, check=request.check, include_history=True)
        record['position'] = n
        # Rebuild optional legacy/malformed timelines from admitted history.
        record.setdefault('timeline', {})[record['branchId']] = timeline
        # seek checked the complete reconstructed state against this admitted
        # ancestry hash. No state mutation occurs between that check and view.
        # This identity never comes from the request's expectedStateId field.
        verified_display_state_id = timeline[n - 1]['stateAfter'] if n else (
            timeline[0]['stateBefore'] if timeline else snapshot['stateId'])
    elif command in ('branch', 'reset'):
        parent = {'branchId': record['branchId'], 'position': record['position'], 'reset': command == 'reset'}
        if command == 'reset': engine = engine.fresh()
        record['branchId'] = 'branch-' + str(len(record['branches']))
        record.setdefault('parents', {})[record['branchId']] = parent
        record['branches'][record['branchId']] = engine.snapshot()
        inherit_root(record['branchId'], parent['branchId'])
        record['position'] = len(engine.actions)
        record.setdefault('timeline', {})[record['branchId']] = copy.deepcopy(engine.history)
    if record.get('sequentialEpisodes') is not None:
        from .surgical_recorded_sequential import validate_episode_boundary
        validate_episode_boundary(engine, record)
    full_case = bool(record.get('fullCase'))
    # A live loop quantum (surgical_live_loop) commits its step now and builds its reply only if the loop shows it.
    quiet = (live_step and deferred_commit and not full_case and entry is not None and not study_replay
             and session.__dict__.get('surgical_live_quiet') is True)

    assemble = _assembler(session, args, identity, record, engine, outcome, artifacts=artifacts, command=command,
                          entry=entry, full_case=full_case, indexed_practice=indexed_practice, open_report=open_report,
                          practice_child=practice_child, stepped_metrics=stepped_metrics, study_replay=study_replay,
                          unchanged_tool=unchanged_tool, verified_display_state_id=verified_display_state_id)

    if quiet:
        request.begin_commit()
        cache[identity] = (None, engine, record, entry.artifacts, base_scene)
        session.surgical_sessions = dict(list(cache.items())[-4:])
        session.surgical_pending_commit = identity
        session.surgical_step_identity = (identity, engine, outcome['stateId'])
        if grip is not None:
            grip._checked_grip_release = checked_grip_release
        return _quiet_step(session, args, identity, record, engine, entry, outcome, assemble)
    result, live_delta = assemble(live_base)
    if study_replay:
        # This workspace only observes an already reconstructed action history.
        # Planner proposals/admissions are unrelated to a recorded cursor. Keep
        # saved evidence verbatim; only persist its selected inspection position.
        _require_json_budget(result, RESULT_BYTES, 'SURGICAL_RESULT_LIMIT', 'Recorded state exceeds the display budget')
        request.begin_commit()
        original = entry.artifacts[ARTIFACT]
        if original['position'] != record['position']:
            entry.artifacts = MappingProxyType({**entry.artifacts,
                ARTIFACT: MappingProxyType({**original, 'position': record['position']})})
        cache[identity] = (None, engine, record, entry.artifacts, base_scene)
        session.surgical_sessions = dict(list(cache.items())[-4:])
        return result
    if practice_child:
        # Child navigation and instrument responses need no planner evaluation.
        # The timeline is derived by cold replay of the authenticated action log.
        _live_reply(session, result, live_delta, live_base, identity=identity, record=record, engine=engine,
                    case=entry.case if entry is not None else None,
                    indexed=indexed_practice and not full_case and 'viewBase' in args)
        _require_json_budget(result, RESULT_BYTES, 'SURGICAL_RESULT_LIMIT',
                             'Practice response exceeds the display budget', _builtin_fast=True)
        request.begin_commit()
        if deferred_commit:
            # The archive keeps its last full commit until the next request that reads it.
            cache[identity] = (None, engine, record, entry.artifacts, base_scene)
            session.surgical_sessions = dict(list(cache.items())[-4:])
            session.surgical_pending_commit = identity
            session.surgical_step_identity = (identity, engine, outcome['stateId'])
            return result
        if result['changed'] or not admitted_bundle:
            compact = {k: v for k, v in record.items() if k != 'timeline'}
            preserved = dict(entry.artifacts)
            if command == 'practice' and not resetting:
                # A saved parent can be reopened from its original file. Keep
                # unsaved siblings and editor changes as a complete prior scene.
                prior_scenes = preserved.pop('surgical_prior_scenes', ())
                if entry.surgical_environment_dirty:
                    preserved['surgical_prior_scenes'] = (*prior_scenes, entry.artifacts[ARTIFACT])
                entry.surgical_environment_dirty = True
            entry.artifacts = MappingProxyType({**preserved, ARTIFACT: freeze_json(compact)})
        cache[identity] = (None, engine, record, entry.artifacts, base_scene)
        session.surgical_sessions = dict(list(cache.items())[-4:])
        if resetting:
            # The baseline's snapshot is rebuilt at the next request that reads the archive, as after a commit.
            baseline.current = record['branchId']
            session.surgical_pending_commit = identity
        return result
    from .full_case_readiness import full_case_readiness
    result['fullCaseReadiness'] = {**full_case_readiness(engine), 'caseHash': identity}
    from .surgical_planning import availability
    result['planningAvailability'] = availability(engine)
    from .surgical_strategy_planning import rescue_availability
    result['planningAvailability'].update(rescue_availability(engine, record))
    from .surgical_access_planning import access_availability
    result['planningAvailability'].update(access_availability(engine))
    from .surgical_interactive_planning import interactive_planning_availability
    from .surgical_interactive_workspace import planning_view
    if result['planningAdmission']['available'] and (record.get('preparationComparisons') or record.get('preparationApplications')):
        from .surgical_preparation_workspace import bind_for_branch
        bind_for_branch(engine,record,identity,check=request.check)
    elif record.get('taskAdmission') is not None:
        from .surgical_task_admission import bind_admission
        bind_admission(engine, record['taskAdmission'])
    result['interactivePlanningAvailability'] = interactive_planning_availability(engine)
    # Old patient research branches remain inspectable/replayable. Do not
    # regenerate or authorize their planner reports through a public-observation
    # projection that intentionally excludes patient provenance.
    result['interactivePlanning'] = planning_view(engine, record, identity) if result['planningAdmission']['available'] else None
    from .surgical_two_tool import defaults as strategy_availability
    from .surgical_strategy_workspace import planning_view as strategy_view
    result['strategyPlanningAvailability'] = strategy_availability(engine)
    result['strategyPlanning'] = strategy_view(engine, record, identity, check=request.check) if result['planningAdmission']['available'] else None
    from .surgical_cranial_planning import cranial_planning_availability
    cranial_available = cranial_planning_availability(base_scene, record)
    if entry is not None:
        cranial_available = _cranial_context_availability(entry.case, record, cranial_available)
    if cranial_available is not None:
        result['cranialPlanningAvailability'] = cranial_available
    if entry is not None and ((engine.scene.source.get('adapter') or {}).get('type')=='native-patient-research-derivative'
                              or record.get('preparationComparisons')):
        from .surgical_preparation_planning import native_collection as preparation_source, availability as preparation_availability
        from .surgical_preparation_workspace import planning_view as preparation_view
        try:native_path=preparation_source(entry.case,engine.scene)
        except ValueError:native_path=None
        result['preparationPlanningAvailability']=preparation_availability(engine,record,native_path)
        result['preparationPlanning']=preparation_view(engine,record,identity,check=request.check) if result['planningAdmission']['available'] else None
    if preparation_suggestion is not None:result['preparationSuggestion']=preparation_suggestion
    if approach_preview is not None:
        result['approachPreview'] = approach_preview
    comparison = copy.deepcopy(record.get('planning'))
    if comparison is not None:
        from .surgical_planning import validate_saved_comparison
        validate_saved_comparison(engine.scene, record, comparison)
    result['planning'] = comparison
    sectors = copy.deepcopy(record.get('sectorPlanning'))
    if sectors is not None:
        from .surgical_sector_planning import validate_saved_sector_comparison
        sector_record = {**record, 'planning': record.get('sectorSourceAccessComparison', record.get('planning'))}
        validate_saved_sector_comparison(engine.scene, sector_record, sectors)
    result['sectorPlanning'] = sectors
    consequence_comparison = record.get('consequenceComparison')
    if consequence_comparison is not None:
        from .surgical_consequences import validate_saved_comparison as validate_consequences
        validate_consequences(engine.scene, record, consequence_comparison)
        result['consequenceComparison'] = copy.deepcopy(consequence_comparison)
        from .surgical_consequence_analysis import analysis_view
        result['consequenceAnalysis'] = analysis_view(engine, record, consequence_comparison, identity)
    elif record.get('consequenceAnalyses'):
        raise ValueError('Saved policy analysis has no bound frozen comparison')
    if record.get('planningEvidence') is not None:
        from .surgical_planning_evidence import planning_evidence_view
        result['planningEvidence'] = planning_evidence_view(engine.scene, record, record['planningEvidence'])
    retraction_study = record.get('retractionStudy')
    if isinstance(retraction_study, dict) and retraction_study.get('schema') == 'resectionlab.retractor-native-study.v1':
        from .surgical_retraction_study import validate_retraction_study
        validate_retraction_study(engine.scene, record, retraction_study)
        result['retractionStudy'] = copy.deepcopy(retraction_study)
    staged_report = record.get('stagedPlanning')
    recovery_report = record.get('exitRecovery')
    if recovery_report is not None:
        from .surgical_staged_exit import validate_exit_recovery, exit_recovery_summary
        validate_exit_recovery(engine.scene, record, recovery_report)
        result['exitRecovery'] = exit_recovery_summary(recovery_report)
    if staged_report is not None:
        from .surgical_staged_planning import validate_staged_report, staged_summary
        validate_staged_report(engine.scene, record, staged_report)
        result['stagedPlanning'] = staged_summary(staged_report)
    precision_report = record.get('precisionPlanning')
    if precision_report is not None:
        from .surgical_precision_reentry import validate_precision_report, precision_summary
        validate_precision_report(engine.scene, record, precision_report)
        result['precisionPlanning'] = precision_summary(precision_report)
    joint_report = record.get('jointPlanning')
    if joint_report is not None:
        from .surgical_joint_planning import validate_joint_report
        validate_joint_report(engine.scene, record, joint_report)
        result['jointPlanning'] = copy.deepcopy(joint_report)
        result['jointBaselineHistory'] = copy.deepcopy(record.get('jointBaselineHistory',
            record.get('sectorPlanningHistory', [])[-1:]))
    cranial_report = record.get('cranialPlanning')
    if cranial_report is not None:
        from .surgical_cranial_planning import validate_cranial_report, cranial_summary
        validate_cranial_report(base_scene, record, cranial_report)
        result['cranialPlanning'] = cranial_summary(cranial_report)
    if record.get('researchSetup'):
        result['researchSetup'] = copy.deepcopy(record['researchSetup'])
    _require_json_budget(result, RESULT_BYTES, 'SURGICAL_RESULT_LIMIT', 'Save this sequence before continuing',
                         _builtin_fast=command == 'step' and not full_case)
    if command in {'previewApproach', 'previewStrategy','previewPreparation','suggestPreparation'}:
        request.check()
        return result
    if cranial_computation is not None:
        cranial_computation['budget'].check()
    request.begin_commit()
    if command == 'create' and raw is not None:
        artifacts.setdefault('surgical_prior_scenes', []).append(raw)
        result['previousScenes'] = [{'index': i, 'label': f"Environment {i + 1}", 'branches': len(s.get('branches', {}))} for i, s in enumerate(artifacts['surgical_prior_scenes'])]
    if record.get('fullCase'):
        # The timeline is derived from the action log by verified replay. Long
        # episodes must not serialize its redundant metrics/events in every
        # native save. Exclude it BEFORE detaching: copying thousands of unused
        # outcomes only to discard them repeats the original ancestry cost.
        persisted_record = copy.deepcopy({name: value for name, value in record.items() if name != 'timeline'})
    else:
        persisted_record = _detached(record)
    artifacts[ARTIFACT] = persisted_record
    if destination:
        artifacts['sourceIdentity'] = identity
        data = json.dumps(artifacts, allow_nan=False, separators=(',', ':'))
        if len(data) > 32 * 1024**2: raise ValueError('Native surgical history exceeds archive budget')
        fd, name = tempfile.mkstemp(dir=destination.parent, prefix='.surgical-', suffix='.json')
        try:
            with os.fdopen(fd, 'w') as stream: stream.write(data)
            os.replace(name, destination)
        finally:
            Path(name).unlink(missing_ok=True)
    else:
        entry.artifacts = freeze_json(artifacts)
        if result['changed'] and command not in cursor_commands:
            entry.surgical_environment_dirty = True
    cache[identity] = (semantic_digest(persisted_record) if destination else None, engine, record,
                       entry.artifacts if entry is not None else None, base_scene)
    session.surgical_sessions = dict(list(cache.items())[-4:])
    return result
