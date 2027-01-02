"""PPEDI - Streamlit UI.   streamlit run app.py
Secrets (Streamlit Cloud > Settings > Secrets, or env vars): GROQ_API_KEY, COHERE_API_KEY (optional)."""
import hashlib
import importlib.util
import json
import os
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

def _stale_files():
    """Compare ppedi/*.py in the repo with MANIFEST.json so out-of-date or misplaced files are named exactly."""
    try:
        root = Path(__file__).resolve().parent
        expected = json.loads((root / "MANIFEST.json").read_text())
    except Exception:
        return None  # no manifest uploaded yet (or path unavailable): skip the check, never block the app
    stale = []
    for rel, digest in expected.items():
        f = root / rel
        if not f.exists():
            stale.append(f"{rel}  (missing)")
        elif hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != digest:
            stale.append(f"{rel}  (old version)")
    return stale


_stale = _stale_files()
if _stale:
    st.error("**These files in your GitHub repo are out of date or missing:**\n\n" + "\n".join(f"- `{x}`" for x in _stale)
             + "\n\nUpload the new version of each one **into the `ppedi/` folder** (not the repo root), commit, "
               "then **Reboot app**. Easiest: unzip the latest zip and drag the whole `ppedi` folder into GitHub.")
    st.stop()

APP_NEEDS_PPEDI = "1.16.0"   # version of the ppedi/ package this app.py was written for

try:
    from ppedi import CATEGORIES, ROLES, Session, __version__, make_llm, make_reranker
    from ppedi.llm import ollama_models
    from ppedi.config import ROLE_VIEW_REDACTED
    from ppedi.evaluation import run_eval, summarize
    from ppedi.testsuite import SUITES, load_suite, report_markdown, rows_csv, run_suite
    from ppedi.testsuite import summary as suite_summary
    from ppedi.ui import (cite_chips, empty_state, header, inject_css, page_icon, panel_brand, role_badge,
                      set_logo_style)
except ImportError as _exc:  # a file in ppedi/ is older than app.py: say so plainly instead of a redacted traceback
    st.error("**Some files in your GitHub repo are out of date.** `app.py` is newer than the `ppedi/` folder. "
             "Replace the **whole `ppedi/` folder** (all `.py` files inside it) with the one from the latest zip, "
             "commit, then **Reboot app**. Files such as `config.py` or `ui.py` belong **inside `ppedi/`**, not the repo root.")
    st.code(f"{type(_exc).__name__}: {_exc}")
    st.stop()

