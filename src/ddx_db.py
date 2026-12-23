"""DDX-Prototype Database Engine (DDXPlus 49 conditions × 223 evidences + 15 sample patients).

Source: https://github.com/kusuma-gowda446/DDX-Prototype (bundled offline in data/ddx_prototype/).

Honesty & Safety Notice:
- DDXPlus `release_conditions.json` and `release_evidences.json` provide synthetic condition-symptom
  and antecedent definitions, ICD-10 IDs, and severity levels (1=most urgent .. 5=least).
- They do NOT supply calibrated clinical likelihood ratios or regional priors.
- Match scores computed here are transparent IDF-weighted evidence overlap scores strictly for
  research & educational decision-support demonstrations. Not for autonomous clinical use.
- Reference diagnoses from `sample_data/reference_diagnoses.csv` are kept strictly separate as
  evaluation metadata and NEVER inserted into patient findings.
"""

from __future__ import annotations

import csv
import html
import json
import math
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.ddx_integrity import EXPOSURE_GATES, DDXCitationStore, build_bias_audit

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DDX_DIR = ROOT / "data" / "ddx_prototype"

# ---------------------------------------------------------------------------
# Plain-language map for ALL 49 DDXPlus conditions (zero jargon for patients)
# ---------------------------------------------------------------------------

DDX_CONDITION_PLAIN: dict[str, dict[str, str]] = {
    "Acute COPD exacerbation / infection": {
        "name": "Flare-up of long-term lung trouble",
        "what_it_means": "Swelling or infection in already sensitive airways, making breathing harder than usual.",
        "care_note": "Doctors check your breathing and oxygen level closely and may adjust inhalers or medicine.",
    },
    "Acute dystonic reactions": {
        "name": "Sudden muscle spasm from a medicine reaction",
        "what_it_means": "Unexpected stiff or twisting muscle movements, often caused by a medicine.",
        "care_note": "Doctors can ease these spasms quickly once they know what medicines were taken.",
    },
    "Acute laryngitis": {
        "name": "Swollen voice box (hoarse voice)",
        "what_it_means": "Irritation of the voice box causing a raspy voice, sore throat, or cough.",
        "care_note": "Resting your voice, warm fluids, and gentle care usually help it settle.",
    },
    "Acute otitis media": {
        "name": "Middle ear infection",
        "what_it_means": "Fluid and germ irritation behind the eardrum, often causing ear pain or fever.",
        "care_note": "A doctor can look inside the ear and decide if medicine is needed.",
    },
    "Acute pulmonary edema": {
        "name": "Fluid build-up in the lungs",
        "what_it_means": "Extra fluid in the air spaces of the lungs that makes breathing very hard.",
        "care_note": "This needs quick, in-person medical care right away.",
    },
    "Acute rhinosinusitis": {
        "name": "Short-term sinus infection",
        "what_it_means": "Swelling or infection in the air spaces behind your face and nose, causing pressure or congestion.",
        "care_note": "Steam, fluids, and doctor advice help relieve pressure and congestion.",
    },
    "Allergic sinusitis": {
        "name": "Allergy-related stuffy nose and sinuses",
        "what_it_means": "Your nose and face react to dust, pollen, or smoke with sneezing, itching, or stuffiness.",
        "care_note": "Avoiding triggers and gentle allergy options recommended by a doctor can help.",
    },
    "Anaphylaxis": {
        "name": "Severe sudden allergic reaction",
        "what_it_means": "A fast, strong allergy response affecting breathing, swelling, or blood pressure.",
        "care_note": "Needs emergency help immediately.",
    },
    "Anemia": {
        "name": "Low red blood cells",
        "what_it_means": "Fewer oxygen-carrying cells in the blood, which can make you feel tired, weak, or pale.",
        "care_note": "A simple blood check confirms this and helps find the right treatment.",
    },
    "Atrial fibrillation": {
        "name": "Uneven or fluttering heartbeat",
        "what_it_means": "The top part of the heart beats out of its steady rhythm.",
        "care_note": "Doctors check your pulse and heart tracing to keep your heart safe.",
    },
    "Boerhaave": {
        "name": "Serious tear in the food pipe",
        "what_it_means": "A rare emergency tear in the swallowing tube, often after severe throwing up.",
        "care_note": "Needs urgent hospital care right away.",
    },
    "Bronchiectasis": {
        "name": "Long-term widened airways",
        "what_it_means": "Air tubes in the lungs stay stretched, making it easier for mucus and germs to build up.",
        "care_note": "Doctors focus on clearing mucus gently and treating flare-ups early.",
    },
    "Bronchiolitis": {
        "name": "Chest virus in small airways",
        "what_it_means": "Swelling in the tiny breathing tubes of the lungs, causing cough or whistling breath.",
        "care_note": "Fluids, rest, and checking breathing comfort are the main steps.",
    },
    "Bronchitis": {
        "name": "Chest cold (swollen breathing tubes)",
        "what_it_means": "Irritation of the main air tubes bringing mucus and a nagging cough.",
        "care_note": "Most cases ease with rest, warm fluids, and time.",
    },
    "Bronchospasm / acute asthma exacerbation": {
        "name": "Sudden airway tightening (asthma flare)",
        "what_it_means": "The air tubes squeeze tight, causing wheezing, chest tightness, or short breath.",
        "care_note": "Fast-relief breathing medicine from a doctor opens the airways.",
    },
    "Chagas": {
        "name": "Bug-bite travel infection",
        "what_it_means": "An infection mainly caught in parts of Central or South America.",
        "care_note": "Doctors ask about travel before checking for this.",
    },
    "Chronic rhinosinusitis": {
        "name": "Long-lasting sinus stuffiness",
        "what_it_means": "Ongoing swelling inside the nose and sinus spaces lasting many weeks.",
        "care_note": "Regular saline rinses and a doctor's care plan help keep airways clear.",
    },
    "Cluster headache": {
        "name": "Severe one-sided headache bursts",
        "what_it_means": "Very strong pain usually around one eye that comes in waves.",
        "care_note": "Doctors can suggest fast, targeted ways to ease these attacks.",
    },
    "Croup": {
        "name": "Swollen upper airway with barking cough",
        "what_it_means": "A viral infection causing a tight, barking cough and noisy breathing.",
        "care_note": "Needs quick review if breathing sounds noisy at rest.",
    },
    "Ebola": {
        "name": "Serious rare viral fever (outbreak exposure)",
        "what_it_means": "A rare but severe virus linked to travel or close contact in outbreak areas.",
        "care_note": "Doctors always check travel and exposure history first to rule this out.",
    },
    "Epiglottitis": {
        "name": "Serious swelling at the back of the throat",
        "what_it_means": "Swelling of the small flap covering the windpipe, which can make swallowing or breathing hard.",
        "care_note": "Needs urgent hospital evaluation right away.",
    },
    "GERD": {
        "name": "Acid reflux (heartburn)",
        "what_it_means": "Stomach acid rises up into the food tube, causing burning in the chest or sour taste.",
        "care_note": "Smaller meals, not lying flat right after eating, and doctor-guided relief can help.",
    },
    "Guillain-Barré syndrome": {
        "name": "Rare sudden nerve-weakness condition",
        "what_it_means": "The body's defense system temporarily irritates the nerves, causing tingling or weakness.",
        "care_note": "Doctors check strength and reflexes carefully and treat it early in hospital.",
    },
    "HIV (initial infection)": {
        "name": "Early HIV viral illness",
        "what_it_means": "The first flu-like stage of HIV, which can bring fever, sore throat, or tiredness.",
        "care_note": "A simple, private blood test gives clear answers.",
    },
    "Influenza": {
        "name": "Flu (seasonal virus)",
        "what_it_means": "A common virus that causes sudden fever, chills, body aches, cough, and tiredness.",
        "care_note": "Rest, plenty of fluids, and early doctor advice help recovery.",
    },
    "Inguinal hernia": {
        "name": "Groin bulge (tissue pushing through)",
        "what_it_means": "A weak spot in the lower belly wall allowing soft tissue to bulge near the groin.",
        "care_note": "A doctor examines the area and advises on safe next steps.",
    },
    "Larygospasm": {
        "name": "Sudden brief throat-muscle tightening",
        "what_it_means": "The vocal cords squeeze shut briefly, causing sudden trouble pulling air in.",
        "care_note": "Needs fast medical review if breathing feels blocked.",
    },
    "Localized edema": {
        "name": "Swelling in one area of the body",
        "what_it_means": "Extra fluid puffing up a specific spot like a leg, ankle, hand, or face.",
        "care_note": "Doctors check the cause of swelling to rule out circulation or allergy issues.",
    },
    "Myasthenia gravis": {
        "name": "Muscle-tiring nerve signal condition",
        "what_it_means": "Messages between nerves and muscles weaken, causing tired eyelids, double vision, or weakness.",
        "care_note": "Doctors run gentle strength and blood checks to confirm.",
    },
    "Myocarditis": {
        "name": "Heart muscle swelling",
        "what_it_means": "Irritation of the heart muscle, often after a virus, causing chest discomfort or fast heartbeat.",
        "care_note": "Needs prompt evaluation with a heart check and blood tests.",
    },
    "PSVT": {
        "name": "Sudden very fast heartbeat",
        "what_it_means": "The heart suddenly races in a steady fast beat and then often slows back down.",
        "care_note": "A quick heart tracing during an episode helps confirm and treat it.",
    },
    "Pancreatic neoplasm": {
        "name": "Growth in the pancreas",
        "what_it_means": "An unusual growth in an organ behind the stomach that doctors check with scans if warning signs appear.",
        "care_note": "Early scans and specialist review give the clearest answers.",
    },
    "Panic attack": {
        "name": "Sudden wave of strong fear or stress",
        "what_it_means": "A sudden rush of stress hormones causing racing heart, fast breathing, sweating, or dizziness.",
        "care_note": "Doctors rule out physical causes first, then help with calm breathing and support.",
    },
    "Pericarditis": {
        "name": "Swelling around the heart lining",
        "what_it_means": "Irritation of the thin sac around the heart, causing sharp chest pain that eases when leaning forward.",
        "care_note": "Doctors listen to your heart and run a quick tracing to confirm.",
    },
    "Pneumonia": {
        "name": "Lung infection",
        "what_it_means": "Infection deep inside the air sacs of the lungs, often bringing fever, cough, and short breath.",
        "care_note": "Doctors listen to your chest, check oxygen, and start the right medicine early.",
    },
    "Possible NSTEMI / STEMI": {
        "name": "Possible heart attack (blocked blood flow)",
        "what_it_means": "Reduced blood flow to the heart muscle causing chest pressure, sweat, or arm/jaw pain.",
        "care_note": "This is a top emergency — get urgent medical help right away.",
    },
    "Pulmonary embolism": {
        "name": "Blood clot in the lung",
        "what_it_means": "A clot blocking blood flow in a lung vessel, causing sudden short breath or sharp chest pain.",
        "care_note": "Needs immediate hospital checks and fast care.",
    },
    "Pulmonary neoplasm": {
        "name": "Growth in the lung",
        "what_it_means": "An unusual spot or growth in the lung that doctors check carefully with chest pictures.",
        "care_note": "Only scans and specialist checks can confirm what a spot is.",
    },
    "SLE": {
        "name": "Long-term body-defense condition (lupus)",
        "what_it_means": "When the body's defense system becomes overactive and causes joint aches, rashes, or tiredness.",
        "care_note": "Doctors check blood markers over time before confirming this.",
    },
    "Sarcoidosis": {
        "name": "Small clusters of swelling in organs",
        "what_it_means": "Tiny harmless-looking bumps of irritation, most often inside the lungs or skin.",
        "care_note": "Doctors use chest pictures and simple follow-up checks to evaluate it.",
    },
    "Scombroid food poisoning": {
        "name": "Fish-related flushing allergy reaction",
        "what_it_means": "A sudden reaction shortly after eating spoiled fish, causing flushed skin, headache, or hives.",
        "care_note": "Usually settles well with fast medical allergy care.",
    },
    "Spontaneous pneumothorax": {
        "name": "Collapsed lung (trapped air leak)",
        "what_it_means": "Air leaks into the space outside the lung, causing sudden sharp chest pain and short breath.",
        "care_note": "Needs prompt hospital check with a chest picture.",
    },
    "Spontaneous rib fracture": {
        "name": "Cracked rib bone",
        "what_it_means": "A small crack in a rib (sometimes after heavy coughing) causing sharp pain when breathing or moving.",
        "care_note": "A doctor checks comfort, breathing depth, and decides if a picture is needed.",
    },
    "Stable angina": {
        "name": "Heart tightness during effort",
        "what_it_means": "Temporary chest tightness when walking fast or exercising that eases with rest.",
        "care_note": "Doctors run planned heart checks to keep your heart blood flow healthy.",
    },
    "Tuberculosis": {
        "name": "TB (slow lung germ infection)",
        "what_it_means": "A slow-growing germ infection that often causes lasting cough, night sweats, fever, or weight loss.",
        "care_note": "Special cough/chest checks find it early, and medicine cures it.",
    },
    "URTI": {
        "name": "Common cold or throat virus",
        "what_it_means": "A mild virus in the nose or throat causing runny nose, sneezing, sore throat, or cough.",
        "care_note": "Rest, warm drinks, and gentle home care usually help it pass in days.",
    },
    "Unstable angina": {
        "name": "Worsening chest tightness (needs quick check)",
        "what_it_means": "Chest pressure happening even at rest or getting stronger — a warning sign for heart blood flow.",
        "care_note": "Needs urgent hospital evaluation right away.",
    },
    "Viral pharyngitis": {
        "name": "Viral sore throat",
        "what_it_means": "Swelling at the back of the throat caused by an everyday virus.",
        "care_note": "Warm liquids, lozenges, and rest ease the soreness while it heals.",
    },
    "Whooping cough": {
        "name": "Heavy coughing-spell infection",
        "what_it_means": "A germ infection causing long fits of coughing that leave you catching your breath.",
        "care_note": "A doctor can test for it and prescribe medicine early.",
    },
}

