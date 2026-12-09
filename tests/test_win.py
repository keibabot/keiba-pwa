import json, tempfile, unittest
from pathlib import Path
from datetime import datetime,timezone,timedelta
import numpy as np
from research.win import features,feature_input,normalize,SPEC,win_paybacks
from research.win_live import valid_quotes,settle
class WinTests(unittest.TestCase):
 def horses(self):return [{'馬番':str(i),'齢':'4','性':'牡','枠番':str(i),'負担重量':'56','全成績':'2-1-1-6','当競馬場成績':'1-0-0-4','うち当距離成績':'0-0-1-4','騎手成績':'3-1-1-15'} for i in range(1,7)]
 def test_future_outcomes_cannot_change_features(self):
  h=self.horses();r={'競馬場':'大井','距離':'1200','回り':'右'};before=features(h,r);snapshot=feature_input(h,r)
  for x in h:x.update({'着順':'1','上がり3F':'30','人気':'1','単勝オッズ':'999','未来勝数':999,'タイム':'12'})
  r.update({'上がり3F':'20','コーナー通過順1':'6,4,3','future':999})
  np.testing.assert_array_equal(features(h,r),before);self.assertEqual(snapshot,feature_input(h,r))
 def test_race_normalization_and_calibration_not_rowwise_percent(self):
  p=normalize([.2,.4,.1]);self.assertAlmostEqual(p.sum(),1);self.assertGreater(p[1],p[0]);self.assertTrue(np.all((0<=p)&(p<=1)));self.assertRaises(ValueError,normalize,[np.nan,.5])
 def test_time_stages_disjoint_and_final_is_future_spec(self):
  stages=[SPEC[k] for k in ['train','selection','calibration','replay','prospective_final']]
  self.assertTrue(all(a[1]<b[0] for a,b in zip(stages,stages[1:])));self.assertIn('既閲覧',SPEC['replay_status'])
 def test_odds_cannot_be_final_future_wrong_kind_or_stale(self):
  t=datetime(2026,12,9,0,tzinfo=timezone.utc);q={'race_key':'r','kind':'win','number':1,'value':4,'source_url':'official','method':'manual','status':'intermediate','observed_at':(t-timedelta(minutes=1)).isoformat(),'available_at':t.isoformat()}
  self.assertEqual(len(valid_quotes([q],'r',t)),1)
  for change in [{'status':'final'},{'kind':'trio'},{'available_at':(t+timedelta(seconds=1)).isoformat()},{'observed_at':(t-timedelta(minutes=6)).isoformat()}]:self.assertFalse(valid_quotes([{**q,**change}],'r',t))
 def test_win_refund_and_missing_are_not_losing_or_duplicate_payout(self):
  p={'horses':[{'number':1},{'number':2},{'number':3}],'tickets':[{'number':1,'stake':100},{'number':2,'stake':200}]}
  hs=[{'馬番':'1','着順':'除外'},{'馬番':'2','着順':'1'},{'馬番':'3','着順':'中止'}];ps=[{'単勝組番':'2','単勝払戻金（円）':'300'}]*2
  r=settle(p,hs,ps);self.assertEqual(r['refund'],100);self.assertEqual(r['payout'],600);self.assertEqual(r['winning_tickets'],1)
  self.assertEqual(settle(p,hs,[])['status'],'pending');self.assertEqual(settle(p,[{**h,'着順':''} for h in hs],ps)['status'],'review_required')
 def test_complete_dead_heat_win_rows_are_preserved(self):
  p={'horses':[{'number':1},{'number':2}],'tickets':[{'number':1,'stake':100}]};hs=[{'馬番':'1','着順':'1'},{'馬番':'2','着順':'1'}];ps=[{'単勝組番':'1','単勝払戻金（円）':'200'},{'単勝組番':'2','単勝払戻金（円）':'300'}]
  self.assertEqual(settle(p,hs,ps)['payout'],200);self.assertEqual(settle(p,hs,ps[:1])['status'],'review_required')

 def test_calibration_refuses_any_final_evaluation_date(self):
  from research.win import fit_temperature
  with self.assertRaises(ValueError):fit_temperature([{'date':'20261001','y':np.array([1,0])}],[np.array([.5,.5])])
 def test_prestart_journal_reexecution_and_results_do_not_rewrite_prediction(self):
  from unittest.mock import patch
  from research.domain import Ledger
  from research.win_live import freeze
  class Dummy:
   def predict_proba(self,x):return np.tile([.8,.2],(len(x),1))
  now=datetime(2026,12,10,3,tzinfo=timezone.utc);hs=self.horses()
  for h in hs:h['馬名']='TEST ONLY'
  race={'競馬場':'大井','競走年月日':'20261210','レース番号':'1','発走時刻':'1230','距離':'1200','回り':'右'};meta={'source_at':(now-timedelta(seconds=60)).isoformat(),'fetched_at':now.isoformat()}
  with tempfile.TemporaryDirectory() as t:
   l=Ledger(Path(t)/'ledger.jsonl')
   with patch('research.win_live.load',return_value=({'model':Dummy(),'temperature':1},{'sha256':'TEST'})):
    freeze(t,l,'20261210|大井|1',hs,race,meta,now);first=l.latest('win_prediction')['20261210|大井|1']['hash'];hs[0]['着順']='1';freeze(t,l,'20261210|大井|1',hs,race,meta,now+timedelta(hours=2))
   self.assertEqual(len(l.events),1);self.assertEqual(Ledger(l.path).latest('win_prediction')['20261210|大井|1']['hash'],first)
 def test_official_odds_zip_records_prestart_and_poststart_separately(self):
  import io,csv,zipfile
  from research.win_odds import parse
  f=io.StringIO();w=csv.DictWriter(f,fieldnames=['競馬場','競走年月日','レース番号','賭式','番号1','オッズ']);w.writeheader()
  for r,kind,value in [('1','単勝','3.4'),('2','単勝','4.5'),('1','３連単','99')]:w.writerow({'競馬場':'大井','競走年月日':'20261209','レース番号':r,'賭式':kind,'番号1':'1','オッズ':value})
  b=io.BytesIO()
  with zipfile.ZipFile(b,'w') as z:z.writestr('20261209_odds.csv',f.getvalue())
  cards=[{'date':'2026-12-09','track':'大井','race':1,'scheduled_start':'2026-12-09T12:30:00+09:00'},{'date':'2026-12-09','track':'大井','race':2,'scheduled_start':'2026-12-09T11:30:00+09:00'}]
  qs=parse(b.getvalue(),'2026-12-09T02:59:00+00:00','2026-12-09T03:00:00+00:00',cards)
  self.assertEqual(len(qs),2);self.assertEqual(qs[0]['status'],'intermediate');self.assertEqual(qs[1]['status'],'post_start_or_unknown')
 def test_odds_retry_within_two_minutes_makes_no_http_request(self):
  from unittest.mock import patch
  from research.win_odds import fetch
  now=datetime(2026,12,9,tzinfo=timezone.utc)
  with tempfile.TemporaryDirectory() as t:
   Path(t,'win_odds_health.json').write_text(json.dumps({'attempt_epoch':now.timestamp(),'status':'error'}))
   with patch('research.win_odds.urllib.request.urlopen') as request:
    self.assertEqual(fetch(t,now)['status'],'error');request.assert_not_called()
