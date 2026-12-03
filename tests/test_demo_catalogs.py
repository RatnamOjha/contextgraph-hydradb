"""Read-only Playground catalog and conditional-prerequisite regression tests."""
from __future__ import annotations

import asyncio

import pytest
import httpx
from fastapi import HTTPException

from backend.app import DemoRetrievalRequest, app, list_demo_catalogs, retrieve_demo_catalog
from backend.demo_catalogs import estimate_tool_context_tokens


def _run(catalog: str, task: str):
    return asyncio.run(retrieve_demo_catalog(catalog, DemoRetrievalRequest(task=task)))


def _tools(result):
    return {node["id"] for node in result["nodes"] if node["type"] == "Tool"}


def test_playground_catalogs_are_scoped_and_labeled():
    payload = asyncio.run(list_demo_catalogs())
    catalogs = {row["id"]: row for row in payload["catalogs"]}
    assert set(catalogs) == {"developer-tools", "ecommerce-intelligence", "customer-support"}
    assert catalogs["developer-tools"]["demo"] is False
    assert catalogs["developer-tools"]["tool_count"] == 32
    assert "initialize/tools/list" in catalogs["developer-tools"]["source"]
    assert {tool["server"] for tool in catalogs["developer-tools"]["tools"]} == {
        "filesystem", "git", "context7"}
    assert all(tool["provenance"] == "pinned_mcp_tools_list"
        for tool in catalogs["developer-tools"]["tools"])
    assert catalogs["ecommerce-intelligence"]["demo"] is True
    assert catalogs["customer-support"]["demo"] is True
    assert all(row["estimated_tool_context_tokens"] > 0 for row in catalogs.values())
    ids = [{tool["key"] for tool in row["tools"]} for row in catalogs.values()]
    assert not (ids[0] & ids[1] or ids[0] & ids[2] or ids[1] & ids[2])


def test_context7_resolver_is_conditional_on_library_id():
    no_id = _run("developer-tools", "Find the documentation for React hooks.")
    with_id = _run("developer-tools", "Find React hooks in docs for /facebook/react.")
    resolver = "developer-tools.context7.resolve-library-id"
    query = "developer-tools.context7.query-docs"
    assert query in _tools(no_id)
    assert resolver in _tools(no_id)
    assert any(edge["type"] == "CONDITIONAL_DEPENDS_ON" for edge in no_id["edges"])
    assert query in _tools(with_id)
    assert resolver not in _tools(with_id)
    assert not any(edge["type"] == "CONDITIONAL_DEPENDS_ON" for edge in with_id["edges"])
    assert no_id["complete"] and with_id["complete"]


def test_business_catalogs_use_generic_retrieval_and_do_not_cross_catalog():
    ecommerce = _run("ecommerce-intelligence", "Investigate why sales dropped last week.")
    support = _run("customer-support", "Check whether this customer order qualifies for a refund.")
    assert "ecommerce-intelligence.sales.get_revenue" in _tools(ecommerce)
    assert not any(key.startswith("customer-support.") for key in _tools(ecommerce))
    assert "customer-support.refunds.check_eligibility" in _tools(support)
    assert "customer-support.orders.get_order" in _tools(support)
    assert any(edge["type"] == "DEPENDS_ON" for edge in support["edges"])
    assert ecommerce["catalog_tool_count"] == 8
    assert support["catalog_tool_count"] == 8
    assert ecommerce["complete"] and support["complete"]
    assert ecommerce["full_catalog_estimated_tool_context_tokens"] == estimate_tool_context_tokens(
        ecommerce["catalog_tool_definitions"])
    selected = [tool for tool in ecommerce["catalog_tool_definitions"] if tool["key"] in _tools(ecommerce)]
    assert ecommerce["estimated_tool_context_tokens"] == estimate_tool_context_tokens(selected)
    assert ecommerce["token_estimation_method"] == "ceil(UTF-8 bytes of compact canonical tool JSON / 4)"


def test_unknown_demo_catalog_fails_closed():
    with pytest.raises(HTTPException) as exc:
        _run("unknown", "Find tools for this task")
    assert exc.value.status_code == 404


def test_playground_api_wires_catalog_selection_to_actual_retrieval_response():
    async def request_flow():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            catalogs = await client.get("/api/demo/catalogs")
            retrieval = await client.post("/api/demo/retrieve/customer-support", json={
                "task": "Check whether this customer order qualifies for a refund.",
                "strategy": "static", "max_tools": 8,
            })
        return catalogs, retrieval

    catalogs, retrieval = asyncio.run(request_flow())
    assert catalogs.status_code == 200
    assert retrieval.status_code == 200
    assert {item["id"] for item in catalogs.json()["catalogs"]} >= {
        "developer-tools", "ecommerce-intelligence", "customer-support"}
    payload = retrieval.json()
    assert payload["catalog"] == "customer-support"
    assert payload["catalog_version"] == "synthetic-demo-v1"
    assert payload["complete"] is True
    assert "customer-support.orders.get_order" in {
        node["id"] for node in payload["nodes"] if node["type"] == "Tool"}


def test_dense_comparison_reports_unexpanded_conditional_prerequisite(monkeypatch):
    from backend import catalog_retrieval_v2
    query_id = "developer-tools.context7.query-docs"
    resolve_id = "developer-tools.context7.resolve-library-id"
    monkeypatch.setattr(catalog_retrieval_v2, "local_dense_scores",
        lambda _task, tools: {tool["key"]: (1.0 if tool["key"] == query_id else 0.01) for tool in tools})
    dense_only = asyncio.run(retrieve_demo_catalog("developer-tools", DemoRetrievalRequest(
        task="Find React documentation", strategy="dense_only", max_tools=1)))
    dense_graph = asyncio.run(retrieve_demo_catalog("developer-tools", DemoRetrievalRequest(
        task="Find React documentation", strategy="dense_graph", max_tools=2)))
    supplied_id = asyncio.run(retrieve_demo_catalog("developer-tools", DemoRetrievalRequest(
        task="Find React docs for /facebook/react", strategy="dense_graph", max_tools=2)))
    assert query_id in _tools(dense_only)
    assert resolve_id in dense_only["missing_dependencies"]
    assert dense_only["complete"] is False
    assert any(node["id"] == resolve_id and node["type"] == "MissingTool" for node in dense_only["nodes"])
    assert any(edge["from"] == query_id and edge["to"] == resolve_id
        and edge["type"] == "CONDITIONAL_DEPENDS_ON" for edge in dense_only["edges"])
    assert {query_id, resolve_id} <= _tools(dense_graph)
    assert dense_graph["complete"] is True
    assert query_id in _tools(supplied_id)
    assert resolve_id not in _tools(supplied_id)
    assert supplied_id["complete"] is True
