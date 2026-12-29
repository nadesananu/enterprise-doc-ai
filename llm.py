"""Step 6: LLM inference on SANITIZED text only. Providers: mock (offline), groq, ollama."""
from __future__ import annotations

import re
import time
from typing import Optional

from .config import DEFAULT_GROQ_MODELS, DEFAULT_OLLAMA_MODEL, get_secret
from .retrieval import content_terms

SYSTEM_PROMPT = """You are a careful enterprise document assistant.
Rules:
1. Answer ONLY from the CONTEXT chunks. Never use outside knowledge.
2. Tokens like [PERSON_1], [EMAIL_1], [PHONE_2], [IP_1], [ORG_1] are privacy placeholders. Copy them
   verbatim; never guess or invent the real value behind them.
3. Tokens like [REDACTED_CDR] mean the content was removed for privacy; say so if relevant.
4. Cite every claim with the chunk id in square brackets, e.g. [Doc_Title#chunk-3].
5. Tables arrive one cell per line: a person's values are the lines directly after their name until the next
   person. Only pair a value with a person when they are in the same row/block; if the layout is ambiguous, say so
   instead of guessing.
6. If the exact answer is missing but the CONTEXT has a closely related fact (for example a notice contact when
   asked for a billing contact), you may mention it, clearly labelled as related and not as the answer.
7. If the CONTEXT does not answer the question, say: "The retrieved context does not contain this
   information (the context may be incomplete)". Do NOT claim the document itself lacks it."""


def build_user_prompt(question: str, items: list[tuple[str, str, str]]) -> str:
    """items = (chunk_id, heading, sanitized_text)"""
    ctx = "\n\n".join(f"[{cid}] ({head or 'no heading'})\n{txt}" for cid, head, txt in items)
    return f"CONTEXT:\n{ctx}\n\nQUESTION: {question}\n\nANSWER (with [chunk-id] citations):"


WANT = (("EMAIL", re.compile(r"e-?mail", re.I), "email address"),
        ("PHONE", re.compile(r"phone|mobile|contact number|telephone|call (?:him|her)", re.I), "phone number"))


def contact_intent(question: str):
    return next(((t, label) for t, rx, label in WANT if rx.search(question)), None)


def adjacent_values(question: str, context, typ: str) -> list[tuple[str, str]]:
    """(placeholder, chunk_id) pairs of type `typ` that sit in the same row/block as the person asked about."""
    people = re.findall(r"\[PERSON_\d+\]", question)
    found: list[tuple[str, str]] = []
    for cid, text in (context or []):
        lines = [ln.strip() for ln in text.splitlines()]
        for i, ln in enumerate(lines):
            if not any(p in ln for p in people):
                continue
            window = [ln]
            for w in lines[i + 1: i + 6]:  # stop at the next, different person (next table row / block)
                if set(re.findall(r"\[PERSON_\d+\]", w)) - set(people):
                    break
                window.append(w)
            for ph in re.findall(rf"\[{typ}_\d+\]", " ".join(window)):
                if (ph, cid) not in found:
                    found.append((ph, cid))
                    break
    return found


def direct_sentence(question: str, found: list[tuple[str, str]], label: str) -> str:
    who = " / ".join(dict.fromkeys(re.findall(r"\[PERSON_\d+\]", question)))
    return " ".join(f"The {label} for {who} is {ph} [{cid}]." for ph, cid in found[:2])


def verify_contact_answer(question: str, context, answer: str):
    """Guard against LLM mis-pairing (e.g. giving another person's e-mail).
    Returns (status, replacement_or_None); status in n/a | verified | corrected | unverified."""
    intent = contact_intent(question)
    if not intent or not re.search(r"\[PERSON_\d+\]", question):
        return "n/a", None
    typ, label = intent
    found = adjacent_values(question, context, typ)
    given = set(re.findall(rf"\[{typ}_\d+\]", answer))
    if not found:
        return ("unverified", None) if given else ("n/a", None)
    allowed = {ph for ph, _ in found}
    if given and given <= allowed:
        return "verified", None
    return "corrected", direct_sentence(question, found, label)


