# ContextGraph retrieval failures and learning readiness

## Scope and safety

This is a local-only retrieval evaluation on branch `feat/contextgraph-retrieval-quality`, based on the launch branch at `6d8678b`. No Render settings, public routes, dashboard, Dockerfiles, Olist data, production graph, or deployment files were changed. The local HydraDB store was isolated under `/tmp/contextgraph-retrieval-quality-hydra` and was stopped after the runs. MCP discovery called only `initialize` and `tools/list`; no business tool and no model API was called.

The static retrieval implementation was not changed. `backend/catalog_retrieval.py` lowercases and tokenizes with exact metadata overlap, scores tool-name/ID matches at `2.0` and description matches at `0.75`, weights terms by catalog rarity, and drops candidates below `max(1.0, best_score * 0.65)`. It then fills the tool budget with ranked roots before expanding dependencies. This explains the measured behavior: exact names and obvious synonyms work, while an unfamiliar paraphrase can have no candidate or a wrong candidate; the 65% cutoff can suppress a lower-ranked required tool; and a full root budget can leave no slot for a prerequisite.

## Label sources

The earlier frozen worksheet evaluation (`EXT-001`–`EXT-016`, SHA-256 `eb96c0faf91d2ec0075fbfc284b61405cae9eb16394bc7dccc05a9b6a7d2adb8`) remains unchanged and was used only as a diagnostic. Its labels were reviewed by the user with some assistant-provided suggestions; they are not described as fully independently authored. That diagnostic recorded ContextGraph at 42.3% required-tool recall, 36.8% precision, 38.5% complete-set coverage, and 714 estimated context tokens/task. FastEmbed achieved 75.6% recall and 69.2% complete-set coverage; BM25 achieved 52.6% and 46.2%. All three flat strategies returned tools on each explicitly unsupported case. These values are from the saved human worksheet report, not rerun or used to tune this work.

The new development set and holdout were authored for this sprint and manually checked against the pinned tool metadata. They are **assistant-authored candidate labels**, not user-reviewed and not execution-verified. No task family is shared across the 16-case development and 18-case holdout files; three tool IDs overlap across splits, which is intentional for generalization to new task families. The frozen digests are recorded in [`evaluation/retrieval-readiness.sha256`](../evaluation/retrieval-readiness.sha256). The prerequisite control is also assistant-authored; its one edge is grounded in the pinned Context7 schema contract, not inferred from co-usage.

The hard edge is `context7.query-docs DEPENDS_ON context7.resolve-library-id`. The pinned `@upstash/context7-mcp` 4.9.1 README in the imported consumer package documents that `query-docs` needs an exact Context7 library ID returned by `resolve-library-id`, unless the caller already supplied a Context7-formatted ID. This is a conditional workflow contract for human library names, not a universal requirement when an exact ID is already known.

## Reproduction

First start an unseeded loopback-only local API with a disposable HydraDB store, import the three MCP catalogs using metadata discovery only, and register the one documented prerequisite in that temporary catalog. Then run:

```bash
python scripts/retrieval_quality_benchmark.py \
  --url http://127.0.0.1:8011 --budget 5 --repeats 5

python scripts/prerequisite_control.py \
  --url http://127.0.0.1:8011
```

The benchmark environment used Python 3.14, the SDK consumer virtualenv, `sentence-transformers/all-MiniLM-L6-v2` via local FastEmbed, and `cl100k_base`. Dense model loading and catalog embedding are reported separately. The benchmark writes aggregate and raw task results separately under [`results/retrieval-readiness`](../results/retrieval-readiness/) and [`results/prerequisite-readiness`](../results/prerequisite-readiness/). Full-catalog exposure has no query latency. Ranking-only arms use local ranking time; ContextGraph latency includes a loopback HTTP round trip and HydraDB reads, so those latency figures are not a pure algorithm comparison.

The scored task strategies use the same final budget of five tools. BM25+dense fusion is equal-weight reciprocal-rank fusion with `k=60`, fixed before the holdout run. Dependency closure is applied after ranking and reports missing prerequisites if the final five-tool budget is exhausted. Token counts are identical public tool definitions serialized as JSON and counted with `cl100k_base`; they are context estimates, not billed token use.

## Frozen holdout results

Metrics below use only the 16 supported holdout cases for recall, precision, F1, and complete-set coverage. Context, irrelevant tools, and unsupported exposure include all 18 cases. Unsupported exposure is the rate of the two unsupported prompts that received at least one tool.

