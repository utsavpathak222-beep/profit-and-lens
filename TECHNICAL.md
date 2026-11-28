# Profit & Lens: technical notes

This file explains how the factory works and why it is built this way. Start with the README for setup and results.

## The problem it solves

Visual QA sets for financial documents tend to have one of two weaknesses. Hand-labelled sets are small and contain label errors. Synthetic sets are large but often ask questions about text that is unreadable in the rendered image, so a wrong answer can mean the model failed or the task was broken. Profit & Lens handles both: answers come from the record that produced the document, and an independent OCR engine confirms every task can be answered from the image before it is kept.

## Pipeline

```
seed ──> record ──> HTML/matplotlib ──> clean PNG + evidence boxes ──> degrade (homography) ──> validate (bounds, stamp, OCR) ──> tasks.jsonl
                                                                                                                         └──> rejected.jsonl
```

| Module | Job |
|---|---|
| `pnl/indian.py` | lakh/crore grouping, amounts in words (Indian system), GSTIN with checksum and state code, HSN codes, IFSC, names and places |
| `pnl/records.py` | one consistent record per seed for each family, optionally with one planted anomaly |
| `pnl/render.py` | Jinja templates (3 layouts per family: classic, modern, ledger), optional Hindi headers, rubber stamp, Playwright screenshot, `data-ev` box extraction, matplotlib charts |
| `pnl/degrade.py` | 4 levels of photo damage, with every geometric step applied to the evidence boxes as well |
| `pnl/questions.py` | question templates per family and capability, answers computed from the record |
| `pnl/validate.py` | keeps a task only if its evidence is in frame, readable in size, unstamped and confirmed by OCR |
| `pnl/check.py` | type-aware answer parser and checker |
| `pnl/selftest.py` | mutation test of the checker |
| `pnl/evaluate.py` | model adapters (local OpenVINO, Gemini, plus Anthropic and OpenAI adapters that were not run for this submission), resumable cache, replay mode |
| `pnl/report.py` | accuracy with Wilson 95% intervals by capability, family and level; ladder, audit and refusal metrics; HTML report |

Each record is a pure function of `(family, seed)`, so the whole set is reproducible from `manifest.json`.

## Variation

The 780 images in `tasks/` vary on these axes, each drawn from the seed:

| Axis | Values |
|---|---|
| Family | invoice, bank statement, cheque, P&L, quarterly revenue chart |
| Layout | classic, modern, ledger (charts: three matplotlib styles) |
| Language | English, or English with Hindi (Devanagari) headers: 291 of 780 images |
| Stamp | a rotated rubber stamp over part of the page: 152 images |
| Degradation | level 0 to 3 (rotation up to 3 degrees, perspective, blur, JPEG down to quality 45, gamma, noise, shadow, downscale) |
| Difficulty tier | standard or hard (50%): longer statements (40 to 55 rows over 90 days), charts with value labels removed and only 3 axis ticks, what-if and weekday questions, transposed-digit anomalies |
| Anomaly | none (524 images) or one of 9 planted errors (256 images) |
| Ladder | 60 records rendered at all four levels (240 images), so the effect of damage can be measured on the same content |

Answer types are money (1,329), absent (780), number (625), integer count (560), yes/no (503), choice (360), text (288), date (213) and statement row (159).

## Example tasks

| Family | Capability | Question | Answer |
|---|---|---|---|
| Invoice | compute | What is the total GST charged on this invoice (CGST + SGST + IGST), in rupees? | 169181.63 |
| Invoice | unanswerable | What is the e-way bill number on this invoice? | not present |
| Statement | audit | At most one printed running balance is a typo... Which row's balance is wrong? | none |
| Statement | count | How many credit (deposit) transactions are there in this statement? | 17 |
| Cheque | compute | A cheque in India is valid for three months from its date. If this cheque is presented on 29 August 2026, is it still valid? | no |
| Cheque | numerals | What amount is written in figures on this cheque, in rupees? | 787291.00 |
| P&L | numerals | What is the profit for the year FY 2024-25 in rupees (not lakh)? | 57632000.00 |
| P&L | compute | What is the net profit margin for FY 2024-25? | 1.05 |
| Chart | chart (hard, unlabelled) | What was the revenue in Q1 FY26, in rupees crore? | 414.4 |
| Chart | count | In how many quarters did revenue fall compared with the previous quarter? | 3 |

