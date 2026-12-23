"""Truth-grounded citation lookup & algorithmic/cognitive bias audit for DDX-Prototype.

Two core safety pillars:
1. Citation Grounding (ZERO invented PMIDs):
   - Loads verified real PubMed citations cached in `corpus/ddx_pubmed_cache.json`.
   - Every citation carries an explicit verification tier:
     * PUBMED_VERIFIED — real PMID + exact abstract quote confirmed via substring check
     * PUBMED_METADATA — real PMID/DOI/URL retrieved from NCBI, abstract quote unavailable
     * DB_SOURCE       — SHA-256 verified DDX-Prototype condition/ICD-10/evidence entry
     * UNVERIFIED      — fallback query link (never pretends to be a verified PMID)
2. Bias Elimination & Audit:
   - Exposure / base-rate neglect gate (flags rare outbreak/travel conditions like Ebola/Chagas
     when required exposure evidence is unconfirmed, keeping them safe in Must-Not-Miss without
     letting them outrank common respiratory/viral conditions on non-specific symptoms).
   - Confirmation-bias check (warns when 0 absent/contradicting findings were entered).
   - Premature-closure check (warns when #1 and #2 match closely).
   - Devil's Advocate counter-argument (explains why #1 could be wrong & lists top alternative).
   - Small-sample evidence check (warns when < 3 positive findings exist).
   - Demographic & population shift warning (synthetic DDXPlus cohort; missing age/sex checks).
"""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DDX_PUBMED_CACHE = ROOT / "corpus" / "ddx_pubmed_cache.json"

# Exposure-dependent conditions requiring explicit travel/contact evidence before ranking high
# Verified directly against data/ddx_prototype/ddxplus/release_conditions.json & release_evidences.json
EXPOSURE_GATES: dict[str, dict[str, Any]] = {
    "Ebola": {
        "required_any": ["E_73", "E_204"],
        "reason": (
            "Outbreak/travel-linked hemorrhagic fever: requires contact with infected case (E_73) "
            "or recent international travel (E_204) before outranking common viral illnesses."
        ),
        "penalty_factor": 0.35,
    },
    "Chagas": {
        "required_any": ["E_204"],
        "reason": (
            "Regionally endemic parasitic infection: requires travel/exposure history (E_204) "
            "before outranking common gastrointestinal or viral causes."
        ),
        "penalty_factor": 0.40,
    },
}


class DDXCitationStore:
    """Read-only verified citation index loaded from `corpus/ddx_pubmed_cache.json`."""

    def __init__(self, cache_path: Path = DDX_PUBMED_CACHE) -> None:
        self.cache_path = cache_path
        self._index: dict[str, list[dict[str, Any]]] = {}
        self.reload()

    def reload(self) -> None:
        if self.cache_path.exists():
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            self._index = raw.get("condition_index", {})
        else:
            self._index = {}

    def citations_for(self, condition_name: str, icd10: str = "") -> list[dict[str, Any]]:
        """Return verified citations for a DDXPlus condition (never invents PMIDs)."""
        out: list[dict[str, Any]] = []
        for entry in self._index.get(condition_name, []):
            tier = "PUBMED_VERIFIED" if entry.get("quote_verified") else "PUBMED_METADATA"
            out.append(
                {
                    "tier": tier,
                    "pmid": entry.get("pmid"),
                    "title": entry.get("title"),
                    "authors": entry.get("authors"),
                    "journal": entry.get("journal"),
                    "year": entry.get("year"),
                    "doi": entry.get("doi"),
                    "url": entry.get("url"),
                    "citation": entry.get("citation") or f"PMID {entry.get('pmid')}",
                    "quote": entry.get("quote") or "",
                    "quote_verified": bool(entry.get("quote_verified")),
                }
            )
        if not out:
            q = urllib.parse.quote_plus(f"{condition_name} diagnosis clinical guideline")
            out.append(
                {
                    "tier": "UNVERIFIED",
                    "pmid": None,
                    "title": f"Live PubMed search for {condition_name}",
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/?term={q}",
                    "citation": (
                        f"DDXPlus ICD-10 {icd10} (no cached PMID yet — click to verify on PubMed)"
                        if icd10
                        else "No cached PMID yet — click to verify on PubMed"
                    ),
                    "quote": "",
                    "quote_verified": False,
                }
            )
        return out

    def coverage_summary(self, conditions: list[str]) -> dict[str, Any]:
        verified_conds = 0
        metadata_conds = 0
        unverified_conds = 0
        for name in conditions:
            cits = self._index.get(name, [])
            if any(c.get("quote_verified") for c in cits):
                verified_conds += 1
            elif cits:
                metadata_conds += 1
            else:
                unverified_conds += 1
        total = max(1, len(conditions))
        return {
            "total_conditions": len(conditions),
            "pubmed_verified_count": verified_conds,
            "pubmed_metadata_count": metadata_conds,
            "unverified_count": unverified_conds,
            "verified_coverage_pct": round(((verified_conds + metadata_conds) / total) * 100.0, 1),
            "quote_verified_pct": round((verified_conds / total) * 100.0, 1),
        }


