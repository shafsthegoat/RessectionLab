"""Explicit local build of the optional ``resectionlab._material_cpp`` extension.

It holds the native polytope builder of material boundary ``pia-clipped-v3``
(``surgical_material_native``). Run ``python -m resectionlab.build_material_native``
from a source checkout. It compiles ``material_native.cpp`` next to this file and
writes ``_material_cpp.build.json``, which binds the binary to the
source and to this recipe by SHA-256. ``setup.py`` and the other extensions are
not touched. Nothing compiles when the simulator imports a module; without the
build the Python reference builder runs and gives the same polytopes.

The binary is compiled under a temporary name in this directory and renamed into
place in one step, then the receipt likewise: a process that already loaded the
old binary keeps it, and one that starts in between finds a receipt mismatch and
runs the Python reference until the receipt follows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sysconfig
import tempfile

SCHEMA = 'resectionlab-material-cpp-build-v1'
MODULE = 'resectionlab._material_cpp'
SOURCE = 'material_native.cpp'
RECEIPT = '_material_cpp.build.json'
# Same arithmetic contract as the other extensions: no fast math, no implicit fused multiply-add
# (the builder's fused products are explicit std::fma calls).
FLAGS = ('-O3', '-fno-fast-math', '-ffp-contract=off')


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(*, verbose=False):
    """Compile in place and return the manifest that was written."""
    import pybind11
    from pybind11.setup_helpers import Pybind11Extension, build_ext
    from setuptools import Distribution

    package = Path(__file__).resolve().parent
    source = package / SOURCE
    extension = Pybind11Extension(MODULE, [str(source)], cxx_std=17, extra_compile_args=list(FLAGS))
    distribution = Distribution({'name': 'resectionlab-material', 'ext_modules': [extension],
                                 'package_dir': {'': str(package.parent)}})
    distribution.verbose = verbose
    with tempfile.TemporaryDirectory() as scratch, tempfile.TemporaryDirectory(dir=package, prefix='.build-') as staged:
        command = build_ext(distribution)
        command.inplace = False
        command.build_temp = scratch
        command.build_lib = staged
        command.ensure_finalized()
        command.run()
        built = Path(command.get_ext_fullpath(MODULE)).resolve()
        compiler = command.compiler.compiler_cxx[0]
        binary = package / built.name
        digest = _digest(built)
        os.replace(built, binary)                    # one rename: the loaded binary is never overwritten in place
    manifest = {'schema': SCHEMA, 'module': MODULE, 'sourceSha256': _digest(source),
                'recipeSha256': _digest(__file__), 'binaryName': binary.name, 'binarySha256': digest,
                'flags': list(FLAGS), 'cppStandard': 17, 'pybind11': pybind11.__version__,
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