# Mapping normalized sample_data symptom concepts -> VERIFIED exact DDXPlus E_* codes
CONCEPT_TO_DDX: dict[str, list[str]] = {
    "fever": ["E_91"],
    "cough": ["E_201"],
    "sore_throat": ["E_97"],
    "runny_nose": ["E_181"],
    "nasal_congestion": ["E_181"],
    "shortness_of_breath": ["E_66"],
    "exertional_breathlessness": ["E_64", "E_66"],
    "wheeze": ["E_214"],
    "mild_wheeze": ["E_214"],
    "chest_pain": ["E_53", "E_14"],
    "chest_discomfort": ["E_53"],
    "chest_tightness": ["E_53"],
    "headache": ["E_53"],
    "nausea": ["E_148"],
    "vomiting": ["E_211"],
    "diarrhea": ["E_51"],
    "abdominal_cramps": ["E_53"],
    "heartburn": ["E_173"],
    "acid_regurgitation": ["E_173"],
    "fatigue": ["E_89", "E_175"],
    "reduced_energy": ["E_88", "E_89"],
    "poor_sleep": ["E_89"],
    "dizziness": ["E_76"],
    "leg_swelling": ["E_151", "E_152"],
    "myalgia": ["E_144"],
    "muscle_tenderness": ["E_144"],
    "joint_pain": ["E_53"],
    "itchy_eyes": ["E_170", "E_169"],
    "eye_irritation": ["E_74", "E_127"],
    "eye_discharge": ["E_127"],
    "night_sweats": ["E_50"],
    "appetite_loss": ["E_174"],
    "dry_skin": ["E_129"],
    "itchy_skin": ["E_129"],
    "pallor": ["E_154"],
    "urinary_pain": ["E_53"],
    "low_back_pain": ["E_53"],
}

# Text-keyword matching against common symptom words -> VERIFIED exact DDXPlus E_* codes
KEYWORD_TO_DDX: list[tuple[str, str]] = [
    ("fever", "E_91"),
    ("chill", "E_94"),
    ("shiver", "E_94"),
    ("cough", "E_201"),
    ("shortness of breath", "E_66"),
    ("breathless", "E_64"),
    ("dyspnea", "E_66"),
    ("wheez", "E_214"),
    ("hoarse", "E_212"),
    ("sore throat", "E_97"),
    ("runny nose", "E_181"),
    ("rhinorrhea", "E_181"),
    ("nasal congestion", "E_181"),
    ("stuffy nose", "E_181"),
    ("itchy eyes", "E_170"),
    ("itchy nose", "E_169"),
    ("chest pain", "E_14"),
    ("nausea", "E_148"),
    ("vomit", "E_211"),
    ("diarrhea", "E_51"),
    ("loose stool", "E_51"),
    ("heartburn", "E_173"),
    ("acid reflux", "E_173"),
    ("regurgitation", "E_173"),
    ("gerd", "E_125"),
    ("fatigue", "E_89"),
    ("tired", "E_88"),
    ("dizz", "E_76"),
    ("rash", "E_129"),
    ("sweat", "E_50"),
    ("pale", "E_154"),
    ("faint", "E_159"),
    ("unconscious", "E_159"),
    ("muscle ache", "E_144"),
    ("muscle pain", "E_144"),
    ("myalgia", "E_144"),
    ("body ache", "E_144"),
    ("palpitation", "E_155"),
    ("racing heart", "E_155"),
    ("smoke", "E_79"),
    ("asthma", "E_124"),
    ("copd", "E_123"),
    ("swell", "E_151"),
    ("weight loss", "E_174"),
]

