"""Panel node-graph snapshot for deep research. No LangGraph import."""

from __future__ import annotations

from collections.abc import Sequence

RESEARCH_GRAPH_NODES: tuple[str, ...] = (
    "search",
    "read",
    "analysts",
    "write",
    "critic",
    "finalize",
)


def research_graph_snapshot(
    stages: Sequence[str],
    *,
    current: str = "",
    status: str = "",
    detail: str = "",
) -> tuple[dict[str, str], ...]:
    """One pill per research node for the Report card."""
    done = {name for name in stages if name in RESEARCH_GRAPH_NODES}
    nodes: list[dict[str, str]] = []
    for name in RESEARCH_GRAPH_NODES:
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
