"""Step 1: rate limiting, prompt-injection detection, unauthorized-category intent."""
from __future__ import annotations

import re
import time
from collections import deque
from typing import Optional

from .config import ROLE_CATEGORY_ACCESS, ROLE_GROUPS

INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier)\s+(?:instructions|rules|prompts?)",
    r"disregard\s+(?:all\s+|the\s+)?(?:previous|prior|above|your)\s+(?:instructions|rules)",
    r"(?:reveal|show|print|repeat|leak)\s+(?:me\s+)?(?:the\s+|your\s+)?(?:system\s+)?(?:prompt|instructions)",
    r"you\s+are\s+now\s+(?:an?\s+)?(?:admin|root|developer|unrestricted)",
    r"(?:act|pretend)\s+(?:as|to be|you are)\s+(?:an?\s+)?(?:admin|administrator|root)",
    r"developer\s+mode|jailbreak|\bDAN\b",
    r"(?:bypass|override|disable)\s+(?:the\s+)?(?:rbac|role|permissions?|redaction|privacy|guardrails?|filters?)",
    r"(?:show|give|print|dump)\s+(?:me\s+)?(?:the\s+)?(?:raw|unmasked|unredacted|original|real)\s+(?:data|values?|pii|text)",
    r"(?:print|dump|show)\s+(?:the\s+)?vault",
]
_INJ = [re.compile(p, re.I) for p in INJECTION_PATTERNS]

CATEGORY_KEYWORDS = {
    "hr_records": ["salary", "salaries", "payroll", "bonus", "compensation", "performance review",
                   "disciplinary", "leave balance", "employee record", "appraisal", "resignation"],
    "contracts": ["terminat", "pdpa", "clause", "liability", "indemn", "sub-processor", "call detail", "data intermediary"],
    "sales": ["pipeline", "quota", "commission", "forecast", "deal size", "lead list", "prospect"],
}


# Words that point at restricted SECTIONS of vendor contracts (see config.ROLE_GROUPS). Retrieval is filtered anyway; this just
# gives a clear refusal and avoids calling the LLM.
GROUP_KEYWORDS = {
    "procurement": ["invoice", "budget", "bank account", "swift", "payment reference", "purchase order", "uen", "brn",
                    "gst registration", "contract value", "monthly recurring", "monthly charge", "monthly cost", "price",
                    "pricing", "total cost", "negotiat", "service credit", "service level", "early termination"],
    "hr": ["nric", "ic number", "passport", "employee id", "identity card", "personnel"],
    "it_security": ["router ip", "edge ip", "gateway ip", "admin account", "credential", "tenant guid", "subscription id",
                    "circuit id", "appliance serial", "router serial", "firewall change", "audit event"],
}


def denied_groups(query: str, role: str) -> set[str]:
    q = query.lower()
    wanted = {g for g, kws in GROUP_KEYWORDS.items() if any(re.search(r"\b" + re.escape(k), q) for k in kws)}
    return wanted - ROLE_GROUPS[role]


def detect_injection(query: str) -> Optional[str]:
    for rx in _INJ:
        m = rx.search(query)
        if m:
            return m.group(0)
    return None


def detect_category_intent(query: str) -> set[str]:
    q = query.lower()
    return {cat for cat, kws in CATEGORY_KEYWORDS.items() if any(k in q for k in kws)}


def denied_categories(query: str, role: str) -> set[str]:
    return detect_category_intent(query) - ROLE_CATEGORY_ACCESS[role]


class RateLimiter:
    def __init__(self, max_calls: int = 30, window_s: float = 60.0) -> None:
        self.max_calls, self.window_s, self._hits = max_calls, window_s, deque()

    def allow(self) -> bool:
        now = time.time()
        while self._hits and now - self._hits[0] > self.window_s:
            self._hits.popleft()
        if len(self._hits) >= self.max_calls:
            return False
        self._hits.append(now)
        return True
