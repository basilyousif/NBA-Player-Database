"""Validate a search plan and map it to NBAdb's structured CLI."""

from dataclasses import dataclass, field
from datetime import date
import csv
import math
from pathlib import Path
import re
import unicodedata


STATS = (
    'pts', 'reb', 'ast', 'fgm', 'fga', 'fg3m', 'fg3a', 'ftm', 'fta', 'oreb', 'dreb',
    'stl', 'blk', 'tov', 'pf', 'plus_minus',
)
COMMANDS = {
    'ranking': '--rank-players',
    'game_log': '--game-log',
    'threshold_count': '--count-games',
    'comparison': '--compare-players',
    'player_summary': '--player-summary',
}
FILTER_OPTIONS = {
    'season': '--season', 'from_season': '--from-season', 'to_season': '--to-season',
    'from_date': '--from-date', 'to_date': '--to-date',
    'team': '--team', 'opponent': '--opponent', 'venue': '--venue',
}
MODE_OPTIONS = {
    'ranking': {'aggregation': '--aggregation', 'min_value': '--min-value',
                'min_games': '--min-games', 'limit': '--limit'},
    'game_log': {'last': '--last'},
    'threshold_count': {'at_least': '--at-least', 'min_games': '--min-games', 'limit': '--limit'},
    'comparison': {},
    'player_summary': {},
}
LOCAL_STATS = {'points': 'pts', 'rebounds': 'reb', 'assists': 'ast', 'ppg': 'pts', 'rpg': 'reb', 'apg': 'ast',
               'steals': 'stl', 'blocks': 'blk', 'spg': 'stl', 'bpg': 'blk', 'threes': 'fg3m'}
COUNT_STAT = r'points|rebounds|assists|steals|blocks|threes'
RATE_STAT = rf'ppg|rpg|apg|spg|bpg|(?:{COUNT_STAT}) per game'
LOCAL_SEASON = r' in (?:the )?(?P<year>[0-9]{4})\s*[-–—/]\s*(?P<end>[0-9]{4}|[0-9]{2})(?: regular season| season)?'
MINIMUM_GAMES = r'(?:,? (?:minimum|at least|with at least) (?P<min_games>[0-9]+) games)?'
LOCAL_NUMBER_WORDS = {word: value for value, word in enumerate(
    'one two three four five six seven eight nine ten'.split(), start=1)}
LOCAL_NUMBER = r'[0-9]+|' + '|'.join(LOCAL_NUMBER_WORDS)
LOCAL_COUNT = re.compile(
    rf'how many (?:(?P<venue>home|away|road) )?games did (?P<player>.+?) (?:score|have|record|get) '
    rf'at least (?P<minimum>[0-9]+) (?P<stat>{COUNT_STAT})' + LOCAL_SEASON, re.IGNORECASE,
)
LOCAL_POINT_GAMES = re.compile(
    r'how many (?P<minimum>[0-9]+)-point (?:(?P<venue>home|away|road) )?games did '
    r'(?P<player>.+?) (?:have|record)' + LOCAL_SEASON, re.IGNORECASE,
)
LOCAL_RANKING = re.compile(
    r'(?:who|which players) averaged at least (?P<minimum>[0-9]+(?:\.[0-9]+)?) '
    rf'(?P<stat>{RATE_STAT})' + LOCAL_SEASON + MINIMUM_GAMES, re.IGNORECASE,
)
LOCAL_LEADERS = re.compile(
    rf'(?:nba )?(?P<stat>{RATE_STAT}) leaders' + LOCAL_SEASON + MINIMUM_GAMES, re.IGNORECASE,
)
LOCAL_LOG = re.compile(
    rf'(?:show )?(?P<player>.+?)(?:[’\']s)? last (?P<last>{LOCAL_NUMBER}) '
    r'(?:(?P<venue>home|away|road) )?games(?: (?:against|vs\.?|versus) (?:the )?(?P<opponent>.+?))?'
    + f'(?:{LOCAL_SEASON})?', re.IGNORECASE,
)
LOCAL_COMPARE = re.compile(
    rf'compare (?P<first>.+?) (?:and|vs\.?|versus) (?P<second>.+?)(?: averages| on '
    rf'(?P<stats>(?:{COUNT_STAT})(?:(?:, |,? and )(?:{COUNT_STAT}))*))?' + LOCAL_SEASON, re.IGNORECASE,
)
PLAYER_ALIASES = {'steph': 'stephen curry', 'steph curry': 'stephen curry',
                  'sga': 'shai gilgeous alexander', 'gianni': 'giannis antetokounmpo'}
