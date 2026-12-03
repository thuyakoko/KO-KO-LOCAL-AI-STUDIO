import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from Ai_agent import app
import project_workspace as work

HEADERS={'X-Project-Client':'ko-ko-studio'}

class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.patcher=patch('project_workspace.PROJECTS',Path(self.temp.name)/'projects')
        self.patcher.start()
        self.client=TestClient(app)
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.patcher.stop();self.temp.cleanup()
    def post(self,path,body):
        return self.client.post(path,json=body,headers=HEADERS)
    def create(self,files=None):
        r=self.post('/api/projects',{'name':'Test','files':files or {'main.py':'print("hello")\n'}})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def test_create_save_conflict_restore_export(self):
        p=self.create();base='/api/projects/'+p['id']
        result=self.post(base+'/save',{'revision':p['revision'],'path':'main.py','content':'print("new")\n'})
        self.assertEqual(result.status_code,200)
        self.assertEqual(self.post(base+'/save',{'revision':p['revision'],'path':'main.py','content':'stale'}).status_code,409)
        self.assertEqual(self.post(base+'/restore',{'draft_id':result.json()['revision']}).status_code,200)
        self.assertEqual(self.client.get(base).json()['files'],p['files'])
        with zipfile.ZipFile(io.BytesIO(self.client.get(base+'/export').content)) as z:
            self.assertEqual(z.read('main.py').decode(),p['files']['main.py'])
    def test_paths_secrets_symlinks_and_limits(self):
        for path in ['../escape.py','/tmp/escape.py','a/../../escape.py','a\\evil.py','.env','.git/config','node_modules/x.js','keys.pem','a/.aws/secrets.txt']:
            self.assertEqual(self.post('/api/projects',{'name':'Bad','files':{path:'x'}}).status_code,400,path)
        with patch.object(work,'MAX_FILE',128000):
            self.assertEqual(self.post('/api/projects',{'name':'Big','files':{'big.py':'x'*128001}}).status_code,400)
        p=self.create()
        (work.PROJECTS/p['id']/'files'/'link.py').symlink_to('/etc/passwd')
        self.assertEqual(self.client.get('/api/projects/'+p['id']).status_code,400)
    def test_cross_origin_and_host_rejected(self):
        self.assertEqual(self.client.post('/api/projects',json={'name':'x'}).status_code,403)
        self.assertEqual(self.client.post('/api/projects',json={'name':'x'},headers={**HEADERS,'Origin':'https://evil.example'}).status_code,403)
        self.assertEqual(self.client.get('/api/projects',headers={'Host':'evil.example'}).status_code,400)
        page=self.client.get('/projects')
        self.assertIn("frame-src 'self'",page.headers['content-security-policy'])
    def test_zip_import_and_traversal(self):
        for name,expected in [('src/main.py',200),('../outside.py',400)]:
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w') as z:z.writestr(name,'print(1)')
            r=self.client.post('/api/projects/import-zip',content=buf.getvalue(),headers={**HEADERS,'Content-Type':'application/zip'})
            self.assertEqual(r.status_code,expected)
    def test_draft_does_not_write_until_apply_and_detects_conflict(self):
        p=self.create();base='/api/projects/'+p['id']
        response={'message':{'content':json.dumps({'summary':'Update greeting','files':[{'path':'main.py','content':'print("AI")\n'}]})}}
        with patch.object(app.state.ollama,'post',new=AsyncMock(return_value=httpx.Response(200,json=response,request=httpx.Request('POST','http://local')))):
            draft=self.post(base+'/generate',{'idea':'Improve the greeting'}).json()
        self.assertIn('-print("hello")',draft['diffs']['main.py'])
        self.assertEqual(self.client.get(base).json()['files'],p['files'])
        applied=self.post(base+'/apply',{'draft_id':draft['id']})
        self.assertEqual(applied.status_code,200)
        self.assertEqual(self.client.get(base).json()['files']['main.py'],'print("AI")\n')
        self.assertEqual(self.post(base+'/apply',{'draft_id':draft['id']}).status_code,404)
    def test_invalid_model_draft_cannot_escape(self):
        p=self.create();base='/api/projects/'+p['id']
        response={'message':{'content':json.dumps({'summary':'escape','files':[{'path':'../escape.py','content':'bad'}]})}}
        with patch.object(app.state.ollama,'post',new=AsyncMock(return_value=httpx.Response(200,json=response,request=httpx.Request('POST','http://local')))):
            self.assertEqual(self.post(base+'/generate',{'idea':'Test escape'}).status_code,400)
        self.assertEqual(self.client.get(base).json()['files'],p['files'])
    def test_docker_missing_never_runs_on_host(self):
        p=self.create()
        command=AsyncMock(return_value=(1,'unavailable'))
        with patch('project_workspace.docker_command',command):
            r=self.post('/api/projects/'+p['id']+'/run',{'entry':'main.py','revision':p['revision']})
        self.assertEqual(r.status_code,503)
        self.assertEqual(command.await_count,1)
        self.assertEqual(command.call_args.args[0][:2],['image','ls'])
    def test_runner_uses_resource_and_network_limits(self):
        p=self.create();command=AsyncMock(return_value=(0,'hello'))
        with patch('project_workspace.docker_command',command):
            r=self.post('/api/projects/'+p['id']+'/run',{'entry':'main.py','revision':p['revision']})
        self.assertEqual(r.status_code,200)
        args=command.call_args_list[1].args[0]
        for flag in ['--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--pids-limit=64','--memory=128m','--user=65534:65534','--pull=never']:
            self.assertIn(flag,args)
        self.assertEqual(args[-3:],['python','-B','/work/main.py'])
        self.assertEqual(command.call_args_list[-1].args[0][:2],['rm','-f'])
    def test_oversized_request_rejected_before_parsing(self):
        with patch.object(work,'MAX_REQUEST',4_000_000):
            r=self.client.post('/api/projects',content=b'x'*4_000_001,headers={**HEADERS,'Content-Type':'application/json'})
        self.assertEqual(r.status_code,413)

    def test_preview_has_opaque_origin_and_no_network(self):
        p=self.post('/api/projects',{'name':'Web','template':'web'}).json()
        r=self.client.get('/api/projects/'+p['id']+'/preview')
        self.assertEqual(r.status_code,200)
        policy=r.headers['content-security-policy']
        self.assertIn('sandbox allow-scripts;',policy)
        self.assertNotIn('allow-same-origin',policy)
        self.assertIn("connect-src 'none'",policy)
        self.assertIn('Try me',r.text)

    def test_stale_draft_preserves_newer_save(self):
        p=self.create();base='/api/projects/'+p['id']
        response={'message':{'content':json.dumps({'summary':'Change','files':[{'path':'main.py','content':'print("draft")'}]})}}
        with patch.object(app.state.ollama,'post',new=AsyncMock(return_value=httpx.Response(200,json=response,request=httpx.Request('POST','http://local')))):
            draft=self.post(base+'/generate',{'idea':'Change greeting'}).json()
        self.post(base+'/save',{'revision':p['revision'],'path':'main.py','content':'print("newer")'})
        self.assertEqual(self.post(base+'/apply',{'draft_id':draft['id']}).status_code,409)
        self.assertEqual(self.client.get(base).json()['files']['main.py'],'print("newer")')

    def test_case_insensitive_file_folder_conflict(self):
        r=self.post('/api/projects',{'name':'Conflict','files':{'main.py':'x','MAIN.PY/test.py':'x'}})
        self.assertEqual(r.status_code,400)

    def test_large_bundle_import_save_and_zip_without_old_caps(self):
        content='// React bundle example\n'+'x'*2_100_000
        files={'assets/react-BPnl-xXo.js':content,**{f'src/file{i}.js':'// source' for i in range(110)}}
        p=self.create(files)
        self.assertEqual(p['files'],files)
        base='/api/projects/'+p['id']
        r=self.post(base+'/save',{'revision':p['revision'],'path':'assets/react-BPnl-xXo.js','content':content+';'} )
        self.assertEqual(r.status_code,200,r.text)
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            for name,text in files.items():z.writestr(name,text)
        r=self.client.post('/api/projects/import-zip',content=buf.getvalue(),headers={**HEADERS,'Content-Type':'application/zip'})
        self.assertEqual(r.status_code,200,r.text[:200])
        self.assertEqual(r.json()['files'],files)
        large=self.post('/api/projects',{'name':'Over former request cap','files':{'large.js':'x'*4_100_000}})
        self.assertEqual(large.status_code,200,large.text[:200])

    def test_generation_fits_complete_files_and_preserves_omitted_bundles(self):
        p=self.create({'index.html':'<h1>Hello</h1>','style.css':'body { color: black; }','assets/react.js':'x'*150000})
        response={'message':{'content':json.dumps({'summary':'Change color','files':[{'path':'style.css','content':'body { color: blue; }'}]})}}
        model=AsyncMock(return_value=httpx.Response(200,json=response,request=httpx.Request('POST','http://local')))
        with patch.object(app.state.ollama,'post',new=model):
            r=self.post('/api/projects/'+p['id']+'/generate',{'idea':'Modernize the UI','selected':list(p['files'])})
        self.assertEqual(r.status_code,200,r.text)
        self.assertIn('assets/react.js',r.json()['omitted_files'])
        context=json.loads(model.call_args.kwargs['json']['messages'][1]['content'])['selected_files']
        self.assertEqual(context['index.html'],p['files']['index.html'])
        self.assertNotIn('assets/react.js',context)
        self.assertEqual(self.client.get('/api/projects/'+p['id']).json()['files'],p['files'])
        response['message']['content']=json.dumps({'summary':'Bad overwrite','files':[{'path':'assets/react.js','content':'truncated'}]})
        with patch.object(app.state.ollama,'post',new=AsyncMock(return_value=httpx.Response(200,json=response,request=httpx.Request('POST','http://local')))):
            r=self.post('/api/projects/'+p['id']+'/generate',{'idea':'Modernize the UI','selected':list(p['files'])})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['files'],{})
        self.assertIn('SKIPPED',r.json()['summary'])
        self.assertEqual(self.client.get('/api/projects/'+p['id']).json()['files'],p['files'])

    def test_empty_model_draft_retried_once(self):
        p=self.create()
        responses=[{'summary':'Updated','files':[]},{'summary':'Changed','files':[{'path':'main.py','content':'print("changed")'}]}]
        model=AsyncMock(side_effect=[httpx.Response(200,json={'message':{'content':json.dumps(r)}},request=httpx.Request('POST','http://local')) for r in responses])
        with patch.object(app.state.ollama,'post',new=model):
            r=self.post('/api/projects/'+p['id']+'/generate',{'idea':'Change the greeting'})
        self.assertEqual(r.status_code,200)
        self.assertEqual(model.await_count,2)
        self.assertIn('main.py',r.json()['files'])

    def test_static_preview_assets_isolation_and_export(self):
        import base64
        p=self.post('/api/projects',{'name':'Built website','files':{'index.html':'<script type="module" src="/assets/app.js"></script><link rel="stylesheet" href="/assets/site.css"><img src="/assets/icon.png">','assets/app.js':'import "./dep.js";','assets/dep.js':'console.log("ready")','assets/site.css':'body{color:red}'},'assets':{'assets/icon.png':base64.b64encode(b'png-example').decode()}}).json()
        response=self.post('/api/projects/'+p['id']+'/preview-site',{'entry':'index.html'})
        self.assertEqual(response.status_code,200,response.text)
        url=response.json()['url'];prefix=url.rsplit('/',1)[0]+'/'
        page=self.client.get(url)
        self.assertIn(prefix+'assets/app.js',page.text)
        self.assertIn('sandbox allow-scripts;',page.headers['content-security-policy'])
        self.assertNotIn('allow-same-origin',page.headers['content-security-policy'])
        self.assertIn("connect-src 'none'",page.headers['content-security-policy'])
        module=self.client.get(prefix+'assets/app.js',headers={'Origin':'null'})
        self.assertEqual(module.status_code,200)
        self.assertEqual(module.headers['access-control-allow-origin'],'*')
        self.assertEqual(self.client.get(prefix+'assets/icon.png').content,b'png-example')
        self.assertEqual(self.client.get(prefix+'project.json').status_code,404)
        self.assertEqual(self.client.get('/api/project-preview/invalid/index.html').status_code,404)
        with zipfile.ZipFile(io.BytesIO(self.client.get('/api/projects/'+p['id']+'/export').content)) as z:
            self.assertEqual(z.read('assets/icon.png'),b'png-example')
        self.assertEqual(response.json()['missing_assets'],[])

    def test_preview_reports_missing_assets_and_source_build_requirement(self):
        p=self.create({'index.html':'<img src="/missing.png">'})
        r=self.post('/api/projects/'+p['id']+'/preview-site',{})
        self.assertEqual(r.json()['missing_assets'],['missing.png'])
        p=self.create({'index.html':'<script type="module" src="/src/main.tsx"></script>','src/main.tsx':'// React source'})
        r=self.post('/api/projects/'+p['id']+'/preview-site',{})
        self.assertEqual(r.status_code,400)
        self.assertIn('build step',r.json()['detail'])

    def test_preview_rewrite_preserves_regex_and_nested_site(self):
        from project_preview import rewrite_roots
        source='const re=(/abc/g); const slash="/"; const img="/assets/x.png";'
        result=rewrite_roots(source,'/preview/')
        self.assertIn('(/abc/g)',result)
        self.assertIn('slash="/"',result)
        self.assertIn('img="/preview/assets/x.png"',result)
        p=self.create({'dist/index.html':'<script src="/assets/main.js"></script>','dist/assets/main.js':'console.log(1)'})
        r=self.post('/api/projects/'+p['id']+'/preview-site',{'entry':'dist/index.html'})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['missing_assets'],[])
        page=self.client.get(r.json()['url'])
        self.assertIn('/dist/assets/main.js',page.text)

    def test_unread_requested_target_is_reread_before_retry(self):
        files={'index.html':'<h1>Website</h1>','a.js':'// supporting\n'+'a'*12000,'assets/portfolio-20261111.js':'// original\n'+'b'*12500}
        p=self.create(files)
        target='assets/portfolio-20261111.js'
        responses=[{'summary':'Blind draft','files':[{'path':target,'content':'blind replacement'}]},
                   {'summary':'Reviewed original','files':[{'path':target,'content':files[target]+'\n// updated'}]}]
        seen=[]
        async def respond(*args,**kwargs):
            seen.append(json.loads(json.dumps(kwargs['json'])))
            return httpx.Response(200,json={'message':{'content':json.dumps(responses[len(seen)-1])}},request=httpx.Request('POST','http://local'))
        with patch.object(app.state.ollama,'post',new=respond):
            r=self.post('/api/projects/'+p['id']+'/generate',{'idea':'Improve portfolio','selected':list(files)})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(len(seen),2)
        first=json.loads(seen[0]['messages'][1]['content'])['selected_files']
        second=json.loads(seen[1]['messages'][1]['content'])['selected_files']
        self.assertNotIn(target,first)
        self.assertEqual(second[target],files[target])
        self.assertNotIn('blind replacement',json.dumps(seen[1]))
        self.assertLessEqual(sum(len(text)+len(name)+30 for name,text in second.items()),24000)
        self.assertIn(target,r.json()['context_files'])
        self.assertNotIn(target,r.json()['omitted_files'])
        self.assertEqual(r.json()['files'][target],files[target]+'\n// updated')
        self.assertEqual(self.client.get('/api/projects/'+p['id']).json()['files'],files)

    def test_unchecked_target_is_not_automatically_shared(self):
        p=self.create({'main.py':'print(1)','private.txt':'not selected'})
        response={'summary':'Unexpected edit','files':[{'path':'private.txt','content':'new'}]}
        model=AsyncMock(return_value=httpx.Response(200,json={'message':{'content':json.dumps(response)}},request=httpx.Request('POST','http://local')))
        with patch.object(app.state.ollama,'post',new=model):
            r=self.post('/api/projects/'+p['id']+'/generate',{'idea':'Update main','selected':['main.py']})
        self.assertEqual(r.status_code,502)
        self.assertEqual(model.await_count,1)

    def test_multifile_context_overflow_uses_scoped_edits(self):
        originals={'a.js':'const first = 1;\n'+'a'*13000,'b.js':'const second = 2;\n'+'b'*13000,'big.css':'body{color:red}\n'+'c'*70000}
        p=self.create(originals)
        replies=[{'summary':'Blind draft','files':[{'path':n,'content':'bad'} for n in originals]},
                 {'summary':'Update first','edits':[{'search':'const first = 1;','replace':'const first = 10;'}]},
                 {'summary':'Update second','edits':[{'search':'const second = 2;','replace':'const second = 20;'}]},
                 {'summary':'Update color','edits':[{'search':'body{color:red}','replace':'body{color:blue}'}]}]
        seen=[]
        async def respond(*args,**kwargs):
            seen.append(json.loads(json.dumps(kwargs['json'])))
            return httpx.Response(200,json={'message':{'content':json.dumps(replies[len(seen)-1])}},request=httpx.Request('POST','http://local'))
        with patch.object(app.state.ollama,'post',new=respond):
            r=self.post('/api/projects/'+p['id']+'/generate',{'idea':'Update constants and body color','selected':list(originals)})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(len(seen),4)
        self.assertEqual(r.json()['files']['big.css'],originals['big.css'].replace('color:red','color:blue'))
        self.assertIn('excerpts',r.json()['context_note'])
        for call in seen[1:]:
            data=json.loads(call['messages'][1]['content'])
            self.assertLessEqual(sum(map(len,data['source_excerpts'])),18000)
        self.assertEqual(self.client.get('/api/projects/'+p['id']).json()['files'],originals)
        applied=self.post('/api/projects/'+p['id']+'/apply',{'draft_id':r.json()['id']})
        self.assertEqual(applied.status_code,200)

    def test_exact_edits_reject_ambiguous_unseen_and_overlapping_matches(self):
        from project_edits import apply_edits
        for original,parts,edits in [
            ('same same',['same same'],[{'search':'same','replace':'new'}]),
            ('seen unseen',['seen'],[{'search':'unseen','replace':'new'}]),
            ('abcdef',['abcdef'],[{'search':'abc','replace':'x'},{'search':'bcde','replace':'y'}])]:
            with self.assertRaises(ValueError):
                apply_edits(original,parts,edits)
        self.assertEqual(apply_edits('abcdef',['abcdef'],[{'search':'abc','replace':'X'},{'search':'def','replace':'Y'}]),'XY')

    def test_small_file_bad_match_recovers_with_complete_original(self):
        import asyncio
        from project_edits import edit_files
        original='<html>\n<title>Old</title>\n</html>'
        replies=[{'summary':'Update','edits':[{'search':'<title>Wrong</title>','replace':'<title>New</title>'}]},
                 {'summary':'Updated title','content':original.replace('Old','New')}]
        seen=[]
        async def respond(*args,**kwargs):
            seen.append(json.loads(json.dumps(kwargs['json'])))
            return httpx.Response(200,json={'message':{'content':json.dumps(replies[len(seen)-1])}},request=httpx.Request('POST','http://local'))
        client=type('Client',(),{'post':staticmethod(respond)})()
        changes,summary,partial=asyncio.run(edit_files(client,'http://local','llama3.2:latest','Update title',{'index.html':original},['index.html']))
        self.assertEqual(changes,[{'path':'index.html','content':original.replace('Old','New')}])
        retry=json.loads(seen[1]['messages'][1]['content'])
        self.assertEqual(retry['original'],original)
        self.assertEqual(partial,[])

    def test_invalid_large_file_edits_preserve_file_and_other_drafts(self):
        import asyncio
        from project_edits import edit_files
        replies=[{'summary':'Invalid','edits':[{'search':'absent','replace':'bad'}]}]*2+[
            {'summary':'Updated','edits':[{'search':'old','replace':'new'}]}]
        model=AsyncMock(side_effect=[httpx.Response(200,json={'message':{'content':json.dumps(r)}},request=httpx.Request('POST','http://local')) for r in replies])
        client=type('Client',(),{'post':model})()
        changes,summary,partial=asyncio.run(edit_files(client,'http://local','llama3.2:latest','Update',{'big.js':'x'*30000,'index.html':'old'},['big.js','index.html']))
        self.assertEqual(model.await_count,3)
        self.assertEqual(changes,[{'path':'index.html','content':'new'}])
        self.assertIn('SKIPPED',summary)
        self.assertEqual(partial,['big.js'])
