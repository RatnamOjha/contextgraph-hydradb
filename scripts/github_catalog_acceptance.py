#!/usr/bin/env python3
"""Smoke-test all registered GitHub catalog capabilities against local API."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
SET_PATH = ROOT / "data/acceptance/github-tool-development-set.json"
OUT = ROOT / "results/retrieval-reliability/github-tool-development"


def parse_schema(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        value = json.loads(value)
    return value if isinstance(value, dict) else {}


def main() -> None:
    base = os.getenv("CONTEXTGRAPH_API", "http://127.0.0.1:8001").rstrip("/")
    development = json.loads(SET_PATH.read_text())
    catalog = development["catalog"]
    expected_ids = {f"{catalog}.github.{case['tool']}" for case in development["cases"]}
    if len(expected_ids) != 22 or len(development["cases"]) != 22:
        raise RuntimeError("The marked development set must cover exactly 22 distinct tools")

    rows: list[dict[str, Any]] = []
    retrieval_failures: list[dict[str, Any]] = []
    with httpx.Client(base_url=base, timeout=30) as client:
        health_response = client.get("/api/health")
        health_response.raise_for_status()
        tools_response = client.get("/api/tools")
        tools_response.raise_for_status()
        all_rows = tools_response.json().get("tools", [])
        registered = [row for row in all_rows if row.get("catalog") == catalog]
        ids = {row.get("key") for row in registered}
        if ids != expected_ids:
            raise RuntimeError(f"Catalog ID mismatch; expected 22 IDs, found {len(ids)}")

        schema_results = []
        for tool in registered:
            schema = parse_schema(tool.get("schema"))
            props = schema.get("properties", {})
            required = schema.get("required", [])
            valid = schema.get("type") == "object" and isinstance(props, dict) and bool(props)
            valid = valid and set(required) <= set(props)
            schema_results.append({"tool_id": tool["key"], "schema_present": bool(schema),
                "schema_shape_valid": valid, "property_count": len(props),
                "required_fields": required, "output_schema_present": bool(tool.get("output_schema")),
                "provenance": tool.get("provenance"),
                "execution_status": tool.get("execution_status"),
                "server": tool.get("server")})

        for case in development["cases"]:
            expected = f"{catalog}.github.{case['tool']}"
            started = time.perf_counter()
            response = client.post(f"/api/v1/catalogs/{catalog}/retrieve", json={
                "task": case["task"], "max_tools": development["max_tools"], "strategy": "static"})
            elapsed_ms = (time.perf_counter() - started) * 1000
            response.raise_for_status()
            payload = response.json()
            selected = [node["id"] for node in payload.get("nodes", []) if node.get("type") == "Tool"]
            foreign = [tool_id for tool_id in selected if not tool_id.startswith(catalog + ".")]
            if foreign:
                raise RuntimeError(f"Catalog isolation violation: {foreign}")
            passed = expected in selected
            row = {"case_id": case["tool"], "task": case["task"], "expected_tool_id": expected,
                "selected_tool_ids": selected, "expected_selected": passed,
                "extra_selected_tool_ids": [tool_id for tool_id in selected if tool_id != expected],
                "complete_dependency_context": payload.get("complete"),
                "missing_dependencies": payload.get("missing_dependencies", []),
                "selection_reason": next((node.get("metadata", {}).get("why", [])
                    for node in payload.get("nodes", []) if node.get("id") == expected), []),
                "latency_ms_http_plus_hydradb": round(elapsed_ms, 3)}
            if not passed:
                row["failure_reason"] = (
                    "Expected tool absent from returned candidates; this API response does not expose "
                    "unselected candidate scores or traversal stages."
                )
                retrieval_failures.append(row)
            rows.append(row)

        missing_catalog = client.post("/api/v1/catalogs/not-a-real-catalog/retrieve", json={
            "task": "Find useful tools for a repository task", "max_tools": 8, "strategy": "static"})
        isolation_404 = missing_catalog.status_code == 404

    schema_ok = sum(row["schema_shape_valid"] for row in schema_results)
    output_schema_present = sum(row["output_schema_present"] for row in schema_results)
    retrieval_ok = sum(row["expected_selected"] for row in rows)
    report = {
        "dataset_status": development["dataset_status"],
        "catalog": catalog,
        "api_base": base,
        "api_health": health_response.json(),
        "registered_tool_count": len(registered),
        "all_registered_tools_in_expected_catalog": all(row.get("catalog") == catalog for row in registered),
        "all_tools_metadata_only": all(row.get("execution_status") == "metadata_only" for row in registered),
        "catalog_isolation_unknown_catalog_404": isolation_404,
        "schema_presence_validity": {"input_schemas_present": len(schema_results),
            "valid_object_schemas": schema_ok,
            "output_schemas_present": output_schema_present,
            "note": "No original tools/list snapshot is stored here, so exact source-to-registry schema equality cannot be checked."},
        "retrieval": {"passed": retrieval_ok, "total": len(rows),
            "recall_on_hand_authored_development_set": retrieval_ok / max(1, len(rows)),
            "overselected_extra_tool_total": sum(len(row["extra_selected_tool_ids"]) for row in rows),
            "failures": retrieval_failures},
        "schema_details": schema_results,
        "per_tool_results": rows,
        "limitations": [
            "Prompts are hand-authored development coverage, not a held-out or human-independent evaluation set.",
            "All routes are retrieval-only; no GitHub function was called and no answer correctness is measured.",
            "Metadata-only catalog status and catalog isolation do not prove the token's GitHub permission scopes.",
            "Registered input-schema shape is checked; without the original tools/list snapshot, exact schema preservation is unverified.",
            "The API exposes no candidate scores for unselected tools, so misses are reported without attributing them to candidate generation versus ranking.",
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "raw.json").write_text(json.dumps({"per_tool_results": rows,
        "schema_details": schema_results}, indent=2) + "\n")
    (OUT / "aggregate.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"output_dir": str(OUT), "aggregate": report["retrieval"],
        "schema_presence_validity": report["schema_presence_validity"],
        "tool_registration_count": len(registered), "metadata_only_count": sum(
            row["execution_status"] == "metadata_only" for row in schema_results)}, indent=2))
    if schema_ok != 22 or retrieval_ok != 22 or not isolation_404:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
