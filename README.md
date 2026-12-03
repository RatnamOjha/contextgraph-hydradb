# ContextGraph

**Give your agents the right tools. Not every tool you have.**

ContextGraph is a Python SDK and API for retrieving task-relevant tool definitions from growing catalogs. It keeps catalog boundaries explicit, expands declared prerequisites, and explains selected or missing context. The host application's agent runtime executes tools; ContextGraph does not execute business operations or call an LLM during retrieval.

## Why it exists

Agents often receive a large catalog even when a task needs only a few capabilities. ContextGraph returns a bounded selection and preserves declared relationships such as `check_refund → get_order`. This makes the selected context inspectable. It does not establish that fewer tools improve end-to-end task success; that requires separate evaluation.

## How retrieval works

```mermaid
flowchart LR
  Task --> SDK[ContextGraph Python SDK / API]
  SDK --> Rank[Static retrieval by default]
  SDK -. explicit opt-in .-> V2[Local dense, BM25 or hybrid retrieval]
  Rank --> Graph[Catalog-scoped prerequisite expansion]
  V2 --> Graph
  Graph --> Result[Selected tools, reasons, edges, missing prerequisites]
  Result --> Host[Your existing agent runtime]
  Host --> Exec[Host executes tools]
```

Static retrieval remains the SDK default. Experimental retrieval v2 can be selected explicitly with `strategy="v2"`; it uses a local FastEmbed model, has a cold-start download/load cost, and has not been shown to outperform static retrieval consistently on independently authored evaluations. The v2 `known_tool_ids`, `exclude_tool_ids`, catalog scope, traversal bound, and completeness reporting remain available. Context7's library resolver is a conditional prerequisite: it is needed when a library ID is absent and can be skipped when the task already supplies one.

## Quickstart

The current SDK is a client to the ContextGraph API backed by HydraDB; it is **not a standalone embedded database**. For isolated local SDK work, start its loopback-only backend and separate HydraDB store:

```bash
./scripts/sdk-dev.sh
```

In another terminal, run the read-only dummy MCP example:

```bash
.venv/bin/python examples/basic_retrieval.py
```

The script discovers tool metadata from the local dummy MCP server, registers a custom capability and declared prerequisite, and retrieves the bounded result. It does not execute the discovered business tools. See [SDK quickstart](docs/SDK_QUICKSTART.md) for async, adapter, and evaluation examples, and [SDK API](docs/SDK_API.md) for supported interfaces.

To run the existing Olist historical-data demo instead:

```bash
./scripts/dev.sh
```

Open <http://127.0.0.1:8000>. The main Playground uses read-only, explicitly labeled catalog fixtures. The legacy Olist execution demo remains available inside its expandable panel. The Groq agent path is separate and is not used for retrieval Playground requests.

For local dense retrieval, install the optional research dependencies in your environment:

```bash
.venv/bin/pip install -r requirements-retrieval-v2.txt
```

The first dense request downloads/loads the local embedding model. This is not a paid embedding API. Dense modes remain optional and are unavailable until that dependency is installed.

## Use the SDK with an existing agent

```python
from contextgraph import ContextGraph

with ContextGraph("http://127.0.0.1:8001") as graph:
    result = graph.retrieve(
        "Check refund eligibility for order 123",
        catalog="dummy-company",
        max_tools=6,
    )
    if not result.complete:
        raise RuntimeError(f"Missing declared prerequisites: {result.missing_dependencies}")
    definitions = [tool.model_dump() for tool in result.tools]
    # Pass definitions to your existing agent; your host executes its calls.
```

`ContextGraph.add_mcp_server(...)` starts a trusted stdio MCP command only to perform the MCP initialization and `tools/list` metadata exchange. It does not call the discovered tools. Use `register_tools(catalog, definitions)` for Python or business capabilities, including descriptions, JSON schemas, server ownership and declared prerequisites. Registration writes are enabled only on the explicitly opted-in loopback SDK development service. See [security notes](docs/SDK_SECURITY.md).

The demo catalog selector provides three examples using the same generic retrieval functions: Developer Tools (32 real tool definitions from a pinned MCP `initialize`/`tools/list` snapshot; no live server), E-commerce Intelligence (synthetic), and Customer Support (synthetic). No tool was executed during metadata capture. Provenance and package versions are in [the catalog fixture note](backend/data/demo-catalogs/README.md). The business examples do not connect to real businesses, and none of these examples write to the shared production graph.

## Product and deployment boundaries

The Python SDK is the primary integration; the optional MCP adapter lets an MCP host request catalog context through the API. Both require a running ContextGraph API and HydraDB. ContextGraph returns definitions and relationship explanations; your runtime owns tool execution, credentials, authorization and side-effect policy. Authenticated tenant ownership, durable hosted customer catalogs, remote MCP transports, OpenAPI ingestion and package publication are not implemented.

The public Render service remains the existing Olist demo deployment. Demo fixture retrieval is read-only and does not mutate its shared graph. The bundled Olist data is a historical, non-commercial demo subset, not a live store; its license is CC BY-NC-SA 4.0. See [data attribution](data/README.md). No production-deployment or commercial-use claim is made here.

## Evaluation and limitations

The repository preserves a user-reviewed 16-task pilot and assistant-authored, contract-checked retrieval-v2 development/holdout measurements. These labels are not independently human authored, and results do not establish end-to-end agent success, broad generalization, billing savings or production impact. Retrieval-v2's inspected holdout is diagnostic only; do not use it to tune and claim fresh generalization. Read the [retrieval-v2 report](docs/RETRIEVAL_V2.md), [failure analysis](docs/RETRIEVAL_FAILURE_ANALYSIS.md), [SDK evaluation](docs/SDK_EVALUATION.md) and [stored result checksums](results/retrieval-v2/SHA256SUMS) with their scope statements.

Feedback learning remains experimental. Existing graph-learning evidence compares controlled retrieval filters and isolated mutation experiments; it is not autonomous dependency discovery. The Olist refund policy is simulated. The public Render free-tier filesystem is ephemeral across instance replacement. No verified customer deployment or adoption is claimed.

## Tests

Run the Groq-free test suites:

```bash
.venv/bin/python -m pip install pytest -e packages/contextgraph-sdk -e packages/contextgraph-mcp
env -u GROQ_API_KEY PYTHONPATH=. .venv/bin/python -m pytest -q tests packages/contextgraph-sdk/tests packages/contextgraph-mcp/tests --ignore=tests/test_groq_integration.py
```

HydraDB integration tests start or use an isolated local graph as configured by the test suite. They do not target the production graph. See [deployment and local setup](docs/DEPLOYMENT.md) and [current verified test results](docs/SDK_TEST_RESULTS.md).

## License

ContextGraph application code is MIT licensed. Olist data and HydraDB are separate materials with their own licenses; see their respective upstream documentation.
