"""Experimental local dense/lexical retrieval with bounded graph expansion.

This module is deliberately separate from ``catalog_retrieval``. The SDK's
stable static retrieval remains the default; callers opt into this strategy.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections import Counter
from functools import lru_cache
from typing import Any

from .catalog_retrieval import _tokens

_RAW = re.compile(r"[a-z0-9]+")
_CTX7_ID = re.compile(r"(?:^|\s)/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\s|$)")


def _field(row: Any, name: str, default: Any = None) -> Any:
    return row.get(name, default) if isinstance(row, dict) else getattr(row, name, default)


def _tool_text(row: Any) -> str:
    schema = _field(row, "input_schema") or _field(row, "schema") or {}
    return " ".join(str(x or "") for x in (
        _field(row, "name"), _field(row, "key") or _field(row, "id"),
        _field(row, "description"), json.dumps(schema, sort_keys=True, default=str)))


def bm25_scores(task: str, tools: list[Any]) -> dict[str, float]:
    docs = [_RAW.findall(_tool_text(row).lower()) for row in tools]
    query = set(_RAW.findall(task.lower()))
    df = Counter(term for doc in docs for term in set(doc))
    avgdl = sum(map(len, docs)) / max(1, len(docs))
    result = {}
    for row, doc in zip(tools, docs):
        ident = str(_field(row, "key") or _field(row, "id"))
        tf = Counter(doc)
        score = 0.0
        for term in query:
            if tf[term]:
                idf = math.log(1 + (len(docs) - df[term] + .5) / (df[term] + .5))
                score += idf * tf[term] * 2.2 / (tf[term] + 1.2 * (.25 + .75 * len(doc) / max(avgdl, 1)))
        result[ident] = score
    return result


def exact_match_scores(task: str, tools: list[Any]) -> dict[str, float]:
    """Exact catalog-ID/name matches and phrase matches against capabilities."""
    q = " ".join(_RAW.findall(task.lower()))
    result: dict[str, float] = {}
    for row in tools:
        ident = str(_field(row, "key") or _field(row, "id"))
        name = str(_field(row, "name") or "")
        desc = str(_field(row, "description") or "")
        phrases = [name, ident, ident.rsplit(".", 1)[-1].replace("_", " ").replace(".", " ")]
        exact = any(p and p.lower() in task.lower() for p in phrases)
        capability_words = set(_tokens(desc)) | set(_tokens(name))
        overlap = len(set(_tokens(task)) & capability_words)
        result[ident] = (1000.0 if exact else 0.0) + float(overlap)
    return result


def rank_candidates(task: str, tools: list[Any], dense_scores: dict[str, float], *,
                    mode: str = "dense", candidate_limit: int = 20,
                    use_exact: bool = True) -> list[tuple[str, float, dict[str, float]]]:
    """Return deterministic relevance ranking; no dependency traversal occurs here."""
    if mode not in {"dense", "bm25", "hybrid"}:
        raise ValueError("mode must be dense, bm25, or hybrid")
    ids = [str(_field(row, "key") or _field(row, "id")) for row in tools]
    dense = {key: float(value) for key, value in dense_scores.items()}
    bm = bm25_scores(task, tools) if mode in {"bm25", "hybrid"} else {key: 0.0 for key in ids}
    exact = exact_match_scores(task, tools) if use_exact else {key: 0.0 for key in ids}
    dense_order = sorted(ids, key=lambda key: (-dense.get(key, -1.0), key))
    bm_order = sorted(ids, key=lambda key: (-bm.get(key, 0.0), key))
    # Dense is the reference signal. Hybrid uses equal-weight reciprocal-rank
    # fusion; exact capability/name evidence is an explicit small bonus after
    # score normalization, not a replacement for the dense candidate source.
    dense_pos = {key: rank for rank, key in enumerate(dense_order, 1)}
    bm_pos = {key: rank for rank, key in enumerate(bm_order, 1)}
    if mode == "dense":
        relevance = {key: dense.get(key, -1.0) for key in ids}
    elif mode == "bm25":
        relevance = {key: bm.get(key, 0.0) for key in ids}
    else:
        relevance = {key: 1 / (60 + dense_pos[key]) + 1 / (60 + bm_pos[key]) for key in ids}
    if use_exact:
        # Exact match ranks above semantic ties. Normalize capability overlap
        # to a bounded boost so BM25/dense can still resolve close candidates.
        top = max(exact.values(), default=0.0)
        relevance = {key: value + (0.02 * exact[key] / top if top else 0.0)
                     for key, value in relevance.items()}
    ranked = sorted(((key, relevance[key], {"dense": dense.get(key, 0.0),
        "bm25": bm.get(key, 0.0), "exact_capability": exact[key]}) for key in ids),
        key=lambda row: (-row[1], row[0]))
    return [row for row in ranked if row[1] > 0][:candidate_limit]


def has_context7_library_id(task: str) -> bool:
    return bool(_CTX7_ID.search(task))


def effective_dependencies(dependencies: list[tuple[str, str]], task: str) -> list[tuple[str, str]]:
    """Context7 resolver prerequisite is conditional on a library ID in context."""
    if not has_context7_library_id(task):
        return list(dependencies)
    return [(src, dst) for src, dst in dependencies
        if not (src.endswith("context7.query-docs") and dst.endswith("context7.resolve-library-id"))]


def active_dependency_edges(dependencies: list[tuple[str, str]], task: str,
        conditional_dependencies: list[tuple[str,str,str]] | None = None) -> tuple[list[tuple[str,str]],dict[tuple[str,str],str]]:
    active=effective_dependencies(dependencies,task)
    kinds={edge:"DEPENDS_ON" for edge in active}
    for source,target,condition in conditional_dependencies or []:
        if condition=="context7_library_id_missing" and not has_context7_library_id(task):
            edge=(source,target)
            if edge not in active:
                active.append(edge)
            kinds[edge]="CONDITIONAL_DEPENDS_ON"
    return active,kinds


def close_dependencies(roots: list[str], dependencies: list[tuple[str, str]], *,
                       known: set[str], excluded: set[str], by_id: dict[str, Any],
                       max_tools: int, depth_limit: int = 8) -> tuple[list[str], set[str], set[str]]:
    adjacency: dict[str, list[str]] = {}
    for src, dst in dependencies:
        adjacency.setdefault(src, []).append(dst)
    selected: list[str] = []
    missing: set[str] = set()
    omitted: set[str] = set()
    for root in roots:
        if root in selected:
            continue
        if len(selected) >= max_tools:
            break
        selected.append(root)
        queue: list[tuple[str, int]] = [(root, 0)]
        seen: set[str] = set()
        while queue:
            current, depth = queue.pop(0)
            if current in seen:
                continue
            seen.add(current)
            for dep in sorted(set(adjacency.get(current, []))):
                if dep in known:
                    continue
                if dep in excluded or dep not in by_id:
                    missing.add(dep)
                    continue
                if dep not in selected:
                    if len(selected) >= max_tools:
                        missing.add(dep)
                        continue
                    selected.append(dep)
                if depth < depth_limit:
                    queue.append((dep, depth + 1))
    selected_set = set(selected)
    missing.update(dst for src, dst in dependencies if src in selected_set and dst not in selected_set and dst not in known)
    return selected, missing, omitted


def retrieve_catalog_context_v2(*, catalog: str, task: str, tools: list[dict[str, Any]],
        dependencies: list[tuple[str, str]], servers: list[tuple[str, str]],
        catalog_edges: list[tuple[str, str]] | None = None, dense_scores: dict[str, float],
        max_tools: int = 8, known_tool_ids: list[str] | None = None,
        exclude_tool_ids: list[str] | None = None, mode: str = "dense",
        conditional_dependencies: list[tuple[str,str,str]] | None = None,
        use_exact_matching: bool = False) -> dict[str, Any]:
    if not 8 <= len(task) <= 1200:
        raise ValueError("task must contain 8–1200 characters")
    if not 1 <= max_tools <= 50:
        raise ValueError("max_tools must be between 1 and 50")
    by_id = {str(row["key"]): row for row in tools}
    known, excluded = set(known_tool_ids or []), set(exclude_tool_ids or [])
    unknown = (known | excluded) - set(by_id)
    if unknown:
        raise ValueError("known or excluded tools must exist in the selected catalog: " + ", ".join(sorted(unknown)[:5]))
    has_library_id = has_context7_library_id(task)
    searchable = [row for row in tools if row["key"] not in known | excluded
        and not (has_library_id and str(row.get("key", "")).endswith("context7.resolve-library-id"))]
    ranks = rank_candidates(task, searchable, dense_scores, mode=mode,
        candidate_limit=max(max_tools * 4, 20), use_exact=use_exact_matching)
    roots = [ident for ident, _, _ in ranks]
    deps,dependency_types = active_dependency_edges(dependencies,task,conditional_dependencies)
    selected, missing, omitted = close_dependencies(roots, deps, known=known,
        excluded=excluded, by_id=by_id, max_tools=max_tools)
    selected_set = set(selected)
    reason_scores = {ident: parts for ident, _, parts in ranks}
    reasons = {ident: [f"v2 {mode} relevance", f"dense={parts['dense']:.6f}",
        f"bm25={parts['bm25']:.6f}", f"exact-capability={parts['exact_capability']:.0f}"]
        for ident, parts in reason_scores.items() if ident in selected_set}
    for src, dst in deps:
        if dst in selected_set and dst not in roots:
            reasons[dst] = [f"Required prerequisite of {src}"]
    server_map = {tool: server for tool, server in servers}
    nodes: list[dict[str, Any]] = [{"id": f"catalog:{catalog}", "label": catalog,
        "type": "Catalog", "metadata": {"catalog": catalog}}]
    graph_edges: list[dict[str, str]] = []
    server_nodes: dict[str, dict[str, Any]] = {}
    for ident in selected + sorted(known):
        row = by_id[ident]
        nodes.append({"id": ident, "label": row.get("name") or ident,
            "type": "KnownTool" if ident in known else "Tool", "metadata": {
                "name": row.get("name") or ident, "description": row.get("description") or "",
                "input_schema": row.get("input_schema") or row.get("schema"),
                "output_schema": row.get("output_schema"), "server": row.get("server"),
                "catalog": catalog, "dependencies": sorted({d for s, d in deps if s == ident}),
                "why": reasons.get(ident, []), "execution_provenance": row.get("provenance") or "developer_registered",
                "known_context": ident in known}})
        if (ident, catalog) in (catalog_edges or []):
            graph_edges.append({"from": ident, "to": f"catalog:{catalog}", "type": "IN_CATALOG"})
        server = server_map.get(ident)
        if server:
            sid = f"server:{server}"
            server_nodes.setdefault(sid, {"id": sid, "label": server, "type": "MCPServer",
                "metadata": {"name": server, "catalog": catalog}})
            graph_edges.append({"from": ident, "to": sid, "type": "PROVIDED_BY"})
    nodes.extend(server_nodes.values())
    for src, dst in deps:
        if src in selected_set and (dst in selected_set or dst in known):
            graph_edges.append({"from": src, "to": dst, "type": dependency_types.get((src,dst),"DEPENDS_ON")})
    return {"task": task, "catalog": catalog, "skills": [], "nodes": nodes,
        "edges": graph_edges, "resolved_entities": [], "retrieval_ms": None,
        "bounded": {"max_tools": max_tools, "selected_tools": len(selected),
            "candidate_tools": len(roots), "traversal_depth": 8},
        "known_tool_ids": sorted(known), "missing_dependencies": sorted(missing),
        "omitted_tool_ids": sorted(omitted), "complete": not missing and not omitted}


class LocalDenseModel:
    """Lazily loaded local FastEmbed model with deterministic catalog cache."""
    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        start = time.perf_counter()
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise RuntimeError("retrieval-v2 needs the optional FastEmbed dependency; install contextgraph-sdk[retrieval-v2]") from exc
        self.model = TextEmbedding(model_name=model_name)
        self.model_load_ms = (time.perf_counter() - start) * 1000
        self.model_name = model_name

    @lru_cache(maxsize=16)
    def _catalog_vectors(self, signature: str, passages: tuple[str, ...]) -> tuple[Any, ...]:
        return tuple(self.model.embed(["passage: " + text for text in passages]))

    def score(self, task: str, tools: list[dict[str, Any]]) -> dict[str, float]:
        passages = tuple(_tool_text(row) for row in tools)
        signature = hashlib.sha256("\n".join(passages).encode()).hexdigest()
        vectors = self._catalog_vectors(signature, passages)
        query = list(self.model.query_embed("query: " + task))[0]
        return {str(row["key"]): float(query @ vector) for row, vector in zip(tools, vectors)}


_LOCAL_MODEL: LocalDenseModel | None = None


def local_dense_scores(task: str, tools: list[dict[str, Any]]) -> dict[str, float]:
    global _LOCAL_MODEL
    if _LOCAL_MODEL is None:
        _LOCAL_MODEL = LocalDenseModel()
    return _LOCAL_MODEL.score(task, tools)
