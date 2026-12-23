"""PubMed E-utilities client and local verified-abstract cache for truth-grounded citations.

Owner: Deepa (Knowledge and numbers) & Kusuma (Control, screen and measurement).
Docs: docs/05-knowledge-base.md, docs/08-verification.md.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel

from src.common.span import span_check

logger = logging.getLogger("medagents.pubmed")

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
PUBMED_ARTICLE_URL = "https://pubmed.ncbi.nlm.nih.gov/{pmid}/"


class PubMedArticle(BaseModel):
    """One peer-reviewed PubMed record with verbatim abstract text."""

    pmid: str
    title: str
    authors: str = ""
    journal: str = ""
    year: str = ""
    doi: str | None = None
    url: str = ""
    abstract: str = ""
    citation_short: str = ""

    def model_post_init(self, __context: Any) -> None:
        if not self.url and self.pmid:
            self.url = PUBMED_ARTICLE_URL.format(pmid=self.pmid)
        if not self.citation_short:
            parts = [p for p in (self.authors, self.journal, self.year) if p]
            self.citation_short = " ".join(parts) if parts else f"PMID {self.pmid}"


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def parse_pubmed_xml(xml_text: str) -> list[PubMedArticle]:
    """Parse NCBI efetch XML (PubmedArticleSet) into PubMedArticle models."""
    articles: list[PubMedArticle] = []
    if not xml_text or not xml_text.strip():
        return articles
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        logger.warning("Failed to parse PubMed XML: %s", exc)
        return articles

    for art in root.findall("./PubmedArticle"):
        pmid = _clean_text(art.findtext("./MedlineCitation/PMID") or "")
        if not pmid:
            continue

        title_el = art.find("./MedlineCitation/Article/ArticleTitle")
        title = _clean_text("".join(title_el.itertext())) if title_el is not None else ""

        journal = _clean_text(
            art.findtext("./MedlineCitation/Article/Journal/ISOAbbreviation")
            or art.findtext("./MedlineCitation/Article/Journal/Title")
            or ""
        )
        year_raw = (
            art.findtext("./MedlineCitation/Article/Journal/JournalIssue/PubDate/Year")
            or art.findtext("./MedlineCitation/Article/Journal/JournalIssue/PubDate/MedlineDate")
            or ""
        )
        year_match = re.search(r"\d{4}", year_raw)
        year = year_match.group(0) if year_match else _clean_text(year_raw)

        author_names: list[str] = []
        for author in art.findall("./MedlineCitation/Article/AuthorList/Author"):
            last = _clean_text(author.findtext("LastName") or "")
            initials = _clean_text(author.findtext("Initials") or "")
            coll = _clean_text(author.findtext("CollectiveName") or "")
            if last:
                author_names.append(f"{last} {initials}".strip())
            elif coll:
                author_names.append(coll)
        if len(author_names) > 1:
            authors = f"{author_names[0]} et al."
        elif author_names:
            authors = author_names[0]
        else:
            authors = ""

        doi = (
            _clean_text(art.findtext("./PubmedData/ArticleIdList/ArticleId[@IdType='doi']") or "")
            or None
        )

        abs_parts = [
            _clean_text("".join(ab.itertext()))
            for ab in art.findall("./MedlineCitation/Article/Abstract/AbstractText")
        ]
        abstract = " ".join(p for p in abs_parts if p)

        articles.append(
            PubMedArticle(
                pmid=pmid,
                title=title,
                authors=authors,
                journal=journal,
                year=year,
                doi=doi,
                url=PUBMED_ARTICLE_URL.format(pmid=pmid),
                abstract=abstract,
            )
        )
    return articles


class PubMedClient:
    """PubMed literature grounder using a verified local cache and NCBI E-utilities."""

    def __init__(
        self,
        cache_path: Path | str | None = None,
        online: bool | None = None,
        http_client: httpx.Client | None = None,
        api_key: str | None = None,
        timeout: float = 4.0,
    ):
        self.cache_path = Path(cache_path) if cache_path else None
        if online is None:
            mode = os.environ.get("MEDAGENTS_PUBMED_MODE", "").strip().lower()
            if mode in ("cache", "off", "offline", "false", "0"):
                self.online = False
            elif os.environ.get("MEDAGENTS_SKIP_DOTENV"):
                self.online = False
            else:
                self.online = True
        else:
            self.online = online

        self._http = http_client or (httpx.Client(timeout=timeout) if self.online else None)
        self.api_key = api_key or os.environ.get("NCBI_API_KEY") or None
        self.timeout = timeout
        self._articles: dict[str, PubMedArticle] = {}
        self._query_cache: dict[str, list[str]] = {}
        self._failed_terms: set[str] = set()
        self._network_blocked_until: float = 0.0
        if self.cache_path and self.cache_path.exists():
            self._load_cache(self.cache_path)

    def _load_cache(self, path: Path) -> None:
        raw = json.loads(path.read_text(encoding="utf-8"))
        for pmid, item in raw.get("articles", {}).items():
            art = PubMedArticle.model_validate({"pmid": pmid, **item})
            self._articles[art.pmid] = art
        for qkey, pmids in raw.get("queries", {}).items():
            self._query_cache[qkey.lower()] = [str(p) for p in pmids]

    def save_cache(self, path: Path | str | None = None) -> None:
        """Persist in-memory articles and query index to disk."""
        target = Path(path) if path else self.cache_path
        if not target:
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "articles": {
                pmid: art.model_dump(exclude={"pmid"})
                for pmid, art in sorted(self._articles.items())
            },
            "queries": dict(sorted(self._query_cache.items())),
        }
        target.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def cached_articles(self) -> list[PubMedArticle]:
        """Return all articles currently held in the local cache."""
        return list(self._articles.values())

    def get_article(self, pmid: str) -> PubMedArticle | None:
        """Fetch one article by PMID from cache, or live from NCBI efetch if online."""
        pid = str(pmid).strip()
        if pid in self._articles:
            return self._articles[pid]
        if not self.online or self._http is None:
            return None
        fetched = self._efetch([pid])
        return fetched[0] if fetched else None

    def _params(self, extra: dict[str, Any]) -> dict[str, Any]:
        params = dict(extra)
        if self.api_key:
            params["api_key"] = self.api_key
        return params

    def _efetch(self, pmids: list[str]) -> list[PubMedArticle]:
        if not pmids or self._http is None:
            return []
        try:
            resp = self._http.get(
                f"{EUTILS_BASE}/efetch.fcgi",
                params=self._params({"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"}),
                timeout=self.timeout,
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("PubMed efetch failed for pmids=%s: %s", ",".join(pmids), exc)
            return []

        parsed = parse_pubmed_xml(resp.text)
        for art in parsed:
            self._articles[art.pmid] = art
        return parsed

    def search(self, term: str, max_results: int = 3) -> list[PubMedArticle]:
        """Search PubMed for `term`, returning articles (cached first, then live esearch+efetch)."""
        norm = _clean_text(term).lower()
        if not norm:
            return []

        if norm in self._query_cache:
            cached = [self._articles[p] for p in self._query_cache[norm] if p in self._articles]
            if cached:
                return cached[:max_results]

        if (
            self.online
            and self._http is not None
            and norm not in self._failed_terms
            and time.monotonic() >= self._network_blocked_until
        ):
            try:
                resp = self._http.get(
                    f"{EUTILS_BASE}/esearch.fcgi",
                    params=self._params(
                        {
                            "db": "pubmed",
                            "term": term,
                            "retmax": max_results,
                            "sort": "relevance",
                            "retmode": "json",
                        }
                    ),
                    timeout=self.timeout,
                )
                resp.raise_for_status()
                pmids = [str(p) for p in resp.json().get("esearchresult", {}).get("idlist", [])]
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                logger.warning("PubMed esearch timed out for term=%r: %s", term, exc)
                self._failed_terms.add(norm)
                self._network_blocked_until = time.monotonic() + 60.0
                pmids = []
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("PubMed esearch failed for term=%r: %s", term, exc)
                self._failed_terms.add(norm)
                pmids = []

            if pmids:
                missing = [p for p in pmids if p not in self._articles]
                if missing:
                    self._efetch(missing)
                found = [self._articles[p] for p in pmids if p in self._articles]
                if found:
                    self._query_cache[norm] = [a.pmid for a in found]
                    return found[:max_results]
                self._failed_terms.add(norm)

        # Offline / fallback search over cached articles by token overlap
        tokens = [t for t in re.findall(r"[a-z0-9]+", norm) if len(t) > 2]
        if not tokens:
            return []
        scored: list[tuple[int, PubMedArticle]] = []
        for art in self._articles.values():
            haystack = f"{art.title} {art.abstract}".lower()
            hits = sum(1 for tok in tokens if tok in haystack)
            if hits > 0:
                scored.append((hits, art))
        scored.sort(key=lambda pair: (-pair[0], pair[1].pmid))
        return [art for _, art in scored[:max_results]]

    def search_for_claim(
        self,
        disease: str,
        finding: str | None = None,
        max_results: int = 3,
    ) -> list[PubMedArticle]:
        """Search PubMed for literature linking `disease` and optional `finding`."""
        d_clean = _clean_text(disease)
        f_clean = _clean_text(finding or "")
        if not d_clean:
            return []

        cache_key = f"{d_clean.lower()}||{f_clean.lower()}"
        if cache_key in self._query_cache:
            cached = [
                self._articles[p] for p in self._query_cache[cache_key] if p in self._articles
            ]
            if cached:
                return cached[:max_results]

        results: list[PubMedArticle] = []
        if f_clean:
            results = self.search(
                f'("{d_clean}"[Title/Abstract]) AND ("{f_clean}"[Title/Abstract])',
                max_results=max_results,
            )
            results = [a for a in results if a.abstract]

        if not results and time.monotonic() >= self._network_blocked_until:
            results = self.search(
                f'("{d_clean}"[Title]) AND (diagnosis[Title/Abstract] OR clinical[Title/Abstract])',
                max_results=max_results,
            )
            results = [a for a in results if a.abstract]

        if not results:
            # Final offline/broad fallback over disease name alone
            results = [a for a in self.search(d_clean, max_results=max_results) if a.abstract]

        if results:
            self._query_cache[cache_key] = [a.pmid for a in results]
        return results[:max_results]

    def search_disease_profile(
        self,
        disease: str,
        max_results: int = 3,
    ) -> list[PubMedArticle]:
        """Search PubMed strictly by disease name (independent of any patient symptoms)."""
        raw = _clean_text(disease)
        if not raw:
            return []
        # Normalize composite names like "Sepsis / septic shock" -> "sepsis"
        primary = _clean_text(raw.split("/")[0])
        if primary.lower() == "non-specific viral fever":
            primary = "acute undifferentiated febrile illness"
        cache_key = f"disease_profile::{primary.lower()}"
        if cache_key in self._query_cache:
            cached = [
                self._articles[p] for p in self._query_cache[cache_key] if p in self._articles
            ]
            if cached:
                return cached[:max_results]

        # Score cached articles first: prefer title match + clinical manifestation keywords
        clinical_kws = (
            "clinical",
            "symptom",
            "manifestation",
            "feature",
            "presentation",
            "profile",
            "diagnostic",
        )
        aliases = [primary.lower()]
        if primary.lower() == "enteric fever":
            aliases.append("typhoid")
        if primary.lower() == "severe malaria":
            aliases.append("malaria")
        if primary.lower() == "urinary tract infection":
            aliases.append("uti")

        title_matches: list[tuple[int, str, PubMedArticle]] = []
        fallback_matches: list[tuple[int, str, PubMedArticle]] = []
        for art in self._articles.values():
            if not art.abstract:
                continue
            t_low = art.title.lower()
            a_low = art.abstract.lower()
            in_title = any(al in t_low for al in aliases)
            in_abs = any(al in a_low for al in aliases)
            if not in_title and not in_abs:
                continue
            score = (10 if in_title else 0) + sum(
                2 for kw in clinical_kws if kw in t_low or kw in a_low
            )
            bucket = title_matches if in_title else fallback_matches
            bucket.append((score, art.pmid, art))

        title_matches.sort(key=lambda x: (-x[0], x[1]))
        fallback_matches.sort(key=lambda x: (-x[0], x[1]))
        local_scored = title_matches if title_matches else fallback_matches
        if title_matches or len(local_scored) >= max_results or (local_scored and not self.online):
            chosen = [art for _, _, art in local_scored[:max_results]]
            self._query_cache[cache_key] = [a.pmid for a in chosen]
            return chosen

        if self.online and self._http is not None:
            query = (
                f'("{primary}"[Title]) AND '
                "(clinical[Title/Abstract] OR symptoms[Title/Abstract] OR "
                "manifestations[Title/Abstract] OR diagnosis[Title/Abstract])"
            )
            fetched = [a for a in self.search(query, max_results=max_results) if a.abstract]
            if fetched:
                self._query_cache[cache_key] = [a.pmid for a in fetched]
                return fetched[:max_results]

        chosen = [art for _, _, art in local_scored[:max_results]]
        if chosen:
            self._query_cache[cache_key] = [a.pmid for a in chosen]
        return chosen

    @staticmethod
    def verify_quote(article: PubMedArticle, quote: str) -> bool:
        """Verify `quote` appears verbatim in `article.abstract` (or `article.title` if empty)."""
        source_text = article.abstract or article.title
        return span_check(source_text, quote) is not None

    @staticmethod
    def best_grounded_sentence(
        article: PubMedArticle, keywords: list[str] | None = None
    ) -> str | None:
        """Return the highest-scoring verbatim sentence from `article.abstract`."""
        if not article.abstract:
            return article.title or None
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", article.abstract) if s.strip()]
        if not sentences:
            return None
        kws = [k.lower() for k in (keywords or []) if k]
        if not kws:
            return sentences[0]
        scored = [
            (sum(1 for kw in kws if kw in s.lower()), -idx, s) for idx, s in enumerate(sentences)
        ]
        scored.sort(reverse=True)
        chosen = scored[0][2]
        return chosen if span_check(article.abstract, chosen) is not None else None
