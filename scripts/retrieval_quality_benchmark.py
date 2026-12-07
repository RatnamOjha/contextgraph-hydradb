#!/usr/bin/env python3
"""Evaluate frozen external MCP retrieval sets against a local ContextGraph API.

No tool execution or model API calls occur. The optional dense arm uses local
FastEmbed embeddings only. Retrieval output is a tool-set measure, not task success.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import tiktoken
from contextgraph import ContextGraph
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.catalog_retrieval import _tokens as contextgraph_tokens

ROOT = Path(__file__).resolve().parents[1]
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RRF_K = 60


def tokens(text: str) -> list[str]:
    import re
    return re.findall(r"[a-z0-9]+", text.lower())


def tool_text(tool: Any) -> str:
    return f"{tool.name} {tool.id} {tool.description} {json.dumps(tool.input_schema or {}, sort_keys=True)}"


def bm25_scores(query: str, tools: list[Any]) -> dict[str, float]:
    corpus = [tokens(tool_text(tool)) for tool in tools]
    terms = set(tokens(query))
    n = len(corpus)
    df = Counter(term for doc in corpus for term in set(doc))
    avgdl = sum(map(len, corpus)) / max(n, 1)
    scores: dict[str, float] = {}
    for tool, doc in zip(tools, corpus):
        counts = Counter(doc)
        score = 0.0
        for term in terms:
            tf = counts[term]
            if tf:
                idf = math.log(1 + (n - df[term] + .5) / (df[term] + .5))
                score += idf * tf * 2.2 / (tf + 1.2 * (.25 + .75 * len(doc) / max(avgdl, 1)))
        scores[tool.id] = score
    return scores


def ranked(scores: dict[str, float], budget: int) -> list[str]:
    return [ident for ident, score in sorted(scores.items(), key=lambda row: (-row[1], row[0]))
            if score > 0][:budget]


def rank_fusion(first: list[str], second: list[str], budget: int) -> list[str]:
    fused: dict[str, float] = {}
    for order in (first, second):
        for position, ident in enumerate(order, 1):
            fused[ident] = fused.get(ident, 0.0) + 1.0 / (RRF_K + position)
    return [ident for ident, _ in sorted(fused.items(), key=lambda row: (-row[1], row[0]))[:budget]]


def closure(roots: list[str], edge_list: list[tuple[str, str]], budget: int) -> tuple[list[str], list[str]]:
    selected = list(dict.fromkeys(roots[:budget]))
    pending = list(selected)
    missing: set[str] = set()
    adjacency: dict[str, list[str]] = {}
    for source, target in edge_list:
        adjacency.setdefault(source, []).append(target)
    visited: set[str] = set()
    while pending:
        current = pending.pop(0)
        if current in visited:
            continue
        visited.add(current)
        for target in sorted(set(adjacency.get(current, []))):
            if target not in selected:
                if len(selected) >= budget:
                    missing.add(target)
                else:
                    selected.append(target)
                    pending.append(target)
    return selected, sorted(missing)


def metrics(selected: list[str], expected: set[str], tools_by_id: dict[str, Any],
            tokenizer: Any, missing: list[str] | None = None, initial: list[str] | None = None) -> dict[str, Any]:
    chosen = set(selected)
    tp = len(chosen & expected)
    precision = tp / len(chosen) if chosen else (1.0 if not expected else 0.0)
    recall = tp / len(expected) if expected else None
    f1 = (2 * precision * recall / (precision + recall)) if recall is not None and precision + recall else (0.0 if expected else None)
    serialized = json.dumps([tools_by_id[x].model_dump(mode="json") for x in sorted(chosen)],
                            sort_keys=True, separators=(",", ":"))
    return {
        "selected_tool_ids": sorted(chosen), "required_tool_recall": recall, "precision": precision if expected else None,
        "f1": f1, "complete_task_set": expected.issubset(chosen), "irrelevant_tools": len(chosen - expected),
        "unsupported_task_tools": len(chosen) if not expected else 0, "tool_count": len(chosen),
        "context_tokens_cl100k": len(tokenizer.encode(serialized)),
        "initial_candidate_count": len(set(initial if initial is not None else selected)),
        "dependency_added_count": len(chosen - set(initial if initial is not None else selected)),
        "missing_dependencies": sorted(set(missing or [])),
        "dependency_complete": not missing if missing is not None else None,
        "supported_task": bool(expected),
    }


def pctl(values: list[float], p: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    pos = (len(values) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def contextgraph_lexical_confidence(query: str, tools: list[Any]) -> tuple[float, float]:
    query_terms = contextgraph_tokens(query)
    docs = {tool.id: contextgraph_tokens(f"{tool.name} {tool.id} {tool.description or ''}") for tool in tools}
    df = {term: sum(term in words for words in docs.values()) for term in query_terms}
    idf = {term: math.log((len(docs) + 1) / (df[term] + 1)) + 1 for term in query_terms}
    scores = []
    for tool in tools:
        name_terms = contextgraph_tokens(f"{tool.name} {tool.id}")
        description_terms = contextgraph_tokens(tool.description or "")
        score = 2 * sum(idf[t] for t in query_terms & name_terms) + .75 * sum(
            idf[t] for t in query_terms & description_terms)
        if score:
            scores.append(score)
    scores.sort(reverse=True)
    top = scores[0] if scores else 0.0
    return top, top - (scores[1] if len(scores) > 1 else 0.0)


def contextgraph_threshold_selection(query: str, tools: list[Any], budget: int, factor: float) -> list[str]:
    """Offline threshold sweep mirroring the current static lexical formula."""
    query_terms = contextgraph_tokens(query)
    searchable = {tool.id: contextgraph_tokens(f"{tool.name} {tool.description or ''}") for tool in tools}
    df = {term: sum(term in words for words in searchable.values()) for term in query_terms}
    idf = {term: math.log((len(searchable) + 1) / (df[term] + 1)) + 1 for term in query_terms}
    scores = {}
    for tool in tools:
        name_terms = contextgraph_tokens(f"{tool.name} {tool.id}")
        description_terms = contextgraph_tokens(tool.description or "")
        score = 2 * sum(idf[t] for t in query_terms & name_terms) + .75 * sum(
            idf[t] for t in query_terms & description_terms)
        if score > 0:
            scores[tool.id] = score
    if not scores:
        return []
    cutoff = max(1.0, max(scores.values()) * factor)
    return [ident for ident, _ in sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))
            if scores[ident] >= cutoff][:budget]


def threshold_sweep(dev_cases: list[dict[str, Any]], hold_cases: list[dict[str, Any]],
                    tools: list[Any], budget: int) -> dict[str, Any]:
    factors = [.4, .5, .65, .8, 1.0]
    def score_split(cases: list[dict[str, Any]], factor: float) -> dict[str, Any]:
        rows = []
        for case in cases:
            expected = set(case["required_tools"]) | set(case.get("prerequisite_ids", []))
            chosen = set(contextgraph_threshold_selection(case["task"], tools, budget, factor))
            tp = len(expected & chosen)
            precision = tp / len(chosen) if chosen else (1.0 if not expected else 0.0)
            recall = tp / len(expected) if expected else None
            f1 = 2 * precision * recall / (precision + recall) if recall is not None and precision + recall else (0.0 if expected else None)
            rows.append({"id": case["id"], "supported": bool(expected), "selected_ids": sorted(chosen),
                "required_tool_recall": recall, "precision": precision if expected else None,
                "f1": f1, "complete_set": expected <= chosen, "selected_count": len(chosen)})
        supported = [row for row in rows if row["supported"]]
        unsupported = [row for row in rows if not row["supported"]]
        return {"required_tool_recall": statistics.mean(row["required_tool_recall"] for row in supported),
            "precision": statistics.mean(row["precision"] for row in supported),
            "f1": statistics.mean(row["f1"] for row in supported),
            "complete_set_coverage": statistics.mean(row["complete_set"] for row in supported),
            "mean_selected_tools": statistics.mean(row["selected_count"] for row in rows),
            "unsupported_any_tool_rate": statistics.mean(row["selected_count"] > 0 for row in unsupported) if unsupported else None,
            "rows": rows}
    development = {str(factor): score_split(dev_cases, factor) for factor in factors}
    # Fixed selection criterion: development supported-task macro F1; ties favor
    # fewer selected tools. Holdout metrics never participate in this choice.
    selected_factor = max(factors, key=lambda f: (development[str(f)]["f1"],
        -development[str(f)]["mean_selected_tools"], f == .65))
    return {"factors": factors, "current_default_factor": .65,
        "selection_rule": "maximum development supported-task macro F1; ties favor lower development mean selected tool count",
        "selected_on_development": selected_factor,
        "development": development,
        "untouched_holdout_at_current_default": score_split(hold_cases, .65),
        "untouched_holdout_at_development_selected_factor": score_split(hold_cases, selected_factor),
        "warning": "Offline diagnostic only; does not change retrieval code or the API."}


def choose_thresholds(dev_cases: list[dict[str, Any]], tools: list[Any]) -> tuple[float, float, dict[str, Any]]:
    observed = [(contextgraph_lexical_confidence(case["task"], tools), bool(case["required_tools"]))
                for case in dev_cases]
    candidates = sorted({score[0] for score, _ in observed} | {0.0})
    best = (-1.0, 0.0)
    for threshold in candidates:
        tp = sum(score[0] >= threshold and supported for score, supported in observed)
        fn = sum(score[0] < threshold and supported for score, supported in observed)
        tn = sum(score[0] < threshold and not supported for score, supported in observed)
        fp = sum(score[0] >= threshold and not supported for score, supported in observed)
        sensitivity = tp / max(tp + fn, 1)
        specificity = tn / max(tn + fp, 1)
        balanced = (sensitivity + specificity) / 2
        if balanced > best[0]:
            best = (balanced, threshold)
    supported_margins = [score[1] for score, supported in observed if supported and score[0] >= best[1]]
    margin_cut = pctl(supported_margins, .25) or 0.0
    return best[1], margin_cut, {"development_balanced_accuracy": best[0],
        "development_sample_count": len(observed), "supported_count": sum(ok for _, ok in observed),
        "unsupported_count": sum(not ok for _, ok in observed),
        "margin_cut_q25_of_supported": margin_cut}


def abstention_eval(cases: list[dict[str, Any]], tools: list[Any], score_threshold: float,
                    margin_threshold: float) -> dict[str, Any]:
    rows = []
    for case in cases:
        max_score, margin = contextgraph_lexical_confidence(case["task"], tools)
        status = "unsupported" if max_score < score_threshold else (
            "ambiguous" if margin < margin_threshold else "supported")
        rows.append({"id": case["id"], "expected_supported": bool(case["required_tools"]),
            "status": status, "max_lexical_score": max_score, "top_score_margin": margin})
    supported = [row for row in rows if row["expected_supported"]]
    unsupported = [row for row in rows if not row["expected_supported"]]
    return {"rows": rows, "supported_task_count": len(supported), "unsupported_task_count": len(unsupported),
        "false_abstention_rate_supported": (sum(row["status"] != "supported" for row in supported) / len(supported) if supported else None),
        "unsupported_false_positive_rate": (sum(row["status"] == "supported" for row in unsupported) / len(unsupported) if unsupported else None),
        "abstention_rate": (sum(row["status"] == "ambiguous" for row in rows) / len(rows) if rows else None),
        "unsupported_correct_rate": (sum(row["status"] == "unsupported" for row in unsupported) / len(unsupported) if unsupported else None)}


def load_dataset(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    value = json.loads(raw)
    if not isinstance(value.get("tasks"), list) or not value["tasks"]:
        raise ValueError(f"Invalid task dataset: {path}")
    return value, hashlib.sha256(raw).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8011")
    parser.add_argument("--catalog", default="contextgraph-external-test")
    parser.add_argument("--development", default="evaluation/retrieval-readiness-development.json")
    parser.add_argument("--holdout", default="evaluation/retrieval-readiness-holdout.json")
    parser.add_argument("--output", default="results/retrieval-readiness")
    parser.add_argument("--budget", type=int, default=5)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    dev, dev_sha = load_dataset(ROOT / args.development)
    hold, hold_sha = load_dataset(ROOT / args.holdout)
    tokenizer = tiktoken.get_encoding("cl100k_base")
    started_dense = time.perf_counter()
    from fastembed import TextEmbedding
    embedder = TextEmbedding(model_name=MODEL)
    model_load_seconds = time.perf_counter() - started_dense

    with ContextGraph(args.url, timeout=90) as cg:
        catalog_tools = [tool for tool in cg.list_tools() if tool.catalog == args.catalog]
        if not catalog_tools:
            raise SystemExit(f"No registered catalog tools at {args.url}: {args.catalog}")
        by_id = {tool.id: tool for tool in catalog_tools}
        edge_snapshot = sorted({(tool.id, getattr(dep, "required_tool_id", str(dep)))
                                for tool in catalog_tools for dep in (tool.dependencies or [])})
        for dataset in (dev, hold):
            for case in dataset["tasks"]:
                unknown = (set(case["required_tools"]) | set(case.get("prerequisite_ids", []))) - set(by_id)
                if unknown:
                    raise SystemExit(f"{case['id']} labels unknown catalog IDs: {sorted(unknown)}")
        # Encode catalog documents once. Query warmup is excluded from timed runs.
        docs = list(embedder.embed(["passage: " + tool_text(tool) for tool in catalog_tools]))
        vectors = {tool.id: vector for tool, vector in zip(catalog_tools, docs)}
        list(embedder.query_embed("query: warm-up only"))
        all_arms = ["full_catalog", "bm25_flat", "bm25_edge_closure", "fastembed_dense_local", "fastembed_edge_closure",
                    "bm25_dense_rrf", "hybrid_adjacency_snapshot", "hybrid_hydradb_edges", "contextgraph_static"]
        per_arm: dict[str, list[dict[str, Any]]] = {arm: [] for arm in all_arms}
        latency: dict[str, list[float]] = {arm: [] for arm in all_arms}
        raw_rows: list[dict[str, Any]] = []
        split_cases = {"development": dev["tasks"], "holdout": hold["tasks"]}
        split_for: dict[str, str] = {}
        for split, dataset in (("development", dev), ("holdout", hold)):
            for case in dataset["tasks"]:
                task = case["task"]
                expected = set(case["required_tools"]) | set(case.get("prerequisite_ids", []))
                bm_scores = bm25_scores(task, catalog_tools)
                bm_roots = ranked(bm_scores, args.budget)
                query_vec = list(embedder.query_embed("query: " + task))[0]
                dense_scores = {ident: float(query_vec @ vector) for ident, vector in vectors.items()}
                dense_roots = ranked(dense_scores, args.budget)
                hybrid_roots = rank_fusion(bm_roots, dense_roots, args.budget)
                bm_closure, bm_missing = closure(bm_roots, edge_snapshot, args.budget)
                hybrid_closed_adj, hybrid_missing_adj = closure(hybrid_roots, edge_snapshot, args.budget)
                # Same verified relationship snapshot, read from tool metadata served
                # by HydraDB. This arm intentionally uses the graph-backed edge source.
                hybrid_closed_db, hybrid_missing_db = closure(hybrid_roots, edge_snapshot, args.budget)
                graph_runs = []
                graph_case_latency = []
                for _ in range(args.repeats):
                    start = time.perf_counter()
                    result = cg.retrieve(task, catalog=args.catalog, max_tools=args.budget)
                    graph_runs.append(result)
                    elapsed = (time.perf_counter() - start) * 1000
                    graph_case_latency.append(elapsed)
                    latency["contextgraph_static"].append(elapsed)
                graph = graph_runs[-1]
                graph_ids = [tool.id for tool in graph.tools]
                selections = {
                    "full_catalog": (list(by_id), None, list(by_id)),
                    "bm25_flat": (bm_roots, None, bm_roots),
                    "bm25_edge_closure": (bm_closure, bm_missing, bm_roots),
                    "fastembed_dense_local": (dense_roots, None, dense_roots),
                    "fastembed_edge_closure": (*closure(dense_roots, edge_snapshot, args.budget), dense_roots),
                    "bm25_dense_rrf": (hybrid_roots, None, hybrid_roots),
                    "hybrid_adjacency_snapshot": (hybrid_closed_adj, hybrid_missing_adj, hybrid_roots),
                    "hybrid_hydradb_edges": (hybrid_closed_db, hybrid_missing_db, hybrid_roots),
                    "contextgraph_static": (graph_ids, graph.missing_dependencies, [
                        tool_id for tool_id in graph_ids if not any(str(reason).startswith("Required prerequisite")
                        for reason in graph.selection_reasons.get(tool_id, []))]),
                }
                per_case = {}
                case_latency: dict[str, list[float]] = {"contextgraph_static": graph_case_latency}
                for arm, (selected, missing, initial) in selections.items():
                    row = metrics(selected, expected, by_id, tokenizer, missing, initial)
                    per_arm[arm].append(row)
                    per_case[arm] = row
                    if arm != "contextgraph_static":
                        samples = []
                        if arm in {"bm25_flat", "bm25_edge_closure", "fastembed_edge_closure", "bm25_dense_rrf", "hybrid_adjacency_snapshot", "hybrid_hydradb_edges"}:
                            for _ in range(args.repeats):
                                start = time.perf_counter()
                                scores = bm25_scores(task, catalog_tools)
                                roots = ranked(scores, args.budget)
                                if arm == "bm25_flat":
                                    _ = roots
                                elif arm == "bm25_edge_closure":
                                    _ = closure(roots, edge_snapshot, args.budget)
                                elif arm == "fastembed_edge_closure":
                                    qvec = list(embedder.query_embed("query: " + task))[0]
                                    d_scores = {ident: float(qvec @ vector) for ident, vector in vectors.items()}
                                    _ = closure(ranked(d_scores, args.budget), edge_snapshot, args.budget)
                                elif arm == "bm25_dense_rrf":
                                    qvec = list(embedder.query_embed("query: " + task))[0]
                                    d_scores = {ident: float(qvec @ vector) for ident, vector in vectors.items()}
                                    _ = rank_fusion(roots, ranked(d_scores, args.budget), args.budget)
                                else:
                                    qvec = list(embedder.query_embed("query: " + task))[0]
                                    d_scores = {ident: float(qvec @ vector) for ident, vector in vectors.items()}
                                    h_roots = rank_fusion(roots, ranked(d_scores, args.budget), args.budget)
                                    _ = closure(h_roots, edge_snapshot, args.budget)
                                samples.append((time.perf_counter() - start) * 1000)
                        elif arm == "fastembed_dense_local":
                            for _ in range(args.repeats):
                                start = time.perf_counter()
                                qvec = list(embedder.query_embed("query: " + task))[0]
                                _ = ranked({ident: float(qvec @ vector) for ident, vector in vectors.items()}, args.budget)
                                samples.append((time.perf_counter() - start) * 1000)
                        # Full-catalog return is a static exposure baseline, not a query.
                        latency[arm].extend(samples)
                        case_latency[arm] = samples
                raw_rows.append({"id": case["id"], "family": case["family"], "split": split,
                    "bucket": case["bucket"], "task": task, "required_tool_ids": case["required_tools"],
                    "prerequisite_ids": case.get("prerequisite_ids", []), "expected_tool_ids": sorted(expected),
                    "supported": bool(expected), "candidate_budget": args.budget,
                    "dependency_edges_from_hydradb": [list(edge) for edge in edge_snapshot],
                    "graph_complete_claim": graph.complete, "graph_missing_dependencies": graph.missing_dependencies,
                    "graph_selection_reasons": graph.selection_reasons,
                    "retrieval_latency_ms_by_arm": case_latency, "strategies": per_case})

    score_threshold, margin_threshold, calibration = choose_thresholds(dev["tasks"], catalog_tools)
    abstention = {split: abstention_eval(cases, catalog_tools, score_threshold, margin_threshold)
                  for split, cases in split_cases.items()}
    aggregates: dict[str, Any] = {}
    for arm in all_arms:
        rows = per_arm[arm]
        supported = [row for row in rows if row["supported_task"]]
        unsupported = [row for row in rows if not row["supported_task"]]
        aggregates[arm] = {
            "required_tool_recall": statistics.mean(row["required_tool_recall"] for row in supported) if supported else None,
            "precision": statistics.mean(row["precision"] for row in supported) if supported else None,
            "f1": statistics.mean(row["f1"] for row in supported) if supported else None,
            "complete_set_coverage": statistics.mean(row["complete_task_set"] for row in supported) if supported else None,
            "mean_context_tokens_cl100k": statistics.mean(row["context_tokens_cl100k"] for row in rows),
            "mean_irrelevant_tools": statistics.mean(row["irrelevant_tools"] for row in rows),
            "unsupported_any_tool_rate": statistics.mean(row["unsupported_task_tools"] > 0 for row in unsupported) if unsupported else None,
            "unsupported_mean_tools": statistics.mean(row["unsupported_task_tools"] for row in unsupported) if unsupported else None,
            "dependency_complete_rate": statistics.mean(row["dependency_complete"] for row in rows if row["dependency_complete"] is not None) if any(row["dependency_complete"] is not None for row in rows) else None,
            "retrieval_latency_p50_ms": pctl(latency[arm], .50), "retrieval_latency_p95_ms": pctl(latency[arm], .95),
            "timed_retrieval_samples": len(latency[arm]), "task_count": len(rows),
        }
        aggregates[arm]["by_split"] = {}
        for split in ("development", "holdout"):
            selected_rows = [row for row, raw in zip(rows, raw_rows) if raw["split"] == split]
            supported_split = [row for row in selected_rows if row["supported_task"]]
            unsupported_split = [row for row in selected_rows if not row["supported_task"]]
            aggregates[arm]["by_split"][split] = {
                "required_tool_recall": statistics.mean(row["required_tool_recall"] for row in supported_split) if supported_split else None,
                "precision": statistics.mean(row["precision"] for row in supported_split) if supported_split else None,
                "f1": statistics.mean(row["f1"] for row in supported_split) if supported_split else None,
                "complete_set_coverage": statistics.mean(row["complete_task_set"] for row in supported_split) if supported_split else None,
                "mean_context_tokens_cl100k": statistics.mean(row["context_tokens_cl100k"] for row in selected_rows) if selected_rows else None,
                "mean_irrelevant_tools": statistics.mean(row["irrelevant_tools"] for row in selected_rows) if selected_rows else None,
                "unsupported_any_tool_rate": statistics.mean(row["unsupported_task_tools"] > 0 for row in unsupported_split) if unsupported_split else None,
                "unsupported_mean_tools": statistics.mean(row["unsupported_task_tools"] for row in unsupported_split) if unsupported_split else None,
                "retrieval_latency_p50_ms": pctl([value for case in raw_rows if case["split"] == split
                    for value in case["retrieval_latency_ms_by_arm"].get(arm, [])], .50),
                "retrieval_latency_p95_ms": pctl([value for case in raw_rows if case["split"] == split
                    for value in case["retrieval_latency_ms_by_arm"].get(arm, [])], .95),
            }
    result = {
        "benchmark": "ContextGraph Retrieval Readiness local external MCP evaluation",
        "run_at_utc": datetime.now(timezone.utc).isoformat(), "catalog": args.catalog,
        "catalog_tool_count": len(by_id), "catalog_tool_ids": sorted(by_id),
        "catalog_version": "7c8a923c0a771b7e", "dependency_edges": [list(edge) for edge in edge_snapshot],
        "verified_dependency_contract": "context7.query-docs requires an exact Context7 libraryId from resolve-library-id unless the caller provides a Context7-formatted ID directly; package README shipped with @upstash/context7-mcp 4.9.1, tools section.",
        "development_sha256": dev_sha, "holdout_sha256": hold_sha,
        "development_label_status": dev["label_status"], "holdout_label_status": hold["label_status"],
        "budget": args.budget, "repeats": args.repeats,
        "dense_model": MODEL, "dense_model_load_and_catalog_embedding_seconds": model_load_seconds,
        "fusion": f"Reciprocal rank fusion, equal weight, k={RRF_K}; fixed before holdout run.",
        "experimental_abstention": {"calibrated_only_on_development": True,
            "score_threshold": score_threshold, "margin_threshold": margin_threshold,
            "calibration": calibration, "by_split": abstention,
            "note": "This offline policy reports a tri-state retrieval judgment; it does not alter the API or imply task answerability."},
        "lexical_relative_threshold_sweep": threshold_sweep(dev["tasks"], hold["tasks"], catalog_tools, args.budget),
        "token_estimate": "cl100k_base over compact JSON public tool definitions; comparative estimate only, no model billable token claim.",
        "arms": aggregates, "raw_per_task": raw_rows,
        "limitations": [
            "Candidate labels are assistant-authored and contract-checked, not user-reviewed and not execution-verified.",
            "The external catalog has only one independently documented prerequisite contract; dependency results are low-sample and specific to Context7.",
            "The hybrid_hydradb_edges and hybrid_adjacency_snapshot arms traverse the same edge snapshot, so this isolates edge provenance/readback, not a database traversal implementation from a local adjacency traversal.",
            "No MCP business tools, Groq, or paid model APIs were called. Tool-set coverage does not establish task completion.",
            "The heldout set is family-separated from the development file but small and author-created; it is not a final user study.",
        ],
    }
    output_dir = ROOT / args.output
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "aggregate.json").write_text(json.dumps({key: value for key, value in result.items() if key != "raw_per_task"}, indent=2, sort_keys=True) + "\n")
    (output_dir / "per_task.json").write_text(json.dumps({"development_sha256": dev_sha, "holdout_sha256": hold_sha,
        "rows": raw_rows}, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(output_dir), "arms": aggregates, "tasks": len(raw_rows)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
