"""Dataset loading.

Training: FEVER with gold evidence (copenlu/fever_gold_evidence), CC BY-SA 3.0.
Out-of-domain evaluation: Climate-FEVER (tdiggelm/climate_fever), real-world
climate claims with Wikipedia evidence.

Two augmentations push the model to rely on evidence rather than on the
claim's wording (FEVER claims are known to leak the label; Schuster et al.,
2019, "Towards Debiasing Fact Verification Models"):

* ``p_no_evidence``: drop all evidence -> label NOT_ENOUGH_INFO.
* ``p_swap_evidence``: replace evidence with evidence from an unrelated
  claim -> label NOT_ENOUGH_INFO.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from datasets import load_dataset

from .prompts import LABELS, MAX_EVIDENCE, clean_text


@dataclass
class Example:
    claim: str
    evidence: list[str]
    label: str
    source: str = ""
    meta: dict = field(default_factory=dict)


_FEVER_LABELS = {"SUPPORTS": "SUPPORTED", "REFUTES": "REFUTED", "NOT ENOUGH INFO": "NOT_ENOUGH_INFO"}


def _dedupe(sents: list[str]) -> list[str]:
    seen, out = set(), []
    for s in sents:
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def load_fever(split: str, n: int | None = None, seed: int = 0) -> list[Example]:
    """split: train | validation | test (the latter two are FEVER's labelled dev sets)."""
    ds = load_dataset("copenlu/fever_gold_evidence", split=split)
    if n is not None and n < len(ds):
        ds = ds.shuffle(seed=seed).select(range(n))
    out = []
    for row in ds:
        ev = _dedupe([clean_text(e[2]) for e in row["evidence"]])[:MAX_EVIDENCE]
        out.append(Example(clean_text(row["claim"]), ev, _FEVER_LABELS[row["label"]], "fever"))
    return out


_CLIMATE_LABELS = {0: "SUPPORTED", 1: "REFUTED", 2: "NOT_ENOUGH_INFO"}  # 3 = DISPUTED, skipped


def load_climate_fever(n: int | None = None, seed: int = 0) -> list[Example]:
    ds = load_dataset("tdiggelm/climate_fever", split="test", revision="refs/convert/parquet")
    out = []
    for row in ds:
        if row["claim_label"] not in _CLIMATE_LABELS:
            continue
        ev = _dedupe([clean_text(e["evidence"].strip('"')) for e in row["evidences"]])
        out.append(Example(row["claim"].strip(), ev, _CLIMATE_LABELS[row["claim_label"]], "climate_fever"))
    if n is not None and n < len(out):
        out = random.Random(seed).sample(out, n)
    return out


def augment(examples: list[Example], p_no_evidence: float, p_swap_evidence: float, seed: int = 0) -> list[Example]:
    """Return examples plus evidence-ablated copies labelled NOT_ENOUGH_INFO."""
    rng = random.Random(seed)
    pool = [e.evidence for e in examples if e.evidence]
    extra = []
    for ex in examples:
        r = rng.random()
        if r < p_no_evidence:
            extra.append(Example(ex.claim, [], "NOT_ENOUGH_INFO", ex.source + "+no_evidence"))
        elif r < p_no_evidence + p_swap_evidence and pool:
            other = rng.choice(pool)
            if other != ex.evidence:
                extra.append(Example(ex.claim, other, "NOT_ENOUGH_INFO", ex.source + "+swapped_evidence"))
    out = examples + extra
    rng.shuffle(out)
    return out


def load_eval(name: str, n: int | None, seed: int = 0) -> list[Example]:
    if name == "fever":
        return load_fever("test", n, seed)
    if name == "fever_dev":
        return load_fever("validation", n, seed)
    if name == "climate_fever":
        return load_climate_fever(n, seed)
    raise ValueError(f"unknown eval set {name!r}")


assert set(_FEVER_LABELS.values()) == set(LABELS)
