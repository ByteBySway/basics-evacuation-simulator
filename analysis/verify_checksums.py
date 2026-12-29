#!/usr/bin/env python3
"""Generate and verify SHA-256 checksums for BASICs datasets and analysis outputs."""

from __future__ import annotations

import hashlib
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
    "analysis/table_iv.csv",
    "analysis/table_v.csv",
    "analysis/dataset_audit.json",
    "analysis/survival_stats.json",
    "analysis/figures/fig3_primary_benchmark.png",
    "analysis/figures/fig4_ablation_and_exits.png",
    "analysis/figures/fig5_sensitivity.png",
    "analysis/figures/fig6_scalability.png",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    if path.suffix.lower() in {".csv", ".json", ".md", ".txt"}:
        # Normalize CRLF -> LF so checksums match identically across Windows and Linux checkouts
        data = path.read_bytes().replace(b"\r\n", b"\n")
        h.update(data)
        return h.hexdigest()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    manifest_path = root / "data" / "CHECKSUMS.sha256"

    if "--verify" in sys.argv:
        lines = [ln.strip() for ln in manifest_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        for ln in lines:
            expected_hash, rel = ln.split("  ", 1)
            actual_hash = sha256_file(root / rel)
            if actual_hash != expected_hash:
                raise AssertionError(f"Checksum mismatch for {rel}: expected {expected_hash}, got {actual_hash}")
        print(f"Verified {len(lines)} SHA-256 checksums successfully.")
        return

    out_lines = []
    for rel in TRACKED_ARTIFACTS:
        p = root / rel
        if not p.exists():
            raise FileNotFoundError(f"Missing artifact for checksum: {rel}")
        out_lines.append(f"{sha256_file(p)}  {rel}")
    manifest_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(out_lines)} SHA-256 checksums -> {manifest_path}")


if __name__ == "__main__":
    main()
