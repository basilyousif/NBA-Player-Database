# Example queries

[Build NBAdb](../README.md#quickstart) and run the commands from the repository root. In PowerShell, use `./NBADatabase.exe` in place of `./NBADatabase`. The direct commands below use the local C++ engine and can run without a Gemini key.

## Bundled fixture

The fixture uses fictional players and teams. Its 2023–24 coverage is three games.

### Show Ada Sample's last two home games

```sh
./NBADatabase --game-log tests/fixtures/player-game-logs.csv --player-id 9001 --season 2023-24 --venue home --last 2
```

Expect games on 2024-02-29 and 2023-11-01, with 33 and 27 points respectively.

### Count Ada Sample's games with at least 25 points

```sh
./NBADatabase --count-games tests/fixtures/player-game-logs.csv --player-id 9001 --season 2023-24 --stat pts --at-least 25
```

Expect two qualifying games out of three.

### Compare Ada Sample and Quinn Example on points and assists

```sh
./NBADatabase --compare-players tests/fixtures/player-game-logs.csv --player-id 9001 --player-id 9002 --season 2023-24 --stat pts --stat ast
```

Expect Ada to average 20.0 points and 5.7 assists across three games and Quinn to record 18 points and 5 assists in one game.

## Historical regular seasons

[Prepare the historical files](../README.md#prepare-historical-files) before running these examples. Use the 2023–24 CSV for each query. The last example also uses the 2022–23 CSV.

### 2023-24 scoring leaders

Which players averaged at least 25 points per game in 2023–24?

```sh
./NBADatabase --rank-players data/local/2023-24.csv --season 2023-24 --stat pts --min-value 25
```

Expect 18 qualifying players. Joel Embiid leads with 1,353 points in 39 games, or 34.7 per game. Add `--min-games 40` to exclude players with fewer than 40 appearances. With that filter, Luka Doncic leads with 33.9 per game.

### Nikola Jokic's last two games against the Lakers

```sh
./NBADatabase --game-log data/local/2023-24.csv --player-id 203999 --season 2023-24 --opponent LAL --last 2
```

Expect a 35-point, 10-rebound, 7-assist game on 2024-03-02 and a 24-point, 13-rebound, 9-assist game on 2024-02-08.

### Luka Doncic's 40-point games

```sh
./NBADatabase --count-games data/local/2023-24.csv --player-id 1629029 --season 2023-24 --stat pts --at-least 40
```

Expect 13 qualifying games out of 70.

### Joel Embiid and Nikola Jokic side by side

```sh
./NBADatabase --compare-players data/local/2023-24.csv --player-id 203954 --player-id 203999 --season 2023-24 --stat pts --stat ast
```

Expect Embiid to average 34.7 points and 5.6 assists in 39 games and Jokic to average 26.4 points and 9.0 assists in 79 games.

### Joel Embiid's points across two seasons

```sh
./NBADatabase --rank-players data/local/2022-23.csv data/local/2023-24.csv --from-season 2022-23 --to-season 2023-24 --player-id 203954 --stat pts --aggregation total
```

Expect 3,536 points in 105 games, with a coverage report for each season.

## Ask the same questions in plain English

Once your [Gemini key is set for your terminal](../README.md#ask-in-plain-english), pass a question as a quoted argument. Repeat `--data` if the question spans multiple local season files.

```sh
python -B scripts/ask_nbadb.py --data data/local/2023-24.csv 'Which players averaged at least 25 points per game in 2023-24?'
python -B scripts/ask_nbadb.py --data data/local/2023-24.csv 'How many games did Luka Doncic score at least 40 points in 2023-24?'
```

Check the printed interpretation for the intended player, season, and filters. To run the adapter locally without a key, use the [bundled JSON query](../README.md#run-the-same-engine-without-gemini).
