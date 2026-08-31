# Script Scraper

Download book scripts (EPUB/PDF) via a fallback chain, convert them to DOCX, OCR scanned PDFs when needed, optionally translate to English, and optionally upload to Google Drive.

This repo is a **standalone script-scraper tool** — not the older Goodreads/Amazon agency scraper.

## Pipeline

```text
Excel input (Book Name + Author)
        │
        ▼
┌───────────────────────────────────────┐
│  Download fallback                    │
│  LibGen → Z-Library → OceanOfPDF      │
└───────────────────────────────────────┘
        │
        ▼
Convert EPUB/PDF → DOCX
  • scanned PDF → OCR (Tesseract / Apple Vision on macOS)
        │
        ▼
Detect language → translate to English (optional)
        │
        ▼
Save under downloads/  (+ optional Google Drive upload)
        │
        ▼
Write output Excel with status / paths / links
```

## Repo structure

```text
Script-Scraper/
├── README.md
├── requirements.txt
├── examples/
│   └── input_template.xlsx      # sample input sheet
├── docs/
│   ├── download_sources.md      # fallback chain details
│   ├── ocr_setup.md             # Tesseract / OCR notes
│   └── google_drive_setup.md    # optional Drive OAuth
├── backend/
│   ├── pipeline_runner.py       # main CLI entrypoint
│   ├── upload_existing_to_drive.py
│   ├── models/book_task.py
│   ├── scrapers/
│   │   ├── download_orchestrator.py
│   │   ├── libgen_downloader.py
│   │   ├── zlib_downloader.py
│   │   ├── ocean_downloader.py
│   │   ├── base_downloader.py
│   │   ├── browser_guard.py
│   │   ├── easylist_adblock.py
│   │   └── goodreads_series.py  # optional series-mode helper
│   └── utils/
│       ├── format_converter.py  # EPUB/PDF → DOCX + OCR + translate
│       ├── language_utils.py
│       ├── ocr_utils.py
│       ├── output_sheet.py
│       └── google_drive.py
├── downloads/                   # generated locally (gitignored)
└── output/                      # generated locally (gitignored)
```

## Prerequisites

- **Python 3.9+** (3.10+ recommended)
- **Google Chrome** (Playwright uses it for Z-Library / OceanOfPDF)
- **Tesseract OCR** (recommended for scanned PDFs)
  - macOS: `brew install tesseract`
  - Ubuntu/Debian: `sudo apt-get install tesseract-ocr`
  - Windows: install from https://github.com/UB-Mannheim/tesseract/wiki and add to `PATH`

## Clone and setup

```bash
git clone <YOUR_REPO_URL> Script-Scraper
cd Script-Scraper

python3 -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows (PowerShell)
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt
python -m playwright install chrome
```

Optional (macOS only) Apple Vision OCR fallback:

```bash
pip install ocrmac "pyobjc-core==10.3.2" \
  "pyobjc-framework-Cocoa==10.3.2" \
  "pyobjc-framework-Quartz==10.3.2" \
  "pyobjc-framework-Vision==10.3.2"
```

## Input Excel

**Direct mode (recommended)** — one row = one book:

| Book-Name | Author-Name | Series Name (optional) | Book Number (optional) |
|-----------|-------------|------------------------|------------------------|
| Passage du Désir | Dominique Sylvain | | |
| A Court of Thorns and Roses | Sarah J Maas | ACOTAR | 1 |

A starter file is in `examples/input_template.xlsx`.

**Series mode (optional)** — Goodreads series URL expands to whole-number books:

| Series Name | Goodreads URL |
|-------------|-----------------|
| The Gods Made Me Do It | https://www.goodreads.com/series/... |

The pipeline auto-detects which mode your sheet uses.

## Run

From the repo root (with venv activated):

```bash
# Full pipeline (download → DOCX → OCR if needed → translate → local save)
PYTHONUNBUFFERED=1 PLAYWRIGHT_HEADLESS=0 python3 -u -m backend.pipeline_runner \
  --excel "examples/input_template.xlsx" \
  --sheet Sheet1 \
  --start 2 \
  --no-drive \
  --output "output/script_scraper_output.xlsx"
```

### Useful flags

| Flag | Meaning |
|------|---------|
| `--no-translate` | Skip English translation; keep native-language DOCX |
| `--no-drive` | Skip Google Drive upload (local DOCX only) |
| `--dry-run` | List books from Excel; do not download |
| `--no-libgen` / `--no-zlib` / `--no-ocean` | Disable a download source |
| `--downloads PATH` | Override downloads folder |
| `--output PATH` | Override output Excel path |
| `--drive-folder-id ID` | Upload into a specific Drive folder |

Headed Chrome (`PLAYWRIGHT_HEADLESS=0`) is recommended so Cloudflare / mirror pages can load reliably for Z-Library and OceanOfPDF.

## Outputs

- **Books:** `downloads/<Series or Direct Upload>/*.docx`
- **Report:** `output/script_scraper_output.xlsx`

Output columns include download source, format, OCR used, detected language, translation status, message, local path, Drive link, and status/error.

## Optional: Google Drive

1. Follow `docs/google_drive_setup.md`
2. Place OAuth desktop credentials at `backend/google_credentials.json`
3. Run **without** `--no-drive`

Or upload already-converted DOCX folders later:

```bash
python3 -m backend.upload_existing_to_drive --series-dir "downloads/My Series"
```

## Notes for teammates

- Mirror availability changes often (especially LibGen / Z-Library). The fallback chain is intentional.
- Translation uses Google Translate via `deep-translator` (unofficial web endpoint). Large non-English books can take a long time; use `--no-translate` for faster POC runs.
- Do **not** commit credentials, `downloads/`, or `output/`.
- Legal/compliance: only use this on content you are authorized to process for your workflow.

## More docs

- [`docs/download_sources.md`](docs/download_sources.md) — fallback chain + ad blocking
- [`docs/ocr_setup.md`](docs/ocr_setup.md) — scanned PDF OCR
- [`docs/google_drive_setup.md`](docs/google_drive_setup.md) — Drive OAuth
