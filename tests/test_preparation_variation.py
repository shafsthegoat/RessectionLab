import numpy as np
import pytest
from resectionlab.surgical_preparation_variation import variation_task
from resectionlab.surgical_sequential_task import generated_task,training_admission
from resectionlab.surgical_procedure_policy import procedure_source_memberships

def test_variation_changes_only_one_source_route_and_binds_inventory():
 task=variation_task(4000);base=generated_task(16000)
 assert np.array_equal(task.scene.labels,base.scene.labels)
 assert np.array_equal(task.scene.affine,base.scene.affine)
 assert procedure_source_memberships(task.scene)==procedure_source_memberships(base.scene)
 assert task.scene.properties['surgicalProcedurePolicyV1']==base.scene.properties['surgicalProcedurePolicyV1']
 assert task.config==base.config
 assert task.scene.identity!=base.scene.identity
 original={s.id:s for s in base.skills}
 changed=[s for s in task.skills if s.id not in original]
 assert len(changed)==1 and changed[0].kind=='work'
 assert task.audit['developmentOnly'] and task.audit['parent']==4000
 assert training_admission(task)['available']

def test_future_groups_are_proposal_only_not_executable():
 with pytest.raises(ValueError,match='Development-only'):
  variation_task(8200)
