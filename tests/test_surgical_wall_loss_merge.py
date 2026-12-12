"""``vesselWallLossRevision: 2``: one opening per path, one law per vessel, and explicit seal evidence.

Generated geometry only: the pial coupon of test_surgical_fluid_complication (a 0.4 mm lumen ``path-0`` whose
owned wall is one row of vessel cells at y = 60, z = 81).

* A blade breach already holds the path's opening (opened here by the rod law's own record function). Owned wall
  the CUSA removes later is merged into that opening and widens it by the wall-loss widening rule: still one
  opening, the orifice grows, the blood leaves through the removed wall into the pit, the bipolar at the lost wall
  seals the port.
* Electrodes near an opening they cannot reach report the seal UNKNOWN with the reason, never a silent no-effect.
* A removed vessel cell that is not an owned wall cell, of an angiography segment sharing cells with the lumen, opens
  no free-bleed wound under the declaration (a note says why); without the declaration vessel bleeding is unchanged.
"""
from copy import deepcopy

import numpy as np
import pytest

from resectionlab import surgical_embedded_vessels as embedded
from resectionlab import surgical_vascular_graph as graph
from resectionlab import surgical_vessel_bleeding as bleeding
from resectionlab import surgical_vessel_lumen as lumen
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_resection_assessment import _visible_field
from resectionlab.surgical_scene import SurgicalScene
from test_surgical_fluid_complication import (VY, VZ, bipolar, carve, carved, checkpoint, coupon_with_vessel,  # noqa: F401
                                              declarations, field_columns, frazier, inspect, ledger, opened, pose, run)
from test_surgical_vessel_wall_loss import WALL, dwell

PORT = 'vascular:%s:lateral'
UPGRADE_REFUSED = 'VESSEL_WALL_LOSS_UPGRADE_REQUIRES_UNAFFECTED_STATE'


def wall_loss_action(revision):
    return {'slot': 'right', 'operation': 'configure', 'vesselWallLossRevision': revision, 'duration': .1}


def declare_wall_loss(engine, revision=2):
    return run(engine, [wall_loss_action(revision)])[0]


def section_of(engine):
    return next(s for s in engine.scene._vessel_lumen_sections if s.row['id'] == 'path-0')


def blade_breach(engine):
    """The rod law's lateral breach record and port, 1.2 mm from the wall the CUSA will remove."""
    section = section_of(engine)
    lo, hi = section.row['hydraulicArcMm']
    stations = lumen._axial_stations(section.points)
    wall = float(np.interp(WALL[0], section.points[:, 0], stations))
    station = float(np.clip(wall - 1.2, lo + .5, hi - .5))
    element = int(np.clip(np.searchsorted(stations, station) - 1, 0, len(stations) - 2))
    result = embedded._lateral_breach(engine, section, station, lumen._positions(engine, section), None, element, None)
    assert result['flowStatus'] == 'assumed-research'
    return engine.state[lumen.PROPERTY]['lateralBreaches']['path-0']


def lateral_port(engine):
    return graph.initialize(engine)['ports'][PORT % section_of(engine).row['flowEdgeId']]


def test_wall_loss_widens_the_blade_opening_the_path_already_has(carved):
    engine = checkpoint(carved)
    declare_wall_loss(engine)
    breach = deepcopy(blade_breach(engine))
    before = float(lateral_port(engine)['conductanceMm3PerPaS'])
    run(engine, dwell(1., 2.))
    merged = engine.state[lumen.PROPERTY]['lateralBreaches']['path-0']
    assert merged.get('wallLossMerged') and merged['lostCells'] and merged['port']
    assert merged['stationMm'] == breach['stationMm'] and merged['rimOffsetsMm'] == breach['rimOffsetsMm']
    assert merged['openingRadiusMm'] > breach['openingRadiusMm']
    assert float(lateral_port(engine)['conductanceMm3PerPaS']) > before
    assert [p for p in graph.initialize(engine)['ports'] if p.endswith(':lateral')] == [PORT % section_of(engine).row['flowEdgeId']]
    events = engine.state[lumen.PROPERTY]['wallLossEvents']
    assert events[-1]['kind'] == 'vessel_lumen_wall_loss_widened' and events[-1]['mergedInto'] == 'blade'
    assert not lumen.unsupported_flow_edges(engine)
    # The blood leaves through the removed wall into the pit and hides its floor.
    source, = [s for s in engine.state['sources'] if s.get('lumenLateral')]
    outlet = lumen.outlet_cell(engine, source)
    assert outlet is not None and engine.occupancy()[outlet] == 0
    opening = next(row['lateralBreach'] for row in lumen.view(engine)['segments'] if row['id'] == 'path-0')
    assert opening['flowStatus'] == 'assumed-research' and opening['outletCell'] == outlet
    assert opening['modeledFlowMm3PerSecond'] > 0. and opening['sealFraction'] == 0.
    columns = field_columns(engine.scene)
    for _ in range(4):
        run(engine, inspect(1.))
    assert ledger(engine)['inMm3']['woundQ'] > 1.
    assert _visible_field(engine, columns, 0)['obscuredColumns'] > 0
    run(engine, frazier())
    assert ledger(engine)['outMm3']['suctionQ'] > 0.
    # Bipolar at the lost wall (the lip of the hole it left) seals the opening's port.
    run(engine, bipolar(points=((WALL[0], WALL[1]),), z=WALL[2]))
    assert lateral_port(engine)['sealFraction'] == 1.
    opening = next(row['lateralBreach'] for row in lumen.view(engine)['segments'] if row['id'] == 'path-0')
    assert opening['sealFraction'] == 1. and opening['modeledFlowMm3PerSecond'] == 0.
    identity = engine.state_id
    assert checkpoint(engine).state_id == identity


