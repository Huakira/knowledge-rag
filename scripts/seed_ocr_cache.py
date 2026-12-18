#!/usr/bin/env python3
"""Seed the OCR cache (data_dir/ocr_cache.db) with text for scanned PDFs.

For each PAIR of "source PDF" and "OCR text file" (a .md/.txt produced by
doc2x or any other OCR tool), hash the PDF and store the text keyed by that
sha256. ingestion._parse_pdf serves scanned PDFs from this cache and raises
on a miss (the file then shows up in get_reindex_status failed_files).

Usage:
    python scripts/seed_ocr_cache.py BOOK.pdf BOOK.md [MORE.pdf MORE.md ...]
    python scripts/seed_ocr_cache.py --from-legacy-md /atlas   # pdf + sibling .md

--from-legacy-md walks a directory, and for every *.pdf that has a sibling
*.md with the same stem, seeds the cache from that md (the byproducts of the
retired conversion pipeline). After seeding, the sibling md files can be
deleted; the index no longer needs them.

The tool text is stored as-is; no chunking happens here.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow running from a repo checkout without installation.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_server.ocr_cache import sha256_file, store  # noqa: E402


def seed_one(pdf: Path, text_file: Path, tool: str) -> None:
    text = text_file.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        print(f"[SKIP] empty text file: {text_file}", file=sys.stderr)
        return
    digest = sha256_file(pdf)
    store(digest, text, source_path=str(pdf), tool=tool)
    print(f"[OK] {pdf.name} <- {text_file.name} ({len(text)} chars, sha256={digest[:12]}...)")


def from_legacy_md(root: Path, tool: str) -> int:
    seeded = 0
    for pdf in sorted(root.rglob("*.pdf")):
        md = pdf.with_suffix(".md")
        if md.is_file():
            seed_one(pdf, md, tool)
            seeded += 1
    return seeded


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pairs", nargs="*", help="PDF TEXT pairs (even count)")
    ap.add_argument("--from-legacy-md", metavar="ROOT", help="seed every *.pdf that has a sibling *.md")
    ap.add_argument("--tool", default="seed-script", help="tool name recorded in the cache")
    args = ap.parse_args()

    if args.from_legacy_md:
        n = from_legacy_md(Path(args.from_legacy_md), args.tool)
        print(f"seeded {n} entries")
        return

    if len(args.pairs) % 2 != 0:
        ap.error("expected PAIRS of PDF and text file")
    for pdf_s, text_s in zip(args.pairs[::2], args.pairs[1::2]):
        seed_one(Path(pdf_s), Path(text_s), args.tool)


if __name__ == "__main__":
    main()
