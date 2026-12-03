import json
import unittest
import httpx
from fastapi.testclient import TestClient
from Ai_agent import app


class ChatTests(unittest.TestCase):
    def request_with(self, handler, path, body=None):
        with TestClient(app) as client:
            original = app.state.ollama
            app.state.ollama = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            try:
                return client.get(path) if body is None else client.post(path, json=body)
            finally:
                client.portal.call(app.state.ollama.aclose)
                app.state.ollama = original

    def test_both_models_and_context_forwarded(self):
        for model in ['deepseek-r1:7b', 'llama3.2:latest']:
            messages = [{'role': 'user', 'content': 'Remember 42'}, {'role': 'assistant', 'content': 'OK'}, {'role': 'user', 'content': 'What number?'}]
            def handler(request):
                payload = json.loads(request.content)
                self.assertEqual(payload['model'], model)
                self.assertEqual(payload['messages'][1:], messages)
                self.assertTrue(payload['stream'])
                return httpx.Response(200, text='{"message":{"thinking":"Reason"},"done":false}\n{"message":{"content":"42"},"done":true}\n')
            result = self.request_with(handler, '/chat', {'model': model, 'messages': messages})
            events = [json.loads(line) for line in result.text.splitlines()]
            self.assertEqual(events[0]['thinking'], 'Reason')
            self.assertEqual(events[1]['content'], '42')
            self.assertTrue(events[1]['done'])

    def test_missing_model(self):
        result = self.request_with(lambda req: httpx.Response(404), '/chat', {'model': 'llama3.2:latest', 'messages': [{'role': 'user', 'content': 'Hi'}]})
        self.assertIn('ollama pull llama3.2:latest', result.json()['error'])

    def test_validation(self):
        with TestClient(app) as client:
            for body in [{'model': 'unknown', 'messages': [{'role': 'user', 'content': 'Hi'}]}, {'messages': []}, {'messages': [{'role': 'system', 'content': 'Hi'}]}, {'messages': [{'role': 'assistant', 'content': 'Hi'}]}]:
                self.assertEqual(client.post('/chat', json=body).status_code, 422)

    def test_model_alias_detection(self):
        result = self.request_with(lambda req: httpx.Response(200, json={'models': [{'name': 'llama3.2:latest'}, {'name': 'deepseek-r1:7b'}]}), '/models')
        self.assertTrue(all(m['installed'] for m in result.json()['models']))

    def test_connection_error(self):
        def handler(req):
            raise httpx.ConnectError('offline')
        self.assertEqual(self.request_with(handler, '/models').status_code, 503)
        result = self.request_with(handler, '/chat', {'messages': [{'role': 'user', 'content': 'Hi'}]})
        self.assertIn('Cannot reach Ollama', result.json()['error'])

    def test_invalid_or_truncated_stream(self):
        for text in ['not-json', '{"message":{"content":"partial"}}\n']:
            result = self.request_with(lambda req: httpx.Response(200, text=text), '/chat', {'messages': [{'role': 'user', 'content': 'Hi'}]})
            self.assertIn('error', json.loads(result.text.splitlines()[-1]))


if __name__ == '__main__':
    unittest.main()
