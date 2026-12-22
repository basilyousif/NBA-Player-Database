"""Serve the NBAdb search API around the existing C++ executable."""

import argparse
from collections import deque
from contextlib import contextmanager
import csv
from dataclasses import dataclass
import os
from pathlib import Path
import re
from secrets import token_urlsafe
import subprocess
from threading import Lock
from time import monotonic, perf_counter

from flask import Flask, g, jsonify, request, send_from_directory
from waitress import serve

from ask_nbadb import DIRECT_QUERY_HINT, ENGINE, ROOT, GeminiQuotaError, GeminiServiceError, translate
from nbadb_query import (
    AmbiguousPlayer, Catalog, Clarification, QueryError, UnsupportedQuery, engine_command, local_search_plan,
)


FIXTURE = ROOT / 'tests' / 'fixtures' / 'player-game-logs.csv'
WEB_ROOT = ROOT / 'web'
MAX_ROWS = 100
TRANSLATIONS_PER_MINUTE = 6
TRANSLATION_TIMEOUT = 14
CHOICE_TTL = 300
MAX_PENDING_CHOICES = 128
SEASON_FILE = re.compile(r'20[0-9]{2}-[0-9]{2}\.csv')

FIXTURE_EXAMPLES = (
    ('rank', 'Scoring leaders', 'Who averaged at least 20 PPG in 2023-24?',
     {'intent': 'ranking', 'stats': ['pts'], 'min_value': 20}),
    ('logs', 'Game log', 'Show Ada Sample’s last two home games in 2023-24.',
     {'intent': 'game_log', 'players': ['Ada Sample'], 'last': 2, 'filters': {'venue': 'home'}}),
    ('count', 'Threshold count', 'How many 25-point games did Ada Sample have in 2023-24?',
     {'intent': 'threshold_count', 'players': ['Ada Sample'], 'stats': ['pts'], 'at_least': 25}),
    ('compare', 'Player comparison', 'Compare Ada Sample and Quinn on points and assists in 2023-24.',
     {'intent': 'comparison', 'players': ['Ada Sample', 'Quinn'], 'stats': ['pts', 'ast']}),
)

HISTORICAL_EXAMPLES = (
    ('rank', 'Scoring leaders', 'Who averaged at least 25 PPG in 2023-24?',
     {'intent': 'ranking', 'stats': ['pts'], 'min_value': 25}),
    ('logs', 'Game log', 'Show Jokić’s last two games against the Lakers in 2023-24.',
     {'intent': 'game_log', 'players': ['Nikola Jokic'], 'last': 2, 'filters': {'opponent': 'LAL'}}),
    ('count', '40-point games', 'How many 40-point games did Luka Dončić have in 2023-24?',
     {'intent': 'threshold_count', 'players': ['Luka Doncic'], 'stats': ['pts'], 'at_least': 40}),
    ('compare', 'Player comparison', 'Compare Embiid and Jokić on points and assists in 2023-24.',
     {'intent': 'comparison', 'players': ['Joel Embiid', 'Nikola Jokic'], 'stats': ['pts', 'ast']}),
)


@dataclass(frozen=True)
class PendingChoice:
    question: str
    plan: dict
    source: str
    choices: dict[int, int]
    position: int
    candidates: frozenset[int]
    expires_at: float


def load_paths(data_dir):
    if not data_dir:
        return [FIXTURE]
    paths = sorted(path for path in Path(data_dir).glob('*.csv') if path.is_file() and SEASON_FILE.fullmatch(path.name))
    if not paths:
        raise QueryError('NBADB_DATA_DIR must contain season CSVs named YYYY-YY.csv.')
    return paths


def run_engine(command):
    env = {key: value for key, value in os.environ.items() if key.upper() != 'GEMINI_API_KEY'}
    return subprocess.run(command, env=env, cwd=ROOT, capture_output=True,
                          encoding='utf-8', check=True, timeout=15).stdout


@contextmanager
def time_search_step(step):
    start = perf_counter()
    try:
        yield
    finally:
        g.setdefault('search_timings', {})[step] = (perf_counter() - start) * 1000


def read_coverage(paths):
    output = run_engine([str(ENGINE), '--import-game-logs', *(str(path.resolve()) for path in paths)])
    return [{'season': row['Season'], 'games': int(row['Games']), 'rows': int(row['Player-game rows'])}
            for row in csv.DictReader(output.splitlines()[1:], delimiter='\t')]


