"""Loading a (base or fine-tuned) model and scoring the three verdicts.

Instead of free-form generation, the verifier scores each label as a
continuation of the prompt and normalises the three sequence log-probabilities
into a probability distribution. This never produces an off-format answer and
gives a confidence that can be calibrated and thresholded.
"""

from __future__ import annotations

import os

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from .prompts import LABELS, render_prompt

DEFAULT_BASE = "Qwen/Qwen2.5-0.5B-Instruct"


def pick_device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def load(model_path: str, device: str | None = None):
    """``model_path`` may be a full model or a LoRA adapter directory."""
    device = device or pick_device()
    dtype = torch.bfloat16 if device == "cuda" else torch.float32
    adapter_cfg = os.path.join(model_path, "adapter_config.json")
    if os.path.isfile(adapter_cfg):
        from peft import AutoPeftModelForCausalLM

        model = AutoPeftModelForCausalLM.from_pretrained(model_path, dtype=dtype)
        model = model.merge_and_unload()
    else:
        model = AutoModelForCausalLM.from_pretrained(model_path, dtype=dtype)
    tok = AutoTokenizer.from_pretrained(model_path)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model.to(device).eval()
    return model, tok


class Verifier:
    def __init__(self, model_path: str = DEFAULT_BASE, device: str | None = None, max_len: int = 512):
        self.model, self.tok = load(model_path, device)
        self.device = next(self.model.parameters()).device
        self.max_len = max_len
        self.label_ids = [self.tok(l, add_special_tokens=False)["input_ids"] for l in LABELS]

    @torch.no_grad()
    def predict_proba(self, claims: list[str], evidences: list[list[str]], batch_size: int = 8) -> torch.Tensor:
        """Return an (N, 3) tensor of label probabilities in ``LABELS`` order."""
        out = []
        for start in range(0, len(claims), batch_size):
            seqs, spans = [], []
            for claim, ev in zip(claims[start:start + batch_size], evidences[start:start + batch_size]):
                prompt = self.tok(render_prompt(self.tok, claim, ev, self.max_len), add_special_tokens=False)["input_ids"]
                for lab in self.label_ids:
                    seqs.append(prompt + lab)
                    spans.append((len(prompt), len(prompt) + len(lab)))
            width = max(map(len, seqs))
            ids = torch.full((len(seqs), width), self.tok.pad_token_id, dtype=torch.long)
            mask = torch.zeros_like(ids)
            for i, s in enumerate(seqs):
                ids[i, : len(s)] = torch.tensor(s)
                mask[i, : len(s)] = 1
            logits = self.model(input_ids=ids.to(self.device), attention_mask=mask.to(self.device)).logits.float()
            logp = torch.log_softmax(logits, dim=-1)
            scores = []
            for i, (a, b) in enumerate(spans):
                targets = ids[i, a:b].to(self.device)
                scores.append(logp[i, a - 1 : b - 1].gather(-1, targets[:, None]).sum())
            scores = torch.stack(scores).view(-1, len(LABELS))
            out.append(torch.softmax(scores, dim=-1).cpu())
        return torch.cat(out)

    def verify(self, claim: str, evidence: list[str]) -> dict:
        probs = self.predict_proba([claim], [evidence])[0]
        return {
            "verdict": LABELS[int(probs.argmax())],
            "probabilities": {l: round(float(p), 4) for l, p in zip(LABELS, probs)},
            "evidence": evidence,
        }
