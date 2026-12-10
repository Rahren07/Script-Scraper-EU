from pathlib import Path

from script_scraper import config


def test_project_root_contains_pyproject():
    assert (config.PROJECT_ROOT / "pyproject.toml").is_file()


def test_default_paths_are_under_project_root():
    for value in (
        config.DEFAULT_EXCEL,
        config.DEFAULT_DOWNLOADS,
        config.DEFAULT_OUTPUT,
        config.DEFAULT_CREDENTIALS_PATH,
        config.DEFAULT_TOKEN_PATH,
        config.DEFAULT_STATE_PATH,
        config.TESSERACT_LOCAL_PATH,
    ):
        assert Path(value).is_absolute()
        assert Path(value).is_relative_to(config.PROJECT_ROOT)


def test_cache_dir_is_project_local():
    assert config.CACHE_DIR == config.PROJECT_ROOT / ".cache"
    assert config.EASYLIST_CACHE_DIR == config.CACHE_DIR / "easylist"


def test_default_sheet_name():
    assert config.DEFAULT_SHEET == "Sheet1"
