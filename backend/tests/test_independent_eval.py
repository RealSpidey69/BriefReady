"""The independent evaluation runs offline and keeps its safety comparison."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "eval" / "independent.py"


def load():
    spec = importlib.util.spec_from_file_location("independent_eval", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cases_are_annotated_consistently():
    module = load()
    assert len(module.CASES) >= 10
    for case in module.CASES:
        for gold in case["stated"]:
            assert gold["phrase"] in case["request"], case["id"]
        for phrase in case["must_not_confirm"]:
            assert phrase in case["request"], case["id"]
        assert case["gaps"], case["id"]


def test_offline_run_reports_both_paths(capsys):
    load().main([])
    report = json.loads(capsys.readouterr().out)
    assert report["provider"] == "mock" and report["cases"] >= 10
    for path in ("raw_provider_output", "briefready_workflow"):
        summary = report[path]
        assert summary["stated_requirements_found"]["denominator"] > 0
        assert summary["missing_decisions_raised"]["denominator"] > 0
    assert "brief_approval_refused" in report["briefready_workflow"]


def test_live_provider_without_key_stops_instead_of_using_mock():
    with pytest.raises(SystemExit, match="No key found for gemini"):
        load().main(["--provider", "gemini"])
