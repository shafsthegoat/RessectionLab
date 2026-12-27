# Engine dependency lock

`requirements-lock.txt` holds the exact installed versions for the Python engine plus research, test and build tools. It
includes VTK 9.7.0 for native surface preparation (direct `vtkmodules` imports), matching the `anatomy` extra. Source
runs that prepare uncached meshes need VTK even though the desktop uses Three.js. `scripts/build_electron_sidecar.py`
bundles that VTK geometry closure and excludes PySide6, PyQt6 and the `vtk` umbrella import; see
[Electron packaging](electron-packaging.md).

The historical Qt interface, its lock file and its launchers were retired on December 22, 2026
([storage ledger](local-storage-ledger.md#december-22-retired-research-code)).

A clean-environment installation of this lock has not been performed, and other platforms and Python versions are not
validated.
