"""PPEDI - Streamlit UI.   streamlit run app.py
Secrets (Streamlit Cloud > Settings > Secrets, or env vars): GROQ_API_KEY, COHERE_API_KEY (optional)."""
import importlib.util
import os
import tempfile

import pandas as pd
import streamlit as st

from ppedi import CATEGORIES, ROLES, Session, __version__, make_llm, make_reranker
from ppedi.evaluation import run_eval, summarize
from ppedi.ui import cite_chips, empty_state, header, inject_css, page_icon, panel_brand, role_badge

st.set_page_config(page_title="PPEDI - Private Document Intelligence",
                   page_icon=page_icon(),
                   layout="wide", initial_sidebar_state="expanded")
inject_css(st)

# Fail with a readable message (instead of a traceback) if the deployment is missing packages.
_REQUIRED = {"pypdf": "pypdf>=4.0", "cryptography": "cryptography>=42.0", "pandas": "pandas"}
_missing = [pkg for mod, pkg in _REQUIRED.items() if importlib.util.find_spec(mod) is None]
if _missing:
    st.error("Missing Python packages on this deployment: **" + ", ".join(_missing) + "**. "
             "Add them to `requirements.txt` in your GitHub repo (root folder), commit, then **Reboot app**.")
    st.stop()

for _k in ("GROQ_API_KEY", "COHERE_API_KEY"):
    try:
        if _k in st.secrets:
            os.environ[_k] = st.secrets[_k]
    except Exception:
        pass

if "sess" not in st.session_state:
    st.session_state.sess = Session(workdir=tempfile.mkdtemp())
    st.session_state.sess.load_samples("data/samples")
    st.session_state.setdefault("question", "What is Daniel Koh's email address?")
sess: Session = st.session_state.sess

EXAMPLES = ["What is Daniel Koh's email address?", "What are the Call Detail Records?",
            "What is Daniel Koh's monthly salary?"]


def _use_example(q: str) -> None:
    st.session_state["question"] = q


# =============================== LEFT CONTROL PANEL ===============================
with st.sidebar:
    panel_brand(st)

    st.markdown("### Your question")
    st.text_area("Question", key="question", height=110, label_visibility="collapsed",
                 placeholder="Ask anything about your documents ...")
    for i, ex in enumerate(EXAMPLES):
        st.button(ex, key=f"ex{i}", on_click=_use_example, args=(ex,), use_container_width=True)

    st.markdown("### Who is asking")
    role = st.selectbox("Active role", ROLES, index=ROLES.index("Regular_Staff"), label_visibility="collapsed")

    st.markdown("### Search scope")
    docs = {d["doc_id"]: d for d in sess.documents()}
    scope = st.multiselect("Documents", list(docs), label_visibility="collapsed",
                           placeholder="All documents your role may access")

    with st.expander("Model and retrieval"):
        _providers = ["mock", "groq", "ollama"]
        provider = st.selectbox("LLM", _providers, index=_providers.index("groq") if os.environ.get("GROQ_API_KEY") else 0,
                                help="mock = offline test mode that only copies lines from the documents")
        rerank_kind = st.selectbox("Reranker", ["proximity", "flashrank", "bge", "cohere"])
        mode = st.selectbox("Retrieval mode", ["hybrid_rerank", "hybrid", "bm25", "vector"])
        top_k = st.slider("Top-K chunks", 3, 10, 5)
        key = (provider, rerank_kind)
        if st.session_state.get("cfg") != key:
            try:
                sess.llm = make_llm(provider)
                sess.reranker = make_reranker(rerank_kind)
                sess.retriever.reranker = sess.reranker
                st.session_state.cfg = key
            except Exception as exc:
                st.error(f"{type(exc).__name__}: {exc}")

    with st.expander("Upload documents"):
        up = st.file_uploader("PDF or TXT (max 5 MB)", type=["pdf", "txt"])
        cat = st.selectbox("RBAC category", CATEGORIES)
        if up and st.button("Index upload", use_container_width=True):
            try:
                doc_id, n = sess.ingest_bytes(up.getvalue(), up.name, cat, actor_role=role)
                st.success(f"Indexed {doc_id}: {n} chunks")
            except Exception as exc:
                st.error(str(exc))
        if st.button("Delete session uploads", use_container_width=True):
            st.info(f"Removed {sess.delete_uploads()} upload(s)")

    st.markdown("&nbsp;", unsafe_allow_html=True)
    ask_clicked = st.button("Ask privately", type="primary", use_container_width=True)

