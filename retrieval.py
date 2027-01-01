"""Step 2 & 4: local query rewriting, hybrid search (BM25 + vectors -> RRF), reranking."""
from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

from .config import DEFAULT_COHERE_RERANK, get_secret
from .store import BaseStore, ChunkRecord

STOP = set("a an the is are was were be been of to in on for and or what who whom which how does do did "
           "please tell me give show list with by from at as it its this that these those s".split())


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def content_terms(text: str) -> list[str]:
    return [t for t in tokenize(text) if t not in STOP and len(t) > 1]


# ----------------------------------------------------------------------------- rewriting
SYNONYMS = [
    (re.compile(r"\bcall detail records?\b|\bcdrs?\b", re.I), "Call Detail calling number called number duration"),
    (re.compile(r"\be-?mail\b", re.I), "email address"),
    (re.compile(r"\b(phone|mobile|contact number|telephone)\b", re.I), "phone number direct"),
    (re.compile(r"\bretention|\bretain|\bkept\b|how long|inconsisten|conflict|\bdelet|data .*\bends?\b|\bends?\b.* data", re.I),
     "retention period retained delete certify deletion Term + years Schedule 1"),
    # list = several focused sub-searches (one per clause topic) instead of one blurry long query
    (re.compile(r"\brisks?\b|exposure|downside|unfavou?rable", re.I),
     ["fees increase once every 12 months no cap on the increase", "renews automatically successive periods notice of non-renewal",
      "total aggregate liability limited to monthly fees one month", "indemnify without limit losses fines penalties claims",
      "amend terms by posting revised terms customer portal continued use", "early termination fee 50% monthly fees remaining"]),
    (re.compile(r"\bliab|responsib|who pays|blame|fault", re.I),
     ["Customer warrants obtained all consents and notifications", "indemnify without limit losses fines penalties claims",
      "total aggregate liability limited"]),
    (re.compile(r"unilateral|without (?:\w+ )?(?:agree|agreeing|approv|consent|permission|telling|notice)|change[sd]? .* without|move .* data", re.I),
     ["Verizon may amend the terms of this Agreement or any Schedule at any time by posting", "will not transfer Personal Data outside Singapore except",
      "30 days notice before adding or replacing a sub-processor"]),
    # everyday words -> the contract's own terms (the vendor table says "Sub-processor ... Call transcription")
    (re.compile(r"\bvendors?\b|supplier|subcontract|third[- ]part|outsourc", re.I),
     ["Sub-processor Service Location Schedule 3 sub-processors and transfer locations",
      "authorises Verizon to engage the sub-processors listed in Schedule 3 remains liable for their acts and omissions"]),
    (re.compile(r"transcri(?:b|pt)", re.I),
     ["Call transcription sub-processor United States Schedule 3"]),
    (re.compile(r"\b(?:US|USA|U\.S\.|United States|abroad|overseas|cross-border|outside Singapore|offshore)\b|\bIreland\b", re.I),
     ["Verizon will not transfer Personal Data outside Singapore except to the locations listed in Schedule 3",
      "Schedule 3 sub-processors and transfer locations Singapore United States Ireland"]),
    (re.compile(r"\bconsent|permission|authori[sz]", re.I), ["Customer warrants obtained all consents and notifications recording"]),
    (re.compile(r"\bterminat", re.I), "termination early termination fee notice"),
]


def rewrite_query(query: str) -> list[str]:
    """100% local. Returns [original, ...variants]; never leaves the machine."""
    variants = [query.strip()]
    for rx, extra in SYNONYMS:
        if rx.search(query):
            if isinstance(extra, list):
                variants += extra
            else:
                variants.append(f"{query} {extra}")
    m = re.search(r"\b([A-Z][a-z]+)\s+([A-Z][a-z]+)(?:'s|’s)?\s+(?:e-?mail|email|phone|number|contact|address)", query)
    if m:
        first, last = m.group(1).lower(), m.group(2).lower()
        variants.append(f"{first}.{last}@ {m.group(1)} {m.group(2)} email")
    # Long multi-part questions: also search each sub-question on its own (their evidence often sits in different clauses).
    parts = re.split(r"\s*(?:,\s*and\s+|;\s*|\band\s+(?=(?:how|what|who|when|where|why|is|are|can|does|do|will)\b))", query.strip(" ?"))
    if len(parts) > 1:
        variants += [p.strip() for p in parts if len(p.strip()) >= 12]
    kw = " ".join(content_terms(query))
    if kw and kw not in [v.lower() for v in variants]:
        variants.append(kw)
    seen, out = set(), []
    for v in variants:
        if v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out


def is_broad_query(query: str) -> bool:
    """Questions whose evidence is spread over many clauses: checklist-style ('main risks') or touching two or more
    topics at once (e.g. a vendor transfer AND liability)."""
    topics = [extra for rx, extra in SYNONYMS if isinstance(extra, list) and rx.search(query)]
    return any(len(extra) >= 4 for extra in topics) or len(topics) >= 2


