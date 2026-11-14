"""Unit tests for LLM proposer with schema validation and graceful fallback.

Owner: Hema (Reasoning agents and checks).
"""

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.llm import LLMClient
from src.common.models import Concept, Confirmation, Finding, PatientContext, Provenance
from src.common.types import TrustTier
from src.graph.client import CaseGraphStorage, GraphClient
from src.reasoning.proposer import propose_candidates


def test_proposer_canned_success(tmp_path):
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=35,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    storage = CaseGraphStorage(encounter_id="enc-prop-1", context=ctx)
    client = GraphClient(
        "ingestion",
        "0.1.0",
        "enc-prop-1",
        storage,
        clock,
        id_factory,
    )
    client.add_finding(
        Finding(
            id="f-rash",
            encounter_id="enc-prop-1",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="271807003", display="Skin rash"),
            assertion="present",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="clinical_note", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )

    llm = LLMClient(
        prompts_dir=tmp_path / "prompts",
        records_dir=tmp_path / "records",
        outbound_log_path=tmp_path / "outbound.jsonl",
        clock=clock,
    )

    canned_output = {
        "candidates": [
            {
                "name": "Dengue",
                "rationale": "Acute febrile illness with characteristic cutaneous rash on day 4",
            },
            {
                "name": "Measles",
                "rationale": "Maculopapular rash developing alongside persistent febrile prodrome",
            },
        ],
        "claims": [
            {
                "finding_id": "f-rash",
                "hypothesis_name": "Dengue",
                "proposed_relation": "supports",
                "reason": "Rash is a well-documented manifestation in febrile phase of dengue",
            }
        ],
    }

    inputs = {
        "context": client.view().context.model_dump(),
        "confirmed_findings": [
            {
                "id": "f-rash",
                "display": "Skin rash",
                "assertion": "present",
                "value": None,
                "unit": None,
            }
        ],
        "existing_hypotheses": [],
        "round": 1,
    }
    llm.register_canned_response("proposer", "proposer", "v1", inputs, canned_output)

    res = propose_candidates(client.view(), llm, id_factory, round_num=1)
    assert not res.failed
    assert len(res.candidates) == 2
    assert res.candidates[0].name == "Dengue"
    assert res.candidates[0].origin == ["LLM"]
    assert res.candidates[1].name == "Measles"
    assert len(res.claims) == 1
    assert res.claims[0].finding_id == "f-rash"
    assert res.claims[0].hypothesis_id == "h-dengue"
    assert res.tokens_used > 0
    assert res.latency_ms >= 0


def test_proposer_fallback_on_llm_error(tmp_path):
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=40,
        sex="female",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=2,
    )
    storage = CaseGraphStorage(encounter_id="enc-prop-2", context=ctx)
    client = GraphClient(
        "ingestion",
        "0.1.0",
        "enc-prop-2",
        storage,
        clock,
        id_factory,
    )

    llm = LLMClient(
        replay_mode=True,  # No canned responses in replay mode will raise LLMUnavailable
        prompts_dir=tmp_path / "prompts",
        records_dir=tmp_path / "records",
        outbound_log_path=tmp_path / "outbound.jsonl",
        clock=clock,
    )

    res = propose_candidates(client.view(), llm, id_factory, round_num=1)
    assert res.failed is True
    assert len(res.candidates) == 0
    assert len(res.claims) == 0
    assert "Replay response not found" in (res.error_message or "")
