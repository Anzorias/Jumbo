import html
import json
import os
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import requests

try:
    from zoneinfo import ZoneInfo
    TR_TZ = ZoneInfo("Europe/Istanbul")
except Exception:
    TR_TZ = timezone(timedelta(hours=3))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.espn.com/",
    "Origin": "https://www.espn.com/",
}

HTML_HEADERS = {
    "User-Agent": HEADERS["User-Agent"],
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}

RSS_HEADERS = {
    "User-Agent": HEADERS["User-Agent"],
    "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

AY = [
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
]
AY_SHORT = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
GUN = [
    "Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar",
]

ESPN_TO_TN = {
    "GS": "GSW",
    "NY": "NYK",
    "NO": "NOP",
    "SA": "SAS",
    "UTAH": "UTA",
    "UTH": "UTA",
    "WSH": "WAS",
    "PHO": "PHX",
    "BRK": "BKN",
    "CHO": "CHA",
}

DEFAULT_ESPN_TIDS = {
    "ATL": "1", "BOS": "2", "NOP": "3", "CHI": "4", "CLE": "5",
    "DAL": "6", "DEN": "7", "DET": "8", "GSW": "9", "HOU": "10",
    "IND": "11", "LAC": "12", "LAL": "13", "MIA": "14", "MIL": "15",
    "MIN": "16", "BKN": "17", "NYK": "18", "ORL": "19", "PHI": "20",
    "PHX": "21", "POR": "22", "SAC": "23", "SAS": "24", "OKC": "25",
    "UTA": "26", "WAS": "27", "TOR": "28", "MEM": "29", "CHA": "30",
}

TEAM_NAME_TO_CODE = {
    "atlanta hawks": "ATL", "hawks": "ATL", "atlanta": "ATL",
    "boston celtics": "BOS", "celtics": "BOS", "boston": "BOS",
    "brooklyn nets": "BKN", "nets": "BKN", "brooklyn": "BKN",
    "charlotte hornets": "CHA", "hornets": "CHA", "charlotte": "CHA",
    "chicago bulls": "CHI", "bulls": "CHI", "chicago": "CHI",
    "cleveland cavaliers": "CLE", "cavaliers": "CLE", "cleveland": "CLE",
    "dallas mavericks": "DAL", "mavericks": "DAL", "dallas": "DAL",
    "denver nuggets": "DEN", "nuggets": "DEN", "denver": "DEN",
    "detroit pistons": "DET", "pistons": "DET", "detroit": "DET",
    "golden state warriors": "GSW", "gs warriors": "GSW", "warriors": "GSW", "golden state": "GSW",
    "houston rockets": "HOU", "rockets": "HOU", "houston": "HOU",
    "indiana pacers": "IND", "pacers": "IND", "indiana": "IND",
    "la clippers": "LAC", "los angeles clippers": "LAC", "clippers": "LAC",
    "los angeles lakers": "LAL", "la lakers": "LAL", "lakers": "LAL",
    "memphis grizzlies": "MEM", "grizzlies": "MEM", "memphis": "MEM",
    "miami heat": "MIA", "heat": "MIA", "miami": "MIA",
    "milwaukee bucks": "MIL", "bucks": "MIL", "milwaukee": "MIL",
    "minnesota timberwolves": "MIN", "minnesota tw": "MIN", "timberwolves": "MIN", "minnesota": "MIN",
    "new orleans pelicans": "NOP", "no pelicans": "NOP", "pelicans": "NOP", "new orleans": "NOP",
    "new york knicks": "NYK", "ny knicks": "NYK", "knicks": "NYK", "new york": "NYK",
    "oklahoma city thunder": "OKC", "okc thunder": "OKC", "thunder": "OKC", "oklahoma city": "OKC",
    "orlando magic": "ORL", "magic": "ORL", "orlando": "ORL",
    "philadelphia 76ers": "PHI", "76ers": "PHI", "philadelphia": "PHI",
    "phoenix suns": "PHX", "suns": "PHX", "phoenix": "PHX",
    "portland trail blazers": "POR", "trail blazers": "POR", "portland": "POR",
    "sacramento kings": "SAC", "kings": "SAC", "sacramento": "SAC",
    "san antonio spurs": "SAS", "sa spurs": "SAS", "spurs": "SAS", "san antonio": "SAS",
    "toronto raptors": "TOR", "raptors": "TOR", "toronto": "TOR",
    "utah jazz": "UTA", "jazz": "UTA", "utah": "UTA",
    "washington wizards": "WAS", "wizards": "WAS", "washington": "WAS",
}

# Star players fallback set (ensures season-long injured superstars with 0 GP still appear in Genel Sakatlık)
KNOWN_STARS = {
    "nikola jokic", "luka doncic", "shai gilgeous alexander", "giannis antetokounmpo",
    "victor wembanyama", "jayson tatum", "anthony edwards", "stephen curry",
    "lebron james", "kevin durant", "joel embiid", "anthony davis", "jaylen brown",
    "donovan mitchell", "devin booker", "jalen brunson", "tyrese haliburton",
    "paolo banchero", "ja morant", "kawhi leonard", "kyrie irving", "damian lillard",
    "jimmy butler", "trae young", "cade cunningham", "alperen sengun",
    "karl anthony towns", "domantas sabonis", "bam adebayo", "de aaron fox",
    "lamelo ball", "zion williamson", "chetholmgren", "chet holmgren",
    "jalen williams", "franz wagner", "evan mobley", "scottie barnes",
    "tyrese maxey", "paul george", "james harden", "cooper flagg",
    "lauri markkanen", "jaren jackson jr", "darius garland", "desmond bane",
    "jamal murray", "kristaps porzingis", "brandon ingram", "pascal siakam",
}

VALID_5POS = {"PG", "SG", "SF", "PF", "C"}
ALL_TEAMS = sorted(DEFAULT_ESPN_TIDS.keys())


def norm_abbr(abbr: str) -> str:
    code = (abbr or "").upper().strip()
    return ESPN_TO_TN.get(code, code)


def norm_name_key(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower().replace("ı", "i")
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


def fmt_tr_full(dt: datetime) -> str:
    return f"{dt.day} {AY[dt.month - 1]} {dt.year} {GUN[dt.weekday()]}"


def fmt_tr_day(dt: datetime) -> str:
    return f"{dt.day} {AY[dt.month - 1]} {GUN[dt.weekday()]}"


def fmt_short_date_tr(iso_str: str) -> str:
    if not iso_str:
        return ""
    s = str(iso_str).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m:
        try:
            dt = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return f"{dt.day} {AY_SHORT[dt.month - 1]}"
        except Exception:
            return ""
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(TR_TZ)
        return f"{dt.day} {AY_SHORT[dt.month - 1]}"
    except Exception:
        return ""


def fetch_json(url: str, params=None, retries: int = 3):
    last_err = None
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=25)
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
    raise last_err


def parse_pair(val: str):
    if not val:
        return 0, 0
    s = str(val).replace("/", "-").strip()
    parts = s.split("-")
    if len(parts) != 2:
        return 0, 0
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        return 0, 0


def slash_pair(val: str) -> str:
    if not val:
        return "0/0"
    return str(val).replace("-", "/").strip()


def to_int(val, default=0) -> int:
    if val is None:
        return default
    s = str(val).strip()
    if s in ("", "--", "-"):
        return default
    if ":" in s:
        parts = s.split(":")
        try:
            return int(round(int(parts[0]) + int(parts[1]) / 60))
        except ValueError:
            return default
    try:
        return int(round(float(s)))
    except ValueError:
        return default


def to_float(val, default=0.0) -> float:
    if val is None:
        return default
    s = str(val).strip().replace(",", "")
    if s in ("", "--", "-"):
        return default
    try:
        return float(s)
    except ValueError:
        return default


def clean_name(name: str) -> str:
    return re.sub(r"[,;]+", " ", str(name or "")).strip()


def strip_html(text: str) -> str:
    if not text:
        return ""
    s = re.sub(r"<script[^>]*>.*?</script>", " ", str(text), flags=re.I | re.S)
    s = re.sub(r"<style[^>]*>.*?</style>", " ", s, flags=re.I | re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def inches_to_cm(height_val, display_height: str = "") -> int:
    h = to_float(height_val, 0.0)
    if h > 40:
        return int(round(h * 2.54))
    m = re.search(r"(\d+)\s*'\s*(\d+)", str(display_height or ""))
    if m:
        inches = int(m.group(1)) * 12 + int(m.group(2))
        return int(round(inches * 2.54))
    return 0


def lbs_to_kg(weight_val, display_weight: str = "") -> int:
    w = to_float(weight_val, 0.0)
    if w > 90:
        return int(round(w * 0.45359237))
    m = re.search(r"(\d+)", str(display_weight or ""))
    if m:
        lbs = int(m.group(1))
        if lbs > 90:
            return int(round(lbs * 0.45359237))
    return 0


def normalize_5pos(raw_pos: str, h_cm: int = 0) -> str:
    p = str(raw_pos or "").strip().upper()
    if p in VALID_5POS:
        return p
    if p in ("POINT GUARD",):
        return "PG"
    if p in ("SHOOTING GUARD",):
        return "SG"
    if p in ("SMALL FORWARD",):
        return "SF"
    if p in ("POWER FORWARD",):
        return "PF"
    if p in ("CENTER",):
        return "C"
    if p in ("G", "GUARD"):
        return "PG" if (h_cm and h_cm <= 193) else "SG"
    if p in ("G-F", "F-G", "GF", "FG"):
        return "SF" if h_cm >= 198 else "SG"
    if p in ("F", "FORWARD"):
        return "PF" if h_cm >= 204 else "SF"
    if p in ("F-C", "C-F", "FC", "CF"):
        return "C" if h_cm >= 210 else "PF"
    return ""


def fetch_espn_team_map():
    tmap = dict(DEFAULT_ESPN_TIDS)
    try:
        data = fetch_json(
            "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams",
            params={"limit": 50},
            retries=2,
        )
        for sp in data.get("sports") or []:
            for lg in sp.get("leagues") or []:
                for tw in lg.get("teams") or []:
                    t = tw.get("team") or {}
                    code = norm_abbr(t.get("abbreviation", ""))
                    tid = str(t.get("id") or "").strip()
                    if code and tid.isdigit():
                        tmap[code] = tid
    except Exception as exc:
        print(f"Team map fetch fallback to defaults: {exc}")
    return tmap


def fetch_depth_positions(team_map):
    by_id = {}
    by_name = {}
    ok = 0

    def worker(item):
        code, tid = item
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{tid}/depthcharts"
        try:
            data = fetch_json(url, retries=2)
            found = []
            for chart in data.get("depthchart") or []:
                positions = chart.get("positions") or {}
                pos_items = positions.items() if isinstance(positions, dict) else []
                for pkey, pval in pos_items:
                    pos_abbr = str((pval.get("position") or {}).get("abbreviation") or pkey or "").strip().upper()
                    if pos_abbr not in VALID_5POS:
                        continue
                    for ath in pval.get("athletes") or []:
                        pid = str(ath.get("id") or "").strip()
                        nm = clean_name(ath.get("displayName") or ath.get("shortName") or "")
                        if pid.isdigit():
                            found.append((pid, nm, pos_abbr))
            return True, found
        except Exception as exc:
            print(f"Depth chart skipped ({code}/{tid}): {exc}")
            return False, []

    with ThreadPoolExecutor(max_workers=6) as pool:
        for success, found in pool.map(worker, list(team_map.items())):
            if success:
                ok += 1
            for pid, nm, pos_abbr in found:
                if pid not in by_id:
                    by_id[pid] = pos_abbr
                nk = norm_name_key(nm)
                if nk and nk not in by_name:
                    by_name[nk] = pos_abbr

    print(f"Depth charts: {ok}/30 teams, {len(by_id)} players mapped to PG/SG/SF/PF/C")
    return by_id, by_name


def fetch_rosters_bio(team_map, depth_by_id, depth_by_name, fallback_bio=None):
    bio = dict(fallback_bio or {})
    roster_by_team = {}
    ok = 0

    def worker(item):
        code, tid = item
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{tid}/roster"
        try:
            data = fetch_json(url, retries=2)
            athletes = data.get("athletes") or []
            flat = []
            for a in athletes:
                if isinstance(a, dict) and "items" in a:
                    flat.extend(a.get("items") or [])
                elif isinstance(a, dict):
                    flat.append(a)
            entries = []
            for a in flat:
                pid = str(a.get("id") or "").strip()
                if not pid.isdigit():
                    continue
                nm = clean_name(a.get("displayName") or a.get("fullName") or "")
                h_cm = inches_to_cm(a.get("height"), a.get("displayHeight", ""))
                w_kg = lbs_to_kg(a.get("weight"), a.get("displayWeight", ""))
                raw_pos = str((a.get("position") or {}).get("abbreviation") or "").strip().upper()
                pos = (
                    depth_by_id.get(pid)
                    or depth_by_name.get(norm_name_key(nm))
                    or normalize_5pos(raw_pos, h_cm)
                )
                entries.append((pid, nm, [pos, h_cm, w_kg, code]))
            return True, code, entries
        except Exception as exc:
            print(f"Roster skipped ({code}/{tid}): {exc}")
            return False, code, []

    with ThreadPoolExecutor(max_workers=6) as pool:
        for success, code, entries in pool.map(worker, list(team_map.items())):
            if success:
                ok += 1
            t_list = []
            for pid, nm, info in entries:
                bio[pid] = info
                if nm:
                    t_list.append((pid, nm, info[0]))
            if t_list:
                roster_by_team[code] = t_list

    print(f"Rosters fetched: {ok}/30 teams, {len(bio)} players in bio")
    return bio, roster_by_team


def extract_team_stats_line(stats_list) -> str:
    m = {}
    for item in stats_list or []:
        k = item.get("name")
        if k:
            m[k] = item.get("displayValue", "")
    fg = slash_pair(m.get("fieldGoalsMade-fieldGoalsAttempted", "0-0"))
    tp = slash_pair(m.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted", "0-0"))
    ft = slash_pair(m.get("freeThrowsMade-freeThrowsAttempted", "0-0"))
    reb = str(to_int(m.get("totalRebounds", m.get("rebounds", "0"))))
    ast = str(to_int(m.get("assists", "0")))
    tov = str(to_int(m.get("totalTurnovers", m.get("turnovers", "0"))))
    stl = str(to_int(m.get("steals", "0")))
    blk = str(to_int(m.get("blocks", "0")))
    pip = str(to_int(m.get("pointsInPaint", "0")))
    return ",".join([fg, tp, ft, reb, ast, tov, stl, blk, pip])


def game_score(pts, fgm, fga, ftm, fta, oreb, dreb, stl, ast, blk, pf, tov) -> float:
    return (
        pts
        + 0.4 * fgm
        - 0.7 * fga
        - 0.4 * (fta - ftm)
        + 0.7 * oreb
        + 0.3 * dreb
        + stl
        + 0.7 * ast
        + 0.7 * blk
        - 0.4 * pf
        - tov
    )


def is_coach_decision_reason(reason: str) -> bool:
    r = str(reason or "").strip().lower()
    if not r:
        return True
    if "coach" in r or "not with team" in r or "trade" in r or "g league" in r:
        return True
    return False


def extract_players(player_block, bio_map=None, depth_by_id=None, depth_by_name=None, team_inj_by_pid=None, team_inj_by_name=None):
    rows = []
    dnp_rows = []
    seen_pids = set()
    seen_names = set()
    best_name = ""
    best_gmsc = -1e9
    stat_groups = (player_block or {}).get("statistics") or []
    if not stat_groups:
        return "", best_name, best_gmsc, dnp_rows

    sg = stat_groups[0]
    labels = [str(x).upper() for x in (sg.get("labels") or sg.get("names") or [])]
    athletes = sg.get("athletes") or []

    for a in athletes:
        ath = a.get("athlete") or {}
        name = clean_name(ath.get("displayName", ""))
        if not name:
            continue
        ath_id = str(ath.get("id") or "").strip()
        hs_href = str((ath.get("headshot") or {}).get("href") or "").strip()
        head_ref = ath_id if ath_id.isdigit() else (hs_href if hs_href.startswith("https://") else "")
        head_ref = re.sub(r"[,;]+", "", head_ref)

        bio_entry = (bio_map or {}).get(ath_id)
        h_cm = bio_entry[1] if bio_entry and len(bio_entry) > 1 else 0
        raw_box_pos = str((ath.get("position") or {}).get("abbreviation") or "").strip().upper()
        pos = (
            (depth_by_id or {}).get(ath_id)
            or (depth_by_name or {}).get(norm_name_key(name))
            or (bio_entry[0] if bio_entry and bio_entry[0] in VALID_5POS else "")
            or normalize_5pos(raw_box_pos, h_cm)
        )
        pos = re.sub(r"[,;]+", "", pos)

        raw_stats = a.get("stats") or []
        sm = {labels[i]: raw_stats[i] for i in range(min(len(labels), len(raw_stats)))} if raw_stats else {}
        minutes_raw = sm.get("MIN", "0")
        minutes = to_int(minutes_raw, 0)
        is_dnp = bool(a.get("didNotPlay")) or len(raw_stats) < 5 or str(minutes_raw).strip() in ("", "--", "0", "0:00")

        nk = norm_name_key(name)
        if ath_id:
            seen_pids.add(ath_id)
        if nk:
            seen_names.add(nk)

        if is_dnp:
            reason_raw = strip_html(a.get("reason") or "")
            inj_info = (team_inj_by_pid or {}).get(ath_id) or (team_inj_by_name or {}).get(nk)
            if inj_info:
                dnp_rows.append([head_ref, name, pos, "inj", inj_info])
            elif reason_raw and not is_coach_decision_reason(reason_raw):
                lbl, _ = classify_injury_tr(reason_raw, "", "", reason_raw)
                dnp_rows.append([head_ref, name, pos, "inj", lbl])
            else:
                dnp_rows.append([head_ref, name, pos, "cd", "Coach's Decision"])
            continue

        pts = to_int(sm.get("PTS", 0))
        reb = to_int(sm.get("REB", sm.get("TREB", 0)))
        oreb = to_int(sm.get("OREB", 0)) if "OREB" in sm else int(round(reb * 0.25))
        dreb = to_int(sm.get("DREB", 0)) if "DREB" in sm else max(0, reb - oreb)
        ast = to_int(sm.get("AST", 0))
        stl = to_int(sm.get("STL", 0))
        blk = to_int(sm.get("BLK", 0))
        tov = to_int(sm.get("TO", sm.get("TOV", 0)))
        pf = to_int(sm.get("PF", 0))

        fg_raw = sm.get("FG", "0-0")
        tp_raw = sm.get("3PT", sm.get("3P", "0-0"))
        ft_raw = sm.get("FT", "0-0")
        fg = slash_pair(fg_raw)
        tp = slash_pair(tp_raw)
        ft = slash_pair(ft_raw)
        fgm, fga = parse_pair(fg_raw)
        ftm, fta = parse_pair(ft_raw)

        pm = str(sm.get("+/-", "0")).strip()
        if pm in ("", "--"):
            pm = "0"

        gmsc = game_score(pts, fgm, fga, ftm, fta, oreb, dreb, stl, ast, blk, pf, tov)
        if gmsc > best_gmsc:
            best_gmsc = gmsc
            best_name = name

        row = ",".join([
            name, str(minutes), str(pts), str(reb), str(ast),
            str(stl), str(blk), str(tov), fg, tp, ft, pm, head_ref, pos,
        ])
        rows.append((minutes, pts, row))

    rows.sort(key=lambda x: (x[0], x[1]), reverse=True)
    # Sort DNP: Coach's Decision first, then Injured
    dnp_rows.sort(key=lambda x: (0 if x[3] == "cd" else 1, x[1]))
    return ";".join(r[2] for r in rows), best_name, best_gmsc, dnp_rows


def parse_summary_injuries(summary, away_code, home_code, bio_map=None):
    """Extract game-specific injured players from ESPN summary['injuries'] by team."""
    by_team = {away_code: [], home_code: []}
    for grp in (summary or {}).get("injuries") or []:
        tcode = norm_abbr((grp.get("team") or {}).get("abbreviation", ""))
        if tcode not in by_team:
            continue
        for inj in grp.get("injuries") or []:
            ath = inj.get("athlete") or {}
            pid = str(ath.get("id") or "").strip()
            name = clean_name(ath.get("displayName") or ath.get("shortName") or "")
            if not name:
                continue
            status_low = str(inj.get("status") or "").strip().lower()
            details = inj.get("details") or {}
            raw_type = str(details.get("type") or "").strip()
            raw_detail = str(details.get("detail") or "").strip()
            raw_side = str(details.get("side") or "").strip()
            comment = strip_html(inj.get("shortComment") or inj.get("longComment") or "")
            lbl, _ = classify_injury_tr(raw_type, raw_detail, raw_side, comment)
            bio_e = (bio_map or {}).get(pid) if pid else None
            raw_pos = str((ath.get("position") or {}).get("abbreviation") or "").strip().upper()
            pos = (bio_e[0] if bio_e and bio_e[0] in VALID_5POS else "") or normalize_5pos(raw_pos, bio_e[1] if bio_e else 0)
            by_team[tcode].append((pid, name, pos, lbl, status_low))
    return by_team


def fetch_prev_games(now_tr: datetime, bio_map=None, depth_by_id=None, depth_by_name=None, league_inj_by_team=None, roster_by_team=None):
    base = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
    for days_ago in range(1, 5):
        target = (now_tr - timedelta(days=days_ago)).strftime("%Y%m%d")
        sb = fetch_json(f"{base}/scoreboard", params={"dates": target})
        events = sb.get("events") or []
        finished = []
        for ev in events:
            st = ((ev.get("status") or {}).get("type") or {})
            if st.get("completed") or st.get("state") == "post":
                finished.append(ev)
        if not finished:
            continue

        prev_list = []
        det_list = []
        for ev in finished:
            comp = (ev.get("competitions") or [{}])[0]
            comps = comp.get("competitors") or []
            away = next((c for c in comps if c.get("homeAway") == "away"), None)
            home = next((c for c in comps if c.get("homeAway") == "home"), None)
            if not away or not home:
                continue

            away_code = norm_abbr((away.get("team") or {}).get("abbreviation", ""))
            home_code = norm_abbr((home.get("team") or {}).get("abbreviation", ""))
            away_q = [to_int(ls.get("value", 0)) for ls in (away.get("linescores") or [])]
            home_q = [to_int(ls.get("value", 0)) for ls in (home.get("linescores") or [])]

            if not away_q:
                away_q = [to_int(away.get("score", 0))]
            if not home_q:
                home_q = [to_int(home.get("score", 0))]

            prev_list.append([away_code, home_code, away_q, home_q])

            try:
                summary = fetch_json(f"{base}/summary", params={"event": ev["id"]})
                bx = summary.get("boxscore") or {}
                bx_teams = bx.get("teams") or []
                bx_players = bx.get("players") or []

                def match_by_code(items, code, home_away):
                    for it in items:
                        if it.get("homeAway") == home_away:
                            return it
                    for it in items:
                        if norm_abbr((it.get("team") or {}).get("abbreviation", "")) == code:
                            return it
                    return None

                sum_inj = parse_summary_injuries(summary, away_code, home_code, bio_map)

                def build_team_inj_lookup(tcode):
                    by_pid = {}
                    by_name = {}
                    extra_list = []
                    for pid, nm, pos, lbl, st_low in sum_inj.get(tcode) or []:
                        if pid:
                            by_pid[pid] = lbl
                        nk = norm_name_key(nm)
                        if nk:
                            by_name[nk] = lbl
                        if st_low in ("out", "doubtful", "day-to-day", "questionable", "suspension", "suspended"):
                            extra_list.append((pid, nm, pos, lbl))
                    for pid, nm, pos, lbl, st_key in (league_inj_by_team or {}).get(tcode) or []:
                        if pid and pid not in by_pid:
                            by_pid[pid] = lbl
                        nk = norm_name_key(nm)
                        if nk and nk not in by_name:
                            by_name[nk] = lbl
                        # Include BOTH out and dtd: if the game is finished and they didn't play, they sat out injured
                        extra_list.append((pid, nm, pos, lbl))
                    return by_pid, by_name, extra_list

                def merge_missing_dnp(tcode, played_str, dnp_list, extra_list):
                    played_names = {norm_name_key(r.split(",")[0]) for r in str(played_str).split(";") if r}
                    played_pids = {r.split(",")[12] for r in str(played_str).split(";") if r and len(r.split(",")) > 12 and r.split(",")[12]}
                    dnp_pids = {x[0] for x in dnp_list if x[0]}
                    dnp_names = {norm_name_key(x[1]) for x in dnp_list}
                    out = list(dnp_list)

                    # 1. Add ALL injured players on this team who did not play
                    for pid, nm, pos, lbl in extra_list:
                        nk = norm_name_key(nm)
                        if nk in played_names or (pid and pid in played_pids) or nk in dnp_names or (pid and pid in dnp_pids):
                            continue
                        if pid:
                            dnp_pids.add(pid)
                        dnp_names.add(nk)
                        out.append([pid, nm, pos, "inj", lbl])

                    # 2. If ESPN boxscore had no Coach's Decision rows, fill remaining healthy roster players
                    has_cd = any(x[3] == "cd" for x in out)
                    if not has_cd and roster_by_team and tcode in roster_by_team:
                        for pid, nm, pos in roster_by_team[tcode]:
                            nk = norm_name_key(nm)
                            if nk in played_names or (pid and pid in played_pids) or nk in dnp_names or (pid and pid in dnp_pids):
                                continue
                            if pid:
                                dnp_pids.add(pid)
                            dnp_names.add(nk)
                            out.append([pid, nm, pos, "cd", "Coach's Decision"])

                    out.sort(key=lambda x: (0 if x[3] == "cd" else 1, x[1]))
                    return out

                t_away = match_by_code(bx_teams, away_code, "away")
                t_home = match_by_code(bx_teams, home_code, "home")
                p_away = match_by_code(bx_players, away_code, "away")
                p_home = match_by_code(bx_players, home_code, "home")

                inj_a_pid, inj_a_name, inj_a_extra = build_team_inj_lookup(away_code)
                inj_h_pid, inj_h_name, inj_h_extra = build_team_inj_lookup(home_code)

                ts_away = extract_team_stats_line((t_away or {}).get("statistics"))
                ts_home = extract_team_stats_line((t_home or {}).get("statistics"))
                pl_away, best_a, gm_a, dnp_a = extract_players(p_away, bio_map, depth_by_id, depth_by_name, inj_a_pid, inj_a_name)
                pl_home, best_h, gm_h, dnp_h = extract_players(p_home, bio_map, depth_by_id, depth_by_name, inj_h_pid, inj_h_name)

                dnp_a = merge_missing_dnp(away_code, pl_away, dnp_a, inj_a_extra)
                dnp_h = merge_missing_dnp(home_code, pl_home, dnp_h, inj_h_extra)
                print(f"Boxscore {away_code}@{home_code}: DNP/inj {len(dnp_a)} + {len(dnp_h)}")

                star = best_a if gm_a >= gm_h else best_h
                if pl_away or pl_home:
                    det_list.append({
                        "s": star,
                        "t": [ts_away, ts_home],
                        "p": [pl_away, pl_home],
                        "dnp": [dnp_a, dnp_h],
                    })
                else:
                    det_list.append(None)
            except Exception as exc:
                print(f"Boxscore error for {ev.get('id')}: {exc}")
                det_list.append(None)

        if prev_list:
            return prev_list, det_list

    return [], []


def fetch_next_games(now_tr: datetime):
    base = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
    for ahead in range(0, 5):
        target = (now_tr + timedelta(days=ahead)).strftime("%Y%m%d")
        sb = fetch_json(f"{base}/scoreboard", params={"dates": target})
        events = sb.get("events") or []
        upcoming = []
        for ev in events:
            st = ((ev.get("status") or {}).get("type") or {})
            if st.get("completed") or st.get("state") == "post":
                continue
            comp = (ev.get("competitions") or [{}])[0]
            comps = comp.get("competitors") or []
            away = next((c for c in comps if c.get("homeAway") == "away"), None)
            home = next((c for c in comps if c.get("homeAway") == "home"), None)
            if not away or not home:
                continue
            raw_date = ev.get("date", "")
            if not raw_date:
                continue
            dt_utc = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            dt_tr = dt_utc.astimezone(TR_TZ)
            if dt_tr < now_tr - timedelta(hours=4):
                continue
            away_code = norm_abbr((away.get("team") or {}).get("abbreviation", ""))
            home_code = norm_abbr((home.get("team") or {}).get("abbreviation", ""))
            upcoming.append((dt_tr, away_code, home_code))

        if upcoming:
            upcoming.sort(key=lambda x: x[0])
            next_day = fmt_tr_day(upcoming[0][0])
            next_str = ",".join(
                f"{dt.strftime('%H:%M')} {a} {h}" for dt, a, h in upcoming
            )
            return next_day, next_str, upcoming

    return fmt_tr_day(now_tr + timedelta(days=1)), "", []


def extract_matchup_pairs_from_html(page_html: str):
    """Extract unordered NBA team-code pairs mentioned in a broadcast schedule page."""
    if not page_html:
        return set()
    vis = re.sub(r"<script[^>]*>.*?</script>", "\n", page_html, flags=re.I | re.S)
    vis = re.sub(r"<style[^>]*>.*?</style>", "\n", vis, flags=re.I | re.S)
    vis = re.sub(r"</?(?:p|li|h[1-6]|div|br|tr|td|section|article)[^>]*>", "\n", vis, flags=re.I)
    vis = html.unescape(re.sub(r"<[^>]+>", " ", vis))

    team_names_sorted = sorted(TEAM_NAME_TO_CODE.keys(), key=len, reverse=True)
    team_alt = "|".join(re.escape(tn) for tn in team_names_sorted)
    pair_re = re.compile(rf"\b({team_alt})\s*(?:[-–—@]|vs\.?)\s*({team_alt})\b", re.I)

    pairs = set()
    for m in pair_re.finditer(vis):
        c1 = TEAM_NAME_TO_CODE.get(re.sub(r"\s+", " ", m.group(1)).strip().lower())
        c2 = TEAM_NAME_TO_CODE.get(re.sub(r"\s+", " ", m.group(2)).strip().lower())
        if c1 and c2 and c1 != c2:
            pairs.add(frozenset((c1, c2)))
    return pairs


def fetch_tr_broadcasts(upcoming_tuples):
    """Match upcoming NBA fixtures with Turkish TV/streaming schedules (S Sport)."""
    if not upcoming_tuples:
        return {}

    target_pairs = {}
    for _, a, h in upcoming_tuples:
        target_pairs[frozenset((a, h))] = f"{a}@{h}"

    channel_sources = [
        ("S Sport", [
            "https://www.ssportplus.com/nba/",
            "https://www.sporekrani.com/home/channel/s-sport",
            "https://www.sporekrani.com/home/channel/s-sport-plus",
            "https://www.sporekrani.com/home/channel/s-sport-2",
        ]),
    ]

    found_map = {}

    def fetch_page(url):
        try:
            r = requests.get(url, headers=HTML_HEADERS, timeout=15, allow_redirects=True)
            if r.status_code == 200 and r.text:
                return extract_matchup_pairs_from_html(r.text)
        except Exception as exc:
            print(f"Broadcast source skipped ({url}): {exc}")
        return set()

    for label, urls in channel_sources:
        matched_pairs = set()
        for u in urls:
            matched_pairs |= fetch_page(u)
        for pair in matched_pairs:
            if pair in target_pairs:
                key = target_pairs[pair]
                lst = found_map.setdefault(key, [])
                if label not in lst:
                    lst.append(label)

    # Secondary check on nereden-izlenir.com/lig/nba/ if either channel missed
    if len(found_map) < len(upcoming_tuples):
        try:
            r = requests.get("https://nereden-izlenir.com/lig/nba/", headers=HTML_HEADERS, timeout=15)
            if r.status_code == 200 and r.text:
                vis = re.sub(r"<script[^>]*>.*?</script>", "\n", r.text, flags=re.I | re.S)
                vis = re.sub(r"<style[^>]*>.*?</style>", "\n", vis, flags=re.I | re.S)
                vis = re.sub(r"</?(?:tr|li|div|p|article)[^>]*>", "\n", vis, flags=re.I)
                vis = html.unescape(re.sub(r"<[^>]+>", " ", vis))
                for line in vis.splitlines():
                    low = line.lower()
                    if "s sport" not in low:
                        continue
                    pairs = extract_matchup_pairs_from_html(line)
                    for pair in pairs:
                        if pair in target_pairs:
                            key = target_pairs[pair]
                            lst = found_map.setdefault(key, [])
                            if "S Sport" not in lst:
                                lst.append("S Sport")
        except Exception as exc:
            print(f"nereden-izlenir check skipped: {exc}")

    print(f"TR broadcasts matched: {len(found_map)}/{len(upcoming_tuples)} fixtures")
    return found_map


def fmt_streak_tr(val: str) -> str:
    s = str(val or "").strip().upper()
    if s.startswith("W"):
        return "G" + s[1:]
    if s.startswith("L"):
        return "M" + s[1:]
    return s or "-"


def fetch_standings(fallback_standings=None):
    url = "https://site.api.espn.com/apis/v2/sports/basketball/nba/standings"
    try:
        data = fetch_json(url)
        result = {"east": [], "west": []}
        children = data.get("children") or []
        for conf in children:
            cname = (conf.get("name") or conf.get("shortName") or conf.get("abbreviation") or "").lower()
            if "east" in cname:
                key = "east"
            elif "west" in cname:
                key = "west"
            else:
                continue

            entries = (conf.get("standings") or {}).get("entries") or []
            parsed = []
            for entry in entries:
                team = entry.get("team") or {}
                code = norm_abbr(team.get("abbreviation", ""))
                if not code:
                    continue

                stats_by_name = {}
                stats_by_type = {}
                for st in entry.get("stats") or []:
                    n = str(st.get("name") or "").lower()
                    t = str(st.get("type") or "").lower()
                    if n:
                        stats_by_name[n] = st
                    if t:
                        stats_by_type[t] = st

                def get_stat(*keys):
                    for k in keys:
                        kl = k.lower()
                        if kl in stats_by_name:
                            return stats_by_name[kl]
                        if kl in stats_by_type:
                            return stats_by_type[kl]
                    return {}

                w = to_int(get_stat("wins").get("value", get_stat("wins").get("displayValue", 0)))
                l = to_int(get_stat("losses").get("value", get_stat("losses").get("displayValue", 0)))

                wp_st = get_stat("winpercent", "winpct")
                wp_val = wp_st.get("value")
                if wp_val is None:
                    wp_val = (w / (w + l)) if (w + l) > 0 else 0.0
                else:
                    wp_val = float(wp_val)
                pct_str = wp_st.get("displayValue") or (f"{wp_val:.3f}".lstrip("0") if wp_val < 1 else "1.000")

                gb_st = get_stat("gamesbehind", "gb")
                gb_str = str(gb_st.get("displayValue") or "-").strip()
                if gb_str in ("", "0", "0.0", "--"):
                    gb_str = "-"

                strk_st = get_stat("streak")
                strk_str = fmt_streak_tr(strk_st.get("displayValue", ""))

                l10_st = get_stat("last ten games", "lasttengames", "l10")
                l10_str = str(l10_st.get("displayValue") or "-").strip()

                seed_st = get_stat("playoffseed", "rank")
                seed_val = to_int(seed_st.get("value", seed_st.get("displayValue", 0)), 0)

                parsed.append((seed_val if seed_val > 0 else 99, -wp_val, -w, l, [code, w, l, pct_str, gb_str, strk_str, l10_str]))

            parsed.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
            result[key] = [x[4] for x in parsed]

        if result["east"] or result["west"]:
            print(f"Standings fetched: {len(result['east'])} East, {len(result['west'])} West")
            return result
    except Exception as exc:
        print(f"Standings fetch failed, preserving previous standings: {exc}")
    return fallback_standings or {"east": [], "west": []}


def fetch_single_team_history(code: str, tid: str):
    url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{tid}/schedule"
    data = None
    for params in ({"seasontype": 2}, None):
        try:
            d = fetch_json(url, params=params, retries=2)
            if d and (d.get("events") or []):
                data = d
                break
        except Exception:
            continue

    if not data:
        return code, []

    games = []
    for ev in data.get("events") or []:
        st_obj = ev.get("seasonType") or {}
        if str(st_obj.get("type") or "") == "1" or "preseason" in str(st_obj.get("name") or "").lower():
            continue

        comp = (ev.get("competitions") or [{}])[0]
        cst = ((comp.get("status") or {}).get("type") or {})
        est = ((ev.get("status") or {}).get("type") or {})
        completed = bool(
            cst.get("completed")
            or cst.get("state") == "post"
            or est.get("completed")
            or est.get("state") == "post"
        )
        comps = comp.get("competitors") or []
        if len(comps) < 2:
            continue

        me = next(
            (
                c for c in comps
                if str((c.get("team") or {}).get("id") or "") == str(tid)
                or norm_abbr((c.get("team") or {}).get("abbreviation", "")) == code
            ),
            None,
        )
        opp = next((c for c in comps if c is not me), None)
        if not me or not opp:
            continue

        def read_score(c):
            sc = c.get("score")
            if isinstance(sc, dict):
                return to_int(sc.get("value", sc.get("displayValue", 0)))
            return to_int(sc, 0)

        ms = read_score(me)
        os_ = read_score(opp)
        if not completed and not (ms > 0 and os_ > 0):
            continue
        if ms == 0 and os_ == 0:
            continue

        opp_code = norm_abbr((opp.get("team") or {}).get("abbreviation", ""))
        is_home = 1 if me.get("homeAway") == "home" else 0
        raw_dt = ev.get("date", "")
        ts = 0
        try:
            ts = int(datetime.fromisoformat(raw_dt.replace("Z", "+00:00")).timestamp())
        except Exception:
            pass
        games.append((ts, [fmt_short_date_tr(raw_dt), opp_code, is_home, ms, os_, 1 if ms > os_ else 0]))

    games.sort(key=lambda x: x[0], reverse=True)
    return code, [g[1] for g in games]


def fetch_team_histories(team_map, fallback_hist=None):
    hist = dict(fallback_hist or {})
    ok = 0

    def worker(item):
        code, tid = item
        try:
            return fetch_single_team_history(code, tid)
        except Exception as exc:
            print(f"Team history skipped ({code}/{tid}): {exc}")
            return code, None

    with ThreadPoolExecutor(max_workers=6) as pool:
        for code, full_season in pool.map(worker, list(team_map.items())):
            if full_season:
                hist[code] = full_season
                ok += 1

    print(f"Team histories fetched (full season): {ok}/30 teams")
    return hist


def parse_byathlete_page(data):
    cat_meta = []
    for cat in data.get("categories") or []:
        cname = str(cat.get("name") or "").lower()
        names = [str(x).lower() for x in (cat.get("names") or [])]
        labels = [str(x).upper() for x in (cat.get("labels") or [])]
        cat_meta.append((cname, names, labels))

    out = []
    for item in data.get("athletes") or []:
        ath = item.get("athlete") or {}
        pid = str(ath.get("id") or "").strip()
        name = clean_name(ath.get("displayName") or ath.get("shortName") or "")
        if not pid or not name:
            continue

        team_code = norm_abbr(
            ath.get("teamShortName")
            or (ath.get("team") or {}).get("abbreviation")
            or ""
        )
        pos = str((ath.get("position") or {}).get("abbreviation") or "").strip().upper()

        stat_by_name = {}
        stat_by_label = {}
        item_cats = item.get("categories") or []
        for idx, ic in enumerate(item_cats):
            totals = ic.get("totals") or []
            if idx < len(cat_meta):
                _, names, labels = cat_meta[idx]
                for i, val in enumerate(totals):
                    if i < len(names) and names[i]:
                        stat_by_name[names[i]] = val
                    if i < len(labels) and labels[i]:
                        stat_by_label[labels[i]] = val

        def get_num(name_keys, label_keys):
            for k in name_keys:
                if k in stat_by_name:
                    return to_float(stat_by_name[k], 0.0)
            for k in label_keys:
                if k in stat_by_label:
                    return to_float(stat_by_label[k], 0.0)
            return 0.0

        gp = int(round(get_num(["gamesplayed"], ["GP"])))
        if gp <= 0:
            continue
        mpg = get_num(["avgminutes", "minutes"], ["MIN"])
        pts = get_num(["avgpoints"], ["PTS"])
        ast = get_num(["avgassists"], ["AST"])
        reb = get_num(["avgrebounds", "avgtotalrebounds"], ["REB"])
        blk = get_num(["avgblocks"], ["BLK"])
        stl = get_num(["avgsteals"], ["STL"])
        tov = get_num(["avgturnovers"], ["TO", "TOV"])
        tpm = get_num(["avgthreepointfieldgoalsmade", "avgthreepointmade"], ["3PM"])

        out.append({
            "pid": pid,
            "name": name,
            "team": team_code,
            "pos": pos,
            "gp": gp,
            "min": mpg,
            "pts": pts,
            "ast": ast,
            "reb": reb,
            "blk": blk,
            "stl": stl,
            "tov": tov,
            "tpm": tpm,
        })
    return out


def top5_with_ties(players, key):
    ranked = sorted(players, key=lambda p: (-p[key], -p["pts"], -p["gp"]))
    top = []
    prev_val = None
    cur_rank = 0
    for idx, p in enumerate(ranked[:5], 1):
        val = round(p[key], 1)
        if prev_val is None or val != prev_val:
            cur_rank = idx
            prev_val = val
        top.append([cur_rank, p["pid"], p["name"], p["team"], f"{val:.1f}", p["pos"]])
    return top


def fetch_leaders_and_player_stats(bio_map, existing):
    url = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/statistics/byathlete"
    qualified_map = {}
    all_map = {}

    for page in range(1, 7):
        try:
            d = fetch_json(
                url,
                params={
                    "region": "us",
                    "lang": "en",
                    "contentorigin": "espn",
                    "isqualified": "true",
                    "page": page,
                    "limit": 50,
                    "sort": "offensive.avgPoints:desc",
                },
                retries=2,
            )
            batch = parse_byathlete_page(d)
            if not batch:
                break
            for p in batch:
                bio_e = bio_map.get(p["pid"])
                if bio_e and bio_e[0] in VALID_5POS:
                    p["pos"] = bio_e[0]
                else:
                    p["pos"] = normalize_5pos(p["pos"], bio_e[1] if bio_e else 0)
                if not p["team"] and bio_e:
                    p["team"] = bio_e[3]
                qualified_map[p["pid"]] = p
                all_map[p["pid"]] = p
            total_pages = ((d.get("pagination") or {}).get("pages")) or 1
            if page >= total_pages:
                break
        except Exception as exc:
            print(f"Qualified leaders page {page} error: {exc}")
            break

    for page in range(1, 5):
        try:
            d = fetch_json(
                url,
                params={
                    "region": "us",
                    "lang": "en",
                    "contentorigin": "espn",
                    "isqualified": "false",
                    "page": page,
                    "limit": 100,
                    "sort": "offensive.avgPoints:desc",
                },
                retries=2,
            )
            batch = parse_byathlete_page(d)
            if not batch:
                break
            for p in batch:
                bio_e = bio_map.get(p["pid"])
                if bio_e and bio_e[0] in VALID_5POS:
                    p["pos"] = bio_e[0]
                else:
                    p["pos"] = normalize_5pos(p["pos"], bio_e[1] if bio_e else 0)
                if not p["team"] and bio_e:
                    p["team"] = bio_e[3]
                if p["pid"] not in all_map:
                    all_map[p["pid"]] = p
            total_pages = ((d.get("pagination") or {}).get("pages")) or 1
            if page >= total_pages:
                break
        except Exception as exc:
            print(f"All-players page {page} error: {exc}")
            break

    qualified = list(qualified_map.values())
    all_players = list(all_map.values())
    print(f"Season stats fetched: {len(qualified)} qualified, {len(all_players)} total players")

    leaders = existing.get("leaders")
    if qualified or all_players:
        pool = qualified if len(qualified) >= 20 else all_players
        leaders = {
            "off": {
                "pts": top5_with_ties(pool, "pts"),
                "ast": top5_with_ties(pool, "ast"),
                "tpm": top5_with_ties(pool, "tpm"),
            },
            "def": {
                "reb": top5_with_ties(pool, "reb"),
                "blk": top5_with_ties(pool, "blk"),
                "stl": top5_with_ties(pool, "stl"),
            },
        }
    return leaders, all_map


INJURY_PARTS = [
    (("achilles",), "Aşil Tendonu", "achilles"),
    (("knee", "acl", "mcl", "meniscus", "patella"), "Diz", "knee"),
    (("ankle",), "Ayak Bileği", "ankle"),
    (("foot", "toe", "heel", "plantar", "metatarsal"), "Ayak", "foot"),
    (("hamstring",), "Arka Adale", "muscle"),
    (("calf",), "Baldır", "muscle"),
    (("quad", "thigh"), "Üst Bacak", "muscle"),
    (("groin", "adductor"), "Kasık", "muscle"),
    (("hip", "pelvis", "glute"), "Kalça", "hip"),
    (("back", "spine", "lumbar", "neck"), "Bel / Sırt", "back"),
    (("shoulder", "rotator", "clavicle", "collarbone"), "Omuz", "shoulder"),
    (("wrist",), "El Bileği", "hand"),
    (("hand", "thumb", "finger", "knuckle"), "El / Parmak", "hand"),
    (("elbow", "arm", "bicep", "tricep", "forearm"), "Dirsek / Kol", "arm"),
    (("concussion", "head", "nose", "face", "eye", "jaw", "orbital", "mouth"), "Baş / Yüz", "head"),
    (("rib", "chest", "abdominal", "oblique", "core", "sternum"), "Gövde / Kaburga", "torso"),
    (("illness", "flu", "sick", "virus", "respiratory", "stomach", "migraine", "covid"), "Hastalık", "illness"),
    (("rest", "load", "personal", "conditioning", "not injury"), "Dinlenme / Kişisel", "rest"),
]

INJURY_DETAILS = [
    ("acl", "Ön Çapraz Bağ"),
    ("mcl", "İç Yan Bağ"),
    ("meniscus", "Menisküs"),
    ("concussion", "Beyin Sarsıntısı"),
    ("surgery", "Ameliyat"),
    ("tear", "Yırtık"),
    ("torn", "Yırtık"),
    ("fracture", "Kırık"),
    ("broken", "Kırık"),
    ("sprain", "Burkulma"),
    ("strain", "Zorlanma"),
    ("soreness", "Ağrı"),
    ("contusion", "Ezilme"),
    ("bruise", "Morarma"),
    ("inflammation", "İltihaplanma"),
    ("tendinitis", "Tendinit"),
    ("tendonitis", "Tendinit"),
    ("spasm", "Spazm"),
    ("tightness", "Gerginlik"),
    ("swelling", "Şişlik"),
    ("dislocation", "Çıkık"),
    ("impingement", "Sıkışma"),
    ("management", "Yük Yönetimi"),
]

STATUS_TR = {
    "out": "OUT",
    "day-to-day": "Day to Day",
    "questionable": "Day to Day",
    "doubtful": "Day to Day",
    "probable": "Day to Day",
    "suspension": "OUT",
    "suspended": "OUT",
}


def classify_injury_tr(raw_type: str, raw_detail: str, raw_side: str, comment: str):
    """Map ESPN injury fields into (Turkish label, icon_key, estimated_return_tr)."""
    combined = f"{raw_type} {raw_detail} {comment}".lower()
    part_tr = "Sakatlık"
    icon = "general"
    for kws, lbl, ic in INJURY_PARTS:
        if any(k in combined for k in kws):
            part_tr = lbl
            icon = ic
            break

    det_tr = ""
    det_src = f"{raw_detail} {raw_type}".lower()
    for k, lbl in INJURY_DETAILS:
        if k in det_src:
            det_tr = lbl
            break
    if not det_tr:
        for k, lbl in INJURY_DETAILS:
            if k in combined:
                det_tr = lbl
                break

    side_tr = ""
    s_low = str(raw_side or "").strip().lower()
    if s_low == "left":
        side_tr = "Sol "
    elif s_low == "right":
        side_tr = "Sağ "

    if icon in ("illness", "rest"):
        label = part_tr
    elif det_tr and det_tr.lower() not in part_tr.lower():
        label = f"{side_tr}{part_tr} ({det_tr})"
    else:
        label = f"{side_tr}{part_tr}"

    return label.strip(), icon


def format_return_tr(return_date: str, comment: str, status_low: str) -> str:
    c_low = str(comment or "").lower()
    if any(k in c_low for k in ("out for the season", "out for season", "season-ending", "miss the rest of the season")):
        return "Sezonu kapattı"
    if return_date:
        dt_str = fmt_short_date_tr(return_date)
        if dt_str:
            return f"~{dt_str}"
    if "indefinitely" in c_low:
        return "Belirsiz"
    if "day-to-day" in status_low or "questionable" in status_low or "probable" in status_low:
        return "Maç saatinde netleşir"
    m_wk = re.search(r"(\d+)(?:\s*(?:-|to)\s*(\d+))?\s*weeks?", c_low)
    if m_wk:
        return f"{m_wk.group(1)}-{m_wk.group(2)} hafta" if m_wk.group(2) else f"~{m_wk.group(1)} hafta"
    m_mo = re.search(r"(\d+)(?:\s*(?:-|to)\s*(\d+))?\s*months?", c_low)
    if m_mo:
        return f"{m_mo.group(1)}-{m_mo.group(2)} ay" if m_mo.group(2) else f"~{m_mo.group(1)} ay"
    return "Belirsiz"


def fetch_injuries(now_tr: datetime, prev_games, upcoming_tuples, bio_map, all_stats_map, existing):
    """Fetch ESPN NBA injuries -> daily report (today's teams/fresh injuries) + general star injuries."""
    url = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
    try:
        data = fetch_json(url, retries=2)
    except Exception as exc:
        print(f"Injuries fetch failed, preserving previous: {exc}")
        return (existing.get("injuries") or {"daily": [], "stars": []}), {}

    active_teams = set()
    for g in prev_games or []:
        active_teams.add(g[0])
        active_teams.add(g[1])
    for _, a, h in upcoming_tuples or []:
        active_teams.add(a)
        active_teams.add(h)

    all_entries = []
    for team_grp in data.get("injuries") or []:
        grp_name = str(team_grp.get("displayName") or "").strip().lower()
        grp_code = TEAM_NAME_TO_CODE.get(grp_name, "")
        for inj in team_grp.get("injuries") or []:
            ath = inj.get("athlete") or {}
            pid = str(ath.get("id") or "").strip()
            if not pid:
                for lk in ath.get("links") or []:
                    m_id = re.search(r"/id/(\d+)", str(lk.get("href") or ""))
                    if m_id:
                        pid = m_id.group(1)
                        break
            name = clean_name(ath.get("displayName") or ath.get("shortName") or "")
            if not name:
                continue

            bio_e = bio_map.get(pid) if pid else None
            tcode = norm_abbr(
                (ath.get("team") or {}).get("abbreviation")
                or (bio_e[3] if bio_e and len(bio_e) > 3 else "")
                or grp_code
            )
            raw_pos = str((ath.get("position") or {}).get("abbreviation") or "").strip().upper()
            pos = (bio_e[0] if bio_e and bio_e[0] in VALID_5POS else "") or normalize_5pos(raw_pos, bio_e[1] if bio_e else 0)

            details = inj.get("details") or {}
            raw_type = str(details.get("type") or "").strip()
            raw_detail = str(details.get("detail") or "").strip()
            raw_side = str(details.get("side") or "").strip()
            ret_raw = str(details.get("returnDate") or "").strip()
            comment = strip_html(inj.get("shortComment") or inj.get("longComment") or "")

            status_raw = str(inj.get("status") or "").strip()
            status_low = status_raw.lower()
            status_tr = STATUS_TR.get(status_low, status_raw or "Sakat")

            inj_label, icon = classify_injury_tr(raw_type, raw_detail, raw_side, comment)
            ret_tr = format_return_tr(ret_raw, comment, status_low)

            upd_raw = str(inj.get("date") or "").strip()
            age_hours = 9999.0
            if upd_raw:
                try:
                    dt_u = datetime.fromisoformat(upd_raw.replace("Z", "+00:00")).astimezone(TR_TZ)
                    age_hours = max(0.0, (now_tr - dt_u).total_seconds() / 3600.0)
                except Exception:
                    pass

            st = all_stats_map.get(pid) if pid else None
            ppg = st["pts"] if st else 0.0
            impact = (st["pts"] + st["reb"] * 0.6 + st["ast"] * 0.8) if st else 0.0
            is_known_star = norm_name_key(name) in KNOWN_STARS
            star_rank = impact + (24.0 if is_known_star else 0.0)

            all_entries.append({
                "pid": pid,
                "name": name,
                "team": tcode,
                "pos": pos,
                "status": status_tr,
                "statusKey": "out" if status_low in ("out", "suspension", "suspended") else "dtd",
                "type": inj_label,
                "icon": icon,
                "ret": ret_tr,
                "ageHours": age_hours,
                "inActiveGame": tcode in active_teams,
                "starRank": star_rank,
                "ppg": ppg,
                "isKnownStar": is_known_star,
            })

    # 1. Daily injuries: strictly updated within the last 24 hours
    daily_cands = [
        e for e in all_entries
        if e["ageHours"] <= 24.0
    ]
    daily_cands.sort(key=lambda e: (0 if e["inActiveGame"] else 1, -e["starRank"], e["ageHours"]))
    daily_list = [
        [e["pid"], e["name"], e["team"], e["pos"], e["status"], e["statusKey"], e["type"], e["icon"], e["ret"]]
        for e in daily_cands[:14]
    ]

    # 2. General star injuries: top players across the entire league who are currently injured
    star_cands = [
        e for e in all_entries
        if e["isKnownStar"] or e["ppg"] >= 14.5 or e["starRank"] >= 22.0
    ]
    star_cands.sort(key=lambda e: (-e["starRank"], 0 if e["statusKey"] == "out" else 1))
    stars_list = [
        [e["pid"], e["name"], e["team"], e["pos"], e["status"], e["statusKey"], e["type"], e["icon"], e["ret"]]
        for e in star_cands[:14]
    ]

    print(f"Injuries parsed: {len(all_entries)} total -> {len(daily_list)} daily, {len(stars_list)} stars")
    by_team = {}
    for e in all_entries:
        if e["team"]:
            by_team.setdefault(e["team"], []).append((e["pid"], e["name"], e["pos"], e["type"], e["statusKey"]))
    return {"daily": daily_list, "stars": stars_list}, by_team


def update_player_history(existing_phist, prev_games, det_list, now_tr: datetime):
    phist = {k: list(v) for k, v in (existing_phist or {}).items() if isinstance(v, list)}
    date_lbl = f"{now_tr.day} {AY_SHORT[now_tr.month - 1]}"
    for idx, g in enumerate(prev_games or []):
        d = det_list[idx] if idx < len(det_list or []) else None
        if not d or not isinstance(d, dict):
            continue
        away_c, home_c, away_q, home_q = g
        a_tot = sum(int(x) for x in away_q)
        h_tot = sum(int(x) for x in home_q)
        for ti, p_str in enumerate(d.get("p") or []):
            is_home = ti == 1
            opp = away_c if is_home else home_c
            at_vs = "vs" if is_home else "@"
            my_s, op_s = (h_tot, a_tot) if is_home else (a_tot, h_tot)
            ot_n = max(len(away_q), len(home_q)) - 4
            ot_sfx = "" if ot_n <= 0 else (" OT" if ot_n == 1 else f" {ot_n}OT")
            res = f"{'G' if my_s > op_s else 'M'} {my_s}-{op_s}{ot_sfx}"
            for row_s in str(p_str).split(";"):
                if not row_s:
                    continue
                c = row_s.split(",")
                if len(c) < 12:
                    continue
                name = c[0]
                hid = c[12] if len(c) > 12 and c[12] else ""
                key = hid or name
                entry = [date_lbl, at_vs, opp, res, c[1], c[2], c[3], c[4], c[5], c[6], c[8], c[9]]
                lst = phist.get(key, [])
                if not any(x[0] == date_lbl and x[2] == opp for x in lst):
                    lst.insert(0, entry)
                    phist[key] = lst[:82]
    return phist


def source_label(url: str, byline: str, default: str = "ESPN") -> str:
    host = (urlparse(url).netloc or "").lower()
    if "yahoo." in host:
        return "Yahoo Sports"
    if "espn." in host:
        return "ESPN"
    if "nba.com" in host:
        return "NBA.com"
    if "apnews.com" in host:
        return "AP"
    if byline:
        return byline.split(",")[0][:24].strip() or default
    return default


def extract_snippet_from_html(page_html: str, headline: str = "") -> str:
    if not page_html:
        return ""
    head_norm = re.sub(r"[^a-z0-9]+", "", headline.lower())[:40]
    meta_patterns = [
        r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:description["\']',
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']description["\']',
        r'<meta[^>]+name=["\']twitter:description["\'][^>]+content=["\']([^"\']+)["\']',
    ]
    for pat in meta_patterns:
        m = re.search(pat, page_html, flags=re.I)
        if m:
            cand = strip_html(m.group(1))
            cand_norm = re.sub(r"[^a-z0-9]+", "", cand.lower())[:40]
            if len(cand) >= 45 and cand_norm != head_norm and "cookie" not in cand.lower():
                return cand
    for pm in re.finditer(r"<p[^>]*>(.*?)</p>", page_html, flags=re.I | re.S):
        cand = strip_html(pm.group(1))
        if len(cand) >= 65 and not any(
            bad in cand.lower() for bad in ("cookie", "subscribe", "sign up", "terms of", "privacy policy")
        ):
            return cand[:260]
    return ""


NBA_BAD_PARA = (
    "cookie", "subscribe", "sign up", "privacy policy", "terms of", "all rights reserved",
    "newsletter", "advertisement", "download the app", "follow us on", "click here",
)


def extract_jsonld_body_nba(page_html: str) -> str:
    if not page_html:
        return ""
    best = ""
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page_html, flags=re.I | re.S):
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
    sents = re.split(r"(?<=[.!?])\s+(?=[A-Z'])", re.sub(r"\s+", " ", best).strip())
    chunks = [" ".join(sents[i:i + 3]) for i in range(0, len(sents), 3)]
    return "\n\n".join(chunks)[:12000]


def extract_article_body_html(page_html: str, max_chars: int = 12000, max_paras: int = 35) -> str:
    if not page_html:
        return ""
    ld_body = extract_jsonld_body_nba(page_html)
    cleaned = re.sub(
        r"<(?:script|style|nav|header|footer|aside|form|noscript|iframe|svg)[^>]*>.*?</(?:script|style|nav|header|footer|aside|form|noscript|iframe|svg)>",
        " ",
        str(page_html),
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
    total = 0
    for pm in re.finditer(r"<(?:p|blockquote|h2|h3)[^>]*>(.*?)</(?:p|blockquote|h2|h3)>", scope, flags=re.I | re.S):
        p = strip_html(pm.group(1))
        if len(p) < 28:
            continue
        low = p.lower()
        if any(b in low for b in NBA_BAD_PARA):
            continue
        k = re.sub(r"[^a-z0-9]+", "", low)[:48]
        if not k or k in seen:
            continue
        seen.add(k)
        paras.append(p)
        total += len(p)
        if len(paras) >= max_paras or total >= max_chars:
            break
    html_body = "\n\n".join(paras)
    return ld_body if len(ld_body) > len(html_body) + 150 else html_body


def fetch_article_snippet(url: str, headline: str = "") -> str:
    try:
        r = requests.get(url, headers=HTML_HEADERS, timeout=12, allow_redirects=True)
        if r.status_code == 200 and r.text:
            return extract_snippet_from_html(r.text, headline)
    except Exception as exc:
        print(f"Snippet fetch skipped ({url[:45]}): {exc}")
    return ""


def fetch_article_body(url: str) -> str:
    try:
        r = requests.get(url, headers=HTML_HEADERS, timeout=12, allow_redirects=True)
        if r.status_code == 200 and r.text:
            return extract_article_body_html(r.text)
    except Exception as exc:
        print(f"NBA body fetch skipped ({url[:45]}): {exc}")
    return ""


def fetch_espn_news(limit: int = 4):
    url = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/news"
    items = []
    try:
        data = fetch_json(url, params={"limit": 12})
        for art in data.get("articles") or []:
            headline = strip_html(art.get("headline") or "")
            desc = strip_html(art.get("description") or "")
            link = (((art.get("links") or {}).get("web") or {}).get("href") or "").strip()
            if not headline or not link.startswith("https://"):
                continue
            if len(desc) < 45:
                extra = fetch_article_snippet(link, headline)
                if extra:
                    desc = extra
            items.append({
                "title": headline,
                "summary": desc,
                "src": source_label(link, art.get("byline", ""), "ESPN"),
                "url": link,
            })
            if len(items) >= limit:
                break
    except Exception as exc:
        print(f"ESPN news error: {exc}")
    return items


def fetch_yahoo_news(limit: int = 4):
    urls = [
        "https://sports.yahoo.com/nba/rss.xml",
        "https://sports.yahoo.com/nba/rss/",
    ]
    xml_text = ""
    for u in urls:
        try:
            r = requests.get(u, headers=RSS_HEADERS, timeout=20)
            r.raise_for_status()
            if "<item>" in r.text:
                xml_text = r.text
                break
        except Exception as exc:
            print(f"Yahoo RSS error ({u}): {exc}")

    if not xml_text:
        return []

    items = []
    try:
        root = ET.fromstring(xml_text)
        for item in root.findall(".//item"):
            headline = strip_html(item.findtext("title") or "")
            desc = strip_html(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip()
            if not headline or not link.startswith("https://"):
                continue
            if desc.lower().startswith(headline.lower()):
                desc = desc[len(headline):].lstrip(" .:-–—")
            if len(desc) < 45:
                extra = fetch_article_snippet(link, headline)
                if extra:
                    desc = extra
            items.append({
                "title": headline,
                "summary": desc,
                "src": "Yahoo Sports",
                "url": link,
            })
            if len(items) >= limit:
                break
    except Exception as exc:
        print(f"Yahoo RSS parse error: {exc}")
    return items


def interleave_news(espn_items, yahoo_items, total_limit: int = 8):
    merged = []
    seen_urls = set()
    seen_titles = set()
    max_len = max(len(espn_items), len(yahoo_items))
    for i in range(max_len):
        for bucket in (espn_items, yahoo_items):
            if i < len(bucket):
                it = bucket[i]
                norm_t = re.sub(r"[^a-z0-9]+", "", it["title"].lower())[:36]
                if it["url"] in seen_urls or (norm_t and norm_t in seen_titles):
                    continue
                seen_urls.add(it["url"])
                seen_titles.add(norm_t)
                merged.append(it)
                if len(merged) >= total_limit:
                    return merged
    return merged


def make_teaser_tr(summary_tr: str, title_tr: str) -> str:
    s = re.sub(r"\s+", " ", (summary_tr or "").strip())
    if not s:
        return "Gelişmenin tüm ayrıntıları ve perde arkası haberin devamında."
    if len(s) > 220:
        cut = s[:215].rsplit(" ", 1)[0].rstrip(" ,;:-")
        if not cut.endswith((".", "!", "?")):
            cut += "…"
        return cut
    if not s.endswith((".", "!", "?", "…")):
        s += "."
    return s


def translate_text_tr(text: str):
    text = (text or "").strip()
    if not text:
        return "", "empty"
    try:
        r = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "en", "tl": "tr", "dt": "t", "q": text},
            headers={"User-Agent": HEADERS["User-Agent"]},
            timeout=15,
        )
        r.raise_for_status()
        arr = r.json()
        if isinstance(arr, list) and arr and isinstance(arr[0], list):
            joined = "".join(seg[0] for seg in arr[0] if isinstance(seg, list) and seg and seg[0])
            if joined.strip():
                return joined.strip(), "gtx"
    except Exception as exc:
        print(f"GTX translate failed: {exc}")

    try:
        from deep_translator import GoogleTranslator
        out = GoogleTranslator(source="en", target="tr").translate(text)
        if out and out.strip():
            return out.strip(), "deep_google"
    except Exception as exc:
        print(f"deep_translator Google failed: {exc}")

    try:
        from deep_translator import MyMemoryTranslator
        out = MyMemoryTranslator(source="en-US", target="tr-TR").translate(text[:480])
        if out and out.strip():
            return out.strip(), "mymemory"
    except Exception as exc:
        print(f"MyMemory translate failed: {exc}")

    return text, "none"


def translate_with_gemini(items, api_key: str):
    out = []
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    for start in range(0, len(items), 4):
        chunk = items[start:start + 4]
        prompt = (
            "Aşağıdaki NBA haberlerini Türk basketbol takipçileri için akıcı ve doğal Türkçeye çevir.\n"
            "- title: kısa, net Türkçe başlık.\n"
            "- summary: 1-2 cümlelik kısa özet.\n"
            "- body: haberin tam metnini paragraflar halinde (paragraflar arası \\n\\n ile) akıcı Türkçeye çevir.\n"
            "- Oyuncu, takım ve NBA terimlerini doğal kullan.\n"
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
        resp = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.35},
            },
            timeout=50,
        )
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)
        if len(parsed) != len(chunk):
            raise ValueError("Gemini output length mismatch")
        for i, it in enumerate(chunk):
            t_tr = parsed[i]["title"].strip()
            s_tr = parsed[i]["summary"].strip()
            b_tr = (parsed[i].get("body") or s_tr).strip()
            out.append([t_tr, s_tr, it["src"], it["url"], "", b_tr])
    print(f"News translated via Gemini ({len(out)} items)")
    return out


