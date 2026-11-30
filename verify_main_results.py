"""Recompute the three policy tables and check each cell of the route figure."""

import json
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).parent / "results"


def read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def group(rows, keys, unique, measures):
    buckets = defaultdict(list)
    for row in rows:
        buckets[tuple(row[field] for field in keys)].append(row)
    totals = {}
    for key, items in sorted(buckets.items()):
        count = len(items)
        assert count == len({tuple(r[field] for field in unique) for r in items})
        totals[" | ".join(key)] = [count] + [sum(r[k] for r in items) for k in measures]
    return totals


def main():
    catalogue = read("catalogue_policy_outcomes.json")
    privacy = read("privacy_policy_outcomes.json")
    routes = read("route_policy_outcomes.json")
    matrix = read("route_matrix.json")
    counts = {k: sum(v.values()) for k, v in read("dependency_counts.json").items()}
    index = {(r["condition"], r["policy"]): r for r in routes if r["lifecycle"] == "cancel"}
    assert len(matrix["cells"]) == len(matrix["case_order"]) * len(matrix["policy_order"])
    cells = {}
    for cell in matrix["cells"]:
        key = cell["case_id"], cell["policy"]
        assert key not in cells
        row = index[key]
        outcome = "X" if not row["joint"] else "E" if row["early"] else "D"
        assert (row["joint"], row["early"]) == (cell["joint"], cell["early_B"])
        cells[key] = outcome
    result = {
        "Table III [n, joint, early]": group(catalogue, ("source", "policy"),
                                           ("pair",), ("joint", "early")),
        "Table IV [n, endpoint, joint, early, native calls]": group(
            privacy, ("policy",), ("condition", "lifecycle"),
            ("endpoint", "joint", "early", "native_calls")),
        "Table V [n, joint, early, decision calls]": group(
            routes, ("policy", "lifecycle"), ("condition",),
            ("joint", "early", "decision_calls")),
        "Figure 3 [policy, outcome]": {
            c: {p: cells[c, p] for p in matrix["policy_order"]}
            for c in matrix["case_order"]
        },
        "Dependency entries [total, min, max]": [sum(counts.values()), min(counts.values()), max(counts.values())],
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
