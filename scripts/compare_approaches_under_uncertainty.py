#!/usr/bin/env python3
"""Compare two declared post-exposure approaches to one target under sampled hidden truth.

  compare_approaches_under_uncertainty.py select CASE --output DIR
  compare_approaches_under_uncertainty.py run CASE --arm A|B --seeds 1-8 --output DIR
  compare_approaches_under_uncertainty.py summarize --output DIR

The protocol is frozen in ``manifests/experiments/approach-comparison-uncertainty-v1.json``.
Both arms start from one saved post-exposure engine state of the case and are
executed by the same scripted controller through the engine's public actions
(``SurgicalEngine.step`` in the desktop episode interface, ``host_engine_episode``),
with the same budgets. Nothing here writes engine state or changes physics.

Truth and estimate. The engine runs on the case as built (the truth). Each
seeded sample of the declared ``TruthDistribution`` (``surgical_operator_env``,
assumed-research, reused unchanged) defines what the controller believes: its
lesion and tract estimates are the true memberships displaced by the sampled
whole-cell shifts along the working grid's outward axis, and its navigation is
offset by the sampled rigid registration error, so every commanded position is
the planned image position minus that offset. This is the same estimate-truth
relation as ``OperatorSurgicalEnv`` with the roles of the fixed and sampled
member swapped (there the estimate is fixed and the truth sampled). Vessel
estimates are used as segmented (their error is UNKNOWN, not modelled). The
controller never reads removal ledgers, tract or lesion truth, or the hidden
bleeding ledger; ``evaluate`` reads them afterwards.

Attribution: the plan geometry (stop band, vessel clearance, extent inset, sag
fraction, pivot fan, corridor cylinder, line search) is a generalised minimal
copy of ``StagedPlan`` and ``Aspirator._run`` in ``scripts/host_staged_operation.py``
(not imported, because that file is being edited by another agent); the
closed-loop CUSA stroke is ``host_rehearsal_actions._active``, imported unchanged.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys
from time import perf_counter

import numpy as np
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

MANIFEST = ROOT / 'manifests/experiments/approach-comparison-uncertainty-v1.json'

# Copied from scripts/host_staged_operation.py (assumed-research margins of the recorded operator).
STOP_BAND_MM = 3.
VESSEL_CLEARANCE_MM = 2.4
VESSEL_SPARING_MM = 4.5
EXTENT_INSET_MM = 2.
DEPTH_SAG_FRACTION = .8
CORRIDOR_RADIUS_MM = 4.
AZIMUTH_SPACING_RAD = .12
REORIENT_HEIGHT_MM = 3.
EXPECTED_RELATIVE_RATE = .6
COLLISION_PARTIALS = ('TOOL_COLLISION',)
# Partial outcomes where the instrument meets the exposure or the other hand: the line ends there and is recorded.
ACCESS_PARTIALS = ('OPERATIVE_DEEP_INSTRUMENT_ON_CRANIAL_LAYER', 'TOOL_COLLISION', 'SHAFT_COLLISION',
                   'RETAINED_TISSUE_COLLISION')
ASSISTANT_FAR_MM = (0., -260., 140.)


def load_manifest():
    return json.loads(MANIFEST.read_text())


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return 'sha256:' + digest.hexdigest()


def code_fingerprint():
    """Digest of the engine sources this run executed (the tree is shared with other agents)."""
    digest = hashlib.sha256()
    for path in sorted((ROOT / 'src/resectionlab').glob('*.py')):
        digest.update(path.name.encode()); digest.update(path.read_bytes())
    return 'sha256:' + digest.hexdigest()


def _edt(mask, spacing):
    return ndimage.distance_transform_edt(mask, sampling=spacing)


def _shift(mask, cells, axis):
    """``surgical_operator_env._shift``: a whole-cell displacement that drops what leaves the grid."""
    out = np.roll(mask, cells, axis=axis)
    if cells:
        index = [slice(None)] * 3
        index[axis] = slice(0, cells) if cells > 0 else slice(cells, None)
        out[tuple(index)] = False
    return out


def sag(mask, cells):
    """Pre-operative mask moved down (-k) by the applied sag, as StagedPlan does."""
    out = np.zeros_like(mask)
    out[:, :, :mask.shape[2] - cells] = mask[:, :, cells:] if cells else mask
    return out


# ---------------------------------------------------------------------------
# Case loading
# ---------------------------------------------------------------------------

def load_common(case_cfg):
    """The engine at the case's saved common state, in the desktop episode interface (table frame)."""
    from engine_segment_bench import expected_ids, load_package, start_from_checkpoint
    from host_engine_episode import EngineEpisode
    package = ROOT / case_cfg['package']
    scene, record, _ = load_package(package)
    engine, position = start_from_checkpoint(scene, record, package, expected_ids(package, record))
    if position != case_cfg['position'] or engine.state_id != case_cfg['stateId']:
        raise ValueError('The common state differs from the frozen protocol')
    return scene, engine


def episode(engine):
    from host_engine_episode import EngineEpisode
    live = EngineEpisode(engine)
    live._saved_cusa_contact = True  # _active saves a parity witness once; not needed here.
    return live


class Truth:
    """Privileged masks of the case (table grid); used to derive estimates and to evaluate."""

    def __init__(self, live):
        scene = live.scene
        self.scene = scene
        labels = scene.labels
        materials = {r['id']: r['material'] for r in scene.regions}
        self.names = {r['id']: r['name'] for r in scene.regions}
        self.tumour = np.isin(labels, [i for i, m in materials.items() if m == 'tumor'])
        self.vessel = np.isin(labels, [i for i, m in materials.items() if m == 'vessel'])
        rigid = np.isin(labels, [i for i, m in materials.items() if m in ('bone', 'membrane')])
        flaps = np.zeros(labels.size, dtype=bool)
        for body in scene.properties['operativeExposureV1']['bodies'].values():
            flaps[np.asarray(body['cells'], dtype=np.int64)] = True
        self.rigid = rigid & ~flaps.reshape(labels.shape)
        self.tissue = np.isin(labels, [i for i, m in materials.items() if m in ('soft_tissue', 'tumor')])
        from resectionlab.surgical_vessel_bleeding import cells_from_runs
        regions = scene.properties.get('hostTractMembershipV1', {}).get('regions', {})
        self.tracts = {}
        for name, runs in regions.items():
            mask = np.zeros(labels.size, dtype=bool); mask[cells_from_runs(runs)] = True
            self.tracts[name] = mask.reshape(labels.shape)
        from host_resection_plan import PreoperativeAnatomy
        self.cerebral = PreoperativeAnatomy(scene).cerebral

    def planned_extent(self):
        """The nominal planned extent in pre-operative cells: lesion beyond the tract band and vessel clearance."""
        envelope = ndimage.binary_fill_holes(self.tumour)
        outside = np.zeros(self.tumour.shape, dtype=bool)
        for mask in self.tracts.values():
            outside |= mask & ~envelope
        sp = self.scene.spacing
        return self.tumour & (_edt(~outside, sp) > STOP_BAND_MM) & ~self.vessel


