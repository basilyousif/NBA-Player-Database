# NBAdb

Search NBA player stats in plain English with a C++17 engine that calculates results from historical box scores.

**[Try the live demo](https://nbadb-basil.onrender.com/)** · [Run it locally](#quickstart) · [CLI examples](docs/example-queries.md)

## Live demo

Search six NBA regular seasons from **2020–21 through 2025–26**. Pick a built-in example or type a question like these.

- **Rank players** — PPG leaders in 2020–21, minimum 40 games.
- **Find games** — Jokić last 2 road games vs Lakers in 2023–24.
- **Count games** — How many games did Luka Dončić score at least 30 points in 2023–24?
- **Compare players** — Compare Joel Embiid and Nikola Jokić on points and assists in 2023–24.

NBAdb handles common typed rankings, game logs, game counts, and player comparisons directly. Gemini translates other typed questions into filters and stats. The Python server validates the query, and the C++ engine scans local game logs to compute the results. The built-in examples use preset queries.

## System architecture

```mermaid
flowchart TD
    Browser["Web demo<br/>Question, example, or player selection"]
    API["Python / Flask API"]
    Route{"Can NBAdb build the query locally?"}
    Gemini["Gemini<br/>Translate the question into a query plan"]
    Plan["Validate the plan<br/>Resolve player names and select season files"]
    Engine["C++ query engine<br/>Filter, aggregate, and rank"]
    Logs[("Historical NBA game logs<br/>Season CSV files")]

    Browser --> API
    API --> Route
    Route -->|"Example or supported local format"| Plan
    Route -->|"Translation needed"| Gemini
    Gemini -->|"Structured query plan"| Plan
    Plan -->|"Validated command arguments"| Engine
    Logs --> Engine
    Engine -->|"Result rows"| API
    API -->|"Results or player choices"| Browser
```

For “How many games did Luka score at least 30 points in 2023–24?”, Flask builds or receives a query plan and resolves the player. If it needs clarification, it keeps the original filters when the visitor selects a player. The C++ engine counts qualifying rows in the selected season.

## Quickstart

Build with a C++17 compiler and GNU Make. From the repository root on Linux or macOS, run `make`, then run the first query against the bundled synthetic game logs.

```sh
make
./NBADatabase --rank-players tests/fixtures/player-game-logs.csv --season 2023-24 --stat pts --min-value 20 --min-games 3
```

On Windows, use MinGW and PowerShell.

```powershell
mingw32-make
.\NBADatabase.exe --rank-players tests/fixtures/player-game-logs.csv --season 2023-24 --stat pts --min-value 20 --min-games 3
```

The query returns Ada Sample with 60 points across three games, or 20.0 points per game. The coverage message shows three games in the fixture for 2023–24. This quickstart works without a data download, Python, or an API key.

See [example queries](docs/example-queries.md) for game logs, threshold counts, comparisons, and a ranking across seasons. To answer **Which players averaged at least 25 points per game in 2023–24?**, [prepare the historical CSV](#prepare-historical-files), then run the [2023–24 scoring example](docs/example-queries.md#2023-24-scoring-leaders).

## Player directory

The original terminal directory uses a 30-bucket hash table to look up player records.

Run `./NBADatabase inputfile.txt` on Linux or macOS, or `.\NBADatabase.exe inputfile.txt` in PowerShell.

To smoke-test the bundled file, choose **2**, enter `LeBron James`, then choose **6**. The lookup should show his record, and the count should report 30 players. Choose **7** to quit.

### Player file format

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

Install PyArrow in your Python 3 environment to convert a local Parquet file. Use `python3` on systems where that is the Python 3 command. For the first historical query, save `game_logs_2023-24.parquet` under `data/local/` and run the following commands. Use `./NBADatabase.exe` in PowerShell.

```sh
python -m pip install pyarrow
python scripts/convert_game_logs.py data/local/game_logs_2023-24.parquet data/local/2023-24.csv
./NBADatabase --import-game-logs data/local/2023-24.csv
```

The import reports 1,230 games and 26,095 player-game rows. Repeat the conversion for any additional season you want to query.

| Regular season | Games in snapshot | Player-game rows |
| --- | ---: | ---: |
| 2020–21 | 1,080 | 23,054 |
| 2021–22 | 1,230 | 25,826 |
| 2022–23 | 1,230 | 25,687 |
| 2023–24 | 1,230 | 26,095 |
| 2024–25 | 1,230 | 26,302 |
| 2025–26 | 1,230 | 26,648 |

The web demo uses [SportsDataverse player game logs](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nba_stats_player_game_logs) for 2020–21 and for the seven regular-season games missing from the original 2024–25 snapshot. SportsDataverse reports minutes as whole numbers. To prepare all six seasons locally, run `python -B scripts/prepare_demo_data.py data/local` with PyArrow installed.

Run the importer checks after building with `python tests/test_game_log_import.py`. The checks use synthetic data and Python's standard library.

## Rank players

Use `--rank-players` with one or more CSV files. Omit `--min-games` to include any player with a matching appearance.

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

These commands share the season, date, team, opponent, and venue filters used by rankings. See [example queries](docs/example-queries.md#bundled-fixture) for runnable commands and expected results.

### List a player's games

Choose a player by exact name or ID. `--last N` keeps the newest matching games after the filters are applied. Logs show newest games first. Repeat `--stat` to choose columns. The defaults are points, rebounds, and assists.

### Count games at a threshold

`--at-least N` counts matching appearances where the selected game-level stat meets or exceeds `N`. The table shows both the total matching games and the number that qualified. You can use `--player` or `--player-id` for one player, `--limit` to keep the top results, and `--min-games` to set a minimum number of matching appearances. Players with appearances can have a qualifying count of zero.

### Compare players side by side

Select at least two distinct players by name or ID. Each column uses that player's own matching appearances. A player with zero matching games stays in the table with `N/A` for per-game averages. Repeat `--stat` to choose the stats. The defaults are points, rebounds, and assists.

Run `python tests/test_player_queries.py` after building to verify the filters and output with synthetic data.

## Ask in plain English

The Python command sends a question and the imported season windows to Gemini 3.1 Flash-Lite, a model available on the Gemini API free tier. It validates the returned query and prints how the question was interpreted. The C++ engine reads the game logs and calculates results, including a player's season totals and per-game averages. [Gemini 3.1 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite) · [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)

Set up your key when you are ready to send a question to Gemini. Build NBAdb and prepare the 2023–24 CSV first. In PowerShell, run the first line below and enter your free-tier AI Studio key at the masked prompt. The key stays in the current terminal's environment. Keep it out of source files and Git.

```powershell
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Gemini API key' -AsSecureString)).Password
python -B scripts/ask_nbadb.py --data data/local/2023-24.csv 'Which players averaged at least 25 points per game in 2023-24?'
```

Repeat `--data` to search several season files. Supported questions include player rankings, game logs, threshold counts, and comparisons. Short names such as `Jokic` can resolve to a unique player in the local data. If several players share a name, the command asks for clarification. It also identifies requests outside the supplied seasons or supported box-score stats.

### Run the same engine without Gemini

With Python 3, replay the bundled [structured query](examples/rank-fixture.json) against the fixture. It returns the same Ada Sample result as the quickstart without calling Gemini.

```sh
python -B scripts/ask_nbadb.py --data tests/fixtures/player-game-logs.csv --query-json examples/rank-fixture.json
```

## Verify the build

After building, run `python -B -m unittest discover -s tests -v`. The suite uses synthetic data, simulated Gemini responses, and the real C++ executable.

For a live check, open an interactive terminal and run the following command with the complete 2023–24 CSV. The check compares five Gemini translations with direct C++ results. If `GEMINI_API_KEY` is unset, the script prompts for a key without echoing the input. On Windows, if pasting into that prompt fails, use the masked PowerShell `Read-Host` command under [Ask in plain English](#ask-in-plain-english) before running the check.

```sh
python -B tests/check_gemini_live.py --data data/local/2023-24.csv
```

A successful run ends with `All five live Gemini checks passed.`

## Run the web demo locally

Build NBAdb, install the web dependencies, and start the server from the repository root.

```sh
python -m pip install -r requirements-web.txt
python -B scripts/nbadb_web.py
```

Open `http://127.0.0.1:8080` to use the search page. `GET /api/demo` lists example IDs and dataset coverage. `POST /api/search` accepts a JSON object such as `{"example":"rank"}` or `{"question":"Who averaged at least 25 PPG in 2023-24?"}`. The result contains the interpreted filters, table columns, and rows from the C++ engine.

The service starts with the synthetic fixture. Set `NBADB_DATA_DIR` to a directory of normalized `YYYY-YY.csv` season files to use historical data. Sample questions work without credentials. To enable free-text translation, set `GEMINI_API_KEY` in the server environment.

If a name matches several players, the demo lists the matches by total points in the requested seasons. Pick a player to complete the original query with its existing filters. A choice expires after five minutes.

Verify the API with `python -B -m unittest discover -s tests/web -v`.

### Deploy the standalone demo

The Docker build compiles C++17, verifies the Parquet downloads by checksum, and prepares six regular seasons. The public demo credits both sources. The original snapshot's permitted portfolio use is described in its [dataset card](https://huggingface.co/datasets/cbratkovics/nba-game-logs#provenance).

```sh
docker build -t nbadb-demo .
docker run --rm -p 127.0.0.1:8080:10000 nbadb-demo
```

On Render, use a Docker web service at the repository root with `/api/health` as the health check. All four sample queries are available immediately. To enable free-text search, add `GEMINI_API_KEY` privately in the service’s Environment settings and redeploy. The server allows six free-text requests per minute in total, with one translation running at a time. The example buttons use the C++ engine directly and stay available independently of Gemini.