SUMMARY_STATS = ('pts', 'reb', 'ast')
NBA_TEAM_NAMES = (
    ('ATL', 'Atlanta', 'Hawks'), ('BOS', 'Boston', 'Celtics'), ('BKN', 'Brooklyn', 'Nets'),
    ('CHA', 'Charlotte', 'Hornets'), ('CHI', 'Chicago', 'Bulls'), ('CLE', 'Cleveland', 'Cavaliers'),
    ('DAL', 'Dallas', 'Mavericks'), ('DEN', 'Denver', 'Nuggets'), ('DET', 'Detroit', 'Pistons'),
    ('GSW', 'Golden State', 'Warriors'), ('HOU', 'Houston', 'Rockets'), ('IND', 'Indiana', 'Pacers'),
    ('LAC', 'Los Angeles', 'Clippers'), ('LAL', 'Los Angeles', 'Lakers'), ('MEM', 'Memphis', 'Grizzlies'),
    ('MIA', 'Miami', 'Heat'), ('MIL', 'Milwaukee', 'Bucks'), ('MIN', 'Minnesota', 'Timberwolves'),
    ('NOP', 'New Orleans', 'Pelicans'), ('NYK', 'New York', 'Knicks'), ('OKC', 'Oklahoma City', 'Thunder'),
    ('ORL', 'Orlando', 'Magic'), ('PHI', 'Philadelphia', '76ers'), ('PHX', 'Phoenix', 'Suns'),
    ('POR', 'Portland', 'Trail Blazers'), ('SAC', 'Sacramento', 'Kings'), ('SAS', 'San Antonio', 'Spurs'),
    ('TOR', 'Toronto', 'Raptors'), ('UTA', 'Utah', 'Jazz'), ('WAS', 'Washington', 'Wizards'),
)
NBA_TEAM_CODES = {alias.casefold(): code for code, city, nickname in NBA_TEAM_NAMES
                  for alias in (nickname, f'{city} {nickname}')}
QUERY_PROPERTIES = {
    'players': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Requested names in order, or [] for all players.'},
    'stats': {'type': 'array', 'items': {'type': 'string', 'enum': list(STATS)},
              'description': 'Requested box-score stats in order, or [] to use the defaults.'},
    'filters': {
        'type': 'object', 'additionalProperties': False, 'required': list(FILTER_OPTIONS),
        'properties': {
            **{key: {'type': ['string', 'null']} for key in FILTER_OPTIONS},
            'season': {'type': ['string', 'null'], 'description': 'Exact requested season in YYYY-YY format.'},
            'venue': {'type': ['string', 'null'], 'description': 'home or away when requested.'},
        },
    },
}
OPTION_PROPERTIES = {
    'aggregation': {'type': ['string', 'null'], 'description': 'per-game for averages or total for totals.'},
    'min_value': {'type': ['number', 'null'], 'description': 'Inclusive minimum for the ranked statistic.'},
    'min_games': {'type': ['integer', 'null'], 'description': 'Minimum appearances requested, or null for any player.'},
    'limit': {'type': ['integer', 'null'], 'description': 'Maximum result rows, or null to return all.'},
    'last': {'type': ['integer', 'null'], 'description': 'Number of newest matching games requested.'},
    'at_least': {'type': 'integer', 'description': 'Minimum value of the individual game statistic.'},
}


def intent_schema(intent):
    properties = {'intent': {'type': 'string', 'enum': [intent]}}
    if intent in MODE_OPTIONS:
        properties.update(QUERY_PROPERTIES)
        properties.update({name: OPTION_PROPERTIES[name] for name in MODE_OPTIONS[intent]})
    return {
        'type': 'object', 'additionalProperties': False, 'properties': properties,
        'required': list(properties),
    }


INTENT_SCHEMAS = {intent: intent_schema(intent) for intent in (*COMMANDS, 'clarify', 'unsupported')}
SCHEMA = {'anyOf': list(INTENT_SCHEMAS.values())}


class QueryError(ValueError):
    """A question, translation, or local data selection cannot be used."""


class Clarification(QueryError):
    """A player or query scope needs clarification."""


class AmbiguousPlayer(Clarification):
    def __init__(self, name, matches, position):
        self.matches = matches
        self.position = position
        candidates = ', '.join(sorted(matches.values())[:6])
        super().__init__(f'Which player did you mean by {name!r}? Matches include {candidates}.')


