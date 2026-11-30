"""Summarize declared policy inputs by experimental condition."""

import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    data = json.loads((root / "results/specification_counts.json").read_text(encoding="utf-8"))
    dependencies = {}
    for study, cases in data["dependency_lock"].items():
        totals = {case: sum(entries.values()) for case, entries in cases.items()}
        dependencies[study] = {
            "by_condition": totals,
            "total_entries": sum(totals.values()),
            "range_per_condition": [min(totals.values()), max(totals.values())],
        }
    guards = {
        study: {"rule_families": len(items), "admission_fork": data["semantic_guard_admission_fork"][study]}
        for study, items in data["semantic_guard_rule_families"].items()
    }
    print(json.dumps({"dependency_lock": dependencies, "semantic_guard": guards}, indent=2))


if __name__ == "__main__":
    main()
