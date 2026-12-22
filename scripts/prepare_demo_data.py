"""Download and normalize the pinned historical season files for the demo."""

import argparse
import hashlib
from itertools import chain
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from convert_game_logs import COLUMNS, read_game_logs, write_game_logs


SNAPSHOT = ('https://huggingface.co/datasets/cbratkovics/nba-game-logs/resolve/'
            'b20b5601de213fa8e704ebffaafd18f182ea68c3/game_logs')
SEASONS = {
    '2021-22': 'febba85ec9ad206f9e425e549535bdd657a66f6a72cbdfb1c4f596e851740ce0',
    '2022-23': 'f398a553e4c92216fc2dfc4d25622470c8a62bd8254811fccb3496d4cafc553f',
    '2023-24': '5fff5e5a57dd73ea36b6610c61fb1cb182156ace89e5c8e1c7024427bb9eefc4',
    '2024-25': 'a4cc538112a7c4c7a4f42476022726159907ed71fc13cdd9a070c9950c2b50d6',
    '2025-26': '2119a573915ebcd548a290e9d2d9c509921adb85b7e01e570908f423d60cb3a3',
}
SPORTSDATAVERSE = ('https://github.com/sportsdataverse/sportsdataverse-data/releases/download/'
                  'nba_stats_player_game_logs')
MISSING_2024_25 = {
    '0022400524', '0022400532', '0022400537', '0022400538', '0022400617', '0022400627', '0022400988',
}


def download(url, destination, expected_hash):
    with urlopen(url, timeout=45) as response:
        data = response.read(2_000_000)
    if hashlib.sha256(data).hexdigest() != expected_hash:
        raise ValueError(f'Download for {destination.name} did not match the pinned checksum.')
    destination.write_bytes(data)
    return destination


def sportsdataverse_rows(path, season, game_ids=None):
    from pyarrow.parquet import read_table

    filters = [('season_type', '=', 'regular-season'), ('season_id', '=', f'2{season[:4]}')]
    if game_ids is not None:
        filters.append(('game_id', 'in', sorted(game_ids)))
    derived = {'season', 'team', 'opponent', 'home', 'minutes'}
    fields = [column for column in COLUMNS if column not in derived] + ['team_abbreviation', 'matchup', 'min']
    table = read_table(path, columns=fields, filters=filters)
    found = set(table['game_id'].to_pylist())
    if not found or (game_ids is not None and found != game_ids):
        raise ValueError(f'SportsDataverse coverage did not match the requested games for {season}.')
    for row in table.to_pylist():
        team, location, opponent = row.pop('matchup').split()
        if team != row.pop('team_abbreviation') or location not in {'vs.', '@'}:
            raise ValueError(f'Invalid matchup for {row["game_id"]}.')
        minutes = row.pop('min')
        yield dict(row, season=season, team=team, opponent=opponent, home=int(location == 'vs.'), minutes=minutes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as scratch:
        staging = Path(scratch)
        older = download(f'{SPORTSDATAVERSE}/player_game_logs_2021.parquet', staging / '2020-21.parquet',
                         '820fe7b2e5ee8b6496e25805ff5ab7788c3e248a04d05d94735701e12b127542')
        write_game_logs(sportsdataverse_rows(older, '2020-21'), args.destination / '2020-21.csv')
        print('Prepared 2020-21', flush=True)
        for season, expected_hash in SEASONS.items():
            name = f'game_logs_{season}.parquet'
            local = download(f'{SNAPSHOT}/{name}', staging / name, expected_hash)
            rows = read_game_logs(local)
            if season == '2024-25':
                supplement = download(f'{SPORTSDATAVERSE}/player_game_logs_2025.parquet', staging / 'repair.parquet',
                                      '09358c6f028bfdeea25dca4932aae7322e47f431644e334e61e8f3210f60a6a2')
                original = list(rows)
                if {row['game_id'] for row in original} & MISSING_2024_25:
                    raise ValueError('The base snapshot already contains one of the replacement games.')
                rows = chain(original, sportsdataverse_rows(supplement, season, MISSING_2024_25))
            write_game_logs(rows, args.destination / f'{season}.csv')
            print(f'Prepared {season}', flush=True)


if __name__ == '__main__':
    main()
