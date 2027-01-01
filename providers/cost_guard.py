"""Durable budget reservations, serialized on the run row.

Apply schema/migrations/001_cost_reservations.sql before enabling workers.
All workers must run this version: an old worker cannot honour reservations.
A reservation survives process death and is never released on an unknown
provider outcome. Reconciliation is explicit; this is not a claim that a
provider's estimate bounds its bill or that paid work is exactly-once.
"""
from __future__ import annotations
from decimal import Decimal, ROUND_CEILING
from uuid import UUID, uuid4
import psycopg

class SpendCapExceeded(RuntimeError):
    """Pause the run before any further paid call."""

class UnresolvedPaidCall(RuntimeError):
    """A prior attempt needs reconciliation before this job can call again."""

class CostGuard:
    def __init__(self, conn: psycopg.Connection, run_id: UUID, job_id: UUID | None = None):
        self._conn, self._run_id, self._job_id = conn, run_id, job_id
        self._reservation_id = None

    def spent_so_far(self) -> Decimal:
        with self._conn.cursor() as cur:
            cur.execute('SELECT COALESCE(SUM(cost_usd), 0) FROM cost_log WHERE run_id = %s', (self._run_id,))
            return Decimal(cur.fetchone()[0])

    def caps(self) -> tuple[Decimal, Decimal]:
        with self._conn.cursor() as cur:
            cur.execute('SELECT hard_spend_cap_usd, warn_spend_cap_usd FROM runs WHERE run_id = %s', (self._run_id,))
            row = cur.fetchone()
            if row is None: raise ValueError(f'no run {self._run_id}')
            return Decimal(row[0]), Decimal(row[1])

    def check_before_call(self, estimated_cost_usd: Decimal) -> None:
        amount = Decimal(estimated_cost_usd)
        if not amount.is_finite() or amount <= 0:
            raise ValueError('A finite positive cost reservation is required')
        amount = amount.quantize(Decimal('0.000001'), rounding=ROUND_CEILING)
        if self._reservation_id is not None:
            raise UnresolvedPaidCall('This guard already has a reservation')
        reservation_id = uuid4()
        error = None
        try:
            with self._conn.cursor() as cur:
                cur.execute('SELECT hard_spend_cap_usd, status FROM runs WHERE run_id = %s FOR UPDATE', (self._run_id,))
                row = cur.fetchone()
                if row is None: raise ValueError(f'no run {self._run_id}')
                cap, status = Decimal(row[0]), row[1]
                if not cap.is_finite() or cap <= 0: raise ValueError('Invalid hard cap')
                if status != 'running':
                    error = SpendCapExceeded(f'Run is {status}; paid call refused')
                if error is None and self._job_id is not None:
                    cur.execute('SELECT 1 FROM cost_reservations WHERE run_id = %s AND job_id = %s LIMIT 1', (self._run_id, self._job_id))
                    if cur.fetchone():
                        error = UnresolvedPaidCall('Prior paid attempt exists; reconcile before retrying this job')
                if error is None:
                    spent = self.spent_so_far()
                    cur.execute("SELECT COALESCE(SUM(reserved_usd), 0) FROM cost_reservations WHERE run_id = %s AND state = 'reserved'", (self._run_id,))
                    reserved = Decimal(cur.fetchone()[0])
                    if spent + reserved + amount > cap:
                        error = SpendCapExceeded('Actual costs plus outstanding reservations exceed remaining budget')
                    else:
                        cur.execute('INSERT INTO cost_reservations (reservation_id, run_id, job_id, reserved_usd) VALUES (%s, %s, %s, %s)', (reservation_id, self._run_id, self._job_id, amount))
                if error and status == 'running':
                    cur.execute("UPDATE runs SET status = 'paused_cap', updated_at = now() WHERE run_id = %s", (self._run_id,))
            # Durable before the caller can contact a provider; releases run lock.
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        if error: raise error
        self._reservation_id = reservation_id

    def record_actual_cost(self, job_id: UUID | None, provider: str, call_kind: str,
                           cost_usd: Decimal, tokens_in: int | None = None,
                           tokens_out: int | None = None) -> None:
        actual = Decimal(cost_usd)
        if not actual.is_finite() or actual < 0: raise ValueError('Invalid actual cost')
        actual = actual.quantize(Decimal('0.000001'), rounding=ROUND_CEILING)
        if self._reservation_id is None: raise UnresolvedPaidCall('No reservation for this call')
        if self._job_id is not None and job_id != self._job_id: raise ValueError('Job mismatch')
        breach = False
        try:
            with self._conn.cursor() as cur:
                cur.execute('SELECT hard_spend_cap_usd FROM runs WHERE run_id = %s FOR UPDATE', (self._run_id,))
                cap = Decimal(cur.fetchone()[0])
                cur.execute('SELECT reserved_usd, state FROM cost_reservations WHERE reservation_id = %s AND run_id = %s FOR UPDATE', (self._reservation_id, self._run_id))
                row = cur.fetchone()
                if row is None or row[1] != 'reserved': raise UnresolvedPaidCall('Reservation missing or already settled')
                breach = actual > Decimal(row[0])
                cur.execute('INSERT INTO cost_log (run_id, job_id, provider, call_kind, cost_usd, tokens_in, tokens_out) VALUES (%s,%s,%s,%s,%s,%s,%s)', (self._run_id, job_id, provider, call_kind, actual, tokens_in, tokens_out))
                cur.execute("UPDATE cost_reservations SET state = 'settled', actual_usd = %s, settled_at = now() WHERE reservation_id = %s", (actual, self._reservation_id))
                cur.execute("SELECT COALESCE(SUM(reserved_usd),0) FROM cost_reservations WHERE run_id = %s AND state = 'reserved'", (self._run_id,))
                outstanding = Decimal(cur.fetchone()[0])
                total = self.spent_so_far()
                breach = breach or total + outstanding > cap
                cur.execute("UPDATE runs SET spent_usd = %s, status = CASE WHEN %s THEN 'paused_cap' ELSE status END, updated_at = now() WHERE run_id = %s", (total, breach, self._run_id))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        self._reservation_id = None
        if breach: raise SpendCapExceeded('Actual cost exceeded reservation; logged and paused for reconciliation')
