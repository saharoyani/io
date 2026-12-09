"""Verify a claim from the command line.

With explicit evidence:
    python -m misinfo_llm.predict --model runs/qwen05b/adapter \
        --claim "The Eiffel Tower is in Berlin." \
        --evidence "The Eiffel Tower is a wrought-iron lattice tower in Paris, France."

With evidence retrieved (BM25) from your own trusted corpus:
    python -m misinfo_llm.predict --model runs/qwen05b/adapter \
        --corpus examples/corpus.txt --claim "Vaccines cause autism."

Claims from a file (one per line), JSONL output:
    python -m misinfo_llm.predict --model ... --corpus ... --claims-file claims.txt
"""

from __future__ import annotations

import argparse
import json
import sys

from .model import DEFAULT_BASE, Verifier
from .retrieval import BM25Retriever


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default=DEFAULT_BASE)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--claim")
    g.add_argument("--claims-file")
    p.add_argument("--evidence", action="append", default=[], help="evidence sentence (repeatable)")
    p.add_argument("--corpus", help=".txt (one passage per line) or .jsonl with a 'text' field")
    p.add_argument("--k", type=int, default=3, help="evidence sentences to retrieve")
    p.add_argument("--min-confidence", type=float, default=0.0,
                   help="report NOT_ENOUGH_INFO when the top probability is below this")
    args = p.parse_args(argv)

    claims = [args.claim] if args.claim else [l.strip() for l in open(args.claims_file) if l.strip()]
    retriever = BM25Retriever.from_file(args.corpus) if args.corpus else None
    verifier = Verifier(args.model)

    for claim in claims:
        evidence = list(args.evidence)
        if retriever:
            evidence += retriever.search(claim, k=args.k)
        result = {"claim": claim, **verifier.verify(claim, evidence)}
        if max(result["probabilities"].values()) < args.min_confidence:
            result["verdict"] = "NOT_ENOUGH_INFO"
            result["note"] = "below confidence threshold"
        json.dump(result, sys.stdout, ensure_ascii=False)
        sys.stdout.write("\n")


if __name__ == "__main__":
    main()
