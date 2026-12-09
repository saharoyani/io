# Results

## Claim-only baseline (no evidence)

TF-IDF + logistic regression trained on 100k FEVER claims, evidence never shown
(`python -m misinfo_llm.baseline`).

| Test set | n | Accuracy | Macro-F1 |
|---|---|---|---|
| FEVER (labelled dev) | 16,039 | 0.531 | 0.536 |
| Climate-FEVER | 1,381 | 0.385 | 0.365 |

Chance is about 0.33. Most of the 0.53 on FEVER comes from wording artefacts
in the claims, and it does not carry over to Climate-FEVER. An evidence-based
model has to beat 0.53 on FEVER to show it uses the evidence at all.

## CPU smoke run: SmolLM2-135M-Instruct, 3k FEVER claims

This run only checks that the pipeline works end to end. It is **not** a
usable model. Settings: LoRA r=16, 1 epoch, 3,602 examples after augmentation,
42 minutes on 4 CPU cores. Evaluated on 300 examples per row.

| Model | Test set | Evidence | Accuracy | Macro-F1 | ECE | Predictions (S / R / NEI) |
|---|---|---|---|---|---|---|
| base, zero-shot | FEVER | gold | 0.293 | 0.151 | 0.693 | 300 / 0 / 0 |
| base, zero-shot | FEVER | none | 0.000 | — | 0.979 | 300 / 0 / 0 |
| base, zero-shot | FEVER | shuffled | 0.000 | — | 0.985 | 300 / 0 / 0 |
| base, zero-shot | Climate-FEVER | gold | 0.483 | 0.217 | 0.511 | 300 / 0 / 0 |
| fine-tuned | FEVER | gold | 0.420 | 0.338 | 0.109 | 231 / 0 / 69 |
| fine-tuned | FEVER | none | **1.000** | — | 0.008 | 0 / 0 / 300 |
| fine-tuned | FEVER | shuffled | **0.780** | — | 0.210 | 66 / 0 / 234 |
| fine-tuned | Climate-FEVER | gold | 0.500 | 0.260 | 0.170 | 292 / 0 / 8 |

In the `none` and `shuffled` rows every correct answer is NOT_ENOUGH_INFO, so
accuracy measures how often the model abstains.

What this shows:

* **Abstention works.** With no evidence the fine-tuned model always says
  NOT_ENOUGH_INFO. With unrelated evidence it does so 78% of the time. The
  base model said SUPPORTED to everything.
* **Refutation was not learned.** The model never predicts REFUTED, which is
  the class that matters most for misinformation. Its 0.42 on FEVER is below
  the claim-only baseline. Its 0.50 on Climate-FEVER is about the share of
  SUPPORTED claims in that set (0.48), so it is no better than always
  answering SUPPORTED.
* Calibration (ECE) improved a lot, from 0.69 to 0.11.

The likely cause is too little capacity and data: 135M parameters and 3k
examples, one epoch. The next step is the full GPU run below. If a 0.5B model
on 100k claims still rarely predicts REFUTED, try class-balanced sampling or a
NLI-pretrained encoder such as DeBERTa-v3, which is a strong and cheaper
alternative for this 3-way task.

## Full run (to do, needs a GPU)

```bash
python -m misinfo_llm.train --base Qwen/Qwen2.5-0.5B-Instruct --n-train 100000 --out runs/qwen05b --merge
for d in fever climate_fever; do python -m misinfo_llm.evaluate --model runs/qwen05b/adapter --dataset $d --n 2000; done
for m in none shuffled; do python -m misinfo_llm.evaluate --model runs/qwen05b/adapter --dataset fever --evidence-mode $m --n 2000; done
```
