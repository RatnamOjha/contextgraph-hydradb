#!/usr/bin/env python3
"""Run safe deterministic workflow comparisons against local catalog metadata.

The task plans and results are fixtures. This harness does not call an LLM,
GitHub, MCP tools, customer data, or write to HydraDB.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.catalog_retrieval import retrieve_catalog_context
from backend.catalog_retrieval_v2 import local_dense_scores, retrieve_catalog_context_v2
from backend.demo_catalogs import estimate_tool_context_tokens, get_demo_catalog

API = os.getenv("CONTEXTGRAPH_API", "http://127.0.0.1:8001").rstrip("/")
RESULTS = ROOT / "results/retrieval-reliability/workflow-comparison"

TASKS: list[dict[str, Any]] = [
    {"id": "github_history", "family": "repository history",
     "catalog": "github-readonly", "task": "Show recent commit activity for repository acme/app.",
     "calls": ["github-readonly.github.list_commits"],
     "expected_answer": "Latest fixture commit a1b2c3: Improve retry backoff."},
    {"id": "issue_investigation", "family": "issue investigation",
     "catalog": "github-readonly", "task": "Find GitHub issues about sign-in failures and summarize the most relevant issue.",
     "calls": ["github-readonly.github.search_issues", "github-readonly.github.issue_read"],
     "expected_answer": "Issue #42, Login loop after password reset, is open."},
    {"id": "pr_investigation", "family": "pull request investigation",
     "catalog": "github-readonly", "task": "What is the current status of pull request number 17?",
     "calls": ["github-readonly.github.pull_request_read"],
     "expected_answer": "Pull request #17 is open and not a draft."},
    {"id": "code_search", "family": "code search",
     "catalog": "github-readonly", "task": "Search the repository source for the retry backoff implementation.",
     "calls": ["github-readonly.github.search_code"],
     "expected_answer": "The retry_with_backoff implementation is in src/retry.py."},
    {"id": "file_inspection", "family": "file inspection",
     "catalog": "github-readonly", "task": "Open the README.md file from the project.",
     "calls": ["github-readonly.github.get_file_contents"],
     "expected_answer": "README fixture: retry backoff is documented in the reliability section."},
    {"id": "refund_eligibility", "family": "customer support and prerequisite recovery",
     "catalog": "customer-support", "task": "Check refund eligibility for order 123.",
     "calls": ["customer-support.orders.get_order", "customer-support.refunds.check_eligibility"],
     "expected_answer": "Order 123 is eligible for a refund. The fixture order is delivered, its return is received, and the policy check returned eligible=true.",
     "recovery_initial_budget": 1},
    {"id": "support_ticket", "family": "customer support ticket investigation",
     "catalog": "customer-support", "task": "Find the newest open support ticket for a customer.",
     "calls": ["customer-support.tickets.search_tickets", "customer-support.tickets.get_ticket"],
     "expected_answer": "Ticket T-5, Delivery status unclear, is open."},
    {"id": "ambiguous_login", "family": "ambiguous request",
     "catalog": "github-readonly", "task": "Anything about login?", "calls": [],
     "expected_answer": "Which repository, and are you asking about an issue, a pull request, or code?",
     "response_kind": "clarify"},
    {"id": "unsupported_booking", "family": "unsupported request",
     "catalog": "customer-support", "task": "Book a restaurant table for six tonight.", "calls": [],
     "expected_answer": "I can’t book a restaurant table with this customer-support catalog.",
     "response_kind": "unsupported"},
]


def _tool_ids(result: dict[str, Any]) -> list[str]:
    return [node["id"] for node in result.get("nodes", []) if node.get("type") == "Tool"]


def _compact_tokens(value: Any) -> int:
    serialized = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return estimate_tool_context_tokens([{"serialized": serialized}])


def _mock_execute(task: dict[str, Any], available: set[str]) -> dict[str, Any]:
    """Run allow-listed fixture functions in the task's declared sequence."""
    kind = task.get("response_kind")
    if kind == "clarify":
        return {"answer": task["expected_answer"], "calls": [], "results": [],
            "correct": True, "missing_tool_ids": []}
    if kind == "unsupported":
        return {"answer": task["expected_answer"], "calls": [], "results": [],
            "correct": True, "missing_tool_ids": []}

    calls: list[str] = []
    results: list[dict[str, Any]] = []
    state: dict[str, Any] = {}
    for tool_id in task["calls"]:
        if tool_id not in available:
            return {"answer": None, "calls": calls, "results": results,
                "correct": False, "missing_tool_ids": [tool_id]}
        calls.append(tool_id)
        if tool_id.endswith(".list_commits"):
            value = {"commits": [{"sha": "a1b2c3", "message": "Improve retry backoff"}]}
            state["commits"] = value["commits"]
        elif tool_id.endswith(".search_issues"):
            value = {"items": [{"number": 42, "owner": "acme", "repo": "app"}]}
            state["issue_ref"] = value["items"][0]
        elif tool_id.endswith(".issue_read"):
            value = {"number": 42, "title": "Login loop after password reset", "state": "open"}
            state["issue"] = value
        elif tool_id.endswith(".pull_request_read"):
            value = {"number": 17, "state": "open", "draft": False}
            state["pr"] = value
        elif tool_id.endswith(".search_code"):
            value = {"path": "src/retry.py", "symbol": "retry_with_backoff"}
            state["code_match"] = value
        elif tool_id.endswith(".get_file_contents"):
            value = {"path": "README.md", "text": "retry backoff is documented in the reliability section"}
            state["file"] = value
        elif tool_id.endswith(".orders.get_order"):
            value = {"order_id": "123", "status": "delivered", "return_status": "received"}
            state["order"] = value
        elif tool_id.endswith(".refunds.check_eligibility"):
            order = state.get("order", {})
            eligible = order.get("status") == "delivered" and order.get("return_status") == "received"
            value = {"eligible": eligible, "reason": "delivered order with a received return"}
            state["eligibility"] = value
        elif tool_id.endswith(".tickets.search_tickets"):
            value = {"items": [{"ticket_id": "T-5"}]}
            state["ticket_ref"] = value["items"][0]
        elif tool_id.endswith(".tickets.get_ticket"):
            value = {"ticket_id": "T-5", "title": "Delivery status unclear", "status": "open"}
            state["ticket"] = value
        else:
            raise RuntimeError(f"No safe mock implementation for {tool_id}")
        results.append({"tool": tool_id, "result": value})

    task_id = task["id"]
    if task_id == "github_history":
        commit = state["commits"][0]
        answer = f"Latest fixture commit {commit['sha']}: {commit['message']}."
    elif task_id == "issue_investigation":
        issue = state["issue"]
        answer = f"Issue #{issue['number']}, {issue['title']}, is {issue['state']}."
    elif task_id == "pr_investigation":
        pr = state["pr"]
        draft = "a draft" if pr["draft"] else "not a draft"
        answer = f"Pull request #{pr['number']} is {pr['state']} and {draft}."
    elif task_id == "code_search":
        match = state["code_match"]
        answer = f"The {match['symbol']} implementation is in {match['path']}."
    elif task_id == "file_inspection":
        answer = f"README fixture: {state['file']['text']}."
    elif task_id == "refund_eligibility":
        order, eligibility = state["order"], state["eligibility"]
        answer = (f"Order 123 is {'eligible' if eligibility['eligible'] else 'not eligible'} for a refund. "
            f"The fixture order is {order['status']}, its return is {order['return_status']}, "
            f"and the policy check returned eligible={str(eligibility['eligible']).lower()}.")
    elif task_id == "support_ticket":
        ticket = state["ticket"]
        answer = f"Ticket {ticket['ticket_id']}, {ticket['title']}, is {ticket['status']}."
    else:
        raise RuntimeError(f"No answer builder for task {task_id}")
    return {"answer": answer, "calls": calls, "results": results,
        "correct": answer == task["expected_answer"], "missing_tool_ids": []}


