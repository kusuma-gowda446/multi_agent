"""Fetch and cache REAL peer-reviewed PubMed citations for all 49 DDXPlus conditions.

Uses the repo's verified NCBI E-utilities `PubMedClient` politely (rate-limited) and saves to
`corpus/ddx_pubmed_cache.json` so all citations are 100% real, verifiable, and work offline.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from src.ddx_db import DDXPrototypeDB
from src.reasoning.pubmed import PubMedClient

ROOT = Path(__file__).resolve().parents[1]
CACHE_PATH = ROOT / "corpus" / "ddx_pubmed_cache.json"

# Clean query overrides for DDXPlus shorthand / typos so PubMed hits authoritative guidelines
QUERY_OVERRIDES: dict[str, str] = {
    "URTI": "acute upper respiratory tract infection adults diagnosis",
    "GERD": "gastroesophageal reflux disease diagnosis guidelines",
    "SLE": "systemic lupus erythematosus diagnosis guidelines",
    "PSVT": "paroxysmal supraventricular tachycardia diagnosis guidelines",
    "Larygospasm": "laryngospasm diagnosis management",
    "Possible NSTEMI / STEMI": "acute coronary syndrome STEMI NSTEMI diagnosis guideline",
    "Acute COPD exacerbation / infection": "COPD acute exacerbation diagnosis guideline",
    "Bronchospasm / acute asthma exacerbation": "acute asthma exacerbation diagnosis guideline",
    "Boerhaave": "Boerhaave syndrome esophageal rupture diagnosis",
    "HIV (initial infection)": "acute HIV infection diagnosis presentation",
}


def main() -> None:
    db = DDXPrototypeDB()
    pm = PubMedClient(cache_path=CACHE_PATH, timeout=10.0)
    index: dict[str, list[dict]] = {}
    if CACHE_PATH.exists():
        raw = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        index = raw.get("condition_index", {})

    total = len(db.conditions)
    fetched = 0
    for idx, cond in enumerate(sorted(db.conditions.keys()), start=1):
        if index.get(cond):
            print(f"[{idx}/{total}] CACHED  {cond} ({len(index[cond])} refs)")
            continue
        query = QUERY_OVERRIDES.get(cond, f"{cond} diagnosis clinical guideline")
        articles = pm.search(query, max_results=2)
        if not articles:
            articles = pm.search(cond, max_results=2)
        entries = []
        for art in articles:
            quote = pm.best_grounded_sentence(art, [cond.split("/")[0].strip(), "diagnosis"])
            if quote and not pm.verify_quote(art, quote):
                quote = ""
            entries.append(
                {
                    "pmid": art.pmid,
                    "title": art.title,
                    "authors": art.authors,
                    "journal": art.journal,
                    "year": art.year,
                    "doi": art.doi,
                    "url": art.url,
                    "citation": art.citation_short,
                    "quote": quote,
                    "quote_verified": bool(quote and pm.verify_quote(art, quote)),
                    "source_type": "pubmed_verified" if art.abstract else "pubmed_metadata",
                }
            )
        index[cond] = entries
        fetched += 1
        print(
            f"[{idx}/{total}] FETCHED {cond} -> {len(entries)} PMID(s): {[e['pmid'] for e in entries]}"
        )
        time.sleep(0.38)  # polite NCBI E-utilities rate limit (~2.6 req/s)

    pm.save_cache(CACHE_PATH)
    # Persist our condition -> verified citation index alongside the raw article cache
    raw = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
    raw["condition_index"] = index
    CACHE_PATH.write_text(json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")

    covered = sum(1 for v in index.values() if v)
    quoted = sum(1 for v in index.values() if any(e.get("quote_verified") for e in v))
    print(
        f"\nDONE: {covered}/{total} conditions have real PMIDs; {quoted}/{total} have verified abstract quotes."
    )
    print(f"Saved to {CACHE_PATH}")


if __name__ == "__main__":
    main()
