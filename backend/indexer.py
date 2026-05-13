"""
Background file indexer.

- On startup: full scan of STORAGE, compares content_hash to detect changes.
- Runtime: watchdog monitors filesystem events and queues re-index tasks.
- FTS: text content is extracted only for text/* and a small whitelist of
  other text-like types; files larger than settings.fts_max_file_bytes are skipped.
"""

import hashlib
import logging
import mimetypes
import queue
import sqlite3
import threading
import time
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from config import settings

logger = logging.getLogger(__name__)

STORAGE = Path(settings.storage_path).resolve()

_queue: queue.Queue[Path | None] = queue.Queue()

TEXT_MIME_PREFIXES = ("text/",)
TEXT_MIME_EXTRA = {
    "application/json",
    "application/xml",
    "application/javascript",
    "application/x-yaml",
    "application/toml",
}


def _is_indexable(path: Path) -> bool:
    mime, _ = mimetypes.guess_type(path.name)
    if mime is None:
        return False
    if any(mime.startswith(p) for p in TEXT_MIME_PREFIXES):
        return True
    return mime in TEXT_MIME_EXTRA


def _file_hash(path: Path) -> str:
    # BLAKE2b is faster than SHA-256 and cryptographically sound (L-1)
    h = hashlib.blake2b(digest_size=32)
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _db_conn() -> sqlite3.Connection:
    # Each thread creates its own connection — check_same_thread=True (default) is correct (L-3)
    con = sqlite3.connect(settings.db_path)
    con.execute("PRAGMA journal_mode=WAL")
    con.row_factory = sqlite3.Row
    return con


def _upsert_file(con: sqlite3.Connection, path: Path) -> None:
    if not path.exists():
        return

    rel = str(path.relative_to(STORAGE))
    stat = path.stat()
    mime, _ = mimetypes.guess_type(path.name)
    is_dir = path.is_dir()
    parent = str(path.parent.relative_to(STORAGE)) if path.parent != STORAGE else ""

    new_hash = _file_hash(path) if path.is_file() else None

    row = con.execute("SELECT id, content_hash FROM files WHERE path = ?", (rel,)).fetchone()

    if row:
        file_id = row["id"]
        if row["content_hash"] == new_hash:
            return  # unchanged
        con.execute(
            "UPDATE files SET name=?, parent_path=?, is_dir=?, size=?, mime_type=?, "
            "modified_at=?, content_hash=?, indexed_at=? WHERE id=?",
            (path.name, parent, is_dir, stat.st_size if not is_dir else None,
             mime, stat.st_mtime, new_hash, time.time(), file_id),
        )
    else:
        cur = con.execute(
            "INSERT INTO files(path, name, parent_path, is_dir, size, mime_type, "
            "created_at, modified_at, content_hash, indexed_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (rel, path.name, parent, is_dir,
             stat.st_size if not is_dir else None,
             mime, stat.st_ctime, stat.st_mtime, new_hash, time.time()),
        )
        file_id = cur.lastrowid

    # Update FTS for text files
    con.execute("DELETE FROM file_fts WHERE file_id = ?", (file_id,))
    if path.is_file() and _is_indexable(path) and stat.st_size <= settings.fts_max_file_bytes:
        try:
            text = path.read_text(errors="replace")
            con.execute("INSERT INTO file_fts(file_id, content) VALUES(?,?)", (file_id, text))
        except Exception:
            pass

    con.commit()


def _delete_entry(con: sqlite3.Connection, rel: str) -> None:
    row = con.execute("SELECT id FROM files WHERE path = ?", (rel,)).fetchone()
    if row:
        con.execute("DELETE FROM file_fts WHERE file_id = ?", (row["id"],))
        con.execute("DELETE FROM files WHERE id = ?", (row["id"],))
        con.commit()


# ── worker thread ─────────────────────────────────────────────────────────────

def _worker() -> None:
    con = _db_conn()
    while True:
        path = _queue.get()
        if path is None:  # shutdown signal
            break
        try:
            if path.exists():
                _upsert_file(con, path)
            else:
                rel = str(path.relative_to(STORAGE))
                _delete_entry(con, rel)
        except Exception as exc:
            logger.warning("indexer error processing %s: %s", path, exc)


# ── watchdog handler ──────────────────────────────────────────────────────────

class _Handler(FileSystemEventHandler):
    def on_created(self, event):
        _queue.put(Path(event.src_path))

    def on_modified(self, event):
        _queue.put(Path(event.src_path))

    def on_deleted(self, event):
        _queue.put(Path(event.src_path))

    def on_moved(self, event):
        _queue.put(Path(event.src_path))
        _queue.put(Path(event.dest_path))


# ── full scan ─────────────────────────────────────────────────────────────────

def _full_scan() -> None:
    con = _db_conn()
    for p in STORAGE.rglob("*"):
        try:
            _upsert_file(con, p)
        except Exception as exc:
            logger.warning("indexer scan error %s: %s", p, exc)
    con.close()


# ── public API ────────────────────────────────────────────────────────────────

def schedule_index(path: Path) -> None:
    """Called from upload/move handlers to queue a single file."""
    _queue.put(path)


def start(run_full_scan: bool = True) -> None:
    """Start the indexer worker thread and watchdog observer."""
    threading.Thread(target=_worker, daemon=True, name="indexer-worker").start()

    if run_full_scan:
        threading.Thread(target=_full_scan, daemon=True, name="indexer-scan").start()

    observer = Observer()
    observer.schedule(_Handler(), str(STORAGE), recursive=True)
    observer.start()
