"""Post-take scoring with native material, synthetic poses and explicit loss events."""
from pathlib import Path
import struct
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sandbox_material_ledger import (ASPIRATED, ATTACHED, EXTRACTED, LOOSE, TRANSIT, UNRESOLVED,
                                       Geometry, Ledger, Volume, attachment_inventory, collateral_net_loss, families, rigid_inventory,
                                       write_maps)
from resectionlab import physics_world


@pytest.fixture
def scene():
    return make_scene(2)


def make_scene(island_label):
    native = physics_world.module()
    if native is None:
        pytest.skip(physics_world.unavailable_reason())
    labels = np.zeros((8, 8, 8), dtype=np.uint16)
    labels[1:6, 1:6, 1:6] = 1
    labels[2, 2, 2:5] = 2
    labels[1, 2, 2] = 3  # bone in the frozen head mask
    labels[7, 7, 7] = island_label  # disconnected island at the start
    table = [{"id": i, "material": name, "densityKgPerM3": 1000.}
             for i, name in enumerate(("soft_tissue", "tumor", "bone"), 1)]
    material = {"subSamplesPerAxis": 4, "bandMm": 2., "pialDistanceQuantumMm": 0., "law": "none",
                "declarationJson": "{}", "piaCells": np.zeros(0, np.int64),
                "piaValues": np.zeros((0, 64), np.int8), "startEmptied": np.zeros(0, np.int64),
                "startCells": np.zeros(0, np.int64), "startMasks": np.zeros(0, np.uint64), "startRemovedByLabel": {}}
    world = native.World(native.Scene(labels, np.eye(4), table, [], material))
    return native, world, labels


class ScoringWorld:
    """Keep grid data and the rigid archive native. Inject explicit effect/pose fixtures."""

    def __init__(self, world):
        self.world = world
        self.grid = world.grid
        self.grasp = self.fluid = self.soft = None
        self.cutting = self.attach = self.rigid = self
        self.pose = (2., 2., 2.)
        self.asleep = False
        self.tool_samples = 0
        self.crumb = []
        self.crumb_sucked = {}

    def snapshot(self):
        return self.world.snapshot()

    @property
    def ticks(self):
        return self.world.ticks

    def state(self, body):
        return dict(self.world.rigid.state(body), position=self.pose, asleep=self.asleep)

    def ledger(self):
        return {"removedByLabel": {2: self.tool_samples}, "removedByFlag": {"suction": self.tool_samples},
                "lacerated": {}, "vesselCut": []}

    def hand(self, slot):
        count = self.tool_samples if slot == "right" else 0
        return {"law": "fragmentation" if count else None, "removedSubSamples": count}

    def crumbs(self):
        return self.crumb, self.crumb_sucked

    def tool_shape(self, slot):
        return {"suctionMouth": True} if slot == "right" else {}


def cell(label, xyz):
    return np.ravel_multi_index(xyz, label.shape)


def hands(held=0):
    return [{"slot": "left", "instrument": "forceps", "inserted": True, "heldBody": held},
            {"slot": "right", "instrument": "CUSA", "inserted": True, "heldBody": 0}]


def setup(scene, regions=None):
    native, world, labels = scene
    proxy = ScoringWorld(world)
    geometry = Geometry(labels, np.eye(4), [3], Volume(labels != 0, np.eye(4)))
    return proxy, Ledger(proxy, geometry, np.array([0., 1000., 1000., 1000.]), regions or {}), native.Publication()


def publish(world, ledger, publication, tick, grasped=0, outcomes=()):
    world.world.publish(publication, tick, True)
    ledger.update(world, {"outcomes": outcomes}, publication.take(), hands(grasped))


