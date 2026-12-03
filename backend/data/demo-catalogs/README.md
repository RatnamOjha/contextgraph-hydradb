# Playground catalog provenance

`developer-tools.json` is a fixed, read-only snapshot of 32 MCP tool definitions discovered on 2026-12-03 from these pinned stdio servers:

- `@modelcontextprotocol/server-filesystem@2.4.1`
- `mcp-server-git==2026.11.27`
- `@upstash/context7-mcp@4.9.1`

Discovery used MCP `initialize` and `tools/list` only. No filesystem, Git, documentation-query, or other business tool was called. The Context7 resolver edge is recorded as a conditional rule: the resolver is required only when a valid library ID is absent. The fixture does not launch a server, contains no service credentials, and is not a live integration. `scripts/import_external_eval_catalog.py` documents how the same pinned metadata can be rediscovered into an isolated local SDK catalog.

The E-commerce Intelligence and Customer Support examples are separately defined synthetic metadata in `backend/demo_catalogs.py`; neither is connected to a store, CRM, or business data source.
