"""Streamlit look & feel: clean white 'creative-studio' layout (left control panel + canvas), logo, header.

All HTML handed to st.markdown is flattened to a single line first: Streamlit's markdown treats lines
indented by 4+ spaces as code blocks, which printed raw tags like <h1 class=...> on screen.
"""
from __future__ import annotations

from pathlib import Path

LOGO_SVG = Path(__file__).resolve().parent.parent / "assets" / "logo_mark.svg"


def flat(html: str) -> str:
    """Remove newlines/indentation so markdown never sees an indented line or a blank line."""
    return "".join(line.strip() for line in html.splitlines())


def logo_svg(size: int = 52) -> str:
    try:
        svg = LOGO_SVG.read_text()
    except OSError:  # keep the app alive if the asset is missing
        svg = '<svg viewBox="0 0 64 64" width="64" height="64"><rect width="64" height="64" rx="16" fill="#6D5DFB"/></svg>'
    svg = svg.replace('width="64" height="64"', f'width="{size}" height="{size}"', 1)
    return flat(svg.replace("pp-g", f"pp-g{size}"))  # unique gradient id per use


CSS = """
<style>
:root{
  --bg:#ffffff; --panel:#f6f7fb; --card:#ffffff; --card2:#eef0f7; --line:#e3e5ee;
  --text:#1f2330; --muted:#6b7280; --accent:#6d5dfb;
  --grad:linear-gradient(135deg,#6d5dfb 0%,#a855f7 55%,#22d3ee 100%);
}
html, body, [data-testid="stAppViewContainer"], .stApp{ background:var(--bg); color:var(--text); }
[data-testid="stHeader"]{ background:transparent; }
.block-container{ padding-top:1.1rem; padding-bottom:3rem; max-width:1280px; }
#MainMenu, footer{ visibility:hidden; }
[data-testid="stSidebar"]{ background:var(--panel); border-right:1px solid var(--line); }
[data-testid="stSidebar"] > div:first-child{ padding-top:0.6rem; }
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3{ font-size:.8rem; letter-spacing:.08em;
  text-transform:uppercase; color:var(--muted); font-weight:700; margin:.9rem 0 .35rem; }
.panel-brand{ display:flex; align-items:center; gap:.65rem; padding:.2rem 0 .8rem; border-bottom:1px solid var(--line); margin-bottom:.4rem; }
.panel-brand b{ font-size:1.05rem; letter-spacing:.02em; color:var(--text); }
.panel-brand span{ display:block; font-size:.7rem; color:var(--muted); }
[data-testid="stSidebar"] textarea, [data-testid="stSidebar"] input,
[data-testid="stSidebar"] [data-baseweb="select"] > div{ background:#fff !important; border:1px solid var(--line) !important;
  border-radius:12px !important; color:var(--text) !important; }
[data-testid="stSidebar"] textarea:focus{ border-color:var(--accent) !important; box-shadow:0 0 0 1px var(--accent) !important; }
[data-testid="stSidebar"] [data-testid="stExpander"]{ background:#fff; border:1px solid var(--line); border-radius:12px; }
[data-testid="stSidebar"] [data-testid="stExpander"] summary{ font-weight:600; }
[data-testid="stSidebar"] .stButton > button{ background:#fff; border:1px solid var(--line); color:var(--text);
  border-radius:999px; font-size:.78rem; padding:.25rem .8rem; }
[data-testid="stSidebar"] .stButton > button:hover{ border-color:var(--accent); color:var(--accent); }
button[data-testid="stBaseButton-primary"], .stButton > button[kind="primary"]{
  background:var(--grad) !important; border:0 !important; color:#fff !important; font-weight:700 !important;
  border-radius:999px !important; padding:.65rem 1rem !important; box-shadow:0 6px 18px rgba(109,93,251,.30); }
button[data-testid="stBaseButton-primary"]:hover{ filter:brightness(1.06); }
button[data-baseweb="tab"]{ font-weight:600; }
[data-testid="stTabs"] [aria-selected="true"]{ color:var(--accent); }
.empty-state{ border:1px dashed #cfd3e2; border-radius:18px; padding:2.6rem 1.5rem; text-align:center; background:var(--panel); }
.empty-state h3{ margin:.6rem 0 .3rem; color:var(--text); } .empty-state p{ color:var(--muted); margin:0 auto; max-width:560px; }
.role-badge{ display:inline-block; font-size:.72rem; font-weight:700; padding:.2rem .6rem; border-radius:999px;
  background:rgba(109,93,251,.10); color:#4f46e5; border:1px solid rgba(109,93,251,.35); margin-right:.4rem; }
.denied{ border:1px solid rgba(220,38,38,.35); background:rgba(220,38,38,.06); border-radius:14px; padding:1rem 1.2rem; color:var(--text); }
.cite{ display:inline-block; font-family:ui-monospace,monospace; font-size:.72rem; padding:.18rem .5rem; margin:.15rem .25rem .15rem 0;
  border-radius:8px; background:var(--card2); border:1px solid var(--line); color:#4b5263; }
[data-testid="stMetric"]{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:.7rem .9rem; }
[data-testid="stMetricLabel"]{ color:var(--muted); }
[data-testid="stVerticalBlockBorderWrapper"]{ border-radius:16px; }
</style>
"""