| Strategy | Recall | Precision | F1 | Complete set | Context tokens/task | Irrelevant tools/task | Unsupported any-tool rate | p50/p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Full catalog | 100.0% | 3.7% | 7.1% | 100.0% | 7,985 | 30.94 | 100% | n/a |
| BM25 | 62.5% | 15.0% | 23.8% | 62.5% | 1,783 | 4.33 | 100% | 0.90 / 1.03 |
| BM25 + HydraDB edge closure | 62.5% | 15.0% | 23.8% | 62.5% | 1,783 | 4.33 | 100% | 0.86 / 0.91 |
| FastEmbed dense | **81.3%** | 20.0% | 31.5% | **81.3%** | 1,486 | 4.11 | 100% | 1.84 / 2.29 |
| FastEmbed + HydraDB edge closure | 81.3% | 20.0% | 31.5% | 81.3% | 1,486 | 4.11 | 100% | 2.73 / 3.36 |
| BM25 + dense RRF | 75.0% | 18.8% | 29.5% | 75.0% | 1,751 | 4.17 | 100% | 2.68 / 3.45 |
| Hybrid + HydraDB edges | 75.0% | 18.8% | 29.5% | 75.0% | 1,751 | 4.17 | 100% | 2.70 / 3.20 |
| ContextGraph static | 53.1% | **31.5%** | **35.2%** | 50.0% | **857** | **2.17** | 100% | 36.95 / 38.96 |

Dense retrieval led on required-tool recall and complete-set coverage. ContextGraph returned fewer and more precise tools at a lower estimated context cost, but missed half of the supported task sets. RRF did not beat the dense-only strategy. On this small set, adding dependency closure did not change BM25, dense, or hybrid selection; the retrieved roots already included the prerequisite or filled the budget before closure. The static ContextGraph route added three prerequisites over its lexical roots across all 34 cases.

### Relative cutoff diagnostic

The static lexical selection formula was replayed offline at relative cutoff factors `0.4`, `0.5`, `0.65` (current), `0.8`, and `1.0`. The development-only selection rule was macro F1, with ties favoring fewer selected tools. It chose `1.0`, which is a stricter “keep only candidates tied with the top score” threshold. No factor was changed in the SDK.

| Relative factor | Development F1 | Development complete set | Mean tools | Development unsupported exposure |
|---:|---:|---:|---:|---:|
| 0.4 | 24.3% | 57.1% | 3.50 | 50% |
| 0.5 | 25.2% | 57.1% | 3.38 | 50% |
| **0.65 current** | 27.9% | 42.9% | 2.13 | 50% |
| 0.8 | 34.5% | 42.9% | 1.50 | 50% |
| 1.0, selected on development | **35.7%** | 35.7% | 1.13 | 50% |

At the current `0.65`, holdout recall/F1/complete coverage were 53.1%/35.2%/50.0%, with 2.67 tools/task. Applying the development-selected `1.0` factor to holdout reduced these to 25.0%/25.0%/18.8%, with 1.28 tools/task; unsupported exposure stayed 100%. This demonstrates why a development improvement is not enough to promote a threshold change and why stricter lexical confidence does not solve unsupported-task exposure. The offline sweep and per-task selections are saved in the aggregate report; the unchanged 0.65 default remains in place.

### ContextGraph holdout misses

ContextGraph missed these expected IDs in the heldout set:

| Task | Miss |
|---|---|
| H01 | `filesystem.append_file` |
| H02 | `filesystem.copy_file` — also missed by BM25 and FastEmbed |
| H05 | `filesystem.write_file` |
| H07 | `filesystem.read_multiple_files` |
| H09 | `git.git_branch` |
| H11 | `git.git_checkout` — missed by all retrieval arms |
| H14 | `git.git_log` and `git.git_show` |
| H15 | `context7.query-docs` |

FastEmbed completed H01, H05, H07, H09, H14, and H15 where ContextGraph did not. BM25 completed H01, H09, and H15 where ContextGraph did not. The H02 copy request and H11 checkout request remain difficult for every strategy here, showing that semantic ranking does not fix all overlapping tool descriptions. Full per-task selections and misses are in the raw report.

## Verified prerequisite control

The separate paired control registered an edge-free catalog clone with the same tool metadata, then compared it with the catalog whose relationship was read back through the SDK's HydraDB-backed catalog metadata. It used six held-out library-name documentation tasks, one unrelated Git-branch negative control, five retrieval repetitions, and a final budget of five.

| Arm | Dependency safety, 6 tasks | Expected set incl. prerequisite, all 7 | Mean context tokens/task | p50/p95 ms |
|---|---:|---:|---:|---:|
| Edge-free ContextGraph catalog | 0/6 | 1/7 | 703 | 44.99 / 46.80 |
| ContextGraph with verified HydraDB edge | **6/6** | **7/7** | 1,238 | 51.74 / 54.75 |
| BM25 | 5/6 | 6/7 | 1,955 | 0.91 / 1.00 |
| BM25 + HydraDB closure | 5/6 | 6/7 | 1,955 | 0.87 / 0.91 |
| FastEmbed dense | 6/6 | 7/7 | 1,795 | 2.41 / 2.89 |
| FastEmbed + HydraDB closure | 6/6 | 7/7 | 1,795 | 2.40 / 2.72 |
| Hybrid, no graph | 6/6 | 7/7 | 1,880 | 2.39 / 2.72 |
| Hybrid + adjacency snapshot | 6/6 | 7/7 | 1,880 | 2.39 / 2.60 |
| Hybrid + HydraDB edges | 6/6 | 7/7 | 1,880 | 2.32 / 2.65 |