def translate_news_fallback(items):
    out = []
    methods = set()
    for it in items:
        title_tr, m1 = translate_text_tr(it["title"])
        methods.add(m1)
        time.sleep(0.15)
        summary_tr, m2 = translate_text_tr(it["summary"]) if it["summary"] else ("", "empty")
        methods.add(m2)
        time.sleep(0.15)
        teaser_tr = make_teaser_tr(summary_tr, title_tr)
        raw_body = it.get("body") or ""
        if len(raw_body) > len(it["summary"]) + 40:
            paras = [p.strip() for p in raw_body.split("\n\n") if p.strip()][:10]
            tr_paras = []
            for p in paras:
                tp, _ = translate_text_tr(p[:1400])
                if tp:
                    tr_paras.append(tp)
                time.sleep(0.15)
            body_tr = "\n\n".join(tr_paras) or teaser_tr
        else:
            body_tr = teaser_tr
        out.append([title_tr, teaser_tr, it["src"], it["url"], "", body_tr])
    print(f"News translated via fallback methods: {sorted(methods)}")
    return out


def fetch_news(fallback_news):
    try:
        espn_items = fetch_espn_news(limit=4)
        yahoo_items = fetch_yahoo_news(limit=4)
        print(f"News fetched: {len(espn_items)} ESPN, {len(yahoo_items)} Yahoo Sports")
        raw_items = interleave_news(espn_items, yahoo_items, total_limit=8)
        if not raw_items:
            return fallback_news
        out = []
        for it in raw_items:
            b = fetch_article_body(it["url"])
            body = b if len(b) > len(it["summary"]) else it["summary"]
            summary = it["summary"] or (body.split("\n\n")[0][:260] if body else "")
            out.append([it["title"], summary, it["src"], it["url"], "", body])
        print(f"NBA news saved in original English ({len(out)} full articles)")
        return out
    except Exception as exc:
        print(f"News fetch failed, preserving previous news: {exc}")
        return fallback_news