# Plain-language fallback sanitizer for patient-facing text
_PATIENT_JARGON_FIX: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bantecedent(s)?\b", re.I), "past health detail"),
    (re.compile(r"\bexacerbation\b", re.I), "flare-up"),
    (re.compile(r"\bsputum\b", re.I), "mucus"),
    (re.compile(r"\bcolored or more abundant\b", re.I), "yellow, green, or extra"),
    (re.compile(r"\babundant\b", re.I), "extra"),
    (re.compile(r"\blymph nodes\b", re.I), "small lumps in your neck, armpit, or groin"),
    (re.compile(r"\binvoluntary weight loss\b", re.I), "losing weight without trying"),
    (re.compile(r"\bphysical exertion\b", re.I), "exercise or moving around"),
    (re.compile(r"\band alleviated\b", re.I), "and feel better"),
    (re.compile(r"\balleviated\b", re.I), "feels better"),
    (re.compile(r"\bprominent\b", re.I), "worse"),
    (re.compile(r"\bdiffuse \(widespread\)\s*", re.I), "all-over "),
    (re.compile(r"\bdiffuse\b", re.I), "all-over"),
    (re.compile(r"\bsignificantly increased\b", re.I), "a lot more"),
    (re.compile(r"\bmedications\b", re.I), "medicines"),
    (re.compile(r"\bmedication\b", re.I), "medicine"),
    (
        re.compile(r"\bchronic obstructive pulmonary disease\s*\([^)]*\)", re.I),
        "long-term lung problem",
    ),
    (re.compile(r"\bchronic obstructive pulmonary disease\b", re.I), "long-term lung problem"),
    (re.compile(r"\bangina\s*\([^)]*\)", re.I), "chest pain"),
    (re.compile(r"\bangina\b", re.I), "chest pain"),
    (re.compile(r"\bvaccinations\b", re.I), "vaccines"),
    (re.compile(r"\bimmunocompromised\b|\bimmunosuppressed\b", re.I), "low body defenses"),
    (re.compile(r"\bdyspnea\b", re.I), "shortness of breath"),
    (re.compile(r"\brhinorrhea\b", re.I), "runny nose"),
    (re.compile(r"\bmyalgia\b", re.I), "muscle aches"),
    (re.compile(r"\barthralgia\b", re.I), "joint aches"),
    (re.compile(r"\bphotophobia\b", re.I), "eyes hurt in bright light"),
    (re.compile(r"\bdysuria\b", re.I), "burning when passing urine"),
    (re.compile(r"\bedema\b", re.I), "swelling"),
    (re.compile(r"\bpallor\b", re.I), "pale skin"),
    (re.compile(r"\bwheezing\b", re.I), "whistling breath"),
    (re.compile(r"\binsomnia\b", re.I), "trouble sleeping"),
    (re.compile(r"\bdiaphoresis\b", re.I), "heavy sweating"),
    (re.compile(r"\bhemoptysis\b", re.I), "coughing up blood"),
    (re.compile(r"\bsyncope\b", re.I), "fainting"),
    (re.compile(r"\bpalpitations\b", re.I), "racing or fluttering heartbeat"),
    (re.compile(r"\bstridor\b", re.I), "noisy tight breathing"),
    (re.compile(r"\bcyanosis\b", re.I), "bluish lips or fingertips"),
    (re.compile(r"\bhemorrhag\w*\b", re.I), "heavy bleeding"),
    (re.compile(r"\btachycardi\w*\b", re.I), "fast heartbeat"),
    (re.compile(r"\bhypotension\b", re.I), "very low blood pressure"),
    (re.compile(r"\bhypertension\b", re.I), "high blood pressure"),
    (re.compile(r"\bURTI\b"), "common cold or throat virus"),
    (re.compile(r"\bGERD\b"), "acid reflux"),
    (re.compile(r"\bCOPD\b"), "long-term lung condition"),
    (re.compile(r"\bNSTEMI\s*/\s*STEMI\b|\bSTEMI\b|\bNSTEMI\b", re.I), "heart attack"),
    (re.compile(r"\bPSVT\b"), "sudden fast heartbeat"),
    (re.compile(r"\bSLE\b"), "long-term immune condition"),
    (re.compile(r"\bICD-?10\b", re.I), "code"),
    (re.compile(r"\bSNOMED(?:-CT)?\b", re.I), "record"),
    (re.compile(r"\bLOINC\b", re.I), "lab code"),
    (re.compile(r"\bCRP\b"), "swelling blood marker"),
    (re.compile(r"\bWBC\b"), "germ-fighting blood cells"),
    (re.compile(r"\bTSH\b"), "thyroid blood check"),
    (re.compile(r"\bSpO2\b", re.I), "blood oxygen"),
    (re.compile(r"\bplatelets?\b", re.I), "blood-clotting cells"),
    (re.compile(r"\bhemogl?obin\b", re.I), "oxygen-carrying blood level"),
    (re.compile(r"\s*\(finding\)|\s*\(disorder\)", re.I), ""),
    (re.compile(r"\s{2,}"), " "),
]

PATIENT_EMERGENCY_SIGNS: list[dict[str, str]] = [
    {
        "title": "Chest pressure, tightness, or pain",
        "detail": "Especially if it spreads to your arm, neck, jaw, or back, or comes with sweating.",
    },
    {
        "title": "Trouble breathing or bluish lips",
        "detail": "Gasping for air, unable to speak full sentences, or noisy breathing.",
    },
    {
        "title": "Sudden swelling of face, lips, or throat",
        "detail": "Or hives spreading fast after a food, sting, or new medicine.",
    },
    {
        "title": "Fainting, confusion, or sudden weakness",
        "detail": "Passing out, trouble waking up, or new weakness in legs or arms.",
    },
    {
        "title": "Coughing or vomiting blood",
        "detail": "Or severe sudden belly/chest pain that will not ease.",
    },
]

PATIENT_HOME_TIPS: list[str] = [
    "Drink plenty of clean fluids (water, warm soup, or salt-sugar drinks) unless your doctor advised otherwise.",
    "Rest and give your body time to recover while tracking how your symptoms change.",
    "Keep a short list of every medicine, inhaler, or supplement you use to show your doctor.",
    "Ask your doctor before starting any new pain, fever, or allergy medicine.",
    "Get checked right away if any symptom suddenly gets worse instead of better.",
]


# Everyday 2–4 word symptom names for the Patient Dashboard "Why:" line
SIMPLE_EVIDENCE_LABEL: dict[str, str] = {
    "E_91": "fever",
    "E_201": "cough",
    "E_203": "strong coughing fits",
    "E_97": "sore throat",
    "E_181": "runny or stuffy nose",
    "E_182": "yellow or green nose mucus",
    "E_66": "trouble breathing",
    "E_64": "getting out of breath easily",
    "E_214": "wheezing when breathing out",
    "E_212": "hoarse voice",
    "E_53": "pain",
    "E_14": "chest pain",
    "E_173": "heartburn",
    "E_148": "feeling sick to your stomach",
    "E_211": "throwing up",
    "E_51": "loose stools",
    "E_89": "feeling very tired",
    "E_88": "being too tired for daily tasks",
    "E_175": "tiredness and body aches",
    "E_144": "body and muscle aches",
    "E_76": "feeling dizzy",
    "E_82": "feeling faint or dizzy",
    "E_151": "swelling",
    "E_50": "heavy sweating",
    "E_154": "pale skin",
    "E_170": "itchy eyes",
    "E_169": "itchy nose or throat",
    "E_127": "watery eyes",
    "E_74": "red eyes",
    "E_129": "skin rash or redness",
    "E_174": "weight loss or low appetite",
    "E_162": "losing weight without trying",
    "E_94": "chills or shivers",
    "E_77": "coughing up extra mucus",
    "E_45": "coughing up blood",
    "E_155": "fast or jumpy heartbeat",
    "E_159": "fainting",
    "E_79": "smoking",
    "E_191": "past smoking",
    "E_124": "asthma",
    "E_123": "long-term lung problem",
    "E_125": "acid reflux before",
    "E_104": "high blood pressure",
    "E_105": "past heart problem or chest pain",
    "E_69": "diabetes",
    "E_204": "recent travel abroad",
    "E_41": "being around someone who is sick",
    "E_73": "contact with a serious outbreak illness",
    "E_9": "swollen lumps in neck or armpits",
    "E_209": "up-to-date vaccines",
    "E_219": "symptoms worse at night",
    "E_218": "symptoms worse when moving around",
    "E_48": "living with 4 or more people",
}

SIMPLE_QUESTION_TEXT: dict[str, str] = {
    "E_9": "Do you have any swollen or sore lumps in your neck, armpit, or groin?",
    "E_162": "Have you lost weight lately without trying?",
    "E_82": "Do you feel dizzy or like you might faint?",
    "E_151": "Do you have swelling anywhere on your body?",
    "E_123": "Do you have a long-term lung problem?",
    "E_209": "Are your vaccines up to date?",
    "E_219": "Do your symptoms feel worse at night?",
    "E_48": "Do you live with 4 or more people?",
    "E_105": "Have you ever had a heart problem or chest pain before?",
    "E_218": "Do your symptoms get worse when you move around and feel better when you rest?",
    "E_104": "Do you have high blood pressure?",
    "E_191": "Did you used to smoke?",
    "E_69": "Do you have diabetes?",
    "E_50": "Have you been sweating a lot more than usual?",
    "E_77": "Are you coughing up thick, yellow, or green mucus?",
    "E_144": "Do your muscles hurt all over?",
    "E_94": "Have you had chills or shivering?",
    "E_204": "Have you traveled to another country in the last month?",
    "E_41": "Have you been close to someone with the same symptoms?",
    "E_79": "Do you smoke?",
    "E_124": "Do you have asthma or use an inhaler?",
    "E_125": "Have you had heartburn or acid reflux before?",
    "E_173": "Do you feel burning moving up from your stomach to your throat?",
    "E_214": "Do you hear a whistling sound when you breathe out?",
    "E_45": "Have you coughed up any blood?",
    "E_155": "Does your heart feel like it is racing or skipping beats?",
}


def _patient_question(code: str, fallback: str) -> str:
    if code in SIMPLE_QUESTION_TEXT:
        return SIMPLE_QUESTION_TEXT[code]
    return _plain_text(fallback)


def _patient_clue_for_code(code: str, raw_label: str) -> str:
    if code in SIMPLE_EVIDENCE_LABEL:
        return SIMPLE_EVIDENCE_LABEL[code]
    txt = _plain_text(raw_label)
    txt = re.sub(r"\s*\([^)]*\)", "", txt).strip().lower()
    txt = txt.replace("…", "").strip(" ,;.")
    for bad_prefix in (
        "noticed any new ",
        "noticed a ",
        "noticed ",
        "experiencing ",
        "felt or measured ",
        "a ",
        "an ",
    ):
        if txt.startswith(bad_prefix):
            txt = txt[len(bad_prefix) :]
    return txt.strip()


def _plain_text(txt: str) -> str:
    out = (txt or "").strip()
    for pat, repl in _PATIENT_JARGON_FIX:
        out = pat.sub(repl, out)
    return out.strip()


def plain_condition_info(name: str) -> dict[str, str]:
    info = DDX_CONDITION_PLAIN.get(name)
    if info:
        return info
    clean = _plain_text(name)
    return {
        "name": clean,
        "what_it_means": f"Your doctor may consider {clean.lower()} based on the symptoms you shared.",
        "care_note": "Talk with your doctor about whether a simple check or exam is helpful.",
    }


def _short_evidence_label(question_en: str) -> str:
    """Turn a DDXPlus question into a concise clinical label."""
    q = (question_en or "").strip().rstrip("?.:")
    for prefix in (
        "Do you have ",
        "Have you ever had ",
        "Have you had ",
        "Have you ",
        "Did you have ",
        "Did you ",
        "Are you ",
        "Is your ",
        "Is there ",
        "Do you feel ",
        "Do you suffer from ",
        "Does the ",
    ):
        if q.lower().startswith(prefix.lower()):
            q = q[len(prefix) :]
            break
    if len(q) > 78:
        q = q[:75].rstrip() + "…"
    return q[:1].upper() + q[1:] if q else "Clinical finding"


# ---------------------------------------------------------------------------
# Pydantic Models
# ---------------------------------------------------------------------------


