"""Frozen Electron engine: JSONL only; no desktop framework imports."""
from multiprocessing import freeze_support
import sys

if __name__ == "__main__":
    freeze_support()
    if sys.argv[1:] == ["--native-probe"]:
        from resectionlab.native_runtime_probe import main
    elif sys.argv[1:] == ["--physics-probe"]:
        import os
        from pathlib import Path
        from resectionlab import physics_world

        os.environ.pop(physics_world.STALE_SOURCES, None)
        if not physics_world.available():
            raise SystemExit(f"Frozen physics build failed qualification: {physics_world.unavailable_reason()}")
        binary = Path(physics_world.module().__file__).resolve()
        if not binary.is_relative_to(Path(sys.executable).resolve().parent):
            raise SystemExit(f"Physics build outside frozen engine: {binary}")
        print(physics_world.receipt()["binarySha256"])
        raise SystemExit(0)
    else:
        from resectionlab.desktop_bridge import main
    raise SystemExit(main())
