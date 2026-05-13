#!/usr/bin/env bash
# Convenience wrapper around install.py for Linux / macOS / WSL.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if command -v python3 >/dev/null 2>&1; then
    exec python3 "$HERE/install.py" "$@"
elif command -v python >/dev/null 2>&1; then
    exec python "$HERE/install.py" "$@"
else
    echo "python3 (3.10+) is required but not found in PATH." >&2
    exit 1
fi