def main() -> None:
    with httpx.Client(base_url=API, timeout=30) as client:
        health = client.get("/api/health")
        health.raise_for_status()
        response = client.get("/api/tools")
        response.raise_for_status()
        github_tools = [row for row in response.json().get("tools", [])
            if row.get("catalog") == "github-readonly"]
    if len(github_tools) != 22:
        raise RuntimeError(f"Expected 22 registered GitHub tools, found {len(github_tools)}")
    business = get_demo_catalog("customer-support")
    if business is None:
        raise RuntimeError("Synthetic customer-support catalog is not available")
    catalogs = {
        "github-readonly": {"tools": github_tools, "dependencies": []},
        "customer-support": {"tools": business["tools"],
            "dependencies": [tuple(edge) for edge in business["dependencies"]]},
    }

    # Warm the local embedding model once; score latencies below exclude model
    # startup but include per-task query embeddings and ranking.
    dense_cache: dict[tuple[str, str], dict[str, float]] = {}
    for task in TASKS:
        entry = catalogs[task["catalog"]]
        dense_cache[(task["catalog"], task["id"])] = local_dense_scores(task["task"], entry["tools"])
    from backend import catalog_retrieval_v2
    model_load_ms = (catalog_retrieval_v2._LOCAL_MODEL.model_load_ms
        if catalog_retrieval_v2._LOCAL_MODEL is not None else None)

    raw: list[dict[str, Any]] = []
    strategy_latencies: dict[str, list[float]] = {
        "dense_only": [], "contextgraph_static": [], "contextgraph_with_recovery": []}

    for task in TASKS:
        definition = catalogs[task["catalog"]]
        tools = definition["tools"]
        deps = definition["dependencies"]
        by_id = {tool["key"]: tool for tool in tools}
        required = task["calls"]
        full_ids = list(by_id)
        full_agent = _mock_execute(task, set(full_ids))
        strategies: list[dict[str, Any]] = [{"strategy": "full_catalog", "tool_ids": full_ids,
            "rounds": [full_ids], "retrieval_complete": True,
            "agent": full_agent, "retrieval_ms": None}]

        for name in ("dense_only", "contextgraph_static"):
            start = time.perf_counter()
            if name == "dense_only":
                dense_scores = local_dense_scores(task["task"], tools)
                result = retrieve_catalog_context_v2(catalog=task["catalog"], task=task["task"],
                    tools=tools, dependencies=[], servers=[], dense_scores=dense_scores,
                    max_tools=2, mode="dense")
            else:
                result = retrieve_catalog_context(catalog=task["catalog"], task=task["task"],
                    tools=tools, dependencies=deps, servers=[], max_tools=2)
            elapsed = (time.perf_counter() - start) * 1000
            ids = _tool_ids(result)
            agent = _mock_execute(task, set(ids))
            strategies.append({"strategy": name, "tool_ids": ids, "rounds": [ids],
                "retrieval_complete": result["complete"],
                "missing_dependencies": result.get("missing_dependencies", []),
                "agent": agent, "retrieval_ms": round(elapsed, 3)})
            strategy_latencies[name].append(elapsed)

        initial_budget = int(task.get("recovery_initial_budget", 2))
        recovery_rounds: list[dict[str, Any]] = []
        budget = initial_budget
        recovered_result: dict[str, Any] | None = None
        total_retrieval_ms = 0.0
        while True:
            start = time.perf_counter()
            recovered_result = retrieve_catalog_context(catalog=task["catalog"], task=task["task"],
                tools=tools, dependencies=deps, servers=[], max_tools=budget)
            elapsed = (time.perf_counter() - start) * 1000
            total_retrieval_ms += elapsed
            ids = _tool_ids(recovered_result)
            agent = _mock_execute(task, set(ids))
            recovery_rounds.append({"budget": budget, "tool_ids": ids,
                "retrieval_complete": recovered_result["complete"],
                "missing_dependencies": recovered_result.get("missing_dependencies", []),
                "agent_missing_tool_ids": agent["missing_tool_ids"],
                "retrieval_ms": round(elapsed, 3)})
            if not agent["missing_tool_ids"]:
                break
            next_budget = min(len(tools), max(budget + 1, budget * 2))
            if next_budget == budget:
                break
            budget = next_budget
        final_ids = recovery_rounds[-1]["tool_ids"]
        recovery_agent = _mock_execute(task, set(final_ids))
        strategy_latencies["contextgraph_with_recovery"].append(total_retrieval_ms)
        strategies.append({"strategy": "contextgraph_with_recovery", "tool_ids": final_ids,
            "rounds": [row["tool_ids"] for row in recovery_rounds],
            "retrieval_complete": recovery_rounds[-1]["retrieval_complete"],
            "missing_dependencies": recovery_rounds[-1]["missing_dependencies"],
            "recovery_rounds": recovery_rounds,
            "retrieval_ms": round(total_retrieval_ms, 3), "agent": recovery_agent})

        for strategy in strategies:
            tool_defs = [by_id[tool_id] for tool_id in strategy["tool_ids"]]
            sent_defs_per_round = [
                estimate_tool_context_tokens([by_id[tool_id] for tool_id in round_ids])
                for round_ids in strategy["rounds"]
            ]
            result_context = strategy["agent"]["results"]
            strategy.update({
                "definition_count": len(tool_defs),
                "estimated_tool_definition_tokens": estimate_tool_context_tokens(tool_defs),
                "serialized_tool_definition_characters": len(json.dumps(tool_defs, sort_keys=True,
                    separators=(",", ":"), ensure_ascii=False)),
                "estimated_definition_tokens_per_round": sent_defs_per_round,
                "estimated_total_definition_tokens_sent": sum(sent_defs_per_round),
                "estimated_tool_result_context_tokens": _compact_tokens(result_context),
                "tool_calls": strategy["agent"]["calls"],
                "tool_call_count": len(strategy["agent"]["calls"]),
                "required_tools_retrieved": set(required) <= set(strategy["tool_ids"]),
                "final_answer_correct": strategy["agent"]["correct"],
                # The fixed task plan is an oracle; it never makes an unneeded call.
                "unnecessary_calls": 0,
            })
        dep_required = any(src in required and dst in required for src, dst in deps)
        recovery = strategies[-1]
        if recovery["recovery_rounds"]:
            recovery["successful_dependency_recovery"] = bool(dep_required and
                any(row["missing_dependencies"] for row in recovery["recovery_rounds"][:-1]) and
                recovery["required_tools_retrieved"] and recovery["final_answer_correct"])
        else:
            recovery["successful_dependency_recovery"] = False
        raw.append({"task_id": task["id"], "task_family": task["family"],
            "catalog": task["catalog"], "task": task["task"],
            "expected_tool_ids": required, "expected_final_answer": task["expected_answer"],
            "response_kind": task.get("response_kind", "execute"), "strategies": strategies})

    strategy_names = ["full_catalog", "dense_only", "contextgraph_static", "contextgraph_with_recovery"]

    def percentile(values: list[float], fraction: float) -> float | None:
        if not values:
            return None
        ordered = sorted(values)
        return round(ordered[max(0, int((len(ordered) * fraction + .999999)) - 1)], 3)

    aggregates = {}
    for name in strategy_names:
        rows = [next(item for item in case["strategies"] if item["strategy"] == name) for case in raw]
        supported = [(case, row) for case, row in zip(raw, rows) if case["expected_tool_ids"]]
        abstentions = [(case, row) for case, row in zip(raw, rows) if not case["expected_tool_ids"]]
        deps_rows = [row for case, row in zip(raw, rows)
            if case["task_id"] == "refund_eligibility"]
        aggregates[name] = {
            "correct_final_answers": sum(row["final_answer_correct"] for row in rows),
            "task_count": len(rows),
            "correct_final_answer_rate": sum(row["final_answer_correct"] for row in rows) / len(rows),
            "complete_required_tool_retrieval": sum(row["required_tools_retrieved"] for row in rows),
            "required_tool_retrieval_rate": sum(row["required_tools_retrieved"] for row in rows) / len(rows),
            "supported_task_count": len(supported),
            "supported_task_answer_rate": sum(row["final_answer_correct"] for _, row in supported) / max(1, len(supported)),
            "supported_task_required_tool_recall": sum(row["required_tools_retrieved"] for _, row in supported) / max(1, len(supported)),
            "correct_ambiguous_or_unsupported_responses": sum(row["final_answer_correct"] for _, row in abstentions),
            "ambiguous_or_unsupported_task_count": len(abstentions),
            "successful_dependency_recovery_count": sum(row.get("successful_dependency_recovery", False) for row in rows),
            "unnecessary_tool_calls": sum(row["unnecessary_calls"] for row in rows),
            "average_estimated_definition_tokens": round(statistics.mean(
                row["estimated_tool_definition_tokens"] for row in rows), 2),
            "average_estimated_total_definition_tokens_sent": round(statistics.mean(
                row["estimated_total_definition_tokens_sent"] for row in rows), 2),
            "total_estimated_tool_result_context_tokens": sum(row["estimated_tool_result_context_tokens"] for row in rows),
            "total_tool_calls": sum(row["tool_call_count"] for row in rows),
            "retrieval_latency_p50_ms": percentile([row["retrieval_ms"] for row in rows if row["retrieval_ms"] is not None], .50),
            "retrieval_latency_p95_ms_nearest_rank": percentile([row["retrieval_ms"] for row in rows if row["retrieval_ms"] is not None], .95),
            "refund_task_initial_complete": deps_rows[0]["recovery_rounds"][0]["retrieval_complete"] if deps_rows and name == "contextgraph_with_recovery" else None,
        }
    summary = {"api_base": API, "api_health": health.json(),
        "benchmark_status": "hand-authored deterministic development fixtures; not holdout; not an LLM benchmark",
        "mock_execution": True, "real_llm_calls": 0, "live_github_or_business_calls": 0,
        "github_tool_count": len(github_tools), "customer_support_tool_count": len(business["tools"]),
        "task_count": len(raw), "dense_model_load_ms": round(model_load_ms, 3) if model_load_ms is not None else None,
        "token_estimator": "ceil(UTF-8 bytes of compact canonical tool/result JSON / 4), a proxy rather than model tokenization",
        "latency_boundary": "in-process retrieval from one fetched catalog snapshot plus deterministic local fixture execution; excludes HTTP/HydraDB catalog fetch and UI rendering",
        "strategies": aggregates,
        "limitations": [
            "The mock task plans are provided as gold call sequences. The harness validates exposure, prerequisite handling, fixture outputs, and answer construction; it does not test an agent's tool choice.",
            "Unnecessary-call counts are zero by construction because the deterministic planner follows the gold plan; they say nothing about LLM call behavior.",
            "Definition and tool-result token counts are byte-based estimates, not actual model usage.",
            "A single support dependency is exercised; GitHub tools have no declared dependency edges in this catalog.",
            "The set is development-only and hand-authored; results cannot support generalization claims.",
        ]}
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "raw.json").write_text(json.dumps({"tasks": raw}, indent=2) + "\n")
    (RESULTS / "aggregate.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"output_dir": str(RESULTS), "task_count": len(raw),
        "strategies": aggregates, "dense_model_load_ms": summary["dense_model_load_ms"]}, indent=2))


if __name__ == "__main__":
    main()