TR_MONTH_NAME_TO_NUM = {
    "ocak": 1, "şubat": 2, "subat": 2, "mart": 3, "nisan": 4,
    "mayıs": 5, "mayis": 5, "haziran": 6, "temmuz": 7,
    "ağustos": 8, "agustos": 8, "eylül": 9, "eylul": 9,
    "ekim": 10, "kasım": 11, "kasim": 11, "aralık": 12, "aralik": 12,
}

# Official 2027 FIA Formula 1 Calendar (Qualifying & Race in Turkey Time, UTC+3)
F1_2027_FALLBACK = [
    ["2027-03-13", "19:00", "Sıralama", "Bahreyn GP", "Sakhir", "🇧🇭"],
    ["2027-03-14", "18:00", "Yarış", "Bahreyn GP", "Sakhir", "🇧🇭"],
    ["2027-03-20", "20:00", "Sıralama", "Suudi Arabistan GP", "Cidde", "🇸🇦"],
    ["2027-03-21", "21:00", "Yarış", "Suudi Arabistan GP", "Cidde", "🇸🇦"],
    ["2027-04-03", "08:00", "Sıralama", "Avustralya GP", "Melbourne", "🇦🇺"],
    ["2027-04-04", "08:00", "Yarış", "Avustralya GP", "Melbourne", "🇦🇺"],
    ["2027-04-10", "09:00", "Sıralama", "Japonya GP", "Suzuka", "🇯🇵"],
    ["2027-04-11", "09:00", "Yarış", "Japonya GP", "Suzuka", "🇯🇵"],
    ["2027-04-17", "11:00", "Sıralama", "Çin GP", "Şanghay", "🇨🇳"],
    ["2027-04-18", "10:00", "Yarış", "Çin GP", "Şanghay", "🇨🇳"],
    ["2027-05-01", "23:00", "Sıralama", "Miami GP", "Miami", "🇺🇸"],
    ["2027-05-02", "23:00", "Yarış", "Miami GP", "Miami", "🇺🇸"],
    ["2027-05-22", "23:00", "Sıralama", "Kanada GP", "Montreal", "🇨🇦"],
    ["2027-05-23", "22:00", "Yarış", "Kanada GP", "Montreal", "🇨🇦"],
    ["2027-06-05", "17:00", "Sıralama", "Monako GP", "Monte Carlo", "🇲🇨"],
    ["2027-06-06", "16:00", "Yarış", "Monako GP", "Monte Carlo", "🇲🇨"],
    ["2027-06-19", "18:00", "Sıralama", "Portekiz GP", "Portimão", "🇵🇹"],
    ["2027-06-20", "17:00", "Yarış", "Portekiz GP", "Portimão", "🇵🇹"],
    ["2027-07-03", "18:00", "Sıralama", "Britanya GP", "Silverstone", "🇬🇧"],
    ["2027-07-04", "17:00", "Yarış", "Britanya GP", "Silverstone", "🇬🇧"],
    ["2027-07-10", "17:00", "Sıralama", "Avusturya GP", "Red Bull Ring", "🇦🇹"],
    ["2027-07-11", "16:00", "Yarış", "Avusturya GP", "Red Bull Ring", "🇦🇹"],
    ["2027-07-24", "17:00", "Sıralama", "Belçika GP", "Spa-Francorchamps", "🇧🇪"],
    ["2027-07-25", "16:00", "Yarış", "Belçika GP", "Spa-Francorchamps", "🇧🇪"],
    ["2027-07-31", "17:00", "Sıralama", "Macaristan GP", "Hungaroring", "🇭🇺"],
    ["2027-08-01", "16:00", "Yarış", "Macaristan GP", "Hungaroring", "🇭🇺"],
    ["2027-09-04", "17:00", "Sıralama", "İtalya GP", "Monza", "🇮🇹"],
    ["2027-09-05", "16:00", "Yarış", "İtalya GP", "Monza", "🇮🇹"],
    ["2027-09-11", "17:00", "Sıralama", "İspanya GP", "Madrid", "🇪🇸"],
    ["2027-09-12", "16:00", "Yarış", "İspanya GP", "Madrid", "🇪🇸"],
    ["2027-09-25", "15:00", "Sıralama", "Azerbaycan GP", "Bakü", "🇦🇿"],
    ["2027-09-26", "14:00", "Yarış", "Azerbaycan GP", "Bakü", "🇦🇿"],
    ["2027-10-02", "16:00", "Sıralama", "Türkiye GP", "İstanbul Park", "🇹🇷"],
    ["2027-10-03", "15:00", "Yarış", "Türkiye GP", "İstanbul Park", "🇹🇷"],
    ["2027-10-09", "16:00", "Sıralama", "Singapur GP", "Marina Bay", "🇸🇬"],
    ["2027-10-10", "15:00", "Yarış", "Singapur GP", "Marina Bay", "🇸🇬"],
    ["2027-10-24", "00:00", "Sıralama", "ABD GP", "Austin", "🇺🇸"],
    ["2027-10-24", "23:00", "Yarış", "ABD GP", "Austin", "🇺🇸"],
    ["2027-10-31", "00:00", "Sıralama", "Meksika GP", "Mexico City", "🇲🇽"],
    ["2027-10-31", "23:00", "Yarış", "Meksika GP", "Mexico City", "🇲🇽"],
    ["2027-11-06", "21:00", "Sıralama", "Brezilya GP", "Interlagos", "🇧🇷"],
    ["2027-11-07", "20:00", "Yarış", "Brezilya GP", "Interlagos", "🇧🇷"],
    ["2027-11-20", "07:00", "Sıralama", "Las Vegas GP", "Las Vegas", "🇺🇸"],
    ["2027-11-21", "07:00", "Yarış", "Las Vegas GP", "Las Vegas", "🇺🇸"],
    ["2027-12-04", "21:00", "Sıralama", "Katar GP", "Lusail", "🇶🇦"],
    ["2027-12-05", "19:00", "Yarış", "Katar GP", "Lusail", "🇶🇦"],
    ["2027-12-11", "17:00", "Sıralama", "Abu Dabi GP", "Yas Marina", "🇦🇪"],
    ["2027-12-12", "16:00", "Yarış", "Abu Dabi GP", "Yas Marina", "🇦🇪"],
]

