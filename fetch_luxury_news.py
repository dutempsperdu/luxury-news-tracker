import csv
import html
import os
import re
from calendar import timegm
from datetime import datetime, timedelta, timezone

import feedparser
from curl_cffi import requests

# Native B2B RSS feeds first; fallback URLs used only if native is blocked
FEEDS = {
    "BoF": [
        "https://www.businessoffashion.com/arc/outboundfeeds/rss/",
        "https://news.google.com/rss/search?q=site:businessoffashion.com&hl=en-US&gl=US&ceid=US:en",
    ],
    "WWD": ["https://wwd.com/feed/"],
    "FashionNetwork_FR": ["https://fr.fashionnetwork.com/rss/feed/fr,0.xml"],
    "Journal_du_Luxe": ["https://www.journalduluxe.fr/rss"],
    "Glossy": ["https://www.glossy.co/feed/"],
    "Global_Cosmetics_News": ["https://www.globalcosmeticsnews.com/feed/"],
    "Luxe_co": ["https://luxe.co/feed"],
    "Jing_Daily": [
        "https://news.google.com/rss/search?q=site:jingdaily.com&hl=en-US&gl=US&ceid=US:en"
    ],
}

OUTPUT_DIR = "daily_csv"


def clean_html(raw_text: str) -> str:
    if not raw_text:
        return ""
    text = html.unescape(raw_text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def is_noise(title: str) -> bool:
    if not title:
        return True
    clean = title.strip()
    # Chinese headlines are much shorter in character count than EN/FR
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", clean))
    min_len = 6 if has_cjk else 15
    if len(clean) < min_len:
        return True
    lower = clean.lower()
    noise_keywords = ["application error", "client-side exception"]
    return any(k in lower for k in noise_keywords)


def fetch_all_news() -> tuple[list[dict], str]:
    now_utc = datetime.now(timezone.utc)
    # Strict window: D-1 00:00:00 UTC (inclusive) to D 00:00:00 UTC (exclusive)
    end_utc = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = end_utc - timedelta(days=1)
    target_date_str = start_utc.strftime("%Y-%m-%d")

    print(
        f"[INFO] Window: {start_utc.strftime('%Y-%m-%d %H:%M UTC')} "
        f"-> {end_utc.strftime('%Y-%m-%d %H:%M UTC')}"
    )

    seen_urls = set()
    rows = []

    for source_name, urls in FEEDS.items():
        feed = None
        for idx, url in enumerate(urls):
            try:
                resp = requests.get(url, impersonate="chrome", timeout=30)
                resp.raise_for_status()
                feed = feedparser.parse(resp.content)
                if idx > 0:
                    print(f"[INFO] {source_name} used fallback URL")
                break
            except Exception as e:
                print(f"[WARN] {source_name} attempt {idx + 1} failed: {e}")

        if not feed:
            continue

        total_entries = len(feed.entries)
        kept_count = 0

        for entry in feed.entries:
            link = entry.get("link", "").strip()
            title = clean_html(entry.get("title", ""))

            if not link or link in seen_urls or is_noise(title):
                continue

            time_struct = entry.get("published_parsed") or entry.get("updated_parsed")
            if not time_struct:
                continue

            pub_dt = datetime.fromtimestamp(timegm(time_struct), tz=timezone.utc)
            if not (start_utc <= pub_dt < end_utc):
                continue

            pub_str = pub_dt.strftime("%Y-%m-%d %H:%M UTC")
            description = clean_html(
                entry.get("summary") or entry.get("description") or ""
            )[:500]
            author = clean_html(entry.get("author", ""))

            seen_urls.add(link)
            rows.append({
                "date_fetched": now_utc.strftime("%Y-%m-%d"),
                "published_at": pub_str,
                "source": source_name,
                "author": author,
                "title": title,
                "description": description,
                "url": link,
            })
            kept_count += 1

        print(f"[INFO] {source_name:<22} | Raw: {total_entries:<3} | Kept: {kept_count}")

    rows.sort(key=lambda x: x["published_at"], reverse=True)
    return rows, target_date_str


def save_daily_csv(rows: list[dict], target_date_str: str) -> str:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    filepath = os.path.join(OUTPUT_DIR, f"luxury_news_{target_date_str}.csv")

    fieldnames = [
        "date_fetched",
        "published_at",
        "source",
        "author",
        "title",
        "description",
        "url",
    ]
    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    return filepath


if __name__ == "__main__":
    articles, target_date = fetch_all_news()
    output_file = save_daily_csv(articles, target_date)
    print(f"\n[OK] Saved {len(articles)} articles for {target_date} -> {output_file}")
