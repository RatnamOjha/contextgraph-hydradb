"""Safe, scoped registration primitives for developer-owned tool catalogs."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from .hydra import HydraClient

_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")


def catalog_fingerprint(tools: list[dict[str, Any]]) -> str:
    canonical_tools = []
    for tool in tools:
        canonical_tools.append({
            "id": tool.get("id", tool.get("key", "")),
            "name": tool.get("name", ""),
            "description": tool.get("description") or "",
            "input_schema": _decode_json(tool.get("input_schema") if tool.get("input_schema") is not None
                else tool.get("schema")),
            "output_schema": _decode_json(tool.get("output_schema")),
            "server": tool.get("server") or "",
            "provenance": tool.get("provenance") or "developer_registered",
            "prerequisites": sorted(set(tool.get("prerequisites") or [])),
        })
    canonical_tools.sort(key=lambda item: item["id"] or item["name"])
    canonical = json.dumps(canonical_tools, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _decode_json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _tool_key(catalog: str, name: str) -> str:
    return f"{catalog}.{name}"


async def _ensure_edge(db: HydraClient, source_id: int, relation: str, target_id: int) -> None:
    # Relationship MERGE is not supported by the deployed Hydra query subset.
    # This route is loopback-only, so read-before-create keeps repeated local
    # registrations idempotent without using unsupported query syntax.
    _, rows, _ = await db.query(
        f"MATCH (a {{id: $source}})-[r:{relation}]->(b {{id: $target}}) RETURN a.id LIMIT 1",
        {"source": source_id, "target": target_id})
    if not rows:
        await db.query(f"UNWIND $rows AS row CREATE (a {{id: row.source}})-[:{relation}]->(b {{id: row.target}})",
            {"rows": [{"source": source_id, "target": target_id}]})


def validate_catalog_registration(catalog: str, tools: list[dict[str, Any]],
                                  existing_tool_names: set[str] | None = None) -> list[dict[str, Any]]:
    if not _IDENTIFIER.fullmatch(catalog):
        raise ValueError("catalog must be 1–80 letters, digits, dots, underscores, or hyphens")
    if not tools or len(tools) > 200:
        raise ValueError("tools must contain between 1 and 200 definitions")
    names: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for raw in tools:
        name = raw.get("name", "")
        if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
            raise ValueError("each tool name must be a stable 1–80 character identifier")
        if name in names:
            raise ValueError(f"duplicate tool name in catalog: {name}")
        names.add(name)
        description = raw.get("description", "")
        if not isinstance(description, str) or len(description) > 4000:
            raise ValueError(f"description for {name} must be a string of at most 4000 characters")
        input_schema = raw.get("input_schema")
        output_schema = raw.get("output_schema")
        if input_schema is not None and not isinstance(input_schema, dict):
            raise ValueError(f"input_schema for {name} must be a JSON object")
        if output_schema is not None and not isinstance(output_schema, dict):
            raise ValueError(f"output_schema for {name} must be a JSON object")
        schemas = json.dumps({"input": input_schema, "output": output_schema}, separators=(",", ":"))
        if len(schemas) > 65536:
            raise ValueError(f"schemas for {name} exceed 64 KiB")
        server = raw.get("server") or catalog
        if not isinstance(server, str) or not _IDENTIFIER.fullmatch(server):
            raise ValueError(f"server for {name} must be a stable identifier")
        prerequisites = raw.get("prerequisites") if "prerequisites" in raw else None
        if prerequisites is not None and (not isinstance(prerequisites, list)
                or any(not isinstance(dep, str) for dep in prerequisites)):
            raise ValueError(f"prerequisites for {name} must be a list of tool names")
        if prerequisites is not None and (len(set(prerequisites)) != len(prerequisites) or name in prerequisites):
            raise ValueError(f"prerequisites for {name} contain duplicates or a self-reference")
        if prerequisites is not None and any(not _IDENTIFIER.fullmatch(dep) for dep in prerequisites):
            raise ValueError(f"prerequisites for {name} must be tool names in the same catalog")
        normalized.append({"name": name, "description": description, "input_schema": input_schema,
            "output_schema": output_schema, "server": server, "prerequisites": prerequisites})
    # Do not create dangling dependency edges: every prerequisite must exist in
    # this registration batch or already be present in this same catalog.
    names = {tool["name"] for tool in normalized} | (existing_tool_names or set())
    for tool in normalized:
        unresolved = [dep for dep in (tool["prerequisites"] or []) if dep not in names]
        if unresolved:
            raise ValueError(f"unknown prerequisites for {tool['name']}: {', '.join(unresolved)}")
    return sorted(normalized, key=lambda tool: tool["name"])


async def register_catalog_tools(db: HydraClient, catalog: str, raw_tools: list[dict[str, Any]]) -> dict[str, Any]:
    _, existing_rows, _ = await db.query(
        "MATCH (t:Tool {catalog: $catalog}) RETURN t.key AS key,t.name AS name,t.description AS description,"
        "t.input_schema AS input_schema,t.schema AS schema,t.output_schema AS output_schema,t.server AS server,"
        "t.provenance AS provenance ORDER BY t.key LIMIT 201", {"catalog": catalog})
    if len(existing_rows) > 200:
        raise ValueError("catalog exceeds the 200-tool registration bound")
    existing = [dict(zip(["key", "name", "description", "input_schema", "schema", "output_schema", "server", "provenance"], row))
        for row in existing_rows]
    existing_by_key = {str(row["key"]): row for row in existing if row.get("key") is not None}
    existing_by_name = {str(row.get("name") or str(key).split(".", 1)[-1]): row
        for key, row in existing_by_key.items()}
    existing_names = set(existing_by_name)
    tools = validate_catalog_registration(catalog, raw_tools, existing_names)
    raw_by_name = {raw["name"]: raw for raw in raw_tools}
    for tool in tools:
        raw = raw_by_name[tool["name"]]
        previous = existing_by_name.get(tool["name"])
        if previous is None:
            continue
        if "description" not in raw:
            tool["description"] = previous.get("description") or ""
        if "input_schema" not in raw:
            stored_schema = previous.get("input_schema")
            tool["input_schema"] = _decode_json(stored_schema if stored_schema is not None
                else previous.get("schema"))
        if "output_schema" not in raw:
            tool["output_schema"] = _decode_json(previous.get("output_schema"))
        if "server" not in raw:
            stored_server = str(previous.get("server") or catalog)
            tool["server"] = stored_server[len(catalog) + 1:] if stored_server.startswith(catalog + ".") else stored_server
    catalog_id = HydraClient.id_for("Catalog", catalog)
    await db.query("UNWIND $rows AS row MERGE (c {id: row.id}) SET c:Catalog, c.key=row.catalog, c.name=row.catalog",
        {"rows": [{"id": catalog_id, "catalog": catalog}]})
    prepared: list[tuple[dict[str, Any], str, int]] = []
    for tool in tools:
        key = _tool_key(catalog, tool["name"])
        tool_id = HydraClient.id_for("Tool", key)
        server_key = f"{catalog}.{tool['server']}"
        server_id = HydraClient.id_for("MCPServer", server_key)
        encoded_input = json.dumps(tool["input_schema"], sort_keys=True, separators=(",", ":")) if tool["input_schema"] is not None else None
        encoded_output = json.dumps(tool["output_schema"], sort_keys=True, separators=(",", ":")) if tool["output_schema"] is not None else None
        assignments = ["t:Tool", "t.key=row.key", "t.name=row.name", "t.description=row.description",
            "t.server=row.server", "t.catalog=row.catalog", "t.provenance=row.provenance"]
        row = {"tool_id": tool_id, "key": key, "name": tool["name"], "description": tool["description"],
            "server": server_key, "catalog": catalog,
            "provenance": "developer_registered"}
        if encoded_input is not None:
            assignments.extend(["t.schema=row.input_schema", "t.input_schema=row.input_schema"])
            row["input_schema"] = encoded_input
        if encoded_output is not None:
            assignments.append("t.output_schema=row.output_schema")
            row["output_schema"] = encoded_output
        await db.query(
            "UNWIND $rows AS row MERGE (t {id: row.tool_id}) SET " + ", ".join(assignments),
            {"rows": [row]})
        removals = []
        if encoded_input is None:
            removals.extend(["t.schema", "t.input_schema"])
        if encoded_output is None:
            removals.append("t.output_schema")
        if removals:
            await db.query(f"MATCH (t:Tool {{id: $id}}) REMOVE {', '.join(removals)}", {"id": tool_id})
        await db.query("UNWIND $rows AS row MERGE (s {id: row.id}) SET s:MCPServer, s.key=row.server, s.name=row.server, s.catalog=row.catalog",
            {"rows": [{"id": server_id, "server": server_key, "catalog": catalog}]})
        await _ensure_edge(db, tool_id, "IN_CATALOG", catalog_id)
        # A tool may be reassigned to another MCP server on refresh. Reconcile
        # the relationship from graph state, since _ensure_edge alone would
        # leave its old PROVIDED_BY edge behind.
        _, provider_rows, _ = await db.query(
            "MATCH (t:Tool {id: $id})-[:PROVIDED_BY]->(s:MCPServer) RETURN s.id AS id LIMIT 201",
            {"id": tool_id})
        provider_ids = [int(row[0]) for row in provider_rows if row and row[0] is not None]
        if provider_ids != [server_id]:
            if provider_rows:
                await db.query("MATCH (t:Tool {id: $id})-[r:PROVIDED_BY]->() DELETE r", {"id": tool_id})
            await _ensure_edge(db, tool_id, "PROVIDED_BY", server_id)
        _, provider_readback, _ = await db.query(
            "MATCH (t:Tool {id: $id})-[:PROVIDED_BY]->(s:MCPServer) RETURN s.id AS id LIMIT 201",
            {"id": tool_id})
        readback_ids = [int(row[0]) for row in provider_readback if row and row[0] is not None]
        if readback_ids != [server_id]:
            raise RuntimeError(f"PROVIDED_BY readback mismatch for {key}: expected one current server edge")
        prepared.append((tool, key, tool_id))
    # Nodes are upserted before relationships so prerequisites may appear in
    # any order within the registration batch.
    for tool, key, tool_id in prepared:
        # Only an explicitly supplied list changes edges. Missing prerequisites
        # preserve existing edges on refresh; new tools have none by default.
        if tool["prerequisites"] is None:
            continue
        await db.query("MATCH (t:Tool {id: $id})-[r:DEPENDS_ON]->() DELETE r", {"id": tool_id})
        for prerequisite in tool["prerequisites"]:
            dep_key = _tool_key(catalog, prerequisite)
            dep_id = HydraClient.id_for("Tool", dep_key)
            await _ensure_edge(db, tool_id, "DEPENDS_ON", dep_id)

    # Finalize the fingerprint from the *effective graph state*, including
    # untouched tools and dependency edges that were preserved on refresh.
    _, effective_rows, _ = await db.query(
        "MATCH (t:Tool {catalog: $catalog}) RETURN t.key AS key,t.name AS name,t.description AS description,"
        "t.input_schema AS input_schema,t.schema AS schema,t.output_schema AS output_schema,t.server AS server,"
        "t.provenance AS provenance ORDER BY t.key LIMIT 201", {"catalog": catalog})
    if len(effective_rows) > 200:
        raise ValueError("catalog exceeds the 200-tool registration bound")
    effective = [dict(zip(["key", "name", "description", "input_schema", "schema", "output_schema", "server", "provenance"], row))
        for row in effective_rows]
    _, effective_dependency_rows, _ = await db.query(
        "MATCH (a:Tool {catalog: $catalog})-[:DEPENDS_ON]->(b:Tool) "
        "RETURN a.key AS source,b.key AS target LIMIT 20001", {"catalog": catalog})
    if len(effective_dependency_rows) > 20000:
        raise ValueError("catalog exceeds the 20000-edge fingerprint bound")
    effective_dependencies: dict[str, list[str]] = {}
    for source, target in effective_dependency_rows:
        if source and target:
            effective_dependencies.setdefault(str(source), []).append(str(target))
    for row in effective:
        row["prerequisites"] = sorted(set(effective_dependencies.get(str(row.get("key")), [])))
    fingerprint = catalog_fingerprint(effective)
    version = fingerprint[:16]
    await db.query("UNWIND $rows AS row MERGE (c {id: row.id}) SET c:Catalog, c.key=row.catalog, c.name=row.catalog, c.fingerprint=row.fingerprint, c.version=row.version",
        {"rows": [{"id": catalog_id, "catalog": catalog, "fingerprint": fingerprint, "version": version}]})
    await db.query("MATCH (t:Tool {catalog: $catalog}) SET t.catalog_version=$version,t.catalog_fingerprint=$fingerprint",
        {"catalog": catalog, "version": version, "fingerprint": fingerprint})
    return {"catalog": catalog, "catalog_version": version, "fingerprint": fingerprint,
        "registered": [{"id": _tool_key(catalog, tool["name"]), "name": tool["name"],
            "server": tool["server"], "prerequisites": sorted(set(effective_dependencies.get(_tool_key(catalog, tool["name"]), [])))}
            for tool in tools]}


async def replace_catalog_conditional_dependencies(db: HydraClient, catalog: str,
        relations: list[dict[str, str]]) -> dict[str, Any]:
    """Replace explicitly conditional prerequisite relations for one local catalog."""
    if not _IDENTIFIER.fullmatch(catalog):
        raise ValueError("catalog must be a stable identifier")
    normalized=[]; seen=set()
    # HydraDB's current mutation subset permits batched CREATE only for a
    # fixed relationship type without properties. Encode the supported
    # condition in the relationship type so it remains explicit in storage.
    relation_type="CONDITIONAL_DEPENDS_ON_CONTEXT7_LIBRARY_ID_MISSING"
    for relation in relations:
        source=relation.get("source_tool_id",""); target=relation.get("required_tool_id","")
        condition=relation.get("condition","")
        if not source.startswith(catalog+".") or not target.startswith(catalog+"."):
            raise ValueError("conditional prerequisite tools must belong to the selected catalog")
        if condition != "context7_library_id_missing":
            raise ValueError("unsupported conditional prerequisite condition")
        pair=(source,target)
        if pair in seen: raise ValueError("duplicate conditional prerequisite")
        seen.add(pair); normalized.append({"source":source,"target":target,"condition":condition})
    keys=sorted({x for row in normalized for x in (row["source"],row["target"])})
    # The hosted HydraDB query subset only supports one-hop relationship
    # mutations outside batch UNWIND. Resolve node existence by ID first,
    # then issue a separate one-hop relationship mutation per edge.
    for key in keys:
        tool_id=HydraClient.id_for("Tool",key)
        _,found,_=await db.query("MATCH (t:Tool {id:$id}) RETURN t.key AS key LIMIT 2",{"id":tool_id})
        if len(found)!=1 or not found[0] or str(found[0][0])!=key:
            raise ValueError("conditional prerequisite references an unknown catalog tool: "+key)
    sources=sorted({row["source"] for row in normalized})
    for source in sources:
        await db.query(f"MATCH (t:Tool {{id:$id}})-[r:{relation_type}]->() DELETE r",
            {"id":HydraClient.id_for("Tool",source)})
    if normalized:
        await db.query(f"UNWIND $rows AS row CREATE (a {{id: row.source}})-[:{relation_type}]->(b {{id: row.target}})",
            {"rows":[{"source":HydraClient.id_for("Tool",r["source"]),
                      "target":HydraClient.id_for("Tool",r["target"])} for r in normalized]})
    _,readback,_=await db.query(f"MATCH (a:Tool {{catalog:$catalog}})-[:{relation_type}]->(b:Tool {{catalog:$catalog}}) "
        "RETURN a.key AS source,b.key AS target ORDER BY a.key,b.key LIMIT 1000",{"catalog":catalog})
    actual=sorted((str(a),str(b),"context7_library_id_missing") for a,b in readback)
    expected=sorted((r["source"],r["target"],r["condition"]) for r in normalized)
    if actual != expected:
        raise RuntimeError("conditional prerequisite readback does not match the submitted catalog state")
    return {"catalog":catalog,"conditional_dependencies":[{"source_tool_id":a,"required_tool_id":b,"condition":c} for a,b,c in actual],"count":len(actual)}
