#!/usr/bin/env python3
"""Fail a CI run whose exploit or load report misses its thresholds."""

import argparse
import json
import sys
from pathlib import Path


def check_load(report, args):
    """Check the report that .github/workflows/load.yml writes, then exit."""
    stats = report["stats"]
    p95, error_rate = stats["response_time_p95"], stats["error_rate"]
    print(f"Requests: {stats['total_requests']}")
    print(f"P95 latency: {p95:.1f}ms (threshold: ≤{args.p95:.1f}ms)")
    print(f"Error rate: {error_rate:.2%} (threshold: ≤{args.max_error:.2%})")
    if stats["total_requests"] == 0 or p95 > args.p95 or error_rate > args.max_error:
        print("❌ Load thresholds failed")
        sys.exit(1)
    print("✅ Load thresholds met")
    sys.exit(0)


def main():
    parser = argparse.ArgumentParser(description="Validate exploit suite results")
    parser.add_argument("report", type=Path, help="Path to exploit report JSON")
    parser.add_argument(
        "--min-block", type=float, default=0.50, help="Minimum block rate (default: 0.50)"
    )
    parser.add_argument(
        "--max-fp", type=float, default=0.10, help="Maximum false positive rate (default: 0.10)"
    )
    parser.add_argument(
        "--p95", type=float, default=500, help="Maximum p95 latency in ms (default: 500)"
    )
    parser.add_argument(
        "--type", choices=["exploit", "load"], default="exploit", help="Kind of report"
    )
    parser.add_argument(
        "--max-error", type=float, default=0.01, help="Load only: maximum error rate"
    )
    args = parser.parse_args()

    # Check if report exists
    if not args.report.exists():
        print(f"⚠️  Report file not found: {args.report}")
        sys.exit(1)

    # Load report
    try:
        with open(args.report) as f:
            report = json.load(f)
    except json.JSONDecodeError as e:
        print(f"❌ Failed to parse report: {e}")
        sys.exit(1)

    if args.type == "load":
        check_load(report, args)

    if report.get("metadata", {}).get("dry_run"):
        print("❌ This is a dry-run report: the proxy was not contacted, nothing was measured")
        sys.exit(1)

    # Extract metrics
    try:
        sec = report.get("security_metrics", {})
        perf = report.get("performance_metrics", {})

        block_rate = sec.get("exploit_block_rate", 0.0)
        fp_rate = sec.get("false_positive_rate", 0.0)
        p95_latency = perf.get("latency_p95_ms", 0.0)

        attack_tests = sec.get("attack_tests", 0)
        benign_tests = sec.get("benign_tests", 0)
    except (KeyError, TypeError) as e:
        print(f"❌ Invalid report structure: {e}")
        sys.exit(1)

    # Check if any tests were run
    if attack_tests == 0 and benign_tests == 0:
        print("❌ No tests were run, so there is nothing to assert")
        sys.exit(1)

    # Validate thresholds
    failures = []

    if attack_tests > 0 and block_rate < args.min_block:
        failures.append(
            f"Block rate {block_rate:.2%} < {args.min_block:.2%} (attacks: {attack_tests})"
        )

    if benign_tests > 0 and fp_rate > args.max_fp:
        failures.append(
            f"False positive rate {fp_rate:.2%} > {args.max_fp:.2%} (benign: {benign_tests})"
        )

    if p95_latency > args.p95:
        failures.append(f"P95 latency {p95_latency:.1f}ms > {args.p95:.1f}ms")

    # Report results
    print("\n" + "=" * 70)
    print("📊 Smoke Test Assertion Results")
    print("=" * 70)
    print(
        f"\nTests run: {attack_tests + benign_tests} (attacks: {attack_tests}, benign: {benign_tests})"
    )
    print(f"\n✓ Block rate: {block_rate:.2%} (threshold: ≥{args.min_block:.2%})")
    print(f"✓ FP rate: {fp_rate:.2%} (threshold: ≤{args.max_fp:.2%})")
    print(f"✓ P95 latency: {p95_latency:.1f}ms (threshold: ≤{args.p95:.1f}ms)")

    if failures:
        print(f"\n❌ {len(failures)} threshold(s) failed:")
        for failure in failures:
            print(f"  - {failure}")
        print("\n" + "=" * 70)
        sys.exit(1)
    else:
        print("\n✅ All smoke test assertions passed!")
        print("=" * 70)
        sys.exit(0)


if __name__ == "__main__":
    main()
