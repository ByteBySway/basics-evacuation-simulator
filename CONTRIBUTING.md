# Contributing to BASICs Evacuation Simulator

Thank you for contributing. Please follow this workflow to keep the engine and reproducibility package verified.

## Local Setup & Tests

```bash
# TypeScript engine & UI
cd app
npm ci
npm test
npm run build

# Python reproducibility suite
cd ..
python -m venv .venv
# Activate .venv, then:
pip install -r analysis/requirements.txt
python analysis/validate_datasets.py
python -m unittest discover -s analysis -p "test_*.py" -v
python analysis/verify_checksums.py --verify
```

## Change Guidelines

1. Use short-lived feature or fix branches and open a pull request against `main`.
2. Keep commits focused and descriptive (e.g., `fix: ...`, `feat: ...`, `docs: ...`, `test: ...`).
3. Do not manually edit generated CSV rows under `data/` or `app/benchmark_results.csv`.
4. If you intentionally modify simulation behavior, document the impact, update tests, regenerate affected datasets via `app/scripts/`, and update `data/CHECKSUMS.sha256`.
5. Keep all synthetic verification experiments clearly labeled as synthetic.
