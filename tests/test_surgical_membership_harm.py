"""Structure-harm v2: a removed cell that is both target and tract estimate is charged as both."""
import json

import numpy as np
import pytest
from scipy import ndimage

from resectionlab import surgical_functional_mapping as fm
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_rl_rewards import (MEMBERSHIP_METRICS, MembershipRewardConfig, RewardTracker,
                                              StructureRewardConfig, compute_reward)
from resectionlab.surgical_scene import SurgicalScene
from resectionlab.surgical_vessel_bleeding import _runs
from tests.test_surgical_functional_mapping import REGIONS, SHAPE, cell, labels

ACCEPTED = {'status': 'accepted'}
OVERLAP = cell(8, 9, 9)      # Tumour rim, inside the arcuate estimate.
BOTH = cell(12, 9, 9)        # Tumour rim, inside both the arcuate and corticospinal estimates.
TUMOUR = cell(11, 9, 9)      # Tumour rim only.
CST = cell(20, 10, 10)       # Categorical corticospinal owner outside the lesion.
HOLE = cell(10, 9, 9)        # Interior of the lesion; white matter when ``hole`` is set.


def memberships(volume, *, arcuate=True, cst=True):
    arc = volume == 3
    arc[8:10, 8:12, 8:12] = True
    arc.ravel()[[BOTH, HOLE]] = True
    motor = volume == 2
    motor[12:14, 8:12, 8:12] = True
    regions = {}
    if cst:
        regions['CSTs (tract)'] = _runs(np.flatnonzero(motor))
    if arcuate:
        regions['Arcuates (tract)'] = _runs(np.flatnonzero(arc))
    return {'frame': 'source-working-grid', 'regions': regions, 'provenance': 'estimated'}


def scene(*, masks=True, arcuate=True, cst=True, hole=False, mapping=True):
    volume = labels()
    if hole:
        volume.ravel()[HOLE] = 1
    properties = {'functionalMappingV1': fm.declaration()} if mapping else {}
    if masks:
        properties['hostTractMembershipV1'] = memberships(volume, arcuate=arcuate, cst=cst)
    return SurgicalScene(volume, np.eye(4), REGIONS,
                         {'kind': 'generated-control', 'provenance': 'generated membership test geometry'}, properties)


def revision_one(ledger):
    return {k: v for k, v in ledger.items() if k not in MEMBERSHIP_METRICS}


def test_a_revision_two_charges_intratarget_tract_and_keeps_target_credit():
    e = SurgicalEngine(scene())
    rev1, rev2 = RewardTracker(e), RewardTracker(e, membership_accounting=True)
    before1, before2 = rev1.measure(e), rev2.measure(e)
    e.state['removed'] = [OVERLAP, TUMOUR, BOTH, CST]
    after1, after2 = rev1.measure(e), rev2.measure(e)
    assert not any(key in after1 for key in MEMBERSHIP_METRICS)
    assert revision_one(after2) == after1                     # Revision-1 numbers are unchanged.
    assert after1['tumor_removed_mm3'] == 3. and after1['structure_tract_motor_removed_mm3'] == 1.
    assert after2['structure_tract_language_intratarget_removed_mm3'] == 2.   # OVERLAP and BOTH
    assert after2['structure_tract_motor_intratarget_removed_mm3'] == 1.      # BOTH, once for the family
    assert after2['structure_tract_vision_intratarget_removed_mm3'] == 0.
    _, terms1 = compute_reward(before1, after1, ACCEPTED, StructureRewardConfig())
    _, terms2 = compute_reward(before2, after2, ACCEPTED, MembershipRewardConfig())
    assert {k: v for k, v in terms2.items() if not k.startswith('tract_intratarget_removal:')} == terms1
    assert terms2['tumor_removal'] == pytest.approx(3. / 1000.)
    assert terms2['tract_intratarget_removal:language'] == pytest.approx(-8. * 2. / 1000.)
    assert terms2['tract_intratarget_removal:motor'] == pytest.approx(-10. / 1000.)
    harm = fm.membership_harm(e)
    assert harm['schema'] == 'resectionlab.functional-mapping.v1/structure-harm.v2'
    arcuate, motor = harm['tracts']['Arcuates'], harm['tracts']['CSTs']
    assert (arcuate['insideTargetMm3'], arcuate['outsideTargetMm3'], arcuate['removedMm3']) == (2., 0., 2.)
    assert (motor['insideTargetMm3'], motor['outsideTargetMm3'], motor['removedMm3']) == (1., 1., 2.)
    assert arcuate['provenance'] == 'estimated' and arcuate['membershipSource'] == 'hostTractMembershipV1'
    assert harm['families']['language']['insideTargetMm3'] == 2. and harm['families']['vision']['status'] == 'unknown'
    # Structure harm v1 ignores the masks: identical with and without them.
    v1 = {k: v for k, v in fm.structure_harm(e).items() if k != 'sceneId'}
    plain = SurgicalEngine(scene(masks=False)); plain.state['removed'] = list(e.state['removed'])
    assert json.dumps(v1, sort_keys=True) == json.dumps(
        {k: v for k, v in fm.structure_harm(plain).items() if k != 'sceneId'}, sort_keys=True)


