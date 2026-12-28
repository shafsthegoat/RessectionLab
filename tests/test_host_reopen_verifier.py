import json
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from resectionlab.core import thaw_json
from resectionlab.desktop_bridge import BridgeSession
from resectionlab.imaging import save_case
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_host_rehearsal import build_host_rehearsal
from test_surgical_host_rehearsal import sphere_host


def test_warming_tract_and_vessel_geometry_keeps_the_signed_implementation_identity(monkeypatch):
    from collections import OrderedDict
    from resectionlab import surgical_functional_mapping as mapping, surgical_vessel_bleeding as bleeding
    from resectionlab.surgical_verified_cache import implementation_fingerprint
    from test_surgical_vessel_bleeding import scene as vessel_scene

    monkeypatch.setattr(bleeding, '_index_cache', OrderedDict())
    monkeypatch.setattr(bleeding, '_calibre_cache', OrderedDict())
    monkeypatch.setattr(mapping, '_model_cache', {})
    before = implementation_fingerprint()
    scene = vessel_scene(extra={mapping.PROPERTY: mapping.declaration(anatomy_only=True)})
    engine = SurgicalEngine(scene)
    segment = scene.properties[bleeding.PROPERTY]['segments'][0]
    bleeding.local_calibre(engine, segment['runs'][0][0], 0)
    mapping.declare(scene)
    assert before and before == implementation_fingerprint()


def test_two_fresh_processes_verify_one_host_checkpoint_and_reject_a_changed_event(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts'))
    from host_reopen_verifier import _verify_chain, verify_reopening
    from rehearse_glioma_walkthrough import DesktopEpisode

    host = sphere_host()
    layer = np.zeros_like(host.mri, dtype=bool)
    layer[59, 60, 73:90] = True
    metadata = thaw_json(host.metadata)
    metadata['anatomy_layers']['vessel'] = {'kind': 'vessels', 'label': 'MRA vessels', 'provenance': 'estimated'}
    host = replace(host, compartments={**host.compartments, 'vessel': layer},
                   source_compartments={**host.source_compartments, 'vessel': layer}, metadata=metadata)
    case, scene, marks = build_host_rehearsal(host, operative_scenario=True)
    assert 'vesselBleedingV1' in scene.properties  # A fresh engine populates its vessel index during restoration.
    source = tmp_path / 'source.ressectionlab'
    record = {'mapping': scene.regions, 'branches': {'main': SurgicalEngine(scene).snapshot()}, 'branchId': 'main',
              'position': 0, 'parents': {'main': None}, 'timeline': {'main': []}}
    save_case(case, source, artifacts={'surgical_toolbox': record})
    package = tmp_path / 'inspection.ressectionlab'
    with closing(BridgeSession(tmp_path / 'transfers')) as bridge:
        live = DesktopEpisode(bridge, source, tmp_path, marks, False)
        live.step('Inspect the field', {'slot': 'right', 'operation': 'inspect', 'duration': .1})
        live.save('inspection')
        witness = json.loads(package.with_suffix('.json').read_text())
        _, engine, archive, *_ = bridge.surgical_sessions[case.semantic_hash]
        witness['actions'][0]['events'].append({'unrecorded': True})
        with pytest.raises(ValueError, match='authoritative history at boundary 1'):
            _verify_chain(engine, live.last, archive['branches'][live.episode], witness)

    output = tmp_path / 'control'
    report = json.loads(verify_reopening(package, output).read_text())
    assert report['status'] == 'verified'
    cold, warm = report['phases']
    assert cold['pid'] != warm['pid']
    assert cold['canonicalReplayFirst'] == [0, 1] and cold['canonicalReplayLast'] == [1, 1]
    assert cold['cache']['misses'] == cold['cache']['publications'] == 1
    assert warm['canonicalReplayFirst'] is None and warm['cache']['hits'] >= 1
    assert warm['cache']['misses'] == warm['cache']['publications'] == 0
    assert cold['authoritativeHistorySha256'] == warm['authoritativeHistorySha256']
    assert all(Path(r['verifiedCacheDirectory']) == output / 'cache' / 'verified' for r in (cold, warm))
    with pytest.raises(FileExistsError):
        verify_reopening(package, output)
