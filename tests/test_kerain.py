import unittest
from kerain import parse_match,aggregate

def payload(mid='581000',goals=None,category='D_ES',status='Played'):
    if goals is None:goals=[{'player_id':7,'team_id':2},{'player_id':None,'team_id':2}]
    return {'match':{'match_id':mid,'date':'2026-12-05','category_id':category,'status':status,'goals':goals,
        'lineups':[{'player_id':7,'team_id':2,'player_name':'Anonyymi A','goals':1,'assists':1,'points':2}], 'events':[]}}
class Tests(unittest.TestCase):
 def test_unattributed_goal(self):
  rows,err=parse_match(payload());self.assertIsNone(err);self.assertEqual(rows[0]['M'],1)
 def test_points(self):
  rows,_=parse_match(payload());self.assertEqual(rows[0]['P'],2)
 def test_other_age(self):
  self.assertIsNotNone(parse_match(payload(category='C_ES'))[1])
 def test_status(self):
  self.assertIsNotNone(parse_match(payload(status='Scheduled'))[1])
 def test_bad_goal_count(self):
  self.assertEqual(parse_match(payload(goals=[{'player_id':7},{'player_id':8}]))[1],'goal_reconciliation_failed')
 def test_aggregate(self):
  r,_=parse_match(payload());a=aggregate([r,r]);self.assertEqual((a[0]['O'],a[0]['P']),(2,4))
if __name__=='__main__':unittest.main()
