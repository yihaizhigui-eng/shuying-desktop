"""Assign real source frames only along semantically approved cue/scene connections."""
from collections import deque

from .contract import EditError


def legal_candidates(demand):
    role = demand.get("intentRole")
    if role not in ("primary", "context", "reaction"):
        raise EditError("镜头组没有明确的画面用途。")
    candidates = demand["candidates"]
    if any(c.get("role") not in ("primary", "context", "reaction") for c in candidates):
        raise EditError("镜头候选没有明确的角色。")
    return [candidate for candidate in candidates if candidate["role"] == role]


def feasible_allocation(demands, capacities, bounds=None):
    bounds = bounds or {}
    graph, source, sink = {}, ("source",), ("sink",)

    def edge(a, b, capacity):
        graph.setdefault(a, {})[b] = capacity
        graph.setdefault(b, {})[a] = 0

    minima, limits = {}, {}
    supply = [item["frames"] for item in demands]
    remaining = dict(capacities)
    for i, item in enumerate(demands):
        for candidate in legal_candidates(item):
            key = candidate["sceneId"]
            low, high = bounds.get((i, key), (0, min(item["frames"], capacities[key])))
            if not 0 <= low <= high <= min(item["frames"], capacities[key]):
                return None
            minima[i, key], limits[i, key] = low, high
            supply[i] -= low
            remaining[key] -= low
    if any(value < 0 for value in [*supply, *remaining.values()]):
        return None
    total = sum(supply)
    for i, item in enumerate(demands):
        node = ("cue", i)
        edge(source, node, supply[i])
        for candidate in legal_candidates(item):
            key = candidate["sceneId"]
            edge(node, ("scene", key), limits[i, key] - minima[i, key])
    for key, capacity in remaining.items():
        edge(("scene", key), sink, capacity)
    delivered = 0
    while delivered < total:
        parents, queue = {source: None}, deque([source])
        while queue and sink not in parents:
            node = queue.popleft()
            for following, capacity in graph.get(node, {}).items():
                if capacity > 0 and following not in parents:
                    parents[following] = node
                    queue.append(following)
        if sink not in parents:
            return None
        amount, node = total - delivered, sink
        while parents[node] is not None:
            previous = parents[node]
            amount = min(amount, graph[previous][node])
            node = previous
        node = sink
        while parents[node] is not None:
            previous = parents[node]
            graph[previous][node] -= amount
            graph[node][previous] += amount
            node = previous
        delivered += amount
    return [{candidate["sceneId"]: minima[i, candidate["sceneId"]] + graph[("scene", candidate["sceneId"])][("cue", i)]
             for candidate in legal_candidates(item) if minima[i, candidate["sceneId"]] + graph[("scene", candidate["sceneId"])][("cue", i)] > 0}
            for i, item in enumerate(demands)]


def _preferred_allocation(demands, capacities):
    remaining = dict(capacities)
    if feasible_allocation(demands, remaining) is None:
        return None
    result = []
    for index, demand in enumerate(demands):
        choice = None
        # Prefer holding a suitable shot through a phrase, while reserving scarce
        # evidence for later phrases that cannot use another subject or location.
        for candidate in legal_candidates(demand):
            key = candidate["sceneId"]
            if remaining[key] < demand["frames"]:
                continue
            after = {**remaining, key: remaining[key] - demand["frames"]}
            if feasible_allocation(demands[index + 1:], after) is not None:
                choice = {key: demand["frames"]}
                break
        if choice is None:
            # This is the same primary frame allocation, allowing a real cut when
            # one verified shot cannot cover the phrase; no new candidates are added.
            choice = feasible_allocation(demands[index:], remaining)[0]
        for key, frames in choice.items():
            remaining[key] -= frames
        result.append(choice)
    return result


