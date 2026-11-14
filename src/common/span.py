"""Exact span checking utility shared by Ingestion and LLM Verifier Judges.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/INTERFACES.md section 4 & docs/team/poojitha.md Phase 2 task 2.
"""

import re
import unicodedata

from pydantic import BaseModel


class Span(BaseModel):
    """Character offset span in source document."""

    char_start: int
    char_end: int


def span_check(source_text: str, quote: str, match_index: int = 0) -> Span | None:
    """Find character-for-character match of quote in source_text.

    Rules (docs/team/poojitha.md Phase 2 task 2):
      1. Exact match character-for-character (case-sensitive).
      2. Unicode normalized (NFC) to correctly handle Indian scripts (Kannada, Devanagari).
      3. The only permitted normalization is collapsing repeated internal whitespace (spaces/tabs/newlines).
      4. Near misses (even a single character altered or mis-capitalized) return None (reject fact).
      5. If multiple occurrences exist, returns match by match_index (default 0: first match).

    Returns:
        Span(char_start, char_end) if verified; None if not found.
    """
    if not quote or not source_text:
        return None

    # Step 1: Unicode NFC normalization
    norm_source = unicodedata.normalize("NFC", source_text)
    norm_quote = unicodedata.normalize("NFC", quote.strip())

    # Direct exact search (supports repeated quotes via start index iteration)
    positions: list[int] = []
    start = 0
    while True:
        idx = norm_source.find(norm_quote, start)
        if idx == -1:
            break
        positions.append(idx)
        start = idx + 1

    if positions:
        chosen_idx = positions[min(match_index, len(positions) - 1)]
        return Span(char_start=chosen_idx, char_end=chosen_idx + len(norm_quote))

    # Step 2: Permitted normalization: collapsing repeated whitespace (case-sensitive)
    escaped_tokens = [re.escape(tok) for tok in norm_quote.split()]
    if not escaped_tokens:
        return None

    regex_pattern = re.compile(r"\s+".join(escaped_tokens))
    matches = list(regex_pattern.finditer(norm_source))
    if matches:
        chosen_match = matches[min(match_index, len(matches) - 1)]
        return Span(char_start=chosen_match.start(), char_end=chosen_match.end())

    return None
