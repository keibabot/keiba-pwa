"""Independent WIN probability model. No Yoshi marks, market/final outcome inputs.
The only normalized probabilities are conditional on the observed runner set.
Monthly replay is an explicit pre-race-field reconstruction, not an as-of archive.
"""
from __future__ import annotations
import argparse,hashlib,json,math,pickle,re
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
from pathlib import Path
import numpy as np
from scipy.optimize import minimize_scalar
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from threadpoolctl import threadpool_limits
from research.domain import read_archive,indexed,EXCLUDED,record_counts,start_time,atomic_json,canonical
from research.metrics import summarize

SPEC=json.loads(Path(__file__).with_name('win_spec.json').read_text())
VERSION=SPEC['model_version'];STRATEGY=SPEC['strategy_id']
INPUT_HORSE=('齢','性','負担重量','枠番','馬番','全成績','当競馬場成績','うち当距離成績','騎手成績')
INPUT_RACE=('競馬場','距離','回り')
FEATURES=['age','assigned_weight','gate','relative_gate','female','gelding','distance','runners','left',*sum(([n+'_log_starts',n+'_win_smoothed',n+'_top3_smoothed',n+'_missing'] for n in ['career','venue','distance_record','jockey']),[]),'career_win_relative','weight_relative']

def number(v):
 try:
  f=float(str(v).replace(',','').strip());return f if math.isfinite(f) else float('nan')
 except (TypeError,ValueError):return float('nan')

def feature_input(hs,race):
 return {'horses':[{k:h.get(k) for k in INPUT_HORSE} for h in hs], 'race':{k:race.get(k) for k in INPUT_RACE}}

def features(hs,race):
    clean=feature_input(hs,race);hs=clean['horses'];race=clean['race'];rows=[]
    for h in hs:
      gate=number(h.get('枠番'));a=[number(h.get('齢')),number(h.get('負担重量')),gate,gate/len(hs),float(h.get('性')=='牝'),float(h.get('性') in ('セン','セ')),number(race.get('距離')),len(hs),float(race.get('回り')=='左')]
      for name in ['全成績','当競馬場成績','うち当距離成績','騎手成績']:
        r=record_counts(h.get(name,''))
        if not r:a += [float('nan')]*3+[1.0]
        else:
          n=sum(r);a += [math.log1p(n),(r[0]+1)/(n+5),(sum(r[:3])+3)/(n+10),float(n==0)]
      rows.append(a)
    x=np.array(rows,float)
    def centered(v):
      finite=v[np.isfinite(v)];return v-(float(finite.mean()) if len(finite) else 0)
    return np.column_stack([x,centered(x[:,10]),centered(x[:,1])])

def normalize(raw,temperature=1.0):
    p=np.asarray(raw,float)
    if len(p)<2 or not np.all(np.isfinite(p)) or np.any(p<0) or not .25<=temperature<=4:raise ValueError('invalid probability inputs')
    log=np.log(np.clip(p,1e-12,1))/temperature;v=np.exp(log-log.max());return v/v.sum()

def probabilities(model,hs,race,temperature=1):
    if race.get('競馬場') in EXCLUDED:raise ValueError('excluded venue')
    if len({int(h['馬番']) for h in hs})!=len(hs):raise ValueError('duplicate horse number')
    return normalize(model.predict_proba(features(hs,race))[:,1],temperature)

def win_paybacks(ps):
    paid={}
    for p in ps:
      n=str(p.get('単勝組番','')).strip();a=str(p.get('単勝払戻金（円）','')).replace(',','').strip()
      if not n and not a:continue
      if not n.isdigit() or not a.isdigit() or int(a)<=0:raise ValueError('unknown special win payout')
      n,a=int(n),int(a)
      if n in paid and paid[n]!=a:raise ValueError('conflicting win payout')
      paid[n]=a
    return paid

