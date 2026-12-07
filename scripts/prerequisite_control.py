#!/usr/bin/env python3
"""Paired, disposable-catalog check of the documented Context7 prerequisite."""
from __future__ import annotations

import hashlib
import json
import math
import statistics
import sys
import time
from collections import Counter
import urllib.request
from pathlib import Path
from typing import Any

import tiktoken
from contextgraph import ContextGraph

ROOT = Path(__file__).resolve().parents[1]
SOURCE_CATALOG = "contextgraph-external-test"
FLAT_CATALOG = "contextgraph-prereq-flat-v6"
MAX_TOOLS = 5
REPEATS = 5
sys.path.insert(0, str(ROOT / "scripts"))
import retrieval_quality_benchmark as retrieval


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * p + .5)))
    return ordered[index]


def verify_dataset_and_edge(cg: ContextGraph, dataset_path: Path) -> tuple[dict[str, Any], str, list[Any]]:
    raw = dataset_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    dataset = json.loads(raw)
    source_tools = [tool for tool in cg.list_tools() if tool.catalog == SOURCE_CATALOG]
    by_id = {tool.id: tool for tool in source_tools}
    relation_src = f"{SOURCE_CATALOG}.context7.query-docs"
    relation_dst = f"{SOURCE_CATALOG}.context7.resolve-library-id"
    src = by_id.get(relation_src)
    if not src:
        raise RuntimeError("verified Context7 query-docs tool is absent")
    deps = [getattr(dep, "required_tool_id", str(dep)) for dep in src.dependencies or []]
    if deps.count(relation_dst) != 1:
        raise RuntimeError(f"expected exactly one verified prerequisite edge, observed {deps!r}")
    all_labels = {ident for case in dataset["tasks"] for ident in case["required_tools"]}
    if all_labels - set(by_id):
        raise RuntimeError("prerequisite evaluation references missing source catalog tools")
    return dataset, digest, source_tools


def ensure_edge_free_clone(cg: ContextGraph, source_tools: list[Any]) -> dict[str, Any]:
    existing = [tool for tool in cg.list_tools() if tool.catalog == FLAT_CATALOG]
    if existing:
        raise RuntimeError(f"disposable baseline catalog already exists: {FLAT_CATALOG}")
    definitions = [{"name": tool.name, "description": tool.description or "",
        "input_schema": tool.input_schema, "output_schema": tool.output_schema,
        "server": (tool.server or "").split(".")[-1], "prerequisites": []}
        for tool in source_tools]
    return cg.register_tools(FLAT_CATALOG, definitions)


def closure(roots: list[str], edges: list[tuple[str, str]], budget: int) -> tuple[list[str], list[str]]:
    selected = list(dict.fromkeys(roots[:budget]))
    adjacency: dict[str, list[str]] = {}
    for source, target in edges:
        adjacency.setdefault(source, []).append(target)
    missing: set[str] = set()
    pending = list(selected)
    visited: set[str] = set()
    while pending:
        node = pending.pop(0)
        if node in visited:
            continue
        visited.add(node)
        for target in sorted(set(adjacency.get(node, []))):
            if target not in selected:
                if len(selected) >= budget:
                    missing.add(target)
                else:
                    selected.append(target)
                    pending.append(target)
    return selected, sorted(missing)


def tokens(selected: list[str], by_id: dict[str, Any], tokenizer: Any) -> int:
    body = json.dumps([by_id[ident].model_dump(mode="json") for ident in sorted(set(selected))],
                      sort_keys=True, separators=(",", ":"))
    return len(tokenizer.encode(body))


