"""C: independent WIN journal. No modifications to A or B predictions."""
from datetime import datetime,timedelta
from pathlib import Path
import hashlib,json,pickle
from threadpoolctl import threadpool_limits
from research.domain import EXCLUDED,JST,digest,start_time,record_counts
from research.win import VERSION,STRATEGY,SPEC,probabilities,feature_input,win_paybacks
from research.metrics import summarize

def valid_quotes(records,key,cutoff):
    out={}
    for q in records:
      if q.get('race_key')!=key or q.get('kind')!='win' or q.get('status')!='intermediate':continue
      try:
        t=datetime.fromisoformat(q['observed_at']);available=datetime.fromisoformat(q['available_at']);odds=float(q['value']);n=int(q['number'])
        if not q.get('source_url') or not q.get('method') or n<=0 or not 1<=odds<100000 or t>available or available>cutoff or cutoff-t>timedelta(minutes=5):continue
        if n not in out or t>datetime.fromisoformat(out[n]['observed_at']):out[n]=dict(q,value=odds)
      except (ValueError,TypeError,KeyError):continue
    return out

def load(state):
    p=Path(state)/'win_model.pkl';mp=Path(state)/'win_model_meta.json'
    if not p.exists() or not mp.exists():return None
    raw=p.read_bytes();meta=json.loads(mp.read_text())
    if hashlib.sha256(raw).hexdigest()!=meta['sha256'] or meta['version']!=VERSION:raise ValueError('win model integrity failure')
    return pickle.loads(raw),meta