def test_electrodes_near_an_opening_they_cannot_reach_report_the_seal_unknown(carved):
    engine = checkpoint(carved)
    declare_wall_loss(engine)
    run(engine, dwell(1., 2.))
    assert engine.state[lumen.PROPERTY]['lateralBreaches']['path-0']['mechanism'] == 'wall-loss'
    settings = {'jawOpeningMm': .12, 'power': 1.}
    results = run(engine, [{'slot': 'right', 'operation': 'exchange', 'instrument': 'bipolar_forceps'},
                           {'slot': 'right', 'operation': 'place', 'pose': pose(WALL[0], WALL[1], 87.)},
                           {'slot': 'right', 'operation': 'apply', 'pose': pose(WALL[0], WALL[1], 83.3), 'parameters': settings},
                           {'slot': 'right', 'operation': 'apply', 'duration': 1., 'parameters': settings}])
    kinds = [e['kind'] for e in results[-1]['events']]
    assert 'haemostasis_unknown' in kinds and 'no_material_effect' not in kinds
    event = next(e for e in results[-1]['events'] if e['kind'] == 'haemostasis_unknown')
    assert event['status'] == 'UNKNOWN' and event['lumenSegment'] == 'path-0' and 0. < event['gapMm'] <= 2.
    assert lateral_port(engine)['sealFraction'] == 0.


def coupon_with_a_loose_vessel_cell(y=VY):
    """The coupon with one more vessel voxel above the lumen at x = -8 (z = 82): the same angiography segment as the
    owned wall, but not an owned wall cell of path-0."""
    scene = coupon_with_vessel()
    labels = scene.labels.copy()
    origin = np.asarray(scene.affine[:3, 3], int)
    vessel = next(r['id'] for r in scene.regions if r['name'] == 'Generated wall vessel')
    loose = int(np.ravel_multi_index((-8 - origin[0], y - origin[1], VZ + 1 - origin[2]), labels.shape))
    labels.flat[loose] = vessel
    properties = dict(scene.properties)
    properties[bleeding.PROPERTY] = bleeding.declare(labels, scene.regions, scene.affine)
    # The registered pia names the working grid it was registered on: the same grid, one more vessel voxel.
    from types import SimpleNamespace
    from resectionlab import surgical_pial_boundary as pial
    grid = SimpleNamespace(shape=labels.shape, affine=scene.affine, labels=labels)
    properties[pial.PROPERTY] = dict(properties[pial.PROPERTY], workingGridDigest=pial._grid_digest(grid))
    return SurgicalScene(labels, scene.affine, scene.regions, scene.source, properties), loose


def carved_loose(revision=None):
    scene, cell = coupon_with_a_loose_vessel_cell()
    engine = opened(SurgicalEngine(scene))
    run(engine, declarations())
    if revision is not None:
        declare_wall_loss(engine, revision)
    run(engine, carve())
    run(engine, dwell(1., 2.))
    assert cell in set(engine.state['removed'])
    return engine, cell


def test_a_removed_non_owner_cell_of_a_lumen_segment_opens_no_second_wound():
    plain, cell = carved_loose(1)
    shared = bleeding.segment_of(plain.scene, [cell])[0]
    assert shared >= 0 and shared in set(bleeding.segment_of(plain.scene, sorted(section_of(plain).owners)).tolist())
    # Revision 1 still opens a free-bleed wound on the removed cell.
    assert any(cell in w['cells'] for w in plain.state[bleeding.PROPERTY]['wounds'].values())
    assert 'lumenLawNotes' not in plain.state[bleeding.PROPERTY]
    declared, _ = carved_loose(2)
    s = declared.state[bleeding.PROPERTY]
    assert not any(cell in w['cells'] for w in s['wounds'].values())
    note, = [n for n in s['lumenLawNotes'] if n['cell'] == cell]
    assert note['lumenSegments'] == ['path-0'] and 'no free-bleed wound' in note['reason']
    assert checkpoint(declared).state_id == declared.state_id


