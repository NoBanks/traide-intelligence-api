"""
TRAIDE Intelligence API: pay-per-query semantic search over the curated TRAIDE research corpus.

Single-file FastAPI app. Reads the corpus index built by traide-research-corpus/ingest.py,
embeds incoming queries via the local mlx-embedding-server, returns top-N ranked chunks with
citations and rate-limit-aware response shape.

x402 gating is env-toggled. Stub middleware included; replace with real x402 facilitator
verification once Coinbase x402-fastapi spec is finalized (or sooner if the agent-friendly
free tier proves traction).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

load_dotenv()

# --- config ----------------------------------------------------------------

CORPUS_INDEX_PATH = Path(os.environ.get("CORPUS_INDEX_PATH", "/Users/nobanksnearby/Documents/traide-research-corpus/.index.json"))
EMBEDDING_URL = os.environ.get("EMBEDDING_URL", "http://127.0.0.1:1236/v1/embeddings")
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "qwen3-embedding")

X402_GATE_ENABLED = os.environ.get("X402_GATE_ENABLED", "false").lower() == "true"
X402_RECEIVER_ADDRESS = os.environ.get("X402_RECEIVER_ADDRESS", "")
X402_USDC_PRICE_STANDARD = int(os.environ.get("X402_USDC_PRICE_STANDARD", "10000"))
X402_USDC_PRICE_PRO = int(os.environ.get("X402_USDC_PRICE_PRO", "50000"))

RATE_LIMIT_FREE_PER_DAY = int(os.environ.get("RATE_LIMIT_FREE_PER_DAY", "10"))
RATE_LIMIT_STANDARD_PER_DAY = int(os.environ.get("RATE_LIMIT_STANDARD_PER_DAY", "100"))

PREVIEW_CHARS_FREE = int(os.environ.get("PREVIEW_CHARS_FREE", "200"))
PREVIEW_CHARS_STANDARD = int(os.environ.get("PREVIEW_CHARS_STANDARD", "800"))
PREVIEW_CHARS_PRO = int(os.environ.get("PREVIEW_CHARS_PRO", "999999"))

CORS_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "*").split(",")]

RELEVANCE_RANK = {"low": 0, "medium": 1, "high": 2}

# --- logging ---------------------------------------------------------------

logging.basicConfig(level=logging.INFO, format="[traide-intel] %(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("traide-intel")

# --- index loading ---------------------------------------------------------

class CorpusIndex:
    """Loads the .index.json into memory and provides cosine-ranked retrieval."""

    def __init__(self, path: Path):
        self.path = path
        self.chunks: list[dict[str, Any]] = []
        self.loaded_at: float = 0
        self.reload()

    def reload(self) -> None:
        if not self.path.exists():
            raise RuntimeError(f"corpus index not found at {self.path}; run ingest.py in traide-research-corpus first")
        data = json.loads(self.path.read_text())
        self.chunks = data.get("chunks", [])
        self.loaded_at = time.time()
        n_embedded = sum(1 for c in self.chunks if "embedding" in c)
        log.info(f"loaded {len(self.chunks)} chunks ({n_embedded} embedded) from {self.path}")

    def categories(self) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = defaultdict(lambda: {"high": 0, "medium": 0, "low": 0, "total": 0})
        for c in self.chunks:
            cat = c.get("category", "unknown")
            rel = (c.get("frontmatter") or {}).get("relevance_to_traide", "low")
            if rel in out[cat]:
                out[cat][rel] += 1
            out[cat]["total"] += 1
        return dict(out)

    def query(self, qvec: list[float], category: str | None, min_relevance: str, top: int) -> list[tuple[float, dict]]:
        min_rank = RELEVANCE_RANK.get(min_relevance, 0)
        candidates = [
            c for c in self.chunks
            if "embedding" in c
            and (category is None or c.get("category") == category)
            and RELEVANCE_RANK.get((c.get("frontmatter") or {}).get("relevance_to_traide", "low"), 0) >= min_rank
        ]
        scored = [(_cosine(qvec, c["embedding"]), c) for c in candidates]
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[:top]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


# --- embedding -------------------------------------------------------------

async def embed(text: str) -> list[float] | None:
    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            r = await client.post(
                EMBEDDING_URL,
                json={"model": EMBEDDING_MODEL, "input": text},
                headers={"Content-Type": "application/json"},
            )
            r.raise_for_status()
            return r.json()["data"][0]["embedding"]
        except Exception as e:
            log.warning(f"embedding failed: {e}")
            return None


# --- rate limiting (in-memory, sliding 24h window) -------------------------

class SlidingWindowLimiter:
    def __init__(self, window_seconds: int = 86400):
        self.window = window_seconds
        self.events: dict[str, deque[float]] = defaultdict(deque)

    def consume(self, key: str, limit: int) -> tuple[bool, int]:
        now = time.time()
        q = self.events[key]
        while q and q[0] < now - self.window:
            q.popleft()
        if len(q) >= limit:
            return False, 0
        q.append(now)
        return True, max(0, limit - len(q))


limiter = SlidingWindowLimiter()

# --- x402 gating (stubbed) -------------------------------------------------

def x402_payment_required_response(price_usdc_atomic: int) -> Response:
    """Stub. Real implementation: return HTTP 402 with payment requirements per x402 spec."""
    return Response(
        status_code=402,
        content=json.dumps({
            "error": "payment_required",
            "x402": {
                "facilitator": "https://x402.org/facilitator",
                "recipient": X402_RECEIVER_ADDRESS,
                "asset": "USDC",
                "amount": str(price_usdc_atomic),
                "chain": "base",
                "endpoint": "/query",
            },
            "hint": "Include an x402 payment header per x402.org spec to receive the response.",
        }, indent=2),
        media_type="application/json",
    )


def parse_x402_header(request: Request) -> dict | None:
    """Stub. Real implementation: parse X-Payment header per x402 spec, verify with facilitator."""
    header = request.headers.get("X-Payment")
    if not header:
        return None
    # In production this gets verified against a x402 facilitator.
    # For MVP: accept any non-empty header as proof of payment.
    return {"verified": True, "wallet": _wallet_from_header_stub(header)}


def _wallet_from_header_stub(header: str) -> str:
    return "0x" + hashlib.sha256(header.encode()).hexdigest()[:40]


# --- watermarking ----------------------------------------------------------

def make_watermark(wallet: str | None, ip: str, query: str) -> str:
    """Deterministic watermark per (query, identity) for audit traceability."""
    seed = f"{wallet or ip}|{query}|{int(time.time() / 60)}"  # 1-minute resolution
    return "tri-" + time.strftime("%Y%m%d") + "-" + hashlib.sha256(seed.encode()).hexdigest()[:10]


# --- FastAPI app -----------------------------------------------------------

app = FastAPI(
    title="TRAIDE Intelligence API",
    version="0.1.0",
    description="Pay-per-query semantic search over the curated TRAIDE research corpus.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

corpus = CorpusIndex(CORPUS_INDEX_PATH)


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    top: int = Field(3, ge=1, le=10)
    category: str | None = None
    min_relevance: str = Field("low", pattern="^(low|medium|high)$")


@app.get("/health")
def health() -> dict:
    n_embedded = sum(1 for c in corpus.chunks if "embedding" in c)
    return {
        "status": "ok",
        "service": "traide-intelligence-api",
        "version": "0.1.0",
        "chunks_total": len(corpus.chunks),
        "chunks_embedded": n_embedded,
        "x402_gate_enabled": X402_GATE_ENABLED,
        "corpus_loaded_at": int(corpus.loaded_at),
    }


@app.get("/categories")
def categories() -> dict:
    return corpus.categories()


@app.post("/query")
async def query(req: QueryRequest, request: Request) -> dict:
    client_ip = request.client.host if request.client else "unknown"

    # Determine tier and apply gating
    payment = parse_x402_header(request) if X402_GATE_ENABLED else None
    if X402_GATE_ENABLED and payment is None:
        # Allow a small free tier per IP
        ok, _remaining = limiter.consume(f"free:{client_ip}", RATE_LIMIT_FREE_PER_DAY)
        if not ok:
            return x402_payment_required_response(X402_USDC_PRICE_STANDARD)
        tier = "free"
        wallet = None
    elif X402_GATE_ENABLED:
        wallet = payment["wallet"]
        ok, _remaining = limiter.consume(f"std:{wallet}", RATE_LIMIT_STANDARD_PER_DAY)
        if not ok:
            raise HTTPException(status_code=429, detail="rate limit exceeded for this wallet")
        tier = "standard"
    else:
        tier = "free"
        wallet = None

    preview_chars = {
        "free": PREVIEW_CHARS_FREE,
        "standard": PREVIEW_CHARS_STANDARD,
        "pro": PREVIEW_CHARS_PRO,
    }[tier]

    # Embed and rank
    qvec = await embed(req.query)
    if qvec is None:
        raise HTTPException(status_code=503, detail="embedding server unreachable, retry shortly")
    hits = corpus.query(qvec, category=req.category, min_relevance=req.min_relevance, top=req.top)

    # Build response, redacting beyond preview length per tier
    response_hits = []
    for score, c in hits:
        fm = c.get("frontmatter") or {}
        full_text = c.get("text", "")
        text_preview = full_text[:preview_chars]
        if len(full_text) > preview_chars:
            text_preview += "...[truncated, upgrade tier for full chunk]"
        response_hits.append({
            "score": round(score, 4),
            "category": c.get("category"),
            "slug": c.get("slug"),
            "title": c.get("title", c.get("slug")),
            "section": c.get("section"),
            "relevance": fm.get("relevance_to_traide", "low"),
            "source": fm.get("source_name", "unknown"),
            "fetched": fm.get("fetched", ""),
            "text_preview": text_preview,
        })

    watermark = make_watermark(wallet, client_ip, req.query)
    log.info(f"query tier={tier} wm={watermark} q={req.query!r} hits={len(response_hits)}")

    return {
        "mode": "embedding",
        "tier": tier,
        "hits": response_hits,
        "watermark": watermark,
    }


@app.post("/reload")
def reload_corpus() -> dict:
    """Admin endpoint: re-read .index.json without restarting the service. No auth in MVP."""
    corpus.reload()
    return {"reloaded": True, "chunks": len(corpus.chunks)}
