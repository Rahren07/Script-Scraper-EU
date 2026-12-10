import pytest

from script_scraper import cli, config


def test_parser_defaults():
    args = cli.build_parser().parse_args([])

    assert args.excel == config.DEFAULT_EXCEL
    assert args.sheet == config.DEFAULT_SHEET
    assert args.start == 2
    assert args.end is None
    assert args.downloads is None
    assert args.search is None
    assert args.output == config.DEFAULT_OUTPUT
    assert args.dry_run is False
    assert args.no_translate is False
    assert args.no_drive is False
    assert args.no_convert is False
    assert args.max_books is None


def test_main_dispatches_isbn(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "run_isbn_pipeline", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(
        cli.sys, "argv", ["script-scraper", "--isbn", "9780316769488", "--no-drive"]
    )

    cli.main()

    assert calls[0]["isbn"] == "9780316769488"
    assert calls[0]["downloads_base"] == config.DEFAULT_ISBN_DOWNLOADS
    assert calls[0]["upload_drive"] is False
    assert calls[0]["translate"] is True


def test_main_dispatches_search(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "run_search_pipeline", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(
        cli.sys,
        "argv",
        [
            "script-scraper",
            "--search",
            "supply chain security",
            "--search",
            "supply chain risk management",
            "--no-drive",
        ],
    )

    cli.main()

    assert calls[0]["queries"] == ["supply chain security", "supply chain risk management"]
    assert calls[0]["downloads_base"] == config.DEFAULT_DOWNLOADS
    assert calls[0]["upload_drive"] is False


def test_main_rejects_isbn_and_search(monkeypatch):
    monkeypatch.setattr(
        cli.sys,
        "argv",
        ["script-scraper", "--isbn", "9780316769488", "--search", "supply chain security"],
    )

    with pytest.raises(SystemExit) as excinfo:
        cli.main()

    assert excinfo.value.code == 2


def test_main_dispatches_pipeline(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "run_pipeline", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(
        cli.sys,
        "argv",
        [
            "script-scraper",
            "--no-drive",
            "--no-translate",
            "--no-convert",
            "--no-libgen",
            "--max-books",
            "2",
        ],
    )

    cli.main()

    assert calls[0]["downloads_base"] == config.DEFAULT_DOWNLOADS
    assert calls[0]["upload_drive"] is False
    assert calls[0]["translate"] is False
    assert calls[0]["convert"] is False
    assert calls[0]["enable_libgen"] is False
    assert calls[0]["max_books"] == 2


def test_main_reports_errors(monkeypatch, capsys):
    def fail(**kwargs):
        raise FileNotFoundError("missing input")

    monkeypatch.setattr(cli, "run_pipeline", fail)
    monkeypatch.setattr(cli.sys, "argv", ["script-scraper"])

    with pytest.raises(SystemExit) as excinfo:
        cli.main()

    assert excinfo.value.code == 1
    assert "Error: missing input" in capsys.readouterr().err
