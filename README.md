# NBAdb

NBAdb is a C++17 command-line tool for looking up player records and querying historical game logs. It includes a 30-bucket hash table for the player directory and a separate query engine for regular-season box scores.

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

## Rank players

Use `--rank-players` with the same CSV files. This fixture example ranks players who averaged at least 20 points in 2023–24 while playing at least three games.

```sh
./NBADatabase --rank-players tests/fixtures/player-game-logs.csv --season 2023-24 --stat pts --min-value 20 --min-games 3
```

For the historical 25 PPG demo, convert the 2023–24 file as above and pass it to the ranking command. Omit `--min-games` to include any player with a matching appearance.

```sh
./NBADatabase --rank-players data/local/2023-24.csv --season 2023-24 --stat pts --min-value 25
```

| Option | Effect |
| --- | --- |
| `--season YYYY-YY` | Match one season. |
| `--from-season YYYY-YY`, `--to-season YYYY-YY` | Apply inclusive season bounds. |
| `--from-date YYYY-MM-DD`, `--to-date YYYY-MM-DD` | Apply inclusive game-date bounds. |
| `--player NAME`, `--player-id ID` | Match one player. Use their ID if more than one player has the same exact name. |
| `--team ABBR`, `--opponent ABBR`, `--venue home\|away` | Match the team played for, opponent, or venue on each appearance. |
| `--stat COLUMN` | Select an integer box-score column such as `pts`, `reb`, `ast`, `fg3m`, or `plus_minus`. Defaults to `pts`. |
| `--aggregation total\|per-game` | Rank by the stat total or the per-game average. Defaults to `per-game`. |
| `--min-games N` | Require at least `N` matching games. Defaults to one. |
| `--min-value N`, `--limit N` | Set an inclusive minimum for the ranking metric or keep only the top `N` rows. |

Filters combine before aggregation. NBAdb groups appearances by player ID, counts zero-point games, and computes each average using games that match the filters. It applies thresholds and sorts the values before rounding the displayed average. Equal values are ordered by player ID. The result table reports games, total, and average. Each selected season's input coverage is reported separately from the result table.

Run `python tests/test_player_rankings.py` after building to check the ranking behavior with synthetic data.

## Game logs, threshold counts, and comparisons

These commands share the season, date, team, opponent, and venue filters used by rankings. Use `./NBADatabase.exe` in PowerShell.

### List a player's games

Choose a player by exact name or ID. `--last N` keeps the newest matching games after the filters are applied. Logs show newest games first. Repeat `--stat` to choose columns. The defaults are points, rebounds, and assists.

```sh
./NBADatabase --game-log tests/fixtures/player-game-logs.csv --player-id 9001 --season 2023-24 --venue home --last 2
```

### Count games at a threshold

`--at-least N` counts matching appearances where the selected game-level stat meets or exceeds `N`. The table shows both the total matching games and the number that qualified. You can use `--player` or `--player-id` for one player, `--limit` to keep the top results, and `--min-games` to set a minimum number of matching appearances. Players with appearances can have a qualifying count of zero.

```sh
./NBADatabase --count-games tests/fixtures/player-game-logs.csv --season 2023-24 --stat pts --at-least 25 --limit 3
```

### Compare players side by side

Select at least two distinct players by name or ID. Each column uses that player's own matching appearances. A player with zero matching games stays in the table with `N/A` for per-game averages. Repeat `--stat` to choose the stats. The defaults are points, rebounds, and assists.

```sh
./NBADatabase --compare-players tests/fixtures/player-game-logs.csv --player-id 9001 --player-id 9002 --season 2023-24 --stat pts --stat ast
```

Run `python tests/test_player_queries.py` after building to verify the filters and output with synthetic data.

## Ask in plain English

The Python command sends a question and the imported season windows to Gemini Helium, a model available on the Gemini API free tier. It validates the returned query and prints how the question was interpreted. The C++ executable reads the game logs and calculates the result locally. [Gemini Helium](https://aistudio.google.com/docs/models/gemini-helium) · [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)

Build NBAdb first. In PowerShell, set `GEMINI_API_KEY` for the current terminal using a masked prompt. Use a key from your free-tier AI Studio project. Keep the key out of source files and Git.

```powershell
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Gemini API key' -AsSecureString)).Password
python -B scripts/ask_nbadb.py --data data/local/2023-24.csv 'Which players averaged at least 25 points per game in 2023-24?'
```

Repeat `--data` to search several season files. Supported questions include player rankings, game logs, threshold counts, and comparisons. Short names such as `Jokic` can resolve to a unique player in the local data. If several players share a name, the command asks for clarification. It also identifies requests outside the supplied seasons or supported box-score stats.

### Run the same engine without Gemini

Use the direct C++ commands above or save a structured query in a local JSON file. This example runs against the bundled fixture.

```json
{
  "intent": "ranking",
  "stats": ["pts"],
  "filters": {"season": "2023-24"},
  "min_games": 3,
  "min_value": 20
}
```

```sh
python -B scripts/ask_nbadb.py --data tests/fixtures/player-game-logs.csv --query-json ranking.json
```

After building, run `python -B -m unittest discover -s tests -v`. The suite uses simulated Gemini responses and the real C++ executable. For live verification, run the following command with the local 2023–24 season file. It prompts for a key if one is absent and compares five Gemini translations with direct C++ queries.

```sh
python -B tests/check_gemini_live.py --data data/local/2023-24.csv
```