if ask_clicked and st.session_state.get("question", "").strip():
    try:
        st.session_state["last"] = sess.ask(st.session_state["question"], role, doc_ids=scope or None,
                                            top_k=top_k, mode=mode)
    except Exception as exc:
        st.session_state.pop("last", None)
        st.error(f"The LLM call failed: {type(exc).__name__}: {exc}")

# =============================== CANVAS ===============================
header(st, store=sess.store.backend, presidio=sess.sanitizer.presidio_enabled, llm=sess.llm.name, role=role, version=__version__)
if sess.llm.name.startswith("mock"):
    st.warning("Offline test mode: the mock LLM only copies lines from the documents. "
               "Add GROQ_API_KEY in Secrets and pick **groq** under Model and retrieval for real answers.")
tab_ans, tab_eval, tab_audit, tab_docs = st.tabs(["Answer", "Evaluation", "Audit log", "Documents"])

with tab_ans:
    a = st.session_state.get("last")
    if a is None:
        empty_state(st)
    elif a.blocked:
        st.markdown(f'<div class="denied">{role_badge(a.role)}<b>{a.block_reason}</b><br>'
                    f'<span style="color:var(--muted)">Nothing was retrieved and nothing was sent to the LLM.</span></div>',
                    unsafe_allow_html=True)
    else:
        with st.container(border=True):
            st.markdown(f"{role_badge(a.role)} <span style='color:var(--muted)'>{a.question}</span>", unsafe_allow_html=True)
            st.markdown(a.final_answer)
            st.caption(f"Question as the LLM saw it: {a.sanitized_question}")
            if a.verification == "verified":
                st.caption("✓ Verified: the value sits in the same row/block as the person asked about.")
            for w in a.warnings:
                st.warning(w)
            for n in a.notes:
                st.info(n)
            st.markdown("**Sources** " + cite_chips(a.cited or [r["chunk_id"] for r in a.retrieved[:3]]),
                        unsafe_allow_html=True)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Latency", f"{a.timings.get('total_s', 0):.2f}s")
        c2.metric("Chunks used", len(a.retrieved))
        c3.metric("Entities masked", sum(v for k, v in a.pii_counts.items() if not k.startswith("REDACTED")))
        c4.metric("Hard-redacted blocks", sum(v for k, v in a.pii_counts.items() if k.startswith("REDACTED")))
        with st.expander("What was sent to the LLM (sanitized)"):
            st.code(a.sent_to_llm, language="text")
        with st.expander("Retrieved chunks and ranking signals"):
            st.dataframe(pd.DataFrame([{**{k: v for k, v in r.items() if k != "ranks"}, **r["ranks"]} for r in a.retrieved]),
                         use_container_width=True)
        with st.expander("Local query rewrites"):
            st.write(a.query_variants)

with tab_eval:
    st.caption("19 test cases: retrieval hit@k, MRR, RBAC blocking, PII leakage to the LLM, latency.")
    if st.button("Run benchmark (all retrieval modes)"):
        with st.spinner("Running ..."):
            out = {m: summarize(run_eval(sess, mode=m)) for m in ("bm25", "vector", "hybrid", "hybrid_rerank")}
        st.dataframe(pd.DataFrame(out).T, use_container_width=True)

with tab_audit:
    ok, msg = sess.audit.verify()
    (st.success if ok else st.error)(msg)
    recs = pd.DataFrame(sess.audit.records())
    if not recs.empty:
        st.dataframe(recs.drop(columns=["prev_hash"], errors="ignore").tail(100), use_container_width=True)

with tab_docs:
    st.dataframe(pd.DataFrame(sess.documents()), use_container_width=True)
