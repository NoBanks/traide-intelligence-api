# TRAIDE Intelligence API

**Live URL (target):** `intel.traidedefi.com` via Cloudflare Tunnel
**Status:** v0.1 scaffold built 2026-05-19. Awaits PM2 start, optional x402 gate, custom subdomain wiring.

Pay-per-query semantic search over the curated TRAIDE research corpus. Your agent's pocket expert for DeFi, x402, agent commerce, OP Stack, MEV, oracle design, and TRAIDE itself.

## What it does

Agent (or human curl) POSTs a query. Service returns top-N retrieved chunks with citations from the local `~/Documents/traide-research-corpus/` (currently 144 chunks across 5 categories, growing). x402 micropayment per query in USDC on Base (configurable: free during testing, paid in production). Watermarked responses. Rate-limited per wallet.

The corpus stays private on your Mac. Agents access via the API. Bulk export is not a path. Library, not Kinko's.

## Why this exists as a product

- **Validates x402 in dollars.** Agents paying for high-quality retrieval is the cleanest x402 use case.
- **Monetizes the corpus that already exists.** Every Gemini Deep Research drop you ingest adds API value automatically.
- **Composes with TRAIDE Agent.** TRAIDE Agent licenses include Intelligence API access as a built-in perk (no marginal cost to you, real perceived value).
- **Brand vehicle.** "TRAIDE Intelligence: the agent-payable RAG for DeFi" is a category-creating positioning.

## Architecture

```
src/
  api.py              FastAPI app, single file, ~150 lines
  index_loader.py     Loads .index.json + embeds queries + cosine ranks
  x402_middleware.py  Optional x402 gating (env-toggled)
ecosystem.config.cjs  PM2 config (uvicorn + auto-restart)
requirements.txt      fastapi, uvicorn, httpx, python-dotenv
.env.example          Template, copy to .env and fill
```

The service is Mac-hosted because it depends on the local `mlx-embedding-server` on `localhost:1236` for query embedding. Exposed to the internet via a dedicated Cloudflare Tunnel.

## API

### `POST /query`

```json
{
  "query": "What strategies do Claude trading bots use on Polymarket?",
  "top": 3,
  "category": "agentic-trading",
  "min_relevance": "high"
}
```

Response:

```json
{
  "mode": "embedding",
  "hits": [
    {
      "score": 0.844,
      "category": "agentic-trading",
      "slug": "2026-05-19_polymarket-agentic-trading-deep-dive",
      "title": "Polymarket and beyond, agentic AI trading deep dive",
      "section": "PART 1: THE PREDICTION MARKET MICROSTRUCTURE...",
      "relevance": "high",
      "source": "Gemini 3.1 Pro Deep Research",
      "fetched": "2026-05-19",
      "text_preview": "To understand how Claude-built bots are extracting millions of dollars..."
    }
  ],
  "watermark": "tri-2026-05-19-abc123",
  "credits_remaining": 96
}
```

Responses ALWAYS truncate chunk text to first 800 chars (preview). Full chunk only available to paid tier. Bulk export endpoint is not exposed.

### `GET /categories`

Lists categories and chunk counts. Free, no payment required.

### `GET /health`

Liveness probe. No payment required.

## Pricing tiers (proposal)

| Tier | Price | Limit | Chunk preview length |
|---|---|---|---|
| Free | $0 | 10 queries / 24h / IP | 200 chars |
| Standard | $0.01 / query (x402 USDC) | 100 / 24h / wallet | 800 chars |
| Pro | $0.05 / query (x402 USDC) | unlimited | full chunk text, citations included |
| TRAIDE Agent bundle | included with license | unlimited | full chunk text |

Pricing tweakable post-launch based on demand.

## Anti-exfiltration controls

- Per-wallet rate limit (100 std-tier queries per 24h, configurable)
- Per-IP rate limit (10 free queries per 24h)
- Watermarked responses (each query gets a tracking ID baked into the JSON, traceable to wallet/IP)
- Pattern detection: queries like "list all chunks" or "give me everything about X" surface for review
- Optional canary injection (1% of responses include a unique nonsense phrase, detect resale)
- Full chunk text only available to Pro tier or TRAIDE Agent bundle

## Local dev

```bash
cd /Users/nobanksnearby/Documents/traide-intelligence-api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # then edit
uvicorn src.api:app --host 127.0.0.1 --port 7333 --reload
```

Test it:

```bash
curl -X POST http://127.0.0.1:7333/query \
  -H 'Content-Type: application/json' \
  -d '{"query":"What is x402 batch settlement?","top":3}'
```

## Deploy via PM2 + Cloudflare Tunnel

```bash
pm2 start ecosystem.config.cjs
pm2 save
```

Then add an ingress entry for `intel.traidedefi.com` -> `http://localhost:7333` in your TRAIDE-aligned Cloudflare Tunnel config, and add the DNS CNAME via the Cloudflare dashboard or API.

## Future work (post-MVP)

- Real x402 facilitator integration (currently stubbed via env toggle)
- Per-query watermark logging to a SQLite for audit
- Streaming responses (server-sent events) for large multi-chunk answers
- Optional LLM re-ranking layer (rerank top-20 retrieved chunks via Claude or Gemini before returning top-3)
- Webhook on suspicious query patterns (alert Telegram or Discord)
- Public dashboard at `intel.traidedefi.com` showing total queries served + total paid in USDC (validates the x402 thesis with a visible counter)

## License

MIT. The code is open. The corpus is private.
