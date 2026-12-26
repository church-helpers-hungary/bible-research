# Evaluation

Which model, chunk size and ranking find the right verses. Findings: [method, step 4](../docs/method/04-evaluation.md).

| Folder | Content |
|---|---|
| `data/` | the 198 test questions with their expected verses |
| [`experiments/`](experiments/) | downloading and cutting the texts, the GPU embedding job, experiments E1–E3, E5–E7, E9–E16 |
| [`cross-check/`](cross-check/) | independent re-scoring of E6, E7 and R0, plus experiments E4 and E8 and the word-meaning part of E9 |
| `reports/` | builds the round 1 and round 2 reports from the result files |

Two AI agents did this work in parallel and checked each other: Gemini wrote `experiments/`, Claude wrote `cross-check/`. Some scripts exist in both on purpose. Two separate implementations giving the same numbers is the check, so do not merge them.

The vectors and texts are not in the repository, so most scripts need [steps 1 to 3](../docs/reproduce.md) first. The reports can be rebuilt from the results alone:

```bash
python3 evaluation/reports/combine_report.py && python3 evaluation/reports/combine_report_r2.py
```
