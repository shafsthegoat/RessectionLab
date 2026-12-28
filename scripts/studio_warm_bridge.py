"""Development bridge entry with a verified surgical cache root (desktop/electron/frozen-studio.cjs).

The repository bridge enables the verified cache only in a frozen (packaged) build. A studio live open sets
RL_DISPLAY_CACHE_ROOT; this entry names that directory and otherwise runs the ordinary bridge unchanged:
the cache's own keys, fingerprints and checks decide every admission, and a miss replays normally.
Run as: python -u studio_warm_bridge.py <desktop_bridge arguments>.
"""
import os
import sys
from pathlib import Path

from resectionlab import desktop_bridge

ROOT = Path(os.environ['RL_DISPLAY_CACHE_ROOT']).resolve()
_init = desktop_bridge.BridgeSession.__init__


def _with_cache(self, *args, **kwargs):
    _init(self, *args, **kwargs)
    self.surgical_cache_root = ROOT


desktop_bridge.BridgeSession.__init__ = _with_cache
sys.argv[0] = 'resectionlab.desktop_bridge'
raise SystemExit(desktop_bridge.main())
