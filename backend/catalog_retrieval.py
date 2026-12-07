"""Deterministic, bounded lexical retrieval for developer-owned catalogs."""
from __future__ import annotations

import re
import math
from typing import Any

_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = {"a", "an", "and", "are", "as", "at", "by", "for", "from", "how", "i", "in", "is", "it", "of", "on", "or", "the", "to", "with", "this", "that", "find", "get", "check", "look", "up",
    # Common request scaffolding should not route to a tool merely because its
    # description happens to say "tool", "show", or "application".
    "what", "which", "where", "who", "when", "why", "does", "do", "did", "has", "have", "had", "we", "our", "you", "your", "here", "around", "about", "anything", "app", "application", "tool", "tools", "show", "happening", "sort", "sorted", "out", "decide", "decides", "lately", "recently"}

_RECENT_ACTIVITY = re.compile(r"\b(?:what(?:['’]s| is| has)?\s+(?:been\s+)?(?:changing|changed|new)|(?:recent|latest|lately)\s+(?:changes|activity|updates)|changed\s+(?:around\s+here\s+)?(?:lately|recently))\b")
_REPOSITORY_OVERVIEW = re.compile(r"\b(?:repository|repo)\b.*\b(?:overview|default\s+branch|about|summary)\b|\b(?:overview|summary)\b.*\b(?:repository|repo)\b")
_CODE_LOCATION = re.compile(r"\bwhere\b.*\b(?:decide|decides|figure|figures|choose|chooses|route|routes|implement|implements|define|defines|show|shows)\b.*\b(?:code|app|application|tool|tools|behavior|logic)?\b")
_PULL_REQUEST_ID = re.compile(r"\b(?:pr|pull\s+request)\s*(?:#|no\.?\s*|number\s*)?#?\d+\b", re.IGNORECASE)
_ISSUE_ID = re.compile(r"\bissue\s*(?:#|no\.?\s*|number\s*)?#?\d+\b", re.IGNORECASE)


def _tokens(value: str) -> set[str]:
    tokens = set()
    for token in _WORD.findall(value.lower()):
        if token.endswith("ies") and len(token) > 5:
            token = token[:-3] + "y"
        elif token.endswith("s") and len(token) > 4 and not token.endswith(("ss", "us", "is")):
            token = token[:-1]
        if token not in _STOPWORDS and len(token) > 1:
            tokens.add(token)
    return tokens


def _query_context(task: str) -> tuple[set[str], set[str], str | None]:
    """Add a few conservative paraphrase aliases for common tool-task intents."""
    normalized = task.lower().replace("’", "'")
    terms = _tokens(task)
    intents: set[str] = set()
    entity: str | None = None
    raw_tokens = set(_WORD.findall(normalized))
    temporal_request = bool(raw_tokens & {"recent", "recently", "latest", "newest", "lately"})
    # Treat common event verbs as activity language when paired with a
    # temporal modifier. This is a token-level paraphrase rule, not a phrase
    # template tied to one prompt.
    activity_verbs = {"land", "merge", "ship", "add", "change", "update", "commit", "release", "publish"}
    activity_request = any(token in activity_verbs
        or (token.endswith("ed") and token[:-2] in activity_verbs)
        or (token.endswith("s") and token[:-1] in activity_verbs)
        for token in raw_tokens)
    if _RECENT_ACTIVITY.search(normalized) or (temporal_request and activity_request):
        terms.update(_tokens("list recent commit history changes"))
        intents.add("recent_activity")
    # Treat a repository plus a request for its default branch as repository
    # metadata even when the user phrases the attribute indirectly (for
    # example, "which branch is its default?").
    repository_metadata = bool(
        _REPOSITORY_OVERVIEW.search(normalized)
        or ({"default", "branch"} <= _tokens(task)
            and bool({"repository", "repo"} & _tokens(task)))
    )
    if repository_metadata:
        terms.update(_tokens("search repository metadata overview"))
        intents.add("repository_overview")
    if re.search(r"\b(?:sort(?:ed)?\s+out|fixed|resolved|worked\s+around)\b", normalized):
        terms.update(_tokens("search issue resolution status"))
        intents.add("issue_lookup")
    if re.search(r"\b(?:find|search|look\s+for|locate)\b.*\bissues?\b", normalized):
        intents.add("issue_search")
        # The imported GitHub tool is named search_issues. Preserve the action
        # as a candidate signal even when the task uses a search synonym such
        # as "locate" and its description does not repeat that synonym.
        terms.update(_tokens("search issue"))
        if re.search(r"\b(?:read|detail|details|summari[sz]e|review)\b", normalized):
            terms.update(_tokens("read issue details"))
            intents.add("issue_detail")
    if re.search(r"\blist\b.*\bissues?\b", normalized):
        intents.add("issue_list")
    if _PULL_REQUEST_ID.search(normalized):
        entity = "pull_request"
        terms.update(_tokens("pull request read details status"))
    elif _ISSUE_ID.search(normalized):
        entity = "issue"
        terms.update(_tokens("issue read details status"))
    if re.search(r"\b(?:pull\s+requests?|prs?)\b", normalized):
        if re.search(r"\blist\b", normalized):
            intents.add("pull_request_list")
        elif re.search(r"\bsearch\b", normalized):
            intents.add("pull_request_search")
    if _CODE_LOCATION.search(normalized) or re.search(r"\bwhere\s+in\s+(?:the\s+)?code\b", normalized):
        terms.update(_tokens("search code implementation source"))
        intents.add("code_location")
    return terms, intents, entity


