"""Ready-to-run QLoRA / LoRA SFT fine-tuning script for DDX-Prototype JSONL dataset.

Run on a GPU machine (e.g. Google Colab T4 / A100 or local CUDA workstation):

    pip install torch transformers peft trl datasets accelerate bitsandbytes
    python scripts/train_lora_ddx.py \
        --base-model Qwen/Qwen2.5-7B-Instruct \
        --train-file data/ddx_training/train.jsonl \
        --val-file data/ddx_training/val.jsonl \
        --output-dir models/medagents-ddx-lora \
        --epochs 3

Note: Local CPU machines without CUDA cannot efficiently backprop 7B+ LLM weights.
Use this script on a GPU runtime, or upload data/ddx_training/train.jsonl directly
to a managed fine-tuning API (OpenAI / Together / Fireworks).
"""

from __future__ import annotations

import argparse
from pathlib import Path


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Fine-tune an open-weights LLM on DDX-Prototype JSONL.")
    p.add_argument("--base-model", default="Qwen/Qwen2.5-7B-Instruct")
    p.add_argument("--train-file", default="data/ddx_training/train.jsonl")
    p.add_argument("--val-file", default="data/ddx_training/val.jsonl")
    p.add_argument("--output-dir", default="models/medagents-ddx-lora")
    p.add_argument("--epochs", type=int, default=3)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--batch-size", type=int, default=4)
    p.add_argument("--grad-accum", type=int, default=4)
    p.add_argument("--lora-r", type=int, default=16)
    p.add_argument("--lora-alpha", type=int, default=32)
    p.add_argument("--max-seq-len", type=int, default=1024)
    return p.parse_args()


def main() -> None:
    args = parse_args()
    try:
        import torch
        from datasets import load_dataset
        from peft import LoraConfig
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
        from trl import SFTConfig, SFTTrainer
    except ImportError as exc:
        raise SystemExit(
            "GPU training packages not installed on this machine.\n"
            "Run on a CUDA GPU / Google Colab with:\n"
            "  pip install torch transformers peft trl datasets accelerate bitsandbytes\n"
            f"Missing package error: {exc}"
        ) from exc

    if not torch.cuda.is_available():
        raise SystemExit("No CUDA GPU detected. Run this script on a GPU machine (e.g. Colab T4).")

    dataset = load_dataset(
        "json",
        data_files={"train": args.train_file, "validation": args.val_file},
    )

    bnb_cfg = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16,
    )
    tokenizer = AutoTokenizer.from_pretrained(args.base_model, use_fast=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        args.base_model,
        quantization_config=bnb_cfg,
        device_map="auto",
    )

    peft_cfg = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=[
            "q_proj",
            "k_proj",
            "v_proj",
            "o_proj",
            "gate_proj",
            "up_proj",
            "down_proj",
        ],
    )

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    sft_cfg = SFTConfig(
        output_dir=str(out_dir),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        warmup_ratio=0.05,
        eval_strategy="epoch",
        save_strategy="epoch",
        logging_steps=10,
        max_length=args.max_seq_len,
        bf16=torch.cuda.is_bf16_supported(),
        fp16=not torch.cuda.is_bf16_supported(),
        report_to="none",
    )

    trainer = SFTTrainer(
        model=model,
        args=sft_cfg,
        train_dataset=dataset["train"],
        eval_dataset=dataset["validation"],
        processing_class=tokenizer,
        peft_config=peft_cfg,
    )
    trainer.train()
    trainer.save_model(str(out_dir))
    tokenizer.save_pretrained(str(out_dir))
    print(f"Saved LoRA adapter to {out_dir}")


if __name__ == "__main__":
    main()
