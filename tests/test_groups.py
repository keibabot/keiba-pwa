import unittest
from research.groups import grouped
from research.compare_saved import compare
class SavedComparisonTests(unittest.TestCase):
 def fixture(self):
  p=dict(race_key='test',date='2026-11-01',track='船橋',race=1,scheduled_start='2026-11-01T12:00:00+09:00',horses=[dict(number=n,observed_popularity=n,reasons=[]) for n in range(1,7)],strategies={'axis6':{'tickets':[[1,2,3]],'unit':100,'stake':100},'box10':{'tickets':[[1,2,3]],'unit':100,'stake':100}},result={'status':'pending'})
  t={**p,'tickets':[],'all_races_tickets':[[1,2,3]],'unit':100}
  return {'races':[p],'trifecta':{'races':[t]}}
 def test_missing_result_keeps_capital_and_denominator(self):
  out=grouped(self.fixture())['groups']
  axis=next(g['metrics'] for g in out if g['strategy']=='trio/axis6')
  self.assertEqual(axis['target_races'],1);self.assertEqual(axis['unresolved_bought_races'],1);self.assertEqual(axis['committed_stake'],100);self.assertIsNone(axis['roi_pct'])
 def test_common_population_and_skip_do_not_become_losses(self):
  out=compare(self.fixture())['strategies']
  self.assertTrue(all(m['target_races']==1 for m in out.values()))
  self.assertEqual(out['selected12']['skip_races'],1);self.assertEqual(out['selected12']['committed_stake'],0)
  self.assertEqual(out['trifecta12']['committed_stake'],1200);self.assertEqual(out['trifecta12']['unresolved_bought_races'],1)
