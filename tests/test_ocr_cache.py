"""Scanned PDFs are served from the sha256-keyed OCR cache, never from vault byproducts.

Contract under test (fork): ``_parse_pdf`` on a text-less PDF consults
``data_dir/ocr_cache.db``; a hit returns the cached text, a miss raises so
the file lands in ``failed_files`` instead of being silently indexed empty.
"""

from __future__ import annotations

import pytest

pymupdf = pytest.importorskip("pymupdf")

from mcp_server import ocr_cache  # noqa: E402  — imported after the importorskip guard
from mcp_server.config import config  # noqa: E402
from mcp_server.ingestion import DocumentParser  # noqa: E402


@pytest.fixture
def scanned_pdf(tmp_path):
    """A real PDF with image-only pages: get_text() returns nothing."""
    path = tmp_path / "scanned.pdf"
    doc = pymupdf.open()
    for _ in range(2):
        page = doc.new_page()
        page.draw_rect(pymupdf.Rect(50, 50, 200, 200), color=(0, 0, 0), fill=(0.5, 0.5, 0.5))
    doc.save(path)
    doc.close()
    # Precondition: no text layer.
    with pymupdf.open(path) as d:
        assert not any(p.get_text().strip() for p in d)
    return path


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "data_dir", tmp_path / "data")
    return tmp_path / "data"


def test_text_layer_pdf_never_touches_cache(tmp_path, cache_dir, monkeypatch):
    path = tmp_path / "text.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "printable layer")
    doc.save(path)
    doc.close()

    def explode(*args, **kwargs):
        raise AssertionError("text-layer PDF must not consult the OCR cache")

    monkeypatch.setattr(ocr_cache, "lookup", explode)
    content, metadata = DocumentParser()._parse_pdf(path)
    assert "printable layer" in content
    assert "ocr_cached" not in metadata


def test_scanned_pdf_miss_raises(tmp_path, scanned_pdf, cache_dir):
    parser = DocumentParser()
    with pytest.raises(ValueError, match="no text layer and no OCR cache entry"):
        parser._parse_pdf(scanned_pdf)


def test_scanned_pdf_hit_returns_cached_text(tmp_path, scanned_pdf, cache_dir):
    digest = ocr_cache.sha256_file(scanned_pdf)
    ocr_cache.store(digest, "[Page 1]\n九年不食的杨妹", source_path=str(scanned_pdf), tool="doc2x")

    content, metadata = DocumentParser()._parse_pdf(scanned_pdf)
    assert content == "[Page 1]\n九年不食的杨妹"
    assert metadata["ocr_cached"] is True


def test_cache_survives_reopen(tmp_path, scanned_pdf, cache_dir):
    """The digest is content-addressed: the same bytes hit the cache from a fresh process view."""
    digest = ocr_cache.sha256_file(scanned_pdf)
    ocr_cache.store(digest, "cached body", tool="doc2x")
    assert ocr_cache.lookup(digest) == "cached body"
    # A different file (same cache dir) must not collide.
    other = tmp_path / "other.pdf"
    other.write_bytes(b"%PDF-1.4 other")
    assert ocr_cache.lookup(ocr_cache.sha256_file(other)) is None


def test_scanned_pdf_via_parse_file_reports_failure(tmp_path, scanned_pdf, cache_dir):
    """Through the full parse_file path a cache miss surfaces as an exception for failed_files."""
    with pytest.raises(ValueError):
        DocumentParser().parse_file(scanned_pdf)
