"""Fail when branch coverage in a Coverage.py JSON report is below a minimum.

Coverage.py's total mixes lines and branches. This checks branches alone.
Usage: coverage json -o - | python3 check_branch_coverage.py LABEL MIN_PERCENT
"""

import json
import os
import sys
from pathlib import Path

PERCENT = 100


def main() -> int:
    label, min_percent = sys.argv[1], float(sys.argv[2])
    totals = json.load(sys.stdin)["totals"]
    covered, total = totals["covered_branches"], totals["num_branches"]
    percent = PERCENT * covered / total if total else PERCENT
    lines = [f"{label} branch coverage: {covered}/{total} branches ({percent:.2f}%)"]
    passed = percent >= min_percent
    if not passed:
        lines.append(f"{label} branch coverage is below the {min_percent:g}% minimum")
    print("\n".join(lines))
    # GitHub Actions shows this file as the run summary.
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as out:
            out.write("".join(f"- {line}\n" for line in lines))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