class DDXAnalyzeRequest(BaseModel):
    patient_id: str | None = None
    display_label: str = ""
    age: int | None = 35
    sex: str = "other_or_not_recorded"
    free_text: str = ""
    evidence_answers: dict[str, Literal["present", "absent", "unknown"]] = Field(
        default_factory=dict
    )
    selected_values: dict[str, list[str]] = Field(default_factory=dict)
    vitals: dict[str, float | None] = Field(default_factory=dict)
    top_k: int = 10
    actor: Literal["clinician", "patient", "sample_data"] = "clinician"


# ---------------------------------------------------------------------------
# Database Loader & Engine
# ---------------------------------------------------------------------------


class DDXPrototypeDB:
    """In-memory read-only loader over bundled DDX-Prototype database files."""

    def __init__(self, data_dir: Path = DEFAULT_DDX_DIR) -> None:
        self.data_dir = data_dir
        ddx_dir = data_dir / "ddxplus"
        sample_dir = data_dir / "sample_data"

        self.conditions: dict[str, dict[str, Any]] = json.loads(
            (ddx_dir / "release_conditions.json").read_text(encoding="utf-8")
        )
        self.evidences: dict[str, dict[str, Any]] = json.loads(
            (ddx_dir / "release_evidences.json").read_text(encoding="utf-8")
        )

        # Document frequency for IDF specificity weighting (computed purely from DB structure)
        self._ev_df: dict[str, int] = {}
        self._cond_all_evs: dict[str, set[str]] = {}
        for cname, cdata in self.conditions.items():
            syms = set((cdata.get("symptoms") or {}).keys())
            ants = set((cdata.get("antecedents") or {}).keys())
            combined = syms | ants
            self._cond_all_evs[cname] = combined
            for code in combined:
                self._ev_df[code] = self._ev_df.get(code, 0) + 1

        self._n_conditions = max(1, len(self.conditions))
        self.citations = DDXCitationStore()

        # Load sample_data tables if present
        self.patients: dict[str, dict[str, Any]] = {}
        self.encounters: dict[str, dict[str, Any]] = {}
        self.symptoms_by_patient: dict[str, list[dict[str, str]]] = {}
        self.labs_by_patient: dict[str, list[dict[str, str]]] = {}
        self.vitals_by_patient: dict[str, dict[str, str]] = {}
        self.history_by_patient: dict[str, dict[str, str]] = {}
        self.meds_by_patient: dict[str, list[dict[str, str]]] = {}
        self.reference_dx: dict[str, dict[str, str]] = {}
        self.symptom_mappings: dict[str, dict[str, str]] = {}

        if sample_dir.exists():
            self._load_csvs(sample_dir)

    def _read_csv(self, path: Path) -> list[dict[str, str]]:
        if not path.exists():
            return []
        with path.open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def _load_csvs(self, sample_dir: Path) -> None:
        for row in self._read_csv(sample_dir / "patients.csv"):
            self.patients[row["patient_id"]] = row
        for row in self._read_csv(sample_dir / "encounters.csv"):
            self.encounters[row["patient_id"]] = row
        for row in self._read_csv(sample_dir / "symptoms_normalized.csv"):
            self.symptoms_by_patient.setdefault(row["patient_id"], []).append(row)
        for row in self._read_csv(sample_dir / "lab_results.csv"):
            self.labs_by_patient.setdefault(row["patient_id"], []).append(row)
        for row in self._read_csv(sample_dir / "vitals.csv"):
            self.vitals_by_patient[row["patient_id"]] = row
        for row in self._read_csv(sample_dir / "medical_history.csv"):
            self.history_by_patient[row["patient_id"]] = row
        for row in self._read_csv(sample_dir / "medications.csv"):
            self.meds_by_patient.setdefault(row["patient_id"], []).append(row)
        # Kept strictly separate for evaluation metadata ONLY — never fed into reasoning
        for row in self._read_csv(sample_dir / "reference_diagnoses.csv"):
            self.reference_dx[row["patient_id"]] = row
        for row in self._read_csv(sample_dir / "mappings" / "symptoms_snomed_mapping.csv"):
            self.symptom_mappings[row["original_display"]] = row

    def _idf(self, code: str) -> float:
        df = self._ev_df.get(code, 0)
        return math.log((self._n_conditions + 1.0) / (df + 1.0)) + 1.0

    def meta(self) -> dict[str, Any]:
        severity_counts: dict[str, int] = {}
        for c in self.conditions.values():
            s = str(c.get("severity", "unknown"))
            severity_counts[s] = severity_counts.get(s, 0) + 1
        return {
            "source_repo": "https://github.com/kusuma-gowda446/DDX-Prototype",
            "database_name": "DDX-Prototype (DDXPlus + structured adult sample)",
            "conditions_count": len(self.conditions),
            "evidences_count": len(self.evidences),
            "symptoms_count": sum(1 for e in self.evidences.values() if not e.get("is_antecedent")),
            "antecedents_count": sum(1 for e in self.evidences.values() if e.get("is_antecedent")),
            "sample_patients_count": len(self.patients),
            "severity_counts": severity_counts,
            "score_disclaimer": (
                "DDXPlus defines condition–symptom links, ICD-10 IDs, and severity (1–5), "
                "not calibrated clinical likelihood ratios or regional priors. Scores reflect "
                "specificity-weighted evidence match only."
            ),
        }

    def list_conditions(
        self, search: str = "", severity: int | None = None
    ) -> list[dict[str, Any]]:
        q = search.strip().lower()
        out = []
        for name, c in sorted(
            self.conditions.items(),
            key=lambda kv: (kv[1].get("severity", 5), kv[0]),
        ):
            sev = int(c.get("severity", 5))
            if severity is not None and sev != severity:
                continue
            icd = c.get("icd10-id", "")
            plain = plain_condition_info(name)
            if q and not (q in name.lower() or q in icd.lower() or q in plain["name"].lower()):
                continue
            out.append(
                {
                    "name": name,
                    "icd10": icd,
                    "severity": sev,
                    "is_urgent": sev <= 2,
                    "symptoms_count": len(c.get("symptoms") or {}),
                    "antecedents_count": len(c.get("antecedents") or {}),
                    "plain_name": plain["name"],
                }
            )
        return out

    def get_condition(self, name: str) -> dict[str, Any] | None:
        key = next((k for k in self.conditions if k.lower() == name.strip().lower()), None)
        if not key:
            return None
        c = self.conditions[key]

        def _expand(codes: list[str]) -> list[dict[str, Any]]:
            items = []
            for code in sorted(codes):
                ev = self.evidences.get(code)
                if not ev:
                    continue
                items.append(
                    {
                        "code": code,
                        "label": _short_evidence_label(ev.get("question_en", "")),
                        "question_en": ev.get("question_en", ""),
                        "data_type": ev.get("data_type", "B"),
                        "is_antecedent": bool(ev.get("is_antecedent")),
                        "condition_count": self._ev_df.get(code, 0),
                        "possible_values": ev.get("possible-values") or [],
                        "value_meaning": {
                            k: v.get("en", k) for k, v in (ev.get("value_meaning") or {}).items()
                        },
                    }
                )
            return items

        return {
            "name": key,
            "icd10": c.get("icd10-id", ""),
            "name_fr": c.get("cond-name-fr", ""),
            "severity": int(c.get("severity", 5)),
            "is_urgent": int(c.get("severity", 5)) <= 2,
            "plain": plain_condition_info(key),
            "citations": self.citations.citations_for(key, c.get("icd10-id", "")),
            "symptoms": _expand(list((c.get("symptoms") or {}).keys())),
            "antecedents": _expand(list((c.get("antecedents") or {}).keys())),
        }

    def list_evidences(
        self,
        search: str = "",
        kind: str = "all",
        data_type: str = "all",
        limit: int = 250,
    ) -> list[dict[str, Any]]:
        q = search.strip().lower()
        items = []
        for code, ev in sorted(
            self.evidences.items(), key=lambda kv: (bool(kv[1].get("is_antecedent")), kv[0])
        ):
            is_ant = bool(ev.get("is_antecedent"))
            if kind == "symptom" and is_ant:
                continue
            if kind == "antecedent" and not is_ant:
                continue
            dtype = ev.get("data_type", "B")
            if data_type != "all" and dtype != data_type:
                continue
            qen = ev.get("question_en", "")
            label = _short_evidence_label(qen)
            if q and not (q in code.lower() or q in qen.lower() or q in label.lower()):
                continue
            items.append(
                {
                    "code": code,
                    "label": label,
                    "question_en": qen,
                    "plain_question": _plain_text(qen),
                    "data_type": dtype,
                    "is_antecedent": is_ant,
                    "condition_count": self._ev_df.get(code, 0),
                    "possible_values": ev.get("possible-values") or [],
                    "value_meaning": {
                        k: v.get("en", k) for k, v in (ev.get("value_meaning") or {}).items()
                    },
                }
            )
            if len(items) >= limit:
                break
        return items

    def list_sample_patients(self) -> list[dict[str, Any]]:
        out = []
        for pid, p in sorted(self.patients.items()):
            enc = self.encounters.get(pid, {})
            syms = self.symptoms_by_patient.get(pid, [])
            present_syms = [
                s["concept"].replace("_", " ") for s in syms if s["assertion"] == "present"
            ]
            labs = self.labs_by_patient.get(pid, [])
            vitals = self.vitals_by_patient.get(pid, {})
            ref = self.reference_dx.get(pid, {})
            out.append(
                {
                    "patient_id": pid,
                    "encounter_id": enc.get("encounter_id", ""),
                    "synthetic_name": p.get("synthetic_name", pid),
                    "age": int(p.get("age_years", 0) or 0),
                    "sex": p.get("sex", "other_or_not_recorded"),
                    "encounter_date": enc.get("encounter_date", ""),
                    "encounter_type": enc.get("encounter_type", ""),
                    "department": enc.get("department", ""),
                    "present_symptoms_count": len(present_syms),
                    "present_symptoms_preview": present_syms[:4],
                    "labs_count": len(labs),
                    "temperature_c": vitals.get("temperature_c"),
                    # Explicitly marked evaluation-only, never used for scoring
                    "reference_label_eval_only": ref.get("reference_condition_label"),
                }
            )
        return out

    def _extract_codes_from_text(self, text: str) -> dict[str, Literal["present", "absent"]]:
        out: dict[str, Literal["present", "absent"]] = {}
        low = (text or "").lower()
        if not low.strip():
            return out
        for phrase, code in KEYWORD_TO_DDX:
            idx = low.find(phrase)
            if idx == -1 or code not in self.evidences:
                continue
            prefix = low[max(0, idx - 22) : idx]
            negated = any(
                neg in prefix for neg in ("no ", "denies ", "without ", "negative for ", "not ")
            )
            out[code] = "absent" if negated else "present"
        return out

    def analyze(self, req: DDXAnalyzeRequest) -> dict[str, Any]:
        """Score all 49 DDXPlus conditions and return synchronized Clinician & Patient views."""
        answers: dict[str, Literal["present", "absent", "unknown"]] = {}
        clinical_findings: list[dict[str, Any]] = []
        patient_meta: dict[str, Any] = {
            "patient_id": req.patient_id or "custom-case",
            "synthetic_name": "Custom Case",
            "age": req.age,
            "sex": req.sex,
            "encounter_type": "outpatient",
            "department": "general_medicine",
            "source": "DDX-Prototype DB (interactive)",
        }
        vitals_out: dict[str, Any] = dict(req.vitals or {})
        labs_out: list[dict[str, Any]] = []
        history_out: dict[str, str] | None = None
        meds_out: list[dict[str, str]] = []
        eval_ref: dict[str, str] | None = None

        # 1. Load sample patient record if selected (never reading reference_diagnoses as input)
        if req.patient_id and req.patient_id in self.patients:
            p = self.patients[req.patient_id]
            enc = self.encounters.get(req.patient_id, {})
            patient_meta = {
                "patient_id": req.patient_id,
                "encounter_id": enc.get("encounter_id", ""),
                "synthetic_name": p.get("synthetic_name", req.patient_id),
                "age": int(p.get("age_years", 0) or 0),
                "sex": p.get("sex", "other_or_not_recorded"),
                "encounter_date": enc.get("encounter_date", ""),
                "encounter_type": enc.get("encounter_type", ""),
                "department": enc.get("department", ""),
                "source": "DDX-Prototype sample_data",
            }
            vrow = self.vitals_by_patient.get(req.patient_id)
            if vrow:
                vitals_out = {
                    "temperature_c": _to_float(vrow.get("temperature_c")),
                    "pulse_bpm": _to_float(vrow.get("pulse_bpm")),
                    "systolic_bp": _to_float(vrow.get("systolic_bp_mmhg")),
                    "diastolic_bp": _to_float(vrow.get("diastolic_bp_mmhg")),
                    "respiratory_rate": _to_float(vrow.get("respiratory_rate_min")),
                    "spo2": _to_float(vrow.get("spo2_percent")),
                }
            for s in self.symptoms_by_patient.get(req.patient_id, []):
                concept = s.get("concept", "")
                assertion = s.get("assertion", "present")
                snomed = s.get("snomed_concept_id", "")
                disp = s.get("snomed_display_name") or concept.replace("_", " ").title()
                mapped_codes = CONCEPT_TO_DDX.get(concept, [])
                clinical_findings.append(
                    {
                        "code": snomed or s.get("concept_code", ""),
                        "system": "SNOMED-CT" if snomed else "LOCAL",
                        "display": disp,
                        "assertion": assertion,
                        "duration_days": s.get("duration_days") or None,
                        "mapping_status": s.get("mapping_status", "verified"),
                        "ddx_codes": mapped_codes,
                        "source": s.get("source_id", "sample_data"),
                    }
                )
                for dc in mapped_codes:
                    if dc in self.evidences and dc not in answers:
                        answers[dc] = "present" if assertion == "present" else "absent"
            for lab in self.labs_by_patient.get(req.patient_id, []):
                val = _to_float(lab.get("value"))
                low = _to_float(lab.get("reference_low"))
                high = _to_float(lab.get("reference_high"))
                interp = "normal"
                if val is not None and low is not None and val < low:
                    interp = "low"
                elif val is not None and high is not None and val > high:
                    interp = "high"
                labs_out.append(
                    {
                        "test_name": lab.get("test_name", ""),
                        "loinc": lab.get("loinc_num", ""),
                        "value": val,
                        "unit": lab.get("unit", ""),
                        "ref_range": f"{lab.get('reference_low')}–{lab.get('reference_high')}",
                        "interpretation": interp,
                        "source": lab.get("source_id", ""),
                    }
                )
            history_out = self.history_by_patient.get(req.patient_id)
            meds_out = self.meds_by_patient.get(req.patient_id, [])
            ref = self.reference_dx.get(req.patient_id)
            if ref:
                eval_ref = {
                    "label": ref.get("reference_condition_label", ""),
                    "icd10": ref.get("who_icd10_code", ""),
                    "snomed": ref.get("snomed_concept_id", ""),
                    "note": "Evaluation reference only — NOT used to compute differential.",
                }

        # 2. Extract any keywords from free text
        extracted_from_text = self._extract_codes_from_text(req.free_text)
        for code, val in extracted_from_text.items():
            answers.setdefault(code, val)

        # 3. Apply explicit user-selected DDXPlus evidence answers (highest precedence)
        for code, val in req.evidence_answers.items():
            if code in self.evidences:
                answers[code] = val

        # Record explicit DDXPlus evidence findings in the clinician ledger
        existing_ddx = {dc for f in clinical_findings for dc in f.get("ddx_codes", [])}
        for code, val in answers.items():
            if code in existing_ddx:
                continue
            ev = self.evidences[code]
            clinical_findings.append(
                {
                    "code": code,
                    "system": "DDXPlus",
                    "display": _short_evidence_label(ev.get("question_en", "")),
                    "assertion": val,
                    "duration_days": None,
                    "mapping_status": "verified",
                    "ddx_codes": [code],
                    "source": "release_evidences.json",
                    "is_antecedent": bool(ev.get("is_antecedent")),
                }
            )

        # 4. Score vital-sign alerts (deterministic clinical safety thresholds)
        vital_alerts: list[str] = []
        spo2 = _to_float(vitals_out.get("spo2"))
        sbp = _to_float(vitals_out.get("systolic_bp"))
        rr = _to_float(vitals_out.get("respiratory_rate"))
        temp = _to_float(vitals_out.get("temperature_c"))
        pulse = _to_float(vitals_out.get("pulse_bpm"))
        if spo2 is not None and spo2 < 94:
            vital_alerts.append(f"Low oxygen saturation: SpO₂ {spo2:.0f}% (< 94%)")
        if sbp is not None and sbp < 90:
            vital_alerts.append(f"Hypotension: Systolic BP {sbp:.0f} mmHg (< 90)")
        if rr is not None and rr >= 24:
            vital_alerts.append(f"Tachypnea: Respiratory rate {rr:.0f}/min (≥ 24)")
        if temp is not None and temp >= 39.5:
            vital_alerts.append(f"High fever: Temperature {temp:.1f}°C (≥ 39.5)")
        if pulse is not None and pulse >= 120:
            vital_alerts.append(f"Tachycardia: Pulse {pulse:.0f} bpm (≥ 120)")

        # Add fever automatically from elevated temperature if not explicitly denied
        if temp is not None and temp >= 38.0 and "E_91" not in answers:
            answers["E_91"] = "present"
            clinical_findings.append(
                {
                    "code": "E_91",
                    "system": "DDXPlus",
                    "display": "Fever (measured temperature ≥ 38.0°C)",
                    "assertion": "present",
                    "duration_days": None,
                    "mapping_status": "derived_from_vital",
                    "ddx_codes": ["E_91"],
                    "source": "vitals",
                }
            )

        present_codes = {c for c, v in answers.items() if v == "present"}
        absent_codes = {c for c, v in answers.items() if v == "absent"}

        # 5. Deterministic IDF-weighted matching across all 49 DDXPlus conditions
        #    with exposure-gate debiasing (prevents rare outbreak/travel diseases from
        #    outranking common illnesses when required exposure evidence is unconfirmed)
        self.citations.reload()
        scored: list[dict[str, Any]] = []
        downgraded_exposures: list[dict[str, Any]] = []
        for cname, cdata in self.conditions.items():
            cond_evs = self._cond_all_evs[cname]
            syms = set((cdata.get("symptoms") or {}).keys())
            ants = set((cdata.get("antecedents") or {}).keys())
            matched_present = sorted(present_codes & cond_evs)
            matched_absent = sorted(absent_codes & cond_evs)

            pos_weight = sum(self._idf(c) for c in matched_present)
            neg_weight = sum(self._idf(c) * 0.55 for c in matched_absent)
            max_possible_present = sum(self._idf(c) for c in present_codes) or 1.0

            # Smooth coverage prevents tiny evidence lists from inflating rare diseases
            coverage = len(matched_present) / (len(cond_evs) + 5.0)
            raw_score = max(0.0, (pos_weight - neg_weight) / max_possible_present)
            if present_codes:
                match_pct = min(0.99, max(0.0, raw_score * 0.85 + coverage * 0.25))
            else:
                match_pct = 0.0

            # Exposure-gate debiasing (safety preserved: still pinned in Must-Not-Miss!)
            exposure_gated = False
            exposure_note = None
            gate = EXPOSURE_GATES.get(cname)
            if (
                gate
                and matched_present
                and not any(ec in present_codes for ec in gate["required_any"])
            ):
                exposure_gated = True
                exposure_note = gate["reason"]
                match_pct = round(match_pct * float(gate["penalty_factor"]), 3)
                downgraded_exposures.append(
                    {"name": cname, "required_any": gate["required_any"], "reason": gate["reason"]}
                )

            if match_pct >= 0.65:
                band = "HIGH"
            elif match_pct >= 0.38:
                band = "MODERATE"
            elif match_pct >= 0.16:
                band = "LOW"
            else:
                band = "VERY_LOW"

            sev = int(cdata.get("severity", 5))
            icd = cdata.get("icd10-id", "")
            scored.append(
                {
                    "name": cname,
                    "icd10": icd,
                    "severity": sev,
                    "is_urgent": sev <= 2,
                    "exposure_gated": exposure_gated,
                    "exposure_note": exposure_note,
                    "match_score": round(match_pct, 3),
                    "band": band,
                    "matched_count": len(matched_present),
                    "absent_count": len(matched_absent),
                    "total_condition_evidences": len(cond_evs),
                    "symptoms_total": len(syms),
                    "antecedents_total": len(ants),
                    "matched_present": [
                        {
                            "code": c,
                            "label": _short_evidence_label(
                                self.evidences[c].get("question_en", "")
                            ),
                            "is_antecedent": bool(self.evidences[c].get("is_antecedent")),
                        }
                        for c in matched_present
                    ],
                    "matched_absent": [
                        {
                            "code": c,
                            "label": _short_evidence_label(
                                self.evidences[c].get("question_en", "")
                            ),
                        }
                        for c in matched_absent
                    ],
                    "missing_key_evidences": [
                        {
                            "code": c,
                            "label": _short_evidence_label(
                                self.evidences[c].get("question_en", "")
                            ),
                            "question_en": self.evidences[c].get("question_en", ""),
                            "is_antecedent": bool(self.evidences[c].get("is_antecedent")),
                        }
                        for c in sorted(
                            cond_evs - present_codes - absent_codes,
                            key=lambda ec: self._idf(ec),
                            reverse=True,
                        )[:6]
                    ],
                    "citations": self.citations.citations_for(cname, icd),
                    "plain": plain_condition_info(cname),
                }
            )

        scored.sort(
            key=lambda x: (x["match_score"], x["matched_count"], -x["severity"]),
            reverse=True,
        )
        top_differential = scored[: max(1, min(req.top_k, 20))]

        # 6. Must-Not-Miss panel: DDXPlus Severity 1–2 conditions (matched or top urgent watch)
        urgent_conds = [c for c in scored if c["is_urgent"]]
        urgent_conds.sort(
            key=lambda x: (x["matched_count"] > 0, x["match_score"], -x["severity"]), reverse=True
        )
        mnm_panel = []
        for c in urgent_conds[:8]:
            if c.get("exposure_gated"):
                status = "EXPOSURE CHECK PENDING"
            elif c["matched_count"] >= 2 and c["severity"] == 1:
                status = "RED FLAG"
            elif c["matched_count"] >= 1:
                status = "WATCH CLOSELY"
            else:
                status = "NOT RULED OUT"
            mnm_panel.append(
                {
                    "name": c["name"],
                    "icd10": c["icd10"],
                    "severity": c["severity"],
                    "status": status,
                    "band": c["band"],
                    "matched_count": c["matched_count"],
                    "matched_labels": [m["label"] for m in c["matched_present"][:3]],
                    "exposure_note": c.get("exposure_note"),
                    "plain_name": c["plain"]["name"],
                    "plain_note": c["plain"]["what_it_means"],
                }
            )

        # 7. Next highest-discriminating real DDXPlus questions to separate top candidates
        top_pool = top_differential[:6]
        pool_n = len(top_pool)
        candidate_qs: list[tuple[float, str]] = []
        for code, ev in self.evidences.items():
            if code in answers:
                continue
            if ev.get("data_type") != "B":
                continue
            in_count = sum(1 for c in top_pool if code in self._cond_all_evs[c["name"]])
            if in_count == 0 or in_count == pool_n:
                continue
            # Best split maximizes balance across the top pool * specificity
            balance = min(in_count, pool_n - in_count)
            score_q = balance * self._idf(code)
            candidate_qs.append((score_q, code))
        candidate_qs.sort(reverse=True)
        next_questions = []
        for _sq, code in candidate_qs[:6]:
            ev = self.evidences[code]
            targets = [c["name"] for c in top_pool if code in self._cond_all_evs[c["name"]]]
            plain_targets = [plain_condition_info(t)["name"].split(" (")[0] for t in targets[:2]]
            next_questions.append(
                {
                    "code": code,
                    "label": _short_evidence_label(ev.get("question_en", "")),
                    "question_en": ev.get("question_en", ""),
                    "plain_question": _plain_text(ev.get("question_en", "")),
                    "is_antecedent": bool(ev.get("is_antecedent")),
                    "targets": targets,
                    "plain_why": (
                        f"Helps tell apart {', '.join(plain_targets)}."
                        if plain_targets
                        else "Helps narrow down what could be going on."
                    ),
                }
            )

        # 8. Build synchronized jargon-free Patient View
        has_urgent_flag = bool(vital_alerts) or any(m["status"] == "RED FLAG" for m in mnm_panel)
        band_map = {
            "HIGH": ("Strong match", "strong"),
            "MODERATE": ("Possible", "medium"),
            "LOW": ("Less likely", "light"),
            "VERY_LOW": ("Low chance", "minimal"),
        }
        if has_urgent_flag:
            p_headline = "Please see a doctor or nurse right away"
            p_summary = "Some signs need a quick in-person check."
            p_tone: Literal["urgent", "attention", "calm"] = "urgent"
        elif present_codes:
            top_plain = top_differential[0]["plain"]["name"].split(" (")[0]
            p_headline = f"{top_plain} is the closest match"
            p_summary = "Answer a few quick Yes/No questions below to make this clearer."
            p_tone = "attention"
        else:
            p_headline = "Pick your symptoms above"
            p_summary = "We will show what you may have and why in simple words."
            p_tone = "calm"

        patient_causes = []
        for c in top_differential[:5]:
            if not ((present_codes and c["matched_count"] > 0) or not present_codes):
                continue
            plain_clues = []
            for m in c["matched_present"][:4]:
                cl = _patient_clue_for_code(m["code"], m["label"])
                if cl and cl not in plain_clues:
                    plain_clues.append(cl)
            if len(plain_clues) > 1:
                joined = ", ".join(plain_clues[:-1]) + f", and {plain_clues[-1]}"
                why_line = f"You have {joined}."
            elif plain_clues:
                why_line = f"You have {plain_clues[0]}."
            else:
                why_line = c["plain"]["what_it_means"]
            patient_causes.append(
                {
                    "plain_name": c["plain"]["name"],
                    "likelihood_label": band_map[c["band"]][0],
                    "tone": band_map[c["band"]][1],
                    "why": why_line,
                    "what_it_means": c["plain"]["what_it_means"],
                    "care_note": c["plain"]["care_note"],
                    "matching_clues": plain_clues,
                }
            )

        patient_safety = [
            {
                "plain_name": m["plain_name"],
                "status_label": (
                    "Needs quick attention right now"
                    if m["status"] == "RED FLAG"
                    else "Watching closely"
                    if m["status"] == "WATCH CLOSELY"
                    else "Kept on doctor's safety list"
                ),
                "tone": (
                    "urgent"
                    if m["status"] == "RED FLAG"
                    else "watching"
                    if m["status"] == "WATCH CLOSELY"
                    else "clear"
                ),
                "plain_note": m["plain_note"],
            }
            for m in mnm_panel[:5]
        ]

        patient_clues = [
            {
                "item": _plain_text(f["display"]),
                "status": "Reported"
                if f["assertion"] == "present"
                else "Not present"
                if f["assertion"] == "absent"
                else "Not sure",
            }
            for f in clinical_findings[:12]
        ]

        patient_labs = [
            {
                "item": _plain_text(lab["test_name"]),
                "status": (
                    "Higher than usual"
                    if lab["interpretation"] == "high"
                    else "Lower than usual"
                    if lab["interpretation"] == "low"
                    else "Within normal range"
                ),
            }
            for lab in labs_out
        ]

        citation_coverage = self.citations.coverage_summary([h["name"] for h in top_differential])
        bias_audit = build_bias_audit(
            present_count=len(present_codes),
            absent_count=len(absent_codes),
            patient_meta=patient_meta,
            top_differential=top_differential,
            downgraded_exposures=[
                d for d in downgraded_exposures if d["name"] in {x["name"] for x in scored[:25]}
            ],
            citation_coverage=citation_coverage,
        )

        # Aggregate unique verified citations across top differential
        agg_citations: list[dict[str, Any]] = []
        seen_pmid: set[str] = set()
        for h in top_differential[:8]:
            for cit in h.get("citations", []):
                key = str(cit.get("pmid") or cit.get("url") or cit.get("citation"))
                if key in seen_pmid:
                    continue
                seen_pmid.add(key)
                agg_citations.append({**cit, "condition": h["name"], "icd10": h["icd10"]})

        # Build compact practical "why" reason per hypothesis for crisp UI display
        for h in top_differential:
            pos_lbls = [m["label"] for m in h["matched_present"][:3]]
            neg_lbls = [m["label"] for m in h["matched_absent"][:2]]
            parts = []
            if pos_lbls:
                parts.append(f"Matches {', '.join(pos_lbls)}")
            if neg_lbls:
                parts.append(f"Against: {', '.join(neg_lbls)}")
            if h.get("exposure_gated"):
                parts.append("Held down: no travel/outbreak exposure")
            h["practical_reason"] = "; ".join(parts) if parts else "No strong clue yet"

        # Step-by-step live internal operation trace (visible ONLY to clinicians)
        top_h = top_differential[0] if top_differential else None
        operation_trace: list[dict[str, Any]] = [
            {
                "step": 1,
                "stage": "INPUT_RECEIVED",
                "actor": req.actor.upper(),
                "summary": (
                    f"Source={req.patient_id or 'custom'} · age={patient_meta.get('age')} · "
                    f"sex={patient_meta.get('sex')} · free_text_len={len(req.free_text or '')} · "
                    f"explicit_answers={len(req.evidence_answers)}"
                ),
            },
            {
                "step": 2,
                "stage": "CODE_MAPPING",
                "actor": "MAPPER",
                "summary": (
                    f"Mapped {len(present_codes)} present / {len(absent_codes)} absent DDXPlus codes "
                    f"(from text: {list(extracted_from_text.keys()) or 'none'}) · "
                    f"total_findings={len(clinical_findings)}"
                ),
            },
            {
                "step": 3,
                "stage": "SAFETY_VITALS",
                "actor": "VITALS_CHECK",
                "summary": (
                    f"Alerts={len(vital_alerts)} ({'; '.join(vital_alerts) if vital_alerts else 'all vitals within safe limits'})"
                ),
            },
            {
                "step": 4,
                "stage": "SCORING_ENGINE",
                "actor": "IDF_SCORER",
                "summary": (
                    f"Scored {len(self.conditions)} conditions across {len(self.evidences)} evidences · "
                    f"Top: {top_h['name']} ({top_h['band']}, raw={top_h['match_score']}, {top_h['matched_count']}/{top_h['total_condition_evidences']})"
                    if top_h
                    else "No candidates scored"
                ),
            },
            {
                "step": 5,
                "stage": "BIAS_EXPOSURE_GATE",
                "actor": "DEBIASER",
                "summary": (
                    f"Gated {len(downgraded_exposures)} rare/exposure condition(s): "
                    f"{', '.join(d['name'] for d in downgraded_exposures)}"
                    if downgraded_exposures
                    else "No exotic conditions required exposure gating"
                ),
            },
            {
                "step": 6,
                "stage": "DISCRIMINATOR_RANKER",
                "actor": "QUESTION_PLANNER",
                "summary": (
                    f"Selected {len(next_questions)} split question(s): "
                    f"{', '.join(q['code'] for q in next_questions) or 'none'}"
                ),
            },
            {
                "step": 7,
                "stage": "CITATION_VERIFY",
                "actor": "PUBMED_VERIFIER",
                "summary": (
                    f"{citation_coverage['pubmed_verified_count']}/{citation_coverage['total_conditions']} "
                    f"top conditions quote-verified against cached NCBI PubMed abstracts"
                ),
            },
        ]

        # Build concise "why" patient cards (ONLY what they may have + why!)
        clinician_view = {
            "source": "DDX-Prototype Database (DDXPlus: 49 conditions, 223 evidences)",
            "actor": req.actor,
            "patient": patient_meta,
            "vitals": vitals_out,
            "vital_alerts": vital_alerts,
            "labs": labs_out,
            "medical_history": history_out,
            "medications": meds_out,
            "findings": clinical_findings,
            "present_count": len(present_codes),
            "absent_count": len(absent_codes),
            "must_not_miss": mnm_panel,
            "differential": top_differential,
            "next_questions": next_questions,
            "citations": agg_citations,
            "citation_coverage": citation_coverage,
            "bias_audit": bias_audit,
            "operation_trace": operation_trace,
            "evaluation_reference_only": eval_ref,
            "warnings": [
                "DDX-Prototype synthetic DB (49 cond · 223 ev). Scores are uncalibrated match bands.",
                *bias_audit["warnings"],
            ],
        }

        patient_view = {
            "status_headline": p_headline,
            "status_summary": p_summary,
            "status_tone": p_tone,
            "urgent_alerts": [_plain_text(a) for a in vital_alerts],
            "visit_snapshot": {
                "age_label": f"{patient_meta.get('age')} years old"
                if patient_meta.get("age")
                else "Adult",
                "visit_type": _plain_text(
                    str(patient_meta.get("encounter_type") or "Doctor visit").replace("_", " ")
                ),
                "clues_count": len(present_codes),
            },
            "possible_causes": patient_causes,
            "doctor_safety_checks": patient_safety,
            "quick_questions": [
                {
                    "code": q["code"],
                    "question_text": _patient_question(q["code"], q["question_en"]),
                    "why_we_ask": q["plain_why"],
                }
                for q in next_questions
            ],
            "your_reported_clues": patient_clues,
            "your_simple_lab_checks": patient_labs,
            "when_to_get_help": PATIENT_EMERGENCY_SIGNS,
            "home_care_tips": PATIENT_HOME_TIPS,
            "disclaimer": (
                "This easy summary is a research demo created from example data in simple words. "
                "It is not medical advice — always speak with your doctor for final decisions."
            ),
        }

        return {
            "clinician_view": clinician_view,
            "patient_view": patient_view,
            "database_meta": self.meta(),
        }


