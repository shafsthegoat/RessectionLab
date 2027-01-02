"""The Sandbox episode on the resident native physics world (``resectionlab._physics_cpp``): ``NativeEpisodeRunner``.

``surgical_live_loop.EpisodeRunner`` ticks the Python engine; this runner has the same sidecar interface (``post``,
``stop``, ``wait_finished``, ``run``) and the same stream contract (docs/episode-stream-contract.md) but the physics
is the native world's own tick thread, which never runs Python. The sidecar selects it for every Sandbox start
unless ``RESECTIONLAB_SANDBOX_WORLD=python``; without a qualified build that start is refused, never moved to the
Python engine. A session runs on one engine or the other, never both, and no physical state is mirrored between them:

* the native world is built once from the session's committed practice engine (its scene, hands and tool catalogue);
* Python posts commands to the native mailbox and reads published frames; ONE Python thread (the caller of ``run``)
  blocks in ``Runner.wait_serial`` (GIL released) and encodes what the desktop already decodes. It is I/O: it never
  ticks, and a slow reader gets the newest frame (skipped frames are counted), never a queue;
* the committed Python engine is only read (its static view answers ``requestView``, with the native hands in it) and
  is exactly as it was when the session ends, so Save/Rehearse see an unchanged practice endpoint. A native session
  is not saveable yet: ``saveEpisode`` is refused with ``EPISODE_SAVE_NOT_NATIVE``.

Tool contact is native (physics/contact.hpp): frames carry each tool's actual pose, its contact force and whether the
hand's cap held it, mapped to the POSE contact bits and to ``contactStop`` (``CONTACT_FORCE_LIMIT``); the deformed
cortex reaches the stream as the dense pial rows. Cutting is native (physics/cutting.hpp): an outcome carries the
sub-samples and cells its tool removed (``removedSubSamples``, ``removedCells``, ``materialChanged`` and the law), and
an apply whose law removed nothing says why (``NO_TISSUE_IN_CUTTING_REGION``, ``BELOW_CUTTING_LOAD``). What the native
world does not cover yet is not faked: a control it cannot run is an honest ``NOT_YET_NATIVE`` outcome with that
``noEffectReason``.

``RESECTIONLAB_NATIVE_TICK_TRACE=1`` makes the run count Python call events per thread (``sys.setprofile`` plus
``threading.setprofile_all_threads``) and put the Native gate's evidence in the summary: the tick thread's OS id,
whether any Python thread has that id, the Python calls counted on it (zero by construction, reported as evidence),
the publisher's and the mailbox threads' counts, and the runner's ``pythonEntries``.

Persistence views (``requestView`` of ``removed``, ``holds``, ``fluid``, ``cusaV4`` or ``nativeWorldV1``) are the native world's: a snapshot
taken at a tick boundary through the runner's mailbox is restored into a second world that is never ticked (``_Publication._native_view``).
``RESECTIONLAB_NATIVE_VIEW_TRACE=1`` prints the stages and the delivery of each requested view to stderr and
``RESECTIONLAB_NATIVE_POSE_TRACE=1`` the holds each published pose carried (development aids; nothing else changes).

Reset (S5): a Reset is a new practice episode on the same committed start, so it changes neither the immutable native
scene nor the settled baseline. The session keeps both for the start it built them from (keyed by the case, the
committed state id, the clock rate, the development start edits and recording) and a fresh episode of that
start restores the kept baseline in a new runner on the kept scene: no scene build and no settle. The baseline is the
runner's own retained snapshot after its start-up prime, so the restored world and its baseline digest are the ones a
rebuild gives. ``RESECTIONLAB_REFERENCE_PATHS=episode-rebuild-reset`` rebuilds them for every episode (before S5).
"""
from __future__ import annotations

import base64
import bisect
import collections
import json
import math
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np

from . import physics_world, reference_paths, simulation_profile
from . import surgical_start_edits as prepared_field
from . import surgical_state_stream as stream
from .surgical_episode_loop import CATCH_UP_POLICY, CHECKPOINT_PERIOD_S, SCHEMA as LOOP_SCHEMA
from .surgical_live_loop import (EPISODE_COMMANDS, EPISODE_MAX_WALL_S, EPISODE_RATE_WINDOW_S, EPISODE_STREAM,
                                 EpisodeViewFields, FieldPublisher, VIEW_FIELD_INTERVAL_S,
                                 _episode_instruments, _goal_outcome, _number, _percentiles, _requested_view)

ENGINE = 'native'
SELECTOR = 'RESECTIONLAB_SANDBOX_WORLD'
TRACE = 'RESECTIONLAB_NATIVE_TICK_TRACE'
RECORD = 'RESECTIONLAB_NATIVE_RECORD_DIR'   # development: keep each episode as a replayable recording in this directory
WAIT_S = 0.02            # the publisher also serves the Python mailbox (acknowledgements, views) at this cadence
FIELD_NAMES = {'materialBoundaryV1': stream.WALL, **stream.BY_NAME}
_STATUS = {'accepted': 'accepted', 'partial': 'partial', 'refused': 'rejected'}
NOT_YET_NATIVE = 'NOT_YET_NATIVE'
CONTACT_FORCE_LIMIT = 'CONTACT_FORCE_LIMIT'   # the hand's force or torque cap held the tool (physics/contact.hpp)
TOOL_CONTACT = 'TOOL_CONTACT'                 # the tool touches anatomy or the other tool
WORKING_SPACE_BUDGET_S = 1.5   # wall time the two readings of a requested working-space measure may take before it says it was not measured
TAKE_BACK_MM = 3.   # a ``place`` this near an instrument of its kind left in the field takes it back (grasp.cpp pickupRadiusMm)
NATIVE_VIEW_FIELDS = frozenset(('removed', 'holds', 'fluid', 'cusaV4', 'nativeWorldV1'))
NATIVE_MAX_WALL_S = 6 * 3600 + 120  # longest live operator session plus admission and stop


def selected():
    """Sandbox only: the native world, unless ``RESECTIONLAB_SANDBOX_WORLD=python`` selects the Python engine. A missing
    or stale build does not change the choice: the sidecar refuses the start (``PHYSICS_WORLD_UNAVAILABLE``)."""
    return os.environ.get(SELECTOR) != 'python'


# The desktop's tool parameter for an irrigator's flow (mm3/s, SurgicalPanel `flowMm3PerSecond`) and the native fluid family's
# (physics/fluid.hpp: ``irrigationMlPerMin`` on the hand, else ``irrigation`` x the instrument's maximum): 1 mm3/s = 0.06 mL/min.
MM3_PER_S_TO_ML_PER_MIN = 60. / 1000.


def _native_goal(goal, profile=None):
    """A goal as the native world takes it: the tool parameters the desktop sends mapped to the names the families read.

    The irrigator's flow is renamed (``flowMm3PerSecond`` becomes ``irrigationMlPerMin`` unless the goal names it); a tool
    without an irrigation part ignores the parameter. A live steer, move or withdrawal declares ``releasePush``: a tool
    leaning on what stops it leaves at once when pulled back (physics/contact.cpp RELEASE). With ``RESECTIONLAB_NATIVE_TURN_RELEASE=2`` a live move
    declares ``turnReleaseRevision`` 2: a turn to the side also leaves another instrument at once. A live release or letGo declares
    ``handBack``: a mounted instrument never vanishes from loaded tissue (physics/grasp.cpp). Recorded goals replay as recorded."""
    parameters = goal.get('parameters') or {}
    if not isinstance(parameters, dict):
        return goal
    read = simulation_profile.setting if profile is None else profile.values.get
    tracked = parameters.get('steeringRevision') == 2
    if tracked and reference_paths.use_reference('native-steering-1'):
        # Translate only a new operator command. The recorded goal contains
        # the selected law and caps. World restores and replays never consult
        # this process setting.
        parameters = {k: v for k, v in parameters.items() if k != 'steeringRevision'}
        goal = {**goal, 'parameters': parameters,
                'speedMmPerSecond': min(goal.get('speedMmPerSecond', 15.), 15.),
                'angularDegPerSecond': min(goal.get('angularDegPerSecond', 30.), 60.)}
    added = {}
    # G and held Space request a closed pair. Never promote the tray's
    # remembered aperture on an ordinary unpowered keyboard move.
    closing = goal.get('kind') in ('grasp', 'apply') or (goal.get('kind') in ('move', 'steer') and goal.get('apply'))
    if (closing and parameters.get('jawOpeningMm') == 0.
            and 'jawMotionRevision' not in parameters and read('RESECTIONLAB_NATIVE_JAW_MOTION') == '2'):
        added['jawMotionRevision'] = 2.
    if goal.get('kind') in ('steer', 'move', 'withdraw') and not parameters.keys() & {'pressN', 'releasePush'}:
        added['releasePush'] = 0. if tracked else 1.
    release_revision = read('RESECTIONLAB_NATIVE_STEER_RELEASE')
    # The recording carries this input law. Do not reinterpret tracked poses, explicit presses or old logs.
    velocity = goal.get('kind') == 'steer' and 'velocityMmPerSecond' in goal and not goal.get('pose')
    position = (release_revision == '4' and goal.get('kind') == 'move' and not goal.get('apply')
                and not goal.get('pivot') and not parameters.keys() & {'poseSampleRevision', 'jawMotionRevision'})
    if ((velocity or position)
            and not parameters.keys() & {'pressN', 'steerReleaseRevision'}
            and release_revision in ('2', '3', '4')):
        added['steerReleaseRevision'] = float(release_revision)
    if (read('RESECTIONLAB_NATIVE_TURN_RELEASE') == '2' and goal.get('kind') == 'move' and not goal.get('pivot')
            and {**added, **parameters}.get('releasePush') and 'turnReleaseRevision' not in parameters):
        added['turnReleaseRevision'] = 2.
    if goal.get('kind') in ('release', 'letGo') and 'handBack' not in parameters:
        added['handBack'] = 1.
    flow = parameters.get('flowMm3PerSecond')
    if 'irrigationMlPerMin' not in parameters and not isinstance(flow, bool) and isinstance(flow, (int, float)) and flow >= 0.:
        added['irrigationMlPerMin'] = float(flow) * MM3_PER_S_TO_ML_PER_MIN
    return {**goal, 'parameters': {**parameters, **added}} if added else goal


def _tip_readout(engine, sample):
    """Publisher only: resolve evidence for this outcome, never a newer pose or removal set."""
    name = sample['instrument']
    tip = np.asarray(sample['tipRasMm'], float)
    if name == 'navigation_pointer':
        from .surgical_navigation import pointer_screen, registration
        reading = pointer_screen(engine, registration(engine).to_image(tip))
    else:
        from .surgical_effects import probe_observation
        reader = SimpleNamespace(scene=engine.scene, _navigation=engine._navigation,
                                 state={'removed': sample['removed']})
        params = engine.parameters({'instrument': name, 'parameters': sample['parameters']})
        reading = probe_observation(reader, name, tip, sample['cells'], params)
    return {**reading, **{k: sample[k] for k in ('tipRasMm', 'contact', 'contactClasses', 'cells')}}


def _existing_rows(old_keys, keys):
    """Positions of a sparse update that changes neither the sorted key column nor its length."""
    at = np.searchsorted(old_keys, keys)
    if np.all(at < len(old_keys)) and np.array_equal(old_keys[at], keys):
        return at
    return None


def _coagulation_rows(held, keys, rows):
    """Merge ascending coagulation upserts into an immutable keyed snapshot."""
    old_keys, old_rows = held
    at = np.searchsorted(old_keys, keys)
    # Positions equal to len(old_keys) are the sorted arrivals past the end.
    in_bounds = np.searchsorted(at, len(old_keys))
    present = old_keys[at[:in_bounds]] == keys[:in_bounds]
    added_count = len(keys) - np.count_nonzero(present)
    if not added_count:
        updated = old_rows.copy()
        updated[at] = rows
        return old_keys, updated
    if len(keys) - added_count == len(old_keys):
        return keys, rows

    # Each preceding insertion shifts this update one position. Leave places
    # for the new keys, carry the old rows forward, and apply the updates.
    added = np.ones(len(keys), dtype=bool)
    added[:in_bounds] = ~present
    at += np.cumsum(added) - added
    size = len(old_keys) + added_count
    merged_keys = np.empty(size, dtype=old_keys.dtype)
    merged_rows = np.empty((size, old_rows.shape[1]), dtype=old_rows.dtype)
    retained = np.ones(size, dtype=bool)
    retained[at[added]] = False
    merged_keys[retained] = old_keys
    merged_rows[retained] = old_rows
    merged_keys[at[added]] = keys[added]
    merged_rows[at] = rows
    return merged_keys, merged_rows


class _WallSheets:
    """Project archived per-label extensions to the sheets that use them, before FIELD differencing.

    The grid already limits the search to 4 mm or the band radius from lost samples. Within
    that neighbourhood the renderer ignores same-sheet extensions. Only the minimum across
    the remaining donors at each target can enter its clip or its gradient stencil.
    """

    def __init__(self, scene):
        self.labels = np.asarray(scene.labels).reshape(-1)
        self.sheet = np.full(65536, -1, np.int8)
        self.donor = self.sheet.copy()
        self.representative = np.full(4, 65535, np.uint16)
        # Match headKind and brainLabelsOf in the native band. Vessels have a
        # physical row in the cortical band but do not extend through pia.
        for region in scene.regions:
            label, name, material = int(region['id']), region.get('name', ''), region['material']
            if material == 'bone':
                group = 1
            elif re.search('dura', name, re.I):
                group = 2
            elif re.search('scalp|galea|subcutaneous|head tissue|skin|muscle|fat|fascia', name, re.I):
                group = 0
            elif material in ('soft_tissue', 'functional_region', 'tumor', 'vessel'):
                group = 3
            else:
                continue
            self.sheet[label] = group
            if material != 'vessel':
                self.donor[label] = group
                self.representative[group] = min(self.representative[group], label)

    def project(self, keys, rows, held):
        n = int(np.searchsorted(keys, 0))
        if not n:
            return keys, rows
        target = (-1 - keys[:n]) % self.labels.size
        group = self.donor[rows[:n, 0] & 65535]
        keep = (group >= 0) & (self.sheet[self.labels[target]] != group)
        # One stable slot per sheet. The low word names a representative
        # label for routing only, never the physical owner of the sample.
        slots = -1 - target[keep] - group[keep].astype(np.int64) * self.labels.size
        if not len(slots):
            return keys[n:], rows[n:]
        order = np.argsort(slots)
        first = np.r_[0, np.flatnonzero(np.diff(slots[order])) + 1]
        unique = slots[order[first]]
        indices = np.flatnonzero(keep)[order]
        gaps = rows[indices]
        merged = gaps[first]
        merged[:, 0] = 0x30000 | self.representative[group[indices[first]]].astype(np.uint32)
        front = merged[:, 19:].view(np.int8)
        front[:] = np.minimum.reduceat(gaps[:, 19:].view(np.int8), first, axis=0)
        # Between FULLs all edits are monotone. An older donor may still
        # win where this delta carries only a different donor's new cut.
        if held is not None and len(held[0]):
            old = np.searchsorted(held[0], unique).clip(max=len(held[0])-1)
            match = held[0][old] == unique
            front[match] = np.minimum(front[match], held[1][old[match], 19:].view(np.int8))
        return np.concatenate((unique, keys[n:])), np.concatenate((merged, rows[n:]))


def _cavity_wall(session, engine, metadata):
    """The builder of the cavity wall the page draws (``physics/wall.hpp``), or None where the page has to build its own:
    without gap rows, without the registered pia it was given, or on a grid too large for the builder's indices. A Reset
    takes the last one up again."""
    from .surgical_pial_boundary import PROPERTY
    from .surgical_source_surfaces import VIEWER_PIA
    digests = (engine.scene.properties.get(PROPERTY) or {}).get('digests') or {}
    key = digests.get('positions'), digests.get('triangles')
    if (key not in VIEWER_PIA or not (metadata.get('nativeCutFront') and metadata.get('nativeGapRows')) or
            not physics_world.module().CavityWall.fits(engine.scene.labels.shape)):
        return None
    held = session.__dict__.get('native_cavity_wall')
    if held is None or held[0] != key or held[1] is not engine.scene.labels:
        affine, positions, normals, triangles = VIEWER_PIA[key]
        # `brainRegions` of operativeSourceScene.ts, `brainLabelsOf` and `wallTissueOf` (white, grey, rim, core, vessel).
        pial, brain, tissues = [], [], []
        for region in engine.scene.regions:
            label, name, material = int(region['id']), region.get('name', ''), region['material']
            named = lambda words: re.search(words, name, re.I) is not None
            head, solid = named('scalp|galea|subcutaneous|head tissue|skin'), material in ('soft_tissue', 'functional_region')
            if material == 'vessel':
                tissues.append((label, 4))
            elif material == 'tumor':
                tissues.append((label, 3 if named('core') else 2))
            elif solid and not head and not named('csf|ventric|fluid'):
                tissues.append((label, 0 if named('white|tract|brainstem|callos|capsule') else 1))
            if (solid or material == 'tumor') and not head:
                pial.append(label)
            if (solid or material in ('tumor', 'vessel')) and not head and not named('muscle|fat|fascia'):
                brain.append(label)
        wall = physics_world.module().CavityWall(np.ascontiguousarray(engine.scene.labels, np.uint16), affine[:3],
                                                 metadata['pialDistanceQuantumMm'], pial, brain, tissues, positions, normals, triangles)
        held = session.__dict__['native_cavity_wall'] = key, engine.scene.labels, wall
    return held[2]


