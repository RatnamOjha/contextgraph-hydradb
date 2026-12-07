# Public website build notes

ContextGraph now opens on a business-agnostic product story. The existing static pages and API-backed workspace remain in the same vanilla HTML/CSS/JavaScript app. The homepage describes the actual product boundary: ContextGraph selects tool metadata and resolves declared dependencies; the caller's agent host performs tool execution.

## Public story

- Hero with the requested positioning and an original catalog-to-focused-set SVG/CSS illustration.
- Qualified single-fixture evidence: 8 definitions / 533 estimated tool-context tokens versus 2 / 138; both fixed workflows produced the same checked answer. The 74.1% figure is labeled as a local estimate, not provider usage or cost savings.
- Accessible interactive five-beat walkthrough instead of an unverified MP4; an approximately 70-second narration script is in [PRODUCT_DEMO_NARRATION.md](PRODUCT_DEMO_NARRATION.md).
- Three-stage connection/retrieval/resolution explanation and real declared hard and conditional relationships from the local demo catalogs.
- Four keyboard-operable business sample tabs, each labeled as illustrative rather than an active integration.
- SDK snippet aligned with `ContextGraph.retrieve`; it explains that the host retains execution and authorization responsibility.

## Preserved workspace

The Playground still calls the existing retrieval API and supports its three catalogs, static and optional dense modes, dependency graph, missing dependency reporting, serialized tool detail and token estimate. The historical Olist workflow, Graph Explorer, Learning Lab, registry, evaluation view and documentation remain available through the existing workspace navigation. No API, SDK retrieval, graph semantic, Olist, Render or deployment configuration was changed.

## Verification

```sh
node --check web/app.js
env -u GROQ_API_KEY PYTHONPATH=. .venv/bin/python -m pytest -q tests/test_frontend_product.py
npx --yes html-validate@10 web/index.html
env -u GROQ_API_KEY PYTHONPATH=. .venv/bin/python -m pytest -q tests packages/contextgraph-sdk/tests packages/contextgraph-mcp/tests --ignore=tests/test_groq_integration.py
```

All four commands passed after the final markup corrections; the full Groq-free suite reported **118 passed** (including 6 frontend tests). Manual local HTTP smoke checks returned 200 for the homepage, its JavaScript/CSS assets, and the catalog-list API. Catalog switching exercised all three API examples. A support task returned the actual two-tool dependency-complete route at 138 estimated tokens. The local deterministic Olist fixture route returned an evidence-grounded `SUCCESS` result with one tool call.

Responsive CSS was authored for 375, 768, 1280 and 1536 pixel layouts with a compact mobile menu, keyboard focus, tab arrow-key behavior, and reduced-motion rules. **Visual layout and screenshot inspection remain unverified**: the CUA browser host reported unavailable, and its Chrome window selection failed. No desktop or mobile screenshots are included.

No MP4 was generated; see the rendering blocker and narration in [PRODUCT_DEMO_NARRATION.md](PRODUCT_DEMO_NARRATION.md). No third-party voice provider, paid media service, or robotic voice was used.

## Local startup

From the repository root:

```sh
./scripts/dev.sh
open http://127.0.0.1:8000
```

This starts the existing Playground and seeded local demo services. The local SDK API is available separately with `./scripts/sdk-dev.sh` at `http://127.0.0.1:8001`.
