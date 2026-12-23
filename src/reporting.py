"""Plain-language patient translation and final report generator for MedAgents.

Builds three cohesive views from an active encounter's live Case Graph:
1. Clinician report section — proper medical terminology, Bayesian LR trails,
   must-not-miss status, PubMed citations, provenance, and audit sign-off.
2. Patient dashboard / take-home section — calm, easy-to-read everyday language
   with zero medical jargon (verified by plain-language tests).
3. Combined printable HTML report — ready to print or save as PDF directly.

Safety Notice: Research demo only (synthetic cases). Not for autonomous clinical use.
"""

from __future__ import annotations

import html
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Plain-language dictionaries (zero medical jargon for patients)
# ---------------------------------------------------------------------------

DISEASE_PLAIN_MAP: dict[str, dict[str, str]] = {
    "dengue": {
        "name": "Dengue fever (a virus spread by mosquitoes)",
        "what_it_means": (
            "A common seasonal illness spread by mosquito bites that causes high fever, "
            "body aches, and sometimes a drop in the tiny blood cells that help blood clot."
        ),
        "care_note": "Most people recover with plenty of fluids, rest, and regular doctor check-ins.",
    },
    "severe dengue": {
        "name": "Serious dengue fever (needs close watching)",
        "what_it_means": (
            "A stronger form of dengue where the body loses fluid or bleeding risk goes up. "
            "Doctors watch closely so they can treat it early and safely."
        ),
        "care_note": "Your doctor will check your warning signs and repeat simple blood checks if needed.",
    },
    "scrub typhus": {
        "name": "Scrub typhus (a germ spread by tiny mite bites)",
        "what_it_means": (
            "An infection picked up from tiny bites in grassy, bushy, or farm areas. "
            "It sometimes leaves a small dark, painless scab on the skin."
        ),
        "care_note": "Once spotted, it usually improves quickly with the right medicine from your doctor.",
    },
    "complicated scrub typhus": {
        "name": "Serious scrub typhus (needs close watching)",
        "what_it_means": (
            "A stronger version of the mite-bite infection that can affect breathing "
            "or energy levels if not treated early."
        ),
        "care_note": "Doctors check breathing, oxygen levels, and start the right medicine early.",
    },
    "leptospirosis": {
        "name": "Leptospirosis (a germ from flood water or muddy soil)",
        "what_it_means": (
            "An infection that can enter through small cuts on the skin after walking "
            "or working in dirty water, puddles, or wet fields."
        ),
        "care_note": "It responds well to doctor-prescribed medicine when caught early.",
    },
    "leptospirosis with organ involvement": {
        "name": "Serious flood-water infection (needs close watching)",
        "what_it_means": (
            "A stronger form of this infection that can put extra strain on the kidneys, "
            "liver, or lungs."
        ),
        "care_note": "Doctors check urine, kidneys, and breathing closely to keep you safe.",
    },
    "enteric fever": {
        "name": "Typhoid fever (a germ from unsafe food or water)",
        "what_it_means": (
            "A fever illness caused by germs passed through unclean drinking water or food. "
            "It often causes steady fever, tiredness, and tummy discomfort."
        ),
        "care_note": "It is treated with doctor-prescribed medicine and safe drinking water.",
    },
    "malaria": {
        "name": "Malaria (a fever spread by mosquito bites)",
        "what_it_means": (
            "An infection carried by mosquitoes that causes waves of fever, chills, "
            "sweating, and tiredness."
        ),
        "care_note": "A quick blood test can check for it, and medicines clear it effectively.",
    },
    "severe malaria": {
        "name": "Serious malaria (needs quick testing and care)",
        "what_it_means": (
            "A stronger form of malaria that can make you very weak, sleepy, or yellow-eyed "
            "and needs fast treatment."
        ),
        "care_note": "Doctors rule this out quickly with a simple, fast blood test.",
    },
    "non-specific viral fever": {
        "name": "Everyday viral fever",
        "what_it_means": (
            "A common short-term fever caused by an everyday virus, similar to a bad cold or flu."
        ),
        "care_note": "Rest, clean fluids, and watching your symptoms usually help it settle.",
    },
    "urinary tract infection": {
        "name": "Urine infection (bladder infection)",
        "what_it_means": (
            "A common germ infection in the urine path that can cause burning or frequent peeing "
            "along with fever."
        ),
        "care_note": "It clears up well with plenty of water and medicine from your doctor.",
    },
    "acute pyelonephritis": {
        "name": "Kidney infection",
        "what_it_means": (
            "A urine infection that has moved higher up toward one or both kidneys, "
            "often causing fever and lower-back side pain."
        ),
        "care_note": "Your doctor can confirm this with a simple urine check and give targeted medicine.",
    },
    "sepsis / septic shock": {
        "name": "Whole-body serious infection",
        "what_it_means": (
            "When the body reacts strongly to an infection and needs fast hospital care "
            "to keep blood pressure and breathing steady."
        ),
        "care_note": "Doctors always check for this first whenever someone has a high fever.",
    },
    "bacterial meningitis / encephalitis": {
        "name": "Serious brain or neck infection",
        "what_it_means": (
            "A rare but serious infection around the brain that can cause a stiff neck, "
            "confusion, or extreme sleepiness."
        ),
        "care_note": "Doctors check your alertness and neck comfort carefully to make sure it is not present.",
    },
    "drug-induced fever": {
        "name": "Fever caused by a medicine reaction",
        "what_it_means": (
            "Sometimes the body reacts to a new or ongoing medicine by raising your temperature."
        ),
        "care_note": "Always share a list of every medicine you take with your doctor.",
    },
    "chikungunya": {
        "name": "Chikungunya (a mosquito-spread joint fever)",
        "what_it_means": (
            "A mosquito-spread virus that often causes sudden fever along with sore or stiff joints."
        ),
        "care_note": "Rest, fluids, and doctor-guided pain relief help while it settles.",
    },
}

