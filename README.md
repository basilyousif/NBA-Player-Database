# NBAdb

NBAdb is a C++17 command-line player directory. It loads player records into a 30-bucket hash table and lets you list, search, add, delete, and count the loaded records.

## Build and run

Use a compiler with C++17 support and GNU Make. From the repository root on Linux or macOS:

```sh
make
./NBADatabase inputfile.txt
```

On Windows with MinGW in PowerShell:

```powershell
mingw32-make
.\NBADatabase.exe inputfile.txt
```

To smoke-test the bundled file, choose **2**, enter `LeBron James`, then choose **6**. The lookup should show his record, and the count should report 30 players. Choose **7** to quit.

## Player file format

Pass a text file with one pipe-delimited record per line and no header. The six fields are name, height in inches, weight in pounds, position, jersey number, and team. Blank lines are skipped. If a record is malformed, the program reports the line number and exits with an error.

Name lookup and deletion match the full name exactly. Letter lookup is case insensitive for ASCII letters. Menu additions and deletions are in memory for the current session.

## Import player game logs

Build NBAdb, then run the synthetic fixture. Use `./NBADatabase.exe` in PowerShell.

```sh
./NBADatabase --import-game-logs tests/fixtures/player-game-logs.csv
```

The fixture returns six player-game records across four games in two seasons. You can pass several CSV paths to import them together. The command validates records, loads them in memory, and reports the distinct games and player-game rows for each season. An invalid row or a duplicate `(player_id, game_id)` stops the import with a file name and line number.

Use UTF-8 CSV with the header shown in the fixture. Store IDs as 10-digit strings for games and positive integers for players. Use `YYYY-MM-DD` dates, `YYYY-YY` seasons, `1` for home, and `0` for away. Minutes are nonnegative decimals. Box-score counts are nonnegative integers, with a signed value allowed for `plus_minus`. Each row represents an appearance, including zero-point games. The season files below contain regular-season games.

### Prepare historical files

For the local season demo, download files from the [pinned NBA Game Logs snapshot](https://huggingface.co/datasets/cbratkovics/nba-game-logs/tree/b20b5601de213fa8e704ebffaafd18f182ea68c3/game_logs). Store them under `data/local/`, which Git ignores. The [dataset card](https://huggingface.co/datasets/cbratkovics/nba-game-logs) documents the data source and terms. The repository ships the synthetic fixture so anyone can run checks from a fresh checkout.

Install PyArrow in your Python environment with `python -m pip install pyarrow` to convert a local Parquet file. Use `python3` on systems where that is the Python 3 command.

```sh
python scripts/convert_game_logs.py data/local/game_logs_2023-24.parquet data/local/2023-24.csv
./NBADatabase --import-game-logs data/local/2023-24.csv
```

| Regular season | Games in snapshot | Player-game rows |
| --- | ---: | ---: |
| 2021–22 | 1,230 | 25,826 |
| 2022–23 | 1,230 | 25,687 |
| 2023–24 | 1,230 | 26,095 |
| 2024–25 | 1,223 | 26,158 |
| 2025–26 | 1,230 | 26,648 |

The source documents seven missing games for 2024–25. Treat results from that season as partial until those games can be reconciled.

Run the importer checks after building with `python tests/test_game_log_import.py`. The checks use synthetic data and Python's standard library.
