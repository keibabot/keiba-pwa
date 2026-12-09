"""Permitted NAR data download only. At most once per 120s, raw files private.
No scraping of normal race/odds pages. Past-race rows are never pre-start quotes.
"""
import csv,io,zipfile,json,hashlib,re,urllib.request
from pathlib import Path
from datetime import datetime,timezone
from research.domain import atomic_json,EXCLUDED,JST
URL='https://www.keiba.go.jp/KeibaWeb/DataDownload/OddsDataDownload?type=daily'

def parse(raw,source_at,fetched_at,racecards):
    source=datetime.fromisoformat(source_at);fetched=datetime.fromisoformat(fetched_at);starts={r['date'].replace('-','')+'|'+r['track']+'|'+str(r['race']):datetime.fromisoformat(r['scheduled_start']) for r in racecards}
    if source>fetched or (fetched-source).total_seconds()>600:raise ValueError('official odds source stale or future')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
      if sum(i.file_size for i in z.infolist())>200000000:raise ValueError('expanded odds archive too large')
      names=[n for n in z.namelist() if n.endswith('_odds.csv')]
      if len(names)!=1:raise ValueError('unexpected odds archive')
      rows=csv.DictReader(io.StringIO(z.read(names[0]).decode('utf-8-sig')))
      if not {'競馬場','競走年月日','レース番号','賭式','番号1','オッズ'}<=set(rows.fieldnames or []):raise ValueError('official odds schema changed')
      result=[];seen=set()
      for r in rows:
        if r['賭式']!='単勝' or r['競馬場'] in EXCLUDED:continue
        key=r['競走年月日']+'|'+r['競馬場']+'|'+str(int(r['レース番号']))
        if r['競走年月日']!=fetched.astimezone(JST).strftime('%Y%m%d'):raise ValueError('odds date mismatch')
        try:n=int(r['番号1']);v=float(r['オッズ'])
        except ValueError:continue # unoffered/cancelled are missing, never zero odds
        if n<1 or not 1<=v<100000:continue
        if (key,n) in seen:raise ValueError('duplicate win quote')
        seen.add((key,n));pre=key in starts and fetched<starts[key] and source<starts[key]
        result.append({'race_key':key,'kind':'win','number':n,'value':v,'source_url':URL,'observed_at':source_at,'available_at':fetched_at,'method':'official_download','status':'intermediate' if pre else 'post_start_or_unknown','raw_sha256':hashlib.sha256(raw).hexdigest()})
      return result

def fetch(state,now):
    state=Path(state);meta=state/'win_odds_health.json';old=json.loads(meta.read_text()) if meta.exists() else {}
    if now.timestamp()-old.get('attempt_epoch',0)<120:return old
    atomic_json(meta,{'status':'requesting','attempt_epoch':now.timestamp(),'source_url':URL})
    try:
      with urllib.request.urlopen(URL,timeout=45) as r:
        raw=r.read(30000001);disp=r.headers.get('Content-Disposition','')
      if len(raw)>30000000:raise ValueError('odds zip too large')
      stamp=re.search(r'(\d{8})_(\d{10})_odds\.zip',disp)
      if not stamp or stamp[1]!=now.astimezone(JST).strftime('%Y%m%d'):raise ValueError('odds filename date unknown')
      source=datetime.fromtimestamp(int(stamp[2]),timezone.utc).isoformat();captured=datetime.now(timezone.utc).isoformat()
      cards=json.loads((state/'racecards.json').read_text()).get('races',[])
      records=parse(raw,source,captured,cards);sha=hashlib.sha256(raw).hexdigest();payload={'source_url':URL,'source_at':source,'fetched_at':captured,'sha256':sha,'records':records}
      (state/'win_odds_daily.zip').write_bytes(raw);atomic_json(state/'win_odds.json',payload)
      history=state/'win_odds_snapshots.jsonl'
      if old.get('sha256')!=sha:
        with history.open('a') as f:f.write(json.dumps(payload,ensure_ascii=False,separators=(',',':'))+'\n')
      out={'status':'ok','attempt_epoch':now.timestamp(),'sha256':sha,'source_at':source,'fetched_at':captured,'quotes':len(records),'prestart_quotes':sum(q['status']=='intermediate' for q in records),'source_url':URL}
      atomic_json(meta,out);return out
    except Exception as e:
      out={'status':'error','attempt_epoch':now.timestamp(),'reason':type(e).__name__+': '+str(e),'source_url':URL,'previous_data_preserved':True};atomic_json(meta,out);return out
