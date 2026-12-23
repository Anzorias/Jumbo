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
    "Accept": "application/rss+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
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
    "mibr", "saw", "flyquest", "imperial", "tyl", "tyloo", "ence", "og", "parivision",
]
CS2_RESULT_KWS = [
    "beat", "defeat", "eliminate", "send", "advance", "reach", "qualif", "win", "won",
    "claim", "lift", "trophy", "title", "champion", "playoff", "semi", "quarter", "final",
    "bracket", "upset", "sweep", "reverse", "overtime", "edge past", "past", "knock",
    "iem", "blast", "esl pro league", "major", "pgl", "katowice", "cologne", "beijing",
    "dallas", "rio", "shanghai", "austin", "budapest", "ewc", "fissure",
]

BAD_PARA_KWS = (
    "cookie", "subscribe", "sign up", "privacy policy", "terms of", "all rights reserved",
    "newsletter", "advertisement", "download the app", "follow us on", "click here",
    "abone ol", "çerez", "gizlilik politikası", "kullanım koşulları", "tüm hakları saklıdır",
    "bizi takip edin", "reklam", "bildirimleri aç",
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


def extract_paragraphs_from_html(raw_html: str, max_chars: int = 2800, max_paras: int = 10) -> str:
    if not raw_html:
        return ""
    cleaned = re.sub(
        r"<(?:script|style|nav|header|footer|aside|form|noscript|iframe|svg)[^>]*>.*?</(?:script|style|nav|header|footer|aside|form|noscript|iframe|svg)>",
        " ",
        str(raw_html),
        flags=re.I | re.S,
    )
    # Prefer <article> or <main> block if substantial
    scope = cleaned
    for tag in ("article", "main"):
        m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", cleaned, flags=re.I | re.S)
        if m and len(strip_html(m.group(1))) >= 240:
            scope = m.group(1)
            break

    paras = []
    seen = set()
    total_len = 0
    for pm in re.finditer(r"<p[^>]*>(.*?)</p>", scope, flags=re.I | re.S):
        p = strip_html(pm.group(1))
        if len(p) < 35:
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
    return "\n\n".join(paras)


def fetch_article_body(url: str) -> str:
    if not url or "news.google.com" in url:
        return ""
    try:
        r = requests.get(url, headers=HEADERS, timeout=12, allow_redirects=True)
        if r.status_code == 200 and r.text:
            return extract_paragraphs_from_html(r.text)
    except Exception as exc:
        print(f"Body fetch skipped ({url[:45]}): {exc}")
    return ""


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
                    "summary": desc[:280],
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
                    "summary": desc[:280],
                    "body": body,
                    "src": source_name,
                    "url": link,
                    "date": pub,
                })
    except Exception as exc:
        print(f"RSS skipped ({source_name} / {url[:50]}): {exc}")
    return items


def dedup_items(items, limit: int):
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
        if len(it.get("body") or "") < 220:
            fetched = fetch_article_body(it["url"])
            if fetched and len(fetched) > len(it.get("body") or ""):
                it["body"] = fetched
        if not it.get("body"):
            it["body"] = it.get("summary") or ""
    return items


def make_teaser_tr(summary: str) -> str:
    s = re.sub(r"\s+", " ", (summary or "").strip())
    if not s:
        return "Haberin tamamını okumak için dokun."
    if len(s) > 220:
        cut = s[:215].rsplit(" ", 1)[0].rstrip(" ,;:-")
        if not cut.endswith((".", "!", "?")):
            cut += "…"
        return cut
    if not s.endswith((".", "!", "?", "…")):
        s += "."
    return s


def translate_text_tr(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    try:
        r = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "auto", "tl": "tr", "dt": "t", "q": text},
            headers={"User-Agent": HEADERS["User-Agent"]},
            timeout=15,
        )
        r.raise_for_status()
        arr = r.json()
        if isinstance(arr, list) and arr and isinstance(arr[0], list):
            joined = "".join(seg[0] for seg in arr[0] if isinstance(seg, list) and seg and seg[0])
            if joined.strip():
                return joined.strip()
    except Exception:
        pass
    try:
        from deep_translator import GoogleTranslator
        out = GoogleTranslator(source="auto", target="tr").translate(text[:4500])
        if out and out.strip():
            return out.strip()
    except Exception:
        pass
    return text


def translate_body_paragraphs(body: str) -> str:
    if not body:
        return ""
    paras = [p.strip() for p in body.split("\n\n") if p.strip()]
    out = []
    for p in paras[:10]:
        out.append(translate_text_tr(p[:1400]))
        time.sleep(0.15)
    return "\n\n".join(x for x in out if x)


