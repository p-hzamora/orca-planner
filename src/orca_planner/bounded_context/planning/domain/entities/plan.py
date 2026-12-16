import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from graphlib import CycleError, TopologicalSorter

from orca_planner.bounded_context.planning.domain.entities.gate import Gate
from orca_planner.bounded_context.planning.domain.entities.task import (
    Attempt,
    Binding,
    Dispatch,
    Evidence,
    Task,
    TaskDefinition,
)
from orca_planner.exceptions.planning_errors import (
    DispatchConflict,
    EmptyDocument,
    InvalidIdentifier,
    MissingOrcaRepo,
    WorkflowGate,
)
from orca_planner.shared.paths import conflicts, within

# Plan IDs name directories and branches, so they stay portable path segments. Lowercase
# only, so two IDs never collide on a case-insensitive filesystem.
PLAN_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def require_text(value: str, label: str) -> None:
    if not value.strip():
        raise EmptyDocument(label)


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkflowPin:
    """The workflow version a plan was built from, with the parameter values it used."""

    ref: str
    params: dict[str, str] = field(default_factory=dict)
    # Nested workflow instances: path -> "id@version"; "" is the top. Empty for a flat plan.
    instances: dict[str, str] = field(default_factory=dict)

    def refs(self) -> tuple[str, ...]:
        """Distinct workflow versions: the top ref first, then each instance in path order."""
        return tuple(dict.fromkeys([self.ref, *self.instances.values()]))


