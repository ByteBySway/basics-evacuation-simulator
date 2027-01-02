#!/usr/bin/env python3
"""Generate and strictly verify SHA-256 checksums for BASICs datasets and analysis outputs."""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

TRACKED_ARTIFACTS = [
    "app/benchmark_results.csv",
    "data/ablation_5mode.csv",
    "data/sweep_reroute_k.csv",
    "data/sweep_crowd_N.csv",
    "data/sweep_lambda_mu.csv",
    "data/val_holdout_seeds.csv",
    "data/val_flood_ca_200ticks.csv",
    "data/val_cv_synthetic.csv",
    "data/val_cv_open_doorway_synthetic.csv",
    "data/v13_fair_baselines.csv",
    "data/v13_unseen_layouts.csv",
    "data/v13_density_ab.csv",
    "data/v13_verification_standards.csv",
    "data/v13_flow_density.csv",
    "data/v13_jupedsim_comparison.csv",
    "data/v13_basics_zero_hazard.csv",
    "analysis/table_iv.csv",
    "analysis/table_v.csv",
    "analysis/table_v13_fair_baselines.csv",
    "analysis/table_v13_unseen_layouts.csv",
    "analysis/table_v13_density_ab.csv",
    "analysis/table_v12_vs_v13_diff.csv",
    "analysis/dataset_audit.json",
    "analysis/survival_stats.json",
    "analysis/figures/fig3_primary_benchmark.png",
    "analysis/figures/fig4_ablation_and_exits.png",
    "analysis/figures/fig5_sensitivity.png",
    "analysis/figures/fig6_scalability.png",
    "analysis/figures/fig7_v13_fair_validation.png",
    "supplementary/r_survival_crosscheck.json",
    "supplementary/r_session_info.txt",
]

V14_TRACKED_ARTIFACTS = [
    "data/v14/v14_fair_baselines_cap0.csv",
    "data/v14/v14_fair_baselines_cap13.csv",
    "data/v14/v14_unseen_layouts_cap0.csv",
    "data/v14/v14_unseen_layouts_cap13.csv",
    "data/v14/v14_standards_and_flow.json",
    "analysis/v14_summary_stats.json",
    "analysis/figures/fig_v14_fair_comparison.png",
    "analysis/figures/fig_v14_standards_and_cap.png",
    "analysis/figures/fig_v14_weidmann_bottleneck.png",
]

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
TEXT_SUFFIXES = {".csv", ".json", ".md", ".txt"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    if path.suffix.lower() in TEXT_SUFFIXES:
        # Normalize CRLF -> LF so checksums match identically across Windows and Linux checkouts
        data = path.read_bytes().replace(b"\r\n", b"\n")
        h.update(data)
        return h.hexdigest()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_manifest(
    root: Path,
    manifest_path: Path | None = None,
    expected_artifacts: list[str] | None = None,
) -> int:
    """
    Strictly verify that a SHA-256 manifest:
      1. Exists and contains only valid '<64-hex>  <relative-path>' lines.
      2. Contains no duplicate artifact paths.
      3. Contains every expected artifact exactly once (no missing entries).
      4. Contains no unexpected artifact paths.
      5. Points exclusively to existing files whose SHA-256 hashes match.
    """
    mpath = manifest_path or (root / "data" / "CHECKSUMS.sha256")
    if not mpath.exists():
        raise FileNotFoundError(f"Checksum manifest not found: {mpath}")

    expected_list = expected_artifacts if expected_artifacts is not None else TRACKED_ARTIFACTS
    expected_set = set(expected_list)
    if len(expected_set) != len(expected_list):
        raise AssertionError("TRACKED_ARTIFACTS contains duplicate entries.")

    raw_lines = mpath.read_text(encoding="utf-8").splitlines()
    lines = [ln.strip() for ln in raw_lines if ln.strip()]

    seen: dict[str, str] = {}
    duplicates: list[str] = []
    for idx, ln in enumerate(lines, start=1):
        parts = ln.split("  ", 1)
        if len(parts) != 2:
            raise AssertionError(
                f"Malformed checksum line {idx} in {mpath}: expected '<sha256>  <path>', got {ln!r}"
            )
        expected_hash, rel = parts[0].strip().lower(), parts[1].strip()
        if not SHA256_RE.match(expected_hash):
            raise AssertionError(
                f"Invalid SHA-256 digest on line {idx} in {mpath} for {rel}: {expected_hash!r}"
            )
        if rel in seen:
            duplicates.append(rel)
        else:
            seen[rel] = expected_hash

    if duplicates:
        raise AssertionError(f"Duplicate manifest entries in {mpath}: {sorted(set(duplicates))}")

    missing_from_manifest = sorted(expected_set - set(seen.keys()))
    if missing_from_manifest:
        raise AssertionError(
            f"Expected artifacts missing from manifest {mpath}: {missing_from_manifest}"
        )

    unexpected_in_manifest = sorted(set(seen.keys()) - expected_set)
    if unexpected_in_manifest:
        raise AssertionError(
            f"Unexpected artifact paths present in manifest {mpath}: {unexpected_in_manifest}"
        )

    for rel in expected_list:
        target = root / rel
        if not target.exists():
            raise FileNotFoundError(f"Tracked artifact missing on disk: {rel}")
        actual_hash = sha256_file(target)
        expected_hash = seen[rel]
        if actual_hash != expected_hash:
            raise AssertionError(
                f"Checksum mismatch for {rel}: expected {expected_hash}, got {actual_hash}"
            )

    return len(seen)


def write_manifest(
    root: Path,
    manifest_path: Path | None = None,
    artifacts: list[str] | None = None,
) -> int:
    mpath = manifest_path or (root / "data" / "CHECKSUMS.sha256")
    artifact_list = artifacts if artifacts is not None else TRACKED_ARTIFACTS
    mpath.parent.mkdir(parents=True, exist_ok=True)
    out_lines = []
    for rel in artifact_list:
        p = root / rel
        if not p.exists():
            raise FileNotFoundError(f"Missing artifact for checksum: {rel}")
        out_lines.append(f"{sha256_file(p)}  {rel}")
    mpath.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return len(out_lines)


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    is_v14 = "--v14" in sys.argv
    if is_v14:
        manifest_path = root / "data" / "v14" / "CHECKSUMS.sha256"
        artifacts = V14_TRACKED_ARTIFACTS
        label = "v1.4.x"
    else:
        manifest_path = root / "data" / "CHECKSUMS.sha256"
        artifacts = TRACKED_ARTIFACTS
        label = "core/v1.3.0"

    if "--verify" in sys.argv:
        count = verify_manifest(root, manifest_path, expected_artifacts=artifacts)
        print(
            f"Verified {count}/{len(artifacts)} {label} SHA-256 checksums "
            "(complete manifest coverage, no duplicates, no unexpected paths)."
        )
        return

    count = write_manifest(root, manifest_path, artifacts=artifacts)
    print(f"Wrote {count} {label} SHA-256 checksums -> {manifest_path}")


if __name__ == "__main__":
    main()
