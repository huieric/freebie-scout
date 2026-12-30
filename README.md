# Freebie Scout 🕵️

A personal agent that lives on a [Fly.io Sprite](https://fly.io/sprites/) and
hunts every morning for:

1. **GitHub projects** that are trending *and* relevant to its owner's career
   (game servers, quant/trading systems, AI agents, backend, indie monetization)
2. **Free-resource opportunities** — free tiers, credits, no-card APIs

Built for **Fly.io Hack-mas 2026** (Dec 26 – Jan 1). Zero dependencies,
Python 3.11+ standard library only.

## The connector bit (the point of the exercise)

The agent calls the GitHub API through a **Sprites connector**. The GitHub
OAuth token is stored encrypted in the Fly.io organization and attached by
the Sprites gateway — **the token never enters the Sprite**, so code the
agent runs (or a prompt that tricks it) cannot leak it. Access is
deny-by-default: only this Sprite is authorized, read-only search paths.

```bash
# Inside the Sprite, discover the gateway URL for the GitHub connector:
sprite-env connectors find github
# -> http://sprite.internal/v1/gateway/github/<connection_id>   (Sprites 2)
# -> https://api.sprites.dev/v1/gateway/github/<connection_id>   (Sprites 1)

export GITHUB_GATEWAY_URL="http://sprite.internal/v1/gateway/github/<connection_id>"
python3 agent.py            # dashboard on :8080
python3 agent.py --once     # one hunt, JSON digest to stdout
```

No `Authorization` header is sent by the agent; the gateway knows which
Sprite is calling and attaches the stored credential.

## How it works

- Runs 5 GitHub searches (career topics, freebie topics, trending),
  restricted to repos pushed in the last 14 days.
- Scores each repo by keyword relevance to the owner's stack, stars, and
  recency; drops zero-relevance noise.
- Persists `seen.json` on the Sprite's durable disk, so nothing is
  recommended twice — the Sprite sleeps between hunts and wakes with its
  memory intact.
- Serves a dashboard (`/`), JSON digest (`/api/digest`), health (`/health`).
- If no connector is configured it falls back to the public unauthenticated
  GitHub API, so the demo runs anywhere.

## Deploy on a Sprite

```bash
fly auth login
fly sprites create --skip-console freebie-scout
fly sprites exec -s freebie-scout -- git clone <this-repo> scout
# In the Fly dashboard: org -> Connectors -> Add connection -> GitHub (OAuth),
# then authorize the freebie-scout Sprite on the connector.
fly sprites exec -s freebie-scout -- bash -lc \
  'cd scout && GITHUB_GATEWAY_URL=$(sprite-env connectors find github) python3 agent.py'
```

## License

MIT
