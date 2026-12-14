"""Unit tests for independent PubMed disease profiles and post-hoc patient report overlay.

Owner: Deepa (Knowledge and numbers) & Kusuma (Control, screen and measurement).
"""

from pathlib import Path

from src.common.clock import FixedClock
from src.common.llm import LLMClient
from src.common.models import Concept, Confirmation, Finding, Provenance
from src.common.types import TrustTier
from src.reasoning.disease_profile import independent_disease_evidence, overlay_patient_report
from src.reasoning.kb import KB
from src.reasoning.pubmed import PubMedClient

ROOT = Path(__file__).resolve().parents[2]


def _finding(
    fid: str,
    display: str,
    code: str,
    *,
    system: str = "SNOMED-CT",
    kind: str = "symptom",
    assertion: str = "present",
    value: float | None = None,
    unit: str | None = None,
    interpretation: str | None = None,
    quote: str | None = None,
) -> Finding:
    return Finding(
        id=fid,
        encounter_id="enc-dp-1",
        kind=kind,  # type: ignore[arg-type]
        code=Concept(system=system, code=code, display=display),  # type: ignore[arg-type]
        assertion=assertion,  # type: ignore[arg-type]
        value=value,
        unit=unit,
        interpretation=interpretation,  # type: ignore[arg-type]
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id="src-1",
            source_type="clinical_note" if kind != "lab" else "lab_pdf",
            quote=quote,
            extractor="test",
            method="rules",
        ),
        confirmation=Confirmation(status="confirmed"),
    )


def test_independent_disease_evidence_has_full_disease_features_unrelated_to_patient():
    kb = KB.load(str(ROOT / "kb"))
    pm = PubMedClient(cache_path=ROOT / "corpus" / "pubmed_cache.json", online=False)

    # Stage 1 takes ONLY the disease name (no patient findings)
    profile = independent_disease_evidence("Dengue", kb, pm)
    assert profile.disease_name == "Dengue"
    assert len(profile.sources) >= 2
    assert all(
        s["pmid"] and s["pubmed_url"].startswith("https://pubmed.ncbi.nlm.nih.gov/")
        for s in profile.sources
    )

    names = {f.name for f in profile.features}
    # Includes hallmark dengue features regardless of any patient input
    assert "Fever" in names
    assert "Headache" in names
    assert "Thrombocytopenia" in names
    assert "Leukopenia" in names
    assert "Retro-orbital pain" in names
    assert "Rash" in names

    # Every PubMed-grounded feature carries a verbatim quote verified against PubMed cache
    for feat in profile.features:
        assert feat.patient_status == "not_mentioned"
        if feat.grounded and feat.pmid:
            art = pm.get_article(feat.pmid)
            assert art is not None and feat.quote is not None
            assert pm.verify_quote(art, feat.quote)


def test_overlay_patient_report_marks_mentioned_denied_and_unmentioned():
    kb = KB.load(str(ROOT / "kb"))
    pm = PubMedClient(cache_path=ROOT / "corpus" / "pubmed_cache.json", online=False)

    indep_a = independent_disease_evidence("Dengue", kb, pm)
    indep_b = independent_disease_evidence("Dengue", kb, pm)
    # Independent stage is deterministic and identical before patient overlay
    assert [f.name for f in indep_a.features] == [f.name for f in indep_b.features]

    findings = [
        _finding(
            "f-1",
            "Retro-orbital pain",
            "426000000",
            assertion="present",
            quote="retro-orbital pain",
        ),
        _finding(
            "f-2",
            "Platelets",
            "777-3",
            system="LOINC",
            kind="lab",
            value=85.0,
            unit="10*3/uL",
            interpretation="low",
        ),
        _finding(
            "f-3",
            "Jaundice",
            "18165001",
            kind="sign",
            assertion="absent",
            quote="no jaundice",
        ),
    ]

    annotated = overlay_patient_report(indep_a, findings, kb)
    by_name = {f.name: f for f in annotated.features}

    assert by_name["Retro-orbital pain"].patient_status == "mentioned_in_report"
    assert "retro-orbital pain" in (by_name["Retro-orbital pain"].patient_evidence or "")

    assert by_name["Thrombocytopenia"].patient_status == "mentioned_in_report"
    assert "Platelets" in (by_name["Thrombocytopenia"].patient_evidence or "")

    assert by_name["Jaundice"].patient_status == "denied_or_normal"
    assert "no jaundice" in (by_name["Jaundice"].patient_evidence or "")

    # Unmentioned hallmark features (e.g. Arthralgia, Rash) remain in the independent list marked not_mentioned
    assert by_name["Arthralgia"].patient_status == "not_mentioned"
    assert annotated.mentioned_count >= 2
    assert annotated.denied_count >= 1
    assert annotated.not_mentioned_count >= 1