def build_bias_audit(
    *,
    present_count: int,
    absent_count: int,
    patient_meta: dict[str, Any],
    top_differential: list[dict[str, Any]],
    downgraded_exposures: list[dict[str, Any]],
    citation_coverage: dict[str, Any],
) -> dict[str, Any]:
    """Compute an explicit, actionable bias-mitigation audit for the active encounter."""
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []

    # 1. Rare / exposure-dependent base-rate neglect check
    if downgraded_exposures:
        names = ", ".join(d["name"] for d in downgraded_exposures)
        checks.append(
            {
                "id": "base_rate_exposure_gate",
                "label": "Base-Rate / Exotic Disease Bias Gate",
                "status": "MITIGATED",
                "detail": (
                    f"Downgraded {names} from outranking common illnesses because required "
                    "travel/outbreak exposure evidence is unconfirmed. Still kept safely in Must-Not-Miss."
                ),
            }
        )
    else:
        checks.append(
            {
                "id": "base_rate_exposure_gate",
                "label": "Base-Rate / Exotic Disease Bias Gate",
                "status": "PASS",
                "detail": "No unconfirmed exotic/travel-dependent conditions inflated the top differential.",
            }
        )

    # 2. Confirmation bias check (presence of negative / ruling-out findings)
    if absent_count == 0:
        msg = (
            "No absent/negative findings recorded yet. Ask targeted ruling-out questions "
            "to reduce confirmation bias."
        )
        warnings.append(msg)
        checks.append(
            {
                "id": "confirmation_bias",
                "label": "Confirmation Bias Check",
                "status": "ATTENTION",
                "detail": msg,
            }
        )
    else:
        checks.append(
            {
                "id": "confirmation_bias",
                "label": "Confirmation Bias Check",
                "status": "PASS",
                "detail": f"{absent_count} absent/refuting finding(s) actively penalize mismatched diagnoses.",
            }
        )

    # 3. Premature closure / close-margin check
    devils_advocate = ""
    if len(top_differential) >= 2:
        h1, h2 = top_differential[0], top_differential[1]
        margin = round(float(h1["match_score"]) - float(h2["match_score"]), 3)
        h1_unasked = [m["label"] for m in h1.get("missing_key_evidences", [])[:2]]
        h1_absent = [m["label"] for m in h1.get("matched_absent", [])[:2]]
        da_parts = [f"Alternative to test: **{h2['name']}** ({h2['icd10']})."]
        if h1_absent:
            da_parts.append(f"Refuting clues against {h1['name']}: {', '.join(h1_absent)}.")
        if h1_unasked:
            da_parts.append(f"Still unchecked for {h1['name']}: {', '.join(h1_unasked)}.")
        devils_advocate = " ".join(da_parts)
        if margin < 0.08 and present_count > 0:
            msg = (
                f"Close match between #{1} {h1['name']} and #{2} {h2['name']} "
                f"(gap {round(margin * 100)}%). Avoid premature closure — discriminate with next questions."
            )
            warnings.append(msg)
            checks.append(
                {
                    "id": "premature_closure",
                    "label": "Premature Closure Check",
                    "status": "ATTENTION",
                    "detail": msg,
                }
            )
        else:
            checks.append(
                {
                    "id": "premature_closure",
                    "label": "Premature Closure Check",
                    "status": "PASS",
                    "detail": f"Top alternatives displayed alongside {h1['name']} with Devil's Advocate counter-check.",
                }
            )

    # 4. Small-sample evidence check
    if present_count < 3:
        msg = (
            f"Only {present_count} positive finding(s) recorded — ranking stability is low. "
            "Gather more symptoms/vitals/history before acting."
        )
        warnings.append(msg)
        checks.append(
            {
                "id": "small_sample",
                "label": "Insufficient Evidence Check",
                "status": "ATTENTION",
                "detail": msg,
            }
        )
    else:
        checks.append(
            {
                "id": "small_sample",
                "label": "Insufficient Evidence Check",
                "status": "PASS",
                "detail": f"{present_count} positive findings evaluated.",
            }
        )

    # 5. Demographic & population distribution bias warning
    sex = str(patient_meta.get("sex") or "other_or_not_recorded")
    pop_notes = [
        "DDXPlus is a synthetic North American/global dataset — NOT calibrated to Indian local disease prevalence."
    ]
    if sex == "other_or_not_recorded":
        pop_notes.append(
            "Biological sex is unspecified; sex-specific risk adjustments cannot be assessed."
        )
    checks.append(
        {
            "id": "population_demographic_bias",
            "label": "Population & Demographic Shift",
            "status": "DISCLOSED",
            "detail": " ".join(pop_notes),
        }
    )

    # 6. Citation grounding check
    q_pct = citation_coverage.get("quote_verified_pct", 0.0)
    checks.append(
        {
            "id": "citation_grounding",
            "label": "Truth-Grounded Citation Check",
            "status": "PASS" if q_pct >= 80.0 else "ATTENTION",
            "detail": (
                f"{citation_coverage.get('pubmed_verified_count', 0)}/"
                f"{citation_coverage.get('total_conditions', 0)} top conditions have exact quote-verified PubMed PMIDs "
                f"({citation_coverage.get('verified_coverage_pct', 0)}% PMID coverage)."
            ),
        }
    )

    return {
        "checks": checks,
        "warnings": warnings,
        "downgraded_exposures": downgraded_exposures,
        "devils_advocate": devils_advocate,
        "safeguards_active": [
            "Confidence bands displayed prominently (reduces false-precision anchoring bias)",
            "Refuting/absent findings shown alongside supporting evidence (reduces confirmation bias)",
            "Top competing alternatives always visible (reduces premature-closure bias)",
            "Reference/ground-truth labels strictly held out from scoring (zero label leakage)",
            "Unconfirmed exotic/travel conditions gated by exposure evidence while kept in Must-Not-Miss",
        ],
    }
