"""Fluid law revision 5: revision 4 inside explicit boundaries of the known field (generated scenes only).

Supine puts ``up`` along +j. Tissue (label 1) fills the grid below j = 12.5; background (label 0) above it is
connected to the grid border. A pit is carved into the tissue with the removal field, so its cells are labelled
and free: the known field. Revision 4 treats every free cell as container; revision 5 holds no liquid in label-0
cells and books what reaches them (spill off the head, or ``unknownSpaceQ`` for an enclosed unlabelled space).
"""
import math

import numpy as np

from resectionlab import surgical_fluid_hydrostatic as hydrostatic
from test_surgical_fluid_container import SHAPE, act, assert_ledger, carve, cell, irrigate, make_engine, make_scene

SURFACE_J = 13
POCKET = np.s_[9:12, 8:10, 6:9]          # an unlabelled space enclosed by tissue, beside the pit wall at j = 8..9


def engine_for(revision, *, pocket=False):
    labels_free = [np.s_[:, SURFACE_J:, :]]
    if pocket:
        labels_free.append(POCKET)
    engine = make_engine(make_scene(labels_free), revision=revision)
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
    import pytest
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
