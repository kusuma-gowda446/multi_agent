"""Knowledge Base (KB) loader and query methods.

Owner: Deepa (Knowledge and numbers).
Docs: docs/INTERFACES.md section 6 & docs/05-knowledge-base.md.
"""

import csv
import json
from pathlib import Path

import jsonschema
import yaml
from pydantic import BaseModel

from src.common.errors import SchemaValidationError
from src.common.models import Concept, Finding, LREntry, PatientContext


class MNMEntry(BaseModel):
    name: str
    disease_code: str
    alert_threshold: float
    red_flag_findings: list[str]
    rule_out_tests: list[str]


class TestEntry(BaseModel):
    test_code: str
    test_name: str
    target_disease: str
    sensitivity: float
    specificity: float
    cost_inr: float
    invasiveness: str
    turnaround_hours: float
    available_here: bool
    source: str


class PriorEntry(BaseModel):
    complaint: str
    disease_snomed: str
    disease_name: str
    age_band: str
    season: str
    region: str
    prior: float
    source: str
    version: str


class LabRange(BaseModel):
    loinc: str
    name: str
    low: float
    high: float
    unit: str
    critical_low: float | None = None
    critical_high: float | None = None


class FindingGroup(BaseModel):
    id: str
    disease_name: str
    disease_code: str
    description: str
    members: list[dict[str, str]]
    combined_lr_positive: float
    combined_lr_negative: float
    source: str
    quality: str
    version: str


class LabDerivation(BaseModel):
    """Rule that turns an interpreted lab value into clinical evidence (kb/lab_derivations.yaml)."""

    loinc: str
    concept: Concept
    present_when: list[str]
    absent_when: list[str]


class Evidence(BaseModel):
    """One piece of clinical evidence derived from a finding, as the KB sees it."""

    finding_id: str
    code: str
    display: str
    present: bool


class Link(BaseModel):
    """A KB likelihood-ratio entry matched to one finding's evidence."""

    entry: LREntry
    evidence: Evidence

    @property
    def lr(self) -> float | None:
        return self.entry.lr_positive if self.evidence.present else self.entry.lr_negative


def age_band(age: int) -> str:
    """Map an age in years to the KB prior age band."""
    if age < 18:
        return "0-17"
    if age <= 60:
        return "18-60"
    return "61+"


