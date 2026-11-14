# 03. Privacy and security

> This document is engineering guidance, not legal advice. Confirm obligations with the hospital's legal and data protection team, and check the current official text of each law.

---

## 1. The main idea: keep data in, do not redact it out

A common alternative is to redact patient data before every model call. We do not use that approach, for two reasons:
1. Ingestion itself calls models (ASR, LLM extraction), so raw data reaches models before any redaction step could run.
2. Redaction removes facts the diagnosis needs:
   - age
   - sex
   - dates (onset, duration)
   - location and season (dengue, scrub typhus, leptospirosis and malaria depend on them)
   - occupation and exposures

**Rule:** run all models (ASR, LLM, imaging) **inside the hospital trust boundary**, on-premise or in a private cloud under a data processing agreement. Then clinical details can be used safely, and identifiers never leave.

## 2. What may leave the boundary (only if unavoidable)

If an external service must be used (e.g. an LLM API during research), send only:

| Keep | Transform | Remove |
|------|-----------|--------|
| Age in years (group 90+ into one band) | Dates → days relative to presentation | Name, address, phone, email |
| Sex | Exact location → district or state | Hospital ID, Aadhaar, ABHA ID, insurance IDs |
| Clinical findings, labs, vitals | Month of presentation only (for season) | Doctor and staff names |
| Medicines (generic names) | Free text → rewritten from coded facts where possible | Photos of faces, burned-in image text |

Also required:
- a signed agreement covering processing, retention and no training on our data
- patient consent covering this use
- a log of every outbound request

Removing identifiers does not make the data anonymous in law. Under the DPDP Act it is still personal data if it can be linked back.

## 3. De-identification tools

| Data | Tool | Warning |
|------|------|---------|
| Text | Microsoft Presidio (`presidio-analyzer` + `presidio-anonymizer`), with custom recognisers for Indian IDs (Aadhaar, ABHA, hospital MRN format) | Presidio's own docs say it cannot guarantee finding everything. Measure recall on our notes and add a human spot check. |
| DICOM header | `pydicom` with a header-cleaning profile (remove or replace identifying tags) | Private tags can also contain identifiers |
| DICOM / image pixels | `presidio-image-redactor` (DicomImageRedactorEngine) for burned-in text | Depends on OCR quality. Validate on images from **our own scanners**. Clean pixels *before* metadata, as Presidio's docs advise. |
| Audio | Keep audio inside the boundary. Delete raw audio after transcription and confirmation unless consent allows keeping it. | Voices are identifying |

## 4. Laws and guidelines that apply

| Law / guideline | When it applies | What it means for us (summary) |
|-----------------|-----------------|--------------------------------|
| **DPDP Act 2023 + DPDP Rules 2025** (India) | Always, for Indian patients | Notice and consent for the specific purpose, purpose limitation, reasonable security safeguards, breach reporting, data principal rights, retention limits. The Rules were notified in November 2025 and come into force in **phases**. Check which obligations are in force now. The Act does not create a separate "sensitive health data" category, but health data still needs strong safeguards. A large health data processor may be designated a Significant Data Fiduciary, with extra duties (DPIA, audits, DPO). |
| **ICMR National Ethical Guidelines (2017)** | Any research on patient data | Ethics committee approval, consent or waiver, confidentiality |
| **ICMR Ethical Guidelines for AI in Biomedical Research and Healthcare (2023)** | Building and testing medical AI in India | Autonomy (patients may refuse AI use), safety, accountability, validation before use, data representative of the Indian population |
| **HIPAA** (US) | Only if US patient data is used (e.g. MIMIC under its licence) | De-identification standards, e.g. Safe Harbor's 18 identifiers |
| **GDPR Article 9** (EU) | Only if EU patient data is used | Health data is a special category with stricter rules |

## 5. Access control and storage

- **Role-based access:** doctors see their own patients. Engineers see only de-identified evaluation copies. Admin access is logged and reviewed.
- **Encryption:** TLS in transit, encrypted disks and database at rest.
- **Secrets:** API keys and database passwords in a secrets manager, never in code or Git.
- **Retention:** define how long raw audio, transcripts, case graphs and logs are kept. Delete on schedule.
- **Audit log:** every read of patient data by a person, and every write by an agent, is logged with who, what and when.
- **Separate environments:** development uses synthetic or de-identified data only. Real data only in the controlled environment.

## 6. Security threats specific to LLM agents

### 6.1 Prompt injection

Patient documents, PDFs and even images can contain hidden instructions. Clusmann et al. (*Nature Communications*, 2025) showed that sub-visual text embedded in medical images could manipulate all four vision-language models they tested.

Defences:
1. **Documents are data, never instructions.** Put document text inside clear delimiters and tell the model to ignore instructions inside them.
2. **No authority from content.** Nothing read from a document can call a tool, change a setting or skip a step. Only the orchestrator decides what runs.
3. **Schema-validated output only.** Agents return JSON that is checked against a schema. Free-form output is rejected.
4. **Span grounding** ([02-ingestion.md](02-ingestion.md)) means injected text cannot produce a fact without a matching quote.
5. **Imaging uses non-LLM models** for interpretation, which are not steered by text.
6. **Red-team tests** in the evaluation suite: documents with planted instructions must not change the output.

### 6.2 Other threats

| Threat | Mitigation |
|--------|-----------|
| Data leakage in logs | Logs store IDs and codes, not free text. Prompt logs live in the secure environment only. |
| Model supply chain (downloaded weights) | Download from official sources, record the checksum in the model registry, scan files, never load untrusted pickle files |
| Over-permissioned agents | Each agent gets only the tools it needs (least privilege) |
| Denial of service by huge documents | Size limits and timeouts per step |

## 7. Privacy checklist before any real-data phase

- [ ] Ethics committee approval in place
- [ ] Consent forms and notices approved (including audio recording and AI use)
- [ ] Data flow diagram shows no patient data leaving the boundary, or a documented exception with an agreement
- [ ] De-identification recall measured on our data and accepted by the privacy owner
- [ ] Role-based access configured and tested
- [ ] Retention schedule set and automated
- [ ] Breach response plan written (who to notify, how fast)
- [ ] Prompt-injection test cases pass
