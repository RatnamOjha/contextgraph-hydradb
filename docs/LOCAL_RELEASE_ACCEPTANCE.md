# ContextGraph local release acceptance

Run date: 2026-12-04
Checkout: `feat/contextgraph-product-ship`
Baseline reviewed: `28d26a861ddd48398e1165423e37282b26c5b6bc`

This report records local, Groq-free acceptance work. It does not authorize or report a push, merge, deployment, package publication, live GitHub operation, or production release.

## Verdict

1. **Local interview demonstration: yes, with the stated limits.** The SDK API and Playground are running locally, retrieval tests pass, deterministic workflows are repeatable, and the legacy fixture path returns a verified fixture-grounded answer. Browser-based visual and responsive testing was unavailable, so visual polish and responsiveness remain unverified.
2. **Public SDK developer preview: not yet.** This sprint verifies local catalog metadata and retrieval. It does not independently verify source MCP schemas against the stored schemas, GitHub token scopes, real MCP tool execution, or generalization on a frozen human-authored evaluation set.
3. **Production use: not ready.** A production review still needs authentication and tenant isolation appropriate to deployment, authorization/scope enforcement, durable catalog and graph behavior, security review of real tool execution, operational monitoring, and real workload evaluation. This local acceptance did not test those areas.
4. **Safe claims:** the specific hand-authored development tasks and deterministic fixture results below; 22 of 22 development retrieval cases selected their expected registered tool; and measured tool-definition context estimates for the listed local fixture workloads. Do not present these as independent benchmark, LLM-agent success, actual provider token usage, production readiness, or a general tool-call reduction claim.

## Checkout and isolation

- Active branch and baseline were verified as `feat/contextgraph-product-ship` at `28d26a861ddd48398e1165423e37282b26c5b6bc` before the acceptance edits.
- The SDK API uses `http://127.0.0.1:8001`, local state in `.hydradb-sdk/`, and the local HydraDB provider. The legacy Playground API uses `http://127.0.0.1:8000` and its separate seeded demo state.
- This sprint made no changes to Render, deployments, production environments, Olist data, or the shared graph. No Groq, live GitHub, customer-support backend, or business-tool calls were made.
- The product UI, SDK, retrieval V2, and static retrieval fixes coexist in this checkout. Retrieval V2 remains an optional experiment; static retrieval remains the strategy exercised by the Playground and stable SDK path.

## Validation commands and results

Full Groq-free Python regression suite:

```sh
env -u GROQ_API_KEY PYTHONPATH=. .venv/bin/python -m pytest -q \
  tests packages/contextgraph-sdk/tests packages/contextgraph-mcp/tests \
  --ignore=tests/test_groq_integration.py
```

**Result: 116 passed in 6.87 seconds.** Pytest emitted the existing `pytest-asyncio` warning that the default fixture loop scope is not configured. Groq integration was explicitly excluded.

Additional checks passed:

```sh
node --check web/app.js
.venv/bin/python -m py_compile backend/catalog_retrieval.py \
  scripts/github_catalog_acceptance.py scripts/local_acceptance_workflows.py \
  tests/test_catalog_retrieval_intents.py tests/test_frontend_product.py
git diff --check
```

The local API-backed checks were run with the SDK API healthy and HydraDB connected. Frontend automated smoke tests are included in the 116-test suite. The local frontend is native HTML/CSS/JavaScript and has no separate bundler build step.

Acceptance reproduction commands (with `./scripts/sdk-dev.sh` running):

```sh
.venv/bin/python scripts/github_catalog_acceptance.py
.venv/bin/python scripts/local_acceptance_workflows.py
```

## GitHub tool catalog coverage

The reproducible matrix is `data/acceptance/github-tool-development-set.json`; every row is a hand-authored **development smoke task**, not a holdout. It tests the matching tool name, schema shape, catalog membership, and retrieve endpoint selection. The report files are [raw per-tool results](../results/retrieval-reliability/github-tool-development/raw.json) and [aggregate results](../results/retrieval-reliability/github-tool-development/aggregate.json).

| Tool ID suffix | Result | Extra selected tools |
| --- | --- | --- |
| `get_commit` | PASS | `list_commits`, `search_commits`, `search_repositories` |
| `get_file_contents` | PASS | — |
| `get_label` | PASS | — |
| `get_latest_release` | PASS | `list_commits`, `list_releases` |
| `get_release_by_tag` | PASS | `get_latest_release`, `list_releases` |
| `get_tag` | PASS | `get_release_by_tag` |
| `issue_read` | PASS | — |
| `list_branches` | PASS | — |
| `list_commits` | PASS | — |
| `list_issue_fields` | PASS | — |
| `list_issue_types` | PASS | — |
| `list_issues` | PASS | `issue_read`, `search_issues` |
| `list_pull_requests` | PASS | `pull_request_read`, `search_pull_requests` |
| `list_releases` | PASS | `get_latest_release`, `get_release_by_tag` |
| `list_repository_collaborators` | PASS | — |
| `list_tags` | PASS | — |
| `pull_request_read` | PASS | — |
| `search_code` | PASS | — |
| `search_commits` | PASS | — |
| `search_issues` | PASS | — |
| `search_pull_requests` | PASS | — |
| `search_repositories` | PASS | `list_repository_collaborators` |

