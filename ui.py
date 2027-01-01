"""Streamlit look & feel: clean white 'creative-studio' layout (left control panel + canvas), logo, header.

All HTML handed to st.markdown is flattened to a single line first: Streamlit's markdown treats lines
indented by 4+ spaces as code blocks, which printed raw tags like <h1 class=...> on screen.
"""
from __future__ import annotations

def flat(html: str) -> str:
    """Remove newlines/indentation so markdown never sees an indented line or a blank line."""
    return " ".join(line.strip() for line in html.splitlines() if line.strip())


# The logo is embedded here, so the app needs no extra files (no assets/ folder) to show it.
_LOGO_SVG_SRC = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64" role="img" aria-label="PPEDI logo"><defs><linearGradient id="pp-g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6D5DFB"/><stop offset="0.55" stop-color="#A855F7"/><stop offset="1" stop-color="#22D3EE"/></linearGradient></defs><rect width="64" height="64" rx="16" fill="url(#pp-g)"/><path d="M19 12h17l9 9v27a3 3 0 0 1-3 3H19a3 3 0 0 1-3-3V15a3 3 0 0 1 3-3z" fill="#fff" fill-opacity="0.96"/><path d="M36 12v9h9z" fill="#fff" fill-opacity="0.55"/><rect x="21" y="25" width="14" height="3" rx="1.5" fill="#6D5DFB" fill-opacity="0.45"/><rect x="21" y="31" width="18" height="3.4" rx="1.7" fill="#111827"/><rect x="21" y="37" width="11" height="3.4" rx="1.7" fill="#111827"/><rect x="21" y="43" width="15" height="3" rx="1.5" fill="#6D5DFB" fill-opacity="0.45"/><path d="M45 34l10 3.8v7.4c0 5.4-4.3 9.2-10 11.3-5.7-2.1-10-5.900-10-11.300v-7.400z" fill="#0F172A" stroke="#fff" stroke-width="2" stroke-linejoin="round"/><circle cx="45" cy="44" r="3" fill="#22D3EE"/><rect x="44.1" y="44.500" width="1.8" height="5" rx="0.9" fill="#22D3EE"/></svg>'
_LOGO_PNG_B64 = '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'


def logo_svg(size: int = 52) -> str:
    svg = _LOGO_SVG_SRC.replace('width="64" height="64"', f'width="{size}" height="{size}"', 1)
    return flat(svg.replace("pp-g", f"pp-g{size}"))  # unique gradient id per use


def logo_img(size: int = 52) -> str:
    """The logo as <img src="data:image/png;base64,..."> - renders everywhere (markdown, iframe, any Streamlit version)."""
    return (f'<img src="data:image/png;base64,{_LOGO_PNG_B64}" width="{size}" height="{size}" '
            f'alt="PPEDI logo" style="display:block;border-radius:{round(size * 0.22)}px;flex:none">')


SHIELD = "\U0001F6E1\uFE0F"   # the shield emoji
_STYLE = "shield"               # "shield" (emoji logo) or "mark" (document+shield picture)


def set_logo_style(style: str) -> None:
    global _STYLE
    _STYLE = style if style in ("shield", "mark") else "shield"


def logo_html(size: int = 52) -> str:
    """The logo for headers / panels / empty state, in the active style."""
    if _STYLE == "mark":
        return logo_img(size)
    return (f'<span style="display:flex;align-items:center;justify-content:center;width:{size}px;height:{size}px;flex:none;'
            f'border-radius:{round(size * 0.26)}px;font-size:{round(size * 0.62)}px;line-height:1;'
            'background:linear-gradient(135deg,rgba(109,93,251,.16),rgba(34,211,238,.16));'
            f'border:1px solid rgba(109,93,251,.30)">{SHIELD}</span>')


def logo_image():
    """What st.logo() receives: an SVG string holding the shield emoji, or the PNG logo in 'mark' style."""
    if _STYLE == "shield":
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48">'
                f'<text x="24" y="26" font-size="38" text-anchor="middle" dominant-baseline="central">{SHIELD}</text></svg>')
    try:
        import base64
        import io

        from PIL import Image

        return Image.open(io.BytesIO(base64.b64decode(_LOGO_PNG_B64)))
    except Exception:
        return None


