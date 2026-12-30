"""Public live-score snapshots for Jumbo; no requests outside known match windows."""
import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TR=ZoneInfo("Europe/Istanbul")
ET=ZoneInfo("America/New_York")
BASE="https://site.api.espn.com/apis/site/v2/sports"
ALIAS={"GS":"GSW","NY":"NYK","NO":"NOP","SA":"SAS","UTAH":"UTA","UTH":"UTA","WSH":"WAS","PHO":"PHX","BRK":"BKN","CHO":"CHA"}
DEST=Path("live-data.json")

def read(name):
    try:
        obj=json.loads(Path(name).read_text(encoding="utf-8"))
        return obj if isinstance(obj,dict) else {}
    except (OSError,ValueError,TypeError):
        return {}

def parse_date(s):
    return datetime.fromisoformat(str(s).replace("Z","+00:00"))
def stamp(s):
    return parse_date(s).astimezone(timezone.utc).isoformat()
def match_key(kind,a,h,date):
    return f"{kind}|{parse_date(date).astimezone(TR).date().isoformat()}|{a}|{h}"
def numeric(v):
    try:
        if isinstance(v,dict): v=v.get("value",v.get("displayValue"))
        return int(float(v))
    except (TypeError,ValueError,OverflowError):
        return None
def near(s,now):
    try:return -15*60 <= (now-parse_date(s)).total_seconds() <= 5*3600
    except (TypeError,ValueError):return False
def code(t):
    v=str(t.get("abbreviation") or "").strip().upper()
    return ALIAS.get(v,v)

def candidates(now,score=None,fb=None,old=None):
    score=read("nba-scores.json") if score is None else score
    fb=read("fenerbahce-data.json") if fb is None else fb
    old=read(DEST) if old is None else old
    previous={g.get("key"):g for g in old.get("games",[]) if g.get("key")}
    found={}
    def add(g):
        prior=previous.get(g["key"])
        if prior and prior.get("state")=="post": return
        if near(g["date"],now):
            found[g["key"]]=g
    for e in score.get("events",[]):
        if e.get("state") in ("pre","in") and e.get("date"):
            add({"kind":"nba","key":match_key("nba",e["a"],e["h"],e["date"]),"date":e["date"],"slate":e["slate"],"id":e.get("id"),"a":e["a"],"h":e["h"]})
    for e in fb.get("football",{}).get("events",[]):
        if e.get("done") or not e.get("timed",True) or not e.get("date"):continue
        a,h=e["away"]["id"],e["home"]["id"]
        add({"kind":"football","key":match_key("football",a,h,e["date"]),"date":e["date"],"league":e["lg"],"id":e.get("id"),"a":a,"h":h})
    for e in fb.get("upcoming",[]):
        if not e.get("date") or not e.get("time"):continue
        dt=stamp(e["date"]+"T"+e["time"]+":00+03:00")
        key=match_key("euro",e["away"],e["home"],dt)
        prior=previous.get(key,{})
        add({"kind":"euro","key":key,"date":dt,"a":e["away"],"h":e["home"],"season":e.get("season") or fb.get("season"),"round":e.get("round"),"gameCode":e.get("gameCode") or prior.get("gameCode"),"aName":e.get("awayName"),"hName":e.get("homeName"),"aLogo":fb.get("logos",{}).get(e["away"]),"hLogo":fb.get("logos",{}).get(e["home"])})
    # Keep following a previously live match until the provider confirms that it ended.
    for g in previous.values():
        if g.get("state")=="in" and near(g.get("date"),now):
            found.setdefault(g["key"],g)
    return list(found.values())

def request_json(url,params):
    import requests
    r=requests.get(url,params=params,timeout=12,headers={"User-Agent":"Mozilla/5.0","Accept":"application/json"})
    r.raise_for_status()
    return r.json()

def espn_games(raw,kind,league=None,slate=None,updated=None):
    updated=updated or int(time.time()*1000)
    if not isinstance(raw,dict) or not isinstance(raw.get("events"),list):
        raise ValueError("Invalid ESPN live scoreboard")
    games=[]
    for e in raw["events"]:
        comp=(e.get("competitions") or [{}])[0]
        st=comp.get("status") or e.get("status") or {}
        typ=st.get("type") or {}
        state=typ.get("state")
        if state not in ("in","post") or state=="post" and not typ.get("completed"):continue
        if any(x in str(typ.get("name","")).upper() for x in ("CANCEL","POSTPON")):continue
        teams=comp.get("competitors") or []
        a=next((x for x in teams if x.get("homeAway")=="away"),None)
        h=next((x for x in teams if x.get("homeAway")=="home"),None)
        if not a or not h or not e.get("date"):continue
        at,ht=a.get("team") or {},h.get("team") or {}
        ac,hc=(code(at),code(ht)) if kind=="nba" else (str(at.get("id","")),str(ht.get("id","")))
        if not ac or not hc or kind=="football" and "436" not in (ac,hc):continue
        av,hv=numeric(a.get("score")),numeric(h.get("score"))
        if av is None or hv is None:continue
        period=numeric(st.get("period")) or 0
        def logo(t):
            return t.get("logo") or ((t.get("logos") or [{}])[0]).get("href") or ""
        def lines(t,total):
            q=[numeric(v) for v in t.get("linescores",[])]
            if period and len(q)==period-1 and all(v is not None for v in q):
                q.append(max(0,total-sum(q)))
            return q
        qs=[lines(a,av),lines(h,hv)] if kind=="nba" else None
        g={"kind":kind,"key":match_key(kind,ac,hc,e["date"]),"id":str(e.get("id","")),"date":stamp(e["date"]),"a":ac,"h":hc,
           "aName":at.get("shortDisplayName") or at.get("displayName") or ac,"hName":ht.get("shortDisplayName") or ht.get("displayName") or hc,
           "aLogo":logo(at),"hLogo":logo(ht),"scores":[av,hv],"quarters":qs,"period":period,
           "clock":str(st.get("displayClock") or ""),"detail":str(typ.get("shortDetail") or typ.get("detail") or typ.get("description") or ""),
           "state":state,"updated":updated,"source":"ESPN"}
        if kind=="nba":g["slate"]=slate or parse_date(e["date"]).astimezone(ET).date().isoformat()
        else:g["league"]=league
        games.append(g)
    return games

