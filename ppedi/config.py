"""Central configuration: roles, categories, RBAC matrix, secrets helper."""
from __future__ import annotations

import getpass
import os
import sys

ROLES = ["Admin", "Compliance_Officer", "HR_Manager", "Finance_Procurement", "IT_Security", "Sales_Ops", "Regular_Staff"]
CATEGORIES = ["contracts", "hr_records", "sales", "general", "procurement"]

# Which document categories each role may search at all (step 3: RBAC pre-filter).
_ALL = {"contracts", "hr_records", "sales", "general", "procurement"}
ROLE_CATEGORY_ACCESS = {
    "Admin": set(_ALL),
    "Compliance_Officer": {"contracts", "hr_records", "general", "procurement"},
    "HR_Manager": {"hr_records", "general", "procurement"},
    "Finance_Procurement": {"contracts", "sales", "general", "procurement"},
    "IT_Security": {"general", "procurement"},
    "Sales_Ops": {"contracts", "sales", "general", "procurement"},
    "Regular_Staff": {"general", "procurement"},
}

# SECTION-LEVEL access for category "procurement" (vendor contracts). Each section of such a document gets one group;
# a role may read a chunk only if the chunk's group is in ROLE_GROUPS[role]. Mirrors section 14 of the sample contracts:
#   general staff -> service description, term and renewal | finance & IT procurement -> prices, invoices, budget, terms
#   HR / privacy administrator -> personnel data | IT security -> technical records
ROLE_GROUPS = {
    "Admin": {"general", "procurement", "hr", "it_security"},
    "Compliance_Officer": {"general", "hr"},
    "HR_Manager": {"general", "hr"},
    "Finance_Procurement": {"general", "procurement"},
    "IT_Security": {"general", "it_security"},
    "Sales_Ops": {"general"},
    "Regular_Staff": {"general"},
}
GROUP_LABELS = {"procurement": "finance / IT procurement", "hr": "HR / privacy administrator", "it_security": "IT security"}
# numbered section -> group (everything else in a procurement document defaults to "procurement"; the cover is "general")
PROCUREMENT_SECTION_GROUPS = {1: "general", 3: "general", 12: "hr", 13: "it_security"}
PROCUREMENT_DEFAULT_GROUP = "procurement"
PROCUREMENT_COVER_GROUP = "general"
# single lines that stay restricted even inside a general section (e.g. the purchase order number on the cover page)
PROCUREMENT_RESTRICTED_LINES = [r"^\s*Purchase order\b", r"\bPO-[A-Z0-9][A-Z0-9-]*\b"]

# Which placeholder types each role may see restored in the final answer (step 7).
ALL_PII_TYPES = ("PERSON", "EMAIL", "PHONE", "IP", "ORG")
ROLE_REHYDRATE = {
    "Admin": set(ALL_PII_TYPES),
    "Compliance_Officer": set(ALL_PII_TYPES),
    "HR_Manager": {"PERSON", "EMAIL", "PHONE"},
    "Finance_Procurement": {"PERSON", "EMAIL", "PHONE", "ORG"},
    "IT_Security": {"EMAIL", "IP", "ORG"},
    "Sales_Ops": set(),
    "Regular_Staff": set(),
}

# Roles allowed to open hard-redacted blocks ON SCREEN (never sent to the LLM, every view is audit-logged).
# role -> set of redaction labels they may open, or None for every label.
ROLE_VIEW_REDACTED = {
    "Admin": None,
    "HR_Manager": {"NRIC", "PASSPORT", "EMPLOYEE_ID", "DOB"},
    "Compliance_Officer": {"NRIC", "PASSPORT", "EMPLOYEE_ID", "DOB"},
    "Finance_Procurement": {"BANK", "UEN"},
    "IT_Security": {"SECRET"},
}

CHUNK_SIZE = 1100
CHUNK_OVERLAP = 200
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

DEFAULT_GROQ_MODELS = ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]  # tried in order on error
DEFAULT_OLLAMA_MODEL = "llama3.2:3b"
DEFAULT_COHERE_RERANK = "rerank-v3.5"  # check dashboard.cohere.com for the current model name


def role_flag(role: str) -> str:
    """Metadata key stamped on every chunk, e.g. allow_admin."""
    return "allow_" + role.lower()


def validate_role(role: str) -> str:
    if role not in ROLES:
        raise ValueError(f"Unknown role {role!r}. Valid roles: {ROLES}")
    return role


def get_secret(name: str, ask: bool = True):
    """Look up a secret: env var -> Colab Secrets -> (optional) hidden prompt."""
    val = os.environ.get(name)
    if val:
        return val
    try:  # Colab "Secrets" tab
        from google.colab import userdata  # type: ignore

        val = userdata.get(name)
        if val:
            os.environ[name] = val
            return val
    except Exception:
        pass
    if ask and sys.stdin is not None and sys.stdin.isatty() or (ask and "ipykernel" in sys.modules):
        try:
            val = getpass.getpass(f"{name} (leave blank to skip): ").strip()
        except Exception:
            val = ""
        if val:
            os.environ[name] = val
            return val
    return None
