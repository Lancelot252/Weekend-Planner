from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from ..graph.checkpoints import GraphRunLogger


@contextmanager
def node_span(logger: GraphRunLogger, graph_run_id: str, node_name: str, input_state: dict) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        logger.save_node(
            graph_run_id=graph_run_id,
            node_name=node_name,
            input_state=input_state,
            output_state={},
            status="success",
            elapsed_ms=elapsed_ms,
        )
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        logger.save_node(
            graph_run_id=graph_run_id,
            node_name=node_name,
            input_state=input_state,
            output_state={},
            status="failed",
            error=str(exc),
            elapsed_ms=elapsed_ms,
        )
        raise

