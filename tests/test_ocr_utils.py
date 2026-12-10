import pymupdf
import pytest

from script_scraper.conversion import ocr_utils as ocr


def _make_pdf(path, text=None):
    document = pymupdf.open()
    page = document.new_page()
    if text:
        page.insert_text((72, 72), text)
    document.save(str(path))
    document.close()
    return path


def test_pdf_text_density_for_text_pdf(tmp_path):
    path = _make_pdf(tmp_path / "text.pdf", "Hello world " * 40)
    assert ocr.pdf_text_density(path) > ocr.MIN_CHARS_PER_PAGE


def test_blank_pdf_is_scanned(tmp_path):
    path = _make_pdf(tmp_path / "blank.pdf")
    assert ocr.pdf_text_density(path) == 0.0
    assert ocr.is_scanned_pdf(path) is True


def test_text_pdf_is_not_scanned(tmp_path):
    path = _make_pdf(tmp_path / "text.pdf", "Hello world " * 40)
    assert ocr.is_scanned_pdf(path) is False


def test_find_tesseract_binary_prefers_path(monkeypatch):
    monkeypatch.setattr(ocr.shutil, "which", lambda name: "/usr/bin/tesseract")
    assert ocr.find_tesseract_binary() == "/usr/bin/tesseract"


def test_find_tesseract_binary_checks_extra_paths(monkeypatch):
    monkeypatch.setattr(ocr.shutil, "which", lambda name: None)
    monkeypatch.setattr(ocr, "_EXTRA_TESSERACT_PATHS", ("/fake/tesseract",))
    monkeypatch.setattr(ocr.os.path, "isfile", lambda path: path == "/fake/tesseract")
    monkeypatch.setattr(ocr.os, "access", lambda path, mode: True)

    assert ocr.find_tesseract_binary() == "/fake/tesseract"


def test_ocr_backend_status_prefers_tesseract(monkeypatch):
    monkeypatch.setattr(ocr, "find_tesseract_binary", lambda: "/usr/bin/tesseract")
    assert ocr.ocr_backend_status() == ("tesseract", "/usr/bin/tesseract")


def test_ocr_backend_status_falls_back_to_ocrmac(monkeypatch):
    monkeypatch.setattr(ocr, "find_tesseract_binary", lambda: None)
    monkeypatch.setattr(ocr, "_ocrmac_available", lambda: True)
    assert ocr.ocr_backend_status()[0] == "ocrmac"


def test_ocr_backend_status_reports_none(monkeypatch):
    monkeypatch.setattr(ocr, "find_tesseract_binary", lambda: None)
    monkeypatch.setattr(ocr, "_ocrmac_available", lambda: False)
    backend, detail = ocr.ocr_backend_status()
    assert backend == "none"
    assert "No OCR backend available" in detail


def test_ocr_pdf_requires_backend(monkeypatch, tmp_path):
    monkeypatch.setattr(ocr, "ocr_backend_status", lambda: ("none", "missing"))
    path = _make_pdf(tmp_path / "blank.pdf")

    with pytest.raises(RuntimeError, match="Cannot OCR"):
        ocr.ocr_pdf_to_paragraphs(path)


class FakePixmap:
    width = 1
    height = 1
    samples = b"\x00\x00\x00"


class FakePage:
    def get_pixmap(self, matrix=None):
        return FakePixmap()


class FakeDocument:
    page_count = 2

    def __init__(self):
        self.closed = False

    def load_page(self, index):
        return FakePage()

    def close(self):
        self.closed = True


def test_ocr_pdf_to_paragraphs_uses_backend(monkeypatch, tmp_path):
    document = FakeDocument()
    path = tmp_path / "scanned.pdf"
    path.write_bytes(b"%PDF")

    monkeypatch.setattr(ocr, "ocr_backend_status", lambda: ("tesseract", "/usr/bin/tesseract"))
    monkeypatch.setattr(ocr.fitz, "open", lambda _: document)
    monkeypatch.setattr(ocr, "_ocr_image_tesseract", lambda image, languages: "line one\nline two")

    paragraphs = ocr.ocr_pdf_to_paragraphs(path, max_pages=1)

    assert paragraphs == ["line one", "line two"]
    assert document.closed is True
