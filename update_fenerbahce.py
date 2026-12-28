import json
import os
import time
import traceback
from datetime import datetime, timedelta, timezone

import requests

try:
    from zoneinfo import ZoneInfo
    TR_TZ = ZoneInfo("Europe/Istanbul")
except Exception:
    TR_TZ = timezone(timedelta(hours=3))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}

AY = [
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
]
GUN = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

BASE_URLS = [
    "https://api-live.euroleague.net/v2/competitions/E/seasons",
    "https://feeds.incrowdsports.com/provider/euroleague-feeds/v2/competitions/E/seasons",
]

FB_CODES = {"ULK", "FBB", "FEN"}


def fmt_tr_full(dt: datetime) -> str:
    return f"{dt.day} {AY[dt.month - 1]} {dt.year} {GUN[dt.weekday()]}"


def current_season_code(now_tr: datetime) -> str:
    # EuroLeague season E2026 runs Oct 2026 – May 2027
    yr = now_tr.year if now_tr.month >= 8 else now_tr.year - 1
    return f"E{yr}"


def fetch_el_json(path: str, params=None):
    last_err = None
    for base in BASE_URLS:
        url = f"{base}/{path.lstrip('/')}"
        for attempt in range(2):
            try:
                r = requests.get(url, params=params, headers=HEADERS, timeout=25)
                r.raise_for_status()
                return r.json()
            except Exception as exc:
                last_err = exc
                time.sleep(1.5)
    raise last_err


def is_fb_team(code: str, name: str) -> bool:
    c = str(code or "").upper().strip()
    n = str(name or "").lower()
    return c in FB_CODES or "fenerbah" in n


def clean_team_name(name: str, code: str) -> str:
    n = str(name or "").strip()
    if is_fb_team(code, n):
        return "Fenerbahçe Beko"
    return n or code


def fetch_clubs(season_code: str, existing_logos: dict):
    logos = dict(existing_logos or {})
    try:
        data = fetch_el_json(f"{season_code}/clubs", params={"limit": 50})
        for c in (data.get("data") or []):
            code = str(c.get("code") or "").upper().strip()
            imgs = c.get("images") or {}
            crest = imgs.get("crest") or imgs.get("logo") or ""
            if code and crest:
                logos[code] = crest
    except Exception as exc:
        print(f"EuroLeague clubs fetch skipped: {exc}")
    return logos


def field(value, key):
    """API bazı alanları sözlük, bazılarını düz sayı/metin olarak veriyor; ikisini de kabul et."""
    return value.get(key) if isinstance(value, dict) else value


def round_no(g):
    value = field(g.get("round"), "round") or g.get("roundNumber") or 0
    return int(value) if str(value).isdigit() else 0


def integer(value):
    try:
        return int(float(value)) if value is not None else None
    except (TypeError, ValueError):
        return None


def regular_game(game):
    phase = str(field(game.get("phaseType"), "code") or "").upper()
    return (not phase or phase == "RS") and round_no(game) <= 38


def compute_el_table(games, logos):
    """Resmi tablo henüz güncellenmediyse tüm tamamlanan normal sezon maçlarından hesapla."""
    table = {}
    for g in games:
        if not regular_game(g):
            continue
        home, road = g.get("local") or {}, g.get("road") or {}
        for me, other in ((home, road), (road, home)):
            club = me.get("club") or {}
            code = str(club.get("code") or "").upper().strip()
            if not code:
                continue
            name = clean_team_name(club.get("abbreviatedName") or club.get("name"), code)
            crest = (club.get("images") or {}).get("crest")
            if crest:
                logos[code] = crest
            row = table.setdefault(code, [name, 0, 0, 0])
            a, b = integer(me.get("score")), integer(other.get("score"))
            if not g.get("played") or a is None or b is None or a == b:
                continue
            row[1] += 1
            row[2] += int(a > b)
            row[3] += a - b
    order = sorted(table, key=lambda c: (-(table[c][2] / table[c][1] if table[c][1] else 0), -table[c][3], c))
    return [[i, code, table[code][0], table[code][1], table[code][2], table[code][1]-table[code][2], table[code][3]]
            for i, code in enumerate(order, 1)]


