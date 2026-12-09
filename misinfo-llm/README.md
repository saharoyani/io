# misinfo-llm

A small, fully open (Apache-2.0 code, open weights, open data) language model for
**misinformation detection by evidence-grounded claim verification**.

Given a claim and some evidence, it answers one of:

| Verdict | Meaning |
|---|---|
| `SUPPORTED` | the evidence confirms the claim |
| `REFUTED` | the evidence contradicts the claim (likely misinformation) |
| `NOT_ENOUGH_INFO` | the evidence is missing, irrelevant or insufficient |

along with a probability for each verdict.

It is a LoRA fine-tune of a sub-1B instruct model (default
[Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct);
[SmolLM2-135M/360M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct)
also work), small enough to run on a laptop CPU.

## Why evidence-grounded, and not a "fake news detector"

Most small "fake news" classifiers are trained to label a text as fake or real
from its wording alone. That approach has a well-documented failure mode: the
models learn dataset artefacts rather than truth.

* The popular ISOT / "Fake and Real News" datasets can be separated almost
  perfectly by whether an article begins with `(Reuters)`.
* In LIAR-style datasets, the speaker and the topic predict the label.
* Even FEVER claims leak their labels through wording such as "only", "never"
  and "failed to" (Schuster et al., 2019). This repo measures that leak: a
  **claim-only TF-IDF classifier reaches 53% accuracy on FEVER** with three
  classes (chance is 33%), and drops to 38.5% on Climate-FEVER.

A 0.5B-parameter model also has very little reliable world knowledge, and its
knowledge freezes at training time, while misinformation is about current
events. So this model is trained to **reason over evidence you supply or
retrieve**, and to say `NOT_ENOUGH_INFO` when it has none. Its knowledge comes
from your corpus, so you can audit and update the corpus.

Two training augmentations enforce this (`misinfo_llm/data.py`):

* **no evidence → `NOT_ENOUGH_INFO`** (10% extra examples)
* **evidence from an unrelated claim → `NOT_ENOUGH_INFO`** (10% extra examples)

`evaluate.py --evidence-mode none|shuffled` checks that the model really does
abstain in both cases.

## Install

```bash
cd misinfo-llm
pip install -e ".[dev]"
pytest -q
```

## Train

GPU (one 24 GB card, roughly 1–2 h):

```bash
python -m misinfo_llm.train --base Qwen/Qwen2.5-0.5B-Instruct --n-train 100000 --out runs/qwen05b --merge
```

CPU smoke test (about 45 minutes on 4 cores; checks that the pipeline works, does not produce a usable model):

```bash
python -m misinfo_llm.train --base HuggingFaceTB/SmolLM2-135M-Instruct --n-train 3000 --max-len 320 --batch-size 8 --lr 3e-4 --out runs/smoke
```

## Evaluate

```bash
python -m misinfo_llm.baseline                       # claim-only artefact baseline
python -m misinfo_llm.evaluate --model runs/qwen05b/adapter --dataset fever --n 2000
python -m misinfo_llm.evaluate --model runs/qwen05b/adapter --dataset climate_fever --n 1000   # out-of-domain
python -m misinfo_llm.evaluate --model runs/qwen05b/adapter --dataset fever --evidence-mode shuffled
```

`--model` accepts a Hub id (zero-shot), a LoRA adapter folder, or merged weights.
Reports include accuracy, macro-F1, a confusion matrix and expected calibration error.

## Use

```bash
# evidence you provide
python -m misinfo_llm.predict --model runs/qwen05b/adapter \
  --claim "The Eiffel Tower is in Berlin." \
  --evidence "The Eiffel Tower is a wrought-iron lattice tower in Paris, France."

# evidence retrieved with BM25 from your own trusted corpus
python -m misinfo_llm.predict --model runs/qwen05b/adapter \
  --corpus examples/corpus.txt --claims-file examples/claims.txt --min-confidence 0.6
```

```python
from misinfo_llm.model import Verifier
v = Verifier("runs/qwen05b/adapter")
v.verify("The MMR vaccine causes autism.",
         ["Large studies involving millions of children have found no link between the MMR vaccine and autism."])
# {'verdict': 'REFUTED', 'probabilities': {...}, 'evidence': [...]}
```

The model scores each verdict's log-likelihood instead of generating free
text, so it never returns an off-format answer and the probabilities can be
thresholded (`--min-confidence`).

## Results

See [RESULTS.md](RESULTS.md).

## Data

| Dataset | Use | Licence |
|---|---|---|
| [FEVER](https://fever.ai) via `copenlu/fever_gold_evidence` | train / in-domain test | CC BY-SA 3.0 (Wikipedia) |
| [Climate-FEVER](https://huggingface.co/datasets/tdiggelm/climate_fever) | out-of-domain test (the 154 `DISPUTED` claims are excluded) | CC BY-SA |

Because FEVER's text comes from Wikipedia under CC BY-SA, check whether
share-alike obligations apply to the released weights before you publish them.

## Limitations — read before deploying

* **The model is only as good as its evidence.** If a retriever surfaces a
  misleading source, the model will faithfully "verify" against it. BM25 is a
  baseline; for real use, pair the model with a curated corpus or a stronger retriever.
* **Domain shift.** FEVER claims are short, synthetic, encyclopedic sentences.
  Real misinformation is often satire, missing context, misleading framing,
  cherry-picked statistics, manipulated media, or claims about events that
  happened after Wikipedia was written. None of these is covered. The
  Climate-FEVER numbers indicate how much performance drops off-domain.
* **English only.**
* **`NOT_ENOUGH_INFO` is not "true".** Unverifiable is not the same as
  harmless or false.
* **Do not use it for automated moderation decisions about people or their
  speech.** Use it to triage claims for human fact-checkers.
