import json
import os
import re
import requests

UPSTREAM_HTML_URLS = [
    "https://djuliann.github.io/Gunluk-NBA-Guncelleme/index.html",
    "https://raw.githubusercontent.com/djuliann/Gunluk-NBA-Guncelleme/main/index.html",
]
UPSTREAM_DATA_URLS = [
    "https://djuliann.github.io/Gunluk-NBA-Guncelleme/nba-data.json",
    "https://raw.githubusercontent.com/djuliann/Gunluk-NBA-Guncelleme/main/nba-data.json",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; JumboSyncBot/1.0)",
    "Cache-Control": "no-cache",
}


def fetch_first(urls, as_json=False):
    for url in urls:
        try:
            r = requests.get(url, headers=HEADERS, timeout=20)
            if r.status_code == 200 and r.text.strip():
                return r.json() if as_json else r.text
        except Exception as exc:
            print(f"Upstream fetch skipped ({url}): {exc}")
    return None


def patch_upstream_html(raw_html: str) -> str:
    html_out = raw_html

    # 1) Add Jumbo iOS/PWA title meta if missing
    if "apple-mobile-web-app-title" not in html_out:
        html_out = re.sub(
            r"(<meta\s+name=[\"']theme-color[\"'])",
            '<meta name="apple-mobile-web-app-title" content="Jumbo">\n\\1',
            html_out,
            count=1,
            flags=re.I,
        )

    # 2) Use Jumbo's icon versions if present
    html_out = html_out.replace('href="icon.svg"', 'href="icon.svg?v=2"')
    html_out = re.sub(
        r'<link\s+rel="apple-touch-icon"\s+href="icon\.svg(?:\?v=2)?"\s*/?>',
        '<link rel="apple-touch-icon" href="icon-192.png?v=2">',
        html_out,
        flags=re.I,
    )

    # 3) Inject "‹ Jumbo" back button right after <body>
    back_link = '<a href="./" style="display:block;padding:12px 16px;color:inherit;font-weight:700;text-decoration:none">‹ Jumbo</a>'
    if "‹ Jumbo" not in html_out:
        html_out = re.sub(
            r"(<body[^>]*>)",
            r"\1" + back_link,
            html_out,
            count=1,
            flags=re.I,
        )

    # 4) Jumbo'dan gelen ?m=SAS-NYK bağlantısı: maçı sıra numarasıyla değil takımlarla bul
    if "JUMBO_M" not in html_out:
        html_out = re.sub(r"\blet\s+gm\s*=[^\n]*",
                          "let gm = null; let JUMBO_M = new URLSearchParams(location.search).get('m');", html_out, count=1)
        html_out = re.sub(r"([ \t]*)(const g = \(gm !== null && n\.prev\))",
                          lambda m: m[1] + "if (JUMBO_M && n.prev) { const i = n.prev.findIndex(p => p[0] + '-' + p[1] === JUMBO_M); gm = i < 0 ? null : i; }\n" + m[1] + m[2],
                          html_out, count=1)
        html_out = re.sub(r"([ \t]*)(const nextGm = t\.dataset\.gm)", lambda m: m[1] + "JUMBO_M = null;\n" + m[1] + m[2], html_out, count=1)

    # 5) Point nba.html data fetch directly to friend's live nba-data.json so updates appear instantly
    html_out = html_out.replace("'./nba-data.json?t='", "'https://djuliann.github.io/Gunluk-NBA-Guncelleme/nba-data.json?t='")
    html_out = html_out.replace('"./nba-data.json?t="', '"https://djuliann.github.io/Gunluk-NBA-Guncelleme/nba-data.json?t="')

    return html_out


def sync_html():
    raw = fetch_first(UPSTREAM_HTML_URLS, as_json=False)
    if not raw or "</html>" not in raw[-500:].lower():  # yarım dosyayı alma
        print("Upstream nba.html not fetched; keeping existing nba.html.")
        return False

    patched = patch_upstream_html(raw)
    old = ""
    if os.path.exists("nba.html"):
        with open("nba.html", "r", encoding="utf-8") as f:
            old = f.read()

    if patched != old:
        with open("nba.html", "w", encoding="utf-8") as f:
            f.write(patched)
        print(f"Synced nba.html from djuliann/Gunluk-NBA-Guncelleme ({len(patched)} bytes).")
        return True
    print("nba.html is already up to date with upstream.")
    return False


def sync_data():
    upstream = fetch_first(UPSTREAM_DATA_URLS, as_json=True)
    if not isinstance(upstream, dict) or not upstream:
        print("Upstream nba-data.json not fetched; keeping local nba-data.json.")
        return False

    local = {}
    if os.path.exists("nba-data.json"):
        try:
            with open("nba-data.json", "r", encoding="utf-8") as f:
                local = json.load(f)
        except Exception:
            local = {}

    # Start from upstream so ANY new fields added by your friend automatically appear in Jumbo's nba.html
    merged = dict(upstream)

    # Keep local core data if local is strictly newer, while still adopting any brand-new keys from upstream
    local_u = int(local.get("u") or 0)
    up_u = int(upstream.get("u") or 0)
    if local_u > up_u and local.get("prev"):
        for k, v in local.items():
            if k not in ("ssportCal", "f1Cal", "news") and v:
                merged[k] = v

    # Always preserve Jumbo-exclusive features: S Sport monthly calendar, F1 calendar, and full-length English NBA news
    if local.get("ssportCal"):
        merged["ssportCal"] = local["ssportCal"]
    if local.get("f1Cal"):
        merged["f1Cal"] = local["f1Cal"]
    if local.get("news"):
        # Prefer local news when it contains full article bodies (6-element items)
        has_full_body = any(isinstance(x, list) and len(x) >= 6 and len(str(x[5])) > 200 for x in local["news"])
        if has_full_body or not merged.get("news"):
            merged["news"] = local["news"]

    with open("nba-data.json", "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
        f.write("\n")

    new_keys = sorted(set(upstream.keys()) - set(local.keys()))
    print(f"Merged upstream nba-data.json (upstream_u={up_u}, local_u={local_u}, new_keys={new_keys}).")
    return True


def main():
    sync_html()
    sync_data()


if __name__ == "__main__":
    main()
