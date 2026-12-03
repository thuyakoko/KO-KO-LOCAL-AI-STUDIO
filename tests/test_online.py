import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from Ai_agent import app
from online_reference import public_url, search_plan, web_search, verified_release_answer


class OnlineTests(unittest.TestCase):
    def test_plan_keeps_explicit_versions_and_official_domains(self):
        query, news, domains, limit = search_plan('Python match statement', 'Python 3.9', 'auto', 'auto')
        self.assertIn('Python 3.9', query)
        self.assertIn('docs.python.org', domains)
        self.assertFalse(news)
        self.assertIsNone(limit)
        self.assertEqual(search_plan('latest technology news')[3], 'w')
        self.assertEqual(search_plan('news', freshness='day')[3], 'd')

    def test_source_safety_dates_and_domain_enforcement(self):
        rows = [
            {'title':'Official', 'href':'https://docs.python.org/3/whatsnew/', 'body':'Release details'},
            {'title':'Other', 'href':'https://example.com/python', 'body':'Unsupported claims'},
            {'title':'Local', 'href':'http://127.0.0.1/private', 'body':'Private'},
            {'title':'Bad', 'href':'javascript:alert(1)', 'body':'Unsafe'},
        ]
        with patch('online_reference._search', return_value=rows), patch('online_reference.official_excerpt', new=AsyncMock(return_value=None)):
            result = asyncio.run(web_search('Python release'))
        self.assertEqual(len(result['sources']), 1)
        self.assertIsNone(result['sources'][0]['published_at'])
        self.assertTrue(result['retrieved_at'].endswith('+00:00'))
        self.assertEqual(result['sources'][0]['id'], 'W1')
        self.assertFalse(public_url('http://user:password@example.com'))

    def test_search_failure_and_empty_result_are_explicit(self):
        for outcome in [[], RuntimeError('private request details')]:
            kwargs = {'return_value': outcome} if isinstance(outcome,list) else {'side_effect':outcome}
            with patch('online_reference._search', **kwargs):
                result=asyncio.run(web_search('current news'))
            self.assertFalse(result['sources'])
            self.assertIn('could not be verified', result['note'])
            self.assertNotIn('private request details',result['note'])

    def test_offline_never_searches_and_online_passes_only_latest_question(self):
        for mode in ['offline','online']:
            search = AsyncMock(return_value={'sources':[{'id':'W1','url':'https://python.org/','title':'Python','content':'Verified excerpt','published_at':None}], 'retrieved_at':'2026-11-10T00:00:00+00:00','query':'latest Python', 'note':''})
            def handler(req):
                payload=json.loads(req.content)
                prompt=payload['messages'][0]['content']
                self.assertIn('Python 3.12',prompt)
                if mode=='online':
                    self.assertIn('Verified excerpt',prompt)
                    self.assertNotIn('You have no live web access',prompt)
                else:
                    self.assertIn('OFFLINE MODE',prompt)
                return httpx.Response(200,text='{"message":{"content":"Answer"},"done":true}\n')
            with TestClient(app) as client, patch('Ai_agent.web_search',search):
                original=app.state.ollama
                app.state.ollama=httpx.AsyncClient(transport=httpx.MockTransport(handler))
                try:
                    response=client.post('/chat',json={'mode':mode,'target_version':'Python 3.12','grammar_mode':'off','messages':[{'role':'user','content':'Private previous message'},{'role':'assistant','content':'OK'},{'role':'user','content':'latest Python'}]})
                    events=[json.loads(line) for line in response.text.splitlines()]
                    self.assertTrue(events[-1]['done'])
                    if mode=='online':
                        search.assert_awaited_once_with('latest Python','Python 3.12','auto','auto')
                        web=next(e['web'] for e in events if 'web' in e)
                        self.assertNotIn('content',web['sources'][0])
                    else:
                        search.assert_not_awaited()
                finally:
                    client.portal.call(app.state.ollama.aclose)
                    app.state.ollama=original

    def test_official_fallback(self):
        page={'url':'https://www.python.org/downloads/','title':'Python releases','content':'Official release details','published_at':None}
        with patch('online_reference._search', side_effect=RuntimeError('unavailable')), patch('online_reference.official_excerpt', new=AsyncMock(return_value=page.copy())):
            result=asyncio.run(web_search('Python latest release'))
        self.assertTrue(result['sources'])
        self.assertIn('official documentation',result['note'])
        self.assertEqual(result['sources'][0]['id'],'W1')

    def test_news_date_range(self):
        from datetime import datetime, timezone
        now=datetime.now(timezone.utc).isoformat()
        rows=[{'title':'Old','url':'https://example.com/old','body':'Old news','date':'2000-01-01T00:00:00Z'}, {'title':'Current','url':'https://example.com/new','body':'Recent news','date':now}]
        with patch('online_reference._search',return_value=rows):
            result=asyncio.run(web_search('technology news',freshness='week'))
        self.assertEqual([s['title'] for s in result['sources']],['Current'])

    def test_python_release_answer_requires_verified_stable_label(self):
        evidence={'sources':[{'id':'W1','python_download_version':'3.12.9'}]}
        self.assertIn('3.12.9',verified_release_answer('What is the latest stable Python version?',evidence))
        self.assertIsNone(verified_release_answer('What is the latest stable Python version?',{'sources':[]}))
        self.assertIsNone(verified_release_answer('Write Python code for the latest version',evidence))
        evidence['sources'][0]['python_download_version']='3.16.0a1'
        self.assertIsNone(verified_release_answer('What is the latest stable Python version?',evidence))

    def test_invalid_mode(self):
        with TestClient(app) as client:
            response=client.post('/chat',json={'mode':'automatic','messages':[{'role':'user','content':'hi'}]})
            self.assertEqual(response.status_code,422)

    def test_search_feed_fallback_and_locale(self):
        from online_reference import _search, rss_search
        from unittest.mock import MagicMock
        search=MagicMock()
        search.text.side_effect=RuntimeError('blocked')
        with patch('ddgs.DDGS',return_value=search), patch('online_reference.rss_search',return_value=[{'title':'Result'}]) as fallback:
            self.assertEqual(_search('a query',False,None),[{'title':'Result'}])
            fallback.assert_called_once_with('a query',False,None)
        xml='<rss><channel><item><title>Example</title><link>https://example.com/news</link><description>&lt;b&gt;A headline&lt;/b&gt;</description><pubDate>Tue, 10 Nov 2026 00:00:00 GMT</pubDate></item></channel></rss>'
        def handler(req):
            self.assertEqual(req.url.params['hl'],'en-US')
            self.assertIn('when:1d',req.url.params['q'])
            return httpx.Response(200,text=xml)
        client=httpx.Client(transport=httpx.MockTransport(handler))
        with patch('online_reference.httpx.Client',return_value=client):
            rows=rss_search('technology',True,'d')
        self.assertEqual(rows[0]['body'],'A headline')
        self.assertIn('10 Nov',rows[0]['date'])
