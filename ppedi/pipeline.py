"""The 8-step runtime pipeline (Flow B) + ingestion (Flow A) wrapped in one Session object."""
from __future__ import annotations

import math
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Union

from .audit import AuditLog, sha256_hex
from .chunking import (build_line_index, chunk_by_sections, chunk_document, clean_pages, clause_range, extract_pages,
                       locate_chunk, normalize_text)
from .config import GROUP_LABELS, ROLE_CATEGORY_ACCESS, ROLE_REHYDRATE, ROLE_VIEW_REDACTED, validate_role
from .guardrails import RateLimiter, denied_categories, denied_groups, detect_injection
from .llm import SYSTEM_PROMPT, BaseLLM, MockLLM, build_user_prompt, verify_contact_answer
from .privacy import Sanitizer, Vault, hard_redaction_spans
from .retrieval import ProximityReranker, Reranker, Retriever, content_terms, tokenize
from .store import ChunkRecord, Registry, make_store, stamp_flags


REDACTION_LABELS = {"VOICE_RECORD": "a voice call record", "CDR": "call-detail-record rows", "EMAIL_HEADER": "an e-mail header",
                    "BANK": "a bank/card number", "SSN": "an SSN", "NRIC": "an NRIC", "DOB": "a date of birth",
                    "MRN": "a medical record number"}
NOT_FOUND = re.compile(r"does not contain|cannot find|can't find|no information|unable to find|"
                       r"not (?:mentioned|stated|specified|provided|available)", re.I)


@dataclass
class Answer:
    role: str
    question: str
    final_answer: str = ""
    sanitized_answer: str = ""
    blocked: bool = False
    block_reason: str = ""
    retrieved: list = field(default_factory=list)     # [{chunk_id, score, ranks, doc, heading}]
    cited: list = field(default_factory=list)
    sent_to_llm: str = ""                             # exact sanitized prompt (what left the machine)
    sanitized_question: str = ""
    pii_counts: dict = field(default_factory=dict)
    rehydrated_types: list = field(default_factory=list)
    model: str = ""
    timings: dict = field(default_factory=dict)
    query_variants: list = field(default_factory=list)
    sources: list = field(default_factory=list)       # [{chunk_id, file, where, clauses, heading, excerpt, cited}]
    model_meta: dict = field(default_factory=dict)    # what the model backend reported (finish reason, reasoning size ...)
    verification: str = "n/a"                         # n/a | verified | corrected | unverified
    warnings: list = field(default_factory=list)
    notes: list = field(default_factory=list)          # neutral information for the user
    redacted_available: list = field(default_factory=list)  # [{chunk_id, labels, matches_question}] (UI shows only to permitted roles)

    def show(self) -> str:
        head = f"[{self.role}] {self.question}\n"
        if self.blocked:
            return head + f"  BLOCKED: {self.block_reason}"
        cites = ", ".join(self.cited or [r["chunk_id"] for r in self.retrieved[:3]])
        return head + f"  -> {self.final_answer}\n  citations: {cites}\n  model: {self.model} | {self.timings.get('total_s', 0):.2f}s"


