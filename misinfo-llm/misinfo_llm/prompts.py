"""Prompt format and label set shared by training, evaluation and inference.

The model is an *evidence-grounded claim verifier*: it judges a claim only
against the evidence it is given, and must answer NOT_ENOUGH_INFO when the
evidence is missing or irrelevant. It is deliberately not asked to judge
truth from the claim's wording alone (see README, "Why evidence-grounded").
"""

from __future__ import annotations

import re

LABELS = ["SUPPORTED", "REFUTED", "NOT_ENOUGH_INFO"]
LABEL2ID = {label: i for i, label in enumerate(LABELS)}

SYSTEM_PROMPT = (
    "You are a careful fact-checking assistant. Judge the claim ONLY against "
    "the numbered evidence provided, not against your own memory. "
    "Answer SUPPORTED if the evidence confirms the claim, REFUTED if the "
    "evidence contradicts it, and NOT_ENOUGH_INFO if the evidence is missing, "
    "irrelevant, or insufficient. Reply with exactly one label."
)

MAX_EVIDENCE = 5
MAX_EVIDENCE_CHARS = 400

_FEVER_TOKENS = {
    "-LRB-": "(", "-RRB-": ")", "-LSB-": "[", "-RSB-": "]",
    "-LCB-": "{", "-RCB-": "}", "-COLON-": ":", "``": '"', "''": '"',
}


def clean_text(text: str) -> str:
    """Undo FEVER/PTB tokenisation artefacts and normalise whitespace."""
    for token, repl in _FEVER_TOKENS.items():
        text = text.replace(token, repl)
    text = re.sub(r"\s+([,.;:!?%)\]])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def format_user_message(claim: str, evidence: list[str]) -> str:
    lines = [f"Claim: {claim.strip()}", "", "Evidence:"]
    if evidence:
        for i, sent in enumerate(evidence[:MAX_EVIDENCE], start=1):
            sent = sent.strip()
            if len(sent) > MAX_EVIDENCE_CHARS:
                sent = sent[:MAX_EVIDENCE_CHARS].rstrip() + "…"
            lines.append(f"[{i}] {sent}")
    else:
        lines.append("(none provided)")
    lines += ["", "Verdict (SUPPORTED, REFUTED or NOT_ENOUGH_INFO):"]
    return "\n".join(lines)


def build_messages(claim: str, evidence: list[str]) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": format_user_message(claim, evidence)},
    ]


def render_prompt(tokenizer, claim: str, evidence: list[str], max_len: int | None = None) -> str:
    """Chat-templated prompt ending at the assistant turn.

    If ``max_len`` is given, evidence sentences are dropped from the end until
    the prompt (plus room for the answer) fits, so the claim and the answer
    slot are never truncated.
    """
    evidence = list(evidence[:MAX_EVIDENCE])
    while True:
        text = tokenizer.apply_chat_template(
            build_messages(claim, evidence), tokenize=False, add_generation_prompt=True
        )
        if max_len is None or not evidence:
            return text
        if len(tokenizer(text, add_special_tokens=False)["input_ids"]) + 16 <= max_len:
            return text
        evidence = evidence[:-1]
