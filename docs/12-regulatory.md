# 12. Regulatory notes

> Not legal advice. Regulations and guidance change. Check the official sources (cdsco.gov.in, fda.gov) and consult a regulatory professional before any clinical deployment.

---

## 1. Why "decision support only" does not mean "unregulated"

Software that suggests diagnoses for individual patients usually counts as a **medical device**, whatever its label.

### India (CDSCO)

- Medical devices, including software, are regulated under the **Medical Devices Rules, 2017**.
- CDSCO issued a **Draft Guidance on Medical Device Software** in October 2025. It distinguishes:
  - **Software in a Medical Device (SiMD):** software that runs a hardware device
  - **Software as a Medical Device (SaMD):** standalone software with a medical purpose. It explicitly includes cloud-based software.
- Under the draft, SaMD risk class depends on its **intended use**.
- One industry source (Emergo by UL, July 2026) reports that the final guidance has been issued. **Confirm the current status and text on the CDSCO website.**
- Our system is standalone software that analyses patient data to support diagnosis, so it is likely SaMD. Its class depends on the intended use and the seriousness of the conditions involved.

### United States (FDA), for reference

- The FDA's **Clinical Decision Support Software guidance** sets four criteria for software to be **non-device** CDS. All four must be met.
- Versions:
  - first final version: September 2022
  - revised: January 2026 (re-issued 29 January 2026 with a minor correction)
- The 2026 revision:
  - relaxed some points, e.g. enforcement discretion for software that gives a single recommendation when only one option is clinically appropriate
  - kept **Criterion 1**, which excludes software that acquires, processes or analyses **medical images**, signals from in-vitro diagnostic devices, or patterns from signal acquisition systems
- So the **imaging component alone** makes the system a device under this guidance, even though a clinician makes the final decision.
- The text-and-labs part must also meet Criterion 4: the clinician must be able to independently review the basis of each recommendation. Our evidence trail and calculation trail are designed for this.

## 2. What to do now (research phase)

1. **Write the intended use statement early** (draft below) and keep it consistent everywhere: documents, UI, publications.
2. **Run as research** under ethics committee approval until the regulatory route is clear. No clinical reliance before that.
3. **Work as if regulated from the start.** It is much cheaper than adding it later:
   - risk management file (hazards, causes, controls), following **ISO 14971**
   - software lifecycle documentation (requirements, design, verification, change control), following **IEC 62304**
   - quality management habits (document control, reviews, CAPA), aligned with **ISO 13485**
   - health software product safety, see **IEC 82304-1**
4. **Version everything:** code, models, prompts, KB, calibration maps. Every output must be traceable to exact versions (already required by [09](09-orchestrator.md)).
5. **Change control:** any change to models, prompts or KB goes through re-evaluation ([11](11-evaluation.md)). Plan in advance which kinds of changes you expect to make and how you will validate them. Regulators increasingly expect this for AI devices.

## 3. Draft intended use statement (to refine with the clinical lead)

> *The system is intended to support qualified physicians in adult outpatient and emergency settings who are evaluating patients presenting with acute undifferentiated fever. It organises the patient's clinical information, displays a ranked list of possible diagnoses with supporting and refuting evidence, highlights potentially serious diagnoses that should be considered, and suggests tests and history questions that may help distinguish between them. It does not provide a diagnosis, order tests or recommend treatment. All outputs must be reviewed by the physician, who remains responsible for all clinical decisions. It is not intended for use in children, in pregnancy-specific conditions, or as the sole basis for any clinical decision.*

## 4. Starter hazard list (for the risk file)

| Hazard | Possible harm | Main controls in the design |
|--------|---------------|-----------------------------|
| Must-not-miss diagnosis not shown | Delayed treatment, death | Must-not-miss list always added; rule-out requires evidence; escalation rules; recall metric |
| Wrong extracted value (OCR / ASR / LLM) | Wrong ranking | Span grounding; plausibility checks; checkpoint 1; only confirmed facts move scores |
| Overconfident probability | Premature closure by the clinician | Calibration; bands; visible uncertainty; alternatives always shown |
| Unsafe test suggested | Contrast nephropathy, radiation in pregnancy | Medication and ADR Checker test-safety rules |
| Prompt injection in a document | Manipulated output | Documents as data; schema-validated output; no authority from content; red-team tests |
| Imaging model wrong on unfamiliar images | Wrong evidence | OOD gate; local calibration; radiologist report wins |
| Outdated KB / guideline | Wrong advice | KB versioning; review schedule; citation shows the version |
| Privacy breach | Harm to patients, legal penalties | Models inside the boundary; access control; encryption; audit; DPDP compliance |
| Automation bias | Clinician follows a wrong suggestion | Evidence-first UI; reasons required; training |
| System unavailable | Workflow disruption | Support only; normal clinical workflow continues |

## 5. Ethics (India)

- **ICMR National Ethical Guidelines (2017):** ethics committee review, consent or waiver, confidentiality.
- **ICMR Ethical Guidelines for AI in Biomedical Research and Healthcare (2023):**
  - autonomy (patients may refuse AI involvement)
  - safety
  - trustworthiness and explainability
  - accountability
  - validation before use
  - data representative of the Indian population
  - ethics review that includes legal expertise