class Estimate:
    """What the controller believes for one truth sample: shifted lesion and tract estimates, registration offset."""

    def __init__(self, truth, sample, sag_cells, frame):
        self.truth = truth
        self.sample = sample
        axis = 2  # The working grid's outward axis (TruthDistribution.axis).
        tumour = _shift(truth.tumour, -sample['lesionShiftCells'], axis) & truth.cerebral
        tract = np.zeros_like(tumour)
        for mask in truth.tracts.values():
            tract |= _shift(mask, -sample['tractShiftCells'], axis)
        envelope = ndimage.binary_fill_holes(tumour)
        outside = tract & ~envelope
        sp = truth.scene.spacing
        self.extent_preop = tumour & (_edt(~outside, sp) > STOP_BAND_MM) & ~truth.vessel
        self.sag_cells = sag_cells
        self.tumour = sag(tumour, sag_cells)
        self.extent = sag(self.extent_preop, sag_cells)
        self.tract_outside = sag(outside, sag_cells)
        vessel = sag(truth.vessel, sag_cells)
        self.vessel_gap = _edt(~vessel, sp)
        self.tract_gap = _edt(~self.tract_outside, sp)
        self.inset = _edt(self.extent, sp)
        self.tissue = sag(truth.tissue, sag_cells)
        self.cerebral = sag(truth.cerebral, sag_cells)
        self.rigid = truth.rigid
        # Navigation reads true position + offset; the operator steers so the reading matches the plan.
        self.offset_table = np.asarray(frame.vector(sample['registrationOffsetMm']), dtype=float)
        self.scene = truth.scene

    def index(self, points):
        s = self.scene
        return np.rint(np.asarray(points, float) @ s.inverse[:3, :3].T + s.inverse[:3, 3]).astype(int)

    def inside(self, index):
        return np.all(index >= 0) and np.all(index < self.scene.shape)

    def centroid(self):
        cells = np.flatnonzero(self.tumour)
        return self.scene.points(cells).mean(axis=0)

    def surface_z(self, x, y):
        """Pre-operative cerebral top in the column, moved by the applied sag."""
        i, j, _ = self.index([[x, y, 0.]])[0]
        column = np.flatnonzero(self.cerebral[i, j])
        if not len(column):
            return None
        return float(self.scene.affine[2, 3] + column.max() * self.scene.spacing[2])


# ---------------------------------------------------------------------------
# Plan: one declared corridor (entry, axis), pivot fan and admissible lines
# ---------------------------------------------------------------------------

class Plan:
    """StagedPlan generalised to an oblique axis: pivot fan inside the estimated extent plus a corridor cylinder."""

    def __init__(self, estimate, entry_xy, axis):
        self.e = estimate
        axis = np.asarray(axis, dtype=float); self.axis = axis / np.linalg.norm(axis)
        z = estimate.surface_z(*entry_xy)
        if z is None:
            raise ValueError('No cortex under the declared entry')
        self.surface = np.array([entry_xy[0], entry_xy[1], z + .5 * estimate.scene.spacing[2]])
        roof = None
        for s in np.arange(0., 60., .5):
            index = estimate.index([self.surface + s * self.axis])[0]
            if not estimate.inside(index):
                break
            if estimate.tumour[tuple(index)]:
                roof = s; break
        if roof is None:
            raise ValueError('The declared axis does not meet the estimated lesion')
        self.roof_s = float(roof)
        self.pivot = self.surface + .5 * self.roof_s * self.axis

    def admissible(self, point):
        e = self.e
        index = e.index([point])[0]
        if not e.inside(index):
            return False
        index = tuple(index)
        if e.vessel_gap[index] < VESSEL_CLEARANCE_MM or e.rigid[index]:
            return False
        if e.inset[index] >= EXTENT_INSET_MM:
            return True
        rel = np.asarray(point) - self.pivot
        s = rel @ self.axis
        lateral = np.linalg.norm(rel - s * self.axis)
        # The corridor cylinder continues through the lesion roof until the tip is inside the extent.
        return s <= .5 * self.roof_s + EXTENT_INSET_MM + .5 and lateral <= CORRIDOR_RADIUS_MM

    def line(self, direction):
        d = np.asarray(direction, dtype=float); d /= np.linalg.norm(d)
        if d[2] >= -.2:
            return None
        start = (self.surface[2] - self.pivot[2]) / d[2]
        for s in np.arange(start, 0., .5):
            if not self.admissible(self.pivot + s * d):
                return None
        end = None
        for s in np.arange(0., 45., .5):
            if not self.admissible(self.pivot + s * d):
                break
            end = s
        if end is None or (self.pivot + end * d - self.surface) @ self.axis < self.roof_s + 2.:
            return None
        return {'direction': d.tolist(), 'endS': float(end), 'end': (self.pivot + end * d).tolist()}

    def fan(self, tilts):
        """Lines in rings of increasing tilt about the plan axis (core first, then outward)."""
        a = self.axis
        u = np.cross(a, [1., 0., 0.]) if abs(a[0]) < .9 else np.cross(a, [0., 1., 0.])
        u /= np.linalg.norm(u); v = np.cross(a, u)
        rows = []
        for tilt_deg in tilts:
            tilt = math.radians(tilt_deg)
            count = 1 if tilt == 0. else max(4, int(round(2 * math.pi * math.sin(tilt) / AZIMUTH_SPACING_RAD)))
            for n in range(count):
                phi = 2 * math.pi * n / count
                d = math.cos(tilt) * a + math.sin(tilt) * (math.cos(phi) * u + math.sin(phi) * v)
                row = self.line(d)
                if row is not None:
                    row.update(tiltDeg=float(tilt_deg), azimuthRad=float(phi))
                    rows.append(row)
        return rows

    def vessel_near(self, point):
        index = self.e.index([point])[0]
        return self.e.inside(index) and bool(self.e.vessel_gap[tuple(index)] < VESSEL_SPARING_MM)

    def h_point(self, d):
        d = np.asarray(d, dtype=float)
        z = self.surface[2] + REORIENT_HEIGHT_MM
        return self.pivot + (z - self.pivot[2]) / d[2] * d

    def summary(self):
        return {'surfaceTableMm': self.surface.tolist(), 'axisTable': self.axis.tolist(),
                'pivotTableMm': self.pivot.tolist(), 'lesionRoofAlongAxisMm': self.roof_s,
                'plannedExtentCellsInEstimate': int(self.e.extent_preop.sum())}