class Session:
    def __init__(self, session_id: Optional[str] = None, workdir: str | Path = "runs", backend: str = "auto",
                 llm: Optional[BaseLLM] = None, reranker: Optional[Reranker] = None,
                 use_presidio: Union[str, bool] = "auto", rate_limit_per_min: int = 30) -> None:
        self.session_id = session_id or uuid.uuid4().hex[:8]
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.store = make_store(self.session_id, backend)
        self.registry = Registry(self.workdir / f"ppedi_{self.session_id}.db")
        self.audit = AuditLog(self.workdir / f"audit_{self.session_id}.jsonl",
                              self.workdir / f"ppedi_{self.session_id}.db")
        self.vault = Vault()
        self.sanitizer = Sanitizer(use_presidio)
        self.reranker = reranker or ProximityReranker()
        self.retriever = Retriever(self.store, self.reranker)
        self.llm = llm or MockLLM()
        self.limiter = RateLimiter(max_calls=rate_limit_per_min)
        self._doc_alias: dict[str, str] = {}   # real doc id -> neutral label (DOC1, DOC2 ...) used in LLM prompts

    # ------------------------------------------------------------------ Flow A: ingestion
    def ingest_text(self, name: str, text: str, category: str, is_sample: bool = False,
                    actor_role: str = "-", pages: Optional[list] = None, count_blank: bool = False) -> tuple[str, int]:
        text = normalize_text(text)
        doc_id = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(name).stem)
        self.sanitizer.learn(text)
        hard = hard_redaction_spans(text)
        recs = []
        line_idx = build_line_index(pages, count_blank) if pages else None
        hint = (1, 0)
        chunk_list = chunk_by_sections(text) if category == "procurement" else [(c, None) for c in chunk_document(text)]
        for ch, group in chunk_list:
            flags = stamp_flags(category, group)
            loc = locate_chunk(ch.text, line_idx, hint) if line_idx else None
            if loc:
                hint = loc[0]
            rel = [(max(s, ch.start) - ch.start, min(e, ch.end) - ch.start, lbl)
                   for s, e, lbl in hard if s < ch.end and e > ch.start]
            full = [(lbl, text[s:e]) for s, e, lbl in hard if s < ch.end and e > ch.start]
            recs.append(ChunkRecord(chunk_id=f"{doc_id}#chunk-{ch.index}", doc_id=doc_id, doc_title=doc_id,
                                    category=category, index=ch.index, heading=ch.heading, text=ch.text,
                                    flags=dict(flags), hard_spans=rel, hard_full=full,
                                    source_file=Path(name).name,
                                    page_start=0 if (loc is None or count_blank) else loc[0][0],
                                    page_end=0 if (loc is None or count_blank) else loc[1][0],
                                    line_start=loc[0][1] if loc else 0, line_end=loc[1][1] if loc else 0,
                                    clauses=clause_range(ch.text) if not count_blank else "", group=group or ""))
        self.store.add_document(doc_id, doc_id, category, recs, is_sample=is_sample)
        self.store.docs[doc_id]["display_title"] = self._display_title(text, doc_id)
        self.registry.add(doc_id, doc_id, category, len(recs), is_sample)
        self.audit.append("Document uploaded", actor_role,
                          {"doc_id": doc_id, "category": category, "chunks": len(recs), "sample": is_sample,
                           "content_sha256": sha256_hex(text)[:16]})
        return doc_id, len(recs)

    def ingest_file(self, path: str | Path, category: str, is_sample: bool = False, actor_role: str = "-"):
        path = Path(path)
        pages = extract_pages(path, path.name)
        return self.ingest_text(path.name, clean_pages(pages), category, is_sample, actor_role,
                                pages=pages, count_blank=not path.suffix.lower() == ".pdf")

    def ingest_bytes(self, data: bytes, filename: str, category: str, actor_role: str = "-"):
        pages = extract_pages(data, filename)
        is_pdf = filename.lower().endswith(".pdf") or data[:5] == b"%PDF-"
        return self.ingest_text(filename, clean_pages(pages), category, False, actor_role, pages=pages, count_blank=not is_pdf)

    def load_samples(self, folder: str | Path = "data/samples") -> list[tuple[str, int]]:
        manifest = {"Verizon_Dummy_PDPA_Contract.pdf": "contracts", "hr_salary_records.txt": "hr_records",
                    "sales_pipeline_q1.txt": "sales", "staff_handbook.txt": "general"}
        for f in sorted(Path(folder).glob("0[0-9]_*_Confidential_Demo.pdf")):   # vendor contracts with section-level access
            manifest[f.name] = "procurement"
        out = []
        for fname, cat in manifest.items():
            p = Path(folder) / fname
            if p.exists():
                out.append(self.ingest_file(p, cat, is_sample=True))
        return out

    def delete_uploads(self) -> int:
        ids = self.registry.remove_uploads()
        self.store.delete_documents(ids)
        self.vault = Vault()  # fresh encrypted vault
        self.audit.append("Session uploads deleted", "-", {"docs": len(ids)})
        return len(ids)

    def documents(self) -> list[dict]:
        return self.registry.rows()

    # ------------------------------------------------------------------ Flow B: query
    def ask(self, question: str, role: str, doc_ids: Optional[Iterable[str]] = None, top_k: int = 5,
            mode: str = "hybrid_rerank", n_candidates: int = 25) -> Answer:
        validate_role(role)
        t0 = time.perf_counter()
        ans = Answer(role=role, question=question, model=getattr(self.llm, "name", "?"))
        qhash = sha256_hex(question)[:16]

        # 1. guardrails ---------------------------------------------------------------
        if not self.limiter.allow():
            return self._block(ans, "Rate limit exceeded - slow down", "Rate limit", {"q": qhash}, t0)
        inj = detect_injection(question)
        if inj:
            return self._block(ans, f"Access denied for role {role} (prompt-injection pattern detected)",
                               "Prompt injection blocked", {"q": qhash, "pattern": inj[:40]}, t0)
        gden = denied_groups(question, role)
        if gden:
            return self._block(ans, f"Access denied for role {role} (restricted data: {', '.join(GROUP_LABELS[g] for g in sorted(gden))})",
                               "RBAC block", {"q": qhash, "denied_groups": sorted(gden)}, t0)
        denied = denied_categories(question, role)
        if denied:
            return self._block(ans, f"Access denied for role {role} (category: {', '.join(sorted(denied))})",
                               "RBAC block", {"q": qhash, "denied": sorted(denied)}, t0)

        doc_ids = list(doc_ids) if doc_ids else None
        auto = None
        if doc_ids is None:
            auto = self._auto_scope(question, role)
            if auto:
                doc_ids = [auto]
                ans.notes.append(f"Searched only {self.store.docs[auto]['title']} because your question names it. "
                                 "Pick documents under Search scope to change this.")

        # 2-4. local rewrite + RBAC pre-filter + hybrid search + rerank --------------------
        t1 = time.perf_counter()
        cloud = self.reranker.is_cloud
        res = self.retriever.retrieve(
            question, role, doc_ids, top_k=top_k, n_candidates=n_candidates, mode=mode,
            rerank_query=self.sanitizer.sanitize(question, self.vault).text if cloud else None,
            rerank_text_fn=(lambda r: self._sanitize_record(r).text) if cloud else None)
        ans.query_variants = res.variants
        ans.timings["retrieval_s"] = time.perf_counter() - t1
        ans.retrieved = [{"chunk_id": c.record.chunk_id, "score": round(c.score, 4), "ranks": c.ranks,
                          "doc": c.record.doc_id, "heading": c.record.heading,
                          "where": c.record.citation()} for c in res.chunks]
        if not res.chunks:
            ans.final_answer = ans.sanitized_answer = (
                f"No documents accessible to role {role} matched this question. Nothing was sent to the LLM.")
            self.audit.append("AI query executed", role, {"q": qhash, "chunks": 0, "sent_to_llm": False})
            ans.timings["total_s"] = time.perf_counter() - t0
            return ans

        # 5. PII / PDPA protection ----------------------------------------------------------
        t2 = time.perf_counter()
        items, ctx_pairs, counts, san_texts = [], [], {}, []
        for c in res.chunks:
            sr = self._sanitize_record(c.record)
            for k, v in sr.counts.items():
                counts[k] = counts.get(k, 0) + v
            label = self._label(c.record)             # neutral id: file names can contain company / person names
            head = self.sanitizer.sanitize(c.record.heading, self.vault).text if c.record.heading else ""
            items.append((label, head, sr.text))
            ctx_pairs.append((label, sr.text))
            san_texts.append(sr.text)
        qs = self.sanitizer.sanitize(question, self.vault)  # after chunks so known names are masked too
        for k, v in qs.counts.items():
            counts[k] = counts.get(k, 0) + v
        ans.sanitized_question, ans.pii_counts = qs.text, counts
        ans.timings["sanitize_s"] = time.perf_counter() - t2
        if counts:
            self.audit.append("PII detected", role, {"counts": counts, "chunks": len(items)})

        # 6. LLM on sanitized text ONLY ----------------------------------------------------------
        t3 = time.perf_counter()
        legend = {}
        for c in res.chunks:
            alias = self._label(c.record).split("#")[0]
            if alias not in legend:
                title = self.store.docs.get(c.record.doc_id, {}).get("display_title") or "document"
                legend[alias] = self.sanitizer.sanitize(title, self.vault).text
        user_prompt = build_user_prompt(qs.text, items, legend)
        ans.sent_to_llm = user_prompt
        ans.sanitized_answer = self.llm.invoke(SYSTEM_PROMPT, user_prompt, question=qs.text, context=ctx_pairs)
        if not (ans.sanitized_answer or "").strip():   # some models return only hidden reasoning / nothing: retry once
            ans.sanitized_answer = self.llm.invoke(SYSTEM_PROMPT, user_prompt, question=qs.text, context=ctx_pairs)
        if not (ans.sanitized_answer or "").strip():
            ans.sanitized_answer = ("The model returned an empty answer, so nothing can be shown. Please ask again, "
                                    "or pick a different model under Model and retrieval.")
            ans.warnings.append(f"Empty answer from {getattr(self.llm, 'name', 'the model')}. The passages below are the closest "
                                "matches that were found, but the model did not use them.")
        ans.timings["llm_s"] = time.perf_counter() - t3
        ans.model_meta = dict(getattr(self.llm, "last_meta", {}) or {})
        last = getattr(self.llm, "last_model", None)
        ans.model = f"groq:{last}" if last else self.llm.name

        ans.sanitized_answer = ans.sanitized_answer.replace("\u3010", "[").replace("\u3011", "]")  # models sometimes use 【 】

        # 6b. grounding check: is the returned e-mail/phone really next to the person asked about?
        status, repl = verify_contact_answer(qs.text, ctx_pairs, ans.sanitized_answer)
        ans.verification = status
        if status == "corrected":
            ans.warnings.append("The model paired the wrong value with this person; the answer was replaced with the "
                                "value found in the same row/block of the source.")
            ans.sanitized_answer = repl
        elif status == "unverified":
            ans.warnings.append("Could not verify that this value belongs to the person asked about - check the source chunk.")

        ans.redacted_available = self._redacted_available(question, res.chunks, role)
        ans.sanitized_answer = self._unalias(ans.sanitized_answer)   # DOC1#chunk-3 -> real chunk id
        ans.sanitized_answer, fixed = self._fix_citations(ans.sanitized_answer, res.chunks, san_texts)
        if fixed:
            ans.model_meta["citations_corrected"] = fixed
        rnote = self._restricted_note(question, role, doc_ids, ans.sanitized_answer)
        if rnote:
            ans.notes.append(rnote)
        note = self._redaction_note(question, res.chunks, ans.sanitized_answer)
        if note:
            if role in ROLE_VIEW_REDACTED:
                note += " As " + role + " you can open it on screen under 'View redacted source' (never sent to the AI; the view is audit-logged)."
            ans.notes.append(note)

        # 7. role-checked local re-hydration -------------------------------------------------------
        allowed = ROLE_REHYDRATE[role]
        ans.rehydrated_types = sorted(allowed)
        ans.final_answer = self.vault.rehydrate(ans.sanitized_answer, allowed)
        ids = {c.record.chunk_id for c in res.chunks}
        ans.cited = [i for i in dict.fromkeys(re.findall(r"[\w.\-]+#chunk-\d+", ans.sanitized_answer)) if i in ids]
        ans.sources = self._build_sources(res.chunks, san_texts, ans.cited, allowed)
        ans.final_answer = self._humanize_doc_labels(self._humanize_citations(ans.final_answer))

        # 8. audit ---------------------------------------------------------------------------------
        ans.timings["total_s"] = time.perf_counter() - t0
        self.audit.append("AI query executed", role, {
            "q": qhash, "chunks": [c.record.chunk_id for c in res.chunks], "model": ans.model,
            "sent_to_llm": True, "rehydrated_types": sorted(allowed), "latency_s": round(ans.timings["total_s"], 3)})
        return ans

    # ------------------------------------------------------------------ helpers
    def _sanitize_record(self, rec: ChunkRecord):
        return self.sanitizer.sanitize(rec.text, self.vault, hard_spans=rec.hard_spans)

    _BANNER = re.compile(r"(?i)dummy document|synthetic contract|demo only|fictional terms|^\s*page\s+\d+|confidential - sample")
    _SCOPE_COMMON = {"business", "enterprise", "managed", "services", "service", "licensing", "confidential"}

    @classmethod
    def _display_title(cls, text: str, fallback: str) -> str:
        """A readable title taken from the document itself (file names may contain names, so prompts never use them)."""
        for line in text.splitlines()[:14]:
            line = re.sub(r"\s+", " ", line).strip()
            if (8 <= len(line) <= 110 and len(line.split()) >= 3 and not cls._BANNER.search(line)
                    and not re.fullmatch(r"[\W\d_]+", line)):
                return line
        return fallback

    _SCOPE_STOP = {"confidential", "demo", "dummy", "contract", "agreement", "pdpa", "records", "record", "txt", "pdf", "the"}

    def _auto_scope(self, question: str, role: str) -> Optional[str]:
        """If the question names exactly one document (e.g. 'StarHub business broadband'), return that doc id.
        Words that occur in several document names count less (StarHub is in two); a clear winner needs a score >= 1.5."""
        accessible = [d for d in self.store.docs if self.store.allowed_records(role, [d])]
        toks: dict[str, set] = {}
        for d in accessible:
            t = {x for x in re.split(r"[^a-z0-9]+", d.lower()) if x and x not in self._SCOPE_STOP and len(x) >= 3}
            toks[d] = t
        df: dict[str, int] = {}
        for t in toks.values():
            for x in t:
                df[x] = df.get(x, 0) + 1
        q = set(re.findall(r"[a-z0-9]+", question.lower()))
        scores = sorted(((sum(1.0 / df[x] for x in t & q), d) for d, t in toks.items()), reverse=True)
        if scores and scores[0][0] >= 1.5 and (len(scores) == 1 or scores[0][0] > scores[1][0]):
            return scores[0][1]
        # one distinctive word is enough when it is used as a document name: "the broadband contract", "the Verizon agreement"
        if scores and scores[0][0] >= 1.0 and (len(scores) == 1 or scores[0][0] > scores[1][0]):
            for x in toks[scores[0][1]] & q:
                if df[x] == 1 and x not in self._SCOPE_COMMON and re.search(
                        rf"\b{re.escape(x)}\b\s+(?:contract|agreement|service|order|subscription|licen[cs]e|invoice)", question.lower()):
                    return scores[0][1]
        return None

    def _humanize_doc_labels(self, text: str) -> str:
        """The prompt calls documents DOC1, DOC2 ... (file names stay private). Never show those labels to the user."""
        rev = {a: self.store.docs.get(d, {}).get("display_title") or d for d, a in self._doc_alias.items()}
        text = re.sub(r"\s*\((?:DOC\d+(?:\s*[,;&]\s*)?)+\)", "", text)          # "Mobile Agreement (DOC3)" -> "Mobile Agreement"
        return re.sub(r"\bDOC(\d+)\b", lambda m: rev.get(f"DOC{m.group(1)}", m.group(0)), text)

    def _humanize_citations(self, text: str) -> str:
        """[Verizon_Dummy_PDPA_Contract#chunk-3] -> [Verizon_Dummy_PDPA_Contract.pdf, p. 1, lines 38-52, clauses 3.3-3.6]"""
        def repl(m):
            rec = self.store.records.get(m.group(0))
            return rec.citation() if rec else m.group(0)
        return re.sub(r"[\w.\-]+#chunk-\d+", repl, text)

    def _build_sources(self, chunks, san_texts, cited, allowed) -> list:
        """Where each answer comes from: file, page, lines, clauses and a short excerpt. The excerpt comes from the
        SANITIZED text and is re-hydrated with the same role rules as the answer, so it never shows more than the answer may."""
        out = []
        for c, san in zip(chunks, san_texts):
            rec = c.record
            excerpt = re.sub(r"\s+", " ", self.vault.rehydrate(san, allowed)).strip()
            head = self.vault.rehydrate(self.sanitizer.sanitize(rec.heading, self.vault).text, allowed) if rec.heading else ""
            out.append({"chunk_id": rec.chunk_id, "file": rec.source_file or rec.doc_id, "where": rec.location(),
                        "citation": rec.citation(), "heading": head, "excerpt": excerpt[:420] + ("..." if len(excerpt) > 420 else ""),
                        "cited": rec.chunk_id in cited})
        return sorted(out, key=lambda r: (not r["cited"], 0))   # cited sources first, retrieval order kept

    def _label(self, rec: ChunkRecord) -> str:
        alias = self._doc_alias.setdefault(rec.doc_id, f"DOC{len(self._doc_alias) + 1}")
        return f"{alias}#chunk-{rec.index}"

    def _unalias(self, text: str) -> str:
        rev = {a: d for d, a in self._doc_alias.items()}
        return re.sub(r"\b(DOC\d+)#chunk-(\d+)\b", lambda m: f"{rev.get(m.group(1), m.group(1))}#chunk-{m.group(2)}", text)

    @staticmethod
    def _redacted_available(question: str, chunks, role: str = "Admin") -> list:
        terms = set(content_terms(question))
        need = max(1, math.ceil(len(terms) / 2)) if terms else 1
        out = []
        for c in chunks:
            if not c.record.hard_spans:
                continue
            permitted = ROLE_VIEW_REDACTED.get(role, set())
            labels = sorted({lbl for _, _, lbl in c.record.hard_spans if permitted is None or lbl in permitted})
            if not labels:
                continue
            match = bool(terms) and any(len(terms & set(tokenize(c.record.text[a:b]))) >= need
                                        for a, b, _ in c.record.hard_spans)
            out.append({"chunk_id": c.record.chunk_id, "labels": labels, "matches_question": match})
        return sorted(out, key=lambda r: not r["matches_question"])

    def can_view_redacted(self, role: str) -> bool:
        return role in ROLE_VIEW_REDACTED

    def view_redacted(self, chunk_id: str, role: str) -> list[dict]:
        """Return the RAW hard-redacted blocks of one chunk for on-screen display to permitted roles only.
        Never passes through the LLM. The audit log records who viewed what (labels only, no content)."""
        validate_role(role)
        rec = self.store.records.get(chunk_id)
        blocks = []
        if role in ROLE_VIEW_REDACTED and rec is not None and rec.allowed(role):
            labels = ROLE_VIEW_REDACTED[role]   # None = every label
            blocks = [{"label": lbl, "text": txt} for lbl, txt in rec.hard_full if labels is None or lbl in labels]
        if not blocks:
            self.audit.append("RBAC block", role, {"action": "view_redacted", "chunk_id": chunk_id, "sent_to_llm": False})
            raise PermissionError(f"Access denied for role {role}: viewing redacted source is not permitted")
        self.audit.append("Redacted source viewed", role, {
            "chunk_id": chunk_id, "labels": sorted({b["label"] for b in blocks}), "blocks": len(blocks), "sent_to_llm": False})
        return blocks

    @staticmethod
    def _fix_citations(answer: str, chunks, san_texts) -> tuple[str, int]:
        """Models sometimes cite the neighbouring chunk. If the figures in a sentence are not in the chunk it cites but are in
        another retrieved chunk, re-point the citation to that chunk."""
        norm = lambda t: re.sub(r"[\s,]+", "", t.lower())
        texts = {c.record.chunk_id: norm(t) for c, t in zip(chunks, san_texts)}
        out, last, fixed = [], 0, 0
        for m in re.finditer(r"[\w.\-]+#chunk-\d+", answer):
            cid = m.group(0)
            start = max(answer.rfind("\n", 0, m.start()), answer.rfind(". ", 0, m.start()) + 1, 0)
            sentence = answer[start:m.start()]
            anchors = [norm(x) for x in re.findall(r"\d[\d,]*(?:\.\d+)?|\[[A-Z]+_\d+\]", sentence)]
            anchors = [a for a in anchors if len(a) >= 3 or a.startswith("[")]
            if cid in texts and anchors and not all(a in texts[cid] for a in anchors):
                better = [c for c, t in texts.items() if all(a in t for a in anchors)]
                if better:
                    cid, fixed = better[0], fixed + 1
            out.append(answer[last:m.start()] + cid)
            last = m.end()
        out.append(answer[last:])
        return "".join(out), fixed

    def _restricted_note(self, question: str, role: str, doc_ids, answer: str):
        """'Not found' can really mean 'you may not read that section'. If the best match for the question sits in a
        restricted section of a document this role can partly read, say so (group only, never the content)."""
        if not NOT_FOUND.search(answer):
            return None
        docs = set(doc_ids) if doc_ids else set(self.store.docs)
        name_tokens = {t for d in docs for t in re.split(r"[^a-z0-9]+", d.lower()) if t}   # words that only identify the file
        terms = set(content_terms(question)) - name_tokens
        if not terms:
            return None
        need = max(2, math.ceil(len(terms) / 2))
        readable = {r.doc_id for r in self.store.records.values() if r.doc_id in docs and r.allowed(role)}
        best: dict = {}
        for r in self.store.records.values():
            if r.doc_id in readable and r.group and not r.allowed(role):
                hit = len(terms & set(tokenize(r.text)))
                if hit >= need:
                    best.setdefault(r.group, set()).add(r.doc_id)
        if not best:
            return None
        where = "; ".join(f"{GROUP_LABELS.get(g, g)} ({', '.join(sorted(d))})" for g, d in sorted(best.items()))
        return (f"This information looks like it is in a restricted section reserved for {where}. "
                f"Your role ({role}) cannot read it, so it was not searched or sent to the AI.")

    @staticmethod
    def _redaction_note(question: str, chunks, answer: str):
        """If the answer is 'not found' but the best evidence sits inside hard-redacted content, say so
        (type and chunk only - never the content). Runs locally on the raw text."""
        if not NOT_FOUND.search(answer):
            return None
        terms = set(content_terms(question))
        if not terms:
            return None
        need = max(1, math.ceil(len(terms) / 2))
        hits: dict[str, set] = {}
        for c in chunks:
            for a, b, label in c.record.hard_spans:
                if len(terms & set(tokenize(c.record.text[a:b]))) >= need:
                    hits.setdefault(label, set()).add(c.record.chunk_id)
        if not hits:
            return None
        where = "; ".join(f"{REDACTION_LABELS.get(l, l.lower())} in {', '.join(sorted(ids))}" for l, ids in hits.items())
        return ("The closest match for this question is inside content that is hard-redacted for privacy "
                f"({where}). Hard-redacted content is never sent to the AI or restored in answers, "
                "so it cannot be used here.")

    def _block(self, ans: Answer, reason: str, event: str, detail: dict, t0: float) -> Answer:
        ans.blocked, ans.block_reason = True, reason
        ans.final_answer = ans.sanitized_answer = reason
        ans.timings["total_s"] = time.perf_counter() - t0
        self.audit.append(event, ans.role, dict(detail, sent_to_llm=False))
        return ans

    def verify_audit(self):
        ok, msg = self.audit.verify()
        self.audit.append("Integrity check", "-", {"ok": ok})
        return ok, msg
