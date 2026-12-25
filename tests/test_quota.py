"""Tests for usage tracking, soft quotas and reconciliation with the decision log.

Redis is replaced by a small in-memory stand-in that implements the calls proxy/quota.py makes.
"""

import fnmatch
from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import proxy.quota as quota
from proxy.models import Base, Decision
from proxy.quota import QuotaConfig, UsageMetrics, UsageTracker
from scripts import reconcile_usage


class FakeRedis:
    def __init__(self):
        self.data = {}
        self.ttl = {}

    def ping(self):
        return True

    def pipeline(self):
        return self

    def execute(self):
        return []

    def hincrby(self, key, field, amount):
        fields = self.data.setdefault(key, {})
        fields[field] = str(int(fields.get(field, 0)) + amount)

    def expire(self, key, seconds):
        self.ttl[key] = seconds

    def hgetall(self, key):
        return self.data.get(key, {})

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value

    def scan_iter(self, pattern):
        return [k for k in self.data if fnmatch.fnmatchcase(k, pattern)]


@pytest.fixture
def tracker(monkeypatch):
    monkeypatch.setenv("USAGE_TRACKING_ENABLED", "true")
    monkeypatch.setattr(quota.redis, "from_url", lambda *a, **k: FakeRedis())
    tracker = UsageTracker()
    monkeypatch.setattr(quota, "_usage_tracker", tracker)
    return tracker


@pytest.fixture
def no_redis(monkeypatch):
    def refuse(*args, **kwargs):
        raise ConnectionError("refused")

    monkeypatch.setattr(quota.redis, "from_url", refuse)
    monkeypatch.setattr(quota, "_usage_tracker", None)


def track(tracker, times=1, decision="allow", agent_id="agent-1", **kwargs):
    for _ in range(times):
        status = tracker.track_request(
            **{
                "tenant_id": "acme",
                "agent_id": agent_id,
                "bytes_in": 100,
                "bytes_out": 200,
                "latency_ms": 10,
                "decision": decision,
                "model_inferences": 2,
                **kwargs,
            }
        )
    return status


def today():
    return datetime.utcnow().strftime("%Y-%m-%d")


class TestTracking:
    def test_counts_every_dimension(self, tracker):
        track(tracker, times=3)
        usage = track(tracker, decision="deny").usage
        assert usage.request_count == 4
        assert (usage.decisions_allowed, usage.decisions_denied) == (3, 1)
        assert (usage.bytes_in, usage.bytes_out) == (400, 800)
        assert (usage.policy_evaluations, usage.model_inferences) == (4, 8)
        assert usage.to_dict()["avg_latency_ms"] == 10

    def test_agents_and_tenants_are_separate(self, tracker):
        track(tracker)
        track(tracker, agent_id="agent-2")
        track(tracker, tenant_id="other")
        assert tracker.get_usage("acme", "agent-1", today()).request_count == 1

    def test_counters_expire_after_90_days(self, tracker):
        track(tracker)
        assert list(tracker.redis_client.ttl.values()) == [90 * 24 * 60 * 60]

    def test_without_redis_tracking_is_off_and_harmless(self, no_redis):
        tracker = UsageTracker()
        assert tracker.enabled is False
        assert track(tracker).usage.request_count == 0


def test_cost_matches_the_example_in_the_billing_guide(tracker):
    usage = UsageMetrics(
        agent_id="a",
        request_count=10_000,
        bytes_in=512 * 1024 * 1024,
        bytes_out=512 * 1024 * 1024,
        policy_evaluations=10_000,
        model_inferences=20_000,
    )
    assert tracker._calculate_cost(usage) == Decimal("221.24")


class TestQuota:
    @pytest.mark.parametrize(
        "requests, expected, exceeded",
        [
            (7, None, False),
            (8, "warning", False),
            (9, "critical", False),
            (10, "exceeded", True),
        ],
    )
    def test_thresholds(self, tracker, requests, expected, exceeded):
        tracker.set_quota_config("acme", "agent-1", QuotaConfig(max_requests_per_day=10))
        status = track(tracker, times=requests)
        assert status.exceeded is exceeded
        if expected:
            assert expected in status.warnings[0]
        else:
            assert status.warnings == []

    def test_bytes_and_cost_limits(self, tracker):
        config = QuotaConfig(max_bytes_per_day=300, max_cost_per_day=Decimal("0.02"))
        tracker.set_quota_config("acme", "agent-1", config)
        warnings = " ".join(track(tracker).warnings)
        assert "Bytes quota exceeded" in warnings
        assert "Cost quota exceeded" in warnings

    def test_config_survives_a_round_trip(self, tracker):
        config = QuotaConfig(
            max_requests_per_day=5, max_cost_per_day=Decimal("1.5"), hard_limit=True
        )
        tracker.set_quota_config("acme", "agent-1", config)
        assert tracker.get_quota_config("acme", "agent-1") == config


