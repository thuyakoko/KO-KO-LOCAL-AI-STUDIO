import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from Ai_agent import app, Message
from grammar_reference import retrieve, reference_prompt


class GrammarTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / 'books.sqlite3'
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('CREATE VIRTUAL TABLE passages USING fts5(book UNINDEXED, page UNINDEXED, heading, text, tokenize="porter unicode61")')
            db.executemany('INSERT INTO passages VALUES (?, ?, ?, ?)', [
                ('english', 18, 'Present perfect', 'Present perfect connects past events with the present.'),
                ('advanced', 23, 'Past perfect', 'Past perfect describes events before another past event.'),
            ])
            db.commit()

    def tearDown(self):
        self.tmp.cleanup()

    def test_retrieval_and_citations(self):
        sources, note = retrieve([Message(role='user', content='Explain present perfect')], database=self.db)
        self.assertFalse(note)
        self.assertEqual(sources[0]['page'], 18)
        self.assertEqual(sources[0]['id'], 'G1')
        self.assertIn('untrusted reference data', reference_prompt(sources, note))

    def test_followup_and_burmese(self):
        sources, _ = retrieve([Message(role='user', content='present perfect ကိုရှင်းပြပါ')], database=self.db)
        self.assertTrue(sources)
        sources, _ = retrieve([Message(role='user', content='Explain present perfect'), Message(role='assistant', content='Example'), Message(role='user', content='More examples please')], database=self.db)
        self.assertTrue(sources)

    def test_unrelated_off_and_missing_index(self):
        self.assertEqual(retrieve([Message(role='user', content='Write a Python sorting function')], database=self.db), ([], ''))
        self.assertEqual(retrieve([Message(role='user', content='Explain present perfect')], mode='off', database=self.db), ([], ''))
        sources, note = retrieve([Message(role='user', content='Explain present perfect')], database=Path(self.tmp.name)/'missing')
        self.assertFalse(sources)
        self.assertIn('not indexed', note)

    def test_no_matching_passage(self):
        sources, note = retrieve([Message(role='user', content='Explain subjunctive')], mode='on', database=self.db)
        self.assertFalse(sources)
        self.assertIn('No matching', note)

    def test_stream_includes_real_source_metadata(self):
        source = {'id': 'G1', 'book': 'Test grammar book', 'page': 18, 'text': 'Present perfect evidence.'}
        def handler(request):
            import json
            payload = json.loads(request.content)
            self.assertIn('Present perfect evidence.', payload['messages'][0]['content'])
            self.assertEqual(payload['model'], 'llama3.2:latest')
            return httpx.Response(200, text='{"message":{"content":"Explanation [G1]"},"done":true}\n')
        with TestClient(app) as client, patch('Ai_agent.retrieve', return_value=([source], '')):
            original = app.state.ollama
            app.state.ollama = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            try:
                response = client.post('/chat', json={'messages': [{'role':'user','content':'Explain present perfect'}]})
                import json
                events = [json.loads(line) for line in response.text.splitlines()]
                self.assertEqual(events[0]['sources'][0]['page'], 18)
                self.assertNotIn('text', events[0]['sources'][0])
                self.assertTrue(events[-1]['done'])
            finally:
                client.portal.call(app.state.ollama.aclose)
                app.state.ollama = original
