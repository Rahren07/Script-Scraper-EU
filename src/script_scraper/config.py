"""Project-wide paths and defaults.

Every path is resolved from the repository root so the CLI behaves the same
regardless of the current working directory.
"""

from __future__ import annotations

from pathlib import Path

# src/script_scraper/config.py -> src/script_scraper -> src -> repository root
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# CLI defaults
DEFAULT_EXCEL = str(PROJECT_ROOT / "examples" / "input_template.xlsx")
DEFAULT_SHEET = "Sheet1"
DEFAULT_DOWNLOADS = str(PROJECT_ROOT / "downloads")
DEFAULT_ISBN_DOWNLOADS = "~/Downloads/Books"
DEFAULT_OUTPUT = str(PROJECT_ROOT / "output" / "script_scraper_output.xlsx")

# Runtime data (gitignored)
CACHE_DIR = PROJECT_ROOT / ".cache"
EASYLIST_CACHE_DIR = CACHE_DIR / "easylist"

# Google Drive OAuth files (gitignored)
DEFAULT_CREDENTIALS_PATH = str(PROJECT_ROOT / "google_credentials.json")
DEFAULT_TOKEN_PATH = str(PROJECT_ROOT / "google_drive_token.json")
DEFAULT_STATE_PATH = str(PROJECT_ROOT / "google_drive_state.json")

# Optional project-local OCR toolchain (see docs/ocr_setup.md)
TESSERACT_LOCAL_PATH = str(PROJECT_ROOT / ".tools" / "ocr-env" / "bin" / "tesseract")
