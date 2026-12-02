# ContextGraph Retrieval v2 — local evaluation

## Decision

Retrieval v2 is implemented as an opt-in strategy. Keep the stable static retriever as the SDK and API default. On this small, assistant-authored holdout, dense retrieval plus exact capability/name evidence improved required-tool recall at the five-tool budget, but graph expansion did not improve relevance recall over the same roots. It improved prerequisite correctness, with measurable context overhead. Unsupported prompts still received tools from every strategy. These results do not support promoting v2 or enabling abstention by default.

## What changed

- `backend/catalog_retrieval.py` and its ranking behavior remain unchanged.
- The API accepts `strategy: "static" | "v2"`; the default is `static`. The SDK exposes the same opt-in choice as `retrieve(..., strategy="v2")` and `aretrieve(..., strategy="v2")` without changing response models.
- V2's primary reference is local dense retrieval plus graph prerequisite expansion (`strategy="v2"`, default `ranking_mode="dense"`, `exact_matching=false`). Callers can opt into `ranking_mode="bm25"` or `"hybrid"` and independently enable exact tool-name/capability evidence with `exact_matching=true`. Ranking/fusion runs before, and separately from, prerequisite closure. No paid embedding service is used.
- `known_tool_ids`, `exclude_tool_ids`, `max_tools`, catalog scoping, bounded traversal, and missing-dependency reporting are retained. Retrieval performs metadata reads only; it does not execute catalog tools.
- HydraDB holds the catalog-scoped conditional Context7 relation. Because the current HydraDB mutation subset supports fixed relationship types without relationship properties, the stored type is `CONDITIONAL_DEPENDS_ON_CONTEXT7_LIBRARY_ID_MISSING`. The read API maps it to the stable response `{condition: "context7_library_id_missing"}` and retrieval presents it as `CONDITIONAL_DEPENDS_ON`. It is never added to hard `DEPENDS_ON`.
- The Context7 resolver rule is conditional. If a valid `/owner/library` ID appears in the request, resolver selection and the conditional edge are skipped; otherwise selecting `query-docs` requires `resolve-library-id`.

## Frozen evaluation

The task records were frozen before retrieval-v2 ranking work and were not edited during the benchmark. Exact prompt strings are disjoint from the previously inspected retrieval-readiness records. Labels are assistant-authored and checked against the pinned catalog contracts; they are not independently human-verified or execution-verified. There are 12 development tasks (11 supported, 1 unsupported) and 16 holdout tasks (14 supported, 2 unsupported). The `copy_file` and `git_checkout` task families occur in both splits as controls, so this is task-record-disjoint, not family-disjoint. The catalog has 32 tools across the pinned Filesystem 2.4.1, Git 2026.11.27, and Context7 4.9.1 MCP catalogs.

SHA-256:

- Development: `eeda8d5a9487f6b8c9fb750a72821460357f5a196f41f08293f7a364b8b8a414`
- Holdout: `b34eff7188715619108bc8b9ef97d49edbd9fbdb22923e7458498e54dc868d28`

Verify before reproduction:

```bash
shasum -a 256 evaluation/retrieval-v2-development.json evaluation/retrieval-v2-holdout.json
cat evaluation/retrieval-v2-development.sha256 evaluation/retrieval-v2-holdout.sha256
```

The runner checks these digests and verifies that every labeled tool ID exists in the imported catalog. It compares static ContextGraph, BM25, dense-only, dense + graph, dense + exact, dense + exact + graph, dense + documented rule, hybrid BM25/dense fusion, and hybrid + graph. The graph and non-graph rule arms use the same Context7 condition. The runner stops if HydraDB's conditional edge readback differs from that rule.

## Holdout: fixed final tool counts

Five tools is the primary comparison. Precision, recall, F1, complete-set coverage, and dependency correctness are macro averages over the 14 supported tasks. Context, irrelevant tools, candidate accounting, and unsupported exposure use all 16 tasks. Dependency correctness checks every active prerequisite for each selected source tool; a prerequisite that cannot fit the cap is a failure. `Root candidates` counts positive ranked candidates before the final tool cap; `roots selected + prerequisites added = total exposed`.