def euro_header(raw,c,updated=None):
    if not isinstance(raw,dict):raise ValueError("Invalid EuroLeague header")
    if str(raw.get("CodeTeamA","")).strip().upper()!=c["h"] or str(raw.get("CodeTeamB","")).strip().upper()!=c["a"]:return None
    h,a=numeric(raw.get("ScoreA")),numeric(raw.get("ScoreB"))
    if a is None or h is None:return None
    live=raw.get("Live") is True or str(raw.get("Live","")).lower()=="true"
    remaining=str(raw.get("RemainingPartialTime") or "").strip()
    elapsed=str(raw.get("GameTime") or "")
    try:minutes=int(elapsed.split(":")[0])
    except (ValueError,IndexError):minutes=0
    qraw=str(raw.get("Quarter") or "").strip().upper()
    import re
    m=re.search(r"\d+",qraw)
    period=int(m.group()) if m else (5 if "OT" in qraw or "EXTRA" in qraw else 0)
    if not period and live:
        period=min(5,minutes//10+1) if minutes else 1
    final=not live and minutes>=40 and remaining in ("00:00","0:00","") and a!=h
    if not live and not final:return None
    if final:period=5 if minutes>40 else 4
    def quarters(side,total):
        result=[];prev=0
        for i in range(1,min(period,4)+1):
            # Header contains cumulative quarter-end values. Current period = overall score minus prior ends.
            if i==period and not final:
                result.append(total-prev if total>=prev else None)
                break
            value=numeric(raw.get(f"ScoreQuarter{i}{side}"))
            if value is None or value<prev:
                result.append(None);return result
            result.append(value-prev);prev=value
        if period>4:result.append(total-prev if total>=prev else None)
        return result
    return {**c,"scores":[a,h],"quarters":[quarters("B",a),quarters("A",h)],"period":period,"clock":remaining,
            "detail":"","state":"post" if final else "in","updated":updated or int(time.time()*1000),"source":"EuroLeague"}

def resolve_euro(c):
    if c.get("gameCode"):return c
    if not c.get("season") or not c.get("round"):return None
    data=request_json(f"https://api-live.euroleague.net/v2/competitions/E/seasons/{c['season']}/games",{"roundNumber":c["round"],"limit":50})
    for g in data.get("data",[]):
        local=((g.get("local") or {}).get("club") or {}).get("code")
        road=((g.get("road") or {}).get("club") or {}).get("code")
        if local==c["h"] and road==c["a"] and g.get("gameCode"):
            return {**c,"gameCode":g["gameCode"]}
    return None

def refresh(now,old,targets,request=request_json):
    games={g["key"]:g for g in old.get("games",[]) if g.get("key") and near(g.get("date"),now)}
    groups={}
    for c in targets:
        if c["kind"]=="nba":groups.setdefault(("nba",c.get("slate") or parse_date(c["date"]).astimezone(ET).date().isoformat()),[]).append(c)
        elif c["kind"]=="football":groups.setdefault(("football",c["league"],parse_date(c["date"]).astimezone(ET).date().isoformat()),[]).append(c)
        else:groups.setdefault(("euro",c["key"]),[]).append(c)
    for group,items in groups.items():
        try:
            kind=group[0]
            if kind=="nba":
                raw=request(BASE+"/basketball/nba/scoreboard",{"dates":group[1].replace("-",""),"limit":50})
                fresh=espn_games(raw,kind,slate=group[1],updated=int(now.timestamp()*1000))
            elif kind=="football":
                raw=request(BASE+"/soccer/"+group[1]+"/scoreboard",{"dates":group[2].replace("-",""),"limit":100})
                fresh=espn_games(raw,kind,league=group[1],updated=int(now.timestamp()*1000))
            else:
                c=resolve_euro(items[0])
                if not c:continue
                raw=request("https://live.euroleague.net/api/Header",{"gamecode":c["gameCode"],"seasoncode":c["season"]})
                g=euro_header(raw,c,int(now.timestamp()*1000));fresh=[g] if g else []
            keys={c["key"] for c in items}
            for g in fresh:
                if g.get("key") in keys:
                    games[g["key"]]=g
        except Exception as exc:
            print("Live source unavailable:",group,exc)
    return {"u":int(now.timestamp()*1000),"games":sorted(games.values(),key=lambda g:g["date"])}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--plan",action="store_true")
    ap.add_argument("--force",action="store_true")
    args=ap.parse_args()
    now=datetime.now(TR)
    old=read(DEST)
    targets=candidates(now,old=old)
    if args.plan:
        print("true" if targets else "false");return
    if not targets and not args.force:return
    snapshot=refresh(now,old,targets)
    if old.get("games")==snapshot["games"] and DEST.exists():return
    tmp=DEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(snapshot,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    os.replace(tmp,DEST)
    print(f"Live: {len(snapshot['games'])} games")
if __name__=="__main__":main()
