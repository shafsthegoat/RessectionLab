"""Select the original (reference) implementation of optimised engine paths.

Engine-speed work keeps each replaced implementation callable so that a
differential run can prove the optimised path is bit-exact. The environment
variable ``RESECTIONLAB_REFERENCE_PATHS`` holds comma-separated path names
(for example ``fields,occupancy-lookup``); it is read once at import. Callers
must look the function up through this module (``reference_paths.use_reference``)
so that tests can substitute it.
"""
import os

REFERENCE_PATHS = frozenset(name.strip() for name in os.environ.get('RESECTIONLAB_REFERENCE_PATHS', '').split(',')
                            if name.strip())


def use_reference(name):
    """True when the original implementation of ``name`` is requested."""
    return name in REFERENCE_PATHS
