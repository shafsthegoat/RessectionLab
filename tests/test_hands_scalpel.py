"""Hands strokes on a native scalp coupon and an optional recorded desktop draw."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from resectionlab import physics_world, surgical_tool_profiles
from resectionlab.physics_episode import NativeEpisodeRunner

pytestmark = pytest.mark.skipif(not physics_world.available(), reason='native physics world not built')


@pytest.mark.parametrize('apply', [False, True], ids=['move', 'apply'])
@pytest.mark.parametrize('fast', [False, True], ids=['default', 'steering-2'])
def test_tracked_scalpel_cuts_under_load_with_either_pedal_state(apply, fast):
    from test_physics_cutting import coupon_scene, hands, native, occupancy, params, pose, scalpel_pose

    # Use the operative profile and its actual coupling instead of the fixture's stiff driver.
    profile = dict(operativeToolProfileV1=surgical_tool_profiles.PROFILE_INDEX['scalpel'], jawOpeningMm=0.)
    engine = SimpleNamespace(_operative=True, parameters=lambda query: profile)
    tool = physics_world._instrument_input(engine, 'scalpel', {'effect': 'incise'})
    scene = coupon_scene(params('scalp'), support=params('bone'), tools=[tool])
    q = scalpel_pose(45.)
    start = hands(right=('scalpel', (2., 5., 3.), q))
    owner = NativeEpisodeRunner('hands-scalpel', real_time=False)
    runner = owner._runner = native.Runner(scene, start, 40., real_time=False)
    runner.step()

    # RAS mm. First draw in air, then press through the z=2 surface and draw 10 mm
    # in the blade plane. Only translation changed since the preceding sample.
    air = [(2. + .25 * i, 3.) for i in range(1, 9)]
    press = [(4., 3. - .25 * i) for i in range(1, 11)]
    draw = [(4. + .25 * i, .5) for i in range(1, 41)]
    sample = dict(poseSampleRevision=2, poseSampleAxes=1, poseSampleMaxAgeMs=120., releasePush=0.)
    if fast:
        sample['steeringRevision'] = 2
    removed = 0
    for seq, (x, z) in enumerate(air + press + draw, 1):
        goal = dict(kind='move', slot='right', pose=pose((x, 5., z), q), apply=apply,
                    speedMmPerSecond=60. if fast else 15., angularDegPerSecond=240. if fast else 30.,
                    parameters=dict(sample, poseSampleSeq=seq))
        sent = owner.post('setGoal', goal=goal)
        runner.step()
        frame = runner.frame()
        outcome, = frame['outcomes']
        assert outcome['inputSeq'] == sent and outcome['status'] == 'accepted'
        assert outcome['operation'] == ('apply' if apply else 'move')
        hand = frame['hands'][1]
        if seq <= len(air):
            assert not hand['contact'] and not hand['removedSubSamples']
        if hand['removedSubSamples']:
            assert hand['cutLaw'] == 'sharpEdge'
            assert outcome['removedByLabel'] == {1: hand['removedSubSamples']}
            removed += hand['removedSubSamples']

    # Read back the material itself. A puncture at the press point cannot pass
    # this check for a continuous opening from x=5 to x=12 mm along the draw.
    world = native.World(scene, start, 40.)
    world.restore(runner.snapshot())
    assert removed > 0 and world.grid.removed_by_label() == {1: removed}
    # Three margin cells, two support cells and two scalp cells in coupon_scene.
    scalp = occupancy(world, scene.shape, (8, 3, 5), (15, 13, 7))
    assert (~scalp[:, :, -1]).any(axis=1).all()


@pytest.mark.skipif(not os.getenv('RESECTIONLAB_HANDS_SLICE_DIR'), reason='no local freehand stroke capture')
def test_freehand_desktop_draw_removes_material_along_the_stroke():
    """Check the trusted verify-hands --freehand-cut recording, including partially cut cells."""
    import numpy as np
    from scipy import ndimage
    from scripts.sandbox_material_ledger import BITS, SUB, families, grid_inventory, read_recording

    take = Path(os.environ['RESECTIONLAB_HANDS_SLICE_DIR'])
    stroke = json.loads((take / 'slice.json').read_text())
    folder, _, (labels, affine, *_) = read_recording(take / 'native')

    def inventory(name):
        edits, counts, _ = grid_inventory(families((folder / name).read_bytes())['materialGrid'])
        return {int(row['cell']): int(row['mask']) for row in edits}, sum(counts.values())

    before, start_count = inventory('baseline.bin')
    after, end_count = inventory('final.bin')
    assert end_count > start_count
    lost = np.array([before.get(cell, (1 << 64) - 1) & ~mask for cell, mask in after.items()], dtype=np.uint64)
    row, sub = np.nonzero(lost[:, None] & BITS)
    assert len(row) == end_count - start_count
    voxels = np.array(np.unravel_index(np.array(list(after))[row], labels.shape)).T + SUB[sub]
    affine = np.asarray(affine)
    ras = voxels @ affine[:3, :3].T + affine[:3, 3]
    along = (ras - stroke['before']['position']) @ stroke['right']
    # Marks offset to either side can fill all the bins and still leave
    # bridges. Require one face-connected opening along the entire draw.
    indices = np.rint(4 * (voxels - voxels.min(axis=0))).astype(int)
    removed = np.zeros(indices.max(axis=0) + 1, dtype=bool)
    removed[tuple(indices.T)] = True
    components, _ = ndimage.label(removed)
    ids = components[tuple(indices.T)]
    main = np.bincount(ids).argmax()
    counts, _ = np.histogram(along[ids == main], bins=np.linspace(0, 10, 21))
    assert counts.min() > 0, counts.tolist()