@dataclass
class Plan:
    id: str
    request: str
    # Human in the loop: approvals wait for a person and decisions may stay open until run
    # time. Without it, approvals pass on evidence and every decision is settled up front.
    hitl: bool
    workflow: WorkflowPin | None = None

    tasks: dict[str, Task] = field(default_factory=dict)
    sealed: bool = False
    gates: dict[str, Gate] = field(default_factory=dict)
    # Step inputs another plan hands over through a program link. No task of this plan
    # produces them. Sorted and unique; empty for every plan outside a program.
    imports: tuple[str, ...] = ()
    # Global-context names -> the producers behind them. None: every task output is global.
    exports: dict[str, tuple[Binding, ...]] | None = None

    @classmethod
    def create(
        cls, plan_id: str, request: str, *, hitl: bool, workflow: WorkflowPin | None = None
    ) -> "Plan":
        require_text(plan_id, "Plan ID")
        if not PLAN_ID.fullmatch(plan_id):
            raise InvalidIdentifier("Plan ID", plan_id)
        require_text(request, "Request")
        return cls(id=plan_id, request=request, hitl=hitl, workflow=workflow)

    @property
    def next_step(self) -> str:
        if self.sealed and all(self.status(k) in {"completed", "skipped"} for k in self.tasks):
            return "review"
        return "execution" if self.sealed else "decomposition"

    def put(self, definition: TaskDefinition) -> bool:
        definition.validate()
        previous = self.tasks.get(definition.id)
        if previous and previous.definition == definition:
            return False
        if self.sealed:
            raise WorkflowGate("The task graph is sealed.")
        self.tasks[definition.id] = Task(definition=definition)
        return True

    def seal(self) -> bool:
        if self.sealed:
            return False
        if not self.tasks:
            raise WorkflowGate("Define at least one task before sealing.")
        graph = {key: task.definition.requires for key, task in self.tasks.items()}
        graph.update({key: gate.requires for key, gate in self.gates.items()})
        for key, deps in graph.items():
            missing = set(deps).difference(graph)
            if missing:
                raise WorkflowGate(f"Task {key} has missing prerequisites: {sorted(missing)}.")
        try:
            tuple(TopologicalSorter(graph).static_order())
        except CycleError as error:
            raise WorkflowGate(f"Dependency cycle: {error.args[1]}.") from error
        self._check_bindings()
        if missing_inputs := self._missing_inputs(list(self.tasks)):
            raise WorkflowGate(
                "Some inputs are produced by no earlier task: "
                + "; ".join(f"{k} needs {v}" for k, v in missing_inputs.items())
                + ".",
                {"missing_inputs": missing_inputs},
            )
        open_decisions = [
            k
            for k, g in self.gates.items()
            if g.kind == "decision" and g.resolution is None and g.decider != "agent"
        ]
        if open_decisions and not self.hitl:
            raise WorkflowGate(
                f"Decisions {open_decisions} need a person. Create the plan with --hitl, "
                "or give each a resolve rule or `by: agent` in the workflow.",
                {"decisions": open_decisions},
            )
        self.sealed = True
        self.settle()
        return True

    def _check_bindings(self) -> None:
        """Every binding names an upstream task that declares the output; so does every export."""
        bad_bindings: dict[str, list[str]] = {}
        for key, task in self.tasks.items():
            bindings = task.definition.bindings
            if bindings is None:
                continue
            upstream = self.ancestors(key)
            bad = [
                name
                for name, b in bindings.items()
                if name not in task.definition.inputs
                or b.task not in self.tasks
                or b.task not in upstream
                or b.output not in self.tasks[b.task].definition.outputs
            ]
            if bad:
                bad_bindings[key] = bad
        bad_exports = [
            name
            for name, bs in (self.exports or {}).items()
            if any(
                b.task not in self.tasks or b.output not in self.tasks[b.task].definition.outputs
                for b in bs
            )
        ]
        if bad_bindings or bad_exports:
            metadata: dict[str, object] = {}
            if bad_bindings:
                metadata["bad_bindings"] = bad_bindings
            if bad_exports:
                metadata["bad_exports"] = bad_exports
            raise WorkflowGate(
                "Some bindings name a task that is not an upstream producer: "
                f"{bad_bindings or bad_exports}.",
                metadata,
            )

    @property
    def finished(self) -> bool:
        return self.next_step == "review"

    @property
    def composed(self) -> bool:
        return bool(self.workflow and self.workflow.instances)

    def _is_verify(self, key: str) -> bool:
        definition = self.tasks[key].definition
        return definition.step_id == "verify" or (self.composed and definition.profile == "verify")

    def verified_in(self, path: str) -> bool:
        """A task under the instance path ran a `verify` step (or profile, when composed)."""
        return any(self.status(k) == "completed" and self._is_verify(k) for k in self.scope(path))

    @property
    def verified(self) -> bool:
        """A task running a workflow `verify` step completed, with evidence for every check."""
        return self.verified_in("")

    def _origin(self, key: str) -> str:
        while (t := self.tasks.get(key)) is not None and t.definition.split_from:
            key = t.definition.split_from
        return key

    def instance_path(self, key: str) -> str:
        """The path of the instance a node belongs to; '' for a top-level node."""
        return self._origin(key).rpartition(".")[0]

    def instance_of(self, key: str) -> str | None:
        """The "id@version" of the nested instance a node belongs to; None at the top."""
        path = self.instance_path(key)
        return self.workflow.instances.get(path) if self.workflow and path else None

    def scope(self, path: str) -> tuple[str, ...]:
        """Task IDs under the instance path ('' = all); a split child counts under its origin."""
        return tuple(
            k
            for k in self.tasks
            if path == "" or (p := self.instance_path(k)) == path or p.startswith(path + ".")
        )

    def finished_in(self, path: str) -> bool:
        return all(self.status(k) in {"completed", "skipped"} for k in self.scope(path))

    def failed_attempts_in(self, path: str) -> int:
        return sum(a.failure is not None for k in self.scope(path) for a in self.tasks[k].attempts)

    @property
    def failed_attempts(self) -> int:
        return sum(a.failure is not None for t in self.tasks.values() for a in t.attempts)

    def settle(self) -> bool:
        """Without a human in the loop, pass every approval whose prerequisites are done.

        Each prerequisite task only completes with evidence for every one of its done-when
        checks, so an approval passes exactly when the work before it is proven.
        """
        if self.hitl or not self.sealed:
            return False
        changed = False
        progress = True
        while progress:
            progress = False
            for key, gate in self.gates.items():
                if (
                    gate.kind == "approval"
                    and gate.resolution is None
                    and key not in self.skipped
                    and not self._unfinished(gate.requires)
                ):
                    gate.resolution = "approved"
                    changed = progress = True
        return changed

    @property
    def skipped(self) -> frozenset[str]:
        """Nodes whose every incoming edge sits on a branch that was not chosen."""
        graph = {key: task.definition.requires for key, task in self.tasks.items()}
        graph.update({key: gate.requires for key, gate in self.gates.items()})
        skipped: set[str] = set()
        try:
            order = tuple(TopologicalSorter(graph).static_order())
        except CycleError:
            return frozenset()  # an unsealed draft; seal() reports the cycle
        for key in order:
            deps = graph.get(key, ())
            if deps and all(
                dep in skipped or (dep in self.gates and self.gates[dep].drops(key)) for dep in deps
            ):
                skipped.add(key)
        return frozenset(skipped)

    def status(self, key: str) -> str:
        if key in self.skipped:
            return "skipped"
        task = self.tasks[key]
        if task.children:
            return "completed" if self._delivered(key) is not None else "split"
        return task.status

    def _unfinished(self, requires: tuple[str, ...]) -> tuple[str, ...]:
        skipped = self.skipped
        return tuple(dep for dep in requires if dep not in skipped and not self._done(dep))

    def _done(self, key: str) -> bool:
        # A gate is passed only once it is resolved and everything before it is done: a
        # decision settled up front by a workflow rule must not let its branch jump ahead.
        if key in self.gates:
            gate = self.gates[key]
            return gate.resolution is not None and not self._unfinished(gate.requires)
        return key in self.tasks and self._delivered(key) is not None

    def _delivered(self, key: str) -> dict[str, str] | None:
        """A task's outputs; a split task delivers once every child has, their outputs merged."""
        task = self.tasks[key]
        if not task.children:
            return task.delivered
        merged: dict[str, str] = {}
        for child in task.children:
            outputs = self._delivered(child)
            if outputs is None:
                return None
            merged.update(outputs)
        return merged

    def _order(self) -> list[str]:
        """Every node in dependency order, ties broken by the order nodes were added."""
        graph = {key: self._requires(key) for key in [*self.tasks, *self.gates]}
        index = {key: i for i, key in enumerate(graph)}
        waiting = {key: {d for d in deps if d in graph} for key, deps in graph.items()}
        order: list[str] = []
        while ready := sorted(
            (k for k, deps in waiting.items() if not deps), key=index.__getitem__
        ):
            key = ready[0]
            order.append(key)
            del waiting[key]
            for deps in waiting.values():
                deps.discard(key)
        return order + sorted(waiting, key=index.__getitem__)  # a cycle; seal() reports it

    def order(self) -> list[str]:
        """Every node in dependency order."""
        return self._order()

    def ancestors(self, key: str) -> frozenset[str]:
        """Every node that must be done before this one."""
        return frozenset(self._ancestors(key))

    def conditional(self, key: str) -> bool:
        """True when the node is skipped, or has an unresolved decision gate among its
        ancestors, so it may never run."""
        return key in self.skipped or any(
            (gate := self.gates.get(node)) is not None
            and gate.kind == "decision"
            and gate.resolution is None
            for node in self._ancestors(key)
        )

    def producers(self, output: str) -> tuple[str, ...]:
        """Workflow-defined tasks (split_from is None) that declare `output`, in task order.

        With exports, the producers behind that global name.
        """
        if self.exports is not None:
            return tuple(b.task for b in self.exports.get(output, ()))
        return tuple(
            key
            for key, task in self.tasks.items()
            if task.definition.split_from is None and output in task.definition.outputs
        )

    def exported_name(self, output: str) -> str:
        """The producing task's own name for a global name; `output` itself without exports."""
        if self.exports is None or not (found := self.exports.get(output)):
            return output
        return found[0].output

    def importers(self, name: str) -> tuple[str, ...]:
        """Leaf tasks (no children) that need imported input `name`.

        A task needs it when `name` is in its step inputs, or in the inputs of any task in
        its `split_from` chain, and no in-plan ancestor of the task produces `name`.
        """
        found: list[str] = []
        for key, task in self.tasks.items():
            if task.children or not self._takes(key, name):
                continue
            bindings = task.definition.bindings
            if bindings is not None:
                if name != "request" and name not in bindings:
                    found.append(key)
                continue
            if any(
                node in self.tasks and name in self.tasks[node].definition.outputs
                for node in self._ancestors(key)
            ):
                continue
            found.append(key)
        return tuple(found)

    def _takes(self, key: str, name: str) -> bool:
        seen: set[str] = set()
        node: str | None = key
        while node is not None and node in self.tasks and node not in seen:
            seen.add(node)
            definition = self.tasks[node].definition
            if definition.step is not None and name in definition.inputs:
                return True
            node = definition.split_from
        return False

    def delivery(self, key: str) -> dict[str, str] | None:
        """Outputs a task delivered (children merged for a split parent); None until then."""
        self.task(key)
        return self._delivered(key)

    def _ancestors(self, key: str) -> set[str]:
        seen: set[str] = set()
        frontier = list(self._requires(key))
        while frontier:
            node = frontier.pop()
            if node not in seen:
                seen.add(node)
                frontier.extend(self._requires(node))
        return seen

    def _write_conflicts(self, key: str) -> tuple[str, ...]:
        """Earlier tasks that may run at the same time as this one and write the same paths.

        Two such tasks run one after the other in dependency order, so the extra waits never
        form a cycle.
        """
        writes = self.tasks[key].definition.writes
        if not writes:
            return ()
        order = self._order()
        position = order.index(key)
        ancestors = self._ancestors(key)
        skipped = self.skipped
        found: list[str] = []
        for other in order[:position]:
            task = self.tasks.get(other)
            if (
                task is None
                or task.children
                or other in ancestors
                or other in skipped
                or key in self._ancestors(other)
                or not conflicts(writes, task.definition.writes)
            ):
                continue
            found.append(other)
        return tuple(found)

    def blockers(self, key: str) -> tuple[str, ...]:
        if key in self.skipped:
            return ()
        task = self.tasks[key]
        if task.children:
            return tuple(c for c in task.children if not self._done(c))
        waits = (*task.definition.requires, *self._write_conflicts(key))
        return self._unfinished(waits)

    @property
    def waiting(self) -> tuple[str, ...]:
        """Open gates whose prerequisites are done: they wait for a resolution."""
        skipped = self.skipped
        return tuple(
            key
            for key, gate in self.gates.items()
            if self.sealed
            and gate.resolution is None
            and key not in skipped
            and not self._unfinished(gate.requires)
        )

    @property
    def ready(self) -> tuple[str, ...]:
        skipped = self.skipped
        return tuple(
            key
            for key in self.tasks
            if self.sealed
            and key not in skipped
            and not self.tasks[key].children
            and self.tasks[key].status == "pending"
            and not self.blockers(key)
        )

    def _missing_inputs(self, keys: list[str]) -> dict[str, list[str]]:
        """Step inputs that no ancestor produces; `request` always comes from the plan."""
        missing: dict[str, list[str]] = {}
        for key in keys:
            definition = self.tasks[key].definition
            if definition.step is None:
                continue
            produced = {"request", *self.imports}
            if definition.bindings is not None:
                produced.update(definition.bindings)
            else:
                for node in self._ancestors(key):
                    if node in self.tasks:
                        produced.update(self.tasks[node].definition.outputs)
            if absent := [name for name in definition.inputs if name not in produced]:
                missing[key] = absent
        return missing

    def split(self, key: str, definitions: list[TaskDefinition], reason: str) -> bool:
        """Divide a pending task into child tasks that may run in parallel.

        Children start after the parent's prerequisites, may order themselves among each
        other, and must together produce every output and cover every done-when check of the
        parent. Siblings that could run at the same time must write different paths.
        """
        require_text(reason, "Split reason")
        task = self.task(key)
        if task.children:
            same = [self.tasks[c].definition for c in task.children if c in self.tasks]
            if task.split_reason == reason and same == self._children(task.definition, definitions):
                return False
            raise WorkflowGate(f"Task {key!r} is already split into {list(task.children)}.")
        if key in self.skipped or task.status != "pending":
            raise WorkflowGate(f"Only a pending task can be split; {key!r} is {self.status(key)}.")
        if not definitions:
            raise WorkflowGate("A split needs at least one child task.")
        ids = [d.id for d in definitions]
        if taken := sorted({i for i in ids if i in self.tasks or i in self.gates}):
            raise WorkflowGate(f"Child IDs {taken} are already used in this plan.")
        if len(set(ids)) != len(ids):
            raise WorkflowGate("Child task IDs must be unique.")
        parent = task.definition
        problems: list[str] = []
        for d in definitions:
            d.validate()
            if outside := [r for r in d.requires if r not in ids]:
                problems.append(f"{d.id} requires {outside}, which are not siblings")
            if parent.writes and (
                escaped := [w for w in d.writes if not any(within(w, p) for p in parent.writes)]
            ):
                problems.append(f"{d.id} writes {escaped} outside {list(parent.writes)}")
        for label, wanted, given in (
            ("outputs", parent.outputs, {o for d in definitions for o in d.outputs}),
            ("done-when checks", parent.criteria, {c for d in definitions for c in d.criteria}),
        ):
            if uncovered := [w for w in wanted if w not in given]:
                problems.append(f"no child covers the parent's {label} {uncovered}")
        try:
            tuple(TopologicalSorter({d.id: d.requires for d in definitions}).static_order())
        except CycleError as error:
            problems.append(f"children form a cycle: {error.args[1]}")
        if problems:
            raise WorkflowGate("Cannot split " + key + ": " + "; ".join(problems) + ".")
        children = self._children(parent, definitions)
        for child in children:
            self.tasks[child.id] = Task(definition=child)
        task.children = tuple(ids)
        task.split_reason = reason
        clashes: list[str] = []
        for i, a in enumerate(children):
            for b in children[i + 1 :]:
                shared = conflicts(a.writes, b.writes)
                if (
                    shared
                    and a.id not in self._ancestors(b.id)
                    and b.id not in self._ancestors(a.id)
                ):
                    clashes.append(f"{a.id} and {b.id} both write {sorted({x for x, _ in shared})}")
        missing = self._missing_inputs(ids)
        if clashes or missing:
            for child_id in ids:
                del self.tasks[child_id]
            task.children, task.split_reason = (), None
            details = clashes + [
                f"{k} needs {v}, which no earlier task produces" for k, v in missing.items()
            ]
            raise WorkflowGate(
                f"Cannot split {key}: " + "; ".join(details) + ".",
                {"conflicts": clashes, "missing_inputs": missing},
            )
        return True

    def _children(
        self, parent: TaskDefinition, definitions: list[TaskDefinition]
    ) -> list[TaskDefinition]:
        """The stored form of every child of a split: the single place children are built."""
        siblings = {d.id: d for d in definitions}
        return [self._child(parent, d, siblings) for d in definitions]

    def _child(
        self,
        parent: TaskDefinition,
        child: TaskDefinition,
        siblings: Mapping[str, TaskDefinition],
    ) -> TaskDefinition:
        """One child: today's `replace(...)` field rules, with `bindings` from the layers."""
        requires = (*parent.requires, *child.requires)
        step = child.step or parent.step
        bindings: dict[str, Binding] | None = None
        if child.bindings is not None or parent.bindings is not None:
            bindings = dict(child.bindings or {})
            for name, binding in (parent.bindings or {}).items():
                bindings.setdefault(name, binding)
            if step is not None:
                bindings.update(self._derive_bindings(requires, child.inputs, bindings, siblings))
        return replace(
            child,
            requires=requires,
            step=step,
            params=child.params or dict(parent.params),
            bindings=bindings,
            reads_forbidden=tuple(dict.fromkeys((*parent.reads_forbidden, *child.reads_forbidden))),
            skills=child.skills or parent.skills,
            agents=child.agents or parent.agents,
            tools=child.tools or parent.tools,
            optional=child.optional or parent.optional,
            worker=child.worker or parent.worker,
            role=child.role or parent.role,
            variant=child.variant or parent.variant,
            split_from=parent.id,
        )

    def _derive_bindings(
        self,
        requires: tuple[str, ...],
        inputs: tuple[str, ...],
        bound: Mapping[str, Binding],
        siblings: Mapping[str, TaskDefinition],
    ) -> dict[str, Binding]:
        """Bindings for the declared inputs that `bound` leaves open; only the new entries."""
        order = self._required_order(requires, siblings)
        found: dict[str, Binding] = {}
        for name in inputs:
            if name == "request" or name in bound:
                continue
            for node in order:
                if node in siblings:
                    outputs = siblings[node].outputs
                elif node in self.tasks:
                    outputs = self.tasks[node].definition.outputs
                else:
                    continue
                if name in outputs:
                    found[name] = Binding(task=node, output=name)
                    break
        return found

    def _required_order(
        self, requires: tuple[str, ...], siblings: Mapping[str, TaskDefinition]
    ) -> list[str]:
        """Required task ids, nearest first (breadth first), each once."""
        order: list[str] = []
        frontier = list(requires)
        while frontier:
            following: list[str] = []
            for node in frontier:
                if node in order:
                    continue
                order.append(node)
                if node in siblings:
                    following.extend(siblings[node].requires)
                elif node in self.gates:
                    frontier.extend(self.gates[node].requires)
            frontier = following
        return order

    def brief_inputs(self, key: str) -> dict[str, dict[str, str]]:
        if not self.sealed:
            raise WorkflowGate("Seal the task graph before exporting a brief.")
        if key not in self.tasks:
            raise WorkflowGate(f"Unknown task {key!r}.")
        blocked = self.blockers(key)
        if blocked:
            raise WorkflowGate(f"Task {key!r} is waiting on {list(blocked)}.")
        return {
            dep: dict(delivered)
            for dep in self.tasks[key].definition.requires
            if dep in self.tasks and (delivered := self._delivered(dep)) is not None
        }

    def decision_inputs(self, key: str) -> dict[str, dict[str, str]]:
        """What the tasks before a decision delivered, through any gates in between."""
        if not self.sealed:
            raise WorkflowGate("Seal the task graph before exporting a brief.")
        gate = self.gates.get(key)
        if gate is None or gate.kind != "decision":
            raise WorkflowGate(f"{key!r} is not a decision of plan {self.id!r}.")
        if key in self.skipped:
            raise WorkflowGate(f"Decision {key!r} lies on a branch that was not chosen.")
        if waiting := self._unfinished(gate.requires):
            raise WorkflowGate(f"Decision {key!r} is waiting on {list(waiting)}.")
        found: dict[str, dict[str, str]] = {}
        frontier = list(gate.requires)
        seen: set[str] = set()
        while frontier:
            dep = frontier.pop(0)
            if dep in seen:
                continue
            seen.add(dep)
            if dep in self.gates:
                frontier.extend(self.gates[dep].requires)
            elif dep in self.tasks and (delivered := self._delivered(dep)) is not None:
                found[dep] = dict(delivered)
        return found

    def _requires(self, key: str) -> tuple[str, ...]:
        if key in self.tasks:
            return self.tasks[key].definition.requires
        return self.gates[key].requires if key in self.gates else ()

    def artifacts(self, key: str) -> dict[str, str]:
        """Each input a step task declares, from the nearest upstream task that produced it.

        `request` falls back to the plan's request when no upstream task produced one.
        """
        definition = self.task(key).definition
        if definition.step is None:
            return {}
        if definition.bindings is not None:
            return self._bound(definition)
        order: list[str] = []
        frontier = list(definition.requires)
        while frontier:  # breadth first: nearer ancestors win
            following: list[str] = []
            for node in frontier:
                if node not in order:
                    order.append(node)
                    following.extend(self._requires(node))
            frontier = following
        found: dict[str, str] = {}
        for name in definition.inputs:
            for node in order:
                delivered = self._delivered(node) if node in self.tasks else None
                if delivered and name in delivered:
                    found[name] = delivered[name]
                    break
            else:
                if name == "request":
                    found[name] = self.request
        return found

    def _bound(self, definition: TaskDefinition) -> dict[str, str]:
        """Each input read through its binding; nothing is searched upstream."""
        found: dict[str, str] = {}
        bindings = definition.bindings or {}
        for name in definition.inputs:
            if (b := bindings.get(name)) is not None:
                delivered = self._delivered(b.task) if b.task in self.tasks else None
                if delivered and b.output in delivered:
                    found[name] = delivered[b.output]
            elif name == "request":
                found[name] = self.request
        return found

    def compile(
        self,
        definitions: list[TaskDefinition],
        gates: dict[str, Gate],
        imports: tuple[str, ...] = (),
        exports: dict[str, tuple[Binding, ...]] | None = None,
    ) -> bool:
        """Store a whole harness and seal it; the same harness again changes nothing."""
        wanted = tuple(sorted(set(imports)))
        if self.sealed:
            same = {d.id: d for d in definitions} == {
                k: t.definition for k, t in self.tasks.items()
            }
            if (
                same
                and wanted == self.imports
                and exports == self.exports
                and self.gates.keys() == gates.keys()
                and all(self.gates[k].same_shape(g) for k, g in gates.items())
            ):
                return False
            raise WorkflowGate("The task graph is sealed with a different harness.")
        self.imports = wanted
        self.exports = exports
        for definition in definitions:
            self.put(definition)
        self.gates = gates
        return self.seal()

    def resolve(self, key: str, branch: str, reason: str | None = None) -> bool:
        if not self.sealed:
            raise WorkflowGate("Seal the task graph before resolving decisions.")
        if key not in self.gates:
            raise WorkflowGate(f"Unknown decision or approval {key!r}.")
        if key in self.skipped:
            raise WorkflowGate(f"Node {key!r} lies on a branch that was not chosen.")
        if self.gates[key].kind == "approval" and not self.hitl:
            raise WorkflowGate(
                f"Approval {key!r} passes on evidence in a plan without a human in the loop."
            )
        gate = self.gates[key]
        waiting = self._unfinished(gate.requires)
        if waiting and gate.resolution is None and gate.looped == branch:
            return False  # the same loop again: its nodes are already running once more
        if waiting:
            raise WorkflowGate(f"Node {key!r} is waiting on {list(waiting)}.")
        if branch in gate.loops:
            return self._loop(key, branch, reason)
        changed = gate.resolve(branch, reason)
        self.settle()
        return changed

    def _loop(self, key: str, branch: str, reason: str | None) -> bool:
        """Take a branch back to earlier nodes: they and everything after them run again."""
        gate = self.gates[key]
        if gate.rounds >= gate.max_loops:
            others = [o for o in gate.options if o not in gate.loops]
            raise WorkflowGate(
                f"{key!r} already looped back {gate.rounds} times, its limit; choose "
                f"{others} or fix the work by hand.",
                {"options": others, "rounds": gate.rounds},
            )
        gate.resolve(branch, reason)
        self._reopen(key, gate.loops[branch])
        gate.resolution = None
        gate.rounds += 1
        gate.looped = branch
        self.settle()
        return True

    def _reopen(self, key: str, targets: tuple[str, ...]) -> None:
        """Make the loop targets and every node after them pending again."""
        successors: dict[str, set[str]] = {}
        for node in [*self.tasks, *self.gates]:
            for dep in self._requires(node):
                successors.setdefault(dep, set()).add(node)
        seen: set[str] = set()
        frontier = list(targets)
        while frontier:
            node = frontier.pop()
            if node in seen:
                continue
            seen.add(node)
            frontier.extend(successors.get(node, ()))
            if node in self.tasks:
                frontier.extend(self.tasks[node].children)
        for node in seen:
            if node in self.tasks:
                if self.tasks[node].current is not None:  # only work that ran runs again
                    self.tasks[node].generation += 1
            elif node != key and self.gates[node].decider != "rule":
                self.gates[node].resolution = None
                self.gates[node].reason = None

    def task(self, key: str) -> Task:
        if key not in self.tasks:
            raise WorkflowGate(f"Unknown task {key!r}.")
        return self.tasks[key]

    def claim(self, key: str, assignment: str, worker: str) -> bool:
        require_text(assignment, "Assignment")
        require_text(worker, "Worker")
        task = self.task(key)
        attempt = task.current
        if attempt and attempt.assignment == assignment and attempt.worker == worker:
            return False
        if key not in self.ready:
            raise WorkflowGate(f"Task {key!r} is not ready to claim.")
        if any(previous.assignment == assignment for previous in task.attempts):
            raise WorkflowGate("Use a new assignment ID for each attempt.")
        task.attempts.append(
            Attempt(assignment=assignment, worker=worker, generation=task.generation)
        )
        return True

    def complete(self, key: str, assignment: str, evidence: Evidence) -> bool:
        task = self.task(key)
        attempt = task.assigned(assignment)
        if attempt.evidence == evidence:
            return False
        if task.status != "claimed":
            raise WorkflowGate(f"Task {key!r} is already settled.")
        for label, supplied, required in (
            ("output", evidence.outputs, task.definition.outputs),
            ("criterion", evidence.criteria, task.definition.criteria),
            ("GUI check", evidence.gui, task.definition.gui_checks),
        ):
            if set(supplied) != set(required):
                missing = [name for name in required if name not in supplied]
                unexpected = sorted(set(supplied) - set(required))
                raise WorkflowGate(
                    f"Expected {label} evidence for {list(required)}; "
                    f"missing {missing}, unexpected {unexpected}.",
                    {"missing": missing, "unexpected": unexpected},
                )
        for section in (evidence.outputs, evidence.criteria, evidence.gui):
            for value in section.values():
                require_text(value, "Evidence")
        attempt.evidence = evidence
        self.settle()
        return True

    def fail(self, key: str, assignment: str, reason: str) -> bool:
        require_text(reason, "Failure reason")
        task = self.task(key)
        attempt = task.assigned(assignment)
        if attempt.failure == reason:
            return False
        if task.status != "claimed":
            raise WorkflowGate("Only an active assignment can report a failure.")
        attempt.failure = reason
        return True

    def retry(self, key: str, assignment: str) -> bool:
        task = self.task(key)
        if (
            task.status == "pending"
            and task.attempts
            and task.attempts[-1].assignment == assignment
            and task.attempts[-1].failure
        ):
            return False
        task.assigned(assignment)
        if task.status != "failed":
            raise WorkflowGate("Only a failed attempt can be retried.")
        task.generation += 1
        return True

    def reserve_dispatch(self, key: str, assignment: str, intent: Dispatch) -> bool:
        if intent.placement.needs_repo and intent.repo is None:
            raise MissingOrcaRepo(key)
        fresh = self.claim(key, assignment, intent.agent)
        attempt = self.task(key).assigned(assignment)
        if fresh:
            attempt.dispatch = intent
            return True
        old = attempt.dispatch
        if not old or _dispatch_terms(old) != _dispatch_terms(intent):
            raise DispatchConflict("Assignment already exists with different placement.")
        if not _same_model(old, intent):
            raise DispatchConflict(
                f"Assignment already exists with model {old.model!r}, not {intent.model!r}."
            )
        return False

    def attach_dispatch(
        self, key: str, assignment: str, remote_task: str, dispatch_id: str, workspace: str
    ) -> bool:
        placement = self.task(key).assigned(assignment).dispatch
        if placement is None:
            raise WorkflowGate("Assignment has no Orca dispatch intent.")
        ids = (remote_task, dispatch_id, workspace)
        previous = placement.remote_task, placement.dispatch_id, placement.workspace
        if ids == previous:
            return False
        if placement.dispatch_id:
            raise WorkflowGate(
                "Conflicting Orca receipt. Inspect the assignment before proceeding."
            )
        placement.remote_task, placement.dispatch_id, placement.workspace = ids
        return True


def _same_model(old: Dispatch, intent: Dispatch) -> bool:
    """Whether a replayed reservation asks for the model the saved dispatch recorded.

    True when `old.model is None` (a record saved before this change) or both ids are equal.
    """
    return old.model is None or old.model == intent.model


def _dispatch_terms(dispatch: Dispatch) -> tuple[str | None, ...]:
    """The terms two dispatches of one assignment must share to be the same dispatch."""
    return (
        dispatch.run,
        dispatch.placement,
        dispatch.repo,
        dispatch.agent,
        dispatch.base,
        dispatch.effort,
    )
