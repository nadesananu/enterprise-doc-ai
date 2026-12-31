"""Step 3: per-session indexing with RBAC metadata stamping.

ChromaStore  - ChromaDB collection (default ONNX all-MiniLM-L6-v2 embeddings, runs locally).
MemoryStore  - dependency-free hashing-embedding fallback so the logic can be tested offline.
Both keep a `records` dict so BM25 can run over RBAC-filtered chunks *before* any scoring.
"""
from __future__ import annotations

import hashlib
import math
import re
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from .config import ROLE_CATEGORY_ACCESS, ROLE_GROUPS, ROLES, role_flag


@dataclass
class ChunkRecord:
    chunk_id: str
    doc_id: str
    doc_title: str
    category: str
    index: int
    heading: str
    text: str
    flags: dict
    hard_spans: list = field(default_factory=list)  # (start, end, label) relative to `text`
    hard_full: list = field(default_factory=list)   # (label, FULL raw block) for blocks overlapping this chunk (local only)
    tokens: list = field(default_factory=list, repr=False)
    source_file: str = ""       # original file name, e.g. Verizon_Dummy_PDPA_Contract.pdf
    page_start: int = 0         # PDF page numbers (0 = not a paginated file)
    page_end: int = 0
    line_start: int = 0         # line numbers of the extracted text on that page (TXT: real file lines)
    line_end: int = 0
    clauses: str = ""           # e.g. "3.3\u20133.6"
    group: str = ""             # section-level access group (procurement documents), e.g. "procurement"

    def location(self) -> str:
        parts = []
        if self.page_start:
            parts.append(f"p. {self.page_start}" if self.page_start == self.page_end else f"pp. {self.page_start}\u2013{self.page_end}")
        if self.line_start:
            if self.page_start and self.page_start != self.page_end:
                parts.append(f"line {self.line_start} (p. {self.page_start}) to line {self.line_end} (p. {self.page_end})")
            elif self.line_end != self.line_start:
                parts.append(f"lines {self.line_start}\u2013{self.line_end}")
            else:
                parts.append(f"line {self.line_start}")
        if self.clauses:
            parts.append(("clauses " if "\u2013" in self.clauses else "clause ") + self.clauses)
        return ", ".join(parts)

    def citation(self) -> str:
        loc = self.location()
        return f"{self.source_file or self.doc_id}" + (f", {loc}" if loc else "")

    @property
    def embed_text(self) -> str:
        head = f"{self.doc_title} | {self.heading}" if self.heading else self.doc_title
        return f"{head}\n{self.text}"

    def allowed(self, role: str) -> bool:
        return bool(self.flags.get(role_flag(role)))


def stamp_flags(category: str, group: Optional[str] = None) -> dict:
    """allow_<role> flags. With a section `group` (procurement documents) the group decides, otherwise the category."""
    if group:
        return {role_flag(r): group in ROLE_GROUPS[r] and category in ROLE_CATEGORY_ACCESS[r] for r in ROLES}
    return {role_flag(r): category in ROLE_CATEGORY_ACCESS[r] for r in ROLES}


class BaseStore:
    backend = "base"

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.records: dict[str, ChunkRecord] = {}
        self.docs: dict[str, dict] = {}

    # ----- ingestion
    def add_document(self, doc_id: str, title: str, category: str, records: list[ChunkRecord],
                     is_sample: bool = False) -> None:
        for r in records:
            self.records[r.chunk_id] = r
        self.docs[doc_id] = {"doc_id": doc_id, "title": title, "category": category,
                             "n_chunks": len(records), "is_sample": is_sample}
        self._index(records)

    def delete_documents(self, doc_ids: Iterable[str]) -> None:
        ids = set(doc_ids)
        gone = [cid for cid, r in self.records.items() if r.doc_id in ids]
        for cid in gone:
            self.records.pop(cid)
        for d in ids:
            self.docs.pop(d, None)
        self._unindex(gone)

    # ----- RBAC pre-filter (runs before BM25 *and* vector scoring)
    def allowed_records(self, role: str, doc_ids: Optional[Iterable[str]] = None) -> list[ChunkRecord]:
        wanted = set(doc_ids) if doc_ids else None
        return [r for r in self.records.values()
                if r.allowed(role) and (wanted is None or r.doc_id in wanted)]

    def vector_search(self, query: str, role: str, doc_ids: Optional[Iterable[str]], k: int) -> list[tuple[str, float]]:
        raise NotImplementedError

    def _index(self, records: list[ChunkRecord]) -> None:
        raise NotImplementedError

    def _unindex(self, chunk_ids: list[str]) -> None:
        raise NotImplementedError

    def reset(self) -> None:
        self.delete_documents(list(self.docs))


