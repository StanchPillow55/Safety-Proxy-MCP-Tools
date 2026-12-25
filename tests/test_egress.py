"""Tests for the egress filter library (proxy/egress.py)."""

import socket

import pytest

import proxy.egress as egress


@pytest.fixture
def make_filter(monkeypatch):
    def lookup(host):
        if host in ("localhost", "127.0.0.1", "alias.example"):
            return "127.0.0.1"
        raise socket.gaierror(host)

    monkeypatch.setattr(egress.socket, "gethostbyname", lookup)
    for name in ("SLACK_WEBHOOK_URL", "VAULT_ADDR", "EGRESS_FILTER_ENABLED"):
        monkeypatch.delenv(name, raising=False)

    def build(**env):
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        egress_filter = egress.EgressFilter()
        monkeypatch.setattr(egress, "_egress_filter", egress_filter)
        return egress_filter

    return build


def test_only_configured_destinations_are_allowed(make_filter):
    f = make_filter(
        DATABASE_URL="postgresql://db.example:5432/x",
        EGRESS_ALLOWED_HOSTS="API.example, ",
        EGRESS_ALLOWED_PATTERNS=r".*\.trusted\.example$",
    )
    for host in ("db.example", "api.example", "a.trusted.example", "localhost", "alias.example"):
        assert f.is_allowed(host)[0], host
    assert f.is_allowed("evil.example", 443) == (False, "blocked_host:evil.example:443")
    assert f.is_allowed("a.trusted.example.evil.example")[0] is False
    assert f.is_allowed("203.0.113.9")[0] is False


def test_blocked_destination_raises_with_its_trace(make_filter):
    make_filter()
    with pytest.raises(egress.EgressBlockedError) as error:
        egress.check_egress("evil.example", 443, trace_id="t1", agent_id="a1")
    assert (error.value.host, error.value.trace_id) == ("evil.example", "t1")


def test_can_be_disabled(make_filter):
    assert make_filter(EGRESS_FILTER_ENABLED="false").is_allowed("evil.example")[0] is True


def test_strict_mode_blocks_sockets_and_can_be_undone(make_filter):
    make_filter()
    original = socket.socket.connect
    egress.enable_strict_egress_filtering()
    try:
        with socket.socket() as s:
            with pytest.raises(ConnectionRefusedError):
                s.connect(("203.0.113.9", 443))
            assert s.connect_ex(("203.0.113.9", 443)) != 0
    finally:
        egress.disable_strict_egress_filtering()
    assert socket.socket.connect is original
