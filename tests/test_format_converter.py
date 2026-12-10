import pymupdf
import pytest
from docx import Document
from ebooklib import epub

from script_scraper.conversion import format_converter as fc
from script_scraper.models import BookDownloadTask


def _make_docx(path, paragraphs):
    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    document.save(str(path))
    return path


def _make_epub(path):
    book = epub.EpubBook()
    book.set_identifier("test-id")
    book.set_title("Test")
    book.set_language("en")

    chapter = epub.EpubHtml(title="Chapter", file_name="chapter.xhtml", lang="en")
    chapter.content = "<html><body><h1>Heading</h1><p>Hello world</p></body></html>"
    book.add_item(chapter)
    book.toc = (chapter,)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", chapter]
    epub.write_epub(str(path), book)
    return path


def _make_pdf(path, text="Hello world " * 20):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    document.save(str(path))
    document.close()
    return path


def test_docx_path_for():
    assert fc._docx_path_for("/tmp/book.pdf") == "/tmp/book.docx"


def test_docx_round_trip(tmp_path):
    path = tmp_path / "out.docx"
    fc._write_paragraphs_to_docx(["One", "Two"], str(path))
    assert fc._read_docx_paragraphs(str(path)) == ["One", "Two"]


def test_extract_epub_text(tmp_path):
    path = _make_epub(tmp_path / "book.epub")
    paragraphs = fc._extract_epub_text(str(path))
    assert "Heading" in paragraphs
    assert "Hello world" in paragraphs


def test_convert_epub_to_docx(tmp_path):
    path = _make_epub(tmp_path / "book.epub")

    docx_path = fc.convert_epub_to_docx(str(path))

    assert docx_path.endswith(".docx")
    assert fc._read_docx_paragraphs(docx_path)


def test_convert_epub_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        fc.convert_epub_to_docx(str(tmp_path / "missing.epub"))


def test_convert_pdf_uses_ocr_for_scanned_file(monkeypatch, tmp_path):
    path = _make_pdf(tmp_path / "scanned.pdf")
    monkeypatch.setattr(fc, "is_scanned_pdf", lambda _: True)
    monkeypatch.setattr(fc, "ocr_pdf_to_paragraphs", lambda _: ["OCR text"])

    docx_path, used_ocr = fc.convert_pdf_to_docx(str(path))

    assert used_ocr is True
    assert fc._read_docx_paragraphs(docx_path) == ["OCR text"]


def test_convert_pdf_falls_back_to_text_extraction(monkeypatch, tmp_path):
    path = _make_pdf(tmp_path / "text.pdf")
    monkeypatch.setattr(fc, "is_scanned_pdf", lambda _: False)

    class BrokenConverter:
        def __init__(self, path):
            pass

        def convert(self, *args, **kwargs):
            raise RuntimeError("pdf2docx failed")

        def close(self):
            pass

    monkeypatch.setattr(fc, "Converter", BrokenConverter)

    docx_path, used_ocr = fc.convert_pdf_to_docx(str(path))

    assert used_ocr is False
    assert fc._read_docx_paragraphs(docx_path)


def test_convert_pdf_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        fc.convert_pdf_to_docx(str(tmp_path / "missing.pdf"))


def test_convert_to_docx_dispatches(monkeypatch, tmp_path):
    monkeypatch.setattr(fc, "convert_pdf_to_docx", lambda path: ("out.docx", True))
    monkeypatch.setattr(fc, "convert_epub_to_docx", lambda path: "out.docx")

    assert fc.convert_to_docx(str(tmp_path / "a.pdf")) == ("out.docx", True)
    assert fc.convert_to_docx(str(tmp_path / "a.epub")) == ("out.docx", False)


def test_convert_to_docx_rejects_unknown_extension(tmp_path):
    with pytest.raises(ValueError, match="Unsupported source format"):
        fc.convert_to_docx(str(tmp_path / "a.mobi"))


