"""Unit tests for Citation Entailment Judge with exact span check.

Owner: Deepa (Knowledge and numbers) & Hema (Verifier Catalogue).
"""

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.llm import LLMClient
from src.common.models import Claim, PatientContext
from src.common.types import ClaimType, VerdictResult
from src.graph.client import CaseGraphStorage, GraphClient
from src.reasoning.corpus import GuidelineCorpus
from src.reasoning.kb import KB
from src.reasoning.pubmed import PubMedClient
from src.verifiers.citation_judge import CitationEntailmentJudge


def test_citation_judge_valid_exact_quote(tmp_path):
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=28,
        sex="female",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=3,
    )
    storage = CaseGraphStorage(encounter_id="enc-cite-1", context=ctx)
    client = GraphClient(
        "intake",
        "0.1.0",
        "enc-cite-1",
        storage,
        clock,
        id_factory,
    )

    corpus = GuidelineCorpus.load("corpus/fever_guidelines.yaml")
    llm = LLMClient(
        prompts_dir=tmp_path / "prompts",
        records_dir=tmp_path / "records",
        outbound_log_path=tmp_path / "outbound.jsonl",
        clock=clock,
    )

    claim = Claim(
        claim_id="c-dengue-thrombocytopenia",
        encounter_id="enc-cite-1",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-thrombocytopenia",
        hypothesis_id="h-dengue",
        proposed_relation="supports",
        proposed_by="proposer@llm",
    )

    canned_judge_output = {
        "entails": True,
        "quote": "Thrombocytopenia and progressive leukopenia are prominent hematological hallmarks of acute dengue infection during the early febrile phase.",
        "rationale": "WHO guidelines explicitly confirm thrombocytopenia as a key hematological hallmark in dengue.",
    }

    target_chunk = corpus.get_chunk("who-dengue-s3-p12")
    assert target_chunk is not None

    inputs = {
        "claim": {
            "claim_id": claim.claim_id,
            "finding_id": claim.finding_id,
            "hypothesis": "dengue",
            "proposed_relation": claim.proposed_relation,
        },
        "chunk": {
            "chunk_id": target_chunk.chunk_id,
            "guideline": target_chunk.guideline,
            "section": target_chunk.section,
            "text": target_chunk.text,
        },
    }
    llm.register_canned_response("judge", "citation-entailment", "v1", inputs, canned_judge_output)

    judge = CitationEntailmentJudge(corpus=corpus, llm=llm)
    kb = KB.load("kb")

    verdict = judge.verify(claim, client.view(), kb)
    assert verdict.result == VerdictResult.SUPPORT
    assert not verdict.deterministic
    assert verdict.citation is not None
    assert verdict.citation.chunk_id == "who-dengue-s3-p12"
    assert "Thrombocytopenia" in verdict.citation.quote


def test_citation_judge_hallucinated_quote_rejected(tmp_path):
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=50,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    storage = CaseGraphStorage(encounter_id="enc-cite-2", context=ctx)
    client = GraphClient(
        "intake",
        "0.1.0",
        "enc-cite-2",
        storage,
        clock,
        id_factory,
    )

    corpus = GuidelineCorpus.load("corpus/fever_guidelines.yaml")
    llm = LLMClient(
        prompts_dir=tmp_path / "prompts",
        records_dir=tmp_path / "records",
        outbound_log_path=tmp_path / "outbound.jsonl",
        clock=clock,
    )

    claim = Claim(
        claim_id="c-dengue-hallucinated",
        encounter_id="enc-cite-2",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-hallucinated",
        hypothesis_id="h-dengue",
        proposed_relation="supports",
        proposed_by="proposer@llm",
    )

    # Canned output with quote NOT matching chunk verbatim (hallucinated wording)
    canned_judge_output = {
        "entails": True,
        "quote": "Dengue always causes massive thrombocytopenia in 100% of febrile patients.",
        "rationale": "Fabricated rationale.",
    }

    target_chunk = corpus.get_chunk("who-dengue-s3-p12")
    inputs = {
        "claim": {
            "claim_id": claim.claim_id,
            "finding_id": claim.finding_id,
            "hypothesis": "dengue",
            "proposed_relation": claim.proposed_relation,
        },
        "chunk": {
            "chunk_id": target_chunk.chunk_id,
            "guideline": target_chunk.guideline,
            "section": target_chunk.section,
            "text": target_chunk.text,
        },
    }
    llm.register_canned_response("judge", "citation-entailment", "v1", inputs, canned_judge_output)

    judge = CitationEntailmentJudge(corpus=corpus, llm=llm)
    kb = KB.load("kb")

    verdict = judge.verify(claim, client.view(), kb)
    # Must fail span check and return UNVERIFIABLE
    assert verdict.result == VerdictResult.UNVERIFIABLE
    assert verdict.unverifiable_reason == "no_source_found"
    assert "Span check failed" in verdict.reason


