import csv
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from nbadb_web import TRANSLATIONS_PER_MINUTE, create_app, run_engine
from nbadb_query import FILTER_OPTIONS, QueryError


class DemoApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {'NBADB_DATA_DIR': '', 'GEMINI_API_KEY': ''}):
            cls.client = create_app().test_client()

    def test_demo_metadata_labels_the_fixture_and_lists_the_examples(self):
        result = self.client.get('/api/demo').get_json()
        self.assertEqual(result['dataset'], 'fixture')
        self.assertFalse(result['can_ask'])
        self.assertEqual([item['id'] for item in result['examples']], ['rank', 'logs', 'count', 'compare'])
        self.assertEqual(result['seasons'][0], {'season': '2023-24', 'games': 3, 'rows': 5})
        self.assertEqual(self.client.get('/api/health').get_json(), {'status': 'ok'})

    def test_examples_run_the_four_cpp_commands_without_credentials(self):
        with patch('nbadb_web.translate') as provider:
            results = {key: self.client.post('/api/search', json={'example': key}).get_json()
                       for key in ('rank', 'logs', 'count', 'compare')}
        provider.assert_not_called()
        self.assertEqual(results['rank']['rows'], [['1', '9001', 'Ada Sample', '3', '60', '20.0']])
        self.assertEqual([row[0] for row in results['logs']['rows']], ['2024-02-29', '2023-11-01'])
        self.assertEqual(results['count']['rows'][0][-2:], ['3', '2'])
        self.assertEqual(results['compare']['columns'], ['metric', 'Ada Sample', 'Example, "Quinn"'])

    def test_local_comparison_defaults_to_points_rebounds_and_assists(self):
        questions = ('Compare Ada vs Quinn averages in 2023 - 2024 season',
                     'Compare Ada and Quinn in 2023-24')
        with patch('nbadb_web.translate') as provider:
            for question in questions:
                with self.subTest(question=question):
                    response = self.client.post('/api/search', json={'question': question})
                    self.assertEqual(response.status_code, 200)
                    data = response.get_json()
                    self.assertEqual(data['source'], 'local')
                    self.assertEqual(data['interpretation']['stats'], ['pts', 'reb', 'ast'])
                    self.assertEqual(data['interpretation']['filters'], {'season': '2023-24'})
                    self.assertEqual(data['columns'], ['metric', 'Ada Sample', 'Example, "Quinn"'])
        provider.assert_not_called()

    def test_exact_example_text_and_unavailable_free_text(self):
        question = self.client.get('/api/demo').get_json()['examples'][0]['question']
        result = self.client.post('/api/search', json={'question': question})
        self.assertEqual(result.get_json()['source'], 'example')
        result = self.client.post('/api/search', json={'question': 'Who scored the most at home?'})
        self.assertEqual(result.status_code, 503)

    def test_gemini_plan_uses_the_same_engine(self):
        with patch.dict(os.environ, {'NBADB_DATA_DIR': '', 'GEMINI_API_KEY': 'placeholder-key'}):
            client = create_app().test_client()
        plan = {'intent': 'ranking', 'stats': ['pts'], 'min_value': 20, 'filters': {'season': '2023-24'}}
        with patch('nbadb_web.translate', return_value=plan):
            response = client.post('/api/search', json={'question': 'Rank the players at 20 PPG.'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['source'], 'gemini')
        self.assertEqual(response.get_json()['rows'][0][2], 'Ada Sample')
        self.assertRegex(response.headers['Server-Timing'], r'^gemini;dur=\d+\.\d, engine;dur=\d+\.\d$')
        self.assertNotIn('placeholder-key', response.get_data(as_text=True))

    def test_season_filters_read_matching_files_and_keep_players_without_games(self):
        fixture = ROOT / 'tests' / 'fixtures' / 'player-game-logs.csv'
        with fixture.open(encoding='utf-8', newline='') as source:
            header, *rows = csv.reader(source)
        with TemporaryDirectory() as directory:
            earlier = Path(directory) / '2023-24.csv'
            mixed = Path(directory) / '2024-25.csv'
            for path, records in ((earlier, rows[:4]), (mixed, rows[4:])):
                with path.open('w', encoding='utf-8', newline='') as output:
                    csv.writer(output).writerows([header, *records])
            with patch.dict(os.environ, {'NBADB_DATA_DIR': directory, 'GEMINI_API_KEY': 'placeholder-key'}):
                client = create_app().test_client()

            question = {'question': 'Order players by points within the requested span.'}
            cases = (
                ({'season': '2024-25'}, [mixed], ['9002', 'Example, "Quinn"', '1', '20', '20.0']),
                ({'from_season': '2024-25'}, [mixed], ['9002', 'Example, "Quinn"', '1', '20', '20.0']),
                ({'to_season': '2023-24'}, [earlier, mixed], ['9001', 'Ada Sample', '3', '60', '20.0']),
                ({}, [earlier, mixed], ['9001', 'Ada Sample', '3', '60', '20.0']),
            )
            for filters, paths, top_row in cases:
                with self.subTest(filters=filters), patch('nbadb_web.run_engine', wraps=run_engine) as engine, \
                        patch('nbadb_web.translate', return_value={'intent': 'ranking', 'filters': filters}):
                    response = client.post('/api/search', json=question)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.get_json()['rows'][0][1:], top_row)
                    command = engine.call_args.args[0]
                    self.assertEqual([arg for arg in command if arg.endswith('.csv')], [str(p.resolve()) for p in paths])

            comparison = client.post('/api/search', json={'question': 'Compare Ada vs Quinn in 2024-25'})
            self.assertEqual(comparison.status_code, 200)
            self.assertEqual(comparison.get_json()['rows'][1], ['games', '0', '1'])
            self.assertIn(['pts_per_game', 'N/A', '20.0'], comparison.get_json()['rows'])

    def test_common_typed_searches_run_locally_without_gemini(self):
        with patch('nbadb_web.translate') as provider:
            ranking = self.client.post('/api/search', json={
                'question': 'Which players averaged at least 19.5 points per game in 2023–24?',
            }).get_json()
            count = self.client.post('/api/search', json={
                'question': 'How many home games did Ada have at least 25 points in 2023-2024 season?',
            }).get_json()
        provider.assert_not_called()
        self.assertEqual(ranking['source'], 'local')
        self.assertEqual(ranking['rows'][0][2:], ['Ada Sample', '3', '60', '20.0'])
        self.assertEqual(count['source'], 'local')
        self.assertEqual(count['interpretation']['filters'], {'season': '2023-24', 'venue': 'home'})
        self.assertEqual(count['rows'][0][-2:], ['2', '2'])
        extra_filter = self.client.post('/api/search', json={
            'question': 'How many games did Ada score at least 25 points in 2023-24 against BBB?',
        })
        self.assertEqual(extra_filter.status_code, 503)

    def test_provider_failures_and_translation_errors_are_distinguished(self):
        with patch.dict(os.environ, {'NBADB_DATA_DIR': '', 'GEMINI_API_KEY': 'placeholder-key'}):
            app = create_app()
        client = app.test_client()
        question = {'question': 'Rank players who averaged 20 PPG.'}
        with patch('ask_nbadb.urlopen', side_effect=TimeoutError('provider-detail-marker')) as transport, \
                patch('ask_nbadb.sleep') as wait:
            with self.assertLogs(app.logger, level='WARNING') as logs:
                unavailable = client.post('/api/search', json=question)
        self.assertEqual(transport.call_count, 2)
        wait.assert_called_once_with(1)
        self.assertEqual(unavailable.status_code, 503)
        self.assertRegex(unavailable.headers['Server-Timing'], r'^gemini;dur=\d+\.\d$')
        self.assertIn('Could not reach Gemini', logs.output[0])
        self.assertNotIn('placeholder-key', logs.output[0])
        self.assertNotIn('provider-detail-marker', logs.output[0])
        with patch('nbadb_web.translate', side_effect=QueryError('invalid-translation-marker')):
            rejected = client.post('/api/search', json=question)
        self.assertEqual(rejected.status_code, 422)
        self.assertNotIn('invalid-translation-marker', rejected.get_data(as_text=True))
        self.assertEqual(client.post('/api/search', json={'example': 'rank'}).status_code, 200)

    def test_local_shorthand_keeps_the_season_opponent_venue_and_sample_size(self):
        queries = {
            'logs': 'Ada’s last two home games vs BBB in 2023–24?',
            'rank': 'PPG leaders in 2023-24, minimum 2 games',
            'count': 'How many 25-point home games did Ada have in 2023-24?',
            'compare': 'Compare Ada vs Quinn on assists and rebounds in 2023-24',
        }
        with patch('nbadb_web.translate') as provider:
            results = {key: self.client.post('/api/search', json={'question': value}).get_json()
                       for key, value in queries.items()}
        provider.assert_not_called()
        self.assertTrue(all(result['source'] == 'local' for result in results.values()))
        logs = results['logs']
        self.assertEqual(logs['interpretation']['filters'], {'season': '2023-24', 'opponent': 'BBB', 'venue': 'home'})
        self.assertEqual([row[0] for row in logs['rows']], ['2024-02-29', '2023-11-01'])
        self.assertEqual(results['rank']['interpretation']['min_games'], 2)
        self.assertEqual(results['rank']['total_rows'], 1)
        self.assertEqual(results['count']['rows'][0][-2:], ['2', '2'])
        self.assertEqual(results['compare']['interpretation']['stats'], ['ast', 'reb'])
        self.assertEqual(results['compare']['columns'], ['metric', 'Ada Sample', 'Example, "Quinn"'])

    def test_gemini_quota_does_not_block_a_supported_local_search(self):
        with patch.dict(os.environ, {'NBADB_DATA_DIR': '', 'GEMINI_API_KEY': 'placeholder-key'}):
            client = create_app().test_client()
        error = HTTPError('https://test.invalid', 429, 'limit', {}, io.BytesIO())
        with patch('ask_nbadb.urlopen', side_effect=error) as provider:
            unavailable = client.post('/api/search', json={'question': 'Rank players who averaged 20 PPG.'})
            local = client.post('/api/search', json={'question': 'Ada last two games in 2023-24'})
        provider.assert_called_once()
        self.assertEqual(unavailable.status_code, 429)
        self.assertIn('usage limit', unavailable.get_json()['error'])
        self.assertEqual(local.get_json()['source'], 'local')

    def test_web_search_recovers_after_gemini_503(self):
        with patch.dict(os.environ, {'NBADB_DATA_DIR': '', 'GEMINI_API_KEY': 'placeholder-key'}):
            client = create_app().test_client()
        error = HTTPError('https://test.invalid', 503, 'unavailable', {}, io.BytesIO())
        plan = {
            'intent': 'ranking', 'players': [], 'stats': ['pts'],
            'filters': dict.fromkeys(FILTER_OPTIONS) | {'season': '2023-24'},
            'aggregation': 'per-game', 'min_games': None, 'min_value': None, 'limit': 1,
        }
        payload = {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': json.dumps(plan)}]}}]}
        response = io.BytesIO(json.dumps(payload).encode('utf-8'))
        with patch('ask_nbadb.urlopen', side_effect=[error, response]) as transport, patch('ask_nbadb.sleep') as wait:
            result = client.post('/api/search', json={'question': 'Show the scoring leader in 2023-24.'})
        self.assertEqual(transport.call_count, 2)
        wait.assert_called_once_with(1)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.get_json()['rows'][0][2], 'Ada Sample')

    def test_gemini_limit_keeps_keyless_examples_available(self):
        with patch.dict(os.environ, {'NBADB_DATA_DIR': '', 'GEMINI_API_KEY': 'placeholder-key'}):
            client = create_app().test_client()
        plan = {'intent': 'ranking', 'stats': ['pts'], 'min_value': 20, 'filters': {'season': '2023-24'}}
        question = {'question': 'Rank the players at 20 PPG.'}
        with patch('nbadb_web.translate', return_value=plan) as provider, patch('nbadb_web.monotonic', return_value=100) as now:
            for _ in range(TRANSLATIONS_PER_MINUTE):
                self.assertEqual(client.post('/api/search', json=question).status_code, 200)
            self.assertEqual(client.post('/api/search', json=question).status_code, 429)
            self.assertEqual(client.post('/api/search', json={'example': 'rank'}).status_code, 200)
            self.assertEqual(provider.call_count, TRANSLATIONS_PER_MINUTE)
            now.return_value = 160
            self.assertEqual(client.post('/api/search', json=question).status_code, 200)

    def test_player_choices_rank_scoring_and_resume_the_original_query(self):
        with TemporaryDirectory() as directory:
            season = Path(directory) / '2023-24.csv'
            fixture = ROOT / 'tests' / 'fixtures' / 'player-game-logs.csv'
            with fixture.open(encoding='utf-8', newline='') as source:
                header, *rows = csv.reader(source)
            alternate = rows[0].copy()
            alternate[3:5] = ['9091', 'Ada Bryant']
            alternate[9] = '10'
            with season.open('w', encoding='utf-8', newline='') as output:
                csv.writer(output).writerows([header, *rows, alternate])
            with patch.dict(os.environ, {'NBADB_DATA_DIR': directory, 'GEMINI_API_KEY': 'placeholder-key'}):
                client = create_app().test_client()

            filters = {'season': '2023-24', 'venue': 'home', 'opponent': 'BBB'}
            plan = {'intent': 'threshold_count', 'players': ['Ada'], 'stats': ['pts'], 'at_least': 25, 'filters': filters}
            question = 'How many 25-point home games did Ada have against BBB in 2023-24?'
            with patch('nbadb_web.translate', return_value=plan) as provider, patch('nbadb_web.monotonic', return_value=100) as now:
                response = client.post('/api/search', json={'question': question}).get_json()
                choice = response['clarification']
                self.assertEqual(choice['players'], [{'id': 9001, 'name': 'Ada Sample'}, {'id': 9091, 'name': 'Ada Bryant'}])
                token = choice['token']
                self.assertEqual(client.post('/api/choose-player', json={'token': token, 'player_id': 9002}).status_code, 422)

                first = client.post('/api/choose-player', json={'token': token, 'player_id': 9001}).get_json()
                second = client.post('/api/choose-player', json={'token': token, 'player_id': 9091}).get_json()
                self.assertEqual(first['question'], question)
                self.assertEqual(first['interpretation']['filters'], filters)
                self.assertEqual(first['interpretation']['at_least'], 25)
                self.assertEqual(first['rows'][0][-2:], ['2', '2'])
                self.assertEqual(second['interpretation']['filters'], filters)
                self.assertEqual(second['rows'][0][-2:], ['1', '0'])
                provider.assert_called_once()

                local_question = 'How many home games did Ada have at least 25 points in 2023-24?'
                clarification = client.post('/api/search', json={'question': local_question}).get_json()['clarification']
                local = client.post('/api/choose-player', json={
                    'token': clarification['token'], 'player_id': 9001,
                }).get_json()
                self.assertEqual(local['source'], 'local')
                self.assertEqual(local['interpretation']['filters'], {'season': '2023-24', 'venue': 'home'})
                provider.assert_called_once()

                now.return_value = 400
                self.assertEqual(client.post('/api/choose-player', json={'token': token, 'player_id': 9001}).status_code, 410)

    def test_demo_assets_and_headers(self):
        with self.client.get('/') as page:
            self.assertEqual(page.status_code, 200)
            self.assertIn('Search NBA', page.get_data(as_text=True))
            self.assertIn("frame-ancestors 'none'", page.headers['Content-Security-Policy'])
        with self.client.get('/assets/demo.js') as javascript:
            self.assertEqual(javascript.status_code, 200)
        self.assertEqual(self.client.get('/api/demo').headers['Cache-Control'], 'no-store')

    def test_rejects_invalid_requests_before_running_the_engine(self):
        with patch('nbadb_web.run_engine') as engine:
            for payload in ({}, {'example': []}, {'question': ' '}, {'question': 'x' * 401},
                            {'example': 'rank', 'question': 'anything'}, {'paths': ['games.csv']}):
                with self.subTest(payload=payload):
                    self.assertEqual(self.client.post('/api/search', json=payload).status_code, 400)
            self.assertEqual(self.client.post('/api/search', json={'example': 'missing'}).status_code, 404)
            self.assertEqual(self.client.post('/api/search', json={'question': 'x' * 2048}).status_code, 413)
        engine.assert_not_called()


if __name__ == '__main__':
    unittest.main()