class BaseLLM:
    name = "base"

    def invoke(self, system: str, user: str, **meta) -> str:
        raise NotImplementedError


class MockLLM(BaseLLM):
    """Offline extractive 'LLM' for testing the pipeline without any API key."""
    name = "mock-extractive"

    def invoke(self, system, user, question="", context=None, **meta):
        intent = contact_intent(question)
        if intent and re.search(r"\[PERSON_\d+\]", question):
            found = adjacent_values(question, context, intent[0])
            if found:
                return direct_sentence(question, found, intent[1])
        q_terms = set(content_terms(re.sub(r"\[[A-Z_]+\d*\]", " ", question)))
        q_ph = set(re.findall(r"\[[A-Z]+_\d+\]", question))
        best = []
        for cid, text in (context or []):
            lines = [ln.strip() for ln in text.splitlines()]
            for idx, line in enumerate(lines):
                if len(line) < 6:
                    continue
                score = len(q_terms & set(content_terms(re.sub(r"\[[A-Z_]+\d*\]", " ", line))))
                hit_ph = q_ph & set(re.findall(r"\[[A-Z]+_\d+\]", line))
                score += 3 * len(hit_ph)
                if score > 0:
                    # table cells are one-per-line in PDFs: when the line names the asked entity,
                    # include the next two lines (e.g. its e-mail / phone cells)
                    window = lines[idx: idx + 3] if hit_ph else [line]
                    best.append((score, cid, " | ".join(w for w in window if w)))
        best.sort(key=lambda x: -x[0])
        if not best:
            return ("The retrieved context does not contain this information "
                    "(the context may be incomplete or redacted).")
        lines = [f"- {ln} [{cid}]" for _, cid, ln in best[:3]]
        return "From the retrieved context:\n" + "\n".join(lines)


class GroqLLM(BaseLLM):
    def __init__(self, models: Optional[list[str]] = None, api_key: Optional[str] = None, temperature: float = 0.0):
        from langchain_groq import ChatGroq

        key = api_key or get_secret("GROQ_API_KEY")
        if not key:
            raise RuntimeError("GROQ_API_KEY not set (Colab: add it under the key icon > Secrets)")
        self.models = models or list(DEFAULT_GROQ_MODELS)
        self.name = "groq:" + self.models[0]
        self._clients = {m: ChatGroq(model=m, temperature=temperature, api_key=key) for m in self.models}
        self.last_model: Optional[str] = None

    def invoke(self, system, user, **meta):
        last_exc = None
        for m in self.models:  # automatic fallback (rate limit / model error)
            try:
                out = self._clients[m].invoke([("system", system), ("human", user)])
                self.last_model = m
                return out.content if isinstance(out.content, str) else str(out.content)
            except Exception as exc:
                last_exc = exc
                time.sleep(0.5)
        raise RuntimeError(f"All Groq models failed: {last_exc}")


class OllamaLLM(BaseLLM):
    def __init__(self, model: str = DEFAULT_OLLAMA_MODEL, base_url: str = "http://localhost:11434"):
        from langchain_ollama import ChatOllama

        self.name = "ollama:" + model
        self._c = ChatOllama(model=model, base_url=base_url, temperature=0)

    def invoke(self, system, user, **meta):
        return self._c.invoke([("system", system), ("human", user)]).content


def make_llm(provider: str = "mock", **kw) -> BaseLLM:
    provider = (provider or "mock").lower()
    if provider == "mock":
        return MockLLM()
    if provider == "groq":
        return GroqLLM(**kw)
    if provider == "ollama":
        return OllamaLLM(**kw)
    raise ValueError("provider must be mock | groq | ollama")
