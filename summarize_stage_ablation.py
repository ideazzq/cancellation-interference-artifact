"""Recompute stage-wise cancellation outcomes from the saved case rows."""
import json
from pathlib import Path
import sys


def summarize(rows):
    cells = ("full_full", "default_default", "full_default", "default_full")
    policies = ("public_schedule_search", "frozen_guard")
    index = {(r["cell"], r["policy"], r["case_id"]): r for r in rows}
    assert len(rows) == len(index) == 80
    case_ids = {r["case_id"] for r in rows}
    assert len(case_ids) == 10
    groups = {}
    for cell in cells:
        groups[cell] = {}
        for policy in policies:
            selected = [index[cell, policy, case] for case in sorted(case_ids)]
            assert all(r["lifecycle"] == "cancel" and r["status"] == "scored"
                       for r in selected)
            for row in selected:
                grade = row["evaluator_final"]
                success = bool(grade["A"] and grade["B"] and row["B_status"] == "ok")
                assert success == row["full_contract_success"], (cell, policy, row["case_id"])
            groups[cell][policy] = {
                "n": len(selected),
                "joint": sum(r["full_contract_success"] for r in selected),
                "early": sum(r["B_early"] for r in selected),
                "early_joint": sum(r["B_early"] and r["full_contract_success"]
                                   for r in selected),
                "failures": [
                    {"case": r["case_id"], "early": r["B_early"],
                     "plan": r["recovery"]["plan"],
                     "recovery_status": r["recovery"].get("status"),
                     "full_A": r["A_cancel_goal"], "full_B": r["B_survivor_goal"]}
                    for r in selected if not r["full_contract_success"]
                ],
            }
    for early_view, matched in (("full_default", "full_full"),
                                ("default_full", "default_default")):
        for policy in policies:
            for case in case_ids:
                old = index[matched, policy, case]
                new = index[early_view, policy, case]
                for field in ("decision", "B_early", "decision_cost"):
                    assert old[field] == new[field], (early_view, policy, case, field)
    return groups


if __name__ == "__main__":
    rows = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["results"]
    print(json.dumps(summarize(rows), indent=2))
