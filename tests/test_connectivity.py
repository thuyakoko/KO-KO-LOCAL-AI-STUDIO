import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch
import httpx
from fastapi.testclient import TestClient
from Ai_agent import app
from connectivity import Connectivity

class ConnectivityTests(unittest.TestCase):
    def test_probe_failure_recovery_and_cache(self):
        async def run():
            online=False
            calls=[]
            def handler(req):
                calls.append(req)
                if not online:
                    raise httpx.ConnectError('No internet')
                return httpx.Response(204)
            state=Connectivity()
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                self.assertFalse(await state.check(client))
                self.assertFalse(await state.check(client))
                self.assertEqual(len(calls),2)
                online=True
                self.assertTrue(await state.check(client,fresh=True))
                online=False
                self.assertFalse(await state.check(client,fresh=True))
        asyncio.run(run())

    def test_captive_portal_is_not_internet(self):
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,text='Sign in to Wi-Fi'))) as client:
                self.assertFalse(await Connectivity().check(client))
        asyncio.run(run())

    def test_status_endpoint(self):
        with TestClient(app) as client,patch.object(app.state.connectivity,'check',new=AsyncMock(return_value=True)):
            self.assertEqual(client.get('/connectivity').json(),{'mode':'online'})

    def test_auto_routes_and_reports_effective_mode(self):
        for online in (False,True):
            search=AsyncMock(return_value={'query':'question','sources':[],'note':'No results'})
            def handler(req):
                self.assertEqual(req.url.path,'/api/chat')
                return httpx.Response(200,text='{"message":{"content":"Local answer"},"done":true}\n')
            with TestClient(app) as client,patch.object(app.state.connectivity,'check',new=AsyncMock(return_value=online)) as check,patch('Ai_agent.web_search',search):
                original=app.state.ollama
                app.state.ollama=httpx.AsyncClient(transport=httpx.MockTransport(handler))
                try:
                    response=client.post('/chat',json={'mode':'auto','grammar_mode':'off','messages':[{'role':'user','content':'Explain gravity'}]})
                    events=[json.loads(line) for line in response.text.splitlines()]
                    self.assertEqual(events[0]['mode'],'online' if online else 'offline')
                    self.assertTrue(events[-1]['done'])
                    self.assertTrue(check.call_args.kwargs['fresh'])
                    if online:
                        search.assert_awaited_once()
                    else:
                        search.assert_not_awaited()
                        self.assertIn('Local answer',response.text)
                finally:
                    client.portal.call(app.state.ollama.aclose)
                    app.state.ollama=original