class NativeFields:
    """The keyed field rows the native world published, as the stream encoder's buffers.

    ``take`` folds one coalesced delta (``Runner.take_fields`` rows: name, type, width, full, revision, keys, rows,
    deleted) into the held rows of its field and returns the stream field it changed, or None when the field is not one
    the stream carries as keyed rows (``unsupported`` names those; they are never silently renamed).
    """

    def __init__(self, wall_scene=None):
        self.incremental_wall = not reference_paths.use_reference('episode-wall')
        self.merge_coagulation = not reference_paths.use_reference('episode-coagulation-merge')
        self.wall_sheets = _WallSheets(wall_scene) if wall_scene is not None else None
        self.rows = {}                  # stream field -> (keys int32 [n], rows [n, width])
        self.revisions = {}
        self.unsupported = collections.Counter()

    def take(self, delta):
        field = FIELD_NAMES.get(delta['name'])
        if field == stream.PIAL_POSITIONS and delta['type'] == 'u32' and delta['width'] == 4:
            return self._take_pial(delta)
        if field is None or stream.TYPED[field][1] != 'keyed':
            self.unsupported[delta['name']] += 1
            return None
        name, kind, dtype, width = stream.TYPED[field]
        keys = np.asarray(delta['keys'], np.int64)
        deleted = np.asarray(delta['deleted'], np.int64)
        if field == stream.REMOVED_CELLS:
            # The stream's removed field is the set of emptied cells (rows of width 0); the world's rows also carry the
            # order they were emptied in, which this lane does not (it is an ascending key set, as the Python episode's).
            rows = np.zeros((len(keys), 0), '<i4')
        elif width is not None and width != delta['width']:
            self.unsupported[delta['name']] += 1
            return None
        else:
            rows = np.ascontiguousarray(delta['rows'], stream._DTYPE[dtype]).reshape(len(keys), delta['width'])
        if field == stream.WALL and self.wall_sheets is not None:
            if deleted.size:
                raise ValueError('EPISODE_WALL: grid restore requires FULL')
            keys, rows = self.wall_sheets.project(keys, rows, None if delta['full'] else self.rows.get(field))
        if (keys.size and (keys.min() < -2**31 or keys.max() >= 2**31)) or (deleted.size and (
                deleted.min() < -2**31 or deleted.max() >= 2**31)):
            raise ValueError('EPISODE_FIELD_KEY: a native field key does not fit the stream\'s int32 keys')
        held = self.rows.get(field)
        if (field == stream.WALL and self.wall_sheets is not None and self.incremental_wall and
                held is not None and not delta['full'] and rows.shape[1] == 35 and held[1].shape[1] == 35):
            self.rows[field] = stream.NativeWallBuffer.patch(held, keys.astype('<i4'), rows)
        elif held is not None and not deleted.size and np.array_equal(held[0], keys):
            # Stable support (a relaxing region). Never mutate an acknowledged or in-flight snapshot.
            self.rows[field] = (held[0], rows)
        elif delta['full'] or held is None:
            self.rows[field] = (keys.astype('<i4'), rows)
        elif field == stream.COAGULATION and not deleted.size and self.merge_coagulation:
            self.rows[field] = _coagulation_rows(held, keys.astype('<i4'), rows)
        elif not deleted.size and (at := _existing_rows(held[0], keys)) is not None:
            updated = held[1].copy()
            updated[at] = rows
            self.rows[field] = (held[0], updated)
        else:
            old_keys, old_rows = held
            keep = ~np.isin(old_keys, np.concatenate((keys, deleted)))
            merged_keys = np.concatenate((old_keys[keep], keys))
            merged_rows = np.concatenate((old_rows[keep], rows)) if keep.any() or len(keys) else old_rows[keep]
            order = np.argsort(merged_keys, kind='stable')
            self.rows[field] = (merged_keys[order].astype('<i4'), merged_rows[order])
        self.revisions[field] = int(delta['revision'])
        return field

    def _take_pial(self, delta):
        """``sourcePialBoundaryV1``: the world's rows keyed by vertex (vertex id, then the f32 bits of its voxel
        position; a vertex back at rest is erased) held as the stream's dense packet rows, every vertex away from rest
        in vertex order (``PialBand``'s form: the renderer puts any vertex it does not list back at rest)."""
        field = stream.PIAL_POSITIONS
        keys = np.asarray(delta['keys'], np.int64)
        rows = np.ascontiguousarray(delta['rows'], '<u4').reshape(len(keys), 4)
        held = None if delta['full'] else self.rows.get(field)
        if held is not None:
            old_keys, old_rows = held
            keep = ~np.isin(old_keys, np.concatenate((keys, np.asarray(delta['deleted'], np.int64))))
            keys, rows = np.concatenate((old_keys[keep], keys)), np.concatenate((old_rows[keep], rows))
        order = np.argsort(keys, kind='stable')
        self.rows[field] = (keys[order], rows[order])
        self.revisions[field] = int(delta['revision'])
        return field

    def buffer(self, field):
        if field == stream.WALL and self.wall_sheets is not None:
            wall = self.rows[field]
            return wall if isinstance(wall, stream.NativeWallBuffer) else stream.NativeWallBuffer(wall)
        if field == stream.PIAL_POSITIONS:
            return self.rows[field][1]
        return self.rows[field]


class _CallCounter:
    """Python call events per thread: the Native gate's evidence in the real process (not a sample: every event)."""

    def __init__(self):
        self.calls = collections.Counter()

    def __call__(self, frame, event, arg):
        if event == 'call':
            self.calls[threading.get_ident()] += 1

    def install(self):
        threading.setprofile_all_threads(self)
        sys.setprofile(self)

    def remove(self):
        sys.setprofile(None)
        threading.setprofile_all_threads(None)


def _rebuild_reset():
    return 'episode-rebuild-reset' in os.environ.get('RESECTIONLAB_REFERENCE_PATHS', '').replace(' ', '').split(',')


BODY_SOFT_ENV = 'RESECTIONLAB_NATIVE_BODY_SOFT'
MOVED_BODIES_ENV = 'RESECTIONLAB_NATIVE_MOVED_BODIES'
GRIP_ENV = 'RESECTIONLAB_NATIVE_GRIP'
SEPARATION_ENV = 'RESECTIONLAB_NATIVE_SEPARATION'


def _body_soft_revision():
    value = simulation_profile.setting(BODY_SOFT_ENV, '1')
    if value not in ('1', '2', '3'):
        raise ValueError(f'{BODY_SOFT_ENV} must be 1, 2 or 3')
    return int(value)


def _grip_revision():
    """2: the grip holds along the whole jaw and passes to a piece that comes free (``physics/grasp.hpp``); 3: and presses all that
    lies between the jaws, attached and free."""
    value = simulation_profile.setting(GRIP_ENV, '1')
    if value not in ('1', '2', '3'):
        raise ValueError(f'{GRIP_ENV} must be 1, 2 or 3')
    return int(value)


def _separation_revision():
    """2: tissue pulled past its tear strain parts along cell faces and loses nothing (``physics/attach.hpp``); 3: and a free
    piece gives way where it touches (``physics/rigid_yield.hpp``); 4: but bone is a wall to it (``physics/rigid_core.hpp``)."""
    value = simulation_profile.setting(SEPARATION_ENV, '1')
    if value not in ('1', '2', '3', '4'):
        raise ValueError(f'{SEPARATION_ENV} must be 1, 2, 3 or 4')
    return int(value)


def _moved_bodies(engine):
    """The exposure bodies off rest that contact holds as fixed obstacles; None under ``RESECTIONLAB_NATIVE_MOVED_BODIES=1`` or an earlier
    projection law, where they stop nothing. ``_edited_start`` declares movedBodyRevision 3, or 2 when the variable says so."""
    from . import physics_clearance
    law = simulation_profile.setting(MOVED_BODIES_ENV, '3')
    if law not in ('1', '2', '3'):
        raise ValueError(f'PHYSICS_CONTACT_INVALID: {MOVED_BODIES_ENV} is 1, 2 or 3')
    current = law != '1' and simulation_profile.setting('RESECTIONLAB_NATIVE_PROJECTION', '4') in ('3', '4', '5')
    return physics_clearance.displaced_bodies(engine) if current else None


def _edited_start(native, scene, hands, rate, owned=None, moved=None, vessel_ties=None, declared=None):
    """The baseline the Runner restores before retaining its own Reset snapshot (None: the built world as it is).

    ``owned`` ({body: cells}, ``physics_world.moved_body_cells``): the cells of exposure bodies moved off their rest
    pose (a folded dura or scalp flap, a parked bone flap) are owned by their body, so contact does not meet material
    the grid still holds where the body lay; ``moved`` (``_moved_bodies``) poses them as its obstacles. ``declared`` (surgical_start_edits.py): the prepared field
    the start records. Development only: the solids of ``RESECTIONLAB_NATIVE_START_EDITS`` cleared."""
    edits = json.loads(simulation_profile.setting('RESECTIONLAB_NATIVE_START_EDITS', '[]'))
    if not isinstance(edits, list) or not all(isinstance(e, dict) for e in edits):
        raise ValueError('MATERIAL_EDIT_INVALID: expected a JSON list of solids and scripted setups')
    body_soft = _body_soft_revision()
    support = int(simulation_profile.setting('RESECTIONLAB_NATIVE_SUPPORT', '2'))
    grip, separation = _grip_revision(), _separation_revision()
    if not edits and not declared and not owned and body_soft == 1 and support == 2 and grip == 1 and separation == 1:
        return None, 0
    world = native.World(scene, hands, rate)
    world.rigid.set_body_soft_revision(body_soft)
    if world.grid is None:   # nor a grip, nor anything to part
        if not edits and not declared:
            return world.snapshot(), 0
        raise ValueError('MATERIAL_EDIT_INVALID: start has no native material grid')
    if grip != 1:
        world.grasp.set_grip_revision(grip)
    if separation != 1:
        world.attach.set_parameters({'separationRevision': separation})
    if support != 2:
        parameters = {'supportRevision': support}
        if support == 6 and vessel_ties is not None:
            parameters.update({key: vessel_ties[key] for key in ('vesselLabels', 'tiedLabels')})
        world.attach.set_parameters(parameters)
    for body, cells in (owned or {}).items():
        for cell in cells:
            world.grid.set_owner(int(cell), int(body))
    if owned and moved is not None:
        world.contact.set_moved_bodies(moved.centres, moved.cells, int(simulation_profile.setting(MOVED_BODIES_ENV, '3')))
    if declared:
        prepared_field.clear(world, *declared)
    for edit in edits:
        if edit.get('kind') in ('capsule', 'box'):
            world.grid.clear_solid(edit, edit.get('classes'))
        else:
            _scripted_setup(world, scene, edit)
    return world.snapshot(), len(edits)


def _capsule_cells(scene, a, b, radius, classes=None):
    """Source cells whose centre lies within ``radius`` mm of the segment a-b (RAS mm), optionally of material classes."""
    affine, shape = np.asarray(scene.affine, float), scene.shape
    a, b = np.asarray(a, float), np.asarray(b, float)
    inverse = np.linalg.inv(affine)
    corners = np.array([[*p, 1.] for p in (a, b)]) @ inverse.T
    reach = radius / min(np.linalg.norm(affine[:3, :3], axis=0)) + 1
    lo = np.maximum(np.floor(corners[:, :3].min(0) - reach), 0).astype(int)
    hi = np.minimum(np.ceil(corners[:, :3].max(0) + reach), np.asarray(shape) - 1).astype(int)
    ijk = np.stack(np.meshgrid(*(np.arange(l, h + 1) for l, h in zip(lo, hi)), indexing='ij'), -1).reshape(-1, 3)
    ras = ijk @ affine[:3, :3].T + affine[:3, 3]
    d = b - a
    t = np.clip(((ras - a) @ d) / max(d @ d, 1e-12), 0., 1.)
    near = np.linalg.norm(ras - (a + t[:, None] * d), axis=1) <= radius
    ijk = ijk[near]
    if classes is not None:
        materials = {row['label']: row['material'] for row in scene.label_table}
        labels = scene.labels[ijk[:, 0], ijk[:, 1], ijk[:, 2]]
        ijk = ijk[np.array([materials.get(int(label)) in classes for label in labels], bool)]
    return ((ijk[:, 0] * shape[1] + ijk[:, 1]) * shape[2] + ijk[:, 2]).astype(np.int64)


def _scripted_setup(world, scene, edit):
    """Development and test only (``RESECTIONLAB_NATIVE_START_EDITS``, never reachable from the interface): one scripted
    setup of the start world through the families' own entry points (docs/desktop-workflow.md, native paragraph)."""
    kind = edit.get('kind')
    if kind == 'fill':
        # Liquid in the open space of the cells within halfMm of point, below the level through point (fluid source).
        point, half = np.asarray(edit['point'], float), float(edit.get('halfMm', 6.))
        inverse = np.linalg.inv(np.asarray(scene.affine, float))
        centre = (inverse @ [*point, 1.])[:3]
        reach = half / min(np.linalg.norm(np.asarray(scene.affine, float)[:3, :3], axis=0))
        box = [int(v) for axis in range(3) for v in (np.floor(centre[axis] - reach), np.ceil(centre[axis] + reach))]
        g = np.asarray(scene.gravityRasMPerS2, float)
        if not np.linalg.norm(g):
            raise ValueError('MATERIAL_EDIT_INVALID: a fill needs the posture\'s gravity')
        level = float(-(g / np.linalg.norm(g)) @ point)
        world.fluid.fill_below(world, box, level, edit.get('species', 'irrigant'))
    elif kind == 'externalCut':
        # A cut through the material of the given classes (a vessel), booked as injury as the cutting laws book it.
        cells = _capsule_cells(scene, edit['a'], edit['b'], float(edit['radius']), edit.get('classes'))
        world.external_cut(cells, np.full(len(cells), 2**64 - 1, np.uint64), int(edit.get('cause', 1)))
    elif kind == 'damage':
        cells = _capsule_cells(scene, edit['a'], edit['b'], float(edit['radius']), edit.get('classes'))
        world.fluid.add_damage(cells.tolist(), float(edit.get('omega', 1.)))
    elif kind == 'heat':
        cells = _capsule_cells(scene, edit['a'], edit['b'], float(edit['radius']), edit.get('classes'))
        for cell in cells:
            world.heat_pulse(int(cell), float(edit['joulesPerCell']))
    elif kind == 'ticks':
        for _ in range(int(edit['n'])):
            world.tick()
    elif kind == 'hold':
        if 'declareHalfMm' in edit:
            world.soft.declare(edit['region'], edit['rest'], [float(edit['declareHalfMm'])] * 3)
        world.soft.set_hold(edit['region'], int(edit.get('id', 1)), edit['rest'], edit['target'],
                            float(edit.get('stiffness', 1.)))
    elif kind == 'release':
        world.soft.remove(edit['region'], int(edit.get('id', 1)))
    elif kind == 'declare':
        world.soft.declare(edit['region'], edit['centre'], edit['half'])
    elif kind == 'releaseTies':
        # Ties of a soft layer to the bone under it released in an oriented box (an elevator under a flap).
        world.soft.release_ties(edit['region'], edit['centre'], edit['half'], edit.get('axes'))
    else:
        raise ValueError(f'MATERIAL_EDIT_INVALID: unknown start edit {kind!r}')


def _native_instruments(engine, scene):
    entries = _episode_instruments(engine)
    if any(t['numbers'].get('biteRevision') == 1 for t in scene.instruments):
        from .surgical_tools import BONE_PUNCH
        shape = scene.tool_shape(BONE_PUNCH['id'])
        entries[BONE_PUNCH['id']] = dict(BONE_PUNCH, defaultParameters={'jawOpeningMm': shape['defaultAperture']},
                                         parameterLimits={'jawOpeningMm': [shape['minAperture'], shape['maxAperture']]})
    return entries


def _rest_sample_masks(material):
    """Static native pia coverage for display. Wall deltas cover edits only.

    Mirror MaterialGrid::rest_mask with the table already supplied to Scene.
    A row is a flat cell key and two little-endian uint32 words. Full cells
    need no row. A zero mask is meaningful even when the label is present.
    """
    if not material or material['subSamplesPerAxis'] != 4:
        return None
    keys = np.asarray(material['piaCells'])
    if not len(keys):
        return None
    if keys.min() < 0 or keys.max() > 0xffffffff:
        raise ValueError('Native display material key outside uint32')
    values = np.asarray(material['piaValues']).reshape(len(keys), 64)
    words = np.packbits(values > 0, axis=1, bitorder='little').view('<u4')
    needed = (words != 0xffffffff).any(axis=1)
    rows = np.empty((int(needed.sum()), 3), dtype='<u4')
    rows[:, 0] = keys[needed]
    rows[:, 1:] = words[needed]
    return base64.b64encode(rows).decode('ascii')


def _native_world_display(engine, scene):
    """What the renderer needs to draw the native families' rows that the stream does not carry: the world's one
    gravity direction (RAS unit, None without a posture: the liquid then has no level), as the scene was built with."""
    from .surgical_position import describe_position
    position = engine.state.get('patientPosition')
    gravity = None if position is None else np.asarray(describe_position(position)['gravityRasMPerS2'], float)
    norm = None if gravity is None else float(np.linalg.norm(gravity))
    instruments = scene.instruments
    aperture = {t['id']: {key: t['numbers'][key] for key in ('apertureRevision', 'gripForceCapN', 'gripStiffnessNPerMm')}
                for t in instruments if t['numbers'].get('apertureRevision') == 2}
    # What the hands' own revisions are, where the scene declares them: the page asks for that stroke law and for no other.
    declared = {key: int(t['numbers'][key]) for t in instruments for key in ('strokeRevision', 'bringPathRevision') if key in t['numbers']}
    return {'schema': 'resectionlab.native-world-display.v1',
            **({'apertureParameters': aperture} if aperture else {}),
            **declared,
            **({'scalpModulusMpa': physics_world.SCALP_LAW_2['youngPa'][0] / 1e6} if physics_world.revision_of('SCALP_LAW') >= 2 else {}),
            'assembliesV1': [scene.tool_shape(t['id']) for t in instruments],
            'labelDensitiesV1': [[row['label'], row['properties']['densityKgPerM3']] for row in scene.label_table
                                 if 'densityKgPerM3' in row['properties']],
            'gravityRasUnit': None if not norm else (gravity / norm).tolist(),
            'fields': [stream.TYPED[f][0] for f in (stream.FLUID_SPECIES, stream.WOUNDS, stream.COAGULATION,
                                                    stream.RIGID_BODIES, stream.DETACHED_CELLS, stream.TEMPERATURE,
                                                    stream.FLUID_LEDGER, stream.INJURY, stream.RELEASED_INSTRUMENTS,
                                                    stream.BODY_CELLS, stream.CRUMBS, stream.LOOSE_LEDGER,
                                                    stream.START_ISLANDS, stream.STAYS, stream.SOFT_NODES, stream.SOFT_PIECES,
                                                    *([stream.CUT_LINKS] if any('edgeSplitRevision' in t['numbers'] for t in instruments) else []))]}


def _collect_tick_times(previous, stats):
    """Append just the unseen native samples, or mark a lost ring interval unknown."""
    if previous is None:
        return None
    count = stats['ticks'] - len(previous)
    if count < 0 or count > len(stats['recentTickMs']):
        return None
    if count:
        previous.extend(stats['recentTickMs'][-count:])
    return previous


