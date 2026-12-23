"""Independent PubMed-grounded disease profile and post-hoc patient report overlay.

Owner: Deepa (Knowledge and numbers) & Kusuma (Control, screen and measurement).

Design rule:
  1. `independent_disease_evidence()` accepts ONLY the predicted disease name, KB, and PubMedClient.
     It has NO access to patient findings, ensuring the literature evidence and full list of
     possible disease symptoms/signs/labs are completely independent of the patient's report.
  2. `overlay_patient_report()` runs AFTER step 1 to mark which independent disease features
     were already mentioned by the patient / given in the report, denied/normal, or unmentioned.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import LLMClient
from src.common.models import Finding
from src.common.span import span_check
from src.reasoning.kb import KB
from src.reasoning.pubmed import PubMedClient

logger = logging.getLogger("medagents.disease_profile")

DISEASE_PROFILE_OUTPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "DiseaseEvidenceOutput",
    "type": "object",
    "required": ["features"],
    "additionalProperties": False,
    "properties": {
        "features": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "category", "pmid", "quote"],
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string"},
                    "category": {
                        "type": "string",
                        "enum": ["symptom", "sign", "lab", "exposure"],
                    },
                    "pmid": {"type": "string"},
                    "quote": {"type": "string"},
                },
            },
        }
    },
}

PATIENT_OVERLAY_OUTPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "PatientOverlayOutput",
    "type": "object",
    "required": ["matches"],
    "additionalProperties": False,
    "properties": {
        "matches": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "patient_status", "patient_evidence"],
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string"},
                    "patient_status": {
                        "type": "string",
                        "enum": ["mentioned_in_report", "denied_or_normal", "not_mentioned"],
                    },
                    "patient_evidence": {"type": ["string", "null"]},
                },
            },
        }
    },
}


class DiseaseFeature(BaseModel):
    """One clinical symptom, sign, lab, or exposure known for a predicted disease."""

    name: str
    category: Literal["symptom", "sign", "lab", "exposure", "red_flag", "test"]
    evidence_source: Literal["pubmed", "kb+pubmed", "kb_mnm"]
    pmid: str | None = None
    pubmed_url: str | None = None
    citation: str | None = None
    doi: str | None = None
    title: str | None = None
    quote: str | None = None
    grounded: bool = False
    kb_entry: str | None = None
    # Post-hoc patient overlay fields (populated only by overlay_patient_report)
    patient_status: Literal["mentioned_in_report", "denied_or_normal", "not_mentioned"] = (
        "not_mentioned"
    )
    patient_evidence: str | None = None


class IndependentDiseaseProfile(BaseModel):
    """Independent PubMed literature profile and possible features for one predicted disease."""

    disease_name: str
    sources: list[dict[str, Any]] = Field(default_factory=list)
    features: list[DiseaseFeature] = Field(default_factory=list)
    mentioned_count: int = 0
    denied_count: int = 0
    not_mentioned_count: int = 0


# Canonical clinical manifestation lexicon matched verbatim against PubMed abstract sentences.
# Tuple: (canonical_name, category, abstract_regex_patterns, patient_match_aliases)
_CLINICAL_LEXICON: list[
    tuple[str, Literal["symptom", "sign", "lab", "exposure"], list[str], list[str]]
] = [
    ("Fever", "symptom", [r"\bfever\b", r"\bfebrile\b"], ["fever", "pyrexia", "temperature"]),
    ("Headache", "symptom", [r"\bheadache\b"], ["headache"]),
    (
        "Retro-orbital pain",
        "symptom",
        [r"\bretro[- ]orbital pain\b"],
        ["retro-orbital pain", "retroorbital pain", "eye pain"],
    ),
    ("Myalgia", "symptom", [r"\bmyalgia\b", r"\bmuscle pain\b"], ["myalgia", "muscle ache"]),
    (
        "Arthralgia",
        "symptom",
        [r"\barthralgia\b", r"\bjoint pain\b"],
        ["arthralgia", "joint pain"],
    ),
    ("Malaise / fatigue", "symptom", [r"\bmalaise\b", r"\bfatigue\b"], ["malaise", "fatigue"]),
    ("Chills", "symptom", [r"\bchills\b"], ["chills", "rigors"]),
    ("Rash", "sign", [r"\brash\b", r"\bskin flush\b"], ["rash", "maculopapular rash"]),
    ("Petechiae", "sign", [r"\bpetechiae\b"], ["petechiae", "petechial rash"]),
    (
        "Mucosal bleeding",
        "sign",
        [
            r"\bmucosal bleeding\b",
            r"\bbleeding\b",
            r"\bhemorrhag",
            r"\bhematemesis\b",
            r"\bmelena\b",
        ],
        ["mucosal bleeding", "bleeding", "epistaxis", "gum bleeding", "hematemesis", "melena"],
    ),
    (
        "Nausea / vomiting",
        "symptom",
        [r"\bnausea\b", r"\bvomiting\b"],
        ["nausea", "vomiting", "persistent vomiting"],
    ),
    (
        "Abdominal pain",
        "symptom",
        [r"\babdominal pain\b", r"\babdominal discomfort\b"],
        ["abdominal pain", "abdominal tenderness", "epigastric pain"],
    ),
    ("Diarrhea", "symptom", [r"\bdiarrh(?:ea|oea)\b"], ["diarrhea", "loose stools"]),
    (
        "Jaundice",
        "sign",
        [r"\bjaundice\b", r"\bscleral icterus\b", r"\bhyperbilirubinemia\b"],
        ["jaundice", "icterus", "hyperbilirubinemia", "elevated bilirubin"],
    ),
    (
        "Conjunctival suffusion",
        "sign",
        [r"\bconjunctival suffusion\b"],
        ["conjunctival suffusion", "red eyes"],
    ),
    ("Eschar", "sign", [r"\beschar\b"], ["eschar"]),
    ("Lymphadenopathy", "sign", [r"\blymphadenopathy\b"], ["lymphadenopathy"]),
    ("Hepatomegaly", "sign", [r"\bhepatomegaly\b"], ["hepatomegaly"]),
    ("Splenomegaly", "sign", [r"\bsplenomegaly\b"], ["splenomegaly"]),
    ("Dysuria", "symptom", [r"\bdysuria\b"], ["dysuria", "burning micturition"]),
    (
        "Urinary frequency",
        "symptom",
        [r"\burinary frequency\b", r"\bfrequency of micturition\b"],
        ["urinary frequency", "frequency"],
    ),
    ("Flank pain", "symptom", [r"\bflank pain\b"], ["flank pain", "loin pain"]),
    (
        "Costovertebral angle tenderness",
        "sign",
        [r"\bcostovertebral angle tenderness\b", r"\bback pain\b"],
        ["costovertebral angle tenderness", "cva tenderness", "back pain"],
    ),
    ("Hematuria", "sign", [r"\bhematuria\b|\bhaematuria\b"], ["hematuria", "blood in urine"]),
    (
        "Altered sensorium",
        "sign",
        [
            r"\baltered (?:sensorium|mental status|consciousness|mentation)\b",
            r"\bcoma\b",
            r"\bconfusion\b",
            r"\bencephalopathy\b",
        ],
        ["altered sensorium", "confusion", "coma", "lethargy", "drowsiness"],
    ),
    ("Neck stiffness", "sign", [r"\bneck stiffness\b", r"\bnuchal rigidity\b"], ["neck stiffness"]),
    ("Seizures", "sign", [r"\bseizures?\b", r"\bconvulsions?\b"], ["seizure", "convulsion"]),
    ("Hypotension / shock", "sign", [r"\bhypotension\b", r"\bshock\b"], ["hypotension", "shock"]),
    (
        "Tachypnea / respiratory distress",
        "sign",
        [r"\btachypnea\b", r"\bbreathlessness\b", r"\brespiratory failure\b", r"\bards\b"],
        ["tachypnea", "breathlessness", "shortness of breath", "high respiratory rate"],
    ),
    (
        "Pulmonary edema / hemorrhage",
        "sign",
        [
            r"\bpulmonary edema\b",
            r"\bpulmonary h(?:a)?emorrhage\b",
            r"\bhaemoptysis\b",
            r"\bhemoptysis\b",
        ],
        ["pulmonary edema", "hemoptysis"],
    ),
    ("Oliguria", "sign", [r"\boliguria\b", r"\banuria\b"], ["oliguria", "decreased urine"]),
    (
        "Thrombocytopenia",
        "lab",
        [r"\bthrombocytopeni[ac]\b", r"\bplatelet count\b"],
        ["thrombocytopenia", "low platelets", "platelets"],
    ),
    (
        "Leukopenia",
        "lab",
        [r"\bleukopeni[ac]\b", r"\bleucopeni[ac]\b", r"\bwhite blood cell count\b"],
        ["leukopenia", "low wbc", "leukocytes"],
    ),
    (
        "Leukocytosis",
        "lab",
        [r"\bleukocytosis\b", r"\belevated leukocyte count\b"],
        ["leukocytosis", "high wbc"],
    ),
    (
        "Severe anemia",
        "lab",
        [r"\bsevere an(?:a)?emia\b", r"\bhemolytic anemia\b", r"\banemia\b"],
        ["severe anemia", "anemia", "low hemoglobin"],
    ),
    (
        "Elevated creatinine / AKI",
        "lab",
        [
            r"\bacute kidney injury\b",
            r"\brenal (?:failure|dysfunction|impairment)\b",
            r"\bcreatinine\b",
        ],
        ["elevated creatinine", "creatinine", "acute kidney injury"],
    ),
    (
        "Elevated liver transaminases",
        "lab",
        [
            r"\belevated (?:liver )?(?:transaminases|enzymes)\b",
            r"\bhepatic dysfunction\b",
            r"\bliver injury\b",
        ],
        ["elevated ast", "elevated alt", "elevated transaminases", "transaminitis"],
    ),
    (
        "Agricultural / flood water exposure",
        "exposure",
        [
            r"\bagricultural\b",
            r"\bpaddy\b",
            r"\bflood water\b",
            r"\bfarmer\b",
            r"\brodent-infected\b",
        ],
        ["paddy field work", "agricultural work", "flood water", "wet fields"],
    ),
]


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()]


def _clause_for_target(sentence: str, disease_name: str) -> str:
    """In comparative sentences ('X for other illnesses, whereas Y for dengue'), isolate the target."""
    low = sentence.lower()
    target_tok = disease_name.lower().split("/")[0].strip().split()[0]
    if "other febrile" in low and "whereas" in low:
        parts = re.split(r"\bwhereas\b", sentence, maxsplit=1, flags=re.IGNORECASE)
        if len(parts) == 2 and target_tok in parts[1].lower():
            return parts[1]
    # Skip sentences explicitly attributing features to a different comparator group/disease
    if "characteristic of scrub typhus" in low and "scrub" not in disease_name.lower():
        return ""
    if "resemble other tropical infections" in low:
        return ""
    return sentence


def independent_disease_evidence(
    disease_name: str,
    kb: KB,
    pubmed: PubMedClient,
    max_articles: int = 3,
    llm: LLMClient | None = None,
) -> IndependentDiseaseProfile:
    """Build PubMed-grounded clinical evidence for `disease_name` alone (zero patient input)."""
    articles = pubmed.search_disease_profile(disease_name, max_results=max_articles)
    seen_pmids = {a.pmid for a in articles}

    # Include PubMed articles already linked to this disease in KB LRs (still disease-only!)
    disease_low = disease_name.lower()
    kb_entries_for_disease = [
        e
        for e in kb.likelihood_ratios()
        if e.disease.display.lower() == disease_low
        or disease_low in e.disease.display.lower()
        or e.disease.display.lower() in disease_low
    ]
    for entry in kb_entries_for_disease:
        if entry.source.pmid and entry.source.pmid not in seen_pmids:
            art = pubmed.get_article(entry.source.pmid)
            if art is not None and art.abstract:
                articles.append(art)
                seen_pmids.add(art.pmid)

    sources = [
        {
            "pmid": a.pmid,
            "pubmed_url": a.url,
            "citation": a.citation_short,
            "doi": a.doi,
            "title": a.title,
            "quote": pubmed.best_grounded_sentence(a, [disease_name, "symptom", "clinical"]),
            "grounded": bool(a.abstract),
        }
        for a in articles
    ]

    features_by_key: dict[str, DiseaseFeature] = {}

    # 1. KB-curated features for this disease (independent of patient findings)
    for entry in kb_entries_for_disease:
        if entry.is_group_combined:
            continue
        fname = entry.finding.display
        key = fname.lower()
        src = entry.source
        features_by_key[key] = DiseaseFeature(
            name=fname,
            category="lab"
            if entry.finding.system == "LOINC" or "derived:" in entry.finding.code
            else "symptom",
            evidence_source="kb+pubmed" if src.pmid else "pubmed",
            pmid=src.pmid,
            pubmed_url=src.pubmed_url,
            citation=src.citation,
            doi=src.doi,
            title=src.title,
            quote=src.abstract_quote,
            grounded=bool(src.pmid and src.abstract_quote),
            kb_entry=entry.id,
        )

    # 2. Independent PubMed abstract features: LLM-first (with verbatim span_check), else lexicon fallback
    used_llm = False
    articles_by_pmid = {a.pmid: a for a in articles if a.abstract}
    if llm is not None and articles_by_pmid:
        try:
            llm_res = llm.complete_json(
                role="proposer",
                prompt_id="disease-evidence",
                prompt_version="v1",
                inputs={
                    "disease_name": disease_name,
                    "articles": [
                        {"pmid": a.pmid, "title": a.title, "abstract": a.abstract}
                        for a in list(articles_by_pmid.values())[:4]
                    ],
                },
                output_schema=DISEASE_PROFILE_OUTPUT_SCHEMA,
                max_retries=1,
            )
            used_llm = True
            for item in llm_res.output.get("features", []):
                cname = item["name"].strip()
                pmid = str(item["pmid"]).strip()
                quote = item["quote"].strip()
                art = articles_by_pmid.get(pmid)
                if not art or span_check(art.abstract, quote) is None:
                    continue
                key = cname.lower()
                if key not in features_by_key:
                    cname_aliases = _aliases_for(cname)
                    syn_key = next(
                        (
                            k
                            for k in features_by_key
                            if k in cname_aliases or cname.lower() in _aliases_for(k)
                        ),
                        None,
                    )
                    if syn_key is not None:
                        key = syn_key
                if key in features_by_key:
                    existing = features_by_key[key]
                    if not existing.quote:
                        existing.quote = quote
                        existing.pmid = art.pmid
                        existing.pubmed_url = art.url
                        existing.citation = art.citation_short
                        existing.doi = art.doi
                        existing.title = art.title
                        existing.grounded = True
                    continue
                features_by_key[key] = DiseaseFeature(
                    name=cname,
                    category=item["category"],
                    evidence_source="pubmed",
                    pmid=art.pmid,
                    pubmed_url=art.url,
                    citation=art.citation_short,
                    doi=art.doi,
                    title=art.title,
                    quote=quote,
                    grounded=True,
                )
        except (LLMUnavailable, LLMInvalidOutput) as exc:
            logger.warning("LLM disease evidence extraction failed for %s: %s", disease_name, exc)

    if not used_llm:
        for art in articles:
            if not art.abstract:
                continue
            for sent in _sentences(art.abstract):
                if span_check(art.abstract, sent) is None:
                    continue
                scannable = _clause_for_target(sent, disease_name)
                if not scannable:
                    continue
                for cname, cat, patterns, _aliases in _CLINICAL_LEXICON:
                    if any(re.search(pat, scannable, flags=re.IGNORECASE) for pat in patterns):
                        key = cname.lower()
                        # Avoid duplicate entry when KB already tracks a synonymous label
                        if key not in features_by_key:
                            cname_aliases = _aliases_for(cname)
                            syn_key = next(
                                (
                                    k
                                    for k in features_by_key
                                    if k in cname_aliases or cname.lower() in _aliases_for(k)
                                ),
                                None,
                            )
                            if syn_key is not None:
                                key = syn_key
                        if key in features_by_key:
                            existing = features_by_key[key]
                            if not existing.quote:
                                existing.quote = sent
                                existing.pmid = art.pmid
                                existing.pubmed_url = art.url
                                existing.citation = art.citation_short
                                existing.doi = art.doi
                                existing.title = art.title
                                existing.grounded = True
                            continue
                        features_by_key[key] = DiseaseFeature(
                            name=cname,
                            category=cat,
                            evidence_source="pubmed",
                            pmid=art.pmid,
                            pubmed_url=art.url,
                            citation=art.citation_short,
                            doi=art.doi,
                            title=art.title,
                            quote=sent,
                            grounded=True,
                        )

    # 3. Must-not-miss red-flag features for this disease (still disease-only)
    for mnm in kb.must_not_miss("acute_fever"):
        if mnm.name.lower() == disease_low or disease_low in mnm.name.lower():
            for rf in mnm.red_flag_findings:
                key = rf.lower()
                if key not in features_by_key:
                    lead_art = articles[0] if articles else None
                    features_by_key[key] = DiseaseFeature(
                        name=rf,
                        category="red_flag",
                        evidence_source="kb_mnm",
                        pmid=lead_art.pmid if lead_art else None,
                        pubmed_url=lead_art.url if lead_art else None,
                        citation=lead_art.citation_short if lead_art else "KB must-not-miss list",
                        doi=lead_art.doi if lead_art else None,
                        title=lead_art.title if lead_art else None,
                        quote=None,
                        grounded=False,
                    )

    return IndependentDiseaseProfile(
        disease_name=disease_name,
        sources=sources,
        features=list(features_by_key.values()),
    )


def _describe_patient_finding(f: Finding) -> str:
    src = f.provenance.source_type.replace("_", " ")
    if f.value is not None:
        unit = f" {f.unit}" if f.unit else ""
        interp = f" ({f.interpretation})" if f.interpretation else ""
        return f"{src}: {f.code.display} = {f.value}{unit}{interp}"
    if f.provenance.quote:
        return f'{src} ({f.assertion}): "{f.provenance.quote}"'
    return f"{src}: {f.code.display} ({f.assertion})"


def _aliases_for(feature_name: str) -> set[str]:
    low = feature_name.lower()
    aliases = {low}
    for part in re.split(r"\s*/\s*", low):
        if part.strip():
            aliases.add(part.strip())
    for cname, _cat, _pats, lex_aliases in _CLINICAL_LEXICON:
        if cname.lower() == low:
            aliases.update(a.lower() for a in lex_aliases)
            break
    return aliases


def overlay_patient_report(
    profile: IndependentDiseaseProfile,
    findings: list[Finding],
    kb: KB,
    llm: LLMClient | None = None,
) -> IndependentDiseaseProfile:
    """Post-hoc overlay: mark which independent disease features appear in the patient report."""
    active_findings = [f for f in findings if f.confirmation.status != "rejected"]

    llm_matches: dict[str, tuple[str, str | None]] = {}
    if llm is not None and profile.features:
        try:
            res = llm.complete_json(
                role="judge",
                prompt_id="patient-overlay",
                prompt_version="v1",
                inputs={
                    "disease_name": profile.disease_name,
                    "features": [f.name for f in profile.features],
                    "patient_findings": [
                        {
                            "display": f.code.display,
                            "assertion": f.assertion,
                            "value": f.value,
                            "unit": f.unit,
                            "interpretation": f.interpretation,
                            "source": f.provenance.source_type,
                            "quote": f.provenance.quote,
                        }
                        for f in active_findings
                    ],
                },
                output_schema=PATIENT_OVERLAY_OUTPUT_SCHEMA,
                max_retries=1,
            )
            for m in res.output.get("matches", []):
                llm_matches[m["name"].strip().lower()] = (
                    m["patient_status"],
                    m.get("patient_evidence"),
                )
        except (LLMUnavailable, LLMInvalidOutput) as exc:
            logger.warning("LLM patient overlay failed for %s: %s", profile.disease_name, exc)

    # Build deterministic lookup of patient concepts/evidence for fallback or llm=None
    patient_signals: list[tuple[set[str], bool, str]] = []
    for f in active_findings:
        desc = _describe_patient_finding(f)
        names = {f.code.display.lower()}
        if f.original_text:
            names.add(f.original_text.lower())

        # Include KB-derived evidence (e.g. Platelets 85 low -> Thrombocytopenia present)
        for ev in kb.evidence_for(f):
            ev_names = {ev.display.lower()}
            patient_signals.append((ev_names, ev.present, desc))

        # Vital-sign threshold checks
        if f.code.code == "8310-5" and isinstance(f.value, int | float):
            if f.value >= 38.0:
                names.add("fever")
            patient_signals.append((names, f.value >= 38.0, desc))
            continue

        if f.kind == "lab" and f.interpretation in (
            "low",
            "high",
            "critical_low",
            "critical_high",
            "abnormal",
        ):
            patient_signals.append((names, True, desc))
        elif f.kind == "lab" and f.interpretation == "normal":
            patient_signals.append((names, False, desc))
        elif f.assertion == "present":
            patient_signals.append((names, True, desc))
        elif f.assertion == "absent":
            patient_signals.append((names, False, desc))

    annotated: list[DiseaseFeature] = []
    mentioned = 0
    denied = 0
    not_mentioned = 0

    for feat in profile.features:
        f_copy = feat.model_copy()
        llm_hit = llm_matches.get(feat.name.lower())
        if llm_hit is not None:
            status, ev_text = llm_hit
            f_copy.patient_status = status  # type: ignore[assignment]
            f_copy.patient_evidence = ev_text or (
                "Not mentioned by patient or in report" if status == "not_mentioned" else None
            )
            if status == "mentioned_in_report":
                mentioned += 1
            elif status == "denied_or_normal":
                denied += 1
            else:
                not_mentioned += 1
            annotated.append(f_copy)
            continue

        aliases = _aliases_for(feat.name)
        matched_present: str | None = None
        matched_absent: str | None = None

        for sig_names, is_pos, desc in patient_signals:
            hit = any(
                alias == sn or (len(alias) >= 4 and (alias in sn or sn in alias))
                for alias in aliases
                for sn in sig_names
            )
            if hit:
                if is_pos:
                    matched_present = desc
                    break
                elif matched_absent is None:
                    matched_absent = desc

        if matched_present is not None:
            f_copy.patient_status = "mentioned_in_report"
            f_copy.patient_evidence = matched_present
            mentioned += 1
        elif matched_absent is not None:
            f_copy.patient_status = "denied_or_normal"
            f_copy.patient_evidence = matched_absent
            denied += 1
        else:
            f_copy.patient_status = "not_mentioned"
            f_copy.patient_evidence = "Not mentioned by patient or in report"
            not_mentioned += 1

        annotated.append(f_copy)

    # Order: grounded PubMed/KB features first, keeping patient-marked status clear
    order_rank = {"mentioned_in_report": 0, "denied_or_normal": 1, "not_mentioned": 2}
    annotated.sort(key=lambda f: (order_rank[f.patient_status], not f.grounded, f.name))

    return IndependentDiseaseProfile(
        disease_name=profile.disease_name,
        sources=profile.sources,
        features=annotated,
        mentioned_count=mentioned,
        denied_count=denied,
        not_mentioned_count=not_mentioned,
    )


def _feature_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")


def sync_disease_features_to_graph(
    client: Any,
    view: Any,
    kb: KB,
    pubmed: PubMedClient | None,
    llm: LLMClient | None = None,
    *,
    max_hypotheses: int = 8,
    llm_limit: int = 2,
    profile_fn: Any | None = None,
) -> dict[str, IndependentDiseaseProfile]:
    """Agent 3: retrieve independent PubMed profiles and map satisfied/unsatisfied features into Case Graph."""
    if pubmed is None:
        return {}

    profiles: dict[str, IndependentDiseaseProfile] = {}
    test_cost_by_disease: dict[str, float] = {}
    for t in kb.tests():
        d_key = t.target_disease.lower()
        if d_key not in test_cost_by_disease or t.cost_inr < test_cost_by_disease[d_key]:
            test_cost_by_disease[d_key] = float(t.cost_inr)

    active_hyps = [h for h in view.hypotheses if h.status != "ruled_out"][:max_hypotheses]
    for idx, hyp in enumerate(active_hyps):
        if profile_fn is not None:
            annotated = profile_fn(hyp.name, view, use_llm=(idx < llm_limit))
        else:
            step_llm = llm if idx < llm_limit else None
            indep = independent_disease_evidence(hyp.name, kb, pubmed, llm=step_llm)
            annotated = overlay_patient_report(indep, view.findings, kb, llm=step_llm)
        profiles[hyp.id] = annotated

        default_lab_cost = test_cost_by_disease.get(hyp.name.lower(), 300.0)
        for feat in annotated.features:
            if feat.patient_status == "mentioned_in_report":
                satisfied = "yes"
            elif feat.patient_status == "denied_or_normal":
                satisfied = "no"
            else:
                satisfied = "unknown"
            is_paid = feat.category in ("lab", "test")
            cost_inr = default_lab_cost if is_paid else 0.0
            client.upsert_edge(
                "disease_feature",
                f"feature:{_feature_slug(feat.name)}",
                hyp.id,
                {
                    "name": feat.name,
                    "category": feat.category,
                    "satisfied": satisfied,
                    "cost_type": "paid" if is_paid else "free",
                    "cost_inr": cost_inr,
                    "pmid": feat.pmid,
                    "quote": feat.quote,
                    "grounded": feat.grounded,
                },
            )
    return profiles


def disease_satisfaction_summary(
    profile: IndependentDiseaseProfile,
    kb: KB,
) -> dict[str, Any]:
    """Compute human-friendly satisfied count + free checks vs paid tests left for one disease."""
    free_left = [
        f.name
        for f in profile.features
        if f.patient_status == "not_mentioned" and f.category in ("symptom", "sign", "exposure")
    ]
    paid_tests = [
        {
            "name": t.test_name,
            "cost_inr": float(t.cost_inr),
            "turnaround_hours": float(t.turnaround_hours),
        }
        for t in kb.tests()
        if t.target_disease.lower() in profile.disease_name.lower()
        or profile.disease_name.lower() in t.target_disease.lower()
    ]
    paid_tests.sort(key=lambda x: x["cost_inr"])

    satisfied = profile.mentioned_count
    total = len(profile.features)
    if free_left:
        sample = ", ".join(free_left[:2])
        next_hint = f"{satisfied} of {total} matched • Free Yes/No check left: {sample} (₹0)"
    elif paid_tests:
        cheapest = paid_tests[0]
        next_hint = (
            f"{satisfied} of {total} matched • Free checks done; needs paid test: "
            f"{cheapest['name']} (₹{int(cheapest['cost_inr'])})"
        )
    else:
        next_hint = f"{satisfied} of {total} matched in report"

    return {
        "satisfied_count": satisfied,
        "denied_count": profile.denied_count,
        "unsatisfied_count": profile.not_mentioned_count,
        "total_features": total,
        "free_checks_left": free_left[:5],
        "paid_tests_left": paid_tests[:3],
        "next_step_hint": next_hint,
    }
