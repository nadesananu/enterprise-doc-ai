"""Step 6: LLM inference on SANITIZED text only. Providers: mock (offline), groq, ollama."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Optional

from .config import DEFAULT_GROQ_MODELS, DEFAULT_OLLAMA_MODEL, get_secret
from .retrieval import content_terms

SYSTEM_PROMPT = """You are a careful enterprise document assistant.
Rules:
1. Answer ONLY from the CONTEXT chunks. Never use outside knowledge.
2. Tokens like [PERSON_1], [EMAIL_1], [PHONE_2], [IP_1], [ORG_1] are privacy placeholders. Copy them
   verbatim; never guess or invent the real value behind them. The QUESTION uses the same placeholders as the
   CONTEXT: if the question says [ORG_2], it means the same company as [ORG_2] in the context.
3. Tokens like [REDACTED_CDR] mean the content was removed for privacy; say so if relevant.
4. Cite every claim with the chunk id in square brackets, e.g. [DOC1#chunk-3].
5. Tables arrive one cell per line: a person's values are the lines directly after their name until the next
   person. Only pair a value with a person when they are in the same row/block; if the layout is ambiguous, say so
   instead of guessing.
6. If the exact answer is missing but the CONTEXT has a closely related fact (for example a notice contact when
   asked for a billing contact), you may mention it, clearly labelled as related and not as the answer.
7. Every passage belongs to a document (DOC1, DOC2 ...; see the DOCUMENTS list). If the question names or describes one
   document (for example "the broadband contract"), answer ONLY from that document. If the question does not say which
   document and several documents contain the same kind of fact, list the answer for each document, naming it.
8. Name documents by their title, never by the labels DOC1, DOC2 ... (those labels may appear only inside [DOC1#chunk-3] citations).
9. Give the direct answer first, then add the one or two conditions from the same passage that change it
   (for example a notice period, an exclusion, or 'excluding GST').
10. If the CONTEXT does not answer the question, say: "The retrieved context does not contain this
   information (the context may be incomplete)". Do NOT claim the document itself lacks it."""


def build_user_prompt(question: str, items: list[tuple[str, str, str]], docs: dict | None = None) -> str:
    """items = (chunk_id, heading, sanitized_text); docs = {DOC1: 'Business Fibre Broadband Service Agreement', ...}"""
    ctx = "\n\n".join(f"[{cid}] ({head or 'no heading'})\n{txt}" for cid, head, txt in items)
    legend = ""
    if docs:
        legend = "DOCUMENTS (what each DOC label is):\n" + "\n".join(f"{k} = {v}" for k, v in docs.items()) + "\n\n"
    return f"{legend}CONTEXT:\n{ctx}\n\nQUESTION: {question}\n\nANSWER (with [chunk-id] citations):"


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


def wire_log(provider: str, model: str, system: str, user: str) -> None:
    """Optional audit trail of EXACTLY what is handed to a cloud model. Enable with PPEDI_WIRE_LOG=1 (or a file path)."""
    target = os.environ.get("PPEDI_WIRE_LOG")
    if not target:
        return
    path = "results/wire_log.jsonl" if target.lower() in ("1", "true", "yes") else target
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": round(time.time(), 3), "provider": provider, "model": model, "system": system, "user": user}) + "\n")


class GroqLLM(BaseLLM):
    """Groq via langchain-groq. gpt-oss models are 'reasoning' models: they can spend the whole reply on hidden
    reasoning and return EMPTY text. We ask for low reasoning effort (env GROQ_REASONING_EFFORT) and, if a model still
    returns nothing, fall through to the next model in the list."""

    def __init__(self, models: Optional[list[str]] = None, api_key: Optional[str] = None, temperature: float = 0.0,
                 reasoning_effort: Optional[str] = None):
        try:
            from langchain_groq import ChatGroq
        except ImportError as exc:
            raise RuntimeError("The package 'langchain-groq' is not installed. Run:  pip install langchain-groq  "
                               "(Streamlit Cloud: add 'langchain-groq' to requirements.txt and reboot).") from exc

        key = api_key or get_secret("GROQ_API_KEY", ask=False)
        if not key:
            raise RuntimeError("GROQ_API_KEY is not set. Local: run  $env:GROQ_API_KEY = \"gsk_...\"  in the SAME PowerShell window before "
                               "starting the app. Streamlit Cloud: add GROQ_API_KEY under Settings > Secrets, then reboot. "
                               "Colab: key icon > Secrets.")
        self.models = models or list(DEFAULT_GROQ_MODELS)
        self.name = "groq:" + self.models[0]
        self.reasoning_effort = reasoning_effort or os.environ.get("GROQ_REASONING_EFFORT") or "low"
        self._clients = {}
        for m in self.models:
            kw = dict(model=m, temperature=temperature, api_key=key)
            self._clients[m] = self._make_client(ChatGroq, kw, self.reasoning_effort if "gpt-oss" in m else None)
        self.last_model: Optional[str] = None
        self.last_meta: dict = {}

    @staticmethod
    def _make_client(ChatGroq, kw: dict, effort):
        """Newer langchain-groq wants `reasoning_effort` as its own argument, older ones only accept it inside
        model_kwargs. Try both, and fall back to no reasoning setting rather than failing to start."""
        if effort:
            for extra in ({"reasoning_effort": effort}, {"model_kwargs": {"reasoning_effort": effort}}):
                try:
                    return ChatGroq(**kw, **extra)
                except Exception:
                    continue
        return ChatGroq(**kw)

    def invoke(self, system, user, **meta):
        last_exc, saw_empty = None, False
        for m in self.models:  # automatic fallback (rate limit / model error / empty reply)
            try:
                wire_log("groq", m, system, user)
                out = self._clients[m].invoke([("system", system), ("human", user)])
                text = out.content if isinstance(out.content, str) else str(out.content)
                self.last_meta = {"model": m, "finish_reason": (getattr(out, "response_metadata", None) or {}).get("finish_reason"),
                                  "answer_chars": len(text.strip()),
                                  "reasoning_chars": len((getattr(out, "additional_kwargs", None) or {}).get("reasoning_content") or "")}
                if not text.strip():
                    saw_empty = True
                    continue
                self.last_model = m
                return text
            except Exception as exc:
                last_exc = exc
                time.sleep(0.5)
        if saw_empty and last_exc is None:
            return ""
        raise RuntimeError(f"All Groq models failed: {last_exc}")


class OllamaLLM(BaseLLM):
    """Talks to an Ollama server over its HTTP API (no extra Python package needed).

    base_url  : http://localhost:11434 locally, or a remote/tunnelled server (env OLLAMA_BASE_URL).
    num_ctx   : context window. Ollama's default (2-4k tokens) silently truncates a RAG prompt, so we ask for 8192.
    keep_alive: how long the model stays in memory after an answer. Ollama's default is 5 minutes, so a big model
                would be re-loaded (slow!) for almost every question; we ask for 30 minutes (env OLLAMA_KEEP_ALIVE).
    think     : default False = switch off the step-by-step "thinking" of reasoning models (several times faster for
                document questions). True = let the model think (env OLLAMA_THINK=true). If a model has no such
                switch the server answers HTTP 400 and we retry without the flag.
    """

    def __init__(self, model: Optional[str] = None, base_url: Optional[str] = None, timeout: Optional[int] = None,
                 num_ctx: Optional[int] = None, keep_alive: Optional[str] = None, think: Optional[bool] = None):
        self.base_url = (base_url or os.environ.get("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/")
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("Ollama URL must start with http:// or https://")
        self.model = model or os.environ.get("OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL
        self.timeout = int(timeout or os.environ.get("OLLAMA_TIMEOUT") or 900)
        self.num_ctx = int(num_ctx or os.environ.get("OLLAMA_NUM_CTX") or 8192)
        self.keep_alive = keep_alive or os.environ.get("OLLAMA_KEEP_ALIVE") or "30m"
        env_think = (os.environ.get("OLLAMA_THINK") or "").strip().lower()
        self.think = think if think is not None else {"false": False, "0": False, "true": True, "1": True}.get(env_think, False)
        self.name = "ollama:" + self.model
        self.last_meta: dict = {}

    def _post(self, payload: dict) -> dict:
        req = urllib.request.Request(f"{self.base_url}/api/chat", data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.load(resp)

    def invoke(self, system, user, **meta):
        payload = {"model": self.model, "stream": False, "keep_alive": self.keep_alive,
                   "options": {"temperature": 0, "num_ctx": self.num_ctx},
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if self.think is not None:
            payload["think"] = self.think
        try:
            try:
                data = self._post(payload)
            except urllib.error.HTTPError as exc:
                detail = exc.read()[:300].decode("utf-8", "replace")
                if exc.code == 400 and "think" in payload and "think" in detail.lower():
                    payload.pop("think")  # this model has no thinking switch: retry plainly
                    data = self._post(payload)
                else:
                    hint = f" (is the model pulled?  ollama pull {self.model})" if exc.code == 404 else ""
                    raise RuntimeError(f"Ollama returned HTTP {exc.code}{hint}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Cannot reach Ollama at {self.base_url}: {getattr(exc, 'reason', exc)}") from exc
        except TimeoutError as exc:
            raise RuntimeError(f"Ollama did not answer within {self.timeout}s - use a smaller model or turn thinking off") from exc
        content = data.get("message", {}).get("content", "")
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.S).strip()
        self.last_meta = {"model": self.model, "done_reason": data.get("done_reason"), "answer_chars": len(content),
                          "thinking_chars": len(data.get("message", {}).get("thinking") or ""), "think_flag": payload.get("think")}
        if not content and "think" in payload:   # empty reply: try once with the thinking switch flipped
            payload["think"] = not payload["think"]
            try:
                data = self._post(payload)
                content = re.sub(r"<think>.*?</think>", "", data.get("message", {}).get("content", ""), flags=re.S).strip()
                self.last_meta["retried_with_think"] = payload["think"]
                self.last_meta["answer_chars"] = len(content)
            except Exception:
                pass
        return content


def ollama_models(base_url: Optional[str] = None, timeout: float = 3.0) -> tuple[list[str], str]:
    """(installed model names, error message). Error is '' on success."""
    base = (base_url or os.environ.get("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/")
    try:
        with urllib.request.urlopen(f"{base}/api/tags", timeout=timeout) as resp:
            data = json.load(resp)
        return sorted(m["name"] for m in data.get("models", [])), ""
    except Exception as exc:  # unreachable, not Ollama, bad URL ...
        reason = getattr(exc, "reason", exc)
        return [], f"Cannot reach Ollama at {base}: {reason}"


def make_llm(provider: str = "mock", **kw) -> BaseLLM:
    provider = (provider or "mock").lower()
    if provider == "mock":
        return MockLLM()
    if provider == "groq":
        return GroqLLM(**kw)
    if provider == "ollama":
        return OllamaLLM(**kw)
    raise ValueError("provider must be mock | groq | ollama")