def retrieve_catalog_context(
    *, catalog: str, task: str, tools: list[dict[str, Any]], dependencies: list[tuple[str, str]],
    servers: list[tuple[str, str]], catalog_edges: list[tuple[str, str]] | None = None,
    max_tools: int = 8, known_tool_ids: list[str] | None = None,
    exclude_tool_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Rank and expand a real catalog snapshot; all edge closure is app-side and bounded."""
    if not 8 <= len(task) <= 1200:
        raise ValueError("task must contain 8–1200 characters")
    if not 1 <= max_tools <= 50:
        raise ValueError("max_tools must be between 1 and 50")
    by_id = {str(row["key"]): row for row in tools}
    known = set(known_tool_ids or [])
    excluded = set(exclude_tool_ids or [])
    unknown = (known | excluded) - set(by_id)
    if unknown:
        raise ValueError("known or excluded tools must exist in the selected catalog: " + ", ".join(sorted(unknown)[:5]))

    original_terms = _tokens(task)
    query_terms, intents, entity = _query_context(task)
    expanded_terms = query_terms - original_terms
    normalized_task = task.lower().replace("’", "'")
    searchable = {ident: _tokens(f"{row.get('name', '')} {row.get('description') or ''}")
        for ident, row in by_id.items()}
    document_frequency = {term: sum(term in words for words in searchable.values()) for term in query_terms}
    term_weight = {term: math.log((len(searchable) + 1) / (document_frequency[term] + 1)) + 1
        for term in query_terms}
    ranked: list[tuple[float, str, list[str]]] = []
    for ident, row in by_id.items():
        if ident in known or ident in excluded:
            continue
        ident_lc = ident.lower()
        if "issue_search" in intents and "issue" not in ident_lc:
            continue
        if "issue_lookup" in intents and "pull_request" in ident_lc:
            continue
        name_terms = _tokens(f"{row.get('name', '')} {ident}")
        task_terms = _tokens(normalized_task)
        # Avoid incidental description vocabulary suppressing a tool whose
        # own capability the task explicitly requests (issue fields mention
        # "type" in their description because field values have types).
        if "field" in name_terms and "field" not in task_terms:
            continue
        if "type" in name_terms and "type" not in task_terms:
            continue
        if "list_issues" in ident_lc and "issue_search" in intents:
            continue
        if "search_issues" in ident_lc and "issue_list" in intents and "issue_search" not in intents:
            continue
        if "pull_request_list" in intents and "pull_request" in ident_lc and "list" not in ident_lc:
            continue
        if "pull_request_search" in intents and "pull_request" in ident_lc and "search" not in ident_lc:
            continue
        # When the request already supplies an issue/PR number, search and list
        # tools cannot identify the target more directly than a read operation.
        if entity and entity in ident_lc:
            if any(verb in ident_lc for verb in ("search", "list")):
                continue
            if not any(verb in ident_lc for verb in ("read", "get", "detail")):
                continue
        description_terms = _tokens(str(row.get("description") or ""))
        name_matches = sorted(original_terms & name_terms)
        description_matches = sorted(original_terms & description_terms)
        expanded_name_matches = sorted(expanded_terms & name_terms)
        expanded_description_matches = sorted(expanded_terms & description_terms)
        # Exact metadata token overlap only, weighted by catalog rarity. This
        # stays deterministic and lexical; it is not semantic/vector ranking.
        score = 2.0 * sum(term_weight[term] for term in name_matches) + .75 * sum(
            term_weight[term] for term in description_matches)
        score += 2.0 * sum(term_weight[term] for term in expanded_name_matches) + .75 * sum(
            term_weight[term] for term in expanded_description_matches)
        capability_terms = name_terms | description_terms
        if "recent_activity" in intents:
            # A vague recent-change request asks for the activity list, not a
            # search across commit messages.
            if "list" in name_terms and capability_terms & {"commit", "history", "activity", "change"}:
                score += 6.0
            elif "search" in name_terms and not re.search(r"\b(?:search|message|author)\b", task, re.IGNORECASE):
                continue
        if "repository_overview" in intents:
            if "repository" in name_terms and name_terms & {"search", "get", "read", "detail"}:
                score += 6.0
            else:
                # Prefer a tool that directly looks up repository metadata;
                # a related commit/branch operation may not expose the
                # repository property the task asks for.
                continue
        if "issue_search" in intents and "search" in name_terms:
            # Search must be surfaced ahead of a read operation when the task
            # asks the agent to locate an issue before inspecting it.
            score += 4.0
        if "issue_detail" in intents and any(
                verb in name_terms for verb in ("read", "get", "detail")):
            score += 2.0
        if ("code_location" in intents and "search" in name_terms
                and capability_terms & {"code", "symbol", "function", "class", "implementation"}):
            score += 6.0
        if score:
            reasons = []
            if name_matches:
                reasons.append("Task terms match tool name/ID: " + ", ".join(name_matches))
            if description_matches:
                reasons.append("Task terms match tool description: " + ", ".join(description_matches))
            if expanded_name_matches:
                reasons.append("Intent expansion matches tool name/ID: " + ", ".join(expanded_name_matches))
            if expanded_description_matches:
                reasons.append("Intent expansion matches tool description: " + ", ".join(expanded_description_matches))
            if "recent_activity" in intents and "list" in name_terms:
                reasons.append("Recent-change phrasing prefers an activity-list capability")
            if "issue_search" in intents and "search" in name_terms:
                reasons.append("Issue-location request prefers a search capability before reading a result")
            if ("repository_overview" in intents and "search" in name_terms
                    and "repository" in name_terms and {"default", "branch"} <= query_terms):
                reasons.append("Inspect the full repository result; minimal_output defaults to true")
            if entity and entity in ident_lc:
                reasons.append(f"Explicit {entity.replace('_', ' ')} identifier prefers a direct read tool")
            if "code_location" in intents and "search" in name_terms:
                reasons.append("Location/implementation phrasing prefers a code-search capability")
            ranked.append((score, ident, reasons))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    adjacency: dict[str, list[str]] = {}
    for source, target in dependencies:
        adjacency.setdefault(source, []).append(target)
    for source in adjacency:
        adjacency[source] = sorted(set(adjacency[source]))

    reasons_by_id = {ident: reasons for _, ident, reasons in ranked}
    selected: list[str] = []
    missing: set[str] = set()
    omitted: set[str] = set()
    expanded: set[str] = set()
    if ranked:
        threshold = max(1.0, ranked[0][0] * .65)
        ranked = [entry for entry in ranked if entry[0] >= threshold]
    omitted.update(ident for _, ident, _ in ranked[max_tools:])
    roots = [ident for _, ident, _ in ranked[:max_tools]]
    # Include explicitly known tools as context, but only after validating that
    # each ID exists in this exact catalog.
    for root in roots:
        if root not in selected:
            if len(selected) >= max_tools:
                omitted.add(root)
                continue
            selected.append(root)
        queue = [root]
        depth_by_id = {root: 0}
        while queue:
            current = queue.pop(0)
            if current in expanded:
                continue
            expanded.add(current)
            for prerequisite in adjacency.get(current, []):
                if prerequisite in known:
                    # Known context is a separate node category. It satisfies
                    # the dependency without consuming the retrieved-tool
                    # budget or being counted as a selected tool.
                    continue
                if prerequisite in excluded or prerequisite not in by_id:
                    missing.add(prerequisite)
                    continue
                if prerequisite not in selected:
                    if len(selected) >= max_tools:
                        missing.add(prerequisite)
                        continue
                    selected.append(prerequisite)
                    reasons_by_id[prerequisite] = [f"Required prerequisite of {current}"]
                if depth_by_id[current] < 8:
                    depth_by_id.setdefault(prerequisite, depth_by_id[current] + 1)
                    queue.append(prerequisite)

    selected_set = set(selected)
    graph_edges: list[dict[str, str]] = []
    edge_limit = 350
    edge_truncated = False
    for source, target in dependencies:
        if source in selected_set and (target in selected_set or target in known or target in missing):
            if target in selected_set or target in known:
                if len(graph_edges) < 250:
                    graph_edges.append({"from": source, "to": target, "type": "DEPENDS_ON"})
                else:
                    missing.add(target)
                    edge_truncated = True
    server_map = {tool: server for tool, server in servers}
    server_nodes: dict[str, dict[str, Any]] = {}
    catalog_node = {"id": f"catalog:{catalog}", "label": catalog, "type": "Catalog",
        "metadata": {"catalog": catalog}}
    nodes: list[dict[str, Any]] = [catalog_node]
    for ident in selected + sorted(known):
        row = by_id[ident]
        declared = adjacency.get(ident, [])
        metadata = {
            "name": row.get("name") or ident,
            "description": row.get("description") or "",
            "input_schema": row.get("input_schema") or row.get("schema"),
            "output_schema": row.get("output_schema"),
            "server": row.get("server"),
            "catalog": catalog,
            "dependencies": declared,
            "why": reasons_by_id.get(ident, []),
            "execution_provenance": row.get("provenance") or "developer_registered",
            "known_context": ident in known,
        }
        nodes.append({"id": ident, "label": row.get("name") or ident,
            "type": "KnownTool" if ident in known else "Tool", "metadata": metadata})
        if (ident, catalog) in (catalog_edges or []) and len(graph_edges) < edge_limit:
            graph_edges.append({"from": ident, "to": f"catalog:{catalog}", "type": "IN_CATALOG"})
        elif (ident, catalog) in (catalog_edges or []):
            edge_truncated = True
        server = server_map.get(ident)
        if server:
            server_id = f"server:{server}"
            if server_id not in server_nodes:
                server_nodes[server_id] = {"id": server_id, "label": server, "type": "MCPServer",
                    "metadata": {"name": server, "catalog": catalog}}
            if len(graph_edges) < edge_limit:
                graph_edges.append({"from": ident, "to": server_id, "type": "PROVIDED_BY"})
            else:
                edge_truncated = True
    nodes.extend(server_nodes.values())
    selected_ids = set(selected)
    # Traversal is bounded by both max_tools and depth. Verify every selected
    # node's direct requirements after traversal so a dependency omitted by
    # either bound cannot be mistaken for a complete route.
    missing.update(target for source, target in dependencies
        if source in selected_ids and target not in selected_ids and target not in known)
    return {
        "task": task, "catalog": catalog, "skills": [], "nodes": nodes, "edges": graph_edges,
        "resolved_entities": [], "retrieval_ms": None,
        "bounded": {"max_tools": max_tools, "selected_tools": len(selected), "max_edges": edge_limit,
            "returned_edges": len(graph_edges), "edge_truncated": edge_truncated, "traversal_depth": 8},
        "known_tool_ids": sorted(known), "missing_dependencies": sorted(missing),
        "omitted_tool_ids": sorted(omitted), "complete": not missing and not omitted,
    }
