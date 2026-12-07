# -*- coding: utf-8 -*-
import re
import html
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
import xml.etree.ElementTree as ET
import feedparser

RSS_SOURCES = {
    "Digi24": "https://www.digi24.ro/rss",
    "HotNews": "https://hotnews.ro/feed",
    "G4Media": "https://www.g4media.ro/feed",
    "Agerpres": "https://www.agerpres.ro/rss",
    "Ziarul Financiar": "https://www.zf.ro/rss",
    "Profit.ro": "https://www.profit.ro/rss",
    "GSP": "https://www.gsp.ro/rss.xml",
    "Digi Sport": "https://www.digisport.ro/rss",
    "Automarket": "https://www.automarket.ro/rss",
    "Go4IT": "https://www.go4it.ro/rss",
}

CAT_IMAGES = {
    "Politica": "https://images.unsplash.com/photo-1529107386315-e1a2ed48a620?q=80&w=800",
    "Economie": "https://images.unsplash.com/photo-1611974714014-4b52adac300e?q=80&w=800",
    "Sport": "https://images.unsplash.com/photo-1504450758481-7338eba7524a?q=80&w=800",
    "Auto & Tech": "https://images.unsplash.com/photo-1492144534655-ae79c964c9d7?q=80&w=800",
    "Actualitate": "https://images.unsplash.com/photo-1504711434969-e33886168f5c?q=80&w=800",
}

HOT_KEYWORDS = [
    "breaking", "ultima ora", "ultima oră", "alerta", "alertă",
    "cod rosu", "cod roșu", "cutremur", "explozie", "incendiu",
    "urgenta", "urgență", "anunt de ultima ora", "anunț de ultimă oră"
]

def clean_text(raw_html):
    if not raw_html:
        return ""
    no_tags = re.sub(r"<[^>]+>", " ", raw_html)
    unescaped = html.unescape(no_tags)
    return re.sub(r"\s+", " ", unescaped).strip()

def detect_category(title, summary):
    txt = f"{title} {summary}".lower()
    if any(w in txt for w in ["auto", "masina", "mașină", "soferi", "șoferi", "trafic", "ai ", "tech", "telefon", "aplicatie", "aplicație", "electrica", "electrică", "dacia", "bmw", "mercedes"]):
        return "Auto & Tech"
    if any(w in txt for w in ["pib", "curs", "bursa", "bursă", "euro", "leu", "bnr", "inflatie", "inflație", "economie", "taxe", "buget", "companii", "profit"]):
        return "Economie"
    if any(w in txt for w in ["guvern", "parlament", "psd", "pnl", "usr", "aur", "vot", "lege", "presedinte", "președinte", "senat", "camera deputatilor"]):
        return "Politica"
    if any(w in txt for w in ["fotbal", "meci", "liga", "tenis", "gol", "echipa", "echipă", "campionat", "cupa", "antrenor", "jucator", "jucător"]):
        return "Sport"
    return "Actualitate"

def is_hot_news(title, summary, published_dt, now_dt):
    txt = f"{title} {summary}".lower()
    has_keyword = any(k in txt for k in HOT_KEYWORDS)
    is_very_recent = (now_dt - published_dt) <= timedelta(hours=3)
    return has_keyword and is_very_recent