The graph added `resolve-library-id` on all six prerequisite tasks (mean +632 context tokens/task versus the edge-free clone), and the unrelated Git task returned the same normalized tool IDs with or without the edge. The API-selected graph result matched the local adjacency closure on all seven cases. This verifies that one contract-backed relationship is stored, read, and expanded in the correct direction. It does not show that graph expansion beats dense or hybrid retrieval on these six cases: those flat strategies already selected the resolver. Nor does this compare a HydraDB traversal engine with a separate adjacency data structure; the adjacency control uses the same edge snapshot returned from the graph catalog.

## Experimental abstention

An offline tri-state policy was calibrated on the development split only. It chooses the max lexical-score threshold by development balanced accuracy and defines the ambiguity margin from the lower quartile of supported development margins. It does not alter the SDK/API or default retrieval behavior.

On holdout, it abstained on 7/16 supported tasks (43.8% false-abstention rate) and classified one of two unsupported tasks as supported (50% unsupported false-positive rate). It is not ready for users. The raw report records each task's score, margin, and status.

## Existing feedback-learning branch replay

The local branch `feat/feedback-learning-v1` at `d7bdaef` was checked out into a detached worktree and replayed with:

```bash
python scripts/feedback_learning_benchmark.py --output /tmp/contextgraph-feedback-replay.json
```

The original 8 held-out cases across two constructed catalogs showed a tie: graph retrieval without preferences and graph retrieval with task-feature preferences both had 100% required-tool recall, 100% declared dependency completeness, 0.375 irrelevant tools/task, and 128 estimated tokens/task. The non-graph frequency learner also reached 100% recall and dependency completeness, with 0.5 irrelevant tools/task and 136.625 estimated tokens/task.

To add the missing non-graph baseline, a **separate local review branch** `feat/feedback-learning-review-benchmark` was created from `d7bdaef`. Its research-only extension adds four synthetic held-out paraphrases and four unrelated unsupported controls; it does not modify the launch branch or production behavior. The raw report is [`results/feedback-learning-review/aggregate.json`](../results/feedback-learning-review/aggregate.json), SHA-256 `9362ae8473478a59231ea7dbfd4c7bb29f55776ad0666f52596006f2f9f2fb53`.

| Strategy | Paraphrase required-tool recall | Complete set | Irrelevant tools/task | Context tokens/task | Unsupported controls with any selection |
|---|---:|---:|---:|---:|---:|
| Static graph | 12.5% | 0/4 | 1.25 | 107.75 | 0/4 |
| Frequency learner, no graph | 12.5% | 0/4 | 1.75 | 146 | 0/4 |
| Task-feature learner, no graph | **37.5%** | **1/4** | 1.25 | 144 | 0/4 |
| Graph with shadow preferences | 12.5% | 0/4 | 1.25 | 107.75 | 0/4 |

The task-feature-only arm retrieved more expected tools in these four paraphrases, while the graph preference arm tied static graph. This is not evidence of user-facing learning gains: catalogs, training events, labels, and the eight added probes are hand-authored; there is no independently verified execution feedback; and four unsupported controls cannot establish a useful false-positive rate. The benchmark keeps feature weights in memory and preferences shadow-only. Its unit tests pass (`PYTHONPATH=. pytest -q tests/test_feedback_learning_benchmark.py`: 2 passed).

There is no trustworthy, held-out verified execution feedback event available to train from without reusing frozen evaluation labels. Accordingly, no learned relation was proposed from the external retrieval worksheet, no preference was promoted, and no hard `DEPENDS_ON` edge was learned. The feedback module's intended guardrail remains sound: preferences are shadow-only and distinct from prerequisites. The extension remains on its own uncommitted review branch; it has not been merged into `feat/feedback-learning-v1` or the launch branch.

## Findings and recommendation

1. **Exact lexical matching is the main coverage gap.** The frozen user-reviewed worksheet and this new assistant-authored holdout both show paraphrase misses; FastEmbed recovered several misses but still failed on copy and checkout.
2. **The 65% score cutoff and root-first budget deserve an isolated development-only study.** 15/18 holdout cases returned fewer than five ContextGraph tools. Do not select a new threshold from the holdout.
3. **Prerequisites are useful when the graph has a verified contract and an available budget slot.** The one-edge paired control verified correct direction and no unrelated-task expansion; the broader set had no retrieval gain from closure.
4. **Abstention is not calibrated well enough yet.** The frozen holdout's false abstention and unsupported false-positive rates are both too high to advertise.
5. **There is no evidence yet that feedback learning improves retrieval.** Existing synthetic graph preference learning ties its no-learning graph control, and there is no suitable independent verified execution feedback corpus.

Next work should focus on a larger user-reviewed, family-separated task collection and a fair hybrid candidate-generation study. Keep default retrieval static until a new, untouched holdout shows an improvement without raising unsupported false positives or context cost. Treat any learned preference as a shadow proposal; do not turn task co-occurrence or user preference into a hard prerequisite.