# Where the control panel (question, role, scope, settings) lives: "right" (default) or "left".
# Override without editing code:  PPEDI_PANEL_SIDE=left  (env var or Streamlit secret).
def _setting(name: str, default: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    try:
        return str(st.secrets[name])
    except Exception:
        return default


PANEL_SIDE = _setting("PPEDI_PANEL_SIDE", "right").lower()
PANEL_SIDE = PANEL_SIDE if PANEL_SIDE in ("left", "right") else "right"
set_logo_style(_setting("PPEDI_LOGO", "shield").lower())   # "shield" (emoji logo, default) or "mark"

st.set_page_config(page_title="PPEDI - Private Document Intelligence",
                   page_icon=page_icon(),
                   layout="wide", initial_sidebar_state="expanded" if PANEL_SIDE == "left" else "collapsed")
inject_css(st, PANEL_SIDE)

if __version__ != APP_NEEDS_PPEDI:
    st.warning(f"Version mismatch: app.py expects ppedi {APP_NEEDS_PPEDI} but the repo has {__version__}. "
               "Re-upload the whole `ppedi/` folder from the latest zip.")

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


def _reveal(chunk_id: str, role: str) -> None:
    try:
        st.session_state[f"rv_{chunk_id}"] = sess.view_redacted(chunk_id, role)
    except PermissionError as exc:
        st.session_state[f"rv_{chunk_id}"] = None
        st.session_state["rv_error"] = str(exc)


def _hide(chunk_id: str) -> None:
    st.session_state.pop(f"rv_{chunk_id}", None)


# =============================== LAYOUT ===============================
header_slot = st.container()                     # filled later (needs the LLM chosen in the panel)
if PANEL_SIDE == "right":
    main_col, panel_col = st.columns([7, 3], gap="large")
    with panel_col:
        try:
            panel_ctx = st.container(key="panel")  # styled as a card via .st-key-panel (Streamlit >= 1.39)
        except TypeError:
            panel_ctx = st.container(border=True)
else:
    main_col, panel_ctx = st.container(), st.sidebar

# =============================== CONTROL PANEL ===============================
with panel_ctx:
    if PANEL_SIDE == "left":
        panel_brand(st)

    st.markdown("### Who is asking")
    role = st.selectbox("Active role", ROLES, index=ROLES.index("Regular_Staff"), label_visibility="collapsed")

    st.markdown("### Search scope")
    docs = {d["doc_id"]: d for d in sess.documents()}
    scope = st.multiselect("Documents", list(docs), label_visibility="collapsed",
                           placeholder="All documents your role may access")

    with st.expander("Model and retrieval"):
        _providers = ["mock", "groq", "ollama"]
        _has_key = bool(os.environ.get("GROQ_API_KEY"))
        st.session_state.setdefault("llm_provider", "groq" if _has_key else "mock")   # first visit: use Groq when a key exists
        provider = st.selectbox("LLM", _providers, key="llm_provider",
                                help="mock = offline test mode that only copies lines from the documents")
        if provider == "groq":
            st.caption("Groq key: found" if _has_key else "Groq key: NOT found. Add GROQ_API_KEY under Settings > Secrets "
                       "(first line of the file, straight quotes, no [section] above it) and reboot.")
        rerank_kind = st.selectbox("Reranker", ["proximity", "flashrank", "bge", "cohere"])
        mode = st.selectbox("Retrieval mode", ["hybrid_rerank", "hybrid", "bm25", "vector"])
        top_k = st.slider("Top-K chunks", 3, 10, 5)
        llm_kwargs = {}
        if provider == "groq":
            _gopts = [m.strip() for m in _setting("GROQ_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b").split(",") if m.strip()]
            _gm = st.selectbox("Groq model", _gopts, help="Models are tried in this order if one fails or returns nothing. "
                               "Set GROQ_MODELS in Secrets (comma-separated) to change the list.")
            llm_kwargs = {"models": [_gm] + [m for m in _gopts if m != _gm]}
        if provider == "ollama":
            _base = _setting("OLLAMA_BASE_URL", "http://localhost:11434")
            if _setting("PPEDI_ALLOW_CUSTOM_OLLAMA_URL", "0") == "1":   # off by default: a public app must not call arbitrary URLs
                _base = st.text_input("Ollama server URL", value=_base)
            else:
                st.caption(f"Ollama server: {_base}  (set OLLAMA_BASE_URL in Secrets to change)")
            _models, _err = ollama_models(_base)
            _want = _setting("OLLAMA_MODEL", "llama3.1:8b")
            if _models:
                _model = st.selectbox("Ollama model", _models, index=_models.index(_want) if _want in _models else 0)
            else:
                st.warning(_err or "No models found. Run:  ollama pull llama3.1:8b")
                _model = st.text_input("Ollama model", value=_want)
            _think = st.checkbox("Let the model think step by step (slower, sometimes better)", value=False)
            llm_kwargs = {"model": _model, "base_url": _base, "think": _think}
        key = (provider, rerank_kind, tuple(sorted(llm_kwargs.items())))
        if st.session_state.get("cfg") != key:
            try:
                sess.llm = make_llm(provider, **llm_kwargs)
                sess.reranker = make_reranker(rerank_kind)
                sess.retriever.reranker = sess.reranker
                st.session_state.cfg = key
                st.session_state.pop("llm_error", None)
            except Exception as exc:
                st.session_state["llm_error"] = f"{type(exc).__name__}: {exc}"

    with st.expander("System check (send me this if something doesn't work)"):
        import importlib.util as _iu
        import sys as _sys

        def _installed(name: str) -> bool:
            try:
                return _iu.find_spec(name) is not None
            except (ValueError, ImportError):
                return name in _sys.modules and _sys.modules[name] is not None

        st.json({
            "app / ppedi version": __version__,
            "python": _sys.version.split()[0],
            "LLM selected in the list": provider,
            "LLM actually in use": sess.llm.name,
            "GROQ_API_KEY found": bool(os.environ.get("GROQ_API_KEY")),
            "langchain-groq installed": _installed("langchain_groq"),
            "last model start-up error": st.session_state.get("llm_error") or "none",
            "vector store": sess.store.backend,
            "Presidio name detection": sess.sanitizer.presidio_enabled,
        })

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


# =============================== QUESTION BAR (top of the main area, always visible) ===============================
with main_col:
    st.markdown("#### Ask a question")
    st.text_area("Question", key="question", height=100, label_visibility="collapsed",
                 placeholder="Ask anything about your documents ...")
    _ask_col, _ = st.columns([2, 5])
    with _ask_col:
        ask_clicked = st.button("Ask privately", type="primary", use_container_width=True)
    for _i, (_c, _ex) in enumerate(zip(st.columns(len(EXAMPLES)), EXAMPLES)):
        with _c:
            st.button(_ex, key=f"ex{_i}", on_click=_use_example, args=(_ex,), use_container_width=True)

if ask_clicked and st.session_state.get("question", "").strip():
    try:
        with st.spinner(f"Searching and asking {sess.llm.name} ... the first answer loads the model and can take a few minutes"):
            st.session_state["last"] = sess.ask(st.session_state["question"], role, doc_ids=scope or None,
                                                top_k=top_k, mode=mode)
    except Exception as exc:
        st.session_state.pop("last", None)
        with main_col:
            st.error(f"The LLM call failed: {type(exc).__name__}: {exc}")

# Revealed redacted text only lives while an allowed role is active and a new question clears it.
if role not in ROLE_VIEW_REDACTED or ask_clicked:
    for _k in [k for k in st.session_state if str(k).startswith("rv_")]:
        st.session_state.pop(_k, None)

# =============================== CANVAS ===============================
with header_slot:
    header(st, store=sess.store.backend, presidio=sess.sanitizer.presidio_enabled, llm=sess.llm.name, role=role,
           version=__version__)
    if provider != "mock" and sess.llm.name.startswith("mock"):
        st.error(f"**You selected `{provider}`, but the app is still using the offline mock model**, so answers are just copied lines. "
                 f"Reason: {st.session_state.get('llm_error') or 'the model has not started yet - reload the page'}")
    elif sess.llm.name.startswith("mock"):
        st.warning("Offline test mode: the mock LLM only copies lines from the documents. "
                   + ("A GROQ_API_KEY was found: choose **groq** in the LLM list under Model and retrieval for real answers."
                      if os.environ.get("GROQ_API_KEY") else
                      "No GROQ_API_KEY was found: add it under Settings > Secrets (top of the file, straight quotes), reboot, "
                      "then choose **groq** under Model and retrieval."))
with main_col:
    _tests_on = _setting("PPEDI_ENABLE_TESTS", "0") == "1"      # test tab is hidden unless you switch it on in Secrets
    _tabs = st.tabs(["Answer", "Evaluation", "Audit log", "Documents"] + (["Test suite"] if _tests_on else []))
    tab_ans, tab_eval, tab_audit, tab_docs = _tabs[:4]
    tab_tests = _tabs[4] if _tests_on else None

    with tab_ans:
        a = st.session_state.get("last")
        if a is None:
            empty_state(st, PANEL_SIDE)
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
                _cited = [x for x in a.sources if x["cited"]] or a.sources[:3]
                st.markdown(("**Sources** " if any(x["cited"] for x in a.sources) else "**Closest passages (the answer cited none)** ") + cite_chips([x["citation"] for x in _cited]), unsafe_allow_html=True)
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Latency", f"{a.timings.get('total_s', 0):.2f}s",
                  help=f"search {a.timings.get('retrieval_s', 0):.1f}s | privacy layer {a.timings.get('sanitize_s', 0):.1f}s | "
                       f"model {a.timings.get('llm_s', 0):.1f}s")
            c2.metric("Chunks used", len(a.retrieved))
            c3.metric("Entities masked", sum(v for k, v in a.pii_counts.items() if not k.startswith("REDACTED")))
            c4.metric("Hard-redacted blocks", sum(v for k, v in a.pii_counts.items() if k.startswith("REDACTED")))
            if role in ROLE_VIEW_REDACTED and a.redacted_available:
                best = any(r["matches_question"] for r in a.redacted_available)
                with st.expander("View redacted source (permitted roles only)", expanded=best):
                    st.caption("Shown on this screen only. Never sent to the AI. Every view is recorded in the audit log "
                               "(who, which chunk, which type - not the content).")
                    if st.session_state.get("rv_error"):
                        st.error(st.session_state.pop("rv_error"))
                    for r in a.redacted_available:
                        cid, kind = r["chunk_id"], ", ".join(r["labels"])
                        c1, c2 = st.columns([4, 1])
                        c1.markdown(f"`{cid}` - {kind}" + ("  **(best match for your question)**" if r["matches_question"] else ""))
                        shown = st.session_state.get(f"rv_{cid}")
                        if shown:
                            c2.button("Hide", key=f"hide_{cid}", on_click=_hide, args=(cid,))
                            for b in shown:
                                st.caption(b["label"])
                                st.code(b["text"], language="text")
                        else:
                            c2.button("Reveal", key=f"reveal_{cid}", on_click=_reveal, args=(cid, role))
            _t = a.timings
            st.caption(f"Where the time went: search {_t.get('retrieval_s', 0):.1f}s | privacy masking {_t.get('sanitize_s', 0):.1f}s | "
                       f"model {_t.get('llm_s', 0):.1f}s | prompt about {len(a.sent_to_llm) // 4:,} tokens | {a.model}")
            if a.sources:
                with st.expander("Source passages with page and line numbers", expanded=any(x["cited"] for x in a.sources)):
                    st.caption("Page numbers are the PDF's pages. Line numbers count the text lines read from that page, which can differ "
                               "slightly from how your PDF viewer wraps lines, so search the quoted words (Ctrl+F) to jump to the exact spot. "
                               "Text files use their real line numbers.")
                    for x in a.sources:
                        st.markdown(f"**{x['file']}** - {x['where'] or 'location not available'}"
                                    + ("  (cited in the answer)" if x["cited"] else ""))
                        if x["heading"]:
                            st.caption(x["heading"])
                        st.text(x["excerpt"])
            if a.model_meta:
                with st.expander("Model diagnostics"):
                    st.json(a.model_meta)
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

    if tab_tests is not None:
        with tab_tests:
            _root = Path(__file__).resolve().parent
            st.caption("Runs the ready-made questions as their roles, using the model chosen in the panel. Each case is one model call "
                       "(two if grading is on), so pick a few at a time on a free Groq plan.")
            _names = {"vendor": "Vendor contracts (StarHub, Singtel, Microsoft 365) - 17 cases",
                      "verizon": "Verizon contract - 16 cases"}
            _suite = st.selectbox("Suite", list(SUITES), format_func=lambda k: _names.get(k, k))
            _data = load_suite(_root / "testcases" / SUITES[_suite])
            _ids = [c["id"] for c in _data["cases"]]
            _chosen = st.multiselect("Cases to run", _ids, default=_ids)
            _grade = st.checkbox("Also grade the answers with the same model (PASS / PARTIAL / FAIL)", value=False)
            if sess.llm.name.startswith("mock"):
                st.info("The offline mock model is selected: only the automatic checks (search, blocking, redaction, no leaks) are meaningful. "
                        "Choose groq under Model and retrieval for real answers.")
            if st.button("Run test suite", type="primary") and _chosen:
                _data["cases"] = [c for c in _data["cases"] if c["id"] in _chosen]
                _bar = st.progress(0.0, text="Starting ...")
                _tpl = (_root / "testcases" / "judge_prompt.md").read_text(encoding="utf-8")
                _judge = sess.llm if (_grade and not sess.llm.name.startswith("mock")) else None
                try:
                    _rows, _report = run_suite(sess, _data, 6, _judge, _tpl,
                                               progress=lambda i, n, m: _bar.progress(min(i / max(n, 1), 1.0), text=m))
                    st.session_state["suite_result"] = (_rows, _report, f"Test report ({sess.llm.name}{' + judge' if _judge else ''})")
                except Exception as exc:
                    st.error(f"The run stopped: {type(exc).__name__}: {exc}. Results so far were not kept - try fewer cases.")
                _bar.empty()
            if st.session_state.get("suite_result"):
                _rows, _report, _title = st.session_state["suite_result"]
                _sm = suite_summary(_rows)
                _m1, _m2, _m3 = st.columns(3)
                _m1.metric("Automatic checks passed", f"{_sm['automatic_passed']}/{_sm['automatic_total']}")
                _m2.metric("Personal data sent to the model", _sm["pii_leaks"])
                _m3.metric("Average grade (0-5)", _sm["judge_avg"] if _sm["judge_avg"] is not None else "not graded")
                _df = pd.DataFrame(_rows).drop(columns=["blocked"], errors="ignore")
                st.dataframe(_df, use_container_width=True)
                _d1, _d2 = st.columns(2)
                _d1.download_button("Download report (.md)", report_markdown(_report, _title).encode("utf-8"),
                                    file_name="testcase_report.md", mime="text/markdown")
                _d2.download_button("Download table (.csv)", rows_csv(_rows).encode("utf-8-sig"),
                                    file_name="testcase_results.csv", mime="text/csv")
                for _e in _report:
                    with st.expander(f"{_e['id']} - {_e['level']} ({_e['role']})"):
                        st.markdown(f"**Question:** {_e['question']}")
                        st.markdown(f"**Answer:** {_e['answer']}")
                        st.caption("Sources: " + ("; ".join(_e["sources"]) or "none"))
                        st.caption("Expected: " + " | ".join(_e["expected"]))
