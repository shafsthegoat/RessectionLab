#!/bin/zsh
# Sidecar interpreter for frozen-studio live opens with a verified cache root: the bridge module entry
# runs through scripts/studio_warm_bridge.py (it only names the cache directory); anything else is plain Python.
PY="${0:A:h}/../../.venv/bin/python"
if [[ "$1" == "-u" && "$2" == "-m" && "$3" == "resectionlab.desktop_bridge" ]]; then
  shift 3; exec "$PY" -u "${0:A:h}/../../scripts/studio_warm_bridge.py" "$@"
fi
exec "$PY" "$@"
