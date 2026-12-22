import unittest
from sv_kattavuus import luokita, laske, yhdista

class KattavuusTestit(unittest.TestCase):
    def test_muodot(self):
        self.assertEqual(luokita('2014'), 'nelinumeroinen')
        self.assertEqual(luokita(14), 'kaksinumeroinen')
        self.assertEqual(luokita(None), 'puuttuva')
        self.assertEqual(luokita('1900-01-01'), 'virheellinen')
        self.assertEqual(luokita(True), 'virheellinen')
    def test_rivit(self):
        data = {'lineups': [{'player_id': 1234, 'name': 'EI_TULOSTETA', 'birthyear': 2014}, {'birthyear': ''}]}
        result = laske(data)
        self.assertEqual(result['luokat']['nelinumeroinen'], 1)
        self.assertEqual(result['luokat']['puuttuva'], 1)
        self.assertNotIn('EI_TULOSTETA', str(result))
        self.assertNotIn('1234', str(result))
    def test_minimi(self):
        a = laske({'lineups': [{'birthyear': 2014}]})
        self.assertFalse(yhdista([a])['riittava_otos'])
    def test_prosentti(self):
        a = laske({'lineups': [{'birthyear': 14}] * 30 + [{'birthyear': None}] * 10})
        r = yhdista([a])
        self.assertEqual(r['kattavuus_prosenttia'], 75.0)
        self.assertEqual(r['mittayksikko'], 'ottelukokoonpanon rivit; ei yksilöllisiä pelaajia')
    def test_puuttuva(self):
        self.assertIsNone(laske({'lineups': []}))
        self.assertIsNone(laske({'match': {'age_group': 'D'}}))

if __name__ == '__main__':
    unittest.main()