def test_preexisting_free_bleed_with_only_a_lumen_rim_reports_unknown():
    scene, cell = coupon_with_a_loose_vessel_cell()
    engine = opened(SurgicalEngine(scene))
    run(engine, declarations())
    run(engine, carve())
    x, y, z = scene.points([cell])[0]
    actions = dwell(1., 2.)
    for action in actions:
        if action.get('pose', {}).get('position') == list(WALL):
            action['pose'] = pose(x, y, z + .7)
    run(engine, actions)
    wound = next(w for w in engine.state[bleeding.PROPERTY]['wounds'].values() if cell in w['cells'])
    wound_id = wound['id']
    rim = bleeding._wound_contact_cells(engine, wound)
    assert rim and rim <= section_of(engine).owners
    declare_wall_loss(engine)
    settings = {'jawOpeningMm': .12, 'power': 1.}
    results = run(engine, [{'slot': 'right', 'operation': 'exchange', 'instrument': 'bipolar_forceps'},
                           {'slot': 'right', 'operation': 'place', 'pose': pose(x, y, 87.)},
                           {'slot': 'right', 'operation': 'apply', 'pose': pose(x, y, z + .5), 'parameters': settings},
                           {'slot': 'right', 'operation': 'apply', 'duration': 1., 'parameters': settings}])
    assert any(event['kind'] == 'haemostasis_unknown' and event['woundId'] == wound_id
               and event['status'] == 'UNKNOWN' for event in results[-1]['events'])
    assert engine.state[bleeding.PROPERTY]['wounds'][wound_id]['sealFraction'] == 0.


def test_revision_1_upgrades_before_a_blade_opening_loses_wall(carved):
    engine = checkpoint(carved)
    declare_wall_loss(engine, 1)
    blade_breach(engine)
    before = checkpoint(engine)
    outcome = declare_wall_loss(engine)
    assert outcome['events'][0]['revision'] == 2
    assert outcome['events'][0]['previousRevision'] == 1
    assert engine.actions[-1] == wall_loss_action(2)
    assert engine.state[lumen.PROPERTY]['wallLossRevision'] == 2
    assert engine.state[lumen.PROPERTY]['lateralBreaches'] == before.state[lumen.PROPERTY]['lateralBreaches']
    assert engine.state[lumen.PROPERTY]['wallLossScannedRemoved'] == before.state[lumen.PROPERTY]['wallLossScannedRemoved']
    assert declare_wall_loss(before)['stateId'] == engine.state_id


def assert_upgrade_refused(engine, reason):
    before = engine.state_id
    n_actions = len(engine.actions)
    result = engine.step(wall_loss_action(2))
    assert result['status'] == 'rejected' and result['reasonCode'] == UPGRADE_REFUSED
    assert reason in result['reason']
    assert engine.state_id == before and len(engine.actions) == n_actions


@pytest.mark.parametrize('mechanism', [None, 'wall-loss'], ids=['blade-breach', 'wall-loss-breach'])
def test_revision_1_cannot_upgrade_after_an_existing_breach_loses_wall(carved, mechanism):
    engine = checkpoint(carved)
    declare_wall_loss(engine, 1)
    if mechanism is None:
        blade_breach(engine)
    run(engine, dwell(1., 2.))
    section = section_of(engine)
    assert lumen._removed_owners(engine, section)
    breach = engine.state[lumen.PROPERTY]['lateralBreaches']['path-0']
    assert 'wallLossMerged' not in breach
    assert breach.get('mechanism') == mechanism
    assert_upgrade_refused(engine, 'an existing lateral breach has lost wall owners')


def test_revision_1_cannot_upgrade_after_a_shared_segment_loses_a_non_owner():
    engine, _ = carved_loose(1)
    assert_upgrade_refused(engine, 'a shared angiography segment has a removed non-owner')


def test_revision_1_cannot_upgrade_with_an_open_wound_without_a_compatible_rim():
    scene, cell = coupon_with_a_loose_vessel_cell(VY + 4)
    engine = opened(SurgicalEngine(scene))
    declare_wall_loss(engine, 1)
    engine.state['removed'] = [cell]
    bleeding._scan_vessel_injury(engine, bleeding.initialize(engine))
    wound, = engine.state[bleeding.PROPERTY]['wounds'].values()
    assert not bleeding._wound_contact_cells(engine, wound)
    assert_upgrade_refused(engine, 'an open free-bleed wound lacks a compatible rim')
