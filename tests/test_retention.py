"""Offline tests for the retention policy configuration and dry-run safety.

The thinning SQL itself was checked against PostgreSQL with synthetic rows in a
rolled-back transaction (see CHANGELOG, 2026-11-28 retention entry).
"""

from contextlib import contextmanager

import backend.app.services.retention as retention
from backend.app.services.retention import RetentionPolicy


def test_default_tiers():
    policy = RetentionPolicy()
    assert policy.tiers == [(48, 168, 1), (168, 720, 6)]
    assert policy.notable_days == 365


def test_policy_reads_environment(monkeypatch):
    monkeypatch.setenv("LUVIA_RETAIN_FULL_HOURS", "24")
    monkeypatch.setenv("LUVIA_RETAIN_ROUTINE_DAYS", "14")
    monkeypatch.setenv("LUVIA_RETAIN_IMD_DAYS", "not-a-number")
    policy = RetentionPolicy.from_env()
    assert policy.tiers[0] == (24, 168, 1)
    assert policy.tiers[1] == (168, 336, 6)
    assert policy.imd_warning_days == 30  # invalid value falls back to the default


class FakeResult:
    rowcount = 2

    def scalars(self):
        return iter([101, 102])

    def scalar(self):
        return 3


class RecordingConnection:
    def __init__(self, log):
        self.log = log

    def execute(self, query, params=None):
        self.log.append(str(query))
        return FakeResult()


class RecordingEngine:
    def __init__(self):
        self.log = []

    @contextmanager
    def connect(self):
        yield RecordingConnection(self.log)

    @contextmanager
    def begin(self):
        yield RecordingConnection(self.log)


def test_dry_run_never_deletes(monkeypatch):
    fake = RecordingEngine()
    monkeypatch.setattr(retention, "engine", fake)

    report = retention.run_retention(apply=False, policy=RetentionPolicy())

    assert not any("DELETE" in sql for sql in fake.log)
    assert all("deleted" not in step for step in report["steps"])
    assert report["steps"][0]["matched"] == 2


def test_apply_deletes_matched_events(monkeypatch):
    fake = RecordingEngine()
    monkeypatch.setattr(retention, "engine", fake)

    retention.run_retention(apply=True, policy=RetentionPolicy())

    assert any("DELETE FROM events" in sql for sql in fake.log)
    assert any("DELETE FROM official_alerts" in sql for sql in fake.log)
    assert any("DELETE FROM imd_district_warnings" in sql for sql in fake.log)
    assert any("DELETE FROM air_quality" in sql for sql in fake.log)
