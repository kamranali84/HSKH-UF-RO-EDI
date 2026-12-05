"""
UFROEDI - integrated UF / RO / EDI water-treatment design suite
================================================================
One entry point for the three HSKH calculators:

    1. UF   - HSKH Ultrafiltration Design   (project files .uff  in UltraPRO_Projects)
    2. RO   - HSKH RO Calculator            (project files .ro   in HSKH_RO_Projects)
    3. EDI  - HSKH EDI Calculator           (project files .edi  in HSKH_EDI_Projects)

Run:   streamlit run UFROEDI.py

How it works
------------
* The dashboard (bluish-grey gradient) shows the last project of every app, the UF -> RO -> EDI train,
  hand-off checks and a list of recent projects.
* The apps are NOT modified.  Their code is read from the three app files that sit next to this file
  (found automatically by their `APP_TITLE = "..."` line, any file name works, or set APP_FILES below),
  and each app runs in its own namespace.
* Session state is kept separate per app: when you leave an app its inputs are parked, when you come
  back they are restored.  Project folders stay exactly as before (created next to this file).
* Local helper modules the UF app needs (water_chemistry.py, ultrapro_ui.py) must stay next to this file
  (unless this file is a bundle: then they are embedded).

Combined report
---------------
The 'Report' tab builds ONE professional PDF for UF + RO + EDI (cover, contents, executive summary, mass balance,
water quality along the train, energy / chemicals, the three detailed design reports, limitations and sign-off).

Single file
-----------
Dashboard -> "Files & single-file bundle" -> Build.  This writes UFROEDI_bundle.py with the code of the three apps
AND of the helper modules (water_chemistry.py, ultrapro_ui.py) embedded: one self-contained file.
"""
import builtins
import copy
import hashlib
import io
import json
import linecache
import re
import shutil
import sys
import types
from contextlib import contextmanager
from datetime import datetime
from html import escape as hesc
from pathlib import Path

import streamlit as st

HUB_TITLE = "HSKH UF-RO-EDI"
HERE = Path(__file__).resolve().parent
HUB_NAME = Path(__file__).name

UI_ZOOM = 0.75   # page scale for the dashboard, the navigation bar and all three apps (0.75 = 75 %)

# must be the first Streamlit command; the apps' own set_page_config calls are switched off while they run
st.set_page_config(page_title=HUB_TITLE, page_icon="💧", layout="wide", initial_sidebar_state="expanded")
ss = st.session_state

# =====================================================
# SETTINGS
# =====================================================
# Optional: force the file names of the three apps (relative to this file).  Empty = find them automatically.
APP_FILES = {"uf": "", "ro": "", "edi": ""}
# Filled by the "Single-file bundle" button (do not edit this line by hand).
EMBEDDED_SOURCES = {
    "uf": r'''import hashlib
import json
import math
import re
from contextlib import contextmanager
from datetime import datetime
from html import escape as hesc
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

# =====================================================
# STREAMLIT PAGE CONFIGURATION
# Must be called once, before any other st.* command
# =====================================================
APP_TITLE = "HSKH Ultrafiltration Design"

st.set_page_config(
    page_title=APP_TITLE,
    page_icon="💧",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Local project modules
from ultrapro_ui import vendor_selector, rack_rules
import water_chemistry as chem

# Check that water_chemistry.py is up to date
_missing = [
    f
    for f in ("analyze", "auto_balance", "cleaning_demand")
    if not hasattr(chem, f)
]

if _missing:
    st.error(
        f"water_chemistry.py is out of date "
        f"(missing: {', '.join(_missing)}). "
        f"Replace it with the latest water_chemistry.py, "
        f"then restart Streamlit. File in use: {chem.__file__}"
    )
    st.stop()

ss = st.session_state

# =====================================================
# APP SETTINGS
# =====================================================
APP_WIDTH_VW = 75                                               # content width, % of screen
PROJECT_DIR = Path(__file__).resolve().parent / "UltraPRO_Projects"
AUTOLOAD_LAST = True                                            # re-open last project at start-up
NO_SAVE_PREFIX = ("_", "ui_", "FormSubmitter", "nav", "w_")           # keys never written to project files

MAIN_TABS = ["📁 Projects", "🧩 System Design", "💧 Feed", "🔷 UF", "📄 Report"]
UF_TABS = ["📐 Design", "⚙️ Configuration", "🔄 Backwash", "🧪 CEB", "🧼 CIP", "🛠 Additional Settings"]


# =====================================================
# LOOK & FEEL  (light blue / metallic grey / silver gradient page, light grey gradient boxes with black boundaries)
# =====================================================
def apply_layout_css():
    # tab-style navigation buttons (top tabs + sidebar tabs): white tabs, black outline, violet active tab
    nav_css = ""
    for scope in (".st-key-topnav", ".st-key-sidenav"):
        nav_css += f"""
    {scope} button[kind="secondary"], {scope} button[data-testid="stBaseButton-secondary"] {{
        background:#E3E5E8 !important; border:1px solid #000000 !important; box-shadow:none !important;
    }}
    {scope} button[kind="secondary"] *, {scope} button[data-testid="stBaseButton-secondary"] * {{
        color:#111111 !important; font-weight:700 !important;
    }}
    {scope} button[kind="secondary"]:hover, {scope} button[data-testid="stBaseButton-secondary"]:hover {{
        background:#CFD3D8 !important; border-color:#000000 !important;
    }}
    {scope} button[kind="primary"], {scope} button[data-testid="stBaseButton-primary"] {{
        background:linear-gradient(180deg,#CDD1D6,#A9B0B8) !important; border:1px solid #000000 !important;
        box-shadow:0 3px 8px rgba(0,0,0,.5) !important;
    }}
    {scope} button[kind="primary"] *, {scope} button[data-testid="stBaseButton-primary"] * {{
        color:#111111 !important; font-weight:800 !important;
    }}
    {scope} button {{ font-size:15px; padding:.55rem .8rem; border-radius:10px; }}
    """
    css = """
    <style>
    :root { color-scheme: light; }
    #MainMenu, footer { visibility: hidden; }
    [data-testid="stHeader"] { background: transparent; }

    /* ---------- light blue / metallic grey / silver gradient background (full page) ---------- */
    .stApp {
        background:
            linear-gradient(135deg, #DCEEFB 0%, #C5D3E0 22%, #AEB8C4 42%, #D9DEE4 60%, #B7C1CC 80%, #E3EBF3 100%) fixed;
        color:#111111;
    }
    [data-testid="stAppViewContainer"], [data-testid="stMain"], section.main { background: transparent !important; }
    .block-container {
        max-width: __W__vw !important; padding: 0 0 3rem 0 !important; background: transparent;
        margin-top: 0 !important;
    }
    @media (max-width: 1200px) { .block-container { max-width: 96vw !important; } }

    /* Streamlit's markdown container has a negative bottom margin; this padding stops
       the next element from overlapping our custom HTML blocks */
    .mdw { padding-bottom: 1rem; }

    /* the element that only holds this CSS is invisible but still adds a flex gap above the title */
    [data-testid="stElementContainer"]:has(style), .element-container:has(style) {
        display: none !important;
    }

    /* ---------- title stays fixed at the top while scrolling ---------- */
    [data-testid="stToolbar"], [data-testid="stDecoration"] { visibility: hidden; }
    [data-testid="stElementContainer"]:has(.hdr), .element-container:has(.hdr) {
        position: sticky; top: 0; z-index: 999;
        background: rgba(222,232,243,.96); backdrop-filter: blur(6px);
        box-shadow: 0 4px 10px rgba(40,60,90,.28); border-radius: 0 0 12px 12px;
        padding: 8px 10px 0 10px; margin-top: 0;
    }

    /* ---------- big title band ---------- */
    .hdr { display:flex; justify-content:space-between; align-items:flex-end; gap:16px;
           padding: 6px 4px 12px 4px; border-bottom: 3px solid #7658CC; }
    .hdr-title { font-size: 28px; font-weight: 900; color:#2A1559; letter-spacing:.5px; line-height:1.05; }
    .hdr-sub { color:#5B3FB5; font-size:11px; letter-spacing:2.5px; text-transform:uppercase;
               margin-top:4px; font-weight:700; }
    .hdr-right { display:flex; flex-direction:column; align-items:flex-end; gap:6px; }
    .chip { background:#fff; border:1px solid #000; color:#111; padding:4px 12px;
            border-radius:999px; font-size:12.5px; font-weight:700; white-space:nowrap; }
    .chip.ok { background:#E3E5E8; }
    .page-h { color:#2A1559; font-size:22px; font-weight:800; margin: 4px 2px 0 2px; letter-spacing:.3px; }

    /* ---------- white cards, black boundary ---------- */
    [class*="st-key-card_"] {
        background:linear-gradient(135deg,#FFFFFF 0%,#F1F2F4 55%,#DADDE1 100%); border:2px solid #000000; border-radius:12px;
        padding: 12px 18px 14px 18px; box-shadow: 0 4px 14px rgba(0,0,0,.20);
        margin-bottom: .35rem; gap: .55rem; color:#1B1B1B;
    }
    [class*="st-key-pcard_"] {
        background:#F4F5F7; border:1px solid #000000; border-radius:10px; padding: 10px 14px; gap:.45rem;
    }
    [class*="st-key-pcard_"]:hover { box-shadow:0 3px 10px rgba(0,0,0,.35); }
    .card-title { font-weight:800; color:#111111; font-size:15px; letter-spacing:.3px; line-height:1.3;
                  border-bottom:2px solid #000000; padding-bottom:5px; }
    .sub { font-weight:800; color:#5B3FB5; font-size:12px; text-transform:uppercase; letter-spacing:.7px;
           line-height:1.3; margin-top:4px; }
    .pname { font-weight:800; color:#111111; font-size:15px; line-height:1.35; }
    .pmeta { color:#4A4A4A; font-size:12px; line-height:1.45; }

    /* ---------- small "automatic data" tiles (equal-size grid), black outline ---------- */
    .tiles { display:grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap:8px; }
    .tile { background:#F4F5F7; border:1px solid #000000; border-left:5px solid #7B838D;
            border-radius:8px; padding:5px 10px; min-width:0; min-height:46px; }
    .tile .t-l { font-size:10px; color:#4A4A4A; text-transform:uppercase; letter-spacing:.5px; line-height:1.3; }
    .tile .t-v { font-size:14px; font-weight:800; color:#111111; line-height:1.3; overflow-wrap:anywhere; }
    .tile.warn { border-left-color:#E08A00; background:#FFF7E8; }
    .tile.bad  { border-left-color:#C62828; background:#FDECEC; }
    .tile.good { border-left-color:#1B8F5A; background:#E6F6EC; }

    /* ---------- design-check rows & header chips ---------- */
    .chk { padding:6px 10px; border:1px solid #000000; border-left-width:5px; border-radius:6px; margin-bottom:5px;
           font-size:13px; line-height:1.4; }
    .chk.ok   { background:#E6F6EC; border-left-color:#1B8F5A; color:#1B4D34; }
    .chk.warn { background:#FFF7E8; border-left-color:#E08A00; color:#6B4A00; }
    .chk.bad  { background:#FDECEC; border-left-color:#C62828; color:#7A1F1F; }
    .chk.info { background:#F4F5F7; border-left-color:#7B838D; color:#111111; }
    .chip.dgood { background:#E6F6EC; color:#1B4D34; }
    .chip.dwarn { background:#FFF7E8; color:#6B4A00; }
    .chip.dbad  { background:#FDECEC; color:#7A1F1F; }

    /* ---------- text stays dark inside the white boxes (even if Streamlit is in dark mode) ---------- */
    [class*="st-key-card_"] p, [class*="st-key-card_"] li, [class*="st-key-card_"] label,
    [class*="st-key-card_"] [data-testid="stMarkdownContainer"], [class*="st-key-card_"] [data-testid="stCheckbox"] span,
    [class*="st-key-card_"] [data-testid="stRadio"] span, [class*="st-key-card_"] [data-testid="stToggle"] span { color:#1B1B1B !important; }
    [data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label { font-size:12.5px; font-weight:700; color:#1B1B1B !important; margin-bottom:0; }
    .stCaption, [data-testid="stCaptionContainer"] { color:#4A4A4A !important; }

    /* ---------- inputs: white, black boundary; calculated / disabled: grey ---------- */
    [data-testid="stTextInputRootElement"], [data-testid="stNumberInputContainer"], [data-testid="stTextAreaRootElement"],
    div[data-baseweb="input"], div[data-baseweb="textarea"], div[data-baseweb="select"] > div {
        background:#FFFFFF !important; background-color:#FFFFFF !important; border:1px solid #000000 !important; border-radius:6px !important; }
    div[data-baseweb="base-input"], div[data-baseweb="base-input"] > div { background:transparent !important; background-color:transparent !important; }
    input, textarea { background-color:#FFFFFF !important; color:#111111 !important; -webkit-text-fill-color:#111111 !important; caret-color:#111111; }
    div[data-baseweb="select"] div, div[data-baseweb="select"] span, div[data-baseweb="select"] input {
        background-color:#FFFFFF !important; color:#111111 !important; -webkit-text-fill-color:#111111 !important; }
    div[data-baseweb="select"] svg { fill:#111111 !important; }
    input:disabled, textarea:disabled { background-color:#E6E6E6 !important; -webkit-text-fill-color:#555555 !important; color:#555555 !important; }
    div[data-baseweb="input"]:has(input:disabled), [data-testid="stNumberInputContainer"]:has(input:disabled) {
        background:#E6E6E6 !important; background-color:#E6E6E6 !important; }
    div[data-baseweb="select"]:has([aria-disabled="true"]) div { background-color:#E6E6E6 !important; }
    [data-testid="stNumberInput"] button { background-color:#FFFFFF !important; color:#111111 !important; border-color:#000000 !important; }
    [data-testid="stNumberInput"] button svg { fill:#111111 !important; }
    [data-testid="stFileUploaderDropzone"] { background-color:#FFFFFF !important; border:1px dashed #000000 !important; }
    [data-testid="stFileUploaderDropzone"] * { color:#111111 !important; }
    [data-testid="stFileUploaderDropzone"] button { background-color:#E6E6E6 !important; border:1px solid #000000 !important; }
    [data-testid="stNumberInput"] input, [data-testid="stTextInput"] input { font-size:13.5px; padding:.28rem .55rem; }
    [data-testid="stNumberInput"] > div > div, [data-testid="stTextInput"] > div > div { min-height: 2.05rem; }
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div { min-height:2.05rem; font-size:13.5px; }
    [data-testid="stAlert"] { padding: .45rem .8rem; font-size: 13px; border:1px solid #000000; border-radius:8px; }

    /* ---------- buttons ---------- */
    .stButton button, .stDownloadButton button {
        background: linear-gradient(180deg,#F0F1F3,#D2D6DB); color:#1B1B1B; border:1px solid #000000; border-radius:8px;
        font-weight:700; width:100%; padding:.35rem .8rem;
    }
    .stButton button p, .stDownloadButton button p { color:#1B1B1B !important; }
    .stButton button:hover, .stDownloadButton button:hover { background:#C3C8CE; color:#1B1B1B; }
    .stButton button:disabled { background:#E3E5E8; color:#7A7F87; border-color:#000000; }

    /* ---------- read-only tables (light HTML, black grid) ---------- */
    [data-testid="stDataFrame"], [data-testid="stDataEditor"] { border:1px solid #000000; border-radius:6px; }
    .htbl-wrap { overflow-x:auto; border:1px solid #000000; border-radius:6px; background:#FFFFFF; }
    table.htbl { border-collapse:collapse; width:100%; font-size:12.5px; color:#111111; }
    table.htbl th { background:#E3E5E8; color:#111111; text-align:left; padding:6px 10px; font-weight:700; white-space:nowrap; border:1px solid #000000; }
    table.htbl td { padding:5px 10px; border:1px solid #000000; color:#111111; background:#FFFFFF; }
    table.htbl tr:nth-child(even) td { background:#F3F4F6; }

    /* ---------- sidebar (UF tabs): light blue / metallic silver gradient ---------- */
    [data-testid="stSidebar"] {
        background: linear-gradient(190deg, #E4F1FB 0%, #C3CFDB 45%, #A9B4C1 75%, #D3DAE2 100%);
        border-right: 2px solid #000000;
    }
    [data-testid="stSidebar"] * { color:#1B1B1B; }
    .sb-brand { font-size:22px; font-weight:900; letter-spacing:.5px; line-height:1.1; padding:4px 2px 10px 2px;
                border-bottom:2px solid #7658CC; color:#2A1559; }
    .sb-brand small { display:block; font-size:11px; font-weight:700; letter-spacing:2px; color:#5B3FB5;
                      text-transform:uppercase; margin-top:3px; }
    .sb-h { font-size:11px; letter-spacing:2px; font-weight:800; color:#5B3FB5; margin:6px 0 0 2px; text-transform:uppercase; }
    .sb-row { display:flex; justify-content:space-between; gap:8px; font-size:12.5px; padding:5px 8px; margin-bottom:4px;
              background:#fff; border:1px solid #000; border-radius:6px; }
    .sb-row, .sb-row * { color:#111111 !important; }
    .sb-row b { text-align:right; overflow-wrap:anywhere; }
    .sb-status { font-size:12px; background:#fff; border:1px solid #000; border-radius:8px; padding:6px 10px; }
    .sb-status, .sb-status * { color:#111111 !important; }
    .st-key-sidenav button { justify-content:flex-start; text-align:left; }
    </style>
    """.replace("__W__", str(APP_WIDTH_VW))
    st.markdown(css + "<style>" + nav_css + "</style>", unsafe_allow_html=True)

apply_layout_css()

AUTO_WRITE_THEME = True       # create .streamlit/config.toml (light theme) where you start Streamlit, if it has no [theme]
THEME_TOML = """[theme]
base = "light"
primaryColor = "#6D4FC2"
backgroundColor = "#FFFFFF"
secondaryBackgroundColor = "#F2F2F2"
textColor = "#111111"
"""


def _ensure_light_theme():
    try:
        cfg = Path.cwd() / ".streamlit" / "config.toml"
        old = cfg.read_text(encoding="utf-8") if cfg.exists() else ""
        if "[theme]" in old:
            return False
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(old + ("\n" if old else "") + THEME_TOML, encoding="utf-8")
        return True
    except OSError:
        return False


if AUTO_WRITE_THEME and "_theme_checked" not in st.session_state:
    st.session_state["_theme_checked"] = True
    if _ensure_light_theme():
        st.session_state["_theme_note"] = True


# =====================================================
# UI HELPERS
# =====================================================
_CARD_N = [0]
_FLOW_PH = [None]          # placeholder for the process-flow diagram shown under each page title


def md(html):
    """Custom HTML block. The bottom padding (.mdw) stops Streamlit's negative markdown margin
    from pulling the next element on top of it."""
    st.markdown(f'<div class="mdw">{html}</div>', unsafe_allow_html=True)


@contextmanager
def card(title=None, icon="", prefix="card"):
    """Bordered white box (WAVE PRO style panel)."""
    _CARD_N[0] += 1
    try:
        box = st.container(key=f"{prefix}_{_CARD_N[0]}")
    except TypeError:                       # very old Streamlit: no keyed containers
        box = st.container()
    with box:
        if title:
            md(f'<div class="card-title">{icon} {hesc(title)}</div>')
        yield


def sub(text):
    md(f'<div class="sub">{hesc(text)}</div>')


def page_title(text):
    """Page heading. Also reserves a slot for the process-flow diagram (filled at the end of the run,
    so it always shows the latest numbers). The System Design page has its own full diagram."""
    md(f'<div class="page-h">{hesc(text)}</div>')
    _FLOW_PH[0] = st.empty() if ss.get("nav_main", "").endswith("UF") else None   # flow diagram on the UF tab only


def tiles(items):
    """Small read-only boxes for automatically calculated data.
    items: (label, value) or (label, value, 'warn'|'bad'|'good')."""
    html = ['<div class="tiles">']
    for it in items:
        cls = f" {it[2]}" if len(it) > 2 else ""
        html.append(f'<div class="tile{cls}"><div class="t-l">{hesc(str(it[0]))}</div>'
                    f'<div class="t-v">{hesc(str(it[1]))}</div></div>')
    html.append("</div>")
    md("".join(html))


def _num(x):
    s = f"{x:,.3f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def show_df(df, **kw):
    """Read-only table as light HTML with a black grid (readable whatever the Streamlit theme)."""
    html = df.to_html(index=False, escape=True, classes="htbl", border=0, na_rep="", justify="left", float_format=_num)
    html = re.sub(r"\s*\n\s*", "", html)
    st.markdown(f'<div class="htbl-wrap">{html}</div>', unsafe_allow_html=True)


def fmt(v, d=1, unit=""):
    try:
        s = f"{float(v):,.{d}f}"
    except (TypeError, ValueError):
        s = str(v)
    return f"{s} {unit}".strip()


# =====================================================
# AUTO-SAVE ENGINE
# Every input is created through the w_* helpers (see "widget helpers" below): each value is stored
# in a permanent data key, so nothing is lost when you change tabs - no Save buttons.
# =====================================================
if "_saved" not in ss:
    ss["_saved"] = {}
SAVED = ss["_saved"]


def _is_saved_key(k):
    return isinstance(k, str) and not k.startswith(NO_SAVE_PREFIX)


def _safe_name(name):
    s = re.sub(r"[^\w\- ]+", "", str(name)).strip().replace(" ", "_")
    return s or "Project"


def _default_project_name():
    return "Project_" + datetime.now().strftime("%Y%m%d_%H%M")


def collect_project():
    data = {k: v for k, v in SAVED.items() if _is_saved_key(k)}
    for k, v in ss.items():
        if _is_saved_key(k):
            data[k] = v
    clean = {}
    for k, v in data.items():
        try:
            json.dumps(v)
            clean[k] = v
        except (TypeError, ValueError):
            pass
    return clean


def project_json():
    body = collect_project()
    body["_meta"] = {"app": APP_TITLE, "version": 3,
                     "saved_at": datetime.now().isoformat(timespec="seconds")}
    return json.dumps(body, indent=2, default=str)


def load_project_data(data, clear=True):
    if clear:
        for k in list(ss.keys()):
            if _is_saved_key(k):
                del ss[k]
        for k in [k for k in SAVED if _is_saved_key(k)]:
            del SAVED[k]
    for k, v in data.items():
        if _is_saved_key(k):
            ss[k] = v
            SAVED[k] = v


def project_path(name=None):
    n = _safe_name(name or ss.get("project_name") or _default_project_name())
    return PROJECT_DIR / n / f"{n}.uff"


def _write_last(rel):
    try:
        PROJECT_DIR.mkdir(parents=True, exist_ok=True)
        (PROJECT_DIR / ".last_project").write_text(rel, encoding="utf-8")
    except OSError:
        pass


def save_to_disk():
    """Write to UltraPRO_Projects/<name>/<name>.uff (folder is created automatically)."""
    try:
        path = project_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(project_json(), encoding="utf-8")
        _write_last(str(path.relative_to(PROJECT_DIR)).replace("\\", "/"))
        ss["_last_path"] = str(path)
        ss["_last_saved_at"] = datetime.now().strftime("%H:%M:%S")
        ss["_disk_error"] = ""
        return path
    except OSError as e:
        ss["_disk_error"] = str(e)
        return None


@st.cache_data(show_spinner=False)
def _project_meta(path_str, mtime):
    try:
        d = json.loads(Path(path_str).read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {"name": d.get("project_name", ""), "client": d.get("pi_client", ""),
            "flow": d.get("uf_feed_flow"), "modules": d.get("total_modules"),
            "vendor": d.get("uf_vendor_saved", ""), "module": d.get("selected_module", "")}


def list_projects():
    out = []
    try:
        for p in PROJECT_DIR.glob("*/*.uff"):
            mt = p.stat().st_mtime
            meta = _project_meta(str(p), mt)
            out.append({"rel": str(p.relative_to(PROJECT_DIR)).replace("\\", "/"), "mtime": mt,
                        "name": meta.get("name") or p.stem, **{k: meta.get(k) for k in
                        ("client", "flow", "modules", "vendor", "module")}})
    except OSError:
        return []
    return sorted(out, key=lambda x: x["mtime"], reverse=True)


def _ago(ts):
    s = max(0, datetime.now().timestamp() - ts)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    if s < 2592000:
        return f"{int(s // 86400)} days ago"
    return f"{int(s // 2592000)} months ago"


# ---- callbacks (run before the script, so they may change widget state) ----
def _cb_new():
    load_project_data({}, clear=True)
    name = _default_project_name()
    ss["project_name"] = name
    SAVED["project_name"] = name
    ss["nav_main"] = MAIN_TABS[0]
    ss["_flash"] = ("success", "New project created - it gets its own folder automatically.")


def _cb_open_path(rel):
    try:
        data = json.loads((PROJECT_DIR / rel).read_text(encoding="utf-8"))
        load_project_data(data)
        if not ss.get("project_name"):
            ss["project_name"] = SAVED["project_name"] = Path(rel).stem
        _write_last(rel)
        ss["nav_main"] = MAIN_TABS[1]
        ss["_flash"] = ("success", f"Opened project: {rel}")
    except Exception as e:
        ss["_flash"] = ("error", f"Could not open project: {e}")


def _cb_upload():
    f = ss.get("ui_upload")
    if f is None:
        return
    try:
        load_project_data(json.loads(f.getvalue().decode("utf-8")))
        if not ss.get("project_name"):
            ss["project_name"] = SAVED["project_name"] = Path(f.name).stem
        ss["nav_main"] = MAIN_TABS[1]
        ss["_flash"] = ("success", f"Loaded project file: {f.name}")
    except Exception as e:
        ss["_flash"] = ("error", f"Invalid project file: {e}")


# ---- start-up: re-open the last project, then restore saved widget values ----
if "_booted" not in ss:
    ss["_booted"] = True
    if AUTOLOAD_LAST:
        try:
            rel = (PROJECT_DIR / ".last_project").read_text(encoding="utf-8").strip()
            load_project_data(json.loads((PROJECT_DIR / rel).read_text(encoding="utf-8")), clear=False)
        except Exception:
            pass

for _k, _v in SAVED.items():
    if _k not in ss:
        ss[_k] = _v


# ---- widget helpers (use these instead of st.number_input etc.) ----
# Every value lives in a plain "data key" ss[key] (mirrored in SAVED) that is NEVER a widget key,
# so Streamlit can't clean it up when you leave a page or bring back an old default.
# The widget itself uses the key "w_<key>": it is refreshed from the data key on every run
# and writes back through on_change, which Streamlit runs before the page is re-drawn - so even a
# value typed just before clicking another tab is kept.
def _sync(key, wkey):
    ss[key] = ss[wkey]
    SAVED[key] = ss[wkey]


def _stored(key, default):
    return ss[key] if key in ss else SAVED.get(key, default)


def _prepare(key, cur):
    wkey = "w_" + key
    ss[key] = cur
    SAVED[key] = cur
    ss[wkey] = cur
    return wkey


def w_number(label, key, default=0.0, **kw):
    cur = _stored(key, default)
    is_int = isinstance(default, int) and not isinstance(default, bool)
    try:
        cur = int(cur) if is_int else float(cur)
    except (TypeError, ValueError):
        cur = default
    if kw.get("min_value") is not None:
        cur = max(cur, type(cur)(kw["min_value"]))
    if kw.get("max_value") is not None:
        cur = min(cur, type(cur)(kw["max_value"]))
    wkey = _prepare(key, cur)
    return st.number_input(label, key=wkey, on_change=_sync, args=(key, wkey), **kw)


def _w(fn, label, key, default, *pos, **kw):
    wkey = _prepare(key, _stored(key, default))
    return fn(label, *pos, key=wkey, on_change=_sync, args=(key, wkey), **kw)


def _choice(fn, label, options, key, default, **kw):
    options = list(options)
    if default is None or default not in options:
        default = options[0]
    cur = _stored(key, default)
    if cur not in options:
        cur = default
    wkey = _prepare(key, cur)
    return fn(label, options, key=wkey, on_change=_sync, args=(key, wkey), **kw)


def w_select(label, options, key, default=None, **kw):
    return _choice(st.selectbox, label, options, key, default, **kw)


def w_radio(label, options, key, default=None, **kw):
    return _choice(st.radio, label, options, key, default, **kw)


def w_check(label, key, default=False, **kw):
    return _w(st.checkbox, label, key, default, **kw)


def w_toggle(label, key, default=False, **kw):
    return _w(st.toggle, label, key, default, **kw)


def w_text(label, key, default="", **kw):
    return _w(st.text_input, label, key, default, **kw)


def w_area(label, key, default="", **kw):
    return _w(st.text_area, label, key, default, **kw)


# =====================================================
# CHEMISTRY HELPERS
# =====================================================
def _fraction(pka, ph):
    return 1 / (1 + 10 ** (pka - ph))


def borate_alkalinity(boron_mgl, ph):
    return boron_mgl * _fraction(9.24, ph) / 10.81


def silica_alkalinity(silica_mgl, ph):
    return silica_mgl * _fraction(9.8, ph) / 60.08


def ammonia_alkalinity(nh4_mgl, ph):
    return nh4_mgl * _fraction(9.25, ph) / 18.04


def calculate_alkalinity(hco3, co3, boron, silica, nh4, ph):
    carbonate_alk = hco3 * 50 / 61 + co3 * 50 / 30
    return (carbonate_alk
            + borate_alkalinity(boron, ph) * 50
            + silica_alkalinity(silica, ph) * 50
            + ammonia_alkalinity(nh4, ph) * 50)


# =====================================================
# CHEMICAL CLEANING (CEB / CIP) CALCULATIONS
# One function, compute_cleaning(), feeds the CEB page, CIP page, Backwash page, the Configuration
# recovery and the PDF report - so every page always shows the same numbers.
# =====================================================
GFD_LMH = 1.699            # 1 gfd -> L/m2/h
GPM_M3H = 0.2271           # 1 gpm -> m3/h

# strength = weight fraction, density = kg/L (None = solid / gas, reported as kg of 100 % chemical),
# eqwt = mg per meq (acids / bases).  NaOCl density 1.136 reproduces WAVE's 114.9 gal/h at 350 mg/L.
CHEMICALS = {
    "HCl(32)":          {"label": "HCl (32%)",     "strength": 0.32, "density": 1.16, "eqwt": 36.46},
    "H2SO4(98)":        {"label": "H2SO4 (98%)",   "strength": 0.98, "density": 1.84, "eqwt": 49.04},
    "NaOH(50)":         {"label": "NaOH (50%)",    "strength": 0.50, "density": 1.53, "eqwt": 40.00},
    "NaOCl(12)":        {"label": "NaOCl (12%)",   "strength": 0.12, "density": 1.136},
    "NaOCl":            {"label": "NaOCl (12%)",   "strength": 0.12, "density": 1.136},
    "Peroxide":         {"label": "H2O2 (35%)",    "strength": 0.35, "density": 1.13},
    "Chlorine Dioxide": {"label": "ClO2 (100%)",   "strength": 1.0,  "density": None},
    "Citric Acid 100":  {"label": "Citric (100%)", "strength": 1.0,  "density": None},
    "Citric Acid":      {"label": "Citric (100%)", "strength": 1.0,  "density": None},
    "Oxalic Acid 100":  {"label": "Oxalic (100%)", "strength": 1.0,  "density": None},
    "Oxalic Acid":      {"label": "Oxalic (100%)", "strength": 1.0,  "density": None},
}

# defaults of the CEB / CIP inputs (must match the widgets' defaults)
CLEAN_DEFAULTS = {
    "mineral_acid_enabled": True, "acid_type": "HCl(32)", "acid_ph": 2.0,
    "organic_acid_enabled": False, "organic_acid": "Citric Acid 100", "citric_dose": 20000.0, "oxalic_dose": 10000.0,
    "alkali_enabled": True, "alkali_ph": 12.0, "alkali_oxidant_enabled": True, "oxidant_dose": 350.0,
    "disinfection_enabled": False, "disinfection_chemical": "NaOCl", "disinfection_dose": 0.0,
    "cip_mineral_acid_enabled": True, "cip_acid_type": "HCl(32)", "cip_acid_ph": 2.0,
    "cip_organic_acid_enabled": False, "cip_organic_acid": "Citric Acid",
    "cip_citric_dose": 20000.0, "cip_oxalic_dose": 10000.0,
    "cip_alkali_enabled": True, "cip_alkali_ph": 12.0,
    "cip_oxidant_enabled": True, "cip_oxidant_type": "NaOCl(12)", "cip_oxidant_dose": 2000.0,
    "cip_temperature": 95.0, "cip_initial_bw_cycles": 2, "cip_rinse_soak_cycles": 1, "cip_rinse_bw_cycles": 1,
}


def cv(key):
    return ss.get(key, CLEAN_DEFAULTS[key])


def chem_kg(dose_mgl, vol_m3):
    """kg of 100 % chemical for a dose (mg/L = g/m3) in a water volume (m3)."""
    return dose_mgl * vol_m3 / 1000.0


def chem_gal(kg, ckey):
    c = CHEMICALS.get(ckey)
    if not c or not c.get("density"):
        return None
    return kg / c["strength"] / c["density"] / 3.78541


def amt(kg, gal, per_h=False):
    if kg is None:
        return "-"
    suf = "/h" if per_h else ""
    return f"{gal:,.1f} gal{suf}" if gal is not None else f"{kg:,.1f} kg{suf}"


def module_volume_key():
    return "module_volume_" + str(ss.get("selected_module", "default")).replace(" ", "_")


def compute_cleaning(mods_unit=None, online_units=None, total_units=None):
    """Hydraulics, CEB and CIP numbers for ONE unit (modules_per_unit modules), from the stored inputs.
    The Configuration page passes its live values; every other page uses what is stored."""
    g = ss.get
    md = g("selected_module_data", {}) or {}
    area = float(md.get("area", 77.0))
    n_online = int(online_units if online_units is not None else g("cfg_online_units", 2))
    n_total = int(total_units if total_units is not None
                  else n_online + int(g("cfg_standby_units", 0)) + int(g("cfg_redundant_units", 1)))
    if mods_unit is None:
        mods_unit = g("uf_modules_per_train") or math.ceil(g("uf_modules", 1) / max(n_online, 1))
    mods_unit = max(int(mods_unit), 1)

    # ---- one-unit hydraulics ----
    unit_area = mods_unit * area
    bw_gfd = g("uf_backwash_gfd", md.get("backwash_gfd", 58.9))
    ceb_gfd = g("uf_ceb_gfd", md.get("ceb_gfd", bw_gfd))
    ff_gpm = g("uf_forward_flush", md.get("forward_flush", 0.0))
    cip_rec = g("cip_recycle_input", md.get("cip_recycle", 6.6))
    air_mod = g("uf_air_flow", md.get("air_flow", 0.0))
    unit = {
        "modules": mods_unit, "area_m2": unit_area,
        "bw_flow": unit_area * bw_gfd * GFD_LMH / 1000,      # m3/h
        "ceb_flow": unit_area * ceb_gfd * GFD_LMH / 1000,    # m3/h  (ONE unit, not the whole system)
        "ff_flow": mods_unit * ff_gpm * GPM_M3H,
        "cip_flow": mods_unit * cip_rec * GPM_M3H,
        "air_scfm": mods_unit * air_mod,
        "online_units": n_online, "total_units": n_total,
    }

    # ---- backwash ----
    bw_top, bw_bot = float(g("bw_top_backwash", 30.0)), float(g("bw_bottom_backwash", 30.0))
    filt_min = max(float(g("uf_filtration_duration", 25.0)), 1.0)
    bw_event = unit["bw_flow"] * (bw_top + bw_bot) / 3600

    # ---- CEB durations ("same as backwash" aware) ----
    same = bool(g("ceb_same_as_backwash", False))

    def dur(ceb_key, bw_key, ceb_def, bw_def):
        return float(g(bw_key, bw_def)) if same else float(g(ceb_key, ceb_def))

    top = dur("ceb_top_bw", "bw_top_backwash", 45.0, 30.0)
    bot = dur("ceb_bottom_bw", "bw_bottom_backwash", 45.0, 30.0)
    ffs = dur("ceb_forward_flush", "bw_forward_flush", 45.0, 45.0)
    r_top, r_bot = float(g("bw_rinse_top", 0.0)), float(g("bw_rinse_bottom", 0.0))

    # water used per CEB event: chemical BW (CEB flow) + rinse (BW flow) + forward flush; soaking uses none
    chem_vol = unit["ceb_flow"] * (top + bot) / 3600
    rinse_vol = unit["bw_flow"] * (r_top + r_bot) / 3600
    ff_vol = unit["ff_flow"] * ffs / 3600
    event_vol = chem_vol + rinse_vol + ff_vol

    # ---- CEB schedule: acid CEB every uf_acid_ceb h, alkali/oxidant CEB every uf_alk_ceb h ----
    enabled = g("uf_feature", "CEB only") != "mini-CIP only"
    acid_int = max(float(g("uf_acid_ceb", 168.0)), 1.0)
    alk_int = max(float(g("uf_alk_ceb", 24.0)), 1.0)
    acid_on = bool(cv("mineral_acid_enabled") or cv("organic_acid_enabled"))
    alk_on = bool(cv("alkali_enabled") or cv("alkali_oxidant_enabled"))
    ev_hr_unit = ((1 / acid_int if acid_on else 0) + (1 / alk_int if alk_on else 0)) if enabled else 0
    ev_acid_month = n_online * 720 / acid_int if enabled else 0
    ev_alk_month = n_online * 720 / alk_int if enabled else 0

    # ---- chemical demand (alkalinity balance to the target pH) ----
    wq = {"hco3": g("hco3", 0.0), "co3": g("co3", 0.0), "co2": g("co2", 0.0), "boron": g("boron", 0.0),
          "silica": g("silica", 0.0), "ammonium": g("ammonium", 0.0)}
    feed_ph, temp = float(g("feed_ph", 7.0)), float(g("temperature", 25.0))
    # temperature of the cleaning solution (CEB page: feed temperature or its own box; CIP: recycle temperature)
    ceb_temp = temp if g("ceb_use_feed_temp", True) else (float(g("ceb_temperature", 66.0)) - 32) / 1.8
    cip_temp = (float(cv("cip_temperature")) - 32) / 1.8
    ceb_dem = chem.cleaning_demand(wq, feed_ph, float(cv("acid_ph")), float(cv("alkali_ph")), ceb_temp, temp)
    cip_dem = chem.cleaning_demand(wq, feed_ph, float(cv("cip_acid_ph")), float(cv("cip_alkali_ph")), cip_temp, temp)

    def ceb_row(step, ckey, dose, ev_month):
        kg_h, kg_ev = chem_kg(dose, unit["ceb_flow"]), chem_kg(dose, chem_vol)
        gal_h, gal_ev = chem_gal(kg_h, ckey), chem_gal(kg_ev, ckey)
        return {"step": step, "chem": CHEMICALS[ckey]["label"], "dose": dose,
                "kg_h": kg_h, "gal_h": gal_h, "kg_event": kg_ev, "gal_event": gal_ev,
                "kg_month": None if ev_month is None else kg_ev * ev_month,
                "gal_month": None if (ev_month is None or gal_ev is None) else gal_ev * ev_month}

    rows = []
    if cv("mineral_acid_enabled"):
        k = cv("acid_type")
        rows.append(ceb_row("Acid CEB", k, ceb_dem["acid_meq"] * CHEMICALS[k]["eqwt"], ev_acid_month))
    if cv("organic_acid_enabled"):
        k = cv("organic_acid")
        rows.append(ceb_row("Acid CEB (organic)", k,
                            float(cv("citric_dose") if "Citric" in k else cv("oxalic_dose")), ev_acid_month))
    if cv("alkali_enabled"):
        rows.append(ceb_row("Alkali CEB", "NaOH(50)", ceb_dem["base_meq"] * CHEMICALS["NaOH(50)"]["eqwt"], ev_alk_month))
    if cv("alkali_oxidant_enabled"):
        rows.append(ceb_row("Oxidant CEB", "NaOCl(12)", float(cv("oxidant_dose")), ev_alk_month))
    if cv("disinfection_enabled") and float(cv("disinfection_dose")) > 0:
        rows.append(ceb_row("Disinfection CEB", cv("disinfection_chemical"), float(cv("disinfection_dose")), None))

    ceb = {"enabled": enabled, "rows": rows, "demand": ceb_dem, "temp_c": ceb_temp, "chem_vol": chem_vol, "rinse_vol": rinse_vol,
           "ff_vol": ff_vol, "event_vol": event_vol, "events_hr_unit": ev_hr_unit,
           "loss_per_hr": n_online * event_vol * ev_hr_unit, "ff_loss_hr": n_online * ff_vol * ev_hr_unit,
           "soak_min": float(g("chemical_soak", 10.0)),
           "acid_interval": acid_int, "alk_interval": alk_int}

    # ---- CIP (one unit) ----
    module_vol = float(g(module_volume_key(), area * 0.688))     # L/module; 0.688 L/m2 reproduces WAVE's 616 gal
    tank_factor = float(g("cip_tank_factor", 200.0)) / 100
    tank_l = mods_unit * module_vol * tank_factor
    tank_m3 = tank_l / 1000
    acid_step = bool(cv("cip_mineral_acid_enabled") or cv("cip_organic_acid_enabled"))
    alk_step = bool(cv("cip_alkali_enabled") or cv("cip_oxidant_enabled"))
    steps = int(acid_step) + int(alk_step)
    bw_cycles = int(cv("cip_initial_bw_cycles")) + int(cv("cip_rinse_bw_cycles"))
    d_t = max(0.0, (float(cv("cip_temperature")) - 32) / 1.8 - temp)
    interval_d = max(float(g("uf_cip_interval", 30.0)), 1.0)
    ev_month = 30 / interval_d * n_total          # every unit is cleaned once per interval

    def cip_row(step, ckey, dose):
        kg = chem_kg(dose, tank_m3)
        gal = chem_gal(kg, ckey)
        return {"step": step, "chem": CHEMICALS[ckey]["label"], "dose": dose, "kg_event": kg, "gal_event": gal,
                "kg_month": kg * ev_month, "gal_month": None if gal is None else gal * ev_month}

    crow = []
    if cv("cip_mineral_acid_enabled"):
        k = cv("cip_acid_type")
        crow.append(cip_row("Acid CIP", k, cip_dem["acid_meq"] * CHEMICALS[k]["eqwt"]))
    if cv("cip_organic_acid_enabled"):
        k = cv("cip_organic_acid")
        crow.append(cip_row("Acid CIP (organic)", k,
                            float(cv("cip_citric_dose") if "Citric" in k else cv("cip_oxalic_dose"))))
    if cv("cip_alkali_enabled"):
        crow.append(cip_row("Alkali CIP", "NaOH(50)", cip_dem["base_meq"] * CHEMICALS["NaOH(50)"]["eqwt"]))
    if cv("cip_oxidant_enabled"):
        crow.append(cip_row("Oxidant CIP", cv("cip_oxidant_type"), float(cv("cip_oxidant_dose"))))

    cip = {"temp_c": cip_temp, "module_vol": module_vol, "tank_l": tank_l, "tank_gal": tank_l / 3.78541, "tank_factor": tank_factor,
           "steps": steps, "solution_vol": tank_m3 * steps, "bw_vol": bw_cycles * bw_event,
           "turnover_min": tank_m3 / unit["cip_flow"] * 60 if unit["cip_flow"] > 0 else 0.0,
           "d_t": d_t, "heater_kwh": tank_l * d_t * 4.186 / 3600 * steps,
           "events_month": ev_month, "rows": crow, "demand": cip_dem}

    # ---- unit availability: share of time a unit is actually filtering ----
    # A unit filters for `filt_min`, then spends t_bw in the backwash sequence; every CEB takes it offline for t_ceb.
    #   A = (1 - CEBs per hour x t_ceb) / (1 + t_bw / filtration time)
    valve = float(g("valve_open_close", 5.0))
    wait = float(g("typical_wait", 0.0))
    ramp = float(g("pump_ramp", 0.0))
    air_off = bool(md) and md.get("verified", True) and md.get("air_flow", 1) == 0
    ff_off = bool(md) and md.get("verified", True) and md.get("forward_flush", 1) == 0
    between = max(float(g("bw_between_air_scour", 1)), 1.0)

    def seq_s(steps):
        """Sequence time (s): every active step adds valve / wait time, pumped steps add the pump ramp."""
        total = 0.0
        for sec, pumped in steps:
            if sec > 0:
                total += sec + valve + wait + (ramp if pumped else 0.0)
        return total

    bw_ff_s = 0.0 if ff_off else float(g("bw_forward_flush", 45.0))
    bw_air_s = 0.0 if air_off else float(g("bw_air_scour", 20.0)) / between
    t_bw = seq_s([(float(g("bw_filtrate_to_level", 0.0)), True), (bw_bot, True), (bw_top, True),
                  (bw_air_s, False), (bw_ff_s, True), (float(g("bw_drain", 30.0)), False),
                  (float(g("bw_lumen_fill", 0.0)), True)])
    ceb_ff_s = 0.0 if ff_off else ffs
    ceb_air_s = 0.0 if air_off else dur("ceb_air_scour", "bw_air_scour", 20.0, 20.0)
    t_ceb = seq_s([(ceb_air_s, False), (dur("ceb_drain", "bw_drain", 30.0, 30.0), False), (top, True), (bot, True),
                   (ceb_ff_s, True), (float(g("chemical_soak", 10.0)) * 60, False), (r_top, True), (r_bot, True)])
    avail = (1 - ev_hr_unit * t_ceb / 3600) / (1 + t_bw / (filt_min * 60))
    avail = min(max(avail, 0.05), 1.0)
    cycles_hr = avail * 60 / filt_min                         # backwash cycles per hour, per online unit
    ff_per_module = float(ff_gpm) * GPM_M3H * (bw_ff_s / 3600 * cycles_hr + ceb_ff_s / 3600 * ev_hr_unit)

    bw = {"event_vol": bw_event, "cycles_hr": cycles_hr, "loss_hr": n_online * bw_event * cycles_hr,
          "ff_loss_hr": n_online * unit["ff_flow"] * bw_ff_s / 3600 * cycles_hr}
    av = {"A": avail, "t_bw_s": t_bw, "t_ceb_s": t_ceb, "cycles_hr": cycles_hr, "ff_per_module": ff_per_module}

    return {"unit": unit, "bw": bw, "ceb": ceb, "cip": cip, "avail": av}


def flux_model(feed_m3h, online_modules, area_m2, cl):
    """Average gross filtrate and the flux while the units are filtering (what WAVE calls operating flux)."""
    av = cl["avail"]
    strainer = feed_m3h * (1 - float(ss.get("strainer_recovery", 100.0)) / 100)
    gross = max(feed_m3h - strainer - av["ff_per_module"] * online_modules, 0.0)       # m3/h
    area_ft2 = online_modules * area_m2 * 10.764
    op = gross * 4.4029 * 1440 / (av["A"] * area_ft2) if area_ft2 > 0 else 0.0           # gfd while filtering
    return {"gross": gross, "strainer": strainer, "A": av["A"], "op_flux_gfd": op, "area_ft2": area_ft2}


def required_modules_exact(feed_m3h, flux_gfd, area_m2, cl):
    """Online modules needed so that the flux while filtering equals the design flux."""
    av = cl["avail"]
    strainer = feed_m3h * (1 - float(ss.get("strainer_recovery", 100.0)) / 100)
    per_module = av["A"] * flux_gfd * GFD_LMH / 1000 * area_m2          # m3/h of gross filtrate per online module
    denom = per_module + av["ff_per_module"]
    return (feed_m3h - strainer) / denom if denom > 0 else 0.0


# =====================================================
# DESIGN CHECK  (is the selected module / number of units & trains big enough?)
# =====================================================
def design_check(live=None):
    """Compare the selected configuration with the design basis.
    `live` can override stored values (the Design / Configuration pages pass what they just calculated)."""
    live = live or {}

    def g(key, default=None):
        return live[key] if key in live else ss.get(key, default)

    md = ss.get("selected_module_data", {}) or {}
    area = float(md.get("area", 77.0))
    feed = float(g("uf_feed_flow", 0) or 0)
    d_flux = float(g("uf_flux_gfd", 0) or 0)                  # design flux, gfd (Design page)
    req = int(g("uf_modules", 0) or 0)                        # modules required at the design flux
    on_mod = int(g("online_modules", 0) or 0)                 # online modules in the configuration
    n_on, n_sb, n_red = (int(g(k, 0) or 0) for k in ("cfg_online_units", "cfg_standby_units", "cfg_redundant_units"))
    t_on, t_sb = max(int(g("trains_online", 1) or 1), 1), int(g("standby_trains", 0) or 0)
    rec, rec_t = g("uf_recovery_calc"), float(g("uf_recovery_input", g("uf_recovery", 95.0)) or 0)

    if on_mod <= 0 or req <= 0 or d_flux <= 0 or feed <= 0:
        return {"status": "info", "checks": [], "tiles": [],
                "summary": "Complete the Design and Configuration sections to see whether the selected size is "
                           "enough for the feed flow and design flux."}

    fm = flux_model(feed, on_mod, area, compute_cleaning())
    A, gross = fm["A"], fm["gross"]
    op_flux = fm["op_flux_gfd"]                                       # gfd while the units are filtering
    cap = A * on_mod * area * d_flux * GFD_LMH / 1000                 # average gross filtrate at the design flux
    margin = (cap / gross - 1) * 100 if gross > 0 else 0.0
    per_unit = on_mod // max(n_on, 1)

    checks = []

    def add(level, text):
        checks.append({"level": level, "text": text})

    # ---- size verdict: flow & flux ----
    if op_flux <= d_flux * 1.0005:
        add("ok", f"Flux: operating flux while filtering {op_flux:.1f} gfd is within the design flux of {d_flux:.1f} gfd.")
        add("ok", f"Flow: at the design flux ({A * 100:.0f}% filtering time) the online modules give {cap:.1f} m³/hr, "
                  f"enough for the {gross:.1f} m³/hr gross filtrate needed ({margin:+.0f}% margin).")
    else:
        add("bad", f"Flux: operating flux while filtering {op_flux:.1f} gfd is ABOVE the design flux of {d_flux:.1f} gfd "
                   f"({(op_flux / d_flux - 1) * 100:.0f}% too high).")
        add("bad", f"Flow: at the design flux ({A * 100:.0f}% filtering time) the online modules only give {cap:.1f} m³/hr, "
                   f"less than the {gross:.1f} m³/hr gross filtrate needed ({margin:.0f}%).")
    if on_mod >= req:
        add("ok", f"Modules: {on_mod} online modules ≥ {req} required.")
    else:
        add("bad", f"Modules: only {on_mod} online modules, {req} are required (short by {req - on_mod}). "
                   f"Add modules per unit or more units.")
    if margin > 30:
        add("info", f"Over-sized: capacity is {margin:.0f}% above the required flow and operating flux is only "
                    f"{op_flux / d_flux * 100:.0f}% of the design flux. Fewer modules may be enough.")

    # ---- units: production while a unit is in BW / CEB / CIP ----
    if n_red + n_sb >= 1:
        add("ok", "Units: a standby / redundant unit covers a unit that is offline for BW / CEB / CIP.")
    elif n_on >= 2:
        f_n1 = op_flux * n_on / (n_on - 1)
        if f_n1 > d_flux * 1.0005:
            add("warn", f"Units: with no redundant unit, flux rises to {f_n1:.1f} gfd while one unit is offline "
                        f"for BW / CEB / CIP (design {d_flux:.1f} gfd). Add a redundant unit.")
        else:
            add("ok", f"Units: flux stays at {f_n1:.1f} gfd (within design) while one unit is offline.")
    else:
        add("warn", "Units: a single online unit and no redundant unit - production stops during BW / CEB / CIP.")

    # ---- trains ----
    if n_on % t_on != 0:
        add("warn", f"Trains: {n_on} online units cannot be split evenly across {t_on} operating trains.")
    else:
        add("ok", f"Trains: {t_on} operating train{'s' if t_on != 1 else ''} × {n_on // t_on} unit"
                  f"{'s' if n_on // t_on != 1 else ''} ({on_mod // t_on} modules, {feed / t_on:.1f} m³/hr each)"
                  f"{'' if t_sb else '; no standby train'}.")

    # ---- module ----
    mflux = md.get("flux_gfd")
    if isinstance(mflux, (int, float)) and mflux > 0 and d_flux > mflux * 1.2:
        add("warn", f"Module: design flux {d_flux:.1f} gfd is {(d_flux / mflux - 1) * 100:.0f}% above the "
                    f"{ss.get('selected_module', 'selected module')} default of {mflux:.0f} gfd - confirm with the vendor.")
    if md and md.get("verified", True) is False:
        add("warn", f"Module: data for {ss.get('selected_module', 'this module')} is generic - verify rack size and "
                    f"flows with the vendor datasheet.")

    # ---- recovery (from the Configuration page) ----
    if rec:
        if float(rec) + 1e-9 >= rec_t:
            add("ok", f"Recovery: {float(rec):.1f}% meets the target of {rec_t:.1f}%.")
        else:
            add("warn", f"Recovery: {float(rec):.1f}% is below the target of {rec_t:.1f}%. Shorten backwash / CEB "
                        f"water use or lower the target.")

    levels = [c["level"] for c in checks]
    size_bad = any(c["level"] == "bad" for c in checks)
    status = "bad" if size_bad else ("warn" if "warn" in levels else "ok")
    detail = f"{on_mod} online modules ({n_on} unit{'s' if n_on != 1 else ''} × {per_unit}), operating flux " \
             f"{op_flux:.1f} gfd vs design {d_flux:.1f} gfd, capacity {cap:.1f} vs {gross:.1f} m³/hr"
    if size_bad:
        summary = f"Selected size is TOO SMALL: {detail}. {max(req - on_mod, 0)} more online module(s) needed."
    elif status == "warn":
        warns = "; ".join(c["text"].split(": ", 1)[0] for c in checks if c["level"] == "warn")
        summary = f"Selected size meets the required flow and flux ({detail}), but check: {warns}."
    else:
        summary = f"Selected size OK: {detail}."

    cls = "good" if not size_bad else "bad"
    tiles_ = [("Required modules", req), ("Online modules", f"{on_mod} ({n_on} × {per_unit})", cls),
              ("Design flux", f"{d_flux:.1f} gfd"), ("Operating flux", f"{op_flux:.1f} gfd", cls),
              ("Gross filtrate: capacity / needed", f"{cap:.1f} / {gross:.1f} m³/hr"), ("Margin", f"{margin:+.0f} %", cls),
              ("Filtering time", f"{A * 100:.1f} %")]
    return {"status": status, "summary": summary, "checks": checks, "tiles": tiles_}


def render_design_check(res):
    """Banner + checklist card, and a pop-up (toast) whenever the verdict changes."""
    icons = {"ok": "✅", "warn": "⚠️", "bad": "❌", "info": "ℹ️"}
    box = {"ok": st.success, "warn": st.warning, "bad": st.error, "info": st.info}[res["status"]]
    ok_rows = [c for c in res["checks"] if c["level"] == "ok"]
    caution_rows = sorted((c for c in res["checks"] if c["level"] != "ok"),
                          key=lambda c: {"info": 0, "warn": 1, "bad": 2}.get(c["level"], 0))
    if res["checks"]:
        # 1) selection: tiles + the checks that passed
        with card("Design Check - selected module, units & trains", "🧭"):
            tiles(res["tiles"])
            md("".join(f'<div class="chk {c["level"]}">{icons[c["level"]]} {hesc(c["text"])}</div>'
                       for c in ok_rows))
    # 2) below it: all cautions / warnings
    box(f"{icons[res['status']]} {res['summary']}")
    if caution_rows:
        md("".join(f'<div class="chk {c["level"]}">{icons[c["level"]]} {hesc(c["text"])}</div>'
                   for c in caution_rows))
    if res["status"] != "info":
        sig = (res["status"], res["summary"])
        if ss.get("_chk_sig") != sig:
            ss["_chk_sig"] = sig
            try:
                st.toast(res["summary"], icon=icons[res["status"]])
            except Exception:
                pass


def _toc_removal():
    """TOC removed by UF: the TOC Rejection set under Additional Settings, 20 % if it is left at 0."""
    r = float(ss.get("TOC_rejection", 0) or 0)
    return min(r, 100.0) / 100 if r > 0 else 0.20


def compute_permeate():
    """Feed vs UF permeate quality (also stores ufp_* values for Report / PDF)."""
    g = ss.get
    feed = {
        "Calcium": g("ca", 0.0), "Magnesium": g("mg", 0.0), "Sodium": g("na", 0.0),
        "Potassium": g("k", 0.0), "Bicarbonate": g("hco3", 0.0), "Carbonate": g("co3", 0.0),
        "Sulfate": g("so4", 0.0), "Chloride": g("cl", 0.0), "Nitrate": g("no3", 0.0),
        "Silica": g("silica", 0.0), "Boron": g("boron", 0.0),
        "TDS": g("calculated_tds", 0.0), "Hardness": g("hardness", 0.0),
        "Conductivity": g("conductivity", 0.0), "Turbidity": g("Turbidity", 0.0),
        "TSS": g("TSS", 0.0), "TOC": g("TOC", 0.0), "SDI": g("sdi", 0.0),
        "pH": g("feed_ph", 7.0),
    }
    permeate = dict(feed)                       # dissolved species pass through UF
    permeate["Turbidity"] = feed["Turbidity"] * 0.01
    permeate["TSS"] = feed["TSS"] * 0.01
    permeate["TOC"] = feed["TOC"] * (1 - _toc_removal())
    permeate["SDI"] = min(feed["SDI"], 2.0)

    ss["ufp_tds"] = permeate["TDS"]
    ss["ufp_hardness"] = permeate["Hardness"]
    ss["ufp_conductivity"] = permeate["Conductivity"]
    ss["ufp_turbidity"] = permeate["Turbidity"]
    ss["ufp_tss"] = permeate["TSS"]
    ss["ufp_toc"] = permeate["TOC"]
    ss["ufp_sdi"] = permeate["SDI"]
    ss["ufp_ph"] = permeate["pH"]
    return feed, permeate


# ---- treated water after UF (effluent) ----
TW_IONS = [("Calcium (Ca)", "ca"), ("Magnesium (Mg)", "mg"), ("Sodium (Na)", "na"), ("Potassium (K)", "k"),
           ("Ammonium (NH4)", "ammonium"), ("Barium (Ba)", "ba"), ("Strontium (Sr)", "sr"),
           ("Bicarbonate (HCO3)", "hco3"), ("Carbonate (CO3)", "co3"), ("Sulphate (SO4)", "so4"),
           ("Chloride (Cl)", "cl"), ("Nitrate (NO3)", "no3"), ("Fluoride (F)", "fluoride"),
           ("Silica (SiO2)", "silica"), ("Boron (B)", "boron"), ("Iron (Fe)", "iron"),
           ("Manganese (Mn)", "manganese"), ("Free CO2", "co2")]


def treated_water():
    """Treated water after UF: flows, feed vs UF-permeate tables and checks against typical RO-feed limits.
    Dissolved species pass through UF unchanged; turbidity / TSS are 99 % removed, TOC by the TOC rejection
    (20 % if not set), and SDI15 is limited to 2.0."""
    g = ss.get
    feed, perm = compute_permeate()

    def row(label, unit, f, p, show_rem=True):
        f, p = float(f or 0), float(p or 0)
        return {"param": label, "unit": unit, "feed": f, "perm": p,
                "rem": (1 - p / f) * 100 if (show_rem and f > 0) else None}

    temp = g("temperature", 25.0)
    quality = [row("pH", "-", feed["pH"], perm["pH"], False), row("Temperature", "°C", temp, temp, False),
               row("TDS", "mg/L", feed["TDS"], perm["TDS"]), row("Hardness", "mg/L as CaCO3", feed["Hardness"], perm["Hardness"]),
               row("Alkalinity", "mg/L as CaCO3", g("alkalinity", 0.0), g("alkalinity", 0.0)),
               row("Conductivity", "µS/cm", feed["Conductivity"], perm["Conductivity"]),
               row("Turbidity", "NTU", feed["Turbidity"], perm["Turbidity"]), row("TSS", "mg/L", feed["TSS"], perm["TSS"]),
               row("TOC", "mg/L", feed["TOC"], perm["TOC"]), row("SDI15", "-", feed["SDI"], perm["SDI"], False)]
    ions = [r for r in (row(label, "mg/L", g(key, 0.0), g(key, 0.0)) for label, key in TW_IONS) if r["feed"] > 0]

    feed_flow = float(g("uf_feed_flow", 0) or 0)
    rec = float(g("uf_recovery_calc", g("uf_recovery", 95.0)) or 0)
    net = feed_flow * rec / 100

    checks = []
    if perm["Turbidity"] <= 0.1:
        checks.append(("ok", f"Turbidity {perm['Turbidity']:.3f} NTU is within the typical UF filtrate / RO feed limit of 0.1 NTU."))
    else:
        checks.append(("warn", f"Turbidity {perm['Turbidity']:.3f} NTU is above the typical limit of 0.1 NTU - check pretreatment and the fibre integrity."))
    if feed["SDI"] <= 0:
        checks.append(("info", "SDI15 was not entered on the Feed page - enter it to check the SDI of the UF permeate."))
    elif perm["SDI"] <= 3:
        checks.append(("ok", f"SDI15 {perm['SDI']:.1f} is within the typical RO feed limit of 3."))
    else:
        checks.append(("warn", f"SDI15 {perm['SDI']:.1f} is above the typical RO feed limit of 3."))
    for name, key in (("Iron", "iron"), ("Manganese", "manganese")):
        v = float(g(key, 0) or 0)
        if v > 0.05:
            checks.append(("warn", f"{name} {v:.3f} mg/L is above the typical RO feed limit of 0.05 mg/L - oxidise and filter before RO."))
        elif v > 0:
            checks.append(("ok", f"{name} {v:.3f} mg/L is within the typical RO feed limit of 0.05 mg/L."))
    if feed["TOC"] > 0:
        checks.append(("info", f"TOC {feed['TOC']:.2f} to {perm['TOC']:.2f} mg/L ({_toc_removal() * 100:.0f} % removal assumed)."))
    return {"feed_flow": feed_flow, "net": net, "waste": feed_flow - net, "recovery": rec,
            "quality": quality, "ions": ions, "checks": checks}


def tw_dataframe(rows):
    return pd.DataFrame([{"Parameter": r["param"], "Unit": r["unit"], "Feed": round(r["feed"], 3),
                          "UF permeate": round(r["perm"], 3),
                          "Removal (%)": "-" if r["rem"] is None else f"{r['rem']:.1f}"} for r in rows])


def render_treated_water():
    tw = treated_water()
    q = {r["param"]: r for r in tw["quality"]}
    icons = {"ok": "✅", "warn": "⚠️", "info": "ℹ️"}
    t_cls = "good" if q["Turbidity"]["perm"] <= 0.1 else "warn"
    s_cls = "" if q["SDI15"]["feed"] <= 0 else ("good" if q["SDI15"]["perm"] <= 3 else "warn")
    with card("Effluent - Treated Water after UF", "💧"):
        sub("Effluent flows")
        tiles([("Feed flow", f"{tw['feed_flow']:.1f} m³/hr"), ("Treated water (net UF permeate)", f"{tw['net']:.1f} m³/hr"),
               ("UF waste (strainer + BW + FF + CEB)", f"{tw['waste']:.1f} m³/hr"), ("UF recovery", f"{tw['recovery']:.1f} %")])
        sub("Effluent quality")
        tiles([("pH", f"{q['pH']['perm']:.2f}"), ("TDS", f"{q['TDS']['perm']:.1f} mg/L"),
               ("Conductivity", f"{q['Conductivity']['perm']:.0f} µS/cm"),
               ("Hardness", f"{q['Hardness']['perm']:.1f} mg/L CaCO3"), ("Alkalinity", f"{q['Alkalinity']['perm']:.1f} mg/L CaCO3"),
               ("Turbidity", f"{q['Turbidity']['perm']:.3f} NTU", t_cls), ("TSS", f"{q['TSS']['perm']:.3f} mg/L"),
               ("TOC", f"{q['TOC']['perm']:.2f} mg/L"),
               ("SDI15", f"{q['SDI15']['perm']:.1f}", s_cls) if s_cls else ("SDI15", f"{q['SDI15']['perm']:.1f}")])
        sub("Check against typical RO feed guidelines")
        md("".join(f'<div class="chk {lv}">{icons[lv]} {hesc(tx)}</div>' for lv, tx in tw["checks"]))
        sub("Effluent - feed vs UF permeate - water quality & particulates")
        show_df(tw_dataframe(tw["quality"]), hide_index=True)
        sub("Effluent - feed vs UF permeate - dissolved species")
        if tw["ions"]:
            show_df(tw_dataframe(tw["ions"]), hide_index=True)
        else:
            st.info("Enter the feed water analysis on the Feed page to see the dissolved species.")
        st.caption("Dissolved ions pass through UF unchanged. Assumed removal: turbidity and TSS 99 %, TOC 20 % (or the TOC "
                   "Rejection set under Additional Settings), SDI15 limited to 2.0. Iron and manganese are treated as "
                   "dissolved; particulate / oxidised Fe and Mn would be removed by UF. Limits shown are typical RO feed "
                   "guidelines - confirm with the RO membrane vendor.")


# =====================================================
# PDF REPORT
# =====================================================
NAVY = colors.HexColor("#0B2545")
BLUE = colors.HexColor("#134074")
LIGHT = colors.HexColor("#EEF3F9")
GRID = colors.HexColor("#C9D4E3")


def build_pdf_report():
    g = ss.get
    feed, perm = compute_permeate()
    project = g("project_name", "UltraPRO Project")
    now = datetime.now().strftime("%d %b %Y  %H:%M")
    mod = g("selected_module_data", {}) or {}
    cl = compute_cleaning()
    dc = design_check()
    dc_txt = dc["summary"].replace("³", "3").replace("×", "x").replace("≥", ">=")
    s_cell = ParagraphStyle("cell", parent=getSampleStyleSheet()["Normal"], fontSize=8.5, leading=10.5)

    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("t", parent=styles["Title"], textColor=NAVY, fontSize=22, alignment=0, spaceAfter=2)
    s_sub = ParagraphStyle("s", parent=styles["Normal"], textColor=colors.grey, fontSize=10)
    s_h = ParagraphStyle("h", parent=styles["Heading2"], textColor=BLUE, fontSize=13, spaceBefore=12, spaceAfter=5)

    def tbl(rows, header=None, widths=None):
        data = ([header] if header else []) + rows
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
        style = [("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                 ("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        start = 0
        if header:
            start = 1
            style += [("BACKGROUND", (0, 0), (-1, 0), BLUE), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                      ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
        for i in range(start, len(data)):
            if (i - start) % 2 == 1:
                style.append(("BACKGROUND", (0, i), (-1, i), LIGHT))
        t.setStyle(TableStyle(style))
        return t

    W = 174 * mm
    kv_w = [W * 0.45, W * 0.55]
    story = [Paragraph(f"{APP_TITLE} - Report", s_title),
             Paragraph(f"{escape(str(project))}  |  {now}", s_sub), Spacer(1, 6)]

    def section(title, rows, header=None, widths=None):
        story.append(Paragraph(title, s_h))
        story.append(tbl(rows, header, widths or kv_w))

    section("1. Project &amp; Module", [
        ["Project", str(project)], ["Project / case number", g("pi_number", "")],
        ["Client", g("pi_client", "")], ["Location", g("pi_location", "")],
        ["Prepared by", g("pi_engineer", "")], ["Application", g("pi_application", "")],
        ["Vendor", g("uf_vendor_saved", "")], ["UF module", g("selected_module", "")],
        ["Membrane area / module", fmt(mod.get("area", ""), 1, "m2")],
        ["Mounting / orientation", f"{mod.get('mounting', '')} / {mod.get('orientation', '')}"],
        ["Material / mode", f"{mod.get('material', '')} / {mod.get('mode', '')}"],
    ])

    ions = [("Calcium (Ca)", "ca"), ("Magnesium (Mg)", "mg"), ("Sodium (Na)", "na"), ("Potassium (K)", "k"),
            ("Barium (Ba)", "ba"), ("Strontium (Sr)", "sr"), ("Bicarbonate (HCO3)", "hco3"),
            ("Carbonate (CO3)", "co3"), ("Sulphate (SO4)", "so4"), ("Chloride (Cl)", "cl"),
            ("Nitrate (NO3)", "no3"), ("Fluoride (F)", "fluoride"), ("Silica (SiO2)", "silica"),
            ("Boron (B)", "boron"), ("Iron (Fe)", "iron"), ("Manganese (Mn)", "manganese"),
            ("Ammonium (NH4)", "ammonium"), ("Free CO2", "co2")]
    rows = []
    for i in range(0, len(ions), 2):
        a, b = ions[i], ions[i + 1]
        rows.append([a[0], fmt(g(a[1], 0), 2), b[0], fmt(g(b[1], 0), 2)])
    section("2. Feed Water Analysis (mg/L)", rows, ["Species", "mg/L", "Species", "mg/L"],
            [W * 0.30, W * 0.20, W * 0.30, W * 0.20])
    section("Feed Water Parameters", [
        ["Water type", g("water_type", "")], ["pH", fmt(g("feed_ph", 7), 2)],
        ["Charge balance error", fmt(g("charge_balance_pct", 0), 2, "%")],
        ["Temperature", fmt(g("temperature", 25), 1, "C")], ["TDS", fmt(g("calculated_tds", 0), 1, "mg/L")],
        ["Hardness", fmt(g("hardness", 0), 1, "mg/L as CaCO3")],
        ["Alkalinity", fmt(g("alkalinity", 0), 1, "mg/L as CaCO3")],
        ["Conductivity", fmt(g("conductivity", 0), 1, "uS/cm")],
        ["Turbidity / TSS / TOC / SDI",
         f"{fmt(g('Turbidity', 0), 2)} NTU / {fmt(g('TSS', 0), 2)} mg/L / {fmt(g('TOC', 0), 2)} mg/L / {fmt(g('sdi', 0), 2)}"],
    ])

    tw = treated_water()
    a = lambda x: str(x).replace("µ", "u").replace("°C", "C")
    story.append(Paragraph("3. Effluent - Treated Water after UF (UF Permeate)", s_h))
    story.append(tbl([["Feed flow", fmt(tw["feed_flow"], 1, "m3/hr")],
                      ["Effluent: treated water flow (net UF permeate)", fmt(tw["net"], 1, "m3/hr")],
                      ["UF waste flow (strainer + BW + FF + CEB)", fmt(tw["waste"], 1, "m3/hr")],
                      ["UF recovery", fmt(tw["recovery"], 1, "%")]], None, kv_w))
    wq = [W * 0.30, W * 0.20, W * 0.16, W * 0.18, W * 0.16]
    tw_head = ["Parameter", "Unit", "Feed", "UF permeate", "Removal %"]

    def tw_rows(rows):
        return [[r["param"], a(r["unit"]), fmt(r["feed"], 3), fmt(r["perm"], 3),
                 "-" if r["rem"] is None else fmt(r["rem"], 1)] for r in rows]

    story.append(Spacer(1, 6))
    story.append(tbl(tw_rows(tw["quality"]), tw_head, wq))
    if tw["ions"]:
        story.append(Spacer(1, 6))
        story.append(tbl(tw_rows(tw["ions"]), tw_head, wq))
    story.append(Spacer(1, 6))
    icon_ = {"ok": "OK", "warn": "WARNING", "info": "NOTE"}
    story.append(tbl([[icon_[lv], Paragraph(escape(a(tx)), s_cell)] for lv, tx in tw["checks"]],
                     ["Result", "Check against typical RO feed guidelines"], [W * 0.14, W * 0.86]))
    story.append(Paragraph("Dissolved ions pass through UF unchanged. Assumed removal: turbidity and TSS 99 %, TOC 20 % "
                           "(or the TOC Rejection in Additional Settings), SDI15 limited to 2.0.", s_cell))
    section("4. UF Design Basis", [
        ["Feed flow", fmt(g("uf_feed_flow", 0), 1, "m3/hr")],
        ["Filtrate flux", f"{fmt(g('uf_flux_gfd', 0), 1)} gfd"],
        ["Backwash flux", f"{fmt(g('uf_backwash_gfd', 0), 1)} gfd"],
        ["CEB flux / flow per unit", f"{fmt(g('uf_ceb_gfd', 0), 1)} gfd / {fmt(cl['unit']['ceb_flow'], 1)} m3/hr"],
        ["Required membrane area", fmt(g("uf_required_area", 0), 0, "m2")],
        ["Required modules (design)", fmt(g("uf_modules", 0), 0)],
        ["Special features", g("uf_feature", "")],
        ["Filtration duration", fmt(g("uf_filtration_duration", 0), 0, "min")],
        ["Acid CEB / Alkali CEB / CIP interval",
         f"{fmt(g('uf_acid_ceb', 0), 0)} hr / {fmt(g('uf_alk_ceb', 0), 0)} hr / {fmt(g('uf_cip_interval', 0), 0)} days"],
    ])

    section("5. System Configuration", [
        ["Online / standby / redundant units",
         f"{g('cfg_online_units', 0)} / {g('cfg_standby_units', 0)} / {g('cfg_redundant_units', 0)}"],
        ["Racks (or platforms) per unit", g("cfg_racks_per_unit", 0)],
        ["Modules per rack", g("cfg_modules_per_rack", 0)],
        ["Total modules", g("total_modules", 0)], ["Online modules", g("online_modules", 0)],
        ["Operating flux (while filtering)", fmt(g("operating_flux_gfd", 0), 1, "gfd")],
        ["Unit filtering time (BW / CEB downtime)", fmt(cl["avail"]["A"] * 100, 1, "%")],
        ["UF recovery", fmt(g("uf_recovery_calc", 0), 1, "%")],
        ["Backwash flow (per unit)", fmt(g("uf_backwash_flow", 0), 1, "m3/hr")],
        ["CIP flow (per unit)", fmt(g("uf_cip_flow", 0), 1, "m3/hr")],
        ["Operating / standby trains", f"{g('trains_online', 0)} / {g('standby_trains', 0)}"],
        ["Design check", Paragraph(escape(dc_txt), s_cell)],
    ])

    section("6. Backwash Protocol (seconds)", [
        ["Filtrate to level", g("bw_filtrate_to_level", 0)], ["Bottom backwash", g("bw_bottom_backwash", 0)],
        ["Top backwash", g("bw_top_backwash", 0)], ["Air scour", g("bw_air_scour", 0)],
        ["Forward flush", g("bw_forward_flush", 0)], ["Drain", g("bw_drain", 0)],
        ["Backwashes between air scour", g("bw_between_air_scour", 1)],
    ])

    ceb, cip_, unit = cl["ceb"], cl["cip"], cl["unit"]

    section("7. CEB Chemical Consumption (one unit cleaned at a time)", [
        ["CEB flow per unit", f"{fmt(unit['ceb_flow'], 1)} m3/hr ({fmt(unit['ceb_flow'] * 4.4029, 0)} gpm)"],
        ["Water per CEB event", fmt(ceb["event_vol"], 2, "m3")],
        ["CEB water loss (all online units)", fmt(ceb["loss_per_hr"], 2, "m3/hr")],
        ["Acid CEB / alkali CEB interval", f"{fmt(ceb['acid_interval'], 0)} h / {fmt(ceb['alk_interval'], 0)} h"],
    ])
    if ceb["rows"]:
        story.append(Spacer(1, 6))
        story.append(tbl([[r["step"], r["chem"], fmt(r["dose"], 0), amt(r["kg_h"], r["gal_h"], True),
                           amt(r["kg_event"], r["gal_event"]), amt(r["kg_month"], r["gal_month"])]
                          for r in ceb["rows"]],
                         ["Step", "Chemical", "Dose mg/L", "Feed rate", "Per CEB", "Per month"],
                         [W * 0.20, W * 0.18, W * 0.13, W * 0.17, W * 0.16, W * 0.16]))

    def on(flag, txt):
        return txt if cv(flag) else "Off"

    section("8. CIP Settings & Consumption (one unit cleaned at a time)", [
        ["Recycle temperature", fmt(cv("cip_temperature"), 0, "F")],
        ["Cycles: initial BW / rinse-soak / rinse BW",
         f"{cv('cip_initial_bw_cycles')} / {cv('cip_rinse_soak_cycles')} / {cv('cip_rinse_bw_cycles')}"],
        ["Mineral acid", on("cip_mineral_acid_enabled", f"{cv('cip_acid_type')} to pH {cv('cip_acid_ph')}")],
        ["Alkali", on("cip_alkali_enabled", f"NaOH(50) to pH {cv('cip_alkali_ph')}")],
        ["Oxidant", on("cip_oxidant_enabled", f"{cv('cip_oxidant_type')} {cv('cip_oxidant_dose')} mg/L")],
        ["CIP water source", g("cip_water_source", "")],
        ["CIP tank volume", f"{fmt(cip_['tank_gal'], 0)} gal ({fmt(cip_['tank_l'], 0)} L)"],
        ["CIP flow per unit / tank turnover",
         f"{fmt(unit['cip_flow'], 1)} m3/hr / {fmt(cip_['turnover_min'], 1)} min"],
        ["Heat-up energy per CIP", f"{fmt(cip_['heater_kwh'], 1)} kWh (+{fmt(cip_['d_t'], 1)} C)"],
        ["CIPs per month (all units)", fmt(cip_["events_month"], 2)],
    ])
    if cip_["rows"]:
        story.append(Spacer(1, 6))
        story.append(tbl([[r["step"], r["chem"], fmt(r["dose"], 0), amt(r["kg_event"], r["gal_event"]),
                           amt(r["kg_month"], r["gal_month"])] for r in cip_["rows"]],
                         ["Step", "Chemical", "Dose mg/L", "Per CIP", "Per month"],
                         [W * 0.24, W * 0.22, W * 0.16, W * 0.19, W * 0.19]))

    section("9. Pump Sizing", [
        ["Feed pump (max flow)", fmt(g("feed_pump_gpm", 0), 0), fmt(g("feed_pump_psi", 0), 1), fmt(g("feed_pump_head_ft", 0), 1), fmt(g("feed_pump_hp", 0), 2)],
        ["Backwash pump (BW / CEB)", fmt(g("bw_pump_gpm", 0), 0), fmt(g("backwash_pump_psi", 0), 1), fmt(g("bw_pump_head_ft", 0), 1), fmt(g("bw_pump_hp", 0), 2)],
        ["CIP pump", fmt(g("cip_pump_gpm", 0), 0), fmt(g("cip_pump_psi", 0), 1), fmt(g("cip_pump_head_ft", 0), 1), fmt(g("cip_pump_hp", 0), 2)],
    ], ["Pump", "Flow (gpm)", "Pressure (psi)", "Head (ft)", "Power (hp)"],
        [W * 0.32, W * 0.15, W * 0.18, W * 0.17, W * 0.18])

    def decor(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(BLUE)
        canvas.setLineWidth(1.2)
        canvas.line(18 * mm, A4[1] - 15 * mm, A4[0] - 18 * mm, A4[1] - 15 * mm)
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(NAVY)
        canvas.drawString(18 * mm, A4[1] - 12 * mm, APP_TITLE)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawRightString(A4[0] - 18 * mm, A4[1] - 12 * mm, str(project)[:60])
        canvas.drawString(18 * mm, 10 * mm, f"Generated {now}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=22 * mm, bottomMargin=18 * mm,
                            title=f"{APP_TITLE} - {project}", author="HSKH")
    doc.build(story, onFirstPage=decor, onLaterPages=decor)
    return buf.getvalue()


# =====================================================
# SESSION DEFAULTS
# =====================================================
defaults = {
    "project_name": _default_project_name(),
    "ca": 0.0, "mg": 0.0, "na": 0.0, "k": 0.0, "ba": 0.0, "sr": 0.0,
    "hco3": 0.0, "co3": 0.0, "co2": 0.0, "so4": 0.0, "cl": 0.0, "no3": 0.0,
    "fluoride": 0.0, "silica": 0.0, "boron": 0.0, "iron": 0.0, "manganese": 0.0,
    "temperature": 25.0, "feed_ph": 7.0,
    "Turbidity": 0.0, "TSS": 0.0, "TOC": 0.0, "sdi": 0.0,
    "calculated_tds": 0.0, "hardness": 0.0, "conductivity": 0.0, "alkalinity": 0.0,
    "uf_feed_flow": 50.0, "uf_recovery": 95.0,
    "water_type": "Municipal Water",
    "uf_module_area": 77.0,
    "trains_online": 2, "standby_trains": 1,
    "uf_vendor_saved": "DuPont (IntegraTec / Inge)",
    "uf_technology_saved": "PVDF Out-In",
    "uf_module_saved": "IntegraTec XP 77 IP",
}
for key, value in defaults.items():
    ss.setdefault(key, value)


# =====================================================
# NAVIGATION  (top tabs + sidebar tabs)
# =====================================================
hdr_ph = st.empty()                      # big title band - filled at the end of the run

if ss.get("nav_main") not in MAIN_TABS:
    ss["nav_main"] = MAIN_TABS[0]
if ss.get("nav_uf") not in UF_TABS:
    ss["nav_uf"] = UF_TABS[0]


def _cb_nav(key, value):
    ss[key] = value


def nav_buttons(box_key, labels, state_key, horizontal):
    """Tab-style navigation: the active tab is a filled (primary) button."""
    try:
        box = st.container(key=box_key)
    except TypeError:
        box = st.container()
    with box:
        if horizontal:
            for i, (col, label) in enumerate(zip(st.columns(len(labels)), labels)):
                with col:
                    st.button(label, key=f"ui_{state_key}_{i}", on_click=_cb_nav, args=(state_key, label),
                              type="primary" if ss[state_key] == label else "secondary")
        else:
            for i, label in enumerate(labels):
                st.button(label, key=f"ui_{state_key}_{i}", on_click=_cb_nav, args=(state_key, label),
                          type="primary" if ss[state_key] == label else "secondary")


nav_buttons("topnav", MAIN_TABS, "nav_main", True)
main = ss["nav_main"].split(" ", 1)[1]

uf_page = "Design"
with st.sidebar:
    md('<div class="sb-brand">💧 HSKH<small>Ultrafiltration Design</small></div>')
    side_status = st.empty()
    if main == "UF":
        md('<div class="sb-h">UF Sections</div>')
        nav_buttons("sidenav", UF_TABS, "nav_uf", False)
        uf_page = ss["nav_uf"].split(" ", 1)[1]
    else:
        md('<div class="sb-h">Project Snapshot</div>')
        gg = ss.get
        snap = [("Water", gg("water_type", "")), ("Feed flow", f"{gg('uf_feed_flow', 0):.1f} m³/hr"),
                ("Module", gg("selected_module", "-")), ("Total modules", gg("total_modules", 0)),
                ("Recovery", f"{gg('uf_recovery_calc', 0):.1f} %")]
        md("".join(f'<div class="sb-row"><span>{hesc(l)}</span><b>{hesc(str(v))}</b></div>' for l, v in snap))
        md('<div class="sb-h">Tip</div>'
           '<div class="sb-row"><span>Open the <b>UF</b> tab for Design, Configuration, Backwash, '
           'CEB, CIP and Additional Settings.</span></div>')

flash = ss.pop("_flash", None)
if flash:
    getattr(st, flash[0])(flash[1])
if ss.get("_theme_note"):
    st.info("A light-theme file (.streamlit/config.toml) was created. Stop and restart Streamlit once so every box and "
            "widget uses it.")


# =====================================================
# VIEW: PROJECTS  (all project information + project files)
# =====================================================
def view_projects():
    page_title("📁 Projects")

    with card("Project Information", "📋"):
        c = st.columns(3)
        with c[0]:
            w_text("Project name", "project_name")
            w_text("Project / case number", "pi_number")
        with c[1]:
            w_text("Client", "pi_client")
            w_text("Location", "pi_location")
        with c[2]:
            w_text("Prepared by", "pi_engineer")
            w_text("Date", "pi_date", datetime.now().strftime("%d %b %Y"))
        w_text("Application", "pi_application", "Cooling water treatment for boiler use")
        w_area("Notes", "pi_notes", height=80)

    with card("Project File", "💾"):
        c = st.columns([1, 1, 1.2, 1.4])
        with c[0]:
            st.button("🆕 New Project", key="ui_new", on_click=_cb_new)
        with c[1]:
            if st.button("💾 Save now", key="ui_save"):
                ss["_save_clicked"] = True
        with c[2]:
            w_check("Auto-save to folder", "autosave_disk", True)
        with c[3]:
            st.download_button("⬇ Download .uff", data=project_json(),
                               file_name=f"{_safe_name(ss.get('project_name', 'Project'))}.uff",
                               mime="application/json", key="ui_dl_uff")
        st.file_uploader("Load a project file (.uff) from your computer", type=["uff", "json"],
                         key="ui_upload", on_change=_cb_upload)
        st.caption(f"Every project is stored in its own folder under: {PROJECT_DIR}")

    with card("All Projects", "🗂"):
        q = st.text_input("Search projects", key="ui_search", placeholder="Type part of a project name…")
        items = [p for p in list_projects() if q.lower() in (p["name"] or "").lower()] if q else list_projects()
        cells = ["NEW"] + items
        current = str(ss.get("_last_path", ""))
        for r in range(0, len(cells), 3):
            cols = st.columns(3)
            for c, cell in zip(cols, cells[r:r + 3]):
                with c:
                    with card(prefix="pcard"):
                        if cell == "NEW":
                            md('<div class="pname">➕ Create New Project</div>'
                               '<div class="pmeta">Starts empty, gets its own folder</div>')
                            st.button("Create", key="ui_new2", on_click=_cb_new)
                        else:
                            is_cur = current.replace("\\", "/").endswith(cell["rel"])
                            md(
                                f'<div class="pname">{hesc(cell["name"] or "")}'
                                f'{" &nbsp;🟢" if is_cur else ""}</div>'
                                f'<div class="pmeta">Edited {_ago(cell["mtime"])}'
                                f'{" · " + hesc(str(cell["client"])) if cell["client"] else ""}</div>'
                                f'<div class="pmeta">{hesc(str(cell["module"] or "-"))} · '
                                f'{fmt(cell["flow"] or 0, 1)} m³/hr · {cell["modules"] or 0} modules</div>')
                            st.button("Open", key=f"ui_open_{cell['rel']}",
                                      on_click=_cb_open_path, args=(cell["rel"],))


# =====================================================
# PROCESS FLOW DIAGRAM  (full on System Design, a card under the title on every other page)
# =====================================================
def system_svg(active=None):
    """Original-style process schematic (left -> right).  Own symbol set:
    circle-and-triangle pumps, butterfly valves, hexagon strainer, horizontal fibre capsules in a module bank,
    wave-level tanks, chevron flow arrows and a different line style per stream
    (solid = feed / permeate, dashed = backwash, dash-dot = CIP, dotted = waste / air).
    `active` ('feed' | 'uf' | 'product') outlines the stage that belongs to the page being viewed."""
    g = ss.get
    GPM = 4.4029                                              # m3/h -> gpm
    cl = compute_cleaning()
    u, ceb, cip = cl["unit"], cl["ceb"], cl["cip"]

    feed_flow = float(g("uf_feed_flow", 0) or 0)
    rec = float(g("uf_recovery_calc", g("uf_recovery", 95.0)) or 0)
    prod = feed_flow * rec / 100
    waste = feed_flow - prod
    gross = float(g("gross_permeate", 0) or 0) or prod
    flux = float(g("operating_flux_gfd", 0) or 0)

    n_on, n_sb, n_red = (int(g(k, 0) or 0) for k in ("cfg_online_units", "cfg_standby_units", "cfg_redundant_units"))
    n_tot = n_on + n_sb + n_red
    mpr, rpu = int(g("cfg_modules_per_rack", 0) or 0), int(g("cfg_racks_per_unit", 1) or 1)
    tot_mod = int(g("total_modules", 0) or 0)
    mod = hesc(str(g("selected_module", "-")))
    wtype = hesc(str(g("water_type", "")))

    feed_gpm = feed_flow * GPM
    pump_gpm = float(g("feed_pump_gpm", 0) or 0) or feed_gpm
    pump_psi = float(g("feed_pump_psi", 0) or 0)
    bw_gpm, ceb_gpm = u["bw_flow"] * GPM, u["ceb_flow"] * GPM
    bw_psi = float(g("backwash_pump_psi", 0) or 0)
    cip_gpm, cip_psi = u["cip_flow"] * GPM, float(g("cip_pump_psi", 0) or 0)
    air_scfm = u["air_scfm"]
    strainer_um = float(g("strainer_size", 150.0) or 0)
    strainer_rec = float(g("strainer_recovery", 100.0) or 0)

    tank_on = g("storage_option", "BW + Filtrate") != "No Tank"
    vol_gal = max(cl["bw"]["event_vol"], ceb["event_vol"]) * 264.172 * float(g("bw_filtrate_factor", 100.0)) / 100
    tank_txt = f"{vol_gal:,.0f} gal" if tank_on else "No tank"

    HL = "#F28C28"
    C_FEED, C_PERM, C_CIP, C_WASTE, C_AIR, INK = "#0F766E", "#1D6FD6", "#7C3AED", "#EA580C", "#64748B", "#1E293B"

    def line(d, color, w=4, dash=None):
        da = f' stroke-dasharray="{dash}"' if dash else ""
        return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linecap="round" '
                f'stroke-linejoin="round"{da}/>')

    def chev(x, y, d, color):
        pts = {"r": "-5,-6 3,0 -5,6", "l": "5,-6 -3,0 5,6", "d": "-6,-5 0,3 6,-5", "u": "-6,5 0,-3 6,5"}[d]
        return (f'<polyline transform="translate({x},{y})" points="{pts}" fill="none" stroke="{color}" '
                f'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>')

    def pump(x, y, color, d="r"):
        tri = {"r": "-5,-7 8,0 -5,7", "l": "5,-7 -8,0 5,7"}[d]
        return (f'<g transform="translate({x},{y})"><circle r="15" fill="#fff" stroke="{color}" stroke-width="2.5"/>'
                f'<polygon points="{tri}" fill="{color}"/></g>')

    def valve(x, y, color):
        return (f'<g transform="translate({x},{y})"><line x1="0" y1="-7" x2="0" y2="-15" stroke="{INK}" stroke-width="2"/>'
                f'<line x1="-5" y1="-15" x2="5" y2="-15" stroke="{INK}" stroke-width="2.5" stroke-linecap="round"/>'
                f'<circle r="7" fill="#fff" stroke="{color}" stroke-width="2.5"/>'
                f'<line x1="0" y1="-7" x2="0" y2="7" stroke="{color}" stroke-width="2.5"/></g>')

    def strainer(x, y):
        return (f'<g transform="translate({x},{y})"><polygon points="-12,0 -6,-11 6,-11 12,0 6,11 -6,11" fill="#fff" '
                f'stroke="{C_FEED}" stroke-width="2.5"/><polyline points="-7,2 -3,-4 1,4 5,-3 8,1" fill="none" '
                f'stroke="{C_FEED}" stroke-width="1.6"/></g>')

    def blower(x, y):
        return (f'<g transform="translate({x},{y})"><circle r="15" fill="#fff" stroke="{C_AIR}" stroke-width="2.5"/>'
                + "".join(f'<path d="M0,0 L{9 * math.cos(math.radians(a)):.1f},{9 * math.sin(math.radians(a)):.1f}" '
                          f'stroke="{C_AIR}" stroke-width="3" stroke-linecap="round"/>' for a in (-90, 30, 150))
                + '</g>')

    def tank(x, y, w, h, color, cid, lines):
        wave = (f"M{x},{y + h * .42} q{w / 8},-9 {w / 4},0 t{w / 4},0 t{w / 4},0 t{w / 4},0 V{y + h} H{x} Z")
        s = (f'<clipPath id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12"/></clipPath>'
             f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="#F8FAFC" stroke="{color}" stroke-width="2.5"/>'
             f'<path d="{wave}" fill="{color}" fill-opacity=".30" clip-path="url(#{cid})"/>')
        for i, (t, sz, wt) in enumerate(lines):
            s += txt(x + w / 2, y + h * .45 + i * 17, t, sz, wt, INK, "middle")
        return s

    def txt(x, y, s, size=12, w=400, fill=INK, anchor="start"):
        return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{w}" fill="{fill}" '
                f'text-anchor="{anchor}">{s}</text>')

    def card_box(x, y, w, h, color, title, sub_):
        return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="#fff" stroke="{color}" stroke-width="2.5"/>'
                f'<rect x="{x}" y="{y}" width="{w}" height="26" rx="14" fill="{color}"/>'
                f'<rect x="{x}" y="{y + 14}" width="{w}" height="12" fill="{color}"/>'
                + txt(x + w / 2, y + 18, title, 12.5, 700, "#fff", "middle")
                + "".join(txt(x + w / 2, y + 48 + i * 16, t, sz, wt, INK, "middle") for i, (t, sz, wt) in enumerate(sub_)))

    def chip(x, y, w, label, value, color="#475569"):
        return (f'<rect x="{x}" y="{y}" width="{w}" height="26" rx="13" fill="#fff" stroke="{color}" stroke-width="1.5"/>'
                f'<text x="{x + 12}" y="{y + 17}" font-size="11.5" fill="{color}" font-weight="700">{label}'
                f'<tspan fill="{INK}" font-weight="500"> {value}</tspan></text>')

    # ---- stat chips ----
    chips = (chip(20, 8, 232, "Module", mod) + chip(260, 8, 150, "Units", f"{n_tot} ({n_on}+{n_sb}+{n_red})")
             + chip(418, 8, 196, "Modules", f"{n_tot}×({mpr}×{rpu}) = {tot_mod}")
             + chip(622, 8, 130, "Flux", f"{flux:.0f} gfd") + chip(760, 8, 150, "Recovery", f"{rec:.2f} %"))

    # ---- CEB chemical box ----
    ceb_t = []
    for i, r in enumerate(ceb["rows"][:4]):
        ceb_t.append(f'<path transform="translate(702,{93 + i * 16})" d="M0,-6 C5,1 5,5 0,5 C-5,5 -5,1 0,-6Z" fill="{C_CIP}"/>')
        ceb_t.append(txt(712, 97 + i * 16, f"{r['step'].replace(' CEB', '')}: {r['dose']:,.0f} mg/L {hesc(r['chem'])} · "
                                           f"{hesc(amt(r['kg_h'], r['gal_h'], True))}", 11))
    if not ceb_t:
        ceb_t.append(txt(702, 97, "No CEB chemical switched on", 11))

    # ---- cleaning-interval chips ----
    feat = g("uf_feature", "CEB only")
    acid_on = bool(cv("mineral_acid_enabled") or cv("organic_acid_enabled")) and feat != "mini-CIP only"
    alk_on = bool(cv("alkali_enabled") or cv("alkali_oxidant_enabled")) and feat != "mini-CIP only"
    iv = [("Filtration", f"{float(g('uf_filtration_duration', 25)):.0f} min"),
          ("Acid CEB", f"{float(g('uf_acid_ceb', 168)):.0f} h" if acid_on else "off"),
          ("Alkali/Ox CEB", f"{float(g('uf_alk_ceb', 24)):.0f} h" if alk_on else "off"),
          ("Disinfection", "on" if cv("disinfection_enabled") else "off"),
          ("mini-CIP", "on" if feat != "CEB only" else "off"),
          ("CIP", f"every {float(g('uf_cip_interval', 30)):.0f} d")]
    ivs = "".join(chip(20 + i * 160, 514, 152, a, b, "#334155") for i, (a, b) in enumerate(iv))

    # ---- membrane capsules (horizontal hollow-fibre modules) ----
    caps = ""
    for cy in (153, 203, 253):
        caps += (f'<rect x="432" y="{cy - 18}" width="178" height="36" rx="18" fill="#EEF4FA" stroke="#3B5B7C" stroke-width="2"/>'
                 + "".join(f'<line x1="446" y1="{cy + o}" x2="596" y2="{cy + o}" stroke="#7FB2E5" stroke-width="1.6"/>'
                           for o in (-9, -3, 3, 9)))

    hl = ""
    boxes = {"feed": (10, 150, 372, 140), "uf": (392, 96, 266, 214), "product": (688, 150, 306, 114)}
    if active in boxes:
        x, y, w, h = boxes[active]
        hl = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="{HL}" fill-opacity=".10" '
              f'stroke="{HL}" stroke-width="3" stroke-dasharray="8 5"/>')

    svg = f"""
<html><body style="margin:0;background:transparent;font-family:'Segoe UI',Arial,sans-serif;">
<svg viewBox="0 0 1000 570" width="1000" xmlns="http://www.w3.org/2000/svg"
     style="display:block;margin:0 auto;max-width:100%;height:auto;font-family:'Segoe UI',Arial,sans-serif;">
{hl}
{chips}

<!-- ===== streams ===== -->
{line("M130,203 H418", C_FEED, 4)}
{line("M622,203 H840", C_PERM, 4)}
{line("M760,203 V345", C_PERM, 4)}
{line("M700,385 H632 V262", C_PERM, 3, "9 6")}
{line("M300,90 H470 V105", C_CIP, 3, "12 4 2 4")}
{line("M560,105 V45 H230 V60", C_CIP, 3, "12 4 2 4")}
{line("M690,125 H600 V105", C_CIP, 3, "2 6")}
{line("M585,300 V470 H840", C_WASTE, 4, "1 8")}
{line("M315,395 H500 V300", C_AIR, 4, "1 8")}
<!-- module manifolds -->
{line("M418,153 V253", C_FEED, 4)}{line("M418,153 H432", C_FEED, 3)}{line("M418,253 H432", C_FEED, 3)}
{line("M622,153 V253", C_PERM, 4)}{line("M610,153 H622", C_PERM, 3)}{line("M610,253 H622", C_PERM, 3)}

<!-- ===== module bank ===== -->
<rect x="400" y="105" width="250" height="195" rx="16" fill="#F5F8FB" stroke="#3B5B7C" stroke-width="2" stroke-dasharray="3 0"/>
{txt(525, 124, f"UF bank · {n_tot} units", 11.5, 700, "#3B5B7C", "middle")}
{caps}
{txt(525, 292, mod, 10.5, 500, "#475569", "middle")}

<!-- ===== sources / sinks ===== -->
{card_box(20, 163, 110, 80, C_FEED, "FEED", [(f"{feed_gpm:,.0f} gpm", 15, 700), (wtype, 10.5, 400)])}
{txt(20, 262, f"TSS {float(g('TSS', 0)):.0f} mg/L · TOC {float(g('TOC', 0)):.0f} mg/L", 11, 400, "#475569")}
{txt(20, 276, f"Turbidity {float(g('Turbidity', 0)):.0f} NTU", 11, 400, "#475569")}
{card_box(840, 163, 140, 80, C_PERM, "NET FILTRATE", [(f"{prod * GPM:,.0f} gpm", 15, 700), ("UF permeate", 10.5, 400)])}
{card_box(840, 440, 140, 80, C_WASTE, "WASTE", [(f"{waste * GPM:,.0f} gpm", 15, 700), ("BW + FF + CEB", 10.5, 400)])}

<!-- ===== tanks ===== -->
{tank(700, 345, 120, 80, C_PERM, "wv1", [("Filtrate / BW tank", 11, 700), (tank_txt, 12, 600)])}
{tank(160, 60, 140, 62, C_CIP, "wv2", [("CIP tank", 11, 700), (f"{cip['tank_gal']:,.0f} gal", 12, 600)])}

<!-- ===== CEB dosing box ===== -->
<rect x="690" y="55" width="300" height="100" rx="12" fill="#fff" stroke="{C_CIP}" stroke-width="2.5"/>
{txt(702, 75, "CEB dosing (100 % chemical)", 12, 700, C_CIP)}
{"".join(ceb_t)}

<!-- ===== symbols ===== -->
{pump(190, 203, C_FEED)}{strainer(255, 203)}{valve(325, 203, C_FEED)}
{valve(700, 203, C_PERM)}{valve(520, 470, C_WASTE)}{valve(585, 372, C_WASTE)}
{pump(345, 90, C_CIP)}{pump(668, 385, C_PERM, "l")}{blower(300, 395)}

<!-- ===== flow chevrons ===== -->
{chev(150, 203, "r", C_FEED)}{chev(385, 203, "r", C_FEED)}
{chev(660, 203, "r", C_PERM)}{chev(805, 203, "r", C_PERM)}{chev(760, 300, "d", C_PERM)}{chev(690, 385, "l", C_PERM)}{chev(632, 290, "u", C_PERM)}
{chev(400, 90, "r", C_CIP)}{chev(400, 45, "l", C_CIP)}
{chev(585, 420, "d", C_WASTE)}{chev(700, 470, "r", C_WASTE)}
{chev(400, 395, "r", C_AIR)}{chev(500, 340, "u", C_AIR)}

<!-- ===== labels ===== -->
{txt(190, 235, "Feed pump", 12, 700, C_FEED, "middle")}{txt(190, 249, f"{pump_gpm:,.0f} gpm @ {pump_psi:.0f} psi", 10.5, 400, "#475569", "middle")}
{txt(262, 172, "Strainer", 11.5, 700, C_FEED, "middle")}{txt(262, 185, f"{strainer_um:.0f} µm · {strainer_rec:.0f} %", 10.5, 400, "#475569", "middle")}
{txt(330, 232, "Feed valve", 11, 400, "#475569", "middle")}
{txt(345, 55, "CIP pump", 11.5, 700, C_CIP, "middle")}{txt(345, 128, f"{cip_gpm:,.0f} gpm @ {cip_psi:.0f} psi", 10.5, 400, "#475569", "middle")}
{txt(700, 232, "Filtrate valve", 11, 400, "#475569", "middle")}
{txt(668, 340, "Backwash pump", 11.5, 700, C_PERM, "middle")}{txt(668, 420, f"BW {bw_gpm:,.0f} · CEB {ceb_gpm:,.0f} gpm @ {bw_psi:.0f} psi", 10.5, 400, "#475569", "middle")}
{txt(640, 185, f"Gross {gross * GPM:,.0f} gpm", 11, 600, C_PERM)}
{txt(300, 430, "Air scour", 11.5, 700, C_AIR, "middle")}{txt(300, 444, f"{air_scfm:,.0f} scfm", 10.5, 400, "#475569", "middle")}
{txt(520, 496, "Bottom drain", 11, 400, "#475569", "middle")}{txt(600, 376, "Drain", 11, 400, "#475569")}

<!-- ===== cleaning intervals & legend ===== -->
{ivs}
<g font-size="10.5" fill="#475569">
 <line x1="20" y1="556" x2="52" y2="556" stroke="{C_FEED}" stroke-width="4" stroke-linecap="round"/>{txt(58, 560, "Feed / permeate", 10.5, 400, "#475569")}
 <line x1="170" y1="556" x2="202" y2="556" stroke="{C_PERM}" stroke-width="3" stroke-dasharray="9 6" stroke-linecap="round"/>{txt(208, 560, "Backwash", 10.5, 400, "#475569")}
 <line x1="290" y1="556" x2="322" y2="556" stroke="{C_CIP}" stroke-width="3" stroke-dasharray="12 4 2 4" stroke-linecap="round"/>{txt(328, 560, "CIP / CEB chemicals", 10.5, 400, "#475569")}
 <line x1="470" y1="556" x2="502" y2="556" stroke="{C_WASTE}" stroke-width="4" stroke-dasharray="1 8" stroke-linecap="round"/>{txt(508, 560, "Waste", 10.5, 400, "#475569")}
 <line x1="580" y1="556" x2="612" y2="556" stroke="{C_AIR}" stroke-width="4" stroke-dasharray="1 8" stroke-linecap="round"/>{txt(618, 560, "Air", 10.5, 400, "#475569")}
</g>
</svg></body></html>"""
    return svg


def fill_flow_diagram():
    """Draw the flow diagram in the slot reserved by page_title() (called after the page has been built,
    so every number is current).  The stage that belongs to the open tab is outlined in orange."""
    ph = _FLOW_PH[0]
    if ph is None:
        return
    active = {"Feed": "feed", "UF": "uf", "Report": "product"}.get(main)
    with ph.container():
        with card("Process Flow Diagram", "🗺"):
            components.html(system_svg(active), height=600)


def view_system():
    page_title("🧩 System Design")
    feed, perm = compute_permeate()
    g = ss.get

    with card("Stream Summary", "📊"):
        sub("Feed")
        tiles([("Water type", g("water_type", "")), ("Flow", f"{g('uf_feed_flow', 0):.1f} m³/hr"),
               ("pH", f"{g('feed_ph', 7):.2f}"), ("Temp", f"{g('temperature', 25):.1f} °C"),
               ("TDS", f"{g('calculated_tds', 0):.0f} mg/L"), ("Turbidity", f"{g('Turbidity', 0):.2f} NTU"),
               ("TOC", f"{g('TOC', 0):.1f} mg/L"), ("SDI", f"{g('sdi', 0):.1f}")])
        sub("UF")
        tiles([("Module", g("selected_module", "-")), ("Total modules", g("total_modules", 0)),
               ("Online modules", g("online_modules", 0)), ("Flux", f"{g('operating_flux_gfd', 0):.1f} gfd"),
               ("Recovery", f"{g('uf_recovery_calc', 0):.1f} %"),
               ("Trains", f"{g('trains_online', 0)} + {g('standby_trains', 0)}")])
        sub("Product (UF permeate)")
        tiles([("TDS", f"{perm['TDS']:.0f} mg/L"), ("Turbidity", f"{perm['Turbidity']:.3f} NTU"),
               ("TSS", f"{perm['TSS']:.3f} mg/L"), ("TOC", f"{perm['TOC']:.2f} mg/L"),
               ("SDI", f"{perm['SDI']:.1f}"), ("pH", f"{perm['pH']:.2f}")])

    render_design_check(design_check())

    with card("Feed vs UF Permeate Quality", "💧"):
        show_df(pd.DataFrame({"Parameter": list(feed.keys()), "Feed Water": list(feed.values()),
                              "UF Permeate": list(perm.values())}), hide_index=True)


# =====================================================
# VIEW: FEED
# =====================================================
def _cb_apply_balance(changes):
    """Write the balanced concentrations into the stored data (inputs refresh on the next run)."""
    for k, v in changes.items():
        ss[k] = v
        SAVED[k] = v
    names = ", ".join(f"{chem.IONS[k][0]} → {v:.2f} mg/L" for k, v in changes.items())
    ss["_flash"] = ("success", f"Water analysis balanced: {names}")


def _cb_set_value(key, value):
    ss[key] = value
    SAVED[key] = value


def view_feed():
    page_title("💧 Feed Water")

    with card("Import Water Analysis (IMS)", "📂"):
        c = st.columns([4, 1])
        uploaded_file = c[0].file_uploader("IMS Excel file", type=["xlsx"], key="ui_ims_upload",
                                           label_visibility="collapsed")
        if c[1].button("Load file", key="ui_ims_load"):
            if uploaded_file is None:
                st.warning("Please select IMS Excel file")
            else:
                df = pd.read_excel(uploaded_file, header=1, engine="openpyxl").dropna(how="all")
                water = dict(zip(df["Species"].astype(str).str.strip(), df["Raw water"]))
                mapping = {
                    "Calcium": "ca", "Magnesium": "mg", "Sodium": "na", "Potassium": "k",
                    "Ammonium": "ammonium", "Strontium": "sr", "Barium": "ba", "Fluoride": "fluoride",
                    "Chloride": "cl", "Sulfate": "so4", "Nitrate": "no3",
                    "Carbonate": "co3", "Bicarbonate": "hco3", "Boron": "boron",
                    "Silica": "silica", "pH": "feed_ph", "CO2": "co2",
                    "Turbidity": "Turbidity", "TSS": "TSS", "TOC": "TOC", "SDI": "sdi",
                }
                for species, key in mapping.items():
                    default = 7.0 if key == "feed_ph" else 0.0
                    value = water.get(species, default)
                    value = default if pd.isna(value) else float(value)
                    ss[key] = value
                    SAVED[key] = value
                st.success("✅ IMS Water Analysis Loaded Successfully")

    with card("Feed Parameters", "⚙️"):
        p1, p2, p3 = st.columns([1.2, 1.4, 1])
        with p1:
            water_types = ["UF Permeate", "Softened Water", "Well Water", "Ground Water",
                           "Municipal Water", "Surface Water", "Brackish Water", "Sea Water"]
            water_type = w_select("Water Type", water_types, "water_type", "Municipal Water")
        sdi_requirements = {
            "UF Permeate": ("SDI < 1", "good"), "Softened Water": ("SDI < 3", "good"),
            "Well Water": ("SDI < 3", "good"), "Ground Water": ("SDI < 3", "good"),
            "Municipal Water": ("SDI < 5", "warn"), "Surface Water": ("SDI < 5", "warn"),
            "Brackish Water": ("Membrane pretreatment, SDI < 3", "bad"),
            "Sea Water": ("Conventional pretreatment + UF, SDI < 3", "bad"),
        }
        sdi_text, sdi_cls = sdi_requirements[water_type]
        with p2:
            md('<div style="height:.5rem"></div>')
            tiles([("Recommended feed requirement", sdi_text, sdi_cls)])
        with p3:
            w_number("UF Feed Flow (m³/hr)", "uf_feed_flow", 50.0)

    with card("Feed Water Analysis", "🧪"):
        sub("Cations (mg/L)")
        c = st.columns(7)
        with c[0]: w_number("Calcium (Ca)", "ca", 0.0)
        with c[1]: w_number("Magnesium (Mg)", "mg", 0.0)
        with c[2]: w_number("Sodium (Na)", "na", 0.0)
        with c[3]: w_number("Potassium (K)", "k", 0.0)
        with c[4]: w_number("Ammonium (NH4)", "ammonium", 0.0)
        with c[5]: w_number("Barium (Ba)", "ba", 0.0)
        with c[6]: w_number("Strontium (Sr)", "sr", 0.0)
        sub("Anions (mg/L)")
        c = st.columns(6)
        with c[0]: w_number("Bicarbonate (HCO3)", "hco3", 0.0)
        with c[1]: w_number("Carbonate (CO3)", "co3", 0.0)
        with c[2]: w_number("Sulphate (SO4)", "so4", 0.0)
        with c[3]: w_number("Chloride (Cl)", "cl", 0.0)
        with c[4]: w_number("Nitrate (NO3)", "no3", 0.0)
        with c[5]: w_number("Fluoride (F)", "fluoride", 0.0)
        sub("Metals, neutral species, temperature & pH")
        c = st.columns(7)
        with c[0]: w_number("Silica (SiO2) mg/L", "silica", 0.0)
        with c[1]: w_number("Boron (B) mg/L", "boron", 0.0)
        with c[2]: w_number("Iron (Fe) mg/L", "iron", 0.0)
        with c[3]: w_number("Manganese (Mn) mg/L", "manganese", 0.0)
        with c[4]: w_number("Free CO2 mg/L", "co2", 0.0)
        with c[5]: w_number("Temperature (°C)", "temperature", 25.0)
        with c[6]: w_number("pH", "feed_ph", 7.0)
        sub("Particulates & organics")
        c = st.columns(6)
        with c[0]: w_number("Turbidity (NTU)", "Turbidity", 0.0)
        with c[1]: w_number("TSS (mg/L)", "TSS", 0.0)
        with c[2]: w_number("TOC (mg/L)", "TOC", 0.0)
        with c[3]: w_number("SDI15", "sdi", 0.0)

    # ---- ion balance (see water_chemistry.py) ----
    w = {k: float(ss.get(k, 0) or 0) for k in chem.ION_KEYS + ("silica", "boron")}
    ph = float(ss.get("feed_ph", 7.0))
    temp = float(ss.get("temperature", 25.0))
    res = chem.analyze(w, ph, temp)

    ss["calculated_tds"] = res["tds"]
    ss["hardness"] = res["hardness"]
    ss["conductivity"] = res["conductivity"]
    ss["alkalinity"] = res["alkalinity"]
    ss["charge_balance_pct"] = res["cbe_pct"]
    ss["raw_ph"] = ph
    ss["bicarbonate"] = w["hco3"]
    ss["carbonate"] = w["co3"]

    with card("Charge Balance", "⚖️"):
        cls = {"OK": "good", "Review": "warn", "Fail": "bad"}[res["status"]]
        tiles([("Cations", f"{res['cation_total']:.3f} meq/L"), ("Anions", f"{res['anion_total']:.3f} meq/L"),
               ("Difference (cat − an)", f"{res['diff_meq']:+.3f} meq/L"),
               ("Charge balance error", f"{res['cbe_pct']:+.2f} % · {res['status']}", cls)])
        if res["status"] != "OK" and (res["cation_total"] + res["anion_total"]) > 0:
            if res["diff_meq"] > 0:
                st.warning("Excess cations - an anion (Cl⁻, SO₄²⁻, HCO₃⁻, NO₃⁻) is missing or too low. "
                           "Check the analysis, or use Auto balance below.")
            else:
                st.warning("Excess anions - a cation (Na⁺, Ca²⁺, Mg²⁺, K⁺) is missing or too low. "
                           "Check the analysis, or use Auto balance below.")

        def ion_df(kind, total):
            rows = [(lab, mg, meq) for key, lab, kd, mg, meq in res["rows"]
                    if kd == kind and (meq > 0 or key in ("h", "oh"))]
            df = pd.DataFrame({
                "Ion": [r[0] for r in rows] + ["Total"],
                "mg/L": [round(r[1], 2) for r in rows] + [None],
                "meq/L": [round(r[2], 4) for r in rows] + [round(total, 4)],
                "% of group": [round(r[2] / total * 100, 1) if total > 0 else 0.0 for r in rows] + [100.0 if total > 0 else 0.0],
            })
            return df

        t1, t2 = st.columns(2)
        with t1:
            sub("Cations")
            show_df(ion_df("cation", res["cation_total"]), hide_index=True)
        with t2:
            sub("Anions")
            show_df(ion_df("anion", res["anion_total"]), hide_index=True)

        sub("Auto balance")
        b1, b2 = st.columns([3, 1])
        with b1:
            method = w_select("Balance using", list(chem.BALANCE_METHODS), "balance_method")
        bal = chem.auto_balance(w, ph, temp, method)
        with b2:
            md('<div style="height:.5rem"></div>')
            st.button("⚖️ Apply balance", key="ui_apply_balance", on_click=_cb_apply_balance,
                      args=(bal["changes"],), disabled=not bal["changes"])
        if bal["changes"]:
            tiles([(f"{chem.IONS[k][0]}  (now → balanced)", f"{w[k]:.2f} → {v:.2f} mg/L")
                   for k, v in bal["changes"].items()])
            if abs(bal["residual_meq"]) > 0.01:
                st.warning(f"This method cannot fully balance the water ({bal['residual_meq']:+.3f} meq/L "
                           f"remains). Choose Na⁺ / Cl⁻ instead.")
        else:
            st.success("✅ Cations and anions are already balanced.")

    with card("Calculated Water Quality", "🧮"):
        tiles([("TDS", f"{res['tds']:.1f} mg/L"), ("Hardness", f"{res['hardness']:.1f} mg/L CaCO3"),
               ("Alkalinity", f"{res['alkalinity']:.1f} mg/L CaCO3"),
               ("Conductivity (est.)", f"{res['conductivity']:.0f} µS/cm"),
               ("Ionic strength", f"{res['ionic_strength']:.4f} mol/L")])
        if ss.get("Turbidity", 0) > 50:
            st.warning("⚠ High turbidity - consider clarification before UF")
        if ss.get("sdi", 0) > 5:
            st.warning("⚠ High SDI may reduce UF performance")
        if ss.get("iron", 0) > 0.3:
            st.warning("⚠ Iron may increase membrane fouling")
        if ss.get("manganese", 0) > 0.1:
            st.warning("⚠ Manganese may increase membrane fouling")
        if ss.get("TOC", 0) > 10:
            st.warning("⚠ High TOC may increase CEB/CIP frequency")

    with card("pH & Carbonate System", "🧬"):
        co2_entered = float(ss.get("co2", 0) or 0)
        co2_calc = chem.co2_from_ph(w["hco3"], ph, temp)
        ph_calc = chem.ph_from_co2(w["hco3"], co2_entered, temp)
        ph_neutral = chem.ph_for_neutrality(w, temp)
        tiles([("Feed pH", f"{ph:.2f}"), ("H⁺ / OH⁻", f"{res['h_meq']:.1e} / {res['oh_meq']:.1e} meq/L"),
               ("CO₂ at this pH & HCO₃⁻", f"{co2_calc:.1f} mg/L"), ("CO₂ entered", f"{co2_entered:.1f} mg/L"),
               ("pH from HCO₃⁻ + CO₂", f"{ph_calc:.2f}" if ph_calc else "-"),
               ("pH for charge neutrality", f"{ph_neutral:.2f}" if ph_neutral else "not reachable")])
        c1, c2 = st.columns([1, 3])
        with c1:
            st.button("Use calculated CO₂", key="ui_use_co2", on_click=_cb_set_value,
                      args=("co2", round(co2_calc, 2)), disabled=w["hco3"] <= 0)
        with c2:
            st.caption("CO₂ is estimated from pH and bicarbonate (25 °C-corrected pK₁). The neutrality pH is where "
                       "cations = anions; if the ions are far out of balance it cannot be reached by pH alone.")


# =====================================================
# UF PAGES
# =====================================================
def uf_strip():
    g = ss.get
    with card():
        tiles([("Module", g("selected_module", "-")), ("Feed flow", f"{g('uf_feed_flow', 0):.1f} m³/hr"),
               ("Total modules", g("total_modules", 0)), ("Operating flux", f"{g('operating_flux_gfd', 0):.1f} gfd"),
               ("Recovery", f"{g('uf_recovery_calc', 0):.1f} %")])


def view_uf_design():
    page_title("🔷 UF · Design")
    uf_strip()

    left, right = st.columns([1, 1.6])
    with left:
        with card("Feed Flow & Module Selection", "🧱"):
            uf_feed_flow = w_number("Feed Flow (m³/hr)", "uf_feed_flow", 50.0)
            vendor, uf_technology, module, selected = vendor_selector()

            ss["selected_module_data"] = selected
            ss["selected_module_name"] = module
            ss["selected_module"] = module
            ss["uf_module_area"] = selected["area"]
            ss["uf_module_flux"] = selected["flux_gfd"]
            module_area = selected["area"]

            length_txt = (f"{selected['length']:,} mm" if isinstance(selected["length"], (int, float)) else "N/A")
            tmp_txt = f"{selected['tmp']} bar" if isinstance(selected["tmp"], (int, float)) else "N/A"
            fid_txt = f"{selected['id']} mm" if isinstance(selected["id"], (int, float)) else "N/A"
            tiles([("Module area", f"{module_area} m²"), ("Length", length_txt),
                   ("Max TMP", tmp_txt), ("Fiber ID", fid_txt),
                   ("Material", selected["material"]), ("Mode", selected["mode"]),
                   ("Mounting", selected["mounting"]), ("Orientation", selected["orientation"])])

    with right:
        mk = module.replace(" ", "_")      # per-module keys: each module remembers its own values
        with card("Design Flux & Flow Rates", "💧"):
            c1, c2, c3 = st.columns(3)
            with c1:
                flux_gfd = w_number("Filtrate Flux (GFD)", f"flux_{mk}", float(selected["flux_gfd"]),
                                    min_value=10.0, max_value=80.0)
                air_flow = w_number("Air Flow (scfm/module)", f"air_{mk}", float(selected["air_flow"]))
            with c2:
                backwash_gfd = w_number("Backwash Flux (GFD)", f"bwf_{mk}", float(selected["backwash_gfd"]))
                forward_flush = w_number("Forward Flush (gpm/module)", f"ff_{mk}",
                                         float(selected["forward_flush"]))
            with c3:
                ceb_gfd = w_number("CEB Flux (GFD)", f"cebf_{mk}", float(selected["ceb_gfd"]))
                cip_recycle_in = w_number("CIP Recycle (gpm/module)", f"cip_{mk}",
                                          float(selected["cip_recycle"]))

        with card("Special Features & Cleaning Intervals", "🕒"):
            c1, c2 = st.columns([1.2, 1])
            with c1:
                w_radio("UF Special Features", ["CEB only", "mini-CIP only", "CEB and mini-CIP"], "uf_feature")
                w_check("Adjust pH / Oxidant / Coagulant", "uf_adjust_chem", False)
            with c2:
                w_number("Filtration Duration (min)", "uf_filtration_duration", 25.0)
            c1, c2, c3 = st.columns(3)
            with c1: w_number("Acid CEB Interval (hr)", "uf_acid_ceb", 168.0)
            with c2: w_number("Alkali/Oxidant CEB (hr)", "uf_alk_ceb", 24.0)
            with c3: w_number("CIP Interval (days)", "uf_cip_interval", 30.0)

    flux = flux_gfd * 1.699            # GFD -> LMH
    backwash_flux = backwash_gfd * 1.699
    ceb_flux = ceb_gfd * 1.699
    n_exact = required_modules_exact(uf_feed_flow, flux_gfd, module_area, compute_cleaning())
    required_modules = max(math.ceil(n_exact - 1e-9), 1)
    required_area = n_exact * module_area
    ceb_flow = (required_area * ceb_flux) / 1000

    ss.update({
        "uf_flux": flux, "uf_flux_gfd": flux_gfd,
        "uf_backwash_flux": backwash_flux, "uf_backwash_gfd": backwash_gfd,
        "uf_ceb_flux": ceb_flux, "uf_ceb_gfd": ceb_gfd, "uf_ceb_flow": ceb_flow,
        "uf_required_area": required_area, "uf_modules": required_modules,
        "uf_air_flow": air_flow, "cip_recycle_input": cip_recycle_in, "uf_forward_flush": forward_flush,
    })

    with card("Design Results", "📐"):
        tiles([("Required membrane area", f"{required_area:,.0f} m²"),
               ("Required modules", required_modules), ("CEB flow (all modules)", f"{ceb_flow:.1f} m³/hr"),
               ("Filtrate flux", f"{flux_gfd:.1f} gfd"), ("Backwash flux", f"{backwash_gfd:.1f} gfd"),
               ("CEB flux", f"{ceb_gfd:.1f} gfd"),
               ("Filtering time (unit availability)", f"{compute_cleaning()['avail']['A'] * 100:.1f} %")])

    check_box = st.container()          # design check goes BELOW the selection / design cards
    with check_box:
        render_design_check(design_check(live={"uf_feed_flow": uf_feed_flow, "uf_flux_gfd": flux_gfd,
                                               "uf_modules": required_modules}))


def view_uf_configuration():
    page_title("⚙️ UF · Configuration")

    feed_flow = max(float(ss.get("uf_feed_flow", 50.0)), 0.001)
    modules_required = ss.get("uf_modules", 1)
    recovery = ss.get("uf_recovery", 95.0)

    vendor = ss.get("uf_vendor_saved", "")
    module_name = ss.get("selected_module", "")
    module_data = ss.get("selected_module_data", {})

    if not module_data:
        st.warning("No module selected yet. Choose a vendor and module on the Design section first. "
                   "Using DuPont XP 77 defaults for now.")

    module_area_m2 = module_data.get("area", 77.0)
    mounting = module_data.get("mounting", "Rack")
    orientation = module_data.get("orientation", "Vertical")

    rules = dict(rack_rules(vendor))
    if mounting == "Open Platform":
        rules.update(min=1, max=100, sizes=None, default=min(rules["default"], 100), verified=False,
                     note="Open-platform module: rack-size limit not applied. Confirm the skid layout with the vendor.")

    with card():
        tiles([("Vendor", vendor or "N/A"), ("Module", module_name or "N/A"),
               ("Area", f"{module_area_m2} m²"), ("Mounting", mounting), ("Orientation", orientation)])

    c_left, c_right = st.columns(2)
    with c_left:
        with card("Train Configuration", "🚂"):
            a, b = st.columns(2)
            with a: trains_online = w_number("Operating Trains", "trains_online", 2, min_value=1)
            with b: standby_trains = w_number("Standby Trains", "standby_trains", 1, min_value=0)
            total_trains = trains_online + standby_trains
    with c_right:
        with card("Recovery & Cleaning", "♻️"):
            a, b, c = st.columns(3)
            with a:
                uf_recovery_input = w_number("UF Recovery (%)", "uf_recovery_input", float(recovery),
                                             min_value=85.0, max_value=99.9)
            with b: w_number("Backwash (sec)", "cfg_bw_duration", 30.0)
            with c: w_number("CIP (hr)", "cfg_cip_duration", 4.0)

    with card("System Configuration", "🧩"):
        a, b = st.columns(2)
        with a:
            standby_option = w_radio("Standby Option",
                                     ["Constant operating flux, variable system output",
                                      "Constant system output, variable operating flux"], "standby_option")
        with b:
            w_select("Storage Tank Option", ["BW + Filtrate", "Filtrate Only", "No Tank"], "storage_option")

    unit_label = "Racks/Unit" if mounting == "Rack" else "Platforms/Unit"
    with card("Selected Configuration", "🏗"):
        c1, c2, c3, c4, c5 = st.columns(5)
        with c1:
            racks_per_unit = w_number(unit_label, "cfg_racks_per_unit", 1, min_value=1)
        with c2:
            mpr_key = f"cfg_modules_per_rack_{vendor}_{mounting}"
            if rules["sizes"]:
                sizes = rules["sizes"]
                modules_per_rack = w_select("Modules/Rack", sizes, mpr_key,
                                            rules["default"] if rules["default"] in sizes else sizes[0])
            else:
                modules_per_rack = w_number("Modules/Rack", mpr_key, int(rules["default"]),
                                            min_value=int(rules["min"]), max_value=int(rules["max"]))
        with c3: online_units = w_number("Online Units", "cfg_online_units", 2, min_value=1)
        with c4: standby_units = w_number("Standby Units", "cfg_standby_units", 0, min_value=0)
        with c5: redundant_units = w_number("Redundant Units", "cfg_redundant_units", 1, min_value=0)
        st.caption(rules["note"] + ("" if rules["verified"] else "  (generic - please verify)"))

        total_units = online_units + standby_units + redundant_units
        total_racks = racks_per_unit * total_units
        modules_per_unit = racks_per_unit * modules_per_rack
        total_modules = total_units * modules_per_unit
        online_modules = online_units * modules_per_unit

        cl0 = compute_cleaning()           # availability depends on the cycle durations, not on the unit size
        fm = flux_model(feed_flow, online_modules, module_area_m2, cl0)
        flow_gpm = feed_flow * 4.4029
        online_area_ft2 = fm["area_ft2"]
        operating_flux_gfd = fm["op_flux_gfd"]

        tiles([("Total units", total_units), ("Total racks", total_racks),
               ("Modules / unit", modules_per_unit), ("Total modules", total_modules),
               ("Online modules", online_modules), ("Operating flux (filtering)", f"{operating_flux_gfd:.2f} gfd"),
               ("Filtering time", f"{fm['A'] * 100:.1f} %")])

        design_flux_gfd = ss.get("uf_flux_gfd")
        if design_flux_gfd and operating_flux_gfd > design_flux_gfd:
            st.warning(f"Operating flux ({operating_flux_gfd:.1f} gfd) is above the design flux "
                       f"({design_flux_gfd:.1f} gfd). Add modules or units.")
        if modules_required > online_modules:
            st.warning(f"Design needs {modules_required} modules online; this configuration has only {online_modules}.")

    # ---- hydraulics ----
    bw_gfd = ss.get("uf_backwash_gfd", module_data.get("backwash_gfd", 58.9))
    ceb_gfd = ss.get("uf_ceb_gfd", module_data.get("ceb_gfd", bw_gfd))
    ff_gpm_module = ss.get("uf_forward_flush", module_data.get("forward_flush", 0.0))
    cip_recycle = ss.get("cip_recycle_input", module_data.get("cip_recycle", 6.6))

    unit_area_m2 = modules_per_unit * module_area_m2
    backwash_flow = unit_area_m2 * (bw_gfd * 1.699) / 1000
    ff_flow = modules_per_unit * ff_gpm_module * 0.2271
    cip_flow = modules_per_unit * cip_recycle * 0.2271

    # ---- recommended configurations ----
    candidates = rules["sizes"] or [x for x in (6, 8, 12, 16, 18, 22, 24, 30, 36, 40, 48, 60)
                                    if rules["min"] <= x <= rules["max"]]
    rows = []
    for racks_unit in (1, 2):
        for mpr in candidates:
            mod_unit = mpr * racks_unit
            online = max(1, math.ceil(modules_required / mod_unit))
            flux_opt = flux_model(feed_flow, online * mod_unit, module_area_m2, cl0)["op_flux_gfd"]
            rows.append([online, 0, online + 1, 1, mpr, racks_unit, mod_unit,
                         online * mod_unit, (online + 1) * mod_unit,
                         round(flux_opt, 1), online * mod_unit - modules_required])
    config_df = pd.DataFrame(rows, columns=[
        "Online Units", "Standby Units", "Total Units", "Max Offline BW/CEB",
        "Modules/Rack", unit_label, "Modules/Unit", "Online Modules",
        "Total Modules", "Flux (gfd)", "Spare Modules vs Design"])
    config_df = config_df.sort_values(["Total Modules", "Online Units"]).head(12)

    with card(f"Recommended Configurations - {module_name or 'selected module'}", "⭐"):
        st.caption(f"Based on {modules_required} modules required by the Design section "
                   f"(1 redundant unit for BW/CEB).")
        show_df(config_df, hide_index=True)

    # ---- UF recovery (water balance: strainer + backwash + forward flush + CEB) ----
    cl = compute_cleaning(mods_unit=modules_per_unit, online_units=online_units, total_units=total_units)
    strainer_loss = feed_flow * (1 - float(ss.get("strainer_recovery", 100.0)) / 100)
    bw_loss_per_hr = cl["bw"]["loss_hr"]
    ff_loss_per_hr = cl["bw"]["ff_loss_hr"]
    ceb_loss_per_hr = cl["ceb"]["loss_per_hr"]
    waste_flow = strainer_loss + bw_loss_per_hr + ff_loss_per_hr + ceb_loss_per_hr
    gross_permeate = feed_flow - strainer_loss - ff_loss_per_hr - cl["ceb"]["ff_loss_hr"]
    net_permeate = feed_flow - waste_flow
    uf_recovery = max(0, min(99.9, (net_permeate / feed_flow) * 100))

    with card("Results", "📈"):
        tiles([("UF recovery", f"{uf_recovery:.1f} %"), ("Net permeate", f"{net_permeate:.1f} m³/hr"),
               ("Gross permeate", f"{gross_permeate:.1f} m³/hr"), ("Waste (strainer+BW+FF+CEB)", f"{waste_flow:.2f} m³/hr"),
               ("Backwash flow", f"{backwash_flow:.1f} m³/hr"),
               ("CIP flow", f"{cip_flow:.1f} m³/hr"), ("Operating trains", trains_online),
               ("Standby trains", standby_trains), ("Total trains", total_trains),
               ("Modules / train", math.ceil(modules_required / trains_online))])

    check_box = st.container()          # design check goes BELOW the configuration cards
    with check_box:
        render_design_check(design_check(live={
            "online_modules": online_modules, "total_modules": total_modules, "uf_recovery_calc": uf_recovery,
            "uf_recovery_input": uf_recovery_input, "cfg_online_units": online_units,
            "cfg_standby_units": standby_units, "cfg_redundant_units": redundant_units,
            "trains_online": trains_online, "standby_trains": standby_trains}))

    ss.update({
        "uf_recovery": uf_recovery_input, "uf_recovery_calc": uf_recovery,
        "uf_trains_online": trains_online, "uf_trains_standby": standby_trains,
        "uf_modules_per_train": modules_per_unit,
        "uf_backwash_flow": backwash_flow, "uf_cip_flow": cip_flow,
        "online_modules": online_modules, "total_modules": total_modules,
        "operating_flux_gfd": operating_flux_gfd, "unit_availability": cl["avail"]["A"],
        "gross_permeate": gross_permeate,
        "cfg_modules_per_rack": modules_per_rack, "cfg_standby_option": standby_option,
    })


def view_uf_backwash():
    page_title("🔄 UF · Backwash")
    uf_strip()

    c1, c2, c3 = st.columns(3)
    with c1:
        with card("Backwash Temperature", "🌡"):
            w_number("Temperature (°F)", "bw_temperature", 66.0)
            w_check("Use design temperature from feed water", "bw_use_design_temp", True)
    with c2:
        with card("Water Source", "🚰"):
            w_select("Backwash Water Source", ["UF Filtrate", "RO Permeate (external)"], "bw_source")
            w_select("Forward Flush Water Source", ["UF Filtrate", "RO Permeate (external)"], "ff_source")
    with c3:
        with card("Backwash Protocol", "📜"):
            w_select("Protocol", ["Normal Protocol", "Short Protocol"], "bw_protocol")

    with card("Backwash Oxidant", "🧴"):
        c1, c2, c3 = st.columns([1, 2, 1])
        with c1: oxidant_on = w_toggle("Oxidant", "oxidant_enabled", False)
        with c2:
            w_select("Chemical", ["Sodium Hypochlorite", "Hydrogen Peroxide", "Chloramine"],
                     "bw_oxidant_chem", disabled=not oxidant_on)
        with c3: w_number("mg/L", "bw_oxidant_dose", 0.0, disabled=not oxidant_on)

    sel = ss.get("selected_module_data", {})
    air_off = bool(sel) and sel.get("verified", True) and sel.get("air_flow", 1) == 0
    ff_off = bool(sel) and sel.get("verified", True) and sel.get("forward_flush", 1) == 0

    def dur(label, key, default, off=False):
        if off:
            return st.number_input(label, value=0.0, disabled=True, key=key + "_off")
        return w_number(label, key, float(default))

    with card("Durations (seconds)", "⏱"):
        if sel:
            st.caption(f"Module: {ss.get('selected_module', '')}"
                       + ("  |  no air scour for this module" if air_off else "")
                       + ("  |  no forward flush for this module" if ff_off else ""))
        d1, d2, d3, d4 = st.columns(4)
        with d1:
            dur("Filtrate to Level (sec)", "bw_filtrate_to_level", 0.0)
            dur("Bottom Backwash (sec)", "bw_bottom_backwash", 30.0)
        with d2:
            dur("Air Scour (sec)", "bw_air_scour", 20.0, air_off)
            dur("Forward Flush (sec)", "bw_forward_flush", 45.0, ff_off)
        with d3:
            dur("Drain (sec)", "bw_drain", 30.0)
            dur("Lumen Fill (sec)", "bw_lumen_fill", 0.0)
        with d4:
            dur("Top Backwash (sec)", "bw_top_backwash", 30.0)
            w_number("Backwashes Between Air Scour", "bw_between_air_scour", 1, min_value=0)

    cl = compute_cleaning()
    u, b = cl["unit"], cl["bw"]
    with card("Unit Hydraulics (one unit)", "💧"):
        tiles([("Backwash flow", f"{u['bw_flow']:.1f} m³/hr · {u['bw_flow'] * 4.4029:.0f} gpm"),
               ("Backwash water / event", f"{b['event_vol']:.2f} m³"),
               ("Backwash water loss (all online units)", f"{b['loss_hr']:.2f} m³/hr"),
               ("Forward flush flow", f"{u['ff_flow']:.1f} m³/hr · {u['ff_flow'] * 4.4029:.0f} gpm"),
               ("Air scour flow", f"{u['air_scfm']:.0f} scfm"),
               ("Backwash sequence time", f"{cl['avail']['t_bw_s'] / 60:.1f} min"),
               ("Backwash cycles / hr / unit", f"{cl['avail']['cycles_hr']:.2f}"),
               ("Filtering time (unit availability)", f"{cl['avail']['A'] * 100:.1f} %")])


def view_uf_ceb():
    page_title("🧪 UF · CEB")
    uf_strip()

    c1, c2 = st.columns(2)
    with c1:
        with card("CEB Temperature", "🌡"):
            use_feed_t = w_check("Use design temperature from feed water", "ceb_use_feed_temp", True)
            if use_feed_t:
                ss["ui_view_ceb_temp"] = float(ss.get("temperature", 25.0)) * 1.8 + 32
                st.number_input("Temperature (°F)", key="ui_view_ceb_temp", disabled=True)
            else:
                w_number("Temperature (°F)", "ceb_temperature", 66.0)
            st.caption("Used for the hydroxide needed at the target pH (Kw changes with temperature).")
    with c2:
        with card("Water Source", "🚰"):
            w_select("CEB Water Source", ["UF Filtrate", "RO Permeate"], "ceb_water_source")

    acid_col, alk_col, dis_col = st.columns(3)
    with acid_col:
        with card("Acid CEB", "🧪"):
            mineral_on = w_toggle("Mineral Acid", "mineral_acid_enabled", True)
            w_select("Acid", ["HCl(32)", "H2SO4(98)"], "acid_type", disabled=not mineral_on)
            w_number("Target pH", "acid_ph", 2.0, min_value=2.0, max_value=7.0, disabled=not mineral_on)
            organic_on = w_toggle("Organic Acid", "organic_acid_enabled", False)
            organic_acid = w_select("Organic Chemical", ["Citric Acid 100", "Oxalic Acid 100"],
                                    "organic_acid", disabled=not organic_on)
            if organic_acid == "Citric Acid 100":
                w_number("Citric Acid Dose (mg/L)", "citric_dose", 20000.0, disabled=not organic_on)
            else:
                w_number("Oxalic Acid Dose (mg/L)", "oxalic_dose", 10000.0, disabled=not organic_on)
    with alk_col:
        with card("Alkali / Oxidant CEB", "🧫"):
            alkali_on = w_toggle("Alkali", "alkali_enabled", True)
            w_select("Alkali", ["NaOH(50)"], "alkali_type", disabled=not alkali_on)
            w_number("Target pH", "alkali_ph", 12.0, min_value=7.0, max_value=12.0, disabled=not alkali_on)
            ox_on = w_toggle("Oxidant", "alkali_oxidant_enabled", True)
            w_select("Oxidant Type", ["NaOCl(12)"], "oxidant_type", disabled=not ox_on)
            w_number("Oxidant Dose (mg/L)", "oxidant_dose", 350.0, min_value=0.0, disabled=not ox_on)
            w_number("LSI", "ceb_lsi", 0.0)
    with dis_col:
        with card("Disinfection CEB", "🦠"):
            dis_on = w_toggle("Oxidant", "disinfection_enabled", False)
            w_select("Chemical", ["NaOCl", "Chlorine Dioxide", "Peroxide"], "disinfection_chemical",
                     disabled=not dis_on)
            w_number("Dose (mg/L)", "disinfection_dose", 0.0, disabled=not dis_on)

    cl = compute_cleaning()
    u, ceb = cl["unit"], cl["ceb"]
    dem = ceb["demand"]

    with card("CEB Chemical Consumption (one unit cleaned at a time)", "⚗️"):
        tiles([("CEB flow / unit", f"{u['ceb_flow']:.1f} m³/hr · {u['ceb_flow'] * 4.4029:.0f} gpm"),
               ("Feed alkalinity", f"{dem['alk_feed_caco3']:.1f} mg/L CaCO3"),
               ("Acid demand", f"{dem['acid_meq']:.2f} meq/L = {dem['acid_h_meq']:.2f} (pH {float(cv('acid_ph')):.1f}) "
                               f"+ {max(dem['acid_meq'] - dem['acid_h_meq'], 0):.2f} alkalinity"),
               ("Base demand", f"{dem['base_meq']:.2f} meq/L = {dem['base_oh_meq']:.2f} (pH {float(cv('alkali_ph')):.1f}, "
                               f"{ceb['temp_c'] * 1.8 + 32:.0f} °F) + {max(dem['base_meq'] - dem['base_oh_meq'], 0):.2f} carbonate"),
               ("Water per CEB event", f"{ceb['event_vol']:.2f} m³"),
               ("CEB water loss", f"{ceb['loss_per_hr']:.2f} m³/hr"),
               ("Unit offline per CEB", f"{cl['avail']['t_ceb_s'] / 60:.1f} min")])
        if ceb["rows"]:
            show_df(pd.DataFrame([{
                "Step": r["step"], "Chemical": r["chem"], "Dose (mg/L, 100%)": round(r["dose"]),
                "Feed rate while dosing": amt(r["kg_h"], r["gal_h"], True),
                "Per CEB (one unit)": amt(r["kg_event"], r["gal_event"]),
                "Per month (all units)": amt(r["kg_month"], r["gal_month"]),
            } for r in ceb["rows"]]), hide_index=True)
        else:
            st.info("No CEB chemical is switched on.")
        if not ceb["enabled"]:
            st.info("UF Special Features is 'mini-CIP only' - no CEB events are counted in the water balance.")
        st.caption("Doses are 100 % chemical and follow the Target pH set above. Water per CEB = chemical backwash + "
                   "rinse + forward flush (soaking uses no water). Monthly amounts assume every online unit is "
                   "cleaned at the acid / alkali CEB intervals set on the Design page.")

    with card("Duration", "⏱"):
        same_as_bw = w_check("Same as Backwash", "ceb_same_as_backwash", False)

        def ceb_dur(label, key, bw_key, bw_default, own_default):
            if same_as_bw:
                ss["ui_view_" + key] = float(ss.get(bw_key, bw_default))
                return st.number_input(label, key="ui_view_" + key, disabled=True)
            return w_number(label, key, float(own_default))

        d1, d2, d3, d4, d5 = st.columns(5)
        with d1:
            ceb_dur("Air Scour (sec)", "ceb_air_scour", "bw_air_scour", 20.0, 20.0)
            w_number("Soak (min)", "chemical_soak", 10.0)
        with d2:
            ceb_dur("Drain (sec)", "ceb_drain", "bw_drain", 30.0, 30.0)
            w_number("BW Rinse Drain Bottom (sec)", "bw_rinse_bottom", 0.0)
        with d3:
            ceb_dur("Top Backwash (sec)", "ceb_top_bw", "bw_top_backwash", 30.0, 45.0)
            w_number("BW Rinse Drain Top (sec)", "bw_rinse_top", 0.0)
        with d4:
            ceb_dur("Bottom Backwash (sec)", "ceb_bottom_bw", "bw_bottom_backwash", 30.0, 45.0)
        with d5:
            ceb_dur("Forward Flush (sec)", "ceb_forward_flush", "bw_forward_flush", 45.0, 45.0)


def view_uf_cip():
    page_title("🧼 UF · CIP")
    uf_strip()

    c1, c2, c3 = st.columns(3)
    with c1:
        with card("CIP Temperature", "🌡"):
            w_number("Recycle Temperature (°F)", "cip_temperature", 95.0, min_value=66.0, max_value=104.0)
        with card("Water Source", "🚰"):
            w_select("CIP Water Source", ["UF Filtrate", "RO Permeate"], "cip_water_source")
    with c2:
        with card("Cycles", "🔁"):
            w_number("Initial BW Cycles", "cip_initial_bw_cycles", 2, min_value=1, max_value=10)
            w_number("Rinse/Soak Cycles", "cip_rinse_soak_cycles", 1, min_value=1, max_value=10)
            w_number("Rinse BW Cycles", "cip_rinse_bw_cycles", 1, min_value=1, max_value=10)
    with c3:
        with card("CIP Tank", "💧"):
            md_sel = ss.get("selected_module_data", {}) or {}
            w_number("Module volume (L/module)", module_volume_key(),
                     round(float(md_sel.get("area", 77.0)) * 0.688, 1), min_value=0.1)
            tiles([("Tank size factor", f"{float(ss.get('cip_tank_factor', 200.0)):.0f} % of module volume"),
                   ("CIP interval", f"{float(ss.get('uf_cip_interval', 30.0)):.0f} days")])
            st.caption("Enter the vendor's module volume. The default is an estimate (0.688 L per m² of membrane). "
                       "The tank size factor is set under Additional Settings.")

    acid_col, alk_col = st.columns(2)
    with acid_col:
        with card("Acid CIP", "🧪"):
            mineral_on = w_toggle("Mineral Acid", "cip_mineral_acid_enabled", True)
            w_select("Acid", ["HCl(32)", "H2SO4(98)"], "cip_acid_type", disabled=not mineral_on)
            w_number("Target pH", "cip_acid_ph", 2.0, min_value=2.0, max_value=7.0, disabled=not mineral_on)
            organic_on = w_toggle("Organic Acid", "cip_organic_acid_enabled", False)
            organic_acid = w_select("Organic Acid", ["Citric Acid", "Oxalic Acid"], "cip_organic_acid",
                                    disabled=not organic_on)
            if organic_acid == "Citric Acid":
                w_number("Citric Acid Dose (mg/L)", "cip_citric_dose", 20000.0, disabled=not organic_on)
            else:
                w_number("Oxalic Acid Dose (mg/L)", "cip_oxalic_dose", 10000.0, disabled=not organic_on)
    with alk_col:
        with card("Alkali / Oxidant CIP", "🧫"):
            alkali_on = w_toggle("Alkali", "cip_alkali_enabled", True)
            w_select("Alkali", ["NaOH(50)"], "cip_alkali_type", disabled=not alkali_on)
            w_number("Target pH", "cip_alkali_ph", 12.0, min_value=7.0, max_value=12.0, disabled=not alkali_on)
            ox_on = w_toggle("Oxidant", "cip_oxidant_enabled", True)
            w_select("Oxidant", ["NaOCl(12)"], "cip_oxidant_type", disabled=not ox_on)
            w_number("Oxidant Dose (mg/L)", "cip_oxidant_dose", 2000.0, min_value=0.0, max_value=2500.0,
                     disabled=not ox_on)
            w_number("LSI", "cip_lsi", 0.0)

    cl = compute_cleaning()
    cip, u = cl["cip"], cl["unit"]
    with card("CIP Tank & Chemical Consumption (one unit cleaned at a time)", "🧴"):
        tiles([("CIP tank volume", f"{cip['tank_gal']:,.0f} gal · {cip['tank_l']:,.0f} L"),
               ("CIP flow / unit", f"{u['cip_flow']:.1f} m³/hr · {u['cip_flow'] * 4.4029:.0f} gpm"),
               ("Tank turnover", f"{cip['turnover_min']:.1f} min"),
               ("Chemical solution / CIP", f"{cip['solution_vol']:.2f} m³ ({cip['steps']} step"
                                           f"{'s' if cip['steps'] != 1 else ''})"),
               ("Backwash water / CIP", f"{cip['bw_vol']:.2f} m³"),
               ("Heat-up", f"+{cip['d_t']:.1f} °C · {cip['heater_kwh']:.1f} kWh / CIP"),
               ("CIP duration", f"{float(ss.get('cfg_cip_duration', 4.0)):.1f} hr"),
               ("CIPs / month (all units)", f"{cip['events_month']:.2f}")])
        if cip["rows"]:
            show_df(pd.DataFrame([{
                "Step": r["step"], "Chemical": r["chem"], "Dose (mg/L, 100%)": round(r["dose"]),
                "Per CIP (one unit)": amt(r["kg_event"], r["gal_event"]),
                "Per month (all units)": amt(r["kg_month"], r["gal_month"]),
            } for r in cip["rows"]]), hide_index=True)
        else:
            st.info("No CIP chemical is switched on.")
        st.caption("Tank volume = modules per unit × module volume × tank size factor. Acid and alkali doses follow the "
                   "Target pH and the feed alkalinity. Heat-up is from the feed temperature to the CIP recycle "
                   "temperature. Every unit is assumed to be cleaned once per CIP interval. "
                   "Rinse/soak water is not included.")


def view_uf_additional():
    page_title("🛠 UF · Additional Settings")
    uf_strip()

    def sv(label, key, default, as_int=False):
        return w_number(label, key, int(default) if as_int else float(default))

    c1, c2, c3 = st.columns(3, gap="small")
    with c1:
        with card("Pressure", "🔧"):
            sv("Average Air Scour Pressure (psi)", "avg_air_pressure", 7.25)
            sv("Maximum Process Air Pressure (psi)", "max_air_pressure", 0.0)
            filtrate_pressure = sv("Filtrate Pressure (psi)", "filtrate_pressure", 0.0)
            filtration_piping_dp = sv("Filtration Piping ΔP (psi)", "filtration_piping_dp", 1.45)
            strainer_dp = sv("Strainer ΔP (psi)", "strainer_dp", 0.0)
            bw_piping_dp = sv("Backwash Piping ΔP (psi)", "bw_piping_dp", 4.35)
            cip_piping_dp = sv("CIP Piping ΔP (psi)", "cip_piping_dp", 21.76)
    with c2:
        with card("Tank Storage & Strainer", "🛢"):
            sv("Chemical Storage Time (Days)", "chemical_storage_time", 30.0)
            sv("BW Only Tank Refill Rate (% of filtrate)", "bw_refill_rate", 0.0)
            sv("BW + Filtrate Tank Size (%)", "bw_filtrate_factor", 100.0)
            sv("BW Only Tank Size (%)", "bw_only_factor", 100.0)
            sv("CIP Tank (% of module volume)", "cip_tank_factor", 200.0)
            sv("Strainer Recovery (%)", "strainer_recovery", 100.0)
            sv("Strainer Size (µm)", "strainer_size", 150.0)
            sv("TOC Rejection (%)", "TOC_rejection", 0.0)
    with c3:
        with card("Power & Timings", "⚡"):
            sv("PLC Power per Train (hp)", "plc_power", 0.09)
            sv("Valve Power per Valve (hp)", "valve_power", 0.0)
            sv("Valves per Unit", "valves_per_unit", 6, as_int=True)
            sv("Valve Open/Close Duration (sec)", "valve_open_close", 5.0)
            sv("Typical Wait Duration (sec)", "typical_wait", 0.0)
            sv("Typical Pump Ramp (sec)", "pump_ramp", 0.0)

    with card("Filtration TMP Increase Between Processes", "📈"):
        t1, t2, t3, t4, t5 = st.columns(5)
        with t1: sv("Backwash", "bw_tmp", 0.0)
        with t2: sv("Acid CEB", "acid_ceb_tmp", 0.0)
        with t3: sv("Mini-CIP", "mini_cip_tmp", 0.0)
        with t4: sv("Alkali CEB", "alk_ceb_tmp", 0.0)
        with t5: sv("CIP", "cip_tmp", 0.0)

    with card("Pump Pressures", "🔩"):
        pp1, pp2, pp3 = st.columns(3)
        with pp1: feed_tmp = sv("Feed TMP (psi)", "feed_tmp", 8.0)
        with pp2: bw_module_pressure = sv("Backwash Module Pressure (psi)", "bw_module_pressure", 10.0)
        with pp3: cip_module_pressure = sv("CIP Module Pressure (psi)", "cip_module_pressure", 5.0)

    feed_pump_psi = feed_tmp + filtration_piping_dp + strainer_dp + filtrate_pressure
    backwash_pump_psi = bw_module_pressure + bw_piping_dp
    cip_pump_psi = cip_module_pressure + cip_piping_dp

    feed_head_ft = feed_pump_psi * 2.31
    bw_head_ft = backwash_pump_psi * 2.31
    cip_head_ft = cip_pump_psi * 2.31

    # Pumps are sized for the MAXIMUM flow (as WAVE does), and the BW / CIP pumps serve ONE unit:
    #   feed pump     = design flux x online membrane area   (never less than the average feed flow)
    #   backwash pump = larger of the BW and CEB flow of one unit
    #   CIP pump      = recycle flow of one unit
    cl = compute_cleaning()
    u = cl["unit"]
    md_area = float((ss.get("selected_module_data") or {}).get("area", 77.0))
    on_mod = int(ss.get("online_modules", 0) or 0)
    d_flux = float(ss.get("uf_flux_gfd", 0) or 0)
    avg_feed_gpm = ss["uf_feed_flow"] * 4.4029
    design_feed_gpm = d_flux * on_mod * md_area * 10.764 / 1440 if (on_mod and d_flux) else 0.0
    feed_flow_gpm = max(avg_feed_gpm, design_feed_gpm)
    bw_gpm, ceb_gpm = u["bw_flow"] * 4.4029, u["ceb_flow"] * 4.4029
    bw_flow_gpm = max(bw_gpm, ceb_gpm)
    cip_flow_gpm = u["cip_flow"] * 4.4029

    pump_efficiency = 0.70
    feed_hp = feed_flow_gpm * feed_head_ft / (3960 * pump_efficiency)
    bw_hp = bw_flow_gpm * bw_head_ft / (3960 * pump_efficiency)
    cip_hp = cip_flow_gpm * cip_head_ft / (3960 * pump_efficiency)

    ss.update({
        "feed_pump_psi": feed_pump_psi, "backwash_pump_psi": backwash_pump_psi, "cip_pump_psi": cip_pump_psi,
        "feed_pump_head_ft": feed_head_ft, "bw_pump_head_ft": bw_head_ft, "cip_pump_head_ft": cip_head_ft,
        "feed_pump_hp": feed_hp, "bw_pump_hp": bw_hp, "cip_pump_hp": cip_hp,
        "feed_pump_gpm": feed_flow_gpm, "bw_pump_gpm": bw_flow_gpm, "cip_pump_gpm": cip_flow_gpm,
    })

    with card("Pump Sizing Summary", "📋"):
        sub("Feed pump")
        tiles([("Pressure", f"{feed_pump_psi:.1f} psi"), ("Head", f"{feed_head_ft:.1f} ft"),
               ("Max flow (design flux × online area)", f"{feed_flow_gpm:.0f} gpm"),
               ("Average feed flow", f"{avg_feed_gpm:.0f} gpm"), ("Power", f"{feed_hp:.2f} hp")])
        sub("Backwash pump")
        tiles([("Pressure", f"{backwash_pump_psi:.1f} psi"), ("Head", f"{bw_head_ft:.1f} ft"),
               ("BW / CEB flow (one unit)", f"{bw_gpm:.0f} / {ceb_gpm:.0f} gpm"), ("Power", f"{bw_hp:.2f} hp")])
        sub("CIP pump")
        tiles([("Pressure", f"{cip_pump_psi:.1f} psi"), ("Head", f"{cip_head_ft:.1f} ft"),
               ("Flow (one unit)", f"{cip_flow_gpm:.0f} gpm"), ("Power", f"{cip_hp:.2f} hp")])
        st.caption(f"Backwash and CIP pumps serve one unit of {u['modules']} modules, so their flow scales with the "
                   f"modules per unit set on the Configuration page.")


# =====================================================
# VIEW: REPORT
# =====================================================
def view_report():
    page_title("📄 Report")
    g = ss.get
    feed, perm = compute_permeate()

    with card("Get Report", "🖨"):
        c = st.columns([1.3, 1.3, 2])
        try:
            pdf = build_pdf_report()
            with c[0]:
                st.download_button("📄 Download PDF Report", data=pdf,
                                   file_name=f"{_safe_name(g('project_name', 'Project'))}_Report.pdf",
                                   mime="application/pdf", key="ui_report_pdf")
            with c[1]:
                if st.button("💾 Save PDF in project folder", key="ui_pdf_folder"):
                    try:
                        p = project_path().parent / f"{_safe_name(g('project_name'))}_Report.pdf"
                        p.parent.mkdir(parents=True, exist_ok=True)
                        p.write_bytes(pdf)
                        st.success(f"Saved: {p}")
                    except OSError as e:
                        st.error(f"Could not save: {e}")
        except Exception as e:
            st.error(f"Could not build the PDF report: {e}")
        st.caption("Open the PDF and print it, or e-mail it. The report always uses the latest values.")

    page_title_effluent = "Effluent"                      # heading for the treated-water (effluent) section
    md(f'<div class="page-h" style="font-size:19px">💧 {page_title_effluent}</div>')
    render_treated_water()

    with card("Design Summary", "📋"):
        sub("Feed water")
        tiles([("TDS", f"{g('calculated_tds', 0):.1f} mg/L"), ("Hardness", f"{g('hardness', 0):.1f} mg/L"),
               ("Alkalinity", f"{g('alkalinity', 0):.1f} mg/L"), ("Conductivity", f"{g('conductivity', 0):.0f} µS/cm"),
               ("Turbidity", f"{g('Turbidity', 0):.2f} NTU"), ("TOC", f"{g('TOC', 0):.1f} mg/L"),
               ("SDI", f"{g('sdi', 0):.1f}"), ("pH", f"{g('feed_ph', 7):.2f}")])
        sub("Effluent (UF permeate)")
        tiles([("Effluent flow (net)", f"{g('uf_feed_flow', 0) * g('uf_recovery_calc', 0) / 100:.1f} m³/hr"),
               ("TDS", f"{g('ufp_tds', 0):.1f} mg/L"), ("Turbidity", f"{g('ufp_turbidity', 0):.3f} NTU"),
               ("TSS", f"{g('ufp_tss', 0):.3f} mg/L"), ("TOC", f"{g('ufp_toc', 0):.2f} mg/L"),
               ("SDI15", f"{g('ufp_sdi', 0):.1f}"), ("pH", f"{g('ufp_ph', 7):.2f}")])
        sub("UF design & configuration")
        tiles([("Vendor", g("uf_vendor_saved", "")), ("Module", g("selected_module", "")),
               ("Feed flow", f"{g('uf_feed_flow', 0):.1f} m³/hr"), ("Total modules", g("total_modules", 0)),
               ("Online / standby / redundant",
                f"{g('cfg_online_units', 0)} / {g('cfg_standby_units', 0)} / {g('cfg_redundant_units', 0)}"),
               ("Racks / unit", g("cfg_racks_per_unit", 0)), ("Modules / rack", g("cfg_modules_per_rack", 0)),
               ("Operating flux", f"{g('operating_flux_gfd', 0):.1f} gfd"),
               ("Recovery", f"{g('uf_recovery_calc', 0):.1f} %")])
        sub("Pumps")
        tiles([("Feed pump", f"{g('feed_pump_psi', 0):.1f} psi"), ("Backwash pump", f"{g('backwash_pump_psi', 0):.1f} psi"),
               ("CIP pump", f"{g('cip_pump_psi', 0):.1f} psi")])
        sub("Backwash")
        tiles([("Backwash flow", f"{g('uf_backwash_flow', 0):.1f} m³/hr"), ("Air scour", f"{g('bw_air_scour', 0)} sec"),
               ("Drain", f"{g('bw_drain', 0)} sec"), ("Forward flush", f"{g('bw_forward_flush', 0)} sec")])
        cl = compute_cleaning()
        sub("CEB chemicals (one unit)")
        tiles([(f"{r['step']} · {r['chem']}", f"{r['dose']:.0f} mg/L · {amt(r['kg_h'], r['gal_h'], True)}")
               for r in cl["ceb"]["rows"]] or [("CEB", "no chemical switched on")])
        sub("CIP")
        tiles([("CIP flow / unit", f"{cl['unit']['cip_flow']:.1f} m³/hr"),
               ("CIP tank", f"{cl['cip']['tank_gal']:,.0f} gal"),
               ("CIP interval", f"{g('uf_cip_interval', 30)} days")]
              + [(f"{r['step']} · {r['chem']}", f"{r['dose']:.0f} mg/L · {amt(r['kg_event'], r['gal_event'])} / CIP")
                 for r in cl["cip"]["rows"]])


# =====================================================
# DISPATCH
# =====================================================
UF_VIEWS = {"Design": view_uf_design, "Configuration": view_uf_configuration, "Backwash": view_uf_backwash,
            "CEB": view_uf_ceb, "CIP": view_uf_cip, "Additional Settings": view_uf_additional}

if main == "Projects":
    view_projects()
elif main == "System Design":
    view_system()
elif main == "Feed":
    view_feed()
elif main == "UF":
    UF_VIEWS[uf_page]()
else:
    view_report()

fill_flow_diagram()          # flow diagram under the page title (every page except System Design, which has its own)


# =====================================================
# AUTO-SAVE TO DISK (every run, writes only when something changed) + HEADER / STATUS
# =====================================================
save_clicked = ss.pop("_save_clicked", False)
autosave_disk = ss.get("autosave_disk", True)

body_hash = hashlib.md5(json.dumps(collect_project(), sort_keys=True, default=str).encode()).hexdigest()
target = str(project_path())
if save_clicked or (autosave_disk and (body_hash != ss.get("_last_hash") or target != ss.get("_last_path"))):
    if save_to_disk() is not None:
        ss["_last_hash"] = body_hash

if ss.get("_disk_error"):
    status_txt = "⚠ not saved to folder"
    side_html = (f'<div class="sb-status">⚠ Cannot write to the projects folder.<br>'
                 f'Use “Download .uff” on the Projects tab.</div>')
    chip_cls = "chip"
else:
    status_txt = f"✅ Auto-saved {ss['_last_saved_at']}" if ss.get("_last_saved_at") else "Auto-save ready"
    side_html = (f'<div class="sb-status"><b>{hesc(str(ss.get("project_name", "")))}</b><br>'
                 f'{status_txt}</div>')
    chip_cls = "chip ok"

_dc = design_check()
design_chip = {"ok": '<div class="chip dgood">✅ Size OK</div>',
               "warn": '<div class="chip dwarn">⚠ Check design</div>',
               "bad": '<div class="chip dbad">❌ Size too small</div>'}.get(_dc["status"], "")
hdr_ph.markdown(
    f'<div class="mdw"><div class="hdr"><div><div class="hdr-title">{APP_TITLE}</div>'
    f'<div class="hdr-sub">UF system design software</div></div>'
    f'</div></div>',
    unsafe_allow_html=True)
side_status.markdown(f'<div class="mdw">{side_html}</div>', unsafe_allow_html=True)''',
    "ro": r'''"""
HSKH RO Calculator
Multi-vendor RO design (1-4 passes): feed analysis, membrane selection with flux / flow cautions, pass & stage design,
all pre- / inter- / post-treatment chemicals, pressure & power, treated-water quality and a PDF report.

Run:  streamlit run hskh_ro_calculator.py

Membrane library: your original 13 membranes plus 66 DuPont FilmTec / Nitto Hydranautics / LG Chem models from the manufacturers'
published datasheets (area, salt rejection, standard-test flow).  Permeability (A_w) of the added models is scaled from the datasheet
test flow to the ESPA2 MAX calibration (IMSDesign run); element pressure drop is the generic calibration value - replace them with
datasheet / projection-software values on the Library page before using pressures for design.
"""
import hashlib
import json
import math
import re
from contextlib import contextmanager
from datetime import datetime
from html import escape as hesc
from io import BytesIO
from math import exp, log, log10
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

APP_TITLE = "HSKH RO Calculator"
try:
    _cfg = Path(__file__).resolve().parent / ".streamlit" / "config.toml"
    if not _cfg.exists():
        _cfg.parent.mkdir(parents=True, exist_ok=True)
        _cfg.write_text('[theme]\nbase = "light"\nprimaryColor = "#2F86C0"\nbackgroundColor = "#F4F6F8"\n'
                        'secondaryBackgroundColor = "#E3F0FC"\ntextColor = "#14202B"\n', encoding="utf-8")
except OSError:
    pass
st.set_page_config(page_title=APP_TITLE, page_icon="💧", layout="wide", initial_sidebar_state="expanded")
ss = st.session_state

# =====================================================
# SETTINGS
# =====================================================
THEME = "plain"                       # "sky blue" (bluish gradient, white boxes / tabs, black text), "metal blue", "light blue", "grey", "grey green", "light brown" or "charcoal"
APP_WIDTH_VW = 60
PROJECT_DIR = Path(__file__).resolve().parent / "HSKH_RO_Projects"
PROJECT_EXT = ".ro"
LIB_FILE = PROJECT_DIR / "membrane_library.json"
AUTOLOAD_LAST = True
NO_SAVE_PREFIX = ("_", "ui_", "FormSubmitter", "nav", "w_")
MAIN_TABS = ["📁 Projects", "💧 Feed Water", "📈 RO Design", "🧪 Chemicals", "🌊 Hydraulics & Power",
             "✅ Water Quality", "📄 Report", "📚 Library"]
WATER_TYPES = ["RO/NF Permeate", "Softened Water", "Well Water", "Ground Water", "Municipal Water",
               "Surface Water", "Brackish Water", "Sea Water"]

# >>> PURE-START  (no Streamlit calls below this line until PURE-END; tested on its own)
# =====================================================
# CONSTANTS
# =====================================================
GPM = 4.40287             # m3/h -> gpm
PSI = 14.5038             # bar -> psi
HP_KW = 0.7457
R_BAR = 0.08314           # L.bar/(mol.K)
CO2_PASSAGE = 0.88        # fraction of feed CO2 that passes the membrane (calibrated: reproduces the IMSDesign NaOH dose)
SILICA_SP_FACTOR = 4.0    # silica passage = salt passage x 4
SP_DILUTE_FACTOR = 2.3    # salt passage multiplier for dilute feed (TDS < SP_DILUTE_TDS): calibrated to the IMSDesign product TDS / HCO3
SP_DILUTE_TDS = 500.0
DP_EXPONENT = 1.7         # element pressure drop ~ flow^1.7
REC_PER_ELEMENT = {1: 0.10, 2: 0.15}   # recovery per element in series: pass 1 raw water, pass 2 clean RO-permeate feed

# key, label, molar mass g/mol, charge, equivalent conductance S.cm2/eq
CATIONS = [("ca", "Ca", 40.078, 2, 59.5), ("mg", "Mg", 24.305, 2, 53.1), ("na", "Na", 22.990, 1, 50.1),
           ("k", "K", 39.098, 1, 73.5), ("nh4", "NH4", 18.039, 1, 73.5), ("ba", "Ba", 137.327, 2, 63.6),
           ("sr", "Sr", 87.620, 2, 59.4), ("fe", "Fe", 55.845, 2, 54.0), ("mn", "Mn", 54.938, 2, 53.5)]
ANIONS = [("hco3", "HCO3", 61.017, 1, 44.5), ("co3", "CO3", 60.009, 2, 69.3), ("so4", "SO4", 96.060, 2, 80.0),
          ("cl", "Cl", 35.453, 1, 76.3), ("f", "F", 18.998, 1, 54.4), ("no3", "NO3", 62.005, 1, 71.4),
          ("po4", "PO4", 94.971, 3, 69.0), ("br", "Br", 79.904, 1, 78.1)]
ION_KEYS = [r[0] for r in CATIONS + ANIONS]
ION_LABEL = {r[0]: r[1] for r in CATIONS + ANIONS}
ION_MW = {r[0]: r[2] for r in CATIONS + ANIONS}
ION_Z = {r[0]: r[3] for r in CATIONS + ANIONS}
ION_LAM = {r[0]: r[4] for r in CATIONS + ANIONS}

SDI_REQ = {"RO/NF Permeate": "SDI < 1", "Softened Water": "SDI < 3", "Well Water": "SDI < 3", "Ground Water": "SDI < 3",
           "Municipal Water": "SDI < 5", "Surface Water": "SDI < 5", "Brackish Water": "Membrane pretreatment, SDI < 3",
           "Sea Water": "Conventional pretreatment + UF, SDI < 3"}
# recommended maximum average flux (gfd): pass 1, pass 2  (from your original code)
FLUX_DEFAULT = {"RO/NF Permeate": [16.0, 18.0], "Softened Water": [15.0, 16.0], "Ground Water": [12.0, 15.0],
                "Well Water": [12.0, 15.0], "Municipal Water": [13.0, 16.0], "Surface Water": [10.0, 12.0],
                "Brackish Water": [12.0, 15.0], "Sea Water": [8.0, 10.0]}

# calibration of the type-typical permeability and element pressure drop (see calibrate in the tests)
AW_BY_TYPE = {"Low Energy BWRO": 0.1728, "Ultra Low Energy BWRO": 0.26, "Sanitary BWRO": 0.125, "Nanofiltration": 0.29, "High Pressure RO": 0.045, "BWRO": 0.128, "High Rejection BWRO": 0.112,
              "Fouling Resistant BWRO": 0.118, "SWRO": 0.044}   # gfd/psi at 25 C (new membrane); Low Energy = IMSDesign calibration
DP_REF_DEFAULT = 1.27          # psi per element at 50 gpm (IMSDesign calibration)
MAXP_BY_TYPE = {"SWRO": 1200.0}
MAXP_DEFAULT = 600.0           # psi

IMS_EXAMPLE = {
    "project_name": "NTPC11 (IMSDesign example)", "ca": 8.82, "mg": 4.41, "na": 15.5, "k": 3.24, "ba": 0.08, "sr": 0.05,
    "hco3": 48.8, "co3": 0.003, "so4": 13.84, "cl": 12.57, "f": 0.19, "no3": 5.72, "sio2": 11.8, "ph": 6.0,
    "temp_c": 28.8, "water_type": "Brackish Water", "passes": 2, "product_flow": 209.95 / GPM, "flow_unit": "m³/h",
    "p1_rec": 85.0, "p2_rec": 85.0, "recycle": True, "age1": 3.0, "decl1": 7.0, "sp1": 7.0, "age2": 3.0, "decl2": 3.0,
    "sp2": 5.0, "vendor1": "Nitto Hydranautics", "series1": "ESPA", "model1": "ESPA2 MAX", "same2": True,
    "p1_stages": 3, "p1_s1_v": 6, "p1_s1_e": 6, "p1_s2_v": 3, "p1_s2_e": 6, "p1_s3_v": 1, "p1_s3_e": 6,
    "p2_stages": 2, "p2_s1_v": 4, "p2_s1_e": 6, "p2_s2_v": 2, "p2_s2_e": 6, "p1_chem": "None", "p1_ph": 6.0,
    "p2_chem": "NaOH", "p2_ph": 8.2, "as_dose_manual": 3.0, "as_mode": "Manual dose"}
DEF_STAGE = {1: {1: (6, 6), 2: (3, 6), 3: (2, 6)}, 2: {1: (4, 6), 2: (2, 6), 3: (1, 6)},
             3: {1: (4, 6), 2: (2, 6), 3: (1, 6)}, 4: {1: (4, 6), 2: (2, 6), 3: (1, 6)},
             5: {1: (4, 6), 2: (2, 6), 3: (1, 6)}, 6: {1: (4, 6), 2: (2, 6), 3: (1, 6)}}
MAX_PASSES = 6


def fmt(v, d=1, unit=""):
    try:
        s = f"{float(v):,.{d}f}"
    except (TypeError, ValueError):
        s = str(v)
    return f"{s} {unit}".strip()


_ASCII = {"³": "3", "²": "2", "µ": "u", "≤": "<=", "≥": ">=", "×": "x", "–": "-", "—": "-", "·": "-", "°": " deg ",
          "₂": "2", "₃": "3", "₄": "4", "→": "->", "⁻": "-", "÷": "/", "≈": "~", "Ω": "ohm"}


def ascii_txt(s):
    s = str(s)
    for a, b in _ASCII.items():
        s = s.replace(a, b)
    return re.sub(r"[^\x20-\x7E]", "", s)


def _f(key, default=0.0):
    try:
        v = ss.get(key, default)
        return float(v) if v is not None else float(default)
    except (TypeError, ValueError):
        return float(default)


# =====================================================
# LIBRARY  (membranes by vendor + vendor guidelines + antiscalants + flux table)
# =====================================================
LEGACY_MEMBRANES = [   # vendor, series, model, area ft2, rejection %, type   (your original database)
    ("DuPont", "FilmTec BW", "BW30-400", 400, 99.5, "BWRO"),
    ("DuPont", "FilmTec BW", "BW30HRLE-440i", 440, 99.7, "Low Energy BWRO"),
    ("DuPont", "FilmTec BW", "BW30XFR-400/34i", 400, 99.7, "Fouling Resistant BWRO"),
    ("DuPont", "FilmTec SW", "SW30HRLE-400", 400, 99.8, "SWRO"),
    ("Nitto Hydranautics", "ESPA", "ESPA2 MAX", 440, 99.6, "Low Energy BWRO"),
    ("LG Chem", "BW", "LG BW 400 R G2", 400, 99.6, "BWRO"),
    ("LG Chem", "BW", "LG BW 440 ES", 440, 99.6, "Low Energy BWRO"),
    ("Toray", "TM800", "TM820M-400", 400, 99.5, "BWRO"),
    ("Toray", "TM800", "TM820M-440", 440, 99.7, "High Rejection BWRO"),
    ("Lanxess", "ACM", "ACM5", 400, 99.6, "BWRO"),
    ("Lanxess", "ACM", "ACM6", 440, 99.7, "High Rejection BWRO"),
]
MEM_DEFAULTS = {"area_ft2": 400.0, "rejection": 99.5, "a_w": 0.125, "dp_ref": DP_REF_DEFAULT, "max_pressure": 600.0, "size_in": 8.0}
MEM_TEXT = ["vendor", "series", "model", "type", "source", "notes"]
MEM_COLUMNS = ["vendor", "series", "model", "type"] + list(MEM_DEFAULTS) + ["source", "notes"]

VENDOR_DEFAULTS = {"tool": "", "max_feed_gpm": 75.0, "min_conc_gpm": 18.0, "max_dp_element": 15.0, "max_dp_vessel": 50.0,
                   "max_lead_rec": 18.0, "max_temp_c": 45.0, "ph_min": 2.0, "ph_max": 11.0, "max_free_cl": 0.1,
                   "max_sdi": 5.0, "flux_scale": 1.0, "note": ""}


def builtin_vendors():
    v = {name: dict(VENDOR_DEFAULTS) for name in ("DuPont", "Nitto Hydranautics", "LG Chem", "Toray", "Lanxess", "Custom")}
    v["DuPont"]["tool"] = "WAVE"
    v["Nitto Hydranautics"]["tool"] = "IMSDesign"
    v["LG Chem"]["tool"] = "LG Q+"
    v["Toray"]["tool"] = "Toray DS2"
    v["Lanxess"]["tool"] = "LewaPlus"
    for name in v:
        v[name]["note"] = "Typical 8-inch element guidelines (75 gpm max feed, 18 gpm min concentrate, 15 psi element dP, 50 psi vessel dP, 18 % lead-element recovery). Replace with the manufacturer's values."
    return v


BUILTIN_VER = 3        # bump when built-in membranes are added: a saved library then receives the missing ones once
# original-database rows that were wrong against the IMSDesign list: an unedited saved copy is replaced by the corrected built-in row
OLD_LEGACY_VALUES = {("Nitto Hydranautics", "ESPA4 MAX"): {"rejection": 99.5, "area_ft2": 440.0},
                     ("Nitto Hydranautics", "CPA5-LD"): {"rejection": 99.8, "area_ft2": 440.0}}


def _aw_test(gpd, area_ft2, psi, ppm, rec):
    """Permeability (gfd/psi) implied by a datasheet standard test: flux / (applied - osmotic (NaCl, log-mean) - 1.5 psi dP)."""
    phi = 0.93 if ppm >= 20000 else 1.0
    pi_f = ppm / 58.44 / 1000 * 2 * phi * R_BAR * 298.15 * PSI       # mg/L -> mol/L, NaCl gives 2 osmoles
    lm = log(1 / (1 - rec)) / rec
    ndp = psi - pi_f * lm - 1.5
    return (gpd / area_ft2) / ndp if ndp > 1 else 0.0


AW_SCALE = 0.1728 / _aw_test(12000, 440, 150, 1500, 0.15)      # anchors every model to the calibrated ESPA2 MAX (IMSDesign run)

# vendor, series, model, area ft2, stabilized salt rejection %, type, datasheet permeate gpd, test psi, test NaCl ppm, test recovery
# Area / rejection / flow from the manufacturers' published datasheets and catalogues (DuPont FilmTec, Hydranautics, LG Chem).
_N = "Nitto Hydranautics"


def _I(spacer, size=8.0, assumed=False):
    """Options of a row taken from the IMSDesign membrane list."""
    return {"src": "IMSDesign membrane list", "spacer": spacer, "size": float(size), "assumed": assumed}


NEW_MEMBRANES = [
    ("DuPont", "FilmTec BW", "BW30 PRO-365", 365, 99.55, "High Rejection BWRO", 10000, 225, 2000, .15),
    ("DuPont", "FilmTec BW", "BW30 PRO-400", 400, 99.60, "High Rejection BWRO", 11000, 225, 2000, .15),
    ("DuPont", "FilmTec BW", "BW30 PRO-400/34", 400, 99.60, "High Rejection BWRO", 11000, 225, 2000, .15),
    ("DuPont", "FilmTec BW", "BW30HR-440", 440, 99.70, "High Rejection BWRO", 12650, 225, 2000, .15),
    ("DuPont", "FilmTec BW", "BW30XHR PRO-400/34", 400, 99.80, "High Rejection BWRO", 11500, 225, 2000, .15),
    ("DuPont", "FilmTec BW", "BW30XHR PRO-440", 440, 99.80, "High Rejection BWRO", 12650, 225, 2000, .15),
    ("DuPont", "FilmTec Low Energy", "BW30HRLE-440", 440, 99.30, "Low Energy BWRO", 12650, 150, 2000, .15),
    ("DuPont", "FilmTec Low Energy", "BW30XFRLE-400/34", 400, 99.30, "Low Energy BWRO", 11500, 150, 2000, .15),
    ("DuPont", "FilmTec Low Energy", "XLE-440", 440, 99.00, "Ultra Low Energy BWRO", 14000, 125, 2000, .15),
    ("DuPont", "FilmTec Low Energy", "SG30LE-440i", 440, 99.50, "Low Energy BWRO", 11500, 225, 2000, .15),
    ("DuPont", "FilmTec Eco", "Eco Pro-400", 400, 99.70, "Low Energy BWRO", 11500, 150, 2000, .15),
    ("DuPont", "FilmTec Eco", "Eco Pro-440", 440, 99.70, "Low Energy BWRO", 12650, 150, 2000, .15),
    ("DuPont", "FilmTec Eco", "Eco Platinum-440", 440, 99.70, "Low Energy BWRO", 12650, 150, 2000, .15),
    ("DuPont", "FilmTec Fortilife", "Fortilife CR50", 400, 99.60, "Fouling Resistant BWRO", 11500, 225, 2000, .15),
    ("DuPont", "FilmTec Fortilife", "Fortilife CR100", 400, 99.80, "Fouling Resistant BWRO", 11500, 225, 2000, .15),
    ("DuPont", "FilmTec Fortilife", "Fortilife CR200", 400, 99.70, "Fouling Resistant BWRO", 12500, 225, 2000, .15),
    ("DuPont", "FilmTec SW", "SW30HRLE-440", 440, 99.80, "SWRO", 8000, 800, 32000, .08),
    ("DuPont", "FilmTec SW", "SW30XLE-400i", 400, 99.80, "SWRO", 9000, 800, 32000, .08),
    ("DuPont", "FilmTec SW", "SW30XLE-440", 440, 99.80, "SWRO", 9900, 800, 32000, .08),
    ("DuPont", "FilmTec SW", "SW30XLE-440i", 440, 99.80, "SWRO", 9900, 800, 32000, .08),
    ("DuPont", "FilmTec SW", "SW30ULE-400i", 400, 99.60, "SWRO", 8400, 700, 32000, .08),
    ("DuPont", "FilmTec SW", "SW30ULE-440i", 440, 99.60, "SWRO", 9000, 700, 32000, .08),
    # ---- Nitto Hydranautics: IMSDesign membrane list (nominal production, rejection, area, spacer, test pressure) ----
    (_N, "ESPA", "ESPA1", 400, 99.4, "Low Energy BWRO", 12000, 150, 1500, .15, _I(31)),
    (_N, "ESPA", "ESPA2-LD", 400, 99.6, "Low Energy BWRO", 10000, 150, 1500, .15, _I(34)),
    (_N, "ESPA", "ESPA2-LD MAX", 440, 99.6, "Low Energy BWRO", 12000, 150, 1500, .15, _I(34)),
    (_N, "ESPA", "ESPA4 MAX", 440, 99.2, "Ultra Low Energy BWRO", 13200, 100, 500, .15, _I(28)),
    (_N, "ESPA", "ESPA4-LD", 400, 99.2, "Ultra Low Energy BWRO", 12000, 100, 500, .15, _I(34)),
    (_N, "ESPA", "ESPA4-LD HP", 400, 99.2, "Ultra Low Energy BWRO", 11000, 100, 500, .15, _I(34)),
    (_N, "ESPA", "ESPAB MAX", 440, 99.3, "Low Energy BWRO", 9000, 150, 1500, .15, {"assumed": True}),
    (_N, "CPA", "CPA2", 365, 99.7, "High Rejection BWRO", 10000, 225, 1500, .15, {}),
    (_N, "CPA", "CPA3", 400, 99.7, "High Rejection BWRO", 11000, 225, 1500, .15, _I(34)),
    (_N, "CPA", "CPA5 MAX", 440, 99.7, "High Rejection BWRO", 12000, 225, 1500, .15, _I(28)),
    (_N, "CPA", "CPA5-LD", 400, 99.7, "High Rejection BWRO", 11000, 225, 1500, .15, _I(34)),
    (_N, "CPA", "CPA6 MAX", 440, 99.8, "High Rejection BWRO", 8000, 225, 1500, .15, _I(28)),
    (_N, "CPA", "CPA6-LD", 400, 99.8, "High Rejection BWRO", 7300, 225, 1500, .15, _I(34)),
    (_N, "CPA", "CPA7 MAX", 440, 99.8, "High Rejection BWRO", 12600, 225, 1500, .15, _I(28)),
    (_N, "CPA", "CPA7-LD", 400, 99.8, "High Rejection BWRO", 11500, 225, 1500, .15, _I(34)),
    (_N, "LFC", "LFC3-LD", 400, 99.7, "Fouling Resistant BWRO", 11000, 225, 1500, .15, _I(34)),
    (_N, "PRO", "PRO-XR1", 400, 99.8, "High Rejection BWRO", 11500, 225, 1500, .15, _I(34, assumed=True)),
    (_N, "PRO", "PRO-LF1", 400, 99.8, "High Pressure RO", 7700, 800, 32000, .08, _I(34, assumed=True)),
    (_N, "SanRO", "SanRO-HS2-8", 380, 99.6, "Sanitary BWRO", 14000, 225, 1500, .15, _I(32, assumed=True)),
    (_N, "SanRO", "SanRO-HS-8", 380, 99.7, "Sanitary BWRO", 10000, 225, 1500, .15, _I(32, assumed=True)),
    (_N, "ESNA", "ESNA1-LF2-LD", 400, 91.0, "Nanofiltration", 12000, 75, 500, .15, _I(34, assumed=True)),
    (_N, "ESNA", "ESNA1-LF-LD", 400, 93.0, "Nanofiltration", 9500, 75, 500, .15, _I(34, assumed=True)),
    (_N, "ESNA", "ESNA4-LD", 400, 99.0, "Nanofiltration", 11500, 100, 500, .15, _I(34, assumed=True)),
    (_N, "ESNA", "ESNA5-LD", 400, 97.0, "Nanofiltration", 12000, 70, 500, .15, _I(34, assumed=True)),
    (_N, "SWC", "SWC4-LD", 400, 99.8, "SWRO", 6500, 800, 32000, .10, _I(34)),
    (_N, "SWC", "SWC4 MAX", 440, 99.8, "SWRO", 7200, 800, 32000, .10, _I(28)),
    (_N, "SWC", "SWC5-LD", 400, 99.8, "SWRO", 9000, 800, 32000, .10, _I(34)),
    (_N, "SWC", "SWC5 MAX", 440, 99.8, "SWRO", 9900, 800, 32000, .10, _I(28)),
    (_N, "SWC", "SWC6-LD", 400, 99.6, "SWRO", 6000, 600, 32000, .10, _I(34)),
    (_N, "SWC", "SWC6 MAX", 440, 99.6, "SWRO", 6600, 600, 32000, .10, _I(28)),
    # 4-inch elements (IMSDesign list)
    (_N, "CPA", "CPA2-4040", 85, 99.5, "High Rejection BWRO", 2250, 225, 1500, .15, _I(28, 4)),
    (_N, "CPA", "CPA5-LD-4040", 80, 99.7, "High Rejection BWRO", 2100, 225, 1500, .15, _I(34, 4)),
    (_N, "CPA", "CPA7-LD-4040", 80, 99.8, "High Rejection BWRO", 2300, 225, 1500, .15, _I(34, 4)),
    (_N, "ESPA", "ESPA1-LD-4040", 80, 99.4, "Low Energy BWRO", 2450, 150, 1500, .15, _I(34, 4)),
    (_N, "ESPA", "ESPA2-LD-4040", 80, 99.6, "Low Energy BWRO", 2000, 150, 1500, .15, _I(34, 4)),
    (_N, "ESPA", "ESPA4-LD-4040", 80, 99.2, "Ultra Low Energy BWRO", 2350, 100, 500, .15, _I(34, 4)),
    (_N, "LFC", "LFC3-LD-4040", 80, 99.7, "Fouling Resistant BWRO", 2100, 225, 1500, .15, _I(34, 4)),
    (_N, "PRO", "PRO-LF1-4040", 77, 99.7, "High Pressure RO", 1480, 800, 32000, .08, _I(34, 4, assumed=True)),
    (_N, "SanRO", "SanRO-HS2-4", 90, 99.6, "Sanitary BWRO", 3000, 225, 1500, .15, _I(32, 4, assumed=True)),
    (_N, "SanRO", "SanRO-HS-4", 90, 99.7, "Sanitary BWRO", 2200, 225, 1500, .15, _I(32, 4, assumed=True)),
    (_N, "SWC", "SWC5-LD-4040", 80, 99.7, "SWRO", 1750, 800, 32000, .10, _I(34, 4)),
    ("LG Chem", "BW", "LG BW 400 R", 400, 99.60, "High Rejection BWRO", 10500, 225, 2000, .15),
    ("LG Chem", "BW", "LG BW 440 R", 440, 99.60, "High Rejection BWRO", 11550, 225, 2000, .15),
    ("LG Chem", "BW", "LG BW 440 R G2", 440, 99.78, "High Rejection BWRO", 12650, 225, 2000, .15),
    ("LG Chem", "BW", "LG BW 400 R Dura", 400, 99.70, "High Rejection BWRO", 10500, 225, 2000, .15),
    ("LG Chem", "BW", "LG BW 440 R Dura", 440, 99.70, "High Rejection BWRO", 11550, 225, 2000, .15),
    ("LG Chem", "BW", "LG BW 400 AFR", 400, 99.60, "Fouling Resistant BWRO", 10500, 225, 2000, .15),
    ("LG Chem", "BW", "LG BW 400 AFR G2", 400, 99.70, "Fouling Resistant BWRO", 11500, 225, 2000, .15),
    ("LG Chem", "BW", "LG BW 400 ES", 400, 99.60, "Low Energy BWRO", 10500, 150, 2000, .15),
    ("LG Chem", "BW", "LG BW 400 UES", 400, 99.00, "Ultra Low Energy BWRO", 11500, 125, 2000, .15),
    ("LG Chem", "BW", "LG BW 440 UES", 440, 99.00, "Ultra Low Energy BWRO", 12650, 125, 2000, .15),
    ("LG Chem", "SW", "LG SW 400 R", 400, 99.85, "SWRO", 9000, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 440 R", 440, 99.85, "SWRO", 9900, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 400 R G2", 400, 99.88, "SWRO", 9000, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 440 R G2", 440, 99.88, "SWRO", 9900, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 400 GR", 400, 99.85, "SWRO", 7500, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 440 GR", 440, 99.85, "SWRO", 8250, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 400 GR G2", 400, 99.89, "SWRO", 7500, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 440 GR G2", 440, 99.89, "SWRO", 8250, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 400 SR", 400, 99.85, "SWRO", 6000, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 440 SR", 440, 99.85, "SWRO", 6600, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 400 SR G2", 400, 99.89, "SWRO", 6000, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 440 SR G2", 440, 99.89, "SWRO", 6600, 800, 32000, .08),
    ("LG Chem", "SW", "LG SW 400 ES", 400, 99.60, "SWRO", 6800, 600, 32000, .08),
    ("LG Chem", "SW", "LG SW 440 ES", 440, 99.60, "SWRO", 7480, 600, 32000, .08),
]
# differences between your original database and the published datasheets (your numbers are kept; see the notes column)
LEGACY_NOTES = {
    "BW30HRLE-440i": "Published (DuPont BWRO list, BW30HRLE-440): stabilized salt rejection 99.3 %, not 99.7 %.",
    "LG BW 400 R G2": "Published (LG Chem): stabilized salt rejection 99.78 %, not 99.6 %.",
}


def builtin_membranes():
    mems = []
    for vendor, series, model, area, rej, typ in LEGACY_MEMBRANES:
        m = dict(MEM_DEFAULTS)
        m.update(vendor=vendor, series=series, model=model, type=typ, area_ft2=float(area), rejection=float(rej),
                 a_w=AW_BY_TYPE.get(typ, 0.125), max_pressure=MAXP_BY_TYPE.get(typ, MAXP_DEFAULT),
                 source="Area, rejection and type from your original database. Permeability and element dP are type-typical values - replace with datasheet data.",
                 notes=LEGACY_NOTES.get(model, ""))
        if model == "ESPA2 MAX":
            m["source"] = "Area, rejection from your database; permeability and element dP calibrated to an IMSDesign run (3 years, 28.8 C)."
        mems.append(m)
    for row in NEW_MEMBRANES:
        vendor, series, model, area, rej, typ, gpd, psi, ppm, rec = row[:10]
        opt = row[10] if len(row) > 10 else {}
        m = dict(MEM_DEFAULTS)
        spacer = f", feed spacer {opt['spacer']} mil" if opt.get("spacer") else ""
        assumed = " - test salinity assumed" if opt.get("assumed") else ""
        m.update(vendor=vendor, series=series, model=model, type=typ, area_ft2=float(area), rejection=float(rej),
                 a_w=round(AW_SCALE * _aw_test(gpd, area, psi, ppm, rec), 4), size_in=float(opt.get("size", 8.0)),
                 max_pressure=1200.0 if (typ in ("SWRO", "High Pressure RO") or model == "ESPA4-LD HP") else MAXP_DEFAULT,
                 source=f"{opt.get('src', 'Manufacturer datasheet')}: active area, rejection and test flow ({gpd:,} gpd at {psi} psi, {ppm:,} ppm NaCl{assumed}){spacer}. "
                        f"Permeability scaled from that test flow to the ESPA2 MAX calibration; element dP is the generic calibration value - verify with the datasheet.",
                 notes="")
        mems.append(m)
    for typ_, aw in (("BWRO", 0.125),):
        m = dict(MEM_DEFAULTS)
        m.update(vendor="Custom", series="Template", model="Template BWRO 400", type=typ_, area_ft2=400.0, rejection=99.5,
                 a_w=aw, source="TEMPLATE - type-typical values, not datasheet data.", notes="")
        mems.append(m)
    return mems


ANTISCALANTS = [  # product, vendor, base dose mg/L, application   (your original database)
    {"product": "Genesys LF", "vendor": "Genesys", "base_dose": 3.0, "application": "General BWRO"},
    {"product": "Genesys SI", "vendor": "Genesys", "base_dose": 4.0, "application": "High Silica"},
    {"product": "Vitec 3000", "vendor": "Avista", "base_dose": 4.0, "application": "General BWRO"},
    {"product": "Vitec 5100", "vendor": "Avista", "base_dose": 5.0, "application": "High Recovery"},
    {"product": "RoClean L403", "vendor": "Kurita", "base_dose": 4.0, "application": "General BWRO"},
    {"product": "Hypersperse MDC220", "vendor": "Veolia", "base_dose": 4.0, "application": "High Sulfate"},
    {"product": "Hypersperse MDC150", "vendor": "Veolia", "base_dose": 3.0, "application": "Municipal Water"},
]


def _clean_membrane(m):
    out = {k: str(m.get(k, "") if m.get(k) is not None else "") for k in MEM_TEXT}
    for k, d in MEM_DEFAULTS.items():
        try:
            v = m.get(k, d)
            out[k] = float(v) if v == v and v is not None else float(d)
        except (TypeError, ValueError):
            out[k] = float(d)
    return out


def load_library():
    mems, vendors, anti, flux = builtin_membranes(), builtin_vendors(), list(ANTISCALANTS), dict(FLUX_DEFAULT)
    try:
        if LIB_FILE.exists():
            d = json.loads(LIB_FILE.read_text(encoding="utf-8"))
            if d.get("membranes"):
                saved = list(d["membranes"])
                if int(d.get("builtin_ver", 1)) < BUILTIN_VER:        # add the built-in models that were introduced after this library was saved
                    by_key = {(m["vendor"], m["model"]): m for m in mems}
                    fixed = []
                    for m in saved:
                        key = (m.get("vendor"), m.get("model"))
                        old = OLD_LEGACY_VALUES.get(key)
                        try:
                            unedited = bool(old) and all(abs(float(m.get(k, -999)) - v) < 1e-9 for k, v in old.items())
                        except (TypeError, ValueError):
                            unedited = False
                        fixed.append(by_key[key] if (unedited and key in by_key) else m)
                    have = {(m.get("vendor"), m.get("model")) for m in fixed}
                    saved = fixed + [m for m in mems if (m["vendor"], m["model"]) not in have]
                mems = saved
            if d.get("vendors"):
                vendors = {**vendors, **d["vendors"]}
            if d.get("antiscalants"):
                anti = d["antiscalants"]
            if d.get("flux"):
                flux = {**flux, **d["flux"]}
    except Exception:
        pass
    mems = [_clean_membrane(m) for m in mems if m.get("vendor") and m.get("model")]
    for name, v in list(vendors.items()):
        full = dict(VENDOR_DEFAULTS)
        full.update(v)
        vendors[name] = full
    return {"membranes": mems, "vendors": vendors, "antiscalants": anti, "flux": flux}


def save_library(mems, vendors, anti, flux, ver=BUILTIN_VER):
    PROJECT_DIR.mkdir(parents=True, exist_ok=True)
    LIB_FILE.write_text(json.dumps({"membranes": mems, "vendors": vendors, "antiscalants": anti, "flux": flux, "builtin_ver": ver}, indent=2),
                        encoding="utf-8")


def vendor_profile(vendor):
    return load_library()["vendors"].get(vendor, dict(VENDOR_DEFAULTS))


def membrane_lookup(vendor, model):
    for m in load_library()["membranes"]:
        if m["vendor"] == vendor and m["model"] == model:
            return m
    return None


def selected_membranes_n(npass):
    """Membrane of every pass: pass 1 as chosen, later passes 'same as pass 1' or their own choice."""
    ms = [membrane_lookup(ss.get("vendor1"), ss.get("model1"))]
    for n in range(2, npass + 1):
        ms.append(ms[0] if ss.get(f"same{n}", True) else membrane_lookup(ss.get(f"vendor{n}"), ss.get(f"model{n}")))
    return ms


def selected_membranes():
    ms = selected_membranes_n(2)
    return ms[0], ms[1]


# =====================================================
# CARBONATE CHEMISTRY  (calibrated to IMSDesign: CO2 = 71.98 mg/L for HCO3 48.8, pH 6.0, 28.8 C)
# =====================================================
def pk1_ro(t):
    return 6.31 - 0.002 * (t - 28.8)


def pk2_ro(t):
    k = t + 273.15
    return 2902.39 / k + 0.02379 * k - 6.4980


def pkw_ro(t):
    k = t + 273.15
    return 4470.99 / k - 6.0875 + 0.01706 * k


def alphas(ph, t):
    h, k1, k2 = 10 ** (-ph), 10 ** (-pk1_ro(t)), 10 ** (-pk2_ro(t))
    d = h * h + k1 * h + k1 * k2
    return h * h / d, k1 * h / d, k1 * k2 / d


def carb_alk(ct_mmol, ph, t):
    a0, a1, a2 = alphas(ph, t)
    return ct_mmol * (a1 + 2 * a2)


def oh_h(ph, t):
    return 1000 * (10 ** (ph - pkw_ro(t)) - 10 ** (-ph))


def solve_ph(alk_meq, ct_mmol, t):
    lo, hi = 2.0, 12.5
    for _ in range(80):
        mid = (lo + hi) / 2
        if carb_alk(ct_mmol, mid, t) + oh_h(mid, t) < alk_meq:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def co2_from_ph(hco3, ph, t):
    return hco3 * (44.0 / 61.0) * 10 ** (pk1_ro(t) - ph)


def tcf(t):
    u = 2640.0 if t >= 25 else 3020.0
    return exp(u * (1 / 298.15 - 1 / (t + 273.15)))


# ---- compositions: dict of mg/L for ION_KEYS + sio2, boron, co2 ----
def blank_comp():
    c = {k: 0.0 for k in ION_KEYS}
    c.update(sio2=0.0, boron=0.0, co2=0.0)
    return c


def comp_alk_ct(c):
    alk = c["hco3"] / 61.017 + 2 * c["co3"] / 60.009
    ct = c["hco3"] / 61.017 + c["co3"] / 60.009 + c["co2"] / 44.009
    return alk, ct


def comp_tds(c):
    return sum(c[k] for k in ION_KEYS) + c["sio2"] + c["boron"]


def comp_osm_bar(c, t):
    mmol = sum(c[k] / ION_MW[k] for k in ION_KEYS) + c["sio2"] / 60.084 + c["boron"] / 10.811
    return mmol / 1000 * R_BAR * (t + 273.15)


def comp_cond(c):
    """Conductivity at 25 C (uS/cm) from the ions (mg/L -> meq/L x equivalent conductance)."""
    return sum(c[k] / ION_MW[k] * ION_Z[k] * ION_LAM[k] for k in ION_KEYS)


def comp_ph(c, t, ph_hint=7.0):
    alk, ct = comp_alk_ct(c)
    return solve_ph(alk, ct, t) if ct > 0 else ph_hint


def lsi_calc(tds, t, ca_mgl, alk_caco3, ph):
    a = (log10(max(tds, 1.0)) - 1) / 10
    b = -13.12 * log10(t + 273) + 34.55
    c_ = log10(max(ca_mgl * 2.497, 0.01)) - 0.4
    d = log10(max(alk_caco3, 0.01))
    phs = 9.3 + a + b - c_ - d
    return ph - phs, phs


KSP = {"CaSO4": 3.14e-5, "BaSO4": 2.4e-11, "SrSO4": 3.44e-7, "CaF2": 3.45e-11}   # BaSO4 tuned to IMSDesign (conservative)


def saturation_pct(c, t, cf=1.0):
    """Indicative saturation (% of Ksp) of sparingly soluble salts at a concentration factor cf (ideal + Davies activity)."""
    mol = {k: c[k] / ION_MW[k] / 1000 * cf for k in ION_KEYS}
    ionic = 0.5 * sum(mol[k] * ION_Z[k] ** 2 for k in ION_KEYS)
    sq = math.sqrt(max(ionic, 0))

    def gamma(z):
        return 10 ** (-0.51 * z * z * (sq / (1 + sq) - 0.3 * ionic))
    g1, g2 = gamma(1), gamma(2)
    out = {"CaSO4": mol["ca"] * g2 * mol["so4"] * g2 / KSP["CaSO4"] * 100,
           "BaSO4": mol["ba"] * g2 * mol["so4"] * g2 / KSP["BaSO4"] * 100,
           "SrSO4": mol["sr"] * g2 * mol["so4"] * g2 / KSP["SrSO4"] * 100,
           "CaF2": mol["ca"] * g2 * (mol["f"] * g1) ** 2 / KSP["CaF2"] * 100}
    s_si = 10 ** (4.566 - 731 / (t + 273.15))
    out["SiO2"] = c["sio2"] * cf / s_si * 100
    return out


# =====================================================
# FEED WATER
# =====================================================
def feed_comp():
    c = blank_comp()
    for k in ION_KEYS:
        c[k] = _f(k)
    c["sio2"], c["boron"] = _f("sio2"), _f("boron")
    t, ph = _f("temp_c", 25.0), _f("ph", 7.0)
    c["co2"] = co2_from_ph(c["hco3"], ph, t) if ss.get("calc_co2", True) else _f("co2")
    return c


def feed_analysis():
    c = feed_comp()
    t, ph = _f("temp_c", 25.0), _f("ph", 7.0)
    rows, cat, an, cond = [], 0.0, 0.0, 0.0
    for kind, table in (("cation", CATIONS), ("anion", ANIONS)):
        for key, label, mw, z, lam in table:
            meq = c[key] * z / mw
            if kind == "cation":
                cat += meq
            else:
                an += meq
            cond += meq * lam
            rows.append({"key": key, "ion": label, "kind": kind, "mg": c[key], "meq": meq, "caco3": meq * 50.04})
    cond += 1000 * 10 ** (-ph) * 349.8 + 1000 * 10 ** (ph - 14) * 198.6
    tds = comp_tds(c)
    hardness = c["ca"] * 2.497 + c["mg"] * 4.118
    alk = c["hco3"] * 50 / 61.017 + c["co3"] * 50 / 30.0
    lsi, phs = lsi_calc(tds, t, c["ca"], alk, ph)
    cbe = (cat - an) / (cat + an) * 100 if (cat + an) > 0 else 0.0
    return {"c": c, "rows": rows, "tds": tds, "hardness": hardness, "alk": alk, "cond": cond, "cbe": cbe, "cat": cat,
            "an": an, "osm_bar": comp_osm_bar(c, t), "lsi": lsi, "phs": phs, "ph": ph, "t": t,
            "sat": saturation_pct(c, t), "resistivity": 1e6 / cond if cond > 0 else 0.0}


# =====================================================
# CHEMICAL pH ADJUSTMENT AND PERMEATE COMPOSITION
# =====================================================
ACIDS = {"H2SO4": (49.04, "so4", 96.06 / 98.08), "HCl": (36.46, "cl", 35.453 / 36.46)}
CHEM_DEFAULTS = {"H2SO4": (98.0, 1.84), "HCl": (32.0, 1.16), "NaOH": (50.0, 1.52), "None": (100.0, 1.0)}


def ph_adjust(comp, ph_now, ph_target, chem, t):
    """Dose (mg/L, 100 %) of acid / NaOH that brings a stream from ph_now to ph_target (alkalinity balance, total carbonate conserved)."""
    c = dict(comp)
    out = {"dose": 0.0, "chem": chem, "note": "", "ph": ph_now, "comp": c}
    if chem in (None, "None", ""):
        return out
    alk0, ct = comp_alk_ct(c)
    alk0 += oh_h(ph_now, t)
    delta = carb_alk(ct, ph_target, t) + oh_h(ph_target, t) - alk0       # + = base needed, - = acid needed
    dose = 0.0
    if chem in ACIDS:
        eq, ion, frac = ACIDS[chem]
        if delta < 0:
            dose = -delta * eq
            c[ion] += dose * frac
        else:
            out["note"] = f"Target pH {ph_target:.2f} is above the stream pH {ph_now:.2f} - {chem} cannot raise pH."
    elif chem == "NaOH":
        if delta > 0:
            dose = delta * 40.0
            c["na"] += dose * 22.99 / 40.0
        else:
            out["note"] = f"Target pH {ph_target:.2f} is below the stream pH {ph_now:.2f} - NaOH cannot lower pH."
    if dose > 0:
        a0, a1, a2 = alphas(ph_target, t)
        c["hco3"], c["co3"], c["co2"] = ct * a1 * 61.017, ct * a2 * 60.009, ct * a0 * 44.009
        out["ph"] = ph_target
    out["dose"], out["comp"] = dose, c
    return out


def boron_rejection(ph):
    for lim, rej in ((7.5, 85.0), (8.0, 90.0), (8.5, 93.0), (9.0, 95.0), (9.5, 97.0)):
        if ph < lim:
            return rej
    return 98.5


def permeate_comp(c, y, rej_pct, age, sp_inc, ph_feed, datasheet=False, scale=1.0):
    """Permeate composition.
    Calibrated model (default): passage x flux-averaged feed-concentrate concentration (log-mean), grown with membrane age and
    multiplied by the dilute-feed factor (calibrated to IMSDesign).
    datasheet=True: the library salt rejection is applied exactly to the feed concentration (new membrane, no log-mean, no ageing,
    no dilute-feed factor) - permeate = feed x (1 - rejection)."""
    if datasheet:
        lm, sp = 1.0, min(max(1 - rej_pct / 100, 0.0), 1.0)
    else:
        lm = log(1 / (1 - y)) / y if 0 < y < 1 else 1.0
        sp = (1 - rej_pct / 100) * (1 + sp_inc / 100) ** age
        if comp_tds(c) < SP_DILUTE_TDS:
            sp *= SP_DILUTE_FACTOR
        sp = min(sp * scale, 1.0)             # scale = salt-passage multiplier found by "Match product conductivity"
    p = blank_comp()
    for k in ION_KEYS:
        p[k] = c[k] * lm * sp
    p["sio2"] = c["sio2"] * lm * min(sp * SILICA_SP_FACTOR, 1.0)
    p["boron"] = c["boron"] * lm * (1 - boron_rejection(ph_feed) / 100)
    p["co2"] = c["co2"] * CO2_PASSAGE
    return p


def conc_comp(c, p, f, p_cum):
    cc = f - p_cum
    if cc <= 0:
        return dict(c)
    return {k: max((f * c[k] - p_cum * p[k]) / cc, 0.0) for k in c}


# =====================================================
# PASS DESIGN: flows, stages, flux, hydraulics
# =====================================================
def get_stages(n):
    ns = int(max(min(_f(f"p{n}_stages", 3 if n == 1 else 2), 3), 1))
    out = []
    for i in range(1, ns + 1):
        dv, de = DEF_STAGE[n][i]
        out.append((max(int(_f(f"p{n}_s{i}_v", dv)), 1), max(int(_f(f"p{n}_s{i}_e", de)), 1)))
    return out


def pass_calc(f_m3h, p_m3h, stages, mem, osm_feed_bar, t, age, decl, perm_psi, rec_el=0.10):
    a_el = mem["area_ft2"]
    f, p = f_m3h * GPM, p_m3h * GPM
    areas = [v * e * a_el for v, e in stages]
    area = sum(areas)
    flux = p * 1440 / area if area > 0 else 0.0
    y = p / f if f > 0 else 0.0
    ff = (1 - decl / 100) ** age
    ndp = flux / (mem["a_w"] * tcf(t) * ff) if mem["a_w"] > 0 and ff > 0 else 0.0
    rows, feed_i, p_cum, dp_total = [], f, 0.0, 0.0
    n_series = 0
    for i, ((v, e), a) in enumerate(zip(stages, areas), start=1):
        perm_i = p * a / area if area > 0 else 0.0
        conc_i = feed_i - perm_i
        feed_v, conc_v = feed_i / v, conc_i / v
        lead = (flux * a_el / 1440) / feed_v * 100 if feed_v > 0 else 0.0
        avg_v = (feed_v + conc_v) / 2
        dp_el = mem["dp_ref"] * (avg_v / (50.0 * (float(mem.get("size_in", 8.0)) / 8.0) ** 2)) ** DP_EXPONENT     # reference flow scales with the element cross-section
        rows.append({"stage": i, "vessels": v, "elements": e, "area": a, "feed": feed_i, "perm": perm_i, "conc": conc_i,
                     "feed_v": feed_v, "conc_v": conc_v, "lead_rec": lead, "dp_el": dp_el, "dp_stage": dp_el * e})
        feed_i, p_cum, dp_total, n_series = conc_i, p_cum + perm_i, dp_total + dp_el * e, n_series + e
    lm = log(1 / (1 - y)) / y if 0 < y < 1 else 1.0
    pi_avg = osm_feed_bar * lm * PSI
    pf = ndp + pi_avg + perm_psi + dp_total / 2
    pr = pf
    for r in rows:
        r["p_in"] = pr
        pr -= r["dp_stage"]
    return {"f": f, "p": p, "c": f - p, "f_m3h": f_m3h, "p_m3h": p_m3h, "c_m3h": f_m3h - p_m3h, "y": y, "area": area,
            "n_el": sum(v * e for v, e in stages), "n_vessels": sum(v for v, e in stages), "flux": flux, "ff": ff,
            "tcf": tcf(t), "ndp": ndp, "pi_avg": pi_avg, "dp_total": dp_total, "pf": pf, "rows": rows,
            "n_series": n_series, "rec_capacity": (1 - (1 - rec_el) ** n_series) * 100}


def pass_default(n, what):
    """Default per-pass inputs: pass 1 treats the raw water, later passes treat RO permeate."""
    return {"rec": 75.0 if n == 1 else 85.0, "age": 3.0, "decl": 7.0 if n == 1 else 3.0, "sp": 7.0 if n == 1 else 5.0}[what]


REJ_BASES = ["Match product conductivity", "Calibrated model", "Datasheet rejection"]
REJ_BASIS_DEFAULT = "Match product conductivity"
COND_BAND = (12.0, 17.0)          # typical RO product conductivity (uS/cm) of the plant this tool is used for
COND_TARGET_DEFAULT = 14.5        # middle of the band


def rej_match():
    """True when the salt passage is scaled so that the RO product conductivity equals the target (see _design_matched)."""
    return str(ss.get("rej_basis", REJ_BASIS_DEFAULT)).startswith("Match")


def _design_matched():
    """Run design_calc with a salt-passage multiplier k (all passes) until the RO product conductivity equals the target.
    The product conductivity of an N-pass system varies about as k**N, so a few fixed-point steps are enough."""
    target = max(_f("target_cond", COND_TARGET_DEFAULT), 0.01)
    npass = int(min(max(_f("passes", 1), 1), MAX_PASSES))
    k, best = 1.0, None
    for _ in range(14):
        d = design_calc(_scale=k)
        if not d:
            return None
        c = comp_cond(d["product"])
        d["match"] = {"target": target, "k": k, "cond": c, "reached": abs(c - target) <= 0.01 * target}
        best = d
        if c <= 0 or d["match"]["reached"]:
            break
        k = min(max(k * (target / c) ** (1.0 / npass), 1e-4), 1e4)
    return best


def rej_datasheet():
    """True when the user chose to apply the datasheet salt rejection exactly (see permeate_comp)."""
    return str(ss.get("rej_basis", REJ_BASIS_DEFAULT)).startswith("Datasheet")


def design_calc(_scale=None):
    """Complete design for 1-4 passes: flows, chemistry-adjusted streams, hydraulics, power. Returns None when the design is incomplete.
    _scale = salt-passage multiplier (internal, used by the 'Match product conductivity' basis)."""
    if _scale is None and rej_match():
        return _design_matched()
    fa = feed_analysis()
    passes = int(min(max(_f("passes", 1), 1), MAX_PASSES))
    mems = selected_membranes_n(passes)
    if any(m is None for m in mems):
        return None
    t = fa["t"]
    q = max(_f("product_flow", 0.0), 0.0)
    if q <= 0:
        return None
    rec = [min(max(_f(f"p{n}_rec", pass_default(n, "rec")), 1), 99) / 100 for n in range(1, passes + 1)]
    # flows (product driven): the last pass makes the plant product and every pass is fed with the permeate of the pass before it
    p_m3h, f_m3h, c_m3h = [0.0] * passes, [0.0] * passes, [0.0] * passes
    p_m3h[-1] = q
    for i in range(passes - 1, -1, -1):
        f_m3h[i] = p_m3h[i] / rec[i]
        c_m3h[i] = f_m3h[i] - p_m3h[i]
        if i > 0:
            p_m3h[i - 1] = f_m3h[i]
    recycle = passes >= 2 and bool(ss.get("recycle", True))
    raw = f_m3h[0] - (sum(c_m3h[1:]) if recycle else 0.0)
    perm_psi = _f("perm_pressure", 0.0)

    # ---- chemistry and hydraulics, pass by pass ----
    raw_comp = fa["c"]
    comp_in, ph_in = raw_comp, fa["ph"]
    pl = []
    for i in range(passes):
        n = i + 1
        if n == 1:
            chem, target = ss.get("p1_chem", "None"), _f("p1_ph", fa["ph"])
        else:
            chem, target = ss.get(f"p{n}_chem", "NaOH" if n == 2 else "None"), _f(f"p{n}_ph", 8.2)
        adj = ph_adjust(comp_in, ph_in, target, chem, t)
        feed, ph_feed = adj["comp"], adj["ph"]
        age, decl, spi = _f(f"age{n}", pass_default(n, "age")), _f(f"decl{n}", pass_default(n, "decl")), _f(f"sp{n}", pass_default(n, "sp"))
        calc = pass_calc(f_m3h[i], p_m3h[i], get_stages(n), mems[i], comp_osm_bar(feed, t), t, age, decl, perm_psi,
                         REC_PER_ELEMENT[1 if n == 1 else 2])
        perm = permeate_comp(feed, calc["y"], mems[i]["rejection"], age, spi, ph_feed, datasheet=rej_datasheet(), scale=_scale or 1.0)
        stage_conc, pc = [], 0.0
        for r in calc["rows"]:
            pc += r["perm"]
            stage_conc.append(conc_comp(feed, perm, calc["f"], pc))
        conc = stage_conc[-1]
        ph_perm = comp_ph(perm, t, 5.5 if n == 1 else 6.0)
        pl.append({"n": n, "mem": mems[i], "adj": adj, "feed": feed, "ph_feed": ph_feed, "perm": perm, "ph_perm": ph_perm,
                   "conc": conc, "ph_conc": comp_ph(conc, t, ph_feed + 0.3), "stage_conc": stage_conc, "calc": calc})
        comp_in, ph_in = perm, ph_perm

    first, last = pl[0], pl[-1]
    second = pl[1] if passes >= 2 else None
    out = {"fa": fa, "m1": mems[0], "m2": mems[1] if passes >= 2 else mems[0], "mems": mems, "pl": pl, "passes": passes, "t": t,
           "q": q, "raw": raw, "recycle": recycle, "raw_comp": raw_comp, "overall_rec": q / raw * 100 if raw > 0 else 0.0,
           # pass 1 / pass 2 keys kept for the older pages
           "adj1": first["adj"], "feed1": first["feed"], "perm1": first["perm"], "conc1": first["conc"], "stage_conc1": first["stage_conc"],
           "p1": first["calc"], "ph1": first["ph_feed"], "perm1_ph": first["ph_perm"],
           "adj2": second["adj"] if second else None, "feed2": second["feed"] if second else None,
           "perm2": second["perm"] if second else None, "conc2": second["conc"] if second else None,
           "stage_conc2": second["stage_conc"] if second else [], "p2": second["calc"] if second else None,
           "ph2": second["ph_feed"] if second else None, "product": last["perm"], "product_ph": last["ph_perm"]}

    # ---- power (IMSDesign method) ----
    ep, em, ev = _f("eff_pump", 87.0) / 100, _f("eff_motor", 95.0) / 100, _f("eff_vfd", 97.0) / 100
    eff = max(ep * em * ev, 1e-6)
    for e in pl:
        pdict = e["calc"]
        kw = pdict["f"] * pdict["pf"] / 1714 * HP_KW / eff
        pdict["kw"], pdict["bhp"] = kw, kw / HP_KW
    out["power_kw"] = sum(e["calc"]["kw"] for e in pl)
    prod_kgal_h = q * GPM * 60 / 1000
    out["spec_kwh_kgal"] = out["power_kw"] / prod_kgal_h if prod_kgal_h > 0 else 0.0
    out["spec_kwh_m3"] = out["power_kw"] / q if q > 0 else 0.0
    # ---- concentrate scaling indicators (pass 1 concentrate: the highest salinity in the plant) ----
    p1 = first["calc"]
    cf = p1["f"] / p1["c"] if p1["c"] > 0 else 1.0
    out["cf"] = cf
    out["sat_conc"] = saturation_pct(first["feed"], t, cf)
    conc1 = first["conc"]
    alk_c = conc1["hco3"] * 50 / 61.017 + conc1["co3"] * 50 / 30.0
    out["lsi_conc"], out["phs_conc"] = lsi_calc(comp_tds(conc1), t, conc1["ca"], alk_c, first["ph_conc"])
    out["ph_conc"] = first["ph_conc"]
    out["tds_product"] = comp_tds(out["product"])
    return out


def guideline_flux(water, pass_no, vendor):
    """Recommended maximum flux (gfd). Pass 2 is fed with RO permeate, so it uses the RO/NF-permeate row (pass-2 column)."""
    lib = load_library()
    if pass_no >= 2:
        water = "RO/NF Permeate"
    row = lib["flux"].get(water, FLUX_DEFAULT.get(water, [12.0, 15.0]))
    return float(row[0 if pass_no == 1 else 1]) * float(lib["vendors"].get(vendor, VENDOR_DEFAULTS).get("flux_scale", 1.0))


def run_checks(d):
    """Design cautions. Each item: level ok|warn|bad|info. 'bad' (red) means the design should not be used as is."""
    checks = []

    def add(level, text):
        checks.append({"level": level, "text": text})
    if not d:
        add("bad", "The design is incomplete - select the membrane, enter the product flow and the stage layout.")
        return checks
    fa, water = d["fa"], ss.get("water_type", "Municipal Water")
    t = d["t"]
    for n, pd_, mem in [(e["n"], e["calc"], e["mem"]) for e in d["pl"]]:
        vp = vendor_profile(mem["vendor"])
        guide = guideline_flux(water, n, mem["vendor"])
        fl = pd_["flux"]
        basis = water if n == 1 else "RO permeate feed"
        if fl > guide * 1.15:
            add("bad", f"PASS {n} FLUX TOO HIGH: {fl:.1f} gfd exceeds the recommended {guide:.1f} gfd for {basis} "
                       f"by {(fl / guide - 1) * 100:.0f} %. Add elements (needs about {math.ceil(pd_['n_el'] * fl / guide)} in total).")
        elif fl > guide:
            add("warn", f"Pass {n} flux {fl:.1f} gfd is above the recommended {guide:.1f} gfd for {basis} "
                        f"(+{(fl / guide - 1) * 100:.0f} %); about {math.ceil(pd_['n_el'] * fl / guide)} elements would meet it.")
        elif fl < guide * 0.5:
            add("info", f"Pass {n} flux {fl:.1f} gfd is low (below 50 % of {guide:.1f} gfd): the membrane area may be oversized.")
        else:
            add("ok", f"Pass {n} flux {fl:.1f} gfd is within the recommended {guide:.1f} gfd for {basis}.")
        # per-vessel hydraulics
        worst_f = max(r["feed_v"] for r in pd_["rows"])
        sz = (float(mem.get("size_in", 8.0)) / 8.0) ** 2          # vendor flow limits are for 8-inch elements; scaled with the cross-section for 4-inch
        lim_f = vp["max_feed_gpm"] * sz
        if worst_f > lim_f:
            add("bad", f"PASS {n} FEED FLOW PER VESSEL {worst_f:.1f} gpm exceeds the {lim_f:.0f} gpm maximum - add vessels in the first stage.")
        elif worst_f > 0.9 * lim_f:
            add("warn", f"Pass {n} feed flow per vessel {worst_f:.1f} gpm is above 90 % of the {lim_f:.0f} gpm maximum.")
        last = pd_["rows"][-1]
        lim_c = vp["min_conc_gpm"] * sz
        if last["conc_v"] < lim_c:
            add("bad", f"PASS {n} CONCENTRATE FLOW PER VESSEL {last['conc_v']:.1f} gpm is below the {lim_c:.0f} gpm minimum - reduce recovery or vessels in the last stage.")
        elif last["conc_v"] < 1.1 * lim_c:
            add("warn", f"Pass {n} concentrate flow per vessel {last['conc_v']:.1f} gpm is close to the {lim_c:.0f} gpm minimum.")
        lead = pd_["rows"][0]["lead_rec"]
        if lead > vp["max_lead_rec"]:
            add("bad", f"PASS {n} LEAD-ELEMENT RECOVERY {lead:.1f} % exceeds {vp['max_lead_rec']:.0f} %.")
        elif lead > 0.9 * vp["max_lead_rec"]:
            add("warn", f"Pass {n} lead-element recovery {lead:.1f} % is close to the {vp['max_lead_rec']:.0f} % limit.")
        worst_dp = max(r["dp_stage"] for r in pd_["rows"])
        if worst_dp > vp["max_dp_vessel"]:
            add("bad", f"PASS {n} VESSEL PRESSURE DROP {worst_dp:.1f} psi exceeds {vp['max_dp_vessel']:.0f} psi.")
        if max(r["dp_el"] for r in pd_["rows"]) > vp["max_dp_element"]:
            add("bad", f"PASS {n} ELEMENT PRESSURE DROP exceeds {vp['max_dp_element']:.0f} psi.")
        cap = pd_["rec_capacity"]
        rec = pd_["y"] * 100
        if rec > cap + 10:
            add("bad", f"PASS {n} RECOVERY {rec:.0f} % is too high for {pd_['n_series']} elements in series (about {cap:.0f} % possible) - add a stage or elements.")
        elif rec > cap + 3:
            add("warn", f"Pass {n} recovery {rec:.0f} % is at the limit for {pd_['n_series']} elements in series (about {cap:.0f} %).")
        if pd_["pf"] > mem["max_pressure"]:
            add("bad", f"PASS {n} FEED PRESSURE {pd_['pf']:.0f} psi exceeds the {mem['max_pressure']:.0f} psi limit of {mem['model']}.")
        if mem["type"] == "SWRO" and water != "Sea Water":
            add("warn", f"Pass {n}: {mem['model']} is a seawater membrane but the water type is {water}.")
        if mem["type"] != "SWRO" and water == "Sea Water":
            add("bad", f"PASS {n}: {mem['model']} is a brackish-water membrane - not suitable for Sea Water.")
        if str(mem.get("source", "")).upper().startswith("TEMPLATE"):
            add("warn", f"{mem['model']}: TEMPLATE data - replace it on the Library page.")
        if "nano" in str(mem.get("type", "")).lower():
            add("warn", f"Pass {n}: {mem['model']} is a nanofiltration membrane - the salt-passage model treats all ions alike, so divalent-ion "
                        f"rejection and product TDS are only indicative; confirm with the vendor software.")
    vp1 = vendor_profile(d["m1"]["vendor"])
    if t > vp1["max_temp_c"]:
        add("bad", f"FEED TEMPERATURE {t:.1f} °C exceeds the {vp1['max_temp_c']:.0f} °C maximum.")
    ph_ = d["ph1"]
    if ph_ < vp1["ph_min"] or ph_ > vp1["ph_max"]:
        add("bad", f"PASS 1 FEED pH {ph_:.2f} is outside the {vp1['ph_min']:.0f}-{vp1['ph_max']:.0f} range.")
    sdi, sdi_max = _f("sdi", 0.0), vp1["max_sdi"]
    if sdi > sdi_max:
        add("bad", f"FEED SDI {sdi:.1f} exceeds {sdi_max:.0f}. Recommended for {water}: {SDI_REQ.get(water, '')}.")
    elif sdi > 0:
        add("ok", f"Feed SDI {sdi:.1f} (recommended for {water}: {SDI_REQ.get(water, '')}).")
    if _f("free_cl", 0.0) > vp1["max_free_cl"] and smbs_dose() <= 0:
        add("bad", "FREE CHLORINE will oxidise the polyamide membrane - dose SMBS.")
    elif _f("free_cl", 0.0) > vp1["max_free_cl"]:
        add("ok", f"Free chlorine {_f('free_cl', 0.0):.2f} mg/L is removed with SMBS.")
    if fa["c"]["fe"] > 0.1 or fa["c"]["mn"] > 0.05:
        add("warn", f"Iron {fa['c']['fe']:.2f} / manganese {fa['c']['mn']:.2f} mg/L may foul the membranes - add iron/manganese removal.")
    # scaling
    sat = d["sat_conc"]
    flagged = [k for k, v in sat.items() if v > 100]
    dose_as = chemical_program(d)["antiscalant_dose"]
    if flagged and dose_as <= 0:
        add("bad", "SCALING: " + ", ".join(f"{k} {sat[k]:.0f} %" for k in flagged) + " in the concentrate - antiscalant is required.")
    elif flagged:
        add("warn", "Scaling potential in the concentrate: " + ", ".join(f"{k} {sat[k]:.0f} %" for k in flagged) + f" - antiscalant {dose_as:.1f} mg/L applied.")
    else:
        add("ok", "No sparingly-soluble salt exceeds saturation in the concentrate.")
    if d["lsi_conc"] > 0 and d["adj1"]["dose"] <= 0 and dose_as <= 0:
        add("warn", f"Concentrate LSI {d['lsi_conc']:+.2f} > 0: CaCO3 scaling - add acid or antiscalant.")
    elif d["lsi_conc"] > 0:
        add("info", f"Concentrate LSI {d['lsi_conc']:+.2f} > 0 - controlled with antiscalant / pH adjustment.")
    # product quality target
    target = _f("target_tds", 0.0)
    if target > 0:
        if d["tds_product"] > target:
            add("bad" if d["passes"] >= 2 else "warn",
                f"PRODUCT TDS {d['tds_product']:.1f} mg/L exceeds the target {target:.1f} mg/L" +
                (" - add a second pass." if d["passes"] == 1 else "."))
        else:
            add("ok", f"Product TDS {d['tds_product']:.1f} mg/L meets the target {target:.1f} mg/L.")
    if abs(fa["cbe"]) > 10:
        add("warn", f"Feed charge balance error {fa['cbe']:+.1f} % - check the analysis.")
    for e in d["pl"]:
        if e["adj"]["note"]:
            add("warn", e["adj"]["note"])
    if d.get("match"):
        m = d["match"]
        if m["reached"]:
            add("info", f"Salt-passage basis = matched product conductivity: the model salt passage was multiplied by {m['k']:.2f} so that the RO product "
                        f"conductivity is {m['cond']:.1f} uS/cm (target {m['target']:.1f}; typical band {COND_BAND[0]:.0f}-{COND_BAND[1]:.0f} uS/cm).")
        else:
            add("warn", f"Product conductivity {m['cond']:.1f} uS/cm could not be matched to the target {m['target']:.1f} uS/cm "
                        f"(salt-passage multiplier {m['k']:.2f}) - check the feed analysis and the target.")
    if rej_datasheet():
        add("info", "Salt-passage basis = datasheet rejection: permeate = feed x (1 - library rejection), new membrane, no ageing, no log-mean "
                    "and no dilute-feed correction. Permeate quality is optimistic compared with the calibrated model (IMSDesign-type result).")
    return checks


def overall(checks):
    lv = [c["level"] for c in checks]
    return "bad" if "bad" in lv else ("warn" if "warn" in lv else "ok")


# =====================================================
# CHEMICALS (every chemical with dose, consumption, solution volume and cost)
# =====================================================
POST_CHEMS = [  # key, label, ion effects per mg of 100 % chemical
    ("pt_naoh", "NaOH", 40.0),
    ("pt_nahco3", "NaHCO3", 84.007),
    ("pt_na2co3", "Na2CO3", 105.99),
    ("pt_caoh2", "Ca(OH)2", 74.093),
    ("pt_h2so4", "H2SO4", 98.08),
    ("pt_hcl", "HCl", 36.46),
    ("pt_co2", "CO2", 44.009),
    ("pt_naocl", "NaOCl", 74.44),
]


def antiscalant_recommend(d, product):
    if not product:
        return 0.0
    base = float(product.get("base_dose", 3.0))
    n_flag = sum(1 for v in d["sat_conc"].values() if v > 100)
    dose = base + 0.5 * n_flag + (0.5 if d["lsi_conc"] > 0 else 0.0) + (0.5 if d["overall_rec"] > 80 else 0.0)
    return min(dose, 2 * base)


def post_treatment(d):
    """Final water after the post-treatment doses (mg/L, 100 %): composition, pH, alkalinity, hardness, LSI."""
    t = d["t"]
    c = dict(d["product"])
    ph0 = d["product_ph"]
    alk, ct = comp_alk_ct(c)
    alk += oh_h(ph0, t)
    dose = {k: _f(k, 0.0) for k, _, _ in POST_CHEMS}
    alk += dose["pt_naoh"] / 40.0 + dose["pt_nahco3"] / 84.007 + 2 * dose["pt_na2co3"] / 105.99 + 2 * dose["pt_caoh2"] / 74.093 \
        - 2 * dose["pt_h2so4"] / 98.08 - dose["pt_hcl"] / 36.46
    ct += dose["pt_nahco3"] / 84.007 + dose["pt_na2co3"] / 105.99 + dose["pt_co2"] / 44.009
    c["na"] += dose["pt_naoh"] * 22.99 / 40.0 + dose["pt_nahco3"] * 22.99 / 84.007 + dose["pt_na2co3"] * 45.98 / 105.99 \
        + dose["pt_naocl"] * 22.99 / 74.44
    c["ca"] += dose["pt_caoh2"] * 40.078 / 74.093
    c["so4"] += dose["pt_h2so4"] * 96.06 / 98.08
    c["cl"] += dose["pt_hcl"] * 35.453 / 36.46 + dose["pt_naocl"] * 35.453 / 74.44
    ph = solve_ph(alk, ct, t) if ct > 0 or alk != 0 else ph0
    a0, a1, a2 = alphas(ph, t)
    c["hco3"], c["co3"], c["co2"] = ct * a1 * 61.017, ct * a2 * 60.009, ct * a0 * 44.009
    tds = comp_tds(c)
    alk_caco3 = c["hco3"] * 50 / 61.017 + c["co3"] * 50 / 60.009 * 2
    lsi, phs = lsi_calc(tds, t, c["ca"], max(alk_caco3, 0.01), ph)
    return {"comp": c, "ph": ph, "tds": tds, "alk": alk_caco3, "hardness": c["ca"] * 2.497 + c["mg"] * 4.118, "lsi": lsi,
            "phs": phs, "dose": dose, "cond": comp_cond(c), "any": any(v > 0 for v in dose.values())}


def smbs_dose():
    """SMBS (Na2S2O5) dose in mg/L (100 %): manual dose, or free chlorine x ratio."""
    if str(ss.get("smbs_mode", "Manual dose")).startswith("Manual"):
        return _f("smbs_dose_manual", 3.0)
    return _f("free_cl", 0.0) * _f("smbs_ratio", 3.0)


def chemical_program(d):
    """Rows for every chemical: dose, flow, kg/h (100 %), solution kg/h and L/h, kg/day, cost per day."""
    g = _f
    rows = []
    lib = load_library()
    product = next((a for a in lib["antiscalants"] if a.get("product") == ss.get("as_product")), None)
    rec = antiscalant_recommend(d, product)
    as_dose = g("as_dose_manual", 0.0) if str(ss.get("as_mode", "Recommended")).startswith("Manual") else rec

    def add(name, point, dose, flow, conc, sg, cost_key):
        kg_h = dose * flow / 1000
        sol = kg_h / (conc / 100) if conc > 0 else 0.0
        lph = sol / sg if sg > 0 else 0.0
        cost_kg = g(cost_key, 0.0)
        rows.append({"name": name, "point": point, "dose": dose, "flow": flow, "kg_h": kg_h, "conc": conc, "sg": sg,
                     "sol_kg_h": sol, "l_h": lph, "kg_day": kg_h * 24, "sol_kg_day": sol * 24, "l_day": lph * 24,
                     "cost_day": sol * 24 * cost_kg, "cost_kg": cost_kg})

    raw = d["raw"]
    add("SMBS (Na2S2O5)", "RO feed (dechlorination)", smbs_dose(), raw, g("smbs_conc", 10.0), g("smbs_sg", 1.10), "cost_smbs")
    add("Antiscalant", "RO feed", as_dose, raw, g("as_conc", 40.0), g("as_sg", 1.0), "cost_as")
    add("NaOCl", "RO feed (disinfection)", g("naocl_dose", 0.0), raw, g("naocl_conc", 10.0), g("naocl_sg", 1.30), "cost_naocl")
    if d["adj1"]["chem"] in ACIDS or d["adj1"]["chem"] == "NaOH":
        c1, s1 = g("p1_conc", CHEM_DEFAULTS[d["adj1"]["chem"]][0]), g("p1_sg", CHEM_DEFAULTS[d["adj1"]["chem"]][1])
        add(f"{d['adj1']['chem']} (pass 1 pH)", "RO feed", d["adj1"]["dose"], raw, c1, s1, "cost_p1")
    for e in d["pl"][1:]:
        n, adj = e["n"], e["adj"]
        if adj["chem"] not in ("None", None, ""):
            dc = CHEM_DEFAULTS.get(adj["chem"], (100.0, 1.0))
            add(f"{adj['chem']} (pass {n} pH)", f"Pass {n} feed", adj["dose"], d["pl"][n - 2]["calc"]["p_m3h"],
                g(f"p{n}_conc", dc[0]), g(f"p{n}_sg", dc[1]), f"cost_p{n}")
    for key, label, mw in POST_CHEMS:
        if g(key, 0.0) > 0:
            add(f"{label} (post-treatment)", "Product", g(key, 0.0), d["q"], 100.0, 1.0, "cost_" + key)
    q = d["q"]
    for r in rows:
        r["cost_m3"] = r["cost_day"] / (q * 24) if q > 0 else 0.0
    return {"rows": rows, "antiscalant_dose": as_dose, "antiscalant_rec": rec, "product": product,
            "cost_day": sum(r["cost_day"] for r in rows), "cost_m3": sum(r["cost_m3"] for r in rows)}


# =====================================================
# WATER QUALITY TABLE (IMSDesign style)
# =====================================================
QUALITY_KEYS = [k for k in ION_KEYS] + ["sio2", "boron", "co2"]
QUALITY_LABEL = {**ION_LABEL, "sio2": "SiO2", "boron": "B", "co2": "CO2"}


def quality_table(d):
    cols = [("Raw water", d["raw_comp"], d["fa"]["ph"]), ("RO feed", d["feed1"], d["ph1"])]
    for e in d["pl"]:
        n = e["n"]
        if n > 1:
            cols.append((f"Pass {n} feed", e["feed"], e["ph_feed"]))
        cols += [(f"Pass {n} permeate", e["perm"], e["ph_perm"]), (f"Pass {n} concentrate", e["conc"], e["ph_conc"])]
    data = {"Parameter": [QUALITY_LABEL[k] for k in QUALITY_KEYS] + ["TDS", "pH"]}
    for name, comp, ph in cols:
        data[name] = [round(comp[k], 3) for k in QUALITY_KEYS] + [round(comp_tds(comp), 2), round(ph, 2)]
    df = pd.DataFrame(data)
    keep = df[(df["Parameter"].isin(["TDS", "pH"])) | (df.drop(columns="Parameter").abs().sum(axis=1) > 0)]
    return keep.reset_index(drop=True)


def _basic_quality(c, ph):
    return {"tds": comp_tds(c), "ph": ph, "cond": comp_cond(c), "hardness": c["ca"] * 2.497 + c["mg"] * 4.118,
            "alk": c["hco3"] * 50 / 61.017 + c["co3"] * 50 / 30.0}


def effluent_summary(d):
    """Treated water after RO: flows, product (permeate) and concentrate (reject) quality, rejection by species.
    The discharged concentrate is the pass-1 concentrate, plus the pass-2 concentrate when it is not recycled."""
    t = d["t"]
    streams = [(d["pl"][0]["conc"], d["pl"][0]["calc"]["c_m3h"])]
    if not d["recycle"]:
        streams += [(e["conc"], e["calc"]["c_m3h"]) for e in d["pl"][1:]]
    conc_flow = sum(f for _, f in streams)
    conc = {k: sum(c[k] * f for c, f in streams) / conc_flow for k in streams[0][0]} if conc_flow > 0 else dict(streams[0][0])
    raw, prod = d["raw_comp"], d["product"]
    ph_conc = comp_ph(conc, t, d["ph_conc"])
    pt = post_treatment(d)
    return {"flow_raw": d["raw"], "flow_prod": d["q"], "flow_conc": conc_flow, "rec": d["overall_rec"],
            "raw": raw, "prod": prod, "conc": conc, "post": pt if pt["any"] else None,
            "q": {"raw": _basic_quality(raw, d["fa"]["ph"]), "prod": _basic_quality(prod, d["product_ph"]),
                  "conc": _basic_quality(conc, ph_conc)},
            "osm_conc_psi": comp_osm_bar(conc, t) * PSI, "cf": d["cf"], "lsi_conc": d["lsi_conc"], "sat_conc": d["sat_conc"],
            "tds_rej": (1 - comp_tds(prod) / comp_tds(raw)) * 100 if comp_tds(raw) > 0 else 0.0}


def effluent_rows(e):
    """One row per species / parameter: raw water, RO product, rejection %, (post-treated product), concentrate, concentration factor."""
    post, rows = e["post"], []

    def add(param, unit, raw, prod, conc, post_v=None, show_rej=True):
        ok = show_rej and raw and raw > 0
        rows.append({"param": param, "unit": unit, "raw": raw, "prod": prod, "conc": conc, "post": post_v,
                     "rej": (1 - prod / raw) * 100 if ok else None, "factor": conc / raw if ok else None})
    for k in QUALITY_KEYS:
        if e["raw"][k] > 0 or e["prod"][k] > 0:
            add(QUALITY_LABEL[k], "mg/L", e["raw"][k], e["prod"][k], e["conc"][k], post["comp"][k] if post else None)
    q = e["q"]
    add("TDS", "mg/L", q["raw"]["tds"], q["prod"]["tds"], q["conc"]["tds"], post["tds"] if post else None)
    add("pH", "-", q["raw"]["ph"], q["prod"]["ph"], q["conc"]["ph"], post["ph"] if post else None, False)
    add("Conductivity", "µS/cm", q["raw"]["cond"], q["prod"]["cond"], q["conc"]["cond"], post["cond"] if post else None)
    add("Hardness", "mg/L as CaCO3", q["raw"]["hardness"], q["prod"]["hardness"], q["conc"]["hardness"], post["hardness"] if post else None)
    add("Alkalinity", "mg/L as CaCO3", q["raw"]["alk"], q["prod"]["alk"], q["conc"]["alk"], post["alk"] if post else None)
    return rows


# =====================================================
# PDF REPORT
# =====================================================
NAVY = colors.HexColor("#14283A")
BLUE = colors.HexColor("#0E7FA8")
LIGHT = colors.HexColor("#EEF4F8")
GRID = colors.HexColor("#BCCBD8")


def build_pdf_report():
    g = ss.get
    d = design_calc()
    checks = run_checks(d)
    status = overall(checks)
    project = g("project_name", "HSKH RO Project")
    now = datetime.now().strftime("%d %b %Y  %H:%M")
    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("t", parent=styles["Title"], textColor=NAVY, fontSize=22, alignment=0, spaceAfter=2)
    s_sub = ParagraphStyle("s", parent=styles["Normal"], textColor=colors.grey, fontSize=10)
    s_h = ParagraphStyle("h", parent=styles["Heading2"], textColor=BLUE, fontSize=13, spaceBefore=12, spaceAfter=5)
    s_cell = ParagraphStyle("c", parent=styles["Normal"], fontSize=8.5, leading=10.5)
    s_small = ParagraphStyle("sm", parent=styles["Normal"], fontSize=8, leading=10, textColor=colors.HexColor("#555555"))

    def P(text, st_=s_cell):
        return Paragraph(escape(ascii_txt(text)), st_)

    def tbl(rows, header=None, widths=None, wrap_cols=(), font=8.5):
        data = [[ascii_txt(c) for c in header]] if header else []
        for r in rows:
            data.append([P(c) if (j in wrap_cols and isinstance(c, str)) else ascii_txt(c) for j, c in enumerate(r)])
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
        style = [("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), font),
                 ("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        start = 0
        if header:
            start = 1
            style += [("BACKGROUND", (0, 0), (-1, 0), BLUE), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                      ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
        for i in range(start, len(data)):
            if (i - start) % 2 == 1:
                style.append(("BACKGROUND", (0, i), (-1, i), LIGHT))
        t.setStyle(TableStyle(style))
        return t

    W = 174 * mm
    kv = [W * 0.42, W * 0.58]
    story = [Paragraph(escape(f"{APP_TITLE} - Design Report"), s_title),
             Paragraph(escape(ascii_txt(f"{project}  |  {now}")), s_sub), Spacer(1, 6)]

    def section(title, rows, header=None, widths=None, wrap_cols=(), font=8.5):
        story.append(Paragraph(escape(ascii_txt(title)), s_h))
        story.append(tbl(rows, header, widths or kv, wrap_cols, font))

    fa = feed_analysis()
    verdict = {"ok": "ALL CHECKS PASSED", "warn": "PASSED WITH WARNINGS", "bad": "NOT VALID - RED CAUTIONS"}[status]
    m1 = d["m1"] if d else None
    section("1. Project & Verdict", [
        ["Project", str(project)], ["Client", g("pi_client", "")], ["Location", g("pi_location", "")],
        ["Prepared by", g("pi_engineer", "")], ["Project number / revision", f"{g('pi_number', '')} / {g('pi_revision', '0')}"],
        ["Water type", g("water_type", "")], ["RO passes", str(d["passes"]) if d else "-"],
        ["Membrane (pass 1)", f"{m1['vendor']} {m1['model']}" if m1 else "none"],
        ["Design verdict", verdict]])
    ion_rows = [[r["ion"], fmt(r["mg"], 3), fmt(r["caco3"], 3)] for r in fa["rows"] if r["mg"] > 0]
    section("2. Feed Water", [
        ["Temperature / pH", f"{fmt(fa['t'], 1)} C / {fmt(fa['ph'], 2)}"], ["TDS", fmt(fa["tds"], 1, "mg/L")],
        ["Conductivity at 25 C", fmt(fa["cond"], 1, "uS/cm")], ["Hardness / alkalinity", f"{fmt(fa['hardness'], 1)} / {fmt(fa['alk'], 1)} mg/L CaCO3"],
        ["Osmotic pressure", f"{fmt(fa['osm_bar'], 2)} bar ({fmt(fa['osm_bar'] * PSI, 1)} psi)"],
        ["CO2 (calculated)", fmt(fa["c"]["co2"], 2, "mg/L")], ["LSI (feed)", fmt(fa["lsi"], 2)],
        ["Charge balance", f"{fmt(fa['cbe'], 1)} %"]])
    story.append(Spacer(1, 6))
    story.append(tbl(ion_rows or [["-", "-", "-"]], ["Ion", "mg/L", "mg/L as CaCO3"], [W * 0.34, W * 0.33, W * 0.33]))

    if d:
        pl = d["pl"]
        header = ["Parameter"] + [f"Pass {e['n']}" for e in pl]

        def per(label, fn):
            return [label] + [fn(e) for e in pl]
        rows = [
            per("Membrane", lambda e: f"{e['mem']['vendor']} {e['mem']['model']}"),
            per("Feed pH", lambda e: fmt(e["ph_feed"], 2)),
            per("Recovery (%)", lambda e: fmt(e["calc"]["y"] * 100, 1)),
            per("Feed flow (m3/h | gpm)", lambda e: f"{fmt(e['calc']['f_m3h'], 2)} | {fmt(e['calc']['f'], 1)}"),
            per("Permeate flow (m3/h | gpm)", lambda e: f"{fmt(e['calc']['p_m3h'], 2)} | {fmt(e['calc']['p'], 1)}"),
            per("Concentrate flow (m3/h | gpm)", lambda e: f"{fmt(e['calc']['c_m3h'], 2)} | {fmt(e['calc']['c'], 1)}"),
            per("Average flux (gfd)", lambda e: fmt(e["calc"]["flux"], 1)),
            per("Elements / vessels", lambda e: f"{e['calc']['n_el']} / {e['calc']['n_vessels']}"),
            per("Membrane area (ft2)", lambda e: fmt(e["calc"]["area"], 0)),
            per("Fouling factor / TCF", lambda e: f"{fmt(e['calc']['ff'], 3)} / {fmt(e['calc']['tcf'], 3)}"),
            per("Average NDP (psi)", lambda e: fmt(e["calc"]["ndp"], 1)),
            per("Feed pressure (psi)", lambda e: fmt(e["calc"]["pf"], 1)),
            per("Pumping power (kW)", lambda e: fmt(e["calc"]["kw"], 1))]
        pad = [""] * (len(pl) - 1)
        rows += [["Plant product flow", f"{fmt(d['q'], 2)} m3/h"] + pad,
                 ["Raw feed flow / overall recovery", f"{fmt(d['raw'], 2)} m3/h / {fmt(d['overall_rec'], 1)} %"] + pad,
                 ["Total pumping power", fmt(d["power_kw"], 1, "kW")] + pad,
                 ["Specific energy", f"{fmt(d['spec_kwh_kgal'], 2)} kWh/kgal ({fmt(d['spec_kwh_m3'], 2)} kWh/m3)"] + pad]
        section("3. System Design Summary", rows, header, [W * 0.30] + [W * 0.70 / len(pl)] * len(pl),
                wrap_cols=tuple(range(1, len(pl) + 1)), font=8 if len(pl) < 3 else 7)
        story.append(Paragraph("4. Stage Details", s_h))
        for e in d["pl"]:
            n, pdx = e["n"], e["calc"]
            story.append(tbl([[f"{r['stage']}", f"{r['vessels']} x {r['elements']}", fmt(r["feed"], 1), fmt(r["perm"], 1), fmt(r["conc"], 1),
                               fmt(r["feed_v"], 1), fmt(r["conc_v"], 1), fmt(r["lead_rec"], 1), fmt(r["dp_stage"], 1), fmt(r["p_in"], 0)]
                              for r in pdx["rows"]],
                             [f"Pass {n} stage", "Vessels x el.", "Feed gpm", "Perm gpm", "Conc gpm", "Feed/vessel", "Conc/vessel", "Lead rec %", "dP psi", "Inlet psi"],
                             [W * 0.12, W * 0.11, W * 0.09, W * 0.09, W * 0.09, W * 0.11, W * 0.11, W * 0.10, W * 0.09, W * 0.09], font=7.5))
            story.append(Spacer(1, 5))
        story.append(Paragraph("5. Design Cautions", s_h))
        icon = {"ok": "OK", "warn": "WARNING", "bad": "FAIL", "info": "INFO"}
        story.append(tbl([[icon[c["level"]], c["text"]] for c in checks], ["Result", "Check"], [W * 0.14, W * 0.86], wrap_cols=(1,)))

        cp = chemical_program(d)
        story.append(PageBreak())
        crow = [[r["name"], r["point"], fmt(r["dose"], 2), fmt(r["flow"], 1), fmt(r["kg_h"], 3), f"{fmt(r['conc'], 0)}% / {fmt(r['sg'], 2)}",
                 fmt(r["sol_kg_h"], 3), fmt(r["l_h"], 2), fmt(r["kg_day"], 1), fmt(r["cost_day"], 0)] for r in cp["rows"] if r["dose"] > 0]
        story.append(Paragraph("6. Chemical Requirements", s_h))
        story.append(tbl(crow or [["-"] * 10], ["Chemical", "Point", "Dose mg/L", "Flow m3/h", "kg/h 100%", "Conc / SG", "Soln kg/h", "L/h", "kg/day 100%", "Cost/day"],
                         [W * 0.19, W * 0.15, W * 0.08, W * 0.08, W * 0.09, W * 0.10, W * 0.08, W * 0.07, W * 0.09, W * 0.07], wrap_cols=(0, 1), font=7))
        story.append(Spacer(1, 4))
        story.append(P(f"Antiscalant: {ss.get('as_product', '')} - recommended {fmt(cp['antiscalant_rec'], 2)} mg/L, applied {fmt(cp['antiscalant_dose'], 2)} mg/L. "
                       f"Chemical cost: {fmt(cp['cost_day'], 0)} per day ({fmt(cp['cost_m3'], 3)} per m3 of product).", s_small))
        story.append(Paragraph("7. Concentrate Scaling Indicators", s_h))
        story.append(tbl([[k, fmt(v, 1) + " %"] for k, v in d["sat_conc"].items()] + [["LSI (concentrate)", fmt(d["lsi_conc"], 2)], ["Concentration factor", fmt(d["cf"], 2)]],
                         ["Indicator", "Value"], [W * 0.5, W * 0.5]))
        qt = quality_table(d)
        story.append(PageBreak())
        eff = effluent_summary(d)
        eq_, ef = eff["q"], eff
        section("8. Treated Water after RO (Product & Concentrate)", [
            ["Raw feed flow", fmt(ef["flow_raw"], 2, "m3/h")], ["Product (permeate) flow", fmt(ef["flow_prod"], 2, "m3/h")],
            ["Concentrate (reject) flow", fmt(ef["flow_conc"], 2, "m3/h")], ["Overall recovery", fmt(ef["rec"], 1, "%")],
            ["Product TDS / pH", f"{fmt(eq_['prod']['tds'], 2)} mg/L / {fmt(eq_['prod']['ph'], 2)}"],
            ["Product conductivity", fmt(eq_["prod"]["cond"], 2, "uS/cm")], ["TDS rejection", fmt(ef["tds_rej"], 2, "%")],
            ["Concentrate TDS / pH", f"{fmt(eq_['conc']['tds'], 1)} mg/L / {fmt(eq_['conc']['ph'], 2)}"],
            ["Concentrate osmotic pressure", fmt(ef["osm_conc_psi"], 1, "psi")], ["Concentrate LSI", fmt(ef["lsi_conc"], 2)]])
        story.append(Spacer(1, 6))
        eff_rows = effluent_rows(eff)
        story.append(tbl([[r["param"], r["unit"], fmt(r["raw"], 3), fmt(r["prod"], 3), "-" if r["rej"] is None else fmt(r["rej"], 2),
                           fmt(r["conc"], 3)] for r in eff_rows],
                         ["Parameter", "Unit", "Raw water", "RO product", "Rejection %", "Concentrate"],
                         [W * 0.20, W * 0.17, W * 0.16, W * 0.16, W * 0.15, W * 0.16], font=7.5))
        if ef["post"]:
            story.append(Spacer(1, 4))
            story.append(P(f"After post-treatment: pH {fmt(ef['post']['ph'], 2)}, TDS {fmt(ef['post']['tds'], 2)} mg/L, alkalinity "
                           f"{fmt(ef['post']['alk'], 1)} mg/L CaCO3, hardness {fmt(ef['post']['hardness'], 1)} mg/L CaCO3, LSI {fmt(ef['post']['lsi'], 2)}.", s_small))
        story.append(PageBreak())
        story.append(Paragraph("9. Water Quality by Stream (mg/L)", s_h))
        def short_name(c):
            return re.sub(r"Pass (\d)", r"P\1", str(c)).replace("permeate", "perm").replace("concentrate", "conc").replace("Raw water", "Raw")
        data_cols = list(qt.columns[1:])
        for ci in range(0, len(data_cols), 7):             # at most 7 stream columns per table so that 3-4 pass designs stay readable
            chunk = ["Parameter"] + data_cols[ci:ci + 7]
            story.append(tbl([[str(x) for x in r] for r in qt[chunk].values.tolist()], [short_name(c) for c in chunk],
                             [W * 0.14] + [W * 0.86 / (len(chunk) - 1)] * (len(chunk) - 1), font=7))
            story.append(Spacer(1, 5))
        pt = post_treatment(d)
        story.append(Paragraph("10. Product Water After Post-Treatment", s_h))
        story.append(tbl([["pH", fmt(pt["ph"], 2)], ["TDS", fmt(pt["tds"], 2, "mg/L")], ["Alkalinity", fmt(pt["alk"], 1, "mg/L CaCO3")],
                          ["Hardness", fmt(pt["hardness"], 1, "mg/L CaCO3")], ["LSI", fmt(pt["lsi"], 2)]], None, kv))
    story.append(Paragraph("11. Basis & Limitations", s_h))
    notes = [(f"Salt passage basis: matched to a product conductivity of {d['match']['target']:.1f} uS/cm (typical band {COND_BAND[0]:.0f}-{COND_BAND[1]:.0f} uS/cm); "
              f"the calibrated-model salt passage is multiplied by {d['match']['k']:.2f}."
              if (d and d.get("match")) else
              "Salt passage basis: DATASHEET rejection applied exactly to the feed concentration (new membrane) - optimistic permeate quality."
              if rej_datasheet() else
              "Salt passage basis: calibrated model - library rejection grown with membrane age, log-mean feed-concentrate concentration and a dilute-feed factor (calibrated to IMSDesign)."),
             "Flux = permeate / membrane area; fouling factor = (1 - flux decline)^age; feed pressure = NDP + osmotic pressure (log-mean) + permeate pressure + half the vessel dP.",
             "Pump power = flow x pressure / (1714 x pump x motor x VFD efficiency); specific energy per kgal of plant product (IMSDesign method).",
             "Chemical doses come from an alkalinity balance with total carbonate conserved; CO2 passes the membrane with a passage of 0.88 (calibrated to IMSDesign).",
             "Membrane permeability and element pressure drop are type-typical unless a membrane is marked calibrated; vendor guideline limits are typical 8-inch values.",
             "Concentrate = mass balance of the stage concentrates (the pass-2 concentrate is added when it is not recycled); product values are salt passage x log-mean feed-concentrate concentration.",
             "This is an estimating tool. Confirm the final design with the membrane manufacturer's projection software (IMSDesign, WAVE, LG Q+, Toray DS2, LewaPlus)."]
    for n_ in notes:
        story.append(Paragraph("- " + escape(ascii_txt(n_)), s_small))

    def decor(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(BLUE)
        canvas.setLineWidth(1.2)
        canvas.line(18 * mm, A4[1] - 15 * mm, A4[0] - 18 * mm, A4[1] - 15 * mm)
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(NAVY)
        canvas.drawString(18 * mm, A4[1] - 12 * mm, APP_TITLE)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawRightString(A4[0] - 18 * mm, A4[1] - 12 * mm, ascii_txt(str(project))[:60])
        canvas.drawString(18 * mm, 10 * mm, f"Generated {now}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=22 * mm, bottomMargin=18 * mm,
                            title=f"{APP_TITLE} - {project}", author="HSKH")
    doc.build(story, onFirstPage=decor, onLaterPages=decor)
    return buf.getvalue()
# <<< PURE-END


# =====================================================
# LOOK & FEEL  (themes: page / sidebar gradient + box colours)
# =====================================================
THEMES = {
    # plain light theme: flat light-grey page, no blue gradient anywhere
    "plain": {
        "__BG__": "#F4F6F8", "__SIDE__": "linear-gradient(135deg, #1B3F66 0%, #5A82AC 14%, #2A5483 30%, #6C94BE 46%, #2F5B8C 62%, #5A82AC 80%, #1B3F66 100%)", "__HTXT__": "#14202B", "__HSUB__": "#4A5968",
        "__HBG__": "rgba(244,246,248,.98)", "__PAGEH__": "#14202B", "__CHIPBG__": "#FFFFFF", "__CHIPBD__": "#C5CDD6", "__CHIPTX__": "#14202B",
        "__ACC__": "#2F86C0", "__ACCD__": "#1D6397", "__TXT__": "#14202B", "__TXT2__": "#22303D", "__SUB__": "#4A5968",
        "__CARDBG__": "#FFFFFF", "__CARDBD__": "#D5DCE3", "__TILEBG__": "#F8FAFB", "__TILEBD__": "#D5DCE3",
        "__SHADOW__": "rgba(20,32,43,.10)",
        "__NAVBG__": "rgba(255,255,255,.12)", "__NAVBD__": "rgba(255,255,255,.35)", "__SBBOX__": "rgba(255,255,255,.14)", "__SBBOXBD__": "rgba(255,255,255,.35)",
        "__SBBG__": "linear-gradient(180deg, #4F78A3 0%, #2A5483 35%, #5A82AC 60%, #1B3F66 100%)",
        "__SBTX__": "#FFFFFF", "__SBHV__": "rgba(255,255,255,.24)", "__SBBRAND__": "#FFFFFF",
        "__NAVACTBG__": "#FFFFFF", "__NAVACTTX__": "#14202B", "__NAVBAR__": "#2F86C0", "__BTN1__": "#3E9BD4", "__BTN2__": "#2478AD",
    },
    # bluish gradient page + sidebar, white boxes, white tabs, black text
    "sky blue": {
        "__BG__": "linear-gradient(135deg, #EAF3FC 0%, #BFD9F2 32%, #8DBBE8 68%, #5E9BD8 100%)", "__HTXT__": "#000000", "__HSUB__": "#1F2D3A",
        "__HBG__": "rgba(234,243,252,.96)", "__PAGEH__": "#000000", "__CHIPBG__": "#FFFFFF", "__CHIPBD__": "#8FB4D8", "__CHIPTX__": "#000000",
        "__ACC__": "#2F86C0", "__ACCD__": "#1D6397", "__TXT__": "#000000", "__TXT2__": "#111111", "__SUB__": "#2B2B2B",
        "__CARDBG__": "#FFFFFF", "__CARDBD__": "#A9C4DE", "__TILEBG__": "#FFFFFF", "__TILEBD__": "#B9CFE4",
        "__SHADOW__": "rgba(20,60,110,.28)",
        "__SIDE__": "linear-gradient(135deg, #0A1F3D 0%, #123A6B 45%, #0B2447 100%)", "__NAVBG__": "#FFFFFF", "__NAVBD__": "#9DBBD8", "__SBBOX__": "rgba(255,255,255,.92)", "__SBBOXBD__": "#9DBBD8", "__SBBG__": "linear-gradient(180deg, #14407A 0%, #0A1F3D 100%)", "__SBTX__": "#000000", "__SBHV__": "#E3F0FC",
        "__NAVACTBG__": "#FFFFFF", "__NAVACTTX__": "#000000", "__NAVBAR__": "#1D6397", "__BTN1__": "#3E9BD4", "__BTN2__": "#2478AD",
    },
    # metallic bluish-grey page + sidebar (one seamless gradient), white boxes
    "metal blue": {
        "__BG__": "linear-gradient(135deg, #2B3A4B 0%, #6F869C 16%, #3C4D61 32%, #7A90A6 50%, #475A70 68%, #6A8096 84%, #2B3A4B 100%)", "__HTXT__": "#F3F7FB", "__HSUB__": "#C3D0DD",
        "__HBG__": "rgba(40,54,70,.95)", "__PAGEH__": "#F3F7FB", "__CHIPBG__": "#2E3F52", "__CHIPBD__": "#7790A8", "__CHIPTX__": "#EEF3F8",
        "__ACC__": "#2F86C0", "__ACCD__": "#1D6397", "__TXT__": "#16384F", "__TXT2__": "#1F4A66", "__SUB__": "#5A7389",
        "__CARDBG__": "#FFFFFF", "__CARDBD__": "#B8C8D8", "__TILEBG__": "#FFFFFF", "__TILEBD__": "#CBD8E4",
        "__SHADOW__": "rgba(5,15,30,.5)",
        "__NAVBG__": "rgba(255,255,255,.08)", "__NAVBD__": "rgba(255,255,255,.22)", "__SBBOX__": "rgba(255,255,255,.12)", "__SBBOXBD__": "rgba(255,255,255,.28)", "__SBBG__": "transparent", "__SBTX__": "#F2F6FA", "__SBHV__": "rgba(255,255,255,.18)",
        "__NAVACTBG__": "#EEF3F8", "__NAVACTTX__": "#16384F", "__NAVBAR__": "#2F86C0", "__BTN1__": "#3E9BD4", "__BTN2__": "#2478AD",
    },
    # light grey -> light blue page gradient, white boxes, light blue sidebar with blue active tab
    "light blue": {
        "__BG__": "linear-gradient(135deg, #ECEFF2 0%, #DCE6EE 40%, #BFD9EE 100%)", "__HTXT__": "#16384F", "__HSUB__": "#5A7389",
        "__HBG__": "rgba(240,244,248,.96)", "__PAGEH__": "#16384F", "__CHIPBG__": "#FFFFFF", "__CHIPBD__": "#A9C2D6", "__CHIPTX__": "#16384F",
        "__ACC__": "#2F86C0", "__ACCD__": "#1D6397", "__TXT__": "#16384F", "__TXT2__": "#1F4A66", "__SUB__": "#5A7389",
        "__CARDBG__": "#FFFFFF", "__CARDBD__": "#C9D6E2", "__TILEBG__": "#FFFFFF", "__TILEBD__": "#D3DEE8",
        "__SHADOW__": "rgba(30,60,90,.18)",
        "__NAVBG__": "rgba(255,255,255,.65)", "__NAVBD__": "rgba(47,134,192,.25)", "__SBBOX__": "rgba(255,255,255,.75)", "__SBBOXBD__": "rgba(47,134,192,.30)",
        "__SBBG__": "linear-gradient(180deg, #E4EAF0 0%, #C9DDEE 100%)", "__SBTX__": "#16384F", "__SBHV__": "rgba(47,134,192,.15)",
        "__NAVACTBG__": "#2F86C0", "__NAVACTTX__": "#FFFFFF", "__NAVBAR__": "#16384F", "__BTN1__": "#3E9BD4", "__BTN2__": "#2478AD",
    },
    # metallic grey page + sidebar (one seamless gradient), light grey data boxes
    "grey": {
        "__BG__": "linear-gradient(135deg, #2A2E33 0%, #6B7279 20%, #3C4046 38%, #7A8087 56%, #484D54 76%, #2A2E33 100%)", "__HTXT__": "#F4F5F7", "__HSUB__": "#B9BEC6",
        "__HBG__": "rgba(44,48,53,.95)", "__PAGEH__": "#F4F5F7", "__CHIPBG__": "#2E3238", "__CHIPBD__": "#6A707A", "__CHIPTX__": "#EEF0F2",
        "__ACC__": "#2F86C0", "__ACCD__": "#1D6397", "__TXT__": "#23272D", "__TXT2__": "#2F353C", "__SUB__": "#5A616B",
        "__CARDBG__": "linear-gradient(135deg, #F6F7F8 0%, #E3E6EA 100%)", "__CARDBD__": "#B5BAC2", "__TILEBG__": "#FBFBFC", "__TILEBD__": "#CBCFD5",
        "__SHADOW__": "rgba(0,0,0,.45)",
        "__NAVBG__": "rgba(255,255,255,.07)", "__NAVBD__": "rgba(255,255,255,.18)", "__SBBOX__": "rgba(255,255,255,.10)", "__SBBOXBD__": "rgba(255,255,255,.25)", "__SBBG__": "transparent", "__SBTX__": "#F2F3F5", "__SBHV__": "rgba(255,255,255,.16)",
        "__NAVACTBG__": "#EDEFF1", "__NAVACTTX__": "#23272D", "__NAVBAR__": "#2F86C0", "__BTN1__": "#3E9BD4", "__BTN2__": "#2478AD",
    },
    # light grey -> light green page, light blue data boxes, dark grey-green tab rail
    "grey green": {
        "__BG__": "linear-gradient(135deg, #E8EAEC 0%, #D3E0D7 45%, #B9DDBB 100%)", "__HTXT__": "#24402C", "__HSUB__": "#5C7565",
        "__HBG__": "rgba(236,240,238,.96)", "__PAGEH__": "#24402C", "__CHIPBG__": "#FFFFFF", "__CHIPBD__": "#9DB8A5", "__CHIPTX__": "#24402C",
        "__ACC__": "#2F86C0", "__ACCD__": "#1D6397", "__TXT__": "#16384F", "__TXT2__": "#1F4A66", "__SUB__": "#4C6F86",
        "__CARDBG__": "linear-gradient(135deg, #EAF5FD 0%, #D6EBF9 100%)", "__CARDBD__": "#8FBFE0", "__TILEBG__": "#F5FAFE", "__TILEBD__": "#B7D5EA",
        "__SHADOW__": "rgba(30,60,50,.22)",
        "__NAVBG__": "rgba(255,255,255,.07)", "__NAVBD__": "rgba(255,255,255,.16)", "__SBBOX__": "rgba(255,255,255,.12)", "__SBBOXBD__": "rgba(255,255,255,.25)", "__SBBG__": "linear-gradient(180deg, #4B6455 0%, #2F4439 100%)", "__SBTX__": "#F1F6F2", "__SBHV__": "rgba(255,255,255,.18)",
        "__NAVACTBG__": "#DCEEFA", "__NAVACTTX__": "#16384F", "__NAVBAR__": "#4FA66A", "__BTN1__": "#3E9BD4", "__BTN2__": "#2478AD",
    },
    # light-brown page, light-green data boxes, dark-brown vertical tab rail
    "light brown": {
        "__BG__": "linear-gradient(135deg, #F1E7D6 0%, #E2D0B3 50%, #D3BB95 100%)", "__HTXT__": "#4A3320", "__HSUB__": "#7C634A",
        "__HBG__": "rgba(241,231,214,.96)", "__PAGEH__": "#4A3320", "__CHIPBG__": "#FBF6EC", "__CHIPBD__": "#C3A682", "__CHIPTX__": "#4A3320",
        "__ACC__": "#5E9E4A", "__ACCD__": "#437A33", "__TXT__": "#2A4426", "__TXT2__": "#36573A", "__SUB__": "#5D7856",
        "__CARDBG__": "#E3F1DC", "__CARDBD__": "#A6CB9A", "__TILEBG__": "#F4FAF0", "__TILEBD__": "#BAD6AF", "__SHADOW__": "rgba(74,51,32,.22)",
        "__NAVBG__": "rgba(255,255,255,.07)", "__NAVBD__": "rgba(255,255,255,.16)", "__SBBOX__": "rgba(255,255,255,.12)", "__SBBOXBD__": "rgba(255,255,255,.25)", "__SBBG__": "linear-gradient(180deg, #80623F 0%, #5B4229 100%)", "__SBTX__": "#F7EFE0", "__SBHV__": "rgba(255,255,255,.18)",
        "__NAVACTBG__": "#E3F1DC", "__NAVACTTX__": "#2A4426", "__NAVBAR__": "#5E9E4A", "__BTN1__": "#74B35C", "__BTN2__": "#4F8A3C",
    },
    # dark alternative
    "charcoal": {
        "__BG__": "linear-gradient(135deg, #1B1F24 0%, #2B313A 50%, #434B56 100%)", "__HTXT__": "#F4F7FA", "__HSUB__": "#B9C5D1",
        "__HBG__": "rgba(27,31,36,.96)", "__PAGEH__": "#F4F7FA", "__CHIPBG__": "#2E343C", "__CHIPBD__": "#5C6874", "__CHIPTX__": "#E8EDF2",
        "__ACC__": "#0E9AC9", "__ACCD__": "#0A6E92", "__TXT__": "#14283A", "__TXT2__": "#2A4A63", "__SUB__": "#58708A",
        "__CARDBG__": "#FFFFFF", "__CARDBD__": "#B7C7D6", "__TILEBG__": "#F4F8FB", "__TILEBD__": "#C6D6E2", "__SHADOW__": "rgba(0,0,0,.30)",
        "__NAVBG__": "rgba(255,255,255,.07)", "__NAVBD__": "rgba(255,255,255,.16)", "__SBBOX__": "rgba(255,255,255,.12)", "__SBBOXBD__": "rgba(255,255,255,.25)", "__SBBG__": "linear-gradient(180deg, #2B313A 0%, #1B1F24 100%)", "__SBTX__": "#EAF0F5", "__SBHV__": "rgba(255,255,255,.14)",
        "__NAVACTBG__": "#FFFFFF", "__NAVACTTX__": "#14283A", "__NAVBAR__": "#0E9AC9", "__BTN1__": "#1C95C2", "__BTN2__": "#0E7FA8",
    },
}


def apply_layout_css():
    css = """
    <style>
    :root { color-scheme: light; }
    footer { visibility: hidden; }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stToolbarActions"], [data-testid="stAppDeployButton"], [data-testid="stDecoration"] { display: none !important; }
    [data-testid="stToolbar"] { visibility: visible !important; background: transparent !important; }
    [data-testid="stMainMenu"] { display: flex !important; visibility: visible !important; }
    [data-testid="stMainMenu"] button, [data-testid="stMainMenu"] svg { color: #FFFFFF !important; fill: #FFFFFF !important; }
    [data-testid="stElementContainer"]:has(style), .element-container:has(style) { display: none !important; }

    html, body { background: #2A5483 !important; }
    .stApp { background: __SIDE__ !important; min-height: 100vh; }
    [data-testid="stAppViewContainer"] { background: transparent !important; }
    [data-testid="stMain"], [data-testid="stBottom"] > div { background: transparent !important; }
    .block-container { max-width: __W__vw !important; padding: 0 12px 3rem 12px !important; background: __BG__; min-height: 100vh; box-shadow: 0 0 14px rgba(0,0,0,.14); margin-top: 0 !important; }
    @media (max-width: 1100px) { .block-container { max-width: 96vw !important; } }
    .mdw { padding-bottom: .1rem; }

    /* ---------- title band (stays on top while scrolling) ---------- */
    [data-testid="stElementContainer"]:has(.hdr), .element-container:has(.hdr) {
        position: sticky; top: 0; z-index: 999; background: __HBG__; backdrop-filter: blur(6px);
        box-shadow: 0 5px 12px __SHADOW__; border-radius: 0 0 12px 12px; padding: 8px 10px 0 10px; }
    .hdr { display:flex; justify-content:space-between; align-items:flex-end; gap:16px; padding: 6px 4px 12px 4px; border-bottom: 3px solid __ACC__; }
    .hdr-title { font-size: 21px; font-weight: 900; color:__HTXT__; letter-spacing:.5px; line-height:1.05; }
    .hdr-sub { color:__HSUB__; font-size:11px; letter-spacing:2.5px; text-transform:uppercase; margin-top:4px; font-weight:700; }
    .hdr-right { display:flex; flex-direction:column; align-items:flex-end; gap:6px; }
    .chip { background:__CHIPBG__; border:1px solid __CHIPBD__; color:__CHIPTX__; padding:4px 12px; border-radius:999px; font-size:12.5px; font-weight:700; white-space:nowrap; }
    .chip.ok { border-color:__ACC__; }
    .chip.dgood { background:#E6F6EC; border-color:#1B8F5A; color:#1B4D34; }
    .chip.dwarn { background:#FFF7E8; border-color:#E08A00; color:#6B4A00; }
    .chip.dbad  { background:#FDECEC; border-color:#C62828; color:#7A1F1F; }
    .page-h { text-shadow:0 1px 2px rgba(255,255,255,.5); color:__PAGEH__; font-size:18px; font-weight:800; margin: 4px 2px 0 2px; letter-spacing:.3px; }

    /* ---------- data boxes ---------- */
    [class*="st-key-card_"] { background:__CARDBG__; border:1px solid __CARDBD__; border-left:6px solid __ACC__; border-radius:12px;
        padding: 7px 11px 8px 10px; box-shadow: 0 3px 10px __SHADOW__; margin-bottom: .2rem; gap: .3rem; border-radius:9px; }
    .card-title { font-weight:800; color:__TXT__; font-size:13px; letter-spacing:.3px; line-height:1.3; border-bottom:2px dashed __ACC__; padding-bottom:3px; }
    .sub { font-weight:800; color:__ACCD__; font-size:11px; text-transform:uppercase; letter-spacing:.7px; line-height:1.3; margin-top:4px; }
    .pmeta { color:__SUB__; font-size:12px; line-height:1.45; }
    .lhead { font-weight:800; color:__ACCD__; font-size:10.5px; text-transform:uppercase; letter-spacing:.6px; }

    .tiles { display:grid; grid-template-columns: repeat(auto-fill, minmax(118px, 1fr)); gap:5px; }
    .tile { background:__TILEBG__; border:1px solid __TILEBD__; border-bottom:3px solid __ACC__; border-radius:6px; padding:3px 7px; min-width:0; min-height:36px; }
    .tile .t-l { font-size:9px; color:__SUB__; text-transform:uppercase; letter-spacing:.5px; line-height:1.3; }
    .tile .t-v { font-size:12px; font-weight:800; color:__TXT__; line-height:1.3; overflow-wrap:anywhere; }
    .tile.warn { border-bottom-color:#E08A00; background:#FFF7E8; }
    .tile.bad  { border-bottom-color:#C62828; background:#FDECEC; }
    .tile.good { border-bottom-color:#1B8F5A; background:#EEF8F1; }

    .chk { padding:3px 8px; border-left:4px solid; border-radius:5px; margin-bottom:3px; font-size:11.5px; line-height:1.4; }
    .chk.ok   { background:#F4FAF0; border-color:#1B8F5A; color:#1B4D34; }
    .chk.warn { background:#FFF7E8; border-color:#E08A00; color:#6B4A00; }
    .chk.bad  { background:#FDECEC; border-color:#C62828; color:#7A1F1F; font-weight:700; }
    .chk.info { background:#EEF4FA; border-color:#5B8DB8; color:#1F3F5C; }
    .eq { display:inline-block; margin-top:.45rem; font-size:12.5px; color:__SUB__; }

    [data-testid="stWidgetLabel"] p { font-size:11px; font-weight:600; color:__TXT2__ !important; margin-bottom:0; }
    [data-testid="stNumberInput"] input, [data-testid="stTextInput"] input { font-size:12px; padding:.15rem .4rem; }
    [data-testid="stNumberInput"] > div > div, [data-testid="stTextInput"] > div > div { min-height: 1.7rem; }
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div { min-height:1.7rem; font-size:12px; }
    [data-testid="stAlert"] { padding: .25rem .6rem; font-size: 11.5px; }
    .stCaption, [data-testid="stCaptionContainer"] { color:__SUB__ !important; }
    [data-testid="stDataFrame"], [data-testid="stDataEditor"] { border:1px solid __TILEBD__; border-radius:8px; }

    .stButton button, .stDownloadButton button { background: linear-gradient(180deg,__BTN1__,__BTN2__); color:#fff; border:0;
        border-radius:7px; font-weight:700; width:100%; padding:.2rem .5rem; font-size:12px; }
    .stButton button p, .stDownloadButton button p { color:#fff; }
    .stButton button:hover, .stDownloadButton button:hover { background:__ACCD__; color:#fff; }
    .stButton button:disabled { background:#A9B5A4; color:#fff; }

    /* ---------- vertical tab rail (left) ---------- */
    [data-testid="stSidebar"] { background: __SBBG__ !important; border-right: 1px solid rgba(0,0,0,.18); }
    [data-testid="stSidebar"] > div, [data-testid="stSidebarContent"], [data-testid="stSidebarHeader"] { background: transparent !important; }
    [data-testid="stSidebar"] * { color:__SBTX__; }
    .sb-brand { font-size:24px; font-weight:900; letter-spacing:.5px; line-height:1.1; padding:6px 2px 12px 2px; border-bottom:2px solid __ACC__; }
    .sb-brand small { display:block; font-size:11px; font-weight:700; letter-spacing:2.5px; opacity:.8; text-transform:uppercase; margin-top:3px; }
    .sb-brand, .sb-brand *, .sb-h { color:__SBBRAND__ !important; }
    .sb-h { font-size:11px; letter-spacing:2px; font-weight:800; opacity:.75; margin:10px 0 0 2px; text-transform:uppercase; }
    .sb-status { font-size:12px; background:__SBBOX__; border:1px solid __SBBOXBD__; border-radius:8px; padding:7px 10px; line-height:1.5; }
    .st-key-sidenav button { justify-content:flex-start; text-align:left; font-size:13px; padding:.4rem .6rem; border-radius:8px; margin-bottom:.05rem; }
    .st-key-sidenav button[kind="secondary"], .st-key-sidenav button[data-testid="stBaseButton-secondary"] {
        background:__NAVBG__ !important; border:1px solid __NAVBD__ !important; border-left:5px solid transparent !important; box-shadow:none !important; }
    .st-key-sidenav button[kind="secondary"] *, .st-key-sidenav button[data-testid="stBaseButton-secondary"] * { color:__SBTX__ !important; font-weight:600 !important; }
    .st-key-sidenav button[kind="secondary"]:hover, .st-key-sidenav button[data-testid="stBaseButton-secondary"]:hover {
        background:__SBHV__ !important; border-left-color:__ACC__ !important; }
    .st-key-sidenav button[kind="primary"], .st-key-sidenav button[data-testid="stBaseButton-primary"] {
        background:__NAVACTBG__ !important; border:1px solid __NAVACTBG__ !important; border-left:5px solid __NAVBAR__ !important; box-shadow:0 3px 8px rgba(0,0,0,.3) !important; outline:2px solid __NAVBAR__; }
    .st-key-sidenav button[kind="primary"] *, .st-key-sidenav button[data-testid="stBaseButton-primary"] * { color:__NAVACTTX__ !important; font-weight:800 !important; }

    /* ---------- inputs stay white with dark text (even if Streamlit is in dark mode) ---------- */
    [class*="st-key-card_"] p, [class*="st-key-card_"] li, [class*="st-key-card_"] label,
    [class*="st-key-card_"] [data-testid="stMarkdownContainer"], [class*="st-key-card_"] [data-testid="stCheckbox"] span,
    [class*="st-key-card_"] [data-testid="stRadio"] span { color:__TXT__ !important; }
    [data-testid="stTextInputRootElement"], [data-testid="stNumberInputContainer"], [data-testid="stTextAreaRootElement"],
    div[data-baseweb="input"], div[data-baseweb="textarea"], div[data-baseweb="select"] > div {
        background:#FFFFFF !important; background-color:#FFFFFF !important; border:1px solid #7D848E !important; border-radius:6px !important; }
    div[data-baseweb="base-input"], div[data-baseweb="base-input"] > div { background:transparent !important; background-color:transparent !important; }
    input, textarea { background-color:#FFFFFF !important; color:#111111 !important; -webkit-text-fill-color:#111111 !important; caret-color:#111111; }
    div[data-baseweb="select"] div, div[data-baseweb="select"] span, div[data-baseweb="select"] input {
        background-color:#FFFFFF !important; color:#111111 !important; -webkit-text-fill-color:#111111 !important; }
    div[data-baseweb="select"] svg { fill:#111111 !important; }
    input:disabled, textarea:disabled { background-color:#E8EAED !important; -webkit-text-fill-color:#555555 !important; color:#555555 !important; }
    div[data-baseweb="input"]:has(input:disabled), [data-testid="stNumberInputContainer"]:has(input:disabled) { background:#E8EAED !important; background-color:#E8EAED !important; }
    [data-testid="stNumberInput"] button { background-color:#FFFFFF !important; color:#111111 !important; border-color:#7D848E !important; }
    [data-testid="stNumberInput"] button svg { fill:#111111 !important; }
    [data-testid="stFileUploaderDropzone"] { background-color:#FFFFFF !important; border:1px dashed #7D848E !important; }
    [data-testid="stFileUploaderDropzone"] * { color:#111111 !important; }

    /* ---------- compact sizing for all pages (the flow diagram itself is not affected) ---------- */
    .block-container [data-testid="stVerticalBlock"] { gap: .3rem; }
    [data-testid="stHorizontalBlock"] { gap: .6rem; }
    [class*="st-key-card_"] { padding: 5px 9px 6px 9px; gap: .25rem; margin-bottom: .1rem; }
    .card-title { font-size: 12px; padding-bottom: 2px; }
    .page-h { font-size: 16px; margin: 2px 2px 0 2px; }
    .sub { font-size: 10px; margin-top: 2px; }
    .lhead { font-size: 9.5px; }
    .hdr { padding: 3px 4px 7px 4px; }
    .hdr-title { font-size: 17px; }
    .hdr-sub { font-size: 9.5px; letter-spacing: 2px; margin-top: 2px; }
    .tiles { grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: 4px; }
    .tile { padding: 2px 6px; min-height: 30px; }
    .tile .t-l { font-size: 8px; }
    .tile .t-v { font-size: 11px; }
    .chk { padding: 2px 7px; font-size: 10.5px; margin-bottom: 2px; }
    .eq { font-size: 11px; margin-top: .3rem; }
    [data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label p { font-size: 10px !important; line-height: 1.2; }
    [data-testid="stWidgetLabel"] { min-height: 0; margin-bottom: 0; }
    [data-testid="stNumberInputContainer"], [data-testid="stTextInputRootElement"] { min-height: 1.6rem !important; height: 1.6rem !important; }
    [data-testid="stNumberInput"] input, [data-testid="stTextInput"] input { font-size: 11px !important; padding: .05rem .35rem !important; height: 1.5rem; }
    [data-testid="stNumberInput"] button { min-height: 1.5rem !important; width: 1.5rem !important; }
    [data-testid="stTextAreaRootElement"] textarea { font-size: 11px !important; }
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div { min-height: 1.6rem !important; height: 1.6rem !important; font-size: 11px !important; }
    [data-testid="stSelectbox"] div[data-baseweb="select"] div, [data-testid="stSelectbox"] div[data-baseweb="select"] span { font-size: 11px !important; line-height: 1.2; }
    [data-testid="stSelectbox"] svg { width: 14px; height: 14px; }
    [data-testid="stCheckbox"] label p, [data-testid="stRadio"] label p, [data-testid="stCheckbox"] span, [data-testid="stRadio"] span { font-size: 10.5px !important; }
    [data-testid="stCheckbox"] { min-height: 1.4rem; }
    [data-testid="stRadio"] [role="radiogroup"] { gap: .3rem; }
    [class*="st-key-card_"] [data-testid="stMarkdownContainer"] p { font-size: 11.5px; margin-bottom: .2rem; line-height: 1.35; }
    .stCaption, [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p { font-size: 10px !important; line-height: 1.3; }
    [data-testid="stAlert"] { padding: .2rem .5rem; font-size: 10.5px; }
    [data-testid="stAlert"] p { font-size: 10.5px; }
    [data-testid="stDataFrame"] { font-size: 10px; }
    [data-testid="stFileUploaderDropzone"] { padding: .4rem .6rem; }
    [data-testid="stFileUploaderDropzone"] * { font-size: 10.5px !important; }
    .stButton button, .stDownloadButton button { font-size: 11px; padding: .1rem .4rem; min-height: 1.7rem; }
    .stButton button p, .stDownloadButton button p { font-size: 11px; }
    .st-key-sidenav button { font-size: 12px; padding: .3rem .5rem; }
    .sb-brand { font-size: 20px; }
    .sb-status { font-size: 11px; padding: 5px 8px; }

    /* ---------- IMSDesign-style compact tables ---------- */
    .rl { font-size: 10.5px; font-weight: 600; color: __TXT2__; line-height: 1.6rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .calcbox, .ybox { height: 1.6rem; line-height: 1.5rem; padding: 0 .4rem; font-size: 11px; color: #111; border: 1px solid #7D848E; border-radius: 6px; overflow: hidden; white-space: nowrap; }
    .calcbox { background: #E8EAED; text-align: right; }
    .ybox { background: #FFF200; text-align: center; font-weight: 700; }
    [class*="st-key-card_"] [data-testid="stVerticalBlock"] { gap: .2rem; }
    [class*="st-key-card_"] [data-testid="stHorizontalBlock"] { gap: .4rem; }

    .block-container { border-left: 4px solid __ACC__; border-right: 4px solid __ACC__; }

    /* ---------- no overlap / no extra gaps ---------- */
    [data-testid="stElementContainer"], .element-container { margin: 0 !important; min-width: 0; }
    [data-testid="stColumn"], [data-testid="column"] { min-width: 0 !important; }
    [class*="st-key-card_"] [data-testid="stHorizontalBlock"] [data-testid="stNumberInput"] button { display: none !important; }
    [class*="st-key-card_"] [data-testid="stHorizontalBlock"] [data-testid="stNumberInput"] input { padding-right: .35rem !important; text-align: right; }
    [data-testid="stMarkdownContainer"] { margin: 0 !important; }
    [data-testid="stExpander"] { margin-bottom: .1rem; }
    .page-h { padding-top: .3rem; }

    /* ---------- collapsible flow-diagram panel (readable header, white box) ---------- */
    [data-testid="stExpander"] { background: __CARDBG__; border: 1px solid __CARDBD__; border-left: 6px solid __ACC__; border-radius: 9px; box-shadow: 0 3px 10px __SHADOW__; }
    [data-testid="stExpander"] details, [data-testid="stExpander"] summary { background: transparent !important; }
    [data-testid="stExpander"] summary { padding: .35rem .7rem; }
    [data-testid="stExpander"] summary p, [data-testid="stExpander"] summary span, [data-testid="stExpander"] summary svg { color: __TXT__ !important; fill: __TXT__ !important; font-size: 13px !important; font-weight: 800 !important; }
    [data-testid="stExpander"] [data-testid="stExpanderDetails"] { padding: .2rem .6rem .5rem .6rem; }
    /* ---------- blue data tables ---------- */
    .bt-wrap { overflow-x: auto; border: 1px solid __ACC__; border-radius: 8px; background: #FFFFFF; }
    table.bt { border-collapse: collapse; width: 100%; font-size: 12px; color: #14202B; }
    table.bt thead tr { background: #1D6397; }
    table.bt th { background: #1D6397; color: #FFFFFF !important; font-weight: 700; padding: 5px 8px; text-align: right; white-space: nowrap; border-right: 1px solid #3E86B8; }
    table.bt th:first-child { text-align: left; }
    table.bt td { padding: 4px 8px; text-align: right; white-space: nowrap; color: #14202B; border-top: 1px solid #C9DCEE; border-right: 1px solid #DCE8F4; }
    table.bt td:first-child { text-align: left; font-weight: 600; }
    table.bt tbody tr:nth-child(odd) td { background: #EAF3FC; }
    table.bt tbody tr:nth-child(even) td { background: #FFFFFF; }
    table.bt tbody tr:hover td { background: #D3E6F8; }

    /* ---------- 3D title logo ---------- */
    .logo3d { display: flex; align-items: center; gap: 12px; }
    .t3d { display: block; font-family: "Arial Black", "Segoe UI Black", Impact, sans-serif; font-weight: 900; font-size: 30px; letter-spacing: 3px; line-height: 1; color: #2F86C0;
           text-shadow: 0 -1px 0 #9ED0F2, 1px 1px 0 #1D6397, 2px 2px 0 #1A5A8D, 3px 3px 0 #164F7E, 4px 4px 0 #12446D, 5px 5px 0 #0F3A5E, 6px 8px 8px rgba(0,0,0,.35); }
    .t3d-s { display: block; font-family: "Arial Black", "Segoe UI Black", Impact, sans-serif; font-weight: 900; font-size: 14px; letter-spacing: 6px; line-height: 1; margin-top: 7px; color: #5E6B78;
             text-shadow: 0 -1px 0 #FFFFFF, 1px 1px 0 #3F4B57, 2px 2px 0 #343F4A, 3px 3px 3px rgba(0,0,0,.3); }
    .sb-3d .t3d { font-size: 24px; color: #FFFFFF !important; text-shadow: 0 -1px 0 #D6ECFF, 1px 1px 0 #7FB6E6, 2px 2px 0 #2F86C0, 3px 3px 0 #1D6397, 4px 4px 0 #14497A, 5px 7px 7px rgba(0,0,0,.45); }
    .sb-3d .t3d-s { color: #E3F0FC !important; text-shadow: 1px 1px 0 #1D6397, 2px 2px 0 #14497A, 3px 3px 3px rgba(0,0,0,.4); font-size: 11px; letter-spacing: 5px; }

    /* ---------- banner header (teal -> blue gradient, 3D logo, white title) ---------- */
    [data-testid="stElementContainer"]:has(.hdr), .element-container:has(.hdr) { background: transparent !important; padding: 0 !important; box-shadow: none !important; backdrop-filter: none !important; }
    .hdr { display: flex; align-items: center; justify-content: flex-start; gap: 16px; padding: 10px 22px; margin: 0;
           background: linear-gradient(100deg, #08203B 0%, #0F4478 42%, #1A74BC 75%, #27A2D6 100%); border-bottom: none; border-radius: 0 0 20px 20px; box-shadow: 0 5px 12px rgba(0,0,0,.28); }
    .hdr-title3 { font-size: 28px; font-weight: 900; color: #FFD04A; line-height: 1.1; letter-spacing: .5px; text-shadow: 0 -1px 0 #FFF1B8, 1px 1px 0 #C98A00, 2px 2px 0 #A87000, 3px 3px 0 #7F5400, 4px 6px 5px rgba(0,0,0,.5); }
    .hdr-sub3 { font-size: 12.5px; font-weight: 600; color: #FFFFFF; margin-top: 4px; text-shadow: 0 1px 2px rgba(0,0,0,.35); }

    /* ---------- sidebar logo banner (matches the header colours) ---------- */
    .sb-ban { background: linear-gradient(100deg, #08203B 0%, #0F4478 50%, #1A74BC 100%); border: none !important; border-radius: 14px; padding: 10px 12px !important; box-shadow: 0 4px 10px rgba(0,0,0,.3); }
    .sb-t { font-size: 26px; font-weight: 900; letter-spacing: 2px; line-height: 1; color: #FFD04A !important; text-shadow: 0 -1px 0 #FFF1B8, 1px 1px 0 #C98A00, 2px 2px 0 #A87000, 3px 4px 4px rgba(0,0,0,.5); }
    .sb-s { font-size: 11px; font-weight: 800; letter-spacing: 3.5px; margin-top: 5px; color: #FFFFFF !important; text-shadow: 1px 2px 0 rgba(0,0,0,.4); }

    </style>
    """
    tokens = {"__W__": str(APP_WIDTH_VW)}
    tokens.update(THEMES.get(THEME, THEMES["sky blue"]))
    tokens.setdefault("__SBBRAND__", "#F2F4F6")
    tokens.setdefault("__SIDE__", tokens["__BG__"])      # colour of the page margins left / right of the content column
    for k, v in tokens.items():
        css = css.replace(k, v)
    st.markdown(css, unsafe_allow_html=True)


apply_layout_css()


# =====================================================
# UI HELPERS
# =====================================================

def logo_svg(uid, size=54):
    """3D water-drop logo (radial shading, highlight, rim and ground shadow)."""
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" style="flex:none;filter:drop-shadow(2px 3px 2px rgba(0,0,0,.35));">'
            f'<defs><radialGradient id="lg{uid}" cx=".34" cy=".3" r=".85"><stop offset="0" stop-color="#E6F6FF"/><stop offset=".35" stop-color="#5DB0EA"/>'
            f'<stop offset=".75" stop-color="#1D6397"/><stop offset="1" stop-color="#0A2E52"/></radialGradient>'
            f'<linearGradient id="lw{uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".75"/><stop offset="1" stop-color="#FFFFFF" stop-opacity="0"/></linearGradient></defs>'
            f'<ellipse cx="32" cy="60" rx="17" ry="3" fill="rgba(0,0,0,.28)"/>'
            f'<path d="M32 4 C32 4 11 27 11 41 a21 21 0 0 0 42 0 C53 27 32 4 32 4 Z" fill="url(#lg{uid})" stroke="#0A2E52" stroke-width="1.6"/>'
            f'<path d="M22 38 C22 31 27 24 30 18 C26 25 19 32 21 41 Z" fill="url(#lw{uid})"/>'
            f'<ellipse cx="24" cy="30" rx="3.2" ry="6.5" transform="rotate(28 24 30)" fill="#FFFFFF" opacity=".55"/>'
            f'<path d="M17 45 q7.5 -5 15 0 t15 0" fill="none" stroke="#BFE6FF" stroke-width="2" stroke-linecap="round" opacity=".85"/></svg>')


def pond_logo_svg(size=66):
    """3D RO logo: steel pressure vessel with clamp rings, feed port and membrane (spiral) end face, plus a permeate drop."""
    w = int(size * 100 / 72)
    return (f'<svg width="{w}" height="{size}" viewBox="0 0 100 72" xmlns="http://www.w3.org/2000/svg" style="flex:none;filter:drop-shadow(2px 4px 3px rgba(0,0,0,.45));">'
            '<defs>'
            '<linearGradient id="rvb" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#E4F1FF"/><stop offset=".16" stop-color="#9CC2E6"/><stop offset=".5" stop-color="#3F78AE"/>'
            '<stop offset=".84" stop-color="#1B4170"/><stop offset="1" stop-color="#0D2745"/></linearGradient>'
            '<linearGradient id="rvc" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".3" stop-color="#C9D6E3"/><stop offset=".7" stop-color="#6F8399"/><stop offset="1" stop-color="#3A4A5C"/></linearGradient>'
            '<linearGradient id="rvp" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#3A4A5C"/><stop offset=".35" stop-color="#E4EDF6"/><stop offset="1" stop-color="#4C5F74"/></linearGradient>'
            '<radialGradient id="rve" cx=".4" cy=".38" r=".85"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".55" stop-color="#BFD6EC"/><stop offset="1" stop-color="#6B93BC"/></radialGradient>'
            '<radialGradient id="rvd" cx=".35" cy=".3" r=".9"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".45" stop-color="#6FD0F7"/><stop offset="1" stop-color="#0F5C99"/></radialGradient>'
            '</defs>'
            '<ellipse cx="46" cy="66" rx="38" ry="4.5" fill="rgba(0,0,0,.38)"/>'
            # feed / concentrate ports on top
            '<rect x="38" y="11" width="11" height="14" fill="url(#rvp)"/><ellipse cx="43.5" cy="11" rx="5.5" ry="2.2" fill="#F4F9FF" stroke="#4C5F74" stroke-width=".8"/>'
            '<rect x="34" y="21" width="19" height="4" rx="1" fill="url(#rvc)"/>'
            # vessel body: rounded left end, cylinder, glossy end face on the right
            '<ellipse cx="14" cy="39" rx="7" ry="17" fill="url(#rvb)"/>'
            '<rect x="14" y="22" width="62" height="34" fill="url(#rvb)"/>'
            '<rect x="26" y="21" width="5" height="36" rx="1" fill="url(#rvc)"/><rect x="58" y="21" width="5" height="36" rx="1" fill="url(#rvc)"/>'
            '<rect x="16" y="25" width="58" height="3.5" rx="1.7" fill="#FFFFFF" opacity=".55"/>'
            '<ellipse cx="76" cy="39" rx="7" ry="17" fill="url(#rve)" stroke="#2D5C8C" stroke-width="1"/>'
            '<ellipse cx="76" cy="39" rx="5.6" ry="14.2" fill="none" stroke="#2F78B8" stroke-width="1.3"/>'
            '<ellipse cx="76" cy="39" rx="4" ry="10.4" fill="none" stroke="#3E8CCB" stroke-width="1.2"/>'
            '<ellipse cx="76" cy="39" rx="2.4" ry="6.2" fill="none" stroke="#2F78B8" stroke-width="1.1"/>'
            '<ellipse cx="76" cy="39" rx="1.1" ry="2.6" fill="#0D2745"/>'
            # permeate drop
            '<path d="M91 24 C91 24 84.5 32.5 84.5 37.5 a6.5 6.5 0 0 0 13 0 C97.5 32.5 91 24 91 24 Z" fill="url(#rvd)" stroke="#0B4A7E" stroke-width="1"/>'
            '<ellipse cx="88.6" cy="35" rx="1.5" ry="3.2" transform="rotate(20 88.6 35)" fill="#FFFFFF" opacity=".8"/></svg>')


_CARD_N = [0]


def md(html):
    st.markdown(f'<div class="mdw">{html}</div>', unsafe_allow_html=True)


@contextmanager
def card(title=None, icon=""):
    _CARD_N[0] += 1
    try:
        box = st.container(key=f"card_{_CARD_N[0]}")
    except TypeError:
        box = st.container()
    with box:
        if title:
            md(f'<div class="card-title">{icon} {hesc(title)}</div>')
        yield


def sub(text):
    md(f'<div class="sub">{hesc(text)}</div>')


def page_title(text):
    md(f'<div class="page-h">{hesc(text)}</div>')


def tiles(items):
    html = ['<div class="tiles">']
    for it in items:
        cls = f" {it[2]}" if len(it) > 2 else ""
        html.append(f'<div class="tile{cls}"><div class="t-l">{hesc(str(it[0]))}</div><div class="t-v">{hesc(str(it[1]))}</div></div>')
    html.append("</div>")
    md("".join(html))


def show_df(df, **kw):
    """Blue HTML table (replaces the black st.dataframe grid so every table in the app follows the blue theme)."""
    hide_index = bool(kw.get("hide_index", False))
    try:
        html = df.to_html(index=not hide_index, border=0, classes="bt", escape=True, na_rep="-")
    except Exception:
        st.dataframe(df, **kw)
        return
    html = re.sub(r">\s+<", "><", html.replace("\n", ""))          # one line, so markdown never treats it as a code block
    st.markdown(f'<div class="bt-wrap">{html}</div>', unsafe_allow_html=True)


def checklist(checks):
    icons = {"ok": "✅", "warn": "⚠️", "bad": "❌", "info": "ℹ️"}
    order = {"bad": 0, "warn": 1, "info": 2, "ok": 3}
    md("".join(f'<div class="chk {c["level"]}">{icons[c["level"]]} {hesc(c["text"])}</div>'
               for c in sorted(checks, key=lambda c: order[c["level"]])))


def status_banner(checks, title="Design check"):
    lvl = overall(checks)
    bad = [c for c in checks if c["level"] == "bad"]
    if lvl == "bad":
        st.error(f"❌ {title}: {len(bad)} red caution(s) - {bad[0]['text']}")
    elif lvl == "warn":
        st.warning(f"⚠️ {title}: acceptable, with warnings - see the list below.")
    else:
        st.success(f"✅ {title}: membrane selection, flux and flows are acceptable.")
    sig = (lvl, len(bad), bad[0]["text"] if bad else "")
    if ss.get("_chk_sig") != sig:
        ss["_chk_sig"] = sig
        try:
            st.toast({"bad": "❌ RO design has red cautions", "warn": "⚠️ RO design passed with warnings", "ok": "✅ RO design is OK"}[lvl])
        except Exception:
            pass


# =====================================================
# PROJECT FILES + AUTO-SAVE ENGINE
# =====================================================
if "_saved" not in ss:
    ss["_saved"] = {}
SAVED = ss["_saved"]


def _is_saved_key(k):
    return isinstance(k, str) and not k.startswith(NO_SAVE_PREFIX)


def _safe_name(name):
    s = re.sub(r"[^\w\- ]+", "", str(name)).strip().replace(" ", "_")
    return s or "Project"


def _default_project_name():
    return "RO_" + datetime.now().strftime("%Y%m%d_%H%M")


def collect_project():
    data = {k: v for k, v in SAVED.items() if _is_saved_key(k)}
    for k, v in ss.items():
        if _is_saved_key(k):
            data[k] = v
    clean = {}
    for k, v in data.items():
        try:
            json.dumps(v)
            clean[k] = v
        except (TypeError, ValueError):
            pass
    return clean


def project_json():
    body = collect_project()
    body["_meta"] = {"app": APP_TITLE, "version": 1, "saved_at": datetime.now().isoformat(timespec="seconds")}
    return json.dumps(body, indent=2, default=str)


def load_project_data(data, clear=True):
    if clear:
        for k in list(ss.keys()):
            if _is_saved_key(k):
                del ss[k]
        for k in [k for k in SAVED if _is_saved_key(k)]:
            del SAVED[k]
    for k, v in data.items():
        if _is_saved_key(k):
            ss[k] = v
            SAVED[k] = v


def project_path(name=None):
    n = _safe_name(name or ss.get("project_name") or _default_project_name())
    return PROJECT_DIR / n / f"{n}{PROJECT_EXT}"


def _write_last(rel):
    try:
        PROJECT_DIR.mkdir(parents=True, exist_ok=True)
        (PROJECT_DIR / ".last_project").write_text(rel, encoding="utf-8")
    except OSError:
        pass


def save_to_disk():
    try:
        path = project_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(project_json(), encoding="utf-8")
        _write_last(str(path.relative_to(PROJECT_DIR)).replace("\\", "/"))
        ss["_last_path"] = str(path)
        ss["_last_saved_at"] = datetime.now().strftime("%H:%M:%S")
        ss["_disk_error"] = ""
        return path
    except OSError as e:
        ss["_disk_error"] = str(e)
        return None


@st.cache_data(show_spinner=False)
def _project_meta(path_str, mtime):
    try:
        d = json.loads(Path(path_str).read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {"name": d.get("project_name", ""), "client": d.get("pi_client", ""), "membrane": d.get("model1", ""),
            "flow": d.get("product_flow"), "passes": d.get("passes", 1), "water": d.get("water_type", "")}


def list_projects():
    out = []
    try:
        for p in PROJECT_DIR.glob(f"*/*{PROJECT_EXT}"):
            mt = p.stat().st_mtime
            meta = _project_meta(str(p), mt)
            out.append({"rel": str(p.relative_to(PROJECT_DIR)).replace("\\", "/"), "mtime": mt, "name": meta.get("name") or p.stem,
                        **{k: meta.get(k) for k in ("client", "membrane", "flow", "passes", "water")}})
    except OSError:
        return []
    return sorted(out, key=lambda x: x["mtime"], reverse=True)


def _ago(ts):
    s = max(0, datetime.now().timestamp() - ts)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    if s < 2592000:
        return f"{int(s // 86400)} days ago"
    return f"{int(s // 2592000)} months ago"


def _cb_new():
    load_project_data({}, clear=True)
    ss["project_name"] = SAVED["project_name"] = _default_project_name()
    ss["nav_main"] = MAIN_TABS[0]
    ss["_flash"] = ("success", "New project created - it gets its own folder automatically.")


def _cb_open_path(rel):
    try:
        load_project_data(json.loads((PROJECT_DIR / rel).read_text(encoding="utf-8")))
        if not ss.get("project_name"):
            ss["project_name"] = SAVED["project_name"] = Path(rel).stem
        _write_last(rel)
        ss["nav_main"] = MAIN_TABS[1]
        ss["_flash"] = ("success", f"Opened project: {rel}")
    except Exception as e:
        ss["_flash"] = ("error", f"Could not open project: {e}")


def _cb_upload():
    f = ss.get("ui_upload")
    if f is None:
        return
    try:
        load_project_data(json.loads(f.getvalue().decode("utf-8")))
        if not ss.get("project_name"):
            ss["project_name"] = SAVED["project_name"] = Path(f.name).stem
        ss["nav_main"] = MAIN_TABS[1]
        ss["_flash"] = ("success", f"Loaded project file: {f.name}")
    except Exception as e:
        ss["_flash"] = ("error", f"Invalid project file: {e}")


def _cb_example():
    for k, v in IMS_EXAMPLE.items():
        ss[k] = v
        SAVED[k] = v
    ss["_flash"] = ("success", "IMSDesign example loaded: NTPC11, ESPA2 MAX, two-pass, 209.95 gpm.")


def _cb_set(key, value):
    ss[key] = value
    SAVED[key] = value


if "_booted" not in ss:
    ss["_booted"] = True
    if AUTOLOAD_LAST:
        try:
            rel = (PROJECT_DIR / ".last_project").read_text(encoding="utf-8").strip()
            load_project_data(json.loads((PROJECT_DIR / rel).read_text(encoding="utf-8")), clear=False)
        except Exception:
            pass
for _k, _v in SAVED.items():
    if _k not in ss:
        ss[_k] = _v


# ---- widget helpers: values live in plain data keys; widgets use "w_<key>" and sync through on_change ----
def _sync(key, wkey):
    ss[key] = ss[wkey]
    SAVED[key] = ss[wkey]


def _stored(key, default):
    return ss[key] if key in ss else SAVED.get(key, default)


def _prepare(key, cur):
    wkey = "w_" + key
    ss[key] = cur
    SAVED[key] = cur
    ss[wkey] = cur
    return wkey


def w_number(label, key, default=0.0, **kw):
    cur = _stored(key, default)
    is_int = isinstance(default, int) and not isinstance(default, bool)
    try:
        cur = int(cur) if is_int else float(cur)
    except (TypeError, ValueError):
        cur = default
    if kw.get("min_value") is not None:
        cur = max(cur, type(cur)(kw["min_value"]))
    if kw.get("max_value") is not None:
        cur = min(cur, type(cur)(kw["max_value"]))
    wkey = _prepare(key, cur)
    return st.number_input(label, key=wkey, on_change=_sync, args=(key, wkey), **kw)


def _w(fn, label, key, default, *pos, **kw):
    wkey = _prepare(key, _stored(key, default))
    return fn(label, *pos, key=wkey, on_change=_sync, args=(key, wkey), **kw)


def _choice(fn, label, options, key, default, **kw):
    options = list(options) or ["-"]
    if default is None or default not in options:
        default = options[0]
    cur = _stored(key, default)
    if cur not in options:
        cur = default
    wkey = _prepare(key, cur)
    return fn(label, options, key=wkey, on_change=_sync, args=(key, wkey), **kw)


def w_select(label, options, key, default=None, **kw):
    return _choice(st.selectbox, label, options, key, default, **kw)


def w_radio(label, options, key, default=None, **kw):
    return _choice(st.radio, label, options, key, default, **kw)


def w_check(label, key, default=False, **kw):
    return _w(st.checkbox, label, key, default, **kw)


def w_text(label, key, default="", **kw):
    return _w(st.text_input, label, key, default, **kw)


def w_area(label, key, default="", **kw):
    return _w(st.text_area, label, key, default, **kw)


def w_unit_number(label, canon, default_canon, unit_key, units, **kw):
    unit = ss.get(unit_key) or next(iter(units))
    to_d, from_d = units.get(unit, next(iter(units.values())))
    cur = float(_stored(canon, default_canon))
    ss[canon] = SAVED[canon] = cur
    wkey = "w_" + canon
    ss[wkey] = float(round(to_d(cur), 6))

    def _cb():
        v = float(from_d(ss[wkey]))
        ss[canon] = SAVED[canon] = v

    return st.number_input(label, key=wkey, on_change=_cb, **kw)


FLOW_UNITS = {"m³/h": (lambda q: q, lambda v: v), "gpm": (lambda q: q * GPM, lambda v: v / GPM)}

for _k, _v in {"project_name": _default_project_name(), "ph": 7.0, "temp_c": 25.0, "water_type": "Municipal Water", "flow_unit": "m³/h",
               "pressure_unit": "psi", "passes": 1, "product_flow": 37.5, "p1_rec": 75.0, "p2_rec": 85.0, "recycle": True,
               "age1": 3.0, "decl1": 7.0, "sp1": 7.0, "age2": 3.0, "decl2": 3.0, "sp2": 5.0, "vendor1": "DuPont", "series1": "FilmTec BW",
               "model1": "BW30-400", "same2": True, "p1_stages": 3, "p2_stages": 2, "perm_pressure": 0.0, "target_tds": 10.0,
               "calc_co2": True, "p1_chem": "None", "p2_chem": "NaOH", "p2_ph": 8.2, "as_product": "Vitec 3000",
               "as_mode": "Recommended", "free_cl": 0.0, "smbs_mode": "Manual dose", "smbs_dose_manual": 3.0}.items():
    ss.setdefault(_k, _v)

# =====================================================
# NAVIGATION
# =====================================================
hdr_ph = st.empty()
if ss.get("nav_main") not in MAIN_TABS:
    ss["nav_main"] = MAIN_TABS[0]


def _cb_nav(key, value):
    ss[key] = value


with st.sidebar:
    md(f'<div class="sb-brand sb-ban"><div class="logo3d">{pond_logo_svg(56)}<div><div class="sb-t">HSKH</div><div class="sb-s">RO CALCULATOR</div></div></div></div>')
    side_status = st.empty()
    md('<div class="sb-h">Design steps</div>')
    try:
        _nav_box = st.container(key="sidenav")
    except TypeError:
        _nav_box = st.container()
    with _nav_box:
        for _i, _label in enumerate(MAIN_TABS):
            st.button(_label, key=f"ui_nav_{_i}", on_click=_cb_nav, args=("nav_main", _label),
                      type="primary" if ss["nav_main"] == _label else "secondary")
main = ss["nav_main"].split(" ", 1)[1]

flash = ss.pop("_flash", None)
if flash:
    getattr(st, flash[0])(flash[1])


def flow_view(m3h):
    return (m3h * GPM, "gpm") if ss.get("flow_unit") == "gpm" else (m3h, "m³/h")


def pressure_view(psi):
    return (psi / PSI, "bar") if ss.get("pressure_unit") == "bar" else (psi, "psi")


# =====================================================
# VIEW: PROJECTS
# =====================================================
def view_projects():
    page_title("📁 Projects")
    d = design_calc()
    with card("Design Snapshot", "🎯"):
        if d:
            fv, fu = flow_view(d["q"])
            tiles([("Water type", ss.get("water_type", "")), ("Product flow", f"{fv:.2f} {fu}"), ("Passes", d["passes"]),
                   ("Membrane", f"{d['m1']['vendor']} {d['m1']['model']}"), ("Overall recovery", f"{d['overall_rec']:.1f} %"),
                   ("Flux by pass", " / ".join(f"{e['calc']['flux']:.1f}" for e in d["pl"]) + " gfd"),
                   ("Specific energy", f"{d['spec_kwh_kgal']:.2f} kWh/kgal"), ("Product TDS", f"{d['tds_product']:.1f} mg/L")])
        else:
            st.info("Enter the feed water and the RO design to see the snapshot.")

    with card("Project Information", "📋"):
        c = st.columns(3)
        with c[0]:
            w_text("Project name", "project_name")
            w_text("Client", "pi_client")
        with c[1]:
            w_text("Location", "pi_location")
            w_text("Prepared by", "pi_engineer")
        with c[2]:
            w_text("Project number", "pi_number")
            w_text("Revision", "pi_revision", "0")
        w_area("Comments", "pi_comments", height=70)

    with card("Project File", "💾"):
        c = st.columns([1, 1, 1.2, 1.4])
        with c[0]:
            st.button("🆕 New Project", key="ui_new", on_click=_cb_new)
        with c[1]:
            if st.button("💾 Save now", key="ui_save"):
                ss["_save_clicked"] = True
        with c[2]:
            w_check("Auto-save to folder", "autosave_disk", True)
        with c[3]:
            st.download_button("⬇ Download project", data=project_json(),
                               file_name=f"{_safe_name(ss.get('project_name', 'Project'))}{PROJECT_EXT}", mime="application/json", key="ui_dl_proj")
        st.file_uploader(f"Upload a project file ({PROJECT_EXT})", type=[PROJECT_EXT.strip("."), "json"], key="ui_upload", on_change=_cb_upload)
        st.caption(f"Every project is stored in its own folder under: {PROJECT_DIR}")

    with card("All Projects", "🗂"):
        q = st.text_input("Search projects", key="ui_search", placeholder="Type part of a project, client or membrane name…")
        items = list_projects()
        if q:
            ql = q.lower()
            items = [p for p in items if ql in f"{p['name']} {p['client']} {p['membrane']} {p['water']}".lower()]
        if not items:
            st.info("No saved projects yet. Your current project is saved automatically.")
        else:
            h = st.columns([2.6, 1.6, 2.0, 1.4, 0.9, 1.3, 1])
            for col, text in zip(h, ["Project", "Client", "Membrane · water", "Product flow", "Passes", "Edited", ""]):
                col.markdown(f'<span class="lhead">{text}</span>', unsafe_allow_html=True)
            current = str(ss.get("_last_path", "")).replace("\\", "/")
            for p in items:
                r = st.columns([2.6, 1.6, 2.0, 1.4, 0.9, 1.3, 1])
                r[0].markdown(f"**{hesc(p['name'] or '')}**{' 🟢' if current.endswith(p['rel']) else ''}", unsafe_allow_html=True)
                r[1].markdown(hesc(str(p["client"] or "-")))
                r[2].markdown(hesc(f"{p['membrane'] or '-'} · {p['water'] or '-'}"))
                r[3].markdown(f"{fmt(p['flow'] or 0, 1)} m³/h")
                r[4].markdown(str(p["passes"] or 1))
                r[5].markdown(_ago(p["mtime"]))
                r[6].button("Open", key=f"ui_open_{p['rel']}", on_click=_cb_open_path, args=(p["rel"],))


# =====================================================
# VIEW: FEED WATER
# =====================================================
def ion_block(title, table, fa):
    eq = {r["key"]: r["caco3"] for r in fa["rows"]}
    with card(title):
        h = st.columns([0.7, 1.7, 1.3])
        h[1].markdown('<span class="lhead">mg/L</span>', unsafe_allow_html=True)
        h[2].markdown('<span class="lhead">as CaCO₃</span>', unsafe_allow_html=True)
        for key, label, mw, z, lam in table:
            a, b, c = st.columns([0.7, 1.7, 1.3])
            a.markdown(f"**{label}**")
            with b:
                w_number(f"{label} (mg/L)", key, 0.0, label_visibility="collapsed", min_value=0.0, format="%.4g")
            c.markdown(f'<span class="eq">{eq.get(key, 0.0):.2f}</span>', unsafe_allow_html=True)


def view_feed():
    page_title("💧 Feed Water Analysis")
    with card("Import Water Analysis (IMS Excel)", "📂"):
        c = st.columns([3, 1, 1])
        up = c[0].file_uploader("IMS Excel file", type=["xlsx"], key="ui_ims_upload", label_visibility="collapsed")
        if c[1].button("Load file", key="ui_ims_load"):
            if up is None:
                st.warning("Please select the IMS Excel file")
            else:
                try:
                    df = pd.read_excel(up, header=1, engine="openpyxl").dropna(how="all")
                    water = dict(zip(df["Species"].astype(str).str.strip(), df["Raw water"]))
                    mapping = {"Calcium": "ca", "Magnesium": "mg", "Sodium": "na", "Potassium": "k", "Ammonium": "nh4", "Strontium": "sr",
                               "Barium": "ba", "Fluoride": "f", "Chloride": "cl", "Sulfate": "so4", "Nitrate": "no3", "Carbonate": "co3",
                               "Bicarbonate": "hco3", "Bromide": "br", "Boron": "boron", "Silica": "sio2", "pH": "ph", "Temperature": "temp_c"}
                    for species, key in mapping.items():
                        v = water.get(species, None)
                        if v is None or pd.isna(v):
                            if key in ("ph", "temp_c"):
                                continue
                            v = 0.0
                        ss[key] = SAVED[key] = float(v)
                    st.success("✅ IMS water analysis loaded")
                except Exception as e:
                    st.error(f"Could not read the file: {e}")
        c[2].button("Load IMSDesign example", key="ui_example", on_click=_cb_example)

    with card("Feed Parameters", "⚙️"):
        c = st.columns([1.3, 1.3, 1, 1, 1])
        with c[0]:
            w_select("Water type", WATER_TYPES, "water_type", "Municipal Water")
        with c[1]:
            md(f'<div style="height:.4rem"></div><div class="tile"><div class="t-l">Recommended feed requirement</div><div class="t-v">{hesc(SDI_REQ[ss["water_type"]])}</div></div>')
        with c[2]:
            w_number("SDI15", "sdi", 0.0, min_value=0.0)
        with c[3]:
            w_number("pH", "ph", 7.0, min_value=0.0, max_value=14.0, format="%.2f")
        with c[4]:
            w_number("Temperature (°C)", "temp_c", 25.0, min_value=0.0, max_value=60.0, format="%.1f")
        c = st.columns([1.2, 1, 1])
        with c[0]:
            w_check("Calculate CO₂ from pH and HCO₃", "calc_co2", True)
        with c[1]:
            if not ss.get("calc_co2", True):
                w_number("CO₂ (mg/L)", "co2", 0.0, min_value=0.0)

    fa = feed_analysis()
    cols = st.columns(3)
    with cols[0]:
        ion_block("Cations", CATIONS, fa)
    with cols[1]:
        ion_block("Anions", ANIONS, fa)
    with cols[2]:
        with card("Neutral species"):
            w_number("Silica (SiO₂) mg/L", "sio2", 0.0, min_value=0.0, format="%.4g")
            w_number("Boron (B) mg/L", "boron", 0.0, min_value=0.0, format="%.4g")
            st.markdown("**CO₂ (mg/L)**")
            st.markdown(f"**{fa['c']['co2']:.2f}** {'(calculated)' if ss.get('calc_co2', True) else '(entered)'}")

    fa = feed_analysis()
    with card("Charge Balance & Water Summary", "🧮"):
        cls = "good" if abs(fa["cbe"]) <= 5 else ("warn" if abs(fa["cbe"]) <= 10 else "bad")
        tiles([("Cations", f"{fa['cat']:.3f} meq/L"), ("Anions", f"{fa['an']:.3f} meq/L"),
               ("Charge balance", f"{fa['cbe']:+.2f} %", cls), ("TDS", f"{fa['tds']:.1f} mg/L"),
               ("Hardness", f"{fa['hardness']:.1f} mg/L CaCO₃"), ("Alkalinity", f"{fa['alk']:.1f} mg/L CaCO₃"),
               ("Conductivity @ 25 °C", f"{fa['cond']:.0f} µS/cm"), ("Osmotic pressure", f"{fa['osm_bar']:.2f} bar · {fa['osm_bar'] * PSI:.1f} psi")])
        if abs(fa["cbe"]) > 10:
            st.warning("Charge balance failed - check the analysis. You can balance it with Na⁺ (excess anions) or Cl⁻ (excess cations).")
            diff = fa["cat"] - fa["an"]
            if diff > 0:
                st.button(f"Add Cl⁻ {diff * 35.453:.2f} mg/L", key="ui_bal", on_click=_cb_set, args=("cl", round(_f("cl") + diff * 35.453, 3)))
            else:
                st.button(f"Add Na⁺ {-diff * 22.99:.2f} mg/L", key="ui_bal", on_click=_cb_set, args=("na", round(_f("na") - diff * 22.99, 3)))

    with card("Saturations (raw water)", "🧪"):
        s = fa["sat"]
        tiles([("LSI", f"{fa['lsi']:+.2f}", "good" if fa["lsi"] <= 0 else "warn"), ("Saturation pH (pHs)", f"{fa['phs']:.2f}"),
               ("CaSO₄", f"{s['CaSO4']:.1f} %", "bad" if s["CaSO4"] > 100 else "good"), ("BaSO₄", f"{s['BaSO4']:.1f} %", "bad" if s["BaSO4"] > 100 else "good"),
               ("SrSO₄", f"{s['SrSO4']:.1f} %", "bad" if s["SrSO4"] > 100 else "good"), ("CaF₂", f"{s['CaF2']:.2f} %", "bad" if s["CaF2"] > 100 else "good"),
               ("SiO₂", f"{s['SiO2']:.1f} %", "bad" if s["SiO2"] > 100 else "good")])
        st.caption("Indicative saturations from ideal solubility products (Davies activity). The concentrate saturations are on the RO Design and Chemicals pages.")


# =====================================================
# VIEW: RO DESIGN
# =====================================================
def mem_select(n):
    lib = load_library()
    mems = lib["membranes"]
    vendors = sorted({m["vendor"] for m in mems} | set(lib["vendors"]))
    v = w_select("Vendor", vendors, f"vendor{n}", "DuPont")
    vm = [m for m in mems if m["vendor"] == v]
    s = w_select("Series", sorted({m["series"] for m in vm}), f"series{n}")
    w_select("Membrane model", [m["model"] for m in vm if m["series"] == s], f"model{n}")
    return membrane_lookup(ss.get(f"vendor{n}"), ss.get(f"model{n}"))


def stage_inputs(n, nstages):
    cols = st.columns(3)
    for i in range(1, 4):
        with cols[i - 1]:
            if i <= nstages:
                dv, de = DEF_STAGE[n][i]
                w_number(f"Stage {i} - vessels", f"p{n}_s{i}_v", dv, min_value=1)
                w_number(f"Stage {i} - membranes/vessel", f"p{n}_s{i}_e", de, min_value=1, max_value=8)


def flow_svg(d):
    """Process flow diagram (3D-style symbols, large text, scales to the page width - no scrolling):
    UF -> service water tank -> supply pump -> cartridge filter -> chemical dosing -> RO feed pump -> pass 1..N -> final RO product tank -> users,
    with permeate / concentrate destinations (drain, CIP skid, product tank, recycle). Returns (html, iframe height)."""
    fu = ss.get("flow_unit", "m³/h")
    k = GPM if fu == "gpm" else 1.0
    pu = ss.get("pressure_unit", "psi")
    pk = 1 / PSI if pu == "bar" else 1.0
    pl = d["pl"]
    npass = len(pl)
    cp = chemical_program(d)
    crow = {r["name"]: r for r in cp["rows"]}
    MY, INK = 300, "#0F2233"
    pipes, eq = [], []
    PIPE = {"feed": ("#1F4FD8", 3.6), "perm": ("#14935F", 3.6), "conc": ("#B04A12", 3.6), "chem": ("#7B3FE4", 2.8)}   # flat lines like a block-flow diagram
    CHEMCOL = {"NaOCl": "#B8860B", "SMBS": "#7B3FE4", "Antiscalant": "#0E7FA8"}

    def cyl(i, dark, light, mid):
        return (f'<linearGradient id="{i}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{dark}"/><stop offset=".28" stop-color="{light}"/>'
                f'<stop offset=".6" stop-color="{mid}"/><stop offset="1" stop-color="{dark}"/></linearGradient>')

    def lin(i, c1, c2, c3=None, vertical=True):
        a = 'x1="0" y1="0" x2="0" y2="1"' if vertical else 'x1="0" y1="0" x2="1" y2="1"'
        mid = f'<stop offset=".5" stop-color="{c3}"/>' if c3 else ""
        return f'<linearGradient id="{i}" {a}><stop offset="0" stop-color="{c1}"/>{mid}<stop offset="1" stop-color="{c2}"/></linearGradient>'

    defs = ("<defs>"
            + cyl("cBlue", "#1F5FA6", "#E1F0FD", "#7DB6EA") + cyl("cGreen", "#1B8F5A", "#E3F8EB", "#7FD1A3") + cyl("cPurple", "#5E2A86", "#F3E9FC", "#B995DE")
            + cyl("cGrey", "#59646F", "#F4F6F8", "#AEB8C2") + cyl("cMotor", "#3F4852", "#D3DAE1", "#7A8794")
            + lin("tBlue", "#F4FAFF", "#8FC2EE", vertical=False) + lin("tGreen", "#F2FCF6", "#7FD1A3", vertical=False)
            + lin("tPurple", "#FAF4FF", "#B995DE", vertical=False) + lin("tGrey", "#FFFFFF", "#AEB8C2", vertical=False)
            + lin("vOrange", "#FFE3BE", "#B5651D", "#F4A850") + lin("vBox", "#FFFFFF", "#D5E6F6") + lin("vTag", "#FFFFFF", "#D3DCE4")
            + lin("vUF", "#F2FBFF", "#6DB7D2", "#A9DCEC")
            + '<linearGradient id="vBg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#F6F9FC"/><stop offset=".25" stop-color="#C9D7E5"/><stop offset=".5" stop-color="#EEF3F8"/>'
              '<stop offset=".75" stop-color="#B9CADB"/><stop offset="1" stop-color="#E4ECF4"/></linearGradient>'
            + '<radialGradient id="sph" cx=".35" cy=".3" r=".85"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".5" stop-color="#BBD8F2"/><stop offset="1" stop-color="#4E86BE"/></radialGradient>'
            + '<radialGradient id="sphP" cx=".35" cy=".3" r=".85"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".5" stop-color="#DCC6F2"/><stop offset="1" stop-color="#7B4BA8"/></radialGradient>'
            + '<radialGradient id="sphW" cx=".35" cy=".3" r=".85"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#C5CFD9"/></radialGradient>'
            + '<filter id="sh" x="-25%" y="-25%" width="150%" height="150%"><feDropShadow dx="2" dy="3" stdDeviation="2.2" flood-color="#0B2540" flood-opacity=".32"/></filter>'
            + "</defs>")

    def txt(x, y, s, size=13, anchor="middle", weight=400, fill=INK):
        return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" fill="{fill}">{hesc(str(s))}</text>'

    def pipe(x1, y1, x2, y2, kind="feed", w=None, dash=False, color=None):
        col, w0 = PIPE[kind]
        da = ' stroke-dasharray="8 5"' if dash else ""
        pipes.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color or col}" stroke-width="{w or w0}" stroke-linejoin="round"{da}/>')

    def arrowhead(x, y, dirn, kind, color=None):
        col = color or PIPE[kind][0]
        pts = {"r": f"{x},{y} {x - 13},{y - 6.5} {x - 13},{y + 6.5}", "d": f"{x},{y} {x - 6.5},{y - 13} {x + 6.5},{y - 13}",
               "u": f"{x},{y} {x - 6.5},{y + 13} {x + 6.5},{y + 13}"}[dirn]
        eq.append(f'<polygon points="{pts}" fill="{col}"/>')

    def tank(x, y, w, h, cy_id, top_id, stroke):
        ry = 10
        eq.append(f'<g filter="url(#sh)"><ellipse cx="{x + w / 2}" cy="{y + h - ry}" rx="{w / 2}" ry="{ry}" fill="url(#{cy_id})" stroke="{stroke}" stroke-width="1.8"/>'
                  f'<rect x="{x}" y="{y + ry}" width="{w}" height="{h - 2 * ry}" fill="url(#{cy_id})"/>'
                  f'<line x1="{x}" y1="{y + ry}" x2="{x}" y2="{y + h - ry}" stroke="{stroke}" stroke-width="1.8"/>'
                  f'<line x1="{x + w}" y1="{y + ry}" x2="{x + w}" y2="{y + h - ry}" stroke="{stroke}" stroke-width="1.8"/>'
                  f'<ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" fill="url(#{top_id})" stroke="{stroke}" stroke-width="1.8"/></g>')

    def pump(cx, cy, r=14, motor=True, sph="sph"):
        eq.append('<g filter="url(#sh)">')
        if motor:
            eq.append(f'<rect x="{cx - r * 0.7:.1f}" y="{cy - r - 15}" width="{r * 1.4:.1f}" height="17" rx="3" fill="url(#cMotor)" stroke="{INK}" stroke-width="1.4"/>'
                      f'<line x1="{cx - r * 0.35:.1f}" y1="{cy - r - 12}" x2="{cx - r * 0.35:.1f}" y2="{cy - r - 1}" stroke="#EEF2F5" stroke-width="1.2"/>')
        eq.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#{sph})" stroke="{INK}" stroke-width="1.8"/>'
                  f'<polygon points="{cx - r * 0.38:.1f},{cy - r * 0.5:.1f} {cx - r * 0.38:.1f},{cy + r * 0.5:.1f} {cx + r * 0.55:.1f},{cy}" fill="{INK}"/></g>')

    def gauge(cx, label):
        eq.append(f'<line x1="{cx}" y1="{MY - 4}" x2="{cx}" y2="{MY - 22}" stroke="{INK}" stroke-width="2.2"/>'
                  f'<circle cx="{cx}" cy="{MY - 31}" r="9.5" fill="url(#sphW)" stroke="{INK}" stroke-width="1.8" filter="url(#sh)"/>'
                  f'<line x1="{cx}" y1="{MY - 31}" x2="{cx + 5}" y2="{MY - 36}" stroke="#C62828" stroke-width="1.8"/>')
        if label:
            eq.append(txt(cx, MY - 48, label, 15, weight=700))

    def chem_tank(x, name, row, alt="", formula="", below=False):
        dose = row["dose"] if row else 0.0
        active = dose > 0
        if below:                                   # tank under the line, dosing pump between tank and line, arrow pointing up
            ty, py = MY + 126, MY + 98
            pipe(x, MY + 6, x, ty + 4, "chem", color=CHEMCOL.get(name, "#C2571A"))
            arrowhead(x, MY + 3, "u", "chem", CHEMCOL.get(name, "#C2571A"))
        else:                                       # tank above the line, arrow pointing down
            ty, py = 8, 128
            pipe(x, ty + 108, x, MY - 6, "chem", color=CHEMCOL.get(name, "#C2571A"))
            arrowhead(x, MY - 3, "d", "chem", CHEMCOL.get(name, "#C2571A"))
        eq.append(f'<g opacity="{1 if active else 0.55}">')
        tank(x - 50, ty, 100, 108, "cPurple", "tPurple", "#5E2A86")
        lines = [(name, 14, 800)] + ([(formula, 13, 700)] if formula else [])
        if active:
            lines += [(f"{dose:.2f} mg/L", 13, 600), (f"{row['l_h']:.2f} L/h", 13, 600), (f"{row['l_day']:.0f} L/day", 13, 600)]
        else:
            lines.append(("not dosed", 13, 600))
        y1, step = ty + (26 if formula else 32), (16 if formula else 17)
        for li, (t_, sz_, w_) in enumerate(lines):
            eq.append(txt(x, y1 + li * step, t_, sz_, weight=w_, fill="#2E1247" if li == 0 else "#1F1030"))
        eq.append(f'<circle cx="{x}" cy="{py}" r="12" fill="url(#sphP)" stroke="#4C2070" stroke-width="1.8" filter="url(#sh)"/>'
                  f'<polygon points="{x - 4.5},{py - 7} {x - 4.5},{py + 7} {x + 7.5},{py}" fill="#2E1247"/></g>')

    # ---------------- geometry ----------------
    BW, GAP, BX1 = 210, 165, 856
    PITCH = BW + GAP
    bxs = [BX1 + PITCH * i for i in range(npass)]
    post = [r for r in cp["rows"] if "post-treatment" in r["name"] and r["dose"] > 0]
    E = bxs[-1] + BW
    xt = E + (96 * len(post) + 125 if post else 150)
    TAGW = 235
    tagx = E + 100
    chem1 = d["adj1"]["chem"]
    row_ph = crow.get(f"{chem1} (pass 1 pH)") if chem1 not in ("None", None, "") else None
    hmax = max(42 + len(e["calc"]["rows"]) * 48 + 56 for e in pl)

    # ---------------- upstream ----------------
    pipe(72, MY, 88, MY, "feed")
    pipe(200, MY, 220, MY, "feed")
    pipe(248, MY, 284, MY, "feed")
    pipe(324, MY, 738, MY, "feed")
    for _ax in (88, 220, 284, 738):
        arrowhead(_ax, MY, "r", "feed")
    pipe(774, MY, bxs[0], MY, "feed")
    arrowhead(bxs[0], MY, "r", "feed")
    ux, uw, uy, uh, ud = 8, 56, MY - 36, 72, 10
    eq.append(f'<g filter="url(#sh)"><polygon points="{ux},{uy} {ux + ud},{uy - ud} {ux + uw + ud},{uy - ud} {ux + uw},{uy}" fill="#D3EEF8" stroke="#0E7FA8" stroke-width="1.6"/>'
              f'<polygon points="{ux + uw},{uy} {ux + uw + ud},{uy - ud} {ux + uw + ud},{uy + uh - ud} {ux + uw},{uy + uh}" fill="#4F9DB8" stroke="#0E7FA8" stroke-width="1.6"/>'
              f'<rect x="{ux}" y="{uy}" width="{uw}" height="{uh}" fill="url(#vUF)" stroke="#0E7FA8" stroke-width="1.8"/></g>')
    eq.append(txt(ux + uw / 2, MY - 1, "UF", 19, weight=800) + txt(ux + uw / 2, MY + 17, "system", 14, weight=600)
              + txt(ux + uw / 2, MY + 56, "UF-101", 14, weight=700, fill="#0A2A4A") + txt(ux + uw / 2, MY + 71, f"{d['raw'] * k:.1f} {fu}", 14, weight=600, fill="#1F3F5C"))
    tank(88, MY - 76, 112, 152, "cBlue", "tBlue", "#1F5FA6")
    eq.append(txt(144, MY - 26, "SERVICE", 15, weight=800, fill="#0A2A4A") + txt(144, MY - 10, "WATER TANK", 15, weight=800, fill="#0A2A4A")
              + txt(144, MY + 9, "(UF filtrate)", 14, fill="#0A2A4A") + txt(144, MY + 27, f"{d['raw'] * k:.1f} {fu}", 15, weight=800, fill="#0A2A4A")
              + txt(144, MY + 44, f"Vol ~ {d['raw'] * 0.25:.1f} m³", 14, fill="#0A2A4A") + txt(144, MY - 52, "T-101", 14, weight=700, fill="#0A2A4A"))
    pump(234, MY)
    eq.append(txt(234, MY + 38, "Supply pump", 15, weight=700) + txt(234, MY + 53, "P-101", 14, weight=700, fill="#1F3F5C")
              + txt(234, MY + 67, f"{d['raw'] * k:.1f} {fu}", 14, weight=600, fill="#1F3F5C"))
    gauge(266, "")
    eq.append('<g filter="url(#sh)">'
              f'<ellipse cx="304" cy="{MY + 38}" rx="20" ry="8" fill="url(#cGrey)" stroke="{INK}" stroke-width="1.6"/>'
              f'<rect x="284" y="{MY - 38}" width="40" height="76" fill="url(#cGrey)"/><line x1="284" y1="{MY - 38}" x2="284" y2="{MY + 38}" stroke="{INK}" stroke-width="1.6"/>'
              f'<line x1="324" y1="{MY - 38}" x2="324" y2="{MY + 38}" stroke="{INK}" stroke-width="1.6"/>'
              f'<ellipse cx="304" cy="{MY - 38}" rx="20" ry="8" fill="url(#tGrey)" stroke="{INK}" stroke-width="1.6"/></g>')
    eq.append(txt(304, MY + 78, "Cartridge filter", 15, weight=700) + txt(304, MY + 93, "F-101 - 5 µm", 14, weight=600, fill="#1F3F5C")
              + txt(304, MY + 108, f"{d['raw'] * k:.1f} {fu}", 14, weight=600, fill="#1F3F5C"))
    gauge(346, "")
    chem_tank(425, "NaOCl", crow.get("NaOCl"))                                                                  # above
    chem_tank(490, "SMBS", crow.get("SMBS (Na2S2O5)"), formula="Na₂S₂O₅", below=True)                          # below
    chem_tank(570, chem1 if chem1 not in ("None", None, "") else "NaOH/acid", row_ph)                          # above
    chem_tank(635, "Antiscalant", crow.get("Antiscalant"), below=True)                                         # below
    pump(756, MY, r=18)
    _c1 = pl[0]["calc"]
    eq.append(txt(756, MY + 42, "RO feed pump", 15, weight=700) + txt(756, MY + 58, "P-102", 14, weight=700, fill="#1F3F5C")
              + txt(756, MY + 73, f"{_c1['f_m3h'] * k:.1f} {fu}", 14, weight=600, fill="#1F3F5C")
              + txt(756, MY + 88, f"{_c1['pf'] * pk:.0f} {pu}", 14, weight=600, fill="#1F3F5C")
              + txt(756, MY + 103, f"{_c1['kw']:.1f} kW", 14, weight=700, fill="#7A2E00"))

    # ---------------- passes ----------------
    drops = []
    for i, e in enumerate(pl):
        n, c, mem = e["n"], e["calc"], e["mem"]
        bx = bxs[i]
        ns = len(c["rows"])
        hn = 42 + ns * 48 + 56
        y0 = MY - hn / 2
        eq.append(f'<rect x="{bx}" y="{y0}" width="{BW}" height="{hn}" rx="10" fill="url(#vBox)" stroke="#2D7FD3" stroke-width="2.6" filter="url(#sh)"/>')
        eq.append(txt(bx + BW / 2, y0 + 19, f"PASS {n}  (RO-{n}01)", 15, weight=800) + txt(bx + BW / 2, y0 + 35, mem["model"], 12.5, fill="#1F3F5C", weight=600))
        last_c = y0 + 42 + (ns - 1) * 48 + 20
        eq.append(f'<line x1="{bx + 5}" y1="{y0 + 62}" x2="{bx + 5}" y2="{last_c}" stroke="#2D7FD3" stroke-width="4"/>'
                  f'<line x1="{bx + BW - 5}" y1="{y0 + 62}" x2="{bx + BW - 5}" y2="{last_c}" stroke="#0B7F91" stroke-width="4"/>')
        for j, r in enumerate(c["rows"]):
            sy = y0 + 42 + j * 48
            eq.append(f'<line x1="{bx + 5}" y1="{sy + 20}" x2="{bx + 11}" y2="{sy + 20}" stroke="#2D7FD3" stroke-width="4"/>'
                      f'<line x1="{bx + BW - 11}" y1="{sy + 20}" x2="{bx + BW - 5}" y2="{sy + 20}" stroke="#0B7F91" stroke-width="4"/>'
                      f'<rect x="{bx + 11}" y="{sy}" width="{BW - 22}" height="40" rx="20" fill="url(#vOrange)" stroke="#8A4A12" stroke-width="1.8" filter="url(#sh)"/>'
                      f'<rect x="{bx + 30}" y="{sy + 3}" width="{BW - 60}" height="8" rx="4" fill="#FFFFFF" opacity=".4"/>')
            eq.append(txt(bx + BW / 2, sy + 18, f"Stage {r['stage']}", 13.5, weight=800, fill="#3A1C04") + txt(bx + BW / 2, sy + 33, f"{r['vessels']} vessels x {r['elements']} el", 14, weight=600, fill="#3A1C04"))
        eq.append(txt(bx + BW / 2, y0 + hn - 38, f"flux {c['flux']:.1f} gfd - rec {c['y'] * 100:.0f} %", 15, weight=800, fill="#154E78")
                  + txt(bx + BW / 2, y0 + hn - 22, f"{c['n_el']} el - {c['area']:,.0f} ft²", 14, weight=600, fill="#1F3F5C")
                  + txt(bx + BW / 2, y0 + hn - 6, f"NDP {c['ndp'] * pk:.0f} - dP {c['dp_total'] * pk:.1f} {pu}", 14, weight=600, fill="#1F3F5C"))
        pipe(bx + BW, MY, (bxs[i + 1] - 66 - 14) if i + 1 < npass else xt, MY, "perm")
        if i + 1 < npass:
            arrowhead(bxs[i + 1] - 66 - 14, MY, "r", "perm")
        gauge(bx - 28, f"{c['pf'] * pk:.0f} {pu}")
        eq.append(txt(bx - 28, MY + 20, f"feed {c['f_m3h'] * k:.1f}", 14, weight=600, fill="#1F3F5C"))
        if i + 1 < npass:
            nxt = bxs[i + 1]
            px = nxt - 66
            pipe(px + 14, MY, nxt, MY, "perm")
            arrowhead(nxt, MY, "r", "perm")
            pump(px, MY)
            _cn = pl[i + 1]["calc"]
            eq.append(txt(px, MY + 42, f"Pass {n + 1} feed pump", 15, weight=700) + txt(px, MY + 58, f"P-{n + 1}01", 14, weight=700, fill="#1F3F5C")
                      + txt(px, MY + 73, f"{_cn['f_m3h'] * k:.1f} {fu}", 14, weight=600, fill="#1F3F5C")
                      + txt(px, MY + 88, f"{_cn['pf'] * pk:.0f} {pu}", 14, weight=600, fill="#1F3F5C")
                      + txt(px, MY + 103, f"{_cn['kw']:.1f} kW", 14, weight=700, fill="#7A2E00"))
            eq.append(txt(bx + BW + 8, MY + 24, f"{c['p_m3h'] * k:.1f} {fu}", 13, anchor="start", weight=800, fill="#07505E"))
            nadj = pl[i + 1]["adj"]
            if nadj["chem"] not in ("None", None, ""):
                chem_tank(px - 44, nadj["chem"], crow.get(f"{nadj['chem']} (pass {n + 1} pH)"))
        drops.append((n, bx, MY + hn / 2, c))

    # ---------------- post-treatment, product line, final RO tank ----------------
    for kx, r in enumerate(post):
        chem_tank(E + 60 + 96 * kx, r["name"].split(" ")[0], r)
    arrowhead(xt, MY, "r", "perm")
    fx, ax = xt - 44, xt - 100
    eq.append(f'<rect x="{fx - 17}" y="{MY - 11}" width="34" height="22" rx="3" fill="url(#vTag)" stroke="{INK}" stroke-width="1.6" filter="url(#sh)"/>' + txt(fx, MY + 5, "FT", 12.5, weight=800)
              + txt(fx, MY - 18, f"{d['q'] * k:.1f} {fu}", 15, weight=800, fill="#07505E"))
    eq.append(f'<rect x="{ax - 19}" y="{MY - 11}" width="38" height="22" rx="3" fill="url(#vTag)" stroke="{INK}" stroke-width="1.6" filter="url(#sh)"/>' + txt(ax, MY + 5, "AIT", 12.5, weight=800)
              + txt(ax, MY + 30, f"{comp_cond(d['product']):.1f} µS/cm", 14, weight=600, fill="#1F3F5C"))
    tank(xt, MY - 76, 124, 152, "cGreen", "tGreen", "#1B8F5A")
    eq.append(txt(xt + 62, MY - 30, "FINAL RO", 15, weight=800, fill="#0C3320") + txt(xt + 62, MY - 14, "PRODUCT TANK", 15, weight=800, fill="#0C3320")
              + txt(xt + 62, MY + 8, f"{d['q'] * k:.1f} {fu}", 15, weight=800, fill="#0C3320") + txt(xt + 62, MY + 25, f"TDS {d['tds_product']:.1f} mg/L", 14, weight=600, fill="#0C3320")
              + txt(xt + 62, MY + 41, f"pH {d['product_ph']:.2f}", 14, weight=600, fill="#0C3320") + txt(xt + 62, MY + 57, f"Vol ~ {d['q'] * 0.5:.1f} m³", 14, weight=600, fill="#0C3320")
              + txt(xt + 62, MY - 52, "T-201", 14, weight=700, fill="#0C3320"))
    pipe(xt + 124, MY, xt + 192, MY, "perm")
    arrowhead(xt + 192, MY, "r", "perm")
    eq.append(txt(xt + 158, MY - 16, "To users", 14, weight=800, fill="#0C3320"))

    # ---------------- permeate / concentrate destinations ----------------
    ybase = MY + hmax / 2 + 34
    cur = ybase
    tags = []
    for n, bx, ybot, c in reversed(drops):
        rows = []
        if n == npass:
            rows.append((f"PASS {n} PERMEATE  {c['p_m3h'] * k:.1f} {fu}", "perm", "RO PRODUCT WATER STORAGE TANK", False))
        rows.append((f"PASS {n} PERMEATE - OFF-SPEC", "perm", "DRAIN", True))
        rows.append((f"PASS {n} PERMEATE - CIP", "perm", "CLEAN-IN-PLACE SKID", True))
        rows.append((f"PASS {n} CONCENTRATE - CIP", "conc", "CLEAN-IN-PLACE SKID", True))
        if d["recycle"] and n >= 2:
            rows.append((f"PASS {n} CONC. RECYCLE  {c['c_m3h'] * k:.1f} {fu}", "conc", "RECYCLE TO PASS 1 FEED", True))
        else:
            rows.append((f"PASS {n} CONCENTRATE  {c['c_m3h'] * k:.1f} {fu}", "conc", "DRAIN", False))
        for ri, (label, kind, tag, dash) in enumerate(rows):
            vx = bx + 16 + 13 * (len(rows) - 1 - ri)
            pipe(vx, ybot, vx, cur, kind, w=2.8, dash=dash)
            pipe(vx, cur, tagx - 6, cur, kind, w=2.8, dash=dash)
            arrowhead(tagx, cur, "r", kind)
            eq.append(txt(vx + 8, cur - 7, label, 14, anchor="start", weight=700))
            tags.append((cur, tag))
            cur += 29
        cur += 10
    for y, tag in tags:
        eq.append(f'<polygon points="{tagx},{y - 12} {tagx + TAGW - 13},{y - 12} {tagx + TAGW},{y} {tagx + TAGW - 13},{y + 12} {tagx},{y + 12}" fill="url(#vTag)" stroke="{INK}" stroke-width="1.5" filter="url(#sh)"/>'
                  + txt(tagx + (TAGW - 8) / 2, y + 4.5, tag, 11.5, weight=800))
    ly = MY + 125
    leg = [("feed", None, False, "Service water / RO feed"), ("perm", None, False, "Permeate / product"), ("conc", None, False, "Concentrate / reject"),
           ("perm", None, True, "Off-spec / CIP / recycle (dashed)"), ("chem", CHEMCOL["NaOCl"], False, "NaOCl"), ("chem", "#C2571A", False, "NaOH / acid"),
           ("chem", CHEMCOL["SMBS"], False, "SMBS (Na₂S₂O₅)"), ("chem", CHEMCOL["Antiscalant"], False, "Antiscalant")]
    for j, (kind, colr, dsh, label) in enumerate(leg):
        yy = ly + 22 * j
        c_ = colr or PIPE[kind][0]
        eq.append(f'<line x1="14" y1="{yy}" x2="44" y2="{yy}" stroke="{c_}" stroke-width="{PIPE[kind][1]}"' + (' stroke-dasharray="7 4"' if dsh else "") + "/>"
                  f'<polygon points="52,{yy} 40,{yy - 6} 40,{yy + 6}" fill="{c_}"/>' + txt(62, yy + 4.5, label, 13, anchor="start", weight=600))
    leg_end = ly + 22 * len(leg)

    W = max(tagx + TAGW, xt + 200, 1700) + 24

    # ---------------- equipment schedule (tag, flow, pressure, power, parameters) ----------------
    def f_(m3h):
        return f"{m3h * k:.1f} {fu}"
    ep_, em_, ev_ = _f("eff_pump", 87.0), _f("eff_motor", 95.0), _f("eff_vfd", 97.0)
    erows = [("UF-101", "UF system", f_(d["raw"]), "-", "-", "Ultrafiltration filtrate to the service water tank"),
             ("T-101", "Service water tank", f_(d["raw"]), "atm", "-", f"Indicative buffer volume {d['raw'] * 0.25:.1f} m³ (15 min of RO feed)"),
             ("P-101", "Supply pump", f_(d["raw"]), "-", "-", "Service water to the cartridge filter and RO skid"),
             ("F-101", "Cartridge filter", f_(d["raw"]), "-", "-", "5 µm nominal rating")]
    dos = [("NaOCl", crow.get("NaOCl")), ("SMBS (Na₂S₂O₅)", crow.get("SMBS (Na2S2O5)")),
           (f"{chem1} (pass 1 pH)" if chem1 not in ("None", None, "") else "NaOH / acid (pass 1 pH)", row_ph), ("Antiscalant", crow.get("Antiscalant"))]
    for e_ in pl[1:]:
        if e_["adj"]["chem"] not in ("None", None, ""):
            dos.append((f"{e_['adj']['chem']} (pass {e_['n']} pH)", crow.get(f"{e_['adj']['chem']} (pass {e_['n']} pH)")))
    dos += [(r_["name"], r_) for r_ in post]
    for di, (nm, r_) in enumerate(dos):
        if r_ and r_["dose"] > 0:
            det = (f"{r_['dose']:.2f} mg/L (100 %) - {r_['kg_h']:.3f} kg/h - {r_['l_day']:.0f} L/day day tank - "
                   f"{r_['conc']:.0f} % solution, SG {r_['sg']:.2f} - dosed at: {r_['point']}")
            erows.append((f"D-{101 + di}", f"Dosing pump - {nm}", f"{r_['l_h']:.2f} L/h", "-", "-", det))
        else:
            erows.append((f"D-{101 + di}", f"Dosing pump - {nm}", "-", "-", "-", "not dosed"))
    for e_ in pl:
        c_, n_ = e_["calc"], e_["n"]
        eff_txt = f"{c_['bhp']:.1f} BHP - pump {ep_:.0f} % x motor {em_:.0f} % x VFD {ev_:.0f} %"
        erows.append(("P-102" if n_ == 1 else f"P-{n_}01", "RO feed pump (high pressure)" if n_ == 1 else f"Pass {n_} feed pump", f_(c_["f_m3h"]),
                      f"{c_['pf'] * pk:.1f} {pu}", f"{c_['kw']:.1f} kW", eff_txt))
        stg = " / ".join(f"{r_['vessels']}x{r_['elements']}" for r_ in c_["rows"])
        erows.append((f"RO-{n_}01", f"RO pass {n_} - {e_['mem']['model']}", f"{c_['f_m3h'] * k:.1f} -> {c_['p_m3h'] * k:.1f} {fu}", f"{c_['pf'] * pk:.1f} {pu}", "-",
                      f"{c_['n_vessels']} vessels, {c_['n_el']} el ({stg}) - {c_['area']:,.0f} ft² - flux {c_['flux']:.1f} gfd - rec {c_['y'] * 100:.0f} % - "
                      f"NDP {c_['ndp'] * pk:.0f} {pu} - dP {c_['dp_total'] * pk:.1f} {pu}"))
    erows.append(("T-201", "Final RO product tank", f_(d["q"]), "atm", "-",
                  f"TDS {d['tds_product']:.1f} mg/L - pH {d['product_ph']:.2f} - {comp_cond(d['product']):.1f} µS/cm - indicative volume {d['q'] * 0.5:.1f} m³ (30 min of product)"))
    tx0, cws = 14, [78, 300, 215, 120, 100]
    cxs = [tx0]
    for w_ in cws:
        cxs.append(cxs[-1] + w_)
    FS = 15                                                    # schedule font size
    tty = max(cur + 16, MY + 250, leg_end + 10)
    eq.append(txt(tx0, tty - 8, "EQUIPMENT SCHEDULE", 18, anchor="start", weight=800))
    eq.append(f'<rect x="{tx0}" y="{tty}" width="{W - 2 * tx0}" height="32" rx="4" fill="#1D6397"/>')
    for ci, h_ in enumerate(["Tag", "Equipment", "Flow", "Pressure", "Power", "Parameters"]):
        eq.append(txt(cxs[ci] + 8, tty + 22, h_, 16, anchor="start", weight=800, fill="#FFFFFF"))
    import textwrap
    chars = max(30, int((W - cxs[5] - 24) / (FS * 0.54)))      # characters that fit in the Parameters column
    yy = tty + 32
    for ri, row_ in enumerate(erows):
        lines_ = textwrap.wrap(str(row_[5]), chars) or [""]
        rh = max(32, 21 * len(lines_) + 11)
        eq.append(f'<rect x="{tx0}" y="{yy}" width="{W - 2 * tx0}" height="{rh}" fill="{"#FFFFFF" if ri % 2 == 0 else "#E6F0FA"}" stroke="#B9CFE4" stroke-width=".6"/>')
        for ci, v_ in enumerate(row_[:5]):
            eq.append(txt(cxs[ci] + 8, yy + rh / 2 + 5, v_, FS, anchor="start", weight=800 if ci == 0 else 600))
        for li_, ln_ in enumerate(lines_):
            eq.append(txt(cxs[5] + 8, yy + 21 + li_ * 21, ln_, FS, anchor="start", weight=500))
        yy += rh
    yend = yy
    eq.append(txt(tx0, yend + 22, "Tank volumes are indicative buffer volumes (service water 15 min of RO feed, product 30 min) - confirm in the detailed design. "
                  "Pump power = flow x pressure / (1714 x pump x motor x VFD efficiency).", 14, anchor="start", fill="#1F3F5C"))
    H = yend + 42
    svg = (f'<svg viewBox="0 0 {W} {H}" width="100%" xmlns="http://www.w3.org/2000/svg" style="display:block;height:auto;margin:0 auto;" preserveAspectRatio="xMidYMin meet">{defs}'
           f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="12" fill="url(#vBg)" stroke="#2A2F36" stroke-width="2"/>' + "".join(pipes) + "".join(eq) + "</svg>")
    html = ("<html><head><meta charset=\"utf-8\"></head><body style=\"margin:0;overflow:hidden;background:transparent;font-family:'Segoe UI',Arial,sans-serif;\">"
            f'<div id="wrap">{svg}</div>'
            "<script>function fit(){try{var h=document.getElementById('wrap').getBoundingClientRect().height;"
            "window.frameElement.style.height=(h+4)+'px';}catch(e){}}"
            "window.addEventListener('load',fit);window.addEventListener('resize',fit);"
            "try{new ResizeObserver(fit).observe(document.getElementById('wrap'));}catch(e){}"
            "setTimeout(fit,100);setTimeout(fit,400);setTimeout(fit,1200);</script></body></html>")
    return html, int(H * min(1.0, 1000 / W)) + 12


def view_design():
    page_title("📈 RO Design")
    flow_slot = st.container()      # flow diagram is drawn here, at the TOP of the page, once the design is calculated
    npass = int(min(max(_f("passes", 1), 1), MAX_PASSES))
    kf = GPM if ss.get("flow_unit", "m³/h") == "gpm" else 1.0
    fun = "gpm" if kf != 1.0 else "m³/h"
    fills = []                                   # (placeholder, kind, pass) - calculated cells are filled after the design is computed

    def cell(kind, n):
        fills.append((st.empty(), kind, n))

    def rl(text):
        return f'<div class="rl">{hesc(text)}</div>'

    # ---------------- Train information (left) + System (right) ----------------
    top = st.columns([3.1, 1.25])
    with top[0]:
        with card("Train Information", "🚂"):
            left = [("Feed pH", "ph", None), ("Permeate recovery (%)", "in", "rec"), (f"Permeate flow ({fun})", "calc", "pflow"),
                    ("Average flux (gfd)", "calc", "flux"), (f"Feed flow ({fun})", "calc", "fflow"), (f"Concentrate flow ({fun})", "calc", "cflow"),
                    (f"Circ. flow to pass 1 ({fun})", "calc", "circ")]
            right = [("Chemical", "chem", None), ("Chemical dose (mg/L)", "calc", "dose"), ("Membrane age (years)", "in", "age"),
                     ("Flux decline (%/yr)", "in", "decl"), ("Fouling factor", "calc", "ff"), ("Salt passage incr. (%/yr)", "in", "sp")]
            in_kw = {"rec": dict(min_value=1.0, max_value=99.0), "age": dict(min_value=0.0), "decl": dict(min_value=0.0, max_value=50.0),
                     "sp": dict(min_value=0.0)}
            raw_ph = _f("ph", 7.0)

            def block(rows):
                widths = [2.4] + [1] * npass
                h = st.columns(widths)
                for n in range(1, npass + 1):
                    h[n].markdown(f'<span class="lhead">Pass {n}</span>', unsafe_allow_html=True)
                for label, kind, arg in rows:
                    c = st.columns(widths)
                    c[0].markdown(rl(label), unsafe_allow_html=True)
                    for n in range(1, npass + 1):
                        if arg == "circ" and n > 1:
                            continue
                        with c[n]:
                            if kind == "in":
                                key = f"p{n}_rec" if arg == "rec" else f"{arg}{n}"
                                w_number(label, key, pass_default(n, arg), label_visibility="collapsed", **in_kw[arg])
                            elif kind == "calc":
                                cell(arg, n)
                            elif kind == "chem":
                                opts = ["None", "H2SO4", "HCl", "NaOH"] if n == 1 else (["NaOH", "None", "H2SO4", "HCl"] if n == 2 else ["None", "NaOH", "H2SO4", "HCl"])
                                w_select(f"Chemical pass {n}", opts, f"p{n}_chem", "NaOH" if n == 2 else "None", label_visibility="collapsed")
                            elif kind == "ph":
                                chem_n = ss.get(f"p{n}_chem", "NaOH" if n == 2 else "None")
                                if chem_n in ("None", None, ""):
                                    cell("ph", n)
                                else:
                                    w_number(f"Feed pH pass {n}", f"p{n}_ph", raw_ph if n == 1 else 8.2, min_value=2.0 if n == 1 else 6.0,
                                             max_value=12.0 if n == 1 else 11.0, step=0.1, format="%.2f", label_visibility="collapsed")

            if npass <= 2:
                cc = st.columns(2)
                with cc[0]:
                    block(left)
                with cc[1]:
                    block(right)
            else:
                block(left)
                block(right)
    with top[1]:
        with card("System", "⚙️"):
            a1 = st.columns([1.3, 1])
            with a1[0]:
                w_unit_number(f"Plant product flow ({ss.get('flow_unit', 'm³/h')})", "product_flow", 37.5, "flow_unit", FLOW_UNITS, min_value=0.1, format="%.2f")
            with a1[1]:
                w_select("Flow unit", ["m³/h", "gpm"], "flow_unit", "m³/h")
            a2 = st.columns(2)
            with a2[0]:
                w_select("RO passes", list(range(1, MAX_PASSES + 1)), "passes", 1)
            with a2[1]:
                w_number("Target TDS (mg/L)", "target_tds", 10.0, min_value=0.0)
            a3 = st.columns(2)
            with a3[0]:
                w_select("Pressure unit", ["psi", "bar"], "pressure_unit", "psi")
            with a3[1]:
                w_number("Back-pressure (psi)", "perm_pressure", 0.0, min_value=0.0)
            w_select("Salt-passage basis", REJ_BASES, "rej_basis", REJ_BASIS_DEFAULT)
            if rej_match():
                w_number("RO product conductivity target (µS/cm)", "target_cond", COND_TARGET_DEFAULT, min_value=0.05, max_value=5000.0, step=0.5,
                         help=f"Typical band {COND_BAND[0]:.0f}-{COND_BAND[1]:.0f} µS/cm. The salt passage is scaled so that the RO product has this conductivity.")
            if npass >= 2:
                w_check("Recycle pass-2+ concentrates to pass 1", "recycle", True)
            for label, kind in ((f"Raw feed flow ({fun})", "raw"), ("Overall recovery (%)", "overall"), ("Product TDS (mg/L)", "tds")):
                r = st.columns([1.5, 1])
                r[0].markdown(rl(label), unsafe_allow_html=True)
                with r[1]:
                    cell(kind, 0)
            st.button("Load IMSDesign example", key="ui_example2", on_click=_cb_example)

    # ---------------- System specifications (left) + Membrane selection (right) ----------------
    bot = st.columns([3.1, 1.25])
    with bot[0]:
        with card("System Specifications", "🏗"):
            for n in range(1, npass + 1):
                ns = max(1, min(3, int(_stored(f"p{n}_stages", 3 if n == 1 else 2))))
                w_ = [1.5, 1, 1, 1, 1.1]
                h = st.columns(w_)
                h[0].markdown(f'<span class="sub">Pass {n}</span>', unsafe_allow_html=True)
                for i in range(1, ns + 1):
                    h[i].markdown(f'<span class="lhead">Stage {i}</span>', unsafe_allow_html=True)
                h[4].markdown('<span class="lhead">No. of stages</span>', unsafe_allow_html=True)
                r = st.columns(w_)
                r[0].markdown(rl("Membrane type"), unsafe_allow_html=True)
                for i in range(1, ns + 1):
                    with r[i]:
                        cell("mem", n)
                with r[4]:
                    w_select(f"Pass {n} stages", [1, 2, 3], f"p{n}_stages", 3 if n == 1 else 2, label_visibility="collapsed")
                for label, suffix, kw in (("Membranes / vessel", "e", dict(max_value=8)), ("No. of vessels", "v", {})):
                    r = st.columns(w_)
                    r[0].markdown(rl(label), unsafe_allow_html=True)
                    for i in range(1, ns + 1):
                        dv, de = DEF_STAGE[n][i]
                        with r[i]:
                            w_number(f"{label} p{n} s{i}", f"p{n}_s{i}_{suffix}", de if suffix == "e" else dv, min_value=1,
                                     label_visibility="collapsed", **kw)
    mems = []
    with bot[1]:
        with card("Membrane Selection", "🧫"):
            for n in range(1, npass + 1):
                if n == 1:
                    sub("Pass 1")
                    m = mem_select(1)
                else:
                    same = w_check(f"Pass {n}: same membrane as pass 1", f"same{n}", True)
                    if same:
                        m = mems[0]
                    else:
                        sub(f"Pass {n}")
                        m = mem_select(n)
                mems.append(m)
            first = mems[0]
            if first:
                st.caption(f"{first['type']} · {first['size_in']:.0f} in · {first['area_ft2']:.0f} ft² · rejection {first['rejection']:.2f} % · "
                           f"A {first['a_w']:.3f} gfd/psi · {vendor_profile(first['vendor']).get('tool', '') or '-'}")
            shown = [(n, m) for n, m in enumerate(mems, start=1) if m]
            if any(str(m.get("source", "")).upper().startswith("TEMPLATE") for _, m in shown):
                st.caption("⚠ Template membrane data - replace on the Library page.")
            notes = [f"{m['model']}: {m['notes']}" for _, m in shown if m.get("notes")]
            if notes:
                st.caption("ℹ " + " | ".join(dict.fromkeys(notes)))

    # ---------------- fill the calculated cells ----------------
    d = design_calc()
    for ph, kind, n in fills:
        txt_, cls = "-", "calcbox"
        try:
            if kind == "mem":
                txt_, cls = (mems[n - 1]["model"] if mems[n - 1] else "-"), "ybox"
            elif d:
                e = d["pl"][n - 1] if n >= 1 and n <= len(d["pl"]) else None
                c = e["calc"] if e else None
                txt_ = {"ph": lambda: f"{e['ph_feed']:.2f}", "pflow": lambda: f"{c['p_m3h'] * kf:.2f}", "flux": lambda: f"{c['flux']:.1f}",
                        "fflow": lambda: f"{c['f_m3h'] * kf:.2f}", "cflow": lambda: f"{c['c_m3h'] * kf:.2f}",
                        "circ": lambda: f"{(sum(x['calc']['c_m3h'] for x in d['pl'][1:]) if d['recycle'] else 0.0) * kf:.2f}",
                        "dose": lambda: f"{e['adj']['dose']:.2f}", "ff": lambda: f"{c['ff']:.3f}",
                        "raw": lambda: f"{d['raw'] * kf:.2f}", "overall": lambda: f"{d['overall_rec']:.1f}",
                        "tds": lambda: f"{d['tds_product']:.1f}"}[kind]()
        except Exception:
            txt_ = "-"
        ph.markdown(f'<div class="{cls}">{hesc(txt_)}</div>', unsafe_allow_html=True)

    d = design_calc()
    if not d:
        with flow_slot:
            with card("Flow diagram", "🗺"):
                st.info("Select the membranes and enter the product flow to see the flow diagram.")
        with card("Caution messages — red invalidates the design", "⚠️"):
            st.warning("Select the membranes and enter the product flow to calculate the design.")
        return
    with flow_slot:
        _html, _h = flow_svg(d)
        _sig = hashlib.md5(_html.encode()).hexdigest()[:10]
        with st.expander("🗺 Process flow diagram", expanded=True):       # click the header to hide / show
            st.caption("Diagram: " + " | ".join(
                f"Pass {e['n']}: " + " / ".join(f"{r['vessels']}x{r['elements']}" for r in e["calc"]["rows"]) for e in d["pl"]))
            with st.container(key=f"flowdiagram_{_sig}"):      # new key whenever the design changes -> a fresh iframe
                components.html(_html, height=_h, scrolling=False)
            if hasattr(st, "dialog"):
                @st.dialog("Process flow diagram", width="large")
                def _flow_popup():
                    components.html(_html, height=_h + 250, scrolling=True)
                if st.button("🔍 Open in pop-up (large view)", key="ui_flow_popup"):
                    _flow_popup()
    with card("Flows & Flux", "📊"):
        for e in d["pl"]:
            pdx = e["calc"]
            sub(f"Pass {e['n']}")
            tiles([("Feed", "{:.2f} m³/h · {:.1f} gpm".format(pdx["f_m3h"], pdx["f"])), ("Permeate", "{:.2f} m³/h · {:.1f} gpm".format(pdx["p_m3h"], pdx["p"])),
                   ("Concentrate", "{:.2f} m³/h · {:.1f} gpm".format(pdx["c_m3h"], pdx["c"])), ("Average flux", f"{pdx['flux']:.2f} gfd"),
                   ("Elements / vessels", f"{pdx['n_el']} / {pdx['n_vessels']}"), ("Membrane area", f"{pdx['area']:,.0f} ft²"),
                   ("Recovery", f"{pdx['y'] * 100:.1f} %")])
        tiles([("Raw feed flow", "{:.2f} m³/h · {:.1f} gpm".format(d["raw"], d["raw"] * GPM)), ("Plant product", "{:.2f} m³/h · {:.1f} gpm".format(d["q"], d["q"] * GPM)),
               ("Overall recovery", f"{d['overall_rec']:.1f} %")]
              + ([("RO product conductivity", f"{d['match']['cond']:.1f} µS/cm", "good" if COND_BAND[0] <= d["match"]["cond"] <= COND_BAND[1] else "warn"),
                  ("Salt-passage multiplier", f"{d['match']['k']:.2f}")] if d.get("match") else []))
    with card("Stage Details", "🧱"):
        for e in d["pl"]:
            pdx = e["calc"]
            sub(f"Pass {e['n']}")
            show_df(pd.DataFrame([{"Stage": r["stage"], "Vessels × elements": f"{r['vessels']} × {r['elements']}", "Area (ft²)": round(r["area"]),
                                   "Feed (gpm)": round(r["feed"], 1), "Permeate (gpm)": round(r["perm"], 1), "Conc (gpm)": round(r["conc"], 1),
                                   "Feed / vessel": round(r["feed_v"], 1), "Conc / vessel": round(r["conc_v"], 1),
                                   "Lead element recovery %": round(r["lead_rec"], 1), "ΔP stage (psi)": round(r["dp_stage"], 1)} for r in pdx["rows"]]), hide_index=True)

    checks = run_checks(d)
    with card("Caution messages — red invalidates the design", "⚠️"):          # below the input tables
        status_banner(checks, "RO design")
        checklist(checks)
        water = ss.get("water_type", "Municipal Water")
        st.caption("Recommended maximum flux: " + " · ".join(f"pass {e['n']} {guideline_flux(water, e['n'], e['mem']['vendor']):.1f} gfd" for e in d["pl"]) +
                   f" (pass 1 for {water}; later passes are fed with RO permeate). Editable on the Library page.")


# =====================================================
# VIEW: CHEMICALS
# =====================================================
def view_chem():
    page_title("🧪 Chemical Requirements")
    d = design_calc()
    if not d:
        st.warning("Complete the RO Design page first.")
        return
    lib = load_library()
    fa = d["fa"]
    q_view, q_unit = flow_view(d["q"])

    with card("Pass 1 feed pH adjustment (acid / NaOH)", "⚗️"):
        c = st.columns([1, 1, 1, 1, 1])
        with c[0]:
            chem = w_select("Chemical", ["None", "H2SO4", "HCl", "NaOH"], "p1_chem", "None")
        with c[1]:
            w_number("Target feed pH", "p1_ph", float(fa["ph"]), min_value=2.0, max_value=12.0, format="%.2f", disabled=chem == "None")
        defc = CHEM_DEFAULTS.get(chem, (100.0, 1.0))
        with c[2]:
            w_number("Solution strength (%)", "p1_conc", defc[0], min_value=1.0, max_value=100.0, disabled=chem == "None")
        with c[3]:
            w_number("Specific gravity", "p1_sg", defc[1], min_value=0.5, max_value=2.5, format="%.2f", disabled=chem == "None")
        with c[4]:
            w_number("Unit cost (per kg of solution)", "cost_p1", 0.0, min_value=0.0, disabled=chem == "None")
        d = design_calc()
        if d["adj1"]["chem"] != "None":
            tiles([("Dose (100 %)", f"{d['adj1']['dose']:.2f} mg/L"), ("Feed pH", f"{fa['ph']:.2f} → {d['ph1']:.2f}"),
                   ("Raw alkalinity", f"{fa['alk']:.1f} mg/L CaCO₃")])
            if d["adj1"]["note"]:
                st.warning(d["adj1"]["note"])
        st.caption("Dose = alkalinity change needed to reach the target pH, with total carbonate (HCO₃ + CO₃ + CO₂) conserved.")

    with card("Pretreatment: SMBS, antiscalant, NaOCl", "🧴"):
        sub("SMBS - sodium metabisulfite Na₂S₂O₅ (dechlorination)")
        c = st.columns([1.5, 1, 1, 1])
        with c[0]:
            w_radio("SMBS dose basis", ["Manual dose", "From free chlorine"], "smbs_mode", "Manual dose", horizontal=True)
        with c[1]:
            w_number("Manual dose (mg/L)", "smbs_dose_manual", 3.0, min_value=0.0, step=0.5, disabled=ss.get("smbs_mode") != "Manual dose")
        with c[2]:
            w_number("Free chlorine (mg/L)", "free_cl", 0.0, min_value=0.0, step=0.1)
        with c[3]:
            w_number("SMBS : Cl₂ ratio", "smbs_ratio", 3.0, min_value=1.0, step=0.1, disabled=ss.get("smbs_mode") == "Manual dose")
        c = st.columns(4)
        with c[0]:
            w_number("Strength (%)", "smbs_conc", 10.0, min_value=1.0, max_value=100.0)
        with c[1]:
            w_number("Specific gravity", "smbs_sg", 1.10, min_value=0.5, max_value=2.5, format="%.2f")
        with c[2]:
            w_number("Unit cost / kg solution", "cost_smbs", 0.0, min_value=0.0)
        with c[3]:
            tiles([("SMBS dose applied", f"{smbs_dose():.2f} mg/L")])
        st.caption("Na₂S₂O₅ removes free chlorine / oxidants before the polyamide membrane. Calculated basis: 3 mg SMBS per mg free chlorine (theoretical 1.34); manual basis: set the dose directly.")
        sub("Antiscalant")
        names = [a["product"] for a in lib["antiscalants"]]
        c = st.columns([1.4, 1.1, 1, 1, 1, 1])
        with c[0]:
            w_select("Product", names, "as_product", "Vitec 3000")
        with c[1]:
            w_radio("Dose", ["Recommended", "Manual dose"], "as_mode", "Recommended", horizontal=True)
        with c[2]:
            w_number("Manual dose (mg/L)", "as_dose_manual", 3.0, min_value=0.0, disabled=ss.get("as_mode") != "Manual dose")
        with c[3]:
            w_number("Strength (%)", "as_conc", 40.0, min_value=1.0, max_value=100.0)
        with c[4]:
            w_number("Specific gravity", "as_sg", 1.0, min_value=0.5, max_value=2.5, format="%.2f")
        with c[5]:
            w_number("Unit cost / kg solution", "cost_as", 0.0, min_value=0.0)
        sub("NaOCl (disinfection)")
        c = st.columns(4)
        with c[0]:
            w_number("Dose (mg/L as 100 %)", "naocl_dose", 0.0, min_value=0.0)
        with c[1]:
            w_number("Strength (%) ", "naocl_conc", 10.0, min_value=1.0, max_value=100.0)
        with c[2]:
            w_number("Specific gravity ", "naocl_sg", 1.30, min_value=0.5, max_value=2.5, format="%.2f")
        with c[3]:
            w_number("Unit cost / kg solution ", "cost_naocl", 0.0, min_value=0.0)

    d = design_calc()
    for n in range(2, d["passes"] + 1):
        last = n == d["passes"]
        with card(f"Pass {n}: pH adjustment" + (" and boron" if last else ""), "⚗️"):
            c = st.columns(5)
            with c[0]:
                chem_n = w_select(f"Chemical (pass {n})", ["NaOH", "None", "H2SO4", "HCl"] if n == 2 else ["None", "NaOH", "H2SO4", "HCl"],
                                  f"p{n}_chem", "NaOH" if n == 2 else "None")
            with c[1]:
                w_number(f"Pass {n} feed pH", f"p{n}_ph", 8.2, min_value=6.0, max_value=11.0, step=0.1, format="%.2f", disabled=chem_n == "None")
            dc = CHEM_DEFAULTS.get(chem_n, (100.0, 1.0))
            with c[2]:
                w_number(f"Strength (%) - pass {n}", f"p{n}_conc", dc[0], min_value=1.0, max_value=100.0, disabled=chem_n == "None")
            with c[3]:
                w_number(f"Specific gravity - pass {n}", f"p{n}_sg", dc[1], min_value=0.5, max_value=2.5, format="%.2f", disabled=chem_n == "None")
            with c[4]:
                w_number(f"Unit cost / kg solution - pass {n}", f"cost_p{n}", 0.0, min_value=0.0, disabled=chem_n == "None")
            d = design_calc()
            e, prev = d["pl"][n - 1], d["pl"][n - 2]
            items = [("Dose (100 %)", f"{e['adj']['dose']:.2f} mg/L"),
                     (f"Pass {n - 1} permeate pH → pass {n} feed pH", f"{prev['ph_perm']:.2f} → {e['ph_feed']:.2f}"),
                     (f"Pass {n - 1} permeate CO₂", f"{prev['perm']['co2']:.1f} mg/L"),
                     ("Boron rejection (pH)", f"{boron_rejection(e['ph_feed']):.1f} %")]
            if last:
                items.append(("Feed boron → product boron", f"{fa['c']['boron']:.3f} → {d['product']['boron']:.3f} mg/L"))
            tiles(items)
            if e["adj"]["note"]:
                st.warning(e["adj"]["note"])
            st.caption("Raising the pH converts permeate CO₂ to HCO₃⁻/CO₃²⁻ (rejected in the next pass) and improves boron rejection.")

    with card("Post-treatment (permeate conditioning)", "🧂"):
        c = st.columns(4)
        for i, (key, label, mw) in enumerate(POST_CHEMS):
            with c[i % 4]:
                w_number(f"{label} (mg/L, 100 %)", key, 0.0, min_value=0.0)
        d = design_calc()
        pt = post_treatment(d)
        tiles([("Product pH", f"{d['product_ph']:.2f} → {pt['ph']:.2f}"), ("TDS", f"{d['tds_product']:.2f} → {pt['tds']:.2f} mg/L"),
               ("Alkalinity", f"{pt['alk']:.1f} mg/L CaCO₃"), ("Hardness", f"{pt['hardness']:.1f} mg/L CaCO₃"),
               ("LSI", f"{pt['lsi']:+.2f}", "good" if -0.5 <= pt["lsi"] <= 0.5 else "warn")])
        st.caption("Final pH from the carbonate system: alkalinity added by the chemicals, total carbonate conserved.")

    d = design_calc()
    cp = chemical_program(d)
    with card("Concentrate scaling indicators", "📉"):
        s = d["sat_conc"]
        tiles([("Concentration factor", f"{d['cf']:.2f}"), ("Concentrate pH", f"{d['ph_conc']:.2f}"),
               ("LSI (concentrate)", f"{d['lsi_conc']:+.2f}", "good" if d["lsi_conc"] <= 0 else "warn"),
               ("CaSO₄", f"{s['CaSO4']:.0f} %", "bad" if s["CaSO4"] > 100 else "good"), ("BaSO₄", f"{s['BaSO4']:.0f} %", "bad" if s["BaSO4"] > 100 else "good"),
               ("SrSO₄", f"{s['SrSO4']:.0f} %", "bad" if s["SrSO4"] > 100 else "good"), ("SiO₂", f"{s['SiO2']:.0f} %", "bad" if s["SiO2"] > 100 else "good"),
               ("Antiscalant recommended", f"{cp['antiscalant_rec']:.2f} mg/L")])
    with card("All chemicals - dose, consumption and cost", "📋"):
        rows = [r for r in cp["rows"] if r["dose"] > 0]
        if rows:
            show_df(pd.DataFrame([{"Chemical": r["name"], "Dosing point": r["point"], "Dose (mg/L, 100 %)": round(r["dose"], 2), "Flow (m³/h)": round(r["flow"], 2),
                                   "kg/h (100 %)": round(r["kg_h"], 3), "Solution": f"{r['conc']:.0f} % · SG {r['sg']:.2f}",
                                   "Solution (kg/h)": round(r["sol_kg_h"], 3), "Solution (L/h)": round(r["l_h"], 2), "kg/day (100 %)": round(r["kg_day"], 1),
                                   "Solution (L/day)": round(r["l_day"], 1), "Cost / day": round(r["cost_day"], 1)} for r in rows]), hide_index=True)
            tiles([("Total chemical cost / day", f"{cp['cost_day']:,.1f}"), ("Chemical cost per m³ product", f"{cp['cost_m3']:.4f}"),
                   ("Day-tank volume (1 day)", ", ".join(f"{r['name'].split(' ')[0]} {r['l_day']:.0f} L" for r in rows if r['l_day'] > 0) or "-")])
        else:
            st.info("No chemical is dosed. Enter doses above.")


# =====================================================
# VIEW: HYDRAULICS & POWER
# =====================================================
def view_hyd():
    page_title("🌊 Hydraulics & Power")
    d = design_calc()
    if not d:
        st.warning("Complete the RO Design page first.")
        return
    with card("Pump efficiencies (IMSDesign defaults)", "⚙️"):
        c = st.columns(3)
        with c[0]:
            w_number("Pump efficiency (%)", "eff_pump", 87.0, min_value=10.0, max_value=100.0)
        with c[1]:
            w_number("Motor efficiency (%)", "eff_motor", 95.0, min_value=10.0, max_value=100.0)
        with c[2]:
            w_number("VFD efficiency (%)", "eff_vfd", 97.0, min_value=10.0, max_value=100.0)
    d = design_calc()
    pu = ss.get("pressure_unit", "psi")
    k = 1 / PSI if pu == "bar" else 1.0
    with card("Hydraulic profile", "📐"):
        for e in d["pl"]:
            n, pdx = e["n"], e["calc"]
            sub(f"Pass {n}")
            tiles([("Feed pressure", f"{pdx['pf'] * k:.2f} {pu}"), ("Average NDP", f"{pdx['ndp'] * k:.2f} {pu}"),
                   ("Avg osmotic pressure", f"{pdx['pi_avg'] * k:.2f} {pu}"), ("Total ΔP (feed–conc)", f"{pdx['dp_total'] * k:.2f} {pu}"),
                   ("Fouling factor / TCF", f"{pdx['ff']:.3f} / {pdx['tcf']:.3f}"), ("Average flux", f"{pdx['flux']:.2f} gfd")])
            show_df(pd.DataFrame([{"Stage": r["stage"], "Inlet pressure": round(r["p_in"] * k, 2), "ΔP stage": round(r["dp_stage"] * k, 2),
                                   "ΔP / element": round(r["dp_el"] * k, 2), "Feed / vessel (gpm)": round(r["feed_v"], 1)} for r in pdx["rows"]]), hide_index=True)
    with card("Power calculation", "⚡"):
        rows = []
        for e in d["pl"]:
            n, pdx = e["n"], e["calc"]
            if pdx:
                rows.append({"Pass": n, "Pump pressure (psi)": round(pdx["pf"], 1), "Pump flow (gpm)": round(pdx["f"], 1),
                             "Power (kW)": round(pdx["kw"], 1), "BHP": round(pdx["bhp"], 1)})
        show_df(pd.DataFrame(rows), hide_index=True)
        tiles([("Total pumping power", f"{d['power_kw']:.1f} kW"), ("Specific energy", f"{d['spec_kwh_kgal']:.2f} kWh/kgal"),
               ("Specific energy", f"{d['spec_kwh_m3']:.3f} kWh/m³"), ("Plant product", f"{d['q'] * GPM:.1f} gpm · {d['q']:.1f} m³/h")])
        st.caption("Power = flow × pressure ÷ (1714 × pump × motor × VFD efficiency); specific energy per kgal of plant product.")
    with card("Pressure model", "ℹ️"):
        st.caption("Feed pressure = NDP + average osmotic pressure + permeate pressure + ½ × vessel pressure drop. NDP = flux ÷ (A × TCF × fouling factor). "
                   "Permeability A and element ΔP are type-typical unless the membrane is marked calibrated on the Library page.")


# =====================================================
# VIEW: WATER QUALITY
# =====================================================
def view_quality():
    page_title("✅ Treated Water Quality")
    d = design_calc()
    if not d:
        st.warning("Complete the RO Design page first.")
        return
    pt = post_treatment(d)
    with card("Product water", "💎"):
        tiles([("Product TDS", f"{d['tds_product']:.2f} mg/L"), ("Product pH", f"{d['product_ph']:.2f}"),
               ("Conductivity", f"{comp_cond(d['product']):.2f} µS/cm"), ("Product boron", f"{d['product']['boron']:.3f} mg/L"),
               ("Product silica", f"{d['product']['sio2']:.3f} mg/L"), ("Product CO₂", f"{d['product']['co2']:.2f} mg/L")])
        if pt["any"]:
            tiles([("After post-treatment: pH", f"{pt['ph']:.2f}"), ("TDS", f"{pt['tds']:.2f} mg/L"), ("LSI", f"{pt['lsi']:+.2f}")])
    with card("Water quality by stream (mg/L)", "📋"):
        show_df(quality_table(d), hide_index=True)
        st.caption("Permeate = salt passage × log-mean feed–concentrate concentration (passage grows with membrane age); CO₂ passes with a passage of 0.88.")
    with card("Stage concentrates", "🧱"):
        for e in d["pl"]:
            sub(f"Pass {e['n']}")
            rows = []
            for r, comp in zip(e["calc"]["rows"], e["stage_conc"]):
                rows.append({"Stage": r["stage"], "Concentrate flow (gpm)": round(r["conc"], 1), "TDS (mg/L)": round(comp_tds(comp), 1),
                             "Osmotic pressure (psi)": round(comp_osm_bar(comp, d["t"]) * PSI, 1)})
            show_df(pd.DataFrame(rows), hide_index=True)


# =====================================================
# VIEW: REPORT
# =====================================================
def render_ro_effluent(d):
    e = effluent_summary(d)
    q = e["q"]
    k = GPM if ss.get("flow_unit") == "gpm" else 1.0
    fu = "gpm" if ss.get("flow_unit") == "gpm" else "m³/h"
    target = _f("target_tds", 0.0)
    tds_cls = "" if target <= 0 else ("good" if q["prod"]["tds"] <= target else "warn")
    with card("Treated Water after RO (Product & Concentrate)", "💎"):
        sub("Flows")
        tiles([("Raw feed", f"{e['flow_raw'] * k:.2f} {fu}"), ("Product (permeate)", f"{e['flow_prod'] * k:.2f} {fu}"),
               ("Concentrate (reject)", f"{e['flow_conc'] * k:.2f} {fu}"), ("Overall recovery", f"{e['rec']:.1f} %")])
        sub("Product (effluent) quality")
        tiles([("Product TDS", f"{q['prod']['tds']:.2f} mg/L", tds_cls) if tds_cls else ("Product TDS", f"{q['prod']['tds']:.2f} mg/L"),
               ("pH", f"{q['prod']['ph']:.2f}"), ("Conductivity", f"{q['prod']['cond']:.2f} µS/cm"),
               ("Hardness", f"{q['prod']['hardness']:.2f} mg/L CaCO₃"), ("Alkalinity", f"{q['prod']['alk']:.2f} mg/L CaCO₃"),
               ("Boron", f"{e['prod']['boron']:.3f} mg/L"), ("Silica", f"{e['prod']['sio2']:.3f} mg/L"),
               ("CO₂", f"{e['prod']['co2']:.2f} mg/L"), ("TDS rejection", f"{e['tds_rej']:.2f} %")])
        if target > 0:
            st.caption(f"Target product TDS: {target:.1f} mg/L - " + ("met." if q["prod"]["tds"] <= target else "NOT met."))
        if e["post"]:
            sub("After post-treatment")
            pt = e["post"]
            tiles([("pH", f"{pt['ph']:.2f}"), ("TDS", f"{pt['tds']:.2f} mg/L"), ("Alkalinity", f"{pt['alk']:.1f} mg/L CaCO₃"),
                   ("Hardness", f"{pt['hardness']:.1f} mg/L CaCO₃"), ("LSI", f"{pt['lsi']:+.2f}")])
        sub("Concentrate (reject)")
        tiles([("TDS", f"{q['conc']['tds']:.1f} mg/L"), ("pH", f"{q['conc']['ph']:.2f}"), ("Conductivity", f"{q['conc']['cond']:.0f} µS/cm"),
               ("Osmotic pressure", f"{e['osm_conc_psi']:.1f} psi"), ("Concentration factor (pass 1)", f"{e['cf']:.2f}"),
               ("LSI", f"{e['lsi_conc']:+.2f}", "good" if e["lsi_conc"] <= 0 else "warn")]
              + [(f"{n} saturation", f"{v:.0f} %", "bad" if v > 100 else "good") for n, v in e["sat_conc"].items() if v >= 1])
        sub("Raw water vs RO product vs concentrate")
        post_col = "After post-treatment"
        table = []
        for r in effluent_rows(e):
            row = {"Parameter": r["param"], "Unit": r["unit"], "Raw water": fmt(r["raw"], 3), "RO product": fmt(r["prod"], 3),
                   "Rejection (%)": "-" if r["rej"] is None else fmt(r["rej"], 2)}
            if e["post"]:
                row[post_col] = "-" if r["post"] is None else fmt(r["post"], 3)
            row["Concentrate"] = fmt(r["conc"], 3)
            row["Conc. factor"] = "-" if r["factor"] is None else fmt(r["factor"], 2)
            table.append(row)
        show_df(pd.DataFrame(table), hide_index=True)
        st.caption("Product = salt passage × log-mean feed–concentrate concentration (passage grows with membrane age); concentrate = mass balance of the "
                   "stage concentrates (the pass-2 concentrate is added when it is not recycled). Rejection is against the raw water.")


def view_report():
    page_title("📄 Report")
    d = design_calc()
    checks = run_checks(d)
    with card("Get Report", "🖨"):
        status_banner(checks, "Design")
        c = st.columns([1.3, 1.3, 2])
        try:
            pdf = build_pdf_report()
            with c[0]:
                st.download_button("📄 Download PDF report", data=pdf, file_name=f"{_safe_name(ss.get('project_name', 'RO'))}_Report.pdf",
                                   mime="application/pdf", key="ui_report_pdf")
            with c[1]:
                if st.button("💾 Save PDF in project folder", key="ui_pdf_folder"):
                    try:
                        p = project_path().parent / f"{_safe_name(ss.get('project_name'))}_Report.pdf"
                        p.parent.mkdir(parents=True, exist_ok=True)
                        p.write_bytes(pdf)
                        st.success(f"Saved: {p}")
                    except OSError as e:
                        st.error(f"Could not save: {e}")
        except Exception as e:
            st.error(f"Could not build the PDF report: {e}")
    if d:
        render_ro_effluent(d)
    with card("Design cautions", "⚠️"):
        checklist(checks)
    if d:
        with card("Report contents", "📋"):
            tiles([("Project", ss.get("project_name", "")), ("Membrane", f"{d['m1']['vendor']} {d['m1']['model']}"),
                   ("Passes", d["passes"]), ("Product flow", f"{d['q']:.2f} m³/h"), ("Specific energy", f"{d['spec_kwh_kgal']:.2f} kWh/kgal")])


# =====================================================
# VIEW: LIBRARY
# =====================================================
def _editor(df, key, **kw):
    try:
        return st.data_editor(df, width="stretch", key=key, hide_index=True, **kw)
    except TypeError:
        return st.data_editor(df, use_container_width=True, key=key, hide_index=True, **kw)


def view_library():
    page_title("📚 Membrane Library")
    lib = load_library()
    st.warning("Your original 13 membranes keep their database values (**permeability a_w and element dP are type-typical**, ESPA2 MAX is calibrated to an IMSDesign run). "
               "The DuPont FilmTec, Nitto Hydranautics and LG Chem models added after them use the manufacturers' published **area, salt rejection and standard-test flow**; "
               "their **permeability is scaled from that test flow** to the ESPA2 MAX calibration and element dP is the generic calibration value. "
               "Check the notes column and enter datasheet / projection-software values before relying on the pressures. New vendors are added by typing a new vendor name.")
    with card("Membranes (add rows to add membranes / vendors)", "🧫"):
        edited = _editor(pd.DataFrame(lib["membranes"])[MEM_COLUMNS], "ui_mem_editor", num_rows="dynamic")
        st.caption("a_w = permeability (gfd/psi at 25 °C, new membrane) · dp_ref = element pressure drop at 50 gpm (psi) · max_pressure in psi.")
    with card("Vendor guidelines", "🏭"):
        vdf = pd.DataFrame([{"vendor": v, **p} for v, p in lib["vendors"].items()])
        vedit = _editor(vdf, "ui_vendor_editor", num_rows="dynamic")
        st.caption("Per vendor: max feed gpm and min concentrate gpm per vessel, max element / vessel ΔP (psi), max lead-element recovery (%), "
                   "feed temperature, pH range, free chlorine, SDI, and a flux scale (1.0 = the table below).")
    with card("Recommended maximum flux (gfd) by water type", "💧"):
        fdf = pd.DataFrame([{"water_type": w, "pass1_gfd": v[0], "pass2_gfd": v[1]} for w, v in lib["flux"].items()])
        fedit = _editor(fdf, "ui_flux_editor")
    with card("Antiscalants", "🧴"):
        aedit = _editor(pd.DataFrame(lib["antiscalants"]), "ui_as_editor", num_rows="dynamic")
    c = st.columns(4)
    with c[0]:
        if st.button("💾 Save library", key="ui_lib_save"):
            try:
                mems = [_clean_membrane(r) for r in edited.to_dict("records") if str(r.get("vendor") or "").strip() and str(r.get("model") or "").strip()]
                vendors = {}
                for r in vedit.to_dict("records"):
                    name = str(r.get("vendor") or "").strip()
                    if name:
                        full = dict(VENDOR_DEFAULTS)
                        for k in VENDOR_DEFAULTS:
                            if k in r and r[k] == r[k] and r[k] is not None:
                                full[k] = r[k]
                        vendors[name] = full
                flux = {str(r["water_type"]): [float(r["pass1_gfd"]), float(r["pass2_gfd"])] for r in fedit.to_dict("records") if r.get("water_type")}
                anti = [{"product": str(r["product"]), "vendor": str(r.get("vendor") or ""), "base_dose": float(r.get("base_dose") or 3.0),
                         "application": str(r.get("application") or "")} for r in aedit.to_dict("records") if r.get("product")]
                save_library(mems, vendors, anti, flux)
                st.success(f"Library saved ({len(mems)} membranes).")
            except Exception as e:
                st.error(f"Could not save: {e}")
    with c[1]:
        if st.button("↩ Reset to built-in", key="ui_lib_reset"):
            try:
                LIB_FILE.unlink()
            except OSError:
                pass
            st.success("Built-in library restored - reload the page.")
    with c[2]:
        st.download_button("⬇ Export library", data=json.dumps({**lib, "builtin_ver": BUILTIN_VER}, indent=2), file_name="membrane_library.json", mime="application/json", key="ui_lib_dl")
    with c[3]:
        up = st.file_uploader("Import library (.json)", type=["json"], key="ui_lib_up", label_visibility="collapsed")
        if up is not None and st.button("Import", key="ui_lib_import"):
            try:
                dd = json.loads(up.getvalue().decode("utf-8"))
                save_library(dd.get("membranes", []), dd.get("vendors", {}), dd.get("antiscalants", []), dd.get("flux", {}), ver=int(dd.get("builtin_ver", 1)))
                st.success("Library imported - reload the page.")
            except Exception as e:
                st.error(f"Invalid library file: {e}")


# =====================================================
# DISPATCH
# =====================================================
{"Projects": view_projects, "Feed Water": view_feed, "RO Design": view_design, "Chemicals": view_chem,
 "Hydraulics & Power": view_hyd, "Water Quality": view_quality, "Report": view_report, "Library": view_library}[main]()

# =====================================================
# AUTO-SAVE + HEADER
# =====================================================
save_clicked = ss.pop("_save_clicked", False)
autosave_disk = ss.get("autosave_disk", True)
body_hash = hashlib.md5(json.dumps(collect_project(), sort_keys=True, default=str).encode()).hexdigest()
target = str(project_path())
if save_clicked or (autosave_disk and (body_hash != ss.get("_last_hash") or target != ss.get("_last_path"))):
    if save_to_disk() is not None:
        ss["_last_hash"] = body_hash

if ss.get("_disk_error"):
    status_txt, chip_cls = "⚠ not saved to folder", "chip"
else:
    status_txt = f"✅ Auto-saved {ss['_last_saved_at']}" if ss.get("_last_saved_at") else "Auto-save ready"
    chip_cls = "chip ok"
try:
    _d = design_calc()
    _lvl = overall(run_checks(_d)) if _d else None
except Exception:
    _lvl = None
_proj_txt = hesc(str(ss.get("project_name", ""))) if ss.get("_last_saved_at") else "not saved"
hdr_ph.markdown(
    f'<div class="mdw"><div class="hdr">{pond_logo_svg(68)}<div><div class="hdr-title3">HSKH RO Calculator</div>'
    f'<div class="hdr-sub3">RO design, membranes, chemicals and power &nbsp;|&nbsp; Project: <b>{_proj_txt}</b></div></div></div></div>',
    unsafe_allow_html=True)

_lvl_txt = {"ok": "✅ Design OK", "warn": "⚠ Check cautions", "bad": "❌ Red cautions"}.get(_lvl, "")
side_status.markdown(
    f'<div class="mdw"><div class="sb-status"><b>{hesc(str(ss.get("project_name", "")))}</b><br>{status_txt}'
    f'{"<br>" + _lvl_txt if _lvl_txt else ""}</div></div>', unsafe_allow_html=True)''',
    "edi": r'''"""
HSKH EDI Calculator
Multi-vendor EDI / CEDI module selection, power and product-quality estimator (modelled on the IONPURE IP-PRO workflow).

Run:  streamlit run hskh_edi_calculator.py

Library: Ionpure MX / LX / VNX modules come from your original EDI code (flows, voltage, current, FCE limit);
VNX55EP-2 is calibrated to an IP-PRO v5.6 run.  SnowPure / Veolia / MEGA / Custom hold TEMPLATE values (typical class
values, NOT datasheet data) - enter the real datasheet numbers on the Library page before using results for design.
"""
import base64
import hashlib
import json
import math
import re
from contextlib import contextmanager
from datetime import datetime
from html import escape as hesc
from io import BytesIO
from math import log10
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
import streamlit as st
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

APP_TITLE = "HSKH EDI Calculator"

st.set_page_config(page_title=APP_TITLE, page_icon="⚡", layout="wide", initial_sidebar_state="collapsed")
ss = st.session_state

# =====================================================
# SETTINGS
# =====================================================
APP_WIDTH_VW = 60
PROJECT_DIR = Path(__file__).resolve().parent / "HSKH_EDI_Projects"
PROJECT_EXT = ".edi"
LIB_FILE = PROJECT_DIR / "module_library.json"
AUTOLOAD_LAST = True
NO_SAVE_PREFIX = ("_", "ui_", "FormSubmitter", "nav", "w_")
MAIN_TABS = ["📁 Projects", "💧 Feed Water", "🧩 Module Selection", "⚡ Power", "📊 Output", "📄 Report", "📚 Library"]
APPLICATIONS = ["Power", "Pharmaceutical", "Microelectronics", "General Industrial", "Laboratory"]
CURRENT_EFFICIENCIES = [5.0, 7.5, 10.0, 12.5, 15.0, 20.0]

# >>> PURE-START  (no Streamlit calls below this line until PURE-END; tested on its own)
# =====================================================
# CONSTANTS
# =====================================================
FARADAY = 96485.0
EQ_CACO3 = 50.04
FCE_CO2 = 2.8             # uS/cm per ppm CO2 - from your original code; reproduces the IP-PRO FCE (17.49) of the sample
FCE_SIO2 = 0.0            # uS/cm per ppm SiO2 - your original FCE ignores silica (set about 1.9 to include it)
TEA_CO2_EXTRA = 2.8       # ppm CaCO3 per ppm CO2 added to TEA on top of CO2 as CaCO3 (empirical: IP-PRO TEA = 14.6 for the sample)
TEA_MULT = 1.0            # multiplier on the calculated TEA (calibration knob)
WATER_COND = 0.0397       # uS/cm, water term in the product conductivity (calibrated: IP-PRO sample = 16.8 MOhm-cm)
ULTRAPURE_COND = 0.055    # uS/cm, theoretical conductivity of ultrapure water at 25 C (resistivity cap 18.2)
V_TEMP_COEF = 0.0         # fractional change of the DC voltage per degC (0 = fixed; IP-PRO behaviour with temperature not verified)
V_REF_TEMP = 42.0         # degC at which the module voltages were taken (IP-PRO sample)
DP_EXPONENT = 1.4         # dilute pressure drop ~ flow^1.4
GPM = 4.4029              # m3/h -> gpm
BAR_PSI = 14.5038

# key, label, molar mass, charge, equivalent conductance (S cm2/eq, 25 C)
CATIONS = [("nh4", "NH4", 18.039, 1, 73.5), ("k", "K", 39.098, 1, 73.5), ("na", "Na", 22.990, 1, 50.1),
           ("mg", "Mg", 24.305, 2, 53.1), ("ca", "Ca", 40.078, 2, 59.5), ("sr", "Sr", 87.62, 2, 59.4),
           ("ba", "Ba", 137.327, 2, 63.6), ("fe", "Fe", 55.845, 2, 54.0), ("cu", "Cu", 63.546, 2, 53.6),
           ("al", "Al", 26.982, 3, 61.0), ("mn", "Mn", 54.938, 2, 53.5)]
ANIONS = [("co3", "CO3", 60.009, 2, 69.3), ("hco3", "HCO3", 61.017, 1, 44.5), ("no3", "NO3", 62.005, 1, 71.4),
          ("cl", "Cl", 35.453, 1, 76.3), ("f", "F", 18.998, 1, 54.4), ("so4", "SO4", 96.060, 2, 80.0),
          ("br", "Br", 79.904, 1, 78.1)]

FEED_EXAMPLE = {"na": 3.13, "k": 0.1, "hco3": 8.24, "co3": 0.02, "no3": 0.02, "cl": 0.01, "so4": 0.01,
                "sio2": 0.01, "co2": 1.53, "ph": 6.99, "temp_c": 42.0, "project_name": "NTPC (IP-PRO example)",
                "application": "Power", "vendor": "Ionpure", "mod_family": "VNX: High Flow CEDI",
                "mod_pfamily": "VNX-EP", "mod_name": "VNX55EP-2", "sel_mode": "User selected",
                "n_modules": 4, "product_flow": 46.0, "recovery_pct": 95.0, "cur_eff": 10.0}


# =====================================================
# HELPERS
# =====================================================
def fmt(v, d=1, unit=""):
    try:
        s = f"{float(v):,.{d}f}"
    except (TypeError, ValueError):
        s = str(v)
    return f"{s} {unit}".strip()


_ASCII = {"³": "3", "²": "2", "µ": "u", "≤": "<=", "≥": ">=", "×": "x", "–": "-", "—": "-", "·": "-", "°": " deg ",
          "₂": "2", "₃": "3", "₄": "4", "→": "->", "⁻": "-", "÷": "/", "≈": "~", "Ω": "ohm"}


def ascii_txt(s):
    s = str(s)
    for a, b in _ASCII.items():
        s = s.replace(a, b)
    return re.sub(r"[^\x20-\x7E]", "", s)


def f_to_c(f):
    return (f - 32) / 1.8


def c_to_f(c):
    return c * 1.8 + 32


# =====================================================
# MODULE LIBRARY  (built-in + editable JSON on the Library page)
# =====================================================
MOD_DEFAULTS = {
    "flow_nominal": 2.0, "flow_min": 1.0, "flow_max": 3.0, "max_recovery": 90.0, "leak_ion": 0.005, "leak_silica": 0.05,
    "leak_boron": 0.5, "dp_ref": 1.5, "q_ref": 2.0, "dp_max": 3.0, "fce_max": 30.0, "hardness_max": 1.0,
    "co2_max": 10.0, "silica_max": 1.0, "toc_max": 0.5, "ph_min": 4.0, "ph_max": 11.0, "temp_min": 5.0,
    "temp_max": 45.0, "metals_max": 0.01, "hws": False, "i_max": 6.0, "n_eff": 105.0, "voltage": 150.0,
}
MOD_TEXT = ["vendor", "family", "product_family", "module", "source", "notes"]
LIB_COLUMNS = ["vendor", "family", "product_family", "module"] + list(MOD_DEFAULTS) + ["source", "notes"]


def builtin_profiles():
    return {
        "Ionpure": {"basis": "FCE", "psu_eff": 0.93, "psu_name": "DC3 power controller (93 % efficiency)",
                    "hws_option": True,
                    "note": "Feed limits are checked against the Feedwater Conductivity Equivalent (FCE). "
                            "Hot water sanitation (HWS) needs an HWS-rated module."},
        "SnowPure": {"basis": "Conductivity", "psu_eff": 0.90, "psu_name": "DC power supply (90 % assumed)",
                     "hws_option": False,
                     "note": "Feed limits are checked against the feed conductivity at 25 C (including CO2 / silica as "
                             "stated in the module datasheet)."},
        "Veolia": {"basis": "FCE", "psu_eff": 0.90, "psu_name": "DC rectifier (90 % assumed)", "hws_option": True,
                   "note": "Feed limits are checked against the FCE. Confirm the module's sanitation options."},
        "MEGA": {"basis": "Conductivity", "psu_eff": 0.90, "psu_name": "DC rectifier (90 % assumed)",
                 "hws_option": False,
                 "note": "Feed limits are checked against the feed conductivity at 25 C."},
        "Custom": {"basis": "FCE", "psu_eff": 0.90, "psu_name": "DC rectifier (90 % assumed)", "hws_option": False,
                   "note": "User-defined vendor: add your modules on the Library page."},
    }


# Ionpure modules from your original EDI code: name, family, product family, nominal flow, max flow (m3/h),
# voltage (V), current (A), FCE limit (uS/cm).  (VNX55EP is replaced by the calibrated VNX55EP-2 below.)
LEGACY_IONPURE = [
    ("MX13", "MX series", "MX", 0.5, 0.8, 100, 1.5, 20), ("MX25", "MX series", "MX", 1.2, 2.0, 120, 2.0, 20),
    ("MX45", "MX series", "MX", 2.5, 4.0, 160, 3.0, 20), ("MX80", "MX series", "MX", 4.0, 6.0, 200, 4.0, 20),
    ("LXM04Z", "LX series", "LX-Z", 2.0, 3.0, 120, 2.0, 20), ("LXM10Z", "LX series", "LX-Z", 5.0, 8.0, 180, 3.0, 20),
    ("LXM18Z", "LX series", "LX-Z", 8.0, 12.0, 220, 4.0, 20), ("LXM24Z", "LX series", "LX-Z", 10.0, 15.0, 250, 5.0, 20),
    ("LXM45Z", "LX series", "LX-Z", 15.0, 20.0, 350, 8.0, 20), ("LXM10X", "LX series", "LX-X", 5.0, 8.0, 180, 3.0, 20),
    ("LXM18X", "LX series", "LX-X", 8.0, 12.0, 220, 4.0, 20), ("LXM45X", "LX series", "LX-X", 15.0, 20.0, 350, 8.0, 20),
    ("VNX15CDIT", "VNX: High Flow CEDI", "VNX-CDIT", 3.0, 4.5, 180, 3.0, 20),
    ("VNX30CDIT", "VNX: High Flow CEDI", "VNX-CDIT", 6.0, 9.0, 220, 4.0, 20),
    ("VNX28EP", "VNX: High Flow CEDI", "VNX-EP", 5.0, 8.0, 220, 4.0, 20),
    ("VNX55E", "VNX: High Flow CEDI", "VNX-E", 11.4, 17.0, 350, 7.0, 10),
    ("VNX55EX", "VNX: High Flow CEDI", "VNX-EX", 11.4, 17.0, 350, 7.0, 10),
    ("VNX55HH", "VNX: High Flow CEDI", "VNX-HH", 11.4, 17.0, 350, 7.0, 20),
    ("VNX23ULTRA", "VNX: High Flow CEDI", "VNX-ULTRA", 5.0, 8.0, 220, 4.0, 10),
    ("VNX55ULTRA", "VNX: High Flow CEDI", "VNX-ULTRA", 11.4, 17.0, 350, 7.0, 10),
    ("VNX-MINI", "VNX: High Flow CEDI", "VNX-MINI / MAX", 12.0, 17.9, 350, 7.5, 20),
    ("VNX-MAX", "VNX: High Flow CEDI", "VNX-MINI / MAX", 15.0, 22.7, 400, 8.5, 20),
]


def _legacy_module(name, fam, pfam, q_nom, q_max, volt, cur, fce):
    leak = 0.0035
    i_typ = cur * (5.9 / 8.8)     # IP-PRO start-up current of VNX55EP-2 is 5.9 A against 8.8 A in your database
    n_eff = (q_nom / 3600) * (14.6 / EQ_CACO3 * (1 - leak)) * FARADAY / (0.10 * i_typ)
    m = dict(MOD_DEFAULTS)
    m.update(vendor="Ionpure", family=fam, product_family=pfam, module=name, flow_nominal=q_nom,
             flow_min=round(q_nom * 0.5, 2), flow_max=q_max, max_recovery=95.0, leak_ion=leak, dp_ref=1.5,
             q_ref=q_nom, dp_max=3.0, fce_max=float(fce), i_max=float(cur), n_eff=round(n_eff, 1),
             voltage=float(volt),
             source="Imported from your original EDI code (flows, voltage, current, FCE limit). Minimum flow = 50 % of "
                    "nominal; n_eff is a derived assumption - verify with the datasheet.", notes="")
    return m


def builtin_modules():
    mods = [dict(vendor="Ionpure", family="VNX: High Flow CEDI", product_family="VNX-EP", module="VNX55EP-2",
                 flow_nominal=11.4, flow_min=5.7, flow_max=17.0, max_recovery=95.0, leak_ion=0.003405,
                 leak_silica=0.0381, leak_boron=0.5, dp_ref=1.75, q_ref=11.5, dp_max=3.0, fce_max=20.0,
                 hardness_max=1.0, co2_max=10.0, silica_max=1.0, toc_max=0.5, ph_min=4.0, ph_max=11.0,
                 temp_min=5.0, temp_max=45.0, metals_max=0.01, hws=False, i_max=8.8, n_eff=151.9, voltage=78.0,
                 source="Calibrated to an IP-PRO v5.6 run (4 modules, 46 m3/h, 78 V, 5.9 A). Flows, FCE limit and "
                        "max current from your original database; other limits indicative.", notes="")]
    mods += [_legacy_module(*row) for row in LEGACY_IONPURE]
    classes = {"S": dict(flow_nominal=2.0, flow_min=1.0, flow_max=3.0, q_ref=2.0, dp_ref=1.3, i_max=4.0, n_eff=100.0, voltage=120.0),
               "M": dict(flow_nominal=5.0, flow_min=3.0, flow_max=7.0, q_ref=5.0, dp_ref=1.5, i_max=6.0, n_eff=105.0, voltage=180.0),
               "L": dict(flow_nominal=10.0, flow_min=6.0, flow_max=12.5, q_ref=10.0, dp_ref=1.7, i_max=8.0, n_eff=108.0, voltage=250.0)}
    vendors = {"SnowPure": dict(fce_max=30.0, hardness_max=1.0, max_recovery=95.0, leak_ion=0.004, hws=False),
               "Veolia": dict(fce_max=40.0, hardness_max=1.0, max_recovery=93.0, leak_ion=0.0035, hws=True),
               "MEGA": dict(fce_max=20.0, hardness_max=0.5, max_recovery=90.0, leak_ion=0.005, hws=False),
               "Custom": dict(fce_max=30.0, hardness_max=1.0, max_recovery=90.0, leak_ion=0.005, hws=False)}
    for vendor, vp in vendors.items():
        for cls, cp in classes.items():
            m = dict(MOD_DEFAULTS)
            m.update(cp)
            m.update(vp)
            m.update(vendor=vendor, family="Template series", product_family="Standard", module=f"Template {cls}",
                     source="TEMPLATE - typical class values, not datasheet data. Replace on the Library page.",
                     notes="")
            mods.append(m)
    return mods


def _clean_module(m):
    out = {}
    for k in MOD_TEXT:
        out[k] = str(m.get(k, "") if m.get(k) is not None else "")
    for k, d in MOD_DEFAULTS.items():
        v = m.get(k, d)
        if isinstance(d, bool):
            out[k] = bool(v) if v == v else d
        else:
            try:
                out[k] = float(v) if v == v and v is not None else float(d)
            except (TypeError, ValueError):
                out[k] = float(d)
    return out


def load_library():
    mods, profs = builtin_modules(), builtin_profiles()
    try:
        if LIB_FILE.exists():
            d = json.loads(LIB_FILE.read_text(encoding="utf-8"))
            if d.get("modules"):
                mods = d["modules"]
            if d.get("profiles"):
                profs = {**profs, **d["profiles"]}
    except Exception:
        pass
    mods = [_clean_module(m) for m in mods if m.get("vendor") and m.get("module")]
    return {"modules": mods, "profiles": profs}


def save_library(mods, profiles):
    PROJECT_DIR.mkdir(parents=True, exist_ok=True)
    LIB_FILE.write_text(json.dumps({"modules": mods, "profiles": profiles}, indent=2), encoding="utf-8")


def vendor_profile(vendor):
    p = load_library()["profiles"].get(vendor)
    base = {"basis": "FCE", "psu_eff": 0.90, "psu_name": "DC rectifier (90 % assumed)", "hws_option": False, "note": ""}
    if p:
        base.update(p)
    return base


def selected_module():
    g = ss.get
    for m in load_library()["modules"]:
        if m["vendor"] == g("vendor") and m["module"] == g("mod_name"):
            return m
    return None


LEGACY_MAP = {"edi_flow": "product_flow", "edi_temp": "temp_c", "edi_module": "mod_name", "edi_qty": "n_modules",
              "customer": "pi_client", "project_no": "pi_number", "revision": "pi_revision"}


def upgrade_legacy(data):
    """Convert a project file saved by your original EDI app (.edi with edi_* keys) to this app's keys."""
    if "edi_flow" in data and "product_flow" not in data:
        out = {new: data[old] for old, new in LEGACY_MAP.items() if old in data and data[old] not in ("", None)}
        for m in load_library()["modules"]:
            if m["module"] == out.get("mod_name"):
                out.update(vendor=m["vendor"], mod_family=m["family"], mod_pfamily=m["product_family"])
                break
        out.setdefault("vendor", "Ionpure")
        out["sel_mode"] = "User selected"
        return out
    return data


# =====================================================
# FEED WATER
# =====================================================
def pk1(t_c):
    t = t_c + 273.15
    return 3404.71 / t + 0.032786 * t - 14.8435


def co2_from_ph(hco3_mgl, ph, t_c):
    return hco3_mgl / 1000 / 61.017 * 10 ** (pk1(t_c) - ph) * 44.009 * 1000


def ph_from_co2(hco3_mgl, co2_mgl, t_c):
    if hco3_mgl <= 0 or co2_mgl <= 0:
        return None
    return pk1(t_c) + log10((hco3_mgl / 61.017) / (co2_mgl / 44.009))


def _f(key, default=0.0):
    try:
        v = ss.get(key, default)
        return float(v) if v is not None else float(default)
    except (TypeError, ValueError):
        return float(default)


def feed_analysis():
    t = _f("temp_c", 25.0)
    ph = _f("ph", 7.0)
    rows, cond, cat_c, an_c, vals = [], 0.0, 0.0, 0.0, {}
    for kind, table in (("cation", CATIONS), ("anion", ANIONS)):
        for key, label, mw, z, lam in table:
            ppm = _f(key)
            meq = ppm * z / mw
            caco3 = meq * EQ_CACO3
            cond += meq * lam
            if kind == "cation":
                cat_c += caco3
            else:
                an_c += caco3
            vals[key] = ppm
            rows.append({"key": key, "ion": label, "kind": kind, "ppm": ppm, "caco3": caco3, "meq": meq,
                         "z": z, "mw": mw, "lam": lam})
    h_meq, oh_meq = 1000 * 10 ** (-ph), 1000 * 10 ** (ph - 14.0)
    cond += h_meq * 349.8 + oh_meq * 198.6
    sio2, h2s, toc, boron = _f("sio2"), _f("h2s"), _f("toc"), _f("boron")
    co2 = co2_from_ph(vals["hco3"], ph, t) if ss.get("calc_co2", False) else _f("co2")
    fce = cond + FCE_CO2 * co2 + FCE_SIO2 * sio2
    tea = (an_c + co2 * (EQ_CACO3 / 22.0045 + TEA_CO2_EXTRA) + sio2 * EQ_CACO3 / 60.084 + h2s * EQ_CACO3 / 34.08) * TEA_MULT
    hardness = sum(r["caco3"] for r in rows if r["key"] in ("ca", "mg", "sr", "ba"))
    metals = vals["fe"] + vals["mn"] + vals["cu"] + vals["al"]
    cbe = (cat_c - an_c) / (cat_c + an_c) * 100 if (cat_c + an_c) > 0 else 0.0
    return {"rows": rows, "vals": vals, "cond25": cond, "fce": fce, "tea": tea, "hardness": hardness,
            "metals": metals, "cat_caco3": cat_c, "an_caco3": an_c, "cbe": cbe, "co2": co2, "sio2": sio2,
            "h2s": h2s, "toc": toc, "boron": boron, "ph": ph, "temp_c": t,
            "ph_calc": ph_from_co2(vals["hco3"], co2, t), "hws": ss.get("hws", "No")}


# =====================================================
# SYSTEM / POWER / PRODUCT
# =====================================================
def system_calc(feed, mod):
    g = ss.get
    q = max(_f("product_flow"), 0.0)
    if not mod:
        return {"ok": False, "q_prod": q, "n": 0, "q_mod": 0.0}
    prof = vendor_profile(mod["vendor"])
    auto = str(g("sel_mode", "User selected")).startswith("Auto")
    n = max(math.ceil(q / mod["flow_max"] - 1e-9), 1) if auto else max(int(_f("n_modules", 1)), 1)
    q_mod = q / n
    rec = min(max(_f("recovery_pct", mod["max_recovery"]), 1.0), 100.0)
    q_feed = q / (rec / 100)
    dp = mod["dp_ref"] * (q_mod / mod["q_ref"]) ** DP_EXPONENT if mod["q_ref"] > 0 and q_mod > 0 else 0.0
    eta = max(_f("cur_eff", 10.0), 0.1) / 100
    removed_eq = feed["tea"] / EQ_CACO3 * (1 - mod["leak_ion"])          # eq/m3 removed per m3 of product
    i_calc = (q_mod / 3600) * removed_eq * FARADAY / (eta * mod["n_eff"]) if mod["n_eff"] > 0 else 0.0
    manual = str(g("cur_mode", "")).startswith("Manual")
    i_used = _f("cur_manual") if manual else i_calc
    volt = mod["voltage"] * math.exp(-V_TEMP_COEF * (feed["temp_c"] - V_REF_TEMP))   # same voltage for any current (as IP-PRO)
    dc_kw = volt * i_used / 1000
    ac_kw = dc_kw / prof["psu_eff"] if prof["psu_eff"] > 0 else 0.0
    return {"ok": True, "q_prod": q, "n": n, "q_mod": q_mod, "auto": auto, "rec": rec, "q_feed": q_feed,
            "q_reject": q_feed - q, "dp": dp, "eta": eta, "i_calc": i_calc, "i_used": i_used, "manual": manual,
            "volt": volt, "dc_kw": dc_kw, "ac_kw": ac_kw, "ac_total_kwh_day": ac_kw * n * 24,
            "dc_kwh_m3": dc_kw / q_mod if q_mod > 0 else 0.0, "psu_eff": prof["psu_eff"],
            "psu_name": prof["psu_name"], "salt_rejection": (1 - mod["leak_ion"]) * 100}


def product_quality(feed, mod):
    if not mod:
        return {"rows": [], "cond": 0.0, "resistivity": 0.0}
    rows, k_ions = [], 0.0
    for r in feed["rows"]:
        if r["ppm"] <= 0:
            continue
        ppb = r["ppm"] * 1000 * mod["leak_ion"]
        k_ions += ppb / 1000 * r["z"] / r["mw"] * r["lam"]          # ppb -> mg/L -> meq/L -> uS/cm
        rows.append((r["ion"], r["kind"], r["ppm"] * 1000, ppb))
    for label, val_ppb, leak in (("SiO2", feed["sio2"] * 1000, mod["leak_silica"]),
                                 ("B", feed["boron"], mod["leak_boron"]),
                                 ("CO2", feed["co2"] * 1000, mod["leak_ion"])):
        if val_ppb > 0:
            rows.append((label, "other", val_ppb, val_ppb * leak))
    cond = max(math.sqrt(k_ions ** 2 + WATER_COND ** 2), ULTRAPURE_COND)
    return {"rows": rows, "cond": cond, "resistivity": 1 / cond if cond > 0 else 0.0, "k_ions": k_ions}


def effluent_water(feed, mod, sysd, prod):
    """Treated water after EDI: flows, feed vs product by species (with removal) and a mass-balance estimate of the
    reject (concentrate): whatever is removed from the dilute stream leaves in the reject."""
    if not mod or not sysd.get("ok"):
        return {"ok": False}
    qf, qp, qr = sysd["q_feed"], sysd["q_prod"], sysd["q_reject"]
    rows = [{"species": r[0], "kind": r[1], "feed_ppb": r[2], "prod_ppb": r[3],
             "removal": (1 - r[3] / r[2]) * 100 if r[2] > 0 else None} for r in prod["rows"]]
    reject_rows, reject_cond = [], 0.0
    if qr > 1e-9:
        for r in rows:
            c_rej = (qf * r["feed_ppb"] - qp * r["prod_ppb"]) / qr          # ppb in the reject
            reject_rows.append({"species": r["species"], "feed_mgl": r["feed_ppb"] / 1000, "reject_mgl": c_rej / 1000,
                                "factor": c_rej / r["feed_ppb"] if r["feed_ppb"] > 0 else None})
        for ion in feed["rows"]:
            if ion["ppm"] > 0:
                c_rej_ppm = (qf * ion["ppm"] - qp * ion["ppm"] * mod["leak_ion"]) / qr
                reject_cond += c_rej_ppm * ion["z"] / ion["mw"] * ion["lam"]      # mg/L -> meq/L -> uS/cm
    return {"ok": True, "q_feed": qf, "q_prod": qp, "q_reject": qr, "rec": sysd["rec"], "rows": rows,
            "reject_rows": reject_rows, "reject_cond": reject_cond,
            "prod_ions_ppb": sum(r["prod_ppb"] for r in rows if r["kind"] in ("cation", "anion")),
            "feed_ions_ppm": sum(r["feed_ppb"] for r in rows if r["kind"] in ("cation", "anion")) / 1000}


def run_checks(feed, mod, sysd):
    """List of {level: ok|warn|bad, text}. 'bad' (red) invalidates the projection."""
    checks = []

    def add(level, text):
        checks.append({"level": level, "text": text})

    if not mod:
        add("bad", "No module is selected.")
        return checks
    prof = vendor_profile(mod["vendor"])
    q, n, qm, name = sysd["q_prod"], sysd["n"], sysd["q_mod"], mod["module"]
    lo, hi = mod["flow_min"], mod["flow_max"]

    # ---- flow per module ----
    if q <= 0:
        add("bad", "Enter the product flow rate.")
    else:
        n_min = math.ceil(q / hi - 1e-9)
        n_max = math.floor(q / lo + 1e-9) if lo > 0 else 10 ** 6
        if qm < lo - 1e-9:
            add("bad", f"INSUFFICIENT FLOW PER MODULE: {qm:.2f} m³/h per module is below the minimum of {lo:.2f} m³/h "
                       f"for {name}. Use at most {max(n_max, 0)} module(s) for {q:.1f} m³/h"
                       f"{' (this module cannot treat this flow - choose a smaller module)' if n_max < 1 else ''}.")
        elif qm > hi + 1e-9:
            add("bad", f"FLOW PER MODULE TOO HIGH: {qm:.2f} m³/h per module is above the maximum of {hi:.2f} m³/h "
                       f"for {name}. Use at least {n_min} modules.")
        elif qm < lo * 1.1 or qm > hi * 0.95:
            add("warn", f"Flow per module {qm:.2f} m³/h is close to the {lo:.2f}-{hi:.2f} m³/h limit "
                        f"(possible: {n_min}-{n_max} modules).")
        elif mod["flow_nominal"] > 0 and qm > mod["flow_nominal"] * 1.05:
            add("warn", f"Flow per module {qm:.2f} m³/h is above the nominal flow of {mod['flow_nominal']:.1f} m³/h "
                        f"(maximum {hi:.1f} m³/h).")
        else:
            add("ok", f"Flow per module {qm:.2f} m³/h is within {lo:.2f}-{hi:.2f} m³/h (possible: {n_min}-{n_max} modules).")

    # ---- feed limits ----
    def limit(level_val, lim, text_ok, text_bad, soft=0.9):
        if lim <= 0:
            return
        if level_val > lim:
            add("bad", text_bad)
        elif level_val > lim * soft:
            add("warn", text_ok + " (above 90 % of the limit)")
        else:
            add("ok", text_ok)

    basis = prof["basis"]
    val = feed["fce"] if basis == "FCE" else feed["cond25"]
    limit(val, mod["fce_max"], f"Feed {basis} {val:.2f} µS/cm is within the {mod['fce_max']:.0f} µS/cm limit.",
          f"FEED {basis} TOO HIGH: {val:.2f} µS/cm exceeds the {mod['fce_max']:.0f} µS/cm limit of {name}. "
          f"Add RO / pre-treatment.")
    limit(feed["hardness"], mod["hardness_max"], f"Hardness {feed['hardness']:.2f} ppm CaCO₃ is within the "
          f"{mod['hardness_max']:.2f} ppm limit.", f"HARDNESS TOO HIGH: {feed['hardness']:.2f} ppm CaCO₃ exceeds "
          f"{mod['hardness_max']:.2f} ppm (scaling risk).")
    limit(feed["co2"], mod["co2_max"], f"CO₂ {feed['co2']:.2f} ppm is within the {mod['co2_max']:.1f} ppm limit.",
          f"CO₂ TOO HIGH: {feed['co2']:.2f} ppm exceeds {mod['co2_max']:.1f} ppm.")
    limit(feed["sio2"], mod["silica_max"], f"Silica {feed['sio2']:.3f} ppm is within the {mod['silica_max']:.2f} ppm limit.",
          f"SILICA TOO HIGH: {feed['sio2']:.3f} ppm exceeds {mod['silica_max']:.2f} ppm.")
    limit(feed["toc"], mod["toc_max"], f"TOC {feed['toc']:.2f} ppm is within the {mod['toc_max']:.2f} ppm limit.",
          f"TOC TOO HIGH: {feed['toc']:.2f} ppm exceeds {mod['toc_max']:.2f} ppm.")
    limit(feed["metals"], mod["metals_max"], f"Fe+Mn+Cu+Al {feed['metals']:.3f} ppm is within the "
          f"{mod['metals_max']:.3f} ppm limit.", f"METALS TOO HIGH: Fe+Mn+Cu+Al {feed['metals']:.3f} ppm exceeds "
          f"{mod['metals_max']:.3f} ppm.")
    if feed["ph"] < mod["ph_min"] or feed["ph"] > mod["ph_max"]:
        add("bad", f"FEED pH {feed['ph']:.2f} is outside the {mod['ph_min']:.1f}-{mod['ph_max']:.1f} range.")
    else:
        add("ok", f"Feed pH {feed['ph']:.2f} is within {mod['ph_min']:.1f}-{mod['ph_max']:.1f}.")
    if feed["temp_c"] < mod["temp_min"] or feed["temp_c"] > mod["temp_max"]:
        add("bad", f"FEED TEMPERATURE {feed['temp_c']:.1f} °C is outside the {mod['temp_min']:.0f}-{mod['temp_max']:.0f} °C range.")
    else:
        add("ok", f"Feed temperature {feed['temp_c']:.1f} °C is within {mod['temp_min']:.0f}-{mod['temp_max']:.0f} °C.")
    if prof["hws_option"] and str(feed.get("hws", "No")) == "Yes" and not mod["hws"]:
        add("bad", f"{name} is not rated for hot water sanitation (HWS) - choose an HWS module or set HWS to No.")

    # ---- recovery, pressure drop ----
    if sysd["rec"] > mod["max_recovery"] + 1e-9:
        add("bad", f"RECOVERY {sysd['rec']:.1f} % exceeds the {mod['max_recovery']:.1f} % maximum of {name}.")
    else:
        add("ok", f"Recovery {sysd['rec']:.1f} % is within the {mod['max_recovery']:.1f} % maximum.")
    if sysd["dp"] > mod["dp_max"] + 1e-9:
        add("bad", f"DILUTE PRESSURE DROP {sysd['dp']:.2f} bar exceeds the {mod['dp_max']:.2f} bar maximum.")
    elif sysd["dp"] > 0:
        add("ok", f"Dilute pressure drop {sysd['dp']:.2f} bar is within the {mod['dp_max']:.2f} bar maximum.")

    # ---- current ----
    if sysd["i_calc"] > mod["i_max"] + 1e-9:
        add("bad", f"REQUIRED START-UP CURRENT {sysd['i_calc']:.2f} A per module exceeds the {mod['i_max']:.1f} A "
                   f"maximum - add modules or reduce the feed load.")
    if sysd["manual"]:
        if sysd["i_used"] > mod["i_max"] + 1e-9:
            add("bad", f"MANUAL CURRENT {sysd['i_used']:.2f} A exceeds the {mod['i_max']:.1f} A module maximum.")
        elif sysd["i_used"] < sysd["i_calc"] * 0.9:
            add("warn", f"Manual current {sysd['i_used']:.2f} A is below the calculated start-up current "
                        f"{sysd['i_calc']:.2f} A - product quality may not be met.")
        else:
            add("ok", f"Manual current {sysd['i_used']:.2f} A is within the module limit and not below the calculated value.")
    elif sysd["i_calc"] <= mod["i_max"]:
        add("ok", f"Calculated start-up current {sysd['i_calc']:.2f} A is within the {mod['i_max']:.1f} A maximum.")
    if feed["cbe"] and abs(feed["cbe"]) > 10:
        add("warn", f"Feed charge balance error is {feed['cbe']:+.1f} % - check the analysis.")
    if str(mod.get("source", "")).upper().startswith("TEMPLATE"):
        add("warn", f"{name}: data are TEMPLATE values, not datasheet data - replace them on the Library page.")
    return checks


def overall(checks):
    lv = [c["level"] for c in checks]
    return "bad" if "bad" in lv else ("warn" if "warn" in lv else "ok")


def fit_table(feed):
    """Every module of the selected vendor against the current product flow and feed water."""
    vendor, q = ss.get("vendor"), _f("product_flow")
    prof = vendor_profile(vendor)
    val = feed["fce"] if prof["basis"] == "FCE" else feed["cond25"]
    rows = []
    for m in load_library()["modules"]:
        if m["vendor"] != vendor:
            continue
        n_min = math.ceil(q / m["flow_max"] - 1e-9) if q > 0 else 0
        n_max = math.floor(q / m["flow_min"] + 1e-9) if (q > 0 and m["flow_min"] > 0) else 0
        flow_ok = q > 0 and n_min <= n_max
        feed_ok = (val <= m["fce_max"] and feed["hardness"] <= m["hardness_max"] and feed["co2"] <= m["co2_max"]
                   and feed["sio2"] <= m["silica_max"])
        status = "✅ fits" if (flow_ok and feed_ok) else ("❌ flow" if not flow_ok else "❌ feed water")
        rows.append({"Module": m["module"], "Product family": m["product_family"],
                     "Flow / module (m³/h)": f"{m['flow_min']:.1f} - {m['flow_max']:.1f}",
                     "Modules needed": f"{n_min} - {n_max}" if flow_ok else "none possible",
                     f"Max {prof['basis']} (µS/cm)": f"{m['fce_max']:.0f}", "Status": status,
                     "Data": "template" if str(m["source"]).upper().startswith("TEMPLATE") else "calibrated/verified"})
    return pd.DataFrame(rows)


# =====================================================
# PROCESS FLOW DIAGRAM (SVG)
# =====================================================
def _svg_uri(svg):
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def flow_diagram_svg(feed, mod, sysd, prod, lvl="ok", k=1.0, unit="m³/h"):
    """3D-style process diagram: RO permeate tank -> EDI feed pump -> degasifier -> EDI skid.
    The skid draws one 3D module per selected module (scaled to fit)."""
    ok = bool(mod) and sysd.get("ok", False)
    n = int(sysd.get("n", 0)) if ok else 0
    qf, qp, qr = (sysd.get(x, 0.0) * k for x in ("q_feed", "q_prod", "q_reject"))
    name = mod["module"] if mod else "no module"
    edi_col = {"ok": "#1B8F5A", "warn": "#E08A00", "bad": "#C62828"}.get(lvl, "#1B8F5A")
    PB, PC, PD = "#1E73BE", "#2EC4F0", "#0B3A66"
    o = []

    def T(x, y, s, size=11, w="700", fill="#12385B", anchor="middle"):
        o.append(f'<text x="{x}" y="{y}" font-family="Arial,Helvetica,sans-serif" font-size="{size}" '
                 f'font-weight="{w}" fill="{fill}" text-anchor="{anchor}">{hesc(str(s))}</text>')

    def pipe(d, col=PB, w=7):
        """Tube: dark base + light highlight on top."""
        o.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>'
                 f'<path d="{d}" fill="none" stroke="#FFFFFF" stroke-opacity=".38" stroke-width="{max(w * 0.33, 0.8):.1f}" '
                 f'stroke-linecap="round" stroke-linejoin="round" transform="translate(0,-{w * 0.15:.1f})"/>')

    def shadow(cx, cy, rx, ry=7):
        o.append(f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="#0B2540" opacity=".30" filter="url(#bl)"/>')

    def arrow_down(x, y, col):
        o.append(f'<polygon points="{x-8},{y} {x+8},{y} {x},{y+14}" fill="{col}" stroke="#00000033"/>')

    def arrow_right(x, y, col):
        o.append(f'<polygon points="{x},{y-8} {x},{y+8} {x+14},{y}" fill="{col}" stroke="#00000033"/>')

    def arrow_up(x, y, col):
        o.append(f'<polygon points="{x-7},{y} {x+7},{y} {x},{y-12}" fill="{col}"/>')

    def cyl(x, y, w, h, grad, ry, top="#E8F4FC", bot="#5F94BF", edge="#2B5F8A", sw=1.3, opacity=1):
        """Vertical 3D cylinder: body + bottom ellipse + top ellipse + highlight."""
        o.append(f'<g opacity="{opacity}"><rect x="{x}" y="{y + ry}" width="{w}" height="{h - 2 * ry}" fill="url(#{grad})" stroke="{edge}" stroke-width="{sw}"/>'
                 f'<ellipse cx="{x + w / 2}" cy="{y + h - ry}" rx="{w / 2}" ry="{ry}" fill="{bot}" stroke="{edge}" stroke-width="{sw}"/>'
                 f'<rect x="{x + 1}" y="{y + ry}" width="{w - 2}" height="{h - 2 * ry}" fill="url(#gSh)"/>'
                 f'<ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" fill="{top}" stroke="{edge}" stroke-width="{sw}"/>'
                 f'<rect x="{x + w * 0.14:.1f}" y="{y + ry + 3}" width="{max(w * 0.07, 1.5):.1f}" height="{h - 2 * ry - 8}" rx="2" fill="#FFFFFF" opacity=".55"/></g>')

    def box3d(x, y, w, h, dx, dy, front, topc, side, edge="#3A4A55"):
        """3D box: front face + top face (up-right) + right face."""
        o.append(f'<polygon points="{x},{y} {x + dx},{y - dy} {x + w + dx},{y - dy} {x + w},{y}" fill="{topc}" stroke="{edge}" stroke-width=".8"/>'
                 f'<polygon points="{x + w},{y} {x + w + dx},{y - dy} {x + w + dx},{y + h - dy} {x + w},{y + h}" fill="{side}" stroke="{edge}" stroke-width=".8"/>'
                 f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{front}" stroke="{edge}" stroke-width=".8"/>')

    o.append('<rect x="1" y="1" width="1298" height="388" rx="8" fill="url(#gBg)" stroke="#000000" stroke-width="2"/>'
             '<defs>'
             '<linearGradient id="gBg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#DCEAF5"/></linearGradient>'
             '<linearGradient id="gT" x1="0" x2="1"><stop offset="0" stop-color="#4F86B3"/><stop offset=".35" stop-color="#CFE6F6"/><stop offset=".6" stop-color="#9CC6E5"/><stop offset="1" stop-color="#3F76A3"/></linearGradient>'
             '<linearGradient id="gE" x1="0" x2="1"><stop offset="0" stop-color="#2F9E7F"/><stop offset=".3" stop-color="#B9F2DF"/><stop offset=".62" stop-color="#6FD1B0"/><stop offset="1" stop-color="#23826A"/></linearGradient>'
             '<linearGradient id="gG" x1="0" x2="1"><stop offset="0" stop-color="#6C747B"/><stop offset=".35" stop-color="#E3E6E9"/><stop offset=".65" stop-color="#A9B0B6"/><stop offset="1" stop-color="#5C646B"/></linearGradient>'
             '<linearGradient id="gSh" x1="0" x2="1"><stop offset="0" stop-color="#000" stop-opacity=".18"/><stop offset=".4" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".25"/></linearGradient>'
             '<radialGradient id="gPm" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#CBE8FB"/><stop offset=".5" stop-color="#3C8CCB"/><stop offset="1" stop-color="#0F3F6E"/></radialGradient>'
             '<linearGradient id="gBack" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#E9FAF3"/><stop offset="1" stop-color="#C7E9DC"/></linearGradient>'
             '<pattern id="gK" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M0,8 L8,0" stroke="#4F7FA6" stroke-width="1.1"/><circle cx="2" cy="2" r="1" fill="#4F7FA6"/></pattern>'
             '<filter id="bl" x="-30%" y="-100%" width="160%" height="300%"><feGaussianBlur stdDeviation="4"/></filter>'
             '</defs>')

    # ---- geometry of the skid ----
    sx0, sx1, sy0, sy1 = 470, 1090, 62, 335
    DX, DY = 16, 12                                   # 3D depth offset
    ax0, ax1 = sx0 + 24, sx1 - 24
    n_draw = min(n, 30)
    pitch = (ax1 - ax0) / n_draw if n_draw else 0
    mw = min(56.0, pitch * 0.72) if n_draw else 0
    my0, my1 = 122, 262
    xs = [ax0 + pitch * i + (pitch - mw) / 2 for i in range(n_draw)]
    fx = [x + mw * 0.30 for x in xs]
    rx_ = [x + mw * 0.70 for x in xs]
    px = [x + mw * 0.5 for x in xs]
    FEED_Y, REJ_Y, PROD_Y = 286, 306, 104

    # ---- ground shadows ----
    shadow(80, 281, 64)
    shadow(215, 268, 30, 6)
    shadow(330, 316, 48)
    shadow((sx0 + sx1) / 2 + 8, sy1 + 6, 335, 9)

    # ---- skid structure (back panel, floor) ----
    o.append(f'<polygon points="{sx0},{sy0} {sx0 + DX},{sy0 - DY} {sx1 + DX},{sy0 - DY} {sx1 + DX},{sy1 - 16 - DY} {sx1},{sy1 - 16} {sx0},{sy1 - 16}" '
             f'fill="url(#gBack)" stroke="{edi_col}" stroke-width="2"/>')
    o.append(f'<line x1="{sx0}" y1="{sy0}" x2="{sx0 + DX}" y2="{sy0 - DY}" stroke="{edi_col}" stroke-width="2"/>'
             f'<rect x="{sx0 + DX}" y="{sy0 - DY}" width="{sx1 - sx0}" height="{sy1 - 16 - sy0}" fill="none"/>')
    box3d(sx0 - 6, sy1 - 16, sx1 - sx0 + 12, 16, DX, DY, "#7B848B", "#B9C0C6", "#59616A")        # floor slab
    box3d(sx0 - 6, sy0 - 4, sx1 - sx0 + 12, 9, DX, DY, "#8A939A", "#C8CED3", "#646C74")          # top beam
    box3d(sx0 - 6, sy0 + 5, 9, sy1 - 16 - sy0 - 5, DX, DY, "#8A939A", "#C8CED3", "#646C74")        # left post
    box3d(sx1 - 3, sy0 + 5, 9, sy1 - 16 - sy0 - 5, DX, DY, "#8A939A", "#C8CED3", "#646C74")        # right post

    # ---- pipes ----
    pipe("M130,240 H195")
    pipe("M235,240 H262 V120 H300")
    pipe(f"M360,{FEED_Y} H{(fx[0] if xs else sx0 + 30):.1f}")
    if xs:
        for i in range(n_draw):
            pipe(f"M{px[i]:.1f},{my0} V{PROD_Y}", PC, 3)
            pipe(f"M{rx_[i]:.1f},{my1} V{REJ_Y}", PD, 3)
        pipe(f"M{fx[0]:.1f},{FEED_Y} H{fx[-1]:.1f}", PB, 6)
        for i in range(n_draw):
            pipe(f"M{fx[i]:.1f},{my1} V{FEED_Y}", PB, 3)
        pipe(f"M{rx_[0]:.1f},{REJ_Y} H{rx_[-1]:.1f}", PD, 6)
        pipe(f"M{px[0]:.1f},{PROD_Y} H{sx1 + 12}", PC, 6)
        pipe(f"M{rx_[-1]:.1f},{REJ_Y} H1190 V352", PD, 7)
        arrow_down(1190, 352, PD)
    else:
        pipe(f"M{sx0 + 30},{PROD_Y} H{sx1 + 12}", PC, 6)
    pipe(f"M{sx1 + 12},{PROD_Y} H1262", PC, 7)
    arrow_right(1262, PROD_Y, PC)

    # ---- RO permeate tank (3D cylinder) ----
    cyl(30, 150, 100, 122, "gT", 13)
    o.append('<rect x="30" y="196" width="100" height="5" fill="#2B5F8A" opacity=".25"/>')
    T(80, 218, "RO permeate", 11)
    T(80, 232, "tank", 11)

    # ---- EDI feed pump (volute + motor) ----
    cyl(202, 192, 26, 28, "gG", 5, "#F2F4F6", "#6C747B", "#444")
    o.append('<circle cx="215" cy="240" r="22" fill="url(#gPm)" stroke="#0B2A4A" stroke-width="2"/>'
             '<circle cx="215" cy="240" r="9" fill="#0F3F6E" stroke="#0B2A4A"/>'
             '<ellipse cx="208" cy="231" rx="7" ry="4" fill="#FFFFFF" opacity=".5"/>')
    T(215, 284, "EDI feed pump", 11)
    T(215, 178, f"Feed {qf:.2f} {unit}", 11, fill="#0B5C8C")

    # ---- degasifier (vertical column with packing) ----
    cyl(322, 66, 16, 34, "gG", 4, "#F2F4F6", "#6C747B", "#444")                    # vent stack
    arrow_up(330, 64, "#888")
    T(330, 46, "CO\u2082 vent", 10, "600")
    o.append('<rect x="305" y="296" width="8" height="18" fill="#6C747B" stroke="#444"/>'
             '<rect x="347" y="296" width="8" height="18" fill="#6C747B" stroke="#444"/>')    # legs
    cyl(300, 90, 60, 214, "gT", 14, opacity=0.96)
    o.append('<rect x="306" y="150" width="48" height="100" fill="url(#gK)" opacity=".75" stroke="#4F7FA6"/>')
    T(330, 326, "Degasifier", 11)
    T(330, 340, f"CO\u2082 in {feed.get('co2', 0.0):.2f} ppm", 10, "600")

    # ---- EDI modules (3D cylinders) ----
    ry = max(min(8.0, mw * 0.22), 2.5)
    for i, x in enumerate(xs):
        cyl(round(x, 1), my0, round(mw, 1), my1 - my0, "gE", ry, "#DFFBF0", "#1F7A63", "#1E6B58", 1.2)
        o.append(f'<rect x="{x + mw * 0.30:.1f}" y="{my0 - 4}" width="{mw * 0.4:.1f}" height="5" fill="url(#gG)" stroke="#444" stroke-width=".7"/>'
                 f'<rect x="{x + mw * 0.30:.1f}" y="{my1 - 1}" width="{mw * 0.4:.1f}" height="5" fill="url(#gG)" stroke="#444" stroke-width=".7"/>')
        if mw >= 22:
            T(x + mw / 2, my0 + (my1 - my0) / 2 + 4, i + 1, 12, "800", "#0F3D30")

    # ---- skid labels ----
    T(sx0 + 18, sy0 + 28, f"EDI skid - {n} module{'s' if n != 1 else ''}", 13, "800", edi_col, "start")
    if n > n_draw:
        T(sx1 - 14, sy0 + 28, f"showing {n_draw} of {n}", 10, "600", "#35607F", "end")
    if n == 0:
        T((sx0 + sx1) / 2, 195, "no module selected", 13, "600")
    T((sx0 + sx1) / 2, sy1 + 26, f"{name} × {n}", 13, "800", edi_col)

    # ---- labels ----
    T(sx1 + 24, 84, f"Product {qp:.2f} {unit}", 12, fill="#0B5C8C", anchor="start")
    T(sx1 + 24, 130, f"{prod.get('resistivity', 0.0):.1f} MΩ·cm", 12, anchor="start")
    T(sx1 + 24, 145, f"{prod.get('cond', 0.0):.3f} µS/cm", 10, "600", anchor="start")
    T(1198, 330, "EDI reject", 11, anchor="start")
    T(1198, 344, f"{qr:.2f} {unit}", 11, "600", anchor="start")
    T(20, 28, "Process flow diagram - EDI", 15, "800", anchor="start")
    T(1285, 28, {"ok": "All checks passed", "warn": "Passed with warnings", "bad": "NOT VALID - see red checks"}.get(lvl, ""),
      12, "800", edi_col, "end")
    T(20, 376, "Dark blue: feed / reject     Cyan: product     Number of skid modules follows the Module Selection input.",
      10, "600", "#35607F", "start")
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1300 390" width="1300" height="390">' + "".join(o) + "</svg>"


# =====================================================
# PDF REPORT
# =====================================================
NAVY = colors.HexColor("#12385B")
BLUE = colors.HexColor("#0B5C8C")
LIGHT = colors.HexColor("#E3EFF7")
GRID = colors.HexColor("#9FB8CC")


def build_pdf_report():
    g = ss.get
    feed, mod = feed_analysis(), selected_module()
    sysd = system_calc(feed, mod)
    prod = product_quality(feed, mod)
    checks = run_checks(feed, mod, sysd)
    status = overall(checks)
    project = g("project_name", "HSKH EDI Project")
    now = datetime.now().strftime("%d %b %Y  %H:%M")

    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("t", parent=styles["Title"], textColor=NAVY, fontSize=22, alignment=0, spaceAfter=2)
    s_sub = ParagraphStyle("s", parent=styles["Normal"], textColor=colors.grey, fontSize=10)
    s_h = ParagraphStyle("h", parent=styles["Heading2"], textColor=BLUE, fontSize=13, spaceBefore=12, spaceAfter=5)
    s_cell = ParagraphStyle("c", parent=styles["Normal"], fontSize=8.5, leading=10.5)
    s_small = ParagraphStyle("sm", parent=styles["Normal"], fontSize=8, leading=10, textColor=colors.HexColor("#555555"))

    def P(text, st_=s_cell):
        return Paragraph(escape(ascii_txt(text)), st_)

    def tbl(rows, header=None, widths=None, wrap_cols=()):
        data = []
        for r in ([header] if header else []) + rows:
            data.append([P(c) if (j in wrap_cols and isinstance(c, str)) else ascii_txt(c) for j, c in enumerate(r)])
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
        style = [("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                 ("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        start = 0
        if header:
            start = 1
            style += [("BACKGROUND", (0, 0), (-1, 0), BLUE), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                      ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
        for i in range(start, len(data)):
            if (i - start) % 2 == 1:
                style.append(("BACKGROUND", (0, i), (-1, i), LIGHT))
        t.setStyle(TableStyle(style))
        return t

    W = 174 * mm
    kv = [W * 0.42, W * 0.58]
    story = [Paragraph(escape(f"{APP_TITLE} - Design Report"), s_title),
             Paragraph(escape(ascii_txt(f"{project}  |  {now}")), s_sub), Spacer(1, 6)]

    def section(title, rows, header=None, widths=None, wrap_cols=()):
        story.append(Paragraph(escape(ascii_txt(title)), s_h))
        story.append(tbl(rows, header, widths or kv, wrap_cols))

    verdict = {"ok": "ALL CHECKS PASSED", "warn": "PASSED WITH WARNINGS", "bad": "NOT VALID - RED CHECKS FAIL"}[status]
    section("1. Project & Verdict", [
        ["Project", str(project)], ["Client", g("pi_client", "")], ["Location", g("pi_location", "")],
        ["Prepared by", g("pi_engineer", "")], ["Application", g("application", "")],
        ["Project number / revision", f"{g('pi_number', '')} / {g('pi_revision', '0')}"],
        ["Vendor / module", f"{mod['vendor']} / {mod['module']}" if mod else "none selected"],
        ["Design verdict", verdict]])

    ion_rows = [[r["ion"], fmt(r["ppm"], 3), fmt(r["caco3"], 3)] for r in feed["rows"] if r["ppm"] > 0] or [["-", "-", "-"]]
    section("2. Feed Water", [
        ["Temperature", fmt(feed["temp_c"], 1, "C")], ["pH (entered / calculated)",
                                                      f"{fmt(feed['ph'], 2)} / {fmt(feed['ph_calc'], 2) if feed['ph_calc'] else '-'}"],
        ["Conductivity at 25 C", fmt(feed["cond25"], 2, "uS/cm")], ["FCE", fmt(feed["fce"], 2, "uS/cm")],
        ["TEA", fmt(feed["tea"], 2, "ppm CaCO3")], ["Total hardness", fmt(feed["hardness"], 2, "ppm CaCO3")],
        ["Cations / anions", f"{fmt(feed['cat_caco3'], 2)} / {fmt(feed['an_caco3'], 2)} ppm CaCO3 "
                             f"(balance {fmt(feed['cbe'], 1)} %)"],
        ["CO2 / SiO2 / TOC", f"{fmt(feed['co2'], 2)} / {fmt(feed['sio2'], 3)} / {fmt(feed['toc'], 2)} ppm"]])
    story.append(Spacer(1, 6))
    story.append(tbl(ion_rows, ["Ion", "ppm as ion", "ppm as CaCO3"], [W * 0.34, W * 0.33, W * 0.33]))

    if mod and sysd["ok"]:
        section("3. Module Selection & System", [
            ["Module", f"{mod['module']} ({mod['family']} / {mod['product_family']})"],
            ["Number of modules", str(sysd["n"])], ["Product flow", fmt(sysd["q_prod"], 2, "m3/h")],
            ["Flow per module", f"{fmt(sysd['q_mod'], 2)} m3/h (allowed {fmt(mod['flow_min'], 1)} - {fmt(mod['flow_max'], 1)})"],
            ["Recovery", fmt(sysd["rec"], 1, "%")], ["Feed / reject flow", f"{fmt(sysd['q_feed'], 2)} / {fmt(sysd['q_reject'], 2)} m3/h"],
            ["Salt rejection", fmt(sysd["salt_rejection"], 2, "%")],
            ["Dilute pressure drop", f"{fmt(sysd['dp'], 2)} bar ({fmt(sysd['dp'] * BAR_PSI, 1)} psi)"]])
        story.append(Paragraph("4. Design Checks", s_h))
        icon = {"ok": "OK", "warn": "WARNING", "bad": "FAIL"}
        story.append(tbl([[icon[c["level"]], c["text"]] for c in checks], ["Result", "Check"], [W * 0.14, W * 0.86], wrap_cols=(1,)))
        section("5. Power", [
            ["Current efficiency", fmt(sysd["eta"] * 100, 1, "%")],
            ["Start-up current (calculated)", fmt(sysd["i_calc"], 2, "A per module")],
            ["Current used", f"{fmt(sysd['i_used'], 2)} A per module ({'manual' if sysd['manual'] else 'calculated'})"],
            ["DC voltage per module", fmt(sysd["volt"], 1, "V")],
            ["AC power per module", fmt(sysd["ac_kw"], 3, "kW")],
            ["Total AC energy (24/7)", fmt(sysd["ac_total_kwh_day"], 1, "kWh/day")],
            ["DC energy", f"{fmt(sysd['dc_kwh_m3'], 3)} kWh/m3  ({fmt(sysd['dc_kwh_m3'] * 3.78541, 3)} kWh/kgal)"],
            ["Power supply", f"{sysd['psu_name']}"]])
        eff = effluent_water(feed, mod, sysd, prod)
        _n0 = len(story)
        section("6. Treated Water after EDI (Product / Effluent)", [
            ["Feed flow", fmt(eff["q_feed"], 2, "m3/h")], ["Product flow", fmt(eff["q_prod"], 2, "m3/h")],
            ["Reject (concentrate) flow", fmt(eff["q_reject"], 2, "m3/h")], ["Recovery", fmt(eff["rec"], 1, "%")],
            ["Product resistivity", fmt(prod["resistivity"], 1, "MOhm-cm")],
            ["Product conductivity (25 C)", fmt(prod["cond"], 3, "uS/cm")],
            ["Sum of ions in product / feed", f"{fmt(eff['prod_ions_ppb'], 2)} ppb / {fmt(eff['feed_ions_ppm'], 2)} ppm"],
            ["Temperature (product = feed)", fmt(feed["temp_c"], 1, "C")]])
        story.append(Spacer(1, 6))
        story.append(tbl([[r["species"], fmt(r["feed_ppb"], 2), fmt(r["prod_ppb"], 3),
                           "-" if r["removal"] is None else fmt(r["removal"], 2)] for r in eff["rows"]] or [["-", "-", "-", "-"]],
                         ["Species", "Feed (ppb)", "Product (ppb)", "Removal %"], [W * 0.28, W * 0.24, W * 0.24, W * 0.24]))
        story[_n0:] = [KeepTogether(story[_n0:])]          # keep the product-quality block on one page
        if eff["reject_rows"]:
            _n1 = len(story)
            section("7. Reject (Concentrate) Estimate",
                    [[r["species"], fmt(r["feed_mgl"], 3), fmt(r["reject_mgl"], 3),
                      "-" if r["factor"] is None else fmt(r["factor"], 1)] for r in eff["reject_rows"]],
                    ["Species", "Feed (mg/L)", "Reject (mg/L)", "Conc. factor"], [W * 0.28, W * 0.24, W * 0.24, W * 0.24])
            story.append(Paragraph(f"Estimated reject conductivity (sum of ions, 25 C): {fmt(eff['reject_cond'], 1)} uS/cm", s_small))
            story[_n1:] = [KeepTogether(story[_n1:])]

    story.append(Paragraph("8. Basis & Limitations", s_h))
    notes = [f"Module data source: {mod['source']}" if mod else "No module selected.",
             "Start-up current = Q x TEA x F / (current efficiency x effective cell pairs). The DC voltage is the module's "
             "rated operating voltage and does not change with current (as in IP-PRO). AC power = DC power / power-supply efficiency.",
             "Product ions use the module's leakage fractions; product conductivity = sqrt(ion conductivity^2 + water term^2), never below ultrapure water (18.2 MOhm-cm); the water term is calibrated to one IP-PRO run.",
             "Reject (concentrate) values are a mass-balance estimate: the ions removed from the dilute stream leave in the reject. Reject pH, scaling and "
             "conductivity at high ionic strength are not modelled.",
             "This is an estimating tool. Confirm the final selection with the module manufacturer's projection software."]
    for n_ in notes:
        story.append(Paragraph("- " + escape(ascii_txt(n_)), s_small))

    def decor(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(BLUE)
        canvas.setLineWidth(1.2)
        canvas.line(18 * mm, A4[1] - 15 * mm, A4[0] - 18 * mm, A4[1] - 15 * mm)
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(NAVY)
        canvas.drawString(18 * mm, A4[1] - 12 * mm, APP_TITLE)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawRightString(A4[0] - 18 * mm, A4[1] - 12 * mm, ascii_txt(str(project))[:60])
        canvas.drawString(18 * mm, 10 * mm, f"Generated {now}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=22 * mm,
                            bottomMargin=18 * mm, title=f"{APP_TITLE} - {project}", author="HSKH")
    doc.build(story, onFirstPage=decor, onLaterPages=decor)
    return buf.getvalue()
# <<< PURE-END


# =====================================================
# LOOK & FEEL  (Nitto Hydranautics / IMSDesign colour scheme)
# =====================================================
THEME_TOKENS = {
    "__BG__": "linear-gradient(180deg, #B6D8FA 0%, #88BEF6 45%, #5B9FEC 100%)",     # sky blue -> royal blue (IMSDesign page)
    "__HBG__": "rgba(255,255,255,.97)", "__HTXT__": "#22278F", "__HSUB__": "#1BA0D8",       # Nitto navy + Hydranautics cyan
    "__TXT__": "#12385B", "__TXT2__": "#12385B", "__SUB__": "#35607F",
    "__ACC__": "#00A6DB", "__ACCD__": "#05446E", "__BTN1__": "#1FA0DC", "__BTN2__": "#0B6FB0",
    "__CARD__": "#D3E6F1", "__CARDBD__": "#000000", "__BAR__": "#0B5C8C",             # light panel, dark-blue title bar
    "__TILE__": "#E9EEF2", "__TILEBD__": "#9FB0BD",                                    # computed values: grey boxes
    "__INPUT__": "#FFFFFF", "__INPUTBD__": "#2B2B2B", "__INPUTOFF__": "#E6EAED",      # inputs: white, dark border
    "__CHIP__": "#FFFFFF", "__CHIPBD__": "#0B5C8C",
    "__NAVBAR__": "#00A6DB", "__NAVACT__": "#8FDCB5", "__NAVACTTX__": "#05446E",       # cyan menu bar, mint active item
    "__SHADOW__": "rgba(5,40,80,.28)",
}


def apply_layout_css():
    css = """
    <style>
    :root { color-scheme: light; }
    #MainMenu, footer { visibility: hidden; }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stToolbar"], [data-testid="stDecoration"] { visibility: hidden; }
    [data-testid="stSidebar"], [data-testid="collapsedControl"], [data-testid="stSidebarCollapsedControl"] { display: none; }
    [data-testid="stElementContainer"]:has(style), .element-container:has(style) { display: none !important; }

    .stApp { background: __BG__ fixed; color: __TXT__; }
    .block-container { max-width: __W__vw !important; padding: 0 0 3rem 0 !important; background: transparent; margin-top: 0 !important; }
    @media (max-width: 1200px) { .block-container { max-width: 96vw !important; } }
    .mdw { padding-bottom: 1rem; }

    /* ---------- white logo-style title band ---------- */
    [data-testid="stElementContainer"]:has(.hdr), .element-container:has(.hdr) {
        position: sticky; top: 0; z-index: 999; background: __HBG__; backdrop-filter: blur(6px);
        box-shadow: 0 5px 12px __SHADOW__; border-radius: 0 0 8px 8px; padding: 8px 14px 0 14px; }
    .hdr { display:flex; justify-content:space-between; align-items:flex-end; gap:16px; padding: 6px 4px 12px 4px; border-bottom: 4px solid __ACC__; }
    .hdr-title { font-size: 26px; font-weight: 900; font-style: italic; color:__HTXT__; letter-spacing:-.5px; line-height:1.05; }
    .hdr-sub { color:__HSUB__; font-size:11px; letter-spacing:2.5px; text-transform:uppercase; margin-top:4px; font-weight:800; }
    .hdr-right { display:flex; flex-direction:column; align-items:flex-end; gap:6px; }
    .chip { background:__CHIP__; border:1px solid __CHIPBD__; color:__TXT__; padding:4px 12px; border-radius:3px;
            font-size:12.5px; font-weight:700; white-space:nowrap; }
    .chip.ok { border-color:__ACC__; }
    .chip.dgood { background:#E6F6EC; border-color:#1B8F5A; color:#1B4D34; }
    .chip.dwarn { background:#FFF7E8; border-color:#E08A00; color:#6B4A00; }
    .chip.dbad  { background:#FDECEC; border-color:#C62828; color:#7A1F1F; }
    .page-h { color:#FFFFFF; font-size:22px; font-weight:800; margin: 4px 2px 0 2px; letter-spacing:.3px; text-shadow: 0 1px 3px rgba(5,40,80,.55); }

    /* ---------- panels: light blue body, dark-blue title bar ---------- */
    [class*="st-key-card_"] { background:__CARD__; border:2px solid __CARDBD__; border-radius:6px; padding: 10px 16px 14px 16px;
        box-shadow: 0 4px 12px __SHADOW__; margin-bottom: .35rem; gap: .55rem; color:__TXT__; }
    [class*="st-key-pcard_"] { background:__TILE__; border:1px solid __TILEBD__; border-radius:6px; padding: 8px 14px; gap:.3rem; }
    .card-title { font-weight:800; color:#FFFFFF; background:__BAR__; font-size:14.5px; letter-spacing:.3px; line-height:1.3;
                  padding:6px 12px; border-radius:3px; }
    .sub { font-weight:800; color:__ACCD__; font-size:12px; text-transform:uppercase; letter-spacing:.7px; line-height:1.3; margin-top:4px;
           border-bottom:1px solid __CARDBD__; padding-bottom:2px; }
    .pmeta { color:__SUB__; font-size:12px; line-height:1.45; }
    .pname { font-weight:800; color:__TXT__; font-size:14px; }
    .lhead { font-weight:800; color:__ACCD__; font-size:11.5px; text-transform:uppercase; letter-spacing:.6px; }

    .tiles { display:grid; grid-template-columns: repeat(auto-fill, minmax(165px, 1fr)); gap:8px; }
    .tile { background:__TILE__; border:1px solid __TILEBD__; border-left:5px solid __ACC__; border-radius:3px;
            padding:5px 10px; min-width:0; min-height:46px; }
    .tile .t-l { font-size:10px; color:__SUB__; text-transform:uppercase; letter-spacing:.5px; line-height:1.3; }
    .tile .t-v { font-size:14px; font-weight:800; color:#0B1F33; line-height:1.3; overflow-wrap:anywhere; }
    .tile.warn { border-left-color:#E08A00; background:#FFF4DC; }
    .tile.bad  { border-left-color:#C62828; background:#FCE9E4; }
    .tile.good { border-left-color:#1B8F5A; background:#E3F4EA; }

    .chk { padding:6px 10px; border-left:4px solid; border-radius:3px; margin-bottom:5px; font-size:13px; line-height:1.4; }
    .chk.ok   { background:#E3F4EA; border-color:#1B8F5A; color:#1B4D34; }
    .chk.warn { background:#FFF4DC; border-color:#E08A00; color:#6B4A00; }
    .chk.bad  { background:#FCE9E4; border-color:#C62828; color:#7A1F1F; font-weight:700; }
    .eq { display:inline-block; margin-top:.45rem; font-size:12.5px; color:__SUB__; }

    /* ---------- text and labels stay dark even if Streamlit is in dark mode ---------- */
    [class*="st-key-card_"] p, [class*="st-key-card_"] li, [class*="st-key-card_"] label,
    [class*="st-key-card_"] [data-testid="stMarkdownContainer"], [class*="st-key-card_"] [data-testid="stCheckbox"] span,
    [class*="st-key-card_"] [data-testid="stRadio"] span { color:__TXT__ !important; }
    [data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label { font-size:12.5px; font-weight:700; color:__TXT2__ !important; margin-bottom:0; }
    .stCaption, [data-testid="stCaptionContainer"] { color:__SUB__ !important; }

    /* ---------- inputs: white with dark border; calculated / disabled: grey (IMSDesign) ---------- */
    [data-testid="stTextInputRootElement"], [data-testid="stNumberInputContainer"], [data-testid="stTextAreaRootElement"],
    div[data-baseweb="input"], div[data-baseweb="textarea"], div[data-baseweb="select"] > div {
        background:__INPUT__ !important; background-color:__INPUT__ !important; border:1px solid __INPUTBD__ !important; border-radius:3px !important; }
    div[data-baseweb="base-input"], div[data-baseweb="base-input"] > div { background:transparent !important; background-color:transparent !important; }
    input, textarea { background-color:__INPUT__ !important; color:#111111 !important; -webkit-text-fill-color:#111111 !important; caret-color:#111111; }
    div[data-baseweb="select"] div, div[data-baseweb="select"] span, div[data-baseweb="select"] input {
        background-color:__INPUT__ !important; color:#111111 !important; -webkit-text-fill-color:#111111 !important; }
    div[data-baseweb="select"] svg { fill:#111111 !important; }
    input:disabled, textarea:disabled { background-color:__INPUTOFF__ !important; -webkit-text-fill-color:#555555 !important; color:#555555 !important; }
    div[data-baseweb="input"]:has(input:disabled), [data-testid="stNumberInputContainer"]:has(input:disabled) {
        background:__INPUTOFF__ !important; background-color:__INPUTOFF__ !important; }
    div[data-baseweb="select"]:has([aria-disabled="true"]) div { background-color:__INPUTOFF__ !important; }
    [data-testid="stNumberInput"] button { background-color:__INPUT__ !important; color:#111111 !important; border-color:__INPUTBD__ !important; }
    [data-testid="stNumberInput"] button svg { fill:#111111 !important; }
    [data-testid="stFileUploaderDropzone"] { background-color:__INPUT__ !important; border:1px dashed __INPUTBD__ !important; }
    [data-testid="stFileUploaderDropzone"] * { color:#111111 !important; }
    [data-testid="stFileUploaderDropzone"] button { background-color:#E6EEF4 !important; border:1px solid __INPUTBD__ !important; }
    [data-testid="stNumberInput"] input, [data-testid="stTextInput"] input { font-size:13.5px; padding:.28rem .55rem; }
    [data-testid="stNumberInput"] > div > div, [data-testid="stTextInput"] > div > div { min-height: 2.05rem; }
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div { min-height:2.05rem; font-size:13.5px; }
    [data-testid="stAlert"] { padding: .45rem .8rem; font-size: 13px; border-radius:3px; }
    [data-testid="stDataFrame"], [data-testid="stDataEditor"] { border:1px solid __CARDBD__; border-radius:3px; }
    .htbl-wrap { overflow-x:auto; border:1px solid __CARDBD__; border-radius:3px; background:#FFFFFF; }
    table.htbl { border-collapse:collapse; width:100%; font-size:12.5px; color:#111111; }
    table.htbl th { background:__BAR__; color:#FFFFFF; text-align:left; padding:6px 10px; font-weight:700; white-space:nowrap; }
    table.htbl td { padding:5px 10px; border-top:1px solid #D5DEE6; color:#111111; background:#FFFFFF; }
    table.htbl tr:nth-child(even) td { background:#F1F6FA; }

    .stButton button, .stDownloadButton button { background: linear-gradient(180deg,__BTN1__,__BTN2__); color:#fff; border:1px solid __ACCD__;
        border-radius:3px; font-weight:700; width:100%; padding:.35rem .8rem; }
    .stButton button p, .stDownloadButton button p { color:#fff !important; }
    .stButton button:hover, .stDownloadButton button:hover { background:__ACCD__; color:#fff; }
    .stButton button:disabled { background:#9DB3C4; color:#fff; border-color:#9DB3C4; }

    /* ---------- cyan menu bar (IMSDesign top menu), mint active item ---------- */
    .st-key-topnav { background:__NAVBAR__; border-radius:4px; padding:5px 8px; box-shadow:0 3px 8px __SHADOW__; margin-bottom:.4rem; }
    .st-key-topnav button { font-size:13px; padding:.5rem .2rem; border-radius:3px; }
    .st-key-topnav button[kind="secondary"], .st-key-topnav button[data-testid="stBaseButton-secondary"] {
        background:transparent !important; border:1px solid rgba(255,255,255,.55) !important; box-shadow:none !important; }
    .st-key-topnav button[kind="secondary"] *, .st-key-topnav button[data-testid="stBaseButton-secondary"] * { color:#FFFFFF !important; font-weight:700 !important; }
    .st-key-topnav button[kind="secondary"]:hover, .st-key-topnav button[data-testid="stBaseButton-secondary"]:hover {
        background:rgba(255,255,255,.22) !important; border-color:#FFFFFF !important; }
    .st-key-topnav button[kind="primary"], .st-key-topnav button[data-testid="stBaseButton-primary"] {
        background:__NAVACT__ !important; border:1px solid __ACCD__ !important; box-shadow:0 2px 6px __SHADOW__ !important; }
    .st-key-topnav button[kind="primary"] *, .st-key-topnav button[data-testid="stBaseButton-primary"] * { color:__NAVACTTX__ !important; font-weight:900 !important; }
    </style>
    """
    tokens = {"__W__": str(APP_WIDTH_VW)}
    tokens.update(THEME_TOKENS)
    for k, v in tokens.items():
        css = css.replace(k, v)
    st.markdown(css, unsafe_allow_html=True)


apply_layout_css()


def apply_compact_css():
    st.markdown("""<style>
    html { font-size: 13.5px; }
    [data-testid="stVerticalBlock"] { gap: .4rem; }
    [data-testid="stHorizontalBlock"] { gap: .55rem; }
    [class*="st-key-card_"] { padding: 5px 10px 8px 10px !important; gap: .3rem !important; margin-bottom: .1rem; border-width: 1.5px; }
    .card-title { font-size: 12.5px; padding: 3px 9px; }
    .sub { font-size: 10.5px; margin-top: 2px; }
    .page-h { font-size: 17px; margin: 2px 2px 0 2px; }
    .tiles { grid-template-columns: repeat(auto-fill, minmax(128px, 1fr)); gap: 5px; }
    .tile { padding: 3px 8px; min-height: 34px; border-left-width: 4px; }
    .tile .t-l { font-size: 9px; }
    .tile .t-v { font-size: 12.5px; }
    .chk { padding: 3px 8px; font-size: 12px; margin-bottom: 3px; line-height: 1.3; }
    [data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label { font-size: 11.5px; }
    [data-testid="stNumberInput"] input, [data-testid="stTextInput"] input { font-size: 12.5px; padding: .12rem .45rem; }
    [data-testid="stNumberInput"] > div > div, [data-testid="stTextInput"] > div > div { min-height: 1.7rem; }
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div { min-height: 1.7rem; font-size: 12.5px; }
    [data-testid="stAlert"] { padding: .3rem .6rem; font-size: 12px; }
    [data-testid="stMarkdownContainer"] p { margin-bottom: .2rem; }
    .stCaption, [data-testid="stCaptionContainer"] { font-size: 11px; }
    .stButton button, .stDownloadButton button { padding: .2rem .5rem; font-size: 12.5px; min-height: 0; }
    .st-key-topnav { padding: 3px 6px; margin-bottom: .2rem; }
    .st-key-topnav button { padding: .25rem .1rem; }
    .st-key-topnav button p { font-size: 12px !important; }
    table.htbl { font-size: 11.5px; }
    table.htbl th, table.htbl td { padding: 3px 8px; }
    .hdr { padding: 2px 4px 6px 4px; border-bottom-width: 3px; }
    .hdr-sub { font-size: 9.5px; margin-top: 2px; letter-spacing: 2px; }

    /* ---------- black frame around the whole app, white outside it ---------- */
    .stApp::after { content: ""; position: fixed; inset: 6px; border: 4px solid #000000; border-radius: 18px;
        box-shadow: 0 0 0 100vmax #FFFFFF; pointer-events: none; z-index: 1000000; }

    /* ---------- 3D logo ---------- */
    .logo3d-wrap { display: flex; align-items: center; gap: 12px; }
    .logo-row { display: flex; align-items: baseline; gap: 12px; }
    .logo3d { font-family: "Arial Black", Impact, Arial, sans-serif; font-size: 32px; font-weight: 900; letter-spacing: 1px; line-height: 1;
        background: linear-gradient(180deg, #8BE4FF 0%, #1BA0D8 38%, #22278F 72%, #0B1F6B 100%);
        -webkit-background-clip: text; background-clip: text; color: transparent; -webkit-text-fill-color: transparent;
        filter: drop-shadow(1px 1px 0 #0A1F55) drop-shadow(2px 2px 0 #0A1F55) drop-shadow(3px 3px 0 #0A1F55) drop-shadow(4px 6px 4px rgba(0,0,0,.35)); }
    .logo3d-s { font-size: 19px; letter-spacing: .5px;
        background: linear-gradient(180deg, #5FD0FF 0%, #0B6FB0 60%, #05446E 100%);
        -webkit-background-clip: text; background-clip: text;
        filter: drop-shadow(1px 1px 0 #05264A) drop-shadow(2px 2px 0 #05264A) drop-shadow(3px 5px 3px rgba(0,0,0,.3)); }
    </style>""", unsafe_allow_html=True)


apply_compact_css()


def logo_html():
    mark = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="56" height="56"><defs>'
            '<radialGradient id="s" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#C9F1FF"/><stop offset=".45" stop-color="#1BA0D8"/><stop offset="1" stop-color="#0A2A66"/></radialGradient>'
            '<linearGradient id="b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFBD0"/><stop offset=".5" stop-color="#FFC400"/><stop offset="1" stop-color="#E07B00"/></linearGradient>'
            '<radialGradient id="sh"><stop offset="0" stop-color="#000" stop-opacity=".35"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient></defs>'
            '<ellipse cx="32" cy="60" rx="20" ry="3.5" fill="url(#sh)"/>'
            '<circle cx="32" cy="30" r="27" fill="url(#s)" stroke="#0A2A66" stroke-width="1.5"/>'
            '<ellipse cx="22" cy="17" rx="13" ry="7" fill="#fff" opacity=".45" transform="rotate(-25 22 17)"/>'
            '<path d="M34 8 L18 34 H29 L25 53 L46 24 H34 Z" fill="#7A4A00" transform="translate(1.5 2)" opacity=".5"/>'
            '<path d="M34 8 L18 34 H29 L25 53 L46 24 H34 Z" fill="url(#b)" stroke="#8A5200" stroke-width="1.2" stroke-linejoin="round"/></svg>')
    return (f'<div class="logo3d-wrap"><img src="{_svg_uri(mark)}" width="56" height="56"/><div>'
            f'<div class="logo-row"><span class="logo3d">HSKH</span><span class="logo3d logo3d-s">EDI Calculator</span></div>'
            f'<div class="hdr-sub">EDI / CEDI module selection &amp; power estimator</div></div></div>')


AUTO_WRITE_THEME = True       # create .streamlit/config.toml (light theme) next to where you start Streamlit, if it has no [theme]
THEME_TOML = """[theme]
base = "light"
primaryColor = "#0B7CC1"
backgroundColor = "#A7CFF9"
secondaryBackgroundColor = "#D3E6F1"
textColor = "#12385B"
"""


def _ensure_light_theme():
    try:
        cfg = Path.cwd() / ".streamlit" / "config.toml"
        old = cfg.read_text(encoding="utf-8") if cfg.exists() else ""
        if "[theme]" in old:
            return False
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(old + ("\n" if old else "") + THEME_TOML, encoding="utf-8")
        return True
    except OSError:
        return False


if AUTO_WRITE_THEME and "_theme_checked" not in st.session_state:
    st.session_state["_theme_checked"] = True
    if _ensure_light_theme():
        st.session_state["_theme_note"] = True

# =====================================================
# UI HELPERS
# =====================================================
_CARD_N = [0]


def md(html):
    st.markdown(f'<div class="mdw">{html}</div>', unsafe_allow_html=True)


@contextmanager
def card(title=None, icon="", prefix="card"):
    _CARD_N[0] += 1
    try:
        box = st.container(key=f"{prefix}_{_CARD_N[0]}")
    except TypeError:
        box = st.container()
    with box:
        if title:
            md(f'<div class="card-title">{icon} {hesc(title)}</div>')
        yield


def sub(text):
    md(f'<div class="sub">{hesc(text)}</div>')


def page_title(text):
    md(f'<div class="page-h">{hesc(text)}</div>')


def tiles(items):
    html = ['<div class="tiles">']
    for it in items:
        cls = f" {it[2]}" if len(it) > 2 else ""
        html.append(f'<div class="tile{cls}"><div class="t-l">{hesc(str(it[0]))}</div>'
                    f'<div class="t-v">{hesc(str(it[1]))}</div></div>')
    html.append("</div>")
    md("".join(html))


def show_df(df, **kw):
    """Read-only table as light HTML (always readable, whatever the Streamlit theme)."""
    html = df.to_html(index=False, escape=True, classes="htbl", border=0, na_rep="", justify="left")
    html = re.sub(r"\s*\n\s*", "", html)
    st.markdown(f'<div class="htbl-wrap">{html}</div>', unsafe_allow_html=True)


def checklist(checks):
    icons = {"ok": "✅", "warn": "⚠️", "bad": "❌"}
    md("".join(f'<div class="chk {c["level"]}">{icons[c["level"]]} {hesc(c["text"])}</div>' for c in checks))


def status_banner(checks, title="Module check"):
    lvl = overall(checks)
    bad = [c for c in checks if c["level"] == "bad"]
    if lvl == "bad":
        st.error(f"❌ {title}: {len(bad)} red item(s) invalidate the projection - {bad[0]['text']}")
    elif lvl == "warn":
        st.warning(f"⚠️ {title}: passed, with warnings - see the list below.")
    else:
        st.success(f"✅ {title}: selected module and number of modules are acceptable.")
    sig = (lvl, len(bad), bad[0]["text"] if bad else "")
    if ss.get("_chk_sig") != sig:
        ss["_chk_sig"] = sig
        try:
            st.toast({"bad": "❌ Module selection is not valid - see the caution messages",
                      "warn": "⚠️ Module selection passed with warnings",
                      "ok": "✅ Module selection is OK"}[lvl])
        except Exception:
            pass


def svg_img(svg):
    return f'<img src="{_svg_uri(svg)}" style="width:100%;height:auto;display:block"/>'


_dialog = getattr(st, "dialog", None) or getattr(st, "experimental_dialog", None)
if _dialog:
    @_dialog("Process flow diagram - EDI", width="large")
    def _flow_dialog(img_html):
        st.markdown(img_html, unsafe_allow_html=True)


def render_flow_panel(feed, mod, sysd, lvl):
    f_u = ss.get("flow_unit", "m³/h")
    k = GPM if f_u == "gpm" else 1.0
    img = svg_img(flow_diagram_svg(feed, mod, sysd, product_quality(feed, mod), lvl, k, f_u))
    with card("Process Flow Diagram", "🔀"):
        c = st.columns([1.3, 1.1, 4])
        with c[0]:
            w_check("Show diagram", "show_flow", True)
        with c[1]:
            if _dialog and st.button("🔍 Pop-up", key="ui_flow_pop"):
                _flow_dialog(img)
        if ss.get("show_flow", True):
            md(img)


# =====================================================
# LOGIN  (from your original code; set REQUIRE_LOGIN = False to switch it off)
# =====================================================
REQUIRE_LOGIN = False   # login page removed (set True to bring it back)
LOGIN_DEFAULT = ("kamran", "spiral123")      # your original credentials - better: .streamlit/secrets.toml (USERNAME / PASSWORD)


def _credentials():
    try:
        return st.secrets["USERNAME"], st.secrets["PASSWORD"]
    except Exception:
        return LOGIN_DEFAULT


def _cb_login():
    user, pwd = _credentials()
    if ss.get("ui_login_user") == user and ss.get("ui_login_pw") == pwd:
        ss["_logged_in"] = True
        ss["_login_error"] = False
    else:
        ss["_login_error"] = True


def _cb_logout():
    ss["_logged_in"] = False


if REQUIRE_LOGIN and not ss.get("_logged_in", False):
    md(f'<div style="margin-top:2rem">{logo_html()}</div>')
    _lc = st.columns([1, 1.4, 1])
    with _lc[1]:
        with card("Login", "🔐"):
            st.text_input("Username", key="ui_login_user")
            st.text_input("Password", type="password", key="ui_login_pw")
            st.button("Login", key="ui_login_btn", on_click=_cb_login)
            if ss.get("_login_error"):
                st.error("Invalid Username or Password")
    st.stop()


# =====================================================
# PROJECT FILES + AUTO-SAVE ENGINE
# =====================================================
if "_saved" not in ss:
    ss["_saved"] = {}
SAVED = ss["_saved"]


def _is_saved_key(k):
    return isinstance(k, str) and not k.startswith(NO_SAVE_PREFIX)


def _safe_name(name):
    s = re.sub(r"[^\w\- ]+", "", str(name)).strip().replace(" ", "_")
    return s or "Project"


def _default_project_name():
    return "EDI_" + datetime.now().strftime("%Y%m%d_%H%M")


def collect_project():
    data = {k: v for k, v in SAVED.items() if _is_saved_key(k)}
    for k, v in ss.items():
        if _is_saved_key(k):
            data[k] = v
    clean = {}
    for k, v in data.items():
        try:
            json.dumps(v)
            clean[k] = v
        except (TypeError, ValueError):
            pass
    return clean


def project_json():
    body = collect_project()
    body["_meta"] = {"app": APP_TITLE, "version": 1, "saved_at": datetime.now().isoformat(timespec="seconds")}
    return json.dumps(body, indent=2, default=str)


def load_project_data(data, clear=True):
    if clear:
        for k in list(ss.keys()):
            if _is_saved_key(k):
                del ss[k]
        for k in [k for k in SAVED if _is_saved_key(k)]:
            del SAVED[k]
    for k, v in data.items():
        if _is_saved_key(k):
            ss[k] = v
            SAVED[k] = v


def project_path(name=None):
    n = _safe_name(name or ss.get("project_name") or _default_project_name())
    return PROJECT_DIR / n / f"{n}{PROJECT_EXT}"


def _write_last(rel):
    try:
        PROJECT_DIR.mkdir(parents=True, exist_ok=True)
        (PROJECT_DIR / ".last_project").write_text(rel, encoding="utf-8")
    except OSError:
        pass


def save_to_disk():
    try:
        path = project_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(project_json(), encoding="utf-8")
        _write_last(str(path.relative_to(PROJECT_DIR)).replace("\\", "/"))
        ss["_last_path"] = str(path)
        ss["_last_saved_at"] = datetime.now().strftime("%H:%M:%S")
        ss["_disk_error"] = ""
        return path
    except OSError as e:
        ss["_disk_error"] = str(e)
        return None


@st.cache_data(show_spinner=False)
def _project_meta(path_str, mtime):
    try:
        d = json.loads(Path(path_str).read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {"name": d.get("project_name", ""), "client": d.get("pi_client", ""), "vendor": d.get("vendor", ""),
            "module": d.get("mod_name", ""), "flow": d.get("product_flow"), "n": d.get("n_modules"),
            "app": d.get("application", "")}


def list_projects():
    out = []
    try:
        for p in PROJECT_DIR.glob(f"*/*{PROJECT_EXT}"):
            mt = p.stat().st_mtime
            meta = _project_meta(str(p), mt)
            out.append({"rel": str(p.relative_to(PROJECT_DIR)).replace("\\", "/"), "mtime": mt,
                        "name": meta.get("name") or p.stem, **{k: meta.get(k) for k in ("client", "vendor", "module", "flow", "n", "app")}})
    except OSError:
        return []
    return sorted(out, key=lambda x: x["mtime"], reverse=True)


def _ago(ts):
    s = max(0, datetime.now().timestamp() - ts)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    if s < 2592000:
        return f"{int(s // 86400)} days ago"
    return f"{int(s // 2592000)} months ago"


def _cb_new():
    load_project_data({}, clear=True)
    name = _default_project_name()
    ss["project_name"] = SAVED["project_name"] = name
    ss["nav_main"] = MAIN_TABS[0]
    ss["_flash"] = ("success", "New project created - it gets its own folder automatically.")


def _cb_open_path(rel):
    try:
        data = upgrade_legacy(json.loads((PROJECT_DIR / rel).read_text(encoding="utf-8")))
        load_project_data(data)
        if not ss.get("project_name"):
            ss["project_name"] = SAVED["project_name"] = Path(rel).stem
        _write_last(rel)
        ss["nav_main"] = MAIN_TABS[1]
        ss["_flash"] = ("success", f"Opened project: {rel}")
    except Exception as e:
        ss["_flash"] = ("error", f"Could not open project: {e}")


def _cb_upload():
    f = ss.get("ui_upload")
    if f is None:
        return
    try:
        load_project_data(upgrade_legacy(json.loads(f.getvalue().decode("utf-8"))))
        if not ss.get("project_name"):
            ss["project_name"] = SAVED["project_name"] = Path(f.name).stem
        ss["nav_main"] = MAIN_TABS[1]
        ss["_flash"] = ("success", f"Loaded project file: {f.name}")
    except Exception as e:
        ss["_flash"] = ("error", f"Invalid project file: {e}")


def _cb_example():
    for k, v in FEED_EXAMPLE.items():
        ss[k] = v
        SAVED[k] = v
    ss["_flash"] = ("success", "IP-PRO example loaded: NTPC water, VNX55EP-2 x 4, 46 m³/h.")


def _cb_copy_current(value):
    ss["cur_manual"] = round(float(value), 3)
    SAVED["cur_manual"] = ss["cur_manual"]


if "_booted" not in ss:
    ss["_booted"] = True
    if AUTOLOAD_LAST:
        try:
            rel = (PROJECT_DIR / ".last_project").read_text(encoding="utf-8").strip()
            load_project_data(json.loads((PROJECT_DIR / rel).read_text(encoding="utf-8")), clear=False)
        except Exception:
            pass
for _k, _v in SAVED.items():
    if _k not in ss:
        ss[_k] = _v


# ---- widget helpers: values live in plain data keys, widgets use "w_<key>" and sync through on_change ----
def _sync(key, wkey):
    ss[key] = ss[wkey]
    SAVED[key] = ss[wkey]


def _stored(key, default):
    return ss[key] if key in ss else SAVED.get(key, default)


def _prepare(key, cur):
    wkey = "w_" + key
    ss[key] = cur
    SAVED[key] = cur
    ss[wkey] = cur
    return wkey


def w_number(label, key, default=0.0, **kw):
    cur = _stored(key, default)
    is_int = isinstance(default, int) and not isinstance(default, bool)
    try:
        cur = int(cur) if is_int else float(cur)
    except (TypeError, ValueError):
        cur = default
    if kw.get("min_value") is not None:
        cur = max(cur, type(cur)(kw["min_value"]))
    if kw.get("max_value") is not None:
        cur = min(cur, type(cur)(kw["max_value"]))
    wkey = _prepare(key, cur)
    return st.number_input(label, key=wkey, on_change=_sync, args=(key, wkey), **kw)


def _w(fn, label, key, default, *pos, **kw):
    wkey = _prepare(key, _stored(key, default))
    return fn(label, *pos, key=wkey, on_change=_sync, args=(key, wkey), **kw)


def _choice(fn, label, options, key, default, **kw):
    options = list(options)
    if not options:
        options = ["-"]
    if default is None or default not in options:
        default = options[0]
    cur = _stored(key, default)
    if cur not in options:
        cur = default
    wkey = _prepare(key, cur)
    return fn(label, options, key=wkey, on_change=_sync, args=(key, wkey), **kw)


def w_select(label, options, key, default=None, **kw):
    return _choice(st.selectbox, label, options, key, default, **kw)


def w_radio(label, options, key, default=None, **kw):
    return _choice(st.radio, label, options, key, default, **kw)


def w_check(label, key, default=False, **kw):
    return _w(st.checkbox, label, key, default, **kw)


def w_text(label, key, default="", **kw):
    return _w(st.text_input, label, key, default, **kw)


def w_area(label, key, default="", **kw):
    return _w(st.text_area, label, key, default, **kw)


def w_unit_number(label, canon, default_canon, unit_key, units, **kw):
    """Number input in the chosen unit; the value is stored in the base unit (so unit changes never corrupt it)."""
    unit = ss.get(unit_key) or next(iter(units))
    to_d, from_d = units.get(unit, next(iter(units.values())))
    cur = float(_stored(canon, default_canon))
    ss[canon] = SAVED[canon] = cur
    wkey = "w_" + canon
    ss[wkey] = float(round(to_d(cur), 6))

    def _cb():
        v = float(from_d(ss[wkey]))
        ss[canon] = SAVED[canon] = v

    return st.number_input(label, key=wkey, on_change=_cb, **kw)


for _k, _v in {"project_name": _default_project_name(), "vendor": "Ionpure", "application": "Power", "ph": 7.0,
               "temp_c": 25.0, "flow_unit": "m³/h", "temp_unit": "°C", "pressure_unit": "bar", "hws": "No",
               "product_flow": 10.0, "n_modules": 1, "recovery_pct": 95.0, "cur_eff": 10.0,
               "cur_mode": "Use calculated start-up current", "sel_mode": "User selected"}.items():
    ss.setdefault(_k, _v)

# =====================================================
# NAVIGATION
# =====================================================
hdr_ph = st.empty()
if ss.get("nav_main") not in MAIN_TABS:
    ss["nav_main"] = MAIN_TABS[0]


def _cb_nav(key, value):
    ss[key] = value


try:
    _nav_box = st.container(key="topnav")
except TypeError:
    _nav_box = st.container()
with _nav_box:
    _cols = st.columns(len(MAIN_TABS) + (1 if REQUIRE_LOGIN else 0))
    for _i, (_col, _label) in enumerate(zip(_cols, MAIN_TABS)):
        with _col:
            st.button(_label, key=f"ui_nav_{_i}", on_click=_cb_nav, args=("nav_main", _label),
                      type="primary" if ss["nav_main"] == _label else "secondary")
    if REQUIRE_LOGIN:
        with _cols[-1]:
            st.button("🚪 Logout", key="ui_logout", on_click=_cb_logout)
main = ss["nav_main"].split(" ", 1)[1]

flash = ss.pop("_flash", None)
if flash:
    getattr(st, flash[0])(flash[1])
if ss.get("_theme_note"):
    st.info("A light-theme file (.streamlit/config.toml) was created. Stop and restart Streamlit once so every box, table and "
            "editor uses it.")


# =====================================================
# VIEW: PROJECTS
# =====================================================
def view_projects():
    page_title("📁 Projects")

    feed_, mod_ = feed_analysis(), selected_module()
    sys_ = system_calc(feed_, mod_)
    with card("Design Snapshot", "🎯"):
        tiles([("Product flow", f"{sys_.get('q_prod', 0):.2f} m³/h"), ("Temperature", f"{feed_['temp_c']:.1f} °C"),
               ("Conductivity @ 25 °C", f"{feed_['cond25']:.2f} µS/cm"), ("FCE", f"{feed_['fce']:.2f} µS/cm"),
               ("Module", f"{ss.get('vendor', '')} {mod_['module']} × {sys_['n']}" if mod_ else "none selected"),
               ("Total AC power", f"{sys_.get('ac_total_kwh_day', 0):.1f} kWh/day")])

    with card("Project Information", "📋"):
        c = st.columns(3)
        with c[0]:
            w_text("Project name", "project_name")
            w_text("Client", "pi_client")
        with c[1]:
            w_text("Location", "pi_location")
            w_text("Prepared by", "pi_engineer")
        with c[2]:
            w_select("Application", APPLICATIONS, "application", "Power")
            w_text("Date", "pi_date", datetime.now().strftime("%d %b %Y"))
        c = st.columns(3)
        with c[0]:
            w_text("Project number", "pi_number")
        with c[1]:
            w_text("Revision", "pi_revision", "0")
        w_area("Comments", "pi_comments", height=80)

    with card("Project File", "💾"):
        c = st.columns([1, 1, 1.2, 1.4])
        with c[0]:
            st.button("🆕 New Project", key="ui_new", on_click=_cb_new)
        with c[1]:
            if st.button("💾 Save now", key="ui_save"):
                ss["_save_clicked"] = True
        with c[2]:
            w_check("Auto-save to folder", "autosave_disk", True)
        with c[3]:
            st.download_button("⬇ Download project", data=project_json(),
                               file_name=f"{_safe_name(ss.get('project_name', 'Project'))}{PROJECT_EXT}",
                               mime="application/json", key="ui_dl_proj")
        st.file_uploader(f"Upload a project file ({PROJECT_EXT})", type=[PROJECT_EXT.strip("."), "json"],
                         key="ui_upload", on_change=_cb_upload)
        st.caption(f"Every project is stored in its own folder under: {PROJECT_DIR}")

    with card("All Projects", "🗂"):
        q = st.text_input("Search projects", key="ui_search", placeholder="Type part of a project, client or module name…")
        items = list_projects()
        if q:
            ql = q.lower()
            items = [p for p in items if ql in f"{p['name']} {p['client']} {p['module']} {p['vendor']}".lower()]
        if not items:
            st.info("No saved projects yet. Your current project is saved automatically.")
        else:
            md('<div class="lhead"></div>')
            h = st.columns([2.6, 1.8, 2.2, 1.2, 1.4, 1])
            for col, text in zip(h, ["Project", "Client", "Vendor · module", "Product flow", "Edited", ""]):
                col.markdown(f'<span class="lhead">{text}</span>', unsafe_allow_html=True)
            current = str(ss.get("_last_path", "")).replace("\\", "/")
            for p in items:
                r = st.columns([2.6, 1.8, 2.2, 1.2, 1.4, 1])
                is_cur = current.endswith(p["rel"])
                r[0].markdown(f"**{hesc(p['name'] or '')}**{' 🟢' if is_cur else ''}", unsafe_allow_html=True)
                r[1].markdown(hesc(str(p["client"] or "-")))
                r[2].markdown(hesc(f"{p['vendor'] or '-'} · {p['module'] or '-'}" + (f" × {p['n']}" if p["n"] else "")))
                r[3].markdown(f"{fmt(p['flow'] or 0, 1)} m³/h")
                r[4].markdown(_ago(p["mtime"]))
                r[5].button("Open", key=f"ui_open_{p['rel']}", on_click=_cb_open_path, args=(p["rel"],))


# =====================================================
# VIEW: FEED WATER
# =====================================================
def ion_block(title, table, feed):
    caco3 = {r["key"]: r["caco3"] for r in feed["rows"]}
    with card(title):
        h = st.columns([0.7, 1.7, 1.3])
        h[1].markdown('<span class="lhead">ppm as ion</span>', unsafe_allow_html=True)
        h[2].markdown('<span class="lhead">as CaCO₃</span>', unsafe_allow_html=True)
        for key, label, mw, z, lam in table:
            a, b, c = st.columns([0.7, 1.7, 1.3])
            a.markdown(f"**{label}**")
            with b:
                w_number(f"{label} (ppm as ion)", key, 0.0, label_visibility="collapsed", min_value=0.0, format="%.4g")
            c.markdown(f'<span class="eq">{caco3.get(key, 0.0):.3f}</span>', unsafe_allow_html=True)
        tot = sum(caco3.get(k[0], 0.0) for k in table)
        st.markdown(f"**Total: {tot:.3f} ppm as CaCO₃**")


def view_feed():
    page_title("💧 Module Feed Water")
    prof = vendor_profile(ss.get("vendor", "Ionpure"))

    with card("Import Water Analysis (IMS Excel)", "📂"):
        c = st.columns([4, 1])
        up = c[0].file_uploader("IMS Excel file", type=["xlsx"], key="ui_ims_upload", label_visibility="collapsed")
        if c[1].button("Load file", key="ui_ims_load"):
            if up is None:
                st.warning("Please select the IMS Excel file")
            else:
                try:
                    df = pd.read_excel(up, header=1, engine="openpyxl").dropna(how="all")
                    water = dict(zip(df["Species"].astype(str).str.strip(), df["Raw water"]))
                    mapping = {"Ammonium": "nh4", "Sodium": "na", "Potassium": "k", "Magnesium": "mg", "Calcium": "ca",
                               "Strontium": "sr", "Barium": "ba", "Fluoride": "f", "Chloride": "cl", "Sulfate": "so4",
                               "Nitrate": "no3", "Carbonate": "co3", "Bicarbonate": "hco3", "Bromide": "br",
                               "Boron": "boron", "Silica": "sio2", "CO2": "co2", "pH": "ph"}
                    for species, key in mapping.items():
                        v = water.get(species, 0)
                        v = 0.0 if pd.isna(v) else float(v)
                        if key == "boron":
                            v *= 1000            # mg/L in the IMS file -> ppb
                        if key == "ph" and v == 0:
                            v = 7.0
                        ss[key] = v
                        SAVED[key] = v
                    st.success("✅ IMS water analysis loaded")
                except Exception as e:
                    st.error(f"Could not read the file: {e}")

    with card("Feed Conditions", "⚙️"):
        c = st.columns([1.3, 1, 1, 1.2])
        with c[0]:
            w_select("Application", APPLICATIONS, "application", "Power")
        with c[1]:
            if prof["hws_option"]:
                w_radio("Hot water sanitation (HWS)", ["No", "Yes"], "hws", horizontal=True)
            else:
                st.caption(f"HWS is not an option for {ss.get('vendor')} modules.")
        with c[2]:
            st.button("Load IP-PRO example", key="ui_example", on_click=_cb_example)
        with c[3]:
            w_check("Calculate CO₂ from pH and HCO₃", "calc_co2", False)

    feed = feed_analysis()
    cols = st.columns(3)
    with cols[0]:
        ion_block("Cations", CATIONS, feed)
    with cols[1]:
        ion_block("Anions", ANIONS, feed)
    with cols[2]:
        with card("Other"):
            a, b = st.columns([2, 1])
            with a:
                w_number("B (ppb)", "boron", 0.0, min_value=0.0)
            w_number("SiO₂ (ppm as ion)", "sio2", 0.0, min_value=0.0, format="%.4g")
            if ss.get("calc_co2", False):
                ss["ui_view_co2"] = float(feed["co2"])
                st.number_input("CO₂ (ppm, calculated)", key="ui_view_co2", disabled=True, format="%.3f")
            else:
                w_number("CO₂ (ppm as ion)", "co2", 0.0, min_value=0.0, format="%.4g")
            w_number("H₂S (ppm as ion)", "h2s", 0.0, min_value=0.0)
            a, b = st.columns([2, 1])
            with a:
                w_number("pH", "ph", 7.0, min_value=0.0, max_value=14.0, format="%.2f")
            with b:
                st.markdown("Calc. pH")
                st.markdown(f"**{feed['ph_calc']:.2f}**" if feed["ph_calc"] else "**-**")
            w_number("TOC (ppm)", "toc", 0.0, min_value=0.0)
            a, b = st.columns([2, 1])
            tunits = {"°C": (lambda c_: c_, lambda v: v), "°F": (c_to_f, f_to_c)}
            with b:
                w_select("Unit", ["°C", "°F"], "temp_unit", "°C")
            with a:
                w_unit_number("Temperature", "temp_c", 25.0, "temp_unit", tunits, format="%.1f")

    feed = feed_analysis()
    with card("Feedwater Summary", "🧮"):
        cbe_cls = "good" if abs(feed["cbe"]) <= 5 else ("warn" if abs(feed["cbe"]) <= 10 else "bad")
        tiles([("Conductivity @ 25 °C", f"{feed['cond25']:.2f} µS/cm"), ("Feedwater conductivity equivalent (FCE)", f"{feed['fce']:.2f} µS/cm"),
               ("Total exchangeable anions (TEA)", f"{feed['tea']:.2f} ppm CaCO₃"),
               ("Total hardness", f"{feed['hardness']:.2f} ppm CaCO₃"), ("Cations / anions", f"{feed['cat_caco3']:.2f} / {feed['an_caco3']:.2f} ppm CaCO₃"),
               ("Charge balance", f"{feed['cbe']:+.1f} %", cbe_cls), ("CO₂ used", f"{feed['co2']:.2f} ppm"),
               ("Temperature", f"{feed['temp_c']:.1f} °C")])
        st.caption("FCE = conductivity + 2.8 × CO₂ (your original formula).  TEA = anions + CO₂ × 5.07 + SiO₂ + H₂S as CaCO₃ "
                   "(CO₂ factor calibrated to the IP-PRO sample).")


# =====================================================
# VIEW: MODULE SELECTION
# =====================================================
def view_module():
    page_title("🧩 Module Selection")
    flow_slot = st.container()          # reserves the spot at the very top; filled after the inputs below
    lib = load_library()
    mods, profiles = lib["modules"], lib["profiles"]

    left, right = st.columns([1.5, 1])
    with left:
        with card("System", "⚙️"):
            vendors = sorted({m["vendor"] for m in mods} | set(profiles))
            vendor = w_select("Vendor", vendors, "vendor", "Ionpure")
            vm = [m for m in mods if m["vendor"] == vendor]
            family = w_select("Module family", sorted({m["family"] for m in vm}), "mod_family")
            pfam = w_select("Product family", sorted({m["product_family"] for m in vm if m["family"] == family}), "mod_pfamily")
            names = [m["module"] for m in vm if m["family"] == family and m["product_family"] == pfam]
            w_select("Module size", names, "mod_name")
            mod = selected_module()

            c = st.columns(2)
            with c[0]:
                w_select("Flow unit", ["m³/h", "gpm"], "flow_unit", "m³/h")
            with c[1]:
                w_select("Pressure unit", ["bar", "psi"], "pressure_unit", "bar")
            funits = {"m³/h": (lambda q: q, lambda v: v), "gpm": (lambda q: q * GPM, lambda v: v / GPM)}
            w_unit_number(f"Product flow rate ({ss.get('flow_unit', 'm³/h')})", "product_flow", 10.0, "flow_unit", funits,
                          min_value=0.0, format="%.2f")
            w_radio("Number of modules", ["User selected", "Auto-select (minimum modules)"], "sel_mode", horizontal=True)
            if str(ss.get("sel_mode")).startswith("Auto") and mod:
                ss["ui_view_n"] = max(math.ceil(float(ss.get("product_flow", 0)) / mod["flow_max"] - 1e-9), 1)
                st.number_input("Number of modules (auto)", key="ui_view_n", disabled=True)
            else:
                w_number("Number of modules", "n_modules", 1, min_value=1)
            w_number("Recovery (%)", "recovery_pct", 95.0, min_value=50.0, max_value=99.9, format="%.1f")

    feed = feed_analysis()
    mod = selected_module()
    sysd = system_calc(feed, mod)
    checks = run_checks(feed, mod, sysd)
    prof = vendor_profile(ss.get("vendor"))

    with flow_slot:                     # filled after the inputs, so it is always up to date
        render_flow_panel(feed, mod, sysd, overall(checks))

    with right:
        with card("Feedwater Summary", "💧"):
            tiles([("Conductivity @ 25 °C", f"{feed['cond25']:.2f} µS/cm"), (f"FCE (limit basis: {prof['basis']})", f"{feed['fce']:.2f} µS/cm"),
                   ("TEA", f"{feed['tea']:.2f} ppm CaCO₃"), ("Hardness", f"{feed['hardness']:.2f} ppm CaCO₃"),
                   ("Temperature", f"{feed['temp_c']:.1f} °C")])
        if mod and sysd["ok"]:
            with card("Flow per module", "📏"):
                lo, hi, qm = mod["flow_min"], mod["flow_max"], sysd["q_mod"]
                cls = "good" if lo <= qm <= hi else "bad"
                f_u = ss.get("flow_unit", "m³/h")
                k = GPM if f_u == "gpm" else 1.0
                tiles([("Flow per module", f"{qm * k:.2f} {f_u}", cls), ("Allowed range", f"{lo * k:.1f} – {hi * k:.1f} {f_u}"),
                       ("Modules", sysd["n"]), ("Total product flow", f"{sysd['q_prod'] * k:.2f} {f_u}")])

    with card("Caution messages — red invalidates the projection", "⚠️"):          # below the input tables
        status_banner(checks)
        checklist(sorted(checks, key=lambda c: {"bad": 0, "warn": 1, "ok": 2}[c["level"]]))
        if mod and str(mod.get("source", "")).upper().startswith("TEMPLATE"):
            st.caption("⚠ " + mod["source"])

    with card(f"All {ss.get('vendor')} modules for this flow and feed water", "🧭"):
        df = fit_table(feed)
        if df.empty:
            st.info("No modules for this vendor. Add some on the Library page.")
        else:
            show_df(df, hide_index=True)
        st.caption(prof["note"])


# =====================================================
# VIEW: POWER
# =====================================================
def view_power():
    page_title("⚡ Power Calculator")
    feed = feed_analysis()
    mod = selected_module()
    if not mod:
        st.warning("Select a module on the Module Selection page first.")
        return
    prof = vendor_profile(mod["vendor"])
    left, mid = st.columns([1, 1])
    with left:
        with card("System Summary", "🧩"):
            sysd0 = system_calc(feed, mod)
            tiles([("Module type", mod["module"]), ("Total product flow", f"{sysd0['q_prod']:.2f} m³/h"),
                   ("Flow per module", f"{sysd0['q_mod']:.2f} m³/h"), ("Number of modules", sysd0["n"])])
        with card("Current", "🔌"):
            w_select("Current efficiency", CURRENT_EFFICIENCIES, "cur_eff", 10.0,
                     format_func=lambda v: f"{v:g} % - {ss.get('application', 'Power')}" if v == 10.0 else f"{v:g} %")
            w_radio("Current input select", ["Use calculated start-up current", "Manual current input"], "cur_mode")
            manual = str(ss.get("cur_mode")).startswith("Manual")
            c = st.columns([2, 1])
            with c[0]:
                w_number("Manual current input (A per module)", "cur_manual", 0.0, min_value=0.0, format="%.2f", disabled=not manual)
            with c[1]:
                md('<div style="height:.4rem"></div>')
                st.button("Copy calculated", key="ui_copy_i", on_click=_cb_copy_current,
                          args=(system_calc(feed, mod)["i_calc"],), disabled=not manual)
    with mid:
        with card("Feedwater Summary", "💧"):
            tiles([("Conductivity @ 25 °C", f"{feed['cond25']:.2f} µS/cm"), ("FCE", f"{feed['fce']:.2f} µS/cm"),
                   ("TEA", f"{feed['tea']:.2f} ppm CaCO₃"), ("Hardness", f"{feed['hardness']:.2f} ppm CaCO₃"),
                   ("Temperature", f"{feed['temp_c']:.1f} °C")])

    sysd = system_calc(feed, mod)
    all_checks = run_checks(feed, mod, sysd)
    with card("Estimated Power Requirements", "📈"):
        cur_label = "Manual current (used)" if sysd["manual"] else "Start-up DC current / module (used)"
        i_cls = "bad" if sysd["i_used"] > mod["i_max"] else ("warn" if sysd["manual"] and sysd["i_used"] < sysd["i_calc"] * 0.9 else "good")
        tiles([("AC power / module", f"{sysd['ac_kw']:.3f} kW"), ("Total AC power (24/7)", f"{sysd['ac_total_kwh_day']:.2f} kWh/day"),
               ("DC energy (imperial)", f"{sysd['dc_kwh_m3'] * 3.78541:.3f} kWh/kgal"), ("DC energy (metric)", f"{sysd['dc_kwh_m3']:.3f} kWh/m³"),
               ("DC voltage / module", f"{sysd['volt']:.1f} V"), (cur_label, f"{sysd['i_used']:.2f} A", i_cls),
               ("Calculated start-up current", f"{sysd['i_calc']:.2f} A"), ("Module maximum current", f"{mod['i_max']:.1f} A")])
        st.caption(f"* Assumes {prof['psu_name']}.  Current = Q × TEA × F ÷ (current efficiency × effective cell pairs); "
                   f"the DC voltage is the module's rated operating voltage (it does not change with current, as in IP-PRO).")

    with card("Caution messages — red invalidates the projection", "⚠️"):          # below the tables
        status_banner(all_checks, "Projection")
        checklist(sorted(all_checks, key=lambda c: {"bad": 0, "warn": 1, "ok": 2}[c["level"]]))


# =====================================================
# VIEW: OUTPUT
# =====================================================
def view_output():
    page_title("📊 Output")
    feed = feed_analysis()
    mod = selected_module()
    if not mod:
        st.warning("Select a module on the Module Selection page first.")
        return
    sysd = system_calc(feed, mod)
    prod = product_quality(feed, mod)
    checks = run_checks(feed, mod, sysd)

    p_u = ss.get("pressure_unit", "bar")
    dp = sysd["dp"] * (BAR_PSI if p_u == "psi" else 1.0)
    f_u = ss.get("flow_unit", "m³/h")
    k = GPM if f_u == "gpm" else 1.0
    c = st.columns(3)
    with c[0]:
        with card("Feedwater Summary", "💧"):
            tiles([("Conductivity @ 25 °C", f"{feed['cond25']:.2f} µS/cm"), ("FCE", f"{feed['fce']:.2f} µS/cm"),
                   ("TEA", f"{feed['tea']:.2f} ppm CaCO₃"), ("Hardness", f"{feed['hardness']:.2f} ppm CaCO₃"),
                   ("Temperature", f"{feed['temp_c']:.1f} °C")])
        with card("Product Quality Summary", "💎"):
            tiles([("Resistivity", f"{prod['resistivity']:.1f} MΩ·cm"), ("Conductivity", f"{prod['cond']:.3f} µS/cm")])
    with c[1]:
        with card("System Summary", "🧩"):
            tiles([("Module type", mod["module"]), ("Total feed flow", f"{sysd['q_feed'] * k:.2f} {f_u}"),
                   ("Total reject flow", f"{sysd['q_reject'] * k:.2f} {f_u}"), ("Total product flow", f"{sysd['q_prod'] * k:.2f} {f_u}"),
                   ("Flow per module", f"{sysd['q_mod'] * k:.2f} {f_u}"), ("Number of modules", sysd["n"]),
                   ("Recovery", f"{sysd['rec']:.1f} %"), ("Salt rejection", f"{sysd['salt_rejection']:.1f} %"),
                   ("Dilute pressure drop", f"{dp:.2f} {p_u}")])
    with c[2]:
        with card("Estimated Power Requirements", "⚡"):
            tiles([("AC power / module", f"{sysd['ac_kw']:.3f} kW"), ("Total AC (24/7)", f"{sysd['ac_total_kwh_day']:.2f} kWh/day"),
                   ("DC energy", f"{sysd['dc_kwh_m3']:.3f} kWh/m³"), ("DC voltage / module", f"{sysd['volt']:.1f} V"),
                   ("DC current / module", f"{sysd['i_used']:.2f} A")])

    with card("Feed vs Product (ppb as ion)", "🔬"):
        if prod["rows"]:
            show_df(pd.DataFrame([{"Species": r[0], "Feed (ppb)": round(r[2], 2), "Product (ppb)": round(r[3], 3)} for r in prod["rows"]]),
                    hide_index=True)
        else:
            st.info("Enter the feed water analysis first.")
    with card("Caution messages — red invalidates the projection", "⚠️"):
        status_banner(checks, "Projection")
        checklist(sorted(checks, key=lambda c_: {"bad": 0, "warn": 1, "ok": 2}[c_["level"]]))


# =====================================================
# VIEW: REPORT
# =====================================================
def render_edi_effluent(feed, mod, sysd, prod):
    eff = effluent_water(feed, mod, sysd, prod)
    with card("Treated Water after EDI (Product & Reject)", "💎"):
        if not eff["ok"]:
            st.info("Select a module on the Module Selection page to see the EDI product and reject water.")
            return
        f_u = ss.get("flow_unit", "m³/h")
        k = GPM if f_u == "gpm" else 1.0
        sp = {r["species"]: r for r in eff["rows"]}

        def ppb(name):
            return f"{sp[name]['prod_ppb']:.3f} ppb" if name in sp else "-"

        sub("Flows")
        tiles([("Feed flow", f"{eff['q_feed'] * k:.2f} {f_u}"), ("Product flow", f"{eff['q_prod'] * k:.2f} {f_u}"),
               ("Reject (concentrate) flow", f"{eff['q_reject'] * k:.2f} {f_u}"), ("Recovery", f"{eff['rec']:.1f} %")])
        sub("Product (effluent) quality")
        tiles([("Resistivity", f"{prod['resistivity']:.1f} MΩ·cm"), ("Conductivity @ 25 °C", f"{prod['cond']:.3f} µS/cm"),
               ("Sum of ions in product", f"{eff['prod_ions_ppb']:.2f} ppb"), ("Silica (SiO₂)", ppb("SiO2")),
               ("Boron (B)", ppb("B")), ("CO₂", ppb("CO2")), ("Temperature", f"{feed['temp_c']:.1f} °C")])
        sub("Feed vs EDI product (ppb as ion)")
        if eff["rows"]:
            show_df(pd.DataFrame([{"Species": r["species"], "Feed (ppb)": fmt(r["feed_ppb"], 2), "Product (ppb)": fmt(r["prod_ppb"], 3),
                                   "Removal (%)": "-" if r["removal"] is None else fmt(r["removal"], 2)} for r in eff["rows"]]),
                    hide_index=True)
        else:
            st.info("Enter the feed water analysis on the Feed Water page.")
        sub("Reject (concentrate) estimate")
        if eff["reject_rows"]:
            tiles([("Estimated reject conductivity (ions only)", f"{eff['reject_cond']:.1f} µS/cm")])
            show_df(pd.DataFrame([{"Species": r["species"], "Feed (mg/L)": fmt(r["feed_mgl"], 3), "Reject (mg/L)": fmt(r["reject_mgl"], 3),
                                   "Concentration factor": "-" if r["factor"] is None else fmt(r["factor"], 1)} for r in eff["reject_rows"]]),
                    hide_index=True)
        else:
            st.info("No reject stream at 100 % recovery.")
        st.caption("Product values use the module's leakage fractions (resistivity is capped at 18.2 MΩ·cm). The reject is a mass-balance estimate "
                   "(everything removed from the dilute stream leaves in the reject); reject pH, scaling and conductivity at high ionic "
                   "strength are not modelled.")


def view_report():
    page_title("📄 Report")
    feed = feed_analysis()
    mod = selected_module()
    sysd = system_calc(feed, mod)
    checks = run_checks(feed, mod, sysd)
    status_banner(checks, "Design")
    with card("Get Report", "🖨"):
        c = st.columns([1.3, 1.3, 2])
        try:
            pdf = build_pdf_report()
            with c[0]:
                st.download_button("📄 Download PDF report", data=pdf,
                                   file_name=f"{_safe_name(ss.get('project_name', 'EDI'))}_Report.pdf",
                                   mime="application/pdf", key="ui_report_pdf")
            with c[1]:
                if st.button("💾 Save PDF in project folder", key="ui_pdf_folder"):
                    try:
                        p = project_path().parent / f"{_safe_name(ss.get('project_name'))}_Report.pdf"
                        p.parent.mkdir(parents=True, exist_ok=True)
                        p.write_bytes(pdf)
                        st.success(f"Saved: {p}")
                    except OSError as e:
                        st.error(f"Could not save: {e}")
        except Exception as e:
            st.error(f"Could not build the PDF report: {e}")
        st.caption("The report contains the feed water, module selection, design checks, power and product quality.")
    render_edi_effluent(feed, mod, sysd, product_quality(feed, mod))
    with card("Report contents", "📋"):
        tiles([("Project", ss.get("project_name", "")), ("Vendor / module", f"{ss.get('vendor', '')} / {ss.get('mod_name', '')}"),
               ("Modules", sysd.get("n", 0)), ("Product flow", f"{sysd.get('q_prod', 0):.2f} m³/h")])


# =====================================================
# VIEW: LIBRARY
# =====================================================
def view_library():
    page_title("📚 Module Library")
    lib = load_library()
    st.warning("Ionpure **MX / LX / VNX** modules come from your original EDI code (voltage and current are used to derive "
               "the calculation constants); **VNX55EP-2** is calibrated to an IP-PRO run. **SnowPure / Veolia / MEGA / Custom** "
               "hold TEMPLATE values - replace them with datasheet numbers before using the results for design.")
    with card("Modules (add rows to add modules)", "🧱"):
        df = pd.DataFrame(lib["modules"])[LIB_COLUMNS]
        try:
            edited = st.data_editor(df, num_rows="dynamic", width="stretch", key="ui_lib_editor", hide_index=True)
        except TypeError:
            edited = st.data_editor(df, num_rows="dynamic", use_container_width=True, key="ui_lib_editor", hide_index=True)
        st.caption("flow_min / flow_max = product flow per module (m³/h) · leak_* = fraction of the feed that leaks into the product · "
                   "n_eff = effective cell pairs (calibration constant) · voltage = DC operating voltage per module (V) · i_max = maximum current (A).")
    with card("Vendor settings", "🏭"):
        pdf_ = pd.DataFrame([{"vendor": v, "basis": p.get("basis", "FCE"), "psu_eff_%": round(p.get("psu_eff", 0.9) * 100, 1),
                              "psu_name": p.get("psu_name", ""), "hws_option": bool(p.get("hws_option", False)),
                              "note": p.get("note", "")} for v, p in lib["profiles"].items()])
        try:
            pedit = st.data_editor(pdf_, num_rows="dynamic", width="stretch", key="ui_prof_editor", hide_index=True)
        except TypeError:
            pedit = st.data_editor(pdf_, num_rows="dynamic", use_container_width=True, key="ui_prof_editor", hide_index=True)
        st.caption("basis = FCE or Conductivity (what the module feed limit is checked against) · psu_eff_% = power-supply efficiency · "
                   "hws_option = vendor offers hot water sanitation.")
    c = st.columns([1, 1, 1, 1])
    with c[0]:
        if st.button("💾 Save library", key="ui_lib_save"):
            try:
                mods = [_clean_module(r) for r in edited.to_dict("records") if str(r.get("vendor") or "").strip() and str(r.get("module") or "").strip()]
                profs = {}
                for r in pedit.to_dict("records"):
                    if str(r.get("vendor") or "").strip():
                        profs[str(r["vendor"]).strip()] = {
                            "basis": r.get("basis") if r.get("basis") in ("FCE", "Conductivity") else "FCE",
                            "psu_eff": min(max(float(r.get("psu_eff_%") or 90.0) / 100, 0.5), 1.0),
                            "psu_name": str(r.get("psu_name") or ""), "hws_option": bool(r.get("hws_option")),
                            "note": str(r.get("note") or "")}
                save_library(mods, profs)
                st.success(f"Library saved ({len(mods)} modules).")
            except Exception as e:
                st.error(f"Could not save: {e}")
    with c[1]:
        if st.button("↩ Reset to built-in", key="ui_lib_reset"):
            try:
                LIB_FILE.unlink()
            except OSError:
                pass
            st.success("Built-in library restored - reload the page.")
    with c[2]:
        st.download_button("⬇ Export library", data=json.dumps({"modules": lib["modules"], "profiles": lib["profiles"]}, indent=2),
                           file_name="module_library.json", mime="application/json", key="ui_lib_dl")
    with c[3]:
        up = st.file_uploader("Import library (.json)", type=["json"], key="ui_lib_up", label_visibility="collapsed")
        if up is not None and st.button("Import", key="ui_lib_import"):
            try:
                d = json.loads(up.getvalue().decode("utf-8"))
                save_library(d.get("modules", []), d.get("profiles", {}))
                st.success("Library imported - reload the page.")
            except Exception as e:
                st.error(f"Invalid library file: {e}")


# =====================================================
# DISPATCH
# =====================================================
{"Projects": view_projects, "Feed Water": view_feed, "Module Selection": view_module, "Power": view_power,
 "Output": view_output, "Report": view_report, "Library": view_library}[main]()

# =====================================================
# AUTO-SAVE + HEADER
# =====================================================
save_clicked = ss.pop("_save_clicked", False)
autosave_disk = ss.get("autosave_disk", True)
body_hash = hashlib.md5(json.dumps(collect_project(), sort_keys=True, default=str).encode()).hexdigest()
target = str(project_path())
if save_clicked or (autosave_disk and (body_hash != ss.get("_last_hash") or target != ss.get("_last_path"))):
    if save_to_disk() is not None:
        ss["_last_hash"] = body_hash

if ss.get("_disk_error"):
    status_txt, chip_cls = "⚠ not saved to folder", "chip"
else:
    status_txt = f"✅ Auto-saved {ss['_last_saved_at']}" if ss.get("_last_saved_at") else "Auto-save ready"
    chip_cls = "chip ok"

hdr_ph.markdown(f'<div class="mdw"><div class="hdr"><div>{logo_html()}</div></div></div>', unsafe_allow_html=True)''',
}
EMBEDDED_MODULES = {
    "water_chemistry": r'''"""
water_chemistry.py - ion / charge-balance / pH helpers for HSKH Ultrafiltration Design.

Pure Python (no Streamlit), so it can be tested on its own.  Water is a dict of mg/L values using
the same keys as the app:  ca mg na k ammonium ba sr iron manganese  (cations)
                           hco3 co3 so4 cl no3 fluoride              (anions)
                           silica boron                              (weak acids, neutral at feed pH)
"""
from math import log10

# key: (label, type, molar mass g/mol, charge, equivalent conductance S·cm²/eq at 25 °C)
IONS = {
    "ca":         ("Calcium (Ca²⁺)",       "cation", 40.078, 2, 59.5),
    "mg":         ("Magnesium (Mg²⁺)",     "cation", 24.305, 2, 53.1),
    "na":         ("Sodium (Na⁺)",         "cation", 22.990, 1, 50.1),
    "k":          ("Potassium (K⁺)",       "cation", 39.098, 1, 73.5),
    "ammonium":   ("Ammonium (NH₄⁺)",      "cation", 18.039, 1, 73.5),
    "ba":         ("Barium (Ba²⁺)",        "cation", 137.327, 2, 63.6),
    "sr":         ("Strontium (Sr²⁺)",     "cation", 87.620, 2, 59.4),
    "iron":       ("Iron (Fe²⁺)",          "cation", 55.845, 2, 54.0),
    "manganese":  ("Manganese (Mn²⁺)",     "cation", 54.938, 2, 53.5),
    "hco3":       ("Bicarbonate (HCO₃⁻)",  "anion", 61.017, 1, 44.5),
    "co3":        ("Carbonate (CO₃²⁻)",    "anion", 60.009, 2, 69.3),
    "so4":        ("Sulfate (SO₄²⁻)",      "anion", 96.060, 2, 80.0),
    "cl":         ("Chloride (Cl⁻)",       "anion", 35.453, 1, 76.3),
    "no3":        ("Nitrate (NO₃⁻)",       "anion", 62.005, 1, 71.4),
    "fluoride":   ("Fluoride (F⁻)",        "anion", 18.998, 1, 54.4),
}
ION_KEYS = tuple(IONS)

SILICA_MW, SILICA_PKA = 60.084, 9.80      # SiO2 -> HSiO3-
BORON_MW, BORON_PKA = 10.811, 9.24        # B    -> B(OH)4-
AMMONIUM_PKA = 9.25                        # NH4+ <-> NH3

# balancing methods: (cation to add, anion to add) or "hco3"
BALANCE_METHODS = {
    "Na⁺ / Cl⁻  (add salt)": ("na", "cl"),
    "Ca²⁺ / SO₄²⁻  (add gypsum-type ions)": ("ca", "so4"),
    "HCO₃⁻  (adjust bicarbonate)": "hco3",
}


def _f(w, key):
    try:
        return float(w.get(key, 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def eq_weight(key):
    """mg per meq for an ion."""
    _, _, mw, z, _ = IONS[key]
    return mw / z


def meq_per_l(key, mgl):
    return mgl / eq_weight(key)


def pkw(temp_c=25.0):
    t = temp_c + 273.15
    return 4470.99 / t - 6.0875 + 0.01706 * t


def pk1(temp_c=25.0):
    """First dissociation constant of carbonic acid (H2CO3* <-> H+ + HCO3-)."""
    t = temp_c + 273.15
    return 3404.71 / t + 0.032786 * t - 14.8435


# -----------------------------------------------------
# Charge balance
# -----------------------------------------------------
def analyze(w, ph=7.0, temp_c=25.0):
    """Full ion balance. Returns a dict with meq/L per ion, totals, charge-balance error and
    the derived quantities (TDS, hardness, alkalinity, conductivity, ionic strength)."""
    cations, anions, rows = {}, {}, []

    for key, (label, kind, mw, z, lam) in IONS.items():
        mg_l = _f(w, key)
        meq = mg_l * z / mw
        if key == "ammonium":                       # only NH4+ is charged; NH3 is neutral
            meq *= 1 / (1 + 10 ** (ph - AMMONIUM_PKA))
        (cations if kind == "cation" else anions)[key] = meq
        rows.append((key, label, kind, mg_l, meq))

    # H+ / OH-
    h_meq = 1000 * 10 ** (-ph)
    oh_meq = 1000 * 10 ** (ph - pkw(temp_c))
    cations["h"], anions["oh"] = h_meq, oh_meq
    rows.append(("h", "Hydrogen (H⁺)", "cation", h_meq * 1.008, h_meq))
    rows.append(("oh", "Hydroxide (OH⁻)", "anion", oh_meq * 17.007, oh_meq))

    # weak acids: only the ionised fraction carries charge (matters above pH ~8.5)
    si_frac = 1 / (1 + 10 ** (SILICA_PKA - ph))
    b_frac = 1 / (1 + 10 ** (BORON_PKA - ph))
    anions["silicate"] = _f(w, "silica") / SILICA_MW * si_frac
    anions["borate"] = _f(w, "boron") / BORON_MW * b_frac
    rows.append(("silicate", "Silicate (HSiO₃⁻)", "anion", _f(w, "silica") * si_frac, anions["silicate"]))
    rows.append(("borate", "Borate (B(OH)₄⁻)", "anion", _f(w, "boron") * b_frac, anions["borate"]))

    cat_total = sum(cations.values())
    an_total = sum(anions.values())
    diff = cat_total - an_total
    cbe = diff / (cat_total + an_total) * 100 if (cat_total + an_total) > 0 else 0.0
    status = "OK" if abs(cbe) <= 5 else ("Review" if abs(cbe) <= 10 else "Fail")

    tds = sum(_f(w, k) for k in ION_KEYS) + _f(w, "silica") + _f(w, "boron")
    hardness = _f(w, "ca") * 2.497 + _f(w, "mg") * 4.118                     # mg/L as CaCO3
    alkalinity = (anions["hco3"] + anions["co3"] + oh_meq - h_meq) * 50.04     # mg/L as CaCO3

    # equivalent-conductance estimate (+/- 10 %)
    conductivity = sum(meq * IONS[k][4] for k, meq in {**cations, **anions}.items() if k in IONS)
    conductivity += h_meq * 349.8 + oh_meq * 198.6

    ionic_strength = 0.5 * sum(_f(w, k) / 1000 / IONS[k][2] * IONS[k][3] ** 2 for k in ION_KEYS)

    return {
        "cations": cations, "anions": anions, "rows": rows,
        "cation_total": cat_total, "anion_total": an_total, "diff_meq": diff,
        "cbe_pct": cbe, "status": status,
        "tds": tds, "hardness": hardness, "alkalinity": alkalinity,
        "conductivity": conductivity, "ionic_strength": ionic_strength,
        "h_meq": h_meq, "oh_meq": oh_meq,
    }


def auto_balance(w, ph=7.0, temp_c=25.0, method=None):
    """Return the change (mg/L) needed to make cations = anions.
    {"changes": {key: new_mgl}, "residual_meq": float, "diff_meq": float}"""
    method = method or next(iter(BALANCE_METHODS))
    res = analyze(w, ph, temp_c)
    diff = res["diff_meq"]                 # + = excess cations, - = excess anions
    out = {"changes": {}, "residual_meq": 0.0, "diff_meq": diff, "method": method}
    if abs(diff) < 1e-9:
        return out

    target = BALANCE_METHODS[method]
    if target == "hco3":
        cur = _f(w, "hco3")
        new = max(0.0, cur + diff * eq_weight("hco3"))
        out["changes"]["hco3"] = new
        out["residual_meq"] = diff - (new - cur) / eq_weight("hco3")
    else:
        cation_key, anion_key = target
        if diff > 0:                       # too many cations -> add anion
            out["changes"][anion_key] = _f(w, anion_key) + diff * eq_weight(anion_key)
        else:                              # too many anions  -> add cation
            out["changes"][cation_key] = _f(w, cation_key) - diff * eq_weight(cation_key)
    return out


# -----------------------------------------------------
# pH / carbonate system
# -----------------------------------------------------
def co2_from_ph(hco3_mgl, ph, temp_c=25.0):
    """Free CO2 (mg/L) in equilibrium with HCO3- at a given pH."""
    mol_hco3 = hco3_mgl / 1000 / IONS["hco3"][2]
    return mol_hco3 * 10 ** (pk1(temp_c) - ph) * 44.009 * 1000


def ph_from_co2(hco3_mgl, co2_mgl, temp_c=25.0):
    """pH from HCO3- and free CO2 (None if either is zero)."""
    if hco3_mgl <= 0 or co2_mgl <= 0:
        return None
    mol_hco3 = hco3_mgl / 1000 / IONS["hco3"][2]
    mol_co2 = co2_mgl / 1000 / 44.009
    return pk1(temp_c) + log10(mol_hco3 / mol_co2)


def ph_for_neutrality(w, temp_c=25.0, lo=2.0, hi=12.0):
    """pH at which cations = anions (None when the ions alone cannot be balanced by pH)."""
    f = lambda p: analyze(w, p, temp_c)["diff_meq"]
    flo, fhi = f(lo), f(hi)
    if flo * fhi > 0:
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        fm = f(mid)
        if flo * fm <= 0:
            hi = mid
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


# -----------------------------------------------------
# Cleaning chemistry (CEB / CIP): strong acid / base needed to reach a target pH
# -----------------------------------------------------
def pk2(temp_c=25.0):
    """Second dissociation constant of carbonic acid (HCO3- <-> H+ + CO3 2-)."""
    t = temp_c + 273.15
    return 2902.39 / t + 0.02379 * t - 6.4980


def carbonate_alk_meq(ct_mmol, ph, temp_c=25.0):
    """Carbonate alkalinity (meq/L) of a closed carbonate system with total carbonate ct (mmol/L)."""
    h = 10 ** (-ph)
    k1, k2 = 10 ** (-pk1(temp_c)), 10 ** (-pk2(temp_c))
    d = h * h + k1 * h + k1 * k2
    return ct_mmol * (k1 * h + 2 * k1 * k2) / d


def weak_alk_meq(w, ph):
    """Alkalinity (meq/L) carried by borate, silicate and ammonia at a given pH."""
    borate = _f(w, "boron") / BORON_MW / (1 + 10 ** (BORON_PKA - ph))
    silicate = _f(w, "silica") / SILICA_MW / (1 + 10 ** (SILICA_PKA - ph))
    ammonia = _f(w, "ammonium") / IONS["ammonium"][2] / (1 + 10 ** (AMMONIUM_PKA - ph))   # NH3 is the base
    return borate + silicate + ammonia


def cleaning_demand(w, feed_ph, acid_ph=2.0, base_ph=12.0, temp_c=25.0, feed_temp_c=None):
    """Strong acid and strong base (meq/L = mmol/L) needed to bring the feed/filtrate to a target pH.

    Uses alkalinity balance: acid = Alk(feed) - Alk(acid pH),  base = Alk(base pH) - Alk(feed).
    Total carbonate (HCO3 + CO3 + CO2) is conserved, so:
      * pH 2  : acid = alkalinity + 10 mmol/L H+           (works even when no carbonate is entered)
      * pH 12 : base = HCO3 + 2 x CO2 + 10 mmol/L OH- (+ borate / silicate / ammonia)  - carbonate counts 0
    temp_c = temperature of the cleaning solution (sets Kw: pH 12 needs 10 mmol/L OH- at 25 C but only ~6 at 19 C);
    feed_temp_c = temperature at which the feed pH was measured (defaults to temp_c).
    w needs keys hco3, co3, co2, boron, silica, ammonium (mg/L)."""
    hco3 = _f(w, "hco3") / IONS["hco3"][2]
    co3 = _f(w, "co3") / IONS["co3"][2]
    co2 = _f(w, "co2") / 44.009
    ct = hco3 + co3 + co2

    ft = temp_c if feed_temp_c is None else feed_temp_c

    def oh_minus_h(ph, t):
        return 1000 * (10 ** (ph - pkw(t)) - 10 ** (-ph))

    alk_feed = hco3 + 2 * co3 + weak_alk_meq(w, feed_ph) + oh_minus_h(feed_ph, ft)

    def alk_at(ph):
        return carbonate_alk_meq(ct, ph, temp_c) + weak_alk_meq(w, ph) + oh_minus_h(ph, temp_c)

    return {"acid_meq": max(0.0, alk_feed - alk_at(acid_ph)),
            "base_meq": max(0.0, alk_at(base_ph) - alk_feed),
            "acid_h_meq": 1000 * 10 ** (-acid_ph),                     # free H+ left at the target pH
            "base_oh_meq": 1000 * 10 ** (base_ph - pkw(temp_c)),      # free OH- at the target pH and temperature
            "alk_feed_meq": alk_feed, "alk_feed_caco3": alk_feed * 50.04}


if __name__ == "__main__":
    water = {"ca": 40, "mg": 12, "na": 30, "k": 5, "hco3": 150, "so4": 40, "cl": 40, "no3": 5}
    r = analyze(water, 7.5)
    print(f"cations {r['cation_total']:.3f}  anions {r['anion_total']:.3f}  CBE {r['cbe_pct']:.2f}% ({r['status']})")
    print(f"TDS {r['tds']:.1f}  hardness {r['hardness']:.1f}  alk {r['alkalinity']:.1f}  "
          f"EC {r['conductivity']:.0f}  I {r['ionic_strength']:.4f}")
    b = auto_balance(water, 7.5)
    print("balance:", b["changes"])
    print("CO2 @ pH 7.5:", round(co2_from_ph(150, 7.5), 2), "mg/L")''',
    "ultrapro_ui": r'''"""
ultrapro_ui.py  -  ONE file: theme + banner + top navigation + vendor database
Put next to your main script, then see the 4 small edits at the bottom.
"""
import streamlit as st
from streamlit_option_menu import option_menu


# =====================================================
# 1. PAGE SETUP  (call FIRST, before any other st.* command)
# =====================================================
def setup_page():
    st.set_page_config(page_title="UltraPRO", page_icon="🔷", layout="wide")


# =====================================================
# 2. THEME
# =====================================================
def apply_theme():
    st.markdown("""
    <style>
    .stApp { background: linear-gradient(180deg,#EAF1FA 0%,#F8FAFD 40%,#FFFFFF 100%); }
    .main .block-container { max-width:1200px; padding-top:1rem; padding-bottom:1rem; }

    .app-banner {
        background: linear-gradient(90deg,#0B2545 0%,#134074 60%,#0A6ED1 100%);
        color:white; padding:18px 28px; border-radius:12px; margin-bottom:14px;
        display:flex; justify-content:space-between; align-items:center;
        box-shadow:0 4px 14px rgba(11,37,69,.25);
    }
    .app-banner h1 { margin:0; font-size:30px; color:white; }
    .app-banner span { font-size:14px; opacity:.85; }

    div[data-testid="stVerticalBlockBorderWrapper"] {
        background:white; border-radius:12px; box-shadow:0 2px 8px rgba(0,0,0,.06);
    }

    .stTabs [data-baseweb="tab-list"] { gap:6px; border-bottom:2px solid #D6E2F0; }
    .stTabs [data-baseweb="tab"] {
        background:#E3ECF7; border-radius:10px 10px 0 0;
        padding:10px 22px; font-weight:600; color:#134074;
    }
    .stTabs [aria-selected="true"] { background:#0A6ED1 !important; color:white !important; }

    [data-testid="stMetric"] {
        background:white; border-left:5px solid #0A6ED1;
        padding:10px 14px; border-radius:8px; box-shadow:0 1px 5px rgba(0,0,0,.08);
    }
    [data-testid="stMetricValue"] { font-size:30px !important; }
    [data-testid="stMetricLabel"] { font-size:16px !important; }

    .stButton>button {
        background:#0A6ED1; color:white; border-radius:8px; border:none;
        font-weight:600; padding:.5rem 1.2rem;
    }
    .stButton>button:hover { background:#134074; color:white; }

    h3 { font-size:24px !important; color:#0B2545; }
    label { font-size:15px !important; font-weight:600 !important; }
    div[data-testid="stNumberInput"], div[data-testid="stSelectbox"] { max-width:260px; }
    div[data-testid="stNumberInput"] input { text-align:center; }

    section[data-testid="stSidebar"] { background:#0B2545; }
    section[data-testid="stSidebar"] * { color:#E8F0FA; }

    #MainMenu, footer { visibility:hidden; }
    </style>
    """, unsafe_allow_html=True)


def banner(title="🔷 UltraPRO", subtitle="Ultrafiltration Design Software"):
    st.markdown(
        f'<div class="app-banner"><h1>{title}</h1><span>{subtitle}</span></div>',
        unsafe_allow_html=True,
    )


# =====================================================
# 3. TOP NAVIGATION
# =====================================================
PAGES = ["Feed Water", "Design", "Configuration", "Backwash", "CEB", "CIP",
         "Additional Settings", "Effluent Water", "Summary"]
ICONS = ["droplet", "diagram-3", "gear", "arrow-repeat", "beaker", "tools",
         "sliders", "droplet-fill", "file-earmark-text"]


def top_nav():
    return option_menu(
        menu_title=None, options=PAGES, icons=ICONS,
        orientation="horizontal", key="page",
        styles={
            "container": {"padding": "4px", "background-color": "#FFFFFF",
                          "border-radius": "12px",
                          "box-shadow": "0 2px 8px rgba(0,0,0,.08)"},
            "icon": {"color": "#0A6ED1", "font-size": "16px"},
            "nav-link": {"font-size": "14px", "font-weight": "600",
                         "margin": "2px", "--hover-color": "#E3ECF7"},
            "nav-link-selected": {"background-color": "#0A6ED1", "color": "white"},
        },
    )


# =====================================================
# 4. VENDOR DATABASE   Vendor -> Technology -> Module
# =====================================================
# verified=True  : process values (flux, backwash, CEB, forward flush, air, CIP)
#                  come from your own DuPont/WAVE data.
# verified=False : geometry/material taken from public manufacturer or regulator
#                  documents (see 'note'); process values are GENERIC placeholders
#                  -> confirm with the manufacturer's design guideline.
CUSTOM_VENDOR = "Other / Custom module"


def _m(area, length, tmp, material, mode, mounting, orient, fid,
       flux, bw, ceb, ff, air, cip, verified=True, note=""):
    return dict(area=area, length=length, tmp=tmp, material=material,
                mode=mode, mounting=mounting, orientation=orient, id=fid,
                flux_gfd=flux, backwash_gfd=bw, ceb_gfd=ceb,
                forward_flush=ff, air_flow=air, cip_recycle=cip,
                verified=verified, note=note)


GENERIC = dict(flux=40.0, bw=60.0, ceb=60.0, ff=0.0, air=0.0, cip=0.0)


def _ds(area, length, material, mode, orient, fid, note, tmp="N/A", mounting="N/A", **over):
    """Datasheet-only module: geometry is sourced, process values are placeholders."""
    p = {**GENERIC, **over}
    return _m(area, length, tmp, material, mode, mounting, orient, fid,
              p["flux"], p["bw"], p["ceb"], p["ff"], p["air"], p["cip"],
              verified=False, note=note)


def _pvdf(area, length, mounting, ff, air, cip, tmp=0.7, fid=0.7):
    return _m(area, length, tmp, "PVDF", "Out-In", mounting, "Vertical",
              fid, 41.23, 58.9, 58.9, ff, air, cip, note="From your DuPont/WAVE data")


def _pes(area, length, mounting, cip, orient="Vertical"):
    return _m(area, length, 1.0, "PESm", "In-Out", mounting, orient,
              0.9, 44.18, 135.474, 70.682, 0.0, 0.0, cip, note="From your DuPont/WAVE data")


VENDORS = {
    "DuPont (IntegraTec / Inge)": {
        "PVDF Out-In": {
            "IntegraTec XP 77 IP":     _pvdf(77, 2491, "Rack", 13.98, 7.61, 6.60),
            "IntegraTec XP 77 IP IG":  _pvdf(77, 2491, "Rack", 13.98, 7.61, 6.60),
            "IntegraTec XP 77":        _pvdf(77, 2363, "Open Platform", 13.98, 7.61, 6.60),
            "IntegraTec XP 77 IG":     _pvdf(77, 2363, "Open Platform", 13.98, 7.61, 6.60),
            "IntegraTec XP 51 IP":     _pvdf(51, 1991, "Rack", 9.26, 7.61, 6.60),
            "IntegraTec XP 51 IP IG":  _pvdf(51, 1991, "Rack", 9.26, 7.61, 6.60),
            "IntegraTec XP 51":        _pvdf(51, 1863, "Open Platform", 9.26, 7.61, 6.60),
            "IntegraTec XP 51 IG":     _pvdf(51, 1863, "Open Platform", 9.26, 7.61, 6.60),
            "IntegraTec XP 52 IC":     _pvdf(52, 2265, "Open Platform", 9.44, 4.44, 4.40),
            "IntegraTec XP 55 UXA":    _pvdf(55, 2332, "Open Platform", 9.98, 3.17, 6.60),
            "IntegraTec XTP 100 IG":   _pvdf(100, 2363, "Open Platform", 18.15, 7.61, 6.60, tmp="N/A", fid=0.6),
            "IntegraTec XTP 100":      _pvdf(100, 2363, "Open Platform", 18.15, 7.61, 6.60, tmp=0.6, fid=0.6),
            "IntegraTec XTP 100 IP":   _pvdf(100, 2491, "Rack", 18.15, 6.34, 6.60, tmp=0.6, fid=0.6),
            "IntegraTec XTP 100 IP IG": _pvdf(100, 2491, "Rack", 18.15, 6.34, 6.60, tmp=0.6, fid=0.6),
        },
        "PES In-Out": {
            "Inge MB 0.9 XL 80 TR":  _pes(80, 2101, "Rack", 8.81),
            "Inge MB 0.9 XL 60 TRs": _pes(60, 1879, "Rack", 6.60),
            "Inge MB 0.9 XL 80 OP":  _pes(80, 1914, "Open Platform", 8.81),
            "Inge MB 0.9 XL 60 OP":  _pes(60, 1679, "Open Platform", 6.60),
            "Inge MB 0.9 XL 38 OP":  _pes(38, 1179, "Open Platform", 4.40),
            "Inge MB 0.9 L 55 V":    _pes(55, 1898, "Open Platform", 6.16),
            "Inge MB 0.9 L 40 HB":   _pes(40, 1527, "Open Platform", 6.16, "Horizontal"),
            "Inge MB 0.9 L 55 H":    _pes(55, 1538, "Open Platform", 6.16, "Horizontal"),
            "Inge MB 0.9 XL 80 TR (Containerized)": _pes(80, 2101, "Rack", 8.81),
        },
    },

    "Toray": {
        "PVDF Out-In": {
            "HFU-2020N": _ds(72, "N/A", "PVDF", "Out-In", "Vertical", "N/A",
                             "Area 72 m2 (775 ft2), pressurized outside-in PVDF. "
                             "Air scour range 2.8-5.3 scfm per module (Toray instruction). "
                             "Air default = midpoint.", air=4.05),
            "HFUG-2020AN": _ds(72, 2160, "PVDF", "Out-In", "Vertical", "N/A",
                               "Area 72 m2 (775 ft2); overall length 2160 mm, dia 216 mm; "
                               "active length 1816 mm (Toray datasheet / TCEQ)."),
            "HFU-1020AN": _ds(29, "N/A", "PVDF", "Out-In", "Vertical", "N/A",
                              "Area 29 m2 (reseller listing of Toray data)."),
            "HFUG-B2315AN": _ds(60, "N/A", "PVDF", "Out-In", "Vertical", "N/A",
                                "Area 60 m2 (reseller listing of Toray data)."),
        },
    },

    "Hydranautics (Nitto)": {
        "PVDF (TIPS) Capillary": {
            "HYDRAcap MAX 40": _ds(52, "N/A", "PVDF (TIPS)", "N/A", "Vertical", "N/A",
                                   "Area 52 m2 (560 ft2). Published flux range 20-65 gfd; "
                                   "max pressure 73 psig; clean at TMP ~30 psi (TSB339). "
                                   "Flux default = range midpoint.", flux=42.5),
            "HYDRAcap MAX 60": _ds(78, "N/A", "PVDF (TIPS)", "N/A", "Vertical", "N/A",
                                   "Area 78 m2 (840 ft2). Published flux range 20-65 gfd; "
                                   "max pressure 73 psig. Flux default = range midpoint.", flux=42.5),
            "HYDRAcap MAX 80": _ds(105, "N/A", "PVDF (TIPS)", "N/A", "Vertical", "N/A",
                                   "Area 105 m2 (1130 ft2). Published flux range 20-65 gfd; "
                                   "max pressure 73 psig. Flux default = range midpoint.", flux=42.5),
        },
    },

    "Pentair X-Flow": {
        "PES In-Out": {
            "XF40 (Xiga 40 / Aquaflex 40)": _ds(40, 1527.5, "PES/PVP", "In-Out", "Vertical", 0.8,
                                                "Area 40 m2, 8 in x 1527.5 mm, 20 nm pore (Pentair)."),
            "XF64": _ds(64, 1537.5, "PES/PVP", "In-Out", "Vertical", 0.77,
                        "Area 64 m2, feed dia 220 mm, length 1537.5 mm (Pentair datasheet)."),
            "HFS60 (silica-tight)": _ds(60, 1540, "PES/mod. PES", "In-Out", "Vertical", 0.8,
                                        "Area 60 m2, 8.7 in x 1.54 m, pH 2-12 (Pentair)."),
            "Aquaflex 55": _ds(55, "N/A", "PES/PVP", "In-Out", "Vertical", "N/A",
                               "Area 55 m2, installed vertically (Pentair brochure)."),
        },
    },

    # Add more from official datasheets, e.g.:
    # VENDORS["Koch"] = {"PVDF Out-In": {"PURON MP ...": _ds(area, length, "PVDF", "Out-In", ...)}}
    # VENDORS["Veolia / SUEZ"] = {...}   # ZeeWeed
}


def _custom_module():
    """Manual entry for any vendor/module that is not in the database."""
    name = st.text_input("Module name", value=st.session_state.get("custom_name", "My module"),
                         key="custom_name")
    area = st.number_input("Membrane area (m²)", min_value=1.0,
                           value=float(st.session_state.get("custom_area", 50.0)), key="custom_area")
    length = st.number_input("Module length (mm)", min_value=0.0,
                             value=float(st.session_state.get("custom_length", 1500.0)),
                             key="custom_length")
    fid = st.number_input("Fiber ID (mm)", min_value=0.0,
                          value=float(st.session_state.get("custom_fid", 0.8)), key="custom_fid")
    tmp = st.number_input("Max TMP (bar)", min_value=0.0,
                          value=float(st.session_state.get("custom_tmp", 1.0)), key="custom_tmp")
    material = st.text_input("Membrane material", value=st.session_state.get("custom_mat", "PVDF"),
                             key="custom_mat")
    mode = st.selectbox("Filtration mode", ["Out-In", "In-Out"], key="custom_mode")
    mounting = st.selectbox("Mounting", ["Rack", "Open Platform"], key="custom_mounting")
    orient = st.selectbox("Orientation", ["Vertical", "Horizontal"], key="custom_orient")
    return _m(area, length, tmp, material, mode, mounting, orient, fid,
              GENERIC["flux"], GENERIC["bw"], GENERIC["ceb"], GENERIC["ff"],
              GENERIC["air"], GENERIC["cip"], verified=False,
              note="User-defined module. Set flux, backwash, CEB, air and CIP values on this page."), name


def vendor_selector():
    """Vendor -> Technology -> Module. Returns (vendor, technology, module, selected_dict)."""
    ss = st.session_state

    vendors = [v for v, t in VENDORS.items() if any(t.values())] + [CUSTOM_VENDOR]
    v_saved = ss.get("uf_vendor_saved", vendors[0])
    vendor = st.selectbox("Vendor", vendors,
                          index=vendors.index(v_saved) if v_saved in vendors else 0)
    ss["uf_vendor_saved"] = vendor

    if vendor == CUSTOM_VENDOR:
        selected, name = _custom_module()
        ss["uf_technology_saved"] = "Custom"
        ss["uf_module_saved"] = name
        st.warning(selected["note"])
        return vendor, "Custom", name, selected

    techs = [t for t, m in VENDORS[vendor].items() if m]
    t_saved = ss.get("uf_technology_saved", techs[0])
    tech = st.selectbox("UF Technology", techs,
                        index=techs.index(t_saved) if t_saved in techs else 0)

    modules = list(VENDORS[vendor][tech].keys())
    m_saved = ss.get("uf_module_saved", modules[0])
    module = st.selectbox("UF Module", modules,
                          index=modules.index(m_saved) if m_saved in modules else 0)

    ss["uf_technology_saved"] = tech
    ss["uf_module_saved"] = module
    selected = VENDORS[vendor][tech][module]

    if not selected.get("verified", True):
        st.warning("Geometry from public datasheets. Flux, backwash, CEB, forward flush, air "
                   "and CIP values are generic placeholders. Confirm with the manufacturer "
                   "before using results.")
    if selected.get("note"):
        st.caption(selected["note"])
    return vendor, tech, module, selected


# =====================================================
# 5. RACK / CONFIGURATION RULES PER VENDOR
# =====================================================
# Used by the Configuration page. 'sizes' = only these modules/rack are allowed.
RACK_RULES = {
    "DuPont (IntegraTec / Inge)": dict(
        min=6, max=22, default=18, sizes=None, verified=True,
        note="IP rack size 6-22 modules (from your DuPont/WAVE setup)."),
    "Hydranautics (Nitto)": dict(
        min=4, max=34, default=8, sizes=[4, 8, 16, 24, 34], verified=True,
        note="HYDRAcube racks: 2 rows x 2/4/8/12/17 modules (Hydranautics brochure, MAX 80 table)."),
}
GENERIC_RACK = dict(
    min=1, max=60, default=12, sizes=None, verified=False,
    note="No published rack limits loaded for this vendor - generic range. "
         "Confirm with the manufacturer.")


def rack_rules(vendor):
    return RACK_RULES.get(vendor, GENERIC_RACK)


# =====================================================
# HOW TO USE IN YOUR MAIN SCRIPT
# =====================================================
# 1) Top of file, right after "import streamlit as st":
#        from ultrapro_ui import (setup_page, apply_theme, banner,
#                                 top_nav, vendor_selector)
#        setup_page()          # remove your old st.set_page_config(...)
#        apply_theme()         # remove your old <style> st.markdown blocks
#
# 2) After the login check:
#        banner()
#        page = top_nav()      # replaces the sidebar option_menu block
#
# 3) In  elif page == "Design":  delete the technology/module dictionaries
#    and selectboxes, and use:
#        vendor, uf_technology, module, selected = vendor_selector()
#    (keep the lines after it that read selected["area"] etc.)
#
# 4) Delete pvdf_module_data and pes_module_data from the main file.''',
}
# Local helper modules used by the apps (embedded into the bundle together with the apps).
HELPER_MODULES = ("water_chemistry", "ultrapro_ui")

APPS = {
    "uf": {"code": "UF", "label": "Ultrafiltration", "title": "HSKH Ultrafiltration Design",
           "marker": 'APP_TITLE = "HSKH Ultrafiltration Design"', "dir": "UFROEDI_Projects", "ext": ".uff",
           "color": "#2F9BC9", "tab": "💧 UF",
           "blurb": "Module selection, flux, configuration, backwash, CEB / CIP chemicals, pumps and recovery."},
    "ro": {"code": "RO", "label": "Reverse Osmosis", "title": "HSKH RO Calculator",
           "marker": 'APP_TITLE = "HSKH RO Calculator"', "dir": "UFROEDI_Projects", "ext": ".ro",
           "color": "#3E63B8", "tab": "🌊 RO",
           "blurb": "Multi-vendor RO (1-6 passes): membranes, stages, chemicals, pressure, power and permeate quality."},
    "edi": {"code": "EDI", "label": "Electrodeionization", "title": "HSKH EDI Calculator",
            "marker": 'APP_TITLE = "HSKH EDI Calculator"', "dir": "UFROEDI_Projects", "ext": ".edi",
            "color": "#1B9A6B", "tab": "⚡ EDI",
            "blurb": "EDI / CEDI module selection, current and power, ultrapure product and reject estimate."},
}

THEME_TOML = """[theme]
base = "light"
primaryColor = "#46627F"
backgroundColor = "#E9EEF3"
secondaryBackgroundColor = "#D3DCE6"
textColor = "#14202B"
"""


def _ensure_theme():
    """Create .streamlit/config.toml (light theme) once, so the apps never write their own."""
    try:
        cfg = Path.cwd() / ".streamlit" / "config.toml"
        old = cfg.read_text(encoding="utf-8") if cfg.exists() else ""
        if "[theme]" in old:
            return False
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(old + ("\n" if old else "") + THEME_TOML, encoding="utf-8")
        return True
    except OSError:
        return False


if "_hub_theme_checked" not in ss:
    ss["_hub_theme_checked"] = True
    if _ensure_theme():
        ss["_hub_theme_note"] = True


# =====================================================
# FINDING, COMPILING AND RUNNING THE APPS
# =====================================================
def _py_stamp():
    try:
        return tuple(sorted((p.name, p.stat().st_mtime_ns) for p in HERE.glob("*.py")))
    except OSError:
        return ()


@st.cache_data(show_spinner=False)
def _scan_sources(stamp):
    """Find the app files next to this file by their APP_TITLE line (newest file wins if there are copies)."""
    found = {}
    for name, _mt in stamp:
        if name == HUB_NAME:
            continue
        p = HERE / name
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "def _hub_goto" in text:          # another copy of this launcher / a bundle
            continue
        for app, cfg in APPS.items():
            if cfg["marker"] in text:
                prev = found.get(app)
                if prev is None or p.stat().st_mtime > Path(prev).stat().st_mtime:
                    found[app] = str(p)
    return found


def _source_path(app):
    """'embedded', a Path, or None."""
    if EMBEDDED_SOURCES.get(app):
        return "embedded"
    name = str(APP_FILES.get(app, "")).strip()
    if name:
        p = HERE / name
        return p if p.exists() else None
    found = _scan_sources(_py_stamp()).get(app)
    return Path(found) if found else None


def _source_for(app):
    """(source text, origin) or (None, None)."""
    where = _source_path(app)
    if where is None:
        return None, None
    if where == "embedded":
        return EMBEDDED_SOURCES[app], f"<{app}-embedded>"
    try:
        return where.read_text(encoding="utf-8"), str(where)
    except OSError:
        return None, None


@st.cache_resource(show_spinner=False)
def _compile_app(app, digest, origin, _src):
    if origin.startswith("<"):               # embedded source: let tracebacks / inspect find the lines
        linecache.cache[origin] = (len(_src), None, _src.splitlines(True), origin)
    return compile(_src, origin, "exec")


def _module_source(name):
    """Source of a helper module: embedded copy, else the file next to this one, else None."""
    if EMBEDDED_MODULES.get(name):
        return EMBEDDED_MODULES[name]
    p = HERE / f"{name}.py"
    try:
        return p.read_text(encoding="utf-8") if p.exists() else None
    except OSError:
        return None


_OPTION_MENU_IMPORT = "from streamlit_option_menu import option_menu"


def _install_modules():
    """Make the embedded helper modules importable (once per Streamlit process)."""
    for name, src in EMBEDDED_MODULES.items():
        old = sys.modules.get(name)
        if old is not None and getattr(old, "_ufroedi_embedded", False):
            continue
        # streamlit_option_menu is only used by an unused navigation helper: make it optional
        src = src.replace(_OPTION_MENU_IMPORT, "try:\n    from streamlit_option_menu import option_menu\n"
                                               "except ImportError:\n    option_menu = None")
        origin = f"<{name}-embedded>"
        linecache.cache[origin] = (len(src), None, src.splitlines(True), origin)
        mod = types.ModuleType(name)
        mod.__file__ = str(HERE / f"{name}.py")
        mod._ufroedi_embedded = True
        sys.modules[name] = mod
        try:
            exec(compile(src, origin, "exec"), mod.__dict__)
        except Exception:
            sys.modules.pop(name, None)
            raise


def _missing_app_message(app):
    cfg = APPS[app]
    st.error(f"The {cfg['code']} app file was not found next to {HUB_NAME}.")
    st.markdown(f"Put the {cfg['label']} app (any file name) in `{HERE}` - it is recognised by the line "
                f"`{cfg['marker']}` - or set `APP_FILES['{app}']` at the top of `{HUB_NAME}`.")


_LINK_ANCHOR = "for _k, _v in SAVED.items():\n    if _k not in ss:\n        ss[_k] = _v\n"


def _inject_link(s):
    """Run the flow-link hook right after an app has loaded its saved inputs (so it is not overwritten by the auto-load)."""
    return s.replace(_LINK_ANCHOR, _LINK_ANCHOR + "if '_hub_link' in globals():\n    _hub_link()\n")


_UF_REC_PATCHES = [
    # the entered recovery drives the design (net permeate / waste), the water-balance value is kept for information
    ("    uf_recovery = max(0, min(99.9, (net_permeate / feed_flow) * 100))\n",
     "    uf_recovery = max(0, min(99.9, (net_permeate / feed_flow) * 100))\n"
     "    uf_recovery_bal = uf_recovery\n"
     "    if ss.get('uf_rec_manual', True):\n"
     "        uf_recovery = max(0.0, min(99.9, float(uf_recovery_input)))\n"
     "        net_permeate = feed_flow * uf_recovery / 100\n"
     "        waste_flow = feed_flow - net_permeate\n"),
    ("min_value=85.0, max_value=99.9)", "min_value=50.0, max_value=99.9)"),
    ('            with c: w_number("CIP (hr)", "cfg_cip_duration", 4.0)\n',
     '            with c: w_number("CIP (hr)", "cfg_cip_duration", 4.0)\n'
     '            w_check("Use the entered UF recovery for the design (untick = calculated water-balance recovery)", "uf_rec_manual", True)\n'),
    ('tiles([("UF recovery", f"{uf_recovery:.1f} %"), ("Net permeate"',
     'tiles([("UF recovery", f"{uf_recovery:.1f} %"), ("Water-balance recovery", f"{uf_recovery_bal:.1f} %"), ("Net permeate"'),
    ('"uf_recovery": uf_recovery_input, "uf_recovery_calc": uf_recovery,',
     '"uf_recovery": uf_recovery_input, "uf_recovery_calc": uf_recovery, "uf_recovery_bal": uf_recovery_bal,'),
]


def _uf_recovery_patch(s):
    for old, new in _UF_REC_PATCHES:
        s = s.replace(old, new, 1)
    return s


def _patch_app(app, src):
    """Run-time changes of the app source (the app files themselves are never modified)."""
    src = _inject_link(_zoom_fix(src))
    # one common project folder for the three apps, each with its own 'last project' pointer
    src = re.sub(r'(PROJECT_DIR = Path\(__file__\)\.resolve\(\)\.parent / )"[^"]+"', r'\1"UFROEDI_Projects"', src)
    src = src.replace('".last_project"', f'".last_project_{app}"')
    # the apps' own Projects tab is replaced by the common Projects page of the launcher
    src = src.replace('MAIN_TABS = ["📁 Projects", ', 'MAIN_TABS = [', 1)
    if app == "uf":
        src = _uf_recovery_patch(src)
    if app in ("ro", "edi"):
        src = src.replace('with card("Import Water Analysis (IMS Excel)", "📂"):', 'if False:')                 # no water import
        src = src.replace("def view_feed():\n", _FEED_WRAPPER + "def _view_feed_orig():\n", 1)             # read-only influent page
    if app == "ro":
        # (pass discharge lines of the RO flow diagram: off-spec permeate -> drain, permeate / concentrate -> CIP skid, as in the RO app)
        src = src.replace('(f"Feed flow ({fun})", "calc", "fflow")', '(f"Pass feed incl. recycle ({fun})", "calc", "fflow")')
        src += "\nif '_hub_ro_done' in globals():\n    _hub_ro_done()\n"                                     # publish RO permeate for EDI
    return src


def _run_app(app):
    src, origin = _source_for(app)
    if src is None:
        _missing_app_message(app)
        return
    _install_modules()
    src = _patch_app(app, src)
    digest = hashlib.md5(src.encode("utf-8")).hexdigest()
    code = _compile_app(app, digest, origin, src)
    ns = {"__name__": f"ufroedi_{app}", "__file__": str(HERE / HUB_NAME), "_hub_link": lambda: _hub_apply_link(app),
          "_hub_feed_readonly": lambda: _feed_readonly(app), "_hub_feed_title": lambda: _feed_title(app),
          "_hub_feed_note": lambda: _feed_note(app), "_HubROSt": _HubROSt}
    ns["_hub_ro_done"] = lambda: _hub_ro_capture(ns)   # project folders are created next to this file
    real_cfg = st.set_page_config
    st.set_page_config = lambda *a, **k: None          # the hub already set the page configuration
    try:
        exec(code, ns)
    finally:
        st.set_page_config = real_cfg


# =====================================================
# STATE ISOLATION (each app keeps its own inputs)
# =====================================================
_KEEP_PREFIXES = ("_hub", "ui_", "FormSubmitter")


def _is_app_key(k):
    return isinstance(k, str) and not k.startswith(_KEEP_PREFIXES) and not k.startswith("w_")


def _hub_goto(target):
    """Park the state of the app being left, restore the state of the app being opened."""
    cur = ss.get("_hub_view", "dashboard")
    if cur == target:
        return
    stash = ss.get("_hub_stash")
    if stash is None:
        stash = {}
        ss["_hub_stash"] = stash
    if cur in APPS:
        snapshot = {}
        for k in list(ss.keys()):
            if _is_app_key(k):
                try:
                    snapshot[k] = ss[k]
                except Exception:
                    pass
        stash[cur] = snapshot
        for k in list(ss.keys()):
            if _is_app_key(k) or (isinstance(k, str) and k.startswith("w_")):
                try:
                    del ss[k]
                except Exception:
                    pass
    if target in APPS and target in stash:
        for k, v in stash[target].items():
            try:
                ss[k] = v
            except Exception:
                pass
    ss["_hub_view"] = target


# =====================================================
# PROJECT INFORMATION FOR THE DASHBOARD
# =====================================================
def _fl(d, key, default=0.0):
    try:
        v = d.get(key, default)
        return float(v) if v not in (None, "") else float(default)
    except (TypeError, ValueError):
        return float(default)


def _txt(d, key, default="-"):
    v = d.get(key)
    return str(v) if v not in (None, "") else default


def _q(v, unit="", d=1):
    return f"{v:,.{d}f} {unit}".strip() if v else "-"


def _last_project_data(app):
    return _read_json(_proj_file(app))


def _app_data(app):
    """Inputs of an app: this session's parked state, else its last saved project."""
    parked = (ss.get("_hub_stash") or {}).get(app)
    if parked:
        return parked, "this session"
    d = _last_project_data(app)
    return (d, "last saved project") if d else ({}, "no project yet")


def _app_tiles(app, d):
    if app == "uf":
        mod = " ".join(x for x in (_txt(d, "uf_vendor_saved", ""), _txt(d, "selected_module", "")) if x) or "-"
        return [("Project", _txt(d, "project_name")), ("Client", _txt(d, "pi_client")), ("Module", mod),
                ("Feed flow", _q(_fl(d, "uf_feed_flow"), "m³/h")), ("Total modules", _txt(d, "total_modules")),
                ("Recovery", _q(_fl(d, "uf_recovery_calc"), "%"))]
    if app == "ro":
        passes = int(_fl(d, "passes", 1)) if d else 0
        return [("Project", _txt(d, "project_name")), ("Client", _txt(d, "pi_client")),
                ("Membrane", " ".join(x for x in (_txt(d, "vendor1", ""), _txt(d, "model1", "")) if x) or "-"),
                ("Passes", passes or "-"), ("Product flow", _q(_fl(d, "product_flow"), "m³/h")),
                ("Water type", _txt(d, "water_type"))]
    n = _txt(d, "n_modules", "")
    return [("Project", _txt(d, "project_name")), ("Client", _txt(d, "pi_client")),
            ("Module", (" ".join(x for x in (_txt(d, "vendor", ""), _txt(d, "mod_name", "")) if x) or "-") + (f" × {n}" if n else "")),
            ("Product flow", _q(_fl(d, "product_flow"), "m³/h")), ("Recovery", _q(_fl(d, "recovery_pct"), "%")),
            ("Application", _txt(d, "application"))]


@st.cache_data(show_spinner=False)
def _project_meta(app, path_str, mtime):
    try:
        d = json.loads(Path(path_str).read_text(encoding="utf-8"))
    except Exception:
        return {}
    module = {"uf": d.get("selected_module"), "ro": d.get("model1"), "edi": d.get("mod_name")}[app]
    flow = d.get("uf_feed_flow") if app == "uf" else d.get("product_flow")
    return {"name": d.get("project_name", ""), "client": d.get("pi_client", ""), "module": module or "", "flow": flow}


def _recent_projects():
    rows = []
    for app, cfg in APPS.items():
        try:
            files = list((HERE / cfg["dir"]).glob(f"*/*{cfg['ext']}"))
        except OSError:
            files = []
        for p in files:
            try:
                mt = p.stat().st_mtime
            except OSError:
                continue
            meta = _project_meta(app, str(p), mt)
            rows.append({"app": app, "rel": str(p.relative_to(HERE / cfg["dir"])).replace("\\", "/"), "mtime": mt,
                         "name": meta.get("name") or p.stem, "client": meta.get("client") or "",
                         "module": meta.get("module") or "", "flow": meta.get("flow")})
    return sorted(rows, key=lambda r: r["mtime"], reverse=True)


def _ago(ts):
    s = max(0, datetime.now().timestamp() - ts)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    if s < 2592000:
        return f"{int(s // 86400)} days ago"
    return f"{int(s // 2592000)} months ago"


# =====================================================
# SINGLE-FILE BUNDLE
# =====================================================
def _literal(src):
    """Readable raw triple-quoted literal when it is safe, repr() otherwise."""
    if "'''" not in src and not src.endswith(("\\", "'")):
        return "r'''" + src + "'''"
    return repr(src)


def _build_bundle():
    me = Path(__file__).read_text(encoding="utf-8")
    mark_apps = "EMBEDDED_SOURCES = {}  # " + "@@BUNDLE@@"
    mark_mods = "EMBEDDED_MODULES = {}  # " + "@@MODULES@@"
    if mark_apps not in me or mark_mods not in me:
        raise RuntimeError("The bundle marker lines were not found in this file.")
    apps = []
    for app, cfg in APPS.items():
        src, _origin = _source_for(app)
        if src is None:
            raise FileNotFoundError(f"{cfg['code']} app file not found")
        apps.append(f'    "{app}": {_literal(src)},\n')
    mods = []
    for name in HELPER_MODULES:
        src = _module_source(name)
        if src is None:
            raise FileNotFoundError(f"{name}.py not found next to {HUB_NAME}")
        mods.append(f'    "{name}": {_literal(src)},\n')
    out = me.replace(mark_apps, "EMBEDDED_SOURCES = {\n" + "".join(apps) + "}", 1)
    out = out.replace(mark_mods, "EMBEDDED_MODULES = {\n" + "".join(mods) + "}", 1)
    compile(out, "UFROEDI_bundle.py", "exec")           # make sure the result is valid Python
    return out


def _hub_make_bundle():
    try:
        out = _build_bundle()
        path = HERE / "UFROEDI_bundle.py"
        path.write_text(out, encoding="utf-8")
        ss["_hub_bundle"] = {"data": out.encode("utf-8"), "path": str(path), "kb": len(out) / 1024, "error": ""}
    except Exception as e:
        ss["_hub_bundle"] = {"data": b"", "path": "", "kb": 0, "error": str(e)}


# =====================================================
# LOOK & FEEL  (bluish-grey gradient)
# =====================================================
BAR_CSS = """
.mdw { padding-bottom: .5rem; }
/* The apps remove the page's top padding, so the bar sits under Streamlit's fixed (transparent) header strip, which
   would swallow the clicks.  Let clicks pass through the strip (its own buttons stay clickable) and lift the bar above it. */
[data-testid="stHeader"] { pointer-events: none !important; }
[data-testid="stHeader"] button, [data-testid="stHeader"] a, [data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"] { pointer-events: auto !important; }
.st-key-hubbar { position: relative; z-index: 1000002 !important; }
/* The UF app hides Streamlit's toolbar (visibility:hidden), which also hides the arrow that re-opens a collapsed sidebar.
   Show the arrow again (a visible child overrides a hidden parent) and make it stand out on the gradient background. */
[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"],
[data-testid="stSidebarCollapseButton"], [data-testid="stSidebarCollapseButton"] button {
    visibility: visible !important; opacity: 1 !important; pointer-events: auto !important; }
[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] button, [data-testid="collapsedControl"] button {
    background: #FFFFFF !important; color: #2A3D52 !important; border: 1px solid #46627F !important; border-radius: 8px !important;
    box-shadow: 0 2px 8px rgba(20,35,55,.45) !important; z-index: 1000003 !important; }
[data-testid="stExpandSidebarButton"] *, [data-testid="stSidebarCollapsedControl"] button *, [data-testid="collapsedControl"] button * {
    color: #2A3D52 !important; fill: #2A3D52 !important; }
.st-key-hubbar { background: linear-gradient(100deg,#2A3D52 0%,#46627F 55%,#6C88A5 100%); border-radius: 10px;
    padding: 6px 10px; box-shadow: 0 3px 10px rgba(20,35,55,.38); margin: 3.9rem 6px .45rem 6px; }   /* below the 3.75rem header strip */
.st-key-hubbar button { font-size: 13px; padding: .35rem .4rem; border-radius: 8px; width: 100%; }
.st-key-hubbar button[kind="secondary"], .st-key-hubbar button[data-testid="stBaseButton-secondary"] {
    background: rgba(255,255,255,.12) !important; border: 1px solid rgba(255,255,255,.5) !important; box-shadow: none !important; }
.st-key-hubbar button[kind="secondary"] *, .st-key-hubbar button[data-testid="stBaseButton-secondary"] * {
    color: #FFFFFF !important; font-weight: 700 !important; }
.st-key-hubbar button[kind="secondary"]:hover, .st-key-hubbar button[data-testid="stBaseButton-secondary"]:hover {
    background: rgba(255,255,255,.26) !important; border-color: #FFFFFF !important; }
.st-key-hubbar button[kind="primary"], .st-key-hubbar button[data-testid="stBaseButton-primary"] {
    background: #FFFFFF !important; border: 1px solid #FFFFFF !important; box-shadow: 0 2px 8px rgba(0,0,0,.35) !important; }
.st-key-hubbar button[kind="primary"] *, .st-key-hubbar button[data-testid="stBaseButton-primary"] * {
    color: #2A3D52 !important; font-weight: 900 !important; }
.hub-brand { color: #FFFFFF; font-family: "Arial Black","Segoe UI Black",Impact,sans-serif; font-weight: 900; font-size: 18px; white-space: nowrap;
    letter-spacing: 2px; line-height: 2.0rem; text-shadow: 1px 1px 0 #1C2B3B, 2px 3px 3px rgba(0,0,0,.45);
    background: transparent !important; user-select: none; }
"""

DASH_CSS = """
:root { color-scheme: light; }
#MainMenu, footer { visibility: hidden; }
html, body { background: #8FA3B8 !important; }
.stApp { background: linear-gradient(135deg,#E4ECF4 0%,#BFCBD9 26%,#94A8BD 50%,#B7C4D2 72%,#E1E9F1 100%) fixed !important; color: #14202B; }
[data-testid="stAppViewContainer"], [data-testid="stMain"] { background: transparent !important; }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"] { display: none !important; }
[data-testid="stElementContainer"]:has(style), .element-container:has(style) { display: none !important; }
.block-container { max-width: calc(84vw / var(--z)) !important; padding: .8rem 0 3rem 0 !important; background: transparent; }
@media (max-width: 1100px) { .block-container { max-width: calc(96vw / var(--z)) !important; } }

.hub-hero { display: flex; align-items: center; gap: 20px; padding: 16px 28px; margin: .2rem 0 .7rem 0; border-radius: 16px;
    background: linear-gradient(100deg,#243649 0%,#3D5875 48%,#5F7C99 100%); box-shadow: 0 6px 16px rgba(20,35,55,.4); border: 1px solid #1B2B3C; }
.hub-title { font-family: "Arial Black","Segoe UI Black",Impact,sans-serif; font-size: 40px; font-weight: 900; letter-spacing: 5px; color: #F2F6FA;
    line-height: 1; text-shadow: 0 -1px 0 #FFFFFF, 1px 1px 0 #7F97B0, 2px 2px 0 #5B7692, 3px 3px 0 #3C546E, 4px 4px 0 #2A3E54, 5px 8px 8px rgba(0,0,0,.45); }
.hub-sub { color: #DCE6F0; font-size: 14px; font-weight: 700; letter-spacing: 2.5px; text-transform: uppercase; margin-top: 12px; }
.hub-sub2 { color: #B9C9D9; font-size: 12px; margin-top: 3px; }

[class*="st-key-hubcard_"], [class*="st-key-hubsec_"] { background: linear-gradient(145deg,#FFFFFF 0%,#EDF1F5 55%,#D6DEE7 100%);
    border: 1px solid #5E7289; border-radius: 14px; padding: 12px 16px 14px 16px; box-shadow: 0 5px 14px rgba(25,40,60,.30); gap: .5rem; }
.st-key-hubcard_uf { border-top: 7px solid #2F9BC9 !important; }
.st-key-hubcard_ro { border-top: 7px solid #3E63B8 !important; }
.st-key-hubcard_edi { border-top: 7px solid #1B9A6B !important; }
[class*="st-key-hubcard_"] p, [class*="st-key-hubcard_"] li, [class*="st-key-hubcard_"] label,
[class*="st-key-hubsec_"] p, [class*="st-key-hubsec_"] li, [class*="st-key-hubsec_"] label { color: #14202B !important; }
.hub-ch { display: flex; align-items: center; gap: 12px; }
.hub-ct { font-size: 20px; font-weight: 900; color: #1B2B3C; line-height: 1.1; }
.hub-cs { font-size: 10.5px; font-weight: 800; letter-spacing: 1.6px; text-transform: uppercase; color: #4D6682; margin-top: 3px; }
.hub-cb { font-size: 12.5px; color: #33475C; line-height: 1.45; }
.hub-src { font-size: 11px; color: #5A6E84; }
.hub-st { font-weight: 800; color: #FFFFFF; background: linear-gradient(100deg,#2C4057,#4C6783); padding: 6px 12px; border-radius: 8px;
    font-size: 14px; letter-spacing: .4px; }
.hub-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(135px, 1fr)); gap: 6px; }
.hub-tile { background: #F3F6F9; border: 1px solid #AEBBC9; border-left: 4px solid #6F849B; border-radius: 6px; padding: 4px 9px; min-width: 0; min-height: 40px; }
.hub-tile .l { font-size: 9.5px; color: #4D6682; text-transform: uppercase; letter-spacing: .5px; line-height: 1.3; }
.hub-tile .v { font-size: 13px; font-weight: 800; color: #14202B; line-height: 1.3; overflow-wrap: anywhere; }
.hub-chk { padding: 5px 10px; border-left: 4px solid; border-radius: 6px; margin-bottom: 4px; font-size: 12.5px; line-height: 1.4; }
.hub-chk.ok { background: #E6F4EC; border-color: #1B8F5A; color: #1B4D34; }
.hub-chk.warn { background: #FFF4DC; border-color: #E08A00; color: #6B4A00; }
.hub-chk.info { background: #E9EFF6; border-color: #5B7FA6; color: #1F3F5C; }
.hub-lh { font-weight: 800; color: #3B5470; font-size: 11px; text-transform: uppercase; letter-spacing: .6px; }
.hub-tag { display: inline-block; padding: 1px 10px; border-radius: 999px; color: #FFFFFF; font-weight: 800; font-size: 11px; }
.hub-foot { text-align: center; color: #34495E; font-size: 11px; margin-top: .8rem; }

.stButton button, .stDownloadButton button { background: linear-gradient(180deg,#5F7E9D,#3C5873); border: 1px solid #2A3E54; border-radius: 8px;
    font-weight: 700; width: 100%; padding: .35rem .8rem; }
.stButton button p, .stDownloadButton button p { color: #FFFFFF !important; }
.stButton button:hover, .stDownloadButton button:hover { background: #2F4A64; }
.stButton button:disabled { background: #A9B7C6; border-color: #A9B7C6; }
.stButton button:disabled p { color: #EEF2F6 !important; }
"""


def md(html):
    st.markdown(f'<div class="mdw">{html}</div>', unsafe_allow_html=True)


ZOOM_CSS = """
:root { --z: %(z)s; }
.block-container { zoom: var(--z); }
[data-testid="stSidebarContent"] { zoom: var(--z); }
/* embedded drawings (flow diagrams) live in iframes whose wrapper has a fixed pixel height: with the page zoom the wrapper shrinks but the
   drawing does not, so the next cards were drawn over it.  Undo the zoom for the whole wrapper (the drawing scales itself to the page width). */
html body .stApp [data-testid="stElementContainer"]:has(iframe), html body .stApp .element-container:has(iframe) { zoom: calc(1 / var(--z)); }
/* the bar sits under Streamlit's fixed (unzoomed) header strip: compensate its top margin */
.st-key-hubbar { margin-top: calc(3.9rem / var(--z)) !important; }
""" % {"z": UI_ZOOM}


def _zoom_fix(src):
    """vw / vh units inside a zoomed element are scaled too: divide the apps' own page widths by the zoom."""
    src = src.replace("max-width: __W__vw", "max-width: calc(__W__vw / var(--z))")
    src = src.replace("max-width: 96vw", "max-width: calc(96vw / var(--z))")
    src = src.replace("min-height: 100vh", "min-height: calc(100vh / var(--z))")
    return src


# =====================================================
# UNIFIED LOOK FOR THE UF / RO / EDI PAGES  (same design as the dashboard: gradient, boxes, tabs, buttons, fonts)
# =====================================================
UNIFY = {"T": "#14202B", "TS": "#4D6682", "H": "#1B2B3C", "ACC": "#46627F", "ACC2": "#3B5470", "BD": "#5E7289", "BD2": "#8DA0B5", "TB": "#AEBBC9",
         "CARD": "linear-gradient(145deg,#FFFFFF 0%,#EDF1F5 55%,#D6DEE7 100%)", "BOX": "#F3F6F9", "IN": "#FFFFFF",
         "BTN": "linear-gradient(180deg,#5F7E9D,#3C5873)", "BAR": "linear-gradient(100deg,#2C4057,#4C6783)",
         "FONT": '"Segoe UI",Roboto,Arial,sans-serif'}


def _unify_css():
    u = UNIFY
    P = "html body .stApp "
    M = P + '[data-testid="stMain"] '
    S = P + '[data-testid="stSidebar"] '
    rules = []

    def R(scope, sels, body):
        rules.append((scope, sels, body))

    # ---- page width = dashboard ----
    R(P, '.block-container', 'max-width:calc(84vw / var(--z)) !important; padding:.8rem 0 3rem 0 !important; margin-top:0 !important; background:transparent !important;')
    # ---- text ----
    R(M, 'p|li|label|h1|h2|h3|h4|h5|h6|summary|[data-testid="stCheckbox"] span|[data-testid="stRadio"] span|'
         '[data-testid="stToggle"] span|[data-testid="stWidgetLabel"] span|[data-testid="stExpander"] summary span',
      f'color:{u["T"]} !important;')
    R(M, '[data-testid="stMarkdownContainer"] p', 'font-size:14px; line-height:1.5;')
    R(M, '[data-testid="stWidgetLabel"] p|[data-testid="stWidgetLabel"] label|[data-testid="stWidgetLabel"] label p',
      f'font-size:12.5px !important; font-weight:700 !important; color:{u["T"]} !important; margin-bottom:0;')
    R(M, '.stCaption|[data-testid="stCaptionContainer"]|[data-testid="stCaptionContainer"] p', f'color:#2F4458 !important; opacity:1 !important; font-size:12px !important;')
    # ---- title band (same as the dashboard hero) ----
    R(M, '[data-testid="stElementContainer"]:has(.hdr)|.element-container:has(.hdr)',
      'background:rgba(205,216,228,.97) !important; backdrop-filter:blur(6px); box-shadow:0 4px 12px rgba(20,35,55,.35) !important; '
      'border-radius:0 0 14px 14px !important; padding:6px 0 4px 0 !important;')
    R(M, '.hdr', 'background:linear-gradient(100deg,#243649 0%,#3D5875 48%,#5F7C99 100%) !important; border:1px solid #1B2B3C !important; '
                 'border-radius:16px !important; padding:14px 26px !important; box-shadow:0 6px 16px rgba(20,35,55,.4) !important;')
    R(M, '.hdr-title', 'color:#F2F6FA !important; font-size:30px !important; font-weight:900 !important; letter-spacing:3px !important; '
                       'text-shadow:1px 1px 0 #1C2B3B, 2px 3px 4px rgba(0,0,0,.45) !important;')
    R(M, '.hdr-sub', 'color:#DCE6F0 !important; font-size:12px !important; font-weight:700 !important; letter-spacing:2.5px !important;')
    R(M, '.page-h', f'color:{u["H"]} !important; font-size:20px !important; font-weight:800 !important;')
    R(M, '.chip', f'background:{u["BOX"]} !important; border:1px solid {u["BD"]} !important; color:{u["T"]} !important; '
                  'font-size:12px !important; font-weight:700 !important; padding:3px 12px !important;')
    R(M, '.chip.ok|.chip.dgood', 'background:#E6F4EC !important; border-color:#1B8F5A !important; color:#1B4D34 !important;')
    R(M, '.chip.dwarn', 'background:#FFF4DC !important; border-color:#E08A00 !important; color:#6B4A00 !important;')
    R(M, '.chip.dbad', 'background:#FDECEC !important; border-color:#C62828 !important; color:#7A1F1F !important;')
    # ---- boxes (same as the dashboard cards / sections) ----
    R(M, '[class*="st-key-card_"]', f'background:{u["CARD"]} !important; border:1px solid {u["BD"]} !important; border-radius:14px !important; '
                                    f'padding:12px 16px 14px 16px !important; box-shadow:0 5px 14px rgba(25,40,60,.30) !important; color:{u["T"]} !important; gap:.5rem !important;')
    R(M, '[class*="st-key-pcard_"]', f'background:{u["BOX"]} !important; border:1px solid {u["BD"]} !important; border-radius:10px !important; '
                                     'padding:10px 14px !important; box-shadow:none !important;')
    R(M, '.card-title', f'background:{u["BAR"]} !important; color:#FFFFFF !important; font-size:14px !important; font-weight:800 !important; '
                        'letter-spacing:.4px !important; padding:6px 12px !important; border-radius:8px !important; border-bottom:0 !important;')
    R(M, '.card-title *', 'color:#FFFFFF !important;')
    R(M, '.sub|.lhead', f'color:{u["ACC2"]} !important; font-size:11px !important; font-weight:800 !important; letter-spacing:.6px !important;')
    R(M, '.pname', f'color:{u["H"]} !important; font-size:14px !important; font-weight:800 !important;')
    R(M, '.pmeta|.eq|.rl', f'color:{u["TS"]} !important; font-size:12px !important;')
    # ---- tiles and check rows (same as the dashboard) ----
    R(M, '.tiles', 'grid-template-columns:repeat(auto-fill,minmax(135px,1fr)) !important; gap:6px !important;')
    R(M, '.tile', f'background:{u["BOX"]} !important; border:1px solid {u["TB"]} !important; border-left:4px solid #6F849B !important; '
                  'border-radius:6px !important; padding:4px 9px !important; min-height:40px !important;')
    R(M, '.tile .t-l', f'color:{u["TS"]} !important; font-size:9.5px !important; letter-spacing:.5px !important;')
    R(M, '.tile .t-v', f'color:{u["T"]} !important; font-size:13px !important; font-weight:800 !important;')
    R(M, '.tile.warn', 'background:#FFF4DC !important; border-left-color:#E08A00 !important;')
    R(M, '.tile.bad', 'background:#FDECEC !important; border-left-color:#C62828 !important;')
    R(M, '.tile.good', 'background:#E6F4EC !important; border-left-color:#1B8F5A !important;')
    R(M, '.chk', 'background:#E9EFF6 !important; border:0 !important; border-left:4px solid #5B7FA6 !important; border-radius:6px !important; '
                 'padding:5px 10px !important; font-size:12.5px !important; line-height:1.4 !important; color:#1F3F5C !important;')
    R(M, '.chk.ok', 'background:#E6F4EC !important; border-left-color:#1B8F5A !important; color:#1B4D34 !important;')
    R(M, '.chk.warn', 'background:#FFF4DC !important; border-left-color:#E08A00 !important; color:#6B4A00 !important;')
    R(M, '.chk.bad', 'background:#FDECEC !important; border-left-color:#C62828 !important; color:#7A1F1F !important;')
    R(M, '.chk.info', 'background:#E9EFF6 !important; border-left-color:#5B7FA6 !important; color:#1F3F5C !important;')
    R(M, '.calcbox|.ybox', f'background:#E9EFF6 !important; border:1px solid {u["TB"]} !important; color:{u["T"]} !important; border-radius:8px !important;')
    # ---- inputs ----
    R(P, '[data-testid="stTextInputRootElement"]|[data-testid="stNumberInputContainer"]|[data-testid="stTextAreaRootElement"]|'
         'div[data-baseweb="input"]|div[data-baseweb="textarea"]|div[data-baseweb="select"] > div',
      f'background:{u["IN"]} !important; background-color:{u["IN"]} !important; border:1px solid {u["BD"]} !important; border-radius:6px !important;')
    R(P, 'div[data-baseweb="base-input"]|div[data-baseweb="base-input"] > div', 'background:transparent !important; background-color:transparent !important;')
    R(P, 'input|textarea', f'background-color:{u["IN"]} !important; color:{u["T"]} !important; -webkit-text-fill-color:{u["T"]} !important; '
                           f'caret-color:{u["T"]}; font-size:13px !important;')
    R(P, 'div[data-baseweb="select"] div|div[data-baseweb="select"] span|div[data-baseweb="select"] input',
      f'background-color:{u["IN"]} !important; color:{u["T"]} !important; -webkit-text-fill-color:{u["T"]} !important; font-size:13px !important;')
    R(P, 'div[data-baseweb="select"] svg|[data-testid="stNumberInput"] button svg', f'fill:{u["T"]} !important; color:{u["T"]} !important;')
    R(P, 'input:disabled|textarea:disabled', 'background-color:#E3E9F0 !important; color:#4D6682 !important; -webkit-text-fill-color:#4D6682 !important;')
    R(P, 'div[data-baseweb="input"]:has(input:disabled)|[data-testid="stNumberInputContainer"]:has(input:disabled)',
      'background:#E3E9F0 !important; background-color:#E3E9F0 !important;')
    R(P, 'div[data-baseweb="select"]:has([aria-disabled="true"]) div', 'background-color:#E3E9F0 !important;')
    R(P, '[data-testid="stNumberInput"] button', f'background-color:{u["BOX"]} !important; color:{u["T"]} !important; border-color:{u["BD"]} !important;')
    R(P, '[data-testid="stFileUploaderDropzone"]', f'background-color:{u["IN"]} !important; border:1px dashed {u["BD"]} !important;')
    R(P, '[data-testid="stFileUploaderDropzone"] *', f'color:{u["T"]} !important;')
    R(P, '[data-testid="stFileUploaderDropzone"] button', f'background:{u["BTN"]} !important; color:#FFFFFF !important; border:1px solid #2A3E54 !important;')
    R(M, '[data-testid="stAlert"]', f'background:#E9EFF6 !important; border:1px solid {u["TB"]} !important; border-radius:8px !important; font-size:12.5px !important;')
    R(M, '[data-testid="stAlert"] p|[data-testid="stAlert"] span|[data-testid="stAlert"] div', f'color:#1F3F5C !important;')
    R(M, '[data-testid="stExpander"]|[data-testid="stExpander"] details', f'background:{u["BOX"]} !important; border:1px solid {u["BD"]} !important; border-radius:8px !important;')
    R(M, '[data-testid="stExpander"] summary|[data-testid="stExpander"] summary p|[data-testid="stExpander"] summary span|[data-testid="stExpander"] summary svg',
      f'color:{u["T"]} !important; fill:{u["T"]} !important; background:transparent !important;')
    # ---- buttons and tabs: same size / colours as the dashboard and the UFROEDI bar ----
    nb = ':not(.st-key-hubbar *):not(.st-key-topnav *):not(.st-key-sidenav *)'   # tabs get their own rules below
    R(M, f'.stButton button{nb}|.stDownloadButton button{nb}',
      f'background:{u["BTN"]} !important; border:1px solid #2A3E54 !important; border-radius:8px !important; font-weight:700 !important; '
      'font-size:14px !important; width:100%; padding:.35rem .8rem !important; box-shadow:none !important;')
    R(M, f'.stButton button{nb} p|.stButton button{nb} span|.stDownloadButton button{nb} p|.stDownloadButton button{nb} span',
      'color:#FFFFFF !important; font-weight:700 !important; font-size:14px !important;')
    R(M, f'.stButton button{nb}:hover|.stDownloadButton button{nb}:hover', 'background:#2F4A64 !important;')
    R(M, f'.stButton button{nb}:disabled', 'background:#A9B7C6 !important; border-color:#A9B7C6 !important;')
    R(M, f'.stButton button{nb}:disabled p', 'color:#EEF2F6 !important;')
    for scope, nav in ((M, '.st-key-topnav'), (S, '.st-key-sidenav')):
        al = 'justify-content:flex-start; text-align:left;' if nav.endswith('sidenav') else ''
        R(scope, f'{nav} button', f'font-size:13px !important; padding:.35rem .4rem !important; border-radius:8px !important; {al}')
        R(scope, f'{nav} button[kind="secondary"]|{nav} button[data-testid="stBaseButton-secondary"]',
          f'background:{u["BOX"]} !important; border:1px solid {u["BD"]} !important; box-shadow:none !important;')
        R(scope, f'{nav} button[kind="secondary"] *|{nav} button[data-testid="stBaseButton-secondary"] *',
          'color:#000000 !important; -webkit-text-fill-color:#000000 !important; font-weight:700 !important; font-size:13px !important;')
        R(scope, f'{nav} button[kind="secondary"]:hover|{nav} button[data-testid="stBaseButton-secondary"]:hover',
          'background:#D3DCE6 !important;')
        R(scope, f'{nav} button[kind="primary"]|{nav} button[data-testid="stBaseButton-primary"]',
          'background:linear-gradient(180deg,#FFFFFF,#CBD6E2) !important; border:2px solid #1B2B3C !important; '
          'box-shadow:0 3px 8px rgba(20,35,55,.45) !important; outline:none !important;')
        R(scope, f'{nav} button[kind="primary"] *|{nav} button[data-testid="stBaseButton-primary"] *',
          'color:#000000 !important; -webkit-text-fill-color:#000000 !important; font-weight:800 !important; font-size:13px !important;')
    # ---- tables ----
    R(M, '.htbl-wrap|.bt-wrap', f'background:#FFFFFF !important; border:1px solid {u["TB"]} !important; border-radius:6px !important;')
    R(M, 'table.htbl|table.bt', f'color:{u["T"]} !important; font-size:12.5px !important;')
    R(M, 'table.htbl th|table.bt th|table.bt thead tr', f'background:#D3DCE6 !important; color:{u["H"]} !important; border:1px solid {u["TB"]} !important; font-weight:700 !important;')
    R(M, 'table.htbl td|table.bt td|table.bt td:first-child', f'background:#FFFFFF !important; color:{u["T"]} !important; border:1px solid {u["TB"]} !important;')
    R(M, 'table.htbl tr:nth-child(even) td|table.bt tbody tr:nth-child(even) td', f'background:{u["BOX"]} !important;')
    R(M, 'table.bt tbody tr:hover td', 'background:#E1E9F1 !important;')
    R(M, '[data-testid="stDataFrame"]|[data-testid="stDataEditor"]', f'border:1px solid {u["TB"]} !important; border-radius:6px !important;')
    # ---- sidebar ----
    R(S, '', f'background:linear-gradient(190deg,#E4ECF4 0%,#BFCBD9 45%,#A5B5C6 75%,#D3DAE2 100%) !important; border-right:1px solid {u["BD"]} !important;')
    R(S, 'p|li|label|small|strong|b|[data-testid="stCaptionContainer"]', f'color:{u["T"]} !important;')
    R(S, '.sb-brand|.sb-brand *', f'color:{u["H"]} !important;')
    R(S, '.sb-brand', f'font-size:22px !important; border-bottom:2px solid {u["ACC"]} !important;')
    R(S, '.sb-brand small|.sb-h', f'color:{u["ACC2"]} !important; font-size:11px !important; font-weight:800 !important; opacity:1 !important;')
    R(S, '.sb-row|.sb-status', f'background:#FFFFFF !important; border:1px solid {u["BD"]} !important; border-radius:8px !important; color:{u["T"]} !important;')
    R(S, '.sb-row *|.sb-status *', f'color:{u["T"]} !important;')
    out = []
    for scope, sels, body in rules:
        parts = sels.split("|") if sels else [""]
        out.append(",".join(scope.rstrip() + (" " + s if s else "") for s in parts) + "{" + body + "}")
    raw = (
        ':root { color-scheme: light !important; }'
        'html, body { background:#8FA3B8 !important; color-scheme: light !important; }'
        'html body .stApp { background:linear-gradient(135deg,#E4ECF4 0%,#BFCBD9 26%,#94A8BD 50%,#B7C4D2 72%,#E1E9F1 100%) fixed !important; '
        f'color:{u["T"]} !important; font-family:{u["FONT"]} !important; }}'
        'html body .stApp [data-testid="stAppViewContainer"], html body .stApp [data-testid="stMain"] { background:transparent !important; }'
        f'html body .stApp button, html body .stApp input, html body .stApp textarea {{ font-family:{u["FONT"]} !important; }}'
        f'html body div[data-baseweb="popover"] ul, html body div[data-baseweb="popover"] li {{ background:#FFFFFF !important; color:{u["T"]} !important; }}'
        f'html body div[data-baseweb="popover"] li * {{ color:{u["T"]} !important; }}'
        'html body div[data-baseweb="popover"] li:hover, html body div[data-baseweb="popover"] li[aria-selected="true"] { background:#D3DCE6 !important; }'
    )
    return raw + "".join(out)


UNIFY_CSS = _unify_css()


_SEC_N = [0]


@contextmanager
def section(title=None):
    _SEC_N[0] += 1
    try:
        box = st.container(key=f"hubsec_{_SEC_N[0]}")
    except TypeError:
        box = st.container()
    with box:
        if title:
            md(f'<div class="hub-st">{hesc(title)}</div>')
        yield


def _tiles_html(items, color="#6F849B"):
    cells = "".join(f'<div class="hub-tile" style="border-left-color:{color}"><div class="l">{hesc(str(a))}</div>'
                    f'<div class="v">{hesc(str(b))}</div></div>' for a, b in items)
    return f'<div class="hub-tiles">{cells}</div>'


def _logo_svg(size=66):
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" style="flex:none">'
            '<defs><radialGradient id="hubl" cx=".35" cy=".3" r=".85"><stop offset="0" stop-color="#F2FAFF"/><stop offset=".45" stop-color="#6FA7D6"/>'
            '<stop offset="1" stop-color="#1F3F63"/></radialGradient></defs>'
            '<ellipse cx="32" cy="60" rx="17" ry="3" fill="#000" opacity=".3"/>'
            '<path d="M32 4 C32 4 11 27 11 41 a21 21 0 0 0 42 0 C53 27 32 4 32 4Z" fill="url(#hubl)" stroke="#17324F" stroke-width="1.6"/>'
            '<path d="M17 40 q7.5 -5 15 0 t15 0" fill="none" stroke="#DDF0FF" stroke-width="2" stroke-linecap="round"/>'
            '<path d="M19 47 q6.5 -4 13 0 t13 0" fill="none" stroke="#BFE0FA" stroke-width="2" stroke-linecap="round"/></svg>')


def _icon_svg(app, size=58):
    head = f'<svg width="{size}" height="{size}" viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" style="flex:none">'
    if app == "uf":
        return (head + '<defs><linearGradient id="icu" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#1C5A8E"/>'
                '<stop offset=".4" stop-color="#A9D6F5"/><stop offset="1" stop-color="#1C5A8E"/></linearGradient></defs>'
                '<ellipse cx="32" cy="59" rx="18" ry="3" fill="#000" opacity=".22"/>'
                '<rect x="17" y="6" width="30" height="50" rx="11" fill="url(#icu)" stroke="#0F3A5E" stroke-width="2"/>'
                '<g stroke="#FFFFFF" stroke-opacity=".85" stroke-width="1.7" stroke-linecap="round">'
                '<line x1="24" y1="14" x2="24" y2="48"/><line x1="29" y1="12" x2="29" y2="50"/>'
                '<line x1="35" y1="12" x2="35" y2="50"/><line x1="40" y1="14" x2="40" y2="48"/></g></svg>')
    if app == "ro":
        return (head + '<defs><linearGradient id="icr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#DDEBFA"/>'
                '<stop offset=".5" stop-color="#4A7FB8"/><stop offset="1" stop-color="#16395F"/></linearGradient></defs>'
                '<ellipse cx="30" cy="56" rx="26" ry="3" fill="#000" opacity=".22"/>'
                '<rect x="5" y="22" width="44" height="28" rx="8" fill="url(#icr)" stroke="#12304F" stroke-width="2"/>'
                '<rect x="18" y="20" width="4" height="32" rx="1.5" fill="#C9D6E3" stroke="#12304F"/>'
                '<rect x="32" y="20" width="4" height="32" rx="1.5" fill="#C9D6E3" stroke="#12304F"/>'
                '<ellipse cx="49" cy="36" rx="6" ry="14" fill="#E6F1FB" stroke="#12304F" stroke-width="2"/>'
                '<path d="M57 8 C57 8 51 16 51 20.5 a6 6 0 0 0 12 0 C63 16 57 8 57 8Z" fill="#6FD0F7" stroke="#0B4A7E"/></svg>')
    return (head + '<ellipse cx="32" cy="59" rx="24" ry="3" fill="#000" opacity=".22"/>'
            '<rect x="6" y="14" width="7" height="40" rx="2" fill="#B0463A" stroke="#6B2A22"/>'
            '<rect x="51" y="14" width="7" height="40" rx="2" fill="#2F6DB5" stroke="#173F70"/>'
            '<rect x="17" y="16" width="5" height="36" rx="1.5" fill="#6FD1B0" stroke="#1E6B58"/>'
            '<rect x="25" y="16" width="5" height="36" rx="1.5" fill="#F0B24A" stroke="#8A5200"/>'
            '<rect x="33" y="16" width="5" height="36" rx="1.5" fill="#6FD1B0" stroke="#1E6B58"/>'
            '<rect x="41" y="16" width="5" height="36" rx="1.5" fill="#F0B24A" stroke="#8A5200"/>'
            '<polygon points="34,3 25,28 31,28 27,44 42,21 35,21 39,3" fill="#FFC400" stroke="#8A5200" stroke-linejoin="round"/></svg>')


def _train_svg(uf, ro, edi):
    """UF -> RO -> EDI schematic with the flows taken from the three projects."""
    feed = _fl(uf, "uf_feed_flow")
    rec = _fl(uf, "uf_recovery_calc") or _fl(uf, "uf_recovery", 95.0)
    net = feed * rec / 100 if feed else 0.0
    ro_p, edi_p = _fl(ro, "product_flow"), _fl(edi, "product_flow")
    uf_name = _txt(uf, "selected_module", "UF module")
    ro_name = _txt(ro, "model1", "RO membrane")
    edi_name = _txt(edi, "mod_name", "EDI module")
    n_edi = _txt(edi, "n_modules", "")

    def fl(v):
        return f"{v:,.1f} m³/h" if v > 0 else "- m³/h"

    def t(x, y, s, size=13, w=600, fill="#14202B", anchor="middle"):
        return (f'<text x="{x}" y="{y}" font-family="Segoe UI,Arial,sans-serif" font-size="{size}" font-weight="{w}" '
                f'fill="{fill}" text-anchor="{anchor}">{hesc(str(s))}</text>')

    def arrow(x1, x2, y, label):
        return (f'<line x1="{x1}" y1="{y}" x2="{x2 - 9}" y2="{y}" stroke="#4A6483" stroke-width="4" stroke-linecap="round"/>'
                f'<polygon points="{x2},{y} {x2 - 14},{y - 8} {x2 - 14},{y + 8}" fill="#4A6483"/>' + t((x1 + x2) / 2, y - 12, label, 12, 700, "#2C4057"))

    def box(x, w, color, title, sub1, sub2):
        return (f'<rect x="{x + 4}" y="{44}" width="{w}" height="84" rx="14" fill="#000" opacity=".16"/>'
                f'<rect x="{x}" y="38" width="{w}" height="84" rx="14" fill="#FFFFFF" stroke="{color}" stroke-width="3"/>'
                f'<rect x="{x}" y="38" width="{w}" height="28" rx="14" fill="{color}"/><rect x="{x}" y="52" width="{w}" height="14" fill="{color}"/>'
                + t(x + w / 2, 58, title, 15, 800, "#FFFFFF") + t(x + w / 2, 90, sub1, 12, 700) + t(x + w / 2, 108, sub2, 11, 500, "#4D6682"))

    o = [f'<svg viewBox="0 0 1000 170" width="100%" xmlns="http://www.w3.org/2000/svg" style="display:block;height:auto">',
         '<rect x="1" y="1" width="998" height="168" rx="14" fill="#F2F6FA" stroke="#5E7289" stroke-width="1.5"/>',
         box(24, 120, "#5B7592", "FEED", fl(feed), "raw water"),
         arrow(144, 214, 80, ""),
         box(214, 176, APPS["uf"]["color"], "UF", uf_name[:24], f"net {fl(net)}"),
         arrow(390, 470, 80, fl(net)),
         box(470, 176, APPS["ro"]["color"], "RO", ro_name[:24], f"product {fl(ro_p)}"),
         arrow(646, 726, 80, fl(ro_p)),
         box(726, 150, APPS["edi"]["color"], "EDI", (edi_name + (f" × {n_edi}" if n_edi else ""))[:22], f"product {fl(edi_p)}"),
         arrow(876, 944, 80, ""),
         f'<circle cx="962" cy="80" r="22" fill="#D7ECF8" stroke="#2F6DB5" stroke-width="3"/>'
         '<path d="M962 66 C962 66 953 77 953 83 a9 9 0 0 0 18 0 C971 77 962 66 962 66Z" fill="#2F8FD6"/>',
         t(962, 124, "ultrapure", 11, 700, "#2C4057"),
         "</svg>"]
    return "".join(o)


def _handoff_checks(uf, ro, edi):
    items = []
    feed = _fl(uf, "uf_feed_flow")
    rec = _fl(uf, "uf_recovery_calc") or _fl(uf, "uf_recovery", 95.0)
    if feed > 0 and _link_on():
        ch = _chain(uf, ro, edi)
        items.append(("ok", f"Linked flows: UF net filtrate {ch['net']:,.1f} m³/h ({rec:.1f} % recovery) = RO influent; RO permeate "
                            f"{ch['edi_feed']:,.1f} m³/h = EDI influent."))
    elif feed > 0:
        items.append(("info", f"UF net filtrate is {feed * rec / 100:,.1f} m³/h ({rec:.1f} % recovery) - compare it with the RO raw-feed "
                              f"flow shown on the RO Design page."))
    q_edi, ro_p = _fl(edi, "product_flow"), _fl(ro, "product_flow")
    rec_e = _fl(edi, "recovery_pct", 95.0)
    if q_edi > 0 and ro_p > 0 and rec_e > 0:
        need = q_edi / (rec_e / 100)
        if ro_p + 1e-9 >= need:
            items.append(("ok", f"RO product {ro_p:,.1f} m³/h covers the EDI feed demand of {need:,.1f} m³/h."))
        else:
            items.append(("warn", f"RO product {ro_p:,.1f} m³/h is below the EDI feed demand of {need:,.1f} m³/h "
                                  f"(EDI product {q_edi:,.1f} m³/h at {rec_e:.0f} % recovery)."))
    else:
        items.append(("info", "Enter the RO and EDI product flows to check the RO -> EDI hand-off."))
    return items


# =====================================================
# COMMON PROJECT  (one folder per project: <name>/<name>.uff + .ro + .edi + project.json, shared by UF / RO / EDI)
# =====================================================
PROJECTS_ROOT = HERE / "UFROEDI_Projects"
INFO_KEYS = ("pi_client", "pi_location", "pi_engineer", "pi_number", "pi_date", "pi_revision", "pi_comments")
_OLD_DIRS = {"uf": "UltraPRO_Projects", "ro": "HSKH_RO_Projects", "edi": "HSKH_EDI_Projects"}


def _safe_name(name):
    s = re.sub(r"[^\w\- ]+", "", str(name)).strip().replace(" ", "_")
    return s or "Project"


def _read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_json(p, d):
    try:
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        Path(p).write_text(json.dumps(d, indent=2, default=str), encoding="utf-8")
        return True
    except OSError:
        return False


def _migrate_old_projects():
    """Once: copy the projects of the three old separate folders into the common folder (nothing is deleted or overwritten)."""
    flag = PROJECTS_ROOT / ".migrated"
    if flag.exists():
        return
    try:
        PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
        for app, old in _OLD_DIRS.items():
            ext = APPS[app]["ext"]
            for f in (HERE / old).glob(f"*/*{ext}"):
                dst = PROJECTS_ROOT / f.parent.name / f.name
                if not dst.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst)
        flag.write_text("done", encoding="utf-8")
    except OSError:
        pass


def _project_dirs():
    try:
        return [d for d in PROJECTS_ROOT.iterdir() if d.is_dir()]
    except OSError:
        return []


def _active_name():
    n = ss.get("_hub_project")
    if n:
        return n
    try:
        n = (PROJECTS_ROOT / ".active").read_text(encoding="utf-8").strip()
    except OSError:
        n = ""
    if not n:
        dirs = sorted(_project_dirs(), key=lambda d: d.stat().st_mtime, reverse=True)
        n = dirs[0].name if dirs else "Project_" + datetime.now().strftime("%Y%m%d_%H%M")
    ss["_hub_project"] = n
    return n


def _proj_dir(name=None):
    return PROJECTS_ROOT / _safe_name(name or _active_name())


def _proj_file(app, name=None):
    n = _safe_name(name or _active_name())
    return PROJECTS_ROOT / n / f"{n}{APPS[app]['ext']}"


def _info():
    """Project information shared by the three apps (client, location, number ...)."""
    n = _active_name()
    if ss.get("_hub_info_for") != n:
        d = _read_json(_proj_dir(n) / "project.json")
        if not d:
            for a in APPS:
                f = _read_json(_proj_file(a, n))
                if f:
                    d = {k: f[k] for k in INFO_KEYS if f.get(k) not in (None, "")}
                    break
        ss["_hub_info"] = d or {}
        ss["_hub_info_for"] = n
    return ss["_hub_info"]


def _point_apps_to(folder):
    """Tell each app which file to auto-load when it starts fresh."""
    PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    for app, cfg in APPS.items():
        try:
            (PROJECTS_ROOT / f".last_project_{app}").write_text(f"{folder}/{folder}{cfg['ext']}", encoding="utf-8")
        except OSError:
            pass
    try:
        (PROJECTS_ROOT / ".active").write_text(ss.get("_hub_project", folder), encoding="utf-8")
    except OSError:
        pass
    ss["_hub_synced"] = folder


def _hub_bootstrap():
    _migrate_old_projects()
    n = _active_name()
    f = _safe_name(n)
    try:
        (PROJECTS_ROOT / f).mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    if ss.get("_hub_synced") != f:
        _point_apps_to(f)


def _reset_for_project(name):
    """Make `name` the active project: every app starts fresh and loads that project's files."""
    ss["_hub_stash"] = {}
    ss.pop("_hub_ro_perm", None)
    ss.pop("_hub_report", None)
    for k in [k for k in ss.keys() if isinstance(k, str) and k.startswith("ui_pi_")]:
        del ss[k]
    ss["_hub_project"] = name
    ss.pop("_hub_info_for", None)
    _point_apps_to(_safe_name(name))


def _hub_create_project():
    name = str(ss.get("ui_hub_newname", "")).strip()
    if not name:
        ss["_hub_msg"] = ("warn", "Enter a name for the new project.")
        return
    d = PROJECTS_ROOT / _safe_name(name)
    if d.exists() and any(d.iterdir()):
        ss["_hub_msg"] = ("warn", f"A project folder named '{d.name}' already exists - use Open, or choose another name.")
        return
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        ss["_hub_msg"] = ("warn", f"Could not create the folder: {e}")
        return
    _reset_for_project(name)
    _write_json(d / "project.json", {"project_name": name, "pi_date": datetime.now().strftime("%d %b %Y"), "pi_revision": "0"})
    ss["ui_hub_newname"] = ""
    ss["_hub_msg"] = ("ok", f"Project folder created: {d}")


def _hub_open(folder, goto=None):
    pj = _read_json(PROJECTS_ROOT / folder / "project.json")
    name = pj.get("project_name") or folder
    if _safe_name(name) != folder:
        name = folder
    _reset_for_project(name)
    ss["_hub_msg"] = ("ok", f"Opened project '{name}' - UF, RO and EDI load their own files from {PROJECTS_ROOT / folder}.")
    if goto:
        _hub_goto(goto)


def _hub_open_project(app, rel):
    """Dashboard 'Recent projects': open the whole common project, then go to that app."""
    _hub_open(str(rel).replace("\\", "/").split("/")[0], app)


def _saveable(k):
    return isinstance(k, str) and not k.startswith(("_", "ui_", "FormSubmitter", "nav", "w_"))


def _snapshot_body(app, snap):
    body = {}
    saved = snap.get("_saved")
    for src in ((saved if isinstance(saved, dict) else {}), snap):
        for k, v in src.items():
            if _saveable(k):
                try:
                    json.dumps(v)
                    body[k] = v
                except (TypeError, ValueError):
                    pass
    body["project_name"] = _active_name()
    body["_meta"] = {"app": APPS[app]["title"], "version": 3, "saved_at": datetime.now().isoformat(timespec="seconds")}
    return body


def _hub_save_project():
    n = _active_name()
    d = _proj_dir(n)
    info = dict(_info())
    info["project_name"] = n
    info["saved_at"] = datetime.now().isoformat(timespec="seconds")
    ok = _write_json(d / "project.json", info)
    stash = ss.get("_hub_stash") or {}
    for app in APPS:
        snap = stash.get(app)
        if snap:
            ok = _write_json(_proj_file(app, n), _snapshot_body(app, snap)) and ok
    ss["_hub_msg"] = ("ok", f"Project '{n}' saved in {d}") if ok else ("warn", f"Could not write to {d}")


def _cb_info(k):
    _info()[k] = ss.get(f"ui_pi_{k}", "")


def _sync_project_info(app):
    """Every app uses the common project name and project information (called from inside the app, after its load)."""
    n = _active_name()
    info = _info()
    saved = ss.get("_saved")

    def put(k, v):
        ss[k] = v
        if isinstance(saved, dict):
            saved[k] = v

    put("project_name", n)
    for k in INFO_KEYS:
        if info.get(k) not in (None, ""):
            put(k, info[k])


def _list_projects():
    rows = []
    for d in _project_dirs():
        files = {a: d / f"{d.name}{cfg['ext']}" for a, cfg in APPS.items()}
        have = {a: p.exists() for a, p in files.items()}
        pj = _read_json(d / "project.json")
        if not pj and not any(have.values()):
            continue
        times = [p.stat().st_mtime for p in files.values() if p.exists()]
        if (d / "project.json").exists():
            times.append((d / "project.json").stat().st_mtime)
        client = pj.get("pi_client") or next((_read_json(p).get("pi_client", "") for a, p in files.items() if have[a]), "")
        rows.append({"folder": d.name, "name": pj.get("project_name") or d.name, "client": client or "", "have": have,
                     "mtime": max(times) if times else d.stat().st_mtime})
    return sorted(rows, key=lambda r: r["mtime"], reverse=True)


def render_projects():
    md('<div class="hub-hero">' + _logo_svg(54) + '<div><div class="hub-title" style="font-size:32px">PROJECTS</div>'
       '<div class="hub-sub">One project folder for Ultrafiltration · Reverse Osmosis · Electrodeionization</div>'
       f'<div class="hub-sub2">Folder: {hesc(str(PROJECTS_ROOT))}</div></div></div>')
    msg = ss.pop("_hub_msg", None)
    if msg:
        (st.success if msg[0] == "ok" else st.warning)(msg[1])

    n = _active_name()
    info = _info()
    with section("Active project"):
        tiles = [("Project", n), ("Folder", _safe_name(n))]
        for app, cfg in APPS.items():
            p = _proj_file(app, n)
            tiles.append((f"{cfg['code']} file", f"saved {_ago(p.stat().st_mtime)}" if p.exists() else "not started"))
        md(_tiles_html(tiles))
        labels = [("Client", "pi_client"), ("Location", "pi_location"), ("Prepared by", "pi_engineer"),
                  ("Project number", "pi_number"), ("Date", "pi_date"), ("Revision", "pi_revision")]
        c = st.columns(3)
        for i, (lab, k) in enumerate(labels):
            c[i % 3].text_input(lab, value=str(info.get(k, "")), key=f"ui_pi_{k}", on_change=_cb_info, args=(k,))
        st.text_area("Comments", value=str(info.get("pi_comments", "")), key="ui_pi_pi_comments", on_change=_cb_info, args=("pi_comments",), height=80)
        b = st.columns([1.3, 4])
        b[0].button("💾 Save project", key="ui_hub_save", on_click=_hub_save_project)
        b[1].caption("UF, RO and EDI also save automatically into this folder every time you work in them. "
                     "The client, location, number ... above are used by all three apps.")

    with section("Create a new project folder"):
        c = st.columns([3, 1.2])
        c[0].text_input("New project name", key="ui_hub_newname", placeholder="e.g. NTPC Korba Stage-II", label_visibility="collapsed")
        c[1].button("📁 Create folder", key="ui_hub_create", on_click=_hub_create_project)
        st.caption("Creates the folder and makes it the active project: UF, RO and EDI all start empty and save into it.")

    with section("Open project"):
        rows = _list_projects()
        if not rows:
            st.info("No project folders yet - create one above.")
        else:
            widths = [2.8, 1.8, 1.9, 1.3, 1]
            h = st.columns(widths)
            for col, text in zip(h, ["Project", "Client", "Parts saved", "Edited", ""]):
                col.markdown(f'<span class="hub-lh">{text}</span>', unsafe_allow_html=True)
            for r in rows[:30]:
                c = st.columns(widths)
                mark = " ".join(f"{'✔' if r['have'][a] else '–'}{APPS[a]['code']}" for a in APPS)
                active = " (active)" if _safe_name(r["name"]) == _safe_name(n) else ""
                c[0].markdown(f"**{hesc(r['name'])}**{active}", unsafe_allow_html=True)
                c[1].markdown(hesc(r["client"] or "-"))
                c[2].markdown(mark)
                c[3].markdown(_ago(r["mtime"]))
                c[4].button("Open", key=f"ui_hub_openp_{r['folder']}", on_click=_hub_open, args=(r["folder"], "dashboard"))


# =====================================================
# FLOW LINKS  (UF net filtrate -> RO feed ; RO product -> EDI feed)
# =====================================================
def _link_on():
    return bool(ss.get("_hub_link", True))


def _cb_link():
    ss["_hub_link"] = bool(ss.get("ui_hub_link_w", True))


def _link_water_on():
    return bool(ss.get("_hub_link_water", True))


def _cb_link_water():
    ss["_hub_link_water"] = bool(ss.get("ui_hub_linkw_w", True))


def _uf_net(d):
    """Net UF filtrate (m3/h) = effluent that becomes the RO influent."""
    feed = _fl(d, "uf_feed_flow")
    rec = _fl(d, "uf_recovery_calc") or _fl(d, "uf_recovery", 95.0)
    return feed * rec / 100 if feed > 0 else 0.0


def _ro_unit_flows(d):
    """Per 1 m3/h of plant product: (raw feed, pass-1 feed incl. recycle, recycled concentrate) - same logic as the RO app."""
    passes = int(min(max(_fl(d, "passes", 1), 1), 6))
    rec = [min(max(_fl(d, f"p{n}_rec", 75.0 if n == 1 else 85.0), 1), 99) / 100 for n in range(1, passes + 1)]
    p, f, c = [0.0] * passes, [0.0] * passes, [0.0] * passes
    p[-1] = 1.0
    for i in range(passes - 1, -1, -1):
        f[i] = p[i] / rec[i]
        c[i] = f[i] - p[i]
        if i > 0:
            p[i - 1] = f[i]
    circ = sum(c[1:]) if (passes >= 2 and bool(d.get("recycle", True))) else 0.0
    return f[0] - circ, f[0], circ


def _ro_raw_per_product(d):
    """RO raw-feed flow needed per 1 m3/h of plant product."""
    return _ro_unit_flows(d)[0]


def _chain(uf, ro, edi):
    """Linked flows in m3/h: UF net -> RO feed -> RO product -> EDI feed -> EDI product."""
    net = _uf_net(uf)
    k = _ro_raw_per_product(ro)
    ro_prod = net / k if (net > 0 and k > 0) else _fl(ro, "product_flow")
    rec_e = min(max(_fl(edi, "recovery_pct", 95.0), 1.0), 100.0)
    edi_prod = ro_prod * rec_e / 100 if ro_prod > 0 else 0.0
    return {"net": net, "ro_feed": net, "ro_prod": ro_prod, "edi_feed": ro_prod, "edi_prod": edi_prod, "rec_e": rec_e}


_UF2RO = {"ca": "ca", "mg": "mg", "na": "na", "k": "k", "ammonium": "nh4", "sr": "sr", "ba": "ba", "fluoride": "f", "cl": "cl",
          "so4": "so4", "no3": "no3", "co3": "co3", "hco3": "hco3", "boron": "boron", "silica": "sio2", "iron": "fe",
          "manganese": "mn", "feed_ph": "ph", "temperature": "temp_c"}
_RO2EDI = ("nh4", "k", "na", "mg", "ca", "sr", "ba", "fe", "mn", "f", "cl", "so4", "no3", "co3", "hco3", "br", "sio2", "co2")


def _uf_has_water(d):
    return any(_fl(d, k) > 0 for k in ("ca", "mg", "na", "cl", "hco3", "so4"))


def _feed_readonly(app):
    """RO / EDI influent-water page is read-only while it is fed from the previous stage."""
    if not _link_water_on():
        return False
    if app == "ro":
        return _uf_has_water(_app_data("uf")[0])
    return bool(ss.get("_hub_ro_perm"))


def _feed_title(app):
    return "💧 Influent Water  (= UF effluent)" if app == "ro" else "💧 Influent Water  (= RO effluent)"


def _feed_note(app):
    if app == "ro":
        st.info("**RO influent = UF effluent.** These values are read from the Feed Water analysis entered on the UF page "
                "(dissolved ions pass through ultrafiltration unchanged; turbidity, TSS and SDI are removed by the UF). "
                "To change them, edit the UF → Feed page.")
    else:
        st.info("**EDI influent = RO effluent (permeate).** These values are the permeate quality calculated by the RO design "
                "(from the UF effluent analysis and the RO passes, membranes and chemicals). To change them, change the RO design "
                "or the UF feed water.")


class _HubROSt:
    """Proxy of `st` used while the influent page is drawn: every input widget is shown but disabled."""
    _W = ("number_input", "selectbox", "checkbox", "radio", "text_input", "text_area", "button", "file_uploader", "toggle",
          "slider", "select_slider", "multiselect", "data_editor")

    def __init__(self, real):
        self._r = real

    def __getattr__(self, name):
        a = getattr(self._r, name)
        if name in self._W and callable(a):
            return lambda *x, **k: a(*x, **{**k, "disabled": True})
        return a


_FEED_WRAPPER = """def view_feed():
    global st, page_title
    if not _hub_feed_readonly():
        return _view_feed_orig()
    _st, _pt = st, page_title
    _pt(_hub_feed_title())
    _hub_feed_note()
    page_title = lambda *a, **k: None
    st = _HubROSt(_st)
    try:
        _view_feed_orig()
    finally:
        st, page_title = _st, _pt


"""


def _hub_ro_capture(ns):
    """End of an RO run: keep the calculated permeate quality (= EDI influent)."""
    if not _link_water_on():
        return
    try:
        d = ns["design_calc"]()
    except Exception:
        d = None
    if not d or not isinstance(d.get("product"), dict):
        ss.pop("_hub_ro_perm", None)
        return
    c = {k: float(v) for k, v in d["product"].items() if isinstance(v, (int, float))}
    try:
        ph = float(d.get("product_ph") or 7.0)
    except (TypeError, ValueError):
        ph = 7.0
    ss["_hub_ro_perm"] = {"c": c, "ph": ph, "t": float(d.get("t") or ss.get("temp_c") or 25.0), "tds": float(d.get("tds_product") or 0.0)}


_RO_WATER_TYPES = ("RO/NF Permeate", "Softened Water", "Well Water", "Ground Water", "Municipal Water", "Surface Water", "Brackish Water", "Sea Water")


def _hub_apply_link(app):
    """Called from inside each app right after its inputs were loaded and before its widgets are drawn:
    common project name/info, UF effluent -> RO influent (water + flow), RO effluent -> EDI influent (water + flow)."""
    _sync_project_info(app)
    if app not in ("ro", "edi"):
        return
    uf = _app_data("uf")[0]
    saved = ss.get("_saved")

    def put(k, v):
        ss[k] = v
        if isinstance(saved, dict):
            saved[k] = v

    if app == "ro":
        if _link_water_on() and _uf_has_water(uf):
            for uk, rk in _UF2RO.items():
                if uf.get(uk) not in (None, ""):
                    put(rk, _fl(uf, uk))
            wt = str(uf.get("water_type") or "")
            if wt == "UF Permeate":
                wt = "Municipal Water"
            if wt in _RO_WATER_TYPES:
                put("water_type", wt)
        if _link_on() and _uf_net(uf) > 0:
            val = _chain(uf, ss, {})["ro_prod"]
            if val > 0:
                put("product_flow", float(val))
    else:
        perm = ss.get("_hub_ro_perm")
        if _link_water_on() and perm:
            c = perm.get("c", {})
            for k in _RO2EDI:
                if k in c:
                    put(k, float(c[k]))
            put("boron", float(c.get("boron", 0.0)) * 1000.0)      # mg/L -> ppb
            put("ph", float(perm.get("ph", 7.0)))
            put("temp_c", float(perm.get("t", 25.0)))
        if _link_on() and _uf_net(uf) > 0:
            val = _chain(uf, _app_data("ro")[0], ss)["edi_prod"]
            if val > 0:
                put("product_flow", float(val))


def _linked_data(base):
    """Dashboard view of the three projects with the linked RO / EDI flows."""
    out = {a: dict(d) if d else {} for a, d in base.items()}
    if _link_on() and _uf_net(out["uf"]) > 0:
        ch = _chain(out["uf"], out["ro"], out["edi"])
        if ch["ro_prod"] > 0:
            out["ro"]["product_flow"] = ch["ro_prod"]
        if ch["edi_prod"] > 0:
            out["edi"]["product_flow"] = ch["edi_prod"]
    return out


def _render_link_note(view):
    """Two switches (flow / water quality) + a one-line explanation above the RO and EDI pages."""
    uf = _app_data("uf")[0]
    net = _uf_net(uf)
    ro_d = ss if view == "ro" else _app_data("ro")[0]
    ed_d = ss if view == "edi" else _app_data("edi")[0]
    ch = _chain(uf, ro_d, ed_d)
    prev = "UF effluent" if view == "ro" else "RO effluent"
    c = st.columns([2.3, 2.9, 5])
    with c[0]:
        st.checkbox(f"🔗 Influent flow = {prev}", value=_link_on(), key="ui_hub_link_w", on_change=_cb_link)
    with c[1]:
        st.checkbox(f"🔗 Influent water quality = {prev}", value=_link_water_on(), key="ui_hub_linkw_w", on_change=_cb_link_water)
    with c[2]:
        if not _link_on():
            st.caption("Flow link is off: enter the plant product flow yourself.")
        elif net <= 0:
            st.caption("No UF design flow yet - set the UF feed flow and design the UF first; until then this page uses its own flow.")
        elif view == "ro":
            raw_u, f0_u, circ_u = _ro_unit_flows(ro_d)
            txt = (f"RO raw feed = UF effluent {net:,.1f} m³/h (kept fixed whatever the number of passes or recoveries). "
                   f"The RO product flow is set from it: {ch['ro_prod']:,.1f} m³/h.")
            if circ_u > 0:
                txt += (f" Pass-1 feed pump flow {f0_u * ch['ro_prod']:,.1f} m³/h = {net:,.1f} raw feed + {circ_u * ch['ro_prod']:,.1f} recycled pass-2 "
                        f"concentrate; untick 'Recycle pass-2+ concentrates to pass 1' to make the pass-1 feed equal the UF effluent.")
            st.caption(txt)
        else:
            st.caption(f"RO permeate {ch['edi_feed']:,.1f} m³/h = EDI influent. The EDI product flow is set from it at "
                       f"{ch['rec_e']:.0f} % recovery: product {ch['edi_prod']:,.1f} m³/h.")


# =====================================================
# COMBINED REPORT  (one professional PDF for UF + RO + EDI)
# =====================================================
# The three apps are run "headless" (no screen output, their own inputs only) in the order UF -> RO -> EDI, with the same
# flow / water-quality links as on screen.  Their own PDF tables are captured and put into ONE document with a cover page,
# contents, executive summary, train / mass balance, water-quality progression, energy & chemicals, limitations and sign-off.
class _HStop(Exception):
    """st.stop() / st.rerun() inside a headless run."""


_H_WIDGETS = {"number_input", "selectbox", "radio", "checkbox", "toggle", "text_input", "text_area", "file_uploader", "button",
              "download_button", "data_editor", "empty", "columns", "tabs"}


class _HCtx:
    def __init__(self, nst):
        self._n = nst

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name in _H_WIDGETS:
            return getattr(self._n, name)
        return lambda *a, **k: _HCtx(self._n)


class _HSecrets:
    def __getitem__(self, k):
        raise KeyError(k)

    def get(self, k, d=None):
        return d


class _HNullSt(types.ModuleType):
    """A 'streamlit' that draws nothing: widgets simply return the value stored in the (private) session state."""

    def __init__(self, state):
        super().__init__("streamlit")
        self.__path__ = []
        self.session_state = state
        self.secrets = _HSecrets()
        self.sidebar = _HCtx(self)
        self.components = types.SimpleNamespace(v1=types.SimpleNamespace(html=lambda *a, **k: None))

    def set_page_config(self, *a, **k):
        return None

    def stop(self):
        raise _HStop()

    def rerun(self):
        raise _HStop()

    def cache_data(self, *a, **k):
        if a and callable(a[0]):
            return a[0]
        return lambda f: f

    cache_resource = cache_data

    def dialog(self, *a, **k):
        return lambda f: f

    experimental_dialog = dialog

    def columns(self, spec, **k):
        n = spec if isinstance(spec, int) else len(spec)
        return [_HCtx(self) for _ in range(n)]

    def tabs(self, labels, **k):
        return [_HCtx(self) for _ in labels]

    def _v(self, key, default):
        return self.session_state[key] if key is not None and key in self.session_state else default

    def number_input(self, label, min_value=None, max_value=None, value=None, step=None, format=None, key=None, **k):
        if value is None:
            value = min_value if min_value is not None else 0.0
        return self._v(key, value)

    def selectbox(self, label, options, index=0, key=None, **k):
        options = list(options)
        return self._v(key, options[index] if options else None)

    radio = selectbox

    def checkbox(self, label, value=False, key=None, **k):
        return self._v(key, value)

    toggle = checkbox

    def text_input(self, label, value="", key=None, **k):
        return self._v(key, value)

    text_area = text_input

    def file_uploader(self, *a, **k):
        return None

    def button(self, *a, **k):
        return False

    def download_button(self, *a, **k):
        return False

    def data_editor(self, df, *a, **k):
        return df

    def empty(self):
        return _HCtx(self)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: _HCtx(self)


def _hl_import(null_st, mods):
    real = builtins.__import__

    def _imp(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 0 and (name == "streamlit" or name.startswith("streamlit.")):
            return null_st
        if level == 0 and name in mods:
            return mods[name]
        return real(name, globals, locals, fromlist, level)
    return _imp


def _hl_ultrapro(null_st):
    """Headless copy of ultrapro_ui (its vendor selector draws widgets) - only the private state is touched."""
    src = _module_source("ultrapro_ui")
    if src is None:
        return None
    src = src.replace(_OPTION_MENU_IMPORT, "try:\n    from streamlit_option_menu import option_menu\nexcept ImportError:\n    option_menu = None")
    mod = types.ModuleType("ufroedi_headless_ultrapro_ui")
    bi = dict(vars(builtins))
    bi["__import__"] = _hl_import(null_st, {})
    mod.__dict__["__builtins__"] = bi
    exec(compile(src, "<ultrapro_ui-headless>", "exec"), mod.__dict__)
    return mod


_DISPATCH_RE = re.compile(r"\n# =+\n# DISPATCH\n")
_HL_VIEWS = {"uf": ("view_feed", "view_uf_design", "view_uf_configuration", "view_uf_backwash", "view_uf_ceb", "view_uf_cip",
                    "view_uf_additional", "view_uf_design", "view_uf_configuration", "view_uf_additional"),
             "ro": ("view_feed", "view_design", "view_chem", "view_hyd", "view_quality"),
             "edi": ("view_feed", "view_module", "view_power", "view_output")}


def _hl_link(app, h, ctx):
    """Same linking as _hub_apply_link, but on the private state `h` of a headless run (ctx = results of the earlier stages)."""
    n = _active_name()
    info = _info()
    saved = h.get("_saved")

    def put(k, v):
        h[k] = v
        if isinstance(saved, dict):
            saved[k] = v

    put("project_name", n)
    for k in INFO_KEYS:
        if info.get(k) not in (None, ""):
            put(k, info[k])
    if app == "ro":
        uf = ctx.get("uf_state") or {}
        if _link_water_on() and _uf_has_water(uf):
            for uk, rk in _UF2RO.items():
                if uf.get(uk) not in (None, ""):
                    put(rk, _fl(uf, uk))
            wt = str(uf.get("water_type") or "")
            if wt == "UF Permeate":
                wt = "Municipal Water"
            if wt in _RO_WATER_TYPES:
                put("water_type", wt)
        if _link_on() and _uf_net(uf) > 0:
            val = _chain(uf, h, {})["ro_prod"]
            if val > 0:
                put("product_flow", float(val))
    elif app == "edi":
        perm = ctx.get("ro_perm")
        if _link_water_on() and perm:
            c = perm.get("c", {})
            for k in _RO2EDI:
                if k in c:
                    put(k, float(c[k]))
            put("boron", float(c.get("boron", 0.0)) * 1000.0)
            put("ph", float(perm.get("ph", 7.0)))
            put("temp_c", float(perm.get("t", 25.0)))
        uf = ctx.get("uf_state") or {}
        if _link_on() and _uf_net(uf) > 0:
            val = _chain(uf, ctx.get("ro_state") or {}, h)["edi_prod"]
            if val > 0:
                put("product_flow", float(val))


def _hl_run(app, state, ctx, notes):
    """Run one app headless on a private copy of its inputs; returns (namespace, private state)."""
    src, origin = _source_for(app)
    if src is None:
        raise FileNotFoundError(f"{APPS[app]['code']} app file not found")
    _install_modules()
    src = _patch_app(app, src)
    cut = _DISPATCH_RE.search(src)
    if not cut:
        raise RuntimeError(f"{APPS[app]['code']}: the DISPATCH section was not found in the app source")
    src = src[:cut.start() + 1]
    try:
        h = copy.deepcopy(state)
    except Exception:
        h = json.loads(json.dumps(state, default=str))
    h["_logged_in"] = True
    null = _HNullSt(h)
    mods = {"ultrapro_ui": _hl_ultrapro(null)} if app == "uf" else {}
    bi = dict(vars(builtins))
    bi["__import__"] = _hl_import(null, mods)
    ns = {"__name__": f"ufroedi_headless_{app}", "__file__": str(HERE / HUB_NAME), "__builtins__": bi,
          "_hub_link": lambda: _hl_link(app, h, ctx), "_hub_feed_readonly": lambda: False,
          "_hub_feed_title": lambda: "", "_hub_feed_note": lambda: None, "_HubROSt": _HubROSt}
    try:
        exec(compile(src, f"{origin} [headless]", "exec"), ns)
    except _HStop:
        pass
    passes = 2 if app == "uf" else 1
    for _ in range(passes):
        for vn in _HL_VIEWS[app]:
            fn = ns.get(vn)
            if not callable(fn):
                continue
            try:
                fn()
            except _HStop:
                pass
            except Exception as e:                      # a page that cannot be evaluated must not stop the report
                msg = f"{APPS[app]['code']}: page '{vn}' could not be evaluated ({type(e).__name__}: {e})"
                if msg not in notes:
                    notes.append(msg)
    return ns, h


def _hl_story(ns):
    """The flowables of the app's own PDF report (the app's document builder is replaced by a recorder)."""
    cap = {}

    class _Rec:
        def __init__(self, *a, **k):
            pass

        def build(self, story, *a, **k):
            cap["story"] = list(story)
    ns["SimpleDocTemplate"] = _Rec
    ns["build_pdf_report"]()
    return cap.get("story", [])


def _ro_perm_from(ns):
    try:
        d = ns["design_calc"]()
    except Exception:
        return None
    if not d or not isinstance(d.get("product"), dict):
        return None
    c = {k: float(v) for k, v in d["product"].items() if isinstance(v, (int, float))}
    try:
        ph = float(d.get("product_ph") or 7.0)
    except (TypeError, ValueError):
        ph = 7.0
    return {"c": c, "ph": ph, "t": float(d.get("t") or ns["ss"].get("temp_c") or 25.0), "tds": float(d.get("tds_product") or 0.0)}


def _rp_uf(ns):
    ss_ = ns["ss"]
    g = ss_.get
    dc = ns["design_check"]()
    tw = ns["treated_water"]()
    cl = ns["compute_cleaning"]()
    feed, perm = ns["compute_permeate"]()
    md_ = g("selected_module_data", {}) or {}
    return {"ok": dc["status"] != "info", "status": dc["status"], "summary": dc["summary"], "checks": dc["checks"],
            "feed_flow": _fl(ss_, "uf_feed_flow"), "net": float(tw["net"]), "waste": float(tw["waste"]), "rec": float(tw["recovery"]),
            "vendor": str(g("uf_vendor_saved", "") or ""), "module": str(g("selected_module", "") or ""),
            "total_modules": int(_fl(ss_, "total_modules")), "online_modules": int(_fl(ss_, "online_modules")),
            "flux": _fl(ss_, "operating_flux_gfd"), "design_flux": _fl(ss_, "uf_flux_gfd"), "area": float(md_.get("area", 0) or 0),
            "avail": float(cl["avail"]["A"]), "feed_kw": _fl(ss_, "feed_pump_hp") * 0.7457, "bw_kw": _fl(ss_, "bw_pump_hp") * 0.7457,
            "cip_kw": _fl(ss_, "cip_pump_hp") * 0.7457, "ceb_rows": cl["ceb"]["rows"], "cip_rows": cl["cip"]["rows"],
            "ceb_flow": float(cl["unit"]["ceb_flow"]), "amt": ns["amt"], "feed": feed, "perm": perm, "state": ss_,
            "trains": f"{int(_fl(ss_, 'trains_online'))} + {int(_fl(ss_, 'standby_trains'))}"}


def _rp_ro(ns):
    ss_ = ns["ss"]
    d = ns["design_calc"]()
    if not d:
        return {"ok": False, "status": "info", "summary": "RO design incomplete (membrane, product flow or stages missing).", "checks": [], "state": ss_}
    checks = ns["run_checks"](d)
    eff = ns["effluent_summary"](d)
    cp = ns["chemical_program"](d)
    hard = next((r for r in ns["effluent_rows"](eff) if r["param"] == "Hardness"), None)
    return {"ok": True, "status": ns["overall"](checks), "summary": "", "checks": checks, "raw": float(d["raw"]), "q": float(d["q"]),
            "rec": float(d["overall_rec"]), "conc": float(eff["flow_conc"]), "passes": int(d["passes"]),
            "membrane": f"{d['m1']['vendor']} {d['m1']['model']}", "fluxes": [float(e["calc"]["flux"]) for e in d["pl"]],
            "n_el": [int(e["calc"]["n_el"]) for e in d["pl"]], "power_kw": float(d["power_kw"]), "spec": float(d["spec_kwh_m3"]),
            "tds": float(d["tds_product"]), "ph": float(d["product_ph"]), "cond": float(ns["comp_cond"](d["product"])),
            "raw_tds": float(d["fa"]["tds"]), "raw_cond": float(d["fa"]["cond"]), "raw_ph": float(d["fa"]["ph"]),
            "hardness": float(hard["prod"]) if hard else None, "sio2": float(d["product"].get("sio2", 0.0)),
            "chem_rows": [r for r in cp["rows"] if r["dose"] > 0], "cost_day": float(cp["cost_day"]), "cost_m3": float(cp["cost_m3"]),
            "perm_comp": d["product"], "state": ss_, "d": d}


def _rp_edi(ns):
    ss_ = ns["ss"]
    feed = ns["feed_analysis"]()
    mod = ns["selected_module"]()
    sysd = ns["system_calc"](feed, mod)
    if not mod or not sysd.get("ok"):
        return {"ok": False, "status": "info", "summary": "EDI design incomplete (no module selected).", "checks": [], "state": ss_}
    prod = ns["product_quality"](feed, mod)
    checks = ns["run_checks"](feed, mod, sysd)
    eff = ns["effluent_water"](feed, mod, sysd, prod)
    sio2 = next((r["prod_ppb"] for r in eff["rows"] if r["species"] == "SiO2"), None)
    return {"ok": True, "status": ns["overall"](checks), "summary": "", "checks": checks, "q_feed": float(sysd["q_feed"]),
            "q_prod": float(sysd["q_prod"]), "q_reject": float(sysd["q_reject"]), "rec": float(sysd["rec"]), "n": int(sysd["n"]),
            "q_mod": float(sysd["q_mod"]), "module": f"{mod['vendor']} {mod['module']}", "ac_kw": float(sysd["ac_kw"]) * int(sysd["n"]),
            "kwh_day": float(sysd["ac_total_kwh_day"]), "volt": float(sysd["volt"]), "amps": float(sysd["i_used"]),
            "res": float(prod["resistivity"]), "cond": float(prod["cond"]), "ions_ppb": float(eff["prod_ions_ppb"]),
            "sio2_ppb": float(sio2) if sio2 is not None else None, "feed_cond": float(feed["cond25"]), "feed_fce": float(feed["fce"]),
            "state": ss_}


def _rp_collect():
    """Run UF -> RO -> EDI headless and gather results + report flowables."""
    notes, res, stories = [], {}, {}
    ctx = {}
    plan = (("uf", _rp_uf), ("ro", _rp_ro), ("edi", _rp_edi))
    for app, fn in plan:
        state = _app_data(app)[0]
        origin = _app_data(app)[1]
        if not state:
            res[app] = {"ok": False, "status": "info", "summary": f"No {APPS[app]['code']} project data found.", "checks": [], "origin": origin}
            stories[app] = []
            notes.append(f"{APPS[app]['code']}: no inputs found - open the app and enter the design first.")
            continue
        try:
            ns, h = _hl_run(app, state, ctx, notes)
            r = fn(ns)
            r["origin"] = origin
            res[app] = r
            try:
                stories[app] = _hl_story(ns)
            except Exception as e:
                stories[app] = []
                notes.append(f"{APPS[app]['code']}: the app's own report tables could not be captured ({type(e).__name__}: {e})")
            ctx[f"{app}_state"] = h
            if app == "ro":
                ctx["ro_perm"] = _ro_perm_from(ns)
        except Exception as e:
            res[app] = {"ok": False, "status": "info", "summary": f"{type(e).__name__}: {e}", "checks": [], "origin": origin}
            stories[app] = []
            notes.append(f"{APPS[app]['code']}: could not be evaluated ({type(e).__name__}: {e})")
    return {"res": res, "stories": stories, "notes": notes}


# ---------------- PDF composition ----------------
_PDF_MAP = {"³": "3", "²": "2", "µ": "u", "≤": "<=", "≥": ">=", "×": "x", "–": "-", "—": "-", "·": "-", "°": " deg ", "₂": "2", "₃": "3",
            "₄": "4", "→": "->", "⁻": "-", "÷": "/", "≈": "~", "Ω": "ohm", "⁺": "+", "’": "'", "‘": "'", "“": '"', "”": '"', "…": "...",
            "✅": "", "⚠️": "", "⚠": "", "❌": "", "ℹ️": "", "ℹ": "", "•": "-"}


def _pdf_txt(s):
    s = str(s)
    for a, b in _PDF_MAP.items():
        s = s.replace(a, b)
    return re.sub(r"[^\x20-\x7E]", "", s)


_VERDICT = {"ok": ("PASS", "#1B8F5A"), "warn": ("PASS WITH WARNINGS", "#C77700"), "bad": ("REVIEW REQUIRED", "#C62828"),
            "info": ("INCOMPLETE DATA", "#6B7B8C")}


def _rp_overall(res):
    lv = [r.get("status", "info") for r in res.values()]
    for k in ("bad", "info", "warn"):
        if k in lv:
            return k
    return "ok"


def _rp_flow(v, d=1):
    try:
        return f"{float(v):,.{d}f}" if v not in (None, "") and float(v) != 0 else "-"
    except (TypeError, ValueError):
        return "-"


def _rp_handoff(res):
    uf, ro, edi = res["uf"], res["ro"], res["edi"]
    out = []
    if uf.get("ok") and ro.get("ok"):
        net, need = uf["net"], ro["raw"]
        if need > 0:
            diff = (net / need - 1) * 100
            if net + 1e-9 >= need * 0.995:
                out.append(("ok", "UF -> RO", f"UF net filtrate {net:,.1f} m3/h covers the RO raw-feed demand of {need:,.1f} m3/h "
                                              f"({diff:+.1f} %)."))
            else:
                out.append(("warn", "UF -> RO", f"UF net filtrate {net:,.1f} m3/h is {abs(diff):.1f} % below the RO raw-feed demand "
                                                f"of {need:,.1f} m3/h."))
    else:
        out.append(("info", "UF -> RO", "UF or RO design incomplete - hand-off not checked."))
    if ro.get("ok") and edi.get("ok"):
        prod, need = ro["q"], edi["q_feed"]
        if need > 0:
            diff = (prod / need - 1) * 100
            if prod + 1e-9 >= need * 0.995:
                out.append(("ok", "RO -> EDI", f"RO product {prod:,.1f} m3/h covers the EDI feed demand of {need:,.1f} m3/h ({diff:+.1f} %)."))
            else:
                out.append(("warn", "RO -> EDI", f"RO product {prod:,.1f} m3/h is {abs(diff):.1f} % below the EDI feed demand "
                                                 f"of {need:,.1f} m3/h."))
    else:
        out.append(("info", "RO -> EDI", "RO or EDI design incomplete - hand-off not checked."))
    return out


def _rp_compose(S, data):
    """Build the PDF. S = settings dict, data = result of _rp_collect().  Returns (bytes, page count)."""
    from xml.sax.saxutils import escape as xesc
    from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, NextPageTemplate, PageBreak,
                                    PageTemplate, Paragraph, Spacer, Table, TableStyle)
    from reportlab.platypus.tableofcontents import TableOfContents

    res, stories, notes = data["res"], data["stories"], data["notes"]
    uf, ro, edi = res["uf"], res["ro"], res["edi"]
    now = datetime.now()
    H = colors.HexColor
    NAVY, STEEL, STEEL2, LIGHT, GRID, TEXT, MUTED = H("#1F3347"), H("#46627F"), H("#6C88A5"), H("#EDF1F5"), H("#B7C4D2"), H("#14202B"), H("#4D6682")
    SC = {a: H(cfg["color"]) for a, cfg in APPS.items()}
    W = 174 * mm
    T = _pdf_txt

    base = getSampleStyleSheet()["Normal"]
    st_ = {
        "body": ParagraphStyle("RBody", parent=base, fontName="Helvetica", fontSize=9.2, leading=13.2, textColor=TEXT, spaceAfter=4),
        "small": ParagraphStyle("RSmall", parent=base, fontName="Helvetica", fontSize=7.8, leading=10.2, textColor=MUTED),
        "cell": ParagraphStyle("RCell", parent=base, fontName="Helvetica", fontSize=8.3, leading=10.3, textColor=TEXT),
        "cellb": ParagraphStyle("RCellB", parent=base, fontName="Helvetica-Bold", fontSize=8.3, leading=10.3, textColor=TEXT),
        "sec": ParagraphStyle("RSec", parent=base, fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=NAVY, spaceBefore=4, spaceAfter=7,
                              keepWithNext=1),
        "secx": ParagraphStyle("RSecx", parent=base, fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=NAVY, spaceBefore=4, spaceAfter=7,
                               keepWithNext=1),
        "h2": ParagraphStyle("RH2x", parent=base, fontName="Helvetica-Bold", fontSize=11.6, leading=14.5, textColor=STEEL, spaceBefore=10, spaceAfter=4,
                             keepWithNext=1),
        "h2t": ParagraphStyle("RH2", parent=base, fontName="Helvetica-Bold", fontSize=11.6, leading=14.5, textColor=STEEL, spaceBefore=10, spaceAfter=4,
                              keepWithNext=1),
        "hdr": ParagraphStyle("RHdr", parent=base, fontName="Helvetica-Bold", fontSize=8.1, leading=9.6, textColor=colors.white),
        "hdrr": ParagraphStyle("RHdrR", parent=base, fontName="Helvetica-Bold", fontSize=8.1, leading=9.6, textColor=colors.white, alignment=2),
        "celr": ParagraphStyle("RCelR", parent=base, fontName="Helvetica", fontSize=8.3, leading=10.3, textColor=TEXT, alignment=2),
        "title": ParagraphStyle("RCoverT", parent=base, fontName="Helvetica-Bold", fontSize=9, leading=11, textColor=MUTED),
        "lbl": ParagraphStyle("RLbl", parent=base, fontName="Helvetica-Bold", fontSize=7.4, leading=9, textColor=MUTED),
        "kpi": ParagraphStyle("RKpi", parent=base, fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=NAVY),
        "wht": ParagraphStyle("RWht", parent=base, fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=colors.white),
    }

    def P(text, style="body"):
        return Paragraph(xesc(T(text)), st_[style])

    def tbl(rows, header=None, widths=None, wrap=(), font=8.3, zebra=True, align_right=(), head_color=None, bold_first=False):
        data_ = []
        if header:
            data_.append([Paragraph(xesc(T(c)), st_["hdrr" if j in align_right else "hdr"]) for j, c in enumerate(header)])
        for r in rows:
            row_ = []
            for j, c in enumerate(r):
                if hasattr(c, "wrap"):
                    row_.append(c)
                elif j in wrap and isinstance(c, str):
                    row_.append(P(c, "cellb" if (j == 0 and bold_first) else "cell"))
                else:
                    row_.append(T(c))
            data_.append(row_)
        t = Table(data_, colWidths=widths, repeatRows=1 if header else 0)
        style = [("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), font), ("TEXTCOLOR", (0, 0), (-1, -1), TEXT),
                 ("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
                 ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5)]
        start = 0
        if header:
            start = 1
            style += [("BACKGROUND", (0, 0), (-1, 0), head_color or STEEL), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                      ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
        if zebra:
            style += [("BACKGROUND", (0, i), (-1, i), LIGHT) for i in range(start, len(data_)) if (i - start) % 2 == 1]
        if bold_first:
            style.append(("FONTNAME", (0, start), (0, -1), "Helvetica-Bold"))
        for j in align_right:
            style.append(("ALIGN", (j, 0), (j, -1), "RIGHT"))
        t.setStyle(TableStyle(style))
        return t

    class _TocMark(Flowable):
        """Zero-size flowable that puts a part banner into the contents."""
        def __init__(self, text, level):
            super().__init__()
            self.text, self.level = text, level

        def wrap(self, aw, ah):
            return (0, 0)

        def draw(self):
            pass

    class _Doc(BaseDocTemplate):
        _n = 0

        def afterFlowable(self, fl):
            lvl = text = None
            if isinstance(fl, _TocMark):
                lvl, text = fl.level, fl.text
            elif isinstance(fl, Paragraph) and fl.style.name in ("RSec", "RH2"):
                lvl, text = (0 if fl.style.name == "RSec" else 1), fl.getPlainText()
            if text is None:
                return
            self._n += 1
            key = f"toc{self._n}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text, key, lvl, 0)
            self.notify("TOCEntry", (lvl, text, self.page))

    def sec(num, title):
        return Paragraph(f"{num}&nbsp;&nbsp;{xesc(T(title))}", st_["sec"])

    def h2(text):
        return Paragraph(xesc(T(text)), st_["h2"])

    def rule(color=STEEL, thick=1.2, space=4):
        t = Table([[""]], colWidths=[W], rowHeights=[thick])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), color), ("LINEBELOW", (0, 0), (-1, -1), 0, color)]))
        return t

    def chip_cell(level):
        label, col = _VERDICT[level]
        return label, H(col)

    # ------------- train drawing -------------
    def train(width):
        h = 118
        d = Drawing(width, h)
        sx = width / 493.0
        d.add(Rect(0, 0, width, h, rx=7, ry=7, fillColor=H("#F4F7FA"), strokeColor=GRID, strokeWidth=0.8))

        def box(x, w, color, title, l1, l2, l3=""):
            x, w = x * sx, w * sx
            d.add(Rect(x + 1.5, 16.5, w, 84, rx=6, ry=6, fillColor=H("#C9D3DD"), strokeColor=None))
            d.add(Rect(x, 18, w, 84, rx=6, ry=6, fillColor=colors.white, strokeColor=color, strokeWidth=1.6))
            d.add(Rect(x, 82, w, 20, rx=6, ry=6, fillColor=color, strokeColor=color, strokeWidth=1.6))
            d.add(Rect(x, 82, w, 8, fillColor=color, strokeColor=color, strokeWidth=0))
            d.add(String(x + w / 2, 89, title, fontName="Helvetica-Bold", fontSize=10, fillColor=colors.white, textAnchor="middle"))
            for i, (txt, bold) in enumerate(((l1, True), (l2, False), (l3, False))):
                if txt:
                    d.add(String(x + w / 2, 68 - i * 14, T(txt)[:26], fontName="Helvetica-Bold" if bold else "Helvetica",
                                 fontSize=7.8 if bold else 7.3, fillColor=TEXT if bold else MUTED, textAnchor="middle"))

        def arrow(x1, x2, label):
            x1, x2 = x1 * sx, x2 * sx
            y = 60
            d.add(Line(x1, y, x2 - 7, y, strokeColor=STEEL, strokeWidth=2.2))
            d.add(Polygon([x2, y, x2 - 8, y + 4.5, x2 - 8, y - 4.5], fillColor=STEEL, strokeColor=STEEL))
            d.add(String((x1 + x2) / 2, y + 7, label, fontName="Helvetica-Bold", fontSize=7.2, fillColor=NAVY, textAnchor="middle"))

        fl = lambda v: (f"{v:,.1f} m3/h" if v else "- m3/h")
        feed_q = uf.get("feed_flow", 0.0) if uf.get("ok") else 0.0
        box(2, 62, H("#5B7592"), "FEED", fl(feed_q), "raw water")
        arrow(64, 104, "")
        box(104, 92, SC["uf"], "UF", uf.get("module", "-") or "-", f"net {fl(uf.get('net', 0.0))}", f"{uf.get('total_modules', 0)} modules" if uf.get("ok") else "")
        arrow(196, 240, fl(uf.get("net", 0.0)) if uf.get("ok") else "")
        box(240, 92, SC["ro"], "RO", ro.get("membrane", "-") or "-", f"product {fl(ro.get('q', 0.0))}",
            f"{ro.get('passes', 0)} pass" + ("es" if ro.get("passes", 1) != 1 else "") if ro.get("ok") else "")
        arrow(332, 376, fl(ro.get("q", 0.0)) if ro.get("ok") else "")
        box(376, 80, SC["edi"], "EDI", (edi.get("module", "-") or "-").split(" ", 1)[-1], f"{fl(edi.get('q_prod', 0.0))}",
            f"{edi.get('n', 0)} modules" if edi.get("ok") else "")
        arrow(456, 474, "")
        d.add(Polygon([x_ * sx for x_ in (483, 483, 475.5, 475.5, 483)] and [483 * sx, 82, 476 * sx, 66, 478 * sx, 52, 483 * sx, 46, 488 * sx, 52, 490 * sx, 66],
                      fillColor=H("#D7ECF8"), strokeColor=H("#2F6DB5"), strokeWidth=1.3))
        d.add(String(476 * sx, 32, "ultrapure", fontName="Helvetica-Bold", fontSize=6.3, fillColor=MUTED, textAnchor="middle"))
        d.add(String(width - 2, 6, "Flows in m3/h", fontName="Helvetica-Oblique", fontSize=6.6, fillColor=MUTED, textAnchor="end"))
        return d

    # ------------- cover & page furniture -------------
    verdict = _rp_overall(res)
    vlabel, vcol = chip_cell(verdict)
    title_txt = T(S["title"])

    def cover_cb(c, doc):
        c.saveState()
        pw, ph = A4
        band = 112 * mm
        c1, c2, c3 = H("#1F3347"), H("#46627F"), H("#7B95B0")
        steps = 90
        for i in range(steps):
            f = i / (steps - 1)
            a, b, t0 = (c1, c2, f / 0.55) if f < 0.55 else (c2, c3, (f - 0.55) / 0.45)
            col = colors.Color(a.red + (b.red - a.red) * t0, a.green + (b.green - a.green) * t0, a.blue + (b.blue - a.blue) * t0)
            c.setFillColor(col)
            c.rect(0, ph - band + band * (1 - (i + 1) / steps) - 0.3, pw, band / steps + 0.8, stroke=0, fill=1)
        # logo (water drop)
        lx, ly = 22 * mm, ph - 40 * mm
        p = c.beginPath()
        p.moveTo(lx + 9 * mm, ly + 15 * mm)
        p.curveTo(lx + 9 * mm, ly + 15 * mm, lx + 1 * mm, ly + 5 * mm, lx + 1 * mm, ly - 1 * mm)
        p.curveTo(lx + 1 * mm, ly - 6 * mm, lx + 4.5 * mm, ly - 9 * mm, lx + 9 * mm, ly - 9 * mm)
        p.curveTo(lx + 13.5 * mm, ly - 9 * mm, lx + 17 * mm, ly - 6 * mm, lx + 17 * mm, ly - 1 * mm)
        p.curveTo(lx + 17 * mm, ly + 5 * mm, lx + 9 * mm, ly + 15 * mm, lx + 9 * mm, ly + 15 * mm)
        c.setFillColor(H("#EAF4FC"))
        c.setStrokeColor(colors.white)
        c.setLineWidth(1.4)
        c.drawPath(p, stroke=1, fill=1)
        c.setStrokeColor(H("#6FA7D6"))
        c.setLineWidth(1.6)
        for k in (0, 4):
            q = c.beginPath()
            q.moveTo(lx + 3.5 * mm, ly - 1 * mm - k * mm)
            q.curveTo(lx + 6 * mm, ly + 1 * mm - k * mm, lx + 8 * mm, ly - 3 * mm - k * mm, lx + 10.5 * mm, ly - 1 * mm - k * mm)
            q.curveTo(lx + 12 * mm, ly + 0 * mm - k * mm, lx + 13.5 * mm, ly - 2 * mm - k * mm, lx + 14.5 * mm, ly - 1 * mm - k * mm)
            c.drawPath(q, stroke=1, fill=0)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(44 * mm, ph - 33 * mm, "HSKH UF-RO-EDI")
        c.setFont("Helvetica", 8.5)
        c.setFillColor(H("#D6E2EE"))
        c.drawString(44 * mm, ph - 38.5 * mm, "Integrated water-treatment design suite")
        # title
        c.setFillColor(colors.white)
        words, lines_, cur_ = title_txt.upper().split(), [], ""
        for w_ in words:
            if len(cur_) + len(w_) + 1 > 26 and cur_:
                lines_.append(cur_)
                cur_ = w_
            else:
                cur_ = (cur_ + " " + w_).strip()
        lines_.append(cur_)
        lines_ = lines_[:3] if len(lines_) > 3 else lines_
        c.setFont("Helvetica-Bold", 29 if len(lines_) <= 2 else 24)
        for i_, ln_ in enumerate(lines_):
            c.drawString(22 * mm, ph - 70 * mm - i_ * (12 * mm if len(lines_) <= 2 else 10 * mm), ln_)
        c.setFont("Helvetica", 12.5)
        c.setFillColor(H("#DCE8F3"))
        c.drawString(22 * mm, ph - 93 * mm, "Ultrafiltration   |   Reverse Osmosis   |   Electrodeionization")
        # stage chips
        x = 22 * mm
        for app in ("uf", "ro", "edi"):
            c.setFillColor(SC[app])
            c.roundRect(x, ph - 105 * mm, 22 * mm, 6 * mm, 3 * mm, stroke=0, fill=1)
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 8.5)
            c.drawCentredString(x + 11 * mm, ph - 103 * mm, APPS[app]["code"])
            x += 25 * mm
        c.setStrokeColor(STEEL)
        c.setLineWidth(2.2)
        c.line(0, ph - band, pw, ph - band)
        # footer
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 7.4)
        c.drawString(18 * mm, 14 * mm, "This report is an engineering estimate generated by the HSKH UF-RO-EDI design suite. Confirm the final design with the")
        c.drawString(18 * mm, 10.5 * mm, "membrane / module manufacturers' projection software and a responsible engineer before procurement or construction.")
        c.restoreState()

    def body_cb(c, doc):
        c.saveState()
        pw, ph = A4
        c.setStrokeColor(STEEL)
        c.setLineWidth(1)
        c.line(18 * mm, ph - 15 * mm, pw - 18 * mm, ph - 15 * mm)
        c.setFont("Helvetica-Bold", 8.4)
        c.setFillColor(NAVY)
        c.drawString(18 * mm, ph - 12 * mm, "HSKH UF-RO-EDI  |  " + title_txt[:60])
        c.setFont("Helvetica", 8)
        c.setFillColor(MUTED)
        c.drawRightString(pw - 18 * mm, ph - 12 * mm, T(S["project"])[:55])
        c.setLineWidth(0.5)
        c.setStrokeColor(GRID)
        c.line(18 * mm, 15 * mm, pw - 18 * mm, 15 * mm)
        c.restoreState()

    footer_left = T(f"Doc. {S['docno']}  |  Rev. {S['revision']}  |  Generated {now.strftime('%d %b %Y %H:%M')}")

    class _Canvas(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            n = len(self._pages)
            for s_ in self._pages:
                self.__dict__.update(s_)
                if self._pageNumber > 1:
                    self.setFont("Helvetica", 7.8)
                    self.setFillColor(MUTED)
                    self.drawString(18 * mm, 10.5 * mm, footer_left)
                    self.drawRightString(A4[0] - 18 * mm, 10.5 * mm, f"Page {self._pageNumber} of {n}")
                super().showPage()
            super().save()

    # ------------- story -------------
    story = []

    # ---- cover content
    cover_rows = [["Project", S["project"]], ["Client", S["client"] or "-"], ["Location", S["location"] or "-"],
                  ["Document number", S["docno"]], ["Revision", S["revision"]], ["Issue date", S["date"]],
                  ["Prepared by", S["engineer"] or "-"], ["Checked by", S["checked"] or "-"], ["Approved by", S["approved"] or "-"]]
    ct = Table([[P(a, "lbl"), P(b, "cellb")] for a, b in cover_rows], colWidths=[W * 0.28, W * 0.72])
    ct.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("TOPPADDING", (0, 0), (-1, -1), 4.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.2),
                            ("LINEABOVE", (0, 0), (-1, 0), 1.4, STEEL)]))
    story += [Spacer(1, 7 * mm), P("PROJECT INFORMATION", "title"), Spacer(1, 2), ct, Spacer(1, 8 * mm), train(W), Spacer(1, 6 * mm)]
    vt = Table([[Paragraph(f'<font color="white"><b>OVERALL DESIGN STATUS:&nbsp;&nbsp;{vlabel}</b></font>', ParagraphStyle(
        "RV", parent=base, fontName="Helvetica-Bold", fontSize=11.5, leading=15, alignment=1))]], colWidths=[W], rowHeights=[11 * mm])
    vt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), vcol), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ROUNDEDCORNERS", [5, 5, 5, 5])]))
    story += [vt, NextPageTemplate("body"), PageBreak()]

    # ---- document control + contents
    story.append(Paragraph("Document control", st_["secx"]))
    story.append(tbl([["Title", S["title"]], ["Project", S["project"]], ["Document number / revision", f"{S['docno']}  /  {S['revision']}"],
                      ["Issue date", S["date"]], ["Generated", now.strftime("%d %b %Y %H:%M")],
                      ["Client / location", f"{S['client'] or '-'}  /  {S['location'] or '-'}"],
                      ["Sources of data", "  |  ".join(f"{APPS[a]['code']}: {res[a].get('origin', '-')}" for a in APPS)]],
                     None, [W * 0.30, W * 0.70], wrap=(1,), bold_first=True))
    story.append(Spacer(1, 6))
    story.append(P("Revision history", "h2"))
    story.append(tbl([[S["revision"], S["date"], "Issued for review", S["engineer"] or "-", S["checked"] or "-", S["approved"] or "-"]],
                     ["Rev.", "Date", "Description", "Prepared", "Checked", "Approved"], [W * 0.08, W * 0.16, W * 0.30, W * 0.16, W * 0.15, W * 0.15], wrap=(2,)))
    story.append(h2("Scope and structure of this report"))
    story.append(P("This report combines the design of the three treatment stages in one document: section 1 summarises the key results and the findings "
                   "that need attention; sections 2 to 4 describe the treatment train, the water quality along it and the energy and chemical demand; "
                   "sections 5 to 7 contain the detailed design reports of the UF, RO and EDI stages; section 8 lists the basis and limitations and "
                   "section 9 is the approval page."))
    story.append(h2("Meaning of the design status"))
    leg = Table([[Paragraph(f'<font color="white"><b>{_VERDICT[k][0]}</b></font>', ParagraphStyle("RLg", parent=base, fontName="Helvetica-Bold", fontSize=7.6, alignment=1)),
                  P(txt, "cell")] for k, txt in (("ok", "All design checks of the stage passed."),
                                                 ("warn", "The design is acceptable but one or more cautions should be reviewed."),
                                                 ("bad", "At least one check failed (red): the design should not be used as it stands."),
                                                 ("info", "The inputs of the stage are incomplete, so it could not be fully checked."))],
               colWidths=[W * 0.24, W * 0.76])
    leg.setStyle(TableStyle([("BACKGROUND", (0, i), (0, i), H(_VERDICT[k][1])) for i, k in enumerate(("ok", "warn", "bad", "info"))]
                            + [("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    story += [leg, PageBreak()]
    story.append(Paragraph("Contents", st_["secx"]))
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle("TOC0", parent=base, fontName="Helvetica-Bold", fontSize=10.2, leading=14, spaceBefore=7, textColor=NAVY),
                       ParagraphStyle("TOC1", parent=base, fontName="Helvetica", fontSize=8.6, leading=12.4, leftIndent=16, textColor=TEXT)]
    toc.dotsMinLevel = 0
    toc.tableStyle = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                      ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]
    story += [toc, PageBreak()]

    # ---- 1 executive summary
    story.append(sec("1", "Executive summary"))
    n_ok = [a for a in APPS if res[a].get("ok")]
    intro = ("This report presents the integrated design of a three-stage water-treatment train: ultrafiltration (UF) as pre-treatment, "
             "reverse osmosis (RO) for desalination and electrodeionization (EDI) for polishing to ultrapure water. "
             "The sections below summarise the key results, the mass balance and water quality along the train, the energy and chemical demand, "
             "and the detailed design reports of each stage.")
    story.append(P(intro))

    def lvl_txt(a):
        r = res[a]
        return _VERDICT[r.get("status", "info")][0]

    # KPI strip
    feed_q = uf.get("feed_flow", 0.0) if uf.get("ok") else 0.0
    prod_q = edi.get("q_prod", 0.0) if edi.get("ok") else 0.0
    rec_all = (prod_q / feed_q * 100) if feed_q > 0 and prod_q > 0 else None
    res_u = edi.get("res") if edi.get("ok") else None
    kp = [("RAW WATER TO UF", f"{_rp_flow(feed_q)} m3/h"), ("FINAL EDI PRODUCT", f"{_rp_flow(prod_q)} m3/h"),
          ("OVERALL RECOVERY (indicative)", f"{rec_all:.1f} %" if rec_all else "-"),
          ("PRODUCT RESISTIVITY", f"{res_u:.1f} Mohm.cm" if res_u else "-")]
    kt = Table([[P(a, "lbl") for a, b in kp], [Paragraph(xesc(T(b)), st_["kpi"]) for a, b in kp]], colWidths=[W / 4] * 4)
    kt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, GRID), ("INNERGRID", (0, 0), (-1, -1), 0.4, GRID), ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
                            ("LINEABOVE", (0, 0), (-1, 0), 2.2, STEEL), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                            ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    story += [Spacer(1, 3), kt, Spacer(1, 8)]

    def equip(a):
        r = res[a]
        if not r.get("ok"):
            return "-"
        if a == "uf":
            return f"{r['vendor'].split(' (')[0]} {r['module']}  x {r['total_modules']} ({r['online_modules']} online)"
        if a == "ro":
            return f"{r['membrane']}  -  {r['passes']} pass{'es' if r['passes'] != 1 else ''}  ({', '.join(str(n) for n in r['n_el'])} elements)"
        return f"{r['module']}  x {r['n']}"

    def power(a):
        r = res[a]
        if not r.get("ok"):
            return "-"
        if a == "uf":
            return f"{r['feed_kw']:,.1f}  (feed pump, max flow)"
        if a == "ro":
            return f"{r['power_kw']:,.1f}  (high-pressure pumps)"
        return f"{r['ac_kw']:,.2f}  (AC, all modules)"

    krows = [
        ["Equipment", equip("uf"), equip("ro"), equip("edi")],
        ["Influent flow (m3/h)", _rp_flow(uf.get("feed_flow")), _rp_flow(ro.get("raw")), _rp_flow(edi.get("q_feed"))],
        ["Effluent / product flow (m3/h)", _rp_flow(uf.get("net")), _rp_flow(ro.get("q")), _rp_flow(edi.get("q_prod"))],
        ["Waste / reject flow (m3/h)", _rp_flow(uf.get("waste")), _rp_flow(ro.get("conc")), _rp_flow(edi.get("q_reject"))],
        ["Recovery (%)", _rp_flow(uf.get("rec")), _rp_flow(ro.get("rec")), _rp_flow(edi.get("rec"))],
        ["Flux / loading", f"{uf['flux']:.1f} gfd (design {uf['design_flux']:.1f})" if uf.get("ok") else "-",
         " / ".join(f"{x:.1f}" for x in ro["fluxes"]) + " gfd (per pass)" if ro.get("ok") else "-",
         f"{edi['q_mod']:.2f} m3/h per module" if edi.get("ok") else "-"],
        ["Power (kW)", power("uf"), power("ro"), power("edi")],
        ["Design status"] + [Paragraph(f'<font color="{_VERDICT[res[a].get("status", "info")][1]}"><b>{_VERDICT[res[a].get("status", "info")][0]}</b></font>',
                                       st_["cell"]) for a in ("uf", "ro", "edi")]]
    kt2 = tbl(krows, ["Key figures", "UF", "RO", "EDI"], [W * 0.22, W * 0.26, W * 0.26, W * 0.26], wrap=(0, 1, 2, 3), bold_first=True)
    last = len(krows)
    kt2.setStyle(TableStyle([("BACKGROUND", (1, 0), (1, 0), SC["uf"]), ("BACKGROUND", (2, 0), (2, 0), SC["ro"]), ("BACKGROUND", (3, 0), (3, 0), SC["edi"]),
                             ("LINEABOVE", (0, last), (-1, last), 1.0, STEEL)]))
    story.append(kt2)

    # findings
    find = []
    order = {"bad": 0, "warn": 1}
    for a in APPS:
        r = res[a]
        if not r.get("ok"):
            find.append((APPS[a]["code"], "info", r.get("summary") or "Design incomplete."))
            continue
        for c in sorted((c for c in r.get("checks", []) if c["level"] in order), key=lambda c: order[c["level"]])[:6]:
            find.append((APPS[a]["code"], c["level"], c["text"]))
    for lv, who, txt in _rp_handoff(res):
        if lv != "ok":
            find.append((who, lv, txt))
    story.append(h2("Findings requiring attention"))
    if find:
        lab = {"bad": "FAIL", "warn": "WARNING", "info": "INFO"}
        ft = tbl([[a, lab[b], c] for a, b, c in find], ["Stage", "Level", "Finding"], [W * 0.10, W * 0.12, W * 0.78], wrap=(2,))
        ft.setStyle(TableStyle([("TEXTCOLOR", (1, i + 1), (1, i + 1), H({"bad": "#C62828", "warn": "#C77700", "info": "#6B7B8C"}[b]))
                                for i, (a, b, c) in enumerate(find)] + [("FONTNAME", (1, 1), (1, -1), "Helvetica-Bold")]))
        story.append(ft)
    else:
        story.append(P("No cautions were raised by the design checks of the three stages and the hand-offs between them."))
    if S["remarks"]:
        story += [h2("Remarks"), P(S["remarks"])]
    if notes:
        story += [Spacer(1, 4), P("Data notes: " + "  ".join(notes), "small")]

    # ---- 2 process overview and mass balance
    story += [PageBreak(), sec("2", "Process overview and mass balance"), train(W), Spacer(1, 6)]
    story.append(h2("Mass balance (as designed)"))
    mb = [["Raw water to UF", _rp_flow(uf.get("feed_flow")), "UF influent"],
          ["UF waste (strainer + backwash + forward flush + CEB)", _rp_flow(uf.get("waste")), "to drain / waste treatment"],
          ["UF net filtrate", _rp_flow(uf.get("net")), "= RO influent"],
          ["RO raw feed demand", _rp_flow(ro.get("raw")), "required by the RO design"],
          ["RO concentrate (reject)", _rp_flow(ro.get("conc")), "to drain / concentrate handling"],
          ["RO permeate (product)", _rp_flow(ro.get("q")), "= EDI influent"],
          ["EDI feed demand", _rp_flow(edi.get("q_feed")), "required by the EDI design"],
          ["EDI reject", _rp_flow(edi.get("q_reject")), "to drain or recycle to RO feed"],
          ["EDI product (ultrapure water)", _rp_flow(edi.get("q_prod")), "final product"]]
    story.append(tbl(mb, ["Stream", "Flow (m3/h)", "Remark"], [W * 0.52, W * 0.16, W * 0.32], wrap=(0, 2), align_right=(1,)))
    story.append(h2("Hand-off between the stages"))
    ho = _rp_handoff(res)
    hot = tbl([[b, {"ok": "OK", "warn": "WARNING", "info": "INFO"}[a], c] for a, b, c in ho], ["Hand-off", "Result", "Check"],
              [W * 0.14, W * 0.12, W * 0.74], wrap=(2,))
    hot.setStyle(TableStyle([("TEXTCOLOR", (1, i + 1), (1, i + 1), H({"ok": "#1B8F5A", "warn": "#C77700", "info": "#6B7B8C"}[a])) for i, (a, b, c) in enumerate(ho)]
                            + [("FONTNAME", (1, 1), (1, -1), "Helvetica-Bold")]))
    story.append(hot)
    story.append(Spacer(1, 4))
    if rec_all:
        story.append(P(f"Overall water recovery of the train (EDI product / raw water to UF) is {rec_all:.1f} % (indicative; the concentrate and "
                       f"reject streams may be partly recycled).", "small"))

    # ---- 3 water quality along the train
    story += [PageBreak(), sec("3", "Water quality along the treatment train")]
    pf, pp = (uf.get("feed", {}) if uf.get("ok") else {}), (uf.get("perm", {}) if uf.get("ok") else {})

    def num(v, d=2):
        try:
            return f"{float(v):,.{d}f}" if v not in (None, "") else "-"
        except (TypeError, ValueError):
            return "-"

    def resist(c):
        try:
            return f"{1.0 / float(c):,.3f}" if float(c) > 0 else "-"
        except (TypeError, ValueError, ZeroDivisionError):
            return "-"

    ufs = uf.get("state", {}) if uf.get("ok") else {}
    edi_sio2 = (edi["sio2_ppb"] / 1000.0) if edi.get("ok") and edi.get("sio2_ppb") is not None else None
    wq = [
        ["TDS", "mg/L", num(pf.get("TDS"), 1), num(pp.get("TDS"), 1), num(ro.get("tds"), 2), num(edi.get("ions_ppb", 0) / 1000.0, 4) if edi.get("ok") else "-"],
        ["Conductivity (25 C)", "uS/cm", num(pf.get("Conductivity"), 1), num(pp.get("Conductivity"), 1), num(ro.get("cond"), 2), num(edi.get("cond"), 3)],
        ["Resistivity", "Mohm.cm", resist(pf.get("Conductivity")), resist(pp.get("Conductivity")), resist(ro.get("cond")), resist(edi.get("cond"))],
        ["pH", "-", num(pf.get("pH"), 2), num(pp.get("pH"), 2), num(ro.get("ph"), 2), "-"],
        ["Turbidity", "NTU", num(pf.get("Turbidity"), 2), num(pp.get("Turbidity"), 3), "-", "-"],
        ["TSS", "mg/L", num(pf.get("TSS"), 2), num(pp.get("TSS"), 3), "-", "-"],
        ["TOC", "mg/L", num(pf.get("TOC"), 2), num(pp.get("TOC"), 2), "-", "-"],
        ["SDI15", "-", num(pf.get("SDI"), 1), num(pp.get("SDI"), 1), "-", "-"],
        ["Total hardness", "mg/L CaCO3", num(pf.get("Hardness"), 1), num(pp.get("Hardness"), 1), num(ro.get("hardness"), 3) if ro.get("ok") else "-", "-"],
        ["Silica (SiO2)", "mg/L", num(pf.get("Silica"), 2), num(pf.get("Silica"), 2), num(ro.get("sio2"), 3) if ro.get("ok") else "-", num(edi_sio2, 4)]]
    story.append(tbl(wq, ["Parameter", "Unit", "Raw water (UF influent)", "UF effluent (RO influent)", "RO effluent (EDI influent)", "EDI product"],
                     [W * 0.19, W * 0.13, W * 0.17, W * 0.17, W * 0.17, W * 0.17], align_right=(2, 3, 4, 5), bold_first=True, font=8))
    story.append(Spacer(1, 3))
    story.append(P("Dissolved ions pass through UF unchanged; turbidity and TSS are reduced by 99 %, TOC by the UF TOC-rejection setting and SDI15 is limited to "
                   "2.0 (UF app assumptions). RO and EDI values are calculated by the respective stage models. '-' = not calculated at this stage.", "small"))

    # ---- 4 energy and chemicals
    story += [Spacer(1, 10), CondPageBreak(95 * mm), sec("4", "Energy and chemical demand (indicative)")]
    en = []
    tot = 0.0
    if uf.get("ok"):
        en.append(["UF feed pump", f"{uf['feed_kw']:,.1f}", f"{uf['feed_kw'] / uf['net']:.3f}" if uf["net"] > 0 else "-", "installed, sized for maximum flow"])
        en.append(["UF backwash pump (one unit)", f"{uf['bw_kw']:,.1f}", "-", "intermittent"])
        en.append(["UF CIP pump (one unit)", f"{uf['cip_kw']:,.1f}", "-", "intermittent"])
        tot += uf["feed_kw"]
    if ro.get("ok"):
        en.append(["RO high-pressure pump(s)", f"{ro['power_kw']:,.1f}", f"{ro['spec']:.3f}", "absorbed, per m3 of RO product"])
        tot += ro["power_kw"]
    if edi.get("ok"):
        en.append(["EDI rectifier (AC)", f"{edi['ac_kw']:,.2f}", f"{edi['kwh_day'] / (edi['q_prod'] * 24):.3f}" if edi["q_prod"] > 0 else "-", "all modules, continuous"])
        tot += edi["ac_kw"]
    if tot > 0 and prod_q > 0:
        en.append(["Total (UF feed pump + RO + EDI)", f"{tot:,.1f}", f"{tot / prod_q:.3f}", "per m3 of final product, indicative"])
    story.append(tbl(en or [["-", "-", "-", "-"]], ["Item", "Power (kW)", "kWh / m3 of stage product", "Basis"],
                     [W * 0.34, W * 0.14, W * 0.20, W * 0.32], wrap=(0, 3), align_right=(1, 2)))
    story.append(h2("Chemicals"))
    ch = []
    if uf.get("ok"):
        amt = uf["amt"]
        for r in uf["ceb_rows"]:
            ch.append(["UF", r["step"], r["chem"], _rp_flow(r["dose"], 0) + " mg/L", amt(r["kg_event"], r["gal_event"]) + " per CEB", amt(r["kg_month"], r["gal_month"]) + " / month"])
        for r in uf["cip_rows"]:
            ch.append(["UF", r["step"], r["chem"], _rp_flow(r["dose"], 0) + " mg/L", amt(r["kg_event"], r["gal_event"]) + " per CIP", amt(r["kg_month"], r["gal_month"]) + " / month"])
    if ro.get("ok"):
        for r in ro["chem_rows"]:
            ch.append(["RO", r["name"], r["point"], f"{r['dose']:.2f} mg/L", f"{r['kg_day']:,.1f} kg/day (100 %)", f"{r['l_day']:,.1f} L/day soln."])
    ch.append(["EDI", "No chemical dosing", "-", "-", "electricity only", "-"])
    story.append(tbl(ch, ["Stage", "Step / chemical", "Chemical / dosing point", "Dose", "Per event / per day", "Consumption"],
                     [W * 0.07, W * 0.20, W * 0.22, W * 0.12, W * 0.20, W * 0.19], wrap=(1, 2, 4, 5), font=7.8))
    if ro.get("ok") and ro.get("cost_day"):
        story.append(P(f"RO chemical cost (unit prices entered on the RO Chemicals page): {ro['cost_day']:,.1f} per day = {ro['cost_m3']:.4f} per m3 of RO product.", "small"))
    story.append(Spacer(1, 3))
    story.append(P("UF amounts are per cleaning event and per month for the whole system (one unit cleaned at a time); doses are 100 % chemical.", "small"))

    # ---- 5/6/7 parts (the apps' own report tables)
    def part_story(num, app, titletxt):
        r = res[app]
        story.append(PageBreak())
        story.append(_TocMark(f"{num}  {titletxt}", 0))
        lab, col = chip_cell(r.get("status", "info"))
        ban = Table([[Paragraph(xesc(T(f"{num}   {titletxt}")), st_["wht"]),
                      Paragraph(f'<font color="white"><b>{lab}</b></font>', ParagraphStyle("RV2", parent=base, fontName="Helvetica-Bold", fontSize=8.6, alignment=2))]],
                    colWidths=[W * 0.72, W * 0.28], rowHeights=[12 * mm])
        ban.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), SC[app]), ("BACKGROUND", (1, 0), (1, 0), col), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                 ("LEFTPADDING", (0, 0), (0, 0), 10), ("RIGHTPADDING", (1, 0), (1, 0), 10)]))
        story.append(ban)
        story.append(Spacer(1, 4))
        if r.get("summary"):
            story.append(P(r["summary"], "small"))
        items = stories.get(app) or []
        if not items:
            story.append(Spacer(1, 6))
            story.append(P(f"No detailed {APPS[app]['code']} report tables are available ({r.get('summary') or 'design incomplete'}). "
                           f"Open the {APPS[app]['label']} app, complete the design and rebuild this report.", "body"))
            return
        items = list(items)
        if len(items) >= 3 and isinstance(items[0], Paragraph) and isinstance(items[1], Paragraph):
            items = items[3:]                                   # the app's own title block
        k = 0
        for it in items:
            if isinstance(it, Paragraph) and it.style.name == "h":
                k += 1
                body_txt = re.sub(r"^\s*\d+\.\s*", "", it.text or "")
                story.append(Paragraph(f"{num}.{k}&nbsp;&nbsp;{body_txt}", st_["h2t"]))
            else:
                story.append(it)

    part_story(5, "uf", "Ultrafiltration (UF) design")
    part_story(6, "ro", "Reverse osmosis (RO) design")
    part_story(7, "edi", "Electrodeionization (EDI) design")

    # ---- 8 assumptions
    story += [PageBreak(), sec("8", "Basis, assumptions and limitations")]
    bullets = [
        "This document is an engineering estimate produced by the HSKH UF-RO-EDI design suite from the inputs saved in the project at the time of generation. "
        "It does not replace the manufacturers' projection software (e.g. WAVE, IMSDesign, LG Q+, Toray DS2, LewaPlus, IP-PRO) or the judgement of a responsible engineer.",
        "Flows and water quality of RO and EDI are linked to the preceding stage when the link options of the suite are on: UF net filtrate = RO influent, RO permeate = EDI influent. "
        "If the links are switched off, the stages use their own inputs and the hand-off checks in section 2 show any mismatch.",
        "UF: dissolved ions pass through unchanged; turbidity and TSS removal 99 %; TOC removal and SDI15 limit as set in the UF app. Pump sizes are for maximum flow. "
        "Module data marked 'generic' must be verified against the vendor datasheet.",
        "RO: membrane permeability and element pressure drop are type-typical unless a membrane is marked calibrated; salt passage grows with membrane age; "
        "chemical doses follow an alkalinity balance. The salt-passage basis used (matched product conductivity, calibrated model or datasheet rejection) is "
        "stated in section 6. Vendor guideline limits are typical 8-inch values.",
        "EDI: product ions follow the module leakage fractions; resistivity is capped at 18.2 Mohm.cm; the reject composition is a mass-balance estimate "
        "and scaling or pH of the reject stream is not modelled.",
        "Energy figures are indicative: UF pumps are installed (maximum-flow) values, RO is absorbed pump power, EDI is rectifier AC power. Auxiliary loads, "
        "instrumentation, heating and booster pumps are not included.",
        "All values are in the units shown (flows in m3/h unless stated). Rounding differences between sections are possible.",
    ]
    for b in bullets:
        story.append(Paragraph("&bull;&nbsp;&nbsp;" + xesc(T(b)), st_["body"]))

    # ---- 9 approval
    story += [Spacer(1, 8), sec("9", "Document approval")]
    sig = Table([[P("", "cell")] * 4] + [[P(a, "cellb"), P(b or "-", "cell"), "", ""] for a, b in
                                         (("Prepared by", S["engineer"]), ("Checked by", S["checked"]), ("Approved by", S["approved"]))],
                colWidths=[W * 0.20, W * 0.30, W * 0.30, W * 0.20], rowHeights=[6 * mm, 14 * mm, 14 * mm, 14 * mm])
    sig._cellvalues[0] = [P("Role", "lbl"), P("Name", "lbl"), P("Signature", "lbl"), P("Date", "lbl")]
    sig.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, GRID), ("BACKGROUND", (0, 0), (-1, 0), LIGHT), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 6)]))
    story.append(KeepTogether([sig]))
    story.append(Spacer(1, 6))
    story.append(P("End of report.", "small"))

    buf = io.BytesIO()
    doc = _Doc(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=22 * mm, bottomMargin=20 * mm,
               title=title_txt, author=T(S["engineer"] or "HSKH UF-RO-EDI"), subject=T(f"{S['project']} - UF / RO / EDI design report"),
               creator="HSKH UF-RO-EDI")
    cover_frame = Frame(18 * mm, 24 * mm, W, A4[1] - 24 * mm - 118 * mm, id="cf", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    body_frame = Frame(18 * mm, 20 * mm, W, A4[1] - 20 * mm - 22 * mm, id="bf", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="cover", frames=[cover_frame], onPage=cover_cb),
                          PageTemplate(id="body", frames=[body_frame], onPage=body_cb)])
    doc.multiBuild(story, canvasmaker=_Canvas)
    return buf.getvalue(), doc.page


# ---------------- report page ----------------
def _rp_settings():
    info = _info()
    return {"title": info.get("rep_title") or "Integrated Water Treatment Design Report", "project": _active_name(),
            "docno": info.get("rep_docno") or info.get("pi_number") or "-", "revision": info.get("pi_revision") or "0",
            "date": info.get("pi_date") or datetime.now().strftime("%d %b %Y"), "client": info.get("pi_client") or "",
            "location": info.get("pi_location") or "", "engineer": info.get("pi_engineer") or "", "checked": info.get("rep_checked") or "",
            "approved": info.get("rep_approved") or "", "remarks": info.get("rep_remarks") or ""}


def _hub_build_report():
    try:
        S = _rp_settings()
        data = _rp_collect()
        pdf, pages = _rp_compose(S, data)
        name = f"{_safe_name(S['project'])}_UF-RO-EDI_Report_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
        path = _proj_dir() / "Reports" / name
        saved = ""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(pdf)
            saved = str(path)
        except OSError:
            saved = ""
        ss["_hub_report"] = {"data": pdf, "name": name, "path": saved, "pages": pages, "kb": len(pdf) / 1024, "error": "", "trace": "",
                             "when": datetime.now().strftime("%d %b %Y %H:%M"), "notes": data["notes"],
                             "status": {a: data["res"][a].get("status", "info") for a in APPS},
                             "overall": _rp_overall(data["res"])}
    except Exception as e:
        import traceback
        ss["_hub_report"] = {"data": b"", "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()}


def _cb_rep(k):
    info = _info()
    info[k] = ss.get(f"ui_rep_{k}", "")
    d = dict(info)
    d["project_name"] = _active_name()
    _write_json(_proj_dir() / "project.json", d)


def render_report():
    md('<div class="hub-hero">' + _logo_svg(54) + '<div><div class="hub-title" style="font-size:32px">COMBINED REPORT</div>'
       '<div class="hub-sub">One professional PDF for Ultrafiltration · Reverse Osmosis · Electrodeionization</div>'
       f'<div class="hub-sub2">Project: {hesc(_active_name())}</div></div></div>')
    info = _info()
    S = _rp_settings()
    with section("Report details"):
        md(_tiles_html([("Project", S["project"]), ("Client", S["client"] or "-"), ("Location", S["location"] or "-"),
                        ("Prepared by", S["engineer"] or "-"), ("Date", S["date"]), ("Revision", S["revision"])]))
        st.caption("Client, location, prepared by, date and revision come from the Projects page (shared by the three apps).")
        c = st.columns(2)
        fields = [("Report title", "rep_title", "Integrated Water Treatment Design Report"), ("Document number", "rep_docno", info.get("pi_number", "")),
                  ("Checked by", "rep_checked", ""), ("Approved by", "rep_approved", "")]
        for i, (lab, k, dflt) in enumerate(fields):
            c[i % 2].text_input(lab, value=str(info.get(k, dflt) or ""), key=f"ui_rep_{k}", on_change=_cb_rep, args=(k,))
        st.text_area("Remarks (printed in the executive summary)", value=str(info.get("rep_remarks", "") or ""), key="ui_rep_rep_remarks",
                     on_change=_cb_rep, args=("rep_remarks",), height=90)

    with section("Data used"):
        tl = []
        for app, cfg in APPS.items():
            d, origin = _app_data(app)
            tl.append((f"{cfg['code']} inputs", origin if d else "none - open the app"))
        md(_tiles_html(tl))
        st.caption("The report uses each app's current inputs (this session) or its last saved project, evaluates UF → RO → EDI with the "
                   "flow / water-quality links of the suite, and places the apps' own report tables in one document.")

    with section("Generate"):
        c = st.columns([1.5, 1.4, 3])
        c[0].button("📑 Build combined report", key="ui_rep_build", on_click=_hub_build_report)
        rep = ss.get("_hub_report")
        if rep:
            if rep.get("error"):
                st.error(f"The report could not be built: {rep['error']}")
                with st.expander("Details"):
                    st.code(rep.get("trace", ""))
            else:
                c[1].download_button("⬇ Download PDF", data=rep["data"], file_name=rep["name"], mime="application/pdf", key="ui_rep_dl")
                lab, _col = _VERDICT[rep["overall"]]
                st.success(f"Report built {rep['when']} - {rep['pages']} pages, {rep['kb']:,.0f} KB - overall status: {lab}."
                           + (f" A copy was saved in {rep['path']}" if rep.get("path") else ""))
                md(_tiles_html([(f"{APPS[a]['code']} status", _VERDICT[rep["status"][a]][0]) for a in APPS]))
                for n_ in rep.get("notes", []):
                    st.caption("ℹ️ " + n_)
        else:
            st.caption("Press the button: building takes a few seconds (UF, RO and EDI are evaluated in the background).")

    md('<div class="hub-foot">HSKH UF-RO-EDI · Combined report</div>')


# =====================================================
# DASHBOARD
# =====================================================
def render_dashboard():
    md(f'<div class="hub-hero">{_logo_svg()}<div><div class="hub-title">HSKH UF-RO-EDI</div>'
       f'<div class="hub-sub">Ultrafiltration &nbsp;·&nbsp; Reverse Osmosis &nbsp;·&nbsp; Electrodeionization</div>'
       f'<div class="hub-sub2">Integrated water-treatment design suite &nbsp;·&nbsp; Project: {hesc(_active_name())}</div></div></div>')
    if ss.get("_hub_theme_note"):
        st.info("A light-theme file (.streamlit/config.toml) was created. Stop and restart Streamlit once so every box and widget uses it.")

    data = {}
    linked_all = _linked_data({a: _app_data(a)[0] for a in APPS})
    cols = st.columns(3, gap="medium")
    for col, (app, cfg) in zip(cols, APPS.items()):
        d, origin = _app_data(app)
        d = linked_all.get(app, d)
        data[app] = d
        where = _source_path(app)
        with col:
            try:
                box = st.container(key=f"hubcard_{app}")
            except TypeError:
                box = st.container()
            with box:
                src_txt = ("embedded in this file" if where == "embedded"
                           else (f"app file: {where.name}" if where else "⚠ app file not found next to this file"))
                md(f'<div class="hub-ch">{_icon_svg(app)}<div><div class="hub-ct">{hesc(cfg["label"])}</div>'
                   f'<div class="hub-cs">{hesc(cfg["title"])}</div></div></div>'
                   f'<div class="hub-cb">{hesc(cfg["blurb"])}</div>'
                   + _tiles_html(_app_tiles(app, d), cfg["color"])
                   + f'<div class="hub-src">Showing: {hesc(origin)} &nbsp;·&nbsp; {hesc(src_txt)}</div>')
                st.button(f"Open {cfg['code']}  →", key=f"ui_hub_open_{app}", on_click=_hub_goto, args=(app,), disabled=where is None)

    with section("Treatment train  UF → RO → EDI"):
        md(_train_svg(data["uf"], data["ro"], data["edi"]))
        _lc = st.columns(2)
        _lc[0].checkbox("🔗 Link flows: UF net filtrate → RO influent, RO permeate → EDI influent", value=_link_on(), key="ui_hub_link_w", on_change=_cb_link)
        _lc[1].checkbox("🔗 Link water quality: UF effluent → RO influent, RO permeate → EDI influent", value=_link_water_on(), key="ui_hub_linkw_w", on_change=_cb_link_water)
        icons = {"ok": "✅", "warn": "⚠️", "info": "ℹ️"}
        md("".join(f'<div class="hub-chk {lv}">{icons[lv]} {hesc(tx)}</div>' for lv, tx in _handoff_checks(data["uf"], data["ro"], data["edi"])))
        st.caption("Flows come from each app's current or last saved project (indicative hand-off check only).")

    with section("Combined report  UF + RO + EDI"):
        c = st.columns([3, 1.3])
        c[0].markdown("One professional PDF with cover page, contents, executive summary, treatment train and mass balance, water quality, "
                      "energy and chemicals, the detailed UF / RO / EDI design reports, limitations and sign-off page.")
        c[1].button("📑 Open combined report →", key="ui_hub_open_report", on_click=_hub_goto, args=("report",))

    with section("Recent projects"):
        choice = st.radio("Show", ["All", "UF", "RO", "EDI"], horizontal=True, key="ui_hub_filter", label_visibility="collapsed")
        rows = [r for r in _recent_projects() if choice == "All" or APPS[r["app"]]["code"] == choice][:10]
        if not rows:
            st.info("No saved projects yet. Open an app and start a project - it is saved automatically in its own folder.")
        else:
            widths = [0.8, 2.6, 1.8, 2.2, 1.3, 1.3, 1]
            h = st.columns(widths)
            for c, text in zip(h, ["App", "Project", "Client", "Module", "Flow", "Edited", ""]):
                c.markdown(f'<span class="hub-lh">{text}</span>', unsafe_allow_html=True)
            for r in rows:
                cfg = APPS[r["app"]]
                c = st.columns(widths)
                c[0].markdown(f'<span class="hub-tag" style="background:{cfg["color"]}">{cfg["code"]}</span>', unsafe_allow_html=True)
                c[1].markdown(f"**{hesc(r['name'])}**", unsafe_allow_html=True)
                c[2].markdown(hesc(r["client"] or "-"))
                c[3].markdown(hesc(r["module"] or "-"))
                try:
                    c[4].markdown(f"{float(r['flow']):,.1f} m³/h" if r["flow"] else "-")
                except (TypeError, ValueError):
                    c[4].markdown("-")
                c[5].markdown(_ago(r["mtime"]))
                c[6].button("Open", key=f"ui_hub_proj_{r['app']}_{r['rel']}", on_click=_hub_open_project, args=(r["app"], r["rel"]))

    with section("Files & single-file bundle"):
        info = []
        for app, cfg in APPS.items():
            where = _source_path(app)
            n_proj = len(list((HERE / cfg["dir"]).glob(f"*/*{cfg['ext']}"))) if (HERE / cfg["dir"]).exists() else 0
            info.append((f"{cfg['code']} app file", "embedded" if where == "embedded" else (where.name if where else "NOT FOUND")))
            info.append((f"{cfg['code']} projects", f"{n_proj} in {cfg['dir']}"))
        for name in HELPER_MODULES:
            info.append((f"{name}.py", "embedded" if EMBEDDED_MODULES.get(name) else ("found" if _module_source(name) else "NOT FOUND")))
        md(_tiles_html(info))
        if EMBEDDED_SOURCES:
            st.success("This file already contains the code of all three apps and their helper modules (it is a bundle).")
        else:
            missing = [cfg["code"] for app, cfg in APPS.items() if _source_path(app) is None]
            missing += [f"{n}.py" for n in HELPER_MODULES if _module_source(n) is None]
            st.caption("Builds ONE self-contained file: this launcher + the code of the UF, RO and EDI apps + water_chemistry.py "
                       "and ultrapro_ui.py. Only the Python packages (streamlit, pandas, reportlab, openpyxl) are still needed.")
            if missing:
                st.warning("Cannot build the bundle: not found next to this file: " + ", ".join(missing) + ".")
            c = st.columns([1.2, 1.2, 3])
            with c[0]:
                st.button("📦 Build UFROEDI_bundle.py", key="ui_hub_bundle", on_click=_hub_make_bundle, disabled=bool(missing))
            b = ss.get("_hub_bundle")
            if b:
                if b["error"]:
                    st.error(f"Bundle failed: {b['error']}")
                else:
                    with c[1]:
                        st.download_button("⬇ Download bundle", data=b["data"], file_name="UFROEDI_bundle.py", mime="text/x-python",
                                           key="ui_hub_bundle_dl")
                    st.success(f"Saved {b['path']} ({b['kb']:,.0f} KB). Start it with: streamlit run UFROEDI_bundle.py")

    md('<div class="hub-foot">HSKH UF-RO-EDI · Integrated water-treatment design suite</div>')


# =====================================================
# NAVIGATION BAR (shown above the dashboard and above every app)
# =====================================================
def render_bar(view):
    try:
        box = st.container(key="hubbar")
    except TypeError:
        box = st.container()
    with box:
        cols = st.columns([1.5, 1.2, 1.1, 0.8, 0.8, 0.8, 1.0])
        with cols[0]:
            st.markdown('<div class="hub-brand">HSKH UF-RO-EDI</div>', unsafe_allow_html=True)
        entries = [("dashboard", "🏠 Dashboard"), ("projects", "📁 Projects")] + [(app, cfg["tab"]) for app, cfg in APPS.items()] + [("report", "📑 Report")]
        for col, (key, label) in zip(cols[1:], entries):
            with col:
                st.button(label, key=f"ui_hubnav_{key}", on_click=_hub_goto, args=(key,),
                          type="primary" if view == key else "secondary")


# =====================================================
# MAIN
# =====================================================
view = ss.get("_hub_view", "dashboard")
if view not in ("dashboard", "projects", "report") + tuple(APPS):
    view = "dashboard"
ss["_hub_view"] = view

st.markdown("<style>" + BAR_CSS + ZOOM_CSS + (DASH_CSS if view in ("dashboard", "projects", "report") else "") + (UNIFY_CSS if view in ("projects", "report") else "") + "</style>", unsafe_allow_html=True)
render_bar(view)
_hub_bootstrap()
if view == "dashboard":
    render_dashboard()
elif view == "projects":
    render_projects()
elif view == "report":
    render_report()
else:
    if view in ("ro", "edi"):
        _render_link_note(view)
    st.markdown("<style>" + UNIFY_CSS + "</style>", unsafe_allow_html=True)    # same look for UF / RO / EDI (before ...)
    try:
        _run_app(view)
    finally:
        st.markdown("<style>" + UNIFY_CSS + "</style>", unsafe_allow_html=True)  # ... and after the app's own CSS