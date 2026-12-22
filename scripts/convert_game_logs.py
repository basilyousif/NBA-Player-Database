"""Convert local NBA game-log Parquet into NBAdb's normalized CSV format."""

import argparse
import csv
from datetime import date
from pathlib import Path
import tempfile


COLUMNS = (
    'game_id', 'game_date', 'season', 'player_id', 'player_name', 'team', 'opponent',
    'home', 'minutes', 'pts', 'reb', 'ast', 'fgm', 'fga', 'fg3m', 'fg3a', 'ftm',
    'fta', 'oreb', 'dreb', 'stl', 'blk', 'tov', 'pf', 'plus_minus',
)


def read_game_logs(source: Path):
    from pyarrow.parquet import ParquetFile

    parquet = ParquetFile(source)
    missing_columns = set(COLUMNS) - set(parquet.schema_arrow.names)
    if missing_columns:
        raise ValueError('Missing Parquet columns: ' + ', '.join(sorted(missing_columns)))
    for batch in parquet.iter_batches(columns=list(COLUMNS)):
        for row in batch.to_pylist():
            if not isinstance(row['game_date'], date) or not isinstance(row['home'], bool):
                raise ValueError('Expected a game date and a boolean home value')
            row['game_date'] = row['game_date'].strftime('%Y-%m-%d')
            row['home'] = int(row['home'])
            yield row


def write_game_logs(rows, destination: Path) -> None:
    temporary = tempfile.NamedTemporaryFile(
        mode='w', encoding='utf-8', newline='', dir=destination.parent, delete=False,
    )
    temporary_path = Path(temporary.name)
    try:
        with temporary as output:
            writer = csv.DictWriter(output, fieldnames=COLUMNS, lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def convert(source: Path, destination: Path) -> None:
    write_game_logs(read_game_logs(source), destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='local Parquet file')
    parser.add_argument('destination', type=Path, help='destination CSV file')
    args = parser.parse_args()

    try:
        if args.source.resolve() == args.destination.resolve():
            raise ValueError('The source and destination must be different files')
        convert(args.source, args.destination)
    except ModuleNotFoundError as error:
        if error.name != 'pyarrow':
            raise
        parser.exit(1, 'Install PyArrow with python -m pip install pyarrow.\n')
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
