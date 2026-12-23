"""PostgreSQL persistence layer for MedAgents (DDX-Prototype DB, runs, audit log, and reports).

Uses `DATABASE_URL` from environment / `.env` (default local docker-compose PostgreSQL 17).
Tables:
  - ddx_conditions   (49 DDXPlus conditions + ICD-10, severity, plain text, citations)
  - ddx_evidences    (223 DDXPlus symptoms & antecedents)
  - ddx_patients     (15 sample adult encounters; reference_eval_only kept strictly separate)
  - ddx_citations    (real verified PubMed PMIDs + substring-verified quotes)
  - analysis_runs    (every patient/clinician check + 7-step operation_trace)
  - saved_reports    (every generated Final Report HTML packet)
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime
from typing import Any

try:
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
except ImportError:  # pragma: no cover - optional in environments without psycopg
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]
    Jsonb = None  # type: ignore[assignment]

from src.ddx_db import DDXPrototypeDB, plain_condition_info

DEFAULT_DATABASE_URL = "postgresql://medagents:medagents@localhost:5432/medagents"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ddx_conditions (
    name            TEXT PRIMARY KEY,
    icd10           TEXT NOT NULL,
    severity        INTEGER NOT NULL,
    is_urgent       BOOLEAN NOT NULL,
    symptoms_json   JSONB NOT NULL,
    antecedents_json JSONB NOT NULL,
    plain_json      JSONB NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ddx_evidences (
    code                TEXT PRIMARY KEY,
    question_en         TEXT NOT NULL,
    data_type           TEXT NOT NULL,
    is_antecedent       BOOLEAN NOT NULL,
    possible_values_json JSONB NOT NULL,
    value_meaning_json  JSONB NOT NULL,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ddx_patients (
    patient_id               TEXT PRIMARY KEY,
    synthetic_name           TEXT NOT NULL,
    age                      INTEGER,
    sex                      TEXT,
    encounter_json           JSONB NOT NULL,
    symptoms_json            JSONB NOT NULL,
    labs_json                JSONB NOT NULL,
    vitals_json              JSONB NOT NULL,
    history_json             JSONB,
    meds_json                JSONB NOT NULL,
    reference_eval_only_json JSONB,
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ddx_citations (
    id              BIGSERIAL PRIMARY KEY,
    condition_name  TEXT NOT NULL REFERENCES ddx_conditions(name) ON DELETE CASCADE,
    pmid            TEXT,
    title           TEXT,
    authors         TEXT,
    journal         TEXT,
    year            TEXT,
    doi             TEXT,
    url             TEXT,
    citation        TEXT,
    quote           TEXT,
    quote_verified  BOOLEAN NOT NULL DEFAULT FALSE,
    source_type     TEXT NOT NULL,
    UNIQUE (condition_name, pmid)
);

CREATE TABLE IF NOT EXISTS analysis_runs (
    run_id               TEXT PRIMARY KEY,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    actor                TEXT NOT NULL,
    patient_id           TEXT,
    top_condition        TEXT,
    top_band             TEXT,
    present_count        INTEGER NOT NULL DEFAULT 0,
    absent_count         INTEGER NOT NULL DEFAULT 0,
    request_json         JSONB NOT NULL,
    operation_trace_json JSONB NOT NULL,
    clinician_summary    TEXT
);

CREATE TABLE IF NOT EXISTS saved_reports (
    report_id      TEXT PRIMARY KEY,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    analysis_run_id TEXT REFERENCES analysis_runs(run_id) ON DELETE SET NULL,
    patient_id     TEXT,
    audience       TEXT NOT NULL,
    clinician_name TEXT,
    facility_name  TEXT,
    patient_label  TEXT,
    follow_up_note TEXT,
    top_condition  TEXT,
    html_content   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS patient_records (
    patient_id            TEXT PRIMARY KEY,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    display_label         TEXT NOT NULL,
    age                   INTEGER,
    sex                   TEXT,
    temperature_c         DOUBLE PRECISION,
    vitals_json           JSONB NOT NULL DEFAULT '{}'::jsonb,
    free_text             TEXT NOT NULL DEFAULT '',
    evidence_answers_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    top_condition         TEXT,
    top_band              TEXT,
    source_actor          TEXT NOT NULL DEFAULT 'patient'
);

CREATE INDEX IF NOT EXISTS idx_analysis_runs_created ON analysis_runs (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_saved_reports_created ON saved_reports (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_patient_records_updated ON patient_records (updated_at DESC);
"""


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class PostgresStore:
    """Thin, synchronous PostgreSQL repository with graceful availability checks."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL
        self._schema_ready = False

    def _connect(self):
        if psycopg is None:
            raise RuntimeError("psycopg is not installed")
        return psycopg.connect(self.database_url, connect_timeout=3, row_factory=dict_row)

    def ping(self) -> dict[str, Any]:
        if psycopg is None:
            return {"connected": False, "error": "psycopg not installed"}
        try:
            with self._connect() as conn:
                ver = conn.execute("SELECT version() AS v").fetchone()["v"]
                return {"connected": True, "version": ver.split(",")[0]}
        except Exception as exc:  # pragma: no cover - depends on external PG
            return {"connected": False, "error": str(exc)}

    def ensure_schema(self) -> bool:
        if psycopg is None:
            return False
        try:
            with self._connect() as conn:
                conn.execute(SCHEMA_SQL)
                conn.commit()
            self._schema_ready = True
            return True
        except Exception:
            return False

    def seed_ddx_database(self, db: DDXPrototypeDB) -> dict[str, int]:
        """Idempotently seed all 49 conditions, 223 evidences, 15 patients, and PubMed PMIDs."""
        if not self._schema_ready and not self.ensure_schema():
            raise RuntimeError("PostgreSQL is not reachable")

        db.citations.reload()
        cond_n = ev_n = pt_n = cit_n = 0
        with self._connect() as conn:
            with conn.cursor() as cur:
                for name, c in db.conditions.items():
                    sev = int(c.get("severity", 5))
                    cur.execute(
                        """
                        INSERT INTO ddx_conditions
                            (name, icd10, severity, is_urgent, symptoms_json, antecedents_json, plain_json, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                        ON CONFLICT (name) DO UPDATE SET
                            icd10 = EXCLUDED.icd10,
                            severity = EXCLUDED.severity,
                            is_urgent = EXCLUDED.is_urgent,
                            symptoms_json = EXCLUDED.symptoms_json,
                            antecedents_json = EXCLUDED.antecedents_json,
                            plain_json = EXCLUDED.plain_json,
                            updated_at = NOW()
                        """,
                        (
                            name,
                            c.get("icd10-id", ""),
                            sev,
                            sev <= 2,
                            Jsonb(sorted((c.get("symptoms") or {}).keys())),
                            Jsonb(sorted((c.get("antecedents") or {}).keys())),
                            Jsonb(plain_condition_info(name)),
                        ),
                    )
                    cond_n += 1

                    # Seed verified PubMed citations for this condition
                    for ci in db.citations.citations_for(name, c.get("icd10-id", "")):
                        if not ci.get("pmid"):
                            continue
                        cur.execute(
                            """
                            INSERT INTO ddx_citations
                                (condition_name, pmid, title, authors, journal, year, doi, url,
                                 citation, quote, quote_verified, source_type)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (condition_name, pmid) DO UPDATE SET
                                title = EXCLUDED.title,
                                quote = EXCLUDED.quote,
                                quote_verified = EXCLUDED.quote_verified,
                                source_type = EXCLUDED.source_type
                            """,
                            (
                                name,
                                str(ci["pmid"]),
                                ci.get("title"),
                                ci.get("authors"),
                                ci.get("journal"),
                                str(ci.get("year") or ""),
                                ci.get("doi"),
                                ci.get("url"),
                                ci.get("citation"),
                                ci.get("quote"),
                                bool(ci.get("quote_verified")),
                                ci.get("tier") or "PUBMED_VERIFIED",
                            ),
                        )
                        cit_n += 1

                for code, ev in db.evidences.items():
                    cur.execute(
                        """
                        INSERT INTO ddx_evidences
                            (code, question_en, data_type, is_antecedent, possible_values_json,
                             value_meaning_json, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, NOW())
                        ON CONFLICT (code) DO UPDATE SET
                            question_en = EXCLUDED.question_en,
                            data_type = EXCLUDED.data_type,
                            is_antecedent = EXCLUDED.is_antecedent,
                            possible_values_json = EXCLUDED.possible_values_json,
                            value_meaning_json = EXCLUDED.value_meaning_json,
                            updated_at = NOW()
                        """,
                        (
                            code,
                            ev.get("question_en", ""),
                            ev.get("data_type", "B"),
                            bool(ev.get("is_antecedent")),
                            Jsonb(ev.get("possible-values") or []),
                            Jsonb(ev.get("value_meaning") or {}),
                        ),
                    )
                    ev_n += 1

                for pid, p in db.patients.items():
                    cur.execute(
                        """
                        INSERT INTO ddx_patients
                            (patient_id, synthetic_name, age, sex, encounter_json, symptoms_json,
                             labs_json, vitals_json, history_json, meds_json,
                             reference_eval_only_json, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                        ON CONFLICT (patient_id) DO UPDATE SET
                            synthetic_name = EXCLUDED.synthetic_name,
                            age = EXCLUDED.age,
                            sex = EXCLUDED.sex,
                            encounter_json = EXCLUDED.encounter_json,
                            symptoms_json = EXCLUDED.symptoms_json,
                            labs_json = EXCLUDED.labs_json,
                            vitals_json = EXCLUDED.vitals_json,
                            history_json = EXCLUDED.history_json,
                            meds_json = EXCLUDED.meds_json,
                            reference_eval_only_json = EXCLUDED.reference_eval_only_json,
                            updated_at = NOW()
                        """,
                        (
                            pid,
                            p.get("synthetic_name", pid),
                            int(p.get("age_years", 0) or 0),
                            p.get("sex"),
                            Jsonb(db.encounters.get(pid, {})),
                            Jsonb(db.symptoms_by_patient.get(pid, [])),
                            Jsonb(db.labs_by_patient.get(pid, [])),
                            Jsonb(db.vitals_by_patient.get(pid, {})),
                            Jsonb(db.history_by_patient.get(pid))
                            if pid in db.history_by_patient
                            else None,
                            Jsonb(db.meds_by_patient.get(pid, [])),
                            Jsonb(db.reference_dx.get(pid)) if pid in db.reference_dx else None,
                        ),
                    )
                    pt_n += 1
            conn.commit()
        return {
            "conditions": cond_n,
            "evidences": ev_n,
            "patients": pt_n,
            "citations": cit_n,
        }

    def table_counts(self) -> dict[str, int]:
        if not self._schema_ready and not self.ensure_schema():
            return {}
        out: dict[str, int] = {}
        try:
            with self._connect() as conn:
                for tbl in (
                    "ddx_conditions",
                    "ddx_evidences",
                    "ddx_patients",
                    "ddx_citations",
                    "patient_records",
                    "analysis_runs",
                    "saved_reports",
                ):
                    row = conn.execute(f"SELECT COUNT(*) AS n FROM {tbl}").fetchone()
                    out[tbl] = int(row["n"])
        except Exception:
            return {}
        return out

    def record_analysis_run(
        self,
        *,
        request_payload: dict[str, Any],
        analysis: dict[str, Any],
    ) -> str | None:
        """Persist one patient/clinician analysis run and its 7-step operation trace."""
        if not self._schema_ready and not self.ensure_schema():
            return None
        cv = analysis["clinician_view"]
        top = cv["differential"][0] if cv["differential"] else None
        run_id = f"run-{uuid.uuid4().hex[:12]}"
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO analysis_runs
                        (run_id, actor, patient_id, top_condition, top_band, present_count,
                         absent_count, request_json, operation_trace_json, clinician_summary)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        run_id,
                        cv.get("actor") or request_payload.get("actor") or "clinician",
                        cv["patient"].get("patient_id"),
                        top["name"] if top else None,
                        top["band"] if top else None,
                        int(cv.get("present_count", 0)),
                        int(cv.get("absent_count", 0)),
                        Jsonb(request_payload),
                        Jsonb(cv.get("operation_trace") or []),
                        top.get("practical_reason") if top else None,
                    ),
                )
                conn.commit()
            return run_id
        except Exception:
            return None

    def list_analysis_runs(self, limit: int = 30) -> list[dict[str, Any]]:
        if not self._schema_ready and not self.ensure_schema():
            return []
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT run_id, created_at, actor, patient_id, top_condition, top_band,
                           present_count, absent_count, clinician_summary, operation_trace_json
                    FROM analysis_runs
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    (max(1, min(limit, 200)),),
                ).fetchall()
            return [
                {
                    **r,
                    "created_at": r["created_at"].isoformat()
                    if r.get("created_at")
                    else _now_iso(),
                }
                for r in rows
            ]
        except Exception:
            return []

    def save_report(
        self,
        *,
        audience: str,
        clinician_name: str,
        facility_name: str,
        patient_label: str,
        follow_up_note: str,
        patient_id: str | None,
        top_condition: str | None,
        html_content: str,
        analysis_run_id: str | None = None,
    ) -> str | None:
        if not self._schema_ready and not self.ensure_schema():
            return None
        report_id = f"rpt-{uuid.uuid4().hex[:12]}"
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO saved_reports
                        (report_id, analysis_run_id, patient_id, audience, clinician_name,
                         facility_name, patient_label, follow_up_note, top_condition, html_content)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        report_id,
                        analysis_run_id,
                        patient_id,
                        audience,
                        clinician_name,
                        facility_name,
                        patient_label,
                        follow_up_note,
                        top_condition,
                        html_content,
                    ),
                )
                conn.commit()
            return report_id
        except Exception:
            return None

    def list_reports(self, limit: int = 30) -> list[dict[str, Any]]:
        if not self._schema_ready and not self.ensure_schema():
            return []
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT report_id, created_at, patient_id, audience, clinician_name,
                           facility_name, patient_label, top_condition
                    FROM saved_reports
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    (max(1, min(limit, 200)),),
                ).fetchall()
            return [
                {
                    **r,
                    "created_at": r["created_at"].isoformat()
                    if r.get("created_at")
                    else _now_iso(),
                }
                for r in rows
            ]
        except Exception:
            return []

    def upsert_patient_record(
        self,
        *,
        patient_id: str | None,
        display_label: str,
        age: int | None,
        sex: str | None,
        vitals: dict[str, Any],
        free_text: str,
        evidence_answers: dict[str, Any],
        top_condition: str | None,
        top_band: str | None,
        source_actor: str = "patient",
    ) -> str | None:
        """Create or update a patient submission permanently in PostgreSQL."""
        if not self._schema_ready and not self.ensure_schema():
            return None
        pid = (
            patient_id
            if (patient_id and patient_id.startswith("PAT-"))
            else f"PAT-{uuid.uuid4().hex[:8].upper()}"
        )
        label = (display_label or "").strip() or "Patient Check-In"
        temp = vitals.get("temperature_c")
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO patient_records
                        (patient_id, display_label, age, sex, temperature_c, vitals_json,
                         free_text, evidence_answers_json, top_condition, top_band, source_actor,
                         updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                    ON CONFLICT (patient_id) DO UPDATE SET
                        display_label = EXCLUDED.display_label,
                        age = EXCLUDED.age,
                        sex = EXCLUDED.sex,
                        temperature_c = EXCLUDED.temperature_c,
                        vitals_json = EXCLUDED.vitals_json,
                        free_text = EXCLUDED.free_text,
                        evidence_answers_json = EXCLUDED.evidence_answers_json,
                        top_condition = EXCLUDED.top_condition,
                        top_band = EXCLUDED.top_band,
                        source_actor = EXCLUDED.source_actor,
                        updated_at = NOW()
                    """,
                    (
                        pid,
                        label,
                        age,
                        sex,
                        float(temp) if temp is not None else None,
                        Jsonb(vitals or {}),
                        free_text or "",
                        Jsonb(evidence_answers or {}),
                        top_condition,
                        top_band,
                        source_actor,
                    ),
                )
                conn.commit()
            return pid
        except Exception:
            return None

    def list_patient_records(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self._schema_ready and not self.ensure_schema():
            return []
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT patient_id, created_at, updated_at, display_label, age, sex,
                           temperature_c, vitals_json, free_text, evidence_answers_json,
                           top_condition, top_band, source_actor
                    FROM patient_records
                    ORDER BY updated_at DESC
                    LIMIT %s
                    """,
                    (max(1, min(limit, 200)),),
                ).fetchall()
            return [
                {
                    **r,
                    "created_at": r["created_at"].isoformat()
                    if r.get("created_at")
                    else _now_iso(),
                    "updated_at": r["updated_at"].isoformat()
                    if r.get("updated_at")
                    else _now_iso(),
                }
                for r in rows
            ]
        except Exception:
            return []

    def get_patient_record(self, patient_id: str) -> dict[str, Any] | None:
        if not self._schema_ready and not self.ensure_schema():
            return None
        try:
            with self._connect() as conn:
                row = conn.execute(
                    """
                    SELECT patient_id, created_at, updated_at, display_label, age, sex,
                           temperature_c, vitals_json, free_text, evidence_answers_json,
                           top_condition, top_band, source_actor
                    FROM patient_records
                    WHERE patient_id = %s
                    """,
                    (patient_id,),
                ).fetchone()
            if not row:
                return None
            return {
                **row,
                "created_at": row["created_at"].isoformat()
                if row.get("created_at")
                else _now_iso(),
                "updated_at": row["updated_at"].isoformat()
                if row.get("updated_at")
                else _now_iso(),
            }
        except Exception:
            return None

    def get_report_html(self, report_id: str) -> str | None:
        if not self._schema_ready and not self.ensure_schema():
            return None
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT html_content FROM saved_reports WHERE report_id = %s",
                    (report_id,),
                ).fetchone()
            return str(row["html_content"]) if row else None
        except Exception:
            return None


def seed_cli() -> None:
    db = DDXPrototypeDB()
    store = PostgresStore()
    counts = store.seed_ddx_database(db)
    print(json.dumps({"seeded": counts, "tables": store.table_counts()}, indent=2))


if __name__ == "__main__":
    seed_cli()