def test_shared_source_cell_held_outside_then_reentry(scene, monkeypatch):
    import sandbox_material_ledger as scorer
    native, world, labels = scene
    proxy, ledger, publication = setup(scene)
    body_id = 1 << 20
    source = cell(labels, (2, 2, 2))
    island = ledger.score(proxy, 0, hands(), full=True)
    assert island["rows"][LOOSE, 2] == 64
    assert island["startIslandSamplesStillInGrid"] == 64
    assert island["issues"] == []
    # The native shared-cell law has assigned the complete kept mask to one
    # body. Scoring must never count a second copy as attached.
    world.grid.clear(source, (1 << 11) - 1)
    world.rigid.make_body_from_cells(body_id, [int(source)], {2: 1000.})
    archived, poses = rigid_inventory(families(world.snapshot())["rigid"])
    assert archived[body_id][source].bit_count() == 53
    assert tuple(world.rigid.state(body_id)["position"]) == poses[body_id]["position"]

    def fixture_pose(entry):
        cells, poses = rigid_inventory(entry)
        return cells, {body: dict(pose, position=proxy.pose, asleep=proxy.asleep) for body, pose in poses.items()}

    monkeypatch.setattr(scorer, "rigid_inventory", fixture_pose)
    proxy.pose = (20., 2., 2.)
    publish(proxy, ledger, publication, 1, grasped=body_id)
    held = ledger.score(proxy, 1, hands(body_id), full=True)
    assert held["rows"][:, 2].tolist() == [128, 64, 53, 0, 0, 11]
    assert held["bodies"][body_id]["insideSamples"] == 0
    assert held["issues"] == []
    proxy.asleep = True
    released = ledger.score(proxy, 2, hands(), full=True)
    assert released["rows"][:, 2].tolist() == [128, 64, 0, 53, 0, 11]
    assert released["issues"] == []
    proxy.pose = (1., 2., 2.)
    reentered = ledger.score(proxy, 3, hands(), full=True)
    assert reentered["rows"][:, 2].tolist() == [128, 117, 0, 0, 0, 11]
    assert reentered["bodies"][body_id]["insideBoneCells"] == {"looseInside": {2: 53}}
    assert reentered["issues"] == []
    # Swap identities without changing their count.
    ledger.rows[source] = (body_id, (ledger.rows[source][1] ^ 1) ^ (1 << 11))
    broken = ledger.score(proxy, 4, hands(), full=True)
    issues = [r for r in broken["issues"] if r["place"] == "published body cells"]
    assert issues == [{"label": 2, "place": "published body cells", "body": body_id,
                       "cell": source, "gridOnlyBits": 1 << 11, "otherOnlyBits": 1}]


def test_crumb_and_physically_aspirated_cell_once_with_local_map(scene, tmp_path, monkeypatch):
    import sandbox_material_ledger as scorer
    _, world, labels = scene
    clipped = np.zeros(labels.shape, bool)
    clipped[2, 2, 2:4] = True
    proxy, ledger, publication = setup(scene, {"target": Volume(clipped, np.eye(4))})
    monkeypatch.setattr(scorer, "attachment_inventory", lambda _: ((), proxy.crumb.copy(), proxy.crumb_sucked.copy()))
    aspirated = cell(labels, (2, 2, 2))
    crumb_source = cell(labels, (2, 2, 3))
    world.grid.clear(aspirated, (1 << 64) - 1)
    proxy.tool_samples = 64
    publish(proxy, ledger, publication, 1, outcomes=[
        {"slot": "right", "effect": "fragmentation", "removedByLabel": {2: 64}},
    ])
    world.grid.clear(crumb_source, 1)
    proxy.crumb = [(cell(labels, (2, 3, 3)), 2, 1)]
    publish(proxy, ledger, publication, 2)
    result = ledger.score(proxy, 2, hands(), full=True)
    assert result["rows"][:, 2].tolist() == [127, 65, 0, 0, 64, 0]
    assert result["issues"] == []
    assert result["aspiratedByInstrument"] == {"CUSA": {2: 64}}
    volumes = write_maps(tmp_path, ledger, 2, result["maps"])
    assert volumes["target"]["original"][2] == 128
    assert volumes["target"]["knownResidual"][2] == 63
    assert volumes["target"]["uncertainSource"][2] == 1

    proxy.crumb, proxy.crumb_sucked = [], {2: 1}
    publish(proxy, ledger, publication, 3)
    result = ledger.score(proxy, 3, hands(), full=True)
    assert result["rows"][:, 2].tolist() == [127, 64, 0, 0, 65, 0]
    assert result["aspiratedByInstrument"] == {"CUSA": {2: 65}}
    assert result["issues"] == []

    proxy.crumb = [(crumb_source, 2, 2)]  # duplicated or invented material
    assert any(i["place"] == "cleared grid attribution" for i in ledger.score(proxy, 4, hands())["issues"])


