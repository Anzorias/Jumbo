import html
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

try:
    from zoneinfo import ZoneInfo
    TR_TZ = ZoneInfo("Europe/Istanbul")
except Exception:
    TR_TZ = timezone(timedelta(hours=3))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/rss+xml, application/xml, text/xml, text/html, application/json;q=0.9, */*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}

AY = [
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
]
AY_SHORT = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
GUN = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

CS2_TOP_TEAMS = [
    "navi", "natus vincere", "vitality", "spirit", "g2", "faze", "mouz", "falcons",
    "furia", "liquid", "mongolz", "astralis", "aurora", "eternal fire", "virtus.pro",
    "heroic", "complexity", "3dmax", "pain", "betboom", "nip", "fnatic", "big", "gamerlegion",
    "mibr", "saw", "flyquest", "imperial", "tyloo", "ence", "og", "parivision", "bc.game",
    "s1mple", "zywoo", "donk", "niko", "karrigan", "hooxi", "staehr", "twistzz", "b8",
]
CS2_RESULT_KWS = [
    "beat", "defeat", "eliminate", "send", "advance", "reach", "qualif", "win", "won",
    "claim", "lift", "trophy", "title", "champion", "playoff", "semi", "quarter", "final",
    "bracket", "upset", "sweep", "reverse", "overtime", "edge past", "past", "knock",
    "iem", "blast", "esl pro league", "major", "pgl", "katowice", "cologne", "singapore",
    "top 20", "awards", "roster", "bench", "transfer", "leave", "departure", "sign",
]

BAD_PARA_KWS = (
    "cookie", "subscribe", "sign up", "privacy policy", "terms of", "all rights reserved",
    "newsletter", "advertisement", "download the app", "follow us on", "click here",
    "abone ol", "çerez", "gizlilik politikası", "kullanım koşulları", "tüm hakları saklıdır",
    "bizi takip edin", "reklam", "bildirimleri aç", "read more:", "related:",
    "enable javascript", "just a moment", "checking your browser", "cloudflare",
)


def fmt_tr_full(dt: datetime) -> str:
    return f"{dt.day} {AY[dt.month - 1]} {dt.year} {GUN[dt.weekday()]}"


def strip_html(text: str) -> str:
    if not text:
        return ""
    s = re.sub(r"<script[^>]*>.*?</script>", " ", str(text), flags=re.I | re.S)
    s = re.sub(r"<style[^>]*>.*?</style>", " ", s, flags=re.I | re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def extract_jsonld_body(raw_html: str) -> str:
    if not raw_html:
        return ""
    best = ""
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', raw_html, flags=re.I | re.S):
        blob = m.group(1).strip()
        if not blob:
            continue
        try:
            data = json.loads(blob)
        except Exception:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                ab = node.get("articleBody")
                if isinstance(ab, str) and len(ab.strip()) > len(best):
                    best = ab.strip()
                if "@graph" in node and isinstance(node["@graph"], list):
                    stack.extend(node["@graph"])
    if not best:
        return ""
    best = html.unescape(best)
    if "\n\n" in best:
        paras = [re.sub(r"\s+", " ", p).strip() for p in best.split("\n\n") if len(p.strip()) >= 25]
        return "\n\n".join(paras)[:12000]
    if "\n" in best:
        paras = [re.sub(r"\s+", " ", p).strip() for p in best.split("\n") if len(p.strip()) >= 25]
        return "\n\n".join(paras)[:12000]
    sents = re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ\"'])", re.sub(r"\s+", " ", best).strip())
    chunks = [" ".join(sents[i:i + 3]) for i in range(0, len(sents), 3)]
    return "\n\n".join(chunks)[:12000]


def extract_paragraphs_from_html(raw_html: str, max_chars: int = 12000, max_paras: int = 35) -> str:
    if not raw_html:
        return ""
    ld_body = extract_jsonld_body(raw_html)
    cleaned = re.sub(
        r"<(?:script|style|nav|header|footer|aside|form|noscript|iframe|svg)[^>]*>.*?</(?:script|style|nav|header|footer|aside|form|noscript|iframe|svg)>",
        " ",
        str(raw_html),
        flags=re.I | re.S,
    )
    scope = cleaned
    for tag in ("article", "main"):
        m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", cleaned, flags=re.I | re.S)
        if m and len(strip_html(m.group(1))) >= 240:
            scope = m.group(1)
            break

    paras = []
    seen = set()
    total_len = 0
    for pm in re.finditer(r"<(?:p|blockquote|h2|h3)[^>]*>(.*?)</(?:p|blockquote|h2|h3)>", scope, flags=re.I | re.S):
        p = strip_html(pm.group(1))
        if len(p) < 28:
            continue
        low = p.lower()
        if any(bad in low for bad in BAD_PARA_KWS):
            continue
        key = re.sub(r"[^a-z0-9çğıöşü]+", "", low)[:48]
        if not key or key in seen:
            continue
        seen.add(key)
        paras.append(p)
        total_len += len(p)
        if len(paras) >= max_paras or total_len >= max_chars:
            break
    html_body = "\n\n".join(paras)
    return ld_body if len(ld_body) > len(html_body) + 150 else html_body


def fetch_via_jina_markdown(url: str) -> str:
    """Fallback full-article reader via r.jina.ai when a site blocks GitHub runner IPs (e.g. Cloudflare on HLTV)."""
    if not url or "news.google.com" in url:
        return ""
    try:
        r = requests.get(
            f"https://r.jina.ai/{url}",
            headers={"User-Agent": HEADERS["User-Agent"], "Accept": "text/plain"},
            timeout=16,
        )
        if r.status_code != 200 or not r.text:
            return ""
        txt = r.text
        marker = "Markdown Content:"
        if marker in txt:
            txt = txt.split(marker, 1)[1]
        paras = []
        seen = set()
        total = 0
        for raw_p in re.split(r"\n{2,}", txt):
            p = raw_p.strip()
            if not p or p.startswith(("![", "[![", "---", "===", "* [", "- [", "|")):
                continue
            # Strip markdown links [text](url) -> text
            p = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", p)
            p = re.sub(r"[#*_`>]+", "", p)
            p = re.sub(r"\s+", " ", p).strip()
            if len(p) < 40:
                continue
            low = p.lower()
            if any(b in low for b in BAD_PARA_KWS):
                continue
            key = re.sub(r"[^a-z0-9]+", "", low)[:48]
            if not key or key in seen:
                continue
            seen.add(key)
            paras.append(p)
            total += len(p)
            if len(paras) >= 28 or total >= 10000:
                break
        return "\n\n".join(paras)
    except Exception as exc:
        print(f"Jina fallback skipped ({url[:45]}): {exc}")
    return ""


def fetch_article_body(url: str) -> str:
    if not url or "news.google.com" in url:
        return ""
    body = ""
    try:
        r = requests.get(url, headers=HEADERS, timeout=14, allow_redirects=True)
        if r.status_code == 200 and r.text:
            body = extract_paragraphs_from_html(r.text)
    except Exception as exc:
        print(f"Direct body fetch skipped ({url[:45]}): {exc}")
    if len(body) < 300:
        jina = fetch_via_jina_markdown(url)
        if len(jina) > len(body):
            body = jina
    return body


def fmt_pub_date(raw: str) -> str:
    if not raw:
        return ""
    try:
        dt = parsedate_to_datetime(raw).astimezone(TR_TZ)
        return f"{dt.day} {AY_SHORT[dt.month - 1]} {dt.strftime('%H:%M')}"
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(TR_TZ)
        return f"{dt.day} {AY_SHORT[dt.month - 1]} {dt.strftime('%H:%M')}"
    except Exception:
        return ""


def fetch_rss(url: str, source_name: str, limit: int = 12):
    items = []
    content_ns = "{http://purl.org/rss/1.0/modules/content/}encoded"
    try:
        r = requests.get(url, headers=HEADERS, timeout=20, allow_redirects=True)
        r.raise_for_status()
        text = r.text
        if "<item" not in text and "<entry" not in text:
            return []
        root = ET.fromstring(text)
        nodes = root.findall(".//item")
        if nodes:
            for it in nodes[:limit]:
                title = strip_html(it.findtext("title") or "")
                desc_raw = it.findtext("description") or ""
                desc = strip_html(desc_raw)
                enc_raw = it.findtext(content_ns) or ""
                body = extract_paragraphs_from_html(enc_raw) if enc_raw else ""
                if not body and len(desc_raw) > 220 and "<p" in desc_raw.lower():
                    body = extract_paragraphs_from_html(desc_raw)
                link = (it.findtext("link") or "").strip()
                pub = fmt_pub_date(it.findtext("pubDate") or "")
                if not title or not link.startswith("http"):
                    continue
                if desc.lower().startswith(title.lower()):
                    desc = desc[len(title):].lstrip(" .:-–—")
                items.append({
                    "title": title,
                    "summary": desc[:320],
                    "body": body,
                    "src": source_name,
                    "url": link,
                    "date": pub,
                })
        else:
            ns = {"a": "http://www.w3.org/2005/Atom"}
            for en in root.findall(".//a:entry", ns)[:limit]:
                title = strip_html(en.findtext("a:title", "", ns))
                sum_raw = en.findtext("a:summary", "", ns) or ""
                cnt_raw = en.findtext("a:content", "", ns) or ""
                desc = strip_html(sum_raw or cnt_raw)
                body = extract_paragraphs_from_html(cnt_raw or sum_raw)
                lk_el = en.find("a:link", ns)
                link = (lk_el.attrib.get("href") if lk_el is not None else "").strip()
                pub = fmt_pub_date(en.findtext("a:updated", "", ns) or en.findtext("a:published", "", ns))
                if not title or not link.startswith("http"):
                    continue
                items.append({
                    "title": title,
                    "summary": desc[:320],
                    "body": body,
                    "src": source_name,
                    "url": link,
                    "date": pub,
                })
    except Exception as exc:
        print(f"RSS skipped ({source_name} / {url[:50]}): {exc}")
    return items


def fetch_hltv_via_bluesky(limit: int = 25):
    """Fetch live HLTV news headlines & exact hltv.org/news URLs from Bluesky's public mirror (@hltvrssfeed.bsky.social)."""
    items = []
    try:
        r = requests.get(
            "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed",
            params={"actor": "hltvrssfeed.bsky.social", "limit": limit},
            headers={"User-Agent": HEADERS["User-Agent"], "Accept": "application/json"},
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
        for entry in data.get("feed") or []:
            post = entry.get("post") or {}
            rec = post.get("record") or {}
            txt = str(rec.get("text") or "").strip()
            created = str(rec.get("createdAt") or "")
            url = ""
            # Extract URL from facets or embed or text
            for fac in rec.get("facets") or []:
                for feat in fac.get("features") or []:
                    u = feat.get("uri") or ""
                    if "hltv.org/news" in u:
                        url = u
                        break
            if not url:
                ext = ((post.get("embed") or {}).get("external") or {})
                if "hltv.org/news" in str(ext.get("uri") or ""):
                    url = ext["uri"]
            if not url:
                m = re.search(r"https?://(?:www\.)?hltv\.org/news/\S+", txt)
                if m:
                    url = m.group(0).rstrip(".,)")
            if not url:
                continue
            title = re.sub(r"https?://\S+", "", txt).strip(" -–—:\n")
            ext_desc = str((((post.get("embed") or {}).get("external") or {}).get("description")) or "").strip()
            if not title:
                title = str((((post.get("embed") or {}).get("external") or {}).get("title")) or "").strip()
            if not title:
                continue
            items.append({
                "title": title,
                "summary": ext_desc[:320],
                "body": "",
                "src": "HLTV",
                "url": url,
                "date": fmt_pub_date(created),
            })
        print(f"HLTV via Bluesky mirror fetched: {len(items)} items")
    except Exception as exc:
        print(f"HLTV Bluesky mirror skipped: {exc}")
    return items


def is_fresh(date_str: str) -> bool:
    """'24 Ara 09:20' biçimindeki tarih son 3 gün içinde mi? Tarihsiz haber alınmaz."""
    try:
        day, mon, clock = date_str.split()
        hour, minute = clock.split(":")
        now = datetime.now(TR_TZ)
        dt = datetime(now.year, AY_SHORT.index(mon) + 1, int(day), int(hour), int(minute), tzinfo=TR_TZ)
        if dt - now > timedelta(days=2):
            dt = dt.replace(year=now.year - 1)
        return now - dt <= timedelta(days=3)
    except Exception:
        return False


def dedup_items(items, limit: int):
    items = [it for it in items if is_fresh(it.get("date", ""))]
    out = []
    seen_u = set()
    seen_t = set()
    for it in items:
        nt = re.sub(r"[^a-z0-9çğıöşü]+", "", it["title"].lower())[:38]
        if it["url"] in seen_u or (nt and nt in seen_t):
            continue
        seen_u.add(it["url"])
        seen_t.add(nt)
        out.append(it)
        if len(out) >= limit:
            break
    return out


def enrich_bodies(items):
    for it in items:
        if len(it.get("body") or "") < 400:
            fetched = fetch_article_body(it["url"])
            if fetched and len(fetched) > len(it.get("body") or ""):
                it["body"] = fetched
        if not it.get("body"):
            it["body"] = it.get("summary") or ""
        if not it.get("summary") and it.get("body"):
            first_p = it["body"].split("\n\n")[0]
            it["summary"] = first_p[:260]
    return items


def make_teaser(summary: str, default_msg="Tap to read the full article.") -> str:
    s = re.sub(r"\s+", " ", (summary or "").strip())
    if not s:
        return default_msg
    if len(s) > 260:
        cut = s[:255].rsplit(" ", 1)[0].rstrip(" ,;:-")
        if not cut.endswith((".", "!", "?")):
            cut += "…"
        return cut
    if not s.endswith((".", "!", "?", "…")):
        s += "."
    return s


def pack_items(items, default_msg="Tap to read the full article."):
    return [
        [it["title"], make_teaser(it["summary"], default_msg), it["src"], it["url"], it["date"], it["body"]]
        for it in items
    ]


def fetch_fb_euroleague_news(fallback):
    cands = []
    for it in fetch_rss("https://www.eurohoops.net/tr/feed/", "Eurohoops TR", limit=25):
        blob = (it["title"] + " " + it["summary"]).lower()
        if any(k in blob for k in ("fenerbahçe", "fenerbahce", "jasikevicius", "ülker sports", "beko")):
            cands.append(it)
    for it in fetch_rss("https://news.google.com/rss/search?q=Fenerbah%C3%A7e+Beko+EuroLeague&hl=tr&gl=TR&ceid=TR:tr", "EuroLeague Haber", limit=12):
        if " - " in it["title"]:
            parts = it["title"].rsplit(" - ", 1)
            it["title"] = parts[0].strip()
            it["src"] = parts[1].strip()[:26] or it["src"]
        cands.append(it)
    items = enrich_bodies(dedup_items(cands, limit=6))
    return pack_items(items, "Haberin tamamını okumak için dokun.") if items else (fallback or [])


def fetch_cs2_hltv_news(fallback):
    # 1) Try direct HLTV RSS
    raw = fetch_rss("https://www.hltv.org/rss/news", "HLTV", limit=25)
    # 2) If Cloudflare blocks GitHub runner IP on hltv.org, use Bluesky public HLTV RSS mirror (exact hltv.org/news links!)
    if not raw:
        raw = fetch_hltv_via_bluesky(limit=25)
    # 3) Secondary CS2 sources (Dust2.us / Pley.gg) if HLTV still empty
    if len(raw) < 4:
        raw.extend(fetch_rss("https://www.dust2.us/rss/news", "Dust2.us", limit=12))
    if len(raw) < 4:
        raw.extend(fetch_rss("https://pley.gg/feed/", "Pley.gg", limit=12))
    if not raw:
        return fallback or []

    scored = []
    for idx, it in enumerate(raw):
        blob = (it["title"] + " " + it["summary"]).lower()
        score = 0
        if it["src"] == "HLTV":
            score += 2
        if any(t in blob for t in CS2_TOP_TEAMS):
            score += 3
        if any(k in blob for k in CS2_RESULT_KWS):
            score += 3
        if "prospects" in blob or "podcast" in blob:
            score -= 2
        scored.append((score, -idx, it))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    picked = enrich_bodies(dedup_items([x[2] for x in scored], limit=6))
    return pack_items(picked)


def fetch_f1_news(fallback):
    tr_items = enrich_bodies(dedup_items(fetch_rss("https://tr.motorsport.com/rss/f1/news/", "Motorsport Türkiye", limit=6), limit=4))
    en_raw = (
        fetch_rss("https://www.autosport.com/rss/f1/news/", "Autosport", limit=4)
        + fetch_rss("https://feeds.bbci.co.uk/sport/formula1/rss.xml", "BBC Sport F1", limit=4)
    )
    en_items = enrich_bodies(dedup_items(en_raw, limit=4))
    tr_ready = pack_items(tr_items, "Haberin tamamını okumak için dokun.")
    en_ready = pack_items(en_items)
    merged = []
    for i in range(max(len(tr_ready), len(en_ready))):
        if i < len(tr_ready):
            merged.append(tr_ready[i])
        if i < len(en_ready):
            merged.append(en_ready[i])
    return merged[:8] if merged else (fallback or [])


def fetch_football_news(fallback):
    buckets = [
        fetch_rss("https://feeds.bbci.co.uk/sport/football/rss.xml", "BBC Sport", limit=5),
        fetch_rss("https://www.theguardian.com/football/rss", "The Guardian", limit=5),
        fetch_rss("https://e00-marca.uecdn.es/rss/en/football.xml", "Marca", limit=5),
        fetch_rss("https://www.espn.com/espn/rss/soccer/news", "ESPN FC", limit=4),
    ]
    interleaved = []
    for i in range(5):
        for b in buckets:
            if i < len(b):
                interleaved.append(b[i])
    picked = enrich_bodies(dedup_items(interleaved, limit=8))
    return pack_items(picked) if picked else (fallback or [])


def fetch_espn_api():
    """RSS boş dönerse ESPN'in haber JSON adresi denenir."""
    try:
        r = requests.get("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/news?limit=12",
                         headers={"Accept": "application/json"}, timeout=20)
        r.raise_for_status()
        out = []
        for a in r.json().get("articles", []):
            link = a.get("links", {}).get("web", {}).get("href", "")
            if a.get("headline") and link.startswith("http"):
                out.append({"title": a["headline"], "summary": (a.get("description") or "")[:320], "body": "",
                            "src": "ESPN", "url": link, "date": fmt_pub_date(a.get("published", ""))})
        return out
    except Exception as exc:
        print(f"ESPN API atlandi: {exc}")
        return []


def fetch_nba_news(known_urls):
    raw = []
    for url, src in (
        ("https://www.espn.com/espn/rss/nba/news", "ESPN"),
        ("https://sports.yahoo.com/nba/rss/", "Yahoo Sports"),
        ("https://news.google.com/rss/search?q=site:nba.com/news+when:3d&hl=en-US&gl=US&ceid=US:en", "NBA.com"),
    ):
        items = fetch_rss(url, src, limit=8)
        if not items and src == "ESPN":
            items = fetch_espn_api()
        print(f"NBA {src}: {len(items)}")
        for it in items:
            it["title"] = re.sub(r"\s+[-|]\s+NBA(\.com)?$", "", it["title"])
        raw.extend(items)
    new = [it for it in dedup_items(raw, limit=24) if it["url"] not in known_urls]
    out = []
    for it in enrich_bodies(new):  # yalnızca yeni haberler çevrilir
        out.extend(pack_items([it], "Haberin tamamını okumak için dokun."))
    return out


def summarize(items):
    """Açılınca gösterilen metin: haberin kendi dilinde, kendi cümlelerimizle kısa özet.
    Haberin tam metni depoya kaydedilmez."""
    key = os.environ.get("GEMINI_API_KEY", "")
    todo = [x for x in items if len(x) < 7]  # 7. alan: özetlendi işareti
    done = {}
    if key and todo:
        prompt = (
            "For each news item write a short summary (90-150 words) in your own words, in the SAME language "
            "as the article. Never copy sentences from the article. Use only facts in the text. "
            'Return a JSON array of objects {"i": number, "s": summary}.\n'
            + json.dumps([{"i": i, "title": x[0], "text": (x[5] if len(x) > 5 else x[1])[:5000]} for i, x in enumerate(todo)], ensure_ascii=False)
        )
        try:
            r = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent",
                headers={"x-goog-api-key": key},
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}},
                timeout=120,
            )
            r.raise_for_status()
            done = {int(o["i"]): o["s"] for o in json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])}
        except Exception as exc:
            print(f"Ozet cikarilamadi: {type(exc).__name__}")
    for i, x in enumerate(todo):
        short = x[1][:320]
        body = "📝 Jumbo özeti\n\n" + done[i] if i in done else short
        x[1:] = [short, x[2], x[3], x[4], body] + (["o"] if i in done else [])
    print(f"Ozet: {len(done)}/{len(todo)}")


def news_time(x):
    day, mon, clock = x[4].split()
    hour, minute = clock.split(":")
    now = datetime.now(TR_TZ)
    dt = datetime(now.year, AY_SHORT.index(mon) + 1, int(day), int(hour), int(minute), tzinfo=TR_TZ)
    return dt.replace(year=now.year - 1) if dt - now > timedelta(days=2) else dt


def main():
    existing = {}
    if os.path.exists("news-data.json"):
        try:
            with open("news-data.json", "r", encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = {}

    keys = ("nba", "fb", "cs2", "f1", "football")
    fetched = {
        "nba": fetch_nba_news({x[3] for x in existing.get("nba", [])}),
        "fb": fetch_fb_euroleague_news(None),
        "cs2": fetch_cs2_hltv_news(None),
        "f1": fetch_f1_news(None),
        "football": fetch_football_news(None),
    }
    # eskiler durur, yalnızca yeniler eklenir
    pool, seen = [], set()
    for key in keys:
        for x in existing.get(key, []) + fetched[key]:
            if len(x) > 4 and is_fresh(x[4]) and x[3] not in seen and x[0] not in seen:
                seen.update((x[3], x[0]))
                pool.append((news_time(x), key, x))
    # toplam en fazla 30: en eskiler çıkar
    pool.sort(key=lambda p: p[0], reverse=True)
    pool = pool[:30]
    summarize([x for _, _, x in pool])

    payload = {"u": int(time.time() * 1000), "when": fmt_tr_full(datetime.now(TR_TZ))}
    for key in keys:
        payload[key] = [x for _, k, x in pool if k == key]

    with open("news-data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("Haber sayisi:", {k: len(payload[k]) for k in keys})


if __name__ == "__main__":
    main()