F1_COUNTRY_TR = {
    "Bahrain": ("Bahreyn GP", "🇧🇭"),
    "Saudi Arabia": ("Suudi Arabistan GP", "🇸🇦"),
    "Australia": ("Avustralya GP", "🇦🇺"),
    "Japan": ("Japonya GP", "🇯🇵"),
    "China": ("Çin GP", "🇨🇳"),
    "USA": ("ABD GP", "🇺🇸"),
    "United States": ("ABD GP", "🇺🇸"),
    "Canada": ("Kanada GP", "🇨🇦"),
    "Monaco": ("Monako GP", "🇲🇨"),
    "Portugal": ("Portekiz GP", "🇵🇹"),
    "UK": ("Britanya GP", "🇬🇧"),
    "Great Britain": ("Britanya GP", "🇬🇧"),
    "Austria": ("Avusturya GP", "🇦🇹"),
    "Belgium": ("Belçika GP", "🇧🇪"),
    "Hungary": ("Macaristan GP", "🇭🇺"),
    "Netherlands": ("Hollanda GP", "🇳🇱"),
    "Italy": ("İtalya GP", "🇮🇹"),
    "Spain": ("İspanya GP", "🇪🇸"),
    "Azerbaijan": ("Azerbaycan GP", "🇦🇿"),
    "Turkey": ("Türkiye GP", "🇹🇷"),
    "Türkiye": ("Türkiye GP", "🇹🇷"),
    "Singapore": ("Singapur GP", "🇸🇬"),
    "Mexico": ("Meksika GP", "🇲🇽"),
    "Brazil": ("Brezilya GP", "🇧🇷"),
    "Qatar": ("Katar GP", "🇶🇦"),
    "UAE": ("Abu Dabi GP", "🇦🇪"),
}