class KB:
    """Read-only clinical knowledge base at runtime."""

    def __init__(
        self,
        version: str,
        priors: list[PriorEntry],
        lrs: list[LREntry],
        finding_groups: dict[str, FindingGroup],
        mnm_lists: dict[str, list[MNMEntry]],
        tests_list: list[TestEntry],
        lab_ranges: dict[str, LabRange] | None = None,
        lab_derivations: list[LabDerivation] | None = None,
    ):
        self.version = version
        self._priors = priors
        self._lrs = lrs
        self._finding_groups = finding_groups
        self._mnm_lists = mnm_lists
        self._tests = tests_list
        self._lab_ranges = lab_ranges or self._default_lab_ranges()
        self._lab_derivations = lab_derivations or []

    @classmethod
    def load(cls, path: str = "kb/") -> "KB":
        """Load and validate all knowledge base tables."""
        kb_path = Path(path)
        schemas_dir = kb_path.parent / "schemas"
        lr_schema_file = schemas_dir / "likelihood-ratio.schema.json"

        lr_schema = None
        if lr_schema_file.exists():
            with open(lr_schema_file, encoding="utf-8") as f:
                lr_schema = json.load(f)

        # 1. Load Priors
        priors_file = kb_path / "priors.csv"
        priors: list[PriorEntry] = []
        if priors_file.exists():
            with open(priors_file, encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    priors.append(
                        PriorEntry(
                            complaint=row["complaint"],
                            disease_snomed=row["disease_snomed"],
                            disease_name=row["disease_name"],
                            age_band=row["age_band"],
                            season=row["season"],
                            region=row["region"],
                            prior=float(row["prior"]),
                            source=row["source"],
                            version=row["version"],
                        )
                    )

        # 2. Load Likelihood Ratios with schema validation
        lrs_file = kb_path / "likelihood_ratios.yaml"
        lrs: list[LREntry] = []
        if lrs_file.exists():
            with open(lrs_file, encoding="utf-8") as f:
                raw_lrs = yaml.safe_load(f) or []
            for item in raw_lrs:
                if lr_schema:
                    try:
                        jsonschema.validate(instance=item, schema=lr_schema)
                    except jsonschema.ValidationError as err:
                        raise SchemaValidationError(
                            f"LR entry {item.get('id')} failed schema: {err.message}"
                        ) from err
                lrs.append(LREntry.model_validate(item))

        # 3. Load Finding Groups
        groups_file = kb_path / "finding_groups.yaml"
        finding_groups: dict[str, FindingGroup] = {}
        if groups_file.exists():
            with open(groups_file, encoding="utf-8") as f:
                raw_groups = yaml.safe_load(f) or {}
            for gid, gdata in raw_groups.items():
                finding_groups[gid] = FindingGroup(
                    id=gid,
                    disease_name=gdata["disease_name"],
                    disease_code=gdata["disease_code"],
                    description=gdata.get("description", ""),
                    members=gdata.get("members", []),
                    combined_lr_positive=float(gdata["combined_lr_positive"]),
                    combined_lr_negative=float(gdata["combined_lr_negative"]),
                    source=gdata.get("source", ""),
                    quality=gdata.get("quality", "moderate"),
                    version=gdata.get("version", "kb-0.1"),
                )

        # 4. Load Must-Not-Miss lists
        mnm_dir = kb_path / "must_not_miss"
        mnm_lists: dict[str, list[MNMEntry]] = {}
        if mnm_dir.exists():
            for mnm_file in mnm_dir.glob("*.yaml"):
                with open(mnm_file, encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                complaint = data.get("complaint", mnm_file.stem)
                conditions = [MNMEntry.model_validate(c) for c in data.get("conditions", [])]
                mnm_lists[complaint] = conditions

        # 5. Load Diagnostic Tests
        tests_file = kb_path / "tests.csv"
        tests_list: list[TestEntry] = []
        if tests_file.exists():
            with open(tests_file, encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    tests_list.append(
                        TestEntry(
                            test_code=row["test_code"],
                            test_name=row["test_name"],
                            target_disease=row["target_disease"],
                            sensitivity=float(row["sensitivity"]),
                            specificity=float(row["specificity"]),
                            cost_inr=float(row["cost_inr"]),
                            invasiveness=row["invasiveness"],
                            turnaround_hours=float(row["turnaround_hours"]),
                            available_here=(
                                row["available_here"].strip().lower() in ("yes", "true", "1")
                            ),
                            source=row["source"],
                        )
                    )

        # 6. Lab value -> clinical evidence rules
        derivations: list[LabDerivation] = []
        deriv_file = kb_path / "lab_derivations.yaml"
        if deriv_file.exists():
            with open(deriv_file, encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
            derivations = [LabDerivation.model_validate(r) for r in raw.get("rules", [])]

        version = priors[0].version if priors else "kb-0.1"
        return cls(
            version=version,
            priors=priors,
            lrs=lrs,
            finding_groups=finding_groups,
            mnm_lists=mnm_lists,
            tests_list=tests_list,
            lab_derivations=derivations,
        )

    def prior(
        self,
        disease: str,
        complaint: str = "acute_fever",
        age_band: str = "18-60",
        season: str = "monsoon",
        region: str = "south_india",
    ) -> float | None:
        """Query disease prior probability matching patient context exactly."""
        value, _exact = self.prior_match(disease, complaint, age_band, season, region)
        return value

    def prior_match(
        self,
        disease: str,
        complaint: str,
        age_band: str,
        season: str,
        region: str,
    ) -> tuple[float | None, bool]:
        """Return (prior, exact_match).

        When no row matches the full context, the first row for the same disease and
        complaint is returned with exact_match=False, so the caller can warn the clinician
        that the prior comes from a different age band, season or region.
        """
        same_disease = [
            p
            for p in self._priors
            if (p.disease_name.lower() == disease.lower() or p.disease_snomed == disease)
            and p.complaint == complaint
        ]
        for p in same_disease:
            if p.age_band == age_band and p.season == season and p.region == region:
                return p.prior, True
        if same_disease:
            return same_disease[0].prior, False
        return None, False

    def evidence_for(self, finding: Finding) -> list[Evidence]:
        """Turn a finding into the clinical evidence the KB reasons about.

        - Symptoms, signs, exposures and categorical test results: the finding itself,
          when its assertion is present or absent.
        - Numeric lab values: only the concepts derived through kb/lab_derivations.yaml.
          The raw lab code is never evidence, so a normal creatinine can never count as
          "elevated creatinine".
        """
        rules = [r for r in self._lab_derivations if r.loinc == finding.code.code]
        if (
            finding.kind in ("lab", "vital")
            and finding.value is not None
            and (rules or finding.code.system == "LOINC")
        ):
            out: list[Evidence] = []
            for rule in rules:
                if finding.interpretation is None:
                    continue
                if finding.interpretation in rule.present_when:
                    present = True
                elif finding.interpretation in rule.absent_when:
                    present = False
                else:
                    continue
                out.append(
                    Evidence(
                        finding_id=finding.id,
                        code=rule.concept.code,
                        display=rule.concept.display,
                        present=present,
                    )
                )
            return out

        if finding.assertion not in ("present", "absent"):
            return []
        return [
            Evidence(
                finding_id=finding.id,
                code=finding.code.code,
                display=finding.code.display,
                present=finding.assertion == "present",
            )
        ]

    def find_link(self, disease: str, finding: Finding) -> Link | None:
        """Find the reviewed individual (non-combined) LR entry linking a finding to a disease."""
        for ev in self.evidence_for(finding):
            for entry in self._lrs:
                if entry.is_group_combined:
                    continue
                if not (
                    entry.disease.display.lower() == disease.lower()
                    or entry.disease.code == disease
                ):
                    continue
                if entry.finding.code == ev.code or entry.finding.display.lower() == (
                    ev.display.lower()
                ):
                    return Link(entry=entry, evidence=ev)
        return None

    def combined_group_entry(self, disease: str, group_id: str) -> LREntry | None:
        """Return the combined-pattern LR entry for a finding group and disease, if any."""
        for entry in self._lrs:
            if (
                entry.is_group_combined
                and entry.finding_group == group_id
                and (
                    entry.disease.display.lower() == disease.lower()
                    or entry.disease.code == disease
                )
            ):
                return entry
        return None

    def group_member_codes(self, group_id: str) -> set[str]:
        """Codes of every member of a finding group."""
        grp = self._finding_groups.get(group_id)
        if not grp:
            return set()
        return {m.get("code", "") for m in grp.members}

    def likelihood_ratios(self) -> list[LREntry]:
        """Return all reviewed likelihood ratios in KB."""
        return self._lrs

    def lr(self, disease: str, finding_or_group: str, present: bool = True) -> LREntry | None:
        """Find likelihood ratio entry for disease and finding/group."""
        for entry in self._lrs:
            disease_match = (
                entry.disease.display.lower() == disease.lower() or entry.disease.code == disease
            )
            if not disease_match:
                continue

            finding_match = (
                entry.finding.display.lower() == finding_or_group.lower()
                or entry.finding.code == finding_or_group
                or (entry.finding_group and entry.finding_group.lower() == finding_or_group.lower())
            )
            if finding_match:
                return entry
        return None

    def group_of(self, disease: str, finding_code_or_name: str) -> str | None:
        """Check if finding belongs to a correlated finding group for this disease."""
        for gid, grp in self._finding_groups.items():
            if grp.disease_name.lower() == disease.lower() or grp.disease_code == disease:
                for member in grp.members:
                    if (
                        member.get("code") == finding_code_or_name
                        or member.get("display", "").lower() == finding_code_or_name.lower()
                    ):
                        return gid
        return None

    def finding_group(self, group_id: str) -> FindingGroup | None:
        """Get finding group definition by id."""
        return self._finding_groups.get(group_id)

    def must_not_miss(self, complaint: str = "acute_fever") -> list[MNMEntry]:
        """Get list of dangerous diagnoses that must never be missed."""
        return self._mnm_lists.get(complaint, [])

    def candidates_by_prior(
        self, complaint: str, context: PatientContext, k: int = 10
    ) -> list[str]:
        """Return top candidate diagnoses ordered by prior probability."""
        matched = [
            p
            for p in self._priors
            if p.complaint == complaint
            and p.season == context.season
            and p.region == context.region
        ]
        if not matched:
            matched = [p for p in self._priors if p.complaint == complaint]
        matched.sort(key=lambda x: x.prior, reverse=True)
        names: list[str] = []
        for p in matched:
            if p.disease_name not in names:
                names.append(p.disease_name)
        return names[:k]

    def tests(self, disease: str | None = None) -> list[TestEntry]:
        """List tests, optionally filtered by target disease."""
        if disease is None:
            return self._tests
        return [t for t in self._tests if t.target_disease.lower() == disease.lower()]

    def lab_range(self, loinc: str, age: int = 30, sex: str = "male") -> LabRange | None:
        """Lookup reference and critical ranges for lab test."""
        return self._lab_ranges.get(loinc)

    @staticmethod
    def _default_lab_ranges() -> dict[str, LabRange]:
        return {
            "777-3": LabRange(
                loinc="777-3",
                name="Platelets",
                low=150.0,
                high=410.0,
                unit="10*3/uL",
                critical_low=20.0,
                critical_high=1000.0,
            ),
            "6690-2": LabRange(
                loinc="6690-2",
                name="Leukocytes (WBC)",
                low=4.0,
                high=11.0,
                unit="10*3/uL",
                critical_low=1.0,
                critical_high=30.0,
            ),
            "20570-8": LabRange(
                loinc="20570-8",
                name="Hematocrit",
                low=38.0,
                high=50.0,
                unit="%",
                critical_low=20.0,
                critical_high=60.0,
            ),
        }
