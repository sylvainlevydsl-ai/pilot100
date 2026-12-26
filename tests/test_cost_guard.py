"""Real PostgreSQL tests; no provider calls and no production database.
Set PILOT100_TEST_DSN to a disposable PostgreSQL database. Each test uses a
fresh private schema, never the production schema or pgvector extension.
"""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
from pathlib import Path
from threading import Barrier
from uuid import uuid4
import os
import subprocess
import sys
import pytest
import psycopg
from providers.cost_guard import CostGuard, SpendCapExceeded, UnresolvedPaidCall

@pytest.fixture
def db():
    dsn=os.environ.get('PILOT100_TEST_DSN')
    if not dsn: pytest.skip('PILOT100_TEST_DSN not configured')
    schema='test_budget_'+uuid4().hex
    admin=psycopg.connect(dsn,autocommit=True)
    admin.execute(f'CREATE SCHEMA {schema}')
    def connect(): return psycopg.connect(dsn, options=f'-c search_path={schema},public')
    with connect() as conn:
        conn.execute('''CREATE TABLE runs(run_id UUID PRIMARY KEY, hard_spend_cap_usd NUMERIC(12,6), warn_spend_cap_usd NUMERIC(12,6), spent_usd NUMERIC(12,6) DEFAULT 0, status TEXT DEFAULT 'running', updated_at TIMESTAMPTZ DEFAULT now()); CREATE TABLE jobs(job_id UUID PRIMARY KEY); CREATE TABLE cost_log(id BIGSERIAL PRIMARY KEY,run_id UUID REFERENCES runs,job_id UUID REFERENCES jobs,provider TEXT,call_kind TEXT,cost_usd NUMERIC(12,6),tokens_in INT,tokens_out INT);''')
        conn.execute(Path('schema/migrations/001_cost_reservations.sql').read_text())
    yield connect,dsn,schema
    admin.execute(f'DROP SCHEMA {schema} CASCADE');admin.close()

def seed(db, spent='299', cap='300'):
    run,job=uuid4(),uuid4()
    with db[0]() as c:
        c.execute('INSERT INTO runs(run_id,hard_spend_cap_usd,warn_spend_cap_usd,spent_usd) VALUES (%s,%s,%s,%s)',(run,D(cap),D(cap),D(spent)))
        c.execute('INSERT INTO jobs VALUES (%s)',(job,))
        c.execute("INSERT INTO cost_log(run_id,provider,call_kind,cost_usd) VALUES (%s,'fixture','seed',%s)",(run,D(spent)))
    return run,job

def scalar(db,sql,args=()):
    with db[0]() as c: return c.execute(sql,args).fetchone()[0]

def test_refuses_call_that_would_exceed_hard_cap(db):
    run,job=seed(db,'295')
    with db[0]() as c:
        with pytest.raises(SpendCapExceeded): CostGuard(c,run,job).check_before_call(D('10'))
    assert scalar(db,'SELECT status FROM runs WHERE run_id=%s',(run,))=='paused_cap'
    assert scalar(db,'SELECT count(*) FROM cost_reservations')==0

def test_allows_call_within_cap(db):
    run,job=seed(db,'100')
    with db[0]() as c: CostGuard(c,run,job).check_before_call(D('10'))
    assert scalar(db,"SELECT SUM(reserved_usd) FROM cost_reservations WHERE state='reserved'")==D('10')

def test_concurrent_workers_cannot_both_spend_last_dollar(db):
    run,_=seed(db); barrier=Barrier(2)
    def worker(_):
        with db[0]() as c:
            guard=CostGuard(c,run);barrier.wait(timeout=5)
            try: guard.check_before_call(D('.75'));return True
            except SpendCapExceeded:return False
    with ThreadPoolExecutor(2) as pool: accepted=list(pool.map(worker,range(2)))
    assert sum(accepted)==1
    assert scalar(db,"SELECT SUM(reserved_usd) FROM cost_reservations WHERE state='reserved'")==D('.75')
    assert scalar(db,'SELECT SUM(cost_usd) FROM cost_log')==D('299')

def test_process_killed_after_reservation_does_not_free_budget(db):
    run,job=seed(db)
    script='''import os,signal,psycopg\nfrom decimal import Decimal\nfrom uuid import UUID\nfrom providers.cost_guard import CostGuard\nc=psycopg.connect(os.environ['BUDGET_TEST_DSN'],options=os.environ['BUDGET_TEST_OPTIONS'])\nCostGuard(c,UUID(os.environ['BUDGET_TEST_RUN']),UUID(os.environ['BUDGET_TEST_JOB'])).check_before_call(Decimal('.75'))\nos.kill(os.getpid(),signal.SIGKILL)'''
    env={**os.environ,'BUDGET_TEST_DSN':db[1],'BUDGET_TEST_OPTIONS':f'-c search_path={db[2]},public','BUDGET_TEST_RUN':str(run),'BUDGET_TEST_JOB':str(job)}
    p=subprocess.run([sys.executable,'-c',script],env=env,timeout=10)
    assert p.returncode==-9
    with db[0]() as c:
        with pytest.raises(SpendCapExceeded):CostGuard(c,run).check_before_call(D('.75'))
    assert scalar(db,"SELECT SUM(reserved_usd) FROM cost_reservations WHERE state='reserved'")==D('.75')

