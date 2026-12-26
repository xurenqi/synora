import json,os,unittest,base64,subprocess
from pathlib import Path
from starlette.testclient import TestClient
from . import test_mcp_host as suite
from .drawing import Drawing, RANDOM_SEED_MIN, SEED_MAX
from unittest.mock import patch

class DrawingTest(unittest.TestCase):
    def test_mcp(self):
        fix=suite.MCPTests()
        fix.setUp()
        self.addCleanup(fix.doCleanups)
        import hashlib,unittest.mock as mock
        lab=mock.Mock()
        relay=Drawing.workstation(lab,hashlib.sha256(b'A'*48).hexdigest())
        app=suite.build_http_app(fix.mail,fix.creds,fix.gate,drawing=relay)
        with TestClient(app,base_url=suite.ORIGIN) as c:
            def poll(payload,secret='A'*48):
                return c.post('/mcp?studio=1',json=payload,headers={**fix.headers(),'X-Studio-Key':secret})
            self.assertEqual(poll({},"bad").status_code,403)
            self.assertEqual(poll({}).status_code,200)
            lab.rpc.assert_called_once()
            names={v['name'] for v in fix.rpc(c,'tools/list').json()['result']['tools']}
            self.assertIn('draw',names)
            self.assertIn('draw_result',names)
            self.assertFalse(relay.allowed('invalid'))
            self.assertEqual(poll({},'bad').status_code,403)
            self.assertEqual(poll({}).json(),{})
            opts=dict(request_key='test-001',model='WAI-XL',prompt='adult woman, teal hair, anime portrait, morning light',width=512,height=512,seed=712,steps=10,cfg=5.0)
            self.assertTrue(fix.tool(c,'draw',dict(opts,width=3000)).get('isError'))
            prev=None
            for i in range(2):
                if i:opts=dict(request_key='test-002',previous_task_id=prev,cfg=4.5,sampler='euler',scheduler='normal')
                task=fix.output(fix.tool(c,'draw',opts))
                self.assertEqual(task,fix.output(fix.tool(c,'draw',opts)))
                j=poll({}).json()
                self.assertEqual(j['id'],task['task_id'])
                self.assertEqual(j['params']['seed'],712)
                self.assertEqual(j['params']['cfg'],4.5 if i else 5.)
                self.assertEqual(poll({}).json(),{})
                prev=j['id']
                if os.getenv('LIVE_STUDIO')=='1':
                    code='from link_draw import *;import json,sys;print(StudioWorker().render(json.load(sys.stdin))["jpeg"])'
                    r=subprocess.run(['F:/Anima/runtime/python.exe','-c',code],cwd='F:/Anima',text=True,input=json.dumps(j['params']),capture_output=True)
                    if r.returncode:raise RuntimeError(r.stderr[-500:])
                    pid,pic=r.stdout.strip().splitlines()[-2:]
                    print(pid,len(pic),flush=True)
                else:pic=base64.b64encode(b'\xff\xd8unit\xff\xd9').decode()
                self.assertEqual(poll(dict(id=prev,jpeg=pic)).status_code,200)
                result=fix.tool(c,'draw_result',dict(task_id=prev))
                self.assertEqual(result['content'][-1]['type'],'image')
                self.assertTrue(result['content'][-1]['data']==pic)
            relay.owner='other@example.invalid'
            self.assertTrue(fix.tool(c,'draw_result',dict(task_id=prev)).get('isError'))
            self.assertNotIn('draw',{v['name'] for v in fix.rpc(c,'tools/list').json()['result']['tools']})


    def test_seed_contract_mcp(self):
        fix=suite.MCPTests()
        fix.setUp()
        self.addCleanup(fix.doCleanups)
        import hashlib,unittest.mock as mock
        relay=Drawing.workstation(mock.Mock(),hashlib.sha256(b'A'*48).hexdigest())
        app=suite.build_http_app(fix.mail,fix.creds,fix.gate,drawing=relay)
        with TestClient(app,base_url=suite.ORIGIN) as c:
            def poll(payload):
                response=c.post('/mcp?studio=1',json=payload,headers={**fix.headers(),'X-Studio-Key':'A'*48})
                self.assertEqual(response.status_code,200)
                return response.json()
            self.assertEqual(poll({}),{})
            listed=fix.rpc(c,'tools/list').json()['result']['tools']
            tool=next(t for t in listed if t['name']=='draw')
            seed_schema=tool['inputSchema']['properties']['seed']
            integer=next(s for s in seed_schema.get('anyOf',[seed_schema]) if s.get('type')=='integer')
            self.assertEqual(integer['minimum'],0)
            self.assertEqual(integer['maximum'],SEED_MAX)
            self.assertIn(str(SEED_MAX),tool['description'])
            prompt='adult woman, (soft lighting:1.2), anime portrait'
            pic=base64.b64encode(b'\xff\xd8unit\xff\xd9').decode()

            def complete(task,expected):
                self.assertEqual(task['parameters']['seed'],expected)
                job=poll({})
                self.assertEqual(job['id'],task['task_id'])
                self.assertEqual(job['params']['seed'],expected)
                self.assertEqual(type(job['params']['seed']),int)
                poll(dict(id=job['id'],jpeg=pic))
                result=fix.tool(c,'draw_result',dict(task_id=job['id']))
                self.assertEqual(json.loads(result['content'][0]['text'])['parameters']['seed'],expected)
                self.assertEqual(result['content'][-1]['data'],pic)
                return job['id']

            for i,seed in enumerate((0,712,2**31-1,2**31,RANDOM_SEED_MIN,SEED_MAX)):
                with self.subTest(seed=seed):
                    opts=dict(request_key=f'fixed-{i}',prompt=prompt,seed=seed)
                    task=fix.output(fix.tool(c,'draw',opts))
                    self.assertEqual(task,fix.output(fix.tool(c,'draw',opts)))
                    prev=complete(task,seed)
            for i,seed in enumerate((-1,SEED_MAX+1,1.5)):
                with self.subTest(invalid_seed=seed):
                    self.assertTrue(fix.tool(c,'draw',dict(request_key=f'invalid-{i}',prompt=prompt,seed=seed)).get('isError'))
            # No RNG on rewrite, even when switching model, or when explicitly replacing seed.
            with patch('synora_link.drawing.secrets.randbelow',side_effect=AssertionError('unexpected RNG')):
                changed=fix.output(fix.tool(c,'draw',dict(request_key='inherit-large',previous_task_id=prev,model='Anima')))
                prev=complete(changed,SEED_MAX)
                replaced=fix.output(fix.tool(c,'draw',dict(request_key='replace-large',previous_task_id=prev,seed=0)))
                complete(replaced,0)

            for i,random_value in enumerate((0,SEED_MAX-RANDOM_SEED_MIN)):
                with patch('synora_link.drawing.secrets.randbelow',return_value=random_value) as rng:
                    opts=dict(request_key=f'random-{i}',prompt=prompt)
                    task=fix.output(fix.tool(c,'draw',opts))
                    self.assertEqual(task,fix.output(fix.tool(c,'draw',opts)))
                    rng.assert_called_once_with(SEED_MAX-RANDOM_SEED_MIN+1)
                complete(task,RANDOM_SEED_MIN+random_value)
            self.assertTrue(fix.tool(c,'draw',dict(request_key='random-0',prompt=prompt,seed=42)).get('isError'))
            self.assertEqual(poll({}),{})