FINDING_PLAIN_MAP: dict[str, str] = {
    "fever": "High body temperature (fever)",
    "high fever": "High body temperature (fever)",
    "body temperature": "Body temperature reading",
    "temperature": "Body temperature reading",
    "platelets": "Blood-clotting cells (platelets)",
    "platelet count": "Blood-clotting cells (platelets)",
    "thrombocytopenia": "Low blood-clotting cells (platelets)",
    "wbc": "Germ-fighting blood cells (white blood cells)",
    "white blood cells": "Germ-fighting blood cells (white blood cells)",
    "white blood cell count": "Germ-fighting blood cells (white blood cells)",
    "leukopenia": "Low germ-fighting blood cells",
    "leukocytosis": "High germ-fighting blood cells",
    "cbc pattern (thrombocytopenia + leukopenia)": "Low clotting cells and low germ-fighting cells together",
    "hematocrit": "How thick your blood is",
    "haematocrit": "How thick your blood is",
    "hemoglobin": "Oxygen-carrying blood level",
    "haemoglobin": "Oxygen-carrying blood level",
    "severe anemia": "Very low red blood cells (can cause weakness or paleness)",
    "anemia": "Low red blood cells",
    "retro-orbital pain": "Deep ache behind the eyes",
    "headache": "Headache",
    "myalgia": "Body and muscle aches",
    "arthralgia": "Joint aches",
    "rash": "Skin rash",
    "petechiae": "Tiny red or purple pinpoint spots on the skin",
    "purpuric rash": "Deep purple or bruising skin rash",
    "eschar": "Small dark painless scab or bite mark on the skin",
    "conjunctival suffusion": "Red eyes without thick pus or sticky discharge",
    "dysuria": "Burning or pain when passing urine",
    "flank pain": "Pain on the side of your lower back",
    "abdominal pain": "Stomach or belly pain",
    "severe abdominal pain": "Strong stomach or belly pain",
    "persistent vomiting": "Throwing up again and again",
    "vomiting": "Throwing up",
    "nausea": "Feeling sick to your stomach",
    "mucosal bleeding": "Bleeding from the gums, nose, or unusual bruising",
    "bleeding": "Unusual bleeding",
    "jaundice": "Yellow colour in the eyes or skin",
    "altered sensorium": "Confusion, extreme sleepiness, or trouble staying awake",
    "lethargy / restlessness": "Feeling unusually sluggish, very tired, or restless",
    "neck stiffness": "Stiff neck that hurts to bend forward",
    "seizures": "Fits or shaking spells",
    "hypotension": "Very low blood pressure",
    "systolic bp": "Blood pressure reading",
    "heart rate": "Heartbeat speed",
    "high respiratory rate": "Fast breathing",
    "respiratory rate": "Breathing speed",
    "breathlessness / tachypnea": "Shortness of breath or fast breathing",
    "hypoxia (spo2 < 94%)": "Low oxygen level in the blood",
    "spo2": "Blood oxygen level",
    "cold clammy extremities": "Very cold, sweaty hands or feet",
    "oliguria / rising creatinine": "Making much less urine than usual",
    "elevated creatinine": "Kidneys working harder than usual on blood test",
    "creatinine": "Kidney health blood check",
    "serum bilirubin": "Yellow-pigment liver blood check",
    "serum lactate": "Stress check in the blood",
    "hemoptysis / pulmonary hemorrhage": "Coughing up blood",
    "fluid accumulation / pleural effusion": "Extra fluid building up inside the belly or chest",
    "rapid hematocrit rise with rapid platelet drop": "Blood getting thicker while clotting cells fall fast",
    "paddy field work": "Recent work in wet farm fields or flood water",
    "agricultural work": "Recent outdoor farm or field work",
    "dengue ns1 positive": "Rapid dengue test came back positive",
    "dengue ns1": "Rapid dengue blood check",
    "malaria antigen / smear positive": "Rapid malaria test came back positive",
    "chills": "Shivering or chills",
    "rigors": "Heavy shivering chills",
    "cough": "Cough",
    "diarrhea": "Loose stools",
    "sore throat": "Sore throat",
    "hypoglycemia": "Very low blood sugar",
    "eschar with multi-organ dysfunction": "Dark bite scab with serious body strain",
}

TEST_PLAIN_MAP: dict[str, dict[str, str]] = {
    "dengue ns1 antigen": {
        "name": "Quick dengue blood test",
        "purpose": "Checks for dengue virus early during the first 5 days of fever.",
    },
    "scrub typhus igm": {
        "name": "Mite-bite fever blood test",
        "purpose": "Checks if your body is fighting the germ from tiny grass or farm bites.",
    },
    "malaria antigen / smear": {
        "name": "Quick malaria blood test",
        "purpose": "Fast check to make sure malaria is not causing your fever.",
    },
    "repeat cbc + haematocrit": {
        "name": "Follow-up simple blood count",
        "purpose": "Checks how your blood-clotting cells and blood thickness are changing.",
    },
    "leptospira igm": {
        "name": "Flood-water germ blood test",
        "purpose": "Checks for the germ picked up from dirty puddles, mud, or wet fields.",
    },
    "urine routine and microscopy": {
        "name": "Simple urine check",
        "purpose": "Checks for germs or signs of a bladder or kidney infection.",
    },
    "blood culture and sensitivity": {
        "name": "Blood germ test",
        "purpose": "Looks carefully for germs in the blood so doctors can pick the best medicine.",
    },
    "serum lactate": {
        "name": "Quick blood stress test",
        "purpose": "Helps doctors check how well your body is handling the infection.",
    },
    "serum creatinine and urea": {
        "name": "Kidney health blood check",
        "purpose": "Makes sure your kidneys are healthy and working smoothly.",
    },
}

QUESTION_PLAIN_MAP: dict[str, str] = {
    "eschar": "Have you noticed a small dark, painless scab or bite mark on your skin (for example near your belt line, armpit, or groin)?",
    "paddy field work": "In the last 2 weeks, did you walk or work in muddy fields, puddles, or flood water?",
    "retro-orbital pain": "Do you have a deep ache behind your eyes, especially when you move them?",
    "conjunctival suffusion": "Are your eyes very red without thick yellow or sticky fluid coming out?",
    "dysuria": "Do you feel burning or pain when you pass urine?",
    "flank pain": "Do you have pain on either side of your lower back?",
    "petechiae": "Have you seen tiny pinpoint red or purple spots on your arms or legs?",
    "agricultural work": "Have you done outdoor farm, garden, or bushy-area work recently?",
    "abdominal pain": "Are you having stomach or belly pain?",
    "myalgia": "Do your muscles or whole body ache?",
    "jaundice": "Have you or someone around you noticed a yellow tint in your eyes or skin?",
    "altered sensorium": "Have you felt confused or unusually hard to wake up?",
    "severe anemia": "Have you been feeling unusually pale, dizzy, or very weak?",
}

BAND_PLAIN_MAP: dict[str, dict[str, str]] = {
    "HIGH": {"label": "Most likely", "tone": "strong"},
    "MODERATE": {"label": "Possible", "tone": "medium"},
    "LOW": {"label": "Less likely", "tone": "light"},
    "VERY_LOW": {"label": "Unlikely", "tone": "minimal"},
    "UNSCORED": {"label": "Worth asking about", "tone": "minimal"},
}

MNM_STATUS_PLAIN: dict[str, dict[str, str]] = {
    "RED FLAG": {
        "label": "Needs quick attention right now",
        "tone": "urgent",
        "note": "Please let a doctor or nurse know right away so they can check you closely.",
    },
    "NOT RULED OUT": {
        "label": "Still being checked by your doctor",
        "tone": "watching",
        "note": "This does not mean you have it — your doctor keeps it on the list until a check clears it.",
    },
    "RULED OUT": {
        "label": "Checked and cleared",
        "tone": "clear",
        "note": "Your doctor marked this as unlikely based on your check-up or tests.",
    },
}

RULE_OUT_TEST_PLAIN: dict[str, str] = {
    "blood cultures": "Blood germ test",
    "serum lactate": "Quick blood stress test",
    "serial qsofa / vital signs": "Regular checks of temperature, pulse, breathing, and blood pressure",
    "lumbar puncture and csf analysis": "Special neck/spine fluid test (only if a doctor feels it is needed)",
    "blood culture": "Blood germ test",
    "malaria rapid diagnostic test": "Quick malaria blood test",
    "peripheral blood smear for malarial parasite": "Microscope check of a drop of blood for malaria",
    "serial hematocrit and platelet count": "Follow-up simple blood counts",
    "abdominal ultrasound for plasma leakage": "Painless belly scan (sound waves)",
    "serum creatinine and blood urea": "Kidney health blood check",
    "serum bilirubin": "Liver health blood check",
    "leptospira igm / mat serology": "Flood-water germ blood test",
    "chest x-ray / oxygen saturation monitoring": "Chest picture and finger oxygen check",
    "scrub typhus igm": "Mite-bite fever blood test",
}

