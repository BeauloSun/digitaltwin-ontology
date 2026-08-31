"""CLI: python -m experiment.generator <dataset> [--tier] [--scale] [--out]"""

from __future__ import annotations

import argparse
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(prog="experiment.generator")
    parser.add_argument("dataset", choices=("cement", "bank"))
    parser.add_argument("--tier", choices=("clean", "medium", "nasty"), default="medium")
    parser.add_argument(
        "--scale",
        type=float,
        default=1.0,
        help="volume multiplier; use a small value (e.g. 0.01) for a fast smoke run",
    )
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    root = args.out or Path(__file__).resolve().parents[1] / "out" / args.dataset
    started = time.time()
    if args.dataset == "cement":
        from .cement import generate
    else:
        from .bank import generate
    manifest = generate(root, args.tier, args.scale)
    elapsed = time.time() - started

    print(f"dataset      : {manifest.dataset} ({manifest.spec_version}, tier={manifest.tier})")
    print(f"seed         : {manifest.seed}")
    print(f"output       : {root}")
    print(f"source rows  : {sum(t['rows'] for t in manifest.tables.values()):,}")
    print(f"source tables: {len(manifest.tables)}")
    for key, value in manifest.counts.items():
        print(f"{key:<28}: {value:,}")
    print(f"elapsed      : {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