# ---------------------------------------------------------------------------
# Approach selection (frozen rule, nominal estimate only)
# ---------------------------------------------------------------------------

NOMINAL = {'lesionShiftCells': 0, 'tractShiftCells': 0, 'registrationOffsetMm': [0., 0., 0.], 'seed': None}


def dural_opening_radius(live):
    """Radius of the dural flap footprint about the entry column (table frame), from the declared body."""
    cells = np.asarray(live.scene.properties['operativeExposureV1']['bodies']['dura']['cells'], dtype=np.int64)
    points = live.scene.points(cells)
    return float(np.hypot(points[:, 0], points[:, 1]).max())


def select_arms(live, truth, rule, sag_cells):
    from host_rehearsal_actions import Field  # noqa: F401  (ShaftClearance below reads the same field)
    estimate = Estimate(truth, NOMINAL, sag_cells, live.frame)
    centroid = estimate.centroid()
    entry_a = np.asarray(rule['armA']['entryTableXY'], dtype=float)
    arms = {'A': {'name': rule['armA']['name'], 'entryTableXY': entry_a.tolist(), 'axisTable': [0., 0., -1.]}}
    radius = dural_opening_radius(live) - rule['armB']['rimMarginMm']
    clearance = ShaftClearance(live)
    sp = truth.scene.spacing
    candidates = []
    for x in np.arange(-radius, radius + 1e-9, 1.):
        for y in np.arange(-radius, radius + 1e-9, 1.):
            if math.hypot(x, y) > radius or math.hypot(x - entry_a[0], y - entry_a[1]) < rule['armB']['minSeparationMm']:
                continue
            z = estimate.surface_z(x, y)
            if z is None:
                continue
            entry = np.array([x, y, z])
            d = centroid - entry; d /= np.linalg.norm(d)
            tilt = math.degrees(math.acos(-d[2]))
            cap = rule['armB']['maxAxisTiltDeg']
            if tilt > cap:  # rotate toward vertical to the cap, keeping the azimuth
                horizontal = np.array([d[0], d[1], 0.]); horizontal /= np.linalg.norm(horizontal)
                d = math.sin(math.radians(cap)) * horizontal + np.array([0., 0., -math.cos(math.radians(cap))])
            try:
                plan = Plan(estimate, (x, y), d)
            except ValueError:
                continue
            if not clearance.clear(plan.h_point(d), d, start=0.):
                continue
            # Corridor segment from the cortex to the depth of the lesion centroid along the axis.
            depth = max(1., (centroid - plan.surface) @ d)
            samples = plan.surface + np.outer(np.arange(0., depth + 1e-9, .5), d)
            index = estimate.index(samples)
            ok = np.all((index >= 0) & (index < truth.scene.shape), axis=1)
            tract_gap = float(estimate.tract_gap[tuple(index[ok].T)].min())
            vessel_near = int(np.count_nonzero(estimate.vessel_gap[tuple(index[ok].T)] < VESSEL_SPARING_MM))
            candidates.append((tract_gap, -vessel_near, x, y, d.tolist(), tilt))
    if not candidates:
        raise ValueError('No admissible alternative entry inside the dural opening')
    candidates.sort(key=lambda c: (c[0], c[1], -abs(c[2]), -abs(c[3])), reverse=True)
    best = candidates[0]
    arms['B'] = {'name': rule['armB']['name'], 'entryTableXY': [best[2], best[3]], 'axisTable': best[4],
                 'selection': {'minTractEstimateDistanceAlongCorridorMm': best[0],
                               'samplesWithinVesselSparingDistance': -best[1],
                               'uncappedAxisTiltDeg': best[5], 'candidates': len(candidates)}}
    # Describe both nominal corridors for the debrief (geometry only, nominal estimate).
    for key, arm in arms.items():
        plan = Plan(estimate, arm['entryTableXY'], arm['axisTable'])
        arm['nominalPlan'] = plan.summary()
        arm['nominalLines'] = len(plan.fan(rule['controller']['tiltRingsDeg']))
        arm['entryRas'] = live.frame.ras_point(plan.surface)
    sep = math.dist(arms['A']['entryRas'], arms['B']['entryRas'])
    angle = math.degrees(math.acos(np.clip(np.dot(arms['A']['axisTable'], arms['B']['axisTable']), -1, 1)))
    arms['entrySeparationMm'] = sep
    arms['axisAngleDeg'] = angle
    arms['estimatedLesionCentroidTableMm'] = centroid.tolist()
    return arms


class ShaftClearance:
    """Copy of host_staged_operation.ShaftClearance: clearance of the mounted shaft from the visible exposure."""

    def __init__(self, live):
        from host_rehearsal_actions import Field
        field = Field(live)
        materials = {r['id']: r['material'] for r in live.scene.regions}
        layers = {row['name']: row.get('role') for row in live.scene.properties['hostRehearsalV1']['layers']}
        cerebral = [r['id'] for r in live.scene.regions
                    if materials[r['id']] in ('tumor', 'vessel') or layers.get(r['name']) in (
                        'cortex', 'white', 'deep', 'brainstem', 'cerebellum') or r['name'].endswith('(tract)')]
        solid = (field.labels > 0) & ~np.isin(field.labels, cerebral)
        self.scene = live.scene
        self.distance = _edt(~solid, live.scene.spacing)
        self.slack = float(np.linalg.norm(live.scene.spacing)) / 2. + .25

    def clear(self, tip, direction, *, start, radii=((0., 80., .5), (80., 184., 10.))):
        d = np.asarray(direction, dtype=float) / np.linalg.norm(direction)
        for a, b, radius in radii:
            for offset in np.arange(max(a, start), b + 1e-9, .5):
                point = np.asarray(tip) - offset * d
                index = np.rint(self.scene.inverse[:3, :3] @ point + self.scene.inverse[:3, 3]).astype(int)
                if np.any(index < 0) or np.any(index >= self.scene.shape):
                    continue
                if self.distance[tuple(index)] < radius + self.slack:
                    return False
        return True


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------