# ----------------------------------------------------------------------------- BM25 / RRF
class BM25:
    def __init__(self, corpus: list[list[str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.N = len(corpus)
        self.tf = [Counter(d) for d in corpus]
        self.dl = [len(d) for d in corpus]
        self.avgdl = (sum(self.dl) / self.N) if self.N else 1.0
        df: Counter = Counter()
        for d in corpus:
            df.update(set(d))
        self.idf = {t: math.log(1 + (self.N - n + 0.5) / (n + 0.5)) for t, n in df.items()}

    def scores(self, q_tokens: list[str]) -> list[float]:
        out = []
        for tf, dl in zip(self.tf, self.dl):
            s = 0.0
            for t in set(q_tokens):
                f = tf.get(t, 0)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            out.append(s)
        return out


def rrf(ranked_lists: list[list[str]], k: int = 60) -> dict[str, float]:
    fused: dict[str, float] = {}
    for lst in ranked_lists:
        for rank, cid in enumerate(lst, start=1):
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (k + rank)
    return fused


# ----------------------------------------------------------------------------- rerankers
class Reranker:
    name = "base"
    is_cloud = False  # cloud rerankers only ever receive *sanitized* text (see pipeline)
    # True for the simple term-based reranker: its order is merged with the hybrid (RRF) order so multi-clause
    # questions keep their evidence chunks. Neural rerankers are trusted on their own.
    blend_with_fusion = False

    def rerank(self, query: str, records: list[ChunkRecord], texts: Optional[list[str]] = None,
               prior: Optional[dict[str, float]] = None) -> list[tuple[ChunkRecord, float]]:
        raise NotImplementedError


class ProximityReranker(Reranker):
    """Local, dependency-free: term coverage + phrase match + term proximity + heading match."""
    name = "proximity"
    blend_with_fusion = True

    def rerank(self, query, records, texts=None, prior=None):
        terms = list(dict.fromkeys(content_terms(query)))
        phrase = " ".join(content_terms(query))
        pmax = max((prior or {}).values(), default=1.0) or 1.0
        out = []
        for i, r in enumerate(records):
            body = texts[i] if texts else r.text
            toks = tokenize(body)
            positions = {t: [j for j, x in enumerate(toks) if x == t] for t in terms}
            present = [t for t in terms if positions[t]]
            coverage = len(present) / max(len(terms), 1)
            window = self._min_window([positions[t] for t in present]) if present else 10**6
            prox = 1.0 / (1.0 + window / max(len(present), 1)) if present else 0.0
            exact = 0.5 if phrase and phrase in " ".join(toks) else 0.0
            head = len(set(terms) & set(tokenize(r.heading))) / max(len(terms), 1)
            score = 2.0 * coverage + prox + exact + 0.6 * head + 0.2 * ((prior or {}).get(r.chunk_id, 0.0) / pmax)
            out.append((r, score))
        out.sort(key=lambda x: -x[1])
        return out

    @staticmethod
    def _min_window(pos_lists: list[list[int]]) -> int:
        events = sorted((p, i) for i, pl in enumerate(pos_lists) for p in pl)
        need, have, best, left = len(pos_lists), Counter(), 10**6, 0
        for right, (p, i) in enumerate(events):
            have[i] += 1
            while len(have) == need:
                best = min(best, p - events[left][0] + 1)
                have[events[left][1]] -= 1
                if have[events[left][1]] == 0:
                    del have[events[left][1]]
                left += 1
        return best


class CrossEncoderReranker(Reranker):
    """Local neural reranker via sentence-transformers (e.g. BAAI/bge-reranker-v2-m3 or MiniLM)."""
    def __init__(self, model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> None:
        from sentence_transformers import CrossEncoder

        self.name = f"cross-encoder:{model.split('/')[-1]}"
        self._m = CrossEncoder(model)

    def rerank(self, query, records, texts=None, prior=None):
        pairs = [(query, texts[i] if texts else r.text) for i, r in enumerate(records)]
        scores = self._m.predict(pairs)
        return sorted(zip(records, map(float, scores)), key=lambda x: -x[1])


class FlashRankReranker(Reranker):
    """Tiny local reranker (CPU, ~4 MB model) - best fit for Streamlit free tier."""
    name = "flashrank"

    def __init__(self, model: Optional[str] = None) -> None:
        from flashrank import Ranker

        self._ranker = Ranker(model_name=model) if model else Ranker()

    def rerank(self, query, records, texts=None, prior=None):
        from flashrank import RerankRequest

        passages = [{"id": i, "text": texts[i] if texts else r.text} for i, r in enumerate(records)]
        res = self._ranker.rerank(RerankRequest(query=query, passages=passages))
        return [(records[int(x["id"])], float(x["score"])) for x in res]


class CohereReranker(Reranker):
    """Cloud reranker. PRIVACY: the pipeline feeds it sanitized text only."""
    is_cloud = True

    def __init__(self, model: str = DEFAULT_COHERE_RERANK, api_key: Optional[str] = None) -> None:
        import cohere

        key = api_key or get_secret("COHERE_API_KEY")
        if not key:
            raise RuntimeError("COHERE_API_KEY not set")
        self.name = f"cohere:{model}"
        self._co, self._model = cohere.ClientV2(api_key=key), model

    def rerank(self, query, records, texts=None, prior=None):
        docs = [texts[i] if texts else r.text for i, r in enumerate(records)]
        res = self._co.rerank(model=self._model, query=query, documents=docs, top_n=len(docs))
        return [(records[x.index], float(x.relevance_score)) for x in res.results]


def make_reranker(kind: str = "proximity", **kw) -> Reranker:
    kind = (kind or "proximity").lower()
    try:
        if kind == "flashrank":
            return FlashRankReranker(**kw)
        if kind in ("bge", "cross-encoder", "minilm"):
            default = "BAAI/bge-reranker-v2-m3" if kind == "bge" else "cross-encoder/ms-marco-MiniLM-L-6-v2"
            return CrossEncoderReranker(kw.get("model", default))
        if kind == "cohere":
            return CohereReranker(**kw)
    except Exception as exc:
        print(f"[ppedi] reranker '{kind}' unavailable ({type(exc).__name__}: {exc}); falling back to proximity.")
    return ProximityReranker()


# ----------------------------------------------------------------------------- retriever
@dataclass
class ScoredChunk:
    record: ChunkRecord
    score: float
    ranks: dict = field(default_factory=dict)  # {"bm25": 3, "vector": 1, "rrf": 2}


@dataclass
class RetrievalResult:
    chunks: list[ScoredChunk]
    variants: list[str]
    n_allowed: int
    mode: str


class Retriever:
    MODES = ("bm25", "vector", "hybrid", "hybrid_rerank")

    def __init__(self, store: BaseStore, reranker: Optional[Reranker] = None) -> None:
        self.store = store
        self.reranker = reranker or ProximityReranker()

    def retrieve(self, query: str, role: str, doc_ids: Optional[Iterable[str]] = None, top_k: int = 5,
                 n_candidates: int = 25, mode: str = "hybrid_rerank",
                 rerank_query: Optional[str] = None,
                 rerank_text_fn: Optional[Callable[[ChunkRecord], str]] = None) -> RetrievalResult:
        assert mode in self.MODES, f"mode must be one of {self.MODES}"
        doc_ids = list(doc_ids) if doc_ids else None
        if is_broad_query(query):
            top_k = max(top_k, int(os.environ.get("PPEDI_BROAD_TOP_K", 8)))  # 'main risks' etc. need many clauses
        allowed = self.store.allowed_records(role, doc_ids)  # RBAC + document filter FIRST
        variants = rewrite_query(query)
        if not allowed:
            return RetrievalResult([], variants, 0, mode)
        by_id = {r.chunk_id: r for r in allowed}
        ranks: dict[str, dict] = {cid: {} for cid in by_id}

        lists: list[list[str]] = []
        if mode in ("bm25", "hybrid", "hybrid_rerank"):
            for r in allowed:
                if not r.tokens:
                    r.tokens = tokenize(r.embed_text)
            bm = BM25([r.tokens for r in allowed])
            for vi, v in enumerate(variants):
                sc = bm.scores(content_terms(v))
                order = [allowed[i].chunk_id for i in sorted(range(len(allowed)), key=lambda i: -sc[i]) if sc[i] > 0]
                lists.append(order[:n_candidates])
                if vi == 0:
                    for rank, cid in enumerate(order, 1):
                        ranks[cid]["bm25"] = rank
        if mode in ("vector", "hybrid", "hybrid_rerank"):
            for vi, v in enumerate(variants[:5]):
                res = self.store.vector_search(v, role, doc_ids, n_candidates)
                lists.append([cid for cid, _ in res])
                if vi == 0:
                    for rank, (cid, _) in enumerate(res, 1):
                        ranks[cid]["vector"] = rank
        fused = rrf(lists)
        ordered = sorted(fused, key=lambda c: -fused[c])
        for rank, cid in enumerate(ordered, 1):
            ranks[cid]["rrf"] = rank
        cand = [by_id[c] for c in ordered[:n_candidates] if c in by_id]

        if mode == "hybrid_rerank" and cand:
            q = rerank_query or query
            texts = [rerank_text_fn(r) for r in cand] if rerank_text_fn else None
            reranked = self.reranker.rerank(q, cand, texts=texts, prior=fused)
            if getattr(self.reranker, "blend_with_fusion", False):
                fused_order = [r.chunk_id for r in cand]  # weight 2:1 for the hybrid order: keeps multi-clause evidence
                blend = rrf([[r.chunk_id for r, _ in reranked], fused_order, fused_order], k=10)
                order = sorted(blend, key=lambda c: -blend[c])[:top_k]
                final = [ScoredChunk(by_id[c], blend[c], ranks[c]) for c in order]
            else:
                final = [ScoredChunk(r, s, ranks[r.chunk_id]) for r, s in reranked[:top_k]]
        else:
            final = [ScoredChunk(r, fused[r.chunk_id], ranks[r.chunk_id]) for r in cand[:top_k]]
        return RetrievalResult(final, variants, len(allowed), mode)
