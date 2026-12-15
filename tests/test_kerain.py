import unittest,glob,json
from kerain import parse_match,aggregate
class Tests(unittest.TestCase):
 def test_real_samples(self):
  rows=[]
  for f in glob.glob('tests/fixtures/getMatch_*_2.json'):
   with open(f,encoding='utf-8') as source:
    parsed,error=parse_match(json.load(source))
   self.assertIsNone(error,(f,error));self.assertTrue(parsed);rows.append(parsed)
  self.assertEqual(len(rows),6)
  summary=aggregate(rows)
  self.assertEqual(sum(x['M'] for x in summary),87)
  self.assertEqual(sum(x['S'] for x in summary),74)
  self.assertEqual(sum(x['P'] for x in summary),161)
 def test_future_excluded(self):
  self.assertEqual(parse_match({'match':{'category_id':'D_ES','date':'2027-01-01','status':'Played'}})[1],'invalid_period_category_or_status')
 def test_wrong_age_excluded(self):
  self.assertEqual(parse_match({'match':{'category_id':'C_ES','date':'2026-10-01','status':'Played'}})[1],'invalid_period_category_or_status')
 def test_points_invalid(self):
  p={'match':{'match_id':'1','category_id':'D_ES','date':'2026-10-01','status':'Played','goals':[],'lineups':[{'player_id':'1','team_id':'2','goals':0,'assists':0,'points':9}]}}
  self.assertEqual(parse_match(p)[1],'points_reconciliation_failed')
if __name__=='__main__':unittest.main()
