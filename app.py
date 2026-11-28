"""
app.py - बिहार समाचार (Bihar regional news portal, Hindi)

Tabs:  सामाजिक-राजनीतिक | अपराध | मनोरंजन | बाज़ार | संपादक की कलम
- First four tabs read news.json (written by update_news.py via GitHub Actions)
- Editor tab reads a Google Sheet published as CSV (near real-time, date-wise history)
"""

import io
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st

IST = ZoneInfo("Asia/Kolkata")
NEWS_FILE = Path(__file__).parent / "news.json"
EDITOR_TTL_SECONDS = 60      # how often the sheet is re-fetched
POSTS_PER_PAGE = 10          # editor posts shown per "load more"

HINDI_MONTHS = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
                "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]
HINDI_DAYS = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]

SECTIONS = [
    ("politics", "🏛️ सामाजिक-राजनीतिक"),
    ("crime", "🚨 अपराध"),
    ("entertainment", "🎬 मनोरंजन"),
    ("market", "💹 बाज़ार"),
]
EDITOR_TAB = "✍️ संपादक की कलम"

# Accepted column names in the Google Sheet (case-insensitive) -> canonical name
COLUMN_ALIASES = {
    "date": "date", "दिनांक": "date", "तारीख": "date", "तारीख़": "date",
    "title": "title", "शीर्षक": "title", "हेडलाइन": "title",
    "content": "content", "विवरण": "content", "खबर": "content", "ख़बर": "content", "समाचार": "content",
    "author": "author", "लेखक": "author", "संवाददाता": "author",
    "link": "link", "लिंक": "link",
    "status": "status", "स्थिति": "status",
}
HIDDEN_STATUS = {"draft", "hide", "hidden", "no", "unpublished", "ड्राफ्ट", "छिपाएं"}

st.set_page_config(page_title="बिहार समाचार", page_icon="📰", layout="centered")

st.markdown(
    """
    <style>
      .block-container {padding-top: 3.5rem; padding-bottom: 3rem; max-width: 820px;}
      .stTabs [data-baseweb="tab-list"] {gap: 0.25rem; overflow-x: auto; flex-wrap: nowrap;}
      .stTabs [data-baseweb="tab"] {white-space: nowrap; padding: 0.5rem 0.75rem;}
      h1, h2, h3, h4 {line-height: 1.35;}
      @media (max-width: 640px) {
        .block-container {padding-left: 0.8rem; padding-right: 0.8rem;}
        h1 {font-size: 1.6rem !important;}
        h4 {font-size: 1.05rem !important;}
      }
    </style>
    """,
    unsafe_allow_html=True,
)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def get_secret(name: str, default: str = "") -> str:
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return os.environ.get(name, default)


def md_escape(text: str) -> str:
    """Stop stray $ from turning into LaTeX in titles/summaries."""
    return str(text).replace("$", "\\$")


def hindi_date(d: datetime) -> str:
    return f"{d.day} {HINDI_MONTHS[d.month - 1]} {d.year}, {HINDI_DAYS[d.weekday()]}"


def is_http_url(url: str) -> bool:
    return isinstance(url, str) and url.strip().lower().startswith(("http://", "https://"))


# --------------------------------------------------------------------------- #
# Data loaders
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False)
def _load_news_cached(mtime: float) -> dict:
    return json.loads(NEWS_FILE.read_text(encoding="utf-8"))


def load_news() -> dict | None:
    if not NEWS_FILE.exists():
        return None
    try:
        return _load_news_cached(NEWS_FILE.stat().st_mtime)
    except Exception:
        return None


@st.cache_data(ttl=EDITOR_TTL_SECONDS, show_spinner=False)
def load_editor_posts(url: str) -> tuple[pd.DataFrame | None, str]:
    """Returns (dataframe, error_message). Cached for EDITOR_TTL_SECONDS."""
    if not url:
        return None, "no_url"
    try:
        resp = requests.get(url, timeout=12, headers={"Cache-Control": "no-cache"})
        resp.raise_for_status()
        df = pd.read_csv(io.StringIO(resp.content.decode("utf-8-sig")), dtype=str).fillna("")
    except Exception as exc:
        return None, f"fetch_error: {exc}"

    df.columns = [COLUMN_ALIASES.get(str(c).strip().lower(), str(c).strip().lower()) for c in df.columns]
    missing = {"date", "title", "content"} - set(df.columns)
    if missing:
        return None, f"missing_columns: {', '.join(sorted(missing))}"

    for col in ("author", "link", "status"):
        if col not in df.columns:
            df[col] = ""

    df["row_order"] = range(len(df))
    df["date_parsed"] = pd.to_datetime(df["date"].str.strip(), dayfirst=True, errors="coerce")
    df = df[df["date_parsed"].notna() & (df["title"].str.strip() != "")]
    df = df[~df["status"].str.strip().str.lower().isin(HIDDEN_STATUS)]
    # Newest date first; within the same date, later sheet rows first
    df = df.sort_values(["date_parsed", "row_order"], ascending=[False, False]).reset_index(drop=True)
    return df, ""