def test_job_cannot_repeat_unknown_paid_attempt(db):
    run,job=seed(db,'1')
    with db[0]() as c:CostGuard(c,run,job).check_before_call(D('1'))
    with db[0]() as c:
        with pytest.raises(UnresolvedPaidCall):CostGuard(c,run,job).check_before_call(D('1'))
    assert scalar(db,'SELECT count(*) FROM cost_reservations')==1

def test_settlement_replaces_reservation_without_double_count(db):
    run,job=seed(db)
    with db[0]() as c:
        guard=CostGuard(c,run,job);guard.check_before_call(D('.75'))
        guard.record_actual_cost(job,'fake','test',D('.5'))
    assert scalar(db,'SELECT spent_usd FROM runs')==D('299.5')
    assert scalar(db,"SELECT count(*) FROM cost_reservations WHERE state='reserved'")==0
    with db[0]() as c:
        other=CostGuard(c,run);other.check_before_call(D('.5'))
        other.record_actual_cost(None,'fake','test',D('.5'))
    assert scalar(db,'SELECT SUM(cost_usd) FROM cost_log')==D('300')

def test_double_settlement_rejected(db):
    run,job=seed(db)
    with db[0]() as c:
        guard=CostGuard(c,run,job);guard.check_before_call(D('.75'))
        guard.record_actual_cost(job,'fake','test',D('.5'))
        with pytest.raises(UnresolvedPaidCall):guard.record_actual_cost(job,'fake','test',D('.5'))
    assert scalar(db,'SELECT SUM(cost_usd) FROM cost_log')==D('299.5')

def test_settled_job_not_silently_repeated(db):
    run,job=seed(db,'1')
    with db[0]() as c:
        guard=CostGuard(c,run,job);guard.check_before_call(D('1'));guard.record_actual_cost(job,'fake','test',D('.5'))
    with db[0]() as c:
        with pytest.raises(UnresolvedPaidCall):CostGuard(c,run,job).check_before_call(D('1'))

@pytest.mark.parametrize('value',['0','-1','NaN','Infinity'])
def test_invalid_reservation_fails_closed(db,value):
    run,job=seed(db)
    with db[0]() as c:
        with pytest.raises(ValueError):CostGuard(c,run,job).check_before_call(D(value))
    assert scalar(db,'SELECT count(*) FROM cost_reservations')==0

def test_actual_cost_above_reservation_is_logged_and_run_paused(db):
    run,job=seed(db)
    with db[0]() as c:
        g=CostGuard(c,run,job);g.check_before_call(D('.5'))
        with pytest.raises(SpendCapExceeded):g.record_actual_cost(job,'fake','test',D('.8'))
    assert scalar(db,'SELECT spent_usd FROM runs')==D('299.8')
    assert scalar(db,'SELECT status FROM runs')=='paused_cap'

def test_paused_run_does_not_accept_paid_call(db):
    run,job=seed(db,'1')
    with db[0]() as c:c.execute("UPDATE runs SET status='interrupted'")
    with db[0]() as c:
        with pytest.raises(SpendCapExceeded):CostGuard(c,run,job).check_before_call(D('1'))
    assert scalar(db,'SELECT count(*) FROM cost_reservations')==0

    assert scalar(db,'SELECT status FROM runs')=='interrupted'

def test_rounds_reservation_up_to_database_precision(db):
    run,job=seed(db,'0')
    with db[0]() as c:CostGuard(c,run,job).check_before_call(D('.00000001'))
    assert scalar(db,'SELECT reserved_usd FROM cost_reservations')==D('.000001')


def test_worker_claims_only_running_run(db):
    from worker.loop import claim_next_job
    run, job = seed(db, '0')
    with db[0]() as c:
        c.execute("""ALTER TABLE jobs ADD COLUMN run_id UUID REFERENCES runs,
          ADD COLUMN document_id UUID, ADD COLUMN stage TEXT DEFAULT 'read',
          ADD COLUMN attempt INT DEFAULT 0, ADD COLUMN payload JSONB DEFAULT '{}',
          ADD COLUMN lease_token UUID, ADD COLUMN lease_expires_at TIMESTAMPTZ,
          ADD COLUMN status TEXT DEFAULT 'queued',
          ADD COLUMN created_at TIMESTAMPTZ DEFAULT now(),
          ADD COLUMN updated_at TIMESTAMPTZ DEFAULT now()""")
        c.execute('UPDATE jobs SET run_id=%s', (run,))
        c.execute("UPDATE runs SET status='paused_cap'")
    with db[0]() as c:
        assert claim_next_job(c, ('read',)) is None
        c.execute("UPDATE runs SET status='running'")
        c.commit()
        claimed = claim_next_job(c, ('read',))
        assert claimed.job_id == job
        assert claimed.attempt == 1
