import base64
import csv
import io
import json
import shutil
import unittest
import zipfile
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from Ai_agent import app
from research_execution import script_for


def dataset(text):
    return {'filename': 'study.csv', 'content_base64': base64.b64encode(text.encode()).decode()}


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)

    def draft(self, platform='Python', rules=None, text='id,group,score\n001, A ,0\n002,B,NA\n002,B,NA\n003,C,\n'):
        body = {'dataset': dataset(text), 'platform': platform, 'rules': rules or []}
        response = self.client.post('/api/research/draft', json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return body, response.json()

    def execute(self, body, draft):
        response = self.client.post('/api/research/run', json={**body, 'approved': True, 'draft_sha256': draft['draft_sha256']})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result['status'], 'completed', result)
        return result

    def test_actual_python_cleaning_and_reproducible_artifacts(self):
        rules = [
            {'operation': 'trim', 'columns': ['group'], 'reason': 'Normalize surrounding whitespace'},
            {'operation': 'missing_codes', 'columns': ['score'], 'values': ['NA'], 'reason': 'Documented NA code'},
            {'operation': 'drop_duplicates', 'reason': 'Remove exact repeated records'},
            {'operation': 'drop_missing', 'columns': ['score'], 'reason': 'Explicit complete-case rule'}]
        body, draft = self.draft(rules=rules)
        result = self.execute(body, draft)
        self.assertEqual((result['rows_before'], result['rows_after']), (4, 1))
        cleaned = list(csv.reader(io.StringIO(base64.b64decode(result['cleaned_csv_base64']).decode())))
        self.assertEqual(cleaned, [['id', 'group', 'score'], ['001', 'A', '0']])
        self.assertEqual([r['removed_rows'] for r in result['audit']], ['0', '0', '1', '2'])
        self.assertEqual(result['preview_after'][0][0], '[redacted]')
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(result['bundle_base64']))) as z:
            self.assertEqual(z.read('original.csv'), base64.b64decode(body['dataset']['content_base64']))
            self.assertEqual(z.read('cleaning.py').decode(), draft['code'])
            self.assertIn('original_data_row', z.read('exclusions.csv').decode())
            self.assertIn('standard library', z.read('environment.txt').decode())

    @unittest.skipUnless(shutil.which('Rscript'), 'Rscript unavailable')
    def test_actual_r_matches_python_and_preserves_quoted_unicode_values(self):
        rows = [['id', 'group', 'score'], ['001', ' မြန်မာ ', '0'], ['002', 'B', 'NA'], ['002', 'B', 'NA'], ['003', 'x,"y"\nz', '']]
        text = io.StringIO(newline=''); csv.writer(text).writerows(rows)
        rules = [{'operation': 'trim', 'columns': ['group'], 'reason': 'Trim'},
                 {'operation': 'missing_codes', 'columns': ['score'], 'values': ['NA'], 'reason': 'Missing'},
                 {'operation': 'drop_duplicates', 'reason': 'Duplicate'},
                 {'operation': 'fill_missing', 'columns': ['score'], 'value': 'Unknown', 'reason': 'Explicit category'},
                 {'operation': 'recode', 'columns': ['group'], 'mapping': {'B': 'x,"y"\nz'}, 'reason': 'Recode'}]
        outputs = []
        for platform in ['Python', 'R']:
            body, draft = self.draft(platform, rules, text.getvalue())
            result = self.execute(body, draft)
            self.assertEqual(result['platform'], platform)
            outputs.append(list(csv.reader(io.StringIO(base64.b64decode(result['cleaned_csv_base64']).decode()))))
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[1][1][0], '001')
        self.assertEqual(outputs[1][1][1], 'မြန်မာ')

    @unittest.skipUnless(shutil.which('Rscript'), 'Rscript unavailable')
    def test_empty_results_and_noop_in_both_engines(self):
        for platform in ['Python', 'R']:
            for text, rules, count in [
                ('id,score\n', [], 0),
                ('id,score\n001,NA\n002,0\n', [], 2),
                ('id,score\n001,\n', [{'operation': 'drop_missing', 'columns': ['score'], 'reason': 'Explicit rule'}], 0),
                ('score\n""\n0\n', [], 2)]:
                with self.subTest(platform=platform, text=text):
                    body, draft = self.draft(platform, rules, text)
                    self.assertEqual(self.execute(body, draft)['rows_after'], count)

    def test_approval_and_stale_draft_and_arbitrary_source_rejected(self):
        body, draft = self.draft()
        response = self.client.post('/api/research/run', json={**body, 'draft_sha256': draft['draft_sha256']})
        self.assertEqual(response.status_code, 422)
        response = self.client.post('/api/research/run', json={**body, 'approved': True, 'draft_sha256': '0' * 64})
        self.assertEqual(response.status_code, 409)
        response = self.client.post('/api/research/run', json={**body, 'approved': True, 'draft_sha256': draft['draft_sha256'], 'code': 'print("bad")'})
        self.assertEqual(response.status_code, 422)
        body['dataset'] = dataset('id,score\n004,10\n')
        response = self.client.post('/api/research/run', json={**body, 'approved': True, 'draft_sha256': draft['draft_sha256']})
        self.assertEqual(response.status_code, 409)

    def test_invalid_rules_and_cross_origin_requests(self):
        for rule in [
            {'operation': 'eval', 'reason': 'bad'},
            {'operation': 'trim', 'columns': ['unknown'], 'reason': 'bad'},
            {'operation': 'drop_duplicates', 'columns': ['id'], 'reason': 'bad'},
            {'operation': 'recode', 'columns': ['id'], 'mapping': {}, 'reason': 'bad'}]:
            response = self.client.post('/api/research/draft', json={'dataset': dataset('id\n001\n'), 'platform': 'Python', 'rules': [rule]})
            self.assertEqual(response.status_code, 422, response.text)
        body, draft = self.draft()
        response = self.client.post('/api/research/run', json={**body, 'approved': True, 'draft_sha256': draft['draft_sha256']}, headers={'Origin': 'https://evil.test'})
        self.assertEqual(response.status_code, 403)

    @unittest.skipUnless(shutil.which('Rscript'), 'Rscript unavailable')
    def test_rule_strings_are_data_not_executable_source(self):
        attack = '\"); system("touch injected"); #'
        for platform in ['Python', 'R']:
            body, draft = self.draft(platform, [{'operation': 'fill_missing', 'columns': ['score'], 'value': attack, 'reason': 'Literal value'}], 'score\n""\n')
            result = self.execute(body, draft)
            self.assertEqual(list(csv.reader(io.StringIO(base64.b64decode(result['cleaned_csv_base64']).decode())))[1], [attack])

    def test_no_silent_r_fallback(self):
        body, draft = self.draft('R')
        with patch('research_execution.shutil.which', return_value=None):
            result = self.client.post('/api/research/run', json={**body, 'approved': True, 'draft_sha256': draft['draft_sha256']})
        self.assertEqual(result.status_code, 503)
        self.assertIn('not substituted', result.json()['detail'])

    def test_model_recipe_is_validated_before_generating_code(self):
        original = app.state.ollama
        def handler(request):
            payload = json.loads(request.content)
            self.assertNotIn('001', payload['messages'][1]['content'])
            return httpx.Response(200, json={'message': {'content': json.dumps({'rules': [{'operation': 'trim', 'columns': ['group'], 'reason': 'Requested trim'}], 'explanation': 'Review before running.'})}})
        app.state.ollama = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            result = self.client.post('/api/research/suggest-cleaning', json={'dataset': dataset('id,group\n001, A \n'), 'platform': 'Python', 'instruction': 'Trim group'})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()['status'], 'Not executed')
        finally:
            self.client.portal.call(app.state.ollama.aclose)
            app.state.ollama = original