| Strategy | Recall | Precision | F1 | Complete set | Dependency correct | Context tokens | Irrelevant tools | Candidates / roots / prerequisites / exposed | Unsupported tasks with tools | p50 / p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Static ContextGraph | 60.7% | 41.7% | 46.4% | 57.1% | 87.5% | 727 | 1.88 | 2.94 / 2.44 / 0 / 2.44 | 100% | 0.73 / 0.79 |
| BM25 | 78.6% | 17.1% | 27.9% | 78.6% | 75.0% | 1,657 | 4.25 | 26.75 / 5.00 / 0 / 5.00 | 100% | 0.87 / 0.91 |
| Dense-only | 78.6% | 17.1% | 27.9% | 78.6% | 100% | 1,464 | 4.25 | 28.31 / 5.00 / 0 / 5.00 | 100% | 1.74 / 2.30 |
| Dense + graph | 78.6% | 17.1% | 27.9% | 78.6% | 100% | 1,464 | 4.25 | 28.31 / 4.75 / 0.25 / 5.00 | 100% | 1.79 / 2.28 |
| BM25 + dense fusion | 78.6% | 17.1% | 27.9% | 78.6% | 87.5% | 1,592 | 4.25 | 32.00 / 5.00 / 0 / 5.00 | 100% | 4.25 / 4.90 |
| Hybrid + graph | 78.6% | 17.1% | 27.9% | 78.6% | 100% | 1,630 | 4.25 | 32.00 / 4.69 / 0.31 / 5.00 | 100% | 4.18 / 4.71 |
| Dense + exact + graph | 85.7% | 18.6% | 30.3% | 85.7% | 100% | 1,467 | 4.19 | 28.31 / 4.75 / 0.25 / 5.00 | 100% | 2.28 / 2.90 |

At the eight-tool cap, dense-only and dense + graph both reached 100% required-tool recall and complete-set coverage; precision was 13.4%. Graph closure raised dependency correctness from 81.2% to 93.8% and added 0.38 prerequisites per task on average, but one prerequisite still did not fit. Dense + exact + graph had the same recall and dependency-correctness measurements, at about 2,320 tokens per task. Every method exposed at least one tool on both unsupported holdout tasks (100% unsupported-any-tool rate).

At five tools, V2's exact capability/name evidence raised recall from 78.6% to 85.7%; adding the conditional graph edge did not raise it further. The dense + exact + graph arm missed `V2H07` (`git_checkout`) and `V2H11` (`git_diff_staged`). Dense-only and dense + graph additionally missed `V2H08` (`git_create_branch`). BM25 and hybrid missed `V2H02` (`read_multiple_files`) instead. Static missed `V2H02` (`read_multiple_files`), `V2H03` (`get_file_info`), `V2H04` (`directory_tree`), `V2H07` (`git_checkout`), `V2H11` (`git_diff_staged`), and the conditional `V2H13` resolver prerequisite. The per-task artifact contains the full IDs and scores for all arms and budgets.

## Holdout: fixed serialized context budgets

Each budget caps the compact JSON serialization of the actual selected SDK tool definitions, counted with `cl100k_base`. Cells show **required-tool recall / measured mean tokens**; minor unused space is expected because a whole tool definition is added at a time.

| Token cap | Static | BM25 | Dense | Dense + graph | BM25/dense fusion | Hybrid + graph |
|---:|---:|---:|---:|---:|---:|---:|
| 256 | 42.9% / 163 | 50.0% / 218 | 35.7% / 224 | 35.7% / 224 | 50.0% / 218 | 50.0% / 218 |
| 512 | 42.9% / 325 | 50.0% / 485 | 50.0% / 479 | 50.0% / 479 | 50.0% / 475 | 50.0% / 475 |
| 1,024 | 60.7% / 558 | 67.9% / 982 | 53.6% / 986 | 53.6% / 987 | 82.1% / 988 | 82.1% / 988 |
| 2,048 | 60.7% / 759 | 78.6% / 1,971 | 92.9% / 1,874 | 92.9% / 1,874 | 78.6% / 1,983 | 85.7% / 1,960 |

At the 1,024-token cap, hybrid retrieval has the best recall (82.1%) in this holdout; at 2,048 tokens, dense retrieval is highest (92.9%). The more expensive hybrid candidate scan was not consistently better. Full precision/recall/F1/complete-set/dependency/token/p50/p95 measurements for every strategy and cap are in `results/retrieval-v2/aggregate.json`.

## Latency and cold start

Latency is measured over the same in-process catalog snapshot boundary for every strategy. It includes ranking (including per-request query embedding for dense strategies), prerequisite closure, and the budget-selection step. It excludes the one-time HydraDB snapshot read, catalog vector generation, and cold model initialization; the same preloaded catalog vectors are reused across arms. The five-repeat holdout p50/p95 for the primary five-tool comparison are in the table above. On this run, the local FastEmbed model initialization took 281 ms, catalog-vector embedding took 645 ms, and the HydraDB catalog/edge snapshot read took 66 ms. Cold model initialization is reported separately and is not included in warm p50/p95.

For fixed-token-budget runs, measured p50/p95 also include ranking and token-fit selection. These results are on one laptop with a warm local model cache, not a production service latency claim.

## Conditional prerequisite and graph readback

The imported catalog contains 32 tools, no hard `DEPENDS_ON` edges, and exactly one HydraDB conditional edge:

```text
context7.query-docs
  -[CONDITIONAL_DEPENDS_ON_CONTEXT7_LIBRARY_ID_MISSING]->
context7.resolve-library-id
```

