"""The implementation epoch stays available on the real tree without trusting what it cannot pin.

``surgical_proof_cache.implementation_epoch`` is None as soon as one global of the
proof domain cannot be fingerprinted, and every proof cache then silently stops
reusing verdicts. These tests keep the epoch available on the working tree
(naming the first rejected global when it is not) and keep the refusal of
anything that is neither a fingerprinted project definition nor a library
callable identified by module and name in the pinned interpreter or numerical
libraries.
"""
import contextlib
import functools
import importlib
import importlib.util
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pytest
import scipy.sparse.csgraph

from resectionlab import surgical_proof_cache as proofs

ROOT = Path(__file__).resolve().parents[1]

CHILD = '''
import importlib, json, types
from resectionlab import surgical_proof_cache as proofs
from resectionlab.surgical_verified_cache import _MODULES
epoch = proofs.implementation_epoch()
rejected = []
if epoch is None:
    for name in dict.fromkeys((*_MODULES, *proofs._DOMAIN, *proofs._LIGHT_MODULES)):
        module = importlib.import_module('resectionlab.' + name)
        for key, value in sorted(vars(module).items()):
            probe = types.ModuleType(name)
            setattr(probe, key, value)
            try: proofs._namespace(probe, [])
            except Exception as error: rejected.append([name, key, str(error)])
print(json.dumps({'epoch': epoch, 'rejected': rejected}))
'''


def probe_module(**values):
    module = types.ModuleType('probe')
    vars(module).update(values)
    return module


