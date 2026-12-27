"""Write a declared fixture the Sandbox can open: a 1 mm vessel on the floor of an open cavity. No patient, no anatomy.

``python scripts/sandbox_vessel_fixture.py NEW_DIRECTORY`` writes ``vessel-fixture.ressectionlab`` and ``fixture.json``
(the places). Open it with ``electron desktop --case NEW_DIRECTORY/vessel-fixture.ressectionlab --sandbox``. A generated
layered rounded box stands in for a head so that the ordinary prepared exposure, tray and laws apply; it is for a separate,
labelled take where the patient's own field opens no flowing vessel. Every size and pressure in it is DECLARED.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

PRESSURE_MMHG, CAVITY_HALF_MM, FLOOR_Z = 90., 9., 46.   # the cavity is 18 mm square; its floor is 12 mm under the cortex
LABEL = 'Declared fixture · 1 mm vessel at 90 mmHg · not this patient'
SOURCE = 'generated for the fixture'


def layered_head():
    from resectionlab.core import CaseData, SourceRef
    axis = np.arange(161) - 80.
    x, y, z = np.meshgrid(axis, axis, axis, indexing='ij')
    r, tumour = (x ** 4 + y ** 4 + z ** 4) ** .25, np.sqrt(x * x + y * y + (z - 25.) ** 2)   # flat over the opening
    cavity = (np.abs(x) <= CAVITY_HALF_MM) & (np.abs(y) <= CAVITY_HALF_MM) & (z >= FLOOR_Z) & (r <= 60.)
    vessel = (x == 0) & (np.abs(y) <= 25.) & (z == FLOOR_Z)
    brain = ~cavity & ~vessel & (tumour > 8.)
    masks = {'skin': (r <= 75.) & (r > 72.), 'subcutaneous': (r <= 72.) & (r > 68.),
             'cortical': ((r <= 68.) & (r > 65.)) | ((r <= 62.) & (r > 60.)), 'cancellous': (r <= 65.) & (r > 62.),
             'csf': (r <= 60.) & (r > 58.5) & ~cavity, 'cortex': (r <= 58.5) & (r > 55.) & brain, 'white': (r <= 55.) & brain,
             'rim': tumour <= 8., 'artery': vessel}
    kinds = {'skin': ('context', 'Skin'), 'subcutaneous': ('context', 'Other-Tissues'), 'cortical': ('skull', 'Bone-Cortical'),
             'cancellous': ('skull', 'Bone-Cancellous'), 'csf': ('context', 'CSF'), 'cortex': ('brain', 'Left-Cerebral-Cortex'),
             'white': ('brain', 'Left-Cerebral-White-Matter'), 'rim': ('tumor', 'Rim'), 'artery': ('vessels', 'Artery')}
    image = np.zeros(r.shape, np.float32)
    for value, mask in enumerate(masks.values(), 1):
        image[mask] = value / 10.
    affine = np.eye(4)
    affine[:3, 3] = -80.
    return CaseData(case_id='declared-vessel-fixture', revision=1, affine=affine, mri=image, compartments=masks,
                    source_compartments=masks,
                    source_refs=(SourceRef('declared-vessel-fixture', 'synthetic://resectionlab/declared-vessel-fixture',
                                           provenance='simulated'),),
                    metadata={'is_synthetic': True, 'display_label': LABEL, 'split': {'role': 'DEVELOPMENT'},
                              'data_case': {'classification': 'synthetic_scenario_on_test_host'},
                              'anatomy_layers': {name: {'kind': kind, 'label': f'{label} · DECLARED FIXTURE', 'provenance': 'simulated'}
                                                 for name, (kind, label) in kinds.items()}})


def make_scene():
    from dataclasses import replace
    from resectionlab import surgical_host_rehearsal as host, surgical_vessel_bleeding as bleeding
    from resectionlab.core import thaw_json
    from resectionlab.surgical_scene import from_case
    case, scene, landmarks = host.build_host_rehearsal(
        layered_head(), outward=[0., 0., 1.], operative_scenario=True, prepared_exposure={
            'mode': 'supported-bodies', 'duralHinges': ((0., 10.), (0., 6.)), 'rule': {'schema': 'resectionlab.opening-by-rule.v1', 'candidateRank': 0,
                                                 'marginMm': 5., 'extentPercentile': 90., 'normalSource': 'calvarial-fit'}})
    metadata = thaw_json(case.metadata)
    supply = metadata['surgical_properties'][bleeding.PROPERTY]
    supply['parameters']['meanArterialPressureMmHg'] = PRESSURE_MMHG
    supply['sources']['meanArterialPressureMmHg'] = SOURCE
    metadata['display_label'] = metadata['integrated_rehearsal']['label'] = LABEL
    case = replace(case, metadata=metadata)
    return case, from_case(case, scene.regions), landmarks


def write(output):
    from host_rehearsal_actions import site_up_position
    from integrated_rehearsal import opening_declarations
    from resectionlab.imaging import save_case
    from resectionlab.surgical_engine import SurgicalEngine
    case, scene, landmarks = make_scene()
    engine = SurgicalEngine(scene)
    stepping, removal, fluid = opening_declarations()
    for key in ('materialBoundary', 'suctionAcquisitionMaterial'):      # the fixture has no registered pia
        removal['removalField'].pop(key, None)
    # At heart height, so that the declared pressure is the pressure at the vessel.
    position = {**site_up_position([0., 0., 1.]), 'siteHeightAboveHeartMm': 0., 'heightEstimateSource': SOURCE}
    for action in ({**stepping, 'clockRevision': 1, 'steppingRevision': 3}, removal,
                   {'slot': 'right', 'operation': 'position', 'duration': .1, 'position': position}, fluid):
        result = engine.step(action)
        if result['status'] != 'accepted':
            raise SystemExit(f"{sorted(action)}: {result['reason']}")
    names = {region['id']: region['name'] for region in scene.regions}
    vessel = np.argwhere(np.isin(scene.labels, [k for k, name in names.items() if name == 'Artery']))
    places = vessel @ scene.affine[:3, :3].T + scene.affine[:3, 3]
    record = {'mapping': scene.regions, 'branchId': 'declared-fixture', 'position': len(engine.actions),
              'parents': {'declared-fixture': None}, 'branches': {'declared-fixture': engine.snapshot()}}
    output.mkdir(parents=True)
    path = output / 'vessel-fixture.ressectionlab'
    save_case(case, path, artifacts={'surgical_toolbox': record})
    summary = {'package': path.name, 'label': LABEL, 'caseHash': case.semantic_hash, 'stateId': engine.state_id,
               'vesselCells': len(vessel), 'vesselRasMm': [places.min(0).round(2).tolist(), places.max(0).round(2).tolist()],
               'vesselMiddleRasMm': places[len(places) // 2].round(2).tolist(),
               'segments': [{key: row.get(key) for key in ('id', 'kind', 'calibreMm')}
                            for row in scene.properties['vesselBleedingV1']['segments']]}
    (output / 'fixture.json').write_text(json.dumps(summary, indent=1) + '\n', encoding='utf-8')
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('output', type=Path)
    print(json.dumps(write(parser.parse_args().output), indent=1))
