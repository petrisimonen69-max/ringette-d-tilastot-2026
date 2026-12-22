import unittest
import kerain


def payload(mid='900001', goals=1, assists=1, points=2, anonymous=0):
    return {'match': {
        'match_id': mid, 'category_id': 'D_ES', 'date': '2026-12-20', 'status': 'played',
        'lineups': [{'player_id': 'test-player', 'team_id': 'test-team',
                     'player_name': 'Testihenkilö', 'goals': goals,
                     'assists': assists, 'points': points}],
        'goals': ([{'player_id': 'test-player'}] * goals) + ([{}] * anonymous),
        'events': []
    }}


class KerainTests(unittest.TestCase):
    def test_discover_new_autumn_match(self):
        found = kerain.discover({'matches': [{'match_id': 900001, 'category_id': 'D_ES',
                                              'date': '2026-12-20', 'status': 'finished'}]}, 'D_ES')
        self.assertIn('900001', found)

    def test_discover_excludes_other_category(self):
        found = kerain.discover({'matches': [{'match_id': 900001, 'category_id': 'D_LS',
                                              'date': '2026-12-20'}]}, 'D_ES')
        self.assertNotIn('900001', found)

    def test_discover_excludes_spring(self):
        found = kerain.discover({'matches': [{'match_id': 900001, 'category_id': 'D_ES',
                                              'date': '2027-01-20'}]}, 'D_ES')
        self.assertEqual(found, {})

    def test_merge_updates_fixture_without_duplicate(self):
        before = [{'id': '900001', 'date': '2026-12-20', 'sarja': 'D_ES', 'status': 'fixture'}]
        discovered = {'900001': {'id': '900001', 'date': '2026-12-20',
                                 'sarja': 'D_ES', 'status': 'played'}}
        result = kerain.merge_matches(before, discovered)
        self.assertEqual(len(result), 1)
        self.assertEqual(result['900001']['status'], 'played')

    def test_parse_points(self):
        rows, error = kerain.parse_match(payload())
        self.assertIsNone(error)
        self.assertEqual((rows[0]['M'], rows[0]['S'], rows[0]['P']), (1, 1, 2))

    def test_anonymous_goals_not_assigned(self):
        rows, error = kerain.parse_match(payload(anonymous=2))
        self.assertIsNone(error)
        self.assertEqual(rows[0]['M'], 1)

    def test_invalid_points_rejected(self):
        rows, error = kerain.parse_match(payload(points=4))
        self.assertIsNone(rows)
        self.assertEqual(error, 'points_reconciliation_failed')

    def test_aggregate_two_matches(self):
        one, _ = kerain.parse_match(payload('900001'))
        two, _ = kerain.parse_match(payload('900002'))
        summary = kerain.aggregate([one, two])
        self.assertEqual(len(summary), 1)
        self.assertEqual((summary[0]['O'], summary[0]['M'], summary[0]['S'], summary[0]['P']),
                         (2, 2, 2, 4))

    def test_incomplete_run_preserves_old_data(self):
        old = {'players': [{'id': 'existing'}], 'matches': [{'id': 'existing-match'}]}
        catalog = {'900001': {'id': '900001', 'sarja': 'D_ES'}}
        audit = {'updated': '2026-12-22', 'discovery_ok': {'D_ES': True, 'D_LS': True}, 'rejected': {}}
        result = kerain.publish(old, catalog, {}, audit)
        self.assertEqual(result, old)
        self.assertFalse(audit['published'])


if __name__ == '__main__':
    unittest.main()
