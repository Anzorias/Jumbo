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


RANKS = {}


def field(value, key):
    """API bazı alanları sözlük, bazılarını düz sayı/metin olarak veriyor; ikisini de kabul et."""
    return value.get(key) if isinstance(value, dict) else value


def round_no(g):
    value = field(g.get("round"), "round") or g.get("roundNumber") or 0
    return int(value) if str(value).isdigit() else 0


def compute_ranks(games):
    """Oynanan normal sezon maçlarından sıralama (galibiyet oranı, sonra sayı farkı)."""
    table = {}
    for g in games:
        rnd = round_no(g)
        if not g.get("played") or rnd > 38:
            continue
        home, road = g.get("local") or {}, g.get("road") or {}
        for me, other in ((home, road), (road, home)):
            code = str((me.get("club") or {}).get("code") or "").upper().strip()
            diff = int(me.get("score") or 0) - int(other.get("score") or 0)
            w, n, d = table.get(code, (0, 0, 0))
            table[code] = (w + (diff > 0), n + 1, d + diff)
    order = sorted(table, key=lambda c: (-table[c][0] / table[c][1], -table[c][2]))
    return {code: i + 1 for i, code in enumerate(order)}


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

    RANKS.clear()
    RANKS.update(compute_ranks(all_games))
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
    return past, upcoming


def fetch_standings(season_code: str, latest_round: int, existing_standings):
    if latest_round <= 0:
        return existing_standings or []
    for rnd in (latest_round, max(1, latest_round - 1)):
        try:
            data = fetch_el_json(f"{season_code}/rounds/{rnd}/standings")
            groups = data.get("groups") or data.get("data") or []
            rows = []
            for grp in groups:
                for st in (grp.get("standings") or []):
                    club = st.get("club") or {}
                    code = str(club.get("code") or "").upper().strip()
                    name = clean_team_name(club.get("name") or club.get("abbreviatedName") or code, code)
                    pos = int(st.get("position") or len(rows) + 1)
                    gp = int(st.get("gamesPlayed") or 0)
                    w = int(st.get("gamesWon") or 0)
                    l = int(st.get("gamesLost") or 0)
                    diff = int(st.get("pointsDifference") or 0)
                    rows.append([pos, code, name, gp, w, l, diff])
            if rows:
                rows.sort(key=lambda x: x[0])
                return rows
        except Exception as exc:
            print(f"EuroLeague standings round {rnd} skipped: {exc}")
    return existing_standings or []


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


def fetch_football(old):
    """Fenerbahçe futbol (ESPN takım 436): Süper Lig + Şampiyonlar Ligi ve lig sırası."""
    head = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36"}

    def get(url):
        try:
            r = requests.get(url, headers=head, timeout=25)
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            print(f"Futbol atlandi: {url} {exc}")
            return {}

    def side(c):
        team, score = c.get("team") or {}, c.get("score")
        if isinstance(score, dict):
            score = score.get("displayValue", score.get("value"))
        logo = ((team.get("logos") or [{}])[0]).get("href") or f"https://a.espncdn.com/i/teamlogos/soccer/500/{team.get('id')}.png"
        return {"id": str(team.get("id")), "name": team.get("shortDisplayName") or team.get("displayName"), "logo": logo, "score": score}

    events = {}
    for league in ("tur.1", "uefa.champions"):
        for query in ("", "?fixture=true"):
            data = get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/teams/436/schedule{query}")
            for e in data.get("events") or []:
                comp = (e.get("competitions") or [{}])[0]
                teams = {c.get("homeAway"): side(c) for c in comp.get("competitors") or []}
                if "home" not in teams or "away" not in teams:
                    continue
                status = (comp.get("status") or e.get("status") or {}).get("type") or {}
                events[e.get("id")] = {"lg": league, "date": e.get("date"), "done": bool(status.get("completed")),
                                       "timed": e.get("timeValid", True), **teams}
    ranks = {}
    table = get("https://site.api.espn.com/apis/v2/sports/soccer/tur.1/standings")
    for entry in (((table.get("children") or [{}])[0].get("standings") or {}).get("entries") or []):
        for stat in entry.get("stats") or []:
            if stat.get("name") == "rank":
                ranks[str(entry["team"]["id"])] = int(stat.get("value") or 0)
    print(f"Futbol: {len(events)} mac, {len(ranks)} takimlik tablo")
    if not events:
        return old or {}
    return {"ranks": ranks or (old or {}).get("ranks", {}), "events": sorted(events.values(), key=lambda x: x["date"])}


def main():
    existing = {}
    if os.path.exists("fenerbahce-data.json"):
        try:
            with open("fenerbahce-data.json", "r", encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = {}

    now_tr = datetime.now(TR_TZ)
    season_code = current_season_code(now_tr)
    logos = fetch_clubs(season_code, existing.get("logos"))

    def save_football_only():
        existing["football"] = fetch_football(existing.get("football"))
        with open("fenerbahce-data.json", "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)

    try:
        past, upcoming = fetch_fb_games(season_code, logos)
    except Exception as exc:
        print(f"EuroLeague games fetch failed, preserving existing data: {exc}")
        traceback.print_exc()  # hangi satırda patladığı kayıtta görünsün
        save_football_only()
        return

    if not past and not upcoming:
        print("No EuroLeague games returned, preserving existing fenerbahce-data.json.")
        save_football_only()
        return

    latest_round = max([int(g["round"]) for g in past if str(g.get("round", "")).isdigit()] or [0])
    standings = fetch_standings(season_code, latest_round, existing.get("standings"))
    w, l, streak = compute_record(past)

    payload = {
        "u": int(time.time() * 1000),
        "when": fmt_tr_full(now_tr),
        "season": season_code,
        "team": "Fenerbahçe Beko",
        "record": f"{w}-{l}",
        "streak": streak,
        "past": past,
        "upcoming": upcoming,
        "standings": standings,
        "ranks": RANKS,
        "football": fetch_football(existing.get("football")),
        "logos": logos,
    }

    with open("fenerbahce-data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(
        f"Updated fenerbahce-data.json ({season_code}): "
        f"{len(past)} past, {len(upcoming)} upcoming, record {w}-{l} ({streak}), "
        f"{len(standings)} standings rows."
    )


if __name__ == "__main__":
    main()
