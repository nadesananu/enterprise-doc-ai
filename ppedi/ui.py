"""Streamlit look & feel: dark 'creative-studio' layout (left control panel + canvas), logo, header."""
from __future__ import annotations

from pathlib import Path

LOGO_SVG = (Path(__file__).resolve().parent.parent / "assets" / "logo_mark.svg")


def logo_svg(size: int = 52) -> str:
    try:
        svg = LOGO_SVG.read_text()
    except OSError:  # keep the app alive if the asset is missing
        svg = '<svg viewBox="0 0 64 64"><rect width="64" height="64" rx="16" fill="#6D5DFB"/></svg>'
    svg = svg.replace('width="64" height="64"', f'width="{size}" height="{size}"', 1)
    return svg.replace("pp-g", f"pp-g{size}")  # unique gradient id per use


CSS = """
<style>
:root{
  --bg:#0f1014; --panel:#15161b; --card:#1b1d24; --card2:#20232b; --line:#2a2d37;
  --text:#e8eaf0; --muted:#9aa0ae; --accent:#8b7cff;
  --grad:linear-gradient(135deg,#6d5dfb 0%,#a855f7 55%,#22d3ee 100%);
}
html, body, [data-testid="stAppViewContainer"], .stApp{ background:var(--bg); color:var(--text); }
[data-testid="stHeader"]{ background:transparent; }
.block-container{ padding-top:1.1rem; padding-bottom:3rem; max-width:1280px; }
#MainMenu, footer{ visibility:hidden; }

/* ---------- LEFT CONTROL PANEL ---------- */
[data-testid="stSidebar"]{ background:var(--panel); border-right:1px solid var(--line); }
[data-testid="stSidebar"] > div:first-child{ padding-top:0.6rem; }
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3{ font-size:.8rem; letter-spacing:.08em;
  text-transform:uppercase; color:var(--muted); font-weight:600; margin:.9rem 0 .35rem; }
.panel-brand{ display:flex; align-items:center; gap:.65rem; padding:.2rem 0 .8rem; border-bottom:1px solid var(--line); margin-bottom:.4rem; }
.panel-brand b{ font-size:1.05rem; letter-spacing:.02em; }
.panel-brand span{ display:block; font-size:.7rem; color:var(--muted); }
[data-testid="stSidebar"] textarea, [data-testid="stSidebar"] input,
[data-testid="stSidebar"] [data-baseweb="select"] > div{ background:var(--card) !important; border:1px solid var(--line) !important;
  border-radius:12px !important; color:var(--text) !important; }
[data-testid="stSidebar"] textarea:focus{ border-color:var(--accent) !important; box-shadow:0 0 0 1px var(--accent) !important; }
[data-testid="stSidebar"] [data-testid="stExpander"]{ background:var(--card); border:1px solid var(--line); border-radius:12px; }
[data-testid="stSidebar"] [data-testid="stExpander"] summary{ font-weight:600; }
[data-testid="stSidebar"] .stButton > button{ background:var(--card2); border:1px solid var(--line); color:var(--text);
  border-radius:999px; font-size:.78rem; padding:.25rem .8rem; }
[data-testid="stSidebar"] .stButton > button:hover{ border-color:var(--accent); color:#fff; }

/* the big gradient action button (like a 'Generate' button) */
button[data-testid="stBaseButton-primary"], .stButton > button[kind="primary"]{
  background:var(--grad) !important; border:0 !important; color:#fff !important; font-weight:700 !important;
  border-radius:999px !important; padding:.65rem 1rem !important; box-shadow:0 6px 22px rgba(124,92,255,.35); }
button[data-testid="stBaseButton-primary"]:hover{ filter:brightness(1.08); }

/* ---------- HEADER ---------- */
.ppedi-header{ display:flex; align-items:center; justify-content:space-between; gap:1.2rem; flex-wrap:wrap;
  background:linear-gradient(135deg,rgba(109,93,251,.18),rgba(34,211,238,.08) 60%,rgba(168,85,247,.12));
  border:1px solid var(--line); border-radius:18px; padding:1rem 1.3rem; margin-bottom:1rem; }
.ppedi-brand{ display:flex; align-items:center; gap:1rem; }
.ppedi-title{ font-size:1.55rem; font-weight:800; line-height:1.15; margin:0;
  background:var(--grad); -webkit-background-clip:text; background-clip:text; color:transparent; }
.ppedi-sub{ color:var(--muted); font-size:.88rem; margin-top:.15rem; }
.chips{ display:flex; gap:.4rem; flex-wrap:wrap; }
.chip{ font-size:.72rem; padding:.28rem .65rem; border-radius:999px; border:1px solid var(--line); background:rgba(255,255,255,.04);
  color:var(--text); white-space:nowrap; }
.chip.ok::before{ content:""; display:inline-block; width:7px; height:7px; border-radius:50%; background:#34d399; margin-right:.4rem; }
.chip.warn::before{ content:""; display:inline-block; width:7px; height:7px; border-radius:50%; background:#fbbf24; margin-right:.4rem; }

/* ---------- CANVAS ---------- */
button[data-baseweb="tab"]{ font-weight:600; }
[data-testid="stTabs"] [aria-selected="true"]{ color:#fff; }
.empty-state{ border:1px dashed var(--line); border-radius:18px; padding:2.6rem 1.5rem; text-align:center; background:var(--card); }
.empty-state h3{ margin:.6rem 0 .3rem; } .empty-state p{ color:var(--muted); margin:0 auto; max-width:560px; }
.role-badge{ display:inline-block; font-size:.72rem; font-weight:700; padding:.2rem .6rem; border-radius:999px;
  background:rgba(139,124,255,.16); color:#c9c2ff; border:1px solid rgba(139,124,255,.4); margin-right:.4rem; }
.denied{ border:1px solid rgba(248,113,113,.5); background:rgba(248,113,113,.08); border-radius:14px; padding:1rem 1.2rem; }
.cite{ display:inline-block; font-family:ui-monospace,monospace; font-size:.72rem; padding:.18rem .5rem; margin:.15rem .25rem .15rem 0;
  border-radius:8px; background:var(--card2); border:1px solid var(--line); color:#c7cbd6; }
[data-testid="stMetric"]{ background:var(--card); border:1px solid var(--line); border-radius:14px; padding:.7rem .9rem; }
[data-testid="stMetricLabel"]{ color:var(--muted); }
[data-testid="stVerticalBlockBorderWrapper"]{ border-radius:16px; }
</style>
"""


