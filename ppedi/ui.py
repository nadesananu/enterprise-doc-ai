"""Streamlit look & feel: clean white 'creative-studio' layout (left control panel + canvas), logo, header.

All HTML handed to st.markdown is flattened to a single line first: Streamlit's markdown treats lines
indented by 4+ spaces as code blocks, which printed raw tags like <h1 class=...> on screen.
"""
from __future__ import annotations

def flat(html: str) -> str:
    """Remove newlines/indentation so markdown never sees an indented line or a blank line."""
    return "".join(line.strip() for line in html.splitlines())


# The logo is embedded here, so the app needs no extra files (no assets/ folder) to show it.
_LOGO_SVG_SRC = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64" role="img" aria-label="PPEDI logo"><defs><linearGradient id="pp-g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6D5DFB"/><stop offset="0.55" stop-color="#A855F7"/><stop offset="1" stop-color="#22D3EE"/></linearGradient></defs><rect width="64" height="64" rx="16" fill="url(#pp-g)"/><path d="M19 12h17l9 9v27a3 3 0 0 1-3 3H19a3 3 0 0 1-3-3V15a3 3 0 0 1 3-3z" fill="#fff" fill-opacity="0.96"/><path d="M36 12v9h9z" fill="#fff" fill-opacity="0.55"/><rect x="21" y="25" width="14" height="3" rx="1.5" fill="#6D5DFB" fill-opacity="0.45"/><rect x="21" y="31" width="18" height="3.4" rx="1.7" fill="#111827"/><rect x="21" y="37" width="11" height="3.4" rx="1.7" fill="#111827"/><rect x="21" y="43" width="15" height="3" rx="1.5" fill="#6D5DFB" fill-opacity="0.45"/><path d="M45 34l10 3.8v7.4c0 5.4-4.3 9.2-10 11.3-5.7-2.1-10-5.900-10-11.300v-7.400z" fill="#0F172A" stroke="#fff" stroke-width="2" stroke-linejoin="round"/><circle cx="45" cy="44" r="3" fill="#22D3EE"/><rect x="44.1" y="44.500" width="1.8" height="5" rx="0.9" fill="#22D3EE"/></svg>'
_LOGO_PNG_B64 = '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'


def logo_svg(size: int = 52) -> str:
    svg = _LOGO_SVG_SRC.replace('width="64" height="64"', f'width="{size}" height="{size}"', 1)
    return flat(svg.replace("pp-g", f"pp-g{size}"))  # unique gradient id per use


def page_icon():
    """Browser-tab icon: the PPEDI logo (PIL image), or a plain emoji if Pillow is somehow missing."""
    try:
        import base64
        import io

        from PIL import Image

        return Image.open(io.BytesIO(base64.b64decode(_LOGO_PNG_B64)))
    except Exception:
        return "🔒"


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