## Planted anomalies

| Family | Anomaly | What changes on the page |
|---|---|---|
| Invoice | words_mismatch | amount in words differs from the grand total (hard: digits transposed) |
| Invoice | tax_type_wrong | CGST+SGST charged on an inter-state supply, or IGST on an intra-state one |
| Invoice | total_mismatch | printed grand total does not equal the sum of its parts |
| Invoice | line_math | one line's taxable value does not equal quantity x rate (hard: off by 1 to 90 rupees) |
| Invoice | gstin_state | the GSTIN state code does not match the stated place of supply |
| Statement | balance_error | one running balance is wrong |
| Statement | closing_mismatch | the summary closing balance differs from the last row |
| Cheque | amount_mismatch | words and figures disagree |
| P&L | subtotal_mismatch | one subtotal does not equal the sum of its lines |

Audit questions are also asked on clean documents (answer "none" or "yes"), so a model that always reports an error scores badly.

## Validation

A task depends on one or more evidence elements (the printed cells its answer comes from). It is kept only if, for every element:

1. the element's box, after the homography, lies inside the final image and its text height is at least 8 px;
2. no part of it is under the stamp, checked by DOM hit-testing at render time;
3. RapidOCR, run on the degraded image inside that box, reads text with similarity of at least 0.8 to the DOM text.

Chart bars have no text, so they are checked for rule 1 only. Of 5,189 candidate tasks, 372 were rejected: 244 as illegible and 128 as covered by the stamp. `rejected.jsonl` keeps each one with its reason, so the gate can be audited.

Validation uses an OCR engine that is not one of the evaluated models. A model that fails a kept task therefore had readable evidence available.

## Scoring

`check.py` parses the model's reply by the task's answer type:

- **money and number:** accepts Indian or Western grouping, `₹`/`Rs.`, lakh and crore words, parentheses for negatives, a number inside a sentence. Absolute tolerance per template: money must match to the paisa (plus or minus 0.005), P&L profit converted from lakh to rupees allows plus or minus 0.5, values read off labelled charts 0.05, computed percentages 0.1 to 0.15 points, margin estimates from unlabelled charts 1.5 points, and revenue estimates from unlabelled charts 2.5% or 4% of the axis span.
- **date:** day-first, as on Indian documents. `04/05/2026`, `4 May 2026` and `04052026` (cheque date boxes) are 4 May; `05/04/2026` is wrong.
- **absent:** accepts phrasings of "not present" and rejects any value. An absent-style reply to an answerable question is wrong (counted as a false refusal).
- **choice and row:** exactly one option; hedging between two options is wrong.

The mutation self-test generates correct variants and near misses for every template over 1,000 records per family: 32,875 tasks and 272,322 variants, with 0 failures. It runs in `make verify`, so a regression in the checker fails the build.

## Evaluation and reporting

`evaluate.py` sends each image with its question and a fixed suffix asking for the final answer only. Responses are cached in `results/<model>.jsonl`. A crashed run resumes where it stopped, and `replay:<model>` re-scores the cache offline. The report gives:

- accuracy with Wilson 95% intervals, by capability, family and degradation level;
- the ladder: accuracy on the same records at level 0 and level 3, and how many answers broke or were fixed under damage;
- audit confusion: anomalies caught, false alarms on clean documents;
- hallucination rate (a value given for an absent field) and false refusal rate.

## What the results say about the factory

- On the same 206 hard tasks, the local 4B model scores 38.8% against 93.7% for Gemini Flash. The gap is in reasoning (compute 9 of 68, audit 5 of 24), not reading (22 of 24).
- Frontier models are saturated on printed documents. The hard tier moved them only on unlabelled charts and long statements. Raising difficulty further means harder reasoning over the page, not more noise, because the validator removes any task that noise makes unreadable.
- Degradation level barely moved the local model (50.9% at level 0, 53.2% at level 3). This is expected once illegible tasks are filtered out, and it shows the validator works: damage that survives the gate is damage a capable reader can handle.