def test_fractional_roi_is_evaluated_at_sample_centres(scene, tmp_path):
    _, _, labels = scene
    affine = np.diag([.25, 1., 1., 1.])
    affine[0, 3] = 1.625
    mask = np.zeros((4, 8, 8), bool)
    mask[0, 2, 2] = True
    proxy, ledger, _ = setup(scene, {"target": Volume(mask, affine)})
    result = ledger.score(proxy, 0, hands(), full=True)
    volumes = write_maps(tmp_path, ledger, 0, result["maps"])
    assert volumes["target"]["original"][2] == 16
    assert volumes["target"]["knownResidual"][2] == 16


def test_tally_keeps_both_labels_and_checks_archive_schema(scene):
    _, world, _ = scene
    archive = world.snapshot()
    assert "materialGrid" in families(archive)
    with pytest.raises(ValueError, match="unsupported native world archive"):
        families(b"bad!" + archive[4:])
    with pytest.raises(ValueError, match="truncated"):
        families(archive[:-7])


@pytest.mark.parametrize("support, ties", [(5, ()), (6, ((), ())), (6, ((13, 16), (7, 8, 12)))])
def test_attachment_inventory_reads_crumbs_after_support_declarations(support, ties):
    # Attach::save_as, archive v5. Exercise a nonempty detachment ledger,
    # both variable-length tie lists and different crumb destinations.
    data = struct.pack("<IQqQ", 2, 1, 23, 1) + bytes(78) + struct.pack("<I", support)
    for labels in ties:
        data += struct.pack("<Q" + "I" * len(labels), len(labels), *labels)
    data += struct.pack("<IQqQIqQIq", 4, 1, 42, 1, 7, 11, 1, 12, 9)
    deferred, crumbs, aspirated = attachment_inventory((5, data))
    assert list(deferred) == [23]
    assert crumbs == [(42, 7, 11)]
    assert aspirated == {12: 9}
    with pytest.raises(ValueError, match="truncated"):
        attachment_inventory((5, data[:-1]))


@pytest.mark.parametrize("floor, expected", [
    ("skin", [EXTRACTED, EXTRACTED]),
    ("bone", [LOOSE, LOOSE]),
    ("wound", [LOOSE, LOOSE]),
    ("straddling", [UNRESOLVED, LOOSE]),
    ("enclosed", [LOOSE, LOOSE]),
    ("missing skin", [LOOSE, LOOSE]),
    ("missing bone", [LOOSE, LOOSE]),
    ("supplied mask", [LOOSE, LOOSE]),
])
def test_inside_rule_requires_exterior_air_over_retained_skin_and_bone(floor, expected):
    from sandbox_material_ledger import Body

    # The original four-cell closing fills the narrow open slot. The two
    # sample centres sit above its floor in air, except the straddling one.
    labels = np.zeros((17, 17, 17), np.uint8)
    labels[:, :, :8] = 4
    labels[:, :, 8:11] = 3
    labels[7:10, 7:10, 8:11] = 0
    if floor != "bone":
        labels[7:10, 7:10, 7] = 7 if floor == "wound" else 3
    if floor == "enclosed":
        labels[7:10, 7:10, 10] = 3
    if floor == "straddling":
        labels[8, 8, 8] = 7
    affine = np.array([[0., -1., 0., 10.], [1., 0., 0., -5.], [0., 0., .9, 3.], [0., 0., 0., 1.]])
    row = 7 if floor == "straddling" else 8
    points = np.array([[row+.125, 8.125, 7.625], [row+.625, 8.125, 7.625]])
    body = Body(None, None, points @ affine[:3, :3].T)
    state = {"position": affine[:3, 3], "quaternion": [0., 0., 0., 1.], "asleep": True}

    class Grid:
        def mask(self, cells):
            bits = np.full(len(cells), 2**64-1, np.uint64)
            if floor == "missing skin":
                bits[labels.ravel()[cells] == 3] = 0
            return bits

        def owner(self, c):
            return int(floor == "missing bone" and labels.flat[c] == 4)

    old = Geometry(labels, affine, [4])
    assert body.classify(state, old, Grid(), False)[0].tolist() == [LOOSE, LOOSE]
    supplied = old.head if floor == "supplied mask" else None
    new = Geometry(labels, affine, [4], supplied, inside_rule=2, skin_labels=[3])
    for recount in (False, True):
        assert body.classify(state, new, Grid(), False, recount)[0].tolist() == expected
    assert body.classify(state, new, Grid(), True)[0].tolist() == [TRANSIT, TRANSIT]
    moving = body.classify(dict(state, asleep=False), new, Grid(), False)[0]
    assert EXTRACTED not in moving


