"""Download and normalize the pinned historical season files for the demo."""

import argparse
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from convert_game_logs import convert


SNAPSHOT = ('https://huggingface.co/datasets/cbratkovics/nba-game-logs/resolve/'
            'b20b5601de213fa8e704ebffaafd18f182ea68c3/game_logs')
SEASONS = {
    '2021-22': 'febba85ec9ad206f9e425e549535bdd657a66f6a72cbdfb1c4f596e851740ce0',
    '2022-23': 'f398a553e4c92216fc2dfc4d25622470c8a62bd8254811fccb3496d4cafc553f',
    '2023-24': '5fff5e5a57dd73ea36b6610c61fb1cb182156ace89e5c8e1c7024427bb9eefc4',
    '2024-25': 'a4cc538112a7c4c7a4f42476022726159907ed71fc13cdd9a070c9950c2b50d6',
    '2025-26': '2119a573915ebcd548a290e9d2d9c509921adb85b7e01e570908f423d60cb3a3',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as scratch:
        for season, expected_hash in SEASONS.items():
            name = f'game_logs_{season}.parquet'
            local = Path(scratch) / name
            with urlopen(f'{SNAPSHOT}/{name}', timeout=45) as response:
                data = response.read(2_000_000)
            if hashlib.sha256(data).hexdigest() != expected_hash:
                parser.exit(1, f'Download for {season} did not match the pinned snapshot.\n')
            local.write_bytes(data)
            convert(local, args.destination / f'{season}.csv')
            print(f'Prepared {season}', flush=True)


if __name__ == '__main__':
    main()
