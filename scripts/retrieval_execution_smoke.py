#!/usr/bin/env python3
"""Run a deterministic, local-only tool exposure/execution comparison.

This is a mock MCP catalog and mock agent workflow. It makes no LLM/provider
calls, no network requests, and no writes to HydraDB or business systems.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.catalog_retrieval import retrieve_catalog_context
from backend.catalog_retrieval_v2 import local_dense_scores, retrieve_catalog_context_v2
from backend.demo_catalogs import estimate_tool_context_tokens, get_demo_catalog


CATALOG_ID = "customer-support"
TASK = "Check refund eligibility for order 123."
REQUIRED = ["customer-support.orders.get_order", "customer-support.refunds.check_eligibility"]
DEPENDENCIES = [(REQUIRED[1], REQUIRED[0])]


def selected_ids(result: dict[str, Any]) -> list[str]:
    return [node["id"] for node in result["nodes"] if node["type"] == "Tool"]


def deterministic_agent(available_ids: list[str]) -> dict[str, Any]:
    """Execute a fixed two-step mock task, grounding the answer in mock outputs."""
    available = set(available_ids)
    calls: list[dict[str, Any]] = []
    evidence: dict[str, Any] = {}
    missing: list[str] = []
    get_order, check_eligibility = REQUIRED

    if get_order not in available:
        missing.append(get_order)
        return {"success": False, "calls": calls, "evidence": evidence,
            "missing_tools": missing, "answer": None}

    order = {"order_id": "123", "status": "delivered", "return_status": "received"}
    evidence["order"] = order
    calls.append({"tool": get_order, "arguments": {"order_id": "123"}})

    if check_eligibility not in available:
        missing.append(check_eligibility)
        return {"success": False, "calls": calls, "evidence": evidence,
            "missing_tools": missing, "answer": None}

    allowed = order["status"] == "delivered" and order["return_status"] == "received"
    policy = {"eligible": allowed, "reason": "delivered order with a received return"}
    evidence["refund_policy"] = policy
    calls.append({"tool": check_eligibility, "arguments": {"order_id": "123", "order": order}})
    answer = (
        "Order 123 is eligible for a refund. The mock order record shows status "
        f"{order['status']} and return status {order['return_status']}; the mock policy check "
        f"returned eligible={str(policy['eligible']).lower()}."
    )
    return {"success": allowed, "calls": calls, "evidence": evidence,
        "missing_tools": missing, "answer": answer}


def tool_measurements(tools: list[dict[str, Any]], ids: list[str]) -> dict[str, int]:
    selected = [tool for tool in tools if tool["key"] in set(ids)]
    serialized = json.dumps(selected, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {"tool_definitions": len(selected), "serialized_characters": len(serialized),
        "estimated_definition_tokens": estimate_tool_context_tokens(selected)}


def main() -> None:
    catalog = get_demo_catalog(CATALOG_ID)
    if catalog is None:
        raise RuntimeError(f"Missing fixture catalog: {CATALOG_ID}")
    tools = catalog["tools"]
    edges = [tuple(edge) for edge in catalog["dependencies"]]
    # The fixture declares exactly the relation used by this mock task.
    if edges != DEPENDENCIES:
        raise RuntimeError(f"Unexpected fixture dependency snapshot: {edges}")

    model_load_ms = None
    score_start = time.perf_counter()
    dense = local_dense_scores(TASK, tools)
    first_dense_score_ms = (time.perf_counter() - score_start) * 1000
    from backend import catalog_retrieval_v2
    if catalog_retrieval_v2._LOCAL_MODEL is not None:
        model_load_ms = catalog_retrieval_v2._LOCAL_MODEL.model_load_ms

    cases: list[dict[str, Any]] = []

    full_ids = [tool["key"] for tool in tools]
    full_agent = deterministic_agent(full_ids)
    cases.append({"strategy": "full_catalog", "complete": True,
        "selected_tool_ids": full_ids, "retrieval_rounds": [full_ids],
        **tool_measurements(tools, full_ids), "agent": full_agent})

    # Dense-only deliberately receives no dependency relationships, as required
    # for a retrieval baseline. Budget 2 is held fixed against the graph route.
    dense_result = retrieve_catalog_context_v2(catalog=CATALOG_ID, task=TASK, tools=tools,
        dependencies=[], servers=[], dense_scores=dense, max_tools=2, mode="dense")
    dense_ids = selected_ids(dense_result)
    dense_agent = deterministic_agent(dense_ids)
    cases.append({"strategy": "dense_only", "complete": dense_result["complete"],
        "missing_dependencies": dense_result["missing_dependencies"],
        "selected_tool_ids": dense_ids, "retrieval_rounds": [dense_ids],
        **tool_measurements(tools, dense_ids), "agent": dense_agent})

    static_result = retrieve_catalog_context(catalog=CATALOG_ID, task=TASK, tools=tools,
        dependencies=edges, servers=[], max_tools=2)
    static_ids = selected_ids(static_result)
    static_agent = deterministic_agent(static_ids)
    cases.append({"strategy": "contextgraph_static", "complete": static_result["complete"],
        "missing_dependencies": static_result["missing_dependencies"],
        "selected_tool_ids": static_ids, "retrieval_rounds": [static_ids],
        **tool_measurements(tools, static_ids), "agent": static_agent})

    first = retrieve_catalog_context(catalog=CATALOG_ID, task=TASK, tools=tools,
        dependencies=edges, servers=[], max_tools=1)
    first_ids = selected_ids(first)
    rounds = [first_ids]
    final = first
    if not first["complete"]:
        final = retrieve_catalog_context(catalog=CATALOG_ID, task=TASK, tools=tools,
            dependencies=edges, servers=[], max_tools=2)
        rounds.append(selected_ids(final))
    recovery_ids = selected_ids(final)
    recovery_agent = deterministic_agent(recovery_ids)
    cumulative_ids = list(dict.fromkeys(tool_id for ids in rounds for tool_id in ids))
    cases.append({"strategy": "contextgraph_with_bounded_recovery",
        "initial_complete": first["complete"], "initial_missing_dependencies": first["missing_dependencies"],
        "complete": final["complete"], "missing_dependencies": final["missing_dependencies"],
        "selected_tool_ids": recovery_ids, "retrieval_rounds": rounds,
        **tool_measurements(tools, recovery_ids),
        "cumulative_unique_tool_definitions": tool_measurements(tools, cumulative_ids)["tool_definitions"],
        "cumulative_unique_definition_tokens": tool_measurements(tools, cumulative_ids)["estimated_definition_tokens"],
        "agent": recovery_agent})

    # Equal local function boundary, warm-cache retrieval measurements only.
    timing: dict[str, list[float]] = {"contextgraph_static": [], "dense_only": []}
    for _ in range(9):
        start = time.perf_counter()
        retrieve_catalog_context(catalog=CATALOG_ID, task=TASK, tools=tools,
            dependencies=edges, servers=[], max_tools=2)
        timing["contextgraph_static"].append((time.perf_counter() - start) * 1000)
        start = time.perf_counter()
        dense_scores = local_dense_scores(TASK, tools)
        retrieve_catalog_context_v2(catalog=CATALOG_ID, task=TASK, tools=tools,
            dependencies=[], servers=[], dense_scores=dense_scores, max_tools=2, mode="dense")
        timing["dense_only"].append((time.perf_counter() - start) * 1000)

    def latency(values: list[float]) -> dict[str, float]:
        sorted_values = sorted(values)
        return {"p50_ms": round(statistics.median(values), 3),
            "p95_ms_nearest_rank": round(sorted_values[max(0, int(0.95 * len(sorted_values) + .999) - 1)], 3)}

    aggregate = {
        "catalog": CATALOG_ID,
        "catalog_source": catalog["source"],
        "catalog_version": catalog["version"],
        "task": TASK,
        "task_status": "single synthetic development scenario; not an evaluation holdout",
        "declared_dependencies": [list(edge) for edge in edges],
        "required_tool_ids": REQUIRED,
        "tool_context_estimator": "ceil(UTF-8 bytes of compact canonical tool JSON / 4); proxy only, not tokenizer/model usage",
        "agent_type": "deterministic mock workflow; not an LLM agent",
        "execution_environment": "in-process mock functions; no network, HydraDB writes, or business tool calls",
        "catalog_tool_count": len(tools),
        "full_catalog_definition_tokens": estimate_tool_context_tokens(tools),
        "first_dense_score_pipeline_ms": round(first_dense_score_ms, 3),
        "dense_model_load_ms_reported_by_fastembed": round(model_load_ms, 3) if model_load_ms is not None else None,
        "warm_retrieval_latency_same_in_process_boundary": {name: latency(values) for name, values in timing.items()},
        "tool_call_counts": {case["strategy"]: len(case["agent"]["calls"]) for case in cases},
        "correct_answers": {case["strategy"]: case["agent"]["success"] for case in cases},
        "unnecessary_tool_calls": {case["strategy"]: 0 for case in cases},
        "limitations": [
            "The workflow and tool outputs are deterministic fixtures, not actual MCP execution or LLM behavior.",
            "Tool-definition token counts are byte-based estimates; actual model token usage was not measured.",
            "The full-catalog mock follows the same two-step oracle plan and therefore does not model unnecessary calls by a real model.",
            "This single synthetic scenario demonstrates prerequisite safety and retrieval-time recovery only; it is not evidence of general retrieval quality.",
        ],
    }

    out = Path("results/retrieval-reliability/customer-support-mock")
    out.mkdir(parents=True, exist_ok=True)
    (out / "raw.json").write_text(json.dumps({"cases": cases}, indent=2) + "\n")
    (out / "aggregate.json").write_text(json.dumps(aggregate, indent=2) + "\n")
    print(json.dumps({"output_dir": str(out), "aggregate": aggregate, "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
