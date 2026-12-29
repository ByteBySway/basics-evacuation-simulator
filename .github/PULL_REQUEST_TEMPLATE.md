## Summary
Briefly describe what changed and why.

## Verification Checklist
- [ ] `cd app && npm test && npm run build` passes
- [ ] `python analysis/validate_datasets.py` passes (if data/analysis touched)
- [ ] `python -m unittest discover -s analysis -p "test_*.py" -v` passes (if Python touched)
- [ ] Synthetic results remain clearly labeled as synthetic (no unsupported real-world safety claims)
- [ ] No generated build artifacts or secrets committed