# Jargon replacements used as a safety net for free-text strings on patient views
_JARGON_REPLACEMENTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bthrombocytopenia\b", re.I), "low blood-clotting cells"),
    (re.compile(r"\bleukopenia\b", re.I), "low germ-fighting blood cells"),
    (re.compile(r"\bleukocytosis\b", re.I), "high germ-fighting blood cells"),
    (re.compile(r"\bhematocrit\b|\bhaematocrit\b", re.I), "blood thickness"),
    (re.compile(r"\bhemoconcentration\b", re.I), "thicker blood"),
    (re.compile(r"\bretro-orbital pain\b", re.I), "pain behind the eyes"),
    (re.compile(r"\bconjunctival suffusion\b", re.I), "red eyes without sticky pus"),
    (re.compile(r"\bmyalgia\b", re.I), "muscle aches"),
    (re.compile(r"\barthralgia\b", re.I), "joint aches"),
    (re.compile(r"\bdysuria\b", re.I), "burning when passing urine"),
    (re.compile(r"\bflank pain\b", re.I), "lower-back side pain"),
    (re.compile(r"\bpetechiae\b", re.I), "tiny pinpoint red spots"),
    (re.compile(r"\beschar\b", re.I), "small dark painless bite scab"),
    (re.compile(r"\baltered sensorium\b", re.I), "confusion or extreme sleepiness"),
    (re.compile(r"\bhypotension\b", re.I), "very low blood pressure"),
    (re.compile(r"\btachypnea\b", re.I), "fast breathing"),
    (re.compile(r"\bhypoxia\b", re.I), "low oxygen level"),
    (re.compile(r"\bjaundice\b", re.I), "yellow eyes or skin"),
    (re.compile(r"\bmucosal bleeding\b", re.I), "bleeding from gums or nose"),
    (re.compile(r"\banemia\b|\banaemia\b", re.I), "low red blood cells"),
    (re.compile(r"\boliguria\b", re.I), "passing very little urine"),
    (re.compile(r"\bcreatinine\b", re.I), "kidney check"),
    (re.compile(r"\bbilirubin\b", re.I), "liver pigment check"),
    (re.compile(r"\bserum lactate\b", re.I), "blood stress check"),
    (re.compile(r"\bpyelonephritis\b", re.I), "kidney infection"),
    (re.compile(r"\bsepsis\b|\bseptic shock\b", re.I), "serious whole-body infection"),
    (re.compile(r"\bmeningitis\b|\bencephalitis\b", re.I), "serious brain infection"),
    (re.compile(r"\bserology\b", re.I), "blood test"),
    (re.compile(r"\bcbc\b", re.I), "simple blood check"),
    (re.compile(r"\bopd\b", re.I), "clinic visit"),
    (re.compile(r"\bed\b", re.I), "emergency room"),
    (re.compile(r"\bt[1-6]\b", re.I), "checked"),
    (re.compile(r"\bmust-not-miss\b|\bmnm\b", re.I), "important condition"),
    (re.compile(r"\brule-?out\b", re.I), "check and clear"),
    (re.compile(r"\bdifferential\b", re.I), "possible causes"),
    (re.compile(r"\bposterior\b|\bcalibrated\b|\buncalibrated\b", re.I), "estimate"),
    (re.compile(r"\blikelihood ratio\b|\blr[+-]?\b", re.I), "clue"),
    (re.compile(r"\bkb\b", re.I), "reference list"),
    (re.compile(r"\bns1\b", re.I), "rapid dengue check"),
    (re.compile(r"\bigm\b", re.I), "infection blood check"),
    (re.compile(r"\bqsofa\b", re.I), "vital signs check"),
    (re.compile(r"\bspo2\b", re.I), "blood oxygen"),
    (re.compile(r"\bplatelets?\b", re.I), "blood-clotting cells"),
    (re.compile(r"\bwbc\b", re.I), "germ-fighting cells"),
    (re.compile(r"\bsystematic review\b|\bpubmed\b|\bpmid\b", re.I), "medical reference"),
    (re.compile(r"\bverified\b|\bverifier\b", re.I), "double-checked"),
    (re.compile(r"\s{2,}"), " "),
]

PATIENT_EMERGENCY_SIGNS: list[dict[str, str]] = [
    {
        "title": "Trouble breathing or very fast breathing",
        "detail": "Gasping for air, chest tightness, or lips looking bluish.",
    },
    {
        "title": "Severe belly pain or non-stop throwing up",
        "detail": "Pain that keeps getting worse or trouble keeping even water down.",
    },
    {
        "title": "Unusual bleeding",
        "detail": "Bleeding gums, nosebleeds, dark stools, vomiting blood, or new purple bruises.",
    },
    {
        "title": "Confusion, fainting, or hard to wake up",
        "detail": "Feeling very dizzy when standing up, acting confused, or extreme sleepiness.",
    },
    {
        "title": "Passing very little urine or yellow eyes",
        "detail": "Dry mouth, no urine for many hours, or eyes/skin turning noticeably yellow.",
    },
    {
        "title": "Stiff neck with bad headache",
        "detail": "Trouble bending your chin toward your chest or bright light hurting your eyes.",
    },
]

PATIENT_HOME_TIPS: list[str] = [
    "Sip clean fluids often — plain water, oral salt-sugar drinks, soups, or coconut water help prevent drying out.",
    "Get plenty of rest while your body fights off the fever.",
    "Keep a simple notebook of your temperature, how much you drink, and any new symptoms to share with your doctor.",
    "Ask your doctor before taking pain or fever tablets (especially strong painkillers like ibuprofen or aspirin, which are avoided until dengue is cleared).",
    "Protect yourself and your family from mosquito bites while recovering (use nets or safe repellents).",
]


def _sanitize_plain(text: str) -> str:
    """Replace stray medical jargon with everyday English for patient-facing text."""
    out = (text or "").strip()
    for pat, repl in _JARGON_REPLACEMENTS:
        out = pat.sub(repl, out)
    return out.strip()


def plain_disease_info(name: str) -> dict[str, str]:
    key = (name or "").strip().lower()
    if key in DISEASE_PLAIN_MAP:
        return DISEASE_PLAIN_MAP[key]
    for known, info in DISEASE_PLAIN_MAP.items():
        if known in key or key in known:
            return info
    clean_name = _sanitize_plain(name) or "Health condition"
    return {
        "name": clean_name,
        "what_it_means": (
            f"Your doctor is considering {clean_name.lower()} as one possibility based on your visit details."
        ),
        "care_note": "Your doctor can explain more about this and whether any simple check is needed.",
    }


def plain_finding_label(name: str) -> str:
    key = (name or "").strip().lower()
    if key in FINDING_PLAIN_MAP:
        return FINDING_PLAIN_MAP[key]
    return _sanitize_plain(name)


def plain_finding_value(finding: dict[str, Any]) -> str:
    val = finding.get("value")
    interp = (finding.get("interpretation") or "").lower()
    assertion = (finding.get("assertion") or "").lower()
    if val is not None:
        if interp == "critical_low":
            return f"Very low ({val}) — needs doctor attention"
        if interp == "critical_high":
            return f"Very high ({val}) — needs doctor attention"
        if interp == "low":
            return f"Lower than usual ({val})"
        if interp == "high":
            return f"Higher than usual ({val})"
        if interp == "normal":
            return f"Within the normal range ({val})"
        return f"Recorded as {val}"
    if assertion == "present":
        return "Reported / noticed"
    if assertion == "absent":
        return "Not present"
    if assertion == "unknown":
        return "Not sure yet"
    return "Noted"


