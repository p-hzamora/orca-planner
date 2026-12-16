"""Composition: build the instance tree of a workflow that uses workflows, validate it,
resolve each step input to its producer and expand the tree into one flat list of nodes.

Pure domain logic: no I/O, no YAML, no planning. Callers pass lookups for steps and workflows.
"""

from collections import deque
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum

from orca_planner.bounded_context.workflow.domain.entities.step import RoleRef, Step, StepRef
from orca_planner.bounded_context.workflow.domain.entities.workflow import (
    FORWARD,
    Problem,
    Workflow,
    WorkflowNode,
    representative_step,
)
from orca_planner.bounded_context.workflow.domain.services.roles import RoleLookup, RoleMiss
from orca_planner.exceptions.workflow_errors import InvalidStep

StepLookup = Callable[[StepRef], Step | None]
FlowLookup = Callable[[StepRef], Workflow | None]


@dataclass(frozen=True, slots=True)
class Binding:
    task: str  # flat ID of the producing task
    output: str  # the producer's own output name


@dataclass(frozen=True, slots=True)
class Instance:
    path: str  # "" for the top workflow
    workflow: Workflow
    using: WorkflowNode | None  # the node in the parent; None for the top
    steps: Mapping[str, Step]  # node key -> resolved step (step nodes only)
    children: Mapping[str, "Instance"]  # node key -> nested instance
    parent: str | None = None  # parent path; None for the top

    @property
    def ref(self) -> str:
        return f"{self.workflow.id}@{self.workflow.version}"

    def walk(self) -> Iterator["Instance"]:
        """This instance first, then each nested one depth first, in node order."""
        yield self
        for key in self.workflow.nodes:
            if key in self.children:
                yield from self.children[key].walk()

    def at(self, path: str) -> "Instance":
        """The instance at `path`, counted from this one (call it on the root)."""
        found = self
        for key in path.split(".") if path else ():
            found = found.children[key]
        return found

    def child_path(self, key: str) -> str:
        return f"{self.path}.{key}" if self.path else key


class Unbound(StrEnum):
    REQUEST = "request"
    OPEN = "open"
    MISSING = "missing"


type Resolution = Binding | Unbound