class BudgetSpent(Exception):
    pass


class Controller:
    """One arm under one truth sample: the pivot fan, ring by ring, with the declared budgets and stop rules."""

    def __init__(self, live, truth, plan, budgets, common_removed):
        from host_rehearsal_actions import _aspirator_settings, hands
        self.live, self.truth, self.plan, self.budgets = live, truth, plan, budgets
        self.left, self.right = hands(live)
        self.params = _aspirator_settings(live, 1.)
        self.sparing = _aspirator_settings(live, .4)
        self.start_actions = len(live.engine.actions)
        self.start_seconds = live.engine.state['elapsedSeconds']
        self.common_removed = common_removed
        self.mounted = None
        self.counts = {'skippedPoses': 0}
        self.clearance = ShaftClearance(live)
        self.swept = np.zeros(truth.scene.shape, dtype=bool)
        self.lines = []
        self.stop_reason = None
        self.vessel_events = []

    # The commanded physical position: what the operator puts at the planned image position.
    def physical(self, point):
        return (np.asarray(point, dtype=float) - self.plan.e.offset_table).tolist()

    def charge(self):
        engine = self.live.engine
        used = len(engine.actions) - self.start_actions
        seconds = engine.state['elapsedSeconds'] - self.start_seconds
        removed = (len(engine.state['removed']) - self.common_removed) * float(self.truth.scene.voxel_mm3)
        if used >= self.budgets['maxActions']:
            raise BudgetSpent('action-budget')
        if seconds >= self.budgets['maxSimulatedSeconds']:
            raise BudgetSpent('simulated-time-budget')
        if removed >= self.budgets['removalCapMm3']:
            raise BudgetSpent('removal-cap')

    def _pose_path(self, start, end, direction, step=1.5):
        from glioma_walkthrough_actions import pose
        from host_resection_plan import tool_quaternion
        q = tool_quaternion(direction)
        length = float(np.linalg.norm(np.asarray(end) - start))
        count = max(1, math.ceil(length / step))
        points = [np.asarray(start) + (np.asarray(end) - start) * (i / count) for i in range(1, count + 1)]
        return [pose(self.physical(p), q) for p in points], points

    def work(self, a, b):
        """Expected tissue in the tip's swept ball, from the ESTIMATE (sagged pre-op tissue), not the engine."""
        scene = self.truth.scene
        a, b = np.asarray(a, float), np.asarray(b, float)
        lo = np.maximum(self.plan.e.index([np.minimum(a, b) - 2.5])[0], 0)
        hi = np.minimum(self.plan.e.index([np.maximum(a, b) + 2.5])[0] + 1, scene.shape)
        grid = np.indices(hi - lo).reshape(3, -1).T + lo
        centres = grid @ scene.affine[:3, :3].T + scene.affine[:3, 3]
        ab = b - a
        t = np.clip((centres - a) @ ab / max(ab @ ab, 1e-12), 0., 1.)
        near = np.linalg.norm(centres - (a + t[:, None] * ab), axis=1) <= 2.
        cells = tuple(grid[near].T)
        value = float(np.count_nonzero(self.plan.e.tissue[cells] & ~self.swept[cells])) * float(scene.voxel_mm3)
        self.swept[cells] = True
        return value

    def park_assistant(self):
        """Move the idle left instrument beyond the handpiece sweep (as park_assistant_far)."""
        from glioma_walkthrough_actions import DOWN, pose
        left = self.left
        tip = np.asarray(left.slot['position'])
        far = list(ASSISTANT_FAR_MM)
        if np.linalg.norm(tip - far) > .1:
            self.charge()
            left.action('Park the idle assistant instrument clear of the aspirator', 'withdraw', 1.5,
                        path=[pose([tip[0], tip[1], max(tip[2], 140.)], left.slot['quaternion']),
                              pose([tip[0], -260., 140.], DOWN), pose(far, DOWN)])
        left.parking = far

    def exterior(self, d):
        from host_resection_plan import EXTERIOR_Z, line_point
        return line_point(self.plan.pivot, np.asarray(d, float), EXTERIOR_Z)

    def mount(self, d):
        from glioma_walkthrough_actions import pose
        from host_resection_plan import tool_quaternion
        hand = self.right
        q = tool_quaternion(d)
        if hand.slot['instrument'] != 'cusa':
            self.charge()
            self.live.step('Select cusa', {'slot': hand.side, 'operation': 'exchange', 'duration': .1, 'instrument': 'cusa'})
        self.charge()
        hand.action('Mount the aspirator outside the head on the planned line', 'place',
                    path=[pose(hand.slot['position'], hand.slot['quaternion']), pose(self.physical(self.exterior(d)), q)],
                    parameters=self.params)
        h = self.plan.h_point(d)
        self.charge()
        hand.action('Bring the idle aspirator down the line to above the cortex', 'move',
                    max(.4, float(np.linalg.norm(h - self.exterior(d))) / 25.), path=[pose(self.physical(h), q)])
        self.mounted = list(d)

    def leave(self, label='Withdraw the aspirator along the line to the exterior'):
        """Withdrawal is always allowed past the budgets: an arm ends with its instrument out."""
        from glioma_walkthrough_actions import DOWN, pose
        from host_resection_plan import tool_quaternion
        if self.mounted is None:
            return
        d = np.asarray(self.mounted); hand = self.right
        if self.live.view['slots'][hand.side]['active']:
            hand.action('Stop ultrasonic aspiration', 'deactivate')
        exterior = self.physical(self.exterior(d))
        tip = np.asarray(hand.slot['position'])
        height = max(hand.clearance, exterior[2])
        path = [pose(exterior, tool_quaternion(d)), pose([*hand.parking[:2], height], DOWN), pose(hand.parking, DOWN)]
        hand.action(label, 'withdraw', max(.5, float(np.linalg.norm(np.asarray(exterior) - tip)) / 25.), path=path,
                    allowed_partial=ACCESS_PARTIALS)
        self.mounted = None

    def reorient(self, d):
        from glioma_walkthrough_actions import pose
        from host_resection_plan import tool_quaternion
        if self.mounted is None:
            self.mount(d); return
        start = np.asarray(self.right.slot['position'])
        end = np.asarray(self.physical(self.plan.h_point(d)))
        self.charge()
        try:
            outcome = self.right.action('Turn the aspirator above the cortex onto the next line', 'move',
                                        max(.3, float(np.linalg.norm(end - start)) / 10.),
                                        path=[pose(end.tolist(), tool_quaternion(d))], allowed_partial=COLLISION_PARTIALS)
        except ValueError:
            outcome = {'status': 'rejected'}
        if outcome['status'] == 'accepted':
            self.mounted = list(d); return
        self.leave('Withdraw the aspirator to re-enter on the next line')
        self.mount(d)

    def _vessel_events(self, first):
        found = []
        for row in self.live.rows[first:]:
            for event in row['events']:
                if event.get('kind') in ('cusa_spared_failure', 'vessel_injury'):
                    found.append({'action': row['index'], 'kind': event.get('kind')})
        return found

    def _access_block(self, error):
        """A partial outcome where the shaft meets the exposure ends the line (recorded), anything else the arm."""
        reason = str(error)
        if not any(code in reason for code in ACCESS_PARTIALS):
            raise error
        code = next(code for code in ACCESS_PARTIALS if code in reason)
        self.counts['access ' + code] = self.counts.get('access ' + code, 0) + 1
        return code

    def run_line(self, row):
        from host_rehearsal_actions import _active
        from glioma_walkthrough_actions import pose
        d = np.asarray(row['direction'])
        h, end = self.plan.h_point(d), np.asarray(row['end'])
        if not self.clearance.clear(np.asarray(self.physical(h)), d, start=0.):
            return {'status': 'shaft-clearance'}
        if self.mounted is None:
            self.mount(d)
        elif not np.allclose(self.mounted, d):
            self.reorient(d)
        poses, points = self._pose_path(h, end, d)
        works, previous = [], h
        for point in points:
            works.append(self.work(previous, point) / EXPECTED_RELATIVE_RATE)
            previous = point
        sparing = [self.plan.vessel_near(p) for p in points]
        first = len(self.live.rows)
        index, blocked = 0, None
        while index < len(poses):
            group = index
            while group < len(poses) and sparing[group] == sparing[index]:
                group += 1
            self.charge()
            start = pose(self.right.slot['position'], self.right.slot['quaternion'])
            try:
                got = _active(self.right, 'Work the planned line with the tip running', [start] + poses[index:group],
                              [0.] + works[index:group], self.sparing if sparing[index] else self.params, self.counts,
                              max_seconds=25., max_poses=40)
            except ValueError as error:
                blocked = self._access_block(error)
                break
            if got < group - index + 1 or self._vessel_events(first):
                break
            index = group
        tip = np.asarray(self.right.slot['position'])
        deepest = tip.copy()
        h_phys = np.asarray(self.physical(h))
        if np.linalg.norm(tip - h_phys) > .05:
            back = [pose(h_phys.tolist(), self.right.slot['quaternion'])]
            self.charge()
            try:
                _active(self.right, 'Retrace the line to above the cortex with the tip running',
                        [pose(tip.tolist(), self.right.slot['quaternion'])] + back, [0., 0.], self.params, self.counts,
                        max_seconds=25., max_poses=40, entering=False)
            except ValueError as error:
                blocked = blocked or self._access_block(error)
                self.leave('Withdraw the aspirator after the line met the exposure')
        events = self._vessel_events(first)
        entry = {'tiltDeg': row['tiltDeg'], 'azimuthRad': row['azimuthRad'], 'plannedEndS': row['endS'],
                 'tipTableMm': deepest.tolist(), 'accessBlocked': blocked, 'vesselEvents': events}
        self.lines.append(entry)
        if events:
            self.vessel_events.extend(events)
            raise BudgetSpent('vascular-risk')
        return entry

    def run(self, tilts):
        try:
            self.park_assistant()
            rows = self.plan.fan(tilts)
            self.planned_lines = len(rows)
            if not rows:
                self.stop_reason = 'no-admissible-line'
            for row in rows:
                self.run_line(row)
            if self.stop_reason is None:
                self.stop_reason = 'plan-complete'
        except BudgetSpent as spent:
            self.stop_reason = str(spent)
        except ValueError as error:
            self.stop_reason = 'engine-refusal: ' + str(error)[:200]
        try:
            self.leave()
        except ValueError as error:
            self.stop_reason += ' | withdrawal refused: ' + str(error)[:160]
            self.withdrawn = False
        else:
            self.withdrawn = True


