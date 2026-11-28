# Profit & Lens

A visual task factory for Indian financial documents. It generates GST invoices, bank statements, cheques, P&L statements and quarterly charts from seeded synthetic records, photographs them badly on purpose, and writes questions whose answers are computed from the record, not labelled by hand. Every printed value a task depends on must be read back by an independent OCR engine before the task is kept, and every answer is scored by a deterministic checker that has been mutation-tested.

Built solo for the Innodata AI Hackathon, Track 2 (Visual Task Factory).

## Run it

Everything below runs offline with no API keys.

```bash
docker build -t profit-and-lens .
docker run --rm profit-and-lens          # make verify: tests, checker self-test, fresh build, replay scoring
```

Without Docker (Python 3.12):

```bash
pip install -r requirements.txt
python -m playwright install chromium
make verify
```

Other targets:

| Command | What it does |
|---|---|
| `make smoke` | 10 documents per family into `build/smoke`, about a minute |
| `make tasks N=120` | the full validated set into `tasks/` (OCR validation on) |
| `make eval MODEL=local` | runs the free local model (needs `pip install -r requirements-local.txt` and the model folder) |
| `make eval MODEL=replay:local` | re-scores saved responses without calling any model |
| `make report` | `results/report.html` and `results/summary.json` |

## What is in the repo

| Path | Contents |
|---|---|
| `tasks/` | 4,817 validated tasks over 780 images, with `manifest.json` and `rejected.jsonl` (372 rejected tasks and the reason) |
| `results/` | the full-set run of a free local model (Qwen3-VL-4B, int4, OpenVINO on an Intel Arc GPU), scored, plus the HTML report |
| `probe/` | a separate 80-image build (seeds from 1000) and the 206 hardest answerable tasks from it, with saved responses from Gemini 3.8 Flash, Gemini 3.1 Pro and the local model |
| `pnl/` | the generator, degrader, validator, checker, evaluator and report |
| `tests/` | unit tests for Indian number formatting, the GSTIN checksum and the checker |

## Results

### Full set, free local model (4,817 tasks)

Qwen3-VL-4B-Instruct (int4): **51.8%** (95% CI 50.4 to 53.2).

| Capability | Tasks | Accuracy |
|---|---:|---:|
| Read a printed field | 597 | 85.8% |
| Say "not present" when the field is absent | 780 | 85.8% |
| Chart reading and estimation | 448 | 76.1% |
| Numerals (cheque words vs figures, Indian grouping) | 610 | 73.1% |
| Count rows or items | 560 | 31.6% |
| Audit (find the deliberate error) | 556 | 19.8% |
| Compute (sums, filters, what-if) | 1,266 | 19.1% |

The small model reads well and fails at reasoning over what it read. It caught 15 of 220 planted errors and raised a false alarm on 241 of 336 clean documents. It invented a value for 14.2% of questions about fields that are not on the page.

### Probe, same 206 hard tasks for all three models

| | Gemini 3.8 Flash | Gemini 3.1 Pro | Qwen3-VL-4B (local) |
|---|---:|---:|---:|
| **Overall (206)** | **93.7%** (89.5 to 96.3) | **92.7%** (88.3 to 95.5) | **38.8%** (32.4 to 45.6) |
| Read (24) | 24 | 24 | 22 |
| Numerals (26) | 26 | 26 | 17 |
| Count (25) | 25 | 25 | 9 |
| Audit (24) | 24 | 24 | 5 |
| Compute (68) | 65 | 65 | 9 |
| Chart (39) | 29 | 27 | 18 |
| Invoice / P&L / cheque (129) | 129 | 129 | 53 |
| Statement (35) | 32 | 32 | 9 |
| Chart family (42) | 32 | 30 | 18 |

The probe holds only answerable hard-tier tasks, so it has no "not present" questions.

Frontier models are saturated on printed invoices, P&L statements and cheques, including the hard tier. The questions that still separate them are estimates from unlabelled charts and multi-step reasoning over long bank statements. That is where the next version of the factory should spend its budget.

## How a task is made

1. **Record.** A seeded RNG builds a consistent financial record: valid GSTINs with checksum and state code, HSN codes, CGST+SGST or IGST by place of supply, running balances, Indian lakh/crore grouping, amounts in words. Some records carry one planted error (9 types, such as a words/figures mismatch on a cheque, the wrong tax type for the place of supply, a broken running balance, a P&L subtotal that does not add up).
2. **Render.** Jinja HTML templates rendered with Playwright. Every printed value carries a `data-ev` attribute, so its exact box on the page is known. Charts are drawn with matplotlib with their bar boxes recorded.
3. **Degrade.** Four levels from clean scan to bad phone photo: rotation, perspective, blur, JPEG, gamma, noise, shadow, scale, plus an optional rubber stamp. Each geometric step is one homography applied to the image and to every evidence box, so the boxes stay exact.
4. **Ask.** Question templates per family and capability, with answers computed from the record. Half the documents get the hard tier (longer statements, removed chart labels, what-if questions, weekday reasoning).
5. **Validate.** A task is kept only if every element it depends on is inside the image, tall enough to read, not under the stamp, and read back by RapidOCR (an engine that is not one of the evaluated models) with at least 0.8 similarity to what the DOM says is printed.
6. **Score.** Answers are parsed by type (money, number, date, yes/no, choice, absent) and checked against the reference with a per-question tolerance.

## Validation evidence

- **Checker mutation test:** 32,875 tasks, 272,322 answer variants, 0 failures. The checker must accept every correctly formatted variant (`15,53,488.00`, `15.53488 lakh`, `04052026` from cheque date boxes) and reject every near miss (one step off, x10, day and month swapped, opposite yes/no, wrong row, a refusal on an answerable question). Run it with `make selftest`.
- **Independent OCR gate:** 372 of 5,189 candidate tasks were rejected (244 illegible, 128 under the stamp). Every rejection and its reason is in `tasks/rejected.jsonl`.
- **Degradation ladder:** 60 records were rendered at all four levels, giving 345 same-question pairs at level 0 and level 3. The local model scored 56.8% and 54.5%. Because the validator removes anything a strong OCR engine cannot read, degradation tests robustness, not guesswork on unreadable text.
- **Unit tests:** 10 tests (`make test`).

## Cost

The full-set run used a local model and cost nothing. The Gemini probe was run once on Vertex AI and its responses are saved, so `make verify` re-scores them without any API call. To call Gemini yourself, set `PNL_GCP_PROJECT` to your own Google Cloud project; those calls are billed to it.

## Limits

- The documents are synthetic. Layouts vary by template, fonts and seeds, but they are not scans of real documents.
- Bank, merchant and person names appear only for realism. Every account number, IFSC, GSTIN, amount and name pairing is generated from a seed and does not describe a real account, business or transaction.
- The probe has 206 tasks, enough to see the saturation pattern but with wide confidence intervals (about plus or minus 4 points).
- All runs use one prompt format. A different prompt could move the local model's numbers.
- Numeric answers are scored on the first number in the reply, so a hedged "X or Y" would be judged on X. None of the saved responses does this.
