"""Central configuration: roles, categories, RBAC matrix, secrets helper."""
from __future__ import annotations

import getpass
import os
import sys

ROLES = ["Admin", "Compliance_Officer", "HR_Manager", "Sales_Ops", "Regular_Staff"]
CATEGORIES = ["contracts", "hr_records", "sales", "general"]

# Which document categories each role may search at all (step 3: RBAC pre-filter).
ROLE_CATEGORY_ACCESS = {
    "Admin": {"contracts", "hr_records", "sales", "general"},
    "Compliance_Officer": {"contracts", "hr_records", "general"},
    "HR_Manager": {"hr_records", "general"},
    "Sales_Ops": {"contracts", "sales", "general"},
    "Regular_Staff": {"general"},
}

# Which placeholder types each role may see restored in the final answer (step 7).
ALL_PII_TYPES = ("PERSON", "EMAIL", "PHONE", "IP", "ORG")
ROLE_REHYDRATE = {
    "Admin": set(ALL_PII_TYPES),
    "Compliance_Officer": set(ALL_PII_TYPES),
    "HR_Manager": {"PERSON", "EMAIL", "PHONE"},
    "Sales_Ops": set(),
    "Regular_Staff": set(),
}

# Roles allowed to open hard-redacted blocks ON SCREEN (never sent to the LLM, every view is audit-logged).
ROLE_VIEW_REDACTED = {"Admin"}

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
