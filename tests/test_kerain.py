import unittest
from kerain import group_payload, normalize, validate

class Tests(unittest.TestCase):
    def setUp(self):
        self.g={'category_abbrevation':'D_ES','group_id':3,'group_name':'A',
                'teams':[{'team_name':'Testijoukkue','matches_played':3,'matches_won':2,
                          'matches_tied':1,'matches_lost':0,'goals_for':10,'goals_against':5,
                          'goals_diff':5,'points':5}],
                'player_statistics':[{'player_id':1,'player_name':'Testipelaaja','team_name':'Testijoukkue',
                                      'goals':2,'assists':1,'points':3,'matches_played':3,'penaltyminutes':2}]}
    def test_wrapped(self):
        self.assertEqual(group_payload({'group':self.g})[0][0],self.g)
    def test_nested(self):
        self.assertEqual(group_payload({'data':{'group':self.g}})[0][0],self.g)
    def test_direct(self):
        self.assertEqual(group_payload(self.g)[0][0],self.g)
    def test_unrecognized(self):
        self.assertEqual(group_payload({'success':True})[1],'unrecognized_group_envelope')
    def test_normalize(self):
        p,t=normalize(self.g,'D_ES');self.assertEqual((len(p),len(t)),(1,1));self.assertEqual(validate(p,t),{})
    def test_bad_points(self):
        p,t=normalize(self.g,'D_ES');p[0]['P']=99;self.assertIn('player_points_mismatch',validate(p,t))
    def test_missing_not_zero(self):
        self.g['player_statistics'][0].pop('assists');p,_=normalize(self.g,'D_ES');self.assertIsNone(p[0]['S'])

if __name__=='__main__':unittest.main()