def prepare(path):
    raw=Path(path).read_bytes();data=read_archive(raw);rs,hh,ps=indexed(data);groups=[];excluded=Counter();missing=Counter()
    for k,r in sorted(rs.items()):
      if r['競馬場'] in EXCLUDED:excluded['excluded_track']+=1;continue
      original=hh.get(k,[]);hs=[h for h in original if str(h.get('着順','')).strip() not in ('取消','除外')]
      if len(hs)<5:excluded['under_5_or_missing_runners']+=1;continue
      if any(not (str(h.get('着順','')).isdigit() and int(h['着順'])>0 or h.get('着順')=='中止') for h in hs):excluded['unknown_finish_status']+=1;continue
      winners=[int(h['馬番']) for h in hs if h.get('着順')=='1']
      if len(winners)!=1:excluded['dead_heat_or_no_unique_winner']+=1;continue
      try:paid=win_paybacks(ps.get(k,[]))
      except ValueError:paid={}
      if set(paid)!={winners[0]}:paid={} # Prediction metrics remain possible; betting settlement remains unknown.
      for h in hs:
        for f in INPUT_HORSE:missing[f]+=int(h.get(f) in ('',None))
      groups.append({'key':k,'date':r['競走年月日'],'track':r['競馬場'],'race':int(r['レース番号']),'scheduled_start':start_time(r).isoformat(),'cutoff':(start_time(r)-timedelta(minutes=5)).isoformat(),'race_data':r,'horses':hs,'X':features(hs,r),'y':np.array([int(h['馬番'])==winners[0] for h in hs],int),'paid':paid,'original_runners':len(original),'excluded_after_result':len(original)-len(hs)})
    n=sum(len(g['horses']) for g in groups)
    return groups,{'source_url':f'https://www.keiba.go.jp/KeibaWeb/DataDownload/RaceDataDownload?k_month={int(groups[0]["date"][4:6]) if groups else 0}&k_year=2026&type=monthly','sha256':hashlib.sha256(raw).hexdigest(),'raw_races':len(rs),'eligible':len(groups),'horses':n,'excluded':dict(excluded),'missing_pct':{f:v/n*100 if n else None for f,v in missing.items()},'prestart_win_odds_coverage_pct':0,'availability':'月次の当該レース前累積成績を再構成。個別の当時取得時刻は未保存。取消判明後の出走集合・事後修正の影響が残る'}

def fit_temperature(groups,raw):
    if not groups or any(not SPEC['calibration'][0]<=g['date']<=SPEC['calibration'][1] for g in groups):raise ValueError('calibration may not access evaluation dates')
    def objective(t):return float(np.mean([-np.log(max(normalize(p,t)[np.argmax(g['y'])],1e-12)) for g,p in zip(groups,raw)]))
    result=minimize_scalar(objective,bounds=tuple(SPEC['temperature_bounds']),method='bounded',options={'xatol':1e-5})
    return float(result.x)

def raw_groups(model,groups):return [normalize(model.predict_proba(g['X'])[:,1]) for g in groups]
def quality(groups,probs):
    losses=[];briers=[];days=defaultdict(list);bins=[{'low':i/10,'high':(i+1)/10,'horses':0,'wins':0,'sum_prediction':0.0} for i in range(10)];bytrack=defaultdict(list)
    for g,p in zip(groups,probs):
      if not np.isclose(p.sum(),1) or np.any(p<0) or np.any(p>1):raise ValueError('race probabilities must sum to one')
      nll=-float(np.log(max(float(p[np.argmax(g['y'])]),1e-12)));bs=float(np.square(p-g['y']).sum())
      losses.append(nll);briers.append(bs);days[g['date']].append(nll);bytrack[g['track']].append((nll,bs))
      for v,y in zip(p,g['y']):
        b=bins[min(9,int(v*10))];b['horses']+=1;b['wins']+=int(y);b['sum_prediction']+=float(v)
    for b in bins:b.update(predicted_mean=b['sum_prediction']/b['horses'] if b['horses'] else None,observed_rate=b['wins']/b['horses'] if b['horses'] else None)
    return {'races':len(groups),'race_log_loss':float(np.mean(losses)) if losses else None,'multiclass_brier_sum_per_race':float(np.mean(briers)) if briers else None,'top_choice_win_rate':float(np.mean([bool(g['y'][int(np.argmax(p))]) for g,p in zip(groups,probs)])) if groups else None,'bins':bins,'by_track':{t:{'races':len(v),'race_log_loss':float(np.mean([a for a,b in v])),'brier':float(np.mean([b for a,b in v])),'status':'少数標本を順位付けしない'} for t,v in bytrack.items()},'bin_uncertainty':'馬同士が同一レース内で依存するため単純な馬単位CIは付けない。下記のモデル差CIは日単位再標本化。'}