def _infer_year_for_month(month: int, now_tr: datetime) -> int:
    year = now_tr.year
    if month < now_tr.month - 6:
        year += 1
    elif month > now_tr.month + 6:
        year -= 1
    return year


def _parse_dated_ssport_html(page_html: str, now_tr: datetime, default_channel="S Sport"):
    """Extract dated S Sport NBA fixtures: list of (iso_date, hhmm, code1, code2, channel)."""
    if not page_html:
        return []
    vis = re.sub(r"<script[^>]*>.*?</script>", "\n", page_html, flags=re.I | re.S)
    vis = re.sub(r"<style[^>]*>.*?</style>", "\n", vis, flags=re.I | re.S)
    vis = re.sub(r"</?(?:p|li|h[1-6]|div|br|tr|td|section|article)[^>]*>", "\n", vis, flags=re.I)
    vis = html.unescape(re.sub(r"<[^>]+>", " ", vis))
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in vis.splitlines()]
    lines = [ln for ln in lines if ln]

    team_names_sorted = sorted(TEAM_NAME_TO_CODE.keys(), key=len, reverse=True)
    team_alt = "|".join(re.escape(tn) for tn in team_names_sorted)
    pair_re = re.compile(rf"\b({team_alt})\s*(?:vs\.?\s*[-–—]?|[-–—@])\s*({team_alt})\b", re.I)
    month_alt = "|".join(sorted(TR_MONTH_NAME_TO_NUM.keys(), key=len, reverse=True))
    date_tr_re = re.compile(rf"\b(\d{{1,2}})\s+({month_alt})(?:\s+(20\d{{2}}))?\b", re.I)
    date_num_re = re.compile(r"\b(\d{1,2})[./](\d{1,2})(?:[./](20\d{2}))?\b")
    time_re = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")

    results = []
    cur_date = None
    for idx, line in enumerate(lines):
        # Update current date if line has a Turkish or numeric date
        dm = date_tr_re.search(line)
        if dm:
            day = int(dm.group(1))
            mon = TR_MONTH_NAME_TO_NUM.get(dm.group(2).lower(), 0)
            yr = int(dm.group(3)) if dm.group(3) else _infer_year_for_month(mon, now_tr)
            if 1 <= day <= 31 and 1 <= mon <= 12:
                try:
                    cur_date = datetime(yr, mon, day).strftime("%Y-%m-%d")
                except ValueError:
                    pass
        else:
            dn = date_num_re.search(line)
            if dn:
                day, mon = int(dn.group(1)), int(dn.group(2))
                yr = int(dn.group(3)) if dn.group(3) else _infer_year_for_month(mon, now_tr)
                if 1 <= day <= 31 and 1 <= mon <= 12:
                    try:
                        cur_date = datetime(yr, mon, day).strftime("%Y-%m-%d")
                    except ValueError:
                        pass

        pm = pair_re.search(line)
        if not pm:
            continue
        c1 = TEAM_NAME_TO_CODE.get(re.sub(r"\s+", " ", pm.group(1)).strip().lower())
        c2 = TEAM_NAME_TO_CODE.get(re.sub(r"\s+", " ", pm.group(2)).strip().lower())
        if not c1 or not c2 or c1 == c2:
            continue

        # Check if time is already on this line; only look ahead 1 line when time is missing (hero card layout)
        tm_here = time_re.search(line)
        next_line = lines[idx + 1] if idx + 1 < len(lines) else ""
        window = line if tm_here else (line + " " + next_line)

        ev_date = cur_date
        if not tm_here and next_line:
            dm2 = date_tr_re.search(next_line)
            if dm2:
                day = int(dm2.group(1))
                mon = TR_MONTH_NAME_TO_NUM.get(dm2.group(2).lower(), 0)
                yr = int(dm2.group(3)) if dm2.group(3) else _infer_year_for_month(mon, now_tr)
                if 1 <= day <= 31 and 1 <= mon <= 12:
                    try:
                        ev_date = datetime(yr, mon, day).strftime("%Y-%m-%d")
                    except ValueError:
                        pass

        tm = tm_here or time_re.search(next_line)
        if not ev_date or not tm:
            continue
        hhmm = f"{int(tm.group(1)):02d}:{tm.group(2)}"
        low_win = window.lower()
        if "s sport plus" in low_win and re.search(r"s sport(?!\s*plus)", low_win):
            ch = "S Sport / S Sport Plus"
        elif "s sport plus" in low_win:
            ch = "S Sport Plus"
        elif "s sport 2" in low_win:
            ch = "S Sport 2"
        else:
            ch = default_channel
        results.append((ev_date, hhmm, c1, c2, ch))
    return results


