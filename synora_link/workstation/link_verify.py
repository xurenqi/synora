from link_auth import *
import base64
async def verify(client):
    if client:
        async def rpc(method,**params):
            r=await client.post(url,json=dict(jsonrpc='2.0',id=1,method=method,params=params),headers={'Accept':'application/json, text/event-stream'})
            r.raise_for_status()
            val=r.json()['result']
            if val.get('isError'):raise RuntimeError(val['content'][0]['text'][:100])
            return val
        names=[x['name'] for x in (await rpc('tools/list'))['tools']]
        print(len(names),[n for n in names if 'draw' in n],flush=True)
        assert 'draw' in names and 'draw_result' in names
        data=dict(model='WAI-XL',width=512,height=512,prompt='adult woman, amber eyes, teal hair, morning light, anime illustration',seed=7412,cfg=5,steps=10)
        for i in range(2):
            data['request_key']='live-studio-v2-'+str(i)
            v=await rpc('tools/call',name='draw',arguments=data)
            t=v.get('structuredContent') or json.loads(v['content'][0]['text'])
            print(t['task_id'],t['parameters']['seed'],t['parameters']['cfg'],flush=True)
            assert t['parameters']['seed']==7412 and t['parameters']['cfg']==data['cfg']
            for j in range(75):
                await asyncio.sleep(3)
                out=(await rpc('tools/call',name='draw_result',arguments={'task_id':t['task_id']}))['content']
                if out[-1]['type']=='image':
                    b=base64.b64decode(out[-1]['data'],validate=True)
                    assert b.startswith(b'\xff\xd8') and b.endswith(b'\xff\xd9')
                    pathlib.Path(f'records/link-online-{i}.jpg').write_bytes(b)
                    print('JPEG',len(b),flush=True)
                    break
                if json.loads(out[0]['text'])['status']=='error':raise RuntimeError('render error')
            else:raise TimeoutError
            data=dict(previous_task_id=t['task_id'],cfg=4.5,sampler='euler',scheduler='normal')

