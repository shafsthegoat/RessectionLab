#!/usr/bin/env python3
"""Compare two declared post-exposure approaches to one target under sampled hidden truth.

  compare_approaches_under_uncertainty.py select CASE --output DIR [--manifest PATH]
  compare_approaches_under_uncertainty.py run CASE --arm A|B --seeds 1-8 --output DIR [--manifest PATH]
  compare_approaches_under_uncertainty.py summarize --output DIR [--manifest PATH]

Protocols supported:
- ``approach-comparison-uncertainty-v1.json`` (default): shared common state,
  legacy physics, one shared opening with two corridors selected on nominal estimate.
- ``approach-comparison-uncertainty-v2.json``: separate per-arm prepared-exposure
  start packages and axes, matched effective declarations and configuration digest,
  missing tracts reported as UNKNOWN (never zero), and v2 engine-accounting outcomes
  split into separate hidden-truth/engine-ledger and operator-observable tables.

Truth and estimate. The engine runs on the case as built (the truth). Each
seeded sample of the declared ``TruthDistribution`` (``surgical_operator_env``,
assumed-research, reused unchanged) defines what the controller believes: its
lesion (and tract, when present) estimates are the true memberships displaced by
the sampled whole-cell shifts along the working grid's outward axis, and its
navigation is offset by the sampled rigid registration error, so every commanded
position is the planned image position minus that offset. Vessel estimates are
used as segmented (their error is UNKNOWN, not modelled). The controller never
reads removal ledgers, tract or lesion truth, or the hidden bleeding ledger;
``evaluate`` reads them afterwards.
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
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

MANIFEST = ROOT / 'manifests/experiments/approach-comparison-uncertainty-v1.json'
INTEGRATED_CONFIGURATION = ROOT / 'desktop/src/integrated-configuration.json'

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
SHAFT_CLEARANCE_MARGIN_MM = .25
COLLISION_PARTIALS = ('TOOL_COLLISION',)
# Partial outcomes where the instrument meets the exposure or the other hand: the line ends there and is recorded.
ACCESS_PARTIALS = ('OPERATIVE_DEEP_INSTRUMENT_ON_CRANIAL_LAYER', 'TOOL_COLLISION', 'SHAFT_COLLISION',
                   'RETAINED_TISSUE_COLLISION')
ACCESS_STOP_PARTIALS = ('OPERATIVE_DEEP_INSTRUMENT_ON_CRANIAL_LAYER', 'TOOL_COLLISION', 'SHAFT_COLLISION',
                        'POST_DEFORMATION_SHAFT_COLLISION', 'OPERATIVE_BONE_REST_TOOL_COLLISION',
                        'OPERATIVE_PLACED_OBJECT_COLLISION')
_CRANIAL_LAYER_ROLES = frozenset(('skin', 'subcutaneous', 'extracranial', 'bone', 'dura',
                                  'skull', 'cortical_bone', 'cancellous_bone'))
ASSISTANT_FAR_MM = (0., -260., 140.)


def load_manifest(path=MANIFEST):
    return json.loads(Path(path).read_text())


def _is_v2_manifest(manifest):
    return 'arms' in manifest and 'cases' not in manifest


def _resolve_case_key(manifest, requested):
    if not _is_v2_manifest(manifest):
        return requested
    case_id = manifest['case']['id']
    if requested in (case_id, case_id.split()[-1]):
        return requested
    raise ValueError(f'Unknown case {requested!r} for manifest {manifest.get("id")}')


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
    """Pre-operative mask shifted along -k by ``cells`` (handling negative bulge as upward +k shift)."""
    if not cells:
        return np.array(mask, copy=True)
    return _shift(mask, -int(cells), 2)


# ---------------------------------------------------------------------------
# Case loading
# ---------------------------------------------------------------------------

def effective_model_declarations(engine):
    """Read effective declarations from engine state owners (returns None keys for unconfigured optional modules)."""
    from resectionlab import surgical_cusa_inactive_contact as passive, surgical_embedded_vessels as vessels
    from resectionlab import surgical_fluid_hydrostatic as fluid, surgical_membranes as membranes
    from resectionlab import surgical_removal_field as removal, surgical_tissue_mechanics_v4 as hex8
    from resectionlab import surgical_world_clock as world

    state = engine.state
    clock = state.get(world.FIELD)
    rem = removal.state(engine)
    tm = state.get(hex8.FIELD)
    mem = state.get(membranes.FIELD)
    ves = state.get(vessels.FIELD)
    return {
        'patientPosition': copy.deepcopy(state.get('patientPosition')),
        'stepping': ({'steppingRevision': clock['revision'], 'worldClockHz': clock['rateHz']}
                     if clock is not None else None),
        'removalField': copy.deepcopy(rem['declaration']) if rem is not None else None,
        'fluidLawRevision': fluid.descriptor(engine)['revision'] if fluid.FIELD in state else None,
        'tissueMechanics': copy.deepcopy(tm['declaration']) if tm is not None else None,
        'cusaPassiveContactRevision': state.get(passive.FIELD),
        'embeddedVessels': copy.deepcopy(ves['declaration']) if ves is not None else None,
        'membranes': copy.deepcopy(mem['declaration']) if mem is not None else None,
    }


def model_law_signature(declarations, *, notes=None):
    """Physical-model law signature from effectiveDeclarations, stripping site-specific spatial coordinates."""
    tm = dict(declarations['tissueMechanics']) if declarations.get('tissueMechanics') else None
    if tm is not None:
        tm.pop('centerRasMm', None)
    mem = copy.deepcopy(declarations['membranes']) if declarations.get('membranes') else None
    if mem is not None and isinstance(mem.get('arachnoid'), dict):
        mem['arachnoid'].pop('centerRasMm', None)
    ves = copy.deepcopy(declarations['embeddedVessels']) if declarations.get('embeddedVessels') else None
    if ves is not None:
        ves.pop('paths', None)
    else:
        # When embeddedVessels is absent because no lumen path had a movable node inside the column,
        # the rule itself is still the same if the receipt records status == 'not-applicable'.
        note_map = {n.get('item'): n for n in (notes or ()) if isinstance(n, dict)}
        if note_map.get('embeddedVessels', {}).get('status') == 'not-applicable':
            ves = {'status': 'not-applicable-at-column'}
    pos = copy.deepcopy(declarations['patientPosition']) if declarations.get('patientPosition') else None
    if pos is not None:
        for k in ('preset', 'bodyTiltDeg', 'headRotationRasDeg', 'heightEstimateSource'):
            pos.pop(k, None)
    return {
        'stepping': declarations.get('stepping'),
        'removalField': declarations.get('removalField'),
        'fluidLawRevision': declarations.get('fluidLawRevision'),
        'tissueMechanics': tm,
        'cusaPassiveContactRevision': declarations.get('cusaPassiveContactRevision'),
        'membranes': mem,
        'embeddedVesselsLaw': (ves if ves and ('revision' in ves or ves.get('status') == 'not-applicable-at-column')
                               else None),
        'patientPositionModel': pos,
    }


def verify_matched_arms(arm_a_info, arm_b_info, *, expected_config_digest=None):
    """Refuse to pair arms whose configuration digest or effective physical-model declarations differ."""
    da, db = arm_a_info.get('configurationDigest'), arm_b_info.get('configurationDigest')
    if da != db:
        raise ValueError(f'Arm configurationDigest mismatch: A={da} vs B={db}')
    if expected_config_digest is not None and da is not None and da != expected_config_digest:
        raise ValueError(f'Arm configurationDigest {da} differs from {expected_config_digest}')
    sig_a = model_law_signature(arm_a_info['effectiveDeclarations'], notes=arm_a_info.get('notes'))
    sig_b = model_law_signature(arm_b_info['effectiveDeclarations'], notes=arm_b_info.get('notes'))
    na = {'status': 'not-applicable-at-column'}
    va, vb = sig_a.get('embeddedVesselsLaw'), sig_b.get('embeddedVesselsLaw')
    if (va == na and isinstance(vb, dict) and 'revision' in vb) or (
        vb == na and isinstance(va, dict) and 'revision' in va
    ):
        sig_a['embeddedVesselsLaw'] = sig_b['embeddedVesselsLaw'] = 'embeddedVessels-matched'
    diffs = [k for k in sorted(set(sig_a) | set(sig_b)) if sig_a.get(k) != sig_b.get(k)]
    if diffs:
        details = ', '.join(f'{k}: A={sig_a.get(k)!r} vs B={sig_b.get(k)!r}' for k in diffs)
        raise ValueError(f'Arm effective declarations differ ({details})')


def _replay_with_modulus_scale(scene, record, modulus_scale):
    """Replay a start package from intact start with ``modulusScale`` set on tissueMechanics."""
    from resectionlab.surgical_engine import SurgicalEngine
    engine = SurgicalEngine(scene)
    found_tm = False
    for index, action in enumerate(record['actions'], 1):
        step_action = copy.deepcopy(action)
        if step_action.get('operation') == 'configure' and 'tissueMechanics' in step_action:
            tm = dict(step_action['tissueMechanics'])
            tm['modulusScale'] = float(modulus_scale)
            step_action['tissueMechanics'] = tm
            found_tm = True
        outcome = engine.step(step_action)
        if outcome['status'] != 'accepted':
            raise ValueError(f'Modulus-scale replay refused at action {index}: {outcome.get("reason")}')
    if not found_tm:
        raise ValueError('No tissueMechanics configure action found in package history')
    return engine


def load_arm_package(package_cfg, *, modulus_scale=None):
    """Load an arm start package, verify sceneId/stateId/position, and read effective declarations."""
    from engine_segment_bench import expected_ids, load_package, start_from_checkpoint
    if isinstance(package_cfg, dict):
        package = ROOT / package_cfg['path']
        exp_scene, exp_state, exp_pos = package_cfg['sceneId'], package_cfg['stateId'], package_cfg['position']
    else:
        raise ValueError('Arm package specification must be a dict with path, sceneId, stateId, position')
    scene, record, _ = load_package(package)
    if scene.identity != exp_scene:
        raise ValueError(f'REFUSED: package sceneId {scene.identity} differs from manifest {exp_scene} ({package})')
    rec_state = record.get('stateId')
    rec_pos = len(record.get('actions', ()))
    if modulus_scale is None and (rec_state != exp_state or rec_pos != exp_pos):
        raise ValueError(
            f'REFUSED: package on disk {package} has pos={rec_pos}, stateId={rec_state}, '
            f'which does not match manifest pos={exp_pos}, stateId={exp_state}')
    if modulus_scale is not None:
        engine = _replay_with_modulus_scale(scene, record, modulus_scale)
    else:
        engine, position = start_from_checkpoint(scene, record, package, expected_ids(package, record))
        if position != exp_pos or engine.state_id != exp_state:
            raise ValueError(
                f'REFUSED: loaded package {package} has pos={position}, stateId={engine.state_id}, '
                f'which does not match manifest pos={exp_pos}, stateId={exp_state}')
    prep_path = package.with_name('prepared-start.json')
    prep = json.loads(prep_path.read_text()) if prep_path.is_file() else {}
    if prep and modulus_scale is None:
        if prep.get('sceneId') != exp_scene or prep.get('stateId') != exp_state or prep.get('position') != exp_pos:
            raise ValueError('prepared-start.json receipt does not match frozen package identity')
    reg_path = package.with_name('registered-site.json')
    reg = json.loads(reg_path.read_text()) if reg_path.is_file() else {}
    return scene, engine, {
        'package': str(package.relative_to(ROOT)) if package.is_relative_to(ROOT) else str(package),
        'sceneId': scene.identity,
        'stateId': engine.state_id,
        'position': len(engine.actions),
        'modulusScale': float(modulus_scale) if modulus_scale is not None else 1.0,
        'configurationDigest': prep.get('configurationDigest'),
        'effectiveDeclarations': effective_model_declarations(engine),
        'notes': prep.get('notes'),
        'registeredSite': reg,
    }


def load_common(case_cfg):
    """The engine at the case's saved common state, in the desktop episode interface (table frame)."""
    from engine_segment_bench import expected_ids, load_package, start_from_checkpoint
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
            if not runs:
                continue
            mask = np.zeros(labels.size, dtype=bool); mask[cells_from_runs(runs)] = True
            self.tracts[name] = mask.reshape(labels.shape)
        self.has_tracts = bool(self.tracts)
        self.prepared_removed = frozenset()
        if 'preparedExposureV1' in scene.properties:
            from resectionlab.surgical_operative_exposure import prepared_removed_cells
            self.prepared_removed = prepared_removed_cells(scene)
        from host_resection_plan import PreoperativeAnatomy
        self.cerebral = PreoperativeAnatomy(scene).cerebral

    def planned_extent(self):
        """The nominal planned extent in pre-operative cells: lesion beyond tract band (when present) and vessel clearance."""
        if not self.has_tracts:
            return self.tumour & ~self.vessel
        envelope = ndimage.binary_fill_holes(self.tumour)
        outside = np.zeros(self.tumour.shape, dtype=bool)
        for mask in self.tracts.values():
            outside |= mask & ~envelope
        sp = self.scene.spacing
        return self.tumour & (_edt(~outside, sp) > STOP_BAND_MM) & ~self.vessel


