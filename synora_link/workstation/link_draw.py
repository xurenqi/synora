import base64, io, os, time, uuid, requests
from PIL import Image
import workflows_v2 as wf

ORIGIN = "http://127.0.0.1:8198"
BASE = f"{ORIGIN}/api/v1"
MODELS = frozenset({"WAI-XL", "Anima", "WAI-Anima", "NoobAI", "Nova"})
MODES = frozenset({"txt", "hq"})
MAX_RAW = 25_000_000
MAX_PNG = 10_000_000
MAX_JPEG = 1_500_000
MAX_HQ_JPEG = 8_000_000
MAX_BASE_PIXELS = 1_400_000
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
TIMEOUT = (3, 25)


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

    def _pick_final_image(self, imgs):
        for item in imgs:
            if isinstance(item, dict):
                if str(item.get("node_id", "")) == "41" or "hq_final" in str(item.get("filename", "")).lower():
                    return item
        return imgs[-1]

    def _image(self, pid, mode="txt"):
        imgs = self._json("GET", f"/tasks/{pid}").get("images")
        if not isinstance(imgs, list) or not imgs:
            raise ValueError("no image")
        chosen = self._pick_final_image(imgs)
        rel = chosen.get("url") if isinstance(chosen, dict) else chosen
        fname = str(chosen.get("filename", "")) if isinstance(chosen, dict) else ""
        if not isinstance(rel, str) or not rel.startswith("/api/v1/image?path=") or "\r" in rel or "\n" in rel:
            raise RuntimeError("invalid image url")
        buf = io.BytesIO()
        with self._req("GET", f"{ORIGIN}{rel}", stream=True) as r:
            for chunk in r.iter_content(65536):
                if buf.tell() + len(chunk) > MAX_RAW:
                    raise RuntimeError("image too large")
                buf.write(chunk)
        raw = buf.getvalue()
        with Image.open(io.BytesIO(raw)) as im:
            orig_w, orig_h = im.size
            rgb = im.convert("RGB")
            clean = Image.frombytes("RGB", rgb.size, rgb.tobytes())

        send_png = (mode == "hq") or (os.environ.get("SYNORA_DRAW_SEND_PNG") == "1")
        if send_png:
            if raw.startswith(PNG_MAGIC) and b"IEND" in raw[-16:] and len(raw) <= MAX_PNG:
                return {
                    "image": base64.b64encode(raw).decode("ascii"),
                    "mime_type": "image/png",
                    "width": orig_w,
                    "height": orig_h,
                    "filename": fname,
                }
            png_out = io.BytesIO()
            clean.save(png_out, format="PNG", optimize=True)
            png_bytes = png_out.getvalue()
            if len(png_bytes) <= MAX_PNG:
                return {
                    "image": base64.b64encode(png_bytes).decode("ascii"),
                    "mime_type": "image/png",
                    "width": orig_w,
                    "height": orig_h,
                    "filename": fname,
                }
            for q in (95, 92, 88, 82, 75):
                out = io.BytesIO()
                clean.save(out, format="JPEG", quality=q, subsampling=0, optimize=True)
                if out.tell() <= MAX_HQ_JPEG:
                    b64 = base64.b64encode(out.getvalue()).decode("ascii")
                    return {
                        "image": b64,
                        "mime_type": "image/jpeg",
                        "jpeg": b64,
                        "width": orig_w,
                        "height": orig_h,
                        "filename": fname,
                    }
            raise RuntimeError("image too large")

        # Legacy txt compatibility path: keep full native resolution (NO 1280 downscale!)
        for q in (95, 92, 88, 82, 75, 65, 55, 45):
            out = io.BytesIO()
            kwargs = {"format": "JPEG", "quality": q, "optimize": True}
            if q >= 88:
                kwargs["subsampling"] = 0
            clean.save(out, **kwargs)
            if out.tell() <= MAX_JPEG:
                return {
                    "jpeg": base64.b64encode(out.getvalue()).decode("ascii"),
                    "width": orig_w,
                    "height": orig_h,
                    "filename": fname,
                }
        raise RuntimeError("jpeg too large")

    def render(self, p):
        args = dict(p)
        model = args.pop("model")
        if model not in MODELS or set(args) - {
            "prompt", "negative_prompt", "seed", "width", "height",
            "steps", "cfg", "sampler", "scheduler", "mode", "target_long_edge",
        }:
            raise ValueError
        mode = args.pop("mode", "txt") or "txt"
        if mode not in MODES:
            raise ValueError
        target_long_edge = args.pop("target_long_edge", None)
        if target_long_edge is not None:
            if type(target_long_edge) is not int or not 1024 <= target_long_edge <= 2560:
                raise ValueError
        w, h = args.get("width", 896), args.get("height", 1152)
        if any(type(x) != int or x % 16 or not 512 <= x <= 1536 for x in [w, h]) or w * h > MAX_BASE_PIXELS:
            raise ValueError
        if (
            not 4 <= args.get("steps", 30) <= 50
            or not 1 <= args.get("cfg", 5) <= 12
            or type(args.get("seed")) is not int
            or not 0 <= args["seed"] <= 999999999999999
        ):
            raise ValueError
        if (
            not isinstance(args["prompt"], str)
            or len(args["prompt"]) > 2400
            or not isinstance(args.get("negative_prompt", ""), str)
            or len(args.get("negative_prompt", "")) > 1200
        ):
            raise ValueError
        sampler = args.pop("sampler", None)
        scheduler = args.pop("scheduler", None)
        if (
            sampler not in (None, "euler", "euler_ancestral", "dpmpp_2m", "er_sde")
            or scheduler not in (None, "normal", "simple", "karras", "sgm_uniform")
        ):
            raise ValueError

        from link_startup import ensure_station
        ensure_station()
        args.update(width=w, height=h)

        if mode == "hq":
            tle = target_long_edge if target_long_edge is not None else 1728
            if sampler or scheduler:
                g = wf.build_oneclick_hq(
                    model,
                    prompt=args["prompt"],
                    negative_prompt=args.get("negative_prompt"),
                    width=w,
                    height=h,
                    seed=args["seed"],
                    target_long_edge=tle,
                )
                for nid in ("7", "33", "40"):
                    if nid in g and "inputs" in g[nid]:
                        if sampler and "sampler_name" in g[nid]["inputs"]:
                            g[nid]["inputs"]["sampler_name"] = sampler
                        if scheduler and "scheduler" in g[nid]["inputs"]:
                            g[nid]["inputs"]["scheduler"] = scheduler
                with self._req("POST", "http://127.0.0.1:8199/prompt", {"prompt": g, "client_id": "synora-studio-live"}) as r:
                    pid = r.json()["prompt_id"]
            else:
                pid = self._json(
                    "POST",
                    "/generate",
                    dict(args, model=model, mode="hq", target_long_edge=tle, client_id="synora-studio-live"),
                )["prompt_id"]
        else:
            if sampler or scheduler:
                # Gateway v2 does not expose these two controls. Only build its fixed txt graph locally.
                g = wf.build_txt(model, **args)
                if sampler:
                    g["7"]["inputs"]["sampler_name"] = sampler
                if scheduler:
                    g["7"]["inputs"]["scheduler"] = scheduler
                with self._req("POST", "http://127.0.0.1:8199/prompt", {"prompt": g, "client_id": "synora-studio-live"}) as r:
                    pid = r.json()["prompt_id"]
            else:
                pid = self._json("POST", "/generate", dict(args, model=model, mode="txt", client_id="synora-studio-live"))["prompt_id"]

        pid = str(uuid.UUID(pid))
        print("ComfyUI", pid, flush=True)
        for _ in range(900):
            time.sleep(1.5)
            t = self._json("GET", f"/tasks/{pid}")
            if t.get("status") == "success" and t.get("images"):
                return self._image(pid, mode=mode)
            if t.get("status") in ("error", "cancelled", "failed"):
                break
        raise RuntimeError("generation incomplete")


if __name__ == "__main__":
    import json, sys
    from link_startup import gate
    with gate():
        print(json.dumps(StudioWorker().render(json.load(sys.stdin))))
