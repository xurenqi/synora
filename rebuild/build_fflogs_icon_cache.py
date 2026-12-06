"""Deployment-only cache builder for public FF Logs icons. Requires Pillow.
Run as an ordinary user with an explicit destination, then install read-only cache.
"""
import argparse
import io
import re
from pathlib import Path
from urllib.request import build_opener, HTTPRedirectHandler, Request
from PIL import Image, ImageOps

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

Image.MAX_IMAGE_PIXELS=1000000
OPENER=build_opener(NoRedirect)
HOST="https://assets.rpglogs.com/img/ff/"
JOBS="Paladin Warrior DarkKnight Gunbreaker WhiteMage Scholar Astrologian Sage Monk Dragoon Ninja Samurai Reaper Viper Bard Machinist Dancer BlackMage Summoner RedMage Pictomancer BlueMage".split()

def cache_one(dest,filename,path,side):
    try:
        with OPENER.open(Request(HOST+path,headers={"User-Agent":"Synora FF Logs icon cache"}),timeout=6) as response:
            if response.headers.get_content_type() not in ("image/jpeg","image/png"):return False
            raw=response.read(262145)
        if len(raw)>262144:return False
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG","PNG") or max(im.size)>1024:return False
            rgba=ImageOps.fit(im.convert("RGBA"),(side,side),method=Image.Resampling.LANCZOS)
            bg=Image.new("RGBA",rgba.size,"#283244")
            bg.alpha_composite(rgba)
            rgb=bg.convert("RGB")
            for count in (48,32,24,16,8):
                buf=io.BytesIO()
                rgb.quantize(colors=count).save(buf,format="PNG",optimize=True)
                data=buf.getvalue()
                if len(data)<=1200:
                    (dest/filename).write_bytes(data)
                    return True
    except Exception:pass
    return False

def main():
    p=argparse.ArgumentParser()
    p.add_argument("dest",type=Path)
    p.add_argument("--bosses",nargs="+",type=int,required=True)
    args=p.parse_args()
    args.dest.mkdir(parents=True,exist_ok=True)
    ids=sorted({v for v in args.bosses if 1<=v<=999999})[:120]
    items=[(f"boss-{i}.png",f"bosses/{i}-icon.jpg",44) for i in ids]
    items += [(f"job-{j}.png",f"icons/{j}.png",24) for j in JOBS]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda x:cache_one(args.dest,*x),items))
    print("CACHE_OK",sum(results),"MISSING",len(results)-sum(results))
    print("MISSING_KEYS",",".join(x[0] for x,ok in zip(items,results) if not ok))

if __name__=="__main__":main()
