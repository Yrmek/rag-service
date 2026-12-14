import hashlib
import re
import threading
import time
from typing import Iterable

from app.config import settings
from app.logger import logger

_RU_SUFFIXES = (
    "ому", "ами", "ого", "ему", "ыми", "ими",
    "ая", "яя", "ое", "ее", "ый", "ий", "ой", "ую", "юю",
    "ам", "ям", "ах", "ях", "ом", "ем", "ев", "ов", "ие", "ые",
    "а", "я", "о", "е", "ы", "и", "у", "ю", "й", "ь",
)


def _stem(token: str) -> str:
    if len(token) <= 4:
        return token
    for suf in _RU_SUFFIXES:
        if token.endswith(suf) and len(token) - len(suf) >= 4:
            return token[: -len(suf)]
    return token


def tokenize(text: str) -> set[str]:
    return {_stem(t) for t in re.findall(r"\b\w{3,}\b", text.lower())}


def _score(text: str, query_tokens: set[str]) -> float:
    if not query_tokens:
        return 0.0
    text_stems = tokenize(text)
    matched = sum(
        1 for qt in query_tokens
        if any(ts.startswith(qt) or qt.startswith(ts) for ts in text_stems)
    )
    return matched / len(query_tokens)


def _chunk_key(url: str, text: str) -> str:
    h = hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()[:12]
    return f"{url}|{h}"


class EvidenceStore:
    def __init__(self) -> None:
        self._store: dict[str, list[dict]] = {}
        self._urls: dict[str, set[str]] = {}
        self._lock = threading.Lock()

    def add(self, session_id: str, chunks: Iterable[dict]) -> int:
        if not session_id:
            return 0
        max_n = getattr(settings, "evidence_max_chunks_per_session", 200)
        added = 0
        with self._lock:
            pool = self._store.setdefault(session_id, [])
            existing = {c["_key"] for c in pool}
            now = time.time()
            for ch in chunks:
                text = (ch.get("text") or "").strip()
                if not text:
                    continue
                url = ch.get("url", "")
                key = _chunk_key(url, text)
                if key in existing:
                    continue
                existing.add(key)
                pool.append({
                    "text": text,
                    "url": url,
                    "source": ch.get("source", "web"),
                    "topic": ch.get("topic"),
                    "ts": now,
                    "_key": key,
                })
                added += 1

            if len(pool) > max_n:
                self._store[session_id] = pool[-max_n:]
        if added:
            logger.info(f"[Evidence] +{added} chunks for session {session_id} (total: {len(self._store.get(session_id, []))})")
        return added

    def mark_url_fetched(self, session_id: str, url: str) -> None:
        if not session_id or not url:
            return
        with self._lock:
            self._urls.setdefault(session_id, set()).add(url.split("#")[0].rstrip("/"))

    def already_fetched(self, session_id: str, url: str) -> bool:
        if not session_id or not url:
            return False
        with self._lock:
            return url.split("#")[0].rstrip("/") in self._urls.get(session_id, set())

    def _alive(self, session_id: str) -> list[dict]:
        ttl = getattr(settings, "evidence_ttl_seconds", 1800)
        now = time.time()
        pool = self._store.get(session_id, [])
        if not pool:
            return []
        fresh = [c for c in pool if now - c["ts"] <= ttl]
        if len(fresh) != len(pool):
            self._store[session_id] = fresh
        return fresh

    def retrieve(self, session_id: str, query: str, top_k: int = 5) -> list[dict]:
        if not session_id:
            return []
        qt = tokenize(query)
        with self._lock:
            pool = self._alive(session_id)
            scored = sorted(
                ((c, _score(c["text"], qt)) for c in pool),
                key=lambda x: x[1],
                reverse=True,
            )
        return [c for c, s in scored[:top_k] if s > 0]

    def best_score(self, session_id: str, query: str) -> float:
        if not session_id:
            return 0.0
        qt = tokenize(query)
        with self._lock:
            pool = self._alive(session_id)
        return max((_score(c["text"], qt) for c in pool), default=0.0)

    def clear(self, session_id: str) -> None:
        with self._lock:
            self._store.pop(session_id, None)
            self._urls.pop(session_id, None)


evidence_store = EvidenceStore()
