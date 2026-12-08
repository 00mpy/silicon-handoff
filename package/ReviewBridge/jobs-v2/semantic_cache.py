"""Private, bounded cache for snapshot snippet embeddings (never source or queries)."""
from array import array
from hashlib import sha256
import math
import os
from pathlib import Path
import sqlite3
import stat
import sys
import time

MAX_CANDIDATES = 72
MAX_ENTRIES = 1024
MAX_BYTES = 8 * 1024 * 1024
MAX_DIMS = 1536
TTL = 14 * 24 * 60 * 60 * 1000  # milliseconds since first embedding
_FILENAME = "vectors-v1.sqlite3"
_SCHEMA = """CREATE TABLE IF NOT EXISTS vectors(
    project BLOB NOT NULL, runtime BLOB NOT NULL, content BLOB NOT NULL,
    stored INTEGER NOT NULL, accessed INTEGER NOT NULL, vector BLOB NOT NULL,
    PRIMARY KEY(project, runtime, content)
) WITHOUT ROWID"""


def _path_type(path, *, directory, missing_ok):
    try:
        item = path.lstat()
    except FileNotFoundError:
        if missing_ok:
            return
        raise
    regular = stat.S_ISDIR(item.st_mode) if directory else stat.S_ISREG(item.st_mode)
    reparse = getattr(item, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if not regular or reparse or (not directory and item.st_nlink != 1):
        raise OSError("Semantic cache path is not a plain local file or directory.")
    if not directory and item.st_size > MAX_BYTES:
        raise OSError("Semantic cache exceeded its size budget.")


def _local_folder(folder):
    if not folder.is_absolute() or ".." in folder.parts:
        return False
    if os.name != "nt":
        return True
    # Reject UNC, device paths and mapped/removable drives before stat/mkdir.
    drive = folder.drive
    if len(drive) != 2 or drive[1] != ":" or drive[0] not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz":
        return False
    from ctypes import windll
    return windll.kernel32.GetDriveTypeW(str(folder.anchor)) == 3  # DRIVE_FIXED


def _open(cache_dir):
    folder = Path(cache_dir)
    if not _local_folder(folder):
        raise OSError("Semantic cache requires a fixed local drive.")
    # Inspect every ancestor before creating anything. Runtime locks exclude
    # concurrent jobs on one installation; SQLite also serializes writers.
    for path in (*reversed(folder.parents), folder):
        _path_type(path, directory=True, missing_ok=True)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = folder / _FILENAME
    for suffix in ("", "-journal", "-wal", "-shm"):
        _path_type(dest.with_name(dest.name + suffix), directory=False, missing_ok=True)
    db = sqlite3.connect(dest, timeout=0.3)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA journal_mode=DELETE")
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        page_count = db.execute("PRAGMA page_count").fetchone()[0]
        if not page_size or page_count * page_size > MAX_BYTES:
            raise OSError("Semantic cache exceeded its size budget.")
        db.execute(f"PRAGMA max_page_count={MAX_BYTES // page_size}")
        db.execute(_SCHEMA)
    except (OSError, sqlite3.Error):
        db.close()
        raise
    return db


def _vector(values, dimensions=None):
    vec = array("f", values)
    if (not 0 < len(vec) <= MAX_DIMS or dimensions is not None and len(vec) != dimensions
            or not all(math.isfinite(value) for value in vec)):
        raise ValueError("NPU embedding has an invalid dimension or value.")
    return vec


def _pack(vec):
    if sys.byteorder == "little":
        return vec.tobytes()
    copy = vec[:]
    copy.byteswap()
    return copy.tobytes()


def _unpack(raw, dimensions):
    if not isinstance(raw, bytes) or len(raw) != dimensions * array("f").itemsize:
        return None
    data = array("f")
    data.frombytes(raw)
    if sys.byteorder != "little":
        data.byteswap()
    return data if all(math.isfinite(value) for value in data) else None


def _digest(text):
    return sha256(text.encode("utf-8")).digest()


def _cache_key(project_root, runtime_key):
    if not isinstance(runtime_key, str) or not runtime_key:
        return None
    # The job supplies a verified canonical checkout; do not read that tree here.
    project = Path(project_root)
    if not project.is_absolute() or ".." in project.parts:
        return None
    return (_digest(str(project)), _digest(runtime_key))


def _update(db, added, reused, now):
    with db:
        db.execute("DELETE FROM vectors WHERE stored < ? OR stored > ?", (now - TTL, now))
        db.executemany(
            "INSERT OR REPLACE INTO vectors VALUES (?, ?, ?, ?, ?, ?)",
            ((*key, now, now, _pack(vec)) for key, vec in added.items()),
        )
        db.executemany(
            "UPDATE vectors SET accessed=? WHERE project=? AND runtime=? AND content=?",
            ((now, *key) for key in reused),
        )
        db.execute("""DELETE FROM vectors WHERE (project,runtime,content) IN (
            SELECT project,runtime,content FROM vectors
            ORDER BY accessed DESC, project, runtime, content LIMIT -1 OFFSET ?
        )""", (MAX_ENTRIES,))


def rank(query, docs, embed, *, cache_dir=None, project_root=None, runtime_key=None):
    """Embed the query on every call; reuse only identical eligible snippet inputs."""
    target = _vector(embed("Represent this sentence for searching relevant passages: " + query[:240]))
    stats = {"semantic_cache": "disabled" if project_root is None else "unavailable",
             "semantic_candidates": len(docs[:MAX_CANDIDATES]), "semantic_cache_hits": 0,
             "semantic_cache_misses": 0}
    db = None
    namespace = _cache_key(project_root, runtime_key) if project_root is not None else None
    if namespace and cache_dir is not None:
        try:
            db = _open(cache_dir)
            stats["semantic_cache"] = "ready"
        except (OSError, sqlite3.Error):
            pass
    now = time.time_ns() // 1_000_000
    indexed, added, reused = [], {}, set()
    try:
        for i, (path, _line, chunk) in enumerate(docs[:MAX_CANDIDATES]):
            value = path + " " + chunk[:900]
            digest = _digest(value)
            key = (*namespace, digest) if namespace else None
            vec = None
            if vec is None and db is not None:
                try:
                    row = db.execute(
                        """SELECT vector FROM vectors WHERE project=? AND runtime=? AND content=?
                        AND stored BETWEEN ? AND ? AND length(vector)=?""",
                        (*key, now - TTL, now, len(target) * target.itemsize),
                    ).fetchone()
                    if row:
                        vec = _unpack(row[0], len(target))
                    if vec is not None:
                        reused.add(key)
                except sqlite3.Error:
                    db.close()
                    db = None
                    stats["semantic_cache"] = "unavailable"
            if vec is None:
                stats["semantic_cache_misses"] += 1
                vec = _vector(embed(value), len(target))
                if db is not None:
                    added[key] = vec
            else:
                stats["semantic_cache_hits"] += 1
            indexed.append((round(math.fsum(a * b for a, b in zip(target, vec)), 5), i))
        if db is not None:
            try:
                _update(db, added, reused, now)
            except sqlite3.Error:
                stats["semantic_cache"] = "unavailable"
    finally:
        if db is not None:
            db.close()
    return [(docs[i][0], docs[i][1], score) for score, i in sorted(indexed, reverse=True)[:8]], stats
