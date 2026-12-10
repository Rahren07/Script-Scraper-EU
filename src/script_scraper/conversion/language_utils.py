from __future__ import annotations

import os
import re
import time
from typing import List, Optional, Tuple

from deep_translator import GoogleTranslator
from langdetect import LangDetectException, detect

CHUNK_SIZE = 4500
MIN_DETECT_CHARS = 80
PARAGRAPH_DELAY_SECONDS = 0.12
MAX_TRANSLATE_RETRIES = 3
BATCH_SHORT_MAX_CHARS = 3500
SHORT_PARAGRAPH_CHARS = 120

# Dialogue / typography prefixes that often break Google Translate.
_LEADING_DIALOGUE_RE = re.compile(
    r"^(?P<prefix>(?:\s*[—–\-•*]|\s)+)(?P<body>.*)$",
    re.DOTALL,
)


def detect_language(text: str) -> str:
    sample = " ".join(text.split())
    if len(sample) < MIN_DETECT_CHARS:
        return "unknown"
    try:
        return detect(sample)
    except LangDetectException:
        return "unknown"


def is_english(text: str) -> bool:
    language = detect_language(text)
    return language in ("en", "unknown")


def _normalize_for_translate(text: str) -> Tuple[str, str]:
    """
    Strip leading dialogue dashes / bullets that cause TranslationNotFound,
    and normalize NBSP. Returns (prefix_to_restore, clean_body).
    """
    cleaned = text.replace("\xa0", " ").replace("\u202f", " ")
    match = _LEADING_DIALOGUE_RE.match(cleaned)
    if not match:
        return "", cleaned
    prefix = match.group("prefix") or ""
    body = (match.group("body") or "").strip()
    if not body:
        return "", cleaned
    # Keep a simple readable prefix in output.
    restore = "— " if any(ch in prefix for ch in ("—", "–", "-")) else prefix
    return restore, body


def _looks_non_english(text: str, source_language: str) -> bool:
    """Heuristic for leftover native text after a partial translation pass."""
    sample = text.strip()
    if not sample:
        return False

    # Strong English signal — do not re-translate.
    if re.search(
        r"\b(the|and|what|you|said|asked|with|this|that|was|were|"
        r"his|her|they|have|from|about|would|could|there)\b",
        sample,
        re.IGNORECASE,
    ):
        # Still allow if clearly French-dominant (accents + French cues).
        has_accents = bool(re.search(r"[àâäéèêëïîôùûüçœæ]", sample, re.IGNORECASE))
        has_fr_cue = bool(
            re.search(
                r"\b(qu'est-ce|demanda|répondit|c'est|n'est|j'ai|t'as)\b",
                sample,
                re.IGNORECASE,
            )
        )
        if not (has_accents and has_fr_cue):
            language = detect_language(sample)
            if language == "en" or (
                language == "unknown" and not (has_accents or has_fr_cue)
            ):
                return False

    language = detect_language(sample)
    if language not in ("en", "unknown") and language == source_language:
        return True
    if language not in ("en", "unknown") and source_language not in ("en", "unknown"):
        return True

    if source_language == "fr":
        if re.search(r"[àâäéèêëïîôùûüçœæ]", sample, re.IGNORECASE):
            return True
        if re.search(
            r"\b("
            r"qu'est-ce|demanda|répondit|répond|c'est|n'est|j'ai|t'as|"
            r"thune|louf|aucun|bien\s+sûr|parce\s+que|"
            r"monsieur|docteur"
            r")\b",
            sample,
            re.IGNORECASE,
        ):
            return True
        # Short dialogue with no English function words is often leftover French.
        if sample.startswith(("—", "–")) and len(sample) < 120:
            if not re.search(
                r"\b(the|and|what|you|said|asked|with|this|that|was|were|"
                r"his|her|i|me|my|we|he|she|it|a|an|to|of|in|on)\b",
                sample,
                re.IGNORECASE,
            ):
                return True
    return False


def _translate_chunk(text: str, source_language: str) -> str:
    if not text.strip():
        return text

    prefix, body = _normalize_for_translate(text)
    payload = body if body else text
    source = source_language if source_language != "unknown" else "auto"
    last_error: Optional[Exception] = None
    proxy_keys = (
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
        "http_proxy", "https_proxy", "all_proxy",
    )
    saved_proxy = {key: os.environ.pop(key, None) for key in proxy_keys}

    try:
        for attempt in range(MAX_TRANSLATE_RETRIES):
            try:
                translator = GoogleTranslator(source=source, target="en")
                result = translator.translate(payload)
                if result is None:
                    raise RuntimeError("Translator returned empty result")
                if prefix and not result.startswith(prefix.strip()[:1]):
                    return f"{prefix}{result}"
                return result
            except Exception as exc:
                last_error = exc
                # Retry once without any punctuation edge-cases.
                if attempt == 0 and payload != text:
                    payload = re.sub(r"^[^\wÀ-ÿ]+", "", text).strip() or text
                if attempt + 1 < MAX_TRANSLATE_RETRIES:
                    time.sleep(1.5 * (attempt + 1))
    finally:
        for key, value in saved_proxy.items():
            if value is not None:
                os.environ[key] = value

    raise last_error or RuntimeError("Translation failed")