class _Recording:
    """Optional local replay. Keep a prefix of completed ticks even if the process never gets to stop()."""

    def __init__(self, directory, episode_id, runner, inputs, hands, rate, scene_digest, admission_revision,
                 start_edits=None, *, profile=None, profiled_scene_digest=None, delivery=None):
        stamp = time.strftime('%Y%m%dT%H%M%S')
        name = re.sub(r'[^A-Za-z0-9_.-]', '_', episode_id)[:64]
        self.out = os.path.join(directory, f'{stamp}-{name}')
        self.runner, self.inputs = runner, inputs
        self.admission_revision = admission_revision
        self.measure_hands = os.environ.get('RESECTIONLAB_HANDS_TIMING') == '1'
        self.tick_times = []
        self.families = [] if self.measure_hands else None
        self.meta = {'episodeId': episode_id, 'rateHz': rate, 'hands': hands, 'sceneDigest': scene_digest}
        if profile is not None:
            self.meta.update(simulationProfile=profile.declaration(), profiledSceneDigest=profiled_scene_digest,
                             delivery=delivery)
        if start_edits:
            self.meta[prepared_field.PROPERTY] = start_edits
        self.done = threading.Event()
        self.writer = threading.Thread(target=self._journal, name='native-episode-recorder', daemon=True)
        self.writer.start()

    def _begin(self):
        import pickle
        os.makedirs(self.out, exist_ok=True)
        with open(os.path.join(self.out, 'scene.pkl'), 'wb') as stream:
            pickle.dump(self.inputs, stream, protocol=5)
        with open(os.path.join(self.out, 'baseline.bin'), 'wb') as stream:
            stream.write(self.runner.baseline())
        self.inputs = None

    def _publish(self, name, meta):
        path = os.path.join(self.out, name)
        with open(path + '.tmp', 'w') as stream:
            json.dump(meta, stream, indent=1)
        os.replace(path + '.tmp', path)

    def _journal(self):
        try:
            self._begin()
            last_prefix = None
            while not self.done.is_set():
                if self.measure_hands:
                    # Drained by the recording thread. The native ring holds 4096 ticks.
                    self.tick_times = _collect_tick_times(self.tick_times, self.runner.stats())
                    # A long, two-pen take otherwise rewrites the entire history every two seconds.
                    if last_prefix is not None and time.monotonic() - last_prefix < 30.:
                        self.done.wait(2.)
                        continue
                    last_prefix = time.monotonic()
                # Read the published boundary first. At r, commands logged at r or later
                # belong to a future (possibly still running) tick. Never read the live world.
                r = int(self.runner.revision)
                log = [item for item in self.runner.command_log() if item[0] < r]
                self._publish('recording.partial.json', {'schema': 'resectionlab.native-prefix.v1', **self.meta,
                              'revision': r, 'log': log, 'inputAdmissionRevision': self.admission_revision})
                self.done.wait(2.)
        except Exception as error:  # noqa: BLE001 - recording must never stop the session
            print(f'{RECORD}: prefix failed: {error!r}', file=sys.stderr, flush=True)

    def finish(self, admission):
        self.done.set()
        self.writer.join()
        try:
            if self.inputs is not None:
                self._begin()
            runner = self.runner
            with open(os.path.join(self.out, 'final.bin'), 'wb') as stream:
                stream.write(runner.snapshot())
            stats = runner.stats()
            meta = {'schema': 'resectionlab.native-recording.v1', **self.meta, 'revision': int(runner.revision),
                    'finalDigest': runner.digest(), 'log': runner.command_log(), **admission,
                    'stats': {key: stats[key] for key in ('ticks', 'overruns', 'commands', 'resets', 'maxBehindTicks', 'solveWorkers',
                                                          'pausedWallSeconds', 'wallSeconds', 'simSeconds', 'tickMs')}}
            self._publish('recording.json', meta)
            if self.measure_hands:
                self._publish('hands-ticks.json', {'episodeId': meta['episodeId'], 'ticks': stats['ticks'],
                                                  'tickMs': _collect_tick_times(self.tick_times, stats)})
            partial = os.path.join(self.out, 'recording.partial.json')
            if os.path.exists(partial):
                os.unlink(partial)
            print(f'{RECORD}: episode recorded in {self.out}', file=sys.stderr, flush=True)
        except Exception as error:  # noqa: BLE001 - development aid only
            print(f'{RECORD}: recording failed: {error!r}', file=sys.stderr, flush=True)


def _relieves_load(goal, frame, rate, *, own_hand=False):
    """Admission only. Read both hands from one publication without consuming Runner.frame() events."""
    kind = goal['kind']
    if kind == 'withdraw':
        return True
    if (not frame or kind not in ('move', 'steer', 'place') or goal.get('apply')
            or (goal.get('parameters') or {}).get('pressN', 0.) > 0.):
        return False
    hand, mate = frame['hands']
    if hand['slot'] != goal['slot']:
        hand, mate = mate, hand

    def loaded(h):
        return h['limited'] or h['tissueReactionN'] > 0. or any(h['contactForceN']) or any(h['reactionN'])

    if not loaded(hand):
        # Only the other hand bears load. A placement still has to pass the exterior guard.
        return not own_hand and loaded(mate) and (kind != 'place' or not hand['inserted'])
    if kind == 'place':
        return False
    if kind == 'steer':
        delta = goal['velocityMmPerSecond']
    else:
        # The native controller steers the spring's command, not the constrained tip. A pivot
        # can change this first step or turn in place, so use the actual steering law.
        spec = physics_world.module().validate_goal(goal)
        command = dict(position=hand['commandPosition'], quaternion=hand['commandQuaternion'])
        parameters = goal.get('parameters') or {}
        if parameters.get('poseSampleRevision') == 2:
            axes = parameters.get('poseSampleAxes', 3)
            if axes not in (1, 3):
                return False  # a stationary pose or a turn alone does not unload translation
            if axes == 1:
                spec['pose']['quaternion'] = command['quaternion']
        intent = dict(target=spec['pose'], speedMmPerSecond=spec['speedMmPerSecond'],
                      angularDegPerSecond=spec['angularDegPerSecond'], pivot=spec['pivot'])
        step, moved, blocked = physics_world.module().steer_pose(command, intent, 1. / rate)
        if blocked or not moved:
            return False
        delta = np.subtract(step['position'], command['position'])
    # Contact::force is the hand ON the tool. Grasp::reaction is already ON the hand.
    # A positive projection along the resultant reaction unloads the hand to first order.
    reaction = np.subtract(hand['reactionN'], hand['contactForceN'])
    return np.dot(delta, reaction) > 1e-12 * math.hypot(*delta) * math.hypot(*reaction)


def _native_unit_policy():
    window = int(simulation_profile.setting('RESECTIONLAB_NATIVE_UNIT_WINDOW', '1'))
    if window not in (1, 2, 3):
        raise ValueError('EPISODE_INVALID: native unit window')
    # Independent benchmarks of multi-unit delivery still use the full
    # configured window. The spare slot only applies to the ordinary lane.
    reserve = (window == 1 and simulation_profile.setting('RESECTIONLAB_NATIVE_REMOVAL_CREDIT') == '1'
               and not reference_paths.use_reference('episode-single-credit'))
    return (2 if reserve else window), reserve


