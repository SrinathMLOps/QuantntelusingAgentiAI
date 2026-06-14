"""
data/knowledge.py  —  Vector Knowledge Store
─────────────────────────────────────────────
Semantic retrieval layer. Agents query this before writing prompts.
Runs Qdrant in-memory for zero-dependency dev; swap to server URL for prod.
"""

from __future__ import annotations
import numpy as np
from datetime import datetime
from typing import Optional

from core.config import get_settings
from core.logger import get_logger

cfg = get_settings()
log = get_logger(__name__)

try:
    from sentence_transformers import SentenceTransformer
    _model  = SentenceTransformer(cfg.embedding_model)
    _has_st = True
    log.info("Sentence-transformers loaded")
except Exception as e:
    log.warning(f"sentence-transformers unavailable: {e}")
    _has_st = False

try:
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue
    _has_qdrant = True
except Exception:
    _has_qdrant = False


class KnowledgeStore:
    def __init__(self):
        self._store: list[dict] = []
        self._counter = 0
        if _has_qdrant:
            self.client = QdrantClient(":memory:")
            self.client.recreate_collection(
                collection_name="quant",
                vectors_config=VectorParams(size=cfg.vector_dim, distance=Distance.COSINE),
            )
        else:
            self.client = None

    def _embed(self, text: str) -> list[float]:
        if _has_st:
            return _model.encode(text, normalize_embeddings=True).tolist()
        import hashlib
        h = hashlib.sha256(text.encode()).digest()
        return [((h[i % 32]) / 127.5 - 1.0) for i in range(cfg.vector_dim)]

    def ingest(self, context: dict) -> int:
        chunks = self._to_chunks(context)
        for text, meta in chunks:
            vec = self._embed(text)
            self._counter += 1
            if _has_qdrant and self.client:
                from qdrant_client.models import PointStruct
                self.client.upsert("quant", points=[PointStruct(
                    id=self._counter, vector=vec, payload={"text": text, **meta}
                )])
            else:
                self._store.append({"id": self._counter, "vec": vec, "text": text, **meta})
        log.info(f"Ingested {len(chunks)} knowledge chunks")
        return len(chunks)

    def search(self, query: str, top_k: int = 6, ticker: Optional[str] = None) -> str:
        qv = self._embed(query)
        if _has_qdrant and self.client:
            from qdrant_client.models import Filter, FieldCondition, MatchValue
            filt = Filter(must=[FieldCondition(key="ticker", match=MatchValue(value=ticker))]) if ticker else None
            # Use query_points for newer Qdrant client (v1.7+)
            hits = self.client.query_points(
                collection_name="quant",
                query=qv,
                limit=top_k,
                query_filter=filt
            ).points
            texts = [h.payload.get("text", "") for h in hits]
        else:
            qv_arr = np.array(qv)
            scored = []
            for item in self._store:
                if ticker and item.get("ticker") != ticker:
                    continue
                iv  = np.array(item["vec"])
                sim = float(np.dot(qv_arr, iv) / (np.linalg.norm(qv_arr) * np.linalg.norm(iv) + 1e-9))
                scored.append((sim, item["text"]))
            scored.sort(reverse=True)
            texts = [t for _, t in scored[:top_k]]
        return "\n\n".join(texts) or "No relevant context."

    def _to_chunks(self, ctx: dict) -> list[tuple[str, dict]]:
        chunks = []
        ts = ctx.get("fetch_timestamp", "")
        for ticker, snap in ctx.get("market", {}).items():
            p    = snap.get("price", {})
            tech = snap.get("technicals", {}) or {}
            chunks.append((
                f"PRICE {ticker}: ${p.get('current',0):.2f} | "
                f"1d {p.get('change_1d',0):+.2f}% | 1m {p.get('change_1m',0):+.2f}% | "
                f"3m {p.get('change_3m',0):+.2f}% | MCap ${p.get('market_cap_b',0):.1f}B | "
                f"52W H:{p.get('high_52w',0)} L:{p.get('low_52w',0)} | Sector:{p.get('sector','')}",
                {"ticker": ticker, "type": "price", "ts": ts}
            ))
            if tech:
                sig_str = " | ".join(tech.get("technical_signals", []))
                chunks.append((
                    f"TECHNICALS {ticker}: RSI={tech.get('rsi',50):.1f} | "
                    f"MACD_hist={tech.get('macd_histogram',0):.4f} | "
                    f"vs_SMA50={tech.get('price_vs_sma50',0):+.1f}% | "
                    f"vs_SMA200={tech.get('price_vs_sma200',0):+.1f}% | "
                    f"ATR=${tech.get('atr',0):.2f} | {sig_str}",
                    {"ticker": ticker, "type": "technical", "ts": ts}
                ))
            for art in snap.get("news", []):
                chunks.append((
                    f"NEWS {ticker}: {art.get('title','')} | {art.get('summary','')}",
                    {"ticker": ticker, "type": "news", "ts": ts}
                ))
        econ = ctx.get("economic", {})
        chunks.append((
            f"MACRO: rates={econ.get('fed_funds_rate',{}).get('value','?')}% | "
            f"VIX={econ.get('vix',{}).get('value','?')} | "
            f"yield_curve={econ.get('yield_curve',{}).get('value','?')}% | "
            f"unemployment={econ.get('unemployment',{}).get('value','?')}% | "
            f"{econ.get('interpretation','')}",
            {"ticker": "MACRO", "type": "economic", "ts": ts}
        ))
        return chunks
