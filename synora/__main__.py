"""Loopback-only, read-only inspection server. No model calls from HTTP."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from .store import Store

HTML = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Synora Studio</title><style>body{font:16px system-ui;max-width:960px;margin:2rem auto;padding:0 1rem}button{margin:.2rem;padding:.5rem}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#eee;padding:1rem} </style>
<h1>Synora Studio</h1><p>Local read-only inspection</p><nav>
<button data-path="blocks">Blocks</button><button data-path="events">Events</button><button data-path="usage">Usage</button>
</nav><pre id="view"></pre><script>
const v=document.getElementById('view');async function show(p){try{const r=await fetch('/api/'+p);v.textContent=JSON.stringify(await r.json(),null,2)}catch(e){v.textContent=String(e)}}
document.querySelectorAll('button').forEach(b=>b.onclick=()=>show(b.dataset.path));show('blocks');
</script>"""

def make_handler(store, port):
    class Handler(BaseHTTPRequestHandler):
        def send(self, status, data, mime):
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            # Prevent remote DNS rebinding. This is not a multi-user server.
            if self.headers.get("Host") not in (f"127.0.0.1:{port}",f"localhost:{port}"):
                self.send(403,b"forbidden","text/plain")
                return
            parsed=urlsplit(self.path)
            try:
                if parsed.path == "/":
                    self.send(200,HTML.encode(),"text/html; charset=utf-8")
                    return
                params=parse_qs(parsed.query)
                if parsed.path == "/api/blocks":
                    data=store.list()
                elif parsed.path == "/api/events":
                    data=store.events(after=int(params.get("after",["0"])[0]))
                elif parsed.path == "/api/usage":
                    data=store.usage()
                elif parsed.path == "/api/search":
                    data=store.search(params.get("q",[""])[0])
                else:
                    self.send(404,b"not found","text/plain")
                    return
                self.send(200,json.dumps(data,ensure_ascii=False).encode(),"application/json; charset=utf-8")
            except ValueError:
                self.send(400,b"invalid request","text/plain")

    return Handler

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",default="data/synora.db")
    parser.add_argument("--port",type=int,default=8766)
    args=parser.parse_args()
    store=Store(args.db)
    with ThreadingHTTPServer(("127.0.0.1",args.port),make_handler(store,args.port)) as server:
        server.serve_forever()

if __name__ == "__main__":
    main()
