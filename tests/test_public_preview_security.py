"""Public-preview endpoints must not expose graph writes or paid model calls."""
from fastapi.testclient import TestClient
import pytest

from backend.app import app
from backend.fixtures import TASKS


@pytest.fixture
def preview_client(monkeypatch):
    monkeypatch.setenv("CONTEXTGRAPH_PUBLIC_PREVIEW", "true")
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("RENDER_SERVICE_ID", raising=False)
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize(("method", "path", "payload"), [
    ("post", "/api/seed", {"catalog_size": 20, "reset": True}),
    ("post", "/api/evaluate", {"catalog_size": 20, "iterations": 1}),
    ("post", "/api/evaluate/agent", {"cases": 1}),
    ("post", "/api/learning/demo", None),
    ("post", "/api/learning/agent-demo", None),
    ("post", "/api/learning/rollback/12", None),
    ("post", "/api/v1/catalogs/demo/tools", {"tools": [{"name": "test_tool"}]}),
    ("post", "/api/v1/catalogs/demo/conditional-dependencies", {"relations": []}),
])
def test_public_preview_blocks_graph_mutations_and_paid_calls_before_work(preview_client, monkeypatch, method, path, payload):
    async def forbidden_hydra(*_args, **_kwargs):
        raise AssertionError("restricted route reached HydraDB")

    monkeypatch.setattr("backend.app.db.query", forbidden_hydra)
    response = getattr(preview_client, method)(path, json=payload) if payload is not None else getattr(preview_client, method)(path)
    assert response.status_code == 403


def test_public_preview_blocks_agent_mode_on_synthetic_and_historical_tasks(preview_client):
    synthetic = preview_client.post("/api/run", json={
        "task": TASKS["refund"]["task"], "method": "graph", "execution_mode": "agent"})
    historical = preview_client.post("/api/run", json={
        "task": "Read order 0123456789abcdef0123456789abcdef", "method": "full", "execution_mode": "agent"})
    assert synthetic.status_code == historical.status_code == 403


def test_public_preview_keeps_synthetic_fixture_demo_read_only(preview_client, monkeypatch):
    async def unexpected_write(*_args, **_kwargs):
        raise AssertionError("public-preview fixture path attempted to persist an execution trace")

    monkeypatch.setattr("backend.app.record_execution", unexpected_write)
    response = preview_client.post("/api/run", json={
        "task": TASKS["refund"]["task"], "method": "full", "execution_mode": "fixture"})
    assert response.status_code == 200
    body = response.json()
    assert body["execution_mode"] == "fixture"
    assert body["metrics"]["task_success"] is True


def test_render_runtime_is_public_preview_even_without_explicit_flag(monkeypatch):
    from backend.app import _is_public_preview

    monkeypatch.delenv("CONTEXTGRAPH_PUBLIC_PREVIEW", raising=False)
    monkeypatch.setenv("RENDER_SERVICE_ID", "srv-test")
    assert _is_public_preview() is True


def test_loopback_bootstrap_can_still_seed_dedicated_render_demo(monkeypatch):
    monkeypatch.setenv("RENDER_SERVICE_ID", "srv-test")
    monkeypatch.setenv("CONTEXTGRAPH_BOOTSTRAP_TOKEN", "ephemeral-test-token")
    monkeypatch.delenv("CONTEXTGRAPH_PUBLIC_PREVIEW", raising=False)

    async def fake_seed(_db, size, reset=True, catalog_scope="combined"):
        return {"seeded": size, "catalog_scope": catalog_scope}

    monkeypatch.setattr("backend.app.seed_catalog", fake_seed)
    internal_client = TestClient(app, client=("127.0.0.1", 43210))
    response = internal_client.post("/api/seed", json={"catalog_size": 20, "reset": True},
        headers={"Authorization": "Bearer ephemeral-test-token"})
    assert response.status_code == 200
    assert response.json()["status"] == "seeded"


def test_public_preview_loopback_request_without_ephemeral_bootstrap_token_is_denied(monkeypatch):
    monkeypatch.setenv("RENDER_SERVICE_ID", "srv-test")
    monkeypatch.delenv("CONTEXTGRAPH_BOOTSTRAP_TOKEN", raising=False)
    client = TestClient(app, client=("127.0.0.1", 43210))
    response = client.post("/api/seed", json={"catalog_size": 20, "reset": True})
    assert response.status_code == 403
