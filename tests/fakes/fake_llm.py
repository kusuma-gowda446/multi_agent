"""A fake LLM server for tests: exercises the real LLMClient code path (prompt building,
JSON parsing, schema validation, retries, audit log) without any network call.
"""

import json
from pathlib import Path

from src.common.llm import BackendConfig, LLMClient

PROPOSER_REPLY = {
    "candidates": [{"name": "Chikungunya", "rationale": "Fever with myalgia in monsoon"}],
    "claims": [],
}
DEVILS_REPLY = {"alternative_candidates": [], "claims": []}
JUDGE_REPLY = {"entails": False, "quote": "", "rationale": "Not entailed"}
DIFFERENTIAL_REPLY = {"ranked_diagnoses": ["Dengue", "Chikungunya", "Malaria"]}


class FakeLLMClient(LLMClient):
    """LLMClient whose HTTP send is replaced by fixed, schema-valid replies."""

    def __init__(self, tmp: Path, replies: dict[str, dict] | None = None):
        local = BackendConfig(
            provider="openai", model="fake-a", base_url="http://localhost:9", family="A"
        )
        judge = BackendConfig(
            provider="openai", model="fake-b", base_url="http://localhost:9", family="B"
        )
        super().__init__(
            prompts_dir=Path(__file__).resolve().parents[2] / "prompts",
            records_dir=tmp / "records",
            outbound_log_path=tmp / "outbound.jsonl",
            backends={"proposer": local, "judge": judge},
        )
        self.replies = {
            "ProposerOutput": PROPOSER_REPLY,
            "DevilsAdvocateOutput": DEVILS_REPLY,
            "CitationJudgeOutput": JUDGE_REPLY,
            "DifferentialOutput": DIFFERENTIAL_REPLY,
            **(replies or {}),
        }
        self.calls: list[str] = []

    def _send(self, cfg, system, messages):  # type: ignore[override]
        for title, reply in self.replies.items():
            if f'"title": "{title}"' in system:
                self.calls.append(title)
                return "```json\n" + json.dumps(reply) + "\n```", 120, 30
        self.calls.append("unknown")
        return "{}", 10, 2
