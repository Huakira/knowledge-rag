"""OCR text cache for scanned PDFs (fork).

A PDF without a text layer yields no extractable text. Instead of writing a
Markdown byproduct next to the source (the retired conversion pipeline), the
fork keeps OCR text in a SQLite cache keyed by the source file's sha256:

    <data_dir>/ocr_cache.db  (table: ocr_cache)

``ingestion._parse_pdf`` consults the cache when extraction comes back empty.
A miss raises, which lands the file in ``get_reindex_status``'s
``failed_files`` — the operator's to-do list — instead of silently dropping
the document from the index.

Seeding: run ``scripts/seed_ocr_cache.py`` with the OCR text for each scanned
PDF (e.g. a doc2x export). The cache never writes anything into the documents
directory.
"""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

from .config import config

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS ocr_cache ("
    " source_sha256 TEXT PRIMARY KEY, source_path TEXT, text TEXT NOT NULL,"
    " tool TEXT, cached_at REAL)"
)

_local = threading.local()


def _db_path() -> Path:
    return Path(config.data_dir) / "ocr_cache.db"


def _conn() -> sqlite3.Connection:
    path = _db_path()
    conn = getattr(_local, "conn", None)
    if conn is None or getattr(_local, "path", None) != str(path):
        # Reopen when data_dir changed (tests, config reloads).
        if conn is not None:
            conn.close()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), check_same_thread=False)
        conn.execute(_SCHEMA)
        conn.commit()
        _local.conn = conn
        _local.path = str(path)
    return conn


def sha256_file(path: Path) -> str:
    """Stream-hash a file (1 MiB blocks); same digest as the retired converter's ledger."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def lookup(source_sha256: str) -> Optional[str]:
    """Return cached OCR text for a source hash, or None."""
    row = _conn().execute("SELECT text FROM ocr_cache WHERE source_sha256 = ?", (source_sha256,)).fetchone()
    return row[0] if row else None


def store(source_sha256: str, text: str, source_path: str = "", tool: str = "seed") -> None:
    """Insert or replace cached OCR text for a source hash."""
    _conn().execute(
        "INSERT INTO ocr_cache (source_sha256, source_path, text, tool, cached_at)"
        " VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT(source_sha256) DO UPDATE SET"
        " source_path = excluded.source_path, text = excluded.text,"
        " tool = excluded.tool, cached_at = excluded.cached_at",
        (source_sha256, source_path, text, tool, time.time()),
    )
    _conn().commit()
