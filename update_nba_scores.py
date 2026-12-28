"""NBA nightly scoreboard: one game slate, stop after all games are final."""
import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from update_nba import fetch_json, norm_abbr, DEFAULT_ESPN_TIDS

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
ET = ZoneInfo("America/New_York")
TR = ZoneInfo("Europe/Istanbul")
DEST = Path("nba-scores.json")


def normalize_scoreboard(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("events"), list):
        raise ValueError("Invalid NBA scoreboard response")
    events = {}
    for ev in raw["events"]:
        st = (ev.get("status") or {}).get("type") or {}
        state = st.get("state")
        status = str(st.get("name", "")).upper()
        # Postponed/cancelled are not ordinary finished results; delayed games can resume.
        if any(x in status for x in ("CANCEL", "POSTPON")):
            continue
        if "DELAY" in status or "SUSPEND" in status:
            state = "in" if state == "in" else "pre"
        if state not in ("pre", "in", "post") or state == "post" and not st.get("completed"):
            raise ValueError(f"Unrecognized NBA status: {ev.get('id')} {status}")
        try:
            stamp = datetime.fromisoformat(ev["date"].replace("Z", "+00:00"))
            teams = ev["competitions"][0]["competitors"]
            a = next(x for x in teams if x["homeAway"] == "away")
            h = next(x for x in teams if x["homeAway"] == "home")
            ac, hc = [norm_abbr(x["team"]["abbreviation"]) for x in (a, h)]
            if ac not in DEFAULT_ESPN_TIDS or hc not in DEFAULT_ESPN_TIDS:
                raise ValueError("Unknown NBA team")
            scores = [int(a["score"]), int(h["score"])] if state in ("post", "in") else None
            events[str(ev["id"])] = {
                "id": str(ev["id"]), "date": stamp.astimezone(timezone.utc).isoformat(),
                "slate": stamp.astimezone(ET).date().isoformat(),
                "a": ac, "h": hc, "state": state, "scores": scores,
            }
        except (KeyError, IndexError, StopIteration, ValueError, TypeError) as exc:
            # Fail closed: a malformed game must not make the night look complete.
            raise ValueError(f"Cannot parse NBA event {ev.get('id')}") from exc
    return sorted(events.values(), key=lambda e: (e["date"], e["id"]))


def fetch_day(day):
    raw = fetch_json(BASE, {"dates": day.strftime("%Y%m%d"), "limit": 50}, retries=2)
    events = normalize_scoreboard(raw)
    # The requested ESPN game date is the slate identifier.
    for e in events:
        e["slate"] = day.isoformat()
    return events


def read_snapshot():
    try:
        old = json.loads(DEST.read_text(encoding="utf-8"))
        return old if isinstance(old, dict) and isinstance(old.get("events"), list) else {}
    except (OSError, ValueError, TypeError):
        return {}


def finalize_output(enabled):
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as f:
            f.write(f"finalize={'true' if enabled else 'false'}\n")


def refresh(now_tr, old, get_day=fetch_day, final=False, force=False):
    """Return (snapshot, should_finalize, reason). None means no new score requests/write."""
    day = now_tr.date()
    cycle = day.isoformat()
    target = day - timedelta(days=1)
    slate = target.isoformat()
    locked = old.get("closedDay") == cycle or old.get("cutoffDay") == cycle
    if now_tr.hour >= 10 and not (final or force):
        return None, False, "Outside NBA update window."
    if locked and not force:
        return None, True, "Already finished; no scoreboard request."
    known = {e["id"]: e for e in old.get("events", []) if isinstance(e, dict) and "id" in e and "slate" in e}
    def replace_day(d, incoming):
        key = d.isoformat()
        for eid in list(known):
            if known[eid].get("slate") == key:
                del known[eid]
        for e in incoming:
            known[e["id"]] = e

    # During a normal night only this one scoreboard is fetched at every check.
    if old.get("nightCompleteDay") == cycle and not force:
        night = [e for e in known.values() if e.get("slate") == slate]
        completed = True
    else:
        night = get_day(target)
        replace_day(target, night)
        completed = all(e["state"] == "post" for e in night)
    if not any(e.get("state") == "post" and e.get("slate", "") <= slate for e in known.values()):
        # First install / long gap: restore the last actual game night's results.
        for offset in range(1, 6):
            d = target - timedelta(days=offset)
            older = get_day(d)
            replace_day(d, older)
            if any(e["state"] == "post" for e in older):
                break

    end_window = final or now_tr.hour >= 10
    cutoff = end_window and not completed
    pending = False
    # Only when the night's results are locked, fetch the next actual game slate
    # from scratch. Empty off-days are skipped, without polling future days every 15 min.
    if completed or cutoff:
        for offset in range(1, 8):
            d = target + timedelta(days=offset)
            try:
                upcoming = get_day(d)
            except Exception as exc:
                # Publish finished scores even when the next schedule provider temporarily fails.
                # On the next check only the future schedule is retried.
                print(f"Next schedule unavailable: {exc}")
                pending = True
                break
            replace_day(d, upcoming)
            if any(e["state"] in ("pre", "in") for e in upcoming):
                break
    closed = completed and not pending
    cutoff = cutoff or (end_window and pending)
    oldest = (target - timedelta(days=6)).isoformat()
    newest = (target + timedelta(days=7)).isoformat()
    events = sorted((e for e in known.values() if oldest <= e["slate"] <= newest), key=lambda e: (e["date"], e["id"]))
    snapshot = {
        "u": int(now_tr.timestamp() * 1000), "events": events, "source": "ESPN",
        "cycleDay": cycle, "nightSlate": slate,
        "nightCompleteDay": cycle if completed else None,
        "schedulePending": pending,
        "closedDay": cycle if closed else None,
        "cutoffDay": cycle if cutoff else None,
    }
    # Store the closure marker even if the score objects are identical.
    same = all(old.get(k) == snapshot[k] for k in ("events", "cycleDay", "nightSlate", "nightCompleteDay", "schedulePending", "closedDay", "cutoffDay"))
    if same and snapshot["u"] - int(old.get("u", 0)) < 45 * 60 * 1000:
        return None, closed or cutoff, "Scoreboard unchanged."
    return snapshot, closed or cutoff, "Night complete." if closed else "Final cutoff." if cutoff else "Night completed; next schedule pending." if completed else "Night still active."


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--final", action="store_true", help="One last scheduled check, even if Actions is delayed.")
    parser.add_argument("--force", action="store_true", help="Manual refresh only.")
    args = parser.parse_args()
    snapshot, finalize, message = refresh(datetime.now(TR), read_snapshot(), final=args.final, force=args.force)
    if snapshot is not None:
        tmp = DEST.with_suffix(".tmp")
        tmp.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        os.replace(tmp, DEST)
    print(message)
    finalize_output(finalize)


if __name__ == "__main__":
    main()