# ---------------------------------------------------------------------------
# Privileged evaluation
# ---------------------------------------------------------------------------

def _families(harm):
    out = {}
    for family, row in harm['families'].items():
        if row.get('status') == 'model_estimate':
            out[family] = {k: row[k] for k in ('removedMm3', 'insideTargetMm3', 'outsideTargetMm3', 'injuryLaceratedMm3')}
        else:
            out[family] = {'status': row.get('status'), 'reason': row.get('reason')}
    return out


def snapshot(engine, truth, planned_extent):
    from resectionlab.surgical_functional_mapping import membership_harm
    removed = np.asarray(engine.state['removed'], dtype=np.int64)
    metrics = engine.metrics()
    injury = engine.state.get('injuryV1') or {}
    return {'removed': set(removed.tolist()), 'harm': _families(membership_harm(engine)),
            'bloodLossMm3': float(metrics.get('bloodLossMm3') or 0.), 'tumourOozeMm3': float(metrics.get('tumourOozeMm3') or 0.),
            'activeVesselWounds': metrics.get('activeVesselWounds'), 'severedVesselConnections': metrics.get('severedVesselConnections'),
            'openVesselWoundsByKind': metrics.get('openVesselWoundsByKind'),
            'lacerated': len(injury.get('lacerated', ())), 'elapsedSeconds': float(engine.state['elapsedSeconds']),
            'actions': len(engine.actions)}