def financial(groups,probs,label):
    rows=[]
    for g,p in zip(groups,probs):
      i=int(np.argmax(p));n=int(g['horses'][i]['馬番']);paid=g['paid'];amount=paid.get(n,0)
      rows.append({'race_key':g['key'],'date':g['date'],'track':g['track'],'race':g['race'],'scheduled_start':g['scheduled_start'],'decision':'paper_buy','stake':100,'ticket_count':1,'payout':amount,'refund':0,'hit':n in paid,'winning_tickets':int(n in paid),'status':'settled' if paid else 'pending','number':n,'prediction_kind':'過去再構成・発走前オッズによる選別なし'})
    m=summarize(rows);settled=[r for r in rows if r['status']=='settled'];largest=max(settled,key=lambda r:r['payout'],default=None)
    m['roi_excluding_largest_race_pct']=(sum(r['payout'] for r in settled)-largest['payout'])/(sum(r['stake'] for r in settled)-largest['stake'])*100 if largest and len(settled)>1 else None
    def split(field):return {v:summarize([r for r in rows if r[field]==v]) for v in sorted({r[field] for r in rows})}
    return {'label':label,'overall':m,'daily':split('date'),'monthly':{v:summarize([r for r in rows if r['date'][:6]==v]) for v in sorted({r['date'][:6] for r in rows})},'by_track':split('track'),'data_fee_included':False,'fees':'不明。実際の利用料込みの利益は未検証'},rows

