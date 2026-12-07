# -*- coding: utf-8 -*-
import os
import re
import html
from datetime import datetime, timedelta, timezone
import feedparser
from supabase import create_client

RSS_SOURCES = {
    # Generaliste, TV & Politica (Marile trusturi)
    "Digi24": "https://www.digi24.ro/rss",
    "Știrile ProTV": "https://stirileprotv.ro/rss",
    "Antena 3 CNN": "https://www.antena3.ro/rss",
    "Observator Antena 1": "https://observatornews.ro/rss",
    "HotNews": "https://hotnews.ro/feed",
    "G4Media": "https://www.g4media.ro/feed",
    "Agerpres": "https://www.agerpres.ro/rss",
    "Mediafax": "https://www.mediafax.ro/rss",
    "Adevărul": "https://adevarul.ro/rss",
    "Libertatea": "https://www.libertatea.ro/feed",
    "Euronews România": "https://www.euronews.ro/rss",
    "TVR Info": "https://tvrinfo.ro/feed",

    # Economie & Business
    "Ziarul Financiar": "https://www.zf.ro/rss",
    "Profit.ro": "https://www.profit.ro/rss",
    "Economica.net": "https://www.economica.net/feed",

    # Sport
    "GSP": "https://www.gsp.ro/rss.xml",
    "Digi Sport": "https://www.digisport.ro/rss",

    # Auto & Tech
    "Automarket": "https://www.automarket.ro/rss",
    "Go4IT": "https://www.go4it.ro/rss",

    # Cancan & Monden
    "Cancan.ro": "https://www.cancan.ro/feed",
    "Click!": "https://click.ro/rss",
    "WOWBiz": "https://www.wowbiz.ro/feed",
    "Spynews": "https://spynews.ro/rss",
    "Viva!": "https://www.viva.ro/feed",
}

CANCAN_SOURCES = {"Cancan.ro", "Click!", "WOWBiz", "Spynews", "Viva!"}