def plain_test_info(name: str) -> dict[str, str]:
    key = (name or "").strip().lower()
    if key in TEST_PLAIN_MAP:
        return TEST_PLAIN_MAP[key]
    for known, info in TEST_PLAIN_MAP.items():
        if known in key or key in known:
            return info
    return {
        "name": _sanitize_plain(name),
        "purpose": "Helps your doctor learn more about what is causing your fever.",
    }


def plain_question_text(finding_name: str, fallback: str = "") -> str:
    key = (finding_name or "").strip().lower()
    if key in QUESTION_PLAIN_MAP:
        return QUESTION_PLAIN_MAP[key]
    cleaned = _sanitize_plain(fallback)
    return cleaned if cleaned else f"Have you noticed {plain_finding_label(finding_name).lower()}?"


def plain_turnaround(hours: float | int | None) -> str:
    if hours is None:
        return "timing varies"
    h = float(hours)
    if h < 1:
        return "usually under 1 hour"
    if h == 1:
        return "about 1 hour"
    if h <= 6:
        return f"about {int(h)} hours"
    if h <= 24:
        return "about 1 day"
    return f"about {round(h / 24)} days"


def plain_season(season: str | None) -> str:
    mapping = {
        "monsoon": "Rainy season",
        "post_monsoon": "After rainy season",
        "summer": "Hot / summer season",
        "winter": "Cool / winter season",
    }
    return mapping.get((season or "").lower(), "Current season")


def plain_setting(setting: str | None) -> str:
    mapping = {
        "opd": "Regular clinic visit",
        "ed": "Urgent / emergency visit",
        "inpatient": "Hospital stay",
    }
    return mapping.get((setting or "").lower(), "Doctor visit")


# ---------------------------------------------------------------------------
# Response Pydantic models
# ---------------------------------------------------------------------------


class PatientConditionCard(BaseModel):
    rank: int
    plain_name: str
    likelihood_label: str
    tone: Literal["strong", "medium", "light", "minimal"]
    what_it_means: str
    care_note: str
    matching_clues: list[str] = Field(default_factory=list)
    still_checking: bool = False


class PatientSafetyCheckItem(BaseModel):
    plain_name: str
    status_label: str
    tone: Literal["urgent", "watching", "clear"]
    plain_note: str
    how_doctors_check: list[str] = Field(default_factory=list)


class PatientQuestionItem(BaseModel):
    finding_code: str
    finding_name: str
    question_text: str
    why_we_ask: str


class PatientTestCard(BaseModel):
    plain_name: str
    purpose: str
    how_long: str
    approx_cost: str
    for_condition: str


class PatientDashboardPayload(BaseModel):
    encounter_id: str
    status_headline: str
    status_summary: str
    status_tone: Literal["urgent", "attention", "calm"]
    urgent_alerts: list[str] = Field(default_factory=list)
    visit_snapshot: dict[str, Any]
    possible_causes: list[PatientConditionCard] = Field(default_factory=list)
    also_worth_checking: list[dict[str, str]] = Field(default_factory=list)
    doctor_safety_checks: list[PatientSafetyCheckItem] = Field(default_factory=list)
    your_reported_clues: list[dict[str, str]] = Field(default_factory=list)
    quick_questions: list[PatientQuestionItem] = Field(default_factory=list)
    answered_questions: list[dict[str, str]] = Field(default_factory=list)
    suggested_tests: list[PatientTestCard] = Field(default_factory=list)
    when_to_get_help: list[dict[str, str]] = Field(default_factory=list)
    home_care_tips: list[str] = Field(default_factory=list)
    doctor_decision_note: str | None = None
    disclaimer: str


class FinalReportPayload(BaseModel):
    report_id: str
    encounter_id: str
    generated_at: str
    disclaimer: str
    clinician_report: dict[str, Any]
    patient_report: PatientDashboardPayload


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------


