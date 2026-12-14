"""Unit tests for LLMClient (replay, validation, outbound request log).

Owner: Poojitha (Data path, privacy and security).
Docs: docs/team/poojitha.md Phase 2 task 1.
"""

import pytest

from src.common.clock import FixedClock
from src.common.errors import LLMInvalidOutput
from src.common.llm import LLMClient


@pytest.fixture
def temp_llm_dirs(tmp_path):
    prompts_dir = tmp_path / "prompts"
    records_dir = tmp_path / "records"
    outbound_log = tmp_path / "outbound.jsonl"
    prompts_dir.mkdir()
    records_dir.mkdir()
    return prompts_dir, records_dir, outbound_log


def test_complete_json_with_canned_response_and_schema(temp_llm_dirs):
    prompts_dir, records_dir, outbound_log = temp_llm_dirs
    clock = FixedClock("2026-11-15T00:00:00Z")
    client = LLMClient(
        prompts_dir=prompts_dir,
        records_dir=records_dir,
        outbound_log_path=outbound_log,
        clock=clock,
    )

    schema = {
        "type": "object",
        "required": ["candidate_diseases", "rationale"],
        "properties": {
            "candidate_diseases": {"type": "array", "items": {"type": "string"}},
            "rationale": {"type": "string"},
        },
    }

    inputs = {"symptoms": ["fever", "retro-orbital pain"]}
    canned_payload = {
        "candidate_diseases": ["Dengue", "Chikungunya"],
        "rationale": "High endemic probability during monsoon with retro-orbital pain",
    }

    client.register_canned_response(
        role="proposer",
        prompt_id="proposer",
        prompt_version="v1",
        inputs=inputs,
        output=canned_payload,
    )

    res = client.complete_json(
        role="proposer",
        prompt_id="proposer",
        prompt_version="v1",
        inputs=inputs,
        output_schema=schema,
    )

    assert res.output["candidate_diseases"] == ["Dengue", "Chikungunya"]
    assert res.model == "meta-llama/Llama-3.1-8B-Instruct"
    assert res.tokens_in > 0

    # Verify audit log was created
    assert outbound_log.exists()
    with open(outbound_log) as f:
        log_line = f.readline()
        assert "proposer" in log_line
        assert "trust_boundary_verified" in log_line


def test_complete_json_schema_mismatch_raises_error(temp_llm_dirs):
    prompts_dir, records_dir, outbound_log = temp_llm_dirs
    client = LLMClient(
        prompts_dir=prompts_dir,
        records_dir=records_dir,
        outbound_log_path=outbound_log,
    )

    strict_schema = {
        "type": "object",
        "required": ["mandatory_field"],
        "properties": {"mandatory_field": {"type": "integer"}},
    }

    client.register_canned_response(
        role="judge",
        prompt_id="judge",
        prompt_version="v1",
        inputs={"claim": "c-01"},
        output={"mandatory_field": "not-an-integer"},
    )

    with pytest.raises(LLMInvalidOutput):
        client.complete_json(
            role="judge",
            prompt_id="judge",
            prompt_version="v1",
            inputs={"claim": "c-01"},
            output_schema=strict_schema,
            max_retries=0,
        )


def test_from_env_auto_single_and_dual_api_keys(monkeypatch):
    for var in (
        "MEDAGENTS_LLM_MODE",
        "MEDAGENTS_ALLOW_EXTERNAL_LLM",
        "MEDAGENTS_PROPOSER_PROVIDER",
        "MEDAGENTS_JUDGE_PROVIDER",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    # auto with no keys -> None
    monkeypatch.setenv("MEDAGENTS_LLM_MODE", "auto")
    assert LLMClient.from_env() is None

    # auto with single Gemini API key + opt-in -> live client for both roles
    monkeypatch.setenv("MEDAGENTS_ALLOW_EXTERNAL_LLM", "synthetic-data-only")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    c_single = LLMClient.from_env()
    assert c_single is not None
    assert not c_single.replay_mode
    assert c_single.backends["proposer"].family == "gemini"
    assert c_single.backends["judge"].family == "gemini"

    # adding Anthropic key gives independent Family A (gemini) vs Family B (claude)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-claude-key")
    c_dual = LLMClient.from_env()
    assert c_dual is not None
    assert c_dual.backends["proposer"].family == "gemini"
    assert c_dual.backends["judge"].family == "claude"
    assert c_dual.check_configuration() == [
        "External LLM backend in use for proposer, judge: synthetic data only"
    ]

    # Groq key alone pairs GPT-OSS proposer with Qwen judge for independent families
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    c_groq = LLMClient.from_env()
    assert c_groq is not None
    assert c_groq.backends["proposer"].model == "openai/gpt-oss-20b"
    assert c_groq.backends["proposer"].family == "gpt-oss"
    assert c_groq.backends["judge"].model == "qwen/qwen3.8-27b"
    assert c_groq.backends["judge"].family == "qwen"
