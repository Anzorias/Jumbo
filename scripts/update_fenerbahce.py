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


def fetch_all_el_games(season_code: str):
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

    return all_games


def fetch_fb_games(season_code: str, logos: dict):
    all_games = fetch_all_el_games(season_code)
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
        print(f"Futbol {league}: {len(league_events)} mac")
    ranks = {r["id"]:r["rank"] for r in (tables.get("tur.1") or {}).get("rows",[])} or old.get("ranks",{})
    return {"ranks":ranks,"events":sorted(events,key=lambda e:e["date"]),"tables":tables}


# Match-center snapshots are supplementary; never erase a successful previous snapshot on source failure.
def finished_euro_periods(raw, game):
    """Normalize the official header's cumulative or period scores; never guess missing values."""
    import re
    if not isinstance(raw, dict) or any(str(raw.get("CodeTeam"+side) or "").strip().upper() != str(game.get(team) or "").upper() for side,team in (("A","home"),("B","away"))):
        return None
    minutes = integer(str(raw.get("GameTime") or "").split(":")[0]) or 0
    quarter = str(raw.get("Quarter") or "")
    match = re.search(r"[0-9]+", quarter)
    overtime = minutes > 40 or bool(match and int(match[0]) > 4) or bool(re.search(r"OT|EXTRA", quarter, re.I))
    def convert(side, total):
        q = [integer(raw.get(f"ScoreQuarter{i}{side}")) for i in range(1,5)]
        if total is None or any(x is None or x < 0 for x in q):
            return None
        monotonic = all(q[i]>=q[i-1] for i in range(1,4))
        cumulative = [q[0]]+[q[i]-q[i-1] for i in range(1,4)]
        if overtime and monotonic and q[-1] <= total:
            return cumulative+[total-q[-1]]
        if sum(q)==total:
            return q
        if monotonic and q[-1]==total:
            return cumulative
        return None
    scores = [integer(raw.get("ScoreB")), integer(raw.get("ScoreA"))]
    expected=[integer(game.get("awayScore")),integer(game.get("homeScore"))]
    if scores!=expected or None in scores:
        return None
    out=[convert(side,n) for side,n in zip(("B","A"),scores)]
    return out if all(out) and len(out[0])==len(out[1]) else None


def refresh_euro_periods(payload):
    """Fetch only recent completed games that have no validated period breakdown."""
    import re
    saved=payload.get("euroQuarters") or {}
    result={}
    for game in (payload.get("past") or [])[:4]:
        season=str(game.get("season") or payload.get("season") or "")
        gid=str(game.get("gameCode") or "")
        if not re.fullmatch(r"E[0-9]{4}",season) or not re.fullmatch(r"[0-9]+",gid):
            continue
        key=season+"|"+gid
        old=saved.get(key)
        totals=[integer(game.get("awayScore")),integer(game.get("homeScore"))]
        if isinstance(old,list) and len(old)==2 and all(isinstance(q,list) and 4<=len(q)<=8 and all(isinstance(v,int) and v>=0 for v in q) and sum(q)==total for q,total in zip(old,totals)) and len(old[0])==len(old[1]):
            result[key]=old
            continue
        try:
            response=requests.get(f"https://live.euroleague.net/api/Header?gamecode={gid}&seasoncode={season}", headers=HEADERS,timeout=8)
            response.raise_for_status()
            q=finished_euro_periods(response.json(),game)
            if q:
                result[key]=q
        except (ValueError,requests.RequestException,TypeError,AttributeError) as exc:
            print(f"EuroLeague periods {key}: {exc}")
    return result


def player_box_complete(raw, kind):
    """A finalized match should actually include individual stats for both teams."""
    if kind == "e":
        teams=raw.get("Stats") or raw.get("stats") or []
        return sum(any(isinstance(p,dict) and any(p.get(k) is not None for k in ("Points","points","Minutes","minutes","TotalRebounds","FieldGoalsMade2","PTS","MIN")) for p in (t.get("PlayersStats") or t.get("playersStats") or t.get("Players") or t.get("players") or [])) for t in teams if isinstance(t,dict))>=2
    ids=set()
    for t in (raw.get("rosters") or []):
        if not isinstance(t,dict): continue
        team_id=str((t.get("team") or {}).get("id") or t.get("teamId") or "")
        if team_id and any(isinstance(p,dict) and (p.get("statistics") or p.get("stats")) for p in (t.get("roster") or [])):
            ids.add(team_id)
    for t in ((raw.get("boxscore") or {}).get("players") or []):
        if not isinstance(t,dict): continue
        team_id=str((t.get("team") or {}).get("id") or "")
        if team_id and any(isinstance(g,dict) and any(isinstance(a,dict) and a.get("stats") for a in (g.get("athletes") or [])) for g in (t.get("statistics") or [])):
            ids.add(team_id)
    return len(ids)>=2