def fetch_fb_games(season_code: str, logos: dict):
    all_games = []
    offset = 0
    limit = 100
    while True:
        data = fetch_el_json(f"{season_code}/games", params={"limit": limit, "offset": offset})
        batch = data.get("data") or []
        if not batch:
            break
        all_games.extend(batch)
        total = int(data.get("total") or len(all_games))
        offset += len(batch)
        if offset >= total or len(batch) < limit:
            break

    computed = compute_el_table(all_games, logos)
    latest_round = max((round_no(g) for g in all_games if g.get("played") and regular_game(g)), default=0)
    past = []
    upcoming = []
    for g in all_games:
        loc = g.get("local") or {}
        road = g.get("road") or {}
        lc = loc.get("club") or {}
        rc = road.get("club") or {}
        h_code = str(lc.get("code") or "").upper().strip()
        a_code = str(rc.get("code") or "").upper().strip()
        h_name = clean_team_name(lc.get("name") or lc.get("abbreviatedName") or h_code, h_code)
        a_name = clean_team_name(rc.get("name") or rc.get("abbreviatedName") or a_code, a_code)

        if not (is_fb_team(h_code, h_name) or is_fb_team(a_code, a_name)):
            continue

        for code, club in ((h_code, lc), (a_code, rc)):
            crest = ((club.get("images") or {}).get("crest") or "").strip()
            if code and crest and code not in logos:
                logos[code] = crest

        raw_dt = str(g.get("utcDate") or g.get("date") or "").strip()
        if not raw_dt:
            continue
        try:
            dt_tr = datetime.fromisoformat(raw_dt.replace("Z", "+00:00")).astimezone(TR_TZ)
        except Exception:
            continue

        d_iso = dt_tr.strftime("%Y-%m-%d")
        hhmm = dt_tr.strftime("%H:%M")
        rnd = round_no(g) or ""
        venue = str(field(g.get("venue"), "name") or "").strip()
        played = bool(g.get("played"))
        h_score = loc.get("score")
        a_score = road.get("score")

        if played and h_score is not None and a_score is not None:
            past.append({
                "date": d_iso,
                "time": hhmm,
                "round": rnd,
                "gameCode": g.get("gameCode"),
                "season": season_code,
                "phase": str(field(g.get("phaseType"), "code") or ""),
                "away": a_code,
                "awayName": a_name,
                "home": h_code,
                "homeName": h_name,
                "awayScore": int(a_score),
                "homeScore": int(h_score),
                "venue": venue,
            })
        else:
            upcoming.append({
                "date": d_iso,
                "time": hhmm,
                "round": rnd,
                "gameCode": g.get("gameCode"),
                "season": season_code,
                "phase": str(field(g.get("phaseType"), "code") or ""),
                "away": a_code,
                "awayName": a_name,
                "home": h_code,
                "homeName": h_name,
                "venue": venue,
                "tv": "S Sport",
            })

    past.sort(key=lambda x: (x["date"], x["time"]), reverse=True)
    upcoming.sort(key=lambda x: (x["date"], x["time"]))
    return past, upcoming, computed, latest_round


def parse_el_standings(data, logos):
    # Güncel API doğrudan grup listesi ve st["data"] içinde sayısal alanlar döndürüyor.
    groups = data if isinstance(data, list) else (data.get("groups") or data.get("data") or [])
    if isinstance(groups, dict):
        groups = [groups]
    candidates = []
    for grp in groups:
        phase = str((grp.get("group") or {}).get("phaseTypeCode") or "").upper()
        if phase and phase != "RS":
            continue
        rows = []
        for st in grp.get("standings") or []:
            club = st.get("club") or {}
            code = str(club.get("code") or "").upper().strip()
            stats = st.get("data") or st
            pos, gp, w, l = (integer(stats.get(k)) for k in ("position", "gamesPlayed", "gamesWon", "gamesLost"))
            pf, pa = integer(stats.get("pointsFavour")), integer(stats.get("pointsAgainst"))
            diff = integer(stats.get("pointsDifference"))
            if diff is None and pf is not None and pa is not None:
                diff = pf-pa
            if not code or not pos or None in (gp,w,l,diff) or gp != w + l:
                continue
            name = clean_team_name(club.get("abbreviatedName") or club.get("name"), code)
            crest = (club.get("images") or {}).get("crest")
            if crest:
                logos[code] = crest
            rows.append([pos, code, name, gp, w, l, diff])
        if rows and len({r[1] for r in rows}) == len(rows):
            candidates.append(sorted(rows, key=lambda r:r[0]))
    return max(candidates, key=len, default=[])


