"""Comparable period/venue breakdowns of frozen paper records; not rankings."""
from collections import defaultdict
from research.metrics import summarize

def grouped(history):
    rows=[]
    for p in history['races']:
      r=p['result']
      for name,b in p['strategies'].items():
        rows.append(dict(date=p['date'],track=p['track'],race=p['race'],scheduled_start=p['scheduled_start'],strategy='trio/'+name,status=r['status'],decision='paper_buy',stake=b['stake'],ticket_count=len(b['tickets']),**{k:v for k,v in r.get('strategies',{}).get(name,{}).items() if k not in ('stake','ticket_count')}))
    for p in history['trifecta']['races']:
      r=p['result']
      for name,ts in [('selected',p['tickets']),('all_races',p['all_races_tickets'])]:
        rows.append(dict(date=p['date'],track=p['track'],race=p['race'],scheduled_start=p['scheduled_start'],strategy='trifecta/'+name,status=r['status'],decision='paper_buy' if ts else 'skip',stake=len(ts)*p['unit'],ticket_count=len(ts),**{k:v for k,v in r.get('strategies',{}).get(name,{}).items() if k not in ('stake','ticket_count','decision')}))
    out=[]
    for field in ['track','month']:
      buckets=defaultdict(list)
      for r in rows:buckets[(r['strategy'],r['date'][:7],r['track'] if field=='track' else '全場')].append(r)
      for (strategy,month,track),rs in sorted(buckets.items()):out.append(dict(dimension=field,strategy=strategy,period=month,track=track,metrics=summarize(rs)))
    return {'kind':'発走前保存の紙上予想・実購入なし','groups':out,'limitations':'同じ期間・方式で比較。少数標本は保留。DDは予定発走順で、実発走順は未取得。未照合は件数と拘束投資額を保持。'}
