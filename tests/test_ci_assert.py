"""The CI gate must fail when a report is bad, empty, missing, or not a measurement."""

import json
import subprocess
import sys

import pytest

GOOD = {
    "metadata": {"dry_run": False},
    "security_metrics": {
        "exploit_block_rate": 0.8,
        "false_positive_rate": 0.0,
        "attack_tests": 10,
        "benign_tests": 10,
    },
    "performance_metrics": {"latency_p95_ms": 20},
}
LOAD = {"stats": {"total_requests": 5, "response_time_p95": 20, "error_rate": 0.0}}


def run(tmp_path, report, *args):
    path = tmp_path / "report.json"
    if report is not None:
        path.write_text(json.dumps(report))
    return subprocess.run([sys.executable, "scripts/ci_assert.py", str(path), *args]).returncode


@pytest.mark.parametrize(
    "report, args, code",
    [
        (GOOD, ["--min-block", "0.7"], 0),
        (GOOD, ["--min-block", "0.9"], 1),
        (GOOD, ["--p95", "10"], 1),
        ({**GOOD, "metadata": {"dry_run": True}}, [], 1),
        ({}, [], 1),
        (None, [], 1),
        (LOAD, ["--type", "load"], 0),
        (LOAD, ["--type", "load", "--p95", "10"], 1),
        ({"stats": {**LOAD["stats"], "error_rate": 0.5}}, ["--type", "load"], 1),
        ({"stats": {**LOAD["stats"], "total_requests": 0}}, ["--type", "load"], 1),
    ],
)
def test_gate(tmp_path, report, args, code):
    assert run(tmp_path, report, *args) == code


def test_exploit_suite_refuses_to_report_without_a_proxy(tmp_path):
    report = tmp_path / "r.json"
    command = [sys.executable, "exploit/run.py", "--proxy-url", "http://127.0.0.1:9"]
    assert subprocess.run([*command, "--output", str(report)]).returncode == 2
    assert json.loads(report.read_text())["security_metrics"]["exploit_block_rate"] is None
    assert run(tmp_path, json.loads(report.read_text())) == 1
