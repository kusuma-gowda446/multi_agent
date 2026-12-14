"""Generate a publication-grade, perfectly paced PDF specification of MedAgents architecture."""

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


class NumberedCanvas(canvas.Canvas):
    """Two-pass canvas to dynamically compute and print 'Page X of Y' and running headers."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        self.saveState()
        self.setFont("Helvetica-Bold", 8)
        self.setFillColor(colors.HexColor("#475569"))

        # Running Header (pages > 1)
        if self._pageNumber > 1:
            self.drawString(
                36,
                letter[1] - 28,
                "MedAgents: System Architecture, Technology Stack & AI Model Specification",
            )
            self.setFont("Helvetica", 8)
            self.setFillColor(colors.HexColor("#64748B"))
            self.drawRightString(letter[0] - 36, letter[1] - 28, "System Specification • v1.0")
            self.setStrokeColor(colors.HexColor("#CBD5E1"))
            self.setLineWidth(0.5)
            self.line(36, letter[1] - 32, letter[0] - 36, letter[1] - 32)

        # Running Footer (all pages)
        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.5)
        self.line(36, 34, letter[0] - 36, 34)

        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748B"))
        self.drawString(
            36,
            22,
            "Clinical Decision Support System (Research & Evaluation Edition) • Strict Boundary Isolation",
        )
        page_text = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(letter[0] - 36, 22, page_text)
        self.restoreState()


def build_pdf(filename):
    doc = SimpleDocTemplate(
        filename, pagesize=letter, leftMargin=36, rightMargin=36, topMargin=38, bottomMargin=38
    )

    styles = getSampleStyleSheet()

    # Custom Palette
    c_primary = colors.HexColor("#1E3A8A")  # Deep Navy
    c_secondary = colors.HexColor("#0284C7")  # Bright Blue
    c_dark = colors.HexColor("#0F172A")  # Slate 900
    c_body = colors.HexColor("#334155")  # Slate 700
    c_muted = colors.HexColor("#64748B")  # Slate 500
    c_border = colors.HexColor("#E2E8F0")  # Light Border
    c_bg_light = colors.HexColor("#F8FAFC")  # Light Background
    c_callout_bg = colors.HexColor("#F0FDF4")  # Soft Emerald/Green
    c_callout_border = colors.HexColor("#16A34A")

    # Typography styles
    styles.add(
        ParagraphStyle(
            "DocTitle",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            textColor=c_primary,
            spaceAfter=2,
            alignment=TA_LEFT,
        )
    )

    styles.add(
        ParagraphStyle(
            "DocSubTitle",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=10,
            leading=13,
            textColor=c_secondary,
            spaceAfter=8,
            alignment=TA_LEFT,
        )
    )

    styles.add(
        ParagraphStyle(
            "MetaText",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=10,
            textColor=c_muted,
        )
    )

    styles.add(
        ParagraphStyle(
            "SecHeader",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=11.5,
            leading=15,
            textColor=c_primary,
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=True,
        )
    )

    styles.add(
        ParagraphStyle(
            "SubSecHeader",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=c_dark,
            spaceBefore=5,
            spaceAfter=2,
            keepWithNext=True,
        )
    )

    styles.add(
        ParagraphStyle(
            "BodyCustom",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=11,
            textColor=c_body,
            spaceAfter=3,
        )
    )

    styles.add(
        ParagraphStyle(
            "TableHead",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            leading=9.5,
            textColor=colors.white,
            alignment=TA_LEFT,
        )
    )

    styles.add(
        ParagraphStyle(
            "TableCell",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=7,
            leading=9,
            textColor=c_dark,
        )
    )

    styles.add(
        ParagraphStyle(
            "TableCellBold",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7,
            leading=9,
            textColor=c_dark,
        )
    )

    styles.add(
        ParagraphStyle(
            "TableCellMono",
            parent=styles["Normal"],
            fontName="Courier",
            fontSize=6.5,
            leading=8.5,
            textColor=c_dark,
        )
    )

    styles.add(
        ParagraphStyle(
            "CalloutText",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=10.5,
            textColor=c_dark,
        )
    )

    story = []

    # =========================================================================
    # PAGE 1: TITLE, EXECUTIVE SUMMARY & COMPLETE TECH STACK TABLE
    # =========================================================================
    story.append(Paragraph("MedAgents: Architecture & AI Model Specification", styles["DocTitle"]))
    story.append(
        Paragraph(
            "End-to-End Technology Stack, Pipeline Mechanics, and Neuro-Symbolic Model Integration",
            styles["DocSubTitle"],
        )
    )

    meta_info = [
        [
            Paragraph("<b>System Version:</b> 1.0 (Phase 1-4 Complete)", styles["MetaText"]),
            Paragraph(
                "<b>Target Scope:</b> Acute Undifferentiated Fever (Adults)", styles["MetaText"]
            ),
            Paragraph(
                "<b>Core Paradigm:</b> Neuro-Symbolic Agentic Decision Support", styles["MetaText"]
            ),
        ],
        [
            Paragraph("<b>Evaluation Benchmark:</b> DDXPlus & Local Vignettes", styles["MetaText"]),
            Paragraph(
                "<b>Data Privacy:</b> Zero PHI Egress Boundary Isolation", styles["MetaText"]
            ),
            Paragraph("<b>Clinical Sign-off:</b> Interactive Dual Checkpoints", styles["MetaText"]),
        ],
    ]
    meta_table = Table(meta_info, colWidths=[180, 180, 180])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), c_bg_light),
                ("BOX", (0, 0), (-1, -1), 0.5, c_border),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, c_border),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 4))

    # Executive Summary & Callout
    story.append(Paragraph("1. Executive Summary & Core Safety Philosophy", styles["SecHeader"]))
    story.append(
        Paragraph(
            "<b>MedAgents</b> is an auditable, safety-constrained agentic clinical decision-support system designed to assist licensed physicians "
            "in formulating an evidence-grounded <b>differential diagnosis</b>. Unlike black-box monolithic medical LLMs that directly emit uncalibrated "
            "diagnostic probabilities, MedAgents decouples natural language understanding from mathematical reasoning using a <b>neuro-symbolic architecture</b>.",
            styles["BodyCustom"],
        )
    )

    callout_data = [
        [
            Paragraph(
                "<b>The MedAgents Safety Covenant:</b><br/>"
                "• <b>LLMs Propose, Never Calculate:</b> Probabilities are computed strictly via Bayesian log-odds using curated medical likelihood ratios.<br/>"
                "• <b>Absolute Grounding:</b> Every extracted clinical fact must map character-for-character to source clinical text or is immediately rejected.<br/>"
                "• <b>Dual Model Independence:</b> The verification judge model belongs to an independent architectural lineage from the diagnostic proposer.<br/>"
                "• <b>Deterministic Verifier Supremacy:</b> Rule verifiers override LLM judges; unconfirmed facts (Tier T6) have zero mathematical weight (LR = 1.0).<br/>"
                "• <b>Must-Not-Miss Permanence:</b> Dangerous conditions remain pinned at the top until explicit negative rule-out tests or doctor overrides.",
                styles["CalloutText"],
            )
        ]
    ]
    callout_table = Table(callout_data, colWidths=[540])
    callout_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), c_callout_bg),
                ("BOX", (0, 0), (-1, -1), 1, c_callout_border),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(callout_table)
    story.append(Spacer(1, 4))

    # Complete Tech Stack Table on Page 1
    story.append(Paragraph("2. Layer-by-Layer Technology Stack", styles["SecHeader"]))
    tech_stack_data = [
        [
            Paragraph("Layer", styles["TableHead"]),
            Paragraph("Core Technologies", styles["TableHead"]),
            Paragraph("Repository Paths", styles["TableHead"]),
            Paragraph("Function & Engineering Design", styles["TableHead"]),
        ],
        [
            Paragraph("<b>Presentation / UI</b>", styles["TableCellBold"]),
            Paragraph("Vanilla HTML5, CSS3 Grid/Flexbox, ES6+ JS", styles["TableCell"]),
            Paragraph("ui/index.html", styles["TableCellMono"]),
            Paragraph(
                "Zero-build clinician dashboard with Human Checkpoints 1 (fact confirmation) & 2 (action logging). Displays calibrated probability bands and full provenance audit trails.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>API & Web Service</b>", styles["TableCellBold"]),
            Paragraph("FastAPI 0.112.1, Uvicorn 0.30.6, Pydantic v2, HTTPX", styles["TableCell"]),
            Paragraph("src/api/main.py", styles["TableCellMono"]),
            Paragraph(
                "Asynchronous REST service managing case lifecycles, streaming evaluation runs, OpenAPI Swagger documentation (/docs), and enforcing Pydantic model contracts.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Control & State Machine</b>", styles["TableCellBold"]),
            Paragraph("Python 3.12, Deterministic Finite State Machine (FSM)", styles["TableCell"]),
            Paragraph(
                "src/orchestrator/engine.py<br/>src/orchestrator/dispatch.py",
                styles["TableCellMono"],
            ),
            Paragraph(
                "Governs 13 discrete states (INTAKE &rarr; EXTRACT &rarr; GENERATE &rarr; VERIFY &rarr; SCORE &rarr; PLAN &rarr; CLOSED), token/time budgets, and verifier cache dispatch.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Ingestion & NLP</b>", styles["TableCellBold"]),
            Paragraph("jsonschema 4.23.0, Regex ConText, Span Grounder", styles["TableCell"]),
            Paragraph(
                "src/ingestion/extract.py<br/>src/common/span.py<br/>src/ingestion/coding.py",
                styles["TableCellMono"],
            ),
            Paragraph(
                "Extracts clinical findings from text. Performs assertion tagging (present/absent/possible), character span grounding, and LOINC/SNOMED CT/UCUM normalization.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Storage & Integration</b>", styles["TableCellBold"]),
            Paragraph("PostgreSQL 17, HAPI FHIR JPA, Scoped Graph Engine", styles["TableCell"]),
            Paragraph(
                "docker-compose.yml<br/>src/graph/client.py<br/>src/graph/models.py",
                styles["TableCellMono"],
            ),
            Paragraph(
                "Clinical data mapped to standard FHIR R4 resources. In-memory and persistent scoped case graph enforcing actor write permissions and append-only event logs.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Medical Knowledge Base</b>", styles["TableCellBold"]),
            Paragraph("PyYAML 6.0.2, Versioned CSV/YAML Ontologies", styles["TableCell"]),
            Paragraph(
                "kb/priors.csv<br/>kb/likelihood_ratios.yaml<br/>kb/finding_groups.yaml",
                styles["TableCellMono"],
            ),
            Paragraph(
                "Curated clinical ontologies: demographic/seasonal priors, evidence likelihood ratios (LR+, LR-), finding correlation groups, and emergency red-flag definitions.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Verification Engine</b>", styles["TableCellBold"]),
            Paragraph("Multi-tool Deterministic Rules + Independent NLI/LLM", styles["TableCell"]),
            Paragraph(
                "src/verifiers/*<br/>src/verifiers/citation_judge.py", styles["TableCellMono"]
            ),
            Paragraph(
                "Targeted dispatch checks claims. Deterministic checkers evaluate labs, meds, and timelines. LLM Judge verifies textual entailment against guideline corpora.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Scoring & Calibration</b>", styles["TableCellBold"]),
            Paragraph("Log-odds Bayes, Isotonic Regression (PAVA), Platt", styles["TableCell"]),
            Paragraph(
                "src/reasoning/score.py<br/>src/reasoning/calibration.py", styles["TableCellMono"]
            ),
            Paragraph(
                "Pure mathematical calculation: applies bounded likelihood ratios to demographic priors; applies monotonic step curve calibration to eliminate naive Bayes overconfidence.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Testing & Benchmarks</b>", styles["TableCellBold"]),
            Paragraph("Pytest 8.3.2, Ruff 0.6.0, Synthetic DDXPlus Harness", styles["TableCell"]),
            Paragraph("tests/*<br/>eval/harness.py<br/>eval/ablations.py", styles["TableCellMono"]),
            Paragraph(
                "105 automated unit and integration tests. Evaluates Top-1/3/5 accuracy, MRR, Must-Not-Miss recall, and tests 20 distinct prompt-injection attack vectors.",
                styles["TableCell"],
            ),
        ],
    ]
    tech_table = Table(tech_stack_data, colWidths=[85, 110, 130, 215])
    tech_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), c_primary),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, c_border),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_bg_light]),
                ("TOPPADDING", (0, 0), (-1, -1), 2.2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(KeepTogether([tech_table]))

    # Force clean page break to Page 2
    story.append(PageBreak())

    # =========================================================================
    # PAGE 2: MASTER AI MODEL MATRIX & STAGES 1 TO 4
    # =========================================================================
    story.append(Paragraph("3. Master AI / ML & LLM Model Matrix", styles["SecHeader"]))
    story.append(
        Paragraph(
            "Every model operating in MedAgents is categorized by role, architecture family, prompt contract, and operating constraints:",
            styles["BodyCustom"],
        )
    )

    model_matrix_data = [
        [
            Paragraph("Role / Subsystem", styles["TableHead"]),
            Paragraph("Model & Lineage", styles["TableHead"]),
            Paragraph("Stage Active", styles["TableHead"]),
            Paragraph("Prompt & Schema", styles["TableHead"]),
            Paragraph("Primary Task & Operational Guardrails", styles["TableHead"]),
        ],
        [
            Paragraph("<b>Ambient ASR</b>", styles["TableCellBold"]),
            Paragraph("OpenAI Whisper /<br/>IndicConformer", styles["TableCell"]),
            Paragraph("Stage 1 (Intake)", styles["TableCell"]),
            Paragraph("N/A (Acoustic Audio)", styles["TableCell"]),
            Paragraph(
                "Transcribes doctor-patient dialogue. Tagged as <b>Trust Tier T6</b> (unconfirmed; LR = 1.0) until confirmed by a doctor at Checkpoint 1.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Clinical Extractor</b>", styles["TableCellBold"]),
            Paragraph("Family A:<br/>Llama 3.1 8B /<br/>Qwen 2.5 32B", styles["TableCell"]),
            Paragraph("Stage 2 (EXTRACT)", styles["TableCell"]),
            Paragraph(
                "prompts/extraction/v1.md<br/>EXTRACTION_OUTPUT_SCHEMA", styles["TableCellMono"]
            ),
            Paragraph(
                "Extracts clinical findings, assertions, and values. <b>Exact character span check</b> rejects any extracted fact not found verbatim in source text.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>CXR Specialist</b>", styles["TableCellBold"]),
            Paragraph("TorchXRayVision<br/>DenseNet-121", styles["TableCell"]),
            Paragraph("Parallel (Imaging)", styles["TableCell"]),
            Paragraph("N/A (Vision Classifier)", styles["TableCell"]),
            Paragraph(
                "Predicts thoracic pathologies (consolidation, effusion) at Tier T5. Radiologist report (Tier T3) strictly supersedes model output. Grad-CAM hidden.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Diagnostic Proposer</b>", styles["TableCellBold"]),
            Paragraph("Family A:<br/>Llama 3.1 8B /<br/>Qwen 2.5 32B", styles["TableCell"]),
            Paragraph("Stage 4 (GENERATE)", styles["TableCell"]),
            Paragraph("prompts/proposer/v1.md<br/>PROPOSER_OUTPUT_SCHEMA", styles["TableCellMono"]),
            Paragraph(
                "Proposes rare and broad candidate diseases. <b>Explicitly barred from writing numerical probabilities or percentages.</b> May only cite given finding IDs.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Citation Judge</b>", styles["TableCellBold"]),
            Paragraph(
                "Family B (Indep.):<br/>Qwen 2.5 14B /<br/>Claude 3.5 Haiku", styles["TableCell"]
            ),
            Paragraph("Stage 5 (VERIFY)", styles["TableCell"]),
            Paragraph(
                "prompts/citation-entailment/v1.md<br/>CITATION_JUDGE_OUTPUT_SCHEMA",
                styles["TableCellMono"],
            ),
            Paragraph(
                "Verifies if medical guideline text entails proposed claims. Must provide an exact verbatim quote from the guideline corpus. Cannot alter Bayesian scores alone.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Devil's Advocate</b>", styles["TableCellBold"]),
            Paragraph("Family A:<br/>Llama 3.1 8B /<br/>Qwen 2.5 32B", styles["TableCell"]),
            Paragraph("Stage 7 (LOOP_CHECK)", styles["TableCell"]),
            Paragraph(
                "prompts/devils-advocate/v1.md<br/>DEVILS_ADVOCATE_OUTPUT_SCHEMA",
                styles["TableCellMono"],
            ),
            Paragraph(
                "Counters premature closure. Ingests confirmed findings left unexplained by top-5 hypotheses and proposes alternative or co-occurring dual pathologies.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Baseline Eval LLM</b>", styles["TableCellBold"]),
            Paragraph("Ungrounded Model<br/>(Llama 3.1 / GPT-4)", styles["TableCell"]),
            Paragraph("Offline Evaluation", styles["TableCell"]),
            Paragraph("prompts/differential/v1.md", styles["TableCellMono"]),
            Paragraph(
                "Comparative baseline in eval/ablations.py showing that unconstrained LLM diagnosis suffers from hallucinations, poor calibration, and lack of auditability.",
                styles["TableCell"],
            ),
        ],
    ]
    model_table = Table(model_matrix_data, colWidths=[80, 95, 75, 125, 165])
    model_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), c_secondary),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, c_border),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_bg_light]),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(model_table)
    story.append(Spacer(1, 6))

    # Stage Mechanics: Part 1
    story.append(
        Paragraph("4. Detailed Stage-by-Stage Model Mechanics (Stages 1 to 4)", styles["SecHeader"])
    )

    stages_part1 = [
        (
            "Stage 1: Ambient Capture & ASR Intake",
            "The encounter begins with consented audio capture of the clinician-patient dialogue. Speech is processed through an on-premise ASR engine (Whisper or IndicConformer). "
            "Because speech-to-text models can hallucinate or misinterpret medical homophones (e.g., 'hyperkalemia' vs 'hypokalemia'), all ASR extractions are assigned "
            "<b>Trust Tier T6 (Unconfirmed)</b>. In MedAgents, Tier T6 findings possess a Likelihood Ratio of exactly LR = 1.0—they are mathematically quarantined from altering "
            "diagnostic scores until explicitly affirmed by the physician at Human Checkpoint 1.",
        ),
        (
            "Stage 2: Clinical Ingestion & Anti-Hallucination Span Grounding",
            "Unstructured clinical notes, exam sheets, and transcripts are parsed by Family A using <code>prompts/extraction/v1.md</code>. The model outputs structured JSON containing "
            "the finding name, assertion (present/absent/possible), and an exact quote. The deterministic engine immediately executes <code>src/common/span.py</code>, conducting an "
            "exact character-for-character substring search. If an LLM fabricates a symptom or paraphrases a quote, the span check fails, and the fact is discarded. Validated facts "
            "are mapped to standard ontologies (SNOMED CT for disorders/symptoms, LOINC for labs, and UCUM for units) with sanity bounds checking.",
        ),
        (
            "Parallel Stage: Medical Imaging & Computer Vision Routing",
            "When radiographic studies exist, DICOM headers pass through a lightweight <b>View Classifier</b> (CNN / ViT) to verify scan orientation (frontal vs lateral CXR) before routing. "
            "Thoracic scans are evaluated by <b>TorchXRayVision</b> (pretrained DenseNet-121), outputting presence probabilities for consolidation, effusion, and cardiomegaly at <b>Trust Tier T5</b>. "
            "<b>Safety Gate:</b> A written radiologist report (Tier T3) strictly overrides model inferences. Saliency maps (Grad-CAM) are disabled by default to prevent automation bias.",
        ),
        (
            "Stage 4: Candidate Generation & Claim Proposal",
            "In Round 1 of the reasoning cycle, candidate generation combines three distinct sources: (1) <i>Deterministic KB Priors</i> for common diseases matched to demographic context, "
            "(2) <i>Fixed Must-Not-Miss List</i> for life-threatening emergencies, and (3) <i>Family A LLM Proposer</i> for atypical, tropical, or complex diagnoses. "
            "The LLM proposes candidate hypotheses and structured <i>finding-disease claims</i> (e.g. 'Finding f-003 supports Scrub Typhus'). Under the strict safety covenant, "
            "<b>the LLM is forbidden from emitting probabilities or percentages</b>. It may only cite pre-existing finding IDs in the case graph.",
        ),
    ]

    for title, desc in stages_part1:
        story.append(Paragraph(title, styles["SubSecHeader"]))
        story.append(Paragraph(desc, styles["BodyCustom"]))

    story.append(PageBreak())

    # =========================================================================
    # PAGE 3: STAGES 5 TO 8, EXECUTION MODES, AND ARCHITECTURAL SUMMARY
    # =========================================================================
    story.append(
        Paragraph("4. Detailed Stage-by-Stage Model Mechanics (Stages 5 to 8)", styles["SecHeader"])
    )

    stages_part2 = [
        (
            "Stage 5: Verification & Independent Dual-Model Auditing",
            "Proposed claims are routed via targeted dispatch to specialized verifiers. Deterministic verifiers check lab ranges, timelines, and drug interactions. "
            "When an uncodified claim requires textual validation, the <b>Citation Entailment Judge (Family B)</b> audits the claim against official medical guidelines. "
            "<b>Why Model Independence Matters:</b> Extensive research (Huang et al., 2024) demonstrates that LLMs cannot reliably self-correct because they replicate their own systematic errors. "
            "MedAgents requires Family B (e.g., Qwen 2.5 or Claude 3.5) to audit Family A (Llama 3.1). The Judge must quote an exact sentence from the guideline corpus, verified by span check. "
            "Furthermore, a verified citation without a reviewed KB Likelihood Ratio only adds an explanation citation to the screen; it cannot alter posterior probabilities.",
        ),
        (
            "Stage 6: Mathematical Scoring & Calibration (NO LLM)",
            "Probabilities are computed exclusively by <code>src/reasoning/score.py</code> using log-odds Bayes' Rule:<br/>"
            "&nbsp;&nbsp;&nbsp;&nbsp;<b>log_odds = log(prior_odds) + &Sigma; log(LR_i)</b><br/>"
            "Collinear findings (e.g. thrombocytopenia + leukopenia in Dengue) are grouped using <code>finding_groups.yaml</code> to prevent double-counting evidence. "
            "Weak expert-opinion evidence is clipped to [0.5, 2.0]. Finally, raw posteriors are calibrated using monotonic Isotonic Regression (Pool Adjacent Violators Algorithm) "
            "to correct the inherent overconfidence of naive Bayesian reasoning, displaying scores in calibrated clinical bands: High (&ge;50%), Moderate (&ge;15%), Low (&ge;2%), and Very Low.",
        ),
        (
            "Stage 7: Devil's Advocate & Premature Closure Defense",
            "Between reasoning rounds, the orchestrator computes <i>unexplained findings</i>: confirmed abnormal clinical facts that have no verified supporting link to any of the top 5 hypotheses. "
            "If unexplained findings exist, the <b>Devil's Advocate LLM (Family A)</b> is triggered with <code>prompts/devils-advocate/v1.md</code>. It is instructed: "
            "<i>'The leading diagnoses are X, Y. These findings remain unexplained: Z. What alternative or co-existing dual pathologies explain them?'</i> "
            "This mechanism directly combats premature diagnostic closure—the leading cognitive root cause of clinical diagnostic errors in emergency and outpatient medicine.",
        ),
        (
            "Stage 8: Diagnostic Action Planning & High-Yield Questions",
            "The planning engine uses sensitivity and specificity tables in <code>kb/tests.csv</code> to compute the information gain of potential diagnostic tests. "
            "Tests are ranked by their ability to separate the top candidate hypotheses and rule out must-not-miss conditions, penalized by turnaround time, invasiveness, "
            "monetary cost, and contraindications (e.g. avoiding CT contrast in renal failure). Discriminating unknown symptoms are surfaced as history questions.",
        ),
    ]

    for title, desc in stages_part2:
        story.append(Paragraph(title, styles["SubSecHeader"]))
        story.append(Paragraph(desc, styles["BodyCustom"]))

    story.append(Spacer(1, 4))

    # Execution Modes & Deployment
    story.append(Paragraph("5. Execution Modes & Trust Boundary Deployment", styles["SecHeader"]))
    exec_modes_data = [
        [
            Paragraph("Mode", styles["TableHead"]),
            Paragraph("LLM Mode", styles["TableHead"]),
            Paragraph("Backend Provider & Model Config", styles["TableHead"]),
            Paragraph("Environment & Operational Behavior", styles["TableHead"]),
        ],
        [
            Paragraph("<b>Mode A: Deterministic</b>", styles["TableCellBold"]),
            Paragraph("off", styles["TableCellMono"]),
            Paragraph("None (No model calls)", styles["TableCell"]),
            Paragraph(
                "KB lookups and deterministic verifiers only. Always runs, zero external dependencies. Demonstrates graceful degradation if models are unavailable.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Mode B: Offline Replay</b>", styles["TableCellBold"]),
            Paragraph("replay", styles["TableCellMono"]),
            Paragraph("Cached JSON in eval/replay/demo_records/", styles["TableCellMono"]),
            Paragraph(
                "Zero GPU, zero network calls. Reads pre-recorded responses matching inputs character-for-character. Perfect for offline laptop demonstrations and CI regression tests.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph(
                "<b>Mode C: Live On-Premise</b><br/><i>(Current Machine)</i>",
                styles["TableCellBold"],
            ),
            Paragraph("live", styles["TableCellMono"]),
            Paragraph(
                "OpenAI API on Ollama (localhost:11434):<br/>• Proposer: qwen2.5:3b (Family A)<br/>• Judge: gemma2:2b (Family B)",
                styles["TableCell"],
            ),
            Paragraph(
                "Real-time inference within the hospital trust boundary (INSIDE_BOUNDARY=true). Preserves complete patient privacy without leaking clinical tokens to the public cloud.",
                styles["TableCell"],
            ),
        ],
        [
            Paragraph("<b>Mode D: Hosted APIs</b>", styles["TableCellBold"]),
            Paragraph("live", styles["TableCellMono"]),
            Paragraph("Anthropic (Claude 3.5 Haiku) / OpenAI API", styles["TableCell"]),
            Paragraph(
                "Calls commercial cloud LLMs. Strictly gated: requires MEDAGENTS_ALLOW_EXTERNAL_LLM=synthetic-data-only. Strictly prohibited with real patient PHI.",
                styles["TableCell"],
            ),
        ],
    ]
    exec_table = Table(exec_modes_data, colWidths=[95, 55, 170, 220])
    exec_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), c_primary),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, c_border),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_bg_light]),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(exec_table)
    story.append(Spacer(1, 6))

    # Concluding Summary
    story.append(
        Paragraph("6. Architectural Conformance & Verification Summary", styles["SecHeader"])
    )
    story.append(
        Paragraph(
            "MedAgents proves that clinical decision-support AI does not require ungrounded, end-to-end monolithic generative architectures. "
            "By enforcing a clear separation of concerns—leveraging LLMs where language comprehension and diagnostic imagination are strongest, "
            "while enforcing deterministic verification, log-odds Bayesian mathematics, and interactive clinician checkpoints—the system achieves "
            "reproducibility, absolute traceability, and safety-constrained clinical decision support.",
            styles["BodyCustom"],
        )
    )

    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"Successfully generated refined PDF: {filename}")


if __name__ == "__main__":
    out_pdf = "/home/kusuma/MA/multi_agent/MedAgents_Architecture_and_Tech_Stack_Specification.pdf"
    build_pdf(out_pdf)
