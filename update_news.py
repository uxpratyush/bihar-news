#!/usr/bin/env python3
"""
update_news.py - Bihar Hindi news fetcher.

Pulls ~10 RSS feeds, filters for Bihar relevance, classifies each item into
one of 4 categories using Hindi keywords, keeps the top N per category and
OVERWRITES news.json (no history by design).

Run locally:   python update_news.py
Check feeds:   python update_news.py --check     (prints per-feed health, writes nothing)
"""

import calendar
import html
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import feedparser
import requests

# --------------------------------------------------------------------------- #
# CONFIG
# --------------------------------------------------------------------------- #
OUTPUT_FILE = Path(__file__).parent / "news.json"
IST = ZoneInfo("Asia/Kolkata")

ITEMS_PER_CATEGORY = 10       # top N shown per section
MAX_PER_SOURCE = 4           # soft cap so one outlet doesn't dominate a section
MAX_AGE_DAYS = 4             # ignore stale items
REQUEST_TIMEOUT = 15
SUMMARY_MAX_CHARS = 220
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# NOTE: Publishers change RSS URLs without notice. Run `python update_news.py --check`
# after any edit and replace/remove feeds that report FAIL or 0 kept.
#
# name        -> publisher name shown on each news card
# label       -> optional, only used in the log
# bihar_only  -> True : feed is already Bihar-specific, no relevance filter
#                False: national feed, keep only items mentioning Bihar keywords
# hint        -> optional category nudge (politics/crime/entertainment/market)
FEEDS = [
    # --- Bihar-specific feeds ------------------------------------------------
    # Amar Ujala publishes official Bihar/city feeds: https://www.amarujala.com/rss
    {"name": "अमर उजाला", "label": "Amar Ujala - Bihar",       "url": "https://www.amarujala.com/rss/bihar.xml",        "bihar_only": True},
    {"name": "अमर उजाला", "label": "Amar Ujala - Patna",       "url": "https://www.amarujala.com/rss/patna.xml",        "bihar_only": True},
    {"name": "अमर उजाला", "label": "Amar Ujala - Muzaffarpur", "url": "https://www.amarujala.com/rss/muzaffarpur.xml",  "bihar_only": True},
    {"name": "News18 बिहार", "url": "https://hindi.news18.com/rss/khabar/bihar/bihar.xml", "bihar_only": True},
    {"name": "ABP लाइव",     "url": "https://www.abplive.com/states/bihar/feed",           "bihar_only": True},
    {"name": "जनमत न्यूज़",  "url": "https://janmatnews.com/rss/category/bihar",           "bihar_only": True},

    # --- National Hindi feeds, filtered for Bihar stories --------------------
    {"name": "दैनिक जागरण", "url": "http://rss.jagran.com/rss/news/national.xml",         "bihar_only": False},
    {"name": "NDTV इंडिया", "url": "https://feeds.feedburner.com/ndtvkhabar-latest",      "bihar_only": False},
    {"name": "TV9 भारतवर्ष", "url": "https://www.tv9hindi.com/feed",                      "bihar_only": False},
    {"name": "वनइंडिया हिंदी", "url": "https://hindi.oneindia.com/rss/hindi-news-fb.xml",  "bihar_only": False},

    # --- Optional extras (uncomment to add) ---------------------------------
    # {"name": "अमर उजाला", "label": "Amar Ujala - Gaya",      "url": "https://www.amarujala.com/rss/gaya.xml",      "bihar_only": True},
    # {"name": "अमर उजाला", "label": "Amar Ujala - Bhagalpur", "url": "https://www.amarujala.com/rss/bhagalpur.xml", "bihar_only": True},
    # {"name": "अमर उजाला", "label": "Amar Ujala - Darbhanga", "url": "https://www.amarujala.com/rss/darbhanga.xml", "bihar_only": True},
    # {"name": "अमर उजाला", "label": "Amar Ujala - Purnea",    "url": "https://www.amarujala.com/rss/purnea.xml",    "bihar_only": True},
    # {"name": "आज तक",     "url": "https://www.aajtak.in/rssfeeds/?id=home",                      "bihar_only": False},
    # {"name": "News18 India", "url": "https://hindi.news18.com/rss/khabar/nation/nation.xml",     "bihar_only": False},
]