def _to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val))


def render_ddx_report_html(
    analysis: dict[str, Any],
    *,
    audience: Literal["combined", "clinician", "patient"] = "combined",
    clinician_name: str = "",
    facility_name: str = "",
    patient_label: str = "",
    follow_up_note: str = "",
    generated_at: str = "",
) -> str:
    """Render a standalone, print-ready HTML final report from DDX-Prototype DB analysis."""
    c = analysis["clinician_view"]
    p = analysis["patient_view"]
    pt = c["patient"]
    label_txt = _esc(patient_label or pt.get("synthetic_name") or pt.get("patient_id"))
    fac_txt = f" · {_esc(facility_name)}" if facility_name else ""

    mnm_rows = "".join(
        f"<tr><td><strong>{_esc(m['name'])}</strong> <span class='small muted'>({_esc(m['icd10'])})</span></td>"
        f"<td>Sev {m['severity']}</td>"
        f"<td><span class='pill pill-{_esc(m['status'].replace(' ', '_').lower())}'>{_esc(m['status'])}</span></td>"
        f"<td class='small'>{_esc(', '.join(m['matched_labels']) or 'No positive matches yet')}</td></tr>"
        for m in c["must_not_miss"]
    )
    ddx_rows = "".join(
        f"<tr><td>{i}</td><td><strong>{_esc(h['name'])}</strong> <span class='small muted'>({_esc(h['icd10'])})</span></td>"
        f"<td>Sev {h['severity']}</td>"
        f"<td><span class='pill pill-band-{_esc(h['band'].lower())}'>{_esc(h['band'])}</span></td>"
        f"<td class='mono'>{h['matched_count']}/{h['total_condition_evidences']} ({round(h['match_score']*100)}%)</td>"
        f"<td class='small'>{_esc(', '.join(x['label'] for x in h['matched_present'][:4]) or '—')}</td></tr>"
        for i, h in enumerate(c["differential"], start=1)
    )
    finding_rows = "".join(
        f"<tr><td>{_esc(f['display'])}</td><td class='mono'>{_esc(f['system'])}: {_esc(f['code'])}</td>"
        f"<td>{_esc(f['assertion'])}</td><td class='small'>{_esc(f['source'])}</td></tr>"
        for f in c["findings"]
    )
    lab_rows = "".join(
        f"<tr><td>{_esc(lab['test_name'])}</td><td class='mono'>{_esc(lab['loinc'])}</td>"
        f"<td>{_esc(lab['value'])} {_esc(lab['unit'])}</td><td>{_esc(lab['ref_range'])}</td>"
        f"<td>{_esc(lab['interpretation'])}</td></tr>"
        for lab in c["labs"]
    )
    warn_lis = "".join(f"<li>{_esc(w)}</li>" for w in c["warnings"])
    cit_lis = "".join(
        f"<li><span class='pill pill-band-{'low' if ci.get('tier') == 'PUBMED_VERIFIED' else 'very_low'}'>{_esc(ci.get('tier'))}</span> "
        f"<strong>{_esc(ci.get('condition'))}</strong>: {_esc(ci.get('citation'))}"
        f"{' · PMID ' + _esc(ci.get('pmid')) if ci.get('pmid') else ''}"
        f"{' — ' + _esc(ci.get('title')) if ci.get('title') else ''}"
        f"{'<div style=\"border-left:3px solid #1d4ed8;padding-left:8px;margin-top:2px;font-size:11.5px;color:#334155\">\"' + _esc(ci.get('quote')) + '\"</div>' if ci.get('quote') else ''}</li>"
        for ci in (c.get("citations") or [])[:10]
    )
    bias_lis = "".join(
        f"<li><strong>{_esc(ch.get('label'))} [{_esc(ch.get('status'))}]:</strong> {_esc(ch.get('detail'))}</li>"
        for ch in ((c.get("bias_audit") or {}).get("checks") or [])
    )
    da_text = (c.get("bias_audit") or {}).get("devils_advocate") or ""
    alert_html = ""
    if c["vital_alerts"]:
        alert_html = (
            "<div class='alert-danger'><strong>VITAL SIGN ALERTS</strong><ul>"
            + "".join(f"<li>{_esc(a)}</li>" for a in c["vital_alerts"])
            + "</ul></div>"
        )

    clin_section = f"""
    <section class="sheet">
      <div class="head">
        <div>
          <div class="eyebrow">Clinician Clinical Summary{fac_txt}</div>
          <h1>DDX-Prototype Differential Diagnosis Report</h1>
          <div class="small muted">Source: DDXPlus (49 conditions · 223 evidences) · Generated: {_esc(generated_at)}</div>
        </div>
        <span class="tag-clin">Clinical Edition</span>
      </div>
      <div class="disc">Research decision-support demonstration only (synthetic DDX-Prototype data). Evidence match scores are NOT calibrated clinical probabilities.</div>
      {alert_html}
      <div class="meta-grid">
        <div><span class="lbl">Patient Label</span><strong>{label_txt}</strong></div>
        <div><span class="lbl">Age / Sex</span><strong>{_esc(pt.get('age'))} / {_esc(pt.get('sex'))}</strong></div>
        <div><span class="lbl">Matched Findings</span><strong>{c['present_count']} present · {c['absent_count']} absent</strong></div>
      </div>
      <h2>1. Urgent / Must-Not-Miss Conditions (DDXPlus Severity 1–2)</h2>
      <table><thead><tr><th>Condition (ICD-10)</th><th>Severity</th><th>Status</th><th>Matched Evidence</th></tr></thead><tbody>{mnm_rows}</tbody></table>
      <h2>2. Ranked Differential (49-Condition DDXPlus Database)</h2>
      <table><thead><tr><th>#</th><th>Condition (ICD-10)</th><th>Sev</th><th>Band</th><th>Overlap</th><th>Matched Findings</th></tr></thead><tbody>{ddx_rows}</tbody></table>
      {f'<h2>3. Laboratory Results</h2><table><thead><tr><th>Test</th><th>LOINC</th><th>Value</th><th>Ref Range</th><th>Flag</th></tr></thead><tbody>{lab_rows}</tbody></table>' if lab_rows else ''}
      <h2>Clinical Findings &amp; Terminology Codes</h2>
      <table><thead><tr><th>Finding</th><th>Code</th><th>Assertion</th><th>Source</th></tr></thead><tbody>{finding_rows or '<tr><td colspan="4" class="muted">No findings recorded</td></tr>'}</tbody></table>
      <h2>Truth-Grounded PubMed Citations</h2>
      <ul>{cit_lis or '<li class="muted">No citations cached.</li>'}</ul>
      <h2>Bias Mitigation Audit &amp; Devil's Advocate Check</h2>
      {f'<div class="disc"><strong>Devil\'s Advocate Counter-Check:</strong> {_esc(da_text)}</div>' if da_text else ''}
      <ul>{bias_lis}</ul>
      <h2>Limitations &amp; Safety Notes</h2>
      <ul>{warn_lis}</ul>
      <div class="signoff">
        <div><strong>Follow-up / Plan Note:</strong> {_esc(follow_up_note or 'Pending clinician documentation.')}</div>
        <div class="sig-row">
          <div><div class="sig-line"></div><span class="small muted">Clinician: {_esc(clinician_name or '______________________')}</span></div>
          <div><div class="sig-line"></div><span class="small muted">Signature &amp; Date</span></div>
        </div>
      </div>
    </section>
    """

    p_causes = "".join(
        f"<div class='p-card'><div class='p-top'><strong>{_esc(x['plain_name'])}</strong>"
        f"<span class='p-badge p-{_esc(x['tone'])}'>{_esc(x['likelihood_label'])}</span></div>"
        f"<p style='margin:4px 0'>{_esc(x['what_it_means'])}</p>"
        f"{'<div class=\"small\"><strong>Matches:</strong> ' + _esc(', '.join(x['matching_clues'])) + '</div>' if x['matching_clues'] else ''}"
        f"<div class='small muted' style='margin-top:4px'>{_esc(x['care_note'])}</div></div>"
        for x in p["possible_causes"]
    )
    p_safety = "".join(
        f"<tr><td><strong>{_esc(s['plain_name'])}</strong></td>"
        f"<td><span class='p-badge p-sf-{_esc(s['tone'])}'>{_esc(s['status_label'])}</span></td>"
        f"<td class='small'>{_esc(s['plain_note'])}</td></tr>"
        for s in p["doctor_safety_checks"]
    )
    p_help = "".join(
        f"<li><strong>{_esc(h['title'])}:</strong> {_esc(h['detail'])}</li>"
        for h in p["when_to_get_help"]
    )
    p_tips = "".join(f"<li>{_esc(t)}</li>" for t in p["home_care_tips"])

    pat_section = f"""
    <section class="sheet p-sheet {'page-break' if audience == 'combined' else ''}">
      <div class="head p-head">
        <div>
          <div class="eyebrow p-eyebrow">Your Easy-to-Read Health Summary{fac_txt}</div>
          <h1>What Your Visit Shows</h1>
          <div class="small muted">{_esc(p['visit_snapshot'].get('age_label'))} · {_esc(generated_at)}</div>
        </div>
        <span class="tag-pat">Easy Read</span>
      </div>
      <div class="p-banner p-st-{_esc(p['status_tone'])}"><strong>{_esc(p['status_headline'])}</strong><div>{_esc(p['status_summary'])}</div></div>
      <h2>1. Possible Reasons for Your Symptoms</h2>
      {p_causes or '<p class="muted">Share a few symptoms to see possibilities here.</p>'}
      <h2>2. Important Checks Your Doctor Keeps in Mind</h2>
      <table><thead><tr><th>What doctors check</th><th>Status</th><th>In simple words</th></tr></thead><tbody>{p_safety}</tbody></table>
      <div class="two-col">
        <div class="help-box"><h3>When to Get Help Right Away</h3><ul>{p_help}</ul></div>
        <div class="tips-box"><h3>Simple Care Tips</h3><ul>{p_tips}</ul></div>
      </div>
      {f'<div class="doc-note"><strong>Note from your doctor:</strong> {_esc(follow_up_note)}</div>' if follow_up_note else ''}
      <div class="disc p-disc">{_esc(p['disclaimer'])}</div>
    </section>
    """

    body = (
        clin_section + pat_section
        if audience == "combined"
        else clin_section
        if audience == "clinician"
        else pat_section
    )
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><title>MedAgents DDX-Prototype Report</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, "Segoe UI", Roboto, sans-serif; margin: 0; padding: 20px; background: #e2e8f0; color: #0f172a; font-size: 13px; line-height: 1.48; }}
  .sheet {{ max-width: 900px; margin: 0 auto 22px; background: #fff; padding: 26px 32px; border-radius: 10px; box-shadow: 0 2px 12px rgba(15,23,42,.08); }}
  .p-sheet {{ font-size: 14.5px; }}
  .head {{ display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #0f172a; padding-bottom: 10px; margin-bottom: 12px; gap: 12px; }}
  .p-head {{ border-bottom-color: #0d9488; }}
  .eyebrow {{ font-size: 11px; text-transform: uppercase; letter-spacing: .7px; color: #475569; font-weight: 700; }}
  .p-eyebrow {{ color: #0f766e; }}
  h1 {{ margin: 3px 0; font-size: 20px; }}
  h2 {{ margin: 16px 0 7px; font-size: 13px; text-transform: uppercase; letter-spacing: .4px; color: #1e3a8a; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; }}
  .p-sheet h2 {{ text-transform: none; letter-spacing: 0; font-size: 16.5px; color: #0f766e; border-bottom-color: #ccfbf1; }}
  .tag-clin {{ background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; padding: 4px 10px; border-radius: 99px; font-size: 11px; font-weight: 700; }}
  .tag-pat {{ background: #f0fdfa; color: #0f766e; border: 1px solid #99f6e4; padding: 4px 12px; border-radius: 99px; font-size: 12px; font-weight: 700; }}
  .disc {{ background: #fffbeb; border: 1px solid #fde68a; color: #92400e; padding: 8px 12px; border-radius: 6px; font-size: 11.5px; margin-bottom: 12px; }}
  .p-disc {{ background: #f8fafc; border-color: #cbd5e1; color: #475569; margin-top: 14px; }}
  .alert-danger {{ background: #fef2f2; border-left: 5px solid #b91c1c; color: #991b1b; padding: 9px 12px; border-radius: 6px; margin-bottom: 10px; }}
  .meta-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 9px 12px; }}
  .lbl {{ display: block; font-size: 10px; color: #64748b; text-transform: uppercase; }}
  table {{ width: 100%; border-collapse: collapse; margin-bottom: 8px; }}
  th, td {{ text-align: left; padding: 6px 7px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }}
  th {{ font-size: 11px; color: #475569; background: #f8fafc; }}
  .pill {{ display: inline-block; padding: 1px 7px; border-radius: 99px; font-size: 10.5px; font-weight: 700; }}
  .pill-red_flag, .pill-band-high {{ background: #fee2e2; color: #b91c1c; }}
  .pill-watch_closely, .pill-not_ruled_out, .pill-band-moderate {{ background: #ffedd5; color: #9a3412; }}
  .pill-band-low {{ background: #e0f2fe; color: #075985; }}
  .pill-band-very_low {{ background: #f1f5f9; color: #475569; }}
  .p-card {{ border: 1px solid #ccfbf1; background: #f0fdfa; border-radius: 8px; padding: 10px 13px; margin-bottom: 8px; }}
  .p-top {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
  .p-badge {{ display: inline-block; padding: 2px 9px; border-radius: 99px; font-size: 11.5px; font-weight: 700; }}
  .p-strong, .p-sf-urgent {{ background: #fee2e2; color: #991b1b; }}
  .p-medium, .p-sf-watching {{ background: #fef3c7; color: #92400e; }}
  .p-light {{ background: #e0f2fe; color: #075985; }}
  .p-minimal {{ background: #e2e8f0; color: #334155; }}
  .p-sf-clear {{ background: #dcfce7; color: #166534; }}
  .p-banner {{ padding: 12px 15px; border-radius: 8px; margin-bottom: 12px; }}
  .p-st-urgent {{ background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }}
  .p-st-attention {{ background: #f0fdfa; border: 1px solid #99f6e4; color: #134e4a; }}
  .p-st-calm {{ background: #f0fdf4; border: 1px solid #bbf7d0; color: #14532d; }}
  .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 12px; }}
  .help-box {{ background: #fef2f2; border: 1px solid #fecaca; border-radius: 8px; padding: 11px; }}
  .help-box h3 {{ margin: 0 0 6px; color: #991b1b; font-size: 14px; }}
  .tips-box {{ background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 11px; }}
  .tips-box h3 {{ margin: 0 0 6px; color: #166534; font-size: 14px; }}
  .doc-note {{ background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; padding: 10px 13px; margin-top: 12px; }}
  .signoff {{ border: 1px solid #cbd5e1; border-radius: 6px; padding: 12px; background: #f8fafc; margin-top: 14px; }}
  .sig-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-top: 26px; }}
  .sig-line {{ border-bottom: 1px solid #475569; margin-bottom: 4px; }}
  .small {{ font-size: 11.5px; }} .muted {{ color: #64748b; }} .mono {{ font-family: ui-monospace, Menlo, monospace; font-size: 11.5px; }}
  .print-bar {{ max-width: 900px; margin: 0 auto 12px; text-align: right; }}
  .print-btn {{ padding: 8px 16px; border: 0; border-radius: 6px; background: #1d4ed8; color: #fff; font-weight: 700; cursor: pointer; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .print-bar {{ display: none; }} .sheet {{ box-shadow: none; margin: 0; max-width: none; padding: 10px 16px; }} .page-break {{ page-break-before: always; }} }}
</style></head><body>
<div class="print-bar"><button class="print-btn" onclick="window.print()">Print / Save as PDF</button></div>
{body}
</body></html>"""