# --------------------------------------------------------------------------- #
# Renderers
# --------------------------------------------------------------------------- #
def render_news_card(item: dict) -> None:
    with st.container(border=True):
        st.markdown(f"#### {md_escape(item['title'])}")
        if item.get("summary"):
            st.write(md_escape(item["summary"]))
        meta = [f"📰 {item.get('source', '')}"]
        if item.get("ts"):
            dt = datetime.fromtimestamp(item["ts"], IST)
            meta.append(f"🕒 {dt.day} {HINDI_MONTHS[dt.month - 1]}, {dt:%H:%M}")
        st.caption("  •  ".join(meta))
        if is_http_url(item.get("link", "")):
            st.link_button("पूरी खबर पढ़ें ↗", item["link"])


def render_section(news: dict | None, key: str) -> None:
    if not news:
        st.info("समाचार अभी उपलब्ध नहीं हैं। कृपया थोड़ी देर बाद देखें।")
        return
    items = news.get("categories", {}).get(key, [])
    if not items:
        st.info("इस श्रेणी में अभी कोई ताज़ा खबर नहीं है।")
        return
    for item in items:
        render_news_card(item)


def render_editor_tab() -> None:
    url = get_secret("SHEET_CSV_URL")
    st.subheader("✍️ संपादक की कलम")
    st.caption("हमारी टीम द्वारा लिखी गई विशेष खबरें और विश्लेषण — नई पोस्ट ऊपर।")

    df, err = load_editor_posts(url)
    if err == "no_url":
        st.warning("Google Sheet का CSV लिंक सेट नहीं है। (`SHEET_CSV_URL` secret जोड़ें।)")
        return
    if err:
        st.error("संपादकीय खबरें लोड नहीं हो सकीं। कृपया थोड़ी देर बाद पुनः प्रयास करें।")
        with st.expander("तकनीकी विवरण"):
            st.code(err)
        return
    if df.empty:
        st.info("अभी कोई पोस्ट प्रकाशित नहीं हुई है।")
        return

    limit = st.session_state.setdefault("editor_limit", POSTS_PER_PAGE)
    visible = df.head(limit)

    last_date = None
    for _, row in visible.iterrows():
        d = row["date_parsed"].to_pydatetime()
        if last_date != d.date():
            st.markdown(f"##### 📅 {hindi_date(d)}")
            last_date = d.date()
        with st.container(border=True):
            st.markdown(f"#### {md_escape(row['title'].strip())}")
            body = md_escape(row["content"].strip()).replace("\n", "  \n")
            st.markdown(body)
            if row["author"].strip():
                st.caption(f"✍️ {row['author'].strip()}")
            if is_http_url(row["link"]):
                st.link_button("स्रोत / और पढ़ें ↗", row["link"].strip())

    if limit < len(df):
        if st.button("और पुरानी खबरें दिखाएँ ⬇️", use_container_width=True):
            st.session_state["editor_limit"] = limit + POSTS_PER_PAGE
            st.rerun()


# --------------------------------------------------------------------------- #
# Page
# --------------------------------------------------------------------------- #
st.title("📰 बिहार समाचार")
news_data = load_news()

top_left, top_right = st.columns([3, 1])
with top_left:
    if news_data:
        try:
            upd = datetime.fromisoformat(news_data["updated_at"]).astimezone(IST)
            st.caption(f"🔄 अंतिम अपडेट: {upd.day} {HINDI_MONTHS[upd.month - 1]} {upd.year}, {upd:%H:%M} IST")
        except Exception:
            pass
with top_right:
    if st.button("रिफ्रेश", use_container_width=True):
        load_editor_posts.clear()
        st.rerun()

tab_labels = [label for _, label in SECTIONS] + [EDITOR_TAB]
tabs = st.tabs(tab_labels)

for tab, (key, _) in zip(tabs[:4], SECTIONS):
    with tab:
        render_section(news_data, key)
with tabs[4]:
    render_editor_tab()

st.divider()
st.caption("समाचार विभिन्न स्रोतों के सार्वजनिक RSS फ़ीड से स्वतः संकलित हैं; सभी अधिकार संबंधित प्रकाशकों के पास सुरक्षित हैं। "
           "'संपादक की कलम' की सामग्री हमारी अपनी है।")
