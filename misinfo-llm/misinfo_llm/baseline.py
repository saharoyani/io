"""Claim-only baseline: TF-IDF + logistic regression that never sees evidence.

Whatever accuracy this reaches is the share of the benchmark that can be
"solved" from the claim's wording alone. Report it next to the LLM's numbers:
an LLM result is only interesting to the extent it beats this baseline and
holds up under the evidence ablations in ``evaluate.py``.

    python -m misinfo_llm.baseline --n-train 100000
"""

from __future__ import annotations

import argparse
import json

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.pipeline import make_pipeline

from .data import load_climate_fever, load_fever


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--n-train", type=int, default=100_000)
    p.add_argument("--n-test", type=int, default=None)
    args = p.parse_args(argv)

    train = load_fever("train", args.n_train)
    clf = make_pipeline(TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True),
                        LogisticRegression(max_iter=2000, C=4.0))
    clf.fit([e.claim for e in train], [e.label for e in train])

    results = {}
    for name, data in [("fever", load_fever("test", args.n_test)), ("climate_fever", load_climate_fever(args.n_test))]:
        pred = clf.predict([e.claim for e in data])
        gold = [e.label for e in data]
        results[name] = {"n": len(data), "accuracy": round(accuracy_score(gold, pred), 4),
                         "macro_f1": round(f1_score(gold, pred, average="macro"), 4)}
    print(json.dumps({"claim_only_baseline": results}, indent=2))


if __name__ == "__main__":
    main()
