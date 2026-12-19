"""EPUB parsing (fork): spine order, metadata, markdown output — no conversion byproducts."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from mcp_server.ingestion import DocumentParser


def _build_epub(
    path: Path, *, title: str = "素食者", creator: str = "Han Kang", chapters: list[tuple[str, str]]
) -> None:
    """A minimal EPUB 3: container -> OPF (manifest+spine) -> XHTML chapters."""
    manifest_items = "".join(
        f'<item id="c{i}" href="chap{i}.xhtml" media-type="application/xhtml+xml"/>' for i in range(len(chapters))
    )
    spine_refs = "".join(f'<itemref idref="c{i}"/>' for i in range(len(chapters)))
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/" version="3.0">'
        f"<metadata><dc:title>{title}</dc:title><dc:creator>{creator}</dc:creator></metadata>"
        f'<manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>{manifest_items}</manifest>'
        f"<spine>{spine_refs}</spine></package>"
    )
    container = (
        '<?xml version="1.0"?>'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
        "</container>"
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", container)
        z.writestr("OEBPS/content.opf", opf)
        for i, (heading, body) in enumerate(chapters):
            z.writestr(
                f"OEBPS/chap{i}.xhtml",
                "<html><head><title>x</title><style>p{color:red}</style></head><body>"
                f"<h1>{heading}</h1><p>{body}</p><script>evil()</script>"
                "</body></html>",
            )


@pytest.fixture
def book(tmp_path):
    path = tmp_path / "book.epub"
    _build_epub(path, chapters=[("第一章 树", "她梦见了一棵树。"), ("第二章 火", "火光在夜里燃烧。")])
    return path


def test_epub_parses_chapters_in_spine_order(book):
    content, metadata = DocumentParser()._parse_epub(book)
    assert content.index("第一章") < content.index("火光")
    assert "她梦见了一棵树" in content
    assert metadata["title"] == "素食者"
    assert metadata["author"] == "Han Kang"
    assert metadata["chapters"] == 2
    assert metadata["type"] == "epub"


def test_epub_output_is_markdown_with_headings_and_no_script(book):
    content, _ = DocumentParser()._parse_epub(book)
    assert "# 第一章 树" in content
    assert "evil()" not in content
    assert "color:red" not in content


def test_epub_via_parse_file_chunks_like_markdown(book):
    doc = DocumentParser().parse_file(book)
    assert doc is not None
    assert doc.format == ".epub"
    assert doc.chunks
    assert any("火光" in c.content for c in doc.chunks)


def test_epub_without_opf_falls_back_to_html_order(tmp_path):
    path = tmp_path / "bare.epub"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("chapter.xhtml", "<html><body><h2>裸书</h2><p>没有 OPF 的正文。</p></body></html>")
    content, metadata = DocumentParser()._parse_epub(path)
    assert "没有 OPF 的正文" in content
    assert metadata["chapters"] == 1


def test_epub_percent_encoded_href_resolves_in_opf_subdir(tmp_path):
    """hrefs live inside the OPF directory (OEBPS/); percent-encoding must be decoded there too."""
    path = tmp_path / "encoded-subdir.epub"
    container = (
        '<?xml version="1.0"?>'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>'
    )
    opf = (
        '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        '<metadata><dc:title xmlns:dc="http://purl.org/dc/elements/1.1/">t</dc:title></metadata>'
        '<manifest><item id="c0" href="%E7%AC%AC%E4%B8%80%E7%AB%A0.xhtml"/></manifest>'
        '<spine><itemref idref="c0"/></spine></package>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", container)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/第一章.xhtml", "<html><body><p>子目录里的编码路径也要能找到。</p></body></html>")
    content, _ = DocumentParser()._parse_epub(path)
    assert "子目录里的编码路径也要能找到" in content


def test_epub_nested_blocks_not_duplicated_and_div_text_kept(tmp_path):
    path = tmp_path / "blocks.epub"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "chapter.xhtml",
            "<html><body>"
            "<ul><li><p>嵌套段落</p></li><li>直接文字<ul><li>子项</li></ul></li></ul>"
            "<div>裸文本段落</div>"
            "<div><p>普通段落</p><p>普通段落</p></div>"
            "</body></html>",
        )
    content, _ = DocumentParser()._parse_epub(path)
    assert content.count("嵌套段落") == 1
    assert content.count("直接文字") == 1
    assert "- 直接文字" in content
    assert "- 子项" in content
    assert content.count("裸文本段落") == 1
    assert content.count("普通段落") == 1  # identical consecutive lines deduped


def test_epub_percent_encoded_href_resolves(tmp_path):
    path = tmp_path / "encoded.epub"
    container = (
        '<?xml version="1.0"?>'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="content.opf"/></rootfiles></container>'
    )
    opf = (
        '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        '<metadata><dc:title xmlns:dc="http://purl.org/dc/elements/1.1/">t</dc:title></metadata>'
        '<manifest><item id="c0" href="%E7%AC%AC%E4%B8%80%E7%AB%A0.xhtml"/></manifest>'
        '<spine><itemref idref="c0"/></spine></package>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", container)
        z.writestr("content.opf", opf)
        z.writestr("第一章.xhtml", "<html><body><p>编码路径也要能找到。</p></body></html>")
    content, _ = DocumentParser()._parse_epub(path)
    assert "编码路径也要能找到" in content