def freeze(state,ledger,key,hs,race,meta,now):
    if race.get('競馬場') in EXCLUDED:return
    prior=ledger.latest('win_prediction').get(key)
    if prior:
      old=prior['payload']['scheduled_start'];new=start_time(race).isoformat()
      observed={'original_start':old,'observed_start':new,'source_at':meta.get('source_at')}
      if old!=new and ledger.latest('win_schedule').get(key,{}).get('payload',{}).get('observed_start')!=new:ledger.append('win_schedule',key,observed,now)
      return
    clean=[h for h in hs if h.get('着順') not in ('取消','除外')]
    remaining=(start_time(race)-now).total_seconds()
    if not 300<remaining<=3600 or len(clean)<5 or any(str(h.get('着順','')).strip() for h in clean):return
    if not 0<=(now-datetime.fromisoformat(meta['source_at'])).total_seconds()<=600:return
    loaded=load(state)
    if not loaded:return
    bundle,info=loaded
    with threadpool_limits(limits=1):p=probabilities(bundle['model'],clean,race,bundle['temperature'])
    qp=Path(state)/'win_odds.json';quote_records=json.loads(qp.read_text()).get('records',[]) if qp.exists() else []
    hp=Path(state)/'win_odds_health.json'
    if hp.exists() and json.loads(hp.read_text()).get('status')!='ok':quote_records=[]
    manual=Path(state)/'win_odds_manual.json'
    if manual.exists():quote_records+=json.loads(manual.read_text()).get('records',[])
    qs=valid_quotes(quote_records,key,now);candidates=[];horses=[]
    for h,prob in zip(clean,p):
      n=int(h['馬番']);q=qs.get(n);ev=float(prob)*q['value'] if q else None
      reasons=[]
      for name in ['全成績','当競馬場成績','うち当距離成績','騎手成績']:
        r=record_counts(h.get(name,''))
        if r:reasons.append(f'{name}: {sum(r)}走中{r[0]}勝')
      horses.append({'number':n,'name':h['馬名'],'probability':float(prob),'quote':q,'expected_return':ev,'break_even_odds':1/float(prob),'threshold_odds':SPEC['expected_return_threshold']/float(prob),'facts':reasons,'concerns':['近走着差・展開・休養・調教は未評価','過去再構成で校正、未使用期間での確率妥当性・収益性は未確認'],'unknown':['発走前オッズ'] if not q else []})
      if q and ev>=SPEC['expected_return_threshold']:candidates.append((ev,n))
    # Fixed amounts, no Kelly, no chasing and no forced budget fill.
    oldtoday=[e['payload'] for e in ledger.latest('win_prediction').values() if e['payload']['date']==now.astimezone(JST).date().isoformat()]
    day_used=sum(sum(t['stake'] for t in v['tickets']) for v in oldtoday)
    slots=min(SPEC['race_budget']//SPEC['unit'],max(0,SPEC['day_budget']-day_used)//SPEC['unit'])
    tickets=[{'number':n,'stake':SPEC['unit'],'quote':qs[n]} for ev,n in sorted(candidates,reverse=True)[:slots]]
    payload={'strategy_id':STRATEGY,'model_version':VERSION,'model_sha256':info['sha256'],'date':now.astimezone(JST).date().isoformat(),'track':race['競馬場'],'race':int(race['レース番号']),'race_name':race.get('レース名',''),'scheduled_start':start_time(race).isoformat(),'prediction_cutoff':now.isoformat(),'predicted_at':now.isoformat(),'source':meta,'input_sha256':digest(feature_input(clean,race)),'input_availability':'当日公式ファイルの取得時刻を固定。出馬表の各列の個別公開時刻は不明','horses':horses,'tickets':tickets,'budget':{'race':SPEC['race_budget'],'day':SPEC['day_budget'],'unit':SPEC['unit']},'decision':'paper_candidate' if tickets else 'unavailable' if not qs else 'skip','reason':'単勝EVの紙上参考候補。推奨ではない' if tickets else '発走前の単勝オッズ未取得。期待値選別不能' if not qs else '閾値または予算条件に届かず見送り','paper_only':True,'odds_health':json.loads(hp.read_text()) if hp.exists() else {'status':'unavailable'},'quality_status':'既閲覧期間の再評価のみ。期待値は参考試算。本人公式予想ではない'}
    ledger.append('win_prediction',key,payload,now)

def settle(prediction,hs,ps):
    current={int(h['馬番']):h for h in hs};expected={h['number'] for h in prediction['horses']}
    if not expected<=set(current):return {'status':'review_required','reason':'保存馬の欠落。返還の照合待ち'}
    if any(not(str(h.get('着順','')).isdigit() and int(h['着順'])>0 or h.get('着順') in ('中止','取消','除外')) for h in current.values()):return {'status':'review_required','reason':'公式着順の欠損・未対応状態'}
    try:paid=win_paybacks(ps)
    except ValueError as e:return {'status':'review_required','reason':str(e)}
    winners={n for n,h in current.items() if h.get('着順')=='1'}
    if not paid:return {'status':'pending','reason':'公式単勝払戻未取得'}
    if set(paid)!=winners:return {'status':'review_required','reason':'公式単勝払戻行と1着馬が不一致'}
    tickets=prediction['tickets'];nums=[t['number'] for t in tickets]
    if len(nums)!=len(set(nums)) or any(t['stake']<=0 or t['stake']%100 for t in tickets):raise ValueError('invalid frozen win tickets')
    scratch={n for n,h in current.items() if h.get('着順') in ('取消','除外')}
    stake=sum(t['stake'] for t in tickets);refund=sum(t['stake'] for t in tickets if t['number'] in scratch);payout=sum(paid.get(t['number'],0)*t['stake']//100 for t in tickets if t['number'] not in scratch)
    return {'status':'settled','stake':stake,'refund':refund,'payout':payout,'hit':any(t['number'] in paid for t in tickets),'winning_tickets':sum(t['number'] in paid for t in tickets),'official_win_paybacks':paid,'finish':{str(n):h['着順'] for n,h in current.items()},'probability_evaluation':'special_case' if len(winners)!=1 or scratch&expected else 'ordinary','reason':'公式単勝全払戻と照合。返還を的中に含めない'}

def reconcile(ledger,horses,paybacks,meta,now):
    old=ledger.latest('win_result')
    for key,e in ledger.latest('win_prediction').items():
      if key not in horses or now<datetime.fromisoformat(e['payload']['scheduled_start'])+timedelta(minutes=3):continue
      r=settle(e['payload'],horses[key],paybacks.get(key,[]));prior=old.get(key,{}).get('payload',{});core=lambda d:{k:v for k,v in d.items() if k!='source'}
      if core(r)!=core(prior):ledger.append('win_result',key,{**r,'source':meta},now)

def public(ledger):
    results=ledger.latest('win_result');rows=[];metrics=[]
    for key,e in ledger.latest('win_prediction').items():
      p=e['payload'];r=results.get(key,{}).get('payload',{'status':'pending','reason':'結果未取得'});rows.append({**p,'race_key':key,'commitment':e['hash'],'result':r})
      metrics.append({'scheduled_start':p['scheduled_start'],'track':p['track'],'race':p['race'],'stake':sum(t['stake'] for t in p['tickets']),'ticket_count':len(p['tickets']),'decision':'paper_buy' if p['tickets'] else p['decision'],'status':r['status'],**{k:r[k] for k in ['stake','payout','refund','hit','winning_tickets'] if k in r}})
    summary=summarize(metrics)
    run=longest=voids=0
    for r in sorted(metrics,key=lambda x:x['scheduled_start']):
      if r.get('stake',0)<=0:continue
      if r['status']!='settled':run=0;continue
      if r.get('refund',0)==r['stake'] and not r.get('payout',0):voids+=1;continue
      run=0 if r.get('hit') else run+1;longest=max(longest,run)
    summary.update(max_losing_streak_known=longest,fully_refunded_races=voids)
    return {'strategy_id':STRATEGY,'model_version':VERSION,'races':rows,'summary':summary,'separation':'C独自単勝。A旧Bot・Bヨシとは別。実購入なし'}
