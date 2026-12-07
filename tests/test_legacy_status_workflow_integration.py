"""Status workflow regression against a seeded, isolated local API.

Set CONTEXTGRAPH_TEST_API_BASE_URL to a disposable `scripts/dev.sh` instance.
The normal unit-test run skips this integration check when no server is configured.
"""
from __future__ import annotations

import json
import os
import urllib.request

import pytest


BASE_URL = os.getenv("CONTEXTGRAPH_TEST_API_BASE_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(
    not BASE_URL,
    reason="Set CONTEXTGRAPH_TEST_API_BASE_URL to a seeded isolated ContextGraph API",
)


def _get(path: str) -> dict:
    with urllib.request.urlopen(f"{BASE_URL}{path}", timeout=15) as response:
        assert response.status == 200
        return json.loads(response.read())


def test_seeded_legacy_order_status_task_uses_dataset_workflow():
    ready = _get("/api/ready")
    assert ready["ok"] is True

    orders = _get("/api/orders?limit=1")["orders"]
    assert orders
    order = orders[0]
    task = f"What is the status of this order? Order {order['order_id']}."
    body = json.dumps({
        "task": task,
        "method": "graph",
        "execution_mode": "fixture",
        "catalog_size": 100,
    }).encode()
    request = urllib.request.Request(
        f"{BASE_URL}/api/run",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        assert response.status == 200
        result = json.loads(response.read())

    selected = {tool["key"] for tool in result["selected_tools"]}
    called = set(result["execution"]["tools_called"])
    assert result["outcome"]["code"] == "SUCCESS", result
    assert "order.details" in selected
    assert called == {"order.details"}
    assert f"Order status: {order['status']}" in result["answer"]
