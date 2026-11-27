"""Same-race, fixed 1,200-yen retrospective allocation of saved pre-start plans.
No models fitted; never enters live forecasts. Spare 100-yen units go to ticket
order saved before this run, not to outcomes. Skips retain cash.
"""
from research.metrics import summarize
from research.diagnose import counterfactual
from itertools import permutations

def compare(history):
    legacy={p['race_key']:p for p in history['races']};groups={}
    for t in history['trifecta']['races']:
      p=legacy.get(t['race_key'])
      if not p:continue
      plans={'axis6':p['strategies']['axis6']['tickets'],'box10':p['strategies']['box10']['tickets'],'trifecta12':t['all_races_tickets'],'selected12':t['tickets']}
      cf,_=counterfactual(p);plans.update({k:cf[k] for k in ['replace_lowest12','outside_only12']})
      pops={h['number']:h.get('observed_popularity') for h in p['horses']}
      complete=all(isinstance(v,int) and v>0 for v in pops.values()) and len(set(pops.values()))==len(pops)
      ns=sorted(pops,key=lambda n:(pops[n],n)) if complete else []
      plans['observed_popularity12']=[x for x in permutations(ns[:5],3) if x[0]==ns[0]][:12] if ns else []
      for name,ts in plans.items():
        ordered=name not in ['axis6','box10'];r=t['result'] if ordered else p['result']
        paid=r.get('official_trifecta_paybacks' if ordered else 'official_trio_paybacks') or []
        norm=lambda x:tuple(x) if ordered else tuple(sorted(x))
        table={norm(x['numbers']):x['payback_100'] for x in paid};ts=list(dict.fromkeys(norm(x) for x in ts))[:12]
        unit=1200//len(ts)//100*100 if ts else 0;remainder=(1200-unit*len(ts))//100
        stakes=[unit+(100 if i<remainder else 0) for i in range(len(ts))]
        scratch={h['number'] for h in r.get('finish',[]) if h.get('status')=='除外'}
        rr=dict(scheduled_start=p['scheduled_start'],track=p['track'],race=p['race'],stake=sum(stakes),ticket_count=len(ts),decision='paper_buy' if ts else 'unavailable' if name=='observed_popularity12' and not complete else 'skip',status='settled' if r.get('status')=='settled' and table else 'pending',payout=sum(table.get(x,0)*s//100 for x,s in zip(ts,stakes) if not set(x)&scratch),refund=sum(s for x,s in zip(ts,stakes) if set(x)&scratch),hit=any(x in table for x in ts),winning_tickets=sum(x in table for x in ts))
        groups.setdefault(name,[]).append(rr)
    return {'kind':'保存済み候補・買い目への事後配分比較。発走前に保存された配分の成績ではない','budget':1200,'allocation':'100円単位で均等化、余りは保存順に100円加算。見送りは0円。各方式同じ共通レースを保持','unseen_test':False,'adoption':'全案研究中・採用変更なし','strategies':{n:summarize(rs) for n,rs in groups.items()}}
