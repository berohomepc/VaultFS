#!/usr/bin/env bash
# VaultFS — one-shot installer.
#   ./install.sh           # set up everything and start the server
#   ./install.sh setup     # set up only, do not start
#   ./install.sh --reset   # WIPE backend/data (db + storage) and start fresh
#
# On a fresh install the backend will generate a random admin login/password
# and print them ONCE in the terminal. There is no second chance — write
# them down before closing the window.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
VENV="$BACKEND/.venv"
ENV_FILE="$BACKEND/.env"
DATA_DIR="$BACKEND/data"

c_red()    { printf '\033[31m%s\033[0m\n' "$*"; }
c_green()  { printf '\033[32m%s\033[0m\n' "$*"; }
c_yellow() { printf '\033[33m%s\033[0m\n' "$*"; }
c_bold()   { printf '\033[1m%s\033[0m\n' "$*"; }

# ── argument parsing ─────────────────────────────────────────────────────────

MODE="run"
RESET=0
for arg in "$@"; do
    case "$arg" in
        setup)   MODE="setup" ;;
        --reset) RESET=1 ;;
        -h|--help)
            sed -n '2,8p' "$0"
            exit 0
            ;;
        *)
            c_red "Unknown argument: $arg"
            exit 1
            ;;
    esac
done

if [ "$RESET" = "1" ]; then
    if [ -d "$DATA_DIR" ] && [ -n "$(ls -A "$DATA_DIR" 2>/dev/null)" ]; then
        c_yellow "About to delete backend/data (DB + uploaded files)."
        read -r -p "  Type 'yes' to confirm: " ans
        if [ "$ans" != "yes" ]; then
            c_red "Aborted."
            exit 1
        fi
        rm -rf "$DATA_DIR"
        c_green "  backend/data wiped"
    fi
    # also drop the old .env so a fresh JWT_SECRET is generated
    rm -f "$ENV_FILE"
fi

# ── dependency checks ────────────────────────────────────────────────────────

need() {
    if ! command -v "$1" >/dev/null 2>&1; then
        c_red "Missing required tool: $1"
        echo "    Install it and re-run ./install.sh"
        exit 1
    fi
}

c_bold "[1/5] Checking prerequisites"
need python3
need node
need npm

PY_VERSION="$(python3 -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
PY_OK="$(python3 -c 'import sys; print(1 if sys.version_info >= (3, 10) else 0)')"
if [ "$PY_OK" != "1" ]; then
    c_red "Python 3.10+ required, found $PY_VERSION"
    exit 1
fi
c_green "  python3 $PY_VERSION  ✓"
c_green "  node $(node --version)  ✓"

# ── backend venv + deps ──────────────────────────────────────────────────────

c_bold "[2/5] Setting up backend virtualenv"
if [ ! -d "$VENV" ]; then
    python3 -m venv "$VENV"
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"
python -m pip install --quiet --upgrade pip
pip install --quiet -r "$BACKEND/requirements.txt"
c_green "  backend dependencies installed"

# ── .env generation ──────────────────────────────────────────────────────────

c_bold "[3/5] Preparing configuration"
if [ ! -f "$ENV_FILE" ]; then
    JWT_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
    cat > "$ENV_FILE" <<EOF
STORAGE_PATH=./data/storage
DB_PATH=./data/index.db

JWT_SECRET=$JWT_SECRET
JWT_ACCESS_EXPIRE_MINUTES=60
JWT_REFRESH_EXPIRE_DAYS=30
EOF
    chmod 600 "$ENV_FILE"
    c_green "  generated backend/.env with a random JWT_SECRET"
else
    c_yellow "  backend/.env already exists — keeping it"
fi

# ── frontend build ───────────────────────────────────────────────────────────

c_bold "[4/5] Building frontend"
cd "$FRONTEND"
if [ ! -d "node_modules" ] || [ ! -f "node_modules/.package-lock.json" ]; then
    npm ci --no-audit --no-fund
fi
npm run build --silent
c_green "  frontend bundle written to frontend/dist"

# ── start (unless setup-only) ────────────────────────────────────────────────

if [ "$MODE" = "setup" ]; then
    c_bold "[5/5] Setup complete"
    echo "Run ./start.sh to launch the server."
    exit 0
fi

c_bold "[5/5] Starting VaultFS"
echo "Open http://localhost:8000 once the server is up."
echo "Press Ctrl+C to stop."
echo
cd "$BACKEND"
exec uvicorn main:app --host 0.0.0.0 --port 8000
