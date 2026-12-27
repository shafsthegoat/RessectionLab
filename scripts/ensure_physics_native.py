"""Development launcher: reuse a qualified resident world or build one before Electron starts."""
from importlib import invalidate_caches
import os

from resectionlab import build_physics_native, physics_world


def main():
    os.environ.pop(physics_world.STALE_SOURCES, None)
    native, reason = physics_world._load()
    if native is not None:
        return
    print(f'Building resident physics world: {reason}', flush=True)
    build_physics_native.build()
    invalidate_caches()
    if not physics_world.available():
        raise SystemExit(f'Physics build failed qualification: {physics_world.unavailable_reason()}')


if __name__ == '__main__':
    main()
