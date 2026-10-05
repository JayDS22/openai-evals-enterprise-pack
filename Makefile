.PHONY: install run score audit test lint upstream-patch

install:
	pip install -e ".[dev]"

run:
	python scripts/run_pack.py --model $(MODEL) --max_samples 25 --out logs/$(MODEL).jsonl

score:
	python scripts/scorecard.py logs/ --md > scorecard.md
	python scripts/scorecard.py logs/ --html > docs/scorecard.html

audit:
	python scripts/provenance_audit.py evals/registry/data/enterprise/

test:
	pytest -q

lint:
	ruff check .

upstream-patch:
	python scripts/upstream_patch.py --target cookbook