def evaluate(engine, truth, planned_extent, before, controller):
    after = snapshot(engine, truth, planned_extent)
    voxel = float(truth.scene.voxel_mm3)
    labels = truth.scene.labels.ravel()
    new = np.fromiter(after['removed'] - before['removed'], dtype=np.int64)
    total = np.fromiter(after['removed'], dtype=np.int64)
    by_region = {}
    for rid, count in (zip(*np.unique(labels[new], return_counts=True)) if len(new) else ()):
        by_region[truth.names[int(rid)]] = float(count) * voxel
    tumour = truth.tumour.ravel(); extent = planned_extent.ravel()
    tumour_total = float(tumour.sum()) * voxel; extent_total = float(extent.sum()) * voxel
    tumour_removed_all = float(tumour[total].sum()) * voxel
    extent_removed_all = float(extent[total].sum()) * voxel
    harm = {}
    for family, row in after['harm'].items():
        if 'removedMm3' in row and 'removedMm3' in before['harm'].get(family, {}):
            harm[family] = {k: row[k] - before['harm'][family][k] for k in row}
        else:
            harm[family] = row
    tips = [np.asarray(line['tipTableMm']) for line in controller.lines]
    surface = controller.plan.surface - controller.plan.e.offset_table
    depth = max([float(surface[2] - t[2]) for t in tips], default=0.)
    reach = max([float(np.linalg.norm(t - surface)) for t in tips], default=0.)
    # Non-target brain between the cortex and the true lesion along the executed axis (geometry, truth).
    a = controller.plan.axis
    brain_before_lesion = 0.
    for s in np.arange(0., 60., .5):
        index = controller.plan.e.index([surface + s * a])[0]
        if not controller.plan.e.inside(index) or truth.tumour[tuple(index)]:
            break
        brain_before_lesion = s
    return {
        'stopReason': controller.stop_reason, 'withdrawn': controller.withdrawn,
        'plannedLines': getattr(controller, 'planned_lines', 0), 'linesWorked': len(controller.lines),
        'actions': after['actions'] - before['actions'],
        'simulatedSeconds': after['elapsedSeconds'] - before['elapsedSeconds'],
        'targetRemovedMm3': float(tumour[new].sum()) * voxel,
        'targetRemovedTotalMm3': tumour_removed_all, 'targetResidualMm3': tumour_total - tumour_removed_all,
        'targetResidualFraction': (tumour_total - tumour_removed_all) / tumour_total,
        'plannedExtentRemovedMm3': float(extent[new].sum()) * voxel,
        'plannedExtentResidualMm3': extent_total - extent_removed_all,
        'plannedExtentResidualFraction': (extent_total - extent_removed_all) / extent_total,
        'nonTargetRemovedMm3': float((~tumour[new]).sum()) * voxel,
        'removedByRegionMm3': by_region,
        'tractMembershipRemovalMm3': harm,
        'vesselCellsRemovedMm3': float(truth.vessel.ravel()[new].sum()) * voxel,
        'vesselEvents': controller.vessel_events,
        'bloodLossMm3': after['bloodLossMm3'] - before['bloodLossMm3'],
        'tumourOozeMm3': after['tumourOozeMm3'] - before['tumourOozeMm3'],
        'activeVesselWounds': after['activeVesselWounds'], 'severedVesselConnections': after['severedVesselConnections'],
        'openVesselWoundsByKind': after['openVesselWoundsByKind'],
        'laceratedCells': after['lacerated'] - before['lacerated'],
        'maxDepthBelowEntryMm': depth, 'maxReachFromEntryMm': reach,
        'corridorBrainBeforeLesionMm': brain_before_lesion,
        'refusalCounts': {k: v for k, v in controller.counts.items() if v},
    }


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def parse_seeds(text):
    a, _, b = text.partition('-')
    return list(range(int(a), int(b or a) + 1))


def common_state(case_cfg, manifest):
    """Load the common state and take the operator's one surface survey (shared by both arms)."""
    from host_rehearsal_actions import hands
    scene, engine = load_common(case_cfg)
    live = episode(engine)
    left, right = hands(live)
    sag_mm = measure_sag(live, right)
    sag_cells = int(round(sag_mm['sagMm'] * DEPTH_SAG_FRACTION / live.scene.spacing[2]))
    return live, sag_mm, sag_cells


def measure_sag(live, hand):
    """Copy of host_staged_operation.observed_sag: median descent of visible cortex 5-10 mm from the entry column."""
    from host_rehearsal_actions import _survey
    from host_resection_plan import PreoperativeAnatomy
    survey = _survey(live, hand, np.array([0., 0., 0.]), opening=True)
    anatomy = PreoperativeAnatomy(live.scene)
    scene = live.scene
    rows = []
    for i, j, k in survey['columns']:
        if k is None or not np.isfinite(anatomy.cerebral_top[i, j]):
            continue
        x, y = scene.affine[0, 3] + i * scene.spacing[0], scene.affine[1, 3] + j * scene.spacing[1]
        radial = math.hypot(x, y)
        if 5. <= radial <= 10.:
            rows.append((scene.affine[2, 3] + k * scene.spacing[2], anatomy.cerebral_top[i, j]))
    if not rows:
        raise ValueError('No visible cortex near the entry to measure surface sag')
    observed = np.array([z for z, _ in rows]); preop = np.array([t for _, t in rows])
    return {'sagMm': float(np.median(preop - observed)), 'columns': len(rows)}


def cmd_select(args):
    manifest = load_manifest()
    case_cfg = manifest['cases'][args.case]
    live, sag_mm, sag_cells = common_state(case_cfg, manifest)
    truth = Truth(live)
    arms = select_arms(live, truth, manifest['approachSelection'], sag_cells)
    arms.update(case=args.case, observedSag=sag_mm, appliedSagCells=sag_cells,
                plannedExtentMm3=float(truth.planned_extent().sum()) * float(truth.scene.voxel_mm3),
                tumourMm3=float(truth.tumour.sum()) * float(truth.scene.voxel_mm3),
                surveyStateId=live.engine.state_id, codeFingerprint=code_fingerprint())
    out = Path(args.output) / args.case; out.mkdir(parents=True, exist_ok=True)
    (out / 'arms.json').write_text(json.dumps(arms, indent=1))
    print(json.dumps({k: v for k, v in arms.items() if k in ('A', 'B', 'entrySeparationMm', 'axisAngleDeg', 'observedSag')},
                     indent=1, default=str))


