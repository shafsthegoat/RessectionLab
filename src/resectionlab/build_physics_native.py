"""Explicit local build of the optional ``resectionlab._physics_cpp`` extension (the resident native physics world).

Run ``python -m resectionlab.build_physics_native`` from a source checkout. It compiles every translation unit of
``physics/`` (one per subsystem; ``bindings.cpp`` is the only one that includes pybind11) and writes
``_physics_cpp.build.json``, which binds the binary to every source and header and to this recipe by SHA-256.
Nothing compiles when a module is imported; without the build ``physics_world.available()`` is False and a Sandbox
start is refused (Rehearse uses the Python engine either way).

Before the binary is put in place the recipe proves that the physics translation units are free of Python:

* each one compiles on its own with no Python or pybind11 include path (``-fsyntax-only``);
* ``nm -u`` of each of their object files names no Python symbol (``Py``/``_Py`` prefixes, ``pybind11``):
  the receipt records ``physicsObjectsPythonSymbols: 0``; any other count fails the build.

The binary is compiled under a temporary name in this directory and renamed into place in one step, then the receipt
likewise: a process that already loaded the old binary keeps it, and one that starts in between finds a receipt
mismatch and reports the extension unavailable until the receipt follows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sysconfig
import tempfile

SCHEMA = 'resectionlab-physics-cpp-build-v1'
MODULE = 'resectionlab._physics_cpp'
SOURCE_DIR = 'physics'
BINDINGS = 'bindings.cpp'
RECEIPT = '_physics_cpp.build.json'
MSVC = os.name == 'nt'
# Same arithmetic contract as the other extensions: no fast math, no implicit fused multiply-add.
FLAGS = (('/O2', '/fp:precise', '/GL-', '/utf-8', '/D_USE_MATH_DEFINES') if MSVC else
         ('-O3', '-fno-fast-math', '-ffp-contract=off'))
_PYTHON_SYMBOL = re.compile(r'^_*Py|pybind11')


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_files(package=None):
    """Every C++ source and header of the world, sorted by name."""
    root = (Path(package) if package else Path(__file__).resolve().parent) / SOURCE_DIR
    return sorted(p for p in root.iterdir() if p.suffix in ('.cpp', '.hpp'))


def source_digests(package=None):
    return {f'{SOURCE_DIR}/{p.name}': _digest(p) for p in source_files(package)}


def _python_symbols(objects):
    found = {}
    for obj in objects:
        if MSVC:                                     # no nm; COFF keeps its import and mangled names as plain text
            if bad := re.findall(rb'__imp__?Py\w*|pybind11', obj.read_bytes()):
                found[obj.name] = bad
            continue
        listing = subprocess.run(['nm', '-u', str(obj)], check=True, capture_output=True, text=True).stdout
        names = [line.split()[-1] for line in listing.splitlines() if line.strip()]
        bad = [name for name in names if _PYTHON_SYMBOL.search(name)]
        if bad:
            found[obj.name] = bad
    return found


def _standalone(compiler, sources):
    """Each physics unit compiles with no Python include path at all."""
    failures = {}
    for source in sources:
        run = subprocess.run([compiler, '-std=c++17', '-fsyntax-only', *FLAGS, '-I', str(source.parent), str(source)],
                             capture_output=True, text=True)
        if run.returncode:
            failures[source.name] = run.stderr[-2000:]
    return failures


def build(*, verbose=False):
    """Compile in place and return the manifest that was written."""
    import pybind11
    from pybind11.setup_helpers import Pybind11Extension, build_ext
    from setuptools import Distribution

    package = Path(__file__).resolve().parent
    sources = [p for p in source_files(package) if p.suffix == '.cpp']
    physics_units = [p for p in sources if p.name != BINDINGS]
    for unit in source_files(package):
        if unit.name != BINDINGS and re.search(r'#\s*include\s*[<"](Python\.h|pybind11)', unit.read_text(encoding='utf-8')):
            raise SystemExit(f'{unit.name} includes Python; only {BINDINGS} may')
    extension = Pybind11Extension(MODULE, [str(p) for p in sources], cxx_std=17, extra_compile_args=list(FLAGS),
                                  include_dirs=[str(package / SOURCE_DIR)])
    distribution = Distribution({'name': 'resectionlab-physics', 'ext_modules': [extension],
                                 'package_dir': {'': str(package.parent)}})
    distribution.verbose = verbose
    with tempfile.TemporaryDirectory() as scratch, tempfile.TemporaryDirectory(dir=package, prefix='.build-') as staged:
        command = build_ext(distribution)
        command.inplace = False
        command.build_temp = scratch
        command.build_lib = staged
        command.ensure_finalized()
        command.run()
        compiler = command.compiler.cc if MSVC else command.compiler.compiler_cxx[0]
        objects = {p.stem: p for p in Path(scratch).rglob('*' + command.compiler.obj_extension)}
        missing = [p.stem for p in physics_units if p.stem not in objects]
        if missing:
            raise SystemExit(f'object files not found for {missing}')
        physics_objects = [objects[p.stem] for p in physics_units]
        symbols = _python_symbols(physics_objects)
        if symbols:
            raise SystemExit(f'physics objects reference Python symbols: {symbols}')
        standalone = {} if MSVC else _standalone(compiler, physics_units)
        if standalone:
            raise SystemExit(f'physics units do not compile without Python: {standalone}')
        built = Path(command.get_ext_fullpath(MODULE)).resolve()
        binary = package / built.name
        digest = _digest(built)
        os.replace(built, binary)                    # one rename: the loaded binary is never overwritten in place
    manifest = {'schema': SCHEMA, 'module': MODULE, 'sources': source_digests(package),
                'recipeSha256': _digest(__file__), 'binaryName': binary.name, 'binarySha256': digest,
                'flags': list(FLAGS), 'cppStandard': 17, 'pybind11': pybind11.__version__,
                'physicsObjects': sorted(p.name for p in physics_objects), 'physicsObjectsPythonSymbols': 0,
                'physicsStandaloneCompile': 'not run' if MSVC else 'ok',
                'compiler': shutil.which(compiler) or compiler,
                'python': {'version': platform.python_version(), 'abi': sysconfig.get_config_var('SOABI')},
                'platform': {'system': platform.system(), 'machine': platform.machine()}}
    receipt = package / (RECEIPT + '.next')
    receipt.write_text(json.dumps(manifest, sort_keys=True, indent=2) + '\n')
    os.replace(receipt, package / RECEIPT)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--verbose', action='store_true')
    arguments = parser.parse_args(argv)
    print(json.dumps(build(verbose=arguments.verbose), indent=2))


if __name__ == '__main__':
    main()