def extract_image(entry, fallback_cat):
    # 1. media:content
    for m in getattr(entry, "media_content", []) or []:
        url = m.get("url", "")
        if url and url.startswith("http"):
            return url
    # 2. media:thumbnail
    for t in getattr(entry, "media_thumbnail", []) or []:
        url = t.get("url", "")
        if url and url.startswith("http"):
            return url
    # 3. enclosures
    for enc in getattr(entry, "enclosures", []) or []:
        url = enc.get("href") or enc.get("url") or ""
        mime = (enc.get("type") or "").lower()
        if url.startswith("http") and ("image" in mime or not mime):
            return url
    # 4. <img> in summary/content
    blob = getattr(entry, "summary", "") or ""
    for c in getattr(entry, "content", []) or []:
        blob += " " + (c.get("value") or "")
    match = re.search(r'<img[^>]+src=["\'](https?://[^"\']+)["\']', blob, re.IGNORECASE)
    if match:
        img_url = html.unescape(match.group(1))
        if not any(bad in img_url.lower() for bad in ["pixel", "tracker", "1x1", "emoji", "gravatar"]):
            return img_url
    # 5. Fallback pe categorie
    return CAT_IMAGES.get(fallback_cat, CAT_IMAGES["Actualitate"])

def parse_entry_date(entry, now_dt):
    struct_time = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if struct_time:
        try:
            dt = datetime(*struct_time[:6], tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
            # Evita date din viitor din cauza fusului orar
            if dt > now_dt + timedelta(minutes=15):
                return now_dt
            return dt
        except Exception:
            pass
    return now_dt

def generate_feed():
    feedparser.USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MediaLinkBot/2.0"

    rss = ET.Element("rss", version="2.0")
    rss.set("xmlns:media", "http://search.yahoo.com/mrss/")
    ch = ET.SubElement(rss, "channel")
    ET.SubElement(ch, "title").text = "MediaLink.ro - Agregator Stiri Romania"
    ET.SubElement(ch, "link").text = "https://www.medialink.ro/"

    now_dt = datetime.now()
    limita_48h = now_dt - timedelta(hours=48)

    seen_titles = set()
    seen_links = set()
    items_data = []

    for name, url in RSS_SOURCES.items():
        try:
            parsed = feedparser.parse(url)
            for e in parsed.entries[:20]:
                title = clean_text(getattr(e, "title", ""))
                link = (getattr(e, "link", "") or "").strip()
                summary = clean_text(getattr(e, "summary", ""))[:220]
                pub_dt = parse_entry_date(e, now_dt)

                if not title or not link.startswith("http"):
                    continue
                if pub_dt < limita_48h:
                    continue

                norm_title = re.sub(r"\W+", "", title.lower())
                if norm_title in seen_titles or link in seen_links:
                    continue

                seen_titles.add(norm_title)
                seen_links.add(link)

                cat = detect_category(title, summary)
                img_url = extract_image(e, cat)
                hot = is_hot_news(title, summary, pub_dt, now_dt)

                items_data.append({
                    "title": title,
                    "link": link,
                    "summary": summary,
                    "pub_dt": pub_dt,
                    "source": name,
                    "category": cat,
                    "image": img_url,
                    "hot": hot,
                })
        except Exception as err:
            print(f"⚠️ Eroare la sursa {name}: {err}")
            continue

    # Sorteaza de la cele mai noi la cele mai vechi
    items_data.sort(key=lambda x: x["pub_dt"], reverse=True)

    for row in items_data[:150]:
        item = ET.SubElement(ch, "item")
        ET.SubElement(item, "title").text = row["title"]
        ET.SubElement(item, "link").text = row["link"]
        ET.SubElement(item, "description").text = row["summary"]
        ET.SubElement(item, "pubDate").text = row["pub_dt"].isoformat()
        ET.SubElement(item, "source_name").text = row["source"]
        ET.SubElement(item, "category_name").text = row["category"]
        ET.SubElement(item, "hot_news").text = "true" if row["hot"] else "false"
        media_el = ET.SubElement(item, "{http://search.yahoo.com/mrss/}content")
        media_el.set("url", row["image"])

    ET.ElementTree(rss).write("feed.xml", encoding="utf-8", xml_declaration=True)
    hot_count = sum(1 for r in items_data[:150] if r["hot"])
    print(f"✅ Gata! {min(len(items_data), 150)} stiri active (<48h) in feed.xml | Hot News: {hot_count}")

if __name__ == "__main__":
    generate_feed()
