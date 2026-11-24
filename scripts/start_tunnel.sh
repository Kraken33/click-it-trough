#!/usr/bin/env bash
# ==============================================================================
# USB Port Forwarding Tunnel for WebDriverAgent (Port 8100)
# Supports both modern iOS 17/18+ CoreDevice IPv6 tunnels and legacy usbmux
# ==============================================================================

set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ -f "$DIR/.venv/bin/python3" ]; then
    PY_BIN="$DIR/.venv/bin/python3"
elif command -v python3 &>/dev/null; then
    PY_BIN="python3"
else
    echo "❌ Error: Python 3 not found in .venv."
    exit 1
fi

if [ "$#" -eq 0 ]; then
    exec "$PY_BIN" "$DIR/scripts/start_tunnel.py" 8100
else
    exec "$PY_BIN" "$DIR/scripts/start_tunnel.py" "$@"
fi
