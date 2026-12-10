import pytest

from script_scraper.conversion import language_utils as lu


def test_detect_language_returns_unknown_for_short_text(monkeypatch):
    def fail(text):
        raise AssertionError("detect should not be called")

    monkeypatch.setattr(lu, "detect", fail)
    assert lu.detect_language("short") == "unknown"


def test_detect_language_uses_langdetect(monkeypatch):
    monkeypatch.setattr(lu, "detect", lambda text: "fr")
    assert lu.detect_language("x" * lu.MIN_DETECT_CHARS) == "fr"


def test_detect_language_handles_langdetect_failure(monkeypatch):
    def fail(text):
        raise lu.LangDetectException("Error", "no features")

    monkeypatch.setattr(lu, "detect", fail)
    assert lu.detect_language("x" * lu.MIN_DETECT_CHARS) == "unknown"


@pytest.mark.parametrize("code,expected", [("en", True), ("unknown", True), ("fr", False)])
def test_is_english(monkeypatch, code, expected):
    monkeypatch.setattr(lu, "detect_language", lambda text: code)
    assert lu.is_english("text") is expected


def test_normalize_for_translate_strips_dialogue_prefix():
    assert lu._normalize_for_translate("— Hello") == ("— ", "Hello")
    assert lu._normalize_for_translate("Hello") == ("", "Hello")


def test_normalize_for_translate_normalizes_spaces():
    assert lu._normalize_for_translate("a\xa0b") == ("", "a b")


def test_looks_non_english_detects_source_language(monkeypatch):
    monkeypatch.setattr(lu, "detect_language", lambda text: "fr")
    assert lu._looks_non_english("C'était très bien", "fr")


def test_looks_non_english_ignores_english(monkeypatch):
    monkeypatch.setattr(lu, "detect_language", lambda text: "en")
    assert not lu._looks_non_english(
        "This is a normal English sentence with the and what you said.", "fr"
    )


def test_looks_non_english_ignores_blank():
    assert not lu._looks_non_english("   ", "fr")


def test_translate_to_english_returns_english_unchanged(monkeypatch):
    monkeypatch.setattr(lu, "is_english", lambda text: True)
    assert lu.translate_to_english("Hello") == ("Hello", False)


def test_translate_to_english_translates_with_known_language(monkeypatch):
    monkeypatch.setattr(lu, "is_english", lambda text: False)
    monkeypatch.setattr(lu, "detect_language", lambda text: "fr")
    monkeypatch.setattr(lu, "_translate_chunk", lambda text, language: "Hello")

    assert lu.translate_to_english("Bonjour", source_language="fr") == ("Hello", True)


def test_translate_to_english_keeps_chunk_on_error(monkeypatch):
    monkeypatch.setattr(lu, "is_english", lambda text: False)
    monkeypatch.setattr(lu, "detect_language", lambda text: "fr")

    def fail(text, language):
        raise RuntimeError("translate failed")

    monkeypatch.setattr(lu, "_translate_chunk", fail)

    assert lu.translate_to_english("Bonjour", source_language="fr") == ("Bonjour", False)


def test_translate_paragraphs_skips_english(monkeypatch):
    monkeypatch.setattr(lu, "detect_language", lambda text: "en")
    paragraphs = ["Hello"]

    assert lu.translate_paragraphs(paragraphs) == (paragraphs, "en", False, True)


def test_translate_paragraphs_translates_and_reports_available(monkeypatch):
    monkeypatch.setattr(lu, "detect_language", lambda text: "fr")
    monkeypatch.setattr(lu, "translate_to_english", lambda text, source_language=None: ("Hello", True))
    monkeypatch.setattr(lu, "_looks_non_english", lambda text, language: False)
    monkeypatch.setattr(lu.time, "sleep", lambda *_: None)

    translated, language, changed, available = lu.translate_paragraphs(["Bonjour"])

    assert translated == ["Hello"]
    assert language == "fr"
    assert changed is True
    assert available is True


def test_translate_paragraphs_reports_unavailable_when_nothing_translates(monkeypatch):
    monkeypatch.setattr(lu, "detect_language", lambda text: "fr")
    monkeypatch.setattr(lu, "translate_to_english", lambda text, source_language=None: (text, False))
    monkeypatch.setattr(lu, "_looks_non_english", lambda text, language: False)
    monkeypatch.setattr(lu.time, "sleep", lambda *_: None)

    translated, language, changed, available = lu.translate_paragraphs(["Bonjour"])

    assert translated == ["Bonjour"]
    assert changed is False
    assert available is False


def test_batch_translate_short_updates_paragraphs(monkeypatch):
    monkeypatch.setattr(lu, "translate_to_english", lambda text, source_language=None: ("Hello", True))
    monkeypatch.setattr(lu.time, "sleep", lambda *_: None)

    updated, succeeded = lu._batch_translate_short(["Bonjour", "Salut"], [0], "fr")

    assert updated == ["Hello", "Salut"]
    assert succeeded == 1
