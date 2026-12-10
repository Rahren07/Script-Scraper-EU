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
Script-Scraper-EU/
├── pyproject.toml               # package metadata, dependencies, entry points
├── uv.lock                      # locked dependency graph
├── README.md
├── examples/
│   └── input_template.xlsx      # sample input sheet
├── docs/
│   ├── download_sources.md      # fallback chain details
│   ├── ocr_setup.md             # Tesseract / OCR notes
│   └── google_drive_setup.md    # optional Drive OAuth
├── src/script_scraper/
│   ├── __init__.py
│   ├── __main__.py              # python -m script_scraper
│   ├── cli.py                   # argparse entry point
│   ├── config.py                # project paths + defaults
│   ├── models.py                # BookDownloadTask
│   ├── input_sheet.py           # input Excel parsing
│   ├── isbn.py                  # ISBN normalisation + metadata lookup
│   ├── pipeline.py              # batch orchestration
│   ├── scrapers/
│   │   ├── download_orchestrator.py
│   │   ├── libgen_downloader.py
│   │   ├── zlib_downloader.py
│   │   ├── ocean_downloader.py
│   │   ├── base_downloader.py
│   │   ├── browser.py           # shared browser launch / challenge waits
│   │   ├── browser_guard.py
│   │   ├── easylist_adblock.py
│   │   └── goodreads_series.py  # optional series-mode helper
│   ├── conversion/
│   │   ├── format_converter.py  # EPUB/PDF → DOCX
│   │   ├── language_utils.py    # detection + translation
│   │   └── ocr_utils.py         # scanned-PDF OCR
│   ├── reporting/
│   │   ├── output_sheet.py      # output Excel writer
│   │   └── google_drive.py      # optional Drive upload
│   └── tools/
│       └── upload_drive.py      # upload existing DOCX folders
├── tests/                       # unit tests (no network)
├── downloads/                   # generated locally (gitignored)
└── output/                      # generated locally (gitignored)
```

## Prerequisites

- **Python 3.10+**
- **Google Chrome** (Playwright uses it for Z-Library / OceanOfPDF)
- **Tesseract OCR** (recommended for scanned PDFs)
  - macOS: `brew install tesseract`
  - Ubuntu/Debian: `sudo apt-get install tesseract-ocr`
  - Windows: install from https://github.com/UB-Mannheim/tesseract/wiki and add to `PATH`

## Clone and setup

Requires [uv](https://docs.astral.sh/uv/) (`brew install uv`, or the standalone installer).

```bash
git clone <YOUR_REPO_URL> Script-Scraper-EU
cd Script-Scraper-EU

# Creates .venv/ from uv.lock and installs the project + dependencies
uv sync

# Install the Playwright Chrome binary used by the browser sources
uv run python -m playwright install chrome
```

`uv sync` manages `.venv/` and installs the `script_scraper` package plus its console scripts, pinned by `uv.lock`.

Optional extras:

```bash
# Camoufox (patched Firefox) — needed for OceanOfPDF's headless Cloudflare bypass
uv sync --extra antibot
uv run camoufox fetch

# Apple Vision OCR fallback (macOS only)
uv sync --extra ocr-macos
```

Camoufox downloads a ~2.4 GB browser on first fetch. Without it, OceanOfPDF falls back to Chrome, which works headed but is blocked by Cloudflare in headless mode. A plain `uv sync` removes the extra again, so keep using `uv sync --extra antibot`.

## Tests

```bash
uv run pytest
```

The suite covers every module without network access: Excel parsing, ISBN lookup, download-source parsing/matching, fallback orchestration, conversion, OCR dispatch, translation, Drive upload, and the CLI.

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

For a one-off lookup, skip the sheet entirely with `--search "title or author"` (see below).

## Run

From the repo root (`uv run` uses `.venv/` automatically):

```bash
# Module form
PYTHONUNBUFFERED=1 PLAYWRIGHT_HEADLESS=0 uv run python -u -m script_scraper \
  --excel "examples/input_template.xlsx" \
  --sheet Sheet1 \
  --start 2 \
  --no-drive \
  --output "output/script_scraper_output.xlsx"

# Or the installed console script
uv run script-scraper --excel "examples/input_template.xlsx" --no-drive
```

Download a single book by ISBN:

```bash
uv run python -m script_scraper --isbn 9780316769488 --no-drive
```

Search by free text (no input sheet needed):

```bash
uv run python -m script_scraper --search "supply chain security" --no-drive

# Repeat the flag for several searches
uv run python -m script_scraper \
  --search "supply chain security" \
  --search "supply chain risk management" \
  --no-drive
```

Search mode saves directly under `downloads/` and writes the same output sheet.

### Useful flags

| Flag | Meaning |
|------|---------|
| `--no-translate` | Skip English translation; keep native-language DOCX |
| `--no-drive` | Skip Google Drive upload (local DOCX only) |
| `--no-convert` | Skip DOCX conversion; keep downloaded PDF/EPUB files (implies skipping Drive upload) |
| `--dry-run` | List books from Excel; do not download |
| `--no-libgen` / `--no-zlib` / `--no-ocean` | Disable a download source |
| `--downloads PATH` | Override downloads folder |
| `--output PATH` | Override output Excel path |
| `--drive-folder-id ID` | Upload into a specific Drive folder |
| `--isbn ISBN` | Download one book by ISBN-10/13 instead of an Excel row |
| `--search TEXT` | Search/download by free text instead of an Excel row; repeatable |

Headed Chrome (`PLAYWRIGHT_HEADLESS=0`) is recommended so Cloudflare / mirror pages can load reliably for Z-Library and OceanOfPDF.

## Outputs

- **Books:** `downloads/<Series or Direct Upload>/*.docx`
- **Report:** `output/script_scraper_output.xlsx`

Output columns include download source, format, OCR used, detected language, translation status, message, local path, Drive link, and status/error.

## Optional: Google Drive

1. Follow `docs/google_drive_setup.md`
2. Place OAuth desktop credentials at `google_credentials.json` in the repo root
3. Run **without** `--no-drive`

Or upload already-converted DOCX folders later:

```bash
uv run python -m script_scraper.tools.upload_drive --series-name "My Series" --series-dir "downloads/My Series"

# or the installed console script
uv run script-scraper-upload --series-name "My Series" --series-dir "downloads/My Series"
```

## Notes for teammates

- Mirror availability changes often (especially LibGen / Z-Library). The fallback chain is intentional.
- Translation uses Google Translate via `deep-translator` (unofficial web endpoint). Large non-English books can take a long time; use `--no-translate` for faster POC runs.
- Do **not** commit credentials, `downloads/`, `output/`, or `.cache/`.
- Legal/compliance: only use this on content you are authorized to process for your workflow.

## More docs

- [`docs/download_sources.md`](docs/download_sources.md) — fallback chain + ad blocking
- [`docs/ocr_setup.md`](docs/ocr_setup.md) — scanned PDF OCR
- [`docs/google_drive_setup.md`](docs/google_drive_setup.md) — Drive OAuth
