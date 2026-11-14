# Glossary

Plain-language meanings of the terms used across these documents. Grouped by topic.

## Clinical terms

| Term | Meaning |
|------|---------|
| **Differential diagnosis (DDx)** | The list of conditions that could explain a patient's illness, ranked by how likely and how dangerous they are. |
| **Presenting complaint** | The main reason the patient came, e.g. "fever for 4 days". |
| **Finding** | Any fact about the patient: a symptom (headache), a sign seen on exam (rash), a lab value (platelets 85,000/µL), an imaging result. |
| **Pertinent negative** | A finding that is *absent* and that matters, e.g. "no neck stiffness" makes meningitis less likely. Absent findings are evidence too. |
| **Must-not-miss diagnosis** | A condition that is dangerous if missed even when unlikely, e.g. sepsis, meningitis, severe malaria. Also called a "can't-miss" or "red-flag" diagnosis. |
| **Red flag** | A finding that suggests a dangerous condition, e.g. altered sensorium, low blood pressure, bleeding. |
| **Critical value** | A lab result so abnormal that a clinician must be told at once, e.g. potassium 7.0 mmol/L. |
| **Premature closure** | A thinking error: settling on a diagnosis too early and not considering alternatives. The most common cognitive cause of diagnostic error in Graber et al. (2005). |
| **Anchoring** | Sticking to the first impression even when new evidence points elsewhere. |
| **Ground truth** | The diagnosis we accept as correct for a test case, confirmed by a definitive test or expert agreement. |
| **Eschar** | A black scab at a mite bite; a classic clue for scrub typhus. |

## Probability and statistics

| Term | Meaning |
|------|---------|
| **Prior (pre-test) probability** | How likely a disease is *before* looking at this patient's specific findings, based on who they are and where they are (age, sex, season, region). |
| **Posterior (post-test) probability** | How likely the disease is *after* taking the findings into account. |
| **Odds** | Another way to write probability: odds = p / (1 - p). A probability of 0.20 is odds of 0.25. |
| **Sensitivity** | Of people who *have* the disease, the fraction whose test is positive. |
| **Specificity** | Of people who *do not have* the disease, the fraction whose test is negative. |
| **Likelihood ratio (LR)** | How much a finding changes the odds of a disease. LR+ = sensitivity / (1 - specificity). LR- = (1 - sensitivity) / specificity. LR > 1 raises the odds, LR < 1 lowers them, LR = 1 changes nothing. |
| **Bayes' rule (odds form)** | posterior odds = prior odds x LR1 x LR2 x ... This is how our system updates scores. |
| **Conditional independence** | The assumption that findings do not depend on each other. It is often false (low platelets and low white cells travel together), so related findings must be grouped. |
| **Calibration** | Whether predicted probabilities match reality: of all cases where the system says 30%, about 30% should turn out to have the disease. |
| **ECE (Expected Calibration Error)** | A single number for how badly calibrated a model is. Lower is better. |
| **Brier score** | The average squared error between predicted probability and what happened (0 or 1). Lower is better. |
| **Top-k accuracy** | How often the correct diagnosis appears in the first k items of the list. |
| **Recall** | Of all real cases, how many we caught. "Must-not-miss recall" is the key safety metric. |
| **Expected information gain** | How much a test is expected to reduce uncertainty between the top diagnoses. Used to rank tests. |

## Data standards

| Term | Meaning |
|------|---------|
| **EHR** | Electronic Health Record: the hospital's patient record system. |
| **FHIR** | Fast Healthcare Interoperability Resources: a standard for exchanging health data as typed "resources" such as Patient, Observation, Condition and MedicationStatement. |
| **HL7 v2** | An older message standard many lab and hospital systems still use. |
| **LIS** | Laboratory Information System: where lab results come from electronically. |
| **SNOMED CT** | A large clinical terminology with codes for findings, disorders and procedures. Free to use within India through an affiliate licence from NRCeS. |
| **LOINC** | Codes for lab tests and observations (e.g. "platelets in blood"). |
| **UCUM** | A standard way to write units (mg/dL, mmol/L) so they can be converted safely. |
| **ICD-10** | Disease codes used mainly for billing and statistics. We use it for *output* only, not for reasoning. |
| **DICOM** | The file format for medical images from scanners. Contains a header (metadata, including patient details) and pixel data. |
| **NRCeS** | National Resource Centre for EHR Standards (India). Distributes SNOMED CT in India and publishes ABDM FHIR profiles. |
| **ABDM** | Ayushman Bharat Digital Mission, India's national digital health program. |

