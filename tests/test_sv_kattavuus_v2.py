import unittest
from collections import Counter
from sv_kattavuus_v2 import classify, get_lineups, ids_from_stats, summarize

class SVTest(unittest.TestCase):
    def test_match_nested(self):
        p={"match":{"match_id":"12345","lineups":[{"player_id":"synthetic","birthyear":"2014"}]}}
        rows,state=get_lineups(p,"12345")
        self.assertEqual(state,"ok")
        self.assertEqual(len(rows),1)
        self.assertIsNone(get_lineups(p,"99999")[0])
    def test_ei_juuritason_lineups(self):
        self.assertIsNone(get_lineups({"lineups":[{"birthyear":"2014"}]},"12345")[0])
    def test_formaatit(self):
        self.assertEqual([classify(x) for x in [None,"", "14",2014,"2000",True,"xx","1899"]],
                         ["puuttuva","puuttuva","kaksinumeroinen","nelinumeroinen","nelinumeroinen","virheellinen","virheellinen","virheellinen"])
    def test_validoidut_tunnukset(self):
        self.assertEqual(ids_from_stats({"matches":[{"id":"581075","verified":True},
                         {"id":"581076","verified":False},{"id":"x","verified":True}]}),["581075"])
    def test_pieni_otos(self):
        r=summarize(Counter({"nelinumeroinen":12}),1,2,Counter(),2)
        self.assertEqual(r["tulokset"]["tila"],"riittamaton_aineisto")
        self.assertNotIn("kokoonpanoriveja",r["tulokset"])
    def test_aggregaatit_ja_pienisolut(self):
        r=summarize(Counter({"nelinumeroinen":19,"puuttuva":1}),2,2,Counter(),4)
        self.assertEqual(r["tulokset"]["kattavuus_prosenttia"],95.0)
        self.assertIsInstance(r["tulokset"]["muotoluokat"],str)
        self.assertNotIn("player_id", str(r))
    def test_isot_solut(self):
        r=summarize(Counter({"nelinumeroinen":20,"puuttuva":5}),2,2,Counter(),4)
        self.assertEqual(r["tulokset"]["muotoluokat"]["puuttuva"],5)
if __name__=='__main__': unittest.main()
