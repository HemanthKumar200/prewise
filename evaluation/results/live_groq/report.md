# Evaluation report

## Dataset and methodology

Dataset `dataset.json` contains 50 synthetic events. Each variant processes the events in order using a fresh SQLite database. Labels cover score, route, four qualification fields and identity handling. Replays count as separate events. This development regression dataset is not a representative holdout.

**Important:** Offline mode compares two deterministic extractors; it is not evidence of LLM quality. Live mode runs the selected provider with the two versioned prompts and the same labelled data. Any provider fallback is counted and reported. Live model/prompt metrics require a configured key or local Ollama model.

| Provider / variant | Grade accuracy | Hot recall | Fields | Route | Duplicate | p50 ms | p95 ms | USD/lead | Fallbacks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| groq / v1 | 92.0% | 75.0% | 93.5% | 92.0% | 100.0% | 4473.01 | 8443.35 | unknown | 0 |
| groq / v2 | 100.0% | 100.0% | 98.5% | 100.0% | 100.0% | 7238.38 | 7869.48 | unknown | 0 |

## groq / v1

Actual label rows, predicted columns.

| Actual / predicted | Hot | Warm | Cold |
|---|---:|---:|---:|
| Hot | 12 | 2 | 2 |
| Warm | 0 | 14 | 0 |
| Cold | 0 | 0 | 20 |

| Class | Precision | Recall | Support |
|---|---:|---:|---:|
| Hot | 100.0% | 75.0% | 16 |
| Warm | 87.5% | 100.0% | 14 |
| Cold | 90.9% | 100.0% | 20 |

Field accuracy: need 96.0%, budget 90.0%, timeline 90.0%, authority 98.0%.

Mean pipeline latency 4219.72 ms; input/output tokens 24346/25216; overall identity correctness 100.0%. Latency includes DB and extraction, not real delivery. Replay latency is the stored original event latency.

### Failures

| Case | Expected grade / route | Actual grade / route | Field errors |
|---|---|---|---|
| h02 | Hot / booking_invite | Cold / park | need, budget, timeline |
| h03 | Hot / booking_invite | Cold / park | need, budget, timeline |
| h05 | Hot / booking_invite | Warm / warm_followup | timeline |
| h08 | Hot / booking_invite | Warm / clarification | timeline |
| w05 | Warm / warm_followup | Warm / warm_followup | timeline |
| c05 | Cold / park | Cold / park | budget |
| c06 | Cold / park | Cold / park | budget, authority |
| c07 | Cold / park | Cold / park | budget |

## groq / v2

Actual label rows, predicted columns.

| Actual / predicted | Hot | Warm | Cold |
|---|---:|---:|---:|
| Hot | 16 | 0 | 0 |
| Warm | 0 | 14 | 0 |
| Cold | 0 | 0 | 20 |

| Class | Precision | Recall | Support |
|---|---:|---:|---:|
| Hot | 100.0% | 100.0% | 16 |
| Warm | 100.0% | 100.0% | 14 |
| Cold | 100.0% | 100.0% | 20 |

Field accuracy: need 100.0%, budget 96.0%, timeline 100.0%, authority 98.0%.

Mean pipeline latency 5603.96 ms; input/output tokens 33070/24051; overall identity correctness 100.0%. Latency includes DB and extraction, not real delivery. Replay latency is the stored original event latency.

### Failures

| Case | Expected grade / route | Actual grade / route | Field errors |
|---|---|---|---|
| c01 | Cold / park | Cold / park | authority |
| c05 | Cold / park | Cold / park | budget |
| c07 | Cold / park | Cold / park | budget |

## Interpretation

Configured model(s) - openai/gpt-oss-20b.
Metrics include routing rules, safety checks, duplicate events and any fallback. Replays reuse the stored result. Fallbacks require human review. Provider usage is reported where available. An unknown price means billing was not estimated.
