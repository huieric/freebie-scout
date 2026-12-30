#!/usr/bin/env python3
"""Freebie Scout — a personal agent that lives on a Fly.io Sprite.

It hunts for two things its owner cares about every morning:
  1. GitHub projects that are trending AND relevant to his career
     (game servers, quant/trading, AI agents, backend, indie monetization)
  2. Free-resource opportunities (credits, free tiers, giveaways)

It calls the GitHub API through a Sprites *connector*: the OAuth token
lives in the Fly.io organization, never on the Sprite. The agent only
knows the gateway URL (see README). Locally / in demo mode it falls back
to the public unauthenticated GitHub API so it runs anywhere.

Zero dependencies: Python 3.11+ standard library only.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

STATE = Path(os.environ.get("SCOUT_STATE", Path(__file__).parent / "seen.json"))

# --- Connector wiring -------------------------------------------------------
# On a Sprite, set GITHUB_GATEWAY_URL to the connector gateway base, e.g.
#   Sprites 2: http://sprite.internal/v1/gateway/github/<connection_id>
#   Sprites 1: https://api.sprites.dev/v1/gateway/github/<connection_id>
# Discover it inside the Sprite with: sprite-env connectors find github
# No Authorization header is sent: the gateway attaches the stored token.
GATEWAY = os.environ.get("GITHUB_GATEWAY_URL", "").rstrip("/")
DIRECT = "https://api.github.com"

CAREER_TERMS = {
    "game server": 3, "multiplayer": 3, "matchmaking": 3, "agones": 3,
    "trading": 3, "quant": 3, "market data": 3, "backtest": 2,
    "agent": 2, "llm": 2, "mcp": 2, "rag": 1,
    "distributed": 2, "grpc": 1, "protobuf": 2, "prometheus": 1,
    "ci/cd": 1, "self-hosted": 2, "open source alternative": 2,
}
FREEBIE_TERMS = {
    "free tier": 3, "free credits": 3, "free api": 3, "no credit card": 3,
    "giveaway": 2, "free plan": 2, "student": 1, "lifetime deal": 2,
}
QUERIES = [
    ("career", "game server OR multiplayer OR matchmaking"),
    ("career", "quant trading OR market data OR backtest"),
    ("career", "ai agent framework OR mcp server"),
    ("freebie", "free tier OR free credits OR no credit card api"),
    ("trending", "stars:>500"),
]


def gh(path: str, params: dict) -> dict:
    base = GATEWAY or DIRECT
    url = f"{base}{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "freebie-scout/1.0",
    })
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def score(repo: dict, kind: str) -> tuple[int, list[str]]:
    text = f"{repo.get('full_name','')} {repo.get('description') or ''} " \
           f"{' '.join(repo.get('topics') or [])}".lower()
    terms = FREEBIE_TERMS if kind == "freebie" else CAREER_TERMS
    hits = [t for t, w in terms.items() if t in text]
    s = sum(terms[t] for t in hits)
    s += min(5, (repo.get("stargazers_count", 0) // 2000))
    pushed = repo.get("pushed_at", "")
    if pushed:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(
            pushed.replace("Z", "+00:00"))
        if age < timedelta(days=7):
            s += 2
    return s, hits


def load_seen() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {}


def scout(limit_per_query: int = 8) -> dict:
    """Run one hunt. Returns ranked, de-duplicated findings."""
    seen = load_seen()
    since = (datetime.now(timezone.utc) - timedelta(days=14)).date().isoformat()
    findings = []
    for kind, q in QUERIES:
        try:
            data = gh("/search/repositories", {
                "q": f"{q} pushed:>{since}", "sort": "stars",
                "order": "desc", "per_page": limit_per_query})
        except Exception as e:  # keep hunting other queries
            findings.append({"kind": kind, "error": str(e)})
            continue
        for repo in data.get("items", []):
            name = repo["full_name"]
            if name in seen:
                continue
            s, hits = score(repo, kind)
            if kind != "trending" and s == 0:
                continue
            findings.append({
                "kind": kind, "repo": name, "url": repo["html_url"],
                "stars": repo["stargazers_count"],
                "desc": (repo.get("description") or "")[:160],
                "score": s, "why": hits[:4],
            })
            seen[name] = datetime.now(timezone.utc).isoformat()
    STATE.write_text(json.dumps(seen, indent=1))
    ok = [f for f in findings if "repo" in f]
    ok.sort(key=lambda f: -f["score"])
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "via_connector": bool(GATEWAY),
        "findings": ok[:15],
        "errors": [f for f in findings if "error" in f],
    }


def render_html(report: dict) -> str:
    rows = "".join(
        f"<tr><td>{f['kind']}</td><td><a href='{f['url']}'>{f['repo']}</a></td>"
        f"<td>★{f['stars']:,}</td><td>{f['desc']}</td>"
        f"<td>{', '.join(f['why'])}</td><td>{f['score']}</td></tr>"
        for f in report["findings"]) or "<tr><td colspan=6>无 — nothing new today.</td></tr>"
    via = "Sprites connector gateway (token never on this machine)" \
        if report["via_connector"] else "public GitHub API (demo mode)"
    return f"""<!doctype html><meta charset=utf-8>
<title>Freebie Scout</title>
<style>body{{font-family:system-ui;margin:2rem;background:#0b1020;color:#e6e9f5}}
a{{color:#7dd3fc}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #26304d;padding:.5rem;text-align:left}}</style>
<h1>🕵️ Freebie Scout</h1>
<p>Personal agent living on a Fly.io Sprite. GitHub calls go via: <b>{via}</b>.<br>
Generated {report['generated_at']}</p>
<table><tr><th>Kind</th><th>Repo</th><th>Stars</th><th>What</th><th>Why</th><th>Score</th></tr>
{rows}</table>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            body, ctype = b'{"ok":true}', "application/json"
        elif self.path == "/api/digest":
            body = json.dumps(scout(), indent=1).encode()
            ctype = "application/json"
        else:
            body, ctype = render_html(scout()).encode(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    if "--once" in sys.argv:
        print(json.dumps(scout(), indent=1, ensure_ascii=False))
    else:
        port = int(os.environ.get("PORT", "8080"))
        print(f"Freebie Scout on :{port} connector={bool(GATEWAY)}")
        HTTPServer(("0.0.0.0", port), Handler).serve_forever()