def cmd_run(args):
    from resectionlab.surgical_operator_env import TruthDistribution
    manifest = load_manifest()
    case_cfg = manifest['cases'][args.case]
    out = Path(args.output) / args.case
    arms = json.loads((out / 'arms.json').read_text())
    arm = arms[args.arm]
    dist_cfg = manifest['truthDistribution']
    live, sag_mm, sag_cells = common_state(case_cfg, manifest)
    if live.engine.state_id != arms['surveyStateId']:
        raise ValueError('The surveyed common state differs from the one the arms were selected on')
    truth = Truth(live)
    planned_extent = truth.planned_extent()
    regions = {r['name']: r['id'] for r in truth.scene.regions}
    distribution = TruthDistribution(lesion_labels=tuple(regions[n] for n in case_cfg['lesionRegions']),
                                     background_label=regions[case_cfg['backgroundRegion']],
                                     lesion_shift=tuple(map(tuple, dist_cfg['lesionShift'])),
                                     tract_shift=tuple(map(tuple, dist_cfg['tractShift'])),
                                     registration_sd_mm=dist_cfg['registrationSdMm'],
                                     registration_max_mm=dist_cfg['registrationMaxMm'])
    common = live.engine.clone()
    before = snapshot(common, truth, planned_extent)
    fingerprint = code_fingerprint()
    for seed in parse_seeds(args.seeds):
        path = out / f'arm-{args.arm}-seed-{seed:03d}.json'
        if path.exists():
            print('skip', path.name, flush=True); continue
        start = perf_counter()
        engine = common.clone()
        run_live = episode(engine)
        sample = distribution.sample(seed)
        estimate = Estimate(truth, sample, sag_cells, run_live.frame)
        try:
            plan = Plan(estimate, arm['entryTableXY'], arm['axisTable'])
        except ValueError as error:
            result = {'stopReason': 'plan-refused: ' + str(error)}
        else:
            controller = Controller(run_live, truth, plan, manifest['budgets'], len(before['removed']))
            controller.run(manifest['approachSelection']['controller']['tiltRingsDeg'])
            result = evaluate(engine, truth, planned_extent, before, controller)
            result['plan'] = plan.summary()
            result['actionList'] = engine.actions[len(common.actions):]
            result['finalStateId'] = engine.state_id
        result.update(case=args.case, arm=args.arm, armName=arm['name'], seed=seed, truthSample=sample,
                      wallSeconds=perf_counter() - start, commonStateId=arms['surveyStateId'],
                      codeFingerprint=fingerprint, observationContract='operator estimate and navigation only; '
                      'evaluation fields are privileged and computed after the arm ended')
        path.write_text(json.dumps(result, indent=1, default=float))
        print(json.dumps({k: result.get(k) for k in ('arm', 'seed', 'stopReason', 'actions', 'simulatedSeconds',
                                                      'targetRemovedMm3', 'nonTargetRemovedMm3', 'wallSeconds')},
                         default=float), flush=True)


def _q(values):
    v = np.asarray([x for x in values if x is not None], dtype=float)
    if not len(v):
        return None
    return {'median': float(np.median(v)), 'q1': float(np.percentile(v, 25)), 'q3': float(np.percentile(v, 75)),
            'min': float(v.min()), 'max': float(v.max()), 'n': int(len(v))}


OUTCOMES = ('targetRemovedMm3', 'targetResidualMm3', 'plannedExtentRemovedMm3', 'plannedExtentResidualMm3',
            'nonTargetRemovedMm3', 'vesselCellsRemovedMm3', 'bloodLossMm3', 'tumourOozeMm3', 'laceratedCells',
            'maxDepthBelowEntryMm', 'maxReachFromEntryMm', 'corridorBrainBeforeLesionMm', 'simulatedSeconds',
            'actions', 'linesWorked', 'wallSeconds')


def flatten(row):
    flat = {k: row.get(k) for k in OUTCOMES}
    for region in ('Cerebral cortex', 'Cerebral white matter', 'Deep gray matter'):
        flat['removed ' + region] = row.get('removedByRegionMm3', {}).get(region, 0.)
    flat['removed tract-owner cells'] = sum(v for k, v in row.get('removedByRegionMm3', {}).items() if k.endswith('(tract)'))
    for family, value in row.get('tractMembershipRemovalMm3', {}).items():
        if 'insideTargetMm3' in value:
            flat[f'{family} inside lesion'] = value['insideTargetMm3']
            flat[f'{family} outside lesion'] = value['outsideTargetMm3']
    flat['vessel events'] = len(row.get('vesselEvents') or ())
    flat['lines blocked by exposure or tool contact'] = sum(v for k, v in (row.get('refusalCounts') or {}).items()
                                                           if k.startswith('access '))
    return flat