class Estimate:
    """What the controller believes for one truth sample: shifted lesion (and tract, when present) estimates, registration offset."""

    def __init__(self, truth, sample, sag_cells, frame):
        self.truth = truth
        self.sample = sample
        axis = 2  # The working grid's outward axis (TruthDistribution.axis).
        tumour = _shift(truth.tumour, -sample['lesionShiftCells'], axis) & truth.cerebral
        tract = np.zeros_like(tumour)
        if getattr(truth, 'has_tracts', bool(truth.tracts)):
            tract_shift = int(sample.get('tractShiftCells') or 0)
            for mask in truth.tracts.values():
                tract |= _shift(mask, -tract_shift, axis)
        envelope = ndimage.binary_fill_holes(tumour)
        outside = tract & ~envelope
        sp = truth.scene.spacing
        if getattr(truth, 'has_tracts', bool(truth.tracts)):
            self.tract_gap = _edt(~sag(outside, sag_cells), sp)
            self.extent_preop = tumour & (_edt(~outside, sp) > STOP_BAND_MM) & ~truth.vessel
        else:
            self.tract_gap = np.full(tumour.shape, np.inf)
            self.extent_preop = tumour & ~truth.vessel
        self.sag_cells = sag_cells
        self.tumour = sag(tumour, sag_cells)
        self.extent = sag(self.extent_preop, sag_cells)
        self.tract_outside = sag(outside, sag_cells)
        vessel = sag(truth.vessel, sag_cells)
        self.vessel_gap = _edt(~vessel, sp)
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

    def fan(self, tilts, *, line_check=None):
        """Lines in rings of increasing tilt about the plan axis (core first, then outward)."""
        a = self.axis
        u = np.cross(a, [1., 0., 0.]) if abs(a[0]) < .9 else np.cross(a, [0., 1., 0.])
        u /= np.linalg.norm(u); v = np.cross(a, u)
        rows = []
        total = 0
        for tilt_deg in tilts:
            tilt = math.radians(tilt_deg)
            count = 1 if tilt == 0. else max(4, int(round(2 * math.pi * math.sin(tilt) / AZIMUTH_SPACING_RAD)))
            for n in range(count):
                total += 1
                phi = 2 * math.pi * n / count
                d = math.cos(tilt) * a + math.sin(tilt) * (math.cos(phi) * u + math.sin(phi) * v)
                row = self.line(d)
                if row is not None:
                    row.update(tiltDeg=float(tilt_deg), azimuthRad=float(phi))
                    if line_check is None or line_check(row):
                        rows.append(row)
        self.last_fan_total = total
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


def _access_layer_info(scene):
    """Region IDs, names and exposure body cells that must stay untouched by the operator."""
    roles = {row['name']: row.get('role')
             for row in scene.properties.get('hostRehearsalV1', {}).get('layers', ())}
    layer_ids, layer_names = set(), set()
    for r in scene.regions:
        name = r['name']
        role = roles.get(name)
        lower = name.lower()
        if (r['material'] in ('bone', 'membrane')
                or role in _CRANIAL_LAYER_ROLES
                or any(tok in lower for tok in ('scalp', 'galea', 'subcutaneous', 'dura', 'skull', 'diploe', 'other head'))):
            layer_ids.add(int(r['id']))
            layer_names.add(name)
    exposure_cells = set()
    bodies = scene.properties.get('operativeExposureV1', {}).get('bodies', {})
    for body in bodies.values():
        exposure_cells.update(int(c) for c in body.get('cells', ()))
    return frozenset(layer_ids), frozenset(layer_names), frozenset(exposure_cells)


def _chunked_waypoints(start_pos, waypoints, *, max_seg_mm=180.):
    """Split waypoint segments below the engine's 250 mm per-segment limit."""
    from glioma_walkthrough_actions import pose
    path = []
    prev_p = np.asarray(start_pos, dtype=float)
    for pt, q in waypoints:
        pt_arr = np.asarray(pt, dtype=float)
        dist = float(np.linalg.norm(pt_arr - prev_p))
        chunks = max(1, math.ceil(dist / max_seg_mm))
        for k in range(1, chunks + 1):
            p = (prev_p + (pt_arr - prev_p) * (k / chunks)).tolist()
            path.append(pose(p, q))
        prev_p = pt_arr
    return path


def _exterior_z(scene, frame, upper_z, *, default_z=60.):
    z = max(float(default_z), float(upper_z) + 3.)
    ext_cfg = scene.properties.get('operativeExposureV1', {}).get('exterior')
    if ext_cfg is not None:
        from resectionlab import surgical_exterior
        pt_ras, n_ras = surgical_exterior.plane(scene)
        pt_tab = np.asarray(frame.point(pt_ras), dtype=float)
        n_tab = np.asarray(frame.vector(n_ras), dtype=float)
        if n_tab[2] > 1e-6:
            z = max(z, float(pt_tab[2] + 15. / n_tab[2]))
    return z


class EngineShaftAdmissibility:
    """Engine-governed fan-line admissibility for prepared-exposure arms.

    Uses the engine's own tool assembly capsules, occupancy (including moved
    exposure bodies), ``touched_many``, ``bone_rest`` / ``retaining-stay``
    checks and ``preview`` so the guards decide whether the straight shaft from
    entry/pivot to ``end`` clears exposure bodies and uncut scalp, bone and
    dura by the shaft radius plus the protocol margin.
    """

    def __init__(self, live, *, margin_mm=SHAFT_CLEARANCE_MARGIN_MM):
        from glioma_walkthrough_actions import DOWN, pose
        from host_rehearsal_actions import _aspirator_settings, hands
        self.margin_mm = float(margin_mm)
        self.capsule_slack_mm = float(np.linalg.norm(live.scene.spacing)) / 2. + self.margin_mm
        self.access_ids, self.access_names, self.exposure_cells = _access_layer_info(live.scene)

        probe_engine = live.engine.clone()
        probe = episode(probe_engine)
        left, right = hands(probe)
        upper_corner = probe_engine.scene.points([probe_engine.scene.labels.size - 1])[0]
        self.upper_z = float(probe.frame.point(upper_corner)[2])
        self.ext_z = _exterior_z(probe_engine.scene, probe.frame, self.upper_z)
        self.params = _aspirator_settings(probe, 1.)

        # Park the idle left hand clear of the sweep.
        ltip = np.asarray(left.slot['position'], dtype=float)
        far = list(ASSISTANT_FAR_MM)
        if np.linalg.norm(ltip - far) > .1:
            waypoints = [
                ([ltip[0], ltip[1], max(ltip[2], 140., self.ext_z)], left.slot['quaternion']),
                ([ltip[0], -260., max(140., self.ext_z)], DOWN),
                (far, DOWN),
            ]
            left.action('Park left hand for admissibility probe', 'withdraw', 1.5,
                        path=_chunked_waypoints(ltip, waypoints))

        # Ensure right hand is uninserted CUSA at a valid exterior parking pose.
        rtip = np.asarray(right.slot['position'], dtype=float)
        if right.slot['inserted'] or right.slot['active']:
            if probe.view['slots']['right']['active']:
                right.action('Deactivate CUSA for admissibility probe', 'deactivate')
            r_axis = Rotation.from_quat(right.slot['quaternion']).apply([0., 0., 1.])
            if abs(r_axis[2]) > .1:
                ext_now = (rtip + ((self.ext_z - rtip[2]) / r_axis[2]) * r_axis).tolist()
            else:
                ext_now = [rtip[0], rtip[1], self.ext_z]
            park_z = max(float(right.parking[2]), self.ext_z)
            park_pos = [float(right.parking[0]), float(right.parking[1]), park_z]
            waypoints = [(ext_now, right.slot['quaternion']), (park_pos, DOWN)]
            right.action('Withdraw right hand for admissibility probe', 'withdraw', 1.,
                         path=_chunked_waypoints(rtip, waypoints), allowed_partial=ACCESS_PARTIALS)
        if right.slot['instrument'] != 'cusa':
            probe.step('Select cusa for admissibility probe',
                       {'slot': 'right', 'operation': 'exchange', 'duration': .1, 'instrument': 'cusa'})

        self.probe_engine = probe_engine
        self.probe = probe
        self.parked_tab = list(right.slot['position'])
        self.parked_quat = list(right.slot['quaternion'])
        self.frame = probe.frame
        self._tool = probe_engine.tools['cusa']
        slot = probe_engine.state['slots']['right']
        self._sweep_params = (probe_engine._sweep_parameters('right', slot) if probe_engine._operative
                              else probe_engine.parameters(slot))

    def _event_touches_access(self, events):
        for event in events or ():
            kind = event.get('kind')
            if kind in ('contusion', 'laceration', 'plunge', 'avulsion', 'protected_structure_injury',
                        'protected_clearance'):
                regions = set(event.get('regions') or ())
                if not regions or regions & self.access_names:
                    return True
        return False

    def _swept_capsules_ras(self, ext_ras, h_ras, end_ras, q_ras):
        from resectionlab.surgical_motion import envelopes
        local_segs = envelopes(self._tool, self._sweep_params, np.zeros(3), [0., 0., 0., 1.])
        axial = all(np.allclose(a[:2], 0., atol=1e-9) and np.allclose(b[:2], 0., atol=1e-9)
                    for a, b, _, _ in local_segs)
        d_ras = Rotation.from_quat(q_ras).apply([0., 0., 1.])
        if axial:
            capsules = []
            for a, b, radius, part in local_segs:
                z0, z1 = min(float(a[2]), float(b[2])), max(float(a[2]), float(b[2]))
                capsules.append((ext_ras + z0 * d_ras, end_ras + z1 * d_ras, float(radius), part))
            return capsules
        length = float(np.linalg.norm(end_ras - ext_ras))
        count = max(2, math.ceil(length / 2.))
        capsules = []
        for t in np.linspace(0., 1., count):
            p = (1. - t) * ext_ras + t * end_ras
            capsules.extend(envelopes(self._tool, self._sweep_params, p, q_ras))
        return capsules

    def admissible(self, ext_tab, h_tab, end_tab, d_tab):
        from glioma_walkthrough_actions import pose
        from host_resection_plan import tool_quaternion
        from resectionlab import surgical_injury as injury, surgical_operative_exposure as exposure
        from resectionlab.surgical_motion import pair_conflict

        q_tab = tool_quaternion(d_tab)
        ext_ras = np.asarray(self.frame.ras_point(ext_tab), dtype=float)
        h_ras = np.asarray(self.frame.ras_point(h_tab), dtype=float)
        end_ras = np.asarray(self.frame.ras_point(end_tab), dtype=float)
        q_ras = self.frame.ras_quaternion(q_tab)

        # 1. Engine occupancy + exposure bodies + boneRest/stays check at shaft radius + margin.
        capsules = self._swept_capsules_ras(ext_ras, h_ras, end_ras, q_ras)
        labels = self.probe_engine.scene.labels.ravel()
        queries = tuple((a, b, r + self.margin_mm) for a, b, r, _ in capsules)
        for start in range(0, len(queries), 64):
            batch = queries[start:start + 64]
            for cells in self.probe_engine.touched_many(batch):
                for c in cells:
                    ci = int(c)
                    if ci in self.exposure_cells or int(labels[ci]) in self.access_ids:
                        return False

        inflated = [(a, b, r + self.capsule_slack_mm, part) for a, b, r, part in capsules]
        if hasattr(self.probe_engine, '_bone_rest') and pair_conflict(inflated, self.probe_engine._bone_rest):
            return False
        exp_state = self.probe_engine.state.get('operativeExposureV1') or {}
        for obj in exp_state.get('objects', ()):
            if obj.get('status') != 'retrieved':
                obstacles = exposure.object_envelopes(self.probe_engine, obj)
                if pair_conflict(inflated, obstacles):
                    return False
        if getattr(self.probe_engine, '_protected_ids', None):
            positions = self.probe_engine._positions()
            for a, b, r, _ in inflated:
                if len(self.probe_engine.protection.capsule_hits(a, b, r, positions=positions)):
                    return False

        # 2. Engine's own preview check of the pose and sweep so the guards decide.
        place_action = {
            'slot': 'right',
            'operation': 'place',
            'duration': .01,
            'path': ([pose(self.parked_tab, self.parked_quat)]
                     + _chunked_waypoints(self.parked_tab, [(ext_tab, q_tab)])),
            'parameters': self.params,
        }
        cand_engine = self.probe_engine.fork()
        cand = episode(cand_engine)
        try:
            res_place = cand.step('Place probe CUSA', place_action)
        except ValueError:
            return False
        if res_place['status'] != 'accepted' or self._event_touches_access(res_place.get('events')):
            return False
        base_nontarget = float(cand_engine.metrics().get('nonTargetRemovedMm3') or 0.)

        if injury.converting(cand_engine):
            move_action = {'slot': 'right', 'operation': 'move', 'duration': .05,
                           'path': _chunked_waypoints(ext_tab, [(h_tab, q_tab), (end_tab, q_tab)])}
            res_move = cand.command('preview', action=move_action)
            removed_access = any(
                int(c) in self.exposure_cells or int(labels[int(c)]) in self.access_ids
                for c in (res_move.get('deltas') or {}).get('removedCells', ())
            )
            if (res_move['status'] != 'accepted'
                    or self._event_touches_access(res_move.get('events'))
                    or removed_access):
                return False
        else:
            move_h = {'slot': 'right', 'operation': 'move', 'duration': .05,
                      'path': _chunked_waypoints(ext_tab, [(h_tab, q_tab)])}
            res_h = cand.command('preview', action=move_h)
            if (res_h['status'] != 'accepted'
                    or self._event_touches_access(res_h.get('events'))
                    or float((res_h.get('metrics') or {}).get('nonTargetRemovedMm3') or 0.) > base_nontarget + 1e-12):
                return False

        return True


