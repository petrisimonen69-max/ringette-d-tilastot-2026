import json
import unittest
from sv_diagnostiikka_v2 import inspect_response, clean_keys, status_group

class SVReportTests(unittest.TestCase):
    def test_birth_candidate_player_only(self):
        payload={'match':{'age_group':'D','lineups':[{'player_id':'SECRET_PID', 'player_name':'SECRET_NAME', 'birth_year':2014, 'number':17}]}}
        report=inspect_response(payload)
        self.assertEqual(report['birth_candidate_paths'],['birth_year'])
        serialized=json.dumps(report)
        for secret in ['SECRET_PID','SECRET_NAME','2014','17']:
            self.assertNotIn(secret,serialized)
        self.assertNotIn('age_group',serialized)

    def test_does_not_confuse_age_group(self):
        x=inspect_response({'match':{'lineups':[{'player_id':789,'age_group':'D'}]}})
        self.assertEqual(x['birth_candidate_paths'],[])

    def test_empty_and_wrong_shapes(self):
        self.assertIsNone(inspect_response({'other':{}}))
        self.assertFalse(inspect_response({'match':{'lineups':None}})['has_player_rows'])
        self.assertFalse(inspect_response({'match':{'lineups':[]}})['has_player_rows'])

    def test_dynamic_keys_and_string_content_are_not_written(self):
        x=clean_keys({'1234':{'birth_year':2014}, 'player_name':'MaiTesti', 'sv':'14','player':{'birth_year':2013}})
        text=json.dumps(x)
        for val in ['1234','MaiTesti','2014','2013', '\"14\"']:
            self.assertNotIn(val,text)
        self.assertIn('player.birth_year',text)

    def test_http_groups(self):
        self.assertEqual(status_group(403),'authorization_rejected')
        self.assertEqual(status_group(502),'5xx')

if __name__ == '__main__': unittest.main()