def fetch_standings(season_code, latest_round, computed, logos):
    expected = {r[1]:(r[3], r[4], r[5]) for r in computed}
    if latest_round > 0:
        try:
            rows = parse_el_standings(fetch_el_json(f"{season_code}/rounds/{latest_round}/standings"), logos)
            actual = {r[1]:(r[3], r[4], r[5]) for r in rows}
            # API geriden gelirse tamamlanan maçlardan türetilmiş geçici tablo kullanılır.
            if rows and len(rows) >= 10 and (not expected or actual == expected):
                return rows, "official"
        except Exception as exc:
            print(f"EuroLeague standings round {latest_round} skipped: {exc}")
    return computed, "computed"


def compute_record(past_games):
    w = l = 0
    streak_ch = ""
    streak_n = 0
    for idx, g in enumerate(past_games):
        fb_home = is_fb_team(g["home"], g["homeName"])
        fb_pts = g["homeScore"] if fb_home else g["awayScore"]
        opp_pts = g["awayScore"] if fb_home else g["homeScore"]
        won = fb_pts > opp_pts
        if won:
            w += 1
        else:
            l += 1
        ch = "G" if won else "M"
        if idx == 0:
            streak_ch = ch
            streak_n = 1
        elif ch == streak_ch and streak_n == idx:
            streak_n += 1
    return w, l, f"{streak_ch}{streak_n}" if streak_ch else "-"


def parse_football_standings(data, league):
    """ESPN lig tablosunun tüm takımlarını, sağlayıcı sırasını koruyarak normalize et."""
    candidates = []
    def stat(stats, *names):
        for name in names:
            s = stats.get(name.lower())
            if s is not None:
                v = integer(s.get("value"))
                if v is None:
                    v = integer(s.get("displayValue"))
                if v is not None:
                    return v
        return None

    def visit(node):
        if not isinstance(node, dict):
            return
        block = node.get("standings") or {}
        entries = block.get("entries") or [] if isinstance(block,dict) else []
        if entries:
            rows = []
            for i, entry in enumerate(entries, 1):
                team = entry.get("team") or {}
                tid = str(team.get("id") or "")
                name = team.get("shortDisplayName") or team.get("displayName") or team.get("name")
                if not tid or not name:
                    continue
                stats = {str(s.get("name") or "").lower():s for s in entry.get("stats") or [] if isinstance(s,dict)}
                w = stat(stats,"wins","gamesWon")
                d = stat(stats,"ties","draws","gamesTied","gamesDrawn")
                l = stat(stats,"losses","gamesLost")
                gp = stat(stats,"gamesPlayed","played","games")
                if gp is None and None not in (w,d,l):
                    gp = w+d+l
                gf = stat(stats,"pointsFor","goalsFor","goalsScored")
                ga = stat(stats,"pointsAgainst","goalsAgainst","goalsConceded")
                gd = stat(stats,"pointDifferential","pointsDifferential","goalDifference","goalsDifference","differential")
                if gd is None and gf is not None and ga is not None:
                    gd = gf-ga
                pts = stat(stats,"points","leaguePoints")
                rank = stat(stats,"rank","position") or i
                logo = ((team.get("logos") or [{}])[0]).get("href") or f"https://a.espncdn.com/i/teamlogos/soccer/500/{tid}.png"
                rows.append({"rank":rank,"id":tid,"name":"Fenerbahçe" if tid=="436" else name,"logo":logo,
                             "played":gp,"won":w,"drawn":d,"lost":l,"gf":gf,"ga":ga,"diff":gd,"points":pts})
            # Grup aşaması/küçük eleme tabloları yerine gerçek lig tablosunu seç.
            minimum = 24 if league == "uefa.champions" else 12
            if len(rows)>=minimum and len({r["id"] for r in rows})==len(rows) and all(r["points"] is not None and r["played"] is not None for r in rows):
                candidates.append(sorted(rows,key=lambda r:r["rank"]))
        for child in node.get("children") or []:
            visit(child)

    visit(data)
    return max(candidates,key=len,default=[])