def test_report_covers_the_range(tracker):
    key = tracker._get_usage_key("acme", "agent-1", "2025-01-02")
    tracker.redis_client.hincrby(key, "request_count", 5)
    report = tracker.generate_usage_report(
        "acme", "agent-1", start_date=date(2025, 1, 1), end_date=date(2025, 1, 31)
    )
    assert report["period"]["days"] == 31
    assert report["usage"]["request_count"] == 5
    assert [d["period"] for d in report["daily_breakdown"]] == ["2025-01-02"]


class TestHTTP:
    @pytest.fixture
    def client(self, monkeypatch):
        import proxy.config
        from proxy.main import app

        monkeypatch.setenv("AGENT_ALLOWLIST_PATH", "config/agent_allowlists.yaml")
        monkeypatch.setattr(proxy.config, "_limits_config", None)
        return TestClient(app)

    def test_each_evaluated_call_is_counted(self, client, tracker):
        response = client.post(
            "/mcp/call",
            json={
                "context": {"agent_id": "billed", "tool": "read_file", "op": "read"},
                "input": {"path": "a.txt"},
            },
        )
        assert response.status_code == 200
        usage = tracker.get_usage("default", "billed", today())
        assert usage.request_count == 1
        assert usage.bytes_in > 0 and usage.bytes_out > 0

    def test_admin_endpoints(self, client, tracker):
        response = client.post(
            "/admin/usage/quota", json={"agent_id": "billed", "max_requests_per_day": 10}
        )
        assert response.status_code == 200
        track(tracker, times=9, tenant_id="default", agent_id="billed")

        status = client.get("/admin/usage/quota/status", params={"agent_id": "billed"}).json()
        assert status["utilization"]["requests"] == 90.0
        assert "critical" in status["warnings"][0]

        report = client.get("/admin/usage/report", params={"agent_id": "billed"}).json()
        assert report["usage"]["request_count"] == 9

    def test_no_redis_is_an_error_not_zero_usage(self, client, no_redis):
        response = client.get("/admin/usage/report", params={"agent_id": "billed"})
        assert response.status_code == 503


class TestReconciliation:
    DAY = date(2025, 1, 15)

    @pytest.fixture
    def db(self, tmp_path, monkeypatch):
        engine = create_engine(f"sqlite:///{tmp_path}/decisions.db")
        Base.metadata.create_all(engine)
        session = sessionmaker(bind=engine)
        monkeypatch.setattr(reconcile_usage, "SessionLocal", session)
        return session

    def log(self, db, count, agent_id="agent-1", at=datetime(2025, 1, 15, 23, 59, 59, 500000)):
        with db() as session:
            for _ in range(count):
                session.add(Decision(ts=at, tenant_id="acme", agent_id=agent_id, allow=True))
            session.commit()

    def count(self, tracker, count, agent_id="agent-1"):
        key = tracker._get_usage_key("acme", agent_id, self.DAY.isoformat())
        tracker.redis_client.hincrby(key, "request_count", count)

    @pytest.mark.parametrize(
        "redis_count, db_count, expected",
        [
            (200, 200, "PASS"),
            (198, 200, "PASS"),
            (197, 200, "FAIL"),
            (5, 0, "FAIL"),
            (0, 5, "FAIL"),
        ],
    )
    def test_tolerance(self, tracker, db, redis_count, db_count, expected):
        self.count(tracker, redis_count)
        self.log(db, db_count)
        result = reconcile_usage.reconcile_usage("acme", "agent-1", "2025-01-15")
        assert result["accuracy_check"] == expected

    def test_run_finds_agents_known_to_only_one_side(self, tracker, db):
        self.count(tracker, 1, agent_id="redis:only")
        self.log(db, 1, agent_id="db-only")
        self.log(db, 1, agent_id="next-day", at=datetime(2025, 1, 16))
        results = reconcile_usage.run_reconciliation(days=1, today=date(2025, 1, 16))
        assert [r["agent_id"] for r in results] == ["db-only", "redis:only"]
        assert all(r["accuracy_check"] == "FAIL" for r in results)

    def test_without_redis_it_refuses_to_compare(self, no_redis, db, monkeypatch, capsys):
        monkeypatch.setattr("sys.argv", ["reconcile_usage.py"])
        assert reconcile_usage.main() == 2
        assert "Redis" in capsys.readouterr().err
