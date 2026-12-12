"""Fluid law revision 5: revision 4 inside explicit boundaries of the known field (generated scenes only).

Supine puts ``up`` along +j. Tissue (label 1) fills the grid below j = 12.5; background (label 0) above it is
connected to the grid border. A pit is carved into the tissue with the removal field, so its cells are labelled
and free: the known field. Revision 4 treats every free cell as container; revision 5 holds no liquid in label-0
cells and books what reaches them (spill off the head, or ``unknownSpaceQ`` for an enclosed unlabelled space).
"""
import math

import numpy as np
import pytest

from resectionlab import surgical_fluid_hydrostatic as hydrostatic
from test_surgical_fluid_container import SHAPE, act, assert_ledger, carve, cell, irrigate, make_engine, make_scene

SURFACE_J = 13
POCKET = np.s_[9:12, 8:10, 6:9]          # an unlabelled space enclosed by tissue, beside the pit wall at j = 8..9


def engine_for(revision, *, pocket=False, finite=False, additional_free=()):
    labels_free = [np.s_[:, SURFACE_J:, :], *additional_free]
    if pocket:
        labels_free.append(POCKET)
    engine = make_engine(make_scene(labels_free), revision=revision)
    if finite:
        hydrostatic.configure(engine, 5, boundary_revision=2)
    carve(engine, (5.5, 5.5, 5.5), (8.5, SURFACE_J - .5, 8.5))     # cells i, k 6..8, j 6..12: 63 mm^3
    return engine


def settle(engine, ticks=60):
    for _ in range(ticks):
        act(engine, 'inspect', duration=.05)


def out(engine, kind):
    return hydrostatic.ledger_v4(engine)['outMm3'].get(kind, 0.)


def test_revision_5_declares_its_boundary_and_books_a_new_out_kind():
    engine = engine_for(5)
    law = engine.state[hydrostatic.FIELD]
    assert hydrostatic.container_law(engine.state) and hydrostatic.bounded_law(engine.state)
    assert law['boundaryRevision'] == 1 and law['ledgerV4']['out']['unknownSpaceQ'] == 0
    assert hydrostatic.descriptor(engine)['revision'] == 5
    four = engine_for(4)
    assert not hydrostatic.bounded_law(four.state) and 'unknownSpaceQ' not in four.state[hydrostatic.FIELD]['ledgerV4']['out']


def test_an_enclosed_unlabelled_space_is_an_outlet_of_unknown_content_not_a_container():
    for revision in (4, 5):
        engine = engine_for(revision, pocket=True)
        irrigate(engine, cell(7, 6, 7), 30.)
        settle(engine)
        ledger = assert_ledger(engine)
        level = max(b['levelMm'] for b in engine.state[hydrostatic.FIELD]['bodies'])
        pocket = sum(engine.state['fluid'].get(str(cell(i, j, k)), 0.)
                     for i in range(9, 12) for j in range(8, 10) for k in range(6, 9))
        if revision == 4:
            assert pocket > 0. and math.isclose(ledger['heldMm3'], 30.)
        else:
            # The pit holds its two layers below the pocket's floor (j = 7.5); the rest left to the pocket.
            assert pocket == 0. and math.isclose(level, 7.5)
            assert math.isclose(ledger['heldMm3'], 18., abs_tol=1e-3)
            assert math.isclose(out(engine, 'unknownSpaceQ'), 12., abs_tol=1e-3)
            assert out(engine, 'spilledQ') == 0.


def test_a_full_pit_spills_at_its_rim_and_holds_nothing_on_the_background_above():
    engine = engine_for(5)
    irrigate(engine, cell(7, 6, 7), 80.)
    settle(engine)
    ledger = assert_ledger(engine)
    assert math.isclose(ledger['heldMm3'], 63., abs_tol=1e-3)
    assert math.isclose(out(engine, 'spilledQ'), 17., abs_tol=1e-3) and out(engine, 'unknownSpaceQ') == 0.
    held_in_background = sum(v for c, v in engine.state['fluid'].items() if engine.scene.labels.flat[int(c)] == 0)
    assert held_in_background == 0.


