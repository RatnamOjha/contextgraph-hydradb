# ContextGraph: three-minute interview demo

Use the locally running app and the Playground's **Developer Tools** snapshot. It contains real MCP `tools/list` metadata for pinned Filesystem, Git and Context7 servers; capture called only `initialize` and `tools/list`. No business tool, Groq, production graph write, or customer data is used.

## Start locally

Terminal 1, from the repository root:

```bash
./scripts/dev.sh
```

Terminal 2, open the UI:

```bash
open http://127.0.0.1:8000
```

The first command starts the existing Olist demo API and HydraDB. If HydraDB reports `503`, follow [local development troubleshooting](DEPLOYMENT.md); the dashboard does not run as a static-only frontend.

## Walkthrough

**0:00–0:30 — Problem.** Agent catalogs grow, while each task needs only a subset of tool definitions. Sending a whole catalog creates avoidable context overhead.

**0:30–1:00 — Product.** ContextGraph is a Python SDK and API that retrieves task-relevant tool metadata, preserves declared prerequisites, and reports why tools were selected or what is missing. The host application still owns tool execution.

**1:00–2:00 — Playground.** Select **Developer Tools**, then run “Find the documentation for React hooks.” Compare the full catalog with the retrieved subset, open the graph, and expand a tool to see its selection reason and schema. Switch to E-commerce Intelligence or Customer Support to see separately labeled synthetic capabilities.

**2:00–2:30 — Conditional dependency.** In Developer Tools, run a Context7 docs question without a library identifier. The captured metadata is paired with a separately declared contract rule: `query-docs` needs the resolver only when the task lacks a library ID. Add `/facebook/react` to the task and run again. The resolver is omitted for the supplied ID. These are retrieval demonstrations over the pinned metadata snapshot, not live Context7 calls.

**2:30–3:00 — Architecture and tradeoffs.** The SDK uses a running API/HydraDB service. Static retrieval is the stable default; dense/BM25/hybrid retrieval is experimental and opt-in. Explain that prerequisites are declared metadata, token counts estimate tool definitions only, and the preserved small assistant-authored evaluations do not prove broad task success or cost savings.

## Fallback

The Playground's versioned read-only catalog fixtures are the fallback when local MCP servers are unavailable. Their provenance is displayed in the interface. The expandable historical Olist workflow is a separate legacy demo; use deterministic fixture mode there for reproducible data-backed outputs. Avoid the real-agent control unless separately authorized and configured.
