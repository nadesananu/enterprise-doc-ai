"""Streamlit UI for PPEDI.   streamlit run app.py
Secrets (Streamlit Cloud > Settings > Secrets, or env vars): GROQ_API_KEY, COHERE_API_KEY (optional)."""
import os
import tempfile

import pandas as pd
import streamlit as st

from ppedi import CATEGORIES, ROLES, Session, make_llm, make_reranker
from ppedi.evaluation import run_eval, summarize

st.set_page_config(page_title="PPEDI - Private Document Q&A", layout="wide")
for k in ("GROQ_API_KEY", "COHERE_API_KEY"):
    try:
        if k in st.secrets:
            os.environ[k] = st.secrets[k]
    except Exception:
        pass


@st.cache_resource(show_spinner="Loading models and sample documents ...")
def get_session_factory():
    return lambda: Session(workdir=tempfile.mkdtemp())


if "sess" not in st.session_state:
    st.session_state.sess = get_session_factory()()
    st.session_state.sess.load_samples("data/samples")
sess: Session = st.session_state.sess

with st.sidebar:
    st.header("Session")
    role = st.selectbox("Active role", ROLES, index=ROLES.index("Regular_Staff"))
    provider = st.selectbox("LLM", ["mock", "groq", "ollama"], help="mock = offline extractive test mode")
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
    st.caption(f"Store: {sess.store.backend} | Presidio: {'on' if sess.sanitizer.presidio_enabled else 'off (regex)'}")
    st.divider()
    up = st.file_uploader("Upload PDF / TXT (max 5 MB)", type=["pdf", "txt"])
    cat = st.selectbox("RBAC category", CATEGORIES)
    if up and st.button("Index upload"):
        try:
            doc_id, n = sess.ingest_bytes(up.getvalue(), up.name, cat, actor_role=role)
            st.success(f"Indexed {doc_id}: {n} chunks")
        except Exception as exc:
            st.error(str(exc))
    if st.button("Delete session uploads"):
        st.info(f"Removed {sess.delete_uploads()} upload(s)")

tab_qa, tab_eval, tab_audit, tab_docs = st.tabs(["Private Q&A", "Evaluation", "Audit log", "Documents (SQLite)"])

with tab_qa:
    docs = {d["doc_id"]: d for d in sess.documents()}
    scope = st.multiselect("Search only these documents (empty = all your role may access)", list(docs))
    q = st.text_input("Question", "What is Daniel Koh's email address?")
    if st.button("Ask", type="primary") and q:
        a = sess.ask(q, role, doc_ids=scope or None, top_k=top_k, mode=mode)
        if a.blocked:
            st.error(a.block_reason)
        else:
            st.subheader("Final answer (role-checked re-hydration)")
            st.write(a.final_answer)
            st.caption(f"Citations: {', '.join(a.cited) or 'n/a'} | {a.model} | {a.timings['total_s']:.2f}s")
            with st.expander("What was sent to the LLM (sanitized)"):
                st.code(a.sent_to_llm)
            with st.expander("Retrieved chunks and ranks"):
                st.dataframe(pd.DataFrame(a.retrieved))
            with st.expander("Local query rewrites"):
                st.write(a.query_variants)

with tab_eval:
    if st.button("Run benchmark (all retrieval modes)"):
        out = {m: summarize(run_eval(sess, mode=m)) for m in ("bm25", "vector", "hybrid", "hybrid_rerank")}
        st.dataframe(pd.DataFrame(out).T)

with tab_audit:
    ok, msg = sess.audit.verify()
    (st.success if ok else st.error)(msg)
    st.dataframe(pd.DataFrame(sess.audit.records()).drop(columns=["prev_hash"], errors="ignore").tail(100))

with tab_docs:
    st.dataframe(pd.DataFrame(sess.documents()))