def test_apply_translation_keeps_english(monkeypatch, tmp_path):
    path = _make_docx(tmp_path / "book.docx", ["Hello"])
    monkeypatch.setattr(fc, "detect_language", lambda text: "en")
    monkeypatch.setattr(fc, "is_english", lambda text: True)
    monkeypatch.setattr(fc, "repair_partial_translation", lambda path, source_language=None: (0, "en"))

    assert fc.apply_translation_to_docx(str(path)) == ("en", False, True, "")


def test_apply_translation_writes_translated_docx(monkeypatch, tmp_path):
    path = _make_docx(tmp_path / "book.docx", ["Bonjour"])
    monkeypatch.setattr(fc, "detect_language", lambda text: "fr")
    monkeypatch.setattr(fc, "is_english", lambda text: False)
    monkeypatch.setattr(
        fc, "translate_paragraphs", lambda paragraphs: (["Hello"], "fr", True, True)
    )

    result = fc.apply_translation_to_docx(str(path))

    assert result == ("fr", True, False, "")
    assert fc._read_docx_paragraphs(str(path)) == ["Hello"]


def test_apply_translation_restores_native_when_unavailable(monkeypatch, tmp_path):
    path = _make_docx(tmp_path / "book.docx", ["Bonjour"])
    monkeypatch.setattr(fc, "detect_language", lambda text: "fr")
    monkeypatch.setattr(fc, "is_english", lambda text: False)
    monkeypatch.setattr(
        fc, "translate_paragraphs", lambda paragraphs: (["Bonjour"], "fr", False, False)
    )

    result = fc.apply_translation_to_docx(str(path))

    assert result == ("fr", False, False, "translation not available")
    assert fc._read_docx_paragraphs(str(path)) == ["Bonjour"]


def test_apply_translation_restores_native_on_error(monkeypatch, tmp_path):
    path = _make_docx(tmp_path / "book.docx", ["Bonjour"])
    monkeypatch.setattr(fc, "detect_language", lambda text: "fr")
    monkeypatch.setattr(fc, "is_english", lambda text: False)

    def fail(paragraphs):
        raise RuntimeError("boom")

    monkeypatch.setattr(fc, "translate_paragraphs", fail)

    result = fc.apply_translation_to_docx(str(path))

    assert result == ("fr", False, False, "translation not available")
    assert fc._read_docx_paragraphs(str(path)) == ["Bonjour"]


def test_process_book_conversions_success(monkeypatch, tmp_path):
    source = tmp_path / "book.epub"
    source.write_bytes(b"epub")
    docx_path = _make_docx(tmp_path / "book.docx", ["Hello"])
    book = BookDownloadTask(
        title="Book", number=1, status="downloaded", source_path=str(source), source_format="epub"
    )
    monkeypatch.setattr(fc, "convert_to_docx", lambda path: (str(docx_path), False))

    fc.process_book_conversions([book], translate=False)

    assert book.status == "converted"
    assert book.docx_path == str(docx_path)
    assert not source.exists()


def test_process_book_conversions_failure_keeps_source(monkeypatch, tmp_path):
    source = tmp_path / "book.epub"
    source.write_bytes(b"epub")
    book = BookDownloadTask(
        title="Book", number=1, status="downloaded", source_path=str(source), source_format="epub"
    )

    def fail(path):
        raise RuntimeError("bad file")

    monkeypatch.setattr(fc, "convert_to_docx", fail)

    fc.process_book_conversions([book], translate=False)

    assert book.status == "conversion_failed"
    assert "Conversion failed" in book.error_message
    assert source.exists()


def test_process_book_conversions_skips_other_statuses(monkeypatch, tmp_path):
    book = BookDownloadTask(title="Book", number=1, status="pending")
    monkeypatch.setattr(fc, "convert_to_docx", lambda path: pytest.fail("should not convert"))

    fc.process_book_conversions([book], translate=False)

    assert book.status == "pending"
