import json
import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from Ai_agent import app, Message
from current_requests import current_request, QUESTIONS, OFFLINE_NOTICE

class CurrentTests(unittest.TestCase):
    def test_categories_ask_before_search(self):
        for question, kind in [('gold price today','gold'),('iPhone price','price'),('weather today','weather')]:
            with TestClient(app) as client, patch('Ai_agent.web_search',new_callable=AsyncMock) as search:
                r=client.post('/chat',json={'mode':'online','messages':[{'role':'user','content':question}]})
                self.assertEqual(r.json()['content'],QUESTIONS[kind])
                search.assert_not_awaited()

    def test_followup_contains_only_related_question(self):
        messages=[Message(role='user',content='private unrelated detail'),Message(role='assistant',content='OK'),Message(role='user',content='weather today'),Message(role='assistant',content=QUESTIONS['weather']),Message(role='user',content='Bangkok Thailand today Celsius')]
        kind,query,followup=current_request(messages)
        self.assertEqual(kind,'weather');self.assertIsNone(followup)
        self.assertIn('Bangkok',query);self.assertNotIn('private',query)
        resumed=messages+[Message(role='assistant',content=OFFLINE_NOTICE),Message(role='user',content='Bangkok Thailand today Celsius')]
        self.assertEqual(current_request(resumed)[0],'weather')

    def test_price_fetches_local_and_global_without_inventing_missing_quotes(self):
        search=AsyncMock(return_value={'query':'prices','sources':[],'note':'No evidence'})
        with TestClient(app) as client,patch('Ai_agent.web_search',search):
            r=client.post('/chat',json={'mode':'online','messages':[{'role':'user','content':'gold price today'},{'role':'assistant','content':QUESTIONS['gold']},{'role':'user','content':'Thailand THB 24K per gram reference price and global spot benchmark today'}]})
        self.assertEqual(search.await_count,2)
        self.assertIn('Thailand',search.call_args_list[0].args[0])
        self.assertIn('USD per troy ounce',search.call_args_list[1].args[0])
        self.assertIn('cannot verify',r.text)

    def test_undated_prices_never_become_current_quotes(self):
        search=AsyncMock(return_value={'query':'gold','sources':[{'id':'W1','title':'Gold','url':'https://example.com/gold','content':'Current gold $1855.19','published_at':None}],'note':''})
        with TestClient(app) as client, patch('Ai_agent.web_search',search), patch.object(app.state.ollama,'stream') as model:
            r=client.post('/chat',json={'mode':'online','messages':[{'role':'user','content':'gold price today'},{'role':'assistant','content':QUESTIONS['gold']},{'role':'user','content':'Thailand THB 24K per gram reference price'}]})
            answer=''.join(json.loads(line).get('content','') for line in r.text.splitlines())
            self.assertIn('could not verify a current quote',answer)
            self.assertNotIn('1855.19',answer)
            model.assert_not_called()