# --------------------------------------------------------------------------- #
# KEYWORDS (Hindi). Add/remove freely - this is the whole "classifier".
# --------------------------------------------------------------------------- #
CATEGORY_KEYWORDS = {
    "crime": [
        "हत्या", "मर्डर", "गिरफ्तार", "लूट", "चोरी", "पुलिस", "फायरिंग", "गोली",
        "दुष्कर्म", "रेप", "अपराध", "डकैती", "तस्कर", "अपहरण", "बरामद", "मारपीट",
        "छापेमारी", "एफआईआर", "साइबर ठग", "ठगी", "जेल", "आरोपी", "शराब", "कारतूस",
        "हथियार", "बम", "धमकी", "रंगदारी", "फरार", "हिरासत", "एसपी", "थाना",
    ],
    "market": [
        "बाजार", "बाज़ार", "सोना", "चांदी", "भाव", "कीमत", "सेंसेक्स", "निफ्टी", "शेयर",
        "पेट्रोल", "डीजल", "महंगाई", "मंडी", "निवेश", "कारोबार", "उद्योग", "बैंक",
        "रुपया", "रुपये", "व्यापार", "सब्जी", "आलू", "प्याज", "बजट", "जीएसटी", "एमएसपी",
        "स्टार्टअप", "इन्वेस्ट", "आयात", "निर्यात", "फैक्ट्री", "व्यवसाय", "दाम", "सस्ता", "महंगा",
    ],
    "entertainment": [
        "भोजपुरी", "फिल्म", "अभिनेता", "अभिनेत्री", "गाना", "सिंगर", "गायक", "पवन सिंह",
        "खेसारी", "बॉलीवुड", "मनोरंजन", "सीरियल", "वेब सीरीज", "कलाकार", "मूवी",
        "ट्रेलर", "रिलीज", "बिग बॉस", "शो", "सिनेमा", "धमाल", "वायरल वीडियो", "एक्टर",
        "एक्ट्रेस", "कॉमेडी", "म्यूजिक", "डांस", "ओटीटी", "आम्रपाली", "निरहुआ",
    ],
    "politics": [
        "सरकार", "मुख्यमंत्री", "नीतीश", "तेजस्वी", "विधानसभा", "विधान परिषद", "चुनाव",
        "भाजपा", "बीजेपी", "जदयू", "राजद", "कांग्रेस", "एनडीए", "महागठबंधन", "मंत्री",
        "विधायक", "सांसद", "पंचायत", "शिक्षा", "स्वास्थ्य", "बाढ़", "किसान", "रोजगार",
        "शिक्षक", "बहाली", "योजना", "आंदोलन", "प्रदर्शन", "राज्यपाल", "डीएम", "विकास",
        "स्कूल", "विश्वविद्यालय", "अस्पताल", "आरक्षण", "जनगणना", "सम्राट चौधरी", "प्रशांत किशोर",
        "लोकसभा", "बिहार दिवस", "छठ", "आयोग", "बीपीएससी", "परीक्षा", "रेलवे",
    ],
}

# Tie-break order when scores are equal (first wins)
CATEGORY_PRIORITY = ["crime", "market", "entertainment", "politics"]
DEFAULT_CATEGORY = "politics"

BIHAR_KEYWORDS = [
    "बिहार", "पटना", "गया", "भागलपुर", "मुजफ्फरपुर", "दरभंगा", "पूर्णिया", "पूर्णिया", "आरा",
    "छपरा", "सीवान", "बेगूसराय", "नालंदा", "समस्तीपुर", "सासाराम", "कटिहार", "सहरसा",
    "मधुबनी", "औरंगाबाद", "जहानाबाद", "नवादा", "बक्सर", "किशनगंज", "अररिया", "सुपौल",
    "मधेपुरा", "खगड़िया", "मुंगेर", "जमुई", "लखीसराय", "शेखपुरा", "बांका", "कैमूर",
    "रोहतास", "भोजपुर", "गोपालगंज", "सारण", "वैशाली", "सीतामढ़ी", "शिवहर", "चंपारण",
    "मोतिहारी", "बेतिया", "हाजीपुर", "अरवल", "नीतीश", "तेजस्वी", "भोजपुरी", "बिहारशरीफ",
]


# --------------------------------------------------------------------------- #
# HELPERS
# --------------------------------------------------------------------------- #
TAG_RE = re.compile(r"<[^>]+>")
UNCLOSED_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*$")  # tag cut off by the feed mid-way
WS_RE = re.compile(r"\s+")
NORM_RE = re.compile(r"[^\w\u0900-\u097F]+")


def clean_text(raw: str) -> str:
    # Some feeds (e.g. ABP) double-encode markup as &lt;p ...&gt;, so decode FIRST,
    # then strip tags; repeat once to catch doubly-encoded leftovers.
    text = html.unescape(raw or "")
    for _ in range(2):
        text = TAG_RE.sub(" ", text)
        text = UNCLOSED_TAG_RE.sub(" ", text)
        text = html.unescape(text)
    return WS_RE.sub(" ", text).strip()


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(" ,.;:-") + "…"


def entry_timestamp(entry, now_ts: float) -> float:
    """Return UTC epoch seconds, or 0 when the feed gives no usable date."""
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                ts = float(calendar.timegm(parsed))
                return min(ts, now_ts)  # clamp future-dated items
            except (TypeError, ValueError, OverflowError):
                continue
    return 0.0


def is_http_url(url: str) -> bool:
    return isinstance(url, str) and url.lower().startswith(("http://", "https://"))