@pytest.mark.parametrize("side", [7.125, 7.375])
def test_skin_beside_a_wound_is_not_skin_over_bone(side):
    from sandbox_material_ledger import Body

    labels = np.zeros((17, 17, 17), np.uint8)
    labels[:, :, :7] = 4
    labels[:, :, 7:11] = 3
    labels[7:10, 7:10, 7] = 7
    labels[7:10, 7:10, 8:11] = 0

    class Grid:
        def mask(self, cells):
            return np.full(len(cells), 2**64-1, np.uint64)

        def owner(self, cell):
            return 0

    # The side wall is skin. The vertical path to bone crosses the wound.
    body = Body(None, None, np.array([[side, 8.125, 8.375]]))
    g = Geometry(labels, np.eye(4), [4], inside_rule=2, skin_labels=[3])
    state = {"position": [0., 0., 0.], "quaternion": [0., 0., 0., 1.], "asleep": True}
    assert body.classify(state, g, Grid(), False)[0].tolist() == [LOOSE]


def test_plan_files_declare_ras_geometry(tmp_path):
    import nibabel as nib

    mask = np.zeros((2, 3, 4), np.uint8)
    mask[1, 1, 2] = 1
    affine = np.diag([.5, .75, 1., 1.])
    affine[:3, 3] = [10., -3., 4.]
    npz = tmp_path / "residual.npz"
    np.savez(npz, mask=mask, affine=affine)
    nii = tmp_path / "target.nii.gz"
    image = nib.Nifti1Image(mask, affine)
    image.header.set_xyzt_units("mm")
    nib.save(image, nii)
    for path in (npz, nii):
        region = Volume.load(path)
        np.testing.assert_array_equal(region.mask, mask)
        assert region.contains(np.array([[10.5, -2.25, 6.], [10., -2.25, 6.]])).tolist() == [True, False]


def test_cut_material_with_no_observed_exit_is_collateral_loss(scene):
    _, _, labels = scene
    proxy, ledger, publication = setup(scene)
    publish(proxy, ledger, publication, 1)
    first = ledger.score(proxy, 1, hands())
    proxy.world.grid.clear(cell(labels, (1, 2, 2)), (1 << 64) - 1)  # drilled bone: nothing carries it out
    publish(proxy, ledger, publication, 2)
    loss, unseen = collateral_net_loss(first, ledger.score(proxy, 2, hands()), 1 / 64, [2])
    assert loss[3] == unseen[3] == 1.
    assert loss[1] == 0.


def test_recorded_drill_and_punch_take_no_longer_reads_zero():
    # K3 148-flat, 17,261 ticks: 5,181 skull samples of 1/64 mm3 cleared, none carried out or aspirated.
    first = {"rows": np.zeros((6, 5), np.int64), "clearedUnresolvedByLabel": np.zeros(5, np.int64)}
    last = {"rows": np.zeros((6, 5), np.int64), "clearedUnresolvedByLabel": np.array([0, 0, 0, 0, 5181])}
    loss, unseen = collateral_net_loss(first, last, 1 / 64, [2])
    assert loss[4] == unseen[4] == 80.953125


