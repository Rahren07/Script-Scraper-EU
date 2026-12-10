# Download source fallback chain

When a book is missing on the first source, the pipeline tries the next.

```text
LibGen → Z-Library → OceanOfPDF → mark as "not found"
```

Implemented in:

- `src/script_scraper/scrapers/download_orchestrator.py` — builds the chain
- `src/script_scraper/scrapers/libgen_downloader.py`
- `src/script_scraper/scrapers/zlib_downloader.py`
- `src/script_scraper/scrapers/ocean_downloader.py`
- `src/script_scraper/scrapers/base_downloader.py` — shared matching + orchestration
- `src/script_scraper/scrapers/easylist_adblock.py` — EasyList ad blocking
- `src/script_scraper/scrapers/browser_guard.py` — navigation allowlist + popup guard

## Input Excel formats

### Direct mode (recommended)

Skip Goodreads. One row = one book.

| Book-Name / Book Name | Author-Name / Author Name | Series Name (optional) | Book Number (optional) |
|---|---|---|---|
| Get Over It | Lisa Oliver | The Gods Made Me Do It | 1 |
| Angels' Blood | Nalini Singh | Guild Hunter | 1 |

- **Book Name** + **Author Name** drive search on all sources
- **Series Name** is optional — groups files into subfolders under `downloads/`
- If Series Name is blank, books go under `Direct Upload/`

### Series mode (optional)

| Series Name | Goodreads URL |
|---|---|
| The Gods Made Me Do It | https://www.goodreads.com/series/... |

Scrapes Goodreads for whole-number books, then downloads via the same fallback chain.

## Ad blocking

Browser sources (Z-Library, OceanOfPDF) use EasyList filter lists (same family as uBlock Origin):

- `easylist.txt` — ads
- `easyprivacy.txt` — trackers
- `fanboy-annoyance.txt` — annoyances / popups

Lists are cached under `.cache/easylist/` for 24 hours.

A **navigation allowlist** also blocks full-page redirects away from known mirrors.

Z-Library mirrors are validated against real Z-Library DOM markers, so dead or parked domains are skipped instead of silently returning no results. Override the mirror list with `ZLIBRARY_BASE_URL`.

LibGen uses HTTP requests and prefers direct `get.php` / mirror download links.

OceanOfPDF is Cloudflare-protected. Install the `antibot` extra and fetch the Camoufox browser for the headless bypass (`uv sync --extra antibot && uv run camoufox fetch`); headed Chrome also works as a fallback.

## Run

See the root [`README.md`](../README.md) for clone, setup, and CLI examples.