# ---------------------------------------------------------------------------------------
class MemoryStore(BaseStore):
    backend = "memory"
    DIM = 512

    def __init__(self, session_id: str) -> None:
        super().__init__(session_id)
        self._vecs: dict[str, list[float]] = {}

    @classmethod
    def _embed(cls, text: str) -> list[float]:
        vec = [0.0] * cls.DIM
        toks = re.findall(r"[a-z0-9]+", text.lower())
        feats = toks + [a + "_" + b for a, b in zip(toks, toks[1:])]
        for f in feats:
            h = int(hashlib.md5(f.encode()).hexdigest(), 16)
            vec[h % cls.DIM] += 1.0 if (h >> 20) & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def _index(self, records):
        for r in records:
            self._vecs[r.chunk_id] = self._embed(r.embed_text)

    def _unindex(self, chunk_ids):
        for c in chunk_ids:
            self._vecs.pop(c, None)

    def vector_search(self, query, role, doc_ids, k):
        q = self._embed(query)
        scored = []
        for r in self.allowed_records(role, doc_ids):
            v = self._vecs[r.chunk_id]
            scored.append((r.chunk_id, sum(a * b for a, b in zip(q, v))))
        scored.sort(key=lambda x: -x[1])
        return scored[:k]


# ---------------------------------------------------------------------------------------
class ChromaStore(BaseStore):
    backend = "chroma"

    def __init__(self, session_id: str, persist_dir: Optional[str] = None) -> None:
        super().__init__(session_id)
        import chromadb

        self._client = chromadb.PersistentClient(path=persist_dir) if persist_dir else chromadb.EphemeralClient()
        self.collection_name = f"ppedi_sess_{session_id}"
        self._col = self._client.get_or_create_collection(
            self.collection_name, metadata={"hnsw:space": "cosine"})
        # Self-test the embedder NOW so a broken ONNX/tokenizers install fails here (and falls back
        # to the in-memory store) instead of crashing later inside upsert().
        try:
            self._col.upsert(ids=["__probe__"], documents=["embedding self-test"], metadatas=[{"probe": True}])
            self._col.delete(ids=["__probe__"])
        except Exception as exc:
            raise RuntimeError(f"Chroma embedding self-test failed: {type(exc).__name__}: {exc}") from exc

    def _index(self, records):
        if not records:
            return
        self._col.upsert(
            ids=[r.chunk_id for r in records],
            documents=[r.embed_text for r in records],
            metadatas=[{"doc_id": r.doc_id, "category": r.category, "heading": r.heading[:200],
                        **r.flags} for r in records],
        )

    def _unindex(self, chunk_ids):
        if chunk_ids:
            self._col.delete(ids=chunk_ids)

    def vector_search(self, query, role, doc_ids, k):
        allowed = self.allowed_records(role, doc_ids)
        if not allowed:
            return []
        conds = [{role_flag(role): True}]
        if doc_ids:
            conds.append({"doc_id": {"$in": list(doc_ids)}})
        where = conds[0] if len(conds) == 1 else {"$and": conds}
        res = self._col.query(query_texts=[query], n_results=min(k, len(allowed)), where=where)
        return [(cid, 1.0 - float(d)) for cid, d in zip(res["ids"][0], res["distances"][0])]


def make_store(session_id: str, backend: str = "auto", persist_dir: Optional[str] = None) -> BaseStore:
    if backend in ("auto", "chroma"):
        try:
            return ChromaStore(session_id, persist_dir)
        except Exception as exc:
            if backend == "chroma":
                raise
            print(f"[ppedi] ChromaDB unavailable ({type(exc).__name__}: {exc}); using in-memory fallback store.")
    return MemoryStore(session_id)


# ---------------------------------------------------------------------------------------
class Registry:
    """Per-session SQLite registry (ppedi_<id>.db -> documents table)."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS documents (doc_id TEXT PRIMARY KEY, title TEXT, category TEXT, "
            "n_chunks INTEGER, is_sample INTEGER, uploaded_ts REAL)")
        self._db.commit()

    def add(self, doc_id: str, title: str, category: str, n_chunks: int, is_sample: bool) -> None:
        self._db.execute("INSERT OR REPLACE INTO documents VALUES (?,?,?,?,?,?)",
                         (doc_id, title, category, n_chunks, int(is_sample), time.time()))
        self._db.commit()

    def remove_uploads(self) -> list[str]:
        ids = [r[0] for r in self._db.execute("SELECT doc_id FROM documents WHERE is_sample=0")]
        self._db.execute("DELETE FROM documents WHERE is_sample=0")
        self._db.commit()
        return ids

    def rows(self) -> list[dict]:
        cur = self._db.execute("SELECT doc_id,title,category,n_chunks,is_sample FROM documents ORDER BY title")
        return [dict(zip(("doc_id", "title", "category", "n_chunks", "is_sample"), r)) for r in cur]