def fetch_football(old):
    """Süper Lig ve Şampiyonlar Ligi fikstürü + ayrı tam puan tabloları."""
    old = old or {}
    head = {"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36"}
    def get(url):
        try:
            r = requests.get(url,headers=head,timeout=25)
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            print(f"Futbol atlandi: {url} {exc}")
            return {}

    def side(c):
        team,score = c.get("team") or {}, c.get("score")
        if isinstance(score,dict):
            score = score.get("displayValue",score.get("value"))
        logo = ((team.get("logos") or [{}])[0]).get("href") or f"https://a.espncdn.com/i/teamlogos/soccer/500/{team.get('id')}.png"
        return {"id":str(team.get("id")),"name":team.get("shortDisplayName") or team.get("displayName"),"logo":logo,"score":score}

    events, tables = [], dict(old.get("tables") or {})
    for league in ("tur.1","uefa.champions"):
        league_events = {}
        for query in ("","?fixture=true"):
            data = get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/teams/436/schedule{query}")
            for e in data.get("events") or []:
                comp = (e.get("competitions") or [{}])[0]
                teams = {c.get("homeAway"):side(c) for c in comp.get("competitors") or []}
                if "home" not in teams or "away" not in teams or not e.get("date"):
                    continue
                status = (comp.get("status") or e.get("status") or {}).get("type") or {}
                league_events[e.get("id")] = {"id":str(e.get("id") or ""),"lg":league,"date":e.get("date"),"done":bool(status.get("completed")),"timed":e.get("timeValid",True),**teams}
        events.extend(league_events.values())
        if not league_events:
            events.extend(e for e in old.get("events",[]) if e.get("lg")==league)
        raw = get(f"https://site.api.espn.com/apis/v2/sports/soccer/{league}/standings")
        try:
            rows = parse_football_standings(raw,league)
        except Exception as exc:
            print(f"Futbol {league} tablosu islenemedi: {exc}")
            rows = []
        if rows:
            previous = tables.get(league) or {}
            tables[league] = {"rows":rows,"updated":previous.get("updated") if rows==previous.get("rows") and previous.get("updated") else int(time.time()*1000)}
        print(f"Futbol {league}: {len(league_events)} mac, {len(rows)} takimlik tablo")
    ranks = {r["id"]:r["rank"] for r in (tables.get("tur.1") or {}).get("rows",[])} or old.get("ranks",{})
    return {"ranks":ranks,"events":sorted(events,key=lambda e:e["date"]),"tables":tables}


def save_payload(existing, payload, now):
    # Her 30 dakika kontrol edilir fakat değişiklik yoksa yeni commit oluşturulmaz.
    comparable = lambda d:{k:v for k,v in d.items() if k not in ("u","when")}
    if comparable(existing)==comparable(payload):
        print("Veri değişmedi; dosya korunuyor.")
        return
    payload["u"] = int(time.time()*1000)
    payload["when"] = fmt_tr_full(now)
    with open("fenerbahce-data.json","w",encoding="utf-8") as f:
        json.dump(payload,f,ensure_ascii=False,indent=2)
        f.write("\n")


def main():
    existing = {}
    if os.path.exists("fenerbahce-data.json"):
        try:
            with open("fenerbahce-data.json","r",encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = {}
    now_tr = datetime.now(TR_TZ)
    season_code = current_season_code(now_tr)
    payload = dict(existing)
    try:
        payload["football"] = fetch_football(existing.get("football"))
    except Exception as exc:
        print(f"Futbol fetch failed, preserving previous data: {exc}")
    logos = fetch_clubs(season_code,existing.get("logos"))
    try:
        past,upcoming,computed,latest_round = fetch_fb_games(season_code,logos)
        if not past and not upcoming:
            raise RuntimeError("No EuroLeague games returned")
        standings,source = fetch_standings(season_code,latest_round,computed,logos)
        if standings:
            changed = standings != existing.get("standings") or source != existing.get("standingsSource") or season_code != existing.get("season")
            payload["standings"] = standings
            payload["standingsSource"] = source
            payload["standingsUpdated"] = int(time.time()*1000) if changed or not existing.get("standingsUpdated") else existing["standingsUpdated"]
            payload["ranks"] = {r[1]:r[0] for r in standings}
        w,l,streak = compute_record(past)
        payload.update({"season":season_code,"team":"Fenerbahçe Beko","record":f"{w}-{l}","streak":streak,"past":past,"upcoming":upcoming,"logos":logos})
        print(f"EuroLeague: {len(past)} past, {len(upcoming)} upcoming, {len(standings)} standings rows ({source})")
    except Exception as exc:
        print(f"EuroLeague fetch failed, preserving previous data: {exc}")
        traceback.print_exc()
    save_payload(existing,payload,now_tr)


if __name__ == "__main__":
    main()
