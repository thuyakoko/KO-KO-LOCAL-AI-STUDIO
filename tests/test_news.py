import asyncio
import json
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, patch
import httpx
from fastapi.testclient import TestClient
from Ai_agent import app
from news_reference import news_digest, publisher, region_for

class NewsTests(unittest.TestCase):
    def test_region_and_publisher_validation(self):
        self.assertEqual(region_for('today news','Asia/Bangkok')[0],'Thailand')
        self.assertEqual(region_for('Myanmar news','Asia/Bangkok')[0],'Myanmar')
        self.assertIsNone(region_for('world news','Asia/Bangkok')[0])
        self.assertIsNone(publisher('https://reuters.com.fake.example/a'))
        self.assertEqual(publisher('https://www.reuters.com/world'),'Reuters')

    def test_only_today_and_selected_publishers(self):
        now=datetime.now(timezone.utc)
        def rows(query,news,limit):
            title='Thailand headline' if query.startswith('Thailand') else 'World headline'
            return [
                {'title':title,'url':'https://news.google.com/rss/articles/'+title.replace(' ','-'),'publisher_url':'https://www.reuters.com','date':now.isoformat()},
                {'title':'Old','url':'https://apnews.com/old','date':(now-timedelta(days=2)).isoformat()},
                {'title':'Future','url':'https://bbc.com/future','date':(now+timedelta(days=1)).isoformat()},
                {'title':'Untrusted','url':'https://example.com/new','date':now.isoformat()},
                {'title':'No timestamp','url':'https://bbc.com/no-date'},
            ]
        with patch('news_reference.rss_search',side_effect=rows):
            answer,web=asyncio.run(news_digest('today news','Asia/Bangkok'))
        self.assertEqual(len(web['sources']),2)
        self.assertIn('Local · Thailand',answer)
        self.assertIn('World headlines',answer)
        self.assertIn('not a measured popularity ranking',answer)
        self.assertNotIn('Untrusted',answer)

    def test_no_results_is_explicit(self):
        with patch('news_reference.rss_search',side_effect=RuntimeError('private')):
            answer,web=asyncio.run(news_digest('today news','Unknown/Place'))
        self.assertIn('region is unknown',answer)
        self.assertIn('No articles published today',answer)
        self.assertEqual(web['sources'],[])
        self.assertNotIn('private',answer)

    def test_online_news_no_clarification_required(self):
        digest=AsyncMock(return_value=('Local and world briefing',{'sources':[]}))
        with TestClient(app) as client,patch('Ai_agent.news_digest',digest):
            r=client.post('/chat',json={'mode':'online','timezone':'Asia/Bangkok','messages':[{'role':'user','content':'today update new'}]})
        digest.assert_awaited_once_with('today update new','Asia/Bangkok')
        self.assertIn('Local and world briefing',r.text)

    def test_offline_current_questions_use_selected_model_without_search(self):
        for question in ['today news','gold price today','weather today','USD price today']:
            def handler(req):
                payload=json.loads(req.content)
                self.assertEqual(payload['model'],'llama3.2:latest')
                self.assertIn('OFFLINE MODE',payload['messages'][0]['content'])
                return httpx.Response(200,text='{"message":{"content":"Offline model background; current facts cannot be verified."},"done":true}\n')
            with TestClient(app) as client,patch('Ai_agent.web_search',new_callable=AsyncMock) as search,patch('Ai_agent.news_digest',new_callable=AsyncMock) as news,patch('Ai_agent.currency_answer',new_callable=AsyncMock) as fx:
                original=app.state.ollama
                app.state.ollama=httpx.AsyncClient(transport=httpx.MockTransport(handler))
                try:
                    r=client.post('/chat',json={'mode':'offline','grammar_mode':'off','messages':[{'role':'user','content':question}]})
                    self.assertIn('Offline model background',r.text)
                    search.assert_not_awaited();news.assert_not_awaited();fx.assert_not_awaited()
                finally:
                    client.portal.call(app.state.ollama.aclose);app.state.ollama=original
