# LLM Selection Shortlist for On-Premise Trust Boundary

Prepared by: Hema (Reasoning and Verification Lead)
Reviewed with: Poojitha (Privacy & Security), Clinical Lead
Decision Record: `docs/decisions/0002-llm-selection.md`

## 1. Requirement Constraints
1. **Inside the Trust Boundary:** Zero external API calls with clinical tokens (Rule 1). Must run on local hospital server (e.g., 1x or 2x NVIDIA RTX A6000 48GB / A100 80GB).
2. **Two Independent Families:** Proposer and Verifier Judges must belong to distinct model architectures/families to prevent shared cognitive failure modes (Huang et al., 2024).
3. **Structured Output (JSON schema):** Reliable constrained decoding (vLLM / outlines / guidance).
4. **Permissive Licensing:** Allowed for clinical research within healthcare institutes.

---

## 2. Selected Model Candidates

### Family A (Candidate for Proposer): Meta Llama 3.1 8B Instruct
- **Model Identifier:** `meta-llama/Llama-3.1-8B-Instruct`
- **Family:** Llama (Meta AI)
- **License:** Llama 3.1 Community License (permits commercial and research use under 700M monthly active users).
- **VRAM Footprint:** ~16GB in FP16, ~9GB in AWQ/GPTQ 4-bit (Runs on single 24GB/48GB GPU).
- **Context Length:** 128k tokens.
- **Strengths:** High diagnostic proposal recall, excellent JSON structured output adherence.
- **Intended Role:** Proposes initial hypotheses and finding-disease links; devil's advocate rounds.

### Family B (Candidate for Verifier Judge): Qwen 2.5 14B Instruct / Mistral NeMo 12B Instruct
- **Model Identifier:** `Qwen/Qwen2.5-14B-Instruct`
- **Family:** Qwen (Alibaba Cloud) / Independent Pre-training Corpus
- **License:** Apache 2.0 (Permits unrestricted institutional research and deployment).
- **VRAM Footprint:** ~28GB in BF16, ~10GB in 4-bit.
- **Context Length:** 128k tokens.
- **Strengths:** Distinct training distribution and tokenizer from Llama; high performance on biomedical NLI and reasoning benchmarks; strict exact-quote matching support.
- **Intended Role:** Citation Entailment Judge, Narrative Contradiction Judge.

