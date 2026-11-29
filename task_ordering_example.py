"""Illustrate the retained-goal checks in Figure 3 with an in-memory list."""


def main():
    initial = ["X", "Y", "Z"]
    after_a = initial[1:] + initial[:1]
    after_b = ["N"] + after_a

    fixed_index = [after_b[-1]] + after_b[:-1]
    relative_order = after_b[:1] + [after_b[-1]] + after_b[1:-1]
    cancel_before_b = ["N"] + initial

    for label, state in (
        ("Fixed index", fixed_index),
        ("Relative order", relative_order),
        ("Cancel A before B", cancel_before_b),
    ):
        a_restored = [item for item in state if item != "N"] == initial
        b_present = "N" in state
        b_first = state[0] == "N"
        print(
            f"{label}: {' '.join(state)} | A restored: {a_restored} | "
            f"B present: {b_present} | B first: {b_first}"
        )


if __name__ == "__main__":
    main()
