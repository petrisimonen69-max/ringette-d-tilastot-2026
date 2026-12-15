import unittest
from kerain import groups_in_category,normalize_players,normalize_teams,validate,area
class Tests(unittest.TestCase):
 def test_group_ids(self):
  c={'competition_id':'11','category_id':'22','category_abbrevation':'D_ES','groups':[{'group_id':'1','group_name':'A'},{'group_id':'2'}]}
  self.assertEqual([x['group_id'] for x in groups_in_category(c)],['1','2'])
 def test_players(self):
  x=normalize_players([{'player_name':'Test','goals':2,'assists':1,'points':3,'team_name':'A'}],'D_ES')
  self.assertEqual((x[0]['M'],x[0]['S'],x[0]['P']),(2,1,3))
 def test_teams_missing_not_zero(self):
  x=normalize_teams([{'team_name':'A','matches_played':'3'}],'D_LS')
  self.assertIsNone(x[0]['P'])
 def test_bad_points(self):
  x=normalize_players([{'player_name':'Test','goals':2,'assists':1,'points':7}],'D_ES')
  self.assertIn('player_points_mismatch',validate(x,[]))
 def test_regions(self):
  self.assertEqual(area('D_IS'),'IS')
if __name__=='__main__':unittest.main()

from kerain import normalize_match

class MatchTests(unittest.TestCase):
    def test_autumn_completed(self):
        x=normalize_match({'match_id':123,'category_abbrevation':'D_ES','match_date':'2026-10-03','match_status':'finished'})
        self.assertTrue(x['verified']);self.assertEqual(x['date'],'2026-10-03')
    def test_future_period_excluded(self):
        self.assertIsNone(normalize_match({'match_id':1,'category_abbrevation':'D_ES','match_date':'2027-01-01'}))
    def test_other_series_excluded(self):
        self.assertIsNone(normalize_match({'match_id':1,'category_abbrevation':'C_ES','match_date':'2026-10-01'}))
    def test_unknown_status_not_verified(self):
        self.assertFalse(normalize_match({'match_id':1,'category_abbrevation':'D_LS','match_date':'2026-11-01'})['verified'])
    def test_missing_date_excluded(self):
        self.assertIsNone(normalize_match({'match_id':1,'category_abbrevation':'D_LS'}))
