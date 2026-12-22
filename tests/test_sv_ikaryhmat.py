import unittest
from sv_ikaryhmat import aggregate,year,extract

class TestSV(unittest.TestCase):
    def stats(self,n):
        return {'matches':[{'id':'123','verified':True}], 'players':[{'player_id':str(i),'team_id':'t','alue':'ES','O':2,'M':1,'S':1,'P':2} for i in range(n)],'teams':[{'team_id':'t','joukkue':'Testi'}]}
    def response(self,n,y='2014'):
        return {'match':{'match_id':'123','lineups':[{'player_id':str(i),'team_id':'t','birthyear':y} for i in range(n)]}}
    def test_year(self):
        self.assertEqual(year('2014'),2014)
        self.assertIsNone(year('14'));self.assertIsNone(year('teksti'));self.assertIsNone(year(True))
    def test_wrong_match(self):
        self.assertIsNone(extract(self.response(2),'999'))
    def test_suppression(self):
        out=aggregate(self.stats(14),{'123':self.response(14)})
        self.assertEqual(out['yhteenveto'],[])
    def test_valid_group(self):
        out=aggregate(self.stats(15),{'123':self.response(15)})
        self.assertEqual(out['tila'],'ok')
        a=[x for x in out['yhteenveto'] if x['taso']=='ika']
        self.assertEqual(a[0]['pisteet'],30)
        self.assertEqual(a[0]['pelaajia'],15)
        self.assertNotIn('player_id',str(out))
        self.assertNotIn('birthyear',str(out))
    def test_conflict_excludes(self):
        payload=self.response(15)
        payload['match']['lineups'].append({'player_id':'0','team_id':'t','birthyear':'2013'})
        out=aggregate(self.stats(15),{'123':payload})
        self.assertEqual(out['yhteenveto'],[])
    def test_incomplete(self):
        out=aggregate(self.stats(15),{})
        self.assertEqual(out['tila'],'puutteellinen')
        self.assertEqual(out['yhteenveto'],[])
if __name__=='__main__':unittest.main()
