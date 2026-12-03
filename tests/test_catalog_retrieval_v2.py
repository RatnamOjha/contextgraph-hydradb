from backend.catalog_retrieval_v2 import (
    active_dependency_edges,
    close_dependencies,
    effective_dependencies,
    has_context7_library_id,
    rank_candidates,
    retrieve_catalog_context_v2,
)


def tools():
    return [
        {"key": "acme.files.copy_file", "name": "copy_file", "description": "Duplicate a file at a new destination", "server": "files", "input_schema": {}},
        {"key": "acme.files.move_file", "name": "move_file", "description": "Move or rename a file", "server": "files", "input_schema": {}},
        {"key": "acme.context7.query-docs", "name": "query-docs", "description": "Search Context7 documentation using a library ID", "server": "docs", "input_schema": {}},
        {"key": "acme.context7.resolve-library-id", "name": "resolve-library-id", "description": "Resolve a package name to a Context7 library ID", "server": "docs", "input_schema": {}},
    ]


def test_candidate_ranking_is_stable_and_uses_dense_scores():
    rows = tools()
    scores = {row["key"]: score for row, score in zip(rows, [.7, .2, .1, .05])}
    a = rank_candidates("Replicate this file", rows, scores, mode="dense")
    b = rank_candidates("Replicate this file", rows, scores, mode="dense")
    assert [row[0] for row in a] == [row[0] for row in b]
    assert a[0][0] == "acme.files.copy_file"


def test_v2_dense_reference_is_dense_only_and_exact_matching_is_opt_in():
    rows=tools(); ids={row["key"] for row in rows}
    scores={ident:.1 for ident in ids}
    pure=retrieve_catalog_context_v2(catalog="acme",task="Use copy_file for this task",tools=rows,
        dependencies=[],servers=[],dense_scores=scores,max_tools=1)
    exact=retrieve_catalog_context_v2(catalog="acme",task="Use copy_file for this task",tools=rows,
        dependencies=[],servers=[],dense_scores=scores,max_tools=1,use_exact_matching=True)
    pure_selected=[node["id"] for node in pure["nodes"] if node["type"]=="Tool"]
    exact_selected=[node["id"] for node in exact["nodes"] if node["type"]=="Tool"]
    assert pure_selected != ["acme.files.copy_file"]
    assert exact_selected == ["acme.files.copy_file"]


def test_v2_bm25_mode_ranks_without_dense_scores():
    rows=tools(); scores={row["key"]:0.0 for row in rows}
    result=retrieve_catalog_context_v2(catalog="acme",task="Duplicate a file under new name",tools=rows,
        dependencies=[],servers=[],dense_scores=scores,max_tools=1,mode="bm25")
    assert [node["id"] for node in result["nodes"] if node["type"]=="Tool"]==["acme.files.copy_file"]


def test_prerequisite_expansion_respects_budget_known_and_excluded():
    rows = tools()
    ids = {row["key"] for row in rows}
    edge = [("acme.context7.query-docs", "acme.context7.resolve-library-id")]
    selected, missing, omitted = close_dependencies(["acme.context7.query-docs"], edge,
        known=set(), excluded=set(), by_id={r["key"]: r for r in rows}, max_tools=2)
    assert selected == ["acme.context7.query-docs", "acme.context7.resolve-library-id"]
    assert not missing and not omitted
    selected, missing, _ = close_dependencies(["acme.context7.query-docs"], edge,
        known={"acme.context7.resolve-library-id"}, excluded=set(),
        by_id={r["key"]: r for r in rows}, max_tools=1)
    assert selected == ["acme.context7.query-docs"] and not missing
    _, missing, _ = close_dependencies(["acme.context7.query-docs"], edge,
        known=set(), excluded={"acme.context7.resolve-library-id"},
        by_id={r["key"]: r for r in rows}, max_tools=2)
    assert missing == {"acme.context7.resolve-library-id"}
    assert ids


