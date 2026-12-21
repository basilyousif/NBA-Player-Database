import csv
import os
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / ('NBADatabase.exe' if os.name == 'nt' else 'NBADatabase')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'player-game-logs.csv'


def run_query(mode, *options):
    return subprocess.run(
        [BINARY, mode, FIXTURE, *options], cwd=ROOT, capture_output=True,
        text=True, encoding='utf-8', timeout=10,
    )


def read_rows(result, *, header=True):
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    reader = csv.DictReader if header else csv.reader
    return list(reader(result.stdout.splitlines(), delimiter='\t'))


class PlayerQueryTests(unittest.TestCase):
    def test_game_log_orders_filtered_results_before_last_n(self):
        rows = read_rows(run_query(
            '--game-log', '--player-id', '9001', '--season', '2023-24', '--venue', 'home',
            '--from-date', '2023-11-01', '--to-date', '2024-02-29', '--last', '2',
            '--stat', 'pts', '--stat', 'ast',
        ))
        self.assertEqual([(row['game_date'], row['game_id'], row['pts'], row['ast']) for row in rows], [
            ('2024-02-29', '0000000003', '33', '8'),
            ('2023-11-01', '0000000001', '27', '6'),
        ])
        self.assertNotIn('reb', rows[0])

        rows = read_rows(run_query(
            '--game-log', '--player', 'Ada Sample', '--team', 'AAA', '--opponent', 'CCC',
            '--venue', 'away', '--last', '1',
        ))
        self.assertEqual([(row['game_date'], row['venue'], row['pts']) for row in rows], [
            ('2023-12-14', 'away', '0'),
        ])

    def test_last_game_stays_in_the_requested_season(self):
        rows = read_rows(run_query('--game-log', '--player-id', '9002', '--season', '2023-24', '--last', '1'))
        self.assertEqual([(row['game_date'], row['pts']) for row in rows], [('2023-11-01', '18')])

    def test_threshold_is_inclusive_and_retains_zero_counts(self):
        rows = read_rows(run_query(
            '--count-games', '--season', '2023-24', '--stat', 'pts', '--at-least', '27', '--limit', '2',
        ))
        self.assertEqual([(row['player_id'], row['games'], row['qualifying_games']) for row in rows], [
            ('9001', '3', '2'), ('9002', '1', '0'),
        ])
        rows = read_rows(run_query(
            '--count-games', '--player-id', '9001', '--stat', 'pts', '--at-least', '100',
            '--opponent', 'BBB', '--venue', 'home',
        ))
        self.assertEqual([(row['games'], row['qualifying_games']) for row in rows], [('2', '0')])

    def test_threshold_uses_matching_games_for_minimum_and_signed_stats(self):
        rows = read_rows(run_query(
            '--count-games', '--season', '2023-24', '--stat', 'plus_minus', '--at-least', '-4',
            '--min-games', '2',
        ))
        self.assertEqual([(row['player_id'], row['games'], row['qualifying_games']) for row in rows], [
            ('9001', '3', '3'),
        ])
        rows = read_rows(run_query(
            '--count-games', '--season', '2023-24', '--at-least', '25', '--venue', 'away', '--min-games', '2',
        ))
        self.assertEqual(rows, [])

    def test_comparison_keeps_player_order_and_separate_denominators(self):
        rows = read_rows(run_query(
            '--compare-players', '--season', '2023-24', '--player', 'Example, "Quinn"', '--player-id', '9001',
            '--stat', 'pts', '--stat', 'ast',
        ), header=False)
        self.assertEqual(rows, [
            ['metric', 'Example, "Quinn"', 'Ada Sample'],
            ['player_id', '9002', '9001'],
            ['games', '1', '3'],
            ['total_pts', '18', '60'],
            ['pts_per_game', '18.0', '20.0'],
            ['total_ast', '5', '17'],
            ['ast_per_game', '5.0', '5.7'],
        ])

    def test_comparison_distinguishes_zero_points_from_no_games(self):
        rows = read_rows(run_query(
            '--compare-players', '--player-id', '9001', '--player-id', '9002', '--player-id', '9003',
            '--season', '2023-24', '--opponent', 'CCC', '--venue', 'away', '--stat', 'pts',
        ), header=False)
        self.assertEqual(rows[2:], [
            ['games', '1', '0', '0'],
            ['total_pts', '0', '0', '0'],
            ['pts_per_game', '0.0', 'N/A', 'N/A'],
        ])

    def test_rejects_missing_or_incompatible_query_options(self):
        for mode, options, diagnostic in (
            ('--game-log', (), 'Choose a player'),
            ('--game-log', ('--player-id', '9001', '--last', '0'), 'requires a positive integer'),
            ('--game-log', ('--player-id', '9001', '--limit', '2'), 'Unknown option: --limit'),
            ('--count-games', (), 'Use --at-least'),
            ('--count-games', ('--at-least', '25.5'), 'requires an integer'),
            ('--compare-players', ('--player-id', '9001'), 'Select at least two'),
            ('--compare-players', ('--player', 'Ada Sample', '--player-id', '9001'), 'positive and distinct'),
            ('--compare-players', ('--player-id', '9001', '--player-id', '9999'), 'No imported player has ID'),
        ):
            with self.subTest(mode=mode, options=options):
                result = run_query(mode, *options)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, '')
                self.assertIn(diagnostic, result.stderr)


if __name__ == '__main__':
    unittest.main()