def create_app():
    app = Flask(__name__, static_folder=str(WEB_ROOT), static_url_path='/assets')
    app.config['MAX_CONTENT_LENGTH'] = 2048
    if not ENGINE.is_file():
        raise QueryError('Build NBAdb before starting the web demo.')

    data_dir = os.environ.get('NBADB_DATA_DIR')
    paths = load_paths(data_dir)
    catalog = Catalog.read(paths, collect_scoring=True)
    coverage = read_coverage(paths)
    api_key = os.environ.get('GEMINI_API_KEY', '').strip()
    translation_lock = Lock()
    recent_translations = deque()
    choice_lock = Lock()
    pending_choices = {}
    examples = {}
    if '2023-24' in catalog.seasons:
        for example_id, label, question, plan in (HISTORICAL_EXAMPLES if data_dir else FIXTURE_EXAMPLES):
            plan = {**plan, 'filters': {**plan.get('filters', {}), 'season': '2023-24'}}
            try:
                engine_command(plan, catalog, ENGINE, paths)
            except (Clarification, UnsupportedQuery):
                continue
            examples[example_id] = (label, question, plan)

    @app.get('/')
    def index():
        return send_from_directory(WEB_ROOT, 'index.html')

    @app.after_request
    def set_response_headers(response):
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers['X-Content-Type-Options'] = 'nosniff'
        if request.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        timings = g.get('search_timings')
        if timings:
            response.headers['Server-Timing'] = ', '.join(f'{step};dur={ms:.1f}' for step, ms in timings.items())
        return response

    @app.get('/api/health')
    def health():
        return jsonify(status='ok')

    @app.get('/api/demo')
    def demo():
        return jsonify(dataset='historical' if data_dir else 'fixture', seasons=coverage, can_ask=bool(api_key),
                       examples=[{'id': key, 'label': label, 'question': question}
                                 for key, (label, question, _) in examples.items()])

    def execute_search(question, plan, source, choices):
        try:
            command, interpretation = engine_command(plan, catalog, ENGINE, paths, player_choices=choices,
                                                     restrict_season_files=True)
            with time_search_step('engine'):
                header, *rows = csv.reader(run_engine(command).splitlines(), delimiter='\t')
        except AmbiguousPlayer as error:
            matches = catalog.ranked_matches(error.matches, plan.get('filters', {}))
            token = token_urlsafe(24)
            with choice_lock:
                now = monotonic()
                while pending_choices:
                    oldest = next(iter(pending_choices))
                    if len(pending_choices) < MAX_PENDING_CHOICES and pending_choices[oldest].expires_at > now:
                        break
                    pending_choices.pop(oldest)
                pending_choices[token] = PendingChoice(question, plan, source, choices, error.position,
                                                       frozenset(error.matches), now + CHOICE_TTL)
            return jsonify(question=question, clarification={
                'token': token,
                'players': [{'id': player_id, 'name': name} for player_id, name in matches],
            })
        except QueryError as error:
            return jsonify(error=str(error)), 422
        except (OSError, subprocess.SubprocessError, ValueError, UnicodeError):
            app.logger.warning('NBAdb could not return a result table.')
            return jsonify(error='The stats engine could not finish this search. Try again.'), 503

        return jsonify(question=question, source=source, interpretation=interpretation,
                       columns=header, rows=rows[:MAX_ROWS], total_rows=len(rows))

    @app.post('/api/choose-player')
    def choose_player():
        payload = request.get_json(silent=True)
        if (not isinstance(payload, dict) or payload.keys() != {'token', 'player_id'}
                or not isinstance(payload['token'], str) or type(payload['player_id']) is not int):
            return jsonify(error='Choose one of the listed players.'), 400
        token = payload['token']
        player_id = payload['player_id']
        with choice_lock:
            choice = pending_choices.get(token)
            if choice is None or choice.expires_at <= monotonic():
                pending_choices.pop(token, None)
                return jsonify(error='These choices expired. Run your search again.'), 410
        if player_id not in choice.candidates:
            return jsonify(error='Choose one of the listed players.'), 422
        return execute_search(choice.question, choice.plan, choice.source, {**choice.choices, choice.position: player_id})

    @app.post('/api/search')
    def search():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or len(payload) != 1:
            return jsonify(error='Send one example ID or one question.'), 400

        if 'example' in payload and isinstance(payload['example'], str):
            example = examples.get(payload['example'])
            if example is None:
                return jsonify(error='This example is unavailable for the loaded data.'), 404
            _, question, plan = example
            source = 'example'
        elif 'question' in payload and isinstance(payload['question'], str):
            question = payload['question'].strip()
            if not 1 <= len(question) <= 400 or not question.isprintable():
                return jsonify(error='Enter a single question of up to 400 characters.'), 400
            example = next((value for value in examples.values() if value[1].casefold() == question.casefold()), None)
            if example:
                _, question, plan = example
                source = 'example'
            elif (plan := local_search_plan(question, catalog)) is not None:
                source = 'local'
            else:
                if not api_key:
                    return jsonify(error='Try a game log, a ranking, a game count, a comparison, or an example.'), 503
                if not translation_lock.acquire(blocking=False):
                    return jsonify(error='Another free-text search is running. Try again shortly.'), 429
                try:
                    now = monotonic()
                    while recent_translations and now - recent_translations[0] >= 60:
                        recent_translations.popleft()
                    if len(recent_translations) >= TRANSLATIONS_PER_MINUTE:
                        return jsonify(error='Free-text search reached its minute limit. Try again shortly.'), 429
                    recent_translations.append(now)
                    with time_search_step('gemini'):
                        plan = translate(question, catalog, api_key, timeout=TRANSLATION_TIMEOUT, retry_delays=(1,))
                except GeminiQuotaError as error:
                    app.logger.warning('%s: %s', 'Gemini quota', str(error).removesuffix(f' {DIRECT_QUERY_HINT}'))
                    return jsonify(error='Gemini reached its usage limit. Game logs, rankings, counts, and comparisons '
                                         'in the example formats still work.'), 429
                except GeminiServiceError as error:
                    app.logger.warning('Gemini service: %s', str(error).removesuffix(f' {DIRECT_QUERY_HINT}'))
                    return jsonify(error='Gemini is temporarily unavailable. Try a search in one of the example formats.'), 503
                except QueryError:
                    app.logger.warning('Gemini returned a query that failed translation checks.')
                    return jsonify(error='Gemini could not translate this question. Try rephrasing or choose an example.'), 422
                finally:
                    translation_lock.release()
                source = 'gemini'
        else:
            return jsonify(error='Send one example ID or one question.'), 400

        return execute_search(question, plan, source, {})

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify(error='This search request is too large.'), 413

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=os.environ.get('PORT', '8080'))
    args = parser.parse_args()
    serve(create_app(), host=args.host, port=args.port, threads=4,
          max_request_body_size=2048, connection_limit=40, channel_timeout=45)


if __name__ == '__main__':
    main()
