# Local retrieval reliability check

Run date: 2026-12-04

Branch: `feat/contextgraph-product-ship`

Base commit before this local work: `550487b5107700327cdd5be716f30a3251109b5e`

## What this checks

This local check continues the seven GitHub catalog development prompts, tests a few new paraphrases, inspects the registered tool contracts, and exercises one synthetic business workflow with a deterministic mock agent. It does not call GitHub tools, Groq, or any business system. The synthetic customer-support catalog and records are fixtures, not company data.

The seven GitHub prompts are development examples already inspected during retrieval work. They are not a held-out evaluation set. The additional prompts below are diagnostic probes, not a statistically meaningful benchmark.

## Reproduction

Start the local SDK API with `./scripts/sdk-dev.sh`, then run:

```sh
.venv/bin/python - <<'PY'
from contextgraph import ContextGraph

tasks = [
    "Show the repository overview and its default branch.",
    "Find open issues about login and summarize the most relevant issue.",
    "Show the current status of pull request 1.",
    "What’s changed around here lately?",
    "Did we sort out that login problem?",
    "What’s happening with PR 1?",
    "Where does the app decide which tools to show?",
]

with ContextGraph("http://127.0.0.1:8001") as cg:
    for task in tasks:
        result = cg.retrieve(task, catalog="github-readonly", max_tools=8)
        print(task, [tool.id for tool in result.tools], result.complete, result.missing_dependencies)
PY

.venv/bin/python scripts/retrieval_execution_smoke.py
```

`retrieval_execution_smoke.py` writes separate raw and aggregate JSON files under `results/retrieval-reliability/customer-support-mock/`.

## Seven previously seen GitHub prompts

The restarted API returned the following selections through the SDK. All seven retrieval responses were `complete=True` with no missing dependency edges. The imported catalog has 22 tools and zero declared dependency edges, so this is retrieval behavior, not evidence of graph-specific benefit.

| Prompt | Selected tools |
| --- | --- |
| Repository overview and default branch | `search_repositories` |
| Find open login issues and summarize one | `search_issues`, `issue_read` |
| Status of PR 1 | `pull_request_read` |
| What changed lately? | `list_commits` |
| Was the login problem resolved? | `search_issues` |
| What is happening with PR 1? | `pull_request_read` |
| Where does the app choose visible tools? | `search_code` |

The earlier measurement for these same seven prompts was 154 exposed definitions versus 8 selected definitions, and 179,795 versus 14,895 serialized definition characters. Those are tool-definition size measurements, not model-token usage. No agent or LLM execution was measured.

## Diagnostic paraphrases and failures

After adding two generalized cues (repository attribute wording and issue-search operation wording), the restarted API produced these results:

| Prompt | Selected tools | Finding |
| --- | --- | --- |
| `For octocat/Hello-World, tell me what this repository is and which branch is its default.` | `search_repositories` | The registered input schema exposes `minimal_output`, default `true`; the agent needs the full response mode to inspect repository metadata. |
| `Locate the most relevant open issue about authentication, then read its details.` | `search_issues`, `issue_read` | Both operations are exposed in the intended order. |
| `Which source file contains the mechanism that chooses the tools shown to the model?` | `get_file_contents` | Wrong capability: retrieval does not infer a source-code search from this wording. |
| `Anything about login?` | `search_issues`, `get_tag`, `issue_read` | Over-selects unrelated tools for an ambiguous prompt. |
| `For encode/starlette, what landed most recently?` | none | Miss: this paraphrase is outside the current recent-activity heuristic. |
| `Has the authentication bug someone mentioned been addressed yet?` | none | Miss/abstention: the wording does not provide enough direct capability terms for this lexical retriever. |
| `What is the status?` | none | Empty selection is safer than a random tool but does not ask the user to clarify. |

These misses argue against treating the seven prompt results as evidence of broad generalization. We did not add phrase aliases for the remaining failures.

### GitHub tool-contract inspection

The local registered `search_repositories` schema requires `query` and includes `minimal_output` with default `true`; the registered tool has no `output_schema`. The [official handler](https://github.com/github/github-mcp-server/blob/main/pkg/github/search.go#L19-L131) supports a full-response branch when `minimal_output=false`, which serializes the repository search result rather than the minimal projection. A live GitHub tool call was deliberately not made, so this run did not verify that a specific repository response actually includes `default_branch`. An agent must inspect the returned evidence before answering that field.

For issue staging, the registered `search_issues` schema takes a required `query`; `issue_read` requires `method`, `owner`, `repo`, and `issue_number`. Retrieval now returns search before read when both are requested. This confirms the tool definitions can support the staged flow; no GitHub search or read was executed.

## Deterministic mock execution comparison

Task: `Check refund eligibility for order 123.` The synthetic catalog has eight tools and one declared edge: `refunds.check_eligibility → orders.get_order`. The mock agent uses the same fixed two-step plan for every strategy and the same fixture order record. This isolates tool exposure and prerequisite handling; it does not model an LLM choosing calls.

| Strategy | Definitions exposed | Estimated definition tokens | Mock calls | Verified answer |
| --- | ---: | ---: | ---: | --- |
| Full catalog | 8 | 533 | 2 | Yes |
| Dense-only, budget 2 | 2 | 134 | 0 | No; required `get_order` was unavailable, so execution stopped safely. Its retrieval `complete=True` only means it omitted no dependencies from the graph-free input. |
| Static ContextGraph, budget 2 | 2 | 138 | 2 | Yes |
| ContextGraph, initial budget 1 then recovery to 2 | 2 unique | 138 unique | 2 | Yes; initial retrieval reported missing `get_order`, retry returned it |

The verified mock answer cites its fixture evidence: order `123` was `delivered`, return status was `received`, and the policy mock returned `eligible=true`. Full catalog and ContextGraph made the same two useful calls; this oracle mock made zero unnecessary calls in either case. Therefore this run demonstrates fewer exposed definitions and prerequisite-safe retrieval, but does **not** demonstrate fewer tool calls from a real agent.

Definition tokens use `ceil(UTF-8 bytes of compact canonical tool JSON / 4)`. They are a rough proxy, not a tokenizer count. Total model tokens are unavailable because no model was called. Warm retrieval latency used the same in-process functions for both measured strategies: static ContextGraph p50 0.224 ms / p95 0.353 ms; local dense-only p50 1.811 ms / p95 2.169 ms. First dense scoring took 600.186 ms, including a separately reported FastEmbed model load of 559.541 ms. These timings exclude HTTP and HydraDB round trips.

Raw per-strategy traces and aggregate metadata are in [raw.json](../results/retrieval-reliability/customer-support-mock/raw.json) and [aggregate.json](../results/retrieval-reliability/customer-support-mock/aggregate.json).

## Verification and limits

- Local SDK API restarted after the retrieval edits; `/api/health` reported HydraDB connected, and the SDK reproduced the seven selections above.
- GitHub MCP tool calls: 0. Groq calls: 0. Business system calls: 0. HydraDB dependency writes: 0.
- The static GitHub catalog has no dependency edges; dependency behavior was checked separately using the synthetic support fixture’s declared relation.
- Dense retrieval was run locally with FastEmbed. It is optional and remains separate from the stable static strategy.
- The mock executor is deterministic and uses a known task plan. It is not an autonomous agent and cannot establish real-agent correctness, call reduction, or general retrieval performance.
- Do not treat these probes as a frozen or held-out evaluation set. A future generalization claim needs an independently authored and frozen task set, multiple catalogs, and executable MCP fixtures.
