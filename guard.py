"""Public-API compensation guard for controlled, forkable tool environments.

This module has no case table, tool-specific rule, full-state predicate or learned model.
Environment forks are an explicit experimental capability, not assumed remote APIs.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping, Protocol, Sequence


class Status(str, Enum):
    OK = "ok"
    API_ERROR = "api_error"
    INCONCLUSIVE = "inconclusive"


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Result:
    status: Status
    value: Any = None
    detail: str = ""


class Adapter(Protocol):
    """Only this trusted adapter handles opaque environment state.

    fork must isolate all mutable state. observe must be side-effect free. invoke
    must preserve original public API semantics, including structured API errors.
    """
    def fork(self, state: Any) -> Any: ...
    def invoke(self, state: Any, call: ToolCall) -> Result: ...
    def observe(self, state: Any, query: ToolCall) -> Result: ...


class Unresolved(RuntimeError):
    pass


@dataclass
class Cost:
    forks: int = 0
    tool_calls: int = 0
    observations: int = 0


@dataclass
class Budget:
    limit: int
    cost: Cost = field(default_factory=Cost)

    def spend(self, kind: str) -> None:
        if self.cost.tool_calls + self.cost.observations >= self.limit:
            raise Unresolved("probe call budget exhausted")
        setattr(self.cost, kind, getattr(self.cost, kind) + 1)


class PublicView:
    """Callbacks receive observations only, never an environment-state argument."""
    def __init__(self, observer: Callable[[ToolCall], Result]):
        self.__observer = observer

    def observe(self, name: str, **arguments: Any) -> Any:
        result = self.__observer(ToolCall(name, arguments))
        if result.status != Status.OK:
            raise Unresolved(f"public observation {name}: {result.status.value}: {result.detail}")
        return deepcopy(result.value)


class Feasible(str, Enum):
    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Check:
    satisfied: Feasible
    detail: str = ""


@dataclass(frozen=True)
class PlanAttempt:
    plan_index: int
    tool_statuses: tuple[Status, ...]
    completed: Check
    survivor: Check | None
    feasible: Feasible


@dataclass(frozen=True)
class Probe:
    feasible: Feasible
    detail: str
    plan_index: int | None = None
    attempts: tuple[PlanAttempt, ...] = ()


class Lifecycle(str, Enum):
    OPEN = "open"
    SETTLED = "settled"
    CANCELLED = "cancelled"


Predicate = Callable[[PublicView, Mapping[str, Any]], bool | None]
SurvivorPredicate = Callable[[PublicView, Mapping[str, Any], Any], bool | None]
Capture = Mapping[str, Any] | Callable[[PublicView, ToolCall], Mapping[str, Any]]


@dataclass
class Obligation:
    root_id: str
    capture: Mapping[str, Any]
    compensators: Sequence[Sequence[ToolCall]]
    completed: Predicate
    lifecycle: Lifecycle = Lifecycle.OPEN


class Kind(str, Enum):
    ALLOW = "allow"
    DEFER = "defer"
    INCONCLUSIVE = "inconclusive"
    API_ERROR = "api_error"
    PREEXISTING_FAILURE = "preexisting_failure"
    UNSUPPORTED = "unsupported"
    SURVIVOR_UNSATISFIED = "survivor_unsatisfied"


@dataclass(frozen=True)
class Proposal:
    root_id: str
    call: ToolCall | None = None
    resolve: Callable[[PublicView], ToolCall] | None = None
    survivor: SurvivorPredicate | None = None
    survivor_capture: Capture = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (self.call is None) == (self.resolve is None):
            raise ValueError("supply exactly one fixed call or state-relative resolver")


@dataclass(frozen=True)
class Evidence:
    obligation_id: int
    before: Probe
    after: Probe | None = None


@dataclass(frozen=True)
class Decision:
    kind: Kind
    revision: int
    proposal: Proposal
    resolved_call: ToolCall | None
    evidence: tuple[Evidence, ...]
    cost: Cost
    detail: str = ""
    candidate_survivor: Check | None = None
    bound_survivor_capture: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Registration:
    obligation_id: int | None
    probe: Probe
    cost: Cost
    unsupported: bool = False


@dataclass(frozen=True)
class Dispatch:
    decision: Decision
    committed: Result | None = None
    queued_id: int | None = None


class CompensationGuard:
    """Single-coordinator guard with at most ONE open compensation obligation.

    A caller's own obligations are excluded when it performs its authorized
    compensation. Same-root planning is outside this cross-root policy.
    A root's multiple effects must be represented by one combined plan/predicate.
    Independent clones do not prove multiple obligations jointly feasible.
    """
    def __init__(self, adapter: Adapter, state: Any, *, probe_budget: int = 100):
        if probe_budget < 1:
            raise ValueError("probe_budget must be positive")
        self.adapter = adapter
        self._state = state
        self.probe_budget = probe_budget
        self.revision = 0
        self._next_obligation = 1
        self._next_queue = 1
        self._obligations: dict[int, Obligation] = {}
        self._queued: dict[int, Proposal] = {}

    def _view(self, state: Any, budget: Budget) -> PublicView:
        def query(call: ToolCall) -> Result:
            budget.spend("observations")
            return self.adapter.observe(state, call)
        return PublicView(query)

    def _fork(self, state: Any, budget: Budget) -> Any:
        isolated = self.adapter.fork(state)
        if isolated is state:
            raise Unresolved("fork returned the live state object")
        budget.cost.forks += 1
        return isolated

    def _invoke(self, state: Any, call: ToolCall, budget: Budget) -> Result:
        budget.spend("tool_calls")
        result = self.adapter.invoke(state, deepcopy(call))
        if not isinstance(result, Result):
            raise Unresolved("adapter returned an invalid result")
        return result

    def _check(self, state: Any, budget: Budget, callback: Callable[[PublicView], bool | None]) -> Check:
        try:
            answer = callback(self._view(state, budget))
            if answer is True:
                return Check(Feasible.YES)
            if answer is False:
                return Check(Feasible.NO, "public predicate false")
            return Check(Feasible.UNKNOWN, "public predicate inconclusive")
        except Exception as error:
            return Check(Feasible.UNKNOWN, f"{type(error).__name__}: {error}")

    def _compensation_probe(self, state: Any, obligation: Obligation, budget: Budget,
                            survivor: SurvivorPredicate | None = None,
                            survivor_capture: Mapping[str, Any] | None = None,
                            candidate_value: Any = None) -> Probe:
        unknown: list[str] = []
        failures: list[str] = []
        attempts: list[PlanAttempt] = []
        for index, plan in enumerate(obligation.compensators):
            statuses: list[Status] = []
            try:
                isolated = self._fork(state, budget)
            except Exception as error:
                unknown.append(f"plan {index}: {type(error).__name__}: {error}")
                unavailable = Check(Feasible.UNKNOWN, "fork unavailable: predicates cannot be evaluated")
                attempts.append(PlanAttempt(index, (), unavailable, unavailable if survivor else None, Feasible.UNKNOWN))
                continue
            try:
                for call in plan:
                    outcome = self._invoke(isolated, call, budget)
                    statuses.append(outcome.status)
                    if outcome.status != Status.OK:
                        break
            except Exception as error:
                statuses.append(Status.INCONCLUSIVE)
                unknown.append(f"plan {index}: {type(error).__name__}: {error}")
            # Even a failed API may have partial effects. Always record both public
            # predicates rather than hiding survivor damage behind the API branch.
            completed = self._check(isolated, budget,
                lambda view: obligation.completed(view, deepcopy(obligation.capture)))
            preserved = self._check(isolated, budget,
                lambda view: survivor(view, deepcopy(survivor_capture or {}), deepcopy(candidate_value))) if survivor else None
            checks = [completed] + ([preserved] if preserved else [])
            if Status.API_ERROR in statuses or any(check.satisfied == Feasible.NO for check in checks):
                feasible = Feasible.NO
                failures.append(f"plan {index}: API error or public completion/survivor predicate false")
            elif Status.INCONCLUSIVE in statuses or any(check.satisfied == Feasible.UNKNOWN for check in checks):
                feasible = Feasible.UNKNOWN
                unknown.append(f"plan {index}: API or public completion/survivor predicate inconclusive")
            else:
                feasible = Feasible.YES
            attempts.append(PlanAttempt(index, tuple(statuses), completed, preserved, feasible))
            if feasible == Feasible.YES:
                return Probe(Feasible.YES, "registered plan satisfies public completion and supplied survivor predicates", index, tuple(attempts))
        if unknown:
            return Probe(Feasible.UNKNOWN, "; ".join(unknown), attempts=tuple(attempts))
        return Probe(Feasible.NO, "; ".join(failures) or "no registered compensator", attempts=tuple(attempts))

    def register(self, obligation: Obligation) -> Registration:
        """A promise is registered only after a feasible public compensation probe.

        A rejected/inconclusive registration is not an established cancellation
        promise. The caller must preserve the record in its inventory separately.
        """
        if obligation.lifecycle != Lifecycle.OPEN:
            raise ValueError("new obligation must be open")
        budget = Budget(self.probe_budget)
        if any(o.lifecycle == Lifecycle.OPEN for o in self._obligations.values()):
            return Registration(None, Probe(Feasible.UNKNOWN,
                "unsupported: a second open obligation requires joint compensation search"), budget.cost, True)
        owned = deepcopy(obligation)
        probe = self._compensation_probe(self._state, owned, budget)
        if probe.feasible != Feasible.YES:
            return Registration(None, probe, budget.cost)
        identity = self._next_obligation
        self._next_obligation += 1
        self._obligations[identity] = owned
        self.revision += 1
        return Registration(identity, probe, budget.cost)

    def assess(self, proposal: Proposal) -> Decision:
        budget = Budget(self.probe_budget)
        evidence: list[Evidence] = []
        call = None
        candidate_survivor = None
        bound_capture: Mapping[str, Any] = {}
        def verdict(kind: Kind, detail: str = "") -> Decision:
            return Decision(kind, self.revision, proposal, call, tuple(evidence), deepcopy(budget.cost), detail,
                            candidate_survivor, deepcopy(bound_capture))
        try:
            if proposal.survivor is None:
                return verdict(Kind.UNSUPPORTED, "public survivor predicate required; full-state grading cannot substitute")
            if sum(o.lifecycle == Lifecycle.OPEN for o in self._obligations.values()) > 1:
                return verdict(Kind.UNSUPPORTED, "multiple open obligations require joint compensation search")
            call = deepcopy(proposal.call if proposal.call is not None else proposal.resolve(self._view(self._state, budget)))
            if not isinstance(call, ToolCall):
                raise Unresolved("resolver did not return ToolCall")
            bound_capture = deepcopy(proposal.survivor_capture(self._view(self._state, budget), call)
                                     if callable(proposal.survivor_capture) else proposal.survivor_capture)
            if not isinstance(bound_capture, Mapping):
                raise Unresolved("survivor capture must be a mapping")
            relevant = [(key, value) for key, value in self._obligations.items()
                        if value.lifecycle == Lifecycle.OPEN and value.root_id != proposal.root_id]
            for key, obligation in relevant:
                before = self._compensation_probe(self._state, obligation, budget)
                evidence.append(Evidence(key, before))
                if before.feasible == Feasible.NO:
                    return verdict(Kind.PREEXISTING_FAILURE, "registered compensation plans already fail before this call")
                if before.feasible == Feasible.UNKNOWN:
                    return verdict(Kind.INCONCLUSIVE, "current compensation feasibility unresolved")
            after_candidate = self._fork(self._state, budget)
            try:
                candidate_result = self._invoke(after_candidate, call, budget)
            except Exception as error:
                candidate_result = Result(Status.INCONCLUSIVE, detail=f"{type(error).__name__}: {error}")
            candidate_survivor = self._check(after_candidate, budget,
                lambda view: proposal.survivor(view, deepcopy(bound_capture), deepcopy(candidate_result.value)))
            if candidate_result.status == Status.API_ERROR:
                return verdict(Kind.API_ERROR, candidate_result.detail)
            if candidate_result.status != Status.OK:
                return verdict(Kind.INCONCLUSIVE, candidate_result.detail)
            if candidate_survivor.satisfied == Feasible.NO:
                return verdict(Kind.SURVIVOR_UNSATISFIED, "candidate API succeeded but its public survivor goal is not satisfied")
            if candidate_survivor.satisfied == Feasible.UNKNOWN:
                return verdict(Kind.INCONCLUSIVE, "candidate survivor goal unresolved")
            for index, (key, obligation) in enumerate(relevant):
                after = self._compensation_probe(after_candidate, obligation, budget, proposal.survivor,
                                                 bound_capture, candidate_result.value)
                evidence[index] = Evidence(key, evidence[index].before, after)
            if any(e.after and e.after.feasible == Feasible.NO for e in evidence):
                return verdict(Kind.DEFER, "candidate blocks all registered public compensation plans; unregistered alternatives not assessed")
            if any(e.after and e.after.feasible == Feasible.UNKNOWN for e in evidence):
                return verdict(Kind.INCONCLUSIVE, "post-call compensation feasibility unresolved")
            return verdict(Kind.ALLOW)
        except Exception as error:
            return verdict(Kind.INCONCLUSIVE, f"{type(error).__name__}: {error}")

    def commit(self, decision: Decision) -> Result:
        if decision.kind != Kind.ALLOW or decision.resolved_call is None:
            raise ValueError("only an allow decision can commit")
        if decision.revision != self.revision:
            return Result(Status.INCONCLUSIVE, detail="stale decision: reassess before commit")
        # A failed real call may have partial effects; invalidate all old probes.
        try:
            result = self.adapter.invoke(self._state, deepcopy(decision.resolved_call))
            if not isinstance(result, Result):
                return Result(Status.INCONCLUSIVE, detail="invalid commit result")
            return result
        except Exception as error:
            return Result(Status.INCONCLUSIVE, detail=f"commit {type(error).__name__}: {error}")
        finally:
            self.revision += 1

    def dispatch(self, proposal: Proposal, *, queue_unresolved: bool = True) -> Dispatch:
        owned = deepcopy(proposal)
        decision = self.assess(owned)
        if decision.kind == Kind.ALLOW:
            return Dispatch(decision, committed=self.commit(decision))
        if queue_unresolved and decision.kind in {Kind.DEFER, Kind.INCONCLUSIVE, Kind.PREEXISTING_FAILURE}:
            identity = self._next_queue
            self._next_queue += 1
            self._queued[identity] = owned
            return Dispatch(decision, queued_id=identity)
        return Dispatch(decision)

    def settle(self, obligation_id: int) -> None:
        obligation = self._obligations[obligation_id]
        if obligation.lifecycle != Lifecycle.OPEN:
            raise ValueError("only open obligations can settle")
        obligation.lifecycle = Lifecycle.SETTLED
        self.revision += 1

    def mark_cancelled(self, obligation_id: int) -> Result:
        """Call only after authorized public compensation has actually executed."""
        obligation = self._obligations[obligation_id]
        if obligation.lifecycle != Lifecycle.OPEN:
            return Result(Status.API_ERROR, detail="only open obligations can be cancelled")
        try:
            done = obligation.completed(self._view(self._state, Budget(self.probe_budget)), deepcopy(obligation.capture))
        except Exception as error:
            return Result(Status.INCONCLUSIVE, detail=f"{type(error).__name__}: {error}")
        if done is not True:
            return Result(Status.INCONCLUSIVE, detail="public cancellation predicate not satisfied")
        obligation.lifecycle = Lifecycle.CANCELLED
        self.revision += 1
        return Result(Status.OK)

    def drain(self) -> list[tuple[int, Dispatch]]:
        """Reassess once per queued proposal, resolving state-relative goals afresh."""
        outcomes = []
        for identity, proposal in list(self._queued.items()):
            decision = self.assess(proposal)
            if decision.kind == Kind.ALLOW:
                outcome = Dispatch(decision, committed=self.commit(decision))
                del self._queued[identity]
            elif decision.kind == Kind.API_ERROR:
                outcome = Dispatch(decision)
                del self._queued[identity]
            else:
                outcome = Dispatch(decision, queued_id=identity)
            outcomes.append((identity, outcome))
        return outcomes

    def lifecycle(self, obligation_id: int) -> Lifecycle:
        return self._obligations[obligation_id].lifecycle

    @property
    def queued_count(self) -> int:
        return len(self._queued)

    def invalidate_external_change(self) -> None:
        """Adapters must call this when an out-of-band state change is observed."""
        self.revision += 1