def test_entry_is_not_a_new_loss_and_supported_material_still_counts(monkeypatch):
    """Take 47 had 10 mm³ of unsupported tissue enter as bodies. Occupancy alone found only 1 mm³."""
    import sandbox_material_ledger as scorer
    scene = make_scene(1)
    _, world, labels = scene
    sources = [int(c) for c in np.flatnonzero(labels == 1)[:9]] + [int(cell(labels, (7, 7, 7)))]
    full = (1 << 64) - 1
    proxy, old, publication = setup(scene)
    proxy.pose = (4., 4., 4.)
    old.geometry.head = Volume(np.ones((16, 16, 16), bool), np.eye(4))
    ledger = Ledger(proxy, old.geometry, old.density, {}, start_loose=dict.fromkeys(sources, full))
    first = ledger.score(proxy, 0, hands())
    assert first["rows"][LOOSE, 1] == ledger.loose_at_start[1] == 640
    assert old.score(proxy, 0, hands())["rows"][LOOSE, 1] == 64

    def fixture_pose(entry):
        cells, poses = rigid_inventory(entry)
        return cells, {b: dict(p, position=proxy.pose, asleep=proxy.asleep) for b, p in poses.items()}

    monkeypatch.setattr(scorer, "rigid_inventory", fixture_pose)
    for index, source in enumerate(sources):
        world.rigid.make_body_from_cells((1 << 20) + index, [source], {1: 1000., 2: 1000.})
    publish(proxy, ledger, publication, 1)
    old.rows = ledger.rows.copy()
    assert old.score(proxy, 1, hands())["rows"][LOOSE, 1] == 640
    after = ledger.score(proxy, 1, hands())
    assert not after["issues"]
    np.testing.assert_array_equal(first["rows"], after["rows"])
    # A previously attached cell now comes out with all ten older pieces.
    world.rigid.make_body_from_cells((1 << 20) + 10, [int(np.flatnonzero(labels == 1)[10])], {1: 1000.})
    proxy.pose, proxy.asleep = (24., 4., 4.), True
    publish(proxy, ledger, publication, 2)
    last = ledger.score(proxy, 2, hands())
    assert not last["issues"]
    assert last["rows"][EXTRACTED, 1] == 704
    assert collateral_net_loss(first, last, 1 / 64, [2])[0][1] == 1.


def test_start_mask_splits_a_cell_without_hiding_new_damage(scene):
    _, _, labels = scene
    proxy, old, publication = setup(scene)
    c = int(cell(labels, (1, 2, 2)))
    ledger = Ledger(proxy, old.geometry, old.density, {}, start_loose={c: 0xff})
    first = ledger.score(proxy, 0, hands())
    assert first["rows"][LOOSE, 3] == 8
    proxy.grid.clear(c, 0xffff)
    publish(proxy, ledger, publication, 1)
    last = ledger.score(proxy, 1, hands())
    assert not last["issues"] and last["rows"][LOOSE, 3] == 0
    assert collateral_net_loss(first, last, 1 / 64, [2])[0][3] == 8 / 64


def test_initially_loose_suction_and_unlinked_crumb(scene, monkeypatch):
    import sandbox_material_ledger as scorer
    _, _, labels = scene
    proxy, old, publication = setup(scene)
    a, b = (int(cell(labels, (2, 2, z))) for z in (2, 3))
    ledger = Ledger(proxy, old.geometry, old.density, {}, start_loose={a: 0xff, b: 1})
    first = ledger.score(proxy, 0, hands())
    proxy.grid.clear(a, 0xffff)
    proxy.tool_samples = 16
    publish(proxy, ledger, publication, 1, outcomes=[
        {"slot": "right", "effect": "fragmentation", "removedByLabel": {2: 16}},
    ])
    cut = ledger.score(proxy, 1, hands())
    assert cut["initialLooseExitSamples"][2] == 8
    assert collateral_net_loss(first, cut, 1 / 64, [1])[0][2] == 8 / 64
    proxy.grid.clear(b, 1)
    proxy.crumb = [(cell(labels, (2, 3, 3)), 2, 1)]
    monkeypatch.setattr(scorer, "attachment_inventory", lambda _: ((), proxy.crumb.copy(), {}))
    publish(proxy, ledger, publication, 2)
    last = ledger.score(proxy, 2, hands())
    assert last["unknownStartAttributionLabels"] == [2]
    assert collateral_net_loss(first, last, 1 / 64, [1])[0][2] is None
