import csv
import html
import os
import re
from datetime import datetime, timedelta, timezone
from time import mktime

import feedparser
import requests

# Core native B2B RSS feeds only
FEEDS = {
    "BoF": "https://www.businessoffashion.com/arc/outboundfeeds/rss/",
    "WWD": "https://wwd.com/feed/",
    "FashionNetwork_FR": "https://fr.fashionnetwork.com/rss/feed/fr,0.xml",
    "Journal_du_Luxe": "https://www.journalduluxe.fr/rss",
    "Glossy": "https://www.glossy.co/feed/",
    "Premium_Beauty_News": "https://www.premiumbeautynews.com/spip.php?page=backend",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    )
}

HOURS_LOOKBACK = 24
OUTPUT_DIR = "daily_csv"


def clean_html(raw_text: str) -> str:
    if not raw_text:
        return ""
    text = html.unescape(raw_text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def is_noise(title: str) -> bool:
    if not title or len(title.strip()) < 15:
        return True
    lower = title.lower()
    noise_keywords = ["application error", "client-side exception"]
    return any(k in lower for k in noise_keywords)


def fetch_all_news() -> list[dict]:
    now_utc = datetime.now(timezone.utc)
    cutoff = now_utc - timedelta(hours=HOURS_LOOKBACK)
    seen_urls = set()
    rows = []

    for source_name, url in FEEDS.items():
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            feed = feedparser.parse(resp.content)
        except Exception as e:
            print(f"[WARN] Failed to fetch {source_name}: {e}")
            continue

        total_entries = len(feed.entries)
        kept_count = 0

        for entry in feed.entries:
            link = entry.get("link", "").strip()
            title = clean_html(entry.get("title", ""))

            if not link or link in seen_urls or is_noise(title):
                continue

            time_struct = entry.get("published_parsed") or entry.get("updated_parsed")
            if time_struct:
                pub_dt = datetime.fromtimestamp(mktime(time_struct), tz=timezone.utc)
                if pub_dt < cutoff:
                    continue
                pub_str = pub_dt.strftime("%Y-%m-%d %H:%M UTC")
            else:
                pub_str = ""

            description = clean_html(entry.get("summary") or entry.get("description") or "")[:500]

            seen_urls.add(link)
            rows.append({
                "date_fetched": now_utc.strftime("%Y-%m-%d"),
                "published_at": pub_str,
                "source": source_name,
                "title": title,
                "description": description,
                "url": link,
            })
            kept_count += 1

        print(f"[INFO] {source_name:<22} | Raw: {total_entries:<3} | Kept: {kept_count}")

    rows.sort(key=lambda x: x["published_at"], reverse=True)
    return rows


def save_daily_csv(rows: list[dict]) -> str:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    # Use yesterday's date for the CSV filename (e.g., to generate 2026-11-25 when run on 2026-11-26)
    target_date = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
    filepath = os.path.join(OUTPUT_DIR, f"luxury_news_{target_date}.csv")

    fieldnames = ["date_fetched", "published_at", "source", "title", "description", "url"]
    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    return filepath


if __name__ == "__main__":
    articles = fetch_all_news()
    output_file = save_daily_csv(articles)
    print(f"\n[OK] Saved {len(articles)} articles -> {output_file}")