def translate_to_english(text: str, source_language: Optional[str] = None) -> Tuple[str, bool]:
    language = source_language or detect_language(text)

    # Only skip when we truly believe the paragraph is English.
    # Do NOT treat "unknown" as English when a document-level language is known.
    if source_language and source_language not in ("en", "unknown"):
        pass
    elif is_english(text):
        return text, False

    if language in ("en",):
        return text, False
    if language == "unknown" and not source_language:
        return text, False
    if language == "unknown":
        language = source_language or "auto"

    translated_parts: List[str] = []
    cursor = 0
    any_success = False
    while cursor < len(text):
        chunk = text[cursor : cursor + CHUNK_SIZE]
        try:
            translated_parts.append(
                _translate_chunk(chunk, language if language != "auto" else "unknown")
            )
            any_success = True
        except Exception:
            translated_parts.append(chunk)
        cursor += CHUNK_SIZE

    result = "".join(translated_parts)
    changed = any_success and result != text
    return result, changed


def _batch_translate_short(
    paragraphs: List[str],
    indices: List[int],
    source_language: str,
) -> Tuple[List[str], int]:
    """
    Translate short leftover paragraphs in batches so Google Translate
    gets enough context and short dialogue is less likely to fail.
    """
    output = list(paragraphs)
    succeeded = 0
    batch_indices: List[int] = []
    batch_texts: List[str] = []
    batch_chars = 0
    separator = "\n<<<P>>>\n"

    def flush() -> None:
        nonlocal succeeded, batch_indices, batch_texts, batch_chars
        if not batch_indices:
            return
        # Normalize each line for the batch payload.
        normalized = []
        prefixes = []
        for text in batch_texts:
            prefix, body = _normalize_for_translate(text)
            prefixes.append(prefix)
            normalized.append(body or text)
        joined = separator.join(normalized)
        try:
            translated, did = translate_to_english(joined, source_language=source_language)
            parts = re.split(r"\s*<<<P>>>\s*", translated) if did else []
            if did and len(parts) == len(batch_texts):
                for idx, part, prefix in zip(batch_indices, parts, prefixes):
                    output[idx] = f"{prefix}{part}" if prefix else part
                succeeded += len(batch_indices)
            else:
                for idx, text in zip(batch_indices, batch_texts):
                    try:
                        new_text, did_one = translate_to_english(
                            text, source_language=source_language
                        )
                        if did_one:
                            output[idx] = new_text
                            succeeded += 1
                    except Exception:
                        pass
                    time.sleep(PARAGRAPH_DELAY_SECONDS)
        except Exception:
            for idx, text in zip(batch_indices, batch_texts):
                try:
                    new_text, did_one = translate_to_english(
                        text, source_language=source_language
                    )
                    if did_one:
                        output[idx] = new_text
                        succeeded += 1
                except Exception:
                    pass
                time.sleep(PARAGRAPH_DELAY_SECONDS)

        batch_indices = []
        batch_texts = []
        batch_chars = 0
        time.sleep(PARAGRAPH_DELAY_SECONDS)

    for idx in indices:
        text = paragraphs[idx]
        size = len(text)
        if batch_chars + size > BATCH_SHORT_MAX_CHARS and batch_indices:
            flush()
        batch_indices.append(idx)
        batch_texts.append(text)
        batch_chars += size
    flush()
    return output, succeeded


def translate_paragraphs(
    paragraphs: List[str],
) -> Tuple[List[str], str, bool, bool]:
    """
    Returns (paragraphs, language, translated, translation_available).

    translation_available is False when no non-English paragraph could be
    translated at all (caller should keep native-language DOCX).
    """
    combined = "\n".join(p for p in paragraphs if p.strip())
    language = detect_language(combined)
    if language in ("en", "unknown"):
        return paragraphs, language, False, True

    translated: List[str] = []
    changed = False
    succeeded = 0

    for paragraph in paragraphs:
        if not paragraph.strip():
            translated.append(paragraph)
            continue

        try:
            # Always pass document-level language so short dialogue is not skipped.
            new_text, did_translate = translate_to_english(
                paragraph, source_language=language
            )
            translated.append(new_text)
            if did_translate:
                succeeded += 1
                changed = True
        except Exception:
            translated.append(paragraph)

        time.sleep(PARAGRAPH_DELAY_SECONDS)

    # Second pass: catch leftover native paragraphs (esp. short dialogue).
    residual_indices = [
        i
        for i, text in enumerate(translated)
        if text.strip() and _looks_non_english(text, language)
    ]
    if residual_indices:
        print(
            f"[TRANSLATE] Retrying {len(residual_indices)} leftover "
            f"native paragraphs..."
        )
        short_indices = [
            i for i in residual_indices if len(translated[i]) <= SHORT_PARAGRAPH_CHARS
        ]
        long_indices = [
            i for i in residual_indices if len(translated[i]) > SHORT_PARAGRAPH_CHARS
        ]

        if short_indices:
            translated, short_ok = _batch_translate_short(
                translated, short_indices, language
            )
            if short_ok:
                succeeded += short_ok
                changed = True

        for idx in long_indices:
            try:
                new_text, did_translate = translate_to_english(
                    translated[idx], source_language=language
                )
                if did_translate:
                    translated[idx] = new_text
                    succeeded += 1
                    changed = True
            except Exception:
                pass
            time.sleep(PARAGRAPH_DELAY_SECONDS)

    translation_available = succeeded > 0
    return translated, language, changed, translation_available