class NativeEpisodeRunner:
    """One persistent episode on the native world: its mailbox (any thread) and its run (the one publisher thread)."""

    engine = ENGINE

    def __init__(self, episode_id, *, real_time=True, max_wall_seconds=EPISODE_MAX_WALL_S, clock=time.perf_counter,
                 profile=None, **_ignored):
        if not isinstance(episode_id, str) or not 0 < len(episode_id.encode()) <= 128:
            raise ValueError('EPISODE_INVALID: episode id')
        self.episode_id = episode_id
        self.profile = (profile if isinstance(profile, simulation_profile.SimulationProfile)
                        else simulation_profile.resolve(profile))
        self.real_time = bool(real_time)
        self.unit_window = 0
        self.removal_credit = False
        self.pose_lane = False
        self.max_wall_seconds = _number(max_wall_seconds, 'maxWallSeconds', 0., NATIVE_MAX_WALL_S)
        self.clock = clock
        self._measure_latency = (os.environ.get('RESSECTIONLAB_EPISODE_LATENCY') == '1'
                                 or os.environ.get('RESECTIONLAB_HANDS_TIMING') == '1')
        self._lock = threading.RLock()
        self._runner = None                 # the native Runner once ``run`` built it
        self._publication = None            # the publisher thread's state once the world runs (working-site queries read its view world)
        self._early = []                    # before the runner exists: (sequence, native commands, arrival, input epoch)
        self._seq = 0
        self._accepted_behind = collections.Counter()
        self._refused_behind = 0
        self._block_all = reference_paths.use_reference('native-input-block-all')
        self._hand_inputs = dict(left=0, right=0)
        self.tool_goals = 0   # goals and cancels posted: a working-space measure under way gives up when the hands are used
        self._stop = None
        self._stop_seq = None
        self._replayed = False              # the hands follow a recording (``_replay_inputs``); other hand commands are refused
        self._paused = False                # the mailbox view: a pauseEpisode was posted and no resumeEpisode after it
        self._apply_only = set()            # stationary apply goals, distinct from powered movement
        self._jaw_moves = {}                # input -> revision 2 target, None for a revision 1 move
        self._seqmap = {}                   # native sequence -> the stream's inputSeq
        self._entry_native, self._entry_python = [0], [0]   # ordered: input sequence applied once native seq applied
        self._pymail = collections.deque()  # commands the publisher thread serves: (seq, command, payload, arrived)
        self._pending_controls = []         # (native seq, 'paused'|'resumed', python seq)
        self._pending_cancels = {}          # native seq of a cancelGoal -> (python seq, slot)
        self._contact_stops = {}            # slot -> {'armed': bool}: a move goal that ends at the hand's first contact (parameters.stopOnContact)
        self._view_seq = None
        self._mailbox_threads = set()
        self.finished = threading.Event()
        self.thread = None
        self.publisher = None
        self.fields = NativeFields()
        self._arrivals = {}
        self.continued = False              # the world began from the snapshot the previous episode of this practice ended with
        self.cavity = None                  # builds the page's cavity wall from the rows of each unit (None: the page does)
        self.wall = None                    # the MaterialWall that describes the published wall rows (None: no wall)
        self._epoch_start = time.time()
        self._monotonic_start = None

    # --- mailbox: any thread -------------------------------------------------------------------------------------
    def bring_interrupted(self, slot):
        """Capture before the query thread starts. Only this hand, pause and shutdown interrupt it."""
        seen = self._hand_inputs[slot]
        return lambda: self._hand_inputs[slot] != seen or self._paused or self._stop is not None

    def working_site(self, found, point, outward, slot, roll, *, surface=False, touching=False, press=True):
        """The clearance answer of the running episode (``_Publication.working_site``), or None before the world exists."""
        publication = self._publication
        if publication is None or publication.scene is None or self._stop is not None:
            return None
        if touching:
            seen = self.tool_goals
            return publication.working_touching(slot, point, touching, interrupted=lambda: self.tool_goals != seen)
        if surface:
            return publication.working_surface(point, outward, slot, roll, press=press)
        return publication.working_site(found, point, outward, slot, roll)

    @property
    def _allow_unloading(self):
        return not self._block_all and self.profile.native('INPUT_ADMISSION') in ('3', '4', '5', '6')

    def _admission(self):
        status = self._runner.input_status()
        scheduler = self._runner.input_admission_revision
        return {'inputAdmissionRevision': 3 if self._allow_unloading and scheduler == 2 else scheduler,
                'inputAdmission': {'warnTicks': status['warnTicks'], 'refuseTicks': status['refuseTicks'],
                                   'acceptedBehind': sum(self._accepted_behind.values()),
                                   'acceptedBehindByCommand': dict(self._accepted_behind),
                                   # when a tick may begin: with a fresh input, up to a period early, or only when it is due
                                   'tickStart': 'schedule' if reference_paths.use_reference('native-tick-on-schedule') else 'input',
                                   'refusedBehind': self._refused_behind, 'reason': 'SIMULATION_BEHIND'}}

    def post(self, command, *, admitted=None, **payload):
        """Queue one command (EPISODE_COMMANDS); returns the sequence it was assigned (the stream's ``inputSeq`` once
        applied), or False once the episode is stopping. Native commands go to the native mailbox at once. A powered
        press returns only when the world has decided it; ``admitted`` is called with its sequence before that."""
        # Keep the mailbox measurement distinct from the ordinary input time. The latter
        # must survive the app queue even with latency measurement and recording disabled.
        measure = self._measure_latency and command in ('setGoal', 'episodeAck')
        timed = self.real_time and command in ('setGoal', 'cancelGoal')
        received = time.time() if timed or measure else None
        # On the steady clock of the ticks it is compared with: the system clock drifts from it by some ms in a long session.
        arrived = None
        if measure:
            steady = self._monotonic_start
            arrived = received if steady is None else self._epoch_start + time.monotonic() - steady
        input_epoch = None
        if timed:
            input_epoch = received
            if 'inputEpochMs' in payload:
                supplied = _number(payload.pop('inputEpochMs'), 'inputEpochMs', 0.) / 1000.
                input_epoch = min(received, supplied)
        refusal = None
        if command not in EPISODE_COMMANDS:
            raise ValueError('EPISODE_INVALID: command')
        if command == 'setGoal':
            goal, stroke = payload.get('goal'), None
            if isinstance(goal, dict) and 'stroke' in goal:
                stroke = goal['stroke']
                goal = {**{key: value for key, value in goal.items() if key != 'stroke'}, 'pose': {'position': [0., 0., 0.], 'quaternion': [0., 0., 0., 1.]}}
                if (stroke not in ('touch', 'feed') or goal.get('kind') != 'move' or goal.get('apply') is not True
                        or isinstance(goal.get('parameters'), dict) and goal['parameters'].get('steeringRevision') == 2):
                    raise ValueError('EPISODE_GOAL_INVALID: stroke')
            payload = {'goal': self._valid_goal(goal), **({'stroke': stroke} if stroke else {})}
            refusal = self._place_refusal(payload['goal'])
        elif command == 'cancelGoal':
            if payload.get('slot') not in ('left', 'right'):
                raise ValueError('EPISODE_INVALID: slot')
        elif command == 'episodeAck':
            if type(payload.get('revision')) is not int or payload['revision'] < 0:
                raise ValueError('EPISODE_INVALID: revision')
        elif command == 'saveEpisode':
            if not isinstance(payload.get('path'), str) or not payload['path']:
                raise ValueError('EPISODE_INVALID: path')
            raise ValueError('EPISODE_SAVE_NOT_NATIVE: a native Sandbox session is not saveable yet; the committed '
                             'practice endpoint is unchanged, and the Python engine saves')
        elif command in ('pauseEpisode', 'resumeEpisode'):
            payload = {}
        elif command == 'requestView':
            fields = payload.get('fields')
            if 'fields' in payload and (not isinstance(fields, list) or len(fields) > 128
                                        or any(not isinstance(name, str) or not 0 < len(name) <= 128 for name in fields)):
                raise ValueError('EPISODE_INVALID: fields')
            payload = {'fields': None if fields is None else tuple(dict.fromkeys(fields))}
        with self._lock:
            if self._stop is not None:
                return False
            self._mailbox_threads.add(threading.get_ident())
            self._seq += 1
            seq = self._seq
            if command in ('setGoal', 'cancelGoal'):
                self.tool_goals += 1
                self._hand_inputs[payload['goal']['slot'] if command == 'setGoal' else payload['slot']] += 1
            disengaging = False
            # Decide on the live clock, including time spent in an unfinished tick. A refusal
            # has an input sequence and an effect, but no command in the physics replay.
            if self.real_time and self._runner is not None and not self._paused:
                status = self._runner.input_status()
                if (status['blocked'] and command == 'setGoal' and self._allow_unloading
                        and self._runner.input_admission_revision >= 5 and self._publication is not None
                        and self._publication.frame):
                    # Space toggles an in-hand line. Resolve the release at admission so a
                    # slipped bite cannot turn this request into a fresh application.
                    goal = payload['goal']
                    if (goal['kind'] == 'apply' and goal.keys() <= {'kind', 'slot', 'parameters'}
                            and (goal.get('parameters') or {}).keys() <= {'jawOpeningMm'}
                            and any(h['slot'] == goal['slot'] and h.get('holding') == 'stay'
                                    for h in self._publication.frame['hands'])):
                        payload = {'goal': {'kind': 'release', 'slot': goal['slot']}}
                if (status['blocked'] and command == 'setGoal'
                        and payload['goal']['kind'] not in ('deactivate', 'release', 'letGo')
                        and not (self._allow_unloading and _relieves_load(
                            payload['goal'], self._publication.frame if self._publication else None, self._runner.rate_hz))):
                    self._refused_behind += 1
                    self._pymail.append((seq, 'refuse', {'command': command, 'reason': 'SIMULATION_BEHIND', **payload}, arrived))
                    self._python_entry(seq)
                    return seq
                if (command == 'setGoal' and self._allow_unloading and status['behindTicks'] >= 1
                        and self._runner.input_admission_revision >= 6):
                    # A free hand may be admitted while its mate bears load,
                    # but that is never permission to run the free hand early.
                    goal = payload['goal']
                    disengaging = (goal['kind'] in ('release', 'deactivate', 'letGo') or _relieves_load(
                        goal, self._publication.frame if self._publication else None, self._runner.rate_hz,
                        own_hand=True))
                if (not refusal and status['warnTicks'] <= status['behindTicks']
                        and (self._allow_unloading or status['behindTicks'] < status['refuseTicks'])):
                    self._accepted_behind[command] += 1
            if command == 'setGoal':
                goal = payload['goal']
                if goal.get('kind') == 'move' and (goal.get('parameters') or {}).get('stopOnContact'):
                    self._contact_stops[goal.get('slot')] = {'armed': False}
                else:
                    self._contact_stops.pop(goal.get('slot'), None)
            elif command == 'cancelGoal':
                self._contact_stops.pop(payload.get('slot'), None)
            elif command in ('pauseEpisode', 'stopEpisode'):
                self._contact_stops.clear()
            if command == 'stopEpisode':
                self._begin_stop(str(payload.get('reason') or 'Stopped.')[:200], seq)
                return seq
            if self._replayed and command in ('setGoal', 'cancelGoal'):
                refusal = 'INPUTS_REPLAYED'
            if command in ('setGoal', 'cancelGoal') and (self._paused or refusal):
                self._pymail.append((seq, 'refuse', {'command': command, 'reason': 'EPISODE_PAUSED' if self._paused else refusal, **payload}, arrived))
                self._python_entry(seq)
                return seq
            if command in ('episodeAck', 'requestView'):
                if command == 'requestView':
                    self._view_seq = seq
                    self._pymail = collections.deque(item for item in self._pymail if item[1] != 'requestView')
                self._pymail.append((seq, command, payload, arrived))
                self._python_entry(seq)
                return seq
            if 'stroke' not in payload:
                native = self._native_command(command, payload)
                if disengaging:
                    # End any queued or timed action before taking a new
                    # increment. Record both ordinary commands at the actual
                    # boundaries. Keep the acquisition time for live expiry.
                    native[0]['unloading'] = True
                    native.insert(0, dict(command='cancelGoal', slot=payload['goal']['slot'],
                                          reason='DISENGAGING', internal=True))
                if self._runner is None:
                    self._early.append((seq, native, arrived, input_epoch))
                else:
                    self._post_native(seq, native, arrived, input_epoch)
                if command == 'pauseEpisode':
                    for slot in self._hand_inputs:
                        self._hand_inputs[slot] += 1
                    self._paused = True
                elif command == 'resumeEpisode':
                    self._paused = False
                return seq
            if self._runner is not None:
                self._post_native(seq, [{'command': 'cancelGoal', 'slot': payload['goal']['slot'], 'internal': True}], None, input_epoch)
        if admitted is not None:
            admitted(seq)
        self._press(seq, payload['goal'], payload['stroke'], arrived)
        return seq

    @staticmethod
    def _valid_goal(goal):
        native = physics_world.module()
        if native is None:
            raise ValueError('PHYSICS_WORLD_UNAVAILABLE: ' + str(physics_world.unavailable_reason()))
        native.validate_goal(goal)    # the native world's own validation: ValueError('EPISODE_GOAL_INVALID: ...')
        return goal

    def _place_refusal(self, goal):
        """A ``place`` sets an instrument where it is told, without a sweep, so one that brings a withdrawn or newly taken instrument into the field is refused
        when the instrument would stand inside anatomy or another tool there (``PLACE_OCCUPIED: what``); None otherwise."""
        publication = self._publication
        if goal.get('kind') != 'place' or self._paused or self._stop is not None or self._runner is None or publication is None or publication.scene is None:
            return None
        inside = publication.place_obstruction(goal['slot'], goal['pose'])
        return 'PLACE_OCCUPIED: ' + ', '.join(inside) if inside else None

    def _native_command(self, command, payload):
        if command == 'setGoal':
            goal = _native_goal(payload['goal'], self.profile)
            view = self._publication
            if (self.profile.native('STAY') == '4' and view and view.frame
                    and (goal['kind'] in ('apply', 'grasp') or goal.get('apply'))
                    and any(h['slot'] == goal['slot'] and h['instrument'] in view._stay_tools for h in view.frame['hands'])):
                goal = {**goal, 'parameters': {**(goal.get('parameters') or {}), 'stayRestRevision': 2.}}
            return [{'command': 'setGoal', 'goal': goal}]
        if command == 'cancelGoal':
            return [{'command': 'cancelGoal', 'slot': payload['slot']}]
        if command == 'pauseEpisode':
            # A pause ends every goal (as the Python episode's does): the cancellations are applied before the pause,
            # so a paused world reports them at once (the runner's control frame) and none surfaces after the resume.
            return [{'command': 'cancelGoal', 'slot': slot, 'reason': 'EPISODE_PAUSED', 'internal': True}
                    for slot in ('left', 'right')] + [{'command': 'pause'}]
        return [{'command': 'resume'}]

    def contact_stop(self, hands):
        """Called with every published frame's hands: a move goal that carries ``parameters.stopOnContact`` (a Bring's last move) ends on the tick the hand's own contact
        report first turns on, not when the hand's spring has loaded to its cap. Armed once the hand has been seen clear of contact since the goal was posted, so a hand that
        starts in contact is not stopped at once. The cancel is a command like any other (it reaches the native mailbox after one frame, a tick or two late); the goal ends
        ``cancelled`` with reason ``FIRST_CONTACT`` and the hand stays where it is."""
        stops = self._contact_stops
        if not stops:
            return
        for hand in hands:
            state = stops.get(hand['slot'])
            if state is None:
                continue
            if not hand.get('contact'):
                state['armed'] = True
            elif state['armed'] and self._beyond_graze(hand):
                with self._lock:
                    if self._contact_stops.pop(hand['slot'], None) is None or self._stop is not None or self._runner is None:
                        continue
                    self._seq += 1
                    self._post_native(self._seq, [{'command': 'cancelGoal', 'slot': hand['slot'], 'reason': 'FIRST_CONTACT', 'internal': True}], None)

    def _beyond_graze(self, hand):
        """Whether a hand's first contact is more than a graze: the contact family reports contact at its skin (about 0.5 mm clear) and at a tenth of a millimetre of soft
        penetration, but the surface query admits a way that reaches up to ``ROUTE_PENETRATION_MM`` into the grid's samples, so a tool sliding past a wall is not stopped by the
        planner's own tolerance. The same geometry test as the planner, on the tissue as it is now: the way query at the hand's pose (length 0) blocks when stiff or soft material
        lies deeper than that tolerance, or another tool is nearer than the clearance margin. A brain gives way to a tool at a few hundredths of a newton, so no force threshold can
        say a tool has met it; the depth can. ``RESECTIONLAB_REFERENCE_PATHS=bring-first-contact-skin`` stops on the first report, as the first version did."""
        runner = self._runner
        if runner is None or not hasattr(runner, 'way_query') or reference_paths.use_reference('bring-first-contact-skin'):
            return True
        from . import physics_clearance as clearance
        try:
            # On the tissue as it is now (displaced since planning: a hold, a neighbour's retraction) and on the grid at rest (the planner's own geometry): a brain gives way to a tool
            # at a few hundredths of a newton, so a tool ploughing through it is never deep in the DISPLACED samples; it is deep in the rest ones.
            for deformed in (True, False):
                answer = runner.way_query(hand['slot'], tuple(hand['position']), tuple(clearance.shaft_axis(hand['quaternion'])), tuple(hand['quaternion']), 0., .5,
                                          clearance.CLEARANCE_MARGIN_MM, clearance.ROUTE_PENETRATION_MM, clearance.SOFT_TOUCH_MM, False, deformed)
                if answer['status'] != 'ok' or not answer['clear']:
                    return True
        except Exception:   # the runner is stopping
            return True
        return False

    def _post_native(self, seq, commands, arrived, input_epoch=None):
        """Post ``commands`` (one mailbox command's native commands) under the lock: sequences stay in order."""
        for command in commands:
            item = {k: v for k, v in command.items() if k not in ('internal', 'unloading')}
            if input_epoch is None:
                native = self._runner.post(item)
            else:
                input_wall = input_epoch - self._epoch_start
                if self._monotonic_start is not None:
                    # The native deadline uses steady time. A system clock
                    # adjustment must not extend or shorten the lifetime of
                    # subsequent samples. Preserve the entire queue delay.
                    before = time.monotonic()
                    wall = time.time()
                    after = time.monotonic()
                    drift = (wall - self._epoch_start) - ((after+before)/2 - self._monotonic_start)
                    if after - before <= .001 and abs(drift) > .001:
                        input_wall -= drift
                tracked = (item.get('goal', {}).get('parameters') or {}).get('steeringRevision') == 2
                kwargs = {'unloading': True} if command.get('unloading') else {}
                native = self._runner.post(item, input_wall=input_wall if tracked else max(0., input_wall), **kwargs)
            self._note(native, seq, command, arrived)

    def _note(self, native, seq, command, arrived=None):
        """Under the lock: what the publisher keeps about a native command until its outcome."""
        self._track(native, seq, arrived if command['command'] == 'setGoal' else None)
        if command['command'] == 'setGoal' and command['goal']['kind'] == 'apply':
            self._apply_only.add(native)
        if command['command'] == 'setGoal':
            parameters = command['goal'].get('parameters') or {}
            if 'jawOpeningMm' in parameters:
                if parameters.get('jawMotionRevision') == 2:
                    self._jaw_moves[native] = parameters['jawOpeningMm']
                elif parameters.get('jawMotionRevision') == 1 and command['goal']['kind'] == 'move':
                    self._jaw_moves[native] = None
        if command['command'] == 'cancelGoal' and not command.get('internal'):
            self._pending_cancels[native] = (seq, command['slot'])
        if command['command'] in ('pause', 'resume'):
            self._pending_controls.append((native, 'paused' if command['command'] == 'pause' else 'resumed', seq))

    def _press(self, seq, goal, stroke, arrived):
        """A powered stroke whose end the world chooses (its hand's old goal is cancelled already, so the pose the query is given is the
        pose it finds). At one tick boundary the native query checks it from the hand as it is and either posts the move or powers nothing;
        the reason is then this input's outcome. Runs on the sidecar's command reader without the sidecar's lock (the input is already
        answered) and takes this runner's lock for one boundary at a time, so the publisher and its events wait no longer than that. The
        reader reads nothing else until the press is decided, which keeps the commands in order: a stop, an acknowledgement or a release
        sent during the press waits for it (in the fallback also for ``view_lock``, which a Bring search holds). An answer the world cannot decide
        itself, and the reference paths ``stroke-query`` and ``stroke-query-reference``, take the original two steps: ``choose_stroke`` on a
        restored copy, then an ordinary move to the end it chose."""
        from . import physics_clearance
        from .surgical_exposure_geometry import PROPERTY as EXPOSURE
        slot, parameters, answer, publication = goal['slot'], goal.get('parameters') or {}, None, self._publication
        began, feed = time.perf_counter(), stroke == 'feed'
        if self._runner is not None and publication is not None and publication.scene is not None:
            dura = ((publication.engine.scene.properties.get(EXPOSURE) or {}).get('bodies') or {}).get('dura') or {}
            outward = None if dura.get('outward') is None else np.asarray(dura['outward'], float)
            try:
                if not (reference_paths.use_reference('stroke-query') or reference_paths.use_reference('stroke-query-reference')):
                    answer = physics_clearance.choose_stroke_native(self._runner, slot, parameters, outward, goal=_native_goal(goal), feed=feed,
                                                                    turn=self._lock, posted=lambda native: self._track(native, seq, arrived))
                if answer is None:
                    with publication.view_lock:
                        chosen, why = physics_clearance.choose_stroke(publication.scene, publication._restored_view_world(), slot,
                                                                      publication.engine.scene.labels, parameters, outward)
                    if chosen:
                        travel = chosen['travelMm'] if feed else min(chosen['travelMm'], chosen['firstMm'] + .25)
                        chosen['end'] = (np.asarray(chosen['start']) + travel * np.asarray(chosen['axis'])).tolist()
                        with self._lock:
                            self._post_native(seq, [{'command': 'setGoal', 'goal': _native_goal({**goal, 'pose': {
                                'position': chosen['end'], 'quaternion': list(chosen['quaternion'])}})}], arrived)
                    answer = chosen, why, {'path': 'restored'}
            except Exception as error:   # the runner is stopping, or the check failed: either way this input gets its outcome
                answer = None, 'the engine could not check the stroke', {'error': f'{type(error).__name__}: {error}'[:200]}
        chosen, why, report = answer or (None, 'the engine could not check the stroke', {})
        report['mailboxMs'] = round((time.perf_counter() - began) * 1e3, 2)   # what the command reader waited: running ticks and the query
        if chosen:
            chosen['end'] = report.pop('end', chosen.get('end'))
        with self._lock:
            if chosen is None:
                self._pymail.append((seq, 'refuse', {'command': 'setGoal', 'goal': goal, 'reason': 'NO_CLEAR_STROKE: ' + why}, arrived))
                self._python_entry(seq)
            self._pymail.append((seq, 'stroke', {'slot': slot, 'answer': {'status': 'stroke', **chosen, 'clearance': report} if chosen else
                                                 {'status': 'refused', 'code': 'NO_CLEAR_STROKE', 'reason': why, 'clearance': report}}, None))

    def _replay_inputs(self, runner, recording):
        """Development: give a live episode the hand commands of a native recording (``RESECTIONLAB_NATIVE_REPLAY_INPUTS`` names its folder), each at
        its own tick and under its own sequence, so that the engine does the same work in every run and only the display differs. The episode
        refuses other hand commands. It pauses at the tick where the recording ends, so that the states of two runs can be compared by digest.
        Pause, resume, reset and stop are not replayed."""
        with open(os.path.join(recording, 'recording.json'), encoding='utf-8') as file:
            recorded = json.load(file)
        log = [row for row in recorded['log'] if row[2]['command'] in ('setGoal', 'cancelGoal')]
        end = [recorded['revision'], max((row[1] for row in log), default=0) + 1, {'command': 'pause'}]
        with self._lock:
            if self._stop is not None:
                return
            runner.replay([*log, end])
            self._replayed = True
            for _, seq, command in log:
                if 'expiredInputSeq' not in command:
                    self._note(seq, seq, {**command, 'internal': True})
            self._seq = max(self._seq, end[1])

    def _track(self, native, seq, arrived=None):
        """Under the lock: native sequence ``native`` is mailbox sequence ``seq``."""
        self._seqmap[native] = seq
        if arrived is not None:
            self._arrivals[native] = arrived
        self._entry_native.append(native)
        # The publisher's own contact stop can take the next sequence while a press waits between two boundaries: the applied one never goes back.
        self._entry_python.append(max(seq, self._entry_python[-1]))

    def _python_entry(self, seq):
        """A command the publisher serves: its input sequence counts as applied once every native command before it is."""
        if reference_paths.use_reference('episode-retain-mail'):
            self._entry_native.append(self._entry_native[-1])
            self._entry_python.append(seq)
        else:
            # bisect_right always chooses the last entry for this same native sequence.
            self._entry_python[-1] = max(seq, self._entry_python[-1])

    def _begin_stop(self, reason, seq):
        """Under the lock: end the episode (once): cancel every goal with the stop's sequence, then stop the world."""
        if self._stop is not None:
            return
        self._stop, self._stop_seq = reason, seq
        if self._runner is None:
            return
        self._post_stop(seq, reason)

    def _post_stop(self, seq, reason):
        try:
            for slot in ('left', 'right'):
                native = self._runner.post({'command': 'cancelGoal', 'slot': slot, 'reason': reason})
                self._seqmap[native] = seq
                self._entry_native.append(native)
                self._entry_python.append(seq)
            native = self._runner.post({'command': 'stop'})
            self._seqmap[native] = seq
            self._entry_native.append(native)
            self._entry_python.append(seq)
        except RuntimeError:
            pass          # the world already stopped

    def stop(self, reason):
        with self._lock:
            self._begin_stop(str(reason)[:200], self._seq + 1)
            self._seq = max(self._seq, self._stop_seq)

    def wait_finished(self, timeout=None):
        """Whether the publisher's ``run`` has returned (waits up to ``timeout`` seconds for it)."""
        return self.finished.wait(timeout)

    def reset(self):
        """Restore the retained baseline snapshot in place and keep running (an internal facility; the desktop's Reset
        still goes through ``resetPractice`` and a new episode, which builds a fresh world from the committed engine)."""
        with self._lock:
            if self._runner is None:
                raise RuntimeError('EPISODE_NOT_RUNNING: the native world has not started')
            native = self._runner.post({'command': 'reset'})
            self._seq += 1
            self._seqmap[native] = self._seq
            self._entry_native.append(native)
            self._entry_python.append(self._seq)
            return self._seq

    def applied_sequence(self, native_applied):
        """The newest input sequence applied once the native world has applied ``native_applied``."""
        with self._lock:
            at = bisect.bisect_right(self._entry_native, native_applied) - 1
            applied = self._entry_python[at]
            # The publisher observes serially increasing frames, even across a
            # reset. Retain the most recent anchor and every pending command.
            if at >= 128 and not reference_paths.use_reference('episode-retain-mail'):
                del self._entry_native[:at]
                del self._entry_python[:at]
            return applied

    # --- the run: the one publisher thread -----------------------------------------------------------------------
    def run(self, session, args, emit, emit_binary=None, **options):
        """``_run``, registered with the session so a reset of the practice endpoint can stop and join this runner
        (``surgical_bridge.quiesce_episode``) before it replaces the committed state."""
        runners = session.__dict__.setdefault('surgical_episode_runners', {})
        identity = args.get('caseHash') if isinstance(args, dict) else None
        self.thread = threading.current_thread()
        self.finished.clear()
        runners[identity] = self
        try:
            # A continued practice keeps the choices its world was built with.
            # A reset has a different episode id and takes the new launch profile.
            held = getattr(session, 'native_sandbox_worlds', {}).get(identity)
            if held and (held['episodeId'], held['stateId']) == (args.get('expectedEpisodeId'), args.get('expectedStateId')):
                self.profile = held['profile']
            with self.profile.activate():
                return self._run(session, args, emit, emit_binary)
        finally:
            # The publisher points back to this mailbox. Drop its view world,
            # engine fork and field bases on exit, before signalling the join.
            # A working-site query already in flight has its own local reference.
            self._publication = None
            if runners.get(identity) is self:
                del runners[identity]
            self.finished.set()

    def _run(self, session, args, emit, emit_binary):
        from . import surgical_bridge
        native = physics_world.module()
        if native is None:
            raise ValueError('PHYSICS_WORLD_UNAVAILABLE: ' + str(physics_world.unavailable_reason()))
        identity, episode = args['caseHash'], args['expectedEpisodeId']
        committed, _ = surgical_bridge.episode_admit(session, identity, episode, args.get('expectedStateId'))
        # Read-only from here on: a fork answers the catalogue and the static views; the committed engine is never
        # ticked, stepped or replaced by this session.
        engine = committed.fork()
        engine.__dict__.pop('_verified_writer', None)
        engine.tools = physics_world.instrument_table(engine)
        opened = prepared_field.declared(engine)
        cleared = opened and (engine.scene.regions, opened[1])
        start_actions = len(engine.actions)
        state_id = args.get('expectedStateId')
        trace = _CallCounter() if os.environ.get(TRACE) == '1' else None
        preparation_started = self.clock()
        record = os.environ.get(RECORD)
        rate = float(engine.state['worldClockV2']['rateHz'])
        # S5: the scene and the settled baseline of this committed start, kept by the session (see the module notes).
        support = self.profile.native('SUPPORT')
        vessel_ties = (engine.scene.properties.get('surfaceEstimateV1') or {}).get('vesselTies') if support == '6' else None
        starts = session.__dict__.setdefault('native_sandbox_starts', {})
        start_key = self.profile.start_key(identity, state_id, rate, record, vessel_ties)
        kept = None if _rebuild_reset() else starts.get(identity)
        # The old key is preserved for comparability. Also cover laws it never contained.
        if kept is not None and (kept['key'] != start_key or kept['profile'] != self.profile):
            kept = None
        timings = {}
        mark = self.clock()
        if kept is not None:
            inputs, scene, hands = kept['inputs'], kept['scene'], kept['hands']
            rest_masks = kept.get('displayRestMasks')
        else:
            inputs = (*physics_world.scene_inputs(engine), self.profile.scene_input())
            scene = native.Scene(*inputs)
            rest_masks = (_rest_sample_masks(inputs[4]) if opened or physics_world.moved_body_cells(engine)
                          or simulation_profile.setting('RESECTIONLAB_NATIVE_START_EDITS') else None)
            if not record:
                inputs = None
            hands = physics_world.hands_from_engine(engine)
        timings['sceneMs'] = (self.clock() - mark) * 1e3
        mark = self.clock()
        started_event = self._started_event(engine, state_id, start_actions, rate, scene)
        if (emit_binary is not None and args.get('stateStream') and self.real_time and
                not reference_paths.use_reference('episode-units')):
            self.unit_window, self.removal_credit = _native_unit_policy()
            if self.removal_credit:
                started_event['removalCredit'] = True
            started_event.pop('fenceCutFields', None)
            started_event['unitWindow'] = self.unit_window
            if (args.get('poseLaneVersion') == 1
                    and not reference_paths.use_reference('episode-ordered-unit')
                    and not reference_paths.use_reference('episode-pose-geometry-hold')):
                self.pose_lane = True
                started_event['poseLaneVersion'] = 1
        timings['startedEventMs'] = (self.clock() - mark) * 1e3
        self.wall = None
        if 'materialBoundary' in started_event:
            self.fields = NativeFields(engine.scene)
            self.wall = started_event.pop('materialBoundary')
            started_event['materialBoundary'] = dict(self.wall.metadata)
            if rest_masks is not None:
                started_event['materialBoundary']['nativeRestSamplesV1'] = rest_masks
            if args.get('cavityWall') and self.unit_window:
                self.cavity = _cavity_wall(session, engine, self.wall.metadata)
        # A Sandbox visit that ends (leaving the tab, a pause that the app ends the episode for) continues in the next
        # episode of the same practice episode: the world's snapshot is kept in the session, keyed by the practice
        # episode and the committed state it started from. A Reset is a new practice episode, so it starts fresh.
        carried = session.__dict__.setdefault('native_sandbox_worlds', {})
        held = carried.get(identity)
        snapshot = None
        if held is not None and (held['episodeId'], held['stateId'], held['scene'], held['rate']) == (
                episode, state_id, scene.digest, rate):
            snapshot = held['snapshot']
        else:
            carried.pop(identity, None)
        mark = self.clock()
        if snapshot is None and kept is not None:
            baseline, start_edits = kept['baseline'], kept['startEdits']
        elif snapshot is None:
            owned = physics_world.moved_body_cells(engine)
            baseline, start_edits = _edited_start(native, scene, hands, rate, owned, _moved_bodies(engine), vessel_ties, cleared)
        else:
            baseline, start_edits = snapshot, 0
        timings['startMs'] = (self.clock() - mark) * 1e3
        preparation_ms = (self.clock() - preparation_started) * 1e3
        if trace is not None:
            trace.install()
        started_wall = self.clock()
        with self._lock:
            try:
                runner = native.Runner(scene, hands, rate, self.real_time, baseline, self._measure_latency,
                                       pose_lane=self.pose_lane)
            except ValueError:
                if snapshot is None and kept is None:
                    raise
                snapshot = None          # an archive this world does not accept: a fresh world, never a half restore
                carried.pop(identity, None)
                starts.pop(identity, None)
                kept = None
                baseline, start_edits = _edited_start(native, scene, hands, rate, physics_world.moved_body_cells(engine),
                                                        _moved_bodies(engine), vessel_ties, cleared)
                runner = native.Runner(scene, hands, rate, self.real_time, baseline, self._measure_latency,
                                       pose_lane=self.pose_lane)
            started_event['nativeWorld']['bodySoftRevision'] = runner.body_soft_revision
            # A steer goal may carry a light press (pressN, contact.cpp PRESS): a Bring that ends on soft tissue rests the tool on it at a declared touch force (sandbox.ts pressOffer).
            started_event['nativeWorld']['steerPress'] = True
            # A move goal with parameters.stopOnContact ends when the hand's first contact is more than a graze (``contact_stop``, ``_beyond_graze``: the planner's own 0.7 mm test on the
            # tissue as it is now and on the grid at rest). OFF by default (a session with it on collapsed in the retractor's hold; W3): ``bring-first-contact-stop`` declares it,
            # ``bring-first-contact-skin`` then ends the move on the contact family's first report instead.
            started_event['nativeWorld']['stopOnContact'] = reference_paths.use_reference('bring-first-contact-stop')
            started_event['nativeWorld']['contactParameters'] = runner.contact_parameters
            started_event['nativeWorld']['sheetRevision'] = runner.sheet_revision
            sections = {str(r['id']): dict(r['section']) for r in engine.scene.regions if 'section' in r}
            if sections:
                for label, fit in scene.section_fits.items():
                    sections[str(label)]['fit'] = fit
                started_event['nativeWorld']['sections'] = sections
            started_event['nativeWorld']['failureRevision'] = runner.failure_revision
            started_event['nativeWorld']['softRejectedSettles'] = runner.stats()['softRejectedSettles']
            timings['runnerMs'] = (self.clock() - started_wall) * 1e3
            if snapshot is None and kept is None and not _rebuild_reset():
                starts[identity] = {'key': start_key, 'profile': self.profile, 'scene': scene, 'hands': hands, 'inputs': inputs,
                                    'baseline': runner.baseline(), 'startEdits': start_edits,
                                    'displayRestMasks': rest_masks}
            self.continued = snapshot is not None
            self._runner = runner
            started_event['nativeWorld'].update(self._admission())
            self.publisher = threading.current_thread()
            epoch, steady = time.time(), time.monotonic()
            elapsed = runner.stats()['wallSeconds']
            self._epoch_start = epoch - elapsed
            self._monotonic_start = steady - elapsed
            replayed = os.environ.get('RESECTIONLAB_NATIVE_REPLAY_INPUTS')
            if replayed and self.real_time and snapshot is None:
                self._early.clear()
                self._replay_inputs(runner, replayed)
            for seq, commands, arrived, input_epoch in self._early:
                self._post_native(seq, commands, arrived, input_epoch)
            self._early.clear()
            if self._stop is not None:
                self._post_stop(self._stop_seq, self._stop)
        if start_edits:
            started_event['startEdits'] = start_edits
        if opened:
            started_event[prepared_field.PROPERTY] = opened[0]
        emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'started', **started_event,
              'preparationMs': preparation_ms, 'continuesWorld': self.continued, 'keptStart': kept is not None,
              'startTimings': timings})
        view_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='native-episode-view')
        out = _Publication(self, engine, runner, emit, emit_binary, view_pool, state_id, start_actions, rate,
                           scene=scene, hands=hands)
        self._publication = out
        recording = _Recording(record, self.episode_id, runner, inputs, hands, rate, scene.digest,
                               started_event['nativeWorld']['inputAdmissionRevision'], opened[0] if opened else None,
                               profile=self.profile, profiled_scene_digest=scene.profile_digest,
                               delivery=dict(unitWindow=self.unit_window, removalCredit=self.removal_credit,
                                             poseLaneVersion=int(self.pose_lane))) if record else None
        out.family_trace = recording.families if recording else None
        failure = None
        try:
            out.serve(started_wall)
        except Exception as error:  # noqa: BLE001 - reported in the summary; the world is stopped below
            failure = error
        finally:
            with self._lock:
                self._stop = self._stop or ('Failed.' if failure is not None else 'Stopped.')
                if failure is not None:
                    self._post_stop(self._seq + 1, 'Failed.')
            runner.stop()
            view_pool.shutdown(wait=True, cancel_futures=True)
            if recording:
                recording.finish(self._admission())
        out.drain()
        if failure is None:
            carried[identity] = {'episodeId': episode, 'stateId': state_id, 'scene': scene.digest, 'rate': rate,
                                 'snapshot': runner.snapshot(), 'profile': self.profile}
        summary = out.summary(failure, started_wall, preparation_ms)
        if trace is not None:
            trace.remove()
            summary['nativeGate'] = self._gate_evidence(runner, trace, summary)
        if failure is not None:
            emit({'schema': EPISODE_STREAM, 'episodeId': self.episode_id, 'kind': 'failed', **summary['failure']})
        out.finish(summary)
        summary.update(out._latency())
        if recording and recording.families is not None:
            try:
                recording._publish('hands-families.json', {'episodeId': self.episode_id, 'ticks': recording.families})
            except OSError as error:
                print(f'{RECORD}: tick timing failed: {error!r}', file=sys.stderr, flush=True)
        return summary

    def _started_event(self, engine, state_id, start_actions, rate, scene):
        from . import surgical_removal_field as removal_field
        from .surgical_live_loop import MaterialWall
        receipt = physics_world.receipt() or {}
        intervals = {stream.PIAL: 1. / rate, 'viewFields': VIEW_FIELD_INTERVAL_S}
        # The wall's declaration is static (the Python episode's own MaterialWall describes it); its rows are the
        # native grid's, published from the world's edit journal.
        wall = MaterialWall(engine) if removal_field.material_boundary(engine) is not None else None
        if wall is not None:
            # The v1 rest pia stays byte-identical. The native grid samples the
            # new front at v2's wider clamp, independently of the pia scale.
            from . import surgical_material_boundary as boundary
            wall.metadata.update(
                schema=boundary.VIEW_SCHEMA_2, materialBoundary=boundary.LAW_2,
                declaration={**wall.metadata['declaration'], 'materialBoundary': boundary.LAW_2},
                nativeCutFront=1, nativeGapRows=1, uncutDistanceQuantumMm=2. * wall.tab.h / 127.,
                uncutDistanceEncoding='int8, value*q mm, positive in uncut material; clamp +-127; null = +127',
                interpolation='linear on the six-tetrahedron split of each sub-sample lattice cube')
            intervals['materialBoundaryV1'] = 1. / rate
        return {**({'materialBoundary': wall, 'fenceCutFields': True} if wall is not None else {}),
                'loop': LOOP_SCHEMA, 'rateHz': rate, 'catchUp': CATCH_UP_POLICY, 'realTime': self.real_time,
                'stateId': state_id, 'position': start_actions, 'fieldRecords': stream.FIELD_RECORDS,
                'fieldIntervalsSeconds': intervals, 'pialRows': 'band', 'inputEffects': True,
                'pollEpisodeFence': True, 'prioritizeCutWall': False, 'movedPublished': False,
                'checkpointPeriodSeconds': CHECKPOINT_PERIOD_S, 'instruments': _native_instruments(engine, scene),
                'slots': {name: {'instrument': slot['instrument'], 'parameters': dict(slot['parameters'])}
                          for name, slot in engine.state['slots'].items()},
                'engine': ENGINE,
                'nativeWorld': {**_native_world_display(engine, scene), 'simulationProfile': self.profile.declaration(),
                                'sceneDigest': scene.digest, 'profiledSceneDigest': scene.profile_digest},
                'nativeBuild': {'schema': receipt.get('schema'),
                                                  'binarySha256': receipt.get('binarySha256'),
                                                  'sourcesSha256': receipt.get('sources')}}

    def _gate_evidence(self, runner, trace, summary):
        """The Native gate in the real process: per-thread Python call counts, with the tick thread's OS id."""
        tick_id = int(runner.tick_thread_id)
        threads = {t.ident: t for t in threading.enumerate()}
        native_ids = {t.native_id for t in threading.enumerate()}
        rows = []
        for ident, calls in sorted(trace.calls.items(), key=lambda item: -item[1]):
            thread = threads.get(ident)
            role = ('publisher' if thread is not None and thread is self.thread else
                    'mailbox' if ident in self._mailbox_threads else 'other')
            rows.append({'name': getattr(thread, 'name', None), 'ident': ident,
                         'nativeId': getattr(thread, 'native_id', None), 'role': role, 'pythonCalls': calls})
        on_tick = sum(row['pythonCalls'] for row in rows if row['nativeId'] == tick_id)
        stats = summary['stats']
        return {'tickThreadId': tick_id, 'tickThreadIsPythonThread': tick_id in native_ids,
                'tickThreadPythonCalls': on_tick, 'pythonEntries': stats['pythonEntries'],
                'publisherPythonCalls': sum(r['pythonCalls'] for r in rows if r['role'] == 'publisher'),
                'mailboxPythonCalls': sum(r['pythonCalls'] for r in rows if r['role'] == 'mailbox'),
                'threads': rows[:12], 'passes': tick_id != 0 and tick_id not in native_ids and on_tick == 0
                and stats['pythonEntries'] == 0}


