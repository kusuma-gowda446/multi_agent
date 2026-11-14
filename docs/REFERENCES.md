# References

Sources used in this design. Read the original before relying on any detail. Check guidance documents for newer versions.

## Diagnostic reasoning and error

- Graber ML, Franklin N, Gordon R. **Diagnostic error in internal medicine.** *Arch Intern Med.* 2005;165(13):1493-1499. Premature closure was the most common cognitive cause. https://pubmed.ncbi.nlm.nih.gov/16009864/
- Rodman A, et al. GPT-4 vs clinicians on pretest and posttest probability estimates. *JAMA Network Open*, 2023.
- Gao Y, et al. **Uncertainty estimation in diagnosis generation from large language models: next-word probability is not pre-test probability.** *JAMIA Open*, 2025. doi:10.1093/jamiaopen/ooae154. https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11723528/

## Agentic and multi-agent medical AI

- Nori H, Daswani M, Kelly C, et al. **Sequential Diagnosis with Language Models** (SDBench, MAI-DxO). arXiv:2506.22405, 2025. https://arxiv.org/abs/2506.22405
- Kim Y, et al. **MDAgents: An Adaptive Collaboration of LLMs for Medical Decision-Making.** NeurIPS 2024. https://proceedings.neurips.cc/paper_files/paper/2024/hash/90d1fc07f46e31387978b88e7e057a31-Abstract.html
- Huang J, Chen X, Mishra S, et al. **Large Language Models Cannot Self-Correct Reasoning Yet.** ICLR 2024. https://arxiv.org/abs/2310.01798

## Imaging and explainability

- Saporta A, Gui X, et al. **Benchmarking saliency methods for chest X-ray interpretation.** *Nature Machine Intelligence.* 2022;4:867-878. doi:10.1038/s42256-022-00536-x
- Cohen JP, et al. **TorchXRayVision: A library of chest X-ray datasets and models.** arXiv:2111.00595. https://github.com/mlmed/torchxrayvision (research only, not for medical use)

## Human factors

- Dratsch T, et al. **Automation bias in mammography: the impact of artificial intelligence BI-RADS suggestions on reader performance.** *Radiology*, 2023.
- Prinster D, Mahmood A, Saria S, et al. **Care to Explain? AI Explanation Types Differentially Impact Chest Radiograph Diagnostic Performance and Physician Trust in AI.** *Radiology.* 2024;313(2):e233261. doi:10.1148/radiol.233261

## Security

- Clusmann J, Ferber D, et al. **Prompt injection attacks on vision language models in oncology.** *Nature Communications.* 2025;16:1239. doi:10.1038/s41467-024-55631-x. https://www.nature.com/articles/s41467-024-55631-x

## Datasets

- Fansi Tchango A, et al. **DDXPlus: A New Dataset For Automatic Medical Diagnosis.** NeurIPS 2022 Datasets and Benchmarks. arXiv:2205.09148. https://github.com/mila-iqia/ddxplus
- Synthea synthetic patient generator (FHIR output)
- MIMIC-IV, PhysioNet (credentialed access)

## Evaluation and reporting

- Gallifant J, et al. **The TRIPOD-LLM reporting guideline for studies using large language models.** *Nature Medicine.* 2025;31(1):60-69.
- Vasey B, et al. **Reporting guideline for the early-stage clinical evaluation of decision support systems driven by artificial intelligence: DECIDE-AI.** *BMJ* / *Nature Medicine*, 2022. https://www.equator-network.org/reporting-guidelines/reporting-guideline-for-the-early-stage-clinical-evaluation-of-decision-support-systems-driven-by-artificial-intelligence-decide-ai/

## Regulation, privacy and ethics

- U.S. FDA. **Clinical Decision Support Software: Guidance for Industry and FDA Staff.** Final September 2022; revised January 2026 (current version 29 January 2026). https://www.fda.gov/regulatory-information/search-fda-guidance-documents/clinical-decision-support-software
- Covington. **5 Key Takeaways from FDA's Revised CDS Software Guidance** (January 2026). https://www.cov.com/news-and-insights/insights/2026/01/5-key-takeaways-from-fdas-revised-clinical-decision-support-cds-software-guidance
- CDSCO. **Draft Guidance on Medical Device Software** (October 2025), under the Medical Devices Rules, 2017. Final guidance reported by Emergo by UL (July 2026): https://www.emergobyul.com/news/india-cdsco-finalizes-guidance-medical-device-software. Confirm on https://cdsco.gov.in
- Government of India. **Digital Personal Data Protection Act, 2023** and **DPDP Rules, 2025** (notified November 2025, phased).
- ICMR. **National Ethical Guidelines for Biomedical and Health Research Involving Human Participants**, 2017.
- ICMR. **Ethical Guidelines for Application of Artificial Intelligence in Biomedical Research and Healthcare**, 2023. https://www.icmr.gov.in/ethical-guidelines-for-application-of-artificial-intelligence-in-biomedical-research-and-healthcare
- ICMR. **Standard Treatment Workflows** (copyrighted; permission needed to reproduce). https://stw.icmr.org.in

## Standards and terminology

- SNOMED CT in India via NRCeS (affiliate licence, MLDS): https://www.nrces.in/faqs , https://www.snomed.org/member/india
- NRCeS ABDM FHIR implementation guide, terminology: https://nrces.in/ndhm/fhir/r4/2.0.1/terminology.html
- LOINC (Regenstrief Institute licence)
- HL7 FHIR R4
- ISO 14971 (risk management), IEC 62304 (software lifecycle), ISO 13485 (QMS), IEC 82304-1 (health software)

## Tools

| Tool | Link |
|------|------|
| medspaCy (ConText) | https://pypi.org/project/medspacy |
| Microsoft Presidio | https://microsoft.github.io/presidio |
| Presidio DICOM image redactor | https://microsoft.github.io/presidio/samples/python/example_dicom_image_redactor |
| fhir.resources | https://pypi.org/project/fhir.resources |
| HAPI FHIR | https://hapifhir.io |
| AI4Bharat IndicConformer | https://github.com/AI4Bharat/IndicConformerASR |
| LangGraph human-in-the-loop | https://docs.langchain.com/oss/python/langgraph/interrupts |
| MONAI | https://monai.io |
