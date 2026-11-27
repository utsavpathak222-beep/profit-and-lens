PY ?= python
N ?= 120
MODEL ?= replay:gemini-flash
LIMIT ?=

.PHONY: test selftest smoke tasks eval report verify clean

test:            ## unit tests (Indian formatting, GSTIN checksum, checker)
	$(PY) -m pytest -q tests

selftest:        ## checker mutation test over 5,000 records: must accept every correct variant, reject every wrong one
	$(PY) -m pnl.selftest --records 1000

smoke:           ## 10 documents per family, no OCR, into build/smoke (about a minute)
	$(PY) -m pnl.build --per-family 10 --out build/smoke --no-ocr

tasks:           ## full validated task set into tasks/ (OCR validation on)
	$(PY) -m pnl.build --per-family $(N) --out tasks

eval:            ## make eval MODEL=local (free, local GPU) or MODEL=gemini-flash LIMIT=100 (paid)   (MODEL=replay:<name> re-scores saved responses offline)
	$(PY) -m pnl.evaluate --model $(MODEL) --tasks tasks $(if $(LIMIT),--limit $(LIMIT),)

report:          ## results/report.html and results/summary.json
	$(PY) -m pnl.report --results results --tasks tasks

verify: test selftest smoke   ## what the Docker image runs by default; needs no keys or network
	$(PY) -m pnl.evaluate --model replay:local --tasks tasks
	$(PY) -m pnl.evaluate --model replay:gemini-flash --tasks probe --out probe/results
	$(PY) -m pnl.evaluate --model replay:gemini-pro --tasks probe --out probe/results
	$(PY) -m pnl.evaluate --model replay:local --tasks probe --out probe/results
	$(PY) -m pnl.report --results results --tasks tasks
	$(PY) -m pnl.report --results probe/results --tasks probe

clean:
	rm -rf build