def _dural_opening_columns(scene):
    """Set of flat (i * shape[1] + j) column indices of the dural opening when preparedExposureV1 is present."""
    if 'preparedExposureV1' not in scene.properties:
        return None
    from resectionlab.surgical_operative_exposure import expand_runs
    dural = scene.properties['preparedExposureV1']['duralOpening']
    return set(expand_runs(dural['columnRuns'], max_index=scene.shape[0] * scene.shape[1], label='duralOpening.column'))


STRAIGHT_TOOL_REACH_DESCRIPTION = (
    'Sampled CUSA reach with clearance: lesion-estimate volume near sampled tip sites with a straight '
    'CUSA path at a tested angle, checking modeled vessel and rigid-tissue clearance along the shaft and '
    'handpiece and, when provided, passage through the prepared dural window.'
)
PLAN_AXIS_PROJECTION_DESCRIPTION = (
    'Axis projection in Plan: fraction of lesion-estimate voxels behind the entry in a cylinder through the '
    'lesion centre, parallel to the corridor axis, with radius equal to the assumed dural radius minus 1 mm. '
    'This calculation includes no obstacle checks along the path.'
)


def straight_tool_reach(scene, tumour_mask, vessel_mask, rigid_mask, *, axis=(0., 0., -1.),
                        cone_deg=42., stride=2, dural_columns=None, rigid_is_distance=False):
    """Lesion-estimate volume (mm3) reachable by a straight CUSA through the dural window without hitting rigid layers."""
    from resectionlab.surgical_access_strategy import (HANDPIECE, RAY_STEP_MM, SHAFT_RADIUS_MM,
                                                      fibonacci_cap)
    tumour_mask = np.asarray(tumour_mask, dtype=bool)
    total_mm3 = float(tumour_mask.sum()) * float(scene.voxel_mm3)
    if not total_mm3:
        return {'reachableMm3': 0., 'totalEstimateMm3': 0., 'reachableFraction': 0.,
                'tipsSampled': 0, 'tipsReachable': 0, 'stride': stride}
    sp = np.asarray(scene.spacing, dtype=float)
    tumour_inset = _edt(tumour_mask, sp)
    d_vessel = _edt(~np.asarray(vessel_mask, dtype=bool), sp)
    d_rigid = np.asarray(rigid_mask, dtype=float) if rigid_is_distance else _edt(~np.asarray(rigid_mask, dtype=bool), sp)
    slack = float(np.linalg.norm(sp)) / 2. + .25
    tips_ijk = np.argwhere((tumour_inset >= EXTENT_INSET_MM) & (d_vessel >= VESSEL_CLEARANCE_MM))
    if stride > 1 and len(tips_ijk):
        tips_ijk = tips_ijk[(tips_ijk % stride == 0).all(axis=1)]
    if not len(tips_ijk):
        return {'reachableMm3': 0., 'totalEstimateMm3': total_mm3, 'reachableFraction': 0.,
                'tipsSampled': 0, 'tipsReachable': 0, 'stride': stride}
    outward = -np.asarray(axis, dtype=float)
    outward /= np.linalg.norm(outward)
    dirs = fibonacci_cap(outward, cone_deg, 60).astype(np.float32)
    s = np.arange(0., HANDPIECE[1] + 1e-9, RAY_STEP_MM, dtype=np.float32)
    shape = np.asarray(scene.shape, dtype=np.int32)
    flat_r, flat_v = d_rigid.ravel().astype(np.float32), d_vessel.ravel().astype(np.float32)
    need_shaft = SHAFT_RADIUS_MM + slack
    need_handpiece = HANDPIECE[2] + slack
    shaft_mask = s <= HANDPIECE[0]
    reachable = np.zeros(len(tips_ijk), dtype=bool)

    dural_z_idx = None
    dural_ok = None
    if dural_columns is not None and 'preparedExposureV1' in scene.properties:
        dura_ras = np.asarray(scene.properties['preparedExposureV1']['duralOpening']['centerRasMm'], float)
        dural_z_idx = float((np.asarray(scene.inverse, float) @ np.r_[dura_ras, 1.])[2])
        dural_ok = np.zeros(shape[0] * shape[1], dtype=bool)
        if dural_columns:
            dural_ok[np.fromiter(dural_columns, dtype=np.int64)] = True

    def clear(origins, axes, travel):
        pts = origins[:, None, :] + travel[None, :, None] * axes[:, None, :]
        idx = np.rint(pts).astype(np.int32)
        inside = np.all((idx >= 0) & (idx < shape), axis=-1)
        np.clip(idx, 0, shape - 1, out=idx)
        flat = ((idx[..., 0] * shape[1] + idx[..., 1]) * shape[2]) + idx[..., 2]
        bad = flat_v[flat] < VESSEL_CLEARANCE_MM
        bad[:, travel <= HANDPIECE[0]] |= flat_r[flat[:, travel <= HANDPIECE[0]]] < need_shaft
        bad[:, travel > HANDPIECE[0]] |= flat_r[flat[:, travel > HANDPIECE[0]]] < need_handpiece
        ok = ~np.any(inside & bad, axis=1)
        if dural_ok is not None and ok.any():
            # Require the straight line crossing the dural plane to pass inside the dural window columns.
            dz = axes[ok, 2]
            good_dz = np.abs(dz) > 1e-4
            t_dura = np.where(good_dz, (dural_z_idx - origins[ok, 2]) / np.where(good_dz, dz, 1.), -1.)
            cross = origins[ok] + t_dura[:, None] * axes[ok]
            ci = np.rint(cross[:, 0]).astype(np.int64)
            cj = np.rint(cross[:, 1]).astype(np.int64)
            in_grid = good_dz & (t_dura >= 0.) & (ci >= 0) & (ci < shape[0]) & (cj >= 0) & (cj < shape[1])
            col_ok = np.zeros(len(t_dura), dtype=bool)
            if in_grid.any():
                col_ok[in_grid] = dural_ok[ci[in_grid] * shape[1] + cj[in_grid]]
            ok[np.flatnonzero(ok)] &= col_ok
        return ok

    for start in range(0, len(tips_ijk), 48):
        t = tips_ijk[start:start + 48].astype(np.float32)
        i = np.repeat(np.arange(len(t)), len(dirs))
        j = np.tile(np.arange(len(dirs)), len(t))
        pre = clear(t[i], dirs[j], s[::8])
        i, j = i[pre], j[pre]
        if not len(i):
            continue
        ok = clear(t[i], dirs[j], s)
        reachable[start + i[ok]] = True
    marks = np.zeros(scene.shape, dtype=bool)
    if reachable.any():
        marks[tuple(tips_ijk[reachable].T)] = True
        radius = EXTENT_INSET_MM + (math.sqrt(3.) * (stride - 1) / 2. if stride > 1 else 0.)
        reached_mask = tumour_mask & (_edt(~marks, sp) <= radius)
    else:
        reached_mask = marks
    reached_mm3 = float(reached_mask.sum()) * float(scene.voxel_mm3)
    return {'reachableMm3': reached_mm3, 'totalEstimateMm3': total_mm3,
            'reachableFraction': reached_mm3 / total_mm3 if total_mm3 else 0.,
            'tipsSampled': int(len(tips_ijk)), 'tipsReachable': int(reachable.sum()), 'stride': stride}


def closure_readiness_visibility(engine, aim_ras, radius_mm):
    """Closure-readiness wall-coverage measure (revision 3) at the end of the arm, on a clone."""
    from resectionlab import surgical_closure_readiness as readiness
    from resectionlab.surgical_fluid_hydrostatic import container_law
    if not engine._operative:
        return None
    probe = engine.clone()
    occupied = readiness._occupied(probe)
    wall = readiness.wall_cells(probe, occupied)
    sight = None
    if container_law(probe.state):
        from resectionlab.surgical_fluid_container import Sight
        sight = Sight(probe, occupied)
        wall = sight.wall(wall)
    if not len(wall):
        return {'wallCells': 0, 'wallSeeableFraction': None, 'axialSeenFraction': None,
                'fourDirSeenFraction': None, 'visibleLiquidMm3': 0., 'tintBloodShareUpperBound': 0.}
    hidden = readiness.unseeable(probe, occupied, wall, sight)
    seeable_fraction = 1. - float(hidden.mean())
    normal = np.asarray(probe.scene.affine[:3, 2], dtype=float) / float(probe.scene.spacing[2])
    axial_dir = (-normal).tolist()
    axial = readiness.window_sample(probe, aim_ras, float(radius_mm), axial_dir, revision=readiness.REVISION_3)
    seen = readiness.from_runs(axial['seenRuns'])
    seen = np.intersect1d(seen, wall, assume_unique=True)
    axial_fraction = len(seen) / len(wall)
    union = seen.copy()
    if axial_fraction < readiness.MIN_ASSESSABLE_FRACTION:
        unseen = np.setdiff1d(wall, union)
        if len(unseen):
            pts = probe.scene.points(unseen)
            aim = np.asarray(aim_ras, dtype=float)
            # Project unseen vectors into the plane perpendicular to normal.
            helper = np.array([1., 0., 0.]) if abs(normal[0]) < .9 else np.array([0., 1., 0.])
            e1 = np.cross(normal, helper); e1 /= np.linalg.norm(e1)
            e2 = np.cross(normal, e1)
            rel = pts - aim
            az = np.arctan2(rel @ e2, rel @ e1)
            bins = ((az + math.pi) / (2 * math.pi) * 12).astype(int) % 12
            weight = np.bincount(bins, minlength=12).astype(float)
            t = math.radians(readiness.VIEW_TILT_LIMIT_DEG)
            for _ in range(readiness.MAX_VIEW_DIRECTIONS - 1):
                smoothed = weight + np.roll(weight, 1) + np.roll(weight, -1)
                best = int(np.argmax(smoothed))
                if smoothed[best] <= 0:
                    break
                near = [(best + k) % 12 for k in (-1, 0, 1)]
                members = np.isin(bins, near)
                angle = math.atan2(np.sin(az[members]).sum(), np.cos(az[members]).sum())
                view_dir = (-math.cos(t) * normal + math.sin(t) * (math.cos(angle) * e1 + math.sin(angle) * e2)).tolist()
                sample = readiness.window_sample(probe, aim_ras, float(radius_mm), view_dir,
                                                 revision=readiness.REVISION_3)
                got = np.intersect1d(readiness.from_runs(sample['seenRuns']), wall, assume_unique=True)
                union = np.union1d(union, got)
                for k in near:
                    weight[k] = 0.
    return {
        'wallCells': int(len(wall)),
        'wallSeeableFraction': seeable_fraction,
        'axialSeenFraction': axial_fraction,
        'fourDirSeenFraction': len(union) / len(wall),
        'visibleLiquidMm3': float(axial['visibleLiquidMm3']),
        'tintBloodShareUpperBound': float(axial['tint']['bloodShareUpperBound']),
    }