def test_citation_judge_no_relevant_chunk():
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=25,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=2,
    )
    storage = CaseGraphStorage(encounter_id="enc-cite-3", context=ctx)
    client = GraphClient(
        "intake",
        "0.1.0",
        "enc-cite-3",
        storage,
        clock,
        id_factory,
    )

    corpus = GuidelineCorpus.load("corpus/fever_guidelines.yaml")
    llm = LLMClient()
    judge = CitationEntailmentJudge(corpus=corpus, llm=llm)
    kb = KB.load("kb")

    claim = Claim(
        claim_id="c-unknown-disease",
        encounter_id="enc-cite-3",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-fever",
        hypothesis_id="h-rare-unrecorded-tropical-condition",
        proposed_by="proposer@llm",
    )

    verdict = judge.verify(claim, client.view(), kb)
    assert verdict.result == VerdictResult.UNVERIFIABLE
    assert verdict.unverifiable_reason == "no_source_found"


def test_citation_judge_pubmed_fallback_valid_and_hallucinated(tmp_path):
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=30,
        sex="female",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=3,
    )
    storage = CaseGraphStorage(encounter_id="enc-cite-pm", context=ctx)
    client = GraphClient("intake", "0.1.0", "enc-cite-pm", storage, clock, id_factory)

    corpus = GuidelineCorpus.load("corpus/fever_guidelines.yaml")
    pubmed = PubMedClient(cache_path="corpus/pubmed_cache.json", online=False)
    llm = LLMClient(
        prompts_dir=tmp_path / "prompts",
        records_dir=tmp_path / "records",
        outbound_log_path=tmp_path / "outbound.jsonl",
        clock=clock,
    )

    # Chikungunya has no chunk in fever_guidelines.yaml -> falls back to PubMed cache (PMID 43076420)
    art = pubmed.search_for_claim("Chikungunya")[0]
    exact_quote = pubmed.best_grounded_sentence(art, ["arthralgia", "fever"])
    assert exact_quote is not None

    claim = Claim(
        claim_id="c-chik-arthralgia",
        encounter_id="enc-cite-pm",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-arthralgia",
        hypothesis_id="h-chikungunya",
        proposed_relation="supports",
        proposed_by="proposer@llm",
    )
    inputs = {
        "claim": {
            "claim_id": claim.claim_id,
            "finding_id": claim.finding_id,
            "hypothesis": "chikungunya",
            "proposed_relation": claim.proposed_relation,
        },
        "chunk": {
            "chunk_id": f"pmid-{art.pmid}",
            "guideline": f"{art.citation_short} - {art.title}",
            "section": f"PubMed PMID {art.pmid} Abstract",
            "text": art.abstract,
        },
    }
    llm.register_canned_response(
        "judge",
        "citation-entailment",
        "v1",
        inputs,
        {
            "entails": True,
            "quote": exact_quote,
            "rationale": "PubMed abstract confirms fever and arthralgia in chikungunya.",
        },
    )

    judge = CitationEntailmentJudge(corpus=corpus, llm=llm, pubmed=pubmed)
    kb = KB.load("kb")
    verdict = judge.verify(claim, client.view(), kb)
    assert verdict.result == VerdictResult.SUPPORT
    assert verdict.citation is not None
    assert verdict.citation.source == "pubmed"
    assert verdict.citation.pmid == art.pmid
    assert verdict.citation.url == art.url
    assert verdict.citation.grounded is True
    assert verdict.citation.quote == exact_quote

    # Now verify hallucinated quote against PubMed abstract is rejected
    bad_claim = Claim(
        claim_id="c-chik-bad",
        encounter_id="enc-cite-pm",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-arthralgia",
        hypothesis_id="h-chikungunya",
        proposed_relation="supports",
        proposed_by="proposer@llm",
    )
    bad_inputs = {**inputs, "claim": {**inputs["claim"], "claim_id": bad_claim.claim_id}}
    llm.register_canned_response(
        "judge",
        "citation-entailment",
        "v1",
        bad_inputs,
        {
            "entails": True,
            "quote": "Fabricated statement not in PubMed abstract.",
            "rationale": "Hallucinated.",
        },
    )
    bad_verdict = judge.verify(bad_claim, client.view(), kb)
    assert bad_verdict.result == VerdictResult.UNVERIFIABLE
    assert bad_verdict.unverifiable_reason == "no_source_found"
    assert "PubMed abstract" in bad_verdict.reason