def refresh_match_details(payload, now):
    import re
    saved = dict(payload.get("matchDetails") or {})
    candidates = []
    for g in (payload.get("football") or {}).get("events", []):
        if g.get("lg") not in ("tur.1", "uefa.champions") or not re.fullmatch(r"\d+", str(g.get("id", ""))):
            continue
        candidates.append(("f", g["lg"], str(g["id"]), g.get("date"), bool(g.get("done")), g))
    for done, games in ((True, payload.get("past", [])), (False, payload.get("upcoming", []))):
        for g in games:
            season = str(g.get("season") or payload.get("season") or "")
            if not re.fullmatch(r"E\d{4}", season) or not re.fullmatch(r"\d+", str(g.get("gameCode", ""))):
                continue
            candidates.append(("e", season, str(g["gameCode"]), str(g.get("date"))+"T"+str(g.get("time"))+":00+03:00", done, g))
    chosen = []
    for kind in ("f", "e"):
        past, near = [], []
        for c in candidates:
            if c[0] != kind:
                continue
            try:
                dt = datetime.fromisoformat(str(c[3]).replace("Z", "+00:00"))
                if not dt.tzinfo:
                    continue
                age = (now-dt).total_seconds()
            except (ValueError, TypeError):
                continue
            if c[4]:
                past.append((dt, c))
            elif -90*60 <= age <= 5*3600:
                near.append(c)
        chosen += near[:2] + [c for _, c in sorted(past, key=lambda v:v[0], reverse=True)[:4]]
    result = {}
    stamp = int(now.timestamp()*1000)
    for kind, league, gid, date, done, game in chosen:
        key = "|".join((kind, league, gid))
        old = saved.get(key)
        if isinstance(old, dict) and old.get("raw"):
            result[key] = old
        # Retain already finalized box scores; retry incomplete responses in later existing scheduled runs.
        if old and old.get("final") and player_box_complete(old.get("raw") or {},kind):
            continue
        if old and not done and stamp-int(old.get("at", 0)) < 15*60*1000:
            continue
        url = (f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/summary?event={gid}" if kind=="f"
               else f"https://live.euroleague.net/api/Boxscore?gamecode={gid}&seasoncode={league}")
        try:
            response=requests.get(url, headers=HEADERS, timeout=9)
            response.raise_for_status()
            raw=response.json()
            if not isinstance(raw, dict):
                continue
            if kind=="f":
                header=raw.get("header") or {}
                if header.get("id") and str(header["id"])!=gid:
                    continue
                roster=raw.get("rosters") or []
                bs=raw.get("boxscore") or {}
                if not any(x.get("roster") for x in roster if isinstance(x,dict)) and not any(x.get("statistics") for x in bs.get("teams",[]) if isinstance(x,dict)):
                    continue
                mini={k:raw[k] for k in ("header","rosters","boxscore","gameInfo","injuries","keyEvents") if k in raw}
                if "keyEvents" not in mini and isinstance(raw.get("commentary"),list):
                    mini["commentary"]=[x for x in raw["commentary"] if isinstance(x,dict) and any(x.get(k) for k in ("scoringPlay","yellowCard","redCard","substitution"))]
            else:
                stats=raw.get("Stats") or raw.get("stats") or []
                if not isinstance(stats,list) or not any(isinstance(x,dict) and (x.get("PlayersStats") or x.get("playersStats") or x.get("Players") or x.get("players")) for x in stats):
                    continue
                mini={k:raw[k] for k in ("Stats","stats","ByQuarter","EndOfQuarter") if k in raw}
            # Do not write new timestamps into static snapshots if data is unchanged.
            final=bool(done) and player_box_complete(mini,kind)
            if old and player_box_complete(old.get("raw") or {},kind) and not player_box_complete(mini,kind):
                continue
            if old and old.get("raw")==mini and bool(old.get("final"))==final:
                continue
            result[key]={"at":stamp,"final":final,"raw":mini}
            print(f"Match center: {key} stored")
        except (ValueError, requests.RequestException, TypeError, AttributeError) as exc:
            print(f"Match center: {key} unavailable ({exc})")
    return result


def save_payload(existing, payload, now):
    # Her 30 dakika kontrol edilir fakat değişiklik yoksa yeni commit oluşturulmaz.
    comparable = lambda d:{k:v for k,v in d.items() if k not in ("u","when")}
    if comparable(existing)==comparable(payload):
        print("Veri değişmedi; dosya korunuyor.")
        return
    payload["u"] = int(time.time()*1000)
    payload["when"] = fmt_tr_full(now)
    with open("fenerbahce-data.json.tmp", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace("fenerbahce-data.json.tmp", "fenerbahce-data.json")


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
        w,l,streak = compute_record(past)
        payload.update({"season":season_code,"team":"Fenerbahçe Beko","record":f"{w}-{l}","streak":streak,"past":past,"upcoming":upcoming,"logos":logos})
        print(f"EuroLeague: {len(past)} past, {len(upcoming)} upcoming, fikstur/sonuclar")
    except Exception as exc:
        print(f"EuroLeague fetch failed, preserving previous data: {exc}")
        traceback.print_exc()
    try:
        payload["matchDetails"] = refresh_match_details(payload,now_tr)
    except Exception as exc:
        print(f"Match center refresh skipped: {exc}")
    try:
        payload["euroQuarters"] = refresh_euro_periods(payload)
    except Exception as exc:
        print(f"EuroLeague periods refresh skipped: {exc}")
    save_payload(existing,payload,now_tr)


if __name__ == "__main__":
    main()