def fetch_ssport_calendar(now_tr: datetime, existing_list, upcoming_tuples, tr_tv):
    """Build & persist monthly calendar of all scheduled S Sport NBA broadcasts."""
    # 1) Fetch ESPN upcoming 10-day schedule so we know exact away @ home order
    espn_order = {}  # (date_iso, frozenset({a,h})) -> (away, home, hhmm)
    base = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
    for ahead in range(0, 11):
        target = (now_tr + timedelta(days=ahead)).strftime("%Y%m%d")
        try:
            sb = fetch_json(f"{base}/scoreboard", params={"dates": target}, retries=1)
        except Exception:
            continue
        for ev in sb.get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            comps = comp.get("competitors") or []
            home = next((c for c in comps if c.get("homeAway") == "home"), None)
            away = next((c for c in comps if c.get("homeAway") == "away"), None)
            raw_date = ev.get("date") or comp.get("date")
            if not (home and away and raw_date):
                continue
            try:
                dt_tr = datetime.fromisoformat(raw_date.replace("Z", "+00:00")).astimezone(TR_TZ)
            except Exception:
                continue
            a = norm_abbr((away.get("team") or {}).get("abbreviation", ""))
            h = norm_abbr((home.get("team") or {}).get("abbreviation", ""))
            if a and h:
                d_iso = dt_tr.strftime("%Y-%m-%d")
                espn_order[(d_iso, frozenset((a, h)))] = (a, h, dt_tr.strftime("%H:%M"))

    # 2) Seed from existing calendar (retain last 35 days + future)
    cutoff = (now_tr - timedelta(days=35)).strftime("%Y-%m-%d")
    merged = {}  # (date_iso, frozenset({a,h})) -> [date_iso, hhmm, away, home, ch]
    for item in (existing_list or []):
        if isinstance(item, list) and len(item) >= 4 and str(item[0]) >= cutoff:
            d, t, a, h = str(item[0]), str(item[1]), str(item[2]), str(item[3])
            ch = str(item[4]) if len(item) >= 5 else "S Sport"
            merged[(d, frozenset((a, h)))] = [d, t, a, h, ch]

    # 3) Add today/tomorrow's confirmed tr_tv matches
    for dt_tr, a, h in (upcoming_tuples or []):
        key_tv = f"{a}@{h}"
        chs = (tr_tv or {}).get(key_tv) or (tr_tv or {}).get(f"{h}@{a}")
        if chs:
            d = dt_tr.strftime("%Y-%m-%d")
            t = dt_tr.strftime("%H:%M")
            merged[(d, frozenset((a, h)))] = [d, t, a, h, " / ".join(chs)]

    # 4) Scrape S Sport Plus NBA page & Sporekrani for full upcoming S Sport NBA schedule
    sources = [
        ("https://www.ssportplus.com/nba/", "S Sport"),
        ("https://www.sporekrani.com/home/channel/s-sport", "S Sport"),
        ("https://www.sporekrani.com/home/channel/s-sport-plus", "S Sport Plus"),
        ("https://www.sporekrani.com/home/channel/s-sport-2", "S Sport 2"),
    ]
    for url, def_ch in sources:
        try:
            r = requests.get(url, headers=HTML_HEADERS, timeout=15, allow_redirects=True)
            if r.status_code != 200 or not r.text:
                continue
            parsed = _parse_dated_ssport_html(r.text, now_tr, default_channel=def_ch)
            for d, t, c1, c2, ch in parsed:
                if d < cutoff:
                    continue
                pair = frozenset((c1, c2))
                # Resolve exact away @ home using ESPN if available (Turkish sites often list Home – Away)
                if (d, pair) in espn_order:
                    a, h, espn_t = espn_order[(d, pair)]
                    t = espn_t or t
                else:
                    # Turkish broadcast listings typically put Home first, Away second
                    a, h = c2, c1
                merged[(d, pair)] = [d, t, a, h, ch]
        except Exception as exc:
            print(f"S Sport calendar source skipped ({url}): {exc}")

    out = sorted(merged.values(), key=lambda x: (x[0], x[1], x[2]))
    print(f"S Sport NBA calendar entries: {len(out)}")
    return out


