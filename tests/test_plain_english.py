import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import call, patch
from urllib.error import HTTPError


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from ask_nbadb import ENGINE, MODEL, decode_plan, response_plan, translate
from nbadb_query import Catalog, Clarification, FILTER_OPTIONS, INTENT_SCHEMAS, QueryError, UnsupportedQuery, engine_command


FIXTURE = ROOT / 'tests' / 'fixtures' / 'player-game-logs.csv'
RANK = {'intent': 'ranking', 'stats': ['pts'], 'min_value': 20, 'min_games': 3,
        'filters': {'season': '2023-24'}}


def gemini_body(plan):
    return {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': json.dumps(plan)}]}}]}


def complete_provider_plan(plan):
    fields = INTENT_SCHEMAS[plan['intent']]['required']
    complete = dict.fromkeys(fields) | plan
    if 'filters' in complete:
        complete['filters'] = dict.fromkeys(FILTER_OPTIONS) | plan.get('filters', {})
        complete['players'] = plan.get('players', [])
        complete['stats'] = plan.get('stats', [])
    return complete


def run_engine(command):
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', check=True, timeout=10)


class PlainEnglishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog.read([FIXTURE])

    def run_translated(self, question, simulated_plan):
        body = json.dumps(gemini_body(complete_provider_plan(simulated_plan))).encode('utf-8')
        with patch('ask_nbadb.urlopen', return_value=io.BytesIO(body)) as transport:
            plan = translate(question, self.catalog, 'test-placeholder-key')
        request = transport.call_args.args[0]
        self.assertTrue(request.full_url.endswith(f'{MODEL}:generateContent'))
        payload = json.loads(request.data)
        context = json.loads(payload['contents'][0]['parts'][0]['text'])
        self.assertEqual(context['question'], question)
        self.assertEqual(context['explicit_seasons'], ['2023-24'])
        self.assertLessEqual(set(context), {'question', 'current_date', 'imported_seasons', 'explicit_seasons', 'ranking_minimum'})
        self.assertEqual(payload['generationConfig']['responseMimeType'], 'application/json')
        self.assertNotIn('tools', payload)
        self.assertNotIn('test-placeholder-key', request.full_url)
        command, interpretation = engine_command(plan, self.catalog, ENGINE, [FIXTURE])
        self.assertNotIn('test-placeholder-key', command)
        output = run_engine(command).stdout.splitlines()
        return list(csv.reader(output, delimiter='\t')), interpretation

    def test_ranking_paraphrases_produce_the_same_query_and_results(self):
        first = self.run_translated('Who averaged at least 20 PPG in 2023–24 in at least three games?', RANK)
        second = self.run_translated('Rank 2023-24 players with 20+ points per game and three or more games.',
                                     {**RANK, 'aggregation': 'per-game'})
        self.assertEqual(first, second)
        self.assertEqual(first[0][1:], [['1', '9001', 'Ada Sample', '3', '60', '20.0']])

    def test_game_log_resolves_name_and_applies_last_after_venue_filter(self):
        rows, interpretation = self.run_translated('Show Ada’s last two home games in 2023–24', {
            'intent': 'game_log', 'players': ['Ada'], 'stats': ['pts'], 'last': 2,
            'filters': {'season': '2023-24', 'venue': 'home'},
        })
        self.assertEqual([(row[0], row[-1]) for row in rows[1:]], [('2024-02-29', '33'), ('2023-11-01', '27')])
        self.assertEqual(interpretation['players'][0]['id'], 9001)

    def test_threshold_count_runs_in_cpp(self):
        rows, _ = self.run_translated('How many 27-point home games did Ada have in 2023–24?', {
            'intent': 'threshold_count', 'players': ['Ada Sample'], 'at_least': 27,
            'filters': {'season': '2023-24', 'venue': 'home'},
        })
        self.assertEqual(rows[1:], [['1', '9001', 'Ada Sample', '2', '2']])

    def test_comparison_keeps_player_order_and_separate_games(self):
        rows, _ = self.run_translated('Compare Quinn and Ada on assists in 2023–24.', {
            'intent': 'comparison', 'players': ['Quinn', 'Ada Sample'], 'stats': ['ast'],
            'filters': {'season': '2023-24'},
        })
        self.assertEqual(rows[1:], [['player_id', '9002', '9001'], ['games', '1', '3'],
                                    ['total_ast', '5', '17'], ['ast_per_game', '5.0', '5.7']])

    def test_gemini_can_request_one_players_totals_and_averages(self):
        rows, interpretation = self.run_translated('How many points did Ada have in 2023-2024 and what were Ada’s averages?', {
            'intent': 'player_summary', 'players': ['Ada’s'], 'stats': ['pts', 'reb', 'ast'],
            'filters': {'season': '2023-24'},
        })
        self.assertEqual(rows[0], ['metric', 'Ada Sample'])
        totals = dict(rows[1:])
        self.assertEqual([totals[key] for key in ('total_pts', 'pts_per_game', 'ast_per_game')], ['60', '20.0', '5.7'])
        self.assertEqual(interpretation['players'][0]['id'], 9001)
        historical = Catalog({'giannis antetokounmpo': {203507: 'Giannis Antetokounmpo'}}, self.catalog.seasons)
        self.assertEqual(historical.resolve_player('Gianni’s'), (203507, 'Giannis Antetokounmpo'))

    def test_ambiguity_and_unavailable_data_are_reported_before_execution(self):
        ambiguous = Catalog({'stephen curry': {1: 'Stephen Curry'}, 'seth curry': {2: 'Seth Curry'}},
                            self.catalog.seasons)
        with self.assertRaisesRegex(Clarification, 'Seth Curry, Stephen Curry'):
            engine_command({'intent': 'game_log', 'players': ['Curry']}, ambiguous, ENGINE, [FIXTURE])
        accented = Catalog({'nikola jokic': {203999: 'Nikola Jokic'}}, self.catalog.seasons)
        self.assertEqual(accented.resolve_player('Nikola Jokić'), (203999, 'Nikola Jokic'))
        with self.assertRaises(Clarification):
            engine_command({'intent': 'clarify'}, self.catalog, ENGINE, [FIXTURE])
        for raw in ({'intent': 'unsupported'}, {**RANK, 'filters': {'season': '2026-27'}},
                    {**RANK, 'filters': {'from_season': '2023-24', 'to_season': '2025-26'}},
                    {**RANK, 'filters': {'from_date': '2030-01-01'}}):
            with self.subTest(raw=raw), self.assertRaises(UnsupportedQuery):
                engine_command(raw, self.catalog, ENGINE, [FIXTURE])

    def test_rejects_injected_fields_and_bad_values(self):
        for raw in ({**RANK, 'command': 'external-tool'}, {**RANK, 'stats': ['ts_pct']},
                    {**RANK, 'min_games': True}, {**RANK, 'min_value': float('nan')},
                    {**RANK, 'filters': {'venue': 'away', 'arguments': 'x'}},
                    {**RANK, 'filters': {'team': '--anything'}},
                    {**RANK, 'filters': {'from_date': '2024-02-30'}},
                    {'intent': 'threshold_count', 'at_least': 26.5},
                    {'intent': 'threshold_count', 'stats': ['pts']},
                    {'intent': 'game_log', 'players': ['Ada'], 'limit': 3}):
            with self.subTest(raw=raw), self.assertRaises(QueryError):
                engine_command(raw, self.catalog, ENGINE, [FIXTURE])
        with self.assertRaisesRegex(QueryError, 'Duplicate key'):
            decode_plan('{"intent":"ranking","intent":"comparison"}')

    def test_provider_failures_do_not_execute_a_query_or_include_key(self):
        with self.assertRaises(QueryError):
            response_plan({'candidates': [{'finishReason': 'MAX_TOKENS'}]})
        error = HTTPError('https://test.invalid', 429, 'limit', {}, io.BytesIO())
        with patch('ask_nbadb.urlopen', side_effect=error) as transport:
            with self.assertRaisesRegex(QueryError, 'quota or rate limit') as failure:
                translate('Who scored the most?', self.catalog, 'test-placeholder-key')
        transport.assert_called_once()
        self.assertNotIn('test-placeholder-key', str(failure.exception))

    def test_daily_quota_is_identified_without_exposing_provider_details(self):
        response = {'error': {'details': [{'@type': 'type.googleapis.com/google.rpc.QuotaFailure',
                                           'violations': [{'quotaId': 'GenerateRequestsPerDayPerProjectPerModel-FreeTier',
                                                           'subject': 'private-project-identifier'}]}]}}
        error = HTTPError('https://test.invalid', 429, 'limit', {}, io.BytesIO(json.dumps(response).encode('utf-8')))
        with patch('ask_nbadb.urlopen', side_effect=error) as transport:
            with self.assertRaisesRegex(QueryError, 'daily quota reached') as failure:
                translate('Who scored the most?', self.catalog, 'test-placeholder-key')
        transport.assert_called_once()
        self.assertNotIn('private-project-identifier', str(failure.exception))

    def test_retries_a_temporary_gemini_service_failure(self):
        unavailable = HTTPError('https://test.invalid', 503, 'unavailable', {}, io.BytesIO())
        response = io.BytesIO(json.dumps(gemini_body(complete_provider_plan(RANK))).encode('utf-8'))
        with patch('ask_nbadb.urlopen', side_effect=[unavailable, response]) as transport, patch('ask_nbadb.sleep') as wait:
            plan = translate('Who averaged at least 20 PPG in 2023-24?', self.catalog, 'test-placeholder-key')
        self.assertEqual(plan, RANK | {'players': []})
        self.assertEqual(transport.call_count, 2)
        wait.assert_called_once_with(2)
        self.assertTrue(unavailable.closed)

    def test_limits_retries_and_respects_a_server_requested_delay(self):
        for headers, attempts, waits in (({}, 3, [call(2), call(4)]), ({'Retry-After': '60'}, 1, [])):
            errors = [HTTPError('https://test.invalid', 503, 'unavailable', headers, io.BytesIO())
                      for _ in range(attempts)]
            with self.subTest(headers=headers), patch('ask_nbadb.urlopen', side_effect=errors) as transport, \
                    patch('ask_nbadb.sleep') as wait:
                with self.assertRaisesRegex(QueryError, 'temporarily unavailable \\(HTTP 503\\)'):
                    translate('Who averaged 20 PPG?', self.catalog, 'test-placeholder-key')
                self.assertEqual(transport.call_count, attempts)
                self.assertEqual(wait.call_args_list, waits)
                self.assertTrue(all(error.closed for error in errors))

    def test_gemini_schema_limits_fields_to_the_selected_intent(self):
        body = json.dumps(gemini_body(complete_provider_plan(RANK))).encode('utf-8')
        with patch('ask_nbadb.urlopen', return_value=io.BytesIO(body)) as transport:
            translate('Who averaged 20 PPG?', self.catalog, 'test-placeholder-key')
        payload = json.loads(transport.call_args.args[0].data)
        schema = payload['generationConfig']['responseJsonSchema']
        self.assertNotIn('type', schema)
        by_intent = {item['properties']['intent']['enum'][0]: item for item in schema['anyOf']}
        common = {'intent', 'players', 'stats', 'filters'}
        self.assertEqual(set(by_intent['ranking']['properties']), common | {'aggregation', 'min_value', 'min_games', 'limit'})
        self.assertEqual(set(by_intent['game_log']['properties']), common | {'last'})
        self.assertEqual(set(by_intent['threshold_count']['properties']), common | {'at_least', 'min_games', 'limit'})
        self.assertEqual(set(by_intent['comparison']['properties']), common)
        self.assertEqual(set(by_intent['player_summary']['properties']), common)
        self.assertEqual(set(by_intent['clarify']['properties']), {'intent'})
        self.assertEqual(set(by_intent['unsupported']['properties']), {'intent'})
        self.assertTrue(all(not item['additionalProperties'] for item in by_intent.values()))
        self.assertTrue(all(set(item['required']) == item['properties'].keys() for item in by_intent.values()))
        filters = by_intent['ranking']['properties']['filters']
        self.assertEqual(set(filters['required']), set(FILTER_OPTIONS))

    def test_live_ranking_rejects_dropped_season_and_minimum(self):
        questions = (
            'Which players averaged at least 25 points per game in 2023-24? Give me all of them.',
            'List every 2023–24 player at 25 PPG or higher. Include anyone who played.',
            'Who averaged 25+ PPG in 2023-24?',
        )
        ranking = {'intent': 'ranking', 'stats': ['pts'], 'filters': {'season': '2023-24'}, 'min_value': 25}
        for question in questions:
            for plan, expected in (
                ({'intent': 'ranking'}, 'incomplete query'),
                (complete_provider_plan(ranking | {'filters': {}}), 'missed an explicit season'),
                (complete_provider_plan(ranking | {'min_value': None}), 'missed the requested per-game minimum'),
                (complete_provider_plan(ranking | {'min_value': 24}), 'missed the requested per-game minimum'),
            ):
                body = json.dumps(gemini_body(plan)).encode('utf-8')
                with self.subTest(question=question, expected=expected), patch('ask_nbadb.urlopen', return_value=io.BytesIO(body)) as transport:
                    with self.assertRaisesRegex(QueryError, expected):
                        translate(question, self.catalog, 'test-placeholder-key')
                    payload = json.loads(transport.call_args.args[0].data)
                    context = json.loads(payload['contents'][0]['parts'][0]['text'])
                    self.assertEqual(context['explicit_seasons'], ['2023-24'])
                    self.assertEqual(context['ranking_minimum'], 25)
            body = json.dumps(gemini_body(complete_provider_plan(ranking))).encode('utf-8')
            with patch('ask_nbadb.urlopen', return_value=io.BytesIO(body)):
                self.assertEqual(translate(question, self.catalog, 'test-placeholder-key'), ranking | {'players': []})

    def test_bad_request_diagnostics_do_not_display_the_provider_message(self):
        for status, details, expected in (
            ('INVALID_ARGUMENT', [{'reason': 'API_KEY_INVALID'}], 'API key is invalid'),
            ('INVALID_ARGUMENT', [], 'rejected the request parameters'),
            ('FAILED_PRECONDITION', [], 'unmet project requirement'),
        ):
            body = json.dumps({'error': {'status': status, 'details': details, 'message': 'test-placeholder-key'}})
            error = HTTPError('https://test.invalid', 400, 'Bad Request', {}, io.BytesIO(body.encode('utf-8')))
            with self.subTest(status=status, details=details), patch('ask_nbadb.urlopen', side_effect=error):
                with self.assertRaisesRegex(QueryError, expected) as failure:
                    translate('Who scored the most?', self.catalog, 'test-placeholder-key')
                self.assertNotIn('test-placeholder-key', str(failure.exception))
        with patch('ask_nbadb.urlopen') as transport:
            with self.assertRaisesRegex(QueryError, 'pasted key contains spaces or invalid characters'):
                translate('Who scored the most?', self.catalog, '\x16')
            transport.assert_not_called()

    def test_structured_cli_runs_without_api_credentials(self):
        env = {key: value for key, value in os.environ.items() if key.upper() != 'GEMINI_API_KEY'}
        base = [sys.executable, '-B', ROOT / 'scripts' / 'ask_nbadb.py', '--data', FIXTURE]
        missing_key = subprocess.run([*base, 'Who scored the most?'], cwd=ROOT, env=env,
                                     capture_output=True, text=True, timeout=10)
        self.assertEqual(missing_key.returncode, 1)
        self.assertEqual(missing_key.stdout, '')
        self.assertIn('Set GEMINI_API_KEY', missing_key.stderr)

        with tempfile.TemporaryDirectory() as directory:
            plan = Path(directory) / 'query.json'
            plan.write_text(json.dumps(RANK), encoding='utf-8')
            offline = subprocess.run([*base, '--query-json', plan], cwd=ROOT, env=env,
                                     capture_output=True, text=True, timeout=10)
            self.assertEqual(offline.returncode, 0, offline.stderr)
            self.assertIn('Ada Sample', offline.stdout)
            self.assertIn('Interpreted query', offline.stderr)


if __name__ == '__main__':
    unittest.main()