**Measured:** 22 registered tools, all in the intended `github-readonly` catalog; 22/22 expected tools selected on the development matrix; 15 extra selected tool instances across those 22 cases; unknown catalog request returned 404. Each tool is marked metadata-only, so this verifies authorized *catalog discoverability under the configured local API*, not GitHub OAuth permissions or user token scopes.

**Schemas:** all 22 entries had a present, valid object-shaped input schema. No output schemas were registered. Exact byte-for-byte or semantic equality with the original MCP `tools/list` payload cannot be established because a source snapshot was not retained. The matrix checks required fields and schema shapes from the registered catalog; preserve this caveat in any demo.

There were no retrieval misses in these 22 hand-authored tasks. The extra tools above are the measured over-selection/failure mode; they are not prerequisite dependencies (the GitHub catalog has zero declared dependency edges). Candidate selection does not prove that a tool response contains enough evidence to answer. For example, `search_repositories` selection alone does not establish a repository's default branch; the returned data and `minimal_output` argument still need inspection.

## Deterministic workflow fixture comparison

The runner `scripts/local_acceptance_workflows.py` compares full catalog, FastEmbed dense-only, static ContextGraph, and static ContextGraph with bounded budget recovery. It executes only fixed local mocks over the registered GitHub metadata and the synthetic `customer-support` fixture. The task plans are supplied as gold call sequences; the “agent” is not an autonomous model.

| Strategy | Correct final answers | Supported tasks correct (7) | Required tool sets present | Definition context, average tokens | Definition context sent, average tokens | Result context, total estimated tokens | Mock calls | Recovery | Retrieval p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full catalog | 9/9 | 7/7 | 9/9 | 5,815.67 | 5,815.67 | 384 | 10 | 0 | N/A |
| Dense-only, budget 2 | 4/9 | 2/7 | 4/9 | 719.11 | 719.11 | 176 | 4 | 0 | 1.836 / 2.720 |
| Static ContextGraph, budget 2 | 9/9 | 7/7 | 9/9 | 494.11 | 494.11 | 384 | 10 | 0 | 0.446 / 0.794 |
| ContextGraph with recovery | 9/9 | 7/7 | 9/9 | 494.11 final unique set | 502.11 across rounds | 384 | 10 | 1 successful | 0.428 / 0.739 |

The nine scenarios cover repository history, staged issue investigation, PR status, code search, file inspection, refund eligibility with a prerequisite, support-ticket investigation, an ambiguous login request, and unsupported booking. Full task traces, selected tools, responses, per-round retrieval, and answer checks are in [raw workflow results](../results/retrieval-reliability/workflow-comparison/raw.json); aggregate metadata is in [aggregate workflow results](../results/retrieval-reliability/workflow-comparison/aggregate.json).

Dense-only did not retrieve the complete required set in five cases: it chose `search_commits` plus `get_commit` instead of `list_commits`; chose `search_issues` plus `search_commits` without staged `issue_read`; missed `search_code`; missed `get_file_contents`; and chose `check_eligibility` plus `get_refund` without required `get_order`. The mock stopped rather than inventing evidence when required capabilities were absent. Static ContextGraph returned each gold plan's full required set. The code-search case also selected `search_repositories` alongside `search_code`, an unnecessary *definition*; it was not called by the fixed plan.

For the refund workflow specifically, the full-catalog fixture used 8 definitions / 533 estimated tokens, while static ContextGraph used 2 / 138 and returned the correct fixture-grounded answer in 2 mock calls. Recovery began with budget 1, explicitly reported the missing order prerequisite, then expanded to budget 2 and succeeded. It sent an estimated 146 definition tokens cumulatively across those rounds. This is the sole measured dependency-recovery example in this comparison.

The ambiguous/unsupported fixtures use fixed correct clarification/refusal answers. ContextGraph selected `search_issues` for ambiguous “login” but the gold executor made no tool call pending clarification. For unsupported booking, ContextGraph exposed no tools; full catalog necessarily exposed all eight support definitions and dense exposed two, but the mock correctly made no calls. This does not evaluate autonomous abstention.

**Interpretation limits:**

