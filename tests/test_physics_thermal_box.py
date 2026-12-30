"""The bounded heat sweep must preserve all dose, heat and publication bytes."""
import pytest

import test_physics_bone as bone


@pytest.mark.parametrize('rate,wet', [(40., 0.), (10., .85)])
def test_thermal_sweep_matches_both_orders_across_edits_and_restore(monkeypatch, rate, wet):
    n, h = 31, .25
    scene = bone.specimen(bone.tool(), [(n*h, bone.SYNTH)], spacing=h, extent=(n*h, n*h))

    def cell(x, y, z):
        return (x*n+y)*n+z

    def run(paths):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w = bone.start(scene, [0., 0., 1.], hz=rate, on=False, wet=wet)
        # Start against the low-Z face. At 10 Hz the law has several
        # substeps. Strong pulses move the front across the scratch halo.
        for i in range(12, 19):
            for j in range(12, 19):
                for k in range(6):
                    w.heat_pulse(cell(i,j,k), (1+i+j+k)*.00002)
        history = []
        centre = cell(15,15,3)
        for tick in range(18):
            if tick == 1:
                w.grid.set_owner(centre, 9)
            if tick == 2:
                w.grid.set_owner(centre, 0)
                w.grid.clear(centre + 1, 2**64-1)
            if tick == 3:
                w.grid.set_journal_limit(1)
                for delta in (-n, n, n*n):
                    w.grid.clear(centre + delta, 2**64-1)
            if tick == 5:
                snap = w.snapshot()
                w.heat_pulse(0, .03)
                w.tick()
                w.restore(snap)
            if tick == 7:
                # A second tip outside the original box forces a new fit
                # or the sparse fallback. Continue diffusing at both sites.
                w.heat_pulse(n**3-1, .012)
            w.tick()
            fields = bone.fields(w)
            history.append((w.digest(), [(key, fields[key]['keys'].tobytes(), fields[key]['rows'].tobytes())
                                          for key in ('temperatureV1', 'coagulationV1') if key in fields]))
        return history

    result = run('')
    assert result[0][1]
    assert result == run('cutting-map-rows') == run('cutting-stream-heat') == run('cutting-map-heat')
    assert result == run('cutting-refit-deposits') == run('cutting-full-box')


def test_hot_wall_moves_inside_and_beyond_the_cached_halo(monkeypatch):
    def run(paths):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        bit = bone.tool(rotaryRevision=3)
        w = bone.start(bone.specimen(bit, [(6., bone.SYNTH)]), [0., 0., 1.25])
        bone.cut.steer(w, 'right', (0., 0., -4.))
        trace = []
        for i in range(56):
            w.tick()
            if i == 31:
                w.restore(w.snapshot())
            trace.append(w.digest())
        assert w.cutting.heat()['peakC'] > 37.
        return trace

    assert run('') == run('cutting-refit-deposits') == run('cutting-full-box')


def test_liquid_cooling_crosses_the_box_boundary_in_both_directions(monkeypatch):
    n = 16
    scene = bone.specimen(bone.tool(), [(n, {**bone.SYNTH, 'liquidCoolingPerS': 2.})],
                          spacing=1., extent=(n, n))

    def cell(x, y, z):
        return (x*n+y)*n+z

    def run(path, flooded=True):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        world = bone.start(scene, [0., 0., 30.], on=False)
        world.fluid.declare([0, n-1, 0, n-1, 0, n-1])
        for i in range(5, 11):
            for j in range(5, 11):
                for k in range(5, 11):
                    world.heat_pulse(cell(i, j, k), .025)
        # One cold, open cell on each side of a conducting face. The far
        # pocket starts outside the initial heat box, against its last halo.
        pockets = [cell(4, 8, 8), cell(8, 13, 8), cell(8, 8, 4)]
        for pos in pockets:
            world.grid.clear(pos, 2**64 - 1)
        if flooded:
            world.fluid.add(world, pockets, [.5] * len(pockets), 'irrigant')
        history = []
        for i in range(10):
            if i == 4:
                world.restore(world.snapshot())
            world.tick()
            heat = world.cutting.heat()
            history.append((world.digest(), heat['cooledJ'], heat['storedJ']))
        return history

    observed = run('')
    assert observed == run('cutting-full-box') == run('cutting-stream-heat')
    assert observed[-1][1] > run('', flooded=False)[-1][1]