def build_patient_view(screen_dict: dict[str, Any]) -> PatientDashboardPayload:
    """Convert a clinician screen dictionary into a calm, jargon-free patient dashboard payload."""
    patient = screen_dict.get("patient") or {}
    age = patient.get("age")
    sex_raw = (patient.get("sex") or "").lower()
    sex_plain = "Man" if sex_raw == "male" else "Woman" if sex_raw == "female" else "Person"
    day = patient.get("illness_day")
    season_txt = plain_season(patient.get("season"))
    setting_txt = plain_setting(patient.get("setting"))

    # Urgent alerts (sanitized)
    raw_escalations = list(screen_dict.get("escalations") or [])
    urgent_alerts: list[str] = []
    for esc in raw_escalations:
        cleaned = _sanitize_plain(esc)
        if cleaned:
            urgent_alerts.append(cleaned)

    mnm_list = list(screen_dict.get("must_not_miss") or [])
    has_red_flag = bool(urgent_alerts) or any(m.get("status") == "RED FLAG" for m in mnm_list)
    open_safety_count = sum(1 for m in mnm_list if m.get("status") != "RULED OUT")

    # Findings mapped to plain language (exclude rejected)
    raw_findings = [f for f in (screen_dict.get("findings") or []) if f.get("status") != "rejected"]
    reported_clues: list[dict[str, str]] = []
    answered_questions: list[dict[str, str]] = []
    for f in raw_findings:
        quote = f.get("quote") or ""
        label = plain_finding_label(f.get("display") or "")
        val_txt = plain_finding_value(f)
        if f.get("source") == "transcript" and quote.startswith("Patient answered "):
            ans = (f.get("assertion") or "").lower()
            ans_label = "Yes" if ans == "present" else "No" if ans == "absent" else "Not sure"
            answered_questions.append({"question_topic": label, "answer": ans_label})
        else:
            reported_clues.append({"item": label, "status": val_txt})

    # Possible causes (no decimals, no LR, no medical codes)
    diff = list(screen_dict.get("differential") or [])
    possible_causes: list[PatientConditionCard] = []
    for idx, h in enumerate(diff[:6], start=1):
        info = plain_disease_info(h.get("name") or "")
        band_info = BAND_PLAIN_MAP.get(h.get("band") or "UNSCORED", BAND_PLAIN_MAP["UNSCORED"])
        clues: list[str] = []
        for tr in h.get("lr_trail") or []:
            clue_txt = plain_finding_label(tr.get("evidence") or "")
            if clue_txt and clue_txt not in clues:
                clues.append(clue_txt)
        possible_causes.append(
            PatientConditionCard(
                rank=idx,
                plain_name=info["name"],
                likelihood_label=band_info["label"],
                tone=band_info["tone"],  # type: ignore[arg-type]
                what_it_means=info["what_it_means"],
                care_note=info["care_note"],
                matching_clues=clues[:4],
                still_checking=bool(h.get("must_not_miss")),
            )
        )

    also_worth: list[dict[str, str]] = []
    for u in (screen_dict.get("unscored") or [])[:4]:
        info = plain_disease_info(u.get("name") or "")
        also_worth.append(
            {
                "plain_name": info["name"],
                "what_it_means": info["what_it_means"],
            }
        )

    # Safety checks (important conditions your doctor watches for)
    safety_checks: list[PatientSafetyCheckItem] = []
    for m in mnm_list:
        info = plain_disease_info(m.get("name") or "")
        st = MNM_STATUS_PLAIN.get(
            m.get("status") or "NOT RULED OUT", MNM_STATUS_PLAIN["NOT RULED OUT"]
        )
        how_tests: list[str] = []
        for rt in (m.get("rule_out_tests") or [])[:3]:
            rt_key = rt.strip().lower()
            how_tests.append(RULE_OUT_TEST_PLAIN.get(rt_key, _sanitize_plain(rt)))
        note = st["note"]
        if m.get("status") == "RED FLAG" and m.get("detail"):
            note = f"{_sanitize_plain(m['detail'])}. {st['note']}"
        safety_checks.append(
            PatientSafetyCheckItem(
                plain_name=info["name"],
                status_label=st["label"],
                tone=st["tone"],  # type: ignore[arg-type]
                plain_note=note,
                how_doctors_check=how_tests,
            )
        )

    # Quick Yes/No questions
    quick_questions: list[PatientQuestionItem] = []
    for q in screen_dict.get("questions") or []:
        target_list = q.get("targets") or (
            [q.get("target_disease")] if q.get("target_disease") else []
        )
        plain_targets = [plain_disease_info(t)["name"].split(" (")[0] for t in target_list[:2]]
        why = (
            f"Helps narrow down {', '.join(plain_targets)}."
            if plain_targets
            else "Helps your doctor understand your symptoms better."
        )
        quick_questions.append(
            PatientQuestionItem(
                finding_code=q.get("finding_code") or "",
                finding_name=q.get("finding_name") or "",
                question_text=plain_question_text(
                    q.get("finding_name") or "", q.get("question_text") or ""
                ),
                why_we_ask=why,
            )
        )

    # Suggested simple tests (only non-avoided)
    suggested_tests: list[PatientTestCard] = []
    for t in screen_dict.get("next_steps") or []:
        if t.get("avoided"):
            continue
        tinfo = plain_test_info(t.get("name") or "")
        targets = t.get("targets") or []
        plain_target = (
            plain_disease_info(targets[0])["name"].split(" (")[0] if targets else "fever check"
        )
        cost_val = t.get("cost_inr")
        approx_cost = f"About ₹{int(round(float(cost_val)))}" if cost_val else "Ask at clinic desk"
        suggested_tests.append(
            PatientTestCard(
                plain_name=tinfo["name"],
                purpose=tinfo["purpose"],
                how_long=plain_turnaround(t.get("turnaround_hours")),
                approx_cost=approx_cost,
                for_condition=plain_target,
            )
        )

    # Overall status headline
    if has_red_flag:
        headline = "Please speak to a doctor or nurse right away"
        summary = (
            "Your visit details show warning signs that deserve a prompt, in-person check. "
            "Do not wait at home — let the care team examine you closely right now."
        )
        tone: Literal["urgent", "attention", "calm"] = "urgent"
    elif possible_causes:
        top_name = possible_causes[0].plain_name.split(" (")[0]
        headline = f"Your doctor is reviewing your fever — {top_name} is one leading possibility"
        summary = (
            f"Based on your details so far, we have listed the most likely explanations below "
            f"and {open_safety_count} important check(s) your doctor is keeping an eye on. "
            "Simple questions or a quick test can help narrow this down."
        )
        tone = "attention" if open_safety_count > 0 else "calm"
    else:
        headline = "Your visit details are ready for your doctor to review"
        summary = "Your doctor will look over your symptoms and talk through next steps with you."
        tone = "calm"

    # Doctor decision plain note
    decision = screen_dict.get("decision")
    decision_note: str | None = None
    if decision:
        act = decision.get("action")
        note_txt = _sanitize_plain(decision.get("note") or "")
        if act == "accept":
            decision_note = "Your doctor reviewed this summary and agreed with the care plan."
        elif act == "modify":
            decision_note = (
                "Your doctor reviewed this summary and updated the plan to fit your needs."
            )
        elif act == "reject":
            decision_note = "Your doctor chose a different plan based on your full exam."
        if decision_note and note_txt:
            decision_note = f"{decision_note} Doctor's note: {note_txt}"

    return PatientDashboardPayload(
        encounter_id=screen_dict.get("encounter_id") or "",
        status_headline=headline,
        status_summary=summary,
        status_tone=tone,
        urgent_alerts=urgent_alerts,
        visit_snapshot={
            "age_label": f"{age} years old" if age is not None else "Age not entered",
            "who": sex_plain,
            "days_with_fever": f"Day {day} of fever"
            if day is not None
            else "Fever length not entered",
            "season": season_txt,
            "visit_type": setting_txt,
            "facts_reviewed": len(raw_findings),
            "doctor_signed_off": bool(decision),
        },
        possible_causes=possible_causes,
        also_worth_checking=also_worth,
        doctor_safety_checks=safety_checks,
        your_reported_clues=reported_clues,
        quick_questions=quick_questions,
        answered_questions=answered_questions,
        suggested_tests=suggested_tests,
        when_to_get_help=PATIENT_EMERGENCY_SIGNS,
        home_care_tips=PATIENT_HOME_TIPS,
        doctor_decision_note=decision_note,
        disclaimer=(
            "This easy-read summary is a research demo created from example data to help explain "
            "a fever visit in simple words. It is not medical advice. Always follow your doctor's "
            "instructions."
        ),
    )


def build_final_report(
    screen_dict: dict[str, Any],
    *,
    report_id: str,
    generated_at: str,
    graph_summary: dict[str, Any] | None = None,
) -> FinalReportPayload:
    """Build a structured Final Report containing both Clinician and Patient editions."""
    patient_view = build_patient_view(screen_dict)
    patient = screen_dict.get("patient") or {}
    system = screen_dict.get("system") or {}

    clinician_report: dict[str, Any] = {
        "title": "MedAgents Structured Clinical Assessment & Differential Report",
        "encounter_id": screen_dict.get("encounter_id"),
        "run_state": screen_dict.get("run_state"),
        "patient_demographics": {
            "age": patient.get("age"),
            "sex": patient.get("sex"),
            "region": patient.get("region"),
            "season": patient.get("season"),
            "setting": patient.get("setting"),
            "presenting_complaint": patient.get("presenting_complaint"),
            "illness_day": patient.get("illness_day"),
        },
        "escalation_banner": screen_dict.get("escalation_banner"),
        "escalations": screen_dict.get("escalations") or [],
        "must_not_miss": screen_dict.get("must_not_miss") or [],
        "differential": [
            {
                "rank": idx,
                "name": h.get("name"),
                "band": h.get("band"),
                "prior": h.get("prior"),
                "p_raw": h.get("p_raw"),
                "p_calibrated": h.get("p_calibrated"),
                "must_not_miss": h.get("must_not_miss"),
                "status": h.get("status"),
                "origin": h.get("origin") or [],
                "lr_trail": h.get("lr_trail") or [],
                "evidence_summary": h.get("evidence_summary") or {},
            }
            for idx, h in enumerate(screen_dict.get("differential") or [], start=1)
        ],
        "unscored_hypotheses": [
            {
                "name": u.get("name"),
                "origin": u.get("origin") or [],
                "rationale": u.get("rationale"),
            }
            for u in (screen_dict.get("unscored") or [])
        ],
        "findings": screen_dict.get("findings") or [],
        "recommended_tests": [
            t for t in (screen_dict.get("next_steps") or []) if not t.get("avoided")
        ],
        "avoided_tests": [t for t in (screen_dict.get("next_steps") or []) if t.get("avoided")],
        "pending_questions": screen_dict.get("questions") or [],
        "citations": screen_dict.get("citations") or [],
        "data_warnings": screen_dict.get("data_warnings") or [],
        "system_audit": {
            "kb_version": system.get("kb_version"),
            "rounds": system.get("rounds"),
            "graph_version": system.get("graph_version"),
            "edges": system.get("edges"),
            "events": system.get("events"),
            "proposer": system.get("proposer"),
            "agents": system.get("agents") or {},
            "verifiers": system.get("verifiers") or [],
            "llm": system.get("llm") or {},
            "graph_counts": (graph_summary or {}).get("counts"),
        },
        "clinician_decision": screen_dict.get("decision"),
    }

    return FinalReportPayload(
        report_id=report_id,
        encounter_id=screen_dict.get("encounter_id") or "",
        generated_at=generated_at,
        disclaimer=(
            "Research decision-support demonstration only (synthetic cases). Not approved for "
            "autonomous clinical use. Probabilities are illustrative and uncalibrated. "
            "All diagnostic, ordering, and treatment decisions remain the responsibility of "
            "a licensed clinician."
        ),
        clinician_report=clinician_report,
        patient_report=patient_view,
    )


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _pct(value: Any) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value) * 100:.1f}%"
    except (TypeError, ValueError):
        return "—"


