import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import retrieval_quality_benchmark as benchmark


def test_frozen_readiness_datasets_verify_checksums_and_have_grouped_splits():
    dev, dev_sha = benchmark.load_dataset(ROOT / "evaluation/retrieval-readiness-development.json")
    hold, hold_sha = benchmark.load_dataset(ROOT / "evaluation/retrieval-readiness-holdout.json")
    checks = {}
    for row in (ROOT / "evaluation/retrieval-readiness.sha256").read_text().splitlines():
        digest, name = row.split(maxsplit=1)
        checks[name.strip()] = digest
    assert dev_sha == checks["evaluation/retrieval-readiness-development.json"]
    assert hold_sha == checks["evaluation/retrieval-readiness-holdout.json"]
    assert {case["family"] for case in dev["tasks"]}.isdisjoint(
        {case["family"] for case in hold["tasks"]})
    assert len(dev["tasks"]) == 16
    assert len(hold["tasks"]) == 18


def test_dependency_closure_respects_budget_and_reports_unmet_prerequisite():
    selected, missing = benchmark.closure(["action", "unrelated"], [("action", "resolver")], 2)
    assert selected == ["action", "unrelated"]
    assert missing == ["resolver"]
    selected, missing = benchmark.closure(["action"], [("action", "resolver")], 2)
    assert selected == ["action", "resolver"]
    assert missing == []


def test_rrf_is_stable_and_deduplicates_candidates():
    assert benchmark.rank_fusion(["a", "b"], ["b", "c"], 3) == ["b", "a", "c"]


def test_tool_set_metrics_distinguish_supported_and_unsupported():
    class Tool:
        def __init__(self, ident):
            self.id = ident
        def model_dump(self, mode="json"):
            return {"id": self.id}

    tools = {"supported": Tool("supported"), "noise": Tool("noise")}
    tokenizer = type("Tokenizer", (), {"encode": lambda self, value: value.split()})()
    result = benchmark.metrics(["supported", "noise"], {"supported"}, tools, tokenizer)
    assert result["required_tool_recall"] == 1.0
    assert result["precision"] == .5
    assert result["complete_task_set"] is True
    unsupported = benchmark.metrics(["noise"], set(), tools, tokenizer)
    assert unsupported["unsupported_task_tools"] == 1
    assert unsupported["required_tool_recall"] is None


def test_threshold_sweep_calibrates_on_dev_and_keeps_holdout_as_report_only():
    class Tool:
        id = "tools.ticket"
        name = "Ticket details"
        description = "Read ticket status and comments"

    dev = [
        {"id": "D1", "task": "Read ticket status", "required_tools": ["tools.ticket"]},
        {"id": "D2", "task": "Send a meeting invite", "required_tools": []},
    ]
    holdout = [{"id": "H1", "task": "Show the ticket discussion", "required_tools": ["tools.ticket"]}]
    report = benchmark.threshold_sweep(dev, holdout, [Tool()], 5)
    assert report["selected_on_development"] in report["factors"]
    assert report["untouched_holdout_at_current_default"]["rows"][0]["id"] == "H1"
    assert report["untouched_holdout_at_development_selected_factor"]["rows"][0]["id"] == "H1"
    assert "does not change" in report["warning"]