def train(data,out,private):
    allg=[];sources={}
    for m in ['07','08','09','10','11']:
      path=data/f'nar_2026{m}.zip';gg,ss=prepare(path);sources[m]=ss;allg+=gg
    stages={name:[g for g in allg if bounds[0]<=g['date']<=bounds[1]] for name,bounds in [(n,SPEC[n]) for n in ['train','selection','calibration','replay']]}
    if any(not v for v in stages.values()):raise ValueError('missing required time stage')
    sets=[{g['key'] for g in v} for v in stages.values()]
    if any(sets[i]&sets[j] for i in range(len(sets)) for j in range(i)):raise ValueError('race split leakage')
    x=np.concatenate([g['X'] for g in stages['train']]);y=np.concatenate([g['y'] for g in stages['train']])
    models={'logistic_C_0.3':make_pipeline(SimpleImputer(add_indicator=True),StandardScaler(),LogisticRegression(C=.3,max_iter=1000)),'hist_leaf7_iter100':HistGradientBoostingClassifier(max_iter=100,max_leaf_nodes=7,min_samples_leaf=50,l2_regularization=10,learning_rate=.06,random_state=42)}
    selection={}
    for name,m in models.items():m.fit(x,y);selection[name]=quality(stages['selection'],raw_groups(m,stages['selection']))
    selected=min(selection,key=lambda k:selection[k]['race_log_loss']);model=models[selected]
    cal_raw=raw_groups(model,stages['calibration'])
    temp=fit_temperature(stages['calibration'],cal_raw)
    replay=stages['replay'];raw=raw_groups(model,replay);cal=[normalize(p,temp) for p in raw];uniform=[np.full(len(g['y']),1/len(g['y'])) for g in replay]
    report={'strategy_id':STRATEGY,'model_version':VERSION,'created_at':datetime.now(timezone.utc).isoformat(),'spec':SPEC,'spec_sha256':hashlib.sha256(canonical(SPEC).encode()).hexdigest(),'sources':sources,'stage_races':{k:len(v) for k,v in stages.items()},'feature_names':FEATURES,'feature_horse_allowlist':INPUT_HORSE,'feature_race_allowlist':INPUT_RACE,'selected':selected,'selection':selection,'temperature':temp,'calibration':{'raw':quality(stages['calibration'],cal_raw),'adjusted':quality(stages['calibration'],[normalize(p,temp) for p in cal_raw])},'evaluation':{'uniform':quality(replay,uniform),'raw':quality(replay,raw),'calibrated':quality(replay,cal)},'market_baseline':{'status':'未評価','reason':'公式月次CSVは全馬の単勝オッズを持たず、発走前オッズ履歴も保存されていない。人気や勝ち馬払戻から補完しない'},'probability_quality_gate':'未使用最終評価未完了。期待値は参考試算。利益・推奨の証明ではない','combination_probabilities':'未実装。単勝の掛け算で代用しない','live_status':'新モデルの紙上記録のみ。A既存Bot・Bヨシとは別の台帳種別','limitations':['指定の本人公開資料は全て403で本文未確認。ユーザー提示の要約と一般手法からの独自実装','10〜11月は既閲覧の事後再評価。未使用最終テストではない','月次累積項目は公式の発走前項目という仕様に依存。全入力の当時取得時刻は未記録','取消・除外は事後判明した出走集合から除いた。実運用より有利な可能性','馬ID、過去走の通過順位・着差・休養・調教は未取得。馬名結合で補完しない','本番単勝オッズ自動取得は未接続。手入力は時刻と出所を必須にする','中央・海外の数値成績へ流用しない','全シミュレーションは仮想。実購入なし。データ料金は不明']}
    # Paired model-v-uniform uncertainty, resample entire dates rather than horses.
    dayloss=defaultdict(list)
    for g,p,u in zip(replay,cal,uniform):dayloss[g['date']].append(-math.log(max(p[np.argmax(g['y'])],1e-12))+math.log(u[np.argmax(g['y'])]))
    a=np.array([(sum(v),len(v)) for v in dayloss.values()]);draw=a[np.random.default_rng(20261209).integers(0,len(a),(1000,len(a)))].sum(axis=1)
    report['evaluation']['calibrated_minus_uniform_log_loss_day_bootstrap95']=np.quantile(draw[:,0]/draw[:,1],[.025,.975]).tolist()
    report['financial']={};allrows={}
    for name,pp in [('uniform_number_order_tie_reference',uniform),('independent_win',cal)]:report['financial'][name],allrows[name]=financial(replay,pp,name)
    # Old top-three score is only a ranking baseline; do not pretend it is a win probability.
    import trio_model
    oldpath=data/'legacy_model.pkl'
    if oldpath.exists():
      oldraw=oldpath.read_bytes();oldmeta=json.loads((data/'legacy_model_meta.json').read_text())
      if hashlib.sha256(oldraw).hexdigest()!=oldmeta['sha256']:raise ValueError('legacy model checksum mismatch')
      old=pickle.loads(oldraw)['model'];rank=[old.predict_proba(trio_model.features(g['horses'],g['race_data']))[:,1] for g in replay]
      report['financial']['legacy_rank_top1_win_replay'],allrows['legacy_rank_top1_win_replay']=financial(replay,rank,'旧Bot順位の単勝への事後適用。旧三連複の実績ではない')
      report['legacy_probability_metrics']='未提供。旧スコアを勝率に変換しない。順位の単勝事後買い成績のみ別枠で比較。'
    private.mkdir(parents=True,exist_ok=True);bundle={'strategy_id':STRATEGY,'version':VERSION,'model':model,'temperature':temp,'trained_until':SPEC['train'][1],'selected_until':SPEC['selection'][1],'calibrated_until':SPEC['calibration'][1],'spec':SPEC,'feature_names':FEATURES}
    rawmodel=pickle.dumps(bundle);(private/'win_model.pkl').write_bytes(rawmodel);atomic_json(private/'win_model_meta.json',{'sha256':hashlib.sha256(rawmodel).hexdigest(),'version':VERSION,'strategy_id':STRATEGY,'feature_schema':'win-allowlist-v1'})
    examples=[]
    for g,pp in list(zip(replay,cal))[-8:]:examples.append({'race_key':g['key'],'date':g['date'],'track':g['track'],'race':g['race'],'scheduled_start':g['scheduled_start'],'prediction_cutoff':g['cutoff'],'status':'過去再構成。今日の予想ではない','horses':[{'number':int(h['馬番']),'name':h['馬名'],'probability':float(p),'actual_win':bool(y)} for h,p,y in zip(g['horses'],pp,g['y'])]})
    report['historical_examples']=examples
    atomic_json(out,report);atomic_json(private/'financial_rows.json',allrows)
    print(json.dumps({'selected':selected,'temperature':temp,'counts':report['stage_races'],'logloss':{k:v['race_log_loss'] for k,v in report['evaluation'].items() if isinstance(v,dict)},'roi':{k:v['overall']['roi_pct'] for k,v in report['financial'].items()}},ensure_ascii=False))

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--data',type=Path,required=True);ap.add_argument('--out',type=Path,required=True);ap.add_argument('--private',type=Path,required=True);args=ap.parse_args()
    with threadpool_limits(limits=1):train(args.data,args.out,args.private)
