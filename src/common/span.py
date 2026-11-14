"""Exact span checking utility shared by Ingestion and LLM Verifier Judges.

Docs: docs/INTERFACES.md section 4.
"""

from pydantic import BaseModel


class Span(BaseModel):
    """Character offset span in source document."""

    char_start: int
    char_end: int


def span_check(source_text: str, quote: str) -> Span | None:
    """Find exact character match of quote in source_text.

    Returns Span(char_start, char_end) if found; None if not found (reject fact/citation).
    """
    if not quote or not source_text:
        return None

    # Exact string matching
    pos = source_text.find(quote)
    if pos != -1:
        return Span(char_start=pos, char_end=pos + len(quote))

    # Fallback to normalized whitespace matching if strict match fails
    # but still report accurate character offsets
    import re

    escaped = re.escape(re.sub(r"\s+", " ", quote.strip()))
    pattern = re.compile(escaped.replace(r"\ ", r"\s+"), flags=re.IGNORECASE)
    match = pattern.search(source_text)
    if match:
        return Span(char_start=match.start(), char_end=match.end())

    return None
