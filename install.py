#!/usr/bin/env python3
"""VaultFS — cross-platform installer.

Works on Linux, macOS, and Windows. Pure stdlib, no external dependencies
beyond what the user must already have installed (Python 3.10+, Node 18+, npm).

Usage:
  python install.py             # set up everything and start the server
  python install.py setup       # set up only, do not start
  python install.py start       # start the server (assume setup is done)
  python install.py --reset     # WIPE backend/data and start fresh
"""

from __future__ import annotations

import argparse
import os
import platform
import secrets
import shutil
import stat
import subprocess
import sys
from pathlib import Path

# ── paths ────────────────────────────────────────────────────────────────────

ROOT     = Path(__file__).parent.resolve()
BACKEND  = ROOT / "backend"
FRONTEND = ROOT / "frontend"
VENV     = BACKEND / ".venv"
ENV_FILE = BACKEND / ".env"
DATA_DIR = BACKEND / "data"

IS_WINDOWS = platform.system() == "Windows"

# Enable ANSI escape sequences in legacy cmd.exe (Win10+).
if IS_WINDOWS:
    os.system("")


# ── tiny terminal helpers ────────────────────────────────────────────────────

def _c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m"

def bold(t: str)   -> str: return _c(t, "1")
def green(t: str)  -> str: return _c(t, "32")
def red(t: str)    -> str: return _c(t, "31")
def yellow(t: str) -> str: return _c(t, "33")

def die(msg: str) -> None:
    print(red(msg), file=sys.stderr)
    sys.exit(1)

def step(n: int, total: int, msg: str) -> None:
    print(bold(f"[{n}/{total}] {msg}"))


# ── platform helpers ─────────────────────────────────────────────────────────

def venv_python() -> Path:
    if IS_WINDOWS:
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"

def run(cmd: list[str], *, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    # shell=True on Windows lets PATHEXT resolve npm -> npm.cmd transparently.
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        check=check,
        shell=IS_WINDOWS,
    )


# ── steps ────────────────────────────────────────────────────────────────────

def check_prereqs() -> None:
    step(1, 5, "Checking prerequisites")

    if sys.version_info < (3, 10):
        die(f"Python 3.10+ required, found {sys.version_info[0]}.{sys.version_info[1]}")
    print(green(f"  python {sys.version_info[0]}.{sys.version_info[1]}  ✓"))

    node_path = shutil.which("node")
    if not node_path:
        die("Missing required tool: node\n    Install Node.js 18+ and re-run.")
    try:
        node_ver = subprocess.check_output([node_path, "--version"], text=True).strip()
    except subprocess.SubprocessError:
        die("Could not run `node --version`.")
    print(green(f"  node {node_ver}  ✓"))

    if not (shutil.which("npm") or shutil.which("npm.cmd")):
        die("Missing required tool: npm")


def setup_venv() -> Path:
    step(2, 5, "Setting up backend virtualenv")
    if not VENV.exists():
        run([sys.executable, "-m", "venv", str(VENV)])
    py = venv_python()
    run([str(py), "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    run([str(py), "-m", "pip", "install", "--quiet", "-r", str(BACKEND / "requirements.txt")])
    print(green("  backend dependencies installed"))
    return py


def prepare_env() -> None:
    step(3, 5, "Preparing configuration")
    if ENV_FILE.exists():
        print(yellow("  backend/.env already exists — keeping it"))
        return
    jwt = secrets.token_hex(32)
    ENV_FILE.write_text(
        "STORAGE_PATH=./data/storage\n"
        "DB_PATH=./data/index.db\n"
        "\n"
        f"JWT_SECRET={jwt}\n"
        "JWT_ACCESS_EXPIRE_MINUTES=60\n"
        "JWT_REFRESH_EXPIRE_DAYS=30\n",
        encoding="utf-8",
    )
    try:
        os.chmod(ENV_FILE, stat.S_IRUSR | stat.S_IWUSR)  # 600 — best effort
    except OSError:
        pass  # Windows ACLs ignore POSIX modes; nothing to do.
    print(green("  generated backend/.env with a random JWT_SECRET"))


def build_frontend() -> None:
    step(4, 5, "Building frontend")
    node_modules = FRONTEND / "node_modules"
    lock_file = FRONTEND / "package-lock.json"
    if not node_modules.exists():
        if lock_file.exists():
            run(["npm", "ci", "--no-audit", "--no-fund"], cwd=FRONTEND)
        else:
            run(["npm", "install", "--no-audit", "--no-fund"], cwd=FRONTEND)
    run(["npm", "run", "build", "--silent"], cwd=FRONTEND)
    print(green("  frontend bundle written to frontend/dist"))


def start_server(py: Path) -> None:
    step(5, 5, "Starting VaultFS")
    print("Open http://localhost:8000 once the server is up.")
    print("Press Ctrl+C to stop.\n")
    try:
        run(
            [str(py), "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"],
            cwd=BACKEND,
            check=False,
        )
    except KeyboardInterrupt:
        pass


def do_reset() -> None:
    if DATA_DIR.exists() and any(DATA_DIR.iterdir()):
        print(yellow("About to delete backend/data (DB + uploaded files)."))
        try:
            ans = input("  Type 'yes' to confirm: ").strip()
        except EOFError:
            ans = ""
        if ans != "yes":
            die("Aborted.")
        shutil.rmtree(DATA_DIR)
        print(green("  backend/data wiped"))
    if ENV_FILE.exists():
        ENV_FILE.unlink()
        print(green("  backend/.env removed (will be regenerated)"))


# ── main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="install.py",
        description="VaultFS one-shot installer (cross-platform).",
    )
    parser.add_argument(
        "mode",
        nargs="?",
        default="run",
        choices=["run", "setup", "start"],
        help="run: install + start (default); setup: install only; start: launch only.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="WIPE backend/data (DB + uploaded files) before installing.",
    )
    args = parser.parse_args()

    if args.reset:
        do_reset()

    if args.mode == "start":
        if not VENV.exists() or not ENV_FILE.exists():
            die("VaultFS is not set up yet. Run `python install.py setup` first.")
        start_server(venv_python())
        return

    check_prereqs()
    py = setup_venv()
    prepare_env()
    build_frontend()

    if args.mode == "setup":
        step(5, 5, "Setup complete")
        print("Run `python install.py start` (or ./start.sh) to launch the server.")
        return

    start_server(py)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        die(f"\nCommand failed with exit code {e.returncode}: {' '.join(map(str, e.cmd))}")
    except KeyboardInterrupt:
        print()
        sys.exit(130)
