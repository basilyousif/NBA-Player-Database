"""Opt in to five live Gemini checks using the local 2023-24 game logs."""

import argparse
import getpass
import os
from pathlib import Path
import subprocess
import sys
import warnings


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from ask_nbadb import ENGINE, translate
from nbadb_query import Catalog, QueryError, engine_command


CASES = (
    ('25 PPG ranking', 'Which players averaged at least 25 points per game in 2023-24? Give me all of them.',
     ['--rank-players', '--season', '2023-24', '--stat', 'pts', '--min-value', '25']),
    ('ranking paraphrase', 'List every 2023-24 player at 25 PPG or higher. Include anyone who played.',
     ['--rank-players', '--season', '2023-24', '--stat', 'pts', '--min-value', '25']),
    ('filtered game log', 'Show points, rebounds and assists in Nikola Jokic’s last two games against the Lakers in 2023-24.',
     ['--game-log', '--player-id', '203999', '--opponent', 'LAL', '--season', '2023-24', '--last', '2',
      '--stat', 'pts', '--stat', 'reb', '--stat', 'ast']),
    ('40-point games', 'How many 40-point games did Luka Doncic have in the 2023-24 regular season?',
     ['--count-games', '--player-id', '1629029', '--season', '2023-24', '--stat', 'pts', '--at-least', '40']),
    ('player comparison', 'Compare Joel Embiid and Nikola Jokic side by side in points and assists per game in 2023-24.',
     ['--compare-players', '--player-id', '203954', '--player-id', '203999', '--season', '2023-24',
      '--stat', 'pts', '--stat', 'ast']),
)


def execute(command, environment):
    return subprocess.run(command, env=environment, capture_output=True, text=True, encoding='utf-8',
                          timeout=20, check=True).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True, help='local normalized 2023-24 CSV')
    args = parser.parse_args()
    try:
        if not ENGINE.is_file():
            raise QueryError('Build NBAdb before running the live check.')
        catalog = Catalog.read([args.data])
        if not {'2023-24'}.issubset(catalog.seasons):
            raise QueryError('Use a game-log file containing the 2023-24 regular season.')
        direct_env = {key: value for key, value in os.environ.items() if key.upper() != 'GEMINI_API_KEY'}
        expected = []
        for label, question, (mode, *options) in CASES:
            reference = execute([ENGINE, mode, args.data.resolve(), *options], direct_env)
            expected.append((label, question, reference))
        if len(expected[0][2].splitlines()) != 19:
            raise QueryError('Use the complete pinned 2023-24 season for the reference checks.')

        key = os.environ.get('GEMINI_API_KEY', '').strip()
        if not key:
            with warnings.catch_warnings():
                warnings.simplefilter('error', getpass.GetPassWarning)
                key = getpass.getpass('Gemini API key: ').strip()
        for label, question, reference in expected:
            try:
                translated = translate(question, catalog, key)
                command, interpretation = engine_command(translated, catalog, ENGINE, [args.data])
            except QueryError as error:
                raise QueryError(f'{label}: {error}') from error
            actual = execute(command, direct_env)
            if actual != reference:
                raise QueryError(f'{label} returned different results from the direct C++ query. {interpretation}')
            print(f'PASS {label}', flush=True)
        print('All five live Gemini checks passed.')
    except getpass.GetPassWarning:
        parser.exit(1, 'Open an interactive PowerShell window for the masked Gemini key prompt.\n')
    except (QueryError, OSError, subprocess.SubprocessError, EOFError) as error:
        parser.exit(1, f'Live check failed: {error}\n')


if __name__ == '__main__':
    main()