def run(url: str = "http://127.0.0.1:8011") -> dict[str, Any]:
    path = ROOT / "evaluation/prerequisite-readiness.json"
    tokenizer = tiktoken.get_encoding("cl100k_base")
    from fastembed import TextEmbedding
    embedder = TextEmbedding(model_name=retrieval.MODEL)
    dense_model_load_started = time.perf_counter()
    with ContextGraph(url, timeout=90) as cg:
        dataset, digest, source_tools = verify_dataset_and_edge(cg, path)
        clone = ensure_edge_free_clone(cg, source_tools)
        source_by_id = {tool.id: tool for tool in source_tools}
        hydradb_edges = sorted({(tool.id, getattr(dep, "required_tool_id", str(dep)))
            for tool in source_tools for dep in (tool.dependencies or [])})
        flat_tools = [tool for tool in cg.list_tools() if tool.catalog == FLAT_CATALOG]
        flat_by_id = {tool.id: tool for tool in flat_tools}
        edge = (f"{SOURCE_CATALOG}.context7.query-docs", f"{SOURCE_CATALOG}.context7.resolve-library-id")
        docs = list(embedder.embed(["passage: " + retrieval.tool_text(tool) for tool in source_tools]))
        vectors = {tool.id: vector for tool, vector in zip(source_tools, docs)}
        _ = list(embedder.query_embed("query: warm up only"))
        dense_catalog_encoding_seconds = time.perf_counter() - dense_model_load_started
        per_task = []
        arms = ["bm25_flat", "bm25_hydradb_closure", "fastembed_dense_flat", "fastembed_dense_hydradb_closure",
                "hybrid_flat", "hybrid_adjacency_snapshot_closure", "hybrid_hydradb_closure",
                "graph_catalog", "edge_free_catalog"]
        latency: dict[str, list[float]] = {arm: [] for arm in arms}
        for case in dataset["tasks"]:
            task_rows = {}
            expected_source = set(case["required_tools"])
            bm_scores = retrieval.bm25_scores(case["task"], source_tools)
            bm_roots = retrieval.ranked(bm_scores, MAX_TOOLS)
            query_vector = list(embedder.query_embed("query: " + case["task"]))[0]
            dense_scores = {ident: float(query_vector @ vector) for ident, vector in vectors.items()}
            dense_roots = retrieval.ranked(dense_scores, MAX_TOOLS)
            hybrid_roots = retrieval.rank_fusion(bm_roots, dense_roots, MAX_TOOLS)
            roots_by_arm = {"bm25_flat": bm_roots, "fastembed_dense_flat": dense_roots,
                "hybrid_flat": hybrid_roots}
            selected_by_arm = {**roots_by_arm,
                "bm25_hydradb_closure": closure(bm_roots, hydradb_edges, MAX_TOOLS)[0],
                "fastembed_dense_hydradb_closure": closure(dense_roots, hydradb_edges, MAX_TOOLS)[0],
                "hybrid_hydradb_closure": closure(hybrid_roots, hydradb_edges, MAX_TOOLS)[0],
                "hybrid_adjacency_snapshot_closure": closure(hybrid_roots, [edge], MAX_TOOLS)[0]}
            missing_by_arm = {"bm25_hydradb_closure": closure(bm_roots, hydradb_edges, MAX_TOOLS)[1],
                "fastembed_dense_hydradb_closure": closure(dense_roots, hydradb_edges, MAX_TOOLS)[1],
                "hybrid_hydradb_closure": closure(hybrid_roots, hydradb_edges, MAX_TOOLS)[1],
                "hybrid_adjacency_snapshot_closure": closure(hybrid_roots, [edge], MAX_TOOLS)[1]}
            for arm in ("bm25_flat", "bm25_hydradb_closure", "fastembed_dense_flat",
                        "fastembed_dense_hydradb_closure", "hybrid_flat", "hybrid_adjacency_snapshot_closure",
                        "hybrid_hydradb_closure"):
                samples = []
                for _ in range(REPEATS):
                    started = time.perf_counter()
                    bm = retrieval.ranked(retrieval.bm25_scores(case["task"], source_tools), MAX_TOOLS)
                    if arm == "bm25_flat":
                        _ = bm
                    elif arm == "bm25_hydradb_closure":
                        _ = closure(bm, hydradb_edges, MAX_TOOLS)
                    else:
                        qv = list(embedder.query_embed("query: " + case["task"]))[0]
                        dr = retrieval.ranked({ident: float(qv @ vector) for ident, vector in vectors.items()}, MAX_TOOLS)
                        if arm == "fastembed_dense_flat":
                            _ = dr
                        elif arm == "fastembed_dense_hydradb_closure":
                            _ = closure(dr, hydradb_edges, MAX_TOOLS)
                        elif arm == "hybrid_flat":
                            _ = retrieval.rank_fusion(bm, dr, MAX_TOOLS)
                        else:
                            hybrid = retrieval.rank_fusion(bm, dr, MAX_TOOLS)
                            edge_snapshot = [edge] if arm == "hybrid_adjacency_snapshot_closure" else hydradb_edges
                            _ = closure(hybrid, edge_snapshot, MAX_TOOLS)
                    samples.append((time.perf_counter() - started) * 1000)
                latency[arm].extend(samples)
                selected = selected_by_arm[arm]
                expected = {ident.replace(SOURCE_CATALOG + ".", SOURCE_CATALOG + ".") for ident in expected_source}
                safety_needed = f"{SOURCE_CATALOG}.context7.query-docs" in expected_source
                has_resolver = f"{SOURCE_CATALOG}.context7.resolve-library-id" in selected
                task_rows[arm] = {"selected_tool_ids": sorted(set(selected)),
                    "complete_expected_set": expected <= set(selected),
                    "dependency_safe": (not safety_needed or has_resolver),
                    "dependency_missing": ([edge[1]] if safety_needed and not has_resolver else []),
                    "context_tokens_cl100k": tokens(selected, source_by_id, tokenizer),
                    "retrieval_latency_ms": samples,
                    "missing_dependencies": missing_by_arm.get(arm, [])}
            for label, catalog, by_id in (("graph_catalog", SOURCE_CATALOG, source_by_id),
                                          ("edge_free_catalog", FLAT_CATALOG, flat_by_id)):
                outputs = []
                times = []
                for _ in range(REPEATS):
                    started = time.perf_counter()
                    result = cg.retrieve(case["task"], catalog=catalog, max_tools=MAX_TOOLS)
                    times.append((time.perf_counter() - started) * 1000)
                    outputs.append(result)
                latency[label].extend(times)
                result = outputs[-1]
                selected = [tool.id for tool in result.tools]
                expected = {ident.replace(SOURCE_CATALOG + ".", catalog + ".") for ident in case["required_tools"]}
                selected_set = set(selected)
                missing_expected = sorted(expected - selected_set)
                relationship_edges = [(f"{catalog}.context7.query-docs", f"{catalog}.context7.resolve-library-id")] if label == "graph_catalog" else []
                roots = [ident for ident in selected if not any(str(reason).startswith("Required prerequisite")
                    for reason in result.selection_reasons.get(ident, []))]
                adj_selected, adj_missing = closure(roots, relationship_edges, MAX_TOOLS)
                dependency_required = bool(case.get("required_tools") and
                    f"{SOURCE_CATALOG}.context7.query-docs" in case["required_tools"])
                has_prereq = (f"{catalog}.context7.resolve-library-id" in selected_set)
                task_rows[label] = {
                    "catalog": catalog, "selected_tool_ids": sorted(selected_set),
                    "selection_reasons": result.selection_reasons,
                    "complete_expected_set": not missing_expected,
                    "missing_expected_ids": missing_expected,
                    "dependency_safe": (not dependency_required or has_prereq),
                    "dependency_missing": ([f"{catalog}.context7.resolve-library-id"] if dependency_required and not has_prereq else []),
                    "context_tokens_cl100k": tokens(selected, by_id, tokenizer),
                    "retrieval_latency_ms": times,
                    "api_complete": result.complete,
                    "adjacency_snapshot_selected": sorted(adj_selected),
                    "adjacency_snapshot_matches_api": set(adj_selected) == selected_set,
                    "adjacency_missing": adj_missing,
                }
            task_rows["deltas"] = {
                "graph_minus_edge_free_context_tokens": task_rows["graph_catalog"]["context_tokens_cl100k"] - task_rows["edge_free_catalog"]["context_tokens_cl100k"],
                "graph_dependency_safe_gain": task_rows["graph_catalog"]["dependency_safe"] and not task_rows["edge_free_catalog"]["dependency_safe"],
                "unrelated_tool_selection_changed": (
                    case["split"] == "negative_control" and
                    {ident.split(".", 2)[-1] for ident in task_rows["graph_catalog"]["selected_tool_ids"]} !=
                    {ident.split(".", 2)[-1] for ident in task_rows["edge_free_catalog"]["selected_tool_ids"]}),
            }
            per_task.append({**case, "strategies": task_rows})

    summary: dict[str, Any] = {}
    for label in latency:
        rows = [row["strategies"][label] for row in per_task]
        summary[label] = {
            "tasks": len(rows), "dependency_tasks": sum(case["split"] != "negative_control" for case in dataset["tasks"]),
            "expected_complete_rate_dependency_and_control": statistics.mean(row["complete_expected_set"] for row in rows),
            "dependency_safety_rate_on_prerequisite_tasks": statistics.mean(
                row["dependency_safe"] for row, case in zip(rows, dataset["tasks"])
                if case["split"] != "negative_control"),
            "mean_context_tokens": statistics.mean(row["context_tokens_cl100k"] for row in rows),
            "retrieval_latency_p50_ms": percentile(latency[label], .5),
            "retrieval_latency_p95_ms": percentile(latency[label], .95),
        }
    graph_rows = [row["strategies"]["graph_catalog"] for row in per_task]
    flat_rows = [row["strategies"]["edge_free_catalog"] for row in per_task]
    dependency_rows = [row for row in per_task if row["split"] != "negative_control"]
    summary["paired_effect"] = {
        "dependency_cases": len(dependency_rows),
        "graph_dependency_safe_cases": sum(row["strategies"]["graph_catalog"]["dependency_safe"] for row in dependency_rows),
        "edge_free_dependency_safe_cases": sum(row["strategies"]["edge_free_catalog"]["dependency_safe"] for row in dependency_rows),
        "prerequisite_added_by_graph_cases": sum(
            any(str(reason).startswith("Required prerequisite") for reasons in row["strategies"]["graph_catalog"]["selection_reasons"].values() for reason in reasons)
            for row in dependency_rows),
        "mean_dependency_context_delta_tokens": statistics.mean(row["strategies"]["deltas"]["graph_minus_edge_free_context_tokens"] for row in dependency_rows),
        "negative_control_graph_equals_edge_free": (
            {ident.split(".", 2)[-1] for ident in graph_rows[-1]["selected_tool_ids"]} ==
            {ident.split(".", 2)[-1] for ident in flat_rows[-1]["selected_tool_ids"]}
            if per_task[-1]["split"] == "negative_control" else None),
        "all_graph_routes_match_adjacency_snapshot": all(row["adjacency_snapshot_matches_api"] for row in graph_rows),
        "all_unrelated_graph_routes_match_adjacency_snapshot": all(row["adjacency_snapshot_matches_api"] for row in flat_rows),
    }
    return {
        "experiment": "paired verified Context7 prerequisite control",
        "dataset_sha256": digest, "source_catalog": SOURCE_CATALOG,
        "edge_free_catalog": FLAT_CATALOG, "edge_free_catalog_version": clone.get("catalog_version"),
        "graph_catalog_version": "7c8a923c0a771b7e", "verified_edge": [*edge, "DEPENDS_ON"],
        "hydradb_edge_snapshot": [list(pair) for pair in hydradb_edges],
        "budget": MAX_TOOLS, "repeats_per_task": REPEATS,
        "dense_model": retrieval.MODEL,
        "dense_model_load_and_catalog_encoding_seconds": dense_catalog_encoding_seconds,
        "fusion": f"Reciprocal rank fusion, equal weight, k={retrieval.RRF_K}.",
        "edge_isolated_by_catalog_clone": True,
        "tools_executed": False, "real_agent": False,
        "summary": summary, "per_task": per_task,
        "limitations": ["Assistant-authored task prompts and expected sets, not independently user-reviewed.",
            "One documented edge and one server only; this cannot establish general graph benefit.",
            "Adjacency expansion consumes relationship data read from HydraDB tool metadata and reproduces the app's result; it compares output behavior, not a lower-level graph query engine against a vectorized adjacency implementation.",
            "No business tools or model APIs were called; retrieval outcomes are not task completion."],
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8011")
    parser.add_argument("--output", default="results/prerequisite-readiness")
    args = parser.parse_args()
    data = run(args.url)
    output = ROOT / args.output
    output.mkdir(parents=True, exist_ok=True)
    (output / "per_task.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    (output / "aggregate.json").write_text(json.dumps({key: value for key, value in data.items() if key != "per_task"}, indent=2, sort_keys=True) + "\n")
    print(json.dumps(data["summary"], indent=2, sort_keys=True))