def test_b_missing_overlap_masks_are_unknown_and_refuse_revision_two():
    e = SurgicalEngine(scene(masks=False))
    e.state['removed'] = [OVERLAP, CST]
    harm = fm.membership_harm(e)
    for row in (*harm['tracts'].values(), harm['families']['motor'], harm['families']['language']):
        assert row['insideTargetMm3']['status'] == 'unknown' and row['insideTargetMm3']['reason']
    assert harm['tracts']['CSTs']['coverage'].startswith('categorical')
    assert harm['tracts']['CSTs']['removedMm3'] == fm.structure_harm(e)['tracts']['CSTs']['removedMm3'] == 1.
    for case, missing in ((scene(masks=False), 'CSTs'), (scene(arcuate=False), 'Arcuates')):
        with pytest.raises(ValueError, match='MEMBERSHIP_ACCOUNTING_REQUIRES_OVERLAP_MASK: .*' + missing):
            RewardTracker(SurgicalEngine(case), membership_accounting=True)
    with pytest.raises(ValueError, match='MEMBERSHIP_ACCOUNTING_REQUIRES_OVERLAP_MASK'):
        RewardTracker(SurgicalEngine(scene(mapping=False)), membership_accounting=True)
    masked = SurgicalEngine(scene())
    rev1, rev2 = RewardTracker(masked).measure(masked), RewardTracker(masked, membership_accounting=True).measure(masked)
    with pytest.raises(ValueError, match='MEMBERSHIP_ACCOUNTING_REQUIRES_OVERLAP_MASK'):
        compute_reward(rev1, rev1, ACCEPTED, MembershipRewardConfig())
    with pytest.raises(ValueError, match='MEMBERSHIP_REWARD_WEIGHTS_REQUIRED'):
        compute_reward(rev2, rev2, ACCEPTED, StructureRewardConfig())
    with pytest.raises(ValueError, match='revision 2'):
        MembershipRewardConfig(accounting_revision=1)
    assert MEMBERSHIP_METRICS == tuple(f'structure_tract_{f}_intratarget_removed_mm3'
                                       for f in fm.FAMILIES + ('unclassified',))


def test_c_lacerated_overlap_is_reported_as_injury_of_the_tract():
    e = SurgicalEngine(scene())
    e.state['removed'] = [OVERLAP, TUMOUR]
    assert fm.membership_harm(e)['tracts']['Arcuates']['injuryLaceratedMm3']['status'] == 'unknown'
    e.state['injuryV1'] = {'contused': [], 'lacerated': [OVERLAP], 'vesselInjured': [], 'avulsions': []}
    arcuate = fm.membership_harm(e)['tracts']['Arcuates']
    assert arcuate['injuryLaceratedMm3'] == 1. and arcuate['insideTargetMm3'] == 1.
    # Torn tissue keeps only its laceration cost in the reward ledger, as in revision 1.
    ledger = RewardTracker(e, membership_accounting=True).measure(e)
    assert ledger['injury_lacerated_mm3'] == 1. and ledger['tumor_removed_mm3'] == 1.
    assert ledger['structure_tract_language_intratarget_removed_mm3'] == 0.


