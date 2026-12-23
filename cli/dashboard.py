"""
Minimal monitoring dashboard (Mission Order §3: "command-line tool and
monitoring dashboard" — explicitly NOT a full web interface, which is
deferred). A single read-only page, auto-refreshing, showing exactly the
acceptance-criterion-5 data: cost and processing time per document, live,
as logged by the system itself.

Run: python -m cli.dashboard  (then open http://localhost:8765)
"""
from __future__ import annotations

from flask import Flask, render_template_string

from config.settings import load_settings
import psycopg

app = Flask(__name__)

TEMPLATE = """
<!doctype html>
<meta http-equiv="refresh" content="5">
<title>Pilot 100 dashboard</title>
<style>
body { font-family: monospace; margin: 2rem; }
table { border-collapse: collapse; margin-bottom: 2rem; }
td, th { border: 1px solid #ccc; padding: 4px 10px; text-align: left; }
.cap-ok { color: green; } .cap-warn { color: orange; } .cap-over { color: red; }
</style>
<h1>Pilot 100 — live status</h1>
{% for run in runs %}
  <h2>{{ run.run_name }} ({{ run.status }})</h2>
  <table>
    <tr><th>spent</th><td class="{{ run.cap_class }}">${{ run.spent_usd }} / ${{ run.hard_spend_cap_usd }} (warn at ${{ run.warn_spend_cap_usd }})</td></tr>
    <tr><th>last cost event</th><td>{{ run.last_cost_at }}</td></tr>
  </table>
  <table>
    <tr><th>stage</th><th>status</th><th>count</th><th>avg cost</th><th>avg duration (ms)</th></tr>
    {% for j in run.jobs %}
    <tr><td>{{ j.stage }}</td><td>{{ j.status }}</td><td>{{ j.count }}</td><td>${{ j.avg_cost }}</td><td>{{ j.avg_duration }}</td></tr>
    {% endfor %}
  </table>
{% else %}
  <p>No runs yet — create one with: <code>python -m cli.pilot100 init-run "&lt;mandate&gt;"</code></p>
{% endfor %}
"""


@app.route("/")
def index():
    settings = load_settings()
    runs = []
    with psycopg.connect(settings.pilot100_db_dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT run_id, run_name, status FROM runs ORDER BY created_at DESC")
        for run_id, run_name, run_status in cur.fetchall():
            cur.execute("SELECT * FROM run_cost_summary WHERE run_id = %s", (run_id,))
            cols = [d.name for d in cur.description]
            summary = dict(zip(cols, cur.fetchone()))
            cap_class = "cap-ok"
            if summary["spent_usd"] >= summary["hard_spend_cap_usd"]:
                cap_class = "cap-over"
            elif summary["spent_usd"] >= summary["warn_spend_cap_usd"]:
                cap_class = "cap-warn"

            cur.execute(
                """
                SELECT stage, status, count(*), avg(cost_usd), avg(duration_ms)
                FROM jobs WHERE run_id = %s GROUP BY stage, status ORDER BY stage, status
                """,
                (run_id,),
            )
            jobs = [
                {"stage": s, "status": st, "count": c, "avg_cost": f"{(ac or 0):.4f}", "avg_duration": int(ad or 0)}
                for s, st, c, ac, ad in cur.fetchall()
            ]
            runs.append({**summary, "run_name": run_name, "status": run_status, "cap_class": cap_class, "jobs": jobs})
    return render_template_string(TEMPLATE, runs=runs)


if __name__ == "__main__":
    import os

    # Railway (and most PaaS hosts) assign the port at runtime via $PORT;
    # 8765 stays the default for local use.
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8765)), debug=False)