def test_fresh_interpreter_has_an_implementation_epoch():
    completed = subprocess.run([sys.executable, '-c', CHILD], cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert completed.returncode == 0, completed.stderr[-2000:]
    report = json.loads(completed.stdout.strip().splitlines()[-1])
    # A rejected global (module, name, reason) means every ProofCache refuses reuse.
    assert report['epoch'] is not None, report['rejected'] or 'rejected outside the module namespaces'


def custom_function():
    return 1


class CustomCallable:
    def __call__(self): return 1


def test_project_free_custom_function_is_still_refused():
    with pytest.raises(TypeError, match='Custom proof function'):
        proofs._default(custom_function, _pairs=[])
    with pytest.raises(TypeError, match='Custom proof function'):
        proofs._namespace(probe_module(custom_function=custom_function), [])


@pytest.mark.parametrize('name', ['dumps', 'impostor'])
def test_function_claiming_a_library_module_is_refused_unless_bound_there(name):
    def impostor(): return 1
    impostor.__module__, impostor.__name__ = 'json', name
    with pytest.raises(TypeError, match='Custom proof function'):
        proofs._default(impostor, _pairs=[])


def test_standard_library_functions_and_classes_are_identified_by_module_and_name():
    for function in (json.dumps, importlib.import_module, importlib.util.find_spec, functools.lru_cache):
        assert proofs._default(function, _pairs=[])[1] is function
    assert proofs._namespace(probe_module(nullcontext=contextlib.nullcontext), [])[0][1].value is contextlib.nullcontext

    class Impostor: pass
    Impostor.__module__ = 'contextlib'
    with pytest.raises(TypeError, match='Custom proof class'):
        proofs._namespace(probe_module(Impostor=Impostor), [])


def test_only_modules_loaded_from_the_interpreter_stdlib_directory_count_as_stdlib(tmp_path):
    assert proofs._stdlib_module(json) and proofs._stdlib_module(importlib.util)
    assert proofs._RUNTIME[:2] == (sys.implementation.name, sys.version)
    shadow = types.ModuleType('json')
    shadow.__file__ = str(tmp_path / 'json.py')
    assert not proofs._stdlib_module(shadow)
    shadow.__file__ = os.path.join(proofs._STDLIB_ROOT, 'site-packages', 'json', '__init__.py')
    assert not proofs._stdlib_module(shadow)
    third_party = types.ModuleType('numpy')
    third_party.__file__ = os.path.join(proofs._STDLIB_ROOT, 'numpy.py')
    assert not proofs._stdlib_module(third_party)
    assert not proofs._stdlib_module(types.ModuleType('json'))
    assert not proofs._stdlib_module(None)


def test_custom_callables_and_lookalikes_are_still_refused():
    with pytest.raises(TypeError, match='Custom callable cannot confer proof authority'):
        proofs._namespace(probe_module(custom=CustomCallable()), [])
    wrapper = types.SimpleNamespace(__wrapped__=np.linalg.det)
    with pytest.raises(TypeError):
        proofs._default(wrapper, _pairs=[])


def test_numpy_dispatchers_are_qualified_by_their_implementation_function():
    entry = proofs._namespace(probe_module(det=np.linalg.det), [])[0]
    assert entry[0] == 'det' and entry[1][0] == 'dispatcher' and entry[1][1] is np.linalg.det
    assert entry[1][2][1] is np.linalg.det.__wrapped__ and entry[1][2][2] == np.linalg.det.__wrapped__.__code__


def test_scipy_extension_function_is_pinned_by_its_binary_file():
    function = scipy.sparse.csgraph.connected_components
    entry = proofs._namespace(probe_module(connected_components=function), [])[0][1]
    location = sys.modules[function.__module__].__file__
    info = os.stat(location)
    assert entry[:3] == ('extension', function, location)
    assert entry[3:8] == (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    assert entry[8] == proofs._default(function.__defaults__)


@pytest.fixture
def project(monkeypatch):
    """A module of the proof domain, so that implementation_epoch fingerprints it too."""
    name = 'resectionlab.zz_epoch_probe'
    module = types.ModuleType(name)
    monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(proofs, '_DOMAIN', (*proofs._DOMAIN, name.removeprefix('resectionlab.')))

    def define(label):
        def function(value): return value + 1
        function.__module__, function.__name__ = name, label
        setattr(module, label, function)
        return function
    return types.SimpleNamespace(module=module, define=define)


def test_memo_of_a_project_function_is_fingerprinted_by_function_and_parameters(project):
    wrapper = functools.lru_cache(maxsize=2)(project.define('square'))
    setattr(project.module, 'square', wrapper)
    first = proofs._default(wrapper, _pairs=[])
    assert first[:2] == ('memo', wrapper) and first[2] == (dict, (('maxsize', (int, 2)), ('typed', (bool, False))))
    other = functools.lru_cache(maxsize=3)(wrapper.__wrapped__)
    setattr(project.module, 'square', other)
    assert proofs._default(other, _pairs=[])[2] != first[2]
    setattr(project.module, 'square', wrapper)
    wrapper.__wrapped__.__code__ = (lambda value: value * 2).__code__
    assert proofs._default(wrapper, _pairs=[]) != first


def test_memo_of_an_unbound_or_non_project_function_is_refused(project):
    foreign = functools.lru_cache(maxsize=2)(custom_function)
    with pytest.raises(TypeError, match='Custom proof memo'):
        proofs._default(foreign, _pairs=[])
    unbound = functools.lru_cache(maxsize=2)(project.define('alias'))
    with pytest.raises(TypeError, match='Custom proof memo'):
        proofs._default(unbound, _pairs=[])
    setattr(project.module, 'alias', unbound)
    assert proofs._default(unbound, _pairs=[])[0] == 'memo'
    for kind in (CustomCallable(), functools.partial(custom_function)):
        with pytest.raises(TypeError, match='Custom callable cannot confer proof authority'):
            proofs._namespace(probe_module(custom=kind), [])


def test_epoch_drops_memoised_results_when_the_implementation_changes(project):
    function = project.define('cached')
    wrapper = functools.lru_cache(maxsize=4)(function)
    setattr(project.module, 'cached', wrapper)
    epoch = proofs.implementation_epoch()
    assert epoch is not None
    assert wrapper(1) == 2 and wrapper.cache_info().currsize == 1
    assert proofs.implementation_epoch() == epoch and wrapper.cache_info().currsize == 1
    function.__code__ = (lambda value: value + 10).__code__
    changed = proofs.implementation_epoch()
    assert changed is not None and changed != epoch
    assert wrapper.cache_info().currsize == 0 and wrapper(1) == 11


def test_changed_project_function_code_changes_the_epoch(project):
    function = project.define('plain')
    epoch = proofs.implementation_epoch()
    assert epoch is not None
    function.__code__ = (lambda value: value - 1).__code__
    assert proofs.implementation_epoch() not in (None, epoch)


def test_unfingerprintable_custom_global_makes_the_epoch_unavailable(project):
    assert proofs.implementation_epoch() is not None
    project.module.custom = CustomCallable()
    assert proofs.implementation_epoch() is None
    del project.module.custom
    project.module.custom_function = custom_function
    assert proofs.implementation_epoch() is None
    del project.module.custom_function
    assert proofs.implementation_epoch() is not None


def test_admit_default_profile_is_the_bridge_profile_and_the_default_is_fingerprintable():
    import inspect
    from resectionlab import surgical_action_contract as contract

    class Engine:
        def _validate(self, action): return 1.0, [{'position': [0., 0., 0.]}]

    assert inspect.signature(contract.admit).parameters['profile'].default is None
    proofs._default(contract.admit, _pairs=[])
    action = {'operation': 'move', 'slot': 'left'}
    assert contract.admit(Engine(), action) == contract.admit(Engine(), action, contract.BRIDGE_PROFILE)
    limited = contract.AdmissionProfile(max_action_seconds=.5)
    with pytest.raises(ValueError, match='Action exceeds RL duration limit'):
        contract.admit(Engine(), action, limited)
