"""Opt-in wall-loss breach (``vesselWallLossRevision: 1``) on the generated pial coupon of the complication test.

Generated geometry only (test_surgical_fluid_complication). From the carved pit (0.7 mm of tissue left over the
lumen), the CUSA dwells on the vessel wall. Without the declaration nothing bleeds: the removed wall cells are
ignored by the flow (or, with local wall support, take the path's flow edge out of the graph). With it, the removed owned wall opens a lateral orifice inside the declared
hydraulic arc: blood enters the pit through the removed wall, the Frazier takes it and bipolar at the rim seals
it. The sparing amplitude still spares: a dwell at 0.3 takes no wall dose and opens nothing.
"""
import pytest

from resectionlab import surgical_vascular_graph as graph
from resectionlab import surgical_vessel_lumen as lumen
from resectionlab.surgical_resection_assessment import _visible_field
from test_surgical_fluid_complication import (bipolar, carved, checkpoint, field_columns, frazier, inspect, ledger,  # noqa: F401
                                              pose, run)

WALL = (-8., 60., 81.7)


def declare(engine):
    return engine.step({'slot': 'right', 'operation': 'configure', 'vesselWallLossRevision': 1, 'duration': .1})


def dwell(amplitude, seconds):
    settings = {'amplitude': amplitude, 'aspiration': .5, 'irrigation': 2.}
    return [{'slot': 'right', 'operation': 'exchange', 'instrument': 'cusa'},
            {'slot': 'right', 'operation': 'place', 'pose': pose(WALL[0], WALL[1], 86.4)},
            {'slot': 'right', 'operation': 'activate', 'parameters': settings},
            {'slot': 'right', 'operation': 'move', 'pose': pose(*WALL)},
            {'slot': 'right', 'operation': 'apply', 'duration': seconds, 'parameters': settings, 'pose': pose(*WALL)},
            {'slot': 'right', 'operation': 'deactivate'},
            {'slot': 'right', 'operation': 'move', 'pose': pose(WALL[0], WALL[1], 86.4)},
            {'slot': 'right', 'operation': 'withdraw'}]


def admitted(engine):
    result = declare(engine)
    if result['status'] != 'accepted':
        assert result['reason'] in ('Unsupported action fields',), result
        pytest.skip('surgical_engine does not admit vesselWallLossRevision (engine hunk pending)')


def test_without_the_declaration_a_failed_wall_opens_no_bleed(carved):
    engine = checkpoint(carved)
    run(engine, dwell(1., 2.))
    assert engine.state['cusaV4']['sparedFailures']
    assert not engine.state['sources'] and 'lateralBreaches' not in engine.state[lumen.PROPERTY]


def test_the_sparing_amplitude_still_spares_the_wall_under_the_declaration(carved):
    engine = checkpoint(carved)
    admitted(engine)
    run(engine, dwell(.3, 3.))
    assert not engine.state['cusaV4']['sparedFailures'] and not engine.state['sources']
    assert not engine.state[lumen.PROPERTY].get('lateralBreaches')


def test_a_cusa_breach_of_the_wall_bleeds_into_the_pit_and_is_cleared_and_sealed(carved):
    engine = checkpoint(carved)
    start = len(engine.actions)
    admitted(engine)
    run(engine, dwell(1., 2.))
    breach = engine.state[lumen.PROPERTY]['lateralBreaches']['path-0']
    assert breach['mechanism'] == 'wall-loss' and breach['port'] and 0. < breach['openingRadiusMm'] <= .4
    assert not lumen.unsupported_flow_edges(engine)
    source, = engine.state['sources']
    assert source.get('lumenLateral') and source['lumenSegment'] == 'path-0'
    columns = field_columns(engine.scene)
    for _ in range(6):
        run(engine, inspect(1.))
    full = ledger(engine)
    assert full['inMm3']['woundQ'] > 5.
    assert _visible_field(engine, columns, 0)['obscuredColumns'] > 0
    run(engine, frazier())
    assert ledger(engine)['outMm3']['suctionQ'] > 0.
    run(engine, bipolar(points=((-8., 60.),), z=81.7))
    port, = [p for p in graph.consequence_evidence(engine)['segments']['path-0']['wounds']]
    assert port['sealFraction'] == 1.
    sealed = ledger(engine)['inMm3']['woundQ']
    run(engine, inspect(1.))
    assert ledger(engine)['inMm3']['woundQ'] == sealed
    identity = engine.state_id
    assert checkpoint(engine).state_id == identity
    replayed = checkpoint(carved)
    run(replayed, engine.actions[start:])
    assert replayed.state_id == identity
