import unittest
from kerain import normalize_group, validate, code_region

class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.group = {
            'category_abbrevation': 'D_ES', 'group_id': 17, 'group_name': 'A',
            'teams': [{'team_id': 1, 'team_name': 'Testijoukkue', 'matches_played': 3,
                       'matches_won': 2, 'matches_tied': 1, 'matches_lost': 0,
                       'goals_for': 10, 'goals_against': 5, 'goals_diff': 5, 'points': 5}],
            'player_statistics': [{'player_id': 99, 'player_name': 'Testipelaaja',
                                   'team_id': 1, 'team_name': 'Testijoukkue',
                                   'matches_played': 3, 'goals': 2, 'assists': 1,
                                   'points': 3, 'penaltyminutes': 2}]
        }
    def test_parse(self):
        players, teams = normalize_group(self.group)
        self.assertEqual((len(players), len(teams)), (1, 1))
        self.assertEqual(players[0]['P'], 3)
        self.assertEqual(teams[0]['ME'], 5)
        self.assertEqual(teams[0]['T'], 1)
        self.assertEqual(validate(players, teams), {})
    def test_wrong_points(self):
        players, teams = normalize_group(self.group)
        players[0]['P'] = 9
        self.assertIn('player_points_mismatch', validate(players, teams))
    def test_wrong_goal_diff(self):
        players, teams = normalize_group(self.group)
        teams[0]['ME'] = 100
        self.assertIn('team_goal_difference_mismatch', validate(players, teams))
    def test_missing_is_not_zero(self):
        self.group['player_statistics'][0].pop('assists')
        players, _ = normalize_group(self.group)
        self.assertIsNone(players[0]['S'])
    def test_region(self):
        self.assertEqual(code_region('D_LS'), 'LS')
        self.assertEqual(code_region('D_IS'), 'IS')

if __name__ == '__main__':
    unittest.main()
