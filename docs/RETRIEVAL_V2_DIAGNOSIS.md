# Historical retrieval loss diagnosis

This is a reconstruction of the saved diagnostic traces for H01, H02, H05, H07, H09, H11, H14, and H15. It is diagnostic-only: these already inspected traces were not used to select or tune retrieval-v2. The exact per-task candidate lists, ranks, floating-point scores, historical selected IDs, and description overlap flags are in [`results/retrieval-v2/diagnosis.json`](../results/retrieval-v2/diagnosis.json).

Labels in these records were assistant-authored and contract-checked, not independently verified by a human. Therefore label ambiguity is an unresolved confound rather than a proven cause for any individual miss. The description notes below report measurable task-vocabulary overlap; they do not prove that descriptions caused the miss.

## Miss causes by case

Ranks below are one-based. Static score cutoff is `max(1, 0.65 × best static score)`, with only the surviving candidates eligible for the final top-eight budget. BM25, dense, and RRF reconstructed candidate ranks are shown against the prior top-five rank budget. Scores are the scores recorded/reconstructed for those historical arms; RRF is reciprocal-rank fusion with `k=60`.

| Case | Expected tool(s) | Static ContextGraph | BM25 | FastEmbed dense | BM25 + dense RRF | Trace diagnosis |
|---|---|---|---|---|---|---|
| H01 | `append_file` | #4, 4.576983; cutoff 4.944368, dropped | #2, 8.203489 | #1, 0.329939 | #1, 0.032522 | Static score truncation. BM25, dense, and fusion each ranked it within budget. |
| H02 | `copy_file` | no candidate, score 0 | #14, 0.766395 | #6, 0.254488 | no top-five candidate, score 0 | Static candidate generation failed on lexical wording. BM25 and dense generated a candidate, but rank truncation removed it. RRF did not include it in either top-five input list. Description overlap was zero for “Duplicate … under a second filename.” |
| H05 | `write_file` | #11, 3.508701; survives score cutoff 3.154138, outside top eight | #12, 2.064299 | #5, 0.274054 | #7, 0.015385 | Static, BM25, and RRF final-rank truncation. Dense placed it at the five-tool boundary. Only `content` overlaps the task wording in the description flag check. |
| H07 | `read_multiple_files` | no candidate, score 0 | #20, 0.753403 | #3, 0.184438 | #6, 0.015873 | Static candidate generation failed; BM25 and fusion rank truncation; dense ranked inside budget. Description overlap was zero for “Collect the text from both sandbox documents in a single response.” |
| H09 | `git_branch` | #6, 4.361221; cutoff 6.491211, dropped | #3, 7.912658 | #3, 0.363878 | #2, 0.031746 | Static score truncation; the other arms ranked it within budget. |
| H11 | `git_checkout` | no candidate, score 0 | #7, 3.692579 | #8, 0.276640 | no top-five candidate, score 0 | Static candidate generation failed. BM25 and dense generated it below their five-tool budget; RRF did not include it. Description overlap was zero for “Switch the disposable repository over to its existing main branch.” |
| H14 | `git_log`, `git_show` | both score 1.912948 at #5/#6; cutoff 3.315777, both dropped | #8, 2.641147 / #12, 2.179793 | #2, 0.407725 / #1, 0.454542 | #4, 0.016129 / #3, 0.016393 | Static score truncation removed both. BM25 ranks were beyond five; dense and fusion retained both. The descriptions overlap only on `commit`, while the task asks for history and a particular commit's details. |
| H15 | `query-docs`, `resolve-library-id` | `resolve-library-id` #1, 41.953831 survives; `query-docs` #2, 21.566459 is below cutoff 27.269990 | #2, 15.973460 / #1, 20.094174 | #1, 0.517546 / #2, 0.498098 | #1, 0.032522 / #2, 0.032522 | Static score truncation removed `query-docs`, leaving only the resolver. The resolver-to-query direction is not inferred from a prerequisite edge; closure only adds prerequisites from a selected dependent. Other arms ranked both in budget. |

## Copy-file and checkout controls

The historical bounded strategies all missed H02 `copy_file` and H11 `git_checkout`; full-catalog exposure is not counted as a retrieval strategy and necessarily contains both. Copy-file had zero static lexical score, BM25 rank 14, dense rank 6, and no RRF candidate in the top-five lists. Checkout had zero static score, BM25 rank 7, dense rank 8, and no RRF candidate in the top-five lists. This points to a combination of candidate-generation vocabulary gaps and a strict final rank budget; it is not evidence that those tools were absent from the catalog.

The copy, multi-file read, and checkout task phrasings have no shared lexical terms with the labeled tool descriptions under the saved overlap check. That supports a tool-description quality review, but the assistant-authored labels were not independently adjudicated, so the diagnosis cannot rule out alternative valid tool sets or prove that description wording alone caused the misses.

## Per-case attribution summary

- **Candidate generation:** H02/H07/H11 static scores were zero. H02/H11 also had no RRF candidate because neither appeared in the bounded dense/BM25 lists supplied to fusion.
- **Score truncation:** H01, H09, H14, and H15 static misses fell below the 65% relative-score cutoff. H05 survived that cutoff but was outside the final top-eight budget.
- **Ranking/final budget:** BM25 dropped H02/H05/H07/H11/H14 at ranks 14/12/20/7/8 and 12; dense dropped H02/H11 at ranks 6 and 8; fusion dropped H05/H07 at ranks 7 and 6. H01/H09/H14/H15 were within their BM25/dense/fusion budgets.
- **Dependency expansion:** No evidence shows expansion caused the H01/H02/H05/H07/H09/H11/H14 misses. On H15, selecting the prerequisite resolver cannot pull in its dependent query tool; the direct cause in the trace is that query-docs was score-truncated.
- **Label ambiguity:** Not independently testable from the assistant-authored labels. It remains a material uncertainty, especially where multiple smaller read or Git tools could potentially compose the requested action.
- **Description quality:** Zero task-term overlap was flagged for H02, H07, and H11; one shared term for H05; `commit` for both H14 labels. These are review signals, not causal proof.

## Reproduction

With the pinned local catalog imported and local FastEmbed available:

```bash
PYTHONPATH=. python scripts/diagnose_retrieval_losses.py
```

The script reads the saved historical raw task traces at `results/retrieval-readiness/per_task.json`, reconstructs ranks/scores against the pinned catalog, and writes `results/retrieval-v2/diagnosis.json`. It does not modify task labels or use the historical cases to train or tune v2.
