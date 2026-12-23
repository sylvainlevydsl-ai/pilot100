"""
CLI — acceptance criterion 1: "accepts a research mandate in natural
language and produces a task plan without manual database editing."

Phase 1 scope: `init-run` creates the run row and a first-cut task plan
(a DISCOVER job per expected source bucket). Phase 2 fills in real
DISCOVER/COLLECT/READ/ANALYSE handlers that the worker loop then executes.
"""
from __future__ import annotations

import json
from decimal import Decimal

import click
import psycopg
from rich.console import Console
from rich.table import Table

from config.settings import load_settings

console = Console()


@click.group()
def main():
    """Pilot 100 — Polyphony Autonomous Research Engine."""


@main.command("init-db")
def init_db():
    """Apply schema/schema.sql to the configured database."""
    settings = load_settings()
    with open("schema/schema.sql", "r", encoding="utf-8") as f, psycopg.connect(
        settings.pilot100_db_dsn
    ) as conn:
        with conn.cursor() as cur:
            cur.execute(f.read())
        conn.commit()
    console.print("[green]Schema applied.[/green]")


@main.command("init-run")
@click.argument("mandate_text")
def init_run(mandate_text: str):
    """Accept a natural-language mandate and create a run + initial task
    plan — no manual database editing (acceptance criterion 1)."""
    settings = load_settings()
    task_plan = {
        "mandate": mandate_text,
        "stages": ["DISCOVER", "COLLECT", "AUTHENTICATE", "DEDUPLICATE", "READ", "ANALYSE"],
        "target_sources": 100,
        "target_dimensions": 20,
        "note": "Phase 1 stub plan — Phase 2 derives real DISCOVER jobs from this mandate.",
    }
    with psycopg.connect(settings.pilot100_db_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO runs (run_name, mandate_text, task_plan, hard_spend_cap_usd, warn_spend_cap_usd)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING run_id;
                """,
                (
                    settings.run_name,
                    mandate_text,
                    psycopg.types.json.Json(task_plan),
                    settings.hard_spend_cap_usd,
                    settings.warn_spend_cap_usd,
                ),
            )
            (run_id,) = cur.fetchone()
        conn.commit()
    console.print(f"[green]Run created:[/green] {run_id}")
    console.print_json(data=task_plan)


@main.command("status")
@click.argument("run_name")
def status(run_name: str):
    """Live cost/time status for a run — acceptance criterion 5."""
    settings = load_settings()
    with psycopg.connect(settings.pilot100_db_dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM run_cost_summary WHERE run_name = %s",
            (run_name,),
        )
        row = cur.fetchone()
        if row is None:
            console.print(f"[red]No such run: {run_name}[/red]")
            return
        cols = [d.name for d in cur.description]
        data = dict(zip(cols, row))

        cur.execute(
            """
            SELECT stage, status, count(*) FROM jobs
            WHERE run_id = %s GROUP BY stage, status ORDER BY stage, status
            """,
            (data["run_id"],),
        )
        job_rows = cur.fetchall()

    table = Table(title=f"Pilot 100 — {run_name}")
    table.add_column("metric")
    table.add_column("value")
    table.add_row("spent / hard cap", f"${data['spent_usd']} / ${data['hard_spend_cap_usd']}")
    table.add_row("warn cap", f"${data['warn_spend_cap_usd']}")
    table.add_row("jobs with recorded cost", str(data["jobs_with_cost"]))
    table.add_row("last cost event", str(data["last_cost_at"]))
    console.print(table)

    jt = Table(title="Jobs by stage/status")
    jt.add_column("stage")
    jt.add_column("status")
    jt.add_column("count")
    for stage, status_, count in job_rows:
        jt.add_row(stage, status_, str(count))
    console.print(jt)


@main.command("seed-dimensions")
@click.argument("names", nargs=-1, required=True)
def seed_dimensions(names: tuple[str, ...]):
    """Insert research dimensions (name only; description via SQL/admin for
    now — Phase 2 minimal scope). Idempotent."""
    settings = load_settings()
    with psycopg.connect(settings.pilot100_db_dsn) as conn, conn.cursor() as cur:
        for name in names:
            cur.execute(
                "INSERT INTO dimensions (name, description) VALUES (%s, %s) "
                "ON CONFLICT (name) DO NOTHING;",
                (name, name),
            )
        conn.commit()
    console.print(f"[green]{len(names)} dimension(s) seeded (duplicates ignored).[/green]")


@main.command("submit")
@click.argument("run_name")
@click.option("--query", "queries", multiple=True, required=True, help="One or more search queries (repeat --query).")
@click.option("--dimension", "dimension_names", multiple=True, required=True, help="Dimension name, already seeded.")
def submit(run_name: str, queries: tuple[str, ...], dimension_names: tuple[str, ...]):
    """Create the first DISCOVER job for an existing run — starts the
    pipeline end to end."""
    settings = load_settings()
    with psycopg.connect(settings.pilot100_db_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT run_id FROM runs WHERE run_name = %s", (run_name,))
            row = cur.fetchone()
            if row is None:
                console.print(f"[red]No such run: {run_name}. Run init-run first.[/red]")
                return
            (run_id,) = row

            dim_ids = []
            for name in dimension_names:
                cur.execute("SELECT dimension_id FROM dimensions WHERE name = %s", (name,))
                d = cur.fetchone()
                if d is None:
                    console.print(f"[red]Unknown dimension: {name} — seed it first with seed-dimensions.[/red]")
                    return
                dim_ids.append(d[0])

            cur.execute(
                "INSERT INTO jobs (run_id, stage, payload) VALUES (%s, 'DISCOVER', %s);",
                (run_id, psycopg.types.json.Json({"queries": list(queries), "dimension_ids": dim_ids})),
            )
            cur.execute("UPDATE runs SET status = 'running', updated_at = now() WHERE run_id = %s;", (run_id,))
        conn.commit()
    console.print(f"[green]DISCOVER job queued for {run_name}.[/green] Start the two services to process it:")
    console.print("  python -m worker.runner collect   (DISCOVER/COLLECT/AUTHENTICATE/DEDUPLICATE)")
    console.print("  python -m worker.runner analyse    (READ/ANALYSE)")


@main.command("claims")
@click.argument("run_name")
def claims(run_name: str):
    """List claims produced so far, with their traceable passage — this is
    what a human samples by hand for acceptance criterion 4."""
    settings = load_settings()
    with psycopg.connect(settings.pilot100_db_dsn) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT c.claim_text, d.name, doc.resolved_url, p.text, c.verified
            FROM claims c
            JOIN runs r ON r.run_id = c.run_id
            JOIN dimensions d ON d.dimension_id = c.dimension_id
            JOIN documents doc ON doc.document_id = c.document_id
            JOIN passages p ON p.passage_id = c.passage_id
            WHERE r.run_name = %s
            ORDER BY c.created_at;
            """,
            (run_name,),
        )
        rows = cur.fetchall()
    table = Table(title=f"Claims — {run_name}")
    table.add_column("dimension")
    table.add_column("claim")
    table.add_column("source")
    table.add_column("verified")
    for claim_text, dim_name, url, passage_text, verified in rows:
        table.add_row(dim_name, claim_text[:80], url, "yes" if verified else "no")
    console.print(table)


if __name__ == "__main__":
    main()
