"""Versioned guideline corpus loader and chunk retrieval.

Owner: Deepa (Knowledge and numbers).
Docs: docs/team/deepa.md Phase 2 task 1 & docs/05-knowledge-base.md section 4.
"""

import re
from pathlib import Path

import yaml
from pydantic import BaseModel


class GuidelineChunk(BaseModel):
    chunk_id: str
    guideline: str
    edition: str
    section: str
    page: int
    text: str
    source_corpus: str


class GuidelineCorpus:
    """Versioned clinical guideline corpus for retrieval and quote verification."""

    def __init__(self, version: str, chunks: dict[str, GuidelineChunk]):
        self.version = version
        self._chunks = chunks

    @classmethod
    def load(cls, file_path: str = "corpus/fever_guidelines.yaml") -> "GuidelineCorpus":
        path = Path(file_path)
        if not path.exists():
            return cls(version="guideline-corpus@empty", chunks={})

        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        corpus_version = data.get("version", "guideline-corpus@2026-10")
        chunks: dict[str, GuidelineChunk] = {}
        for item in data.get("chunks", []):
            cid = item["chunk_id"]
            chunks[cid] = GuidelineChunk(
                chunk_id=cid,
                guideline=item["guideline"],
                edition=item["edition"],
                section=item["section"],
                page=item["page"],
                text=item["text"],
                source_corpus=corpus_version,
            )
        return cls(version=corpus_version, chunks=chunks)

    def get_chunk(self, chunk_id: str) -> GuidelineChunk | None:
        """Lookup chunk by exact chunk_id."""
        return self._chunks.get(chunk_id)

    def find_relevant_chunks(self, keyword: str) -> list[GuidelineChunk]:
        """Find chunks matching keyword (exact substring first, then significant tokens)."""
        kw = keyword.lower().strip()
        if not kw:
            return []
        exact = [
            c
            for c in self._chunks.values()
            if kw in c.text.lower() or kw in c.section.lower() or kw in c.guideline.lower()
        ]
        if exact:
            return exact

        stop = {"fever", "acute", "infection", "disease", "syndrome", "severe", "suspected"}
        tokens = [t for t in re.findall(r"[a-z0-9]+", kw) if len(t) >= 4 and t not in stop]
        if not tokens:
            return []
        return [
            c
            for c in self._chunks.values()
            if any(
                tok in c.text.lower() or tok in c.section.lower() or tok in c.guideline.lower()
                for tok in tokens
            )
        ]
