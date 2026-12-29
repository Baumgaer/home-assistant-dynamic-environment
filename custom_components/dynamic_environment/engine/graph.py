"""Area graph: adjacency, barrier-aware reachability, island warnings.

Areas are nodes; edges are passages that connect two or more areas
(``between``), optionally watched by a door sensor. A watched barrier is
*passable* while its sensor reports open — the caller maps HA states to
booleans and feeds them in as ``barrier_states``. A passage nobody
watches (D-2026-171) is always passable: what no sensor measures must
not lock the graph — the vacuum drives through it, and rooms on both
sides of it count as audible neighbors.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class GraphEdge:
    """A passage between at least two areas, optionally sensor-watched."""

    sensor: str | None
    between: tuple[str, ...]


@dataclass(slots=True)
class Graph:
    """Adjacency over named areas."""

    areas: tuple[str, ...]
    edges: tuple[GraphEdge, ...] = ()
    #: sensor entity id → passable right now
    barrier_states: dict[str, bool] = field(default_factory=dict)

    def neighbors(self, area: str, *, ignore_barriers: bool = False) -> set[str]:
        """Areas directly connected to *area*."""
        result: set[str] = set()
        for edge in self.edges:
            if area not in edge.between:
                continue
            if not ignore_barriers and not self.is_passable(edge):
                continue
            result.update(a for a in edge.between if a != area)
        return result

    def is_passable(self, edge: GraphEdge) -> bool:
        """True unless the barrier sensor explicitly reports blocked.

        A passage without a sensor is always passable (D-2026-171), and
        unknown sensors count as passable too: a missing state must not
        lock the whole graph (fail-open, see decisions D-2026-03).
        """
        if edge.sensor is None:
            return True
        return self.barrier_states.get(edge.sensor, True)

    def reachable(self, start: str, *, ignore_barriers: bool = False) -> set[str]:
        """All areas reachable from *start* (BFS, includes *start*)."""
        seen = {start}
        queue = deque([start])
        while queue:
            for nxt in self.neighbors(queue.popleft(), ignore_barriers=ignore_barriers):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return seen

    def path_length(self, start: str, target: str) -> int | None:
        """Shortest passable path length in hops, or None if blocked."""
        if start == target:
            return 0
        seen = {start}
        queue: deque[tuple[str, int]] = deque([(start, 0)])
        while queue:
            area, dist = queue.popleft()
            for nxt in self.neighbors(area):
                if nxt == target:
                    return dist + 1
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append((nxt, dist + 1))
        return None

    def components(self) -> list[set[str]]:
        """Connected components ignoring barriers (for island warnings)."""
        remaining = set(self.areas)
        result: list[set[str]] = []
        while remaining:
            component = self.reachable(next(iter(remaining)), ignore_barriers=True)
            component &= remaining
            remaining -= component
            result.append(component)
        return result

    def islands(self) -> set[str]:
        """Areas with no edge at all (config warning, plan §10 step 6)."""
        connected = {area for edge in self.edges for area in edge.between}
        return set(self.areas) - connected