- Zero unnecessary calls is by construction: the deterministic executor follows gold plans. It cannot establish fewer calls by an LLM.
- Token estimates use `ceil(compact canonical JSON UTF-8 bytes / 4)`, not a model tokenizer. Result context is a proxy too. Dense-only's smaller result-context total partly reflects failed/stopped executions and is not a quality win.
- Retrieval latency is warm, in-process, and uses the same catalog snapshot; it excludes API/HydraDB fetch, UI rendering, MCP transport, and model inference. FastEmbed model load was separately measured at **363.160 ms** in this run. Full-catalog retrieval has no retrieval stage, so its retrieval latency is N/A.
- There were 10 mock calls for each strategy that completed all gold workflows; these tool calls are not actual GitHub or business operations.
- The GitHub catalog has no declared prerequisite edges. Dependency correctness is tested only on the separate support fixture.

## Playground and legacy demo smoke

Local HTTP smoke checks passed:

- `http://127.0.0.1:8000/` and its JavaScript/CSS assets returned 200.
- `/api/demo/catalogs` returned Developer Tools, E-commerce Intelligence, and Customer Support catalogs with their fixture tool counts.
- Switching among those catalogs and submitting retrieval queries used the API response. Returned tool IDs, declared relationship edges, completion/missing prerequisite state, and serialized definition estimates were checked against the payload. Static and dense modes were exercised; the conditional Context7 dependency appeared only when a library ID was absent.
- The frontend now separates missing declared prerequisites from candidates omitted by the `max_tools` budget. It shows the missing dependency IDs and omitted candidate IDs separately. The live-served `app.js` contained these status labels.
- The legacy `/api/run` deterministic refund fixture returned HTTP 200, `task_success=true`, and a fixture-grounded answer with three trace calls. Groq was not used.
- `node --check web/app.js` passed. Browser-driven layout, visual polish, responsive widths, and interaction testing could not be run because the browser automation host was unavailable. Do not mark those as passed.

## Three-minute interview walkthrough

1. **0:00–0:30 — Problem.** Explain that an agent catalog may contain many tool definitions although each task needs only a subset. ContextGraph retrieves metadata; the calling application remains responsible for execution.
2. **0:30–1:10 — Playground.** Start `./scripts/dev.sh`, open `http://127.0.0.1:8000`, select Developer Tools, and run “Find documentation for React hooks.” Show the returned tool set, explanation, schema, context estimate, and graph edges. Switch to Customer Support to show catalog isolation.
3. **1:10–2:00 — Dependency behavior.** Run the refund eligibility task in support. Show `check_eligibility → get_order`, then use a one-tool budget to show the missing prerequisite and retry with bounded expansion. State that this is a deterministic synthetic business fixture, not a live backend.
4. **2:00–2:35 — Comparison.** Show `docs/LOCAL_RELEASE_ACCEPTANCE.md` workflow table and raw traces. Explain that full catalog and ContextGraph both completed the fixed fixture plans; ContextGraph used fewer tool definitions. Dense-only missed required tools. The mock call plan is fixed, so these numbers say nothing about LLM-selected calls or real token charges.
5. **2:35–3:00 — Boundaries.** Show the SDK entry point and separate loopback API. State the 22 GitHub cases are hand-authored development examples, not an independent evaluation. Mention no live GitHub, Groq, or business calls occurred and browser visual QA remains open.

## Startup commands

For the dashboard / legacy Olist Playground API on port 8000:

```sh
./scripts/dev.sh
open http://127.0.0.1:8000
```

For the isolated local SDK API on port 8001 in another terminal:

```sh
./scripts/sdk-dev.sh
```

`./scripts/sdk-dev.sh` binds the SDK development API to `127.0.0.1` and uses `.hydradb-sdk/`. `./scripts/dev.sh` uses port 8000 and may reseed its local legacy demo state when started; do not launch it a second time over an already-running demo if preserving that in-memory session matters.

## Safe resume/release claims

- “On a hand-authored 22-task GitHub catalog development smoke set, static ContextGraph selected the expected registered tool in all 22 cases; it also selected 15 extra tool instances across the set.”
- “On nine deterministic mock workflows, static ContextGraph completed all nine gold plans; FastEmbed dense-only completed four. One support fixture demonstrated explicit prerequisite recovery.”
- “For the synthetic refund fixture, ContextGraph exposed 2 tool definitions (estimated 138 tokens) versus 8 definitions (estimated 533 tokens) for the full catalog, with both fixed plans producing the same checked answer in two calls.”
- “The local Playground distinguishes missing declared prerequisites from tools omitted by the retrieval budget.”

Always qualify these as local development fixtures and tool-definition estimates. Do not claim actual LLM accuracy, total model-token savings, reduced autonomous tool calls, human-held-out generalization, or production readiness.