def inject_css(st) -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def panel_brand(st) -> None:
    st.markdown(
        f'<div class="panel-brand">{logo_svg(38)}<div><b>PPEDI</b><span>Private document intelligence</span></div></div>',
        unsafe_allow_html=True)


def header(st, *, store: str, presidio: bool, llm: str, role: str) -> None:
    chips = [
        f'<span class="chip ok">Vector store: {store}</span>',
        f'<span class="chip {"ok" if presidio else "warn"}">PII NER: {"Presidio" if presidio else "regex fallback"}</span>',
        f'<span class="chip ok">LLM: {llm}</span>',
        f'<span class="chip">Role: {role}</span>',
    ]
    feats = ['<span class="chip">RBAC</span>', '<span class="chip">AES-256 vault</span>',
             '<span class="chip">PDPA redaction</span>', '<span class="chip">Hash-chained audit</span>']
    st.markdown(
        f'''<div class="ppedi-header">
  <div class="ppedi-brand">{logo_svg(58)}
    <div><h1 class="ppedi-title">Privacy-Preserving Enterprise<br>Document Intelligence</h1>
    <div class="ppedi-sub">Ask your documents anything. The AI only ever sees sanitized text.</div></div>
  </div>
  <div><div class="chips">{"".join(feats)}</div><div class="chips" style="margin-top:.4rem">{"".join(chips)}</div></div>
</div>''', unsafe_allow_html=True)


def empty_state(st) -> None:
    st.markdown(
        f'''<div class="empty-state">{logo_svg(64)}
<h3>Ask a question from the left panel</h3>
<p>Pick a role, optionally narrow the search to one document, then press <b>Ask privately</b>.
Try the same question as <b>Admin</b> and <b>Sales_Ops</b> to see role-checked re-hydration.</p></div>''',
        unsafe_allow_html=True)


def role_badge(role: str) -> str:
    return f'<span class="role-badge">{role}</span>'


def cite_chips(ids: list[str]) -> str:
    return "".join(f'<span class="cite">{i}</span>' for i in ids) or '<span class="cite">n/a</span>'
