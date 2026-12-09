"""Evaluate a verifier on FEVER (in-domain) and Climate-FEVER (out-of-domain).

Besides the normal setting, ``--evidence-mode`` runs two ablations that
show whether the model actually reads the evidence:

* ``none``     - all evidence removed; the correct answer is always NOT_ENOUGH_INFO.
* ``shuffled`` - evidence taken from a different claim; correct answer NOT_ENOUGH_INFO.

A model that still says SUPPORTED/REFUTED in those settings is guessing
from the claim's wording.

    python -m misinfo_llm.evaluate --model runs/qwen05b/adapter --dataset fever --n 2000
"""

from __future__ import annotations

import argparse
import json
import random

import numpy as np
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

from .data import load_eval
from .model import Verifier
from .prompts import LABELS


def expected_calibration_error(probs: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    conf, pred = probs.max(1), probs.argmax(1)
    ece = 0.0
    for lo in np.linspace(0, 1, bins, endpoint=False):
        m = (conf > lo) & (conf <= lo + 1 / bins)
        if m.any():
            ece += m.mean() * abs((pred[m] == y[m]).mean() - conf[m].mean())
    return float(ece)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", required=True, help="base model id, merged model dir, or LoRA adapter dir")
    p.add_argument("--dataset", default="fever", choices=["fever", "fever_dev", "climate_fever"])
    p.add_argument("--n", type=int, default=1000)
    p.add_argument("--evidence-mode", default="gold", choices=["gold", "none", "shuffled"])
    p.add_argument("--batch-size", type=int, default=8)
    p.add_argument("--max-len", type=int, default=512)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", help="write metrics JSON here")
    args = p.parse_args(argv)

    data = load_eval(args.dataset, args.n, args.seed)
    claims = [e.claim for e in data]
    evidence = [e.evidence for e in data]
    gold = [e.label for e in data]
    if args.evidence_mode == "none":
        evidence = [[] for _ in data]
        gold = ["NOT_ENOUGH_INFO"] * len(data)
    elif args.evidence_mode == "shuffled":
        rng = random.Random(args.seed)
        perm = list(range(len(data)))
        rng.shuffle(perm)
        evidence = [evidence[perm[i]] if perm[i] != i else [] for i in range(len(data))]
        gold = ["NOT_ENOUGH_INFO"] * len(data)

    verifier = Verifier(args.model, max_len=args.max_len)
    probs = verifier.predict_proba(claims, evidence, args.batch_size).numpy()
    y = np.array([LABELS.index(g) for g in gold])
    pred = probs.argmax(1)

    metrics = {
        "model": args.model,
        "dataset": args.dataset,
        "evidence_mode": args.evidence_mode,
        "n": len(data),
        "accuracy": round(accuracy_score(y, pred), 4),
        "macro_f1": round(f1_score(y, pred, average="macro", labels=[0, 1, 2], zero_division=0), 4),
        "ece": round(expected_calibration_error(probs, y), 4),
        "pred_distribution": {l: int((pred == i).sum()) for i, l in enumerate(LABELS)},
        "confusion_matrix": confusion_matrix(y, pred, labels=[0, 1, 2]).tolist(),
    }
    print(classification_report(y, pred, labels=[0, 1, 2], target_names=LABELS, zero_division=0))
    print(json.dumps(metrics, indent=2))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(metrics, f, indent=2)


if __name__ == "__main__":
    main()