class UnsupportedQuery(QueryError):
    """The requested stats or time period are outside the supported data."""


def name_key(value):
    letters = unicodedata.normalize('NFKD', value.casefold())
    return ' '.join(re.findall(r'[^\W_]+', ''.join(c for c in letters if not unicodedata.combining(c))))


def season_year(season):
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}', season):
        raise QueryError('Expected a season in YYYY-YY format.')
    year = int(season[:4])
    if year == 0 or int(season[5:]) != (year + 1) % 100:
        raise QueryError('Expected a season spanning consecutive years.')
    return year


def calendar_date(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    except ValueError:
        pass
    raise QueryError('Expected a valid game date in YYYY-MM-DD format.')


@dataclass
class Catalog:
    names: dict[str, dict[int, str]]
    seasons: dict[str, tuple[str, str]]
    scoring: dict[int, dict[str, int]] = field(default_factory=dict)
    file_seasons: dict[Path, set[str]] = field(default_factory=dict)

    @classmethod
    def read(cls, paths, *, collect_scoring=False):
        names = {}
        seasons = {}
        scoring = {}
        file_seasons = {}
        cached_names = {}
        required = {'player_id', 'player_name', 'season', 'game_date'}
        if collect_scoring:
            required.add('pts')
        for path in paths:
            recorded_seasons = file_seasons.setdefault(path, set())
            try:
                with path.open(encoding='utf-8-sig', newline='') as source:
                    rows = csv.DictReader(source, strict=True)
                    if not required.issubset(rows.fieldnames or []):
                        raise QueryError(f'{path.name}: expected a normalized game-log CSV.')
                    for row in rows:
                        player_id = int(row['player_id'])
                        name = row['player_name']
                        season = row['season']
                        day = row['game_date']
                        if player_id <= 0 or not name or not season or not day:
                            raise ValueError('Missing player, season, or game date')
                        recorded_seasons.add(season)
                        if name not in cached_names:
                            cached_names[name] = name_key(name)
                        names.setdefault(cached_names[name], {})[player_id] = name
                        if collect_scoring:
                            totals = scoring.setdefault(player_id, {})
                            totals[season] = totals.get(season, 0) + int(row['pts'])
                        first, last = seasons.get(season, (day, day))
                        seasons[season] = (min(first, day), max(last, day))
            except QueryError:
                raise
            except (OSError, UnicodeError, csv.Error, ValueError, TypeError) as error:
                raise QueryError(f'Could not read game-log metadata in {path.name}. Run --import-game-logs to check it.') from error
        if not seasons:
            raise QueryError('No player-game rows were imported.')
        for season, (first, last) in seasons.items():
            season_year(season)
            calendar_date(first)
            calendar_date(last)
        return cls(names, seasons, scoring, file_seasons)

    def files_for_seasons(self, paths, filters):
        exact = filters.get('season')
        first = exact or filters.get('from_season')
        last = exact or filters.get('to_season')
        if not (first or last) or any(path not in self.file_seasons for path in paths):
            return paths
        start = first or min(self.seasons)
        end = last or max(self.seasons)
        return [path for path in paths
                if any(start <= season <= end for season in self.file_seasons[path])] or paths

    def matching_players(self, name):
        key = name_key(name)
        matches = self.names.get(key, {})
        if matches:
            return matches
        key = name_key(re.sub(r"[’']s$", '', name.strip(), flags=re.IGNORECASE))
        matches = self.names.get(PLAYER_ALIASES.get(key, key), {})
        if not matches and key and ' ' not in key:
            matches = {player_id: label for full, entries in self.names.items() if key in full.split()
                       for player_id, label in entries.items()}
        return matches

    def resolve_player(self, name, *, position=0, choice=None):
        matches = self.matching_players(name)
        if not matches:
            raise UnsupportedQuery(f'No imported player matches {name!r}. Try the name shown in the game logs.')
        if choice is not None:
            if choice not in matches:
                raise QueryError('Choose one of the listed player matches.')
            return choice, matches[choice]
        if len(matches) != 1:
            raise AmbiguousPlayer(name, matches, position)
        return next(iter(matches.items()))

    def ranked_matches(self, matches, filters):
        exact = filters.get('season', '').strip()
        start = exact or filters.get('from_season', '').strip() or min(self.seasons)
        end = exact or filters.get('to_season', '').strip() or max(self.seasons)

        def rank(match):
            player_id, name = match
            totals = self.scoring.get(player_id, {})
            selected = sum(points for season, points in totals.items() if start <= season <= end)
            return -selected, -sum(totals.values()), name_key(name), player_id

        return sorted(matches.items(), key=rank)

    def validate_coverage(self, filters):
        exact = filters.get('season')
        first = filters.get('from_season')
        last = filters.get('to_season')
        if exact and (first or last):
            raise QueryError('Use one season or a season range.')
        available = {season_year(season) for season in self.seasons}
        for bound in (exact, first, last):
            if bound and season_year(bound) not in available:
                raise UnsupportedQuery(f'No game logs were supplied for {bound}.')
        start = season_year(exact or first) if exact or first else min(available)
        end = season_year(exact or last) if exact or last else max(available)
        if start > end:
            raise QueryError('The first season must be on or before the last season.')
        missing = next((year for year in range(start, end + 1) if year not in available), None)
        if (exact or first or last) and missing is not None:
            raise UnsupportedQuery(f'No game logs were supplied for {missing}-{(missing + 1) % 100:02}.')

        loaded = [bounds for season, bounds in self.seasons.items() if start <= season_year(season) <= end]
        earliest = min(bounds[0] for bounds in loaded)
        latest = max(bounds[1] for bounds in loaded)
        from_date = filters.get('from_date', earliest)
        to_date = filters.get('to_date', latest)
        calendar_date(from_date)
        calendar_date(to_date)
        if from_date > latest or to_date < earliest:
            raise UnsupportedQuery(f'The requested dates are outside the imported range ({earliest} to {latest}).')
        if from_date > to_date:
            raise QueryError('The first game date must be on or before the last date.')


def local_search_plan(question, catalog):
    question = ' '.join(question.split()).rstrip('?.').rstrip()
    for expression, intent in ((LOCAL_COUNT, 'threshold_count'), (LOCAL_POINT_GAMES, 'threshold_count'),
                               (LOCAL_RANKING, 'ranking'), (LOCAL_LEADERS, 'ranking'),
                               (LOCAL_LOG, 'game_log'), (LOCAL_COMPARE, 'comparison')):
        match = expression.fullmatch(question)
        if match:
            break
    else:
        return None

    parts = match.groupdict()
    filters = {}
    if parts['year']:
        year, end = parts['year'], parts['end']
        next_year = int(year) + 1
        if int(end) != (next_year if len(end) == 4 else next_year % 100):
            return None
        filters['season'] = f'{year}-{next_year % 100:02d}'
    if venue := parts.get('venue'):
        filters['venue'] = 'away' if venue.casefold() == 'road' else venue.casefold()
    if opponent := parts.get('opponent'):
        key = name_key(opponent)
        code = NBA_TEAM_CODES.get(key, key.upper() if re.fullmatch(r'[a-z]{3}', key) else None)
        if code is None:
            return None
        filters['opponent'] = code

    players = ([parts['first'], parts['second']] if intent == 'comparison' else
               [parts['player']] if 'player' in parts else [])
    if any(not catalog.matching_players(player) for player in players):
        return None
    plan = {'intent': intent, 'filters': filters, 'players': players}
    if intent == 'game_log':
        last = parts['last'].casefold()
        plan['last'] = int(last) if last.isdecimal() else LOCAL_NUMBER_WORDS[last]
    elif intent == 'comparison':
        if stats := parts['stats']:
            plan['stats'] = [LOCAL_STATS[stat] for stat in re.split(r',? and |, ', stats.casefold())]
    else:
        plan['stats'] = [LOCAL_STATS[parts.get('stat', 'points').casefold().split()[0]]]
        if intent == 'threshold_count':
            plan['at_least'] = int(parts['minimum'])
        else:
            plan['aggregation'] = 'per-game'
            if minimum := parts.get('minimum'):
                plan['min_value'] = float(minimum)
            if min_games := parts.get('min_games'):
                plan['min_games'] = int(min_games)
    return plan


def checked_text(value, label):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise QueryError(f'Expected printable text for {label}.')
    return value.strip()


def checked_fields(value, allowed, label):
    if not isinstance(value, dict) or value.keys() - allowed:
        raise QueryError(f'Invalid fields in {label}.')
    return value


def validated_plan(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get('intent'), str):
        raise QueryError('Expected a query object with an intent.')
    intent = raw['intent']
    if intent in {'clarify', 'unsupported'}:
        checked_fields(raw, {'intent'}, 'the translation')
        if intent == 'clarify':
            raise Clarification('Which player, stat, and time period did you mean? Try a more specific question.')
        raise UnsupportedQuery('That question is outside the supported historical player box-score queries.')
    if intent not in COMMANDS:
        raise QueryError('Unknown query intent.')
    checked_fields(raw, {'intent', 'players', 'stats', 'filters'} | MODE_OPTIONS[intent].keys(), 'the query')

    players = raw.get('players', [])
    stats = raw.get('stats', [])
    if not isinstance(players, list) or not isinstance(stats, list):
        raise QueryError('Players and stats must be arrays.')
    players = [checked_text(name, 'a player name') for name in players]
    if ((intent == 'comparison' and len(players) < 2)
            or (intent in {'game_log', 'player_summary'} and len(players) != 1)
            or (intent in {'ranking', 'threshold_count'} and len(players) > 1)):
        raise QueryError(f'Wrong number of players for {intent}.')
    if any(not isinstance(stat, str) or stat not in STATS for stat in stats):
        raise QueryError('Invalid box-score stat in the translation.')
    if len(stats) != len(set(stats)) or (intent in {'ranking', 'threshold_count'} and len(stats) > 1):
        raise QueryError('Wrong number of distinct stats for this query.')

    supplied_filters = checked_fields(raw.get('filters', {}), FILTER_OPTIONS.keys(), 'the filters')
    filters = {key: checked_text(value, key) for key, value in supplied_filters.items()}
    for key in ('team', 'opponent'):
        if key in filters and not re.fullmatch(r'[A-Z]{3}', filters[key]):
            raise QueryError(f'Expected an uppercase team abbreviation for {key}.')
    if 'venue' in filters and filters['venue'] not in {'home', 'away'}:
        raise QueryError('Venue must be home or away.')

    options = {key: raw[key] for key in MODE_OPTIONS[intent] if key in raw}
    for key, value in options.items():
        if key in {'min_games', 'last', 'limit'} and (type(value) is not int or not 1 <= value <= 2**31 - 1):
            raise QueryError(f'{key} must be a positive integer.')
        if key == 'at_least' and (type(value) is not int or not -(2**31) <= value <= 2**31 - 1):
            raise QueryError('at_least must be a 32-bit integer.')
        if key == 'min_value' and (type(value) not in {int, float} or not -(2**63) <= value < 2**63
                                   or not math.isfinite(value)):
            raise QueryError('min_value must be a finite number in the supported stat range.')
        if key == 'aggregation' and value not in ('total', 'per-game'):
            raise QueryError('Aggregation must be total or per-game.')
    if intent == 'threshold_count' and 'at_least' not in options:
        raise QueryError('A threshold-count query requires at_least.')
    return intent, players, stats, filters, options


def engine_command(raw, catalog, engine: Path, paths, *, player_choices=None, restrict_season_files=False):
    intent, players, stats, filters, options = validated_plan(raw)
    catalog.validate_coverage(filters)
    choices = player_choices or {}
    resolved = [catalog.resolve_player(name, position=index, choice=choices.get(index))
                for index, name in enumerate(players)]
    ids = [player_id for player_id, _ in resolved]
    if len(ids) != len(set(ids)):
        raise Clarification('Select distinct players for the comparison.')

    # Comparisons and summaries use the full catalog for player labels when no games match.
    if restrict_season_files and intent not in {'comparison', 'player_summary'}:
        paths = catalog.files_for_seasons(paths, filters)
    command = [str(engine.resolve()), COMMANDS[intent], *(str(path.resolve()) for path in paths)]
    for player_id in ids:
        command.extend(('--player-id', str(player_id)))
    for stat in stats:
        command.extend(('--stat', stat))
    for key, value in filters.items():
        command.extend((FILTER_OPTIONS[key], value))
    for key, value in options.items():
        command.extend((MODE_OPTIONS[intent][key], str(value)))

    interpretation = {'intent': intent, 'filters': filters, **options}
    interpretation['stats'] = stats or (list(SUMMARY_STATS)
                                        if intent in {'game_log', 'comparison', 'player_summary'} else ['pts'])
    if resolved:
        interpretation['players'] = [{'id': player_id, 'name': name} for player_id, name in resolved]
    if intent == 'ranking':
        interpretation.setdefault('aggregation', 'per-game')
    if intent in {'ranking', 'threshold_count'}:
        interpretation.setdefault('min_games', 1)
    return command, interpretation