def render_report_html(
    report: FinalReportPayload,
    *,
    audience: Literal["combined", "clinician", "patient"] = "combined",
    clinician_name: str = "",
    facility_name: str = "",
    patient_label: str = "",
    follow_up_note: str = "",
) -> str:
    """Render a standalone, print-ready HTML final report (supports Print / Save as PDF)."""
    c = report.clinician_report
    p = report.patient_report
    demo = c["patient_demographics"]

    header_meta = f"Report ID: {_esc(report.report_id)} · Encounter: {_esc(report.encounter_id)} · Generated: {_esc(report.generated_at)}"
    facility_line = f" · {_esc(facility_name)}" if facility_name else ""
    patient_tag = _esc(patient_label) if patient_label else "Synthetic Case (No Personal ID)"

    # --- Clinician HTML section ---
    mnm_rows = "".join(
        f"<tr><td><strong>{_esc(m.get('name'))}</strong></td>"
        f"<td><span class='pill pill-{_esc((m.get('status') or '').replace(' ', '_').lower())}'>{_esc(m.get('status'))}</span></td>"
        f"<td>{_esc(m.get('band'))}</td>"
        f"<td>{_esc('; '.join(m.get('rule_out_tests') or []))}</td>"
        f"<td>{_esc(m.get('detail') or m.get('ruled_out_by') or '—')}</td></tr>"
        for m in c["must_not_miss"]
    )

    ddx_rows = ""
    for h in c["differential"]:
        trail_txt = (
            "; ".join(
                f"{t.get('evidence')} (LR×{t.get('lr')}{' [PMID ' + str(t.get('pmid')) + ']' if t.get('pmid') else ''})"
                for t in (h.get("lr_trail") or [])
            )
            or "Prior only (no verified KB LR modifiers applied)"
        )
        ddx_rows += (
            f"<tr><td>{h['rank']}</td>"
            f"<td><strong>{_esc(h['name'])}</strong>"
            f"{' <span class=\"pill pill-open\">MNM</span>' if h.get('must_not_miss') else ''}"
            f"<div class='small muted'>Origin: {_esc(', '.join(h.get('origin') or []))}</div></td>"
            f"<td><span class='pill pill-band-{_esc((h.get('band') or '').lower())}'>{_esc(h.get('band'))}</span></td>"
            f"<td class='mono'>{_pct(h.get('prior'))} → {_pct(h.get('p_raw'))}</td>"
            f"<td class='small'>{_esc(trail_txt)}</td></tr>"
        )

    def _fmt_finding_val(f: dict[str, Any]) -> str:
        if f.get("value") is not None:
            return f"{f.get('value')} {f.get('unit') or ''} ({f.get('interpretation') or ''})"
        return str(f.get("assertion") or "")

    finding_rows = "".join(
        f"<tr><td>{_esc(f.get('display'))}</td>"
        f"<td>{_esc(_fmt_finding_val(f))}</td>"
        f"<td>{_esc(f.get('tier'))} / {_esc(f.get('status'))}</td>"
        f"<td class='small mono'>{_esc(f.get('source'))}: {_esc(f.get('quote') or '—')}</td></tr>"
        for f in c["findings"]
    )

    test_rows = "".join(
        f"<tr><td><strong>{_esc(t.get('name'))}</strong></td>"
        f"<td>{_esc(', '.join(t.get('targets') or []))}</td>"
        f"<td>₹{int(round(float(t['cost_inr']))) if t.get('cost_inr') else '—'}</td>"
        f"<td>{_esc(t.get('turnaround_hours'))} h</td>"
        f"<td class='small'>{_esc(t.get('reason'))}</td></tr>"
        for t in c["recommended_tests"]
    )

    cit_items = "".join(
        f"<li><strong>{_esc(ci.get('citation'))}</strong>"
        f"{' · PMID ' + _esc(ci.get('pmid')) if ci.get('pmid') else ''}"
        f"{' — ' + _esc(ci.get('title')) if ci.get('title') else ''}"
        f"{'<div class=\"quote\">\"' + _esc(ci.get('quote')) + '\"</div>' if ci.get('quote') else ''}</li>"
        for ci in (c["citations"] or [])[:12]
    )

    warn_items = "".join(f"<li>{_esc(w)}</li>" for w in c["data_warnings"])
    esc_html = ""
    if c["escalations"]:
        esc_lis = "".join(f"<li>{_esc(e)}</li>" for e in c["escalations"])
        esc_html = (
            f"<div class='alert-danger'><strong>ESCALATION ALERTS</strong><ul>{esc_lis}</ul></div>"
        )

    dec = c["clinician_decision"]
    dec_html = (
        f"<strong>{_esc(dec.get('action').upper())}</strong> (reason: <code>{_esc(dec.get('reason_code'))}</code>) "
        f"by {_esc(dec.get('clinician_id') or clinician_name or 'Attending Clinician')} at {_esc(dec.get('at'))}"
        f"{'<div class=\"small\">Note: ' + _esc(dec.get('note')) + '</div>' if dec.get('note') else ''}"
        if dec
        else "Pending final clinician sign-off."
    )
    audit = c["system_audit"]
    clinician_html = f"""
    <section class="report-sheet clinician-sheet">
      <div class="sheet-header">
        <div>
          <div class="eyebrow">Clinician Clinical Summary{_esc(facility_line)}</div>
          <h1>Differential Diagnosis &amp; Verification Report</h1>
          <div class="small muted">{header_meta}</div>
        </div>
        <div class="tag-clinical">Clinical Edition</div>
      </div>

      <div class="disclaimer-box">{_esc(report.disclaimer)}</div>
      {esc_html}

      <div class="meta-grid">
        <div><span class="label">Case Label</span><strong>{patient_tag}</strong></div>
        <div><span class="label">Age / Sex</span><strong>{_esc(demo.get('age'))} / {_esc(demo.get('sex'))}</strong></div>
        <div><span class="label">Presentation</span><strong>{_esc(demo.get('presenting_complaint'))} · Day {_esc(demo.get('illness_day'))}</strong></div>
        <div><span class="label">Context</span><strong>{_esc(demo.get('setting'))} · {_esc(demo.get('season'))} · {_esc(demo.get('region'))}</strong></div>
        <div><span class="label">Workflow State</span><strong>{_esc(c.get('run_state'))} (Round {_esc(audit.get('rounds'))})</strong></div>
        <div><span class="label">KB / Graph</span><strong>{_esc(audit.get('kb_version'))} · v{_esc(audit.get('graph_version'))}</strong></div>
      </div>

      <h2>1. Must-Not-Miss Conditions (Permanence Panel)</h2>
      <table>
        <thead><tr><th>Condition</th><th>Status</th><th>Band</th><th>Rule-Out Workup</th><th>Detail / Override</th></tr></thead>
        <tbody>{mnm_rows or '<tr><td colspan="5" class="muted">None loaded</td></tr>'}</tbody>
      </table>

      <h2>2. Ranked Differential Diagnosis (Uncalibrated Bayesian Log-Odds)</h2>
      <p class="small muted">Probabilities are independent (conditions may co-exist) and uncalibrated. Exact values are audit trails; primary clinical display uses bands.</p>
      <table>
        <thead><tr><th>#</th><th>Diagnosis</th><th>Band</th><th>Prior → Raw</th><th>LR Evidence Trail &amp; Grounding</th></tr></thead>
        <tbody>{ddx_rows or '<tr><td colspan="5" class="muted">No scored hypotheses yet</td></tr>'}</tbody>
      </table>

      <h2>3. Recommended Diagnostic Workup (Cost-Ordered)</h2>
      <table>
        <thead><tr><th>Test</th><th>Target</th><th>Cost</th><th>TAT</th><th>Clinical Rationale</th></tr></thead>
        <tbody>{test_rows or '<tr><td colspan="5" class="muted">No paid tests recommended</td></tr>'}</tbody>
      </table>

      <h2>4. Verified Clinical Findings &amp; Provenance</h2>
      <table>
        <thead><tr><th>Finding</th><th>Value / Assertion</th><th>Tier / Status</th><th>Source &amp; Span Quote</th></tr></thead>
        <tbody>{finding_rows or '<tr><td colspan="4" class="muted">No findings recorded</td></tr>'}</tbody>
      </table>

      <h2>5. Grounded Literature Citations</h2>
      <ul class="clean-list">{cit_items or '<li class="muted">No external citations linked.</li>'}</ul>

      <h2>6. Data Quality, Verification &amp; Limitations</h2>
      <ul class="clean-list warn-list">{warn_items}</ul>
      <p class="small muted">
        Verifiers executed: {_esc(', '.join(audit.get('verifiers') or [])) or 'none'} ·
        Events logged: {_esc(audit.get('events'))} ·
        Edges in Case Graph: {_esc(audit.get('edges'))} ·
        Proposer: {_esc(audit.get('proposer') or 'KB only')}
      </p>

      <h2>7. Clinician Decision &amp; Sign-Off</h2>
      <div class="signoff-box">
        <div>{dec_html}</div>
        {f'<div class="small" style="margin-top:6px"><strong>Follow-up / Additional Note:</strong> {_esc(follow_up_note)}</div>' if follow_up_note else ''}
        <div class="sig-row">
          <div><div class="sig-line"></div><div class="small muted">Clinician Name: {_esc(clinician_name or '__________________________')}</div></div>
          <div><div class="sig-line"></div><div class="small muted">Signature &amp; Date</div></div>
        </div>
      </div>
    </section>
    """

    # --- Patient HTML section ---
    p_alerts = ""
    if p.urgent_alerts:
        p_alerts = (
            "<div class='patient-urgent'><strong>Please tell a doctor or nurse right away</strong><ul>"
            + "".join(f"<li>{_esc(a)}</li>" for a in p.urgent_alerts)
            + "</ul></div>"
        )

    p_causes = "".join(
        f"<div class='p-card'>"
        f"<div class='p-card-top'><strong>{_esc(item.plain_name)}</strong>"
        f"<span class='p-badge p-badge-{_esc(item.tone)}'>{_esc(item.likelihood_label)}</span></div>"
        f"<p>{_esc(item.what_it_means)}</p>"
        f"{'<div class=\"small\"><strong>Matches your visit:</strong> ' + _esc(', '.join(item.matching_clues)) + '</div>' if item.matching_clues else ''}"
        f"<div class='small muted' style='margin-top:4px'>{_esc(item.care_note)}</div>"
        f"</div>"
        for item in p.possible_causes
    )

    p_safety = "".join(
        f"<tr><td><strong>{_esc(s.plain_name)}</strong></td>"
        f"<td><span class='p-badge p-tone-{_esc(s.tone)}'>{_esc(s.status_label)}</span></td>"
        f"<td class='small'>{_esc(s.plain_note)}</td></tr>"
        for s in p.doctor_safety_checks
    )

    p_tests = "".join(
        f"<tr><td><strong>{_esc(t.plain_name)}</strong></td>"
        f"<td class='small'>{_esc(t.purpose)}</td>"
        f"<td class='small'>{_esc(t.how_long)}</td>"
        f"<td class='small'>{_esc(t.approx_cost)}</td></tr>"
        for t in p.suggested_tests
    )

    p_help = "".join(
        f"<li><strong>{_esc(e['title'])}:</strong> {_esc(e['detail'])}</li>"
        for e in p.when_to_get_help
    )
    p_tips = "".join(f"<li>{_esc(tip)}</li>" for tip in p.home_care_tips)
    p_clues = "".join(
        f"<li><strong>{_esc(cl['item'])}</strong> — {_esc(cl['status'])}</li>"
        for cl in p.your_reported_clues
    )

    snap = p.visit_snapshot
    patient_html = f"""
    <section class="report-sheet patient-sheet {'page-break' if audience == 'combined' else ''}">
      <div class="sheet-header patient-header">
        <div>
          <div class="eyebrow patient-eyebrow">Your Easy-to-Read Health Summary{_esc(facility_line)}</div>
          <h1>What Your Fever Visit Shows</h1>
          <div class="small muted">{_esc(snap.get('age_label'))} · {_esc(snap.get('days_with_fever'))} · {_esc(snap.get('season'))}</div>
        </div>
        <div class="tag-patient">Easy Read</div>
      </div>

      <div class="patient-banner p-status-{_esc(p.status_tone)}">
        <div class="p-banner-title">{_esc(p.status_headline)}</div>
        <div>{_esc(p.status_summary)}</div>
      </div>
      {p_alerts}

      <h2>1. Possible Reasons for Your Fever</h2>
      <p class="small muted">These are possibilities your doctor is thinking about — not a final answer yet.</p>
      {p_causes or '<p class="muted">Your doctor is still gathering details about your fever.</p>'}

      <h2>2. Important Checks Your Doctor Keeps in Mind</h2>
      <p class="small muted">Doctors always check for serious problems first, just to be safe.</p>
      <table>
        <thead><tr><th>What doctors check</th><th>Status right now</th><th>In simple words</th></tr></thead>
        <tbody>{p_safety}</tbody>
      </table>

      <h2>3. Tests Your Doctor May Suggest</h2>
      <p class="small muted">Only your doctor decides which tests you need. Times and costs are rough guides.</p>
      <table>
        <thead><tr><th>Simple test name</th><th>Why it helps</th><th>How long it takes</th><th>Rough cost</th></tr></thead>
        <tbody>{p_tests or '<tr><td colspan="4" class="muted">No tests suggested right now.</td></tr>'}</tbody>
      </table>

      <h2>4. Details From Your Visit</h2>
      <ul class="clean-list">{p_clues or '<li class="muted">No symptoms recorded yet.</li>'}</ul>

      <div class="two-col">
        <div class="help-box">
          <h3>When to Get Help Right Away</h3>
          <ul class="clean-list">{p_help}</ul>
        </div>
        <div class="tips-box">
          <h3>Simple Care Tips While You Wait</h3>
          <ul class="clean-list">{p_tips}</ul>
        </div>
      </div>

      {f'<div class="doc-note-box"><strong>Note from your doctor:</strong> {_esc(p.doctor_decision_note or follow_up_note)}</div>' if (p.doctor_decision_note or follow_up_note) else ''}
      <div class="disclaimer-box patient-disclaimer">{_esc(p.disclaimer)}</div>
    </section>
    """

    body_content = (
        clinician_html + patient_html
        if audience == "combined"
        else clinician_html
        if audience == "clinician"
        else patient_html
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>MedAgents Final Report — {_esc(report.encounter_id)}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, "Segoe UI", Roboto, sans-serif; margin: 0; padding: 24px;
          background: #eef2f6; color: #0f172a; line-height: 1.5; font-size: 13px; }}
  .report-sheet {{ max-width: 900px; margin: 0 auto 24px; background: #fff; padding: 28px 34px;
                   border-radius: 10px; box-shadow: 0 2px 12px rgba(15,23,42,.08); }}
  .patient-sheet {{ font-size: 14.5px; color: #1e293b; }}
  .sheet-header {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 16px;
                   border-bottom: 2px solid #0f172a; padding-bottom: 12px; margin-bottom: 14px; }}
  .patient-header {{ border-bottom-color: #0d9488; }}
  .eyebrow {{ font-size: 11px; text-transform: uppercase; letter-spacing: .8px; color: #475569; font-weight: 700; }}
  .patient-eyebrow {{ color: #0f766e; }}
  h1 {{ margin: 4px 0; font-size: 21px; }}
  h2 {{ margin: 18px 0 8px; font-size: 14px; text-transform: uppercase; letter-spacing: .4px;
        color: #1e3a8a; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; }}
  .patient-sheet h2 {{ text-transform: none; letter-spacing: 0; font-size: 16.5px; color: #0f766e;
                       border-bottom-color: #ccfbf1; }}
  h3 {{ margin: 0 0 6px; font-size: 14.5px; }}
  .tag-clinical {{ background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; padding: 4px 10px;
                   border-radius: 99px; font-size: 11px; font-weight: 700; white-space: nowrap; }}
  .tag-patient {{ background: #f0fdfa; color: #0f766e; border: 1px solid #99f6e4; padding: 4px 12px;
                  border-radius: 99px; font-size: 12px; font-weight: 700; white-space: nowrap; }}
  .disclaimer-box {{ background: #fffbeb; border: 1px solid #fde68a; border-radius: 6px; padding: 8px 12px;
                     font-size: 11.5px; color: #92400e; margin-bottom: 12px; }}
  .patient-disclaimer {{ background: #f8fafc; border-color: #cbd5e1; color: #475569; margin-top: 16px; }}
  .alert-danger, .patient-urgent {{ background: #fef2f2; border-left: 5px solid #b91c1c; padding: 10px 14px;
                                    border-radius: 6px; color: #991b1b; margin-bottom: 12px; }}
  .meta-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; background: #f8fafc;
                border: 1px solid #e2e8f0; border-radius: 6px; padding: 10px 12px; margin-bottom: 10px; }}
  .label {{ display: block; font-size: 10.5px; color: #64748b; text-transform: uppercase; }}
  table {{ width: 100%; border-collapse: collapse; margin-bottom: 10px; }}
  th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }}
  th {{ font-size: 11px; color: #475569; background: #f8fafc; font-weight: 700; }}
  .pill {{ display: inline-block; padding: 1px 7px; border-radius: 99px; font-size: 10.5px; font-weight: 700; }}
  .pill-red_flag, .pill-band-high {{ background: #fee2e2; color: #b91c1c; }}
  .pill-not_ruled_out, .pill-open, .pill-band-moderate {{ background: #ffedd5; color: #9a3412; }}
  .pill-ruled_out {{ background: #dcfce7; color: #166534; }}
  .pill-band-low {{ background: #e0f2fe; color: #075985; }}
  .pill-band-very_low, .pill-band-unscored {{ background: #f1f5f9; color: #475569; }}
  .p-card {{ border: 1px solid #ccfbf1; background: #f0fdfa; border-radius: 8px; padding: 10px 14px; margin-bottom: 8px; }}
  .p-card-top {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 4px; }}
  .p-badge {{ display: inline-block; padding: 2px 9px; border-radius: 99px; font-size: 11.5px; font-weight: 700; }}
  .p-badge-strong, .p-tone-urgent {{ background: #fee2e2; color: #991b1b; }}
  .p-badge-medium, .p-tone-watching {{ background: #fef3c7; color: #92400e; }}
  .p-badge-light {{ background: #e0f2fe; color: #075985; }}
  .p-badge-minimal {{ background: #e2e8f0; color: #334155; }}
  .p-tone-clear {{ background: #dcfce7; color: #166534; }}
  .patient-banner {{ border-radius: 8px; padding: 12px 16px; margin-bottom: 12px; }}
  .p-status-urgent {{ background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }}
  .p-status-attention {{ background: #f0fdfa; border: 1px solid #99f6e4; color: #134e4a; }}
  .p-status-calm {{ background: #f0fdf4; border: 1px solid #bbf7d0; color: #14532d; }}
  .p-banner-title {{ font-weight: 800; font-size: 16px; margin-bottom: 2px; }}
  .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 14px; }}
  .help-box {{ background: #fef2f2; border: 1px solid #fecaca; border-radius: 8px; padding: 12px; }}
  .help-box h3 {{ color: #991b1b; }}
  .tips-box {{ background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 12px; }}
  .tips-box h3 {{ color: #166534; }}
  .doc-note-box {{ background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; padding: 10px 14px; margin-top: 12px; }}
  .clean-list {{ margin: 4px 0 0; padding-left: 18px; }}
  .clean-list li {{ margin-bottom: 4px; }}
  .warn-list li {{ color: #92400e; }}
  .quote {{ border-left: 3px solid #1d4ed8; padding-left: 8px; margin-top: 2px; color: #334155; font-size: 11.5px; }}
  .signoff-box {{ border: 1px solid #cbd5e1; border-radius: 6px; padding: 12px 14px; background: #f8fafc; }}
  .sig-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 28px; margin-top: 28px; }}
  .sig-line {{ border-bottom: 1px solid #475569; margin-bottom: 4px; }}
  .small {{ font-size: 11.5px; }}
  .muted {{ color: #64748b; }}
  .mono {{ font-family: ui-monospace, Menlo, monospace; font-size: 11.5px; }}
  .print-bar {{ max-width: 900px; margin: 0 auto 14px; display: flex; justify-content: flex-end; gap: 8px; }}
  .print-btn {{ padding: 8px 16px; border: 0; border-radius: 6px; background: #1d4ed8; color: #fff;
                font-weight: 700; cursor: pointer; }}
  @media print {{
    body {{ background: #fff; padding: 0; }}
    .print-bar {{ display: none; }}
    .report-sheet {{ box-shadow: none; margin: 0; max-width: none; padding: 12px 18px; border-radius: 0; }}
    .page-break {{ page-break-before: always; }}
  }}
  @media (max-width: 720px) {{ .meta-grid, .two-col, .sig-row {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
  <div class="print-bar">
    <button class="print-btn" onclick="window.print()">Print / Save as PDF</button>
  </div>
  {body_content}
</body>
</html>"""
