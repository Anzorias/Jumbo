"""Optional private Web Push sender for one Jumbo user/device. Never log credentials."""
import argparse
import base64
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TR = ZoneInfo('Europe/Istanbul')
ROOT = Path(__file__).resolve().parent.parent

def load(name):
    try:
        return json.loads((ROOT / name).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}

def date(value):
    try:
        d = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return d.replace(tzinfo=TR) if d.tzinfo is None else d.astimezone(TR)
    except (ValueError, TypeError):
        return None

def events(fb, nba, school):
    result = []
    def add(category, tag, title, body, at, mins):
        if at is not None:
            result.append((at, at-timedelta(minutes=mins), dict(category=category, tag=tag, title=title, body=body)))
    for g in fb.get('football', {}).get('events', []):
        if not g.get('done') and g.get('timed') is not False and g.get('home') and g.get('away'):
            add('fb', 'fb:'+str(g.get('id')), 'Fenerbahçe maçı yaklaşıyor', f"{g['home']['name']} – {g['away']['name']}", date(g.get('date')), 30)
    for g in fb.get('upcoming', []):
        add('fb', 'el:'+str(g.get('gameCode')), 'Fenerbahçe Beko maçı yaklaşıyor', f"{g.get('homeName','')} – {g.get('awayName','')}", date(f"{g.get('date')}T{g.get('time')}:00+03:00"), 30)
    for g in nba.get('events', []):
        if g.get('state') == 'pre':
            add('nba', 'nba:'+str(g.get('id')), 'NBA maçı yaklaşıyor', f"{g.get('a','')} – {g.get('h','')}", date(g.get('date')), 15)
    for e in school.get('exams', []):
        if e.get('done') or e.get('completed') or not e.get('d'):
            continue
        t=e.get('t') or '08:00'
        kind=str(e.get('k') or 'sınav').lower()
        tag='exam:'+str(e.get('d'))+'|'+str(e.get('t') or '')+'|'+str(e.get('n') or '')+'|'+str(e.get('k') or '')
        add('exam',tag,'Unutma, bugün '+kind+' var!',str(e.get('n') or 'Ders')+(' · '+t if e.get('t') else ''),date(f"{e['d']}T{t}:00"),60 if e.get('t') else 0)
    return result

def due(fb,nba,school,prefs,now):
    # A single 15-minute window; if GitHub starts late, do not send a stale reminder.
    seen=set()
    for at, target, p in events(fb,nba,school):
        if prefs.get(p['category']) is not True or not target <= now < target+timedelta(minutes=15):
            continue
        if p['category']!='exam' and at <= now:
            continue
        if p['tag'] in seen:
            continue
        seen.add(p['tag']);yield p

def school_data():
    token, gist = os.getenv('JUMBO_GIST_TOKEN',''), os.getenv('JUMBO_GIST_ID','')
    if not token or not gist:
        return {}
    try:
        req=Request('https://api.github.com/gists/'+quote(gist,safe=''),headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','User-Agent':'Jumbo-V2'})
        with urlopen(req,timeout=10) as res:
            f=json.load(res).get('files',{}).get('jumbo-veri.json',{})
        if f.get('truncated'):
            return {}
        data=json.loads(f.get('content','{}'))
        return data if isinstance(data,dict) else {}
    except Exception:
        print('School source unavailable; exam notifications skipped.')
        return {}

def gen_keys():
    # Run only on your own computer. Do not save these in a public repository/chat.
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    key=ec.generate_private_key(ec.SECP256R1())
    pub=key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
    private=key.private_bytes(serialization.Encoding.DER,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
    def b64(v):return base64.urlsafe_b64encode(v).decode().rstrip('=')
    print('VAPID public key (Jumbo settings):',b64(pub))
    print('VAPID private key (GitHub Actions secret ONLY):',b64(private))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--test',action='store_true')
    parser.add_argument('--keys',action='store_true')
    args=parser.parse_args()
    if args.keys:
        gen_keys();return
    subscription=os.getenv('JUMBO_PUSH_SUBSCRIPTION','')
    private=os.getenv('JUMBO_VAPID_PRIVATE_KEY','')
    subject=os.getenv('JUMBO_VAPID_SUBJECT','')
    if not subscription or not private or not subject:
        print('Optional Web Push sender not configured; skipped.');return
    try:
        config=json.loads(subscription)
        sub=config.get('subscription',config)
        prefs=config.get('preferences',{'fb':True,'nba':False,'exam':False})
        endpoint=urlsplit(sub.get('endpoint',''))
        if endpoint.scheme!='https' or not endpoint.hostname or not sub.get('keys') or not subject.startswith(('mailto:','https://')):
            raise ValueError('invalid configuration')
        from pywebpush import webpush
        messages=[dict(title='Jumbo V2',body='Arka plan bildirimin hazır!',tag='jumbo-test',category='test')] if args.test else list(due(load('fenerbahce-data.json'),load('nba-scores.json'),school_data() if prefs.get('exam') else {},prefs,datetime.now(TR)))
        for msg in messages:
            webpush(subscription_info=sub,data=json.dumps(msg,ensure_ascii=False),vapid_private_key=private,vapid_claims={'sub':subject,'aud':endpoint.scheme+'://'+endpoint.netloc},ttl=900,timeout=10)
        print(f'Sent {len(messages)} Web Push notification(s).')
    except Exception as e:
        code=getattr(getattr(e,'response',None),'status_code',None)
        print('Web Push send failed'+(f' (HTTP {code})' if code else '')+'. Check private sender configuration and subscription.',file=sys.stderr)
        sys.exit(1)

if __name__=='__main__':
    main()