def translate_batch_tr(items):
    if not items:
        return []
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        try:
            out_all = []
            for start in range(0, len(items), 4):
                chunk = items[start:start + 4]
                prompt = (
                    "Aşağıdaki spor ve espor haberlerini Türk okurlar için akıcı ve doğal Türkçeye çevir.\n"
                    "- title: kısa, net Türkçe başlık.\n"
                    "- summary: 1-2 cümlelik kısa özet.\n"
                    "- body: haberin tam metnini paragraflar halinde (paragraflar arası \\n\\n ile) akıcı Türkçeye çevir.\n"
                    "Sadece JSON dizisi döndür: [{\"title\": \"...\", \"summary\": \"...\", \"body\": \"...\"}].\n\n"
                    + json.dumps(
                        [
                            {
                                "title": it["title"],
                                "summary": it["summary"],
                                "body": (it.get("body") or it["summary"])[:2400],
                                "source": it["src"],
                            }
                            for it in chunk
                        ],
                        ensure_ascii=False,
                    )
                )
                url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
                resp = requests.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.35},
                    },
                    timeout=50,
                )
                resp.raise_for_status()
                parsed = json.loads(resp.json()["candidates"][0]["content"]["parts"][0]["text"])
                if len(parsed) != len(chunk):
                    raise ValueError("Gemini output length mismatch")
                for i, it in enumerate(chunk):
                    t_tr = parsed[i]["title"].strip()
                    s_tr = parsed[i]["summary"].strip()
                    b_tr = (parsed[i].get("body") or s_tr).strip()
                    out_all.append([t_tr, s_tr, it["src"], it["url"], it["date"], b_tr])
            return out_all
        except Exception as exc:
            print(f"Gemini batch translate skipped, using fallback: {exc}")

    out = []
    for it in items:
        t_tr = translate_text_tr(it["title"])
        time.sleep(0.15)
        s_tr = translate_text_tr(it["summary"]) if it["summary"] else ""
        time.sleep(0.15)
        raw_body = it.get("body") or ""
        b_tr = translate_body_paragraphs(raw_body) if len(raw_body) > len(it["summary"]) + 40 else (s_tr or t_tr)
        out.append([t_tr, make_teaser_tr(s_tr), it["src"], it["url"], it["date"], b_tr])
    return out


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
    if not items:
        return fallback or []
    return [[it["title"], make_teaser_tr(it["summary"]), it["src"], it["url"], it["date"], it["body"]] for it in items]


def fetch_cs2_hltv_news(fallback):
    raw = fetch_rss("https://www.hltv.org/rss/news", "HLTV", limit=25)
    if not raw:
        return fallback or []
    scored = []
    for idx, it in enumerate(raw):
        blob = (it["title"] + " " + it["summary"]).lower()
        score = 0
        if any(t in blob for t in CS2_TOP_TEAMS):
            score += 3
        if any(k in blob for k in CS2_RESULT_KWS):
            score += 3
        if "prospects" in blob or "podcast" in blob:
            score -= 2
        scored.append((score, -idx, it))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    picked = enrich_bodies(dedup_items([x[2] for x in scored], limit=6))
    return translate_batch_tr(picked)


def fetch_f1_news(fallback):
    tr_items = enrich_bodies(dedup_items(fetch_rss("https://tr.motorsport.com/rss/f1/news/", "Motorsport Türkiye", limit=6), limit=4))
    en_raw = (
        fetch_rss("https://www.autosport.com/rss/f1/news/", "Autosport", limit=4)
        + fetch_rss("https://feeds.bbci.co.uk/sport/formula1/rss.xml", "BBC Sport F1", limit=4)
    )
    en_items = enrich_bodies(dedup_items(en_raw, limit=4))
    tr_ready = [
        [it["title"], make_teaser_tr(it["summary"]), it["src"], it["url"], it["date"], it["body"]]
        for it in tr_items
    ]
    en_ready = translate_batch_tr(en_items)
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
    if not picked:
        return fallback or []
    return translate_batch_tr(picked)


def main():
    existing = {}
    if os.path.exists("news-data.json"):
        try:
            with open("news-data.json", "r", encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = {}

    now_tr = datetime.now(TR_TZ)
    fb_news = fetch_fb_euroleague_news(existing.get("fb"))
    cs2_news = fetch_cs2_hltv_news(existing.get("cs2"))
    f1_news = fetch_f1_news(existing.get("f1"))
    football_news = fetch_football_news(existing.get("football"))

    payload = {
        "u": int(time.time() * 1000),
        "when": fmt_tr_full(now_tr),
        "fb": fb_news,
        "cs2": cs2_news,
        "f1": f1_news,
        "football": football_news,
    }

    with open("news-data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(
        f"Updated news-data.json: FB={len(fb_news)}, CS2={len(cs2_news)}, "
        f"F1={len(f1_news)}, Football={len(football_news)}"
    )


if __name__ == "__main__":
    main()