## AI and software terms

| Term | Meaning |
|------|---------|
| **LLM** | Large Language Model: a model that reads and writes text. |
| **Agent** | A program (often using an LLM) that does one job, uses tools and writes results to shared state. |
| **Agentic system** | Several agents working together under a controller. |
| **Orchestrator** | The controller that decides which step runs next. In our design it is a deterministic state machine, not an LLM. |
| **State machine** | A program with a fixed set of states (INTAKE, SCORE, VERIFY...) and fixed rules for moving between them. |
| **Blackboard / shared state** | A common store that all agents read and write. Ours is the case graph. |
| **Proposer** | The agent that suggests candidate diagnoses and evidence links. |
| **Verifier / critic** | An agent that checks a claim against an external source and returns SUPPORT, REFUTE or UNVERIFIABLE. |
| **Deterministic** | Always gives the same output for the same input, using rules or lookups. No LLM. |
| **LLM-as-judge** | Using an LLM to evaluate a claim, e.g. "does this passage support this statement?" Useful but fallible. |
| **RAG** | Retrieval-Augmented Generation: fetching relevant documents and giving them to the LLM so its answer can cite them. |
| **Entailment / NLI** | Natural Language Inference: deciding whether text A supports, contradicts or is neutral to statement B. |
| **Hallucination** | When a model states something false as if it were true. |
| **Structured output** | Making the LLM answer in a fixed JSON format that we validate against a schema. |
| **Span grounding** | Requiring every extracted fact to point to the exact characters in the source text it came from. |
| **OCR** | Optical Character Recognition: reading text from a scanned image or PDF. |
| **ASR** | Automatic Speech Recognition: turning audio into text. |
| **Diarization** | Working out *who* spoke each part of a conversation (doctor or patient). |
| **CNN / ViT** | Convolutional Neural Network / Vision Transformer: types of image models. |
| **OOD (Out-of-distribution)** | An input unlike the model's training data, e.g. a CT slice sent to a chest X-ray model. The model's output is unreliable on OOD inputs. |
| **Grad-CAM / saliency map** | A heat map showing which pixels influenced an image model. It does **not** reliably show *why* the model decided, and it localises worse than humans (Saporta et al., 2022). |
| **Temperature scaling / isotonic regression** | Simple methods to recalibrate a model's probabilities using a held-out dataset. |
| **Prompt injection** | Hidden instructions inside input data (a note, a PDF, even an image) that try to make the LLM do something else. |
| **Checkpointer** | Saves the state after each step so a run can pause (for a human) and resume, or be replayed. |
| **Ablation** | Removing one component to measure how much it contributes. |
| **Silent mode (shadow mode)** | Running the system on real cases without showing results to clinicians, to measure performance safely. |
| **Automation bias** | The human tendency to trust a computer's suggestion even when it is wrong. |

## Privacy and regulation

| Term | Meaning |
|------|---------|
| **PHI / PII** | Protected Health Information / Personally Identifiable Information: anything that can identify a patient. |
| **De-identification** | Removing identifiers so data cannot reasonably be linked to a person. |
| **Pseudonymisation** | Replacing identifiers with a code. The key is kept separately so authorised staff can re-link. |
| **Data minimisation** | Collecting and sending only what is needed for the purpose. |
| **Trust boundary** | The line inside which patient data is allowed to exist (hospital servers, private cloud under contract). |
| **DPDP Act 2023 / DPDP Rules 2025** | India's Digital Personal Data Protection law and its rules (notified November 2025, coming into force in phases). |
| **HIPAA** | US health privacy law. Relevant only if US patient data is used. |
| **GDPR Article 9** | EU rule that treats health data as a special category. Relevant only for EU data. |
| **SaMD** | Software as a Medical Device: standalone software with a medical purpose. |
| **CDSCO** | Central Drugs Standard Control Organisation: India's medical device regulator. |
| **IEC 62304 / ISO 14971 / ISO 13485** | Standards for medical device software lifecycle, risk management and quality management. |
| **Institutional Ethics Committee (IEC)** | The hospital committee that must approve research using patient data. |
| **Intended use** | A precise statement of what the software is for, who uses it and on which patients. Regulation depends on it. |