_ROTARY_BONE_NOTES = {
    'FOOT_ON_STIFF': 'ROUTER_FOOT_ON_BONE', 'POST_ON_STIFF': 'ROUTER_POST_ON_BONE',
    'FLUTE_ON_STIFF': 'ROUTER_FLUTE_ON_BONE', 'HEAD_ON_STIFF': 'BURR_ON_BONE',
}


def _contact_reason(reason, hand):
    """Name the layer only when this tick names it unambiguously at the stopped hand."""
    if reason in _ROTARY_BONE_NOTES:
        bodies = {stream.STOP_BODIES[c] for c in hand.get('stopBodies', ()) if c}
        if bodies == {'bone'}:
            return _ROTARY_BONE_NOTES[reason]
    return reason


class _Publication:
    """The publisher thread's state: what it has sent, its acknowledgements and the terminal figures."""

    removal_credit = False
    DRAWN_TRAVEL_MM = 1e-3   # the desktop meter's smallest drawn translation (surgical-episode.ts `translated`)
    DRAWN_TURN = 1e-9        # and its smallest drawn turn, as 1 - |p.q| (`rotated`): 0.005 degrees

    def __init__(self, owner, engine, runner, emit, emit_binary, view_pool, state_id, start_actions, rate, scene=None,
                 hands=None):
        self.owner, self.engine, self.runner = owner, engine, runner
        self.scene, self.hands = scene, hands
        self.instrument_ids = [t['id'] for t in scene.instruments] if scene else []   # the order of nativeWorld.assembliesV1
        self._stay_tools = {t['id'] for t in scene.instruments if t['numbers'].get('stayStiffnessN', 0.) > 0.} if scene else set()
        self.view_world = None         # a second native world the view thread restores snapshots into (never ticked)
        self.view_lock = threading.RLock()   # one reader of ``view_world`` at a time (persistence views, working-site queries)
        self.space_world = None       # and a third, for the working-space measure, so that a Bring does not wait behind it
        self.space_lock = threading.Lock()
        self.reach_lock = threading.Lock()  # one paused comparison, never taken on the tick or view thread
        self.reach_cache = None            # only the original prepared start, released with this publication
        self.baseline_digest = None
        self.emit, self.emit_binary, self.view_pool = emit, emit_binary, view_pool
        self.state_id, self.start_actions, self.rate = state_id, start_actions, rate
        self.publisher = FieldPublisher(coalesce=emit_binary is not None, moved=False)
        self.reported_overloads = {}
        self.fence_cuts = getattr(owner, 'wall', None) is not None
        self.view_fields = EpisodeViewFields(owner.episode_id)
        self.static_views = {}
        self.serial = 0
        self.revision = 0
        self.frame = None
        self.flushed_message = 0
        self.sampled = set()           # native sequences a tick sampled (an unsampled replaced goal is 'superseded')
        self.seen_cancels = set()
        self.goal_ends = []
        self.stats = {'poseBytes': 0, 'fieldBytes': 0, 'fieldMessages': 0, 'poses': 0, 'skippedFrames': 0,
                      'publishMs': [], 'controlFrames': 0, 'frames': 0, 'wallRefusals': 0}
        self.window = {'t': None, 'rows': 0, 'sim': 0., 'tick': [], 'publish': [], 'bytes': 0}
        self.paused_at = None
        self.paused_seconds = 0.
        self.input_seq = 0
        self.last_tick_wall = 0.
        self.timings = []
        self.family_trace = None
        self.pose_timings = []
        self.credits = []
        self.unit_window = getattr(owner, 'unit_window', 0)
        self.pose_lane = getattr(owner, 'pose_lane', False)
        self.pose_revision = 0
        self.pose_resync = False
        self.pose_row = None
        self.pose_rows = self.pose_overflows = self.pose_restarts = 0
        self.units_sent = 0
        self.outstanding = set()
        self.removal_credit = getattr(owner, 'removal_credit', False)
        self.last_cut_input = {}
        self.credit_used = False
        self.extra_cuts = 0
        self.occupancy = [0] * (self.unit_window + 1)
        self.envelope_bytes = 0
        self.cavity_rows = 0           # wall rows of the unit before (0: the page starts its wall anew)

    def _retained_fields(self):
        # Acknowledged and sent bases often share the very same arrays.
        # Count each column once without materializing or copying its rows.
        publisher = self.publisher
        arrays = {}
        for fields in (publisher.current, publisher.base[1], *publisher.sent.values()):
            for _, buffer, *_ in fields.values():
                for a in buffer if isinstance(buffer, tuple) else (buffer,):
                    arrays[id(a)] = a
        return {'bases': len(publisher.sent), 'columns': len(arrays), 'bytes': sum(a.nbytes for a in arrays.values())}

    def _latency(self):
        """Drain by rate window, including ticks coalesced before the publisher saw them."""
        if not self.owner._measure_latency:
            return {}
        frames, self.timings = self.timings, []
        poses, self.pose_timings = self.pose_timings, []
        credits, self.credits = self.credits, []
        ticks = self.runner.take_timings()
        if self.family_trace is not None:
            self.family_trace.extend(ticks)
        # Keep each published tick additive. Only the part past the deadline
        # contributes to tickMs. Full read cost is separate by revision.
        reads = []
        for tick in ticks:
            cost = tick.pop('readMs', 0.)
            work = tick.pop('workMs', None)
            if cost:
                reads.append({'revision': tick['revision'], 'workMs': work, 'readMs': cost,
                              'readLateMs': tick['readLateMs']})
        return {'nativeLatency': {'epochMs': self.owner._epoch_start * 1000., 'ticks': ticks, 'reads': reads,
                                  'frames': frames, 'credits': credits, 'retained': self._retained_fields(),
                                  **({'poseLane': poses} if self.pose_lane else {})}}

    # -- loop -------------------------------------------------------------------------------------------------------
    def serve(self, started_wall):
        owner, runner = self.owner, self.runner
        while True:
            rows = None
            if self.unit_window:
                # The native wait wakes on ticks, not on Python mailbox
                # arrivals. Bound the credit check only while a complete
                # newer sample is blocked. Otherwise keep the normal wait.
                pending = self.frame and self.frame['revision'] > self.publisher.last_sent
                sample = runner.wait_sample(self.serial, .002 if pending else WAIT_S)
                frame, rows = sample if sample is not None else (None, None)
            elif owner.real_time:
                frame = runner.wait_serial(self.serial, WAIT_S)
            else:
                # Unpaced (tests, deterministic runs): this thread drains the mailbox and runs one tick per turn.
                if not runner.step(1) and owner._stop is None:
                    time.sleep(WAIT_S)
                frame = runner.frame()
            if frame is not None and frame['serial'] > self.serial:
                # Use acknowledgements that arrived during wait_serial for this tick's base.
                # View requests still need the frame published before they can be served.
                self._mail(acks_only=True)
                self._on_frame(frame, rows)
            self._mail()    # after the frame: a view request answers at the newest revision this thread has published
            if owner._stop is not None and (not runner.running if owner.real_time else self._stop_applied()):
                return
            if (self.paused_at is None and owner._stop is None and
                    owner.clock() - started_wall - self.paused_seconds > owner.max_wall_seconds):
                owner.stop('Wall budget reached.')

    def _stop_applied(self):
        return any(entry[2]['command'] == 'stop' for entry in self.runner.command_log())

    def drain(self):
        """After the world stopped: the last frame (a stop's cancellations), the fields and the final flush."""
        frame = self.runner.frame()
        if frame is not None and frame['serial'] > self.serial:
            self._on_frame(frame)

    def finish(self, summary):
        """The terminal FIELD (what the acknowledged base lacks, with the FINAL flag, numbered after the last tick) and END."""
        owner, publisher = self.owner, self.publisher
        end = None
        held = publisher.current.get(stream.WALL)
        if owner.wall is not None and held is not None and summary['status'] != 'failed':
            # The digest of the whole wall as the world published it: the renderer keys its wall cache on it.
            owner.wall.buffer = held[1]
            self.emit({'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'kind': 'wallDigest',
                       'revision': held[0], 'bandDigest': owner.wall.digest()})
        if summary['status'] != 'failed':
            end = self.revision + 1
            if publisher.coalesce or publisher.owed():
                if self.flushed_message >= end:   # stopped while paused: the pause flush already used this number
                    end = self.flushed_message + 1
                self._send_fields(end, final=True)
        if self.emit_binary is not None:
            final = end or self.revision
            self.emit_binary(stream.END, stream.frame(stream.END, owner.episode_id, final, final,
                                                      owner._stop_seq or self.input_seq, b''))

    # -- python mailbox ---------------------------------------------------------------------------------------------
    def _mail(self, *, acks_only=False):
        owner = self.owner
        while True:
            with owner._lock:
                if not owner._pymail or (acks_only and owner._pymail[0][1] != 'episodeAck'):
                    return
                seq, command, payload, arrived = owner._pymail.popleft()
            if command == 'episodeAck':
                if arrived is not None:
                    self.credits.append([payload['revision'], arrived * 1000., time.time() * 1000.])
                if self.unit_window:
                    if payload['revision'] not in self.outstanding:
                        continue
                    self.outstanding.remove(payload['revision'])
                    if self.removal_credit and not self.outstanding:
                        self.credit_used = False
                    if payload.get('reason'):
                        self.stats['wallRefusals'] += 1
                        self.cavity_rows = 0   # the page could not draw the wall
                    # With a new sample already in hand, publish that one
                    # after ingestion. Between samples the current frame
                    # and publisher rows still form one complete unit.
                    if self.removal_credit and self.outstanding:
                        continue  # no retry until the complete ordered pair has drained
                    if self.frame and self.frame['revision'] > self.publisher.last_sent and (
                            self.frame['paused'] or not acks_only and not self.frame['control']):
                        self._unit(self.frame, self.input_seq, retry=True)
                else:
                    self.publisher.ack(payload['revision'])
            elif command == 'requestView':
                self._request_view(seq, payload['fields'])
            elif command == 'refuse':
                self._refuse(seq, payload)
            elif command == 'stroke':
                self.emit({'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'kind': 'stroke', 'inputSeq': seq, **payload})

    def _refuse(self, seq, payload):
        owner, reason = self.owner, payload['reason']
        if payload['command'] == 'setGoal':
            slot, kind = payload['goal']['slot'], payload['goal']['kind']
        else:
            slot, kind = payload['slot'], 'cancel'
        self._effects(None, [{'inputSeq': seq, 'slot': slot, 'status': 'refused', 'noEffectReason': reason}])
        self.emit({'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'kind': 'goal', 'revision': self.revision,
                   'slot': slot, 'goal': kind, 'status': 'refused', 'reason': reason, 'inputSeq': seq,
                   'setSeq': seq, **_goal_outcome('refused', reason)})

    # -- a frame ----------------------------------------------------------------------------------------------------
    def _unit_slot(self, frame, *, retry=False):
        """Can this sample leave in a UNIT? Inspect the reservation without spending it.

        The last pose can ride inside a UNIT only under the same rule the
        writer will use after ingestion. The sampled frame, unlike the
        ring's pose copy, also covers any unread removal outcomes.
        """
        occupied = len(self.outstanding)
        if not self.removal_credit:
            return occupied < self.unit_window, None
        cuts = {}
        if not retry and not frame['control']:
            for outcome in frame['outcomes']:
                seq, hand = outcome['inputSeq'], outcome['slot']
                if (seq is not None and outcome.get('removedSubSamples', 0)
                        and cuts.get(hand, self.last_cut_input.get(hand)) != seq):
                    cuts[hand] = seq
        borrow = bool(cuts) and occupied == 1 and not self.credit_used
        return not occupied or borrow, cuts

    def _drain_poses(self, frame):
        # A slow field consumer cannot retire any pose. A gap in the
        # native ring or a full writer stops this lane until the next
        # joint UNIT. Its exact hands and cumulative field restart it.
        self.pose_row = None
        if self.removal_credit and reference_paths.use_reference('episode-pose-window-only'):
            joint = len(self.outstanding) < self.unit_window
        else:
            joint, _ = self._unit_slot(frame)
        for pose in self.runner.take_poses(frame['serial']):
            if self.pose_resync:
                continue
            revision = pose['revision']
            if revision == self.pose_revision + 1:
                applied = self.owner.applied_sequence(pose['lastAppliedInputSeq'])
                data = self._pose(pose, applied, 0, independent=True)
                if pose['serial'] == frame['serial'] and joint:
                    # This tick's UNIT leaves now and carries the pose. A second copy ahead of it could not be
                    # drawn sooner over changed geometry, and over the old geometry it makes the page draw the tick twice.
                    self.stats['poses'] += 1
                    self.pose_revision = revision
                    self.pose_row = data
                    continue
                if self.emit_binary(stream.POSE, data) is not False:
                    self.pose_rows += 1
                    self.stats['poseBytes'] += len(data)
                    self.window['bytes'] += len(data)
                    self.stats['poses'] += 1
                    self.pose_revision = revision
                    if pose['serial'] == frame['serial']:
                        self.pose_row = data
                    continue
            self.pose_resync = True
            self.pose_overflows += 1
            self.emit({'schema': EPISODE_STREAM, 'episodeId': self.owner.episode_id,
                       'kind': 'poseOverflow', 'after': self.pose_revision, 'revision': revision})

    def _on_frame(self, frame, rows=None):
        owner, started = self.owner, self.owner.clock()
        skipped = max(0, frame['revision'] - self.revision - 1) if not frame['control'] else 0
        self.stats['skippedFrames'] += skipped
        self.serial = frame['serial']
        self.stats['frames'] += 1
        previous = self.frame
        self.frame = frame
        if self.pose_lane:
            self._drain_poses(frame)
        applied = owner.applied_sequence(frame['lastAppliedInputSeq'])
        self.input_seq = applied
        revision = frame['revision']
        if owner._measure_latency:
            self.timings.append({'revision': revision, 'control': frame['control'], 'skipped': skipped,
                                 'mailDepth': len(owner._pymail),
                                 'pendingFields': (len(self.outstanding) if self.unit_window else
                                                   len(self.publisher.sent.keys() - {self.publisher.base[0]})),
                                 'wakeupMs': (time.time() - owner._epoch_start - frame['tickEndWall']) * 1000.,
                                 'tickQueue': int(self.runner.revision > revision)})
        if not frame['control']:
            owner.contact_stop(frame['hands'])
        self._injuries(frame, revision)
        fields_changed = self._take_fields(revision) if rows is None else self.ingest(rows, revision)
        if owner._measure_latency:
            self.timings[-1]['fieldChanged'] = fields_changed
            self.timings[-1]['ingestMs'] = (owner.clock() - started) * 1000.
        if not frame['control']:
            self.revision = revision
            self.last_tick_wall = frame['tickEndWall']
            if not self.unit_window:
                self._pose(frame, applied, skipped)
        else:
            self.stats['controlFrames'] += 1
        self._report(frame, previous if not skipped else None)
        if self.unit_window:
            # A pause can replace an unread final tick at the same revision.
            self.revision = revision
            if not frame['control'] or (frame['paused'] and revision > self.publisher.last_sent):
                self._unit(frame, applied)
        elif not frame['control']:
            publisher = self.publisher
            if owner._measure_latency:
                self.timings[-1].update(waitingForAck=publisher.waiting_for_reader(revision) and
                                        publisher.last_change > publisher.last_sent,
                                        wallRevision=publisher.current.get(stream.WALL, (0,))[0])
            if publisher.due(revision) and revision != self.flushed_message:
                self._send_fields(revision)
        elif fields_changed or self.flushed_message < revision + 1 and frame['paused']:
            self._flush_fields(frame)
        spent = (owner.clock() - started) * 1e3
        if not frame['control']:
            self._rate(frame, spent)
        self._pauses(frame)

    def _unit(self, frame, applied, *, retry=False):
        revision = frame['revision']
        if self.pose_lane and frame['control'] and frame['poseGeometry'] > revision:
            # A reset while paused keeps the tick number of a pose already delivered. Its restored tissue
            # and restored hands leave together, with the first tick of the new generation.
            return
        occupied = len(self.outstanding)
        if not frame['control'] and not retry:
            self.occupancy[occupied] += 1
        if retry:
            self.publisher.coalesced_frames -= 1
            # A rate event may already have drained the original blocked
            # row. Keep its publication timestamps in the next batch.
            if self.owner._measure_latency and not self.timings:
                # The wall it carries, so the frame meter can compare the drawn wall at this pose.
                self.timings.append({'revision': revision, 'control': frame['control'], 'creditRetry': True,
                                     'wallRevision': self.publisher.current.get(stream.WALL, (0,))[0]})
        admitted, cuts = self._unit_slot(frame, retry=retry)
        blocked = not admitted
        if self.removal_credit:
            # Only a new command's first observed loss can borrow the next
            # slot. A sustained cut, another hand, or a credit arriving in
            # the opposite order cannot keep two updates in flight.
            self.last_cut_input.update(cuts)
            use = admitted and occupied == 1
            if use:
                self.credit_used = True
                self.extra_cuts += 1
            if not retry and self.owner._measure_latency and self.timings:
                self.timings[-1].update(firstRemoval=bool(cuts), extraRemovalCredit=use)
        if not retry and self.owner._measure_latency and self.timings:
            self.timings[-1].update(waitingForAck=blocked,
                                    wallRevision=self.publisher.current.get(stream.WALL, (0,))[0])
        if blocked:
            self.publisher.coalesced_frames += 1
            return
        pose = self.pose_row or self._pose(frame, applied, 0)
        if self.pose_row:
            # Counted as delivered when it was drained.
            self.stats['poseBytes'] += len(pose)
            self.window['bytes'] += len(pose)
        field = self._send_fields(revision, bundled=True)
        published = time.time() * 1000. if self.owner._measure_latency else None
        if reference_paths.use_reference('episode-copy-fields'):
            data = stream.frame(stream.UNIT, self.owner.episode_id, revision, revision, applied,
                                pose + field, published_epoch_ms=published)
        else:
            data = stream.frame(stream.UNIT, self.owner.episode_id, revision, revision, applied,
                                pose, tail=field, published_epoch_ms=published)
        self.emit_binary(stream.UNIT, data)
        self.units_sent += 1
        if self.pose_resync:
            self.pose_restarts += 1
            self.pose_revision = revision
            self.pose_resync = False
        # On this reliable ordered lane only the previous send is a legal reconstruction base.
        # An install credit retires a number, never a snapshot.
        if not self.publisher.ack(revision):
            raise RuntimeError('EPISODE_STREAM_BASE: unit revision did not advance')
        self.outstanding.add(revision)
        envelope = len(data) - len(pose) - len(field)
        self.envelope_bytes += envelope
        self.window['bytes'] += envelope
        if self.owner._measure_latency:
            self.timings[-1].update(fieldPublishedEpochMs=published, unitBytes=len(data))

    def _injuries(self, frame, revision):
        for injury in frame.get('rotaryInjuries', ()):
            self.emit({'schema': EPISODE_STREAM, 'episodeId': self.owner.episode_id, 'kind': 'rotaryInjury', **injury})
        # A cumulative count and latest source survive skipped view samples.
        # The ledger remains authoritative when there is no attributable hand.
        for hand in frame['hands']:
            count = hand.get('overloadCount', 0)
            if not count:
                continue
            slot = hand['slot']
            prior = self.reported_overloads.get(slot, 0)
            if count > prior:
                self.emit({'schema': EPISODE_STREAM, 'episodeId': self.owner.episode_id, 'kind': 'overload',
                           'slot': slot, 'revision': revision, 'count': count - prior,
                           'instrument': hand['overloadTool'], 'body': stream.STOP_BODIES[hand['overloadBody']]})
            self.reported_overloads[slot] = count

    def _pauses(self, frame):
        owner = self.owner
        with owner._lock:
            ready = [item for item in owner._pending_controls if item[0] <= frame['lastAppliedInputSeq']]
            owner._pending_controls = [item for item in owner._pending_controls
                                       if item[0] > frame['lastAppliedInputSeq']]
        for native, kind, seq in ready:
            if kind == 'paused':
                if self.paused_at is None:
                    self.paused_at = owner.clock()
                self.emit({'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'kind': 'paused', 'inputSeq': seq,
                           'revision': frame['revision'], 'simSeconds': frame['simSeconds'], 'stateId': self.state_id,
                           'deactivated': []})
            else:
                if self.paused_at is not None:
                    self.paused_seconds += owner.clock() - self.paused_at
                    self.paused_at = None
                self.window.update(t=None, rows=0, sim=0., tick=[], publish=[], bytes=0)
                self.emit({'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'kind': 'resumed', 'inputSeq': seq,
                           'revision': frame['revision']})

    def _pose(self, frame, applied, skipped, *, independent=False):
        owner = self.owner
        if owner._measure_latency:
            started = owner.clock()
        slots, controls, holds = {}, {}, {}
        for hand in frame['hands']:
            slots[hand['slot']] = {'instrument': hand['instrument'], 'position': hand['position'],
                                   'quaternion': hand['quaternion'], 'active': hand['active'],
                                   'inserted': hand['inserted'], 'grip': hand.get('holding') == 'jaw'}
            if hand.get('holding') == 'jaw' and hand.get('gripContents'):
                slots[hand['slot']].update(gripContents=hand['gripContents'], gripReactionN=math.hypot(*hand['reactionN']))
            if 'tissueReactionN' in hand:
                # What the world pushes back on the tool this tick, 0 out of contact (runner.hpp HandView.tissueReaction).
                slots[hand['slot']]['reactionN'] = float(hand['tissueReactionN']) if hand.get('contact') else 0.
            if 'softReactionN' in hand:
                # Revision 3 (O1): the same, split into the soft reaction and the force a stiff stop balances.
                slots[hand['slot']].update(softReactionN=float(hand['softReactionN']), stopForceN=float(hand['stopForceN']))
            if 'stopBodies' in hand:
                slots[hand['slot']].update(stiffForceN=float(hand['stiffForceN']), stopBodies=hand['stopBodies'])   # revision 4
            for key in ('footAgainstBone', 'softContactN', 'footLoadN', 'underEdgeMm', 'tableAngleDeg', 'stopPoints'):
                if key in hand:
                    slots[hand['slot']][key] = hand[key]
            if 'jawOpeningMm' in hand:
                # Revision 5: the jaws' opening, and whether the world drove the tool this tick, by the rule of its own families
                # (fluid_instruments.hpp and cutting.cpp, driven): the latched switch, or an apply that was not refused.
                slots[hand['slot']].update(jawOpeningMm=float(hand['jawOpeningMm']), driven=bool(hand['inserted'] and (hand['active'] or any(
                    o['slot'] == hand['slot'] and o['operation'] == 'apply' and o['status'] != 'refused' for o in frame['outcomes']))))
            if hand.get('holding') in ('placed', 'suction', 'jaw'):
                holds[hand['slot']] = hand['holding']
        split = all('softReactionN' in hand for hand in frame['hands'])   # a build with the split view: POSE revision 3
        if split:
            for slot in slots.values():
                slot['placedReactionN'] = 0.
        for tool in frame.get('placed') or ():
            # POSE revision 3 (O1): the load each hand's placed instruments carry (held by G or left in the field).
            if split and tool['owner'] in slots and 'reactionN' in tool:
                slot = slots[tool['owner']]
                slot['placedReactionN'] = slot.get('placedReactionN', 0.) + math.hypot(*tool['reactionN'])
        left = []
        for tool in frame.get('placed') or ():
            # An instrument left in the field by this hand (the hand changed tool, or let go of it): the hand's own
            # bit says so; the hold it carries stays a hold of the world, not of the hand that holds another tool now.
            if not tool['attached'] and tool['owner'] in slots:
                slots[tool['owner']]['placed'] = True
                if 'jawOpeningMm' in tool:
                    # It still collides and holds tissue, and no hand draws it: revision 5 carries its pose.
                    left.append({**tool, 'index': self.instrument_ids.index(tool['instrument'])})
        for outcome in frame['outcomes']:
            controls[outcome['slot']] = {'status': _STATUS[outcome['status']], 'reasonCode': outcome['reasonCode']}
        for hand in frame['hands']:
            # A tool touching anatomy or the other tool with no control of its own this tick still shows contact.
            if hand.get('contact') and not (controls.get(hand['slot']) or {}).get('reasonCode'):
                controls[hand['slot']] = {'status': 'accepted', 'reasonCode': TOOL_CONTACT}
        if os.environ.get('RESECTIONLAB_NATIVE_POSE_TRACE') == '1' and (holds or frame.get('placed') or frame['revision'] % 40 == 0):
            print(f'native pose {frame["revision"]}: holds {holds} placed {[(t["id"], t["attached"]) for t in frame.get("placed") or ()]} '
                  f'holding {[(h["slot"], h.get("holding"), h.get("placedId")) for h in frame["hands"]]}', file=sys.stderr, flush=True)
        shim = SimpleNamespace(state={'slots': slots, 'left': left, 'worldClockV2': {'ticks': frame['worldTicks']},
                                      'holds': holds, 'elapsedSeconds': frame['simSeconds'], 'contact': None})
        meta = {'simulatedS': frame['simSeconds'], 'lagS': frame['behindTicks'] / self.rate, 'status': 'accepted',
                'operation': None, 'stateId': None, 'controls': controls}
        publisher = getattr(self, 'publisher', None)
        if publisher is not None and not reference_paths.use_reference('episode-pose-geometry-hold'):
            # The newest field content the world had published at this tick (ingested before the pose): the viewer
            # installs this POSE only over geometry of a FIELD at least this revision (docs/episode-stream-contract.md).
            meta['geometryRevision'] = frame.get('poseGeometry', publisher.last_change)
        if owner._measure_latency:
            meta['startEpochMs'] = (owner._epoch_start + frame['tickStartWall']) * 1000.
            meta['committedEpochMs'] = (owner._epoch_start + frame['tickEndWall']) * 1000.
        flags = stream.BEHIND if frame['behindTicks'] > 0 else 0
        payload = stream.frame(stream.POSE, owner.episode_id, frame['revision'], frame['revision'], applied,
                               stream.pose_payload(shim, meta, flags=flags), pose_generation=frame.get('poseGeneration', 0),
                               published_epoch_ms=time.time() * 1000. if owner._measure_latency else None)
        if owner._measure_latency:
            elapsed = (owner.clock() - started) * 1000.
            if independent:
                self.pose_timings.append({'revision': frame['revision'], 'geometry': frame['poseGeometry'],
                                          'generation': frame['poseGeneration'], 'poseMs': elapsed})
            else:
                self.timings[-1]['poseMs'] = elapsed
        if independent:
            return payload
        if self.emit_binary is not None and not getattr(self, 'unit_window', 0):
            self.emit_binary(stream.POSE, payload)
        self.stats['poseBytes'] += len(payload)
        self.window['bytes'] += len(payload)
        self.stats['poses'] += 1
        return payload

    def _effects(self, revision, effects):
        if effects:
            self.emit({'schema': EPISODE_STREAM, 'episodeId': self.owner.episode_id, 'kind': 'inputEffects',
                       'revision': revision, 'effects': effects})

    def _report(self, frame, previous=None):
        """Goal events, input effects and input timing of one frame, from the native outcomes and goal events."""
        owner = self.owner
        revision = frame['revision'] if not frame['control'] and frame['revision'] > 0 else None
        seq = lambda native: None if native is None else owner._seqmap.get(native, native)  # noqa: E731
        effects = []
        for outcome in frame['outcomes']:
            native = outcome['inputSeq']
            if native is None:
                continue
            self.sampled.add(native)
            status = _STATUS[outcome['status']]
            code = outcome['reasonCode']
            removed = int(outcome.get('removedSubSamples') or 0)
            row = {'inputSeq': seq(native), 'slot': outcome['slot'], 'status': status, 'operation': outcome['operation'],
                   'movedMm': float(outcome['movedMm']), 'removedSubSamples': removed,
                   'removedCells': int(outcome.get('removedCells') or 0),
                   'outcomeClass': _goal_outcome(status, code)['outcomeClass']}
            if removed:
                # The native cutting family's law removed material (physics/cutting.hpp): sharpEdge, fragmentation,
                # puncture or tear.
                row['materialChanged'] = True
                row['removalLaw'] = outcome.get('effect')
                if 'removedByLabel' in outcome:
                    names = {int(r['id']): str(r.get('name', r['id'])) for r in self.engine.scene.regions}   # as physics_clearance.region_name
                    by_name = row['removedByLabel'] = {}
                    for label, n in outcome['removedByLabel'].items():   # two regions may share a name: their counts add
                        name = names.get(label, f'label {label}')
                        by_name[name] = by_name.get(name, 0) + n
            if outcome.get('liquidChanged'):
                # The native fluid family's suction or irrigation changed the liquid (physics/fluid.hpp).
                row['aspiratedMm3'] = float(outcome.get('aspiratedMm3') or 0.)
                row['irrigatedMm3'] = float(outcome.get('irrigatedMm3') or 0.)
                row['liquidChanged'] = True
            hand = next(h for h in frame['hands'] if h['slot'] == outcome['slot'])
            # Direct native outcomes have no mailbox metadata. A tray value
            # on such a frame is not evidence of a commanded finger move.
            jaw_move = native in owner._seqmap and native in owner._jaw_moves
            target = owner._jaw_moves[native] if jaw_move else None
            if target is not None and revision is not None and hand.get('jawOpeningMm') is not None:
                opening = hand['jawOpeningMm']
                row.update(jawTargetMm=target, jawOpeningMm=opening, jawTargetReached=abs(opening - target) < 1.e-9)
            if (revision is not None and status in ('accepted', 'partial') and
                    hand.get('feedMmPerSecond', 0.) > 0. and outcome.get('effect') in (None, 'rotaryCutter')):
                # The rotary solve can advance without crossing a sample centre on this tick.
                # Use the paired readings, never the pose spacing or total contact reaction.
                row.update(thrustN=hand['thrustN'], feedMmPerSecond=hand['feedMmPerSecond'])
            if owner._measure_latency and revision is not None and status in ('accepted', 'partial'):
                # Independent of a later command's pose. The meter can verify that this exact
                # hand survived a skipped POSE or a cancel arriving before the first fence.
                row['acceptedHand'] = {k: hand[k] for k in ('instrument', 'position', 'quaternion', 'active', 'inserted')}
                if hand.get('jawOpeningMm') is not None:
                    row['acceptedHand']['jawOpeningMm'] = hand['jawOpeningMm']
            holding = hand.get('holding')
            if holding or outcome['operation'] in ('hold', 'grasp', 'release', 'extract') or hand.get('gripReason'):
                row.update(holding=holding, reactionN=hand['reactionN'], heldMaterial=hand['heldMaterial'],
                           heldBody=hand['heldBody'], placedId=hand['placedId'], gripReason=hand['gripReason'])
                row['toolStateChanged'] = status == 'accepted' and bool(
                    outcome['operation'] in ('release', 'extract') or
                    holding and outcome['operation'] in ('grasp', 'hold', 'activate'))
            if outcome['operation'] in ('exchange', 'letGo'):
                row['toolStateChanged'] = status == 'accepted'
            why = _contact_reason(outcome.get('effectReason'), hand)
            if outcome.get('electricalJ'):
                row['electricalJ'] = outcome['electricalJ']
                row['materialChanged'] = True
            if outcome.get('effect') in ('fixation', 'suture', 'clip', 'dressing', 'stay'):
                row['placedDevice'] = outcome['effect']
                row['toolStateChanged'] = True
            if 'tipSample' in outcome:
                row['readout'] = _tip_readout(self.engine, outcome['tipSample'])
            elif (hand.get('instrument') == 'navigation_pointer' and hand['inserted'] and hand.get('contact')
                  and status in ('accepted', 'partial')):
                # A tracked pointer needs no key: while its tip touches, each input that moves it is read as Space reads it.
                # Clear of tissue it is read on Space alone, because the world says contact and not a distance.
                row['readout'] = _tip_readout(self.engine, {
                    'instrument': 'navigation_pointer', 'tipRasMm': [float(v) for v in hand['position']], 'contact': True,
                    'contactClasses': None, 'cells': None})
            if why and not removed:
                row['noRemovalReason'] = why       # a tool with a native law that removed nothing says why
            if outcome['operation'] == 'apply' and not code and not removed and not holding:
                if 'readout' in row or 'placedDevice' in row or 'electricalJ' in row or outcome.get('liquidChanged'):
                    pass
                elif (why is None and status == 'accepted' and hand['inserted'] and previous
                      and hand['instrument'] in self._stay_tools
                      and any(o['slot'] == hand['slot'] and o['operation'] == 'apply' for o in previous['outcomes'])
                      and any(h['slot'] == hand['slot'] and h['instrument'] == hand['instrument'] for h in previous['hands'])):
                    # Stay::command toggles once per press. A steer update can have a new input
                    # sequence while Apply stays down. Keep the first tick's release or miss visible.
                    code = row['noEffectReason'] = 'TOOL_STATE_ALREADY_SET'
                elif why is None:
                    # An honest no-effect, never a silent one: a withdrawn or parked tool had nothing to act on; a tool in
                    # the field that no family answered has no native law.
                    code = row['noEffectReason'] = NOT_YET_NATIVE if hand['inserted'] else 'TOOL_NOT_INSERTED'
                elif not row['movedMm'] or (why in ('NO_LIQUID_AT_MOUTH', 'NO_LIQUID_ASPIRATED')
                                            and native in owner._apply_only):
                    # A dry suction mouth did not aspirate. Small contact corrections
                    # of an apply-only hand were not a request to steer it.
                    code = row['noEffectReason'] = why
            elif code == CONTACT_FORCE_LIMIT:
                row['contactStop'] = code          # the hand's force cap held the tool: it moved less than asked
            elif code:
                row['noEffectReason'] = code
            # A stationary tip still changes the tool if a commanded aperture actually moves.
            short = row['movedMm'] < self.DRAWN_TRAVEL_MM
            if outcome['operation'] == 'move' and previous and revision is not None and (short or jaw_move):
                before = next((h for h in previous['hands'] if h['slot'] == hand['slot']), None)
                if before and before['instrument'] == hand['instrument']:
                    changed = (status in ('accepted', 'partial') and before.get('jawOpeningMm') is not None
                               and hand.get('jawOpeningMm') is not None and jaw_move
                               and before['jawOpeningMm'] != hand['jawOpeningMm'])
                    if changed:
                        row['toolStateChanged'] = True
                    # A turn that contact stops still ends a few millionths of a radian on.
                    turned = 1 - abs(sum(p * q for p, q in zip(before['quaternion'], hand['quaternion']))) > self.DRAWN_TURN
                    if short and turned:
                        row['rotated'] = True
                    elif (short and not changed and status in ('accepted', 'partial') and
                          sum((a - b) ** 2 for a, b in zip(before['position'], hand['position'])) < self.DRAWN_TRAVEL_MM ** 2):
                        row['noEffectReason'] = code or ('CONTACT_NO_TRAVEL' if hand.get('contact') else 'NO_POSE_CHANGE')
            effects.append(row)
        for event in frame['goalEvents']:
            set_native, end_native = event['inputSeq'], event['endSeq']
            cancelled = event['status'] == 'cancelled'
            if event['status'] in ('replaced', 'cancelled') and set_native not in self.sampled:
                effects.append({'inputSeq': seq(set_native), 'slot': event['slot'],
                                'status': 'superseded' if event['status'] == 'replaced' else 'cancelled',
                                'noEffectReason': ('REPLACED_BEFORE_TICK' if event['status'] == 'replaced'
                                                   else 'CANCELLED_BEFORE_TICK')})
            if cancelled and end_native is not None and end_native in owner._pending_cancels \
                    and end_native not in self.seen_cancels:
                self.seen_cancels.add(end_native)
                effects.append({'inputSeq': seq(end_native), 'slot': event['slot'], 'status': 'cancelled',
                                'noEffectReason': 'CANCELLED_GOAL', 'setSeq': seq(set_native)})
        # A cancelGoal that ended nothing: accepted, with its reason.
        with owner._lock:
            done = [native for native in owner._pending_cancels if native <= frame['lastAppliedInputSeq']]
            for native in done:
                python_seq, slot = owner._pending_cancels.pop(native)
                if native not in self.seen_cancels:
                    effects.append({'inputSeq': python_seq, 'slot': slot, 'status': 'accepted',
                                    'noEffectReason': 'NO_GOAL_TO_CANCEL', 'setSeq': None})
        self._effects(revision, effects)
        for event in frame['goalEvents']:
            ended_by = event['endSeq'] if event['status'] == 'cancelled' and event['endSeq'] is not None \
                else event['inputSeq']
            self.goal_ends.append({'slot': event['slot'], 'goal': event['kind'], 'status': event['status'],
                                   'reason': event['reason']})
            self.emit({'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'kind': 'goal',
                       'revision': frame['revision'], 'slot': event['slot'], 'goal': event['kind'],
                       'status': event['status'], 'reason': event['reason'], 'inputSeq': seq(ended_by),
                       'setSeq': seq(event['inputSeq']), **_goal_outcome(event['status'], event['reason'])})
        # The reason a hold ended must remain visible over a simultaneous tool-change note.
        for ending in frame.get('holdEnds', ()):
            self.emit({'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'kind': 'holdEnded',
                       'version': 1, 'revision': frame['revision'], **ending})
        if owner._measure_latency and not frame['control']:
            for outcome in frame['outcomes']:
                native = outcome['inputSeq']
                arrived = owner._arrivals.pop(native, None) if native is not None else None
                if arrived is None:
                    continue
                between = outcome['operation'] in ('exchange', 'extract', 'letGo')
                self.emit({'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'kind': 'inputTiming',
                           'inputSeq': seq(native), 'slot': outcome['slot'], 'revision': frame['revision'],
                           'owedTicks': None if between else frame['behindTicks'],
                           'mailboxEpochMs': arrived * 1000.,
                           'tickStartEpochMs': (owner._epoch_start + frame['tickStartWall']) * 1000.,
                           'tickEndEpochMs': (owner._epoch_start + frame['tickEndWall']) * 1000.})
        # The native reader folds unsent outcomes and ends into the next frame.
        # Only retire a goal after every event in that frame has been translated.
        if (done or frame['goalEvents']) and not reference_paths.use_reference('episode-retain-mail'):
            with owner._lock:
                for native in done:
                    self.seen_cancels.discard(native)
                    owner._seqmap.pop(native, None)
                for event in frame['goalEvents']:
                    native = event['inputSeq']
                    self.sampled.discard(native)
                    if native in owner._seqmap:
                        del owner._seqmap[native]
                        owner._apply_only.discard(native)
                        owner._jaw_moves.pop(native, None)
                        owner._arrivals.pop(native, None)

    # -- fields -----------------------------------------------------------------------------------------------------
    def _take_fields(self, revision):
        """Fold what the world published since the last frame into the publisher's buffers; returns whether any changed."""
        return self.ingest(self.runner.take_fields(), revision)

    def ingest(self, deltas, revision):
        changed = False
        for delta in deltas:
            field = self.owner.fields.take(delta)
            if field is None:
                continue
            publisher = self.publisher
            buffer = self.owner.fields.buffer(field)
            held = publisher.current.get(field)
            publisher.current[field] = (int(delta['revision']) or revision, buffer, None)
            if held is None or not _equal(held[1], buffer):
                changed = True
                publisher.last_change = max(publisher.last_change, int(delta['revision']) or revision)
                # A signed wall and the pia that clips it use one decoder base.
                # While it is being built, keep ingesting every edit into current.
                # The next publication contains the entire intervening change.
                if field == stream.WALL and not self.fence_cuts:
                    publisher.last_tissue_change = publisher.last_change
        return changed

    def _cavity(self, records):
        """The wall of these records' rows, as what changed since the unit before: units are ordered, none is skipped."""
        rows, wall = next((r for r in records if r['field'] == stream.WALL), None), getattr(self.owner, 'cavity', None)
        if wall is None or rows is None:
            return None
        started = self.owner.clock()
        held = self.publisher.current[stream.WALL][1]
        anew = rows['op'] == stream.FULL or not self.cavity_rows
        if anew:
            wall.restart()
        self.cavity_rows = len(held[0])
        built = wall.build(*(held if anew else (rows['keys'], rows['data'])), () if anew else rows['deleted'])
        if self.owner._measure_latency and self.timings:
            self.timings[-1].update(cavityMs=(self.owner.clock() - started) * 1e3, cavityBytes=len(built))
        return built

    def _send_fields(self, revision, *, final=False, bundled=False):
        owner, publisher = self.owner, self.publisher
        if owner._measure_latency:
            started = owner.clock()
        sizes = {} if owner._measure_latency else None
        encode_ms = {} if sizes is not None else None
        base, records = publisher.records(revision, encode_ms=encode_ms)
        revisions = {stream.TYPED[f][0]: rev for f, (rev, _, _) in publisher.current.items()}
        payload = _field_payload(revision, base, records, revisions, final, sizes, encode_ms, self._cavity(records))
        published_ms = time.time() * 1000. if owner._measure_latency else None
        data = stream.frame(stream.FIELD, owner.episode_id, revision, revision, self.input_seq, payload,
                            published_epoch_ms=published_ms)
        if sizes is not None:
            if final:
                self.timings.append({'revision': revision, 'final': True})
            self.timings[-1].update(fieldMs=(owner.clock() - started) * 1000., fieldBytes=len(data), base=base,
                                    fieldPublishedEpochMs=published_ms,
                                    fields={stream.TYPED[r['field']][0]: dict(_section_cost(r, sizes),
                                                                             encodeMs=encode_ms[r['field']])
                                            for r in records})
        if self.emit_binary is not None and not bundled:
            self.emit_binary(stream.FIELD, data)
        self.stats['fieldBytes'] += len(data)
        self.stats['fieldMessages'] += 1
        self.window['bytes'] += len(data)
        return data

    def _flush_fields(self, frame):
        """A paused (or reset) world: send what the acknowledged base lacks, under the next message number."""
        publisher = self.publisher
        message = frame['revision'] + 1
        if publisher.coalesce or publisher.owed():
            self._send_fields(message)
            publisher.last_sent = min(publisher.last_sent, frame['revision'])
            self.flushed_message = message

    # -- views ------------------------------------------------------------------------------------------------------
    def _request_view(self, seq, fields):
        frame = self.frame
        revision = frame['revision'] if frame is not None else 0
        hands = [dict(hand) for hand in frame['hands']] if frame is not None else []
        self.view_pool.submit(self._build_view, seq, fields, revision, hands)

    def _static_view(self, fields):
        key = None if fields is None else tuple(sorted(fields))
        view = self.static_views.get(key)
        if view is None:
            fork = self.engine.fork()
            view = _requested_view(fork, 'static', fields)
            if fields is None or 'fragments' in fields:
                view['fragments'] = self.view_fields.fragments(fork)
            if not reference_paths.use_reference('episode-retain-mail'):
                self.static_views.clear()
            self.static_views[key] = view
        return view

    def _build_view(self, seq, fields, revision, hands):
        owner = self.owner
        if os.environ.get('RESECTIONLAB_NATIVE_VIEW_TRACE') == '1':
            print(f'native view {seq} {fields}: start', file=sys.stderr, flush=True)
        event = {'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'kind': 'view', 'revision': revision,
                 'inputSeq': seq}
        try:
            view = dict(self._static_view(fields))
            view['stateId'] = f'episode:{owner.episode_id}:{revision}'
            if 'slots' in view and hands:
                slots = {name: dict(value) for name, value in view['slots'].items()}
                for hand in hands:
                    slot = slots.get(hand['slot'])
                    if slot is not None:
                        if hand['instrument'] and slot['instrument'] != hand['instrument']:
                            # Taken up since the committed start: its own shape, not the one of the tool it replaced.
                            slot = slots[hand['slot']] = {key: value for key, value in slot.items()
                                                          if key not in ('contactGeometry', 'cusaTip', 'suctionMouthGeometry')}
                            slot.update(instrument=hand['instrument'], parameters={}, grip=[])
                            slot.update(self.engine.tool_geometry(slot))
                        slot.update(position=hand['position'], quaternion=hand['quaternion'],
                                    instrument=hand['instrument'], active=hand['active'], inserted=hand['inserted'],
                                    holding=hand.get('holding'), reactionN=hand['reactionN'])
                view['slots'] = slots
            if fields is None or NATIVE_VIEW_FIELDS.intersection(fields):
                # What the session changed is the native world's, never the committed engine's (which is as it was).
                view.update(self._native_view())
            if fields is not None:
                view = {key: view[key] for key in ('stateId', *fields) if key in view}
            event['view'] = view
        except Exception as error:  # noqa: BLE001 - one display failure must not stop the simulation
            event['error'] = {'code': 'EPISODE_VIEW_FAILED', 'message': str(error)[:500]}
        with owner._lock:
            deliver = owner._stop is None and seq == owner._view_seq
        if os.environ.get('RESECTIONLAB_NATIVE_VIEW_TRACE') == '1':
            print(f'native view {seq}: built, delivered={deliver} (newest {owner._view_seq}) error={event.get("error")}',
                  file=sys.stderr, flush=True)
        if deliver:
            self.emit(event)

    def _native_view(self):
        with self.view_lock:
            return self._native_view_locked()

    def _restored_view_world(self):
        """The native world as of a tick boundary, in the view world (caller holds ``view_lock``): the snapshot the runner takes through its
        mailbox is restored into a second world built once and never ticked, so the tick thread is not touched."""
        native = physics_world.module()
        data = self.runner.snapshot()
        if self.view_world is None:
            self.view_world = native.World(self.scene, self.hands, self.rate)
        world = self.view_world
        if self.baseline_digest is None:
            world.restore(self.runner.baseline())
            self.baseline_digest = world.digest()
        world.restore(data)
        return world

    @staticmethod
    def _hand_at(world, slot):
        """Where the hand stood when its way was asked for. What the desktop draws can be seconds behind, and a hand drawn back from there is put
        back into the cut it has just left."""
        hand = next((h for h in world.hands() if h['slot'] == slot and h.get('inserted')), None)
        return None if hand is None else {'position': [float(v) for v in hand['position']], 'quaternion': [float(v) for v in hand['quaternion']]}

    @staticmethod
    def _open_start(world, slot, chosen, roll, stand_mm):
        """``{'openStartMm'}``: how near the stand-off the tool may be set down (``physics_clearance.open_start``), for a hand that comes in from outside; empty when not known."""
        from . import physics_clearance
        if chosen is None or not hasattr(world, 'way_query_snapshot'):
            return {}
        start = physics_clearance.open_start(world.way_query_snapshot, slot, chosen, roll, stand_mm)
        return {} if start is None else {'openStartMm': start}

    def working_site(self, found, point, outward, slot, roll):
        """N3: where the ``slot`` hand's tool can work near ``point`` given every other tool in the field now (``physics_clearance``).
        ``found``: the registered pial sites near the point (the Python search, ``desktop_bridge.sandbox_working_site``). Read-only: the answer is
        computed on a copy of the world made at a tick boundary. Returns ``{'status': 'site', ...}`` or ``{'status': 'refused', ...}``."""
        from . import physics_clearance
        began = time.perf_counter()
        with physics_clearance.bring_view(self.view_lock):
            world = self._restored_view_world()
            physics_clearance.check_bring()
            restored = time.perf_counter()
            # A registered site above or below the pointed place along the corridor is another surface (the pial site above a cavity floor, the cortex under a
            # bone or dura rim): the pointed place is asked instead.
            near = physics_clearance.sites_on_the_pointed_surface(point, found, outward) if found else found
            if found and not near:
                return {'status': 'refused', 'code': 'SITE_ON_ANOTHER_SURFACE',
                        'reason': 'the registered sites near that point are on another surface of the corridor',
                        'clearance': {'restoreMs': round((restored - began) * 1e3, 1), 'queryMs': round((time.perf_counter() - restored) * 1e3, 1), 'checked': 0}}
            chosen, tried, why = physics_clearance.choose_site(self.scene, world, slot, near, np.asarray(point, float),
                                                               np.asarray(outward, float), roll)
            start = self._open_start(world, slot, chosen, roll, physics_clearance.STANDOFF_MM)
        spent = {'restoreMs': round((restored - began) * 1e3, 1), 'queryMs': round((time.perf_counter() - restored) * 1e3, 1),
                 'checked': len(tried)}
        if chosen is None:
            return {'status': 'refused', 'code': 'NO_CLEAR_APPROACH', 'reason': why, 'clearance': spent}
        return {'status': 'site', 'site': chosen['site'], 'axis': chosen['axis'], 'normal': chosen['normal'] or [0., 0., 1.],
                'veins': chosen['veins'], 'viaExterior': chosen['viaExterior'], 'liftMm': chosen.get('liftMm', 0.), 'from': self._hand_at(world, slot), **start,
                'clearance': {'minGapMm': chosen['minGapMm'], 'tiltDeg': chosen['tiltDeg'], **spent}}

    def working_touching(self, slot, point=None, asked=True, interrupted=lambda: False):
        """X1: what the ``slot`` hand's tool touches now (``physics_clearance.tool_contacts``), on the same copy of the world. Read-only.
        ``asked`` as ``{'freedomAxis'}`` (the user's own request) also measures the working space of the hand's instrument at ``point`` about that
        axis (``_working_space``)."""
        from . import physics_clearance
        began = time.perf_counter()
        axis = asked.get('freedomAxis') if isinstance(asked, dict) else None
        with self.view_lock:
            world = self._restored_view_world()
            restored = time.perf_counter()
            contacts = physics_clearance.tool_contacts(self.scene, self.engine.scene, world, slot)
            data = self.runner.snapshot() if axis is not None else None
        named = time.perf_counter()
        freedom = {} if axis is None else self._working_space(slot, point, axis, data, interrupted)
        failure = freedom.pop('error', None)
        return {'status': 'touching', 'contacts': contacts, **freedom,
                'clearance': {'restoreMs': round((restored - began) * 1e3, 1), 'queryMs': round((named - restored) * 1e3, 1),
                              **({} if axis is None else {'spaceMs': round((time.perf_counter() - named) * 1e3, 1)}),
                              **({} if failure is None else {'spaceError': failure})}}

    def place_obstruction(self, slot, pose):
        """What the ``slot`` hand's instrument would be inside if set at ``pose``, up to three names, stiff anatomy and tools first. Empty when it would be clear, when the hand
        is already in the field, or when the pose takes back an instrument left there (which stands where it holds tissue)."""
        from . import physics_clearance
        with self.view_lock:
            world = self._restored_view_world()
            hand = next(h for h in world.hands() if h['slot'] == slot)
            grasp = world.grasp
            if hand['inserted'] or any(not tool['attached'] and tool['instrument'] == hand['instrument'] and math.dist(tool['position'], pose['position']) <= TAKE_BACK_MM
                                       for tool in (grasp.placed() if grasp is not None else ())):
                return []
            contacts = physics_clearance.tool_contacts(self.scene, self.engine.scene, world, slot, 0., pose=pose)
        inside = sorted((c for c in contacts if c['depthMm'] > 0), key=lambda c: c['kind'] == 'soft')
        return list(dict.fromkeys(c['what'] for c in inside))[:3]

    def _working_space(self, slot, point, axis, data, interrupted):
        """Both readings of ``surgical_freedom`` on a world copy of its own (``data``: the snapshot), within ``WORKING_SPACE_BUDGET_S`` of wall time and
        given up at the next pose check once a goal or a cancel is posted. A measure not finished says so (``notMeasured``): 'budget', 'input', 'busy'
        (a measure already under way, or a tool switched on) or 'failed' (with ``error``, the exception). Nothing else of the episode is touched."""
        from . import physics_clearance
        unmeasured = lambda why: {name: {'defined': False, 'notMeasured': why} for name in ('freedom', 'freedomTouchFree')}
        if not self.space_lock.acquire(blocking=False):
            return unmeasured('busy')
        try:
            if self.space_world is None:
                self.space_world = physics_world.module().World(self.scene, self.hands, self.rate)
                self.space_world.restore(self.runner.baseline())
            self.space_world.restore(data)
            hands = self.space_world.hands()
            if any(h.get('active') for h in hands):
                return unmeasured('busy')
            instrument = next(h['instrument'] for h in hands if h['slot'] == slot)
            deadline = time.perf_counter() + WORKING_SPACE_BUDGET_S
            stop = lambda: 'input' if interrupted() else 'budget' if time.perf_counter() > deadline else None
            return {name: physics_clearance.surgical_freedom(self.scene, self.engine.scene, self.space_world, slot, instrument, np.asarray(point, float),
                                                             np.asarray(axis, float), touch_free=touch_free, stop=stop)
                    for name, touch_free in (('freedom', False), ('freedomTouchFree', True))}
        except Exception as error:
            return {**unmeasured('failed'), 'error': f'{type(error).__name__}: {error}'[:200]}
        finally:
            self.space_lock.release()

    def working_surface(self, point, outward, slot, roll, press=True):
        """W1: the pointed place as the ``slot`` hand's working point on whatever surface the world holds there (``physics_clearance.choose_surface``),
        asked of the same copy of the world. Read-only. Returns ``{'status': 'site', ...}`` or ``{'status': 'refused', 'code': 'NO_CLEAR_APPROACH', ...}``."""
        from . import physics_clearance
        began = time.perf_counter()
        with physics_clearance.bring_view(self.view_lock):
            world = self._restored_view_world()
            physics_clearance.check_bring()
            restored = time.perf_counter()
            # Exposure bodies moved off rest (flaps) are posed by the engine's state, not held by the world: the query meets them where they are drawn.
            self.engine.scene._displaced_bodies = physics_clearance.displaced_bodies(self.engine)
            # The whole ladder can read one deformed snapshot when the binding releases the GIL.
            # Older builds use a runner mailbox read per sweep, as does the differential path.
            native_way = None
            if hasattr(self.runner, 'way_query') and not reference_paths.use_reference('bring-clearance-python'):
                sweep = (world.way_query_snapshot if hasattr(world, 'way_query_snapshot') and not reference_paths.use_reference('bring-live-sweeps')
                         else self.runner.way_query)
                native_way = physics_clearance.NativeWay(lambda start, axis, quaternion, length, yields: sweep(
                    slot, start, axis, quaternion, length, .5, physics_clearance.CLEARANCE_MARGIN_MM, physics_clearance.ROUTE_PENETRATION_MM,
                    physics_clearance.SOFT_TOUCH_MM, yields))
            chosen, tried, why = physics_clearance.choose_surface(self.scene, self.engine.scene, world, slot, np.asarray(point, float),
                                                                  None if outward is None else np.asarray(outward, float), roll, press=press, native_way=native_way)
            if not press and chosen is not None and hasattr(world, 'way_query_snapshot'):
                back = physics_clearance.exchange_standoff(world.way_query_snapshot, slot, chosen, roll)
                if back is None:
                    chosen, why = None, 'No contact-free return for the new tool'
                else:
                    chosen['touchBackMm'] = back
            start = {} if chosen is None else self._open_start(world, slot, chosen, roll, physics_clearance.STANDOFF_MM + float(chosen.get('touchBackMm') or 0.)
                                                               + float(chosen.get('boreBackMm') or 0.))
            way_stats = None if native_way is None else {'sweeps': native_way.sweeps, 'ms': round(native_way.ms, 1), 'rejected': native_way.rejected, 'opened': native_way.opened, 'confirmed': native_way.confirmed}
        spent = {'restoreMs': round((restored - began) * 1e3, 1), 'queryMs': round((time.perf_counter() - restored) * 1e3, 1),
                 'checked': len(tried), **({'tissueNow': way_stats} if way_stats else {})}
        if chosen is None:
            return {'status': 'refused', 'code': getattr(why, 'code', 'NO_CLEAR_APPROACH'), 'reason': str(why), 'clearance': spent, **getattr(why, 'told', {})}
        return {'status': 'site', 'site': chosen['site'], 'axis': chosen['axis'], 'normal': chosen['normal'], 'surface': chosen['surface'],
                'rule': chosen['rule'], 'viaExterior': chosen['viaExterior'], 'liftMm': chosen.get('liftMm', 0.), 'from': self._hand_at(world, slot), 'snappedMm': chosen['snappedMm'], 'wasInside': chosen['wasInside'], 'yields': chosen.get('yields', []), 'touchBackMm': chosen.get('touchBackMm', 0.),
                'boreBackMm': chosen.get('boreBackMm', 0.), **({'bore': chosen['bore']} if 'bore' in chosen else {}), **start,
                'clearance': {'minGapMm': chosen['minGapMm'], 'tiltDeg': chosen['tiltDeg'], **spent}}

    def _native_view_locked(self):
        """The persistence fields from the native world, read from a copy: the snapshot the runner takes at a tick
        boundary is restored into a second world (built once, never ticked), so the tick thread is not touched. Fields
        keep the Python view's shapes (``removed``: emptied cells, ``holds``: {hand: {cells}}, ``fluid``: {name:
        {volumeMm3}}, ``cusaV4.removalFieldV1.removedSubSamples``) and add what only the native world has:
        ``nativeWorldV1`` (digest, baseline digest, the placed instruments, the liquid ledger, clock)."""
        trace = os.environ.get('RESECTIONLAB_NATIVE_VIEW_TRACE') == '1'
        began = time.perf_counter()
        marks = []
        mark = lambda name: marks.append((name, round((time.perf_counter() - began) * 1e3, 1)))  # noqa: E731
        world = self._restored_view_world()   # at a tick boundary, through the runner's mailbox (one snapshot: the digest is read from the copy)
        digest = world.digest()
        mark('restore')
        grid, fluid, grasp = world.grid, world.fluid, world.grasp
        removed = [int(c) for c in grid.removed_cells()] if grid is not None else []
        sub_samples = int(grid.removed_sub_samples) if grid is not None else 0
        holds, placed = {}, []
        for tool in grasp.placed() if grasp is not None else ():
            placed.append({'id': int(tool['id']), 'instrument': tool['instrument'], 'owner': tool['owner'],
                           'attached': bool(tool['attached']), 'holdingForceN': float(tool['holdingForceN']),
                           'reactionN': [float(v) for v in tool['reactionN']]})
        for slot in ('left', 'right'):
            hand = grasp.hand(slot) if grasp is not None else None
            if not hand or not hand['holding']:
                continue
            ids = [hand['placedId']] if hand.get('placedId') else list(range(int(hand['samples'])))
            holds[slot] = {'cells': ids, 'kind': hand['kind'], 'instrument': hand['instrument'],
                           'samples': int(hand['samples'])}
        for tool in placed:
            # A placed instrument stays a hold of the world after its hand changed tool: the hold is the instrument's.
            if not tool['attached'] and tool['owner'] not in holds:
                holds[tool['owner']] = {'cells': [tool['id']], 'kind': 'placed', 'instrument': tool['instrument'],
                                        'samples': 0, 'leftInPlace': True}
        ledger = fluid.ledger() if fluid is not None else None
        liquid = {} if ledger is None else {'liquid': {'volumeMm3': float(ledger['heldMm3'])}}
        view = {'removed': removed, 'holds': holds, 'fluid': liquid,
                'cusaV4': {'removalFieldV1': {'removedSubSamples': sub_samples}}}
        # ``view.stateId`` stays the display id (``episode:<id>:<revision>``: the desktop drops a view event without it);
        # the world's own identity is ``nativeWorldV1.stateId`` / ``digest``.
        view['nativeWorldV1'] = {'schema': 'resectionlab.native-world-view.v1', 'digest': digest,
                                 'stateId': f'native:{digest}',
                                 'baselineDigest': self.baseline_digest, 'ticks': int(world.ticks),
                                 'simSeconds': float(world.sim_seconds), 'removedCells': len(removed),
                                 'removedSubSamples': sub_samples, 'placed': placed,
                                 'fluidLedger': None if ledger is None else {
                                     key: ledger[key] for key in ('addedMm3', 'aspiratedMm3', 'spilledMm3', 'heldMm3',
                                                                  'residualQuanta')}}
        mark('read')
        if trace:
            print(f'native view: {marks}', file=sys.stderr, flush=True)
        return view

    # -- rate window and summary -----------------------------------------------------------------------------------
    def _rate(self, frame, spent):
        window, owner = self.window, self.owner
        self.stats['publishMs'].append(spent)
        window['rows'] += 1
        window['tick'].append(frame['tickMs'])
        window['publish'].append(spent)
        now = owner.clock()
        if window['t'] is None:
            window['t'], window['sim'] = now, frame['simSeconds']
        elif now - window['t'] >= EPISODE_RATE_WINDOW_S:
            seconds = now - window['t']
            failures = self.runner.stats()
            self.emit({'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'kind': 'rate',
                       'revision': frame['revision'], 'ticksPerSecond': window['rows'] / seconds,
                       'simulatedOverWall': (frame['simSeconds'] - window['sim']) / seconds,
                       'behindTicks': frame['behindTicks'], 'tickMs': _percentiles(window['tick']),
                       'softFallbackTicks': failures['softFallbackTicks'],
                       'softRejectedSettles': failures['softRejectedSettles'],
                       'publishMs': _percentiles(window['publish']), 'bytesPerSecond': window['bytes'] / seconds,
                       'rateHz': self.rate, **self._latency()})
            window.update(t=now, rows=0, sim=frame['simSeconds'], tick=[], publish=[], bytes=0)

    def summary(self, failure, started_wall, preparation_ms):
        owner = self.owner
        stats = self.runner.stats()
        wall = self.owner.clock() - started_wall
        self.last_tick_wall = self.last_tick_wall or wall
        recent = np.asarray(stats['recentTickMs'], float)
        paused = stats['pausedWallSeconds']
        # Rates over the runner's own clock, from its start to its last tick (not the teardown after it).
        running = max(self.last_tick_wall - paused, 1e-9)
        tick = {**_percentiles(recent.tolist()), 'p99': float(np.percentile(recent, 99)) if recent.size else None}
        frame = self.frame
        summary = {'schema': EPISODE_STREAM, 'episodeId': owner.episode_id, 'engine': ENGINE,
                   'continuedWorld': owner.continued,
                   'reason': owner._stop, 'status': 'failed' if failure is not None else 'stopped',
                   'catchUp': CATCH_UP_POLICY, 'rateHz': self.rate, 'ticks': stats['ticks'], 'wallSeconds': wall,
                   'pausedSeconds': paused, 'simulatedSeconds': stats['simSeconds'],
                   'ticksPerSecond': stats['ticks'] / running, 'simulatedOverWall': stats['simSeconds'] / running,
                   'behindTicksMax': stats['maxBehindTicks'],
                   **owner._admission(),
                   'softRejectedSettles': stats['softRejectedSettles'],
                   'softFallbackTicks': stats['softFallbackTicks'], 'softFallbacks': stats['softFallbacks'],
                   'behindTicksEnd': frame['behindTicks'] if frame is not None else 0, 'overruns': stats['overruns'],
                   'tickMs': tick, 'publishMs': _percentiles(self.stats['publishMs']),
                   'publicationPreparationMs': preparation_ms, 'poses': self.stats['poses'],
                   'poseBytes': self.stats['poseBytes'], 'fieldMessages': self.stats['fieldMessages'],
                   'fieldBytes': self.stats['fieldBytes'], 'skippedFrames': self.stats['skippedFrames'],
                   'controlFrames': self.stats['controlFrames'],
                   'coalescedFieldTicks': self.publisher.coalesced_frames,
                   'unsupportedFields': dict(owner.fields.unsupported),
                   'bytesPerSecond': (self.stats['poseBytes'] + self.stats['fieldBytes'] + self.envelope_bytes) / running,
                   **({'extraRemovalCredits': self.extra_cuts} if self.removal_credit else {}),
                   **({'unitWindow': self.unit_window, 'unitOccupancy': self.occupancy,
                       'engineWall': getattr(owner, 'cavity', None) is not None, 'wallRefusals': self.stats['wallRefusals'],
                       'unitRateHz': self.units_sent / running} if self.unit_window else {}),
                   **({'poseLaneVersion': 1, 'poseRows': self.pose_rows, 'poseOverflows': self.pose_overflows,
                       'poseResyncs': self.pose_restarts} if self.pose_lane else {}),
                   'commits': 0, 'checkpointPeriodSeconds': CHECKPOINT_PERIOD_S, 'saves': [],
                   'goalEnds': self.goal_ends, 'stateId': self.state_id, 'position': self.start_actions,
                   'startPosition': self.start_actions, 'installedStateId': None,
                   'stats': {key: stats[key] for key in ('ticks', 'overruns', 'commands', 'resets', 'maxBehindTicks', 'solveWorkers',
                                                         'pausedWallSeconds', 'wallSeconds', 'simSeconds',
                                                         'pythonEntries', 'tickMs', 'worldReads', 'readMs',
                                                         'readMaxMs', 'readDelayedTicks', 'readLateMs')}}
        if failure is not None:
            summary['failure'] = {'code': getattr(failure, 'code', 'EPISODE_TICK_FAILED'),
                                  'message': str(failure)[:500], 'lastCommittedStateId': self.state_id,
                                  'lastCommittedPosition': self.start_actions, 'uncommittedTicksLost': 0,
                                  'revision': self.revision}
        return summary


def _section_cost(record, sizes):
    field = record['field']
    if record['op'] == stream.FULL:
        buffer = record['buffer']
        rows = len(buffer[0] if isinstance(buffer, tuple) else buffer)
    else:
        rows = len(record.get('data', ()))
    return {'bytes': sizes[stream.TYPED[field][0]], 'rows': rows, 'deleted': len(record.get('deleted', ())),
            'revision': record['revision'], 'op': record['op']}


def _equal(a, b):
    if isinstance(b, stream.NativeWallBuffer) and isinstance(a, tuple) and (changed := b.changes_from(a)) is not None:
        return not changed.size
    if not isinstance(a, tuple) or not isinstance(b, tuple):
        return isinstance(a, np.ndarray) and isinstance(b, np.ndarray) and a.shape == b.shape and a.tobytes() == b.tobytes()
    return (len(a[0]) == len(b[0]) and np.array_equal(a[0], b[0]) and a[1].shape == b[1].shape
            and a[1].tobytes() == b[1].tobytes())


def _field_payload(revision, base, records, revisions, final, sizes, encode_ms=None, cavity=None):
    from .surgical_live_loop import episode_field_payload
    return episode_field_payload(revision, base, records, field_revisions=revisions, final=final, record_bytes=sizes,
                                 encode_ms=encode_ms, direct=not reference_paths.use_reference('episode-copy-fields'),
                                 cavity=cavity)
