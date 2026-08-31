# OCR setup (scanned PDFs)

Scanned PDFs are detected automatically (low extractable text density).  
The pipeline then OCRs page images into text and writes a DOCX.

## Backends (automatic)

| Priority | Backend | Notes |
|---|---|---|
| 1 | **Tesseract** (`pytesseract`) | Install system Tesseract and keep it on `PATH` |
| 2 | **Apple Vision (`ocrmac`)** | macOS only; optional fallback if Tesseract is missing |

## Install Tesseract

```bash
# macOS
brew install tesseract

# Ubuntu / Debian
sudo apt-get install tesseract-ocr

# Windows
# Install from https://github.com/UB-Mannheim/tesseract/wiki
# then ensure tesseract.exe is on PATH
```

Verify:

```bash
tesseract --version
```

Python OCR packages come from `requirements.txt` (`pymupdf`, `pytesseract`, `Pillow`).

### Optional macOS Vision fallback

```bash
pip install ocrmac \
  "pyobjc-core==10.3.2" \
  "pyobjc-framework-Cocoa==10.3.2" \
  "pyobjc-framework-Quartz==10.3.2" \
  "pyobjc-framework-Vision==10.3.2"
```

## Conversion order

In `backend/utils/format_converter.py`:

1. Scanned PDF? → OCR → DOCX  
2. Else `pdf2docx`  
3. Else PyMuPDF text extract  
4. Else OCR last resort  

EPUB never uses OCR.

## Notes

- OCR is slow (~5–15 sec/page)
- Output sheet **Used OCR** = `Yes` when OCR ran