def classify(title: str, summary: str, hint: str | None = None) -> str:
    scores = {cat: 0 for cat in CATEGORY_KEYWORDS}
    for cat, words in CATEGORY_KEYWORDS.items():
        for w in words:
            if w in title:
                scores[cat] += 3
            if w in summary:
                scores[cat] += 1
    if hint in scores:
        scores[hint] += 2
    best = max(scores.values())
    if best == 0:
        return DEFAULT_CATEGORY
    for cat in CATEGORY_PRIORITY:
        if scores[cat] == best:
            return cat
    return DEFAULT_CATEGORY


def mentions_bihar(text: str) -> bool:
    return any(k in text for k in BIHAR_KEYWORDS)


def fetch_feed(feed: dict):
    """Download with a hard timeout (feedparser itself has none), then parse."""
    resp = requests.get(
        feed["url"],
        headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, */*"},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    return feedparser.parse(resp.content)


# --------------------------------------------------------------------------- #
# MAIN LOGIC
# --------------------------------------------------------------------------- #
def collect_items(check_only: bool = False):
    now = datetime.now(timezone.utc)
    now_ts = now.timestamp()
    oldest_ts = (now - timedelta(days=MAX_AGE_DAYS)).timestamp()

    items, seen_titles = [], set()
    ok_feeds = 0

    for feed in FEEDS:
        fname = feed.get("label", feed["name"])
        try:
            parsed = fetch_feed(feed)
            entries = parsed.entries or []
            if not entries:
                print(f"[WARN] {fname}: 0 entries ({feed['url']})")
                continue
        except Exception as exc:  # one bad feed must never kill the run
            print(f"[FAIL] {fname}: {exc}")
            continue

        ok_feeds += 1
        kept = 0
        skip = {"bad": 0, "old": 0, "not_bihar": 0, "dup": 0}
        for e in entries:
            title = clean_text(e.get("title", ""))
            link = e.get("link", "")
            if not title or not is_http_url(link):
                skip["bad"] += 1
                continue

            summary = clean_text(e.get("summary", "") or e.get("description", ""))
            ts = entry_timestamp(e, now_ts)
            if ts and ts < oldest_ts:
                skip["old"] += 1
                continue

            haystack = f"{title} {summary}"
            if not feed.get("bihar_only", False) and not mentions_bihar(haystack):
                skip["not_bihar"] += 1
                continue

            key = NORM_RE.sub("", title.lower())
            if key in seen_titles:
                skip["dup"] += 1
                continue
            seen_titles.add(key)

            items.append(
                {
                    "title": title,
                    "summary": truncate(summary, SUMMARY_MAX_CHARS),
                    "link": link,
                    "source": feed["name"],
                    "ts": ts,
                    "category": classify(title, summary, feed.get("hint")),
                }
            )
            kept += 1
        print(f"[OK]   {fname}: {len(entries)} entries, {kept} kept "
              f"(skipped: bad_link={skip['bad']}, old={skip['old']}, "
              f"not_bihar={skip['not_bihar']}, duplicate={skip['dup']})")

    return items, ok_feeds


def pick_top(items: list, n: int, per_source: int) -> list:
    """Newest first, with a soft per-source cap, then back-fill if short."""
    ordered = sorted(items, key=lambda x: x["ts"], reverse=True)
    chosen, counts = [], {}
    for it in ordered:
        if len(chosen) >= n:
            break
        if counts.get(it["source"], 0) < per_source:
            chosen.append(it)
            counts[it["source"]] = counts.get(it["source"], 0) + 1
    if len(chosen) < n:
        for it in ordered:
            if len(chosen) >= n:
                break
            if it not in chosen:
                chosen.append(it)
    return sorted(chosen, key=lambda x: x["ts"], reverse=True)


def main() -> int:
    check_only = "--check" in sys.argv
    items, ok_feeds = collect_items(check_only)

    categories = {cat: pick_top([i for i in items if i["category"] == cat],
                                ITEMS_PER_CATEGORY, MAX_PER_SOURCE)
                  for cat in CATEGORY_KEYWORDS}

    print(f"\nFeeds OK: {ok_feeds}/{len(FEEDS)} | items: {len(items)} | " +
          " | ".join(f"{c}={len(v)}" for c, v in categories.items()))

    if check_only:
        return 0

    # Safety: never wipe the live data with an empty result (network outage, etc.)
    if not items:
        print("[ERROR] No items fetched - keeping the existing news.json untouched.")
        return 1

    payload = {
        "updated_at": datetime.now(IST).isoformat(timespec="seconds"),
        "sources_ok": ok_feeds,
        "sources_total": len(FEEDS),
        "categories": {
            cat: [{k: v for k, v in it.items() if k != "category"} for it in lst]
            for cat, lst in categories.items()
        },
    }
    # Overwrite (no history, by design)
    OUTPUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {OUTPUT_FILE.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
