import unittest
from sv_diagnostiikka import paths_for_birth_fields, summarise_payload

class TestSV(unittest.TestCase):
    def test_finds_nested_sv(self):
        payload = {"match":{"lineups":[{"player_id":"test", "sv":14, "player_name":"Esimerkki"}]}}
        result = summarise_payload(payload)
        self.assertEqual(result["sv_fields"],[{"path":"match.lineups[].sv","value_type":"int"}])
        self.assertNotIn("Esimerkki",str(result))
        self.assertNotIn("test",str(result))
    def test_empty(self):
        self.assertEqual(summarise_payload({"match":{"lineups":[]}})["sv_fields"],[])
    def test_alt_birth_field(self):
        self.assertIn(("roster[].birth_year","str"),paths_for_birth_fields({"roster":[{"birth_year":"2014"}]}))
    def test_unknown_dynamic_keys_skipped(self):
        self.assertEqual(paths_for_birth_fields({"bad key": {"sv":2013}}), set())
if __name__=="__main__": unittest.main()
