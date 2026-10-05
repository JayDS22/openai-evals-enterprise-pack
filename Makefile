.PHONY: install run score audit test lint upstream-patch

install:
	pip install -e ".[dev]"

run:
	python3 scripts/run_pack.py --model $(MODEL) --max_samples 25 --out logs/$(MODEL).jsonl

score:
	python3 scripts/scorecard.py logs/ --md > scorecard.md
	python3 scripts/scorecard.py logs/ --html > docs/scorecard.html

audit:
	python3 scripts/provenance_audit.py evals/registry/data/enterprise/

test:
	pytest -q

lint:
	ruff check .

upstream-patch:
	python3 scripts/upstream_patch.py --target cookbook
