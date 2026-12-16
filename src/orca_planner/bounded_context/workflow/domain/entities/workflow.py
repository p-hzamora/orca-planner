"""A workflow: a saved decision diagram whose nodes run pinned step versions."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Literal

from orca_planner.bounded_context.workflow.domain.entities.step import (
    ARTIFACT,
    ROLE_KEY,
    ROLE_PREFIX,
    STEP_ID,
    WORKFLOW_PREFIX,
    RoleRef,
    Step,
    StepRef,
    Worker,
)
from orca_planner.bounded_context.workflow.domain.services.roles import RoleLookup, RoleMiss
from orca_planner.shared.graph import loop_edges
from orca_planner.shared.paths import conflicts

WorkflowStatus = Literal["draft", "tested", "deprecated"]
STATUSES: tuple[WorkflowStatus, ...] = ("draft", "tested", "deprecated")
ParamType = Literal["bool", "str"]
NodeKind = Literal["task", "decision", "approval", "workflow"]
FORWARD = "params."
_RULE = re.compile(
    r"\s*(?P<then>[^\s]+)\s+if\s+params\.(?P<param>[a-z][a-z0-9_]*)"
    r"(?:\s*==\s*(?P<quote>['\"]?)(?P<value>[^'\"]*)(?P=quote))?\s+else\s+(?P<otherwise>[^\s]+)\s*"
)
_CONSTANT = re.compile(r"\s*([^\s]+)\s*")


@dataclass(frozen=True, slots=True)
class Resolve:
    """`BRANCH if params.NAME [== VALUE] else BRANCH`, or a single constant BRANCH."""

    then: str
    param: str | None = None
    equals: str | None = None
    otherwise: str | None = None

    @classmethod
    def parse(cls, text: str) -> "Resolve | None":
        if match := _RULE.fullmatch(text):
            value = match.group("value")
            return cls(match["then"], match["param"], value, match["otherwise"])
        if match := _CONSTANT.fullmatch(text):
            return cls(match.group(1))
        return None

    def branches(self) -> tuple[str, ...]:
        return (self.then,) if self.otherwise is None else (self.then, self.otherwise)

    def choose(self, params: Mapping[str, str]) -> str:
        if self.param is None or self.otherwise is None:
            return self.then
        value = params[self.param]
        hit = value == "true" if self.equals is None else value == self.equals
        return self.then if hit else self.otherwise

    def __str__(self) -> str:
        if self.param is None:
            return self.then
        test = "" if self.equals is None else f" == {self.equals!r}"
        return f"{self.then} if params.{self.param}{test} else {self.otherwise}"


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkflowParam:
    type: ParamType = "str"
    default: str | None = None
    description: str = ""
    # The values a str param allows; empty means any. A role node's variant param lists the
    # variants to check at validate time.
    values: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkflowNode:
    key: str
    kind: NodeKind
    label: str
    # A step, a role (late-bound by `variant`) or, when kind is "workflow", a workflow.
    uses: StepRef | RoleRef
    with_: Mapping[str, str] = field(default_factory=dict)
    resolve: Resolve | None = None
    # Who settles an open decision at run time: a person (the default) or an agent.
    decider: Literal["person", "agent"] | None = None
    # What each branch means, by label, for whoever settles the node.
    when: Mapping[str, str] = field(default_factory=dict)
    # How many times a branch that loops back may be taken; None means the default.
    max_loops: int | None = None
    # Workflow nodes only: the sub-workflow's output name -> the name used in this workflow.
    outputs: Mapping[str, str] = field(default_factory=dict)
    # Overrides the step's worker wholesale; an empty Worker clears it.
    worker: Worker | None = None
    # Role nodes only: a variant key, or `params.NAME` naming a str workflow param.
    variant: str | None = None

    @property
    def late_bound(self) -> bool:
        return isinstance(self.uses, RoleRef)

    def variant_param(self) -> str | None:
        """The workflow param that picks the variant, when it is not a literal."""
        if self.variant is not None and self.variant.startswith(FORWARD):
            return self.variant.removeprefix(FORWARD)
        return None

    @property
    def reference(self) -> str:
        """`workflow:id@v` for a workflow node, `role:ROLE` for a role node, else the step."""
        if self.kind == "workflow":
            return f"{WORKFLOW_PREFIX}{self.uses}"
        if isinstance(self.uses, RoleRef):
            return f"{ROLE_PREFIX}{self.uses}"
        return str(self.uses)


def candidate_variants(workflow: "Workflow", node: WorkflowNode) -> tuple[str, ...] | str:
    """Every variant a role node may bind: its literal, or each value its param allows (else
    the param's default). A string result is the problem that prevents listing them."""
    if node.variant is None:
        return "needs a variant"
    name = node.variant_param()
    if name is None:
        return (node.variant,)
    param = workflow.params.get(name)
    if param is None:
        return f"variant {node.variant} is not a parameter of this workflow"
    if param.type != "str":
        return f"variant parameter {name!r} must be a str parameter"
    if param.values:
        return param.values
    if param.default is not None:
        return (param.default,)
    return f"variant parameter {name!r} needs values or a default so every variant can be checked"


def representative_step(
    workflow: "Workflow", node: WorkflowNode, roles: RoleLookup | None
) -> Step | None:
    """The first candidate variant that resolves; every variant has the same interface."""
    if roles is None or not isinstance(node.uses, RoleRef):
        return None
    candidates = candidate_variants(workflow, node)
    if isinstance(candidates, str):
        return None
    for variant in candidates:
        found = roles(node.uses, variant)
        if isinstance(found, Step):
            return found
    return None


@dataclass(frozen=True, slots=True)
class Edge:
    source: str
    target: str
    label: str | None = None


Problem = tuple[str | None, str]


@dataclass(frozen=True, slots=True, kw_only=True)
class Workflow:
    id: str
    version: int
    status: WorkflowStatus
    description: str
    diagram: str
    nodes: Mapping[str, WorkflowNode]
    edges: tuple[Edge, ...]
    params: Mapping[str, WorkflowParam] = field(default_factory=dict)
    # Names needed from the enclosing context, and names published to it.
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()

    def has_workflows(self) -> bool:
        return any(node.kind == "workflow" for node in self.nodes.values())

    def loops(self) -> set[tuple[str, str]]:
        """Edges that go back to an earlier node: the labelled branches that loop."""
        return loop_edges(
            self.nodes,
            (
                (e.source, e.target, e.label is not None and self._kind(e.source) != "task")
                for e in self.edges
            ),
        )

    def _kind(self, key: str) -> str | None:
        node = self.nodes.get(key)
        return node.kind if node else None

    def _labelled(self, key: str, back: bool) -> dict[str, tuple[str, ...]]:
        loops = self.loops()
        found: dict[str, list[str]] = {}
        for edge in self.edges:
            if edge.source != key:
                continue
            label = edge.label
            if label is None and self.nodes[key].kind == "approval":
                label = "approved"
            if label is None:
                continue
            found.setdefault(label, [])
            if ((edge.source, edge.target) in loops) == back:
                found[label].append(edge.target)
        return {label: tuple(targets) for label, targets in found.items()}

    def branches(self, key: str) -> dict[str, tuple[str, ...]]:
        """Each branch label and the later nodes it leads to (a loop-only branch leads to
        none). An approval has branches only when it labels its edges."""
        found = self._labelled(key, back=False)
        node = self.nodes.get(key)
        if node is not None and node.kind == "approval":
            if not any(e.source == key and e.label for e in self.edges):
                return {}
            found.setdefault("approved", ())
        return found

    def loop_branches(self, key: str) -> dict[str, tuple[str, ...]]:
        """Branch labels that go back to earlier nodes, and those nodes."""
        return {k: v for k, v in self._labelled(key, back=True).items() if v}

    def predecessors(self, key: str) -> tuple[str, ...]:
        loops = self.loops()
        return tuple(
            dict.fromkeys(
                e.source for e in self.edges if e.target == key and (e.source, key) not in loops
            )
        )

    def ancestors(self, key: str) -> set[str]:
        seen: set[str] = set()
        frontier = list(self.predecessors(key))
        while frontier:
            node = frontier.pop()
            if node not in seen:
                seen.add(node)
                frontier.extend(self.predecessors(node))
        return seen

    def _steps(
        self, lookup: Callable[[StepRef], Step | None], roles: RoleLookup | None = None
    ) -> dict[str, Step]:
        found: dict[str, Step] = {}
        for key, node in self.nodes.items():
            if node.kind == "workflow":
                continue
            if isinstance(node.uses, RoleRef):
                step = representative_step(self, node, roles)
            else:
                step = lookup(node.uses) if node.uses.version is not None else None
            if step is not None:
                found[key] = step
        return found

    def missing_inputs(
        self, lookup: Callable[[StepRef], Step | None], *, roles: RoleLookup | None = None
    ) -> dict[str, list[str]]:
        """Step inputs that no earlier node produces; `request` always comes from the task."""
        steps = self._steps(lookup, roles)
        missing: dict[str, list[str]] = {}
        for key, step in steps.items():
            produced = {"request", *self.inputs}
            for node in self.ancestors(key) & steps.keys():
                produced.update(steps[node].outputs)
            if absent := [name for name in step.inputs if name not in produced]:
                missing[key] = absent
        return missing

    def unnecessary_edges(
        self, lookup: Callable[[StepRef], Step | None], *, roles: RoleLookup | None = None
    ) -> list[str]:
        """Edges between two steps that share no data and no write paths.

        Such steps could run in parallel; an edge is only needed for an ordering their inputs,
        outputs and writes cannot express.
        """
        steps = self._steps(lookup, roles)
        found: list[str] = []
        for edge in self.edges:
            source, target = steps.get(edge.source), steps.get(edge.target)
            if source is None or target is None or {source.kind, target.kind} != {"task"}:
                continue
            if set(source.outputs) & set(target.inputs) or conflicts(source.writes, target.writes):
                continue
            found.append(
                f"{edge.source} --> {edge.target} serializes two steps that share no data and "
                "no write paths; drop the edge to run them in parallel"
            )
        return found

    def problems(
        self,
        lookup: Callable[[StepRef], Step | None],
        flows: Callable[[StepRef], "Workflow | None"] | None = None,
        *,
        check_inputs: bool = True,
        roles: RoleLookup | None = None,
    ) -> list[Problem]:
        """Every rule this workflow breaks, each with the node it concerns.

        Composition owns input resolution for workflows that use workflows, and for nested
        ones (`check_inputs=False`).
        """
        found: list[Problem] = []
        if not STEP_ID.fullmatch(self.id):
            found.append((None, f"id {self.id!r} must match [a-z][a-z0-9-]*"))
        if self.version < 1:
            found.append((None, "version must be 1 or more"))
        if self.status not in STATUSES:
            found.append((None, f"status must be one of {list(STATUSES)}"))
        if not self.description.strip():
            found.append((None, "description is required"))
        for name, param in self.params.items():
            if not ARTIFACT.fullmatch(name):
                found.append((None, f"param {name!r} must match [a-z][a-z0-9_]*"))
            if param.type == "bool" and param.default not in (None, "true", "false"):
                found.append((None, f"bool param {name!r} needs a true or false default"))
            found += [(None, message) for message in self._values_problems(name, param)]
        found += [(None, message) for message in self._interface_problems()]
        for key, node in self.nodes.items():
            found += [(key, message) for message in self._node_problems(node, lookup, flows, roles)]
        if check_inputs and not self.has_workflows():
            for key, names in self.missing_inputs(lookup, roles=roles).items():
                found.append((key, f"needs inputs {names} that no earlier node produces"))
        return found

    @staticmethod
    def _values_problems(name: str, param: WorkflowParam) -> list[str]:
        if not param.values:
            return []
        found: list[str] = []
        if param.type == "bool":
            found.append(f"bool param {name!r} cannot list values")
        found += [
            f"param {name!r} value {value!r} must match [a-z][a-z0-9-]*"
            for value in param.values
            if not ROLE_KEY.fullmatch(value)
        ]
        if len(param.values) != len(set(param.values)):
            found.append(f"param {name!r} repeats a value")
        if param.default is not None and param.default not in param.values:
            found.append(f"param {name!r} default {param.default!r} is not one of its values")
        return found

    def _interface_problems(self) -> list[str]:
        found: list[str] = []
        for name in ("inputs", "outputs"):
            values: tuple[str, ...] = getattr(self, name)
            found += [
                f"{name} entry {value!r} must match [a-z][a-z0-9_]*"
                for value in values
                if not ARTIFACT.fullmatch(value)
            ]
            if len(values) != len(set(values)):
                found.append(f"{name} repeats an entry")
        if overlap := sorted(set(self.inputs) & set(self.outputs)):
            found.append(f"{overlap} are both inputs and outputs")
        return found

    def _workflow_node_problems(
        self, node: WorkflowNode, flows: Callable[[StepRef], "Workflow | None"] | None
    ) -> list[str]:
        uses = node.uses
        if isinstance(uses, RoleRef):
            return ["a role node is drawn as a task only"]
        if uses.version is None:
            return [f"pin a workflow version: uses {WORKFLOW_PREFIX}{uses.id}@VERSION"]
        found: list[str] = []
        target = flows(uses) if flows is not None else None
        if flows is not None and target is None:
            return [f"uses unknown workflow {uses}"]
        if (
            node.resolve is not None
            or node.decider is not None
            or node.when
            or node.max_loops is not None
            or node.worker is not None
            or node.variant is not None
        ):
            found.append("a workflow node allows only uses, with and outputs")
        if target is not None and (unknown := sorted(set(node.with_) - set(target.params))):
            found.append(f"sets parameters {unknown} that {uses} does not declare")
        for name, value in node.with_.items():
            param = target.params.get(name) if target is not None else None
            if value.startswith(FORWARD):
                source = self.params.get(value.removeprefix(FORWARD))
                if source is None:
                    found.append(f"{value} is not a parameter of this workflow")
                elif param is not None and source.type != param.type:
                    found.append(
                        f"forwards {source.type} parameter {value.removeprefix(FORWARD)!r} "
                        f"into {param.type} parameter {name!r}"
                    )
            elif param is not None and param.type == "bool" and value not in ("true", "false"):
                found.append(f"parameter {name!r} must be true or false")
        if target is not None and (
            unknown := [name for name in node.outputs if name not in target.outputs]
        ):
            found += [f"renames output {name!r} that {uses} does not publish" for name in unknown]
        found += [
            f"output name {value!r} must match [a-z][a-z0-9_]*"
            for value in node.outputs.values()
            if not ARTIFACT.fullmatch(value)
        ]
        renamed = list(node.outputs.values())
        found += [
            f"renames two outputs to {value!r}"
            for value in dict.fromkeys(renamed)
            if renamed.count(value) > 1
        ]
        return found

    def _role_node_problems(
        self, node: WorkflowNode, uses: RoleRef, roles: RoleLookup | None
    ) -> list[str]:
        """A role node: drawn as a task, with a variant that resolves for every candidate."""
        found: list[str] = []
        if node.kind != "task":
            return [f"role:{uses} is for task nodes only, not {node.kind} nodes"]
        if node.worker is not None:
            found += node.worker.problems("worker")
        if node.variant is None:
            return [*found, f"role:{uses} needs a variant"]
        if node.variant_param() is None and not ROLE_KEY.fullmatch(node.variant):
            return [*found, f"variant {node.variant!r} must match [a-z][a-z0-9-]*"]
        candidates = candidate_variants(self, node)
        if isinstance(candidates, str):
            return [*found, candidates]
        if roles is None:
            return found
        for variant in candidates:
            step = roles(uses, variant)
            if isinstance(step, RoleMiss):
                found.append(step.reason())
                continue
            if step.kind != "task":
                found.append(f"is drawn as a task but {step.ref} is a {step.kind} step")
            if unknown := sorted(set(node.with_) - set(step.params)):
                found.append(f"sets parameters {unknown} that {step.ref} does not declare")
        return found

    def _node_problems(
        self,
        node: WorkflowNode,
        lookup: Callable[[StepRef], Step | None],
        flows: Callable[[StepRef], "Workflow | None"] | None = None,
        roles: RoleLookup | None = None,
    ) -> list[str]:
        if node.kind == "workflow":
            return self._workflow_node_problems(node, flows)
        found: list[str] = []
        if node.outputs:
            found.append("outputs is only for workflow nodes")
        uses = node.uses
        if isinstance(uses, RoleRef):
            found += self._role_node_problems(node, uses, roles)
            if node.kind != "task":
                return found
        else:
            if node.variant is not None:
                found.append("variant is only for role nodes")
            if uses.version is None:
                found.append(f"pin a step version: uses {uses.id}@VERSION")
                return found
            if node.worker is not None:
                found += node.worker.problems("worker")
            step = lookup(uses)
            if step is None:
                return [*found, f"uses unknown step {uses}"]
            if step.kind != node.kind:
                found.append(f"is drawn as a {node.kind} but {uses} is a {step.kind} step")
            if unknown := sorted(set(node.with_) - set(step.params)):
                found.append(f"sets parameters {unknown} that {uses} does not declare")
        labels = set(self.branches(node.key)) | set(self.loop_branches(node.key))
        if unknown := sorted(set(node.when) - labels):
            found.append(f"when describes branches {unknown} that the diagram does not have")
        loops = self.loop_branches(node.key)
        if node.max_loops is not None:
            if not loops:
                found.append("max_loops needs a branch that loops back")
            elif node.max_loops < 1:
                found.append("max_loops must be 1 or more")
        if loops and node.resolve is not None:
            found.append("a decision that loops back needs a person or an agent, not a rule")
        if node.decider is not None:
            if node.kind != "decision":
                found.append("only decision nodes say who decides (by)")
            elif node.decider not in ("person", "agent"):
                found.append("by must be person or agent")
            elif node.resolve is not None:
                found.append("a decision has either a resolve rule or by, not both")
        if node.resolve is None:
            return found
        if node.kind != "decision":
            return [*found, "only decision nodes can have a resolve rule"]
        branches = self.branches(node.key) | loops
        if missing := [b for b in node.resolve.branches() if b not in branches]:
            found.append(f"resolve names branches {missing}; the diagram has {sorted(branches)}")
        if node.resolve.param is not None:
            param = self.params.get(node.resolve.param)
            if param is None:
                found.append(f"resolve reads undeclared parameter {node.resolve.param!r}")
            elif param.type == "bool" and node.resolve.equals is not None:
                found.append(f"resolve compares bool parameter {node.resolve.param!r} to a value")
            elif param.type == "str" and node.resolve.equals is None:
                found.append(f"resolve must compare str parameter {node.resolve.param!r} with ==")
        return found

    def same_content(self, other: "Workflow") -> bool:
        return self == replace(other, version=self.version, status=self.status)

    def with_version(self, version: int, status: WorkflowStatus) -> "Workflow":
        return replace(self, version=version, status=status)

    def unresolved_decisions(self) -> tuple[str, ...]:
        """Decisions a person must settle at run time (allowed only with --hitl)."""
        return tuple(
            k
            for k, n in self.nodes.items()
            if n.kind == "decision" and not n.resolve and n.decider != "agent"
        )