def test_d_revision_one_snapshots_replay_and_revision_two_is_a_different_environment():
    pytest.importorskip('gymnasium')
    from resectionlab.surgical_rl_env import RLConfig, SurgicalRLEnv

    def env(reward):
        return SurgicalRLEnv(scene(), config=RLConfig(require_critical_coverage=False), reward_config=reward)
    first = env(StructureRewardConfig()); first.reset(seed=3)
    first.step_action({'slot': 'left', 'operation': 'inspect', 'duration': .1})
    record = first.snapshot()
    assert not any(key in record['measurements'] for key in MEMBERSHIP_METRICS)
    again = env(StructureRewardConfig()); again.restore(record)
    assert again.measurements == first.measurements and again.total_reward == first.total_reward
    second = env(MembershipRewardConfig()); _, info = second.reset(seed=3)
    assert second.environment_id != first.environment_id
    assert all(key in info['metrics'] for key in MEMBERSHIP_METRICS)
    with pytest.raises(ValueError, match='environment identity mismatch'):
        second.restore(record)


def test_e_debrief_parity_and_the_chosen_target_definition():
    e = SurgicalEngine(scene(hole=True))
    e.state['removed'] = [OVERLAP, BOTH, HOLE, CST, cell(0, 5, 5)]
    harm = fm.membership_harm(e)
    # scripts/host_operation_debrief.py: inside the filled tumour envelope or not.
    labels_flat = e.scene.labels.ravel()
    lesion = np.isin(labels_flat, [r['id'] for r in e.scene.regions if r['material'] == 'tumor'])
    envelope = ndimage.binary_fill_holes(lesion.reshape(e.scene.shape)).ravel()
    removed = np.zeros(labels_flat.size, bool); removed[e.state['removed']] = True
    for name, runs in e.scene.properties['hostTractMembershipV1']['regions'].items():
        cells = np.concatenate([np.arange(s, s + n) for s, n in runs])
        gone = removed[cells]
        row = next(r for r in harm['tracts'].values() if r['regionName'] == name)
        assert row['removedMm3'] == float(gone.sum())
        inside_envelope = float((gone & envelope[cells]).sum())
        hole = float(gone[cells == HOLE].sum())
        # The enclosed white-matter cell is lesion envelope to the debrief but earns no
        # target credit, so v2 reports it outside the target.
        assert row['insideTargetMm3'] == inside_envelope - hole
        assert row['outsideTargetMm3'] == float((gone & ~envelope[cells]).sum()) + hole
    assert harm['tracts']['Arcuates']['outsideTargetMm3'] == 2.   # HOLE and the categorical cell


def test_f_procedure_membership_matches_the_procedure_dimension_on_a_direct_overlap():
    from resectionlab.surgical_procedure_policy import direct_removal_dimensions, procedure_source_memberships
    from resectionlab.surgical_sequential_task import generated_task
    task = generated_task(2)                                   # Pattern 2: direct target/motor overlap.
    base = task.scene
    tracts = [{'region': 2, 'id': 'corticospinal', 'family': 'motor'}]
    declared = SurgicalScene(base.labels, base.affine, base.regions, base.source,
                             {**base.properties, fm.PROPERTY: fm.declaration(tracts)})
    cst = np.asarray(sorted(procedure_source_memberships(declared)['structure:corticospinal']), np.int64)
    target = declared.labels.ravel()[cst] == 1
    assert target.any()
    engine = SurgicalEngine(declared)
    baseline = engine.fresh()
    engine.state['removed'] = sorted(map(int, cst[target]))
    harm = fm.membership_harm(engine)['tracts']['corticospinal']
    procedure = direct_removal_dimensions(engine, baseline)['structureRemovedMm3']['corticospinal']
    assert harm['membershipSource'] == 'surgicalProcedurePolicyV1'
    assert harm['removedMm3'] == procedure['cumulative'] == harm['insideTargetMm3'] > 0
    assert harm['outsideTargetMm3'] == 0.