# ---- header: scoped CSS (.hdr ...) so it is safe both inside an iframe and inline in the page ----
HEADER_CSS = """
.hdr{display:flex;align-items:center;justify-content:space-between;gap:18px;flex-wrap:wrap;box-sizing:border-box;
 background:linear-gradient(135deg,rgba(109,93,251,.10),rgba(34,211,238,.07) 60%,rgba(168,85,247,.08));
 border:1px solid #e3e5ee;border-radius:18px;padding:16px 22px;margin:2px;color:#1f2330;
 font-family:"Source Sans Pro",-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.hdr .brand{display:flex;align-items:center;gap:16px}
.hdr h1{margin:0;padding:0;font-size:26px;line-height:1.18;font-weight:800;color:#5b4bf0;
 background:linear-gradient(135deg,#5b4bf0 0%,#a855f7 55%,#0ea5e9 100%);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.hdr .sub{color:#6b7280;font-size:14px;margin-top:4px}
.hdr .chips{display:flex;gap:6px;flex-wrap:wrap}.hdr .chips+.chips{margin-top:6px}
.hdr .chip{font-size:12px;padding:4px 11px;border-radius:999px;border:1px solid #dfe2ec;background:#fff;white-space:nowrap;color:#1f2330}
.hdr .ok:before,.hdr .warn:before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:6px}
.hdr .ok:before{background:#10b981}.hdr .warn:before{background:#f59e0b}
@media(max-width:700px){.hdr h1{font-size:20px}}
"""


def header_body(*, store: str, presidio: bool, llm: str, role: str, version: str = "") -> str:
    feats = "".join(f'<span class="chip">{t}</span>' for t in
                    ("RBAC", "AES-256 vault", "PDPA redaction", "Hash-chained audit"))
    status = "".join([
        f'<span class="chip ok">Vector store: {store}</span>',
        f'<span class="chip {"ok" if presidio else "warn"}">PII NER: {"Presidio" if presidio else "regex fallback"}</span>',
        f'<span class="chip ok">LLM: {llm}</span>',
        f'<span class="chip">Role: {role}</span>'] + ([f'<span class="chip">v{version}</span>'] if version else []))
    return flat(f"""
<div class="hdr"><div class="brand">{logo_svg(58)}<div>
<h1>Privacy-Preserving Enterprise<br>Document Intelligence</h1>
<div class="sub">Ask your documents anything. The AI only ever sees sanitized text.</div></div></div>
<div><div class="chips">{feats}</div><div class="chips">{status}</div></div></div>""")


def header_html(**kw) -> str:
    """Standalone document for the iframe."""
    return ('<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:transparent}'
            + HEADER_CSS + "</style></head><body>" + header_body(**kw) + "</body></html>")


def inject_css(st) -> None:
    st.markdown(flat(CSS), unsafe_allow_html=True)


def panel_brand(st) -> None:
    st.markdown(flat(
        f'<div class="panel-brand">{logo_svg(38)}<div><b>PPEDI</b><span>Private document intelligence</span></div></div>'),
        unsafe_allow_html=True)


def header(st, *, store: str, presidio: bool, llm: str, role: str, version: str = "", height: int = 170) -> None:
    """Preferred: isolated iframe. Fallback: single-line inline HTML (never indented, so never shown as code)."""
    kw = dict(store=store, presidio=presidio, llm=llm, role=role, version=version)
    try:
        import streamlit.components.v1 as components

        components.html(header_html(**kw), height=height)
    except Exception:
        st.markdown(flat(f"<style>{HEADER_CSS}</style>") + header_body(**kw), unsafe_allow_html=True)


def empty_state(st) -> None:
    st.markdown(flat(
        f'''<div class="empty-state">{logo_svg(64)}
<h3>Ask a question from the left panel</h3>
<p>Pick a role, optionally narrow the search to one document, then press <b>Ask privately</b>.
Try the same question as <b>Admin</b> and <b>Sales_Ops</b> to see role-checked re-hydration.</p></div>'''),
        unsafe_allow_html=True)


def role_badge(role: str) -> str:
    return f'<span class="role-badge">{role}</span>'


def cite_chips(ids: list[str]) -> str:
    return "".join(f'<span class="cite">{i}</span>' for i in ids) or '<span class="cite">n/a</span>'
