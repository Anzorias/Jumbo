"""League-wide standings watcher. Run --plan without network or dependencies."""
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

TR = timezone(timedelta(hours=3))
LEAGUES = ("tur.1", "uefa.champions", "euroleague")
STATE = Path("standings-watch.json")
DATA = Path("fenerbahce-data.json")
DISCOVERY = 6 * 3600
HISTORY = 7 * 86400
RETRIES = (300, 600, 1200, 2400, 3600)


def read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path, data):
    if read(path) != data:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        tmp.replace(path)


def league_season(key, now):
    return now.year if now.month >= (8 if key == "euroleague" else 7) else now.year - 1


def due(state, now):
    return [key for key in LEAGUES if
            state.get(key, {}).get("season") != league_season(key, now)
            or state.get(key, {}).get("next", 0) <= now.timestamp()]


def timestamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return int((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp())
    except (ValueError, TypeError):
        return 0


def integer(value):
    try:
        if isinstance(value, dict):
            value = value.get("value", value.get("displayValue"))
        return int(value)
    except (ValueError, TypeError):
        return None


def espn_game(event, key):
    comp = (event.get("competitions") or [{}])[0]
    status = (comp.get("status") or event.get("status") or {}).get("type") or {}
    stamp = timestamp(comp.get("date") or event.get("date"))
    ident = str(event.get("id") or "")
    if not stamp or not ident:
        return None
    dt = datetime.fromtimestamp(stamp, TR)
    # CL standings cover the league phase, not qualifiers or knockout rounds.
    if key == "uefa.champions":
        if dt.month not in (9, 10, 11, 12, 1):
            return None
        phase = str((event.get("season") or {}).get("slug") or "").lower()
        if any(x in phase for x in ("qualif", "knockout", "playoff", "play-off")):
            return None
    name = str(status.get("name") or "").upper()
    stopped = any(x in name for x in ("CANCEL", "POSTPON", "ABANDON", "SUSPEND"))
    teams = {c.get("homeAway"): c for c in comp.get("competitors") or []}
    home, away = teams.get("home", {}), teams.get("away", {})
    h, a = str((home.get("team") or {}).get("id") or ""), str((away.get("team") or {}).get("id") or "")
    if not h or not a:
        return None
    hs, ass = integer(home.get("score")), integer(away.get("score"))
    final = bool(status.get("completed")) and not stopped and None not in (hs, ass)
    item = {"id": ident, "at": stamp, "h": h, "a": a, "final": final, "stopped": stopped}
    if final:
        item.update(hs=hs, as_=ass)
    return item


def el_game(game, fb):
    if not fb.regular_game(game):
        return None
    stamp = timestamp(game.get("utcDate") or game.get("date"))
    ident = str(game.get("gameCode") or game.get("id") or "")
    if not stamp or not ident:
        return None
    h, a = game.get("local") or {}, game.get("road") or {}
    hc, ac = str((h.get("club") or {}).get("code") or "").upper(), str((a.get("club") or {}).get("code") or "").upper()
    if not hc or not ac:
        return None
    hs, ass = integer(h.get("score")), integer(a.get("score"))
    status = str(game.get("status") or "").upper()
    stopped = any(x in status for x in ("CANCEL", "POSTPON", "ABANDON"))
    final = bool(game.get("played")) and not stopped and None not in (hs, ass) and hs != ass
    item = {"id": ident, "at": stamp, "h": hc, "a": ac, "final": final, "stopped": stopped}
    if final:
        item.update(hs=hs, as_=ass)
    return item


def espn_json(url, params=None):
    import requests
    r = requests.get(url, params=params, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=25)
    r.raise_for_status()
    return r.json()


def date_ranges(first, last):
    while first <= last:
        end = min(last, (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
        yield first, end
        first = end + timedelta(days=1)


def football_games(key, now, entry):
    today = now.date()
    full = not entry.get("historyAt") or now.timestamp() - entry["historyAt"] >= (DISCOVERY if entry.get("retryAt") else HISTORY)
    start = today.replace(year=league_season(key, now), month=9 if key == "uefa.champions" else 7, day=1)
    first = start if full else max(start, today - timedelta(days=2))
    last = today + timedelta(days=3)
    if key == "uefa.champions":
        last = min(last, start.replace(year=start.year+1, month=1, day=31))
    games = dict(entry.get("games") or {})
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{key}/scoreboard"
    for a,b in date_ranges(first,last):
        raw = espn_json(url, {"dates": f"{a:%Y%m%d}-{b:%Y%m%d}", "limit": 1000})
        if not isinstance(raw.get("events"), list):
            raise RuntimeError("Scoreboard response missing events")
        for event in raw["events"]:
            item = espn_game(event, key)
            if item:
                # A transient pre-game response must not roll back a confirmed final.
                if games.get(item["id"], {}).get("final") and not item["final"]:
                    continue
                games[item["id"]] = item
    return games, full


def signature(games):
    finals = [[g["id"],g["h"],g["a"],g["hs"],g["as_"]] for g in games.values() if g["final"]]
    return hashlib.sha256(json.dumps(sorted(finals), separators=(",", ":")).encode()).hexdigest()


def counts(games):
    result = {}
    for g in games.values():
        if not g["final"]:
            continue
        for team, own, opp in ((g["h"],g["hs"],g["as_"]), (g["a"],g["as_"],g["hs"])):
            row = result.setdefault(team,[0,0,0,0])
            row[0] += 1
            row[1 if own > opp else 2 if own == opp else 3] += 1
    return result


def football_current(rows, games):
    if not rows:
        return False
    actual = {r["id"]: r for r in rows}
    expected = counts(games)
    if not set(expected).issubset(actual):
        return False
    for key, row in actual.items():
        want = expected.get(key,[0,0,0,0])
        for name, value in zip(("played","won","drawn","lost"), want):
            if row.get(name) is not None and row[name] != value:
                return False
    return True


def next_check(games, now):
    # A match can finish earlier or later than usual. Start checking around
    # 75 minutes after kickoff; keep checking until final, for up to six hours.
    n = int(now.timestamp())
    times = [n + DISCOVERY]
    for g in games.values():
        if g["final"] or g["stopped"] or g["at"] + 6*3600 < n:
            continue
        times.append(max(n+300, g["at"]+75*60))
    return min(times)


def retry(entry, now, new=False):
    i = 0 if new else entry.get("attempt", 0)
    entry["attempt"] = min(i+1, len(RETRIES)-1)
    entry["retryAt"] = int(now.timestamp()) + RETRIES[min(i,len(RETRIES)-1)]


def update_football(key, payload, games, now, fb):
    rows = fb.parse_football_standings(espn_json(
        f"https://site.api.espn.com/apis/v2/sports/soccer/{key}/standings"), key)
    if not football_current(rows, games):
        print(f"{key}: ESPN table not yet consistent with completed league fixtures")
        return False
    football = payload.setdefault("football", {})
    tables = football.setdefault("tables", {})
    old = tables.get(key) or {}
    if rows != old.get("rows") or not old.get("updated"):
        tables[key] = {"rows": rows, "updated": int(now.timestamp()*1000)}
    if key == "tur.1":
        football["ranks"] = {r["id"]: r["rank"] for r in rows}
    return True


def update_el(payload, all_games, games, now, fb):
    logos = dict(payload.get("logos") or {})
    computed = fb.compute_el_table(all_games, logos)
    if len(computed) < 10:
        raise RuntimeError("Incomplete EuroLeague fixture response")
    expected = counts(games)
    # Compare normalized fixture results with calculated totals, including every club.
    if any([r[3],r[4],0,r[5]] != expected.get(r[1],[0,0,0,0]) for r in computed):
        raise RuntimeError("Inconsistent EuroLeague fixture data")
    previous = {r[1]:r[3] for r in payload.get("standings") or []}
    if payload.get("standingsSeason") == fb.current_season_code(now) and any(r[3] < previous.get(r[1],0) for r in computed):
        raise RuntimeError("EuroLeague fixture history regressed")
    rnd = max((fb.round_no(g) for g in all_games if g.get("played") and fb.regular_game(g)), default=0)
    rows, source = fb.fetch_standings(fb.current_season_code(now), rnd, computed, logos)
    if source == "official" and {r[1]:r[3:] for r in rows} != {r[1]:r[3:] for r in computed}:
        rows, source = computed, "computed"
    if rows != payload.get("standings") or source != payload.get("standingsSource") or not payload.get("standingsUpdated"):
        payload.update(standings=rows, standingsSource=source, standingsUpdated=int(now.timestamp()*1000),
                       ranks={r[1]:r[0] for r in rows}, logos=logos, standingsSeason=fb.current_season_code(now))
    # Publish calculated results immediately; retry official table separately.
    return source == "official"


def run(now=None, force=False):
    import update_fenerbahce as fb
    now = now or datetime.now(TR)
    n = int(now.timestamp())
    state, existing = read(STATE), read(DATA)
    # Deep copy because save_payload compares nested objects.
    payload = json.loads(json.dumps(existing))
    for key in LEAGUES if force else due(state, now):
        entry = state.get(key) or {}
        sy = league_season(key, now)
        if entry.get("season") != sy:
            entry = {"season": sy}
        state[key] = entry
        old_sig = entry.get("observed")
        try:
            if key == "euroleague":
                all_games = fb.fetch_all_el_games(fb.current_season_code(now))
                games = {g["id"]:g for raw in all_games if (g:=el_game(raw,fb))}
                old_finals = {k for k,v in (entry.get("games") or {}).items() if v["final"]}
                if not games or not old_finals.issubset({k for k,v in games.items() if v["final"]}):
                    raise RuntimeError("EuroLeague fixture history missing")
            else:
                games,full = football_games(key,now,entry)
                if full:
                    entry["historyAt"] = n
            sig = signature(games)
            new = sig != old_sig
            entry.update(games=games, observed=sig)
            needs = entry.get("applied") != sig
            # No matches and an existing table: don't request standings on empty days.
            # A first successful bootstrap establishes the baseline.
            if needs and (new or force or n >= entry.get("retryAt",0)):
                if not any(g["final"] for g in games.values()):
                    entry["applied"] = sig
                    entry.pop("retryAt",None)
                    entry.pop("attempt",None)
                else:
                    ok = update_el(payload,all_games,games,now,fb) if key=="euroleague" else update_football(key,payload,games,now,fb)
                    if ok:
                        entry["applied"] = sig
                        entry.pop("retryAt",None)
                        entry.pop("attempt",None)
                    else:
                        retry(entry,now,new)
            if not needs:
                entry.pop("retryAt",None)
                entry.pop("attempt",None)
            entry["next"] = int(min(next_check(games,now), entry.get("retryAt", float("inf"))))
            # Past retry timestamps must not cause an unconditional busy loop.
            if entry["next"] <= n:
                entry["next"] = n+300
        except Exception as exc:
            print(f"{key}: preserving last good table; {exc}")
            retry(entry,now)
            entry["next"] = entry["retryAt"]
    fb.save_payload(existing,payload,now)
    write(STATE,state)


if __name__ == "__main__":
    if "--plan" in sys.argv:
        print("true" if due(read(STATE),datetime.now(TR)) else "false")
    else:
        run(force="--force" in sys.argv)
