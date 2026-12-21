"""Single-owner, opt-in Synora Link drawing relay. No local service listener."""
import base64
import hashlib
import secrets
import time
from threading import Lock
import jwt
from mcp.types import ToolAnnotations, ImageContent, TextContent
from mcp.server.mcpserver.exceptions import ToolError

class Drawing:
    def __init__(self, owner, key):
        if not owner or "@" not in owner or len(key)<40:
            raise ValueError("drawing owner and separate relay key required")
        self.owner, self.key = owner.strip().casefold(), hashlib.sha256(key.encode()).digest()
        self.lock, self.jobs = Lock(), {}
        self.last = 0.

    @classmethod
    def workstation(cls, lab, digest):
        if lab is None or len(digest)!=64:raise ValueError("owner gate required")
        obj=cls("unbound@invalid", "0"*48)
        obj.owner=None
        obj.lab=lab
        obj.key=bytes.fromhex(digest)
        return obj

    def allowed(self, token):
        # Only called AFTER the existing AccessGate checks signature and revocation.
        try:
            return jwt.decode(token,options={"verify_signature":False})["email"].casefold()==self.owner
        except Exception:
            return False

    def clean(self):
        now=time.monotonic()
        for k,j in list(self.jobs.items()):
            if j["expires"]<now:
                del self.jobs[k]

    def submit(self, request_key, changes, previous):
        with self.lock:
            self.clean()
            for k,j in self.jobs.items():
                if j["key"]==request_key:
                    if j["request"]!=(changes,previous):
                        raise ToolError("同一个请求编号不能对应不同参数")
                    return self.receipt(k)
            if time.monotonic()-self.last>45 or not self.last:
                raise ToolError("绘画工作站未连接")
            if previous and previous not in self.jobs:
                raise ToolError("上一张任务不存在或已过期")
            if len(self.jobs)>=32 or sum(v["status"] in ("pending","running") for v in self.jobs.values())>=3:
                raise ToolError("绘画队列已满")
            params=dict(self.jobs[previous]["params"]) if previous else {}
            if params.get("model")!=changes.get("model",params.get("model")):
                for name in ("steps","cfg","sampler","scheduler"):
                    params.pop(name,None)
            params.update(changes)
            if not params.get("prompt","").strip():
                raise ToolError("首次出图需要提示词")
            params.setdefault("seed",secrets.randbelow(2147483648))
            params.setdefault("model","WAI-XL")
            params.setdefault("width",896)
            params.setdefault("height",1152)
            if params["width"]*params["height"]>1200000:raise ToolError("像素数超过120万")
            k=secrets.token_hex(16)
            self.jobs[k]=dict(key=request_key,request=(changes,previous),params=params,
                              expires=time.monotonic()+1800,status="pending")
            return self.receipt(k)

    def receipt(self,k):
        j=self.jobs[k]
        return dict(task_id=k,status=j["status"],parameters=j["params"])

    def exchange(self,data):
        with self.lock:
            self.clean()
            self.last=time.monotonic()
            k=data.get("id")
            if k:
                j=self.jobs.get(k)
                if not j or j["status"]!="running":return {}
                pic=data.get("jpeg","")
                buf=base64.b64decode(pic,validate=True)
                if buf and not (buf.startswith(b"\xff\xd8") and buf.endswith(b"\xff\xd9")):
                    raise ValueError
                j.update(status="success" if buf else "error",jpeg=pic)
                return {}
            for k,j in self.jobs.items():
                if j["status"]=="pending":
                    j["status"]="running"
                    return {"id":k,"params":j["params"]}
            return {}

    async def poll(self,scope,receive,send,token):
        from starlette.requests import Request
        from starlette.responses import JSONResponse
        import json
        req=Request(scope,receive)
        status,result=403,{}
        if (req.method=="POST" and
            secrets.compare_digest(hashlib.sha256(req.headers.get("x-studio-key","").encode()).digest(),self.key)):
            if self.owner is None:
                from starlette.concurrency import run_in_threadpool
                try:
                    await run_in_threadpool(self.lab.rpc,token)
                    email=jwt.decode(token,options={"verify_signature":False})["email"].strip().casefold()
                    if not email or "@" not in email:raise ValueError
                    with self.lock:
                        if self.owner is None:self.owner=email
                except Exception:
                    await JSONResponse({},status_code=403)(scope,receive,send)
                    return
            if not self.allowed(token):
                await JSONResponse({},status_code=403)(scope,receive,send)
                return
            try:
                body=bytearray()
                async for chunk in req.stream():
                    if len(body)+len(chunk)>2200000:raise ValueError
                    body.extend(chunk)
                result=self.exchange(json.loads(body))
                status=200
            except (ValueError,TypeError,AttributeError):status=400
        await JSONResponse(result,status_code=status,headers={"Cache-Control":"no-store"})(scope,receive,send)

    def register(self,server,identity):
        import json
        from typing import Literal
        @server.tool(annotations=ToolAnnotations(read_only_hint=False,destructive_hint=False,idempotent_hint=True,open_world_hint=False))
        def draw(request_key:str, prompt:str|None=None, negative_prompt:str|None=None,
                 model:Literal["Anima","WAI-Anima","WAI-XL","Nova","NoobAI"]|None=None,
                 width:int|None=None,height:int|None=None,steps:int|None=None,cfg:float|None=None,
                 seed:int|None=None,sampler:Literal["euler","euler_ancestral","dpmpp_2m","er_sde"]|None=None,
                 scheduler:Literal["normal","simple","karras","sgm_uniform"]|None=None,
                 previous_task_id:str|None=None)->dict:
            """仅按用户要求本机画图。首次给 prompt。重画可传 previous_task_id 并只填写要修改的参数，保留原种子。尺寸512–1152且16倍数，总像素不超过120万。steps 4–50，cfg 1–12。每张新图用唯一 request_key，重试沿用。用 draw_result 取图，30分钟有效。"""
            if not self.allowed(identity()):raise ToolError("未授权")

            if not 1<=len(request_key)<=80 or len(prompt or "")>2400 or len(negative_prompt or "")>1200:
                raise ToolError("提示词或编号长度不符")
            if (steps is not None and not 4<=steps<=50 or cfg is not None and not 1<=cfg<=12
                or seed is not None and not 0<=seed<2**31 or
                any(x is not None and (x%16 or not 512<=x<=1152) for x in (width,height))):
                raise ToolError("参数超出范围")
            args=dict(prompt=prompt,negative_prompt=negative_prompt,model=model,width=width,height=height,steps=steps,cfg=cfg,seed=seed,sampler=sampler,scheduler=scheduler)
            return self.submit(request_key,{k:v for k,v in args.items() if v is not None},previous_task_id)

        @server.tool(annotations=ToolAnnotations(read_only_hint=True,destructive_hint=False,idempotent_hint=True,open_world_hint=False))
        def draw_result(task_id:str):
            """查询本人绘画任务。成功时直接返回 JPEG 预览和请求参数。"""
            if not self.allowed(identity()):raise ToolError("未授权")
            with self.lock:
                self.clean()
                if task_id not in self.jobs:raise ToolError("任务不存在或已过期")
                out=[TextContent(type="text",text=json.dumps(self.receipt(task_id),ensure_ascii=False))]
                if self.jobs[task_id].get("jpeg"):
                    out.append(ImageContent(type="image",data=self.jobs[task_id]["jpeg"],mime_type="image/jpeg"))
                return out

