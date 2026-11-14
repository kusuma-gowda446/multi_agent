"""Unit tests for unexplained findings computation and devil's advocate round.

Owner: Hema (Reasoning agents and checks).
"""

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.llm import LLMClient
from src.common.models import (
    Claim,
    Concept,
    Confirmation,
    Finding,
    Hypothesis,
    PatientContext,
    Provenance,
    Verdict,
)
from src.common.types import Band, ClaimType, TrustTier, VerdictResult
from src.graph.client import CaseGraphStorage, GraphClient
from src.reasoning.unexplained import devils_advocate_round, unexplained_findings


def test_unexplained_findings_calculation():
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=30,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    storage = CaseGraphStorage(encounter_id="enc-unex-1", context=ctx)
    client = GraphClient(
        "orchestrator",
        "0.1.0",
        "enc-unex-1",
        storage,
        clock,
        id_factory,
    )

    # Add 2 hypotheses
    client.add_hypothesis(
        Hypothesis(
            id="h-dengue",
            encounter_id="enc-unex-1",
            name="Dengue",
            origin=["KB"],
            must_not_miss=False,
            p_calibrated=0.65,
            band=Band.HIGH,
        )
    )
    client.add_hypothesis(
        Hypothesis(
            id="h-malaria",
            encounter_id="enc-unex-1",
            name="Malaria",
            origin=["KB"],
            must_not_miss=False,
            p_calibrated=0.15,
            band=Band.LOW,
        )
    )

    # Finding 1: Fever (explained by Dengue)
    client.add_finding(
        Finding(
            id="f-fever",
            encounter_id="enc-unex-1",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="386661006", display="Fever"),
            assertion="present",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="clinical_note", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )
    # Finding 2: Jaundice (unexplained by Dengue, abnormal bilirubin)
    client.add_finding(
        Finding(
            id="f-jaundice",
            encounter_id="enc-unex-1",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="18165001", display="Jaundice"),
            assertion="present",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="clinical_note", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )
    # Finding 3: Cough (absent - pertinent negative, not abnormal)
    client.add_finding(
        Finding(
            id="f-cough",
            encounter_id="enc-unex-1",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="49727002", display="Cough"),
            assertion="absent",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="clinical_note", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )

    # Claim & Verdict for fever -> Dengue (SUPPORT)
    client.add_claim(
        Claim(
            claim_id="c-fever-dengue",
            encounter_id="enc-unex-1",
            type=ClaimType.FINDING_DISEASE_LINK,
            finding_id="f-fever",
            hypothesis_id="h-dengue",
            proposed_by="generator@kb-lookup",
        )
    )
    client.add_verdict(
        Verdict(
            verdict_id="v-fever-dengue",
            claim_id="c-fever-dengue",
            claim_type=ClaimType.FINDING_DISEASE_LINK,
            result=VerdictResult.SUPPORT,
            deterministic=True,
            verifier="kb-link-checker@0.1.0",
            reason="Fever is documented evidence for dengue",
        )
    )

    # Claim & Verdict for jaundice -> Dengue (REFUTE or no link)
    client.add_claim(
        Claim(
            claim_id="c-jaundice-dengue",
            encounter_id="enc-unex-1",
            type=ClaimType.FINDING_DISEASE_LINK,
            finding_id="f-jaundice",
            hypothesis_id="h-dengue",
            proposed_by="generator@kb-lookup",
        )
    )
    client.add_verdict(
        Verdict(
            verdict_id="v-jaundice-dengue",
            claim_id="c-jaundice-dengue",
            claim_type=ClaimType.FINDING_DISEASE_LINK,
            result=VerdictResult.REFUTE,
            deterministic=True,
            verifier="kb-link-checker@0.1.0",
            reason="Jaundice is not typically seen in uncomplicated dengue",
        )
    )

    view = client.view()
    unex = unexplained_findings(view, top_k=5)

    # Only Jaundice is unexplained (fever is supported, cough is absent)
    assert len(unex) == 1
    assert unex[0].id == "f-jaundice"
    assert unex[0].code.display == "Jaundice"


def test_devils_advocate_round_canned(tmp_path):
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=45,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=5,
    )
    storage = CaseGraphStorage(encounter_id="enc-da-1", context=ctx)
    client = GraphClient(
        "orchestrator",
        "0.1.0",
        "enc-da-1",
        storage,
        clock,
        id_factory,
    )
    client.add_hypothesis(
        Hypothesis(
            id="h-dengue",
            encounter_id="enc-da-1",
            name="Dengue",
            origin=["KB"],
            must_not_miss=False,
            p_calibrated=0.70,
            band=Band.HIGH,
        )
    )
    jaundice_finding = Finding(
        id="f-jaundice",
        encounter_id="enc-da-1",
        kind="symptom",
        code=Concept(system="SNOMED-CT", code="18165001", display="Jaundice"),
        assertion="present",
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id="s1", source_type="clinical_note", extractor="ex@1", method="rules"
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    client.add_finding(jaundice_finding)

    llm = LLMClient(
        prompts_dir=tmp_path / "prompts",
        records_dir=tmp_path / "records",
        outbound_log_path=tmp_path / "outbound.jsonl",
        clock=clock,
    )

    canned_da_output = {
        "alternative_candidates": [
            {
                "name": "Leptospirosis",
                "rationale": "Severe icteric leptospirosis (Weil disease) accounts for unexplained jaundice in acute fever",
            },
            {
                "name": "Acute Viral Hepatitis",
                "rationale": "Hepatotrophic viral infection primarily manifests with fever followed by frank jaundice",
            },
        ],
        "claims": [
            {
                "finding_id": "f-jaundice",
                "hypothesis_name": "Leptospirosis",
                "proposed_relation": "supports",
                "reason": "Jaundice occurs in up to 10-20% of severe leptospirosis cases",
            }
        ],
    }

    inputs = {
        "context": client.view().context.model_dump(),
        "top_hypotheses": [{"name": "Dengue", "band": "HIGH", "p_calibrated": 0.70}],
        "unexplained_findings": [
            {
                "id": "f-jaundice",
                "display": "Jaundice",
                "assertion": "present",
                "value": None,
                "unit": None,
            }
        ],
        "round": 2,
    }
    llm.register_canned_response("proposer", "devils-advocate", "v1", inputs, canned_da_output)

    res = devils_advocate_round(client.view(), [jaundice_finding], llm, id_factory, round_num=2)
    assert not res.failed
    assert len(res.candidates) == 2
    assert res.candidates[0].name == "Leptospirosis"
    assert res.candidates[0].origin == ["LLM"]
    assert res.candidates[1].name == "Acute Viral Hepatitis"
    assert len(res.claims) == 1
    assert res.claims[0].hypothesis_id == "h-leptospirosis"
    assert res.tokens_used > 0