def test_liquid_released_in_the_background_above_the_pit_falls_into_it():
    engine = engine_for(5)
    irrigate(engine, cell(7, SURFACE_J + 1, 7), 10.)
    settle(engine)
    ledger = assert_ledger(engine)
    assert math.isclose(ledger['heldMm3'], 10., abs_tol=1e-3)
    assert out(engine, 'spilledQ') == 0. and out(engine, 'unknownSpaceQ') == 0.


def test_revision_5_snapshot_restore_and_replay_ids():
    # Replay re-executes recorded actions only: a declared source bleeds into an enclosed unlabelled well.
    from resectionlab.surgical_engine import SurgicalEngine
    from test_surgical_fluid_container import WELL
    engine = make_engine(make_scene(WELL, sources=[{'id': 'generated-leak', 'cell': cell(7, 5, 7),
                                                     'rateMm3PerSecond': 4., 'coagulationExposure': 1e9,
                                                     'patent': True}]), revision=5)
    if not engine.__dict__['_fluid_v4_recorded']:
        pytest.skip('surgical_engine refuses fluidLawRevision 5 (engine hunk pending): replay not testable')
    act(engine, 'inspect', duration=1.)
    ledger = assert_ledger(engine)
    # The well is enclosed and unlabelled: what the source emits leaves to the unknown space at the law's
    # settling rate (tau = 0.2 s), so only about rate x tau is in it at a time.
    assert ledger['heldMm3'] < 1. and math.isclose(ledger['heldMm3'] + out(engine, 'unknownSpaceQ'), ledger['initialMm3'] + sum(ledger['inMm3'].values()), rel_tol=1e-9)
    assert out(engine, 'spilledQ') == 0.
    record = engine.snapshot()
    assert SurgicalEngine.restore(engine.scene, record).state_id == record['stateId']
    assert engine.replay(engine.actions).state_id == engine.state_id


def test_an_enclosed_unlabelled_space_takes_at_most_its_volume_then_is_a_wall():
    # The pocket (18 cells, 18 mm^3) takes what spills to it up to its own volume (an upper bound, recorded as an
    # assumption); then it is a wall and the pit fills above its floor. Nothing is held in label-0 cells.
    engine = engine_for(5, pocket=True, finite=True)
    irrigate(engine, cell(7, 6, 7), 50.)
    settle(engine, 120)
    ledger = assert_ledger(engine)
    assert math.isclose(out(engine, 'unknownSpaceQ'), 18., abs_tol=1e-3)
    assert math.isclose(ledger['heldMm3'], 32., abs_tol=1e-3) and out(engine, 'spilledQ') == 0.
    space = ledger['unknownSpace']
    assert engine.state[hydrostatic.FIELD]['boundaryRevision'] == 2
    assert space['capacity'] == 'component-volume-upper-bound' and space['trueCapacity'] == 'UNKNOWN'
    (row,) = space['components'].values()
    assert math.isclose(row['fillMm3'], 18., abs_tol=1e-3) and row['capacityMm3'] == 18.
    # Above the pocket's floor (7.5): the pit holds 32 mm^3 over 9 cells a layer from its floor at 5.5.
    assert math.isclose(max(b['levelMm'] for b in engine.state[hydrostatic.FIELD]['bodies']), 5.5 + 32. / 9., abs_tol=1e-3)
    held_in_background = sum(v for c, v in engine.state['fluid'].items() if engine.scene.labels.flat[int(c)] == 0)
    assert held_in_background == 0.
    irrigate(engine, cell(7, 6, 7), 10.)
    settle(engine, 60)
    ledger = assert_ledger(engine)
    assert math.isclose(out(engine, 'unknownSpaceQ'), 18., abs_tol=1e-3)
    assert math.isclose(ledger['heldMm3'], 42., abs_tol=1e-3)
    assert ledger['initialMm3'] + sum(ledger['inMm3'].values()) == ledger['heldMm3'] + sum(ledger['outMm3'].values())


