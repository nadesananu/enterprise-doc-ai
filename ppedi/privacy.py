"""Step 5 & 7: PII/PDPA protection, AES-256-GCM RAM vault, role-checked re-hydration.

Two layers:
  * HARD redaction  -> irreversible tokens ([REDACTED_CDR], [REDACTED_BANK], ...). Never restored.
  * PSEUDONYMS      -> reversible tokens ([PERSON_1], [EMAIL_1], ...) mapped in an encrypted vault.

Presidio (+spaCy) is used for PERSON detection when installed; everything else is regex so the
module also works (and is unit-testable) without heavy dependencies.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Optional

from .config import ALL_PII_TYPES

# --------------------------------------------------------------------------------------
# HARD REDACTION (irreversible)
# --------------------------------------------------------------------------------------
_PHONE_CHARS = r"\+?[\d() -]{7,22}?"
HARD_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("VOICE_RECORD", re.compile(
        r"Call ID\s+VCR-[\w-]+.*?(?=\n\s*Part [A-Z]\s*-|\n\s*SCHEDULE\s+\d|\Z)", re.S)),
    ("EMAIL_HEADER", re.compile(
        r"Received:\s*from\s.*?X-Originating-IP:\s*\[[^\]]*\]", re.S | re.I)),
    ("CDR", re.compile(
        rf"\b\d{{4}}-\d{{2}}-\d{{2}}[ T]\d{{2}}:\d{{2}}:\d{{2}}\s+{_PHONE_CHARS}\s+{_PHONE_CHARS}"
        r"\s+\d{1,2}:\d{2}:\d{2}\s+(?:\d{1,3}\.){3}\d{1,3}")),
    ("BANK", re.compile(
        r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b"                                   # IBAN
        r"|\b(?:\d{4}[ -]?){3}\d{1,4}\b"                                      # card-like
        r"|\b\d{3}-\d{5,6}-\d{1,3}\b"                                         # SG bank a/c style
        r"|(?i:account\s*(?:number|no\.?|#)\s*[:\-]?\s*)\d[\d -]{5,}\d")),
    ("BANK", re.compile(r"(?i)\bSWIFT(?:\s*/\s*BIC)?\s+[A-Z0-9]{8,11}\b")),
    ("UEN", re.compile(r"\b\d{8,9}[A-Z]\b")),
    ("PASSPORT", re.compile(r"(?i)\bpassport[^\n:]{0,25}:\s*[A-Z0-9][A-Z0-9-]{5,}")),
    ("SECRET", re.compile(r"(?i)\b(?:credential|secret|api key|token)\s+reference\s+[A-Z0-9][A-Z0-9-]{5,}")),
    ("EMPLOYEE_ID", re.compile(r"\bEMP-[A-Z0-9]+(?:-[A-Z0-9]+)*\b|\bHR-DEMO-\d+\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("NRIC", re.compile(r"\b[STFGM]\d{7}[A-Z]\b")),
    ("DOB", re.compile(r"(?i)\b(?:DOB|date of birth|born on)\s*[:\-]?\s*[^\n,;]{6,25}")),
    ("MRN", re.compile(r"(?i)\bMRN\s*[:#]?\s*[A-Z0-9-]{5,}\b")),
]


def hard_redaction_spans(text: str) -> list[tuple[int, int, str]]:
    """Non-overlapping (start, end, label) spans to hard-redact in `text`."""
    spans: list[tuple[int, int, str]] = []
    for label, rx in HARD_PATTERNS:
        for m in rx.finditer(text):
            spans.append((m.start(), m.end(), label))
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    kept: list[tuple[int, int, str]] = []
    for s in spans:
        if kept and s[0] < kept[-1][1]:
            continue
        kept.append(s)
    return kept


def apply_spans(text: str, spans: list[tuple[int, int, str]], fmt: str = "[REDACTED_{}]") -> str:
    for s, e, label in sorted(spans, key=lambda x: -x[0]):
        text = text[:s] + fmt.format(label) + text[e:]
    return text


# --------------------------------------------------------------------------------------
# ENTITY DETECTION (reversible pseudonyms)
# --------------------------------------------------------------------------------------
_PERSON_WORD = r"[A-Z][A-Za-z'\-]+"
ENTITY_PATTERNS: list[tuple[str, re.Pattern, int]] = [
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"), 0),
    ("IP", re.compile(
        r"\b(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}\b"
        r"|\b(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}\b"
        r"|\b(?:[0-9A-Fa-f]{1,4}:){1,6}:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){0,5}\b"), 0),
    # numbers may be split by a line break in PDF text ("+1\n(555) 010-0177", "+65 6555\n0177")
    ("PHONE", re.compile(
        r"\+\d{1,3}(?:[ \t-]|\s*\n\s*)?(?:\(\d{2,4}\)|\d{2,4})(?:[ \t-]|\s*\n\s*)?\d{3,4}(?:[ \t-]\d{3,4})?"
        r"|(?<![\w.+])[689]\d{3}[ -]?\d{4}(?!\w)"), 0),
    ("ORG", re.compile(
        r"\b[A-Z][A-Za-z&.\-]*(?:[ \t]+[A-Z][A-Za-z&.\-]*){0,4}(?:[ \t]+\([A-Za-z ]+\))?[ \t]+"
        r"(?:Pte\.?[ \t]+Ltd\.?|Sdn\.?[ \t]+Bhd\.?|Ltd\.?|Inc\.?|LLC|LLP|Corp(?:oration)?\.?|Limited|PTE\.?[ \t]+LTD\.?)"), 0),
    ("PERSON", re.compile(
        rf"\b(?:Mr|Ms|Mrs|Miss|Dr|Prof)\.?[ \t]+({_PERSON_WORD}(?:(?:[ \t]+|[ \t]*\n[ \t]*){_PERSON_WORD}){{0,3}})"), 1),
    ("PERSON", re.compile(
        rf"(?m)^[ \t]*(?:Name|Agent|Caller|Attn)[ \t]*:[ \t]*({_PERSON_WORD}(?:[ \t]+{_PERSON_WORD}){{1,3}})"), 1),
]
_PRIORITY = {"EMAIL": 0, "IP": 1, "PHONE": 2, "ORG": 3, "PERSON": 4}
_NAME_STOP = {"verizon", "customer", "services", "agreement", "schedule", "singapore", "personal",
              "data", "email", "phone", "call", "detail", "records", "name", "part"}


_ROLE_WORDS = {"manager", "lead", "officer", "services", "infrastructure", "network", "software", "communications", "asset",
               "management", "regional", "desktop", "unified", "procurement", "finance", "technical", "director", "custodian",
               "approver", "owner", "contact", "customer", "supplier", "business", "enterprise"}
_NAME_AFTER_ROLE = re.compile(
    r"\b(?:employee|owner|approver|custodian|manager|contact)\b\s*[:\-]?\s+([A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+){1,2})\b")


def harvest_names(text: str) -> set[str]:
    """Names that spaCy-small often misses: titled names, 'Name:' labels, names next to e-mails."""
    names: set[str] = set()
    for typ, rx, grp in ENTITY_PATTERNS:
        if typ == "PERSON":
            for m in rx.finditer(text):
                cand = re.sub(r"\s+", " ", m.group(grp)).strip()
                if len(cand.split()) >= 2 and cand.split()[0].lower() not in _NAME_STOP:
                    names.add(cand)
    for m in _NAME_AFTER_ROLE.finditer(text):
        cand = re.sub(r"\s+", " ", m.group(1))
        if not any(w.lower() in _ROLE_WORDS for w in cand.split()):
            names.add(cand)
    for em in re.finditer(r"[A-Za-z0-9._%+-]+@", text):
        local = em.group(0)[:-1]
        parts = [re.sub(r"\d+", "", p) for p in re.split(r"[._\-]", local)]
        parts = [p for p in parts if len(p) > 1 and p.isalpha()]
        if len(parts) >= 2:
            rx = re.compile(rf"\b{re.escape(parts[0])}[ \t]+{re.escape(parts[1])}(?:[ \t]+[A-Z][a-z]+){{0,3}}\b", re.I)
            for m in rx.finditer(text):
                if m.group(0)[0].isupper():
                    names.add(re.sub(r"\s+", " ", m.group(0)))
                    break
    return names


def _name_surfaces(name: str) -> set[str]:
    toks = name.split()
    out = {name}
    if len(toks) >= 3:
        out.add(" ".join(toks[:2]))
        out.add(f"{toks[0]} {toks[-1]}")
    return out


_ORG_SUFFIX = re.compile(r"[\s,]*\b(?:Pte\.?\s*Ltd\.?|Sdn\.?\s*Bhd\.?|Ltd\.?|Inc\.?|LLC|LLP|Corp(?:oration)?\.?|Limited)\s*$", re.I)
_ORG_GENERIC = {"the", "sample", "example", "placeholder", "global", "national", "international", "first", "new", "group",
                "company", "services", "business", "customer", "data"}


def org_aliases(name: str) -> set[str]:
    """'MERIDIAN LOGISTICS PTE. LTD.' -> {'MERIDIAN LOGISTICS', 'MERIDIAN'}: how people refer to the company in text/questions."""
    core = re.sub(r"\([^)]*\)", " ", name)
    prev = None
    while prev != core:
        prev = core
        core = _ORG_SUFFIX.sub("", core).strip()
    core = re.sub(r"\s+", " ", core).strip()
    out = {core} if core else set()
    first = core.split(" ")[0] if core else ""
    if len(first) >= 5 and first.lower() not in _ORG_GENERIC and first != core:
        out.add(first)
    return out - {name}


def harvest_orgs(text: str) -> set[str]:
    rx = next(r for t, r, _ in ENTITY_PATTERNS if t == "ORG")
    return {re.sub(r"\s+", " ", m.group(0)).strip() for m in rx.finditer(text)}


# --------------------------------------------------------------------------------------
# VAULT (AES-256-GCM, session scoped, RAM only)
# --------------------------------------------------------------------------------------
class Vault:
    """Maps placeholder tokens to real values. Values & aliases are AES-256-GCM encrypted in RAM;
    the lookup index uses HMAC-SHA256 so no plaintext PII sits in dictionary keys."""

    def __init__(self) -> None:
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError as exc:
            raise ImportError("The 'cryptography' package is required for the encrypted vault. "
                              "Add 'cryptography>=42' to requirements.txt and reboot the app.") from exc

        self._aes = AESGCM(AESGCM.generate_key(bit_length=256))
        self._hkey = os.urandom(32)
        self._items: dict[str, dict] = {}
        self._index: dict[str, str] = {}
        self._counters: Counter = Counter()

    # -- crypto helpers
    def _enc(self, s: str) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._aes.encrypt(nonce, s.encode("utf-8"), None)

    def _dec(self, b: bytes) -> str:
        return self._aes.decrypt(b[:12], b[12:], None).decode("utf-8")

    def _idx(self, typ: str, norm: str) -> str:
        return hmac.new(self._hkey, f"{typ}|{norm}".encode(), hashlib.sha256).hexdigest()

    @staticmethod
    def _norm(typ: str, s: str) -> str:
        if typ == "PHONE":
            return re.sub(r"\D", "", s)
        if typ == "ORG":
            return re.sub(r"[^a-z0-9]", "", s.lower())
        if typ == "PERSON":
            s = re.sub(r"['\u2019]s\b", "", s.lower())  # "Koh's" -> "koh"
            return " ".join(re.findall(r"[a-z0-9'\-]+", s))
        return s.strip().lower()

    def _person_tokens(self, ph: str) -> list[str]:
        return self._norm("PERSON", self._dec(self._items[ph]["blob"])).split()

    # -- API
    def put(self, typ: str, surface: str) -> str:
        surface = re.sub(r"\s+", " ", surface).strip()
        norm = self._norm(typ, surface)
        hit = self._index.get(self._idx(typ, norm))
        if hit:
            self._maybe_upgrade(hit, typ, surface)
            return hit
        if typ == "PERSON":
            toks = set(norm.split())
            for ph, item in self._items.items():
                if item["type"] != "PERSON":
                    continue
                ex = set(self._person_tokens(ph))
                if len(toks & ex) >= 2 and (toks <= ex or ex <= toks):
                    self._add_alias(ph, typ, surface)
                    self._maybe_upgrade(ph, typ, surface)
                    return ph
        self._counters[typ] += 1
        ph = f"[{typ}_{self._counters[typ]}]"
        self._items[ph] = {"type": typ, "blob": self._enc(surface), "aliases": []}
        self._index[self._idx(typ, norm)] = ph
        if typ == "PERSON":
            for alt in _name_surfaces(surface):
                self._add_alias(ph, typ, alt)
        elif typ == "ORG":
            for alt in org_aliases(surface):
                self._add_alias(ph, typ, alt)
        return ph

    def _add_alias(self, ph: str, typ: str, surface: str) -> None:
        key = self._idx(typ, self._norm(typ, surface))
        if key not in self._index:
            self._index[key] = ph
            self._items[ph]["aliases"].append(self._enc(surface))

    def _maybe_upgrade(self, ph: str, typ: str, surface: str) -> None:
        if typ != "PERSON":
            return
        if len(surface.split()) > len(self._dec(self._items[ph]["blob"]).split()):
            self._items[ph]["blob"] = self._enc(surface)
            for alt in _name_surfaces(surface):
                self._add_alias(ph, typ, alt)

    def get(self, placeholder: str) -> Optional[str]:
        item = self._items.get(placeholder)
        return self._dec(item["blob"]) if item else None

    def type_of(self, placeholder: str) -> Optional[str]:
        item = self._items.get(placeholder)
        return item["type"] if item else None

    def known_surfaces(self, types: Iterable[str] = ("PERSON", "ORG")) -> list[tuple[str, str]]:
        out = []
        for ph, item in self._items.items():
            if item["type"] in types:
                out.append((self._dec(item["blob"]), item["type"]))
                out += [(self._dec(a), item["type"]) for a in item["aliases"]]
        return out

    def rehydrate(self, text: str, allowed_types: Iterable[str]) -> str:
        allowed = set(allowed_types)

        def _sub(m: re.Match) -> str:
            ph = m.group(0)
            item = self._items.get(ph)
            if item and item["type"] in allowed:
                return self._dec(item["blob"])
            return ph

        return re.sub(r"\[([A-Z]+)_(\d+)\]", _sub, text)

    def leaks_in(self, text: str) -> list[str]:
        """Placeholders whose real value (or alias) appears verbatim in `text` (test helper)."""
        low = text.lower()
        bad = []
        for ph, item in self._items.items():
            vals = [self._dec(item["blob"])] + [self._dec(a) for a in item["aliases"]]
            if any(v.lower() in low for v in vals if len(v) > 3):
                bad.append(ph)
        return bad

    def summary(self) -> dict[str, int]:
        return dict(Counter(i["type"] for i in self._items.values()))

    def __len__(self) -> int:
        return len(self._items)


# --------------------------------------------------------------------------------------
# SANITIZER
# --------------------------------------------------------------------------------------
@dataclass
class SanitizeResult:
    text: str
    counts: dict = field(default_factory=dict)  # e.g. {"EMAIL": 2, "REDACTED_CDR": 4}


class Sanitizer:
    def __init__(self, use_presidio: str | bool = "auto") -> None:
        self.gazetteer: set[str] = set()
        self.org_gazetteer: set[str] = set()
        self._org_alias_map: dict[str, str] = {}
        self._analyzer = None
        if use_presidio in ("auto", True):
            self._analyzer = self._load_presidio(strict=use_presidio is True)

    @property
    def presidio_enabled(self) -> bool:
        return self._analyzer is not None

    @staticmethod
    def _load_presidio(strict: bool = False):
        """Load Presidio only if the spaCy model is ALREADY installed.

        Presidio would otherwise try `pip install en_core_web_sm` at runtime, which fails on
        Streamlit Cloud (read-only venv) and can even call sys.exit(). Never let that happen.
        """
        try:
            import spacy.util

            if not spacy.util.is_package("en_core_web_sm"):
                raise RuntimeError("spaCy model en_core_web_sm is not installed (add its wheel to requirements.txt)")
            from presidio_analyzer import AnalyzerEngine
            from presidio_analyzer.nlp_engine import NlpEngineProvider

            conf = {"nlp_engine_name": "spacy", "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}]}
            nlp = NlpEngineProvider(nlp_configuration=conf).create_engine()
            return AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])
        except BaseException as exc:  # includes SystemExit raised by failed model downloads
            if isinstance(exc, KeyboardInterrupt) or strict:
                raise
            print(f"[ppedi] Presidio unavailable ({type(exc).__name__}: {exc}); using regex + gazetteer only.")
            return None

    def learn(self, text: str) -> None:
        """Called at ingestion: remember names that NER may miss."""
        self.gazetteer |= harvest_names(text)
        for org in harvest_orgs(text) - self.org_gazetteer:
            self.org_gazetteer.add(org)
            for alias in org_aliases(org):
                self._org_alias_map.setdefault(Vault._norm("ORG", alias), org)

    # -- detection
    def _person_spans_presidio(self, text: str) -> list[tuple[int, int, str]]:
        if not self._analyzer:
            return []
        out = []
        for r in self._analyzer.analyze(text=text, language="en", entities=["PERSON"]):
            cand = text[r.start:r.end]
            toks = cand.split()
            if r.score < 0.5 or len(toks) < 2 or any(ch.isdigit() for ch in cand):
                continue
            if toks[0].lower() in _NAME_STOP or cand.islower():
                continue
            out.append((r.start, r.end, "PERSON"))
        return out

    def _known_person_spans(self, text: str, vault: Vault) -> list[tuple[int, int, str]]:
        surfaces: dict[str, str] = {}
        for name in self.gazetteer:
            for s in _name_surfaces(name):
                surfaces[s] = "PERSON"
        for org in self.org_gazetteer:
            for alias in org_aliases(org):
                surfaces[alias] = "ORG"
        for s, t in vault.known_surfaces():
            surfaces[s] = t
        if not surfaces:
            return []
        alts = sorted(surfaces, key=len, reverse=True)
        rx = re.compile(r"(?<!\w)(?:" + "|".join(r"\s+".join(map(re.escape, a.split())) for a in alts) + r")(?![\w@])", re.I)
        out = []
        for m in rx.finditer(text):
            key = re.sub(r"\s+", " ", m.group(0)).lower()
            typ = next((t for s, t in surfaces.items() if s.lower() == key), "PERSON")
            out.append((m.start(), m.end(), typ))
        return out

    @staticmethod
    def _trim(text: str, s: int, e: int, typ: str = "PERSON"):
        """NER often returns "Daniel Koh's" - drop the possessive / trailing punctuation so it maps to the same pseudonym."""
        m = re.search(r"(?:['\u2019]s)?[\s.,;:!?)]*$", text[s:e])
        return s, (s + m.start()) if m else e, typ

    def detect(self, text: str, vault: Vault) -> list[tuple[int, int, str]]:
        spans: list[tuple[int, int, str]] = []
        for typ, rx, grp in ENTITY_PATTERNS:
            for m in rx.finditer(text):
                if typ == "PERSON":
                    cand = m.group(grp)
                    if len(cand.split()) < 2 and not vault.known_surfaces(("PERSON",)):
                        pass  # single titled surname is still a person; keep
                s, e = m.span(grp)
                spans.append((s, e, typ))
        spans += self._person_spans_presidio(text)
        spans += self._known_person_spans(text, vault)
        spans = [self._trim(text, *sp) if sp[2] == "PERSON" else sp for sp in spans]
        spans = [sp for sp in spans if sp[1] > sp[0]]
        spans.sort(key=lambda x: (x[0], -(x[1] - x[0]), _PRIORITY[x[2]]))
        kept: list[tuple[int, int, str]] = []
        for sp in spans:
            if kept and sp[0] < kept[-1][1]:
                continue
            kept.append(sp)
        return kept

    # -- main entry
    def sanitize(self, text: str, vault: Vault, hard_spans: Optional[list[tuple[int, int, str]]] = None,
                 hard: bool = True) -> SanitizeResult:
        counts: Counter = Counter()
        if hard:
            if hard_spans:
                for _, _, label in hard_spans:
                    counts["REDACTED_" + label] += 1
                text = apply_spans(text, hard_spans)
            extra = hard_redaction_spans(text)  # leftovers / query text
            for _, _, label in extra:
                counts["REDACTED_" + label] += 1
            text = apply_spans(text, extra)
        spans = self.detect(text, vault)
        for s, e, typ in sorted(spans, key=lambda x: -x[0]):
            surface = text[s:e]
            if typ == "ORG":  # "Meridian" -> the same placeholder as "MERIDIAN LOGISTICS PTE. LTD."
                surface = self._org_alias_map.get(Vault._norm("ORG", surface), surface)
            ph = vault.put(typ, surface)
            counts[typ] += 1
            text = text[:s] + ph + text[e:]
        return SanitizeResult(text=text, counts=dict(counts))
