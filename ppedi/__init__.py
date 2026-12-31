"""PPEDI - Privacy-Preserving Enterprise Document Intelligence."""
from .config import CATEGORIES, ROLES, ROLE_CATEGORY_ACCESS, ROLE_REHYDRATE, get_secret
from .llm import make_llm
from .pipeline import Answer, Session
from .retrieval import make_reranker

__all__ = ["Session", "Answer", "make_llm", "make_reranker", "ROLES", "CATEGORIES",
           "ROLE_CATEGORY_ACCESS", "ROLE_REHYDRATE", "get_secret"]
__version__ = "1.12.2"