def test_older_boundaries_carry_no_capacity_record_and_revision_1_keeps_its_outlet():
    for revision in (4, 5):
        engine = engine_for(revision, pocket=True)
        irrigate(engine, cell(7, 6, 7), 50.)
        settle(engine, 120)
        law = engine.state[hydrostatic.FIELD]
        assert 'unknownSpaceFillQ' not in law and 'unknownSpace' not in hydrostatic.ledger_v4(engine)
        assert hydrostatic._full_unknown_cells(engine) is None
        if revision == 5:
            assert math.isclose(out(engine, 'unknownSpaceQ'), 32., abs_tol=1e-3)


def test_downhill_pocket_and_second_outlet_fill_without_losing_excess():
    floor_pocket = np.s_[6:7, 4:6, 7:8]
    engine = engine_for(5, pocket=True, finite=True, additional_free=[floor_pocket])
    irrigate(engine, cell(6, 6, 7), 89.)
    settle(engine, 120)
    ledger = assert_ledger(engine)
    assert ledger['diagnosticCount'] == 0
    components = ledger['unknownSpace']['components']
    assert components[str(cell(6, 4, 7))]['fillMm3'] == 2.
    assert components[str(cell(9, 8, 6))]['fillMm3'] == 18.
    assert math.isclose(ledger['heldMm3'], 63., abs_tol=1e-3)
    assert math.isclose(out(engine, 'spilledQ'), 6., abs_tol=1e-3)


def test_disconnected_pools_share_one_pocket_allowance():
    pocket = np.s_[7:9, 6:7, 7:8]
    engine = make_engine(make_scene([pocket]), revision=5)
    hydrostatic.configure(engine, 5, boundary_revision=2)
    for i in (6, 9):
        carve(engine, (i - .5, 5.5, 6.5), (i + .5, 9.5, 7.5))
        irrigate(engine, cell(i, 6, 7), 4.)
    settle(engine, 120)
    ledger = assert_ledger(engine)
    assert ledger['unknownSpace']['components'][str(cell(7, 6, 7))]['fillMm3'] == 2.
    assert ledger['heldMm3'] == 6.
    assert ledger['closedOverflowMm3'] == 0. and out(engine, 'spilledQ') == 0.
    assert len(engine.state[hydrostatic.FIELD]['bodies']) == 2


def test_finite_boundary_is_recorded_and_replays_after_filling_a_pocket():
    from resectionlab.surgical_engine import SurgicalEngine

    pocket = np.s_[7:8, 5:7, 7:8]
    source = {'id': 'generated-leak', 'cell': cell(7, 5, 7), 'rateMm3PerSecond': 1.,
              'coagulationExposure': 1e9, 'patent': True}
    engine = SurgicalEngine(make_scene([pocket], sources=[source]))
    act(engine, 'configure', clockRevision=1)
    act(engine, 'position', position={'preset': 'supine'})
    act(engine, 'configure', steppingRevision=2, worldClockHz=20)
    result = engine.step({'slot': 'left', 'operation': 'configure', 'fluidLawRevision': 5, 'fluidBoundaryRevision': 2})
    if result['reason'] == 'Unsupported action fields':
        pytest.skip('requires the fluid boundary action contract patch')
    assert result['status'] == 'accepted', result
    act(engine, 'inspect', duration=3.)
    ledger = assert_ledger(engine)
    assert ledger['unknownSpace']['components'][str(cell(7, 5, 7))]['fillMm3'] == 2.
    record = engine.snapshot()
    assert SurgicalEngine.restore(engine.scene, record).state_id == record['stateId']
    assert engine.replay(engine.actions).state_id == engine.state_id
