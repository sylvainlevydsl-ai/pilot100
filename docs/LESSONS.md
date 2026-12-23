# Design-vigilance notes from the prior Pilot 100 build

The original codebase (eight series of fixes, last commit `faf7ff0`,
archive `pilot100-faf7ff0.tar.gz`) could not be recovered — searched in this
account's GitHub (empty, no repo of any name) and Google Drive (Mission
Order only) on 23 Dec 2026. These notes come from memory's prose summary of
that history, not from the code itself, and are treated as lessons to design
around, never as a spec to reproduce verbatim.

1. **Cost figures lost precision.** A `NUMERIC` column too narrow truncated
   accumulated cost. → Use `NUMERIC(12,6)` or wider for every per-call and
   running-total cost column; never `FLOAT`/`DOUBLE` for money.
2. **Null `job_id` crashed downstream joins.** → Make `job_id` `NOT NULL`
   with a foreign key everywhere it is used; fail fast at insert, not at a
   later join.
3. **A `dimensions` parameter was silently dropped between pipeline
   stages.** → Pass the full job context (including which of the 20
   dimensions apply) as one explicit, validated payload at every stage
   boundary, never as an implicit global or partially-forwarded kwarg.
4. **Content-hash dedup reprocessed documents on trivial content changes**
   (whitespace, ads, a timestamp in the markup) — fixed previously with a
   separate `document_content_changes` table. → Hash on a normalized/cleaned
   version of the text content, and keep a change-log table so a genuine
   revision is distinguishable from re-rendering noise.
5. **A redirect could land outside the domain allow-list after the
   allow-list check had already passed** — fixed previously with a
   `RedirectedOffAllowlist` exception. → Re-check the *final* resolved URL
   against the allow-list after following redirects, not only the URL first
   requested.
6. **Domain allow-list entries went stale** (a journal moved its review
   section to a different subdomain; one source's `robots.txt` later
   refused the pilot's user agent). → Treat the allow-list as data to
   re-verify periodically (robots.txt + reachability), not a one-time
   constant; log and surface a source that starts refusing instead of
   silently dropping it.
7. **A rerun command was needed ad hoc** after interruptions. → Design the
   job table and worker loop for idempotent resume from day one (this is
   also Mission Order acceptance criterion 3), rather than adding a
   `cmd_rerun` escape hatch after the fact.
8. **Provider call configuration (e.g. reasoning effort) was left implicit**
   and had to be made explicit later. → Every provider call's parameters
   (model, effort/quality tier, max tokens, temperature) are named explicitly
   in the job payload, never defaulted silently.

None of the above implies the new build must look like the old one; it only
flags failure modes worth designing against from the start.