def _tip_in_liquid(engine, tip_ras):
    fluid = engine.state.get('fluid') or {}
    if not fluid:
        return False
    scene = engine.scene
    ijk = np.rint(np.asarray(tip_ras, dtype=float) @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype(int)
    if np.any(ijk < 0) or np.any(ijk >= scene.shape):
        return False
    cell = int(np.ravel_multi_index(tuple(ijk), scene.shape))
    return float(fluid.get(str(cell), 0.)) > 1e-12


def _segment_min_distance(segments, points):
    """Minimum Euclidean distance between a list of (a, b) segments and a (N, 3) point cloud."""
    if not segments or not len(points):
        return None
    tree = cKDTree(points)
    samples = []
    for a, b in segments:
        a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
        length = float(np.linalg.norm(b - a))
        n = max(1, math.ceil(length / .5))
        ts = np.linspace(0., 1., n + 1)
        samples.append(a + ts[:, None] * (b - a))
    pts = np.vstack(samples)
    dists, _ = tree.query(pts, k=1)
    return float(dists.min())


def _mark_capsule(mask, scene, a, b, radius=2.):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    lo = np.maximum(np.rint((np.minimum(a, b) - radius - .5) @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype(int), 0)
    hi = np.minimum(np.rint((np.maximum(a, b) + radius + .5) @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype(int) + 1,
                    scene.shape)
    if np.any(hi <= lo):
        return
    grid = np.indices(hi - lo).reshape(3, -1).T + lo
    centres = grid @ scene.affine[:3, :3].T + scene.affine[:3, 3]
    ab = b - a
    t = np.clip((centres - a) @ ab / max(ab @ ab, 1e-12), 0., 1.)
    near = np.linalg.norm(centres - (a + t[:, None] * ab), axis=1) <= radius
    if near.any():
        mask[tuple(grid[near].T)] = True


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------

class BudgetSpent(Exception):
    pass


class Controller:
    """One arm under one truth sample: the pivot fan, ring by ring, with the declared budgets and stop rules."""

    def __init__(self, live, truth, plan, budgets, common_removed, *, prepared_access=None, admissibility=None):
        from host_rehearsal_actions import _aspirator_settings, hands
        self.live, self.truth, self.plan, self.budgets = live, truth, plan, budgets
        self.left, self.right = hands(live)
        self.params = _aspirator_settings(live, 1.)
        self.sparing = _aspirator_settings(live, .4)
        self.start_actions = len(live.engine.actions)
        self.start_seconds = live.engine.state['elapsedSeconds']
        self.common_removed = common_removed
        self.prepared_access = ('preparedExposureV1' in live.scene.properties) if prepared_access is None else bool(
            prepared_access)
        self._leaving = False
        self._access_ids, self._access_names, self._exposure_cells = _access_layer_info(truth.scene)
        self._initial_removed = set(live.engine.state['removed'])
        self._initial_lacerated = set((live.engine.state.get('injuryV1') or {}).get('lacerated', ()))
        self._initial_injury_events = len((live.engine.state.get('injuryV1') or {}).get('events', ()))
        self._initial_rf_by_label = copy.deepcopy(live.engine.metrics().get('removalFieldV1RemovedByLabelMm3') or {})
        self._initial_parking = (list(self.right.slot['position'])
                                 if not self.right.slot['inserted'] and self.prepared_access else None)
        self._admissibility = admissibility
        if self.right.slot['inserted'] and self.right.slot['instrument'] == 'cusa':
            self.mounted = Rotation.from_quat(self.right.slot['quaternion']).apply([0., 0., 1.]).tolist()
        else:
            self.mounted = None
        upper_corner = live.engine.scene.points([live.engine.scene.labels.size - 1])[0]
        self.upper_z = float(live.frame.point(upper_corner)[2])
        self.ext_z = (_exterior_z(live.engine.scene, live.frame, self.upper_z)
                      if self.prepared_access else None)
        self.counts = {'skippedPoses': 0}
        self.refusal_counts = {}
        self.clearance = ShaftClearance(live)
        self.swept = np.zeros(truth.scene.shape, dtype=bool)
        self.visited_swept = np.zeros(truth.scene.shape, dtype=bool)
        self.lines = []
        self.stop_reason = None
        self.vessel_events = []
        self.peak_hex8_displacement_mm = self._current_hex8_displacement()
        self.tip_under_liquid_seconds = 0.
        self.spared_contacts = 0
        self.shaft_contacts_exposure = 0
        self.physical_segments = []
        self.reported_segments = []
        self._install_step_observer()

    def _current_hex8_displacement(self):
        engine = self.live.engine
        disp = float(engine.metrics().get('brainMaxDisplacementMm') or 0.)
        tm = engine.state.get('tissueMechanicsV3') or {}
        tick = tm.get('lastTick') or {}
        if tick.get('maxDisplacementMm') is not None:
            disp = max(disp, float(tick['maxDisplacementMm']))
        return disp

    def _check_access_violation(self, new_rows):
        if not self.prepared_access or self._leaving:
            return
        labels = self.truth.scene.labels.ravel()
        new_removed = set(self.live.engine.state['removed']) - self._initial_removed
        if new_removed:
            bad_ids = {int(labels[c]) for c in new_removed if int(labels[c]) in self._access_ids}
            if bad_ids:
                names = ', '.join(sorted(self.truth.names[i] for i in bad_ids))
                raise BudgetSpent(f'access: operator removed {names}')
        rf_now = self.live.engine.metrics().get('removalFieldV1RemovedByLabelMm3') or {}
        for name in sorted(self._access_names):
            if float(rf_now.get(name, 0.)) - float(self._initial_rf_by_label.get(name, 0.)) > 1e-12:
                raise BudgetSpent(f'access: operator removed {name}')
        injury_state = self.live.engine.state.get('injuryV1') or {}
        new_lac = set(injury_state.get('lacerated', ())) - self._initial_lacerated
        if new_lac & self._exposure_cells:
            raise BudgetSpent('access: laceration of exposure bodies')
        for ev in (injury_state.get('events') or ())[self._initial_injury_events:]:
            if ev.get('kind') in ('laceration', 'plunge'):
                hit_regions = set(ev.get('regions') or ()) & self._access_names
                if hit_regions:
                    raise BudgetSpent('access: laceration of ' + ', '.join(sorted(hit_regions)))
        for row in new_rows:
            if row.get('status') == 'partial':
                code = (row.get('reason') or 'partial').split(':')[0]
                if code in ACCESS_STOP_PARTIALS:
                    raise BudgetSpent(f'access: {code}')

    def _install_step_observer(self):
        live = self.live
        orig_step = live.step

        def observed_step(label, action, *, allowed_partial=()):
            prev_time = float(live.engine.state['elapsedSeconds'])
            prev_pos = np.asarray(live.engine.state['slots']['right']['position'], dtype=float)
            prev_attempts = len(live.attempts)
            prev_rows = len(live.rows)
            try:
                outcome = orig_step(label, action, allowed_partial=allowed_partial)
            except Exception as error:
                # Record rejected/unexpected-partial attempts before re-raising.
                for att in live.attempts[prev_attempts:]:
                    if att['status'] in ('rejected', 'partial'):
                        code = (att.get('reason') or att['status']).split(':')[0]
                        self.refusal_counts[code] = self.refusal_counts.get(code, 0) + 1
                self.peak_hex8_displacement_mm = max(self.peak_hex8_displacement_mm, self._current_hex8_displacement())
                self._check_access_violation(live.rows[prev_rows:])
                if self.prepared_access and not self._leaving:
                    for code in ACCESS_STOP_PARTIALS:
                        if code in str(error):
                            raise BudgetSpent(f'access: {code}') from error
                raise
            # Accepted or allowed partial step
            self.peak_hex8_displacement_mm = max(self.peak_hex8_displacement_mm, self._current_hex8_displacement())
            dt = float(live.engine.state['elapsedSeconds']) - prev_time
            slot_ras = live.engine.state['slots']['right']
            cur_pos = np.asarray(slot_ras['position'], dtype=float)
            if dt > 0. and (slot_ras['inserted'] or slot_ras['active']) and _tip_in_liquid(live.engine, cur_pos):
                self.tip_under_liquid_seconds += dt
            for row in live.rows[prev_rows:]:
                if row['status'] == 'partial':
                    code = (row.get('reason') or 'partial').split(':')[0]
                    self.refusal_counts[code] = self.refusal_counts.get(code, 0) + 1
                    if code in ACCESS_PARTIALS or code == 'POST_DEFORMATION_SHAFT_COLLISION':
                        self.shaft_contacts_exposure += 1
                for event in row['events']:
                    if event.get('kind') == 'cusa_contact':
                        self.spared_contacts += int(event.get('sparedContacts') or 0)
            if action.get('slot') == 'right' and (
                action.get('operation') == 'apply'
                or (slot_ras['active'] and action.get('operation') == 'move')
            ):
                a_tab = np.asarray(live.frame.point(prev_pos), dtype=float)
                b_tab = np.asarray(live.frame.point(cur_pos), dtype=float)
                self.physical_segments.append((a_tab, b_tab))
                a_rep = a_tab + self.plan.e.offset_table
                b_rep = b_tab + self.plan.e.offset_table
                self.reported_segments.append((a_rep, b_rep))
                _mark_capsule(self.visited_swept, self.truth.scene, a_rep, b_rep, 2.)
            self._check_access_violation(live.rows[prev_rows:])
            return outcome

        live.step = observed_step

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
            waypoints = [
                ([tip[0], tip[1], max(tip[2], 140.)], left.slot['quaternion']),
                ([tip[0], -260., 140.], DOWN),
                (far, DOWN),
            ]
            path = []
            prev_p = tip
            for pt, q in waypoints:
                pt_arr = np.asarray(pt, dtype=float)
                dist = float(np.linalg.norm(pt_arr - prev_p))
                chunks = max(1, math.ceil(dist / 200.))
                for k in range(1, chunks + 1):
                    p = (prev_p + (pt_arr - prev_p) * (k / chunks)).tolist()
                    path.append(pose(p, q))
                prev_p = pt_arr
            left.action('Park the idle assistant instrument clear of the aspirator', 'withdraw', 1.5, path=path)
        left.parking = far

    def exterior(self, d):
        from host_resection_plan import EXTERIOR_Z, line_point
        z = self.ext_z if self.ext_z is not None else max(EXTERIOR_Z, self.upper_z + 3.)
        return line_point(self.plan.pivot, np.asarray(d, float), z)

    def mount(self, d):
        from glioma_walkthrough_actions import pose
        from host_resection_plan import tool_quaternion
        hand = self.right
        q = tool_quaternion(d)
        if hand.slot['instrument'] != 'cusa':
            self.charge()
            self.live.step('Select cusa', {'slot': hand.side, 'operation': 'exchange', 'duration': .1, 'instrument': 'cusa'})
        ext = self.physical(self.exterior(d))
        self.charge()
        place_path = (
            [pose(hand.slot['position'], hand.slot['quaternion'])]
            + _chunked_waypoints(hand.slot['position'], [(ext, q)])
            if self.prepared_access else
            [pose(hand.slot['position'], hand.slot['quaternion']), pose(ext, q)]
        )
        hand.action('Mount the aspirator outside the head on the planned line', 'place',
                    path=place_path, parameters=self.params)
        h = self.plan.h_point(d)
        self.charge()
        h_phys = self.physical(h)
        move_path = (_chunked_waypoints(ext, [(h_phys, q)]) if self.prepared_access
                     else [pose(h_phys, q)])
        hand.action('Bring the idle aspirator down the line to above the cortex', 'move',
                    max(.4, float(np.linalg.norm(h - self.exterior(d))) / 25.), path=move_path)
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
        park_pos = self._initial_parking if self._initial_parking is not None else list(hand.parking)
        height = max(hand.clearance, exterior[2], park_pos[2])
        if self.prepared_access:
            path = _chunked_waypoints(tip, [(exterior, tool_quaternion(d)),
                                            ([*park_pos[:2], height], DOWN),
                                            (park_pos, DOWN)])
        else:
            path = [pose(exterior, tool_quaternion(d)), pose([*park_pos[:2], height], DOWN), pose(park_pos, DOWN)]
        hand.action(label, 'withdraw', max(.5, float(np.linalg.norm(np.asarray(exterior) - tip)) / 25.), path=path,
                    allowed_partial=ACCESS_PARTIALS)
        self.mounted = None

    def _ensure_inactive(self):
        if self.live.view['slots'][self.right.side]['active']:
            self.charge()
            self.right.action('Stop ultrasonic aspiration', 'deactivate')

    def _reorient_outside_tissue(self, d):
        from host_resection_plan import tool_quaternion
        self._ensure_inactive()
        if self.mounted is None:
            self.mount(d); return
        d_old = np.asarray(self.mounted, dtype=float)
        ext_old = np.asarray(self.physical(self.exterior(d_old)), dtype=float)
        ext_new = np.asarray(self.physical(self.exterior(d)), dtype=float)
        h_new = np.asarray(self.physical(self.plan.h_point(d)), dtype=float)
        cur = np.asarray(self.right.slot['position'], dtype=float)
        q_old = self.right.slot['quaternion']
        q_new = tool_quaternion(d)
        if np.allclose(d_old, d):
            if np.linalg.norm(cur - h_new) > .05:
                self.charge()
                self.right.action('Move inactive aspirator along line to stand-off', 'move',
                                  max(.3, float(np.linalg.norm(h_new - cur)) / 25.),
                                  path=_chunked_waypoints(cur, [(h_new, q_new)]))
            self.mounted = list(d)
            return
        if np.linalg.norm(cur - ext_old) > .05:
            self.charge()
            self.right.action('Withdraw inactive aspirator along current line to exterior', 'move',
                              max(.4, float(np.linalg.norm(ext_old - cur)) / 25.),
                              path=_chunked_waypoints(cur, [(ext_old, q_old)]), allowed_partial=ACCESS_PARTIALS)
        lift_z = max(float(ext_old[2]), float(ext_new[2]), float(self.right.clearance), float(self.ext_z or 0.))
        if abs(ext_old[2] - lift_z) > .05 or abs(ext_new[2] - lift_z) > .05:
            reorient_wps = [([float(ext_old[0]), float(ext_old[1]), lift_z], q_old),
                            ([float(ext_new[0]), float(ext_new[1]), lift_z], q_new),
                            (ext_new, q_new)]
        else:
            reorient_wps = [(ext_new, q_new)]
        try:
            self.charge()
            self.right.action('Reorient inactive aspirator outside tissue onto next line', 'move',
                              max(.4, float(np.linalg.norm(ext_new - ext_old)) / 25.),
                              path=_chunked_waypoints(ext_old, reorient_wps))
            self.charge()
            self.right.action('Bring inactive aspirator down the line to above the cortex', 'move',
                              max(.4, float(np.linalg.norm(h_new - ext_new)) / 25.),
                              path=_chunked_waypoints(ext_new, [(h_new, q_new)]))
        except BudgetSpent:
            raise
        except ValueError:
            self.leave('Withdraw the aspirator outside tissue to re-enter on the next line')
            self.mount(d)
            return
        self.mounted = list(d)

    def _advance_inactive_to_tissue(self, poses, h_phys):
        engine = self.live.engine
        slot = engine.state['slots']['right']
        tip_r = float(engine.parameters(slot)['radiusMm'])
        base_m = engine.metrics()
        base_target = float(base_m.get('targetRemovedMm3') or 0.)
        base_nontarget = float(base_m.get('nonTargetRemovedMm3') or 0.)
        entry_idx = 0
        for k in range(len(poses)):
            p_ras = np.asarray(self.live.frame.ras_point(poses[k]['position']), dtype=float)
            if engine.touched(p_ras, p_ras, tip_r):
                break
            prev_res = self.live.command('preview', action={
                'slot': 'right', 'operation': 'move', 'duration': .06, 'path': poses[:k + 1],
            })
            if (prev_res['status'] != 'accepted' or prev_res.get('events')
                    or float((prev_res.get('metrics') or {}).get('targetRemovedMm3') or 0.) > base_target + 1e-12
                    or float((prev_res.get('metrics') or {}).get('nonTargetRemovedMm3') or 0.) > base_nontarget + 1e-12):
                break
            entry_idx = k + 1
        if entry_idx > 0:
            self.charge()
            target_pos = np.asarray(poses[entry_idx - 1]['position'], dtype=float)
            self.right.action('Advance inactive aspirator through the opening to tissue', 'move',
                              max(.3, float(np.linalg.norm(target_pos - h_phys)) / 25.),
                              path=poses[:entry_idx])
        return entry_idx

    def _line_admissible(self, row):
        if self._admissibility is None:
            return True
        d = np.asarray(row['direction'], dtype=float)
        ext_phys = np.asarray(self.physical(self.exterior(d)), dtype=float)
        h_phys = np.asarray(self.physical(self.plan.h_point(d)), dtype=float)
        end_phys = np.asarray(self.physical(row['end']), dtype=float)
        return self._admissibility.admissible(ext_phys, h_phys, end_phys, d)

    def reorient(self, d):
        from glioma_walkthrough_actions import pose
        from host_resection_plan import tool_quaternion
        if self.prepared_access:
            self._reorient_outside_tissue(d)
            return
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
        if not self.prepared_access:
            if not self.clearance.clear(np.asarray(self.physical(h)), d, start=0.):
                return {'status': 'shaft-clearance'}
        if self.mounted is None:
            self.mount(d)
        elif not np.allclose(self.mounted, d) or np.linalg.norm(
                np.asarray(self.right.slot['position']) - np.asarray(self.physical(h))) > .05:
            self.reorient(d)
        poses, points = self._pose_path(h, end, d)
        works, previous = [], h
        for point in points:
            works.append(self.work(previous, point) / EXPECTED_RELATIVE_RATE)
            previous = point
        sparing = [self.plan.vessel_near(p) for p in points]
        first = len(self.live.rows)
        h_phys = np.asarray(self.physical(h))
        index = self._advance_inactive_to_tissue(poses, h_phys) if self.prepared_access else 0
        blocked = None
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
        if np.linalg.norm(tip - h_phys) > .05:
            if self.prepared_access:
                self._ensure_inactive()
                self.charge()
                try:
                    self.right.action('Withdraw inactive aspirator along the line to stand-off', 'move',
                                      max(.3, float(np.linalg.norm(tip - h_phys)) / 25.),
                                      path=_chunked_waypoints(tip, [(h_phys, self.right.slot['quaternion'])]),
                                      allowed_partial=ACCESS_PARTIALS)
                except ValueError as error:
                    blocked = blocked or self._access_block(error)
                    self.leave('Withdraw the aspirator after the line met the exposure')
            else:
                back = [pose(h_phys.tolist(), self.right.slot['quaternion'])]
                self.charge()
                try:
                    _active(self.right, 'Retrace the line to above the cortex with the tip running',
                            [pose(tip.tolist(), self.right.slot['quaternion'])] + back, [0., 0.], self.params,
                            self.counts, max_seconds=25., max_poses=40, entering=False)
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
            if self.prepared_access:
                self._ensure_inactive()
                if self._admissibility is None:
                    self._admissibility = EngineShaftAdmissibility(self.live)
                rows = self.plan.fan(tilts, line_check=self._line_admissible)
            else:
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
        self._leaving = True
        try:
            self.leave()
        except ValueError as error:
            prefix = (self.stop_reason + ' | ') if self.stop_reason else ''
            self.stop_reason = prefix + 'withdrawal refused: ' + str(error)[:160]
            self.withdrawn = False
        else:
            self.withdrawn = True


# ---------------------------------------------------------------------------
# Privileged evaluation
# ---------------------------------------------------------------------------

def git_commit():
    import os, subprocess
    env = os.environ.get('RESSECTIONLAB_GIT_COMMIT')
    if env:
        return env.strip()
    marker = ROOT / '.git-commit'
    if marker.is_file():
        return marker.read_text().strip()
    try:
        return subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'],
                                       stderr=subprocess.DEVNULL, text=True).strip()
    except Exception:
        return 'unknown'


def _families(harm):
    out = {}
    for family, row in harm['families'].items():
        if row.get('status') == 'model_estimate':
            out[family] = {k: row[k] for k in ('removedMm3', 'insideTargetMm3', 'outsideTargetMm3', 'injuryLaceratedMm3')}
        else:
            out[family] = {'status': row.get('status'), 'reason': row.get('reason')}
    return out


def _fluid_blood_share(engine):
    law = engine.state.get('fluidLawV2') or {}
    bodies = law.get('bodies') or ()
    total_q = sum(int(b.get('volumeQ', 0)) for b in bodies)
    if total_q <= 0:
        return 0.
    blood_q = sum(int(b.get('bloodQ', 0)) for b in bodies)
    return float(blood_q / total_q)


def snapshot(engine, truth, planned_extent):
    removed = np.asarray(engine.state['removed'], dtype=np.int64)
    metrics = engine.metrics()
    injury = engine.state.get('injuryV1') or {}
    if getattr(truth, 'has_tracts', bool(truth.tracts)):
        from resectionlab.surgical_functional_mapping import membership_harm
        harm = _families(membership_harm(engine))
    else:
        harm = {'status': 'UNKNOWN', 'reason': 'No tract estimate exists on this patient; tract outcomes are UNKNOWN.'}
    tm = engine.state.get('tissueMechanicsV3') or {}
    exposure = tm.get('exposure') or {}
    tick = tm.get('lastTick') or {}
    final_disp = max(float(metrics.get('brainMaxDisplacementMm') or 0.), float(tick.get('maxDisplacementMm') or 0.))
    rf_metrics = {k: copy.deepcopy(metrics[k]) for k in (
        'removalFieldV1RemovedMm3', 'removalFieldV1TargetRemovedMm3', 'removalFieldV1NonTargetRemovedMm3',
        'removalFieldV1RemovedByLabelMm3') if k in metrics}
    return {
        'removed': set(removed.tolist()), 'harm': harm,
        'bloodLossMm3': float(metrics.get('bloodLossMm3') or 0.),
        'tumourOozeMm3': float(metrics.get('tumourOozeMm3') or 0.),
        'activeVesselWounds': metrics.get('activeVesselWounds'),
        'severedVesselConnections': metrics.get('severedVesselConnections'),
        'openVesselWoundsByKind': metrics.get('openVesselWoundsByKind'),
        'vesselEncounters': int(metrics.get('vesselEncounters') or 0),
        'fluidPresentMm3': float(metrics.get('fluidPresentMm3') or 0.),
        'fluidBloodShare': _fluid_blood_share(engine),
        'preparationRemovedMm3': float(metrics.get('preparationRemovedMm3') or 0.),
        'removalField': rf_metrics,
        'lacerated': len(injury.get('lacerated', ())),
        'injuryContused': len(injury.get('contused', ())),
        'injuryAvulsions': len(injury.get('avulsions', ())),
        'hex8Contused': len(exposure.get('contused', ())),
        'hex8Tears': len(exposure.get('tears', ())),
        'hex8PeakTensile': float(exposure.get('peakTensile') or 0.),
        'hex8PeakCompressive': float(exposure.get('peakCompressive') or 0.),
        'hex8PeakShear': float(exposure.get('peakShear') or 0.),
        'hex8DisplacementMm': final_disp,
        'elapsedSeconds': float(engine.state['elapsedSeconds']),
        'actions': len(engine.actions),
    }


def evaluate(engine, truth, planned_extent, before, controller, *,
             dural_aim_ras=None, dural_radius_mm=None, straight_reach=None):
    after = snapshot(engine, truth, planned_extent)
    voxel = float(truth.scene.voxel_mm3)
    labels = truth.scene.labels.ravel()
    new = np.fromiter(after['removed'] - before['removed'], dtype=np.int64)
    total = np.fromiter(after['removed'], dtype=np.int64)
    tumour = truth.tumour.ravel(); extent = planned_extent.ravel()
    tumour_total = float(tumour.sum()) * voxel; extent_total = float(extent.sum()) * voxel

    target_names = {r['name'] for r in truth.scene.regions if r.get('target') or r['material'] == 'tumor'}
    vessel_names = {r['name'] for r in truth.scene.regions if r['material'] == 'vessel'}
    has_rf = 'removalFieldV1TargetRemovedMm3' in after['removalField']
    if has_rf:
        rf_target_delta = (float(after['removalField']['removalFieldV1TargetRemovedMm3'])
                           - float(before['removalField'].get('removalFieldV1TargetRemovedMm3', 0.)))
        by_region = {}
        rf_after = after['removalField'].get('removalFieldV1RemovedByLabelMm3', {})
        rf_before = before['removalField'].get('removalFieldV1RemovedByLabelMm3', {})
        for name, val in rf_after.items():
            delta = float(val) - float(rf_before.get(name, 0.))
            if delta > 1e-12:
                by_region[name] = delta
        # Add any whole-cell non-field removals (e.g., laceration or spared vessel failure) without double counting.
        rf_state = (engine.state.get('cusaV4') or {}).get('removalFieldV1') or {}
        emptied_rf = set(rf_state.get('emptied') or ())
        non_rf_new = np.array([c for c in new.tolist() if c not in emptied_rf], dtype=np.int64)
        for rid, count in (zip(*np.unique(labels[non_rf_new], return_counts=True)) if len(non_rf_new) else ()):
            rname = truth.names[int(rid)]
            by_region[rname] = by_region.get(rname, 0.) + float(count) * voxel
        non_rf_total = np.array([c for c in total.tolist() if c not in emptied_rf], dtype=np.int64)
        non_rf_total_target = float(tumour[non_rf_total].sum()) * voxel if len(non_rf_total) else 0.
        target_removed = sum(v for k, v in by_region.items() if k in target_names)
        target_removed_all = float(after['removalField']['removalFieldV1TargetRemovedMm3']) + non_rf_total_target
        non_target_removed = sum(v for k, v in by_region.items() if k not in target_names)
        extent_removed_all = float(extent[total].sum()) * voxel
        extent_removed_new = float(extent[new].sum()) * voxel
        vessel_removed = sum(v for k, v in by_region.items() if k in vessel_names)
    else:
        rf_target_delta = None
        by_region = {}
        for rid, count in (zip(*np.unique(labels[new], return_counts=True)) if len(new) else ()):
            by_region[truth.names[int(rid)]] = float(count) * voxel
        target_removed = float(tumour[new].sum()) * voxel
        target_removed_all = float(tumour[total].sum()) * voxel
        extent_removed_all = float(extent[total].sum()) * voxel
        extent_removed_new = float(extent[new].sum()) * voxel
        non_target_removed = float((~tumour[new]).sum()) * voxel
        vessel_removed = float(truth.vessel.ravel()[new].sum()) * voxel

    if getattr(truth, 'has_tracts', bool(truth.tracts)):
        harm = {}
        for family, row in after['harm'].items():
            if 'removedMm3' in row and 'removedMm3' in before['harm'].get(family, {}):
                harm[family] = {k: row[k] - before['harm'][family][k] for k in row}
            else:
                harm[family] = row
    else:
        harm = after['harm']

    tips = [np.asarray(line['tipTableMm']) for line in controller.lines]
    surface = controller.plan.surface - controller.plan.e.offset_table
    a = controller.plan.axis
    depth = max([float(surface[2] - t[2]) for t in tips], default=0.)
    depth_axis = max([float((t - surface) @ a) for t in tips], default=0.)
    op_depth_axis = max([float((t + controller.plan.e.offset_table - controller.plan.surface) @ a) for t in tips],
                        default=0.)
    reach = max([float(np.linalg.norm(t - surface)) for t in tips], default=0.)
    # Non-target brain between the cortex and the true lesion along the executed axis (geometry, truth).
    brain_before_lesion = 0.
    for s in np.arange(0., 60., .5):
        index = controller.plan.e.index([surface + s * a])[0]
        if not controller.plan.e.inside(index) or truth.tumour[tuple(index)]:
            break
        brain_before_lesion = s

    # Operator-believed lesion-estimate removal & residual (from reported active path on Estimate.tumour).
    est_tumour = controller.plan.e.tumour
    est_tumour_total = float(est_tumour.sum()) * voxel
    op_target_removed = float(np.count_nonzero(est_tumour & controller.visited_swept)) * voxel
    op_target_residual = max(0., est_tumour_total - op_target_removed)
    op_target_residual_frac = (op_target_residual / est_tumour_total) if est_tumour_total else 0.

    # Minimum approach distance to the vessel estimate (physical and operator-reported).
    vessel_pts_truth = truth.scene.points(np.flatnonzero(truth.vessel))
    vessel_pts_est = truth.scene.points(np.flatnonzero(sag(truth.vessel, controller.plan.e.sag_cells)))
    min_vessel_mm = _segment_min_distance(controller.physical_segments, vessel_pts_truth)
    op_min_vessel_mm = _segment_min_distance(controller.reported_segments, vessel_pts_est)

    # Visibility (closure-readiness revision 3 at the end of the arm).
    visibility = (closure_readiness_visibility(engine, dural_aim_ras, dural_radius_mm)
                  if dural_aim_ras is not None and dural_radius_mm is not None else None)

    planned_lines = getattr(controller, 'planned_lines', 0)
    total_fan_lines = getattr(controller.plan, 'last_fan_total', planned_lines)
    admissible_fan_frac = (planned_lines / total_fan_lines) if total_fan_lines else 0.

    refusal_counts = {k: v for k, v in controller.counts.items() if v}
    for k, v in controller.refusal_counts.items():
        if v and k not in refusal_counts:
            refusal_counts[k] = v

    return {
        'stopReason': controller.stop_reason, 'withdrawn': controller.withdrawn,
        'plannedLines': planned_lines, 'totalFanLines': total_fan_lines,
        'admissibleFanFraction': admissible_fan_frac, 'linesWorked': len(controller.lines),
        'actions': after['actions'] - before['actions'],
        'simulatedSeconds': after['elapsedSeconds'] - before['elapsedSeconds'],
        'preparationRemovedMm3': after['preparationRemovedMm3'],
        'targetRemovedMm3': target_removed,
        'targetRemovedFieldMm3': rf_target_delta,
        'targetRemovedTotalMm3': target_removed_all, 'targetResidualMm3': tumour_total - target_removed_all,
        'targetResidualFraction': (tumour_total - target_removed_all) / tumour_total,
        'plannedExtentRemovedMm3': extent_removed_new,
        'plannedExtentResidualMm3': extent_total - extent_removed_all,
        'plannedExtentResidualFraction': (extent_total - extent_removed_all) / extent_total,
        'nonTargetRemovedMm3': non_target_removed,
        'removedByRegionMm3': by_region,
        'tractMembershipRemovalMm3': harm,
        'functionalOutcome': 'UNKNOWN' if not getattr(truth, 'has_tracts', bool(truth.tracts)) else 'UNKNOWN (membership only)',
        'vesselCellsRemovedMm3': vessel_removed,
        'vesselEncounters': after['vesselEncounters'] - before['vesselEncounters'],
        'sparedContacts': controller.spared_contacts,
        'minVesselApproachMm': min_vessel_mm,
        'vesselEvents': controller.vessel_events,
        'bloodLossMm3': after['bloodLossMm3'] - before['bloodLossMm3'],
        'tumourOozeMm3': after['tumourOozeMm3'] - before['tumourOozeMm3'],
        'activeVesselWounds': after['activeVesselWounds'], 'severedVesselConnections': after['severedVesselConnections'],
        'openVesselWoundsByKind': after['openVesselWoundsByKind'],
        'laceratedCells': after['lacerated'] - before['lacerated'],
        'peakHex8DisplacementMm': controller.peak_hex8_displacement_mm,
        'finalHex8DisplacementMm': after['hex8DisplacementMm'],
        'strainContusedCells': after['hex8Contused'] - before['hex8Contused'],
        'strainTearEvents': after['hex8Tears'] - before['hex8Tears'],
        'hex8PeakTensileStrain': after['hex8PeakTensile'],
        'hex8PeakCompressiveStrain': after['hex8PeakCompressive'],
        'hex8PeakShearStrain': after['hex8PeakShear'],
        'fluidPresentMm3': after['fluidPresentMm3'],
        'bloodShareAtEnd': after['fluidBloodShare'],
        'tipUnderLiquidSeconds': controller.tip_under_liquid_seconds,
        'shaftContactsWithExposureBodies': controller.shaft_contacts_exposure,
        'maxDepthBelowEntryMm': depth, 'maxDepthAlongAxisMm': depth_axis, 'maxReachFromEntryMm': reach,
        'corridorBrainBeforeLesionMm': brain_before_lesion,
        'operatorObservable': {
            'operatorTargetRemovedMm3': op_target_removed,
            'operatorTargetResidualMm3': op_target_residual,
            'operatorTargetResidualFraction': op_target_residual_frac,
            'operatorEstimatedLesionTotalMm3': est_tumour_total,
            'operatorMaxDepthAlongAxisMm': op_depth_axis,
            'operatorMinVesselApproachMm': op_min_vessel_mm,
            'admissibleFanFraction': admissible_fan_frac,
            'straightToolReach': straight_reach,
            'visibility': visibility,
        },
        'refusalCounts': refusal_counts,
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


def _arm_entry_and_dura(live, info):
    """Entry XY, axis (table frame), dural aim (RAS), and dural radius for a prepared-start arm."""
    reg = info.get('registeredSite') or {}
    if 'patchCentreRasMm' in reg:
        centre_ras = np.asarray(reg['patchCentreRasMm'], dtype=float)
    elif 'tissueMechanicsV3' in live.engine.state:
        centre_ras = np.asarray(live.engine.state['tissueMechanicsV3']['declaration']['centerRasMm'], dtype=float)
    else:
        centre_ras = np.asarray(live.engine.state['slots']['right']['position'], dtype=float)
    entry_tab = live.frame.point(centre_ras)
    prep = live.scene.properties.get('preparedExposureV1') or {}
    dural = prep.get('duralOpening') or {}
    dural_aim_ras = dural.get('centerRasMm', centre_ras.tolist())
    dural_radius = float(dural.get('radiusMm', 12.))
    return [float(entry_tab[0]), float(entry_tab[1])], [0., 0., -1.], dural_aim_ras, dural_radius


def arm_state(arm_cfg, *, modulus_scale=None):
    """Load an arm's own prepared-start package and measure surface sag in that arm's frame."""
    from host_rehearsal_actions import hands
    scene, engine, info = load_arm_package(arm_cfg['package'], modulus_scale=modulus_scale)
    live = episode(engine)
    _, right = hands(live)
    entry_xy, axis_tab, dural_aim_ras, dural_radius = _arm_entry_and_dura(live, info)
    aim_tab = live.frame.point(dural_aim_ras)
    sag_mm = measure_sag(live, right, aim=np.array([aim_tab[0], aim_tab[1], 0.]),
                         radial_bounds=(3., min(10., dural_radius - 1.)))
    sag_cells = int(round(sag_mm['sagMm'] * DEPTH_SAG_FRACTION / live.scene.spacing[2]))
    info.update(entryTableXY=entry_xy, axisTable=axis_tab, duralAimRasMm=dural_aim_ras,
                duralRadiusMm=dural_radius, observedSag=sag_mm, appliedSagCells=sag_cells,
                surveyStateId=live.engine.state_id)
    return live, info, sag_mm, sag_cells


def measure_sag(live, hand, *, aim=None, radial_bounds=(5., 10.)):
    """Copy of host_staged_operation.observed_sag: median descent of visible cortex around the entry column."""
    from host_rehearsal_actions import _survey
    from host_resection_plan import PreoperativeAnatomy
    aim_pt = np.array([0., 0., 0.]) if aim is None else np.asarray(aim, dtype=float)
    survey = _survey(live, hand, aim_pt, opening=True)
    anatomy = PreoperativeAnatomy(live.scene)
    scene = live.scene
    rows = []
    r_lo, r_hi = radial_bounds
    for i, j, k in survey['columns']:
        if k is None or not np.isfinite(anatomy.cerebral_top[i, j]):
            continue
        x, y = scene.affine[0, 3] + i * scene.spacing[0], scene.affine[1, 3] + j * scene.spacing[1]
        radial = math.hypot(x - aim_pt[0], y - aim_pt[1])
        if r_lo <= radial <= r_hi:
            rows.append((scene.affine[2, 3] + k * scene.spacing[2], anatomy.cerebral_top[i, j]))
    if not rows:
        raise ValueError('No visible cortex near the entry to measure surface sag')
    observed = np.array([z for z, _ in rows]); preop = np.array([t for _, t in rows])
    return {'sagMm': float(np.median(preop - observed)), 'columns': len(rows)}


def cmd_select(args):
    manifest = load_manifest(args.manifest)
    if _is_v2_manifest(manifest):
        case_key = _resolve_case_key(manifest, args.case)
        config_digest = file_sha256(INTEGRATED_CONFIGURATION) if INTEGRATED_CONFIGURATION.is_file() else None
        loaded = {}
        for key in ('A', 'B'):
            arm_cfg = manifest['arms'][key]
            live, info, sag_mm, sag_cells = arm_state(arm_cfg)
            truth = Truth(live)
            est = Estimate(truth, NOMINAL, sag_cells, live.frame)
            plan = Plan(est, info['entryTableXY'], info['axisTable'])
            if 'preparedExposureV1' in live.scene.properties:
                admissibility = EngineShaftAdmissibility(live)
                upper_corner = live.scene.points([live.scene.labels.size - 1])[0]
                ext_z = _exterior_z(live.scene, live.frame, float(live.frame.point(upper_corner)[2]))
                from host_resection_plan import line_point

                def _nominal_line_check(row):
                    d = np.asarray(row['direction'], dtype=float)
                    ext_pt = line_point(plan.pivot, d, ext_z)
                    return admissibility.admissible(ext_pt, plan.h_point(d), np.asarray(row['end'], dtype=float), d)

                rows = plan.fan(manifest['controller']['tiltRingsDeg'], line_check=_nominal_line_check)
            else:
                rows = plan.fan(manifest['controller']['tiltRingsDeg'])
            dural_cols = _dural_opening_columns(truth.scene)
            reach = straight_tool_reach(truth.scene, est.tumour, truth.vessel,
                                        ShaftClearance(live).distance,
                                        axis=info['axisTable'],
                                        cone_deg=manifest['controller']['tiltRingsDeg'][-1],
                                        dural_columns=dural_cols,
                                        rigid_is_distance=True)
            info.update(name=arm_cfg['name'],
                        nominalPlan=plan.summary(),
                        nominalLines=len(rows),
                        nominalTotalFanLines=plan.last_fan_total,
                        nominalAdmissibleFanFraction=(len(rows) / plan.last_fan_total) if plan.last_fan_total else 0.,
                        nominalStraightToolReach=reach,
                        entryRas=live.frame.ras_point(plan.surface),
                        tumourMm3=float(truth.tumour.sum()) * float(truth.scene.voxel_mm3),
                        plannedExtentMm3=float(truth.planned_extent().sum()) * float(truth.scene.voxel_mm3),
                        hasTracts=truth.has_tracts,
                        preparationRemovedMm3=float(len(truth.prepared_removed)) * float(truth.scene.voxel_mm3))
            loaded[key] = (live, info)
        verify_matched_arms(loaded['A'][1], loaded['B'][1], expected_config_digest=config_digest)
        a_info, b_info = loaded['A'][1], loaded['B'][1]
        sep = math.dist(a_info['entryRas'], b_info['entryRas'])
        a_axis_ras = np.asarray(loaded['A'][0].frame.rotation @ np.asarray(a_info['axisTable']), float)
        b_axis_ras = np.asarray(loaded['B'][0].frame.rotation @ np.asarray(b_info['axisTable']), float)
        angle = math.degrees(math.acos(np.clip(np.dot(a_axis_ras, b_axis_ras), -1, 1)))
        arms = {
            'schema': 'resectionlab.approach-comparison-arms.v2',
            'protocolId': manifest['id'],
            'case': case_key,
            'caseId': manifest['case']['id'],
            'A': a_info, 'B': b_info,
            'entrySeparationMm': sep,
            'axisAngleDeg': angle,
            'configurationDigest': config_digest,
            'codeFingerprint': code_fingerprint(),
            'nominalStraightToolReachDescription': STRAIGHT_TOOL_REACH_DESCRIPTION,
            'planAxisProjectionDescription': PLAN_AXIS_PROJECTION_DESCRIPTION,
            'gitCommit': git_commit(),
        }
        out = Path(args.output) / case_key; out.mkdir(parents=True, exist_ok=True)
        (out / 'arms.json').write_text(json.dumps(arms, indent=1))
        print(json.dumps({k: v for k, v in arms.items()
                          if k in ('A', 'B', 'entrySeparationMm', 'axisAngleDeg', 'configurationDigest', 'gitCommit',
                                   'nominalStraightToolReachDescription', 'planAxisProjectionDescription')},
                         indent=1, default=str))
        return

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


def _v2_distribution(truth, dist_cfg):
    from resectionlab.surgical_operator_env import TruthDistribution
    lesion_labels = tuple(r['id'] for r in truth.scene.regions if r['material'] == 'tumor')
    bg = next((r['id'] for r in truth.scene.regions if r['name'] == 'Cerebral white matter'),
              next(r['id'] for r in truth.scene.regions if r['material'] == 'soft_tissue'))
    tract_shift = (tuple(map(tuple, dist_cfg['tractShift']))
                   if truth.has_tracts and isinstance(dist_cfg.get('tractShift'), list) else ((0, 1.0),))
    return TruthDistribution(lesion_labels=lesion_labels, background_label=bg,
                             lesion_shift=tuple(map(tuple, dist_cfg['lesionShift'])),
                             tract_shift=tract_shift,
                             registration_sd_mm=dist_cfg['registrationSdMm'],
                             registration_max_mm=dist_cfg['registrationMaxMm'])


def cmd_run(args):
    from resectionlab.surgical_operator_env import TruthDistribution
    manifest = load_manifest(args.manifest)
    v2 = _is_v2_manifest(manifest)
    case_key = _resolve_case_key(manifest, args.case) if v2 else args.case
    out = Path(args.output) / case_key
    arms = json.loads((out / 'arms.json').read_text())
    arm = arms[args.arm]
    dist_cfg = manifest['truthDistribution']
    modulus_scale = getattr(args, 'modulus_scale', None)
    if v2:
        arm_cfg = manifest['arms'][args.arm]
        config_digest = file_sha256(INTEGRATED_CONFIGURATION) if INTEGRATED_CONFIGURATION.is_file() else None
        verify_matched_arms(arms['A'], arms['B'], expected_config_digest=config_digest)
        live, info, sag_mm, sag_cells = arm_state(arm_cfg, modulus_scale=modulus_scale)
        if modulus_scale is None and live.engine.state_id != arm['surveyStateId']:
            raise ValueError('The surveyed arm state differs from the one in arms.json')
        truth = Truth(live)
        planned_extent = truth.planned_extent()
        distribution = _v2_distribution(truth, dist_cfg)
        tilts = manifest['controller']['tiltRingsDeg']
        dural_cols = _dural_opening_columns(truth.scene)
        d_rigid_clear = ShaftClearance(live).distance
        reach_cache = {}
        dural_aim_ras, dural_radius = info['duralAimRasMm'], info['duralRadiusMm']
    else:
        case_cfg = manifest['cases'][args.case]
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
        tilts = manifest['approachSelection']['controller']['tiltRingsDeg']
        dural_cols = d_rigid_clear = reach_cache = dural_aim_ras = dural_radius = None
    common = live.engine.clone()
    before = snapshot(common, truth, planned_extent)
    shared_admissibility = (EngineShaftAdmissibility(episode(common))
                            if v2 and 'preparedExposureV1' in common.scene.properties else None)
    fingerprint = code_fingerprint()
    commit = git_commit()
    for seed in parse_seeds(args.seeds):
        suffix = f'-scale-{modulus_scale:g}' if modulus_scale is not None else ''
        path = out / f'arm-{args.arm}-seed-{seed:03d}{suffix}.json'
        if path.exists():
            print('skip', path.name, flush=True); continue
        start = perf_counter()
        engine = common.clone()
        run_live = episode(engine)
        sample = distribution.sample(seed)
        if v2 and not truth.has_tracts:
            sample['tractShiftCells'] = None
        estimate = Estimate(truth, sample, sag_cells, run_live.frame)
        if v2:
            reach_key = int(sample['lesionShiftCells'])
            if reach_key not in reach_cache:
                reach_cache[reach_key] = straight_tool_reach(
                    truth.scene, estimate.tumour, truth.vessel, d_rigid_clear,
                    axis=arm['axisTable'], cone_deg=tilts[-1],
                    dural_columns=dural_cols, rigid_is_distance=True)
            straight_reach = reach_cache[reach_key]
        else:
            straight_reach = None
        try:
            plan = Plan(estimate, arm['entryTableXY'], arm['axisTable'])
        except ValueError as error:
            result = {'stopReason': 'plan-refused: ' + str(error)}
        else:
            controller = Controller(run_live, truth, plan, manifest['budgets'], len(before['removed']),
                                    admissibility=shared_admissibility)
            controller.run(tilts)
            result = evaluate(engine, truth, planned_extent, before, controller,
                              dural_aim_ras=dural_aim_ras, dural_radius_mm=dural_radius,
                              straight_reach=straight_reach)
            result['plan'] = plan.summary()
            result['actionList'] = engine.actions[len(common.actions):]
            result['finalStateId'] = engine.state_id
        result.update(schema=('resectionlab.approach-comparison-run.v2' if v2
                              else 'resectionlab.approach-comparison-run.v1'),
                      case=case_key, arm=args.arm, armName=arm['name'], seed=seed, truthSample=sample,
                      wallSeconds=perf_counter() - start,
                      commonStateId=(arm['surveyStateId'] if v2 else arms['surveyStateId']),
                      codeFingerprint=fingerprint, gitCommit=commit,
                      observationContract='operator estimate and navigation only; '
                      'evaluation fields are privileged and computed after the arm ended')
        if v2:
            result.update(package=manifest['arms'][args.arm]['package'],
                          configurationDigest=info['configurationDigest'],
                          effectiveDeclarations=info['effectiveDeclarations'],
                          modulusScale=(float(modulus_scale) if modulus_scale is not None else 1.0))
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
    if row.get('schema') == 'resectionlab.approach-comparison-run.v2':
        v2_keys = ('targetResidualFraction', 'preparationRemovedMm3', 'vesselEncounters', 'sparedContacts',
                   'minVesselApproachMm', 'activeVesselWounds', 'severedVesselConnections',
                   'peakHex8DisplacementMm', 'finalHex8DisplacementMm', 'strainContusedCells', 'strainTearEvents',
                   'hex8PeakTensileStrain', 'hex8PeakCompressiveStrain', 'hex8PeakShearStrain',
                   'fluidPresentMm3', 'bloodShareAtEnd', 'tipUnderLiquidSeconds',
                   'shaftContactsWithExposureBodies', 'maxDepthAlongAxisMm', 'admissibleFanFraction')
        for k in v2_keys:
            flat[k] = row.get(k)
        op = row.get('operatorObservable') or {}
        for k in ('operatorTargetRemovedMm3', 'operatorTargetResidualMm3', 'operatorTargetResidualFraction',
                  'operatorMaxDepthAlongAxisMm', 'operatorMinVesselApproachMm'):
            flat[k] = op.get(k)
        sr = op.get('straightToolReach') or {}
        flat['operatorStraightToolReachMm3'] = sr.get('reachableMm3')
        flat['operatorStraightToolReachFraction'] = sr.get('reachableFraction')
        vis = op.get('visibility') or {}
        flat['closureWallCells'] = vis.get('wallCells')
        flat['closureWallSeeableFraction'] = vis.get('wallSeeableFraction')
        flat['closureAxialSeenFraction'] = vis.get('axialSeenFraction')
        flat['closureFourDirSeenFraction'] = vis.get('fourDirSeenFraction')
        flat['closureVisibleLiquidMm3'] = vis.get('visibleLiquidMm3')
        flat['closureTintBloodShareUpperBound'] = vis.get('tintBloodShareUpperBound')
    for region in ('Cerebral cortex', 'Cerebral white matter', 'Deep gray matter'):
        flat['removed ' + region] = row.get('removedByRegionMm3', {}).get(region, 0.)
    flat['removed tract-owner cells'] = sum(v for k, v in row.get('removedByRegionMm3', {}).items() if k.endswith('(tract)'))
    harm = row.get('tractMembershipRemovalMm3') or {}
    if harm.get('status') != 'UNKNOWN':
        for family, value in harm.items():
            if isinstance(value, dict) and 'insideTargetMm3' in value:
                flat[f'{family} inside lesion'] = value['insideTargetMm3']
                flat[f'{family} outside lesion'] = value['outsideTargetMm3']
    flat['vessel events'] = len(row.get('vesselEvents') or ())
    flat['lines blocked by exposure or tool contact'] = sum(v for k, v in (row.get('refusalCounts') or {}).items()
                                                           if k.startswith('access '))
    return flat


def _paired_diffs(by, seeds, names):
    paired = {}
    for n in names:
        diffs = []
        for s in seeds:
            va, vb = by[('A', s)].get(n), by[('B', s)].get(n)
            if va is None and vb is None:
                continue
            diffs.append((0. if vb is None else vb) - (0. if va is None else va))
        paired[n] = _q(diffs)
    return paired


def cmd_summarize(args):
    out = Path(args.output)
    summary = {}
    for case_dir in sorted(p for p in out.iterdir() if p.is_dir() and (p / 'arms.json').exists()):
        rows = [json.loads(p.read_text()) for p in sorted(case_dir.glob('arm-*-seed-*.json'))
                if '-scale-' not in p.name and p.name.split('seed-')[1][:3].isdigit()
                and int(p.name.split('seed-')[1][:3]) > 0]
        groups = {}
        refusal_totals = {}
        for row in rows:
            key = row['arm'] + ('-control' if row['seed'] > 8 else '')
            groups.setdefault(key, []).append(row)
            counts = refusal_totals.setdefault(key, {})
            for rk, rv in (row.get('refusalCounts') or {}).items():
                counts[rk] = counts.get(rk, 0) + int(rv)
        arms_meta = json.loads((case_dir / 'arms.json').read_text())
        case = {'arms': arms_meta, 'groups': {}, 'refusalTotalsByGroup': refusal_totals,
                'v2': any(r.get('schema') == 'resectionlab.approach-comparison-run.v2' for r in rows)}
        for key, members in sorted(groups.items()):
            flats = [flatten(r) for r in members]
            names = sorted({k for f in flats for k in f})
            stop_counts = {}
            for r in members:
                sr = r['stopReason']
                stop_counts[sr] = stop_counts.get(sr, 0) + 1
            case['groups'][key] = {
                'seeds': [r['seed'] for r in members],
                'stopReasons': sorted(stop_counts),
                'stopReasonCounts': stop_counts,
                'outcomes': {n: _q([f.get(n) for f in flats]) for n in names}}
        # Paired differences B - A by seed, and the negative control spread (A seeds 9-16 minus A seeds 1-8).
        by = {(r['arm'], r['seed']): flatten(r) for r in rows}
        paired = {}
        seeds = sorted({s for a, s in by if a == 'A' and 1 <= s <= 8} & {s for a, s in by if a == 'B'})
        if seeds:
            names = sorted({k for s in seeds for k in by[('A', s)]})
            paired = _paired_diffs(by, seeds, names)
        case['pairedDifferenceBminusA'] = paired
        controls = {}
        for arm in ('A', 'B'):
            control = sorted(s for a, s in by if a == arm and s > 8)
            ref = sorted(s for a, s in by if a == arm and 1 <= s <= 8)
            if not control or not ref:
                continue
            names = sorted({k for s in ref for k in by[(arm, s)]})
            ctrl_arm = {}
            for n in names:
                c_vals = [by[(arm, s)].get(n) for s in control if by[(arm, s)].get(n) is not None]
                r_vals = [by[(arm, s)].get(n) for s in ref if by[(arm, s)].get(n) is not None]
                pair_vals = [(by[(arm, c)].get(n) or 0.) - (by[(arm, r)].get(n) or 0.)
                             for c, r in zip(control, ref)
                             if by[(arm, c)].get(n) is not None or by[(arm, r)].get(n) is not None]
                if not c_vals or not r_vals:
                    ctrl_arm[n] = {'medianDifference': None, 'pairedLikeDifference': None}
                else:
                    ctrl_arm[n] = {'medianDifference': float(np.median(c_vals) - np.median(r_vals)),
                                   'pairedLikeDifference': _q(pair_vals)}
            controls[arm] = ctrl_arm
        if controls:
            case['negativeControlByArm'] = controls
            names = sorted({n for rows_ in controls.values() for n in rows_})
            case['negativeControl'] = {}
            for n in names:
                rows_ = [c[n] for c in controls.values() if n in c and c[n]['medianDifference'] is not None]
                if not rows_:
                    case['negativeControl'][n] = {'spread': None, 'pairedLikeRange': None, 'exceedsChance': None}
                    continue
                spread = max(max(abs(r['medianDifference']),
                                 *([abs(r['pairedLikeDifference']['q1']), abs(r['pairedLikeDifference']['q3'])]
                                   if r['pairedLikeDifference'] else [0.])) for r in rows_)
                lows = [r['pairedLikeDifference']['min'] for r in rows_ if r['pairedLikeDifference']]
                highs = [r['pairedLikeDifference']['max'] for r in rows_ if r['pairedLikeDifference']]
                paired_n = case['pairedDifferenceBminusA'].get(n)
                case['negativeControl'][n] = {
                    'spread': spread, 'pairedLikeRange': [min(lows), max(highs)] if lows else None,
                    'exceedsChance': None if paired_n is None else bool(abs(paired_n['median']) > spread)}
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

V2_TRUTH_TABLE = (
    ('targetRemovedMm3', 'Lesion-estimate removed (truth, removalFieldV1), mm3', 'min', 'model estimate (FLAIR) + removalFieldV1'),
    ('targetResidualMm3', 'Lesion-estimate residual (truth), mm3', 'max', 'model estimate (FLAIR) + removalFieldV1'),
    ('targetResidualFraction', 'Lesion-estimate residual fraction (truth)', 'max', 'model estimate (FLAIR) + removalFieldV1'),
    ('nonTargetRemovedMm3', 'Non-target removed (truth, excl. kerf), mm3', 'max', 'model estimate (T1CE) + removalFieldV1'),
    ('removed Cerebral cortex', '  cortex removed, mm3', 'max', 'model estimate (T1CE) + removalFieldV1'),
    ('removed Cerebral white matter', '  white matter removed, mm3', 'max', 'model estimate (T1CE) + removalFieldV1'),
    ('peakHex8DisplacementMm', 'Peak Hex8 displacement, mm', 'max', 'assumed mechanics (Hex8 rev 4)'),
    ('finalHex8DisplacementMm', 'Final Hex8 displacement, mm', 'max', 'assumed mechanics (Hex8 rev 4)'),
    ('strainContusedCells', 'Strain-injury contused cells', 'max', 'assumed mechanics (Hex8 rev 4)'),
    ('strainTearEvents', 'Strain-injury tear events', 'max', 'assumed mechanics (Hex8 rev 4)'),
    ('minVesselApproachMm', 'Min approach to vessel estimate (physical tip), mm', 'min', 'model estimate (TOF) + physical path'),
    ('sparedContacts', 'Vessel/membrane contacts spared', 'max', 'engine cusa_contact ledger'),
    ('vesselEncounters', 'Vessel cells encountered', 'max', 'engine vesselEncounters ledger'),
    ('vesselCellsRemovedMm3', 'Vessel cells removed, mm3', 'max', 'model estimate (TOF) + engine removed'),
    ('vessel events', 'Vessel wall events', 'max', 'engine vessel events'),
    ('bloodLossMm3', 'Modelled blood loss, mm3', 'max', 'assumed bleeding ledger'),
    ('activeVesselWounds', 'Open vessel wounds at end', 'max', 'assumed bleeding ledger'),
    ('fluidPresentMm3', 'Liquid present at end, mm3', 'max', 'assumed fluid law rev 4'),
    ('bloodShareAtEnd', 'Liquid blood share at end (body ledger)', 'max', 'assumed fluid law rev 4'),
    ('tipUnderLiquidSeconds', 'Time with tip under liquid, s', 'max', 'assumed fluid law rev 4 + tip trace'),
    ('shaftContactsWithExposureBodies', 'Shaft contacts with exposure bodies', 'max', 'engine collision ledger'),
    ('maxDepthAlongAxisMm', 'Max depth along axis (physical tip), mm', 'max', 'physical path'),
    ('corridorBrainBeforeLesionMm', 'Brain before true lesion on axis, mm', 'max', 'model estimate (T1CE/FLAIR)'),
)

V2_OPERATOR_TABLE = (
    ('operatorTargetRemovedMm3', 'Lesion-estimate removed (operator belief), mm3', 'min', 'shifted estimate + reported path'),
    ('operatorTargetResidualMm3', 'Lesion-estimate residual (operator belief), mm3', 'max', 'shifted estimate + reported path'),
    ('operatorTargetResidualFraction', 'Lesion-estimate residual fraction (operator belief)', 'max', 'shifted estimate + reported path'),
    ('operatorMaxDepthAlongAxisMm', 'Max depth along axis (operator belief), mm', 'max', 'reported path'),
    ('admissibleFanFraction', 'Admissible fraction of fan lines', 'min', 'shifted estimate + navigation'),
    ('operatorStraightToolReachMm3', 'Sampled CUSA reach with clearance, mm3 of lesion estimate', 'min', 'shifted estimate + dural window + modeled obstacles'),
    ('operatorStraightToolReachFraction', 'Sampled CUSA reach with clearance, fraction of lesion estimate', 'min', 'shifted estimate + dural window + modeled obstacles'),
    ('closureWallCells', 'Cavity wall cells at end', 'max', 'closure-readiness rev 3'),
    ('closureAxialSeenFraction', 'Wall coverage: axial view (with liquid)', 'min', 'closure-readiness rev 3'),
    ('closureFourDirSeenFraction', 'Wall coverage: up to 4 admissible views (with liquid)', 'min', 'closure-readiness rev 3'),
    ('closureWallSeeableFraction', 'Wall seeable fraction (37 directions, geometry)', 'min', 'closure-readiness rev 3'),
    ('operatorMinVesselApproachMm', 'Min approach to vessel estimate (reported tip), mm', 'min', 'model estimate (TOF) + reported path'),
    ('linesWorked', 'Lines worked', 'min', 'operator controller'),
    ('simulatedSeconds', 'Simulated time, s', 'max', 'engine clock'),
    ('actions', 'Engine actions', 'max', 'engine actions'),
    ('wallSeconds', 'Engine wall time, s', 'max', 'host wall clock'),
)


def _cell(q, worst, fmt=',.1f'):
    if q is None:
        return 'n/a'
    if fmt == '.3f':
        return f"{q['median']:.3f} [{q['q1']:.3f}–{q['q3']:.3f}] {q[worst]:.3f}"
    return f"{q['median']:,.1f} [{q['q1']:,.1f}–{q['q3']:,.1f}] {q[worst]:,.1f}"


def _render_table_rows(data, groups, rows_spec, with_provenance=False):
    header_prov = ' | Provenance' if with_provenance else ''
    sep_prov = ' | ---' if with_provenance else ''
    lines = ['| Outcome | ' + ' | '.join(groups) + ' | B − A paired median [IQR] | chance spread (control range); * exceeds' + header_prov + ' |',
             '| --- | ' + ' | '.join('---:' for _ in groups) + ' | ---: | ---:' + sep_prov + ' |']
    for item in rows_spec:
        key, label, worst = item[:3]
        prov = item[3] if with_provenance else None
        fmt = '.3f' if 'Fraction' in key or 'Share' in key else ',.1f'
        row = [_cell(data['groups'][g]['outcomes'].get(key), worst, fmt) for g in groups]
        paired = data.get('pairedDifferenceBminusA', {}).get(key)
        control = data.get('negativeControl', {}).get(key)
        if control is None or control['pairedLikeRange'] is None:
            spread = 'n/a'
        elif fmt == '.3f':
            spread = (f"±{control['spread']:.3f} ({control['pairedLikeRange'][0]:+.3f} to {control['pairedLikeRange'][1]:+.3f})"
                      + (' *' if control['exceedsChance'] else ''))
        else:
            spread = (f"±{control['spread']:,.1f} ({control['pairedLikeRange'][0]:+,.1f} to {control['pairedLikeRange'][1]:+,.1f})"
                      + (' *' if control['exceedsChance'] else ''))
        if paired is None:
            pq = 'n/a'
        elif fmt == '.3f':
            pq = f"{paired['median']:+.3f} [{paired['q1']:+.3f} to {paired['q3']:+.3f}]"
        else:
            pq = f"{paired['median']:+,.1f} [{paired['q1']:+,.1f} to {paired['q3']:+,.1f}]"
        prov_col = f' | {prov}' if with_provenance else ''
        lines.append(f'| {label} | ' + ' | '.join(row) + f' | {pq} | {spread}{prov_col} |')
    return lines


def render(summary):
    lines = []
    for case, data in summary.items():
        groups = list(data['groups'])
        if data.get('v2'):
            lines += [f'## {case}', '', 'median [IQR] worst', '',
                      '### Table 1: Hidden-truth and engine-ledger quantities', '']
            lines += _render_table_rows(data, groups, V2_TRUTH_TABLE, with_provenance=True)
            lines += ['', '### Table 2: Operator-observable quantities', '']
            lines += _render_table_rows(data, groups, V2_OPERATOR_TABLE, with_provenance=True)
            lines += ['', '### Tract and functional outcomes', '',
                      f'- Tract-membership removal: **UNKNOWN** (no streamlines or tract estimate exist on {case}).',
                      '- Functional outcome: **UNKNOWN** (no functional mapping exists).',
                      '- Preparation volume excluded from operator removal: '
                      f"A={data['arms'].get('A', {}).get('preparationRemovedMm3', 'n/a')} mm3, "
                      f"B={data['arms'].get('B', {}).get('preparationRemovedMm3', 'n/a')} mm3 (assumed kerf).",
                      '']
        else:
            lines += [f'## {case}', '', 'median [IQR] worst', '']
            lines += _render_table_rows(data, groups, TABLE, with_provenance=False)
            lines.append('')
        for g in groups:
            counts = data['groups'][g].get('stopReasonCounts') or {}
            lines.append(f"- {g} stop reasons: " + ', '.join(f'{k} ({v})' for k, v in sorted(counts.items())))
            refs = (data.get('refusalTotalsByGroup') or {}).get(g) or {}
            if refs:
                lines.append(f"- {g} refusal/partial counts: " + ', '.join(f'{k}: {v}' for k, v in sorted(refs.items())))
        lines.append('')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    select = sub.add_parser('select'); select.add_argument('case'); select.add_argument('--output', required=True)
    select.add_argument('--manifest', type=Path, default=MANIFEST)
    run = sub.add_parser('run'); run.add_argument('case'); run.add_argument('--arm', choices=('A', 'B'), required=True)
    run.add_argument('--seeds', required=True); run.add_argument('--output', required=True)
    run.add_argument('--manifest', type=Path, default=MANIFEST)
    run.add_argument('--modulus-scale', type=float, default=None)
    summarize = sub.add_parser('summarize'); summarize.add_argument('--output', required=True)
    summarize.add_argument('--manifest', type=Path, default=MANIFEST)
    args = parser.parse_args()
    try:
        {'select': cmd_select, 'run': cmd_run, 'summarize': cmd_summarize}[args.command](args)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
