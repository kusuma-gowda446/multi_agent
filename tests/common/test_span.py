"""Unit tests for exact-quote span checking utility.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/team/poojitha.md Phase 2 task 2.
"""

from src.common.span import span_check


def test_exact_match():
    source = "Patient complains of retro-orbital pain and persistent vomiting since morning."
    quote = "retro-orbital pain"
    res = span_check(source, quote)
    assert res is not None
    assert source[res.char_start : res.char_end] == quote


def test_near_miss_fails():
    """Safety requirement: Near misses with even 1 changed character must be rejected."""
    source = "Platelet count 85 x10^3/uL."
    # Near miss 1: character typo
    quote_typo = "Platelet count 86 x10^3/uL."
    assert span_check(source, quote_typo) is None

    # Near miss 2: wrong case
    quote_case = "platelet count 85 x10^3/uL."
    assert span_check(source, quote_case) is None


def test_collapsed_whitespace_across_newlines():
    source = "Doctor: Any pain behind the eyes?\nPatient: Yes,   behind\nthe  eyes."
    quote = "behind the eyes"
    res = span_check(source, quote)
    assert res is not None
    extracted = source[res.char_start : res.char_end]
    assert "behind" in extracted and "eyes" in extracted


def test_repeated_quotes():
    source = "fever for 4 days. Patient confirmed fever for 4 days repeatedly."
    quote = "fever for 4 days"
    # First match
    res1 = span_check(source, quote, match_index=0)
    assert res1 is not None
    assert res1.char_start == 0

    # Second match
    res2 = span_check(source, quote, match_index=1)
    assert res2 is not None
    assert res2.char_start > 0


def test_unicode_indian_scripts():
    """Verify Unicode handling for Indian scripts (Kannada and Devanagari)."""
    # Kannada: "ಜ್ವರ ಮತ್ತು ಮೈಕೈ ನೋವು" (Fever and body pain)
    kannada_source = "ರೋಗಿಗೆ ನಾಲ್ಕು ದಿನಗಳಿಂದ ಜ್ವರ ಮತ್ತು ಮೈಕೈ ನೋವು ಇದೆ."
    kannada_quote = "ಜ್ವರ ಮತ್ತು ಮೈಕೈ ನೋವು"
    res_k = span_check(kannada_source, kannada_quote)
    assert res_k is not None
    assert kannada_source[res_k.char_start : res_k.char_end] == kannada_quote

    # Devanagari: "तेज़ बुखार और सिरदर्द" (High fever and headache)
    hindi_source = "मरीज को तीन दिन से तेज़ बुखार और सिरदर्द है।"
    hindi_quote = "तेज़ बुखार और सिरदर्द"
    res_h = span_check(hindi_source, hindi_quote)
    assert res_h is not None
    assert hindi_source[res_h.char_start : res_h.char_end] == hindi_quote