CAT_IMAGES = {
    "Politica": "https://images.unsplash.com/photo-1529107386315-e1a2ed48a620?q=80&w=800",
    "Economie": "https://images.unsplash.com/photo-1611974714014-4b52adac300e?q=80&w=800",
    "Sport": "https://images.unsplash.com/photo-1504450758481-7338eba7524a?q=80&w=800",
    "Auto & Tech": "https://images.unsplash.com/photo-1492144534655-ae79c964c9d7?q=80&w=800",
    "Cancan & Monden": "https://images.unsplash.com/photo-1492684223066-81342ee5ff30?q=80&w=800",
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

def detect_category(source_name, title, summary):
    if source_name in CANCAN_SOURCES:
        return "Cancan & Monden"
    txt = f"{title} {summary}".lower()
    if any(w in txt for w in ["vedeta", "vedetă", "divort", "divorț", "showbiz", "monden", "paparazzi", "iubita", "iubitul", "nunta", "nuntă", "cancan"]):
        return "Cancan & Monden"
    if any(w in txt for w in ["auto", "masina", "mașină", "soferi", "șoferi", "trafic", "ai ", "tech", "telefon", "aplicatie", "aplicație", "electrica", "electrică", "dacia", "bmw", "mercedes"]):
        return "Auto & Tech"
    if any(w in txt for w in ["pib", "curs", "bursa", "bursă", "euro", "leu", "bnr", "inflatie", "inflație", "economie", "taxe", "buget", "companii", "profit"]):
        return "Economie"
    if any(w in txt for w in ["guvern", "parlament", "psd", "pnl", "usr", "aur", "vot", "lege", "presedinte", "președinte", "senat", "camera deputatilor"]):
        return "Politica"
    if any(w in txt for w in ["fotbal", "meci", "liga", "tenis", "gol", "echipa", "echipă", "campionat", "cupa", "antrenor", "jucator", "jucător"]):
        return "Sport"
    return "Actualitate"

def is_hot_news(title, summary, published_utc, now_utc):
    txt = f"{title} {summary}".lower()
    has_keyword = any(k in txt for k in HOT_KEYWORDS)
    is_very_recent = (now_utc - published_utc) <= timedelta(hours=3)
    return has_keyword and is_very_recent

def extract_image(entry, fallback_cat):
    for m in getattr(entry, "media_content", []) or []:
        url = m.get("url", "")
        if url and url.startswith("http"):
            return url
    for t in getattr(entry, "media_thumbnail", []) or []:
        url = t.get("url", "")
        if url and url.startswith("http"):
            return url
    for enc in getattr(entry, "enclosures", []) or []:
        url = enc.get("href") or enc.get("url") or ""
        mime = (enc.get("type") or "").lower()
        if url.startswith("http") and ("image" in mime or not mime):
            return url
    blob = getattr(entry, "summary", "") or ""
    for c in getattr(entry, "content", []) or []:
        blob += " " + (c.get("value") or "")
    match = re.search(r'<img[^>]+src=["\'](https?://[^"\']+)["\']', blob, re.IGNORECASE)
    if match:
        img_url = html.unescape(match.group(1))
        if not any(bad in img_url.lower() for bad in ["pixel", "tracker", "1x1", "emoji", "gravatar"]):
            return img_url
    return CAT_IMAGES.get(fallback_cat, CAT_IMAGES["Actualitate"])

def parse_entry_date_utc(entry, now_utc):
    struct_time = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if struct_time:
        try:
            dt = datetime(*struct_time[:6], tzinfo=timezone.utc)
            if dt > now_utc + timedelta(minutes=15):
                return now_utc
            return dt
        except Exception:
            pass
    return now_utc

def run():
    supabase_url = os.environ.get("SUPABASE_URL", "").strip()
    supabase_key = os.environ.get("SUPABASE_KEY", "").strip()
    if not supabase_url or not supabase_key:
        raise RuntimeError("Lipsesc SUPABASE_URL sau SUPABASE_KEY din variabilele de mediu.")

    sb = create_client(supabase_url, supabase_key)
    feedparser.USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MediaLinkBot/3.1"

    now_utc = datetime.now(timezone.utc)
    cutoff_48h = now_utc - timedelta(hours=48)

    # 1. Sterge stirile mai vechi de 48 de ore din Supabase
    sb.table("news_items").delete().lt("published_at", cutoff_48h.isoformat()).execute()

    # 2. Colecteaza stirile noi din RSS
    rows_to_upsert = []
    seen_links = set()

    for name, url in RSS_SOURCES.items():
        try:
            parsed = feedparser.parse(url)
            for e in parsed.entries[:15]:
                title = clean_text(getattr(e, "title", ""))
                link = (getattr(e, "link", "") or "").strip()
                summary = clean_text(getattr(e, "summary", ""))[:240]
                pub_utc = parse_entry_date_utc(e, now_utc)

                if not title or not link.startswith("http") or link in seen_links:
                    continue
                if pub_utc < cutoff_48h:
                    continue

                seen_links.add(link)
                cat = detect_category(name, title, summary)
                img_url = extract_image(e, cat)
                hot = is_hot_news(title, summary, pub_utc, now_utc)

                rows_to_upsert.append({
                    "title": title,
                    "link": link,
                    "summary": summary,
                    "source_name": name,
                    "category_name": cat,
                    "image_url": img_url,
                    "is_hot": hot,
                    "published_at": pub_utc.isoformat(),
                })
        except Exception as err:
            print(f"⚠️ Eroare la {name}: {err}")
            continue

    # 3. Trimite in Supabase in loturi de 50
    for i in range(0, len(rows_to_upsert), 50):
        batch = rows_to_upsert[i:i + 50]
        sb.table("news_items").upsert(batch, on_conflict="link").execute()

    print(f"✅ Sincronizat {len(rows_to_upsert)} stiri (<48h) in Supabase.")

if __name__ == "__main__":
    run()
