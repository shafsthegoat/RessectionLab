"""The one home of the real Sandbox start used by the episode tests (optional local data, git-ignored).

``RESECTIONLAB_SANDBOX_START`` names a prepared package (``cusa-standoff.ressectionlab`` with its
``registered-site.json`` beside it). Otherwise the PTNT_9458 corridor-1 start prepared under the current integrated
configuration (persistence revision 1, tube contact revision 2) when it exists, else the earlier start of
December 12 (``b6``, configuration ``50f924e2``). Tests that need it skip when none exists.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT = ROOT / 'testcases/outputs/sandbox-20261213/world/ptnt9458-corridor-1/cusa-standoff.ressectionlab'
EARLIER = ROOT / 'testcases/outputs/patient-to-surgery-20261212/b6/corridor-1/start-final/cusa-standoff.ressectionlab'


def sandbox_start():
    named = os.environ.get('RESECTIONLAB_SANDBOX_START')
    if named:
        return Path(named)
    return CURRENT if CURRENT.exists() else EARLIER


SANDBOX_START = sandbox_start()


def declared_tissue_mechanics(package=None):
    """The start's effective Hex8 declaration from its ``prepared-start.json`` receipt ({} when absent)."""
    import json
    receipt = Path(package or SANDBOX_START).parent / 'prepared-start.json'
    if not receipt.exists():
        return {}
    return json.loads(receipt.read_text()).get('effectiveDeclarations', {}).get('tissueMechanics') or {}
