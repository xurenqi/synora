import json,os,unittest,base64,subprocess
from pathlib import Path
from starlette.testclient import TestClient
from . import test_mcp_host as suite
from .drawing import Drawing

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

    def test_hq_widescreen_2560_and_fullres_png(self):
        fix=suite.MCPTests()
        fix.setUp()
        self.addCleanup(fix.doCleanups)
        import hashlib,unittest.mock as mock
        lab=mock.Mock()
        relay=Drawing.workstation(lab,hashlib.sha256(b'B'*48).hexdigest())
        app=suite.build_http_app(fix.mail,fix.creds,fix.gate,drawing=relay)
        with TestClient(app,base_url=suite.ORIGIN) as c:
            def poll(payload,secret='B'*48):
                return c.post('/mcp?studio=1',json=payload,headers={**fix.headers(),'X-Studio-Key':secret})
            self.assertEqual(poll({}).status_code,200)
            opts=dict(request_key='hq-001',model='WAI-XL',mode='hq',prompt='scenic twilight ocean wallpaper, anime art',width=1344,height=768,target_long_edge=2560,seed=999)
            self.assertTrue(fix.tool(c,'draw',dict(opts,target_long_edge=4096)).get('isError'))
            self.assertTrue(fix.tool(c,'draw',dict(opts,width=1600,height=912)).get('isError'))
            task=fix.output(fix.tool(c,'draw',opts))
            self.assertEqual(task['parameters']['mode'],'hq')
            self.assertEqual(task['parameters']['target_long_edge'],2560)
            self.assertEqual(task['parameters']['width'],1344)
            self.assertEqual(task['parameters']['height'],768)
            j=poll({}).json()
            self.assertEqual(j['id'],task['task_id'])
            self.assertEqual(j['params']['mode'],'hq')
            self.assertEqual(j['params']['target_long_edge'],2560)
            png_bytes=b'\x89PNG\r\n\x1a\nfake-hd-png-payload\x00\x00\x00\x00IEND\xaeB`\x82'
            png_b64=base64.b64encode(png_bytes).decode()
            self.assertEqual(poll(dict(id=j['id'],image=png_b64,mime_type='image/png',width=2560,height=1462,filename='hq_final_00099_.png')).status_code,200)
            res=fix.tool(c,'draw_result',dict(task_id=j['id']))
            receipt=json.loads(res['content'][0]['text'])
            self.assertEqual(receipt['image_width'],2560)
            self.assertEqual(receipt['image_height'],1462)
            self.assertEqual(receipt['mime_type'],'image/png')
            self.assertEqual(receipt['filename'],'hq_final_00099_.png')
            self.assertEqual(res['content'][-1]['type'],'image')
            self.assertEqual(res['content'][-1]['mimeType'],'image/png')
            self.assertEqual(res['content'][-1]['data'],png_b64)

