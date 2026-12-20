import csv
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / ('NBADatabase.exe' if os.name == 'nt' else 'NBADatabase')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'player-game-logs.csv'


def import_logs(*paths):
    return subprocess.run(
        [BINARY, '--import-game-logs', *paths], cwd=ROOT, capture_output=True,
        text=True, encoding='utf-8', timeout=10,
    )


class GameLogImportTests(unittest.TestCase):
    def test_fixture_counts_by_season(self):
        result = import_logs(FIXTURE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        self.assertEqual(result.stdout.splitlines(), [
            'Imported 6 player-game records.',
            'Season\tGames\tPlayer-game rows',
            '2023-24\t3\t5',
            '2024-25\t1\t1',
        ])

    def test_duplicate_across_inputs_fails_without_summary(self):
        result = import_logs(FIXTURE, FIXTURE)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertIn(':2: Duplicate player-game record', result.stderr)
        self.assertIn('0000000001', result.stderr)

    def test_invalid_fields_report_the_file_and_line(self):
        with FIXTURE.open(encoding='utf-8', newline='') as source:
            reader = csv.DictReader(source)
            original = next(reader)
            columns = reader.fieldnames

        invalid_fields = (
            ('game_date', '2023-02-29', 'Invalid calendar date'),
            ('game_date', '2025-01-01', 'game_date is outside the season years'),
            ('season', '2023-25', 'Season does not span consecutive years'),
            ('home', '2', 'Expected home to be 0 or 1'),
            ('pts', '-1', 'Negative box-score value for pts'),
            ('pts', '25x', 'Invalid integer for pts'),
            ('minutes', '-1', 'Invalid minutes'),
            ('player_id', '0', 'Expected a positive player_id'),
            ('game_id', '1', 'Expected a 10-digit game_id'),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'bad.csv'
            for field, value, diagnostic in invalid_fields:
                with self.subTest(field=field, value=value):
                    with path.open('w', encoding='utf-8', newline='') as output:
                        writer = csv.DictWriter(output, columns)
                        writer.writeheader()
                        writer.writerow({**original, field: value})
                    result = import_logs(path)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, '')
                    self.assertIn(f'bad.csv:2: {diagnostic}', result.stderr)

    def test_malformed_csv_and_unreadable_file(self):
        header = FIXTURE.read_text(encoding='utf-8').splitlines()[0]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'bad.csv'
            for text, diagnostic in (
                ('', 'Missing game-log header'),
                ('wrong,header\n', 'Invalid game-log header'),
                (f'{header}\n"unfinished', 'Invalid quoted CSV field'),
                (f'{header}\n123,456\n', 'Expected 25 game-log columns'),
            ):
                with self.subTest(diagnostic=diagnostic):
                    path.write_text(text, encoding='utf-8')
                    result = import_logs(path)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(diagnostic, result.stderr)

            missing = import_logs(Path(directory) / 'missing.csv')
            self.assertEqual(missing.returncode, 1)
            self.assertIn('Could not open game logs:', missing.stderr)

    def test_bom_crlf_and_no_trailing_newline(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fixture.csv'
            text = FIXTURE.read_text(encoding='utf-8').rstrip('\n')
            path.write_bytes(b'\xef\xbb\xbf' + text.replace('\n', '\r\n').encode('utf-8'))
            result = import_logs(path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, import_logs(FIXTURE).stdout)


if __name__ == '__main__':
    unittest.main()
