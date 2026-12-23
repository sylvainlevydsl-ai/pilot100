"""robots.txt check — Mission Order §8: "legal/terms-of-service exposure
(robots.txt, site terms, copyright on collected text) is reviewed before any
scaled collection." Uses the stdlib parser against fetched text, so the
fetch itself can be injected/mocked for testing (see
scripts/validate_phase2_local.py)."""
from __future__ import annotations

import urllib.robotparser
from urllib.parse import urlparse

import httpx

USER_AGENT = "Pilot100Bot/0.1 (+https://github.com/sylvainlevydsl-ai/pilot100)"


class RobotsDisallowed(RuntimeError):
    """Distinguished from 'inaccessible' per LESSONS.md / prior-build fix:
    a site that explicitly disallows us is a different signal than one we
    simply couldn't reach."""


class RobotsInaccessible(RuntimeError):
    pass


def check_robots(url: str, client: httpx.Client) -> None:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        resp = client.get(robots_url, timeout=10.0)
    except httpx.HTTPError as exc:
        raise RobotsInaccessible(f"could not fetch {robots_url}: {exc}") from exc

    if resp.status_code >= 400:
        # No robots.txt, or it 404s — treated as "no restriction stated",
        # not as a refusal (a missing file is not a disallow).
        return

    rp = urllib.robotparser.RobotFileParser()
    rp.parse(resp.text.splitlines())
    if not rp.can_fetch(USER_AGENT, url):
        raise RobotsDisallowed(f"{robots_url} disallows {USER_AGENT} for {url}")