The `GET /api/v1/catalogs/{catalog}/relations` response reads it back as `condition=context7_library_id_missing`. Regression tests verify catalog-scoped write/readback, that the relation is absent from the hard dependency list, and both task contexts: a package name selects the resolver when `query-docs` is selected, while a request containing `/facebook/react` skips it. The captured API outcomes are in `results/retrieval-v2/conditional-control.json`. Dense + graph and dense + documented rule are compared with the same edge predicate. On this holdout, dependency-correctness rates for five tools were 100% for dense + graph, 100% for dense + rule, 100% for hybrid + graph, and 87.5% for hybrid without closure. The context overhead from conditional expansion was 0.25 additional tools/task for dense and 0.31 for hybrid at the five-tool cap.

This is a small, single-rule control. It does not show general graph-learning gains or justify inferring hard dependencies from co-usage.

## Abstention remains disabled

The calibrated policy reported in prior diagnostics remains unpromoted. A separate experimental answerability score was fit on these 11 supported and one unsupported development cases only. It achieved 95.5% development balanced accuracy, with 9.1% supported false abstention and no unsupported false positives. On holdout, it falsely abstained on 21.4% of supported tasks and accepted both unsupported tasks (100% unsupported false-positive rate). The previous calibrated policy's 43.8% supported false-abstention rate and unsupported acceptance remains a separate warning. Neither policy is connected to the SDK or API.

## Feedback integration contract

`docs/execution-feedback-contract.schema.json` defines an event with task context, catalog version, retrieved candidate and selected tool IDs, independently verified missing-tool evidence, observed execution failures, failure attribution, a proposed **soft** preference, and evaluation/rollback status. `hard_dependency` must remain false in the preference proposal. The current synthetic learner remains unpromoted: no held-out evidence here shows that a learned graph preference generalizes better than a non-graph learner receiving identical feedback.

## Reproduce

Install the optional local retrieval requirements in the project virtual environment, then start an unseeded local API backed by an isolated HydraDB. For example, with a prebuilt local HydraDB source tree:

```bash
python -m pip install -r requirements-retrieval-v2.txt
CONTEXTGRAPH_ENV=development \
CONTEXTGRAPH_ENABLE_LOCAL_REGISTRATION=1 \
CONTEXTGRAPH_SKIP_DEMO_SEED=1 \
CONTEXTGRAPH_STATE_DIR=/tmp/contextgraph-v2-local \
CONTEXTGRAPH_API_PORT=8012 \
HYDRA_HTTP_PORT=18452 HYDRA_BOLT_PORT=17696 HYDRA_ADMIN_PORT=19092 \
HYDRADB_SOURCE=/path/to/hydradb-upstream scripts/dev.sh
```

In another terminal, import metadata (the script only calls MCP `initialize` and `tools/list`; it does not call business tools), then run the frozen evaluation:

```bash
python scripts/import_external_eval_catalog.py --url http://127.0.0.1:8012 \
  --workspace /tmp/contextgraph-v2-fixtures
PYTHONPATH=. python scripts/retrieval_v2_benchmark.py \
  --url http://127.0.0.1:8012 --catalog contextgraph-external-test \
  --repeats 5 --output results/retrieval-v2
```

SDK opt-in example (dense-only ranking plus graph expansion):

```python
result = graph.retrieve("Find docs for SQLAlchemy", catalog="contextgraph-external-test", strategy="v2")
```

To request hybrid fusion with exact capability/name evidence, pass `ranking_mode="hybrid", exact_matching=True`.

To reconstruct the historical H01/H02/H05/H07/H09/H11/H14/H15 candidate ranks and scores after the catalog import:

```bash
PYTHONPATH=. python scripts/diagnose_retrieval_losses.py
```

The raw 28-task runs and aggregate curves are separate files: `results/retrieval-v2/per_task.json` and `results/retrieval-v2/aggregate.json`. Historical diagnosis is separate at `results/retrieval-v2/diagnosis.json`. The exact benchmark task labels are unchanged in `evaluation/retrieval-v2-{development,holdout}.json`. Result digests are in `results/retrieval-v2/SHA256SUMS`.

## Limits and recommendation

- The evaluation has 16 holdout tasks, only two unsupported tasks, and assistant-authored labels. Tool retrieval recall is not end-to-end task success.
- Tool families overlap between development and holdout; exact prompt records do not.
- The 32-tool catalog is small. There is one Context7 conditional edge and no evidence here for broad relationship learning.
- Every strategy exposed tools for unsupported tasks. Safe abstention remains unsolved.
- Retrieval v2 should remain opt-in. Keep static mode as the SDK default until a larger, independently reviewed, disjoint multi-catalog holdout demonstrates improved precision/recall trade-offs and safe unsupported behavior.
- This work makes no Render/deployment, Olist, production graph, Groq, paid-model, package-publication, or business-tool changes.
