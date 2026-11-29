"""Semantic Promise Tracker backed by ChromaDB with automatic in-memory fallback."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional, Protocol
from uuid import uuid4

from agent.config import DEFAULT_POLICY
from agent.state import PromiseRecord

try:
    import chromadb  # type: ignore
except ImportError:
    chromadb = None


def _is_date_passed(promised_date: str) -> bool:
    """Return True if promised_date (YYYY-MM-DD) is strictly before today."""
    try:
        return date.fromisoformat(promised_date) < date.today()
    except ValueError:
        return False


class MemoryStoreProtocol(Protocol):
    """Abstract interface for client payment promise persistence and recall."""

    def store_promise(self, client_id: str, invoice_id: str, promise_text: str, promised_date: str) -> PromiseRecord: ...
    def recall_promises(self, client_id: str, query: str = "", top_k: int = 5) -> list[PromiseRecord]: ...
    def clear(self) -> None: ...


class InMemoryPromiseStore:
    """Keyword-scored in-memory fallback when ChromaDB is unavailable or in test mode."""

    def __init__(self) -> None:
        self._records: list[PromiseRecord] = []

    def store_promise(self, client_id: str, invoice_id: str, promise_text: str, promised_date: str) -> PromiseRecord:
        record = PromiseRecord(
            promise_id=f"PROM-{uuid4().hex[:8].upper()}",
            client_id=client_id,
            invoice_id=invoice_id,
            promise_text=promise_text,
            promised_date=promised_date,
            created_at=datetime.now(timezone.utc).isoformat(),
            is_broken=_is_date_passed(promised_date),
        )
        self._records.append(record)
        return record

    def recall_promises(self, client_id: str, query: str = "", top_k: int = 5) -> list[PromiseRecord]:
        client_recs = [r for r in self._records if r.client_id == client_id]
        tokens = {t for t in query.lower().split() if len(t) > 2}
        scored = [
            (
                sum(1 for t in tokens if t in r.promise_text.lower() or t in r.invoice_id.lower()),
                r.model_copy(update={"is_broken": _is_date_passed(r.promised_date)}),
            )
            for r in client_recs
        ]
        scored.sort(key=lambda item: (item[0], item[1].is_broken), reverse=True)
        return [rec for _, rec in scored[:top_k]]

    def clear(self) -> None:
        self._records.clear()


class ChromaPromiseStore:
    """Persistent ChromaDB-backed semantic store for client payment promises."""

    def __init__(self, persist_dir: str) -> None:
        if chromadb is None:
            raise ImportError("chromadb is not installed.")
        self._client = chromadb.PersistentClient(path=persist_dir)
        self._collection = self._client.get_or_create_collection(name="client_promises")

    def store_promise(self, client_id: str, invoice_id: str, promise_text: str, promised_date: str) -> PromiseRecord:
        pid = f"PROM-{uuid4().hex[:8].upper()}"
        created = datetime.now(timezone.utc).isoformat()
        broken = _is_date_passed(promised_date)
        self._collection.add(
            ids=[pid],
            documents=[f"Invoice {invoice_id}: {promise_text} (promised by {promised_date})"],
            metadatas=[{
                "client_id": client_id,
                "invoice_id": invoice_id,
                "promise_text": promise_text,
                "promised_date": promised_date,
                "created_at": created,
            }],
        )
        return PromiseRecord(
            promise_id=pid,
            client_id=client_id,
            invoice_id=invoice_id,
            promise_text=promise_text,
            promised_date=promised_date,
            created_at=created,
            is_broken=broken,
        )

    def recall_promises(self, client_id: str, query: str = "", top_k: int = 5) -> list[PromiseRecord]:
        res = self._collection.query(
            query_texts=[query or "payment promise"],
            n_results=top_k,
            where={"client_id": client_id},
        )
        ids = (res.get("ids") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        records: list[PromiseRecord] = []
        for pid, meta in zip(ids, metas):
            pdate = str(meta.get("promised_date", ""))
            records.append(PromiseRecord(
                promise_id=pid,
                client_id=str(meta.get("client_id", client_id)),
                invoice_id=str(meta.get("invoice_id", "")),
                promise_text=str(meta.get("promise_text", "")),
                promised_date=pdate,
                created_at=str(meta.get("created_at", "")),
                is_broken=_is_date_passed(pdate),
            ))
        return records

    def clear(self) -> None:
        self._client.delete_collection("client_promises")
        self._collection = self._client.get_or_create_collection(name="client_promises")


class PromiseMemoryStore:
    """Facade selecting ChromaDB when available or falling back to InMemoryPromiseStore."""

    def __init__(self, backend: Optional[MemoryStoreProtocol] = None, use_in_memory: bool = False) -> None:
        if backend is not None:
            self._backend: MemoryStoreProtocol = backend
        elif (not use_in_memory) and chromadb is not None:
            self._backend = ChromaPromiseStore(DEFAULT_POLICY.chroma_persist_dir)
        else:
            self._backend = InMemoryPromiseStore()

    def store_promise(self, client_id: str, invoice_id: str, promise_text: str, promised_date: str) -> dict[str, Any]:
        return self._backend.store_promise(client_id, invoice_id, promise_text, promised_date).model_dump()

    def recall_promises(self, client_id: str, query: str = "", top_k: int = 5) -> dict[str, Any]:
        recs = [r.model_dump() for r in self._backend.recall_promises(client_id, query, top_k)]
        return {"client_id": client_id, "count": len(recs), "broken_promises_count": sum(1 for r in recs if r["is_broken"]), "promises": recs}

    def clear(self) -> None:
        self._backend.clear()


_GLOBAL_PROMISE_STORE: Optional[PromiseMemoryStore] = None


def get_promise_store() -> PromiseMemoryStore:
    global _GLOBAL_PROMISE_STORE
    if _GLOBAL_PROMISE_STORE is None:
        _GLOBAL_PROMISE_STORE = PromiseMemoryStore(use_in_memory=True)
        seed_default_promises(_GLOBAL_PROMISE_STORE)
    return _GLOBAL_PROMISE_STORE


def reset_promise_store(use_in_memory: bool = True) -> PromiseMemoryStore:
    global _GLOBAL_PROMISE_STORE
    _GLOBAL_PROMISE_STORE = PromiseMemoryStore(use_in_memory=use_in_memory)
    seed_default_promises(_GLOBAL_PROMISE_STORE)
    return _GLOBAL_PROMISE_STORE


def seed_default_promises(store: PromiseMemoryStore) -> None:
    """Seed a broken payment promise from 10 days ago for Beacon Logistics (CLI-002 / INV-1002)."""
    ten_days_ago = (date.today() - timedelta(days=10)).isoformat()
    store.store_promise(
        client_id="CLI-002",
        invoice_id="INV-1002",
        promise_text="Beacon Logistics AP promised full wire settlement of $2,800 within 5 business days.",
        promised_date=ten_days_ago,
    )
