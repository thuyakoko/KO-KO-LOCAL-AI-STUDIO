import asyncio
import json
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, patch
import httpx
from fastapi.testclient import TestClient
from Ai_agent import app
import currency_reference as fx

class CurrencyTests(unittest.TestCase):
    def setUp(self):
        fx._cache = None

    def test_typo_and_followup(self):
        self.assertEqual(fx.currency_intent('dollor price plz today'), (True, None))
        self.assertEqual(fx.currency_intent('MMK', 'dollor price plz today'), (True, 'MMK'))
        self.assertEqual(fx.currency_intent('USD to THB today'), (True, 'THB'))
        self.assertEqual(fx.currency_intent('Write Python code'), (False, None))

    def test_clarification_and_offline_never_call_external_services(self):
        for question, mode, expected in [('dollor price plz today','online','Which currency')]:
            with TestClient(app) as client, patch('Ai_agent.currency_answer', new_callable=AsyncMock) as rates, patch('Ai_agent.web_search', new_callable=AsyncMock) as search:
                r=client.post('/chat',json={'mode':mode,'language':'burmese','messages':[{'role':'user','content':question}]})
                self.assertIn(expected,r.json()['content'])
                rates.assert_not_awaited(); search.assert_not_awaited()

    def test_reference_rate_timestamp_and_cache(self):
        async def check():
            data={'result':'success','base_code':'USD','rates':{'MMK':2100},'time_last_update_unix':datetime.now(timezone.utc).timestamp()}
            calls=[]
            async def handler(req):
                calls.append(req)
                return httpx.Response(200,json=data)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                text,web=await fx.currency_answer(client,'MMK','english')
                cached_at=fx._cache[0]
                await fx.currency_answer(client,'MMK','english')
                self.assertEqual(len(calls),1)
                self.assertEqual(fx._cache[0],cached_at)
                self.assertIn('2,100.0000 MMK',text)
                self.assertIn('not a Myanmar street-market',text)
                self.assertIn('UTC',text)
                self.assertTrue(web['sources'][0]['published_at'])
        asyncio.run(check())

    def test_invalid_or_unavailable_rate_is_not_guessed(self):
        async def check():
            for rate in [-1,0,True,'2100']:
                fx._cache=None
                async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'result':'success','base_code':'USD','rates':{'MMK':rate},'time_last_update_unix':1}))) as client:
                    text,web=await fx.currency_answer(client,'MMK','english')
                    self.assertIsNone(web)
                    self.assertIn('could not verify',text)
        asyncio.run(check())

    def test_failed_web_search_does_not_ask_model_to_guess(self):
        with TestClient(app) as client, patch('Ai_agent.web_search',new=AsyncMock(return_value={'sources':[],'note':'Search failed','query':'current events'})), patch.object(app.state.ollama,'stream') as model:
            r=client.post('/chat',json={'mode':'online','messages':[{'role':'user','content':'current events'}]})
            self.assertIn('cannot verify',r.text)
            model.assert_not_called()

    def test_english_policy_for_both_models(self):
        for model in ['llama3.2:latest','deepseek-r1:7b']:
            def handler(req):
                prompt=json.loads(req.content)['messages'][0]['content']
                self.assertIn('Always answer in clear English',prompt)
                self.assertNotIn('answer in clear, natural Burmese',prompt)
                self.assertIn('RESPONSE LANGUAGE: English',prompt)
                return httpx.Response(200,text='{"message":{"content":"Hello"},"done":true}\n')
            with TestClient(app) as client:
                original=app.state.ollama
                app.state.ollama=httpx.AsyncClient(transport=httpx.MockTransport(handler))
                try:
                    r=client.post('/chat',json={'model':model,'language':'burmese','grammar_mode':'off','messages':[{'role':'user','content':'မင်္ဂလာပါ'}]})
                    self.assertIn('Hello',r.text)
                finally:
                    client.portal.call(app.state.ollama.aclose)
                    app.state.ollama=original

    def test_local_currency_suggestion_and_explicit_override(self):
        self.assertEqual(fx.local_currency('auto', 'Asia/Bangkok')[0], 'THB')
        self.assertEqual(fx.local_currency('auto', 'Asia/Yangon')[0], 'MMK')
        self.assertIsNone(fx.local_currency('auto', 'Unknown/Zone')[0])
        self.assertEqual(fx.local_currency('MMK', 'Asia/Bangkok')[0], 'MMK')
        for question, expected in [('Today usd price plz', 'THB'), ('USD to MMK today', 'MMK')]:
            rates=AsyncMock(return_value=('A verified rate', {'sources': []}))
            with TestClient(app) as client, patch('Ai_agent.currency_answer', rates):
                r=client.post('/chat', json={'mode':'online','timezone':'Asia/Bangkok','messages':[{'role':'user','content':question}]})
                self.assertEqual(rates.call_args.args[1], expected)
                if expected == 'THB':
                    self.assertIn('device timezone', r.text)
                else:
                    self.assertNotIn('device timezone', r.text)
