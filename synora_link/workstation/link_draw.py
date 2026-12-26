import base64, io, re, uuid, requests
from PIL import Image
ORIGIN = "http://127.0.0.1:8198"
BASE = f"{ORIGIN}/api/v1"
MODELS = frozenset({"WAI-XL", "Anima", "WAI-Anima", "NoobAI", "Nova"})
import os, time, subprocess, workflows_v2 as wf
MAX_RAW=25000000
MAX_JPEG=1500000
TIMEOUT=(3,25)
class StudioWorker:
    def __init__(self, timeout=TIMEOUT):
        self._timeout, self._ids = timeout, set()
        self._s = requests.Session()
        self._s.trust_env, self._s.proxies = False, {}
    def _req(self, method, url, body=None, stream=False):
        try:
            r = self._s.request(method, url, json=body, timeout=self._timeout, allow_redirects=False, stream=stream)
        except requests.RequestException as exc:
            raise RuntimeError("request failed") from exc
        if r.status_code not in (200, 201, 202):
            r.close()
            raise RuntimeError("request failed")
        return r
    def _json(self, method, path, body=None):
        with self._req(method, f"{BASE}{path}", body=body) as r:
            try:
                data = r.json()
            except ValueError as exc:
                raise RuntimeError("invalid response") from exc
        if not isinstance(data, dict):
            raise RuntimeError("invalid response")
        return data
    def _image(self, pid):
        imgs = self._json("GET", f"/tasks/{pid}").get("images")
        if not isinstance(imgs, list) or not imgs:
            raise ValueError("no image")
        rel = imgs[-1].get("url") if isinstance(imgs[-1], dict) else imgs[-1]
        if not isinstance(rel, str) or not rel.startswith("/api/v1/image?path=") or "\r" in rel or "\n" in rel:
            raise RuntimeError("invalid image url")
        buf = io.BytesIO()
        with self._req("GET", f"{ORIGIN}{rel}", stream=True) as r:
            for chunk in r.iter_content(65536):
                if buf.tell() + len(chunk) > MAX_RAW:
                    raise RuntimeError("image too large")
                buf.write(chunk)
        buf.seek(0)
        with Image.open(buf) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((1280, 1280), Image.LANCZOS)
            clean = Image.frombytes("RGB", rgb.size, rgb.tobytes())
        for q in (85, 75, 65, 55, 45):
            out = io.BytesIO()
            clean.save(out, format="JPEG", quality=q, optimize=True)
            if out.tell() <= MAX_JPEG:
                return {"jpeg": base64.b64encode(out.getvalue()).decode("ascii")}
        raise RuntimeError("jpeg too large")

    def render(self,p):
        args=dict(p)
        model=args.pop("model")
        if model not in MODELS or set(args)-{"prompt","negative_prompt","seed","width","height","steps","cfg","sampler","scheduler"}:
            raise ValueError
        w,h=args.get("width",896),args.get("height",1152)
        if any(type(x)!=int or x%16 or not 512<=x<=1152 for x in [w,h]) or w*h>1200000:raise ValueError
        if not 4<=args.get("steps",30)<=50 or not 1<=args.get("cfg",5)<=12 or type(args.get("seed")) is not int or not 0<=args["seed"]<=999999999999999:raise ValueError
        if not isinstance(args["prompt"],str) or len(args["prompt"])>2400 or not isinstance(args.get("negative_prompt",""),str) or len(args.get("negative_prompt",""))>1200:raise ValueError
        sampler=args.pop("sampler",None)
        scheduler=args.pop("scheduler",None)
        if sampler not in (None,"euler","euler_ancestral","dpmpp_2m","er_sde") or scheduler not in (None,"normal","simple","karras","sgm_uniform"):raise ValueError
        from link_startup import ensure_station
        ensure_station()
        args.update(width=w,height=h)
        if sampler or scheduler:
            # Gateway v2 does not expose these two controls. Only build its fixed txt graph locally.
            g=wf.build_txt(model,**args)
            if sampler:g["7"]["inputs"]["sampler_name"]=sampler
            if scheduler:g["7"]["inputs"]["scheduler"]=scheduler
            with self._req("POST","http://127.0.0.1:8199/prompt",{"prompt":g}) as r:pid=r.json()["prompt_id"]
        else:
            pid=self._json("POST","/generate",dict(args,model=model,mode="txt"))["prompt_id"]
        pid=str(uuid.UUID(pid))
        print("ComfyUI",pid,flush=True)
        for _ in range(600):
            time.sleep(1.5)
            t=self._json("GET",f"/tasks/{pid}")
            if t.get("status")=="success" and t.get("images"):return self._image(pid)
            if t.get("status") in ("error","cancelled","failed"):break
        raise RuntimeError("generation incomplete")

if __name__=='__main__':
    import json,sys
    from link_startup import gate
    with gate():
        print(json.dumps(StudioWorker().render(json.load(sys.stdin))))