def test_context7_resolution_is_conditional_on_library_id():
    edge = ("acme.context7.query-docs", "acme.context7.resolve-library-id", "context7_library_id_missing")
    assert not has_context7_library_id("Find docs for SQLAlchemy")
    active,kinds=active_dependency_edges([],"Find docs for SQLAlchemy",[edge])
    assert active == [edge[:2]] and kinds[edge[:2]] == "CONDITIONAL_DEPENDS_ON"
    task = "Use Context7 library ID /sqlalchemy/sqlalchemy for docs"
    assert has_context7_library_id(task)
    active,kinds=active_dependency_edges([],task,[edge])
    assert active == [] and kinds == {}


def test_v2_response_preserves_bounded_shape_and_missing_dependency_state():
    rows = tools()
    dep = [("acme.context7.query-docs", "acme.context7.resolve-library-id")]
    scores = {row["key"]: 1.0 if row["key"].endswith("query-docs") else .1 for row in rows}
    result = retrieve_catalog_context_v2(catalog="acme", task="Find SQLAlchemy documentation",
        tools=rows, dependencies=dep, servers=[(r["key"], r["server"]) for r in rows],
        dense_scores=scores, max_tools=1)
    assert result["complete"] is False
    assert result["missing_dependencies"] == ["acme.context7.resolve-library-id"]
    assert result["bounded"]["max_tools"] == 1
    assert result["bounded"]["selected_tools"] == 1
    assert result["nodes"][0]["id"] == "catalog:acme"


def test_v2_known_context7_id_skips_resolver_candidate_and_dependency():
    rows = tools()
    conditional=[("acme.context7.query-docs","acme.context7.resolve-library-id","context7_library_id_missing")]
    scores = {row["key"]: .9 if row["key"].endswith("query-docs") else .8 for row in rows}
    result = retrieve_catalog_context_v2(catalog="acme", task="Use Context7 library ID /sqlalchemy/sqlalchemy to find docs",
        tools=rows, dependencies=[], conditional_dependencies=conditional,
        servers=[], dense_scores=scores, max_tools=1)
    selected = [node["id"] for node in result["nodes"] if node["type"] == "Tool"]
    assert selected == ["acme.context7.query-docs"]
    assert result["complete"] is True
    assert result["missing_dependencies"] == []
    assert not any(edge["type"] in {"DEPENDS_ON","CONDITIONAL_DEPENDS_ON"} for edge in result["edges"])


def test_v2_known_and_excluded_validation_matches_static_contract():
    rows = tools()
    scores = {row["key"]: .5 for row in rows}
    try:
        retrieve_catalog_context_v2(catalog="acme", task="Find a file in this folder",
            tools=rows, dependencies=[], servers=[], dense_scores=scores,
            known_tool_ids=["other.tool"])
    except ValueError as exc:
        assert "selected catalog" in str(exc)
    else:
        raise AssertionError("unknown known_tool_ids must be rejected")


def test_v2_valid_known_prerequisite_satisfies_edge_without_retrieving_duplicate():
    rows = tools()
    resolver = "acme.context7.resolve-library-id"
    query = "acme.context7.query-docs"
    result = retrieve_catalog_context_v2(catalog="acme", task="Find docs for SQLAlchemy",
        tools=rows, dependencies=[(query, resolver)], servers=[],
        dense_scores={query: .8, resolver: .7, "acme.files.copy_file": .1,
            "acme.files.move_file": .05}, max_tools=1, known_tool_ids=[resolver])
    node_types = {node["id"]: node["type"] for node in result["nodes"]}
    assert node_types[query] == "Tool"
    assert node_types[resolver] == "KnownTool"
    assert result["known_tool_ids"] == [resolver]
    assert result["missing_dependencies"] == []
    assert result["complete"] is True


def test_v2_long_dependency_chain_reports_unselected_direct_requirement():
    rows = [{"key": f"chain.tool{i}", "name": f"tool{i}", "description": "chain step"} for i in range(12)]
    edges = [(f"chain.tool{i}", f"chain.tool{i+1}") for i in range(11)]
    selected, missing, _ = close_dependencies(["chain.tool0"], edges, known=set(), excluded=set(),
        by_id={row["key"]: row for row in rows}, max_tools=11, depth_limit=8)
    assert len(selected) == 10
    assert missing == {"chain.tool10"}