@dataclass(frozen=True, slots=True)
class Composition:
    tree: Instance
    problems: tuple[Problem, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class FlatNode:
    id: str  # flat ID: "build.spec"
    path: str  # instance path ("" = top)
    key: str  # key inside its workflow
    node: WorkflowNode  # kind is task, decision or approval
    step: Step | None  # None only when expanding structure for a drawing
    requires: tuple[str, ...]
    params: Mapping[str, str]  # the instance's resolved params
    branches: Mapping[str, tuple[str, ...]]  # label -> flat target IDs
    loops: Mapping[str, tuple[str, ...]]  # label -> flat target IDs
    bindings: Mapping[str, Binding] | None  # None unless the tree is composed, or for a gate


@dataclass(frozen=True, slots=True)
class Expansion:
    nodes: tuple[FlatNode, ...]  # tree order; a workflow node is replaced in place
    instances: Mapping[str, str]  # path -> "id@v" in tree pre-order; empty unless composed
    exports: Mapping[str, tuple[Binding, ...]] | None  # global-context names; None unless composed
    composed: bool

    def edges(self) -> tuple[tuple[str, str, str | None], ...]:
        """(source, target, label): requires edges, keeping branch labels, plus loop edges."""
        by_id = {n.id: n for n in self.nodes}
        found: dict[tuple[str, str, str | None], None] = {}
        for node in self.nodes:
            for source in node.requires:
                origin = by_id.get(source)
                labels: list[str | None] = (
                    [label for label, targets in origin.branches.items() if node.id in targets]
                    if origin is not None and origin.node.kind != "task"
                    else []
                )
                for label in labels or [None]:
                    found[(source, node.id, label)] = None
        for node in self.nodes:
            if node.node.kind == "task":
                continue
            for label, targets in node.loops.items():
                for target in targets:
                    found[(node.id, target, label)] = None
        return tuple(found)


def flat_id(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


# ---------------------------------------------------------------- the instance tree


def compose(
    workflow: Workflow, flows: FlowLookup, steps: StepLookup, *, roles: RoleLookup | None = None
) -> Composition:
    """build_tree, then check_tree: the one way to compose and validate a workflow."""
    tree, built = build_tree(workflow, flows, steps, roles=roles)
    return Composition(
        tree, tuple(dict.fromkeys([*built, *check_tree(tree, flows, steps, roles=roles)]))
    )


def build_tree(
    root: Workflow, flows: FlowLookup, steps: StepLookup, *, roles: RoleLookup | None = None
) -> tuple[Instance, list[Problem]]:
    """Builds as much of the tree as resolves. A cyclic workflow node is reported and left
    out; unknown or unpinned ones are left out and reported by the entity. A role node
    stands for its first resolvable candidate variant, which has the same interface as any
    other."""
    problems: list[Problem] = []
    reported: set[str] = set()

    def build(
        workflow: Workflow,
        path: str,
        using: WorkflowNode | None,
        parent: str | None,
        chain: tuple[Workflow, ...],
        top: str | None,
    ) -> Instance:
        found_steps: dict[str, Step] = {}
        children: dict[str, Instance] = {}
        for key, node in workflow.nodes.items():
            uses = node.uses
            if isinstance(uses, RoleRef):
                if (representative := representative_step(workflow, node, roles)) is not None:
                    found_steps[key] = representative
                continue
            if uses.version is None:
                continue
            if node.kind != "workflow":
                if step := steps(uses):
                    found_steps[key] = step
                continue
            target = flows(uses)
            if target is None:
                continue
            anchor = top if top is not None else key
            if any(target.id == w.id for w in chain):
                if anchor not in reported:
                    reported.add(anchor)
                    refs = [f"{w.id}@{w.version}" for w in chain]
                    problems.append((anchor, f"workflow cycle: {' -> '.join([*refs, str(uses)])}"))
                continue
            child_path = f"{path}.{key}" if path else key
            children[key] = build(target, child_path, node, path, (*chain, target), anchor)
        return Instance(path, workflow, using, found_steps, children, parent)

    return build(root, "", None, None, (root,), None), problems


def paths(tree: Instance) -> tuple[str, ...]:
    """Every nested path, parents before children, in node order: ('wrap', 'wrap.review')."""
    return tuple(i.path for i in tree.walk() if i.parent is not None)


def unresolved_decisions(tree: Instance) -> tuple[str, ...]:
    """Decision nodes with no resolve rule and no `by: agent`, at any depth, as full paths."""
    found: list[str] = []

    def visit(instance: Instance) -> None:
        for key, node in instance.workflow.nodes.items():
            if key in instance.children:
                visit(instance.children[key])
            elif node.kind == "decision" and not node.resolve and node.decider != "agent":
                found.append(instance.child_path(key))

    visit(tree)
    return tuple(found)


# ---------------------------------------------------------------- producers and inputs


def _outer_name(child: Instance, name: str) -> str:
    assert child.using is not None
    return child.using.outputs.get(name, name)


def _published(child: Instance, name: str) -> Binding | None:
    """The producer of the child's declared output `name`: the first one in node order."""
    for key in child.workflow.nodes:
        if (step := child.steps.get(key)) is not None and name in step.outputs:
            return Binding(flat_id(child.path, key), name)
        if (grand := child.children.get(key)) is not None:
            for inner in grand.workflow.outputs:
                if _outer_name(grand, inner) == name and (hit := _published(grand, inner)):
                    return hit
    return None


def _produces(instance: Instance, key: str, name: str) -> Binding | None:
    if (step := instance.steps.get(key)) is not None:
        return Binding(flat_id(instance.path, key), name) if name in step.outputs else None
    if (child := instance.children.get(key)) is not None:
        for inner in child.workflow.outputs:
            if _outer_name(child, inner) == name and (hit := _published(child, inner)):
                return hit
    return None


def _nearest_producer(instance: Instance, key: str, name: str) -> Binding | None:
    queue = deque(instance.workflow.predecessors(key))
    seen: set[str] = set()
    while queue:
        node = queue.popleft()
        if node in seen:
            continue
        seen.add(node)
        if (hit := _produces(instance, node, name)) is not None:
            return hit
        queue.extend(instance.workflow.predecessors(node))
    return None


def resolve_input(tree: Instance, path: str, key: str, name: str) -> Resolution:
    """The producer of input `name` of step node `key` in the instance at `path`.

    The nearest producer in the node's own context wins, then each enclosing context outward
    from the using node. A name the owning instance declares in `inputs` passes through every
    intermediate level; one it does not declare stays unresolved. `tree` is the root.
    """
    here = tree.at(path)
    declared = name in here.workflow.inputs
    origin = key
    while True:
        if (hit := _nearest_producer(here, origin, name)) is not None:
            return hit
        if name == "request":
            return Unbound.REQUEST
        if here.parent is None:
            return Unbound.OPEN if name in here.workflow.inputs else Unbound.MISSING
        if not declared or here.using is None:
            return Unbound.MISSING
        origin, here = here.using.key, tree.at(here.parent)


def _producers(instance: Instance) -> dict[str, list[tuple[str, Binding]]]:
    """Each name this instance's nodes produce in its own context, with the producing node."""
    found: dict[str, list[tuple[str, Binding]]] = {}
    for key in instance.workflow.nodes:
        if (step := instance.steps.get(key)) is not None:
            for name in step.outputs:
                found.setdefault(name, []).append((key, Binding(flat_id(instance.path, key), name)))
        elif (child := instance.children.get(key)) is not None:
            for inner in child.workflow.outputs:
                if (binding := _published(child, inner)) is not None:
                    found.setdefault(_outer_name(child, inner), []).append((key, binding))
    return found


# ---------------------------------------------------------------- validation


def check_tree(
    tree: Instance,
    flows: FlowLookup | None = None,
    steps: StepLookup | None = None,
    *,
    roles: RoleLookup | None = None,
) -> list[Problem]:
    """Tree-level problems. Node = the full dotted path of the node concerned.

    Rule 0 (the node-local problems of every nested workflow) needs the lookups; without
    them it is skipped.
    """
    found: list[Problem] = []
    for instance in tree.walk():
        if instance.parent is not None and flows is not None and steps is not None:
            found += _nested_problems(instance, flows, steps, roles)
        found += _output_problems(instance)
        found += _param_problems(instance)
    if tree.workflow.has_workflows():
        found += _input_problems(tree)
    return list(dict.fromkeys(found))


def _nested_problems(
    instance: Instance, flows: FlowLookup, steps: StepLookup, roles: RoleLookup | None
) -> list[Problem]:
    problems = instance.workflow.problems(steps, flows, check_inputs=False, roles=roles)
    return [
        (instance.path if key is None else instance.child_path(key), message)
        for key, message in problems
    ]


def _clash(instance: Instance, name: str, first: str, second: str) -> Problem:
    return (
        flat_id(instance.path, second),
        f"output {name!r} is produced by both {first!r} and {second!r}; "
        f"rename one with outputs: {{{name}: NEW}}",
    )


def _output_problems(instance: Instance) -> list[Problem]:
    found: list[Problem] = []
    kinds = instance.workflow.nodes
    producers = _producers(instance)
    for name, owners in producers.items():
        clashing = name in instance.workflow.outputs or any(
            kinds[key].kind == "workflow" for key, _ in owners
        )
        if not clashing:
            continue
        for later in range(1, len(owners)):
            for earlier in range(later):
                found.append(_clash(instance, name, owners[earlier][0], owners[later][0]))
    for name in instance.workflow.outputs:
        if name not in producers:
            found.append(
                (
                    instance.path or None,
                    f"workflow {instance.ref} declares output {name!r} that none of its "
                    "nodes produces",
                )
            )
    return found


def _param_problems(instance: Instance) -> list[Problem]:
    if instance.using is None:
        return []
    return [
        (instance.path, f"needs a value for parameter {name!r}")
        for name, param in instance.workflow.params.items()
        if param.default is None and name not in instance.using.with_
    ]


def _input_problems(tree: Instance) -> list[Problem]:
    found: list[Problem] = []
    for instance in tree.walk():
        for key in instance.workflow.nodes:
            step = instance.steps.get(key)
            if step is None:
                continue
            absent = [
                name
                for name in step.inputs
                if resolve_input(tree, instance.path, key, name) is Unbound.MISSING
            ]
            if not absent:
                continue
            reason = (
                "no earlier node produces" if not instance.path else "no enclosing context provides"
            )
            found.append((flat_id(instance.path, key), f"needs inputs {absent} that {reason}"))
    return found


# ---------------------------------------------------------------- flat expansion


def _successors(workflow: Workflow, key: str) -> tuple[str, ...]:
    loops = workflow.loops()
    return tuple(
        dict.fromkeys(
            e.target for e in workflow.edges if e.source == key and (key, e.target) not in loops
        )
    )


def _entries(instance: Instance, key: str) -> tuple[str, ...]:
    """The flat IDs a node stands for at its entry: itself, or the entries of its sub-workflow."""
    if (child := instance.children.get(key)) is not None:
        roots = [k for k in child.workflow.nodes if not child.workflow.predecessors(k)]
        return tuple(dict.fromkeys(i for k in roots for i in _entries(child, k)))
    if instance.workflow.nodes[key].kind == "workflow":
        return ()
    return (flat_id(instance.path, key),)


def _exits(instance: Instance, key: str) -> tuple[str, ...]:
    """The flat IDs a node stands for at its exit: itself, or the exits of its sub-workflow."""
    if (child := instance.children.get(key)) is not None:
        roots = [k for k in child.workflow.nodes if not _successors(child.workflow, k)]
        return tuple(dict.fromkeys(i for k in roots for i in _exits(child, k)))
    if instance.workflow.nodes[key].kind == "workflow":
        return ()
    return (flat_id(instance.path, key),)


def _requires(instance: Instance, key: str, outer: tuple[str, ...]) -> tuple[str, ...]:
    predecessors = instance.workflow.predecessors(key)
    if not predecessors:
        return outer
    return tuple(dict.fromkeys(i for p in predecessors for i in _exits(instance, p)))


def _targets(
    instance: Instance, labelled: Mapping[str, tuple[str, ...]]
) -> dict[str, tuple[str, ...]]:
    return {
        label: tuple(dict.fromkeys(i for t in targets for i in _entries(instance, t)))
        for label, targets in labelled.items()
    }


def _child_params(
    child: Instance, parent: Mapping[str, str], structure_only: bool
) -> dict[str, str]:
    if structure_only or child.using is None:
        return {}
    values = {k: p.default for k, p in child.workflow.params.items() if p.default is not None}
    for name, value in child.using.with_.items():
        if value.startswith(FORWARD):
            if (forwarded := parent.get(value.removeprefix(FORWARD))) is not None:
                values[name] = forwarded
        else:
            values[name] = value
    return values


def _exports(tree: Instance) -> dict[str, tuple[Binding, ...]]:
    found: dict[str, dict[Binding, None]] = {}
    for key in tree.workflow.nodes:
        if (step := tree.steps.get(key)) is not None:
            for name in step.outputs:
                found.setdefault(name, {})[Binding(key, name)] = None
        elif (child := tree.children.get(key)) is not None:
            for inner in child.workflow.outputs:
                if (binding := _published(child, inner)) is not None:
                    found.setdefault(_outer_name(child, inner), {})[binding] = None
    return {name: tuple(bindings) for name, bindings in found.items()}


def _bind_role(
    instance: Instance, key: str, node: WorkflowNode, params: Mapping[str, str], roles: RoleLookup
) -> Step:
    """The exact step a role node runs, for the instance's resolved params."""
    where = flat_id(instance.path, key)
    assert isinstance(node.uses, RoleRef)
    variant = node.variant
    if (name := node.variant_param()) is not None:
        variant = params.get(name)
        if variant is None:
            raise InvalidStep(
                f"Node {where!r}: parameter {name!r} has no value to choose a variant of "
                f"role {node.uses.role!r}.",
                {"role": node.uses.role, "node": where},
            )
    if variant is None:
        raise InvalidStep(
            f"Node {where!r}: role {node.uses.role!r} needs a variant.",
            {"role": node.uses.role, "node": where},
        )
    found = roles(node.uses, variant)
    if isinstance(found, RoleMiss):
        raise found.error(where)
    return found


def expand(
    tree: Instance, values: Mapping[str, str] | None = None, *, roles: RoleLookup | None = None
) -> Expansion:
    """Flatten the tree. `values` are the top workflow's resolved params; None means
    structure only (drawing), and then every `params` mapping is empty and a step that
    does not resolve leaves `step` as None. A role node binds the exact step its variant
    names from the instance's params."""
    composed = tree.workflow.has_workflows()
    structure_only = values is None
    nodes: list[FlatNode] = []
    instances: dict[str, str] = {}

    def walk(instance: Instance, outer: tuple[str, ...], params: Mapping[str, str]) -> None:
        if composed:
            instances[instance.path] = instance.ref
        for key, node in instance.workflow.nodes.items():
            requires = _requires(instance, key, outer)
            if node.kind == "workflow":
                if (child := instance.children.get(key)) is not None:
                    walk(child, requires, _child_params(child, params, structure_only))
                continue
            step = instance.steps.get(key)
            if node.late_bound and not structure_only and roles is not None:
                step = _bind_role(instance, key, node, params, roles)
            bindings: dict[str, Binding] | None = None
            if composed and node.kind == "task":
                bindings = {}
                for name in step.inputs if step is not None else ():
                    match resolve_input(tree, instance.path, key, name):
                        case Binding() as binding:
                            bindings[name] = binding
                        case _:
                            pass
            nodes.append(
                FlatNode(
                    id=flat_id(instance.path, key),
                    path=instance.path,
                    key=key,
                    node=node,
                    step=step,
                    requires=requires,
                    params=dict(params),
                    branches=_targets(instance, instance.workflow.branches(key)),
                    loops=_targets(instance, instance.workflow.loop_branches(key)),
                    bindings=bindings,
                )
            )

    walk(tree, (), dict(values) if values is not None else {})
    ids = [n.id for n in nodes]
    assert len(ids) == len(set(ids)), "flat node IDs must be unique"
    return Expansion(
        nodes=tuple(nodes),
        instances=instances,
        exports=_exports(tree) if composed else None,
        composed=composed,
    )