def _order_conflict(demands, allocations, scenes):
    """Only the same explicitly named event shares a source-time cursor."""
    used, cursors = {}, {}
    for index, (demand, allocation) in enumerate(zip(demands, allocations)):
        event = demand.get("continuityId")
        for key in sorted(allocation, key=lambda k: (scenes[k]["sourceId"], scenes[k]["startFrame"])):
            scene = scenes[key]
            first = scene["startFrame"] + used.get(key, 0)
            last = first + allocation[key]
            used[key] = used.get(key, 0) + allocation[key]
            if "lockedSourceRange" in scene:
                first, last = scene["lockedSourceRange"]
            if event:
                previous = cursors.get((event, scene["sourceId"]))
                if previous and first < previous[0]:
                    return (previous[1], previous[2]), (index, key)
                cursors[event, scene["sourceId"]] = (last, index, key)
    return None


def target_frame_limits(source_frames):
    return ([(frames * 20 + 22) // 23 for frames in source_frames],
            [frames * 20 // 17 for frames in source_frames])


def _cut_conflict(demands, allocations, scenes):
    used = {}
    for index, (demand, allocation) in enumerate(zip(demands, allocations)):
        spans = []
        for key in sorted(allocation, key=lambda k: (scenes[k]["sourceId"], scenes[k]["startFrame"])):
            scene, frames = scenes[key], allocation[key]
            first = scene["startFrame"] + used.get(key, 0)
            parent = (scene["sourceId"], scene.get("parentEvidenceId", key))
            if spans and spans[-1][0] == parent and spans[-1][2] == first:
                spans[-1] = (parent, spans[-1][1], first + frames)
            else:
                spans.append((parent, first, first + frames))
            used[key] = used.get(key, 0) + frames
        lower, upper = target_frame_limits([last - first for _, first, last in spans])
        if not sum(lower) <= demand.get("targetFrames", demand["frames"]) <= sum(upper):
            return index
    return None


def feasible_ordered_allocation(demands, capacities, scenes):
    """Solve capacity and event precedence together over disjoint source atoms.

    Positive use of a later atom followed by an earlier atom in the same event
    conflicts regardless of the frame counts. At least one of those two edges
    must be absent. Branch on exactly that choice, retaining max-flow pruning
    and the existing shot preference rather than enumerating individual frames.
    """
    if any((d.get("targetFrames", d["frames"]) > 0 and not legal_candidates(d))
           or not 17 * d.get("targetFrames", d["frames"]) <= 20 * d["frames"] <= 23 * d.get("targetFrames", d["frames"]) for d in demands):
        return None
    pending, visited = [{}], set()
    while pending:
        bounds = pending.pop()
        signature = frozenset(bounds.items())
        if signature in visited:
            continue
        visited.add(signature)
        allocation = (feasible_allocation(demands, capacities, bounds) if bounds
                      else _preferred_allocation(demands, capacities))
        if allocation is None:
            continue
        conflict = _order_conflict(demands, allocation, scenes)
        if conflict is not None:
            previous, current = conflict
            for edge in (current, previous):
                if bounds.get(edge, (0, 0))[0] == 0:
                    pending.append({**bounds, edge: (0, 0)})
            continue
        cut = _cut_conflict(demands, allocation, scenes)
        if cut is None:
            return allocation
        # A real cut can be unrepresentable even when aggregate source time fits.
        # Partition the remaining integer assignments, not just candidate order.
        # Earlier allocations affect whether this group's source atoms touch.
        prefix, branches = dict(bounds), []
        for index in range(cut, -1, -1):
            for candidate in legal_candidates(demands[index]):
                key = candidate["sceneId"]
                edge, value = (index, key), allocation[index].get(key, 0)
                low, high = bounds.get(edge, (0, min(demands[index]["frames"], capacities[key])))
                if value < high:
                    branches.append({**prefix, edge: (value + 1, high)})
                if value > low:
                    branches.append({**prefix, edge: (low, value - 1)})
                prefix[edge] = (value, value)
        pending.extend(reversed(branches))
    return None


def allocate_semantic_frames(demands, capacities, *, scenes=None):
    result = (_preferred_allocation(demands, capacities) if scenes is None
              else feasible_ordered_allocation(demands, capacities, scenes))
    if result is None:
        raise EditError("与文案人物、动作相符的画面时长不足或连续事件顺序无法成立，未用无关镜头填满。")
    return result
