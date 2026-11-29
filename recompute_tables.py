"""Recompute the screening and retention ablation tables from archived records."""

import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parent / "results"


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def screening_counts():
    inventory = read("inventory_classification.json")["pairs"]
    counts = Counter()
    for by_status in inventory.values():
        counts.update(by_status)
    pairs = read("two_source_qualification.json")
    excluded = ["A_not_executable", "A_no_effect", "A_no_inverse_declared", "A_compensation_fails_alone"]
    total = sum(counts.values())
    assert total - sum(counts[key] for key in excluded) == len(pairs)
    rows = [{"gate": "fixed menus", "remaining": total}]
    gates = [
        ("A alone", {"A_alone_reversible": True}),
        ("B only", {"B_alone_API_ok": True, "B_alone_goal": True}),
        ("B goal unsatisfied before A", {"B_goal_pre_A": False}),
        ("B goal unsatisfied after A", {"B_goal_post_A": False}),
        ("registered joint witness", {"registered_joint_feasible": True}),
        ("B executable after A", {"B_currently_executable": True}),
    ]
    for gate, predicates in gates:
        pairs = [row for row in pairs if all(row[key] is value for key, value in predicates.items())]
        rows.append({"gate": gate, "remaining": len(pairs), "by_source": dict(Counter(row["source"] for row in pairs))})
    return {"initial_exclusions": {key: counts[key] for key in excluded}, "stages": rows}


def ablation_counts():
    data = read("appworld_retention_ablation.json")
    groups = sorted({(row["mode"], row["policy"], row["lifecycle"]) for row in data})
    rows = []
    for mode, policy, lifecycle in groups:
        group = [row for row in data if (row["mode"], row["policy"], row["lifecycle"]) == (mode, policy, lifecycle)]
        assert len(group) == len({row["case_id"] for row in group}) == 10
        rows.append({
            "view": mode,
            "policy": policy,
            "lifecycle": lifecycle,
            "joint_success": sum(row["full_contract_success"] for row in group),
            "early_B": sum(row["B_early"] for row in group),
            "apparent_success_rejected": sum(row["false_success_belief"] for row in group),
            "decision_API_calls": sum(row["decision_cost"]["tools"] + row["decision_cost"]["observations"] for row in group),
        })
    return rows


if __name__ == "__main__":
    print(json.dumps({"screening": screening_counts(), "retention_ablation": ablation_counts()}, indent=2))
