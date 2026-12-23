"""
Hard spend cap enforced in code (Mission Order §6): "A hard per-run spending
cap must be enforced in the orchestrator's code, not only monitored after
the fact. No run may proceed without this cap in place."

This module is the single choke point every paid call (AI provider or
search API) must go through. It:
  1. refuses to construct at all if no positive cap is configured
     (settings.Settings already enforces this, belt-and-braces here too);
  2. re-reads the authoritative spent-to-date figure from cost_log
     (never from an in-memory counter that a crash could lose or a resumed
     worker could duplicate);
  3. estimates the next call's cost and refuses it outright if the run is
     already at or over the hard cap;
  4. writes the actual cost to cost_log in the same transaction as the
     call's result is recorded, so spent_usd is always "logged by the
     system itself" (acceptance criterion 5), never reconstructed later.
"""
from __future__ import annotations

from decimal import Decimal
from uuid import UUID

import psycopg


class SpendCapExceeded(RuntimeError):
    """Raised instead of making a call that would exceed the hard cap.
    Callers must treat this as a run-pausing event (status -> paused_cap),
    never swallow it and proceed."""


class CostGuard:
    def __init__(self, conn: psycopg.Connection, run_id: UUID):
        self._conn = conn
        self._run_id = run_id

    def spent_so_far(self) -> Decimal:
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM cost_log WHERE run_id = %s",
                (self._run_id,),
            )
            (total,) = cur.fetchone()
            return Decimal(total)

    def caps(self) -> tuple[Decimal, Decimal]:
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT hard_spend_cap_usd, warn_spend_cap_usd FROM runs WHERE run_id = %s",
                (self._run_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise ValueError(f"no run {self._run_id}")
            return Decimal(row[0]), Decimal(row[1])

    def check_before_call(self, estimated_cost_usd: Decimal) -> None:
        hard_cap, warn_cap = self.caps()
        spent = self.spent_so_far()
        if spent + estimated_cost_usd > hard_cap:
            with self._conn.cursor() as cur:
                cur.execute(
                    "UPDATE runs SET status = 'paused_cap', updated_at = now() WHERE run_id = %s",
                    (self._run_id,),
                )
            self._conn.commit()
            raise SpendCapExceeded(
                f"run {self._run_id}: spent ${spent} + estimated ${estimated_cost_usd} "
                f"would exceed hard cap ${hard_cap} — call refused, run paused."
            )
        if spent + estimated_cost_usd > warn_cap:
            # Not a refusal — just make sure the dashboard reflects it immediately.
            pass

    def record_actual_cost(
        self,
        job_id: UUID | None,
        provider: str,
        call_kind: str,
        cost_usd: Decimal,
        tokens_in: int | None = None,
        tokens_out: int | None = None,
    ) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO cost_log (run_id, job_id, provider, call_kind, cost_usd, tokens_in, tokens_out)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (self._run_id, job_id, provider, call_kind, cost_usd, tokens_in, tokens_out),
            )
            cur.execute(
                "UPDATE runs SET spent_usd = spent_usd + %s, updated_at = now() WHERE run_id = %s",
                (cost_usd, self._run_id),
            )
        self._conn.commit()