def cmd_summarize(args):
    out = Path(args.output)
    summary = {}
    for case_dir in sorted(p for p in out.iterdir() if p.is_dir() and (p / 'arms.json').exists()):
        rows = [json.loads(p.read_text()) for p in sorted(case_dir.glob('arm-*-seed-*.json'))]
        groups = {}
        for row in rows:
            key = row['arm'] + ('-control' if row['seed'] > 8 else '')
            groups.setdefault(key, []).append(row)
        case = {'arms': json.loads((case_dir / 'arms.json').read_text()), 'groups': {}}
        for key, members in sorted(groups.items()):
            flats = [flatten(r) for r in members]
            names = sorted({k for f in flats for k in f})
            case['groups'][key] = {
                'seeds': [r['seed'] for r in members],
                'stopReasons': sorted({r['stopReason'] for r in members}),
                'outcomes': {n: _q([f.get(n) for f in flats]) for n in names}}
        # Paired differences B - A by seed, and the negative control spread (A seeds 9-16 minus A seeds 1-8).
        by = {(r['arm'], r['seed']): flatten(r) for r in rows}
        paired = {}
        seeds = sorted({s for a, s in by if a == 'A' and s <= 8} & {s for a, s in by if a == 'B'})
        if seeds:
            names = sorted(by[('A', seeds[0])])
            paired = {n: _q([(by[('B', s)].get(n) or 0.) - (by[('A', s)].get(n) or 0.) for s in seeds]) for n in names}
        case['pairedDifferenceBminusA'] = paired
        controls = {}
        for arm in ('A', 'B'):
            control = sorted(s for a, s in by if a == arm and s > 8)
            ref = sorted(s for a, s in by if a == arm and s <= 8)
            if not control or not ref:
                continue
            names = sorted(by[(arm, ref[0])])
            controls[arm] = {
                n: {'medianDifference': float(np.median([by[(arm, s)].get(n) or 0. for s in control])
                                              - np.median([by[(arm, s)].get(n) or 0. for s in ref])),
                    'pairedLikeDifference': _q([(by[(arm, c)].get(n) or 0.) - (by[(arm, r)].get(n) or 0.)
                                                for c, r in zip(control, ref)])}
                for n in names}
        if controls:
            case['negativeControlByArm'] = controls
            names = sorted({n for rows_ in controls.values() for n in rows_})
            case['negativeControl'] = {}
            for n in names:
                rows_ = [c[n] for c in controls.values() if n in c]
                # Conservative reading of the frozen rule: the larger of the shift in medians between disjoint
                # seed sets and the interquartile bound of their seed-by-seed differences, over both arms.
                spread = max(max(abs(r['medianDifference']),
                                 *([abs(r['pairedLikeDifference']['q1']), abs(r['pairedLikeDifference']['q3'])]
                                   if r['pairedLikeDifference'] else [0.])) for r in rows_)
                lows = [r['pairedLikeDifference']['min'] for r in rows_ if r['pairedLikeDifference']]
                highs = [r['pairedLikeDifference']['max'] for r in rows_ if r['pairedLikeDifference']]
                paired = case['pairedDifferenceBminusA'].get(n)
                case['negativeControl'][n] = {
                    'spread': spread, 'pairedLikeRange': [min(lows), max(highs)] if lows else None,
                    'exceedsChance': None if paired is None else bool(abs(paired['median']) > spread)}
        summary[case_dir.name] = case
    (out / 'summary.json').write_text(json.dumps(summary, indent=1))
    (out / 'summary.md').write_text(render(summary))
    print(json.dumps({c: {g: {n: v for n, v in grp['outcomes'].items() if n in ('targetRemovedMm3', 'nonTargetRemovedMm3')}
                          for g, grp in s['groups'].items()} for c, s in summary.items()}, indent=1))


# Outcomes shown in the tables; "worst" is the minimum for resection and the maximum for every harm.
TABLE = (('targetRemovedMm3', 'Tumour removed this arm, mm3', 'min'),
         ('targetResidualMm3', 'Whole-tumour residual, mm3', 'max'),
         ('plannedExtentResidualMm3', 'Planned-extent residual, mm3', 'max'),
         ('nonTargetRemovedMm3', 'Non-target removed, mm3', 'max'),
         ('removed Cerebral cortex', '  cortex, mm3', 'max'),
         ('removed Cerebral white matter', '  white matter, mm3', 'max'),
         ('removed tract-owner cells', '  tract-owner cells, mm3', 'max'),
         ('language inside lesion', 'Language-family tract membership inside lesion, mm3', 'max'),
         ('language outside lesion', 'Language-family tract membership outside lesion, mm3', 'max'),
         ('motor inside lesion', 'Motor-family inside lesion, mm3', 'max'),
         ('motor outside lesion', 'Motor-family outside lesion, mm3', 'max'),
         ('unclassified inside lesion', 'Unclassified-tract inside lesion, mm3', 'max'),
         ('unclassified outside lesion', 'Unclassified-tract outside lesion, mm3', 'max'),
         ('vesselCellsRemovedMm3', 'Vessel cells removed, mm3', 'max'),
         ('vessel events', 'Vessel wall events', 'max'),
         ('lines blocked by exposure or tool contact', 'Lines stopped by the exposure or tool contact', 'max'),
         ('linesWorked', 'Lines worked', 'min'),
         ('bloodLossMm3', 'Modelled blood loss, mm3', 'max'),
         ('laceratedCells', 'Lacerated (injury) cells', 'max'),
         ('corridorBrainBeforeLesionMm', 'Brain before lesion on axis, mm', 'max'),
         ('maxDepthBelowEntryMm', 'Deepest tip below entry, mm', 'max'),
         ('simulatedSeconds', 'Simulated time, s', 'max'),
         ('actions', 'Engine actions', 'max'),
         ('wallSeconds', 'Engine wall time, s', 'max'))


def _cell(q, worst):
    if q is None:
        return 'n/a'
    return f"{q['median']:,.1f} [{q['q1']:,.1f}–{q['q3']:,.1f}] {q[worst]:,.1f}"


def render(summary):
    lines = []
    for case, data in summary.items():
        groups = list(data['groups'])
        lines += [f'## {case}', '', 'median [IQR] worst', '',
                  '| Outcome | ' + ' | '.join(groups) + ' | B − A paired median [IQR] | chance spread (control range); * exceeds |',
                  '| --- | ' + ' | '.join('---:' for _ in groups) + ' | ---: | ---: |']
        for key, label, worst in TABLE:
            row = [_cell(data['groups'][g]['outcomes'].get(key), worst) for g in groups]
            paired = data.get('pairedDifferenceBminusA', {}).get(key)
            control = data.get('negativeControl', {}).get(key)
            spread = 'n/a' if control is None or control['pairedLikeRange'] is None else \
                f"±{control['spread']:,.1f} ({control['pairedLikeRange'][0]:+,.1f} to {control['pairedLikeRange'][1]:+,.1f})" + \
                (' *' if control['exceedsChance'] else '')
            pq = 'n/a' if paired is None else f"{paired['median']:+,.1f} [{paired['q1']:+,.1f} to {paired['q3']:+,.1f}]"
            lines.append(f'| {label} | ' + ' | '.join(row) + f' | {pq} | {spread} |')
        lines.append('')
        for g in groups:
            lines.append(f"- {g} stop reasons: {', '.join(data['groups'][g]['stopReasons'])}")
        lines.append('')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    select = sub.add_parser('select'); select.add_argument('case'); select.add_argument('--output', required=True)
    run = sub.add_parser('run'); run.add_argument('case'); run.add_argument('--arm', choices=('A', 'B'), required=True)
    run.add_argument('--seeds', required=True); run.add_argument('--output', required=True)
    summarize = sub.add_parser('summarize'); summarize.add_argument('--output', required=True)
    args = parser.parse_args()
    {'select': cmd_select, 'run': cmd_run, 'summarize': cmd_summarize}[args.command](args)


if __name__ == '__main__':
    main()
