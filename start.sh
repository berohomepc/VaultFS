#!/usr/bin/env bash
# Launch a VaultFS instance that has already been set up by install.sh.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
VENV="$BACKEND/.venv"

if [ ! -d "$VENV" ] || [ ! -f "$BACKEND/.env" ]; then
    echo "VaultFS is not set up yet. Run ./install.sh first." >&2
    exit 1
fi

# shellcheck disable=SC1091
source "$VENV/bin/activate"
cd "$BACKEND"
exec uvicorn main:app --host 0.0.0.0 --port 8000
