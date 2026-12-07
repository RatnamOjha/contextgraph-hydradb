# Public website build notes

ContextGraph now opens on a business-agnostic product story. The existing static pages and API-backed workspace remain in the same vanilla HTML/CSS/JavaScript app. The homepage describes the actual product boundary: ContextGraph selects tool metadata and resolves declared dependencies; the caller's agent host performs tool execution.

## Public story

- Hero with the requested positioning and an original catalog-to-focused-set SVG/CSS illustration.
- Qualified single-fixture evidence: 8 definitions / 533 estimated tool-context tokens versus 2 / 138; both fixed workflows produced the same checked answer. The 74.1% figure is labeled as a local estimate, not provider usage or cost savings.
- Accessible interactive five-beat walkthrough instead of an unverified MP4; an approximately 70-second narration script is in [PRODUCT_DEMO_NARRATION.md](PRODUCT_DEMO_NARRATION.md).
- Three-stage connection/retrieval/resolution explanation and real declared hard and conditional relationships from the local demo catalogs.
- Final visual polish reduces public section spacing by about 21%, shortens the hero for standard laptop heights, strengthens walkthrough graph and caption contrast, and includes an interactive sample of the registered Context7 conditional dependency.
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

The final visual-polish pass passed the frontend product checks, HTML validation, JavaScript syntax check, and `git diff --check`. The full Groq-free project, SDK, and MCP suite reported **120 passed**. Local HTTP smoke checks returned 200 for the homepage, JavaScript/CSS assets, catalog listing, and retrieval for the support, e-commerce, and developer-tools catalogs. The support task returned the two-tool dependency-complete route at 138 estimated tokens. The Context7 API check showed the conditional prerequisite edge when no library ID was given and no such edge when `/facebook/react` was supplied; the resolver can still appear as an independently ranked candidate. The legacy `/api/run` 503 was reproduced against an existing unseeded local API: its catalog had no executable tools and its task/skill routes were absent. An isolated instance started with the documented `scripts/dev.sh` seed workflow passed a status-only order task through the dataset-backed route; the regression check is `tests/test_legacy_status_workflow_integration.py`. Do not infer the existing port-8000 service was repaired or reset.

Responsive CSS covers 375, 768, 1280 and 1536 pixel layouts with a compact mobile menu, keyboard focus, tab arrow-key behavior, and reduced-motion rules. Headless Chrome screenshots and DOM checks covered all four viewport widths: no horizontal overflow was measured, both hero CTAs stayed within the viewport, the nav remained sticky, and walkthrough/conditional graph bounds fit. A headless interaction check switched the use-case tab and the Context7 ID state. The CUA browser host itself was unavailable, so no headed browser review was possible. Screenshots are saved under [visual-review](visual-review/): [home at 375px](visual-review/home-375.png), [768px](visual-review/home-768.png), [1280px](visual-review/home-1280.png), [1536px](visual-review/home-1536.png), [walkthrough at 375px](visual-review/walkthrough-375.png), and the [conditional route at 375px](visual-review/conditional-375.png) and [with a known ID](visual-review/conditional-known-375.png).

The narrated product tour is now at `web/media/contextgraph-demo.mp4`; its accurate SRT/WebVTT captions and transcript are documented in [PRODUCT_DEMO_NARRATION.md](PRODUCT_DEMO_NARRATION.md). The supplied AAC narration is preserved, while the video track is assembled from actual local browser captures with FFmpeg. The original silent master remains available as `web/media/contextgraph-demo-silent-fallback.mp4`.

## Local startup

From the repository root:

```sh
./scripts/dev.sh
open http://127.0.0.1:8000
```

This starts the existing Playground and seeded local demo services. The local SDK API is available separately with `./scripts/sdk-dev.sh` at `http://127.0.0.1:8001`.

## Final local MP4 and legacy-flow check

The narrated MP4 has H.264 1920×1080 video at 30 fps and AAC stereo audio. Its English captions are in the native VTT track; the SRT is downloadable, with the complete transcript in the page disclosure. Headless Chrome playback and responsive checks at 375, 768, 1280 and 1536 pixels passed. The latest Groq-free run, with `CONTEXTGRAPH_TEST_API_BASE_URL` pointing at a separately seeded local instance, passed **122 tests**. The legacy status workflow returned `SUCCESS` and executed `order.details` in that environment. The unseeded pre-existing API remains untouched.
