#!/bin/sh
# Launch the frozen-state stand-in bridge with Electron's own Node (set by main for --frozen-state).
ELECTRON_RUN_AS_NODE=1 exec "$RL_FROZEN_NODE" "$(dirname "$0")/frozen-bridge.cjs" "$@"
