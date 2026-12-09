"""LoRA supervised fine-tuning of a small instruct model as a claim verifier.

GPU (recommended), roughly 1-2 h on one 24 GB card for 100k examples:
    python -m misinfo_llm.train --base Qwen/Qwen2.5-0.5B-Instruct \
        --n-train 100000 --out runs/qwen05b

CPU smoke test (minutes):
    python -m misinfo_llm.train --base HuggingFaceTB/SmolLM2-135M-Instruct \
        --n-train 2000 --max-len 320 --out runs/smoke
"""

from __future__ import annotations

import argparse
import json
import os

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments, set_seed

from .data import augment, load_fever
from .model import DEFAULT_BASE, pick_device
from .prompts import render_prompt


def answer_suffix(tok) -> str:
    """The text a chat template places after the assistant's content (e.g. '<|im_end|>\\n')."""
    msgs = [{"role": "user", "content": "x"}]
    prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    full = tok.apply_chat_template(msgs + [{"role": "assistant", "content": "ANSWER"}], tokenize=False)
    if not full.startswith(prompt) or "ANSWER" not in full:
        raise ValueError("chat template does not extend the generation prompt; pick another base model")
    return full[full.index("ANSWER", len(prompt)) + len("ANSWER"):]


def encode(tok, ex, max_len: int, suffix: str) -> dict:
    prompt_ids = tok(render_prompt(tok, ex.claim, ex.evidence, max_len), add_special_tokens=False)["input_ids"]
    target_ids = tok(ex.label + suffix, add_special_tokens=False)["input_ids"]
    ids = (prompt_ids + target_ids)[:max_len]
    labels = ([-100] * len(prompt_ids) + target_ids)[:max_len]
    return {"input_ids": ids, "labels": labels}


class Collator:
    def __init__(self, pad_id: int):
        self.pad_id = pad_id

    def __call__(self, batch):
        width = max(len(b["input_ids"]) for b in batch)
        ids = torch.full((len(batch), width), self.pad_id, dtype=torch.long)
        labels = torch.full((len(batch), width), -100, dtype=torch.long)
        mask = torch.zeros((len(batch), width), dtype=torch.long)
        for i, b in enumerate(batch):
            n = len(b["input_ids"])
            ids[i, :n] = torch.tensor(b["input_ids"])
            labels[i, :n] = torch.tensor(b["labels"])
            mask[i, :n] = 1
        return {"input_ids": ids, "labels": labels, "attention_mask": mask}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", default=DEFAULT_BASE)
    p.add_argument("--out", required=True)
    p.add_argument("--n-train", type=int, default=100_000, help="FEVER training claims to sample (max ~228k)")
    p.add_argument("--n-val", type=int, default=1000)
    p.add_argument("--p-no-evidence", type=float, default=0.10)
    p.add_argument("--p-swap-evidence", type=float, default=0.10)
    p.add_argument("--max-len", type=int, default=512)
    p.add_argument("--epochs", type=float, default=1.0)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--batch-size", type=int, default=16)
    p.add_argument("--grad-accum", type=int, default=1)
    p.add_argument("--lora-r", type=int, default=16)
    p.add_argument("--lora-alpha", type=int, default=32)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--merge", action="store_true", help="also save merged full weights to OUT/merged")
    args = p.parse_args(argv)
    set_seed(args.seed)

    tok = AutoTokenizer.from_pretrained(args.base)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    suffix = answer_suffix(tok)

    train = augment(load_fever("train", args.n_train, args.seed), args.p_no_evidence, args.p_swap_evidence, args.seed)
    val = augment(load_fever("validation", args.n_val, args.seed), args.p_no_evidence, args.p_swap_evidence, args.seed + 1)
    train_enc = [encode(tok, ex, args.max_len, suffix) for ex in train]
    val_enc = [encode(tok, ex, args.max_len, suffix) for ex in val]
    print(f"train examples: {len(train_enc)}  val examples: {len(val_enc)}")

    device = pick_device()
    use_bf16 = device == "cuda" and torch.cuda.is_bf16_supported()
    model = AutoModelForCausalLM.from_pretrained(args.base, dtype=torch.bfloat16 if use_bf16 else torch.float32)
    model = get_peft_model(model, LoraConfig(
        r=args.lora_r, lora_alpha=args.lora_alpha, lora_dropout=0.05,
        target_modules="all-linear", task_type="CAUSAL_LM",
    ))
    model.print_trainable_parameters()

    targs = TrainingArguments(
        output_dir=args.out,
        num_train_epochs=args.epochs,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        warmup_steps=max(1, int(0.03 * args.epochs * len(train_enc) / (args.batch_size * args.grad_accum))),
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        bf16=use_bf16,
        logging_steps=10,
        eval_strategy="steps",
        eval_steps=max(50, len(train_enc) // (args.batch_size * args.grad_accum * 5)),
        save_strategy="no",
        report_to=[],
        seed=args.seed,
    )
    trainer = Trainer(model=model, args=targs, train_dataset=train_enc, eval_dataset=val_enc,
                      data_collator=Collator(tok.pad_token_id))
    trainer.train()

    adapter_dir = os.path.join(args.out, "adapter")
    model.save_pretrained(adapter_dir)
    tok.save_pretrained(adapter_dir)
    with open(os.path.join(args.out, "train_config.json"), "w") as f:
        json.dump(vars(args), f, indent=2)
    if args.merge:
        merged = model.merge_and_unload()
        merged.save_pretrained(os.path.join(args.out, "merged"))
        tok.save_pretrained(os.path.join(args.out, "merged"))
    print(f"saved adapter to {adapter_dir}")


if __name__ == "__main__":
    main()