def fetch_f1_calendar(now_tr: datetime, existing_list):
    """Fetch F1 Qualifying & Race schedule in Turkey Time (UTC+3) via Jolpica API with 2027 fallback."""
    years = [now_tr.year]
    if now_tr.month >= 10:
        years.append(now_tr.year + 1)

    events = []
    seen = set()

    def add_ev(d_iso, hhmm, kind, gp_name, circuit, flag):
        k = (d_iso, kind, gp_name)
        if k not in seen:
            seen.add(k)
            events.append([d_iso, hhmm, kind, gp_name, circuit, flag])

    for yr in years:
        try:
            data = fetch_json(f"https://api.jolpi.ca/ergast/f1/{yr}.json", retries=2)
            races = (((data or {}).get("MRData") or {}).get("RaceTable") or {}).get("Races") or []
            for r in races:
                loc = ((r.get("Circuit") or {}).get("Location") or {})
                country = loc.get("country") or ""
                locality = loc.get("locality") or (r.get("Circuit") or {}).get("circuitName") or ""
                rname = r.get("raceName") or ""
                if "Miami" in rname:
                    gp_tr, flag = "Miami GP", "🇺🇸"
                elif "Las Vegas" in rname:
                    gp_tr, flag = "Las Vegas GP", "🇺🇸"
                elif country in F1_COUNTRY_TR:
                    gp_tr, flag = F1_COUNTRY_TR[country]
                else:
                    gp_tr, flag = rname.replace("Grand Prix", "GP"), "🏁"

                # Qualifying
                q = r.get("Qualifying") or {}
                if q.get("date") and q.get("time"):
                    try:
                        dt_q = datetime.fromisoformat(f"{q['date']}T{q['time'].replace('Z', '+00:00')}").astimezone(TR_TZ)
                        add_ev(dt_q.strftime("%Y-%m-%d"), dt_q.strftime("%H:%M"), "Sıralama", gp_tr, locality, flag)
                    except Exception:
                        pass
                # Race
                if r.get("date") and r.get("time"):
                    try:
                        dt_r = datetime.fromisoformat(f"{r['date']}T{r['time'].replace('Z', '+00:00')}").astimezone(TR_TZ)
                        add_ev(dt_r.strftime("%Y-%m-%d"), dt_r.strftime("%H:%M"), "Yarış", gp_tr, locality, flag)
                    except Exception:
                        pass
        except Exception as exc:
            print(f"F1 calendar fetch skipped for {yr}: {exc}")

    # Ensure 2027 official FIA schedule is present if 2027 wasn't returned by Jolpica yet
    has_2027 = any(e[0].startswith("2027-") for e in events)
    if not has_2027:
        for row in F1_2027_FALLBACK:
            add_ev(*row)

    if not events and existing_list:
        return existing_list

    events.sort(key=lambda x: (x[0], x[1], x[2]))
    print(f"F1 calendar entries: {len(events)}")
    return events

