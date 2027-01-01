"""Panel node-graph snapshot for trip briefings."""

from __future__ import annotations

from collections.abc import Sequence

TRAVEL_GRAPH_NODES: tuple[str, ...] = (
    "guard",
    "supervisor",
    "weather",
    "flights",
    "hotels",
    "budget",
    "itinerary",
    "approve",
    "finalize",
)


def travel_graph_snapshot(
    stages: Sequence[str],
    *,
    current: str = "",
    status: str = "",
    detail: str = "",
) -> tuple[dict[str, str], ...]:
    """One pill per travel node for the Report card."""
    done = {name for name in stages if name in TRAVEL_GRAPH_NODES}
    nodes: list[dict[str, str]] = []
    for name in TRAVEL_GRAPH_NODES:
        if name == current:
            node_status = status or "running"
            node_detail = detail[:160]
        elif name in done:
            node_status = "ok"
            node_detail = ""
        else:
            node_status = "pending"
            node_detail = ""
        nodes.append({"name": name, "status": node_status, "detail": node_detail})
    return tuple(nodes)
