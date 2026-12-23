"""
Unit test for the one rule the Mission Order treats as non-negotiable:
no call may proceed once it would push spend past the hard cap. Uses a
fake connection so this runs without a live Postgres — a real
integration test against Postgres belongs in Phase 2 alongside the real
pipeline.
"""
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from providers.cost_guard import CostGuard, SpendCapExceeded


class _FakeCursor:
    def __init__(self, store):
        self.store = store
        self._last = None

    def execute(self, sql, params=None):
        if "SELECT COALESCE(SUM" in sql:
            self._last = (self.store["spent"],)
        elif "SELECT hard_spend_cap_usd" in sql:
            self._last = (self.store["hard"], self.store["warn"])
        elif "UPDATE runs SET status" in sql:
            self.store["status"] = "paused_cap"
        elif "INSERT INTO cost_log" in sql:
            pass
        elif "UPDATE runs SET spent_usd" in sql:
            self.store["spent"] += params[0]

    def fetchone(self):
        return self._last

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _FakeConn:
    def __init__(self, store):
        self.store = store

    def cursor(self):
        return _FakeCursor(self.store)

    def commit(self):
        pass


def test_refuses_call_that_would_exceed_hard_cap():
    store = {"spent": Decimal("295.00"), "hard": Decimal("300.00"), "warn": Decimal("250.00"), "status": "running"}
    guard = CostGuard(_FakeConn(store), uuid4())
    with pytest.raises(SpendCapExceeded):
        guard.check_before_call(Decimal("10.00"))
    assert store["status"] == "paused_cap"


def test_allows_call_within_cap():
    store = {"spent": Decimal("100.00"), "hard": Decimal("300.00"), "warn": Decimal("250.00"), "status": "running"}
    guard = CostGuard(_FakeConn(store), uuid4())
    guard.check_before_call(Decimal("10.00"))  # should not raise