def main():
    existing = {}
    if os.path.exists("nba-data.json"):
        try:
            with open("nba-data.json", "r", encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = {}

    now_tr = datetime.now(TR_TZ)
    team_map = fetch_espn_team_map()
    depth_by_id, depth_by_name = fetch_depth_positions(team_map)
    bio_map, roster_by_team = fetch_rosters_bio(team_map, depth_by_id, depth_by_name, existing.get("bio"))

    next_day, next_str, upcoming_tuples = fetch_next_games(now_tr)
    leaders, all_stats_map = fetch_leaders_and_player_stats(bio_map, existing)
    injuries, league_inj_by_team = fetch_injuries(
        now_tr,
        existing.get("prev", []),
        upcoming_tuples,
        bio_map,
        all_stats_map,
        existing,
    )
    prev_games, det_list = fetch_prev_games(
        now_tr, bio_map, depth_by_id, depth_by_name, league_inj_by_team, roster_by_team
    )

    if not prev_games and not next_str:
        raise RuntimeError("ESPN'den maç verisi alınamadı, mevcut nba-data.json korundu.")

    tr_tv = fetch_tr_broadcasts(upcoming_tuples)
    ssport_cal = fetch_ssport_calendar(now_tr, existing.get("ssportCal"), upcoming_tuples, tr_tv)
    f1_cal = fetch_f1_calendar(now_tr, existing.get("f1Cal"))
    standings = fetch_standings(existing.get("standings"))
    team_hist = fetch_team_histories(team_map, existing.get("teamHist"))
    player_hist = update_player_history(
        existing.get("playerHist"),
        prev_games if prev_games else existing.get("prev", []),
        det_list if prev_games else existing.get("det", []),
        now_tr,
    )
    news = fetch_news(existing.get("news", []))

    payload = {
        "u": int(time.time() * 1000),
        "when": fmt_tr_full(now_tr),
        "prev": prev_games if prev_games else existing.get("prev", []),
        "det": det_list if prev_games else existing.get("det", []),
        "nextDay": next_day,
        "next": next_str,
        "trTv": tr_tv,
        "ssportCal": ssport_cal,
        "f1Cal": f1_cal,
        "standings": standings,
        "injuries": injuries,
        "leaders": leaders,
        "teamHist": team_hist,
        "bio": bio_map,
        "playerHist": player_hist,
        "news": news,
    }

    with open("nba-data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(
        f"Updated nba-data.json: {len(payload['prev'])} prev games, "
        f"{len(payload['next'].split(',')) if payload['next'] else 0} upcoming, "
        f"{len(payload['trTv'])} TR broadcasts, "
        f"{len(payload['injuries']['daily'])} daily / {len(payload['injuries']['stars'])} star injuries, "
        f"{len(payload['news'])} news items."
    )


if __name__ == "__main__":
    main()
