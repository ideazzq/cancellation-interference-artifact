# Cancellation Interference in Collaborative Tool Workflows

Recomputation materials for *Cancellation Interference in Collaborative Tool Workflows: An Empirical Study* by Zhiqi Zhang, Zhiyu Wang, and Chen Yan.

## Recompute the reported results

Run these commands from the repository root using Python 3.10 or later. The scripts use only the standard library.

```sh
python recompute_tables.py
python summarize_stage_ablation.py results/appworld_stage_ablation.json
python task_ordering_example.py
python verify_main_results.py
python verify_specifications.py
```

- **Table II, sequential screening.** The first command produces the sequence 1,176, 504, 333, 312, 292, 268, and 265. The pair-level screening records retain the source and the gate outcomes.
- **Table VI, retention information at admission and recovery.** The second command summarizes 80 cancellation executions: ten conditions, four information settings, and two policies. The first command supplies the matched `unknown/unknown` row under the `missing_unknown` view. The 80 executions include the two matched settings rerun with the same inputs. Treat the ten conditions as the units of comparison.
- **Fig. 1, task ordering.** The third command evaluates the paper's list example with an independent in-memory list. It shows how the same recovered list can pass the presence check and fail the first-position check.
- **Fig. 2, study workflow.** [Scenario design and replay inputs](scenario_design.md) documents the controls, frozen menus, and selection of paired contrasts.
- **Tables III–V and Fig. 3.** The fourth command aggregates the catalogue, privacy, and route policy records and checks every plotted cancellation outcome. The records use opaque catalogue IDs and exclude benchmark arguments, state, and trajectories.
- **Specification counts.** The fifth command lists dependency entries by condition in the route and transfer studies, and semantic-guard rule families by service.

Table I describes the study design. Its screened totals follow from the screening command and the cohort counts from the policy tables. The specification counts measure declared items and rule families.

| Admission | Recovery | Joint | Early | Early + joint |
| --- | --- | ---: | ---: | ---: |
| Full | Full | 10 | 6 | 6 |
| Full | True | 9 | 6 | 5 |
| True | Full | 8 | 8 | 6 |
| True | True | 7 | 8 | 5 |
| Unknown | Unknown | 10 | 0 | 0 |

Read the columns per policy. Joint counts cancellations that satisfy the full contract. Early counts cases in which the later task completed before cancellation. Early + joint counts cases satisfying both. True treats the undisclosed predicate as satisfied. Unknown defers when the missing predicate prevents a decision.

## Trace the two effects of missing information

In the `failures` output, compare `AW07_2` across the two settings that use True at recovery. Route 0 restores the old item at its original index and displaces the new first item. With Full at recovery, this case passes by using a relative-order route. The cases `AW07_0` and `AW08_1` still fail under `default_full` because neither has a registered route that meets both goals after early execution.

## Materials and scope

- `results/` contains projections of the study records: gate results, per-case outcomes, route indices, and call counts. Case identifiers for the AppWorld conditions refer to conditions constructed for this study.
- `guard.py` contains the benchmark-independent compensation guard used by the study. The guard takes an environment adapter with snapshot and public-call support.
- The recomputation commands work on saved outcomes. Native API replay also requires the benchmark installations, scenario initialization, and matching state snapshots. Original benchmark assets are distributed by [tau-bench](https://github.com/sierra-research/tau-bench), [ToolSandbox](https://github.com/apple-aiml-research/ToolSandbox), and [AppWorld](https://github.com/StonyBrookNLP/appworld).
