"""
Record live LLM responses for every demo case, so the demo can run later in replay mode
on a laptop with no LLM and no network.
Owner: Hema (Orchestrator and verification).
Docs: docs/DEMO.md section 3.

Runs each synthetic demo case the way the UI does (blank vitals, confirm every finding at
checkpoint 1) with MEDAGENTS_LLM_MODE=live and the backends from the environment. The
recorded responses are written to MEDAGENTS_LLM_RECORDS (default eval/replay/demo_records).
Synthetic vignettes only: never point this at patient data.
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--records", default="eval/replay/demo_records")
    args = parser.parse_args()

    os.environ["MEDAGENTS_LLM_MODE"] = "live"
    os.environ["MEDAGENTS_LLM_RECORDS"] = args.records

    from fastapi.testclient import TestClient

    from src.api.main import app

    client = TestClient(app)
    health = client.get("/api/health").json()
    if health["llm"].get("error"):
        print(f"LLM not usable: {health['llm']['error']}")
        return 1
    for w in health["llm"].get("warnings", []):
        print(f"warning: {w}")

    for case in client.get("/api/demo-cases").json():
        r = client.post(
            "/api/encounters",
            json={
                "context": case["context"],
                "clinical_note": case["clinical_note"],
                "lab_text": case["lab_text"],
                "vitals": {},
                "synthetic_data_confirmed": True,
            },
        ).json()
        eid = r["encounter_id"]
        items = client.get(f"/api/encounters/{eid}/checkpoint1").json()["items_to_confirm"]
        client.post(
            f"/api/encounters/{eid}/checkpoint1/submit",
            json={
                "encounter_id": eid,
                "decisions": [{"finding_id": i["finding_id"], "action": "confirm"} for i in items],
            },
        )
        screen = client.get(f"/api/encounters/{eid}/screen").json()
        top = [h["name"] for h in screen["differential"][:3]]
        print(f"{case['case_id']}: expected {case['expected_answer']!r}, top 3 {top}")

    n = len(list(Path(args.records).glob("*.json")))
    print(f"{n} recorded responses in {args.records}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