def page_icon():
    """Browser-tab icon: the shield emoji, or the PNG logo in 'mark' style."""
    if _STYLE == "shield":
        return SHIELD
    try:
        import base64
        import io

        from PIL import Image

        return Image.open(io.BytesIO(base64.b64decode(_LOGO_PNG_B64)))
    except Exception:
        return None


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
[data-testid="stTextArea"] textarea{ background:#fff !important; border:1px solid #cfd3e2 !important; border-radius:14px !important;
  color:var(--text) !important; font-size:1rem; }
[data-testid="stTextArea"] textarea:focus{ border-color:var(--accent) !important; box-shadow:0 0 0 1px var(--accent) !important; }
[data-testid="stBaseButton-secondary"]{ border-radius:999px; border:1px solid var(--line); background:#fff; font-size:.8rem; }
[data-testid="stBaseButton-secondary"]:hover{ border-color:var(--accent); color:var(--accent); }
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
<div class="hdr"><div class="brand">{logo_html(58)}<div>
<h1>Privacy-Preserving Enterprise<br>Document Intelligence</h1>
<div class="sub">Ask your documents anything. The AI only ever sees sanitized text.</div></div></div>
<div><div class="chips">{feats}</div><div class="chips">{status}</div></div></div>""")


def header_html(**kw) -> str:
    """Standalone document for the iframe."""
    return ('<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:transparent}'
            + HEADER_CSS + "</style></head><body>" + header_body(**kw) + "</body></html>")


_P0 = CSS.index('[data-testid="stSidebar"]{ background')
_P1 = CSS.index('button[data-testid="stBaseButton-primary"], .stButton')
_SIDEBAR_RULES = CSS[_P0:_P1]

RIGHT_EXTRA = """
[data-testid="stSidebar"]{ display:none !important; }
.st-key-panel{ border:1px solid var(--line) !important; border-radius:18px; padding:1rem 1.1rem 1.2rem !important;
  position:sticky; top:1rem; max-height:calc(100vh - 2rem); overflow-y:auto; }
"""


def css_for(panel_side: str = "right") -> str:
    """Control panel styling for the left sidebar, or for a right-hand card (container key='panel')."""
    if panel_side != "right":
        return CSS
    css = CSS.replace(_SIDEBAR_RULES, _SIDEBAR_RULES + _SIDEBAR_RULES.replace('[data-testid="stSidebar"]', ".st-key-panel"))
    return css.replace("</style>", RIGHT_EXTRA + "</style>")


def inject_css(st, panel_side: str = "right") -> None:
    st.markdown(flat(css_for(panel_side)), unsafe_allow_html=True)


def panel_brand(st) -> None:
    st.markdown(flat(
        f'<div class="panel-brand">{logo_html(38)}<div><b>PPEDI</b><span>Private document intelligence</span></div></div>'),
        unsafe_allow_html=True)


def header(st, *, store: str, presidio: bool, llm: str, role: str, version: str = "", height: int = 170) -> None:
    """Preferred: isolated iframe. Fallback: single-line inline HTML (never indented, so never shown as code)."""
    kw = dict(store=store, presidio=presidio, llm=llm, role=role, version=version)
    try:
        import streamlit.components.v1 as components

        components.html(header_html(**kw), height=height)
    except Exception:
        st.markdown(flat(f"<style>{HEADER_CSS}</style>") + header_body(**kw), unsafe_allow_html=True)


def empty_state(st, panel_side: str = "right") -> None:
    st.markdown(flat(
        f'''<div class="empty-state">{logo_html(64)}
<h3>Your answer will appear here</h3>
<p>Type a question in the box above, choose who is asking (and optionally one document) in the control panel on the {panel_side},
then press <b>Ask privately</b>.
Try the same question as <b>Admin</b> and <b>Sales_Ops</b> to see role-checked re-hydration.</p></div>'''),
        unsafe_allow_html=True)


def role_badge(role: str) -> str:
    return f'<span class="role-badge">{role}</span>'


def cite_chips(ids: list[str]) -> str:
    import html
    return "".join(f'<span class="cite">{html.escape(i)}</span>' for i in ids) or '<span class="cite">n/a</span>'
