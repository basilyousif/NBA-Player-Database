import csv
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / ('NBADatabase.exe' if os.name == 'nt' else 'NBADatabase')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'player-game-logs.csv'


def run_rank(*options, source=FIXTURE):
    return subprocess.run(
        [BINARY, '--rank-players', source, *options], cwd=ROOT, capture_output=True,
        text=True, encoding='utf-8', timeout=10,
    )


def ranked_rows(result):
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return list(csv.DictReader(result.stdout.splitlines(), delimiter='\t'))


class PlayerRankingTests(unittest.TestCase):
    def test_player_totals_across_teams_and_zero_point_appearances(self):
        rows = ranked_rows(run_rank('--season', '2023-24'))
        self.assertEqual([row['player_id'] for row in rows], ['9001', '9002', '9003'])
        self.assertEqual(rows[0], {
            'rank': '1', 'player_id': '9001', 'player': 'Ada Sample', 'games': '3',
            'total_pts': '60', 'pts_per_game': '20.0',
        })
        self.assertEqual(rows[1]['player'], 'Example, "Quinn"')

    def test_filters_combine_before_games_and_averages_are_counted(self):
        rows = ranked_rows(run_rank(
            '--player', 'Ada Sample', '--team', 'DDD', '--opponent', 'BBB', '--venue', 'home',
            '--from-season', '2023-24', '--to-season', '2023-24',
            '--from-date', '2024-02-29', '--to-date', '2024-02-29', '--stat', 'ast',
        ))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['games'], rows[0]['total_ast'], rows[0]['ast_per_game']), ('1', '8', '8.0'))

        result = run_rank('--season', '2023-24', '--player-id', '9001', '--venue', 'away', '--min-games', '2')
        self.assertEqual(ranked_rows(result), [])
        self.assertIn('No players meet the ranking filters', result.stderr)

    def test_inclusive_minimum_games(self):
        at_limit = ranked_rows(run_rank('--season', '2023-24', '--min-games', '3'))
        self.assertEqual([row['player_id'] for row in at_limit], ['9001'])
        self.assertEqual(ranked_rows(run_rank('--season', '2023-24', '--min-games', '4')), [])

    def test_signed_stat_and_multiseason_range(self):
        rows = ranked_rows(run_rank(
            '--player-id', '9002', '--from-season', '2023-24', '--to-season', '2024-25',
            '--stat', 'plus_minus', '--min-value', '-3.0',
        ))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['games'], rows[0]['total_plus_minus'], rows[0]['plus_minus_per_game']),
                         ('2', '-6', '-3.0'))

    def test_order_and_threshold_use_unrounded_values(self):
        with FIXTURE.open(encoding='utf-8', newline='') as source:
            original = next(csv.DictReader(source))

        rows = [
            {**original, 'game_id': f'{game_id:010d}', 'player_name': 'Rounded to 25',
             'player_id': '1', 'pts': '24' if game_id == 1 else '25'}
            for game_id in range(1, 31)
        ]
        rows.extend([
            {**original, 'player_name': 'Exact 25', 'player_id': '2', 'pts': '25'},
            {**original, 'player_name': 'Same average', 'player_id': '3', 'pts': '25'},
        ])

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'threshold.csv'
            with path.open('w', encoding='utf-8', newline='') as output:
                writer = csv.DictWriter(output, original.keys())
                writer.writeheader()
                writer.writerows(rows)

            average = ranked_rows(run_rank(source=path))
            self.assertEqual([row['player_id'] for row in average], ['2', '3', '1'])
            self.assertEqual([row['pts_per_game'] for row in average], ['25.0', '25.0', '25.0'])
            self.assertEqual([row['player_id'] for row in ranked_rows(run_rank('--min-value', '25', source=path))],
                             ['2', '3'])
            self.assertEqual([row['player_id'] for row in ranked_rows(run_rank('--limit', '1', source=path))], ['2'])
            by_total = ranked_rows(run_rank('--aggregation', 'total', '--min-value', '26', source=path))
            self.assertEqual([(row['player_id'], row['total_pts']) for row in by_total], [('1', '749')])

    def test_player_name_resolves_to_a_stable_id(self):
        with FIXTURE.open(encoding='utf-8', newline='') as source:
            original = next(csv.DictReader(source))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'names.csv'
            with path.open('w', encoding='utf-8', newline='') as output:
                writer = csv.DictWriter(output, original.keys())
                writer.writeheader()
                writer.writerow({**original, 'player_name': 'Earlier Name'})
                writer.writerow({**original, 'game_id': '0000000002', 'game_date': '2023-11-10',
                                 'player_name': 'New\t"Name"'})
                writer.writerow({**original, 'player_id': '9002', 'player_name': 'New\t"Name"'})

            rows = ranked_rows(run_rank('--player', 'Earlier Name', source=path))
            self.assertEqual([(row['player_id'], row['player'], row['games']) for row in rows],
                             [('9001', 'New\t"Name"', '2')])
            ambiguous = run_rank('--player', 'New\t"Name"', source=path)
            self.assertEqual(ambiguous.returncode, 1)
            self.assertIn('More than one player matches', ambiguous.stderr)

    def test_unavailable_season_and_invalid_options(self):
        unavailable = run_rank('--season', '2020-21')
        self.assertEqual(ranked_rows(unavailable), [])
        self.assertIn('No imported games in the requested season range', unavailable.stderr)
        for options, diagnostic in (
            (('--stat', 'true_shooting'), 'Unknown box-score stat'),
            (('--from-date', '2024-04-01', '--to-date', '2024-01-01'), 'First date must be'),
            (('--from-season', '2024-25', '--to-season', '2023-24'), 'First season must be'),
            (('--season', '2023-24', '--from-season', '2021-22'), 'Use --season or a season range'),
            (('--min-games', '0'), 'requires a positive integer'),
            (('--min-value', 'nan'), 'requires a finite number'),
            (('--venue', 'neutral'), 'requires home or away'),
            (('--stat', 'pts', '--stat', 'ast'), 'Repeated option'),
            (('--not-real', 'word'), 'Unknown option'),
            (('--stat',), 'Missing value'),
        ):
            with self.subTest(options=options):
                result = run_rank(*options)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, '')
                self.assertIn(diagnostic, result.stderr)


if __name__ == '__main__':
    unittest.main()
