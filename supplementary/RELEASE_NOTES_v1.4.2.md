# BASICs v1.4.2 Release Notes

Release `v1.4.2` is a reproducibility and reporting patch release archiving **PR #35** (`a347aa3`) together with the synchronized `v1.4.2` manuscript PDF, editable source bundle, engineering supplement, and cleaned workflow labels. **Prior releases `v1.4.0` (`4ff18f8`, DOI `10.5281/zenodo.25890542`) and `v1.4.1` (`0f245ed`, DOI `10.5281/zenodo.25894867`) remain untouched.** No changes were made to the core simulation engine or the 6,000-run benchmark CSVs.

## Highlights

- **Explicit Weidmann active-agent-tick denominator (`app/scripts/run_v14_experiments.ts`):** Primary denominator is **surviving active-before-and-after agent-ticks** (`status === 'active'` at both `t-1` and `t`: `29,789` ticks `cap=0`, `30,251` ticks `cap=1.3`) so speed, local 3x3 density, and corridor-box density describe the same in-corridor population. Exiting-step transitions (`173` `cap=0`, `86` `cap=1.3`) are recorded separately via `samples_exited_during_step` and `v_obs_incl_exit` (sensitivity: `v_2D vs. rho_local` MAPE shifts `+0.21 pp` from `101.26%` to `101.47%` for `cap=0`, and `+0.14 pp` from `100.99%` to `101.13%` for `cap=1.3`).
- **Automated RMSE/MAPE and censored JuPedSim summary (`analysis/analyze_v14.py` -> `analysis/v14_summary_stats.json`):** Adds deterministic `weidmann_metrics` (all 5 speed/density pairs + sample counts) and `jupedsim_summary` (`n_trials=10`, `censored_at_tau=1`, `tau_s=140.0`, `rmst95_s=126.225`, `uncensored_median_t95_s=124.75`).
- **Restricted-mean terminology (Fig. 4c & manuscript):** Relabels the right-censored JuPedSim 1.4.3 Crowd Hall bar from "Mean T95" to **`RMST95 at tau = 140 s`** (`126.2 s`).
- **Workflow naming cleanup (`.github/workflows/full-reproduction-v14.yml`):** Updates internal labels from `v1.4.0`/`v1.4.1` to `v1.4.2`/`v1.4.x` and artifact name to `v142-reproduction-audit`.
- **Clean-clone reproduction verified on `a347aa3`:** GitHub Actions run **`53291580907`** (`Full Clean-Clone Reproduction`), `CI` **`53291511523`**, and `OSV-Scanner` **`53291511924`** all passed (`6,000` rows, `0` deterministic mismatches, `31/31` + `9/9` SHA-256 checksums, `33/33` Vitest, `21/21` Python).

## Attached Assets (Upload on GitHub Release `v1.4.2`)

- `BASICs_Research_Paper_v1.4.2_IEEE.pdf` (7 pages)
- `BASICs_v1.4.2_Manuscript_Source.zip`
- `SUPPLEMENT_ENGINEERING_AUDIT.md`

## Archival Lineage

- Concept DOI (all versions): `10.5281/zenodo.25763470`
- Version DOI (`v1.4.2`): minted automatically by Zenodo upon publishing GitHub Release `v1.4.2`
- Prior `v1.4.1` archive (`0f245ed`): `10.5281/zenodo.25894867`
- Prior `v1.4.0` archive (`4ff18f8`): `10.5281/zenodo.25890542`