def test_llm_disease_evidence_and_patient_overlay_with_span_grounding(tmp_path):
    kb = KB.load(str(ROOT / "kb"))
    pm = PubMedClient(cache_path=ROOT / "corpus" / "pubmed_cache.json", online=False)
    llm = LLMClient(
        prompts_dir=tmp_path / "prompts",
        records_dir=tmp_path / "records",
        outbound_log_path=tmp_path / "outbound.jsonl",
        clock=FixedClock("2026-11-15T00:00:00Z"),
    )

    articles = pm.search_disease_profile("Dengue", max_results=3)
    seen = {a.pmid for a in articles}
    for e in kb.likelihood_ratios():
        if e.disease.display == "Dengue" and e.source.pmid and e.source.pmid not in seen:
            art = pm.get_article(e.source.pmid)
            if art and art.abstract:
                articles.append(art)
                seen.add(art.pmid)

    target_art = articles[0]
    exact_quote = pm.best_grounded_sentence(target_art, ["headache", "fever"])
    assert exact_quote is not None

    indep_inputs = {
        "disease_name": "Dengue",
        "articles": [
            {"pmid": a.pmid, "title": a.title, "abstract": a.abstract}
            for a in articles
            if a.abstract
        ],
    }
    llm.register_canned_response(
        "proposer",
        "disease-evidence",
        "v1",
        indep_inputs,
        {
            "features": [
                {
                    "name": "Headache",
                    "category": "symptom",
                    "pmid": target_art.pmid,
                    "quote": exact_quote,
                },
                {
                    "name": "Hallucinated sign",
                    "category": "sign",
                    "pmid": target_art.pmid,
                    "quote": "Fabricated sentence not in the PubMed abstract.",
                },
            ]
        },
    )

    prof = independent_disease_evidence("Dengue", kb, pm, llm=llm)
    feat_names = {f.name for f in prof.features}
    assert "Headache" in feat_names
    assert "Hallucinated sign" not in feat_names

    findings = [
        _finding("f-h", "Headache", "25064002", assertion="present", quote="severe headache")
    ]
    overlay_inputs = {
        "disease_name": "Dengue",
        "features": [f.name for f in prof.features],
        "patient_findings": [
            {
                "display": "Headache",
                "assertion": "present",
                "value": None,
                "unit": None,
                "interpretation": None,
                "source": "clinical_note",
                "quote": "severe headache",
            }
        ],
    }
    llm.register_canned_response(
        "judge",
        "patient-overlay",
        "v1",
        overlay_inputs,
        {
            "matches": [
                {
                    "name": "Headache",
                    "patient_status": "mentioned_in_report",
                    "patient_evidence": 'clinical note: "severe headache"',
                }
            ]
        },
    )

    annotated = overlay_patient_report(prof, findings, kb, llm=llm)
    by_name = {f.name: f for f in annotated.features}
    assert by_name["Headache"].patient_status == "mentioned_in_report"
    assert "severe headache" in (by_name["Headache"].patient_evidence or "")
