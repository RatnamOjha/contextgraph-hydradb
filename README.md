# ContextGraph

**Give your agents the right tools. Not every tool you have.**

[Live site and interactive demo](https://contextgraph-demo.onrender.com) · [SDK quickstart](docs/SDK_QUICKSTART.md) · [Architecture](docs/SDK_ARCHITECTURE.md) · [Evaluation limits](docs/SDK_EVALUATION.md)

ContextGraph is a Python SDK and API that assembles a bounded, task-relevant set of tool definitions from larger MCP catalogs. It preserves developer-declared prerequisites and explains selected, omitted, or missing context. Your host application still chooses arguments, executes tools, and verifies answers; ContextGraph does not call an LLM or execute business tools during retrieval.

## What it does

- Discovers trusted local stdio MCP metadata with `initialize` and `tools/list`.
- Registers tool names, descriptions, JSON schemas, catalog/server ownership, and explicitly declared prerequisites.
- Retrieves a bounded set of definitions with selection reasons and dependency status.
- Offers deterministic lexical retrieval by default. Optional local dense, BM25, and hybrid modes are experimental and opt-in.
- Includes a read-only Playground with a pinned 32-tool MCP metadata snapshot and two clearly labeled synthetic business catalogs.

## Try it locally

The SDK uses a local API and a separate HydraDB store. From the repository root:

```bash
./scripts/sdk-dev.sh
```

In another terminal:

```bash
.venv/bin/python examples/basic_retrieval.py
```

This example discovers metadata from a local dummy MCP server, registers a declared refund prerequisite, and retrieves context. It does not call the discovered tools. See the [SDK quickstart](docs/SDK_QUICKSTART.md) for async and agent-adapter examples.

To run the website and legacy historical-data demo locally instead:

```bash
./scripts/dev.sh
```

Then open <http://127.0.0.1:8000>. The Playground retrieves metadata from demo catalogs. The separate legacy Olist workflow uses historical dataset rows and is not a live store integration.

## SDK example

```python
from contextgraph import ContextGraph

with ContextGraph("http://127.0.0.1:8001") as graph:
    result = graph.retrieve(
        "Check refund eligibility for order 123",
        catalog="dummy-company",
        max_tools=6,
    )
    if not result.complete:
        raise RuntimeError(f"Missing prerequisites: {result.missing_dependencies}")
    definitions = [tool.model_dump() for tool in result.tools]
    # Give definitions to your agent; your host executes its calls.
```

`add_mcp_server(...)` starts the configured local command only to discover tool metadata. Review and trust that command before running it. Catalog registration is enabled only on the opted-in loopback development service.

## Evidence and limits

One deterministic synthetic refund fixture returned the same checked answer using two fixed mock calls with either the full catalog (8 definitions; 533 estimated tool-definition tokens) or ContextGraph (2 definitions; 138 estimated tokens). These are rough serialized-definition estimates, not measured model tokens, billing, or general savings. The mock follows a fixed plan, so it does not measure autonomous agent tool-call behavior.

The repository also contains a user-reviewed retrieval pilot and assistant-authored, contract-checked evaluations. Those results do not establish broad generalization, end-to-end agent success, or production impact. Read the [local acceptance report](docs/LOCAL_RELEASE_ACCEPTANCE.md), [retrieval V2 results](docs/RETRIEVAL_V2.md), and [real-agent pilot status](docs/REAL_AGENT_BENCHMARK.md) with their limitations.

The pinned Developer Tools catalog contains real MCP metadata from specific server versions, not live connections or business records. Customer Support and E-commerce catalogs are synthetic. The Olist demo is a historical public dataset subset under CC BY-NC-SA 4.0. No private/live enterprise integration is included.

## Security and deployment scope

The SDK is not a hosted multi-tenant catalog service. Authentication, catalog ownership authorization, durable customer storage, and remote MCP transports are not implemented. The public Render site is a read-only demo; do not send it secrets, private tool definitions, or customer data. See [SDK security notes](docs/SDK_SECURITY.md).

## Tests

Run the Groq-free project, SDK, and MCP suites:

```bash
.venv/bin/python -m pip install pytest -e packages/contextgraph-sdk -e packages/contextgraph-mcp
env -u GROQ_API_KEY PYTHONPATH=. .venv/bin/python -m pytest -q tests packages/contextgraph-sdk/tests packages/contextgraph-mcp/tests --ignore=tests/test_groq_integration.py
```

HydraDB integration tests use isolated local state. See [local setup](docs/DEPLOYMENT.md) and [verified test results](docs/SDK_TEST_RESULTS.md).

## License

ContextGraph application code is MIT licensed. HydraDB and the Olist dataset are separate materials with their own licenses and terms.
